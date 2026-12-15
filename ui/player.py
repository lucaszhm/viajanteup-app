# -*- coding: utf-8 -*-
"""Mini-player: a pre-visualizacao do video, encaixada no canto do app.

O Tk nao toca video. Quem toca e o ffplay (vem junto com o ffmpeg), numa
janela sem borda que o app:
  * posiciona no canto superior direito da area de conteudo;
  * adota como janela "filha" (owner): fica por cima do app, some quando ele
    minimiza e nao fica por cima dos outros programas;
  * acompanha quando a janela do app e movida ou redimensionada.

Um video por vez. `toggle()` com o mesmo arquivo fecha - e o que faz a tecla
Espaco abrir e fechar. Sem ffplay no PC, cai no player padrao do Windows.

    player = MiniPlayer(shell)
    player.toggle(path, "Titulo")      # -> "opened" | "closed" | "external"
"""
import ctypes
import os
import shutil
import subprocess
from ctypes import wintypes

import customtkinter as ctk

import appdata
import upload_short as core

NO_WINDOW = 0x08000000          # CREATE_NO_WINDOW: sem console piscando
TALL = 600                      # altura alvo de um video vertical (px logicos)
WIDE = 520                      # largura alvo de um video horizontal
MARGIN = 16
KEEP_FREE = 64                  # sobra embaixo, para os toasts aparecerem
TOP_SKIP = 58                   # nao cobre a barra do topo (busca, + Add Short)

_user32 = ctypes.windll.user32 if os.name == "nt" else None


def find_ffplay():
    """bin/ffplay.exe do app ou o ffplay do PATH. None se nao houver."""
    local = os.path.join(appdata.BIN_DIR, "ffplay.exe")
    if os.path.exists(local):
        return local
    return shutil.which("ffplay")


def video_size(path):
    """(largura, altura) pelo ffprobe de bin/. None se nao der para saber."""
    probe = os.path.join(appdata.BIN_DIR, "ffprobe.exe")
    if not os.path.exists(probe):
        probe = shutil.which("ffprobe")
    if not probe:
        return None
    try:
        r = subprocess.run(
            [probe, "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=width,height:stream_side_data=rotation", "-of", "csv=p=0",
             path],
            capture_output=True, timeout=5, creationflags=NO_WINDOW)
        nums = [int(x) for x in
                r.stdout.decode("ascii", "replace").replace("\n", ",").split(",")
                if x.strip().lstrip("-").isdigit()]
        if len(nums) < 2 or nums[0] <= 0 or nums[1] <= 0:
            return None
        w, h = nums[0], nums[1]
        if len(nums) > 2 and abs(nums[2]) in (90, 270):
            w, h = h, w                      # gravado deitado, exibido em pe
        return w, h
    except Exception:
        return None


def _window_of(pid):
    """A janela visivel de um processo, ou None."""
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _lp):
        p = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value == pid and _user32.IsWindowVisible(hwnd):
            found.append(hwnd)
            return False
        return True

    _user32.EnumWindows(each, 0)
    return found[0] if found else None


