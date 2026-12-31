"""Real-Tk scenario for the ttk.Treeview download list prototype.

Runs in a subprocess and exits 77 when no display is available, mirroring
tests/test_browser_responsive_workspace.py.
"""
import os
from pathlib import Path
import subprocess
import sys
import tkinter as tk
from tkinter import ttk


def _treeview_list():
    from PIL import Image
    from uav_downloader.ui import appearance
    from uav_downloader.ui.download_list import DownloadListView

    root = tk.Tk()
    root.withdraw()
    root.overrideredirect(True)
    root.attributes("-alpha", 0)
    root.geometry("1200x700+0+0")
    actions, thumbs = [], []
    view = DownloadListView(
        root,
        row_formatter=lambda row: row,
        on_action=lambda action, url: actions.append((action, url)),
        on_thumbnail=lambda url, thumb, site: thumbs.append((url, thumb, site)),
        state_colors={'下載中': ('#C83E4B', '#F0525D'),
                      '已下載': ('#2F7D4E', '#4FBA78')})
    view.pack(fill='both', expand=True)
    root.deiconify()
    root.update()

    def row(i, state='下載中', progress='42%'):
        return {
            'url': f'https://example.invalid/{i}',
            'values': (state, f'title{i}', 'detail', progress, '1.2 MB/s',
                       '↻ 暫停', '匯出', '▣', '✕'),
            'state': state,
            'thumbnail': f'https://img/{i}' if i == 0 else '',
            'site': 'MissAV',
        }

    tree = view._tree
    # Progress and speed headers used to be right/left aligned against the
    # same column boundary, which made them overlap visually in every width.
    assert tree.column('progress')['anchor'] == 'center'
    assert tree.column('speed')['anchor'] == 'center'
    rows = [row(i) for i in range(3)]
    view.sync(rows, hidden=5)
    root.update()
    assert list(tree.get_children()) == [r['url'] for r in rows]
    assert tuple(tree.item(rows[0]['url'], 'values'))[0] == '下載中'
    assert view._footer.winfo_ismapped()
    assert thumbs == [(rows[0]['url'], 'https://img/0', 'MissAV')]

    from uav_downloader.ui.settings_view import _px
    view.set_thumbnail(rows[0]['url'], Image.new('RGB', (160, 90), 'red'))
    assert rows[0]['url'] in view._photos
    assert view._photos[rows[0]['url']].width() == _px(view, 80)
    assert view._photos[rows[0]['url']].height() == _px(view, 45)
    assert int(ttk.Style(root).lookup('DL.Treeview', 'rowheight')) == _px(view, 76)

    # One changed progress cell is written back in place.
    rows[1] = row(1, progress='55%')
    view.sync(rows, hidden=5)
    assert tuple(tree.item(rows[1]['url'], 'values'))[3] == '55%'

    # Clicking the retry cell triggers the row action for that URL.
    bbox = tree.bbox(rows[0]['url'], 'retry')
    assert bbox, 'retry cell is not visible'
    x, y, w, h = bbox
    tree.event_generate('<Button-1>', x=x + w // 2, y=y + h // 2)
    root.update()
    assert actions == [('retry', rows[0]['url'])], actions

    # Reordering rows (e.g. a job changes state and moves between priority
    # buckets) must keep an already-loaded thumbnail instead of silently
    # dropping it when the Treeview rows are re-inserted.
    rows = [rows[1], rows[0]]
    view.sync(rows, hidden=0)
    root.update()
    assert list(tree.get_children()) == [r['url'] for r in rows]
    assert view._tree.item(rows[1]['url'], 'image'), 'thumbnail lost on reorder'
    assert len(thumbs) == 1, 'thumbnail should not be requested twice'

    # Filter change (different order / subset) rebuilds rows natively.
    rows = [rows[1]]
    view.sync(rows, hidden=0)
    root.update()
    assert list(tree.get_children()) == [r['url'] for r in rows]
    assert not view._footer.winfo_ismapped()

    # Empty state label shows above the (empty) tree.
    view.sync([], hidden=0, empty_text='No downloads yet')
    root.update()
    assert list(tree.get_children()) == []
    assert view._empty.winfo_ismapped()

    # Appearance mode changes re-theme the native Treeview, headings,
    # scrollbar and labels instead of leaving a dark block in light mode.
    from uav_downloader.i18n.locales import T
    from uav_downloader.ui.theme import (
        BG_CARD, BG_CARD_HOVER, BG_DARK, BG_SECTION, BORDER_HOVER, TEXT_PRI,
        color_for_mode,
    )
    original = appearance.get_theme_mode()
    try:
        for target, mode in (("Light", "light"), ("Dark", "dark")):
            appearance.set_appearance_mode(target)
            for _ in range(4):
                root.update_idletasks()
                root.update()
            style = ttk.Style(root)
            assert view.cget('bg') == color_for_mode(BG_DARK, mode)
            assert view._footer.cget('bg') == color_for_mode(BG_DARK, mode)
            assert view._empty.cget('bg') == color_for_mode(BG_DARK, mode)
            assert style.lookup('DL.Treeview', 'background') == color_for_mode(BG_DARK, mode)
            assert style.lookup('DL.Treeview.Heading', 'background') == color_for_mode(BG_SECTION, mode)
            hover = [v for state, v in style.map('DL.Treeview.Heading', 'background')
                     if 'active' in str(state) or 'pressed' in str(state)]
            assert hover and all(v == color_for_mode(BG_CARD_HOVER, mode) for v in hover), hover
            # The row context menu follows the active palette instead of
            # popping up as a white default Tk menu in dark mode.
            menu = view._build_context_menu('https://example.invalid/0')
            try:
                assert str(menu.cget('bg')) == color_for_mode(BG_CARD, mode)
                assert str(menu.cget('fg')) == color_for_mode(TEXT_PRI, mode)
                assert str(menu.cget('activebackground')) == color_for_mode(BG_CARD_HOVER, mode)
                assert str(menu.cget('activeforeground')) == color_for_mode(TEXT_PRI, mode)
                assert menu.entrycget(0, 'label') == T('dl_menu_default')
            finally:
                menu.destroy()
            # The ttk scrollbar must scale with the rest of the native Tk
            # controls and use the themed hover/pressed thumb colour.
            assert int(float(style.lookup('DL.Vertical.TScrollbar', 'width'))) == _px(view, 14)
            thumb_hover = [v for state, v in style.map('DL.Vertical.TScrollbar', 'background')
                           if 'active' in str(state) or 'pressed' in str(state)]
            assert thumb_hover and all(
                v == color_for_mode(BORDER_HOVER, mode) for v in thumb_hover), thumb_hover
    finally:
        appearance.set_appearance_mode(original)
        root.update_idletasks()
    root.destroy()


if __name__ == '__main__':
    try:
        _treeview_list()
    except tk.TclError as exc:
        if 'display' not in str(exc).lower():
            raise
        print(f'Tk display unavailable: {exc}', file=sys.stderr)
        sys.exit(77)


def test_download_list_view_real_tk():
    src = str(Path(__file__).resolve().parents[1] / 'src')
    env = os.environ.copy()
    env['PYTHONPATH'] = os.pathsep.join(filter(None, [src, env.get('PYTHONPATH')]))
    result = subprocess.run([sys.executable, __file__], env=env,
                            capture_output=True, text=True, errors='replace',
                            timeout=60)
    if result.returncode == 77:
        import pytest
        pytest.skip(result.stderr.strip())
    assert result.returncode == 0, result.stderr