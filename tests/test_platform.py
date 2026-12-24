"""End-to-end tests against a disposable PostgreSQL DB and real local HTTP."""

import hashlib
import os
import secrets
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import httpx
import lossy_tracker as lossy
import pytest
import uvicorn

if os.environ.get("LOSSY_TEST_DB") != "1":
    pytest.skip("Use the isolated compose.test.yaml stack.", allow_module_level=True)
os.environ["NTFY_URL"] = ""
from server import main
from server.core import STORAGE

PASSWORD = "stateful-example-01"
INVITE = os.environ["SIGNUP_CODE"]


@pytest.fixture(scope="module")
def base():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    host, port = sock.getsockname()
    server = uvicorn.Server(uvicorn.Config(main.app, log_level="warning", access_log=False))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if server.started:
                break
            time.sleep(0.05)
        assert server.started
        yield f"http://{host}:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=20)
        sock.close()


def account(base):
    client = httpx.Client(
        trust_env=False, base_url=base + "/api/v1/", headers={"X-Lossy": "1"}, timeout=30
    )
    email = secrets.token_hex(6) + "@example.com"
    r = client.post("auth/register", json={"email": email, "password": PASSWORD, "invite": INVITE})
    assert r.status_code == 201, r.text
    key = client.post("keys", json={"name": "workstation"}).raise_for_status().json()
    return client, email, r.json()["recovery_code"], key


def wait_for(fn, seconds=8):
    for _ in range(int(seconds * 10)):
        if fn():
            return
        time.sleep(0.1)
    pytest.fail("Timed out waiting for background task")


@pytest.fixture()
def user(base):
    c, _, _, key = account(base)
    with lossy.Client(url=base, key=key["key"]) as sdk:
        yield c, sdk
    c.close()


def test_account_and_recovery(base):
    c, email, code, k = account(base)
    with (
        closing(c),
        httpx.Client(trust_env=False, base_url=c.base_url, headers={"X-Lossy": "1"}) as other,
    ):
        assert other.post("auth/login", json={"email": email, "password": PASSWORD}).is_success
        assert (
            other.post(
                "projects", headers={"origin": "https://unrelated.example"}, json={"name": "A"}
            ).status_code
            == 403
        )
        assert c.get("keys", headers={"X-API-Key": k["key"]}).status_code == 403
        assert k["key"] not in c.get("keys").text
        assert c.get("projects", headers={"Authorization": "Bearer " + k["key"]}).is_success
        assert c.delete("keys/" + k["id"]).is_success
        assert c.get("projects", headers={"X-API-Key": k["key"]}).status_code == 401
        key = c.post("keys", json={"name": "laptop"}).json()["key"]
        assert c.post("auth/logout", json={}).is_success
        assert c.get("me").status_code == 401
        body = {"email": email, "password": "another-strong-secret", "code": code}
        assert c.post("auth/recover", json=body).json()["recovery_code"] != code
        assert c.post("auth/recover", json=body).status_code == 400
        assert other.get("me").status_code == 401
        assert other.get("projects", headers={"X-API-Key": key}).status_code == 401
        assert c.request("DELETE", "me", json={"password": PASSWORD}).status_code == 403
        assert c.request("DELETE", "me", json={"password": body["password"]}).is_success
        assert (
            c.post("auth/login", json={"email": email, "password": body["password"]}).status_code
            == 401
        )


def test_projects_runs_alerts_and_snapshots(user):
    c, sdk = user
    p = sdk.project(
        "A",
        create=True,
        config={"lr": 0.1, "layers": 3},
        alert={"metric": "accuracy", "phase": "test", "mode": "max"},
    )
    with sdk.init("A", name="V1", config={"lr": 0.2}) as r:
        assert r.config == {"layers": 3, "lr": 0.2}
        sdk.update_project(p["id"], config={"layers": 6})
        assert c.get("runs/" + r.id).json()["config"] == r.config
        r.log({"accuracy": 0.99, "loss": 0.15})
        for v in [0.2, 0.1, 0.3, 0.3]:
            r.test({"accuracy": v})
        assert len(c.get("alerts").json()) == 1
        assert c.get("alerts").json()[0]["value"] == 0.3
        c.post("alerts/read", json={}).raise_for_status()
        assert c.get("alerts").json()[0]["seen"]
    with sdk.init("A", name="V2") as b:
        assert b.config == {"layers": 6}
        b.test({"accuracy": 0.25})
        b.test({"accuracy": 0.4})
    assert len(c.get("alerts").json()) == 2
    with sdk.init("A", resume=r.id) as resumed:
        resumed.test({"loss": 0.25})
    assert next(sdk.history(r.id, "loss", "test"))["step"] == 4
    assert c.get("runs/" + r.id).json()["status"] == "finished"
    sdk.update_project(p["id"], name="B")
    sdk.delete_project(p["id"])
    assert not sdk.projects()
    assert c.get("alerts").json() == []


