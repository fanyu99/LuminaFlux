"""Windows system theme & accent color reader via winreg."""
from __future__ import annotations

import colorsys
from typing import Any

try:
    import winreg
except Exception:
    winreg = None


def _clamp_u8(v: float) -> int:
    return max(0, min(255, int(round(v))))


def _rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{_clamp_u8(r):02X}{_clamp_u8(g):02X}{_clamp_u8(b):02X}"


def _rgb_norm(r: int, g: int, b: int) -> list[float]:
    return [
        round(_clamp_u8(r) / 255.0, 4),
        round(_clamp_u8(g) / 255.0, 4),
        round(_clamp_u8(b) / 255.0, 4),
    ]


def _adjust_hsl(
    rgb: tuple[int, int, int],
    l_min: float | None = None,
    l_max: float | None = None,
    s_boost: float = 0.0,
    s_max: float | None = None,
    h_shift: float = 0.0,
) -> tuple[int, int, int]:
    r, g, b = [_clamp_u8(c) / 255.0 for c in rgb]
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    h = (h + h_shift) % 1.0
    s = max(0.0, min(1.0, s + s_boost))
    if s_max is not None:
        s = min(s, s_max)
    if l_min is not None:
        l = max(l, l_min)
    if l_max is not None:
        l = min(l, l_max)
    nr, ng, nb = colorsys.hls_to_rgb(h, l, s)
    return (_clamp_u8(nr * 255.0), _clamp_u8(ng * 255.0), _clamp_u8(nb * 255.0))


def _blend_rgb(c_a: tuple[int, int, int], c_b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return (
        _clamp_u8(c_a[0] * (1.0 - t) + c_b[0] * t),
        _clamp_u8(c_a[1] * (1.0 - t) + c_b[1] * t),
        _clamp_u8(c_a[2] * (1.0 - t) + c_b[2] * t),
    )


def _read_reg_value(path: str, name: str) -> Any:
    if winreg is None:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            val, _ = winreg.QueryValueEx(key, name)
            return val
    except Exception:
        return None


def get_windows_system_theme() -> dict[str, Any]:
    personalize_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    dwm_path = r"Software\Microsoft\Windows\DWM"
    accent_path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Accent"

    apps_light = _read_reg_value(personalize_path, "AppsUseLightTheme")
    if apps_light is None:
        apps_light = _read_reg_value(personalize_path, "SystemUsesLightTheme")
    is_dark = apps_light != 1

    palette_raw = _read_reg_value(accent_path, "AccentPalette")
    palette: list[tuple[int, int, int]] = []
    if isinstance(palette_raw, (bytes, bytearray)) and len(palette_raw) >= 32:
        for i in range(8):
            off = i * 4
            palette.append((palette_raw[off], palette_raw[off + 1], palette_raw[off + 2]))

    accent_dword = _read_reg_value(dwm_path, "AccentColor")
    if isinstance(accent_dword, int):
        raw_rgb = (
            accent_dword & 0xFF,
            (accent_dword >> 8) & 0xFF,
            (accent_dword >> 16) & 0xFF,
        )
    elif len(palette) >= 4:
        raw_rgb = palette[3]
    else:
        colorization = _read_reg_value(dwm_path, "ColorizationColor")
        if isinstance(colorization, int):
            raw_rgb = (
                (colorization >> 16) & 0xFF,
                (colorization >> 8) & 0xFF,
                colorization & 0xFF,
            )
        else:
            raw_rgb = (0, 120, 212)

    raw_hex = _rgb_to_hex(*raw_rgb)
    base_accent = palette[3] if len(palette) >= 4 else raw_rgb

    if is_dark:
        a1 = _adjust_hsl(base_accent, l_min=0.46, l_max=0.78)
        if len(palette) >= 2:
            a2 = _adjust_hsl(palette[1], l_min=0.58, l_max=0.88)
        else:
            a2 = _adjust_hsl(a1, l_min=0.60, l_max=0.88, h_shift=0.04)
        if len(palette) >= 8:
            a3 = _blend_rgb(palette[4], palette[7], 0.22)
        else:
            a3 = _adjust_hsl(a1, l_min=0.30, l_max=0.58, h_shift=0.07)
        bg_h, _, bg_s = colorsys.rgb_to_hls(a1[0] / 255.0, a1[1] / 255.0, a1[2] / 255.0)
        br, bg_c, bb = colorsys.hls_to_rgb(bg_h, 0.055, min(bg_s, 0.18))
        bg_rgb = (_clamp_u8(br * 255.0), _clamp_u8(bg_c * 255.0), _clamp_u8(bb * 255.0))
    else:
        a1 = _adjust_hsl(base_accent, l_min=0.28, l_max=0.56)
        if len(palette) >= 5:
            a2 = _adjust_hsl(palette[4], l_min=0.22, l_max=0.48)
        else:
            a2 = _adjust_hsl(a1, l_min=0.22, l_max=0.46, h_shift=0.04)
        if len(palette) >= 8:
            a3 = _blend_rgb(palette[2], palette[7], 0.22)
        else:
            a3 = _adjust_hsl(a1, l_min=0.48, l_max=0.74, h_shift=0.07)
        bg_h, _, bg_s = colorsys.rgb_to_hls(a1[0] / 255.0, a1[1] / 255.0, a1[2] / 255.0)
        br, bg_c, bb = colorsys.hls_to_rgb(bg_h, 0.93, min(bg_s, 0.14))
        bg_rgb = (_clamp_u8(br * 255.0), _clamp_u8(bg_c * 255.0), _clamp_u8(bb * 255.0))

    lum = (0.2126 * a1[0] + 0.7152 * a1[1] + 0.0722 * a1[2]) / 255.0
    fab_text = "#0b0f17" if lum > 0.52 else "#ffffff"
    accent1_hex = _rgb_to_hex(*a1)
    accent2_hex = _rgb_to_hex(*a2)
    bg_hex = _rgb_to_hex(*bg_rgb)

    return {
        "source": "windows-system",
        "isDark": is_dark,
        "label": f"Windows {'深色' if is_dark else '浅色'} · {raw_hex}",
        "rawAccent": raw_hex,
        "accent1": accent1_hex,
        "accent2": accent2_hex,
        "accent1Rgb": f"{a1[0]}, {a1[1]}, {a1[2]}",
        "accent2Rgb": f"{a2[0]}, {a2[1]}, {a2[2]}",
        "accent3Rgb": f"{a3[0]}, {a3[1]}, {a3[2]}",
        "glow": f"rgba({a1[0]}, {a1[1]}, {a1[2]}, {0.36 if is_dark else 0.26})",
        "fabText": fab_text,
        "bgHex": bg_hex,
        "c1": _rgb_norm(*a1),
        "c2": _rgb_norm(*a2),
        "c3": _rgb_norm(*a3),
        "bg": _rgb_norm(*bg_rgb),
        "signature": f"{int(is_dark)}:{raw_hex}:{accent1_hex}:{accent2_hex}",
    }
