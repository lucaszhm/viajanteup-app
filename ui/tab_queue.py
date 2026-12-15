# -*- coding: utf-8 -*-
"""Aba Fila: a tela principal do app.

Portada de gui.py. Toda a logica de manifesto, agendamento e upload continua
identica - o que mudou foi a aparencia e o fato de a aba nao ser mais a janela.
Ela conversa com a casca por tres metodos: shell.log(), shell.set_next_run() e
shell.cfg.

A tabela continua sendo ttk.Treeview: o CustomTkinter nao tem widget de tabela,
e com ~90 linhas a edicao estilo planilha e ordenacao por coluna importam mais
do que o canto arredondado.
"""
import os
import shutil
import threading
import tkinter as tk
import uuid
from datetime import datetime, timedelta
from tkinter import filedialog, messagebox, simpledialog, ttk

import customtkinter as ctk

import upload_short as core
from . import confirm
from . import theme as T
from .common import INLINE_FIELDS, PRIVACY_LABELS, to_manifest_field, valid_date, valid_time
from .dialogs import AutoScheduleDialog, BulkEditDialog, EditDialog
from .uithread import post

COLS = ("date", "time", "title", "file", "privacy", "status")
HEADERS = {"date": "Date", "time": "Time", "title": "YouTube title",
           "file": "Local file", "privacy": "Visibility", "status": "Status"}
WIDTHS = {"date": 100, "time": 62, "title": 330, "file": 210,
          "privacy": 100, "status": 90}


def _toolbar_button(master, text, command, primary=False):
    if primary:
        return ctk.CTkButton(master, text=text, command=command, height=34,
                             corner_radius=T.RADIUS, font=T.font(13, "bold"),
                             fg_color=T.ACCENT, hover_color=T.ACCENT_HOV)
    return ctk.CTkButton(master, text=text, command=command, height=34,
                         corner_radius=T.RADIUS, font=T.F_BODY(),
                         fg_color="transparent", border_width=1,
                         border_color=T.BORDER, text_color=T.TEXT,
                         hover_color=T.BG_HOVER)


