# lossy API and Python client

The base URL is `https://your-host/api/v1`. The same server provides its machine-readable OpenAPI description at `/openapi.json` and readiness at `/healthz`. Create an API key from the signed-in dashboard. Send either `X-API-Key: <key>` or `Authorization: Bearer <key>` on experiment requests. Use HTTPS except for loopback development.

## Python

The SDK uses `LOSSY_URL` and `LOSSY_API_KEY` by default. You can also call `lossy.login(url=..., key=...)` once to verify credentials and set process-local defaults. It does not write them to disk.

```python
import lossy_tracker as lossy

with lossy.Client() as client:
    project = client.project(
        "Robot policy",
        create=True,
        config={"algorithm": "PPO", "seed": 123},
        alert={"phase": "train", "metric": "reward", "mode": "max"},
    )
    with client.init("Robot policy", name="policy-v2", config={"lr": 0.0003}) as run:
        run.log_many([
            {"phase": "train", "step": 0, "values": {"reward": 12.0, "loss": 0.74}},
            {"phase": "train", "step": 1, "values": {"reward": 15.8, "loss": 0.54}},
            {"phase": "test", "step": 0, "values": {"success_rate": 0.79}},
        ])
        print(run.id, run.config)
    for point in client.history(run.id, "reward", phase="train"):
        print(point["step"], point["value"])
```

`client.project(name, create=True, ...)` only applies the supplied configuration and record rule when creating a new project. Change an existing one using `client.update_project(project["id"], alert=..., config=...)`. Supply only fields you want to replace. `client.delete_project(project_id)` is permanent.

`run.log` defaults to training. `run.test(values)` is equivalent to `run.log(values, phase="test")`. Implicit steps start at zero for each phase. An explicit step advances that phase's counter if necessary. A run can contain either or both phases.

- Each event holds up to 64 finite scalar values. Metric names are case-sensitive, start with a letter or digit, and can contain ASCII letters, digits, periods, spaces, underscores, hyphens and slashes. The limit is 80 characters and 64 distinct names per phase per run.
- Steps are integers from 0 to 9,007,199,254,740,991 inclusive. A batch accepts up to 1,000 events, 10,000 scalar values and 1 MiB of JSON. Send smaller batches if the serialized body exceeds this cap.
- A tuple of run, phase, metric and step identifies an immutable value. Exact retries are safe. A conflicting value rejects the entire batch with 409. Finished runs must be resumed before logging more metrics.
- The client retries eligible transient failures on reads, metrics, run status and checkpoint transfer. Starting a new run is not automatically retried. Retain the run ID for crash recovery. For distributed training, let one process log aggregated metrics or assign disjoint series.
- Chart smoothing is an exponential moving average of the displayed points. An alpha of 0.3 weights the previous smoothed value by 0.3 and the current observation by 0.7. Choose Off for unsmoothed display. Raw CSV and history remain unchanged.

## HTTP examples

The commands below use Bash and `jq`. Set the two environment variables as described in the README.

```sh
base="$LOSSY_URL/api/v1"
headers=(-H "X-API-Key: $LOSSY_API_KEY" -H 'Content-Type: application/json')

project=$(curl -fsS "$base/projects" "${headers[@]}" \
  --data '{"name":"Classifier API example","config":{"lr":0.001},"alert":{"phase":"test","metric":"accuracy","mode":"max"}}')
pid=$(printf '%s' "$project" | jq -r .id)
run=$(curl -fsS "$base/projects/$pid/runs" "${headers[@]}" \
  --data '{"name":"baseline","config":{"batch_size":64}}')
rid=$(printf '%s' "$run" | jq -r .id)

curl -fsS "$base/runs/$rid/metrics" "${headers[@]}" \
  --data '{"events":[{"phase":"train","step":0,"values":{"loss":0.4}},{"phase":"test","step":0,"values":{"accuracy":0.88}}]}'
curl -fsS "$base/runs/$rid" "${headers[@]}" -X PATCH --data '{"status":"finished"}'
curl -fsS "$base/projects/$pid/series?run=$rid" "${headers[@]}"
```

