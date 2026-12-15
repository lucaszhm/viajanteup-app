# -*- coding: utf-8 -*-
"""Long videos tab: upload straight to YouTube, always private.

Why it exists: the Studio upload wizard stalls on the "Ad suitability" step
while the video is still processing, and a 16 GB render takes a while. The API
skips that wizard entirely - the video lands private and the questionnaire is
answered once, later, when it is actually time to publish.

The API cannot answer that questionnaire (the video resource has no
self-certification field), so this tab deliberately promises nothing about
monetisation. It gets the file up; you finish in Studio.
"""
import os
import threading
import uuid
import webbrowser
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk

import long_upload
import upload_short as core
from . import confirm
from . import theme as T
from .uithread import post

COLS = ("title", "file", "size", "status", "link")
HEADERS = {"title": "YouTube title (draft)", "file": "Local file", "size": "Size",
           "status": "Status", "link": "Studio (double-click)"}
WIDTHS = {"title": 300, "file": 230, "size": 80, "status": 120, "link": 200}


class LongTab(ctk.CTkFrame):
    def __init__(self, parent, shell):
        super().__init__(parent, fg_color="transparent")
        self.shell = shell
        self._items = {}            # iid -> {path, title, status, video_id}
        self._busy = False
        if hasattr(shell, "watch_busy"):
            shell.watch_busy(lambda: self._busy and "a long-video upload")

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=T.PAD, pady=(T.PAD, T.GAP))
        self.upload_btn = ctk.CTkButton(
            bar, text="Upload as private", command=self.upload_all, height=34,
            width=150, corner_radius=T.RADIUS, font=T.font(13, "bold"),
            fg_color=T.ACCENT, hover_color=T.ACCENT_HOV)
        self.upload_btn.pack(side="right")
        for text, cmd, w in (("+ Add", self.add_files, 92),
                             ("Edit title", self.edit_title, 100),
                             ("Remove", self.remove_selected, 90)):
            b = ctk.CTkButton(bar, text=text, command=cmd, height=34, width=w,
                              corner_radius=T.RADIUS, font=T.F_BODY(),
                              fg_color="transparent", border_width=1,
                              border_color=T.BORDER, text_color=T.TEXT,
                              hover_color=T.BG_HOVER)
            b.pack(side="left", padx=(0, 6))
        ctk.CTkLabel(bar, text="Always private. Set the real title and answer the "
                               "ad questions in Studio before publishing.",
                     font=T.F_SMALL(), text_color=T.WARN).pack(side="left",
                                                               padx=(10, 0))

        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.grid(row=1, column=0, sticky="nsew", padx=T.PAD)
        wrap.grid_columnconfigure(0, weight=1)
        wrap.grid_rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(wrap, columns=COLS, show="headings",
                                 selectmode="extended")
        for c in COLS:
            self.tree.heading(c, text=HEADERS[c])
            self.tree.column(c, width=WIDTHS[c], anchor="w")
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)
        T.tag_colors(self.tree)
        self.tree.bind("<Double-1>", self.on_double_click)

        foot = ctk.CTkFrame(self, fg_color="transparent")
        foot.grid(row=2, column=0, sticky="ew", padx=T.PAD, pady=(T.GAP, T.PAD))
        foot.grid_columnconfigure(0, weight=1)
        self.progress = ctk.CTkProgressBar(foot, height=8, corner_radius=4,
                                           progress_color=T.ACCENT)
        self.progress.grid(row=0, column=0, sticky="ew")
        self.progress.set(0)
        self.pct = ctk.CTkLabel(foot, text="", font=T.F_SMALL(),
                                text_color=T.TEXT_MUTED, width=120, anchor="e")
        self.pct.grid(row=0, column=1, padx=(10, 0))

    @property
    def cfg(self):
        return self.shell.cfg

    # ------------------------------------------------------------------ lista
    def refresh(self):
        for iid, it in self._items.items():
            try:
                size = "%.0f MB" % (os.path.getsize(it["path"]) / (1024 * 1024))
            except OSError:
                size = "—"
            tag = ""
            if it["status"] == "done":
                tag = "done"
            elif it["status"] == "failed":
                tag = "failed"
            elif it["status"].startswith("Uploading"):
                tag = "uploading"
            link = ("https://studio.youtube.com/video/%s/edit" % it["video_id"]
                    if it.get("video_id") else "")
            self.tree.item(iid, values=(it["title"], os.path.basename(it["path"]),
                                        size, it["status"], link),
                           tags=(tag,) if tag else ())

    def add_files(self):
        exts = " ".join("*" + e for e in self.cfg.get(
            "video_extensions", [".mp4", ".mov", ".m4v", ".webm"]))
        paths = filedialog.askopenfilenames(
            title="Choose long videos",
            filetypes=[("Videos", exts), ("All files", "*.*")])
        for p in paths:
            iid = uuid.uuid4().hex
            self._items[iid] = {"path": p,
                                "title": long_upload.default_title(p),
                                "status": "ready", "video_id": ""}
            self.tree.insert("", "end", iid=iid, values=())
        self.refresh()
        if paths:
            self.shell.log("%d long video(s) ready. They upload as PRIVATE."
                           % len(paths))

    def shortcut(self, name):
        """Espaco = pre-visualizar, Delete = tirar da lista (confirma)."""
        sel = [i for i in self.tree.selection() if i in self._items]
        if not sel:
            if name == "space" and self.shell.preview_open():
                self.shell.close_preview()
                return True
            return False
        if name == "space":
            it = self._items[sel[0]]
            self.shell.preview(it["path"], it["title"])
            return True
        if name == "delete":
            if confirm.ask(self, "Remove",
                           "Take %d video(s) off this list?\n\nThe files stay on "
                           "disk." % len(sel), ok="Remove", cancel="Cancel"):
                self.remove_selected()
            return True
        return False

    def remove_selected(self):
        for iid in list(self.tree.selection()):
            if self._items.get(iid, {}).get("status", "").startswith("Uploading"):
                continue
            self._items.pop(iid, None)
            self.tree.delete(iid)

    def edit_title(self):
        sel = self.tree.selection()
        if len(sel) != 1:
            confirm.inform(self, "Title", "Select one video.")
            return
        it = self._items[sel[0]]
        dlg = _TitleDialog(self.winfo_toplevel(), it["title"])
        self.wait_window(dlg)
        if dlg.result:
            it["title"] = dlg.result
            self.refresh()

    def on_double_click(self, event):
        iid = self.tree.identify_row(event.y)
        if not iid:
            return
        it = self._items.get(iid) or {}
        col = self.tree.identify_column(event.x)
        if col == "#5" and it.get("video_id"):
            webbrowser.open("https://studio.youtube.com/video/%s/edit"
                            % it["video_id"])
        elif col == "#1":
            self.tree.selection_set(iid)
            self.edit_title()

    # ----------------------------------------------------------------- upload
    def upload_all(self):
        if self._busy:
            return
        todo = [i for i, it in self._items.items() if it["status"] != "done"]
        sel = [i for i in self.tree.selection() if i in todo]
        todo = sel or todo
        if not todo:
            confirm.inform(self, "Nothing to upload", "Add videos first.")
            return
        names = "\n".join("- %s" % self._items[i]["title"] for i in todo[:8])
        extra = "" if len(todo) <= 8 else "\n... and %d more" % (len(todo) - 8)
        if not messagebox.askyesno(
                "Upload as private?",
                "Upload %d video(s) now?\n\n%s%s\n\nThey all land as PRIVATE. "
                "Monetisation and the ad questionnaire are still done in "
                "Studio, when you publish." % (len(todo), names, extra)):
            return
        self._busy = True
        self.upload_btn.configure(state="disabled", text="Uploading...")
        threading.Thread(target=self._worker, args=(todo,), daemon=True).start()

    def _worker(self, iids):
        try:
            youtube = core.get_authenticated_service()
        except Exception as e:
            post(self._done, "Could not authenticate: %s" % e)
            return
        for iid in iids:
            it = self._items.get(iid)
            if not it:
                continue

            def prog(frac, _iid=iid):
                post(self._progress, _iid, frac)

            try:
                vid = long_upload.upload_long(
                    self.cfg, youtube, it["path"], title=it["title"],
                    on_progress=prog,
                    log=lambda m: post(self.shell.log, m),
                    base_dir=core.BASE_DIR)
                it["video_id"], it["status"] = vid, "done"
            except Exception as e:
                it["status"] = "failed"
                post(self.shell.log, "Failed '%s': %s" % (it["title"], e))
            post(self.refresh)
        post(self._done, None)

    def _progress(self, iid, frac):
        it = self._items.get(iid)
        if it:
            it["status"] = "Uploading %d%%" % int(frac * 100)
        self.progress.set(frac)
        self.pct.configure(text="%d%%" % int(frac * 100))
        self.refresh()

    def _done(self, err):
        self._busy = False
        self.upload_btn.configure(state="normal", text="Upload as private")
        self.progress.set(0)
        self.pct.configure(text="")
        if err:
            self.shell.log(err)
            messagebox.showerror("Upload", err)
            return
        ok = sum(1 for it in self._items.values() if it["status"] == "done")
        self.shell.log("Long videos: %d uploaded as private. Open them in Studio "
                       "to set the title and publish." % ok)


