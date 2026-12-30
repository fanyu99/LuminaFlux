"""Offline regression tests for bounded lyrics caching."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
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

    def test_normalized_alias_is_removed_with_owner(self):
        self.service.fetch_sync('Example (Live)', 'Artist / Guest')
        self.assertEqual(self.service.get_cached('Example', 'Artist')['key'], 'Example|Artist')
        for index in range(140):
            self.service.fetch_sync(f'Track {index}', 'Artist')
        self.assertNotIn('Example (Live)|Artist / Guest', self.service._memory_cache)
        aliases = getattr(self.service, '_memory_aliases', {})
        self.assertNotIn('Example|Artist', aliases)
        self.assertLessEqual(len(aliases), 32)
        self.assertEqual(self.service.get_cached('Example', 'Artist')['key'], 'Example|Artist')

    def test_exact_versions_keep_their_own_payload(self):
        first = self.service.fetch_sync('Example (Live)', 'Artist')
        second = self.service.fetch_sync('Example', 'Artist')
        self.assertEqual(self.service.get_cached('Example (Live)', 'Artist')['key'], first['key'])
        self.assertEqual(second['key'], 'Example|Artist')

    def test_concurrent_reads_and_inserts_stay_bounded(self):
        with ThreadPoolExecutor(max_workers=8) as executor:
            list(executor.map(lambda index: self.service.fetch_sync(f'Parallel {index}', 'Artist'), range(180)))
        self.assertLessEqual(len(self.service._memory_cache), 32)
        self.assertLessEqual(len(getattr(self.service, '_memory_aliases', {})), 32)


class LyricsSearchTests(unittest.TestCase):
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
