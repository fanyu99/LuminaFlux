"""Offline regression tests for lyrics search and caching."""
import base64
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

test_root = Path(__file__).resolve().parent
source_root = test_root / 'optimized' if (test_root / 'optimized/main.py').exists() else test_root.parent
sys.path.insert(0, str(source_root))
from backend.lyrics_service import LyricsService, make_track_key
from backend import lyrics_service


class LyricsCacheTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.directory.cleanup)
        directory_patch = patch('backend.lyrics_service.get_app_data_dir', return_value=self.directory.name)
        directory_patch.start()
        self.addCleanup(directory_patch.stop)
        providers_patch = patch.dict(
            os.environ,
            {
                'LUMINAFLUX_LYRICS_PROVIDERS': 'qqmusic,netease,lrclib',
                'LUMINAFLUX_ALLOW_UNOFFICIAL_PROVIDERS': '1',
            },
            clear=False,
        )
        providers_patch.start()
        self.addCleanup(providers_patch.stop)
        for name, result in (('_fetch_from_qq', [{'t': 0, 'text': '测试数据'}]),
                             ('_fetch_from_lrclib', []), ('_fetch_from_netease', [])):
            provider_patch = patch('backend.lyrics_service.' + name, return_value=result)
            provider_patch.start()
            self.addCleanup(provider_patch.stop)
        self.service = LyricsService()

    def test_cache_is_bounded(self):
        for index in range(150):
            self.service.fetch_sync(f'Track {index}', 'Artist')
        self.assertEqual(self.service.MEMORY_CACHE_LIMIT, 32)
        self.assertEqual(len(self.service._memory_cache), 32)

    def test_recently_read_song_survives_eviction(self):
        for index in range(32):
            self.service.fetch_sync(f'Track {index}', 'Artist')
        self.service.get_cached('Track 0', 'Artist')
        self.service.fetch_sync('Track 32', 'Artist')
        self.assertIn(make_track_key('Track 0', 'Artist'), self.service._memory_cache)
        self.assertNotIn(make_track_key('Track 1', 'Artist'), self.service._memory_cache)

    def test_evicted_song_loads_from_disk_with_requested_key(self):
        original = self.service.fetch_sync('Track 0', 'Artist', 'Album')
        for index in range(1, 145):
            self.service.fetch_sync(f'Track {index}', 'Artist')
        self.assertNotIn(original['key'], self.service._memory_cache)
        restored = LyricsService().get_cached('Track 0', 'Artist', 'Album')
        self.assertEqual(original, restored)

    def test_transient_miss_does_not_block_a_retry(self):
        with patch.object(lyrics_service, '_fetch_from_qq', return_value=[]):
            self.assertEqual(self.service.fetch_sync('Retry', 'Artist')['lines'], [])
        self.assertIsNone(self.service.get_cached('Retry', 'Artist'))
        self.assertTrue(self.service.fetch_sync('Retry', 'Artist')['lines'])

    def test_local_lrc_is_used_before_online_providers(self):
        local_path = Path(self.directory.name) / 'local.lrc'
        local_path.write_text('[00:01.00]Local line\n', encoding='utf-8')
        with patch.object(lyrics_service, '_fetch_from_qq', side_effect=AssertionError('online provider called')):
            payload = self.service.fetch_sync('Local', 'Artist', local_lrc_path=str(local_path))
        self.assertEqual(payload['source'], 'local')
        self.assertEqual(payload['lines'], [{'t': 1.0, 'text': 'Local line'}])

    def test_live_version_is_not_reused_for_the_studio_track(self):
        self.service.fetch_sync('Example (Live)', 'Artist / Guest')
        self.assertIsNone(self.service.get_cached('Example', 'Artist'))
        self.assertIsNone(LyricsService().get_cached('Example', 'Artist'))

    def test_exact_versions_keep_their_own_payload(self):
        first = self.service.fetch_sync('Example (Live)', 'Artist')
        second = self.service.fetch_sync('Example', 'Artist')
        self.assertEqual(self.service.get_cached('Example (Live)', 'Artist')['key'], first['key'])
        self.assertEqual(second['key'], 'Example|Artist')

    def test_different_album_editions_do_not_share_cached_lyrics(self):
        album = 'Elastic Afterwords'
        remastered = 'Elastic Afterwords (Wax Alchemy Remastered)'
        remastered_payload = self.service.fetch_sync('Touched', 'Artist', remastered)
        self.assertIsNone(self.service.get_cached('Touched', 'Artist', album))

        # Older releases could write the remaster to the original album's cache key.
        original_key = make_track_key('Touched', 'Artist', album)
        legacy_path = Path(self.service._cache_file(original_key))
        legacy_path.write_text(json.dumps({**remastered_payload, 'key': original_key}), encoding='utf-8')
        restored = LyricsService()
        self.assertIsNone(restored.get_cached('Touched', 'Artist', album))
        self.assertEqual(restored.get_cached('Touched', 'Artist', remastered), remastered_payload)

    def test_concurrent_reads_and_inserts_stay_bounded(self):
        with ThreadPoolExecutor(max_workers=8) as executor:
            list(executor.map(lambda index: self.service.fetch_sync(f'Parallel {index}', 'Artist'), range(180)))
        self.assertLessEqual(len(self.service._memory_cache), 32)

    def test_cache_prefers_current_player_and_preserves_matching_legacy_data(self):
        self.service.fetch_sync('Legacy', 'Artist')
        self.assertEqual(self.service.get_cached('Legacy', 'Artist', app_id='QQMusic.exe')['source'], 'qqmusic')
        self.assertIsNone(self.service.get_cached('Legacy', 'Artist', app_id='cloudmusic.exe'))

        calls = []

        def qqmusic(*_args):
            calls.append('qqmusic')
            return [{'t': 0, 'text': 'QQ fixture'}]

        def netease(*_args):
            calls.append('netease')
            return [{'t': 0, 'text': 'NetEase fixture'}]

        with patch.object(lyrics_service, '_fetch_from_qq', side_effect=qqmusic), \
                patch.object(lyrics_service, '_fetch_from_netease', side_effect=netease):
            qq = self.service.fetch_sync('Example', 'Artist', app_id='QQMusic.exe')
            ne = self.service.fetch_sync('Example', 'Artist', app_id='cloudmusic.exe')
        self.assertEqual(qq['source'], 'qqmusic')
        self.assertEqual(ne['source'], 'netease')
        self.assertNotEqual(qq['key'], ne['key'])
        self.assertEqual(calls, ['qqmusic', 'netease'])


