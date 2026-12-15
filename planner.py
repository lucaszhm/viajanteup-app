# -*- coding: utf-8 -*-
"""Planejador universal de horarios dos Shorts (YouTube).

Um lugar so para a pergunta "em que dia e hora este Short vai ao ar?". Quem
usa: o "Next free slot" do cartao da fila, a etapa Queue do DaVinci Studio e,
no futuro, o que mais precisar encaixar Short.

A grade e `shorts_slots` no config.json - uma lista por dia da semana,
segunda primeiro. Sem a chave, vale um Short por dia as 18:00 (editavel em
Configuracoes > Agenda).

Regras:
  * um slot e livre se nenhum Short (agendado OU ja postado) usa aquela data e
    hora, e o dia ainda nao tem tantos Shorts quanto horarios;
  * nada antes de agora + lead_minutes + 5 (o upload comeca lead_minutes antes);
  * dois Shorts do MESMO assunto nao caem no mesmo dia. O assunto mora em
    topics.json, nos dados do app ({"numero do Short": "assunto"}); Short sem
    assunto conflita com ninguem. Arquivo opcional: sem ele, nada muda.

Dois modos de encaixe:
  * plan_free: preenche buracos e depois segue o fim da fila. Nao mexe em nada
    que ja esta agendado.
  * plan_jump: "fura a fila" (evento com data, como a Nubank House). Os novos
    pegam os primeiros horarios e os Shorts pendentes andam para frente na
    mesma ordem. A regra de assunto fica de fora nesse modo: Shorts de evento
    sao todos do mesmo assunto, e respeita-la empurraria o evento para depois
    de acabar.
"""
import json
import os
import re
from datetime import date, datetime, timedelta

import upload_short as core

DEFAULT_SLOTS = [["18:00"]] * 7
TOPICS_PATH = os.path.join(core.BASE_DIR, "topics.json")
LOOKAHEAD = 6       # quantos itens a frente o encaixe olha para fugir de assunto repetido
MAX_DAYS = 800


def slots(cfg):
    s = cfg.get("shorts_slots")
    if isinstance(s, list) and len(s) == 7 and all(isinstance(d, list) for d in s):
        return [sorted(d) for d in s]
    return [list(d) for d in DEFAULT_SLOTS]


def short_number(name):
    m = re.match(r"\s*(\d+)\s*-", name or "")
    return int(m.group(1)) if m else None