### Experiment endpoints

| Method | Path after `/api/v1` | Purpose |
| --- | --- | --- |
| GET, POST | `/projects` | List owned projects or create one. Supply `name` plus optional `description`, `config` and `alert`. |
| GET, PATCH, DELETE | `/projects/{pid}` | Inspect, replace supplied fields or permanently remove a project. Set `alert` to null to turn it off. |
| GET, POST | `/projects/{pid}/runs` | List runs or start one with a `name` and optional `config` overrides. |
| GET, PATCH | `/runs/{rid}` | Inspect a run and summary or set `status` to `running`, `finished`, `stopped` or `failed`. |
| POST | `/runs/{rid}/metrics` | Atomically append an `events` array. Returns the count of newly inserted scalars. |
| GET | `/runs/{rid}/history` | Raw measurements. Supply `phase`, `metric`, optional exclusive `after` step and `limit` from 1 to 10,000. |
| GET | `/projects/{pid}/series` | Repeat `run` for 1–8 run IDs. Optional `phase` and `metric` filters. Each series returns `[step,value]` pairs. Default limit 600, allowed 24–4,000. |
| GET, POST | `/projects/{pid}/weights` | List files or initialize/resume a transfer. |
| GET, DELETE | `/weights/{wid}` | Inspect status or remove a file and release its reservation. |
| PUT | `/weights/{wid}/chunk?offset=N` | Append bytes at an acknowledged offset. |
| GET | `/weights/{wid}/download` | Download verified content, including byte ranges. |

All run and project IDs are UUIDs. A project configuration is a JSON object of up to 64 KiB when serialized on the server. Creation and edit operations use a shallow merge only when a run snapshots its project. A project update replaces the whole supplied `config` field. Timestamps are stored with time zones.

To bound chart responses, the server divides each series into step-ordered buckets. It returns each bucket's first, last, minimum and maximum points without averaging them. Use `history` for every point. For large datasets the database still has to read the requested series to compute these samples.

### Checkpoint protocol

1. Compute the file's lowercase SHA-256 hex digest. POST `{"name":"best.pt","run_id":"<uuid>","size":12345,"sha256":"<64 hex characters>"}` to the project's weights endpoint. Omit `run_id` for project-level storage.
2. Read `id`, `received`, `status` and `max_chunk`. Begin at the returned byte count. Repeating this request with identical metadata resumes an existing transfer, or returns an already verified file.
3. PUT binary data with `Content-Type: application/octet-stream` and `X-Chunk-SHA256` set to the lowercase hex digest of that chunk. The offset is zero-based. The server flushes to disk and acknowledges the new `received` count. Retrying the same bytes at the same committed position is safe.
4. If a proxy rejects the body with 413, reduce the request size and retry at that offset. For 409, inspect metadata to obtain the current offset. A 413 from initialization can indicate that the account quota is full.
5. Once all bytes arrive, status changes from `uploading` to `verifying`. Poll metadata until `ready` or `failed`. Reinitializing a failed file starts a fresh transfer. Downloads support HTTP Range. Verify the complete SHA-256 before using the result.

### Account endpoints

Account management is separate from machine authentication. The web client sends a same-origin session cookie and `X-Lossy: 1` on writes. Session and API-key credentials cannot substitute for each other on account management routes.

- `POST /auth/register` accepts `email`, `password` and `invite`. `POST /auth/login` accepts email and password. `POST /auth/logout` closes the current session.
- `POST /auth/recover` accepts email, the one-time `code` and a new `password`. Registration and successful recovery each return a new `recovery_code` once.
- `GET /me` returns settings and storage use. `DELETE /me` requires the current password. `PATCH /me/push` accepts `{"enabled":true}` or `{"enabled":false}`.
- `GET /keys` returns non-secret metadata. `POST /keys` accepts `name` and returns the plaintext key once. `DELETE /keys/{kid}` revokes it.
- `GET /alerts` returns recent records and delivery state. `POST /alerts/read` marks all owned records read.

