#!/usr/bin/env python
# coding: utf-8
"""Native-Tk widget kit for the Browse tab (toolbar, sidebar, video cards).

Same motivation as ``settings_view.py``: CustomTkinter renders every widget as
its own canvas and repaints rounded borders/backgrounds on every configure,
which makes the browse grid and sidebar feel heavy while scrolling or resizing
the window.  Everything here is an ordinary Tk widget styled with the shared
theme tokens; only a handful of small canvases remain (segmented site
selector, nav/action buttons, scrollbar slider).
"""
from __future__ import annotations

import sys
import tkinter as tk
import tkinter.font as tkfont

from uav_downloader.i18n.locales import T, ui_font
from uav_downloader.ui.settings_view import (
    AppearanceModeTracker, CanvasButton, FlatDropdown, FlatEntry, FlatFrame,
    SlimScrollbar, ThemedLabel, _mode, _px, _round_rect_points, px_font, resolve,
)
from uav_downloader.ui.theme import (
    ACCENT, ACCENT_DIM, ACCENT_HOVER, BG_CARD, BG_CARD_HOVER, BG_DARK,
    BG_HEADER, BG_INPUT, BG_SECTION, BG_SIDEBAR, BORDER, BORDER_CARD,
    TEXT_DIM, TEXT_PRI, TEXT_SEC, WHITE,
)

try:  # CustomTkinter >= 5
    from customtkinter.windows.widgets.appearance_mode.appearance_mode_tracker import (
        AppearanceModeTracker as _CTkAppearanceTracker,
    )
except Exception:  # pragma: no cover
    _CTkAppearanceTracker = AppearanceModeTracker


# ── theme-aware scroll area ──────────────────────────────────────────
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
        if _CTkAppearanceTracker is not None:
            try:
                self._appearance_cb = self._on_appearance_changed
                _CTkAppearanceTracker.add(self._appearance_cb, self)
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
        if self._appearance_cb is not None and _CTkAppearanceTracker is not None:
            try:
                _CTkAppearanceTracker.remove(self._appearance_cb)
            except Exception:
                pass
            self._appearance_cb = None
        super().destroy()


