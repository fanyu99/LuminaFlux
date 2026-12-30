"""Exercise native visibility entry points without opening a window."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

test_root = Path(__file__).resolve().parent
source_root = test_root / 'optimized' if (test_root / 'optimized/main.py').exists() else test_root.parent
sys.path.insert(0, str(source_root))
from main import FluidCloudApp


class VisibilityTests(unittest.TestCase):
    def setUp(self):
        self.app = FluidCloudApp.__new__(FluidCloudApp)
        self.app.window = Mock()
        self.app.window.evaluate_js.return_value = True
        self.app.visible = True
        self.app.smtc = Mock()
        self.app.smtc.get_snapshot.return_value = {'cover': 'test-cover', 'position': 42}
        self.app._last_lyrics = {'key': 'test', 'lines': []}
        self.app.theme = {'isDark': True}

    def test_hidden_media_push_is_deferred(self):
        self.app.visible = False
        self.assertFalse(self.app._push_js('__onMediaState', {'position': 42}))
        self.app.window.evaluate_js.assert_not_called()

    def test_hide_bridge_entry_notifies_frontend(self):
        self.app.hide_window()
        self.assertFalse(self.app.visible)
        self.app.window.hide.assert_called_once()
        self.assertIn('__onWindowVisibility', self.app.window.evaluate_js.call_args.args[0])

    def test_show_restores_full_snapshot_before_showing(self):
        self.app.visible = False
        calls = []
        self.app.window.evaluate_js.side_effect = lambda script: calls.append(('script', script)) or True
        self.app.window.show.side_effect = lambda: calls.append(('show', None))
        self.app._handle_tray_command('toggle_visible')
        self.assertTrue(self.app.visible)
        self.assertEqual(calls[0][0], 'script')
        self.assertIn('test-cover', calls[0][1])
        self.assertIn('42', calls[0][1])
        self.assertEqual(calls[-1][0], 'show')

    def test_failed_hide_restores_frontend_visibility(self):
        self.app.window.hide.side_effect = RuntimeError('Test failure')
        self.app.hide_window()
        self.assertTrue(self.app.visible)
        self.assertIn('"visible": true', self.app.window.evaluate_js.call_args.args[0])

    def test_tray_mode_command_restores_hidden_window(self):
        self.app.visible = False
        self.app._handle_tray_command('mode_expanded')
        self.assertTrue(self.app.visible)
        self.app.window.show.assert_called_once()
        self.assertIn('__onTrayCommand', self.app.window.evaluate_js.call_args.args[0])


if __name__ == '__main__':
    unittest.main(verbosity=2)
