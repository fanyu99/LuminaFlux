"""Fetch synced lyrics from QQ Music, LRCLIB, and NetEase with a local cache."""
from __future__ import annotations

from collections import OrderedDict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import hashlib
import html
import json
import os
import re
import threading
from time import monotonic
import unicodedata
import urllib.parse
import urllib.request
from typing import Any, Callable

from backend.config import get_app_data_dir

_LYRIC_EXECUTOR = ThreadPoolExecutor(max_workers=6, thread_name_prefix="LyricSrc")

_TIME_TAG_RE = re.compile(r"\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]")
_OFFSET_RE = re.compile(r"\[offset:\s*([+-]?\d+)\s*\]", re.IGNORECASE)
_META_TAG_RE = re.compile(r"^\s*\[(?:ti|ar|al|by|offset|re|ve|length|id):.*\]\s*$", re.IGNORECASE)
_CLEAN_SUFFIX_RE = re.compile(
    r"\s*[\(\[（【][^)\]）】]*(?:live|版|伴奏|纯音乐|sq|hq|母带|flac|remix|cover|dj|instrumental|remaster)[^)\]）】]*[\)\]）】]",
    re.IGNORECASE,
)


def make_track_key(title: str, artist: str = "", album: str = "") -> str:
    parts = [(title or "").strip(), (artist or "").strip()]
    if (album or "").strip():
        parts.append((album or "").strip())
    return "|".join(parts)


def _clean_text(s: str) -> str:
    return _CLEAN_SUFFIX_RE.sub("", (s or "").strip()).strip()


def _normalize_match(s: str) -> str:
    value = unicodedata.normalize("NFKC", s or "").lower()
    value = re.sub(r"\b(?:feat|ft)\.?\b", " ", value)
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", value, flags=re.UNICODE)


def _artist_parts(artist: str) -> list[str]:
    cleaned = _clean_text(artist)
    parts = re.split(r"[/,，、&＆+;；]|\b(?:feat|ft)\.?\b", cleaned, flags=re.IGNORECASE)
    return [_normalize_match(part) for part in parts if _normalize_match(part)]


def _artist_matches(requested_artist: str, candidate_artist: str) -> bool:
    requested_parts = _artist_parts(requested_artist)
    candidate_parts = _artist_parts(candidate_artist)
    if not requested_parts:
        return True
    if not candidate_parts:
        return False
    return requested_parts[0] in candidate_parts


def _candidate_matches(
    title: str,
    artist: str,
    album: str,
    candidate_title: str,
    candidate_artist: str,
    candidate_album: str = "",
) -> bool:
    requested_title = _normalize_match(_clean_text(title))
    matched_title = _normalize_match(_clean_text(candidate_title))
    if not requested_title or requested_title != matched_title:
        return False
    if album and candidate_album:
        requested_album = _normalize_match(_clean_text(album))
        matched_album = _normalize_match(_clean_text(candidate_album))
        if not requested_album or requested_album != matched_album:
            return False
    if artist:
        return _artist_matches(artist, candidate_artist)
    return True


def parse_lrc(lrc_text: str) -> list[dict[str, Any]]:
    if not lrc_text:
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
    hdrs = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="ignore")
    return json.loads(raw)


def _rank_matching_songs(
    title: str,
    artist: str,
    album: str,
    songs: list[dict[str, Any]],
    metadata: Callable[[dict[str, Any]], tuple[str, str, str]],
) -> list[dict[str, Any]]:
    requested_title = _normalize_match(title)
    requested_artist = _normalize_match(artist)
    requested_album = _normalize_match(_clean_text(album))
    ranked = []
    for song in songs:
        song_title, song_artist, song_album = metadata(song)
        if not _candidate_matches(title, artist, "", song_title, song_artist):
            continue
        same_title = requested_title == _normalize_match(song_title)
        same_album = bool(requested_album and requested_album == _normalize_match(_clean_text(song_album)))
        # Reissues and localized album names can differ. For those, require the full title.
        if album and song_album and not same_album and not same_title:
            continue
        same_artist = requested_artist == _normalize_match(song_artist)
        ranked.append(((same_title, same_album, same_artist), song))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return [song for _, song in ranked]


