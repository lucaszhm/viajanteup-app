# -*- coding: utf-8 -*-
"""Toasts: avisos curtos no canto inferior direito, que somem sozinhos.

Para o que nao pede decisao ("Queue saved", "Select a row first"). O que
precisa de resposta ou tem texto longo continua em ui/confirm.py.

    from . import toast
    toast.show(self, "Queue saved")                       # verde, 3,5 s
    toast.show(self, "2 warnings in the texts", "warning")
    toast.show(self, "Token expires in 9 days", "warning",
               action=("Renew", fn))

Sempre na thread da interface (de outra thread: uithread.post(toast.show, ...)).
Ficam empilhados, o mais novo embaixo; clicar fecha. O Tk nao tem sombra nem
transparencia, entao o cartao e branco com borda fina, como os da fila.
"""
import tkinter

import customtkinter as ctk

from . import tokens as K

KINDS = {
    #          icone  cor do icone       fundo do icone        tempo (ms)
    "success": ("✓", K.STATUS_SUCCESS, K.STATUS_SUCCESS_BG, 3500),
    "info":    ("i", K.STATUS_INFO, K.STATUS_INFO_BG, 3500),
    "warning": ("!", K.STATUS_WARNING, K.STATUS_WARNING_BG, 5000),
    "error":   ("✕", K.STATUS_DANGER, K.STATUS_DANGER_BG, 7000),
}
MARGIN = K.SPACE_LG          # distancia das bordas da janela
GAP = K.SPACE_SM             # entre um toast e outro
BOTTOM = 44                  # sobe acima da barra de status do rodape
MAX = 4                      # mais que isso, o mais antigo sai
WIDTH = 360

_live = {}                   # id(root) -> [Toast, ...] de baixo para cima


class Toast(ctk.CTkFrame):
    def __init__(self, root, text, kind="success", action=None, ms=None):
        icon, fg, bg, default_ms = KINDS.get(kind, KINDS["info"])
        super().__init__(root, fg_color=K.SURFACE_PRIMARY, corner_radius=K.RADIUS_MD,
                         border_width=1, border_color=K.BORDER_STRONG,
                         bg_color=K.SURFACE_APP)
        self.root, self.kind, self.text = root, kind, text
        self._after = None
        wrap = WIDTH - 24 - 3 * K.SPACE_MD - (56 if action else 0)
        # Largura igual para todos: a pilha fica alinhada dos dois lados.
        self.grid_columnconfigure(1, weight=1, minsize=wrap + K.SPACE_MD)
        # O CTkLabel com corner_radius ganha folga lateral e vira pilula; um
        # quadro de tamanho fixo com o simbolo dentro da o circulo certo.
        dot = ctk.CTkFrame(self, width=24, height=24, corner_radius=12, fg_color=bg)
        dot.grid(row=0, column=0, padx=(K.SPACE_SM + K.SPACE_XS, K.SPACE_SM),
                 pady=K.SPACE_SM + K.SPACE_XS)
        dot.grid_propagate(False)
        dot.grid_columnconfigure(0, weight=1)
        dot.grid_rowconfigure(0, weight=1)
        sym = ctk.CTkLabel(dot, text=icon, width=14, height=14, fg_color="transparent",
                           text_color=fg, font=K.font("badge"))
        sym.grid(row=0, column=0)
        for w in (dot, sym):
            w.bind("<Button-1>", lambda _e: self.close())
        self.label = ctk.CTkLabel(self, text=text, font=K.font("body"), anchor="w",
                                  justify="left", wraplength=wrap,
                                  text_color=K.TEXT_PRIMARY)
        self.label.grid(row=0, column=1, sticky="ew", padx=(0, K.SPACE_MD),
                        pady=K.SPACE_SM + K.SPACE_XS)
        if action:
            label, fn = action
            ctk.CTkButton(self, text=label, height=26, width=0, corner_radius=K.RADIUS_SM,
                          font=K.font("badge"), fg_color="transparent", border_width=1,
                          border_color=K.BORDER_DEFAULT, text_color=K.BRAND_ACCENT,
                          hover_color=K.BRAND_ACCENT_SOFT,
                          command=lambda: (self.close(), fn())
                          ).grid(row=0, column=2, padx=(0, K.SPACE_SM + K.SPACE_XS))
        for w in (self, self.label):
            w.bind("<Button-1>", lambda _e: self.close())
        # O mouse em cima segura o toast: da tempo de ler ou de clicar.
        self.bind("<Enter>", lambda _e: self._hold())
        self.bind("<Leave>", lambda _e: self._arm(1500))
        self._ms = ms or default_ms
        self._arm(self._ms)

    def _arm(self, ms):
        self._hold()
        try:
            self._after = self.after(ms, self.close)
        except tkinter.TclError:
            pass

    def _hold(self):
        if self._after is not None:
            try:
                self.after_cancel(self._after)
            except tkinter.TclError:
                pass
            self._after = None

    def close(self):
        self._hold()
        pilha = _live.get(id(self.root), [])
        if self in pilha:
            pilha.remove(self)
        try:
            self.destroy()
        except tkinter.TclError:
            pass
        _layout(self.root)


def _layout(root):
    """Reposiciona a pilha: o primeiro da lista fica embaixo."""
    y = BOTTOM
    for t in list(_live.get(id(root), [])):
        try:
            # A altura tem de estar calculada ANTES de posicionar o proximo:
            # um toast recem-criado ainda responde 1 px e o de cima cairia
            # em cima dele.
            t.update_idletasks()
            h = max(t.winfo_reqheight(), 44)
            t.place(relx=1.0, rely=1.0, anchor="se", x=-MARGIN, y=-y)
            t.lift()
            y += h + GAP
        except tkinter.TclError:
            _live[id(root)].remove(t)


def show(widget, text, kind="success", action=None, ms=None):
    """Mostra um toast na janela de `widget`. Devolve o Toast (ou None)."""
    try:
        root = widget.winfo_toplevel()
    except tkinter.TclError:
        return None
    pilha = _live.setdefault(id(root), [])
    # O mesmo aviso repetido (clicar duas vezes no botao) so renova o tempo.
    for t in pilha:
        if t.text == text and t.kind == kind:
            t._arm(t._ms)
            return t
    while len(pilha) >= MAX:
        pilha[-1].close()               # o mais antigo esta no topo
    try:
        t = Toast(root, text, kind, action, ms)
    except tkinter.TclError:
        return None
    pilha.insert(0, t)
    _layout(root)
    return t


def is_main_window(widget):
    """Toast so na janela principal: num dialogo modal ele nasceria atras."""
    try:
        top = widget.winfo_toplevel()
        return top.winfo_class() == "Tk" or top.master is None
    except tkinter.TclError:
        return False
