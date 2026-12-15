# -*- coding: utf-8 -*-
"""Settings page (sidebar footer button).

Four tabs:
    Accounts & Keys       account status, AI, notifications, developer keys
    Schedule              posting grid, upload timing, video defaults
    Folders & Language    queue/posted folders (chosen here), language
    Appearance & Backups  theme, queue backups, log and cache cleanup

The form sections live in ui/settings.py and are reused here, so there is
ONE validation and ONE list of fields (SettingsDialog.collect).

Nothing is written until "Save changes". On save, config.json is re-read
from disk and the form goes on top, so a background run's changes survive.
"""
import os
import shutil
import threading
import time
from datetime import datetime

import customtkinter as ctk

import upload_short as core
from . import confirm
from . import theme as T
from . import tokens as K
from .common import valid_time
from .settings import SettingsDialog
from .tabbar import TabBar
from .uithread import post

TABS = ["Accounts & Keys", "Schedule", "Folders & Language", "Appearance & Backups"]
LANGUAGES = [("pt", "Português (Brasil)"), ("en", "English")]
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
LOG_KEEP_DAYS = 30
AUTO_BACKUP = os.path.join(core.BASE_DIR, "logs", "auto-backup")


def _size(path):
    total = 0
    for base, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(base, f))
            except OSError:
                pass
    return total


def _mb(n):
    return "%.1f MB" % (n / 1e6) if n < 1e9 else "%.2f GB" % (n / 1e9)


def old_logs(days=LOG_KEEP_DAYS):
    """Arquivos de log com mais de `days` dias. Nunca entram: os backups da
    fila (queue_data-*), o upload.log e o erros.log em uso, e o auto-backup."""
    limite = time.time() - days * 86400
    pastas = [os.path.join(core.BASE_DIR, "logs")]
    out = []
    for pasta in pastas:
        if not os.path.isdir(pasta):
            continue
        for f in os.listdir(pasta):
            p = os.path.join(pasta, f)
            if not os.path.isfile(p):
                continue
            if f.startswith("queue_data") or f in ("upload.log", "erros.log", "crash.log"):
                continue
            try:
                if os.path.getmtime(p) < limite:
                    out.append(p)
            except OSError:
                pass
    return out


