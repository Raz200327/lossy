"use strict";
const $ = (s) => document.querySelector(s);
const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
const icon = (name, size = 18) =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${window.icons[name] || ""}</svg>`;
const logo = () => `<div class="brand"><img alt="" width="33" height="32" src="/static/mark.svg">lossy</div>`;
// Reuse the same nested curves across the project masthead and sign-in panel.
// The illustration is independent of the plotted observations.
const terrain = (() => {
  const paths = [];
  for (let i = 0; i < 29; i++) {
    const t = i / 28;
    const a = 0.08 + t * 1.35;
    const b = 1 - a;
    const pt = (x, y) =>
      [(256 * b + x * a + 10 * Math.sin(t * 4)).toFixed(1), (118 * b + y * a).toFixed(1)].join(" ");
    paths.push(`<path d="M ${pt(29, 110)}
   C ${pt(53, 47)} ${pt(115, 95)} ${pt(187, 65)}
   C ${pt(257, 34)} ${pt(271, -25)} ${pt(332, 7)}
   C ${pt(370, 29)} ${pt(329, 77)} ${pt(412, 92)}
   C ${pt(515, 110)} ${pt(508, 222)} ${pt(397, 232)}
   C ${pt(323, 242)} ${pt(297, 166)} ${pt(231, 179)}
   C ${pt(138, 196)} ${pt(127, 261)} ${pt(62, 216)}
   C ${pt(32, 195)} ${pt(12, 152)} ${pt(29, 110)}Z"/>`);
  }
  return `<svg viewBox="0 0 510 250" preserveAspectRatio="xMidYMid slice" fill="none" stroke="currentColor" stroke-width="0.82" aria-hidden="true">${paths.join("")}</svg>`;
})();

const button = (action, text, ic, cls = "", id = "") =>
  `<button type="button" aria-label="${esc(text)}" data-a="${action}" data-id="${esc(id)}" class="btn ${cls}">${ic ? icon(ic, 16) : ""}${esc(text)}</button>`;
const iconBtn = (action, ic, label, cls = "subtle", id = "") =>
  `<button type="button" data-a="${action}" data-id="${esc(id)}" aria-label="${esc(label)}" title="${esc(label)}" class="iconbtn ${cls}">${icon(ic, 17)}</button>`;
const dot = (id) => {
  const swatch = chartStroke(id);
  return `<svg class="series-key" viewBox="0 0 25 10" width="25" height="10" aria-hidden="true"><path d="M0 5H25" fill="none" stroke="${swatch.color}" stroke-width="2.5" stroke-dasharray="${swatch.dash.join(" ") || "none"}"/></svg>`;
};
const date = (iso) =>
  new Date(iso).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
function bytes(n) {
  if (!n) return "0 B";
  let i = Math.min(4, Math.floor(Math.log(n) / Math.log(1024)));
  return +(n / 1024 ** i).toFixed(1) + " " + ["B", "KiB", "MiB", "GiB", "TiB"][i];
}
const codebox = (s) => `<div class="code">${iconBtn("copy", "copy", "Copy")}<pre>${esc(s)}</pre></div>`;
const field = (label, body, desc = "") =>
  `<label class="field"><span>${label}</span>${body}${desc ? `<small>${desc}</small>` : ""}</label>`;
const input = (name, placeholder = "", value = "", extra = "required") =>
  `<input name="${name}" placeholder="${esc(placeholder)}" value="${esc(value)}" ${extra}>`;
const empty = (ic, title, desc, actions) =>
  `<div class="empty card"><i>${icon(ic, 26)}</i><h2>${esc(title)}</h2><p>${esc(desc)}</p><div class="row">${actions || ""}</div></div>`;
const badge = (status) => `<span class="status ${status}"><i></i>${esc(status)}</span>`;
const selected = (val, wanted) => (val === wanted ? "selected" : "");
const project = () => S.projects.find((p) => p.id === S.pid);
const S = {
  user: null,
  projects: [],
  runs: [],
  weights: [],
  alerts: [],
  selected: [],
  series: [],
  pid: null,
  tab: "charts",
  page: "project",
  demo: false,
  wide: false,
  smoothing: 0.3,
  epoch: 0,
  busy: false,
  info: {},
};
let samples = [];
const modal = $("#modal"),
  popup = $("#popup");
