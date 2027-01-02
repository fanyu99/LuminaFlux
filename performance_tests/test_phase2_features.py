"""Unit tests for Phase 2 config extensions and GameModeMonitor state machine."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend import config as cfg_mod
from backend import window_control as wc_mod
from backend.game_mode import GameModeMonitor


class ConfigPhase2Tests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._patcher = patch.dict(os.environ, {"LOCALAPPDATA": self._tmp.name})
        self._patcher.start()
        cfg_mod._MIGRATED = True

    def tearDown(self) -> None:
        self._patcher.stop()
        self._tmp.cleanup()

    def test_defaults_and_invalid_normalization(self) -> None:
        cfg = cfg_mod.normalize_config({})
        self.assertFalse(cfg["reducedMotion"])
        self.assertTrue(cfg["shakeToSkip"])
        self.assertNotIn("orbDefaultEdge", cfg)
        self.assertTrue(cfg["gameMode"]["autoDetectFullscreen"])
        self.assertTrue(cfg["gameMode"]["clickThrough"])
        self.assertEqual(cfg["gameMode"]["includeProcesses"], [])
        self.assertIn("chrome.exe", cfg["gameMode"]["excludeProcesses"])

        bad = cfg_mod.normalize_config({
            "reducedMotion": 1,
            "shakeToSkip": 0,
            "orbDefaultEdge": "diagonal",
            "gameMode": {
                "autoDetectFullscreen": False,
                "includeProcesses": [" CS2.exe ", "cs2.exe", ""],
                "excludeProcesses": [],
            },
        })
        self.assertTrue(bad["reducedMotion"])
        self.assertFalse(bad["shakeToSkip"])
        self.assertNotIn("orbDefaultEdge", bad)
        self.assertFalse(bad["gameMode"]["autoDetectFullscreen"])
        self.assertEqual(bad["gameMode"]["includeProcesses"], ["CS2.exe"])
        self.assertEqual(bad["gameMode"]["excludeProcesses"], [])

    def test_save_config_merges_game_mode_partially(self) -> None:
        cfg_mod.save_config({
            "reducedMotion": True,
            "shakeToSkip": False,
            "gameMode": {"includeProcesses": ["eldenring.exe"]},
        })
        updated = cfg_mod.save_config({
            "gameMode": {"clickThrough": False},
        })
        self.assertTrue(updated["reducedMotion"])
        self.assertFalse(updated["shakeToSkip"])
        self.assertFalse(updated["gameMode"]["clickThrough"])
        self.assertTrue(updated["gameMode"]["autoDetectFullscreen"])
        self.assertEqual(updated["gameMode"]["includeProcesses"], ["eldenring.exe"])

        reset = cfg_mod.reset_config()
        self.assertFalse(reset["reducedMotion"])
        self.assertTrue(reset["shakeToSkip"])
        self.assertTrue(reset["gameMode"]["clickThrough"])
        self.assertEqual(reset["gameMode"]["includeProcesses"], [])


class GameModeMonitorTests(unittest.TestCase):
    def _make_monitor(self, cfg_holder, probe_holder, events):
        return GameModeMonitor(
            get_config=lambda: cfg_holder["cfg"],
            on_change=lambda st: events.append(st),
            own_pid=9999,
            probe_fn=lambda: probe_holder["probe"],
        )

    def test_fullscreen_trigger_and_exclude(self) -> None:
        cfg_holder = {"cfg": cfg_mod.normalize_config({})}
        probe_holder = {"probe": {"pid": 1234, "exeName": "witcher3.exe", "isFullscreen": True, "quns": 3}}
        events = []
        mon = self._make_monitor(cfg_holder, probe_holder, events)

        st = mon.evaluate_once()
        self.assertTrue(st["active"])
        self.assertEqual(st["reason"], "fullscreen")
        self.assertEqual(st["processName"], "witcher3.exe")
        self.assertEqual(len(events), 1)

        # Excluded browser fullscreen should not trigger
        probe_holder["probe"] = {"pid": 2222, "exeName": "chrome.exe", "isFullscreen": True, "quns": 3}
        st = mon.evaluate_once()
        self.assertFalse(st["active"])
        self.assertEqual(len(events), 2)

    def test_include_process_and_manual_override(self) -> None:
        cfg_holder = {
            "cfg": cfg_mod.normalize_config({
                "gameMode": {
                    "autoDetectFullscreen": False,
                    "includeProcesses": ["cs2.exe"],
                }
            })
        }
        probe_holder = {"probe": {"pid": 1234, "exeName": "CS2.exe", "isFullscreen": False, "quns": 5}}
        events = []
        mon = self._make_monitor(cfg_holder, probe_holder, events)

        st = mon.evaluate_once()
        self.assertTrue(st["active"])
        self.assertEqual(st["reason"], "include_process")

        # Manually disable while game is still running -> suppresses auto-retrigger
        st = mon.set_manual(False)
        self.assertFalse(st["active"])
        st = mon.evaluate_once()
        self.assertFalse(st["active"])

        # Leave game -> suppression resets
        probe_holder["probe"] = {"pid": 3333, "exeName": "notepad.exe", "isFullscreen": False, "quns": 5}
        mon.evaluate_once()
        probe_holder["probe"] = {"pid": 1234, "exeName": "CS2.exe", "isFullscreen": False, "quns": 5}
        st = mon.evaluate_once()
        self.assertTrue(st["active"])


class ClickThroughTests(unittest.TestCase):
    def setUp(self) -> None:
        wc_mod._click_through_hwnds.clear()
        wc_mod._had_layered_before_click_through.clear()

    def test_enable_and_disable_click_through_restores_layered(self) -> None:
        hwnd = 424242
        style_box = {"val": wc_mod.WS_EX_TOOLWINDOW}
        calls = []

        def fake_get(_h, _idx):
            return style_box["val"]

        def fake_set(_h, _idx, val):
            style_box["val"] = val
            calls.append(("set_long", val))
            return val

        def fake_lwa(_h, _key, alpha, flags):
            calls.append(("lwa", alpha, flags))
            return True

        def fake_swp(*_args):
            calls.append(("swp",))
            return True

        with (
            patch.object(wc_mod.user32, "IsWindow", return_value=True),
            patch.object(wc_mod.user32, "GetWindowLongW", side_effect=fake_get),
            patch.object(wc_mod.user32, "SetWindowLongW", side_effect=fake_set),
            patch.object(wc_mod.user32, "SetLayeredWindowAttributes", side_effect=fake_lwa),
            patch.object(wc_mod.user32, "SetWindowPos", side_effect=fake_swp),
            patch.object(wc_mod, "reapply_transparent_dwm") as mock_reapply,
        ):
            self.assertTrue(wc_mod.set_window_click_through(hwnd, True))
            self.assertTrue(style_box["val"] & wc_mod.WS_EX_LAYERED)
            self.assertTrue(style_box["val"] & wc_mod.WS_EX_TRANSPARENT)
            self.assertTrue(style_box["val"] & wc_mod.WS_EX_NOACTIVATE)
            self.assertIn(("lwa", 255, wc_mod.LWA_ALPHA), calls)

            self.assertTrue(wc_mod.set_window_click_through(hwnd, False))
            self.assertEqual(style_box["val"], wc_mod.WS_EX_TOOLWINDOW)
            mock_reapply.assert_called_once_with(hwnd)

    def test_get_window_long_failure_aborts_without_modifying_style(self) -> None:
        hwnd = 424243
        with (
            patch.object(wc_mod.user32, "IsWindow", return_value=True),
            patch.object(wc_mod.kernel32, "SetLastError"),
            patch.object(wc_mod.kernel32, "GetLastError", return_value=1400),
            patch.object(wc_mod.user32, "GetWindowLongW", return_value=0),
            patch.object(wc_mod.user32, "SetWindowLongW") as mock_set,
        ):
            self.assertFalse(wc_mod.set_window_click_through(hwnd, True))
            mock_set.assert_not_called()
            self.assertNotIn(hwnd, wc_mod._click_through_hwnds)


if __name__ == "__main__":
    unittest.main(verbosity=2)
