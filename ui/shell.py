# -*- coding: utf-8 -*-
"""Casca da aplicacao: janela, barra lateral, area de conteudo e rodape.

As abas nao conhecem a janela: cada uma e um CTkFrame registrado via
`add_page()`. Isso e o que permite acrescentar TikTok e Bilibili depois sem
reabrir este arquivo.

Rode `py -m ui.shell` para ver a casca sozinha, com paginas de exemplo.
"""
import tkinter as tk

import customtkinter as ctk

from . import theme as T
from . import uithread
from . import tokens as K

APP_NAME = "ViajanteUp"

# ---------------------------------------------------------------------------
# Raiz com drag-and-drop.
#
# tkinterdnd2 exige que a raiz seja TkinterDnD.Tk(); o CustomTkinter exige
# CTk(). Os dois brigam porque cada um quer ser a janela principal. A saida e
# herdar de ambos e carregar a extensao tkdnd na mao - que e o que
# TkinterDnD.Tk() faz internamente no __init__ dele.
# ---------------------------------------------------------------------------
try:
    from tkinterdnd2 import TkinterDnD, DND_FILES

    class Root(ctk.CTk, TkinterDnD.DnDWrapper):
        """CTk com drag-and-drop funcionando."""
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            self.TkdndVersion = TkinterDnD._require(self)

    DND_OK = True
except Exception:                      # tkinterdnd2 ausente ou tkdnd quebrado
    class Root(ctk.CTk):
        pass

    DND_FILES = None
    DND_OK = False


class NavButton(ctk.CTkButton):
    """Item da barra lateral. Fica preenchido quando e a pagina ativa."""

    def __init__(self, master, text, command, icon=""):
        from i18n import tr
        text = tr(text)
        super().__init__(
            master, text=("%s   %s" % (icon, text)) if icon else text,
            command=command, anchor="w",
            height=40, corner_radius=K.RADIUS_MD, font=K.font("nav"),
            fg_color="transparent", text_color=K.TEXT_SECONDARY,
            hover_color=K.SURFACE_SUBTLE)
        self._active = False

    def set_active(self, active):
        """Ativo: fundo roxo suave e texto roxo, no lugar do bloco solido."""
        if active == self._active:
            return
        self._active = active
        self.configure(
            fg_color=K.BRAND_ACCENT_SOFT if active else "transparent",
            hover_color=K.BRAND_ACCENT_SOFT if active else K.SURFACE_SUBTLE,
            text_color=K.BRAND_ACCENT if active else K.TEXT_SECONDARY,
            font=K.font("body-strong" if active else "nav"))


