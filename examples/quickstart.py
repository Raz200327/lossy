"""Run with LOSSY_URL and LOSSY_API_KEY exported."""

import lossy_tracker as lossy

with lossy.init(
    project="Image classifier", name="resnet-18", config={"lr": 0.001, "epochs": 3}
) as run:
    print("Run ID", run.id)
    for epoch in range(run.config["epochs"]):
        # Replace these example values with your own scalar metrics.
        run.log({"loss": 0.9 / (epoch + 1), "accuracy": 0.72 + epoch * 0.08}, step=epoch)
        run.test({"loss": 1.1 / (epoch + 1), "accuracy": 0.66 + epoch * 0.08}, step=epoch)
    # For PyTorch, save a state_dict with torch.save first.
    # checkpoint = run.save("best.pt")