let toastTimer;
function toast(msg, error = false) {
  clearTimeout(toastTimer);
  const el = $("#toast");
  el.textContent = msg;
  el.className = error ? "shown err" : "shown";
  toastTimer = setTimeout(() => (el.className = ""), 4300);
}
async function api(path, method = "GET", body, headers = {}, signal) {
  const options = { method, signal, headers: { "X-Lossy": "1", ...headers } };
  if (body instanceof Uint8Array) options.body = body;
  else if (body !== undefined) {
    options.body = JSON.stringify(body);
    options.headers["Content-Type"] = "application/json";
  }
  const res = await fetch("/api/v1" + path, options);
  const data = await res.json().catch(() => ({ detail: "Server returned HTTP " + res.status }));
  if (!res.ok) {
    if (res.status === 401 && S.user && !path.startsWith("/auth/")) {
      reset();
      auth();
    }
    const err = new Error(data.detail || "Request failed.");
    err.status = res.status;
    throw err;
  }
  return data;
}
function reset() {
  S.epoch++;
  clearCharts();
  modal.close();
  popup.hidden = true;
  Object.assign(S, {
    user: null,
    projects: [],
    pid: null,
    series: [],
    alerts: [],
    runs: [],
    weights: [],
    selected: [],
    page: "project",
    tab: "charts",
    demo: false,
  });
  document.body.className = "";
}
function auth(mode = "login") {
  const login = mode === "login",
    newUser = mode === "register";
  const title = login ? "Welcome back" : newUser ? "Create your account" : "Recover your account";
  document.title = title + " · lossy";
  $("#app").innerHTML = `<div class="auth">
 <div class="auth-identity">${logo()}<div class="auth-art" aria-hidden="true">${terrain}</div>
 <div class="auth-caption"><strong>Experiment<br>tracking.</strong></div></div>
 <div class="authwrap">
 <form id="auth" data-mode="${mode}"><h1>${title}</h1><p class="muted">${login ? "Sign in to your experiment workspace." : newUser ? "Keep your experiments in a private workspace." : "Use your recovery code to set a new password. This revokes existing API keys and sessions."}</p>
 ${field("Email", input("email", "you@example.com", "", 'type="email" required autocomplete="email"'))}
 ${!login && !newUser ? field("Recovery code", input("code", "One-time code", "", "required autocomplete=off")) : ""}
 ${field(login || newUser ? "Password" : "New password", input("password", login ? "Your password" : "At least 12 characters", "", `type="password" required minlength="12" maxlength="256" autocomplete="${login ? "current-password" : "new-password"}"`))}
 ${newUser && S.info.invite_required ? field("Invitation code", input("invite", "From your server administrator")) : ""}
 <div class="form-error" role="alert"></div>
 <button class="btn primary full">${login ? "Sign in" : newUser ? "Create account" : "Reset password"}${icon("arrow-right", 16)}</button>
 <div class="between row auth-links">${login ? '<button data-a="auth" data-id="recover" type="button" class="link">Forgot password?</button>' : ""}
 <button data-a="auth" data-id="${login ? "register" : "login"}" type="button" class="link">${login ? "Create account" : "Back to sign in"}</button></div>
 </form>${login ? button("demo", "Explore sample workspace", "arrow-up-right", "demo-link") : ""}</div></div>`;
}
function demo() {
  reset();
  S.demo = true;
  S.user = { email: "alex.chen@example.com", used: 0, quota: 50 * 1024 ** 3 };
  samples = [0, 1, 2].map(exampleProject);
  S.projects = samples.map((s) => s.project);
  const r = samples[0].runs[0],
    m = r.summary.test.accuracy;
  S.alerts = [
    {
      seen: false,
      created_at: r.updated_at,
      project_id: r.project_id,
      project: S.projects[0].name,
      run: r.name,
      run_id: r.id,
      phase: "test",
      metric: "accuracy",
      mode: "max",
      step: m.max_step,
      value: m.max,
      delivery: "in-app",
    },
  ];
  return openProject(S.projects[0].id);
}
const demoNotice = () => toast("Sample workspace is read-only. Sign in to save your own data.");
async function loadWorkspace(preferred) {
  const [projects, alerts, user] = await Promise.all([api("/projects"), api("/alerts"), api("/me")]);
  Object.assign(S, { user, projects, alerts });
  const found = projects.find((p) => p.id === preferred) || projects[0];
  if (found) await openProject(found.id);
  else showPage("projects");
}
async function loadSeries() {
  const id = S.pid,
    ids = S.selected.slice();
  if (!ids.length) return [];
  if (S.demo) return samples.find((m) => m.project.id === id).series.filter((l) => ids.includes(l.run_id));
  const url = new URLSearchParams();
  ids.forEach((id) => url.append("run", id));
  return api("/projects/" + id + "/series?" + url);
}
async function openProject(id, tab = "charts", selection = null) {
  const epoch = ++S.epoch;
  const data = samples.find((m) => m.project.id === id);
  const [runs, weights] = S.demo
    ? [data.runs, []]
    : await Promise.all([api("/projects/" + id + "/runs"), api("/projects/" + id + "/weights")]);
  if (epoch !== S.epoch) return;
  Object.assign(S, {
    pid: id,
    tab,
    page: "project",
    runs,
    weights,
    selected: selection || runs.slice(0, 3).map((r) => r.id),
  });
  const series = await loadSeries();
  if (epoch !== S.epoch) return;
  S.series = series;
  paint();
}
async function showPage(page) {
  const epoch = ++S.epoch;
  if (page === "all") {
    const runs = S.demo
      ? samples.map((m) => m.runs)
      : await Promise.all(S.projects.map((p) => api("/projects/" + p.id + "/runs")));
    if (epoch !== S.epoch) return;
    S.all = runs.flat().sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
  }
  if (page === "alerts" && !S.demo) S.alerts = await api("/alerts");
  if (epoch !== S.epoch) return;
  S.page = page;
  paint();
}
function userName() {
  const name = S.user.email
    .split("@")[0]
    .replace(/[._-]+/g, " ")
    .replace(/\b[a-z]/g, (c) => c.toUpperCase());
  return name || "User";
}
function projectLinks() {
  return S.projects
    .map(
      (
        p,
      ) => `<button class="nav proj ${S.page === "project" && p.id === S.pid ? "active" : ""}" data-a="project" data-id="${p.id}">
  ${icon("box", 16)}<span>${esc(p.name)}</span>
  ${S.page === "project" && p.id === S.pid ? icon("check", 15) : ""}</button>`,
    )
    .join("");
}

