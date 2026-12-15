#!/usr/bin/env python3
"""
AI helper — turns a short human summary into optimized YouTube metadata
(3 clickable title options, hashtags, and an SEO-friendly description).

Provider-agnostic: works with Gemini (default), OpenAI, or Anthropic. Uses only
the standard library (urllib) so nothing extra needs bundling into the .exe.

Public API:
    optimize(summary, cfg) -> {"titles": [str, str, str],
                               "hashtags": [str, ...],
                               "description": str}

Never called from the scheduler — this is a GUI-only convenience. It raises
AIError on any problem so the GUI can show a clean message.
"""

import base64
import json
import re
import time
import urllib.request
import urllib.error

# Per-provider default models (overridable via cfg["ai_model"]).
# NOTE: "-latest" aliases stay current as Google retires older models; the dated
# free-tier models (e.g. gemini-2.0-flash) get cut off for newly-created keys.
_DEFAULT_MODELS = {
    "gemini": "gemini-flash-lite-latest",
    "openai": "gpt-4o-mini",
    "anthropic": "claude-haiku-4-5-20251001",
}

_SYSTEM = (
    "You are a YouTube Shorts growth expert who writes highly clickable, "
    "honest (non-clickbait) metadata. You optimize for click-through rate and "
    "search. Titles must be <= 100 characters. Return ONLY the requested JSON."
)


class AIError(Exception):
    pass


def _prompt(summary, cfg):
    ctx = (cfg.get("ai_channel_context") or "").strip()
    lang = (cfg.get("ai_language") or "").strip() or (
        "Portuguese (Brazil)" if cfg.get("language", "pt") == "pt" else "English")
    ctx_line = f"Channel context: {ctx}\n" if ctx else ""
    return (
        f"{ctx_line}"
        f"Write output in {lang}.\n"
        f"Video summary: {summary}\n\n"
        "Return a JSON object with exactly these keys:\n"
        '  "titles": an array of 3 distinct title strings (each <= 100 chars, '
        "include 1-2 relevant emoji, no surrounding quotes),\n"
        '  "hashtags": an array of 5-10 relevant hashtag strings including the '
        "leading # (e.g. \"#shorts\"),\n"
        '  "description": a 2-4 sentence SEO-friendly description string that '
        "ends with the hashtags on their own line.\n"
        "Return only the JSON object, no markdown, no commentary."
    )


def _http_json(url, payload, headers, timeout=120, retries=2):
    """POST JSON and return parsed JSON.

    Retries on transient network/timeout errors (common when the .exe's traffic
    is briefly throttled by antivirus/firewall, or the model takes longer than
    usual). HTTP 4xx errors are NOT retried — they won't fix themselves.
    """
    data = json.dumps(payload).encode("utf-8")
    last_err = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:500]
            # Retry only on 429 (rate limit) and 5xx (server) errors.
            if e.code == 429 or e.code >= 500:
                last_err = AIError(f"{e.code} {e.reason}: {body}")
            else:
                raise AIError(f"{e.code} {e.reason}: {body}")
        except urllib.error.URLError as e:
            last_err = AIError(f"Network error: {e.reason}")
        except (TimeoutError, OSError) as e:
            # "the read operation timed out" lands here.
            last_err = AIError(f"Timed out talking to the AI ({e}).")
        except Exception as e:
            last_err = AIError(str(e))
        if attempt < retries:
            time.sleep(1.5 * (attempt + 1))  # brief backoff before retrying
    raise last_err


def _extract_json(text):
    """Pull the first {...} JSON object out of a model's text response."""
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lstrip().lower().startswith("json"):
            text = text.lstrip()[4:]
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise AIError(f"Model did not return JSON. Got: {text[:200]}")
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError as e:
        raise AIError(f"Could not parse model JSON: {e}")


