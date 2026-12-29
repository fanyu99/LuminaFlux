"""Win32 helpers for true transparent acrylic mask, rounded clipping & media app control."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import subprocess
from typing import Any

from backend.composition_backdrop import CompositionBackdrop, blur_strength_to_sigma
from backend.smtc_service import friendly_app_name

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
dwmapi = ctypes.windll.dwmapi
gdi32 = ctypes.windll.gdi32

# 64-bit safe ctypes signatures for Win32/GDI/DWM handles
gdi32.CreateRoundRectRgn.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
gdi32.CreateRoundRectRgn.restype = wintypes.HRGN
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteObject.restype = wintypes.BOOL
gdi32.GetStockObject.argtypes = [ctypes.c_int]
gdi32.GetStockObject.restype = ctypes.c_void_p

user32.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HRGN, wintypes.BOOL]
user32.SetWindowRgn.restype = ctypes.c_int
user32.GetDC.argtypes = [wintypes.HWND]
user32.GetDC.restype = ctypes.c_void_p
user32.ReleaseDC.argtypes = [wintypes.HWND, ctypes.c_void_p]
user32.ReleaseDC.restype = ctypes.c_int
user32.FillRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.RECT), ctypes.c_void_p]
user32.FillRect.restype = ctypes.c_int
user32.SetWindowCompositionAttribute.argtypes = [wintypes.HWND, ctypes.c_void_p]
user32.SetWindowCompositionAttribute.restype = wintypes.BOOL

dwmapi.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
dwmapi.DwmExtendFrameIntoClientArea.argtypes = [wintypes.HWND, ctypes.c_void_p]
dwmapi.DwmExtendFrameIntoClientArea.restype = ctypes.c_long

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000

SPI_GETWORKAREA = 0x0030
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010

SW_SHOW = 5
SW_MINIMIZE = 6
SW_RESTORE = 9

DWMWA_USE_HOSTBACKDROPBRUSH = 17
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_BORDER_COLOR = 34
DWMWA_SYSTEMBACKDROP_TYPE = 38
DWMWCP_DONOTROUND = 1
DWMSBT_NONE = 1
DWMWA_COLOR_NONE = 0xFFFFFFFE

WCA_ACCENT_POLICY = 19
ACCENT_DISABLED = 0
ACCENT_ENABLE_BLURBEHIND = 3
ACCENT_ENABLE_ACRYLICBLURBEHIND = 4

_composition_backdrop = CompositionBackdrop()
_composition_active: dict[int, bool] = {}
_last_radius_px: dict[int, int] = {}
_last_pad_px: dict[int, int] = {}

WM_APPCOMMAND = 0x0319
APPCOMMAND_MEDIA_PLAY_PAUSE = 14
VK_MEDIA_PLAY_PAUSE = 0xB3
KEYEVENTF_KEYUP = 0x0002

TH32CS_SNAPPROCESS = 0x00000002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


class _MARGINS(ctypes.Structure):
    _fields_ = [
        ("cxLeftWidth", ctypes.c_int),
        ("cxRightWidth", ctypes.c_int),
        ("cyTopHeight", ctypes.c_int),
        ("cyBottomHeight", ctypes.c_int),
    ]


class _ACCENT_POLICY(ctypes.Structure):
    _fields_ = [
        ("AccentState", ctypes.c_int),
        ("AccentFlags", ctypes.c_int),
        ("GradientColor", ctypes.c_uint32),
        ("AnimationId", ctypes.c_int),
    ]


class _WINDOWCOMPOSITIONATTRIBDATA(ctypes.Structure):
    _fields_ = [
        ("Attribute", ctypes.c_int),
        ("Data", ctypes.c_void_p),
        ("SizeOfData", ctypes.c_size_t),
    ]


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_void_p),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


def get_primary_work_area() -> tuple[int, int, int, int]:
    rect = wintypes.RECT()
    ok = user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0)
    if ok:
        return (int(rect.left), int(rect.top), int(rect.right - rect.left), int(rect.bottom - rect.top))
    return (0, 0, int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1)))


def get_window_rect(hwnd: int) -> tuple[int, int, int, int]:
    rect = wintypes.RECT()
    if hwnd and user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return (int(rect.left), int(rect.top), int(rect.right - rect.left), int(rect.bottom - rect.top))
    return (0, 0, 0, 0)


def _get_dpi_for_window(hwnd: int) -> int:
    try:
        dpi = int(user32.GetDpiForWindow(hwnd))
        if dpi > 0:
            return dpi
    except Exception:
        pass
    return 96


def apply_rounded_region(hwnd: int, radius_px: int = 26) -> None:
    """Physically clip window to rounded corners (eliminates any white corners/box)."""
    if not hwnd:
        return
    try:
        rect = wintypes.RECT()
        if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
            return
        w = max(1, int(rect.right - rect.left))
        h = max(1, int(rect.bottom - rect.top))
        dpi = _get_dpi_for_window(hwnd)
        r = max(2, int(round(radius_px * dpi / 96.0)))
        r = min(r, w // 2, h // 2)
        hrgn = gdi32.CreateRoundRectRgn(0, 0, w + 1, h + 1, r * 2, r * 2)
        if hrgn:
            user32.SetWindowRgn(hwnd, hrgn, True)
    except Exception:
        pass


def _disable_system_backdrop(hwnd: int) -> None:
    """Disable pywebview's default DWM Mica backdrop so it never paints opaque corners."""
    try:
        sb_none = ctypes.c_int(DWMSBT_NONE)
        dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_SYSTEMBACKDROP_TYPE, ctypes.byref(sb_none), 4)
    except Exception:
        pass


