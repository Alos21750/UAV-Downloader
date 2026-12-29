#!/usr/bin/env python
# coding: utf-8
"""Lightweight native-Tk widget kit for the Settings tab.

CustomTkinter draws every widget as its own ``tk.Canvas`` and repaints rounded
polygons/borders on each configure.  The Settings page had ~340 widgets (95 of
them CTk canvases) stacked inside a ``CTkScrollableFrame``, so dragging or
scrolling it repainted hundreds of canvases per frame and visibly ghosted on
Windows.

These replacements are ordinary Tk widgets (plus a handful of small canvases
for rounded buttons, the toggle and the slim scrollbar), styled with the same
theme tokens as the rest of the UI.  Everything still reacts to light/dark
appearance changes through ``AppearanceModeTracker``.
"""
from __future__ import annotations

import math
import sys
import tkinter as tk
import tkinter.font as tkfont

from uav_downloader.i18n.locales import ui_font
from uav_downloader.ui.appearance import (
    AppearanceModeTracker, get_appearance_mode, widget_scaling,
)
from uav_downloader.ui.theme import (
    ACCENT, ACCENT_DIM, ACCENT_HOVER, BG_CARD, BG_CARD_HOVER, BG_DARK,
    BG_INPUT, BORDER, BORDER_CARD, BORDER_HOVER, ERROR_C, TEXT_DIM, TEXT_PRI, TEXT_SEC,
    WHITE, color_for_mode,
)

_MISSING = object()


# ── theme helpers ────────────────────────────────────────────────────
def _mode() -> str:
    return 'light' if get_appearance_mode() == 'Light' else 'dark'


def resolve(token, mode=None):
    """Resolve a (light, dark) theme token to a concrete colour."""
    return color_for_mode(token, mode or _mode())


def _scale(widget) -> float:
    return widget_scaling(widget)


def _px(widget, value) -> int:
    return max(1, int(round(float(value) * _scale(widget))))


def px_font(widget, size, bold=False):
    """Pixel-sized Tk font matching CustomTkinter's pixel-based sizes."""
    return (ui_font(), -_px(widget, size), 'bold' if bold else 'normal')


