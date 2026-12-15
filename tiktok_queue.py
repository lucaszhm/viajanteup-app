# -*- coding: utf-8 -*-
"""Fila do TikTok - manifesto proprio, em queue_tiktok.csv.

Por que nao reaproveitar o queue_data.csv: os campos sao diferentes (o TikTok
nao tem titulo, tem legenda de ate 2200 caracteres; nao tem visibilidade
definida por nos no modo inbox) e, sobretudo, o manifesto do YouTube ja e
disputado entre a GUI e a rodada de fundo sem lock nenhum. Misturar duas redes no
mesmo arquivo multiplicaria essa corrida.

O mesmo video pode estar nas duas filas: a do YouTube referencia o arquivo em
queue/, esta aqui referencia o MESMO caminho - nao duplicamos bytes.
"""
import csv
import os
import sys
import uuid
from datetime import datetime

# Empacotado com PyInstaller, __file__ aponta para a pasta temporaria _MEIxxxx,
# que e apagada quando o app fecha - a fila gravada la se perde. Mesmo
# tratamento de upload_short.py.
# User data (config, tokens, queues, logs) lives in %APPDATA%\ViajanteUp.
from appdata import DATA_DIR as BASE_DIR  # noqa: E402
PATH = os.path.join(BASE_DIR, "queue_tiktok.csv")

FIELDS = [
    "job_id",          # chave primaria, nunca reaproveitada
    "source_path",     # caminho do arquivo (geralmente dentro de queue/ ou posted/)
    "display_name",    # nome que voce ve na lista
    "caption",         # legenda gerada pela IA - PARA COPIAR, nao sobe pela API
    "scheduled_date",  # YYYY-MM-DD; vazio = sem agendamento
    "scheduled_time",  # HH:MM local
    "status",          # pending | uploaded | failed
    "publish_id",      # id que o TikTok devolve no init
    "uploaded_at",
    "note",            # ultimo erro ou observacao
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
    """Escrita atomica, igual ao manifesto do YouTube: .tmp -> fsync -> replace."""
    tmp = PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, PATH)


def add(source_path, caption="", scheduled_date="", scheduled_time="",
        display_name="", job_id=""):
    rows = load()
    row = {
        "job_id": job_id or uuid.uuid4().hex,
        "source_path": source_path,
        "display_name": display_name or os.path.basename(source_path),
        "caption": caption,
        "scheduled_date": scheduled_date,
        "scheduled_time": scheduled_time,
        "status": "pending",
        "publish_id": "",
        "uploaded_at": "",
        "note": "",
    }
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
    rows = [r for r in load() if r["job_id"] not in ids]
    save(rows)
    return rows


def mark_uploaded(job_id, publish_id):
    update(job_id, {"status": "uploaded", "publish_id": publish_id or "",
                    "uploaded_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "note": ""})


def mark_failed(job_id, note):
    update(job_id, {"status": "failed", "note": str(note)[:300]})


def pending(rows=None):
    rows = load() if rows is None else rows
    return [r for r in rows if r.get("status") != "uploaded"]


def due(rows=None, now=None):
    """Linhas pendentes cuja hora ja chegou (ou que nao tem hora marcada)."""
    now = now or datetime.now()
    out = []
    for r in pending(rows):
        d = r.get("scheduled_date", "")
        if not d:
            out.append(r)
            continue
        t = r.get("scheduled_time", "") or "00:00"
        try:
            if datetime.strptime("%s %s" % (d, t), "%Y-%m-%d %H:%M") <= now:
                out.append(r)
        except ValueError:
            out.append(r)
    return out


def next_scheduled(rows=None):
    """(datetime, row) da proxima linha agendada, ou (None, None)."""
    best = (None, None)
    for r in pending(rows):
        d = r.get("scheduled_date", "")
        if not d:
            continue
        t = r.get("scheduled_time", "") or "00:00"
        try:
            dt = datetime.strptime("%s %s" % (d, t), "%Y-%m-%d %H:%M")
        except ValueError:
            continue
        if best[0] is None or dt < best[0]:
            best = (dt, r)
    return best
