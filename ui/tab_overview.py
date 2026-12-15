# -*- coding: utf-8 -*-
"""Analytics > Overview: two cards, no heavy charts.

  1. Queue health   - how many Shorts are scheduled, until when, and the days
                      with nothing scheduled.
  2. Connections    - YouTube, Facebook Page, Instagram and TikTok answering,
                      and how fast.

Everything is read in a thread; each card shows a skeleton until it arrives.
"""
import csv
import json
import os
import re
import statistics
import threading
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta

import customtkinter as ctk

from . import icons
from . import schedule_data as SD
from . import tokens as K


# ---------------------------------------------------------------------------
# Leitura dos dados (fora da thread da interface)
# ---------------------------------------------------------------------------
def queue_health(cfg):
    items, falhas = SD.gather(cfg)
    today = date.today()
    shorts = [i for i in items if i["platform"] == "youtube" and not i["done"]]
    out = {"count": len(shorts), "falhas": falhas}
    if not shorts:
        return out
    last = max(i["date"] for i in shorts)
    per_day = {}
    for i in shorts:
        per_day[i["date"]] = per_day.get(i["date"], 0) + 1
    thin = []
    d = today + timedelta(days=1)          # hoje pode ja ter saido metade
    while d <= last:
        if per_day.get(d, 0) < 1:
            thin.append(d)
        d += timedelta(days=1)
    out.update(last=last, days=(last - today).days + 1, thin=thin,
               reels=sum(1 for i in items if i["platform"] == "meta" and not i["done"]),
               tiktok=sum(1 for i in items if i["platform"] == "tiktok" and not i["done"]))
    return out


def _timed_get(url, headers=None, timeout=10):
    req = urllib.request.Request(url, headers=headers or {})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = json.load(r)
    return body, int((time.perf_counter() - t0) * 1000)


def connections(cfg):
    """[(nome, ok, ms, detalhe)]. So leitura - nao grava token nenhum."""
    import upload_short as core
    out = []
    # YouTube: renova o token em memoria se preciso, sem abrir navegador.
    try:
        import os
        if not os.path.exists(core.TOKEN_PATH):
            raise LookupError("not connected")
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        creds = Credentials.from_authorized_user_file(
            core.TOKEN_PATH)
        if not creds.valid and creds.refresh_token:
            creds.refresh(Request())
        body, ms = _timed_get(
            "https://www.googleapis.com/youtube/v3/channels?part=snippet,statistics&mine=true",
            {"Authorization": "Bearer %s" % creds.token})
        ch = body["items"][0]
        out.append(("youtube", "YouTube", True, ms, "%s · %s subscribers" % (
            ch["snippet"]["title"], _n(ch["statistics"].get("subscriberCount")))))
        yt_ok = True
    except LookupError:
        out.append(("youtube", "YouTube", None, None, "Setup pending · not connected"))
        yt_ok = None
    except Exception as e:
        out.append(("youtube", "YouTube", False, None, str(e)[:80]))
        yt_ok = False if "invalid_grant" in str(e) or "refresh" in str(e).lower() else None

    try:
        import meta_upload
        tok = meta_upload.load_token() or {}
        if not tok.get("page_token"):
            raise LookupError("not connected")
        ver = meta_upload._version(cfg)
        for key, label, oid, fields in (
                ("facebook", "Facebook Page", tok.get("page_id"), "name,followers_count"),
                ("instagram", "Instagram", tok.get("ig_user_id"), "username,followers_count")):
            try:
                body, ms = _timed_get("https://graph.facebook.com/%s/%s?%s" % (
                    ver, oid, urllib.parse.urlencode(
                        {"fields": fields, "access_token": tok["page_token"]})))
                name = body.get("name") or "@" + body.get("username", "")
                out.append((key, label, True, ms, "%s · %s followers" % (
                    name, _n(body.get("followers_count")))))
            except Exception as e:
                out.append((key, label, False, None, str(e)[:80]))
    except LookupError:
        out.append(("meta", "Facebook / Instagram", None, None,
                    "Setup pending · not connected"))
    except Exception as e:
        out.append(("meta", "Facebook / Instagram", False, None, str(e)[:80]))

    # TikTok: o creator_info diz quem e a conta e quais privacidades o app
    # pode usar. Sem PUBLIC_TO_EVERYONE, o app ainda nao passou na auditoria
    # e so posta privado - o caso "conectado, mas em aprovacao".
    try:
        import tiktok_upload
        if not tiktok_upload.is_connected(cfg):
            out.append(("tiktok", "TikTok", None, None, "Setup pending · not connected"))
        else:
            t0 = time.perf_counter()
            info = tiktok_upload.creator_info(cfg)
            ms = int((time.perf_counter() - t0) * 1000)
            user = "@" + (info.get("creator_username") or "?")
            if "PUBLIC_TO_EVERYONE" in (info.get("privacy_level_options") or []):
                out.append(("tiktok", "TikTok", True, ms, user + " · public posts allowed"))
            else:
                import app_keys
                sandbox = app_keys.get(cfg, "tiktok_client_key").startswith("sb")
                out.append(("tiktok", "TikTok", None, ms, "%s · %s · private only"
                            % (user, "sandbox" if sandbox else "in review")))
    except Exception as e:
        out.append(("tiktok", "TikTok", False, None, str(e)[:80]))
    # Validade dos tokens (token_health.py): uma checagem por rede; Facebook e
    # Instagram usam o mesmo token da Pagina.
    import token_health
    saude = {}
    for nome, fn in (("youtube", lambda: token_health.youtube(cfg, refreshed=yt_ok)),
                     ("meta", lambda: token_health.meta(cfg)),
                     ("tiktok", lambda: token_health.tiktok(cfg))):
        try:
            saude[nome] = fn()
        except Exception as e:
            saude[nome] = {"state": "unknown", "days": None, "until": None,
                           "text": "Could not check the token: %s" % str(e)[:50]}
    grupo = {"facebook": "meta", "instagram": "meta"}
    return [row + (saude.get(grupo.get(row[0], row[0])),) for row in out]


