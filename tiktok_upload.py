# -*- coding: utf-8 -*-
"""TikTok upload through the official Content Posting API (Direct Post).

Login: Login Kit for Desktop - PKCE, the browser comes back to a small local
server on 127.0.0.1 (any free port; the redirect is registered with a wildcard
port). The app keys come from app_keys.py; the user's token stays in
%APPDATA%\\ViajanteUp\\tiktok_token.json.

Until the app passes TikTok's audit, everything posted through Direct Post is
forced to private by TikTok, whatever privacy level is asked for.

Nothing here needs an account to be imported - without one, is_connected()
returns False and the interface says so.
"""
import hashlib
import json
import os
import secrets
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

import app_keys
from http.server import BaseHTTPRequestHandler, HTTPServer
from datetime import datetime, timedelta, timezone

# Empacotado com PyInstaller, __file__ aponta para a pasta temporaria _MEIxxxx,
# que e apagada quando o app fecha - um token salvo la se perde. Ao lado do
# executavel e onde ele tem que ficar. Mesmo tratamento de upload_short.py.
# User data (config, tokens, queues, logs) lives in %APPDATA%\ViajanteUp.
from appdata import DATA_DIR as BASE_DIR  # noqa: E402
TOKEN_PATH = os.path.join(BASE_DIR, "tiktok_token.json")

API = "https://open.tiktokapis.com/v2"
AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
SCOPES = "user.info.basic,video.upload,video.publish"

# Regras de chunk do TikTok: minimo 5 MB, maximo 64 MB por pedaco.
MIN_CHUNK = 5 * 1024 * 1024
MAX_CHUNK = 64 * 1024 * 1024


class TikTokError(Exception):
    pass


# Erros que a API devolve como codigo cru. Traduzidos aqui porque o JOGO todo
# e saber o que fazer a seguir, nao decorar o codigo.
ERROR_HELP = {
    "unaudited_client_can_only_post_to_private_accounts": (
        "While the app has not passed TikTok's audit, it can only post to a "
        "TikTok account that is itself set to private, and only with the "
        "'Only me' privacy level.\n\n"
        "Either switch the account to private (Settings > Privacy > Private "
        "account) and post as 'Only me', or test with a separate private "
        "account added as a sandbox target user."),
    "spam_risk_too_many_posts": (
        "TikTok is rate-limiting this account: too many posts in a short "
        "window. Wait a few hours and try again."),
    "spam_risk_user_banned_from_posting": (
        "TikTok has blocked this account from posting. This comes from "
        "TikTok, not from the app."),
    "reached_active_user_cap": (
        "Unaudited apps are capped on how many accounts can post in a 24 hour "
        "window. Wait for the window to reset."),
    "url_ownership_unverified": (
        "The domain of the video URL is not verified for this app. We send the "
        "file directly, so this usually means a stale configuration."),
    "privacy_level_option_mismatch": (
        "The chosen privacy level is not one the account allows. Reopen the "
        "post dialog so it reloads the options from TikTok."),
    "access_token_invalid": (
        "The TikTok session expired or was revoked. Use Connect TikTok again."),
    "scope_not_authorized": (
        "The app is missing a scope for this action. Check that Direct Post is "
        "enabled in the TikTok portal, then reconnect the account."),
}


def explain(raw):
    """Devolve a mensagem util para um erro da TikTok, ou o texto original."""
    text = str(raw)
    for code, help_text in ERROR_HELP.items():
        if code in text:
            return "%s\n\n(TikTok code: %s)" % (help_text, code)
    return text


# ---------------------------------------------------------------------------
# Credenciais
# ---------------------------------------------------------------------------
def load_token():
    if not os.path.exists(TOKEN_PATH):
        return {}
    try:
        with open(TOKEN_PATH, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def save_token(tok):
    tmp = TOKEN_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(tok, fh, indent=2)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, TOKEN_PATH)


def is_connected(cfg=None):
    """True se ha um token salvo com refresh_token.

    Nao garante que o token esta valido - garante que ja houve um login."""
    tok = load_token()
    return bool(tok.get("refresh_token") and tok.get("access_token"))


