#!/usr/bin/env python
# coding: utf-8
"""ttk.Treeview-backed download queue list.

Each job is one native Treeview row instead of ~16 CustomTkinter widgets
(each of which is its own Canvas).  Tk draws only the rows that are actually
on screen and scrolling/layout is handled natively, so the list no longer
needs a per-row widget pool or incremental build budget.

Rows are reconciled in place by URL: a periodic refresh calls
``Treeview.item()`` only for rows whose displayed values changed.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import customtkinter as ctk
from PIL import Image, ImageTk

from uav_downloader.i18n.locales import T
from uav_downloader.ui.settings_view import _px, px_font
from uav_downloader.ui.theme import (
    ACCENT_DIM, BORDER, BORDER_HOVER, BG_CARD, BG_CARD_HOVER, BG_DARK,
    BG_SECTION, TEXT_DIM, TEXT_PRI, TEXT_SEC, color_for_mode,
)

try:  # CustomTkinter >= 5
    from customtkinter.windows.widgets.appearance_mode.appearance_mode_tracker import (
        AppearanceModeTracker,
    )
except Exception:  # pragma: no cover - very old / restructured CTk
    AppearanceModeTracker = None


def _mode() -> str:
    return 'light' if ctk.get_appearance_mode() == 'Light' else 'dark'


class DownloadListView(tk.Frame):
    """Native-Tk download list.

    ``row_formatter(item)`` returns a dict with keys:
      url, values (tuple in ``_COLUMNS`` order), state, thumbnail, site.
    ``on_action(action, url)`` is called for row actions / context menu.
    ``on_thumbnail(url, thumbnail_url, site)`` is called once per new
    thumbnail URL; the caller later invokes ``set_thumbnail(url, PIL.Image)``.
    """

    # (name, width, minwidth, anchor, stretch)
    _COLUMNS = (
        ('state', 96, 72, 'w', False),
        ('title', 260, 140, 'w', True),
        ('detail', 260, 120, 'w', True),
        ('progress', 70, 56, 'e', False),
        ('speed', 140, 80, 'w', False),
        ('retry', 88, 70, 'center', False),
        ('partial', 124, 70, 'center', False),
        ('folder', 32, 32, 'center', False),
        ('remove', 32, 32, 'center', False),
    )
    _HEADING_KEYS = {
        'state': 'dl_col_state', 'title': 'dl_col_title',
        'detail': 'dl_col_detail', 'progress': 'dl_col_progress',
        'speed': 'dl_col_speed', 'retry': 'dl_col_actions',
    }
    _ACTION_COLUMNS = {
        'retry': 'retry', 'partial': 'partial',
        'folder': 'folder', 'remove': 'remove',
    }

    def __init__(self, master, *, row_formatter, on_action,
                 on_thumbnail=None, state_colors=None):
        mode = _mode()
        background = color_for_mode(BG_DARK, mode)
        super().__init__(master, bg=background, highlightthickness=0)
        self._format_row = row_formatter
        self._on_action = on_action
        self._on_thumbnail = on_thumbnail
        self._state_colors = state_colors or {}
        self._mode = mode
        self._tag_names: dict[str, str] = {}
        self._appearance_cb = None

        self._configure_style(mode)

        self._tree = ttk.Treeview(
            self, columns=[c[0] for c in self._COLUMNS],
            show='tree headings', style='DL.Treeview', selectmode='browse')
        self._tree.heading('#0', text='')
        self._tree.column('#0', width=_px(self, 96), minwidth=_px(self, 96),
                          stretch=False, anchor='center')
        for name, width, minwidth, anchor, stretch in self._COLUMNS:
            self._tree.heading(
                name, text=T(self._HEADING_KEYS[name])
                if name in self._HEADING_KEYS else '', anchor=anchor)
            self._tree.column(name, width=_px(self, width),
                              minwidth=_px(self, minwidth),
                              anchor=anchor, stretch=stretch)
        self._tree.grid(row=0, column=0, sticky='nsew')
        self._scrollbar = ttk.Scrollbar(
            self, orient='vertical', command=self._tree.yview,
            style='DL.Vertical.TScrollbar')
        self._scrollbar.grid(row=0, column=1, sticky='ns')
        self._tree.configure(yscrollcommand=self._scrollbar.set)
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._footer = tk.Label(
            self, text='', bg=background,
            fg=color_for_mode(TEXT_DIM, mode), font=px_font(self, 10),
            anchor='w')
        self._footer.grid(row=1, column=0, columnspan=2, sticky='ew',
                          padx=_px(self, 12), pady=(_px(self, 2), _px(self, 8)))
        self._footer.grid_remove()
        self._empty = tk.Label(
            self, text='', bg=background,
            fg=color_for_mode(TEXT_DIM, mode), font=px_font(self, 12),
            justify='center')

        self._order: list[str] = []
        self._rows: dict[str, tuple] = {}
        self._thumb_urls: dict[str, str] = {}
        self._photos: dict[str, ImageTk.PhotoImage] = {}

        self._tree.bind('<Button-1>', self._on_click)
        self._tree.bind('<Double-1>', self._on_double_click)
        self._tree.bind('<Button-3>', self._on_context_menu)
        if AppearanceModeTracker is not None:
            try:
                self._appearance_cb = self._on_appearance_changed
                AppearanceModeTracker.add(self._appearance_cb, self)
            except Exception:
                self._appearance_cb = None

    # ── Theme ───────────────────────────────────────────────────────
    def _configure_style(self, mode):
        background = color_for_mode(BG_DARK, mode)
        style = ttk.Style(self)
        if style.theme_use() != 'clam':
            style.theme_use('clam')
        style.configure(
            'DL.Treeview', background=background, fieldbackground=background,
            foreground=color_for_mode(TEXT_PRI, mode), rowheight=_px(self, 76),
            font=px_font(self, 12), borderwidth=0, relief='flat', indent=0)
        style.layout('DL.Treeview', [('Treeview.treearea', {'sticky': 'nswe'})])
        style.configure(
            'DL.Treeview.Heading', background=color_for_mode(BG_SECTION, mode),
            foreground=color_for_mode(TEXT_SEC, mode),
            font=px_font(self, 11, bold=True), relief='flat', borderwidth=0,
            padding=(_px(self, 8), _px(self, 6)))
        # The clam theme maps heading hover/press to a light default colour;
        # keep the header on the same palette as the rest of the list.
        heading_hover = color_for_mode(BG_CARD_HOVER, mode)
        style.map(
            'DL.Treeview.Heading',
            background=[('active', heading_hover), ('pressed', heading_hover)],
            foreground=[('active', color_for_mode(TEXT_PRI, mode)),
                        ('pressed', color_for_mode(TEXT_PRI, mode))],
            lightcolor=[('active', heading_hover), ('pressed', heading_hover)],
            darkcolor=[('active', heading_hover), ('pressed', heading_hover)],
            relief=[('active', 'flat'), ('pressed', 'flat')])
        style.map(
            'DL.Treeview',
            background=[('selected', color_for_mode(ACCENT_DIM, mode))],
            foreground=[('selected', color_for_mode(TEXT_PRI, mode))])
        style.configure(
            'DL.Vertical.TScrollbar',
            background=color_for_mode(BORDER, mode), troughcolor=background,
            bordercolor=background, arrowcolor=color_for_mode(TEXT_SEC, mode),
            width=_px(self, 14), arrowsize=_px(self, 10),
            lightcolor=color_for_mode(BORDER, mode),
            darkcolor=color_for_mode(BORDER, mode), relief='flat')
        thumb_hover = color_for_mode(BORDER_HOVER, mode)
        style.map(
            'DL.Vertical.TScrollbar',
            background=[('active', thumb_hover), ('pressed', thumb_hover)],
            lightcolor=[('active', thumb_hover), ('pressed', thumb_hover)],
            darkcolor=[('active', thumb_hover), ('pressed', thumb_hover)])

    def _on_appearance_changed(self, _mode_name=None):
        try:
            self.after_idle(self.apply_theme)
        except tk.TclError:
            pass

    def apply_theme(self):
        mode = _mode()
        background = color_for_mode(BG_DARK, mode)
        try:
            tk.Frame.configure(self, bg=background)
            self._configure_style(mode)
            tk.Label.configure(
                self._footer, bg=background,
                fg=color_for_mode(TEXT_DIM, mode))
            tk.Label.configure(
                self._empty, bg=background,
                fg=color_for_mode(TEXT_DIM, mode))
            for state, tag in self._tag_names.items():
                token = self._state_colors.get(state, TEXT_SEC)
                self._tree.tag_configure(
                    tag, foreground=color_for_mode(token, mode))
            self._tree.configure(style='DL.Treeview')
            self._mode = mode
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

    # ── Data reconciliation ─────────────────────────────────────────
    def sync(self, rows: list[dict], *, hidden: int = 0,
             empty_text: str = ''):
        """Reconcile the Treeview with ``rows`` (already formatted)."""
        tree = self._tree
        urls = [row['url'] for row in rows]
        if urls != self._order:
            tree.delete(*tree.get_children())
            keep = set(urls)
            for cache in (self._rows, self._photos, self._thumb_urls):
                for url in list(cache):
                    if url not in keep:
                        cache.pop(url, None)
            for row in rows:
                self._insert(row)
            self._order = urls
        else:
            for row in rows:
                self._sync_row(row)

        if hidden > 0:
            self._footer.configure(text=T('dl_list_more_not_shown', n=hidden))
            self._footer.grid()
        else:
            self._footer.grid_remove()

        if empty_text:
            self._empty.configure(text=empty_text)
            self._empty.place(relx=0.5, rely=0.35, anchor='center')
            self._empty.lift()
        else:
            self._empty.place_forget()

    def clear(self):
        self._tree.delete(*self._tree.get_children())
        self._order = []
        self._rows.clear()
        self._photos.clear()
        self._thumb_urls.clear()

    def _tag_for(self, state: str) -> str:
        if state not in self._tag_names:
            tag = f'state{len(self._tag_names)}'
            self._tag_names[state] = tag
            token = self._state_colors.get(state, TEXT_SEC)
            self._tree.tag_configure(tag, foreground=color_for_mode(
                token, self._mode))
        return self._tag_names[state]

    def _insert(self, row: dict):
        state = row.get('state') or ''
        self._tree.insert(
            '', 'end', iid=row['url'], values=row['values'],
            tags=(self._tag_for(state),))
        photo = self._photos.get(row['url'])
        if photo is not None:
            self._tree.item(row['url'], image=photo)
        self._rows[row['url']] = (tuple(row['values']), state)
        self._maybe_thumbnail(row)

    def _sync_row(self, row: dict):
        url = row['url']
        state = row.get('state') or ''
        key = (tuple(row['values']), state)
        if self._rows.get(url) != key:
            self._tree.item(url, values=row['values'],
                            tags=(self._tag_for(state),))
            self._rows[url] = key
        self._maybe_thumbnail(row)

    def _maybe_thumbnail(self, row: dict):
        thumb = row.get('thumbnail') or ''
        if not thumb or self._on_thumbnail is None:
            return
        if self._thumb_urls.get(row['url']) == thumb:
            return
        self._thumb_urls[row['url']] = thumb
        self._on_thumbnail(row['url'], thumb, row.get('site') or '')

    def set_thumbnail(self, url: str, image):
        """Called from the UI thread once an async thumbnail download ends."""
        if url not in self._rows:
            return
        try:
            size = (_px(self, 80), _px(self, 45))
            photo = ImageTk.PhotoImage(image.resize(size, Image.LANCZOS))
            self._photos[url] = photo
            self._tree.item(url, image=photo)
        except tk.TclError:
            pass

    # ── Interaction ────────────────────────────────────────────────
    def _column_name(self, column_id: str) -> str:
        if not column_id or column_id == '#0':
            return ''
        try:
            return self._COLUMNS[int(column_id[1:]) - 1][0]
        except (ValueError, IndexError):
            return ''

    def _on_click(self, event):
        region = self._tree.identify_region(event.x, event.y)
        if region != 'cell':
            return None
        url = self._tree.identify_row(event.y)
        if not url:
            return None
        action = self._ACTION_COLUMNS.get(
            self._column_name(self._tree.identify_column(event.x)))
        if action:
            self._on_action(action, url)
            return 'break'
        return None

    def _on_double_click(self, event):
        if self._tree.identify_region(event.x, event.y) != 'cell':
            return None
        url = self._tree.identify_row(event.y)
        if not url:
            return None
        if self._ACTION_COLUMNS.get(
                self._column_name(self._tree.identify_column(event.x))):
            return None
        self._on_action('retry', url)
        return 'break'

    def _build_context_menu(self, url):
        """Build the row context menu using the active light/dark palette."""
        mode = _mode()
        menu = tk.Menu(
            self, tearoff=0, bg=color_for_mode(BG_CARD, mode),
            fg=color_for_mode(TEXT_PRI, mode),
            activebackground=color_for_mode(BG_CARD_HOVER, mode),
            activeforeground=color_for_mode(TEXT_PRI, mode),
            disabledforeground=color_for_mode(TEXT_DIM, mode),
            bd=1, relief='flat', activeborderwidth=0,
            font=px_font(self, 12))
        menu.add_command(label=T('dl_menu_default'),
                         command=lambda: self._on_action('retry', url))
        menu.add_command(label=T('partial_export'),
                         command=lambda: self._on_action('partial', url))
        menu.add_command(label=T('dl_menu_folder'),
                         command=lambda: self._on_action('folder', url))
        menu.add_separator()
        menu.add_command(label=T('dl_menu_diagnostics'),
                         command=lambda: self._on_action('diagnostics', url))
        menu.add_command(label=T('dl_menu_remove'),
                         command=lambda: self._on_action('remove', url))
        return menu

    def _on_context_menu(self, event):
        url = self._tree.identify_row(event.y)
        if not url:
            return None
        self._tree.selection_set(url)
        menu = self._build_context_menu(url)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            try:
                menu.grab_release()
            except tk.TclError:
                pass
            menu.destroy()
        return 'break'