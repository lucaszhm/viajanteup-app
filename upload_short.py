#!/usr/bin/env python3
"""
Uploads ONE short from the queue folder to YouTube, publishes it, and moves the
file to the posted folder so it is never uploaded twice.

Designed to be run once per day by Windows Task Scheduler.

Setup: see README.md
"""

import csv
import json
import os
import re
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone

# The Windows Task Scheduler task that runs the uploads. Its own name, so it
# never touches any other task on the PC.
TASK_NAME = "ViajanteUp - scheduled uploads"
# Hide the PowerShell window when we (re)arm the scheduler from the GUI exe.
_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

import google.oauth2.credentials
import google_auth_oauthlib.flow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

import atomic
import errorlog
import manifest_lock
import localization_sync
import long_upload
import reels_queue

# --- paths (everything is relative to this script's folder) -------------------
# When packaged as an .exe (PyInstaller), files live next to the executable,
# not in the temp extraction dir, so use the exe's folder in that case.
# User data (config, tokens, queues, logs) lives in %APPDATA%\ViajanteUp.
from appdata import DATA_DIR as BASE_DIR  # noqa: E402
import appdata  # noqa: E402

CONFIG_PATH = appdata.CONFIG_PATH
TOKEN_PATH = os.path.join(BASE_DIR, "token.json")
LOG_DIR = appdata.LOG_DIR


def client_secret_path():
    """The Google OAuth client of the app.

    A copy in %APPDATA%\\ViajanteUp wins (lets a developer use their own Google
    Cloud project); otherwise the one shipped next to the program is used.
    None if there is neither.
    """
    for base in (BASE_DIR, appdata.APP_DIR):
        p = os.path.join(base, "client_secret.json")
        if os.path.exists(p):
            return p
    return None


CLIENT_SECRET_PATH = os.path.join(BASE_DIR, "client_secret.json")

# youtube.upload = upload videos; youtube.force-ssl = also post comments.
SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]


def log(msg):
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    # In a windowed .exe there is no console (sys.stdout is None); and a console
    # may be cp1252, which chokes on emoji. Never let logging crash a run.
    if sys.stdout is not None:
        try:
            print(line)
        except (UnicodeEncodeError, OSError):
            enc = getattr(sys.stdout, "encoding", None) or "ascii"
            try:
                print(line.encode(enc, "replace").decode(enc, "replace"))
            except Exception:
                pass
    os.makedirs(LOG_DIR, exist_ok=True)
    with open(os.path.join(LOG_DIR, "upload.log"), "a", encoding="utf-8") as f:
        f.write(line + "\n")


# ============================================================================
# Manifest (queue_data.csv) — maps a local file to a custom YouTube title and
# a target publish date. This is the source of truth for what posts and when.
# ============================================================================
MANIFEST_PATH = os.path.join(BASE_DIR, "queue_data.csv")
STATS_PATH = os.path.join(BASE_DIR, "stats.csv")
LOC_SYNC_PATH = os.path.join(BASE_DIR, "logs", "localization-sync.json")
STATS_FIELDS = ["video_id", "checked_at", "views", "likes", "comments", "title"]
MANIFEST_FIELDS = [
    "job_id",         # unique id (UUID) — the REAL primary key, never recycled
    "filename",       # the actual file stored in the queue folder (unique on disk)
    "display_name",   # the original name you gave it (e.g. '1.mp4') — for display
    "title",          # custom YouTube title (independent of the filename)
    "scheduled_date", # YYYY-MM-DD: the day it should go live
    "scheduled_time", # HH:MM local time; '' -> post immediately (no publishAt)
    "privacy",        # public/unlisted/private ('' -> config default)
    "description",    # custom description; '' -> config template (may be empty)
    "tags",           # optional; separated by ';'
    "pinned_comment", # optional; auto-posted as a comment after publishing
    "status",         # 'pending' or 'posted'
    "video_id",       # filled in after a successful upload
    "posted_at",      # timestamp of the successful upload
    "comment_posted", # 'yes' once the pinned comment has been posted (deferred
                      # until the video is public for scheduled uploads)
    "posted_file",    # basename of the file in the posted/ folder (for recycling)
]


def natural_key(s):
    """Sort key so '1,2,...,9,10,11' order naturally (not '1,10,11,2')."""
    return [int(t) if t.isdigit() else t.lower()
            for t in re.split(r"(\d+)", s or "")]


def local_to_utc_iso(date_str, time_str):
    """'2026-07-10' + '14:00' (local) -> ('2026-07-10T17:00:00Z', aware_local)."""
    naive = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
    aware_local = naive.astimezone()               # interpret as machine local tz
    utc = aware_local.astimezone(timezone.utc)
    return utc.strftime("%Y-%m-%dT%H:%M:%SZ"), aware_local


def load_manifest():
    """Return the manifest as a list of dict rows (empty list if none)."""
    if not os.path.exists(MANIFEST_PATH):
        return []
    with open(MANIFEST_PATH, "r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    # Normalise: make sure every expected key exists, and backfill the newer
    # job_id / display_name fields for any older rows (in memory).
    for r in rows:
        for k in MANIFEST_FIELDS:
            r.setdefault(k, "")
        if not r.get("job_id"):
            r["job_id"] = uuid.uuid4().hex
        if not r.get("display_name"):
            r["display_name"] = r.get("filename", "")
    return rows


# Campos que o PROCESSO DE FUNDO escreve. A GUI nunca os edita - ela mexe em
# titulo, data, descricao. Como os dois lados tocam conjuntos disjuntos, dá
# para salvar sem perder o trabalho do outro: ver _merge_background_fields().
BACKGROUND_FIELDS = ("status", "video_id", "posted_at", "comment_posted",
                     "posted_file")


def _merge_background_fields(rows):
    """Preserva o que o uploader gravou enquanto a GUI estava com o arquivo.

    Cenario real: a GUI le o manifesto, voce passa dez minutos editando, e
    nesse meio tempo a rodada de fundo publica um video e marca status=posted. Sem
    isto, salvar pela GUI apagaria essa marca e o video seria reenviado.
    """
    if not os.path.exists(MANIFEST_PATH):
        return rows
    try:
        with open(MANIFEST_PATH, "r", encoding="utf-8-sig", newline="") as f:
            disco = {r.get("job_id"): r for r in csv.DictReader(f)}
    except Exception:
        return rows
    for r in rows:
        atual = disco.get(r.get("job_id"))
        if not atual:
            continue
        # Se o disco diz 'posted' e a memoria nao, o disco e mais novo.
        if atual.get("status") == "posted" and r.get("status") != "posted":
            for campo in BACKGROUND_FIELDS:
                if atual.get(campo):
                    r[campo] = atual[campo]
    return rows


def save_manifest(rows, merge=True):
    """Grava o manifesto sob lock, preservando o que o fundo escreveu.

    merge=False so para quem ja esta dentro de manifest_transaction(), que leu
    o arquivo com o lock na mao e portanto nao tem o que reconciliar.
    """
    if merge:
        with manifest_lock.FileLock(MANIFEST_PATH):
            rows = _merge_background_fields(rows)
            return _write_manifest(rows)
    return _write_manifest(rows)


def manifest_transaction():
    """with manifest_transaction() as rows: ... - le e grava sob o mesmo lock.

    Use sempre que for ler-alterar-gravar. Sem isto, dois processos leem a
    mesma versao, alteram coisas diferentes, e o ultimo a gravar apaga o
    trabalho do primeiro.
    """
    class _Tx(object):
        def __enter__(self):
            self.lock = manifest_lock.FileLock(MANIFEST_PATH).acquire()
            self.rows = load_manifest()
            return self.rows

        def __exit__(self, exc_type, *_):
            try:
                if exc_type is None:
                    _write_manifest(self.rows)
            finally:
                self.lock.release()
            return False
    return _Tx()


def _write_manifest(rows):
    # Escrita atomica: grava o .tmp inteiro, forca para o disco e so entao
    # troca. Uma queda de energia no meio so deixa o .tmp descartavel.
    tmp = MANIFEST_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in MANIFEST_FIELDS})
        f.flush()
        os.fsync(f.fileno())
    # Uma copia por dia da fila como estava ANTES da primeira gravacao do dia
    # (logs/auto-backup, 14 dias). Protege de erro de logica, nao so de queda.
    atomic.daily_backup(MANIFEST_PATH, os.path.join(BASE_DIR, "logs", "auto-backup"))
    atomic.replace(tmp, MANIFEST_PATH)


