"""Win32 helpers for true transparent acrylic mask, rounded clipping & media app control."""
from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import ntpath
import os
import subprocess
import sys
import threading
import time
from typing import Any, Callable

from backend.composition_backdrop import CompositionBackdrop, _GUID, _release, _vcall, blur_strength_to_sigma
from backend.smtc_service import friendly_app_name

_IS_WIN11 = sys.platform == "win32" and sys.getwindowsversion().build >= 22000

user32 = ctypes.windll.user32
_notification_user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.windll.kernel32
dwmapi = ctypes.windll.dwmapi
gdi32 = ctypes.windll.gdi32
comctl32 = ctypes.windll.comctl32
shell32 = ctypes.windll.shell32
_ENUM_WINDOWS_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [_ENUM_WINDOWS_PROC, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindow.restype = wintypes.HWND
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.IsWindowEnabled.argtypes = [wintypes.HWND]
user32.IsWindowEnabled.restype = wintypes.BOOL
_notification_user32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
_notification_user32.ShowWindowAsync.restype = wintypes.BOOL
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.GetApplicationUserModelId.argtypes = [
    wintypes.HANDLE, ctypes.POINTER(wintypes.UINT), wintypes.LPWSTR,
]
kernel32.GetApplicationUserModelId.restype = ctypes.c_long


class _WindowPlacement(ctypes.Structure):
    _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT), ("show_cmd", wintypes.UINT),
                ("min_position", wintypes.POINT), ("max_position", wintypes.POINT), ("normal", wintypes.RECT)]


class _PropertyKey(ctypes.Structure):
    _fields_ = [("format_id", _GUID), ("property_id", wintypes.DWORD)]


class _PropVariant(ctypes.Structure):
    _fields_ = [("value_type", wintypes.WORD), ("reserved", wintypes.WORD * 3),
                ("text", ctypes.c_void_p), ("padding", ctypes.c_void_p)]


class _FlashInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.UINT), ("hwnd", wintypes.HWND),
                ("flags", wintypes.DWORD), ("count", wintypes.UINT), ("timeout", wintypes.DWORD)]


_IID_PROPERTY_STORE = _GUID.from_str("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")
_APP_USER_MODEL_ID = _PropertyKey(_GUID.from_str("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), 5)
_QQ_EXECUTABLES = frozenset({"qq.exe", "qqnt.exe"})
_OLE32 = ctypes.windll.ole32
_OLE32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
_OLE32.CoInitializeEx.restype = ctypes.c_long
_OLE32.PropVariantClear.argtypes = [ctypes.POINTER(_PropVariant)]
_OLE32.PropVariantClear.restype = ctypes.c_long
shell32.SHGetPropertyStoreForWindow.argtypes = [wintypes.HWND, ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)]
shell32.SHGetPropertyStoreForWindow.restype = ctypes.c_long
user32.GetWindowPlacement.argtypes = [wintypes.HWND, ctypes.POINTER(_WindowPlacement)]
user32.GetWindowPlacement.restype = wintypes.BOOL
user32.FlashWindowEx.argtypes = [ctypes.POINTER(_FlashInfo)]
user32.FlashWindowEx.restype = wintypes.BOOL

class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]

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
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.ReleaseCapture.argtypes = []
user32.ReleaseCapture.restype = wintypes.BOOL
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowLongW.restype = ctypes.c_long
user32.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.COLORREF, wintypes.BYTE, wintypes.DWORD]
user32.SetLayeredWindowAttributes.restype = wintypes.BOOL
user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
user32.RegisterWindowMessageW.restype = wintypes.UINT
user32.CreatePopupMenu.argtypes = []
user32.CreatePopupMenu.restype = wintypes.HMENU
user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
user32.AppendMenuW.restype = wintypes.BOOL
user32.TrackPopupMenu.argtypes = [
    wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int,
    ctypes.c_int, wintypes.HWND, ctypes.POINTER(wintypes.RECT),
]
user32.TrackPopupMenu.restype = ctypes.c_int
user32.DestroyMenu.argtypes = [wintypes.HMENU]
user32.DestroyMenu.restype = wintypes.BOOL
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.MonitorFromWindow.restype = wintypes.HMONITOR
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)]
user32.GetMonitorInfoW.restype = wintypes.BOOL
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
shell32.SHQueryUserNotificationState.argtypes = [ctypes.POINTER(ctypes.c_int)]
shell32.SHQueryUserNotificationState.restype = ctypes.c_long
kernel32.SetLastError.argtypes = [wintypes.DWORD]
kernel32.SetLastError.restype = None
kernel32.GetLastError.argtypes = []
kernel32.GetLastError.restype = wintypes.DWORD

