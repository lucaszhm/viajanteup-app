# -*- coding: utf-8 -*-
"""O que esta agendado, em todas as filas, num formato so.

Calendario e fila em cartoes leem daqui. Continua valendo a regra da fila
global: nenhum arquivo novo, so a leitura dos CSVs que ja existem
(queue_data, queue_tiktok, queue_reels, queue_facebook).

Tambem mora aqui o unico jeito de trocar a data de um post (`move`), para o
arrastar do calendario e o "Change date" do cartao nao virarem dois caminhos
que divergem.
"""
import os
from datetime import date, datetime, timedelta

import facebook_queue
import reels_queue
import tiktok_queue
import upload_short as core

DONE = ("posted", "uploaded", "sent", "done")
LABEL = {"youtube": "YouTube", "tiktok": "TikTok",
         "meta": "Reel (FB + IG)", "facebook": "Facebook (long)",
         "instagram": "Instagram"}
# chave da fila -> aba do QueueHub que sabe editar aquela linha
PANE = {"youtube": "youtube", "tiktok": "tiktok",
        "meta": "meta", "facebook": "meta"}


def _d(s):
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _captioned_names(cfg):
    """Names of queued Shorts that are known to carry burned-in captions.

    Only filled when the user points captions_originals_dir at a folder of
    the uncaptioned originals (an optional editing workflow). Empty otherwise.
    """
    d = (cfg.get("captions_originals_dir") or "").strip()
    if not d:
        return set()
    try:
        return set(os.listdir(d))
    except OSError:
        return set()


def gather(cfg):
    """(itens, falhas). Cada leitura tem o seu try: um CSV em uso nao some
    com os outros."""
    out, falhas = [], []
    qdir = core.queue_dir(cfg)
    pdir = core.posted_dir(cfg)
    legendados = _captioned_names(cfg)

    def item(plat, key, d, t, title, status, **extra):
        dd = _d(d)
        if not dd:
            return
        st = status or "pending"
        it = dict(platform=plat, key=key, date=dd, time=t or "",
                  title=(title or "").replace("\n", " ").strip(),
                  status=st, done=st in DONE, movable=st == "pending",
                  pane_iid=key, ref="", path="", dests=[plat], reel="",
                  video_id="", captioned=False)
        it.update(extra)
        out.append(it)

    try:
        reels = reels_queue.load()
    except Exception as e:
        reels, falhas = [], falhas + ["Reels (%s)" % e]
    reels_on = bool(cfg.get("meta_reels_enabled"))
    meta_dests = [n for n, k in (("instagram", "meta_reels_instagram"),
                                 ("facebook", "meta_reels_facebook"))
                  if cfg.get(k, True)]
    by_yt = {r["youtube_id"]: r for r in reels if r.get("youtube_id")}

    try:
        for r in core.load_manifest():
            st = r.get("status") or "pending"
            reel = by_yt.get(r.get("video_id") or "_")
            go = "%s %s" % (r.get("scheduled_date", ""), r.get("scheduled_time", ""))
            if reel is not None and reel.get("go_live") == go:
                # O Reel deste Short vira o ponto/badge, nao um cartao a mais.
                by_yt.pop(r["video_id"])
                badge = "%s / %s" % (reel.get("fb_status"), reel.get("ig_status"))
                dests = ["youtube"] + [n for n, s in (("instagram", reel.get("ig_status")),
                                                      ("facebook", reel.get("fb_status")))
                                       if s != "skip"]
            elif st != "posted" and reels_on:
                badge, dests = "will follow", ["youtube"] + meta_dests
            else:
                badge, dests = "", ["youtube"]
            name = r.get("display_name") or r.get("filename", "")
            path = (os.path.join(pdir, r["posted_file"]) if st == "posted"
                    and r.get("posted_file") else os.path.join(qdir, r.get("filename", "")))
            item("youtube", r["job_id"], r.get("scheduled_date"),
                 r.get("scheduled_time"), r.get("title") or name, st,
                 reel=badge, ref=name, path=path, dests=dests,
                 video_id=r.get("video_id", ""), captioned=name in legendados,
                 needs_info=not r.get("title") or len(r.get("title", "")) > 100)
    except Exception as e:
        falhas.append("YouTube (%s)" % e)

    # Reels que nao casaram com um Short da fila: o backlog dos antigos.
    for r in by_yt.values():
        d, _, t = (r.get("go_live") or "").partition(" ")
        fb, ig = r.get("fb_status"), r.get("ig_status")
        if int(r.get("tries") or 0) >= reels_queue.MAX_TRIES:
            st = "failed"
        elif fb == "pending" and ig == "pending":
            st = "pending"
        else:
            st = "partial" if "pending" in (fb, ig) else "done"
        item("meta", r["job_id"], d, t, (r.get("caption") or "").split("\n")[0], st,
             ref=r.get("display_name", ""), reel="%s / %s" % (fb, ig),
             path=r.get("source_path", ""), video_id=r.get("youtube_id", ""),
             dests=[n for n, s in (("instagram", ig), ("facebook", fb)) if s != "skip"],
             captioned=r.get("display_name", "") in legendados)

    for loader, plat, title_f in ((tiktok_queue.load, "tiktok", "caption"),
                                  (facebook_queue.load, "facebook", "title")):
        try:
            for r in loader():
                item(plat, r["job_id"], r.get("scheduled_date"),
                     r.get("scheduled_time"), r.get(title_f), r.get("status"),
                     pane_iid=r["job_id"],
                     ref=r.get("display_name") or r.get("video_id", ""),
                     path=r.get("source_path", ""), video_id=r.get("video_id", ""))
        except Exception as e:
            falhas.append("%s (%s)" % (LABEL[plat], e))

    out.sort(key=lambda i: (i["date"], i["time"], i["platform"]))
    return out, falhas


