# -*- coding: utf-8 -*-
"""First run: language, folders, accounts. Opens before the main window.

Shown while config.json says first_run_done is false (a new user has no
config.json at all). Three steps, every one of them skippable in practice:

    1. Language        Português / English (the rest of the app follows)
    2. Folders         queue and posted folders, with sensible defaults
    3. Accounts        YouTube now, or later; the others live in the app

Nothing is written until "Start using ViajanteUp". Closing the window keeps
the app un-configured, and the welcome comes back next time.

    run_welcome(cfg) -> the saved config, or None if the window was closed
"""
import os
import threading

import customtkinter as ctk

import appdata
import i18n
import upload_short as core
from . import tokens as K
from .uithread import install as uithread_install, post

STEPS = 3


class Welcome(ctk.CTk):
    def __init__(self, cfg):
        from . import theme as T
        T.apply_mode(cfg.get("ui_theme", "light"))
        super().__init__()
        self.cfg = dict(cfg)
        self.result = None
        self.step = 1
        self.lang = self.cfg.get("language") or i18n.system_language()
        i18n.set_language(self.lang)
        self.queue_var = ctk.StringVar(value=core.queue_dir(self.cfg))
        self.posted_var = ctk.StringVar(value=core.posted_dir(self.cfg))
        self.yt_state = "idle"          # idle | busy | ok | error | missing
        self.yt_text = ""
        uithread_install(self)
        self.title(appdata.APP_NAME)
        self.geometry("720x560")
        self.minsize(640, 520)
        self.configure(fg_color=K.SURFACE_APP)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.body = None
        self.render()

    # ------------------------------------------------------------- layout
    def render(self):
        """Rebuild the whole step. Text is translated when a widget is made,
        so switching language is just drawing again."""
        if self.body is not None:
            self.body.destroy()
        self.body = ctk.CTkFrame(self, fg_color=K.SURFACE_PRIMARY,
                                 corner_radius=K.RADIUS_XL, border_width=1,
                                 border_color=K.BORDER_DEFAULT)
        self.body.grid(row=0, column=0, sticky="nsew", padx=K.SPACE_XL, pady=K.SPACE_XL)
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_rowconfigure(2, weight=1)

        head = ctk.CTkFrame(self.body, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=K.SPACE_XL, pady=(K.SPACE_XL, 0))
        ctk.CTkLabel(head, text="V", width=40, height=40, corner_radius=K.RADIUS_MD,
                     fg_color=K.BRAND_ACCENT, text_color=K.TEXT_ON_ACCENT,
                     font=K.font("title")).pack(side="left")
        names = ctk.CTkFrame(head, fg_color="transparent")
        names.pack(side="left", padx=(K.SPACE_MD, 0))
        ctk.CTkLabel(names, text="Welcome to ViajanteUp", font=K.font("display"),
                     text_color=K.TEXT_PRIMARY, anchor="w").pack(fill="x")
        ctk.CTkLabel(names, text="Step %d of %d" % (self.step, STEPS),
                     font=K.font("meta"), text_color=K.TEXT_MUTED, anchor="w").pack(fill="x")

        ctk.CTkLabel(self.body, text="Schedule your videos once and let them go out on "
                                     "their own to YouTube, Instagram, Facebook and "
                                     "TikTok.",
                     font=K.font("body"), text_color=K.TEXT_SECONDARY, anchor="w",
                     justify="left", wraplength=580).grid(
            row=1, column=0, sticky="ew", padx=K.SPACE_XL, pady=(K.SPACE_MD, 0))

        content = ctk.CTkFrame(self.body, fg_color="transparent")
        content.grid(row=2, column=0, sticky="nsew", padx=K.SPACE_XL, pady=K.SPACE_LG)
        content.grid_columnconfigure(0, weight=1)
        {1: self._step_language, 2: self._step_folders,
         3: self._step_accounts}[self.step](content)

        nav = ctk.CTkFrame(self.body, fg_color="transparent")
        nav.grid(row=3, column=0, sticky="ew", padx=K.SPACE_XL, pady=(0, K.SPACE_XL))
        if self.step > 1:
            self._button(nav, "Back", self.back, width=96).pack(side="left")
        if self.step < STEPS:
            self._button(nav, "Next", self.next, primary=True).pack(side="right")
        else:
            self.finish_btn = self._button(nav, "Start using ViajanteUp",
                                           self.finish, primary=True)
            self.finish_btn.pack(side="right")
            if self.yt_state == "busy":
                self.finish_btn.configure(state="disabled")

    def _button(self, parent, text, cmd, primary=False, width=0):
        return ctk.CTkButton(
            parent, text=text, command=cmd, height=38, width=width,
            corner_radius=K.RADIUS_MD,
            font=K.font("body-strong" if primary else "body"),
            fg_color=K.BRAND_ACCENT if primary else "transparent",
            hover_color=K.BRAND_ACCENT_HOVER if primary else K.SURFACE_SUBTLE,
            border_width=0 if primary else 1, border_color=K.BORDER_DEFAULT,
            text_color=K.TEXT_ON_ACCENT if primary else K.TEXT_SECONDARY)

    def _heading(self, parent, row, text):
        ctk.CTkLabel(parent, text=text, font=K.font("title"),
                     text_color=K.TEXT_PRIMARY, anchor="w").grid(
            row=row, column=0, sticky="w", pady=(0, K.SPACE_SM))

    def _note(self, parent, row, text, color=None, pady=(0, K.SPACE_MD)):
        lb = ctk.CTkLabel(parent, text=text, font=K.font("meta"),
                          text_color=color or K.TEXT_MUTED, anchor="w",
                          justify="left", wraplength=580)
        lb.grid(row=row, column=0, sticky="ew", pady=pady)
        return lb

    # -------------------------------------------------------------- steps
    def _step_language(self, parent):
        self._heading(parent, 0, "Choose your language")
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.grid(row=1, column=0, sticky="w", pady=(K.SPACE_SM, 0))
        for code, label in (("pt", "Português (Brasil)"), ("en", "English")):
            on = code == self.lang
            b = ctk.CTkButton(
                row, text=label, width=220, height=56, corner_radius=K.RADIUS_MD,
                font=K.font("body-strong"),
                fg_color=K.BRAND_ACCENT_SOFT if on else "transparent",
                hover_color=K.BRAND_ACCENT_SOFT, border_width=2 if on else 1,
                border_color=K.BRAND_ACCENT if on else K.BORDER_DEFAULT,
                text_color=K.BRAND_ACCENT if on else K.TEXT_PRIMARY,
                command=lambda c=code: self.set_lang(c))
            b.pack(side="left", padx=(0, K.SPACE_MD))
        self._note(parent, 2, "Nothing leaves your PC: settings and accounts are saved "
                              "only in %s" % appdata.DATA_DIR, pady=(K.SPACE_LG, 0))

    def set_lang(self, code):
        self.lang = code
        i18n.set_language(code)
        self.render()

    def _step_folders(self, parent):
        self._heading(parent, 0, "Where should your videos live?")
        self._note(parent, 1, "The queue folder holds the videos waiting to be "
                              "published. After going out, each video moves to the "
                              "posted folder. You can change both later in Settings.")
        for i, (label, var) in enumerate((("Queue (videos waiting)", self.queue_var),
                                          ("Posted (after upload)", self.posted_var))):
            box = ctk.CTkFrame(parent, fg_color=K.SURFACE_SUBTLE, corner_radius=K.RADIUS_MD)
            box.grid(row=2 + i, column=0, sticky="ew", pady=(0, K.SPACE_SM))
            box.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(box, text=label, font=K.font("body-strong"),
                         text_color=K.TEXT_PRIMARY, anchor="w").grid(
                row=0, column=0, sticky="w", padx=K.SPACE_MD, pady=(K.SPACE_SM, 0))
            shown = ctk.CTkLabel(box, text="", font=K.font("meta"),
                                 text_color=K.TEXT_SECONDARY, anchor="w")
            shown.grid(row=1, column=0, sticky="w", padx=K.SPACE_MD, pady=(0, K.SPACE_SM))

            def paint(*_a, v=var, lb=shown):
                p = os.path.normpath(v.get())
                lb.configure(text=p if len(p) <= 58 else "…" + p[-57:])
            var.trace_add("write", paint)
            paint()
            self._button(box, "Choose…", lambda v=var, l=label: self._choose(v, l)
                         ).grid(row=0, column=1, rowspan=2, padx=K.SPACE_MD)
        self.folder_err = self._note(parent, 4, "", color=K.STATUS_DANGER, pady=0)

    def _choose(self, var, label):
        from tkinter import filedialog
        start = var.get() if os.path.isdir(var.get()) else os.path.expanduser("~")
        p = filedialog.askdirectory(parent=self, title=label, initialdir=start,
                                    mustexist=False)
        if p:
            var.set(os.path.normpath(p))

    def _step_accounts(self, parent):
        self._heading(parent, 0, "Connect your accounts")
        self._note(parent, 1, "All optional. You can start without any account and "
                              "connect them later in Settings.")
        box = ctk.CTkFrame(parent, fg_color=K.SURFACE_SUBTLE, corner_radius=K.RADIUS_MD)
        box.grid(row=2, column=0, sticky="ew", pady=(0, K.SPACE_SM))
        box.grid_columnconfigure(1, weight=1)
        try:
            from . import icons
            img = icons.platform_icon("youtube")
        except Exception:
            img = None
        ctk.CTkLabel(box, text="  YouTube", image=img or None, compound="left",
                     font=K.font("body-strong"), text_color=K.TEXT_PRIMARY).grid(
            row=0, column=0, sticky="w", padx=K.SPACE_MD, pady=K.SPACE_MD)
        self.yt_lbl = ctk.CTkLabel(box, text="", font=K.font("meta"), anchor="w",
                                   justify="left", wraplength=300,
                                   text_color=K.TEXT_MUTED)
        self.yt_lbl.grid(row=0, column=1, sticky="w")
        self.yt_btn = self._button(box, "Connect YouTube", self.connect_youtube,
                                   primary=True)
        self.yt_btn.grid(row=0, column=2, padx=K.SPACE_MD)
        if core.client_secret_path() is None:
            self.yt_state = "missing"
        self._paint_youtube()
        self._note(parent, 3, "TikTok and Instagram/Facebook are connected from the "
                              "Queue, in each network's tab.", pady=(K.SPACE_SM, 0))

    def _paint_youtube(self):
        st = self.yt_state
        if st == "missing":
            self.yt_lbl.configure(text="YouTube is not available in this copy yet "
                                       "(missing app credentials).",
                                  text_color=K.STATUS_WARNING)
            self.yt_btn.configure(state="disabled")
        elif st == "busy":
            self.yt_lbl.configure(text="A browser window opened. Sign in with the "
                                       "channel's Google account and allow access.",
                                  text_color=K.TEXT_SECONDARY)
            self.yt_btn.configure(state="disabled", text="Waiting...")
        elif st == "ok":
            self.yt_lbl.configure(text="Connected: %s" % self.yt_text,
                                  text_color=K.STATUS_SUCCESS)
            self.yt_btn.configure(state="normal", text="Reconnect")
        elif st == "error":
            self.yt_lbl.configure(text="Could not connect YouTube: %s" % self.yt_text,
                                  text_color=K.STATUS_DANGER)
            self.yt_btn.configure(state="normal", text="Connect YouTube")
        else:
            self.yt_lbl.configure(text="")

    def connect_youtube(self):
        self.yt_state = "busy"
        self._paint_youtube()
        try:
            self.finish_btn.configure(state="disabled")
        except Exception:
            pass

        def work():
            try:
                yt = core.get_authenticated_service()
                title = core.fetch_channel_title(yt) or "YouTube"
                post(self._youtube_done, title, None)
            except BaseException as e:          # includes SystemExit
                post(self._youtube_done, None, str(e) or e.__class__.__name__)
        threading.Thread(target=work, daemon=True).start()

    def _youtube_done(self, title, err):
        if err:
            self.yt_state, self.yt_text = "error", err[:160]
        else:
            self.yt_state, self.yt_text = "ok", title
            self.cfg["channel_title"] = title
        try:
            self._paint_youtube()
            self.finish_btn.configure(state="normal")
        except Exception:
            pass

    # --------------------------------------------------------- navigation
    def back(self):
        self.step = max(1, self.step - 1)
        self.render()

    def next(self):
        if self.step == 2 and not self._folders_ok():
            return
        self.step = min(STEPS, self.step + 1)
        self.render()

    def _folders_ok(self):
        q = os.path.normpath(self.queue_var.get().strip())
        p = os.path.normpath(self.posted_var.get().strip())
        if os.path.normcase(q) == os.path.normcase(p):
            self.folder_err.configure(text="The queue and the posted folder must be "
                                           "different folders.")
            return False
        for d in (q, p):
            try:
                os.makedirs(d, exist_ok=True)
            except OSError as e:
                self.folder_err.configure(text="Could not create the folder: %s" % e)
                return False
        return True

    def finish(self):
        if not self._folders_ok():
            self.step = 2
            self.render()
            return
        c = dict(self.cfg)
        c["language"] = self.lang
        c["queue_folder"] = os.path.normpath(self.queue_var.get().strip())
        c["posted_folder"] = os.path.normpath(self.posted_var.get().strip())
        c["first_run_done"] = True
        core.save_config(c)
        self.result = c
        self.destroy()


def run_welcome(cfg):
    """Show the welcome window; the saved config, or None if it was closed."""
    win = Welcome(cfg)
    win.mainloop()
    return win.result
