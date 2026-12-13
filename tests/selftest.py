r"""Offline self-test with mock providers. Run:  python tests\selftest.py"""
import sys, time, tempfile, shutil, threading
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import config, logger, providers, projects
from core.errors import RateLimited
from core.router import Router
from core.agent import Runner, parse_actions

tmp = Path(tempfile.mkdtemp(prefix="agenthub_test_"))
config.DATA = tmp / "data"; config.PROJ = config.DATA / "projects"; config.KNOW = config.DATA / "knowledge"
config.SETTINGS_F = config.DATA / "settings.json"; config.PROVIDERS_F = config.DATA / "providers.json"
config.COOL_F = config.DATA / "cooldowns.json"; config.ensure_dirs()
logger.setup(tmp / "logs")
config.save_settings({"tools_root": str(tmp / "Tools"), "cache_root": str(tmp / "cache"), "auto_run": True})
_seeded = any(config.KNOW.glob("*.md"))
(config.KNOW / "requirements.md").write_text("Test requirement: always log.", encoding="utf-8")
fails = []
def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond: fails.append(name)

check("default notes seeded on first run", _seeded)
# --- parser
acts, tr = parse_actions('x <action type="write_file" path="a.txt">\nhi\n</action> <action type="run_command">echo 1')
check("parser: 1 complete + truncated detected", len(acts) == 1 and acts[0][1] == "hi" and tr)

# --- two accounts: A hits a limit on 2nd call, B continues
calls = {"A": 0, "B": 0}
script_B = [
    '<action type="write_file" path="hello.py">\nprint("hello from agent")\n</action>\n<action type="write_file" path="bad.py">\ndef x(:\n</action>',
    '<action type="run_command">python3 hello.py</action>',
    'All done. Please upload the log file.',
]
def mockA(msgs, system):
    calls["A"] += 1
    if calls["A"] == 1:
        return '<action type="make_coffee">x</action>'
    raise RateLimited("quota exceeded", retry_after=3)
def mockB(msgs, system):
    assert "Test requirement" in system, "knowledge not injected"
    i = calls["B"]; calls["B"] += 1
    return script_B[min(i, len(script_B) - 1)]
config.save_slots([
    {"id": "A", "label": "Mock A", "kind": "mock", "model": "m", "api_key": "x", "enabled": True},
    {"id": "B", "label": "Mock B", "kind": "mock", "model": "m", "api_key": "x", "enabled": True}])
providers.MOCK.update({"A": mockA, "B": mockB})

store = projects.Store(); router = Router(); runner = Runner(router, store)
p = store.create("Hello Tool", "demo")
store.add_message(p["id"], "user", "build hello tool")
runner.start(p["id"]); runner.threads[p["id"]].join(60)
p = store.get(p["id"])
check("switched to account B after A limit", calls["A"] >= 2 and calls["B"] >= 2)
check("file created in project folder", (Path(p["path"]) / "hello.py").exists())
check("finished idle", p["status"] == "idle")
tools_out = "\n".join(m["content"] for m in p["messages"] if m.get("kind") == "tool")
check("command output captured", "hello from agent" in tools_out)
check("syntax error reported to agent", "SYNTAX ERROR" in tools_out)
check("unknown action reported", "unknown action type" in tools_out)
check("cooldown persisted for A", "A" in config.read_json(config.COOL_F, {}))

# --- path traversal blocked
from core.tools import ToolBox
tb = ToolBox(p, config.get_settings(), threading.Event(), store)
check("path traversal blocked", "outside the project" in tb.execute({"type": "write_file", "path": "../evil.txt"}, "x"))
check("dangerous command blocked", "blocked" in tb.execute({"type": "run_command"}, "rm -rf /"))

# --- all accounts limited + auto-run waits then resumes
calls2 = {"n": 0}
def mockC(msgs, system):
    calls2["n"] += 1
    if calls2["n"] == 1: raise RateLimited("per-minute limit", retry_after=3)
    return "Resumed and finished."
config.save_slots([{"id": "C", "label": "Mock C", "kind": "mock", "model": "m", "api_key": "x", "enabled": True}])
providers.MOCK["C"] = mockC
router.clear()
p2 = store.create("Wait Tool"); store.add_message(p2["id"], "user", "go")
t0 = time.time(); runner.start(p2["id"])
time.sleep(1.5)
check("status waiting_limit during cooldown", store.get(p2["id"])["status"] == "waiting_limit")
runner.threads[p2["id"]].join(30)
q = store.get(p2["id"])
check("auto-run resumed after reset", q["status"] == "idle" and calls2["n"] == 2 and time.time() - t0 >= 2.5)

# --- auto-run off: pauses instead
calls2["n"] = 0; router.clear()
store.update(p2["id"], auto_run=False)
store.add_message(p2["id"], "user", "again")
runner.start(p2["id"]); runner.threads[p2["id"]].join(30)
check("auto-run OFF reports out of messages", store.get(p2["id"])["status"] == "paused_limit")


