"""Read Windows notification metadata and manage LuminaFlux's unread indicators."""
from __future__ import annotations

import asyncio
import ctypes
from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
import ntpath
import re
import threading
from typing import Any, Callable

from backend.config import normalize_notification_config
from backend.window_control import activate_notification_window, get_notification_exe_icon


_LOG = logging.getLogger(__name__)
_POLL_INTERVAL = 2.0
_PRESETS = {
    "QQ": ({"qq", "tencent.qq", "qq.exe"}, ("qq.exe",)),
    "WeChat": ({"wechat", "微信", "weixin", "腾讯微信", "tencent.wechat", "wechatapp", "wechat.exe", "weixin.exe"},
               ("wechat.exe", "weixin.exe")),
    "DingTalk": ({"dingtalk", "钉钉", "alibaba.dingtalk", "dingtalk.exe"}, ("dingtalk.exe",)),
    "Feishu": ({"feishu", "飞书", "lark", "bytedance.feishu", "feishu.exe", "lark.exe"},
               ("feishu.exe", "lark.exe")),
    "Telegram": ({"telegram", "telegram desktop", "telegram.desktop", "telegram.exe", "纸飞机"}, ("telegram.exe",)),
}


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


def _app_identity(app_id: str, app_name: str) -> tuple[str, tuple[str, ...], set[str]]:
    basename = ntpath.basename(app_id).casefold()
    identifiers = {app_id.casefold(), app_name.casefold(), basename}
    exe_names = (basename,) if re.fullmatch(r"[\w .()+-]+\.exe", basename) else ()
    for key, (aliases, known_exes) in _PRESETS.items():
        if identifiers & aliases:
            return key, exe_names or known_exes, identifiers | aliases
    return "CustomExe", exe_names, identifiers


