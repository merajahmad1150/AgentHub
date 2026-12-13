"""Agent loop. Provider-agnostic text protocol (<action ...> blocks) so a conversation can
move from one account to another in the middle of a job and just keep going."""
import logging
import os
import re
import threading
import time
from pathlib import Path

from . import config
from .errors import AllLimited, NoProviders, Stopped
from .router import fmt_wait
from .tools import ToolBox

log = logging.getLogger("agent")
ACTION_RE = re.compile(r"<action\s+([^>]*?)>(.*?)</action>", re.S)
ATTR_RE = re.compile(r'(\w+)\s*=\s*"([^"]*)"')
SKIP_DIRS = {".venv", "venv", "node_modules", "__pycache__", ".git", "dist", "build", ".cache"}

PROTOCOL = """You are AgentHub's autonomous senior engineer. You build and maintain software inside ONE project folder on the user's Windows PC.
You act ONLY through action blocks. Each block is: <action type="TYPE" attr="value">BODY</action>
Types:
  write_file   path="rel/path.py"           BODY = full file content
  append_file  path="rel/path.py"           BODY = text appended (use this to write big files in several parts, ~250 lines per part)
  read_file    path="rel/path" [offset="1" limit="300"]
  list_dir     path="."
  delete_file  path="rel/path"
  run_command  [timeout="600"]              BODY = one command line (runs in the project folder)
  note                                      BODY = durable fact to remember about this project (decisions, how to run, known bugs)
Rules:
- Paths are relative to the project folder. Never write outside it.
- After actions you receive [TOOL RESULTS]. Continue from them. Do not repeat finished work. Earlier file contents in history are elided: use read_file when you need the current text.
- ALWAYS run and test your code before you say it is finished. Read errors/tracebacks carefully, fix, rerun until it works.
- When the job is completely finished and verified, reply with NO action blocks: a short summary, how to run it, suggested advancements, and ask the user to upload the newest log file from the project's logs folder.
- Keep every reply small: a one-line plan, then actions. Never paste whole files in prose.
- If a reply might exceed your output limit, split files with append_file.
"""


def parse_actions(text):
    acts = []
    for m in ACTION_RE.finditer(text):
        attrs = dict(ATTR_RE.findall(m.group(1)))
        body = m.group(2)
        body = body[1:] if body.startswith("\n") else body
        body = body[:-1] if body.endswith("\n") else body
        acts.append((attrs, body))
    truncated = text.count("<action ") > len(acts)
    return acts, truncated


def elide_actions(text):
    def rep(m):
        body = m.group(2)
        if len(body) > 400:
            return f"<action {m.group(1)}>[{len(body)} chars elided from history]</action>"
        return m.group(0)
    return ACTION_RE.sub(rep, text)


def tree(root, limit=150):
    lines = []
    root = Path(root)
    for dp, dn, fn in os.walk(root):
        dn[:] = sorted(d for d in dn if d not in SKIP_DIRS)
        rel = Path(dp).relative_to(root)
        for f in sorted(fn):
            lines.append(str(rel / f) if str(rel) != "." else f)
            if len(lines) >= limit:
                return "\n".join(lines) + "\n...(more files)"
    return "\n".join(lines) or "(empty folder)"


def knowledge_text(cap=14000):
    parts = []
    for f in sorted(config.KNOW.glob("*.md")):
        t = f.read_text(encoding="utf-8", errors="replace").strip()
        if t:
            parts.append(f"### {f.name}\n{t}")
    return "\n\n".join(parts)[:cap]


def build_system(project, cfg):
    return (PROTOCOL + f"\nENVIRONMENT: {os.name} | shell: {cfg['shell']} | project folder: {project['path']} | tools root: {cfg['tools_root']} | apps root: {cfg['apps_root']}\n"
            f"PROJECT: {project['name']} - {project.get('description', '')}\n"
            f"\n=== USER'S STANDING REQUIREMENTS & PREFERENCES (follow them) ===\n{knowledge_text()}\n"
            f"\n=== PROJECT MEMORY (notes you saved) ===\n{project.get('notes') or '(none yet)'}\n"
            f"\n=== CURRENT FILES IN PROJECT ===\n{tree(project['path'])}\n")


def build_context(msgs, max_chars):
    usable = [m for m in msgs if m.get("kind") != "system"]
    out, total = [], 0
    for i in range(len(usable) - 1, -1, -1):
        m = usable[i]
        c = m["content"]
        if len(usable) - i > 6:  # older than the last 6 messages: compress
            c = elide_actions(c) if m["role"] == "assistant" else (c if len(c) < 800 else c[:400] + "\n...[older output trimmed]...\n" + c[-300:])
        if total + len(c) > max_chars and out:
            out.append({"role": "user", "content": "[earlier history trimmed to stay within size limits; rely on project memory and read_file]"})
            break
        out.append({"role": m["role"], "content": c})
        total += len(c)
    out.reverse()
    return out


