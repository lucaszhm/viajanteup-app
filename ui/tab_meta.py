# -*- coding: utf-8 -*-
"""Facebook & Instagram tab.

Two lists in one tab:

  * Reels: each Short that goes up to YouTube also goes out as a Reel on the
    Page and on Instagram, at the YouTube go-live (reels_queue.py). Nothing is
    imported by hand - the upload itself adds the row. The YouTube Shorts still
    waiting show up here too, greyed, so the order is visible.
  * Long videos: masters sent to the Facebook Page, scheduled by Meta
    (facebook_queue.py). Instagram has no API for long videos, so its column
    is only a checklist.
"""
import os
import threading
import webbrowser
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk

import errorlog
import facebook_queue as fq
import meta_upload as mu
import reels_queue as rq
import upload_short as core
from . import confirm
from . import icons
from . import theme as T
from .common import valid_date, valid_time
from .uithread import post

REEL_COLS = ("golive", "title", "fb", "ig", "note")
REEL_HEADERS = {"golive": "Go-live", "title": "Short", "fb": "Facebook",
                "ig": "Instagram", "note": "Note"}
REEL_WIDTHS = {"golive": 130, "title": 360, "fb": 120, "ig": 120, "note": 260}

LONG_COLS = ("date", "time", "title", "fb", "ig", "note")
LONG_HEADERS = {"date": "Date", "time": "Time", "title": "Title",
                "fb": "Facebook", "ig": "Instagram (app)", "note": "Note"}
LONG_WIDTHS = {"date": 100, "time": 62, "title": 380, "fb": 110, "ig": 120,
               "note": 220}

MODES = ("Reels (Shorts)", "Long videos")
PERMISSIONS = ("pages_show_list, pages_read_engagement, pages_manage_posts, "
               "business_management, instagram_basic, instagram_content_publish")


def _btn(master, text, cmd, width, primary=False):
    if primary:
        return ctk.CTkButton(master, text=text, command=cmd, height=34, width=width,
                             corner_radius=T.RADIUS, font=T.font(13, "bold"),
                             fg_color=T.ACCENT, hover_color=T.ACCENT_HOV)
    return ctk.CTkButton(master, text=text, command=cmd, height=34, width=width,
                         corner_radius=T.RADIUS, font=T.F_BODY(),
                         fg_color="transparent", border_width=1,
                         border_color=T.BORDER, text_color=T.TEXT,
                         hover_color=T.BG_HOVER)


def _net_status(row, net, now):
    st = row.get(net + "_status", "")
    if st == "done":
        return "✓ posted"
    if st == "skip":
        return "—"
    if int(row.get("tries") or 0) >= rq.MAX_TRIES:
        return "gave up"
    g = rq._go_live(row)
    if g and g > now:
        return "at go-live"
    return "retrying" if row.get("tries", "0") != "0" else "pending"