def move(cfg, it, new_date, new_time=None):
    """Troca a data (e, se vier, a hora) de um post. Devolve None ou o erro.

    Recusa o que ja saiu e o que cairia dentro da janela de upload (o envio
    comeca `lead_minutes` antes do go-live). Re-arma o agendador do Windows.
    """
    if not it.get("movable"):
        return "This one already went out (or is going out right now)."
    t = new_time or it["time"] or "12:00"
    when = datetime.strptime("%s %s" % (new_date.isoformat(), t), "%Y-%m-%d %H:%M")
    lead = int(cfg.get("lead_minutes", 15))
    if when < datetime.now() + timedelta(minutes=lead + 5):
        return ("%s %s is too close (or already past). The upload starts %d "
                "minutes before going live - pick a later day."
                % (new_date.strftime("%d/%m"), t, lead))
    nd, plat = new_date.isoformat(), it["platform"]
    try:
        if plat == "youtube":
            with core.manifest_transaction() as rows:
                row = next((r for r in rows if r["job_id"] == it["key"]), None)
                if row is None or (row.get("status") or "pending") != "pending":
                    raise RuntimeError("it is no longer waiting in the queue "
                                       "(it may be uploading right now)")
                row["scheduled_date"], row["scheduled_time"] = nd, t
        elif plat == "tiktok":
            tiktok_queue.update(it["key"], {"scheduled_date": nd, "scheduled_time": t})
        elif plat == "facebook":
            facebook_queue.update(it["key"], {"scheduled_date": nd, "scheduled_time": t})
        elif plat == "meta":
            rows = reels_queue.load()
            for r in rows:
                if r["job_id"] == it["key"]:
                    r["go_live"] = "%s %s" % (nd, t)
            reels_queue.save(rows)
    except Exception as e:
        return "Could not move it: %s" % e
    return None


def rearm(cfg, plat):
    """A tarefa do Windows aponta para o proximo envio; a fila mudou, ela
    precisa ser armada de novo. Devolve o datetime armado (ou None)."""
    return core.schedule_next_run(cfg)


def when_label(d, t, today=None):
    """'Today, 17:00' / 'Tomorrow, 20:00' / 'Mon 09/11, 17:00'."""
    today = today or date.today()
    if d == today:
        day = "Today"
    elif d == today + timedelta(days=1):
        day = "Tomorrow"
    elif d == today - timedelta(days=1):
        day = "Yesterday"
    else:
        day = d.strftime("%a %d/%m")
    return "%s, %s" % (day, t) if t else day