def test_conflicts_and_sampling(user):
    c, sdk = user
    with sdk.init("series") as r:
        data = [
            {"step": i, "values": {"loss": 55 if i == 1 else (-4 if i == 2 else 1)}}
            for i in range(1000)
        ]
        assert r.log_many(data)["inserted"] == 1000
        assert r.log_many(data)["inserted"] == 0
        with pytest.raises(lossy.LossyError) as conflict:
            r.log_many([{"values": {"loss": 7}, "step": 0}, {"values": {"loss": 9}, "step": 1001}])
        assert conflict.value.status == 409
        with pytest.raises(ValueError):
            r.test({"accuracy": float("nan")})
        pts = c.get(f"projects/{r.project_id}/series?run={r.id}&limit=24").json()[0]["points"]
        assert (
            len(pts) <= 24
            and [1, 55] in pts
            and [2, -4] in pts
            and pts[0][0] == 0
            and pts[-1][0] == 999
        )
        assert len(list(sdk.history(r.id, "loss"))) == 1000


def test_concurrent_writers(user):
    c, sdk = user
    with sdk.init("race") as r:

        def send(step):
            return c.post(
                "runs/" + r.id + "/metrics",
                json={"events": [{"step": step, "values": {"loss": step}}]},
            ).raise_for_status()

        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(send, range(25)))
        m = c.get("runs/" + r.id).json()["summary"]["train"]["loss"]
        assert m["count"] == 25 and m["step"] == 24 and m["min"] == 0 and m["max"] == 24


def test_ownership_and_cascade(base, user, tmp_path):
    c, sdk = user
    stranger, _, _, k = account(base)
    with closing(stranger), sdk.init("Private") as r:
        f = tmp_path / "best.pt"
        f.write_bytes(secrets.token_bytes(1000))
        w = r.save(f)
        pid = r.project_id
        for resource in [
            f"projects/{pid}",
            f"projects/{pid}/weights",
            f"projects/{pid}/runs",
            f"runs/{r.id}",
            f"weights/{w['id']}",
            f"weights/{w['id']}/download",
        ]:
            assert stranger.get(resource).status_code == 404
        assert stranger.delete(f"projects/{pid}").status_code == 404
        assert (
            stranger.post(
                "runs/" + r.id + "/metrics", json={"events": [{"step": 1, "values": {"loss": 5}}]}
            ).status_code
            == 404
        )
        assert stranger.delete("weights/" + w["id"]).status_code == 404
        assert c.delete("keys/" + k["id"]).status_code == 404
        assert stranger.get("projects").json() == []
    assert c.request("DELETE", "me", json={"password": PASSWORD}).is_success
    wait_for(lambda: not (STORAGE / w["id"]).exists())
    assert c.get("runs/" + r.id).status_code == 401


def test_chunk_retry_resume_and_range(user, tmp_path, monkeypatch):
    c, sdk = user
    with sdk.init("large") as r:
        f = tmp_path / "large.safetensors"
        data = secrets.token_bytes(5 * 1024**2 + 17)
        f.write_bytes(data)
        with pytest.raises(InterruptedError):
            r.save(f, progress=lambda *a: (_ for _ in ()).throw(InterruptedError()))
        prior = sdk.weights(r.project_id)[0]
        assert prior["received"] == 4 * 1024**2
        assert c.get("weights/" + prior["id"] + "/download").status_code == 409
        req = sdk._http.request
        seen = []

        def proxy(method, path, **kw):
            if method == "PUT":
                size = len(kw["content"])
                seen.append(size)
                if size > 300000:
                    return httpx.Response(413, text="Smaller chunks required.")
            return req(method, path, **kw)

        monkeypatch.setattr(sdk._http, "request", proxy)
        w = r.save(f)
        assert w["id"] == prior["id"] and w["status"] == "ready" and min(seen) < 300000 < max(seen)
        assert r.save(f)["id"] == w["id"]
        dest = tmp_path / "retrieved"
        (tmp_path / ("retrieved." + w["sha256"][:16] + ".part")).write_bytes(data[:3333])
        assert sdk.download(w["id"], dest).read_bytes() == data
        partial = c.get("weights/" + w["id"] + "/download", headers={"Range": "bytes=10-250"})
        assert partial.status_code == 206 and partial.content == data[10:251]
        assert c.delete("weights/" + w["id"]).is_success
        wait_for(lambda: not (STORAGE / w["id"]).exists())


