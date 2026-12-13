"""Flask app: JSON API + the GUI. Served by waitress. Non-local clients need the LAN key."""
import io
import logging
import os
import re
import secrets
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_file
from werkzeug.utils import secure_filename

from core import config, logger, providers
from core.agent import tree
from core.version import VERSION

log = logging.getLogger("server")
LOCAL = ("127.0.0.1", "::1")


def mask(s):
    out = dict(s)
    out["has_key"] = bool(s.get("api_key"))
    out["api_key"] = ("\u2022\u2022\u2022\u2022" + s["api_key"][-4:]) if s.get("api_key") else ""
    return out


def lan_key():
    if config.LANKEY_F.exists():
        return config.LANKEY_F.read_text().strip()
    k = secrets.token_urlsafe(9)
    config.LANKEY_F.write_text(k)
    return k


def create_app(runner, router, store, lan_key=None):
    base = Path(__file__).parent
    app = Flask(__name__, template_folder=str(base / "templates"), static_folder=str(base / "static"))
    app.config["MAX_CONTENT_LENGTH"] = 512 * 1024 * 1024

    @app.before_request
    def guard():
        if request.remote_addr in LOCAL or lan_key is None and request.remote_addr in LOCAL:
            return
        if lan_key is None:
            log.warning("Blocked non-local request from %s (LAN mode is off)", request.remote_addr)
            abort(403)
        if (request.args.get("key") or request.cookies.get("ah_key")) != lan_key:
            log.warning("Blocked request from %s: bad/missing key", request.remote_addr)
            abort(403)

    @app.after_request
    def cookie(resp):
        if lan_key and request.args.get("key") == lan_key:
            resp.set_cookie("ah_key", lan_key, max_age=86400 * 365, httponly=True)
        return resp

    def project_or_404(pid):
        p = store.get(pid)
        if not p:
            abort(404)
        return p

    @app.route("/")
    def index():
        return render_template("index.html")

    @app.route("/api/bootstrap")
    def bootstrap():
        return jsonify(settings=config.get_settings(), slots=[mask(s) for s in config.get_slots()],
                       presets=providers.PRESETS, accounts=router.status(), projects=store.list(),
                       knowledge=sorted(f.name for f in config.KNOW.glob("*.md")), lan=bool(lan_key), version=VERSION)

    @app.route("/api/poll")
    def poll():
        pid, n, since = request.args.get("pid", ""), int(request.args.get("n", 0)), int(request.args.get("since", 0))
        out = {"projects": store.list(), "accounts": router.status(), "logs": logger.since(since)}
        p = store.get(pid) if pid else None
        if p:
            out["project"] = {"meta": store.meta(p), "total": len(p["messages"]), "messages": p["messages"][n:],
                              "running": runner.is_running(pid)}
        return jsonify(out)

    @app.route("/api/settings", methods=["POST"])
    def settings():
        return jsonify(config.save_settings(request.get_json(force=True)))

    # ---- accounts
    @app.route("/api/slots", methods=["POST"])
    def slots():
        old = {s["id"]: s for s in config.get_slots()}
        new = []
        for s in request.get_json(force=True)["slots"]:
            sid = s.get("id") or config.new_id()
            keep = old.get(sid, {})
            key = (s.get("api_key") or "").strip()
            if not key or key.startswith("\u2022"):
                key = keep.get("api_key", "")
            row = {"id": sid, "label": s.get("label") or s.get("model") or "Account", "kind": s.get("kind", "openai"),
                   "base_url": s.get("base_url", ""), "model": s.get("model", ""), "api_key": key,
                   "enabled": bool(s.get("enabled", True)), "max_tokens": int(s.get("max_tokens") or 0) or None}
            row = providers.normalize(row)
            row["max_tokens"] = int(s.get("max_tokens") or 0) or None
            if any(row.get(f) != keep.get(f) for f in ("kind", "base_url", "model", "api_key", "enabled")):
                router.clear(sid)  # edited account gets a fresh start
            logger.register_secret(row["api_key"])
            new.append(row)
        config.save_slots(new)
        log.info("Accounts saved: %s", [s["label"] for s in new])
        return jsonify(ok=True, slots=[mask(s) for s in new])

    @app.route("/api/slots/<sid>/test", methods=["POST"])
    def slot_test(sid):
        s = next((x for x in config.get_slots() if x["id"] == sid), None)
        if not s:
            abort(404)
        try:
            text = providers.call(s, [{"role": "user", "content": "Reply with the single word OK."}], "You are a test.", 60)
            router.clear(sid)
            return jsonify(ok=True, reply=text[:80])
        except Exception as e:
            log.warning("Test of %s failed: %s", s["label"], e)
            return jsonify(ok=False, error=str(e)[:400])

    @app.route("/api/models", methods=["POST"])
    def models():
        d = request.get_json(force=True)
        key = (d.get("api_key") or "").strip()
        if (not key or key.startswith("\u2022")) and d.get("id"):
            key = next((x.get("api_key", "") for x in config.get_slots() if x["id"] == d["id"]), "")
        slot = {"label": d.get("label", "account"), "kind": d.get("kind", "openai"), "base_url": d.get("base_url", ""), "api_key": key}
        try:
            return jsonify(ok=True, models=providers.list_models(slot))
        except Exception as e:
            log.warning("List models failed: %s", e)
            return jsonify(ok=False, error=str(e)[:500])

    @app.route("/api/cooldown/clear", methods=["POST"])
    def clear_cd():
        router.clear((request.get_json(silent=True) or {}).get("id"))
        return jsonify(ok=True)

    # ---- knowledge (requirements / preferences / tool structures)
    @app.route("/api/knowledge/<name>", methods=["GET", "PUT"])
    def knowledge(name):
        name = secure_filename(name)
        if not name.endswith(".md"):
            name += ".md"
        f = config.KNOW / name
        if request.method == "PUT":
            f.write_text(request.get_json(force=True).get("text", ""), encoding="utf-8")
            log.info("Knowledge file saved: %s", name)
            return jsonify(ok=True, name=name)
        return jsonify(name=name, text=f.read_text(encoding="utf-8") if f.exists() else "")

    # ---- projects
    @app.route("/api/projects", methods=["POST"])
    def new_project():
        d = request.get_json(force=True)
        if not (d.get("name") or "").strip():
            abort(400)
        return jsonify(store.create(d["name"].strip(), d.get("description", ""), (d.get("path") or "").strip() or None))

    @app.route("/api/projects/<pid>", methods=["PATCH", "DELETE"])
    def project_edit(pid):
        project_or_404(pid)
        if request.method == "DELETE":
            runner.stop(pid)
            store.delete(pid)
            return jsonify(ok=True)
        d = request.get_json(force=True)
        fields = {k: d[k] for k in ("name", "description", "auto_run") if k in d}
        return jsonify(store.update(pid, **fields))

    @app.route("/api/projects/<pid>/send", methods=["POST"])
    def send(pid):
        project_or_404(pid)
        text = (request.get_json(force=True).get("text") or "").strip()
        if text:
            store.add_message(pid, "user", text)
            log.info("USER message to %s: %s", pid[:4], text[:200])
        started = runner.start(pid)
        return jsonify(ok=True, started=started)

    @app.route("/api/projects/<pid>/resume", methods=["POST"])
    def resume(pid):
        project_or_404(pid)
        return jsonify(ok=True, started=runner.start(pid))

    @app.route("/api/projects/<pid>/stop", methods=["POST"])
    def stop(pid):
        runner.stop(pid)
        return jsonify(ok=True)

    @app.route("/api/projects/<pid>/upload", methods=["POST"])
    def upload(pid):
        p = project_or_404(pid)
        dest = Path(p["path"]) / "inputs"
        dest.mkdir(parents=True, exist_ok=True)
        saved = []
        for f in request.files.getlist("files"):
            name = secure_filename(f.filename) or "file"  # ASCII-only names (non-ASCII names break subprocess encoding)
            f.save(dest / name)
            saved.append(f"inputs/{name}")
            log.info("Uploaded %s into project %s", name, p["name"])
        if saved:
            store.add_message(pid, "user", "I added these files to the project: " + ", ".join(saved))
        return jsonify(ok=True, saved=saved)

    @app.route("/api/projects/<pid>/open", methods=["POST"])
    def open_folder(pid):
        p = project_or_404(pid)
        if os.name == "nt":
            os.startfile(p["path"])  # noqa
        return jsonify(ok=True, path=p["path"])

    @app.route("/api/projects/<pid>/files")
    def files(pid):
        return jsonify(tree=tree(project_or_404(pid)["path"], 300))

    @app.route("/api/qr")
    def qr():
        try:
            import qrcode
        except ImportError:
            abort(404)
        url = request.args.get("url", "")
        buf = io.BytesIO()
        qrcode.make(url).save(buf, format="PNG")
        buf.seek(0)
        return send_file(buf, mimetype="image/png")

    return app
