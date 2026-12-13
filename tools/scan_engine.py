#!/usr/bin/env python3
"""Scan engine shared by check_secrets.py (publish scripts + commit hook).
Originally the report-only scan + safe-to-upload pack.

Changes NOTHING in your project (only writes into Logs\\ and, if you say yes, config\\denylist.local.txt).
 - scans exactly what git WOULD upload (tracked + untracked-not-ignored, with a proposed .gitignore applied on top)
 - prints FILE:LINE findings, secret values masked to 4 characters
 - builds Logs\\<tool>_for_Claude.zip : source files only, secrets/emails/private words REDACTED, plus env info
Standard library only. Works with any Python 3.8+ (3.10+ recommended)."""
import argparse, ast, fnmatch, os, platform, re, shutil, subprocess, sys, tempfile, threading, time, traceback, zipfile
from pathlib import Path

TOOL = "AgentHub"
T0 = time.time()
LOG = None
_last = [time.time()]

# ---------------------------------------------------------------- output helpers
def say(msg="", level="INFO"):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}" if msg else ""
    print(line, flush=True)
    _last[0] = time.time()
    if LOG:
        with open(LOG, "a", encoding="utf-8", errors="replace") as f:
            f.write(line + "\n")

class Step:
    """Prints STEP n/N, a 'still working' line every 20 s and a STUCK warning after 3 minutes of silence."""
    def __init__(self, n, total, name):
        self.n, self.total, self.name, self.done = n, total, name, False
    def __enter__(self):
        say(f"STEP {self.n}/{self.total}  {self.name}")
        self.t = time.time()
        threading.Thread(target=self._beat, daemon=True).start()
        return self
    def _beat(self):
        warned = False
        while not self.done:
            time.sleep(1)
            idle = time.time() - _last[0]
            if idle >= 20 and int(idle) % 20 == 0:
                say(f"   ...still working on '{self.name}' ({int(time.time() - self.t)}s)")
            if idle >= 180 and not warned:
                warned = True
                say("   STUCK? No new output for 3 minutes. Likely causes: a very large folder (models/videos inside the project), "
                    "antivirus scanning every file, or a slow/network drive. Wait a little longer, or press Ctrl+C and send me Logs\\scan_*.log.")
    def __exit__(self, *a):
        self.done = True
        say(f"   done in {time.time() - self.t:.1f}s")

# ---------------------------------------------------------------- rules
PROPOSED_IGNORE = """
.venv/
venv/
env/
__pycache__/
*.pyc
.env
.env.*
!.env.example
*.local.json
*.local.txt
config.local.json
credentials.json
*.key
*.pem
*.bak
*.log
Output/
output/
Logs/
logs/
Cache/
cache/
Temp/
temp/
bin/
python/
models/
weights/
*.safetensors
*.pt
*.pth
*.onnx
*.tflite
*.task
*.gguf
*.bin
*.ckpt
*.mp4
*.mkv
*.mov
*.avi
*.webm
*.wav
*.mp3
*.m4a
*.flac
*.ttf
*.otf
*.woff
*.woff2
""".split()

