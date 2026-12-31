from types import SimpleNamespace

from uav_downloader.apps.browse import ModernApp
from uav_downloader.i18n.locales import T


def _pager_app(*, page=2, last=1, has_next=True, videos=True):
    status = []
    page_labels = []
    app = SimpleNamespace(
        _is_closing=False, _page_req=1, _build_gen=1,
        _page=page, _last_loaded_page=last, _has_next=has_next,
        _videos=[{'url': 'https://jable.tv/videos/a/'}] if videos else [],
        _browse_blocked=False, _browse_empty_message='',
        _page_lbl=SimpleNamespace(configure=lambda **kw: page_labels.append(kw.get('text'))),
        _status_lbl=SimpleNamespace(configure=lambda **kw: status.append(kw.get('text'))),
        _refresh_grid=lambda: None,
    )
    return app, status, page_labels


def test_next_page_error_keeps_previous_page_and_next_enabled():
    app, status, labels = _pager_app()
    ModernApp._apply_page(app, 1, [], 2, error='JableTV: Network/proxy failed')
    assert app._page == 1
    assert app._last_loaded_page == 1
    assert app._has_next is True
    assert len(app._videos) == 1
    assert labels[-1] == T('page_n', n=1)
    assert 'Network/proxy failed' in status[-1]


def test_next_page_blocked_keeps_previous_cards():
    app, status, labels = _pager_app()
    videos = app._videos
    ModernApp._apply_page(app, 1, [], 2, blocked=True)
    assert app._page == 1
    assert app._videos is videos
    assert app._has_next is True
    assert labels[-1] == T('page_n', n=1)
    assert status[-1] == T('mirrors_blocked')


def test_empty_next_page_reports_last_page_and_disables_next():
    app, status, labels = _pager_app()
    ModernApp._apply_page(app, 1, [], 2)
    assert app._page == 1
    assert app._has_next is False
    assert labels[-1] == T('page_n', n=1)
    assert status[-1] == T('no_more_pages')


def test_goto_page_past_end_does_not_start_a_fetch():
    app, status, _labels = _pager_app(page=1, has_next=False)
    app._load_page = lambda: (_ for _ in ()).throw(AssertionError('should not fetch'))
    ModernApp._goto_page(app, 2)
    assert app._page == 1
    assert status[-1] == T('no_more_pages')
