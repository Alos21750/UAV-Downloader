"""Offline microbenchmark: python scripts/bench_queue_refresh.py (app deps required).

Times Browser visible-window selection and NAS queue snapshot copies, not
downloads, full GUI refresh, disk I/O, or ASR.
"""
from pathlib import Path
from statistics import median
import copy
import sys
from timeit import repeat
import tracemalloc
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from uav_downloader.apps.browse import MAX_VISIBLE_ROWS, _STATE_PRIORITY, _visible_window
from uav_downloader.web.queue import QueueManager


def previous(items, cap):
    ordered = sorted(enumerate(items),
                     key=lambda pair: (_STATE_PRIORITY.get(pair[1].state, 8), pair[0]))
    return [item for _, item in ordered[:cap]]


def measure(run):
    ms = median(repeat(run, number=10, repeat=7)) * 100
    tracemalloc.start()
    try:
        run()
        peak = tracemalloc.get_traced_memory()[1] / 1024
    finally:
        tracemalloc.stop()
    return f'{ms:.3f} ms / {peak:.0f} KiB'


if __name__ == '__main__':
    for n in (50, 2_000, 20_000):
        items = [SimpleNamespace(state='已下載' if i % 11 else '未完成') for i in range(n)]
        items[-1].state = '下載中'  # Must reach the end to find this active row.
        assert _visible_window(items, MAX_VISIBLE_ROWS) == previous(items, MAX_VISIBLE_ROWS)
        old = measure(lambda: previous(items, MAX_VISIBLE_ROWS))
        new = measure(lambda: _visible_window(items, MAX_VISIBLE_ROWS))
        print(f'Browser {n:>6} rows | v3.8.7 {old} | updated {new}')
    jobs = [QueueManager._new_job({'url': f'https://example.invalid/{i}',
                                   'resolution': 'highest', 'max_workers': 4,
                                   'speed_limit_mib': 0.0}, identity=str(i))
            for i in range(1000)]
    assert QueueManager._client_rows(jobs) == copy.deepcopy(jobs)
    print(f'NAS 1000 jobs | v3.8.7 {measure(lambda: copy.deepcopy(jobs))}'
          f' | updated {measure(lambda: QueueManager._client_rows(jobs))}')