class SettingsPage(ctk.CTkFrame):
    # As secoes e os ajudantes de formulario sao os da janela antiga.
    _card = SettingsDialog._card
    _row = SettingsDialog._row
    _entry = SettingsDialog._entry
    _box = SettingsDialog._box
    _switch = SettingsDialog._switch
    _timing = SettingsDialog._timing
    _notifications = SettingsDialog._notifications
    _ai = SettingsDialog._ai
    _library = SettingsDialog._library
    _best_times = SettingsDialog._best_times
    _localization = SettingsDialog._localization
    _tiktok = SettingsDialog._tiktok
    _collect_base = SettingsDialog.collect

    def __init__(self, parent, shell):
        super().__init__(parent, fg_color="transparent")
        self.shell = shell
        self.cfg = dict(shell.cfg)
        self._built = False
        self._tab = TABS[0]
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # O mesmo seletor das sub-abas de Analytics (ui/tabbar.py).
        self.tabs = TabBar(self, [(t, t, None) for t in TABS], self.show_tab, height=32)
        self.tabs.set(TABS[0])
        self.tabs.grid(row=0, column=0, sticky="w", padx=K.SPACE_SM, pady=(0, K.SPACE_MD))

        self.stack = ctk.CTkFrame(self, fg_color="transparent")
        self.stack.grid(row=1, column=0, sticky="nsew")
        self.stack.grid_columnconfigure(0, weight=1)
        self.stack.grid_rowconfigure(0, weight=1)
        self.panes = {}

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=2, column=0, sticky="ew", padx=K.SPACE_SM, pady=(K.SPACE_MD, K.SPACE_SM))
        self.save_btn = ctk.CTkButton(
            bar, text="Save changes", command=self.save, height=36, width=150,
            corner_radius=K.RADIUS_MD, font=K.font("body-strong"),
            fg_color=K.BRAND_ACCENT, hover_color=K.BRAND_ACCENT_HOVER)
        self.save_btn.pack(side="right")
        ctk.CTkButton(bar, text="Discard", command=self.discard, height=36, width=100,
                      corner_radius=K.RADIUS_MD, font=K.font("body"),
                      fg_color="transparent", border_width=1,
                      border_color=K.BORDER_DEFAULT, text_color=K.TEXT_SECONDARY,
                      hover_color=K.SURFACE_SUBTLE).pack(side="right", padx=(0, K.SPACE_SM))
        self.note = ctk.CTkLabel(bar, text="", font=K.font("meta"),
                                 text_color=K.TEXT_MUTED, anchor="w")
        self.note.pack(side="left")

    # ------------------------------------------------------------ montagem
    def on_show(self):
        """A pagina so e montada quando aberta pela primeira vez: sao dezenas
        de campos e nao ha por que pagar isso na abertura do app."""
        if not self._built:
            self._build()
        self._fill_accounts()
        self._fill_backups()

    def _build(self):
        for w in self.stack.winfo_children():
            w.destroy()
        self.panes = {}
        try:
            self.cfg = core.load_config()
        except Exception:
            self.cfg = dict(self.shell.cfg)
        self.holders = {}
        for name in TABS:
            # O CTkScrollableFrame e, por fora, um quadro interno dele: dar
            # tkraise() nele nao traz a aba para a frente. Cada aba mora num
            # quadro comum, e e ESSE que sobe.
            holder = ctk.CTkFrame(self.stack, fg_color=K.SURFACE_APP, corner_radius=0)
            holder.grid(row=0, column=0, sticky="nsew")
            holder.grid_columnconfigure(0, weight=1)
            holder.grid_rowconfigure(0, weight=1)
            pane = ctk.CTkScrollableFrame(holder, fg_color="transparent", corner_radius=0)
            pane.grid(row=0, column=0, sticky="nsew")
            pane.grid_columnconfigure(0, weight=1)
            self.panes[name] = pane
            self.holders[name] = holder
        p = self.panes[TABS[0]]
        self._accounts(p, 0)
        self._ai(p, 1)
        self._notifications(p, 2)
        self._meta(p, 3)
        self._tiktok(p, 4)
        p = self.panes[TABS[1]]
        self._slots(p, 0)
        self._timing(p, 1)
        self._best_times(p, 2)
        self._library(p, 3)
        self._localization(p, 4)
        p = self.panes[TABS[2]]
        self._paths(p, 0)
        self._language(p, 1)
        p = self.panes[TABS[3]]
        self._appearance(p, 0)
        self._backups(p, 1)
        self._cleanup(p, 2)
        self._built = True
        self.note.configure(text="Read from config.json at %s"
                            % datetime.now().strftime("%H:%M:%S"))
        self.show_tab(self._tab)

    def show_tab(self, name):
        self._tab = name
        if name in getattr(self, "holders", {}):
            self.holders[name].tkraise()
        if self.tabs.get() != name:
            self.tabs.set(name)

    def _text(self, card, row, text, color=None):
        lb = ctk.CTkLabel(card, text=text, font=T.F_SMALL(), anchor="w", justify="left",
                          wraplength=640, text_color=color or T.TEXT_MUTED)
        lb.grid(row=row, column=0, columnspan=2, sticky="w", padx=T.PAD, pady=(0, 8))
        return lb

    def _btn(self, parent, text, cmd, primary=False):
        return ctk.CTkButton(
            parent, text=text, command=cmd, height=30, width=0, corner_radius=K.RADIUS_MD,
            font=K.font("body"),
            fg_color=K.BRAND_ACCENT if primary else "transparent",
            hover_color=K.BRAND_ACCENT_HOVER if primary else K.SURFACE_SUBTLE,
            border_width=0 if primary else 1, border_color=K.BORDER_DEFAULT,
            text_color=K.TEXT_ON_ACCENT if primary else K.TEXT_SECONDARY)

    # ------------------------------------------------- 1 · APIs & Keys
    def _accounts(self, parent, row):
        c = self._card(parent, row, "Accounts")
        self._text(c, 1, "Which accounts are connected, and until when. Each network "
                         "is optional: connect only the ones you use.")
        self.acc_box = ctk.CTkFrame(c, fg_color="transparent")
        self.acc_box.grid(row=2, column=0, columnspan=2, sticky="ew", padx=T.PAD,
                          pady=(0, T.PAD))
        self.acc_box.grid_columnconfigure(1, weight=1)

    def _fill_accounts(self):
        for w in self.acc_box.winfo_children():
            w.destroy()
        ctk.CTkLabel(self.acc_box, text="Checking the tokens…", font=K.font("meta"),
                     text_color=K.TEXT_MUTED).grid(row=0, column=0, sticky="w")
        cfg = dict(self.shell.cfg)

        def work():
            try:
                import token_health
                r = token_health.check_all(cfg)
            except Exception as e:
                r = {"error": str(e)}
            post(self._show_accounts, r)
        threading.Thread(target=work, daemon=True).start()

    def _show_accounts(self, r):
        for w in self.acc_box.winfo_children():
            w.destroy()
        linhas = (("youtube", "YouTube", "Re-authorize", self._reauth),
                  ("meta", "Facebook & Instagram", "Reconnect", lambda: self._reconnect("meta")),
                  ("tiktok", "TikTok", "Connect", lambda: self._reconnect("tiktok")))
        cores = {"ok": K.STATUS_SUCCESS, "warn": K.STATUS_WARNING,
                 "expired": K.STATUS_DANGER, "off": K.TEXT_MUTED, "unknown": K.TEXT_MUTED}
        for i, (key, label, acao, fn) in enumerate(linhas):
            s = r.get(key) or {"state": "unknown", "text": r.get("error", "?"), "until": None}
            from i18n import tr
            txt = tr(s["text"])
            if s.get("until") and s["state"] in ("ok", "warn"):
                txt += tr(" (until %s)" % s["until"].strftime("%d/%m/%Y"))
            if s["state"] == "off":
                acao = "Connect"
            ctk.CTkLabel(self.acc_box, text=label, font=K.font("body-strong"), width=170,
                         text_color=K.TEXT_PRIMARY, anchor="w").grid(
                row=i, column=0, sticky="w", pady=4)
            ctk.CTkLabel(self.acc_box, text="● " + txt, font=K.font("body"),
                         text_color=cores.get(s["state"], K.TEXT_MUTED), anchor="w").grid(
                row=i, column=1, sticky="w", pady=4)
            self._btn(self.acc_box, acao, fn,
                      primary=s["state"] in ("warn", "expired")).grid(
                row=i, column=2, sticky="e", pady=4)

    def _reauth(self):
        if os.path.exists(core.TOKEN_PATH) and not confirm.ask(
                self, "Re-authorize YouTube",
                "This signs you in to YouTube again. A browser window will "
                "open.\n\nUntil you finish, scheduled uploads cannot run.",
                ok="Continue", cancel="Cancel"):
            return
        # The old token is only dropped if the new login works: keep a copy.
        # The browser login runs on a worker thread so the window keeps painting.
        velho = core.TOKEN_PATH + ".before-reauth"
        self.shell.toast("A browser window opened. Sign in to YouTube there.")

        def work():
            err, titulo = None, ""
            try:
                if os.path.exists(core.TOKEN_PATH):
                    shutil.copy2(core.TOKEN_PATH, velho)
                    os.remove(core.TOKEN_PATH)
                yt = core.get_authenticated_service()
                titulo = core.fetch_channel_title(yt)
            except BaseException as e:
                err = e
                if os.path.exists(velho) and not os.path.exists(core.TOKEN_PATH):
                    shutil.copy2(velho, core.TOKEN_PATH)
            finally:
                try:
                    os.remove(velho)
                except OSError:
                    pass
            post(self._reauth_done, err, titulo)
        threading.Thread(target=work, daemon=True).start()

    def _reauth_done(self, err, titulo):
        if err is not None:
            confirm.inform(self, "Re-authorize failed",
                           "%s\n\nThe previous token was put back." % err)
        else:
            if titulo:
                c = core.load_config()
                c["channel_title"] = titulo
                core.save_config(c)
                self.shell.cfg["channel_title"] = titulo
            try:
                core.ensure_task(self.shell.cfg)
            except Exception:
                pass
            self.shell.toast("YouTube connected")
        self._fill_accounts()
        self.shell.refresh_api_status()

    def _reconnect(self, pane_key):
        try:
            hub = self.shell.page("queue")
            pane = hub.pane(pane_key)
            self.shell.show("queue")
            hub.show(pane_key)
            pane.connect()
        except Exception as e:
            self.shell.toast("Could not open the connect screen: %s" % str(e)[:60], "error")

    def _meta(self, parent, row):
        c = self._card(parent, row, "Your Meta app (advanced)")
        self._text(c, 1, "Facebook & Instagram use your own Meta app "
                         "(developers.facebook.com > your app > App settings > Basic).")
        self.meta_id = ctk.StringVar(value=self.cfg.get("meta_app_id", ""))
        self._row(c, 2, "App ID", self._entry(c, self.meta_id, 300))
        self.meta_secret = ctk.StringVar(value=self.cfg.get("meta_app_secret", ""))
        self._row(c, 3, "App Secret", self._entry(c, self.meta_secret, 300, show="•"))
        self.reels_on = ctk.BooleanVar(value=bool(self.cfg.get("meta_reels_enabled")))
        self._switch(c, 4, "Post every new Short as a Reel (Facebook + Instagram)",
                     self.reels_on)

    # ------------------------------------------------------ 2 · Schedule
    def _slots(self, parent, row):
        import planner
        c = self._card(parent, row, "Shorts posting grid")
        self._text(c, 1, "Go-live times for each weekday, separated by commas. Used "
                         "when new Shorts enter the queue (“Next free slot”). Shorts "
                         "already scheduled keep their time.")
        grade = planner.slots(self.cfg)
        self.slot_vars = []
        box = ctk.CTkFrame(c, fg_color="transparent")
        box.grid(row=2, column=0, columnspan=2, sticky="w", padx=T.PAD, pady=(0, T.PAD))
        for i, nome in enumerate(DAY_NAMES):
            ctk.CTkLabel(box, text=nome, font=T.F_BODY(), text_color=T.TEXT, width=110,
                         anchor="w").grid(row=i, column=0, sticky="w", pady=3)
            var = ctk.StringVar(value=", ".join(grade[i]))
            ctk.CTkEntry(box, textvariable=var, width=220, height=32,
                         corner_radius=T.RADIUS, font=T.F_BODY(),
                         border_color=T.BORDER).grid(row=i, column=1, sticky="w", pady=3)
            self.slot_vars.append(var)
        ctk.CTkLabel(box, text="%d Shorts per week" % sum(len(d) for d in grade),
                     font=T.F_SMALL(), text_color=T.TEXT_MUTED).grid(
            row=7, column=1, sticky="w", pady=(4, 0))

    def _read_slots(self):
        out = []
        for nome, var in zip(DAY_NAMES, self.slot_vars):
            horas = [h.strip() for h in var.get().replace(";", ",").split(",") if h.strip()]
            for h in horas:
                if not valid_time(h) or len(h) != 5:
                    self._warn("Posting grid", "%s: “%s” is not a time. Use HH:MM, "
                               "like 17:00." % (nome, h))
                    return None
            if len(set(horas)) != len(horas):
                self._warn("Posting grid", "%s has the same time twice." % nome)
                return None
            out.append(sorted(horas))
        if not any(out):
            self._warn("Posting grid", "The grid needs at least one time in the week.")
            return None
        return out

    # --------------------------------------------- 3 · Folders & Language
    def _folder_row(self, card, row, label, var, hint=None, editable=True):
        """Label, the path, and Choose... / Open. `var` holds the path."""
        ctk.CTkLabel(card, text=label, font=T.F_BODY(), text_color=T.TEXT,
                     anchor="w").grid(row=row, column=0, sticky="w", padx=(T.PAD, 10), pady=5)
        box = ctk.CTkFrame(card, fg_color="transparent")
        box.grid(row=row, column=1, sticky="e", padx=(0, T.PAD), pady=5)
        shown = ctk.CTkLabel(box, text="", font=T.F_SMALL(), anchor="e",
                             text_color=T.TEXT_MUTED)
        shown.pack(side="left", padx=(0, 8))

        def paint(*_):
            p = var.get()
            shown.configure(text=p if len(p) < 62 else "…" + p[-60:],
                            text_color=T.TEXT_MUTED if os.path.isdir(p)
                            else K.STATUS_WARNING)
        var.trace_add("write", paint)
        paint()
        if editable:
            self._btn(box, "Choose…", lambda v=var, l=label: self._choose(v, l)
                      ).pack(side="left", padx=(0, 6))
        self._btn(box, "Open", lambda v=var: self._open_folder(v.get())).pack(side="left")
        if hint:
            self._text(card, row + 1, hint)

    def _choose(self, var, label):
        from tkinter import filedialog
        start = var.get() if os.path.isdir(var.get()) else os.path.expanduser("~")
        p = filedialog.askdirectory(parent=self, title=label, initialdir=start,
                                    mustexist=False)
        if p:
            var.set(os.path.normpath(p))

    def _open_folder(self, path):
        try:
            os.makedirs(path, exist_ok=True)
            os.startfile(path)
        except OSError as e:
            self.shell.toast("Could not open it: %s" % str(e)[:60], "error")

    def _paths(self, parent, row):
        import appdata
        c = self._card(parent, row, "Folders")
        self._text(c, 1, "Where your videos wait to be published, and where they go "
                         "after. Pick any folder, on any drive.")
        self.queue_var = ctk.StringVar(value=core.queue_dir(self.cfg))
        self._folder_row(c, 2, "Queue (videos waiting)", self.queue_var)
        self.posted_var = ctk.StringVar(value=core.posted_dir(self.cfg))
        self._folder_row(c, 3, "Posted (after upload)", self.posted_var)
        self._folder_row(c, 4, "App data (settings, accounts, logs)",
                         ctk.StringVar(value=appdata.DATA_DIR), editable=False,
                         hint="Your settings and connected accounts are kept here, "
                              "only on this PC. They never go in the program folder.")

    def _language(self, parent, row):
        import i18n
        c = self._card(parent, row, "Language")
        names = [n for _c, n in LANGUAGES]
        atual = self.cfg.get("language") or i18n.current()
        self.lang_var = ctk.StringVar(value=dict(LANGUAGES).get(atual, names[0]))
        menu = ctk.CTkOptionMenu(c, variable=self.lang_var, values=names,
                                 width=200, height=32, corner_radius=T.RADIUS,
                                 font=T.F_BODY(), fg_color=T.BG_APP,
                                 button_color=T.ACCENT, button_hover_color=T.ACCENT_HOV,
                                 text_color=T.TEXT)
        menu._dont_translate = True
        self._row(c, 1, "App language", menu,
                  hint="Applies after the app restarts.")

    def _lang_code(self):
        nome = self.lang_var.get()
        return next((code for code, n in LANGUAGES if n == nome), "en")

    # ------------------------------------------ 4 · Appearance & Backups
    def _appearance(self, parent, row):
        c = self._card(parent, row, "Appearance")
        self.theme = ctk.CTkSegmentedButton(
            c, values=["Light", "Dark"], command=self._set_theme, height=32,
            font=K.font("body-strong"), selected_color=K.BRAND_ACCENT,
            selected_hover_color=K.BRAND_ACCENT_HOVER)
        self.theme.set("Dark" if ctk.get_appearance_mode() == "Dark" else "Light")
        self._row(c, 1, "Theme", self.theme,
                  hint="Applies and is remembered right away (no need to press Save).")

    def _set_theme(self, value):
        sw = self.shell.mode_switch
        if value == "Dark":
            sw.select()
        else:
            sw.deselect()
        self.shell._toggle_mode()

    def _backups(self, parent, row):
        c = self._card(parent, row, "Queue backups")
        self._text(c, 1, "The queue is copied once a day, before the first change of the "
                         "day, and the last 14 days are kept. Every write is atomic: a "
                         "power cut leaves the previous file intact.")
        self.bk_info = self._text(c, 2, "", color=T.TEXT)
        bar = ctk.CTkFrame(c, fg_color="transparent")
        bar.grid(row=3, column=0, columnspan=2, sticky="w", padx=T.PAD, pady=(0, T.PAD))
        self._btn(bar, "Back up now", self._backup_now, primary=True).pack(side="left")
        self._btn(bar, "Open backups folder",
                  lambda: os.startfile(os.path.join(core.BASE_DIR, "logs"))
                  ).pack(side="left", padx=(K.SPACE_SM, 0))

    def _fill_backups(self):
        if not self._built:
            return
        logs = os.path.join(core.BASE_DIR, "logs")
        os.makedirs(logs, exist_ok=True)
        auto = sorted(os.listdir(AUTO_BACKUP)) if os.path.isdir(AUTO_BACKUP) else []
        manuais = sorted(f for f in os.listdir(logs) if f.startswith("queue_data-backup-"))
        partes = ["Automatic: %d" % len(auto) + (" (latest %s)" % auto[-1][11:19]
                                                 if auto else " (the first one is made at "
                                                              "the next queue change)"),
                  "Manual and before big changes: %d" % len(manuais)]
        try:
            n = sum(1 for r in core.load_manifest() if r.get("status") != "posted")
            partes.append("Queue now: %d waiting" % n)
        except Exception:
            pass
        self.bk_info.configure(text="   ·   ".join(partes))
        velhos = old_logs()
        self.clean_info.configure(
            text="Logs: %s   ·   thumbnail cache: %s   ·   %d log file%s older than %d days"
                 % (_mb(_size(logs)), _mb(_size(os.path.join(core.BASE_DIR, "cache"))),
                    len(velhos), "" if len(velhos) == 1 else "s", LOG_KEEP_DAYS))

    def _backup_now(self):
        try:
            if not os.path.exists(core.MANIFEST_PATH):
                self.shell.toast("The queue is empty: nothing to back up", "info")
                return
            dst = os.path.join(core.BASE_DIR, "logs", "queue_data-backup-%s-manual.csv"
                               % datetime.now().strftime("%Y%m%d-%H%M%S"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(core.MANIFEST_PATH, dst)
        except Exception as e:
            self.shell.toast("Backup failed: %s" % str(e)[:70], "error")
            return
        self.shell.toast("Queue backed up · %s" % os.path.basename(dst))
        self._fill_backups()

    def _cleanup(self, parent, row):
        c = self._card(parent, row, "Clean up")
        self.clean_info = self._text(c, 1, "", color=T.TEXT)
        self._text(c, 2, "Queue backups, upload.log and the error log are never deleted "
                         "here.")
        bar = ctk.CTkFrame(c, fg_color="transparent")
        bar.grid(row=3, column=0, columnspan=2, sticky="w", padx=T.PAD, pady=(0, T.PAD))
        self._btn(bar, "Delete logs older than %d days" % LOG_KEEP_DAYS,
                  self._clean_logs).pack(side="left")
        self._btn(bar, "Clear thumbnail cache", self._clean_thumbs
                  ).pack(side="left", padx=(K.SPACE_SM, 0))

    def _clean_logs(self):
        velhos = old_logs()
        if not velhos:
            self.shell.toast("No log older than %d days" % LOG_KEEP_DAYS, "info")
            return
        total = sum(os.path.getsize(p) for p in velhos if os.path.exists(p))
        if not confirm.ask(self, "Delete old logs",
                           "Delete %d log file(s) older than %d days (%s)?\n\nQueue "
                           "backups and the current logs stay."
                           % (len(velhos), LOG_KEEP_DAYS, _mb(total)),
                           ok="Delete", cancel="Cancel", danger=True):
            return
        n = 0
        for p in velhos:
            try:
                os.remove(p)
                n += 1
            except OSError:
                pass
        self.shell.toast("%d old log file%s deleted · %s freed"
                         % (n, "" if n == 1 else "s", _mb(total)))
        self._fill_backups()

    def _clean_thumbs(self):
        pasta = os.path.join(core.BASE_DIR, "cache", "thumbs")
        n = 0
        if os.path.isdir(pasta):
            for f in os.listdir(pasta):
                try:
                    os.remove(os.path.join(pasta, f))
                    n += 1
                except OSError:
                    pass
        try:
            from . import thumbs
            thumbs._images.clear()
        except Exception:
            pass
        self.shell.toast("Thumbnail cache cleared · %d files (they are rebuilt as "
                         "needed)" % n)
        self._fill_backups()

    # -------------------------------------------------------------- salvar
    def _warn(self, title, msg):
        confirm.warn(self, title, msg)

    def discard(self):
        self._build()
        self._fill_accounts()
        self._fill_backups()
        self.shell.toast("Changes discarded", "info")

    def save(self):
        if not self._built:
            return
        grade = self._read_slots()
        if grade is None:
            self.show_tab(TABS[1])
            return
        nova_fila = os.path.normpath(self.queue_var.get().strip())
        nova_post = os.path.normpath(self.posted_var.get().strip())
        if os.path.normcase(nova_fila) == os.path.normcase(nova_post):
            self.show_tab(TABS[2])
            self._warn("Folders", "The queue and the posted folder must be different "
                                  "folders.")
            return
        # Relido do disco: o formulario vai por cima do que estiver la AGORA.
        try:
            self.cfg = core.load_config()
        except Exception as e:
            confirm.inform(self, "Save", "Could not read config.json: %s" % e)
            return
        antes = dict(self.cfg)
        c = self._collect_base()
        if c is None:
            self.show_tab(TABS[1])
            return
        import planner
        if grade != planner.slots(antes) or "shorts_slots" in c:
            c["shorts_slots"] = grade
        c["meta_app_id"] = self.meta_id.get().strip()
        c["meta_app_secret"] = self.meta_secret.get().strip()
        c["meta_reels_enabled"] = bool(self.reels_on.get())
        c["queue_folder"] = nova_fila
        c["posted_folder"] = nova_post
        import i18n
        lang_antes = antes.get("language") or i18n.current()
        c["language"] = self._lang_code()
        # Chave que nao existia e continua vazia nao conta como mudanca.
        mudou = sorted(k for k in set(c) | set(antes)
                       if c.get(k) != antes.get(k)
                       and not (c.get(k) in ("", None) and antes.get(k) in ("", None)))
        if not mudou:
            self.shell.toast("Nothing to save · no field changed", "info")
            return
        if not self._move_queue(core.queue_dir(antes), nova_fila):
            self.show_tab(TABS[2])
            return
        try:
            core.save_config(c)
        except Exception as e:
            confirm.inform(self, "Save", "Could not write config.json: %s" % e)
            return
        self.cfg = c
        self.shell.settings_saved(c)
        self.note.configure(text="Saved at %s  ·  %d setting%s changed"
                            % (datetime.now().strftime("%H:%M:%S"), len(mudou),
                               "" if len(mudou) == 1 else "s"))
        self.shell.toast("Settings saved · %d change%s"
                         % (len(mudou), "" if len(mudou) == 1 else "s"))
        self._fill_accounts()
        if c["language"] != lang_antes:
            if confirm.ask(self, "Language",
                           "Restart ViajanteUp now to change the language?",
                           ok="Restart now", cancel="Later"):
                self.shell.restart()

    def _move_queue(self, velha, nova):
        """Changing the queue folder carries the waiting videos along: the queue
        stores file names, so they must be in the new folder. True = go on."""
        if os.path.normcase(os.path.abspath(velha)) == os.path.normcase(os.path.abspath(nova)):
            return True
        pend = [r["filename"] for r in core.load_manifest()
                if (r.get("status") or "pending") != "posted"
                and os.path.exists(os.path.join(velha, r.get("filename", "")))]
        if not pend:
            return True
        if not confirm.ask(self, "Queue folder",
                           "%d video(s) waiting in the queue will be moved to the new "
                           "folder:\n\n%s\n\nContinue?" % (len(pend), nova),
                           ok="Move them", cancel="Cancel"):
            return False
        os.makedirs(nova, exist_ok=True)
        import manifest_lock
        with manifest_lock.FileLock(core.MANIFEST_PATH):
            for f in pend:
                try:
                    shutil.move(os.path.join(velha, f), os.path.join(nova, f))
                except OSError as e:
                    confirm.warn(self, "Queue folder", "Could not move %s: %s" % (f, e))
                    return False
        return True
