#!/usr/bin/env python3
"""Pre-flight table: what AgentHub needs and what is missing. Never prints secrets.
Rows: [ OK ] / [MISSING] / [ -- optional ]. Exit code 1 only if a REQUIRED row is missing."""
import importlib.metadata as md
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
rows = []


def add(group, name, status, detail, fix=""):
    rows.append((group, name, status, detail, fix))


def size_of(dist):
    try:
        return sum(f.locate().stat().st_size for f in (md.files(dist) or []) if f.locate().exists()) / 1048576
    except Exception:
        return 0.0


# ---- software
v = sys.version_info
add("software", "Python >= 3.10", "OK" if v >= (3, 10) else "MISSING", f"{v.major}.{v.minor}.{v.micro}", "Run setup.bat (uv installs Python 3.12 into this folder)")
uv = shutil.which("uv") or next(iter((ROOT / "bin" / "uv").rglob("uv.exe")), None) if (ROOT / "bin" / "uv").exists() else shutil.which("uv")
add("software", "uv (installer/venv tool)", "OK" if uv else "MISSING", str(uv or "-"), "Run setup.bat: it downloads uv into the bin folder")
add("software", "git", "OK" if shutil.which("git") else "OPT", shutil.which("git") or "-", "Optional: needed only to clone/update via git (the installer falls back to a zip)")
try:
    import tkinter  # noqa: F401
    add("software", "tkinter (startup window)", "OK", "available")
except Exception:
    add("software", "tkinter (startup window)", "OPT", "missing", "Optional: the console asks the question instead")
add("software", "ffmpeg", "OPT", shutil.which("ffmpeg") or "-", "Optional: only needed by tools you ask AgentHub to build")

# ---- packages (imports found by scanning the source)
for mod, dist, need in (("flask", "flask", True), ("waitress", "waitress", True), ("requests", "requests", True), ("qrcode", "qrcode", False), ("PIL", "pillow", False)):
    ok = importlib.util.find_spec(mod) is not None
    try:
        ver = md.version(dist)
    except Exception:
        ver = "?"
    add("packages", f"{dist}", "OK" if ok else ("MISSING" if need else "OPT"), f"{ver}, {size_of(dist):.1f} MB" if ok else "-",
        "Run setup.bat" if need else "Optional: QR code for phone mode")

# ---- models / weights
add("models", "AI model weights", "OPT", "none needed", "All AI runs through the API providers you add (nothing is downloaded or committed)")

# ---- configuration (counts only, never values)
try:
    from core import config
    s = config.get_settings()
    slots = config.get_slots()
    usable = [x for x in slots if x.get("enabled", True) and x.get("api_key")]
    add("config", "AI accounts with API key", "OK" if usable else "MISSING", f"{len(usable)} of {len(slots)}", "Start AgentHub > Settings > Accounts > Add account")
    tr = Path(s["tools_root"])
    try:
        tr.mkdir(parents=True, exist_ok=True)
        t = tr / ".agenthub_write_test"
        t.write_text("x")
        t.unlink()
        add("config", "Tools folder writable", "OK", str(tr))
    except Exception as e:
        add("config", "Tools folder writable", "MISSING", f"{tr} ({type(e).__name__})", "Change it in Settings > General")
    free = shutil.disk_usage(ROOT).free / 1073741824
    add("config", "Free disk space", "OK" if free > 1 else "MISSING", f"{free:.1f} GB", "Free some space (about 1 GB needed)")
except Exception as e:
    add("config", "AgentHub config", "MISSING", f"{type(e).__name__}: {e}", "Run setup.bat")

TAG = {"OK": "[ OK ]", "MISSING": "[MISSING]", "OPT": "[ -- optional ]"}
print("\nAgentHub pre-flight check\n" + "-" * 78)
last = None
for g, n, st, d, f in rows:
    if g != last:
        print(f"\n  {g.upper()}")
        last = g
    print(f"   {TAG[st]:<15} {n:<28} {d}")
    if st != "OK" and f:
        print(f"   {'':<15} -> fix: {f}")
miss = [r for r in rows if r[2] == "MISSING"]
print("\n" + "-" * 78)
print("Everything required is present." if not miss else f"{len(miss)} item(s) MISSING (see 'fix' lines above).")
sys.exit(1 if [r for r in miss if r[0] in ("software", "packages")] else 0)
