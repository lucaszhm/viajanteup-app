# -*- coding: utf-8 -*-
"""Paleta, fontes e estilos da interface.

Tudo o que e cor ou fonte mora aqui. Nenhum outro arquivo de UI deve ter um
"#1a1a1a" solto no meio do codigo - se precisar de uma cor nova, ela nasce
neste arquivo.

O CustomTkinter nao tem widget de tabela, entao as quatro telas de dados
continuam usando ttk.Treeview. `style_treeview()` e o que faz esse widget
antigo parecer parte do design novo.
"""
import tkinter as tk
from tkinter import ttk

import customtkinter as ctk

from . import tokens as K

# ---------------------------------------------------------------------------
# Paleta
#
# Desde 06/11/2026 estes nomes sao APELIDOS dos tokens de ui/tokens.py. As
# telas antigas continuam usando BG_CARD, TEXT, ACCENT...; as novas usam os
# tokens semanticos direto. Os dois caminhos chegam na mesma cor.
# Pares (claro, escuro): [0] = tema claro, [1] = tema escuro.
# ---------------------------------------------------------------------------
BG_APP      = K.SURFACE_APP
BG_SIDEBAR  = K.SURFACE_SIDEBAR
BG_CARD     = K.SURFACE_PRIMARY
BG_HOVER    = K.SURFACE_SUBTLE
BORDER      = K.BORDER_DEFAULT

TEXT        = K.TEXT_PRIMARY
TEXT_BODY   = K.TEXT_SECONDARY
TEXT_MUTED  = K.TEXT_MUTED

ACCENT      = K.BRAND_ACCENT
ACCENT_HOV  = K.BRAND_ACCENT_HOVER

# Selecao de linha na tabela. O Tk nao tem canal alfa: "roxo translucido" e o
# roxo ja misturado com o fundo do cartao.
SELECT      = ("#DDD5F7", "#3E356D")
SELECT_OFF  = ("#EEF1F5", "#2B2E37")   # selecao sem foco no widget

OK          = K.STATUS_SUCCESS
WARN        = K.STATUS_WARNING
ERROR       = K.STATUS_DANGER
INFO        = K.STATUS_INFO

# Cor de cada destino (faixa do calendario, ponto do Reel).
PLATFORM_COLOR = {k: v["accent"] for k, v in K.PLATFORM.items()}

# Fundos de linha para os status na tabela.
ROW_OK      = K.STATUS_SUCCESS_BG
ROW_ERROR   = K.STATUS_DANGER_BG
ROW_BUSY    = K.BRAND_ACCENT_SOFT
ROW_DONE    = K.SURFACE_SUBTLE

# ---------------------------------------------------------------------------
# Tipografia - Inter se instalada, Segoe UI se nao (ver tokens.py)
# ---------------------------------------------------------------------------
FAMILY = K.FONT_FAMILY


def font(size=13, weight="normal"):
    """Compatibilidade: "bold" daqui vira o semibold (600) do sistema novo."""
    fam, w = K.family("semibold" if weight == "bold" else "regular")
    return ctk.CTkFont(family=fam, size=size, weight=w)

def F_TITLE():    return K.font("display")
def F_SECTION():  return K.font("title")
def F_BODY():     return K.font("body")
def F_SMALL():    return K.font("meta")
def F_NAV():      return K.font("nav")
def F_MONO():     return ctk.CTkFont(family="Cascadia Mono", size=12)

# ---------------------------------------------------------------------------
# Metricas - escala de 8 pt
# ---------------------------------------------------------------------------
RADIUS    = K.RADIUS_MD
PAD       = K.SPACE_MD
GAP       = K.SPACE_SM
SIDEBAR_W = 240
ROW_H     = 32      # altura de linha da tabela (multiplo de 8)


def pick(pair):
    """Escolhe o lado claro/escuro de um par conforme o tema ativo."""
    return pair[1] if ctk.get_appearance_mode() == "Dark" else pair[0]


