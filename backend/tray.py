"""Windows system tray icon controller using pystray + Pillow."""
from __future__ import annotations

import threading
from typing import Any, Callable

try:
    import pystray
    from PIL import Image, ImageDraw
    HAS_TRAY = True
except Exception:
    pystray = None
    Image = None
    ImageDraw = None
    HAS_TRAY = False


def _hex_to_rgb(hex_color: str, fallback: tuple[int, int, int] = (148, 163, 184)) -> tuple[int, int, int]:
    try:
        h = (hex_color or "").lstrip("#")
        if len(h) == 6:
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except Exception:
        pass
    return fallback


def _build_tray_icon(accent1_hex: str, accent2_hex: str) -> Any:
    size = 128
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    c1 = _hex_to_rgb(accent1_hex)
    c2 = _hex_to_rgb(accent2_hex, (203, 213, 225))

    # Outer translucent glass orb
    draw.ellipse((8, 8, size - 8, size - 8), fill=(18, 24, 36, 225), outline=(*c2, 235), width=6)
    # Inner glowing liquid arc
    draw.pieslice((22, 46, size - 22, size - 22), start=0, end=180, fill=(*c1, 220))
    # Specular bubble highlight
    draw.ellipse((32, 24, 62, 42), fill=(255, 255, 255, 165))
    # Crisp music note stem dots
    draw.ellipse((46, 54, 60, 68), fill=(255, 255, 255, 240))
    draw.rectangle((56, 36, 61, 60), fill=(255, 255, 255, 240))
    draw.ellipse((68, 48, 82, 62), fill=(255, 255, 255, 240))
    draw.rectangle((78, 30, 83, 54), fill=(255, 255, 255, 240))
    draw.line((56, 37, 83, 31), fill=(255, 255, 255, 240), width=5)

    return img.resize((64, 64), Image.LANCZOS)


class TrayController:
    def __init__(
        self,
        on_command: Callable[[str], None],
        get_autostart: Callable[[], bool],
        set_autostart: Callable[[bool], bool],
        initial_theme: dict[str, Any],
        is_media_app_open: Callable[[], bool] | None = None,
    ) -> None:
        self._on_command = on_command
        self._get_autostart = get_autostart
        self._set_autostart = set_autostart
        self._theme = initial_theme or {}
        self._is_media_app_open = is_media_app_open
        self._icon = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if not HAS_TRAY or self._icon is not None:
            return

        def _open_app_label(_item: Any) -> str:
            if self._is_media_app_open is not None:
                try:
                    if self._is_media_app_open():
                        return "最小化当前媒体主窗口"
                except Exception:
                    pass
            return "打开当前媒体主窗口"

        menu = pystray.Menu(
            pystray.MenuItem("显示 / 隐藏流体云", lambda *_: self._on_command("toggle_visible"), default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("胶囊态", lambda *_: self._on_command("mode_pill")),
            pystray.MenuItem("展开卡片", lambda *_: self._on_command("mode_expanded")),
            pystray.MenuItem("贴边迷你球", lambda *_: self._on_command("mode_bubble")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("外观设置", lambda *_: self._on_command("open_settings")),
            pystray.MenuItem(_open_app_label, lambda *_: self._on_command("open_app")),
            pystray.MenuItem("重置位置到顶部居中", lambda *_: self._on_command("reset_position")),
            pystray.MenuItem(
                "开机自动启动",
                lambda *_: self._set_autostart(not self._get_autostart()),
                checked=lambda *_: self._get_autostart(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("重启流体云", lambda *_: self._on_command("restart")),
            pystray.MenuItem("退出", lambda *_: self._on_command("quit")),
        )

        img = _build_tray_icon(
            self._theme.get("accent1", "#94A3B8"),
            self._theme.get("accent2", "#CBD5E1"),
        )
        self._icon = pystray.Icon("FluidCloudWindows", img, "流体云 · 媒体控制", menu)
        self._thread = threading.Thread(target=self._icon.run, name="TrayIcon", daemon=True)
        self._thread.start()

    def update_theme(self, theme: dict[str, Any]) -> None:
        self._theme = theme or {}
        if self._icon and HAS_TRAY:
            try:
                self._icon.icon = _build_tray_icon(
                    self._theme.get("accent1", "#94A3B8"),
                    self._theme.get("accent2", "#CBD5E1"),
                )
            except Exception:
                pass

    def stop(self) -> None:
        if self._icon:
            try:
                self._icon.stop()
            except Exception:
                pass
            self._icon = None
