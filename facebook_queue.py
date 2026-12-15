# -*- coding: utf-8 -*-
"""Fila dos videos longos para o Facebook (e lembrete do Instagram).

Manifesto proprio, em queue_facebook.csv - mesmo motivo da fila do TikTok:
campos diferentes e nada de disputar o queue_data.csv dos Shorts.

Cada linha e UM video longo:
  * Facebook: sobe sozinho pela API, agendado pela propria Meta. Como a Meta
    so agenda ate ~29 dias a frente, `run_due` sobe o que ja cabe na janela e
    deixa o resto esperando.
  * Instagram Features: sem API. A coluna ig_status e so um checklist para
    voce marcar quando postar pelo app.
"""
import csv
import os
import sys
import uuid
from datetime import datetime

import meta_upload

# User data (config, tokens, queues, logs) lives in %APPDATA%\ViajanteUp.
from appdata import DATA_DIR as BASE_DIR  # noqa: E402
PATH = os.path.join(BASE_DIR, "queue_facebook.csv")

FIELDS = [
    "job_id",
    "source_path",     # o master (ou o arquivo que subiu no YouTube)
    "display_name",
    "title",
    "description",
    "scheduled_date",  # YYYY-MM-DD - quando vai ao ar no Facebook
    "scheduled_time",  # HH:MM local
    "status",          # pending | uploaded | failed
    "fb_video_id",
    "uploaded_at",
    "ig_status",       # todo | done | skip  (Instagram e manual)
    "youtube_id",      # opcional: o mesmo video no YouTube
    "note",
]


def load():
    if not os.path.exists(PATH):
        return []
    with open(PATH, "r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        for k in FIELDS:
            r.setdefault(k, "")
        if not r.get("job_id"):
            r["job_id"] = uuid.uuid4().hex
    return rows


def save(rows):
    tmp = PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, PATH)


def add(source_path, title, description="", scheduled_date="", scheduled_time="",
        youtube_id="", display_name="", instagram=True):
    rows = load()
    row = {k: "" for k in FIELDS}
    row.update({
        "job_id": uuid.uuid4().hex,
        "source_path": source_path,
        "display_name": display_name or os.path.basename(source_path),
        "title": title, "description": description,
        "scheduled_date": scheduled_date, "scheduled_time": scheduled_time,
        "status": "pending", "ig_status": "todo" if instagram else "skip",
        "youtube_id": youtube_id,
    })
    rows.append(row)
    save(rows)
    return row["job_id"]


def update(job_id, changes):
    rows = load()
    for r in rows:
        if r["job_id"] == job_id:
            r.update(changes)
            break
    save(rows)


def remove(job_ids):
    ids = set(job_ids)
    save([r for r in load() if r["job_id"] not in ids])


def go_live(row):
    d, t = row.get("scheduled_date", ""), row.get("scheduled_time", "") or "00:00"
    if not d:
        return None
    try:
        return datetime.strptime("%s %s" % (d, t), "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def run_due(cfg, now=None, log=print, on_progress=None):
    """Sobe para o Facebook tudo que ja cabe na janela de agendamento da Meta.

    Um horario que JA PASSOU nao e publicado na hora: vira 'failed' com aviso
    para escolher uma data nova (mesma regra dos Shorts, depois do incidente
    de 03/11 com videos atrasados indo ao ar de uma vez).
    Devolve [(display_name, resultado)].
    """
    if not meta_upload.is_connected(cfg):
        log("Facebook is not connected; skipping.")
        return []
    now = now or datetime.now()
    done = []
    for r in load():
        if r.get("status") != "pending":
            continue
        when = go_live(r)
        win = meta_upload.schedule_window(when, now)
        if win == "too_far":
            continue
        if win == "too_soon":
            update(r["job_id"], {"status": "failed",
                                 "note": "Go-live time passed; pick a new date."})
            done.append((r["display_name"], "time passed"))
            continue
        try:
            vid = meta_upload.upload_video(cfg, r["source_path"], r["title"],
                                           r["description"], publish_at=when,
                                           on_progress=on_progress, log=log)
            update(r["job_id"], {"status": "uploaded", "fb_video_id": vid, "note": "",
                                 "uploaded_at": now.strftime("%Y-%m-%d %H:%M:%S")})
            done.append((r["display_name"], "scheduled for %s" % when))
        except Exception as e:
            update(r["job_id"], {"status": "failed", "note": str(e)[:300]})
            done.append((r["display_name"], "failed: %s" % e))
            log("Facebook upload failed for %s: %s" % (r["display_name"], e))
    return done


def instagram_todo(rows=None, now=None):
    """Linhas que ja foram ao ar no Facebook e ainda faltam no Instagram."""
    now = now or datetime.now()
    rows = load() if rows is None else rows
    return [r for r in rows if r.get("ig_status") == "todo"
            and (go_live(r) or now) <= now]
