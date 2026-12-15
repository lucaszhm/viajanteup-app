# -*- coding: utf-8 -*-
"""Janelas de edicao da aba Fila, no visual novo.

Portadas de gui.py preservando exatamente a mesma validacao e o mesmo formato
de `result` - quem chama nao muda. O que mudou foi so a aparencia.
"""
from datetime import datetime
from tkinter import messagebox

import threading

import customtkinter as ctk

import ai

from . import theme as T
from .uithread import post
from .common import (PRIVACY_LABELS, clean_tags,
                     strip_trailing_hashtags, valid_date, valid_time)


class _Dialog(ctk.CTkToplevel):
    """Base: modal, centralizada no pai, com Esc para fechar."""

    def __init__(self, parent, title, width=560, height=None):
        super().__init__(parent)
        self.title(title)
        self.configure(fg_color=T.BG_APP)
        self.result = None
        self.transient(parent)
        self.resizable(False, False)
        self.bind("<Escape>", lambda _e: self.destroy())
        self._parent = parent
        # NAO usar self._w / self._h: '_w' e o caminho Tcl do widget no
        # Tkinter. Sobrescrever quebra toda chamada seguinte com
        # "bad window path name".
        self._win_w = width
        self._win_h = height
        # grab_set tem que vir depois da janela existir de fato, senao o
        # CustomTkinter ainda nao desenhou e o modal nao pega.
        self.after(120, self._make_modal)

    def _make_modal(self):
        try:
            self.grab_set()
        except Exception:
            pass

    def center(self):
        self.update_idletasks()
        w = self._win_w or self.winfo_width()
        h = self._win_h or self.winfo_height()
        px, py = self._parent.winfo_rootx(), self._parent.winfo_rooty()
        pw, ph = self._parent.winfo_width(), self._parent.winfo_height()
        self.geometry("%dx%d+%d+%d" % (w, h, px + (pw - w) // 2, py + (ph - h) // 3))

    def _label(self, master, text, muted=False, **grid):
        lb = ctk.CTkLabel(master, text=text, anchor="w", justify="left",
                          font=T.F_SMALL() if muted else T.F_BODY(),
                          text_color=T.TEXT_MUTED if muted else T.TEXT)
        lb.grid(**grid)
        return lb

    def _buttons(self, master, ok_text, ok_cmd, row):
        bar = ctk.CTkFrame(master, fg_color="transparent")
        bar.grid(row=row, column=0, columnspan=2, sticky="e", pady=(16, 4))
        ctk.CTkButton(bar, text="Cancel", command=self.destroy, width=110,
                      corner_radius=T.RADIUS, font=T.F_BODY(),
                      fg_color="transparent", border_width=1,
                      border_color=T.BORDER, text_color=T.TEXT,
                      hover_color=T.BG_HOVER).pack(side="left", padx=(0, 8))
        btn = ctk.CTkButton(bar, text=ok_text, command=ok_cmd, width=130,
                            corner_radius=T.RADIUS, font=T.font(13, "bold"),
                            fg_color=T.ACCENT, hover_color=T.ACCENT_HOV)
        btn.pack(side="left")
        return btn


class EditDialog(_Dialog):
    """Editor completo de uma linha."""

    def __init__(self, parent, row, cfg=None):
        super().__init__(parent, "Edit video", width=620, height=720)
        self.cfg = cfg if cfg is not None else getattr(parent, "cfg", {})

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=T.PAD + 4, pady=T.PAD)
        body.grid_columnconfigure(1, weight=1)

        head = ctk.CTkFrame(body, fg_color="transparent")
        head.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 14))
        ctk.CTkLabel(head, text=row.get("display_name") or row["filename"],
                     font=T.F_SECTION(), text_color=T.TEXT,
                     anchor="w").pack(side="left")
        ctk.CTkButton(head, text="✨  Optimize with AI", command=self._optimize,
                      width=160, height=32, corner_radius=T.RADIUS,
                      font=T.F_SMALL(), fg_color="transparent",
                      border_width=1, border_color=T.ACCENT,
                      text_color=T.ACCENT, hover_color=T.BG_HOVER).pack(side="right")

        r = 1
        self._label(body, "Title", row=r, column=0, sticky="w", pady=(0, 4))
        self.counter = ctk.CTkLabel(body, text="", font=T.F_SMALL(),
                                    text_color=T.TEXT_MUTED, anchor="e")
        self.counter.grid(row=r, column=1, sticky="e", pady=(0, 4))
        r += 1
        self.title_var = ctk.StringVar(value=row.get("title", ""))
        self.title_entry = ctk.CTkEntry(body, textvariable=self.title_var,
                                        height=36, corner_radius=T.RADIUS,
                                        font=T.F_BODY(), border_color=T.BORDER)
        self.title_entry.grid(row=r, column=0, columnspan=2, sticky="ew")
        self.title_var.trace_add("write", lambda *a: self._count())
        r += 1

        grid2 = ctk.CTkFrame(body, fg_color="transparent")
        grid2.grid(row=r, column=0, columnspan=2, sticky="ew", pady=(14, 0))
        grid2.grid_columnconfigure((0, 1, 2), weight=1)
        r += 1

        self._label(grid2, "Date (YYYY-MM-DD)", row=0, column=0, sticky="w", pady=(0, 4))
        self.date_var = ctk.StringVar(value=row.get("scheduled_date", ""))
        ctk.CTkEntry(grid2, textvariable=self.date_var, height=34,
                     corner_radius=T.RADIUS, font=T.F_BODY(),
                     border_color=T.BORDER).grid(row=1, column=0, sticky="ew", padx=(0, 8))

        self._label(grid2, "Time (HH:MM)", row=0, column=1, sticky="w", pady=(0, 4))
        self.time_var = ctk.StringVar(value=row.get("scheduled_time", ""))
        ctk.CTkEntry(grid2, textvariable=self.time_var, height=34,
                     corner_radius=T.RADIUS, font=T.F_BODY(),
                     border_color=T.BORDER).grid(row=1, column=1, sticky="ew", padx=8)

        self._label(grid2, "Visibility", row=0, column=2, sticky="w", pady=(0, 4))
        self.priv_var = ctk.StringVar(value=row.get("privacy") or "public")
        ctk.CTkOptionMenu(grid2, variable=self.priv_var, values=PRIVACY_LABELS,
                          height=34, corner_radius=T.RADIUS, font=T.F_BODY(),
                          fg_color=T.BG_CARD, button_color=T.ACCENT,
                          button_hover_color=T.ACCENT_HOV,
                          text_color=T.TEXT).grid(row=1, column=2, sticky="ew", padx=(8, 0))

        self._label(body, "A future time schedules it; blank or in the past publishes "
                          "right away.", muted=True,
                    row=r, column=0, columnspan=2, sticky="w", pady=(6, 0))
        r += 1

        self._label(body, "Description", row=r, column=0, columnspan=2,
                    sticky="w", pady=(16, 4))
        r += 1
        self.desc = ctk.CTkTextbox(body, height=120, corner_radius=T.RADIUS,
                                   font=T.F_BODY(), border_width=1,
                                   border_color=T.BORDER, fg_color=T.BG_CARD)
        self.desc.grid(row=r, column=0, columnspan=2, sticky="ew")
        self.desc.insert("1.0", row.get("description", ""))
        r += 1

        self._label(body, "Tags  (separated by ;)", row=r, column=0,
                    columnspan=2, sticky="w", pady=(16, 4))
        r += 1
        self.tags_var = ctk.StringVar(value=row.get("tags", ""))
        ctk.CTkEntry(body, textvariable=self.tags_var, height=34,
                     corner_radius=T.RADIUS, font=T.F_BODY(),
                     border_color=T.BORDER).grid(row=r, column=0, columnspan=2,
                                                 sticky="ew")
        r += 1

        self._label(body, "Pinned comment", row=r, column=0, columnspan=2,
                    sticky="w", pady=(16, 4))
        r += 1
        self.comment = ctk.CTkTextbox(body, height=80, corner_radius=T.RADIUS,
                                      font=T.F_BODY(), border_width=1,
                                      border_color=T.BORDER, fg_color=T.BG_CARD)
        self.comment.grid(row=r, column=0, columnspan=2, sticky="ew")
        self.comment.insert("1.0", row.get("pinned_comment", ""))
        r += 1
        self._label(body, "Posted automatically after publishing. Pinning stays manual "
                          "in Studio — the YouTube API cannot pin a comment.",
                    muted=True, row=r, column=0, columnspan=2, sticky="w", pady=(6, 0))
        r += 1

        self.save_btn = self._buttons(body, "Save", self.on_save, r)
        self._count()
        self.center()

    def _optimize(self):
        dlg = OptimizeDialog(self, self.cfg, seed=self.title_var.get().strip())
        self.wait_window(dlg)
        if not dlg.result:
            return
        self.title_var.set(dlg.result["title"])
        if dlg.result.get("description"):
            self.desc.delete("1.0", "end")
            self.desc.insert("1.0", dlg.result["description"])
        if dlg.result.get("tags"):
            self.tags_var.set(dlg.result["tags"])

    def _count(self):
        n = len(self.title_var.get())
        over = n > 100
        self.counter.configure(text="%d/100" % n,
                               text_color=T.ERROR if over else T.TEXT_MUTED)
        self.title_entry.configure(border_color=T.ERROR if over else T.BORDER)
        self.save_btn.configure(state="disabled" if over else "normal")

    def on_save(self):
        if not self.title_var.get().strip() or len(self.title_var.get()) > 100:
            messagebox.showwarning("Title", "The title must be 1-100 characters.",
                                   parent=self)
            return
        if not valid_date(self.date_var.get().strip()):
            messagebox.showwarning("Date", "Use the format YYYY-MM-DD.", parent=self)
            return
        if not valid_time(self.time_var.get().strip()):
            messagebox.showwarning("Time", "Use HH:MM (24h) or leave it blank.",
                                   parent=self)
            return
        self.result = {
            "title": self.title_var.get().strip(),
            "scheduled_date": self.date_var.get().strip(),
            "scheduled_time": self.time_var.get().strip(),
            "privacy": self.priv_var.get(),
            "description": self.desc.get("1.0", "end").strip(),
            "tags": self.tags_var.get().strip(),
            "pinned_comment": self.comment.get("1.0", "end").strip(),
        }
        self.destroy()