dwmapi.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
dwmapi.DwmExtendFrameIntoClientArea.argtypes = [wintypes.HWND, ctypes.c_void_p]
dwmapi.DwmExtendFrameIntoClientArea.restype = ctypes.c_long

SUBCLASSPROC = ctypes.WINFUNCTYPE(
    ctypes.c_ssize_t,
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
    ctypes.c_size_t,
    ctypes.c_size_t,
)
comctl32.SetWindowSubclass.argtypes = [wintypes.HWND, SUBCLASSPROC, ctypes.c_size_t, ctypes.c_size_t]
comctl32.SetWindowSubclass.restype = wintypes.BOOL
comctl32.DefSubclassProc.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
comctl32.DefSubclassProc.restype = ctypes.c_ssize_t
comctl32.RemoveWindowSubclass.argtypes = [wintypes.HWND, SUBCLASSPROC, ctypes.c_size_t]
comctl32.RemoveWindowSubclass.restype = wintypes.BOOL

WM_NULL = 0x0000
WM_ERASEBKGND = 0x0014
WM_SYSCOLORCHANGE = 0x0015
WM_SHOWWINDOW = 0x0018
WM_SETTINGCHANGE = 0x001A
WM_STYLECHANGED = 0x007D
WM_DISPLAYCHANGE = 0x007E
WM_NCDESTROY = 0x0082
WM_NCHITTEST = 0x0084
HTTRANSPARENT = -1
WM_DPICHANGED = 0x02E0
WM_NCLBUTTONDOWN = 0x00A1
HTCAPTION = 2
WM_THEMECHANGED = 0x031A
WM_DWMCOMPOSITIONCHANGED = 0x031E
WM_DWMNCRENDERINGCHANGED = 0x031F
WM_DWMCOLORIZATIONCOLORCHANGED = 0x0320
WM_TASKBAR_CREATED = int(user32.RegisterWindowMessageW("TaskbarCreated") or 0)

GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
WS_CHILD = 0x40000000
GW_OWNER = 4
DWMWA_CLOAKED = 14
LWA_ALPHA = 0x00000002

SPI_GETWORKAREA = 0x0030
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_NOCOPYBITS = 0x0100

TPM_LEFTALIGN = 0x0000
TPM_RIGHTBUTTON = 0x0002
TPM_RETURNCMD = 0x0100
MF_STRING = 0x0000
MF_CHECKED = 0x0008
MF_SEPARATOR = 0x0800
MONITOR_DEFAULTTONEAREST = 0x00000002

SW_SHOW = 5
SW_MINIMIZE = 6
SW_RESTORE = 9

DWMWA_TRANSITIONS_FORCEDISABLED = 3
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
_last_blur_strength: dict[int, float] = {}
_last_visible: dict[int, bool] = {}
_protected_hwnds: set[int] = set()
_subclassed_hwnds: set[int] = set()
_enforcing_hwnds: set[int] = set()
_click_through_hwnds: set[int] = set()
_had_layered_before_click_through: dict[int, bool] = {}
_recompose_callbacks: dict[int, Callable[[int, bool], None]] = {}
_TRANSPARENT_SUBCLASS_ID = 0x4C465801


def register_protected_transparent_hwnd(hwnd: int) -> None:
    if hwnd:
        _protected_hwnds.add(int(hwnd))


def is_protected_transparent_hwnd(hwnd: int) -> bool:
    return bool(hwnd and int(hwnd) in _protected_hwnds)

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


kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
kernel32.Process32FirstW.restype = wintypes.BOOL
kernel32.Process32NextW.argtypes = kernel32.Process32FirstW.argtypes
kernel32.Process32NextW.restype = wintypes.BOOL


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


