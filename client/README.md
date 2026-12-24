# lossy-tracker

The Python client for **lossy**, a self-hosted experiment tracker. Compare training and test curves, log arbitrary scalar metrics and attach resumable model checkpoints to your experiments.

This distribution connects to your own FastAPI server. It contains only the client. You need the server URL and a key created under **API keys** in its dashboard.

## Install

```sh
python -m pip install lossy-tracker
```

Requires Python 3.10 or later. The import name is `lossy_tracker`. The separately distributed package named `lossy` is unrelated to this client.

## Log a run

Set `LOSSY_URL` to the server origin, for example `https://runs.example.com`. Set `LOSSY_API_KEY` in the training environment through your secret manager. Local development defaults to `http://localhost:8000`. Remote servers must use HTTPS.

```python
import lossy_tracker as lossy

with lossy.init(project="Image classifier", name="baseline", config={"lr": 0.001}) as run:
    print("Run ID", run.id)
    run.log({"loss": 0.53, "accuracy": 0.82}, step=0)
    run.test({"loss": 0.59, "accuracy": 0.79}, step=0)
    run.log({"loss": 0.35, "accuracy": 0.90}, step=1)
    run.test({"loss": 0.39, "accuracy": 0.87}, step=1)
    # After writing a checkpoint to disk, attach it to the run.
    # run.save("weights.safetensors")
```

The client creates a project on first use. Training and testing have independent step counters. Omit `step` to advance the current phase automatically. Exiting the context finishes the run or reports failure if an exception occurs. For a manual lifecycle, call `run.finish()`.

## Batch measurements

The client submits synchronously. Use batches to reduce HTTP round trips.

```python
import lossy_tracker as lossy

with lossy.init(project="Robot policy") as run:
    run.log_many([
        {"step": 0, "values": {"reward": 10.0}},
        {"step": 1, "values": {"reward": 14.8}},
        {"phase": "test", "step": 0, "values": {"success_rate": 0.82}},
    ])
```

A batch accepts up to 1,000 events, 10,000 scalars and 1 MiB of JSON. Replaying the same value at an existing step is safe. Submitting conflicting values for the same metric, phase and step raises `lossy.LossyError`.

## Resume and upload

```python
import lossy_tracker as lossy

with lossy.init(project="Image classifier", resume="YOUR-RUN-UUID") as run:
    run.test({"accuracy": 0.93})
    checkpoint = run.save("best.pt", chunk_size=4 * 1024**2)
    print(checkpoint["id"])
```

If the upload stops, repeat the call with the same project, run and unchanged file. The server acknowledges offsets and verifies the completed checkpoint. Download it through `client.download(checkpoint_id, destination)` using a new destination path.

## Retrieve metrics

```python
import lossy_tracker as lossy

with lossy.Client() as client:
    for point in client.history("YOUR-RUN-UUID", "loss", phase="train"):
        print(point["step"], point["value"])
```

Credentials can also be supplied to `lossy.login(url=..., key=...)` for the current process. Keep keys out of shared source code. Your dashboard API key and your PyPI upload token serve different purposes.
