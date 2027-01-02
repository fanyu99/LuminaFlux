"""Persistent JSON configuration and Windows autostart registry helper."""
from __future__ import annotations

import base64
import json
import os
import shutil
import sys
import threading
import time
from typing import Any

try:
    import winreg
except Exception:
    winreg = None

APP_NAME = "LuminaFlux"
LEGACY_APP_NAME = "FluidCloudWindows"
RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
_CONFIG_LOCK = threading.Lock()
_MIGRATED = False

DEFAULT_GAME_MODE_EXCLUDE = ["chrome.exe", "msedge.exe", "PotPlayerMini64.exe"]
DEFAULT_NOTIFICATION_WHITELIST = ["QQ", "WeChat", "DingTalk", "Feishu", "Telegram"]

DEFAULT_CONFIG: dict[str, Any] = {
    "appearanceMode": "system", # "system" | "dark" | "light"
    "themeMode": "plasma",      # "plasma" | "adaptive" | "system"
    "glassAlpha": 0.78,         # legacy alias synced with liquidOpacity (0.0 .. 1.0)
    "liquidOpacity": 0.78,    # 0.0 .. 1.0
    "bgOpacity": 0.45,        # 0.0 .. 1.0
    "bgImageMode": "none",    # "none" | "custom" | "cover"
    "bgImagePath": "",        # path under %LOCALAPPDATA%\LuminaFlux\backgrounds
    "bgRoiPill": {"cx": 0.5, "cy": 0.5, "zoom": 1.0},
    "bgRoiCard": {"cx": 0.5, "cy": 0.5, "zoom": 1.0},
    "blur": 3.0,              # strictly >= 1.0 .. 20.0
    "liquidDynamic": True,
    "liquidSpeed": 0.55,      # 0.05 .. 1.80
    "refract": 0.65,          # 0.10 .. 1.50
    "dispersion": 0.80,       # 0.00 .. 2.00
    "gloss": 1.15,            # 0.20 .. 2.00
    "frost": 0.28,            # 0.00 .. 0.80
    "pinned": False,
    "showLyricsPanel": False,
    "hoverExpand": True,
    "floatEnabled": True,
    "shakeToSkip": True,
    "reducedMotion": False,
    "gameMode": {
        "autoDetectFullscreen": True,
        "clickThrough": True,
        "includeProcesses": [],
        "excludeProcesses": list(DEFAULT_GAME_MODE_EXCLUDE),
    },
    "notifications": {
        "enabled": True,
        "expandDurationSec": 3,
        "mergeWindowSec": 5,
        "whitelist": list(DEFAULT_NOTIFICATION_WHITELIST),
    },
    "posX": None,             # None = top-center of primary work area
    "posY": 10,
    "preferredAppId": None,   # None = auto-follow playing session
    "quotas": [],             # non-sensitive Agent quota provider metadata
}

_QUOTA_SECRET_KEYS = frozenset({
    "apiKey",
    "accessToken",
    "cookie",
    "token",
    "secret",
    "password",
    "credentials",
})
_QUOTA_SOURCE_TYPES = frozenset({
    "remote_template",
    "remote_script",
    "local_cli",
})


def _clamp_int(val: Any, low: int, high: int, default: int) -> int:
    try:
        n = int(round(float(val)))
    except Exception:
        return default
    return max(low, min(high, n))


def normalize_notification_config(value: Any) -> dict[str, Any]:
    raw = value if isinstance(value, dict) else {}
    whitelist = raw.get("whitelist")
    if not isinstance(whitelist, list):
        whitelist = DEFAULT_NOTIFICATION_WHITELIST
    entries: dict[str, str] = {}
    for entry in whitelist:
        if isinstance(entry, str) and (name := entry.strip()):
            entries.setdefault(name.casefold(), name)
    enabled = raw.get("enabled")
    return {
        "enabled": enabled if isinstance(enabled, bool) else True,
        "expandDurationSec": _clamp_int(raw.get("expandDurationSec"), 1, 30, 3),
        "mergeWindowSec": _clamp_int(raw.get("mergeWindowSec"), 0, 60, 5),
        "whitelist": list(entries.values()),
    }