def apply_rounded_region(hwnd: int, radius_px: int = 26, pad_px: int = 0) -> None:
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
        pad = int(round(max(0, pad_px) * dpi / 96.0))
        geo_w = max(1, w - 2 * pad)
        geo_h = max(1, h - 2 * pad)
        r = max(2, int(round(radius_px * dpi / 96.0)))
        r = min(r, geo_w // 2, geo_h // 2)
        hrgn = gdi32.CreateRoundRectRgn(pad, pad, w - pad + 1, h - pad + 1, r * 2, r * 2)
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


def _attach_composition_for_hwnd(hwnd: int, blur_strength: float, force_recreate: bool = False) -> bool:
    rect = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return False
    w = max(1.0, float(rect.right - rect.left))
    h = max(1.0, float(rect.bottom - rect.top))
    dpi = _get_dpi_for_window(hwnd)
    scale = dpi / 96.0
    eff_pad = _last_pad_px.get(hwnd, 0)
    eff_radius = _last_radius_px.get(hwnd, 27)
    pad_scaled = eff_pad * scale
    geo_w = max(4.0, w - 2.0 * pad_scaled)
    geo_h = max(4.0, h - 2.0 * pad_scaled)
    r_scaled = min(float(eff_radius) * scale, geo_w * 0.5, geo_h * 0.5)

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
        force_recreate=force_recreate,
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
    return ok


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
    _disable_system_backdrop(hwnd)
    _last_blur_strength[hwnd] = float(blur_strength)
    _last_visible[hwnd] = bool(visible)
    if not _composition_active.get(hwnd) and _IS_WIN11:
        _disable_legacy_accent(hwnd)
        _attach_composition_for_hwnd(hwnd, blur_strength)
    if _composition_active.get(hwnd):
        _composition_backdrop.set_visible(hwnd, bool(visible))
        if visible:
            _composition_backdrop.update_blur(hwnd, blur_strength_to_sigma(blur_strength))
        return
    if _IS_WIN11:
        # Never activate unclipped rectangular ACCENT_ENABLE_BLURBEHIND on Windows 11.
        _disable_legacy_accent(hwnd)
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
    h = int(hwnd)
    added_guard = h not in _enforcing_hwnds
    if added_guard:
        _enforcing_hwnds.add(h)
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
        if added_guard:
            _enforcing_hwnds.discard(h)

def enforce_transparent_dwm_attributes(hwnd: int) -> None:
    """Enforce transparent glass DWM invariants and disable Mica system backdrop."""
    if not hwnd:
        return
    h = int(hwnd)
    if h in _enforcing_hwnds:
        return
    _enforcing_hwnds.add(h)
    try:
        register_protected_transparent_hwnd(h)
        force_black_backdrop(h)

        try:
            margins = _MARGINS(-1, -1, -1, -1)
            dwmapi.DwmExtendFrameIntoClientArea(h, ctypes.byref(margins))
        except Exception:
            pass

        try:
            val_round = ctypes.c_int(DWMWCP_DONOTROUND)
            dwmapi.DwmSetWindowAttribute(h, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(val_round), 4)
        except Exception:
            pass

        try:
            val_border = ctypes.c_uint32(DWMWA_COLOR_NONE)
            dwmapi.DwmSetWindowAttribute(h, DWMWA_BORDER_COLOR, ctypes.byref(val_border), 4)
        except Exception:
            pass

        _disable_system_backdrop(h)

        try:
            val_trans = ctypes.c_int(1)
            dwmapi.DwmSetWindowAttribute(h, DWMWA_TRANSITIONS_FORCEDISABLED, ctypes.byref(val_trans), 4)
        except Exception:
            pass

        try:
            val_hb = ctypes.c_int(1)
            dwmapi.DwmSetWindowAttribute(h, DWMWA_USE_HOSTBACKDROPBRUSH, ctypes.byref(val_hb), 4)
        except Exception:
            pass

        if _IS_WIN11 or _composition_active.get(h):
            _disable_legacy_accent(h)
    finally:
        _enforcing_hwnds.discard(h)


@SUBCLASSPROC
def _transparent_subclass_proc(
    hwnd: int,
    msg: int,
    wparam: int,
    lparam: int,
    _uid: int,
    _ref: int,
) -> int:
    h = int(hwnd) if hwnd else 0
    if msg == WM_NCHITTEST and h in _click_through_hwnds:
        return HTTRANSPARENT

    if msg == WM_ERASEBKGND and wparam:
        try:
            rect = wintypes.RECT()
            if user32.GetClientRect(hwnd, ctypes.byref(rect)):
                black = gdi32.GetStockObject(4)  # BLACK_BRUSH
                user32.FillRect(ctypes.c_void_p(wparam), ctypes.byref(rect), black)
                return 1
        except Exception:
            pass

    if msg == WM_NCDESTROY:
        _subclassed_hwnds.discard(h)
        _protected_hwnds.discard(h)
        _click_through_hwnds.discard(h)
        _had_layered_before_click_through.pop(h, None)
        _recompose_callbacks.pop(h, None)
        _composition_active.pop(h, None)
        _last_radius_px.pop(h, None)
        _last_pad_px.pop(h, None)
        _last_blur_strength.pop(h, None)
        _last_visible.pop(h, None)
        try:
            _composition_backdrop.detach(h)
        except Exception:
            pass
        try:
            comctl32.RemoveWindowSubclass(hwnd, _transparent_subclass_proc, _TRANSPARENT_SUBCLASS_ID)
        except Exception:
            pass
        return comctl32.DefSubclassProc(hwnd, msg, wparam, lparam)

    res = comctl32.DefSubclassProc(hwnd, msg, wparam, lparam)

    is_recompose = (msg == WM_DWMCOMPOSITIONCHANGED) or (WM_TASKBAR_CREATED != 0 and msg == WM_TASKBAR_CREATED)
    is_geom = msg in (WM_DISPLAYCHANGE, WM_DPICHANGED)
    is_show = msg == WM_SHOWWINDOW and wparam != 0
    is_dwm_event = is_recompose or is_geom or is_show or msg in (
        WM_SETTINGCHANGE,
        WM_THEMECHANGED,
        WM_SYSCOLORCHANGE,
        WM_DWMNCRENDERINGCHANGED,
        WM_DWMCOLORIZATIONCOLORCHANGED,
        WM_STYLECHANGED,
    )
    if is_dwm_event and h:
        try:
            enforce_transparent_dwm_attributes(h)
        except Exception:
            pass
        if is_recompose or is_geom or is_show:
            cb = _recompose_callbacks.get(h)
            if cb is not None:
                try:
                    threading.Thread(target=cb, args=(h, is_recompose), daemon=True).start()
                except Exception:
                    pass
    return res


def install_transparent_window_hook(
    hwnd: int,
    on_recompose: Callable[[int, bool], None] | None = None,
) -> bool:
    """Install a native Win32 subclass hook on the owning UI thread to guard DWM invariants."""
    if not hwnd:
        return False
    h = int(hwnd)
    register_protected_transparent_hwnd(h)
    if on_recompose is not None:
        _recompose_callbacks[h] = on_recompose
    if h in _subclassed_hwnds:
        return True
    try:
        owner_tid = int(user32.GetWindowThreadProcessId(h, None))
        cur_tid = int(kernel32.GetCurrentThreadId())
        if owner_tid != cur_tid:
            return False
        ok = bool(comctl32.SetWindowSubclass(h, _transparent_subclass_proc, _TRANSPARENT_SUBCLASS_ID, 0))
        if ok:
            _subclassed_hwnds.add(h)
        return ok
    except Exception:
        return False


def reapply_transparent_dwm(hwnd: int) -> None:
    """Re-apply transparent DWM attributes and force a clean redraw."""
    if not hwnd:
        return
    enforce_transparent_dwm_attributes(hwnd)
    try:
        user32.RedrawWindow(hwnd, None, None, 0x0085)  # RDW_INVALIDATE | RDW_UPDATENOW | RDW_ALLCHILDREN
    except Exception:
        pass


def verify_and_heal_window_dwm(
    hwnd: int,
    blur_strength: float | None = None,
    visible: bool | None = None,
    force_recreate_composition: bool = False,
) -> bool:
    """Verify DWM backdrop/corner invariants and heal Composition backdrop if drifted."""
    if not hwnd or not user32.IsWindow(hwnd):
        return False
    h = int(hwnd)
    need_reapply = bool(force_recreate_composition)
    try:
        sb = ctypes.c_uint32(0)
        hr_sb = dwmapi.DwmGetWindowAttribute(h, DWMWA_SYSTEMBACKDROP_TYPE, ctypes.byref(sb), 4)
        if hr_sb == 0 and sb.value != DWMSBT_NONE:
            need_reapply = True
    except Exception:
        pass
    try:
        cp = ctypes.c_uint32(0)
        hr_cp = dwmapi.DwmGetWindowAttribute(h, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(cp), 4)
        if hr_cp == 0 and cp.value != DWMWCP_DONOTROUND:
            need_reapply = True
    except Exception:
        pass

    if need_reapply:
        reapply_transparent_dwm(h)

    eff_blur = _last_blur_strength.get(h, 3.0) if blur_strength is None else float(blur_strength)
    eff_vis = _last_visible.get(h, True) if visible is None else bool(visible)
    _last_blur_strength[h] = eff_blur
    _last_visible[h] = eff_vis

    if _IS_WIN11 and (force_recreate_composition or not _composition_active.get(h)):
        if _attach_composition_for_hwnd(h, eff_blur, force_recreate=force_recreate_composition):
            _composition_backdrop.set_visible(h, eff_vis)
            if eff_vis:
                _composition_backdrop.update_blur(h, blur_strength_to_sigma(eff_blur))
    return True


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
    _last_blur_strength[hwnd] = float(blur_strength)
    _last_visible.setdefault(hwnd, True)

    ok = _attach_composition_for_hwnd(hwnd, blur_strength)
    if not ok:
        if _IS_WIN11:
            _composition_active[hwnd] = False
            _disable_legacy_accent(hwnd)
        else:
            enable_acrylic_backdrop(hwnd, is_dark=is_dark, blur_strength=blur_strength)
            apply_rounded_region(hwnd, radius_px=radius_px, pad_px=pad_px)


def configure_settings_window(hwnd: int) -> None:
    """Configure a standalone frameless transparent settings window without WS_EX_TOOLWINDOW."""
    if not hwnd:
        return
    h = int(hwnd)
    register_protected_transparent_hwnd(h)
    install_transparent_window_hook(h)
    enforce_transparent_dwm_attributes(h)


def start_window_drag(hwnd: int) -> bool:
    """Initiate native Win32 caption dragging on a frameless window."""
    if not hwnd or not user32.IsWindow(hwnd):
        return False
    try:
        user32.ReleaseCapture()
        return bool(user32.PostMessageW(hwnd, WM_NCLBUTTONDOWN, HTCAPTION, 0))
    except Exception:
        return False


def get_cursor_pos() -> tuple[int, int] | None:
    """Return the current cursor position in physical screen coordinates."""
    pt = wintypes.POINT()
    if user32.GetCursorPos(ctypes.byref(pt)):
        return (int(pt.x), int(pt.y))
    return None


def move_window_pos(hwnd: int, x: int, y: int) -> bool:
    """Move a window without resizing or changing Z-order/activation."""
    if not hwnd or not user32.IsWindow(hwnd):
        return False
    try:
        return bool(
            user32.SetWindowPos(
                hwnd,
                0,
                int(round(x)),
                int(round(y)),
                0,
                0,
                SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE,
            )
        )
    except Exception:
        return False


def bring_window_to_front(hwnd: int) -> bool:
    """Restore (if minimized) and focus an existing window."""
    if not hwnd or not user32.IsWindow(hwnd):
        return False
    try:
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        user32.ShowWindow(hwnd, SW_SHOW)
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def set_window_click_through(hwnd: int, enabled: bool) -> bool:
    """Toggle cross-process mouse click-through via WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE."""
    if not hwnd:
        return False
    h = int(hwnd)
    if not user32.IsWindow(h):
        if not enabled:
            _click_through_hwnds.discard(h)
        return False
    try:
        kernel32.SetLastError(0)
        ex_style = int(user32.GetWindowLongW(h, GWL_EXSTYLE))
        if ex_style == 0 and int(kernel32.GetLastError()) != 0:
            return False
        if enabled:
            _click_through_hwnds.add(h)
        else:
            _click_through_hwnds.discard(h)
        if enabled:
            if h not in _had_layered_before_click_through:
                _had_layered_before_click_through[h] = bool(ex_style & WS_EX_LAYERED)
            new_style = ex_style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE
            if new_style != ex_style:
                user32.SetWindowLongW(h, GWL_EXSTYLE, new_style)
            # Required so WS_EX_LAYERED keeps the window visible instead of invisible
            user32.SetLayeredWindowAttributes(h, 0, 255, LWA_ALPHA)
            user32.SetWindowPos(
                h,
                0,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
            )
        else:
            had_layered = _had_layered_before_click_through.pop(h, False)
            new_style = ex_style & ~(WS_EX_TRANSPARENT | WS_EX_NOACTIVATE)
            if not had_layered:
                new_style &= ~WS_EX_LAYERED
            if new_style != ex_style:
                user32.SetWindowLongW(h, GWL_EXSTYLE, new_style)
            user32.SetWindowPos(
                h,
                0,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
            )
            reapply_transparent_dwm(h)
        return True
    except Exception:
        return False


def show_native_context_menu(
    hwnd: int,
    items: list[dict[str, Any]],
    screen_x: int | None = None,
    screen_y: int | None = None,
) -> str | None:
    """Display a native Win32 popup context menu and return the chosen item's id."""
    if not hwnd or not user32.IsWindow(hwnd) or not items:
        return None
    hmenu = user32.CreatePopupMenu()
    if not hmenu:
        return None
    cmd_map: dict[int, str] = {}
    try:
        for idx, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                continue
            if item.get("separator"):
                user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
                continue
            item_id = str(item.get("id") or "")
            label = str(item.get("label") or "")
            if not item_id or not label:
                continue
            flags = MF_STRING | (MF_CHECKED if item.get("checked") else 0)
            user32.AppendMenuW(hmenu, flags, idx, label)
            cmd_map[idx] = item_id

        cursor = get_cursor_pos()
        if cursor is not None:
            x, y = cursor
        elif screen_x is not None and screen_y is not None:
            x, y = int(round(screen_x)), int(round(screen_y))
        else:
            x, y = 0, 0

        user32.SetForegroundWindow(hwnd)
        selected = int(
            user32.TrackPopupMenu(
                hmenu,
                TPM_LEFTALIGN | TPM_RIGHTBUTTON | TPM_RETURNCMD,
                x,
                y,
                0,
                hwnd,
                None,
            )
        )
        user32.PostMessageW(hwnd, WM_NULL, 0, 0)
        return cmd_map.get(selected)
    except Exception:
        return None
    finally:
        try:
            user32.DestroyMenu(hmenu)
        except Exception:
            pass


def query_user_notification_state() -> int:
    """Return Windows SHQueryUserNotificationState enum value (5 = accepts notifications)."""
    try:
        state = ctypes.c_int(5)
        hr = shell32.SHQueryUserNotificationState(ctypes.byref(state))
        if hr == 0:
            return int(state.value)
    except Exception:
        pass
    return 5


_SHELL_WINDOW_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}


