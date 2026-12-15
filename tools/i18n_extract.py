# -*- coding: utf-8 -*-
"""List the user-facing strings in the UI and which ones lack a translation.

    py -3 tools/i18n_extract.py            -> missing strings (JSON on stdout)
    py -3 tools/i18n_extract.py --all      -> every candidate string

f-strings become templates with %s in place of each expression, the same
form i18n.py matches against. Docstrings, dict keys like "lead_minutes",
colours, date formats and paths are skipped.
"""
import ast
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FILES = ["token_health.py"]
FILES += ["ui/" + f for f in sorted(os.listdir(os.path.join(ROOT, "ui")))
          if f.endswith(".py")]
# Core modules: only strings that reach the screen (errors, statuses) matter,
# and those are mostly sentences. Keep the same filter.

SKIP_RE = re.compile(r"^(#[0-9a-fA-F]{3,8}|%[YmdHMSaAbB].*|[a-z0-9_.\-/\\:]+|"
                     r"<[^>]+>|https?://\S+|[A-Z_]{2,}[A-Z0-9_]*)$")


def template(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        out = []
        for v in node.values:
            if isinstance(v, ast.Constant):
                out.append(str(v.value).replace("%", "%%"))
            else:
                out.append("%s")
        return "".join(out)
    return None


def candidates(path):
    src = open(path, encoding="utf-8").read()
    tree = ast.parse(src)
    docs = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef,
                          ast.AsyncFunctionDef)) and n.body:
            first = n.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                docs.add(id(first.value))
    skip_children = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.JoinedStr):
            for v in n.values:
                skip_children.add(id(v))
        # subscripts and .get("key") are data keys
        if isinstance(n, ast.Subscript):
            skip_children.add(id(n.slice))
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and n.func.attr in ("get", "pop", "setdefault", "startswith",
                                    "endswith", "split", "join", "strftime",
                                    "strptime", "bind", "after", "font",
                                    "replace", "encode", "decode", "index")):
            for a in n.args:
                skip_children.add(id(a))
        if isinstance(n, ast.Compare):
            for c in [n.left] + list(n.comparators):
                skip_children.add(id(c))
        if isinstance(n, ast.keyword) and n.arg in (
                "font", "fg_color", "text_color", "anchor", "sticky", "side",
                "fill", "state", "kind", "show", "justify", "orient", "cursor",
                "compound", "selectmode", "relief", "mode", "role", "tags",
                "encoding", "newline", "iid", "image", "variable", "key"):
            skip_children.add(id(n.value))
    for n in ast.walk(tree):
        if id(n) in docs or id(n) in skip_children:
            continue
        t = template(n)
        if t is None:
            continue
        s = t.strip()
        if not s or not re.search(r"[A-Za-z]", s):
            continue
        if SKIP_RE.match(s):
            continue
        if " " not in s and not s[0].isupper():
            continue
        yield t, getattr(n, "lineno", 0)


def main():
    import i18n_pt
    seen = {}
    for rel in FILES:
        p = os.path.join(ROOT, rel)
        if not os.path.exists(p):
            continue
        for t, line in candidates(p):
            seen.setdefault(t, "%s:%d" % (rel, line))
    if "--all" in sys.argv:
        out = seen
    else:
        out = {k: v for k, v in seen.items() if k not in i18n_pt.PT}
    json.dump(out, sys.stdout, ensure_ascii=False, indent=0)
    sys.stderr.write("\n%d strings, %d missing\n"
                     % (len(seen), sum(1 for k in seen if k not in i18n_pt.PT)))


if __name__ == "__main__":
    main()
