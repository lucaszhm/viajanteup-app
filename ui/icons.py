# -*- coding: utf-8 -*-
"""Logos das plataformas para a coluna Plataforma da fila.

Os PNGs vivem em assets/ (64x64, fundo transparente) e sao reduzidos aqui
para a altura da linha. Dois detalhes que custam tempo se esquecidos:

* **Treeview so aceita imagem na coluna #0.** Por isso a fila global usa
  `show="tree headings"` e trata a #0 como a coluna "Platform": o logo entra
  como `image=` e o nome como `text=`.
* **PhotoImage precisa de referencia viva.** Se ninguem guardar o objeto, o
  garbage collector leva a imagem e a celula aparece vazia. O cache deste
  modulo e o que mantem elas vivas pelo tempo do processo.
"""
import os
import sys

# User data (config, tokens, queues, logs) lives in %APPDATA%\ViajanteUp.
from appdata import ASSETS_DIR as ASSETS  # noqa: E402  (logos ship with the app)

# chave usada na fila -> (arquivo, rotulo, arquivo alternativo no tema escuro)
#
# O vermelho do YouTube e legivel nos dois temas. O
# TikTok nao: a marca dele e preta, e preto sobre o card escuro some. Por isso
# so ele tem um par - a versao branca entra quando o tema e escuro.
PLATFORMS = {
    "youtube":  ("youtube.png",  "YouTube",  None),
    "tiktok":   ("tiktok.png",   "TikTok",   "tiktok-dark.png"),
    "facebook": ("facebook.png", "Facebook", None),
    "instagram": ("instagram.png", "Instagram", None),
    # A aba "Facebook / IG" mostra os dois lado a lado (so em ctk_image).
    "meta":     (("facebook.png", "instagram.png"), "Facebook / IG", None),
}

_cache = {}


def label(platform):
    return PLATFORMS.get(platform, (None, platform.title()))[1]


def _dark():
    import customtkinter as ctk
    return ctk.get_appearance_mode() == "Dark"


def platform_icon(platform, size=18):
    """PhotoImage do logo, ou None se o arquivo/Pillow nao estiverem la.

    Nunca levanta: sem logo a fila ainda funciona, so fica sem o icone.
    """
    escuro = _dark()
    key = (platform, size, escuro)
    if key in _cache:
        return _cache[key]
    _cache[key] = None                       # falhou uma vez, nao tenta de novo
    entry = PLATFORMS.get(platform)
    if not entry:
        return None
    name = (entry[2] if escuro and entry[2] else entry[0])
    if isinstance(name, tuple):              # logo composto: so no ctk_image
        return None
    path = os.path.join(ASSETS, name)
    if not os.path.exists(path):
        return None
    try:
        from PIL import Image, ImageTk
        img = Image.open(path).convert("RGBA")
        img = img.resize((size, size), Image.LANCZOS)
        _cache[key] = ImageTk.PhotoImage(img)
    except Exception:
        return None
    return _cache[key]


def ctk_image(platform, size=16):
    """CTkImage do logo, para usar em CTkButton.

    Diferente do platform_icon(): aqui as duas versoes vao juntas no mesmo
    objeto e o proprio CustomTkinter escolhe a do tema atual, inclusive
    quando o tema muda com a janela aberta. O Treeview nao aceita CTkImage -
    por isso as duas funcoes existem.
    """
    key = ("ctk", platform, size)
    if key in _cache:
        return _cache[key]
    _cache[key] = None
    entry = PLATFORMS.get(platform)
    if not entry:
        return None
    try:
        import customtkinter as ctk
        from PIL import Image

        def carrega(nome):
            if isinstance(nome, tuple):        # varios logos numa imagem so
                partes = [carrega(n) for n in nome]
                gap = 16
                junto = Image.new("RGBA", (sum(p.width for p in partes)
                                           + gap * (len(partes) - 1), 64))
                x = 0
                for p in partes:
                    junto.paste(p, (x, 0))
                    x += p.width + gap
                return junto
            return Image.open(os.path.join(ASSETS, nome)).convert("RGBA")

        claro = carrega(entry[0])
        escuro = carrega(entry[2]) if entry[2] else claro
        _cache[key] = ctk.CTkImage(light_image=claro, dark_image=escuro,
                                   size=(size * claro.width // claro.height, size))
    except Exception:
        return None
    return _cache[key]
