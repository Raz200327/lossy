"""Shared configuration, request limits, and credential verification."""

import hashlib
import os
import threading
import time
from collections import deque
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from fastapi.security import (
    APIKeyCookie,
    APIKeyHeader,
    HTTPAuthorizationCredentials,
    HTTPBearer,
)
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import JSONResponse

ROOT = Path(__file__).resolve().parent
STORAGE = Path(os.getenv("WEIGHTS_DIR", "./weights")).resolve()
PUBLIC = os.getenv("PUBLIC_URL", "http://localhost:8000").rstrip("/")
url = urlsplit(PUBLIC)
SECURE = url.scheme == "https"
if (
    not url.hostname
    or url.path
    or url.username
    or url.query
    or url.fragment
    or not (SECURE or (url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}))
):
    raise RuntimeError("PUBLIC_URL must be a public HTTPS origin or local HTTP origin")
COOKIE = "__Host-lossy" if SECURE else "lossy"
INVITE = os.getenv("SIGNUP_CODE", "")
if SECURE and len(INVITE) < 16:
    raise RuntimeError("Provide a private SIGNUP_CODE of at least 16 characters")
NTFY = os.getenv("NTFY_URL", "").rstrip("/")
if NTFY and (not NTFY.startswith("https://") or not urlsplit(NTFY).hostname):
    raise RuntimeError("NTFY_URL must be an HTTPS URL")
QUOTA = int(os.getenv("WEIGHT_QUOTA_GIB", "50")) * 1024**3
CHUNK = 4 * 1024**2
MAX_STEP = 9007199254740991
Metric = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_./ -]{0,79}$")]
Name = Annotated[str, Field(min_length=1, max_length=96, pattern=r"^[^\x00-\x1f\x7f]+$")]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


def digest(value: str):
    return hashlib.sha256(value.encode()).hexdigest()


class Guard:
    """Bound requests before FastAPI buffers them. Require same-origin UI writes."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request = Request(scope)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            limit = CHUNK if scope["path"].endswith("/chunk") else 1024**2
            h = request.headers
            if h.get("origin", PUBLIC) != PUBLIC or (
                not (h.get("authorization") or h.get("x-api-key")) and h.get("x-lossy") != "1"
            ):
                return await JSONResponse(
                    {"detail": "Invalid request origin or missing X-Lossy header."}, 403
                )(scope, receive, send)
            length = h.get("content-length")
            too_large = JSONResponse({"detail": "Payload too large. Send a smaller request."}, 413)
            if length is not None:
                if not length.isdigit() or len(length) > 12 or int(length) > limit:
                    return await too_large(scope, receive, send)
            else:
                # Empty DELETE and transfer-encoded requests can omit Content-Length.
                # Only buffer unframed bodies here, capped even if the peer streams forever.
                parts = bytearray()
                read = receive
                while True:
                    event = await read()
                    if event["type"] == "http.disconnect":
                        return
                    parts.extend(event.get("body", b""))
                    if len(parts) > limit:
                        return await too_large(scope, read, send)
                    if not event.get("more_body", False):
                        break
                replay = True

                async def buffered():
                    nonlocal replay
                    if replay:
                        replay = False
                        return {"type": "http.request", "body": bytes(parts), "more_body": False}
                    return await read()

                receive = buffered

        async def headers(message):
            if message["type"] == "http.response.start":
                message["headers"].extend(
                    [
                        (b"x-content-type-options", b"nosniff"),
                        (b"referrer-policy", b"no-referrer"),
                        (
                            b"content-security-policy",
                            b"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; form-action 'self'; base-uri 'none'; object-src 'none'",
                        ),
                        (
                            b"cache-control",
                            b"private, no-store"
                            if scope["path"].startswith("/api/")
                            else b"no-cache",
                        ),
                    ]
                )
            await send(message)

        return await self.app(scope, receive, headers)


def pool(request: Request):
    return request.app.state.pool


Pool = Annotated[object, Depends(pool)]


api_key = APIKeyHeader(name="X-API-Key", scheme_name="LossyKey", auto_error=False)
bearer = HTTPBearer(auto_error=False)
cookie = APIKeyCookie(name=COOKIE, scheme_name="DashboardSession", auto_error=False)


def identity(
    request: Request,
    db: Pool,
    key: Annotated[str | None, Depends(api_key)],
    auth: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    session_token: Annotated[str | None, Depends(cookie)],
) -> UUID:
    h = request.headers
    machine = "authorization" in h or "x-api-key" in h
    if machine:
        token = key or (auth.credentials if auth else None)
    else:
        token = session_token
    if token:
        with db.connection() as c:
            row = c.execute(
                """SELECT owner FROM credentials WHERE digest=%s
                AND (prefix IS NOT NULL)=%s AND (expires IS NULL OR expires>now())""",
                (digest(token), machine),
            ).fetchone()
        if row:
            request.state.machine = machine
            return row["owner"]
    raise HTTPException(401, "Sign in or supply a valid API key.")


Owner = Annotated[UUID, Depends(identity)]


def session(request: Request, user: Owner):
    if request.state.machine:
        raise HTTPException(403, "Sign in through the dashboard to manage your account.")
    return user


Session = Annotated[UUID, Depends(session)]


def get_project(c, uid, pid, lock=False):
    row = c.execute(
        "SELECT * FROM projects WHERE owner=%s AND id=%s" + (" FOR UPDATE" if lock else ""),
        (uid, pid),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Project not found.")
    return row


def clean(s):
    if not s or not s.strip():
        raise HTTPException(422, "Enter a name.")
    return s.strip()


# Single app process per Compose deployment. Put an edge rule in front of
# distributed installations. Never use client-supplied X-Forwarded-For.
buckets = {}
mutex = threading.Lock()


def throttle(request, action, email=""):
    now = time.monotonic()
    ip = request.headers.get("cf-connecting-ip") if SECURE else None
    ip = ip or (request.client.host if request.client else "local")
    with mutex:
        if len(buckets) > 5000:
            for key in list(buckets):
                if not buckets[key] or buckets[key][-1] < now - 300:
                    del buckets[key]
        for key, limit in [((action, ip), 60), ((action, ip, email), 12)]:
            if len(buckets) > 20000 and key not in buckets:
                raise HTTPException(429, "Too many requests. Try again later.")
            q = buckets.setdefault(key, deque())
            while q and q[0] < now - 300:
                q.popleft()
            if len(q) >= limit:
                raise HTTPException(429, "Too many attempts. Try again in five minutes.")
            q.append(now)
