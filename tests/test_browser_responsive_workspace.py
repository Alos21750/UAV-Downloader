"""Real Tk geometry, with no network, persistent settings, or visible windows."""
import os
from pathlib import Path
import subprocess
import sys
import tkinter as tk
from unittest.mock import Mock

import pytest

ctk = pytest.importorskip("customtkinter")
from uav_downloader.apps.browse import ModernApp, T


def _browse_geometry():
    root = ctk.CTk()
    root.withdraw()
    try:
        root.overrideredirect(True)
        root.attributes("-alpha", 0)
        root.geometry("980x680+4000+3000")
        tab = ctk.CTkFrame(root)
        tab.pack(fill="both", expand=True)
        app = Mock(_site_key="Hanime1", _tab_frames={"browse": tab})
        app._sync_hanime_filter_button_visibility.side_effect = (
            lambda: ModernApp._sync_hanime_filter_button_visibility(app))
        ModernApp._build_browse_tab(app)
        root.deiconify()
        root.update_idletasks()
        app._search_var.set("saved query")
        for width, compact in [(980, True), (1440, False), (980, True)]:
            root.geometry(f"{width}x680+4000+3000")
            root.update()
            search, sites = app._search_entry, app._site_menu
            assert app._hanime_filter_btn.winfo_viewable()
            assert search.winfo_viewable()
            assert search.winfo_width() >= 240
            assert (search.winfo_rooty() >= sites.winfo_rooty() + sites.winfo_height()) == compact
            assert app._page_lbl.winfo_viewable() and app._grid_scroll.master.winfo_height() > 200
        app._site_key = "MissAV"
        app._sync_hanime_filter_button_visibility()
        root.update_idletasks()
        assert not app._hanime_filter_btn.winfo_viewable()
        app._site_key = "Hanime1"
        app._sync_hanime_filter_button_visibility()
        root.update_idletasks()
        assert app._hanime_filter_btn.winfo_viewable()
        assert app._search_var.get() == "saved query"
    finally:
        root.destroy()


def _submit_controls():
    root = ctk.CTk()
    root.withdraw()
    try:
        app = Mock(_dest="download", _url_input="", _dl_filter="all", _dl_query="saved",
                   _speed_mbps=2.5, _tab_frames={"download": root})
        app._speed_label.return_value = "2.5 MB/s"
        ModernApp._build_download_tab(app)
        def widgets(parent):
            for child in parent.winfo_children():
                yield child
                yield from widgets(child)
        controls = list(widgets(root))
        entry = next(w for w in controls if isinstance(w, ctk.CTkEntry)
                     and w.cget("textvariable") is app._dl_url_var)
        submit = next(w for w in controls if isinstance(w, ctk.CTkButton)
                      and w.cget("text") == T("download_btn"))
        assert entry.master is submit.master
        assert entry._entry.bind("<Return>")
        assert app._dl_search_entry.get() == "saved"
        assert app._dl_search_entry._entry.bind("<Escape>")
        app._dl_search_var.set("updated")
        app._on_queue_search.assert_called_once()
        submit.invoke()
        app._download_url.assert_called_once_with()
    finally:
        root.destroy()


def _watcher_log_scroll():
    from collections import deque
    from threading import Lock
    from types import SimpleNamespace
    from uav_downloader.apps.watch import SmallToolApp

    root = ctk.CTk()
    root.withdraw()
    try:
        root.overrideredirect(True)
        root.attributes("-alpha", 0)
        root.geometry("560x240+4000+3000")
        box = ctk.CTkTextbox(root)
        box.pack(fill="both", expand=True)
        root.deiconify()
        root.update_idletasks()
        box.insert("end", "".join(f"{i}\n" for i in range(300)))
        box.yview_moveto(0.25)
        root.update_idletasks()
        app = SimpleNamespace(_log_box=box, _log_lock=Lock(), _build_gen=1,
                              _log_queue=deque(["reading history"]),
                              _is_closing=False, _rebuilding=False, after=Mock())
        top = box.index("@0,0")
        SmallToolApp._flush_log_queue(app, 1)
        root.update_idletasks()
        assert box.index("@0,0") == top
        box.see("end")
        root.update_idletasks()
        app._log_queue.extend(["latest"] * 50)
        SmallToolApp._flush_log_queue(app, 1)
        root.update_idletasks()
        assert box.yview()[1] == 1.0
        assert box.get("1.0", "end").count("latest\n") == 50
        assert box.cget("state") == "disabled"
    finally:
        root.destroy()


