# -*- coding: utf-8 -*-
"""Ponte entre as threads de trabalho e a interface.

O Tk nao e thread-safe. Ate aqui as threads chamavam widget.after(0, fn): isso
e uma chamada ao Tcl feita de FORA da thread principal. Na maior parte do
tempo funciona, mas levanta "main thread is not in main loop" ou TclError se
a janela/dialogo ja foi destruido, e pode travar o app quando a interface esta
ocupada. Aqui a thread so poe a chamada numa queue.Queue (isso sim e seguro) e
quem executa e a propria interface, num after() armado por ela mesma.

    from .uithread import post
    post(self.status.configure, text="Done")     # de qualquer thread
"""
import queue
import threading
import tkinter

_calls = queue.Queue()
_root = None
_main = threading.main_thread()
TICK_MS = 25


def install(root):
    """Chamado uma vez pela janela principal."""
    global _root
    _root = root
    root.after(TICK_MS, _tick)


def post(fn, *args, **kw):
    """Agenda fn(*args) na thread da interface. Seguro de qualquer thread."""
    if _root is None:
        # Sem janela (testes, scripts): so da para chamar direto.
        if threading.current_thread() is _main:
            fn(*args, **kw)
        return
    _calls.put((fn, args, kw))


def _tick():
    root = _root
    if root is None:
        return
    # Rearma ANTES de esvaziar: uma chamada pode abrir um dialogo modal
    # (wait_window) e ficar minutos sem voltar; as outras nao podem esperar.
    try:
        root.after(TICK_MS, _tick)
    except tkinter.TclError:
        return                              # a janela fechou
    for _ in range(200):                    # teto por tick: a tela nao congela
        try:
            fn, args, kw = _calls.get_nowait()
        except queue.Empty:
            return
        try:
            fn(*args, **kw)
        except tkinter.TclError:
            pass                            # o widget ja nao existe
        except Exception:
            try:
                root.report_callback_exception(*__import__("sys").exc_info())
            except Exception:
                pass