function sidebar() {
  const nav = (action, label, ic, active = "", extra = "", cls = "") =>
    `<button class="nav ${cls} ${S.page === active ? "active" : ""}" data-a="${action}">${ic ? icon(ic, 17) : ""}<span>${label}</span>${extra}</button>`;
  const count = S.alerts.filter((a) => !a.seen).length;
  const initials = userName()
    .split(" ")
    .slice(0, 2)
    .map((v) => v[0])
    .join("")
    .toUpperCase();
  return `<aside aria-label="Workspace navigation" id="navigation">
  <div class="rail">
    <div class="row brandrow">${logo()}${iconBtn("sidebar", "x", "Close navigation", "mobile-only subtle")}</div>
    <div class="nav-group primary-nav">
     ${nav("switcher", "Projects", null, S.page === "project" ? "project" : "projects", icon("chevron-down", 14), "desktop-only")}
     ${nav("projects", "Projects", "layout-grid", "projects", "", "mobile-only")}
     ${nav("all", "All runs", null, "all")}
     ${nav("alerts", "Notifications", null, "alerts", `<b id="alert-count" class="counter" ${count ? "" : "hidden"}>${count}</b>`)}
    </div>
    <div class="mobile-only drawer-projects">
      <div class="side-label">Projects ${iconBtn("create-project", "plus", "New project")}</div>
      ${projectLinks() || button("create-project", "New project", "plus", "subtle")}
    </div>
    <div class="nav-group secondary-nav">
     ${nav("guide", "Quickstart", "book-open")}
     ${nav("keys", "API keys", "key-round")}
     ${iconBtn("settings", "settings", "Settings")}
     <button class="profile" data-a="profile" aria-label="Account menu for ${esc(userName())}" title="${esc(S.demo ? "Sample workspace" : S.user.email)}">
       <span class="avatar">${esc(initials)}</span>
       <span class="mobile-only profile-info"><strong>${esc(userName())}</strong><small>${esc(S.demo ? "Sample workspace" : S.user.email)}</small></span>
       ${icon("chevron-down", 14)}
     </button>
    </div>
  </div>
 </aside><div class="curtain" data-a="sidebar"></div>`;
}

