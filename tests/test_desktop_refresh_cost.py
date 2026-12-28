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


def test_virtual_range_covers_viewport_with_bounded_overscan():
    assert browse._virtual_range(0, 400, 100, 0) == (0, 0)
    assert browse._virtual_range(0, 400, 100, 50, 10, 2) == (0, 6)
    assert browse._virtual_range(1000, 400, 100, 13, 0, 1) == (9, 13)
    assert browse._virtual_range(5000, 400, 100, 13, 0, 2) == (13, 13)
    assert browse._virtual_range(-50, 400, 100, 13, 0, 0) == (0, 4)
    # A single-page list still mounts only its visible rows plus overscan.
    first, last = browse._virtual_range(0, 200, 90, 200, 7, 2)
    assert first == 0 and last == 5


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


class _FakeCanvas:
    def __init__(self, width=600, height=200):
        self.width = width
        self.height = height
        self.top = 0.0
        self.window_h = height
        self.scrollregion = None

    def winfo_exists(self):
        return True

    def winfo_width(self):
        return self.width

    def winfo_height(self):
        return self.height

    def canvasy(self, y):
        return self.top + y

    def itemconfigure(self, _item, **kwargs):
        if 'height' in kwargs:
            self.window_h = kwargs['height']

    def configure(self, **kwargs):
        if 'scrollregion' in kwargs:
            self.scrollregion = kwargs['scrollregion']

    def coords(self, _item, _x, y):
        self.coords_y = y

    def yview_moveto(self, fraction):
        total = self.scrollregion[3] if self.scrollregion else self.window_h
        self.top = fraction * max(0, total - self.height)


class _FakeRow:
    def __init__(self):
        self.placed = None
        self.forgets = 0

    def place_forget(self):
        self.forgets += 1
        self.placed = None


def _virtual_app(monkeypatch):
    monkeypatch.setattr(browse.tk.Frame, 'place',
                        lambda widget, **kwargs: setattr(widget, 'placed', kwargs))
    canvas = _FakeCanvas()
    scroll = SimpleNamespace(_parent_canvas=canvas, _create_window_id=1)
    app = SimpleNamespace(
        _dl_scroll=scroll, _dl_rows={}, _dl_row_pool={},
        _dl_virtual_items=[], _dl_hidden=0, _dl_reset_scroll=False,
        _dl_layout_key=None, _dl_content_h=0, _dl_view_top=0.0,
        _dl_footer_lbl=None, _dl_footer_sig=None, _build_gen=1,
        _is_closing=False, _rebuilding=False)
    built, updated = [], []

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
    for name in ('_dl_scale', '_dl_canvas', '_park_dl_row',
                 '_layout_dl_content', '_sync_dl_footer', '_rebind_dl_row',
                 '_place_dl_row', '_apply_dl_items', '_render_dl_viewport'):
        setattr(app, name, MethodType(getattr(browse.ModernApp, name), app))
    app.built, app.updated, app.canvas = built, updated, canvas
    return app


def _placed_order(app):
    return [url for url, widget in sorted(
        app._dl_rows.items(),
        key=lambda pair: pair[1]['row'].placed['y'])]


def test_virtual_list_mounts_viewport_and_recycles_rows_on_scroll(monkeypatch):
    items = [SimpleNamespace(url=f'u{i}', state='已下載') for i in range(100)]
    app = _virtual_app(monkeypatch)
    browse.ModernApp._apply_dl_items(app, items, 0)
    assert _placed_order(app) == [f'u{i}' for i in range(5)]
    assert app.built == [f'u{i}' for i in range(5)]
    assert app.canvas.scrollregion == (0, 0, 600, 7 + 100 * 90 + 7)
    assert app._dl_rows['u0']['row'].placed == {
        'x': 16, 'y': 7, 'width': 568, 'height': 76}

    # Scrolling to a disjoint window parks old rows and rebinds them instead
    # of building a new widget per item.
    app.canvas.top = 60 * 90
    browse.ModernApp._render_dl_viewport(app)
    mounted = _placed_order(app)
    assert mounted == [f'u{i}' for i in range(57, 65)]
    assert len(app.built) <= 9
    assert set(app._dl_rows).isdisjoint(app._dl_row_pool)

    # Further scrolling reuses the pool; the total number of widgets built is
    # bounded by the viewport window, not the list length.
    app.canvas.top = 90 * 90
    browse.ModernApp._render_dl_viewport(app)
    assert len(app._dl_rows) <= 9
    assert len(app.built) <= 9
    assert app._dl_rows['u90']['row'].placed['y'] == (
        7 + 90 * 90 - 90 * 90)


def test_rebound_pooled_row_clears_caches_before_showing_new_url(monkeypatch):
    old = SimpleNamespace(url='old', state='已下載')
    new = SimpleNamespace(url='new', state='已下載')
    app = _virtual_app(monkeypatch)
    browse.ModernApp._apply_dl_items(app, [old], 0)
    widget = app._dl_rows['old']
    browse.ModernApp._apply_dl_items(app, [new], 0)
    rebound = app._dl_rows['new']
    assert rebound is widget
    assert rebound['bound_url'] == 'new'
    assert rebound['last_state'] is None and rebound['last_name'] is None
    assert rebound['last_detail'] is None and rebound['last_thumbnail'] is None
    assert rebound['last_progress'] == -1
    rebound['thumb_lbl'].configure.assert_called_once_with(image=None, text='')
    assert app.updated[-1] == ('new', 'new')
    assert app.built == ['old']


def test_mounting_a_filtered_tail_scrolls_back_to_a_valid_window(monkeypatch):
    items = [SimpleNamespace(url=f'u{i}', state='已下載') for i in range(100)]
    app = _virtual_app(monkeypatch)
    browse.ModernApp._apply_dl_items(app, items, 0)
    app.canvas.top = 150 * 90  # stale scroll position past the shortened list
    browse.ModernApp._apply_dl_items(app, items[:4], 0)
    assert _placed_order(app) == ['u0', 'u1', 'u2', 'u3']
    assert len(app._dl_rows) == 4
    assert app._dl_rows['u3']['row'].placed['y'] == 7 + 3 * 90 - 174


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
