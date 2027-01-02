"""Run one source version through the real WinForms/WebView2/Composition host.

Media and lyrics are deterministic offline fixtures. User settings are read once
and all writes, browser profiles and results stay under performance_tests.
"""
from __future__ import annotations

import argparse
import base64
import ctypes
from ctypes import wintypes
import faulthandler
import json
import os
from pathlib import Path
import statistics
import socket
import shutil
import sys
import threading
import time
import traceback

TEST_ROOT = Path(__file__).resolve().parent
REPO_ROOT = TEST_ROOT.parent


class ProcessEntry(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('usage', wintypes.DWORD),
                ('pid', wintypes.DWORD), ('heap', ctypes.c_size_t),
                ('module', wintypes.DWORD), ('threads', wintypes.DWORD),
                ('parent', wintypes.DWORD), ('priority', wintypes.LONG),
                ('flags', wintypes.DWORD), ('exe', wintypes.WCHAR * 260)]


class MemoryCounters(ctypes.Structure):
    """PROCESS_MEMORY_COUNTERS_EX2 includes unshared resident pages separately."""
    _fields_ = [('cb', wintypes.DWORD), ('faults', wintypes.DWORD)] + [
        (name, ctypes.c_size_t) for name in ('peak_ws', 'working_set', 'peak_paged',
        'paged', 'peak_nonpaged', 'nonpaged', 'pagefile', 'peak_pagefile', 'private',
        'private_working_set', 'shared_commit')]


kernel = ctypes.WinDLL('kernel32', use_last_error=True)
kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel.OpenProcess.restype = wintypes.HANDLE
kernel.CloseHandle.argtypes = [wintypes.HANDLE]
kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
kernel.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(MemoryCounters), wintypes.DWORD]


def process_sample():
    snapshot = kernel.CreateToolhelp32Snapshot(2, 0)
    if snapshot == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    entry = ProcessEntry()
    entry.size = ctypes.sizeof(entry)
    parents = {}
    try:
        more = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            parents[entry.pid] = entry.parent
            more = kernel.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)
    selected = {os.getpid()}
    previous_count = -1
    while len(selected) != previous_count:
        previous_count = len(selected)
        selected.update(pid for pid, parent in parents.items() if parent in selected)
    rows = []
    for pid in sorted(selected):
        handle = kernel.OpenProcess(0x0400 | 0x0010, False, pid)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            counters = MemoryCounters()
            counters.cb = ctypes.sizeof(counters)
            if not kernel.K32GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                raise ctypes.WinError(ctypes.get_last_error())
            if counters.private_working_set > counters.working_set:
                raise RuntimeError('Invalid private working set counter')
            created, exited, system, user = (wintypes.FILETIME() for _ in range(4))
            if not kernel.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited), ctypes.byref(system), ctypes.byref(user)):
                raise ctypes.WinError(ctypes.get_last_error())
            cpu = sum((value.dwHighDateTime << 32) | value.dwLowDateTime for value in (system, user)) / 10_000_000
            rows.append({'pid': pid, 'working_set': counters.working_set,
                         'private_working_set': counters.private_working_set,
                         'private_commit': counters.private, 'cpu_seconds': cpu})
        finally:
            kernel.CloseHandle(handle)
    return {'time': time.perf_counter(), 'processes': rows}


INSTRUMENT = r"""
(() => {
  const metrics = { frames: 0, draws: 0, styles: 0, rects: 0, mutations: 0, intervals: [], errors: [] };
  const frame = LiquidGL.prototype._frame;
  let last = null;
  LiquidGL.prototype._frame = function(now) {
    metrics.frames++;
    if (last !== null && now - last < 1000) metrics.intervals.push(now - last);
    last = now;
    if (window.__freezeVisual) { this.simTime = 1; this.lastTime = now; }
    return frame.call(this, now);
  };
  const draw = WebGL2RenderingContext.prototype.drawArrays;
  WebGL2RenderingContext.prototype.drawArrays = function(...args) {
    metrics.draws++;
    return draw.apply(this, args);
  };
  const computed = window.getComputedStyle;
  window.getComputedStyle = function(...args) {
    if (args[0].id === 'cloudShell') metrics.styles++;
    return computed.apply(this, args);
  };
  const rect = Element.prototype.getBoundingClientRect;
  Element.prototype.getBoundingClientRect = function(...args) {
    if (this.id === 'cloudShell') metrics.rects++;
    return rect.apply(this, args);
  };
  new MutationObserver(records => { metrics.mutations += records.length; }).observe(document.body, {
    subtree: true, childList: true, characterData: true, attributes: true
  });
  window.addEventListener('error', event => metrics.errors.push(event.message));
  window.addEventListener('unhandledrejection', event => metrics.errors.push(String(event.reason)));
  window.__testMetrics = metrics;
  window.__resetTestMetrics = () => {
    for (const key of ['frames', 'draws', 'styles', 'rects', 'mutations']) metrics[key] = 0;
    metrics.intervals = []; metrics.errors = []; last = null;
  };
  return Boolean(window.FluidCloudAPI && window.__onMediaState);
})()
"""


