"""Small synchronous SDK. No background log buffer or credentials written to disk."""

from __future__ import annotations

import hashlib
import math
import os
import secrets
import time
import warnings
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import httpx

_defaults = {}


class LossyError(RuntimeError):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def login(*, key=None, url=None):
    """Check credentials, then set process-local defaults. Use environment variables in jobs."""
    with Client(key=key, url=url) as client:
        client.projects()
        _defaults.update(key=client._key, url=client.url)


def init(project: str, *, name=None, config=None, key=None, url=None, resume=None) -> Run:
    """Start or resume one named experiment, usually as a context manager."""
    client = Client(key=key, url=url)
    try:
        run = client.init(project, name=name, config=config, resume=resume)
        run._owned = True
        return run
    except Exception:
        client.close()
        raise


def _hash(file):
    h = hashlib.sha256()
    while buf := file.read(4 * 1024**2):
        h.update(buf)
    return h.hexdigest()


def _as_event(phase, step, values):
    if phase not in ("train", "test") or type(step) is not int or step < 0 or not values:
        raise ValueError("Supply a phase, a nonnegative integer step and at least one scalar.")
    scalars = {k: float(v) for k, v in values.items()}
    if not all(math.isfinite(v) for v in scalars.values()):
        raise ValueError("All metric values must be finite.")
    return {"phase": phase, "step": step, "values": scalars}


