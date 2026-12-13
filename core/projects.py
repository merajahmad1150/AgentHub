"""Project store: each project = chat history + a folder on disk (e.g. <tools folder>\\MyTool).
Deleting a project NEVER deletes the folder on disk."""
import copy
import logging
import re
import threading
import time
import unicodedata
from pathlib import Path

from . import config

log = logging.getLogger("projects")


def slugify(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = re.sub(r"[^A-Za-z0-9_-]+", "_", s).strip("_")
    return s or "Project"


class Store:
    def __init__(self):
        self.lock = threading.RLock()
        self.cache = {}

    def _file(self, pid):
        return config.PROJ / f"{pid}.json"

    def _load(self, pid):
        if pid not in self.cache:
            d = config.read_json(self._file(pid), None)
            if d is None:
                return None
            self.cache[pid] = d
        return self.cache[pid]

    def _save(self, p):
        p["updated"] = time.time()
        config.write_json(self._file(p["id"]), p)

    def list(self):
        with self.lock:
            out = []
            for f in config.PROJ.glob("*.json"):
                p = self._load(f.stem)
                if p:
                    out.append(self.meta(p))
            return sorted(out, key=lambda x: -x["updated"])

    @staticmethod
    def meta(p):
        return {k: p.get(k) for k in ("id", "name", "description", "path", "status", "wait_until", "auto_run", "updated", "created")} | {"count": len(p["messages"])}

    def create(self, name, description="", path=None):
        with self.lock:
            pid = config.new_id()
            if path:
                folder = Path(path)
            else:
                root = Path(config.get_settings()["tools_root"])
                folder = root / slugify(name)
                i = 2
                while folder.exists() and any(folder.iterdir()):
                    folder = root / f"{slugify(name)}_{i}"
                    i += 1
            folder.mkdir(parents=True, exist_ok=True)
            p = {"id": pid, "name": name, "description": description, "path": str(folder), "status": "idle",
                 "wait_until": None, "auto_run": None, "created": time.time(), "updated": time.time(),
                 "messages": [], "notes": ""}
            self.cache[pid] = p
            self._save(p)
            log.info("Project created: %s -> %s", name, folder)
            return copy.deepcopy(p)

    def get(self, pid):
        with self.lock:
            p = self._load(pid)
            return copy.deepcopy(p) if p else None

    def update(self, pid, **fields):
        with self.lock:
            p = self._load(pid)
            if p is None:
                return None
            p.update(fields)
            self._save(p)
            return self.meta(p)

    def add_message(self, pid, role, content, kind="chat", **extra):
        with self.lock:
            p = self._load(pid)
            m = {"id": len(p["messages"]) + 1, "role": role, "content": content, "kind": kind, "ts": time.time()}
            m.update(extra)
            p["messages"].append(m)
            self._save(p)
            return m

    def append_note(self, pid, text):
        with self.lock:
            p = self._load(pid)
            p["notes"] = (p.get("notes", "") + f"\n- [{time.strftime('%Y-%m-%d %H:%M')}] {text.strip()}")[-8000:]
            self._save(p)

    def delete(self, pid):
        with self.lock:
            self.cache.pop(pid, None)
            f = self._file(pid)
            if f.exists():
                f.unlink()
            log.info("Project %s removed from AgentHub (folder on disk untouched)", pid)
