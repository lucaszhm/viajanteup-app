# -*- coding: utf-8 -*-
"""Settings window.

Tall enough to need scrolling, so the body is a CTkScrollableFrame and each
section is a card. Saving writes config.json through core.save_config() and
hands the updated dict back to the shell.
"""
import os
from tkinter import messagebox

import customtkinter as ctk

import upload_short as core
from . import theme as T
from .common import PRIVACY_LABELS, valid_time

WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
PROVIDERS = ["gemini", "openai", "anthropic"]


class SettingsDialog(ctk.CTkToplevel):
    def __init__(self, parent, cfg):
        super().__init__(parent)
        self.title("Settings")
        self.configure(fg_color=T.BG_APP)
        self.result = None
        self.cfg = dict(cfg)
        self.transient(parent)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.after(120, self._modal)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.grid(row=0, column=0, sticky="nsew", padx=T.PAD, pady=(T.PAD, 0))
        body.grid_columnconfigure(0, weight=1)

        self._timing(body, 0)
        self._notifications(body, 1)
        self._ai(body, 2)
        self._library(body, 3)
        self._best_times(body, 4)
        self._localization(body, 5)
        self._tiktok(body, 6)
        self._account(body, 7)

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=1, column=0, sticky="e", padx=T.PAD + 4, pady=T.PAD)
        ctk.CTkButton(bar, text="Cancel", command=self.destroy, width=110,
                      corner_radius=T.RADIUS, font=T.F_BODY(),
                      fg_color="transparent", border_width=1,
                      border_color=T.BORDER, text_color=T.TEXT,
                      hover_color=T.BG_HOVER).pack(side="left", padx=(0, 8))
        ctk.CTkButton(bar, text="Save", command=self.on_save, width=130,
                      corner_radius=T.RADIUS, font=T.font(13, "bold"),
                      fg_color=T.ACCENT, hover_color=T.ACCENT_HOV).pack(side="left")

        self.update_idletasks()
        try:
            scale = ctk.ScalingTracker.get_window_scaling(self) or 1.0
        except Exception:
            scale = 1.0
        w, h = 700, min(820, int((parent.winfo_screenheight() - 120) / scale))
        px, py = parent.winfo_rootx(), parent.winfo_rooty()
        pw = parent.winfo_width()
        self.geometry("%dx%d+%d+%d" % (w, h, px + (pw - w) // 2, max(py - 40, 20)))

    def _modal(self):
        try:
            self.grab_set()
        except Exception:
            pass

    # ------------------------------------------------------------- helpers
    def _card(self, parent, row, title):
        card = ctk.CTkFrame(parent, fg_color=T.BG_CARD, corner_radius=T.RADIUS,
                            border_width=1, border_color=T.BORDER)
        card.grid(row=row, column=0, sticky="ew", pady=(0, T.GAP))
        card.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(card, text=title, font=T.F_SECTION(), text_color=T.TEXT,
                     anchor="w").grid(row=0, column=0, columnspan=2, sticky="w",
                                      padx=T.PAD, pady=(T.PAD, 10))
        return card

    def _row(self, card, row, label, widget, hint=None):
        ctk.CTkLabel(card, text=label, font=T.F_BODY(), text_color=T.TEXT,
                     anchor="w").grid(row=row, column=0, sticky="w",
                                      padx=(T.PAD, 10), pady=5)
        widget.grid(row=row, column=1, sticky="e", padx=(0, T.PAD), pady=5)
        if hint:
            ctk.CTkLabel(card, text=hint, font=T.F_SMALL(),
                         text_color=T.TEXT_MUTED, anchor="w").grid(
                row=row + 1, column=0, columnspan=2, sticky="w",
                padx=T.PAD, pady=(0, 4))

    def _entry(self, card, var, width=150, show=None):
        return ctk.CTkEntry(card, textvariable=var, width=width, height=32,
                            corner_radius=T.RADIUS, font=T.F_BODY(),
                            border_color=T.BORDER, show=show)

    def _box(self, card, row, label, value, height=110):
        ctk.CTkLabel(card, text=label, font=T.F_BODY(), text_color=T.TEXT,
                     anchor="w").grid(row=row, column=0, columnspan=2,
                                      sticky="w", padx=T.PAD, pady=(8, 4))
        box = ctk.CTkTextbox(card, height=height, corner_radius=T.RADIUS,
                             font=T.F_BODY(), border_width=1,
                             border_color=T.BORDER, fg_color=T.BG_APP)
        box.grid(row=row + 1, column=0, columnspan=2, sticky="ew",
                 padx=T.PAD, pady=(0, T.GAP))
        box.insert("1.0", value or "")
        return box

    def _switch(self, card, row, text, var, hint=None):
        ctk.CTkSwitch(card, text=text, variable=var, font=T.F_BODY(),
                      text_color=T.TEXT, progress_color=T.ACCENT,
                      button_color="#ffffff").grid(
            row=row, column=0, columnspan=2, sticky="w", padx=T.PAD, pady=6)
        if hint:
            ctk.CTkLabel(card, text=hint, font=T.F_SMALL(),
                         text_color=T.TEXT_MUTED, anchor="w").grid(
                row=row + 1, column=0, columnspan=2, sticky="w",
                padx=T.PAD + 46, pady=(0, 6))

    # ------------------------------------------------------------- secoes
    def _timing(self, parent, row):
        c = self._card(parent, row, "Upload timing & defaults")
        self.lead_var = ctk.StringVar(value=str(self.cfg.get("lead_minutes", 15)))
        self._row(c, 1, "Lead time (minutes before go-live)",
                  self._entry(c, self.lead_var, 90))
        self.fb_var = ctk.StringVar(value=self.cfg.get("fallback_time", "09:00"))
        self._row(c, 2, "Daily fallback time (HH:MM)",
                  self._entry(c, self.fb_var, 90))
        self.priv_var = ctk.StringVar(
            value=self.cfg.get("manifest_default_privacy", "public"))
        self._row(c, 3, "Default visibility for new videos",
                  ctk.CTkOptionMenu(c, variable=self.priv_var,
                                    values=PRIVACY_LABELS, width=150, height=32,
                                    corner_radius=T.RADIUS, font=T.F_BODY(),
                                    fg_color=T.BG_APP, button_color=T.ACCENT,
                                    button_hover_color=T.ACCENT_HOV,
                                    text_color=T.TEXT))
        self.desc = self._box(c, 4, "Default description (new videos inherit this)",
                              self.cfg.get("default_description", ""))
        self.tags_var = ctk.StringVar(
            value=", ".join(self.cfg.get("default_tags", [])))
        self._row(c, 6, "Default tags (comma separated)",
                  self._entry(c, self.tags_var, 280))
        self.comment = self._box(c, 7, "Default pinned comment",
                                 self.cfg.get("default_comment", ""), height=90)

    def _notifications(self, parent, row):
        c = self._card(parent, row, "Phone notifications (optional)")
        self.discord_var = ctk.StringVar(value=self.cfg.get("discord_webhook", ""))
        self._row(c, 1, "Discord webhook URL", self._entry(c, self.discord_var, 300))
        ctk.CTkLabel(c, text="Create a webhook in a Discord channel (Edit channel > "
                             "Integrations > Webhooks) and paste its URL: the app "
                             "posts there when an upload succeeds or fails.",
                     font=T.F_SMALL(), text_color=T.TEXT_MUTED, anchor="w",
                     justify="left", wraplength=600).grid(
            row=2, column=0, columnspan=2, sticky="w", padx=T.PAD, pady=(0, 8))
        self.notify_ok = ctk.BooleanVar(
            value=bool(self.cfg.get("notify_on_success", True)))
        self._switch(c, 6, "Ping me on success", self.notify_ok)
        self.notify_fail = ctk.BooleanVar(
            value=bool(self.cfg.get("notify_on_failure", True)))
        self._switch(c, 7, "Ping me on failure", self.notify_fail,
                     hint="Failed uploads and accounts that need to be "
                          "connected again.")

    def _ai(self, parent, row):
        c = self._card(parent, row, "AI Optimize")
        self.ai_provider_var = ctk.StringVar(
            value=self.cfg.get("ai_provider", "gemini"))
        self._row(c, 1, "Provider",
                  ctk.CTkOptionMenu(c, variable=self.ai_provider_var,
                                    values=PROVIDERS, width=150, height=32,
                                    corner_radius=T.RADIUS, font=T.F_BODY(),
                                    fg_color=T.BG_APP, button_color=T.ACCENT,
                                    button_hover_color=T.ACCENT_HOV,
                                    text_color=T.TEXT))
        self.ai_key_var = ctk.StringVar(value=self.cfg.get("ai_api_key", ""))
        self._row(c, 2, "API key",
                  self._entry(c, self.ai_key_var, 300, show="•"))
        self.ai_model_var = ctk.StringVar(value=self.cfg.get("ai_model", ""))
        self._row(c, 3, "Model", self._entry(c, self.ai_model_var, 300),
                  hint="Prefer rolling aliases like gemini-flash-lite-latest; "
                       "dated free-tier models often return 429.")
        self.ai_ctx = self._box(c, 5, "Channel context (steers every generation)",
                                self.cfg.get("ai_channel_context", ""), height=90)

    def _library(self, parent, row):
        c = self._card(parent, row, "Content library")
        self.dud_age_var = ctk.StringVar(
            value=str(self.cfg.get("dud_min_age_days", 7)))
        self._row(c, 1, "Flag as 'dud' if older than (days)",
                  self._entry(c, self.dud_age_var, 90))
        self.dud_views_var = ctk.StringVar(
            value=str(self.cfg.get("dud_view_threshold", 300)))
        self._row(c, 2, "...and views below", self._entry(c, self.dud_views_var, 90))
        self.requeue_ai = ctk.BooleanVar(
            value=bool(self.cfg.get("requeue_ai_metadata", True)))
        self._switch(c, 3, "Write a fresh AI title when re-queueing",
                     self.requeue_ai,
                     hint="A recycled video only gets a second shot with a "
                          "different angle.")

    def _best_times(self, parent, row):
        c = self._card(parent, row, "Best time to post")
        self.best_enabled = ctk.BooleanVar(
            value=bool(self.cfg.get("best_time_enabled")))
        self._switch(c, 1, "Set each video's go-live time by weekday",
                     self.best_enabled,
                     hint="Overrides the fixed default time.")
        days = ctk.CTkFrame(c, fg_color="transparent")
        days.grid(row=3, column=0, columnspan=2, sticky="w",
                  padx=T.PAD, pady=(4, T.PAD))
        best = self.cfg.get("best_times") or ["18:00"] * 7
        if len(best) != 7:
            best = ["18:00"] * 7
        self.best_time_vars = []
        for i, name in enumerate(WEEKDAYS):
            cell = ctk.CTkFrame(days, fg_color="transparent")
            cell.pack(side="left", padx=(0, 8))
            ctk.CTkLabel(cell, text=name, font=T.F_SMALL(),
                         text_color=T.TEXT_MUTED).pack()
            var = ctk.StringVar(value=best[i])
            ctk.CTkEntry(cell, textvariable=var, width=62, height=32,
                         corner_radius=T.RADIUS, font=T.F_BODY(),
                         justify="center", border_color=T.BORDER).pack()
            self.best_time_vars.append(var)

    def _localization(self, parent, row):
        c = self._card(parent, row, "Localized titles")
        self.loc_enabled = ctk.BooleanVar(
            value=bool(self.cfg.get("localization_sync_enabled", True)))
        self._switch(c, 1, "Repair localized titles once a day", self.loc_enabled,
                     hint="A title edited in Studio after publishing leaves the "
                          "stored translation frozen on the old text.")
        self.loc_days_var = ctk.StringVar(
            value=str(self.cfg.get("localization_lookback_days", 21)))
        self._row(c, 3, "Look back (days)", self._entry(c, self.loc_days_var, 90))
        self.loc_fill = ctk.BooleanVar(
            value=bool(self.cfg.get("localization_fill_missing", True)))
        self._switch(c, 4, "Also fill in missing languages", self.loc_fill)

    def _tiktok(self, parent, row):
        c = self._card(parent, row, "Developer keys: TikTok app (advanced)")
        ctk.CTkLabel(c, text="Only if you use your own TikTok developer app. "
                             "Leave blank to use ViajanteUp's.",
                     font=T.F_SMALL(), text_color=T.TEXT_MUTED, anchor="w",
                     justify="left", wraplength=600).grid(
            row=1, column=0, columnspan=2, sticky="w", padx=T.PAD, pady=(0, 8))
        self.tt_key = ctk.StringVar(value=self.cfg.get("tiktok_client_key", ""))
        self._row(c, 2, "Client key", self._entry(c, self.tt_key, 300))
        self.tt_secret = ctk.StringVar(
            value=self.cfg.get("tiktok_client_secret", ""))
        self._row(c, 3, "Client secret",
                  self._entry(c, self.tt_secret, 300, show="•"))
        self.tt_uri = ctk.StringVar(value=self.cfg.get("tiktok_redirect_uri", ""))
        self._row(c, 4, "Redirect URI", self._entry(c, self.tt_uri, 300),
                  hint="Blank = http://127.0.0.1:*/callback/ (any free port). "
                       "Register the same string in your TikTok app.")

    def _account(self, parent, row):
        c = self._card(parent, row, "Account")
        ctk.CTkButton(c, text="Re-authorize (enables auto-comments)",
                      command=self._reauth, height=34, width=280,
                      corner_radius=T.RADIUS, font=T.F_BODY(),
                      fg_color="transparent", border_width=1,
                      border_color=T.ACCENT, text_color=T.ACCENT,
                      hover_color=T.BG_HOVER).grid(
            row=1, column=0, columnspan=2, sticky="w", padx=T.PAD, pady=(0, 6))
        ctk.CTkLabel(c, text="The token decides which channel receives the "
                             "uploads - not the browser you are signed into.",
                     font=T.F_SMALL(), text_color=T.TEXT_MUTED,
                     anchor="w", justify="left").grid(
            row=2, column=0, columnspan=2, sticky="w", padx=T.PAD,
            pady=(0, T.PAD))

    def _reauth(self):
        if not messagebox.askyesno(
                "Re-authorize",
                "This signs you in again to grant permission to post comments.\n\n"
                "A browser window will open. Continue?", parent=self):
            return
        try:
            if os.path.exists(core.TOKEN_PATH):
                os.remove(core.TOKEN_PATH)
            core.get_authenticated_service()
            messagebox.showinfo("Re-authorized",
                                "Done - auto-comments are now enabled.", parent=self)
        except Exception as e:
            messagebox.showerror("Re-authorize failed", str(e), parent=self)

    # ---------------------------------------------------------------- salvar
    def _warn(self, title, msg):
        messagebox.showwarning(title, msg, parent=self)

    def on_save(self):
        c = self.collect()
        if c is None:
            return
        core.save_config(c)
        self.result = c
        self.destroy()

    def collect(self):
        """Valida o formulario e devolve o config preenchido, ou None.
        Compartilhado com a pagina de Settings (ui/tab_settings.py)."""
        try:
            lead = int(self.lead_var.get().strip())
            if lead < 1:
                raise ValueError
        except ValueError:
            self._warn("Lead time", "Enter a whole number >= 1.")
            return None
        fb = self.fb_var.get().strip()
        if not fb or not valid_time(fb):
            self._warn("Fallback time", "Use HH:MM (24h).")
            return None
        times = [v.get().strip() for v in self.best_time_vars]
        bad = [t for t in times if not t or not valid_time(t)]
        if self.best_enabled.get() and bad:
            self._warn("Best times", "Each weekday needs a valid HH:MM.")
            return None

        c = self.cfg
        c["lead_minutes"] = lead
        c["fallback_time"] = fb
        c["manifest_default_privacy"] = self.priv_var.get()
        c["default_description"] = self.desc.get("1.0", "end").strip()
        c["default_tags"] = [t.strip() for t in self.tags_var.get().split(",")
                             if t.strip()]
        c["default_comment"] = self.comment.get("1.0", "end").strip()
        c["discord_webhook"] = self.discord_var.get().strip()
        c["notify_on_success"] = bool(self.notify_ok.get())
        c["notify_on_failure"] = bool(self.notify_fail.get())
        c["ai_provider"] = self.ai_provider_var.get().strip() or "gemini"
        c["ai_api_key"] = self.ai_key_var.get().strip()
        c["ai_model"] = self.ai_model_var.get().strip()
        c["ai_channel_context"] = self.ai_ctx.get("1.0", "end").strip()
        c["requeue_ai_metadata"] = bool(self.requeue_ai.get())
        c["localization_sync_enabled"] = bool(self.loc_enabled.get())
        c["localization_fill_missing"] = bool(self.loc_fill.get())
        c["tiktok_client_key"] = self.tt_key.get().strip()
        c["tiktok_client_secret"] = self.tt_secret.get().strip()
        c["tiktok_redirect_uri"] = self.tt_uri.get().strip()
        for key, var, floor in (("dud_min_age_days", self.dud_age_var, 1),
                                ("dud_view_threshold", self.dud_views_var, 0),
                                ("localization_lookback_days", self.loc_days_var, 1)):
            try:
                c[key] = max(floor, int(var.get().strip()))
            except ValueError:
                pass
        c["best_time_enabled"] = bool(self.best_enabled.get())
        if not bad:
            c["best_times"] = times
        return c