class FixtureMedia:
    def __init__(self, on_state_change, **kwargs):
        self.callback = on_state_change
        self.playing = False
        self.position = 4.0
        self.updated = time.time()
        self.stopped = threading.Event()
        self.cover = 'data:image/webp;base64,' + base64.b64encode((REPO_ROOT / 'assets/luminaflux.webp').read_bytes()).decode()
        self.cover_sent = False

    def set_playing(self, playing):
        self.position = self.live_position()
        self.updated = time.time()
        self.playing = playing
        self.publish()

    def live_position(self):
        return self.position + (time.time() - self.updated if self.playing else 0)

    def get_snapshot(self, include_cover=True, known_cover_hash=None):
        result = {'connected': True, 'appId': 'fixture', 'appName': '离线测试音源',
                  'title': 'LuminaFlux 性能测试', 'artist': '离线测试', 'album': '',
                  'sessions': [], 'isPlaying': self.playing, 'position': self.live_position(),
                  'duration': 300, 'lastUpdatedMs': int(time.time() * 1000), 'playbackRate': 1,
                  'coverHash': 'fixture-cover', 'controls': {'play': True, 'pause': True,
                  'toggle': True, 'seek': True, 'next': True, 'prev': True}}
        if include_cover and known_cover_hash != 'fixture-cover':
            result['cover'] = self.cover
        else:
            result['coverUnchanged'] = True
        return result

    def publish(self):
        result = self.get_snapshot(known_cover_hash='fixture-cover' if self.cover_sent else None)
        if self.callback(result) is not False:
            self.cover_sent = True

    def start(self, **kwargs):
        def heartbeat():
            self.publish()
            while not self.stopped.wait(1):
                self.publish()
        self.thread = threading.Thread(target=heartbeat, daemon=True)
        self.thread.start()

    def stop(self):
        self.stopped.set()

    def play_pause(self):
        self.set_playing(not self.playing)
        return self.get_snapshot()

    def seek_to(self, seconds):
        self.position = float(seconds)
        self.updated = time.time()
        self.publish()
        return self.get_snapshot()


class FixtureLyrics:
    def get_cached(self, title, artist, album=''):
        return {'key': title + '|' + artist, 'source': 'fixture',
                'lines': [{'t': index, 'text': '测试行 ' + str(index)} for index in range(301)]}


class FixtureTray:
    def __init__(self, **kwargs):
        pass

    def start(self):
        pass

    def stop(self):
        pass

    def update_theme(self, theme):
        pass


