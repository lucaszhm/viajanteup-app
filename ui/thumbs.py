# -*- coding: utf-8 -*-
"""Miniaturas 9:16 dos videos da fila, para os cartoes.

O quadro vem do proprio arquivo (ffmpeg de bin/, aos 1,5 s - e onde o texto
gancho ja esta na tela) e fica em cache/thumbs, com o nome amarrado ao
caminho, tamanho e data do arquivo: trocar o video gera miniatura nova.

O ffmpeg roda numa thread so, fora da interface. O Tk nao aceita ser
mexido de outra thread, entao o resultado volta por uma fila que a interface
le com after() - quem pediu recebe a CTkImage no callback, ja na thread
principal.
"""
import collections
import hashlib
import os

import appdata
import queue
import subprocess
import threading

import upload_short as core

W, H = 108, 192          # 2x do tamanho exibido (54x96), para telas HiDPI
RADIUS = 16              # 8 px logicos
CACHE = os.path.join(appdata.CACHE_DIR, "thumbs")
FFMPEG = os.path.join(appdata.BIN_DIR, "ffmpeg.exe")
NO_WINDOW = 0x08000000   # CREATE_NO_WINDOW: sem piscar console

_jobs = queue.Queue()
_done = queue.Queue()
_thread = None
# caminho do png -> CTkImage. LRU com teto: cada imagem sao ~80 KB, entao o
# custo e baixo, mas sem teto a lista cresceria para sempre numa sessao longa.
# Quem esta na tela segura a propria referencia (o CTkLabel), entao tirar
# daqui nunca apaga uma miniatura visivel.
_images = collections.OrderedDict()
MAX_IMAGES = 240


def _cache_path(src):
    try:
        st = os.stat(src)
    except OSError:
        return None
    h = hashlib.sha1(("%s|%d|%d" % (src, st.st_size, int(st.st_mtime)))
                     .encode("utf-8")).hexdigest()[:20]
    return os.path.join(CACHE, h + ".png")


def _round(png):
    from PIL import Image, ImageDraw
    with Image.open(png) as raw:           # fecha o arquivo: no Windows um
        img = raw.convert("RGBA").resize((W, H))   # handle aberto trava o replace
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, W - 1, H - 1), RADIUS, fill=255)
    img.putalpha(mask)
    img.save(png)


def _work():
    while True:
        src, out, cb = _jobs.get()
        ok = os.path.exists(out)
        if not ok and os.path.exists(FFMPEG):
            try:
                os.makedirs(CACHE, exist_ok=True)
                tmp = out + ".tmp.png"
                subprocess.run(
                    [FFMPEG, "-v", "error", "-y", "-ss", "1.5", "-i", src,
                     "-frames:v", "1", "-vf",
                     "scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d"
                     % (W, H, W, H), tmp],
                    timeout=30, creationflags=NO_WINDOW,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if os.path.exists(tmp):
                    _round(tmp)
                    os.replace(tmp, out)
                    ok = True
            except Exception:
                ok = False
        _done.put((out if ok else None, cb))


def request(widget, src, callback):
    """Pede a miniatura de `src`. `callback(CTkImage ou None)` roda na thread
    da interface. Devolve True se ja havia imagem pronta (callback chamado
    na hora)."""
    global _thread
    out = _cache_path(src) if src else None
    if out is None:
        callback(None)
        return True
    if out in _images:
        callback(_load(out))
        return True
    if os.path.exists(out):
        callback(_load(out))
        return True
    if _thread is None:
        _thread = threading.Thread(target=_work, daemon=True)
        _thread.start()
    _jobs.put((src, out, callback))
    _poll(widget)
    return False


_polling = set()


def _poll(widget):
    root = widget.winfo_toplevel()
    if id(root) in _polling:
        return
    _polling.add(id(root))

    def tick():
        try:
            while True:
                out, cb = _done.get_nowait()
                try:
                    cb(_load(out) if out else None)
                except Exception:
                    pass                    # o cartao pode ter sido destruido
        except queue.Empty:
            pass
        try:
            root.after(120, tick)
        except Exception:
            _polling.discard(id(root))
    root.after(120, tick)


def _load(png):
    if png in _images:
        _images.move_to_end(png)
        return _images[png]
    import customtkinter as ctk
    from PIL import Image
    with Image.open(png) as raw:           # le tudo e fecha: sem handle preso
        img = raw.copy()
    _images[png] = ctk.CTkImage(light_image=img, dark_image=img, size=(W // 2, H // 2))
    while len(_images) > MAX_IMAGES:
        _images.popitem(last=False)
    return _images[png]
