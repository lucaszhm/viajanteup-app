# -*- coding: utf-8 -*-
"""Caixas de pergunta e aviso no tema do app.

O tkinter.messagebox chama a caixa NATIVA do Windows: fundo branco, fonte do
sistema, botoes do sistema. No meio de uma janela escura ela parece outro
programa - e e justamente no momento mais importante, o "confirma publicar?",
que o usuario para e desconfia.

Sao CTkToplevel modais, com Enter e Esc ligados. `ask()` devolve True/False,
`inform()` so avisa.
"""
import customtkinter as ctk

from . import theme as T


class _Dialog(ctk.CTkToplevel):
    def __init__(self, parent, title, message, ok="OK", cancel=None,
                 danger=False):
        super().__init__(parent)
        self.result = False
        self.title(title)
        self.configure(fg_color=T.BG_APP)
        self.resizable(False, False)
        self.grid_columnconfigure(0, weight=1)

        corpo = ctk.CTkFrame(self, fg_color=T.BG_CARD, corner_radius=T.RADIUS,
                             border_width=1, border_color=T.BORDER)
        corpo.grid(row=0, column=0, sticky="nsew", padx=T.PAD, pady=T.PAD)
        corpo.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(corpo, text=title, font=T.F_SECTION(), text_color=T.TEXT,
                     anchor="w", justify="left").grid(
            row=0, column=0, sticky="ew", padx=T.PAD, pady=(T.PAD, 4))
        ctk.CTkLabel(corpo, text=message, font=T.F_BODY(),
                     text_color=T.TEXT_MUTED, anchor="w", justify="left",
                     wraplength=440).grid(
            row=1, column=0, sticky="ew", padx=T.PAD, pady=(0, T.PAD))

        botoes = ctk.CTkFrame(self, fg_color="transparent")
        botoes.grid(row=1, column=0, sticky="e", padx=T.PAD, pady=(0, T.PAD))
        if cancel:
            ctk.CTkButton(botoes, text=cancel, command=self._nao, width=96,
                          height=34, corner_radius=T.RADIUS, font=T.F_BODY(),
                          fg_color="transparent", border_width=1,
                          border_color=T.BORDER, text_color=T.TEXT,
                          hover_color=T.BG_HOVER).pack(side="left", padx=(0, 8))
        ctk.CTkButton(botoes, text=ok, command=self._sim, width=110, height=34,
                      corner_radius=T.RADIUS, font=T.font(13, "bold"),
                      fg_color=T.ERROR if danger else T.ACCENT,
                      hover_color=T.ERROR if danger else T.ACCENT_HOV).pack(
            side="left")

        self.bind("<Return>", lambda _e: self._sim())
        self.bind("<Escape>", lambda _e: self._nao())
        self.protocol("WM_DELETE_WINDOW", self._nao)

        self.update_idletasks()
        self._centraliza(parent)
        # transient + grab_set torna modal. O lift/focus vem depois do
        # deiconify, senao o CustomTkinter devolve o foco para a janela de
        # tras e a caixa nasce escondida.
        self.transient(parent.winfo_toplevel())
        self.deiconify()
        self.lift()
        self.grab_set()
        self.focus_force()

    def _centraliza(self, parent):
        try:
            top = parent.winfo_toplevel()
            x = top.winfo_rootx() + (top.winfo_width() - self.winfo_width()) // 2
            y = top.winfo_rooty() + (top.winfo_height() - self.winfo_height()) // 3
            self.geometry("+%d+%d" % (max(x, 0), max(y, 0)))
        except Exception:
            pass

    def _sim(self):
        self.result = True
        self.grab_release()
        self.destroy()

    def _nao(self):
        self.result = False
        self.grab_release()
        self.destroy()


def ask(parent, title, message, ok="Yes", cancel="No", danger=False):
    """Pergunta sim/nao. Bloqueia ate a resposta."""
    dlg = _Dialog(parent, title, message, ok=ok, cancel=cancel, danger=danger)
    parent.wait_window(dlg)
    return bool(dlg.result)


TOAST_MAX = 110          # mais longo que isso nao da para ler em 4 segundos


def inform(parent, title, message, kind="info"):
    """So avisa. Aviso curto na janela principal vira toast (nao trava a
    tela nem pede clique); texto longo, com varias linhas ou dentro de um
    dialogo continua sendo caixa com OK."""
    from . import toast
    msg = str(message)
    if len(msg) <= TOAST_MAX and "\n" not in msg and toast.is_main_window(parent):
        if toast.show(parent, msg, kind) is not None:
            return
    dlg = _Dialog(parent, title, message, ok="OK", cancel=None)
    parent.wait_window(dlg)


def warn(parent, title, message):
    inform(parent, title, message, kind="warning")