def _call_gemini(prompt, key, model, system=None, temperature=0.9):
    url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
           f"{model}:generateContent?key={key}")
    payload = {
        "system_instruction": {"parts": [{"text": system or _SYSTEM}]},
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"response_mime_type": "application/json",
                             "temperature": temperature},
    }
    resp = _http_json(url, payload, {"Content-Type": "application/json"})
    try:
        parts = resp["candidates"][0]["content"]["parts"]
        # Thinking models can return a thought part with no "text"; join every
        # part that does carry text instead of assuming it's parts[0].
        text = "".join(p["text"] for p in parts if isinstance(p, dict) and "text" in p)
    except (KeyError, IndexError, TypeError):
        raise AIError(f"Unexpected Gemini response: {json.dumps(resp)[:300]}")
    if not text.strip():
        raise AIError(f"Gemini returned no text. Full response: {json.dumps(resp)[:300]}")
    return _extract_json(text)


def _call_openai(prompt, key, model, system=None, temperature=0.9):
    url = "https://api.openai.com/v1/chat/completions"
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system or _SYSTEM},
                     {"role": "user", "content": prompt}],
        "temperature": temperature,
        "response_format": {"type": "json_object"},
    }
    headers = {"Content-Type": "application/json",
               "Authorization": f"Bearer {key}"}
    resp = _http_json(url, payload, headers)
    try:
        text = resp["choices"][0]["message"]["content"]
    except (KeyError, IndexError):
        raise AIError(f"Unexpected OpenAI response: {json.dumps(resp)[:300]}")
    return _extract_json(text)


def _call_anthropic(prompt, key, model, system=None, temperature=0.9):
    url = "https://api.anthropic.com/v1/messages"
    payload = {
        "model": model,
        "max_tokens": 1024,
        "system": system or _SYSTEM,
        "temperature": temperature,
        "messages": [{"role": "user", "content": prompt}],
    }
    headers = {"Content-Type": "application/json",
               "x-api-key": key,
               "anthropic-version": "2023-06-01"}
    resp = _http_json(url, payload, headers)
    try:
        text = resp["content"][0]["text"]
    except (KeyError, IndexError):
        raise AIError(f"Unexpected Anthropic response: {json.dumps(resp)[:300]}")
    return _extract_json(text)


_PROVIDERS = {
    "gemini": _call_gemini,
    "openai": _call_openai,
    "anthropic": _call_anthropic,
}


def optimize(summary, cfg):
    """Return {"titles": [...], "hashtags": [...], "description": str}.
    Raises AIError with a user-friendly message on any failure."""
    summary = (summary or "").strip()
    if not summary:
        raise AIError("Type a short summary of the video first.")
    provider = (cfg.get("ai_provider") or "gemini").strip().lower()
    key = (cfg.get("ai_api_key") or "").strip()
    if not key:
        raise AIError("No AI API key set. Add one in ⚙ Settings → AI.")
    caller = _PROVIDERS.get(provider)
    if caller is None:
        raise AIError(f"Unknown AI provider: {provider!r}")
    model = (cfg.get("ai_model") or "").strip() or _DEFAULT_MODELS[provider]

    data = caller(_prompt(summary, cfg), key, model)

    titles = [str(t).strip() for t in (data.get("titles") or []) if str(t).strip()]
    hashtags = [str(h).strip() for h in (data.get("hashtags") or []) if str(h).strip()]
    description = str(data.get("description") or "").strip()
    if not titles:
        raise AIError("The model returned no titles. Try again.")
    # Enforce YouTube's 100-char title limit defensively.
    titles = [t[:100] for t in titles][:3]
    return {"titles": titles, "hashtags": hashtags, "description": description}


_TRANSLATE_SYSTEM = (
    "You are a professional YouTube localization translator. You translate "
    "video titles so they read naturally to a native speaker while keeping "
    "the original meaning, tone and any emoji. You never add, drop or "
    "invent information. Titles must be <= 100 characters. "
    "Return ONLY the requested JSON."
)

# BCP-47 code -> human name for the prompt.
LANG_NAMES = {
    "en": "English", "en-US": "English (US)", "en-GB": "English (UK)",
    "es": "Spanish", "es-US": "Spanish (Latin America)",
    "es-419": "Spanish (Latin America)", "es-ES": "Spanish (Spain)",
    "fr": "French", "fr-FR": "French", "de": "German", "it": "Italian",
    "nl": "Dutch", "ja": "Japanese", "pt": "Portuguese",
    "pt-BR": "Portuguese (Brazil)", "pt-PT": "Portuguese (Portugal)",
}


