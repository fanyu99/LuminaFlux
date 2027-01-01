"""Fetch synced lyrics from QQ Music, LRCLIB, and NetEase with a local cache."""
from __future__ import annotations

import base64
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import html
import json
import os
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

from backend.config import get_app_data_dir

_LYRIC_EXECUTOR = ThreadPoolExecutor(max_workers=6, thread_name_prefix="LyricSrc")
_APP_USER_AGENT = "LuminaFlux/1.0 (+https://github.com/fanyu99/LuminaFlux)"
_PROVIDER_MIN_INTERVAL = {
    "qqmusic": 1.0,
    "netease": 1.0,
    "lrclib": 1.0,
}
_KNOWN_PROVIDERS = ("lrclib", "qqmusic", "netease")

_TIME_TAG_RE = re.compile(r"\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]")
_OFFSET_RE = re.compile(r"\[offset:\s*([+-]?\d+)\s*\]", re.IGNORECASE)
_META_TAG_RE = re.compile(r"^\s*\[(?:ti|ar|al|by|offset|re|ve|length|id):.*\]\s*$", re.IGNORECASE)
_ARTIST_SEPARATOR_RE = re.compile(r"[/,，、&＆+;；]|\b(?:feat|ft)\.?\b", re.IGNORECASE)


def make_track_key(title: str, artist: str = "", album: str = "", *, app_id: str = "") -> str:
    parts = [(title or "").strip(), (artist or "").strip()]
    if (album or "").strip():
        parts.append((album or "").strip())
    key = "|".join(parts)
    return f"{app_id}\x1f{key}" if app_id else key


def _normalize_match(s: str) -> str:
    value = unicodedata.normalize("NFKC", s or "").lower()
    value = re.sub(r"\b(?:feat|ft)\.?\b", " ", value)
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", value, flags=re.UNICODE)


def _artist_parts(artist: str) -> list[str]:
    return [_normalize_match(part) for part in _ARTIST_SEPARATOR_RE.split(artist) if part.strip()]


def _primary_artist(artist: str) -> str:
    return _ARTIST_SEPARATOR_RE.split(artist, maxsplit=1)[0].strip()


def _artist_matches(requested_artist: str, candidate_artist: str) -> bool:
    requested = _normalize_match(requested_artist)
    candidate = _normalize_match(candidate_artist)
    if not requested:
        return True
    if not candidate:
        return False
    if requested == candidate:
        return True
    requested_parts = _artist_parts(requested_artist)
    candidate_parts = _artist_parts(candidate_artist)
    if any(requested_part == candidate_part for requested_part in requested_parts for candidate_part in candidate_parts):
        return True
    return any(
        len(candidate_part) >= 4 and requested.startswith(candidate_part)
        for candidate_part in candidate_parts
        if candidate_part
    )


def _source_for_app(app_id: str) -> str:
    name = app_id.lower()
    if "qqmusic" in name:
        return "qqmusic"
    if "cloudmusic" in name:
        return "netease"
    return "lrclib"


def _configured_providers() -> tuple[str, ...]:
    raw = os.environ.get("LUMINAFLUX_LYRICS_PROVIDERS", "lrclib")
    configured = tuple(dict.fromkeys(name.strip().lower() for name in raw.split(",")))
    allow_unofficial = os.environ.get("LUMINAFLUX_ALLOW_UNOFFICIAL_PROVIDERS") == "1"
    return tuple(
        name for name in configured
        if name in _KNOWN_PROVIDERS
        and (name == "lrclib" or allow_unofficial)
    )


class ProviderHTTPError(RuntimeError):
    def __init__(self, provider: str, status: int, retry_after: float | None = None) -> None:
        super().__init__(f"{provider} returned HTTP {status}")
        self.provider = provider
        self.status = status
        self.retry_after = retry_after


class ProviderBackoff:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._next_request_at = {name: 0.0 for name in _PROVIDER_MIN_INTERVAL}
        self._blocked_until = {name: 0.0 for name in _PROVIDER_MIN_INTERVAL}

    def wait_for_slot(self, provider: str) -> None:
        with self._lock:
            now = time.monotonic()
            wait_for = max(
                0.0,
                self._next_request_at.get(provider, 0.0) - now,
                self._blocked_until.get(provider, 0.0) - now,
            )
            self._next_request_at[provider] = now + wait_for + _PROVIDER_MIN_INTERVAL.get(provider, 1.0)
        if wait_for > 0:
            time.sleep(wait_for)

    def block(self, provider: str, seconds: float) -> None:
        with self._lock:
            self._blocked_until[provider] = max(
                self._blocked_until.get(provider, 0.0),
                time.monotonic() + max(1.0, seconds),
            )