def _download_row_recycle():
    from types import SimpleNamespace
    from uav_downloader.apps import browse

    root = ctk.CTk()
    root.withdraw()
    try:
        scroll = ctk.CTkFrame(root)
        clicked = []
        app = SimpleNamespace(
            _dl_scroll=scroll, _build_gen=1, _is_closing=False,
            _dlmgr=SimpleNamespace(remove_item=lambda url: clicked.append(('remove', url))),
            _open_item_folder=lambda url: clicked.append(('folder', url)),
            _handle_download_action=lambda url: clicked.append(('action', url)),
            _export_partial=lambda url: clicked.append(('partial', url)),
            _copy_job_diagnostics=lambda url: clicked.append(('copy', url)),
            _load_download_thumb_async=lambda *args, **kwargs: None)
        app._build_dl_row = browse.ModernApp._build_dl_row.__get__(app)
        app._update_dl_row = browse.ModernApp._update_dl_row.__get__(app)
        app._rebind_dl_row = browse.ModernApp._rebind_dl_row.__get__(app)
        app._STATE_COLORS = browse.ModernApp._STATE_COLORS
        app._STATE_BACKGROUNDS = browse.ModernApp._STATE_BACKGROUNDS
        old = browse.DownloadItem('https://missav.ai/en/mdhk-0001/', 'Old title',
                                  '未完成', 'downloads', job_id='job-old')
        new = browse.DownloadItem('https://missav.ai/en/mdhk-0002/', 'New title',
                                  '已暫停', 'downloads', job_id='job-new')
        widgets = app._build_dl_row(old)
        widgets['row'].pack(fill='x', padx=16, pady=7)
        root.update_idletasks()
        widgets['retry_btn'].invoke()
        assert clicked[-1] == ('action', old.url)
        assert widgets['name_lbl'].cget('text') == 'Old title'

        # The same widget handles must act on the new job after recycling.
        app._rebind_dl_row(widgets, new)
        app._update_dl_row(widgets, new)
        root.update_idletasks()
        assert widgets['bound_url'] == new.url and widgets['last_state'] == '已暫停'
        assert widgets['name_lbl'].cget('text') == 'New title'
        widgets['retry_btn'].invoke()
        assert clicked[-1] == ('action', new.url)
        widgets['_before_remove'].invoke()
        assert clicked[-1] == ('remove', new.url)
        widgets['partial_btn'].invoke()
        assert clicked[-1] == ('partial', new.url)
        widgets['folder_btn'].invoke()
        assert clicked[-1] == ('folder', new.url)
    finally:
        root.destroy()


