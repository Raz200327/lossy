import secrets
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, HTTPException, Request, Response
from psycopg.errors import UniqueViolation
from pydantic import EmailStr, Field

from .core import (
    COOKIE,
    INVITE,
    NTFY,
    QUOTA,
    SECURE,
    Model,
    Name,
    Pool,
    Session,
    clean,
    digest,
    throttle,
)

router = APIRouter(prefix="/api/v1", tags=["Account"])
hasher = PasswordHasher(time_cost=3, memory_cost=32768, parallelism=1)
dummy = hasher.hash(secrets.token_hex(24))


class Password(Model):
    password: str = Field(min_length=12, max_length=256)


class Login(Password):
    email: EmailStr


class Signup(Login):
    invite: str = Field(default="", max_length=256)


class Recovery(Login):
    code: str = Field(min_length=10, max_length=120)


class Key(Model):
    name: Name


class Push(Model):
    enabled: bool


def check(encoded, raw):
    try:
        return hasher.verify(encoded, raw)
    except VerificationError:
        return False


def set_session(c, user, response):
    token = secrets.token_urlsafe(32)
    c.execute(
        """INSERT INTO credentials(owner,digest,name,expires)
         VALUES(%s,%s,'Browser', now()+interval '14 days')""",
        (user, digest(token)),
    )
    response.set_cookie(
        COOKIE, token, secure=SECURE, httponly=True, samesite="strict", max_age=14 * 86400, path="/"
    )


@router.get("/info")
def info():
    return {"invite_required": bool(INVITE), "push": bool(NTFY)}


@router.post("/auth/register", status_code=201)
def register(body: Signup, request: Request, response: Response, db: Pool):
    email = body.email.lower()
    throttle(request, "signup", email)
    if INVITE and not secrets.compare_digest(body.invite.encode(), INVITE.encode()):
        raise HTTPException(403, "Enter the invitation code from your server administrator.")
    code = secrets.token_urlsafe(32)
    try:
        with db.connection() as c:
            uid = c.execute(
                """INSERT INTO users(email,password,recovery) VALUES (%s,%s,%s) RETURNING id""",
                (email, hasher.hash(body.password), digest(code)),
            ).fetchone()["id"]
            set_session(c, uid, response)
    except UniqueViolation:
        raise HTTPException(409, "Unable to register. Try signing in or recovering your account.")
    return {"recovery_code": code}


@router.post("/auth/login")
def login(body: Login, request: Request, response: Response, db: Pool):
    email = body.email.lower()
    throttle(request, "login", email)
    with db.connection() as c:
        row = c.execute(
            "SELECT id,password FROM users WHERE email=%s FOR SHARE", (email,)
        ).fetchone()
        if not check(row["password"] if row else dummy, body.password) or not row:
            raise HTTPException(401, "Incorrect email or password.")
        set_session(c, row["id"], response)
    return {"ok": True}


@router.post("/auth/recover")
def recover(body: Recovery, request: Request, response: Response, db: Pool):
    email = body.email.lower()
    throttle(request, "recovery", email)
    new = secrets.token_urlsafe(32)
    with db.connection() as c:
        row = c.execute(
            "SELECT id FROM users WHERE email=%s AND recovery=%s FOR UPDATE",
            (email, digest(body.code.strip())),
        ).fetchone()
        if not row:
            raise HTTPException(400, "The email and recovery code do not match.")
        c.execute(
            "UPDATE users SET password=%s,recovery=%s,topic=NULL WHERE id=%s",
            (hasher.hash(body.password), digest(new), row["id"]),
        )
        c.execute("DELETE FROM credentials WHERE owner=%s", (row["id"],))
        set_session(c, row["id"], response)
    return {"recovery_code": new}


@router.post("/auth/logout")
def logout(request: Request, response: Response, uid: Session, db: Pool):
    with db.connection() as c:
        c.execute(
            "DELETE FROM credentials WHERE owner=%s AND digest=%s AND prefix IS NULL",
            (uid, digest(request.cookies[COOKIE])),
        )
    response.delete_cookie(COOKIE, secure=SECURE, httponly=True, samesite="strict")
    return {"ok": True}


@router.get("/me")
def me(uid: Session, db: Pool):
    with db.connection() as c:
        row = c.execute(
            """SELECT email,topic,created_at,
           (SELECT coalesce(sum(size),0)::bigint FROM weights w JOIN projects p ON p.id=w.project_id
             WHERE p.owner=users.id) AS used FROM users WHERE id=%s""",
            (uid,),
        ).fetchone()
        if not row:
            raise HTTPException(401, "Sign in again.")
        return {**row, "push_url": NTFY, "quota": QUOTA}


@router.patch("/me/push")
def push(body: Push, uid: Session, db: Pool):
    if body.enabled and not NTFY:
        raise HTTPException(422, "The server administrator has not configured ntfy.")
    with db.connection() as c:
        topic = "lossy-tracker-" + secrets.token_hex(18) if body.enabled else None
        c.execute("UPDATE users SET topic=%s WHERE id=%s", (topic, uid))
        c.execute(
            """UPDATE alerts SET delivery='in-app' WHERE delivery='pending' AND run_id IN
          (SELECT r.id FROM runs r JOIN projects p ON r.project_id=p.id WHERE p.owner=%s)""",
            (uid,),
        )
        return {"topic": topic}


@router.delete("/me")
def delete_account(body: Password, uid: Session, request: Request, response: Response, db: Pool):
    throttle(request, "delete", uid)
    with db.connection() as c:
        row = c.execute("SELECT password FROM users WHERE id=%s FOR UPDATE", (uid,)).fetchone()
        if not row or not check(row["password"], body.password):
            raise HTTPException(403, "Incorrect password.")
        c.execute("DELETE FROM users WHERE id=%s", (uid,))
    response.delete_cookie(COOKIE, secure=SECURE, httponly=True, samesite="strict")
    return {"ok": True}


@router.get("/keys")
def keys(uid: Session, db: Pool):
    with db.connection() as c:
        return c.execute(
            """SELECT id,name,prefix,created_at FROM credentials
            WHERE owner=%s AND prefix IS NOT NULL ORDER BY created_at DESC""",
            (uid,),
        ).fetchall()


@router.post("/keys", status_code=201)
def make_key(body: Key, uid: Session, db: Pool):
    token = "lt_" + secrets.token_urlsafe(32)
    with db.connection() as c:
        key = c.execute(
            """INSERT INTO credentials(owner,name,prefix,digest) VALUES (%s,%s,%s,%s)
            RETURNING id,name,prefix,created_at""",
            (uid, clean(body.name), token[:10], digest(token)),
        ).fetchone()
    return {**key, "key": token}


@router.delete("/keys/{kid}")
def revoke(kid: UUID, uid: Session, db: Pool):
    with db.connection() as c:
        if not c.execute(
            "DELETE FROM credentials WHERE owner=%s AND id=%s AND prefix IS NOT NULL", (uid, kid)
        ).rowcount:
            raise HTTPException(404, "Key not found.")
    return {"ok": True}
