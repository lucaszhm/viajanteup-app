# -*- coding: utf-8 -*-
"""TikTok tab.

The videos are the same files already published as Shorts, so this tab does
not ingest anything from disk: it IMPORTS rows from the YouTube manifest and
points at the very same file. Nothing is copied.

The caption is seeded from the Short's title plus its tags turned into
hashtags - the metadata was already written by the AI on the YouTube side, so
there is no reason to generate it twice.
"""
import os
import re
import threading
from datetime import datetime, timedelta
from tkinter import messagebox, ttk

import customtkinter as ctk

import errorlog
import tiktok_queue as tq
import tiktok_upload as tt
import upload_short as core
from . import confirm
from . import theme as T
from .common import valid_date, valid_time
from .tiktok_post import TikTokPostDialog
from .uithread import post

COLS = ("date", "time", "caption", "file", "status")
HEADERS = {"date": "Date", "time": "Time", "caption": "Caption",
           "file": "Local file", "status": "Status"}
WIDTHS = {"date": 100, "time": 62, "caption": 380, "file": 190, "status": 110}


def caption_from_row(row):
    """Short title + its tags as hashtags - TikTok reads hashtags in the body.

    Some older Short titles already carry hashtags inline ("Copa do mundo e
    assim! #shorts #viagem"), so anything already in the title is skipped -
    otherwise the caption repeats the same tag twice.
    """
    title = (row.get("title") or "").strip()
    in_title = {m.lower() for m in re.findall(r"#([\wÀ-ɏ-]+)", title)}
    tags, seen = [], set(in_title)
    for t in (row.get("tags") or "").split(";"):
        t = t.strip().replace(" ", "")
        k = t.lower()
        if t and k not in seen:
            seen.add(k)
            tags.append(t)
    hashtags = " ".join("#" + t for t in tags[:8])
    return (title + ("\n\n" + hashtags if hashtags else ""))[:2200]


