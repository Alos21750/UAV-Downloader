"""Lightweight, shared UI for local-first subtitle translation settings."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox
from typing import Callable, Optional

from uav_downloader.i18n.locales import T
from uav_downloader.subtitles.settings import (
    ANTHROPIC,
    GEMINI,
    LOCAL,
    OPENAI,
    OPENAI_COMPATIBLE,
    TranslationSettings,
    TranslationSettingsError,
    clear_translation_api_key,
    get_translation_settings,
    save_translation_profile,
)
from uav_downloader.ui.appearance import AppearanceModeTracker
from uav_downloader.ui.settings_view import (
    CanvasButton, Card, FlatDropdown, FlatEntry, FlatFrame, NativeScrollArea,
    ThemedLabel, _px, _scale, px_font, resolve,
)
from uav_downloader.ui.theme import (
    BG_CARD,
    BG_DARK,
    BG_INPUT,
    BORDER,
    BORDER_CARD,
    BORDER_HOVER,
    CONTROL_RADIUS,
    SUCCESS,
    TEXT_DIM,
    TEXT_PRI,
    TEXT_SEC,
    WARNING,
    WHITE,
)


_PROVIDER_ORDER = (
    LOCAL,
    OPENAI,
    ANTHROPIC,
    GEMINI,
    OPENAI_COMPATIBLE,
)
_PROVIDER_LABEL_KEYS = {
    LOCAL: "translation_provider_local",
    OPENAI: "translation_provider_openai",
    ANTHROPIC: "translation_provider_anthropic",
    GEMINI: "translation_provider_gemini",
    OPENAI_COMPATIBLE: "translation_provider_compatible",
}
_DIALOG_TEXT_WRAP = 460
_DIALOG_FIELD_HELP_WRAP = 330
_DIALOG_INLINE_WRAP = 480

# OpenAI-compatible providers accept a complete Chat Completions endpoint.
# Models stay editable because availability differs by account and installation.
_COMPATIBLE_PRESETS = {
    "DeepSeek": (
        "https://api.deepseek.com/chat/completions",
        "deepseek-v4-flash",
    ),
    "OpenRouter": (
        "https://openrouter.ai/api/v1/chat/completions",
        "openai/gpt-4.1-mini",
    ),
    "Groq": (
        "https://api.groq.com/openai/v1/chat/completions",
        "llama-3.3-70b-versatile",
    ),
    "Ollama": (
        "http://127.0.0.1:11434/v1/chat/completions",
        "your-installed-model",
    ),
    "LiteLLM": (
        "http://127.0.0.1:4000/v1/chat/completions",
        "your-model",
    ),
}


def provider_display_name(provider: str) -> str:
    """Return a localized, stable display name for a provider id."""
    return T(_PROVIDER_LABEL_KEYS.get(provider, "translation_provider_local"))


def translation_provider_summary(*, short: bool = False) -> str:
    """Describe the selected provider without exposing credentials or URLs."""
    settings = get_translation_settings()
    name = provider_display_name(settings.provider)
    if settings.provider == LOCAL:
        return (
            T("translation_provider_summary_local_short")
            if short
            else T("translation_provider_summary_local")
        )
    if short:
        return name
    if settings.api_key_source == "environment":
        state = T("translation_key_state_environment_short")
    elif settings.api_key_source == "protected":
        state = T("translation_key_state_saved_short")
    elif settings.provider == OPENAI_COMPATIBLE:
        state = T("translation_key_state_optional_short")
    else:
        state = T("translation_key_state_missing_short")
    return T("translation_provider_summary_cloud", provider=name, state=state)


def translation_failure_message(error: object) -> str:
    """Add a localized Local fallback hint without exposing profile details."""
    message = str(error or "").strip()
    try:
        uses_api = get_translation_settings().uses_api
    except Exception:
        uses_api = False
    if not uses_api:
        return message
    hint = T("translation_api_failure_local_hint")
    return f"{message} {hint}".strip()


def _provider_labels() -> list[str]:
    return [provider_display_name(provider) for provider in _PROVIDER_ORDER]


def _provider_from_label(label: str) -> str:
    by_label = {
        provider_display_name(provider): provider
        for provider in _PROVIDER_ORDER
    }
    return by_label.get(str(label or ""), LOCAL)


class TranslationSettingsDialog(tk.Toplevel):
    """Modal translation provider editor shared by both desktop entrypoints."""

    def __init__(
        self,
        parent,
        *,
        on_saved: Optional[Callable[[], None]] = None,
    ):
        super().__init__(parent)
        self._on_saved = on_saved
        self._provider = get_translation_settings().provider
        self._key_source = "none"
        self._themed = []
        self._appearance_cb = None

        self.title(T("translation_dialog_title"))
        self.configure(bg=resolve(BG_DARK))
        self.geometry(self._initial_geometry(parent))
        self.minsize(_px(self, 600), _px(self, 520))
        self.transient(parent)
        self.protocol("WM_DELETE_WINDOW", self.destroy)

        self._build()
        self._load_provider(self._provider)
        try:
            self._appearance_cb = self._on_appearance_changed
            AppearanceModeTracker.add(self._appearance_cb, self)
        except Exception:
            self._appearance_cb = None
        self.after_idle(self._finish_open)

    def _initial_geometry(self, parent) -> str:
        try:
            scale = max(_scale(self), 0.5)
            screen_w = int(parent.winfo_screenwidth() / scale)
            screen_h = int(parent.winfo_screenheight() / scale)
        except (AttributeError, tk.TclError):
            scale, screen_w, screen_h = 1.0, 1280, 800
        width = min(720, max(600, screen_w - 48))
        height = min(720, max(520, screen_h - 80))
        # Match CTkToplevel's DPI scaling: geometry is expressed in logical
        # pixels while the native widgets below scale with ``_px``.
        self._target_width = int(round(width * scale))
        self._target_height = int(round(height * scale))
        return f"{self._target_width}x{self._target_height}"

    def _finish_open(self):
        try:
            self.update_idletasks()
            # ``after_idle`` can fire before the window is mapped; winfo_width()
            # is still 1 then, which would mis-center the dialog off-screen.
            width = max(self.winfo_width(), getattr(self, "_target_width", 1))
            height = max(self.winfo_height(), getattr(self, "_target_height", 1))
            x = max(0, (self.winfo_screenwidth() - width) // 2)
            y = max(0, (self.winfo_screenheight() - height) // 3)
            self.geometry(f"+{x}+{y}")
            self.grab_set()
            self.focus_force()
        except tk.TclError:
            pass

    # ── native widget helpers ───────────────────────────────────────
    def _reg(self, widget):
        self._themed.append(widget)
        return widget

    def _frame(self, parent, *, bg_token=BG_CARD, **kw):
        return self._reg(FlatFrame(parent, bg_token=bg_token, **kw))

    def _label(self, parent, text="", *, color=TEXT_SEC, size=10, bold=False,
               bg_token=BG_CARD, wrap=0, justify="left", anchor="w", **kw):
        return self._reg(ThemedLabel(
            parent, text=text, text_color=color, bg_token=bg_token,
            font=px_font(self, size, bold),
            wraplength=_px(self, wrap) if wrap else 0,
            justify=justify, anchor=anchor, **kw))

    def _button(self, parent, text, command, *, width=98, height=38,
                kind="secondary", bg_token=BG_CARD, size=10, bold=False,
                text_color=None):
        return self._reg(CanvasButton(
            parent, text=text, command=command, width=width, height=height,
            kind=kind, bg_token=bg_token, size=size, bold=bold,
            text_color=text_color, radius=CONTROL_RADIUS))

    def _entry(self, parent, var, *, height=36, **kw):
        box = self._frame(parent, bg_token=BG_INPUT,
                          height=_px(self, height))
        box.pack_propagate(False)
        entry = self._reg(FlatEntry(
            box, var=var, bg_token=BG_INPUT, fg_token=TEXT_PRI,
            border_token=BORDER, size=10, **kw))
        entry.pack(fill="both", expand=True)
        return box, entry

    def _dropdown(self, parent, *, variable, values, command=None,
                  width=180, height=36, parent_bg=BG_CARD, size=10):
        return self._reg(FlatDropdown(
            parent, values=values, variable=variable, command=command,
            width=width, height=height, parent_bg=parent_bg,
            bg_token=BG_INPUT, size=size))

    def _card(self, parent):
        return self._reg(Card(parent, bg_token=BG_CARD,
                              border_token=BORDER_CARD))

    def _on_appearance_changed(self, _mode_name=None):
        try:
            self.after_idle(self._apply_theme)
        except tk.TclError:
            pass

    def _apply_theme(self):
        try:
            self.configure(bg=resolve(BG_DARK))
        except tk.TclError:
            return
        alive = []
        for widget in list(self._themed):
            try:
                if widget.winfo_exists():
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

    def _build(self):
        header = self._frame(self, bg_token=BG_CARD, height=_px(self, 82))
        header.pack(fill="x")
        header.pack_propagate(False)
        self._label(header, T("translation_dialog_title"),
                    color=TEXT_PRI, size=18, bold=True,
                    bg_token=BG_CARD, anchor="w").pack(
                        anchor="w", padx=_px(self, 24), pady=(_px(self, 15), _px(self, 2)))
        self._label(header, T("translation_dialog_subtitle"),
                    color=TEXT_DIM, size=10, bg_token=BG_CARD).pack(
                        anchor="w", padx=_px(self, 24))

        body = NativeScrollArea(self, bg_token=BG_DARK)
        body.pack(fill="both", expand=True)
        content = self._frame(body.content, bg_token=BG_DARK)
        content.pack(fill="x", padx=_px(self, 24), pady=_px(self, 20))

        source_card = self._card(content)
        source_card.pack(fill="x")
        self._label(source_card, T("translation_source_title"),
                    color=TEXT_PRI, size=13, bold=True,
                    bg_token=BG_CARD).pack(
                        anchor="w", padx=_px(self, 18), pady=(_px(self, 16), _px(self, 3)))
        self._label(source_card, T("translation_source_desc"),
                    color=TEXT_DIM, size=10, bg_token=BG_CARD,
                    wrap=_DIALOG_TEXT_WRAP).pack(
                        anchor="w", padx=_px(self, 18), pady=(0, _px(self, 12)))

        self._provider_var = tk.StringVar()
        provider_menu = self._dropdown(
            source_card, variable=self._provider_var,
            values=_provider_labels(), command=self._on_provider_change,
            width=420, height=38, parent_bg=BG_CARD, size=11)
        provider_menu.pack(fill="x", padx=_px(self, 18), pady=(0, _px(self, 18)))

        self._local_card = self._card(content)
        self._label(self._local_card, T("translation_local_title"),
                    color=TEXT_PRI, size=13, bold=True,
                    bg_token=BG_CARD).pack(
                        anchor="w", padx=_px(self, 18), pady=(_px(self, 16), _px(self, 4)))
        self._label(self._local_card, T("translation_local_desc"),
                    color=TEXT_SEC, size=10, bg_token=BG_CARD,
                    wrap=_DIALOG_TEXT_WRAP).pack(
                        anchor="w", padx=_px(self, 18), pady=(0, _px(self, 16)))

        self._cloud_card = self._card(content)
        self._cloud_card.grid_columnconfigure(0, minsize=_px(self, 118))
        self._cloud_card.grid_columnconfigure(1, weight=1)

        self._label(self._cloud_card, T("translation_cloud_privacy"),
                    color=TEXT_PRI, size=10, bold=True,
                    bg_token=BG_CARD, wrap=_DIALOG_TEXT_WRAP).grid(
                        row=0, column=0, columnspan=3, sticky="w",
                        padx=_px(self, 18), pady=(_px(self, 16), _px(self, 4)))
        self._label(self._cloud_card, T("translation_cloud_policy_notice"),
                    color=WARNING, size=9, bg_token=BG_CARD,
                    wrap=_DIALOG_TEXT_WRAP).grid(
                        row=1, column=0, columnspan=3, sticky="w",
                        padx=_px(self, 18), pady=(0, _px(self, 14)))

        self._url_label = self._label(
            self._cloud_card, T("translation_base_url_label"),
            color=TEXT_SEC, size=10, bold=True, bg_token=BG_CARD)
        self._url_label.grid(
            row=2, column=0, sticky="w", padx=(_px(self, 18), _px(self, 8)),
            pady=_px(self, 5))
        self._base_url_var = tk.StringVar()
        url_box, self._base_url_entry = self._entry(
            self._cloud_card, self._base_url_var, height=36)
        url_box.grid(
            row=2, column=1, columnspan=2, sticky="ew",
            padx=(0, _px(self, 18)), pady=_px(self, 5))

        self._label(self._cloud_card, T("translation_model_label"),
                    color=TEXT_SEC, size=10, bold=True,
                    bg_token=BG_CARD).grid(
                        row=3, column=0, sticky="w",
                        padx=(_px(self, 18), _px(self, 8)), pady=_px(self, 5))
        self._model_var = tk.StringVar()
        model_box, _model_entry = self._entry(
            self._cloud_card, self._model_var, height=36)
        model_box.grid(
            row=3, column=1, columnspan=2, sticky="ew",
            padx=(0, _px(self, 18)), pady=_px(self, 5))

        self._label(self._cloud_card, T("translation_api_key_label"),
                    color=TEXT_SEC, size=10, bold=True,
                    bg_token=BG_CARD).grid(
                        row=4, column=0, sticky="w",
                        padx=(_px(self, 18), _px(self, 8)), pady=_px(self, 5))
        self._api_key_var = tk.StringVar()
        key_box, self._api_key_entry = self._entry(
            self._cloud_card, self._api_key_var, height=36,
            placeholder=T("translation_api_key_placeholder"), show="•")
        key_box.grid(row=4, column=1, sticky="ew",
                     padx=(0, _px(self, 8)), pady=_px(self, 5))
        self._clear_key_btn = self._button(
            self._cloud_card, T("translation_clear_key"), self._clear_key,
            width=78, height=34, bg_token=BG_CARD, size=9,
            text_color=TEXT_SEC)
        self._clear_key_btn.grid(
            row=4, column=2, sticky="e", padx=(0, _px(self, 18)),
            pady=_px(self, 5))

        self._key_status = self._label(
            self._cloud_card, "", color=TEXT_DIM, size=9,
            bg_token=BG_CARD, wrap=_DIALOG_FIELD_HELP_WRAP)
        self._key_status.grid(
            row=5, column=1, columnspan=2, sticky="w",
            padx=(0, _px(self, 18)), pady=(0, _px(self, 7)))

        self._compatible_frame = self._frame(
            self._cloud_card, bg_token=BG_CARD)
        self._compatible_frame.grid_columnconfigure(0, minsize=_px(self, 118))
        self._compatible_frame.grid_columnconfigure(1, weight=1)
        self._label(self._compatible_frame, T("translation_compatible_preset"),
                    color=TEXT_SEC, size=10, bold=True,
                    bg_token=BG_CARD).grid(
                        row=0, column=0, sticky="w",
                        padx=(0, _px(self, 8)), pady=_px(self, 5))
        self._preset_var = tk.StringVar(
            value=T("translation_compatible_custom"))
        preset_menu = self._dropdown(
            self._compatible_frame, variable=self._preset_var,
            values=[T("translation_compatible_custom"), *_COMPATIBLE_PRESETS.keys()],
            command=self._on_preset, width=260, height=34,
            parent_bg=BG_CARD, size=10)
        preset_menu.grid(row=0, column=1, sticky="ew", pady=_px(self, 5))
        self._label(self._compatible_frame, T("translation_compatible_help"),
                    color=TEXT_DIM, size=9, bg_token=BG_CARD,
                    wrap=_DIALOG_FIELD_HELP_WRAP).grid(
                        row=1, column=1, sticky="w", pady=(0, _px(self, 6)))
        self._compatible_frame.grid(
            row=6, column=0, columnspan=3, sticky="ew",
            padx=_px(self, 18), pady=(0, _px(self, 8)))

        self._inline_status = self._label(
            content, "", color=TEXT_DIM, size=10, bold=True,
            bg_token=BG_DARK, wrap=_DIALOG_INLINE_WRAP)
        self._inline_status.pack(anchor="w", pady=(_px(self, 12), 0))

        footer = self._frame(self, bg_token=BG_CARD)
        footer.pack(fill="x")
        self._button(footer, T("translation_close"), self.destroy,
                     width=98, height=38, bg_token=BG_CARD, size=10,
                     text_color=TEXT_PRI).pack(
                         side="right", padx=(_px(self, 8), _px(self, 20)),
                         pady=_px(self, 14))
        self._save_btn = self._button(
            footer, T("translation_save_replace"), self._save,
            width=142, height=38, kind="primary", bg_token=BG_CARD,
            size=10, bold=True, text_color=WHITE)
        self._save_btn.pack(side="right", pady=_px(self, 14))

    def _on_provider_change(self, label: str):
        self._load_provider(_provider_from_label(label))

    def _load_provider(self, provider: str):
        self._provider = provider
        settings = get_translation_settings(provider)
        self._key_source = settings.api_key_source
        self._provider_var.set(provider_display_name(provider))
        self._api_key_var.set("")  # Never decrypt a stored key into the UI.
        self._inline_status.configure(text="")

        if provider == LOCAL:
            self._cloud_card.pack_forget()
            self._local_card.pack(
                fill="x", pady=(_px(self, 14), 0), before=self._inline_status)
            self._save_btn.configure(text=T("translation_use_local"))
            return

        self._local_card.pack_forget()
        self._cloud_card.pack(
            fill="x", pady=(_px(self, 14), 0), before=self._inline_status)
        self._save_btn.configure(text=T("translation_save_replace"))
        self._base_url_var.set(settings.base_url)
        self._model_var.set(settings.model)
        compatible = provider == OPENAI_COMPATIBLE
        # Official provider credentials must go only to their official
        # endpoint. Custom endpoints belong under OpenAI-compatible.
        self._base_url_entry.configure(
            state="normal" if compatible else "disabled")
        self._url_label.configure(
            text=T(
                "translation_chat_endpoint_label"
                if compatible else "translation_base_url_label"))
        if compatible:
            self._compatible_frame.grid()
        else:
            self._compatible_frame.grid_remove()
        self._refresh_key_status(settings)

    def _refresh_key_status(self, settings: TranslationSettings):
        self._key_source = settings.api_key_source
        if settings.api_key_source == "environment":
            text = T("translation_key_state_environment")
            color = SUCCESS
            self._clear_key_btn.configure(state="disabled")
        elif settings.api_key_source == "protected":
            text = T("translation_key_state_saved")
            color = SUCCESS
            self._clear_key_btn.configure(state="normal")
        elif settings.provider == OPENAI_COMPATIBLE:
            text = T("translation_key_state_optional")
            color = TEXT_DIM
            self._clear_key_btn.configure(state="normal")
        else:
            text = T("translation_key_state_missing")
            color = WARNING
            self._clear_key_btn.configure(state="normal")
        self._key_status.configure(text=text, text_color=color)

    def _on_preset(self, preset: str):
        values = _COMPATIBLE_PRESETS.get(preset)
        if values is None:
            return
        endpoint, model = values
        self._base_url_var.set(endpoint)
        self._model_var.set(model)

    def _clear_key(self):
        try:
            settings = clear_translation_api_key(self._provider)
        except TranslationSettingsError as exc:
            messagebox.showerror(
                T("translation_error_title"), str(exc), parent=self)
            return
        self._api_key_var.set("")
        self._refresh_key_status(settings)
        self._inline_status.configure(
            text=T("translation_key_cleared"), text_color=SUCCESS)
        if self._on_saved:
            self._on_saved()

    def _save(self):
        if self._provider == LOCAL:
            try:
                save_translation_profile(LOCAL)
            except TranslationSettingsError as exc:
                messagebox.showerror(
                    T("translation_error_title"), str(exc), parent=self)
                return
            self._inline_status.configure(
                text=T("translation_saved_local"), text_color=SUCCESS)
            if self._on_saved:
                self._on_saved()
            return

        candidate_key = self._api_key_var.get().strip()
        if (
            self._provider != OPENAI_COMPATIBLE
            and not candidate_key
            and self._key_source == "none"
        ):
            messagebox.showerror(
                T("translation_error_title"),
                T("translation_api_key_required"),
                parent=self,
            )
            return
        try:
            settings = save_translation_profile(
                self._provider,
                base_url=self._base_url_var.get(),
                model=self._model_var.get(),
                api_key=(candidate_key if candidate_key else None),
            )
        except TranslationSettingsError as exc:
            messagebox.showerror(
                T("translation_error_title"), str(exc), parent=self)
            return
        self._api_key_var.set("")
        self._refresh_key_status(settings)
        self._inline_status.configure(
            text=T("translation_saved_cloud"), text_color=SUCCESS)
        if self._on_saved:
            self._on_saved()


def open_translation_settings_dialog(parent, *, on_saved=None):
    """Open one provider settings dialog per parent window."""
    existing = getattr(parent, "_translation_settings_dialog", None)
    try:
        if existing is not None and existing.winfo_exists():
            existing.deiconify()
            existing.lift()
            existing.focus_force()
            return existing
    except tk.TclError:
        pass

    dialog = TranslationSettingsDialog(parent, on_saved=on_saved)
    parent._translation_settings_dialog = dialog

    def _forget(_event=None):
        if getattr(parent, "_translation_settings_dialog", None) is dialog:
            parent._translation_settings_dialog = None

    dialog.bind("<Destroy>", _forget, add="+")
    return dialog
