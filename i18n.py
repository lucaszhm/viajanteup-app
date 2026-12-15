# -*- coding: utf-8 -*-
"""Portuguese / English for the whole interface.

The source code is written in English. Instead of wrapping hundreds of
strings in every tab, the translation happens where text reaches the screen:

* every tkinter Label (CustomTkinter draws all its text - labels, buttons,
  switches, check boxes, segmented buttons, option menus - with one);
* window titles, menu items, Treeview headings, message boxes, file dialogs
  and entry placeholders.

`tr(text)` looks the text up in the catalog (i18n_pt.PT). Catalog keys may
be printf templates ("%d videos queued"): those become patterns, so text that
was already formatted ("3 videos queued") is still found. Text with no entry
stays in English, which is always readable, never broken.

The widgets keep the English text internally (cget("text") returns English),
so code that compares labels keeps working in both languages.

The language is chosen once, before the first widget is created
(set_language). Changing it in Settings applies on the next start.
"""
import re

LANG = "en"
_installed = False
_patterns = None            # [(regex, pt_template, n_groups)] built lazily

WEEKDAYS = {"Mon": "Seg", "Tue": "Ter", "Wed": "Qua", "Thu": "Qui",
            "Fri": "Sex", "Sat": "Sáb", "Sun": "Dom",
            "Monday": "Segunda", "Tuesday": "Terça", "Wednesday": "Quarta",
            "Thursday": "Quinta", "Friday": "Sexta", "Saturday": "Sábado",
            "Sunday": "Domingo"}
MONTHS = {"January": "janeiro", "February": "fevereiro", "March": "março",
          "April": "abril", "May": "maio", "June": "junho", "July": "julho",
          "August": "agosto", "September": "setembro", "October": "outubro",
          "November": "novembro", "December": "dezembro",
          "Jan": "jan", "Feb": "fev", "Mar": "mar", "Apr": "abr",
          "Jun": "jun", "Jul": "jul", "Aug": "ago", "Sep": "set", "Oct": "out",
          "Nov": "nov", "Dec": "dez"}
_DATE_WORD = re.compile(r"\b(%s)\b(?=[ ,.]*\d)" % "|".join(
    sorted(list(WEEKDAYS) + list(MONTHS), key=len, reverse=True)))
_PLACEHOLDER = re.compile(r"%(?:\([^)]*\))?[-+ #0]*(?:\d+|\*)?(?:\.\d+)?[sdifrxXeEgGc%]")


def system_language():
    """'pt' when Windows is in Portuguese, else 'en'."""
    try:
        import ctypes
        lang = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        return "pt" if (lang & 0x3FF) == 0x16 else "en"
    except Exception:
        import locale
        loc = (locale.getdefaultlocale()[0] or "").lower()
        return "pt" if loc.startswith("pt") else "en"


def current():
    return LANG


def set_language(code):
    """'pt' or 'en'. Installs the widget hooks on first use."""
    global LANG
    LANG = "pt" if (code or "").lower().startswith("pt") else "en"
    install()


# ---------------------------------------------------------------------------
# Lookup
# ---------------------------------------------------------------------------
def _catalog():
    try:
        from i18n_pt import PT
    except Exception:
        PT = {}
    return PT


def _build_patterns():
    pats = []
    for en, pt in _catalog().items():
        if "%" not in en or not _PLACEHOLDER.search(en.replace("%%", "")):
            continue
        parts, n, pos = [], 0, 0
        for m in _PLACEHOLDER.finditer(en):
            parts.append(re.escape(en[pos:m.start()]))
            if m.group(0) == "%%":
                parts.append("%")
            else:
                parts.append("(.+?)" if m.group(0).endswith(("s", "r")) else
                             r"([-+]?[\d.,]+)")
                n += 1
            pos = m.end()
        parts.append(re.escape(en[pos:]))
        if n == 0:
            continue
        literal = len(_PLACEHOLDER.sub("", en))
        pats.append((re.compile("^" + "".join(parts) + "$", re.S), pt, n, literal))
    # Most specific first: the template with the most fixed text wins.
    pats.sort(key=lambda p: -p[3])
    return [(rx, pt, n) for rx, pt, n, _l in pats]


def _fill(pt, groups):
    """Put the captured values into the Portuguese template, in order.
    {1}, {2}... in the template pick a group explicitly (word order)."""
    vals = [tr(g, _depth=1) for g in groups]
    if re.search(r"\{\d\}", pt):
        out = re.sub(r"\{(\d)\}", lambda m: vals[int(m.group(1)) - 1]
                     if int(m.group(1)) <= len(vals) else m.group(0), pt)
        return out.replace("%%", "%")
    it = iter(vals)

    def one(m):
        if m.group(0) == "%%":
            return "%"
        try:
            return next(it)
        except StopIteration:
            return m.group(0)
    return _PLACEHOLDER.sub(one, pt)