_PROVIDER_BACKOFF = ProviderBackoff()


def parse_lrc(lrc_text: str) -> list[dict[str, Any]]:
    if not isinstance(lrc_text, str) or not lrc_text:
        return []
    text = html.unescape(lrc_text).replace("\r\n", "\n").replace("\r", "\n")

    offset_sec = 0.0
    m_off = _OFFSET_RE.search(text)
    if m_off:
        try:
            offset_sec = int(m_off.group(1)) / 1000.0
        except Exception:
            offset_sec = 0.0

    lines: list[dict[str, Any]] = []
    for raw_line in text.split("\n"):
        line = raw_line.strip()
        if not line or _META_TAG_RE.match(line):
            continue
        tags = list(_TIME_TAG_RE.finditer(line))
        if not tags:
            continue
        content = _TIME_TAG_RE.sub("", line).strip()
        if not content:
            continue
        for match in tags:
            mins = int(match.group(1))
            secs = int(match.group(2))
            frac_str = match.group(3)
            frac = 0.0
            if frac_str:
                frac = int(frac_str) / (10 ** len(frac_str))
            t = max(0.0, mins * 60.0 + secs + frac - offset_sec)
            lines.append({"t": round(t, 3), "text": content})

    lines.sort(key=lambda item: item["t"])
    return lines


