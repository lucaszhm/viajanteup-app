# -*- coding: utf-8 -*-
"""Duracao de cada video, em cache.

A Library precisa separar Shorts de videos longos, e nem o manifesto nem o
stats.csv guardam duracao. Buscar na API toda vez seria desperdicio: a
duracao de um video publicado nunca muda.

videos.list aceita 50 ids por chamada e custa 1 unidade, entao o canal
inteiro (900+ videos) sai por ~19 unidades, uma vez so.
"""
import json
import os
import re
import sys

# User data (config, tokens, queues, logs) lives in %APPDATA%\ViajanteUp.
from appdata import DATA_DIR as BASE_DIR  # noqa: E402
PATH = os.path.join(BASE_DIR, "logs", "durations.json")

SHORT_MAX = 180          # ate 3 min conta como Short


def load():
    if not os.path.exists(PATH):
        return {}
    try:
        with open(PATH, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def save(data):
    try:
        os.makedirs(os.path.dirname(PATH), exist_ok=True)
        tmp = PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        os.replace(tmp, PATH)
    except OSError:
        pass


def iso_seconds(iso):
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    h, mi, s = (int(x) if x else 0 for x in m.groups())
    return h * 3600 + mi * 60 + s


def ensure(video_ids, youtube_factory, log=None):
    """Garante que todos os ids tenham duracao no cache. Devolve o cache.

    So vai a API pelos que faltam.
    """
    data = load()
    missing = [v for v in dict.fromkeys(video_ids) if v and v not in data]
    if not missing:
        return data
    if log:
        log("Buscando a duracao de %d video(s)..." % len(missing))
    try:
        yt = youtube_factory()
    except Exception:
        return data
    for i in range(0, len(missing), 50):
        batch = missing[i:i + 50]
        try:
            r = yt.videos().list(part="contentDetails",
                                 id=",".join(batch)).execute()
        except Exception:
            break
        for item in r.get("items", []):
            data[item["id"]] = iso_seconds(
                item.get("contentDetails", {}).get("duration"))
        # Um id que a API nao devolveu (apagado, privado) nao fica tentando
        # de novo em toda abertura do app.
        for v in batch:
            data.setdefault(v, 0)
    save(data)
    return data


def is_short(video_id, cache=None, limit=SHORT_MAX):
    d = (cache if cache is not None else load()).get(video_id)
    return d is not None and 0 < d <= limit


def kind_of(video_id, cache=None, limit=SHORT_MAX):
    """'short', 'long' ou 'unknown' quando a duracao nao e conhecida."""
    d = (cache if cache is not None else load()).get(video_id)
    if not d:
        return "unknown"
    return "short" if d <= limit else "long"


def hms(seconds):
    if not seconds:
        return ""
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    return ("%d:%02d:%02d" % (h, m, s)) if h else ("%d:%02d" % (m, s))