class MiniPlayer(object):
    def __init__(self, shell):
        self.shell = shell
        self.proc = None
        self.path = None
        self.hwnd = None
        self._size = (0, 0)
        self._move_job = None
        shell.bind("<Configure>", self._on_configure, add="+")

    # ------------------------------------------------------------- estado
    def is_open(self):
        return self.proc is not None and self.proc.poll() is None

    def toggle(self, path, title=""):
        if self.is_open() and self.path == path:
            self.close()
            return "closed"
        return self.play(path, title)

    def close(self):
        proc, self.proc, self.path, self.hwnd = self.proc, None, None, None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

    # --------------------------------------------------------------- tocar
    def _box(self, path):
        """(x, y, w, h) em pixels de tela, dentro da area de conteudo."""
        body = self.shell.body
        s = ctk.ScalingTracker.get_widget_scaling(self.shell)
        bw, bh = body.winfo_width(), body.winfo_height()
        vw, vh = video_size(path) or (9, 16)
        if vh >= vw:
            h = min(int(TALL * s), bh - int((KEEP_FREE + TOP_SKIP) * s))
            h = max(h, int(240 * s))
            w = int(h * vw / vh)
        else:
            w = min(int(WIDE * s), bw - 2 * int(MARGIN * s))
            h = int(w * vh / vw)
        x = body.winfo_rootx() + bw - w - int(MARGIN * s)
        y = body.winfo_rooty() + int(TOP_SKIP * s)
        return x, y, w, h

    def play(self, path, title=""):
        self.close()
        exe = find_ffplay()
        if not exe:
            os.startfile(path)               # sem ffplay: player do Windows
            return "external"
        x, y, w, h = self._box(path)
        self._size = (w, h)
        args = [exe, "-hide_banner", "-loglevel", "quiet", "-autoexit",
                "-noborder", "-x", str(w), "-y", str(h),
                "-left", str(x), "-top", str(y),
                "-window_title", "Preview - %s" % (title or os.path.basename(path)),
                path]
        self.proc = subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        self.path = path
        self.hwnd = None
        self._adopt(self.proc, 0)
        self._watch(self.proc)
        return "opened"

    def _adopt(self, proc, tries):
        """Espera a janela do ffplay nascer, poe no lugar e devolve o foco ao
        app (assim o Espaco continua fechando a pre-visualizacao)."""
        if proc is not self.proc or proc.poll() is not None:
            return
        hwnd = _window_of(proc.pid)
        if hwnd is None:
            if tries < 40:                    # ate ~4 s
                self.shell.after(100, lambda: self._adopt(proc, tries + 1))
            return
        self.hwnd = hwnd
        app = self._app_hwnd()
        try:
            # GWLP_HWNDPARENT (-8) troca o DONO da janela: fica acima do app,
            # minimiza com ele e nao cobre os outros programas.
            setlong = _user32.SetWindowLongPtrW
            setlong.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
            setlong.restype = ctypes.c_void_p
            setlong(hwnd, -8, app)
        except Exception:
            pass
        self._place()
        self._refocus(app)

    def _refocus(self, app):
        """O ffplay nasce com o foco. O Windows so deixa outra janela pegar o
        foco de volta se o pedido vier "de dentro" da que esta na frente -
        dai o AttachThreadInput em volta do SetForegroundWindow."""
        try:
            k32 = ctypes.windll.kernel32
            fg = _user32.GetForegroundWindow()
            t_fg = _user32.GetWindowThreadProcessId(fg, None)
            t_me = k32.GetCurrentThreadId()
            joined = bool(t_fg and t_fg != t_me
                          and _user32.AttachThreadInput(t_me, t_fg, True))
            try:
                _user32.SetForegroundWindow(app)
            finally:
                if joined:
                    _user32.AttachThreadInput(t_me, t_fg, False)
            self.shell.focus_force()
        except Exception:
            pass

    def _app_hwnd(self):
        wid = self.shell.winfo_id()
        return _user32.GetParent(wid) or wid

    def _place(self):
        if not self.hwnd or not self.is_open():
            return
        try:
            x, y, _w, _h = self._box(self.path)
            w, h = self._size
            # SWP_NOACTIVATE | SWP_NOZORDER: so move, nao rouba o foco
            _user32.SetWindowPos(self.hwnd, 0, x, y, w, h, 0x0010 | 0x0004)
        except Exception:
            pass

    def _on_configure(self, e):
        if e.widget is not self.shell or not self.hwnd:
            return
        if self._move_job is None:
            self._move_job = self.shell.after(30, self._moved)

    def _moved(self):
        self._move_job = None
        self._place()

    def _watch(self, proc):
        """O video acabou (ou o usuario fechou com Esc/Q na janela dele)."""
        if proc is not self.proc:
            return
        if proc.poll() is not None:
            self.proc, self.path, self.hwnd = None, None, None
            return
        self.shell.after(400, lambda: self._watch(proc))
