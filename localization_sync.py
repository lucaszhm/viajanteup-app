# -*- coding: utf-8 -*-
"""Keep localized titles in sync with the original title.

An automated translator writes en/es localizations for this channel, but it
snapshots the title ONCE around publish time and never re-runs. Editing the
Portuguese title afterwards leaves the stored translation frozen on the old
text - which is how seven long-form videos ended up publicly titled with their
raw export filenames ("8 Cenote", "4 Delft trip", "21 we went up the tower").

This module re-checks recently published videos and repairs anything that has
drifted, so a title fixed in Studio propagates to every language within a day.
Called once per day from upload_short.main(); also exposed as
`ViajanteUp.exe --sync-localizations`.
"""
import json
import os
import re
from datetime import datetime, timedelta, timezone

from googleapiclient.errors import HttpError

import ai

# Emoji / symbols / variation selectors - stripped before comparing lengths so
# a flag pair does not skew the ratio.
_EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF"
    "️‍←-⇿⬀-⯿]+")


def strip_emoji(s):
    return _EMOJI.sub("", s or "").strip()


def suspicion(orig, loc_title, sibling_titles=()):
    """Reasons `loc_title` looks like a stale translation of `orig`. [] == fine."""
    reasons = []
    o, l = strip_emoji(orig), strip_emoji(loc_title)
    if not o or not l:
        return reasons
    # 1. Leading export-order number the source title does not have.
    if re.match(r"^\d+[\s._-]", l) and not re.match(r"^\d+[\s._-]", o):
        reasons.append("starts with an export-order number")
    # 2. Drastically shorter than the source - translations stay within ~2x.
    if len(l) / max(len(o), 1) < 0.55:
        reasons.append("much shorter than the original (%d vs %d chars)"
                       % (len(l), len(o)))
    # 3. Byte-identical to another language's title: not a real translation.
    if any(l == strip_emoji(t) for t in sibling_titles):
        reasons.append("identical to another language's title")
    return reasons


def recent_uploads(youtube, days):
    """Video resources published within the last `days` days."""
    ch = youtube.channels().list(part="contentDetails", mine=True).execute()
    pl = ch["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    ids, tok, stop = [], None, False
    while not stop:
        r = youtube.playlistItems().list(part="contentDetails", playlistId=pl,
                                         maxResults=50, pageToken=tok).execute()
        for it in r["items"]:
            d = it["contentDetails"]
            if d.get("videoPublishedAt", "") < cutoff:
                stop = True          # uploads playlist is newest-first
                continue
            ids.append(d["videoId"])
        tok = r.get("nextPageToken")
        if not tok:
            break
    out = []
    for i in range(0, len(ids), 50):
        out += youtube.videos().list(
            part="snippet,localizations",
            id=",".join(ids[i:i + 50])).execute()["items"]
    return out


def plan_video(v, langs, source, fill_missing):
    """-> (new_default_language, langs_needing_translation, [change labels])"""
    snip = v["snippet"]
    loc = v.get("localizations") or {}
    default = snip.get("defaultLanguage")
    orig = snip["title"]
    changes, need = [], []

    # Normalize the source-language tag (pt-PT -> pt-BR). Only ever within the
    # same base language, so a genuinely foreign video is never retagged.
    if (default and default != source
            and default.split("-")[0] == source.split("-")[0]):
        changes.append("defaultLanguage %s->%s" % (default, source))
        default = source

    for lang in langs:
        if lang not in loc:
            if fill_missing:
                need.append(lang)
                changes.append("%s missing" % lang)
            continue
        sibs = [b.get("title", "") for k, b in loc.items()
                if k != lang and k != source]
        why = suspicion(orig, loc[lang].get("title", ""), sibs)
        if why:
            need.append(lang)
            changes.append("%s stale (%s)" % (lang, why[0]))
    return default, need, changes


def sync(cfg, youtube, days=None, dry_run=False, log=print):
    """Repair stale / missing localized titles on recent videos.

    Returns (checked, fixed). Only writes when a video actually needs a change.
    """
    days = int(days or cfg.get("localization_lookback_days", 21))
    langs = cfg.get("localization_languages") or ["en-US", "es-US"]
    source = cfg.get("localization_source_language", "pt-BR")
    fill = bool(cfg.get("localization_fill_missing", True))

    vids = recent_uploads(youtube, days)
    fixed = 0
    for v in vids:
        snip = v["snippet"]
        loc = dict(v.get("localizations") or {})
        orig = snip["title"]
        old_default = snip.get("defaultLanguage")
        default, need, changes = plan_video(v, langs, source, fill)
        if not changes:
            continue

        # Keep the original-language row keyed to match defaultLanguage.
        if default != old_default and old_default in loc and default not in loc:
            loc[default] = loc.pop(old_default)

        retagged = default != old_default
        translated = False
        if need:
            try:
                tr = ai.translate_metadata(orig, snip["description"], need, cfg)
            except Exception as e:
                log("(localization: AI failed for %s: %s)" % (v["id"], e))
                tr = {}
            for lang, body in tr.items():
                # An existing description is fine - only titles go stale - so
                # keep it and replace just the title.
                old_desc = loc.get(lang, {}).get("description", "")
                loc[lang] = {"title": body["title"],
                             "description": old_desc or body["description"]}
                translated = True

        # The AI can fail after plan_video already flagged the video. Without
        # this guard we'd spend a 50-unit update writing back what we read.
        if not (retagged or translated):
            log("(localization: nothing applied for %s - skipping update)" % v["id"])
            continue

        log("localization fix %s (%s): %s"
            % (v["id"], orig[:40], ", ".join(changes)))
        if dry_run:
            fixed += 1
            continue
        try:
            youtube.videos().update(part="snippet,localizations", body={
                "id": v["id"],
                "snippet": {"title": orig, "description": snip["description"],
                            "categoryId": snip["categoryId"],
                            "tags": snip.get("tags", []),
                            "defaultLanguage": default},
                "localizations": loc}).execute()
            fixed += 1
        except HttpError as e:
            log("(localization: update failed for %s: %s)" % (v["id"], e))
    return (len(vids), fixed)


def maybe_sync(cfg, youtube_factory, state_path, log=print, notify=None):
    """Run `sync` at most once per calendar day. Best-effort, never raises."""
    if not cfg.get("localization_sync_enabled", True):
        return
    today = datetime.now().strftime("%Y-%m-%d")
    state = {}
    if os.path.exists(state_path):
        try:
            with open(state_path, "r", encoding="utf-8") as f:
                state = json.load(f)
        except Exception:
            state = {}
    if state.get("last_run", "")[:10] == today:
        return
    try:
        checked, fixed = sync(cfg, youtube_factory(), log=log)
    except Exception as e:
        log("(localization pass failed: %s)" % e)
        return
    try:
        os.makedirs(os.path.dirname(state_path), exist_ok=True)
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump({"last_run": today, "checked": checked, "fixed": fixed},
                      f, indent=1)
    except Exception:
        pass
    if fixed:
        log("Localization pass: fixed %d of %d recent video(s)." % (fixed, checked))
        if notify:
            notify("\U0001F310 Fixed localized titles on %d recent video(s)." % fixed)
