"""Projects and runs with independent training and test measurements."""

import json
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import Field, StrictFloat, model_validator

from .core import (
    MAX_STEP,
    NTFY,
    Metric,
    Model,
    Name,
    Owner,
    Pool,
    Session,
    clean,
    get_project,
)

router = APIRouter(prefix="/api/v1", tags=["Experiments"])
Phase = Literal["train", "test"]


class Alert(Model):
    phase: Phase = "test"
    metric: Metric = "accuracy"
    mode: Literal["max", "min"] = "max"


class Settings(Model):
    config: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def valid_config(self):
        raw = json.dumps(self.config, allow_nan=False)
        if len(raw) > 65536 or "\\u0000" in raw:
            raise ValueError("Configuration must be JSON under 64 KiB with no NUL characters.")
        return self


class Project(Settings):
    name: Name
    description: str = Field(default="", max_length=500, pattern=r"^[^\x00]*$")
    alert: Alert | None = None


class Run(Settings):
    name: Name


class Event(Model):
    phase: Phase = "train"
    step: int = Field(ge=0, le=MAX_STEP, strict=True)
    values: dict[Metric, StrictFloat] = Field(min_length=1, max_length=64)


class Batch(Model):
    events: list[Event] = Field(min_length=1, max_length=1000)


class Status(Model):
    status: Literal["running", "finished", "stopped", "failed"]


@router.get("/projects")
def projects(uid: Owner, db: Pool):
    with db.connection() as c:
        return c.execute(
            """SELECT p.*,
          (SELECT count(*) FROM runs WHERE project_id=p.id) AS run_count,
          (SELECT count(*) FROM weights WHERE project_id=p.id AND status='ready') AS weight_count
          FROM projects p WHERE p.owner=%s ORDER BY created_at DESC,id""",
            (uid,),
        ).fetchall()


@router.get("/projects/{pid}")
def project(pid: UUID, uid: Owner, db: Pool):
    with db.connection() as c:
        return get_project(c, uid, pid)


def fields(body):
    return (
        clean(body.name),
        body.description.strip(),
        Jsonb(body.config),
        Jsonb(body.alert.model_dump()) if body.alert else None,
    )


@router.post("/projects", status_code=201)
def create_project(body: Project, uid: Owner, db: Pool):
    try:
        with db.connection() as c:
            return c.execute(
                """INSERT INTO projects(name,description,config,alert,owner)
                     VALUES (%s,%s,%s,%s,%s) RETURNING *""",
                (*fields(body), uid),
            ).fetchone()
    except UniqueViolation:
        raise HTTPException(409, "You already have a project with this name.")


@router.patch("/projects/{pid}")
def edit_project(pid: UUID, body: dict, uid: Owner, db: Pool):
    from pydantic import ValidationError

    try:
        with db.connection() as c:
            old = get_project(c, uid, pid, True)
            defaults = {k: old[k] for k in Project.model_fields}
            new = Project.model_validate({**defaults, **body})
            return c.execute(
                """UPDATE projects SET name=%s,description=%s,config=%s,alert=%s
                                WHERE id=%s RETURNING *""",
                (*fields(new), pid),
            ).fetchone()
    except ValidationError:
        raise HTTPException(422, "Check the name, JSON configuration and alert fields.")
    except UniqueViolation:
        raise HTTPException(409, "You already have a project with this name.")


@router.delete("/projects/{pid}")
def delete_project(pid: UUID, uid: Owner, db: Pool):
    with db.connection() as c:
        if not c.execute("DELETE FROM projects WHERE id=%s AND owner=%s", (pid, uid)).rowcount:
            raise HTTPException(404, "Project not found.")
    return {"ok": True}


@router.get("/projects/{pid}/runs")
def runs(pid: UUID, uid: Owner, db: Pool):
    with db.connection() as c:
        get_project(c, uid, pid)
        return c.execute(
            "SELECT * FROM runs WHERE project_id=%s ORDER BY created_at DESC,id", (pid,)
        ).fetchall()


@router.post("/projects/{pid}/runs", status_code=201)
def start(pid: UUID, body: Run, uid: Owner, db: Pool):
    with db.connection() as c:
        project = get_project(c, uid, pid, True)
        config = {**project["config"], **body.config}
        return c.execute(
            """INSERT INTO runs(project_id,name,config) VALUES(%s,%s,%s)
                     RETURNING *""",
            (pid, clean(body.name), Jsonb(config)),
        ).fetchone()


