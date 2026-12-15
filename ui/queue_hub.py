# -*- coding: utf-8 -*-
"""A pagina Queue: uma barra so no topo, os paineis de cada destino atras.

A barra (06/11/2026) junta o que eram duas fileiras - as abas das plataformas
e os filtros dos cartoes, com o YouTube aparecendo duas vezes:

    [busca]        [All] [YouTube] [Instagram] ...        [Cards|Table] [+ Add Short ▾]

O que o usuario escolhe e um par (visao, rede):
  * Cards + qualquer rede -> a fila em cartoes, filtrada (tab_feed);
  * Table + All           -> a tabela global (tab_all);
  * Table + uma rede      -> a aba daquela rede, com as acoes que so ela tem
                             (postar no TikTok, carregar do Bilibili, conectar
                             a Meta...). Instagram e Facebook caem na mesma aba.

Nada foi removido: os paineis sao as MESMAS classes de antes. O upload de
video longo, que nao e fila de nenhuma rede, mora no menu do "+ Add Short".

Construcao sob demanda: a aba do TikTok le token e a do Bilibili le cookie na
criacao. Montar todas de uma vez pagaria esse custo para quem so quer olhar.
"""
import tkinter as tk

import customtkinter as ctk

from . import icons
from . import tokens as K

# chave -> (titulo, dica)
PANES = {
    "posts": ("Queue", "Click a card, then Space previews it and Delete removes "
                       "it. ↑/↓ move, Ctrl+F searches."),
    "all": ("Queue", "The whole queue as a table: select several rows, send "
                     "now, clear failed."),
    "youtube": ("YouTube queue", "Drag videos in, set a title and a date. "
                                 "Uploads happen on their own."),
    "tiktok": ("TikTok queue", "Add videos from your PC or import your YouTube "
                               "Shorts, then post each one with its own settings."),
    "meta": ("Facebook & Instagram", "Each Short also goes out as a Reel at its "
                                     "YouTube go-live. Long videos go to the "
                                     "Facebook Page."),
    "long": ("Upload a long video", "Always uploads as private, skipping the "
                                    "Studio wizard."),
}
BY_KEY = {k: (k, None, v[0], v[1]) for k, v in PANES.items()}   # compat

FILTERS = [("all", "All"), ("youtube", "YouTube"), ("instagram", "Instagram"),
           ("facebook", "Facebook"), ("tiktok", "TikTok")]
# rede escolhida -> painel no modo Table
TABLE_PANE = {"all": "all", "youtube": "youtube", "instagram": "meta",
              "facebook": "meta", "tiktok": "tiktok"}
# painel -> rede que a barra mostra acesa (None = mantem a que estava)
PANE_FILTER = {"all": "all", "youtube": "youtube", "tiktok": "tiktok",
               "meta": None, "posts": None, "long": None}
COMPACT_BELOW = 1180    # px logicos: abaixo disso as pilulas ficam so com o logo