class MetaTab(ctk.CTkFrame):
    def __init__(self, parent, shell):
        super().__init__(parent, fg_color="transparent")
        self.shell = shell
        self._busy = False
        if hasattr(shell, "watch_busy"):
            shell.watch_busy(lambda: self._busy and "a Facebook/Instagram upload")
        self._mode = MODES[0]

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        self._build_account(0)
        self._build_modes(1)
        self._build_toolbars(2)
        self._build_tables(3)
        self._build_footer(4)
        self._set_mode(MODES[0])

    @property
    def cfg(self):
        return self.shell.cfg

    # ----------------------------------------------------------- conexao
    def _build_account(self, row):
        card = ctk.CTkFrame(self, fg_color=T.BG_CARD, corner_radius=T.RADIUS,
                            border_width=1, border_color=T.BORDER)
        card.grid(row=row, column=0, sticky="ew", padx=T.PAD, pady=(T.PAD, T.GAP))
        card.grid_columnconfigure(0, weight=1)
        self.acct_lbl = ctk.CTkLabel(card, text="", font=T.F_BODY(),
                                     text_color=T.TEXT, anchor="w", justify="left")
        self.acct_lbl.grid(row=0, column=0, sticky="w", padx=T.PAD, pady=(12, 4))
        self.connect_btn = ctk.CTkButton(
            card, text="Connect", command=self.connect, width=130, height=32,
            corner_radius=T.RADIUS, font=T.F_BODY(), fg_color="transparent",
            border_width=1, border_color=T.ACCENT, text_color=T.ACCENT,
            hover_color=T.BG_HOVER)
        self.connect_btn.grid(row=0, column=1, rowspan=2, padx=T.PAD)

        sw = ctk.CTkFrame(card, fg_color="transparent")
        sw.grid(row=1, column=0, sticky="w", padx=T.PAD, pady=(0, 12))
        self.switches = {}
        for key, text in (("meta_reels_enabled", "Shorts go out as Reels"),
                          ("meta_reels_facebook", "Facebook Page"),
                          ("meta_reels_instagram", "Instagram")):
            default = key != "meta_reels_enabled"
            s = ctk.CTkSwitch(sw, text=text, font=T.F_SMALL(), text_color=T.TEXT,
                              progress_color=T.ACCENT,
                              command=lambda k=key: self._toggle(k))
            if self.cfg.get(key, default):
                s.select()
            s.pack(side="left", padx=(0, 18))
            self.switches[key] = s
        self._refresh_account()

    def _refresh_account(self):
        if not mu.is_connected(self.cfg):
            self.acct_lbl.configure(
                text="Not connected. Needs the Meta App ID, App Secret and a user "
                     "token from the Graph API Explorer.", text_color=T.WARN)
            self.connect_btn.configure(text="Connect")
            return
        tok = mu.load_token()
        ig = ("Instagram @%s" % tok["ig_username"]) if tok.get("ig_user_id") \
            else "no Instagram linked to the Page"
        on = rq.enabled(self.cfg)
        self.acct_lbl.configure(
            text="Page %s  •  %s  •  Reels %s"
                 % (tok.get("page_name", "?"), ig, "ON" if on else "OFF"),
            text_color=T.OK if on else T.TEXT)
        self.connect_btn.configure(text="Reconnect")

    def _toggle(self, key):
        self.cfg[key] = bool(self.switches[key].get())
        core.save_config(self.cfg)
        self._refresh_account()
        self.refresh()
        try:
            # Reels ligados mudam QUANDO a proxima rodada precisa acontecer.
            run_at = core.schedule_next_run(self.cfg)
            if run_at:
                self.shell.set_next_run("⏰ Next run: %s" % run_at.strftime("%d/%m %H:%M"))
        except Exception as e:
            self.shell.log("Could not arm the scheduler: %s" % e)
        self.shell.log("%s: %s" % (self.switches[key].cget("text"),
                                   "on" if self.cfg[key] else "off"))

    def connect(self):
        dlg = ConnectDialog(self.winfo_toplevel(), self.cfg)
        self.wait_window(dlg)
        if not dlg.result:
            return
        app_id, secret, token = dlg.result
        self.cfg["meta_app_id"], self.cfg["meta_app_secret"] = app_id, secret
        core.save_config(self.cfg)
        self.connect_btn.configure(state="disabled", text="Connecting...")
        threading.Thread(target=self._connect_worker, args=(token,), daemon=True).start()

    def _connect_worker(self, token):
        try:
            tok = mu.connect_with_user_token(self.cfg, token, page_name=self.cfg.get("meta_page_name", ""))
            post(self._connect_done, tok, None)
        except Exception as e:
            post(self._connect_done, None, str(e))

    def _connect_done(self, tok, err):
        self.connect_btn.configure(state="normal")
        self._refresh_account()
        if err:
            self.shell.log("Meta: %s" % err)
            messagebox.showerror("Could not connect", err)
            return
        self.shell.log("Connected to %s." % tok.get("page_name"))

    # ----------------------------------------------------------- modos
    def _build_modes(self, row):
        self.mode_btn = ctk.CTkSegmentedButton(
            self, values=list(MODES), command=self._set_mode, font=T.F_BODY(),
            selected_color=T.ACCENT, selected_hover_color=T.ACCENT_HOV)
        self.mode_btn.grid(row=row, column=0, sticky="w", padx=T.PAD, pady=(0, T.GAP))

    def _build_toolbars(self, row):
        self.bars = {}
        reels = ctk.CTkFrame(self, fg_color="transparent")
        self.run_btn = _btn(reels, "Post due now", self.run_reels, 130, primary=True)
        self.run_btn.pack(side="right")
        for text, cmd, w in (("Open on Instagram", lambda: self.open_reel("ig"), 150),
                             ("Open on Facebook", lambda: self.open_reel("fb"), 145),
                             ("Retry", self.retry_reels, 80),
                             ("Remove", self.remove_reels, 90),
                             ("Refresh", self.refresh, 90)):
            _btn(reels, text, cmd, w).pack(side="left", padx=(0, 6))
        self.bars[MODES[0]] = reels

        longs = ctk.CTkFrame(self, fg_color="transparent")
        self.up_btn = _btn(longs, "Upload to Facebook", self.run_long, 160, primary=True)
        self.up_btn.pack(side="right")
        for text, cmd, w in (("Add long video...", self.add_long, 150),
                             ("Posted on Instagram ✓", self.mark_ig_long, 175),
                             ("Open on Facebook", self.open_long, 145),
                             ("Remove", self.remove_long, 90)):
            _btn(longs, text, cmd, w).pack(side="left", padx=(0, 6))
        self.bars[MODES[1]] = longs
        for bar in self.bars.values():
            bar.grid(row=row, column=0, sticky="ew", padx=T.PAD, pady=(0, T.GAP))

    def _build_tables(self, row):
        self.trees = {}
        for mode, cols, heads, widths in ((MODES[0], REEL_COLS, REEL_HEADERS, REEL_WIDTHS),
                                          (MODES[1], LONG_COLS, LONG_HEADERS, LONG_WIDTHS)):
            wrap = ctk.CTkFrame(self, fg_color="transparent")
            wrap.grid(row=row, column=0, sticky="nsew", padx=T.PAD)
            wrap.grid_columnconfigure(0, weight=1)
            wrap.grid_rowconfigure(0, weight=1)
            tree = ttk.Treeview(wrap, columns=cols, show="headings", selectmode="extended")
            for c in cols:
                # Logo da rede no cabecalho da coluna dela.
                logo = icons.platform_icon({"fb": "facebook", "ig": "instagram"}.get(c, ""), 16)
                tree.heading(c, text=" " + heads[c] if logo else heads[c],
                             image=logo or "", anchor="w")
                tree.column(c, width=widths[c], anchor="w")
            tree.grid(row=0, column=0, sticky="nsew")
            sb = ttk.Scrollbar(wrap, orient="vertical", command=tree.yview)
            sb.grid(row=0, column=1, sticky="ns")
            tree.configure(yscrollcommand=sb.set)
            T.tag_colors(tree)
            self.trees[mode] = (wrap, tree)
        self.trees[MODES[0]][1].bind("<Double-1>", lambda _e: self.open_reel("ig"))
        self.trees[MODES[1]][1].bind("<Double-1>", lambda _e: self.open_long())

    def _build_footer(self, row):
        self.summary = ctk.CTkLabel(self, text="", font=T.F_SMALL(),
                                    text_color=T.TEXT_MUTED, anchor="w")
        self.summary.grid(row=row, column=0, sticky="ew", padx=T.PAD, pady=(T.GAP, 6))
        self.progress = ctk.CTkProgressBar(self, height=8, corner_radius=4,
                                           progress_color=T.ACCENT)
        self.progress.grid(row=row + 1, column=0, sticky="ew", padx=T.PAD, pady=(0, T.PAD))
        self.progress.set(0)

    def _set_mode(self, mode):
        self._mode = mode
        self.mode_btn.set(mode)
        self.bars[mode].tkraise()
        self.trees[mode][0].tkraise()
        self.refresh()

    @property
    def tree(self):
        return self.trees[self._mode][1]

    # -------------------------------------------------------------- dados
    def refresh(self):
        # A cor sai do tema atual: a troca de tema chama refresh().
        self.trees[MODES[0]][1].tag_configure("waiting", foreground=T.pick(T.TEXT_MUTED))
        self._refresh_account()
        if self._mode == MODES[0]:
            self._refresh_reels()
        else:
            self._refresh_long()

    def _refresh_reels(self):
        tree = self.trees[MODES[0]][1]
        tree.delete(*tree.get_children())
        now = datetime.now()
        rows = rq.load()
        have = {r.get("youtube_id") for r in rows}
        items = []
        for r in rows:
            g = rq._go_live(r)
            fb, ig = _net_status(r, "fb", now), _net_status(r, "ig", now)
            done = all(s in ("✓ posted", "—") for s in (fb, ig))
            tag = "posted" if done else ("failed" if "gave up" in (fb, ig) else "ready")
            items.append((g or now, r["job_id"],
                          (r.get("go_live", ""), r.get("display_name", ""), fb, ig,
                           r.get("note", "")), tag))
        # Os Shorts que ainda vao subir no YouTube: viram Reel quando subirem.
        waiting = 0
        if rq.enabled(self.cfg):
            for r in core.load_manifest():
                if r.get("status") == "posted" or r.get("video_id") in have:
                    continue
                d, t = r.get("scheduled_date", ""), r.get("scheduled_time", "")
                try:
                    g = datetime.strptime("%s %s" % (d, t or "00:00"), "%Y-%m-%d %H:%M")
                except ValueError:
                    continue
                fb = "after YouTube" if self.cfg.get("meta_reels_facebook", True) else "—"
                ig = "after YouTube" if self.cfg.get("meta_reels_instagram", True) else "—"
                items.append((g, "yt:" + r["job_id"],
                              ("%s %s" % (d, t), r.get("display_name") or r["filename"],
                               fb, ig, ""), "waiting"))
                waiting += 1
        items.sort(key=lambda x: x[0])
        first_open = None
        for _g, iid, values, tag in items:
            tree.insert("", "end", iid=iid, values=values, tags=(tag,))
            if first_open is None and tag != "posted":
                first_open = iid
        if first_open:
            tree.see(first_open)
        posted = sum(1 for r in rows if r.get("fb_status") in ("done", "skip")
                     and r.get("ig_status") in ("done", "skip"))
        state = "Reels ON" if rq.enabled(self.cfg) else \
            "Reels OFF - turn on \"Shorts go out as Reels\" above"
        self.summary.configure(text="%s  •  %d posted  •  %d in progress  •  %d waiting "
                                    "for YouTube" % (state, posted, len(rows) - posted,
                                                     waiting))

    def _refresh_long(self):
        tree = self.trees[MODES[1]][1]
        tree.delete(*tree.get_children())
        rows = fq.load()
        rows.sort(key=lambda r: (r.get("scheduled_date", ""), r.get("scheduled_time", "")))
        for r in rows:
            st = r.get("status", "pending")
            tag = {"uploaded": "posted", "failed": "failed"}.get(st, "ready")
            ig = {"todo": "to do", "done": "✓ posted", "skip": "—"}.get(r.get("ig_status"), "")
            tree.insert("", "end", iid=r["job_id"], tags=(tag,),
                        values=(r.get("scheduled_date", ""), r.get("scheduled_time", ""),
                                r.get("title", ""), st, ig, r.get("note", "")))
        todo = len(fq.instagram_todo(rows))
        self.summary.configure(text="%d long video(s)  •  %d waiting for upload  •  "
                                    "%d to post on Instagram by hand"
                                    % (len(rows), sum(r.get("status") == "pending" for r in rows),
                                       todo))

    def _selected(self, rows):
        ids = set(self.tree.selection())
        return [r for r in rows if r["job_id"] in ids]

    # ------------------------------------------------------------- reels
    def run_reels(self):
        if self._busy:
            return
        if not rq.enabled(self.cfg):
            confirm.inform(self, "Reels", "Reels are off or the account is not connected.")
            return
        self._start(self.run_btn, "Posting...")
        threading.Thread(target=self._reels_worker, daemon=True).start()

    def _reels_worker(self):
        err = None
        try:
            rq.run_due(self.cfg, log=lambda m: post(self.shell.log, m))
        except Exception as e:
            err = str(e)
            errorlog.record("meta.reels", e)
        post(self._finish, self.run_btn, "Post due now", err)

    def retry_reels(self):
        rows = self._selected(rq.load())
        if not rows:
            confirm.inform(self, "Retry", "Select the Reels to try again.")
            return
        rq.retry([r["job_id"] for r in rows])
        self.refresh()
        self.shell.log("Reels: %d row(s) will be tried again on the next run." % len(rows))

    def shortcut(self, name):
        """Espaco = pre-visualizar, Delete = remover (confirma), na lista
        que estiver na frente (Reels ou videos longos)."""
        if not self.tree.selection():
            if name == "space" and self.shell.preview_open():
                self.shell.close_preview()
                return True
            return False
        reels = self._mode == MODES[0]
        if name == "space":
            rows = self._selected(rq.load() if reels else fq.load())
            if rows:
                self.shell.preview(rows[0].get("source_path", ""),
                                   rows[0].get("display_name")
                                   or rows[0].get("title", ""))
            else:
                self.shell.toast("This row is a YouTube Short - preview it in "
                                 "the YouTube queue.", "info")
            return True
        if name == "delete":
            if reels:
                self.remove_reels()
            else:
                self.remove_long()
            return True
        return False

    def remove_reels(self):
        rows = self._selected(rq.load())
        if not rows:
            confirm.inform(self, "Remove", "Select Reels from the list (the greyed rows "
                                          "are YouTube Shorts and stay in the YouTube queue).")
            return
        if not messagebox.askyesno("Remove", "Remove %d Reel(s) from this list?\n\n"
                                             "Anything already posted stays on Facebook and "
                                             "Instagram; pending ones will not go out."
                                   % len(rows)):
            return
        rq.remove([r["job_id"] for r in rows])
        self.refresh()

    def open_reel(self, net):
        rows = self._selected(rq.load())
        if len(rows) != 1:
            return
        r = rows[0]
        if net == "fb" and r.get("fb_id"):
            webbrowser.open("https://www.facebook.com/reel/%s" % r["fb_id"])
        elif net == "ig" and r.get("ig_id"):
            try:
                url = mu.ig_permalink(self.cfg, r["ig_id"])
            except Exception as e:
                self.shell.log("Instagram: %s" % e)
                url = ""
            webbrowser.open(url or "https://www.instagram.com/%s/"
                            % mu.load_token().get("ig_username", ""))
        else:
            self.shell.log("Not posted on %s yet." % ("Facebook" if net == "fb" else "Instagram"))

    # -------------------------------------------------------- long videos
    def add_long(self):
        path = filedialog.askopenfilename(
            title="Long video for the Facebook Page",
            filetypes=[("Video", "*.mp4 *.mov *.m4v"), ("All files", "*.*")])
        if not path:
            return
        dlg = LongDialog(self.winfo_toplevel(), os.path.splitext(os.path.basename(path))[0])
        self.wait_window(dlg)
        if not dlg.result:
            return
        fq.add(path, **dlg.result)
        self._set_mode(MODES[1])
        self.shell.log("Facebook: added %s." % os.path.basename(path))

    def run_long(self):
        if self._busy:
            return
        if not mu.is_connected(self.cfg):
            confirm.inform(self, "Facebook", "Connect the account first.")
            return
        if not any(r.get("status") == "pending" for r in fq.load()):
            confirm.inform(self, "Facebook", "Nothing waiting for upload.")
            return
        self._start(self.up_btn, "Uploading...")
        threading.Thread(target=self._long_worker, daemon=True).start()

    def _long_worker(self):
        err = None
        try:
            done = fq.run_due(self.cfg, log=lambda m: post(self.shell.log, m),
                              on_progress=lambda f: post(self.progress.set, f))
            msgs = ["%s: %s" % d for d in done]
            if not done:
                msgs = ["Nothing fits Meta's window yet (it schedules up to ~29 days ahead)."]
            post(messagebox.showinfo, "Facebook", "\n".join(msgs))
        except Exception as e:
            err = str(e)
            errorlog.record("meta.facebook_long", e)
        post(self._finish, self.up_btn, "Upload to Facebook", err)

    def mark_ig_long(self):
        rows = self._selected(fq.load())
        for r in rows:
            fq.update(r["job_id"], {"ig_status": "done"})
        self.refresh()

    def open_long(self):
        rows = self._selected(fq.load())
        if len(rows) == 1 and rows[0].get("fb_video_id"):
            webbrowser.open("https://www.facebook.com/%s" % rows[0]["fb_video_id"])

    def remove_long(self):
        rows = self._selected(fq.load())
        if not rows or not messagebox.askyesno(
                "Remove", "Remove %d row(s)? A video already on Facebook stays there."
                          % len(rows)):
            return
        fq.remove([r["job_id"] for r in rows])
        self.refresh()

    # ------------------------------------------------------------ comum
    def _start(self, btn, text):
        self._busy = True
        btn.configure(state="disabled", text=text)

    def _finish(self, btn, text, err):
        self._busy = False
        btn.configure(state="normal", text=text)
        self.progress.set(0)
        self.refresh()
        if err:
            self.shell.log("Meta failed: %s" % err)
            messagebox.showerror("Meta", err)


