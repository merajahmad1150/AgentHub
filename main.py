"""AgentHub entry point."""
import argparse
import logging
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from core import config, logger  # noqa: E402
from core.version import VERSION  # noqa: E402


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


def free_port(host, port):
    for p in range(port, port + 30):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    raise RuntimeError("No free port found")


def open_browser(url, cfg):
    time.sleep(1.5)
    exe = cfg.get("browser_path")
    try:
        if exe and Path(exe).exists():
            subprocess.Popen([exe, f"--app={url}"])
        else:
            webbrowser.open(url)
    except Exception:
        logging.getLogger("main").exception("Could not open browser")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", action="store_true")
    ap.add_argument("--lan", action="store_true")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    config.ensure_dirs()
    logger.setup(config.LOGS)
    log = logging.getLogger("main")
    log.info("AgentHub v%s starting | python %s | %s", VERSION, sys.version.split()[0], sys.platform)
    for s in config.get_slots():
        logger.register_secret(s.get("api_key"))
    cfg = config.get_settings()

    mode = "lan" if args.lan else "local" if args.local else (cfg["net_mode"] if cfg["remember_choice"] and cfg["net_mode"] else None)
    if not mode:
        from ui import launcher
        mode, remember = launcher.ask(cfg)
        config.save_settings({"net_mode": mode if remember else cfg["net_mode"], "remember_choice": remember})
    log.info("Network mode: %s", mode)

    from core.agent import Runner
    from core.projects import Store
    from core.router import Router
    from ui.server import create_app, lan_key

    store, router = Store(), Router()
    runner = Runner(router, store)
    key = lan_key() if mode == "lan" else None
    app = create_app(runner, router, store, lan_key=key)
    host = "0.0.0.0" if mode == "lan" else "127.0.0.1"
    port = free_port(host, int(cfg["port"]))
    local_url = f"http://127.0.0.1:{port}/"
    runner.resume_pending()

    print("\n" + "=" * 70)
    print(f"  AgentHub v{VERSION} is running.   This PC: {local_url}")
    if mode == "lan":
        url = f"http://{lan_ip()}:{port}/?key={key}"
        print(f"  PHONE / TABLET (same Wi-Fi):  {url}")
        print("  The key in the address is your private password. Do not share it.")
        try:
            import qrcode
            q = qrcode.QRCode(border=1)
            q.add_data(url)
            q.make()
            q.print_ascii(invert=True)
            q.make_image().save(str(config.DATA / "phone_qr.png"))
            log.info("QR code also saved to data/phone_qr.png")
        except Exception as e:
            log.warning("QR code not shown: %s", e)
        log.warning("If Windows Firewall asks, allow Private networks.")
    print(f"  Log file: {logger.LOG_FILE}")
    print("  Close this window (or press Ctrl+C) to stop AgentHub.")
    print("=" * 70 + "\n")
    if not args.no_browser:
        threading.Thread(target=open_browser, args=(local_url, cfg), daemon=True).start()
    try:
        from waitress import serve
        log.info("Serving with waitress on %s:%s", host, port)
        serve(app, host=host, port=port, threads=8, ident="AgentHub")
    except ImportError:
        log.warning("waitress missing, using Flask dev server")
        app.run(host=host, port=port, threaded=True)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, SystemExit) as e:
        logging.getLogger("main").info("Exit: %r", e)
    except Exception:
        logging.getLogger("main").exception("FATAL crash in main")
        raise