def enable_acrylic_backdrop(
    hwnd: int,
    is_dark: bool = True,
    alpha: int = 42,
    blur_strength: float = 3.0,
    visible: bool = True,
) -> None:
    """Update translucent frosted-glass blur behind the rounded WebView2 window."""
    if not hwnd:
        return
    if _composition_active.get(hwnd):
        _disable_system_backdrop(hwnd)
        _composition_backdrop.set_visible(hwnd, bool(visible))
        if visible:
            _composition_backdrop.update_blur(hwnd, blur_strength_to_sigma(blur_strength))
        return
    if not visible:
        _disable_legacy_accent(hwnd)
        return
    try:
        # Legacy fallback for older Windows builds without Windows.UI.Composition
        policy = _ACCENT_POLICY()
        policy.AccentState = ACCENT_ENABLE_BLURBEHIND
        policy.AccentFlags = 0
        policy.GradientColor = 0x00000000
        policy.AnimationId = 0

        data = _WINDOWCOMPOSITIONATTRIBDATA()
        data.Attribute = WCA_ACCENT_POLICY
        data.Data = ctypes.cast(ctypes.byref(policy), ctypes.c_void_p)
        data.SizeOfData = ctypes.sizeof(policy)

        user32.SetWindowCompositionAttribute(hwnd, ctypes.byref(data))
    except Exception:
        pass


def shutdown_backdrop() -> None:
    """Cleanly release native Composition backdrop resources."""
    _composition_active.clear()
    _composition_backdrop.dispose()


def _disable_legacy_accent(hwnd: int) -> None:
    try:
        policy = _ACCENT_POLICY()
        policy.AccentState = ACCENT_DISABLED
        policy.AccentFlags = 0
        policy.GradientColor = 0
        policy.AnimationId = 0
        data = _WINDOWCOMPOSITIONATTRIBDATA()
        data.Attribute = WCA_ACCENT_POLICY
        data.Data = ctypes.cast(ctypes.byref(policy), ctypes.c_void_p)
        data.SizeOfData = ctypes.sizeof(policy)
        user32.SetWindowCompositionAttribute(hwnd, ctypes.byref(data))
    except Exception:
        pass