def tr(text, _depth=0):
    """Text in the current language (English if there is no translation)."""
    global _patterns
    if LANG == "en" or not isinstance(text, str) or not text.strip():
        return text
    cat = _catalog()
    hit = cat.get(text)
    if hit is not None:
        return hit
    # Same text with different spacing around it ("  Ready." / "Ready.  ").
    core = text.strip()
    if core != text and core in cat:
        lead = text[:len(text) - len(text.lstrip())]
        trail = text[len(text.rstrip()):]
        return lead + cat[core] + trail
    if _depth < 2:
        if _patterns is None:
            _patterns = _build_patterns()
        for rx, pt, _n in _patterns:
            m = rx.match(text)
            if m:
                return _fill(pt, m.groups())
    if _DATE_WORD.search(text):
        return _DATE_WORD.sub(lambda m: WEEKDAYS.get(m.group(1)) or
                              MONTHS.get(m.group(1), m.group(1)), text)
    return text


def plural(n, one, many):
    return one if n == 1 else many


# ---------------------------------------------------------------------------
# Hooks
# ---------------------------------------------------------------------------
def _tr_kw(kw, *keys):
    for k in keys:
        v = kw.get(k)
        if isinstance(v, str):
            kw[k] = tr(v)
    return kw


def install():
    """Patch tkinter so that text reaching the screen goes through tr()."""
    global _installed
    if _installed:
        return
    _installed = True
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    # Labels: everything CustomTkinter writes ends up in one.
    _lab_init = tk.Label.__init__
    _lab_conf = tk.Label.configure

    def lab_init(self, master=None, cnf=None, **kw):
        if cnf:
            cnf = _tr_kw(dict(cnf), "text")
        _lab_init(self, master, cnf or {}, **_tr_kw(kw, "text"))

    def lab_conf(self, cnf=None, **kw):
        if isinstance(cnf, dict):
            cnf = _tr_kw(dict(cnf), "text")
        return _lab_conf(self, cnf, **_tr_kw(kw, "text"))
    tk.Label.__init__ = lab_init
    tk.Label.configure = tk.Label.config = lab_conf

    # Window titles.
    _title = tk.Wm.wm_title

    def wm_title(self, string=None):
        return _title(self, tr(string) if isinstance(string, str) else string)
    tk.Wm.wm_title = tk.Wm.title = wm_title

    # Menus (right-click menus, the "+ Add Short" menu, option menus).
    for name in ("add_command", "add_cascade", "add_checkbutton",
                 "add_radiobutton"):
        orig = getattr(tk.Menu, name)

        def menu_add(self, cnf=None, _orig=orig, **kw):
            lab = kw.get("label")
            if isinstance(lab, str):
                pad = len(lab) - len(lab.rstrip())
                kw["label"] = tr(lab.rstrip()) + " " * pad
            return _orig(self, cnf or {}, **kw)
        setattr(tk.Menu, name, menu_add)
    _entryconf = tk.Menu.entryconfigure

    def menu_entryconf(self, index, cnf=None, **kw):
        return _entryconf(self, index, cnf, **_tr_kw(kw, "label"))
    tk.Menu.entryconfigure = tk.Menu.entryconfig = menu_entryconf

    # Canvas text (the calendar draws its weekday header on a canvas).
    _ctext = tk.Canvas.create_text

    def create_text(self, *args, **kw):
        return _ctext(self, *args, **_tr_kw(kw, "text"))
    tk.Canvas.create_text = create_text

    # Table headings.
    _heading = ttk.Treeview.heading

    def heading(self, column, option=None, **kw):
        return _heading(self, column, option, **_tr_kw(kw, "text"))
    ttk.Treeview.heading = heading

    # Message boxes and file dialogs.
    def wrap_box(fn):
        def box(title=None, message=None, **kw):
            return fn(tr(title) if isinstance(title, str) else title,
                      tr(message) if isinstance(message, str) else message, **kw)
        return box
    for name in ("showinfo", "showwarning", "showerror", "askyesno",
                 "askokcancel", "askyesnocancel", "askretrycancel",
                 "askquestion"):
        setattr(messagebox, name, wrap_box(getattr(messagebox, name)))

    def wrap_dialog(fn):
        def dlg(*a, **kw):
            _tr_kw(kw, "title")
            if "filetypes" in kw:
                kw["filetypes"] = [(tr(a_), b) for a_, b in kw["filetypes"]]
            return fn(*a, **kw)
        return dlg
    for name in ("askopenfilename", "askopenfilenames", "asksaveasfilename",
                 "askdirectory"):
        setattr(filedialog, name, wrap_dialog(getattr(filedialog, name)))

    # Entry placeholders (CustomTkinter keeps them apart from the text).
    try:
        import customtkinter as ctk
        _e_init = ctk.CTkEntry.__init__
        _e_conf = ctk.CTkEntry.configure

        def e_init(self, *a, **kw):
            _e_init(self, *a, **_tr_kw(kw, "placeholder_text"))

        def e_conf(self, require_redraw=False, **kw):
            return _e_conf(self, require_redraw, **_tr_kw(kw, "placeholder_text"))
        ctk.CTkEntry.__init__ = e_init
        ctk.CTkEntry.configure = e_conf

        # CTkInputDialog: title and the prompt text.
        _d_init = ctk.CTkInputDialog.__init__

        def d_init(self, *a, **kw):
            _d_init(self, *a, **_tr_kw(kw, "title", "text"))
        ctk.CTkInputDialog.__init__ = d_init
    except Exception:
        pass