class TikTokTab(ctk.CTkFrame):
    def __init__(self, parent, shell):
        super().__init__(parent, fg_color="transparent")
        self.shell = shell
        self._busy = False
        if hasattr(shell, "watch_busy"):
            shell.watch_busy(lambda: self._busy and "a TikTok post")
        self._creator = None          # cache do creator_info da sessao

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        self._build_account(0)
        self._build_toolbar(1)
        self._build_table(2)
        self._build_footer(3)
        self.refresh()

    @property
    def cfg(self):
        return self.shell.cfg

    # ----------------------------------------------------------- conexao
    def _build_account(self, row):
        self.acct = ctk.CTkFrame(self, fg_color=T.BG_CARD,
                                 corner_radius=T.RADIUS, border_width=1,
                                 border_color=T.BORDER)
        self.acct.grid(row=row, column=0, sticky="ew", padx=T.PAD,
                       pady=(T.PAD, T.GAP))
        self.acct.grid_columnconfigure(0, weight=1)
        self.acct_lbl = ctk.CTkLabel(self.acct, text="", font=T.F_BODY(),
                                     text_color=T.TEXT, anchor="w",
                                     justify="left")
        self.acct_lbl.grid(row=0, column=0, sticky="w", padx=T.PAD, pady=12)
        self.connect_btn = ctk.CTkButton(
            self.acct, text="Connect TikTok", command=self.connect, width=150,
            height=32, corner_radius=T.RADIUS, font=T.F_BODY(),
            fg_color="transparent", border_width=1, border_color=T.ACCENT,
            text_color=T.ACCENT, hover_color=T.BG_HOVER)
        self.connect_btn.grid(row=0, column=1, padx=T.PAD)
        self._refresh_account()

    def _refresh_account(self):
        if not tt.has_credentials(self.cfg):
            self.acct_lbl.configure(text=tt.NO_KEYS, text_color=T.WARN)
            self.connect_btn.configure(text="Open Settings")
        elif not tt.is_connected(self.cfg):
            self.acct_lbl.configure(text="Not connected. Click Connect TikTok and "
                                         "sign in with your account.",
                                    text_color=T.WARN)
            self.connect_btn.configure(text="Connect TikTok")
        else:
            who = ""
            if self._creator:
                who = " as %s" % (self._creator.get("creator_nickname") or "")
            self.acct_lbl.configure(text="Connected%s." % who, text_color=T.OK)
            self.connect_btn.configure(text="Reconnect")

    def connect(self):
        if not tt.has_credentials(self.cfg):
            try:
                self.shell.show("settings")
            except Exception:
                pass
            return
        self.connect_btn.configure(state="disabled", text="Waiting...")
        self.shell.log("TikTok: a browser window opened. Authorize the app.")
        threading.Thread(target=self._connect_worker, daemon=True).start()

    def _connect_worker(self):
        try:
            tt.connect(self.cfg, log=lambda m: post(self.shell.log, m))
            post(self._connect_done, None)
        except Exception as e:
            post(self._connect_done, str(e))

    def _connect_done(self, err):
        self.connect_btn.configure(state="normal")
        if err:
            self._refresh_account()
            self.shell.log("TikTok: %s" % err)
            messagebox.showerror("Could not connect", err)
            return
        self._creator = None
        self._refresh_account()
        self.shell.log("TikTok account connected.")

    # ----------------------------------------------------------- toolbar
    def _build_toolbar(self, row):
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=row, column=0, sticky="ew", padx=T.PAD, pady=(0, T.GAP))
        self.post_btn = ctk.CTkButton(
            bar, text="Post selected", command=self.post_selected, height=34,
            width=130, corner_radius=T.RADIUS, font=T.font(13, "bold"),
            fg_color=T.ACCENT, hover_color=T.ACCENT_HOV)
        self.post_btn.pack(side="right")
        for text, cmd, w in (("Add videos…", self.add_files, 130),
                             ("Import from YouTube", self.import_dialog, 170),
                             ("Edit caption", self.edit_caption, 112),
                             ("Reschedule", self.reschedule, 106),
                             ("Remove", self.remove_selected, 90)):
            ctk.CTkButton(bar, text=text, command=cmd, height=34, width=w,
                          corner_radius=T.RADIUS, font=T.F_BODY(),
                          fg_color="transparent", border_width=1,
                          border_color=T.BORDER, text_color=T.TEXT,
                          hover_color=T.BG_HOVER).pack(side="left", padx=(0, 6))

    def _build_table(self, row):
        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.grid(row=row, column=0, sticky="nsew", padx=T.PAD)
        wrap.grid_columnconfigure(0, weight=1)
        wrap.grid_rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(wrap, columns=COLS, show="headings",
                                 selectmode="extended")
        for c in COLS:
            self.tree.heading(c, text=HEADERS[c],
                              command=lambda col=c: self._sort_by(col))
            self.tree.column(c, width=WIDTHS[c], anchor="w")
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)
        T.tag_colors(self.tree)
        self.tree.bind("<Double-1>", lambda _e: self.edit_caption())
        self._sort_col, self._sort_rev = None, False

    def _build_footer(self, row):
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=row, column=0, sticky="ew", padx=T.PAD, pady=(T.GAP, 6))
        bar.grid_columnconfigure(0, weight=1)
        self.summary = ctk.CTkLabel(bar, text="", font=T.F_SMALL(),
                                    text_color=T.TEXT_MUTED, anchor="w")
        self.summary.grid(row=0, column=0, sticky="w")
        self.progress = ctk.CTkProgressBar(self, height=8, corner_radius=4,
                                           progress_color=T.ACCENT)
        self.progress.grid(row=4, column=0, sticky="ew", padx=T.PAD,
                           pady=(0, T.PAD))
        self.progress.set(0)

    # -------------------------------------------------------------- dados
    def refresh(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        rows = tq.load()
        rows.sort(key=lambda r: (r.get("scheduled_date", ""),
                                 r.get("scheduled_time", "")))
        pend = 0
        for r in rows:
            st = r.get("status", "pending")
            tag = {"uploaded": "posted", "failed": "failed"}.get(st, "ready")
            if st != "uploaded":
                pend += 1
            cap = (r.get("caption") or "").replace("\n", " ")[:90]
            self.tree.insert("", "end", iid=r["job_id"],
                             values=(r.get("scheduled_date", ""),
                                     r.get("scheduled_time", ""), cap,
                                     r.get("display_name", ""),
                                     r.get("note") or st),
                             tags=(tag,))
        self.summary.configure(text="%d in queue  •  %d waiting"
                                    % (len(rows), pend))

    def _sort_by(self, col):
        self._sort_rev = not self._sort_rev if self._sort_col == col else False
        self._sort_col = col
        items = [(self.tree.set(i, col), i) for i in self.tree.get_children("")]
        items.sort(key=lambda t: core.natural_key(t[0]), reverse=self._sort_rev)
        for pos, (_v, iid) in enumerate(items):
            self.tree.move(iid, "", pos)

    # ----------------------------------------------------------- importar
    def add_files(self):
        from tkinter import filedialog
        paths = filedialog.askopenfilenames(
            parent=self.winfo_toplevel(), title="Choose videos for TikTok",
            filetypes=[("Videos", "*.mp4 *.mov *.webm"), ("All files", "*.*")])
        if not paths:
            return
        already = {os.path.normcase(os.path.normpath(r["source_path"]))
                   for r in tq.load()}
        today = datetime.now().strftime("%Y-%m-%d")
        added = 0
        for path in paths:
            path = os.path.normpath(path)
            if os.path.normcase(path) in already:
                continue
            already.add(os.path.normcase(path))
            name = os.path.splitext(os.path.basename(path))[0]
            tq.add(path, caption=name, scheduled_date=today,
                   scheduled_time=core.best_time_for_date(self.cfg, today) or "18:00")
            added += 1
        self.shell.log("TikTok: added %d video(s)." % added)
        self.refresh()

    def import_dialog(self):
        dlg = ImportDialog(self.winfo_toplevel(), self.cfg)
        self.wait_window(dlg)
        if not dlg.result:
            return
        n = self._import(**dlg.result)
        self.refresh()
        confirm.inform(self, "Imported", "%d video(s) added to the TikTok queue."
                                        % n)

    def _import(self, include_posted, include_pending, start, interval, per_day):
        cfg = self.cfg
        rows = core.load_manifest()
        already = {r["source_path"] for r in tq.load()}
        chosen = []
        for r in rows:
            posted = r.get("status") == "posted"
            if posted and not include_posted:
                continue
            if not posted and not include_pending:
                continue
            path = (core.find_posted_file(cfg, r) if posted else
                    os.path.join(core.queue_dir(cfg), r["filename"]))
            if not path or not os.path.exists(path) or path in already:
                continue
            chosen.append((r, path))
        # Ordem cronologica: o mais antigo entra primeiro na fila do TikTok.
        chosen.sort(key=lambda t: (t[0].get("posted_at", "")
                                   or t[0].get("scheduled_date", "")))
        day, slot, added = start, 0, 0
        for r, path in chosen:
            tq.add(path, caption=caption_from_row(r),
                   scheduled_date=day.strftime("%Y-%m-%d"),
                   scheduled_time=core.best_time_for_date(
                       cfg, day.strftime("%Y-%m-%d")) or "18:00",
                   display_name=r.get("display_name") or r["filename"])
            added += 1
            slot += 1
            if slot >= per_day:
                slot = 0
                day += timedelta(days=interval)
        self.shell.log("TikTok: imported %d video(s)." % added)
        return added

    # ------------------------------------------------------------- editar
    def _sel_rows(self):
        ids = set(self.tree.selection())
        return [r for r in tq.load() if r["job_id"] in ids]

    def edit_caption(self):
        rows = self._sel_rows()
        if len(rows) != 1:
            confirm.inform(self, "Caption", "Select one video.")
            return
        dlg = CaptionDialog(self.winfo_toplevel(), rows[0].get("caption", ""))
        self.wait_window(dlg)
        if dlg.result is not None:
            tq.update(rows[0]["job_id"], {"caption": dlg.result})
            self.refresh()

    def reschedule(self):
        rows = self._sel_rows()
        if not rows:
            confirm.inform(self, "Reschedule", "Select at least one video.")
            return
        dlg = CaptionDialog(self.winfo_toplevel(), "", schedule=True)
        self.wait_window(dlg)
        if not dlg.result:
            return
        d, t = dlg.result
        for r in rows:
            tq.update(r["job_id"], {"scheduled_date": d, "scheduled_time": t})
        self.refresh()
        self.shell.log("TikTok: rescheduled %d video(s)." % len(rows))

    def shortcut(self, name):
        """Espaco = pre-visualizar, Delete = remover (confirma)."""
        if not self.tree.selection():
            if name == "space" and self.shell.preview_open():
                self.shell.close_preview()
                return True
            return False
        if name == "space":
            rows = self._sel_rows()
            if rows:
                self.shell.preview(rows[0].get("source_path", ""),
                                   rows[0].get("display_name", ""))
            return True
        if name == "delete":
            self.remove_selected()
            return True
        return False

    def remove_selected(self):
        rows = self._sel_rows()
        if not rows:
            return
        if not messagebox.askyesno("Remove", "Remove %d row(s) from the TikTok "
                                             "queue?\n\nThe files stay on disk."
                                             % len(rows)):
            return
        tq.remove([r["job_id"] for r in rows])
        self.refresh()

    # ------------------------------------------------------------- postar
    def post_selected(self):
        if self._busy:
            return
        rows = [r for r in self._sel_rows() if r.get("status") != "uploaded"]
        if len(rows) != 1:
            confirm.inform(self, "Post", "Select exactly one video to post.")
            return
        row = rows[0]
        if not tt.is_connected(self.cfg):
            confirm.inform(self, "Not connected", "Connect the TikTok account first.")
            return
        try:
            # Exigido pela auditoria: consultar antes de CADA post.
            self._creator = tt.creator_info(self.cfg)
        except tt.TikTokError as e:
            messagebox.showerror("TikTok", tt.explain(e))
            return
        self._refresh_account()
        dlg = TikTokPostDialog(self.winfo_toplevel(), self._creator, row,
                               caption=row.get("caption", ""))
        self.wait_window(dlg)
        if not dlg.result:
            return
        self._busy = True
        self.post_btn.configure(state="disabled", text="Posting...")
        threading.Thread(target=self._worker, args=(row, dlg.result),
                         daemon=True).start()

    def _worker(self, row, opts):
        try:
            pid = tt.direct_post(
                self.cfg, row["source_path"], opts["post_info"],
                info_creator=self._creator, commercial=opts["commercial"],
                your_brand=opts["your_brand"],
                branded_content=opts["branded_content"],
                on_progress=lambda f: post(self.progress.set, f),
                log=lambda m: post(self.shell.log, m))
            # TikTok asks clients to follow the post until it is processed.
            status = tt.wait_for_processing(
                self.cfg, pid, log=lambda m: post(self.shell.log, m))
            tq.mark_uploaded(row["job_id"], pid)
            post(self.shell.log, "TikTok: status %s" % status)
            post(self._done, row, None)
        except Exception as e:
            tq.mark_failed(row["job_id"], e)
            errorlog.record("tiktok.upload", e,
                            row.get("display_name") or row.get("job_id", ""))
            post(self._done, row, tt.explain(e))

    def _done(self, row, err):
        self._busy = False
        self.post_btn.configure(state="normal", text="Post selected")
        self.progress.set(0)
        self.refresh()
        if err:
            self.shell.log("TikTok failed: %s" % err)
            messagebox.showerror("TikTok", err)
            return
        self.shell.log("TikTok: posted '%s'." % row.get("display_name"))
        self.shell.toast("Sent to TikTok · processing takes a few minutes "
                         "(stays private until the audit)", ms=6000)


class CaptionDialog(ctk.CTkToplevel):
    """Caption editor, or a small date/time prompt when schedule=True."""

    def __init__(self, parent, value, schedule=False):
        super().__init__(parent)
        self.title("Reschedule" if schedule else "Caption")
        self.configure(fg_color=T.BG_APP)
        self.result = None
        self.schedule = schedule
        self.transient(parent)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.after(120, lambda: self.grab_set())

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=T.PAD + 4, pady=T.PAD)

        if schedule:
            ctk.CTkLabel(body, text="Date (YYYY-MM-DD)", font=T.F_BODY(),
                         text_color=T.TEXT, anchor="w").pack(fill="x")
            self.date_var = ctk.StringVar(
                value=(datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d"))
            ctk.CTkEntry(body, textvariable=self.date_var, height=34,
                         corner_radius=T.RADIUS, font=T.F_BODY(),
                         border_color=T.BORDER).pack(fill="x", pady=(4, 10))
            ctk.CTkLabel(body, text="Time (HH:MM)", font=T.F_BODY(),
                         text_color=T.TEXT, anchor="w").pack(fill="x")
            self.time_var = ctk.StringVar(value="18:00")
            ctk.CTkEntry(body, textvariable=self.time_var, height=34,
                         corner_radius=T.RADIUS, font=T.F_BODY(),
                         border_color=T.BORDER).pack(fill="x", pady=(4, 0))
            w, h = 420, 230
        else:
            ctk.CTkLabel(body, text="Caption (max 2200)", font=T.F_BODY(),
                         text_color=T.TEXT, anchor="w").pack(fill="x")
            self.box = ctk.CTkTextbox(body, height=220, corner_radius=T.RADIUS,
                                      font=T.F_BODY(), border_width=1,
                                      border_color=T.BORDER, fg_color=T.BG_CARD)
            self.box.pack(fill="both", expand=True, pady=(4, 0))
            self.box.insert("1.0", value or "")
            w, h = 620, 380

        bar = ctk.CTkFrame(body, fg_color="transparent")
        bar.pack(fill="x", pady=(16, 0))
        ctk.CTkButton(bar, text="Cancel", command=self.destroy, width=100,
                      corner_radius=T.RADIUS, font=T.F_BODY(),
                      fg_color="transparent", border_width=1,
                      border_color=T.BORDER, text_color=T.TEXT,
                      hover_color=T.BG_HOVER).pack(side="right", padx=(8, 0))
        ctk.CTkButton(bar, text="Save", command=self._ok, width=110,
                      corner_radius=T.RADIUS, font=T.font(13, "bold"),
                      fg_color=T.ACCENT, hover_color=T.ACCENT_HOV).pack(side="right")

        self.update_idletasks()
        px, py = parent.winfo_rootx(), parent.winfo_rooty()
        pw, ph = parent.winfo_width(), parent.winfo_height()
        self.geometry("%dx%d+%d+%d" % (w, h, px + (pw - w) // 2, py + ph // 4))

    def _ok(self):
        if self.schedule:
            d, t = self.date_var.get().strip(), self.time_var.get().strip()
            if not valid_date(d) or not valid_time(t) or not t:
                messagebox.showwarning("Reschedule",
                                       "Use YYYY-MM-DD and HH:MM.", parent=self)
                return
            self.result = (d, t)
        else:
            self.result = self.box.get("1.0", "end").strip()[:2200]
        self.destroy()


class ImportDialog(ctk.CTkToplevel):
    """Pulls rows from the YouTube manifest into the TikTok queue."""

    def __init__(self, parent, cfg):
        super().__init__(parent)
        self.title("Import from YouTube")
        self.configure(fg_color=T.BG_APP)
        self.result = None
        self.transient(parent)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.after(120, lambda: self.grab_set())

        rows = core.load_manifest()
        n_posted = sum(1 for r in rows if r.get("status") == "posted")
        n_pending = len(rows) - n_posted

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=T.PAD + 4, pady=T.PAD)
        ctk.CTkLabel(body, text="Reuse the Shorts you already published",
                     font=T.F_SECTION(), text_color=T.TEXT,
                     anchor="w").pack(fill="x", pady=(0, 4))
        ctk.CTkLabel(body, text="The caption starts as the Short's title plus its "
                                "tags as hashtags. Nothing is copied on disk - "
                                "the TikTok queue points at the same files.",
                     font=T.F_SMALL(), text_color=T.TEXT_MUTED, anchor="w",
                     justify="left", wraplength=470).pack(fill="x", pady=(0, 12))

        self.posted = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(body, text="Already published (%d)" % n_posted,
                        variable=self.posted, font=T.F_BODY(),
                        text_color=T.TEXT, fg_color=T.ACCENT,
                        hover_color=T.ACCENT_HOV, corner_radius=4).pack(
            anchor="w", pady=4)
        self.pending = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(body, text="Still in the queue (%d)" % n_pending,
                        variable=self.pending, font=T.F_BODY(),
                        text_color=T.TEXT, fg_color=T.ACCENT,
                        hover_color=T.ACCENT_HOV, corner_radius=4).pack(
            anchor="w", pady=4)

        grid = ctk.CTkFrame(body, fg_color="transparent")
        grid.pack(fill="x", pady=(14, 0))
        grid.grid_columnconfigure((0, 1, 2), weight=1)
        self.start_var = ctk.StringVar(
            value=(datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d"))
        self.per_day_var = ctk.StringVar(value="1")
        self.interval_var = ctk.StringVar(value="1")
        for col, (label, var) in enumerate((("Start date", self.start_var),
                                            ("Per day", self.per_day_var),
                                            ("Every N days", self.interval_var))):
            ctk.CTkLabel(grid, text=label, font=T.F_SMALL(),
                         text_color=T.TEXT_MUTED).grid(row=0, column=col,
                                                       sticky="w", padx=(0, 8))
            ctk.CTkEntry(grid, textvariable=var, height=34,
                         corner_radius=T.RADIUS, font=T.F_BODY(),
                         border_color=T.BORDER).grid(row=1, column=col,
                                                     sticky="ew", padx=(0, 8))

        bar = ctk.CTkFrame(body, fg_color="transparent")
        bar.pack(fill="x", pady=(18, 0))
        ctk.CTkButton(bar, text="Cancel", command=self.destroy, width=100,
                      corner_radius=T.RADIUS, font=T.F_BODY(),
                      fg_color="transparent", border_width=1,
                      border_color=T.BORDER, text_color=T.TEXT,
                      hover_color=T.BG_HOVER).pack(side="right", padx=(8, 0))
        ctk.CTkButton(bar, text="Import", command=self._ok, width=120,
                      corner_radius=T.RADIUS, font=T.font(13, "bold"),
                      fg_color=T.ACCENT, hover_color=T.ACCENT_HOV).pack(side="right")

        self.update_idletasks()
        w, h = 540, 400
        px, py = parent.winfo_rootx(), parent.winfo_rooty()
        pw, ph = parent.winfo_width(), parent.winfo_height()
        self.geometry("%dx%d+%d+%d" % (w, h, px + (pw - w) // 2, py + ph // 5))

    def _ok(self):
        if not (self.posted.get() or self.pending.get()):
            messagebox.showwarning("Import", "Tick at least one source.",
                                   parent=self)
            return
        if not valid_date(self.start_var.get().strip()):
            messagebox.showwarning("Import", "Start date must be YYYY-MM-DD.",
                                   parent=self)
            return
        try:
            per_day = max(1, int(self.per_day_var.get().strip()))
            interval = max(1, int(self.interval_var.get().strip()))
        except ValueError:
            messagebox.showwarning("Import", "Per day and interval must be "
                                             "whole numbers.", parent=self)
            return
        self.result = {
            "include_posted": self.posted.get(),
            "include_pending": self.pending.get(),
            "start": datetime.strptime(self.start_var.get().strip(), "%Y-%m-%d"),
            "interval": interval,
            "per_day": per_day,
        }
        self.destroy()