def force_black_backdrop(hwnd: int) -> None:
    """Clear the host window's GDI surface to black.

    With DwmExtendFrameIntoClientArea(-1) pure black GDI pixels are rendered fully
    transparent by DWM. The WinForms host window is first painted with the default
    (light grey/white) control colour. Because the WebView2 child windows cover the
    whole client area (WS_CLIPCHILDREN), that stale light surface is never repainted
    and shows through the transparent page as an over-exposed white veil.
    """
    if not hwnd:
        return
    GWL_STYLE = -16
    WS_CLIPCHILDREN = 0x02000000
    old_style = None
    hdc = None
    try:
        gdi32.GetStockObject.restype = ctypes.c_void_p
        black = gdi32.GetStockObject(4)  # BLACK_BRUSH
        user32.GetDC.restype = ctypes.c_void_p
        user32.GetDC.argtypes = [wintypes.HWND]
        user32.ReleaseDC.argtypes = [wintypes.HWND, ctypes.c_void_p]
        user32.FillRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.RECT), ctypes.c_void_p]

        old_style = user32.GetWindowLongW(hwnd, GWL_STYLE)
        user32.SetWindowLongW(hwnd, GWL_STYLE, old_style & ~WS_CLIPCHILDREN)
        rect = wintypes.RECT()
        user32.GetClientRect(hwnd, ctypes.byref(rect))
        hdc = user32.GetDC(hwnd)
        if hdc:
            user32.FillRect(hdc, ctypes.byref(rect), black)
    except Exception:
        pass
    finally:
        try:
            if hdc:
                user32.ReleaseDC(hwnd, hdc)
            if old_style is not None:
                user32.SetWindowLongW(hwnd, GWL_STYLE, old_style)
        except Exception:
            pass

def enforce_transparent_dwm_attributes(hwnd: int) -> None:
    """Enforce transparent glass DWM invariants and disable Mica system backdrop."""
    if not hwnd:
        return
    force_black_backdrop(hwnd)

    try:
        margins = _MARGINS(-1, -1, -1, -1)
        dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(margins))
    except Exception:
        pass

    try:
        val_round = ctypes.c_int(DWMWCP_DONOTROUND)
        dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(val_round), 4)
    except Exception:
        pass

    try:
        val_border = ctypes.c_uint32(DWMWA_COLOR_NONE)
        dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_BORDER_COLOR, ctypes.byref(val_border), 4)
    except Exception:
        pass

    _disable_system_backdrop(hwnd)

    try:
        val_hb = ctypes.c_int(1)
        dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_USE_HOSTBACKDROPBRUSH, ctypes.byref(val_hb), 4)
    except Exception:
        pass


def reapply_transparent_dwm(hwnd: int) -> None:
    """Re-apply transparent DWM attributes and force a clean redraw."""
    if not hwnd:
        return
    enforce_transparent_dwm_attributes(hwnd)
    try:
        user32.RedrawWindow(hwnd, None, None, 0x0085)  # RDW_INVALIDATE | RDW_UPDATENOW | RDW_ALLCHILDREN
    except Exception:
        pass


def configure_floating_window(
    hwnd: int,
    is_dark: bool = True,
    radius_px: int = 27,
    blur_strength: float = 3.0,
    pad_px: int = 0,
) -> None:
    if not hwnd:
        return
    try:
        ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        ex_style = (ex_style | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex_style)
    except Exception:
        pass

    enforce_transparent_dwm_attributes(hwnd)

    _last_radius_px[hwnd] = int(radius_px)
    _last_pad_px[hwnd] = max(0, int(pad_px))
    rect = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    w = max(1.0, float(rect.right - rect.left))
    h = max(1.0, float(rect.bottom - rect.top))
    dpi = _get_dpi_for_window(hwnd)
    scale = dpi / 96.0
    pad_scaled = _last_pad_px[hwnd] * scale
    geo_w = max(4.0, w - 2.0 * pad_scaled)
    geo_h = max(4.0, h - 2.0 * pad_scaled)
    r_scaled = min(float(radius_px) * scale, geo_w * 0.5, geo_h * 0.5)

    ok = _composition_backdrop.attach(
        hwnd,
        width=w,
        height=h,
        radius=r_scaled,
        blur_sigma=blur_strength_to_sigma(blur_strength),
        offset_x=pad_scaled,
        offset_y=pad_scaled,
        geo_w=geo_w,
        geo_h=geo_h,
    )
    if ok:
        _composition_active[hwnd] = True
        _disable_legacy_accent(hwnd)
        try:
            user32.SetWindowRgn(hwnd, None, True)
        except Exception:
            pass
    else:
        _composition_active[hwnd] = False
        enable_acrylic_backdrop(hwnd, is_dark=is_dark, blur_strength=blur_strength)
        apply_rounded_region(hwnd, radius_px=radius_px)