def _normalize_quota_provider(item: Any) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    provider_id = str(item.get("id") or "").strip()
    if not provider_id:
        return None

    source_type = str(item.get("sourceType") or "remote_template").strip().lower()
    if source_type not in _QUOTA_SOURCE_TYPES:
        source_type = "remote_template"

    command = item.get("command")
    if isinstance(command, list):
        norm_command: Any = [str(part) for part in command if str(part)]
    elif isinstance(command, str):
        norm_command = command.strip()
    else:
        norm_command = ""

    extra_cfg = item.get("extraConfig")
    norm_extra: dict[str, Any] = {}
    if isinstance(extra_cfg, dict):
        for k, v in extra_cfg.items():
            if str(k) not in _QUOTA_SECRET_KEYS:
                norm_extra[str(k)] = v

    return {
        "id": provider_id,
        "name": str(item.get("name") or provider_id).strip(),
        "enabled": bool(item.get("enabled", True)),
        "sourceType": source_type,
        "template": str(item.get("template") or "").strip(),
        "baseUrl": str(item.get("baseUrl") or "").strip(),
        "credentialKey": str(item.get("credentialKey") or "").strip(),
        "intervalMinutes": _clamp_int(item.get("intervalMinutes"), 0, 1440, 0),
        "lowThresholdPercent": round(_clamp_float(item.get("lowThresholdPercent"), 0.0, 100.0, 10.0), 1),
        "script": str(item.get("script") or ""),
        "cliPreset": str(item.get("cliPreset") or "").strip().lower(),
        "command": norm_command,
        "extraConfig": norm_extra,
    }


def _normalize_quotas(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    result: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for item in raw:
        norm = _normalize_quota_provider(item)
        if norm is None:
            continue
        pid = norm["id"]
        if pid in seen_ids:
            continue
        seen_ids.add(pid)
        result.append(norm)
    return result

_BG_MIME_MAP = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
    ".gif": "image/gif",
}