def manifest_add(filename, title, scheduled_date, scheduled_time="",
                 privacy="", description="", tags="", display_name="", job_id="",
                 pinned_comment=""):
    novo = {
        "job_id": job_id or uuid.uuid4().hex,
        "filename": filename,
        "display_name": display_name or filename,
        "title": title,
        "scheduled_date": scheduled_date,
        "scheduled_time": scheduled_time,
        "privacy": privacy,
        "description": description,
        "tags": tags,
        "pinned_comment": pinned_comment,
        "status": "pending",
        "video_id": "",
        "posted_at": "",
        "comment_posted": "",
        "posted_file": "",
    }
    with manifest_transaction() as rows:
        rows.append(novo)
        return rows


def manifest_update(job_id, updates):
    """Aplica mudancas a uma linha (casada por job_id), sob lock."""
    with manifest_transaction() as rows:
        for r in rows:
            if r["job_id"] == job_id:
                r.update(updates)
                break


def best_time_for_date(cfg, date_str):
    """The configured audience-peak go-live time (HH:MM) for the weekday of
    `date_str` (YYYY-MM-DD). Falls back to default_time if not enabled/unset.
    best_times is a list of 7 'HH:MM' strings indexed Monday(0)..Sunday(6)."""
    fallback = cfg.get("default_time", "")
    if not cfg.get("best_time_enabled"):
        return fallback
    times = cfg.get("best_times") or []
    if len(times) != 7:
        return fallback
    try:
        wd = datetime.strptime(date_str, "%Y-%m-%d").weekday()
    except (ValueError, TypeError):
        return fallback
    return times[wd] or fallback


def row_datetime(cfg, row):
    """The local go-live datetime for a row (date + time, or fallback time).
    Returns an aware datetime, or None if the row has no/invalid date."""
    date_str = row.get("scheduled_date", "")
    if not date_str:
        return None
    time_str = row.get("scheduled_time", "") or cfg.get("fallback_time", "09:00")
    try:
        return datetime.strptime(f"{date_str} {time_str}",
                                 "%Y-%m-%d %H:%M").astimezone()
    except ValueError:
        return None


def pending_rows(rows=None):
    rows = rows if rows is not None else load_manifest()
    return [r for r in rows if r.get("status", "") != "posted"]


def next_pending(cfg, rows=None):
    """(datetime, row) of the earliest-scheduled still-pending video, or
    (None, None) if there are none."""
    dated = [(row_datetime(cfg, r), r) for r in pending_rows(rows)]
    dated = [(d, r) for d, r in dated if d is not None]
    dated.sort(key=lambda x: x[0])
    return dated[0] if dated else (None, None)


def manifest_due(rows=None, today=None):
    """The single row that should upload now: the earliest still-pending row
    whose scheduled_date is today or earlier (so a missed day catches up).
    Returns None if nothing is due. (Used by the GUI's 'DUE NOW' label.)
    """
    if rows is None:
        rows = load_manifest()
    if today is None:
        today = datetime.now().strftime("%Y-%m-%d")
    due = [r for r in rows
           if r.get("status", "") != "posted"
           and r.get("scheduled_date", "")
           and r["scheduled_date"] <= today]
    due.sort(key=lambda r: r["scheduled_date"])
    return due[0] if due else None


def _parse_date(s):
    try:
        return datetime.strptime(s, "%Y-%m-%d")
    except (ValueError, TypeError):
        return None


def next_free_date(cfg, rows=None):
    """The date a newly added video should get: the day after the last
    scheduled video, but never earlier than today + start_offset_days.

    Antes era so 'ultimo + 1 dia'. Depois de uns dias sem postar isso caia no
    passado, e um video com data no passado sobe na hora, publico.
    """
    rows = rows if rows is not None else load_manifest()
    earliest = (datetime.now() + timedelta(
        days=int(cfg.get("start_offset_days", 1)))).replace(
        hour=0, minute=0, second=0, microsecond=0)
    dates = [d for d in (_parse_date(r.get("scheduled_date")) for r in rows) if d]
    if not dates:
        return earliest
    return max(max(dates) + timedelta(days=1), earliest)


def slide_overdue(cfg, now=None):
    """Move pending videos whose DATE has already passed onto the next free
    days, instead of publishing them all at once.

    A video that is only late by some hours today (PC was off at 17:15, on at
    19:00) is still posted - that is a normal catch-up. A video from a previous
    day is not: posting it now would be a surprise. Each one goes to the first
    day from today on that has no other pending video and whose go-live time
    is still ahead. Returns a list of (display_name, old_date, new_date).
    """
    now = now or datetime.now().astimezone()
    lead = int(cfg.get("lead_minutes", 15))
    today = now.replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
    moved = []
    with manifest_transaction() as rows:
        pending = [r for r in rows if r.get("status", "") != "posted"]
        overdue = [r for r in pending
                   if (_parse_date(r.get("scheduled_date")) or today) < today]
        if not overdue:
            return moved
        overdue.sort(key=lambda r: row_datetime(cfg, r) or now)
        taken = {_parse_date(r.get("scheduled_date")).date() for r in pending
                 if r not in overdue and _parse_date(r.get("scheduled_date"))}
        day = today
        for r in overdue:
            while True:
                dstr = day.strftime("%Y-%m-%d")
                tm = (best_time_for_date(cfg, dstr) or r.get("scheduled_time")
                      or cfg.get("fallback_time", "09:00"))
                try:
                    go_live = datetime.strptime(
                        f"{dstr} {tm}", "%Y-%m-%d %H:%M").astimezone()
                except ValueError:
                    go_live = None
                ahead = go_live is not None and go_live > now + timedelta(minutes=lead)
                if day.date() not in taken and ahead:
                    break
                day += timedelta(days=1)
            moved.append((r.get("display_name") or r.get("filename", "video"),
                          r.get("scheduled_date", ""), dstr))
            r["scheduled_date"] = dstr
            r["scheduled_time"] = tm
            taken.add(day.date())
    return moved