def _fetch_from_qq(title: str, artist: str, album: str = "") -> list[dict[str, Any]]:
    primary_artist = _clean_text(artist).split("/")[0].strip()
    cleaned = f"{_clean_text(title)} {primary_artist}".strip()
    raw = f"{title} {artist}".strip()
    queries: list[str] = []
    for q_str in (cleaned, raw, title.strip()):
        if q_str and q_str not in queries:
            queries.append(q_str)

    headers = {"Referer": "https://y.qq.com/"}
    checked_mids: set[str] = set()
    for query in queries:
        try:
            q = urllib.parse.urlencode({"w": query, "format": "json", "n": 5, "p": 1})
            data = _http_get_json(f"https://c.y.qq.com/soso/fcgi-bin/client_search_cp?{q}", headers=headers)
            songs = data.get("data", {}).get("song", {}).get("list") or []
        except Exception:
            continue
        ranked = _rank_matching_songs(title, artist, album, songs, lambda song: (
            song.get("songname") or "",
            "/".join(singer.get("name") or "" for singer in song.get("singer") or []),
            song.get("albumname") or "",
        ))
        for song in ranked:
            mid = song.get("songmid")
            if not mid or mid in checked_mids:
                continue
            checked_mids.add(mid)
            try:
                lurl = f"https://c.y.qq.com/lyric/fcgi-bin/fcg_query_lyric_new.fcg?songmid={urllib.parse.quote(mid)}&format=json&nobase64=1"
                ldata = _http_get_json(lurl, headers=headers)
                lines = parse_lrc(ldata.get("lyric", ""))
                if lines:
                    return lines
            except Exception:
                continue
    return []


def _fetch_from_lrclib(title: str, artist: str, album: str = "") -> list[dict[str, Any]]:
    try:
        params = {"track_name": _clean_text(title) or title}
        if artist:
            params["artist_name"] = _clean_text(artist).split("/")[0].strip()
        q = urllib.parse.urlencode(params)
        items = _http_get_json(
            f"https://lrclib.net/api/search?{q}",
            headers={"User-Agent": "LuminaFlux/1.0"},
        )
        if not isinstance(items, list):
            return []
        ranked = _rank_matching_songs(title, artist, album, items, lambda item: (
            item.get("trackName") or "",
            item.get("artistName") or "",
            item.get("albumName") or "",
        ))
        for item in ranked:
            lines = parse_lrc(item.get("syncedLyrics") or "")
            if lines:
                return lines
    except Exception:
        pass
    return []


