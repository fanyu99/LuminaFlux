"""Persistent event-driven Windows SMTC service supporting multiple media apps."""
from __future__ import annotations

import asyncio
import base64
from collections import OrderedDict
import hashlib
import threading
import time
from typing import Any, Callable

try:
    from winrt.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as MediaManager,
        GlobalSystemMediaTransportControlsSessionPlaybackStatus as PlaybackStatus,
    )
    from winrt.windows.storage.streams import Buffer, InputStreamOptions
    HAS_WINRT = True
except Exception:
    MediaManager = None
    PlaybackStatus = None
    Buffer = None
    InputStreamOptions = None
    HAS_WINRT = False


_THUMB_CACHE_MAX_ENTRIES = 24
# Data URLs are ASCII. Bound their total payload without resizing the displayed cover.
_THUMB_CACHE_MAX_BYTES = 16 * 1024 * 1024


_FRIENDLY_APP_NAMES = [
    ("qqmusic", "QQ音乐"),
    ("cloudmusic", "网易云音乐"),
    ("kugou", "酷狗音乐"),
    ("kuwo", "酷我音乐"),
    ("spotify", "Spotify"),
    ("applemusic", "Apple Music"),
    ("msedge", "Microsoft Edge"),
    ("chrome", "Chrome"),
    ("firefox", "Firefox"),
    ("brave", "Brave"),
    ("potplayer", "PotPlayer"),
    ("vlc", "VLC"),
    ("foobar2000", "foobar2000"),
    ("aimp", "AIMP"),
    ("groove", "媒体播放器"),
    ("zune", "媒体播放器"),
    ("bilibili", "哔哩哔哩"),
]


def friendly_app_name(app_id: str) -> str:
    raw = (app_id or "").strip()
    low = raw.lower()
    for needle, label in _FRIENDLY_APP_NAMES:
        if needle in low:
            return label
    if not raw:
        return "未知媒体源"
    stem = raw.split("!")[0].split("\\")[-1].split("/")[-1]
    if stem.lower().endswith(".exe"):
        stem = stem[:-4]
    return stem or raw


def _empty_snapshot(locked_app_id: str | None = None, sessions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "connected": False,
        "appId": "",
        "appName": "未检测到媒体播放",
        "lockedAppId": locked_app_id,
        "sessions": sessions or [],
        "title": "",
        "artist": "",
        "album": "",
        "cover": "",
        "coverHash": "",
        "isPlaying": False,
        "position": 0.0,
        "duration": 0.0,
        "startTime": 0.0,
        "minSeekTime": 0.0,
        "maxSeekTime": 0.0,
        "lastUpdatedMs": int(time.time() * 1000),
        "playbackRate": 1.0,
        "controls": {
            "play": False,
            "pause": False,
            "toggle": False,
            "next": False,
            "prev": False,
            "seek": False,
        },
    }


def _detect_image_mime(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"GIF8"):
        return "image/gif"
    return "image/jpeg"


def _datetime_to_epoch_ms(dt: Any) -> int:
    try:
        if dt is None or dt.year < 2000:
            return int(time.time() * 1000)
        return int(dt.timestamp() * 1000)
    except Exception:
        return int(time.time() * 1000)