def manifest_mark_posted(job_id, video_id):
    with manifest_transaction() as rows:
        for r in rows:
            if r["job_id"] == job_id and r.get("status") != "posted":
                r["status"] = "posted"
                r["video_id"] = video_id
                r["posted_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                break


def manifest_mark_comment_posted(job_id):
    with manifest_transaction() as rows:
        for r in rows:
            if r["job_id"] == job_id:
                r["comment_posted"] = "yes"
                break


def pending_comment_rows(rows=None):
    """Posted videos that carry a pinned comment we haven't posted yet."""
    rows = rows if rows is not None else load_manifest()
    return [r for r in rows
            if r.get("status") == "posted"
            and (r.get("pinned_comment") or "").strip()
            and r.get("video_id")
            and r.get("comment_posted", "") != "yes"]


def overrides_from_row(cfg, row, now=None):
    """Turn a manifest row into the overrides dict build_metadata expects.

    If the row's go-live datetime is still in the future, we use native YouTube
    scheduling (upload private + publishAt). If it has already passed (e.g. a
    caught-up/missed run), we fall back to the row's own privacy and post
    immediately, since YouTube rejects a publishAt in the past.
    """
    ov = {}
    if row.get("title"):
        ov["title"] = row["title"]
    # Description is independent of the title — pass it through verbatim.
    ov["description"] = row.get("description", "")
    if row.get("tags"):
        ov["tags"] = [t.strip() for t in row["tags"].split(";") if t.strip()]
    if row.get("privacy"):
        ov["privacy"] = row["privacy"]

    dt = row_datetime(cfg, row)
    if dt is not None:
        now = now or datetime.now().astimezone()
        if dt > now:
            ov["privacy"] = "scheduled"          # -> private + publishAt
            ov["publish_at"] = dt.astimezone(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ")
    return ov


# A new user starts from these. Nothing personal: no channel text, links or
# folders of anybody's. Missing keys in an older config.json are filled from
# here on load (the file itself is only rewritten when the user saves).
DEFAULT_CONFIG = {
    "language": "",                 # 'pt' / 'en'; '' -> asked on first run
    "first_run_done": False,
    "queue_folder": "",             # '' -> appdata.default_queue_dir()
    "posted_folder": "",            # '' -> appdata.default_posted_dir()
    "default_privacy": "private",
    "manifest_default_privacy": "public",
    "start_offset_days": 1,
    "default_time": "",
    "default_interval_days": 1,
    "lead_minutes": 15,
    "fallback_time": "09:00",
    "retry_minutes": 60,
    "comment_delay_minutes": 2,
    "comment_retry_minutes": 5,
    "discord_webhook": "",
    "notify_on_success": True,
    "notify_on_failure": True,
    "default_comment": "",
    "category_id": "22",
    "made_for_kids": False,
    "ai_provider": "gemini",
    "ai_api_key": "",
    "ai_model": "gemini-flash-lite-latest",
    "ai_language": "",
    "ai_channel_context": "",
    "dud_min_age_days": 7,
    "dud_view_threshold": 300,
    "best_time_enabled": False,
    "best_times": ["18:00"] * 7,
    "default_tags": ["shorts"],
    "default_description": "",
    "description_template": "",
    "title_from_filename": True,
    "strip_order_prefix": True,
    "video_extensions": [".mp4", ".mov", ".m4v", ".webm"],
    "localization_sync_enabled": False,
    "localization_languages": [],
    "localization_source_language": "",
    "localization_lookback_days": 21,
    "localization_fill_missing": True,
    "long_default_description": "",
    "meta_reels_enabled": False,
    "ui_theme": "light",
}


def load_config():
    """config.json from %APPDATA%\\ViajanteUp, completed with DEFAULT_CONFIG.

    No file yet (a brand-new user) is not an error: the defaults come back and
    first_run_done=False makes the window open the welcome screen.
    """
    import copy
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg.update(json.load(f))
    return cfg


def queue_dir(cfg):
    """Absolute queue folder (videos waiting to go out)."""
    p = (cfg or {}).get("queue_folder") or appdata.default_queue_dir()
    return p if os.path.isabs(p) else os.path.join(appdata.default_video_root(), p)


def posted_dir(cfg):
    """Absolute folder where published videos are moved to."""
    p = (cfg or {}).get("posted_folder") or appdata.default_posted_dir()
    return p if os.path.isabs(p) else os.path.join(appdata.default_video_root(), p)


def save_config(cfg):
    os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, CONFIG_PATH)


def get_authenticated_service():
    """Load saved credentials, refreshing or running the OAuth flow if needed."""
    creds = None
    if os.path.exists(TOKEN_PATH):
        creds = google.oauth2.credentials.Credentials.from_authorized_user_file(
            TOKEN_PATH, SCOPES
        )

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception as e:
                # Token revogado ou expirado de vez. Antes isto derrubava a
                # execucao agendada em silencio e o usuario so descobria ao
                # notar que havia parado de postar.
                log("ERROR: could not refresh the YouTube token: %s" % e)
                try:
                    notify(load_config(),
                           "\u26a0\ufe0f YouTube token expired. Open the app "
                           "and use Settings > Re-authorize.")
                except Exception:
                    pass
                if not sys.stdin or not sys.stdin.isatty():
                    # Sem ninguem para ver o navegador abrir: falha explicita.
                    raise RuntimeError(
                        "YouTube token expired and cannot be refreshed "
                        "unattended. Re-authorize in the app.")
                creds = None
        if not creds or not creds.valid:
            if "--run" in sys.argv:
                # Background pass: nobody is there to sign in, and a browser
                # popping up on its own would look like malware.
                raise RuntimeError(
                    "YouTube is not connected. Open ViajanteUp > Settings > "
                    "Accounts and connect it.")
            secret = client_secret_path()
            if not secret:
                log("ERROR: client_secret.json not found (YouTube app "
                    "credentials). See README.md.")
                raise RuntimeError(
                    "This copy of ViajanteUp has no YouTube app credentials "
                    "(client_secret.json). See README.md.")
            flow = google_auth_oauthlib.flow.InstalledAppFlow.from_client_secrets_file(
                secret, SCOPES
            )
            # Opens a browser the first time only; token is cached afterwards.
            creds = flow.run_local_server(port=0)
        # Atomico: um token.json cortado pela metade para TODOS os envios
        # agendados ate alguem reautorizar na mao.
        atomic.write_text(TOKEN_PATH, creds.to_json())

    return build("youtube", "v3", credentials=creds)


def fetch_channel_title(youtube):
    """Name of the channel the token belongs to ('' if it cannot be read)."""
    try:
        r = youtube.channels().list(part="snippet", mine=True).execute()
        items = r.get("items") or []
        return items[0]["snippet"]["title"] if items else ""
    except Exception as e:
        log("(could not read the channel name: %s)" % e)
        return ""


def pick_next_video(cfg):
    """Return the next video file to upload: alphabetical order by filename.
    Prefix files with a number or date (e.g. '01 - Title.mp4') to control order.
    """
    qdir = queue_dir(cfg)
    if not os.path.isdir(qdir):
        return None
    exts = tuple(e.lower() for e in cfg["video_extensions"])
    files = [
        f for f in os.listdir(qdir)
        if f.lower().endswith(exts) and os.path.isfile(os.path.join(qdir, f))
    ]
    if not files:
        return None
    files.sort(key=str.lower)
    return os.path.join(qdir, files[0])


def default_title(cfg, filepath):
    """The title we'd use for a file, derived from its name."""
    title = os.path.splitext(os.path.basename(filepath))[0].strip()
    # A title can optionally carry a description after a "|||" separator.
    if "|||" in title:
        title = title.split("|||", 1)[0].strip()
    # Strip a leading ordering prefix used only to control upload order,
    # e.g. "01 - ", "02. ", "2026-07-04 - ". Keeps it out of the public title.
    if cfg.get("strip_order_prefix", True):
        title = re.sub(r"^\s*[\d\-]+\s*[-._)]\s+", "", title).strip() or title
    return title[:100]  # YouTube hard limit: titles must be <= 100 chars.


def default_description(cfg, filepath, title):
    """The description we'd use, honoring an inline '|||' override if present."""
    stem = os.path.splitext(os.path.basename(filepath))[0]
    if "|||" in stem:
        return stem.split("|||", 1)[1].strip()
    return cfg["description_template"].format(title=title)


def build_status(cfg, privacy=None, publish_at=None):
    """Assemble the 'status' block, handling scheduled publishing.

    - privacy: 'public' | 'unlisted' | 'private' | 'scheduled' (or None -> config)
    - publish_at: ISO 8601 UTC string (e.g. '2026-07-04T15:00:00Z'). Required
      when privacy is 'scheduled'. YouTube requires privacyStatus 'private'
      alongside publishAt; it flips the video to Public at that time.
    """
    privacy = (privacy or cfg.get("default_privacy", "private")).lower()
    status = {"selfDeclaredMadeForKids": bool(cfg.get("made_for_kids", False))}

    if privacy == "scheduled" or publish_at:
        if not publish_at:
            raise ValueError("Scheduled privacy requires a publish date/time.")
        status["privacyStatus"] = "private"
        status["publishAt"] = publish_at
    else:
        status["privacyStatus"] = privacy
    return status


def build_metadata(cfg, filepath, overrides=None):
    """Build the full insert body. `overrides` (from the GUI) may set:
    title, description, tags (list), privacy, publish_at.
    """
    overrides = overrides or {}
    title = overrides.get("title") or default_title(cfg, filepath)
    title = title[:100]
    description = overrides.get("description")
    if description is None:
        description = default_description(cfg, filepath, title)
    tags = overrides.get("tags")
    if tags is None:
        tags = cfg.get("default_tags", [])

    return {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": str(cfg.get("category_id", "19")),
        },
        "status": build_status(
            cfg,
            privacy=overrides.get("privacy"),
            publish_at=overrides.get("publish_at"),
        ),
    }


