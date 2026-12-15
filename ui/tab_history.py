# -*- coding: utf-8 -*-
"""History tab: everything that has already been published.

Read-only on purpose. Double-clicking a row opens the video on YouTube; the
Library tab is where a published video can actually be acted on.
"""
import os
import webbrowser
from tkinter import ttk

import customtkinter as ctk

import upload_short as core
from . import theme as T

COLS = ("posted", "title", "file", "link")
HEADERS = {"posted": "Published", "title": "YouTube title",
           "file": "Original file", "link": "Link (double-click)"}
WIDTHS = {"posted": 150, "title": 340, "file": 190, "link": 250}


class HistoryTab(ctk.CTkFrame):
    def __init__(self, parent, shell):
        super().__init__(parent, fg_color="transparent")
        self.shell = shell
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=T.PAD, pady=(T.PAD, T.GAP))
        ctk.CTkButton(bar, text="Open on YouTube", command=self.open_link,
                      height=34, width=140, corner_radius=T.RADIUS,
                      font=T.F_BODY(), fg_color="transparent", border_width=1,
                      border_color=T.BORDER, text_color=T.TEXT,
                      hover_color=T.BG_HOVER).pack(side="left")
        ctk.CTkButton(bar, text="Refresh", command=self.refresh, height=34,
                      width=96, corner_radius=T.RADIUS, font=T.F_BODY(),
                      fg_color="transparent", border_width=1,
                      border_color=T.BORDER, text_color=T.TEXT,
                      hover_color=T.BG_HOVER).pack(side="left", padx=(6, 0))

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
        self.tree.bind("<Double-1>", lambda _e: self.open_link())

        self.summary = ctk.CTkLabel(self, text="", font=T.F_SMALL(),
                                    text_color=T.TEXT_MUTED, anchor="w")
        self.summary.grid(row=2, column=0, sticky="ew", padx=T.PAD,
                          pady=(T.GAP, T.PAD))

        self._sort_col, self._sort_rev = None, False
        self.refresh()

    def refresh(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        posted = [r for r in core.load_manifest() if r.get("status") == "posted"]
        posted.sort(key=lambda r: r.get("posted_at", ""), reverse=True)
        for r in posted:
            vid = r.get("video_id", "")
            self.tree.insert("", "end", iid=r["job_id"],
                             values=(r.get("posted_at", ""), r.get("title", ""),
                                     r.get("display_name") or r.get("filename", ""),
                                     "https://youtu.be/%s" % vid if vid else ""))
        self.summary.configure(text="%d published" % len(posted))

    def _sort_by(self, col):
        self._sort_rev = not self._sort_rev if self._sort_col == col else False
        self._sort_col = col
        items = [(self.tree.set(i, col), i) for i in self.tree.get_children("")]
        items.sort(key=lambda t: core.natural_key(t[0]), reverse=self._sort_rev)
        for pos, (_v, iid) in enumerate(items):
            self.tree.move(iid, "", pos)

    def shortcut(self, name):
        """Espaco = pre-visualizar o arquivo publicado (pasta posted)."""
        if name != "space":
            return False
        sel = self.tree.selection()
        if not sel:
            if self.shell.preview_open():
                self.shell.close_preview()
                return True
            return False
        row = next((r for r in core.load_manifest() if r["job_id"] == sel[0]), None)
        if row is None:
            return True
        nome = row.get("posted_file") or row.get("filename", "")
        self.shell.preview(os.path.join(core.posted_dir(self.shell.cfg), nome),
                           row.get("title", ""))
        return True

    def open_link(self):
        sel = self.tree.selection()
        if not sel:
            return
        url = self.tree.set(sel[0], "link")
        if url:
            webbrowser.open(url)
            self.shell.log("Opened %s" % url)
