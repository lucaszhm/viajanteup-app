# -*- coding: utf-8 -*-
"""Library tab: how each published video is doing, and recycling.

A "dud" is a video old enough to have been judged (dud_min_age_days) that is
still under dud_view_threshold views. Those get highlighted so a second shot
with a different title is one click away - a new title is the whole point of
re-queueing, so this tab offers to open the editor right after.
"""
import threading
from datetime import datetime, timedelta
from tkinter import messagebox, ttk

import customtkinter as ctk

import ai
import durations
import upload_short as core
from . import confirm
from . import theme as T
from .common import clean_tags, strip_trailing_hashtags
from .uithread import post

COLS = ("published", "title", "length", "views", "likes", "comments",
        "age", "flag")
HEADERS = {"published": "Published", "title": "YouTube title",
           "length": "Length", "views": "Views", "likes": "Likes",
           "comments": "Comments", "age": "Age (d)", "flag": "Status"}
WIDTHS = {"published": 105, "title": 290, "length": 75, "views": 80,
          "likes": 65, "comments": 85, "age": 65, "flag": 85}


class LibraryTab(ctk.CTkFrame):
    def __init__(self, parent, shell, kind="short"):
        super().__init__(parent, fg_color="transparent")
        self.shell = shell
        self.kind = kind          # 'short' | 'long'
        self._stats_busy = False

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=T.PAD, pady=(T.PAD, T.GAP))
        self.requeue_btn = ctk.CTkButton(
            bar, text="Re-queue selected", command=self.requeue_selected,
            height=34, width=150, corner_radius=T.RADIUS,
            font=T.font(13, "bold"), fg_color=T.ACCENT, hover_color=T.ACCENT_HOV)
        self.requeue_btn.pack(side="right")
        self.views_btn = ctk.CTkButton(
            bar, text="Refresh views", command=self.refresh_views, height=34,
            width=126, corner_radius=T.RADIUS, font=T.F_BODY(),
            fg_color="transparent", border_width=1, border_color=T.BORDER,
            text_color=T.TEXT, hover_color=T.BG_HOVER)
        self.views_btn.pack(side="left")
        self.ai_var = ctk.BooleanVar(
            value=bool(shell.cfg.get("requeue_ai_metadata", True)))
        ctk.CTkSwitch(bar, text="Fresh AI title on re-queue",
                      variable=self.ai_var, command=self._save_ai_pref,
                      font=T.F_SMALL(), text_color=T.TEXT_MUTED,
                      progress_color=T.ACCENT, button_color="#ffffff").pack(
            side="left", padx=(14, 0))
        ctk.CTkLabel(bar, text="Red rows are old enough to judge and still under "
                               "the view threshold.",
                     font=T.F_SMALL(), text_color=T.TEXT_MUTED).pack(
            side="left", padx=(14, 0))

        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.grid(row=1, column=0, sticky="nsew", padx=T.PAD)
        wrap.grid_columnconfigure(0, weight=1)
        wrap.grid_rowconfigure(0, weight=1)

        self.tree = ttk.Treeview(wrap, columns=COLS, show="headings",
                                 selectmode="browse")
        for c in COLS:
            self.tree.heading(c, text=HEADERS[c],
                              command=lambda col=c: self._sort_by(col))
            self.tree.column(c, width=WIDTHS[c], anchor="w")
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)
        T.tag_colors(self.tree)

        self.summary = ctk.CTkLabel(self, text="", font=T.F_SMALL(),
                                    text_color=T.TEXT_MUTED, anchor="w")
        self.summary.grid(row=2, column=0, sticky="ew", padx=T.PAD,
                          pady=(T.GAP, T.PAD))

        self._sort_col, self._sort_rev = None, False
        self.refresh()

    @property
    def cfg(self):
        return self.shell.cfg

    # ------------------------------------------------------------------ data
    def refresh(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        stats = core.load_stats()
        min_age = int(self.cfg.get("dud_min_age_days", 7))
        # Limiar proprio por tipo: 300 views num Short e 300 views num video
        # de 40 minutos nao querem dizer a mesma coisa.
        key = ("dud_view_threshold" if self.kind == "short"
               else "dud_view_threshold_long")
        threshold = int(self.cfg.get(key, 300))
        posted = [r for r in core.load_manifest() if r.get("status") == "posted"]
        posted.sort(key=lambda r: r.get("posted_at", ""), reverse=True)
        dur = durations.ensure([r.get("video_id") for r in posted],
                               core.get_authenticated_service,
                               log=self.shell.log)
        # 'unknown' aparece nas duas abas: melhor duplicar do que esconder.
        posted = [r for r in posted
                  if durations.kind_of(r.get("video_id"), dur)
                  in (self.kind, "unknown")]
        today = datetime.now()
        n_duds = 0

        for r in posted:
            s = stats.get(r.get("video_id", ""))
            # Age counts from the go-live date; posted_at is the fallback.
            age, age_days = "", None
            base = r.get("scheduled_date") or (r.get("posted_at", "")[:10])
            if base:
                try:
                    age_days = (today - datetime.strptime(base, "%Y-%m-%d")).days
                    age = str(max(age_days, 0))
                except ValueError:
                    pass
            if s:
                views, likes, comments = s["views"], s["likes"], s["comments"]
                is_dud = (age_days is not None and age_days >= min_age
                          and views < threshold)
                flag = "dud" if is_dud else "ok"
                tags = ("dud",) if is_dud else ()
                n_duds += 1 if is_dud else 0
            else:
                views = likes = comments = "—"
                flag, tags = "no data", ("nostats",)
            self.tree.insert("", "end", iid=r["job_id"],
                             values=(r.get("posted_at", "")[:10],
                                     r.get("title", ""),
                                     durations.hms(dur.get(r.get("video_id"))),
                                     views, likes, comments, age, flag),
                             tags=tags)
        self.summary.configure(
            text="%d Shorts   •   %d dud(s)   •   under %d views after %d days"
                 % (len(posted), n_duds, threshold, min_age))

    def _sort_by(self, col):
        self._sort_rev = not self._sort_rev if self._sort_col == col else False
        self._sort_col = col
        items = [(self.tree.set(i, col), i) for i in self.tree.get_children("")]
        items.sort(key=lambda t: core.natural_key(t[0]), reverse=self._sort_rev)
        for pos, (_v, iid) in enumerate(items):
            self.tree.move(iid, "", pos)

    # -------------------------------------------------------------- estatisticas
    def refresh_views(self):
        if self._stats_busy:
            return
        self._stats_busy = True
        self.views_btn.configure(state="disabled", text="Fetching...")
        self.shell.log("Fetching latest view counts from YouTube...")
        threading.Thread(target=self._views_worker, daemon=True).start()

    def _views_worker(self):
        try:
            n = core.collect_stats(self.cfg)
            post(self._views_done, n, None)
        except Exception as e:
            post(self._views_done, 0, str(e))

    def _views_done(self, n, err):
        self._stats_busy = False
        self.views_btn.configure(state="normal", text="Refresh views")
        if err:
            self.shell.log("Could not refresh views: %s" % err)
            messagebox.showerror("Refresh views", err)
            return
        self.shell.log("Recorded view counts for %d video(s)." % n)
        self.refresh()

    # -------------------------------------------------------------- reciclagem
    def _save_ai_pref(self):
        try:
            cfg = core.load_config()
            cfg["requeue_ai_metadata"] = bool(self.ai_var.get())
            core.save_config(cfg)
            self.shell.cfg = cfg
        except Exception as e:
            self.shell.log("Could not save the setting: %s" % e)

    def _next_start_date(self):
        """The end of the queue, never a day that already passed."""
        return core.next_free_date(self.cfg)

    def _rewrite_seed(self, row):
        """What we hand the AI.

        The whole point of recycling is a DIFFERENT angle, so the old title
        goes in as something to avoid, not as something to imitate.
        """
        old_title = (row.get("title") or "").strip()
        old_desc = strip_trailing_hashtags(row.get("description") or "")[:400]
        return ("%s. %s\n\n"
                "This video was already published with the title above and got "
                "few views. Write a DIFFERENT title, with another angle and "
                "another hook - do not reuse the same construction."
                % (old_title, old_desc))

    def requeue_selected(self):
        sel = self.tree.selection()
        if not sel:
            confirm.inform(self, "Re-queue", "Select a published video first.")
            return
        row = next((r for r in core.load_manifest() if r["job_id"] == sel[0]), None)
        if not row:
            return
        name = row.get("display_name") or row.get("title")
        when = self._next_start_date()
        date = when.strftime("%Y-%m-%d")
        time_ = core.best_time_for_date(self.cfg, date) or self.cfg.get("default_time", "")
        use_ai = bool(self.ai_var.get())

        if not messagebox.askyesno(
                "Re-queue video",
                "Re-upload '%s'?\n\nIt goes to the END of the queue, on %s at %s.\n%s"
                % (name, date, time_ or "(no time)",
                   "The AI will write a new title, description and tags."
                   if use_ai else "It keeps the old title, description and tags.")):
            return

        self.requeue_btn.configure(state="disabled", text="Re-queuing...")
        self.shell.log("Recycling '%s' to %s..." % (name, date))
        threading.Thread(target=self._requeue_worker,
                         args=(row, date, time_, use_ai, name), daemon=True).start()

    def _requeue_worker(self, row, date, time_, use_ai, name):
        try:
            new_id = core.requeue_video(self.cfg, row, date, scheduled_time=time_)
        except Exception as e:
            post(self._requeue_done, None, name, str(e), False)
            return
        if not use_ai:
            post(self._requeue_done, new_id, name, None, False)
            return
        # O video ja esta na fila; se a IA falhar, a linha continua valida com
        # o titulo antigo - por isso o requeue vem primeiro.
        try:
            data = ai.optimize(self._rewrite_seed(row), self.cfg)
            titles = data.get("titles") or []
            if not titles:
                raise ai.AIError("the model returned no titles")
            core.manifest_update(new_id, {
                "title": titles[0][:100],
                "description": strip_trailing_hashtags(data.get("description", "")),
                "tags": clean_tags(data.get("hashtags", [])),
            })
            post(self._requeue_done, new_id, name, None, True)
        except Exception as e:
            post(self._requeue_done, new_id, name,
                       "queued, but the AI failed: %s" % e, False)

    def _requeue_done(self, new_id, name, err, ai_ok):
        self.requeue_btn.configure(state="normal", text="Re-queue selected")
        self.refresh()
        self.shell.refresh_page("queue")
        if new_id is None:
            self.shell.log("Re-queue failed: %s" % err)
            messagebox.showerror("Re-queue failed", err)
            return
        if err:
            self.shell.log(err)
        row = next((r for r in core.load_manifest() if r["job_id"] == new_id), None)
        new_title = (row or {}).get("title", "")
        self.shell.log("Recycled '%s'%s" % (name, " with a fresh AI title." if ai_ok
                                            else "."))
        msg = "Back in the queue at the end.\n\n"
        if ai_ok:
            msg += "New title:\n%s\n\nOpen it to review?" % new_title
        else:
            msg += "It kept the old title.\n\nOpen it to write a new one?"
        if messagebox.askyesno("Re-queued", msg):
            self.shell.focus_queue_row(new_id)