def apply_mode(mode="dark"):
    """mode: 'dark' | 'light' | 'system'."""
    ctk.set_appearance_mode(mode)


def style_treeview(widget_root):
    """Deixa o ttk.Treeview coerente com o tema.

    O ttk ignora varias opcoes no tema padrao do Windows ('vista'), que pinta
    cabecalho e selecao por conta propria. Trocar para 'clam' e o que destrava
    o controle das cores - sem isso o cabecalho continua cinza do Windows 98.
    """
    style = ttk.Style(widget_root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    bg      = pick(BG_CARD)
    fg      = pick(TEXT)
    muted   = pick(TEXT_MUTED)
    border  = pick(BORDER)
    accent  = pick(ACCENT)
    sidebar = pick(BG_SIDEBAR)

    # borderwidth=0 nao basta: o tema 'clam' desenha a moldura com
    # lightcolor/darkcolor/bordercolor proprios, e o lightcolor dele e branco.
    # Era de onde vinha a borda branca dura em volta da tabela. Igualando as
    # tres ao fundo, a moldura desaparece de verdade e o visual fica flat.
    style.configure("Treeview",
                    background=bg, fieldbackground=bg, foreground=fg,
                    rowheight=ROW_H, borderwidth=0, relief="flat",
                    bordercolor=bg, lightcolor=bg, darkcolor=bg)
    style.configure("Treeview.Heading",
                    background=sidebar, foreground=muted,
                    relief="flat", borderwidth=0,
                    bordercolor=sidebar, lightcolor=sidebar, darkcolor=sidebar,
                    padding=(10, 8), font=(K.family("semibold")[0], 11))
    style.map("Treeview.Heading",
              background=[("active", pick(BG_HOVER))])
    # Selecao em roxo translucido, mantendo a cor normal do texto: a linha
    # fica marcada sem perder legibilidade nem brigar com as tags de status.
    style.map("Treeview",
              background=[("selected", "!focus", pick(SELECT_OFF)),
                          ("selected", pick(SELECT))],
              foreground=[("selected", fg)],
              bordercolor=[("focus", bg)],
              lightcolor=[("focus", bg)],
              darkcolor=[("focus", bg)])
    _ = accent      # a cor da marca segue nos botoes; aqui ela entra via SELECT

    # Scrollbar discreta, sem as setas nas pontas.
    style.configure("Vertical.TScrollbar",
                    background=border, troughcolor=bg,
                    bordercolor=bg, arrowcolor=muted,
                    lightcolor=bg, darkcolor=bg,
                    borderwidth=0, relief="flat", width=10)
    style.map("Vertical.TScrollbar",
              background=[("active", muted)],
              bordercolor=[("!disabled", bg)],
              lightcolor=[("!disabled", bg)],
              darkcolor=[("!disabled", bg)])
    style.layout("Vertical.TScrollbar", [
        ("Vertical.Scrollbar.trough", {"children": [
            ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})],
            "sticky": "ns"})])
    return style


def tag_colors(tree):
    """Aplica as cores de status nas tags de linha de um Treeview.

    So estado ANORMAL ganha fundo. A linha normal fica com o fundo do card:
    pintar de verde tudo que esta certo deixava a tabela em bloco macico e
    competia com o roxo da selecao - era esse verde que parecia selecao.
    """
    tree.tag_configure("ready",     background=pick(BG_CARD))
    tree.tag_configure("missing",   background=pick(ROW_ERROR))
    tree.tag_configure("uploading", background=pick(ROW_BUSY))
    tree.tag_configure("posted",    background=pick(ROW_DONE),
                       foreground=pick(TEXT_MUTED))
    tree.tag_configure("dud",       background=pick(ROW_ERROR))
    tree.tag_configure("nostats",   foreground=pick(TEXT_MUTED))
    tree.tag_configure("done",      foreground=pick(OK))
    tree.tag_configure("failed",    background=pick(ROW_ERROR))
