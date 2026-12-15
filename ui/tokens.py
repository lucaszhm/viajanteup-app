# -*- coding: utf-8 -*-
"""Design tokens: a unica fonte de cor, espaco, raio e tipografia do app.

Regra: nenhum widget recebe cor, tamanho ou fonte "solta". Ele aponta para um
token daqui (direto, ou pelos nomes antigos de theme.py, que agora sao so
apelidos destes). Mudar a cara do app e mudar este arquivo.

Cores sao pares (claro, escuro), o formato que o CustomTkinter aceita direto.
O tema claro segue a linha do Buffer: fundo Slate 50, cartoes brancos com
borda fina, texto em tres pesos de cinza-azulado.

O Tk nao tem sombra nem transparencia. A "sombra" dos cartoes e uma faixa de
1-2 px numa cor um pouco mais escura que o fundo, por baixo do cartao, e a
elevacao do hover e essa faixa crescendo enquanto o cartao sobe 2 px.
"""
import os

# ---------------------------------------------------------------------------
# Espaco - escala de 8 pt (o 4 e o meio-passo para ajustes finos)
# ---------------------------------------------------------------------------
SPACE_XS = 4
SPACE_SM = 8
SPACE_MD = 16
SPACE_LG = 24
SPACE_XL = 32

# ---------------------------------------------------------------------------
# Raio
# ---------------------------------------------------------------------------
RADIUS_SM = 6       # pilulas pequenas, badges
RADIUS_MD = 8       # botoes e campos
RADIUS_XL = 14      # cartoes de video

# ---------------------------------------------------------------------------
# Superficies
# ---------------------------------------------------------------------------
SURFACE_APP      = ("#F8FAFC", "#0F1115")   # fundo da janela (Slate 50)
SURFACE_SIDEBAR  = ("#FFFFFF", "#14171D")
SURFACE_PRIMARY  = ("#FFFFFF", "#1A1D24")   # cartoes, tabelas, dialogos
SURFACE_SUBTLE   = ("#F1F5F9", "#222630")   # hover, trilhos, fundo de badge neutro
SURFACE_SKELETON = ("#E2E8F0", "#2A2F3A")   # bloco do skeleton (pulso alto)
SHADOW           = ("#E9EEF4", "#0A0C10")   # a faixa sob o cartao

BORDER_DEFAULT   = ("#E2E8F0", "#2A2E37")   # Slate 200
BORDER_STRONG    = ("#CBD5E1", "#3A404C")   # hover de cartao, campo com foco

# ---------------------------------------------------------------------------
# Texto
# ---------------------------------------------------------------------------
TEXT_PRIMARY     = ("#0F172A", "#F1F5F9")   # titulos (Slate 900)
TEXT_SECONDARY   = ("#334155", "#CBD5E1")   # corpo (Slate 700)
TEXT_MUTED       = ("#64748B", "#8B95A5")   # metadados (Slate 500)
TEXT_ON_ACCENT   = ("#FFFFFF", "#FFFFFF")

# ---------------------------------------------------------------------------
# Marca - o roxo do ViajanteUp continua sendo a cor de acao
# ---------------------------------------------------------------------------
BRAND_ACCENT       = ("#5B3CC4", "#7C5CFF")
BRAND_ACCENT_HOVER = ("#4A30A8", "#9478FF")
BRAND_ACCENT_SOFT  = ("#EEEAFB", "#2A2350")  # fundo de item ativo, selecao

# ---------------------------------------------------------------------------
# Status - (texto/icone, fundo da pilula)
# ---------------------------------------------------------------------------
STATUS_SUCCESS    = ("#059669", "#34D399")   # postado
STATUS_SUCCESS_BG = ("#ECFDF5", "#0F2A22")
STATUS_INFO       = ("#2563EB", "#60A5FA")   # agendado
STATUS_INFO_BG    = ("#EFF6FF", "#14223A")
STATUS_WARNING    = ("#B45309", "#FBBF24")   # enviando / falta informacao
STATUS_WARNING_BG = ("#FFFBEB", "#2E2410")
STATUS_DANGER     = ("#DC2626", "#F87171")   # falhou / atrasado
STATUS_DANGER_BG  = ("#FEF2F2", "#341818")