class BulkEditDialog(_Dialog):
    """Aplica descricao / tags / visibilidade a varias linhas de uma vez."""

    def __init__(self, parent, count):
        super().__init__(parent, "Edit %d videos" % count, width=560, height=470)
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=T.PAD + 4, pady=T.PAD)
        body.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(body, text="Apply to all %d selected videos" % count,
                     font=T.F_SECTION(), text_color=T.TEXT, anchor="w").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 14))

        self.do_desc = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(body, text="Set description", variable=self.do_desc,
                        font=T.F_BODY(), text_color=T.TEXT,
                        fg_color=T.ACCENT, hover_color=T.ACCENT_HOV,
                        corner_radius=4).grid(row=1, column=0, columnspan=2,
                                              sticky="w", pady=(0, 6))
        self.desc = ctk.CTkTextbox(body, height=130, corner_radius=T.RADIUS,
                                   font=T.F_BODY(), border_width=1,
                                   border_color=T.BORDER, fg_color=T.BG_CARD)
        self.desc.grid(row=2, column=0, columnspan=2, sticky="ew")

        self.do_tags = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(body, text="Set tags", variable=self.do_tags,
                        font=T.F_BODY(), text_color=T.TEXT,
                        fg_color=T.ACCENT, hover_color=T.ACCENT_HOV,
                        corner_radius=4).grid(row=3, column=0, sticky="w",
                                              pady=(16, 6))
        self.tags_var = ctk.StringVar()
        ctk.CTkEntry(body, textvariable=self.tags_var, height=34,
                     corner_radius=T.RADIUS, font=T.F_BODY(),
                     border_color=T.BORDER).grid(row=4, column=0, columnspan=2,
                                                 sticky="ew")

        self.do_priv = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(body, text="Set visibility", variable=self.do_priv,
                        font=T.F_BODY(), text_color=T.TEXT,
                        fg_color=T.ACCENT, hover_color=T.ACCENT_HOV,
                        corner_radius=4).grid(row=5, column=0, sticky="w",
                                              pady=(16, 6))
        self.priv_var = ctk.StringVar(value="public")
        ctk.CTkOptionMenu(body, variable=self.priv_var, values=PRIVACY_LABELS,
                          height=34, width=160, corner_radius=T.RADIUS,
                          font=T.F_BODY(), fg_color=T.BG_CARD,
                          button_color=T.ACCENT, button_hover_color=T.ACCENT_HOV,
                          text_color=T.TEXT).grid(row=5, column=1, sticky="e",
                                                  pady=(16, 6))

        self._buttons(body, "Apply", self.on_apply, 6)
        self.center()

    def on_apply(self):
        changes = {}
        if self.do_desc.get():
            changes["description"] = self.desc.get("1.0", "end").strip()
        if self.do_tags.get():
            changes["tags"] = self.tags_var.get().strip()
        if self.do_priv.get():
            changes["privacy"] = self.priv_var.get()
        if not changes:
            messagebox.showinfo("Nothing ticked", "Tick at least one field.",
                                parent=self)
            return
        self.result = changes
        self.destroy()


