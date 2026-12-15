"""Link publico TEMPORARIO para um arquivo local (Cloudflare Quick Tunnel).

Para que serve: o Instagram processa o Reel em segundo plano quando ele mesmo
baixa o video de um link (video_url). Pelo envio direto (rupload) ele processa
com a conexao aberta e desiste em ~35 s - e o que derrubava os Reels (13/11).
Links do Facebook ele recusa ("Blocked by fwdproxy"), entao o PC serve o
arquivo por alguns minutos atraves de um tunel da Cloudflare:

- `bin/cloudflared.exe` (oficial, assinado pela Cloudflare). Quick Tunnel:
  gratis, sem conta; endereco aleatorio *.trycloudflare.com que morre quando o
  processo fecha.
- O servidor local ouve so em 127.0.0.1 e responde so a UM caminho com um
  token aleatorio (/<token>/video.mp4); qualquer outro pedido leva 404.
- Tudo fecha ao sair do `with serve(...)`.
"""
import contextlib
import http.server
import os
import re
import secrets
import subprocess
import threading
import time
import urllib.error
import urllib.request

import paths

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


class LinkError(Exception):
    pass


def cloudflared_exe():
    p = os.path.join(paths.BIN_DIR, "cloudflared.exe" if os.name == "nt" else "cloudflared")
    return p if os.path.isfile(p) else None


def available():
    return cloudflared_exe() is not None


def _handler(file_path, route):
    size = os.path.getsize(file_path)

    class H(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _serve(self, body):
            if self.path.split("?")[0] != route:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            start, end = 0, size - 1
            rng = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range", "") or "")
            if rng and (rng.group(1) or rng.group(2)):
                if rng.group(1):
                    start = int(rng.group(1))
                    end = min(int(rng.group(2)), size - 1) if rng.group(2) else size - 1
                else:                                 # bytes=-N (ultimos N)
                    start = max(0, size - int(rng.group(2)))
                if start > end or start >= size:
                    self.send_response(416)
                    self.send_header("Content-Range", "bytes */%d" % size)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self.send_response(206)
                self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
            else:
                self.send_response(200)
            n = end - start + 1
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(n))
            self.end_headers()
            if not body:
                return
            with open(file_path, "rb") as fh:
                fh.seek(start)
                while n > 0:
                    chunk = fh.read(min(1 << 20, n))
                    if not chunk:
                        break
                    try:
                        self.wfile.write(chunk)
                    except OSError:
                        return
                    n -= len(chunk)

        def do_GET(self):
            self._serve(True)

        def do_HEAD(self):
            self._serve(False)

    return H


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass            # conexao derrubada pelo tunel ao fechar: ruido, nao erro


@contextlib.contextmanager
def serve(file_path, log=print, start_timeout=90):
    """with serve(arquivo) as url: ... - url publica valida so dentro do bloco."""
    exe = cloudflared_exe()
    if not exe:
        raise LinkError("bin/cloudflared.exe not found")
    route = "/%s/video.mp4" % secrets.token_urlsafe(24)
    httpd = _Server(("127.0.0.1", 0), _handler(file_path, route))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    proc = subprocess.Popen(
        [exe, "tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:%d" % port],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        creationflags=NO_WINDOW, text=True, encoding="utf-8", errors="replace")
    found, tail = [], []

    def reader():
        for line in proc.stderr:            # tem que ler sempre, senao o pipe enche
            tail.append(line.strip())
            del tail[:-15]
            m = URL_RE.search(line)
            if m and not found:
                found.append(m.group(0))
    threading.Thread(target=reader, daemon=True).start()
    try:
        deadline = time.time() + start_timeout
        while not found:
            if proc.poll() is not None or time.time() > deadline:
                raise LinkError("tunnel did not start: %s" % " | ".join(tail[-4:]))
            time.sleep(0.5)
        url = found[0] + route
        # O nome *.trycloudflare.com leva alguns segundos para valer.
        last = None
        while True:
            try:
                req = urllib.request.Request(url, method="HEAD")
                with urllib.request.urlopen(req, timeout=15) as r:
                    if r.status == 200:
                        break
            except (urllib.error.URLError, OSError) as e:
                last = e
            if proc.poll() is not None or time.time() > deadline:
                raise LinkError("tunnel not reachable: %s" % last)
            time.sleep(2)
        log("Public link ready for Instagram (temporary).")
        yield url
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=10)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        httpd.shutdown()
        httpd.server_close()
