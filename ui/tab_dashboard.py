# -*- coding: utf-8 -*-
"""Dashboard: desempenho do canal e as falhas de fundo.

Reune o que estava em tres itens de menu - estatisticas dos Shorts, dos videos
longos e o que deu errado sem ninguem ver. O painel de erros fica aqui, e nao
escondido num arquivo de log, porque uma falha que nao chega aos olhos de
alguem e uma falha que se repete amanha.
"""
import customtkinter as ctk

from . import theme as T
from .tabbar import TabBar

PANES = [
    ("overview", "Overview", "The queue runway and the account connections."),
    ("shorts", "Shorts", "How each Short is doing, and recycling the ones "
                         "that flopped."),
    ("long", "Long videos", "The long videos on the channel and how they are "
                            "doing."),
    ("errors", "Errors", "Background failures. The queue never stops for "
                         "these - it records them and moves on."),
]
BY_KEY = {p[0]: p for p in PANES}


class DashboardTab(ctk.CTkFrame):
    def __init__(self, parent, shell):
        super().__init__(parent, fg_color="transparent")
        self.shell = shell
        self._panes = {}
        self._current = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self.selector = TabBar(self, [(p[0], p[1], None) for p in PANES],
                               command=self._on_select)
        self.selector.grid(row=0, column=0, sticky="w",
                           padx=T.PAD, pady=(T.PAD, 0))

        self.stack = ctk.CTkFrame(self, fg_color="transparent")
        self.stack.grid(row=1, column=0, sticky="nsew")
        self.stack.grid_columnconfigure(0, weight=1)
        self.stack.grid_rowconfigure(0, weight=1)

        self.selector.set("overview")
        self.show("overview")

    def _make(self, key):
        if key == "overview":
            from .tab_overview import OverviewTab
            return OverviewTab(self.stack, self.shell)
        if key == "shorts":
            from .tab_library import LibraryTab
            return LibraryTab(self.stack, self.shell, kind="short")
        if key == "long":
            from .tab_library_long import LongLibraryTab
            return LongLibraryTab(self.stack, self.shell)
        if key == "errors":
            from .errors_view import ErrorsPane
            return ErrorsPane(self.stack, self.shell)
        raise KeyError(key)

    def _on_select(self, key):
        self.show(key)

    def show(self, key):
        if key == self._current:
            return
        # Empilhados na mesma celula, levantando o ativo - mesmo motivo do
        # queue_hub: grid_remove()/grid() deixa um estado em que o painel se
        # diz visivel mas sai recortado.
        if key not in self._panes:
            novo = self._make(key)
            novo.grid(row=0, column=0, sticky="nsew")
            self._panes[key] = novo
        frame = self._panes[key]
        frame.grid()
        frame.tkraise()
        old = self._panes.get(self._current)
        if old is not None and old is not frame:
            old.grid_remove()          # desempenho: ver ui/queue_hub.show
        self._current = key
        # A troca tambem vem de fora (show_errors, aviso do rodape): o
        # seletor tem que acompanhar, nao so quando o clique parte dele.
        if self.selector.get() != key:
            self.selector.set(key)
        self.shell.set_hint(BY_KEY[key][2], self)
        if hasattr(frame, "refresh"):
            try:
                frame.refresh()
            except Exception:
                pass

    def on_show(self):
        self.shell.set_hint(BY_KEY[self._current][2], self)

    def refresh(self):
        frame = self._panes.get(self._current)
        if frame is not None and hasattr(frame, "refresh"):
            try:
                frame.refresh()
            except Exception:
                pass

    def show_errors(self):
        self.selector.set("errors")
        self.show("errors")