class SMTCService:
    """Keeps one MediaManager alive and pushes updates from native SMTC events."""

    def __init__(
        self,
        on_state_change: Callable[[dict[str, Any]], None] | None = None,
        initial_locked_app_id: str | None = None,
    ) -> None:
        self._on_state_change = on_state_change
        self._locked_app_id: str | None = initial_locked_app_id
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._stop_event: asyncio.Event | None = None

        self._mgr = None
        self._mgr_tokens: list[tuple[str, Any]] = []
        self._active_session = None
        self._active_app_id: str = ""
        self._session_tokens: list[tuple[str, Any]] = []

        self._thumb_cache: OrderedDict[str, str] = OrderedDict()
        self._thumb_cache_bytes = 0
        self._last_pushed_cover_hash: str | None = None
        self._last_track_key: tuple[str, str, str, str] | None = None
        self._last_cover_hash: str = ""
        self._cover_followup_task: asyncio.Task | None = None
        self._refresh_task: asyncio.Task | None = None
        self._refresh_requested = False
        self._refresh_delay = 0.0
        self._force_cover_refresh = False
        self._refresh_lock: asyncio.Lock | None = None
        self._last_cover_attempt_at = 0.0
        self._low_power = False
        self._last_snapshot: dict[str, Any] = _empty_snapshot(initial_locked_app_id)
        self._lock = threading.Lock()

    def set_low_power_mode(self, enabled: bool) -> None:
        was_low = self._low_power
        self._low_power = bool(enabled)
        if was_low and not self._low_power:
            self._schedule_refresh(0.05, include_cover=True)

    def get_snapshot(self, include_cover: bool = True, known_cover_hash: str | None = None) -> dict[str, Any]:
        with self._lock:
            snap = dict(self._last_snapshot)
        snap_hash = snap.get("coverHash") or ""
        if known_cover_hash is not None:
            if snap_hash == known_cover_hash:
                snap.pop("cover", None)
                snap["coverUnchanged"] = True
        elif not include_cover:
            snap.pop("cover", None)
            snap["coverUnchanged"] = True
        return snap

    def start(self, timeout: float = 4.0) -> None:
        if not HAS_WINRT or self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run_loop, name="SMTCService", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=timeout)

    def stop(self) -> None:
        loop = self._loop
        if loop and self._stop_event and not loop.is_closed():
            loop.call_soon_threadsafe(self._stop_event.set)
        if self._thread:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _run_loop(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        self._stop_event = asyncio.Event()
        try:
            loop.run_until_complete(self._async_main())
        finally:
            pending = asyncio.all_tasks(loop)
            for t in pending:
                t.cancel()
            if pending:
                loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            loop.close()

    async def _async_main(self) -> None:
        self._refresh_lock = asyncio.Lock()
        try:
            self._mgr = await MediaManager.request_async()
        except Exception as e:
            print(f"[SMTC] MediaManager.request_async failed: {e}")
            self._ready.set()
            return

        try:
            tok1 = self._mgr.add_sessions_changed(lambda *_: self._schedule_refresh(0.04))
            self._mgr_tokens.append(("sessions", tok1))
        except Exception:
            pass
        try:
            tok2 = self._mgr.add_current_session_changed(lambda *_: self._schedule_refresh(0.04))
            self._mgr_tokens.append(("current", tok2))
        except Exception:
            pass

        try:
            await self._refresh_now()
        except Exception as e:
            print(f"[SMTC] initial refresh failed: {e}")
        self._ready.set()

        while self._stop_event and not self._stop_event.is_set():
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=8.0 if self._low_power else 1.0)
            except asyncio.TimeoutError:
                try:
                    await self._refresh_now()
                except Exception as e:
                    print(f"[SMTC] periodic refresh error: {e}")

        self._detach_active_session()
        if self._mgr:
            for kind, tok in self._mgr_tokens:
                try:
                    if kind == "sessions":
                        self._mgr.remove_sessions_changed(tok)
                    elif kind == "current":
                        self._mgr.remove_current_session_changed(tok)
                except Exception:
                    pass
            self._mgr_tokens.clear()

    def _schedule_refresh(self, delay: float = 0.035, include_cover: bool = False) -> None:
        loop = self._loop
        if not loop or loop.is_closed():
            return

        def _enqueue() -> None:
            self._refresh_requested = True
            if self._refresh_task is None or self._refresh_task.done():
                self._refresh_delay = max(0.0, delay)
            else:
                self._refresh_delay = min(self._refresh_delay, max(0.0, delay))
            self._force_cover_refresh = self._force_cover_refresh or include_cover
            if self._refresh_task is None or self._refresh_task.done():
                self._refresh_task = asyncio.create_task(self._drain_refresh_requests())

        loop.call_soon_threadsafe(_enqueue)

    async def _drain_refresh_requests(self) -> None:
        try:
            while self._refresh_requested:
                delay = self._refresh_delay
                self._refresh_requested = False
                self._refresh_delay = 0.0
                force_cover = self._force_cover_refresh
                self._force_cover_refresh = False
                if delay > 0:
                    await asyncio.sleep(delay)
                # Coalesce events received during the debounce window into the
                # state snapshot taken immediately afterward.
                force_cover = force_cover or self._force_cover_refresh
                self._force_cover_refresh = False
                self._refresh_requested = False
                await self._refresh_now(force_cover=force_cover)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            print(f"[SMTC] scheduled refresh error: {e}")
        finally:
            self._refresh_task = None
            if self._refresh_requested and self._loop and not self._loop.is_closed():
                self._refresh_task = asyncio.create_task(self._drain_refresh_requests())

    def _detach_active_session(self) -> None:
        s = self._active_session
        if s is not None:
            for kind, tok in self._session_tokens:
                try:
                    if kind == "props":
                        s.remove_media_properties_changed(tok)
                    elif kind == "info":
                        s.remove_playback_info_changed(tok)
                    elif kind == "timeline":
                        s.remove_timeline_properties_changed(tok)
                except Exception:
                    pass
        self._session_tokens.clear()
        self._active_session = None
        self._active_app_id = ""

    def _attach_active_session(self, session: Any, app_id: str) -> None:
        if self._active_app_id == app_id and self._active_session is not None:
            return
        self._detach_active_session()
        self._active_session = session
        self._active_app_id = app_id
        if session is None:
            return
        for kind, adder in (
            ("props", session.add_media_properties_changed),
            ("info", session.add_playback_info_changed),
            ("timeline", session.add_timeline_properties_changed),
        ):
            try:
                tok = adder(
                    lambda *_, _include_cover=(kind == "props"): self._schedule_refresh(
                        0.03, include_cover=_include_cover
                    )
                )
                self._session_tokens.append((kind, tok))
            except Exception:
                pass

    def _is_session_playing(self, session: Any) -> bool:
        try:
            info = session.get_playback_info()
            return bool(info and info.playback_status == PlaybackStatus.PLAYING)
        except Exception:
            return False

    def _pick_active_session(self, sessions: list[Any], current: Any) -> Any:
        if not sessions:
            return None
        if self._locked_app_id:
            for s in sessions:
                if (s.source_app_user_model_id or "") == self._locked_app_id:
                    return s
        if current is not None and self._is_session_playing(current):
            return current
        for s in sessions:
            if self._is_session_playing(s):
                return s
        return current if current is not None else sessions[0]

    async def _read_thumbnail(self, props: Any) -> tuple[str, str]:
        if props is None or props.thumbnail is None or Buffer is None:
            return "", ""
        stream = None
        try:
            stream = await props.thumbnail.open_read_async()
            size = int(stream.size)
            if size <= 0 or size > 5 * 1024 * 1024:
                return "", ""
            chunks: list[bytes] = []
            read_total = 0
            while read_total < size:
                remaining = size - read_total
                buf = Buffer(remaining)
                await stream.read_async(buf, remaining, InputStreamOptions.READ_AHEAD)
                chunk = bytes(buf)
                if not chunk:
                    break
                chunks.append(chunk)
                read_total += len(chunk)
            if not chunks:
                return "", ""
            data = b"".join(chunks)
            cover_hash = hashlib.sha1(data).hexdigest()
            if cover_hash in self._thumb_cache:
                self._thumb_cache.move_to_end(cover_hash)
                return self._thumb_cache[cover_hash], cover_hash
            mime = _detect_image_mime(data)
            uri = f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"
            uri_size = len(uri)
            if uri_size <= _THUMB_CACHE_MAX_BYTES:
                while self._thumb_cache and (
                    len(self._thumb_cache) >= _THUMB_CACHE_MAX_ENTRIES
                    or self._thumb_cache_bytes + uri_size > _THUMB_CACHE_MAX_BYTES
                ):
                    _, evicted = self._thumb_cache.popitem(last=False)
                    self._thumb_cache_bytes -= len(evicted)
                self._thumb_cache[cover_hash] = uri
                self._thumb_cache_bytes += uri_size
            return uri, cover_hash
        except Exception:
            return "", ""
        finally:
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass

    async def _build_sessions_list(
        self,
        sessions: list[Any],
        active_session: Any = None,
        active_props: Any = None,
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for s in sessions:
            app_id = s.source_app_user_model_id or ""
            title = ""
            if s is active_session and active_props is not None:
                title = active_props.title or ""
            else:
                try:
                    p = await s.try_get_media_properties_async()
                    title = (p.title or "") if p else ""
                except Exception:
                    pass
            out.append({
                "appId": app_id,
                "appName": friendly_app_name(app_id),
                "isPlaying": self._is_session_playing(s),
                "title": title,
            })
        return out

    async def _refresh_now(self, force_cover: bool = False) -> dict[str, Any]:
        if self._refresh_lock is None:
            self._refresh_lock = asyncio.Lock()
        async with self._refresh_lock:
            return await self._refresh_snapshot_unlocked(force_cover)

    async def _refresh_snapshot_unlocked(self, force_cover: bool = False) -> dict[str, Any]:
        if not self._mgr:
            snap = _empty_snapshot(self._locked_app_id)
            self._last_track_key = None
            self._last_cover_hash = ""
            self._last_cover_attempt_at = 0.0
            self._publish(snap, cover_hash="")
            return snap

        try:
            sessions = list(self._mgr.get_sessions() or [])
        except Exception:
            sessions = []

        try:
            current = self._mgr.get_current_session()
        except Exception:
            current = None

        target = self._pick_active_session(sessions, current)

        if target is None:
            sessions_list = await self._build_sessions_list(sessions)
            self._detach_active_session()
            snap = _empty_snapshot(self._locked_app_id, sessions_list)
            self._last_track_key = None
            self._last_cover_hash = ""
            self._last_cover_attempt_at = 0.0
            self._publish(snap, cover_hash="")
            return snap

        app_id = target.source_app_user_model_id or ""
        self._attach_active_session(target, app_id)

        props = None
        try:
            props = await target.try_get_media_properties_async()
        except Exception:
            pass

        title = (props.title or "") if props else ""
        artist = (props.artist or "") if props else ""
        album = (props.album_title or "") if props else ""
        track_key = (app_id, title, artist, album)
        track_changed = track_key != self._last_track_key
        should_read_cover = (
            not self._low_power
            and (
                force_cover
                or track_changed
                or (
                    not self._last_cover_hash
                    and time.monotonic() - self._last_cover_attempt_at >= 5.0
                )
            )
        )
        if should_read_cover:
            self._last_cover_attempt_at = time.monotonic()
            cover, cover_hash = await self._read_thumbnail(props)
        else:
            cover = self._last_snapshot.get("cover", "")
            cover_hash = self._last_cover_hash
        sessions_list = await self._build_sessions_list(sessions, target, props)

        # If the track changed and thumbnail is empty or still equals the previous track's
        # cover (delayed SMTC thumbnail update), schedule follow-up checks without blanking
        # valid same-album covers.
        if track_changed:
            prev_cover_hash = self._last_cover_hash
            self._last_track_key = track_key
            if not self._low_power and (cover_hash == "" or cover_hash == prev_cover_hash):
                self._schedule_cover_followup((0.2, 0.55, 1.1, 2.0))
        self._last_cover_hash = cover_hash

        info = None
        try:
            info = target.get_playback_info()
        except Exception:
            pass
        is_playing = bool(info and info.playback_status == PlaybackStatus.PLAYING)
        rate = float(info.playback_rate) if (info and info.playback_rate and info.playback_rate > 0) else 1.0

        c = info.controls if info else None
        controls = {
            "play": bool(c.is_play_enabled) if c else False,
            "pause": bool(c.is_pause_enabled) if c else False,
            "toggle": bool(c.is_play_pause_toggle_enabled) if c else False,
            "next": bool(c.is_next_enabled) if c else False,
            "prev": bool(c.is_previous_enabled) if c else False,
            "seek": bool(c.is_playback_position_enabled) if c else False,
        }

        position = 0.0
        duration = 0.0
        start_time = 0.0
        min_seek = 0.0
        max_seek = 0.0
        last_updated_ms = int(time.time() * 1000)
        try:
            tl = target.get_timeline_properties()
            if tl:
                position = max(0.0, float(tl.position.total_seconds()))
                duration = max(0.0, float(tl.end_time.total_seconds()))
                try:
                    start_time = max(0.0, float(tl.start_time.total_seconds()))
                except Exception:
                    start_time = 0.0
                try:
                    min_seek = max(0.0, float(tl.min_seek_time.total_seconds()))
                except Exception:
                    min_seek = 0.0
                try:
                    raw_max_seek = float(tl.max_seek_time.total_seconds())
                except Exception:
                    raw_max_seek = 0.0
                max_seek = raw_max_seek if raw_max_seek > min_seek else duration
                if duration > 0:
                    position = min(duration, position)
                last_updated_ms = _datetime_to_epoch_ms(tl.last_updated_time)
        except Exception:
            pass

        snap = {
            "connected": True,
            "appId": app_id,
            "appName": friendly_app_name(app_id),
            "lockedAppId": self._locked_app_id,
            "sessions": sessions_list,
            "title": title,
            "artist": artist,
            "album": album,
            "cover": cover,
            "coverHash": cover_hash,
            "isPlaying": is_playing,
            "position": round(position, 3),
            "duration": round(duration, 3),
            "startTime": round(start_time, 3),
            "minSeekTime": round(min_seek, 3),
            "maxSeekTime": round(max_seek, 3),
            "lastUpdatedMs": last_updated_ms,
            "playbackRate": rate,
            "controls": controls,
        }
        self._publish(snap, cover_hash=cover_hash)
        return snap

    def _schedule_cover_followup(self, delays: tuple[float, ...] = (0.2, 0.55, 1.1, 2.0)) -> None:
        if self._cover_followup_task and not self._cover_followup_task.done():
            self._cover_followup_task.cancel()
        self._cover_followup_task = asyncio.create_task(self._follow_up_refresh(delays))

    def _publish(self, snap: dict[str, Any], cover_hash: str | None) -> None:
        with self._lock:
            self._last_snapshot = snap

        if self._on_state_change:
            push_snap = dict(snap)
            if cover_hash is not None and cover_hash == self._last_pushed_cover_hash:
                # Avoid re-sending 30KB base64 cover on every 1s timeline tick
                push_snap.pop("cover", None)
                push_snap["coverUnchanged"] = True
            try:
                delivered = self._on_state_change(push_snap)
                if delivered is not False:
                    self._last_pushed_cover_hash = cover_hash
            except Exception:
                pass

    def _run_coro(self, coro: Any, timeout: float = 3.0) -> Any:
        loop = self._loop
        if not loop or loop.is_closed():
            return None
        try:
            fut = asyncio.run_coroutine_threadsafe(coro, loop)
            return fut.result(timeout=timeout)
        except Exception:
            return None

    async def _follow_up_refresh(self, delays: tuple[float, ...] = (0.3, 0.7)) -> None:
        try:
            for d in delays:
                await asyncio.sleep(d)
                await self._refresh_now(force_cover=True)
        except asyncio.CancelledError:
            pass

    def play_pause(self) -> dict[str, Any]:
        from backend.window_control import send_media_play_pause_fallback

        async def _act() -> dict[str, Any]:
            if not self._mgr:
                return {"ok": False}
            s = self._pick_active_session(list(self._mgr.get_sessions() or []), self._mgr.get_current_session())
            if not s:
                return {"ok": False}
            app_id = s.source_app_user_model_id or ""
            was_playing = self._is_session_playing(s)
            expected = not was_playing

            # Step A: Prefer try_toggle_play_pause_async (same as Windows Media Flyout)
            try:
                await s.try_toggle_play_pause_async()
            except Exception:
                pass
            await asyncio.sleep(0.18)
            now_playing = self._is_session_playing(s)

            # Step B: If unchanged, try explicit play/pause
            if now_playing == was_playing:
                try:
                    if was_playing:
                        await s.try_pause_async()
                    else:
                        await s.try_play_async()
                except Exception:
                    pass
                await asyncio.sleep(0.18)
                now_playing = self._is_session_playing(s)

            # Step C: If still unchanged, send WM_APPCOMMAND / VK_MEDIA_PLAY_PAUSE fallback
            if now_playing == was_playing:
                send_media_play_pause_fallback(app_id)
                await asyncio.sleep(0.22)
                now_playing = self._is_session_playing(s)

            await self._refresh_now()
            asyncio.create_task(self._follow_up_refresh((0.32, 0.75)))
            return {
                "ok": now_playing != was_playing,
                "isPlaying": now_playing,
                "expectedPlaying": expected,
            }

        return self._run_coro(_act()) or {"ok": False}

    def next_track(self) -> dict[str, Any]:
        async def _act() -> dict[str, Any]:
            if not self._mgr:
                return {"ok": False}
            s = self._pick_active_session(list(self._mgr.get_sessions() or []), self._mgr.get_current_session())
            if not s:
                return {"ok": False}
            ok = False
            try:
                ok = bool(await s.try_skip_next_async())
            except Exception:
                ok = False
            self._schedule_cover_followup((0.18, 0.55, 1.1, 2.0))
            return {"ok": ok}

        return self._run_coro(_act()) or {"ok": False}

    def prev_track(self) -> dict[str, Any]:
        async def _act() -> dict[str, Any]:
            if not self._mgr:
                return {"ok": False}
            s = self._pick_active_session(list(self._mgr.get_sessions() or []), self._mgr.get_current_session())
            if not s:
                return {"ok": False}
            ok = False
            try:
                ok = bool(await s.try_skip_previous_async())
            except Exception:
                ok = False
            self._schedule_cover_followup((0.18, 0.55, 1.1, 2.0))
            return {"ok": ok}

        return self._run_coro(_act()) or {"ok": False}

    def seek_to(self, seconds: float) -> dict[str, Any]:
        async def _act() -> dict[str, Any]:
            if not self._mgr:
                return {"ok": False, "reason": "unsupported"}
            s = self._pick_active_session(list(self._mgr.get_sessions() or []), self._mgr.get_current_session())
            if not s:
                return {"ok": False, "reason": "unsupported"}
            info = s.get_playback_info()
            if not (info and info.controls and info.controls.is_playback_position_enabled):
                return {"ok": False, "reason": "unsupported"}
            min_sec = 0.0
            end_sec = 0.0
            max_sec = 0.0
            try:
                tl = s.get_timeline_properties()
                if tl:
                    try:
                        min_sec = max(0.0, float(tl.min_seek_time.total_seconds()))
                    except Exception:
                        min_sec = 0.0
                    try:
                        end_sec = max(0.0, float(tl.end_time.total_seconds()))
                    except Exception:
                        end_sec = 0.0
                    try:
                        raw_max = float(tl.max_seek_time.total_seconds())
                    except Exception:
                        raw_max = 0.0
                    max_sec = raw_max if raw_max > min_sec else end_sec
            except Exception:
                pass
            target_sec = float(seconds)
            if max_sec > min_sec:
                target_sec = max(min_sec, min(max_sec, target_sec))
            else:
                target_sec = max(0.0, target_sec)
            ticks = max(0, int(round(target_sec * 10_000_000)))
            try:
                ok = bool(await s.try_change_playback_position_async(ticks))
            except Exception:
                ok = False
            rounded_pos = round(target_sec, 3)
            if ok:
                with self._lock:
                    self._last_snapshot["position"] = rounded_pos
                    self._last_snapshot["lastUpdatedMs"] = int(time.time() * 1000)
                asyncio.create_task(self._follow_up_refresh((0.15, 0.45)))
            return {"ok": ok, "position": rounded_pos, "reason": "" if ok else "rejected"}

        return self._run_coro(_act()) or {"ok": False, "reason": "rejected"}

    def select_source(self, app_id: str | None) -> dict[str, Any]:
        self._locked_app_id = app_id if app_id else None
        self._last_pushed_cover_hash = None
        self._last_track_key = None

        async def _act() -> dict[str, Any]:
            return await self._refresh_now()

        return self._run_coro(_act()) or self.get_snapshot()
