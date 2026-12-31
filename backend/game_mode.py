"""Game mode foreground fullscreen & process monitor."""
from __future__ import annotations

import threading
from typing import Any, Callable

from backend.window_control import get_foreground_process_info

_IGNORED_PROCESSES = {
    "",
    "explorer.exe",
    "shellexperiencehost.exe",
    "searchhost.exe",
    "startmenuexperiencehost.exe",
    "lockapp.exe",
}
_FULLSCREEN_QUNS_STATES = (2, 3, 4)  # QUNS_BUSY, QUNS_RUNNING_D3D_FULL_SCREEN, QUNS_PRESENTATION_MODE


class GameModeMonitor:
    """Polls foreground window/process state and drives game mode transitions."""

    def __init__(
        self,
        get_config: Callable[[], dict[str, Any]],
        on_change: Callable[[dict[str, Any]], None],
        own_pid: int | None = None,
        poll_interval: float = 1.5,
        probe_fn: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        self._get_config = get_config
        self._on_change = on_change
        self._own_pid = own_pid
        self._poll_interval = max(0.3, float(poll_interval))
        self._probe_fn = probe_fn or get_foreground_process_info

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self.active: bool = False
        self.manual_override: bool | None = None
        self.reason: str = ""
        self.process_name: str = ""

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "active": self.active,
                "manual": self.manual_override is True,
                "reason": self.reason,
                "processName": self.process_name,
            }

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="GameModeMonitor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.evaluate_once()
            except Exception:
                pass
            if self._stop_event.wait(self._poll_interval):
                break

    def set_manual(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            self.manual_override = True if enabled else False
        return self.evaluate_once(force_emit=True)

    def toggle_manual(self) -> dict[str, Any]:
        with self._lock:
            currently_active = self.active
        return self.set_manual(not currently_active)

    def refresh_config(self) -> dict[str, Any]:
        return self.evaluate_once()

    def evaluate_once(self, force_emit: bool = False) -> dict[str, Any]:
        cfg = self._get_config() or {}
        gm = cfg.get("gameMode") if isinstance(cfg.get("gameMode"), dict) else {}
        auto_detect = bool(gm.get("autoDetectFullscreen", True))
        include_set = {str(p).strip().lower() for p in gm.get("includeProcesses", []) if str(p).strip()}
        exclude_set = {str(p).strip().lower() for p in gm.get("excludeProcesses", []) if str(p).strip()}

        probe = self._probe_fn() or {}
        pid = int(probe.get("pid") or 0)
        exe_name = str(probe.get("exeName") or "").strip()
        exe_low = exe_name.lower()
        quns = int(probe.get("quns") if probe.get("quns") is not None else 5)
        is_fullscreen = bool(probe.get("isFullscreen", False))

        ignored = (self._own_pid is not None and pid == self._own_pid) or (exe_low in _IGNORED_PROCESSES)

        detected = False
        det_reason = ""
        det_proc = ""
        if not ignored:
            if exe_low in include_set:
                detected = True
                det_reason = "include_process"
                det_proc = exe_name
            elif auto_detect and exe_low not in exclude_set and (quns in _FULLSCREEN_QUNS_STATES or is_fullscreen):
                detected = True
                det_reason = "fullscreen"
                det_proc = exe_name

        changed = False
        with self._lock:
            if self.manual_override is True:
                next_active = True
                next_reason = "manual"
                next_proc = det_proc or ""
            elif self.manual_override is False:
                if not detected:
                    self.manual_override = None
                next_active = False
                next_reason = ""
                next_proc = ""
            else:
                next_active = detected
                next_reason = det_reason
                next_proc = det_proc

            if (
                next_active != self.active
                or next_reason != self.reason
                or next_proc != self.process_name
            ):
                self.active = next_active
                self.reason = next_reason
                self.process_name = next_proc
                changed = True

            status = {
                "active": self.active,
                "manual": self.manual_override is True,
                "reason": self.reason,
                "processName": self.process_name,
            }

        if changed or force_emit:
            try:
                self._on_change(dict(status))
            except Exception:
                pass
        return status
