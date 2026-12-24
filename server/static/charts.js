// Line patterns and endpoint shapes keep the runs distinct in monochrome.
const strokes = [
  { color: "#10110f", dash: [], point: "circle" },
  { color: "#80a211", dash: [9, 3], point: "rect" },
  { color: "#808180", dash: [3, 3], point: "rectRot" },
  { color: "#405837", dash: [8, 3, 2, 3], point: "triangle" },
  { color: "#4c5357", dash: [15, 4], point: "crossRot" },
  { color: "#697830", dash: [2, 4], point: "star" },
  { color: "#191a17", dash: [12, 4, 2, 4], point: "rectRounded" },
  { color: "#70766b", dash: [5, 3, 2, 3, 2, 3], point: "cross" },
];
let charts = [],
  enlarged = null,
  groups = [];
function chartStroke(id) {
  const assigned = new Set();
  for (const [i, run] of S.runs.entries()) {
    if (!S.selected.includes(run.id)) continue;
    let index = i % strokes.length;
    if (assigned.has(index)) index = strokes.findIndex((_, j) => !assigned.has(j));
    if (run.id === id) return strokes[index] || strokes[0];
    assigned.add(index);
  }
  return strokes[S.runs.findIndex((r) => r.id === id) % strokes.length] || strokes[0];
}
function usePercent(g) {
  return (
    /^(accuracy|acc|recall|precision|f1|auc)$/i.test(g.metric) &&
    g.lines.every((l) => l.points.every((p) => p[1] >= 0 && p[1] <= 1))
  );
}
function readouts(g) {
  const pct = usePercent(g);
  const stats = g.lines.map((l) => {
    const [step, value] = l.points.at(-1);
    const run = S.runs.find((r) => r.id === l.run_id);
    const display = pct ? (value * 100).toFixed(2) + "%" : pretty(value);
    return { id: l.run_id, step, display, title: `${run.name} · Step ${step.toLocaleString()} · ${value}` };
  });
  const sameStep = stats.every((s) => s.step === stats[0].step);
  return `<div class="readouts"><span class="micro">Latest</span><div class="figures">${stats
    .map(
      (s) =>
        `<span class="reading" aria-label="${esc(s.title)}" title="${esc(s.title)}">${dot(s.id)}${s.display}</span>`,
    )
    .join("")}</div>
 <span class="scale-label">Step${sameStep ? " " + stats[0].step.toLocaleString() : "s vary"}</span></div>`;
}
function clearCharts() {
  charts.forEach((c) => c.destroy());
  charts = [];
}
function chartTitle(g) {
  const labels = {
    loss: "loss",
    accuracy: "accuracy",
    acc: "accuracy",
    lr: "learning rate",
    f1: "F1",
    mae: "MAE",
    mse: "MSE",
    rmse: "RMSE",
  };
  return (
    (g.phase === "train" ? "Training " : "Test ") +
    (Object.hasOwn(labels, g.metric) ? labels[g.metric] : g.metric.replaceAll("_", " "))
  );
}
function pretty(n) {
  if (!Number.isFinite(n)) return "—";
  if (n === 0) return "0";
  if (Math.abs(n) < 0.001 || Math.abs(n) > 1e6) return n.toExponential(2);
  return String(+n.toPrecision(5));
}
function steps(x) {
  return Math.abs(x) >= 1000000
    ? +(x / 1e6).toFixed(2) + "M"
    : Math.abs(x) >= 1000
      ? +(x / 1000).toFixed(2) + "k"
      : String(+x.toFixed(2));
}
function smooth(points, alpha) {
  let value = points[0]?.[1] ?? 0;
  return points.map(([x, y]) => ({ x, y: (value = alpha * value + (1 - alpha) * y) }));
}
function draw(canvas, g, large = false) {
  const percent = usePercent(g);
  const fmt = (x) => (percent ? +(x * 100).toFixed(2) + "%" : pretty(x));
  const datasets = g.lines.map((l) => {
    const { color, dash, point } = chartStroke(l.run_id);
    const data = smooth(l.points, S.smoothing);
    return {
      label: S.runs.find((r) => r.id === l.run_id)?.name || "Run",
      data,
      raw: l.points,
      borderColor: color,
      backgroundColor: color,
      borderWidth: large ? 2.6 : 2,
      borderDash: dash,
      pointStyle: point,
      pointRadius: (ctx) => (ctx.dataIndex === data.length - 1 ? 4 : 0),
      pointBorderColor: "#fff",
      pointBorderWidth: 1.2,
      pointHoverRadius: 4.5,
      pointHitRadius: 10,
      tension: 0.16,
      clip: 6,
    };
  });
  const axis = { family: "Plex,monospace", size: large ? 12 : 11, weight: 500 };
  const opts = {
    responsive: true,
    maintainAspectRatio: false,
    animation: false,
    parsing: false,
    layout: { padding: { right: 10, top: 8, bottom: 0 } },
    interaction: { mode: "nearest", axis: "x", intersect: false },
    plugins: {
      legend: { display: false },
      tooltip: {
        padding: 12,
        boxWidth: 8,
        boxHeight: 8,
        boxPadding: 5,
        bodySpacing: 7,
        cornerRadius: 1,
        displayColors: true,
        usePointStyle: true,
        backgroundColor: "#141512",
        callbacks: {
          title: (items) => "Step " + items[0].parsed.x.toLocaleString(),
          label: (ctx) =>
            ctx.dataset.label +
            "  " +
            fmt(ctx.parsed.y) +
            (S.smoothing ? "  ·  raw " + fmt(ctx.dataset.raw[ctx.dataIndex][1]) : ""),
        },
      },
    },
    scales: {
      x: {
        type: "linear",
        grid: { display: false },
        border: { display: false },
        ticks: {
          font: axis,
          padding: 8,
          color: "#595b57",
          maxRotation: 0,
          maxTicksLimit: large ? 11 : 7,
          precision: 0,
          callback: steps,
        },
      },
      y: {
        beginAtZero: false,
        grace: "3%",
        grid: { color: "#dedfdb", drawTicks: false },
        border: { display: false, dash: [4, 4] },
        ticks: {
          font: axis,
          maxTicksLimit: 6,
          color: "#595b57",
          padding: 10,
          callback: (v) => (percent ? +(v * 100).toFixed(3) + "%" : pretty(v)),
        },
      },
    },
  };
  if (percent) {
    opts.scales.y.grace = 0;
    opts.scales.y.suggestedMax = 1;
  }
  const crosshair = {
    id: "marker",
    afterDatasetsDraw(c) {
      const el = c.tooltip?.getActiveElements()[0]?.element;
      if (!el) return;
      const ctx = c.ctx;
      ctx.save();
      ctx.strokeStyle = "#797b75";
      ctx.lineWidth = 1;
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(el.x, c.chartArea.top);
      ctx.lineTo(el.x, c.chartArea.bottom);
      ctx.stroke();
      ctx.restore();
    },
  };
  return new Chart(canvas, { type: "line", data: { datasets }, options: opts, plugins: [crosshair] });
}
function renderCharts() {
  const content = $("#view");
  const active = S.runs.filter((r) => S.selected.includes(r.id));
  const lines = S.series.filter((l) => S.selected.includes(l.run_id));
  groups = [];
  for (let l of lines) {
    let g = groups.find((m) => m.phase === l.phase && m.metric === l.metric);
    if (!g) {
      g = { phase: l.phase, metric: l.metric, lines: [] };
      groups.push(g);
    }
    g.lines.push(l);
  }
  const runOrder = new Map(active.map((r, i) => [r.id, i]));
  for (const g of groups) g.lines.sort((a, b) => runOrder.get(a.run_id) - runOrder.get(b.run_id));
  const order = ["train/loss", "test/accuracy", "train/accuracy", "test/loss"];
  const rank = (g) => {
    let i = order.indexOf(g.phase + "/" + g.metric);
    return i < 0 ? 5 : i;
  };
  groups.sort((a, b) => rank(a) - rank(b) || a.metric.localeCompare(b.metric));
  const hasData = S.runs.some((r) => ["train", "test"].some((p) => Object.keys(r.summary[p]).length));
  if (!S.runs.length) {
    content.innerHTML = empty(
      "chart-line",
      "Ready for your first run",
      "Log a metric from Python to start plotting this project.",
      button("guide", "Connect Python", "code-xml", "primary"),
    );
    return;
  }
  content.innerHTML = `<div class="toolbar chart-toolbar">
 <button class="btn compact" data-a="compare">${icon("list-filter", 16)} Runs <b class="counter">${active.length}</b>${icon("chevron-down", 14)}</button>
 <div class="legends">${active.map((r) => `<button class="legend" title="${esc(r.name)} · Click to isolate this run" data-a="isolate" data-id="${r.id}">${dot(r.id)}<span>${esc(r.name)}</span></button>`).join("")}</div>
 <div class="chart-controls"><label class="smooth">Smoothing <select id="smoothing" aria-label="Smoothing">${[0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95].map((v) => `<option value="${v}" ${v === S.smoothing ? "selected" : ""}>${v || "Off"}</option>`).join("")}</select></label>
 ${iconBtn("layout", S.wide ? "layout-grid" : "columns-2", S.wide ? "Two columns" : "One column", "btn layout")}</div></div>
 <div class="grid ${S.wide ? "wide" : ""}">${groups
   .map(
     (g, i) => `<article class="chart card">
 <div class="row between"><h3>${esc(chartTitle(g))}</h3><div class="row gap4">
 ${iconBtn("expand", "maximize-2", "Expand " + chartTitle(g), "subtle", i)}
 ${iconBtn("chart-menu", "ellipsis", "Chart actions", "subtle", i)}</div></div>
 <div class="plot"><canvas aria-label="${esc(chartTitle(g))} by step" role="img"></canvas></div>${readouts(g)}</article>`,
   )
   .join("")}</div>`;
  if (!groups.length)
    content.insertAdjacentHTML(
      "beforeend",
      empty(
        "chart-line",
        active.length ? "Waiting for metrics" : "Choose runs to plot",
        hasData
          ? "Choose a run with recorded measurements."
          : "Connect the Python client and log your first step.",
        hasData
          ? button("compare", "Select runs", "list-filter")
          : button("guide", "Connect Python", "code-xml", "primary"),
      ),
    );
  charts = Array.from(content.querySelectorAll("canvas"), (canvas, i) => draw(canvas, groups[i]));
}
function expandChart(i) {
  const g = groups[i];
  dialog(
    chartTitle(g),
    `<div class="legends expanded">${g.lines.map((l) => `<span class="legend">${dot(l.run_id)}${esc(S.runs.find((r) => r.id === l.run_id).name)}</span>`).join("")}</div>
 <div class="bigchart"><canvas role="img" aria-label="${esc(chartTitle(g))} by step"></canvas></div><div class="xlabel">Step</div>
 <div class="table-wrap"><table class="metric-table"><thead><tr><th>Run</th><th>Latest</th><th>Minimum</th><th>Maximum</th><th>Points</th></tr></thead>
 <tbody>${g.lines
   .map((l) => {
     const r = S.runs.find((a) => a.id === l.run_id),
       m = r.summary[g.phase][g.metric];
     return `<tr><td>${dot(r.id)} ${esc(r.name)}</td><td data-label="Latest">${pretty(m.value)}</td><td data-label="Min">${pretty(m.min)}</td><td data-label="Max">${pretty(m.max)}</td><td data-label="Points">${m.count.toLocaleString()}</td></tr>`;
   })
   .join("")}</tbody></table></div>
 <p class="hint">Summary values are raw. Smoothing applies to the chart only. Long series show sampled points and bucket extremes.</p>`,
    "large",
  );
  enlarged = draw($("#modal canvas"), g, true);
}
function downloadData(blob, name) {
  const u = URL.createObjectURL(blob),
    a = document.createElement("a");
  a.href = u;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(u), 2000);
}
async function exportCSV(i) {
  const g = groups[i];
  let rows = ["run_id,phase,metric,step,value"];
  for (const l of g.lines) {
    let after = -1;
    do {
      const batch = S.demo
        ? l.points.map(([step, value]) => ({ step, value }))
        : await api(
            `/runs/${l.run_id}/history?phase=${g.phase}&metric=${encodeURIComponent(g.metric)}&after=${after}&limit=10000`,
          );
      for (const p of batch) rows.push([l.run_id, g.phase, g.metric, p.step, p.value].join(","));
      if (batch.length < 10000 || S.demo) break;
      after = batch.at(-1).step;
    } while (true);
  }
  downloadData(
    new Blob([rows.join("\n")], { type: "text/csv" }),
    g.phase + "-" + g.metric.replaceAll("/", "-") + ".csv",
  );
}