class LyricsSearchTests(unittest.TestCase):
    @staticmethod
    def _qq_cache_tracks() -> list[dict[str, object]]:
        cache_dir = Path(
            os.environ.get(
                'QQ_MUSIC_LYRIC_CACHE_DIR',
                Path(os.environ.get('APPDATA', '')) / 'Tencent' / 'QQMusic' / 'QQMusicCache' / 'QQMusicLyricNew',
            )
        )
        pattern = re.compile(
            r'^(?P<artist>.+?) - (?P<title>.+?) - (?P<duration>\d+) - (?P<album>.*)_qm\.qrc$'
        )
        tracks = []
        for path in sorted(cache_dir.glob('*_qm.qrc'), key=lambda item: item.name.casefold()):
            if path.stat().st_size < 1000:
                continue
            match = pattern.match(path.name)
            if not match:
                continue
            tracks.append({
                'artist': match.group('artist'),
                'title': match.group('title'),
                'album': match.group('album'),
                'duration': float(match.group('duration')),
                'path': path,
            })
        return tracks[:50]

    @unittest.skipUnless(
        os.environ.get('RUN_LYRICS_50_ACCEPTANCE') == '1'
        and os.environ.get('LUMINAFLUX_ALLOW_UNOFFICIAL_PROVIDERS') == '1',
        'set RUN_LYRICS_50_ACCEPTANCE=1 and LUMINAFLUX_ALLOW_UNOFFICIAL_PROVIDERS=1 to run this online check',
    )
    def test_qq_music_cache_has_50_queryable_synced_lyrics(self):
        tracks = self._qq_cache_tracks()
        self.assertEqual(len(tracks), 50, 'QQ Music cache must provide at least 50 non-empty lyric samples')

        failures = []
        for track in tracks:
            lines = lyrics_service._fetch_from_qq(
                str(track['title']),
                str(track['artist']),
                str(track['album']),
                float(track['duration']),
            )
            if not lines:
                failures.append(f"{track['artist']} - {track['title']}")
                continue
            timestamps = [float(line['t']) for line in lines]
            if timestamps != sorted(timestamps) or timestamps[0] < 0:
                failures.append(f"{track['artist']} - {track['title']} has invalid timestamps")
                continue
            if timestamps[-1] > float(track['duration']) + 15.0:
                failures.append(f"{track['artist']} - {track['title']} exceeds duration")

        self.assertEqual(failures, [], 'QQ Music 50-song acceptance failures')

    def test_qq_uses_song_id_and_decodes_base64_lrc(self):
        songs = [
            {'songname': 'Touched', 'singer': [{'name': 'Artist'}], 'songmid': 'wrong', 'interval': 220},
            {'songname': 'Touched', 'singer': [{'name': 'Artist'}], 'songmid': 'right', 'interval': 235},
        ]
        requested_mids = []
        lyric = '[00:03.00]测试歌词'

        def response(url, **kwargs):
            if 'client_search_cp' in url:
                return {'data': {'song': {'list': songs}}}
            self.assertEqual(kwargs['headers']['Referer'], 'https://y.qq.com/portal/player.html')
            requested_mids.append(parse_qs(urlsplit(url).query)['songmid'][0])
            return {'lyric': base64.b64encode(lyric.encode('utf-8')).decode('ascii')}

        with patch.object(lyrics_service, '_http_get_json', side_effect=response):
            lines = lyrics_service._fetch_from_qq('Touched', 'Artist', duration=235.0)
        self.assertEqual(requested_mids, ['right'])
        self.assertEqual(lines, [{'t': 3.0, 'text': '测试歌词'}])

    def test_lrclib_uses_exact_lookup_when_full_metadata_is_available(self):
        with patch.object(lyrics_service, '_http_get_json', return_value={'syncedLyrics': '[00:01]Fixture'}) as request:
            lines = lyrics_service._fetch_from_lrclib('Track', 'Artist', 'Album', duration=235.2)
        request.assert_called_once()
        url = urlsplit(request.call_args.args[0])
        self.assertEqual(url.path, '/api/get-cached')
        self.assertEqual(parse_qs(url.query), {
            'track_name': ['Track'], 'artist_name': ['Artist'], 'album_name': ['Album'], 'duration': ['235'],
        })
        self.assertEqual(lines, [{'t': 1.0, 'text': 'Fixture'}])

    def test_qq_prefers_the_exact_album_edition_when_titles_are_identical(self):
        album = 'Elastic Afterwords'
        remastered = 'Elastic Afterwords (Wax Alchemy Remastered)'
        songs = [
            {'songname': 'Touched', 'singer': [{'name': 'Artist'}, {'name': 'Guest'}],
             'albumname': edition, 'songmid': mid}
            for edition, mid in [(remastered, 'remaster'), (album, 'original')]
        ]
        requested_mids = []

        def response(url, **_kwargs):
            if 'client_search_cp' in url:
                return {'data': {'song': {'list': songs}}}
            mid = parse_qs(urlsplit(url).query)['songmid'][0]
            requested_mids.append(mid)
            return {'lyric': '[00:03.00]Test line' if mid == 'original' else ''}

        with patch.object(lyrics_service, '_http_get_json', side_effect=response):
            lines = lyrics_service._fetch_from_qq('Touched', 'Artist', album)
        self.assertEqual(requested_mids, ['original'])
        self.assertEqual(lines, [{'t': 3.0, 'text': 'Test line'}])

    def test_qq_checks_album_match_even_if_ranked_third_by_search(self):
        songs = [
            {'songname': 'Example', 'singer': [{'name': 'Artist'}], 'albumname': album, 'songmid': mid}
            for album, mid in [('Other Edition', 'other'), ('Another Edition', 'another'), ('Album', 'correct')]
        ]
        requested_mids = []

        def response(url, **_kwargs):
            if 'client_search_cp' in url:
                return {'data': {'song': {'list': songs}}}
            mid = parse_qs(urlsplit(url).query)['songmid'][0]
            requested_mids.append(mid)
            return {'lyric': '[00:03.00]Test line'}

        with patch.object(lyrics_service, '_http_get_json', side_effect=response):
            lines = lyrics_service._fetch_from_qq('Example', 'Artist', 'Album')
        self.assertEqual(requested_mids, ['correct'])
        self.assertEqual(lines, [{'t': 3.0, 'text': 'Test line'}])

    def test_netease_tries_another_edition_after_a_lyric_request_fails(self):
        songs = [
            {'name': 'Example', 'artists': [{'name': artist}], 'album': {'name': album}, 'id': sid}
            for artist, album, sid in [('Other Artist', 'Album', 1), ('Artist', 'Reissue', 2), ('Artist', 'Album', 3)]
        ]
        requested_ids = []

        def response(url, **_kwargs):
            if '/search/' in url:
                return {'result': {'songs': songs}}
            sid = int(parse_qs(urlsplit(url).query)['id'][0])
            requested_ids.append(sid)
            if sid == 3:
                raise OSError('Temporary request failure')
            return {'lrc': {'lyric': '[00:03.00]Test line'}}

        with patch.object(lyrics_service, '_http_get_json', side_effect=response):
            lines = lyrics_service._fetch_from_netease('Example', 'Artist', 'Album')
        self.assertEqual(requested_ids, [3, 2])
        self.assertEqual(lines, [{'t': 3.0, 'text': 'Test line'}])


if __name__ == '__main__':
    unittest.main(verbosity=2)
