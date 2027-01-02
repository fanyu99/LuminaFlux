"""Unit tests for LuminaFlux's Windows notification listener and matching."""
from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, timedelta, timezone
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest import mock

from backend import notification_service as ns


def _to_filetime(dt: datetime) -> int:
    delta = dt.astimezone(timezone.utc) - ns._WINDOWS_EPOCH
    return int(delta.total_seconds() * 10_000_000)


class TestNotificationIdentityAndMatching(unittest.TestCase):
    def test_presets_match_expected_aliases(self) -> None:
        self.assertEqual(ns._app_identity("QQ", "QQ")[0], "QQ")
        self.assertEqual(ns._app_identity("WeChat.exe", "微信")[0], "WeChat")
        self.assertEqual(ns._app_identity("Alibaba.DingTalk", "钉钉")[0], "DingTalk")
        self.assertEqual(ns._app_identity("ByteDance.Feishu", "飞书")[0], "Feishu")
        self.assertEqual(ns._app_identity("Telegram.Desktop", "Telegram")[0], "Telegram")

    def test_qqmusic_does_not_match_qq_preset(self) -> None:
        preset, _, names = ns._app_identity("QQMusic.exe", "QQ音乐")
        self.assertEqual(preset, "CustomExe")
        self.assertFalse(ns._matches_whitelist("QQMusic.exe", "QQ音乐", ns._normalize_whitelist(["QQ"])))
        self.assertNotIn("qq", names)

    def test_reverse_dns_aumid_matches_exe_whitelist_entry(self) -> None:
        whitelist = ns._normalize_whitelist(["Orca.exe"])
        self.assertTrue(ns._matches_whitelist("com.stablyai.orca", "orca", whitelist))
        preset, exe_names, _ = ns._app_identity("com.stablyai.orca", "orca")
        self.assertEqual(preset, "CustomExe")
        self.assertEqual(exe_names, ("orca.exe",))

    def test_exact_store_aumid_matches(self) -> None:
        whitelist = ns._normalize_whitelist(["OpenAI.Codex_2p2nqsd0c76g0!App"])
        self.assertTrue(ns._matches_whitelist("OpenAI.Codex_2p2nqsd0c76g0!App", "ChatGPT", whitelist))
        self.assertFalse(ns._matches_whitelist("OpenAI.CodexBeta_2p2nqsd0c76g0!App", "ChatGPT", whitelist))


class TestWpndbMetadataReader(unittest.TestCase):
    def test_reads_toast_metadata_without_payload_column(self) -> None:
        now = datetime(2027, 1, 2, 7, 0, 0, tzinfo=timezone.utc)
        ft_toast = _to_filetime(now)
        ft_tile = _to_filetime(now + timedelta(seconds=10))
        with tempfile.TemporaryDirectory() as tmp:
            db_path = f"{tmp}/wpndatabase.db"
            conn = sqlite3.connect(db_path)
            try:
                # Intentionally omit Payload column to prove zero-body query.
                conn.execute(
                    "CREATE TABLE NotificationHandler (RecordId INTEGER PRIMARY KEY, PrimaryId TEXT)"
                )
                conn.execute(
                    "CREATE TABLE Notification (Id INTEGER, HandlerId INTEGER, Type TEXT, ArrivalTime INTEGER)"
                )
                conn.execute("INSERT INTO NotificationHandler VALUES (1, 'com.stablyai.orca')")
                conn.execute("INSERT INTO NotificationHandler VALUES (2, 'Some.Tile.App')")
                conn.execute("INSERT INTO Notification VALUES (101, 1, 'toast', ?)", (ft_toast,))
                conn.execute("INSERT INTO Notification VALUES (102, 2, 'tile', ?)", (ft_tile,))
                conn.execute("INSERT INTO Notification VALUES (103, 999, 'toast', ?)", (ft_toast,))
                conn.commit()
            finally:
                conn.close()

            rows = ns._read_wpndb_toast_metadata(db_path=db_path, limit=20)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].notification_id, 101)
            self.assertEqual(rows[0].app_id, "com.stablyai.orca")
            self.assertEqual(rows[0].delivered_at, now)

    def test_missing_db_returns_empty(self) -> None:
        self.assertEqual(ns._read_wpndb_toast_metadata(db_path="Z:/nonexistent/wpndatabase.db"), [])


