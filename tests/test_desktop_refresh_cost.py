from collections import deque
from random import Random
from threading import Lock
from types import MethodType, SimpleNamespace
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


class _FakeRow:
    def __init__(self):
        self.calls = []
        self.manager = ''

    def pack(self, **kwargs):
        self.calls.append(kwargs)
        self.manager = 'pack'

    def pack_forget(self):
        self.calls.append('forget')
        self.manager = ''

    def winfo_manager(self):
        return self.manager

    def destroy(self):
        raise AssertionError('download rows must be parked, not destroyed')


def _row_test_app(updated):
    app = SimpleNamespace(
        _dl_rows={}, _dl_row_pool={}, _dl_reorder=False,
        _dl_footer_lbl=None, _build_gen=1, _is_closing=False)
    built = []

    def build(item):
        built.append(item.url)
        return {
            'row': _FakeRow(), 'bound_url': item.url, 'thumb_lbl': Mock(),
            'last_state': 'x', 'last_name': 'x', 'last_detail': 'x',
            'last_speed': 'x', 'last_retry_action': 'pause',
            'last_thumbnail': 'x', 'last_progress': 50,
        }

    app._build_dl_row = build
    app._update_dl_row = lambda widget, item: updated.append(
        (widget['bound_url'], item.url))
    app._rebind_dl_row = MethodType(browse.ModernApp._rebind_dl_row, app)
    app._next_packed_row = MethodType(browse.ModernApp._next_packed_row, app)
    app._dl_pack_anchor = MethodType(browse.ModernApp._dl_pack_anchor, app)
    app.built = built
    return app


def test_filter_change_parks_rows_and_reuses_them_in_order():
    items = [SimpleNamespace(url=f'https://missav.ai/en/mdhk-000{i}/')
             for i in range(4)]
    updated = []
    app = _row_test_app(updated)
    browse.ModernApp._sync_dl_rows(app, items[:3])
    while browse.ModernApp._build_visible_rows(app, items[:3]):
        pass
    assert app.built == [item.url for item in items[:3]]
    rows = {url: widget['row'] for url, widget in app._dl_rows.items()}

    # Filtering out A and B hides them into the pool instead of destroying.
    app._dl_reorder = True
    browse.ModernApp._sync_dl_rows(app, items[2:3])
    assert set(app._dl_rows) == {items[2].url}
    assert set(app._dl_row_pool) == {items[0].url, items[1].url}
    assert rows[items[0].url].calls.count('forget') == 1
    assert rows[items[2].url].calls.count('forget') == 1
    assert rows[items[2].url].winfo_manager() == 'pack'

    # Restoring the full list reuses the parked widgets, in visible order.
    app._dl_reorder = True
    browse.ModernApp._sync_dl_rows(app, items)
    assert not browse.ModernApp._build_visible_rows(app, items)
    assert app.built == [item.url for item in items]
    assert app._dl_rows[items[0].url]['row'] is rows[items[0].url]
    assert app._dl_rows[items[1].url]['row'] is rows[items[1].url]
    assert rows[items[0].url].calls[-1]['before'] is rows[items[2].url]
    assert rows[items[1].url].calls[-1]['before'] is rows[items[2].url]


def test_rebound_pooled_row_clears_caches_before_showing_new_url():
    old = SimpleNamespace(url='https://missav.ai/en/old-0001/')
    new = SimpleNamespace(url='https://missav.ai/en/new-0002/')
    updated = []
    app = _row_test_app(updated)
    browse.ModernApp._sync_dl_rows(app, [old])
    assert not browse.ModernApp._build_visible_rows(app, [old])
    widget = app._dl_rows[old.url]
    browse.ModernApp._sync_dl_rows(app, [])
    assert app._dl_row_pool[old.url] is widget

    assert not browse.ModernApp._build_visible_rows(app, [new])
    rebound = app._dl_rows[new.url]
    assert rebound is widget
    assert rebound['bound_url'] == new.url
    assert rebound['last_state'] is None and rebound['last_name'] is None
    assert rebound['last_detail'] is None and rebound['last_thumbnail'] is None
    assert rebound['last_progress'] == -1
    rebound['thumb_lbl'].configure.assert_called_once_with(image=None, text='')
    assert updated[-1] == (new.url, new.url)


def test_late_thumbnail_is_not_applied_to_a_rebound_row(monkeypatch):
    from types import MethodType
    callbacks = []
    image = object()
    monkeypatch.setattr(browse, '_fetch_thumbnail', lambda url, site: image)
    monkeypatch.setattr(browse.ctk, 'CTkImage', lambda **kwargs: 'ctk-image')
    app = SimpleNamespace(
        _is_closing=False, _build_gen=1,
        _ui=lambda fn, gen=None: callbacks.append(fn),
        _thumb_executor=SimpleNamespace(submit=lambda fn: fn()))
    row = {'bound_url': 'https://missav.ai/en/new-0002/'}
    label = Mock()
    label.winfo_exists.return_value = True
    load = MethodType(browse.ModernApp._load_download_thumb_async, app)
    load('https://missav.ai/en/old-0001-thumb.jpg', label, 1, 'MissAV',
         owner=row, bound_url='https://missav.ai/en/old-0001/')
    assert len(callbacks) == 1
    callbacks[0]()
    label.configure.assert_not_called()

    row['bound_url'] = 'https://missav.ai/en/old-0001/'
    load('https://missav.ai/en/old-0001-thumb.jpg', label, 1, 'MissAV',
         owner=row, bound_url='https://missav.ai/en/old-0001/')
    callbacks[-1]()
    label.configure.assert_called_once_with(image='ctk-image', text='')
