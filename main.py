"""LuminaFlux Windows 桌面浮窗 (pywebview + 事件驱动 SMTC + 同步滚动歌词 + 系统托盘).

支持多音源自动跟随/锁定（QQ音乐、Edge/Chrome 网页、Spotify 等任何接入 Windows SMTC 的应用），
无边框亚克力真透明置顶灵动岛胶囊，配备 Liquid Glass 动态背景与多模式主题配色（霓虹熔岩 / 封面自适应 / Windows 系统主题）。
"""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import threading
from typing import Any

import webview

from backend.config import (
    clear_custom_background_image,
    get_autostart,
    get_resource_path,
    load_config,
    load_custom_background_data_url,
    save_config,
    save_custom_background_image,
    set_autostart,
)
from backend.lyrics_service import LyricsService, make_track_key
from backend.smtc_service import SMTCService
from backend.theme import get_windows_system_theme
from backend.tray import TrayController
from backend.window_control import (
    configure_floating_window,
    enable_acrylic_backdrop,
    get_primary_work_area,
    get_window_rect,
    is_media_app_window_open,
    move_and_resize_window,
    reapply_transparent_dwm,
    shutdown_backdrop,
    toggle_media_app_window,
    update_backdrop_clip as _update_backdrop_clip,
)

WINDOW_PAD = 20
INITIAL_PILL_W = 362 + WINDOW_PAD * 2
INITIAL_PILL_H = 54 + WINDOW_PAD * 2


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
    """Prevent pywebview from re-enabling DWM Mica backdrop on UserPreferenceChanged."""
    try:
        import webview.platforms.winforms as _wf

        form_cls = _wf.BrowserView.BrowserForm
        if getattr(form_cls, "_luminaflux_patched", False):
            return

        orig_update_title_bar_theme = form_cls.update_title_bar_theme

        def _safe_update_title_bar_theme(self: Any) -> Any:
            pywin = getattr(self, "pywebview_window", None)
            if getattr(pywin, "transparent", False):
                try:
                    _wf.DwmSetWindowAttribute(self.Handle.ToInt32(), 38, 1)
                except Exception:
                    pass
                return None
            return orig_update_title_bar_theme(self)

        form_cls.update_title_bar_theme = _safe_update_title_bar_theme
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
        self.window = None
        self.hwnd: int = 0
        self.visible: bool = True
        self._backdrop_visible: bool = True
        self._last_lyric_key: str = ""
        self._last_lyrics: dict[str, Any] = {"key": "", "source": "none", "lines": []}
        self._stop_event = threading.Event()
        self._theme_thread: threading.Thread | None = None
        self._native_patched: bool = False
        self._user_pref_handler: Any = None
        self.tray = TrayController(
            on_command=self._handle_tray_command,
            get_autostart=get_autostart,
            set_autostart=self._set_autostart_internal,
            initial_theme=self.theme,
            is_media_app_open=self._is_media_app_open,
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

    def _push_js(self, fn_name: str, payload: Any) -> bool:
        win = self.window
        if win is None:
            return False
        try:
            data = json.dumps(payload, ensure_ascii=False).replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
            res = win.evaluate_js(f"Boolean(window.{fn_name} && (window.{fn_name}({data}), true));")
            return bool(res)
        except Exception:
            return False

    def _on_media_state(self, snapshot: dict[str, Any]) -> bool:
        delivered = self._push_js("__onMediaState", snapshot)
        title = (snapshot.get("title") or "").strip()
        artist = (snapshot.get("artist") or "").strip()
        album = (snapshot.get("album") or "").strip()
        if not title:
            return delivered
        key = make_track_key(title, artist)
        if key != self._last_lyric_key:
            self._last_lyric_key = key
            cached = self.lyrics_service.get_cached(title, artist)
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
        enable_acrylic_backdrop(
            self.hwnd,
            is_dark=bool(self.theme.get("isDark", True)),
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
                    self.tray.update_theme(latest)
                    self.update_backdrop()
            except Exception:
                pass

    def _set_autostart_internal(self, enabled: bool) -> bool:
        return set_autostart(bool(enabled), os.path.abspath(__file__))

    def _is_media_app_open(self) -> bool:
        snap = self.smtc.get_snapshot(include_cover=False)
        return is_media_app_window_open(snap.get("appId") or "")

    def _handle_tray_command(self, cmd: str) -> None:
        if cmd == "toggle_visible":
            if not self.window:
                return
            try:
                if self.visible:
                    self.window.hide()
                    self.visible = False
                else:
                    self.window.show()
                    self.visible = True
            except Exception:
                pass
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
        elif cmd == "quit":
            self.shutdown()
            if self.window:
                try:
                    self.window.destroy()
                except Exception:
                    pass
        else:
            if self.window and not self.visible:
                try:
                    self.window.show()
                    self.visible = True
                except Exception:
                    pass
            self._push_js("__onTrayCommand", cmd)

    def _on_user_preference_changed(self, _sender: Any, _args: Any) -> None:
        if self._stop_event.is_set() or not self.hwnd:
            return
        try:
            reapply_transparent_dwm(self.hwnd)
            native = getattr(self.window, "native", None) if self.window is not None else None
            if native is not None:
                _force_native_black(native)
        except Exception:
            pass

    def attach_window(self, win: Any) -> None:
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
                        try:
                            native.update_title_bar_theme = lambda: None
                        except Exception:
                            pass
                        self._user_pref_handler = self._on_user_preference_changed
                        SystemEvents.UserPreferenceChanged += self._user_pref_handler
                    except Exception:
                        pass
                    self._native_patched = True
                _force_native_black(native)
                self.hwnd = int(native.Handle.ToInt32())
                configure_floating_window(
                    self.hwnd,
                    is_dark=bool(self.theme.get("isDark", True)),
                    radius_px=27,
                    blur_strength=float(self.config.get("blur", 3.0)),
                    pad_px=WINDOW_PAD,
                )
                self.update_backdrop()
        except Exception:
            pass

    def start_services(self) -> None:
        self.smtc.start(timeout=3.5)
        self.tray.start()
        self._theme_thread = threading.Thread(target=self._theme_watch_loop, name="ThemeWatcher", daemon=True)
        self._theme_thread.start()

    def shutdown(self) -> None:
        self._stop_event.set()
        if self._user_pref_handler is not None:
            try:
                from Microsoft.Win32 import SystemEvents

                SystemEvents.UserPreferenceChanged -= self._user_pref_handler
            except Exception:
                pass
            self._user_pref_handler = None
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
            key = make_track_key(title, artist)
            self._last_lyric_key = key
            cached = self.lyrics_service.get_cached(title, artist)
            if cached:
                self._last_lyrics = cached
            else:
                self.lyrics_service.fetch_async(title, artist, snap.get("album") or "", self._on_lyrics_loaded)
        rect = get_window_rect(self.hwnd) if self.hwnd else (0, 8, INITIAL_PILL_W, INITIAL_PILL_H)
        return {
            "media": snap,
            "lyrics": self._last_lyrics,
            "theme": self.theme,
            "config": self.config,
            "customBgDataUrl": load_custom_background_data_url(self.config.get("bgImagePath", "")),
            "autoStart": get_autostart(),
            "workArea": self._work_area_dict(),
            "rect": {"x": rect[0], "y": rect[1], "w": rect[2], "h": rect[3]},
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

    def update_config(self, partial: dict[str, Any]) -> dict[str, Any]:
        self.config = save_config(partial)
        if isinstance(partial, dict) and any(
            k in partial
            for k in ("liquidOpacity", "glassAlpha", "bgOpacity", "bgImageMode", "bgImagePath", "blur")
        ):
            self.update_backdrop(
                self.config.get("liquidOpacity", self.config.get("glassAlpha")),
                self.config.get("blur"),
            )
        return self.config

    def choose_bg_image(self) -> dict[str, Any]:
        win = self.window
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
    ) -> bool:
        if self.hwnd:
            w = int(round(width))
            h = int(round(height))
            r = int(round(radius)) if radius is not None else None
            p = WINDOW_PAD if pad is None else int(round(pad))
            move_and_resize_window(self.hwnd, int(round(x)), int(round(y)), w, h, radius_px=r, pad_px=p)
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
            radius_px=27 if h <= (64 + WINDOW_PAD * 2) else 26,
            pad_px=WINDOW_PAD,
        )
        self.config = save_config({"posX": None, "posY": 8})
        return {"x": x, "y": y, "w": w, "h": h}

    def hide_window(self) -> None:
        if self.window:
            self.window.hide()
            self.visible = False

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
    def update_config(self, partial): return self._app.update_config(partial)
    def choose_bg_image(self): return self._app.choose_bg_image()
    def clear_bg_image(self): return self._app.clear_bg_image()
    def set_backdrop_visible(self, visible): return self._app.set_backdrop_visible(visible)
    def set_autostart(self, enabled): return self._app.set_autostart(enabled)
    def set_window_bounds(self, x, y, w, h, radius=26, pad=None): return self._app.set_window_bounds(x, y, w, h, radius, pad)
    def update_backdrop_clip(self, x, y, w, h, radius): return self._app.update_backdrop_clip(x, y, w, h, radius)
    def get_window_rect(self): return self._app.get_window_rect()
    def reset_position(self): return self._app.reset_position()
    def hide_window(self): return self._app.hide_window()
    def quit_app(self): return self._app.quit_app()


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

    def _on_shown() -> None:
        app.attach_window(win)

    def _on_loaded() -> None:
        app.attach_window(win)

    def _on_closed() -> None:
        app.shutdown()

    win.events.shown += _on_shown
    win.events.loaded += _on_loaded
    win.events.closed += _on_closed

    app.start_services()
    try:
        webview.start(gui="edgechromium", debug=False)
    finally:
        app.shutdown()


if __name__ == "__main__":
    main()
