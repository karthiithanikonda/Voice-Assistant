"""Start the voice assistant.

    python voice_assistant.py              page and bar
    python voice_assistant.py --background start quietly, with only the bar
    python voice_assistant.py --no-bar     page only
    python voice_assistant.py --switch     turn it on or off, and start it when it is closed (Ctrl+Alt+N does this)
"""

import argparse
import json
import logging
import logging.handlers
import os
import socket
import sys
import threading
import time
import urllib.request


def answers(port: int) -> bool:
    """Whether the assistant is already running on this port."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/alive", timeout=2) as page:
            return json.load(page).get("app") == "nova"
    except (OSError, ValueError):
        return False


def in_use(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def switch(port: int) -> None:
    """Turn the running assistant on or off."""
    urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/switch", method="POST", headers={"X-Nova": "switch"}), timeout=5).close()


def set_up_logging() -> None:
    from nova.store import data_dir

    file = logging.handlers.RotatingFileHandler(data_dir() / "nova.log", maxBytes=500_000, backupCount=1, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[file], format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if sys.stdout is None:  # started without a window
        sys.stdout = sys.stderr = open(os.devnull, "w")  # noqa: SIM115


def main() -> int:
    options = argparse.ArgumentParser(description="Voice assistant for students")
    options.add_argument("--port", type=int, default=int(os.getenv("NOVA_PORT", "8020")))
    options.add_argument("--background", action="store_true", help="start without opening the page")
    options.add_argument("--no-bar", action="store_true", help="do not show the bar")
    options.add_argument("--switch", action="store_true", help="turn it on or off, and start it when it is closed")
    chosen = options.parse_args()
    running = in_use(chosen.port)
    if chosen.switch and running and answers(chosen.port):
        switch(chosen.port)
        return 0
    chosen.background |= chosen.switch

    # The rest takes a moment to load, and the keys must answer at once.
    import uvicorn

    from nova import web, windows
    from nova.server import create_app
    from nova.store import Store, data_dir

    set_up_logging()
    address = f"http://127.0.0.1:{chosen.port}"

    if running:
        if answers(chosen.port):
            if not chosen.background:
                web.open_url(address)
            return 0
        print(f"Another program uses port {chosen.port}. Try: python voice_assistant.py --port {chosen.port + 1}")
        return 1

    store = Store(data_dir() / "nova.db")
    if chosen.switch:
        store.set("enabled", True)
    bar = None

    def leave() -> None:
        server.should_exit = True
        if bar:
            bar.close()

    program = sys.executable.replace("python.exe", "pythonw.exe")
    here = os.path.abspath(__file__)
    has_key = windows.add_key(program, f'"{here}" --switch', os.path.dirname(here))
    command = f'"{program}" "{here}" --background'
    app = create_app(store, on_exit=leave, launch_command=command)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=chosen.port, log_config=None, timeout_graceful_shutdown=2))
    worker = threading.Thread(target=server.run, name="server")
    worker.start()
    while not server.started:
        if not worker.is_alive():
            print(f"The assistant could not start. See {data_dir() / 'nova.log'}")
            return 1
        time.sleep(0.1)
    print(f"\n  The assistant is running at {address}\n")
    if not chosen.background:
        web.open_url(address)

    if not chosen.no_bar:
        try:
            from nova.bar import Bar

            bar = Bar(app.state.hub, app.state.brain, store, open_page=lambda: web.open_url(address), quit_app=leave, own_keys=not has_key, listen=chosen.switch)
        except Exception:
            logging.exception("The bar could not start, so only the page is available")
    try:
        if bar:
            bar.run()
            server.should_exit = True
        while worker.is_alive():
            worker.join(0.5)
    except KeyboardInterrupt:
        server.should_exit = True
    return 0


if __name__ == "__main__":
    sys.exit(main())