def get_run(c, uid, rid):
    row = c.execute(
        """SELECT r.* FROM runs r JOIN projects p ON p.id=r.project_id
                      WHERE r.id=%s AND p.owner=%s""",
        (rid, uid),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Run not found.")
    return row


@router.get("/runs/{rid}")
def run(rid: UUID, uid: Owner, db: Pool):
    with db.connection() as c:
        return get_run(c, uid, rid)


@router.patch("/runs/{rid}")
def status(rid: UUID, body: Status, uid: Owner, db: Pool):
    with db.connection() as c:
        get_run(c, uid, rid)
        return c.execute(
            """UPDATE runs SET status=%s,updated_at=now(),
            ended_at=CASE WHEN %s='running' THEN NULL ELSE coalesce(ended_at,now()) END
            WHERE id=%s RETURNING *""",
            (body.status, body.status, rid),
        ).fetchone()


def add_record(c, uid, pid, rid, rule, summary, touched, cells):
    """Caller holds the project lock. Compare with the high/low before this batch."""
    if not rule:
        return
    phase, key, mode = rule["phase"], rule["metric"], rule["mode"]
    if (phase, key) not in touched:
        return
    result = summary[phase][key]
    other = c.execute(
        """SELECT min((summary #>> %s)::float8) AS lo,max((summary #>> %s)::float8) AS hi
                FROM runs WHERE project_id=%s""",
        ([phase, key, "min"], [phase, key, "max"], pid),
    ).fetchone()
    value = result[mode]
    prev = other["hi" if mode == "max" else "lo"]
    if prev is None:
        # A first batch can contain both the baseline and a later record.
        prev = next(v for (p, k, _), v in cells.items() if p == phase and k == key)
    if (mode == "max" and value <= prev) or (mode == "min" and value >= prev):
        return
    topic = c.execute("SELECT topic FROM users WHERE id=%s", (uid,)).fetchone()["topic"]
    pending = None
    delivery = "pending" if topic and NTFY else "in-app"
    if delivery == "pending":
        # Collapse bursts into the latest record within a 30-second window.
        pending = c.execute(
            """SELECT id,due FROM alerts WHERE run_id=%s AND phase=%s AND metric=%s
             AND mode=%s AND delivery='pending' AND attempts=0 ORDER BY id DESC LIMIT 1 FOR UPDATE""",
            (rid, phase, key, mode),
        ).fetchone()
        if pending:
            c.execute("UPDATE alerts SET delivery='in-app' WHERE id=%s", (pending["id"],))
    due = pending["due"] if delivery == "pending" and pending else None
    c.execute(
        """INSERT INTO alerts(run_id,phase,metric,mode,step,value,delivery,due)
       VALUES (%s,%s,%s,%s,%s,%s,%s,coalesce(%s,now()+interval '30 seconds'))""",
        (rid, phase, key, mode, result[mode + "_step"], value, delivery, due),
    )


@router.post("/runs/{rid}/metrics")
def log(rid: UUID, body: Batch, uid: Owner, db: Pool):
    """Append immutable scalar points. Identical retries are safe, conflicts roll back the batch."""
    cells = {}
    for event in body.events:
        for key, value in event.values.items():
            idx = (event.phase, key, event.step)
            if idx in cells and cells[idx] != value:
                raise HTTPException(409, "Multiple values for the same step and metric.")
            cells[idx] = value
    if len(cells) > 10000:
        raise HTTPException(422, "Send at most 10,000 scalar values per request.")
    with db.connection() as c:
        pid = get_run(c, uid, rid)["project_id"]
        project = get_project(c, uid, pid, True)
        row = c.execute("SELECT summary,status FROM runs WHERE id=%s FOR UPDATE", (rid,)).fetchone()
        summary = row["summary"]
        if row["status"] != "running":
            raise HTTPException(409, "This run has ended. Resume it before logging.")
        # One round trip for the batch. The before-image is visible to the final query.
        phases, metrics, steps = zip(*cells)
        result = c.execute(
            """WITH input AS (
            SELECT * FROM unnest(%s::text[],%s::text[],%s::bigint[],%s::float8[])
             AS v(phase,metric,step,value)
        ), added AS (
            INSERT INTO points(run_id,phase,metric,step,value)
            SELECT %s,phase,metric,step,value FROM input
            ON CONFLICT DO NOTHING RETURNING phase,metric,step,value
        )
        SELECT *,false AS conflict FROM added UNION ALL
        SELECT v.*,true FROM input v JOIN points p USING(phase,metric,step)
        WHERE p.run_id=%s AND p.value<>v.value""",
            (list(phases), list(metrics), list(steps), list(cells.values()), rid, rid),
        ).fetchall()
        touched = set()
        for item in result:
            if item["conflict"]:
                raise HTTPException(
                    409, "A different value already exists at this step. Use a new step or run."
                )
            phase, key, step, v = item["phase"], item["metric"], item["step"], item["value"]
            touched.add((phase, key))
            s = summary[phase].setdefault(
                key,
                {"step": -1, "count": 0, "min": v, "max": v, "min_step": step, "max_step": step},
            )
            if len(summary[phase]) > 64:
                raise HTTPException(422, "Limit each run to 64 metric names per phase.")
            s["count"] += 1
            if step > s["step"]:
                s.update(step=step, value=v)
            if v < s["min"]:
                s.update(min=v, min_step=step)
            if v > s["max"]:
                s.update(max=v, max_step=step)
        if touched:
            add_record(c, uid, pid, rid, project["alert"], summary, touched, cells)
            c.execute(
                "UPDATE runs SET summary=%s,updated_at=clock_timestamp() WHERE id=%s",
                (Jsonb(summary), rid),
            )
        return {"inserted": len(result)}


@router.get("/projects/{pid}/series")
def series(
    pid: UUID,
    uid: Owner,
    db: Pool,
    run: Annotated[list[UUID], Query(min_length=1, max_length=8)],
    limit: int = Query(600, ge=24, le=4000),
    phase: Phase | None = None,
    metric: Metric | None = None,
):
    """First, last and both extrema per bucket. Exact values and steps, no averaging."""
    with db.connection() as c:
        get_project(c, uid, pid)
        if (
            len(set(run))
            != c.execute(
                "SELECT count(*) AS n FROM runs WHERE project_id=%s AND id=ANY(%s)", (pid, run)
            ).fetchone()["n"]
        ):
            raise HTTPException(404, "Run not found.")
        rows = c.execute(
            """WITH ranked AS (
            SELECT run_id,phase,metric,step,value,
              ntile(%s) OVER (PARTITION BY run_id,phase,metric ORDER BY step) AS bucket
            FROM points WHERE run_id=ANY(%s) AND (%s::text IS NULL OR phase=%s)
               AND (%s::text IS NULL OR metric=%s)
        ), data AS (
            SELECT *,min(value) OVER w AS lo,max(value) OVER w AS hi,
                     min(step) OVER w AS first,max(step) OVER w AS last
            FROM ranked WINDOW w AS (PARTITION BY run_id,phase,metric,bucket)
        ), picked AS (
            SELECT DISTINCT ON (run_id,phase,metric,bucket,
             CASE WHEN step=first THEN 0 WHEN step=last THEN 1 WHEN value=lo THEN 2 ELSE 3 END)
             run_id,phase,metric,step,value FROM data
              WHERE step IN (first,last) OR value IN (lo,hi)
        ) SELECT run_id,phase,metric,json_agg(json_build_array(step,value) ORDER BY step) AS points
            FROM picked GROUP BY run_id,phase,metric ORDER BY phase DESC,metric""",
            (limit // 4, run, phase, phase, metric, metric),
        ).fetchall()
        return rows


@router.get("/runs/{rid}/history")
def history(
    rid: UUID,
    phase: Phase,
    metric: Metric,
    uid: Owner,
    db: Pool,
    after: int = Query(-1, ge=-1, le=MAX_STEP),
    limit: int = Query(1000, ge=1, le=10000),
):
    with db.connection() as c:
        get_run(c, uid, rid)
        return c.execute(
            """SELECT step,value,logged_at FROM points WHERE run_id=%s AND phase=%s
            AND metric=%s AND step>%s ORDER BY step LIMIT %s""",
            (rid, phase, metric, after, limit),
        ).fetchall()


@router.get("/alerts")
def alerts(uid: Session, db: Pool):
    with db.connection() as c:
        return c.execute(
            """SELECT a.*,r.name AS run,p.id AS project_id,p.name AS project FROM alerts a
         JOIN runs r ON r.id=a.run_id JOIN projects p ON p.id=r.project_id
         WHERE p.owner=%s ORDER BY a.id DESC LIMIT 100""",
            (uid,),
        ).fetchall()


@router.post("/alerts/read")
def read(uid: Session, db: Pool):
    with db.connection() as c:
        c.execute(
            """UPDATE alerts SET seen=true WHERE NOT seen AND run_id IN
        (SELECT r.id FROM runs r JOIN projects p ON p.id=r.project_id WHERE p.owner=%s)""",
            (uid,),
        )
    return {"ok": True}