def upload(youtube, filepath, body):
    media = MediaFileUpload(filepath, chunksize=-1, resumable=True)
    request = youtube.videos().insert(
        part="snippet,status", body=body, media_body=media
    )

    response = None
    retries = 0
    while response is None:
        try:
            _, response = request.next_chunk()
        except HttpError as e:
            if e.resp.status in (500, 502, 503, 504) and retries < 5:
                retries += 1
                wait = 2 ** retries
                log(f"Transient error {e.resp.status}; retrying in {wait}s")
                time.sleep(wait)
            else:
                raise
    return response


def move_to_posted(cfg, filepath, dest_basename=None):
    pdir = posted_dir(cfg)
    os.makedirs(pdir, exist_ok=True)
    dest = os.path.join(pdir, dest_basename or os.path.basename(filepath))
    # Avoid clobbering if a same-named file was posted before.
    if os.path.exists(dest):
        stamp = datetime.now().strftime("%H%M%S")
        root, ext = os.path.splitext(dest)
        dest = f"{root} ({stamp}){ext}"
    # O arquivo pode estar aberto por um instante (miniatura do app, player,
    # antivirus): no Windows isso da PermissionError. Tenta por ~10 s.
    for i in range(8):
        try:
            os.rename(filepath, dest)
            break
        except PermissionError:
            if i == 7:
                raise
            time.sleep(0.5 + 0.25 * i)
    return dest


def _my_channel_id(youtube):
    """The authenticated channel's id (cached on the youtube object)."""
    cached = getattr(youtube, "_mine_channel_id", None)
    if cached is not None:
        return cached
    cid = ""
    try:
        resp = youtube.channels().list(part="id", mine=True).execute()
        items = resp.get("items", [])
        if items:
            cid = items[0]["id"]
    except Exception as e:
        log(f"(could not resolve own channel id: {e})")
    try:
        youtube._mine_channel_id = cid
    except Exception:
        pass
    return cid


def channel_has_commented(youtube, video_id, text=""):
    """True if the authenticated channel already left a top-level comment on
    this video (by author id, or a comment whose text matches `text`).

    This makes comment-posting IDEMPOTENT: even if the manifest's
    `comment_posted` flag is ever lost (e.g. an older tool rewrites the CSV
    without that column), we won't post a second copy. Best-effort — on any
    API error it returns False (assume not commented) so a real comment can
    still go out."""
    mine = _my_channel_id(youtube)
    want = (text or "").strip()
    try:
        req = youtube.commentThreads().list(
            part="snippet", videoId=video_id,
            maxResults=100, textFormat="plainText")
        while req is not None:
            resp = req.execute()
            for item in resp.get("items", []):
                snip = item["snippet"]["topLevelComment"]["snippet"]
                author_id = (snip.get("authorChannelId") or {}).get("value", "")
                if mine and author_id == mine:
                    return True
                if want and snip.get("textOriginal", "").strip() == want:
                    return True
            req = youtube.commentThreads().list_next(req, resp)
    except Exception as e:
        log(f"(comment-dedup check failed for {video_id}: {e})")
        return False
    return False


