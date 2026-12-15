# -*- coding: utf-8 -*-
"""Calendario: tudo o que esta agendado, dia por dia.

Mesma regra da fila global: isto NAO e um arquivo novo, e uma leitura das
filas que ja existem (YouTube, TikTok, Bilibili, Reels e videos longos do
Facebook), desenhada num Canvas.

Arrastar um cartao para outro dia muda so a DATA; a hora fica. Hora, titulo e
o resto continuam sendo editados na aba da plataforma (duplo clique leva la).
So se move o que ainda nao saiu: o que ja foi ao ar aparece apagado, para
dar a nocao do ritmo, mas nao sai do lugar.

Os Shorts do YouTube nao ganham um segundo cartao para o Reel: o Reel nasce
na hora do upload e vai ao ar junto, entao ele vira um ponto rosa no proprio
cartao do Short. Cartao rosa sozinho e Reel de Short antigo (o backlog).
"""
import calendar as _cal
import tkinter as tk
import tkinter.font as tkfont
from datetime import date, datetime, timedelta

import customtkinter as ctk

from . import confirm
from . import icons
from . import schedule_data as SD
from . import theme as T

WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
PANE, LABEL = SD.PANE, SD.LABEL
DRAG_PX = 6          # quanto o mouse anda antes de um clique virar arraste


_d = SD._d


