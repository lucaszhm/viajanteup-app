# -*- coding: utf-8 -*-
"""Shorts -> Reels no Facebook e no Instagram.

Cada Short que sobe para o YouTube ganha uma linha aqui (queue_reels.csv),
com o go-live do YouTube:

  * Facebook: AGENDADO pela Meta para o go-live quando ainda da (a Meta pede
    10+ min de antecedencia). Como o Short sobe so `lead_minutes` (15) antes,
    quase sempre nao da - ai ele espera e publica logo depois do go-live,
    igual ao Instagram, em vez de sair antes do YouTube.
  * Instagram: a API nao agenda, entao publica na primeira rodada depois do
    go-live (schedule_next_run arma uma rodada para isso).

Tudo aqui e opcional e isolado: desligado (`meta_reels_enabled` falso) ou sem
conta conectada, nada roda; e uma falha aqui nunca derruba o YouTube - quem
chama envolve em try e so registra.
"""
import csv
import os
import re
import sys
import uuid
from datetime import datetime, timedelta

import meta_upload
from manifest_lock import FileLock, LockTimeout

# User data (config, tokens, queues, logs) lives in %APPDATA%\ViajanteUp.
from appdata import DATA_DIR as BASE_DIR  # noqa: E402
PATH = os.path.join(BASE_DIR, "queue_reels.csv")

FIELDS = ["job_id", "source_path", "display_name", "caption", "go_live",
          "youtube_id", "fb_status", "fb_id", "ig_status", "ig_id", "tries", "note",
          "last_try"]
MAX_TRIES = 6
# Instagram: minutos de espera antes de cada rodada, pelo n de tentativas ja
# falhas (a 1a e no go-live; as outras contam da ultima falha, "last_try").
# As recusas vem em ondas do lado da Meta (13/11: 4 rodadas em 30 min falharam
# todas); espalhar ao longo do dia da mais chance. Cada rodada ja tenta ate 8
# vezes (meta_upload.IG_LADDER).
IG_RETRY_AFTER_MIN = (0, 20, 60, 180, 360, 720)


def ig_retry_at(r):
    """Quando o Instagram desta linha pode ser tentado (None sem go-live)."""
    g = _go_live(r)
    if not g:
        return None
    t = min(int(r.get("tries") or 0), len(IG_RETRY_AFTER_MIN) - 1)
    base = g
    try:
        base = max(g, datetime.strptime(r.get("last_try") or "", "%Y-%m-%d %H:%M"))
    except ValueError:
        pass
    return base + timedelta(minutes=IG_RETRY_AFTER_MIN[t])
FB_MAX_S = 90
BOILERPLATE = re.compile(r"https?://|inscrev|deixa(r)? o like|redes sociais|edi[cç][aã]o:"
                         r"|aqui no canal|youtube|#shorts|c[oó]digo [A-Z]", re.I)


def enabled(cfg):
    return bool(cfg.get("meta_reels_enabled")) and meta_upload.is_connected(cfg)


