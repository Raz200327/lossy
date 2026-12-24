# Verification

## Checks performed for this release

| Check | Result |
| --- | --- |
| Client distributions | The wheel and source distribution passed strict Twine checks. A clean wheel install authenticated and logged training and test metrics. The source archive installed and matched the original source. No PyPI upload was made. |
| Integration suite with the installed 1.0.0 wheel | 11 passed. Runs used Python 3.12, a live Uvicorn HTTP server and a disposable PostgreSQL 16.2 database with the restricted app role. |
| Chromium browser workflow | Passed. Covered registration, API key creation, UI-created run, logging through the SDK, comparison, chart expansion, project updates, weights upload/download and removal, alerts, project deletion, example import, mobile layout, recovery and deletion. |
| Dashboard preview | The self-contained sample loaded offline in Chromium at widths from 320 to 1920 pixels. Checked run selection, raw readouts, smoothing, mobile run and metric views, project switching, search and both PNG and CSV exports. |
| Large file | A random 105 MiB file uploaded in 27 requests. The downloaded file matched the original SHA-256. |
| Retry behaviour | Interrupted a 5 MiB transfer, resumed at the saved offset, simulated HTTP 413 responses and checked reduced chunk sizes, range downloads and checksum failures. |
| Account boundaries | Checked separate users, rejected cross-account reads and writes, session and API-key revocation, cross-origin rejection, recovery-code rotation and file cleanup. |
| Concurrent metrics | Checked concurrent writers, conflicts, replay, min/max summaries, spike-preserving chart samples, phase-specific counters and failed runs. |
| Alerts | Checked maximum and minimum rules, initial batch records, identical retries and grouping. The outbound phone request used a test double. |
| Storage and recovery | Exercised the HTTPS origin cookie setting through a test client. Dumped and restored PostgreSQL and checkpoint archives into a fresh database and directory, then authenticated and downloaded matching bytes. |
| Deployment files | Validated YAML against the Compose schema and ran Docker Compose v2.40.3 configuration checks for local, tunnel and test variants. Checked that local-to-tunnel conversion preserved the database credentials and removed published ports. |
| Static checks | Python lint, JavaScript syntax checks, shell syntax checks and desktop and mobile sample rendering passed. |

The host used for verification had no Docker engine. Images and container networking still need verification on the deployment host. No public hostname, live Cloudflare connector or external phone delivery was used. The 105 MiB transfer used local HTTP. The test with smaller requests simulated a proxy rejection.

## Repeat the checks

The README gives the isolated Docker test command. Alternatively, on a test machine use Python 3.12 and an empty, disposable PostgreSQL 16 database. Give the test user create and usage permission on its public schema. This creates test accounts, tables and files in the selected test environment.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt ./client pytest==9.2.0
export LOSSY_TEST_DB=1
export DATABASE_URL='postgresql://test_user:test_password@127.0.0.1:5432/lossy_test'
export PUBLIC_URL='http://127.0.0.1:8765'
export SIGNUP_CODE='use-a-local-test-code'
export WEIGHTS_DIR="$(mktemp -d)"
LARGE_UPLOAD_TEST=1 python -m pytest -q tests/test_platform.py
```

For Chromium testing keep those test settings. Install Playwright in the test environment and start the test server. The smoke test signs up with a generated email and password and removes its own account on completion.

```sh
python -m pip install playwright
python -m playwright install chromium
python -m uvicorn server.main:app --host 127.0.0.1 --port 8765 &
server_pid=$!
trap 'kill "$server_pid"' EXIT
sleep 3
python tests/browser_smoke.py
```

To use an existing Chromium binary, set `CHROMIUM_BIN` to its absolute path before the browser test. Use a dedicated disposable database for these tests. Never point the suite at your real training data.

## After enabling the public tunnel

1. Check that `docker compose ps` reports healthy app and db services, and that the connector is running. Confirm `/healthz` returns JSON on the public hostname.
2. Register an account, save its recovery code, create a key, set the two client environment variables and run `examples/quickstart.py` from the training machine.
3. Check that training and test curves appear. Configure a maximum on `test / accuracy`. Log a higher accuracy under the same project and check the notification.
4. Upload a non-sensitive file larger than a single chunk, interrupt and resume it, then download it. Verify the file and monitor free space. Test from every network on which you plan to train.
5. If using ntfy, check a real phone alert with non-sensitive example data. Make an encrypted backup and perform a test restore before relying on the service.
