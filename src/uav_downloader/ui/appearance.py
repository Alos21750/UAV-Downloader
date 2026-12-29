#!/usr/bin/env python
# coding: utf-8
"""Native appearance-mode and DPI helpers for the Tk widgets.

The native views used to borrow ``customtkinter`` just for three things:
light/dark resolution, change notifications, and widget scaling.  Keeping
those helpers dependency-free lets the Browser executable drop
``customtkinter``/``darkdetect`` from its import graph and archive.
"""
from __future__ import annotations

import subprocess
import sys

_VALID_MODES = ('system', 'light', 'dark')
_mode = 'system'
_resolved = 'dark'
_listeners: list[tuple[object, object | None]] = []


def normalize_theme_mode(mode) -> str:
    value = str(mode or '').strip().lower()
    return value if value in _VALID_MODES else 'system'


def _system_mode() -> str:
    if sys.platform.startswith('win'):
        try:
            import winreg
            with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER,
                    r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as key:
                light, _kind = winreg.QueryValueEx(key, 'AppsUseLightTheme')
                return 'light' if int(light) else 'dark'
        except Exception:
            return 'dark'
    if sys.platform == 'darwin':
        try:
            out = subprocess.check_output(
                ['defaults', 'read', '-g', 'AppleInterfaceStyle'],
                stderr=subprocess.DEVNULL, text=True).strip().lower()
            return 'dark' if out == 'dark' else 'light'
        except Exception:
            # AppleInterfaceStyle is absent in the default light appearance.
            return 'light'
    return 'dark'


def resolve_theme_mode(mode=None) -> str:
    selected = normalize_theme_mode(_mode if mode is None else mode)
    if selected == 'system':
        return _system_mode()
    return selected


def get_theme_mode() -> str:
    """Return the selected mode: ``system``, ``light`` or ``dark``."""
    return _mode


def get_appearance_mode() -> str:
    """Return the resolved mode using CustomTkinter's ``Light``/``Dark`` names."""
    return 'Light' if _resolved == 'light' else 'Dark'


def set_appearance_mode(mode) -> str:
    """Apply a theme mode and notify every registered native view."""
    global _mode, _resolved
    _mode = normalize_theme_mode(mode)
    new_resolved = resolve_theme_mode(_mode)
    changed = new_resolved != _resolved
    _resolved = new_resolved
    if changed:
        notify_listeners()
    return 'Light' if _resolved == 'light' else 'Dark'


def notify_listeners() -> None:
    for callback, _widget in list(_listeners):
        try:
            callback(_resolved)
        except TypeError:
            try:
                callback()
            except Exception:
                pass
        except Exception:
            pass


class AppearanceModeTracker:
    """Drop-in replacement for CTk's tracker used by the native views."""

    @staticmethod
    def add(callback, widget=None) -> None:
        if callback is None:
            return
        for existing, _widget in _listeners:
            if existing == callback:
                return
        _listeners.append((callback, widget))

    @staticmethod
    def remove(callback, widget=None) -> None:
        for index, (existing, _widget) in enumerate(list(_listeners)):
            if existing == callback:
                try:
                    _listeners.pop(index)
                except ValueError:
                    pass
                return
        # Bound method identity changes between accesses; fall back to equality
        # against the currently stored callback objects.
        _listeners[:] = [
            entry for entry in _listeners if entry[0] != callback
        ]

    @staticmethod
    def get_mode() -> str:
        return get_appearance_mode()


def widget_scaling(widget) -> float:
    """Return the DPI scale of ``widget`` without CustomTkinter."""
    try:
        dpi = float(widget.winfo_fpixels('1i'))
        if dpi > 0:
            return dpi / 96.0
    except Exception:
        pass
    return 1.0