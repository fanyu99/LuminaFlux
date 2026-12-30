"""Offline regression tests for bounded lyrics caching."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

test_root = Path(__file__).resolve().parent
source_root = test_root / 'optimized' if (test_root / 'optimized/main.py').exists() else test_root.parent
sys.path.insert(0, str(source_root))
from backend.lyrics_service import LyricsService, make_track_key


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
        original = self.service.fetch_sync('Track 0', 'Artist')
        for index in range(1, 145):
            self.service.fetch_sync(f'Track {index}', 'Artist')
        with patch('backend.lyrics_service._fetch_from_qq', side_effect=AssertionError('Network requested')):
            restored = self.service.fetch_sync('Track 0', 'Artist')
        self.assertEqual(original, restored)
        self.assertLessEqual(len(self.service._memory_cache), 32)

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


if __name__ == '__main__':
    unittest.main(verbosity=2)
