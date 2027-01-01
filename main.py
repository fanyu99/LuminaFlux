"""LuminaFlux Windows 桌面浮窗 (pywebview + 事件驱动 SMTC + 同步滚动歌词 + 系统托盘).

支持多音源自动跟随/锁定（QQ音乐、Edge/Chrome 网页、Spotify 等任何接入 Windows SMTC 的应用），
无边框亚克力真透明置顶灵动岛胶囊，配备 Liquid Glass 动态背景与多模式主题配色（霓虹熔岩 / 封面自适应 / Windows 系统主题）。
"""
from __future__ import annotations

import base64
import ctypes
import json
import os
import socket
import subprocess
import sys
import threading
from typing import Any

import webview

from backend.config import (
    clear_custom_background_image,
    get_app_data_dir,
    get_autostart,
    get_resource_path,
    load_config,
    load_custom_background_data_url,
    reset_config,
    save_config,
    save_custom_background_image,
    set_autostart,
)
from backend.credential_store import WindowsCredentialStore
from backend.game_mode import GameModeMonitor
from backend.lyrics_service import LyricsService, make_track_key
from backend.notification_service import NotificationService
from backend.quota_ccswitch import read_ccswitch_quotas
from backend.quota_models import QuotaError
from backend.quota_service import QuotaService
from backend.smtc_service import SMTCService
from backend.theme import get_windows_system_theme
from backend.tray import TrayController
from backend.window_control import (
    bring_window_to_front,
    configure_floating_window,
    configure_settings_window,
    enable_acrylic_backdrop,
    enforce_transparent_dwm_attributes,
    get_cursor_pos,
    get_primary_work_area,
    get_window_rect,
    install_transparent_window_hook,
    is_media_app_window_open,
    is_protected_transparent_hwnd,
    move_and_resize_window,
    move_window_pos,
    reapply_transparent_dwm,
    register_protected_transparent_hwnd,
    set_window_click_through,
    show_native_context_menu,
    shutdown_backdrop,
    start_window_drag,
    toggle_media_app_window,
    update_backdrop_clip as _update_backdrop_clip,
    verify_and_heal_window_dwm,
)

WINDOW_PAD = 24
INITIAL_PILL_W = 362 + WINDOW_PAD * 2
INITIAL_PILL_H = 62 + WINDOW_PAD * 2


_BRAND_ICON_DATA_URL: str | None = None


def _load_brand_icon_data_url() -> str:
    global _BRAND_ICON_DATA_URL
    if _BRAND_ICON_DATA_URL is not None:
        return _BRAND_ICON_DATA_URL
    try:
        ico_path = get_resource_path("assets", "luminaflux.webp")
        if os.path.isfile(ico_path):
            with open(ico_path, "rb") as f:
                encoded = base64.b64encode(f.read()).decode("ascii")
            _BRAND_ICON_DATA_URL = f"data:image/webp;base64,{encoded}"
            return _BRAND_ICON_DATA_URL
    except Exception:
        pass
    _BRAND_ICON_DATA_URL = ""
    return _BRAND_ICON_DATA_URL


def _force_native_black(native: Any) -> None:
    """Paint the WinForms host black on its UI thread (black == transparent glass under DWM)."""
    try:
        from System import Action
        from System.Drawing import Color, Icon

        ico_path = get_resource_path("assets", "luminaflux.ico")

        def _apply() -> None:
            native.BackColor = Color.Black
            if os.path.isfile(ico_path):
                try:
                    native.Icon = Icon(ico_path)
                except Exception:
                    pass
            native.Invalidate(True)

        if getattr(native, "InvokeRequired", False):
            native.Invoke(Action(_apply))
        else:
            _apply()
    except Exception:
        pass

def _patch_pywebview_winforms() -> None:
    """Prevent pywebview from re-enabling DWM Mica backdrop on init or UserPreferenceChanged."""
    try:
        os.environ.setdefault("PYWEBVIEW_GUI", "edgechromium")
        import webview.platforms.winforms as _wf

        if not getattr(_wf, "_luminaflux_dwm_patched", False):
            orig_dwm_set = _wf.DwmSetWindowAttribute

            def _safe_dwm_set(hwnd: Any, attr: int, value: int, size: int = 4) -> Any:
                try:
                    h = int(hwnd)
                    if is_protected_transparent_hwnd(h):
                        if attr == 38:
                            value = 1  # DWMSBT_NONE
                        elif attr == 33:
                            value = 1  # DWMWCP_DONOTROUND
                        elif attr == 34:
                            value = 0xFFFFFFFE  # DWMWA_COLOR_NONE
                        elif attr == 2 and value == 2:
                            return 0
                except Exception:
                    pass
                return orig_dwm_set(hwnd, attr, value, size)

            _wf.DwmSetWindowAttribute = _safe_dwm_set
            _wf._luminaflux_dwm_patched = True

        form_cls = _wf.BrowserView.BrowserForm
        if getattr(form_cls, "_luminaflux_patched", False):
            return

        orig_init = form_cls.__init__
        orig_update_title_bar_theme = form_cls.update_title_bar_theme
        orig_on_system_theme_changed = form_cls.on_system_theme_changed

        def _safe_init(self: Any, window: Any, cache_dir: Any) -> Any:
            res = orig_init(self, window, cache_dir)
            if getattr(window, "transparent", False):
                def _init_transparent_handle(*_args: Any) -> None:
                    try:
                        h = int(self.Handle.ToInt32())
                        register_protected_transparent_hwnd(h)
                        self.BackColor = _wf.Color.Black
                        install_transparent_window_hook(h)
                        enforce_transparent_dwm_attributes(h)
                    except Exception:
                        pass

                _init_transparent_handle()
                try:
                    self.HandleCreated += _init_transparent_handle
                except Exception:
                    pass
            return res

        def _safe_update_title_bar_theme(self: Any) -> Any:
            pywin = getattr(self, "pywebview_window", None)
            if getattr(pywin, "transparent", False):
                try:
                    enforce_transparent_dwm_attributes(int(self.Handle.ToInt32()))
                except Exception:
                    pass
                return None
            return orig_update_title_bar_theme(self)

        def _safe_on_system_theme_changed(self: Any, sender: Any, e: Any) -> Any:
            pywin = getattr(self, "pywebview_window", None)
            if getattr(pywin, "transparent", False):
                try:
                    enforce_transparent_dwm_attributes(int(self.Handle.ToInt32()))
                except Exception:
                    pass
                return None
            return orig_on_system_theme_changed(self, sender, e)

        form_cls.__init__ = _safe_init
        form_cls.update_title_bar_theme = _safe_update_title_bar_theme
        form_cls.on_system_theme_changed = _safe_on_system_theme_changed
        form_cls._luminaflux_patched = True
    except Exception:
        pass


