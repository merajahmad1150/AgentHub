"""Router: picks the first healthy slot (in your priority order), and when one hits a
limit it puts it on cooldown and continues the SAME conversation on the next slot."""
import logging
import threading
import time

from . import config, providers
from .errors import (AllLimited, AuthError, BadRequest, NoProviders, RateLimited,
                     Stopped, Transient)

log = logging.getLogger("router")


def fmt_wait(secs):
    secs = int(max(0, secs))
    h, r = divmod(secs, 3600)
    m, s = divmod(r, 60)
    return f"{h}h {m}m {s}s" if h else (f"{m}m {s}s" if m else f"{s}s")


class Router:
    def __init__(self):
        self.lock = threading.RLock()
        self.cool = config.read_json(config.COOL_F, {})
        self.last_slot = None

    # ---- slot helpers
    def slots(self):
        return [s for s in config.get_slots()
                if s.get("enabled", True) and (s.get("api_key") or s.get("kind") == "mock")]

    def _cooling(self, sid):
        c = self.cool.get(sid)
        return bool(c and c["until"] > time.time())

    def set_cooldown(self, sid, secs, reason):
        with self.lock:
            self.cool[sid] = {"until": time.time() + secs, "reason": reason[:300]}
            config.write_json(config.COOL_F, self.cool)

    def clear(self, sid=None):
        with self.lock:
            if sid:
                self.cool.pop(sid, None)
            else:
                self.cool.clear()
            config.write_json(config.COOL_F, self.cool)
        log.info("Cooldown cleared for %s", sid or "ALL slots")

    def any_available(self):
        return any(not self._cooling(s["id"]) for s in self.slots())

    def status(self):
        out = []
        now = time.time()
        for s in config.get_slots():
            c = self.cool.get(s["id"])
            cooling = bool(c and c["until"] > now)
            usable = s.get("enabled", True) and bool(s.get("api_key") or s.get("kind") == "mock")
            out.append({"id": s["id"], "label": s["label"], "state": "off" if not usable else ("cooling" if cooling else "ready"),
                        "wait": int(c["until"] - now) if cooling else 0, "reason": c["reason"] if cooling else "",
                        "active": s["id"] == self.last_slot})
        return out

    # ---- main entry
    def chat(self, messages, system, stop=None):
        timeout = config.get_settings()["request_timeout"]
        default_cd = config.get_settings()["default_cooldown"]
        bad = 0
        while True:
            if stop is not None and stop.is_set():
                raise Stopped()
            slots = self.slots()
            if not slots:
                raise NoProviders("No enabled accounts with an API key. Open Settings > Accounts.")
            avail = [s for s in slots if not self._cooling(s["id"])]
            if not avail:
                detail = "; ".join(f"{s['label']}: {self.cool[s['id']]['reason'][:160]}" for s in slots)
                limited = [s for s in slots if not self.cool[s["id"]]["reason"].startswith("AUTH/CONFIG")]
                if not limited:
                    raise AllLimited(time.time(), detail, config_problem=True)
                raise AllLimited(min(self.cool[s["id"]]["until"] for s in limited), detail)
            slot = avail[0]
            if self.last_slot != slot["id"]:
                log.warning("SWITCH ACCOUNT -> %s (%s) | previous=%s", slot["label"], slot["model"], self.last_slot)
                self.last_slot = slot["id"]
            for attempt in range(1, 4):
                t0 = time.time()
                try:
                    log.info("REQUEST -> %s | %d msgs | %d chars | attempt %d", slot["label"], len(messages),
                             sum(len(m["content"]) for m in messages) + len(system), attempt)
                    text = providers.call(slot, messages, system, timeout)
                    log.info("REPLY <- %s | %d chars | %.1fs", slot["label"], len(text), time.time() - t0)
                    return text, slot["label"]
                except RateLimited as e:
                    secs = max(5, e.retry_after or default_cd)
                    log.warning("LIMIT HIT on %s: cooldown %s. %s", slot["label"], fmt_wait(secs), e)
                    self.set_cooldown(slot["id"], secs, str(e))
                    break
                except AuthError as e:
                    log.error("SLOT NEEDS FIXING %s: %s (disabled for 6h)", slot["label"], e)
                    self.set_cooldown(slot["id"], 6 * 3600, "AUTH/CONFIG: " + str(e))
                    break
                except Transient as e:
                    log.warning("Transient error on %s (attempt %d/3): %s", slot["label"], attempt, e)
                    if attempt == 3:
                        self.set_cooldown(slot["id"], 45, "unstable: " + str(e))
                        break
                    time.sleep(2 * attempt)
                except BadRequest as e:
                    log.error("Request rejected by %s: %s", slot["label"], e)
                    self.set_cooldown(slot["id"], 10, "rejected: " + str(e))
                    bad += 1
                    if bad >= len(slots):
                        raise RuntimeError("Every account rejected the request: " + str(e))
                    break
