"""Local Agent quota query engine: CLI commands with built-in claude / codex / antigravity presets."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
import shlex
import shutil
import subprocess
from typing import Any, Callable

from backend.quota_js_runner import QuotaJSRunner
from backend.quota_models import (
    QuotaConfigError,
    QuotaError,
    QuotaScriptError,
    normalize_quota_result,
)

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DEFAULT_CLI_TIMEOUT = 60.0


def _to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# CLI output adapters (stdout JSON -> quota fields)
# ---------------------------------------------------------------------------

def _format_reset_in(reset_time: str) -> str:
    text = str(reset_time or "").strip()
    if not text:
        return ""
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        secs = int((dt - datetime.now(timezone.utc)).total_seconds())
    except ValueError:
        return ""
    if secs <= 0:
        return "Resetting soon"
    total_mins = max(1, (secs + 59) // 60)
    days, rem = divmod(total_mins, 24 * 60)
    hours, mins = divmod(rem, 60)
    if days > 0:
        return f"Resets in {days}d {hours}h"
    if hours > 0:
        return f"Resets in {hours}h {mins}m"
    return f"Resets in {mins}m"


def _window_label(window: str, fallback: str) -> str:
    w = window.lower()
    if w == "5h":
        return "5h limit"
    if w == "weekly":
        return "Weekly limit"
    return fallback or window


def _adapt_antigravity(parsed: Any, _stdout: str) -> dict[str, Any]:
    """`agy usage --json`: groups[].buckets[] with `remaining_fraction`."""
    data: Any = parsed
    if isinstance(parsed, dict) and isinstance(parsed.get("command"), dict):
        data = parsed["command"].get("data")
    groups = data.get("groups") if isinstance(data, dict) else None
    if not isinstance(groups, list):
        raise QuotaScriptError("agy usage output has no quota groups.")

    entries: list[tuple[float, str]] = []
    structured_groups: list[dict[str, Any]] = []
    for group in groups:
        if not isinstance(group, dict):
            continue
        gname = str(group.get("name") or "").strip()
        group_limits: list[dict[str, Any]] = []
        for bucket in group.get("buckets") or []:
            if not isinstance(bucket, dict):
                continue
            frac = _to_float(bucket.get("remaining_fraction"))
            if frac is None:
                continue
            pct = max(0.0, min(100.0, frac * 100.0))
            window = str(bucket.get("window") or "").strip()
            bname = str(bucket.get("name") or "").strip()
            reset_time = str(bucket.get("reset_time") or "").strip()
            label = _window_label(window, bname)
            group_limits.append({
                "label": label,
                "window": window,
                "resetTime": reset_time,
                "resetText": _format_reset_in(reset_time),
                "percent": round(pct, 1),
            })
            entries.append((pct, f"{gname} {window or bname}: {int(round(pct))}%".strip()))
        if group_limits:
            structured_groups.append({"name": gname, "limits": group_limits})

    if not entries or not structured_groups:
        raise QuotaScriptError("agy usage output has no quota buckets.")

    # Prioritize the first model group's 5-hour limit; fall back to its first limit.
    first_limits = structured_groups[0]["limits"]
    primary_limit = next(
        (lim for lim in first_limits if lim["window"].lower() == "5h" or "5h" in lim["label"].lower()),
        first_limits[0],
    )
    return {
        "isValid": True,
        "planName": "Antigravity",
        "percent": primary_limit["percent"],
        "unit": "%",
        "extra": " · ".join(e[1] for e in entries),
        "groups": structured_groups,
    }


def _adapt_claude(parsed: Any, _stdout: str) -> dict[str, Any]:
    """`ccusage blocks --active --json` (active 5-hour billing block)."""
    blocks = parsed.get("blocks") if isinstance(parsed, dict) else None
    if not isinstance(blocks, list):
        raise QuotaScriptError("ccusage output has no `blocks` list.")
    active = next((b for b in blocks if isinstance(b, dict) and b.get("isActive")), None)
    if active is None:
        return {"isValid": True, "planName": "Claude Code", "used": 0, "unit": "tokens", "extra": "当前无活跃 5 小时窗口"}
    cost = _to_float(active.get("costUSD"))
    end = str(active.get("endTime") or "").strip()
    extra = []
    if cost is not None:
        extra.append(f"${cost:.2f}")
    if end:
        extra.append(f"重置 {end}")
    return {
        "isValid": True,
        "planName": "Claude Code",
        "used": _to_float(active.get("totalTokens")) or 0,
        "unit": "tokens",
        "extra": " · ".join(extra),
    }


def _adapt_codex(parsed: Any, _stdout: str) -> dict[str, Any]:
    """`@ccusage/codex daily --json` (latest day)."""
    daily = parsed.get("daily") if isinstance(parsed, dict) else None
    if not isinstance(daily, list):
        raise QuotaScriptError("ccusage codex output has no `daily` list.")
    last = next((d for d in reversed(daily) if isinstance(d, dict)), None)
    if last is None:
        return {"isValid": True, "planName": "Codex", "used": 0, "unit": "tokens", "extra": "今日暂无用量"}
    cost = _to_float(last.get("costUSD"))
    extra = [str(last.get("date") or "").strip()]
    if cost is not None:
        extra.append(f"${cost:.2f}")
    return {
        "isValid": True,
        "planName": "Codex",
        "used": _to_float(last.get("totalTokens")) or 0,
        "unit": "tokens",
        "extra": " · ".join(x for x in extra if x),
    }


CLI_PRESETS: dict[str, dict[str, Any]] = {
    "claude": {
        "id": "claude",
        "name": "Claude Code",
        "command": ["npx", "-y", "ccusage@latest", "blocks", "--active", "--json"],
        "adapter": _adapt_claude,
    },
    "codex": {
        "id": "codex",
        "name": "Codex",
        "command": ["npx", "-y", "@ccusage/codex@latest", "daily", "--json"],
        "adapter": _adapt_codex,
    },
    "antigravity": {
        "id": "antigravity",
        "name": "Antigravity",
        "command": ["agy", "usage", "--json"],
        "adapter": _adapt_antigravity,
    },
}


def list_cli_presets() -> list[dict[str, Any]]:
    """Return UI-safe metadata for built-in CLI quota presets."""
    return [
        {"id": p["id"], "name": p["name"], "command": " ".join(p["command"])}
        for p in CLI_PRESETS.values()
    ]


# ---------------------------------------------------------------------------
# CLI runner
# ---------------------------------------------------------------------------

def _resolve_command(cfg: dict[str, Any], preset: dict[str, Any] | None) -> list[str]:
    raw_cmd = cfg.get("command")
    cmd: list[str] = []
    if isinstance(raw_cmd, list):
        cmd = [str(part) for part in raw_cmd if str(part)]
    elif isinstance(raw_cmd, str) and raw_cmd.strip():
        cmd = shlex.split(raw_cmd, posix=(os.name != "nt"))
    if not cmd and preset is not None:
        cmd = list(preset["command"])
    if not cmd:
        raise QuotaConfigError("local_cli requires a non-empty command or a CLI preset.")
    return cmd


def _run_local_cli(
    cfg: dict[str, Any],
    js_runner: QuotaJSRunner | None = None,
    timeout: float = DEFAULT_CLI_TIMEOUT,
) -> tuple[dict[str, Any], dict[str, Any]]:
    preset_id = str(cfg.get("cliPreset") or "").strip().lower()
    preset = CLI_PRESETS.get(preset_id)
    if preset_id and preset is None:
        raise QuotaConfigError(f"Unknown CLI preset: {preset_id!r}")
    cmd = _resolve_command(cfg, preset)

    # Resolve .cmd/.exe shims (npx, claude, codex ...) since we don't use shell=True.
    resolved = shutil.which(cmd[0])
    if resolved:
        cmd[0] = resolved

    try:
        proc = subprocess.run(
            cmd,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=max(1.0, float(timeout)),
            creationflags=_CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired as exc:
        raise QuotaScriptError(f"Local CLI command timed out after {timeout:.1f}s") from exc
    except OSError as exc:
        raise QuotaScriptError(f"Failed to run local CLI command: {exc}") from exc

    stdout = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()
    raw = {"exitCode": proc.returncode, "stdout": stdout, "stderr": stderr}
    if proc.returncode != 0:
        raise QuotaScriptError(f"Local CLI command failed (exit {proc.returncode}): {stderr or stdout}")

    parsed_json: Any = None
    if stdout:
        try:
            parsed_json = json.loads(stdout)
        except json.JSONDecodeError:
            parsed_json = None

    extractor_script = str(cfg.get("script") or "").strip()
    if extractor_script:
        runner = js_runner or QuotaJSRunner()
        resp_input = parsed_json if parsed_json is not None else stdout
        extracted = runner.run_extractor(extractor_script, resp_input, context={"source": "local_cli"})
        return extracted, raw

    if preset is not None:
        adapter: Callable[[Any, str], dict[str, Any]] = preset["adapter"]
        return adapter(parsed_json, stdout), raw

    if not isinstance(parsed_json, dict):
        raise QuotaScriptError("Local CLI command must output a JSON object (or provide a JS extractor).")
    return parsed_json, raw


def query_local_provider(
    provider_cfg: dict[str, Any],
    js_runner: QuotaJSRunner | None = None,
    timeout: float = DEFAULT_CLI_TIMEOUT,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run a local CLI quota query and return `(normalized_result, raw_response)`."""
    source_type = str(provider_cfg.get("sourceType") or "").strip().lower()
    provider_id = str(provider_cfg.get("id") or "local_provider")
    name = str(provider_cfg.get("name") or provider_id)

    if source_type != "local_cli":
        raise QuotaError(f"Unsupported local quota sourceType: {source_type!r}")

    extracted, raw = _run_local_cli(provider_cfg, js_runner=js_runner, timeout=timeout)
    normalized = normalize_quota_result(
        extracted,
        provider_id=provider_id,
        name=name,
        source_type=source_type,
    )
    return normalized, raw
