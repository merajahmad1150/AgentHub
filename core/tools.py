"""Tools the agent can use. Everything is sandboxed to the project folder."""
import ast
import json
import logging
import os
import re
import subprocess
import threading
import time
from pathlib import Path

from . import config

log = logging.getLogger("tools")

BLOCKED = [r"\brm\s+-rf\s+(/|~|\*)", r"\bformat\s+[a-z]:", r"\bdiskpart\b", r"\bshutdown\b", r"\breg\s+delete\b",
           r"\b(del|erase)\b.*\b[a-z]:\\\s*$", r"\b(rd|rmdir)\b\s+/s.*\b[a-z]:\\\s*$", r"\bmkfs\b", r"Remove-Item.*-Recurse.*\b[A-Za-z]:\\\s*$",
           r"\bcipher\s+/w", r"\bbcdedit\b"]


def child_env(cfg):
    env = os.environ.copy()
    cache = Path(cfg["cache_root"])
    for sub in ("uv", "pip", "tmp", "npm", "hf"):
        try:
            (cache / sub).mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
    env.update({"UV_CACHE_DIR": str(cache / "uv"), "PIP_CACHE_DIR": str(cache / "pip"), "TEMP": str(cache / "tmp"),
                "TMP": str(cache / "tmp"), "TMPDIR": str(cache / "tmp"), "npm_config_cache": str(cache / "npm"),
                "HF_HOME": str(cache / "hf"), "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"})
    return env


def clip(text, cap):
    if len(text) <= cap:
        return text
    h = int(cap * 0.4)
    return text[:h] + f"\n...[{len(text) - cap} chars trimmed]...\n" + text[-(cap - h):]


class ToolBox:
    def __init__(self, project, cfg, stop_event, store):
        self.p, self.cfg, self.stop, self.store = project, cfg, stop_event, store
        self.root = Path(project["path"]).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.cap = int(cfg["tool_output_chars"])

    def _path(self, rel):
        if not rel:
            raise ValueError("missing path attribute")
        full = (self.root / rel).resolve()
        if full != self.root and self.root not in full.parents:
            raise ValueError(f"path '{rel}' is outside the project folder {self.root}")
        return full

    def execute(self, attrs, body):
        kind = attrs.get("type", "?")
        t0 = time.time()
        try:
            fn = getattr(self, "t_" + kind, None)
            if fn is None:
                return f"ERROR unknown action type '{kind}'. Valid: write_file, append_file, read_file, list_dir, delete_file, run_command, note"
            log.info("ACTION %s %s", kind, attrs.get("path", attrs.get("command", ""))[:120])
            res = fn(attrs, body)
        except Exception as e:
            log.exception("Action %s failed", kind)
            res = f"ERROR {type(e).__name__}: {e}"
        log.debug("ACTION %s finished in %.2fs: %s", kind, time.time() - t0, res[:200].replace("\n", " "))
        return res

    @staticmethod
    def _strip_fence(body):
        lines = body.split("\n")
        if len(lines) >= 2 and lines[0].startswith("```") and lines[-1].strip() == "```":
            return "\n".join(lines[1:-1])
        return body

    def _check(self, path, text):
        ext = path.suffix.lower()
        if ext == ".py":
            try:
                ast.parse(text)
                return " | python syntax OK"
            except SyntaxError as e:
                return f" | PYTHON SYNTAX ERROR line {e.lineno}: {e.msg} -> fix this"
        if ext == ".json":
            try:
                json.loads(text)
                return " | json OK"
            except Exception as e:
                return f" | INVALID JSON: {e}"
        return ""

    def t_write_file(self, a, body):
        p = self._path(a.get("path"))
        body = self._strip_fence(body)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8", newline="\n")
        return f"OK wrote {p.relative_to(self.root)} ({len(body)} chars, {body.count(chr(10)) + 1} lines)" + self._check(p, body)

    def t_append_file(self, a, body):
        p = self._path(a.get("path"))
        body = self._strip_fence(body)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8", newline="\n") as f:
            f.write(body)
        full = p.read_text(encoding="utf-8", errors="replace")
        return f"OK appended {len(body)} chars to {p.relative_to(self.root)} (now {len(full)} chars)" + self._check(p, full)

    def t_read_file(self, a, body):
        p = self._path(a.get("path"))
        lines = p.read_text(encoding="utf-8", errors="replace").split("\n")
        off = int(a.get("offset", 1))
        lim = int(a.get("limit", 300))
        chunk = lines[off - 1: off - 1 + lim]
        txt = "\n".join(f"{off + i}: {l}" for i, l in enumerate(chunk))
        more = f"\n[showing lines {off}-{off + len(chunk) - 1} of {len(lines)}; use offset= to read more]" if off - 1 + lim < len(lines) else ""
        return clip(txt, self.cap * 2) + more

    def t_list_dir(self, a, body):
        p = self._path(a.get("path", "."))
        items = sorted(p.iterdir(), key=lambda x: (x.is_file(), x.name.lower()))[:200]
        return "\n".join(("[dir] " if i.is_dir() else f"{i.stat().st_size:>9} ") + i.name for i in items) or "(empty)"

    def t_delete_file(self, a, body):
        p = self._path(a.get("path"))
        if p.is_dir():
            return "ERROR delete_file only deletes files; use run_command for folders"
        p.unlink()
        return f"OK deleted {p.relative_to(self.root)}"

    def t_note(self, a, body):
        self.store.append_note(self.p["id"], body)
        return "OK note saved to project memory"

    def t_run_command(self, a, body):
        cmd = body.strip()
        for pat in BLOCKED:
            if re.search(pat, cmd, re.I):
                log.error("BLOCKED dangerous command: %s", cmd)
                return "ERROR command blocked by AgentHub safety rules"
        timeout = int(a.get("timeout", self.cfg["cmd_timeout"]))
        shell = self.cfg["shell"]
        if os.name == "nt":
            args = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", cmd] if shell == "powershell" else ["cmd", "/d", "/c", cmd]
            use_shell = False
        else:
            args, use_shell = cmd, True
        log.info("RUN [%s] in %s (timeout %ss): %s", shell, self.root, timeout, cmd[:300])
        proc = subprocess.Popen(args, cwd=self.root, env=child_env(self.cfg), shell=use_shell, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        out = []

        def reader():
            for line in proc.stdout:
                out.append(line)
                log.debug("  | %s", line.rstrip())
        th = threading.Thread(target=reader, daemon=True, name="cmd-reader")
        th.start()
        t0, timed_out = time.time(), False
        while proc.poll() is None:
            if self.stop.is_set() or time.time() - t0 > timeout:
                timed_out = not self.stop.is_set()
                self._kill(proc)
                break
            time.sleep(0.2)
        th.join(5)
        text = clip("".join(out), self.cap)
        if timed_out:
            return f"TIMEOUT after {timeout}s (process killed). Output so far:\n{text}"
        return f"exit code {proc.returncode} ({time.time() - t0:.1f}s)\n{text}"

    @staticmethod
    def _kill(proc):
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
            else:
                proc.kill()
        except Exception:
            log.exception("kill failed")