def has_credentials(cfg):
    """True when the app keys exist (bundled with the build or the user's own)."""
    return bool(app_keys.get(cfg, "tiktok_client_key")
                and app_keys.get(cfg, "tiktok_client_secret"))


NO_KEYS = ("This build has no TikTok app keys. Add your own developer keys in "
           "Settings › Accounts & Keys.")


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
def _request(url, data=None, headers=None, method=None, timeout=120,
             raw_body=False):
    headers = dict(headers or {})
    body = None
    if data is not None:
        if raw_body:
            body = data
        else:
            body = json.dumps(data).encode("utf-8")
            headers.setdefault("Content-Type", "application/json; charset=UTF-8")
    req = urllib.request.Request(url, data=body, headers=headers,
                                 method=method or ("POST" if body else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = resp.read()
            if not payload:
                return {}
            try:
                return json.loads(payload.decode("utf-8"))
            except ValueError:
                return {"_raw": payload[:200]}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:400]
        raise TikTokError("HTTP %s: %s" % (e.code, detail))
    except urllib.error.URLError as e:
        raise TikTokError("Network error: %s" % e.reason)


def _form(url, fields, timeout=60):
    body = urllib.parse.urlencode(fields).encode("utf-8")
    return _request(url, data=body, raw_body=True, method="POST",
                    timeout=timeout,
                    headers={"Content-Type":
                             "application/x-www-form-urlencoded"})


# ---------------------------------------------------------------------------
# OAuth
# ---------------------------------------------------------------------------
def exchange_code(cfg, code, verifier=None, redirect_uri=None):
    """Troca o `code` do redirect por access_token + refresh_token."""
    data = _form(API + "/oauth/token/", {
        "client_key": app_keys.get(cfg, "tiktok_client_key"),
        "client_secret": app_keys.get(cfg, "tiktok_client_secret"),
        "code": urllib.parse.unquote(code.strip()),
        "grant_type": "authorization_code",
        "redirect_uri": redirect_uri or app_keys.get(cfg, "tiktok_redirect_uri"),
        "code_verifier": verifier or "",
    })
    if "access_token" not in data:
        raise TikTokError("No access_token in the response: %s"
                          % json.dumps(data)[:300])
    data["obtained_at"] = datetime.now(timezone.utc).isoformat()
    save_token(data)
    return data


def refresh(cfg, tok=None):
    tok = tok or load_token()
    if not tok.get("refresh_token"):
        raise TikTokError("No refresh token - connect the account first.")
    data = _form(API + "/oauth/token/", {
        "client_key": app_keys.get(cfg, "tiktok_client_key"),
        "client_secret": app_keys.get(cfg, "tiktok_client_secret"),
        "grant_type": "refresh_token",
        "refresh_token": tok["refresh_token"],
    })
    if "access_token" not in data:
        raise TikTokError("Refresh failed: %s" % json.dumps(data)[:300])
    data["obtained_at"] = datetime.now(timezone.utc).isoformat()
    save_token(data)
    return data


def access_token(cfg):
    """Token valido, renovando sozinho quando esta perto de expirar."""
    tok = load_token()
    if not tok.get("access_token"):
        raise TikTokError("TikTok account not connected yet.")
    try:
        got = datetime.fromisoformat(tok.get("obtained_at", ""))
        ttl = int(tok.get("expires_in", 0))
        # Renova com folga de 5 min para nao expirar no meio de um upload.
        if datetime.now(timezone.utc) >= got + timedelta(seconds=max(ttl - 300, 0)):
            tok = refresh(cfg, tok)
    except (ValueError, TypeError):
        tok = refresh(cfg, tok)
    return tok["access_token"]


# ---------------------------------------------------------------------------
# Upload
# ---------------------------------------------------------------------------
def plan_chunks(size):
    """(chunk_size, total_chunk_count) conforme as regras do TikTok.

    Pedaco minimo 5 MB, maximo 64 MB; o ULTIMO pedaco pode ser maior que
    chunk_size, entao a contagem e um floor e o resto vai junto no final.
    Arquivo menor que o minimo sobe inteiro, em um pedaco so.
    """
    if size <= 0:
        raise TikTokError("Empty file.")
    if size <= MIN_CHUNK:
        return size, 1
    chunk = min(MAX_CHUNK, size)
    if chunk == size:
        return size, 1
    count = size // chunk
    return chunk, int(count)


def init_inbox_upload(cfg, size):
    chunk, count = plan_chunks(size)
    data = _request(API + "/post/publish/inbox/video/init/", data={
        "source_info": {
            "source": "FILE_UPLOAD",
            "video_size": size,
            "chunk_size": chunk,
            "total_chunk_count": count,
        }}, headers={"Authorization": "Bearer %s" % access_token(cfg)})
    d = (data or {}).get("data") or {}
    if not d.get("upload_url") or not d.get("publish_id"):
        raise TikTokError("init returned no upload_url: %s"
                          % json.dumps(data)[:300])
    return d["publish_id"], d["upload_url"], chunk, count


def _put_chunk(upload_url, blob, first, last, total, mime):
    req = urllib.request.Request(upload_url, data=blob, method="PUT", headers={
        "Content-Type": mime,
        "Content-Length": str(len(blob)),
        "Content-Range": "bytes %d-%d/%d" % (first, last, total),
    })
    try:
        with urllib.request.urlopen(req, timeout=600) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        raise TikTokError("chunk %d-%d failed: HTTP %s %s"
                          % (first, last, e.code,
                             e.read().decode("utf-8", "replace")[:200]))
    except urllib.error.URLError as e:
        raise TikTokError("chunk %d-%d failed: %s" % (first, last, e.reason))


def _mime(path):
    ext = os.path.splitext(path)[1].lower()
    return {".mp4": "video/mp4", ".mov": "video/quicktime",
            ".webm": "video/webm"}.get(ext, "video/mp4")


def _send_file(upload_url, path, size, chunk, count, on_progress=None):
    """Envia o arquivo em pedacos. O ultimo leva todo o resto."""
    mime = _mime(path)
    sent = 0
    with open(path, "rb") as fh:
        for i in range(count):
            want = (size - sent) if i == count - 1 else chunk
            blob = fh.read(want)
            if not blob:
                break
            _put_chunk(upload_url, blob, sent, sent + len(blob) - 1, size, mime)
            sent += len(blob)
            if on_progress:
                on_progress(sent / float(size))
    if on_progress:
        on_progress(1.0)
    return sent


def upload_to_inbox(cfg, path, on_progress=None, log=print):
    """Sobe um video para a caixa de entrada. Devolve o publish_id.

    Lembrete: nao envia legenda - o modo inbox nao aceita. Voce escreve no app.
    """
    if not os.path.exists(path):
        raise TikTokError("File not found: %s" % path)
    size = os.path.getsize(path)
    publish_id, url, chunk, count = init_inbox_upload(cfg, size)
    log("TikTok: uploading %s (%.1f MB) in %d chunk(s)"
        % (os.path.basename(path), size / 1048576.0, count))

    _send_file(url, path, size, chunk, count, on_progress)
    log("TikTok: sent. It lands in your TikTok inbox as a draft.")
    return publish_id


def publish_status(cfg, publish_id):
    data = _request(API + "/post/publish/status/fetch/",
                    data={"publish_id": publish_id},
                    headers={"Authorization": "Bearer %s" % access_token(cfg)})
    return ((data or {}).get("data") or {}).get("status", "UNKNOWN")


def wait_for_processing(cfg, publish_id, tries=10, delay=6, log=print):
    """Melhor esforco: o rascunho pode levar um tempo para aparecer no app."""
    for _ in range(tries):
        try:
            st = publish_status(cfg, publish_id)
        except TikTokError as e:
            log("TikTok: could not read status (%s)" % e)
            return "UNKNOWN"
        if st in ("PUBLISH_COMPLETE", "SEND_TO_USER_INBOX", "FAILED"):
            return st
        time.sleep(delay)
    return "PROCESSING"


# ---------------------------------------------------------------------------
# Direct Post
#
# Publica direto no perfil, com legenda. Exige o escopo video.publish e que o
# app passe pela auditoria da TikTok - enquanto nao passa, TUDO o que sair por
# aqui fica restrito a privado, independente do privacy_level pedido.
#
# A auditoria avalia a INTERFACE, nao so o codigo. As regras obrigatorias
# estao codificadas em validate_post_info() justamente para a aba nao
# conseguir viola-las por acidente:
#
#   * privacy_level escolhido pelo usuario, SEM valor padrao, e sempre um dos
#     privacy_level_options que o creator_info devolveu para aquela conta
#   * comentario/duet/stitch desligados por padrao, e cinza (nao clicaveis)
#     quando a conta do criador ja os tem desativados
#   * se o aviso de conteudo comercial estiver ligado, ao menos um entre
#     "Your Brand" e "Branded Content" precisa estar marcado
#   * conteudo de marca (Branded Content) nao pode ser privado
# ---------------------------------------------------------------------------
PRIVACY_LABELS_TT = {
    "PUBLIC_TO_EVERYONE": "Everyone",
    "MUTUAL_FOLLOW_FRIENDS": "Friends",
    "FOLLOWER_OF_CREATOR": "Followers",
    "SELF_ONLY": "Only me",
}

MUSIC_POLICY_URL = "https://www.tiktok.com/legal/page/global/music-usage-confirmation/en"
BRANDED_POLICY_URL = "https://www.tiktok.com/legal/page/global/bc-policy/en"

MUSIC_CONSENT = "By posting, you agree to TikTok's Music Usage Confirmation."
BRANDED_CONSENT = ("By posting, you agree to TikTok's Branded Content Policy "
                   "and Music Usage Confirmation.")
YOUR_BRAND_NOTE = "Your video will be labeled as 'Promotional content'."
BRANDED_NOTE = "Your video will be labeled as 'Paid partnership'."


def creator_info(cfg):
    """Dados da conta, exigidos ANTES de cada Direct Post.

    Devolve nickname, avatar, quais niveis de privacidade a conta aceita e
    quais interacoes estao desativadas. A interface e obrigada a mostrar o
    nickname para o criador saber qual conta vai receber o post.
    """
    data = _request(API + "/post/publish/creator_info/query/", data={},
                    headers={"Authorization": "Bearer %s" % access_token(cfg)})
    d = (data or {}).get("data") or {}
    if not d.get("privacy_level_options"):
        raise TikTokError("creator_info returned no privacy options: %s"
                          % json.dumps(data)[:300])
    return d


def consent_text(your_brand=False, branded_content=False):
    """O texto de consentimento muda conforme a divulgacao comercial."""
    return BRANDED_CONSENT if branded_content else MUSIC_CONSENT


def validate_post_info(info, info_creator, commercial=False,
                       your_brand=False, branded_content=False):
    """Levanta TikTokError se algo violar as regras da auditoria."""
    privacy = (info or {}).get("privacy_level")
    if not privacy:
        raise TikTokError("Pick a privacy level - there is no default on purpose.")
    allowed = info_creator.get("privacy_level_options") or []
    if privacy not in allowed:
        raise TikTokError("This account does not allow %s. Allowed: %s"
                          % (privacy, ", ".join(allowed)))
    for flag, key in (("comment_disabled", "disable_comment"),
                      ("duet_disabled", "disable_duet"),
                      ("stitch_disabled", "disable_stitch")):
        if info_creator.get(flag) and not info.get(key, True):
            raise TikTokError(
                "This account has %s turned off; it cannot be enabled here."
                % flag.replace("_disabled", ""))
    if commercial and not (your_brand or branded_content):
        raise TikTokError("Commercial disclosure is on: pick 'Your Brand', "
                          "'Branded Content', or both.")
    if branded_content and privacy == "SELF_ONLY":
        raise TikTokError("Branded content cannot be private.")
    title = (info or {}).get("title") or ""
    if len(title) > 2200:
        raise TikTokError("The caption is longer than 2200 characters.")
    return True


def build_post_info(title, privacy_level, disable_comment=True,
                    disable_duet=True, disable_stitch=True,
                    cover_ms=0, your_brand=False, branded_content=False):
    """post_info do Direct Post. Interacoes vem DESLIGADAS por padrao."""
    info = {
        "title": (title or "")[:2200],
        "privacy_level": privacy_level,
        "disable_comment": bool(disable_comment),
        "disable_duet": bool(disable_duet),
        "disable_stitch": bool(disable_stitch),
        "video_cover_timestamp_ms": int(cover_ms or 0),
    }
    if your_brand or branded_content:
        info["brand_content_toggle"] = bool(branded_content)
        info["brand_organic_toggle"] = bool(your_brand)
    return info


def direct_post(cfg, path, post_info, info_creator=None, commercial=False,
                your_brand=False, branded_content=False,
                on_progress=None, log=print):
    """Publica direto no perfil. Devolve o publish_id.

    Enquanto o app nao passar na auditoria, o post sai privado de qualquer
    forma - a TikTok sobrepoe o privacy_level.
    """
    if not os.path.exists(path):
        raise TikTokError("File not found: %s" % path)
    info_creator = info_creator or creator_info(cfg)
    validate_post_info(post_info, info_creator, commercial,
                       your_brand, branded_content)

    size = os.path.getsize(path)
    max_sec = info_creator.get("max_video_post_duration_sec")
    chunk, count = plan_chunks(size)
    data = _request(API + "/post/publish/video/init/", data={
        "post_info": post_info,
        "source_info": {"source": "FILE_UPLOAD", "video_size": size,
                        "chunk_size": chunk, "total_chunk_count": count},
    }, headers={"Authorization": "Bearer %s" % access_token(cfg)})
    d = (data or {}).get("data") or {}
    if not d.get("upload_url") or not d.get("publish_id"):
        raise TikTokError("init returned no upload_url: %s"
                          % json.dumps(data)[:300])

    log("TikTok: posting %s (%.1f MB) as %s%s"
        % (os.path.basename(path), size / 1048576.0,
           PRIVACY_LABELS_TT.get(post_info["privacy_level"],
                                 post_info["privacy_level"]),
           " [max %ss]" % max_sec if max_sec else ""))
    _send_file(d["upload_url"], path, size, chunk, count, on_progress)
    log("TikTok: sent. Processing can take a few minutes before it shows up.")
    return d["publish_id"]


# ---------------------------------------------------------------------------
# PKCE
#
# A TikTok exige PKCE para app desktop - e com uma pegadinha: o code_challenge
# e o SHA256 do verifier em HEXADECIMAL, nao o base64url que o RFC 7636 usa e
# que toda biblioteca de PKCE produz. Usar base64url aqui falha sem mensagem
# util. Por isso nao dependemos de nenhuma lib para isso.
# ---------------------------------------------------------------------------
VERIFIER_CHARS = ("ABCDEFGHIJKLMNOPQRSTUVWXYZ"
                  "abcdefghijklmnopqrstuvwxyz0123456789-._~")


def make_verifier(length=64):
    """String aleatoria de 43 a 128 caracteres do conjunto nao reservado."""
    length = max(43, min(128, length))
    return "".join(secrets.choice(VERIFIER_CHARS) for _ in range(length))


def make_challenge(verifier):
    """SHA256 do verifier em HEX - o formato que a TikTok espera."""
    return hashlib.sha256(verifier.encode("ascii")).hexdigest()


def authorize_url_pkce(cfg, verifier, state, redirect_uri):
    if not has_credentials(cfg):
        raise TikTokError(NO_KEYS)
    params = {
        "client_key": app_keys.get(cfg, "tiktok_client_key"),
        "scope": SCOPES,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "state": state,
        "code_challenge": make_challenge(verifier),
        "code_challenge_method": "S256",
    }
    return AUTH_URL + "?" + urllib.parse.urlencode(params)


class _CallbackHandler(BaseHTTPRequestHandler):
    """Recebe o redirect do navegador e guarda o `code`."""

    code = None
    error = None
    state = None

    log_cb = None            # definido por connect(), para aparecer na interface

    def do_GET(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if _CallbackHandler.log_cb:
            _CallbackHandler.log_cb(
                "TikTok: callback hit %s (code=%s, error=%s)"
                % (urllib.parse.urlparse(self.path).path,
                   "yes" if q.get("code") else "no",
                   (q.get("error") or ["no"])[0]))
        if not q.get("code") and not q.get("error"):
            # Favicon e afins batem aqui tambem; nao e a resposta do TikTok.
            self.send_response(204)
            self.end_headers()
            return
        _CallbackHandler.code = (q.get("code") or [None])[0]
        _CallbackHandler.error = (q.get("error_description")
                                  or q.get("error") or [None])[0]
        _CallbackHandler.state = (q.get("state") or [None])[0]
        ok = bool(_CallbackHandler.code)
        body = ("<html><body style='font-family:Segoe UI,sans-serif;"
                "background:#17181c;color:#e8eaed;text-align:center;"
                "padding-top:80px'><h2>%s</h2><p>%s</p></body></html>"
                % ("TikTok connected" if ok else "Could not connect",
                   "You can close this tab and go back to the app."
                   if ok else (_CallbackHandler.error or "No code received."))
                ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_a):
        pass            # sem ruido no console


class _DualStackServer(HTTPServer):
    """Escuta em IPv4 e IPv6 ao mesmo tempo.

    No Windows, `localhost` resolve para ::1 ANTES de 127.0.0.1. Um servidor
    preso em 127.0.0.1 recusa a conexao IPv6 do navegador, e dependendo do
    navegador ele desiste em vez de tentar o IPv4 - o app fica esperando um
    callback que nunca chega.
    """
    address_family = socket.AF_INET6

    def server_bind(self):
        try:
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        except (AttributeError, OSError):
            pass          # sem dual-stack: o fallback IPv4 cobre
        HTTPServer.server_bind(self)


def _make_server(port):
    """Dual-stack quando o sistema deixa; IPv4 puro quando nao."""
    try:
        return _DualStackServer(("::", port), _CallbackHandler)
    except OSError:
        return HTTPServer(("0.0.0.0", port), _CallbackHandler)


def _listen(cfg):
    """Start the callback server; returns (server, concrete redirect URI).

    A registered redirect with a wildcard port (http://127.0.0.1:*/callback/)
    takes any free port; one with a fixed port uses exactly that port."""
    uri = app_keys.get(cfg, "tiktok_redirect_uri")
    parsed = urllib.parse.urlparse(uri.replace(":*", ":0"))
    if parsed.hostname not in ("127.0.0.1", "localhost"):
        raise TikTokError("The redirect URI must point at 127.0.0.1 or "
                          "localhost, e.g. %s" % app_keys.DEFAULT_TIKTOK_REDIRECT)
    if parsed.port is None:
        raise TikTokError("The redirect URI needs a port (or *), e.g. %s"
                          % app_keys.DEFAULT_TIKTOK_REDIRECT)
    if parsed.hostname == "127.0.0.1":
        server = HTTPServer(("127.0.0.1", parsed.port), _CallbackHandler)
    else:
        server = _make_server(parsed.port)
    port = server.server_address[1]
    concrete = urllib.parse.urlunparse(parsed._replace(
        netloc="%s:%d" % (parsed.hostname, port)))
    return server, concrete


def connect(cfg, timeout=180, log=print):
    """Full flow: open the browser, catch the code, trade it for a token.

    The redirect points at this PC, so a tiny local server receives the code -
    nothing has to be copied from the address bar."""
    if not has_credentials(cfg):
        raise TikTokError(NO_KEYS)
    verifier = make_verifier()
    state = secrets.token_urlsafe(16)

    _CallbackHandler.code = _CallbackHandler.error = _CallbackHandler.state = None
    _CallbackHandler.log_cb = log
    server, redirect_uri = _listen(cfg)
    url = authorize_url_pkce(cfg, verifier, state, redirect_uri)
    server.timeout = 1
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    log("TikTok: waiting for the browser on %s" % redirect_uri)
    log("TikTok: if the browser did not open, paste this URL in it:")
    log(url)
    webbrowser.open(url)

    deadline = time.time() + timeout
    try:
        while time.time() < deadline:
            if _CallbackHandler.code or _CallbackHandler.error:
                break
            time.sleep(0.4)
    finally:
        server.shutdown()
        server.server_close()

    if _CallbackHandler.error:
        raise TikTokError("TikTok refused: %s" % _CallbackHandler.error)
    if not _CallbackHandler.code:
        raise TikTokError("Timed out waiting for authorization.")
    if _CallbackHandler.state != state:
        raise TikTokError("The login answer did not match this request - "
                          "try connecting again.")
    return exchange_code(cfg, _CallbackHandler.code, verifier=verifier,
                         redirect_uri=redirect_uri)