def translate_title(title, langs, cfg, context=""):
    """Translate one video title into each BCP-47 code in `langs`.

    Returns {lang_code: translated_title}. Raises AIError on failure.
    Deterministic (temperature 0) - this is translation, not ideation.
    """
    title = (title or "").strip()
    if not title:
        raise AIError("No source title to translate.")
    langs = [l for l in langs if l]
    if not langs:
        return {}
    provider = (cfg.get("ai_provider") or "gemini").strip().lower()
    key = (cfg.get("ai_api_key") or "").strip()
    if not key:
        raise AIError("No AI API key set. Add one in Settings -> AI.")
    caller = _PROVIDERS.get(provider)
    if caller is None:
        raise AIError(f"Unknown AI provider: {provider!r}")
    model = (cfg.get("ai_model") or "").strip() or _DEFAULT_MODELS[provider]

    ctx = (context or cfg.get("ai_channel_context") or "").strip()
    ctx_line = f"Channel context: {ctx}\n" if ctx else ""
    wanted = ", ".join(f'"{l}" ({LANG_NAMES.get(l, l)})' for l in langs)
    prompt = (
        f"{ctx_line}"
        f"Source video title: {title}\n\n"
        f"Translate it into: {wanted}.\n"
        "Keep any emoji in the same position. Keep brand and place names as a "
        "native speaker of the target language would write them. Do not add "
        "hype or information that is not in the source.\n"
        "Return a JSON object whose keys are exactly the language codes listed "
        "above and whose values are the translated title strings. "
        "Return only the JSON object, no markdown, no commentary."
    )
    data = caller(prompt, key, model, system=_TRANSLATE_SYSTEM, temperature=0.0)
    out = {}
    for l in langs:
        t = str(data.get(l) or "").strip()
        if not t:
            raise AIError(f"Model returned no translation for {l!r}.")
        out[l] = t[:100]
    return out


def translate_metadata(title, description, langs, cfg, context=""):
    """Translate a video's title AND description into each BCP-47 code.

    Returns {lang: {"title": str, "description": str}}. Raises AIError.
    Deterministic (temperature 0). Links, hashtags and emoji are preserved
    verbatim - only prose is translated.
    """
    title = (title or "").strip()
    if not title:
        raise AIError("No source title to translate.")
    langs = [l for l in langs if l]
    if not langs:
        return {}
    provider = (cfg.get("ai_provider") or "gemini").strip().lower()
    key = (cfg.get("ai_api_key") or "").strip()
    if not key:
        raise AIError("No AI API key set. Add one in Settings -> AI.")
    caller = _PROVIDERS.get(provider)
    if caller is None:
        raise AIError(f"Unknown AI provider: {provider!r}")
    model = (cfg.get("ai_model") or "").strip() or _DEFAULT_MODELS[provider]

    ctx = (context or cfg.get("ai_channel_context") or "").strip()
    ctx_line = f"Channel context: {ctx}\n" if ctx else ""
    wanted = ", ".join(f'"{l}" ({LANG_NAMES.get(l, l)})' for l in langs)
    prompt = (
        f"{ctx_line}"
        f"Source title: {title}\n\n"
        f"Source description:\n{description or ''}\n\n"
        f"Translate BOTH the title and the description into: {wanted}.\n"
        "Rules: keep every emoji in the same position; keep URLs, @handles, "
        "hashtags and brand names exactly as they appear (do not translate or "
        "reorder them); keep the line breaks and overall layout of the "
        "description; translate place names as a native speaker of the target "
        "language would write them; add nothing that is not in the source. "
        "Translate EVERY word of the prose - never leave a phrase in the source "
        "language, especially at the start of the description. "
        "The title must be <= 100 characters.\n"
        "Return a JSON object whose keys are exactly the language codes above "
        'and whose values are objects with keys "title" and "description". '
        "Return only the JSON object, no markdown, no commentary."
    )
    data = caller(prompt, key, model, system=_TRANSLATE_SYSTEM, temperature=0.0)
    out = {}
    for l in langs:
        row = data.get(l) or {}
        t = str(row.get("title") or "").strip()
        d = str(row.get("description") or "").strip()
        if not t:
            raise AIError(f"Model returned no title for {l!r}.")
        out[l] = {"title": t[:100], "description": d[:4900]}
    return out
