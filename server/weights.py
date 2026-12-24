"""Opaque checkpoints. Never import, deserialize or serve client paths."""

import hashlib
import os
from uuid import UUID

from fastapi import APIRouter, Body, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import Field

from .core import CHUNK, QUOTA, STORAGE, Model, Owner, Pool, get_project

router = APIRouter(prefix="/api/v1", tags=["Weights"])


class Upload(Model):
    name: str = Field(min_length=1, max_length=180, pattern=r"^[^/\\\x00-\x1f\x7f]+$")
    run_id: UUID | None = None
    size: int = Field(gt=0, le=2**53 - 1)
    sha256: str = Field(pattern="^[a-f0-9]{64}$")


def path(wid: UUID):
    return STORAGE / str(wid)


def find(c, uid, wid, lock=False):
    row = c.execute(
        """SELECT w.* FROM weights w JOIN projects p ON p.id=w.project_id
                  WHERE w.id=%s AND p.owner=%s"""
        + (" FOR UPDATE OF w" if lock else ""),
        (wid, uid),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Weights not found.")
    return row


@router.get("/projects/{pid}/weights")
def weights(pid: UUID, uid: Owner, db: Pool):
    with db.connection() as c:
        get_project(c, uid, pid)
        return c.execute(
            "SELECT * FROM weights WHERE project_id=%s ORDER BY created_at DESC", (pid,)
        ).fetchall()


@router.post("/projects/{pid}/weights")
def begin(pid: UUID, body: Upload, uid: Owner, db: Pool):
    if body.name.strip() in ("", ".", "..") or len(body.name.encode()) > 255:
        raise HTTPException(422, "Use a plain filename.")
    with db.connection() as c:
        c.execute("SELECT id FROM users WHERE id=%s FOR UPDATE", (uid,))
        get_project(c, uid, pid, True)
        if (
            body.run_id
            and not c.execute(
                "SELECT id FROM runs WHERE project_id=%s AND id=%s", (pid, body.run_id)
            ).fetchone()
        ):
            raise HTTPException(404, "Run not found.")
        args = (pid, body.run_id, body.name, body.size, body.sha256)
        existing = c.execute(
            """SELECT * FROM weights WHERE project_id=%s AND run_id IS NOT DISTINCT FROM %s
            AND name=%s AND size=%s AND sha256=%s FOR UPDATE""",
            args,
        ).fetchone()
        if existing and existing["status"] != "failed":
            return {**existing, "max_chunk": CHUNK}
        if existing:
            c.execute("DELETE FROM weights WHERE id=%s", (existing["id"],))
        reserved = c.execute(
            """SELECT coalesce(sum(size),0) AS used FROM weights w JOIN projects p
          ON p.id=w.project_id WHERE p.owner=%s""",
            (uid,),
        ).fetchone()
        if reserved["used"] + body.size > QUOTA:
            raise HTTPException(
                413,
                "Storage quota exceeded. Remove unneeded files or ask the host to raise the quota.",
            )
        row = c.execute(
            """INSERT INTO weights(project_id,run_id,name,size,sha256) VALUES(%s,%s,%s,%s,%s)
            RETURNING *""",
            args,
        ).fetchone()
    return {**row, "max_chunk": CHUNK}


@router.get("/weights/{wid}")
def inspect_weight(wid: UUID, uid: Owner, db: Pool):
    with db.connection() as c:
        return find(c, uid, wid)


@router.put("/weights/{wid}/chunk")
def append(
    wid: UUID,
    uid: Owner,
    db: Pool,
    offset: int,
    data: bytes = Body(media_type="application/octet-stream", min_length=1, max_length=CHUNK),
    x_chunk_sha256: str = Header(pattern="^[a-f0-9]{64}$"),
):
    if hashlib.sha256(data).hexdigest() != x_chunk_sha256:
        raise HTTPException(422, "Chunk checksum mismatch.")
    with db.connection() as c:
        w = find(c, uid, wid, True)
        end = offset + len(data)
        if offset < 0 or end > w["size"] or w["status"] == "failed":
            raise HTTPException(409, "Invalid offset, size or file state.")
        file = path(wid)
        # A timeout after commit may cause an identical PUT. Never append it twice.
        if end <= w["received"] and file.is_file():
            with file.open("rb") as f:
                f.seek(offset)
                if f.read(len(data)) == data:
                    return w
        if offset != w["received"] or w["status"] != "uploading":
            raise HTTPException(409, "Offset changed. Resume from the current received byte count.")
        if offset and (not file.is_file() or file.stat().st_size < offset):
            raise HTTPException(409, "Incomplete server file. Delete the upload and start again.")
        # A crash before commit can leave extra bytes beyond the DB offset.
        with file.open("r+b" if file.exists() else "w+b") as f:
            f.truncate(offset)
            f.seek(offset)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        return c.execute(
            """UPDATE weights SET received=%s,updated_at=now(),status=%s WHERE id=%s RETURNING *""",
            (end, "verifying" if end == w["size"] else "uploading", wid),
        ).fetchone()


@router.get("/weights/{wid}/download")
def download(wid: UUID, uid: Owner, db: Pool):
    with db.connection() as c:
        w = find(c, uid, wid)
    if w["status"] != "ready" or not path(wid).is_file():
        raise HTTPException(409, "The checkpoint is not ready to download.")
    return FileResponse(path(wid), filename=w["name"], media_type="application/octet-stream")


@router.delete("/weights/{wid}")
def discard(wid: UUID, uid: Owner, db: Pool):
    with db.connection() as c:
        find(c, uid, wid, True)
        c.execute("DELETE FROM weights WHERE id=%s", (wid,))
    return {"ok": True}


def housekeeping(db):
    """Restartable verification keeps hashing outside the tunnel request timeout."""
    with db.connection() as c:
        for row in c.execute(
            "SELECT id FROM discarded LIMIT 100 FOR UPDATE SKIP LOCKED"
        ).fetchall():
            path(row["id"]).unlink(missing_ok=True)
            c.execute("DELETE FROM discarded WHERE id=%s", (row["id"],))
        w = c.execute(
            "SELECT * FROM weights WHERE status='verifying' ORDER BY updated_at LIMIT 1"
        ).fetchone()
    if not w:
        return False
    try:
        with path(w["id"]).open("rb") as f:
            valid = (
                os.fstat(f.fileno()).st_size == w["size"]
                and hashlib.file_digest(f, "sha256").hexdigest() == w["sha256"]
            )
    except FileNotFoundError:
        valid = False
    with db.connection() as c:
        c.execute(
            "UPDATE weights SET status=%s,updated_at=now() WHERE id=%s AND status='verifying'",
            ("ready" if valid else "failed", w["id"]),
        )
    return True


def expire(db):
    with db.connection() as c:
        c.execute("DELETE FROM credentials WHERE expires<=now()")
        c.execute("""DELETE FROM weights WHERE status IN ('uploading','failed')
            AND updated_at<now()-interval '7 days'""")