def percentile(values, fraction):
    return sorted(values)[min(len(values) - 1, int((len(values) - 1) * fraction))] if values else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=TEST_ROOT / 'optimized' if (TEST_ROOT / 'optimized/main.py').exists() else REPO_ROOT)
    parser.add_argument('--label', required=True)
    parser.add_argument('--seconds', type=float, default=10)
    parser.add_argument('--inspect', action='store_true')
    args = parser.parse_args()
    if args.seconds < 3:
        parser.error('--seconds must be at least 3')
    runtime = TEST_ROOT / 'runtime' / args.label
    runtime.mkdir(parents=True, exist_ok=True)
    results = TEST_ROOT / 'results'
    results.mkdir(exist_ok=True)
    user_data = Path(os.environ['LOCALAPPDATA']) / 'LuminaFlux'
    fixture_path = TEST_ROOT / 'results/fixture-config.json'
    if not fixture_path.exists():
        fixture_config = json.loads((user_data / 'config.json').read_text(encoding='utf-8')) if (user_data / 'config.json').exists() else {}
        background = Path(fixture_config.get('bgImagePath', ''))
        if background.is_file():
            frozen_background = results / ('fixture-background' + background.suffix)
            shutil.copy2(background, frozen_background)
            fixture_config['bgImagePath'] = str(frozen_background.resolve())
        fixture_path.write_text(json.dumps(fixture_config, ensure_ascii=False, indent=2), encoding='utf-8')
    config = json.loads(fixture_path.read_text(encoding='utf-8'))
    os.environ['LOCALAPPDATA'] = str(runtime)
    sys.path.insert(0, str(args.source.resolve()))
    import main as application
    import webview
    config = {**application.load_config(), **config, 'pinned': True, 'hoverExpand': False, 'showLyricsPanel': True}
    application.load_config = lambda: dict(config)
    application.get_autostart = lambda: False
    application.save_config = lambda updates: config.update(updates) or dict(config)
    application.SMTCService = FixtureMedia
    application.LyricsService = FixtureLyrics
    application.TrayController = FixtureTray
    application._patch_pywebview_winforms()
    app = application.FluidCloudApp()
    ready = threading.Event()
    window = webview.create_window(
        'LuminaFlux 对照测试 ' + args.label,
        url=str(args.source.resolve() / 'frontend/index.html'),
        js_api=application._BridgeProxy(app), width=402, height=94,
        x=100, y=150, frameless=True, transparent=True, easy_drag=False,
        shadow=False, resizable=False, on_top=True, background_color='#000000',
    )
    window.events.before_show += lambda: app.attach_window(window)
    window.events.loaded += lambda: ready.set()
    window.events.closed += lambda: app.shutdown()
    app.window = window
    report = {'label': args.label, 'source': str(args.source.resolve()), 'seconds_per_scenario': args.seconds,
              'logical_processors': os.cpu_count(), 'fixture': 'offline media, one-second heartbeat, 301 synthetic lyric lines',
              'config': json.loads(json.dumps(config)), 'scenarios': [], 'checks': [], 'errors': []}

    def evaluate(script):
        return window.evaluate_js(script)

    def check(name, condition):
        report['checks'].append({'name': name, 'passed': bool(condition)})
        print('CHECK ' + name + ' ' + str(bool(condition)), flush=True)

    def capture(name, target=window):
        print('CAPTURE ' + name, flush=True)
        from System import Action
        tasks = []
        def on_ui():
            core = target.native.browser.webview.CoreWebView2
            tasks.append(core.CallDevToolsProtocolMethodAsync('Page.captureScreenshot', '{"format":"png"}'))
        target.native.Invoke(Action(on_ui))
        deadline = time.monotonic() + 10
        while not tasks[0].IsCompleted:
            if time.monotonic() > deadline:
                raise TimeoutError('Screenshot did not complete')
            time.sleep(.05)
        image = json.loads(str(tasks[0].Result))['data']
        (results / (args.label + '-' + name + '.png')).write_bytes(base64.b64decode(image))

    def native_state():
        from System import Action
        result = {}
        def on_ui():
            result['visible'] = bool(window.native.Visible)
            core = window.native.browser.webview.CoreWebView2
            result['memory_target'] = str(core.MemoryUsageTargetLevel)
        window.native.Invoke(Action(on_ui))
        return result

    def measure(name, mode, playing, hidden=False):
        app.smtc.set_playing(playing)
        app._handle_tray_command('mode_' + mode)
        if hidden:
            app._handle_tray_command('toggle_visible')
        time.sleep(2)
        evaluate('window.__resetTestMetrics()')
        samples = [process_sample()]
        deadline = time.perf_counter() + args.seconds
        while time.perf_counter() < deadline:
            time.sleep(min(1, max(0, deadline - time.perf_counter())))
            samples.append(process_sample())
        metrics = evaluate('JSON.parse(JSON.stringify(window.__testMetrics))')
        elapsed = samples[-1]['time'] - samples[0]['time']
        first_cpu = {row['pid']: row['cpu_seconds'] for row in samples[0]['processes']}
        last_cpu = {row['pid']: row['cpu_seconds'] for row in samples[-1]['processes']}
        cpu = sum(value - first_cpu[pid] for pid, value in last_cpu.items() if pid in first_cpu)
        memory = lambda key: [sum(row[key] for row in sample['processes']) / 1048576 for sample in samples]
        ws, private = memory('working_set'), memory('private_commit')
        private_ws = memory('private_working_set')
        intervals = metrics.pop('intervals')
        row = {'name': name, 'elapsed_seconds': elapsed, 'cpu_percent': cpu / elapsed / os.cpu_count() * 100,
               'working_set_mean_mib': statistics.mean(ws), 'private_commit_mean_mib': statistics.mean(private),
               'private_working_set_mean_mib': statistics.mean(private_ws),
               'private_working_set_range_mib': [min(private_ws), max(private_ws)],
               'private_commit_range_mib': [min(private), max(private)], 'process_count': len(last_cpu),
               'frames_per_second': metrics['frames'] / elapsed, 'frame_p95_ms': percentile(intervals, .95),
               'frame_p99_ms': percentile(intervals, .99), 'frame_over_25ms': sum(value > 25 for value in intervals),
               'metrics': metrics, 'samples': samples, 'native_state': native_state()}
        report['scenarios'].append(row)
        print(json.dumps({key: value for key, value in row.items() if key != 'samples'}, ensure_ascii=False), flush=True)
        if hidden:
            app._handle_tray_command('toggle_visible')
            time.sleep(.4)
            check('hidden/resume preserves mode', evaluate('window.FluidCloudAPI.getState().mode') == mode)
            if hasattr(app, '_set_window_visible'):
                check('hidden stops WebGL draws', metrics['draws'] == 0)
                check('hidden native window is hidden', not row['native_state']['visible'])
                check('hidden WebView2 requests low memory', row['native_state']['memory_target'] == 'Low')
                check('resume restores normal memory target', native_state()['memory_target'] == 'Normal')
        else:
            check(name + ' correct mode', evaluate('window.FluidCloudAPI.getState().mode') == mode)
            if mode == 'bubble':
                check(name + ' leaves WebGL paused', evaluate('window.FluidCloudAPI.getState().glPaused'))
            else:
                check(name + ' has animation frames', metrics['frames'] > args.seconds * 20)
        check(name + ' no JavaScript errors', not metrics['errors'])

    def run():
        faulthandler.dump_traceback_later(max(120, args.seconds * 8 + 30), repeat=True)
        try:
            if not ready.wait(30):
                raise RuntimeError('WebView2 did not load within 30 seconds')
            time.sleep(2)
            if not evaluate(INSTRUMENT):
                raise RuntimeError('Frontend bootstrap failed')
            report['frontend'] = evaluate("({url: location.href, setVisible: typeof LiquidGL.prototype.setVisible, visibilityHook: typeof window.__onWindowVisibility})")
            report['frontend']['original_url'] = window.original_url
            report['frontend']['server_root'] = str(window._server.root_path)
            import urllib.request
            for asset in ('liquid_gl.js', 'app.js', 'styles.css'):
                served = urllib.request.urlopen(window.real_url.replace('index.html', asset)).read().decode('utf-8')
                expected = (args.source.resolve() / 'frontend' / asset).read_text(encoding='utf-8')
                if served.splitlines() != expected.splitlines():
                    raise RuntimeError('Local test server returned a different source version: ' + asset)
            print(json.dumps(report['frontend'], ensure_ascii=False), flush=True)
            if args.inspect:
                return
            for scenario in [('paused-pill', 'pill', False), ('playing-pill', 'pill', True),
                             ('playing-card', 'expanded', True), ('playing-bubble', 'bubble', True)]:
                measure(*scenario)
            measure('hidden-playing', 'pill', True, hidden=True)
            measure('resumed-pill', 'pill', True)
            app.smtc.set_playing(False)
            app.smtc.seek_to(77)
            app._handle_tray_command('mode_expanded')
            time.sleep(.5)
            check('paused seek refreshes time immediately', evaluate("document.getElementById('timeCurrent').textContent") == '01:17')
            check('mode switch refreshes inline lyrics', evaluate("document.getElementById('cardInlineLyric').textContent") == '测试行 77')
            check('lyric panel has exactly one active line', evaluate("document.querySelectorAll('.lyric-line.active').length") == 1)
            app._handle_tray_command('mode_bubble')
            time.sleep(.2)
            app._handle_tray_command('mode_pill')
            time.sleep(.3)
            check('bubble to pill refreshes lyric', evaluate("document.getElementById('pillSub').textContent") == '测试行 77')
            evaluate("window.__freezeVisual = true; const s = document.createElement('style'); s.textContent = '* { animation: none !important; transition: none !important; }'; document.head.appendChild(s); true")
            for mode in ('pill', 'expanded', 'bubble'):
                app._handle_tray_command('mode_' + mode)
                time.sleep(.6)
                capture(mode)
            app._handle_tray_command('open_settings')
            settings = app.settings_window
            if settings is None or not settings.events.loaded.wait(15):
                raise RuntimeError('Settings WebView2 did not load')
            check('settings opens through tray command', settings.evaluate_js("Boolean(document.getElementById('windowShell'))"))
            settings.evaluate_js("const s = document.createElement('style'); s.textContent = '* { animation: none !important; transition: none !important; }'; document.head.appendChild(s); true")
            time.sleep(.6)
            capture('settings', settings)
        except Exception:
            report['errors'].append(traceback.format_exc())
            traceback.print_exc()
        finally:
            faulthandler.cancel_dump_traceback_later()
            app.shutdown()
            (results / (args.label + '.json')).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
            window.destroy()

    app.start_services()
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
    webview.start(run, gui='edgechromium', debug=False, private_mode=False,
                  storage_path=str(runtime / 'webview2'), http_port=port)
    failed = report['errors'] or [check for check in report['checks'] if not check['passed']]
    if failed:
        print(json.dumps(failed, ensure_ascii=False, indent=2))
        raise SystemExit(1)


if __name__ == '__main__':
    main()
