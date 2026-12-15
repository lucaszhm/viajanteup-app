# -*- coding: utf-8 -*-
"""Validade dos tokens de cada rede, para o cartao Connections e o aviso de
abertura do app. So leitura: nao grava nem renova token nenhum.

Cada funcao devolve um dict:
    state   "ok" | "warn" | "expired" | "unknown" | "off"
    days    dias que faltam (None quando nao ha prazo)
    until   datetime do prazo (ou None)
    text    frase pronta, em ingles (a interface e em ingles)

O que cada rede realmente tem (conferido em 10/11/2026):
  * Meta: o app posta com o token da PAGINA, tirado de um token de usuario de
    longa duracao - esse nao expira (debug_token devolve expires_at = 0). O
    prazo que existe e o `data_access_expires_at`: 90 dias depois do ultimo
    login do usuario no app. Passou disso, a Meta corta o acesso ate reconectar.
    A conta e feita com o que a propria Meta responde, nao com "60 dias" fixos.
  * TikTok: access token de 24 h, renovado sozinho pelo refresh token; o
    refresh token vale `refresh_expires_in` segundos (cerca de 1 ano).
  * YouTube: o refresh token do Google nao tem data. Ou funciona, ou foi
    revogado - so da para saber tentando renovar.
"""
import json
import urllib.parse
from datetime import datetime, timedelta

WARN_DAYS = 15


def _result(until=None, expired=False, never=False, what="Token"):
    if expired:
        return {"state": "expired", "days": 0, "until": until,
                "text": "%s expired - reconnect" % what}
    if never or until is None:
        return {"state": "ok", "days": None, "until": None,
                "text": "%s does not expire" % what}
    days = (until - datetime.now()).days
    if days < 0:
        return _result(until, expired=True, what=what)
    if days < WARN_DAYS:
        return {"state": "warn", "days": days, "until": until,
                "text": "%s expires in %d day%s" % (what, days, "" if days == 1 else "s")}
    return {"state": "ok", "days": days, "until": until,
            "text": "Valid for %d more days" % days}


def meta(cfg):
    import meta_upload as M
    tok = M.load_token() or {}
    if not tok.get("page_token"):
        return {"state": "off", "days": None, "until": None, "text": "Not connected"}
    app_id = (cfg.get("meta_app_id") or "").strip()
    secret = (cfg.get("meta_app_secret") or "").strip()
    if not (app_id and secret):
        return {"state": "unknown", "days": None, "until": None,
                "text": "No App ID/Secret to check the token"}
    d = M._call(M._graph(cfg) + "/debug_token?" + urllib.parse.urlencode({
        "input_token": tok["page_token"],
        "access_token": "%s|%s" % (app_id, secret)}), timeout=30).get("data", {})
    if not d.get("is_valid", False):
        return _result(expired=True)
    prazos = [v for v in (d.get("expires_at"), d.get("data_access_expires_at")) if v]
    if not prazos:
        return _result(never=True)
    return _result(datetime.fromtimestamp(min(prazos)))


def tiktok(cfg):
    import tiktok_upload as T
    tok = T.load_token() or {}
    if not tok.get("refresh_token"):
        return {"state": "off", "days": None, "until": None, "text": "Not connected"}
    try:
        got = datetime.fromisoformat(tok["obtained_at"])
        if got.tzinfo is not None:
            got = got.astimezone().replace(tzinfo=None)
        until = got + timedelta(seconds=int(tok.get("refresh_expires_in") or 0))
    except (KeyError, ValueError, TypeError):
        return {"state": "unknown", "days": None, "until": None,
                "text": "Refresh token date unknown"}
    r = _result(until, what="Refresh token")
    if r["state"] == "ok":
        r["text"] = "Refresh token valid %d more days" % r["days"]
    return r


def youtube(cfg, refreshed=None):
    """refreshed: True/False se quem chama acabou de tentar renovar (o cartao
    Connections faz isso); None = so olha o arquivo."""
    import upload_short as core
    try:
        with open(core.TOKEN_PATH, encoding="utf-8") as fh:
            tok = json.load(fh)
    except (OSError, ValueError):
        return {"state": "off", "days": None, "until": None, "text": "Not connected"}
    if not tok.get("refresh_token"):
        return {"state": "expired", "days": 0, "until": None,
                "text": "No refresh token - re-authorize"}
    if refreshed is False:
        return {"state": "expired", "days": 0, "until": None,
                "text": "Refresh token rejected - re-authorize"}
    return {"state": "ok", "days": None, "until": None,
            "text": "Renews by itself · no end date"}


def check_all(cfg):
    """{rede: resultado}. Uma rede que falha na checagem vira "unknown"."""
    out = {}
    for name, fn in (("youtube", youtube), ("meta", meta), ("tiktok", tiktok)):
        try:
            out[name] = fn(cfg)
        except Exception as e:
            out[name] = {"state": "unknown", "days": None, "until": None,
                         "text": "Could not check: %s" % str(e)[:60]}
    return out


def alerts(cfg):
    """[(rede, texto)] do que pede acao: expirado ou a menos de WARN_DAYS."""
    nomes = {"youtube": "YouTube", "meta": "Facebook/Instagram", "tiktok": "TikTok"}
    return [(k, "%s: %s" % (nomes[k], r["text"])) for k, r in check_all(cfg).items()
            if r["state"] in ("warn", "expired")]