class AutoScheduleDialog(_Dialog):
    """Distribui datas e horas em sequencia."""

    def __init__(self, parent, default_date, default_time, default_interval):
        super().__init__(parent, "Auto-schedule", width=520, height=330)
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=T.PAD + 4, pady=T.PAD)
        body.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(body, text="Spreads dates and times across the selected videos\n"
                                "(or every pending one, if nothing is selected).",
                     font=T.F_BODY(), text_color=T.TEXT_MUTED, anchor="w",
                     justify="left").grid(row=0, column=0, columnspan=2,
                                          sticky="w", pady=(0, 16))

        self._label(body, "Start date", row=1, column=0, sticky="w", pady=6)
        self.date_var = ctk.StringVar(value=default_date)
        ctk.CTkEntry(body, textvariable=self.date_var, height=34, width=180,
                     corner_radius=T.RADIUS, font=T.F_BODY(),
                     border_color=T.BORDER).grid(row=1, column=1, sticky="e", pady=6)

        self._label(body, "Start time (HH:MM)", row=2, column=0, sticky="w", pady=6)
        self.time_var = ctk.StringVar(value=default_time or "12:00")
        ctk.CTkEntry(body, textvariable=self.time_var, height=34, width=180,
                     corner_radius=T.RADIUS, font=T.F_BODY(),
                     border_color=T.BORDER).grid(row=2, column=1, sticky="e", pady=6)

        self._label(body, "Interval (days)", row=3, column=0, sticky="w", pady=6)
        self.interval_var = ctk.StringVar(value=str(default_interval))
        ctk.CTkEntry(body, textvariable=self.interval_var, height=34, width=180,
                     corner_radius=T.RADIUS, font=T.F_BODY(),
                     border_color=T.BORDER).grid(row=3, column=1, sticky="e", pady=6)

        self._buttons(body, "Apply", self.on_apply, 4)
        self.center()

    def on_apply(self):
        if not valid_date(self.date_var.get().strip()):
            messagebox.showwarning("Start date", "Use the format YYYY-MM-DD.",
                                   parent=self)
            return
        t = self.time_var.get().strip()
        if not t or not valid_time(t):
            messagebox.showwarning("Start time", "Use HH:MM (24h).", parent=self)
            return
        try:
            interval = int(self.interval_var.get().strip())
            if interval < 1:
                raise ValueError
        except ValueError:
            messagebox.showwarning("Interval", "Whole number greater than zero.",
                                   parent=self)
            return
        self.result = (datetime.strptime(self.date_var.get().strip(), "%Y-%m-%d"),
                       t, interval)
        self.destroy()


