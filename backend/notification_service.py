"""Read Windows notification metadata and manage LuminaFlux's unread indicators."""
from __future__ import annotations

import asyncio
from collections import OrderedDict
import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import logging
import ntpath
import os
import re
import sqlite3
import threading
from typing import Any, Callable
import winreg

from backend.config import normalize_notification_config
from backend.window_control import activate_notification_window, get_notification_exe_icon


_LOG = logging.getLogger(__name__)
_NOTIFICATION_SETTINGS = r"Software\Microsoft\Windows\CurrentVersion\Notifications\Settings"
_PUSH_CHANNEL = "Microsoft-Windows-PushNotification-Platform/Operational"
_TOAST_ARRIVAL_QUERY = "*[System[(EventID=3052 or EventID=3153)]]"
_WINDOWS_EPOCH = datetime(1601, 1, 1, tzinfo=timezone.utc)
_IDENTITY_TIME_WINDOW = timedelta(seconds=2)
_WPN_DB_PATH = os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Windows\Notifications\wpndatabase.db")
_SYSTEM_APP_PREFIXES = (
    "windows.systemtoast.",
    "microsoft.windows.",
    "microsoftwindows.client.",
)
_GENERIC_AUMID_SEGMENTS = frozenset({"app", "desktop", "client", "main", "exe"})
_MUSIC_APP_MARKERS = ("qqmusic", "qq音乐", "qq 音乐", "cloudmusic", "netease")
_PRESETS = {
    "QQ": ({"qq", "qqnt", "tencent.qq", "tencent.qqnt", "qq.exe", "qqnt.exe"}, ("qq.exe", "qqnt.exe")),
    "WeChat": ({"wechat", "微信", "weixin", "腾讯微信", "tencent.wechat", "wechatapp", "wechat.exe", "weixin.exe"},
               ("wechat.exe", "weixin.exe")),
    "DingTalk": ({"dingtalk", "钉钉", "alibaba.dingtalk", "dingtalk.exe"}, ("dingtalk.exe",)),
    "Feishu": ({"feishu", "飞书", "lark", "bytedance.feishu", "feishu.exe", "lark.exe"},
               ("feishu.exe", "lark.exe")),
    "Telegram": ({"telegram", "telegram desktop", "telegram.desktop", "telegram.exe", "纸飞机"}, ("telegram.exe",)),
}
_PRESET_NAMES = {"QQ": "QQ", "WeChat": "微信", "DingTalk": "钉钉", "Feishu": "飞书", "Telegram": "Telegram"}

_KERNEL = ctypes.WinDLL("kernel32", use_last_error=True)
_ADVAPI = ctypes.WinDLL("advapi32", use_last_error=True)
_EVT = ctypes.WinDLL("wevtapi", use_last_error=True)
_KERNEL.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
_KERNEL.CreateEventW.restype = wintypes.HANDLE
for _event_fn in (_KERNEL.CloseHandle, _KERNEL.SetEvent, _KERNEL.ResetEvent):
    _event_fn.argtypes = [wintypes.HANDLE]
    _event_fn.restype = wintypes.BOOL
_KERNEL.WaitForMultipleObjects.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE), wintypes.BOOL, wintypes.DWORD]
_KERNEL.WaitForMultipleObjects.restype = wintypes.DWORD
_ADVAPI.RegNotifyChangeKeyValue.argtypes = [wintypes.HKEY, wintypes.BOOL, wintypes.DWORD, wintypes.HANDLE, wintypes.BOOL]
_ADVAPI.RegNotifyChangeKeyValue.restype = wintypes.LONG
_KERNEL.ProcessIdToSessionId.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
_KERNEL.ProcessIdToSessionId.restype = wintypes.BOOL
_EVT.EvtSubscribe.argtypes = [wintypes.HANDLE, wintypes.HANDLE, wintypes.LPCWSTR, wintypes.LPCWSTR,
                             wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD]
_EVT.EvtSubscribe.restype = wintypes.HANDLE
_EVT.EvtCreateRenderContext.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.LPCWSTR), wintypes.DWORD]
_EVT.EvtCreateRenderContext.restype = wintypes.HANDLE
_EVT.EvtNext.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE),
                        wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
_EVT.EvtNext.restype = wintypes.BOOL
_EVT.EvtRender.argtypes = [wintypes.HANDLE, wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD,
                          ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD)]
_EVT.EvtRender.restype = wintypes.BOOL
_EVT.EvtClose.argtypes = [wintypes.HANDLE]
_EVT.EvtClose.restype = wintypes.BOOL


class _EventValue(ctypes.Union):
    _fields_ = [("text", wintypes.LPCWSTR), ("signed", ctypes.c_int32),
                ("unsigned", ctypes.c_uint32), ("file_time", ctypes.c_uint64)]


class _EventVariant(ctypes.Structure):
    _fields_ = [("value", _EventValue), ("count", wintypes.DWORD), ("type_code", wintypes.DWORD)]