class NotificationService:
    def __init__(self, config: dict[str, Any], on_event: Callable[[str, Any], None]) -> None:
        self._config = normalize_notification_config(config)
        self._whitelist = {item.casefold() for item in self._config["whitelist"]}
        self._on_event = on_event
        self._lock = threading.Lock()
        self._event_lock = threading.Lock()
        self._lifecycle_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._request_pending = False
        self._status = "idle"
        self._revision = 0
        self._listener_generation = 0
        self._unread: dict[str, _UnreadApp] = {}
        self._icons: dict[str, str] = {}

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

    def _set_status(self, status: str) -> None:
        with self._event_lock:
            with self._lock:
                if self._status == status:
                    return
                self._status = status
                self._revision += 1
                state = self._state_locked()
            self._on_event("updateNotificationState", state)

    def set_config(self, config: dict[str, Any]) -> None:
        config = normalize_notification_config(config)
        with self._event_lock:
            with self._lock:
                if self._config == config:
                    return
                if self._config["enabled"] != config["enabled"]:
                    self._listener_generation += 1
                self._config = config
                self._whitelist = {item.casefold() for item in config["whitelist"]}
                removed = []
                for identity, record in list(self._unread.items()):
                    names = _app_identity(record.app_id, record.app_name)[2]
                    if not config["enabled"] or not (names & self._whitelist):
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
        preset, exe_names, names = _app_identity(app_id, app_name)
        timestamp = timestamp.astimezone(timezone.utc)
        with self._lock:
            if not self._config["enabled"] or not (names & self._whitelist):
                return
            icon_data_url = self._icons.get(identity)
        if icon_data_url is None and preset == "CustomExe":
            icon_data_url = get_notification_exe_icon(app_id, exe_names)
        with self._event_lock:
            with self._lock:
                if not self._config["enabled"] or not (names & self._whitelist):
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
                result["activated"] = activate_notification_window(record.app_id, record.exe_names)
            except OSError:
                _LOG.warning("Unable to activate the notification application", exc_info=True)
            if not result["activated"]:
                result["error"] = "activation_failed"
        result["ok"] = not result["error"]
        return {**result, "state": self.get_state()}

    def start(self) -> None:
        """Check Windows access and request it on the app's native UI thread if needed."""
        with self._lifecycle_lock:
            if self._stop.is_set() or self._thread is not None or self._request_pending:
                return
            if not self._config["enabled"]:
                return
            self._request_pending = True

        try:
            from winrt.windows.ui.notifications.management import UserNotificationListener, UserNotificationListenerAccessStatus

            listener = UserNotificationListener.current
            access = listener.get_access_status()
            if access == UserNotificationListenerAccessStatus.UNSPECIFIED:
                request = listener.request_access_async()

                def completed(operation: Any, _status: Any) -> None:
                    try:
                        allowed = operation.get_results() == UserNotificationListenerAccessStatus.ALLOWED
                    except OSError:
                        allowed = False
                    self._begin_listening("allowed" if allowed else "denied")

                request.completed = completed
            else:
                self._begin_listening("allowed" if access == UserNotificationListenerAccessStatus.ALLOWED else "denied")
        except (ImportError, OSError):
            self._begin_listening("unavailable")

    def _begin_listening(self, access: str) -> None:
        with self._lifecycle_lock:
            self._request_pending = False
            if self._stop.is_set():
                return
            if access == "allowed":
                self._thread = threading.Thread(target=self._run, name="NotificationListener", daemon=True)
                self._thread.start()
                return
        # pywebview's synchronous JavaScript evaluator needs the native UI thread to stay free.
        threading.Thread(target=self._set_status, args=(access,), name="NotificationAccess", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        combase = ctypes.windll.combase
        initialized = combase.RoInitialize(1) >= 0  # RO_INIT_MULTITHREADED
        try:
            if not initialized:
                self._set_status("unavailable")
                return
            asyncio.run(self._listen())
        except (ImportError, OSError, TimeoutError):
            if not self._stop.is_set():
                self._set_status("unavailable")
                _LOG.warning("Windows notification listener stopped", exc_info=True)
        finally:
            if initialized:
                combase.RoUninitialize()
            with self._lifecycle_lock:
                self._thread = None

    async def _listen(self) -> None:
        from winrt.windows.ui.notifications import NotificationKinds, UserNotificationChangedKind
        from winrt.windows.ui.notifications.management import UserNotificationListener, UserNotificationListenerAccessStatus

        listener = UserNotificationListener.current
        loop = asyncio.get_running_loop()
        pending: asyncio.Queue[tuple[int, int]] = asyncio.Queue()
        token = None

        def changed(_sender: Any, args: Any) -> None:
            generation = self._enabled_generation()
            if generation is not None and args.change_kind == UserNotificationChangedKind.ADDED and not self._stop.is_set():
                try:
                    loop.call_soon_threadsafe(pending.put_nowait, (args.user_notification_id, generation))
                except RuntimeError:
                    pass  # The application has already closed the event loop.

        try:
            try:
                token = listener.add_notification_changed(changed)
            except OSError:
                _LOG.debug("Windows notification events are unavailable; polling the listener", exc_info=True)
            if token is not None:
                self._set_status("listening")

            seen: set[int] = set()
            seen_generation: int | None = None
            while not self._stop.is_set():
                if listener.get_access_status() != UserNotificationListenerAccessStatus.ALLOWED:
                    self._set_status("denied")
                    return
                if token is None:
                    generation = self._enabled_generation()
                    if generation is not None:
                        try:
                            entries = await asyncio.wait_for(listener.get_notifications_async(NotificationKinds.TOAST), 5)
                        except (OSError, TimeoutError):
                            self._set_status("unavailable")
                            await asyncio.sleep(_POLL_INTERVAL)
                            continue
                        ids = {entry.id for entry in entries}
                        self._set_status("polling")
                        if seen_generation == generation:
                            incoming = [entry for entry in entries if entry.id not in seen]
                            for entry in sorted(incoming, key=lambda item: item.creation_time):
                                self._receive(entry, generation)
                        seen = ids
                        seen_generation = generation
                    await asyncio.sleep(_POLL_INTERVAL)
                    continue

                try:
                    notification_id, generation = await asyncio.wait_for(pending.get(), _POLL_INTERVAL)
                except TimeoutError:
                    continue
                if self._enabled_generation() == generation:
                    try:
                        entry = listener.get_notification(notification_id)
                    except OSError:
                        continue
                    self._receive(entry, generation)
        finally:
            if token is not None:
                listener.remove_notification_changed(token)

    def _receive(self, entry: Any, generation: int) -> None:
        if entry is None or self._stop.is_set() or self._enabled_generation() != generation:
            return
        try:
            app_info = entry.app_info
            app_id = app_info.app_user_model_id
            timestamp = entry.creation_time
        except (AttributeError, OSError):
            return
        try:
            app_name = app_info.display_info.display_name
        except (AttributeError, OSError):
            app_name = app_id
        self.add(app_id, app_name, timestamp, generation=generation)
