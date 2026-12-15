# -*- coding: utf-8 -*-
"""Fila em cartoes: o que vai sair, dia por dia, no estilo do Buffer.

Le o mesmo que o calendario (schedule_data.gather) e mostra so o que ainda
vai sair - mais o que ja saiu HOJE, para dar a nocao do dia. O resto da
historia esta na pagina History.

Cada cartao foi montado para ser lido em meio segundo, da esquerda para a
direita: miniatura 9:16 -> horario -> onde vai sair -> status. Titulo e
arquivo vem depois, para quem quer o detalhe.

Os tres estados de tela:
  * carregando: cartoes-esqueleto pulsando enquanto as filas sao lidas
    (numa thread - um CSV preso por outro processo nao congela a janela);
  * vazio: um convite para adicionar o primeiro Short, nao uma tela branca;
  * com dados: os cartoes, paginados de PAGE em PAGE (CustomTkinter fica
    lento com centenas de widgets, e ninguem rola 150 cartoes de uma vez).
"""
import os
import threading
import unicodedata
import webbrowser
from datetime import date, datetime, timedelta

import customtkinter as ctk

import upload_short as core
from . import confirm
from . import icons
from . import schedule_data as SD
from . import thumbs
from . import tokens as K
from .dialogs import _Dialog

PAGE = 12          # 30 custava segundos por resize (12/11): cada cartao sao ~40 widgets
THUMB = (54, 96)
FILTERS = [("all", "All"), ("youtube", "YouTube"), ("instagram", "Instagram"),
           ("facebook", "Facebook"), ("tiktok", "TikTok")]


def _fold(text):
    """minusculo e sem acento: "camera" acha "Câmera"."""
    t = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _status(it, now):
    """(rotulo, cor do texto, cor do fundo) da pilula de status."""
    st = it["status"]
    if it["done"]:
        return "Posted", K.STATUS_SUCCESS, K.STATUS_SUCCESS_BG
    if st == "failed":
        return "Failed", K.STATUS_DANGER, K.STATUS_DANGER_BG
    if st == "uploading":
        return "Uploading", K.STATUS_WARNING, K.STATUS_WARNING_BG
    if st == "partial":
        return "Partly out", K.STATUS_WARNING, K.STATUS_WARNING_BG
    try:
        go = datetime.strptime("%s %s" % (it["date"], it["time"] or "23:59"),
                               "%Y-%m-%d %H:%M")
    except ValueError:
        go = None
    if go and go < now:
        return "Overdue", K.STATUS_DANGER, K.STATUS_DANGER_BG
    if it.get("needs_info"):
        return "Needs a title", K.STATUS_WARNING, K.STATUS_WARNING_BG
    return "Scheduled", K.STATUS_INFO, K.STATUS_INFO_BG


def _pill(master, text, fg, bg, font_role="badge", image=None, width=0):
    return ctk.CTkLabel(master, text=text, image=image, compound="left",
                        fg_color=bg, text_color=fg, corner_radius=K.RADIUS_SM,
                        font=K.font(font_role), height=22, width=width,
                        padx=K.SPACE_SM)


def _ghost_button(master, text, command, width=0):
    return ctk.CTkButton(master, text=text, command=command, height=28,
                         width=width, corner_radius=K.RADIUS_MD,
                         font=K.font("meta"), fg_color="transparent",
                         hover_color=K.SURFACE_SUBTLE, border_width=1,
                         border_color=K.BORDER_DEFAULT,
                         text_color=K.TEXT_SECONDARY)


def _inside(widget, root):
    """O widget e `root` ou esta dentro dele?"""
    w = widget
    while w is not None:
        if w is root:
            return True
        w = getattr(w, "master", None)
    return False