class CalendarTab(ctk.CTkFrame):
    def __init__(self, parent, shell, hub=None):
        super().__init__(parent, fg_color="transparent")
        self.shell = shell
        self.hub = hub
        self.mode = "month"
        self.anchor = date.today()
        self.items = []
        self._chips = {}         # id do retangulo no canvas -> item
        self._cells = []         # (x0, y0, x1, y1, date)
        self._press = None       # (item, x, y) do clique em curso
        self._ghost = None
        self._hover_cell = None
        self._last_move = None   # para o "Undo move"
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._build_toolbar()
        self._build_canvas()
        self._build_status()
        self.refresh()

    # -------------------------------------------------------------- widgets
    def _button(self, parent, text, cmd, w):
        return ctk.CTkButton(parent, text=text, command=cmd, height=34, width=w,
                             corner_radius=T.RADIUS, font=T.F_BODY(),
                             fg_color="transparent", border_width=1,
                             border_color=T.BORDER, text_color=T.TEXT,
                             hover_color=T.BG_HOVER)

    def _build_toolbar(self):
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=T.PAD, pady=(T.PAD, T.GAP))
        self._button(bar, "◀", lambda: self.step(-1), 40).pack(side="left")
        self._button(bar, "Today", self.today, 70).pack(side="left", padx=6)
        self._button(bar, "▶", lambda: self.step(1), 40).pack(side="left")
        self.period = ctk.CTkLabel(bar, text="", font=T.F_SECTION(),
                                   text_color=T.TEXT, width=190, anchor="w")
        self.period.pack(side="left", padx=(14, 10))
        self.view = ctk.CTkSegmentedButton(bar, values=["Month", "Week"],
                                           command=self._on_view,
                                           font=T.F_BODY(),
                                           selected_color=T.ACCENT,
                                           selected_hover_color=T.ACCENT_HOV)
        self.view.set("Month")
        self.view.pack(side="left")
        self.undo_btn = self._button(bar, "Undo move", self.undo, 100)
        self.undo_btn.pack(side="left", padx=(10, 0))
        self.undo_btn.configure(state="disabled")
        self._button(bar, "Refresh", self.refresh, 86).pack(side="left", padx=6)

        legend = ctk.CTkFrame(bar, fg_color="transparent")
        legend.pack(side="right")
        for plat, text in (("youtube", "YouTube"), ("meta", "Reels"),
                           ("facebook", "Facebook"), ("tiktok", "TikTok")):
            ctk.CTkLabel(legend, text="■", text_color=T.PLATFORM_COLOR[plat],
                         font=T.F_BODY()).pack(side="left", padx=(8, 2))
            ctk.CTkLabel(legend, text=text, font=T.F_SMALL(),
                         text_color=T.TEXT_MUTED).pack(side="left")

    def _build_canvas(self):
        self.canvas = tk.Canvas(self, highlightthickness=0, bd=0)
        self.canvas.grid(row=1, column=0, sticky="nsew", padx=T.PAD)
        self.canvas.bind("<Configure>", lambda _e: self.draw())
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Double-1>", self._on_double)
        self.canvas.bind("<Motion>", self._on_hover)
        self.canvas.bind("<Button-3>", self._on_right)
        self.menu = tk.Menu(self, tearoff=0)
        self.menu.add_command(label="Open in its tab", command=self._open_menu)
        self._menu_item = None

    def _build_status(self):
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=2, column=0, sticky="ew", padx=T.PAD, pady=(T.GAP, T.PAD))
        self.status = ctk.CTkLabel(bar, text="", font=T.F_SMALL(),
                                   text_color=T.TEXT_MUTED, anchor="w")
        self.status.pack(side="left", fill="x", expand=True)

    # ----------------------------------------------------------------- dados
    def _gather(self):
        return SD.gather(self.shell.cfg)

    def refresh(self):
        self.items, falhas = self._gather()
        self._falhas = falhas
        self.draw()

    # -------------------------------------------------------------- navegar
    def _on_view(self, value):
        self.mode = value.lower()
        self.draw()

    def today(self):
        self.anchor = date.today()
        self.draw()

    def step(self, n):
        if self.mode == "week":
            self.anchor += timedelta(days=7 * n)
        else:
            y, m = self.anchor.year, self.anchor.month + n
            y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
            self.anchor = date(y, m, 1)
        self.draw()

    def _days(self):
        """Os dias na tela, sempre em semanas inteiras de segunda a domingo."""
        if self.mode == "week":
            start = self.anchor - timedelta(days=self.anchor.weekday())
            return [start + timedelta(days=i) for i in range(7)]
        first = self.anchor.replace(day=1)
        start = first - timedelta(days=first.weekday())
        last = first.replace(day=_cal.monthrange(first.year, first.month)[1])
        end = last + timedelta(days=6 - last.weekday())
        return [start + timedelta(days=i) for i in range((end - start).days + 1)]

    # --------------------------------------------------------------- desenho
    def _scale(self):
        try:
            return ctk.ScalingTracker.get_widget_scaling(self)
        except Exception:
            return 1.0

    def draw(self):
        c = self.canvas
        c.delete("all")
        self._chips.clear()
        self._cells = []
        s = self._scale()
        W, H = c.winfo_width(), c.winfo_height()
        if W < 50 or H < 50:
            return
        bg, card = T.pick(T.BG_APP), T.pick(T.BG_CARD)
        border, text, muted = T.pick(T.BORDER), T.pick(T.TEXT), T.pick(T.TEXT_MUTED)
        c.configure(bg=bg)
        f_head = tkfont.Font(family=T.FAMILY, size=-int(12 * s), weight="bold")
        f_day = tkfont.Font(family=T.FAMILY, size=-int(12 * s))
        f_chip = tkfont.Font(family=T.FAMILY, size=-int(12 * s))

        days = self._days()
        weeks = len(days) // 7
        head_h = int(24 * s)
        cw, ch = W / 7.0, (H - head_h) / float(weeks)
        today = date.today()
        by_day = {}
        for it in self.items:
            by_day.setdefault(it["date"], []).append(it)

        for i, name in enumerate(WEEKDAYS):
            c.create_text(i * cw + 8 * s, head_h / 2, text=name, anchor="w",
                          font=f_head, fill=muted)

        # Na semana sobra altura: o cartao ganha uma segunda linha e o titulo
        # aparece quase inteiro, em vez de cortado em 20 letras.
        week = self.mode == "week"
        chip_h = int((40 if week else 22) * s)
        gap = int((5 if week else 3) * s)
        shown = 0
        for idx, d in enumerate(days):
            col, row = idx % 7, idx // 7
            x0, y0 = col * cw + 2, head_h + row * ch + 2
            x1, y1 = x0 + cw - 4, y0 + ch - 4
            other_month = self.mode == "month" and d.month != self.anchor.month
            fill = bg if (other_month or d < today) else card
            out = T.pick(T.ACCENT) if d == today else border
            c.create_rectangle(x0, y0, x1, y1, fill=fill, outline=out,
                               width=2 if d == today else 1)
            self._cells.append((x0, y0, x1, y1, d))
            lst = by_day.get(d, [])
            label = d.strftime("%d") if self.mode == "month" else d.strftime("%d/%m")
            c.create_text(x0 + 7 * s, y0 + 11 * s, text=label, anchor="w",
                          font=f_day, fill=muted if other_month else text)
            if lst:
                c.create_text(x1 - 7 * s, y0 + 11 * s, text=str(len(lst)),
                              anchor="e", font=f_day, fill=muted)
            cy = y0 + 22 * s
            room = int((y1 - cy - 4) // (chip_h + gap))
            for k, it in enumerate(lst):
                if k >= room - 1 and len(lst) > room:
                    rest = len(lst) - k
                    c.create_text(x0 + 8 * s, cy + chip_h / 2,
                                  text="+%d more" % rest, anchor="w",
                                  font=f_chip, fill=muted,
                                  tags=("more", "more:%s" % d.isoformat()))
                    break
                self._draw_chip(it, x0 + 4, cy, x1 - 4, cy + chip_h,
                                f_chip, s)
                cy += chip_h + gap
                shown += 1

        self.period.configure(text=self._period_text(days))
        self._set_status_default(days)

    def _draw_chip(self, it, x0, y0, x1, y1, font, s):
        c = self.canvas
        color = T.pick(T.PLATFORM_COLOR[it["platform"]])
        faded = it["done"]
        fg = T.pick(T.TEXT_MUTED) if faded else T.pick(T.TEXT)
        fill = T.pick(T.ROW_DONE) if faded else T.pick(T.BG_HOVER)
        outline = T.pick(T.ERROR) if it["status"] == "failed" else fill
        rect = c.create_rectangle(x0, y0, x1, y1, fill=fill, outline=outline,
                                  tags=("chip",))
        c.create_rectangle(x0, y0, x0 + 4 * s, y1, fill=color, outline=color,
                           tags=("chip",))
        tx = x0 + 9 * s
        right = x1 - 6 * s
        if it.get("reel"):
            # o ponto rosa: este Short tambem vai (ou foi) como Reel
            pink = T.pick(T.PLATFORM_COLOR["meta"])
            r = 3.5 * s
            cx, cy = right - r, (y0 + y1) / 2
            c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=pink,
                          outline=pink, tags=("chip",))
            right -= 2 * r + 5 * s
        if self.mode == "week":
            name = LABEL.get(it["platform"], icons.label(it["platform"]))
            top = "%s  ·  %s" % (it["time"], name) if it["time"] else name
            if it["status"] not in ("pending", "posted", "uploaded", "sent"):
                top += "  ·  " + it["status"]
            mid = (y0 + y1) / 2
            c.create_text(tx, mid - 9 * s, anchor="w", font=font,
                          fill=T.pick(T.TEXT_MUTED),
                          text=self._fit(top, font, right - tx), tags=("chip",))
            c.create_text(tx, mid + 9 * s, anchor="w", font=font, fill=fg,
                          text=self._fit(it["title"], font, x1 - 6 * s - tx),
                          tags=("chip",))
        else:
            txt = "%s  %s" % (it["time"], it["title"]) if it["time"] else it["title"]
            c.create_text(tx, (y0 + y1) / 2, anchor="w", font=font, fill=fg,
                          text=self._fit(txt, font, right - tx), tags=("chip",))
        # Todos os pedacos do cartao apontam para o mesmo item: clicar no
        # texto ou na faixa colorida e o mesmo que clicar no fundo.
        for part in c.find_overlapping(x0 + 1, y0 + 1, x1 - 1, y1 - 1):
            if "chip" in c.gettags(part):
                self._chips[part] = it
        _ = rect

    @staticmethod
    def _fit(text, font, width):
        if font.measure(text) <= width:
            return text
        while text and font.measure(text + "…") > width:
            text = text[:-1]
        return text + "…"

    def _period_text(self, days):
        if self.mode == "week":
            a, b = days[0], days[-1]
            return "%s – %s" % (a.strftime("%d/%m"), b.strftime("%d/%m/%Y"))
        return self.anchor.strftime("%B %Y").capitalize()

    def _set_status_default(self, days):
        vis = [i for i in self.items if days[0] <= i["date"] <= days[-1]]
        pend = [i for i in vis if not i["done"]]
        txt = "%d on screen   •   %d still to go out" % (len(vis), len(pend))
        if getattr(self, "_falhas", None):
            txt += "   •   could not read: %s" % ", ".join(self._falhas)
        self._status_default = txt
        self.status.configure(text=txt)

    # ---------------------------------------------------------------- mouse
    def _item_at(self, x, y):
        for part in reversed(self.canvas.find_overlapping(x, y, x, y)):
            if part in self._chips:
                return self._chips[part]
        return None

    def _cell_at(self, x, y):
        for x0, y0, x1, y1, d in self._cells:
            if x0 <= x <= x1 and y0 <= y <= y1:
                return d
        return None

    def _describe(self, it):
        name = LABEL.get(it["platform"], icons.label(it["platform"]))
        txt = "%s   •   %s %s   •   %s   •   %s" % (
            name, it["date"].strftime("%d/%m/%Y"), it["time"], it["status"],
            it["title"] or it.get("ref", ""))
        if it.get("reel"):
            txt += "   •   Reel: %s" % it["reel"]
        return txt

    def _on_hover(self, e):
        if self._press:
            return
        it = self._item_at(e.x, e.y)
        self.status.configure(text=self._describe(it) if it
                              else self._status_default)

    def _on_press(self, e):
        it = self._item_at(e.x, e.y)
        if it is None:
            more = [t for t in self.canvas.gettags("current")
                    if t.startswith("more:")]
            if more:
                # "+3 more" abre a semana daquele dia, onde cabe tudo.
                self.anchor = _d(more[0][5:])
                self.mode = "week"
                self.view.set("Week")
                self.draw()
            return
        self._press = (it, e.x, e.y)

    def _on_drag(self, e):
        if not self._press:
            return
        it, x, y = self._press
        if self._ghost is None:
            if abs(e.x - x) + abs(e.y - y) < DRAG_PX:
                return
            if not it["movable"]:
                self.status.configure(
                    text="This one already went out (or is going now) - it "
                         "stays where it is.")
                self._press = None
                return
            s = self._scale()
            self._ghost = self.canvas.create_text(
                e.x, e.y, anchor="w", text="  " + (it["title"][:40] or "…"),
                fill=T.pick(T.ACCENT), font=tkfont.Font(
                    family=T.FAMILY, size=-int(13 * s), weight="bold"))
        self.canvas.coords(self._ghost, e.x + 8, e.y)
        d = self._cell_at(e.x, e.y)
        if d != self._hover_cell:
            self._hover_cell = d
            self.canvas.delete("drop")
            for x0, y0, x1, y1, dd in self._cells:
                if dd == d:
                    self.canvas.create_rectangle(
                        x0, y0, x1, y1, outline=T.pick(T.ACCENT), width=3,
                        tags=("drop",))
            if d:
                self.status.configure(text="Move to %s %s"
                                      % (d.strftime("%a %d/%m"), it["time"]))

    def _on_release(self, e):
        press, ghost = self._press, self._ghost
        self._press, self._ghost, self._hover_cell = None, None, None
        self.canvas.delete("drop")
        if ghost is not None:
            self.canvas.delete(ghost)
        if not press or ghost is None:
            return
        it = press[0]
        d = self._cell_at(e.x, e.y)
        if d and d != it["date"]:
            self.move(it, d)

    def _on_double(self, e):
        it = self._item_at(e.x, e.y)
        if it:
            self._open(it)

    def _on_right(self, e):
        it = self._item_at(e.x, e.y)
        if it:
            self._menu_item = it
            self.menu.tk_popup(e.x_root, e.y_root)

    def _open_menu(self):
        if self._menu_item:
            self._open(self._menu_item)

    def _open(self, it):
        hub = self._hub()
        if hub is None:
            return
        if it["platform"] == "youtube" and not it["done"]:
            if hasattr(self.shell, "show"):
                self.shell.show("queue")
            hub.focus_job(it["key"])
        else:
            if hasattr(self.shell, "show"):
                self.shell.show("queue")
            hub.focus(PANE[it["platform"]], it["pane_iid"])

    # ---------------------------------------------------------------- mover
    def move(self, it, new_date, undo=False):
        """Troca a data de uma linha da fila, mantendo a hora."""
        erro = SD.move(self.shell.cfg, it, new_date)
        if erro:
            confirm.inform(self, "Move", erro)
            return
        old, plat = it["date"], it["platform"]
        self._last_move = None if undo else (plat, it["key"], old)
        self.undo_btn.configure(state="disabled" if undo else "normal")
        if undo:
            self.shell.toast("Move undone · back to %s" % new_date.strftime("%d/%m"))
        else:
            self.shell.toast("Queue saved · moved to %s" % new_date.strftime("%d/%m"),
                             action=("Undo", self.undo), ms=6000)
        self.shell.log("Calendar: %s '%s' moved %s → %s."
                       % (LABEL.get(plat, plat), it["title"][:50],
                          old.strftime("%d/%m"), new_date.strftime("%d/%m")))
        if plat == "youtube":
            same = [i for i in self.items if i["platform"] == "youtube"
                    and i["date"] == new_date and i["key"] != it["key"]]
            if len(same) >= 2:
                self.shell.log("Heads-up: %s now has %d Shorts."
                               % (new_date.strftime("%d/%m"), len(same) + 1))
        self._rearm(plat)
        hub = self._hub()
        if hub is not None:
            hub.refresh_all()
        self.refresh()

    def undo(self):
        if not self._last_move:
            return
        plat, key, old = self._last_move
        it = next((i for i in self.items if i["platform"] == plat
                   and i["key"] == key), None)
        if it is None:
            confirm.inform(self, "Undo move", "That row is no longer in the queue.")
            return
        self.move(it, old, undo=True)

    def _rearm(self, plat):
        try:
            run_at = SD.rearm(self.shell.cfg, plat)
            if run_at:
                self.shell.set_next_run("⏰ Next run: %s"
                                        % run_at.strftime("%d/%m %H:%M"))
        except Exception as e:
            self.shell.log("Could not arm the scheduler: %s" % e)

    def _hub(self):
        """O QueueHub. O calendario agora e pagina da barra lateral, entao o
        hub e procurado na casca quando nao veio no construtor."""
        if self.hub is not None:
            return self.hub
        page = getattr(self.shell, "page", None)
        return page("queue") if page else None
