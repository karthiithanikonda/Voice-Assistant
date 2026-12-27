"""The web server behind the page. It only answers this computer, and only our own page."""

import asyncio
import contextlib
import json
import logging
import secrets
import threading
from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, ai, coding, files, web, windows
from .brain import Brain
from .store import DEFAULTS, Store
from .text import Reply

log = logging.getLogger("nova.server")
STATIC = Path(__file__).parent / "static"
PAGE_POLICY = (
    "default-src 'self'; img-src 'self' data: https:; style-src 'self' 'unsafe-inline'; connect-src 'self' ws://127.0.0.1:* ws://localhost:*; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'"
)
# The student's own page runs in a sandbox with no access to the assistant.
PREVIEW_POLICY = "sandbox allow-scripts allow-modals; default-src https: data: blob: 'unsafe-inline' 'unsafe-eval'"


class Hub:
    """Keeps the open pages, the bar and the reminders in touch with each other."""

    def __init__(self):
        self.pages: dict[WebSocket, bool] = {}  # page: whether it is in view
        self.loop: asyncio.AbstractEventLoop | None = None
        self.listeners: list = []  # the bar's callback
        self.ears = self.speaker = None  # the microphone and the voice of the bar

    def notify(self, event: dict) -> None:
        """Tell everyone. Can be called from any thread."""
        for listener in self.listeners:
            listener(event)
        if self.loop and self.loop.is_running():
            asyncio.run_coroutine_threadsafe(self._send(event), self.loop)

    async def _send(self, event: dict) -> None:
        for page in list(self.pages):
            with contextlib.suppress(RuntimeError, WebSocketDisconnect):
                await page.send_json(event)

    def changed(self) -> None:
        event = {"type": "presence", "open": len(self.pages), "visible": sum(self.pages.values())}
        for listener in self.listeners:
            listener(event)


class Say(BaseModel):
    text: str = Field(max_length=2000)
    aloud: bool = False  # the bar reads the answer out
    extra: str = Field("", max_length=30_000)


class Listening(BaseModel):
    on: bool | None = None  # None switches it
    quiet: bool = False  # only stop talking


