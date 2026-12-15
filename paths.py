# -*- coding: utf-8 -*-
"""Bundled tools and temporary folders.

ffmpeg/ffprobe/cloudflared ship in bin\\ next to the program (appdata.BIN_DIR),
so the app never depends on whatever ffmpeg happens to be on the PATH.
Temporary files (re-encoded copies for Facebook/Instagram) go to
%APPDATA%\\ViajanteUp\\temp\\<name> and are deleted after use.
"""
import os
import shutil

import appdata
from appdata import DATA_DIR as BASE_DIR, BIN_DIR  # noqa: F401  (re-exported)


def ffmpeg_dir():
    """Folder that holds ffmpeg.exe/ffprobe.exe, or None if they are missing."""
    exe = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    return BIN_DIR if os.path.exists(os.path.join(BIN_DIR, exe)) else None


def ffmpeg_exe():
    d = ffmpeg_dir()
    return os.path.join(d, "ffmpeg.exe" if os.name == "nt" else "ffmpeg") if d else None


def have_ffmpeg():
    return ffmpeg_dir() is not None


def temp_dir(cfg=None, name="downloads", create=True):
    """(path, origin) of a scratch folder. origin is always 'data'."""
    path = appdata.data_path("temp", name)
    if create:
        try:
            os.makedirs(path, exist_ok=True)
        except OSError:
            pass
    return path, "data"


def free_gb(path):
    try:
        return shutil.disk_usage(path).free / (1024 ** 3)
    except OSError:
        return 0.0


def cleanup(path, keep=()):
    """Empty a scratch folder. Returns (files, GB freed)."""
    keep = {os.path.abspath(k) for k in keep}
    files = freed = 0
    if not os.path.isdir(path):
        return 0, 0.0
    for name in os.listdir(path):
        full = os.path.join(path, name)
        if os.path.abspath(full) in keep:
            continue
        try:
            if os.path.isfile(full):
                freed += os.path.getsize(full)
                os.remove(full)
                files += 1
            elif os.path.isdir(full):
                for root, _d, fs in os.walk(full):
                    for f in fs:
                        try:
                            freed += os.path.getsize(os.path.join(root, f))
                            files += 1
                        except OSError:
                            pass
                shutil.rmtree(full, ignore_errors=True)
        except OSError:
            pass
    return files, freed / (1024 ** 3)
