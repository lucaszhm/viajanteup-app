# -*- coding: utf-8 -*-
"""App keys: the identity of the ViajanteUp app on TikTok.

These are NOT anyone's account tokens. They identify the program on the login
screen ("ViajanteUp wants to access your account"); each user still signs in
with their own account, and their tokens stay in %APPDATA%\\ViajanteUp.

Where a key comes from, first match wins:
  1. Settings › Accounts & Keys › developer keys (advanced users with their
     own developer app),
  2. app_keys.json next to the executable, added at build time and never
     committed to git (see app_keys.example.json).

The Google key works the same way: client_secret.json in %APPDATA%\\ViajanteUp
wins over the one shipped next to the executable (upload_short.client_secret_path).
"""
import json
import os

from appdata import APP_DIR

KEYS_FILE = os.path.join(APP_DIR, "app_keys.json")

# The redirect registered in the TikTok developer portal. TikTok accepts a
# loopback host with a wildcard port for desktop apps, so the app can listen
# on any free port.
DEFAULT_TIKTOK_REDIRECT = "http://127.0.0.1:*/callback/"

NAMES = ("tiktok_client_key", "tiktok_client_secret", "tiktok_redirect_uri")

_cache = None


def bundled():
    """Keys shipped with the build ({} when running from source without one)."""
    global _cache
    if _cache is None:
        try:
            with open(KEYS_FILE, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            _cache = {k: str(v).strip() for k, v in data.items()
                      if k in NAMES and str(v).strip()}
        except (OSError, ValueError):
            _cache = {}
    return _cache


def get(cfg, name):
    """The user's own key when they set one, else the bundled one."""
    own = str((cfg or {}).get(name) or "").strip()
    if own:
        return own
    value = bundled().get(name, "")
    if not value and name == "tiktok_redirect_uri":
        return DEFAULT_TIKTOK_REDIRECT
    return value


def source(cfg, name):
    """'own', 'bundled' or '' - for the Settings screen."""
    if str((cfg or {}).get(name) or "").strip():
        return "own"
    return "bundled" if bundled().get(name) else ""
