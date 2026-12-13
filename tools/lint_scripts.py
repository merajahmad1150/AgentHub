#!/usr/bin/env python3
"""Static lint for the Windows scripts (cannot execute them on non-Windows machines).
Checks: ASCII only, CRLF only, bracket balance (batch: per file, echo/rem lines ignored), PowerShell-7-only syntax,
every try has catch/finally, every function is defined before first use. Exit 1 on problems."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
problems = []


def bad(f, msg):
    problems.append(f"{f}: {msg}")


def strip_ps(text):
    """Remove comments and string contents so brackets/operators inside strings are ignored."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == "#" and (i == 0 or text[i - 1] in " \t\n("):
            while i < n and text[i] != "\n":
                i += 1
            continue
        if c == "'":
            i += 1
            while i < n:
                if text[i] == "'" and text[i + 1:i + 2] == "'":
                    i += 2
                    continue
                if text[i] == "'":
                    break
                i += 1
            out.append("''")
            i += 1
            continue
        if c == '"':
            i += 1
            while i < n and text[i] != '"':
                i += 2 if text[i] == "`" else 1
            out.append('""')
            i += 1
            continue
        out.append(c)
        i += 1
    return "".join(out)


def check_ps(path, extra_prefix=""):
    raw = path.read_bytes()
    name = path.relative_to(ROOT).as_posix()
    if any(b > 127 for b in raw):
        bad(name, "contains non-ASCII characters")
    if raw.count(b"\r\n") != raw.count(b"\n"):
        bad(name, "not pure CRLF line endings")
    text = extra_prefix + raw.decode("ascii", "replace").replace("\r\n", "\n")
    code = strip_ps(text)
    for o, c in ("()", "[]", "{}"):
        if code.count(o) != code.count(c):
            bad(name, f"unbalanced {o}{c}: {code.count(o)} vs {code.count(c)}")
    for tok, why in ((r"&&", "&& is PS7-only"), (r"\|\|", "|| is PS7-only"), (r"\?\?", "?? is PS7-only"),
                     (r"\?\.", "?. is PS7-only"), (r"-Parallel\b", "-Parallel is PS7-only"), (r"\s\?\s[^\n]*\s:\s", "ternary operator is PS7-only")):
        for m in re.finditer(tok, code):
            line = code[:m.start()].count("\n") + 1 - extra_prefix.count("\n")
            bad(name, f"line {line}: {why}")
    # every try has catch/finally
    for m in re.finditer(r"\btry\s*\{", code):
        depth, i = 0, m.end() - 1
        while i < len(code):
            depth += code[i] == "{"
            depth -= code[i] == "}"
            if depth == 0:
                break
            i += 1
        if not re.match(r"\s*(catch|finally)\b", code[i + 1:]):
            bad(name, f"try near line {code[:m.start()].count(chr(10)) + 1 - extra_prefix.count(chr(10))} has no catch/finally")
    # define before use
    defs = {m.group(1).lower(): m.start() for m in re.finditer(r"^\s*function\s+([A-Za-z][\w-]*)", code, re.M)}
    for fn, pos in defs.items():
        for m in re.finditer(r"(?<![\w-])" + re.escape(fn) + r"(?![\w-])", code, re.I):
            if m.start() < pos and not re.search(r"function\s+$", code[max(0, m.start() - 12):m.start()]):
                bad(name, f"function {fn} used before it is defined (line {code[:m.start()].count(chr(10)) + 1 - extra_prefix.count(chr(10))})")
                break


def check_bat(path):
    raw = path.read_bytes()
    name = path.relative_to(ROOT).as_posix()
    if any(b > 127 for b in raw):
        bad(name, "contains non-ASCII characters")
    if raw.count(b"\r\n") != raw.count(b"\n"):
        bad(name, "not pure CRLF line endings")
    o = c = 0
    for ln in raw.decode("ascii", "replace").split("\r\n"):
        s = ln.strip().lower()
        if s.startswith(("echo", "rem ", "::", "title")) or "powershell" in s or "for /f" in s:
            continue
        o += ln.count("(")
        c += ln.count(")")
    if o != c:
        bad(name, f"unbalanced parentheses outside echo lines: ( {o} vs ) {c}")
    labels = {m.group(1).lower() for m in re.finditer(r"^:(\w+)", raw.decode("ascii", "replace"), re.M)}
    for m in re.finditer(r"goto\s+:(\w+)", raw.decode("ascii", "replace"), re.I):
        if m.group(1).lower() not in labels and m.group(1).lower() != "eof":
            bad(name, f"goto :{m.group(1)} has no label")


common = (ROOT / "tools" / "common.ps1")
for p in sorted(ROOT.glob("*.ps1")) + sorted((ROOT / "tools").glob("*.ps1")):
    pre = ""
    if p.name in ("publish.ps1", "push.ps1"):
        pre = common.read_bytes().decode("ascii", "replace").replace("\r\n", "\n") + "\n"
    check_ps(p, pre)
for p in sorted(ROOT.glob("*.bat")):
    check_bat(p)
print("\n".join(problems) if problems else "LINT OK: all .ps1 / .bat files pass.")
sys.exit(1 if problems else 0)