def get_resource_path(*parts: str) -> str:
    """Resolve a bundled resource path for both dev runs and PyInstaller onefile."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, *parts)


def _migrate_legacy_app_data(new_dir: str, legacy_dir: str) -> None:
    """Non-destructively migrate legacy FluidCloudWindows user data into LuminaFlux."""
    global _MIGRATED
    if _MIGRATED:
        return
    _MIGRATED = True
    try:
        if os.path.abspath(new_dir) == os.path.abspath(legacy_dir) or not os.path.isdir(legacy_dir):
            return
        new_cfg = os.path.join(new_dir, "config.json")
        if os.path.exists(new_cfg):
            return

        # Copy subdirectories (backgrounds, lyrics_cache) if not already present
        for sub in ("backgrounds", "lyrics_cache"):
            src_sub = os.path.join(legacy_dir, sub)
            dst_sub = os.path.join(new_dir, sub)
            if os.path.isdir(src_sub) and not os.path.exists(dst_sub):
                try:
                    shutil.copytree(src_sub, dst_sub)
                except Exception:
                    pass

        # Copy and patch config.json if present
        legacy_cfg = os.path.join(legacy_dir, "config.json")
        if os.path.isfile(legacy_cfg):
            try:
                with open(legacy_cfg, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    bg_path = data.get("bgImagePath")
                    if isinstance(bg_path, str) and bg_path:
                        legacy_abs = os.path.abspath(legacy_dir)
                        bg_abs = os.path.abspath(bg_path)
                        try:
                            if os.path.commonpath([legacy_abs, bg_abs]) == legacy_abs:
                                rel = os.path.relpath(bg_abs, legacy_abs)
                                migrated_bg = os.path.join(new_dir, rel)
                                if os.path.isfile(migrated_bg):
                                    data["bgImagePath"] = migrated_bg
                        except Exception:
                            pass
                    with open(new_cfg, "w", encoding="utf-8") as f:
                        json.dump(data, f, ensure_ascii=False, indent=2)
            except Exception:
                try:
                    shutil.copy2(legacy_cfg, new_cfg)
                except Exception:
                    pass
    except Exception:
        pass


def get_app_data_dir() -> str:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        base = os.path.join(local_app_data, APP_NAME)
        legacy = os.path.join(local_app_data, LEGACY_APP_NAME)
    else:
        home = os.path.expanduser("~")
        base = os.path.join(home, ".luminaflux")
        legacy = os.path.join(home, ".fluid_cloud_windows")
    os.makedirs(base, exist_ok=True)
    _migrate_legacy_app_data(base, legacy)
    return base


def get_config_path() -> str:
    return os.path.join(get_app_data_dir(), "config.json")


def get_backgrounds_dir() -> str:
    bg_dir = os.path.join(get_app_data_dir(), "backgrounds")
    os.makedirs(bg_dir, exist_ok=True)
    return bg_dir


def _normalize_roi(val: Any) -> dict[str, float]:
    if not isinstance(val, dict):
        return {"cx": 0.5, "cy": 0.5, "zoom": 1.0}
    return {
        "cx": round(_clamp_float(val.get("cx"), 0.0, 1.0, 0.5), 4),
        "cy": round(_clamp_float(val.get("cy"), 0.0, 1.0, 0.5), 4),
        "zoom": round(_clamp_float(val.get("zoom"), 1.0, 4.0, 1.0), 2),
    }


def load_custom_background_data_url(path: str) -> str:
    if not path or not isinstance(path, str) or not os.path.isfile(path):
        return ""
    ext = os.path.splitext(path)[1].lower()
    mime = _BG_MIME_MAP.get(ext, "image/png")
    try:
        with open(path, "rb") as f:
            raw = f.read()
        if not raw:
            return ""
        b64 = base64.b64encode(raw).decode("ascii")
        return f"data:{mime};base64,{b64}"
    except Exception:
        return ""


def save_custom_background_image(src_path: str) -> tuple[str, str]:
    if not src_path or not os.path.isfile(src_path):
        raise FileNotFoundError(f"Background image not found: {src_path}")
    bg_dir = get_backgrounds_dir()
    ext = os.path.splitext(src_path)[1].lower()
    if ext not in _BG_MIME_MAP:
        ext = ".png"
    dest_path = os.path.join(bg_dir, f"custom_bg{ext}")
    src_abs = os.path.abspath(src_path)
    dest_abs = os.path.abspath(dest_path)

    for entry in os.listdir(bg_dir):
        if entry.startswith("custom_bg."):
            candidate = os.path.abspath(os.path.join(bg_dir, entry))
            if candidate != src_abs and os.path.isfile(candidate):
                try:
                    os.remove(candidate)
                except Exception:
                    pass

    if src_abs != dest_abs:
        shutil.copy2(src_abs, dest_abs)
    data_url = load_custom_background_data_url(dest_abs)
    return dest_abs, data_url


def clear_custom_background_image(path: str) -> None:
    bg_dir = os.path.abspath(get_backgrounds_dir())
    if path and isinstance(path, str):
        target = os.path.abspath(path)
        try:
            if os.path.commonpath([bg_dir, target]) == bg_dir and os.path.isfile(target):
                os.remove(target)
        except Exception:
            pass
    try:
        for entry in os.listdir(bg_dir):
            if entry.startswith("custom_bg."):
                candidate = os.path.join(bg_dir, entry)
                if os.path.isfile(candidate):
                    os.remove(candidate)
    except Exception:
        pass


def _clamp_float(val: Any, low: float, high: float, default: float) -> float:
    try:
        f = float(val)
    except Exception:
        return default
    if f != f:  # NaN
        return default
    return max(low, min(high, f))


def _normalize_process_list(val: Any, default: list[str]) -> list[str]:
    if not isinstance(val, (list, tuple, set)):
        return list(default)
    seen: set[str] = set()
    result: list[str] = []
    for item in val:
        name = str(item or "").strip()
        if not name:
            continue
        key = name.lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(name)
    return result


def normalize_config(data: dict[str, Any]) -> dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    raw_dict = data if isinstance(data, dict) else {}
    if raw_dict:
        cfg.update(raw_dict)

    appearance_mode = str(cfg.get("appearanceMode", "system"))
    cfg["appearanceMode"] = appearance_mode if appearance_mode in {"system", "dark", "light"} else "system"

    theme_mode = str(cfg.get("themeMode", "plasma"))
    cfg["themeMode"] = theme_mode if theme_mode in {"plasma", "adaptive", "system"} else "plasma"

    # Migrate legacy glassAlpha -> liquidOpacity when liquidOpacity is absent
    if "liquidOpacity" not in raw_dict and "glassAlpha" in raw_dict:
        cfg["liquidOpacity"] = raw_dict["glassAlpha"]
    elif "liquidOpacity" in raw_dict:
        cfg["liquidOpacity"] = raw_dict["liquidOpacity"]
    elif "glassAlpha" in raw_dict:
        cfg["liquidOpacity"] = raw_dict["glassAlpha"]

    cfg["liquidOpacity"] = round(_clamp_float(cfg.get("liquidOpacity"), 0.0, 1.0, 0.78), 3)
    cfg["glassAlpha"] = cfg["liquidOpacity"]
    cfg["bgOpacity"] = round(_clamp_float(cfg.get("bgOpacity"), 0.0, 1.0, 0.45), 3)

    bg_mode = str(cfg.get("bgImageMode", "none"))
    cfg["bgImageMode"] = bg_mode if bg_mode in {"none", "custom", "cover"} else "none"
    bg_path = cfg.get("bgImagePath", "")
    cfg["bgImagePath"] = str(bg_path) if bg_path else ""
    cfg["bgRoiPill"] = _normalize_roi(cfg.get("bgRoiPill"))
    cfg["bgRoiCard"] = _normalize_roi(cfg.get("bgRoiCard"))

    # Strictly enforce blur >= 1.0 (never 0)
    cfg["blur"] = round(_clamp_float(cfg.get("blur"), 1.0, 20.0, 3.0), 1)
    cfg["liquidDynamic"] = bool(cfg.get("liquidDynamic", True))
    cfg["liquidSpeed"] = round(_clamp_float(cfg.get("liquidSpeed"), 0.05, 1.80, 0.55), 2)
    cfg["refract"] = round(_clamp_float(cfg.get("refract"), 0.10, 1.50, 0.65), 2)
    cfg["dispersion"] = round(_clamp_float(cfg.get("dispersion"), 0.00, 2.00, 0.80), 2)
    cfg["gloss"] = round(_clamp_float(cfg.get("gloss"), 0.20, 2.00, 1.15), 2)
    cfg["frost"] = round(_clamp_float(cfg.get("frost"), 0.00, 0.80, 0.28), 2)
    cfg.pop("waterFill", None)
    cfg.pop("wobbleElasticity", None)
    cfg.pop("spectrumSensitivity", None)
    cfg["pinned"] = bool(cfg.get("pinned", False))
    cfg["showLyricsPanel"] = bool(cfg.get("showLyricsPanel", False))
    cfg["hoverExpand"] = bool(cfg.get("hoverExpand", True))
    cfg["floatEnabled"] = bool(cfg.get("floatEnabled", True))
    cfg["shakeToSkip"] = bool(cfg.get("shakeToSkip", True))
    cfg["reducedMotion"] = bool(cfg.get("reducedMotion", False))
    cfg.pop("orbDefaultEdge", None)

    raw_gm = raw_dict.get("gameMode") if isinstance(raw_dict.get("gameMode"), dict) else {}
    cfg["gameMode"] = {
        "autoDetectFullscreen": bool(raw_gm.get("autoDetectFullscreen", True)),
        "clickThrough": bool(raw_gm.get("clickThrough", True)),
        "includeProcesses": _normalize_process_list(raw_gm.get("includeProcesses"), []),
        "excludeProcesses": (
            _normalize_process_list(raw_gm.get("excludeProcesses"), DEFAULT_GAME_MODE_EXCLUDE)
            if "excludeProcesses" in raw_gm
            else list(DEFAULT_GAME_MODE_EXCLUDE)
        ),
    }

    cfg["notifications"] = normalize_notification_config(raw_dict.get("notifications"))

    pos_x = cfg.get("posX")
    if pos_x is not None:
        try:
            cfg["posX"] = int(round(float(pos_x)))
        except Exception:
            cfg["posX"] = None
    try:
        cfg["posY"] = int(round(float(cfg.get("posY", 10))))
    except Exception:
        cfg["posY"] = 10

    pref = cfg.get("preferredAppId")
    cfg["preferredAppId"] = str(pref) if pref else None
    cfg["quotas"] = _normalize_quotas(cfg.get("quotas"))
    return cfg


def _load_config_unlocked() -> dict[str, Any]:
    path = get_config_path()
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            return normalize_config(raw)
        except Exception:
            pass
    return normalize_config({})


def load_config() -> dict[str, Any]:
    with _CONFIG_LOCK:
        return _load_config_unlocked()


def save_config(updates: dict[str, Any]) -> dict[str, Any]:
    with _CONFIG_LOCK:
        current = _load_config_unlocked()
        if isinstance(updates, dict):
            merged_updates = dict(updates)
            for section in ("gameMode", "notifications"):
                if isinstance(merged_updates.get(section), dict):
                    merged_updates[section] = {**current[section], **merged_updates[section]}
            current.update(merged_updates)
        normalized = normalize_config(current)
        path = get_config_path()
        tmp_path = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
        payload = json.dumps(normalized, ensure_ascii=False, indent=2)
        for attempt in range(4):
            try:
                with open(tmp_path, "w", encoding="utf-8") as f:
                    f.write(payload)
                os.replace(tmp_path, path)
                break
            except PermissionError:
                time.sleep(0.03 * (attempt + 1))
                if attempt == 3:
                    if isinstance(updates, dict) and "notifications" in updates:
                        raise
                    try:
                        with open(path, "w", encoding="utf-8") as f:
                            f.write(payload)
                    except Exception:
                        pass
            finally:
                if os.path.exists(tmp_path):
                    try:
                        os.remove(tmp_path)
                    except Exception:
                        pass
        return normalized


def reset_config() -> dict[str, Any]:
    with _CONFIG_LOCK:
        current = _load_config_unlocked()
        clear_custom_background_image(current.get("bgImagePath", ""))
        normalized = normalize_config(dict(DEFAULT_CONFIG))
        path = get_config_path()
        tmp_path = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
        payload = json.dumps(normalized, ensure_ascii=False, indent=2)
        for attempt in range(4):
            try:
                with open(tmp_path, "w", encoding="utf-8") as f:
                    f.write(payload)
                os.replace(tmp_path, path)
                break
            except PermissionError:
                time.sleep(0.03 * (attempt + 1))
                if attempt == 3:
                    try:
                        with open(path, "w", encoding="utf-8") as f:
                            f.write(payload)
                    except Exception:
                        pass
            finally:
                if os.path.exists(tmp_path):
                    try:
                        os.remove(tmp_path)
                    except Exception:
                        pass
        return normalized


def _get_autostart_command(script_path: str | None = None) -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    if script_path is None:
        project_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        script_path = os.path.join(project_dir, "main.py")
    project_dir = os.path.dirname(os.path.abspath(script_path))
    venv_pythonw = os.path.join(project_dir, ".venv", "Scripts", "pythonw.exe")
    if os.path.isfile(venv_pythonw):
        exe = venv_pythonw
    else:
        py_dir = os.path.dirname(sys.executable)
        pyw = os.path.join(py_dir, "pythonw.exe")
        exe = pyw if os.path.isfile(pyw) else sys.executable
    return f'"{exe}" "{script_path}"'


def get_autostart() -> bool:
    if winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, APP_NAME)
            return bool(val)
    except FileNotFoundError:
        pass
    except Exception:
        return False

    # Check and migrate legacy FluidCloudWindows autostart entry
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
            legacy_val, _ = winreg.QueryValueEx(key, LEGACY_APP_NAME)
            if legacy_val:
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, _get_autostart_command())
                try:
                    winreg.DeleteValue(key, LEGACY_APP_NAME)
                except FileNotFoundError:
                    pass
                return True
    except Exception:
        pass
    return False


def set_autostart(enabled: bool, script_path: str | None = None) -> bool:
    if winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, _get_autostart_command(script_path))
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
            try:
                winreg.DeleteValue(key, LEGACY_APP_NAME)
            except FileNotFoundError:
                pass
        return get_autostart()
    except Exception:
        return get_autostart()