class OptimizeDialog(_Dialog):
    """Resumo curto -> a IA devolve 3 titulos, descricao e hashtags.

    'Usar estes' entrega {title, description, tags} para quem chamou.
    A descricao vem limpa: o modelo cola as hashtags no fim do paragrafo e elas
    pertencem a coluna `tags`, nao ao texto publicado.
    """

    def __init__(self, parent, cfg, seed=""):
        super().__init__(parent, "Optimize with AI", width=640, height=660)
        self.cfg = cfg
        self._busy = False
        self._tags = ""

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=T.PAD + 4, pady=T.PAD)
        body.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(body, text="✨  Describe the video in a few words",
                     font=T.F_SECTION(), text_color=T.TEXT,
                     anchor="w").grid(row=0, column=0, columnspan=2,
                                      sticky="w", pady=(0, 8))

        self.summary_var = ctk.StringVar(value=seed)
        entry = ctk.CTkEntry(body, textvariable=self.summary_var, height=38,
                             corner_radius=T.RADIUS, font=T.F_BODY(),
                             border_color=T.BORDER,
                             placeholder_text="e.g. how much a public bike costs in Montreal")
        entry.grid(row=1, column=0, sticky="ew")
        entry.bind("<Return>", lambda *_a: self._generate())
        self.gen_btn = ctk.CTkButton(body, text="Generate", command=self._generate,
                                     width=120, height=38, corner_radius=T.RADIUS,
                                     font=T.font(13, "bold"), fg_color=T.ACCENT,
                                     hover_color=T.ACCENT_HOV)
        self.gen_btn.grid(row=1, column=1, padx=(8, 0))

        self.status = ctk.CTkLabel(
            body, text="Using %s. Type a summary and click Generate."
                       % (cfg.get("ai_provider") or "gemini"),
            font=T.F_SMALL(), text_color=T.TEXT_MUTED, anchor="w")
        self.status.grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))

        ctk.CTkLabel(body, text="Pick a title", font=T.F_BODY(),
                     text_color=T.TEXT, anchor="w").grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(16, 6))
        self.title_choice = ctk.StringVar()
        self.titles_frame = ctk.CTkFrame(body, fg_color=T.BG_CARD,
                                         corner_radius=T.RADIUS,
                                         border_width=1, border_color=T.BORDER)
        self.titles_frame.grid(row=4, column=0, columnspan=2, sticky="ew")
        self._placeholder()

        ctk.CTkLabel(body, text="Description", font=T.F_BODY(), text_color=T.TEXT,
                     anchor="w").grid(row=5, column=0, columnspan=2,
                                      sticky="w", pady=(16, 6))
        self.desc = ctk.CTkTextbox(body, height=130, corner_radius=T.RADIUS,
                                   font=T.F_BODY(), border_width=1,
                                   border_color=T.BORDER, fg_color=T.BG_CARD)
        self.desc.grid(row=6, column=0, columnspan=2, sticky="ew")

        ctk.CTkLabel(body, text="Tags  (separated by ;)", font=T.F_BODY(),
                     text_color=T.TEXT, anchor="w").grid(
            row=7, column=0, columnspan=2, sticky="w", pady=(16, 6))
        self.tags_var = ctk.StringVar()
        ctk.CTkEntry(body, textvariable=self.tags_var, height=34,
                     corner_radius=T.RADIUS, font=T.F_BODY(),
                     border_color=T.BORDER).grid(row=8, column=0, columnspan=2,
                                                 sticky="ew")

        self.use_btn = self._buttons(body, "Use these", self._use, 9)
        self.use_btn.configure(state="disabled")
        entry.focus_set()
        self.center()

    def _placeholder(self):
        for w in self.titles_frame.winfo_children():
            w.destroy()
        ctk.CTkLabel(self.titles_frame,
                     text="Options show up here after you generate.",
                     font=T.F_SMALL(), text_color=T.TEXT_MUTED).pack(pady=18)

    def _generate(self):
        if self._busy:
            return
        summary = self.summary_var.get().strip()
        if not summary:
            self.status.configure(text="Type a summary first.",
                                  text_color=T.ERROR)
            return
        self._busy = True
        self.gen_btn.configure(state="disabled", text="Generating...")
        self.status.configure(text="Asking the AI...", text_color=T.ACCENT)
        threading.Thread(target=self._worker, args=(summary,), daemon=True).start()

    def _worker(self, summary):
        try:
            data = ai.optimize(summary, self.cfg)
            post(self._show_result, data, None)
        except Exception as e:
            post(self._show_result, None, str(e))

    def _show_result(self, data, err):
        self._busy = False
        self.gen_btn.configure(state="normal", text="Generate")
        if err:
            self.status.configure(text=str(err)[:160], text_color=T.ERROR)
            return
        for w in self.titles_frame.winfo_children():
            w.destroy()
        titles = data.get("titles", [])
        self.title_choice.set(titles[0] if titles else "")
        for t in titles:
            ctk.CTkRadioButton(self.titles_frame, text=t, value=t,
                               variable=self.title_choice, font=T.F_BODY(),
                               text_color=T.TEXT, fg_color=T.ACCENT,
                               hover_color=T.ACCENT_HOV,
                               radiobutton_width=18, radiobutton_height=18
                               ).pack(fill="x", anchor="w", padx=14, pady=7)

        self.desc.delete("1.0", "end")
        self.desc.insert("1.0", strip_trailing_hashtags(data.get("description", "")))
        self._tags = clean_tags(data.get("hashtags", []))
        self.tags_var.set(self._tags)
        self.status.configure(
            text="Pick a title, tweak the description, then Use these.",
            text_color=T.OK)
        self.use_btn.configure(state="normal")

    def _use(self):
        title = self.title_choice.get().strip()
        if not title:
            self.status.configure(text="Generate the options first.",
                                  text_color=T.ERROR)
            return
        self.result = {
            "title": title[:100],
            "description": strip_trailing_hashtags(self.desc.get("1.0", "end")),
            "tags": self.tags_var.get().strip() or self._tags,
        }
        self.destroy()