# --- v1.1: normalize, model listing, config problems
n = providers.normalize({"kind": "openai", "base_url": "https://generativelanguage.googleapis.com/v1beta/", "model": "models/gemini-x", "api_key": " k "})
check("normalize heals Gemini-as-openai + models/ prefix", n["kind"] == "gemini" and n["model"] == "gemini-x" and n["api_key"] == "k" and n["base_url"].endswith("/v1beta"))
import requests as _rq
class _R:
    def __init__(s, code, js, text=""): s.status_code, s._js, s.text, s.headers = code, js, text, {}
    def json(s): return s._js
_orig = _rq.get
def fake_get(url, **kw):
    if "generativelanguage" in url:
        if kw.get("params", {}).get("pageToken"):
            return _R(200, {"models": [{"name": "models/b-flash", "displayName": "B", "supportedGenerationMethods": ["generateContent"]}]})
        return _R(200, {"models": [{"name": "models/a-embed", "supportedGenerationMethods": ["embedContent"]}, {"name": "models/a-pro", "displayName": "A Pro", "supportedGenerationMethods": ["generateContent"]}], "nextPageToken": "t2"})
    return _R(200, {"data": [{"id": "llama-x"}, {"id": "deepseek-chat"}]})
_rq.get = fake_get
gm = providers.list_models({"kind": "gemini", "base_url": providers.GEM, "api_key": "abcdef"})
check("gemini model list: pages + only generateContent", [m["id"] for m in gm] == ["a-pro", "b-flash"])
om = providers.list_models({"kind": "openai", "base_url": "https://x/v1", "api_key": "abcdef"})
check("openai-compatible model list", [m["id"] for m in om] == ["deepseek-chat", "llama-x"])
_rq.get = _orig
try:
    providers.list_models({"kind": "gemini", "base_url": providers.GEM, "api_key": ""}); ok = False
except Exception as e:
    ok = "No API key" in str(e)
check("model list without key gives clear error", ok)
from core.errors import AuthError
class _P:  # fake 404 / empty key responses go through the classifier
    status_code = 404; text = "models/x is no longer available"; headers = {}
check("404 explains retired model + List models hint", "List models" in str(providers._classify(_P(), "G")))
_P.status_code, _P.text = 403, "Method doesn't allow unregistered callers"
check("403 unregistered callers => empty key message", "missing or empty" in str(providers._classify(_P(), "G")))

def mockBad(msgs, system): raise AuthError("bad key")
config.save_slots([{"id": "D", "label": "Mock D", "kind": "mock", "model": "m", "api_key": "x", "enabled": True}])
providers.MOCK["D"] = mockBad; router.clear()
p3 = store.create("Broken Tool"); store.add_message(p3["id"], "user", "hi")
store.update(p3["id"], auto_run=True)
runner.start(p3["id"]); runner.threads[p3["id"]].join(20)
q3 = store.get(p3["id"])
notice = [m["content"] for m in q3["messages"] if m.get("kind") == "system"][-1]
check("broken account => error status, not 'out of free messages'", q3["status"] == "error" and "setup problem" in notice and "free messages" not in notice)

# --- flask API smoke test
try:
    from ui.server import create_app
    app = create_app(runner, router, store, lan_key=None); c = app.test_client()
    check("API bootstrap", c.get("/api/bootstrap").status_code == 200)
    check("API index page", c.get("/").status_code == 200)
    r = c.post("/api/projects", json={"name": "Via API", "description": "d"}); pid = r.get_json()["id"]
    check("API create project", r.status_code == 200)
    check("API poll", c.get(f"/api/poll?pid={pid}&n=0&since=0").status_code == 200)
    r = c.post("/api/slots", json={"slots": [{"id": "", "label": "G", "kind": "gemini", "base_url": "u", "model": "m", "api_key": "SECRETKEY123", "enabled": True}]})
    got = c.get("/api/bootstrap").get_json()["slots"][0]
    check("API key masked in responses", "SECRETKEY123" not in str(got) and got["has_key"])
    c.post("/api/slots", json={"slots": [{**got, "api_key": ""}]})
    check("API key preserved when blank", config.get_slots()[0]["api_key"] == "SECRETKEY123")
    router.set_cooldown("zz", 999, "AUTH/CONFIG: test")
    c.post("/api/slots", json={"slots": [{"id": "zz", "label": "Z", "kind": "gemini", "base_url": providers.GEM, "model": "m1", "api_key": "KEY123456", "enabled": True}]})
    c.post("/api/slots", json={"slots": [{"id": "zz", "label": "Z", "kind": "gemini", "base_url": providers.GEM, "model": "m2", "api_key": "", "enabled": True}]})
    check("editing an account clears its cooldown", "zz" not in router.cool)
    check("API static logo served", c.get("/static/logo.svg").status_code == 200 and c.get("/static/logo.ico").status_code == 200)
    check("LAN guard blocks outsiders", create_app(runner, router, store, lan_key="k").test_client().get("/api/bootstrap", environ_overrides={"REMOTE_ADDR": "203.0.113.9"}).status_code == 403)
    check("LAN guard accepts key", create_app(runner, router, store, lan_key="k").test_client().get("/api/bootstrap?key=k", environ_overrides={"REMOTE_ADDR": "203.0.113.9"}).status_code == 200)
except ImportError as e:
    print("SKIP flask tests:", e)

shutil.rmtree(tmp, ignore_errors=True)
print("\nRESULT:", "ALL PASSED" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