def move_and_resize_window(
    hwnd: int,
    x: int,
    y: int,
    width: int,
    height: int,
    radius_px: int | None = None,
    pad_px: int | None = None,
) -> None:
    if not hwnd:
        return
    try:
        user32.SetWindowPos(
            hwnd,
            0,
            int(round(x)),
            int(round(y)),
            max(40, int(round(width))),
            max(40, int(round(height))),
            SWP_NOZORDER | SWP_NOACTIVATE,
        )
        if radius_px is not None:
            _last_radius_px[hwnd] = int(radius_px)
        if pad_px is not None:
            _last_pad_px[hwnd] = max(0, int(pad_px))
        eff_radius = _last_radius_px.get(hwnd, 26)
        eff_pad = _last_pad_px.get(hwnd, 0)
        if _composition_active.get(hwnd):
            rect = wintypes.RECT()
            if user32.GetClientRect(hwnd, ctypes.byref(rect)):
                w = max(1.0, float(rect.right - rect.left))
                h = max(1.0, float(rect.bottom - rect.top))
                dpi = _get_dpi_for_window(hwnd)
                scale = dpi / 96.0
                pad_scaled = eff_pad * scale
                geo_w = max(4.0, w - 2.0 * pad_scaled)
                geo_h = max(4.0, h - 2.0 * pad_scaled)
                r_scaled = min(float(eff_radius) * scale, geo_w * 0.5, geo_h * 0.5)
                _composition_backdrop.update_geometry(
                    hwnd,
                    w,
                    h,
                    r_scaled,
                    offset_x=pad_scaled,
                    offset_y=pad_scaled,
                    geo_w=geo_w,
                    geo_h=geo_h,
                )
        elif radius_px is not None:
            apply_rounded_region(hwnd, radius_px=int(radius_px))
        force_black_backdrop(hwnd)
        # Force clean redraw so no stale frame lingers when resizing
        user32.RedrawWindow(hwnd, None, None, 0x0085)  # RDW_INVALIDATE | RDW_UPDATENOW | RDW_ALLCHILDREN
    except Exception:
        pass


def update_backdrop_clip(
    hwnd: int,
    x_css: float,
    y_css: float,
    w_css: float,
    h_css: float,
    radius_css: float,
) -> None:
    """Update only the Composition rounded clip rect (in CSS pixels) as the floating shell moves."""
    if not hwnd or not _composition_active.get(hwnd):
        return
    try:
        scale = _get_dpi_for_window(hwnd) / 96.0
        _composition_backdrop.update_clip_rect(
            hwnd,
            x_css * scale,
            y_css * scale,
            max(4.0, w_css * scale),
            max(4.0, h_css * scale),
            max(0.0, radius_css * scale),
        )
    except Exception:
        pass


def _candidate_exe_names(app_id: str) -> list[str]:
    low = (app_id or "").lower()
    mapping = [
        ("qqmusic", ["qqmusic.exe"]),
        ("cloudmusic", ["cloudmusic.exe"]),
        ("kugou", ["kugou.exe"]),
        ("kuwo", ["kwmusic.exe", "kuwo.exe"]),
        ("spotify", ["spotify.exe"]),
        ("msedge", ["msedge.exe"]),
        ("chrome", ["chrome.exe"]),
        ("firefox", ["firefox.exe"]),
        ("brave", ["brave.exe"]),
        ("potplayer", ["potplayermini64.exe", "potplayermini.exe", "potplayer64.exe"]),
        ("vlc", ["vlc.exe"]),
        ("foobar2000", ["foobar2000.exe"]),
        ("aimp", ["aimp.exe"]),
    ]
    for needle, names in mapping:
        if needle in low:
            return names
    stem = low.split("!")[0].split("\\")[-1].split("/")[-1]
    if stem.endswith(".exe"):
        return [stem]
    return [f"{stem}.exe"] if stem else []


def _find_pids_by_exe_names(exe_names: set[str]) -> list[int]:
    pids: list[int] = []
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == -1:
        return pids
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        if kernel32.Process32FirstW(snap, ctypes.byref(entry)):
            while True:
                if entry.szExeFile.lower() in exe_names:
                    pids.append(int(entry.th32ProcessID))
                if not kernel32.Process32NextW(snap, ctypes.byref(entry)):
                    break
    finally:
        kernel32.CloseHandle(snap)
    return pids


def _get_exe_path(pid: int) -> str | None:
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value
    finally:
        kernel32.CloseHandle(handle)
    return None