def _download_virtual_scroll():
    from types import MethodType, SimpleNamespace
    from uav_downloader.apps import browse

    root = ctk.CTk()
    root.overrideredirect(True)
    root.attributes("-alpha", 0)
    root.geometry("900x600+4000+3000")
    root.deiconify()
    try:
        scroll = browse.ScrollableFrame(root, fg_color=browse.BG_DARK,
                                        corner_radius=0)
        scroll.pack(fill="both", expand=True)
        root.update()
        clicked = []
        app = SimpleNamespace(
            _dl_scroll=scroll, _dl_rows={}, _dl_row_pool={},
            _dl_virtual_items=[], _dl_hidden=0, _dl_reset_scroll=False,
            _dl_layout_key=None, _dl_window_h=0, _dl_footer_lbl=None,
            _dl_footer_sig=None, _dl_scroll_flush_id=None, _dl_sb_pending=None,
            _build_gen=1, _is_closing=False, _rebuilding=False,
            after_idle=root.after_idle, after=root.after,
            after_cancel=root.after_cancel,
            _dlmgr=SimpleNamespace(
                remove_item=lambda url: clicked.append(('remove', url))),
            _open_item_folder=lambda url: clicked.append(('folder', url)),
            _handle_download_action=lambda url: clicked.append(('action', url)),
            _export_partial=lambda url: clicked.append(('partial', url)),
            _copy_job_diagnostics=lambda url: clicked.append(('copy', url)),
            _load_download_thumb_async=lambda *args, **kwargs: None)
        app._STATE_COLORS = browse.ModernApp._STATE_COLORS
        app._STATE_BACKGROUNDS = browse.ModernApp._STATE_BACKGROUNDS
        for name in ('_dl_scale', '_dl_canvas', '_bind_dl_scroll',
                     '_on_dl_frame_configure', '_on_dl_viewport_configure',
                     '_schedule_dl_flush',
                     '_on_dl_scroll', '_flush_dl_scroll', '_park_dl_row',
                     '_sync_dl_footer', '_layout_dl_content', '_rebind_dl_row',
                     '_place_dl_row', '_apply_dl_items', '_render_dl_viewport',
                     '_build_dl_row', '_update_dl_row'):
            setattr(app, name, MethodType(getattr(browse.ModernApp, name), app))
        built = []
        orig_build = app._build_dl_row

        def build_row(item):
            built.append(item.url)
            return orig_build(item)

        app._build_dl_row = build_row
        canvas = scroll._parent_canvas
        canvas.configure(yscrollcommand=app._on_dl_scroll)
        canvas.bind('<Configure>', app._on_dl_viewport_configure, add='+')
        scroll.bind('<Configure>', app._on_dl_frame_configure)
        items = [browse.DownloadItem(
            f'https://missav.ai/en/mdhk-{i:04d}/', f'Title {i}',
            '未完成' if i == 119 else '已下載', 'downloads', job_id=f'job-{i}')
            for i in range(120)]
        browse.ModernApp._apply_dl_items(app, items, 0)
        root.update()
        assert 0 < len(app._dl_rows) < 15
        assert len(built) <= 12
        mounted = sorted(app._dl_rows.values(),
                         key=lambda widget: widget['row'].winfo_y())
        assert mounted[0]['bound_url'] == items[0].url
        assert mounted[0]['row'].winfo_width() > 300

        # Scrolling a long virtual list only swaps the rows in the viewport.
        canvas.yview_moveto(1.0)
        root.update()
        root.update_idletasks()
        mounted = sorted(app._dl_rows.values(),
                         key=lambda widget: widget['row'].winfo_y())
        assert mounted[-1]['bound_url'] == items[-1].url
        assert len(app._dl_rows) < 15
        assert len(built) <= 12

        # A recycled tail row must act on the job currently shown in it.
        last = mounted[-1]
        assert last['retry_visible']
        last['retry_btn'].invoke()
        assert clicked[-1] == ('action', items[-1].url)

        # Jumping back to the top renders the head rows again with the same
        # bounded set of widgets.
        canvas.yview_moveto(0.0)
        root.update()
        mounted = sorted(app._dl_rows.values(),
                         key=lambda widget: widget['row'].winfo_y())
        assert mounted[0]['bound_url'] == items[0].url
        assert len(app._dl_rows) < 15
        assert len(built) <= 12
    finally:
        root.destroy()


_SCENARIOS = {"browse_geometry": _browse_geometry, "submit_controls": _submit_controls,
              "watcher_log_scroll": _watcher_log_scroll,
              "download_row_recycle": _download_row_recycle,
              "download_virtual_scroll": _download_virtual_scroll}


@pytest.mark.parametrize("scenario", _SCENARIOS)
def test_offline_browser_workspace(scenario):
    # Tk finalizers must not leak into unrelated multithreaded transport tests.
    src = str(Path(__file__).resolve().parents[1] / "src")
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [src, env.get("PYTHONPATH")]))
    result = subprocess.run([sys.executable, __file__, scenario], env=env,
                            capture_output=True, text=True, errors="replace", timeout=30)
    if result.returncode == 77:
        pytest.skip(result.stderr.strip())
    assert result.returncode == 0, result.stderr


if __name__ == "__main__":
    try:
        _SCENARIOS[sys.argv[1]]()
    except tk.TclError as exc:
        if "display" not in str(exc).lower():
            raise
        print(f"Tk display unavailable: {exc}", file=sys.stderr)
        sys.exit(77)
