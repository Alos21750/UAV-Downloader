"""Real-Tk checks for the native-Tk settings widget kit.

Runs in a subprocess and exits 77 when no display is available, mirroring
tests/test_download_list_view.py.
"""
import os
from pathlib import Path
import subprocess
import sys
import tkinter as tk


def _settings_view_scenario():
    from uav_downloader.ui import appearance
    from uav_downloader.ui import settings_view as sv
    from uav_downloader.ui.theme import BG_DARK, TEXT_PRI

    root = tk.Tk()
    root.withdraw()
    root.overrideredirect(True)
    root.attributes("-alpha", 0)
    root.geometry("1100x700+0+0")
    view = sv.SettingsView(root)
    view.pack(fill="both", expand=True)
    content = view.frame(view.content, bg_token=BG_DARK)
    content.pack(fill="x", padx=40, pady=20)
    spacer = view.frame(content, bg_token=BG_DARK)
    spacer.configure(height=1600)
    spacer.pack()

    calls = []
    var = tk.StringVar(value="Alpha")
    status = view.label(content, "status", color=TEXT_PRI, bg_token=BG_DARK)
    status.pack(anchor="w")
    status.configure(text="changed", text_color=sv.ERROR_C)
    entry = view.entry(content, var=tk.StringVar(), width=120,
                       placeholder="HH:MM")
    btn = view.button(content, "Run", lambda: calls.append("btn"), width=80)
    btn.pack()
    drop = view.dropdown(content, values=["Alpha", "Beta"], variable=var,
                         command=lambda v: calls.append(("drop", v)))
    drop.pack()
    flag = tk.BooleanVar(value=False)
    switch = view.switch(content, variable=flag,
                         command=lambda: calls.append("switch"))
    switch.pack()
    bw_calls = []
    bw = view.bandwidth(content, value=2.0,
                        command=lambda v: bw_calls.append(v))
    bw.pack()
    view.enable_mousewheel()
    root.deiconify()
    root.update()

    # No CustomTkinter widgets were created inside the view.
    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)

    widgets = list(walk(view))
    assert not any(type(w).__module__.startswith("customtkinter")
                   for w in widgets)
    assert sum(1 for w in widgets if isinstance(w, tk.Canvas)) <= 8

    # Theme-aware label keeps CustomTkinter-style text_color updates.
    assert status.cget("text") == "changed"
    assert status.cget("fg") == sv.resolve(sv.ERROR_C)

    # Entry placeholder appears only while empty and unfocused.
    inner = entry
    assert inner._ph_label is not None
    assert inner._ph_label.winfo_manager() == "place"
    inner.focus_set()
    root.update()
    assert inner._ph_label.winfo_manager() == ""
    inner.insert(0, "12:30")
    root.update()
    assert inner._ph_label.winfo_manager() == ""

    # Button click / state.
    btn.event_generate("<Button-1>", x=10, y=10)
    root.update()
    assert calls == ["btn"], calls
    btn.configure(state="disabled")
    btn.event_generate("<Button-1>", x=10, y=10)
    root.update()
    assert calls == ["btn"], calls

    # Dropdown updates its variable and invokes the callback.
    drop._choose("Beta")
    root.update()
    assert var.get() == "Beta"
    assert calls[-1] == ("drop", "Beta")
    # Internal paddings scale with DPI just like the widget's outer size.
    arrow_gap = drop.winfo_width() - (
        drop._arrow_lbl.winfo_x() + drop._arrow_lbl.winfo_width())
    assert arrow_gap >= sv._px(drop, 8), arrow_gap

    # Switch toggles the BooleanVar and invokes its callback.
    switch._toggle()
    root.update()
    assert flag.get() is True
    assert calls[-1] == "switch"

    # Bandwidth control validates, reverts invalid input, syncs externally.
    bw._value.set("5")
    assert bw.commit() is True
    assert bw_calls == [5.0], bw_calls
    bw._value.set("nope")
    assert bw.commit() is False
    assert bw._value.get() == "5"
    bw.set_value(1.5)
    assert bw._value.get() == "1.5"
    unit_gap = bw._unit.winfo_x() - (bw._box.winfo_x() + bw._box.winfo_width())
    assert unit_gap >= sv._px(bw, 5), unit_gap

    # Appearance-mode callback re-themes the native widgets.
    original = appearance.get_theme_mode()
    try:
        appearance.set_appearance_mode("Light")
        for _ in range(3):
            root.update_idletasks(); root.update()
        light_bg = view.canvas.cget("bg")
        assert light_bg == sv.resolve(BG_DARK, "light")
        appearance.set_appearance_mode("Dark")
        for _ in range(3):
            root.update_idletasks(); root.update()
        assert view.canvas.cget("bg") == sv.resolve(BG_DARK, "dark")
    finally:
        appearance.set_appearance_mode(original)
        root.update_idletasks()

    # Scroll container reports a scrollable region and the slim scrollbar
    # only becomes active when the content overflows.
    view.canvas.yview_moveto(1.0)
    root.update_idletasks(); root.update()
    lo, hi = view.canvas.yview()
    assert lo > 0 and hi <= 1.0
    assert view.scrollbar._hi - view.scrollbar._lo < 0.999
    root.destroy()


if __name__ == "__main__":
    try:
        _settings_view_scenario()
    except tk.TclError as exc:
        if "display" not in str(exc).lower():
            raise
        print(f"Tk display unavailable: {exc}", file=sys.stderr)
        sys.exit(77)


def test_settings_view_real_tk():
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
