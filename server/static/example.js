// Optional example values, generated locally. Never mix sample and real records.
function exampleProject(index = 0) {
  let seed = 187 + index;
  const random = () => (seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296;
  const noise = () => random() + random() + random() - 1.5;
  const example = [
    [
      "Image classifier",
      "ResNet-50",
      "CIFAR-10",
      ["resnet-50-v3", "resnet-50-v2", "baseline", "lr-sweep-04", "augmented", "warmup"],
    ],
    ["Language model", "Transformer", "WikiText-2", ["adamw-02", "adamw-01", "baseline"]],
    ["Walker policy", "PPO", "Walker2d", ["policy-12", "policy-11", "policy-09", "policy-08"]],
  ][index];
  const [name, model, dataset, names] = example;
  const config = { model, dataset, learning_rate: 0.001, batch_size: 64, optimizer: "AdamW" };
  const project = {
    id: "project-" + index,
    name,
    config,
    description: "",
    alert: { metric: "accuracy", phase: "test", mode: "max" },
    run_count: names.length,
    weight_count: 0,
  };
  const series = [],
    runs = names.map((name, j) => {
      const id = "sample-" + index + "-" + j,
        summary = { train: {}, test: {} },
        elapsed = Date.now() - j * 3000000;
      const end = 12000,
        n = 200;
      const base = j * 0.07 + index * 0.03;
      for (const phase of ["train", "test"]) {
        const loss = [],
          accuracy = [];
        let walk = 0;
        for (let i = 0; i <= n; i++) {
          const x = i / n,
            step = Math.round(end * x),
            test = phase === "test";
          walk = 0.66 * walk + noise() * 0.52;
          const spike = 0.5 + Math.cos(x * 47 + j + index) * 0.16 + Math.sin(x * 28 + j) * 0.1;
          const jitter = (walk + 1.15 * noise()) * (0.23 + 0.77 * Math.exp(-x * 3)) * spike;
          const l =
            0.1 +
            base * 2.3 +
            (test ? 0.13 : 0) +
            (1.95 - base * 1.65) * Math.exp(-x * (5.9 - j * 0.73)) +
            (test ? 0.13 : 0.075) * jitter * 3 +
            (test ? 0.028 : 0.02) * Math.sin(14 * x + j) * Math.exp(-x);
          const a =
            0.979 -
            base * 0.72 -
            (test ? 0.035 : 0) -
            (0.7 - base * 0.65) * Math.exp(-x * (5.8 - j * 0.84)) +
            (test ? 0.055 : 0.034) * jitter * 2 +
            0.008 * Math.sin(15 * x + j + 1);
          loss.push([step, +l.toFixed(5)]);
          accuracy.push([step, +Math.min(0.999, a).toFixed(5)]);
        }
        for (let [metric, points] of Object.entries({ loss, accuracy })) {
          const vals = points.map((p) => p[1]),
            min = Math.min(...vals),
            max = Math.max(...vals);
          summary[phase][metric] = {
            step: end,
            value: vals.at(-1),
            count: vals.length,
            min,
            max,
            min_step: points[vals.indexOf(min)][0],
            max_step: points[vals.indexOf(max)][0],
          };
          series.push({ run_id: id, phase, metric, points });
        }
      }
      return {
        id,
        name,
        config: { ...config, learning_rate: [0.001, 0.002, 0.005, 0.003, 0.002, 0.004][j] },
        project_id: project.id,
        status: j === 0 ? "running" : "finished",
        summary,
        created_at: new Date(elapsed - 2340000).toISOString(),
        updated_at: new Date(elapsed).toISOString(),
        ended_at: j ? new Date(elapsed).toISOString() : null,
      };
    });
  return { project, runs, series };
}

async function importExample() {
  const { project, runs, series } = exampleProject();
  const p = await api("/projects", "POST", {
    name: "Image classifier · Example",
    config: project.config,
    description: "Synthetic metrics for exploring the dashboard.",
  });
  for (const r of runs.slice(0, 3).reverse()) {
    const run = await api("/projects/" + p.id + "/runs", "POST", { name: r.name, config: r.config });
    const events = [];
    for (const phase of ["train", "test"]) {
      const rows = series.filter((s) => s.run_id === r.id && s.phase === phase);
      rows[0].points.forEach(([step], i) =>
        events.push({ phase, step, values: Object.fromEntries(rows.map((s) => [s.metric, s.points[i][1]])) }),
      );
    }
    await api("/runs/" + run.id + "/metrics", "POST", { events });
    await api("/runs/" + run.id, "PATCH", { status: "finished" });
  }
  await loadWorkspace(p.id);
}
