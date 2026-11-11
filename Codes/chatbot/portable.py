"""Authenticated loopback browser front end for the existing WBA engine."""
from __future__ import annotations

from contextlib import asynccontextmanager, contextmanager
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
import threading
import time
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

HERE = Path(__file__).resolve().parent
FINAL = {"completed", "failed", "stopped", "interrupted"}


class Busy(ValueError):
    pass


class Job:
    def __init__(self, chat_id, text):
        self.condition = threading.Condition(threading.RLock())
        self.stop = threading.Event()
        self.answer = None
        self.panel = None
        self.data = {"id": uuid.uuid4().hex, "chat_id": chat_id, "question": text,
                     "status": "running", "events": [], "approval": None, "created": time.time()}

    def emit(self, kind, record):
        with self.condition:
            self.data["events"].append({"kind": kind, "data": record})

    def show_panel(self, action, lines):
        self.panel = {"action": action, "lines": list(lines)}

    def ask(self, prompt):
        with self.condition:
            if self.stop.is_set():
                return ""
            self.data["approval"] = {"id": uuid.uuid4().hex, "prompt": prompt,
                                     **(self.panel or {"action": "Input required", "lines": []})}
            self.panel = None
            self.answer = None
            self.data["status"] = "waiting"
            self.condition.wait_for(lambda: self.answer is not None or self.stop.is_set())
            result = "" if self.stop.is_set() else self.answer
            self.answer = None
            self.data["approval"] = None
            self.data["status"] = "stopping" if self.stop.is_set() else "running"
            return result

    def respond(self, approval_id, answer):
        with self.condition:
            pending = self.data["approval"]
            if self.stop.is_set() or not pending or pending["id"] != approval_id or self.answer is not None:
                raise ValueError("This prompt has expired or was already answered.")
            self.answer = answer
            self.condition.notify_all()

    def cancel(self):
        with self.condition:
            if self.data["status"] not in FINAL:
                self.stop.set()
                self.data["status"] = "stopping"
                self.condition.notify_all()

    def view(self):
        with self.condition:
            return json.loads(json.dumps(self.data))