def load():
    if not os.path.exists(PATH):
        return []
    with open(PATH, "r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        for k in FIELDS:
            r.setdefault(k, "")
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


def build_caption(cfg, title, description, tags):
    """Titulo + o paragrafo do video + hashtags das tags.

    O bloco de links do canal (default_description) fica de fora: no
    Instagram link em legenda nao e clicavel, e repetir ele em todo Reel so
    empurra o texto que importa para o "mais".
    """
    cta = (cfg.get("default_description") or "").strip()
    body = (description or "").strip()
    if cta and body.endswith(cta):
        body = body[:-len(cta)].strip()
    # Os Shorts antigos tem o bloco de CTA de uma versao anterior, que nao bate
    # com o default_description de hoje. Paragrafo com link ou papo de YouTube
    # sai inteiro.
    body = "\n\n".join(p for p in re.split(r"\n\s*\n", body)
                       if p.strip() and not BOILERPLATE.search(p))
    tags = [t.strip() for t in re.split(r"[;,]", tags or "") if t.strip()]
    # Instagram passou a limitar a 5 hashtags por post (dez/2025).
    tags = [t for t in tags if t.lower() != "shorts"][:int(cfg.get("meta_max_hashtags", 5))]
    title = re.sub(r"\s*#\w+", "", title or "").strip()
    seen, hashtags = set(), []
    for t in tags:
        h = "#" + re.sub(r"\s+", "", t)
        if h.lower() not in seen:
            seen.add(h.lower())
            hashtags.append(h)
    return "\n\n".join(x for x in (title, body, " ".join(hashtags)) if x)


def add(cfg, source_path, title, description, tags, go_live, youtube_id="",
        display_name=""):
    """Uma linha nova. Devolve False se esse Short ja virou (ou vai virar) Reel.

    Um Short reciclado pela Library sobe de novo no YouTube com o MESMO
    display_name; no Instagram e no Facebook ele sairia duplicado.
    """
    rows = load()
    name = display_name or os.path.basename(source_path)
    if any(r.get("display_name") == name for r in rows):
        return False
    rows.append({
        "job_id": uuid.uuid4().hex, "source_path": source_path,
        "display_name": name,
        "caption": build_caption(cfg, title, description, tags),
        "go_live": go_live.strftime("%Y-%m-%d %H:%M") if go_live else "",
        "youtube_id": youtube_id,
        "fb_status": "pending" if cfg.get("meta_reels_facebook", True) else "skip",
        "ig_status": "pending" if cfg.get("meta_reels_instagram", True) else "skip",
        "fb_id": "", "ig_id": "", "tries": "0", "note": "",
    })
    # Reels de Pagina pela API: 3 a 90 s. Mais longo, so o Instagram (ate 15 min).
    if rows[-1]["fb_status"] == "pending" and meta_upload.video_seconds(source_path) > FB_MAX_S:
        rows[-1]["fb_status"] = "skip"
        rows[-1]["note"] = "Longer than %d s: Facebook Reels limit." % FB_MAX_S
    save(rows)
    return True


def add_backlog(cfg, manifest_rows, stats, start, slot="20:00", per_day=1,
                posted_dir=None):
    """Shorts JA publicados no YouTube -> Reels, para encher a Pagina nova.

    Ordem: mais vistos primeiro (a primeira impressao da Pagina e o melhor do
    canal). Um por dia num horario proprio, fora dos slots da fila do YouTube.
    Pula o que ja esta aqui, arquivo que sumiu e titulo que e so um numero.
    Devolve quantos entraram.
    """
    posted_dir = posted_dir or os.path.join(BASE_DIR, "posted")
    have = {r.get("youtube_id") for r in load()}
    cands = []
    for r in manifest_rows:
        if r.get("status") != "posted" or r.get("video_id") in have:
            continue
        path = os.path.join(posted_dir, r.get("posted_file") or "_")
        if not os.path.exists(path) or re.fullmatch(r"\s*\d*\s*", r.get("title", "")):
            continue
        views = (stats.get(r["video_id"]) or {}).get("views", 0)
        cands.append((views, r, path))
    cands.sort(key=lambda x: -x[0])
    day, n = start, 0
    hh, mm = (int(x) for x in slot.split(":"))
    for i, (_v, r, path) in enumerate(cands):
        when = (day + timedelta(days=i // per_day)).replace(hour=hh, minute=mm,
                                                           second=0, microsecond=0)
        add(cfg, path, r["title"], r.get("description", ""), r.get("tags", ""), when,
            youtube_id=r["video_id"], display_name=r.get("display_name", ""))
        n += 1
    return n


def _go_live(r):
    try:
        return datetime.strptime(r.get("go_live", ""), "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def ig_due_times(rows=None):
    """Horarios em que os Reels precisam de uma rodada (go-live + 1 min).

    O nome ficou do tempo em que so o Instagram esperava o go-live; hoje o
    Facebook tambem espera quando nao deu para agendar.
    """
    out = []
    for r in (load() if rows is None else rows):
        if int(r.get("tries") or 0) >= MAX_TRIES:
            continue
        g = _go_live(r)
        if not g:
            continue
        if r.get("fb_status") == "pending":
            out.append(g + timedelta(minutes=1))
        if r.get("ig_status") == "pending":
            out.append(ig_retry_at(r) + timedelta(minutes=1))
    return out


def run_due(cfg, now=None, log=print, notify=None):
    """Publica o que ja pode sair. Facebook: agenda se ainda da, senao no go-live.

    A GUI ("Post due now") e a rodada de fundo podem rodar isto ao mesmo tempo, e
    publicar no Instagram leva minutos - sem o lock, os dois pegariam a mesma
    linha "pending" e o Reel sairia duas vezes. Quem chega depois so desiste.
    Cada resultado e gravado na hora (e nao no fim): se o processo cair no
    meio, o que ja foi publicado nao volta a "pending".
    """
    if not enabled(cfg):
        return
    try:
        lock = FileLock(PATH + ".run", timeout=0.5, stale=1800)
        lock.acquire()
    except LockTimeout:
        log("Reels: another run is already posting; skipping.")
        return
    try:
        _run_due(cfg, now or datetime.now(), log, notify)
    finally:
        lock.release()


def _run_due(cfg, now, log, notify):
    for r in load():
        g = _go_live(r)
        tries = int(r.get("tries") or 0)
        if tries >= MAX_TRIES:
            continue
        for net in ("fb", "ig"):
            if r.get(net + "_status") != "pending":
                continue
            if net == "ig" and g and ig_retry_at(r) > now:
                continue                       # Instagram: espera o horario (e o intervalo)
            if net == "fb":
                win = meta_upload.schedule_window(g, now)
                if win == "too_far":
                    continue                   # Meta so agenda ~29 dias a frente
                if win == "too_soon" and g and g > now:
                    continue                   # tarde para agendar: sai no go-live
            try:
                if net == "fb":
                    vid = meta_upload.upload_fb_reel(
                        cfg, r["source_path"], r["caption"], publish_at=g, log=log)
                else:
                    vid = meta_upload.publish_ig_reel(
                        cfg, r["source_path"], r["caption"], log=log)
                update(r["job_id"], {net + "_id": vid, net + "_status": "done", "note": ""})
            except Exception as e:
                tries += 1
                update(r["job_id"], {"tries": str(tries),
                                     "last_try": datetime.now().strftime("%Y-%m-%d %H:%M"),
                                     "note": ("%s: %s" % (net, e))[:300]})
                log("Reels (%s) failed for %s: %s" % (net, r["display_name"], e))
                if notify and tries >= MAX_TRIES:
                    notify("⚠️ %s Reel gave up after %d tries: %s"
                           % ("Facebook" if net == "fb" else "Instagram",
                              MAX_TRIES, r["display_name"]))
                if tries >= MAX_TRIES:
                    break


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


def retry(job_ids):
    """Zera as tentativas e devolve para 'pending' o que falhou de vez."""
    ids, rows = set(job_ids), load()
    for r in rows:
        if r["job_id"] in ids:
            r["tries"], r["note"], r["last_try"] = "0", "", ""
            for net in ("fb", "ig"):
                if r.get(net + "_status") == "failed":
                    r[net + "_status"] = "pending"
    save(rows)
