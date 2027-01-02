"""Real-Tk checks for the native-Tk browse view kit.

Runs in a subprocess and exits 77 when no display is available, mirroring
tests/test_settings_view.py.
"""
import os
from pathlib import Path
import subprocess
import sys
import tkinter as tk


def _browse_view_scenario():
    from uav_downloader.i18n.locales import T
    from uav_downloader.ui import appearance
    from uav_downloader.ui import browse_view as bv
    from uav_downloader.ui import settings_view as sv
    from uav_downloader.ui.theme import ACCENT_DIM, BG_CARD, BG_DARK

    root = tk.Tk()
    root.withdraw()
    root.overrideredirect(True)
    root.attributes("-alpha", 0)
    root.geometry("1280x760+0+0")
    tab = tk.Frame(root)
    tab.pack(fill="both", expand=True)
    calls = []
    view = bv.BrowseView(
        tab,
        site_key="JableTV",
        site_values=["JableTV", "MissAV", "SupJav", "Hanime1", "Huangguo"],
        on_site_change=lambda v: calls.append(("site", v)),
        on_cat_change=lambda v: calls.append(("cat", v)),
        on_search=lambda: calls.append("search"),
        on_open_hanime_filters=lambda: calls.append("hanime"),
        on_download_selected=lambda: calls.append("dl_sel"),
        on_add_to_queue=lambda: calls.append("queue"),
        on_select_all_results=lambda: calls.append("all_results"),
        on_select_all_on_page=lambda: calls.append("all_page"),
        on_clear_selection=lambda: calls.append("clear"),
        on_first_page=lambda: calls.append("first"),
        on_prev_page=lambda: calls.append("prev"),
        on_next_page=lambda: calls.append("next"),
        on_jump_to_page=lambda: calls.append("jump"),
    )
    view.pack(fill="both", expand=True)
    root.deiconify()
    root.update_idletasks(); root.update()

    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)

    widgets = list(walk(view))
    assert not any(type(w).__module__.startswith("customtkinter")
                   for w in widgets)
    assert isinstance(view.site_menu, bv.FlatSegmented)
    assert isinstance(view.grid_scroll, bv.NativeScrollArea)
    assert isinstance(view.sidebar, bv.NativeScrollArea)

    # Site segmented control switches variable + invokes callback.
    x = view.site_menu._widths[0] + 4
    view.site_menu.event_generate("<Button-1>", x=x, y=10)
    root.update()
    assert view.site_var.get() == "MissAV", view.site_var.get()
    assert calls[-1] == ("site", "MissAV"), calls

    # Updating segmented values re-measures segments and the canvas request.
    site_values = ["JableTV", "MissAV", "SupJav", "Hanime1", "Huangguo"]
    view.site_menu.configure(values=["A", "A much longer site label"])
    root.update_idletasks(); root.update()
    assert len(view.site_menu._widths) == 2
    assert int(float(view.site_menu.cget("width"))) == view.site_menu._total
    assert view.site_menu._total == sum(view.site_menu._widths)
    view.site_menu.configure(values=site_values)
    root.update_idletasks(); root.update()

    # Category dropdown choose path (as refreshed by _update_cat_menu).
    view.cat_menu.configure(values=["Latest", "HD"])
    view.cat_menu._choose("HD")
    root.update()
    assert calls[-1] == ("cat", "HD"), calls

    # Search Return + button.
    view.search_var.set("hello")
    view.search_entry.focus_force(); root.update()
    view.search_entry.event_generate("<Return>")
    root.update()
    assert calls[-1] == "search", calls

    # Page jump Return.
    view.page_jump_var.set("5")
    entries = [w for w in walk(view) if isinstance(w, sv.FlatEntry)]
    jump = next(e for e in entries if e._var is view.page_jump_var)
    jump.focus_force(); root.update()
    jump.event_generate("<Return>")
    root.update()
    assert calls[-1] == "jump", calls

    buttons = [w for w in walk(view) if isinstance(w, sv.CanvasButton)]
    for text, expected in ((T("next_page"), "next"), (T("first_page"), "first"),
                           (T("download_selected"), "dl_sel")):
        btn = next(b for b in buttons if b._text == text)
        btn.event_generate("<Button-1>", x=5, y=5)
        root.update()
        assert calls[-1] == expected, (text, calls)

    # Responsive reflow: narrow stacks search below filters; wide does not.
    root.geometry("900x700+0+0")
    root.update_idletasks(); root.update()
    assert (view.search_entry.winfo_rooty() >=
            view.site_menu.winfo_rooty() + view.site_menu.winfo_height())
    root.geometry("1440x760+0+0")
    root.update_idletasks(); root.update()
    assert (abs(view.search_entry.winfo_rooty() -
                view.site_menu.winfo_rooty()) < 12)

    # Video card selection + click wiring uses native widgets only.
    toggled = []
    card = bv.VideoCard(
        view.grid_scroll.content, url="https://example.test/v1",
        title="Demo title", duration="12:34", badge=("中字", "#0E7490"),
        selected=False, loading_text="……", select_text=T("select"),
        selected_text="✓ " + T("selected"), preview_text=T("preview_browser"),
        on_toggle=toggled.append, on_preview=lambda _u: None)
    view.grid_scroll.register(card)
    card.pack(fill="x")
    root.update()
    assert card.cget("bg") == sv.resolve(BG_CARD)
    card._on_card_click()
    assert toggled == ["https://example.test/v1"]
    card.set_selected(True)
    root.update()
    assert card.cget("bg") == sv.resolve(ACCENT_DIM)
    assert card.sel_btn._kind == "primary"
    assert card.sel_btn._text == "✓ " + T("selected")
    card.set_selected(False)
    root.update()
    assert card.cget("bg") == sv.resolve(BG_CARD)
    assert card.sel_btn._kind == "secondary"

    # Appearance mode callback re-themes chrome + scroll canvas + card.
    original = appearance.get_theme_mode()
    try:
        appearance.set_appearance_mode("Light")
        for _ in range(4):
            root.update_idletasks(); root.update()
        assert view.grid_scroll.canvas.cget("bg") == sv.resolve(BG_DARK, "light")
        assert card.cget("bg") == sv.resolve(BG_CARD, "light")
        appearance.set_appearance_mode("Dark")
        for _ in range(4):
            root.update_idletasks(); root.update()
        assert view.grid_scroll.canvas.cget("bg") == sv.resolve(BG_DARK, "dark")
    finally:
        appearance.set_appearance_mode(original)
        root.update_idletasks()
    root.destroy()


if __name__ == "__main__":
    try:
        _browse_view_scenario()
    except tk.TclError as exc:
        if "display" not in str(exc).lower():
            raise
        print(f"Tk display unavailable: {exc}", file=sys.stderr)
        sys.exit(77)


def test_browse_view_real_tk():
    src = str(Path(__file__).resolve().parents[1] / "src")
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [src, env.get("PYTHONPATH")]))
    result = subprocess.run([sys.executable, __file__], env=env,
                            capture_output=True, text=True, errors="replace",
                            timeout=60)
    if result.returncode == 77:
        import pytest
        pytest.skip(result.stderr.strip())
    assert result.returncode == 0, result.stderr