def load_topics():
    try:
        with open(TOPICS_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def save_topics(topics):
    tmp = TOPICS_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(topics, fh, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, TOPICS_PATH)


def topic_of(row, topics=None):
    topics = load_topics() if topics is None else topics
    n = short_number(row.get("display_name") or row.get("filename"))
    return topics.get(str(n)) if n is not None else None


def earliest(cfg, now=None):
    now = now or datetime.now()
    return now + timedelta(minutes=int(cfg.get("lead_minutes", 15)) + 5)


def _slot_dt(d, t):
    return datetime.strptime("%s %s" % (d.isoformat(), t), "%Y-%m-%d %H:%M")


def _occupancy(rows, topics, exclude=()):
    """data -> {"times": set, "topics": set, "count": int} dos Shorts no manifesto."""
    occ = {}
    for r in rows:
        if r.get("job_id") in exclude:
            continue
        try:
            d = datetime.strptime(r.get("scheduled_date", ""), "%Y-%m-%d").date()
        except ValueError:
            continue
        o = occ.setdefault(d, {"times": set(), "topics": set(), "count": 0})
        o["times"].add(r.get("scheduled_time", ""))
        o["count"] += 1
        t = topic_of(r, topics)
        if t:
            o["topics"].add(t)
    return occ


def _iter_slots(cfg, start):
    grade = slots(cfg)
    d = start.date()
    for _ in range(MAX_DAYS):
        for t in grade[d.weekday()]:
            if _slot_dt(d, t) >= start:
                yield d, t
        d += timedelta(days=1)


def plan_free(cfg, items, start=None, rows=None, exclude=()):
    """Encaixa `items` [(chave, assunto ou None)] nos proximos horarios livres.

    Devolve [(chave, date, "HH:MM")] na ordem em que foram encaixados. Um slot
    cujo dia ja tem o assunto do proximo item tenta os LOOKAHEAD itens
    seguintes antes de ficar para depois.
    """
    cfg_slots = slots(cfg)
    rows = core.load_manifest() if rows is None else rows
    topics = load_topics()
    occ = _occupancy(rows, topics, exclude)
    start = max(start or earliest(cfg), earliest(cfg))
    todo = list(items)
    plan = []
    for d, t in _iter_slots(cfg, start):
        if not todo:
            break
        o = occ.setdefault(d, {"times": set(), "topics": set(), "count": 0})
        if t in o["times"] or o["count"] >= len(cfg_slots[d.weekday()]):
            continue
        pick = next((it for it in todo[:LOOKAHEAD]
                     if not it[1] or it[1] not in o["topics"]), None)
        if pick is None:
            continue
        todo.remove(pick)
        o["times"].add(t)
        o["count"] += 1
        if pick[1]:
            o["topics"].add(pick[1])
        plan.append((pick[0], d, t))
    return plan


def next_free_slot(cfg, topic=None, exclude_job=None, start=None):
    """(date, "HH:MM") do primeiro horario livre para UM Short, ou None."""
    p = plan_free(cfg, [("x", topic)], start=start,
                  exclude=(exclude_job,) if exclude_job else ())
    return (p[0][1], p[0][2]) if p else None


def plan_jump(cfg, new_keys, start=None, rows=None):
    """Os novos vao primeiro; os pendentes a partir de `start` andam para frente.

    Devolve (novos, movidos):
      novos   = [(chave, date, hora)]
      movidos = [(job_id, (data_antiga, hora_antiga), (date, hora))]
    So se movem linhas 'pending'. Um slot ocupado por algo que nao pode mudar
    (postado, subindo) e pulado.
    """
    rows = core.load_manifest() if rows is None else rows
    start = max(start or earliest(cfg), earliest(cfg))
    fixos, moveis = set(), []
    for r in rows:
        try:
            dt = datetime.strptime("%s %s" % (r["scheduled_date"], r["scheduled_time"]),
                                   "%Y-%m-%d %H:%M")
        except (KeyError, ValueError):
            continue
        if dt < start:
            continue
        if (r.get("status") or "pending") == "pending":
            moveis.append((dt, r))
        else:
            fixos.add((dt.date(), r["scheduled_time"]))
    moveis.sort(key=lambda x: x[0])
    fila = [("new", k) for k in new_keys] + [("old", r) for _dt, r in moveis]
    novos, movidos = [], []
    it = _iter_slots(cfg, start)
    for kind, obj in fila:
        d, t = next(it)
        while (d, t) in fixos:
            d, t = next(it)
        if kind == "new":
            novos.append((obj, d, t))
        else:
            old = (obj["scheduled_date"], obj["scheduled_time"])
            if old != (d.isoformat(), t):
                movidos.append((obj["job_id"], old, (d, t)))
    return novos, movidos


def plan_interleave(cfg, new_keys, start=None, rows=None, every=2):
    """Como plan_jump, mas intercalando: 1 novo, (every-1) antigos, 1 novo...

    Com 2 horarios por dia (every=2) da um Short novo e um da fila antiga por
    dia (pedido de 22/11, serie CHINA - JAPAO). A fila antiga anda so o
    necessario, na mesma ordem. Devolve (novos, movidos) igual a plan_jump.
    """
    rows = core.load_manifest() if rows is None else rows
    start = max(start or earliest(cfg), earliest(cfg))
    fixos, moveis = set(), []
    for r in rows:
        try:
            dt = datetime.strptime("%s %s" % (r["scheduled_date"], r["scheduled_time"]),
                                   "%Y-%m-%d %H:%M")
        except (KeyError, ValueError):
            continue
        if dt < start:
            continue
        if (r.get("status") or "pending") == "pending":
            moveis.append((dt, r))
        else:
            fixos.add((dt.date(), r["scheduled_time"]))
    moveis.sort(key=lambda x: x[0])
    novos_q = list(new_keys)
    velhos_q = [r for _dt, r in moveis]
    fila = []
    while novos_q or velhos_q:
        if novos_q:
            fila.append(("new", novos_q.pop(0)))
        for _ in range(every - 1):
            if velhos_q:
                fila.append(("old", velhos_q.pop(0)))
        if not novos_q:
            fila += [("old", r) for r in velhos_q]
            velhos_q = []
    novos, movidos = [], []
    it = _iter_slots(cfg, start)
    for kind, obj in fila:
        d, t = next(it)
        while (d, t) in fixos:
            d, t = next(it)
        if kind == "new":
            novos.append((obj, d, t))
        else:
            old = (obj["scheduled_date"], obj["scheduled_time"])
            if old != (d.isoformat(), t):
                movidos.append((obj["job_id"], old, (d, t)))
    return novos, movidos


def apply_moves(movidos):
    """Grava os movimentos de plan_jump no manifesto (sob o lock)."""
    if not movidos:
        return 0
    alvo = {j: (d, t) for j, _old, (d, t) in movidos}
    n = 0
    with core.manifest_transaction() as rows:
        for r in rows:
            if r["job_id"] in alvo and (r.get("status") or "pending") == "pending":
                d, t = alvo[r["job_id"]]
                r["scheduled_date"], r["scheduled_time"] = d.isoformat(), t
                n += 1
    return n


def thin_days(cfg, rows=None, start=None, end=None):
    """Dias entre amanha e o fim da fila com menos Shorts que horarios:
    [(date, [horarios livres])]."""
    rows = core.load_manifest() if rows is None else rows
    occ = _occupancy(rows, {})
    pend = [d for d, o in occ.items()] or [date.today()]
    end = end or max(pend)
    d = start or (date.today() + timedelta(days=1))
    grade = slots(cfg)
    out = []
    while d <= end:
        o = occ.get(d, {"times": set(), "count": 0})
        livres = [t for t in grade[d.weekday()] if t not in o["times"]]
        if o["count"] < len(grade[d.weekday()]) and livres:
            out.append((d, livres))
        d += timedelta(days=1)
    return out
