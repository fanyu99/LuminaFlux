"""Compare baseline and working tree in alternating, isolated real-app runs."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import statistics
import subprocess
import sys
import tarfile

TEST_ROOT = Path(__file__).resolve().parent
REPO_ROOT = TEST_ROOT.parent
SOURCE_FILES = ('main.py', 'backend/lyrics_service.py', 'frontend/app.js', 'frontend/liquid_gl.js', 'frontend/styles.css')


def fingerprint(source_root):
    return {name: hashlib.sha256((source_root / name).read_bytes()).hexdigest() for name in SOURCE_FILES}


def compare_visuals(rounds):
    from PIL import Image, ImageChops
    result = []
    for index in range(1, rounds + 1):
        for mode in ('pill', 'expanded', 'bubble', 'settings'):
            prefix = TEST_ROOT / 'results'
            with Image.open(prefix / f'baseline-{index}-{mode}.png') as original:
                baseline = original.convert('RGBA')
            with Image.open(prefix / f'optimized-{index}-{mode}.png') as original:
                optimized = original.convert('RGBA')
            if baseline.size != optimized.size:
                raise RuntimeError('Screenshot size changed: ' + mode)
            difference = ImageChops.difference(baseline, optimized)
            pixels = difference.tobytes()
            changed = sum(any(pixels[offset:offset + 4]) for offset in range(0, len(pixels), 4))
            result.append({'round': index, 'mode': mode, 'size': baseline.size,
                           'different_pixels': changed, 'total_pixels': baseline.width * baseline.height,
                           'max_channel_difference': max(high for low, high in difference.getextrema())})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=float, default=10)
    parser.add_argument('--rounds', type=int, default=2)
    parser.add_argument('--baseline-ref', default='main')
    parser.add_argument('--optimized-source', type=Path, default=TEST_ROOT / 'optimized' if (TEST_ROOT / 'optimized/main.py').exists() else REPO_ROOT)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error('--rounds must be positive')
    reference = subprocess.check_output(['git', 'rev-parse', args.baseline_ref], cwd=REPO_ROOT, text=True).strip()
    archive = subprocess.check_output(['git', 'archive', reference, 'main.py', 'backend', 'frontend', 'assets'], cwd=REPO_ROOT)
    baseline = TEST_ROOT / 'baseline'
    baseline.mkdir(exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(archive)) as package:
        package.extractall(baseline, filter='data')
    before = fingerprint(args.optimized_source)
    paths = {'baseline': baseline, 'optimized': args.optimized_source}
    reports = {'baseline': [], 'optimized': []}
    for index in range(args.rounds):
        order = ('baseline', 'optimized') if index % 2 == 0 else ('optimized', 'baseline')
        for version in order:
            label = version + '-' + str(index + 1)
            print('RUN ' + label, flush=True)
            subprocess.run([sys.executable, '-B', str(TEST_ROOT / 'measure_app.py'), '--source', str(paths[version]),
                            '--label', label, '--seconds', str(args.seconds)], cwd=REPO_ROOT, check=True)
            if fingerprint(args.optimized_source) != before:
                raise RuntimeError('Source changed during comparison; rerun after edits settle')
            reports[version].append(json.loads((TEST_ROOT / 'results' / (label + '.json')).read_text(encoding='utf-8')))
    comparisons = []
    metrics = ('cpu_percent', 'private_working_set_mean_mib', 'private_commit_mean_mib', 'working_set_mean_mib',
               'frames_per_second', 'frame_p95_ms', 'frame_p99_ms')
    for name in [row['name'] for row in reports['baseline'][0]['scenarios']]:
        comparison = {'scenario': name}
        for version, runs in reports.items():
            rows = [next(row for row in run['scenarios'] if row['name'] == name) for run in runs]
            comparison[version] = {metric: statistics.median(row[metric] for row in rows if row[metric] is not None)
                                   if any(row[metric] is not None for row in rows) else None for metric in metrics}
            comparison[version]['dom_mutations_per_second'] = statistics.median(row['metrics']['mutations'] / row['elapsed_seconds'] for row in rows)
        old_cpu = comparison['baseline']['cpu_percent']
        comparison['cpu_change_percent'] = (comparison['optimized']['cpu_percent'] / old_cpu - 1) * 100 if old_cpu else None
        comparisons.append(comparison)
    visuals = compare_visuals(args.rounds)
    (TEST_ROOT / 'results/visual-comparison.json').write_text(json.dumps(visuals, indent=2), encoding='utf-8')
    result = {'baseline_commit': reference, 'optimized_source': str(args.optimized_source.resolve()),
              'source_sha256': before, 'rounds': args.rounds,
              'seconds_per_scenario': args.seconds, 'comparisons': comparisons, 'visual_comparison': visuals,
              'limitations': ['Offline fixtures replace media and lyrics network calls.',
                              'Working sets include shared pages.',
                              'Short sequential runs include browser cache and allocator variation.',
                              'Native backdrop and subjective smoothness require user visual review.']}
    (TEST_ROOT / 'results/comparison.json').write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
