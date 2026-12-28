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


def _scrollbar_drag_coalescing():
    import time
    from uav_downloader.apps import browse

    root = ctk.CTk()
    root.overrideredirect(True)
    root.attributes("-alpha", 0)
    root.geometry("700x480+4000+3000")
    root.deiconify()
    try:
        scroll = browse.ScrollableFrame(root, width=500, height=300)
        scroll.pack(fill="both", expand=True)
        for i in range(80):
            ctk.CTkLabel(scroll, text=f"row {i}").pack(fill="x", pady=6)
        root.update()
        canvas = scroll._parent_canvas
        inner = scroll._scrollbar._canvas
        bw, bh = inner.winfo_width(), inner.winfo_height()
        assert canvas.yview()[1] < 1.0

        # Drag the scrollbar thumb quickly: the thumb moves, but content
        # scrolling waits for a short pause instead of moving on every motion.
        inner.event_generate('<Button-1>', x=bw // 2, y=10)
        root.update()
        for y in range(20, int(bh * 0.45), 20):
            inner.event_generate('<B1-Motion>', x=bw // 2, y=y)
        assert canvas.yview()[0] == 0.0

        # Once the drag pauses, the pending position is applied while the
        # button is still held.
        deadline = time.monotonic() + 0.30
        while time.monotonic() < deadline:
            root.update()
            time.sleep(0.01)
        assert canvas.yview()[0] > 0.05

        # Releasing applies the latest drag position immediately.
        for y in range(int(bh * 0.45), int(bh * 0.85), 20):
            inner.event_generate('<B1-Motion>', x=bw // 2, y=y)
        inner.event_generate('<ButtonRelease-1>', x=bw // 2, y=int(bh * 0.85))
        root.update()
        root.update_idletasks()
        assert canvas.yview()[0] > 0.45
    finally:
        root.destroy()


_SCENARIOS = {"browse_geometry": _browse_geometry, "submit_controls": _submit_controls,
              "watcher_log_scroll": _watcher_log_scroll,
              "scrollbar_drag_coalescing": _scrollbar_drag_coalescing}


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
