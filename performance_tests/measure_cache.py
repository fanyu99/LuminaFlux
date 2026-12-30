"""Measure Python allocations after loading 400 distinct offline lyric fixtures."""
import argparse
import gc
import json
from pathlib import Path
import sys
import tempfile
import tracemalloc
from unittest.mock import patch

TEST_ROOT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source', type=Path, default=TEST_ROOT / 'optimized' if (TEST_ROOT / 'optimized/main.py').exists() else TEST_ROOT.parent)
parser.add_argument('--label', required=True)
args = parser.parse_args()
sys.path.insert(0, str(args.source.resolve()))
from backend.lyrics_service import LyricsService


def fixture(title, artist, *args):
    return [{'t': float(index), 'text': title + ' generated fixture row ' + str(index)} for index in range(120)]


with tempfile.TemporaryDirectory(dir=TEST_ROOT) as directory:
    with (
        patch('backend.lyrics_service.get_app_data_dir', return_value=directory),
        patch('backend.lyrics_service._fetch_from_qq', new=fixture),
        patch('backend.lyrics_service._fetch_from_lrclib', new=lambda *args: []),
        patch('backend.lyrics_service._fetch_from_netease', new=lambda *args: []),
        patch('backend.lyrics_service.json.dump', new=lambda *args, **kwargs: None),
    ):
        gc.collect()
        tracemalloc.start()
        service = LyricsService()
        for index in range(400):
            service.fetch_sync('Fixture ' + str(index), 'Offline artist')
        gc.collect()
        current, peak = tracemalloc.get_traced_memory()
        result = {'label': args.label, 'fixture_tracks': 400, 'lines_per_track': 120,
                  'cache_limit': getattr(service, 'MEMORY_CACHE_LIMIT', None),
                  'retained_entries': len(service._memory_cache),
                  'python_allocated_mib': current / 1048576, 'peak_allocated_mib': peak / 1048576,
                  'scope': 'Python allocations from synthetic lyric loading; excludes browser and native host memory'}
        tracemalloc.stop()
(TEST_ROOT / 'results').mkdir(exist_ok=True)
(TEST_ROOT / 'results' / (args.label + '-cache.json')).write_text(json.dumps(result, indent=2), encoding='utf-8')
print(json.dumps(result, indent=2))
