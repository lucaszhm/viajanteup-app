# -*- coding: utf-8 -*-
"""Painel de erros: o outro lado do errorlog.record().

O modulo errorlog existe para que uma falha num video nao pare a fila dos
outros. O preco disso e a falha ficar silenciosa - alguem tem que ir olhar.
Esta tela e esse lugar, e o contador no rodape da janela e o aviso.
"""
import os
import subprocess

import customtkinter as ctk

import errorlog
from . import theme as T


class ErrorsPane(ctk.CTkFrame):
    def __init__(self, parent, shell):
        super().__init__(parent, fg_color="transparent")
        self.shell = shell
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=T.PAD, pady=(T.PAD, T.GAP))
        for text, cmd, w in (("Refresh", self.refresh, 86),
                             ("Open log file", self.open_file, 118),
                             ("Clear", self.clear, 72)):
            ctk.CTkButton(bar, text=text, command=cmd, height=34, width=w,
                          corner_radius=T.RADIUS, font=T.F_BODY(),
                          fg_color="transparent", border_width=1,
                          border_color=T.BORDER, text_color=T.TEXT,
                          hover_color=T.BG_HOVER).pack(side="left", padx=(0, 6))
        self.count = ctk.CTkLabel(bar, text="", font=T.F_SMALL(),
                                  text_color=T.TEXT_MUTED)
        self.count.pack(side="right")

        self.box = ctk.CTkTextbox(self, font=T.F_MONO(), wrap="none",
                                  fg_color=T.BG_APP, text_color=T.TEXT,
                                  border_width=0, corner_radius=T.RADIUS)
        self.box.grid(row=1, column=0, sticky="nsew", padx=T.PAD,
                      pady=(0, T.PAD))
        self.refresh()

    def refresh(self):
        linhas = errorlog.recent(400)
        self.box.configure(state="normal")
        self.box.delete("1.0", "end")
        if linhas:
            self.box.insert("1.0", "\n".join(linhas))
            self.box.see("end")
        else:
            self.box.insert("1.0", "Nothing logged. Nothing has failed "
                                   "quietly in the background.")
        self.box.configure(state="disabled")
        hoje = errorlog.count_today()
        self.count.configure(
            text="%d today   •   %s" % (hoje, errorlog.PATH))

    def open_file(self):
        if not os.path.exists(errorlog.PATH):
            self.shell.log("No error log yet.")
            return
        try:
            if os.name == "nt":
                os.startfile(errorlog.PATH)
            else:
                subprocess.Popen(["xdg-open", errorlog.PATH])
        except Exception as e:
            self.shell.log("Could not open the log: %s" % e)

    def clear(self):
        from tkinter import messagebox
        if not messagebox.askyesno("Clear errors",
                                   "Delete the error log?\n\nUpload history and "
                                   "the queue are not affected."):
            return
        try:
            if os.path.exists(errorlog.PATH):
                os.remove(errorlog.PATH)
        except OSError as e:
            self.shell.log("Could not clear the log: %s" % e)
            return
        self.refresh()
        self.shell.refresh_errors()