# ---------------------------------------------------------------------------
# Cartao
# ---------------------------------------------------------------------------
class PostCard(ctk.CTkFrame):
    """Um post. O proprio frame e a "sombra"; o cartao branco fica dentro.

    O Tk nao tem box-shadow: a sombra e a cor deste frame aparecendo 1 px
    abaixo do cartao. No hover ela vira 3 px e o conjunto sobe 2 px - o
    mesmo efeito do translateY(-2px) de uma pagina web.
    """

    def __init__(self, master, tab, it):
        super().__init__(master, fg_color=K.SHADOW, corner_radius=K.RADIUS_XL)
        self.tab, self.it = tab, it
        self._hover = False
        self._selected = False
        self.grid_columnconfigure(0, weight=1)

        self.card = ctk.CTkFrame(self, fg_color=K.SURFACE_PRIMARY,
                                 corner_radius=K.RADIUS_XL, border_width=1,
                                 border_color=K.BORDER_DEFAULT)
        self.card.grid(row=0, column=0, sticky="ew", pady=(0, 1))
        self.card.grid_columnconfigure(1, weight=1)

        # 1) miniatura - esqueleto ate o ffmpeg devolver o quadro
        self.thumb = ctk.CTkLabel(self.card, text="", width=THUMB[0],
                                  height=THUMB[1], corner_radius=K.RADIUS_MD,
                                  fg_color=K.SURFACE_SKELETON)
        self.thumb.grid(row=0, column=0, rowspan=3, sticky="w",
                        padx=(K.SPACE_SM + K.SPACE_XS, K.SPACE_MD),
                        pady=K.SPACE_SM + K.SPACE_XS)
        if it.get("path") and os.path.exists(it["path"]):
            thumbs.request(self, it["path"], self._set_thumb)
        else:
            self._set_thumb(None)

        # 2) linha de leitura rapida: horario -> redes -> status
        top = ctk.CTkFrame(self.card, fg_color="transparent")
        top.grid(row=0, column=1, sticky="sw", pady=(K.SPACE_MD, 0))
        label, fg, bg = _status(it, tab.now)
        overdue = label == "Overdue"
        _pill(top, SD.when_label(it["date"], it["time"], tab.today),
              K.STATUS_DANGER if overdue else K.TEXT_PRIMARY,
              K.STATUS_DANGER_BG if overdue else K.SURFACE_SUBTLE,
              font_role="body-strong").pack(side="left")
        for net in it["dests"]:
            p = K.PLATFORM.get(net, K.PLATFORM["youtube"])
            img = icons.ctk_image(net, 14)
            chip = _pill(top, "" if img else SD.LABEL.get(net, net),
                         p["chip_fg"], p["chip_bg"], image=img,
                         width=30 if img else 0)
            chip.pack(side="left", padx=(K.SPACE_SM if net == it["dests"][0]
                                         else K.SPACE_XS, 0))
        _pill(top, "● " + label, fg, bg).pack(side="left", padx=(K.SPACE_SM, 0))

        # 3) titulo
        self.title = ctk.CTkLabel(self.card, text=it["title"] or it["ref"],
                                  font=K.font("card-title"),
                                  text_color=K.TEXT_PRIMARY, anchor="w")
        self.title.grid(row=1, column=1, sticky="ew", pady=(K.SPACE_SM, 0))

        # 4) metadados: arquivo + legenda queimada
        meta = ctk.CTkFrame(self.card, fg_color="transparent")
        meta.grid(row=2, column=1, sticky="nw", pady=(K.SPACE_XS, K.SPACE_MD))
        ref = it["ref"] if it["ref"] != it["title"] else ""
        if it["platform"] == "meta":
            ref = "Reel of an older Short  ·  " + ref
        elif it["platform"] == "facebook":
            ref = "Long video  ·  " + ref
        self.meta = ctk.CTkLabel(meta, text=ref, font=K.font("meta"),
                                 text_color=K.TEXT_MUTED, anchor="w")
        self.meta.pack(side="left")
        if it.get("captioned"):
            _pill(meta, "✓ Captions", K.STATUS_SUCCESS, K.STATUS_SUCCESS_BG
                  ).pack(side="left", padx=(K.SPACE_SM, 0))

        # 5) acoes - aparecem no hover
        self.actions = ctk.CTkFrame(self.card, fg_color="transparent")
        acts = [("Edit", self._edit)]
        if it["movable"]:
            acts.append(("Change date", self._change_date))
        acts.append(("Preview", self._open_video))
        for i, (text, cmd) in enumerate(acts):
            _ghost_button(self.actions, text, cmd).pack(
                side="left", padx=(0 if i == 0 else K.SPACE_XS, 0))

        self._full_title = self.title.cget("text")
        self._full_meta = self.meta.cget("text")
        self.card.bind("<Configure>", self._fit)
        self._bind_hover(self)
        self._bind_double(self)
        self._bind_click(self)

    # --- visual -----------------------------------------------------------
    def _set_thumb(self, img):
        try:
            if img is not None:
                self.thumb.configure(image=img, fg_color="transparent")
            else:
                p = K.PLATFORM.get(self.it["platform"], K.PLATFORM["youtube"])
                self.thumb.configure(text="▶", font=K.font("title"),
                                     text_color=p["chip_fg"], fg_color=p["chip_bg"])
        except Exception:
            pass                                # cartao ja destruido

    def _fit(self, _e=None):
        """Titulo e arquivo cortados com reticencias na largura que sobra."""
        w = self.card.winfo_width()
        if w < 100 or w == getattr(self, "_fit_w", None):
            return                       # mesma largura: nada a refazer
        self._fit_w = w
        s = ctk.ScalingTracker.get_widget_scaling(self)
        reserve = (THUMB[0] + 3 * K.SPACE_MD + 8 + 300) * s   # miniatura + acoes
        for lab, full, role in ((self.title, self._full_title, "card-title"),
                                (self.meta, self._full_meta, "meta")):
            f = K.font(role)
            room = max(60, (w - reserve) / s)
            txt = full
            if f.measure(txt) > room:
                # busca binaria: ~7 medicoes em vez de uma por letra cortada
                lo, hi = 0, len(full)
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if f.measure(full[:mid] + "…") <= room:
                        lo = mid
                    else:
                        hi = mid - 1
                txt = full[:lo] + "…"
            if lab.cget("text") != txt:
                lab.configure(text=txt)

    def _bind_hover(self, w):
        w.bind("<Enter>", self._enter, add="+")
        w.bind("<Leave>", self._leave, add="+")
        for c in w.winfo_children():
            self._bind_hover(c)

    def _bind_click(self, w):
        """Clicar no cartao (fora dos botoes) seleciona: e nele que Espaco,
        Delete e as setas agem."""
        if not isinstance(w, ctk.CTkButton):
            w.bind("<Button-1>", lambda _e: self.tab.select(self), add="+")
            for c in w.winfo_children():
                self._bind_click(c)

    def set_selected(self, on):
        if on != self._selected:
            self._selected = on
            self._paint_border()

    def _paint_border(self):
        try:
            if self._selected:
                self.card.configure(border_color=K.BRAND_ACCENT, border_width=2)
            else:
                self.card.configure(
                    border_color=K.BORDER_STRONG if self._hover else K.BORDER_DEFAULT,
                    border_width=1)
        except Exception:
            pass                                # cartao ja destruido

    def _bind_double(self, w):
        if not isinstance(w, ctk.CTkButton):
            w.bind("<Double-1>", lambda _e: self._edit(), add="+")
            for c in w.winfo_children():
                self._bind_double(c)

    def _enter(self, _e=None):
        if self._hover:
            return
        self._hover = True
        self.grid_configure(pady=(0, K.SPACE_SM + 2))     # sobe 2 px
        self.card.grid_configure(pady=(0, 3))             # sombra maior
        self._paint_border()
        self.actions.grid(row=0, column=2, rowspan=3, sticky="e",
                          padx=(K.SPACE_SM, K.SPACE_MD))
        if not getattr(self.actions, "_hooked", False):
            self.actions._hooked = True
            self._bind_hover(self.actions)

    def _leave(self, _e=None):
        # <Leave> dispara tambem ao passar para um filho do cartao. So sai do
        # hover de verdade se o ponteiro saiu do cartao inteiro.
        self.after(20, self._check_leave)

    def _check_leave(self):
        try:
            x, y = self.winfo_pointerxy()
            w = self.winfo_containing(x, y)
        except Exception:
            w = None
        if w is not None and _inside(w, self):
            return
        if not self._hover:
            return
        self._hover = False
        self.grid_configure(pady=(2, K.SPACE_SM))
        self.card.grid_configure(pady=(0, 1))
        self._paint_border()
        self.actions.grid_remove()

    # --- acoes ------------------------------------------------------------
    def _edit(self):
        self.tab.open_in_tab(self.it)

    def _change_date(self):
        self.tab.change_date(self.it)

    def _open_video(self):
        self.tab.select(self)
        self.tab.preview(self.it, web=True)


