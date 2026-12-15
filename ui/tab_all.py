# -*- coding: utf-8 -*-
"""Global queue: YouTube and TikTok in one table.

Each platform keeps its own CSV (queue_data.csv, queue_tiktok.csv). This is
not a third file, only a unified reading of both: the fields do not match
(TikTok has a caption, not a title), and one shared file would multiply
write conflicts.

Editar e enviar continua acontecendo na aba da plataforma. Aqui se ve o
conjunto e se pula para o lugar certo com um duplo clique.
"""
import os
import tkinter as tk
from datetime import datetime
from tkinter import ttk

import customtkinter as ctk

import tiktok_queue
import upload_short as core
from . import confirm
from . import icons
from . import theme as T

COLS = ("date", "time", "title", "ref", "status")
HEADERS = {"date": "Date", "time": "Time", "title": "Title / caption",
           "ref": "Source", "status": "Status"}
WIDTHS = {"date": 96, "time": 58, "title": 300, "ref": 180, "status": 88}

# status de cada fila -> tag de cor do theme.tag_colors
TAGS = {"pending": "ready", "uploading": "uploading", "failed": "failed",
        "sent": "done", "uploaded": "done", "posted": "done"}


def _blank_last(date):
    """Chave de ordenacao: sem data vai para o fim, nao para o comeco."""
    return (1, "") if not date else (0, date)