@dataclass(frozen=True)
class _ToastIdentity:
    notification_id: int
    app_id: str
    delivered_at: datetime


class _PushNotificationLog:
    """Receive delivery events and project only their application identity fields."""

    def __init__(self, signal: int) -> None:
        self._signal = signal
        session = wintypes.DWORD()
        if not _KERNEL.ProcessIdToSessionId(os.getpid(), ctypes.byref(session)):
            raise ctypes.WinError(ctypes.get_last_error())
        self._session = session.value
        paths = (wintypes.LPCWSTR * 4)(
            "Event/EventData/Data[@Name='TrackingId']",
            "Event/EventData/Data[@Name='AppUserModelId']",
            "Event/EventData/Data[@Name='SessionId']",
            "Event/System/TimeCreated/@SystemTime",
        )
        self._context = _EVT.EvtCreateRenderContext(len(paths), paths, 0)  # EvtRenderContextValues
        if not self._context:
            raise ctypes.WinError(ctypes.get_last_error())
        self._subscription = _EVT.EvtSubscribe(None, signal, _PUSH_CHANNEL, _TOAST_ARRIVAL_QUERY,
                                               None, None, None, 1)  # EvtSubscribeToFutureEvents
        if not self._subscription:
            error = ctypes.get_last_error()
            _EVT.EvtClose(self._context)
            raise ctypes.WinError(error)

    def _identity(self, event: int) -> _ToastIdentity | None:
        buffer = ctypes.create_string_buffer(4096)
        used = wintypes.DWORD()
        count = wintypes.DWORD()
        # EvtRenderEventValues projects the four paths without rendering the event message or XML.
        if not _EVT.EvtRender(self._context, event, 0, len(buffer), buffer, ctypes.byref(used), ctypes.byref(count)):
            return None
        if count.value != 4:
            return None
        tracking, app, session, created = (_EventVariant * 4).from_buffer(buffer)
        if (tracking.type_code, app.type_code, session.type_code, created.type_code) != (7, 1, 8, 17):
            return None
        if session.value.unsigned != self._session or not app.value.text:
            return None
        return _ToastIdentity(tracking.value.unsigned, app.value.text,
                              _WINDOWS_EPOCH + timedelta(microseconds=created.value.file_time // 10))

    def drain(self) -> list[_ToastIdentity]:
        _KERNEL.ResetEvent(self._signal)
        identities = []
        handles = (wintypes.HANDLE * 16)()
        count = wintypes.DWORD()
        for _ in range(4):
            if not _EVT.EvtNext(self._subscription, len(handles), handles, 0, 0, ctypes.byref(count)):
                error = ctypes.get_last_error()
                if error in (259, 1460):  # ERROR_NO_MORE_ITEMS / ERROR_TIMEOUT
                    return identities
                raise ctypes.WinError(error)
            batch = handles[:count.value]
            if not batch:
                return identities
            try:
                for handle in batch:
                    identity = self._identity(handle)
                    if identity is not None:
                        identities.append(identity)
            finally:
                for handle in batch:
                    _EVT.EvtClose(handle)
        _KERNEL.SetEvent(self._signal)
        return identities

    def close(self) -> None:
        _EVT.EvtClose(self._subscription)
        _EVT.EvtClose(self._context)


class _NotificationObserver:
    """Wait for Windows change signals or application lifecycle changes on the listener thread."""

    def __init__(self) -> None:
        self._handle_lock = threading.Lock()
        self._control = _KERNEL.CreateEventW(None, False, False, None)
        if not self._control:
            raise ctypes.WinError(ctypes.get_last_error())
        self._changed = _KERNEL.CreateEventW(None, True, False, None)
        if not self._changed:
            error = ctypes.get_last_error()
            _KERNEL.CloseHandle(self._control)
            raise ctypes.WinError(error)
        self._listener: Any = None
        self._token: Any = None
        self._key: Any = None
        self._log: _PushNotificationLog | None = None

    def subscribe(self, listener: Any = None) -> str:
        if listener is not None:
            try:
                self._token = listener.add_notification_changed(self._on_winrt_change)
            except OSError as exc:
                _LOG.debug("WinRT notification event unavailable: %s", exc)
            else:
                self._listener = listener
                return "winrt"
        try:
            self._log = _PushNotificationLog(self._changed)
            return "eventlog"
        except OSError as error:
            _LOG.debug("Push notification log unavailable: %s", error)
            return self.subscribe_registry()

    def subscribe_registry(self) -> str:
        if self._log is not None:
            self._log.close()
            self._log = None
        _KERNEL.ResetEvent(self._changed)
        # The desktop broker updates this subtree when it accepts a Toast.
        self._key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, _NOTIFICATION_SETTINGS, access=winreg.KEY_NOTIFY)
        self.rearm()
        return "registry"

    def read_changes(self) -> list[_ToastIdentity]:
        return self._log.drain() if self._log is not None else []

    def _on_winrt_change(self, _sender: Any, _args: Any) -> None:
        with self._handle_lock:
            if self._changed:
                _KERNEL.SetEvent(self._changed)

    def rearm(self) -> None:
        if self._log is None:
            _KERNEL.ResetEvent(self._changed)
        if self._key is not None:
            filter_flags = 0x1 | 0x4  # REG_NOTIFY_CHANGE_NAME | REG_NOTIFY_CHANGE_LAST_SET
            error = _ADVAPI.RegNotifyChangeKeyValue(int(self._key), True, filter_flags, self._changed, True)
            if error:
                raise ctypes.WinError(error)

    def wait(self) -> bool:
        handles = (wintypes.HANDLE * 2)(self._control, self._changed)
        result = _KERNEL.WaitForMultipleObjects(len(handles), handles, False, 0xFFFFFFFF)  # INFINITE
        if result not in (0, 1):
            raise ctypes.WinError(ctypes.get_last_error())
        return result == 1

    def wake(self) -> None:
        with self._handle_lock:
            if self._control:
                _KERNEL.SetEvent(self._control)

    def unsubscribe(self) -> None:
        if self._log is not None:
            self._log.close()
            self._log = None
        if self._key is not None:
            self._key.Close()
            self._key = None
        if self._listener is not None:
            listener, token = self._listener, self._token
            self._listener = self._token = None
            try:
                listener.remove_notification_changed(token)
            except OSError as exc:
                _LOG.debug("WinRT notification event already disconnected: %s", exc)
        _KERNEL.ResetEvent(self._changed)

    def close(self) -> None:
        try:
            self.unsubscribe()
        finally:
            with self._handle_lock:
                _KERNEL.CloseHandle(self._changed)
                _KERNEL.CloseHandle(self._control)
                self._changed = self._control = None


@dataclass
class _UnreadApp:
    app_id: str
    app_name: str
    preset_key: str
    exe_names: tuple[str, ...]
    icon_data_url: str
    timestamp: datetime
    arrivals: list[int] = field(default_factory=list)

    def payload(self) -> dict[str, Any]:
        return {
            "appId": self.app_id,
            "appName": self.app_name,
            "presetKey": self.preset_key,
            "key": self.preset_key,
            "iconDataUrl": self.icon_data_url,
            "count": len(self.arrivals),
            "timestamp": self.timestamp.isoformat(),
            "revision": self.arrivals[-1],
        }


def _friendly_app_name(app_id: str) -> str:
    preset = _app_identity(app_id, "")[0]
    if preset in _PRESET_NAMES:
        return _PRESET_NAMES[preset]
    basename = ntpath.basename(app_id)
    if basename.casefold().endswith(".exe"):
        return basename[:-4] or basename
    package, sep, entry = app_id.partition("!")
    if sep:
        pkg_name = package.split("_", 1)[0]
        if entry and entry.casefold() not in _GENERIC_AUMID_SEGMENTS:
            return entry
        return pkg_name.rsplit(".", 1)[-1] or pkg_name
    parts = [p for p in app_id.split(".") if p]
    for part in reversed(parts):
        if part.casefold() not in _GENERIC_AUMID_SEGMENTS:
            return part
    return app_id


def _is_music_identity(value: str) -> bool:
    folded = value.casefold()
    return any(marker in folded for marker in _MUSIC_APP_MARKERS)


def _read_wpndb_toast_metadata(db_path: str | None = None, limit: int = 100) -> list[_ToastIdentity]:
    """Read ONLY toast metadata (ID, ArrivalTime, PrimaryId) from wpndatabase.db.

    Never selects n.Payload to strictly preserve LuminaFlux's zero-body invariant.
    """
    target = db_path or _WPN_DB_PATH
    if not target or not os.path.isfile(target):
        return []
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(f"file:{target}?mode=ro", uri=True, timeout=0.5)
        conn.execute("PRAGMA query_only = ON;")
        rows = conn.execute(
            """
            SELECT n.Id, n.ArrivalTime, h.PrimaryId
            FROM Notification n
            LEFT JOIN NotificationHandler h ON n.HandlerId = h.RecordId
            WHERE n.Type = 'toast'
            ORDER BY n.ArrivalTime DESC
            LIMIT ?
            """,
            (max(1, int(limit)),),
        ).fetchall()
    except (sqlite3.Error, OSError):
        return []
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass
    identities: list[_ToastIdentity] = []
    for row in rows:
        if not row or len(row) != 3:
            continue
        notif_id, arrival_time, primary_id = row
        if not isinstance(primary_id, str) or not primary_id.strip():
            continue
        if not isinstance(arrival_time, int) or arrival_time <= 0:
            continue
        try:
            delivered_at = _WINDOWS_EPOCH + timedelta(microseconds=arrival_time // 10)
            identities.append(_ToastIdentity(int(notif_id), primary_id.strip(), delivered_at))
        except (OSError, OverflowError, ValueError, TypeError):
            continue
    return identities


def _discover_registered_apps() -> list[tuple[str, str]]:
    """List non-system app IDs registered in Windows Notification Settings."""
    apps: list[tuple[str, str]] = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _NOTIFICATION_SETTINGS) as root:
            index = 0
            while True:
                try:
                    subkey = winreg.EnumKey(root, index)
                except OSError:
                    break
                index += 1
                if not subkey or "\x00" in subkey:
                    continue
                folded = subkey.casefold()
                if folded.startswith(_SYSTEM_APP_PREFIXES):
                    continue
                apps.append((subkey, _friendly_app_name(subkey)))
    except OSError:
        return []
    return apps


def _normalize_whitelist(entries: list[str] | set[str]) -> set[str]:
    result: set[str] = set()
    for item in entries:
        folded = item.casefold().strip()
        if not folded:
            continue
        result.add(folded)
        if folded.endswith(".exe") and len(folded) > 4:
            result.add(folded[:-4])
    return result


def _matches_whitelist(app_id: str, app_name: str, whitelist: set[str]) -> bool:
    if not whitelist:
        return False
    names = _app_identity(app_id, app_name)[2]
    return bool(names & whitelist)


def _try_winrt_listener() -> tuple[Any, str]:
    try:
        from winrt.windows.ui.notifications.management import (
            UserNotificationListener,
            UserNotificationListenerAccessStatus,
        )

        listener = UserNotificationListener.current
        access = listener.get_access_status()
        if access == UserNotificationListenerAccessStatus.ALLOWED:
            return listener, "allowed"
        if access == UserNotificationListenerAccessStatus.UNSPECIFIED:
            return listener, "unspecified"
        return listener, "denied"
    except (ImportError, OSError):
        return None, "unavailable"


def _app_identity(app_id: str, app_name: str) -> tuple[str, tuple[str, ...], set[str]]:
    basename = ntpath.basename(app_id).casefold()
    identifiers = {app_id.casefold(), app_name.casefold(), basename}
    exe_names = (basename,) if re.fullmatch(r"[\w .()+-]+\.exe", basename) else ()
    # For reverse-DNS or dotted AUMIDs (e.g. com.stablyai.orca, electron.app.Antigravity),
    # expose the trailing non-generic segment so entries like "Orca.exe" match cleanly.
    package, _, _ = app_id.casefold().partition("!")
    if "." in package and not package.endswith(".exe") and "_" not in package:
        parts = [p for p in package.split(".") if p]
        if parts:
            tail = parts[-1]
            if tail and tail not in _GENERIC_AUMID_SEGMENTS and re.fullmatch(r"[\w+-]+", tail):
                identifiers.add(tail)
                tail_exe = f"{tail}.exe"
                identifiers.add(tail_exe)
                if not exe_names:
                    exe_names = (tail_exe,)
    # Store desktop identities contain a package family and an entry point. Keep the match exact.
    if re.fullmatch(r"(?:tencent\.(?:qq|qqnt)|tencenttechnology(?:shenzhen)?\.qq)_[a-z0-9]+", package):
        identifiers.add("tencent.qq")
    is_music = _is_music_identity(app_id) or _is_music_identity(app_name)
    for key, (aliases, known_exes) in _PRESETS.items():
        if key == "QQ" and is_music:
            continue
        if identifiers & aliases:
            return key, exe_names or known_exes, identifiers | aliases
    return "CustomExe", exe_names, identifiers


def _registered_status(app_id: str) -> str | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{_NOTIFICATION_SETTINGS}\\{app_id}") as key:
            try:
                if winreg.QueryValueEx(key, "Enabled")[0] == 0:
                    return "disabled"
            except FileNotFoundError:
                pass
            try:
                if winreg.QueryValueEx(key, "ShowInActionCenter")[0] == 0:
                    return "hidden"
            except FileNotFoundError:
                pass
    except (OSError, ValueError):
        return None
    return "registered"


def _match_event_identity(identities: list[_ToastIdentity], created: datetime) -> str:
    candidates = {entry.app_id.casefold(): entry.app_id for entry in identities
                  if abs(entry.delivered_at - created) <= _IDENTITY_TIME_WINDOW}
    return next(iter(candidates.values())) if len(candidates) == 1 else ""


class NotificationService:
    def __init__(self, config: dict[str, Any], on_event: Callable[[str, Any], None]) -> None:
        self._config = normalize_notification_config(config)
        self._whitelist = _normalize_whitelist(self._config["whitelist"])
        self._on_event = on_event
        self._lock = threading.Lock()
        self._event_lock = threading.Lock()
        self._lifecycle_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._observer: _NotificationObserver | None = None
        self._request_pending = False
        self._status = "idle"
        self._source: str | None = None
        self._reason: str | None = None
        self._revision = 0
        self._listener_generation = 0
        self._enabled_since = datetime.now(timezone.utc)
        self._unread: dict[str, _UnreadApp] = {}
        self._icons: dict[str, str] = {}
        self._observed: OrderedDict[str, tuple[str, str, datetime]] = OrderedDict()

    def _state_locked(self) -> dict[str, Any]:
        items = [record.payload() for record in reversed(self._unread.values())]
        return {
            "items": items,
            "totalUnread": sum(item["count"] for item in items),
            "revision": self._revision,
            "status": {
                **self._config,
                "whitelist": list(self._config["whitelist"]),
                "listenerState": self._status if self._config["enabled"] else "disabled",
                "listenerSource": self._source if self._config["enabled"] else None,
                "listenerReason": self._reason if self._config["enabled"] else None,
            },
        }

    def get_state(self) -> dict[str, Any]:
        with self._lock:
            return self._state_locked()

    def get_capsule_state(self) -> dict[str, Any]:
        with self._lock:
            unread = []
            for record in reversed(self._unread.values()):
                item = record.payload()
                del item["revision"], item["key"]
                unread.append(item)
            return {
                "enabled": self._config["enabled"],
                "expandDurationSec": self._config["expandDurationSec"],
                "mergeWindowSec": self._config["mergeWindowSec"],
                "unread": unread,
            }

    def get_settings_status(self) -> dict[str, Any]:
        with self._lock:
            state = self._status if self._config["enabled"] else "disabled"
            source = self._source if self._config["enabled"] else None
            reason = self._reason if self._config["enabled"] else None
            whitelist = list(self._config["whitelist"])
            observed = list(reversed(self._observed.values()))
        registered = _discover_registered_apps()
        catalog: dict[str, dict[str, str]] = {}
        for key, name in _PRESET_NAMES.items():
            catalog[key.casefold()] = {"appId": key, "appName": name}
        for app_id, name in registered:
            catalog.setdefault(app_id.casefold(), {"appId": app_id, "appName": name})
        for app_id, name, _ in observed:
            catalog[app_id.casefold()] = {"appId": app_id, "appName": name}
        known_rows = [(app_id, name) for app_id, name, _ in observed] + registered
        entries = []
        for value in whitelist:
            identity_set = _normalize_whitelist([value])
            match = next(
                (row for row in known_rows if _matches_whitelist(row[0], row[1], identity_set)),
                None,
            )
            app = catalog.get(value.casefold())
            candidates = [match[0]] if match else []
            if value and "\x00" not in value:
                candidates.append(value)
            preset = _app_identity(value, "")[0]
            if preset in _PRESET_NAMES and preset.casefold() != value.casefold():
                candidates.append(preset)
            windows = next((status for app_id in candidates if (status := _registered_status(app_id))), None)
            entries.append({
                "value": value,
                "label": app["appName"] if app else (match[1] if match else value),
                "matchedAppId": match[0] if match else None,
                "windowsStatus": windows,
            })
        return {
            "listenerState": state,
            "listenerSource": source,
            "listenerReason": reason,
            "apps": list(catalog.values()),
            "entries": entries,
        }

    def _set_status(self, status: str, *, source: str | None = None, reason: str | None = None) -> None:
        with self._event_lock:
            with self._lock:
                if (self._status, self._source, self._reason) == (status, source, reason):
                    return
                self._status, self._source, self._reason = status, source, reason
                self._revision += 1
                state = self._state_locked()
            self._on_event("updateNotificationState", state)
            self._on_event("notificationSettingsChanged", None)

    def set_config(self, config: dict[str, Any]) -> None:
        config = normalize_notification_config(config)
        with self._event_lock:
            with self._lock:
                if self._config == config:
                    return
                enabled_changed = self._config["enabled"] != config["enabled"]
                if enabled_changed:
                    self._listener_generation += 1
                    self._enabled_since = datetime.now(timezone.utc)
                    self._status, self._source, self._reason = "idle", None, None
                self._config = config
                self._whitelist = _normalize_whitelist(config["whitelist"])
                removed = []
                for identity, record in list(self._unread.items()):
                    if not config["enabled"] or not _matches_whitelist(record.app_id, record.app_name, self._whitelist):
                        removed.append(self._unread.pop(identity).app_id)
                self._revision += 1
                state = self._state_locked()
            self._on_event("applyConfig", {"notifications": config})
            if removed and not config["enabled"]:
                self._on_event("clearNotification", None)
            else:
                for app_id in removed:
                    self._on_event("clearNotification", app_id)
            self._on_event("updateNotificationState", state)
        if enabled_changed:
            self._wake_observer()

    def _enabled_generation(self) -> int | None:
        with self._lock:
            return self._listener_generation if self._config["enabled"] else None

    def add(self, app_id: str, app_name: str, timestamp: datetime, *, generation: int | None = None) -> None:
        """Accept just application metadata from an incoming WinRT notification."""
        if not isinstance(app_id, str) or not isinstance(timestamp, datetime):
            return
        app_id = app_id.strip()
        app_name = (app_name.strip() if isinstance(app_name, str) else "") or app_id
        if not app_id:
            return
        identity = app_id.casefold()
        preset, exe_names, _ = _app_identity(app_id, app_name)
        timestamp = timestamp.astimezone(timezone.utc)
        with self._lock:
            if not self._config["enabled"] or not _matches_whitelist(app_id, app_name, self._whitelist):
                return
            icon_data_url = self._icons.get(identity)
        if icon_data_url is None and preset == "CustomExe":
            icon_data_url = get_notification_exe_icon(app_id, exe_names)
        with self._event_lock:
            with self._lock:
                if not self._config["enabled"] or not _matches_whitelist(app_id, app_name, self._whitelist):
                    return
                if generation is not None and generation != self._listener_generation:
                    return
                if icon_data_url:
                    self._icons[identity] = icon_data_url
                existing = self._unread.pop(identity, None)
                arrivals = existing.arrivals if existing else []
                interval = self._config["mergeWindowSec"]
                merged = bool(
                    existing and interval and 0 <= (timestamp - existing.timestamp).total_seconds() <= interval
                )
                self._revision += 1
                arrivals.append(self._revision)
                record = _UnreadApp(
                    existing.app_id if existing else app_id, app_name, preset, exe_names,
                    icon_data_url or "", max(existing.timestamp, timestamp) if existing else timestamp, arrivals,
                )
                self._unread[identity] = record
                state = self._state_locked()
                payload = {**record.payload(), "delta": 1, "merged": merged, "totalUnread": state["totalUnread"]}
            self._on_event("pushNotification", payload)
            self._on_event("updateNotificationState", state)

    def handle_action(self, app_id: Any, action: Any, revision: Any = None) -> dict[str, Any]:
        app_id = app_id.strip() if isinstance(app_id, str) else ""
        action = action if isinstance(action, str) else ""
        result = {"ok": False, "appId": app_id, "action": action, "activated": False, "error": ""}
        if not app_id or action not in ("open", "dismiss", "read"):
            return {**result, "error": "invalid_action", "state": self.get_state()}

        identity = app_id.casefold()
        with self._event_lock:
            with self._lock:
                record = self._unread.get(identity)
                if record is None:
                    return {**result, "ok": action != "open", "error": "not_found" if action == "open" else "",
                            "state": self._state_locked()}
                if isinstance(revision, int) and not isinstance(revision, bool) and 0 < revision < self._revision:
                    remaining = [arrival for arrival in record.arrivals if arrival > revision]
                else:
                    remaining = []
                if len(remaining) != len(record.arrivals):
                    record.arrivals = remaining
                    if not remaining:
                        del self._unread[identity]
                    self._revision += 1
                state = self._state_locked()
            if not remaining:
                self._on_event("clearNotification", record.app_id)
            self._on_event("updateNotificationState", state)

        if action == "open":
            try:
                result["error"] = activate_notification_window(record.app_id, record.exe_names)
            except OSError:
                _LOG.warning("Unable to activate the notification application", exc_info=True)
                result["error"] = "activation_failed"
            result["activated"] = not result["error"]
        result["ok"] = not result["error"]
        return {**result, "state": self.get_state()}

    def start(self) -> None:
        """Check Windows access and start WinRT or native EventLog/wpndb listening."""
        with self._lifecycle_lock:
            if self._stop.is_set() or self._thread is not None or self._request_pending:
                return
            if not self._config["enabled"]:
                return
            self._request_pending = True

        listener, access = _try_winrt_listener()
        if listener is not None and access == "unspecified":
            try:
                from winrt.windows.ui.notifications.management import UserNotificationListenerAccessStatus

                request = listener.request_access_async()

                def completed(operation: Any, _status: Any) -> None:
                    try:
                        allowed = operation.get_results() == UserNotificationListenerAccessStatus.ALLOWED
                    except OSError:
                        allowed = False
                    self._begin_listening("allowed" if allowed else "fallback")

                request.completed = completed
                return
            except (ImportError, OSError):
                pass
        if access == "allowed":
            self._begin_listening("allowed")
        else:
            self._begin_listening("fallback")

    def _begin_listening(self, mode: str) -> None:
        with self._lifecycle_lock:
            self._request_pending = False
            if self._stop.is_set():
                return
            if self._thread is not None:
                return
            use_winrt = mode == "allowed"
            self._thread = threading.Thread(
                target=self._run,
                args=(use_winrt,),
                name="NotificationListener",
                daemon=True,
            )
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake_observer()

    def retry(self) -> None:
        with self._lifecycle_lock:
            alive = self._thread is not None and self._thread.is_alive()
            if not alive:
                self._thread = None
                self._request_pending = False
        if alive:
            self._wake_observer()
        else:
            self.start()

    def _wake_observer(self) -> None:
        with self._lifecycle_lock:
            if self._observer is not None:
                self._observer.wake()

    def _run(self, use_winrt: bool = True) -> None:
        initialized = False
        combase = getattr(ctypes.windll, "combase", None)
        if use_winrt and combase is not None:
            try:
                initialized = combase.RoInitialize(1) >= 0  # RO_INIT_MULTITHREADED
            except OSError:
                initialized = False
            if not initialized:
                _LOG.debug("RoInitialize failed; continuing with native notification observer")
                use_winrt = False
        try:
            asyncio.run(self._listen(use_winrt=use_winrt))
        except (ImportError, OSError, TimeoutError):
            if not self._stop.is_set():
                self._set_status("unavailable", reason="subscription")
                _LOG.warning("Windows notification listener stopped", exc_info=True)
        finally:
            if initialized and combase is not None:
                combase.RoUninitialize()
            with self._lifecycle_lock:
                self._thread = None

    def _record_observed(self, app_id: str, app_name: str, timestamp: datetime, generation: int) -> bool | None:
        identity = app_id.casefold()
        with self._lock:
            if not self._config["enabled"] or generation != self._listener_generation:
                return None
            latest = self._observed.get(identity)
            observed_changed = latest is None or latest[:2] != (app_id, app_name)
            if latest is None or latest[2] <= timestamp:
                self._observed[identity] = (app_id, app_name, timestamp)
                self._observed.move_to_end(identity)
            if len(self._observed) > 128:
                self._observed.popitem(last=False)
        return observed_changed

    def _ingest_toast_identities(
        self,
        identities: list[_ToastIdentity],
        seen_ids: OrderedDict[int, None],
        generation: int,
        enabled_since: datetime,
        *,
        deliver: bool = True,
    ) -> bool:
        observed_changed = False
        for item in sorted(identities, key=lambda entry: entry.delivered_at):
            if item.notification_id in seen_ids:
                continue
            seen_ids[item.notification_id] = None
            seen_ids.move_to_end(item.notification_id)
            if len(seen_ids) > 4096:
                seen_ids.popitem(last=False)
            app_name = _friendly_app_name(item.app_id)
            updated = self._record_observed(item.app_id, app_name, item.delivered_at, generation)
            if updated:
                observed_changed = True
            if deliver and item.delivered_at >= enabled_since:
                self.add(item.app_id, app_name, item.delivered_at, generation=generation)
        return observed_changed

    async def _listen(self, use_winrt: bool = True) -> None:
        listener: Any = None
        notification_kinds_toast: Any = None
        access_allowed: Any = None
        if use_winrt:
            try:
                from winrt.windows.ui.notifications import NotificationKinds
                from winrt.windows.ui.notifications.management import (
                    UserNotificationListener,
                    UserNotificationListenerAccessStatus,
                )

                candidate = UserNotificationListener.current
                if candidate.get_access_status() == UserNotificationListenerAccessStatus.ALLOWED:
                    listener = candidate
                    notification_kinds_toast = NotificationKinds.TOAST
                    access_allowed = UserNotificationListenerAccessStatus.ALLOWED
            except (ImportError, OSError):
                listener = None

        observer = _NotificationObserver()
        with self._lifecycle_lock:
            self._observer = observer
        try:
            while not self._stop.is_set():
                generation = self._enabled_generation()
                if generation is None:
                    observer.wait()
                    continue
                if listener is not None:
                    try:
                        if listener.get_access_status() != access_allowed:
                            listener = None
                    except OSError:
                        listener = None
                source = observer.subscribe(listener)
                effective_source = "wpndb" if (listener is None and source == "registry") else source
                seen: OrderedDict[tuple[int, datetime], None] = OrderedDict()
                seen_ids: OrderedDict[int, None] = OrderedDict()
                hints: OrderedDict[int, list[_ToastIdentity]] = OrderedDict()
                with self._lock:
                    enabled_since = self._enabled_since

                # Seed initial metadata without delivering historical notifications.
                initial_seeded = False
                if listener is not None:
                    try:
                        initial_entries = await asyncio.wait_for(
                            listener.get_notifications_async(notification_kinds_toast), 5
                        )
                    except (OSError, TimeoutError):
                        _LOG.debug("Initial WinRT snapshot failed; seeding from wpndatabase.db")
                    else:
                        if not self._stop.is_set() and self._enabled_generation() == generation:
                            self._set_status("listening", source=effective_source)
                            self._receive_snapshot(
                                initial_entries, seen, seen_ids, generation, enabled_since, hints, deliver=False
                            )
                            initial_seeded = True
                if not initial_seeded:
                    seeded = _read_wpndb_toast_metadata()
                    if not self._stop.is_set() and self._enabled_generation() == generation:
                        self._set_status("listening", source=effective_source)
                        if self._ingest_toast_identities(
                            seeded, seen_ids, generation, enabled_since, deliver=False
                        ):
                            self._on_event("notificationSettingsChanged", None)

                try:
                    while not self._stop.is_set() and self._enabled_generation() == generation:
                        if listener is not None:
                            try:
                                if listener.get_access_status() != access_allowed:
                                    listener = None
                            except OSError:
                                listener = None
                        try:
                            changes = observer.read_changes()
                        except OSError as error:
                            _LOG.debug("Push notification log disconnected: %s", error)
                            source = observer.subscribe_registry()
                            effective_source = "wpndb" if listener is None else source
                        else:
                            if changes:
                                self._remember_event_identities(hints, changes)
                                if self._ingest_toast_identities(
                                    changes, seen_ids, generation, enabled_since, deliver=True
                                ):
                                    self._on_event("notificationSettingsChanged", None)
                        if listener is not None:
                            try:
                                entries = await asyncio.wait_for(
                                    listener.get_notifications_async(notification_kinds_toast), 5
                                )
                            except (OSError, TimeoutError):
                                if source == "eventlog":
                                    if not self._stop.is_set() and self._enabled_generation() == generation:
                                        self._set_status("listening", source="eventlog")
                                else:
                                    wpn_rows = _read_wpndb_toast_metadata()
                                    if not self._stop.is_set() and self._enabled_generation() == generation:
                                        self._set_status("listening", source="wpndb")
                                        if self._ingest_toast_identities(
                                            wpn_rows, seen_ids, generation, enabled_since, deliver=True
                                        ):
                                            self._on_event("notificationSettingsChanged", None)
                            else:
                                if not self._stop.is_set() and self._enabled_generation() == generation:
                                    self._set_status("listening", source=effective_source)
                                    self._receive_snapshot(
                                        entries, seen, seen_ids, generation, enabled_since, hints, deliver=True
                                    )
                        else:
                            if source == "registry":
                                wpn_rows = _read_wpndb_toast_metadata()
                                if not self._stop.is_set() and self._enabled_generation() == generation:
                                    self._set_status("listening", source="wpndb")
                                    if self._ingest_toast_identities(
                                        wpn_rows, seen_ids, generation, enabled_since, deliver=True
                                    ):
                                        self._on_event("notificationSettingsChanged", None)
                            elif not self._stop.is_set() and self._enabled_generation() == generation:
                                self._set_status("listening", source=effective_source)

                        # Wait without a timer. A control change may only reconfigure the subscription.
                        if not self._stop.is_set() and self._enabled_generation() == generation and observer.wait():
                            observer.rearm()
                finally:
                    observer.unsubscribe()
        finally:
            with self._lifecycle_lock:
                self._observer = None
            observer.close()

    @staticmethod
    def _remember_event_identities(hints: OrderedDict[int, list[_ToastIdentity]], changes: list[_ToastIdentity]) -> None:
        for change in changes:
            group = hints.get(change.notification_id, [])
            hints[change.notification_id] = [*group[-3:], change]
            hints.move_to_end(change.notification_id)
            if len(hints) > 1024:
                hints.popitem(last=False)

    def _receive_snapshot(
        self,
        entries: Any,
        seen: OrderedDict[tuple[int, datetime], None],
        seen_ids: OrderedDict[int, None],
        generation: int,
        enabled_since: datetime,
        hints: OrderedDict[int, list[_ToastIdentity]],
        *,
        deliver: bool = True,
    ) -> None:
        incoming = []
        for entry in entries:
            ident = self._notification_key(entry)
            if ident is None or ident in seen:
                continue
            incoming.append((ident, entry))
        observed_changed = False
        for ident, entry in sorted(incoming, key=lambda item: item[0][1]):
            if ident in seen:
                continue
            already_seen_id = ident[0] in seen_ids
            fallback = _match_event_identity(hints.get(ident[0], []), ident[1])
            updated = self._receive(
                entry,
                generation,
                deliver=deliver and not already_seen_id and ident[1] >= enabled_since,
                fallback_app_id=fallback,
            )
            if updated is not None:
                observed_changed |= updated
                seen[ident] = None
                if len(seen) > 4096:
                    seen.popitem(last=False)
                seen_ids[ident[0]] = None
                seen_ids.move_to_end(ident[0])
                if len(seen_ids) > 4096:
                    seen_ids.popitem(last=False)
        if observed_changed:
            self._on_event("notificationSettingsChanged", None)

    @staticmethod
    def _notification_key(entry: Any) -> tuple[int, datetime] | None:
        try:
            return entry.id, entry.creation_time.astimezone(timezone.utc)
        except (AttributeError, OSError, ValueError):
            return None

    def _receive(self, entry: Any, generation: int, *, deliver: bool = True, fallback_app_id: str = "") -> bool | None:
        if entry is None or self._stop.is_set() or self._enabled_generation() != generation:
            return None
        try:
            timestamp = entry.creation_time
        except (AttributeError, OSError):
            return None
        if not isinstance(timestamp, datetime):
            return None
        try:
            app_info = entry.app_info
            app_id = app_info.app_user_model_id
        except (AttributeError, OSError):
            app_info, app_id = None, None
        if not isinstance(app_id, str) or not app_id.strip():
            if not fallback_app_id:
                return None
            app_info, app_id = None, fallback_app_id
        try:
            app_name = app_info.display_info.display_name
        except (AttributeError, OSError):
            app_name = _friendly_app_name(app_id)
        app_name = app_name if isinstance(app_name, str) and app_name else _friendly_app_name(app_id)
        timestamp = timestamp.astimezone(timezone.utc)
        observed_changed = self._record_observed(app_id, app_name, timestamp, generation)
        if observed_changed is None:
            return None
        if deliver:
            self.add(app_id, app_name, timestamp, generation=generation)
        return observed_changed