function workspaceStatus() {
  if (S.demo)
    return `<div class="row status-wrap"><span class="sample">${icon("database", 14)}Sample data</span>${window.STANDALONE ? "" : button("exit", "Exit demo", "log-out", "compact")}</div>`;
  return `<div class="row status-wrap"><span id="sync" class="sync"><i></i>Live sync</span>${iconBtn("refresh", "refresh-cw", "Refresh data")}</div>`;
}

function paint() {
  clearCharts();
  popup.hidden = true;
  document.body.classList.remove("side-open");
  const p = project(),
    isP = S.page === "project";
  const title = isP ? p.name : { projects: "Projects", all: "All runs", alerts: "Notifications" }[S.page];
  document.title = title + " · lossy";
  const tabs = [
    ["charts", "Charts", "chart-line"],
    ["runs", "Runs", "list", S.runs.length],
    ["config", "Configuration", "sliders-horizontal"],
    ["weights", "Weights", "box", S.weights.length],
  ];
  const choices = tabs
    .map(
      ([id, name, ic, count]) =>
        `<button data-a="tab" data-id="${id}" aria-current="${id === S.tab ? "page" : "false"}" class="${id === S.tab ? "current" : ""}">${icon(ic, 16)}${name}${count !== undefined ? `<b class="counter">${count}</b>` : ""}</button>`,
    )
    .join("");
  const edit = button("edit-project", "Edit project", "settings-2");
  const run = button("new-run", "New run", "plus", "primary");
  const calls = isP
    ? edit + run
    : S.page === "alerts"
      ? button("mark-read", "Mark all read", "check-check")
      : S.page === "all" && S.projects.length
        ? run
        : button("create-project", "New project", "plus", "primary");
  $("#app").innerHTML = `${sidebar()}<main>
  <div class="mobile-only mobile-head"><button class="iconbtn subtle" data-a="sidebar" aria-controls="navigation" aria-expanded="false" aria-label="Open navigation">${icon("menu", 18)}</button>${logo()}</div>
  <div class="content">
   <header class="between row">
     <div class="heading"><h1>${esc(title)}</h1>${isP && p.description ? `<p class="desc">${esc(p.description)}</p>` : ""}</div>
     <div class="contour" aria-hidden="true">${terrain}</div>
     <div class="row actions">${calls}</div>
   </header>
   ${
     isP
       ? `<div class="tab-bar"><nav aria-label="Project" class="tabs">${choices}</nav>${workspaceStatus()}</div>`
       : `<div class="standalone-line">${workspaceStatus()}</div>`
   }
   <div id="view" ${!isP ? 'class="standalone"' : ""}></div>
  </div></main>`;
  renderView();
}