# ---------------------------------------------------------------------------
# Plataformas - accent (faixa, ponto), chip_bg e chip_fg (a pilula com o nome)
# ---------------------------------------------------------------------------
PLATFORM = {
    "youtube":   {"accent": ("#FF0000", "#FF4E45"),
                  "chip_bg": ("#FEF2F2", "#3A1A1A"), "chip_fg": ("#DC2626", "#FF8A80")},
    "instagram": {"accent": ("#E1306C", "#F0508A"),
                  "chip_bg": ("#FDF2F8", "#3A1729"), "chip_fg": ("#DB2777", "#F9A8D4")},
    "facebook":  {"accent": ("#1877F2", "#4A90F5"),
                  "chip_bg": ("#EFF6FF", "#14223A"), "chip_fg": ("#1D4ED8", "#93C5FD")},
    "tiktok":    {"accent": ("#0F172A", "#25F4EE"),
                  "chip_bg": ("#F1F5F9", "#0F2A2A"), "chip_fg": ("#0F172A", "#5EEAD4")},
    "bilibili":  {"accent": ("#00A1D6", "#23ADE5"),
                  "chip_bg": ("#ECFEFF", "#0C2A33"), "chip_fg": ("#0E7490", "#67E8F9")},
}
PLATFORM["meta"] = PLATFORM["instagram"]     # Reel = Facebook + Instagram

# ---------------------------------------------------------------------------
# Tipografia
#
# Inter quando estiver instalada (no Windows ela entra como familias
# separadas por peso: "Inter SemiBold", "Inter Medium"...), Segoe UI se nao.
# O Tk so conhece "normal" e "bold", entao o peso 600 se pede pelo NOME da
# familia, nao pelo weight.
# ---------------------------------------------------------------------------
def _has_inter():
    dirs = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""),
                         "Microsoft", "Windows", "Fonts")]
    return any(os.path.exists(os.path.join(d, "Inter-Regular.ttf")) for d in dirs)


if _has_inter():
    FONT_FAMILY = "Inter"
    _WEIGHTS = {"regular": ("Inter", "normal"),
                "medium": ("Inter Medium", "normal"),
                "semibold": ("Inter SemiBold", "normal"),
                "bold": ("Inter", "bold")}
else:
    FONT_FAMILY = "Segoe UI"
    _WEIGHTS = {"regular": ("Segoe UI", "normal"),
                "medium": ("Segoe UI Semibold", "normal"),
                "semibold": ("Segoe UI Semibold", "normal"),
                "bold": ("Segoe UI", "bold")}

# papel -> (tamanho, peso)
TYPE = {
    "metric":      (30, "semibold"),   # numero grande dos cartoes de Analytics
    "display":     (21, "semibold"),   # titulo da tela
    "title":       (15, "semibold"),   # cabecalho de bloco, dia na fila
    "card-title":  (14, "semibold"),   # titulo do video no cartao
    "body":        (13, "regular"),
    "body-strong": (13, "semibold"),
    "nav":         (14, "medium"),
    "meta":        (12, "regular"),    # metadados, legendas
    "badge":       (11, "semibold"),   # texto de pilula
}


def family(weight="regular"):
    """(familia, weight do Tk) para um peso do sistema."""
    return _WEIGHTS.get(weight, _WEIGHTS["regular"])


def font(role="body"):
    """CTkFont de um papel tipografico (ver TYPE)."""
    import customtkinter as ctk
    size, weight = TYPE[role]
    fam, w = family(weight)
    return ctk.CTkFont(family=fam, size=size, weight=w)