class Client:
    def __init__(self, *, key=None, url=None, timeout=60):
        self.url = (
            url or _defaults.get("url") or os.getenv("LOSSY_URL", "http://localhost:8000")
        ).rstrip("/")
        self._key = key or _defaults.get("key") or os.getenv("LOSSY_API_KEY")
        if not self._key:
            raise ValueError("Set LOSSY_API_KEY or supply key=.")
        u = urlsplit(self.url)
        if (
            not u.hostname
            or u.username
            or u.query
            or u.fragment
            or u.path
            or not (
                u.scheme == "https"
                or (u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1", "::1"))
            )
        ):
            raise ValueError("Use an HTTPS origin or HTTP on localhost.")
        self._http = httpx.Client(
            trust_env=u.hostname not in ("localhost", "127.0.0.1", "::1"),
            base_url=self.url + "/api/v1/",
            timeout=timeout,
            follow_redirects=False,
            headers={"X-API-Key": self._key},
        )

    def close(self):
        self._http.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def _request(self, method, path, *, retry=False, **kwargs):
        for attempt in range(5):
            try:
                result = self._http.request(method, path, **kwargs)
            except httpx.TransportError:
                if not retry or attempt == 4:
                    raise
            else:
                if result.is_success:
                    try:
                        return result.json()
                    except ValueError as exc:
                        raise LossyError(
                            "Expected JSON. Check the server URL and any proxy login page."
                        ) from exc
                if (
                    not retry
                    or attempt == 4
                    or result.status_code not in [408, 429, 500, 502, 503, 504, 520, 522, 524]
                ):
                    try:
                        msg = result.json()["detail"]
                    except (ValueError, TypeError, KeyError):
                        msg = f"HTTP {result.status_code}. Check the tunnel and server."
                    raise LossyError(str(msg), result.status_code)
            time.sleep(0.4 * (2**attempt))

    def projects(self):
        return self._request("GET", "projects", retry=True)

    def project(self, name, *, create=False, config=None, alert=None):
        name = name.strip()
        for item in self.projects():
            if item["name"] == name:
                return item
        if not create:
            raise LossyError("Unknown project", 404)
        try:
            return self._request(
                "POST", "projects", json={"name": name, "config": config or {}, "alert": alert}
            )
        except LossyError as exc:
            if exc.status != 409:
                raise
            return self.project(name)

    def update_project(self, project_id, **changes):
        return self._request("PATCH", f"projects/{UUID(str(project_id))}", json=changes)

    def delete_project(self, project_id):
        return self._request("DELETE", f"projects/{UUID(str(project_id))}")

    def init(self, project, *, name=None, config=None, resume=None):
        if resume:
            data = self._request("GET", f"runs/{UUID(str(resume))}")
            if data["project_id"] != self.project(project)["id"]:
                raise ValueError("Run and project do not match.")
            if config is not None or name is not None:
                raise ValueError("Resuming preserves the run name and configuration.")
            if data["status"] != "running":
                data = self._request("PATCH", f"runs/{data['id']}", json={"status": "running"})
        else:
            pid = self.project(project, create=True)["id"]
            data = self._request(
                "POST",
                f"projects/{pid}/runs",
                json={"name": name or "run-" + secrets.token_hex(3), "config": config or {}},
            )
        return Run(self, data)

    def history(self, run_id, metric, phase="train"):
        """Iterate all logged points, including values omitted from chart downsampling."""
        after = -1
        while True:
            rows = self._request(
                "GET",
                f"runs/{UUID(str(run_id))}/history",
                retry=True,
                params={"phase": phase, "metric": metric, "after": after},
            )
            if not rows:
                return
            yield from rows
            after = rows[-1]["step"]

    def weights(self, project_id):
        return self._request("GET", f"projects/{UUID(str(project_id))}/weights")

    def upload(
        self,
        project_id,
        path,
        *,
        run_id=None,
        chunk_size=4 * 1024**2,
        progress=None,
        wait=True,
        timeout=3600,
    ):
        """Resume by content and filename. Re-call with the same file after interruption."""
        if not isinstance(chunk_size, int) or chunk_size <= 0:
            raise ValueError("chunk_size must be a positive integer.")
        path = Path(path)
        with path.open("rb") as f:
            size = os.fstat(f.fileno()).st_size
            if not size:
                raise ValueError("Cannot upload an empty file.")
            checksum = _hash(f)
            meta = {
                "run_id": str(run_id) if run_id else None,
                "size": size,
                "sha256": checksum,
                "name": path.name,
            }
            entry = self._request(
                "POST", f"projects/{UUID(str(project_id))}/weights", json=meta, retry=True
            )
            target = "weights/" + entry["id"]
            n = min(chunk_size, entry["max_chunk"])
            while entry["received"] < size:
                offset = entry["received"]
                f.seek(offset)
                chunk = f.read(min(size - offset, n))
                if not chunk:
                    raise OSError("The source file changed while uploading.")
                try:
                    entry = self._request(
                        "PUT",
                        target + "/chunk",
                        params={"offset": offset},
                        content=chunk,
                        headers={
                            "Content-Type": "application/octet-stream",
                            "X-Chunk-SHA256": hashlib.sha256(chunk).hexdigest(),
                        },
                        retry=True,
                    )
                except LossyError as e:
                    if e.status != 413 or len(chunk) <= 16384:
                        raise
                    n = max(16384, len(chunk) // 2)
                    continue
                if progress:
                    progress(entry["received"], size)
        deadline = time.monotonic() + timeout
        while wait and entry["status"] == "verifying":
            if time.monotonic() > deadline:
                raise TimeoutError("Verification continues on the server. Check the Weights tab.")
            time.sleep(1)
            entry = self._request("GET", target, retry=True)
        if entry["status"] == "failed":
            raise LossyError("Server file verification failed. Re-upload an unchanged file.")
        return entry

    def download(self, weight_id, destination):
        """Stream, resume a partial transfer and verify before publishing a local file."""
        target = "weights/" + str(UUID(str(weight_id)))
        entry = self._request("GET", target, retry=True)
        if entry["status"] != "ready":
            raise LossyError("Checkpoint is not ready.")
        dest = Path(destination)
        if dest.exists():
            raise FileExistsError(dest)
        tmp = dest.with_name(dest.name + "." + entry["sha256"][:16] + ".part")
        offset = tmp.stat().st_size if tmp.exists() else 0
        if offset < entry["size"]:
            headers = {"Range": f"bytes={offset}-"} if offset else {}
            with self._http.stream("GET", target + "/download", headers=headers) as response:
                response.raise_for_status()
                with tmp.open("ab" if response.status_code == 206 else "wb") as out:
                    for block in response.iter_bytes(1024**2):
                        out.write(block)
        with tmp.open("rb") as f:
            valid = _hash(f) == entry["sha256"]
        if not valid:
            tmp.unlink()
            raise LossyError("Downloaded data failed verification. Retry the download.")
        tmp.replace(dest)
        return dest


class Run:
    def __init__(self, client, data):
        self.client = client
        self._owned = False
        self.id = data["id"]
        self.project_id = data["project_id"]
        self.config = data["config"]
        self.name = data["name"]
        self._next = {
            phase: 1 + max((m["step"] for m in metrics.values()), default=-1)
            for phase, metrics in data["summary"].items()
        }
        self._closed = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, *args):
        if exc_type is None:
            self.finish()
        else:
            try:
                self.finish("failed")
            except (httpx.HTTPError, LossyError, RuntimeError) as exc:
                warnings.warn(f"Could not report failed run: {exc}")

    def log(self, values, *, step=None, phase="train"):
        """Send scalars immediately. Implicit steps start at 0 in each phase."""
        return self.log_many([{"values": values, "step": step, "phase": phase}])

    def test(self, values, *, step=None):
        return self.log(values, step=step, phase="test")

    def log_many(self, events):
        """Submit at most 1000 events, each a dict with values, optional step and phase."""
        if self._closed:
            raise RuntimeError("This run is closed.")
        next_steps = self._next.copy()
        batch = []
        for event in events:
            phase = event.get("phase", "train")
            step = event.get("step")
            if step is None:
                step = next_steps[phase]
            batch.append(_as_event(phase, step, event["values"]))
            next_steps[phase] = max(next_steps[phase], step + 1)
        result = self.client._request(
            "POST", f"runs/{self.id}/metrics", json={"events": batch}, retry=True
        )
        self._next = next_steps
        return result

    def save(self, path, **kwargs):
        return self.client.upload(self.project_id, path, run_id=self.id, **kwargs)

    def finish(self, status="finished"):
        if self._closed:
            return
        if status not in ("finished", "failed", "stopped"):
            raise ValueError("Invalid final run status.")
        try:
            self.client._request("PATCH", f"runs/{self.id}", json={"status": status}, retry=True)
            self._closed = True
        finally:
            if self._owned:
                self.client.close()