class _Dialog(ctk.CTkToplevel):
    def __init__(self, parent, title, width=560):
        super().__init__(parent)
        self.title(title)
        self.configure(fg_color=T.BG_CARD)
        self.resizable(False, False)
        self.result = None
        self.grid_columnconfigure(1, weight=1)
        self.transient(parent)
        self.geometry("%dx1" % width)
        self.after(50, self._modal)

    def _modal(self):
        try:
            self.grab_set()
            self.focus_force()
        except Exception:
            pass

    def _entry(self, row, label, value="", show=None):
        ctk.CTkLabel(self, text=label, font=T.F_BODY(), text_color=T.TEXT,
                     anchor="w").grid(row=row, column=0, sticky="w", padx=T.PAD, pady=6)
        var = ctk.StringVar(value=value)
        ctk.CTkEntry(self, textvariable=var, show=show, font=T.F_BODY(),
                     height=32).grid(row=row, column=1, sticky="ew", padx=(0, T.PAD), pady=6)
        return var

    def _buttons(self, row, ok_text, ok_cmd):
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=row, column=0, columnspan=2, sticky="e", padx=T.PAD, pady=T.PAD)
        _btn(bar, "Cancel", self.destroy, 90).pack(side="left", padx=(0, 6))
        _btn(bar, ok_text, ok_cmd, 120, primary=True).pack(side="left")
        self.update_idletasks()
        self.geometry("")


