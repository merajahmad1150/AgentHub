"""Provider adapters. Two real kinds: 'gemini' (REST) and 'openai' (any OpenAI-compatible
endpoint: DeepSeek, OpenAI, Groq, OpenRouter, Ollama, ...). 'mock' is for self-tests.
Official API keys only."""
import datetime
import logging
import re

import requests

from .errors import AuthError, BadRequest, RateLimited, Transient

log = logging.getLogger("provider")
MOCK = {}  # slot id -> callable(messages, system) for tests

GEM = "https://generativelanguage.googleapis.com/v1beta"
PRESETS = [
    {"label": "Google Gemini (flash, auto-latest)", "kind": "gemini", "base_url": GEM, "model": "gemini-flash-latest", "key_url": "https://aistudio.google.com/apikey"},
    {"label": "Google Gemini (pro, auto-latest)", "kind": "gemini", "base_url": GEM, "model": "gemini-pro-latest", "key_url": "https://aistudio.google.com/apikey"},
    {"label": "Google Gemini (flash-lite, auto-latest)", "kind": "gemini", "base_url": GEM, "model": "gemini-flash-lite-latest", "key_url": "https://aistudio.google.com/apikey"},
    {"label": "DeepSeek", "kind": "openai", "base_url": "https://api.deepseek.com", "model": "deepseek-chat", "key_url": "https://platform.deepseek.com/api_keys"},
    {"label": "OpenAI", "kind": "openai", "base_url": "https://api.openai.com/v1", "model": "", "key_url": "https://platform.openai.com/api-keys"},
    {"label": "Groq (free tier)", "kind": "openai", "base_url": "https://api.groq.com/openai/v1", "model": "", "key_url": "https://console.groq.com/keys"},
    {"label": "OpenRouter (has free models)", "kind": "openai", "base_url": "https://openrouter.ai/api/v1", "model": "", "key_url": "https://openrouter.ai/keys"},
    {"label": "Cerebras (free tier)", "kind": "openai", "base_url": "https://api.cerebras.ai/v1", "model": "", "key_url": "https://cloud.cerebras.ai/"},
    {"label": "Mistral (free tier)", "kind": "openai", "base_url": "https://api.mistral.ai/v1", "model": "", "key_url": "https://console.mistral.ai/api-keys"},
    {"label": "GitHub Models (login with GitHub token)", "kind": "openai", "base_url": "https://models.github.ai/inference", "model": "", "key_url": "https://github.com/settings/personal-access-tokens"},
    {"label": "NVIDIA NIM (free credits)", "kind": "openai", "base_url": "https://integrate.api.nvidia.com/v1", "model": "", "key_url": "https://build.nvidia.com/"},
    {"label": "Ollama (local, no limits)", "kind": "openai", "base_url": "http://localhost:11434/v1", "model": "", "api_key": "ollama", "key_url": ""},
    {"label": "Custom OpenAI-compatible", "kind": "openai", "base_url": "https://", "model": "", "key_url": ""},
]


def normalize(slot):
    """Heals common mistakes: Gemini URL used as OpenAI-compatible, 'models/' prefix, stray spaces."""
    s = dict(slot)
    b = (s.get("base_url") or "").strip().rstrip("/")
    if "generativelanguage.googleapis.com" in b:
        s["kind"], b = "gemini", GEM
    s["base_url"] = b
    s["model"] = (s.get("model") or "").strip().removeprefix("models/")
    s["api_key"] = (s.get("api_key") or "").strip()
    return s


def list_models(slot, timeout=30):
    """Ask the provider which models this key can use. Returns [{id, name}]."""
    slot = normalize(slot)
    if not slot.get("api_key"):
        raise AuthError("No API key entered for this account yet.")
    out = []
    try:
        if slot["kind"] == "gemini":
            token = None
            for _ in range(10):
                params = {"pageSize": 200}
                if token:
                    params["pageToken"] = token
                r = requests.get(slot["base_url"] + "/models", params=params, headers={"x-goog-api-key": slot["api_key"]}, timeout=timeout)
                if r.status_code != 200:
                    raise _classify(r, "Model list")
                d = r.json()
                for m in d.get("models", []):
                    if "generateContent" in m.get("supportedGenerationMethods", []):
                        out.append({"id": m["name"].removeprefix("models/"), "name": m.get("displayName", "")})
                token = d.get("nextPageToken")
                if not token:
                    break
        else:
            r = requests.get(slot["base_url"] + "/models", headers={"Authorization": "Bearer " + slot["api_key"]}, timeout=timeout)
            if r.status_code != 200:
                raise _classify(r, "Model list")
            d = r.json()
            items = d.get("data", d.get("models", d)) if isinstance(d, dict) else d
            for m in items:
                mid = m.get("id") or m.get("name") if isinstance(m, dict) else str(m)
                if mid:
                    out.append({"id": mid, "name": (m.get("name") or "") if isinstance(m, dict) and m.get("name") != mid else ""})
    except (requests.ConnectionError, requests.Timeout) as e:
        raise Transient(f"Network error while listing models: {e}")
    log.info("Listed %d models for %s", len(out), slot.get("label"))
    return sorted(out, key=lambda m: m["id"])