class QueueTab(ctk.CTkFrame):
    def __init__(self, parent, shell):
        super().__init__(parent, fg_color="transparent")
        self.shell = shell
        self._busy = False
        if hasattr(shell, "watch_busy"):
            shell.watch_busy(lambda: self._busy and "a YouTube upload")
        self._uploading = set()

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self._build_toolbar()
        self._build_table()
        self._build_summary()
        self.refresh()

    # ------------------------------------------------------------------ cfg
    @property
    def cfg(self):
        return self.shell.cfg

    def log(self, msg):
        self.shell.log(msg)

    # -------------------------------------------------------------- widgets
    def _build_toolbar(self):
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=T.PAD, pady=(T.PAD, T.GAP))

        # O botao primario e empacotado PRIMEIRO: assim ele reserva o espaco
        # dele e, se a janela encolher, quem corta sao os secundarios.
        self.upload_btn = _toolbar_button(bar, "Upload now",
                                          self.upload_selected, primary=True)
        self.upload_btn.pack(side="right", padx=(8, 0))

        for text, cmd, w in (("+ Add", self.add_videos, 92),
                             ("Auto-schedule", self.auto_schedule, 126),
                             ("Best times", self.apply_best_times, 104),
                             ("Edit", self.edit_selected, 72),
                             ("Remove", self.remove_selected, 86),
                             ("Preview", self.play_selected, 86),
                             ("Bulk ▾", self._bulk_menu, 80)):
            b = _toolbar_button(bar, text, cmd)
            b.configure(width=w)
            b.pack(side="left", padx=(0, 6))
        # "Refresh" saiu daqui: o ↻ da barra de cima faz o mesmo.
        self.bulk_btn = b
        self.bulk = tk.Menu(self, tearoff=0)
        self.bulk.add_command(label="Move +1 day", command=lambda: self.shift_days(1))
        self.bulk.add_command(label="Move −1 day", command=lambda: self.shift_days(-1))
        self.bulk.add_command(label="Move +7 days", command=lambda: self.shift_days(7))
        self.bulk.add_separator()
        self.bulk.add_command(label="Add a tag…", command=self.add_tag)
        self.bulk.add_separator()
        self.bulk.add_command(label="Edit description / tags / visibility…",
                              command=self.edit_selected)

    def _build_table(self):
        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.grid(row=1, column=0, sticky="nsew", padx=T.PAD)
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
        self.tree.bind("<Double-1>", self.on_double_click)
        self.tree.bind("<Button-3>", self._context_menu)

        self.menu = tk.Menu(self, tearoff=0)
        self.menu.add_command(label="Preview", command=self.play_selected)
        self.menu.add_command(label="Edit", command=self.edit_selected)
        self.menu.add_command(label="Remove", command=self.remove_selected)
        self.menu.add_separator()
        self.menu.add_command(label="Move +1 day", command=lambda: self.shift_days(1))
        self.menu.add_command(label="Add a tag…", command=self.add_tag)

        # Drag-and-drop so existe se a casca conseguiu carregar o tkdnd.
        from .shell import DND_OK, DND_FILES
        if DND_OK:
            self.tree.drop_target_register(DND_FILES)
            self.tree.dnd_bind("<<Drop>>", self.on_drop)

        self._sort_col = None
        self._sort_rev = False

    def _build_summary(self):
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=2, column=0, sticky="ew", padx=T.PAD, pady=(T.GAP, T.PAD))
        self.summary = ctk.CTkLabel(bar, text="", font=T.F_SMALL(),
                                    text_color=T.TEXT_MUTED, anchor="w")
        self.summary.pack(side="left")
        ctk.CTkLabel(bar, text="Double-click a date, time, title or visibility "
                               "cell to edit it in place.",
                     font=T.F_SMALL(), text_color=T.TEXT_MUTED,
                     anchor="e").pack(side="right")

    # ---------------------------------------------------------------- dados
    def _sorted_rows(self):
        rows = core.load_manifest()
        rows.sort(key=lambda r: (r.get("scheduled_date", ""),
                                 r.get("scheduled_time", ""),
                                 core.natural_key(r.get("display_name")
                                                  or r.get("title", ""))))
        return rows

    def refresh(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        pending, next_due = 0, None
        for r in self._sorted_rows():
            status = r.get("status", "pending") or "pending"
            if status == "posted":
                continue                      # publicados moram no Historico
            title, date = r.get("title", ""), r.get("scheduled_date", "")
            if r["job_id"] in self._uploading:
                tag = "uploading"
            elif (not date) or (not title) or len(title) > 100:
                tag = "missing"
            else:
                tag = "ready"
            pending += 1
            if date and (next_due is None or date < next_due):
                next_due = date
            self.tree.insert("", "end", iid=r["job_id"],
                             values=(date, r.get("scheduled_time", ""), title,
                                     r.get("display_name") or r["filename"],
                                     r.get("privacy") or "public", status),
                             tags=(tag,))
        self.summary.configure(
            text="%d queued   \u2022   next date: %s" % (pending, next_due or "\u2014"))

    def _sort_by(self, col):
        """Ordena pela coluna clicada. Clicar de novo inverte."""
        self._sort_rev = not self._sort_rev if self._sort_col == col else False
        self._sort_col = col
        items = [(self.tree.set(i, col), i) for i in self.tree.get_children("")]
        items.sort(key=lambda t: core.natural_key(t[0]), reverse=self._sort_rev)
        for pos, (_v, iid) in enumerate(items):
            self.tree.move(iid, "", pos)

    def _selected(self):
        return list(self.tree.selection())

    def _find_row(self, job_id):
        for r in core.load_manifest():
            if r["job_id"] == job_id:
                return r
        return None

    def _apply_changes(self, job_ids, changes):
        manifest = core.load_manifest()
        idset = set(job_ids)
        for r in manifest:
            if r["job_id"] in idset and r.get("status") != "posted":
                r.update(changes)
        core.save_manifest(manifest)

    def _reschedule(self):
        try:
            run_at = core.schedule_next_run(self.cfg)
            if run_at:
                self.log("Next run armed for %s." % run_at.strftime("%d/%m %H:%M"))
                self.shell.set_next_run("⏰ Next run: %s"
                                        % run_at.strftime("%d/%m %H:%M"))
        except Exception as e:
            self.log("Could not arm the scheduler: %s" % e)

    # ------------------------------------------------- edicao direto na tabela
    def on_double_click(self, event):
        if self.tree.identify("region", event.x, event.y) != "cell":
            return
        colref = self.tree.identify_column(event.x)
        rowid = self.tree.identify_row(event.y)
        if not rowid:
            return
        field = COLS[int(colref[1:]) - 1]
        row = self._find_row(rowid)
        if not row or row.get("status") == "posted":
            return
        if field not in INLINE_FIELDS:
            self.edit_selected()              # arquivo/status -> editor completo
            return
        self._begin_inline(rowid, colref, field)

    def _begin_inline(self, rowid, colref, field):
        bbox = self.tree.bbox(rowid, colref)
        if not bbox:
            return
        x, y, w, h = bbox
        cur = self.tree.set(rowid, field)
        done = {"v": False}
        if field == "privacy":
            widget = ttk.Combobox(self.tree, values=PRIVACY_LABELS, state="readonly")
            widget.set(cur or "public")
        else:
            widget = tk.Entry(self.tree, bd=0, highlightthickness=1,
                              bg=T.pick(T.BG_CARD), fg=T.pick(T.TEXT),
                              insertbackground=T.pick(T.TEXT),
                              highlightcolor=T.pick(T.ACCENT),
                              highlightbackground=T.pick(T.ACCENT))
            widget.insert(0, cur)
            widget.select_range(0, "end")
        widget.place(x=x, y=y, width=w, height=h)
        widget.focus_set()

        def commit(_=None):
            if done["v"]:
                return
            done["v"] = True
            val = widget.get().strip()
            widget.destroy()
            self._commit_inline(rowid, field, val)

        def cancel(_=None):
            done["v"] = True
            widget.destroy()

        widget.bind("<Return>", commit)
        widget.bind("<Escape>", cancel)
        widget.bind("<FocusOut>", commit)
        if field == "privacy":
            widget.bind("<<ComboboxSelected>>", commit)

    def _commit_inline(self, job_id, field, val):
        if field == "title" and (not val or len(val) > 100):
            confirm.warn(self, "Title", "1 to 100 characters.")
            return
        if field == "date" and not valid_date(val):
            confirm.warn(self, "Date", "Use YYYY-MM-DD.")
            return
        if field == "time" and not valid_time(val):
            confirm.warn(self, "Time", "Use HH:MM (24h) or leave it blank.")
            return
        if field == "privacy" and val not in PRIVACY_LABELS:
            return
        self._apply_changes([job_id], {to_manifest_field(field): val})
        row = self._find_row(job_id)
        self.log("%s: %s = %r" % ((row.get("display_name") if row else job_id),
                                  field, val))
        self.refresh()
        self._reschedule()

    # ----------------------------------------------------- adicionar / soltar
    def _next_start_date(self):
        return core.next_free_date(self.cfg)

    def _ingest(self, paths, start_dt):
        qdir = core.queue_dir(self.cfg)
        os.makedirs(qdir, exist_ok=True)
        privacy = self.cfg.get("manifest_default_privacy", "public")
        deftime = self.cfg.get("default_time", "")
        desc = self.cfg.get("default_description", "")
        tags = ";".join(self.cfg.get("default_tags", []))
        comment = self.cfg.get("default_comment", "")
        exts = tuple(e.lower() for e in self.cfg["video_extensions"])
        cur, added = start_dt, 0
        # Ordem natural: 1,2,…,10,11 recebem dias consecutivos (nao 1,10,11,2).
        for src in sorted(paths, key=lambda p: core.natural_key(os.path.basename(p))):
            if not src.lower().endswith(exts):
                self.log("Skipped (not a video): %s" % os.path.basename(src))
                continue
            display = os.path.basename(src)
            job_id = uuid.uuid4().hex
            stem, ext = os.path.splitext(display)
            stored = "%s__%s%s" % (stem, job_id[:8], ext)
            try:
                shutil.copy2(src, os.path.join(qdir, stored))
            except Exception as e:
                self.log("Could not copy %s: %s" % (display, e))
                continue
            cur_date = cur.strftime("%Y-%m-%d")
            core.manifest_add(stored, core.default_title(self.cfg, src), cur_date,
                              scheduled_time=core.best_time_for_date(self.cfg, cur_date) or deftime,
                              privacy=privacy, description=desc, tags=tags,
                              display_name=display, job_id=job_id,
                              pinned_comment=comment)
            self.log("Queued: %s -> %s" % (display, cur_date))
            cur += timedelta(days=1)
            added += 1
        if added:
            self.refresh()
            self._reschedule()
        return added

    def add_videos(self):
        exts = " ".join("*" + e for e in self.cfg["video_extensions"])
        paths = filedialog.askopenfilenames(
            title="Choose videos (you can pick several)",
            filetypes=[("Videos", exts), ("All files", "*.*")])
        if not paths:
            return
        default_start = self._next_start_date().strftime("%Y-%m-%d")
        s = simpledialog.askstring(
            "Start date",
            "The first video goes live on which date?\n(YYYY-MM-DD - each next one +1 day)",
            initialvalue=default_start, parent=self)
        if not s or not valid_date(s.strip()):
            if s is not None:
                confirm.warn(self, "Start date", "Use the format YYYY-MM-DD.")
            return
        n = self._ingest(paths, datetime.strptime(s.strip(), "%Y-%m-%d"))
        if n:
            confirm.inform(self, 
                "Added",
                "%d video(s) queued, one per day.\n\nThey inherit your default "
                "description and tags. Edit any row to customise." % n)

    def on_drop(self, event):
        paths = list(self.tree.tk.splitlist(event.data))
        n = self._ingest(paths, self._next_start_date())
        self.log("%d video(s) dropped into the queue." % n)

    # ------------------------------------------------------------- agendamento
    def auto_schedule(self):
        targets = set(self._selected())
        pending = [r for r in self._sorted_rows() if r.get("status") != "posted"]
        chosen = [r for r in pending if r["job_id"] in targets] if targets else pending
        if not chosen:
            confirm.inform(self, "Auto-schedule", "No pending videos.")
            return
        dlg = AutoScheduleDialog(self.winfo_toplevel(),
                                 self._next_start_date().strftime("%Y-%m-%d"),
                                 self.cfg.get("default_time", "") or "12:00",
                                 int(self.cfg.get("default_interval_days", 1)))
        self.wait_window(dlg)
        if not dlg.result:
            return
        start, tm, interval = dlg.result
        manifest = core.load_manifest()
        by_id = {r["job_id"]: r for r in manifest}
        for i, r in enumerate(chosen):
            dstr = (start + timedelta(days=i * interval)).strftime("%Y-%m-%d")
            by_id[r["job_id"]]["scheduled_date"] = dstr
            by_id[r["job_id"]]["scheduled_time"] = \
                core.best_time_for_date(self.cfg, dstr) or tm
        core.save_manifest(manifest)
        self.log("Scheduled %d video(s) from %s." % (len(chosen),
                                                            start.strftime("%d/%m")))
        self.refresh()
        self._reschedule()

    def apply_best_times(self):
        if not self.cfg.get("best_time_enabled"):
            confirm.inform(self, "Best times",
                                "Turn on 'best time per weekday' in Settings first.")
            return
        manifest = core.load_manifest()
        changed = 0
        for r in manifest:
            if r.get("status") == "posted" or not r.get("scheduled_date"):
                continue
            new_t = core.best_time_for_date(self.cfg, r["scheduled_date"])
            if new_t and new_t != r.get("scheduled_time"):
                r["scheduled_time"] = new_t
                changed += 1
        if not changed:
            confirm.inform(self, "Best times",
                                "Every pending video is already at its best time.")
            return
        core.save_manifest(manifest)
        self.log("Applied best times to %d video(s)." % changed)
        self.refresh()
        self._reschedule()
        confirm.inform(self, "Best times",
                            "Moved %d video(s) to their weekday peak time." % changed)

    # ------------------------------------------------------- acoes em massa
    # Rodada 5. Valem para as linhas selecionadas que ainda estao "pending";
    # o que ja subiu ou esta subindo nunca e tocado.
    def _bulk_menu(self):
        b = self.bulk_btn
        self.bulk.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height())

    def _bulk_rows(self, title):
        sel = set(self._selected())
        if not sel:
            confirm.inform(self, title, "Select the rows first (Ctrl or Shift + click).")
            return []
        rows = [r for r in self._sorted_rows() if r["job_id"] in sel
                and (r.get("status") or "pending") == "pending"]
        if not rows:
            confirm.inform(self, title, "None of the selected rows is still waiting.")
        return rows

    def _reselect(self, ids):
        try:
            self.tree.selection_set([i for i in ids if self.tree.exists(i)])
        except Exception:
            pass

    def shift_days(self, days):
        """Empurra a data das linhas selecionadas (a hora fica)."""
        rows = [r for r in self._bulk_rows("Shift dates")
                if valid_date(r.get("scheduled_date", ""))]
        if not rows:
            return
        lead = int(self.cfg.get("lead_minutes", 15))
        limite = datetime.now() + timedelta(minutes=lead + 5)
        novo, cedo = {}, 0
        for r in rows:
            d = datetime.strptime(r["scheduled_date"], "%Y-%m-%d") + timedelta(days=days)
            t = r.get("scheduled_time") or self.cfg.get("default_time") or "12:00"
            try:
                quando = datetime.strptime("%s %s" % (d.strftime("%Y-%m-%d"), t),
                                           "%Y-%m-%d %H:%M")
            except ValueError:
                quando = d
            if quando < limite:
                cedo += 1
            novo[r["job_id"]] = d.strftime("%Y-%m-%d")
        if cedo:
            confirm.inform(self, "Shift dates",
                           "%d of the %d selected would land in the past or inside the "
                           "upload window.\n\nNothing was changed." % (cedo, len(rows)))
            return
        ocupados = {(r.get("scheduled_date", ""), r.get("scheduled_time", ""))
                    for r in core.load_manifest()
                    if r["job_id"] not in novo and r.get("status") != "posted"}
        choque = sum(1 for r in rows
                     if (novo[r["job_id"]], r.get("scheduled_time", "")) in ocupados)
        fmt = lambda s: datetime.strptime(s, "%Y-%m-%d").strftime("%d/%m")
        a, z = rows[0], rows[-1]
        msg = ("Move %d Short(s) %d day(s) %s?\n\nFirst: %s → %s\nLast: %s → %s\n\n"
               "The time of day stays. Each Reel follows its Short; TikTok rows are "
               "not changed." % (
                   len(rows), abs(days), "later" if days > 0 else "earlier",
                   fmt(a["scheduled_date"]), fmt(novo[a["job_id"]]),
                   fmt(z["scheduled_date"]), fmt(novo[z["job_id"]])))
        if choque:
            msg += ("\n\n%d of them would share a slot with a Short that is not "
                    "selected." % choque)
        if not confirm.ask(self, "Shift dates", msg, ok="Move", cancel="Cancel"):
            return
        n = 0
        with core.manifest_transaction() as manifest:
            for r in manifest:
                if r["job_id"] in novo and (r.get("status") or "pending") == "pending":
                    r["scheduled_date"] = novo[r["job_id"]]
                    n += 1
        self.log("Shifted %d Short(s) by %+d day(s)." % (n, days))
        self.shell.toast("Queue saved · %d Short(s) moved %+d day(s)" % (n, days))
        self.refresh()
        self._reselect(novo)
        self._reschedule()

    @staticmethod
    def _tags_len(tags):
        """Como o YouTube conta: virgulas entre as tags e aspas nas que tem espaco."""
        return sum(len(t) + (2 if " " in t else 0) for t in tags) + max(0, len(tags) - 1)

    def add_tag(self):
        """Acrescenta tag(s) as linhas selecionadas, sem repetir e sem passar
        do limite de 500 caracteres do YouTube."""
        rows = self._bulk_rows("Add tag")
        if not rows:
            return
        s = simpledialog.askstring(
            "Add tag", "Tag(s) to add to the %d selected Short(s).\n"
                       "Separate several with ;" % len(rows), parent=self)
        novas = [t.strip().lstrip("#").strip() for t in (s or "").replace(",", ";").split(";")]
        novas = [t for t in novas if t]
        if not novas:
            return
        ids = {r["job_id"] for r in rows}
        mudou, tinha, cheio = 0, 0, 0
        with core.manifest_transaction() as manifest:
            for r in manifest:
                if r["job_id"] not in ids or (r.get("status") or "pending") != "pending":
                    continue
                atuais = [t.strip() for t in (r.get("tags") or "").split(";") if t.strip()]
                if not atuais:
                    # Linha sem tags usa as padrao no envio; gravar so a nova
                    # faria as padrao sumirem.
                    atuais = list(self.cfg.get("default_tags", []))
                tem = {t.lower() for t in atuais}
                extra = [t for t in novas if t.lower() not in tem]
                if not extra:
                    tinha += 1
                elif self._tags_len(atuais + extra) > 500:
                    cheio += 1
                else:
                    r["tags"] = ";".join(atuais + extra)
                    mudou += 1
        partes = ["tag added to %d Short(s)" % mudou]
        if tinha:
            partes.append("%d already had it" % tinha)
        if cheio:
            partes.append("%d skipped (500-character limit)" % cheio)
        self.log("Add tag %r: %s." % (";".join(novas), ", ".join(partes)))
        self.shell.toast(("Queue saved · " if mudou else "") + " · ".join(partes),
                         "success" if mudou else "info")
        self.refresh()
        self._reselect(ids)

    # ------------------------------------------------------------ editar/remover
    def edit_selected(self):
        sel = self._selected()
        if not sel:
            confirm.inform(self, "Edit", "Select a row first.")
            return
        top = self.winfo_toplevel()
        if len(sel) > 1:
            dlg = BulkEditDialog(top, len(sel))
            self.wait_window(dlg)
            if dlg.result:
                self._apply_changes(sel, dlg.result)
                self.log("Applied %s to %d videos." % (list(dlg.result), len(sel)))
                self.refresh()
                self._reschedule()
            return
        row = self._find_row(sel[0])
        if not row or row.get("status") == "posted":
            confirm.inform(self, "Edit", "That video was already published.")
            return
        dlg = EditDialog(top, row, cfg=self.cfg)
        self.wait_window(dlg)
        if dlg.result:
            self._apply_changes([sel[0]], dlg.result)
            self.log("Updated: %r @ %s %s" % (dlg.result["title"],
                                                 dlg.result["scheduled_date"],
                                                 dlg.result["scheduled_time"]))
            self.refresh()
            self._reschedule()

    def remove_selected(self):
        sel = self._selected()
        if not sel:
            return
        if not messagebox.askyesno("Remove", "Remove %d row(s)?\n\n"
                                          "The files stay on disk." % len(sel)):
            return
        core.save_manifest([r for r in core.load_manifest()
                            if r["job_id"] not in set(sel)])
        self.log("Removed %d row(s)." % len(sel))
        self.refresh()
        self._reschedule()

    def play_selected(self):
        sel = self._selected()
        if len(sel) != 1:
            confirm.inform(self, "Preview", "Select one video.")
            return
        row = self._find_row(sel[0])
        if not row:
            return
        path = os.path.join(core.queue_dir(self.cfg), row["filename"])
        if not os.path.exists(path):
            confirm.warn(self, "Preview", "File not found in the queue folder.")
            return
        self.shell.preview(path, row.get("title") or row.get("display_name")
                           or row["filename"])

    def shortcut(self, name):
        """Espaco = pre-visualizar, Delete = remover (com a confirmacao de
        sempre). So com linha selecionada."""
        if not self._selected():
            if name == "space" and self.shell.preview_open():
                self.shell.close_preview()
                return True
            return False
        if name == "space":
            self.play_selected()
            return True
        if name == "delete":
            self.remove_selected()
            return True
        return False

    def _context_menu(self, event):
        rowid = self.tree.identify_row(event.y)
        if rowid:
            if rowid not in self.tree.selection():
                self.tree.selection_set(rowid)
            self.menu.tk_popup(event.x_root, event.y_root)

    # --------------------------------------------------------------- enviar ja
    def upload_selected(self):
        if self._busy:
            return
        sel = self._selected()
        if len(sel) != 1:
            confirm.inform(self, "Upload now", "Select exactly one row.")
            return
        row = self._find_row(sel[0])
        if not row or row.get("status") == "posted":
            confirm.inform(self, "Upload now", "That video was already published.")
            return
        if not messagebox.askyesno(
                "Upload now?",
                "Upload this video NOW?\n\nTitle: %s\nDate/time: %s %s\n"
                "Visibility: %s\n\n(A future time schedules it; a past or blank "
                "time publishes right away.)"
                % (row.get("title"), row.get("scheduled_date"),
                   row.get("scheduled_time"), row.get("privacy") or "public")):
            return
        self._busy = True
        self._uploading.add(row["job_id"])
        self.upload_btn.configure(state="disabled", text="Uploading...")
        self.refresh()
        self.log("Uploading %s..." % (row.get("display_name") or row["filename"]))
        threading.Thread(target=self._do_upload, args=(row,), daemon=True).start()

    def _do_upload(self, row):
        try:
            vid = core.upload_row(self.cfg, row, dry_run=False)
            post(self._upload_done, row["job_id"], True, vid, None)
        except Exception as e:
            post(self._upload_done, row["job_id"], False, None, str(e))

    def _upload_done(self, job_id, ok, vid, err):
        self._busy = False
        self._uploading.discard(job_id)
        self.upload_btn.configure(state="normal", text="Upload now")
        self.refresh()
        self._reschedule()
        if ok:
            url = "https://youtu.be/%s" % vid
            self.log("Published: %s" % url)
            self.shell.toast("Uploaded · %s" % url)
        else:
            self.log("FAILED: %s" % err)
            messagebox.showerror("Upload failed", err)