function renderView() {
  const content = $("#view");
  clearCharts();
  if (S.page === "projects") {
    content.innerHTML = S.projects.length
      ? `<div class="project-grid">${S.projects
          .map(
            (p, i) => `<article class="card project-card">
    <div class="row between"><i class="project-icon p${i % 4}">${icon("box", 24)}</i>${iconBtn("edit-project", "ellipsis", "Edit " + p.name, "subtle", p.id)}</div>
    <h2><button data-a="project" data-id="${p.id}">${esc(p.name)}</button></h2>
    <p class="muted">${p.run_count} runs &nbsp; · &nbsp; ${p.weight_count} weights</p></article>`,
          )
          .join("")}</div>`
      : empty(
          "layers",
          "Start tracking experiments",
          "Create a project for your model, or explore three example runs.",
          button("create-project", "New project", "plus", "primary") +
            button("import", "Load example", "chart-line"),
        );
  } else if (S.page === "all") content.innerHTML = runsView(S.all, true);
  else if (S.page === "alerts") {
    content.innerHTML = S.alerts.length
      ? `<div class="card rows">${S.alerts
          .map(
            (
              a,
            ) => `<button data-a="alert-run" data-id="${a.run_id}" data-project="${a.project_id}" class="item row ${a.seen ? "" : "unread"}">
    <i>${icon("trophy")}</i><span><strong>New ${a.mode === "max" ? "high" : "low"} for ${esc(a.phase)} / ${esc(a.metric)} · ${pretty(a.value)}</strong>
    <small>${esc(a.project)} · ${esc(a.run)} · Step ${a.step}</small></span>
    <span class="hint right">${date(a.created_at)}<small>${esc(a.delivery)}</small></span>${icon("chevron-right")}</button>`,
          )
          .join("")}</div>`
      : empty(
          "bell",
          "No records yet",
          "Choose a metric under Edit project to get notified when it sets a new record.",
          button("projects", "View projects", "layout-grid"),
        );
  } else if (S.tab === "charts") renderCharts();
  else if (S.tab === "runs") content.innerHTML = runsView(S.runs);
  else if (S.tab === "weights") content.innerHTML = weightsView();
  else content.innerHTML = configView();
}
function runsView(runs, all = false) {
  if (!runs?.length)
    return empty(
      "activity",
      "No runs yet",
      "Start a training or testing run from Python or the dashboard.",
      button("guide", "Quickstart", "code-xml"),
    );
  return `<div class="toolbar"><label class="search">${icon("search", 16)}<input placeholder="Search runs" aria-label="Search runs" id="search"></label><span class="hint" id="found">${runs.length} runs</span></div>
 <div class="table-wrap card"><table class="runs-table"><thead><tr><th>Run</th>${all ? "<th>Project</th>" : ""}<th>Status</th><th>Train step</th><th>Test step</th><th>Started</th><th></th></tr></thead><tbody>
 ${runs
   .map(
     (
       r,
     ) => `<tr><td><button class="link" data-a="details" data-id="${r.id}">${all ? "" : dot(r.id)} ${esc(r.name)}</button></td>
 ${all ? `<td class="run-project">${esc(S.projects.find((p) => p.id === r.project_id)?.name)}</td>` : ""}
 <td class="run-state">${badge(r.status)}</td>${["train", "test"]
   .map((phase) => {
     const step = Math.max(-1, ...Object.values(r.summary[phase]).map((o) => o.step));
     return `<td data-label="${phase} step">${step < 0 ? "—" : step.toLocaleString()}</td>`;
   })
   .join("")}
 <td data-label="Started">${date(r.created_at)}</td><td>${iconBtn("details", "chevron-right", "Run details", "subtle", r.id)}</td></tr>`,
   )
   .join("")}</tbody></table></div>`;
}
function weightsView() {
  return (
    `<div class="toolbar between"><span class="hint">${bytes(S.weights.reduce((n, w) => n + w.size, 0))} in this project</span>${button("upload", "Upload weights", "upload")}</div>` +
    (!S.weights.length
      ? empty(
          "hard-drive",
          "No model weights",
          "Store a checkpoint here or call run.save() from Python. Interrupted uploads can resume.",
          button("guide", "View Python example", "code-xml"),
        )
      : `<div class="card rows">${S.weights
          .map(
            (w) => `<div class="row item">
 <i>${icon("file")}</i><span><strong>${esc(w.name)}</strong><small>${esc(S.runs.find((r) => r.id === w.run_id)?.name || "Project")} · ${bytes(w.size)} · ${date(w.created_at)}</small>
 <small title="${w.sha256}">SHA-256 &nbsp; ${w.sha256.slice(0, 16)}…</small></span>
 <div class="right">${badge(w.status)}${w.status === "uploading" ? `<small>${Math.floor((w.received / w.size) * 100)}%</small>` : ""}</div>
 ${w.status === "ready" ? `<a class="iconbtn subtle" aria-label="Download weights" href="/api/v1/weights/${w.id}/download" download>${icon("download", 17)}</a>` : w.status === "uploading" || w.status === "failed" ? iconBtn("upload", "upload", "Resume with original file", "subtle", w.id) : ""}
 ${iconBtn("delete-weight", "trash", "Delete weights", "subtle", w.id)}</div>`,
          )
          .join("")}</div>`)
  );
}
function configTable(config) {
  return Object.keys(config).length
    ? `<div class="table-wrap"><table><tbody>${Object.entries(config)
        .map(
          ([k, v]) =>
            `<tr><td>${esc(k)}</td><td><code>${esc(typeof v === "string" ? v : JSON.stringify(v))}</code></td></tr>`,
        )
        .join("")}</tbody></table></div>`
    : '<p class="hint">No settings recorded.</p>';
}
function configView() {
  const p = project(),
    a = p.alert;
  return `<div class="toolbar between"><span class="hint">Each run keeps a snapshot of its starting configuration.</span><select id="snapshot" aria-label="Choose configuration"><option value="">Project defaults</option>${S.runs.map((r) => `<option value="${r.id}">${esc(r.name)}</option>`).join("")}</select></div>
 <div class="card box"><h3>Model settings</h3><div id="config-body">${configTable(p.config)}</div></div>
 <div class="card box"><h3>Record notifications</h3><p>${a ? `Notify on a new <strong>${esc(a.phase)} / ${esc(a.metric)}</strong> ${a.mode === "max" ? "maximum" : "minimum"} across all runs in this project.` : "Record alerts are off for this project."}</p>${button("edit-project", "Edit project", "settings-2")}</div>`;
}
async function sync(force = false) {
  if (
    !S.user ||
    S.demo ||
    S.busy ||
    modal.open ||
    !popup.hidden ||
    document.hidden ||
    document.body.classList.contains("side-open")
  )
    return;
  const epoch = S.epoch,
    pid = S.pid;
  S.busy = true;
  try {
    const [projects, alerts] = await Promise.all([api("/projects"), api("/alerts")]);
    if (epoch !== S.epoch || modal.open) return;
    const old = project(),
      changed = JSON.stringify(projects) !== JSON.stringify(S.projects);
    const changedAlerts = JSON.stringify(alerts) !== JSON.stringify(S.alerts);
    S.projects = projects;
    S.alerts = alerts;
    if (S.page === "project") {
      if (!project()) {
        return await showPage("projects");
      }
      const [runs, weights] = await Promise.all([
        api("/projects/" + pid + "/runs"),
        api("/projects/" + pid + "/weights"),
      ]);
      if (epoch !== S.epoch || modal.open) return;
      const newRuns = runs.filter((r) => !S.runs.some((other) => other.id === r.id));
      let update = JSON.stringify(runs) !== JSON.stringify(S.runs);
      const changedWeights = JSON.stringify(weights) !== JSON.stringify(S.weights);
      if (newRuns.length && S.selected.length < 3)
        S.selected = [...newRuns.slice(0, 3 - S.selected.length).map((r) => r.id), ...S.selected];
      const series = update || force ? await loadSeries() : S.series;
      if (epoch !== S.epoch || modal.open) return;
      Object.assign(S, { series, runs, weights });
      if (changed || changedWeights || force || !old) paint();
      else if (update && S.tab === "charts" && popup.hidden) renderView();
      else if (update && S.tab === "runs" && !$("#search")?.value) renderView();
    } else if (S.page === "all" && !$("#search")?.value) await showPage("all");
    else if (force || changed || (S.page === "alerts" && changedAlerts)) paint();
    const count = alerts.filter((a) => !a.seen).length;
    if ($("#alert-count")) {
      $("#alert-count").hidden = !count;
      $("#alert-count").textContent = count;
    }
    if ($("#sync")) $("#sync").innerHTML = "<i></i>Live sync";
    if (force) toast("Workspace refreshed");
  } catch (e) {
    if ($("#sync")) $("#sync").textContent = "Reconnecting…";
    if (force) toast(e.message, true);
  } finally {
    S.busy = false;
  }
}