def get_foreground_process_info() -> dict[str, Any]:
    """Inspect the foreground window's PID, executable filename, and fullscreen status."""
    info: dict[str, Any] = {
        "hwnd": 0,
        "pid": 0,
        "exeName": "",
        "isFullscreen": False,
        "quns": query_user_notification_state(),
    }
    try:
        fg = user32.GetForegroundWindow()
        if not fg:
            return info
        fg_hwnd = int(fg)
        info["hwnd"] = fg_hwnd

        pid_val = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(fg, ctypes.byref(pid_val))
        pid = int(pid_val.value)
        info["pid"] = pid
        if pid:
            exe_path = _get_exe_path(pid)
            if exe_path:
                info["exeName"] = os.path.basename(exe_path)

        cls_buf = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(fg, cls_buf, len(cls_buf))
        if cls_buf.value in _SHELL_WINDOW_CLASSES:
            return info

        if not user32.IsWindowVisible(fg) or user32.IsIconic(fg):
            return info

        win_rect = wintypes.RECT()
        if not user32.GetWindowRect(fg, ctypes.byref(win_rect)):
            return info
        hmon = user32.MonitorFromWindow(fg, MONITOR_DEFAULTTONEAREST)
        if not hmon:
            return info
        mi = _MONITORINFO()
        mi.cbSize = ctypes.sizeof(_MONITORINFO)
        if not user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            return info
        mr = mi.rcMonitor
        tol = 2
        if (
            win_rect.left <= mr.left + tol
            and win_rect.top <= mr.top + tol
            and win_rect.right >= mr.right - tol
            and win_rect.bottom >= mr.bottom - tol
        ):
            info["isFullscreen"] = True
    except Exception:
        pass
    return info


