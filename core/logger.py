"""Logging: console + per-run file + in-memory ring for the GUI log panel.
Everything is DEBUG level, nothing is hidden. API keys are redacted."""
import collections
import itertools
import logging
import sys
import threading
import time
import traceback
from pathlib import Path

RING = collections.deque(maxlen=4000)
_seq = itertools.count(1)
_lk = threading.Lock()
_secrets = set()
LOG_FILE = None


def register_secret(s):
    if s and len(s) >= 6:
        _secrets.add(s)


def _redact(text):
    for s in _secrets:
        if s in text:
            text = text.replace(s, s[:3] + "***REDACTED***")
    return text


class RedactFilter(logging.Filter):
    def filter(self, record):
        try:
            msg = _redact(record.getMessage())
            record.msg, record.args = msg, ()
        except Exception:
            pass
        return True


class RingHandler(logging.Handler):
    def emit(self, r):
        try:
            msg = r.getMessage()
            if r.exc_info:
                msg += "\n" + "".join(traceback.format_exception(*r.exc_info))
            with _lk:
                RING.append({"id": next(_seq), "t": time.strftime("%H:%M:%S", time.localtime(r.created)),
                             "lvl": r.levelname, "src": r.name, "msg": msg})
        except Exception:
            pass


class ColorFormatter(logging.Formatter):
    COL = {"DEBUG": "\033[90m", "INFO": "\033[36m", "WARNING": "\033[33m", "ERROR": "\033[91m", "CRITICAL": "\033[95m"}

    def format(self, record):
        s = super().format(record)
        return f"{self.COL.get(record.levelname, '')}{s}\033[0m"


def since(n):
    with _lk:
        return [e for e in RING if e["id"] > n]


def setup(log_dir):
    global LOG_FILE
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    LOG_FILE = log_dir / time.strftime("agenthub_%Y%m%d_%H%M%S.log")
    fmt = "%(asctime)s.%(msecs)03d | %(levelname)-8s | %(threadName)-12s | %(name)-10s | %(message)s"
    datefmt = "%Y-%m-%d %H:%M:%S"
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(logging.DEBUG)
    fh = logging.FileHandler(LOG_FILE, encoding="utf-8")
    fh.setFormatter(logging.Formatter(fmt, datefmt))
    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(ColorFormatter(fmt, datefmt) if sys.stdout.isatty() else logging.Formatter(fmt, datefmt))
    rh = RingHandler()
    for h in (fh, ch, rh):
        h.addFilter(RedactFilter())
        root.addHandler(h)

    def _hook(t, v, tb):
        logging.getLogger("CRASH").critical("Unhandled exception", exc_info=(t, v, tb))
    sys.excepthook = _hook

    def _thook(args):
        logging.getLogger("CRASH").critical("Unhandled exception in thread %s", args.thread.name,
                                            exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
    threading.excepthook = _thook
    logging.getLogger("logger").info("Log file: %s", LOG_FILE)
    return LOG_FILE