class ConnectDialog(_Dialog):
    def __init__(self, parent, cfg):
        super().__init__(parent, "Connect Facebook & Instagram", width=620)
        ctk.CTkLabel(
            self, justify="left", anchor="w", wraplength=580, font=T.F_SMALL(),
            text_color=T.TEXT_MUTED,
            text="App ID and App Secret: developers.facebook.com > your app > "
                 "App settings > Basic.\nUser token: Tools > Graph API Explorer > "
                 "your app > add these permissions > Generate Access Token, choosing "
                 "the Page and the Instagram account:\n" + PERMISSIONS +
                 "\n\nThe token lasts ~1 hour; the app trades it for a Page token "
                 "that does not expire."
        ).grid(row=0, column=0, columnspan=2, sticky="ew", padx=T.PAD, pady=(T.PAD, 6))
        self.app_id = self._entry(1, "App ID", cfg.get("meta_app_id", ""))
        self.secret = self._entry(2, "App Secret", cfg.get("meta_app_secret", ""), show="•")
        self.token = self._entry(3, "User token")
        self._buttons(4, "Connect", self._ok)

    def _ok(self):
        vals = tuple(v.get().strip() for v in (self.app_id, self.secret, self.token))
        if not all(vals):
            messagebox.showwarning("Connect", "Fill in all three fields.", parent=self)
            return
        self.result = vals
        self.destroy()