def post_pinned_comment(youtube, video_id, text):
    """Post a top-level comment on the video as the channel owner — unless one
    is already there. Returns True if it posted, False if it detected an
    existing comment and skipped (protects against a lost `comment_posted`
    flag causing duplicates).
    NOTE: the YouTube API cannot *pin* a comment — pinning stays a manual,
    one-tap step in YouTube Studio / the app. This just posts it."""
    if channel_has_commented(youtube, video_id, text):
        log(f"Comment already on {video_id} — skipping to avoid a duplicate.")
        return False
    youtube.commentThreads().insert(
        part="snippet",
        body={"snippet": {
            "videoId": video_id,
            "topLevelComment": {"snippet": {"textOriginal": text}},
        }},
    ).execute()
    return True


def post_pending_comments(cfg):
    """Post any deferred pinned comments whose videos are now PUBLIC.

    Scheduled uploads go up private (publishAt) and only flip to public later,
    and YouTube rejects comments on a non-public video. So we defer the comment
    and, on subsequent runs (armed for just after each go-live), post it once the
    video is actually public. Best-effort: never raises."""
    pend = pending_comment_rows()
    if not pend:
        return
    try:
        youtube = get_authenticated_service()
    except Exception as e:
        log(f"(deferred-comment pass: could not authenticate: {e})")
        return
    for r in pend:
        vid = r["video_id"]
        display = r.get("display_name") or r.get("filename") or vid
        try:
            v = youtube.videos().list(part="status", id=vid).execute()
            items = v.get("items", [])
            if not items:
                log(f"(deferred comment: video {vid} for '{display}' not found)")
                continue
            if items[0]["status"].get("privacyStatus") != "public":
                log(f"Comment for '{display}' deferred — video not public yet.")
                continue
        except Exception as e:
            log(f"(deferred comment: could not check status of {vid}: {e})")
            continue
        try:
            post_pinned_comment(youtube, vid, r["pinned_comment"].strip())
            manifest_mark_comment_posted(r["job_id"])
            log(f"Posted deferred comment on '{display}' "
                f"(remember to pin it in Studio — no API to pin).")
        except Exception as e:
            log(f"Could not post deferred comment on '{display}': {e}")


def notify(cfg, text):
    """Best-effort push to a Discord webhook, if one is set. Never raises."""
    import json as _json
    import urllib.request as _url
    discord = cfg.get("discord_webhook", "").strip()
    if discord:
        try:
            req = _url.Request(
                discord, data=_json.dumps({"content": text}).encode("utf-8"),
                headers={"Content-Type": "application/json"})
            _url.urlopen(req, timeout=10)
        except Exception as e:
            log(f"(Discord notify failed: {e})")


def upload_row(cfg, row, dry_run=False):
    """Upload one manifest row: build metadata, upload, mark posted, move file,
    optionally post a comment, and send a success notification.
    Returns the created video id, or None on a dry run."""
    filename = row["filename"]
    display = row.get("display_name") or filename
    filepath = os.path.join(queue_dir(cfg), filename)
    if not os.path.exists(filepath):
        raise FileNotFoundError(
            f"'{display}' is in the manifest but its file is missing from the "
            f"queue folder.")

    overrides = overrides_from_row(cfg, row)
    body = build_metadata(cfg, filepath, overrides)
    sched = body["status"].get("publishAt")
    log(f"Due: {filename}  ->  {body['snippet']['title']!r}  "
        f"(privacy={body['status']['privacyStatus']}"
        f"{', publishAt=' + sched if sched else ''})")

    if dry_run:
        log("DRY RUN — nothing uploaded.")
        return None

    youtube = get_authenticated_service()
    response = upload(youtube, filepath, body)
    video_id = response.get("id")
    if not video_id:
        # No confirmed id => treat as failure; leave file in queue + pending.
        raise RuntimeError(f"Upload returned no video id: {response}")
    log(f"SUCCESS: https://youtu.be/{video_id}")

    # Mark posted FIRST (prevents any chance of a duplicate re-upload), then
    # move the file. If the move somehow fails, the upload still counts — the
    # file just stays as a harmless leftover in the queue folder.
    manifest_mark_posted(row["job_id"], video_id)
    try:
        stem, ext = os.path.splitext(display)
        dest_base = f"{stem}_uploaded_{datetime.now():%Y-%m-%d}{ext}"
        dest = move_to_posted(cfg, filepath, dest_base)
        manifest_update(row["job_id"], {"posted_file": os.path.basename(dest)})
        log(f"Marked posted and moved to: {dest}")
    except Exception as e:
        dest = filepath
        log(f"Uploaded OK but could not move file (left in queue): {e}")

    # Reels no Facebook/Instagram com o mesmo go-live. Opcional e isolado: uma
    # falha da Meta fica no log e nunca desfaz o que ja subiu no YouTube.
    try:
        # So o que fica PUBLICO no YouTube: agendado (private + publishAt) vira
        # publico no go-live; um Short unlisted/private nao pode virar Reel publico.
        st = body["status"]
        public = bool(st.get("publishAt")) or st.get("privacyStatus") == "public"
        if reels_queue.enabled(cfg) and public:
            if not reels_queue.add(cfg, dest, body["snippet"]["title"],
                                   body["snippet"].get("description", ""),
                                   row.get("tags", ""), row_datetime(cfg, row),
                                   youtube_id=video_id, display_name=display):
                log("Reels: this Short already went out as a Reel; not posting it again.")
            reels_queue.run_due(cfg, log=log, notify=lambda t: notify(cfg, t))
    except Exception as e:
        log(f"(Reels pass failed: {e})")
        errorlog.record("meta.reels", e, display)

    # Optional: auto-post the comment (pinning stays manual — no API for it).
    # A scheduled upload is still PRIVATE now (it flips public at publishAt), and
    # YouTube rejects comments on a non-public video. So only comment immediately
    # when the video is already public; otherwise defer it — a later run (armed
    # just after go-live) posts it via post_pending_comments().
    comment = (row.get("pinned_comment") or "").strip()
    scheduled = bool(body["status"].get("publishAt"))
    if comment:
        if scheduled:
            log("Comment deferred until the video goes public (scheduled upload).")
        else:
            try:
                post_pinned_comment(youtube, video_id, comment)
                manifest_mark_comment_posted(row["job_id"])
                log("Posted comment (remember to pin it in Studio — no API to pin).")
            except Exception as e:
                log(f"Could not post comment (re-authorize for comment permission?): {e}")

    # Optional: peace-of-mind push notification.
    if cfg.get("notify_on_success", True):
        title = body["snippet"]["title"]
        when = "agendado" if body["status"].get("publishAt") else "publicado"
        notify(cfg, f"✅ YouTube ({when}): {title}\nhttps://youtu.be/{video_id}")
    return video_id


