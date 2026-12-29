"""Scroll events may arrive after Tk has unregistered the originating widget."""
import customtkinter as ctk


class ScrollableFrame(ctk.CTkScrollableFrame):
    def _check_if_valid_scroll(self, widget):
        # Tcl paths have no Python widget ancestry to match to this canvas.
        if isinstance(widget, str):
            return False
        checker = getattr(super(), '_check_if_valid_scroll', None)
        if callable(checker):
            return checker(widget)
        # CustomTkinter 5.2 removed the helper; keep the same ancestry guard.
        master = getattr(widget, 'master', None)
        return master is self._parent_canvas or master is self