def merge(messages):
    """Providers want alternating roles starting with 'user'."""
    out = []
    for m in messages:
        role = "assistant" if m["role"] == "assistant" else "user"
        if out and out[-1]["role"] == role:
            out[-1]["content"] += "\n\n" + m["content"]
        else:
            out.append({"role": role, "content": m["content"]})
    if not out or out[0]["role"] != "user":
        out.insert(0, {"role": "user", "content": "(conversation continues)"})
    return out


def _seconds_until_daily_reset():
    now = datetime.datetime.now(datetime.timezone.utc)
    reset = now.replace(hour=7, minute=0, second=0, microsecond=0)  # ~midnight Pacific
    if reset <= now:
        reset += datetime.timedelta(days=1)
    return (reset - now).total_seconds() + 30


def _classify(resp, who):
    code, text = resp.status_code, resp.text[:1500]
    log.debug("HTTP %s from %s, full body: %s", code, who, resp.text[:4000])
    low = text.lower()
    if code == 429 or "resource_exhausted" in low or "quota" in low and code in (403, 429):
        ra = resp.headers.get("Retry-After")
        secs = None
        try:
            secs = float(ra) if ra else None
        except ValueError:
            pass
        m = re.search(r'"retryDelay"\s*:\s*"([\d.]+)s"', text) or re.search(r"retry in ([\d.]+)s", low)
        if m:
            secs = float(m.group(1)) + 2
        if "perday" in low.replace("_", "").replace(" ", "") or "per day" in low or "daily" in low:
            secs = max(secs or 0, _seconds_until_daily_reset())
        return RateLimited(f"{who}: rate/quota limit (HTTP {code}) {text[:200]}", secs)
    if code == 403 and "unregistered callers" in low:
        return AuthError(f"{who}: the API key was missing or empty. Paste the key in Settings > Accounts and Save.")
    if code == 404:
        return AuthError(f"{who}: model or address not found (HTTP 404). The model may be retired. Open Settings > Accounts > 'List models' and pick a current one. Server said: {text[:300]}")
    if code in (401, 402, 403):
        return AuthError(f"{who}: HTTP {code} (key/balance/permission problem) {text[:300]}")
    if code == 400:
        if "api key not valid" in low or "api_key_invalid" in low:
            return AuthError(f"{who}: API key not valid")
        return BadRequest(f"{who}: HTTP 400 {text[:400]}")
    if code >= 500 or code in (408, 409):
        return Transient(f"{who}: HTTP {code} {text[:200]}")
    return BadRequest(f"{who}: HTTP {code} {text[:300]}")


def _gemini(slot, messages, system, timeout):
    base = slot["base_url"].rstrip("/")
    url = f"{base}/models/{slot['model']}:generateContent"
    contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                for m in merge(messages)]
    body = {"contents": contents,
            "systemInstruction": {"parts": [{"text": system}]},
            "generationConfig": {"maxOutputTokens": int(slot.get("max_tokens") or 16384), "temperature": 0.3}}
    r = requests.post(url, json=body, headers={"x-goog-api-key": slot["api_key"]}, timeout=(15, timeout))
    if r.status_code != 200:
        raise _classify(r, slot["label"])
    d = r.json()
    cands = d.get("candidates") or []
    if not cands:
        raise BadRequest(f"{slot['label']}: no candidates (blocked?) {str(d.get('promptFeedback'))[:300]}")
    parts = (cands[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts)
    log.debug("%s finishReason=%s chars=%d usage=%s", slot["label"], cands[0].get("finishReason"), len(text), d.get("usageMetadata"))
    if not text.strip():
        raise Transient(f"{slot['label']}: empty reply (finishReason={cands[0].get('finishReason')})")
    return text


def _openai(slot, messages, system, timeout):
    url = slot["base_url"].rstrip("/") + "/chat/completions"
    msgs = [{"role": "system", "content": system}] + merge(messages)
    body = {"model": slot["model"], "messages": msgs, "temperature": 0.3,
            "max_tokens": int(slot.get("max_tokens") or 8192)}
    r = requests.post(url, json=body, headers={"Authorization": "Bearer " + slot["api_key"]}, timeout=(15, timeout))
    if r.status_code != 200:
        raise _classify(r, slot["label"])
    d = r.json()
    ch = (d.get("choices") or [{}])[0]
    text = (ch.get("message") or {}).get("content") or ""
    log.debug("%s finish=%s chars=%d usage=%s", slot["label"], ch.get("finish_reason"), len(text), d.get("usage"))
    if not text.strip():
        raise Transient(f"{slot['label']}: empty reply")
    return text


def call(slot, messages, system, timeout=300):
    if slot.get("kind") != "mock":
        slot = normalize(slot)
        if not slot["api_key"]:
            raise AuthError(f"{slot.get('label')}: no API key entered")
        if not slot["model"]:
            raise AuthError(f"{slot.get('label')}: no model chosen. Use 'List models' in Settings > Accounts")
    try:
        if slot["kind"] == "mock":
            return MOCK[slot["id"]](messages, system)
        if slot["kind"] == "gemini":
            return _gemini(slot, messages, system, timeout)
        return _openai(slot, messages, system, timeout)
    except (requests.ConnectionError, requests.Timeout) as e:
        raise Transient(f"{slot['label']}: network error {type(e).__name__}: {e}")