class FluidCloudApp:
    def __init__(self) -> None:
        self.config = load_config()
        self.theme = get_windows_system_theme()
        self.lyrics_service = LyricsService()
        self.smtc = SMTCService(
            on_state_change=self._on_media_state,
            initial_locked_app_id=self.config.get("preferredAppId"),
        )
        self.credential_store = WindowsCredentialStore()
        self.quota_service = QuotaService(
            providers=self.config.get("quotas", []),
            credential_store=self.credential_store,
            on_quotas_updated=self._on_quotas_updated,
        )
        self.quota_service.subscribe_busy(self._on_quota_busy)
        self.window = None
        self.hwnd: int = 0
        self.settings_window = None
        self.settings_hwnd: int = 0
        self._settings_drag_offset: tuple[int, int] | None = None
        self._settings_lock = threading.RLock()
        self.visible: bool = True
        self._backdrop_visible: bool = True
        self._last_lyric_key: str = ""
        self._last_lyrics: dict[str, Any] = {"key": "", "source": "none", "lines": []}
        self._stop_event = threading.Event()
        self._theme_thread: threading.Thread | None = None
        self._native_patched: bool = False
        self._user_pref_handler: Any = None
        self._attach_lock = threading.RLock()
        self._recompose_lock = threading.Lock()
        self._boot_settle_started: bool = False
        self._current_island_mode: str = "pill"
        self._island_edge: str | None = None
        self._pre_game_mode: str = "pill"
        self._game_mode_lock = threading.Lock()
        self._game_mode_status: dict[str, Any] = {
            "active": False,
            "manual": False,
            "reason": "",
            "processName": "",
        }
        self.game_mode = GameModeMonitor(
            get_config=lambda: self.config,
            on_change=self._on_game_mode_change,
            own_pid=os.getpid(),
        )
        self.notifications = NotificationService(self.config["notifications"], self._on_notification_event)
        self.tray = TrayController(
            on_command=self._handle_tray_command,
            get_autostart=get_autostart,
            set_autostart=self._set_autostart_internal,
            initial_theme=self.theme,
            is_media_app_open=self._is_media_app_open,
            is_game_mode=lambda: bool(self._game_mode_status.get("active", False)),
        )

    def _work_area_dict(self) -> dict[str, int]:
        l, t, w, h = get_primary_work_area()
        return {"left": l, "top": t, "width": w, "height": h}

    def _initial_position(self) -> tuple[int, int]:
        l, t, w, h = get_primary_work_area()
        px = self.config.get("posX")
        py = self.config.get("posY", 10)
        if px is None:
            x = l + (w - INITIAL_PILL_W) // 2
            y = t + 8
        else:
            x = max(l - 8, min(l + w - INITIAL_PILL_W + 8, int(px)))
            y = max(t, min(t + h - INITIAL_PILL_H, int(py)))
        return x, y

    def _push_js(self, fn_name: str, *payloads: Any) -> bool:
        if not self.visible and fn_name in ("__onMediaState", "__onLyricsUpdate", "__onSystemTheme"):
            return False
        win = self.window
        if win is None:
            return False
        try:
            data = ", ".join(json.dumps(payload, ensure_ascii=True) for payload in payloads)
            script = f"Boolean(window.{fn_name} && (window.{fn_name}({data}), true));"
            return bool(win.evaluate_js(script))
        except Exception:
            return False

    def _push_settings_js(self, fn_name: str, payload: Any) -> bool:
        win = self.settings_window
        if win is None:
            return False
        try:
            data = json.dumps(payload, ensure_ascii=False).replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
            res = win.evaluate_js(f"Boolean(window.{fn_name} && (window.{fn_name}({data}), true));")
            return bool(res)
        except Exception:
            return False

    def _broadcast_config_sync(self) -> None:
        payload = {
            "config": self.config,
            "customBgDataUrl": load_custom_background_data_url(self.config.get("bgImagePath", "")),
            "autoStart": get_autostart(),
        }
        self._push_js("__onConfigSync", payload)
        self._push_settings_js("__onConfigSync", payload)

    def _on_media_state(self, snapshot: dict[str, Any]) -> bool:
        delivered = self._push_js("__onMediaState", snapshot)
        self._push_settings_js("__onMediaState", snapshot)
        title = (snapshot.get("title") or "").strip()
        artist = (snapshot.get("artist") or "").strip()
        album = (snapshot.get("album") or "").strip()
        if not title:
            return delivered
        key = make_track_key(title, artist, album)
        if key != self._last_lyric_key:
            self._last_lyric_key = key
            cached = self.lyrics_service.get_cached(title, artist, album)
            if cached:
                self._last_lyrics = cached
                self._push_js("__onLyricsUpdate", cached)
            else:
                self.lyrics_service.fetch_async(title, artist, album, self._on_lyrics_loaded)
        return delivered

    def _on_lyrics_loaded(self, payload: dict[str, Any]) -> None:
        if payload.get("key") == self._last_lyric_key:
            self._last_lyrics = payload
            self._push_js("__onLyricsUpdate", payload)

    def _on_quotas_updated(self, quotas: list[dict[str, Any]]) -> None:
        self._push_js("__onQuotasUpdate", quotas)
        self._push_settings_js("__onQuotasUpdate", quotas)
        win = self.window
        if win is not None:
            try:
                data = json.dumps(quotas, ensure_ascii=False).replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
                win.evaluate_js(
                    f"Boolean(window.FluidCloudAPI && window.FluidCloudAPI.updateQuotas && (window.FluidCloudAPI.updateQuotas({data}), true));"
                )
            except Exception:
                pass

    def _on_quota_busy(self, event: dict[str, Any]) -> None:
        self._push_js("__onQuotaBusy", event)
        self._push_settings_js("__onQuotaBusy", event)

    def _on_notification_event(self, method: str, payload: Any) -> None:
        if self._stop_event.is_set():
            return
        if method == "notificationSettingsChanged":
            window = self.settings_window
            if window is not None and window.events.loaded.is_set():
                self._push_settings_js("__onNotificationSettingsChanged", payload)
            return
        win = self.window
        if win is None or not win.events.loaded.is_set():
            return
        if method == "clearNotification" and payload is None:
            self._push_js("FluidCloudAPI?.clearNotification")
        else:
            self._push_js(f"FluidCloudAPI?.{method}", payload)

    def _start_notifications(self) -> None:
        native = getattr(self.window, "native", None)
        if native is None or self._stop_event.is_set() or not self.config["notifications"]["enabled"]:
            return
        try:
            if native.InvokeRequired:
                from System import Action

                native.BeginInvoke(Action(self.notifications.start))
            else:
                self.notifications.start()
        except Exception:
            pass

    def _apply_notification_config(self) -> None:
        self.notifications.set_config(self.config["notifications"])
        self._start_notifications()

    def get_notification_settings(self, retry: bool = False) -> dict[str, Any]:
        if retry:
            self.notifications.retry()
            self._start_notifications()
        return self.notifications.get_settings_status()

    def open_notification_settings(self, page: str) -> bool:
        paths = {"notifications": "ms-settings:notifications", "access": "ms-settings:privacy-notifications"}
        uri = paths.get(page)
        if not uri:
            return False
        try:
            os.startfile(uri)
        except OSError:
            return False
        return True

    def _compute_default_backdrop_visible(self) -> bool:
        liquid_op = float(self.config.get("liquidOpacity", self.config.get("glassAlpha", 0.78)))
        if liquid_op > 0.001:
            return True
        bg_op = float(self.config.get("bgOpacity", 0.45))
        bg_mode = str(self.config.get("bgImageMode", "none"))
        if bg_op > 0.001 and bg_mode != "none":
            if bg_mode == "custom" and self.config.get("bgImagePath"):
                return True
            if bg_mode == "cover":
                return True
        return False

    def update_backdrop(
        self,
        glass_alpha: float | None = None,
        blur: float | None = None,
        visible: bool | None = None,
    ) -> None:
        if not self.hwnd:
            return
        ga = (
            float(self.config.get("liquidOpacity", self.config.get("glassAlpha", 0.78)))
            if glass_alpha is None
            else float(glass_alpha)
        )
        bl = self.config.get("blur", 3.0) if blur is None else float(blur)
        if visible is None:
            eff_visible = self._compute_default_backdrop_visible()
        else:
            eff_visible = bool(visible)
        self._backdrop_visible = eff_visible
        # Map 0.0..1.0 -> DWM alpha ~14..124 so transparency stays balanced
        dwm_alpha = max(0, min(145, int(round(14 + ga * 110)))) if eff_visible else 0
        appearance_mode = self.config.get("appearanceMode", "system")
        eff_is_dark = (
            False if appearance_mode == "light"
            else True if appearance_mode == "dark"
            else bool(self.theme.get("isDark", True))
        )
        enable_acrylic_backdrop(
            self.hwnd,
            is_dark=eff_is_dark,
            alpha=dwm_alpha,
            blur_strength=max(1.0, bl),
            visible=eff_visible,
        )

    def _theme_watch_loop(self) -> None:
        while not self._stop_event.wait(3.0):
            try:
                latest = get_windows_system_theme()
                if latest.get("signature") != self.theme.get("signature"):
                    self.theme = latest
                    self._push_js("__onSystemTheme", latest)
                    self._push_settings_js("__onSystemTheme", latest)
                    self.tray.update_theme(latest)
                    self.update_backdrop()
                if self.hwnd and self.visible:
                    verify_and_heal_window_dwm(
                        self.hwnd,
                        blur_strength=float(self.config.get("blur", 3.0)),
                        visible=self._backdrop_visible,
                        force_recreate_composition=False,
                    )
            except Exception:
                pass

    def _set_autostart_internal(self, enabled: bool) -> bool:
        res = set_autostart(bool(enabled), os.path.abspath(__file__))
        self._broadcast_config_sync()
        return res

    def _is_media_app_open(self) -> bool:
        snap = self.smtc.get_snapshot(include_cover=False)
        return is_media_app_window_open(snap.get("appId") or "")

    def _set_webview_memory_target(self, visible: bool) -> None:
        """Let WebView2 release optional caches while the native window is hidden."""
        try:
            from System import Action
            from Microsoft.Web.WebView2.Core import CoreWebView2MemoryUsageTargetLevel

            native = self.window.native

            def apply() -> None:
                try:
                    core = native.browser.webview.CoreWebView2
                    core.MemoryUsageTargetLevel = (
                        CoreWebView2MemoryUsageTargetLevel.Normal if visible
                        else CoreWebView2MemoryUsageTargetLevel.Low
                    )
                except Exception:
                    pass

            if native.InvokeRequired:
                native.Invoke(Action(apply))
            else:
                apply()
        except Exception:
            pass

    def _set_window_visible(self, visible: bool) -> None:
        if not self.window:
            return
        previous = self.visible
        try:
            if visible:
                self.visible = True
                self._set_webview_memory_target(True)
                self._push_js("__onWindowVisibility", {
                    "visible": True,
                    "payload": {
                        "media": self.smtc.get_snapshot(include_cover=True),
                        "lyrics": self._last_lyrics,
                        "theme": self.theme,
                    },
                })
                self.window.show()
            else:
                self._push_js("__onWindowVisibility", {"visible": False})
                self.window.hide()
                self.visible = False
                self._set_webview_memory_target(False)
        except Exception:
            self.visible = previous
            self._set_webview_memory_target(previous)
            self._push_js("__onWindowVisibility", {"visible": previous})

    def _handle_tray_command(self, cmd: str) -> None:
        if cmd == "toggle_visible":
            self._set_window_visible(not self.visible)
        elif cmd == "open_app":
            snap = self.smtc.get_snapshot(include_cover=False)
            toggle_media_app_window(snap.get("appId") or "")
        elif cmd == "restart":
            env = os.environ.copy()
            if getattr(sys, "frozen", False):
                command = [sys.executable]
                cwd = os.path.dirname(sys.executable)
                env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
            else:
                script_path = os.path.abspath(__file__)
                command = [sys.executable, script_path]
                cwd = os.path.dirname(script_path)
            try:
                subprocess.Popen(command, cwd=cwd, env=env)
            except OSError as exc:
                print(f"[Restart] {exc}")
                return
            self.shutdown()
            if self.window:
                try:
                    self.window.destroy()
                except Exception:
                    pass
        elif cmd == "open_settings":
            self.open_settings_window()
        elif cmd == "toggle_game_mode":
            self.game_mode.toggle_manual()
        elif cmd == "quit":
            self.shutdown()
            if self.window:
                try:
                    self.window.destroy()
                except Exception:
                    pass
        else:
            if self.window and not self.visible:
                self._set_window_visible(True)
            self._push_js("__onTrayCommand", cmd)

    def _on_shell_recompose(self, hwnd: int, force_recreate: bool) -> None:
        if self._stop_event.is_set() or not hwnd:
            return
        if not self._recompose_lock.acquire(blocking=False):
            return
        try:
            verify_and_heal_window_dwm(
                hwnd,
                blur_strength=float(self.config.get("blur", 3.0)),
                visible=self._backdrop_visible,
                force_recreate_composition=bool(force_recreate),
            )
            native = getattr(self.window, "native", None) if self.window is not None else None
            if native is not None:
                _force_native_black(native)
        except Exception:
            pass
        finally:
            self._recompose_lock.release()

    def _boot_settle_loop(self) -> None:
        for delay in (0.5, 1.5, 3.5, 8.0):
            if self._stop_event.wait(delay):
                return
            if self.hwnd:
                self._on_shell_recompose(self.hwnd, False)

    def _on_user_preference_changed(self, _sender: Any, _args: Any) -> None:
        if self._stop_event.is_set() or not self.hwnd:
            return
        self._on_shell_recompose(self.hwnd, False)

    def attach_window(self, win: Any) -> None:
        with self._attach_lock:
            self.window = win
            try:
                native = getattr(win, "native", None)
                if native is not None and hasattr(native, "Handle"):
                    if not self._native_patched:
                        try:
                            from Microsoft.Win32 import SystemEvents

                            try:
                                SystemEvents.UserPreferenceChanged -= native.on_system_theme_changed
                            except Exception:
                                pass
                            self._user_pref_handler = self._on_user_preference_changed
                            SystemEvents.UserPreferenceChanged += self._user_pref_handler
                        except Exception:
                            pass
                        self._native_patched = True

                    hwnd_box = [0]

                    def _prepare_on_ui() -> None:
                        try:
                            from System.Drawing import Color, Icon

                            h = int(native.Handle.ToInt32())
                            hwnd_box[0] = h
                            native.BackColor = Color.Black
                            ico_path = get_resource_path("assets", "luminaflux.ico")
                            if os.path.isfile(ico_path):
                                try:
                                    native.Icon = Icon(ico_path)
                                except Exception:
                                    pass
                            register_protected_transparent_hwnd(h)
                            install_transparent_window_hook(h, on_recompose=self._on_shell_recompose)
                            enforce_transparent_dwm_attributes(h)
                            native.Invalidate(True)
                        except Exception:
                            pass

                    if getattr(native, "InvokeRequired", False):
                        from System import Action

                        native.Invoke(Action(_prepare_on_ui))
                    else:
                        _prepare_on_ui()

                    if hwnd_box[0]:
                        self.hwnd = hwnd_box[0]
                        configure_floating_window(
                            self.hwnd,
                            is_dark=bool(self.theme.get("isDark", True)),
                            radius_px=31,
                            blur_strength=float(self.config.get("blur", 3.0)),
                            pad_px=WINDOW_PAD,
                        )
                        self.update_backdrop()
                        if not self._boot_settle_started:
                            self._boot_settle_started = True
                            threading.Thread(target=self._boot_settle_loop, name="BootSettle", daemon=True).start()
            except Exception:
                pass

    def _on_game_mode_change(self, status: dict[str, Any]) -> None:
        with self._game_mode_lock:
            prev_active = bool(self._game_mode_status.get("active", False))
            active = bool(status.get("active", False))
            self._game_mode_status = dict(status)

            gm_cfg = self.config.get("gameMode") if isinstance(self.config.get("gameMode"), dict) else {}
            click_through = active and bool(gm_cfg.get("clickThrough", True))
            if self.hwnd:
                set_window_click_through(self.hwnd, click_through)
            self.smtc.set_low_power_mode(active)

            target_mode = self._current_island_mode
            if active and not prev_active:
                self._pre_game_mode = self._current_island_mode or "pill"
                target_mode = "bubble"
            elif not active and prev_active:
                target_mode = self._pre_game_mode or "pill"

            payload = {
                **status,
                "clickThrough": click_through,
                "targetMode": target_mode,
            }
        island_mode_updated = active != prev_active and self._push_js(
            "FluidCloudAPI?.setIslandMode", target_mode, self._island_edge, active,
        )
        main_payload = dict(payload)
        if island_mode_updated or active == prev_active:
            main_payload.pop("targetMode", None)
        self._push_js("__onGameMode", main_payload)
        self._push_settings_js("__onGameMode", payload)

    def start_services(self) -> None:
        self.smtc.start(timeout=3.5)
        self.quota_service.start()
        self.tray.start()
        self.game_mode.start()
        self._theme_thread = threading.Thread(target=self._theme_watch_loop, name="ThemeWatcher", daemon=True)
        self._theme_thread.start()

    def _attach_settings_window(self, win: Any) -> None:
        try:
            native = getattr(win, "native", None)
            if native is None or not hasattr(native, "Handle"):
                return
            hwnd_box = [0]

            def _prepare_on_ui() -> None:
                try:
                    from System.Drawing import Color, Icon

                    h = int(native.Handle.ToInt32())
                    hwnd_box[0] = h
                    native.BackColor = Color.Black
                    ico_path = get_resource_path("assets", "luminaflux.ico")
                    if os.path.isfile(ico_path):
                        try:
                            native.Icon = Icon(ico_path)
                        except Exception:
                            pass
                    configure_settings_window(h)
                    native.Invalidate(True)
                except Exception:
                    pass

            if getattr(native, "InvokeRequired", False):
                from System import Action

                native.Invoke(Action(_prepare_on_ui))
            else:
                _prepare_on_ui()

            if hwnd_box[0]:
                self.settings_hwnd = hwnd_box[0]
        except Exception:
            pass

    def _on_settings_closed(self) -> None:
        with self._settings_lock:
            self.settings_window = None
            self.settings_hwnd = 0

    def open_settings_window(self) -> dict[str, Any]:
        with self._settings_lock:
            existing = self.settings_window
            if existing is not None:
                try:
                    existing.show()
                    bring_window_to_front(self.settings_hwnd)
                    return {"ok": True, "reused": True}
                except Exception:
                    self.settings_window = None
                    self.settings_hwnd = 0

            l, t, wa_w, wa_h = get_primary_work_area()
            w = min(980, max(700, wa_w - 64))
            h = min(720, max(540, wa_h - 64))
            x = l + (wa_w - w) // 2
            y = t + (wa_h - h) // 2
            html_path = get_resource_path("frontend", "settings.html")
            sw = webview.create_window(
                "LuminaFlux 设置",
                url=html_path,
                js_api=_SettingsBridgeProxy(self),
                width=w,
                height=h,
                min_size=(680, 520),
                x=x,
                y=y,
                frameless=True,
                transparent=True,
                easy_drag=False,
                shadow=False,
                resizable=True,
                on_top=False,
                background_color="#000000",
            )
            sw.events.before_show += lambda: self._attach_settings_window(sw)
            sw.events.shown += lambda: self._attach_settings_window(sw)
            sw.events.loaded += lambda: self._attach_settings_window(sw)
            sw.events.closed += self._on_settings_closed
            self.settings_window = sw
            return {"ok": True, "reused": False}

    def close_settings_window(self) -> bool:
        with self._settings_lock:
            sw = self.settings_window
            self.settings_window = None
            self.settings_hwnd = 0
        if sw is None:
            return False
        try:
            sw.destroy()
            return True
        except Exception:
            return False

    def start_settings_drag(self) -> bool:
        return start_window_drag(self.settings_hwnd)

    def begin_settings_drag(self) -> bool:
        cursor = get_cursor_pos()
        if not cursor or not self.settings_hwnd:
            self._settings_drag_offset = None
            return False
        wx, wy, _, _ = get_window_rect(self.settings_hwnd)
        self._settings_drag_offset = (cursor[0] - wx, cursor[1] - wy)
        return True

    def drag_settings_move(self) -> bool:
        offset = self._settings_drag_offset
        if not offset or not self.settings_hwnd:
            return False
        cursor = get_cursor_pos()
        if not cursor:
            return False
        nx = cursor[0] - offset[0]
        ny = max(-10, cursor[1] - offset[1])
        return move_window_pos(self.settings_hwnd, nx, ny)

    def end_settings_drag(self) -> bool:
        self._settings_drag_offset = None
        return True

    def get_settings_payload(self) -> dict[str, Any]:
        return {
            "config": self.config,
            "customBgDataUrl": load_custom_background_data_url(self.config.get("bgImagePath", "")),
            "brandIconDataUrl": _load_brand_icon_data_url(),
            "autoStart": get_autostart(),
            "theme": self.theme,
            "media": self.smtc.get_snapshot(include_cover=True),
            "gameModeStatus": self.game_mode.get_status(),
            "quotas": self.quota_service.get_latest_quotas(),
            "quotaPresets": self.quota_service.list_presets(),
            "cliPresets": self.quota_service.list_cli_presets(),
        }

    def reset_all_config(self) -> dict[str, Any]:
        for item in self.config.get("quotas", []):
            cred_key = str(item.get("credentialKey") or "").strip() if isinstance(item, dict) else ""
            if cred_key:
                try:
                    self.credential_store.delete_secret(cred_key)
                except Exception:
                    pass
        self.config = reset_config()
        self.quota_service.set_providers(self.config.get("quotas", []))
        self._apply_notification_config()
        self.update_backdrop()
        self._broadcast_config_sync()
        return {
            "ok": True,
            "config": self.config,
            "customBgDataUrl": "",
            "autoStart": get_autostart(),
        }

    def shutdown(self) -> None:
        self._stop_event.set()
        self.notifications.stop()
        self.game_mode.stop()
        if self.hwnd:
            set_window_click_through(self.hwnd, False)
        self.close_settings_window()
        if self._user_pref_handler is not None:
            try:
                from Microsoft.Win32 import SystemEvents

                SystemEvents.UserPreferenceChanged -= self._user_pref_handler
            except Exception:
                pass
            self._user_pref_handler = None
        self.quota_service.stop()
        self.smtc.stop()
        self.tray.stop()
        shutdown_backdrop()

    # =========================================================================
    # JS Bridge API (exposed to pywebview frontend)
    # =========================================================================
    def get_initial_payload(self) -> dict[str, Any]:
        snap = self.smtc.get_snapshot(include_cover=True)
        title = (snap.get("title") or "").strip()
        artist = (snap.get("artist") or "").strip()
        if title:
            key = make_track_key(title, artist, snap.get("album") or "")
            self._last_lyric_key = key
            cached = self.lyrics_service.get_cached(title, artist, snap.get("album") or "")
            if cached:
                self._last_lyrics = cached
            else:
                self.lyrics_service.fetch_async(title, artist, snap.get("album") or "", self._on_lyrics_loaded)
        rect = get_window_rect(self.hwnd) if self.hwnd else (0, 8, INITIAL_PILL_W, INITIAL_PILL_H)
        return {
            "visible": self.visible,
            "media": snap,
            "lyrics": self._last_lyrics,
            "quotas": self.quota_service.get_latest_quotas(),
            "notifications": self.notifications.get_state(),
            "theme": self.theme,
            "config": self.config,
            "customBgDataUrl": load_custom_background_data_url(self.config.get("bgImagePath", "")),
            "autoStart": get_autostart(),
            "workArea": self._work_area_dict(),
            "rect": {"x": rect[0], "y": rect[1], "w": rect[2], "h": rect[3]},
            "gameModeStatus": self.game_mode.get_status(),
        }

    def get_media_state(self, known_cover_hash: str | None = None) -> dict[str, Any]:
        return self.smtc.get_snapshot(include_cover=True, known_cover_hash=known_cover_hash)

    def get_system_theme(self) -> dict[str, Any]:
        self.theme = get_windows_system_theme()
        return self.theme

    def play_pause(self) -> dict[str, Any]:
        return self.smtc.play_pause()

    def next_track(self) -> dict[str, Any]:
        return self.smtc.next_track()

    def prev_track(self) -> dict[str, Any]:
        return self.smtc.prev_track()

    def seek_to(self, seconds: float) -> dict[str, Any]:
        return self.smtc.seek_to(seconds)

    def select_source(self, app_id: str | None) -> dict[str, Any]:
        self.config = save_config({"preferredAppId": app_id})
        return self.smtc.select_source(app_id)

    def open_active_app(self) -> dict[str, Any]:
        snap = self.smtc.get_snapshot(include_cover=False)
        return toggle_media_app_window(snap.get("appId") or "")

    def handle_notification_action(self, app_id: str, action: str, revision: int | None = None) -> dict[str, Any]:
        return self.notifications.handle_action(app_id, action, revision)

    def update_config(self, partial: dict[str, Any]) -> dict[str, Any]:
        self.config = save_config(partial)
        if isinstance(partial, dict) and "quotas" in partial:
            self.quota_service.set_providers(self.config.get("quotas", []))
        if isinstance(partial, dict) and "notifications" in partial:
            self._apply_notification_config()
        if isinstance(partial, dict) and any(
            k in partial
            for k in ("liquidOpacity", "glassAlpha", "bgOpacity", "bgImageMode", "bgImagePath", "blur", "appearanceMode")
        ):
            self.update_backdrop(
                self.config.get("liquidOpacity", self.config.get("glassAlpha")),
                self.config.get("blur"),
            )
        if isinstance(partial, dict) and "gameMode" in partial:
            gm_cfg = self.config.get("gameMode") if isinstance(self.config.get("gameMode"), dict) else {}
            with self._game_mode_lock:
                if self._game_mode_status.get("active") and self.hwnd:
                    set_window_click_through(self.hwnd, bool(gm_cfg.get("clickThrough", True)))
            self.game_mode.refresh_config()
        self._broadcast_config_sync()
        return self.config

    def get_quotas(self) -> list[dict[str, Any]]:
        return self.quota_service.get_latest_quotas()

    def refresh_quotas(self, provider_id: str | None = None) -> list[dict[str, Any]] | dict[str, Any] | None:
        if provider_id:
            return self.quota_service.refresh_provider(str(provider_id))
        return self.quota_service.refresh_all(force=True)

    def test_quota_provider(self, provider_cfg: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(provider_cfg, dict):
            return {"ok": False, "result": None, "rawResponse": None, "error": "Invalid provider config", "durationMs": 0}
        return self.quota_service.test_provider(provider_cfg)

    def list_quota_presets(self) -> dict[str, list[dict[str, Any]]]:
        return {
            "remotePresets": self.quota_service.list_presets(),
            "cliPresets": self.quota_service.list_cli_presets(),
        }

    def import_ccswitch_quotas(self, db_path: str | None = None) -> dict[str, Any]:
        """Import usage-query configs from CC Switch; secrets go to the credential store."""
        try:
            found = read_ccswitch_quotas(db_path or None)
        except QuotaError as exc:
            return {"ok": False, "error": str(exc), "imported": 0}
        except Exception as exc:
            return {"ok": False, "error": f"导入失败：{exc}", "imported": 0}
        try:
            for item in found:
                cfg = item["config"]
                self.credential_store.set_credentials(cfg["credentialKey"], item["credentials"])
            imported_ids = {item["config"]["id"] for item in found}
            kept = [
                p for p in self.config.get("quotas", [])
                if str(p.get("id")) not in imported_ids
            ]
            self.update_config({"quotas": kept + [item["config"] for item in found]})
            return {"ok": True, "imported": len(found), "names": [i["config"]["name"] for i in found]}
        except Exception as exc:
            return {"ok": False, "error": f"导入失败：{exc}", "imported": 0}

    def set_quota_credential(self, credential_key: str, secrets: dict[str, Any]) -> dict[str, Any]:
        try:
            key = str(credential_key)
            self.credential_store.set_credentials(key, secrets)
            for p in self.config.get("quotas", []):
                if p.get("enabled", True) and str(p.get("credentialKey") or "") == key:
                    self.quota_service.refresh_provider_async(str(p["id"]))
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def delete_quota_credential(self, credential_key: str) -> dict[str, Any]:
        try:
            self.credential_store.delete_secret(str(credential_key))
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def has_quota_credential(self, credential_key: str) -> bool:
        try:
            return bool(self.credential_store.has_secret(str(credential_key)))
        except Exception:
            return False

    def choose_bg_image(self, from_settings: bool = False) -> dict[str, Any]:
        win = (self.settings_window if (from_settings and self.settings_window is not None) else self.window)
        if win is None:
            return {"ok": False, "error": "no_window"}
        try:
            dialog_type = getattr(getattr(webview, "FileDialog", None), "OPEN", getattr(webview, "OPEN_DIALOG", 10))
            result = win.create_file_dialog(
                dialog_type,
                allow_multiple=False,
                file_types=(
                    "图片文件 (*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.gif)",
                    "所有文件 (*.*)",
                ),
            )
            if not result:
                return {"ok": False, "cancelled": True}
            src_path = result[0] if isinstance(result, (list, tuple)) else str(result)
            dest_path, data_url = save_custom_background_image(src_path)
            self.config = save_config({
                "bgImagePath": dest_path,
                "bgImageMode": "custom",
                "bgRoiPill": {"cx": 0.5, "cy": 0.5, "zoom": 1.0},
                "bgRoiCard": {"cx": 0.5, "cy": 0.5, "zoom": 1.0},
            })
            self.update_backdrop()
            self._broadcast_config_sync()
            return {"ok": True, "dataUrl": data_url, "config": self.config}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def clear_bg_image(self) -> dict[str, Any]:
        clear_custom_background_image(self.config.get("bgImagePath", ""))
        self.config = save_config({
            "bgImagePath": "",
            "bgImageMode": "none",
            "bgRoiPill": {"cx": 0.5, "cy": 0.5, "zoom": 1.0},
            "bgRoiCard": {"cx": 0.5, "cy": 0.5, "zoom": 1.0},
        })
        self.update_backdrop()
        self._broadcast_config_sync()
        return {"ok": True, "config": self.config}

    def set_backdrop_visible(self, visible: bool) -> bool:
        self._backdrop_visible = bool(visible)
        self.update_backdrop(visible=self._backdrop_visible)
        return self._backdrop_visible

    def set_autostart(self, enabled: bool) -> bool:
        return self._set_autostart_internal(enabled)

    def set_window_bounds(
        self,
        x: float,
        y: float,
        width: float,
        height: float,
        radius: float | None = 26,
        pad: float | None = None,
        clip: dict[str, Any] | list[float] | None = None,
    ) -> bool:
        if self.hwnd:
            w = int(round(width))
            h = int(round(height))
            r = int(round(radius)) if radius is not None else None
            p = WINDOW_PAD if pad is None else int(round(pad))
            clip_rect: tuple[float, float, float, float] | None = None
            if isinstance(clip, (list, tuple)) and len(clip) == 4:
                clip_rect = (float(clip[0]), float(clip[1]), float(clip[2]), float(clip[3]))
            elif isinstance(clip, dict) and all(k in clip for k in ("x", "y", "w", "h")):
                clip_rect = (float(clip["x"]), float(clip["y"]), float(clip["w"]), float(clip["h"]))
            move_and_resize_window(
                self.hwnd,
                int(round(x)),
                int(round(y)),
                w,
                h,
                radius_px=r,
                pad_px=p,
                clip_rect=clip_rect,
            )
            return True
        return False

    def update_backdrop_clip(self, x: float, y: float, w: float, h: float, radius: float) -> None:
        if self.hwnd:
            _update_backdrop_clip(self.hwnd, float(x), float(y), float(w), float(h), float(radius))

    def get_window_rect(self) -> dict[str, Any]:
        x, y, w, h = get_window_rect(self.hwnd)
        return {"x": x, "y": y, "w": w, "h": h, "workArea": self._work_area_dict()}

    def reset_position(self) -> dict[str, int]:
        l, t, wa_w, _ = get_primary_work_area()
        _, _, cur_w, cur_h = get_window_rect(self.hwnd)
        w = cur_w or INITIAL_PILL_W
        h = cur_h or INITIAL_PILL_H
        x = l + (wa_w - w) // 2
        y = t + 8
        move_and_resize_window(
            self.hwnd,
            x,
            y,
            w,
            h,
            radius_px=31 if h <= (72 + WINDOW_PAD * 2) else 26,
            pad_px=WINDOW_PAD,
        )
        self.config = save_config({"posX": None, "posY": 8})
        return {"x": x, "y": y, "w": w, "h": h}

    def set_island_mode_state(self, mode: str) -> str:
        with self._game_mode_lock:
            if mode in ("pill", "expanded", "bubble"):
                self._current_island_mode = mode
            return self._current_island_mode

    def snap_to_edge(self, edge: str, x: float | None = None, y: float | None = None) -> dict[str, Any]:
        valid = edge if edge in ("left", "right", "top", "bottom") else "right"
        self._island_edge = valid
        if x is not None and y is not None:
            self.config = save_config({
                "posX": int(round(x)),
                "posY": int(round(y)),
            })
        return {"ok": True, "edge": valid}

    def open_context_menu(self, x: float | None = None, y: float | None = None) -> str | None:
        if not self.hwnd:
            return None
        is_gm = bool(self._game_mode_status.get("active", False))
        items = [
            {"id": "mode_pill", "label": "胶囊态"},
            {"id": "mode_expanded", "label": "展开卡片"},
            {"id": "toggle_game_mode", "label": "游戏模式", "checked": is_gm},
            {"separator": True},
            {"id": "open_settings", "label": "设置"},
            {"id": "reset_position", "label": "重置位置到顶部居中"},
            {"separator": True},
            {"id": "quit", "label": "退出"},
        ]
        cmd = show_native_context_menu(self.hwnd, items, x, y)
        if cmd:
            threading.Thread(target=self._handle_tray_command, args=(cmd,), daemon=True).start()
        return cmd

    def set_game_mode(self, enabled: bool) -> dict[str, Any]:
        return self.game_mode.set_manual(bool(enabled))

    def get_game_mode_status(self) -> dict[str, Any]:
        return self.game_mode.get_status()

    def hide_window(self) -> None:
        self._set_window_visible(False)

    def quit_app(self) -> None:
        self._handle_tray_command("quit")

class _BridgeProxy:
    def __init__(self, app: FluidCloudApp) -> None:
        self._app = app

    def get_initial_payload(self): return self._app.get_initial_payload()
    def get_media_state(self, known_cover_hash=None): return self._app.get_media_state(known_cover_hash)
    def get_system_theme(self): return self._app.get_system_theme()
    def play_pause(self): return self._app.play_pause()
    def next_track(self): return self._app.next_track()
    def prev_track(self): return self._app.prev_track()
    def seek_to(self, seconds): return self._app.seek_to(seconds)
    def select_source(self, app_id): return self._app.select_source(app_id)
    def open_active_app(self): return self._app.open_active_app()
    def handleNotificationAction(self, app_id, action, revision=None): return self._app.handle_notification_action(app_id, action, revision)
    def handle_notification_action(self, app_id, action, revision=None): return self._app.handle_notification_action(app_id, action, revision)
    def getNotificationState(self): return self._app.notifications.get_capsule_state()
    def get_notification_state(self): return self._app.notifications.get_state()
    def update_config(self, partial): return self._app.update_config(partial)
    def choose_bg_image(self): return self._app.choose_bg_image()
    def clear_bg_image(self): return self._app.clear_bg_image()
    def set_backdrop_visible(self, visible): return self._app.set_backdrop_visible(visible)
    def set_autostart(self, enabled): return self._app.set_autostart(enabled)
    def set_window_bounds(self, x, y, w, h, radius=26, pad=None, clip=None): return self._app.set_window_bounds(x, y, w, h, radius, pad, clip)
    def update_backdrop_clip(self, x, y, w, h, radius): return self._app.update_backdrop_clip(x, y, w, h, radius)
    def get_window_rect(self): return self._app.get_window_rect()
    def reset_position(self): return self._app.reset_position()
    def open_settings_window(self): return self._app.open_settings_window()
    def set_island_mode_state(self, mode): return self._app.set_island_mode_state(mode)
    def snap_to_edge(self, edge, x=None, y=None): return self._app.snap_to_edge(edge, x, y)
    def open_context_menu(self, x=None, y=None): return self._app.open_context_menu(x, y)
    def set_game_mode(self, enabled): return self._app.set_game_mode(enabled)
    def get_game_mode_status(self): return self._app.get_game_mode_status()
    def get_quotas(self): return self._app.get_quotas()
    def refresh_quotas(self, provider_id=None): return self._app.refresh_quotas(provider_id)
    def test_quota_provider(self, provider_cfg): return self._app.test_quota_provider(provider_cfg)
    def testQuotaProvider(self, provider_cfg): return self._app.test_quota_provider(provider_cfg)
    def list_quota_presets(self): return self._app.list_quota_presets()
    def set_quota_credential(self, credential_key, secrets): return self._app.set_quota_credential(credential_key, secrets)
    def delete_quota_credential(self, credential_key): return self._app.delete_quota_credential(credential_key)
    def has_quota_credential(self, credential_key): return self._app.has_quota_credential(credential_key)
    def import_ccswitch_quotas(self, db_path=None): return self._app.import_ccswitch_quotas(db_path)
    def hide_window(self): return self._app.hide_window()
    def quit_app(self): return self._app.quit_app()


class _SettingsBridgeProxy:
    def __init__(self, app: FluidCloudApp) -> None:
        self._app = app

    def get_settings_payload(self): return self._app.get_settings_payload()
    def update_config(self, partial): return self._app.update_config(partial)
    def get_notification_settings(self, retry=False): return self._app.get_notification_settings(retry)
    def open_notification_settings(self, page): return self._app.open_notification_settings(page)
    def get_quotas(self): return self._app.get_quotas()
    def refresh_quotas(self, provider_id=None): return self._app.refresh_quotas(provider_id)
    def test_quota_provider(self, provider_cfg): return self._app.test_quota_provider(provider_cfg)
    def testQuotaProvider(self, provider_cfg): return self._app.test_quota_provider(provider_cfg)
    def list_quota_presets(self): return self._app.list_quota_presets()
    def set_quota_credential(self, credential_key, secrets): return self._app.set_quota_credential(credential_key, secrets)
    def delete_quota_credential(self, credential_key): return self._app.delete_quota_credential(credential_key)
    def has_quota_credential(self, credential_key): return self._app.has_quota_credential(credential_key)
    def import_ccswitch_quotas(self, db_path=None): return self._app.import_ccswitch_quotas(db_path)
    def choose_bg_image(self): return self._app.choose_bg_image(from_settings=True)
    def clear_bg_image(self): return self._app.clear_bg_image()
    def set_autostart(self, enabled): return self._app.set_autostart(enabled)
    def reset_position(self): return self._app.reset_position()
    def reset_all_config(self): return self._app.reset_all_config()
    def set_game_mode(self, enabled): return self._app.set_game_mode(enabled)
    def get_game_mode_status(self): return self._app.get_game_mode_status()
    def start_settings_drag(self): return self._app.start_settings_drag()
    def begin_settings_drag(self): return self._app.begin_settings_drag()
    def drag_settings_move(self): return self._app.drag_settings_move()
    def end_settings_drag(self): return self._app.end_settings_drag()
    def close_settings_window(self): return self._app.close_settings_window()


def _webview_http_port() -> int:
    # Keep the usual WebView2 origin when it is free. An occupied port may serve another instance's UI.
    preferred_port = webview.settings["DEFAULT_HTTP_PORT"]
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            probe.bind(("127.0.0.1", preferred_port))
        except OSError:
            probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def main() -> None:
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LuminaFlux.App")
    except Exception:
        pass
    _patch_pywebview_winforms()
    html_path = get_resource_path("frontend", "index.html")
    app = FluidCloudApp()
    api = _BridgeProxy(app)
    x, y = app._initial_position()

    win = webview.create_window(
        "LuminaFlux",
        url=html_path,
        js_api=api,
        width=INITIAL_PILL_W,
        height=INITIAL_PILL_H,
        min_size=(40, 40),
        x=x,
        y=y,
        frameless=True,
        transparent=True,
        easy_drag=False,
        shadow=False,
        resizable=False,
        on_top=True,
        background_color="#000000",
    )

    def _on_before_show() -> None:
        app.attach_window(win)

    def _on_shown() -> None:
        app.attach_window(win)
        app._start_notifications()

    def _on_loaded() -> None:
        app.attach_window(win)

    def _on_closed() -> None:
        app.shutdown()

    win.events.before_show += _on_before_show
    win.events.shown += _on_shown
    win.events.loaded += _on_loaded
    win.events.closed += _on_closed

    ico_path = get_resource_path("assets", "luminaflux.ico")
    webview_storage = os.path.join(get_app_data_dir(), "webview2")
    os.makedirs(webview_storage, exist_ok=True)

    app.start_services()
    try:
        webview.start(
            gui="edgechromium",
            debug=False,
            http_port=_webview_http_port(),
            private_mode=False,
            storage_path=webview_storage,
            icon=ico_path if os.path.isfile(ico_path) else None,
        )
    finally:
        app.shutdown()


if __name__ == "__main__":
    main()