class SkeletonCard(ctk.CTkFrame):
    """Cartao-esqueleto: os blocos do cartao de verdade, pulsando."""

    def __init__(self, master):
        super().__init__(master, fg_color=K.SURFACE_PRIMARY,
                         corner_radius=K.RADIUS_XL, border_width=1,
                         border_color=K.BORDER_DEFAULT)
        self._blocks = []
        b = self._block(THUMB[0], THUMB[1])
        b.grid(row=0, column=0, rowspan=3, padx=(K.SPACE_SM + K.SPACE_XS, K.SPACE_MD),
               pady=K.SPACE_SM + K.SPACE_XS)
        self._block(220, 22).grid(row=0, column=1, sticky="sw", pady=(K.SPACE_MD, 0))
        self._block(360, 16).grid(row=1, column=1, sticky="w", pady=(K.SPACE_SM, 0))
        self._block(180, 12).grid(row=2, column=1, sticky="nw",
                                  pady=(K.SPACE_SM, K.SPACE_MD))
        self._on = False
        self._pulse()

    def _block(self, w, h):
        f = ctk.CTkFrame(self, width=w, height=h, corner_radius=K.RADIUS_SM,
                         fg_color=K.SURFACE_SUBTLE)
        f.grid_propagate(False)
        self._blocks.append(f)
        return f

    def _pulse(self):
        try:
            self._on = not self._on
            for b in self._blocks:
                b.configure(fg_color=K.SURFACE_SKELETON if self._on else K.SURFACE_SUBTLE)
            self.after(550, self._pulse)
        except Exception:
            pass                                # ja foi destruido


