# -*- coding: utf-8 -*-
"""Library for the long videos on the channel.

Different source from the Shorts library, and that is the whole point: the
Shorts went through this app, so the manifest knows them. The long videos were
uploaded by hand - the manifest has never seen them. So this tab reads the
CHANNEL, with live statistics, and keeps no local state.

One videos.list call returns snippet, statistics and duration together, so
listing ~530 videos costs about 11 quota units.
"""
import threading
import webbrowser
from datetime import datetime, timezone
from tkinter import messagebox, ttk

import customtkinter as ctk

import durations
import upload_short as core
from . import confirm
from . import theme as T
from .uithread import post

COLS = ("published", "length", "title", "views", "likes", "comments", "age")
HEADERS = {"published": "Published", "length": "Length",
           "title": "YouTube title", "views": "Views", "likes": "Likes",
           "comments": "Comments", "age": "Age (d)"}
WIDTHS = {"published": 105, "length": 80, "title": 360, "views": 90,
          "likes": 70, "comments": 90, "age": 70}


class LongLibraryTab(ctk.CTkFrame):
    def __init__(self, parent, shell):
        super().__init__(parent, fg_color="transparent")
        self.shell = shell
        self._busy = False
        self._rows = []

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=T.PAD, pady=(T.PAD, T.GAP))
        self.load_btn = ctk.CTkButton(
            bar, text="Load from channel", command=self.load, height=34,
            width=150, corner_radius=T.RADIUS, font=T.font(13, "bold"),
            fg_color=T.ACCENT, hover_color=T.ACCENT_HOV)
        self.load_btn.pack(side="left")
        ctk.CTkButton(bar, text="Open on YouTube", command=self.open_link,
                      height=34, width=140, corner_radius=T.RADIUS,
                      font=T.F_BODY(), fg_color="transparent", border_width=1,
                      border_color=T.BORDER, text_color=T.TEXT,
                      hover_color=T.BG_HOVER).pack(side="left", padx=(6, 0))
        ctk.CTkLabel(bar, text="Live from the channel - these never went "
                               "through the queue.",
                     font=T.F_SMALL(), text_color=T.TEXT_MUTED).pack(
            side="left", padx=(12, 0))

        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.grid(row=1, column=0, sticky="nsew", padx=T.PAD)
        wrap.grid_columnconfigure(0, weight=1)
        wrap.grid_rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(wrap, columns=COLS, show="headings",
                                 selectmode="browse")
        for c in COLS:
            self.tree.heading(c, text=HEADERS[c],
                              command=lambda col=c: self._sort_by(col))
            self.tree.column(c, width=WIDTHS[c], anchor="w")
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)
        T.tag_colors(self.tree)
        self.tree.bind("<Double-1>", lambda _e: self.open_link())

        self.summary = ctk.CTkLabel(self, text="Click 'Load from channel'.",
                                    font=T.F_SMALL(), text_color=T.TEXT_MUTED,
                                    anchor="w")
        self.summary.grid(row=2, column=0, sticky="ew", padx=T.PAD,
                          pady=(T.GAP, T.PAD))
        self._sort_col, self._sort_rev = None, False

    @property
    def cfg(self):
        return self.shell.cfg

    def load(self):
        if self._busy:
            return
        self._busy = True
        self.load_btn.configure(state="disabled", text="Loading...")
        self.summary.configure(text="Reading the channel...")
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self):
        try:
            yt = core.get_authenticated_service()
            ch = yt.channels().list(part="contentDetails", mine=True).execute()
            pl = ch["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
            ids, seen, tok = [], set(), None
            while True:
                r = yt.playlistItems().list(part="contentDetails",
                                            playlistId=pl, maxResults=50,
                                            pageToken=tok).execute()
                for it in r["items"]:
                    v = it["contentDetails"]["videoId"]
                    if v not in seen:       # a paginacao repete entre paginas
                        seen.add(v)
                        ids.append(v)
                tok = r.get("nextPageToken")
                if not tok:
                    break
            out = []
            for i in range(0, len(ids), 50):
                out += yt.videos().list(
                    part="snippet,statistics,contentDetails",
                    id=",".join(ids[i:i + 50])).execute()["items"]
            post(self._show, out, None)
        except Exception as e:
            post(self._show, [], str(e))

    def _show(self, items, err):
        self._busy = False
        self.load_btn.configure(state="normal", text="Load from channel")
        if err:
            self.summary.configure(text="Could not read the channel: %s" % err[:90])
            return

        # Sem deteccao de "dud" aqui de proposito: o dud existe para decidir
        # se vale RECICLAR um video, e video longo e publicado uma vez so.
        now = datetime.now(timezone.utc)
        rows, cache = [], durations.load()

        for v in items:
            secs = durations.iso_seconds(v["contentDetails"]["duration"])
            cache[v["id"]] = secs
            if secs <= durations.SHORT_MAX:
                continue
            st = v.get("statistics", {})
            pub = v["snippet"]["publishedAt"]
            try:
                age = (now - datetime.fromisoformat(
                    pub.replace("Z", "+00:00"))).days
            except ValueError:
                age = None
            rows.append({
                "id": v["id"], "title": v["snippet"]["title"],
                "published": pub[:10], "secs": secs, "age": age,
                "views": int(st.get("viewCount", 0) or 0),
                "likes": int(st.get("likeCount", 0) or 0),
                "comments": int(st.get("commentCount", 0) or 0),
            })
        durations.save(cache)
        rows.sort(key=lambda r: r["published"], reverse=True)
        self._rows = rows

        for i in self.tree.get_children():
            self.tree.delete(i)
        for r in rows:
            self.tree.insert("", "end", iid=r["id"],
                             values=(r["published"], durations.hms(r["secs"]),
                                     r["title"], r["views"], r["likes"],
                                     r["comments"],
                                     "" if r["age"] is None else r["age"]))
        total = sum(r["views"] for r in rows)
        media = total // len(rows) if rows else 0
        def br(n):
            return "{:,}".format(n).replace(",", ".")
        self.summary.configure(
            text="%d long video(s)   •   %s views total   •   "
                 "%s on average" % (len(rows), br(total), br(media)))

    def _sort_by(self, col):
        self._sort_rev = not self._sort_rev if self._sort_col == col else False
        self._sort_col = col
        items = [(self.tree.set(i, col), i) for i in self.tree.get_children("")]
        items.sort(key=lambda t: core.natural_key(t[0]), reverse=self._sort_rev)
        for pos, (_v, iid) in enumerate(items):
            self.tree.move(iid, "", pos)

    def open_link(self):
        sel = self.tree.selection()
        if not sel:
            confirm.inform(self, "Open", "Select a video.")
            return
        webbrowser.open("https://youtu.be/%s" % sel[0])
