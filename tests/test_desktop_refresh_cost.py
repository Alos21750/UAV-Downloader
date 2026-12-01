from collections import deque
from random import Random
from threading import Lock
from types import SimpleNamespace
from unittest.mock import Mock
from tkinter import TclError

from uav_downloader.apps import browse, watch


def test_visible_window_keeps_order_across_ties_and_unknown_states():
    rng = Random(76)
    states = [*browse._STATE_PRIORITY, 'unknown']
    items = [SimpleNamespace(state=rng.choice(states), index=i) for i in range(8000)]
    reference = sorted(items, key=lambda item: browse._STATE_PRIORITY.get(item.state, 8))
    for cap in (0, 1, 200, len(items) + 1):
        assert browse._visible_window(iter(items), cap) == reference[:cap]


def test_visible_window_can_stop_after_highest_priority_fills():
    first = [SimpleNamespace(state='下載中') for _ in range(200)]
    def history():
        yield from first
        raise AssertionError('scanned history after the result was final')
    assert browse._visible_window(history(), 200) == first


def test_log_burst_yields_to_ui_and_preserves_scroll_and_order():
    box, timer = Mock(), Mock()
    box.yview.return_value = (0.1, 0.2)
    app = SimpleNamespace(_log_box=box, _log_lock=Lock(), _build_gen=1,
                          _log_queue=deque(map(str, range(1000))),
                          _is_closing=False, _rebuilding=False, after=timer)
    flush = lambda: watch.SmallToolApp._flush_log_queue(app, 1)
    flush()
    box.insert.assert_called_once()
    box.see.assert_not_called()
    assert 0 < len(app._log_queue) < 1000
    assert 0 < timer.call_args.args[0] < 300
    box.yview.return_value = (0.9, 1.0)
    while app._log_queue:
        flush()
    assert ''.join(c.args[1] for c in box.insert.call_args_list).splitlines() == list(map(str, range(1000)))
    box.see.assert_called_with('end')
    assert timer.call_args.args[0] == 300


def test_browser_fill_batches_do_not_refresh_already_rendered_rows():
    items = [SimpleNamespace(url=str(i)) for i in range(browse.MAX_VISIBLE_ROWS)]
    app = Mock(_dl_rows={})
    app._build_dl_row.side_effect = lambda item: {'url': item.url}
    while browse.ModernApp._build_visible_rows(app, items, update_existing=False):
        pass
    assert app._build_dl_row.call_count == len(items)
    app._update_dl_row.assert_not_called()
    assert not browse.ModernApp._build_visible_rows(app, items)
    assert app._update_dl_row.call_count == len(items)


def test_log_batch_survives_widget_error_and_concurrent_append():
    queue = deque(['a', 'b'])
    box = Mock()
    box.yview.return_value = (0.9, 1.0)
    app = SimpleNamespace(_log_box=box, _log_lock=Lock(), _build_gen=1,
                          _log_queue=queue, _is_closing=False,
                          _rebuilding=False, after=Mock())
    def rebuilding(*_):
        queue.append('c')
        raise TclError('invalid widget')
    box.insert.side_effect = rebuilding
    watch.SmallToolApp._flush_log_queue(app, 1)
    assert list(queue) == ['a', 'b', 'c']
    box.insert.side_effect = None
    box.see.side_effect = TclError('widget unavailable after insertion')
    watch.SmallToolApp._flush_log_queue(app, 1)
    box.insert.assert_called_with('end', 'a\nb\nc\n')
    assert not queue  # Already inserted; do not repeat after a scroll error.


def test_unchanged_watcher_progress_skips_redraw_but_polls_and_rebuilds():
    app = Mock(_is_closing=False, _build_gen=2, _rebuilding=False)
    app._worker.get_progress.return_value = app._worker.get_scan_state.return_value = None
    refresh = watch.SmallToolApp._refresh_progress
    refresh(app, 2)
    refresh(app, 2)
    assert app._prog_bar.set.call_count == 1
    assert app.after.call_count == app._sync_worker_controls.call_count == 2
    app._worker.get_progress.return_value = (1, 2, 1024, 'sample')
    refresh(app, 2)
    app._prog_bar.set.assert_called_with(0.5)
    app._build_gen = 3
    refresh(app, 3)
    assert app._prog_bar.set.call_count == 3
