# -*- coding: utf-8 -*-
"""Where ViajanteUp keeps things.

Two folders, never mixed:

* APP_DIR  - the program itself: the .exe (or the source), bin\\ (ffmpeg,
  ffprobe, cloudflared) and assets\\ (platform logos). Read-only in practice;
  it may live in Program Files.
* DATA_DIR - everything that belongs to the person using it: config.json,
  account tokens, the queue files (CSV), logs and caches. On Windows this is
  %APPDATA%\\ViajanteUp. Nothing personal ever lives next to the program, so
  the program folder can be shared, zipped or reinstalled safely.

The video folders (queue and posted) are chosen by the user in the app and
saved in config.json as absolute paths. Defaults live under
%USERPROFILE%\\Videos\\ViajanteUp.

For tests, VIAJANTEUP_DATA overrides DATA_DIR (a throwaway profile).
"""
import os
import sys

APP_NAME = "ViajanteUp"

if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(sys.executable)
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))


def _data_dir():
    override = os.environ.get("VIAJANTEUP_DATA", "").strip()
    if override:
        return os.path.abspath(override)
    base = os.environ.get("APPDATA") or os.path.join(
        os.path.expanduser("~"), "AppData", "Roaming")
    return os.path.join(base, APP_NAME)


DATA_DIR = _data_dir()
os.makedirs(DATA_DIR, exist_ok=True)

BIN_DIR = os.path.join(APP_DIR, "bin")
ASSETS_DIR = os.path.join(APP_DIR, "assets")
LOG_DIR = os.path.join(DATA_DIR, "logs")
CACHE_DIR = os.path.join(DATA_DIR, "cache")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")


def default_video_root():
    """%USERPROFILE%\\Videos\\ViajanteUp (the user can change it in the app)."""
    return os.path.join(os.path.expanduser("~"), "Videos", APP_NAME)


def default_queue_dir():
    return os.path.join(default_video_root(), "queue")


def default_posted_dir():
    return os.path.join(default_video_root(), "posted")


def data_path(*parts):
    return os.path.join(DATA_DIR, *parts)


def bin_path(name):
    """Full path of a bundled tool (ffmpeg.exe...), or None if missing."""
    p = os.path.join(BIN_DIR, name)
    return p if os.path.isfile(p) else None