def move_and_resize_window(
    hwnd: int,
    x: int,
    y: int,
    width: int,
    height: int,
    radius_px: int | None = None,
    pad_px: int | None = None,
    clip_rect: tuple[float, float, float, float] | None = None,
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
            SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOCOPYBITS,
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
                if clip_rect is not None and len(clip_rect) == 4:
                    cx, cy, cw, ch = clip_rect
                    offset_x = float(cx) * scale
                    offset_y = float(cy) * scale
                    geo_w = max(4.0, float(cw) * scale)
                    geo_h = max(4.0, float(ch) * scale)
                else:
                    pad_scaled = eff_pad * scale
                    offset_x = pad_scaled
                    offset_y = pad_scaled
                    geo_w = max(4.0, w - 2.0 * pad_scaled)
                    geo_h = max(4.0, h - 2.0 * pad_scaled)
                r_scaled = min(float(eff_radius) * scale, geo_w * 0.5, geo_h * 0.5)
                _composition_backdrop.update_geometry(
                    hwnd,
                    w,
                    h,
                    r_scaled,
                    offset_x=offset_x,
                    offset_y=offset_y,
                    geo_w=geo_w,
                    geo_h=geo_h,
                    wait=True,
                )
        elif radius_px is not None and not _IS_WIN11:
            apply_rounded_region(hwnd, radius_px=int(radius_px), pad_px=eff_pad)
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
    if not snap or snap == ctypes.c_void_p(-1).value:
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

    @_ENUM_WINDOWS_PROC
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


def _process_application_id(pid: int) -> str:
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wintypes.UINT(0)
        if kernel32.GetApplicationUserModelId(handle, ctypes.byref(size), None) != 122:
            return ""
        buffer = ctypes.create_unicode_buffer(size.value)
        if kernel32.GetApplicationUserModelId(handle, ctypes.byref(size), buffer) == 0:
            return buffer.value.casefold()
        return ""
    finally:
        kernel32.CloseHandle(handle)


def _window_application_id(hwnd: int) -> str:
    store = ctypes.c_void_p()
    if shell32.SHGetPropertyStoreForWindow(hwnd, ctypes.byref(_IID_PROPERTY_STORE), ctypes.byref(store)) < 0:
        return ""
    value = _PropVariant()
    try:
        result = _vcall(store, 5, ctypes.c_long, [ctypes.POINTER(_PropertyKey), ctypes.POINTER(_PropVariant)],
                        ctypes.byref(_APP_USER_MODEL_ID), ctypes.byref(value))
        return ctypes.wstring_at(value.text).casefold() if result >= 0 and value.value_type == 31 and value.text else ""
    finally:
        _OLE32.PropVariantClear(ctypes.byref(value))
        _release(store)


@dataclass(frozen=True)
class _NotificationWindow:
    hwnd: int
    pid: int
    exact_id: bool
    visible: bool
    area: int


def _notification_area(hwnd: int) -> int:
    placement = _WindowPlacement()
    placement.length = ctypes.sizeof(placement)
    if not user32.GetWindowPlacement(hwnd, ctypes.byref(placement)):
        return 0
    rect = placement.normal
    # The minimized rectangle is the taskbar tile. Use the restore dimensions.
    width, height = rect.right - rect.left, rect.bottom - rect.top
    return width * height if width >= 120 and height >= 80 else 0


def _notification_window_candidates(app_id: str, exe_names: tuple[str, ...]) -> tuple[list[_NotificationWindow], set[int]]:
    target_id = app_id.casefold()
    names = set(exe_names)
    basename = ntpath.basename(target_id)
    if basename.endswith(".exe"):
        names.add(basename)
    if target_id == "electron.app.antigravity":
        names.add("antigravity.exe")
    exe_pids = set(_find_pids_by_exe_names(names)) if names else set()
    is_qq = bool(_QQ_EXECUTABLES.intersection(names))
    tray_pids: set[int] = set()
    matches: list[_NotificationWindow] = []
    process_ids: dict[int, str] = {}

    @_ENUM_WINDOWS_PROC
    def collect(hwnd: int, _lparam: int) -> bool:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value or pid.value == os.getpid():
            return True
        cls = ctypes.create_unicode_buffer(96)
        user32.GetClassNameW(hwnd, cls, len(cls))
        if is_qq and pid.value in exe_pids and cls.value == "Electron_NotifyIconHostWindow":
            tray_pids.add(pid.value)
        ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if (user32.GetWindow(hwnd, GW_OWNER) or not user32.IsWindowEnabled(hwnd)
                or ex_style & (WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
                or user32.GetWindowLongW(hwnd, GWL_STYLE) & WS_CHILD):
            return True
        if is_qq and cls.value not in ("Chrome_WidgetWin_1", "TXGuiFoundation"):
            return True
        area = _notification_area(hwnd)
        if not area:
            return True
        cloaked = wintypes.DWORD()
        dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        if cloaked.value:
            return True
        window_id = _window_application_id(hwnd)
        if pid.value not in process_ids:
            process_ids[pid.value] = _process_application_id(pid.value)
        exact = (window_id or process_ids[pid.value]) == target_id
        registered_path = target_id if ntpath.isabs(target_id) else ""
        if not exact:
            if pid.value not in exe_pids or window_id:
                return True
            if registered_path and ntpath.normcase(_get_exe_path(pid.value) or "") != ntpath.normcase(registered_path):
                return True
        matches.append(_NotificationWindow(int(hwnd), pid.value, exact, bool(user32.IsWindowVisible(hwnd)), area))
        return True

    com_result = _OLE32.CoInitializeEx(None, 2)  # COINIT_APARTMENTTHREADED
    try:
        user32.EnumWindows(collect, 0)
    finally:
        if com_result >= 0:
            _OLE32.CoUninitialize()
    if is_qq and tray_pids:
        # A separate QQ login/helper process can also own a visible Electron frame.
        matches = [item for item in matches if item.exact_id or item.pid in tray_pids]
    return matches, exe_pids


def _pick_notification_window(matches: list[_NotificationWindow], *, qq: bool = False) -> _NotificationWindow | None:
    if any(item.exact_id for item in matches):
        matches = [item for item in matches if item.exact_id]
    if qq and len(matches) > 1:
        # QQ NT can create unowned chat/helper frames. Only restore an unambiguous primary frame.
        main, secondary, *_ = sorted(matches, key=lambda item: item.area, reverse=True)
        return main if main.pid == secondary.pid and main.area >= secondary.area * 2 else None
    if any(item.visible for item in matches):
        # EnumWindows lists top-level windows in Z order. Avoid activating an owned dialog.
        return next(item for item in matches if item.visible)
    if len(matches) == 1:
        return matches[0]
    return None


def _find_notification_window(app_id: str, exe_names: tuple[str, ...]) -> tuple[int, int]:
    matches, pids = _notification_window_candidates(app_id, exe_names)
    target = _pick_notification_window(matches, qq=bool(_QQ_EXECUTABLES.intersection(exe_names)))
    return (target.hwnd, target.pid) if target else (0, next(iter(sorted(pids)), 0))


def activate_notification_window(app_id: str, exe_names: tuple[str, ...]) -> str:
    """Return an empty string on verified foreground success, or an actionable error code."""
    matches, pids = _notification_window_candidates(app_id, exe_names)
    target = _pick_notification_window(matches, qq=bool(_QQ_EXECUTABLES.intersection(exe_names)))
    if target is None:
        if matches:
            return "window_ambiguous"
        return "window_not_found" if pids else "app_not_running"

    hwnd = target.hwnd
    deadline = time.monotonic() + 0.7
    if user32.IsIconic(hwnd) or not user32.IsWindowVisible(hwnd):
        command = SW_RESTORE if user32.IsIconic(hwnd) else SW_SHOW
        ctypes.set_last_error(0)
        if not _notification_user32.ShowWindowAsync(hwnd, command) and ctypes.get_last_error() == 5:
            return "access_denied"
    attempted = False
    while True:
        pid = wintypes.DWORD()
        if not user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)) or pid.value != target.pid:
            return "window_not_found"
        ready = user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd)
        if ready:
            if user32.GetForegroundWindow() == hwnd:
                return ""
            if not attempted:
                user32.SetForegroundWindow(hwnd)
                attempted = True
        if time.monotonic() >= deadline:
            break
        time.sleep(0.025)
    if not ready:
        return "restore_failed"
    # Windows can refuse foreground transfer. Request attention without overriding the lock.
    flash = _FlashInfo(ctypes.sizeof(_FlashInfo), hwnd, 2, 3, 0)  # FLASHW_TRAY
    user32.FlashWindowEx(ctypes.byref(flash))
    return "foreground_denied"


def get_notification_exe_icon(app_id: str, exe_names: tuple[str, ...]) -> str:
    _, pid = _find_notification_window(app_id, exe_names)
    path = _get_exe_path(pid) if pid else None
    if not path:
        return ""
    try:
        import clr

        clr.AddReference("System.Drawing")
        from System.Drawing import Icon
        from System.Drawing.Imaging import ImageFormat
        from System.IO import MemoryStream

        icon = Icon.ExtractAssociatedIcon(path)
        if icon is None:
            return ""
        try:
            bitmap = icon.ToBitmap()
            try:
                stream = MemoryStream()
                try:
                    bitmap.Save(stream, ImageFormat.Png)
                    encoded = base64.b64encode(bytes(stream.ToArray())).decode("ascii")
                    return f"data:image/png;base64,{encoded}"
                finally:
                    stream.Dispose()
            finally:
                bitmap.Dispose()
        finally:
            icon.Dispose()
    except Exception:
        return ""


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