def _http_get_json(url: str, headers: dict[str, str] | None = None, timeout: float = 3.0) -> Any:
    hdrs = {"User-Agent": _APP_USER_AGENT, "Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
    except urllib.error.HTTPError:
        raise
    return json.loads(raw)


def _provider_get_json(
    provider: str,
    url: str,
    headers: dict[str, str] | None = None,
    timeout: float = 3.0,
) -> Any:
    _PROVIDER_BACKOFF.wait_for_slot(provider)
    try:
        return _http_get_json(url, headers=headers, timeout=timeout)
    except urllib.error.HTTPError as error:
        retry_after = None
        raw_retry_after = error.headers.get("Retry-After") if error.headers else None
        if raw_retry_after:
            try:
                retry_after = float(raw_retry_after)
            except ValueError:
                retry_after = None
        if error.code in {401, 403}:
            _PROVIDER_BACKOFF.block(provider, 300.0)
        elif error.code == 429:
            _PROVIDER_BACKOFF.block(provider, retry_after or 60.0)
        raise ProviderHTTPError(provider, error.code, retry_after) from error


def _rank_matching_songs(
    title: str,
    artist: str,
    album: str,
    songs: list[dict[str, Any]],
    metadata: Callable[[dict[str, Any]], tuple[str, str, str, float]],
    duration: float,
) -> list[dict[str, Any]]:
    requested_title = _normalize_match(title)
    requested_artists = _artist_parts(artist)
    requested_album = _normalize_match(album)
    ranked = []
    for song in songs:
        song_title, song_artist, song_album, song_duration = metadata(song)
        if not requested_title or requested_title != _normalize_match(song_title):
            continue
        if requested_artists and not _artist_matches(artist, song_artist):
            continue
        difference = abs(duration - song_duration) if duration > 0 and song_duration > 0 else None
        if difference is not None and difference > max(3.0, duration * 0.02):
            continue
        same_album = bool(requested_album and requested_album == _normalize_match(song_album))
        same_artists = _normalize_match(artist) == _normalize_match(song_artist)
        duration_score = -difference if difference is not None else float("-inf")
        ranked.append(((same_album, same_artists, duration_score), song))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return [song for _, song in ranked]


def _parse_qq_lyric(value: str) -> list[dict[str, Any]]:
    if not isinstance(value, str) or not value:
        return []
    try:
        value = base64.b64decode(value, validate=True).decode("utf-8-sig")
    except ValueError:
        pass  # Some responses already contain plain LRC.
    return parse_lrc(value)


def _fetch_from_qq(title: str, artist: str, album: str = "", duration: float = 0.0) -> list[dict[str, Any]]:
    queries = dict.fromkeys((f"{title} {_primary_artist(artist)}".strip(), title))
    headers = {"Referer": "https://y.qq.com/portal/player.html"}
    checked_mids: set[str] = set()
    for query in queries:
        try:
            q = urllib.parse.urlencode({"w": query, "format": "json", "n": 10, "p": 1})
            data = _provider_get_json("qqmusic", f"https://c.y.qq.com/soso/fcgi-bin/client_search_cp?{q}", headers=headers)
            songs = data.get("data", {}).get("song", {}).get("list") or []
        except Exception:
            continue
        ranked = _rank_matching_songs(title, artist, album, songs, lambda song: (
            song.get("songname") or "",
            "/".join(singer.get("name") or "" for singer in song.get("singer") or []),
            song.get("albumname") or "",
            song.get("interval") or 0,
        ), duration)
        for song in ranked:
            mid = song.get("songmid")
            if not mid or mid in checked_mids:
                continue
            checked_mids.add(mid)
            try:
                # OpenLyrics requests QQ's Base64-encoded UTF-8 LRC by songmid.
                params = urllib.parse.urlencode({
                    "songmid": mid, "g_tk": 5381, "format": "json", "inCharset": "utf-8", "outCharset": "utf-8",
                })
                lurl = f"https://c.y.qq.com/lyric/fcgi-bin/fcg_query_lyric_new.fcg?{params}"
                ldata = _provider_get_json("qqmusic", lurl, headers=headers)
                lines = _parse_qq_lyric(ldata.get("lyric", ""))
                if lines:
                    return lines
            except Exception:
                continue
    return []


def _fetch_from_lrclib(title: str, artist: str, album: str = "", duration: float = 0.0) -> list[dict[str, Any]]:
    headers = {"User-Agent": "LuminaFlux/1.0"}
    params = {"track_name": title, "artist_name": artist}
    if artist and album and duration > 0:
        exact_query = urllib.parse.urlencode({**params, "album_name": album, "duration": round(duration)})
        try:
            item = _provider_get_json("lrclib", f"https://lrclib.net/api/get-cached?{exact_query}", headers=headers)
            lines = parse_lrc(item.get("syncedLyrics"))
            if lines:
                return lines
        except (OSError, ValueError, AttributeError):
            pass

    try:
        params["artist_name"] = _primary_artist(artist)
        q = urllib.parse.urlencode(params)
        items = _provider_get_json(
            "lrclib",
            f"https://lrclib.net/api/search?{q}",
            headers=headers,
        )
        if not isinstance(items, list):
            return []
        ranked = _rank_matching_songs(title, artist, album, items, lambda item: (
            item.get("trackName") or "",
            item.get("artistName") or "",
            item.get("albumName") or "",
            item.get("duration") or 0,
        ), duration)
        for item in ranked:
            lines = parse_lrc(item.get("syncedLyrics") or "")
            if lines:
                return lines
    except Exception:
        pass
    return []


def _fetch_from_netease(title: str, artist: str, album: str = "", duration: float = 0.0) -> list[dict[str, Any]]:
    try:
        query = f"{title} {_primary_artist(artist)}".strip()
        q = urllib.parse.urlencode({"s": query, "type": 1, "limit": 5})
        headers = {"Referer": "https://music.163.com/"}
        data = _provider_get_json("netease", f"https://music.163.com/api/search/get/web?{q}", headers=headers)
        songs = data.get("result", {}).get("songs") or []
    except Exception:
        return []
    ranked = _rank_matching_songs(title, artist, album, songs, lambda song: (
        song.get("name") or "",
        "/".join(singer.get("name") or "" for singer in song.get("artists") or []),
        (song.get("album") or {}).get("name") or "",
        (song.get("duration") or 0) / 1000,
    ), duration)
    for song in ranked:
        sid = song.get("id")
        if not sid:
            continue
        try:
            ldata = _provider_get_json(
                "netease",
                f"https://music.163.com/api/song/lyric?id={sid}&lv=-1&kv=-1&tv=-1&os=pc",
                headers=headers,
            )
            lines = parse_lrc(ldata.get("lrc", {}).get("lyric", ""))
            if lines:
                return lines
        except Exception:
            continue
    return []


class LyricsService:
    MEMORY_CACHE_LIMIT = 32

    def __init__(self) -> None:
        self._cache_dir = os.path.join(get_app_data_dir(), "lyrics_cache")
        os.makedirs(self._cache_dir, exist_ok=True)
        self._memory_cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._inflight: set[str] = set()
        self._lock = threading.Lock()

    def _cache_file(self, key: str) -> str:
        digest = hashlib.sha1(key.lower().encode("utf-8", errors="ignore")).hexdigest()
        return os.path.join(self._cache_dir, f"{digest}.json")

    def _remember(self, key: str, payload: dict[str, Any]) -> None:
        self._memory_cache[key] = payload
        self._memory_cache.move_to_end(key)
        while len(self._memory_cache) > self.MEMORY_CACHE_LIMIT:
            self._memory_cache.popitem(last=False)

    def get_cached(self, title: str, artist: str = "", album: str = "", *, app_id: str = "") -> dict[str, Any] | None:
        if not title.strip():
            return None
        key = make_track_key(title, artist, album, app_id=app_id)
        with self._lock:
            hit = self._memory_cache.get(key)
            if hit is not None:
                self._memory_cache.move_to_end(key)
                return hit

        legacy_key = make_track_key(title, artist, album)
        candidates = (key, legacy_key) if app_id else (key,)
        for candidate in candidates:
            try:
                with open(self._cache_file(candidate), "r", encoding="utf-8") as cache_file:
                    payload = json.load(cache_file)
            except (OSError, ValueError):
                continue
            if not isinstance(payload, dict) or not payload.get("lines"):
                continue
            fields = [payload.get(name, "") for name in ("title", "artist", "album")]
            if not all(isinstance(field, str) for field in fields):
                continue
            stored_track = make_track_key(*fields)
            if stored_track.lower() != legacy_key.lower():
                continue
            if candidate != key and payload.get("source") != _source_for_app(app_id):
                continue
            payload = {**payload, "key": key}
            with self._lock:
                self._remember(key, payload)
            return payload
        return None

    def fetch_sync(
        self,
        title: str,
        artist: str = "",
        album: str = "",
        *,
        app_id: str = "",
        duration: float = 0.0,
        local_lrc_path: str = "",
    ) -> dict[str, Any]:
        key = make_track_key(title, artist, album, app_id=app_id)
        if not title.strip():
            return {"key": key, "title": title, "artist": artist, "source": "none", "lines": []}

        if local_lrc_path:
            try:
                with open(local_lrc_path, "r", encoding="utf-8-sig") as lyric_file:
                    local_lines = parse_lrc(lyric_file.read())
                if local_lines:
                    return {
                        "key": key,
                        "title": title,
                        "artist": artist,
                        "album": album,
                        "source": "local",
                        "lines": local_lines,
                    }
            except (OSError, UnicodeError):
                pass

        cached = self.get_cached(title, artist, album, app_id=app_id)
        if cached is not None:
            return cached

        providers = {
            "lrclib": _fetch_from_lrclib,
            "qqmusic": _fetch_from_qq,
            "netease": _fetch_from_netease,
        }
        enabled_providers = _configured_providers()
        if not enabled_providers:
            enabled_providers = ("lrclib",)
        preferred_source = _source_for_app(app_id)
        priority = tuple(dict.fromkeys(
            name for name in (preferred_source, *enabled_providers) if name in enabled_providers
        ))
        source = "none"
        lines: list[dict[str, Any]] = []
        deadline = time.monotonic() + 4.5
        for name in priority:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            request = _LYRIC_EXECUTOR.submit(providers[name], title, artist, album, duration)
            try:
                lines = request.result(timeout=remaining)
            except Exception:
                request.cancel()
                continue
            if lines:
                source = name
                break

        payload = {
            "key": key,
            "title": title,
            "artist": artist,
            "album": album,
            "source": source,
            "lines": lines,
        }
        # Cache hits only, so revisiting a track can retry a transient search failure.
        if lines:
            with self._lock:
                self._remember(key, payload)
            try:
                with open(self._cache_file(key), "w", encoding="utf-8") as cache_file:
                    json.dump(payload, cache_file, ensure_ascii=False)
            except OSError:
                pass
        return payload

    def fetch_async(
        self,
        title: str,
        artist: str,
        album: str,
        callback: Callable[[dict[str, Any]], None],
        *,
        app_id: str = "",
        duration: float = 0.0,
        local_lrc_path: str = "",
    ) -> None:
        key = make_track_key(title, artist, album, app_id=app_id)
        if not title.strip():
            callback({"key": key, "title": title, "artist": artist, "source": "none", "lines": []})
            return

        with self._lock:
            if key in self._inflight:
                return
            self._inflight.add(key)

        def _worker() -> None:
            try:
                result = self.fetch_sync(
                    title,
                    artist,
                    album,
                    app_id=app_id,
                    duration=duration,
                    local_lrc_path=local_lrc_path,
                )
                callback(result)
            finally:
                with self._lock:
                    self._inflight.discard(key)

        threading.Thread(target=_worker, name="LyricsFetch", daemon=True).start()