class Words(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class Place(BaseModel):
    path: str = Field(max_length=1000)
    by: str = "type"


class Code(BaseModel):
    code: str = Field(max_length=100_000)


def create_app(store: Store, on_exit=lambda: None, launch_command: str = "") -> FastAPI:
    hub = Hub()
    token = secrets.token_urlsafe(24)
    stopping = threading.Event()

    def notices(given: dict[int, tuple]) -> dict[int, tuple]:
        """Windows gets the reminders when they change, so that it can show them while the assistant is closed or switched off."""
        now = datetime.now().isoformat(timespec="seconds")
        waiting = {row["id"]: (row["text"], row["due"], row["kind"]) for row in store.rows("SELECT * FROM reminders WHERE fired = 0 AND due > ? ORDER BY due", now)}
        gone = [number for number, (_, due, _) in given.items() if number not in waiting and due > now]
        if gone or any(given.get(number) != row for number, row in waiting.items()):
            times = [(text, datetime.fromisoformat(due) + timedelta(days=day)) for text, due, kind in waiting.values() for day in range(7 if kind.startswith("daily") else 1)]
            windows.set_notices([(text, moment.astimezone().isoformat()) for text, moment in times])
        return waiting

    def remind() -> None:
        given: dict[int, tuple] = {}
        while not stopping.wait(1):
            try:
                given = notices(given)
            except Exception:
                log.exception("Notifications failed")
            if not store.get("enabled"):
                continue  # they come as soon as it is switched on again
            try:
                due = store.rows("SELECT * FROM reminders WHERE fired = 0 AND due <= ? ORDER BY due", datetime.now().isoformat(timespec="seconds"))
                for row in due:
                    if row["kind"].startswith("daily"):
                        again = datetime.fromisoformat(row["due"])
                        while again <= datetime.now():
                            again += timedelta(days=1)
                        store.run("UPDATE reminders SET due = ? WHERE id = ?", again.isoformat(timespec="seconds"), row["id"])
                    else:
                        store.run("UPDATE reminders SET fired = 1 WHERE id = ?", row["id"])
                    late = (datetime.now() - datetime.fromisoformat(row["due"])).total_seconds() > 300
                    text = f"While I was off you missed this reminder: {row['text']}" if late else row["text"]
                    hub.notify({"type": "reminder", "id": row["id"], "kind": row["kind"], "text": text})
            except Exception:
                log.exception("Reminder check failed")

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        hub.loop = asyncio.get_running_loop()
        threading.Thread(target=remind, name="reminders", daemon=True).start()
        threading.Thread(target=windows.start_menu, name="start-menu", daemon=True).start()
        yield
        stopping.set()

    app = FastAPI(title="Nova", version=__version__, docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.hub, app.state.store, app.state.token = hub, store, token
    app.state.brain = brain = Brain(store, hub.notify)

    def ours(host: str) -> bool:
        return host.rsplit(":", 1)[0] in ("127.0.0.1", "localhost")

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # Another website must not be able to give commands to this computer.
        if not ours(request.headers.get("host", "")):
            return JSONResponse({"detail": "Unknown address"}, 403)
        if request.url.path.startswith("/api/") and not secrets.compare_digest(request.headers.get("x-token", ""), token):
            return JSONResponse({"detail": "The page is out of date. Please reload it."}, 401)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if not request.url.path.startswith("/static/vendor/"):
            response.headers["Cache-Control"] = "no-cache"
        response.headers.setdefault("Content-Security-Policy", PAGE_POLICY)
        return response

    @app.exception_handler(files.FileProblem)
    async def file_problem(request: Request, problem: files.FileProblem):
        return JSONResponse({"detail": str(problem)}, 400)

    @app.get("/", response_class=HTMLResponse)
    def page():
        return (STATIC / "index.html").read_text(encoding="utf-8").replace("{{token}}", token).replace("{{version}}", __version__)

    @app.get("/preview")
    def preview():
        return FileResponse(STATIC / "preview.html", headers={"Content-Security-Policy": PREVIEW_POLICY})

    @app.get("/alive")
    def alive():
        return {"app": "nova"}

    @app.post("/switch")
    def switch(request: Request):
        """For the keys Ctrl+Alt+N. Another website cannot send this header without being asked first, and it is never allowed."""
        if request.headers.get("x-nova") != "switch" or request.headers.get("origin"):
            raise HTTPException(403)
        store.set("enabled", not store.get("enabled"))
        if hub.speaker:
            hub.speaker.stop()
        hub.notify({"type": "settings"})
        return {"enabled": store.get("enabled")}

    @app.websocket("/ws")
    async def live(socket: WebSocket):
        origin = socket.headers.get("origin", "").removeprefix("http://")
        if not ours(origin) or not secrets.compare_digest(socket.query_params.get("token", ""), token):
            await socket.close(4401)
            return
        await socket.accept()
        hub.pages[socket] = True
        hub.changed()
        try:
            while True:
                message = json.loads(await socket.receive_text())
                hub.pages[socket] = bool(message.get("visible"))
                hub.changed()
        except (WebSocketDisconnect, ValueError, RuntimeError):
            pass
        finally:
            hub.pages.pop(socket, None)
            hub.changed()

    # Commands

    @app.post("/api/say")
    def say(body: Say):
        reply = brain.handle(body.text, body.extra)
        for listener in hub.listeners:
            listener({"type": "said", "text": reply.say or reply.show, "say": reply.say, "kind": reply.kind, "aloud": body.aloud})
        if reply.kind == "exit":
            threading.Timer(1.5, on_exit).start()
        return asdict(reply)

    @app.post("/api/voice")
    def voice(body: Listening):
        """Start or pause the microphone of the bar, which also hears while other windows are in front."""
        if not hub.ears:
            raise HTTPException(404, "The bar is not running.")
        if not store.get("enabled"):
            raise HTTPException(409, f"{brain.name} is switched off. Turn it on first.")
        hub.speaker.stop()
        if not body.quiet:
            hub.ears.turn(not hub.ears.on if body.on is None else body.on)
        return {"on": hub.ears.on}

    @app.get("/api/history")
    def history():
        return store.recent(60)

    @app.delete("/api/history")
    def forget():
        store.run("DELETE FROM history")
        return {"ok": True}

    # Planner

    @app.get("/api/planner")
    def planner():
        return {
            "tasks": store.rows("SELECT * FROM tasks ORDER BY done, id DESC LIMIT 200"),
            "notes": store.rows("SELECT * FROM notes ORDER BY id DESC LIMIT 200"),
            "reminders": store.rows("SELECT * FROM reminders WHERE fired = 0 ORDER BY due"),
        }

    @app.post("/api/tasks")
    def add_task(body: Words):
        return asdict(brain.add_task({"what": body.text}))

    @app.post("/api/tasks/{number}/toggle")
    def toggle_task(number: int):
        store.run("UPDATE tasks SET done = 1 - done WHERE id = ?", number)
        hub.notify({"type": "planner"})
        return {"ok": True}

    @app.post("/api/notes")
    def add_note(body: Words):
        return asdict(brain.add_note({"what": body.text}))

    @app.post("/api/reminders")
    def add_reminder(body: Words):
        return asdict(brain.handle(f"remind me to {body.text}"))

    @app.delete("/api/{table}/{number}")
    def remove(table: str, number: int):
        if table not in ("tasks", "notes", "reminders"):
            raise HTTPException(404)
        store.run(f"DELETE FROM {table} WHERE id = ?", number)
        hub.notify({"type": "planner"})
        return {"ok": True}

    # Folders and films

    @app.get("/api/places")
    def places():
        free, total = files.disk()
        found = {name: str(place) for name in files.KNOWN if (place := files.known(name)) and place.is_dir()}
        return {"places": found, "free": round(free), "total": round(total)}

    @app.get("/api/folder")
    def folder(path: str):
        return files.listing(Path(path))

    @app.post("/api/folder/open")
    def open_path(body: Place):
        files.show(Path(body.path))
        return {"ok": True}

    @app.post("/api/folder/arrange")
    def arrange(body: Place):
        planned = files.plan(Path(body.path), body.by if body.by in ("date", "name") else "type")
        return asdict(brain.offer_arrange(planned)) | {"plan": planned}

    @app.post("/api/folder/undo")
    def undo():
        return asdict(brain.undo(None))

    @app.get("/api/movies")
    def movies():
        return files.local_movies()

    @app.get("/api/movies/about")
    def movie(name: str):
        name = name[:120]
        try:
            article = web.look_up(name + " film")
        except ConnectionError:
            article = None
        return {
            "article": article,
            "links": {site: web.search_url(site, name) for site in ("justwatch", "netflix", "prime video", "hotstar", "imdb")},
            "trailer": web.search_url("youtube", name + " official trailer"),
        }

    # Code

    @app.post("/api/run")
    def run(body: Code):
        return coding.run_node(body.code)

    # Settings

    @app.get("/api/settings")
    def settings():
        return store.public_settings() | {"version": __version__, "windows": windows.WINDOWS, "ears": bool(hub.ears), "listening": bool(hub.ears and hub.ears.on), "ai_models": ai.MODELS, "ai_key_page": ai.KEY_PAGE}

    @app.put("/api/settings")
    def change(body: dict):
        for key, value in body.items():
            if key not in DEFAULTS or key == "ai_key" or type(value) is not type(DEFAULTS[key]) and not (isinstance(DEFAULTS[key], float) and isinstance(value, int)):
                raise HTTPException(400, f"Unknown setting: {key}")
            if isinstance(value, str):
                value = value.strip()[:60]
            if key == "assistant_name" and not (value and value.replace(" ", "").isalpha()):
                raise HTTPException(400, "The name can only have letters.")
            if key == "start_with_windows" and not windows.start_with_windows(value, launch_command):
                raise HTTPException(400, "This only works on Windows.")
            store.set(key, value)
        if body.get("enabled") is False and hub.speaker:
            hub.speaker.stop()
        hub.notify({"type": "settings"})
        return store.public_settings()

    @app.post("/api/key")
    def key(body: Words):
        result = ai.save_key(store, body.text)
        hub.notify({"type": "settings"})
        return result

    @app.delete("/api/key")
    def forget_key():
        store.set("ai_key", "")
        hub.notify({"type": "settings"})
        return {"ok": True}

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


__all__ = ["Reply", "create_app"]