class AllQueueTab(ctk.CTkFrame):
    """`hub` e o QueueHub, que sabe trocar de aba e selecionar a linha."""

    def __init__(self, parent, shell, hub=None):
        super().__init__(parent, fg_color="transparent")
        self.shell = shell
        self.hub = hub
        # iid -> (plataforma, job_id, iid_na_aba_da_plataforma). O terceiro
        # existe porque a aba do Bilibili indexa a tabela pelo video_id do
        # YouTube, nao pelo job_id da fila.
        self._rows = {}
        self.query = ""          # busca da barra do QueueHub (ja sem acento)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._build_toolbar()
        self._build_table()
        self._build_summary()
        self.refresh()

    # -------------------------------------------------------------- widgets
    def _build_toolbar(self):
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=T.PAD, pady=(T.PAD, T.GAP))
        for text, cmd, w in (("Open in its tab", self.open_selected, 130),
                             ("Send now", self.send_now, 92),
                             ("Remove", self.remove_selected, 86),
                             ("Clear failed", self.clear_failed, 110),
                             ("Refresh", self.refresh, 86)):
            b = ctk.CTkButton(bar, text=text, command=cmd, height=34, width=w,
                              corner_radius=T.RADIUS, font=T.F_BODY(),
                              fg_color="transparent", border_width=1,
                              border_color=T.BORDER, text_color=T.TEXT,
                              hover_color=T.BG_HOVER)
            b.pack(side="left", padx=(0, 6))

    def _build_table(self):
        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.grid(row=1, column=0, sticky="nsew", padx=T.PAD)
        wrap.grid_columnconfigure(0, weight=1)
        wrap.grid_rowconfigure(0, weight=1)

        # "tree headings" e nao "headings": a coluna #0 e a unica que aceita
        # imagem, e e nela que o logo da plataforma mora.
        self.tree = ttk.Treeview(wrap, columns=COLS, show="tree headings",
                                 selectmode="extended")
        self.tree.heading("#0", text="Platform")
        self.tree.column("#0", width=116, minwidth=104, stretch=False,
                         anchor="w")
        for c in COLS:
            self.tree.heading(c, text=HEADERS[c])
            self.tree.column(c, width=WIDTHS[c], anchor="w")
        self.tree.grid(row=0, column=0, sticky="nsew")

        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)

        T.tag_colors(self.tree)
        self.tree.bind("<Double-1>", lambda _e: self.open_selected())
        self.tree.bind("<Button-3>", self._context_menu)
        self.menu = tk.Menu(self, tearoff=0)
        self.menu.add_command(label="Open in its tab", command=self.open_selected)
        self.menu.add_command(label="Send now", command=self.send_now)
        self.menu.add_separator()
        self.menu.add_command(label="Remove", command=self.remove_selected)
        self.menu.add_command(label="Clear failed", command=self.clear_failed)

    def _build_summary(self):
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=2, column=0, sticky="ew", padx=T.PAD, pady=(T.GAP, T.PAD))
        self.summary = ctk.CTkLabel(bar, text="", font=T.F_SMALL(),
                                    text_color=T.TEXT_MUTED, anchor="w")
        self.summary.pack(side="left")
        ctk.CTkLabel(bar, text="Double-click a row to edit it on its platform tab.",
                     font=T.F_SMALL(), text_color=T.TEXT_MUTED,
                     anchor="e").pack(side="right")

    # ----------------------------------------------------------------- dados
    def _gather(self):
        """Uma lista de dicts normalizados, vindos das tres filas.

        Uma fila ilegivel nao pode esconder as outras duas, por isso cada
        leitura tem o seu try: se o CSV do TikTok estiver em uso, o do YouTube
        ainda aparece.
        """
        out, falhas = [], []
        try:
            for r in core.load_manifest():
                if (r.get("status") or "pending") == "posted":
                    continue
                out.append({
                    "platform": "youtube", "job_id": r["job_id"],
                    "date": r.get("scheduled_date", ""),
                    "time": r.get("scheduled_time", ""),
                    "title": r.get("title", ""),
                    "ref": r.get("display_name") or r.get("filename", ""),
                    "status": r.get("status") or "pending",
                    "path": os.path.join(
                        core.queue_dir(self.shell.cfg),
                        r.get("filename", "")),
                })
        except Exception as e:
            falhas.append("YouTube (%s)" % e)
        try:
            for r in tiktok_queue.load():
                if r.get("status") == "uploaded":
                    continue
                out.append({
                    "platform": "tiktok", "job_id": r["job_id"],
                    "date": r.get("scheduled_date", ""),
                    "time": r.get("scheduled_time", ""),
                    "title": (r.get("caption") or "").replace("\n", " ")[:120],
                    "ref": r.get("display_name", ""),
                    "status": r.get("status") or "pending",
                    "path": r.get("source_path", ""),
                })
        except Exception as e:
            falhas.append("TikTok (%s)" % e)
        out.sort(key=lambda r: (_blank_last(r["date"]), r["time"],
                                r["platform"]))
        return out, falhas

    def refresh(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        self._rows.clear()
        rows, falhas = self._gather()
        if self.query:
            from .tab_feed import _fold
            rows = [r for r in rows
                    if self.query in _fold("%s %s" % (r["title"], r["ref"]))]
        contagem = {}
        hoje = datetime.now().strftime("%Y-%m-%d")
        atrasados = 0
        for r in rows:
            plat = r["platform"]
            contagem[plat] = contagem.get(plat, 0) + 1
            if r["date"] and r["date"] < hoje:
                atrasados += 1
            iid = "%s:%s" % (plat, r["job_id"])
            tag = TAGS.get(r["status"], "ready")
            if plat == "youtube" and tag == "ready" and (
                    not r["date"] or not r["title"] or len(r["title"]) > 100):
                tag = "missing"
            self.tree.insert(
                "", "end", iid=iid, text="  " + icons.label(plat),
                image=icons.platform_icon(plat) or "",
                values=(r["date"], r["time"], r["title"], r["ref"],
                        r["status"]),
                tags=(tag,))
            # Guarda a linha normalizada inteira: "Retry" precisa do status
            # e do ref, nao so da chave.
            r = dict(r)
            r["pane_iid"] = r["job_id"]
            self._rows[iid] = r

        partes = ["%s %d" % (icons.label(p), contagem.get(p, 0))
                  for p in ("youtube", "tiktok")]
        texto = "%d queued   •   %s" % (len(rows), "   •   ".join(partes))
        if atrasados:
            texto += "   •   %d overdue" % atrasados
        if falhas:
            texto += "   •   could not read: %s" % ", ".join(falhas)
        self.summary.configure(text=texto)

    def set_query(self, q):
        from .tab_feed import _fold
        self.query = _fold(q)
        self.refresh()

    # ----------------------------------------------------------------- acoes
    def _selected(self):
        return [self._rows[i] for i in self.tree.selection() if i in self._rows]

    def open_selected(self):
        sel = self._selected()
        if not sel:
            confirm.inform(self, "Open", "Select a row first.")
            return
        plat, pane_iid = sel[0]["platform"], sel[0]["pane_iid"]
        if self.hub is None:
            return
        self.hub.focus(plat, pane_iid)

    def shortcut(self, name):
        """Espaco = pre-visualizar a linha, Delete = remover (confirma)."""
        sel = self._selected()
        if not sel:
            if name == "space" and self.shell.preview_open():
                self.shell.close_preview()
                return True
            return False
        if name == "space":
            r = sel[0]
            self.shell.preview(r.get("path", ""), r["title"] or r["ref"])
            return True
        if name == "delete":
            self.remove_selected()
            return True
        return False

    def remove_selected(self):
        sel = self._selected()
        if not sel:
            return
        if not confirm.ask(
                self, "Remove",
                "Remove %d row(s) from the queue?\n\nThe video files stay on "
                "disk." % len(sel), ok="Remove", cancel="Cancel"):
            return
        yt = [r["job_id"] for r in sel if r["platform"] == "youtube"]
        tt = [r["job_id"] for r in sel if r["platform"] == "tiktok"]
        if yt:
            core.save_manifest([r for r in core.load_manifest()
                                if r["job_id"] not in set(yt)])
        if tt:
            tiktok_queue.remove(tt)
        self.shell.log("Removed %d row(s) from the global queue." % len(sel))
        if self.hub is not None:
            self.hub.refresh_all()
        else:
            self.refresh()

    def send_now(self):
        """Dispara AGORA a linha selecionada, sem esperar a hora marcada.

        Nao reimplementa o envio: leva para a aba da plataforma, seleciona a
        linha la e chama a acao que ja existe. As confirmacoes, as travas e o
        aviso de visibilidade continuam sendo os mesmos - um caminho so para
        publicar, nao dois que podem divergir.

        Serve tambem como "tentar de novo": uma linha que falhou e so mais
        uma que ainda nao subiu.
        """
        PRONTOS = ("posted", "uploaded", "sent")
        sel = [r for r in self._selected() if r["status"] not in PRONTOS]
        if not sel:
            confirm.inform(self, "Send now",
                           "Select a row that has not gone out yet.")
            return
        if len(sel) > 1:
            confirm.inform(self, "Send now",
                           "One at a time.\n\nEach send moves the whole video "
                           "file.")
            return
        if self.hub is None:
            return

        linha = sel[0]
        plat = linha["platform"]
        aba = self.hub.pane(plat)
        self.hub.show(plat)

        try:
            aba.refresh()
            aba.tree.selection_set(linha["job_id"])
            aba.tree.see(linha["job_id"])
        except Exception:
            confirm.inform(self, "Send now",
                           "Could not find that row on the %s tab. Send it "
                           "from there." % icons.label(plat))
            return
        if plat == "youtube":
            aba.upload_selected()
        elif plat == "tiktok":
            aba.post_selected()

    def clear_failed(self):
        """Tira da fila tudo que falhou, nas tres plataformas."""
        falhas = [r for r in self._rows.values() if r["status"] == "failed"]
        if not falhas:
            confirm.inform(self, "Clear failed", "Nothing failed. Good.")
            return
        if not confirm.ask(
                self, "Clear failed",
                "Remove %d failed row(s) from the queue?\n\nThe videos "
                "themselves are untouched - they can be queued again."
                % len(falhas), ok="Clear", cancel="Cancel"):
            return
        tt = [r["job_id"] for r in falhas if r["platform"] == "tiktok"]
        if tt:
            tiktok_queue.remove(tt)
        self.shell.log("Cleared %d failed row(s)." % len(falhas))
        if self.hub is not None:
            self.hub.refresh_all()
        else:
            self.refresh()

    def _context_menu(self, event):
        rowid = self.tree.identify_row(event.y)
        if rowid:
            self.tree.selection_set(rowid)
            linha = self._rows.get(rowid)
            # So o que ainda nao foi ao ar pode ser disparado. O que ja subiu
            # fica desabilitado, para um clique torto nao duplicar um video.
            pronto = bool(linha and linha["status"] in
                          ("posted", "uploaded", "sent"))
            self.menu.entryconfigure(
                "Send now", state="disabled" if pronto else "normal")
            self.menu.tk_popup(event.x_root, event.y_root)
