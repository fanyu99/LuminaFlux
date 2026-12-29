"""Real-time WASAPI loopback audio spectrum analyzer using pure ctypes.

Captures system output audio directly via Windows Core Audio (no pip deps),
computes a 256-point Radix-2 FFT with Hann windowing, and emits 24 smoothed
logarithmically spaced frequency bands in [0.0, 1.0] at ~30 fps.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import math
import struct
import threading
import time
import uuid
from typing import Any, Callable

ole32 = ctypes.windll.ole32
ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
ole32.CoInitializeEx.restype = ctypes.c_long
ole32.CoUninitialize.argtypes = []
ole32.CoCreateInstance.argtypes = [
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_void_p),
]
ole32.CoCreateInstance.restype = ctypes.c_long
ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]

COINIT_MULTITHREADED = 0
CLSCTX_ALL = 23
AUDCLNT_SHAREMODE_SHARED = 0
AUDCLNT_STREAMFLAGS_LOOPBACK = 0x00020000
AUDCLNT_BUFFERFLAGS_SILENT = 0x2


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_str(cls, s: str) -> "_GUID":
        uo = uuid.UUID(s)
        return cls(
            uo.time_low,
            uo.time_mid,
            uo.time_hi_version,
            (ctypes.c_ubyte * 8)(*uo.bytes[8:]),
        )


class _WAVEFORMATEX(ctypes.Structure):
    _fields_ = [
        ("wFormatTag", wintypes.WORD),
        ("nChannels", wintypes.WORD),
        ("nSamplesPerSec", wintypes.DWORD),
        ("nAvgBytesPerSec", wintypes.DWORD),
        ("nBlockAlign", wintypes.WORD),
        ("wBitsPerSample", wintypes.WORD),
        ("cbSize", wintypes.WORD),
    ]


_CLSID_MM_DEVICE_ENUMERATOR = _GUID.from_str("BCDE0395-E52F-467C-8E3D-C4579291692E")
_IID_IMM_DEVICE_ENUMERATOR = _GUID.from_str("A95664D2-9614-4F35-A746-DE8DB63617E6")
_IID_IAUDIO_CLIENT = _GUID.from_str("1CB9AD4C-DBFA-4c32-B178-C2F568A703B2")
_IID_IAUDIO_CAPTURE_CLIENT = _GUID.from_str("C8ADBD64-E71E-48a0-A4DE-185C395CD317")

_FFT_N = 256
_HALF_N = _FFT_N // 2
_HANN = [0.5 * (1.0 - math.cos(2.0 * math.pi * i / (_FFT_N - 1))) for i in range(_FFT_N)]

# Precompute bit-reversal indices for Radix-2 Cooley-Tukey FFT
_LOG_N = int(math.log2(_FFT_N))
_BITREV = [int(f"{i:0{_LOG_N}b}"[::-1], 2) for i in range(_FFT_N)]

# Precompute stage twiddle factors
_TWIDDLES: list[list[tuple[float, float]]] = []
_size = 2
while _size <= _FFT_N:
    half = _size // 2
    stage = [
        (math.cos(-2.0 * math.pi * k / _size), math.sin(-2.0 * math.pi * k / _size))
        for k in range(half)
    ]
    _TWIDDLES.append(stage)
    _size *= 2


def compute_fft_magnitudes(samples: list[float]) -> list[float]:
    """Compute magnitude spectrum [0..N/2-1] of 256 real samples using Radix-2 FFT."""
    re = [samples[_BITREV[i]] * _HANN[_BITREV[i]] for i in range(_FFT_N)]
    im = [0.0] * _FFT_N

    size = 2
    for stage in _TWIDDLES:
        half = size // 2
        for start in range(0, _FFT_N, size):
            for k in range(half):
                wr, wi = stage[k]
                i1 = start + k
                i2 = i1 + half
                tr = wr * re[i2] - wi * im[i2]
                ti = wr * im[i2] + wi * re[i2]
                re[i2] = re[i1] - tr
                im[i2] = im[i1] - ti
                re[i1] += tr
                im[i1] += ti
        size *= 2

    inv_n = 2.0 / _FFT_N
    return [math.hypot(re[k], im[k]) * inv_n for k in range(_HALF_N)]


def _build_band_bins(sample_rate: float, num_bands: int = 24, f_min: float = 45.0, f_max: float = 5800.0) -> list[tuple[int, int]]:
    nyquist = sample_rate * 0.5
    hi_cap = min(f_max, nyquist * 0.96)
    lo_cap = max(20.0, min(f_min, hi_cap * 0.5))
    bin_hz = sample_rate / _FFT_N
    ratio = hi_cap / lo_cap

    edges: list[tuple[int, int]] = []
    for i in range(num_bands):
        f0 = lo_cap * (ratio ** (i / num_bands))
        f1 = lo_cap * (ratio ** ((i + 1) / num_bands))
        b0 = max(1, min(_HALF_N - 1, int(f0 / bin_hz)))
        b1 = max(b0 + 1, min(_HALF_N, int(math.ceil(f1 / bin_hz))))
        edges.append((b0, b1))
    return edges


def _vcall(ptr: ctypes.c_void_p, idx: int, restype: Any, argtypes: list[Any], *args: Any) -> Any:
    vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p))[0]
    fn_addr = ctypes.cast(vtbl, ctypes.POINTER(ctypes.c_void_p))[idx]
    fn = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(fn_addr)
    return fn(ptr, *args)


def _release(ptr: ctypes.c_void_p | None) -> None:
    if ptr and ptr.value:
        try:
            _vcall(ptr, 2, ctypes.c_ulong, [])
        except Exception:
            pass


class AudioSpectrumService:
    """Streams real-time system audio spectrum bands via WASAPI loopback."""

    def __init__(
        self,
        on_spectrum: Callable[[list[float]], None] | None = None,
        num_bands: int = 24,
    ) -> None:
        self._on_spectrum = on_spectrum
        self._num_bands = num_bands
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._smooth = [0.0] * num_bands
        self._was_active = False

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="AudioSpectrumService", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=1.5)
            self._thread = None

    def _run(self) -> None:
        ole32.CoInitializeEx(None, COINIT_MULTITHREADED)
        try:
            while not self._stop_event.is_set():
                try:
                    self._capture_loop()
                except Exception:
                    pass
                if not self._stop_event.is_set():
                    self._stop_event.wait(1.0)
        finally:
            try:
                ole32.CoUninitialize()
            except Exception:
                pass

    def _capture_loop(self) -> None:
        enum_p: ctypes.c_void_p | None = None
        dev_p: ctypes.c_void_p | None = None
        ac_p: ctypes.c_void_p | None = None
        cap_p: ctypes.c_void_p | None = None
        fmt_p = ctypes.POINTER(_WAVEFORMATEX)()
        started = False
        try:
            enum_p = ctypes.c_void_p()
            hr = ole32.CoCreateInstance(
                ctypes.byref(_CLSID_MM_DEVICE_ENUMERATOR),
                None,
                CLSCTX_ALL,
                ctypes.byref(_IID_IMM_DEVICE_ENUMERATOR),
                ctypes.byref(enum_p),
            )
            if hr != 0:
                return

            dev_p = ctypes.c_void_p()
            hr = _vcall(enum_p, 4, ctypes.c_long, [ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)], 0, 0, ctypes.byref(dev_p))
            if hr != 0:
                return

            ac_p = ctypes.c_void_p()
            hr = _vcall(
                dev_p,
                3,
                ctypes.c_long,
                [ctypes.POINTER(_GUID), wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)],
                ctypes.byref(_IID_IAUDIO_CLIENT),
                CLSCTX_ALL,
                None,
                ctypes.byref(ac_p),
            )
            if hr != 0:
                return

            hr = _vcall(ac_p, 8, ctypes.c_long, [ctypes.POINTER(ctypes.POINTER(_WAVEFORMATEX))], ctypes.byref(fmt_p))
            if hr != 0 or not fmt_p:
                return
            fmt = fmt_p.contents
            n_ch = int(fmt.nChannels)
            sr = int(fmt.nSamplesPerSec)
            bps = int(fmt.wBitsPerSample)
            block_align = int(fmt.nBlockAlign)
            tag = int(fmt.wFormatTag)
            if n_ch <= 0 or sr <= 0 or block_align <= 0:
                return

            is_float = (bps == 32 and tag in (3, 0xFFFE))
            is_pcm16 = (bps == 16)
            if not (is_float or is_pcm16):
                return

            # Initialize shared-mode loopback (100ms buffer = 1,000,000 x 100ns)
            hr = _vcall(
                ac_p,
                3,
                ctypes.c_long,
                [ctypes.c_int, wintypes.DWORD, ctypes.c_longlong, ctypes.c_longlong, ctypes.c_void_p, ctypes.c_void_p],
                AUDCLNT_SHAREMODE_SHARED,
                AUDCLNT_STREAMFLAGS_LOOPBACK,
                1_000_000,
                0,
                fmt_p,
                None,
            )
            if hr != 0:
                return

            cap_p = ctypes.c_void_p()
            hr = _vcall(
                ac_p,
                14,
                ctypes.c_long,
                [ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)],
                ctypes.byref(_IID_IAUDIO_CAPTURE_CLIENT),
                ctypes.byref(cap_p),
            )
            if hr != 0:
                return

            hr = _vcall(ac_p, 10, ctypes.c_long, [])
            if hr != 0:
                return
            started = True

            downsample = 4
            eff_sr = sr / downsample
            band_bins = _build_band_bins(eff_sr, num_bands=self._num_bands)
            ring = [0.0] * _FFT_N
            ring_pos = 0
            ds_acc = 0.0
            ds_cnt = 0
            last_push = 0.0

            while not self._stop_event.is_set():
                got_audio = False
                while not self._stop_event.is_set():
                    pkt = wintypes.UINT(0)
                    hr = _vcall(cap_p, 5, ctypes.c_long, [ctypes.POINTER(wintypes.UINT)], ctypes.byref(pkt))
                    if hr != 0:
                        return  # Trigger reconnect (e.g. AUDCLNT_E_DEVICE_INVALIDATED)
                    if pkt.value == 0:
                        break

                    data_p = ctypes.c_void_p()
                    n_frames = wintypes.UINT(0)
                    flags = wintypes.DWORD(0)
                    hr = _vcall(
                        cap_p,
                        3,
                        ctypes.c_long,
                        [
                            ctypes.POINTER(ctypes.c_void_p),
                            ctypes.POINTER(wintypes.UINT),
                            ctypes.POINTER(wintypes.DWORD),
                            ctypes.c_void_p,
                            ctypes.c_void_p,
                        ],
                        ctypes.byref(data_p),
                        ctypes.byref(n_frames),
                        ctypes.byref(flags),
                        None,
                        None,
                    )
                    if hr != 0:
                        return
                    frames = int(n_frames.value)
                    try:
                        if frames > 0 and data_p.value and not (flags.value & AUDCLNT_BUFFERFLAGS_SILENT):
                            raw = ctypes.string_at(data_p.value, frames * block_align)
                            got_audio = True
                            if is_float:
                                inv_ch = 1.0 / n_ch
                                step = n_ch * 4
                                for f_idx in range(0, frames * block_align, step):
                                    s_val = 0.0
                                    for c in range(n_ch):
                                        s_val += struct.unpack_from("<f", raw, f_idx + c * 4)[0]
                                    ds_acc += s_val * inv_ch
                                    ds_cnt += 1
                                    if ds_cnt >= downsample:
                                        ring[ring_pos] = ds_acc / ds_cnt
                                        ring_pos = (ring_pos + 1) % _FFT_N
                                        ds_acc = 0.0
                                        ds_cnt = 0
                            else:
                                inv_ch = 1.0 / (n_ch * 32768.0)
                                step = n_ch * 2
                                for f_idx in range(0, frames * block_align, step):
                                    s_val = 0.0
                                    for c in range(n_ch):
                                        s_val += struct.unpack_from("<h", raw, f_idx + c * 2)[0]
                                    ds_acc += s_val * inv_ch
                                    ds_cnt += 1
                                    if ds_cnt >= downsample:
                                        ring[ring_pos] = ds_acc / ds_cnt
                                        ring_pos = (ring_pos + 1) % _FFT_N
                                        ds_acc = 0.0
                                        ds_cnt = 0
                    finally:
                        _vcall(cap_p, 4, ctypes.c_long, [wintypes.UINT], n_frames.value)

                now = time.monotonic()
                if now - last_push >= 0.032:
                    last_push = now
                    if got_audio:
                        ordered = ring[ring_pos:] + ring[:ring_pos]
                        mags = compute_fft_magnitudes(ordered)
                        raw_bands = [0.0] * self._num_bands
                        for i, (b0, b1) in enumerate(band_bins):
                            pk = 0.0
                            for b in range(b0, b1):
                                if mags[b] > pk:
                                    pk = mags[b]
                            # Perceptual logarithmic scaling for natural music waves
                            val = math.log1p(pk * 26.0) / 2.25
                            raw_bands[i] = max(0.0, min(1.0, val))
                    else:
                        raw_bands = [0.0] * self._num_bands

                    max_val = 0.0
                    for i in range(self._num_bands):
                        target = raw_bands[i]
                        cur = self._smooth[i]
                        alpha = 0.60 if target > cur else 0.22
                        cur += (target - cur) * alpha
                        if cur < 0.002:
                            cur = 0.0
                        self._smooth[i] = cur
                        if cur > max_val:
                            max_val = cur

                    if max_val >= 0.004:
                        self._was_active = True
                        if self._on_spectrum:
                            self._on_spectrum([round(v, 3) for v in self._smooth])
                    elif self._was_active:
                        self._was_active = False
                        self._smooth = [0.0] * self._num_bands
                        if self._on_spectrum:
                            self._on_spectrum([0.0] * self._num_bands)

                self._stop_event.wait(0.025)
        finally:
            if started and ac_p:
                try:
                    _vcall(ac_p, 11, ctypes.c_long, [])
                except Exception:
                    pass
            _release(cap_p)
            _release(ac_p)
            _release(dev_p)
            _release(enum_p)
            if fmt_p:
                try:
                    ole32.CoTaskMemFree(fmt_p)
                except Exception:
                    pass
