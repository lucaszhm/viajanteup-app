# -*- coding: utf-8 -*-
"""Seletor de abas com logo, no lugar do CTkSegmentedButton.

O widget pronto do CustomTkinter nao deixa pintar imagem em cada segmento:
os botoes internos dele sao privados, e mexer ali quebraria na primeira
atualizacao do pacote. Este aqui e uma fileira de CTkButton usando so a API
publica, com a mesma aparencia - fundo chapado, canto arredondado, ativo em
roxo.

A largura de cada botao e medida a partir do texto. CTkButton nao encolhe
sozinho para caber no conteudo: sem medir, ou todos ficam do mesmo tamanho
(e "All" fica com um deserto em volta) ou o rotulo maior sai cortado.
"""
import customtkinter as ctk

from . import theme as T

PAD_X = 12          # respiro de cada lado do texto
GAP_ICONE = 6       # entre o logo e o texto


class TabBar(ctk.CTkFrame):
    """`items` e uma lista de (chave, rotulo, CTkImage ou None)."""

    def __init__(self, master, items, command, height=30):
        super().__init__(master, fg_color=T.BG_HOVER, corner_radius=T.RADIUS)
        self._command = command
        self._buttons = {}
        self._current = None
        fonte = T.F_BODY()
        # A aba ativa fica em negrito, que e mais largo. A largura sai da
        # medida em negrito, senao o rotulo da ativa aparece cortado.
        medida = T.font(13, "bold")

        for col, (chave, rotulo, img) in enumerate(items):
            largura = PAD_X * 2 + medida.measure(rotulo)
            if img is not None:
                largura += img.cget("size")[0] + GAP_ICONE
            btn = ctk.CTkButton(
                self, text=rotulo, image=img, compound="left",
                command=lambda k=chave: self._clicou(k),
                width=largura, height=height, corner_radius=T.RADIUS - 2,
                font=fonte, fg_color="transparent", text_color=T.TEXT,
                hover_color=T.BORDER, border_width=0)
            btn.grid(row=0, column=col, padx=(2 if col == 0 else 0, 2), pady=2)
            self._buttons[chave] = btn

    def _clicou(self, chave):
        self.set(chave)
        if self._command:
            self._command(chave)

    def set(self, chave):
        """Marca uma aba como ativa, sem disparar o command."""
        if chave not in self._buttons:
            return
        self._current = chave
        for k, b in self._buttons.items():
            ativo = (k == chave)
            b.configure(
                fg_color=T.ACCENT if ativo else "transparent",
                hover_color=T.ACCENT_HOV if ativo else T.BORDER,
                text_color="#ffffff" if ativo else T.TEXT,
                font=T.font(13, "bold" if ativo else "normal"))

    def get(self):
        return self._current