# ---------------------------------------------------------------------------
# Dialogo "Change date"
# ---------------------------------------------------------------------------
class ChangeDateDialog(_Dialog):
    """Data nova (a hora fica) ou "Next free slot", que pede ao planner o
    primeiro horario vago da grade - ai a hora muda junto. result = (date, hora)."""

    def __init__(self, parent, it, cfg=None):
        super().__init__(parent, "Change date", width=440)
        self.it, self.cfg = it, cfg or {}
        self.time = it["time"]
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=K.SPACE_LG, pady=K.SPACE_LG)
        body.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(body, text=it["title"][:48], font=K.font("body-strong"),
                     text_color=K.TEXT_PRIMARY, anchor="w").grid(
            row=0, column=0, columnspan=2, sticky="ew")
        self.info = ctk.CTkLabel(body, text="Now: %s  ·  the time stays the same"
                                 % SD.when_label(it["date"], it["time"]),
                                 font=K.font("meta"), text_color=K.TEXT_MUTED, anchor="w")
        self.info.grid(row=1, column=0, columnspan=2, sticky="ew",
                       pady=(K.SPACE_XS, K.SPACE_MD))

        row = ctk.CTkFrame(body, fg_color="transparent")
        row.grid(row=2, column=0, columnspan=2, sticky="ew")
        self.var = ctk.StringVar(value=it["date"].strftime("%d/%m/%Y"))
        ctk.CTkEntry(row, textvariable=self.var, width=130, height=34,
                     corner_radius=K.RADIUS_MD, font=K.font("body"),
                     border_color=K.BORDER_STRONG).pack(side="left")
        for txt, days in (("−1 day", -1), ("+1 day", 1), ("+1 week", 7)):
            _ghost_button(row, txt, lambda d=days: self._step(d)).pack(
                side="left", padx=(K.SPACE_SM, 0))
        # O planner so conhece a grade dos Shorts do YouTube.
        if it["platform"] == "youtube":
            ctk.CTkButton(body, text="⏭  Next free slot", command=self._next_free,
                          height=32, corner_radius=K.RADIUS_MD, font=K.font("body-strong"),
                          fg_color=K.BRAND_ACCENT_SOFT, hover_color=K.SURFACE_SUBTLE,
                          text_color=K.BRAND_ACCENT).grid(
                row=3, column=0, columnspan=2, sticky="w", pady=(K.SPACE_MD, 0))
        self._buttons(body, "Move", self._ok, row=4)
        self.bind("<Return>", lambda _e: self._ok())
        self.center()

    def _get(self):
        try:
            return datetime.strptime(self.var.get().strip(), "%d/%m/%Y").date()
        except ValueError:
            return None

    def _step(self, days):
        d = self._get() or self.it["date"]
        self.var.set((d + timedelta(days=days)).strftime("%d/%m/%Y"))

    def _next_free(self):
        import planner
        # O proprio horario conta como ocupado: senao, numa fila sem buracos,
        # o "primeiro vago" seria exatamente onde o Short ja esta.
        slot = planner.next_free_slot(
            self.cfg, topic=planner.topic_of({"display_name": self.it.get("ref")}))
        if not slot:
            confirm.inform(self, "Next free slot", "No free slot found.")
            return
        d, self.time = slot
        self.var.set(d.strftime("%d/%m/%Y"))
        atual = datetime.strptime("%s %s" % (self.it["date"], self.it["time"] or "00:00"),
                                  "%Y-%m-%d %H:%M")
        if datetime.strptime("%s %s" % (d, self.time), "%Y-%m-%d %H:%M") > atual:
            txt = ("No free slot before this one. The next is %s (after the queue "
                   "ends) - Move to push it there." % SD.when_label(d, self.time))
            cor = K.STATUS_WARNING
        else:
            txt = "Next free slot: %s  ·  no same-topic Short that day" % SD.when_label(d, self.time)
            cor = K.BRAND_ACCENT
        self.info.configure(text=txt, text_color=cor, wraplength=380, justify="left")

    def _ok(self):
        d = self._get()
        if d is None:
            confirm.inform(self, "Change date", "Use the format DD/MM/YYYY.")
            return
        self.result = (d, self.time)
        self.destroy()