def _find_media_window_hwnd(app_id: str) -> int:
    exe_names = set(_candidate_exe_names(app_id))
    pids = set(_find_pids_by_exe_names(exe_names)) if exe_names else set()
    if not pids:
        return 0
    candidates: list[tuple[int, int]] = []
    is_qq = "qqmusic" in (app_id or "").lower()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _enum_cb(hwnd: int, _lparam: int) -> bool:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value not in pids:
            return True
        if not user32.IsWindowVisible(hwnd):
            return True
        title_len = user32.GetWindowTextLengthW(hwnd)
        cls_buf = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(hwnd, cls_buf, len(cls_buf))
        cls = cls_buf.value
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        area = max(0, rect.right - rect.left) * max(0, rect.bottom - rect.top)
        if area < 40000 and title_len == 0:
            return True
        score = area
        if title_len > 0:
            score += 2_000_000
        if is_qq and cls == "TXGuiFoundation":
            score += 1_000_000
        candidates.append((score, hwnd))
        return True

    user32.EnumWindows(_enum_cb, 0)
    if candidates:
        candidates.sort(key=lambda item: item[0], reverse=True)
        return candidates[0][1]
    return 0


def _force_foreground(hwnd: int) -> None:
    try:
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        else:
            user32.ShowWindow(hwnd, SW_SHOW)

        fg = user32.GetForegroundWindow()
        cur_tid = kernel32.GetCurrentThreadId()
        fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
        if fg_tid and fg_tid != cur_tid:
            user32.AttachThreadInput(cur_tid, fg_tid, True)
            user32.SetForegroundWindow(hwnd)
            user32.BringWindowToTop(hwnd)
            user32.AttachThreadInput(cur_tid, fg_tid, False)
        else:
            user32.SetForegroundWindow(hwnd)
            user32.BringWindowToTop(hwnd)
    except Exception:
        pass


def send_media_play_pause_fallback(app_id: str) -> bool:
    """Fallback play/pause using WM_APPCOMMAND on the target window or global media key."""
    hwnd = _find_media_window_hwnd(app_id)
    if hwnd:
        try:
            user32.PostMessageW(hwnd, WM_APPCOMMAND, hwnd, APPCOMMAND_MEDIA_PLAY_PAUSE << 16)
            return True
        except Exception:
            pass
    try:
        user32.keybd_event(VK_MEDIA_PLAY_PAUSE, 0, 0, 0)
        user32.keybd_event(VK_MEDIA_PLAY_PAUSE, 0, KEYEVENTF_KEYUP, 0)
        return True
    except Exception:
        return False


def open_or_focus_media_app(app_id: str) -> dict[str, Any]:
    app_name = friendly_app_name(app_id)
    hwnd = _find_media_window_hwnd(app_id)
    if hwnd:
        _force_foreground(hwnd)
        return {"ok": True, "action": "focused", "appName": app_name}

    exe_names = set(_candidate_exe_names(app_id))
    pids = set(_find_pids_by_exe_names(exe_names)) if exe_names else set()
    for pid in pids:
        exe_path = _get_exe_path(pid)
        if exe_path and os.path.isfile(exe_path):
            try:
                subprocess.Popen([exe_path])
                return {"ok": True, "action": "launched", "appName": app_name}
            except Exception:
                pass

    if "qqmusic" in (app_id or "").lower():
        for path in (
            r"C:\Program Files (x86)\Tencent\QQMusic\QQMusic.exe",
            r"C:\Program Files\Tencent\QQMusic\QQMusic.exe",
        ):
            if os.path.isfile(path):
                try:
                    subprocess.Popen([path])
                    return {"ok": True, "action": "launched", "appName": app_name}
                except Exception:
                    pass

    return {"ok": False, "action": "not_found", "appName": app_name}


def is_media_app_window_open(app_id: str) -> bool:
    """Return True if the media app window exists, is visible, and is not minimized."""
    hwnd = _find_media_window_hwnd(app_id)
    if not hwnd:
        return False
    try:
        return bool(user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd))
    except Exception:
        return False


def toggle_media_app_window(app_id: str) -> dict[str, Any]:
    """Minimize the media app window if currently visible, otherwise open/restore it."""
    app_name = friendly_app_name(app_id)
    hwnd = _find_media_window_hwnd(app_id)
    if hwnd and user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd):
        try:
            user32.ShowWindow(hwnd, SW_MINIMIZE)
            return {"ok": True, "action": "closed", "appName": app_name}
        except Exception:
            pass
    return open_or_focus_media_app(app_id)