class QueueHub(ctk.CTkFrame):
    def __init__(self, parent, shell):
        super().__init__(parent, fg_color="transparent")
        self.shell = shell
        self._panes = {}
        self._current = None
        self.view = "cards"
        self.filter = "all"
        self.query = ""
        self._compact = None
        self._search_job = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._build_bar()

        self.stack = ctk.CTkFrame(self, fg_color="transparent")
        self.stack.grid(row=1, column=0, sticky="nsew")
        self.stack.grid_columnconfigure(0, weight=1)
        self.stack.grid_rowconfigure(0, weight=1)

        self.show("posts")

    # ------------------------------------------------------------- a barra
    def _build_bar(self):
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=K.SPACE_MD,
                 pady=(K.SPACE_SM, K.SPACE_MD))
        bar.grid_columnconfigure(1, weight=1)
        self.bar = bar

        # esquerda: busca
        # Sem textvariable de proposito: com ela o CTkEntry nao mostra o
        # placeholder. O texto e lido no <KeyRelease>.
        self.search = ctk.CTkEntry(
            bar, width=230, height=36,
            corner_radius=K.RADIUS_MD, font=K.font("body"),
            placeholder_text="⌕  Filter by video name…",
            fg_color=K.SURFACE_PRIMARY, border_color=K.BORDER_DEFAULT,
            text_color=K.TEXT_PRIMARY, placeholder_text_color=K.TEXT_MUTED)
        self.search.grid(row=0, column=0, sticky="w")
        self.search.bind("<KeyRelease>", lambda _e: self._on_search())
        self.search.bind("<Escape>", lambda _e: self.set_search(""))

        # centro: pilulas das redes
        mid = ctk.CTkFrame(bar, fg_color="transparent")
        mid.grid(row=0, column=1, padx=K.SPACE_MD)
        self._pills = {}
        for key, text in FILTERS:
            img = icons.ctk_image(key, 14) if key != "all" else None
            b = ctk.CTkButton(mid, text=text, image=img, compound="left",
                              height=34, width=0, corner_radius=17,
                              font=K.font("body-strong"), border_width=1,
                              command=lambda k=key: self.set_filter(k))
            b.pack(side="left", padx=K.SPACE_XS)
            self._pills[key] = (b, text)

        # direita: visao + acao principal
        right = ctk.CTkFrame(bar, fg_color="transparent")
        right.grid(row=0, column=2, sticky="e")
        self.view_toggle = ctk.CTkSegmentedButton(
            right, values=["Cards", "Table"], command=self._on_view,
            height=34, font=K.font("body-strong"), corner_radius=K.RADIUS_MD,
            fg_color=K.SURFACE_SUBTLE, unselected_color=K.SURFACE_SUBTLE,
            unselected_hover_color=K.BORDER_DEFAULT,
            selected_color=K.SURFACE_PRIMARY, selected_hover_color=K.SURFACE_PRIMARY,
            text_color=K.TEXT_PRIMARY)
        self.view_toggle.pack(side="left")
        # "↻" vem da Segoe UI Symbol: a Inter nao tem o glifo, e o substituto que o
        # Windows escolhe sozinho muda com o tamanho da janela.
        ctk.CTkButton(right, text="↻", command=self.refresh_current, width=36,
                      height=36, corner_radius=K.RADIUS_MD,
                      font=ctk.CTkFont(family="Segoe UI Symbol", size=16),
                      fg_color=K.SURFACE_PRIMARY, hover_color=K.SURFACE_SUBTLE,
                      border_width=1, border_color=K.BORDER_DEFAULT,
                      text_color=K.TEXT_SECONDARY).pack(side="left", padx=K.SPACE_SM)
        add = ctk.CTkFrame(right, fg_color="transparent")
        add.pack(side="left")
        ctk.CTkButton(add, text="+  Add Short", command=self.add_short, height=36,
                      width=0, corner_radius=K.RADIUS_MD, font=K.font("body-strong"),
                      fg_color=K.BRAND_ACCENT, hover_color=K.BRAND_ACCENT_HOVER,
                      text_color=K.TEXT_ON_ACCENT).pack(side="left")
        self._more_btn = ctk.CTkButton(
            add, text="▾", command=self._more_menu, width=30, height=36,
            corner_radius=K.RADIUS_MD, font=K.font("body-strong"),
            fg_color=K.BRAND_ACCENT, hover_color=K.BRAND_ACCENT_HOVER,
            text_color=K.TEXT_ON_ACCENT)
        self._more_btn.pack(side="left", padx=(2, 0))
        self.menu = tk.Menu(self, tearoff=0)
        self.menu.add_command(label="Add Short(s)…", command=self.add_short)
        self.menu.add_command(label="Upload a long video…",
                              command=lambda: self.show("long"))
        self.menu.add_separator()
        self.menu.add_command(label="Facebook & Instagram settings",
                              command=lambda: self._go("table", "instagram"))

        bar.bind("<Configure>", self._on_resize)
        self._paint()

    def _paint(self):
        """Acende a rede e a visao atuais."""
        for key, (b, _text) in self._pills.items():
            on = key == self.filter and self._current != "long"
            b.configure(fg_color=K.BRAND_ACCENT_SOFT if on else K.SURFACE_PRIMARY,
                        border_color=K.BRAND_ACCENT if on else K.BORDER_DEFAULT,
                        text_color=K.BRAND_ACCENT if on else K.TEXT_SECONDARY,
                        hover_color=K.BRAND_ACCENT_SOFT if on else K.SURFACE_SUBTLE)
        self.view_toggle.set("Cards" if self.view == "cards" else "Table")
        # A busca filtra os cartoes e a tabela global. As abas de cada rede tem
        # a tabela delas, sem busca - melhor desligar do que fingir que filtra.
        pane = self._panes.get(self._current)
        ok = pane is not None and hasattr(pane, "set_query")
        self.search.configure(state="normal" if ok else "disabled",
                              border_color=K.BORDER_DEFAULT if ok else K.SURFACE_SUBTLE)

    def _on_resize(self, e):
        s = ctk.ScalingTracker.get_widget_scaling(self)
        compact = e.width / s < COMPACT_BELOW
        if compact == self._compact:
            return
        self._compact = compact
        for key, (b, text) in self._pills.items():
            # Sem espaco, a pilula da rede fica so com o logo; "All" fica.
            b.configure(text="" if compact and key != "all" else text,
                        width=40 if compact and key != "all" else 0)
        self.search.configure(width=180 if compact else 230)

    def _more_menu(self):
        b = self._more_btn
        self.menu.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height())

    # ------------------------------------------------------------ escolhas
    def set_filter(self, key):
        self._go(self.view, key)

    def _on_view(self, value):
        self._go("cards" if value == "Cards" else "table", self.filter)

    def _go(self, view, flt):
        self.view, self.filter = view, flt
        if view == "cards":
            self.show("posts")
            feed = self._panes["posts"]
            feed.set_filter(flt)
        else:
            self.show(TABLE_PANE[flt])
        self._paint()

    def _on_search(self):
        if self._search_job:
            self.after_cancel(self._search_job)
        # 250 ms de folga: redesenhar 30 cartoes a cada tecla trava a digitacao
        self._search_job = self.after(250, self._apply_search)

    def set_search(self, text):
        """Troca o texto da busca por codigo (Esc, "Clear search")."""
        self.search.delete(0, "end")
        if text:
            self.search.insert(0, text)
        else:
            self.focus_set()            # devolve o placeholder ao campo vazio
        self._apply_search()

    def _apply_search(self):
        self._search_job = None
        self.query = self.search.get().strip()
        pane = self._panes.get(self._current)
        if pane is not None and hasattr(pane, "set_query"):
            pane.set_query(self.query)

    # ------------------------------------------------------------- atalhos
    def shortcut(self, name):
        """Tecla vinda da casca: vai para o painel que esta na frente."""
        pane = self._panes.get(self._current)
        fn = getattr(pane, "shortcut", None)
        return bool(fn and fn(name))

    def focus_search(self):
        """Ctrl+F. As abas de cada rede nao tem busca: ai a busca abre na
        tabela global, que mostra as mesmas linhas."""
        pane = self._panes.get(self._current)
        if pane is None or not hasattr(pane, "set_query"):
            self._go("table", "all")
        self.search.focus_set()
        try:
            self.search.select_range(0, "end")
        except Exception:
            pass

    def add_short(self):
        self.pane("youtube").add_videos()
        self.refresh_all()

    def refresh_current(self):
        frame = self._panes.get(self._current)
        if frame is not None and hasattr(frame, "refresh"):
            frame.refresh()

    # ----------------------------------------------------------- construcao
    def _make(self, key):
        if key == "all":
            from .tab_all import AllQueueTab
            return AllQueueTab(self.stack, self.shell, hub=self)
        if key == "posts":
            from .tab_feed import FeedTab
            return FeedTab(self.stack, self.shell, hub=self)
        if key == "youtube":
            from .tab_queue import QueueTab
            return QueueTab(self.stack, self.shell)
        if key == "tiktok":
            from .tab_tiktok import TikTokTab
            return TikTokTab(self.stack, self.shell)
        if key == "meta":
            from .tab_meta import MetaTab
            return MetaTab(self.stack, self.shell)
        if key == "long":
            from .tab_long import LongTab
            return LongTab(self.stack, self.shell)
        raise KeyError(key)

    def pane(self, key, create=True):
        """O frame de um destino. Com create=False, so se ja existir.

        Todos os paineis ficam na MESMA celula do grid; so o da frente fica
        mapeado (12/11, desempenho) - os outros sao grid_remove() ate show().
        """
        if key not in self._panes:
            if not create:
                return None
            frame = self._make(key)
            frame.grid(row=0, column=0, sticky="nsew")
            if self._current is not None and key != self._current:
                frame.grid_remove()        # criado por fora: fica escondido ate show()
            self._panes[key] = frame
            if hasattr(frame, "set_query") and self.query:
                frame.set_query(self.query)
        return self._panes[key]

    # ---------------------------------------------------------------- navegar
    def show(self, key):
        if key == self._current:
            return
        # tkraise() e nao grid_remove()/grid(). O par esconde e repoe, e se o
        # "repoe" nao acontecer - ou acontecer antes de a casca terminar de
        # montar - o painel fica com tamanho e mapped=True certos, mas
        # recortado fora da area visivel pelo pai. Empilhar e levantar nao tem
        # esse estado intermediario.
        frame = self.pane(key)
        # Desempenho (12/11): o painel novo entra e sobe antes de o antigo ser
        # desmapeado - nunca ha um instante sem painel (o estado do recorte
        # antigo). Mapeados, os 30 cartoes do Feed custavam segundos a cada
        # resize mesmo com outro painel na frente.
        frame.grid()
        frame.tkraise()
        old = self._panes.get(self._current)
        if old is not None and old is not frame:
            old.grid_remove()
        self._current = key
        # A troca tambem vem de fora (duplo clique no calendario, "Edit" num
        # cartao): a barra acompanha o painel que ficou na frente.
        if key != "long":
            self.view = "cards" if key == "posts" else "table"
        if PANE_FILTER.get(key):
            self.filter = PANE_FILTER[key]
        elif key == "meta" and self.filter not in ("instagram", "facebook"):
            self.filter = "instagram"
        self._paint()
        self.shell.set_hint(PANES[key][1], self)
        # TODA aba rele ao aparecer: duas telas do mesmo arquivo discordando e
        # pior do que uma desatualizada, porque nao da para saber em qual
        # acreditar.
        if hasattr(frame, "refresh"):
            try:
                frame.refresh()
            except Exception as e:
                self.shell.log("Could not refresh the %s tab: %s"
                               % (key, str(e)[:80]))

    def focus(self, key, iid):
        """Abre o destino e seleciona a linha - o salto do duplo clique."""
        self.show(key)
        frame = self._panes.get(key)
        tree = getattr(frame, "tree", None)
        if tree is None:
            return
        if hasattr(frame, "refresh"):
            try:
                frame.refresh()
            except Exception:
                pass
        try:
            tree.selection_set(iid)
            tree.see(iid)
            tree.focus(iid)
        except Exception:
            # A aba do Bilibili so tem linhas depois de "Load videos", e a do
            # TikTok filtra por status: a linha pode nao estar visivel ali.
            self.shell.log("Open the row from this tab's own list.")

    def on_show(self):
        """A casca voltou para esta pagina: a legenda e a da sub-aba aberta."""
        self.shell.set_hint(PANES[self._current][1], self)

    # ---------------------------------------------------------------- refresh
    def refresh(self):
        """Chamado pela casca. Atualiza so o que esta na tela e a fila global."""
        for key in ("all", "posts", self._current):
            frame = self._panes.get(key)
            if frame is not None and hasattr(frame, "refresh"):
                try:
                    frame.refresh()
                except Exception:
                    pass

    def refresh_all(self):
        for frame in self._panes.values():
            # A aba do Bilibili nao tem refresh local: a lista dela vem do
            # canal, por rede, e so a pedido.
            if hasattr(frame, "refresh"):
                try:
                    frame.refresh()
                except Exception:
                    pass

    # --- compatibilidade com shell.focus_queue_row ------------------------
    def focus_job(self, job_id):
        """Vai para a fila do YouTube, seleciona a linha e abre o editor."""
        self.show("youtube")
        queue = self._panes["youtube"]
        queue.refresh()
        try:
            queue.tree.selection_set(job_id)
            queue.tree.see(job_id)
        except Exception:
            return
        queue.edit_selected()
