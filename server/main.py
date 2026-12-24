import logging
import os
import threading
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from . import accounts, experiments, weights
from .core import NTFY, ROOT, STORAGE, Guard, Pool

logger = logging.getLogger("lossy")


def notify(db):
    if not NTFY:
        return False
    with db.connection() as c:
        a = c.execute("""SELECT a.*,r.name AS run,p.name AS project,u.topic FROM alerts a
            JOIN runs r ON r.id=a.run_id JOIN projects p ON p.id=r.project_id JOIN users u ON u.id=p.owner
            WHERE delivery='pending' AND due<=now() ORDER BY due LIMIT 1 FOR UPDATE OF a SKIP LOCKED""").fetchone()
        if not a:
            return False
        status = "in-app"
        if a["topic"]:
            msg = (
                f"{a['project']} / {a['run']}\nNew {a['phase']} {a['metric']} {a['mode']}"
                f" of {a['value']:.7g} at step {a['step']}."
            )
            try:
                httpx.post(
                    NTFY + "/" + a["topic"],
                    content=msg.encode(),
                    headers={"Title": "lossy record"},
                    timeout=6,
                    follow_redirects=False,
                ).raise_for_status()
                status = "sent"
            except httpx.HTTPError:
                status = "failed" if a["attempts"] >= 4 else "pending"
                logger.warning("Push delivery failed for alert %s", a["id"])
        c.execute(
            """UPDATE alerts SET delivery=%s,attempts=attempts+1,
                due=now()+interval '1 minute'*(attempts+1) WHERE id=%s""",
            (status, a["id"]),
        )
    return True


def loop(db, stop, task, delay):
    while not stop.is_set():
        try:
            if task(db):
                continue
        except Exception:
            logger.exception("Background job %s failed", task.__name__)
        stop.wait(delay)


@asynccontextmanager
async def lifespan(app):
    STORAGE.mkdir(parents=True, exist_ok=True)
    db = ConnectionPool(
        os.environ["DATABASE_URL"],
        min_size=1,
        max_size=12,
        open=False,
        kwargs={"row_factory": dict_row, "options": "-c timezone=UTC"},
    )
    db.open(wait=True, timeout=30)
    app.state.pool = db
    try:
        with db.connection() as c:
            c.execute("SELECT pg_advisory_xact_lock(84712031)")
            c.execute((ROOT / "schema.sql").read_text())
        stop = threading.Event()
        tasks = [(weights.housekeeping, 1), (weights.expire, 3600)]
        if NTFY:
            tasks.append((notify, 4))
        threads = [
            threading.Thread(target=loop, args=(db, stop, task, delay), daemon=True)
            for task, delay in tasks
        ]
        for thread in threads:
            thread.start()
        try:
            yield
        finally:
            stop.set()
            for thread in threads:
                thread.join(timeout=8)
    finally:
        db.close()


app = FastAPI(
    title="lossy",
    version="1.0.0",
    description="Use an X-API-Key header or bearer token for Experiments and Weights. "
    "Account settings, credentials and notification history require a browser session. "
    "Browser writes require X-Lossy: 1.",
    docs_url=None,
    redoc_url=None,
    lifespan=lifespan,
)
app.add_middleware(Guard)
for group in (accounts, experiments, weights):
    app.include_router(group.router)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc):
    # Do not echo passwords, tokens or binary payloads in error responses.
    e = exc.errors()[0]
    where = " / ".join(str(s) for s in e["loc"] if s != "body") or "request"
    return JSONResponse({"detail": f"{where}: {e['msg']}"}, 422)


@app.get("/healthz", include_in_schema=False)
def health(db: Pool):
    with db.connection() as c:
        c.execute("SELECT 1")
    return {"ok": True}


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(ROOT / "static" / "index.html")


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