def _round_rect_points(x1, y1, x2, y2, r):
    """Polygon points approximating a rounded rectangle."""
    r = max(0.0, min(float(r), (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    if r <= 0.5:
        return [x1, y1, x2, y1, x2, y2, x1, y2]
    pts = []
    steps = 5
    corners = (
        (x2 - r, y1 + r, -90.0, 0.0),
        (x2 - r, y2 - r, 0.0, 90.0),
        (x1 + r, y2 - r, 90.0, 180.0),
        (x1 + r, y1 + r, 180.0, 270.0),
    )
    for cx, cy, a0, a1 in corners:
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            pts.extend((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


# ── widgets ──────────────────────────────────────────────────────────
class ThemedLabel(tk.Label):
    """tk.Label with CustomTkinter-style ``text_color`` support."""

    def __init__(self, master, text='', *, text_color=TEXT_PRI,
                 bg_token=BG_CARD, font=None, wraplength=0,
                 justify='left', anchor='w', **kw):
        self._text_token = text_color
        self._bg_token = bg_token
        super().__init__(master, text=text, anchor=anchor, justify=justify,
                         wraplength=wraplength, font=font, bd=0,
                         highlightthickness=0, padx=0, pady=0, **kw)
        self.apply_theme()

    def apply_theme(self):
        tk.Label.configure(self, fg=resolve(self._text_token),
                           bg=resolve(self._bg_token))

    def configure(self, cnf=None, **kw):
        token = kw.pop('text_color', _MISSING)
        if token is not _MISSING:
            self._text_token = token
            kw['fg'] = resolve(token)
        bg_token = kw.pop('bg_token', _MISSING)
        if bg_token is not _MISSING:
            self._bg_token = bg_token
            kw['bg'] = resolve(bg_token)
        if cnf is None and not kw:
            return tk.Label.configure(self)
        if cnf is not None:
            return tk.Label.configure(self, cnf, **kw)
        return tk.Label.configure(self, **kw)

    config = configure


class FlatFrame(tk.Frame):
    def __init__(self, master, *, bg_token=BG_CARD, **kw):
        self._bg_token = bg_token
        super().__init__(master, bd=0, highlightthickness=0, **kw)
        self.apply_theme()

    def apply_theme(self):
        tk.Frame.configure(self, bg=resolve(self._bg_token))

    def configure(self, cnf=None, **kw):
        token = kw.pop('bg_token', _MISSING)
        if token is not _MISSING:
            self._bg_token = token
        if cnf is None and not kw:
            if token is not _MISSING:
                self.apply_theme()
                return None
            return tk.Frame.configure(self)
        res = (tk.Frame.configure(self, cnf, **kw) if cnf is not None
               else tk.Frame.configure(self, **kw))
        if token is not _MISSING:
            self.apply_theme()
        return res

    config = configure


class Card(FlatFrame):
    def __init__(self, master, *, bg_token=BG_CARD, border_token=BORDER_CARD):
        self._border_token = border_token
        super().__init__(master, bg_token=bg_token)
        tk.Frame.configure(self, highlightthickness=1)

    def apply_theme(self):
        bg = resolve(self._bg_token)
        border = resolve(self._border_token)
        tk.Frame.configure(self, bg=bg, highlightbackground=border,
                           highlightcolor=border)


class Divider(FlatFrame):
    def __init__(self, master, *, bg_token=BORDER):
        super().__init__(master, bg_token=bg_token, height=1)
        self.pack_propagate(False)


class FlatEntry(tk.Entry):
    """Flat Tk entry with an optional placeholder overlay."""

    def __init__(self, master, *, var=None, bg_token=BG_INPUT,
                 fg_token=TEXT_PRI, border_token=BORDER, size=13,
                 justify='left', placeholder='', bordered=True, width=None,
                 **kw):
        self._bg_token = bg_token
        self._fg_token = fg_token
        self._border_token = border_token
        self._bordered = bordered
        self._size = size
        self._var = var
        self._trace = None
        self._placeholder = placeholder or ''
        self._ph_label = None
        self._ph_visible = False
        self._focused = False
        opts = {'textvariable': var} if var is not None else {}
        if width is not None:
            opts['width'] = int(width)
        opts.update(kw)
        super().__init__(master, justify=justify, relief='flat', bd=0,
                         highlightthickness=1 if bordered else 0,
                         font=px_font(master, size), **opts)
        self.apply_theme()
        if self._placeholder:
            self._ph_label = tk.Label(self, text=self._placeholder,
                                      font=px_font(master, size), bd=0,
                                      padx=0, pady=0)
            self._ph_label.bind('<Button-1>', self._focus_from_placeholder)
            self.bind('<FocusIn>', self._on_focus_in, add='+')
            self.bind('<FocusOut>', self._on_focus_out, add='+')
            self.bind('<KeyRelease>', lambda _e: self._refresh_placeholder(), add='+')
            if var is not None:
                try:
                    self._trace = var.trace_add(
                        'write', lambda *_: self._refresh_placeholder())
                except Exception:
                    self._trace = None
            self.after_idle(self._refresh_placeholder)

    def _focus_from_placeholder(self, _event=None):
        try:
            self.focus_set()
        except tk.TclError:
            pass
        return 'break'

    def _on_focus_in(self, _event=None):
        self._focused = True
        self._refresh_placeholder()

    def _on_focus_out(self, _event=None):
        self._focused = False
        self._refresh_placeholder()

    def _refresh_placeholder(self):
        if self._ph_label is None:
            return
        try:
            show = (self.get() == '') and not self._focused
            if show and not self._ph_visible:
                mode = _mode()
                self._ph_label.configure(bg=resolve(self._bg_token, mode),
                                         fg=resolve(TEXT_DIM, mode))
                if str(self.cget('justify')) == 'center':
                    self._ph_label.place(relx=0.5, rely=0.5, anchor='center')
                else:
                    self._ph_label.place(x=_px(self, 8), rely=0.5, anchor='w')
                self._ph_visible = True
                self._ph_label.lift()
            elif not show and self._ph_visible:
                self._ph_label.place_forget()
                self._ph_visible = False
        except tk.TclError:
            pass

    def apply_theme(self):
        mode = _mode()
        bg = resolve(self._bg_token, mode)
        fg = resolve(self._fg_token, mode)
        border = resolve(self._border_token, mode)
        tk.Entry.configure(
            self, bg=bg, fg=fg, readonlybackground=bg, disabledbackground=bg,
            disabledforeground=resolve(TEXT_DIM, mode), insertbackground=fg,
            selectbackground=resolve(ACCENT_DIM, mode),
            selectforeground=resolve(TEXT_PRI, mode),
            highlightbackground=border, highlightcolor=border)
        if self._ph_label is not None and self._ph_visible:
            self._ph_label.configure(bg=bg, fg=resolve(TEXT_DIM, mode))

    def set_border(self, token):
        self._border_token = token
        if self._bordered:
            color = resolve(token)
            tk.Entry.configure(self, highlightbackground=color,
                               highlightcolor=color)

    def destroy(self):
        if self._trace is not None and self._var is not None:
            try:
                self._var.trace_remove('write', self._trace)
            except Exception:
                pass
            self._trace = None
        super().destroy()


class CanvasButton(tk.Canvas):
    """Rounded button drawn on a single canvas (supports state/text updates)."""

    def __init__(self, master, *, text='', command=None, width=80, height=34,
                 kind='secondary', bg_token=BG_CARD, text_color=None,
                 size=13, bold=False, radius=8):
        self._kind = kind
        self._bg_token = bg_token
        self._text_color_token = text_color
        self._font_size = size
        self._bold = bold
        self._cw = _px(master, width)
        self._ch = _px(master, height)
        self._radius = _px(master, radius)
        self._text = text
        self._command = command
        self._state = 'normal'
        self._hover = False
        self._active = False
        super().__init__(master, width=self._cw, height=self._ch,
                         highlightthickness=0, bd=0, cursor='hand2')
        self.bind('<Enter>', self._on_enter)
        self.bind('<Leave>', self._on_leave)
        self.bind('<Button-1>', self._on_click)
        self.apply_theme()

    def set_active(self, active):
        """Toggle the persistent selected/active look (e.g. filter buttons)."""
        active = bool(active)
        if active != self._active:
            self._active = active
            self._hover = False
            self.apply_theme()

    def _palette(self):
        mode = _mode()
        if self._kind == 'ghost':
            bg = resolve(self._bg_token, mode)
            if self._state == 'disabled':
                return bg, resolve(TEXT_DIM, mode), None
            fill = resolve(BG_CARD_HOVER, mode) if self._hover else bg
            fg = resolve(self._text_color_token or TEXT_DIM, mode)
            return fill, fg, None
        if self._active:
            fill = resolve(BG_CARD_HOVER if self._hover else ACCENT_DIM, mode)
            fg = resolve(self._text_color_token or ACCENT, mode)
            return fill, fg, resolve(ACCENT, mode)
        if self._kind == 'primary':
            if self._state == 'disabled':
                return (resolve(BORDER, mode), resolve(TEXT_DIM, mode), None)
            fill = resolve(ACCENT_HOVER if self._hover else ACCENT, mode)
            fg = resolve(self._text_color_token or WHITE, mode)
            return fill, fg, None
        bg = resolve(self._bg_token, mode)
        if self._state == 'disabled':
            return bg, resolve(TEXT_DIM, mode), resolve(BORDER, mode)
        fill = resolve(BG_CARD_HOVER, mode) if self._hover else bg
        fg = resolve(self._text_color_token or TEXT_PRI, mode)
        return fill, fg, resolve(BORDER_HOVER, mode)

    def apply_theme(self):
        mode = _mode()
        fill, fg, border = self._palette()
        tk.Canvas.configure(self, bg=resolve(self._bg_token, mode),
                            cursor='hand2' if self._state != 'disabled' else 'arrow')
        self.delete('all')
        w, h = self._cw, self._ch
        if border:
            self.create_polygon(
                _round_rect_points(0.5, 0.5, w - 0.5, h - 0.5, self._radius),
                fill=fill, outline=border, width=1)
        else:
            self.create_polygon(_round_rect_points(0, 0, w, h, self._radius),
                                fill=fill, outline=fill, width=1)
        self.create_text(w / 2.0, h / 2.0, text=self._text, fill=fg,
                         font=px_font(self, self._font_size, self._bold))

    def configure(self, cnf=None, **kw):
        redraw = False
        if 'state' in kw:
            self._state = kw.pop('state')
            self._hover = False
            redraw = True
        if 'text' in kw:
            self._text = kw.pop('text')
            redraw = True
        token = kw.pop('text_color', _MISSING)
        if token is not _MISSING:
            self._text_color_token = token
            redraw = True
        if 'kind' in kw:
            self._kind = kw.pop('kind')
            redraw = True
        if 'size' in kw:
            self._font_size = kw.pop('size')
            redraw = True
        if 'bold' in kw:
            self._bold = bool(kw.pop('bold'))
            redraw = True
        if 'bg_token' in kw:
            self._bg_token = kw.pop('bg_token')
            redraw = True
        if 'command' in kw:
            self._command = kw.pop('command')
        if cnf is None and not kw:
            return tk.Canvas.configure(self)
        res = (tk.Canvas.configure(self, cnf, **kw) if cnf is not None
               else tk.Canvas.configure(self, **kw))
        if redraw:
            self.apply_theme()
        return res

    config = configure

    def _on_enter(self, _event=None):
        if self._state == 'normal' and not self._hover:
            self._hover = True
            self.apply_theme()

    def _on_leave(self, _event=None):
        if self._hover:
            self._hover = False
            self.apply_theme()

    def _on_click(self, _event=None):
        self.invoke()

    def invoke(self):
        if self._state != 'disabled' and self._command is not None:
            self._command()


class FlatDropdown(tk.Frame):
    """Non-editable select box backed by a themed ``tk.Menu`` popup."""

    def __init__(self, master, *, values, variable, command=None, width=180,
                 height=34, parent_bg=BG_CARD, bg_token=BG_INPUT, size=13):
        self._values = list(values)
        self._var = variable
        self._command = command
        self._parent_bg_token = parent_bg
        self._bg_token = bg_token
        self._size = size
        self._cw = _px(master, width)
        self._ch = _px(master, height)
        self._hover = False
        self._menu = None
        self._trace = None
        super().__init__(master, bd=0, highlightthickness=1, width=self._cw,
                         height=self._ch)
        self.pack_propagate(False)
        self.grid_propagate(False)
        self._text_lbl = tk.Label(self, anchor='w', bd=0, padx=0, pady=0)
        self._arrow_lbl = tk.Label(self, text='▾', bd=0, padx=0, pady=0)
        self._arrow_lbl.pack(side='right',
                             padx=(_px(self, 4), _px(self, 9)))
        self._text_lbl.pack(side='left', fill='both', expand=True,
                            padx=(_px(self, 10), 0))
        for w in (self, self._text_lbl, self._arrow_lbl):
            w.bind('<Button-1>', self._open_menu)
            w.bind('<Enter>', self._on_enter)
            w.bind('<Leave>', self._on_leave)
            try:
                w.configure(cursor='hand2')
            except tk.TclError:
                pass
        self._sync_text()
        if variable is not None:
            try:
                self._trace = variable.trace_add('write', self._on_var_write)
            except Exception:
                self._trace = None
        self.apply_theme()

    def configure(self, cnf=None, **kw):
        if 'values' in kw:
            self._values = list(kw.pop('values') or [])
        if 'command' in kw:
            self._command = kw.pop('command')
        if cnf is None and not kw:
            return tk.Frame.configure(self)
        if cnf is not None:
            return tk.Frame.configure(self, cnf, **kw)
        return tk.Frame.configure(self, **kw)

    config = configure

    def _sync_text(self):
        try:
            text = self._var.get() if self._var is not None else ''
        except Exception:
            text = ''
        try:
            self._text_lbl.configure(text=text)
        except tk.TclError:
            pass

    def _on_var_write(self, *_args):
        try:
            self._sync_text()
        except tk.TclError:
            pass

    def _on_enter(self, _event=None):
        if not self._hover:
            self._hover = True
            self.apply_theme()

    def _on_leave(self, event=None):
        # Enter/Leave also fire when crossing into our child labels.
        try:
            x, y = self.winfo_pointerxy()
            inside = (self.winfo_rootx() <= x < self.winfo_rootx() + self.winfo_width()
                      and self.winfo_rooty() <= y < self.winfo_rooty() + self.winfo_height())
        except tk.TclError:
            inside = False
        if not inside and self._hover:
            self._hover = False
            self.apply_theme()

    def apply_theme(self):
        mode = _mode()
        bg = resolve(self._bg_token, mode)
        border = resolve(BORDER_HOVER if self._hover else BORDER, mode)
        tk.Frame.configure(self, bg=bg, highlightbackground=border,
                           highlightcolor=border)
        self._text_lbl.configure(bg=bg, fg=resolve(TEXT_PRI, mode),
                                 font=px_font(self, self._size))
        self._arrow_lbl.configure(bg=bg, fg=resolve(TEXT_SEC, mode),
                                  font=px_font(self, 10))

    def _choose(self, value):
        if self._var is not None:
            try:
                self._var.set(value)
            except tk.TclError:
                return
        if self._command is not None:
            try:
                self._command(value)
            except tk.TclError:
                pass

    def _open_menu(self, _event=None):
        if not self._values:
            return
        if self._menu is not None:
            try:
                self._menu.destroy()
            except tk.TclError:
                pass
        mode = _mode()
        menu = tk.Menu(
            self, tearoff=0, bg=resolve(BG_CARD, mode),
            fg=resolve(TEXT_PRI, mode),
            activebackground=resolve(BG_CARD_HOVER, mode),
            activeforeground=resolve(TEXT_PRI, mode),
            bd=1, relief='flat', activeborderwidth=0,
            font=px_font(self, self._size))
        for val in self._values:
            menu.add_command(label=val, command=lambda v=val: self._choose(v))
        self._menu = menu
        try:
            menu.tk_popup(self.winfo_rootx(),
                          self.winfo_rooty() + self.winfo_height())
        finally:
            try:
                menu.grab_release()
            except tk.TclError:
                pass

    def destroy(self):
        if self._trace is not None and self._var is not None:
            try:
                self._var.trace_remove('write', self._trace)
            except Exception:
                pass
            self._trace = None
        if self._menu is not None:
            try:
                self._menu.destroy()
            except tk.TclError:
                pass
            self._menu = None
        super().destroy()


class FlatSwitch(tk.Canvas):
    """Small toggle switch bound to a BooleanVar."""

    def __init__(self, master, *, variable, command=None, bg_token=BG_CARD,
                 width=44, height=24):
        self._var = variable
        self._command = command
        self._bg_token = bg_token
        self._cw = _px(master, width)
        self._ch = _px(master, height)
        self._trace = None
        super().__init__(master, width=self._cw, height=self._ch,
                         highlightthickness=0, bd=0, cursor='hand2')
        self.bind('<Button-1>', self._toggle)
        try:
            self._trace = variable.trace_add('write', self._on_var_write)
        except Exception:
            self._trace = None
        self.apply_theme()

    def _on_var_write(self, *_args):
        try:
            self.apply_theme()
        except tk.TclError:
            pass

    def _toggle(self, _event=None):
        try:
            current = bool(self._var.get())
            self._var.set(not current)
        except tk.TclError:
            return
        if self._command is not None:
            try:
                self._command()
            except tk.TclError:
                pass

    def apply_theme(self):
        mode = _mode()
        tk.Canvas.configure(self, bg=resolve(self._bg_token, mode))
        try:
            on = bool(self._var.get())
        except Exception:
            on = False
        self.delete('all')
        w, h = self._cw, self._ch
        r = h / 2.0
        track = resolve(ACCENT, mode) if on else resolve(BORDER_HOVER, mode)
        self.create_polygon(_round_rect_points(0.5, 0.5, w - 0.5, h - 0.5, r - 0.5),
                            fill=track, outline=track)
        pad = _px(self, 3)
        d = h - 2 * pad
        x0 = (w - pad - d) if on else pad
        knob = resolve(WHITE, mode)
        self.create_oval(x0, pad, x0 + d, pad + d, fill=knob, outline=knob)

    def destroy(self):
        if self._trace is not None and self._var is not None:
            try:
                self._var.trace_remove('write', self._trace)
            except Exception:
                pass
            self._trace = None
        super().destroy()


class FlatCheckbutton(tk.Canvas):
    """Native checkbox with a rounded indicator and localized label text."""

    def __init__(self, master, *, text='', variable, command=None,
                 bg_token=BG_CARD, text_color=TEXT_SEC, size=11, bold=False,
                 box=17, height=26, width=None):
        self._var = variable
        self._command = command
        self._bg_token = bg_token
        self._text_color_token = text_color
        self._font_size = size
        self._bold = bold
        self._text = text
        self._box = _px(master, box)
        self._ch = _px(master, height)
        self._font = tkfont.Font(root=master, family=ui_font(),
                                 size=-_px(master, size),
                                 weight='bold' if bold else 'normal')
        if width is not None:
            self._cw = _px(master, width)
        else:
            gap = _px(master, 7) if text else 0
            self._cw = max(self._box + gap + self._font.measure(text), self._ch)
        self._trace = None
        super().__init__(master, width=self._cw, height=self._ch,
                         highlightthickness=0, bd=0, cursor='hand2')
        self.bind('<Button-1>', self._toggle)
        if variable is not None:
            try:
                self._trace = variable.trace_add('write', self._on_var_write)
            except Exception:
                self._trace = None
        self.apply_theme()

    def _on_var_write(self, *_args):
        try:
            self.apply_theme()
        except tk.TclError:
            pass

    def _toggle(self, _event=None):
        try:
            current = bool(self._var.get())
            self._var.set(not current)
        except tk.TclError:
            return
        if self._command is not None:
            try:
                self._command()
            except tk.TclError:
                pass

    def apply_theme(self):
        mode = _mode()
        try:
            tk.Canvas.configure(self, bg=resolve(self._bg_token, mode))
            self.delete('all')
            w, h, b = self._cw, self._ch, self._box
            x0 = 1 if self._text else max(1, (w - b) // 2)
            y0 = max(0, (h - b) // 2)
            checked = bool(self._var.get())
            if checked:
                fill = resolve(ACCENT, mode)
                outline = fill
            else:
                fill = resolve(BG_INPUT, mode)
                outline = resolve(BORDER_HOVER, mode)
            radius = _px(self, 4)
            self.create_polygon(
                _round_rect_points(x0, y0, x0 + b, y0 + b, radius),
                fill=fill, outline=outline, width=1)
            if checked:
                check = resolve(WHITE, mode)
                lw = max(2, _px(self, 2))
                self.create_line(
                    x0 + b * 0.24, y0 + b * 0.52,
                    x0 + b * 0.43, y0 + b * 0.72,
                    x0 + b * 0.77, y0 + b * 0.30,
                    fill=check, width=lw, capstyle='round', joinstyle='round')
            if self._text:
                self.create_text(
                    x0 + b + _px(self, 7), h / 2.0,
                    text=self._text, anchor='w',
                    fill=resolve(self._text_color_token, mode),
                    font=px_font(self, self._font_size, self._bold))
        except tk.TclError:
            pass

    def destroy(self):
        if self._trace is not None and self._var is not None:
            try:
                self._var.trace_remove('write', self._trace)
            except Exception:
                pass
            self._trace = None
        super().destroy()


class SlimScrollbar(tk.Canvas):
    """Thin rounded scrollbar; hidden when content fits."""

    def __init__(self, master, *, command, bg_token=BG_DARK, width=8):
        self._bg_token = bg_token
        self._command = command
        self._lo = 0.0
        self._hi = 1.0
        self._drag = None
        self._hover = False
        self._cw = _px(master, width)
        super().__init__(master, width=self._cw, highlightthickness=0, bd=0)
        self.bind('<Configure>', lambda _e: self._redraw())
        self.bind('<Button-1>', self._on_press)
        self.bind('<B1-Motion>', self._on_drag)
        self.bind('<ButtonRelease-1>', self._on_release)
        self.bind('<Enter>', self._on_hover_on)
        self.bind('<Leave>', self._on_hover_off)
        self.apply_theme()

    def set(self, first, last):
        try:
            self._lo = max(0.0, min(1.0, float(first)))
            self._hi = max(0.0, min(1.0, float(last)))
        except (TypeError, ValueError):
            return
        self._redraw()

    def _track_bounds(self):
        h = max(1, self.winfo_height())
        pad = _px(self, 2)
        return pad, h - pad

    def _thumb_span(self):
        top, bottom = self._track_bounds()
        span = max(1, bottom - top)
        y0 = top + int(round(self._lo * span))
        y1 = top + int(round(self._hi * span))
        min_len = _px(self, 24)
        if y1 - y0 < min_len:
            y1 = min(bottom, y0 + min_len)
            y0 = max(top, y1 - min_len)
        return y0, y1, span, top, bottom

    def _redraw(self):
        try:
            self.delete('all')
            if self._hi - self._lo >= 0.999:
                return
            y0, y1, _span, _top, _bottom = self._thumb_span()
            pad = _px(self, 2)
            x0, x1 = pad, self._cw - pad
            if x1 <= x0:
                return
            r = (x1 - x0) / 2.0
            active = self._hover or self._drag is not None
            color = resolve(BORDER_HOVER if active else BORDER)
            self.create_polygon(_round_rect_points(x0, y0, x1, y1, r),
                                fill=color, outline=color)
        except tk.TclError:
            pass

    def apply_theme(self):
        tk.Canvas.configure(self, bg=resolve(self._bg_token))
        self._redraw()

    def _on_hover_on(self, _event=None):
        self._hover = True
        self._redraw()

    def _on_hover_off(self, _event=None):
        self._hover = False
        self._redraw()

    def _on_press(self, event):
        if self._hi - self._lo >= 0.999:
            return
        y0, y1, span, top, _bottom = self._thumb_span()
        page = self._hi - self._lo
        if y0 <= event.y <= y1:
            self._drag = (event.y, self._lo)
        else:
            frac = (event.y - top) / float(span)
            new_lo = max(0.0, min(1.0 - page, frac - page / 2.0))
            self._send_moveto(new_lo)
            self._drag = (event.y, new_lo)

    def _on_drag(self, event):
        if self._drag is None:
            return
        start_y, start_lo = self._drag
        _y0, _y1, span, _top, _bottom = self._thumb_span()
        page = self._hi - self._lo
        delta = (event.y - start_y) / float(span)
        new_lo = max(0.0, min(1.0 - page, start_lo + delta))
        self._send_moveto(new_lo)

    def _on_release(self, _event=None):
        self._drag = None
        self._redraw()

    def _send_moveto(self, frac):
        try:
            self._command('moveto', frac)
        except tk.TclError:
            pass


class NativeScrollArea(tk.Frame):
    """Canvas + plain Frame scroller with a thin auto-hiding scrollbar."""

    def __init__(self, master, *, bg_token=BG_DARK, width=None,
                 scrollbar_padx=(0, 4), scrollbar_pady=10):
        self._bg_token = bg_token
        self._themed = []
        self._appearance_cb = None
        opts = {}
        if width is not None:
            opts['width'] = _px(master, width)
        super().__init__(master, bg=resolve(bg_token), highlightthickness=0,
                         bd=0, **opts)
        if width is not None:
            self.pack_propagate(False)
        mode = _mode()
        bg = resolve(bg_token, mode)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0,
                                width=1, height=1)
        self.canvas.pack(side='left', fill='both', expand=True)
        self.scrollbar = SlimScrollbar(self, command=self.canvas.yview,
                                       bg_token=bg_token)
        self.scrollbar.pack(
            side='right', fill='y',
            padx=tuple(_px(self, value) for value in scrollbar_padx),
            pady=_px(self, scrollbar_pady))
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.content = tk.Frame(self.canvas, bg=bg, highlightthickness=0, bd=0)
        self._win = self.canvas.create_window((0, 0), window=self.content,
                                              anchor='nw')
        self.content.bind('<Configure>', self._on_content_configure)
        self.canvas.bind('<Configure>', self._on_canvas_configure)
        self._bind_wheel(self.canvas)
        self._bind_wheel(self.content)
        try:
            self._appearance_cb = self._on_appearance_changed
            AppearanceModeTracker.add(self._appearance_cb, self)
        except Exception:
            self._appearance_cb = None

    # scroll plumbing
    def _on_content_configure(self, _event=None):
        try:
            self.canvas.configure(
                scrollregion=(0, 0, self.content.winfo_reqwidth(),
                              self.content.winfo_height()))
        except tk.TclError:
            pass

    def _on_canvas_configure(self, event):
        try:
            self.canvas.itemconfigure(self._win, width=event.width)
        except tk.TclError:
            pass

    def _on_appearance_changed(self, _mode_name=None):
        try:
            self.after_idle(self.apply_theme)
        except tk.TclError:
            pass

    def _bind_wheel(self, widget):
        if getattr(widget, '_uav_native_wheel', False):
            return
        try:
            widget._uav_native_wheel = True
            widget.bind('<MouseWheel>', self._on_wheel, add='+')
            widget.bind('<Button-4>', self._on_wheel, add='+')
            widget.bind('<Button-5>', self._on_wheel, add='+')
        except tk.TclError:
            pass

    def _on_wheel(self, event):
        try:
            num = getattr(event, 'num', None)
            if num == 4:
                step = -3
            elif num == 5:
                step = 3
            else:
                delta = getattr(event, 'delta', 0)
                if not delta:
                    return None
                if sys.platform == 'darwin':
                    step = -2 * delta
                elif abs(delta) >= 120:
                    step = -int(delta / 120) * 3
                else:
                    step = -3 if delta > 0 else 3
            self.canvas.yview_scroll(int(step), 'units')
        except tk.TclError:
            pass
        return 'break'

    def enable_mousewheel(self):
        """Bind wheel events on freshly rebuilt content children."""
        stack = [self.content]
        while stack:
            parent = stack.pop()
            try:
                children = parent.winfo_children()
            except tk.TclError:
                continue
            for child in children:
                if isinstance(child, tk.Menu):
                    continue
                self._bind_wheel(child)
                stack.append(child)

    def register(self, widget):
        self._themed.append(widget)
        return widget

    def clear(self, *, reset_scroll=True):
        content = getattr(self, 'content', None)
        if content is not None:
            for w in content.winfo_children():
                try:
                    w.destroy()
                except tk.TclError:
                    pass
        alive = []
        for w in self._themed:
            try:
                if w.winfo_exists():
                    alive.append(w)
            except tk.TclError:
                pass
        self._themed = alive
        if reset_scroll:
            try:
                self.canvas.yview_moveto(0)
            except tk.TclError:
                pass

    def apply_theme(self):
        mode = _mode()
        bg = resolve(self._bg_token, mode)
        try:
            tk.Frame.configure(self, bg=bg)
            self.canvas.configure(bg=bg)
            self.content.configure(bg=bg)
            self.scrollbar.apply_theme()
        except tk.TclError:
            return
        alive = []
        for widget in list(self._themed):
            try:
                if not widget.winfo_exists():
                    continue
                widget.apply_theme()
                alive.append(widget)
            except tk.TclError:
                pass
        self._themed = alive

    def destroy(self):
        if self._appearance_cb is not None:
            try:
                AppearanceModeTracker.remove(self._appearance_cb)
            except Exception:
                pass
            self._appearance_cb = None
        super().destroy()


class NativeBandwidthControl(tk.Frame):
    """Editable MB/s control (native-Tk twin of ui.bandwidth.BandwidthControl)."""

    _PRESETS = ['0', '0.5', '1', '2', '5', '10', '15', '25']

    def __init__(self, master, *, value, command, bg_token=BG_CARD):
        super().__init__(master, bd=0, highlightthickness=0)
        self._bg_token = bg_token
        self._command = command
        self._saved = float(value)
        self._value = tk.StringVar(value=f'{value:g}')
        self._border_token = BORDER
        self._menu = None
        self._box = tk.Frame(self, bd=0, highlightthickness=1,
                             width=_px(master, 110), height=_px(master, 36))
        self._box.pack(side='left')
        self._box.pack_propagate(False)
        self._entry = FlatEntry(self._box, var=self._value, bordered=False,
                                size=12, width=4)
        self._arrow = tk.Label(self._box, text='▾', bd=0, padx=0, pady=0,
                               cursor='hand2')
        self._arrow.pack(side='right',
                         padx=(_px(self, 2), _px(self, 7)))
        self._entry.pack(side='left', fill='both', expand=True,
                         padx=(_px(self, 7), 0))
        self._unit = tk.Label(self, text='MB/s', bd=0, padx=0, pady=0)
        self._unit.pack(side='left', padx=(_px(self, 6), 0))
        self._entry.bind('<Return>', self.commit, add='+')
        self._entry.bind('<FocusOut>', self.commit, add='+')
        self._arrow.bind('<Button-1>', self._open_presets)
        self.apply_theme()

    def commit(self, _event=None):
        from uav_downloader.ui.bandwidth import parse_bandwidth
        try:
            value = parse_bandwidth(self._value.get())
        except ValueError:
            self._value.set(f'{self._saved:g}')
            self._set_border(ERROR_C)
            return False
        if value != self._saved:
            self._command(value)
            self._saved = value
        self._value.set(f'{value:g}')
        self._set_border(BORDER)
        return True

    def set_value(self, value):
        self._saved = value
        self._value.set(f'{value:g}')
        self._set_border(BORDER)

    def _set_border(self, token):
        self._border_token = token
        color = resolve(token)
        box = getattr(self, '_box', None)
        if box is None:
            return
        try:
            box.configure(highlightbackground=color, highlightcolor=color)
        except tk.TclError:
            pass

    def _open_presets(self, _event=None):
        if self._menu is not None:
            try:
                self._menu.destroy()
            except tk.TclError:
                pass
        mode = _mode()
        menu = tk.Menu(
            self, tearoff=0, bg=resolve(BG_CARD, mode),
            fg=resolve(TEXT_PRI, mode),
            activebackground=resolve(BG_CARD_HOVER, mode),
            activeforeground=resolve(TEXT_PRI, mode),
            bd=1, relief='flat', activeborderwidth=0,
            font=px_font(self, 12))
        for val in self._PRESETS:
            menu.add_command(label=val,
                             command=lambda v=val: self._choose_preset(v))
        self._menu = menu
        try:
            menu.tk_popup(self._arrow.winfo_rootx(),
                          self._arrow.winfo_rooty() + self._arrow.winfo_height())
        finally:
            try:
                menu.grab_release()
            except tk.TclError:
                pass

    def _choose_preset(self, value):
        self._value.set(value)
        self.commit()

    def apply_theme(self):
        mode = _mode()
        bg = resolve(self._bg_token, mode)
        tk.Frame.configure(self, bg=bg)
        input_bg = resolve(BG_INPUT, mode)
        border = resolve(self._border_token, mode)
        self._box.configure(bg=input_bg, highlightbackground=border,
                            highlightcolor=border)
        self._entry.apply_theme()
        self._arrow.configure(bg=input_bg, fg=resolve(TEXT_SEC, mode),
                              font=px_font(self, 10))
        self._unit.configure(bg=bg, fg=resolve(TEXT_SEC, mode),
                             font=px_font(self, 11))

    def destroy(self):
        if self._menu is not None:
            try:
                self._menu.destroy()
            except tk.TclError:
                pass
            self._menu = None
        super().destroy()


# ── scroll container + widget factories ──────────────────────────────
class SettingsView(tk.Frame):
    """Scrollable settings page: Canvas + plain Frame content, zero CTk."""

    def __init__(self, master, *, bg_token=BG_DARK):
        self._bg_token = bg_token
        self._themed = []
        self._appearance_cb = None
        super().__init__(master, bg=resolve(bg_token), highlightthickness=0,
                         bd=0)
        mode = _mode()
        bg = resolve(bg_token, mode)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.canvas.pack(side='left', fill='both', expand=True)
        self.scrollbar = SlimScrollbar(self, command=self.canvas.yview,
                                       bg_token=bg_token)
        self.scrollbar.pack(side='right', fill='y', padx=(0, _px(self, 4)),
                            pady=_px(self, 10))
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.content = tk.Frame(self.canvas, bg=bg, highlightthickness=0, bd=0)
        self._win = self.canvas.create_window((0, 0), window=self.content,
                                              anchor='nw')
        self.content.bind('<Configure>', self._on_content_configure)
        self.canvas.bind('<Configure>', self._on_canvas_configure)
        if AppearanceModeTracker is not None:
            try:
                self._appearance_cb = self._on_appearance_changed
                AppearanceModeTracker.add(self._appearance_cb, self)
            except Exception:
                self._appearance_cb = None

    # scroll plumbing
    def _on_content_configure(self, _event=None):
        try:
            self.canvas.configure(
                scrollregion=(0, 0, self.content.winfo_reqwidth(),
                              self.content.winfo_height()))
        except tk.TclError:
            pass

    def _on_canvas_configure(self, event):
        try:
            self.canvas.itemconfigure(self._win, width=event.width)
        except tk.TclError:
            pass

    def _on_appearance_changed(self, _mode_name=None):
        try:
            self.after_idle(self.apply_theme)
        except tk.TclError:
            pass

    def enable_mousewheel(self):
        root = self

        def on_wheel(event):
            try:
                num = getattr(event, 'num', None)
                if num == 4:
                    step = -3
                elif num == 5:
                    step = 3
                else:
                    delta = getattr(event, 'delta', 0)
                    if not delta:
                        return None
                    if sys.platform == 'darwin':
                        step = -2 * delta
                    elif abs(delta) >= 120:
                        step = -int(delta / 120) * 3
                    else:
                        step = -3 if delta > 0 else 3
                root.canvas.yview_scroll(int(step), 'units')
            except tk.TclError:
                pass
            return 'break'

        def bind(widget):
            widget.bind('<MouseWheel>', on_wheel, add='+')
            widget.bind('<Button-4>', on_wheel, add='+')
            widget.bind('<Button-5>', on_wheel, add='+')

        bind(self.canvas)
        bind(self.content)
        stack = [self.content]
        while stack:
            parent = stack.pop()
            try:
                children = parent.winfo_children()
            except tk.TclError:
                continue
            for child in children:
                if isinstance(child, tk.Menu):
                    continue
                bind(child)
                stack.append(child)

    def apply_theme(self):
        mode = _mode()
        bg = resolve(self._bg_token, mode)
        try:
            tk.Frame.configure(self, bg=bg)
            self.canvas.configure(bg=bg)
            self.content.configure(bg=bg)
            self.scrollbar.apply_theme()
        except tk.TclError:
            return
        for widget in list(self._themed):
            try:
                widget.apply_theme()
            except tk.TclError:
                pass

    def destroy(self):
        if self._appearance_cb is not None and AppearanceModeTracker is not None:
            try:
                AppearanceModeTracker.remove(self._appearance_cb)
            except Exception:
                pass
            self._appearance_cb = None
        super().destroy()

    # factories
    def register(self, widget):
        self._themed.append(widget)
        return widget

    def frame(self, parent, *, bg_token=BG_CARD):
        return self.register(FlatFrame(parent, bg_token=bg_token))

    def card(self, parent):
        return self.register(Card(parent))

    def divider(self, parent, *, padx=20, pady=0, bg_token=BORDER):
        widget = self.register(Divider(parent, bg_token=bg_token))
        widget.pack(fill='x', padx=padx, pady=pady)
        return widget

    def label(self, parent, text='', *, color=TEXT_PRI, size=12, bold=False,
              bg_token=BG_CARD, wraplength=0, justify='left', anchor='w'):
        font = px_font(parent, size, bold)
        wrap = _px(parent, wraplength) if wraplength else 0
        return self.register(ThemedLabel(
            parent, text=text, text_color=color, bg_token=bg_token, font=font,
            wraplength=wrap, justify=justify, anchor=anchor))

    def field_label(self, parent, text, *, width=116, height=24,
                    bg_token=BG_CARD):
        font = px_font(parent, 12, True)
        px_width = _px(parent, width)
        try:
            # CTkLabel grew past its nominal 116px when the text was longer;
            # keep that behaviour so long English labels never clip.
            import tkinter.font as tkfont
            probe = tkfont.Font(root=parent, family=ui_font(),
                                size=-_px(parent, 12), weight='bold')
            px_width = max(px_width, int(probe.measure(text)) + _px(parent, 6))
        except Exception:
            pass
        cell = self.register(FlatFrame(parent, bg_token=bg_token))
        cell.configure(width=px_width, height=_px(parent, height))
        cell.pack_propagate(False)
        lbl = self.register(ThemedLabel(cell, text=text, text_color=TEXT_PRI,
                                        bg_token=bg_token, font=font))
        lbl.place(x=0, rely=0.5, anchor='w')
        return cell

    def size_box(self, parent, *, width=None, height=34, bg_token=BG_CARD):
        box = self.register(FlatFrame(parent, bg_token=bg_token))
        if width is not None:
            box.configure(width=_px(parent, width))
        box.configure(height=_px(parent, height))
        box.pack_propagate(False)
        return box

    def entry(self, parent, *, var=None, width=None, height=34, padx=10,
              bg_token=BG_INPUT, parent_bg=BG_CARD, **kw):
        box = self.size_box(parent, width=width, height=height,
                            bg_token=parent_bg)
        ent = self.register(FlatEntry(box, var=var, bg_token=bg_token, **kw))
        ent.pack(fill='both', expand=True)
        if width is None:
            box.pack(side='left', fill='x', expand=True, padx=padx)
        else:
            box.pack(side='left', padx=padx)
        return ent

    def button(self, parent, text='', command=None, *, width=80, height=34,
               kind='secondary', bg_token=BG_CARD, size=12, bold=False,
               text_color=None):
        return self.register(CanvasButton(
            parent, text=text, command=command, width=width, height=height,
            kind=kind, bg_token=bg_token, size=size, bold=bold,
            text_color=text_color))

    def dropdown(self, parent, *, values, variable, command=None, width=180,
                 height=34, parent_bg=BG_CARD, size=12):
        return self.register(FlatDropdown(
            parent, values=values, variable=variable, command=command,
            width=width, height=height, parent_bg=parent_bg, size=size))

    def switch(self, parent, *, variable, command=None, bg_token=BG_CARD):
        return self.register(FlatSwitch(parent, variable=variable,
                                        command=command, bg_token=bg_token))

    def bandwidth(self, parent, *, value, command, parent_bg=BG_CARD):
        return self.register(NativeBandwidthControl(
            parent, value=value, command=command, bg_token=parent_bg))