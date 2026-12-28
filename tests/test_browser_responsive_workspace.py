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


_SCENARIOS = {"browse_geometry": _browse_geometry, "submit_controls": _submit_controls,
              "watcher_log_scroll": _watcher_log_scroll,
              "download_row_recycle": _download_row_recycle}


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
