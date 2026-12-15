#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ViajanteUp - entry point.

The window itself lives in the `ui` package:

    ui/theme.py        colours, fonts, dark ttk.Treeview style
    ui/shell.py        window, sidebar, page switching
    ui/tab_*.py        one file per tab
    ui/dialogs.py      edit / bulk edit / auto-schedule / AI optimize
    ui/settings.py     settings window

Everything about uploading, scheduling and the manifest stays in
upload_short.py - this file only decides that a window should open.
"""
import os
import sys

APP_NAME = "ViajanteUp"           # igual ao ui.shell.APP_NAME, de proposito:
                                  # este arquivo acha a janela pelo titulo
                                  # antes de importar o pacote ui.
_MUTEX_HANDLE = None              # kept alive for the process lifetime

# Command-line actions handled by upload_short.main() instead of the window.
CLI_FLAGS = ("--run", "--reschedule", "--post-comments", "--collect-stats",
             "--sync-localizations", "--upload-long", "--login", "--dry-run")


def single_instance_or_focus():
    """True if we are the first instance. If one is already running, bring its
    window to the front and return False so this one can exit quietly."""
    if os.name != "nt":
        return True
    import ctypes
    global _MUTEX_HANDLE
    kernel32 = ctypes.windll.kernel32
    user32 = ctypes.windll.user32
    _MUTEX_HANDLE = kernel32.CreateMutexW(None, False,
                                          "ViajanteUp.Public.Window")
    ERROR_ALREADY_EXISTS = 183
    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        # Tem que ser exatamente o title() da janela, ou o foco nao volta.
        hwnd = user32.FindWindowW(None, APP_NAME)
        if hwnd:
            user32.ShowWindow(hwnd, 9)          # SW_RESTORE
            user32.SetForegroundWindow(hwnd)
        return False
    return True


def main():
    import upload_short as core
    from ui.shell import AppShell, DND_OK
    from ui.pages import build

    cfg = core.load_config()
    # The language must be set before any widget exists: every text goes
    # through i18n when the widget is created.
    import i18n
    i18n.set_language(cfg.get("language") or i18n.system_language())
    if not cfg.get("first_run_done"):
        from ui.welcome import run_welcome
        cfg = run_welcome(cfg)
        if cfg is None:          # closed the welcome window: nothing saved
            return
        i18n.set_language(cfg.get("language") or "en")
    app = AppShell(cfg=cfg, mode=cfg.get("ui_theme", "light"))
    app.restart_hook = lambda: _restart(app)
    build(app)

    try:
        nxt = core.query_next_run()
        if nxt:
            app.set_next_run("⏰ Next run: %s" % nxt)
    except Exception:
        pass
    app.after_idle(app.settle)
    app.after(2500, app.check_tokens)
    app.watch_errors()
    app.log("Ready." + ("  Drag-and-drop enabled." if DND_OK else
                        "  Drag-and-drop unavailable."))
    app.mainloop()


def _restart(app):
    """Open a fresh copy of the app and close this one (language change).
    The single-instance mutex is released first, or the new copy would just
    focus this window and quit."""
    import subprocess
    global _MUTEX_HANDLE
    if _MUTEX_HANDLE:
        try:
            import ctypes
            ctypes.windll.kernel32.CloseHandle(_MUTEX_HANDLE)
        except Exception:
            pass
        _MUTEX_HANDLE = None
    if getattr(sys, "frozen", False):
        cmd = [sys.executable]
    else:
        cmd = [sys.executable, os.path.abspath(__file__)]
    try:
        subprocess.Popen(cmd, close_fds=True)
    finally:
        app.destroy()


def _diag():
    """Monta a janela, escreve a arvore de widgets em logs/diag.log e sai.

    Existe porque um .exe sem console nao conta nada: quando a tela aparece
    diferente do que aparece em dev, nao ha print, nao ha traceback, so uma
    area em branco. Isto desce a arvore medindo cada widget - um filho com
    mapped=False ou altura 1 aponta o culpado em segundos.

        ViajanteUp.exe --diag
    """
    import upload_short as core
    from ui.shell import AppShell
    from ui.pages import build

    import appdata
    base = appdata.DATA_DIR
    destino = os.path.join(base, "logs", "diag.log")
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    linhas = []

    def diz(txt):
        linhas.append(txt)

    app = AppShell(cfg=core.load_config())
    build(app)
    app.update_idletasks()
    app.update()

    diz("frozen=%s  base=%s" % (getattr(sys, "frozen", False), base))
    try:
        import customtkinter as ctk
        diz("customtkinter=%s  appearance=%s"
            % (ctk.__version__, ctk.get_appearance_mode()))
    except Exception as e:
        diz("customtkinter: %s" % e)
    try:
        from ui import icons
        diz("assets=%s  existe=%s" % (icons.ASSETS, os.path.isdir(icons.ASSETS)))
        for chave in icons.PLATFORMS:
            diz("  icone %-9s -> %s" % (chave, icons.platform_icon(chave)))
    except Exception as e:
        import traceback
        diz("icons FALHOU: %s\n%s" % (e, traceback.format_exc()))

    def desce(w, nivel=0, limite=12):
        try:
            diz("%s%-24s mapped=%-5s %4dx%-4d +%d+%d"
                % ("  " * nivel, w.__class__.__name__, bool(w.winfo_ismapped()),
                   w.winfo_width(), w.winfo_height(), w.winfo_x(), w.winfo_y()))
        except Exception as e:
            diz("%s<erro: %s>" % ("  " * nivel, e))
            return
        if nivel < limite:
            for c in w.winfo_children():
                desce(c, nivel + 1, limite)

    diz("\n--- arvore (via update) ---")
    desce(app)

    # E agora o caminho de verdade: mainloop. O update() acima prova que os
    # widgets existem e tem tamanho; so o mainloop prova que eles PINTAM.
    def depois():
        diz("\n--- arvore (via mainloop, 3s) ---")
        desce(app)
        try:
            from PIL import ImageGrab
            x, y = app.winfo_rootx(), app.winfo_rooty()
            tiro = os.path.join(base, "logs", "diag.png")
            ImageGrab.grab(bbox=(x, y, x + app.winfo_width(),
                                 y + app.winfo_height())).save(tiro)
            diz("print da janela: %s" % tiro)
        except Exception as e:
            diz("print falhou: %s" % e)
        app.destroy()

    app.after(3000, depois)
    app.mainloop()

    with open(destino, "w", encoding="utf-8") as fh:
        fh.write("\n".join(linhas))
    return destino


def _crash(exc):
    """Writes the traceback to logs/crash.log and shows it.

    In a windowed .exe there is no console: an unhandled exception only
    produces PyInstaller's useless "Unhandled exception in script" box. This
    keeps the actual traceback somewhere readable.
    """
    import traceback
    from datetime import datetime
    import appdata
    path = os.path.join(appdata.LOG_DIR, "crash.log")
    text = "".join(traceback.format_exception(type(exc), exc,
                                              exc.__traceback__))
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("\n==== %s ====\n%s" % (datetime.now(), text))
    except Exception:
        pass
    try:
        from tkinter import messagebox
        messagebox.showerror("%s crashed" % APP_NAME,
                             "%s\n\nFull traceback saved to:\n%s"
                             % (text.strip().splitlines()[-1], path))
    except Exception:
        pass


if __name__ == "__main__":
    # Background pass (the Windows task runs "ViajanteUp.exe --run"), and the
    # other command-line actions of upload_short.py. No window, no mutex: it
    # must work while the window is open.
    if any(a in sys.argv for a in CLI_FLAGS):
        try:
            import upload_short
            sys.exit(upload_short.main() or 0)
        except SystemExit:
            raise
        except Exception:
            import traceback
            from datetime import datetime
            try:
                import appdata
                os.makedirs(appdata.LOG_DIR, exist_ok=True)
                with open(os.path.join(appdata.LOG_DIR, "crash.log"), "a",
                          encoding="utf-8") as fh:
                    fh.write("\n==== %s (--run) ====\n%s"
                             % (datetime.now(), traceback.format_exc()))
            except Exception:
                pass
            sys.exit(1)

    # O diagnostico roda antes do mutex: precisa funcionar com o app aberto.
    if "--diag" in sys.argv:
        try:
            destino = _diag()
        except Exception as e:
            _crash(e)
            sys.exit(1)
        # Nada de print aqui: num .exe windowed sys.stdout e None e o print
        # levanta, caindo no _crash, que abre um messagebox e trava o
        # processo esperando um clique que ninguem vai dar.
        try:
            sys.stdout.write(destino + "\n")
        except Exception:
            pass
        sys.exit(0)
    if single_instance_or_focus():
        try:
            main()
        except Exception as e:
            _crash(e)
            sys.exit(1)
    else:
        sys.exit(0)