class AppShell(Root):
    """Janela principal. As abas se registram com add_page()."""

    def _fit_to_screen(self, w, h, min_w, min_h):
        """Size in CTk units that fits the screen at any Windows display scale.

        CTk multiplies geometry by the display scale (1.5 at 150%), while the
        screen size is in real pixels: 740 tall becomes 1110 px and runs past
        a 1080p screen. Leave room for the taskbar."""
        try:
            scale = ctk.ScalingTracker.get_window_scaling(self) or 1.0
        except Exception:
            scale = 1.0
        avail_w = int((self.winfo_screenwidth() - 40) / scale)
        avail_h = int((self.winfo_screenheight() - 100) / scale)
        w, h = min(w, avail_w), min(h, avail_h)
        self.minsize(min(min_w, w), min(min_h, h))
        self.geometry("%dx%d+%d+%d" % (w, h, 20, 10))

    def __init__(self, cfg=None, title=APP_NAME, mode="dark"):
        self.cfg = cfg if cfg is not None else {}
        T.apply_mode(mode)
        super().__init__()
        self.title(title)
        self._fit_to_screen(1180, 740, 1000, 640)
        self.configure(fg_color=T.BG_APP)

        # coluna 0 = sidebar (fixa), coluna 1 = conteudo (estica)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_sidebar()
        self._build_content()
        self._build_footer()

        self._pages = {}          # key -> (frame, NavButton)
        self._current = None
        T.style_treeview(self)

        # Threads de trabalho falam com a interface por aqui (ui/uithread.py).
        uithread.install(self)
        # Fechar no meio de um envio ou de um render deixava processos soltos
        # (ffmpeg, py, o render do DaVinci). Cada aba registra um aviso.
        self._busy_checks = []      # () -> texto do que esta rodando, ou falso
        self._closers = []          # () -> None, chamado antes de fechar
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # Atalhos (rodada 4). Ligados na janela principal: valem para
        # qualquer pagina, e nao para os dialogos (que sao outra janela).
        self._player = None
        self._closers.append(self.close_preview)
        for seq, name in (("<KeyPress-space>", "space"), ("<Delete>", "delete"),
                          ("<Control-f>", "find"), ("<Control-F>", "find"),
                          ("<Up>", "up"), ("<Down>", "down"),
                          ("<Escape>", "escape")):
            self.bind(seq, lambda e, n=name: self._key(n, e), add="+")

    # --- construcao ------------------------------------------------------
    def _build_sidebar(self):
        bar = ctk.CTkFrame(self, width=T.SIDEBAR_W, corner_radius=0,
                           fg_color=T.BG_SIDEBAR)
        bar.grid(row=0, column=0, rowspan=2, sticky="nsew")
        bar.grid_propagate(False)
        bar.grid_rowconfigure(1, weight=1)

        bar.grid_columnconfigure(0, weight=1)
        # Borda direita da sidebar: 1 px de BORDER_DEFAULT, como no Buffer.
        ctk.CTkFrame(bar, width=1, corner_radius=0, fg_color=K.BORDER_DEFAULT
                     ).grid(row=0, column=1, rowspan=3, sticky="ns")

        head = ctk.CTkFrame(bar, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=K.SPACE_MD,
                  pady=(K.SPACE_LG, K.SPACE_LG))
        brand = ctk.CTkFrame(head, fg_color="transparent")
        brand.pack(fill="x")
        ctk.CTkLabel(brand, text="V", width=32, height=32,
                     corner_radius=K.RADIUS_MD, fg_color=K.BRAND_ACCENT,
                     text_color=K.TEXT_ON_ACCENT, font=K.font("title")
                     ).pack(side="left")
        names = ctk.CTkFrame(brand, fg_color="transparent")
        names.pack(side="left", padx=(K.SPACE_SM + K.SPACE_XS, 0))
        ctk.CTkLabel(names, text=APP_NAME, font=K.font("title"), height=18,
                     text_color=K.TEXT_PRIMARY, anchor="w").pack(fill="x")
        # The connected YouTube channel's name (saved after sign-in), or a
        # neutral tagline while nothing is connected.
        self.channel_label = ctk.CTkLabel(
            names, text=self.cfg.get("channel_title") or "Video scheduler",
            font=K.font("meta"), height=16, text_color=K.TEXT_MUTED, anchor="w")
        self.channel_label.pack(fill="x")
        # Status das contas: um ponto por API.
        api = ctk.CTkFrame(head, fg_color=K.SURFACE_SUBTLE,
                           corner_radius=K.RADIUS_MD)
        api.pack(fill="x", pady=(K.SPACE_MD, 0))
        self._api_labels = {}
        for key, text in (("youtube", "YouTube"), ("meta", "Facebook/IG"),
                          ("tiktok", "TikTok")):
            lb = ctk.CTkLabel(api, text="", font=K.font("meta"), height=22,
                              text_color=K.TEXT_SECONDARY, anchor="w")
            lb.pack(fill="x", padx=K.SPACE_SM + K.SPACE_XS,
                    pady=(K.SPACE_SM, 0) if key == "youtube" else
                    (0, K.SPACE_SM) if key == "tiktok" else 0)
            self._api_labels[key] = (lb, text)
        self.refresh_api_status()

        self.nav = ctk.CTkFrame(bar, fg_color="transparent")
        self.nav.grid(row=1, column=0, sticky="new", padx=K.SPACE_SM + K.SPACE_XS)

        foot = ctk.CTkFrame(bar, fg_color="transparent")
        foot.grid(row=2, column=0, sticky="ew", padx=K.SPACE_MD, pady=K.SPACE_MD)
        self.storage = ctk.CTkLabel(foot, text="", font=K.font("meta"),
                                    text_color=K.TEXT_MUTED, anchor="w",
                                    justify="left")
        self.storage.pack(fill="x", pady=(0, K.SPACE_SM))
        self.refresh_storage()
        self.settings_btn = ctk.CTkButton(
            foot, text="Settings & APIs", command=self.open_settings,
            height=34, corner_radius=T.RADIUS, font=T.F_BODY(),
            fg_color="transparent", border_width=1,
            border_color=T.BORDER, text_color=T.TEXT,
            hover_color=T.BG_HOVER)
        self.settings_btn.pack(fill="x", pady=(0, 10))
        self.mode_switch = ctk.CTkSwitch(
            foot, text="Dark mode", font=T.F_SMALL(),
            text_color=T.TEXT_MUTED, command=self._toggle_mode,
            progress_color=T.ACCENT, button_color="#ffffff")
        self.mode_switch.pack(anchor="w")
        if ctk.get_appearance_mode() == "Dark":
            self.mode_switch.select()

    def _build_content(self):
        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.grid(row=0, column=1, sticky="nsew", padx=K.SPACE_LG,
                  pady=(K.SPACE_LG, 0))
        wrap.grid_columnconfigure(0, weight=1)
        wrap.grid_rowconfigure(2, weight=1)

        self.page_title = ctk.CTkLabel(wrap, text="", font=T.F_TITLE(),
                                       text_color=T.TEXT, anchor="w")
        self.page_title.grid(row=0, column=0, sticky="ew")
        self.page_hint = ctk.CTkLabel(wrap, text="", font=T.F_SMALL(),
                                      text_color=T.TEXT_MUTED, anchor="w")
        self.page_hint.grid(row=1, column=0, sticky="ew", pady=(2, 12))

        # Sem cartao em volta da pagina: os cartoes de post ficam direto no
        # fundo da janela, e as tabelas ja sao brancas por si.
        self.body = ctk.CTkFrame(wrap, fg_color="transparent", corner_radius=0)
        self.body.grid(row=2, column=0, sticky="nsew")
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_rowconfigure(0, weight=1)

    def _build_footer(self):
        foot = ctk.CTkFrame(self, fg_color="transparent", height=46)
        foot.grid(row=1, column=1, sticky="ew", padx=(0, T.PAD), pady=(8, 10))
        foot.grid_columnconfigure(0, weight=1)

        self.status = ctk.CTkLabel(foot, text="Ready.", font=T.F_SMALL(),
                                   text_color=T.TEXT_MUTED, anchor="w")
        self.status.grid(row=0, column=0, sticky="ew")
        # Aviso de falha de fundo. Fica escondido quando nao ha nada: um
        # indicador que esta sempre aceso para de ser indicador.
        self.errors_btn = ctk.CTkButton(
            foot, text="", command=self.show_errors, height=26, width=0,
            corner_radius=T.RADIUS, font=T.F_SMALL(),
            fg_color="transparent", border_width=1, border_color=T.ERROR,
            text_color=T.ERROR, hover_color=T.BG_HOVER)

        self.next_run = ctk.CTkLabel(foot, text="", font=T.F_SMALL(),
                                     text_color=T.ACCENT, anchor="e")
        self.next_run.grid(row=0, column=2, sticky="e")

    # --- API para as abas -------------------------------------------------
    def add_page(self, key, label, factory, title=None, hint="", icon="",
                 before=None, nav=True):
        """Registra uma aba. `factory(parent)` devolve um CTkFrame.

        `before`: chave de uma pagina ja registrada; o botao entra acima dela
        na barra lateral (a ordem de registro pode ter outra razao de ser).
        """
        btn = NavButton(self.nav, label, lambda k=key: self.show(k), icon=icon)
        if not nav:
            pass        # sem item na nav: quem abre e outro botao (Settings)
        elif before in self._pages:
            btn.pack(fill="x", pady=2, before=self._pages[before]["btn"])
        else:
            btn.pack(fill="x", pady=2)
        frame = factory(self.body)
        # Todas as paginas ocupam a mesma celula, empilhadas. Quem esta por
        # cima e a visivel, e quem troca e o tkraise().
        frame.grid(row=0, column=0, sticky="nsew")
        self._pages[key] = {"frame": frame, "btn": btn,
                            "title": title or label, "hint": hint}
        if self._current is None:
            self.show(key)
        else:
            # Acabou de ser criada: nao pode tapar a pagina ativa, e fica
            # desmapeada ate ser mostrada (ver show()).
            self._pages[self._current]["frame"].tkraise()
            frame.grid_remove()
        return frame

    def show(self, key):
        if key == self._current or key not in self._pages:
            return
        old = self._pages.get(self._current) if self._current else None
        if old:
            old["btn"].set_active(False)
        page = self._pages[key]
        # Desempenho (12/11): as paginas que nao estao na frente ficam
        # DESMAPEADAS. Empilhadas e mapeadas, cada resize recalculava e
        # redesenhava as ~2300 pecas de todas as paginas (5-6 s por resize).
        # A nova entra (grid) e sobe ANTES de a velha sair: nunca ha um
        # instante sem pagina, que era o estado do recorte antigo.
        page["frame"].grid()
        page["frame"].tkraise()
        if old and old["frame"] is not page["frame"]:
            old["frame"].grid_remove()
        page["btn"].set_active(True)
        # O botao do rodape faz o papel de item da nav para a pagina Settings.
        ativo = key == "settings"
        self.settings_btn.configure(
            fg_color=K.BRAND_ACCENT_SOFT if ativo else "transparent",
            border_color=K.BRAND_ACCENT if ativo else T.BORDER,
            text_color=K.BRAND_ACCENT if ativo else T.TEXT)
        self.page_title.configure(text=page["title"])
        self.page_hint.configure(text=page["hint"])
        self._current = key
        # A pagina pode ter sub-abas e querer reescrever a dica.
        if hasattr(page["frame"], "on_show"):
            try:
                page["frame"].on_show()
            except Exception:
                pass

    def settle(self):
        """Reassenta o layout depois que a janela existe de verdade.

        Rede de seguranca: a pagina e montada antes de a janela ter tamanho
        final, e ja houve caso de o conteudo acabar recortado fora da area
        visivel - tudo com mapped=True e tamanho correto, so que atras do
        limite do pai. Um update_idletasks() seguido de tkraise() custa
        milissegundos e tira a duvida.
        """
        try:
            self.update_idletasks()
        except Exception:
            return
        page = self._pages.get(self._current)
        if page is None:
            return
        frame = page["frame"]
        try:
            frame.tkraise()
        except Exception:
            return
        # Paginas com sub-abas precisam levantar a sub-aba ativa tambem.
        panes = getattr(frame, "_panes", None)
        atual = getattr(frame, "_current", None)
        if isinstance(panes, dict) and atual in panes:
            try:
                panes[atual].tkraise()
            except Exception:
                pass

    def set_hint(self, text, owner=None):
        """Troca a legenda sob o titulo da pagina.

        `owner` e o frame que esta pedindo. Uma pagina com sub-abas chama isto
        quando muda de sub-aba, e isso acontece tambem na CONSTRUCAO dela -
        quando quem esta na tela e outra pagina. Sem a checagem, montar a
        Dashboard reescrevia a legenda da Queue.
        """
        if owner is not None and self._current is not None:
            if self._pages[self._current]["frame"] is not owner:
                return
        self.page_hint.configure(text=text)

    def page(self, key):
        """The frame registered under `key`, or None."""
        page = self._pages.get(key)
        return page["frame"] if page else None

    def refresh_page(self, key):
        """Re-reads the manifest for one tab, if that tab knows how."""
        frame = self.page(key)
        if frame is not None and hasattr(frame, "refresh"):
            frame.refresh()

    def focus_queue_row(self, job_id):
        """Jump to the Queue tab, select a row and open its editor.

        Used after recycling a video from the Library: the whole point of
        re-queueing is giving it a different title, so land the user there.
        """
        queue = self.page("queue")
        if queue is None:
            return
        self.show("queue")
        if hasattr(queue, "focus_job"):
            queue.focus_job(job_id)
            return
        queue.refresh()
        try:
            queue.tree.selection_set(job_id)
            queue.tree.see(job_id)
        except Exception:
            return
        queue.edit_selected()

    def open_settings(self):
        """Opens Settings and, on save, re-arms the scheduler.

        Lead time and the weekday times change WHEN the next run fires, so the
        Windows task has to be re-armed or the change only lands tomorrow.
        """
        if "settings" in self._pages:
            # Desde a rodada 3 as configuracoes sao uma pagina (tab_settings).
            self.show("settings")
            return
        from .settings import SettingsDialog
        dlg = SettingsDialog(self, self.cfg)
        self.wait_window(dlg)
        if not dlg.result:
            return
        self.settings_saved(dlg.result)

    def settings_saved(self, cfg):
        """Config novo gravado: atualiza as telas e re-arma o agendador."""
        self.cfg = cfg
        self.log("Settings saved.")
        for key in ("queue", "history", "dashboard"):
            self.refresh_page(key)
        try:
            import upload_short as core
            run_at = core.schedule_next_run(self.cfg)
            if run_at:
                self.set_next_run("⏰ Next run: %s" % run_at.strftime("%d/%m %H:%M"))
        except Exception as e:
            self.log("Could not arm the scheduler: %s" % e)

    # --- avisos de falha de fundo ----------------------------------------
    def refresh_errors(self):
        """Reconta o erros.log e mostra/esconde o aviso do rodape."""
        try:
            import errorlog
            n = errorlog.count_today()
        except Exception:
            n = 0
        if n:
            self.errors_btn.configure(
                text="⚠ %d error%s today" % (n, "" if n == 1 else "s"))
            self.errors_btn.grid(row=0, column=1, sticky="e", padx=(0, 12))
        else:
            self.errors_btn.grid_remove()
        return n

    def watch_errors(self, every_ms=60000):
        """Reconta sozinho: a falha acontece na rodada de fundo, noutro processo,
        e so chega aqui pelo arquivo."""
        self.refresh_errors()
        self.after(every_ms, lambda: self.watch_errors(every_ms))

    def show_errors(self):
        dash = self.page("dashboard")
        if dash is None:
            return
        self.show("dashboard")
        if hasattr(dash, "show_errors"):
            dash.show_errors()

    def refresh_api_status(self):
        """Ponto verde = conectado, ambar = falta conectar."""
        import os
        try:
            import upload_short as core
            yt = os.path.exists(core.TOKEN_PATH)
        except Exception:
            yt = False
        try:
            import meta_upload
            meta = meta_upload.is_connected(self.cfg)
        except Exception:
            meta = False
        try:
            import tiktok_upload
            tt = tiktok_upload.is_connected()
        except Exception:
            tt = False
        try:
            self.channel_label.configure(
                text=self.cfg.get("channel_title") or "Video scheduler")
        except Exception:
            pass
        for key, ok in (("youtube", yt), ("meta", meta), ("tiktok", tt)):
            lb, text = self._api_labels[key]
            from i18n import tr
            lb.configure(text="●  %s  ·  %s" % (tr(text), tr("connected" if ok
                                                       else "disconnected")),
                         text_color=K.STATUS_SUCCESS if ok else K.STATUS_WARNING)

    def refresh_storage(self):
        """Espaco livre no disco do app e data do build, no rodape."""
        import os
        import shutil
        import sys
        from datetime import datetime
        linhas = []
        try:
            import upload_short as core
            qdir = core.queue_dir(self.cfg)
            probe = qdir if os.path.isdir(qdir) else os.path.expanduser("~")
            free = shutil.disk_usage(probe).free / 1e9
            linhas.append("Disk %s  ·  %.0f GB free"
                          % (os.path.splitdrive(probe)[0], free))
        except Exception:
            pass
        exe = sys.executable if getattr(sys, "frozen", False) else __file__
        try:
            linhas.append("Build %s" % datetime.fromtimestamp(
                os.path.getmtime(exe)).strftime("%d/%m/%Y"))
        except OSError:
            pass
        from i18n import tr
        self.storage.configure(text="\n".join(tr(l) for l in linhas))

    # --- atalhos e pre-visualizacao ---------------------------------------
    TYPING = ("Entry", "TEntry", "Text", "TCombobox", "Spinbox", "TSpinbox")

    def _key(self, name, event=None):
        """Entrega a tecla para a pagina da frente (`page.shortcut(name)`).

        Quem esta digitando num campo nao dispara nada - senao o Espaco de
        um titulo abriria um video e o Delete apagaria uma linha da fila.
        """
        try:
            foco = self.focus_get()
            classe = foco.winfo_class() if foco is not None else ""
        except Exception:
            classe = ""
        digitando = classe in self.TYPING
        if name == "find":
            # Ctrl+F leva para a busca da fila, de qualquer pagina.
            hub = self.page("queue")
            if hub is not None and hasattr(hub, "focus_search"):
                self.show("queue")
                hub.focus_search()
                return "break"
            return None
        if digitando:
            return None
        if name == "escape":
            if self.preview_open():
                self.close_preview()
                return "break"
            return None
        page = self._pages.get(self._current)
        fn = getattr(page["frame"], "shortcut", None) if page else None
        try:
            if fn is not None and fn(name):
                return "break"
        except Exception as e:
            self.log("Shortcut failed: %s" % str(e)[:90])
        return None

    def preview(self, path, title=""):
        """Abre (ou fecha, se ja for o mesmo) o video no mini-player."""
        import os
        if not path or not os.path.exists(path):
            self.toast("The video file is not on this PC.", "warning")
            return None
        from . import player
        if self._player is None:
            self._player = player.MiniPlayer(self)
        try:
            r = self._player.toggle(path, title)
        except Exception as e:
            self.toast("Could not open the preview: %s" % str(e)[:70], "error")
            return None
        if r == "opened":
            self.log("Preview: %s   ·   Space or Esc closes   ·   click the video "
                     "to use ←/→ (seek), P (pause), M (mute)"
                     % (title or os.path.basename(path))[:60])
        elif r == "closed":
            self.log("Preview closed.")
        else:
            self.log("ffplay not found - opened in the Windows player.")
        return r

    def preview_open(self):
        return self._player is not None and self._player.is_open()

    def close_preview(self):
        if self._player is not None:
            self._player.close()

    def watch_busy(self, check, closer=None):
        self._busy_checks.append(check)
        if closer:
            self._closers.append(closer)

    def _on_close(self):
        rodando = []
        for check in self._busy_checks:
            try:
                r = check()
            except Exception:
                r = None
            if r:
                rodando.append(str(r))
        if rodando:
            from . import confirm
            if not confirm.ask(self, "Close %s" % APP_NAME,
                               "Still running: %s.\n\nClosing now stops it. Uploads "
                               "already scheduled by Windows are not affected."
                               % ", ".join(rodando), ok="Close anyway",
                               cancel="Keep open", danger=True):
                return
        for closer in self._closers:
            try:
                closer()
            except Exception:
                pass
        self.destroy()

    def check_tokens(self):
        """Uma vez, ao abrir: avisa se algum token expira em menos de 15 dias.
        A checagem bate na Meta, entao roda numa thread; o aviso volta pelo
        uithread.post."""
        import threading

        def work():
            try:
                import token_health
                avisos = token_health.alerts(self.cfg)
            except Exception:
                return
            for _rede, texto in avisos:
                uithread.post(self.toast, texto, "warning", ms=9000,
                              action=("Open", lambda: self.show("dashboard")))
        threading.Thread(target=work, daemon=True).start()

    def restart(self):
        """Close and open the app again (language change). gui.py installs
        the real implementation; this fallback only closes."""
        hook = getattr(self, "restart_hook", None)
        if hook:
            hook()
        else:
            self._on_close()

    def toast(self, text, kind="success", **kw):
        """Aviso curto no canto (ui/toast.py). So na thread da interface."""
        from . import toast
        return toast.show(self, text, kind, **kw)

    def log(self, msg):
        self.status.configure(text=msg)

    def set_next_run(self, text):
        self.next_run.configure(text=text)

    # --- tema -------------------------------------------------------------
    def _toggle_mode(self):
        mode = "dark" if self.mode_switch.get() else "light"
        T.apply_mode(mode)
        # Lembra a escolha. Le o config do disco antes de gravar: outra tela
        # (ou a rodada de fundo) pode ter mexido nele desde que o app abriu.
        try:
            import upload_short as core
            disco = core.load_config()
            disco["ui_theme"] = mode
            core.save_config(disco)
            self.cfg["ui_theme"] = mode
        except Exception as e:
            self.log("Could not save the theme: %s" % e)
        T.style_treeview(self)          # o ttk nao segue o CustomTkinter sozinho
        for t in self._find_trees(self):
            T.tag_colors(t)
        # Os logos da fila vem em duas versoes (o do TikTok e preto no tema
        # claro, branco no escuro) e sao escolhidos na hora de inserir a linha.
        # Sem redesenhar, a troca de tema deixaria o logo errado na tela.
        self.refresh_page(self._current)

    def _find_trees(self, widget):
        from tkinter import ttk
        found = []
        for child in widget.winfo_children():
            if isinstance(child, ttk.Treeview):
                found.append(child)
            found += self._find_trees(child)
        return found


# ---------------------------------------------------------------------------
# Pre-visualizacao: py -m ui.shell
# ---------------------------------------------------------------------------
def _demo_page(parent, texto):
    f = ctk.CTkFrame(parent, fg_color="transparent")
    ctk.CTkLabel(f, text=texto, font=T.F_SECTION(),
                 text_color=T.TEXT_MUTED).pack(expand=True)
    return f


def main():
    """Preview with the real tabs, reading the real manifest."""
    import upload_short as core
    from .pages import build

    cfg = core.load_config()
    app = AppShell(cfg=cfg)
    build(app)
    try:
        nxt = core.query_next_run()
        app.set_next_run("⏰ Next run: %s" % nxt if nxt else "")
    except Exception:
        pass
    app.after_idle(app.settle)
    app.watch_errors()
    app.log("Ready." + ("  Drag-and-drop enabled." if DND_OK else
                        "  Drag-and-drop unavailable."))
    app.mainloop()


if __name__ == "__main__":
    main()
