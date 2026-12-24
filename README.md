# lossy

A self-hosted experiment tracker with FastAPI, PostgreSQL 16, a build-free Chart.js dashboard and an installable Python client. The same FastAPI process serves the dashboard and API. The browser loads its fonts, icons, charting and hashing code locally.

A **project** holds default model settings, one optional record rule and any number of experiments. A **run** keeps a snapshot of the settings and two independently stepped series of measurements, `train` and `test`. You can evaluate a checkpoint later by resuming the same run, or create a separate run and log just test measurements.

For the checked Python distributions and step-by-step PyPI instructions, see [PUBLISHING.md](PUBLISHING.md). If you already run the preceding version, see [UPGRADE.md](UPGRADE.md) before switching folders.

## Start locally

Install Docker with Compose v2 and Python 3.10 or newer on the host. The containers supply the database and server dependencies. From the extracted `lossy` folder run the following.

```sh
sh start.sh
```

Open [http://localhost:8000](http://localhost:8000). Use this exact address because browser writes check the configured origin.

1. In the newly generated private `.env` file, find `SIGNUP_CODE`. Give only this value to people you want to invite.
2. Choose **Create account**. Use a password of at least 12 characters. Save your recovery code when it appears.
3. Choose **Load example** to create an editable example with three synthetic runs, or **New project** to start empty. The login screen also offers a read-only sample workspace.
4. Choose **API keys**, create one for the training machine and copy it immediately. The key cannot be displayed again.

For Windows PowerShell, or if you prefer separate commands, run `python scripts/setup.py` followed by `docker compose up -d --build --wait --remove-orphans`. Run the setup script on the machine running Compose so it writes the right file separator for your OS.

## Deploy with Cloudflare Tunnel

Use a domain in your Cloudflare account and a remotely managed tunnel. This setup works on a fresh install and also converts the local install while keeping its database and checkpoint volumes.

1. In the [Cloudflare dashboard](https://dash.cloudflare.com/), open **Networking → Tunnels**. Create a tunnel and choose the Docker connector instructions. Copy only the token that follows `--token`. The included Compose service runs the connector for you.
2. Replace the example hostname and run the command below. Paste the token at the hidden prompt. You can use `python3 scripts/setup.py --tunnel https://runs.example.com` and then the Compose command from the local setup instead.

```sh
sh start.sh --tunnel https://runs.example.com
```

3. When the connector is online, add a **published application** route for the same hostname. Select **HTTP** and enter `app:8000` as the service, giving the complete origin **`http://app:8000`**. Leave the route path empty so the API, dashboard and assets all reach the app. Inside the connector container, `localhost` refers to the connector itself.
4. Enable HTTPS at the public hostname. Keep caching disabled for `/api/*` and avoid interactive challenge pages on the machine API. Check `https://runs.example.com/healthz` for `{"ok":true}`, then open the hostname and sign in.
5. Set `LOSSY_URL` to this HTTPS origin on each machine. Sign in again after changing hostnames. Your projects and existing API keys remain in PostgreSQL.

The tunnel setup publishes **no host ports**. Only `cloudflared` and the app share the edge network. PostgreSQL is on a separate internal network. Allow outbound connectivity to Cloudflare, including port 7844. The tunnel token is supplied to the connector only.

To replace a rotated tunnel token, run `sh start.sh --tunnel https://runs.example.com --rotate-token`. Running `sh start.sh` again reuses the existing settings. To switch back to loopback access, run `python3 scripts/setup.py` and then `sh start.sh`. The setup script retains your database credentials and signup code. Protect `.env` and keep an encrypted copy. Keep Compose credentials and the tunnel token off the training machines.

## Log your first experiment

Install the client on each training machine with Python 3.10 or newer. Use either the source folder or the wheel in `dist/`. The only direct SDK dependency is `httpx`.

```sh
python -m pip install ./client
# Alternatively, copy the wheel to the training machine and install it there.
# python -m pip install ./dist/lossy_tracker-1.0.0-py3-none-any.whl

export LOSSY_URL="https://runs.example.com"
# Bash example. Set LOSSY_API_KEY through your secret manager for automated jobs.
read -rs -p "lossy API key: " LOSSY_API_KEY
export LOSSY_API_KEY
python examples/quickstart.py
```

For a local-only run use `http://localhost:8000`. If your machine uses PowerShell, set `$env:LOSSY_URL` and `$env:LOSSY_API_KEY` in that session. The client rejects plain HTTP for non-loopback hosts.

```python
import lossy_tracker as lossy

with lossy.init(
    project="Image classifier",
    name="resnet-50-v3",
    config={"model": "resnet50", "lr": 0.001, "batch_size": 64},
) as run:
    print("Save this run ID", run.id)
    run.log({"loss": 0.31, "accuracy": 0.91}, step=0)
    run.test({"loss": 0.35, "accuracy": 0.89}, step=0)
    # Once you have written a checkpoint, attach it to this run.
    # weights = run.save("best.pt")
```

`init` finds the project by exact name or creates it. Each run gets a new UUID. Matching keys in the supplied configuration override the project defaults at the top level. Repeated names are allowed. Save the run ID to resume that exact experiment. The dashboard **New run** button gives you its connection snippet.

```python
import lossy_tracker as lossy

with lossy.init(project="Image classifier", resume="YOUR-RUN-UUID") as run:
    run.test({"accuracy": 0.93})  # continues the test step counter

with lossy.Client() as client:
    project = client.project("Image classifier")
    files = client.weights(project["id"])
    if files and files[0]["status"] == "ready":
        client.download(files[0]["id"], "restored-checkpoint.pt")
```

The context manager marks normal completion as finished and attempts to mark an exception as failed. With manual lifecycle management, call `run.finish()`. After a hard termination the last reported status may remain running. Finish it from the Runs tab or resume with its ID. For higher-throughput training, send batches via `run.log_many` as shown in [API.md](API.md). Calls are synchronous, so avoid sending a separate HTTPS request for every gradient update in a tight loop.

## Dashboard

- **Projects** opens a switcher with links to individual projects, the project list and the new project form. On a phone, open the menu beside the lossy logo.
- **Charts** compares up to eight runs. Use the run picker to change the selection. Click a legend name to isolate it. Line patterns distinguish runs in greyscale. The latest values below each plot come from the raw measurements, even when smoothing is on. Hover to inspect points. Expand a chart for the minimum, maximum, count and latest value. The chart menu exports full-resolution CSV or a PNG plot.
- **Runs** lists status, independent training and testing steps, and configuration snapshots. Click a row name to inspect it. **All runs** searches across projects.
- **Configuration** switches between project defaults and individual run settings. **Edit project** changes defaults for future runs and the record rule. Deleting a project removes the experiments and checkpoints inside it.
- **Weights** accepts any nonempty checkpoint format, including `.pt`, `.pth`, `.safetensors` and `.onnx`. You can link each file to a run or keep it at project level.
- **Notifications** shows the 100 most recent project records for your account. Data refreshes every five seconds while the page is visible and you are outside a dialog.

## Record alerts and optional phone notifications

Open **Edit project → Notify me about new records**. Choose the phase, exact metric name and either maximum or minimum. For example, choose **Test / accuracy / Maximum** or **Training / loss / Minimum**. The first recorded value provides the baseline. A strict improvement across all runs triggers an alert. A batch creates at most one record alert. Ties and duplicate submissions do not trigger additional records.

In-app alerts are enabled by the rule. The optional phone channel uses **ntfy**. No WhatsApp or SMS account is required.

1. Set `NTFY_URL=https://ntfy.sh` in the host's `.env` or choose your own HTTPS ntfy server that accepts topic publishing. Run `docker compose up -d --wait`.
2. In **Settings**, choose **Enable phone alerts**. Subscribe to the displayed private topic on the same server in the ntfy mobile app. The server generates a separate random topic for each account.
3. A record sends the project and run names, phase, metric, value and step to the configured service. Anyone with access to the topic can read those messages. Leave this feature off or use your own server for sensitive work. Disabling and re-enabling rotates the topic.

Consecutive records for the same rule and run are grouped into a 30-second phone notification window. Pending deliveries survive app restarts. The delivery worker retries failures up to five total attempts. The in-app record remains if delivery fails.

## Large checkpoints

lossy defaults to **4 MiB per request**. The SDK and browser reduce chunk size on HTTP 413, down to 16 KiB. To use smaller chunks from the outset, pass `chunk_size=512*1024` to `run.save`. These requests stay within a network's per-request limit. The server still needs enough disk space, and total bandwidth or usage limits still apply.

- Both clients read the source file incrementally to compute a SHA-256 digest. Keep the file unchanged during transfer. Each chunk has its own checksum and acknowledged offset.
- After a disconnect, call `run.save` again with the same project, run and unchanged file. In the browser, reopen **Weights** and select the same file and run. Existing bytes are reused when name, size, run and digest match. You can also call `client.upload(project_id, path, run_id=run_id)` after a training job ends.
- The server verifies the whole file in a background worker after upload. Only verified files can be downloaded. By default the SDK waits up to an hour. Use `wait=False` to return immediately after uploading. Interrupted SDK downloads resume from a partial file when called again with the same destination.
- The default reservation limit is 50 GiB per account. Change `WEIGHT_QUOTA_GIB` in `.env` and recreate the app. Reservations include incomplete files. Failed and incomplete uploads expire after seven days without progress. The host is responsible for total available disk capacity.
- PostgreSQL stores metadata and ownership. A separate Docker volume stores opaque checkpoint bytes. The service never loads a model or executes its contents. Only load checkpoints you trust.

## Accounts and data

Each account has a private workspace. A shared registration code controls who can sign up. Email is a sign-in identifier and is not verified. There are no team-sharing permissions. Rotate `SIGNUP_CODE` in `.env` to change who can create future accounts and recreate the app. Existing accounts are unchanged.

Recovery uses **email plus the saved recovery code**. Choose **Forgot password?** to set a new password. Recovery rotates the code, clears the push topic and revokes previous sessions and API keys. Save the replacement code and generate fresh client keys. There is no SMTP dependency. Losing both password and recovery code prevents self-service recovery.

API keys grant read, write and delete access to the owner's experiments. Account management requires a browser session. Revoke a compromised key in **API keys**. Passwords use Argon2id. Session, API and recovery secrets are stored as digests. Browser sessions last 14 days. In tunnel mode cookies are HTTPS-only. Sign-in, registration and recovery are rate limited within the single app process.

To remove an account, choose **Settings → Delete account** and enter the password. The database cascades deletions immediately. A durable queue removes associated files. Historical backups and already sent notifications have independent retention.

## Operations

```sh
docker compose ps
docker compose logs --tail 100 app cloudflared   # tunnel mode
docker compose restart app
docker compose down                             # retains named volumes
sh start.sh                                    # reuses .env and rebuilds
```

Avoid `docker compose down -v` on a live system. It deletes the database and checkpoint volumes. Do not change the database passwords in `.env` without also changing the corresponding database roles.

### Backup and restore

From a running stack, `sh scripts/backup.sh` stops the app, dumps PostgreSQL and archives checkpoints, then restarts the app. Schedule downtime proportional to the amount of data. Copy the complete timestamped backup directory and the matching private `.env` to secure storage. A successful backup includes a `complete` marker.

To restore on a **fresh host with empty volumes**, copy this source folder and the saved `.env`. Keep the same OS path separator in `COMPOSE_FILE` or re-run the setup script for the intended mode. Point `backup` to the directory containing both files.

```sh
backup=/path/to/complete-backup
test -f "$backup/complete" || exit 1
docker compose build app
docker compose up -d --wait db
docker compose exec -T db sh -c 'pg_restore -U postgres -d "$POSTGRES_DB" --exit-on-error' < "$backup/lossy.dump"
docker compose run --rm -T --no-deps app tar --no-same-owner -C /data -xf - < "$backup/checkpoints.tar"
docker compose up -d --wait
```

Verify a login and a checkpoint download before sending new training jobs to the restored host. Test backups periodically. The current release targets one app instance with local storage. It does not provide multi-host storage replication or an external task broker.

### Troubleshooting

| Symptom | Check |
| --- | --- |
| Tunnel returns 502 | Confirm `app` is healthy, the connector uses `http://app:8000` and both are on the edge network. |
| Browser writes return 403 | Open the exact `PUBLIC_URL`, including protocol and local port. Recreate the app after changing it. |
| Python gets HTML or a redirect | Check the origin and remove interactive browser challenges from machine API traffic. Do not include `/api/v1` in `LOSSY_URL`. |
| Upload gets 413 before sending chunks | Check reserved storage versus the user's quota. A quota failure cannot be resolved by reducing chunk size. |
| Conflicting metric at a step | Choose a fresh step, resume the correct run or create a new run. Measurements are immutable. |
| Records appear without phone alerts | Check the configured topic, subscribe on the right ntfy host, wait for the grouping window and inspect the delivery status. |

## Testing and maintenance

The test Compose file uses a separate project and disposable PostgreSQL storage. It does not start the tunnel. Run the test stack from the project root.

```sh
LARGE_UPLOAD_TEST=1 docker compose -f compose.test.yaml up --build --abort-on-container-exit --exit-code-from tests
docker compose -f compose.test.yaml down
```

The large transfer test requires space for two 105 MiB local files and one copy on the server. Omit `LARGE_UPLOAD_TEST=1` for the shorter suite. See [TESTING.md](TESTING.md) for checks performed and the optional browser test.

The browser source lives under `server/static/`. Edit HTML, CSS or JavaScript directly and rebuild the image. No npm build or CDN is needed for the included assets. The shipped dependencies and licenses are listed in [THIRD_PARTY.md](THIRD_PARTY.md). Build the optional single-file sample with `python3 scripts/preview.py`. The sample is a read-only viewer for synthetic data.

### Reference links

- [Cloudflare remote tunnel setup](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/get-started/create-remote-tunnel/)
- [Cloudflare tunnel run options](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/configure-tunnels/run-parameters/)
- [Cloudflare request-size limits and HTTP 413](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/4xx-client-error/error-413/)
- [ntfy publishing](https://docs.ntfy.sh/publish/)
- [OWASP password storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) and [recovery guidance](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html)
