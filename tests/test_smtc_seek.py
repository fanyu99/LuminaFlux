from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest

from backend.smtc_service import SMTCService


class _FakeControls:
    def __init__(self, seek: bool) -> None:
        self.is_play_enabled = True
        self.is_pause_enabled = True
        self.is_play_pause_toggle_enabled = True
        self.is_next_enabled = True
        self.is_previous_enabled = True
        self.is_playback_position_enabled = seek


class _FakeSession:
    def __init__(
        self,
        *,
        seek_enabled: bool = True,
        min_seek_sec: float = 0.0,
        max_seek_sec: float = 200.0,
        end_sec: float = 200.0,
        seek_result: bool = True,
    ) -> None:
        self.source_app_user_model_id = "QQMusic.exe"
        self._controls = _FakeControls(seek=seek_enabled)
        self._min_seek_sec = min_seek_sec
        self._max_seek_sec = max_seek_sec
        self._end_sec = end_sec
        self._seek_result = seek_result
        self.seek_calls: list[int] = []

    def get_playback_info(self) -> SimpleNamespace:
        return SimpleNamespace(
            playback_status=None,
            playback_rate=1.0,
            controls=self._controls,
        )

    def get_timeline_properties(self) -> SimpleNamespace:
        return SimpleNamespace(
            position=timedelta(seconds=30),
            start_time=timedelta(seconds=0),
            end_time=timedelta(seconds=self._end_sec),
            min_seek_time=timedelta(seconds=self._min_seek_sec),
            max_seek_time=timedelta(seconds=self._max_seek_sec),
            last_updated_time=datetime.now(timezone.utc),
        )

    async def try_change_playback_position_async(self, ticks: int) -> bool:
        self.seek_calls.append(ticks)
        return self._seek_result


class _FakeManager:
    def __init__(self, session: _FakeSession) -> None:
        self._session = session

    def get_sessions(self) -> list[_FakeSession]:
        return [self._session]

    def get_current_session(self) -> _FakeSession:
        return self._session


class SMTCSeekTests(unittest.TestCase):
    def _make_service(self, session: _FakeSession) -> SMTCService:
        svc = SMTCService()
        svc._mgr = _FakeManager(session)
        svc._run_coro = lambda coro, timeout=3.0: asyncio.run(coro)
        svc._follow_up_refresh = self._noop_followup
        return svc

    @staticmethod
    async def _noop_followup(_delays: tuple[float, ...] = (0.15, 0.45)) -> None:
        return None

    def test_seek_unsupported_does_not_call_session(self) -> None:
        session = _FakeSession(seek_enabled=False)
        svc = self._make_service(session)

        res = svc.seek_to(45.0)

        self.assertEqual(res, {"ok": False, "reason": "unsupported"})
        self.assertEqual(session.seek_calls, [])

    def test_seek_clamps_to_min_and_max_seek_time_and_converts_ticks(self) -> None:
        session = _FakeSession(seek_enabled=True, min_seek_sec=10.0, max_seek_sec=120.0, end_sec=200.0)
        svc = self._make_service(session)

        res_low = svc.seek_to(-5.0)
        self.assertTrue(res_low["ok"])
        self.assertEqual(res_low["position"], 10.0)
        self.assertEqual(session.seek_calls[-1], 100_000_000)

        res_high = svc.seek_to(180.0)
        self.assertTrue(res_high["ok"])
        self.assertEqual(res_high["position"], 120.0)
        self.assertEqual(session.seek_calls[-1], 1_200_000_000)

    def test_seek_success_updates_snapshot_optimistically(self) -> None:
        session = _FakeSession(seek_enabled=True, min_seek_sec=0.0, max_seek_sec=240.0, end_sec=240.0)
        svc = self._make_service(session)

        res = svc.seek_to(75.25)

        self.assertEqual(res, {"ok": True, "position": 75.25, "reason": ""})
        snap = svc.get_snapshot(include_cover=False)
        self.assertEqual(snap["position"], 75.25)
        self.assertEqual(session.seek_calls, [752_500_000])

    def test_seek_rejected_returns_reason_and_keeps_snapshot(self) -> None:
        session = _FakeSession(seek_enabled=True, seek_result=False)
        svc = self._make_service(session)
        svc._last_snapshot["position"] = 22.0

        res = svc.seek_to(90.0)

        self.assertEqual(res, {"ok": False, "position": 90.0, "reason": "rejected"})
        snap = svc.get_snapshot(include_cover=False)
        self.assertEqual(snap["position"], 22.0)


if __name__ == "__main__":
    unittest.main()