KEY_RULES = [  # real key formats ALWAYS block
    ("Google API key (AIza...)", re.compile(r"AIza[0-9A-Za-z_\-]{35}")),
    ("Google key (AQ....)", re.compile(r"\bAQ\.[A-Za-z0-9_\-]{20,}")),
    ("OpenAI/Anthropic-style key (sk-...)", re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}")),
    ("GitHub token (ghp_...)", re.compile(r"\bghp_[A-Za-z0-9]{36}")),
    ("GitHub token (github_pat_...)", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{22,}")),
    ("HuggingFace token (hf_...)", re.compile(r"\bhf_[A-Za-z0-9]{30,}")),
    ("Slack token (xox...)", re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}")),
    ("AWS key (AKIA...)", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("URL with token/key", re.compile(r"https?://[^\s\"']*[?&](?:key|token|api_key|apikey|access_token|sig)=[^&\s\"']{6,}", re.I)),
    ("URL with user:password@", re.compile(r"https?://[^/\s:@\"']+:[^@\s/\"']+@")),
]
GENERIC = re.compile(r"""(?ix)\b([\w.\-]*(?:api[_\-]?key|secret|token|passwd|password|pwd|credential)[\w.\-]*)\s*[:=]\s*["']([^"'\s]{8,})["']""")
PLACEHOLDER = re.compile(r"(?i)your|xxx|change.?me|placeholder|example|<|\.\.\.|\*\*\*|os\.environ|getenv|fake|dummy|sample|test_?key|none|null")
PERSONAL = [
    ("Personal user path (C:\\Users\\name)", re.compile(r"[A-Za-z]:[\\/]{1,2}Users[\\/]{1,2}[^\\/\s\"']+", re.I)),
    ("Absolute drive path", re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:[\\/]{1,2}[^\s\"'<>|*?]{2,}")),
    ("Unix home path", re.compile(r"(?:/home|/Users)/[A-Za-z0-9_.\-]+")),
    ("E-mail address", re.compile(r"[\w.+\-]+@[\w\-]+\.[\w.\-]+")),
    ("IP address", re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")),
    ("PIN", re.compile(r"(?i)\bpin\b\s*[:=]\s*[\"']?\d{3,8}")),
]
TODO_RE = re.compile(r"\b(TODO|FIXME|HACK|XXX)\b[:\s]*(.*)")
BAD_EXT = {".pem", ".key", ".pt", ".pth", ".onnx", ".safetensors", ".gguf", ".bin", ".ckpt", ".tflite", ".task",
           ".mp4", ".mkv", ".mov", ".avi", ".webm", ".wav", ".mp3", ".m4a", ".flac", ".ttf", ".otf", ".woff", ".woff2", ".exe", ".dll"}
BIG = 25 * 1024 * 1024
PKG_MAP = {"cv2": "opencv-python", "PIL": "Pillow", "yaml": "PyYAML", "sklearn": "scikit-learn", "faiss": "faiss-cpu",
           "whisper": "openai-whisper", "bs4": "beautifulsoup4", "dotenv": "python-dotenv", "google": "google-genai / google-generativeai (check)",
           "mediapipe": "mediapipe", "torch": "torch", "torchaudio": "torchaudio", "torchvision": "torchvision", "TTS": "TTS",
           "transformers": "transformers", "sentencepiece": "sentencepiece", "numpy": "numpy", "scipy": "scipy", "pandas": "pandas",
           "requests": "requests", "tqdm": "tqdm", "av": "av", "librosa": "librosa", "soundfile": "soundfile", "pydub": "pydub",
           "PyQt5": "PyQt5", "PyQt6": "PyQt6", "PySide6": "PySide6", "customtkinter": "customtkinter", "flask": "flask", "waitress": "waitress",
           "qrcode": "qrcode", "colorama": "colorama", "psutil": "psutil", "arabic_reshaper": "arabic-reshaper", "bidi": "python-bidi",
           "open_clip": "open-clip-torch", "clip": "clip (OpenAI) / open-clip-torch (check)", "argostranslate": "argostranslate", "ctranslate2": "ctranslate2",
           "faster_whisper": "faster-whisper", "imageio": "imageio", "moviepy": "moviepy", "ffmpeg": "ffmpeg-python", "huggingface_hub": "huggingface_hub",
           "safetensors": "safetensors", "sounddevice": "sounddevice", "pyvirtualcam": "pyvirtualcam", "tkinterdnd2": "tkinterdnd2", "win32com": "pywin32"}

def mask(v):
    v = str(v)
    return v[:4] + "***" if len(v) > 4 else "***"

# ---------------------------------------------------------------- file selection
def run(cmd, cwd=None, env=None, timeout=120):
    try:
        p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, timeout=timeout)
        return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")
    except Exception as e:
        return 1, "", f"{type(e).__name__}: {e}"

def read_gitignore(root):
    pats = list(PROPOSED_IGNORE)
    f = root / ".gitignore"
    if f.exists():
        pats += [l.strip() for l in f.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip() and not l.startswith("#")]
    return pats

def simple_ignored(rel, pats):
    parts = rel.split("/")
    ignored = False
    for pat in pats:
        neg = pat.startswith("!")
        p = pat[1:] if neg else pat
        d = p.endswith("/")
        p = p.strip("/")
        hit = False
        if "/" in p:
            hit = fnmatch.fnmatch(rel, p) or rel.startswith(p + "/")
        else:
            hit = any(fnmatch.fnmatch(part, p) and (not d or i < len(parts) - 1) for i, part in enumerate(parts))
        if hit:
            ignored = not neg
    return ignored

def select_files(root):
    """Returns (upload_list, ignored_present_list, method)."""
    pats = read_gitignore(root)
    git = shutil.which("git")
    if git:
        tmp = tempfile.mkdtemp(prefix="aiclip_scan_")
        exf = Path(tmp) / "proposed.ignore"
        exf.write_text("\n".join(PROPOSED_IGNORE) + "\n", encoding="utf-8")
        env = os.environ.copy()
        real = (root / ".git").exists()
        if not real:
            env["GIT_DIR"], env["GIT_WORK_TREE"] = str(Path(tmp) / "g"), str(root)
            run([git, "init", "-q"], cwd=root, env=env)
        else:
            env.pop("GIT_DIR", None)
        base = [git, "ls-files", "-z", "--exclude-standard", f"--exclude-from={exf}"]
        rc, out, err = run(base + ["-c", "-o"], cwd=root, env=env, timeout=600)
        if rc == 0:
            up = sorted({x for x in out.split("\0") if x and (root / x).is_file()})
            rc2, out2, _ = run(base + ["-o", "-i", "--directory"], cwd=root, env=env, timeout=600)
            ign = sorted(x for x in out2.split("\0") if x) if rc2 == 0 else []
            shutil.rmtree(tmp, ignore_errors=True)
            return up, ign, "git ls-files -co --exclude-standard (+ proposed .gitignore)" + (" [existing repo]" if real else " [temporary repo, your folder untouched]")
        say(f"   git ls-files failed ({err.strip()[:200]}), falling back to the built-in .gitignore reader", "WARN")
    up, ign = [], []
    for dp, dn, fn in os.walk(root):
        rel_d = Path(dp).relative_to(root).as_posix()
        keep = []
        for d in dn:
            r = (d if rel_d == "." else f"{rel_d}/{d}")
            if d == ".git":
                continue
            if simple_ignored(r + "/x", pats):
                ign.append(r + "/")
            else:
                keep.append(d)
        dn[:] = keep
        for f in fn:
            r = f if rel_d == "." else f"{rel_d}/{f}"
            (ign if simple_ignored(r, pats) else up).append(r)
    return sorted(up), sorted(ign), "built-in .gitignore reader (git not found)"


def drop_kit(files):
    """The release kit's own files are tooling, not part of the tool: leave them out of the scan."""
    return [f for f in files if not f.startswith("tools/release_kit/")]

# ---------------------------------------------------------------- scanning
def is_text(path):
    try:
        with open(path, "rb") as f:
            return b"\0" not in f.read(4096)
    except Exception:
        return False

def load_words(root, cli):
    words = [w.strip() for w in (cli or "").split(",") if w.strip()]
    f = root / "config" / "denylist.local.txt"
    if f.exists():
        words += [l.strip() for l in f.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip() and not l.startswith("#")]
    return sorted(set(words), key=str.lower)

def scan(root, files, words, reader=None):
    F = {}  # rel -> list of (line, severity, rule, shown)
    todos = []
    wl = [(w, w.lower()) for w in words]
    for rel in files:
        p = root / rel
        items = F.setdefault(rel, [])
        ext = p.suffix.lower()
        name = p.name
        try:
            size = p.stat().st_size
        except OSError:
            size = 0
            if reader is None:
                continue
        if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
            items.append((0, "BLOCK", "secrets file would be uploaded", name))
        if ext in BAD_EXT:
            items.append((0, "BLOCK", f"forbidden file type {ext} (media/model/key/binary)", name))
        if name.lower().endswith((".bak", ".log")) or re.search(r"(?i)\.bak[._]|backup", name):
            items.append((0, "BLOCK", "backup/log file", name))
        if size > BIG:
            items.append((0, "BLOCK", f"file larger than 25 MB ({size // 1048576} MB)", name))
        if re.search(r"(?i)(settings|config|secrets?|credentials)[^/]*\.json$", rel):
            items.append((0, "WARN", "settings/config file - make sure it holds no keys or personal data", name))
        for w, wlow in wl:
            if wlow in rel.lower():
                items.append((0, "BLOCK", "private word in FILE/FOLDER NAME", mask(w)))
        if reader is None and (size > 2 * 1024 * 1024 or not is_text(p)):
            continue
        try:
            text = reader(rel) if reader else p.read_text(encoding="utf-8", errors="replace")
            if reader and ("\0" in text[:4096] or len(text) > 2 * 1024 * 1024):
                continue
            lines = text.splitlines()
        except Exception:
            continue
        for i, line in enumerate(lines, 1):
            for rule, rx in KEY_RULES:
                for m in rx.finditer(line):
                    items.append((i, "BLOCK", rule, mask(m.group(0))))
            for m in GENERIC.finditer(line):
                if not PLACEHOLDER.search(m.group(2)):
                    items.append((i, "BLOCK", f"hard-coded '{m.group(1)}' value", mask(m.group(2))))
            for rule, rx in PERSONAL:
                for m in rx.finditer(line):
                    v = m.group(0)
                    if rule == "IP address" and (v.startswith(("127.", "0.", "255.")) or v.endswith(".0")):
                        continue
                    if rule == "E-mail address" and re.search(r"(?i)@(example|your|email)\.", v):
                        continue
                    items.append((i, "WARN", rule, v if rule in ("Absolute drive path", "Unix home path", "Personal user path (C:\\Users\\name)") else mask(v)))
            low = line.lower()
            for w, wlow in wl:
                if wlow in low:
                    items.append((i, "BLOCK", "private word in content", mask(w)))
            m = TODO_RE.search(line)
            if m and ext in (".py", ".md", ".bat", ".ps1", ".js", ".html", ".txt", ".json"):
                todos.append((rel, i, m.group(1), m.group(2).strip()[:90]))
    return {k: v for k, v in F.items() if v}, todos

def scan_history(root):
    git = shutil.which("git")
    if not (root / ".git").exists():
        return None
    if not git:
        return ["git is not installed/on PATH: history was NOT scanned. Install Git for Windows and run this again."]
    rc, out, err = run([git, "log", "--all", "-p", "--no-color", "--no-ext-diff"], cwd=root, timeout=600)
    if rc != 0:
        return [f"git log failed: {err.strip()[:200]}"]
    found, commit, fname = [], "", ""
    for line in out.splitlines():
        if line.startswith("commit "):
            commit = line[7:15]
        elif line.startswith("+++ b/"):
            fname = line[6:]
        elif line.startswith("+") and not line.startswith("+++"):
            for rule, rx in KEY_RULES:
                for m in rx.finditer(line):
                    found.append(f"commit {commit}  {fname}: {rule}  {mask(m.group(0))}")
    rc, names, _ = run([git, "log", "--all", "--name-only", "--pretty=format:"], cwd=root)
    bad = sorted({n for n in names.splitlines() if n and (Path(n).suffix.lower() in BAD_EXT or Path(n).name == ".env")})
    found += [f"history contains forbidden file: {n}" for n in bad]
    return sorted(set(found))

def imports_table(root, files):
    std = set(getattr(sys, "stdlib_module_names", ())) | {"__future__"}
    local = {Path(f).stem for f in files if f.endswith(".py")} | {part for f in files for part in Path(f).parts[:-1]}
    seen = {}
    for rel in files:
        if not rel.endswith(".py"):
            continue
        try:
            tree = ast.parse((root / rel).read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        for n in ast.walk(tree):
            mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module] if isinstance(n, ast.ImportFrom) and n.module and n.level == 0 else []
            for m in mods:
                top = m.split(".")[0]
                if top not in std and top not in local:
                    seen.setdefault(top, set()).add(rel)
    return {k: sorted(v) for k, v in sorted(seen.items(), key=lambda kv: kv[0].lower())}

# ---------------------------------------------------------------- environment info
def env_info(root):
    out = [f"kit python: {sys.version.split()[0]} on {platform.platform()}"]
    vpy = next((p for p in (root / ".venv" / "Scripts" / "python.exe", root / ".venv" / "bin" / "python") if p.exists()), None)
    out.append(f"tool venv python: {vpy if vpy else 'NOT FOUND (.venv missing)'}")
    for label, cmd in (("git", ["git", "--version"]), ("uv", ["uv", "--version"]), ("ffmpeg", ["ffmpeg", "-version"])):
        exe = shutil.which(cmd[0]) or (str(root / "bin" / cmd[0] / (cmd[0] + ".exe")) if (root / "bin" / cmd[0] / (cmd[0] + ".exe")).exists() else None)
        if exe:
            rc, o, e = run([exe] + cmd[1:], timeout=20)
            out.append(f"{label}: {(o or e).splitlines()[0] if (o or e) else '?'}")
        else:
            out.append(f"{label}: not found on PATH")
    if vpy:
        rc, o, e = run([str(vpy), "--version"], timeout=20)
        out.append(f"tool venv version: {(o or e).strip()}")
    freeze, how = "", ""
    uv = shutil.which("uv")
    if vpy and uv:
        rc, o, e = run([uv, "pip", "freeze", "--python", str(vpy)], timeout=120)
        if rc == 0 and o.strip():
            freeze, how = o, "uv pip freeze (tool venv)"
    if not freeze and vpy:
        rc, o, e = run([str(vpy), "-m", "pip", "freeze"], timeout=120)
        if rc == 0 and o.strip():
            freeze, how = o, "pip freeze (tool venv)"
    if not freeze:
        rc, o, e = run([sys.executable, "-m", "pip", "freeze"], timeout=120)
        freeze, how = o, "pip freeze of the KIT's python (NOT necessarily the tool's environment)"
    disk = shutil.disk_usage(root)
    out.append(f"free disk where project lives: {disk.free // 1073741824} GB")
    return out, freeze, how

# ---------------------------------------------------------------- redaction for the pack
def redactor(words):
    def red(text):
        for _, rx in KEY_RULES:
            text = rx.sub(lambda m: "REDACTED_" + m.group(0)[:4], text)
        text = GENERIC.sub(lambda m: m.group(0) if PLACEHOLDER.search(m.group(2)) else m.group(0).replace(m.group(2), "REDACTED"), text)
        text = re.sub(r"(?i)([A-Za-z]:[\\/]{1,2}Users[\\/]{1,2})[^\\/\s\"']+", r"\1<user>", text)
        text = re.sub(r"[\w.+\-]+@[\w\-]+\.[\w.\-]+", lambda m: m.group(0) if re.search(r"(?i)@(example|your|email)\.", m.group(0)) else "<email>", text)
        for w in words:
            text = re.sub(re.escape(w), "[PRIVATE]", text, flags=re.I)
        return text
    return red

def build_pack(root, files, words, report_text, env_lines, freeze, how, out_zip):
    red = redactor(words)
    omitted = []
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in files:
            p = root / rel
            if p.name == ".env" or p.suffix.lower() in BAD_EXT or p.stat().st_size > 1_500_000 or not is_text(p):
                omitted.append(rel)
                continue
            rel_out = red(rel)
            z.writestr(f"{TOOL}/{rel_out}", red(p.read_text(encoding="utf-8", errors="replace")))
        z.writestr("_RELEASE_SCAN_REPORT.txt", report_text)
        z.writestr("_ENVIRONMENT.txt", "\n".join(env_lines) + f"\n\nfreeze source: {how}\n\n{freeze}")
        z.writestr("_OMITTED_FILES.txt", "Binary / large / forbidden files not included (names only):\n" + "\n".join(red(o) for o in omitted))
    return omitted

# ---------------------------------------------------------------- main
def error_report(step, exc, root):
    lines = ["ERROR REPORT - " + TOOL + " release scan", f"time: {time.strftime('%Y-%m-%d %H:%M:%S')}", f"step: {step}",
             f"message: {type(exc).__name__}: {exc}", "", "traceback:", traceback.format_exc(), "last 60 log lines:"]
    if LOG and Path(LOG).exists():
        lines += Path(LOG).read_text(encoding="utf-8", errors="replace").splitlines()[-60:]
    lines += ["", f"windows/python: {platform.platform()} / {sys.version.split()[0]}"]
    return "\n".join(lines)

def main():
    global LOG
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[2]))
    ap.add_argument("--words", default="", help="comma separated private words (never written anywhere unless you confirm)")
    ap.add_argument("--no-prompt", action="store_true")
    a = ap.parse_args()
    root = Path(a.root).resolve()
    logs = root / "Logs"
    logs.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    LOG = logs / f"scan_{stamp}.log"
    step = "start"
    N = 6
    try:
        say(f"{TOOL} release scan (REPORT ONLY - nothing in your project is changed)")
        say(f"Project folder: {root}")
        bad = [c for c in str(root) if c in "&^%!()"]
        if bad:
            say(f"WARNING: the folder path contains {set(bad)}. Batch files break on these. Move the project to a plain path before publishing.", "WARN")
        step = "private words"
        words = load_words(root, a.words)
        if not words and not a.no_prompt and sys.stdin and sys.stdin.isatty():
            say("No private words found. Private words = names, channel, brand, religious or personal terms that must NEVER reach GitHub.")
            ans = input("   Type them separated by commas (or just press Enter to skip): ").strip()
            words = [w.strip() for w in ans.split(",") if w.strip()]
            if words and input("   Save them in config\\denylist.local.txt (stays on your PC, never uploaded)? [Y/n]: ").strip().lower() != "n":
                (root / "config").mkdir(exist_ok=True)
                (root / "config" / "denylist.local.txt").write_text("\n".join(words) + "\n", encoding="utf-8")
                say("   saved config\\denylist.local.txt")
        say(f"Private words loaded: {len(words)} " + ("(the check for them is ACTIVE)" if words else "(none - the private-word check is SKIPPED)"))

        step = "1 select files"
        with Step(1, N, "Working out exactly which files git would upload"):
            up, ign, method = select_files(root)
            up = drop_kit(up)
        say(f"   method: {method}")
        say(f"   {len(up)} files would be uploaded; {len(ign)} private/ignored entries exist on your PC")

        step = "2 scan files"
        with Step(2, N, "Scanning every file that would be uploaded"):
            findings, todos = scan(root, up, words)
        step = "3 history"
        with Step(3, N, "Scanning git history (only if this folder already has .git)"):
            hist = scan_history(root)
        step = "4 imports"
        with Step(4, N, "Reading the real imports (AST) for the dependency file"):
            imps = imports_table(root, up)
        step = "5 environment"
        with Step(5, N, "Collecting environment info and your working package versions"):
            env_lines, freeze, how = env_info(root)

        # ---- report text
        R = []
        blocks = sum(1 for v in findings.values() for x in v if x[1] == "BLOCK")
        warns = sum(1 for v in findings.values() for x in v if x[1] == "WARN")
        R += [f"{TOOL} RELEASE SCAN  {time.strftime('%Y-%m-%d %H:%M:%S')}", f"file selection: {method}", "",
              "=== LIST A: WOULD BE UPLOADED -> MUST FIX ===", f"{blocks} BLOCK, {warns} WARN in {len(findings)} files"]
        for rel in sorted(findings):
            R.append(f"\n{rel}")
            grouped = {}
            for line, sev, rule, shown in findings[rel]:
                grouped.setdefault((sev, rule, shown), []).append(line)
            for (sev, rule, shown), ls in sorted(grouped.items(), key=lambda kv: (kv[0][0] != "BLOCK", kv[0][1])):
                where = ", ".join(f"{rel}:{l}" if l else rel for l in ls[:8]) + (f" (+{len(ls) - 8} more)" if len(ls) > 8 else "")
                R.append(f"  [{sev}] {rule}  value={shown}  at {where}")
        if not findings:
            R.append("(nothing found)")
        R += ["", "=== LIST B: PRIVATE FILES ON YOUR PC THAT GIT WILL IGNORE -> OK ===", f"{len(ign)} entries (first 60):"]
        R += [f"  {i}" for i in ign[:60]] + ([f"  ... +{len(ign) - 60} more"] if len(ign) > 60 else [])
        R += ["", "=== GIT HISTORY ==="]
        if hist is None:
            R.append("no .git folder yet - nothing in history.")
        elif not hist:
            R.append("no keys / forbidden files found in history.")
        else:
            R += ["KEYS OR FORBIDDEN FILES FOUND IN HISTORY. ROTATE (revoke + recreate) every key listed, then we clean the history:"] + [f"  {h}" for h in hist[:80]]
        R += ["", "=== TODO / FIXME / HACK (go into README 'Known limitations') ==="]
        R += [f"  {r}:{l}  {t}: {txt}" for r, l, t, txt in todos[:80]] or ["  none"]
        R += ["", "=== THIRD-PARTY IMPORTS (import -> likely package -> used in N files) ==="]
        R += [f"  {m:<22} -> {PKG_MAP.get(m, '? (check)'):<45} {len(fs)} file(s)" for m, fs in imps.items()] or ["  none"]
        R += ["", "=== ENVIRONMENT ==="] + [f"  {l}" for l in env_lines]
        red = redactor(words)
        report = red("\n".join(R))          # usernames, e-mails, private words and keys never appear in the report
        env_lines = [red(l) for l in env_lines]
        (logs / f"release_scan_{stamp}.txt").write_text(report, encoding="utf-8")

        step = "6 pack"
        with Step(6, N, "Packing a REDACTED, safe-to-upload copy of the source"):
            out_zip = logs / f"{TOOL}_for_Claude_{stamp}.zip"
            omitted = build_pack(root, up, words, report, env_lines, freeze, how, out_zip)
        say("")
        print(report)
        say("")
        say("=" * 66)
        say(f"RESULT: {blocks} BLOCK, {warns} WARN. Nothing in your project was changed.")
        say(f"Report : {logs / ('release_scan_' + stamp + '.txt')}")
        say(f"UPLOAD THIS TO THE CHAT: {out_zip}   ({out_zip.stat().st_size // 1024} KB, {len(omitted)} binary/large files left out)")
        say("It contains source only. Keys, e-mails and your private words are already replaced, and .env / models / media / logs are excluded.")
        say(f"Total time {time.time() - T0:.1f}s. Full log: {LOG}")
        say("=" * 66)
        if os.name == "nt":
            subprocess.Popen(["explorer", "/select,", str(out_zip)])
    except Exception as e:
        rep = error_report(step, e, root)
        (logs / f"error-report_{stamp}.txt").write_text(rep, encoding="utf-8")
        say("")
        say("#" * 66)
        say(f"FAILED at step: {step}")
        say(f"WHAT HAPPENED : {type(e).__name__}: {e}")
        say("LIKELY FIX    : make sure the folder is readable, you have free disk space, and the path has no & ^ % ! ( ) characters.")
        say(f"ERROR REPORT saved: {logs / ('error-report_' + stamp + '.txt')}")
        if os.name == "nt":
            try:
                subprocess.run("clip", input=rep.encode("utf-16"), timeout=10)
                say("The error report is copied to your clipboard: paste it into the chat (Ctrl+V).")
            except Exception:
                say("Could not copy to clipboard: open the file above and paste its content into the chat.")
        say("#" * 66)
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