class Runner:
    def __init__(self, router, store):
        self.router, self.store = router, store
        self.threads, self.stops = {}, {}
        self.lock = threading.RLock()

    def is_running(self, pid):
        t = self.threads.get(pid)
        return bool(t and t.is_alive())

    def start(self, pid):
        with self.lock:
            if self.is_running(pid):
                return False
            ev = threading.Event()
            self.stops[pid] = ev
            t = threading.Thread(target=self._run, args=(pid, ev), name=f"agent-{pid[:4]}", daemon=True)
            self.threads[pid] = t
            t.start()
            return True

    def stop(self, pid):
        ev = self.stops.get(pid)
        if ev:
            ev.set()

    def _status(self, pid, status, wait_until=None):
        self.store.update(pid, status=status, wait_until=wait_until)

    def _sys(self, pid, text):
        self.store.add_message(pid, "assistant", text, kind="system")
        log.info("NOTICE [%s] %s", pid[:4], text)

    def resume_pending(self):
        for m in self.store.list():
            if m["status"] in ("running", "waiting_limit"):
                auto = m["auto_run"] if m["auto_run"] is not None else config.get_settings()["auto_run"]
                if auto:
                    log.info("Auto-resuming project %s", m["name"])
                    self.start(m["id"])
                else:
                    self.store.update(m["id"], status="paused_limit")

    def _run(self, pid, stop):
        steps = 0
        log.info("=== agent run START for project %s", pid)
        try:
            while not stop.is_set():
                cfg = config.get_settings()
                p = self.store.get(pid)
                if steps >= cfg["max_steps"]:
                    self._sys(pid, f"Step limit ({cfg['max_steps']}) reached. Press Resume to continue.")
                    self._status(pid, "paused_steps")
                    return
                msgs = p["messages"]
                chat = [m for m in msgs if m.get("kind") != "system"]
                if not chat:
                    self._status(pid, "idle")
                    return
                if chat[-1]["role"] == "assistant" and not chat[-1].get("has_actions"):
                    self._status(pid, "idle")  # already finished, nothing pending
                    return
                self._status(pid, "running")
                try:
                    text, slot = self.router.chat(build_context(msgs, cfg["context_chars"]), build_system(p, cfg), stop)
                except AllLimited as e:
                    if e.config_problem:
                        self._sys(pid, "No account can be used because of a setup problem (not a limit): " + e.detail + "  -> Open Settings > Accounts, fix the key/model (use 'List models'), Save, then press Resume.")
                        self._status(pid, "error")
                        return
                    auto = p["auto_run"] if p["auto_run"] is not None else cfg["auto_run"]
                    when = time.strftime("%H:%M:%S", time.localtime(e.until))
                    if not auto:
                        self._sys(pid, f"All accounts are out of free messages. Next reset around {when} ({fmt_wait(e.until - time.time())}). Turn on Auto-run to continue automatically, or press Resume later.")
                        self._status(pid, "paused_limit", e.until)
                        return
                    self._sys(pid, f"All accounts are at their limit. Auto-run is ON: waiting until about {when}, then continuing automatically.")
                    self._status(pid, "waiting_limit", e.until)
                    while time.time() < e.until and not stop.is_set() and not self.router.any_available():
                        time.sleep(1)
                    if stop.is_set():
                        break
                    log.warning("Auto-run: limit window passed, continuing project %s", pid)
                    self._sys(pid, "Limit reset detected: continuing the job where it stopped.")
                    continue
                except NoProviders as e:
                    self._sys(pid, str(e))
                    self._status(pid, "error")
                    return
                except Stopped:
                    break
                except Exception as e:
                    log.exception("Router failure")
                    self._sys(pid, f"Error talking to the AI: {e}")
                    self._status(pid, "error")
                    return
                steps += 1
                acts, truncated = parse_actions(text)
                self.store.add_message(pid, "assistant", text, slot=slot, has_actions=bool(acts) or truncated)
                if not acts and not truncated:
                    self._status(pid, "idle")
                    log.info("Agent finished (final answer) after %d steps", steps)
                    return
                results = []
                if truncated:
                    results.append("ERROR: your last reply was cut off (output limit) so an action block was not closed and was NOT executed. Redo it in smaller parts with append_file.")
                tb = ToolBox(p, cfg, stop, self.store)
                for attrs, body in acts:
                    if stop.is_set():
                        break
                    r = tb.execute(attrs, body)
                    label = attrs.get("path") or (body.strip()[:80] if attrs.get("type") == "run_command" else "")
                    results.append(f"--- {attrs.get('type')} {label}\n{r}")
                self.store.add_message(pid, "user", "[TOOL RESULTS]\n" + "\n\n".join(results), kind="tool")
            self._sys(pid, "Stopped.")
            self._status(pid, "stopped")
        except Exception:
            log.exception("Agent crashed")
            self._sys(pid, "Internal error: see log.")
            self._status(pid, "error")
        finally:
            log.info("=== agent run END for project %s", pid)
