# -*- coding: utf-8 -*-
"""Upload de videos LONGOS para a Pagina do Facebook (Graph API da Meta).

O que da para fazer pela API hoje (nov/2026):

  * Facebook Pagina: video inteiro, horizontal, com agendamento NATIVO
    (published=false + scheduled_publish_time). O PC nao precisa estar ligado
    na hora de ir ao ar - igual ao publishAt do YouTube.
  * Instagram "Features" (longo horizontal, ate 90 min): NAO tem API. Esta em
    teste com criadores selecionados e so sai pelo app. Por isso este modulo
    so cuida do Facebook; o Instagram fica como lembrete na fila.

Upload em pedacos (upload_phase start -> transfer -> finish) em
graph-video.facebook.com: aguenta arquivo grande e, se a conexao cair, o
pedaco e reenviado a partir do offset que o proprio servidor devolve.

Os masters do DaVinci chegam a 16 GB. Antes de subir, um arquivo acima de
`meta_max_upload_gb` e recomprimido com o ffmpeg de bin/ (1080p, H.264) -
fica bem menor, sobe mais rapido e cabe com folga no limite do Facebook.

Credenciais em meta_token.json, ao lado do executavel. Sem elas,
`is_connected()` devolve False e nada aqui quebra na importacao.
"""
import json
import mimetypes
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta

import paths
import public_link

# User data (config, tokens, queues, logs) lives in %APPDATA%\ViajanteUp.
from appdata import DATA_DIR as BASE_DIR  # noqa: E402
TOKEN_PATH = os.path.join(BASE_DIR, "meta_token.json")

DEFAULT_VERSION = "v26.0"
# Janela de agendamento da Meta: minimo 10 min; o maximo varia conforme a
# fonte (30 a 75 dias). Ficamos no conservador - o que passar disso espera
# na fila e sobe mais perto da data.
MIN_LEAD = timedelta(minutes=15)
MAX_AHEAD = timedelta(days=29)


class MetaError(Exception):
    pass