class Manager:
    def __init__(self, workspace, state, packs=None, session_factory=None, config=None):
        from wba_session import Session, configuration
        self.workspace = Path(workspace).resolve()
        self.packs = packs
        self.session_factory = session_factory or Session
        self.config = config if config is not None else configuration()
        self.read_configuration = configuration if config is None else lambda: self.config
        self.token = secrets.token_urlsafe(32)
        self.lock = threading.RLock()
        self.jobs = {}
        self.active = None
        self.thread = None
        self.closing = False
        state = Path(state)
        state.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.runtime_state = state
        self.path = state / (hashlib.sha256(str(self.workspace).encode()).hexdigest()[:24] + ".sqlite3")
        if self.path.is_symlink():
            raise ValueError("Chat history must not be a symbolic link.")
        with self.db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS chats (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
            for key, raw in db.execute("SELECT id, data FROM jobs").fetchall():
                job = json.loads(raw)
                if job["status"] not in FINAL:
                    job.update(status="interrupted", approval=None, error="The server stopped. Inspect any changed files before continuing; no operation was replayed.")
                    db.execute("UPDATE jobs SET data=? WHERE id=?", (json.dumps(job), key))
        if os.name != "nt":
            self.path.chmod(0o600)

    @contextmanager
    def db(self):
        connection = sqlite3.connect(self.path, timeout=30)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def read_chat(self, key):
        with self.db() as db:
            row = db.execute("SELECT data FROM chats WHERE id=?", (key,)).fetchone()
        if not row:
            raise KeyError("Chat not found")
        return json.loads(row[0])

    def save_chat(self, chat):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO chats VALUES (?, ?)", (chat["id"], json.dumps(chat)))

    def save_job(self, job):
        data = job.view()
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO jobs VALUES (?, ?)", (data["id"], json.dumps(data)))

    def list_chats(self):
        with self.db() as db:
            chats = [json.loads(row[0]) for row in db.execute("SELECT data FROM chats")]
        return [{k: chat[k] for k in ("id", "title", "updated")} for chat in sorted(chats, key=lambda c: c["updated"], reverse=True)]

    def job_view(self, key):
        with self.lock:
            if key in self.jobs:
                return self.jobs[key].view()
        with self.db() as db:
            row = db.execute("SELECT data FROM jobs WHERE id=?", (key,)).fetchone()
        if not row:
            raise KeyError("Task not found")
        return json.loads(row[0])

    def start(self, text, chat_id=None, host_enabled=False):
        if not text.strip():
            raise ValueError("Enter a message.")
        with self.lock:
            if self.closing or self.active:
                raise Busy("A task is still running. Finish or stop it first.")
            self.config = self.read_configuration()
            chat = self.read_chat(chat_id) if chat_id else {"id": uuid.uuid4().hex, "title": text.strip()[:80],
                    "messages": [], "chain": None, "configuration": self.config, "updated": time.time()}
            if chat["configuration"] != self.config:
                raise ValueError("Gateway settings changed. Start a new chat; the previous transcript is still available.")
            chat["messages"].append({"role": "user", "text": text})
            chat["updated"] = time.time()
            job = Job(chat["id"], text)
            job.data["host_enabled"] = host_enabled
            self.save_chat(chat)
            self.save_job(job)
            self.jobs[job.data["id"]] = job
            self.active = job.data["id"]
            self.thread = threading.Thread(target=self.run, args=(job, chat), daemon=True, name="gld-chat-turn")
            self.thread.start()
            return job.view()

    def run(self, job, chat):
        session = None
        outcome = {"status": "failed"}
        try:
            session = self.session_factory(self.workspace, self.packs, job.emit, job.ask, job.show_panel,
                                           job.stop.is_set, runtime_state=self.runtime_state,
                                           host_enabled=job.data.get("host_enabled", False))
            if self.read_configuration() != chat["configuration"]:
                raise ValueError("Gateway settings changed during sign-in. Start a new chat.")
            session.restore(chat["chain"])
            if job.stop.is_set():
                raise InterruptedError()
            answer = session.run(job.data["question"])
            if job.stop.is_set():
                raise InterruptedError()
            chat["messages"].append({"role": "assistant", "text": answer})
            outcome = dict(status="completed", answer=answer, usage=session.usage())
        except Exception as exc:
            stopped = job.stop.is_set()
            error = ("Stopped. Completed file changes remain; check their results before continuing." if stopped else
                     f"The task could not finish ({type(exc).__name__}). Check GLD gateway setup and network access. No fallback was attempted.")
            chat["messages"].append({"role": "error", "text": error})
            outcome = dict(status="stopped" if stopped else "failed", error=error)
        finally:
            # Save the engine's pending-call state too: its repair mechanism
            # answers interrupted calls rather than blindly executing them again.
            with self.lock:
                try:
                    if session:
                        chat["chain"] = session.snapshot()
                    chat["updated"] = time.time()
                    self.save_chat(chat)
                    with job.condition:
                        job.data.update(outcome)
                    self.save_job(job)
                except Exception:
                    with job.condition:
                        job.data.update(status="failed", error="The transcript could not be saved. Check available disk space before continuing. Completed file changes were not undone.")
                finally:
                    self.active = None

    def close(self):
        with self.lock:
            self.closing = True
            if self.active:
                self.jobs[self.active].cancel()
        if self.thread:
            self.thread.join(timeout=2)


class Message(BaseModel):
    text: str = Field(min_length=1)
    chat_id: str | None = None
    host_enabled: bool = False


class Answer(BaseModel):
    approval_id: str
    answer: str


def create_app(workspace, state, *, origin, packs=None, session_factory=None, config=None):
    manager = Manager(workspace, state, packs, session_factory, config)

    @asynccontextmanager
    async def lifespan(app):
        yield
        manager.close()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.manager = manager

    @app.middleware("http")
    async def protect(request: Request, call_next):
        if str(request.base_url).rstrip("/") != origin or request.headers.get("origin", origin) != origin:
            return JSONResponse({"detail": "Origin not allowed"}, status_code=403)
        if request.url.path.startswith("/api/"):
            supplied = request.headers.get("authorization", "")
            if not hmac.compare_digest(supplied.encode(), ("Bearer " + manager.token).encode()):
                return JSONResponse({"detail": "Open the link printed by wba-chat."}, status_code=401)
        response = await call_next(request)
        response.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer", "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
        return response

    @app.exception_handler(KeyError)
    async def missing(request, error):
        return JSONResponse({"detail": "Not found"}, status_code=404)

    @app.exception_handler(ValueError)
    async def invalid(request, error):
        return JSONResponse({"detail": str(error)}, status_code=409 if isinstance(error, Busy) else 400)

    @app.get("/api/status")
    def status():
        configuration = manager.read_configuration()
        return {"workspace": str(manager.workspace), "model": configuration["model"],
                "sign_in": configuration["sign_in"], "api": configuration["api"], "active": manager.active}

    @app.get("/api/chats")
    def chats():
        return manager.list_chats()

    @app.get("/api/chats/{key}")
    def chat(key: str):
        record = manager.read_chat(key)
        return {k: v for k, v in record.items() if k not in {"chain", "configuration"}}

    @app.post("/api/messages")
    def send(message: Message):
        return manager.start(message.text, message.chat_id, message.host_enabled)

    @app.get("/api/tasks/{key}")
    def task(key: str):
        return manager.job_view(key)

    @app.post("/api/tasks/{key}/stop")
    def stop(key: str):
        if key not in manager.jobs:
            raise HTTPException(409, "This task is not running in this server.")
        manager.jobs[key].cancel()
        return manager.jobs[key].view()

    @app.post("/api/tasks/{key}/answer")
    def answer(key: str, body: Answer):
        if key not in manager.jobs:
            raise HTTPException(409, "This prompt expired.")
        manager.jobs[key].respond(body.approval_id, body.answer)
        return {"accepted": True}

    @app.get("/")
    def index():
        return FileResponse(HERE / "web/index.html")

    app.mount("/static", StaticFiles(directory=HERE / "web"), name="static")
    app.mount("/vendor", StaticFiles(directory=HERE / "mac/static/vendor"), name="vendor")
    return app