class _TitleDialog(ctk.CTkToplevel):
    """Small prompt - simpledialog would look like 1998 next to the rest."""

    def __init__(self, parent, current):
        super().__init__(parent)
        self.title("Video title")
        self.configure(fg_color=T.BG_APP)
        self.result = None
        self.transient(parent)
        self.resizable(False, False)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.after(120, lambda: self.grab_set())

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=T.PAD + 4, pady=T.PAD)
        ctk.CTkLabel(body, text="Draft title (max 100)", font=T.F_BODY(),
                     text_color=T.TEXT, anchor="w").pack(fill="x", pady=(0, 6))
        self.var = ctk.StringVar(value=current)
        entry = ctk.CTkEntry(body, textvariable=self.var, width=460, height=36,
                             corner_radius=T.RADIUS, font=T.F_BODY(),
                             border_color=T.BORDER)
        entry.pack(fill="x")
        entry.bind("<Return>", lambda _e: self._ok())
        entry.focus_set()

        bar = ctk.CTkFrame(body, fg_color="transparent")
        bar.pack(fill="x", pady=(16, 0))
        ctk.CTkButton(bar, text="Cancel", command=self.destroy, width=100,
                      corner_radius=T.RADIUS, font=T.F_BODY(),
                      fg_color="transparent", border_width=1,
                      border_color=T.BORDER, text_color=T.TEXT,
                      hover_color=T.BG_HOVER).pack(side="right", padx=(8, 0))
        ctk.CTkButton(bar, text="Save", command=self._ok, width=110,
                      corner_radius=T.RADIUS, font=T.font(13, "bold"),
                      fg_color=T.ACCENT, hover_color=T.ACCENT_HOV).pack(side="right")

        self.update_idletasks()
        px, py = parent.winfo_rootx(), parent.winfo_rooty()
        pw, ph = parent.winfo_width(), parent.winfo_height()
        w, h = 540, self.winfo_height()
        self.geometry("%dx%d+%d+%d" % (w, h, px + (pw - w) // 2, py + ph // 3))

    def _ok(self):
        v = self.var.get().strip()
        if v:
            self.result = v[:100]
        self.destroy()