def _n(v):
    try:
        v = int(v)
    except (TypeError, ValueError):
        return "?"
    return "{:,}".format(v).replace(",", ".")


# ---------------------------------------------------------------------------
# Interface
# ---------------------------------------------------------------------------
class StatCard(ctk.CTkFrame):
    """Moldura comum: sombra de 1 px, titulo, subtitulo e um corpo livre."""

    def __init__(self, master, title, subtitle):
        super().__init__(master, fg_color=K.SHADOW, corner_radius=K.RADIUS_XL)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.card = ctk.CTkFrame(self, fg_color=K.SURFACE_PRIMARY,
                                 corner_radius=K.RADIUS_XL, border_width=1,
                                 border_color=K.BORDER_DEFAULT)
        self.card.grid(row=0, column=0, sticky="nsew", pady=(0, 1))
        self.card.grid_columnconfigure(0, weight=1)
        self.card.grid_rowconfigure(2, weight=1)
        ctk.CTkLabel(self.card, text=title, font=K.font("title"),
                     text_color=K.TEXT_PRIMARY, anchor="w").grid(
            row=0, column=0, sticky="ew", padx=K.SPACE_LG, pady=(K.SPACE_LG, 0))
        ctk.CTkLabel(self.card, text=subtitle, font=K.font("meta"),
                     text_color=K.TEXT_MUTED, anchor="w").grid(
            row=1, column=0, sticky="ew", padx=K.SPACE_LG)
        self.body = ctk.CTkFrame(self.card, fg_color="transparent")
        self.body.grid(row=2, column=0, sticky="nsew", padx=K.SPACE_LG,
                       pady=(K.SPACE_SM + K.SPACE_XS, 0))
        self.body.grid_columnconfigure(0, weight=1)
        self.foot = ctk.CTkLabel(self.card, text="", font=K.font("meta"),
                                 text_color=K.TEXT_MUTED, anchor="w", justify="left")
        self.foot.grid(row=3, column=0, sticky="ew", padx=K.SPACE_LG,
                       pady=(K.SPACE_SM, K.SPACE_LG))
        self.skeleton()

    def clear(self):
        for w in self.body.winfo_children():
            w.destroy()

    def skeleton(self):
        self.clear()
        for i, w in enumerate((120, 260, 200)):
            f = ctk.CTkFrame(self.body, width=w, height=30 if i == 0 else 14,
                             corner_radius=K.RADIUS_SM, fg_color=K.SURFACE_SKELETON)
            f.grid(row=i, column=0, sticky="w", pady=(0, K.SPACE_SM))
        self.foot.configure(text="")

    def metric(self, value, label, row=0, color=None):
        box = ctk.CTkFrame(self.body, fg_color="transparent")
        box.grid(row=row, column=0, sticky="w")
        ctk.CTkLabel(box, text=value, font=K.font("metric"),
                     text_color=color or K.TEXT_PRIMARY).pack(side="left")
        ctk.CTkLabel(box, text=label, font=K.font("body"), text_color=K.TEXT_SECONDARY
                     ).pack(side="left", padx=(K.SPACE_SM, 0), pady=(K.SPACE_SM, 0))
        return box

    def line(self, text, row, color=None, role="body"):
        lb = ctk.CTkLabel(self.body, text=text, font=K.font(role), anchor="w",
                          justify="left", wraplength=430,
                          text_color=color or K.TEXT_SECONDARY)
        lb.grid(row=row, column=0, sticky="w", pady=(K.SPACE_XS, 0))
        return lb

    def message(self, text):
        self.clear()
        self.line(text, 0, color=K.TEXT_MUTED)