def test_checksum_offset_and_duplicate_chunks(user):
    c, sdk = user
    p = sdk.project("corrupt", create=True)
    path = "projects/" + p["id"] + "/weights"
    wrong = "0" * 64
    meta = {"name": "../bad", "sha256": wrong, "size": 6}
    assert c.post(path, json=meta).status_code == 422
    meta["name"] = "best.pt"
    wid = c.post(path, json=meta).json()["id"]

    def put(offset, data, checksum=None):
        return c.put(
            f"weights/{wid}/chunk?offset={offset}",
            content=data,
            headers={
                "Content-Type": "application/octet-stream",
                "X-Chunk-SHA256": checksum or hashlib.sha256(data).hexdigest(),
            },
        )

    assert put(0, b"123", wrong).status_code == 422
    assert put(1, b"123").status_code == 409
    assert put(0, b"123").json()["received"] == 3
    assert put(0, b"123").json()["received"] == 3
    assert put(0, b"456").status_code == 409
    assert put(3, b"456").json()["status"] == "verifying"
    wait_for(lambda: c.get("weights/" + wid).json()["status"] == "failed")
    assert c.get("weights/" + wid + "/download").status_code == 409
    assert c.post(path, json=meta).json()["id"] != wid


def test_push_delivery_uses_own_private_topic(user, monkeypatch):
    from server import accounts, experiments

    c, sdk = user
    for mod in [experiments, accounts, main]:
        monkeypatch.setattr(mod, "NTFY", "https://notifications.example.com")
    topic = c.patch("me/push", json={"enabled": True}).json()["topic"]
    sdk.project("records", create=True, alert={"metric": "loss", "phase": "train", "mode": "min"})
    with sdk.init("records") as r:
        for x in [4, 3, 2]:
            r.log({"loss": x})
    out = []

    def fake_post(url, **kw):
        out.append((url, kw))
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(main.httpx, "post", fake_post)
    with main.app.state.pool.connection() as conn:
        conn.execute("UPDATE alerts SET due=now() WHERE run_id=%s", (r.id,))
    assert main.notify(main.app.state.pool)
    assert len(out) == 1 and out[0][0].endswith("/" + topic) and b"min of 2" in out[0][1]["content"]
    assert c.get("alerts").json()[0]["delivery"] == "sent"


def test_module_and_failed_run(base, user, monkeypatch):
    c, sdk = user
    monkeypatch.setenv("LOSSY_URL", base)
    monkeypatch.setenv("LOSSY_API_KEY", sdk._key)
    with pytest.raises(ArithmeticError), lossy.init(project="demo") as r:
        r.log({"custom metric": 3})
        raise ArithmeticError()
    assert c.get("runs/" + r.id).json()["status"] == "failed"


@pytest.mark.skipif(
    os.environ.get("LARGE_UPLOAD_TEST") != "1", reason="Optional 105 MiB upload test"
)
def test_beyond_100mb(user, tmp_path):
    _, sdk = user
    src = tmp_path / "large-model.bin"
    hasher = hashlib.sha256()
    with src.open("wb") as f:
        for _ in range(105):
            block = secrets.token_bytes(1024**2)
            f.write(block)
            hasher.update(block)
    progress = []
    with sdk.init("Big model") as r:
        w = r.save(src, progress=lambda sent, size: progress.append(sent))
    assert w["status"] == "ready" and w["sha256"] == hasher.hexdigest()
    assert len(progress) == 27 and progress[-1] == 105 * 1024**2
    assert all(0 < b - a <= 4 * 1024**2 for a, b in zip([0] + progress, progress))
    dest = sdk.download(w["id"], tmp_path / "local-model.bin")
    with dest.open("rb") as f:
        assert hashlib.file_digest(f, "sha256").hexdigest() == hasher.hexdigest()
    sdk.delete_project(r.project_id)
    wait_for(lambda: not (STORAGE / w["id"]).exists())


def test_first_batch_record_and_opaque_credential(base, user):
    c, sdk = user
    sdk.project("train", create=True, alert={"metric": "reward", "phase": "train", "mode": "max"})
    with sdk.init("train") as r:
        r.log_many([{"values": {"reward": x}} for x in (-1, 2, 8, 5)])
        items = c.get("alerts").json()
        assert len(items) == 1 and items[0]["value"] == 8 and items[0]["step"] == 2
    assert c.get("projects", headers={"X-API-Key": "wrong"}).status_code == 401
    assert not c.post(
        "auth/register", json={"email": "test@example.com", "password": PASSWORD, "invite": "wrong"}
    ).is_success
