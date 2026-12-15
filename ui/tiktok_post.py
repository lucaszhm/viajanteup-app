# -*- coding: utf-8 -*-
"""TikTok post dialog - built to pass the Content Posting API audit.

Every element here is a published audit requirement, not a design choice:

  * the creator's nickname is shown, so you know which account receives it
  * the privacy picker has NO default - TikTok rejects apps that pre-select
  * comment / duet / stitch start OFF, and are greyed out when the account
    itself has them disabled
  * the commercial-disclosure toggle forces a choice between Your Brand and
    Branded Content, and the Post button stays disabled until one is picked
  * the consent sentence is TikTok's exact wording and changes when branded
    content is on
  * the content preview and the "takes a few minutes" notice are required
  * a video longer than the account's max_video_post_duration_sec is blocked
  * the policies named in the consent sentence open from links

Changing any of this without re-reading the guidelines is how an audit fails.
"""
import os
import webbrowser
from tkinter import messagebox

import customtkinter as ctk

import tiktok_upload as tt
from . import theme as T


class TikTokPostDialog(ctk.CTkToplevel):
    """Collects post_info for one video. `result` is a dict or None."""

    def __init__(self, parent, info_creator, row, caption=""):
        super().__init__(parent)
        self.title("Post to TikTok")
        self.configure(fg_color=T.BG_APP)
        self.result = None
        self.info = info_creator
        self.row = row
        self.transient(parent)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.after(120, self._modal)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.grid(row=0, column=0, sticky="nsew", padx=T.PAD, pady=(T.PAD, 0))
        body.grid_columnconfigure(0, weight=1)

        self._account(body, 0)
        self._preview(body, 1)
        self._caption(body, 2, caption)
        self._privacy(body, 3)
        self._interactions(body, 4)
        self._commercial(body, 5)
        self._consent(body, 6)

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=1, column=0, sticky="ew", padx=T.PAD + 4, pady=T.PAD)
        ctk.CTkLabel(bar, text="Processing can take a few minutes before the "
                               "video shows up on TikTok.",
                     font=T.F_SMALL(), text_color=T.TEXT_MUTED).pack(side="left")
        self.post_btn = ctk.CTkButton(bar, text="Post", command=self._ok,
                                      width=130, corner_radius=T.RADIUS,
                                      font=T.font(13, "bold"),
                                      fg_color=T.ACCENT, hover_color=T.ACCENT_HOV)
        self.post_btn.pack(side="right")
        ctk.CTkButton(bar, text="Cancel", command=self.destroy, width=110,
                      corner_radius=T.RADIUS, font=T.F_BODY(),
                      fg_color="transparent", border_width=1,
                      border_color=T.BORDER, text_color=T.TEXT,
                      hover_color=T.BG_HOVER).pack(side="right", padx=(0, 8))

        self._revalidate()
        self.update_idletasks()
        # CTk scales geometry by the Windows display scale; the screen height
        # is in real pixels. Divide, or at 150% the Post button falls off.
        try:
            scale = ctk.ScalingTracker.get_window_scaling(self)
        except Exception:
            scale = 1.0
        w, h = 680, min(820, int((parent.winfo_screenheight() - 120) / scale))
        px, py = parent.winfo_rootx(), parent.winfo_rooty()
        pw = parent.winfo_width()
        self.geometry("%dx%d+%d+%d" % (w, h, px + (pw - w) // 2, max(py - 30, 20)))

    def _modal(self):
        try:
            self.grab_set()
        except Exception:
            pass

    def _card(self, parent, row, title):
        c = ctk.CTkFrame(parent, fg_color=T.BG_CARD, corner_radius=T.RADIUS,
                         border_width=1, border_color=T.BORDER)
        c.grid(row=row, column=0, sticky="ew", pady=(0, T.GAP))
        c.grid_columnconfigure(0, weight=1)
        if title:
            ctk.CTkLabel(c, text=title, font=T.F_SECTION(), text_color=T.TEXT,
                         anchor="w").grid(row=0, column=0, sticky="w",
                                          padx=T.PAD, pady=(T.PAD, 8))
        return c

    # --- required: which account receives this -----------------------------
    def _account(self, parent, row):
        c = self._card(parent, row, None)
        nick = self.info.get("creator_nickname") or "(unknown)"
        user = self.info.get("creator_username") or ""
        inner = ctk.CTkFrame(c, fg_color="transparent")
        inner.grid(row=0, column=0, sticky="ew", padx=T.PAD, pady=T.PAD)
        ctk.CTkLabel(inner, text="Posting to", font=T.F_SMALL(),
                     text_color=T.TEXT_MUTED, anchor="w").pack(anchor="w")
        ctk.CTkLabel(inner, text="%s%s" % (nick, "  @%s" % user if user else ""),
                     font=T.F_SECTION(), text_color=T.TEXT,
                     anchor="w").pack(anchor="w")

    # --- required: content preview -----------------------------------------
    def _preview(self, parent, row):
        c = self._card(parent, row, "Video")
        path = self.row.get("source_path", "")
        try:
            size = "%.1f MB" % (os.path.getsize(path) / 1048576.0)
        except OSError:
            size = "file not found"
        ctk.CTkLabel(c, text=os.path.basename(path), font=T.F_BODY(),
                     text_color=T.TEXT, anchor="w").grid(
            row=1, column=0, sticky="w", padx=T.PAD)
        self.seconds = None
        try:
            import meta_upload
            self.seconds = meta_upload.video_seconds(path)
        except Exception:
            pass
        limit = self.info.get("max_video_post_duration_sec")
        self.too_long = bool(self.seconds and limit and self.seconds > float(limit))
        meta = size
        if self.seconds:
            meta += " · %d:%02d" % (int(self.seconds) // 60, int(self.seconds) % 60)
        ctk.CTkLabel(c, text=meta, font=T.F_SMALL(), text_color=T.TEXT_MUTED,
                     anchor="w").grid(row=2, column=0, sticky="w", padx=T.PAD)
        if self.too_long:
            ctk.CTkLabel(c, text="This account can post videos up to %d seconds."
                         % int(limit), font=T.F_SMALL(), text_color=T.ERROR,
                         anchor="w").grid(row=4, column=0, sticky="w",
                                          padx=T.PAD, pady=(0, T.PAD))
        ctk.CTkButton(c, text="Play", command=self._play, width=90, height=30,
                      corner_radius=T.RADIUS, font=T.F_SMALL(),
                      fg_color="transparent", border_width=1,
                      border_color=T.BORDER, text_color=T.TEXT,
                      hover_color=T.BG_HOVER).grid(row=3, column=0, sticky="w",
                                                   padx=T.PAD, pady=(8, T.PAD))

    def _play(self):
        path = self.row.get("source_path", "")
        if not os.path.exists(path):
            messagebox.showwarning("Play", "File not found.", parent=self)
            return
        try:
            os.startfile(path)
        except Exception as e:
            messagebox.showerror("Play", str(e), parent=self)

    # --- caption ------------------------------------------------------------
    def _caption(self, parent, row, caption):
        c = self._card(parent, row, "Caption")
        self.caption = ctk.CTkTextbox(c, height=120, corner_radius=T.RADIUS,
                                      font=T.F_BODY(), border_width=1,
                                      border_color=T.BORDER, fg_color=T.BG_APP)
        self.caption.grid(row=1, column=0, sticky="ew", padx=T.PAD)
        self.caption.insert("1.0", caption or "")
        self.cap_count = ctk.CTkLabel(c, text="", font=T.F_SMALL(),
                                      text_color=T.TEXT_MUTED, anchor="e")
        self.cap_count.grid(row=2, column=0, sticky="e", padx=T.PAD,
                            pady=(4, T.PAD))
        self.caption.bind("<KeyRelease>", lambda _e: self._revalidate())

    # --- required: privacy, a dropdown with NO default -----------------------
    PICK = "Select who can watch"

    def _privacy(self, parent, row):
        c = self._card(parent, row, "Who can watch this video")
        self.privacy = ctk.StringVar(value="")        # <- deliberately empty
        self._label_to_opt = {}
        self.privacy_menu = ctk.CTkOptionMenu(
            c, values=[], command=self._pick_privacy, width=280, height=34,
            corner_radius=T.RADIUS, font=T.F_BODY(), fg_color=T.BG_APP,
            text_color=T.TEXT, button_color=T.BORDER,
            button_hover_color=T.BG_HOVER, dropdown_font=T.F_BODY())
        self.privacy_menu.grid(row=1, column=0, sticky="w", padx=T.PAD)
        self.privacy_menu.set(self.PICK)
        # TikTok: branded content cannot be private, so "Only me" leaves the
        # list while Branded content is ticked, with this reason shown.
        self.private_note = ctk.CTkLabel(
            c, text="Branded content visibility cannot be set to private.",
            font=T.F_SMALL(), text_color=T.TEXT_MUTED, anchor="w")
        self.private_note.grid(row=2, column=0, sticky="w", padx=T.PAD,
                               pady=(4, 0))
        self.private_note.grid_remove()
        ctk.CTkLabel(c, text="", height=6).grid(row=3, column=0)
        self._fill_privacy(branded=False)

    def _fill_privacy(self, branded):
        from i18n import tr
        opts = [o for o in (self.info.get("privacy_level_options") or [])
                if not (branded and o == "SELF_ONLY")]
        self._label_to_opt = {tr(tt.PRIVACY_LABELS_TT.get(o, o)): o for o in opts}
        self.privacy_menu.configure(values=list(self._label_to_opt))
        if self.privacy.get() and self.privacy.get() not in opts:
            self.privacy.set("")
        if not self.privacy.get():
            self.privacy_menu.set(tr(self.PICK))

    def _pick_privacy(self, label):
        self.privacy.set(self._label_to_opt.get(label, ""))
        self._revalidate()

    # --- required: interactions off, greyed out when the account disables ---
    def _interactions(self, parent, row):
        c = self._card(parent, row, "Allow viewers to")
        self.allow = {}
        specs = (("comment", "Comment", "comment_disabled"),
                 ("duet", "Duet", "duet_disabled"),
                 ("stitch", "Stitch", "stitch_disabled"))
        for i, (key, label, flag) in enumerate(specs):
            var = ctk.BooleanVar(value=False)         # <- off by default
            blocked = bool(self.info.get(flag))
            cb = ctk.CTkCheckBox(
                c, text=label + ("  (disabled on your account)" if blocked else ""),
                variable=var, font=T.F_BODY(),
                text_color=T.TEXT_MUTED if blocked else T.TEXT,
                fg_color=T.ACCENT, hover_color=T.ACCENT_HOV, corner_radius=4)
            cb.grid(row=1 + i, column=0, sticky="w", padx=T.PAD + 4, pady=5)
            if blocked:
                cb.configure(state="disabled")
            self.allow[key] = var
        ctk.CTkLabel(c, text="", height=4).grid(row=1 + len(specs), column=0)

    # --- required: commercial content disclosure ---------------------------
    def _commercial(self, parent, row):
        c = self._card(parent, row, "Disclose video content")
        self.commercial = ctk.BooleanVar(value=False)
        ctk.CTkSwitch(c, text="This video promotes a brand, product or service",
                      variable=self.commercial, command=self._toggle_commercial,
                      font=T.F_BODY(), text_color=T.TEXT,
                      progress_color=T.ACCENT, button_color="#ffffff").grid(
            row=1, column=0, sticky="w", padx=T.PAD, pady=(0, 6))

        self.brand_box = ctk.CTkFrame(c, fg_color="transparent")
        self.brand_box.grid(row=2, column=0, sticky="ew", padx=T.PAD + 4)
        self.your_brand = ctk.BooleanVar(value=False)
        self.branded = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(self.brand_box, text="Your brand", variable=self.your_brand,
                        command=self._revalidate, font=T.F_BODY(),
                        text_color=T.TEXT, fg_color=T.ACCENT,
                        hover_color=T.ACCENT_HOV, corner_radius=4).pack(
            anchor="w", pady=4)
        ctk.CTkCheckBox(self.brand_box, text="Branded content", variable=self.branded,
                        command=self._revalidate, font=T.F_BODY(),
                        text_color=T.TEXT, fg_color=T.ACCENT,
                        hover_color=T.ACCENT_HOV, corner_radius=4).pack(
            anchor="w", pady=(10, 4))
        self.brand_note = ctk.CTkLabel(
            self.brand_box, text="", font=T.F_SMALL(),
            text_color=T.TEXT_MUTED, anchor="w", justify="left",
            wraplength=540)
        self.brand_note.pack(anchor="w", pady=(6, 0))
        self.brand_box.grid_remove()
        ctk.CTkLabel(c, text="", height=6).grid(row=3, column=0)

    def _toggle_commercial(self):
        if self.commercial.get():
            self.brand_box.grid()
        else:
            self.brand_box.grid_remove()
            self.your_brand.set(False)
            self.branded.set(False)
        self._revalidate()

    # --- required: consent sentence ----------------------------------------
    def _consent(self, parent, row):
        c = self._card(parent, row, None)
        self.consent = ctk.CTkLabel(c, text=tt.consent_text(), font=T.F_SMALL(),
                                    text_color=T.TEXT_MUTED, anchor="w",
                                    wraplength=580, justify="left")
        self.consent.grid(row=0, column=0, sticky="w", padx=T.PAD,
                          pady=(T.PAD, 4))
        links = ctk.CTkFrame(c, fg_color="transparent")
        links.grid(row=1, column=0, sticky="w", padx=T.PAD - 4, pady=(0, T.PAD))
        self._link(links, "Music Usage Confirmation", tt.MUSIC_POLICY_URL).pack(
            side="left")
        self.bc_link = self._link(links, "Branded Content Policy",
                                  tt.BRANDED_POLICY_URL)

    def _link(self, parent, text, url):
        return ctk.CTkButton(parent, text=text, width=10, height=24,
                             fg_color="transparent", hover_color=T.BG_HOVER,
                             text_color=T.ACCENT, font=T.F_SMALL(),
                             command=lambda: webbrowser.open(url))

    # --- validation ---------------------------------------------------------
    def _revalidate(self):
        text = self.caption.get("1.0", "end").strip()
        n = len(text)
        over = n > 2200
        self.cap_count.configure(text="%d/2200" % n,
                                 text_color=T.ERROR if over else T.TEXT_MUTED)
        self.consent.configure(
            text=tt.consent_text(self.your_brand.get(), self.branded.get()))
        if self.branded.get():
            self.bc_link.pack(side="left", padx=(6, 0))
        else:
            self.bc_link.pack_forget()

        self._fill_privacy(branded=self.branded.get())
        if self.branded.get():
            self.private_note.grid()
        else:
            self.private_note.grid_remove()
        if self.branded.get():
            self.brand_note.configure(text=tt.BRANDED_NOTE, text_color=T.TEXT_MUTED)
        elif self.your_brand.get():
            self.brand_note.configure(text=tt.YOUR_BRAND_NOTE, text_color=T.TEXT_MUTED)
        else:
            self.brand_note.configure(text=tt.COMMERCIAL_HINT, text_color=T.WARN)

        problems = []
        if not self.privacy.get():
            problems.append("pick who can watch")
        if over:
            problems.append("caption too long")
        if self.too_long:
            problems.append("video is longer than this account allows")
        if self.commercial.get() and not (self.your_brand.get()
                                          or self.branded.get()):
            problems.append("pick Your brand and/or Branded content")
        if self.branded.get() and self.privacy.get() == "SELF_ONLY":
            problems.append("branded content cannot be private")
        if problems:
            self.post_btn.configure(state="disabled", fg_color=T.BORDER,
                                    text_color_disabled=T.TEXT_MUTED)
        else:
            self.post_btn.configure(state="normal", fg_color=T.ACCENT)
        return problems

    def _ok(self):
        problems = self._revalidate()
        if problems:
            messagebox.showwarning("Not ready", "\n".join("- " + p for p in problems),
                                   parent=self)
            return
        info = tt.build_post_info(
            self.caption.get("1.0", "end").strip(),
            self.privacy.get(),
            disable_comment=not self.allow["comment"].get(),
            disable_duet=not self.allow["duet"].get(),
            disable_stitch=not self.allow["stitch"].get(),
            your_brand=self.your_brand.get(),
            branded_content=self.branded.get())
        try:
            tt.validate_post_info(info, self.info, self.commercial.get(),
                                  self.your_brand.get(), self.branded.get())
        except tt.TikTokError as e:
            messagebox.showwarning("Not allowed", str(e), parent=self)
            return
        self.result = {"post_info": info,
                       "commercial": self.commercial.get(),
                       "your_brand": self.your_brand.get(),
                       "branded_content": self.branded.get()}
        self.destroy()