# ---------------------------------------------------------------------------
# A tela
# ---------------------------------------------------------------------------
class FeedTab(ctk.CTkFrame):
    def __init__(self, parent, shell, hub=None):
        super().__init__(parent, fg_color="transparent")
        self.shell, self.hub = shell, hub
        self.filter = "all"
        self.items, self.falhas = [], []
        self.limit = PAGE
        self.today, self.now = date.today(), datetime.now()
        self._loading = False
        self.sel = None              # (plataforma, chave) do cartao selecionado
        self._cards = []
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self.query = ""
        self.list = ctk.CTkScrollableFrame(self, fg_color="transparent",
                                           corner_radius=0)
        self.list.grid(row=1, column=0, sticky="nsew", padx=(K.SPACE_MD, K.SPACE_SM))
        self.list.grid_columnconfigure(0, weight=1)
        self.summary = ctk.CTkLabel(self, text="", font=K.font("meta"),
                                    text_color=K.TEXT_MUTED, anchor="w")
        self.summary.grid(row=2, column=0, sticky="ew",
                          padx=K.SPACE_LG, pady=(K.SPACE_SM, K.SPACE_MD))
        self.refresh()

    # --- filtros (vem da barra do QueueHub) --------------------------------
    def set_filter(self, key):
        if key == self.filter:
            return
        self.filter, self.limit = key, PAGE
        self._render()

    def set_query(self, q):
        """Busca por titulo ou nome do arquivo, sem ligar para acento."""
        q = _fold(q)
        if q == self.query:
            return
        self.query, self.limit = q, PAGE
        self._render()

    # --- dados ------------------------------------------------------------
    def refresh(self):
        """Le as filas numa thread; ate la, esqueletos na tela."""
        if self._loading:
            return
        self._loading = True
        self.today, self.now = date.today(), datetime.now()
        if not self.items:
            self._clear()
            for i in range(4):
                SkeletonCard(self.list).grid(row=i, column=0, sticky="ew",
                                             pady=(2, K.SPACE_SM),
                                             padx=(0, K.SPACE_MD))
        box = {}

        def work():
            try:
                box["r"] = SD.gather(self.shell.cfg)
            except Exception as e:
                box["r"] = ([], ["queues (%s)" % e])

        t = threading.Thread(target=work, daemon=True)
        t.start()

        def wait():
            if t.is_alive():
                self.after(60, wait)
                return
            self._loading = False
            self.items, self.falhas = box["r"]
            self._render()
        self.after(60, wait)

    def _visible(self):
        hoje = self.today
        out = []
        for it in self.items:
            if it["done"] and it["date"] != hoje:
                continue                     # passado fica na History
            if self.filter != "all" and self.filter not in it["dests"]:
                continue
            if self.query and self.query not in _fold(
                    "%s %s" % (it["title"], it["ref"])):
                continue
            out.append(it)
        return out

    # --- desenho ----------------------------------------------------------
    def _clear(self):
        self._cards = []
        for w in self.list.winfo_children():
            w.destroy()

    def _render(self):
        self._clear()
        vis = self._visible()
        pend = [i for i in vis if not i["done"]]
        if not pend:
            self._empty()
        row = 0
        last_day = None
        for it in vis[:self.limit]:
            if it["date"] != last_day:
                last_day = it["date"]
                row = self._day_header(row, it["date"],
                                       sum(1 for i in vis if i["date"] == it["date"]))
            card = PostCard(self.list, self, it)
            card.grid(row=row, column=0, sticky="ew", pady=(2, K.SPACE_SM),
                      padx=(0, K.SPACE_MD))
            self._cards.append(card)
            if self.sel == (it["platform"], it["key"]):
                card.set_selected(True)
            row += 1
        if len(vis) > self.limit:
            ctk.CTkButton(self.list, text="Show %d more" % min(PAGE, len(vis) - self.limit),
                          command=self._more, height=34, corner_radius=K.RADIUS_MD,
                          font=K.font("body"), fg_color="transparent",
                          border_width=1, border_color=K.BORDER_DEFAULT,
                          text_color=K.TEXT_SECONDARY, hover_color=K.SURFACE_SUBTLE
                          ).grid(row=row, column=0, pady=(K.SPACE_SM, K.SPACE_LG))
        txt = "%d scheduled" % len(pend)
        if pend:
            ultimo = max(i["date"] for i in pend)
            txt += "   ·   runs until %s" % ultimo.strftime("%d/%m/%Y")
        if self.falhas:
            txt += "   ·   could not read: %s" % ", ".join(self.falhas)
        self.summary.configure(text=txt)

    def _day_header(self, row, d, n):
        if d == self.today:
            big = "Today"
        elif d == self.today + timedelta(days=1):
            big = "Tomorrow"
        else:
            big = d.strftime("%A")
        head = ctk.CTkFrame(self.list, fg_color="transparent")
        head.grid(row=row, column=0, sticky="ew",
                  pady=(K.SPACE_LG if row else K.SPACE_XS, K.SPACE_SM))
        ctk.CTkLabel(head, text=big, font=K.font("title"),
                     text_color=K.TEXT_PRIMARY).pack(side="left", padx=(K.SPACE_SM, 0))
        ctk.CTkLabel(head, text="%s  ·  %d post%s" % (d.strftime("%d/%m"), n,
                                                     "" if n == 1 else "s"),
                     font=K.font("meta"), text_color=K.TEXT_MUTED
                     ).pack(side="left", padx=(K.SPACE_SM, 0))
        return row + 1

    def _more(self):
        self.limit += PAGE
        self._render()

    def _empty(self):
        """Estado vazio: icone, uma frase e o proximo passo."""
        box = ctk.CTkFrame(self.list, fg_color=K.SURFACE_PRIMARY,
                           corner_radius=K.RADIUS_XL, border_width=1,
                           border_color=K.BORDER_DEFAULT)
        box.grid(row=0 if not self._visible() else 999, column=0, sticky="ew",
                 pady=(K.SPACE_LG, K.SPACE_SM), padx=(0, K.SPACE_MD))
        box.grid_columnconfigure(0, weight=1)
        icon = ctk.CTkLabel(box, text="🗓", font=ctk.CTkFont(size=40),
                            width=88, height=88, corner_radius=44,
                            fg_color=K.BRAND_ACCENT_SOFT, text_color=K.BRAND_ACCENT)
        icon.grid(row=0, column=0, pady=(K.SPACE_XL, K.SPACE_MD))
        if self.query:
            title = "Nothing matches “%s”" % self.query
            text = "The search looks at the title and the file name."
            btn, cmd = "Clear search", self._clear_search
        elif self.filter == "all":
            title = "No posts scheduled"
            text = ("Start by adding your first Short. It goes to YouTube and, "
                    "as a Reel, to Instagram and Facebook.")
            btn, cmd = "+  Add Short", self.add_short
        else:
            name = dict(FILTERS)[self.filter]
            title = "Nothing scheduled for %s" % name
            text = "The other networks still have posts waiting."
            btn, cmd = "Show all", self._show_all
        ctk.CTkLabel(box, text=title, font=K.font("title"),
                     text_color=K.TEXT_PRIMARY).grid(row=1, column=0)
        ctk.CTkLabel(box, text=text, font=K.font("body"), wraplength=420,
                     text_color=K.TEXT_MUTED).grid(row=2, column=0,
                                                  pady=(K.SPACE_XS, K.SPACE_MD))
        ctk.CTkButton(box, text=btn, command=cmd, height=36, width=0,
                      corner_radius=K.RADIUS_MD, font=K.font("body-strong"),
                      fg_color=K.BRAND_ACCENT, hover_color=K.BRAND_ACCENT_HOVER,
                      text_color=K.TEXT_ON_ACCENT).grid(row=3, column=0,
                                                       pady=(0, K.SPACE_XL))

    def _show_all(self):
        hub = self._hub()
        if hub is not None:
            hub.set_filter("all")
        else:
            self.set_filter("all")

    def _clear_search(self):
        hub = self._hub()
        if hub is not None:
            hub.set_search("")
        else:
            self.set_query("")

    # --- acoes ------------------------------------------------------------
    def _hub(self):
        if self.hub is not None:
            return self.hub
        page = getattr(self.shell, "page", None)
        return page("queue") if page else None

    def add_short(self):
        hub = self._hub()
        if hub is None:
            return
        yt = hub.pane("youtube")
        yt.add_videos()
        self.refresh()

    def open_in_tab(self, it):
        hub = self._hub()
        if hub is None:
            return
        if it["platform"] == "youtube" and not it["done"]:
            hub.focus_job(it["key"])
        else:
            hub.focus(SD.PANE[it["platform"]], it["pane_iid"])

    def change_date(self, it):
        dlg = ChangeDateDialog(self.winfo_toplevel(), it, self.shell.cfg)
        self.wait_window(dlg)
        if not dlg.result:
            return
        new_date, new_time = dlg.result
        if (new_date, new_time) == (it["date"], it["time"]):
            return
        erro = SD.move(self.shell.cfg, it, new_date, new_time)
        if erro:
            confirm.inform(self, "Change date", erro)
            return
        self.shell.log("Moved '%s' %s %s → %s %s." % (
            it["title"][:50], it["date"].strftime("%d/%m"), it["time"],
            new_date.strftime("%d/%m"), new_time))
        self.shell.toast("Queue saved · moved to %s %s"
                         % (new_date.strftime("%d/%m"), new_time))
        try:
            run_at = SD.rearm(self.shell.cfg, it["platform"])
            if run_at:
                self.shell.set_next_run("⏰ Next run: %s" % run_at.strftime("%d/%m %H:%M"))
        except Exception as e:
            self.shell.log("Could not arm the scheduler: %s" % e)
        self.refresh()

    # --- selecao e atalhos ------------------------------------------------
    def select(self, card):
        for c in self._cards:
            c.set_selected(c is card)
        self.sel = (card.it["platform"], card.it["key"]) if card else None
        try:
            self.focus_set()         # tira o foco da busca: as teclas voltam a valer
        except Exception:
            pass

    def _target(self):
        """O cartao em que as teclas agem: o selecionado; sem selecao, o
        que esta sob o ponteiro."""
        for c in self._cards:
            if c._selected:
                return c
        for c in self._cards:
            if c._hover:
                return c
        return None

    def _see(self, card):
        """Rola a lista ate o cartao aparecer inteiro."""
        try:
            canvas = self.list._parent_canvas
            self.update_idletasks()
            total = max(1, card.master.winfo_height())
            top, h = card.winfo_y(), card.winfo_height()
            y0, view = canvas.canvasy(0), canvas.winfo_height()
            if top < y0:
                canvas.yview_moveto(max(0, top - 40) / total)
            elif top + h > y0 + view:
                canvas.yview_moveto((top + h - view + 12) / total)
        except Exception:
            pass

    def shortcut(self, name):
        if name in ("up", "down"):
            if not self._cards:
                return False
            alvo = self._target()
            if alvo is None:
                i = 0
            else:
                i = self._cards.index(alvo) + (1 if name == "down" else -1)
                i = min(max(i, 0), len(self._cards) - 1)
            self.select(self._cards[i])
            self._see(self._cards[i])
            # Com a pre-visualizacao aberta, ela acompanha a selecao.
            if self.shell.preview_open():
                it = self._cards[i].it
                if it.get("path") and os.path.exists(it["path"]):
                    self.shell._player.play(it["path"], it["title"] or it["ref"])
            return True
        if name not in ("space", "delete"):
            return False
        alvo = self._target()
        if alvo is None:
            if name == "space" and self.shell.preview_open():
                self.shell.close_preview()
            else:
                self.shell.toast("Click a card first.", "info")
            return True
        self.select(alvo)
        if name == "space":
            self.preview(alvo.it)
        else:
            self.remove(alvo.it)
        return True

    def preview(self, it, web=False):
        p = it.get("path")
        if p and os.path.exists(p):
            self.shell.preview(p, it["title"] or it["ref"])
        elif web and it.get("video_id"):
            webbrowser.open("https://youtu.be/%s" % it["video_id"])
        elif it.get("video_id"):
            self.shell.toast("No local file for this one. Use the Preview button "
                             "to open it on YouTube.", "info")
        else:
            self.shell.toast("The video file is not on this PC.", "warning")

    def remove(self, it):
        """Tira o post da fila dele (o arquivo fica). Sempre com confirmacao."""
        if it["done"] or it["status"] == "uploading":
            self.shell.toast("This one already went out (or is going out now).",
                             "info")
            return
        plat = it["platform"]
        nome = (it["title"] or it["ref"])[:70]
        extra = ""
        if plat == "youtube" and len(it["dests"]) > 1:
            extra = "\n\nIts Reel (Instagram / Facebook) will not go out either."
        if not confirm.ask(
                self, "Remove from the queue",
                "Remove “%s” from the %s queue?\n\nScheduled for %s. The video "
                "file stays on disk.%s"
                % (nome, SD.LABEL.get(plat, plat),
                   SD.when_label(it["date"], it["time"]), extra),
                ok="Remove", cancel="Cancel", danger=True):
            return
        try:
            if plat == "youtube":
                with core.manifest_transaction() as rows:
                    row = next((r for r in rows if r["job_id"] == it["key"]), None)
                    if row is None or (row.get("status") or "pending") in (
                            "posted", "uploading"):
                        raise RuntimeError("it is no longer waiting in the queue")
                    rows.remove(row)
            elif plat == "tiktok":
                import tiktok_queue
                tiktok_queue.remove([it["key"]])
            elif plat == "facebook":
                import facebook_queue
                facebook_queue.remove([it["key"]])
            elif plat == "meta":
                import reels_queue
                reels_queue.remove([it["key"]])
            else:
                raise RuntimeError("unknown queue: %s" % plat)
        except Exception as e:
            confirm.inform(self, "Remove", "Could not remove it: %s" % e, kind="error")
            return
        # A selecao passa para o vizinho: da para seguir no teclado.
        keys = [(c.it["platform"], c.it["key"]) for c in self._cards]
        try:
            i = keys.index((plat, it["key"]))
            self.sel = keys[i + 1] if i + 1 < len(keys) else (keys[i - 1] if i else None)
        except ValueError:
            self.sel = None
        self.shell.log("Removed '%s' from the %s queue." % (nome, SD.LABEL.get(plat, plat)))
        self.shell.toast("Removed from the queue · the file stays on disk")
        try:
            run_at = SD.rearm(self.shell.cfg, plat)
            if run_at:
                self.shell.set_next_run("⏰ Next run: %s" % run_at.strftime("%d/%m %H:%M"))
        except Exception as e:
            self.shell.log("Could not arm the scheduler: %s" % e)
        self.refresh()

    def on_show(self):
        pass
