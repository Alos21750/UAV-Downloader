"""Scroll events may arrive after Tk has unregistered the originating widget."""
import customtkinter as ctk


class ScrollableFrame(ctk.CTkScrollableFrame):
    # While the scrollbar thumb is dragged, Tk moves the embedded content
    # window on every motion event. On Windows the old pixels are not always
    # cleared between those moves, which leaves repeated strips of content
    # ("ghosting") during a fast drag. Keep the thumb responsive but apply
    # canvas scrolls once the drag pauses or ends, so each settled move gets
    # a full repaint.
    DRAG_SETTLE_MS = 90

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._drag_target = None
        self._drag_after_id = None
        self._dragging_scrollbar = False
        try:
            self._scrollbar.configure(command=self._scrollbar_command)
            self._scrollbar.bind(
                '<Button-1>', self._on_scrollbar_press, add=True)
            self._scrollbar.bind(
                '<ButtonRelease-1>', self._on_scrollbar_release, add=True)
        except Exception:
            pass

    def _check_if_valid_scroll(self, widget):
        # Tcl paths have no Python widget ancestry to match to this canvas.
        if isinstance(widget, str):
            return False
        return super()._check_if_valid_scroll(widget)

    def _apply_scroll(self, args):
        if not self.winfo_exists():
            return
        try:
            if getattr(self, '_orientation', 'vertical') == 'horizontal':
                self._parent_canvas.xview(*args)
            else:
                self._parent_canvas.yview(*args)
        except Exception:
            pass

    def _scrollbar_command(self, *args):
        if args and args[0] == 'moveto' and self._dragging_scrollbar:
            self._drag_target = args
            if self._drag_after_id is not None:
                try:
                    self.after_cancel(self._drag_after_id)
                except Exception:
                    pass
            try:
                self._drag_after_id = self.after(
                    self.DRAG_SETTLE_MS, self._flush_drag_scroll)
            except Exception:
                self._drag_after_id = None
                self._flush_drag_scroll()
            return
        self._apply_scroll(args)

    def _on_scrollbar_press(self, _event=None):
        self._dragging_scrollbar = True

    def _on_scrollbar_release(self, _event=None):
        self._dragging_scrollbar = False
        if self._drag_after_id is not None:
            try:
                self.after_cancel(self._drag_after_id)
            except Exception:
                pass
            self._drag_after_id = None
        if self._drag_target is not None:
            # Let Tk finish the release event before moving the content once.
            try:
                self.after_idle(self._flush_drag_scroll)
            except Exception:
                self._flush_drag_scroll()

    def _flush_drag_scroll(self):
        self._drag_after_id = None
        args = self._drag_target
        self._drag_target = None
        if args is not None:
            self._apply_scroll(args)