# ============================================================================
# Event-driven scheduling: arm the Windows task to fire `lead_minutes` before
# the next video's go-live time. After each upload we re-arm for the one after.
# A daily fallback trigger self-heals if a one-time run is missed (PC was off).
# ============================================================================
def _set_task_triggers(run_ats, cfg):
    """Point the Windows task at one-time runs at each datetime in `run_ats`
    (local), plus a daily catch-up trigger. Returns True on success."""
    if not isinstance(run_ats, (list, tuple)):
        run_ats = [run_ats]
    if not ensure_task(cfg):
        return False
    # De-duplicate to the minute and keep chronological order.
    seen, uniq = set(), []
    for at in sorted(run_ats):
        key = at.strftime("%Y-%m-%d %H:%M")
        if key not in seen:
            seen.add(key)
            uniq.append(at)
    run_ats = uniq
    fb_h, fb_m = 9, 0
    try:
        fb_h, fb_m = (int(x) for x in cfg.get("fallback_time", "09:00").split(":"))
    except ValueError:
        pass
    once_lines = "".join(
        f"$t{i} = New-ScheduledTaskTrigger -Once -At (Get-Date -Year {at.year} "
        f"-Month {at.month} -Day {at.day} -Hour {at.hour} -Minute {at.minute} "
        f"-Second 0); "
        for i, at in enumerate(run_ats)
    )
    once_vars = ",".join(f"$t{i}" for i in range(len(run_ats)))
    once_vars = (once_vars + ",") if once_vars else ""
    ps = (
        f"{once_lines}"
        f"$fb = Get-Date -Hour {fb_h} -Minute {fb_m} -Second 0; "
        f"$daily = New-ScheduledTaskTrigger -Daily -At $fb; "
        f"Set-ScheduledTask -TaskName '{TASK_NAME}' -Trigger @({once_vars}$daily) | Out-Null"
    )
    try:
        r = subprocess.run(
            ["powershell", "-NonInteractive", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, creationflags=_NO_WINDOW,
            timeout=60)
        if r.returncode != 0:
            log(f"Could not arm scheduler: {r.stderr.strip()[:300]}")
            return False
        return True
    except Exception as e:
        log(f"Could not arm scheduler: {e}")
        return False


def schedule_next_run(cfg, min_delay_minutes=1):
    """Arm the task to fire `lead_minutes` before the next pending video.
    `min_delay_minutes` is the soonest we'll schedule when the video is already
    overdue — 1 for a normal catch-up, larger (retry_minutes) after a failure so
    we don't hammer the API every minute. Returns the armed datetime or None."""
    lead = int(cfg.get("lead_minutes", 15))
    now = datetime.now().astimezone()
    rows = load_manifest()
    run_ats = []

    # 1) Upload trigger: fire `lead` minutes before the next pending video.
    dt, row = next_pending(cfg, rows)
    if row is not None:
        run_at = dt - timedelta(minutes=lead)
        if run_at <= now:                  # already within the window / overdue
            run_at = now + timedelta(minutes=min_delay_minutes)
        run_ats.append(run_at)

    # 2) Comment triggers: for any posted video still awaiting its pinned
    # comment, fire shortly after it goes public so we can post the comment.
    buffer = int(cfg.get("comment_delay_minutes", 2))
    comment_retry = int(cfg.get("comment_retry_minutes", 5))
    n_comments = 0
    for r in pending_comment_rows(rows):
        cdt = row_datetime(cfg, r)
        cat = (cdt + timedelta(minutes=buffer)) if cdt else now
        if cat <= now:                     # already live (or unknown) -> retry soon
            cat = now + timedelta(minutes=comment_retry)
        run_ats.append(cat)
        n_comments += 1

    # 3) Reels: o Instagram nao agenda e o Facebook so agenda com 10+ min de
    # antecedencia (o Short sobe 15 antes), entao precisa de uma rodada logo depois
    # do go-live de cada Reel ainda nao publicado.
    try:
        if reels_queue.enabled(cfg):
            for at in reels_queue.ig_due_times():
                at = at.astimezone()
                if at <= now:
                    at = now + timedelta(minutes=comment_retry)
                run_ats.append(at)
    except Exception as e:
        log(f"(could not arm Instagram runs: {e})")

    if not run_ats:
        log("No pending videos — leaving daily fallback trigger in place.")
        return None

    if _set_task_triggers(run_ats, cfg):
        if row is not None:
            run_at = min(run_ats)
            log(f"Next auto-run armed for {run_at:%Y-%m-%d %H:%M} "
                f"(uploads {row['filename']} -> live {dt:%Y-%m-%d %H:%M}).")
        if n_comments:
            log(f"Deferred-comment run(s) armed for {n_comments} posted video(s).")
        return min(run_ats)
    return None


def _task_command():
    """(program, arguments) the Windows task runs, or None in development.

    One program for everything: the same windowed ViajanteUp.exe that opens
    the window runs the background pass with --run, so no console ever
    flashes on screen.
    """
    if getattr(sys, "frozen", False):
        return sys.executable, "--run"
    if os.environ.get("VIAJANTEUP_DEV_TASK"):
        # Development: pythonw + gui.py --run (opt-in, so tests never create
        # tasks by accident).
        pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        return (pyw if os.path.exists(pyw) else sys.executable,
                '"%s" --run' % os.path.join(appdata.APP_DIR, "gui.py"))
    return None


def task_exists():
    try:
        r = subprocess.run(["schtasks", "/Query", "/TN", TASK_NAME],
                           capture_output=True, text=True,
                           creationflags=_NO_WINDOW, timeout=30)
        return r.returncode == 0
    except Exception:
        return False


def ensure_task(cfg):
    """Create the uploads task if it does not exist yet. True if it exists.

    Runs as the current user, only when logged on (no password needed),
    catches up after the PC was off (StartWhenAvailable) and works on battery.
    The triggers are set later by _set_task_triggers().
    """
    if task_exists():
        return True
    if not os.path.exists(TOKEN_PATH):
        # Nothing can go out without a YouTube account: no task yet.
        return False
    cmd = _task_command()
    if not cmd:
        log("Scheduler: running from source; no Windows task is created "
            "(set VIAJANTEUP_DEV_TASK=1 to allow it).")
        return False
    prog, args = cmd
    fb_h, fb_m = 9, 0
    try:
        fb_h, fb_m = (int(x) for x in cfg.get("fallback_time", "09:00").split(":"))
    except ValueError:
        pass
    ps = (
        "$a = New-ScheduledTaskAction -Execute '%s' -Argument '%s'; "
        "$t = New-ScheduledTaskTrigger -Daily -At (Get-Date -Hour %d -Minute %d -Second 0); "
        "$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries "
        "-DontStopIfGoingOnBatteries -StartWhenAvailable "
        "-ExecutionTimeLimit (New-TimeSpan -Hours 4) -MultipleInstances IgnoreNew; "
        "Register-ScheduledTask -TaskName '%s' -Action $a -Trigger $t -Settings $s "
        "-Description 'ViajanteUp: publishes the videos in your queue at their time.' "
        "-Force | Out-Null"
        % (prog.replace("'", "''"), args.replace("'", "''"), fb_h, fb_m,
           TASK_NAME))
    try:
        r = subprocess.run(["powershell", "-NonInteractive", "-NoProfile",
                            "-Command", ps], capture_output=True, text=True,
                           creationflags=_NO_WINDOW, timeout=90)
        if r.returncode != 0:
            log("Could not create the Windows task: %s" % r.stderr.strip()[:300])
            return False
        log("Windows task created: %s" % TASK_NAME)
        return True
    except Exception as e:
        log("Could not create the Windows task: %s" % e)
        return False


def remove_task():
    """Delete the uploads task (used when the user turns automation off)."""
    try:
        r = subprocess.run(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"],
                           capture_output=True, text=True,
                           creationflags=_NO_WINDOW, timeout=30)
        return r.returncode == 0
    except Exception:
        return False


def query_next_run():
    """Read the task's next scheduled run time (for display). Returns str/None."""
    try:
        r = subprocess.run(
            ["schtasks", "/Query", "/TN", TASK_NAME, "/FO", "LIST"],
            capture_output=True, text=True, creationflags=_NO_WINDOW,
            timeout=30)
        for line in r.stdout.splitlines():
            if "Next Run Time" in line:
                return line.split(":", 1)[1].strip()
    except Exception:
        return None
    return None


# ============================================================================
# Content library: view-count stats + "dud" detection + recycling.
# Stats are appended to stats.csv (a history) by a once-a-day pass so we can see
# how each posted Short is doing and re-queue underperformers with a new title.
# ============================================================================
def collect_stats(cfg):
    """Fetch current view/like/comment counts for every posted video and append
    a snapshot row per video to stats.csv. Best-effort — never raises."""
    posted = [r for r in load_manifest()
              if r.get("status") == "posted" and r.get("video_id")]
    if not posted:
        return 0
    try:
        youtube = get_authenticated_service()
    except Exception as e:
        log(f"(stats: could not authenticate: {e})")
        return 0
    ids = [r["video_id"] for r in posted]
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    rows = []
    # videos.list accepts up to 50 ids per call.
    for i in range(0, len(ids), 50):
        batch = ids[i:i + 50]
        try:
            resp = youtube.videos().list(
                part="statistics,snippet", id=",".join(batch)).execute()
        except Exception as e:
            log(f"(stats: fetch failed for a batch: {e})")
            continue
        for item in resp.get("items", []):
            st = item.get("statistics", {})
            rows.append({
                "video_id": item["id"],
                "checked_at": now,
                "views": st.get("viewCount", "0"),
                "likes": st.get("likeCount", "0"),
                "comments": st.get("commentCount", "0"),
                "title": item.get("snippet", {}).get("title", ""),
            })
    if not rows:
        return 0
    new_file = not os.path.exists(STATS_PATH)
    try:
        with open(STATS_PATH, "a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=STATS_FIELDS)
            if new_file:
                w.writeheader()
            for r in rows:
                w.writerow(r)
    except Exception as e:
        log(f"(stats: could not write stats.csv: {e})")
        return 0
    log(f"Stats: recorded view counts for {len(rows)} video(s).")
    return len(rows)


def load_stats():
    """Return {video_id: {views,likes,comments,checked_at}} using the most
    recent snapshot for each video. Empty dict if there's no stats file yet."""
    if not os.path.exists(STATS_PATH):
        return {}
    latest = {}
    try:
        with open(STATS_PATH, "r", encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                vid = r.get("video_id")
                if not vid:
                    continue
                prev = latest.get(vid)
                if prev is None or r.get("checked_at", "") >= prev.get("checked_at", ""):
                    latest[vid] = r
    except Exception as e:
        log(f"(stats: could not read stats.csv: {e})")
        return {}
    out = {}
    for vid, r in latest.items():
        out[vid] = {
            "views": int(r.get("views") or 0),
            "likes": int(r.get("likes") or 0),
            "comments": int(r.get("comments") or 0),
            "checked_at": r.get("checked_at", ""),
        }
    return out


def maybe_collect_stats(cfg):
    """Collect stats at most once per calendar day (the scheduler fires the task
    many times daily; we don't want to burn quota each time). Best-effort."""
    today = datetime.now().strftime("%Y-%m-%d")
    last = ""
    if os.path.exists(STATS_PATH):
        try:
            with open(STATS_PATH, "r", encoding="utf-8-sig", newline="") as f:
                for r in csv.DictReader(f):
                    ca = r.get("checked_at", "")
                    if ca > last:
                        last = ca
        except Exception:
            pass
    if last[:10] == today:
        return
    try:
        collect_stats(cfg)
    except Exception as e:
        log(f"(stats pass failed: {e})")


def find_posted_file(cfg, row):
    """Absolute path to a posted video's file on disk, or None. Prefers the
    recorded posted_file, else searches the posted folder by display-name stem."""
    pdir = posted_dir(cfg)
    recorded = (row.get("posted_file") or "").strip()
    if recorded:
        p = os.path.join(pdir, recorded)
        if os.path.exists(p):
            return p
    if not os.path.isdir(pdir):
        return None
    display = row.get("display_name") or row.get("filename") or ""
    stem = os.path.splitext(display)[0]
    if not stem:
        return None
    matches = [f for f in os.listdir(pdir)
               if f.startswith(f"{stem}_uploaded_")]
    if not matches:
        return None
    matches.sort()   # names carry the date, so the last is the most recent
    return os.path.join(pdir, matches[-1])


def requeue_video(cfg, row, scheduled_date, scheduled_time="", title=None):
    """Copy a posted video's file back into the queue as a fresh PENDING row so
    it can be re-uploaded (a second shot at the algorithm, ideally with a new
    title). Returns the new job_id. Raises if the source file can't be found."""
    import shutil
    src = find_posted_file(cfg, row)
    if not src:
        raise FileNotFoundError(
            "Could not find this video's file in the posted folder.")
    qdir = queue_dir(cfg)
    os.makedirs(qdir, exist_ok=True)
    display = row.get("display_name") or row.get("filename") or os.path.basename(src)
    stem, ext = os.path.splitext(display)
    job_id = uuid.uuid4().hex
    stored = f"{stem}__{job_id[:8]}{ext}"
    shutil.copy2(src, os.path.join(qdir, stored))
    manifest_add(
        stored, title if title is not None else row.get("title", ""),
        scheduled_date, scheduled_time=scheduled_time,
        privacy=cfg.get("manifest_default_privacy", "public"),
        description=row.get("description", "") or cfg.get("default_description", ""),
        tags=row.get("tags", "") or ";".join(cfg.get("default_tags", [])),
        display_name=display, job_id=job_id,
        pinned_comment=row.get("pinned_comment", "") or cfg.get("default_comment", ""))
    log(f"Recycled '{display}' back into the queue for {scheduled_date}.")
    return job_id


def main():
    # One-time login: authorize and exit (no video needed in the queue yet).
    if "--login" in sys.argv:
        log("Starting login. A browser window will open...")
        get_authenticated_service()
        log("Login complete. token.json saved. You're all set.")
        return

    # Re-arm only (used by the GUI after queue changes): no upload.
    cfg = load_config()
    if "--reschedule" in sys.argv:
        schedule_next_run(cfg)
        return

    # Post any deferred pinned comments whose videos are now public, then re-arm.
    if "--post-comments" in sys.argv:
        post_pending_comments(cfg)
        schedule_next_run(cfg)
        return

    # Force a view-count snapshot now (used by the GUI's "Refresh views"), no arm.
    if "--collect-stats" in sys.argv:
        collect_stats(cfg)
        return

    # Force a localized-title repair pass now (also used by the GUI button).
    if "--sync-localizations" in sys.argv:
        checked, fixed = localization_sync.sync(
            cfg, get_authenticated_service(),
            dry_run="--dry-run" in sys.argv, log=log)
        log("Localization pass: %d checked, %d fixed." % (checked, fixed))
        return

    # Sobe um video LONGO como privado e sai. Nao mexe no manifesto nem
    # re-arma o agendador: e uma acao avulsa, fora do fluxo dos Shorts.
    #   ViajanteUp.exe --upload-long "C:\path\video.mp4" [--title "..."]
    if "--upload-long" in sys.argv:
        i = sys.argv.index("--upload-long")
        if i + 1 >= len(sys.argv):
            log("ERRO: --upload-long precisa do caminho do arquivo.")
            sys.exit(1)
        path = sys.argv[i + 1]
        title = None
        if "--title" in sys.argv:
            j = sys.argv.index("--title")
            if j + 1 < len(sys.argv):
                title = sys.argv[j + 1]
        vid = long_upload.upload_long(
            cfg, get_authenticated_service(), path, title=title,
            log=log, base_dir=BASE_DIR)
        log("Pronto. Ajuste titulo/monetizacao no Studio antes de publicar.")
        log("https://studio.youtube.com/video/%s/edit" % vid)
        return

    dry_run = "--dry-run" in sys.argv
    lead = int(cfg.get("lead_minutes", 15))
    now = datetime.now().astimezone()

    # Every real run first tries to post any comments now that their videos are
    # public (this is how a scheduled video's deferred comment eventually lands).
    if not dry_run:
        # As tres tarefas abaixo sao manutencao, nao o trabalho do dia. Cada
        # uma leva o seu try: uma falha de rede na coleta de views nao pode
        # fazer o video de hoje nao subir. Antes podia - era a forma mais
        # provavel de a fila simplesmente parar sem ninguem entender por que.
        try:
            post_pending_comments(cfg)
        except Exception as e:
            log(f"(deferred-comment pass failed: {e})")
            errorlog.record("youtube.post_comments", e)
        # Reels pendentes (Instagram depois do go-live, retentativas do Facebook).
        try:
            reels_queue.run_due(cfg, log=log, notify=lambda t: notify(cfg, t))
        except Exception as e:
            log(f"(Reels pass failed: {e})")
            errorlog.record("meta.reels", e)
        # Once-a-day: refresh view counts for the content library / dud detection.
        try:
            maybe_collect_stats(cfg)
        except Exception as e:
            log(f"(stats pass failed: {e})")
            errorlog.record("youtube.collect_stats", e)
        # Once-a-day: repair localized titles that drifted from the original
        # (a title edited in Studio after publishing leaves the stored
        # translation frozen on the old text).
        try:
            localization_sync.maybe_sync(
                cfg, get_authenticated_service, LOC_SYNC_PATH, log=log,
                notify=(lambda t: notify(cfg, t)))
        except Exception as e:
            log(f"(localization pass failed: {e})")
            errorlog.record("youtube.localization_sync", e)

    # A video from a day that already passed is moved forward, never posted
    # on the spot. Before this, a few days without posting meant every
    # overdue video went public one minute after the other.
    if not dry_run:
        moved = slide_overdue(cfg, now)
        if moved:
            for name, old, new in moved:
                log(f"Overdue: {name} was due {old}; moved to {new} instead "
                    f"of posting now.")
            notify(cfg, "📅 %d overdue video(s) moved forward instead of "
                        "posting now: %s" % (len(moved), ", ".join(
                            f"{n} -> {d}" for n, _, d in moved)))

    dt, row = next_pending(cfg)
    if row is None:
        log("No pending videos to upload.")
        schedule_next_run(cfg)   # still (re)arms any outstanding comment retries
        return

    # Only upload if we're within the lead window (or overdue). A daily
    # fallback run that fires long before a video's time just re-arms.
    if dt > now + timedelta(minutes=lead + 3):
        log(f"Next video {row['filename']} not due until "
            f"{dt:%Y-%m-%d %H:%M}. Re-arming and exiting.")
        schedule_next_run(cfg)
        return

    retry = int(cfg.get("retry_minutes", 60))
    display = row.get("display_name") or row.get("filename", "video")
    # One upload at a time: a manual "send now" can start a run while the
    # scheduled one is running; both would pick the same row.
    # A linha e marcada 'posted' logo depois do upload, mas o upload em si
    # leva minutos - sem esta trava, dois uploads do mesmo Short.
    try:
        run_lock = manifest_lock.FileLock(os.path.join(LOG_DIR, "youtube_run"),
                                          timeout=5, stale=2 * 3600).acquire()
    except manifest_lock.LockTimeout:
        log("Another run is uploading right now; leaving it to that one.")
        return
    try:
        _, again = next_pending(cfg)
        if not again or again.get("job_id") != row.get("job_id"):
            log("The queue changed while waiting; nothing to do in this run.")
            schedule_next_run(cfg)
            return
        upload_row(cfg, row, dry_run=dry_run)
    except HttpError as e:
        # The video file stays in the queue and the row stays 'pending', so it
        # will be retried. Back off by retry_minutes to avoid a tight loop.
        log(f"UPLOAD FAILED (HttpError {e.resp.status}): {e}. "
            f"Will retry in ~{retry} min (file kept, still scheduled).")
        errorlog.record("youtube.upload", e, display)
        if cfg.get("notify_on_failure", True):
            notify(cfg, f"⚠️ YouTube: o envio de '{display}' FALHOU (HTTP {e.resp.status}). "
                        f"Tento de novo em ~{retry} min.")
        schedule_next_run(cfg, min_delay_minutes=retry)
        sys.exit(1)
    except Exception as e:
        log(f"UPLOAD FAILED: {e}. Will retry in ~{retry} min "
            f"(file kept, still scheduled).")
        errorlog.record("youtube.upload", e, display)
        if cfg.get("notify_on_failure", True):
            notify(cfg, f"⚠️ YouTube: o envio de '{display}' FALHOU.\n{str(e)[:300]}\n"
                        f"Tento de novo em ~{retry} min.")
        schedule_next_run(cfg, min_delay_minutes=retry)
        sys.exit(1)
    finally:
        run_lock.release()

    # Success: arm for the next one in the queue.
    if not dry_run:
        schedule_next_run(cfg)


if __name__ == "__main__":
    main()