# ── browse-specific widgets ──────────────────────────────────────────
class FlatSegmented(tk.Canvas):
    """Single-canvas segmented selector (native twin of CTkSegmentedButton)."""

    def __init__(self, master, *, values, variable, command=None, height=36,
                 bg_token=BG_SECTION, size=11, bold=True):
        self._values = list(values)
        self._var = variable
        self._command = command
        self._bg_token = bg_token
        self._size = size
        self._bold = bold
        self._hover = -1
        self._trace = None
        self._ch = _px(master, height)
        font = tkfont.Font(root=master, family=ui_font(),
                           size=-_px(master, size),
                           weight='bold' if bold else 'normal')
        pad = _px(master, 18)
        self._widths = [max(_px(master, 36), int(font.measure(v)) + pad)
                        for v in self._values]
        self._total = max(1, sum(self._widths))
        super().__init__(master, width=self._total, height=self._ch,
                         highlightthickness=0, bd=0, cursor='hand2')
        self.bind('<Button-1>', self._on_click)
        self.bind('<Motion>', self._on_motion)
        self.bind('<Leave>', self._on_leave)
        self.bind('<Configure>', lambda _event: self._redraw())
        if variable is not None:
            try:
                self._trace = variable.trace_add('write',
                                                 lambda *_: self._redraw())
            except Exception:
                self._trace = None
        self.apply_theme()

    def _selected_index(self):
        try:
            return self._values.index(self._var.get())
        except Exception:
            return -1

    def _index_at(self, x):
        try:
            width = max(1, self.winfo_width())
            ratio = self._total / float(width)
            px = x * ratio
        except tk.TclError:
            return -1
        acc = 0
        for idx, w in enumerate(self._widths):
            acc += w
            if px < acc:
                return idx
        return len(self._widths) - 1 if self._widths else -1

    def _choose(self, value):
        if self._var is not None:
            try:
                self._var.set(value)
            except tk.TclError:
                return
        self._redraw()
        if self._command is not None:
            try:
                self._command(value)
            except tk.TclError:
                pass

    def _on_click(self, event):
        idx = self._index_at(event.x)
        if 0 <= idx < len(self._values):
            self._choose(self._values[idx])

    def _on_motion(self, event):
        idx = self._index_at(event.x)
        if idx != self._hover:
            self._hover = idx
            self._redraw()

    def _on_leave(self, _event=None):
        if self._hover != -1:
            self._hover = -1
            self._redraw()

    def _redraw(self):
        try:
            self.delete('all')
            mode = _mode()
            w = max(1, self.winfo_width())
            h = self._ch
            if w <= 1:
                w = self._total
            radius = _px(self, 8)
            base = resolve(BG_INPUT, mode)
            self.create_polygon(_round_rect_points(0, 0, w, h, radius),
                                fill=base, outline=base, width=1)
            selected = self._selected_index()
            x0 = 0
            for idx, seg_w in enumerate(self._widths):
                x1 = x0 + seg_w
                if idx == selected:
                    fill = resolve(ACCENT_HOVER if self._hover == idx else ACCENT,
                                   mode)
                    self.create_polygon(
                        _round_rect_points(x0, 0, x1, h, radius),
                        fill=fill, outline=fill, width=1)
                    fg = resolve(WHITE, mode)
                else:
                    if self._hover == idx:
                        fill = resolve(BG_CARD_HOVER, mode)
                        self.create_polygon(
                            _round_rect_points(x0, 0, x1, h, radius),
                            fill=fill, outline=fill, width=1)
                    fg = resolve(TEXT_PRI, mode)
                self.create_text((x0 + x1) / 2.0, h / 2.0,
                                 text=self._values[idx], fill=fg,
                                 font=px_font(self, self._size, self._bold))
                x0 = x1
        except tk.TclError:
            pass

    def apply_theme(self):
        try:
            tk.Canvas.configure(self, bg=resolve(self._bg_token))
        except tk.TclError:
            return
        self._redraw()

    def _recalc_widths(self):
        font = tkfont.Font(root=self, family=ui_font(),
                           size=-_px(self, self._size),
                           weight='bold' if self._bold else 'normal')
        pad = _px(self, 18)
        self._widths = [max(_px(self, 36), int(font.measure(v)) + pad)
                        for v in self._values]
        self._total = max(1, sum(self._widths))

    def configure(self, cnf=None, **kw):
        values = kw.pop('values', None)
        if values is not None:
            self._values = list(values)
            self._hover = -1
            self._recalc_widths()
            kw['width'] = self._total
            self._redraw()
        if cnf is None and not kw:
            return tk.Canvas.configure(self)
        if cnf is not None:
            return tk.Canvas.configure(self, cnf, **kw)
        return tk.Canvas.configure(self, **kw)

    config = configure

    def destroy(self):
        if self._trace is not None and self._var is not None:
            try:
                self._var.trace_remove('write', self._trace)
            except Exception:
                pass
            self._trace = None
        super().destroy()


class LinkButton(tk.Frame):
    """Full-width flat list item with left-aligned text (sidebar entries)."""

    def __init__(self, master, *, text, command=None, bg_token=BG_SIDEBAR,
                 hover_token=BG_CARD_HOVER, text_color=TEXT_SEC, size=12,
                 bold=False, height=30, padx=8):
        self._bg_token = bg_token
        self._hover_token = hover_token
        self._hover = False
        self._command = command
        super().__init__(master, bd=0, highlightthickness=0,
                         height=_px(master, height))
        self.pack_propagate(False)
        self.grid_propagate(False)
        self._label = ThemedLabel(
            self, text=text, text_color=text_color, bg_token=bg_token,
            font=px_font(master, size, bold), anchor='w', justify='left')
        self._label.pack(fill='both', expand=True, padx=(_px(master, padx), 0))
        for w in (self, self._label):
            w.bind('<Button-1>', self._on_click)
            w.bind('<Enter>', self._on_enter)
            w.bind('<Leave>', self._on_leave)
            try:
                w.configure(cursor='hand2')
            except tk.TclError:
                pass
        self.apply_theme()

    def _set_bg(self, token):
        mode = _mode()
        color = resolve(token, mode)
        try:
            tk.Frame.configure(self, bg=color)
            tk.Label.configure(self._label, bg=color)
        except tk.TclError:
            pass

    def _on_click(self, _event=None):
        if self._command is not None:
            try:
                self._command()
            except tk.TclError:
                pass

    def _on_enter(self, _event=None):
        if not self._hover:
            self._hover = True
            self._set_bg(self._hover_token)

    def _on_leave(self, _event=None):
        # Crossing onto the child label fires Leave on the frame.
        try:
            x, y = self.winfo_pointerxy()
            inside = (self.winfo_rootx() <= x < self.winfo_rootx() + self.winfo_width()
                      and self.winfo_rooty() <= y < self.winfo_rooty() + self.winfo_height())
        except tk.TclError:
            inside = False
        if not inside and self._hover:
            self._hover = False
            self._set_bg(self._bg_token)

    def apply_theme(self):
        self._set_bg(self._hover_token if self._hover else self._bg_token)
        try:
            self._label.apply_theme()
        except tk.TclError:
            pass


