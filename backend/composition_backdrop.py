"""Native Windows.UI.Composition rounded Gaussian blur backdrop using ctypes.

Renders a silky anti-aliased rounded frosted-glass surface directly via DWM
Composition (HostBackdropBrush -> D2D1GaussianBlur -> CompositionGeometricClip)
without SetWindowCompositionAttribute's unclipped rectangular blur bug on Win11.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import queue
import threading
import uuid
from typing import Any

user32 = ctypes.windll.user32
combase = ctypes.windll.combase
coremsg = ctypes.windll.CoreMessaging

WM_APP = 0x8000
WM_QUIT = 0x0012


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


def _guid_eq(a: _GUID, b: _GUID) -> bool:
    return ctypes.string_at(ctypes.byref(a), 16) == ctypes.string_at(ctypes.byref(b), 16)


class _Vector2(ctypes.Structure):
    _fields_ = [("x", ctypes.c_float), ("y", ctypes.c_float)]


class _DispatcherQueueOptions(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.c_uint32),
        ("threadType", ctypes.c_int32),
        ("apartmentType", ctypes.c_int32),
    ]


class _COMObj(ctypes.Structure):
    _fields_ = [("lpVtbl", ctypes.c_void_p)]


# Configure 64-bit safe ctypes signatures
combase.RoInitialize.argtypes = [ctypes.c_int]
combase.RoInitialize.restype = ctypes.c_long
combase.WindowsCreateString.argtypes = [wintypes.LPCWSTR, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
combase.WindowsCreateString.restype = ctypes.c_long
combase.WindowsDeleteString.argtypes = [ctypes.c_void_p]
combase.WindowsDeleteString.restype = ctypes.c_long
combase.RoActivateInstance.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
combase.RoActivateInstance.restype = ctypes.c_long
combase.RoGetActivationFactory.argtypes = [ctypes.c_void_p, ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)]
combase.RoGetActivationFactory.restype = ctypes.c_long
coremsg.CreateDispatcherQueueController.argtypes = [_DispatcherQueueOptions, ctypes.POINTER(ctypes.c_void_p)]
coremsg.CreateDispatcherQueueController.restype = ctypes.c_long

user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = wintypes.BOOL
user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]

# Exact WinRT IIDs verified against Windows SDK 10.0.28000.0
_IID_IUNKNOWN = _GUID.from_str("00000000-0000-0000-C000-000000000046")
_IID_IINSPECTABLE = _GUID.from_str("AF86E2E0-B12D-4c6a-9C5A-D7AA65101E90")
_IID_IGRAPHICS_EFFECT = _GUID.from_str("cb51c0ce-8fe6-4636-b202-861faa07d8f3")
_IID_IGRAPHICS_EFFECT_SOURCE = _GUID.from_str("2d8f9ddc-4339-4eb9-9216-f9deb75658a2")
_IID_IGRAPHICS_EFFECT_D2D1_INTEROP = _GUID.from_str("2FC57384-A068-44D7-A331-30982FCF7177")
_CLSID_D2D1_GAUSSIAN_BLUR = _GUID.from_str("1feb6d69-2fe6-4ac9-8c58-1d7f93e7a6a5")
_IID_IPROPERTY_VALUE = _GUID.from_str("4bd682dd-7554-40e9-9a9b-82654ede7e62")
_IID_IPROPERTY_VALUE_STATICS = "629bdbc8-d932-4ff4-96b9-8d96c5c1e858"

_IID_ICOMPOSITOR = "b403ca50-7f8c-4e83-985f-cc45060036d8"
_IID_ICOMPOSITOR3 = "c9dd8ef0-6eb1-4e3c-a658-675d9c64d4ab"
_IID_ICOMPOSITOR5 = "48ea31ad-7fcd-4076-a79c-90cc4b852c9b"
_IID_ICOMPOSITOR6 = "7a38b2bd-cec8-4eeb-830f-d8d07aedebc3"
_IID_ICOMPOSITOR_DESKTOP_INTEROP = "29E691FA-4567-4DCA-B319-D0F207EB6807"
_IID_ICOMPOSITION_TARGET = "a1bea8ba-d726-4663-8129-6b5e7927ffa6"
_IID_IVISUAL = "117e202d-a859-4c89-873b-c2aa566788e3"
_IID_ICOMPOSITION_EFFECT_SOURCE_PARAM_FACTORY = "b3d9f276-aba3-4724-acf3-d0397464db1c"


def _make_hstring(s: str) -> ctypes.c_void_p:
    h = ctypes.c_void_p()
    hr = combase.WindowsCreateString(s, len(s), ctypes.byref(h))
    if hr != 0:
        raise OSError(f"WindowsCreateString failed: 0x{hr & 0xFFFFFFFF:08x}")
    return h


def _free_hstring(h: ctypes.c_void_p | None) -> None:
    if h and h.value:
        try:
            combase.WindowsDeleteString(h)
        except Exception:
            pass


def _vcall(ptr: ctypes.c_void_p, idx: int, restype: Any, argtypes: list[Any], *args: Any) -> Any:
    vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p))[0]
    fn_addr = ctypes.cast(vtbl, ctypes.POINTER(ctypes.c_void_p))[idx]
    fn = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(fn_addr)
    return fn(ptr, *args)


def _qi(ptr: ctypes.c_void_p, iid_str: str) -> ctypes.c_void_p:
    gid = _GUID.from_str(iid_str)
    out = ctypes.c_void_p()
    hr = _vcall(
        ptr,
        0,
        ctypes.c_long,
        [ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)],
        ctypes.byref(gid),
        ctypes.byref(out),
    )
    if hr != 0 or not out.value:
        raise OSError(f"QueryInterface({iid_str}) failed: 0x{hr & 0xFFFFFFFF:08x}")
    return out


def _addref(ptr: ctypes.c_void_p) -> int:
    return int(_vcall(ptr, 1, ctypes.c_ulong, []))


def _release(ptr: ctypes.c_void_p | None) -> None:
    if ptr and ptr.value:
        try:
            _vcall(ptr, 2, ctypes.c_ulong, [])
        except Exception:
            pass


def blur_strength_to_sigma(blur_strength: float) -> float:
    """Map UI blur slider (1.0..20.0, default 3.0) to D2D1 GaussianBlur sigma."""
    return max(3.5, min(40.0, float(blur_strength) * 3.5))


class _GaussianBlurEffectCOM:
    """Minimal COM implementation of IGraphicsEffect + IGraphicsEffectD2D1Interop."""

    def __init__(self, blur_sigma: float, source_param: ctypes.c_void_p, prop_factory: ctypes.c_void_p) -> None:
        self.refcount = 1
        self.blur_sigma = float(blur_sigma)
        self.source_param = source_param
        self._name_h = _make_hstring("GaussianBlur")
        self._props: list[ctypes.c_void_p] = []

        # [0] StandardDeviation (float) -> CreateSingle at index 14
        pv0 = ctypes.c_void_p()
        hr = _vcall(prop_factory, 14, ctypes.c_long, [ctypes.c_float, ctypes.POINTER(ctypes.c_void_p)], self.blur_sigma, ctypes.byref(pv0))
        if hr != 0:
            raise OSError(f"CreateSingle failed: 0x{hr & 0xFFFFFFFF:08x}")
        self._props.append(_qi(pv0, "4bd682dd-7554-40e9-9a9b-82654ede7e62"))
        _release(pv0)

        # [1] Optimization=Balanced(1), [2] BorderMode=Hard(1) -> CreateUInt32 at index 11
        for val in (1, 1):
            pv = ctypes.c_void_p()
            hr = _vcall(prop_factory, 11, ctypes.c_long, [ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)], val, ctypes.byref(pv))
            if hr != 0:
                raise OSError(f"CreateUInt32 failed: 0x{hr & 0xFFFFFFFF:08x}")
            self._props.append(_qi(pv, "4bd682dd-7554-40e9-9a9b-82654ede7e62"))
            _release(pv)

        self._build_vtables()

    def _build_vtables(self) -> None:
        QI_T = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p))
        AR_T = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)
        GETIIDS_T = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_void_p))
        GETRN_T = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
        GETTL_T = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int))
        GETNAME_T = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
        PUTNAME_T = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)

        GETEFFID_T = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(_GUID))
        GETMAP_T = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_int))
        GETCNT_T = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint))
        GETPROP_T = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p))
        GETSRC_T = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p))

        def do_qi(_this: Any, riid: Any, ppv: Any) -> int:
            g0 = riid.contents
            if (
                _guid_eq(g0, _IID_IUNKNOWN)
                or _guid_eq(g0, _IID_IINSPECTABLE)
                or _guid_eq(g0, _IID_IGRAPHICS_EFFECT)
                or _guid_eq(g0, _IID_IGRAPHICS_EFFECT_SOURCE)
            ):
                ppv[0] = ctypes.addressof(self._obj_main)
                self.refcount += 1
                return 0
            if _guid_eq(g0, _IID_IGRAPHICS_EFFECT_D2D1_INTEROP):
                ppv[0] = ctypes.addressof(self._obj_interop)
                self.refcount += 1
                return 0
            ppv[0] = 0
            return -2147467262  # E_NOINTERFACE

        def do_addref(_this: Any) -> int:
            self.refcount += 1
            return self.refcount

        def do_release(_this: Any) -> int:
            self.refcount -= 1
            return self.refcount

        def do_getiids(_this: Any, cnt: Any, iids: Any) -> int:
            cnt[0] = 0
            iids[0] = 0
            return 0

        def do_getrn(_this: Any, hs: Any) -> int:
            hs[0] = _make_hstring("GaussianBlurEffect").value
            return 0

        def do_gettl(_this: Any, tl: Any) -> int:
            tl[0] = 0
            return 0

        def do_getname(_this: Any, hs: Any) -> int:
            hs[0] = _make_hstring("GaussianBlur").value
            return 0

        def do_putname(_this: Any, _hs: Any) -> int:
            return 0

        def do_geteffid(_this: Any, gid: Any) -> int:
            ctypes.memmove(gid, ctypes.byref(_CLSID_D2D1_GAUSSIAN_BLUR), 16)
            return 0

        def do_getmap(_this: Any, name: str, idx: Any, mapping: Any) -> int:
            if name == "BlurAmount":
                idx[0] = 0
                mapping[0] = 1  # GRAPHICS_EFFECT_PROPERTY_MAPPING_DIRECT
                return 0
            return -2147024809  # E_INVALIDARG

        def do_getpcnt(_this: Any, cnt: Any) -> int:
            cnt[0] = len(self._props)
            return 0

        def do_getprop(_this: Any, idx: int, out: Any) -> int:
            if 0 <= idx < len(self._props):
                p = self._props[idx]
                _addref(p)
                out[0] = p.value
                return 0
            return -2147024809

        def do_getsrc(_this: Any, idx: int, out: Any) -> int:
            if idx == 0:
                sp = _qi(self.source_param, "2d8f9ddc-4339-4eb9-9216-f9deb75658a2")
                out[0] = sp.value
                return 0
            return -2147024809

        def do_getscnt(_this: Any, cnt: Any) -> int:
            cnt[0] = 1
            return 0

        self._cbs = [
            QI_T(do_qi), AR_T(do_addref), AR_T(do_release),
            GETIIDS_T(do_getiids), GETRN_T(do_getrn), GETTL_T(do_gettl),
            GETNAME_T(do_getname), PUTNAME_T(do_putname),
            GETEFFID_T(do_geteffid), GETMAP_T(do_getmap), GETCNT_T(do_getpcnt),
            GETPROP_T(do_getprop), GETSRC_T(do_getsrc), GETCNT_T(do_getscnt),
        ]
        self._vtbl_main = (ctypes.c_void_p * 8)(*[ctypes.cast(c, ctypes.c_void_p).value for c in self._cbs[:8]])
        self._vtbl_interop = (ctypes.c_void_p * 9)(*[ctypes.cast(c, ctypes.c_void_p).value for c in (self._cbs[:3] + self._cbs[8:])])
        self._obj_main = _COMObj(ctypes.addressof(self._vtbl_main))
        self._obj_interop = _COMObj(ctypes.addressof(self._vtbl_interop))
        self.ptr = ctypes.c_void_p(ctypes.addressof(self._obj_main))

    def release_props(self) -> None:
        for p in self._props:
            _release(p)
        self._props.clear()
        _free_hstring(self._name_h)
        self._name_h = None


class _TargetEntry:
    __slots__ = (
        "hwnd", "target", "ct", "sv", "vis", "geo", "clip",
        "host_brush", "eff_fac", "eff_brush", "effect_com", "sigma", "visible",
    )

    def __init__(self, hwnd: int) -> None:
        self.hwnd = hwnd
        self.target: ctypes.c_void_p | None = None
        self.ct: ctypes.c_void_p | None = None
        self.sv: ctypes.c_void_p | None = None
        self.vis: ctypes.c_void_p | None = None
        self.geo: ctypes.c_void_p | None = None
        self.clip: ctypes.c_void_p | None = None
        self.host_brush: ctypes.c_void_p | None = None
        self.eff_fac: ctypes.c_void_p | None = None
        self.eff_brush: ctypes.c_void_p | None = None
        self.effect_com: _GaussianBlurEffectCOM | None = None
        self.sigma: float = 0.0
        self.visible: bool = True

    def release_brush(self) -> None:
        _release(self.eff_brush)
        self.eff_brush = None
        _release(self.eff_fac)
        self.eff_fac = None
        if self.effect_com is not None:
            self.effect_com.release_props()
            self.effect_com = None

    def release_all(self) -> None:
        self.release_brush()
        _release(self.host_brush)
        self.host_brush = None
        _release(self.clip)
        self.clip = None
        _release(self.geo)
        self.geo = None
        _release(self.vis)
        self.vis = None
        _release(self.sv)
        self.sv = None
        _release(self.ct)
        self.ct = None
        _release(self.target)
        self.target = None


class CompositionBackdrop:
    """Manages Windows.UI.Composition rounded Gaussian blur targets on a dedicated STA thread."""

    def __init__(self) -> None:
        self._q: queue.Queue[tuple[str, tuple[Any, ...], threading.Event | None, list[Any] | None]] = queue.Queue()
        self._ready = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._tid: int = 0
        self._init_ok: bool = False
        self._disposed: bool = False

        # Owned strictly by the STA thread
        self._dq_ctrl: ctypes.c_void_p | None = None
        self._comp_insp: ctypes.c_void_p | None = None
        self._comp: ctypes.c_void_p | None = None
        self._comp3: ctypes.c_void_p | None = None
        self._comp5: ctypes.c_void_p | None = None
        self._comp6: ctypes.c_void_p | None = None
        self._comp_desktop: ctypes.c_void_p | None = None
        self._pv_fac: ctypes.c_void_p | None = None
        self._src_param: ctypes.c_void_p | None = None
        self._h_backdrop: ctypes.c_void_p | None = None
        self._targets: dict[int, _TargetEntry] = {}

    def _ensure_started(self) -> bool:
        with self._lock:
            if self._disposed:
                return False
            if self._thread is not None and self._thread.is_alive():
                return self._init_ok
            self._ready.clear()
            self._thread = threading.Thread(target=self._run_sta, name="CompositionBackdrop", daemon=True)
            self._thread.start()
        self._ready.wait(timeout=8.0)
        return self._init_ok

    def _post(self, cmd: str, args: tuple[Any, ...], wait: bool = False, timeout: float = 2.0) -> Any:
        if wait:
            ev = threading.Event()
            box: list[Any] = [False]
            self._q.put((cmd, args, ev, box))
            if self._tid:
                user32.PostThreadMessageW(self._tid, WM_APP, 0, 0)
            ev.wait(timeout=timeout)
            return box[0]
        self._q.put((cmd, args, None, None))
        if self._tid:
            user32.PostThreadMessageW(self._tid, WM_APP, 0, 0)
        return None

    def attach(
        self,
        hwnd: int,
        width: float,
        height: float,
        radius: float,
        blur_sigma: float = 10.5,
        offset_x: float = 0.0,
        offset_y: float = 0.0,
        geo_w: float | None = None,
        geo_h: float | None = None,
        force_recreate: bool = False,
    ) -> bool:
        if not hwnd:
            return False
        if not self._ensure_started():
            return False
        try:
            return bool(
                self._post(
                    "attach",
                    (
                        int(hwnd),
                        float(width),
                        float(height),
                        float(radius),
                        float(blur_sigma),
                        float(offset_x),
                        float(offset_y),
                        float(geo_w) if geo_w is not None else None,
                        float(geo_h) if geo_h is not None else None,
                        bool(force_recreate),
                    ),
                    wait=True,
                    timeout=5.0,
                )
            )
        except Exception:
            return False

    def detach(self, hwnd: int) -> None:
        if not hwnd or not self._init_ok or self._disposed:
            return
        self._post("detach", (int(hwnd),), wait=False)

    def update_geometry(
        self,
        hwnd: int,
        width: float,
        height: float,
        radius: float,
        offset_x: float = 0.0,
        offset_y: float = 0.0,
        geo_w: float | None = None,
        geo_h: float | None = None,
        wait: bool = False,
    ) -> None:
        if not hwnd or not self._init_ok or self._disposed:
            return
        try:
            self._post(
                "geom",
                (
                    int(hwnd),
                    float(width),
                    float(height),
                    float(radius),
                    float(offset_x),
                    float(offset_y),
                    float(geo_w) if geo_w is not None else None,
                    float(geo_h) if geo_h is not None else None,
                ),
                wait=bool(wait),
                timeout=0.5,
            )
        except Exception:
            pass

    def update_clip_rect(
        self,
        hwnd: int,
        offset_x: float,
        offset_y: float,
        geo_w: float,
        geo_h: float,
        radius: float,
    ) -> None:
        if not hwnd or not self._init_ok or self._disposed:
            return
        self._post(
            "clip",
            (
                int(hwnd),
                float(offset_x),
                float(offset_y),
                float(geo_w),
                float(geo_h),
                float(radius),
            ),
            wait=False,
        )

    def update_blur(self, hwnd: int, blur_sigma: float) -> None:
        if not hwnd or not self._init_ok or self._disposed:
            return
        self._post("blur", (int(hwnd), float(blur_sigma)), wait=False)

    def set_visible(self, hwnd: int, visible: bool) -> None:
        if not hwnd or not self._init_ok or self._disposed:
            return
        self._post("visible", (int(hwnd), bool(visible)), wait=False)

    def dispose(self) -> None:
        with self._lock:
            if self._disposed:
                return
            self._disposed = True
            tid = self._tid
            t = self._thread
        if tid:
            self._q.put(("quit", (), None, None))
            user32.PostThreadMessageW(tid, WM_APP, 0, 0)
            user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)
        if t and t.is_alive():
            t.join(timeout=1.5)

    def _run_sta(self) -> None:
        self._tid = int(ctypes.windll.kernel32.GetCurrentThreadId())
        # Force message queue creation before signaling ready
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0) if hasattr(user32, "PeekMessageW") else None

        try:
            self._init_com()
            self._init_ok = True
        except Exception:
            self._init_ok = False
            self._ready.set()
            self._cleanup_com()
            return

        self._ready.set()

        while True:
            self._drain_queue()
            ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if ret <= 0:
                break
            if msg.message == WM_APP:
                if self._drain_queue():
                    break
                continue
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        self._cleanup_com()

    def _init_com(self) -> None:
        hr = combase.RoInitialize(0)  # RO_INIT_SINGLETHREADED
        if hr not in (0, 1):  # S_OK or S_FALSE
            raise OSError(f"RoInitialize failed: 0x{hr & 0xFFFFFFFF:08x}")

        dq_opts = _DispatcherQueueOptions(ctypes.sizeof(_DispatcherQueueOptions), 2, 2)  # DQTYPE_THREAD_CURRENT, DQTAT_COM_STA
        dq_ctrl = ctypes.c_void_p()
        hr = coremsg.CreateDispatcherQueueController(dq_opts, ctypes.byref(dq_ctrl))
        if hr != 0:
            raise OSError(f"CreateDispatcherQueueController failed: 0x{hr & 0xFFFFFFFF:08x}")
        self._dq_ctrl = dq_ctrl

        h_comp = _make_hstring("Windows.UI.Composition.Compositor")
        try:
            comp_insp = ctypes.c_void_p()
            hr = combase.RoActivateInstance(h_comp, ctypes.byref(comp_insp))
            if hr != 0:
                raise OSError(f"RoActivateInstance Compositor failed: 0x{hr & 0xFFFFFFFF:08x}")
            self._comp_insp = comp_insp
        finally:
            _free_hstring(h_comp)

        self._comp = _qi(self._comp_insp, _IID_ICOMPOSITOR)
        self._comp3 = _qi(self._comp_insp, _IID_ICOMPOSITOR3)
        self._comp5 = _qi(self._comp_insp, _IID_ICOMPOSITOR5)
        self._comp6 = _qi(self._comp_insp, _IID_ICOMPOSITOR6)
        self._comp_desktop = _qi(self._comp_insp, _IID_ICOMPOSITOR_DESKTOP_INTEROP)

        h_pv = _make_hstring("Windows.Foundation.PropertyValue")
        try:
            pv_fac = ctypes.c_void_p()
            hr = combase.RoGetActivationFactory(h_pv, ctypes.byref(_GUID.from_str(_IID_IPROPERTY_VALUE_STATICS)), ctypes.byref(pv_fac))
            if hr != 0:
                raise OSError(f"PropertyValueStatics failed: 0x{hr & 0xFFFFFFFF:08x}")
            self._pv_fac = pv_fac
        finally:
            _free_hstring(h_pv)

        h_sp = _make_hstring("Windows.UI.Composition.CompositionEffectSourceParameter")
        try:
            sp_fac = ctypes.c_void_p()
            hr = combase.RoGetActivationFactory(h_sp, ctypes.byref(_GUID.from_str(_IID_ICOMPOSITION_EFFECT_SOURCE_PARAM_FACTORY)), ctypes.byref(sp_fac))
            if hr != 0:
                raise OSError(f"SourceParamFactory failed: 0x{hr & 0xFFFFFFFF:08x}")
            self._h_backdrop = _make_hstring("Backdrop")
            src_param = ctypes.c_void_p()
            hr = _vcall(sp_fac, 6, ctypes.c_long, [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)], self._h_backdrop, ctypes.byref(src_param))
            _release(sp_fac)
            if hr != 0:
                raise OSError(f"CreateSourceParam failed: 0x{hr & 0xFFFFFFFF:08x}")
            self._src_param = src_param
        finally:
            _free_hstring(h_sp)

    def _drain_queue(self) -> bool:
        should_quit = False
        while True:
            try:
                cmd, args, ev, box = self._q.get_nowait()
            except queue.Empty:
                break
            res: Any = False
            try:
                if cmd == "attach":
                    res = self._cmd_attach(*args)
                elif cmd == "detach":
                    self._cmd_detach(*args)
                    res = True
                elif cmd == "geom":
                    self._cmd_geom(*args)
                    res = True
                elif cmd == "clip":
                    self._cmd_clip(*args)
                    res = True
                elif cmd == "blur":
                    self._cmd_blur(*args)
                    res = True
                elif cmd == "visible":
                    self._cmd_visible(*args)
                    res = True
                elif cmd == "quit":
                    should_quit = True
                    res = True
            except Exception:
                res = False
            if box is not None:
                box[0] = res
            if ev is not None:
                ev.set()
        return should_quit

    def _build_blur_brush(self, host_brush: ctypes.c_void_p, sigma: float) -> tuple[_GaussianBlurEffectCOM, ctypes.c_void_p, ctypes.c_void_p]:
        effect_com = _GaussianBlurEffectCOM(sigma, self._src_param, self._pv_fac)
        eff_fac = ctypes.c_void_p()
        hr = _vcall(self._comp, 11, ctypes.c_long, [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)], effect_com.ptr, ctypes.byref(eff_fac))
        if hr != 0:
            effect_com.release_props()
            raise OSError(f"CreateEffectFactory failed: 0x{hr & 0xFFFFFFFF:08x}")

        eff_brush = ctypes.c_void_p()
        hr = _vcall(eff_fac, 6, ctypes.c_long, [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(eff_brush))
        if hr != 0:
            _release(eff_fac)
            effect_com.release_props()
            raise OSError(f"CreateEffectBrush failed: 0x{hr & 0xFFFFFFFF:08x}")

        hr = _vcall(eff_brush, 7, ctypes.c_long, [ctypes.c_void_p, ctypes.c_void_p], self._h_backdrop, host_brush)
        if hr != 0:
            _release(eff_brush)
            _release(eff_fac)
            effect_com.release_props()
            raise OSError(f"SetSourceParameter failed: 0x{hr & 0xFFFFFFFF:08x}")

        return effect_com, eff_fac, eff_brush

    def _apply_geom_to_entry(
        self,
        entry: _TargetEntry,
        width: float,
        height: float,
        radius: float,
        offset_x: float = 0.0,
        offset_y: float = 0.0,
        geo_w: float | None = None,
        geo_h: float | None = None,
    ) -> None:
        w = max(4.0, float(width))
        h = max(4.0, float(height))
        gw = w if geo_w is None else max(4.0, float(geo_w))
        gh = h if geo_h is None else max(4.0, float(geo_h))
        r = max(0.0, min(float(radius), gw * 0.5, gh * 0.5))
        _vcall(entry.geo, 9, ctypes.c_long, [_Vector2], _Vector2(float(offset_x), float(offset_y)))
        _vcall(entry.geo, 11, ctypes.c_long, [_Vector2], _Vector2(gw, gh))
        _vcall(entry.geo, 7, ctypes.c_long, [_Vector2], _Vector2(r, r))
        _vcall(entry.vis, 36, ctypes.c_long, [_Vector2], _Vector2(w, h))

    def _cmd_detach(self, hwnd: int) -> None:
        entry = self._targets.pop(hwnd, None)
        if entry is not None:
            entry.release_all()

    def _cmd_attach(
        self,
        hwnd: int,
        width: float,
        height: float,
        radius: float,
        sigma: float,
        offset_x: float = 0.0,
        offset_y: float = 0.0,
        geo_w: float | None = None,
        geo_h: float | None = None,
        force_recreate: bool = False,
    ) -> bool:
        prev_visible = True
        existing = self._targets.get(hwnd)
        if existing is not None:
            if not force_recreate:
                self._apply_geom_to_entry(existing, width, height, radius, offset_x, offset_y, geo_w, geo_h)
                if abs(sigma - existing.sigma) >= 0.2:
                    self._cmd_blur(hwnd, sigma)
                return True
            prev_visible = existing.visible
            existing.release_all()
            self._targets.pop(hwnd, None)

        entry = _TargetEntry(hwnd)
        try:
            target = ctypes.c_void_p()
            hr = _vcall(
                self._comp_desktop, 3, ctypes.c_long,
                [wintypes.HWND, wintypes.BOOL, ctypes.POINTER(ctypes.c_void_p)],
                hwnd, False, ctypes.byref(target),
            )
            if hr != 0:
                raise OSError(f"CreateDesktopWindowTarget failed: 0x{hr & 0xFFFFFFFF:08x}")
            entry.target = target
            entry.ct = _qi(target, _IID_ICOMPOSITION_TARGET)

            host_brush = ctypes.c_void_p()
            hr = _vcall(self._comp3, 6, ctypes.c_long, [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(host_brush))
            if hr != 0:
                raise OSError(f"CreateHostBackdropBrush failed: 0x{hr & 0xFFFFFFFF:08x}")
            entry.host_brush = host_brush

            effect_com, eff_fac, eff_brush = self._build_blur_brush(host_brush, sigma)
            entry.effect_com = effect_com
            entry.eff_fac = eff_fac
            entry.eff_brush = eff_brush
            entry.sigma = sigma

            sv = ctypes.c_void_p()
            hr = _vcall(self._comp, 22, ctypes.c_long, [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(sv))
            if hr != 0:
                raise OSError(f"CreateSpriteVisual failed: 0x{hr & 0xFFFFFFFF:08x}")
            entry.sv = sv

            hr = _vcall(sv, 7, ctypes.c_long, [ctypes.c_void_p], eff_brush)
            if hr != 0:
                raise OSError(f"put_Brush failed: 0x{hr & 0xFFFFFFFF:08x}")

            entry.vis = _qi(sv, _IID_IVISUAL)

            geo = ctypes.c_void_p()
            hr = _vcall(self._comp5, 20, ctypes.c_long, [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(geo))
            if hr != 0:
                raise OSError(f"CreateRoundedRectangleGeometry failed: 0x{hr & 0xFFFFFFFF:08x}")
            entry.geo = geo

            self._apply_geom_to_entry(entry, width, height, radius, offset_x, offset_y, geo_w, geo_h)

            clip = ctypes.c_void_p()
            hr = _vcall(self._comp6, 7, ctypes.c_long, [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)], geo, ctypes.byref(clip))
            if hr != 0:
                raise OSError(f"CreateGeometricClipWithGeometry failed: 0x{hr & 0xFFFFFFFF:08x}")
            entry.clip = clip

            hr = _vcall(entry.vis, 15, ctypes.c_long, [ctypes.c_void_p], clip)
            if hr != 0:
                raise OSError(f"put_Clip failed: 0x{hr & 0xFFFFFFFF:08x}")

            root = entry.vis if prev_visible else ctypes.c_void_p(0)
            hr = _vcall(entry.ct, 7, ctypes.c_long, [ctypes.c_void_p], root)
            if hr != 0:
                raise OSError(f"put_Root failed: 0x{hr & 0xFFFFFFFF:08x}")
            entry.visible = prev_visible

            self._targets[hwnd] = entry
            return True
        except Exception:
            entry.release_all()
            return False

    def _cmd_geom(
        self,
        hwnd: int,
        width: float,
        height: float,
        radius: float,
        offset_x: float = 0.0,
        offset_y: float = 0.0,
        geo_w: float | None = None,
        geo_h: float | None = None,
    ) -> None:
        entry = self._targets.get(hwnd)
        if entry is None:
            return
        self._apply_geom_to_entry(entry, width, height, radius, offset_x, offset_y, geo_w, geo_h)

    def _cmd_clip(
        self,
        hwnd: int,
        offset_x: float,
        offset_y: float,
        geo_w: float,
        geo_h: float,
        radius: float,
    ) -> None:
        entry = self._targets.get(hwnd)
        if entry is None or entry.geo is None:
            return
        gw = max(4.0, float(geo_w))
        gh = max(4.0, float(geo_h))
        r = max(0.0, min(float(radius), gw * 0.5, gh * 0.5))
        _vcall(entry.geo, 9, ctypes.c_long, [_Vector2], _Vector2(float(offset_x), float(offset_y)))
        _vcall(entry.geo, 11, ctypes.c_long, [_Vector2], _Vector2(gw, gh))
        _vcall(entry.geo, 7, ctypes.c_long, [_Vector2], _Vector2(r, r))

    def _cmd_blur(self, hwnd: int, sigma: float) -> None:
        entry = self._targets.get(hwnd)
        if entry is None or entry.host_brush is None or entry.sv is None:
            return
        if abs(sigma - entry.sigma) < 0.2:
            return
        new_com, new_fac, new_brush = self._build_blur_brush(entry.host_brush, sigma)
        hr = _vcall(entry.sv, 7, ctypes.c_long, [ctypes.c_void_p], new_brush)
        if hr != 0:
            _release(new_brush)
            _release(new_fac)
            new_com.release_props()
            return
        old_brush, old_fac, old_com = entry.eff_brush, entry.eff_fac, entry.effect_com
        entry.eff_brush = new_brush
        entry.eff_fac = new_fac
        entry.effect_com = new_com
        entry.sigma = sigma
        _release(old_brush)
        _release(old_fac)
        if old_com is not None:
            old_com.release_props()

    def _cmd_visible(self, hwnd: int, visible: bool) -> None:
        entry = self._targets.get(hwnd)
        if entry is None or entry.ct is None or entry.vis is None:
            return
        want = bool(visible)
        if entry.visible == want:
            return
        root = entry.vis if want else ctypes.c_void_p(0)
        hr = _vcall(entry.ct, 7, ctypes.c_long, [ctypes.c_void_p], root)
        if hr == 0:
            entry.visible = want

    def _cleanup_com(self) -> None:
        for entry in list(self._targets.values()):
            entry.release_all()
        self._targets.clear()
        _release(self._src_param)
        self._src_param = None
        _free_hstring(self._h_backdrop)
        self._h_backdrop = None
        _release(self._pv_fac)
        self._pv_fac = None
        _release(self._comp_desktop)
        self._comp_desktop = None
        _release(self._comp6)
        self._comp6 = None
        _release(self._comp5)
        self._comp5 = None
        _release(self._comp3)
        self._comp3 = None
        _release(self._comp)
        self._comp = None
        _release(self._comp_insp)
        self._comp_insp = None
        _release(self._dq_ctrl)
        self._dq_ctrl = None