def _fetch_from_netease(title: str, artist: str, album: str = "") -> list[dict[str, Any]]:
    try:
        query = f"{_clean_text(title) or title} {_clean_text(artist).split('/')[0]}".strip()
        q = urllib.parse.urlencode({"s": query, "type": 1, "limit": 5})
        headers = {"Referer": "https://music.163.com/"}
        data = _http_get_json(f"https://music.163.com/api/search/get/web?{q}", headers=headers)
        songs = data.get("result", {}).get("songs") or []
    except Exception:
        return []
    ranked = _rank_matching_songs(title, artist, album, songs, lambda song: (
        song.get("name") or "",
        "/".join(singer.get("name") or "" for singer in song.get("artists") or []),
        (song.get("album") or {}).get("name") or "",
    ))
    for song in ranked:
        sid = song.get("id")
        if not sid:
            continue
        try:
            ldata = _http_get_json(
                f"https://music.163.com/api/song/lyric?id={sid}&lv=1&kv=1&tv=-1",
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
        self._memory_aliases: dict[str, str] = {}
        self._inflight: set[str] = set()
        self._lock = threading.Lock()

    def _cache_file(self, key: str) -> str:
        digest = hashlib.sha1(key.lower().encode("utf-8", errors="ignore")).hexdigest()
        return os.path.join(self._cache_dir, f"{digest}.json")

    def _norm_key(self, title: str, artist: str = "", album: str = "") -> str:
        return make_track_key(
            _clean_text(title),
            _clean_text(artist).split("/")[0].strip(),
            _clean_text(album),
        )

    def _remember(self, key: str, norm_key: str, payload: dict[str, Any]) -> None:
        """Insert one song while holding _lock; aliases never retain lyrics payloads."""
        self._memory_cache[key] = payload
        self._memory_cache.move_to_end(key)
        self._memory_aliases = {
            alias: owner for alias, owner in self._memory_aliases.items() if owner != key
        }
        if payload.get("lines") and norm_key != key:
            self._memory_aliases[norm_key] = key
        while len(self._memory_cache) > self.MEMORY_CACHE_LIMIT:
            evicted_key, _ = self._memory_cache.popitem(last=False)
            self._memory_aliases = {
                alias: owner for alias, owner in self._memory_aliases.items() if owner != evicted_key
            }

    def get_cached(self, title: str, artist: str = "", album: str = "") -> dict[str, Any] | None:
        key = make_track_key(title, artist, album)
        if not title:
            return None
        norm_key = self._norm_key(title, artist, album)
        candidates = [key] if norm_key == key else [key, norm_key]
        with self._lock:
            for ck in candidates:
                owner = ck if ck in self._memory_cache else self._memory_aliases.get(ck)
                if owner in self._memory_cache:
                    hit = self._memory_cache[owner]
                    self._memory_cache.move_to_end(owner)
                    return hit if hit.get("key") == key else {**hit, "key": key}
        for ck in candidates:
            path = self._cache_file(ck)
            if os.path.isfile(path):
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        payload = json.load(f)
                    if isinstance(payload, dict) and payload.get("lines"):
                        if album and not payload.get("album"):
                            continue
                        if album and payload.get("album") and not _candidate_matches(
                            title,
                            artist,
                            album,
                            payload.get("title", ""),
                            payload.get("artist", ""),
                            payload.get("album", ""),
                        ):
                            continue
                        norm_payload = {**payload, "key": key}
                        with self._lock:
                            self._remember(key, norm_key, norm_payload)
                        return norm_payload
                except Exception:
                    pass
        return None

    def fetch_sync(self, title: str, artist: str = "", album: str = "") -> dict[str, Any]:
        key = make_track_key(title, artist, album)
        if not title.strip():
            return {"key": key, "title": title, "artist": artist, "source": "none", "lines": []}

        cached = self.get_cached(title, artist, album)
        if cached and cached.get("lines"):
            return cached

        # Race QQ Music, NetEase, and LRCLIB in parallel; return the first non-empty hit
        # without waiting for slower providers.
        providers = (
            ("qqmusic", _fetch_from_qq),
            ("netease", _fetch_from_netease),
            ("lrclib", _fetch_from_lrclib),
        )
        future_map = {_LYRIC_EXECUTOR.submit(fn, title, artist, album): name for name, fn in providers}
        pending = set(future_map.keys())
        source = "none"
        lines: list[dict[str, Any]] = []
        deadline = monotonic() + 4.5

        while pending:
            remaining = deadline - monotonic()
            if remaining <= 0:
                break
            done, pending = wait(pending, timeout=remaining, return_when=FIRST_COMPLETED)
            if not done:
                break
            for fut in done:
                try:
                    res = fut.result()
                except Exception:
                    res = []
                if res:
                    lines = res
                    source = future_map[fut]
                    break
            if lines:
                break
        for fut in pending:
            fut.cancel()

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
            norm_key = self._norm_key(title, artist, album)
            with self._lock:
                self._remember(key, norm_key, payload)
            for ck in {key, norm_key}:
                try:
                    with open(self._cache_file(ck), "w", encoding="utf-8") as f:
                        json.dump({**payload, "key": ck}, f, ensure_ascii=False)
                except Exception:
                    pass
        return payload

    def fetch_async(
        self,
        title: str,
        artist: str,
        album: str,
        callback: Callable[[dict[str, Any]], None],
    ) -> None:
        key = make_track_key(title, artist, album)
        if not title.strip():
            callback({"key": key, "title": title, "artist": artist, "source": "none", "lines": []})
            return

        cached = self.get_cached(title, artist, album)
        if cached and cached.get("lines"):
            callback(cached)
            return

        with self._lock:
            if key in self._inflight:
                return
            self._inflight.add(key)

        def _worker() -> None:
            try:
                result = self.fetch_sync(title, artist, album)
                callback(result)
            finally:
                with self._lock:
                    self._inflight.discard(key)

        threading.Thread(target=_worker, name="LyricsFetch", daemon=True).start()