class VideoCard(tk.Frame):
    """One video result card built entirely from native Tk widgets."""

    def __init__(self, master, *, url, title, duration='', badge=None,
                 selected=False, loading_text='', select_text='',
                 selected_text='', preview_text='', thumb_height=169,
                 title_wrap=280, on_toggle=None, on_preview=None):
        self.url = url
        self._selected = bool(selected)
        self._select_text = select_text
        self._selected_text = selected_text
        self._bg_token = ACCENT_DIM if selected else BG_CARD
        self._border_token = ACCENT if selected else BORDER_CARD
        self._on_toggle = on_toggle
        self._on_preview = on_preview
        self._frames = []
        super().__init__(master, bd=0, highlightthickness=2)

        # Thumbnail placeholder (16:9)
        self.thumb_holder = FlatFrame(self, bg_token=BG_SIDEBAR,
                                      height=_px(self, thumb_height))
        self.thumb_holder.pack_propagate(False)
        self.thumb_holder.pack(fill='x', padx=_px(self, 10),
                               pady=(_px(self, 10), 0))
        self.thumb_label = ThemedLabel(
            self.thumb_holder, text=loading_text, text_color=TEXT_DIM,
            bg_token=BG_SIDEBAR, font=px_font(self, 11), anchor='center',
            justify='center')
        self.thumb_label.pack(expand=True)
        if duration:
            dur_lbl = tk.Label(
                self.thumb_holder, text=f' {duration} ', bg='#000000',
                fg='#FFFFFF', font=('Consolas', -_px(self, 9), 'bold'),
                bd=0, padx=0, pady=0)
            dur_lbl.place(relx=1.0, rely=1.0, anchor='se',
                              x=-_px(self, 6), y=-_px(self, 6))

        # Title + optional version badge
        self.title_row = FlatFrame(self, bg_token=self._bg_token)
        # (13, 9) keeps the title baseline where CustomTkinter's default 28px
        # label height placed it, without forcing multi-line titles to clip.
        self.title_row.pack(fill='x', padx=_px(self, 12),
                            pady=(_px(self, 13), _px(self, 9)))
        self._frames.append(self.title_row)
        if badge:
            badge_text, badge_color = badge
            tk.Label(
                self.title_row, text=badge_text, bg=badge_color, fg='#FFFFFF',
                font=px_font(self, 11, True), padx=_px(self, 4), pady=0,
                bd=0).pack(side='left', padx=(0, _px(self, 6)), anchor='n')
        self.title_label = ThemedLabel(
            self.title_row, text=title, text_color=TEXT_PRI,
            bg_token=self._bg_token, font=px_font(self, 11),
            wraplength=_px(self, title_wrap), justify='left', anchor='center')
        self.title_label.pack(side='left', fill='x', expand=True, anchor='w')

        # Bottom row: preview + select
        self.bottom = FlatFrame(self, bg_token=self._bg_token)
        self.bottom.pack(fill='x', padx=_px(self, 12),
                         pady=(0, _px(self, 12)))
        self._frames.append(self.bottom)
        self.sel_btn = CanvasButton(
            self.bottom, text=(selected_text if selected else select_text),
            command=self._toggle, width=76, height=30,
            kind='primary' if selected else 'secondary',
            bg_token=self._bg_token, size=12 if selected else 10,
            bold=selected, text_color=WHITE if selected else TEXT_PRI)
        self.sel_btn.pack(side='right')
        self.preview_btn = CanvasButton(
            self.bottom, text=preview_text, command=self._preview,
            width=112, height=30, kind='secondary', bg_token=self._bg_token,
            size=12)
        self.preview_btn.pack(side='right', padx=(0, _px(self, 6)))

        # Clickable card (clicking buttons must not double-toggle selection).
        for w in (self, self.thumb_holder, self.thumb_label):
            w.bind('<Button-1>', self._on_card_click)
            try:
                w.configure(cursor='hand2')
            except tk.TclError:
                pass
        self.apply_theme()

    def _on_card_click(self, _event=None):
        self._toggle()

    def _toggle(self):
        if self._on_toggle is not None:
            self._on_toggle(self.url)

    def _preview(self):
        if self._on_preview is not None:
            self._on_preview(self.url)

    def set_selected(self, is_sel):
        is_sel = bool(is_sel)
        self._selected = is_sel
        bg_token = ACCENT_DIM if is_sel else BG_CARD
        self._bg_token = bg_token
        self._border_token = ACCENT if is_sel else BORDER_CARD
        for frame in self._frames:
            frame._bg_token = bg_token
            frame.apply_theme()
        self.title_label.configure(bg_token=bg_token)
        try:
            self.sel_btn.configure(
                bg_token=bg_token,
                kind='primary' if is_sel else 'secondary',
                size=12 if is_sel else 10,
                bold=is_sel,
                text_color=WHITE if is_sel else TEXT_PRI,
                text=(self._selected_text if is_sel else self._select_text))
            self.preview_btn.configure(bg_token=bg_token)
        except tk.TclError:
            pass
        self.apply_theme()

    def apply_theme(self):
        mode = _mode()
        bg = resolve(self._bg_token, mode)
        border = resolve(self._border_token, mode)
        try:
            tk.Frame.configure(self, bg=bg, highlightbackground=border,
                               highlightcolor=border)
        except tk.TclError:
            return
        for w in (self.thumb_holder, self.thumb_label, *self._frames,
                  self.title_label, self.sel_btn, self.preview_btn):
            try:
                w.apply_theme()
            except tk.TclError:
                pass