class OverviewTab(ctk.CTkFrame):
    def __init__(self, parent, shell):
        super().__init__(parent, fg_color="transparent")
        self.shell = shell
        self._busy = False
        # Cartoes com a altura do proprio conteudo, dentro de uma area que
        # rola. Com linhas de altura fixa (uniform), a janela no tamanho padrao
        # cortava o fim de cada cartao - foi assim que o Instagram "sumiu".
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        area = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=0)
        area.grid(row=0, column=0, sticky="nsew", padx=(K.SPACE_SM, 0))
        area.grid_columnconfigure((0, 1), weight=1, uniform="col")
        pad = dict(padx=K.SPACE_SM, pady=K.SPACE_SM, sticky="nsew")
        self.c_queue = StatCard(area, "Queue health",
                                "Shorts waiting on YouTube, and how far ahead they go")
        self.c_queue.grid(row=0, column=0, **pad)
        self.c_conn = StatCard(area, "Connections",
                               "Each API answering, and how fast")
        self.c_conn.grid(row=0, column=1, **pad)
        self.retest = ctk.CTkButton(
            self.c_conn.card, text="Test again", command=self.test_connections,
            height=28, width=0, corner_radius=K.RADIUS_MD, font=K.font("meta"),
            fg_color="transparent", hover_color=K.SURFACE_SUBTLE, border_width=1,
            border_color=K.BORDER_DEFAULT, text_color=K.TEXT_SECONDARY)
        self.retest.grid(row=0, column=0, sticky="ne", padx=K.SPACE_LG,
                         pady=(K.SPACE_LG, 0))
        self._loaded = False

    # ---------------------------------------------------------------- dados
    def refresh(self):
        """Chamado quando a aba aparece. Arquivos locais: sempre. As APIs: so
        na primeira vez e no "Test again" - nao precisa bater na Meta a cada
        troca de aba."""
        cfg = self.shell.cfg
        self._run(lambda: queue_health(cfg), self._show_files)
        if not self._loaded:
            self._loaded = True
            self.test_connections()

    def test_connections(self):
        self.c_conn.skeleton()
        self.retest.configure(state="disabled")
        self._run(lambda: connections(self.shell.cfg), self._show_conn)

    def _run(self, work, done):
        box = {}

        def job():
            try:
                box["r"] = work()
            except Exception as e:
                box["e"] = e
        t = threading.Thread(target=job, daemon=True)
        t.start()

        def wait():
            if t.is_alive():
                self.after(80, wait)
                return
            try:
                done(box.get("r"), box.get("e"))
            except Exception as e:                 # nunca derrubar a aba
                self.shell.log("Analytics: %s" % e)
        self.after(80, wait)

    # --------------------------------------------------------------- cartoes
    def _show_files(self, r, err):
        if err:
            self.c_queue.message("Could not read the data: %s" % err)
            return
        self._fill_queue(r)

    def _fill_queue(self, q):
        c = self.c_queue
        c.clear()
        if not q.get("count"):
            c.message("No Shorts scheduled. Add some from the Queue.")
            return
        c.metric(str(q["count"]), "Shorts scheduled")
        c.line("Runs until %s  ·  %d days of posts guaranteed"
               % (q["last"].strftime("%a %d/%m/%Y"), q["days"]), 1,
               color=K.TEXT_PRIMARY, role="body-strong")
        thin = q["thin"]
        if thin:
            amostra = ", ".join(d.strftime("%d/%m") for d in thin[:4])
            mais = "" if len(thin) <= 4 else " +%d" % (len(thin) - 4)
            c.line("● %d day%s with no Short: %s%s"
                   % (len(thin), "" if len(thin) == 1 else "s", amostra, mais), 2,
                   color=K.STATUS_WARNING)
        else:
            c.line("● Every day has a Short.", 2, color=K.STATUS_SUCCESS)
        c.foot.configure(text="Also waiting: %d Reels · %d TikTok"
                         % (q["reels"], q["tiktok"]))

    def _show_conn(self, rows, err):
        c = self.c_conn
        self.retest.configure(state="normal")
        c.clear()
        if err:
            c.message("Could not test: %s" % err)
            return
        # Uma linha por conta, baixa o bastante para as quatro caberem no
        # cartao mesmo com a janela no tamanho padrao (antes a terceira saia
        # cortada pelo fundo do cartao).
        for i, (key, label, ok, ms, detail, saude) in enumerate(rows):
            box = ctk.CTkFrame(c.body, fg_color=K.SURFACE_SUBTLE,
                               corner_radius=K.RADIUS_MD)
            box.grid(row=i, column=0, sticky="ew", pady=(0, K.SPACE_SM))
            box.grid_columnconfigure(1, weight=1)
            img = icons.ctk_image(key, 18)
            ctk.CTkLabel(box, text="" if img else "●", image=img, width=24).grid(
                row=0, column=0, rowspan=2, padx=(K.SPACE_SM + K.SPACE_XS, K.SPACE_SM))
            ctk.CTkLabel(box, text=label, font=K.font("body-strong"), height=18,
                         text_color=K.TEXT_PRIMARY, anchor="w").grid(
                row=0, column=1, sticky="sw", pady=(K.SPACE_SM, 0))
            tem_saude = bool(saude) and saude["state"] != "off"
            ctk.CTkLabel(box, text=detail, font=K.font("meta"), height=16,
                         text_color=K.TEXT_MUTED, anchor="w").grid(
                row=1, column=1, sticky="nw", pady=(0, 0 if tem_saude else K.SPACE_SM))
            if tem_saude:
                self._token_line(box, key, saude)
            if ok is True:
                slow = ms > 1500
                fg = K.STATUS_WARNING if slow else K.STATUS_SUCCESS
                bg = K.STATUS_WARNING_BG if slow else K.STATUS_SUCCESS_BG
                txt = "● %d ms" % ms
            elif ok is None:
                fg, bg = K.STATUS_WARNING, K.STATUS_WARNING_BG
                txt = "● Pending" + (" · %d ms" % ms if ms else "")
            else:
                fg, bg, txt = K.STATUS_DANGER, K.STATUS_DANGER_BG, "● Offline"
            ctk.CTkLabel(box, text=txt, font=K.font("badge"), text_color=fg,
                         fg_color=bg, corner_radius=K.RADIUS_SM, height=22).grid(
                row=0, column=2, rowspan=2, padx=K.SPACE_SM + K.SPACE_XS)
        c.foot.configure(text="Tested at %s" % datetime.now().strftime("%H:%M:%S"))

    # --- validade do token ------------------------------------------------
    def _token_line(self, box, key, saude):
        """Terceira linha da conta: prazo do token. Folgado = texto discreto;
        menos de 15 dias ou expirado = ambar/vermelho com o botao de renovar."""
        estado = saude["state"]
        cor = {"ok": K.TEXT_MUTED, "unknown": K.TEXT_MUTED, "warn": K.STATUS_WARNING,
               "expired": K.STATUS_DANGER}.get(estado, K.TEXT_MUTED)
        txt = saude["text"]
        # Com o botao ao lado nao sobra largura para a data; o prazo em dias
        # ja esta no texto.
        if saude.get("until") and estado == "ok":
            txt += " (until %s)" % saude["until"].strftime("%d/%m/%Y")
        linha = ctk.CTkFrame(box, fg_color="transparent")
        linha.grid(row=2, column=1, columnspan=2, sticky="ew", pady=(0, K.SPACE_SM))
        ctk.CTkLabel(linha, text=("● " if estado in ("warn", "expired") else "") + txt,
                     font=K.font("badge" if estado in ("warn", "expired") else "meta"),
                     height=16, text_color=cor, anchor="w").pack(side="left")
        if estado in ("warn", "expired"):
            ctk.CTkButton(linha, text="Renew token", height=24, width=0,
                          corner_radius=K.RADIUS_SM, font=K.font("badge"),
                          fg_color=K.STATUS_WARNING_BG, hover_color=K.SURFACE_SUBTLE,
                          border_width=1, border_color=K.STATUS_WARNING,
                          text_color=K.STATUS_WARNING,
                          command=lambda k=key: self.renew(k)
                          ).pack(side="left", padx=(K.SPACE_SM, K.SPACE_SM))

    def renew(self, key):
        """Leva ate o lugar onde aquela conta e reconectada."""
        try:
            if key == "youtube":
                self.shell.open_settings()      # Settings > Re-authorize
                return
            hub = self.shell.page("queue")
            pane = hub.pane("tiktok" if key == "tiktok" else "meta")
            self.shell.show("queue")
            hub.show("tiktok" if key == "tiktok" else "meta")
            pane.connect()
            self.test_connections()
        except Exception as e:
            self.shell.toast("Could not open the reconnect screen: %s" % str(e)[:60],
                             "error")
