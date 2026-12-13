"""Settings, provider slots and JSON persistence (atomic writes)."""
import json
import os
import threading
import uuid
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
LOGS = BASE / "logs"
KNOW = DATA / "knowledge"
PROJ = DATA / "projects"
SETTINGS_F = DATA / "settings.json"
PROVIDERS_F = DATA / "providers.json"
COOL_F = DATA / "cooldowns.json"
LANKEY_F = DATA / "lan_key.txt"
_lock = threading.RLock()

DEFAULT_KNOW = BASE / "defaults" / "knowledge"
# Everything is relative to where AgentHub is installed (no personal paths):
#   tools folder = the folder that CONTAINS AgentHub, cache = inside AgentHub.
_TOOLS, _APPS, _CACHE = str(BASE.parent), str(BASE.parent.parent / "Apps"), str(BASE / "cache")

DEFAULTS = {
    "tools_root": _TOOLS, "apps_root": _APPS, "cache_root": _CACHE,
    "shell": "cmd",              # cmd | powershell
    "auto_run": False,           # global default, each project can override
    "max_steps": 60, "cmd_timeout": 900,
    "context_chars": 80000,      # history budget per request (chunking: never send everything)
    "tool_output_chars": 6000,
    "request_timeout": 300, "default_cooldown": 65,
    "net_mode": "", "remember_choice": False, "port": 8765,
    "browser_path": "", "show_log": True,
}


def read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except Exception:
        import logging
        logging.getLogger("config").exception("Could not read %s, using default", path)
        return default


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with _lock:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)


def ensure_dirs():
    for p in (DATA, LOGS, KNOW, PROJ):
        p.mkdir(parents=True, exist_ok=True)
    if DEFAULT_KNOW.exists() and not any(KNOW.glob("*.md")):  # first run: seed the editable example notes
        for f in DEFAULT_KNOW.glob("*.md"):
            (KNOW / f.name).write_bytes(f.read_bytes())


def get_settings():
    s = dict(DEFAULTS)
    s.update(read_json(SETTINGS_F, {}))
    return s


def save_settings(patch):
    s = get_settings()
    for k, v in patch.items():
        if k in DEFAULTS:
            t = type(DEFAULTS[k])
            try:
                s[k] = bool(v) if t is bool else t(v)
            except Exception:
                pass
    write_json(SETTINGS_F, s)
    return s


def get_slots():
    return read_json(PROVIDERS_F, {"slots": []}).get("slots", [])


def save_slots(slots):
    write_json(PROVIDERS_F, {"slots": slots})


def new_id():
    return uuid.uuid4().hex[:8]