class TestNotificationServiceFallback(unittest.TestCase):
    def test_eventlog_fallback_dedupes_3052_and_3153(self) -> None:
        events: list[tuple[str, object]] = []
        ready = threading.Event()
        delivered = threading.Event()

        class FakeObserver:
            def __init__(self) -> None:
                self._wait_evt = threading.Event()
                self._calls = 0

            def subscribe(self, listener=None) -> str:
                assert listener is None
                return "eventlog"

            def subscribe_registry(self) -> str:
                return "registry"

            def read_changes(self):
                self._calls += 1
                if self._calls == 1:
                    return []
                now = datetime.now(timezone.utc) + timedelta(seconds=1)
                return [
                    ns._ToastIdentity(4242, "com.stablyai.orca", now),
                    ns._ToastIdentity(4242, "com.stablyai.orca", now + timedelta(milliseconds=1)),
                ]

            def rearm(self) -> None:
                pass

            def wait(self) -> bool:
                ready.set()
                self._wait_evt.wait(timeout=1.0)
                self._wait_evt.clear()
                return True

            def wake(self) -> None:
                self._wait_evt.set()

            def unsubscribe(self) -> None:
                pass

            def close(self) -> None:
                pass

        def on_event(method: str, payload: object) -> None:
            events.append((method, payload))
            if method == "pushNotification":
                delivered.set()

        cfg = {"enabled": True, "whitelist": ["Orca.exe"], "expandDurationSec": 3, "mergeWindowSec": 5}
        svc = ns.NotificationService(cfg, on_event)
        with (
            mock.patch.object(ns, "_try_winrt_listener", return_value=(None, "unavailable")),
            mock.patch.object(ns, "_NotificationObserver", FakeObserver),
            mock.patch.object(ns, "_read_wpndb_toast_metadata", return_value=[]),
            mock.patch.object(ns, "get_notification_exe_icon", return_value=""),
        ):
            svc.start()
            self.assertTrue(ready.wait(timeout=2.0), "listener did not reach wait()")
            status = svc.get_settings_status()
            self.assertEqual(status["listenerState"], "listening")
            self.assertEqual(status["listenerSource"], "eventlog")

            # Wake observer to emit duplicate EventID 3052 + 3153 with same TrackingId.
            svc.retry()
            self.assertTrue(delivered.wait(timeout=2.0), "notification was not delivered")
            time.sleep(0.1)
            svc.stop()
            if svc._thread is not None:
                svc._thread.join(timeout=2.0)

        pushes = [p for m, p in events if m == "pushNotification"]
        self.assertEqual(len(pushes), 1)
        self.assertEqual(pushes[0]["count"], 1)
        self.assertEqual(pushes[0]["appId"], "com.stablyai.orca")

    def test_ingest_toast_identities_skips_seen_ids(self) -> None:
        cfg = {"enabled": True, "whitelist": ["QQ"]}
        svc = ns.NotificationService(cfg, lambda _m, _p: None)
        now = datetime.now(timezone.utc)
        seen_ids: OrderedDict[int, None] = OrderedDict()
        with mock.patch.object(ns, "get_notification_exe_icon", return_value=""):
            svc._ingest_toast_identities(
                [ns._ToastIdentity(999, "QQ", now), ns._ToastIdentity(999, "QQ", now + timedelta(milliseconds=1))],
                seen_ids,
                generation=0,
                enabled_since=now - timedelta(seconds=5),
                deliver=True,
            )
        state = svc.get_state()
        self.assertEqual(state["totalUnread"], 1)

    def test_retry_restarts_stopped_listener(self) -> None:
        svc = ns.NotificationService({"enabled": True, "whitelist": ["QQ"]}, lambda _m, _p: None)
        with mock.patch.object(svc, "start") as start_mock:
            svc.retry()
            start_mock.assert_called_once()


if __name__ == "__main__":
    unittest.main()
