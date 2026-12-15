# -*- coding: utf-8 -*-
"""Constantes e validadores compartilhados pelas telas."""
from datetime import datetime

PRIVACY_LABELS = ["public", "unlisted", "private"]
INLINE_FIELDS = ("date", "time", "title", "privacy")

# Nome da coluna na tabela -> nome do campo no manifesto.
FIELD_MAP = {"date": "scheduled_date", "time": "scheduled_time"}


def to_manifest_field(col):
    return FIELD_MAP.get(col, col)


def valid_date(s):
    try:
        datetime.strptime(s, "%Y-%m-%d")
        return True
    except (ValueError, TypeError):
        return False


def valid_time(s):
    """Vazio e valido: significa 'postar imediatamente', sem publishAt."""
    s = (s or "").strip()
    if not s:
        return True
    try:
        datetime.strptime(s, "%H:%M")
        return True
    except ValueError:
        return False


# ---------------------------------------------------------------------------
# Limpeza do que a IA devolve.
#
# O modelo cola as hashtags no fim do proprio paragrafo da descricao. No
# manifesto elas vivem na coluna `tags`, entao sairiam duplicadas - e ainda
# apareceriam no texto publicado.
# ---------------------------------------------------------------------------
import re as _re
import unicodedata as _ud

# Aceita hifen e underscore: ja apareceu um #quanto-custa que escapou de um
# padrao mais restrito e deixou o bloco inteiro para tras.
_TRAILING_TAGS = _re.compile(r"(?:\s*#[\w\-]+)+\s*$", _re.UNICODE)

# Tags que dao a entender que ele mora fora - ele viaja, nao mora.
TAG_BLOCKLIST = {
    "morarfora", "morandofora", "moradornocanada", "morandonocanada",
    "morarnocanada", "vivernocanada", "moradorno", "imigracao", "expat",
}


def strip_trailing_hashtags(text):
    return _TRAILING_TAGS.sub("", text or "").strip()


def _fold(t):
    """Chave sem acento, so para deduplicar (canada == canadá)."""
    return _ud.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()


def clean_tags(hashtags, extras=(), limit=10):
    """['#Montreal', '#canadá'] -> 'montreal;canada' sem repetir nem bloqueadas."""
    out, seen = [], set()
    for h in list(hashtags) + list(extras):
        t = str(h).lstrip("#").strip().lower()
        k = _fold(t)
        if not t or k in seen or k in TAG_BLOCKLIST:
            continue
        seen.add(k)
        out.append(t)
    return ";".join(out[:limit])