# ---------------------------------------------------------------------------
# Token
# ---------------------------------------------------------------------------
def load_token():
    try:
        with open(TOKEN_PATH, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def save_token(tok):
    tmp = TOKEN_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(tok, fh, indent=2)
    os.replace(tmp, TOKEN_PATH)


def is_connected(cfg=None):
    tok = load_token()
    return bool(tok.get("page_id") and tok.get("page_token"))


def _version(cfg):
    return (cfg or {}).get("meta_graph_version") or DEFAULT_VERSION


def _graph(cfg, host="graph.facebook.com"):
    return "https://%s/%s" % (host, _version(cfg))


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
def _call(url, fields=None, files=None, method=None, timeout=300):
    """GET (fields=None) ou POST form/multipart. Devolve o JSON da resposta.

    Erros da Graph API vem como {"error": {"message", "code", ...}}; viram
    MetaError com a mensagem da Meta, que e o que diz o que fazer.
    """
    headers, data = {}, None
    if files:
        boundary = uuid.uuid4().hex
        parts = []
        for k, v in (fields or {}).items():
            parts.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n"
                          % (boundary, k, v)).encode("utf-8"))
        for k, (name, blob, mime) in files.items():
            parts.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"; "
                          "filename=\"%s\"\r\nContent-Type: %s\r\n\r\n"
                          % (boundary, k, name, mime)).encode("utf-8"))
            parts.append(blob)
            parts.append(b"\r\n")
        parts.append(("--%s--\r\n" % boundary).encode("utf-8"))
        data = b"".join(parts)
        headers["Content-Type"] = "multipart/form-data; boundary=%s" % boundary
    elif fields is not None:
        data = urllib.parse.urlencode(fields).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method=method or ("POST" if data is not None else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        try:
            err = json.loads(body).get("error", {})
            msg = err.get("error_user_msg") or err.get("message") or body
            raise MetaError("%s (code %s)" % (msg, err.get("code", e.code)))
        except ValueError:
            raise MetaError("HTTP %s: %s" % (e.code, body[:300]))


# ---------------------------------------------------------------------------
# Conexao
# ---------------------------------------------------------------------------
def connect_with_user_token(cfg, user_token, page_name=""):
    """Configura tudo a partir de um token de USUARIO (Graph API Explorer).

    1. Troca por um token de longa duracao (precisa de app id + secret).
    2. Lista as Paginas que o usuario administra e pega o token da Pagina -
       vindo de um token de usuario longo, o da Pagina nao expira.
    3. Anota o Instagram profissional ligado a Pagina, se houver.
    """
    app_id = (cfg.get("meta_app_id") or "").strip()
    secret = (cfg.get("meta_app_secret") or "").strip()
    if not (app_id and secret):
        raise MetaError("Fill in the Meta App ID and App Secret in Settings first.")
    longd = _call(_graph(cfg) + "/oauth/access_token?" + urllib.parse.urlencode({
        "grant_type": "fb_exchange_token", "client_id": app_id,
        "client_secret": secret, "fb_exchange_token": user_token.strip()}))
    user_long = longd.get("access_token")
    if not user_long:
        raise MetaError("Meta did not return a long-lived token: %s" % longd)

    pages = _call(_graph(cfg) + "/me/accounts?" + urllib.parse.urlencode({
        "fields": "id,name,access_token,instagram_business_account{id,username}",
        "access_token": user_long})).get("data", [])
    if not pages:
        raise MetaError("This Facebook user does not manage any Page, or the "
                        "token is missing the pages_show_list permission.")
    want = page_name.strip().lower()
    page = next((p for p in pages if want and p.get("name", "").lower() == want), pages[0])
    ig = page.get("instagram_business_account") or {}
    tok = {
        "page_id": page["id"], "page_name": page.get("name", ""),
        "page_token": page["access_token"], "user_token": user_long,
        "ig_user_id": ig.get("id", ""), "ig_username": ig.get("username", ""),
        "connected_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "other_pages": [p.get("name", "") for p in pages if p["id"] != page["id"]],
    }
    save_token(tok)
    return tok


def whoami(cfg):
    """Confere se o token da Pagina ainda vale. Devolve {id, name}."""
    tok = load_token()
    if not tok.get("page_token"):
        raise MetaError("Facebook is not connected.")
    return _call(_graph(cfg) + "/me?" + urllib.parse.urlencode({
        "fields": "id,name", "access_token": tok["page_token"]}))


# ---------------------------------------------------------------------------
# Preparar o arquivo
# ---------------------------------------------------------------------------
def needs_compress(cfg, path):
    limit = float(cfg.get("meta_max_upload_gb", 4)) * (1024 ** 3)
    return os.path.getsize(path) > limit


def compress(cfg, path, log=print):
    """Recomprime para 1080p H.264 + AAC com faststart. Devolve o novo caminho.

    CRF 20 / preset medium: visualmente igual ao master num celular ou TV, e
    uma fracao do tamanho. Reaproveita a saida se ja existir e for mais nova
    que o master (um upload que falhou nao paga a compressao de novo).
    """
    ff = paths.ffmpeg_exe()
    if not ff:
        raise MetaError("ffmpeg.exe not found in bin/.")
    out_dir, _ = paths.temp_dir(cfg, "facebook")
    out = os.path.join(out_dir, os.path.splitext(os.path.basename(path))[0] + "__fb.mp4")
    if os.path.exists(out) and os.path.getmtime(out) >= os.path.getmtime(path):
        log("Reusing compressed copy: %s" % out)
        return out
    log("Compressing %s for Facebook (this takes a while)..." % os.path.basename(path))
    cmd = [ff, "-y", "-i", path,
           "-vf", "scale='min(1920,iw)':-2", "-c:v", "libx264",
           "-preset", cfg.get("meta_x264_preset", "medium"),
           "-crf", str(cfg.get("meta_crf", 20)), "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out + ".part.mp4"]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                       creationflags=flags)
    if r.returncode != 0:
        raise MetaError("ffmpeg failed: %s" % r.stderr.decode("utf-8", "replace")[-400:])
    os.replace(out + ".part.mp4", out)
    log("Compressed: %.1f GB -> %.1f GB" % (os.path.getsize(path) / 1024 ** 3,
                                            os.path.getsize(out) / 1024 ** 3))
    return out


# ---------------------------------------------------------------------------
# Upload
# ---------------------------------------------------------------------------
def schedule_window(when, now=None):
    """'ok' | 'too_soon' | 'too_far' para um horario de publicacao."""
    now = now or datetime.now()
    if when is None:
        return "ok"
    if when < now + MIN_LEAD:
        return "too_soon"
    if when > now + MAX_AHEAD:
        return "too_far"
    return "ok"


def upload_video(cfg, path, title, description="", publish_at=None,
                 on_progress=None, log=print):
    """Sobe um video para a Pagina. Devolve o video_id do Facebook.

    publish_at (datetime local): agenda pela propria Meta. None = publica
    assim que o Facebook terminar de processar.
    """
    tok = load_token()
    if not tok.get("page_token"):
        raise MetaError("Facebook is not connected.")
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    win = schedule_window(publish_at)
    if win == "too_soon":
        raise MetaError("The go-live time must be at least 15 minutes from now.")
    if win == "too_far":
        raise MetaError("Meta only schedules up to ~29 days ahead; it stays in the "
                        "queue and goes up closer to the date.")

    src = compress(cfg, path, log=log) if needs_compress(cfg, path) else path
    size = os.path.getsize(src)
    url = "%s/%s/videos" % (_graph(cfg, "graph-video.facebook.com"), tok["page_id"])
    token = tok["page_token"]
    log("Uploading to Facebook: %s (%.2f GB)" % (os.path.basename(src), size / 1024 ** 3))

    start = _call(url, {"access_token": token, "upload_phase": "start",
                        "file_size": str(size)})
    session = start.get("upload_session_id")
    video_id = start.get("video_id")
    if not session:
        raise MetaError("Upload did not start: %s" % start)
    s_off, e_off = int(start["start_offset"]), int(start["end_offset"])
    mime = mimetypes.guess_type(src)[0] or "video/mp4"
    retries = 0
    with open(src, "rb") as fh:
        while s_off < e_off:
            fh.seek(s_off)
            blob = fh.read(e_off - s_off)
            try:
                r = _call(url, {"access_token": token, "upload_phase": "transfer",
                                "upload_session_id": session, "start_offset": str(s_off)},
                          files={"video_file_chunk": (os.path.basename(src), blob, mime)})
                s_off, e_off = int(r["start_offset"]), int(r["end_offset"])
                retries = 0
                if on_progress:
                    on_progress(s_off / float(size))
            except (MetaError, OSError, KeyError) as e:
                retries += 1
                if retries > 6:
                    raise
                wait = min(2 ** retries, 60)
                log("Chunk failed (%s); retrying in %ss" % (e, wait))
                time.sleep(wait)

    fin = {"access_token": token, "upload_phase": "finish",
           "upload_session_id": session, "title": (title or "")[:255],
           "description": description or ""}
    if publish_at:
        fin["published"] = "false"
        fin["scheduled_publish_time"] = str(int(publish_at.timestamp()))
    r = _call(url, fin)
    if not r.get("success"):
        raise MetaError("Facebook did not accept the video: %s" % r)
    if on_progress:
        on_progress(1.0)
    log("OK on Facebook: https://www.facebook.com/%s" % video_id)
    return video_id


# ---------------------------------------------------------------------------
# Reels (Shorts) - Facebook e Instagram
# ---------------------------------------------------------------------------
def _rupload(url, path, token):
    """Manda o arquivo inteiro para o rupload.facebook.com (Reels FB e IG).

    Shorts tem no maximo uns 85 MB, entao vai num pedido so; se cair, o
    pedido inteiro e refeito pelo chamador.
    """
    size = os.path.getsize(path)
    with open(path, "rb") as fh:
        blob = fh.read()
    req = urllib.request.Request(url, data=blob, method="POST", headers={
        "Authorization": "OAuth %s" % token, "offset": "0",
        "file_size": str(size), "Content-Type": "application/octet-stream"})
    try:
        with urllib.request.urlopen(req, timeout=600) as resp:
            return json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        raise MetaError("rupload HTTP %s: %s" % (e.code, e.read().decode("utf-8", "replace")[:300]))


def upload_fb_reel(cfg, path, description, publish_at=None, log=print):
    """Reel na Pagina do Facebook, agendado pela Meta. Devolve o video_id.

    Reels pela API: 3 a 90 s e no maximo 30 por dia - os Shorts da fila tem
    no maximo 67 s e saem 2 por dia.
    """
    tok = load_token()
    if not tok.get("page_token"):
        raise MetaError("Facebook is not connected.")
    token = tok["page_token"]
    url = "%s/%s/video_reels" % (_graph(cfg), tok["page_id"])
    start = _call(url, {"access_token": token, "upload_phase": "start"})
    video_id = start.get("video_id")
    if not video_id:
        raise MetaError("Reel upload did not start: %s" % start)
    up = _rupload(start.get("upload_url") or
                  "https://rupload.facebook.com/video-upload/%s/%s" % (_version(cfg), video_id),
                  path, token)
    if not up.get("success", True):
        raise MetaError("Reel bytes were not accepted: %s" % up)
    fin = {"access_token": token, "upload_phase": "finish", "video_id": video_id,
           "description": description or ""}
    if publish_at and schedule_window(publish_at) == "ok":
        fin["video_state"] = "SCHEDULED"
        fin["scheduled_publish_time"] = str(int(publish_at.timestamp()))
    else:
        fin["video_state"] = "PUBLISHED"
    r = _call(url, fin)
    if not r.get("success"):
        raise MetaError("Facebook did not accept the Reel: %s" % r)
    log("Facebook Reel %s: %s" % ("scheduled" if "scheduled_publish_time" in fin
                                  else "published", video_id))
    return video_id


def video_seconds(path):
    """Duracao do arquivo em segundos (0 se o ffprobe nao estiver la)."""
    ff = paths.ffmpeg_exe()
    if not ff:
        return 0.0
    r = subprocess.run([os.path.join(os.path.dirname(ff), "ffprobe.exe"), "-v", "error",
                        "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def ig_ready(cfg, path, log=print, level=0):
    """Copia do Short dentro da especificacao de Reels do Instagram.

    O rupload do Instagram recusa ("ProcessingFailedError") o arquivo do
    DaVinci: audio AAC 320 kbps (o limite e 128) e uma trilha de dados. O
    video vai copiado sem re-encode; so e recomprimido se passar de 25 Mbps.
    O Facebook aceita o original, entao isso e so para o Instagram.

    level > 0: copias cada vez mais leves, para quando o rupload recusa.
    13/11: medido de novo - a internet NAO e o gargalo (pedacos de 8 MB sobem
    em ~1 s). O ultimo pedido do rupload fica aberto enquanto o Instagram
    PROCESSA o video, e ele desiste com ProcessingFailedError em ~33-35 s; um
    video sintetico de 8 s ja levou 23 s. E loteria do lado da Meta (o mesmo
    arquivo passa numa tentativa e falha na outra); copias leves passam um
    pouco mais. O caminho assincrono (video_url) nao serve: o Instagram nao
    busca links do proprio Facebook ("Blocked by fwdproxy") e nao temos
    hospedagem publica. Por isso publish_ig_reel tenta varias vezes.
      1 = 6 Mbps, mesmo fps (VMAF 97 contra o render)
      2 = 3.5 Mbps, 30 fps
      3 = 720x1280, 2.5 Mbps, 30 fps (ultimo recurso)
    """
    ff = paths.ffmpeg_exe()
    if not ff:
        return path
    out_dir, _ = paths.temp_dir(cfg, "instagram")
    out = os.path.join(out_dir, os.path.splitext(os.path.basename(path))[0]
                       + ("__ig%d.mp4" % level if level else "__ig.mp4"))
    if os.path.exists(out) and os.path.getmtime(out) >= os.path.getmtime(path):
        return out
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    probe = subprocess.run([os.path.join(os.path.dirname(ff), "ffprobe.exe"), "-v", "error",
                            "-select_streams", "v:0", "-show_entries", "stream=bit_rate",
                            "-of", "csv=p=0", path], capture_output=True, text=True,
                           creationflags=flags)
    try:
        vbr = int(probe.stdout.strip())
    except ValueError:
        # Alguns MP4 nao trazem o bit_rate do stream: usa a media do arquivo,
        # que fica um pouco acima (inclui o audio) - erra para o lado seguro.
        fmt = subprocess.run([os.path.join(os.path.dirname(ff), "ffprobe.exe"), "-v", "error",
                              "-show_entries", "format=bit_rate", "-of", "csv=p=0", path],
                             capture_output=True, text=True, creationflags=flags)
        try:
            vbr = int(fmt.stdout.strip())
        except ValueError:
            vbr = 0
    video = ["-c:v", "copy"]
    if level == 1:
        log("Instagram refused the upload; trying a lighter copy (6 Mbps).")
        video = ["-c:v", "libx264", "-preset", "medium", "-profile:v", "high", "-b:v", "6M",
                 "-maxrate", "9M", "-bufsize", "12M", "-pix_fmt", "yuv420p"]
    elif level >= 3:
        log("Instagram refused again; trying 720p at 30 fps.")
        video = ["-vf", "fps=30,scale=720:1280", "-c:v", "libx264", "-preset", "medium",
                 "-profile:v", "high", "-b:v", "2500k", "-maxrate", "3500k", "-bufsize", "5M",
                 "-g", "60", "-pix_fmt", "yuv420p"]
    elif level == 2:
        log("Instagram refused again; trying 3.5 Mbps at 30 fps.")
        video = ["-vf", "fps=30", "-c:v", "libx264", "-preset", "medium", "-profile:v", "high",
                 "-b:v", "3500k", "-maxrate", "5M", "-bufsize", "7M", "-g", "60",
                 "-pix_fmt", "yuv420p"]
    elif vbr > 24500000:
        log("Video is %.1f Mbps; re-encoding to fit Instagram's 25 Mbps." % (vbr / 1e6))
        video = ["-c:v", "libx264", "-preset", "slow", "-crf", "18", "-maxrate", "24M",
                 "-bufsize", "48M", "-pix_fmt", "yuv420p"]
    cmd = [ff, "-y", "-v", "error", "-i", path, "-map", "0:v:0", "-map", "0:a:0?", *video,
           "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-map_metadata", "-1",
           "-movflags", "+faststart", out + ".part.mp4"]
    r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=flags)
    if r.returncode != 0:
        raise MetaError("ffmpeg failed: %s" % r.stderr.decode("utf-8", "replace")[-400:])
    os.replace(out + ".part.mp4", out)
    return out


# Degraus de ig_ready por tentativa, numa rodada (~45 s cada + recompressao).
IG_LADDER = (0, 1, 2, 3, 2, 3, 2, 3)


def publish_ig_reel(cfg, path, caption, log=print, wait_s=600):
    """Publica um Reel no Instagram AGORA. Devolve o media id.

    A API do Instagram nao agenda: quem chama na hora certa e a tarefa do
    Windows (rodada logo depois do go-live).

    Caminho principal (13/11): link publico temporario (public_link, tunel da
    Cloudflare) -> container com video_url -> o Instagram baixa e processa em
    segundo plano, sem o limite de ~35 s do envio direto. Se o tunel ou o
    processamento falhar, cai no envio direto: container resumable -> bytes
    no rupload (escada IG_LADDER) -> espera processar -> publish.
    """
    tok = load_token()
    ig = tok.get("ig_user_id")
    if not ig:
        raise MetaError("No Instagram professional account is linked to the Page.")
    token = tok["page_token"]

    def container(**extra):
        fields = {
            "access_token": token, "media_type": "REELS",
            "caption": (caption or "")[:2200], "share_to_feed": "true",
            # Capa: um quadro do inicio, onde esta o texto-gancho na tela (os
            # Shorts mostram o TEXTO NA TELA nos primeiros 5 s).
            "thumb_offset": str(int(cfg.get("meta_thumb_offset_ms", 1500)))}
        fields.update(extra or {"upload_type": "resumable"})
        c = _call("%s/%s/media" % (_graph(cfg), ig), fields)
        if not c.get("id"):
            raise MetaError("Instagram did not create the container: %s" % c)
        return c["id"], c.get("uri") or "https://rupload.facebook.com/ig-api-upload/%s/%s" % (
            _version(cfg), c["id"])

    def wait_finished(cid):
        deadline = time.time() + wait_s
        while True:
            st = _call("%s/%s?%s" % (_graph(cfg), cid, urllib.parse.urlencode(
                {"fields": "status_code,status", "access_token": token})))
            code = st.get("status_code")
            if code == "FINISHED":
                return
            if code in ("ERROR", "EXPIRED"):
                raise MetaError("Instagram could not process the video: %s" % st.get("status"))
            if time.time() > deadline:
                raise MetaError("Instagram is still processing after %ds." % wait_s)
            time.sleep(10)

    def publish(cid, made):
        r = _call("%s/%s/media_publish" % (_graph(cfg), ig),
                  {"access_token": token, "creation_id": cid})
        if not r.get("id"):
            raise MetaError("Instagram did not publish: %s" % r)
        log("Instagram Reel published: %s" % r["id"])
        for f in made:                 # ~100 MB por Short; so serve ate publicar
            if f != path:
                try:
                    os.remove(f)
                except OSError:
                    pass
        return r["id"]

    if cfg.get("meta_ig_via_link", True) and public_link.available():
        cid = None
        try:
            src = ig_ready(cfg, path, log=log, level=0)
            with public_link.serve(src, log=log) as url:
                cid, _ = container(video_url=url)
                wait_finished(cid)      # o tunel fica aberto ate o IG terminar de baixar
        except Exception as e:
            log("Instagram via public link failed (%s); falling back to direct upload."
                % str(e)[:200])
            cid = None
        if cid:
            return publish(cid, {src})

    # Copia pronta ANTES do container: recomprimir leva minutos e o container
    # nao deve ficar esperando. Cada recusa desce um degrau (ver ig_ready) e,
    # no fim da escada, insiste nas copias leves: a recusa e aleatoria do lado
    # da Meta. Container novo a cada tentativa. As copias ficam no disco ate
    # publicar (a proxima rodada as reaproveita sem recomprimir).
    made = set()
    for i, level in enumerate(IG_LADDER):
        src = ig_ready(cfg, path, log=log, level=level)
        made.add(src)
        cid, uri = container()
        try:
            _rupload(uri, src, token)
            break
        except (MetaError, OSError) as e:
            # OSError: conexao derrubada no meio do envio (WinError 10053)
            transient = not isinstance(e, MetaError) or "ProcessingFailedError" in str(e)
            if not transient or i == len(IG_LADDER) - 1:
                raise
            log("Instagram attempt %d/%d failed; trying again." % (i + 1, len(IG_LADDER)))
            time.sleep(15)
    wait_finished(cid)
    return publish(cid, made)


def video_status(cfg, video_id):
    """Estado de processamento/publicacao de um video ja enviado."""
    tok = load_token()
    return _call("%s/%s?%s" % (_graph(cfg), video_id, urllib.parse.urlencode({
        "fields": "status,published,scheduled_publish_time,permalink_url",
        "access_token": tok.get("page_token", "")})))


def ig_permalink(cfg, media_id):
    """Link publico de um Reel do Instagram (o id da API nao serve na URL)."""
    tok = load_token()
    return _call("%s/%s?%s" % (_graph(cfg), media_id, urllib.parse.urlencode({
        "fields": "permalink", "access_token": tok.get("page_token", "")}))).get("permalink", "")