# ── browse tab chrome ────────────────────────────────────────────────
class BrowseView(tk.Frame):
    """Native-Tk build of the browse tab (toolbar, actions, panes, pager)."""

    def __init__(self, master, *, site_key, site_values, on_site_change,
                 on_cat_change, on_search, on_open_hanime_filters,
                 on_download_selected, on_add_to_queue,
                 on_select_all_results, on_select_all_on_page,
                 on_clear_selection, on_first_page, on_prev_page,
                 on_next_page, on_jump_to_page):
        self._themed = []
        self._appearance_cb = None
        super().__init__(master, bg=resolve(BG_DARK), highlightthickness=0, bd=0)

        # ── Two-level workspace toolbar ─────────────────────────────
        top = self._frame(self, bg_token=BG_SECTION)
        top.pack(fill='x')

        filters = self._frame(top, bg_token=BG_SECTION)
        filters.pack(fill='x', padx=_px(self, 20),
                     pady=(_px(self, 10), _px(self, 6)))
        filters.grid_columnconfigure(1, weight=1)
        facets = self._frame(filters, bg_token=BG_SECTION)
        facets.grid(row=0, column=0, sticky='w')
        query = self._frame(filters, bg_token=BG_SECTION)
        query.grid(row=0, column=1, sticky='ew',
                   padx=(_px(filters, 10), 0))

        self.site_var = tk.StringVar(value=site_key)
        self.site_menu = self.register(FlatSegmented(
            facets, values=site_values, variable=self.site_var,
            command=on_site_change, height=36, bg_token=BG_SECTION,
            size=11, bold=True))
        self.site_menu.pack(side='left')

        self.cat_var = tk.StringVar(value=T('loading_browse'))
        self.cat_menu = self.register(FlatDropdown(
            facets, values=[T('loading_browse')], variable=self.cat_var,
            command=on_cat_change, width=190, height=36,
            parent_bg=BG_SECTION, bg_token=BG_INPUT, size=11))
        self.cat_menu.pack(side='left', padx=(_px(facets, 10), 0))

        self.hanime_filter_box = self._frame(facets, bg_token=BG_SECTION)
        self.hanime_filter_btn = self._button(
            self.hanime_filter_box, T('hanime_filter_button'),
            on_open_hanime_filters, width=112, height=36,
            kind='secondary', bg_token=BG_SECTION, size=12, bold=True)
        self.hanime_filter_btn.pack()

        self.search_var = tk.StringVar()
        search_holder = self.register(FlatFrame(
            query, bg_token=BG_INPUT, width=_px(query, 280),
            height=_px(query, 36)))
        search_holder.pack_propagate(False)
        self.search_entry = self.register(FlatEntry(
            search_holder, var=self.search_var,
            placeholder=T('search_placeholder'), size=11,
            bg_token=BG_INPUT, fg_token=TEXT_PRI, border_token=BORDER))
        self.search_entry.pack(fill='both', expand=True)
        self.search_entry.bind('<Return>', lambda e: on_search())
        self._button(query, T('search_btn'), on_search, width=76,
                     height=36, kind='primary', bg_token=BG_SECTION,
                     size=11, bold=True, text_color=WHITE).pack(side='right')
        search_holder.pack(side='left', fill='x', expand=True,
                           padx=(0, _px(query, 8)))

        # Measured control widths drive the responsive breakpoint without
        # rebuilding any inputs, mirroring the previous reflow logic.
        compact = None

        def reflow_filters(_event):
            nonlocal compact
            needed = (facets.winfo_reqwidth() + query.winfo_reqwidth()
                      + _px(filters, 10))
            stacked = filters.winfo_width() < needed
            if stacked == compact:
                return
            compact = stacked
            query.grid(row=int(stacked), column=0 if stacked else 1,
                       columnspan=2 if stacked else 1, sticky='ew',
                       padx=0 if stacked else (_px(filters, 10), 0),
                       pady=(_px(filters, 6), 0) if stacked else 0)

        filters.bind('<Configure>', reflow_filters, add='+')
        facets.bind('<Configure>', reflow_filters, add='+')

        actions = self._frame(top, bg_token=BG_SECTION)
        actions.pack(fill='x', padx=_px(self, 20),
                     pady=(0, _px(self, 10)))
        self.sel_lbl = self._label(
            actions, text=f'0 {T("selected")}', color=TEXT_SEC, size=11,
            bold=True, bg_token=BG_SECTION)
        self.sel_lbl.pack(side='left')
        self._button(actions, T('download_selected'), on_download_selected,
                     width=128, height=34, kind='primary',
                     bg_token=BG_SECTION, size=11, bold=True,
                     text_color=WHITE).pack(side='right', padx=(_px(actions, 8), 0))
        self._button(actions, T('add_to_queue'), on_add_to_queue, width=104,
                     height=34, kind='secondary', bg_token=BG_SECTION,
                     size=11).pack(side='right')
        self._button(actions, T('select_all_results_btn'),
                     on_select_all_results, width=134, height=34,
                     kind='secondary', bg_token=BG_SECTION, size=12).pack(
                         side='right', padx=(0, _px(actions, 8)))
        self._button(actions, T('select_page_btn'), on_select_all_on_page,
                     width=92, height=34, kind='secondary',
                     bg_token=BG_SECTION, size=11).pack(
                         side='right', padx=(0, _px(actions, 8)))
        self._button(actions, T('clear_selection_btn'), on_clear_selection,
                     width=62, height=34, kind='ghost', bg_token=BG_SECTION,
                     size=12, text_color=TEXT_DIM).pack(
                         side='right', padx=(0, _px(actions, 4)))

        # ── Content area: sidebar + grid ────────────────────────────
        content = self._frame(self, bg_token=BG_DARK)
        content.pack(fill='both', expand=True)
        # The old CTkScrollableFrame took 176px of content plus a 16px
        # scrollbar and 1px gap, so the grid started at x=193; keep that
        # footprint (our scrollbar is 12px) so card columns line up as before.
        self.sidebar = NativeScrollArea(content, bg_token=BG_SIDEBAR, width=193)
        self.sidebar.pack(side='left', fill='y')
        self.grid_host = self._frame(content, bg_token=BG_DARK)
        self.grid_host.pack(side='left', fill='both', expand=True)
        self.grid_scroll = NativeScrollArea(self.grid_host, bg_token=BG_DARK)
        self.grid_scroll.pack(fill='both', expand=True)

        # ── Navigation bar ──────────────────────────────────────────
        nav = self.register(FlatFrame(self, bg_token=BG_HEADER,
                                      height=_px(self, 44)))
        nav.pack(fill='x')
        nav.pack_propagate(False)
        nav_inner = self._frame(nav, bg_token=BG_HEADER)
        nav_inner.pack(pady=_px(nav, 6))
        self._button(nav_inner, T('first_page'), on_first_page, width=64,
                     height=30, kind='secondary', bg_token=BG_HEADER,
                     size=13).pack(side='left', padx=_px(nav_inner, 3))
        self._button(nav_inner, T('prev_page'), on_prev_page, width=74,
                     height=30, kind='secondary', bg_token=BG_HEADER,
                     size=13).pack(side='left', padx=_px(nav_inner, 3))
        page_box = self.register(FlatFrame(
            nav_inner, bg_token=BG_HEADER, width=_px(nav_inner, 80),
            height=_px(nav_inner, 28)))
        page_box.pack_propagate(False)
        self.page_lbl = self._label(
            page_box, text=T('page_n', n=1), color=TEXT_PRI, size=12,
            bold=True, bg_token=BG_HEADER, anchor='center', justify='center')
        self.page_lbl.pack(fill='both', expand=True)
        page_box.pack(side='left', padx=_px(nav_inner, 10))
        self._button(nav_inner, T('next_page'), on_next_page, width=74,
                     height=30, kind='primary', bg_token=BG_HEADER, size=13,
                     text_color=WHITE).pack(side='left', padx=_px(nav_inner, 3))

        self.register(FlatFrame(nav_inner, bg_token=BORDER,
                                width=_px(nav_inner, 1))).pack(
                                    side='left', fill='y', pady=_px(nav_inner, 4),
                                    padx=_px(nav_inner, 10))
        self.page_jump_var = tk.StringVar(value='')
        jump_holder = self.register(FlatFrame(
            nav_inner, bg_token=BG_INPUT, width=_px(nav_inner, 50),
            height=_px(nav_inner, 30)))
        jump_holder.pack_propagate(False)
        jump_entry = self.register(FlatEntry(
            jump_holder, var=self.page_jump_var, placeholder='#',
            size=13, bg_token=BG_INPUT, fg_token=TEXT_PRI,
            border_token=BORDER, justify='center'))
        jump_entry.pack(fill='both', expand=True)
        jump_entry.bind('<Return>', lambda e: on_jump_to_page())
        jump_holder.pack(side='left', padx=_px(nav_inner, 3))
        self._button(nav_inner, T('go_btn'), on_jump_to_page, width=40,
                     height=30, kind='secondary', bg_token=BG_HEADER,
                     size=13).pack(side='left', padx=_px(nav_inner, 3))

        if _CTkAppearanceTracker is not None:
            try:
                self._appearance_cb = self._on_appearance_changed
                _CTkAppearanceTracker.add(self._appearance_cb, self)
            except Exception:
                self._appearance_cb = None

    # ── theme registry ──────────────────────────────────────────────
    def register(self, widget):
        self._themed.append(widget)
        return widget

    def _frame(self, parent, *, bg_token=BG_SECTION, **kw):
        return self.register(FlatFrame(parent, bg_token=bg_token, **kw))

    def _label(self, parent, text='', *, color=TEXT_PRI, size=11, bold=False,
               bg_token=BG_SECTION, **kw):
        return self.register(ThemedLabel(
            parent, text=text, text_color=color, bg_token=bg_token,
            font=px_font(parent, size, bold), **kw))

    def _button(self, parent, text, command, *, width, height,
                kind='secondary', bg_token=BG_SECTION, size=11, bold=False,
                text_color=None):
        return self.register(CanvasButton(
            parent, text=text, command=command, width=width, height=height,
            kind=kind, bg_token=bg_token, size=size, bold=bold,
            text_color=text_color))

    def _on_appearance_changed(self, _mode_name=None):
        try:
            self.after_idle(self.apply_theme)
        except tk.TclError:
            pass

    def apply_theme(self):
        mode = _mode()
        try:
            tk.Frame.configure(self, bg=resolve(BG_DARK, mode))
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
        if self._appearance_cb is not None and _CTkAppearanceTracker is not None:
            try:
                _CTkAppearanceTracker.remove(self._appearance_cb)
            except Exception:
                pass
            self._appearance_cb = None
        super().destroy()