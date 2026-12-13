#!/usr/bin/env python3
"""Secret / personal-data gate. Exit code 1 = something must NOT be published.

  python tools/check_secrets.py            scan exactly what git would upload (working tree)
  python tools/check_secrets.py --staged   scan what is staged for the next commit (used by the pre-commit hook)
  python tools/check_secrets.py --history  also scan old commits for keys

Real key formats ALWAYS block. Only the generic "password = ..." rule lets obvious placeholders pass.
Private words (names, brand, personal terms) are read from config/denylist.local.txt, which is git-ignored.
Values are masked to 4 characters. Standard library only."""
import argparse
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scan_engine as E  # noqa: E402


def now():
    return time.strftime("%H:%M:%S")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    ap.add_argument("--staged", action="store_true")
    ap.add_argument("--history", action="store_true")
    ap.add_argument("--words", default="")
    a = ap.parse_args()
    root = Path(a.root).resolve()
    if not root.is_dir():
        print(f"[{now()}] RESULT: CRASHED - project folder not found: {root}")
        return 2
    words = E.load_words(root, a.words)
    git = E.shutil.which("git")
    reader = None
    if a.staged:
        if not git:
            print(f"[{now()}] RESULT: BLOCKED - git not found, cannot read the staged files.")
            return 1
        rc, out, err = E.run([git, "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"], cwd=root)
        if rc != 0:
            print(f"[{now()}] RESULT: BLOCKED - git diff failed: {err.strip()[:200]}")
            return 1
        files = sorted(x for x in out.split("\0") if x)

        def reader(rel):  # scan the STAGED content, not the working copy
            rc2, o, _ = E.run([git, "show", ":" + rel], cwd=root)
            return o if rc2 == 0 else ""
        mode = "staged files"
    else:
        files, _, method = E.select_files(root)
        mode = f"upload set ({method})"
    if not a.staged and not files:  # an empty upload set means the file selection failed: never "pass" on nothing
        print(f"[{now()}] RESULT: CRASHED - found no files to scan in {root} (wrong folder?).")
        return 2
    print(f"[{now()}] Secret check on {len(files)} files - {mode}")
    print(f"[{now()}] Private words active: {len(words)}" + ("" if words else "  (none: add names to config\\denylist.local.txt to enable that check)"))
    findings, _ = E.scan(root, files, words, reader)
    blocks = sum(1 for v in findings.values() for x in v if x[1] == "BLOCK")
    warns = sum(1 for v in findings.values() for x in v if x[1] == "WARN")
    for rel in sorted(findings):
        grouped = {}
        for line, sev, rule, shown in findings[rel]:
            grouped.setdefault((sev, rule, shown), []).append(line)
        print(f"\n  {rel}")
        for (sev, rule, shown), ls in sorted(grouped.items(), key=lambda kv: (kv[0][0] != "BLOCK", kv[0][1])):
            where = ", ".join(f"line {l}" if l else "file" for l in ls[:6]) + (f" (+{len(ls) - 6} more)" if len(ls) > 6 else "")
            print(f"    [{sev}] {rule}  value={shown}  ({where})")
    bad_hist = []
    if a.history:
        h = E.scan_history(root)
        if h:
            bad_hist = h
            print("\n  GIT HISTORY PROBLEMS (rotate those keys!):")
            for x in h[:30]:
                print("    [BLOCK] " + x)
    total = blocks + len(bad_hist)
    print()
    if total:
        print(f"[{now()}] RESULT: BLOCKED - {blocks} blocking finding(s) in files, {len(bad_hist)} in history ({warns} warnings).")
        print("         Move secrets to environment variables / the git-ignored data folder, remove private files, then run again.")
        return 1
    print(f"[{now()}] RESULT: PASSED - nothing blocking ({warns} warning(s) to review).")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:  # a crash must never look like "BLOCKED" or "PASSED"
        import traceback
        traceback.print_exc()
        print(f"[{now()}] RESULT: CRASHED - the check itself failed (not a blocked file).")
        sys.exit(2)