class LongDialog(_Dialog):
    def __init__(self, parent, name):
        super().__init__(parent, "Long video for Facebook")
        self.title_var = self._entry(0, "Title", name)
        ctk.CTkLabel(self, text="Description", font=T.F_BODY(), text_color=T.TEXT,
                     anchor="nw").grid(row=1, column=0, sticky="nw", padx=T.PAD, pady=6)
        self.desc = ctk.CTkTextbox(self, height=140, font=T.F_BODY(), wrap="word")
        self.desc.grid(row=1, column=1, sticky="ew", padx=(0, T.PAD), pady=6)
        self.date = self._entry(2, "Date (YYYY-MM-DD)", datetime.now().strftime("%Y-%m-%d"))
        self.time = self._entry(3, "Time (HH:MM)", "19:00")
        self.ig = ctk.CTkCheckBox(self, text="Remind me to post it on Instagram (by hand)",
                                  font=T.F_SMALL(), text_color=T.TEXT)
        self.ig.select()
        self.ig.grid(row=4, column=1, sticky="w", padx=(0, T.PAD), pady=6)
        ctk.CTkLabel(self, justify="left", anchor="w", wraplength=520, font=T.F_SMALL(),
                     text_color=T.TEXT_MUTED,
                     text="Meta schedules from 15 minutes up to ~29 days ahead. Files "
                          "over the size limit are compressed to 1080p first."
                     ).grid(row=5, column=0, columnspan=2, sticky="ew", padx=T.PAD)
        self._buttons(6, "Add", self._ok)

    def _ok(self):
        title = self.title_var.get().strip()
        d, t = self.date.get().strip(), self.time.get().strip()
        if not title or not valid_date(d) or not t or not valid_time(t):
            messagebox.showwarning("Long video", "Needs a title, a YYYY-MM-DD date and "
                                                 "an HH:MM time.", parent=self)
            return
        self.result = {"title": title, "description": self.desc.get("1.0", "end").strip(),
                       "scheduled_date": d, "scheduled_time": t,
                       "instagram": bool(self.ig.get())}
        self.destroy()
