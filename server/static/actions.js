let handler = null,
  cancelUpload = null;
function setDrawer(open) {
  const main = $("main");
  if (!main || document.body.classList.contains("side-open") === open) return;
  document.body.classList.toggle("side-open", open);
  main.inert = open;
  const toggle = main.querySelector('[data-a="sidebar"]');
  toggle.setAttribute("aria-expanded", String(open));
  const target = open ? $('aside [data-a="sidebar"]') : toggle;
  target.focus({ preventScroll: true });
}
function dialog(title, html, cls = "") {
  popup.hidden = true;
  setDrawer(false);
  modal.className = cls;
  modal.innerHTML = `<div class="dialog-head row between"><h2>${esc(title)}</h2>${iconBtn("close", "x", "Close")}</div><section>${html}</section>`;
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
  modal.querySelector("input:not([type=checkbox])")?.focus();
}
function form(title, html, submit, callback, extra = "", danger = false) {
  if (S.demo) {
    dialog(
      title,
      "<fieldset disabled>" +
        html +
        '</fieldset><div class="dialog-actions row"><small>Read-only sample workspace</small>' +
        button("close", "Done", null, "primary") +
        "</div>",
    );
    return;
  }
  handler = callback;
  dialog(
    title,
    `<form id="dialog-form">${html}
 <div class="form-error" role="alert"></div><div class="row dialog-actions">${extra}${button("close", "Cancel")}<button class="btn ${danger ? "danger" : "primary"}">${esc(submit)}</button></div></form>`,
  );
}
function confirmAction(title, body, verb, callback) {
  form(
    title,
    `<p>${esc(body)}</p>`,
    verb,
    async () => {
      await callback();
      modal.close();
    },
    "",
    true,
  );
}
function menu(el, html, cls = "") {
  const rect = el.getBoundingClientRect();
  popup.innerHTML = html;
  popup.className = cls;
  popup.hidden = false;
  const box = popup.getBoundingClientRect();
  popup.style.left = Math.max(8, Math.min(innerWidth - box.width - 10, rect.left)) + "px";
  popup.style.top =
    Math.max(
      8,
      Math.min(
        innerHeight - box.height - 8,
        rect.bottom + 6 + box.height > innerHeight ? rect.top - box.height - 6 : rect.bottom + 6,
      ),
    ) + "px";
  popup.querySelector("button,input")?.focus({ preventScroll: true });
}
function keyReveal(value, kind = "key") {
  const key = kind === "key";
  dialog(
    key ? "Your new API key" : "Save your recovery code",
    `<p>${key ? "Copy this key now. Store it as LOSSY_API_KEY on your training machine." : "Keep this one-time recovery code in a password manager. You will need it to reset your password."} This is the only time it will be shown.</p>
 ${codebox(value)}<div class="dialog-actions row">${button(key ? "keys" : "close", key ? "Done" : "I’ve saved it", "check", "primary")}</div>`,
  );
}
async function keyDialog() {
  if (S.demo) return demoNotice();
  const keys = await api("/keys");
  form(
    "API keys",
    `<p class="muted">Each key can read and write your projects, runs and weights. Use one per device.</p>
 <div class="rows">${keys.map((k) => `<div class="row item"><span><strong>${esc(k.name)}</strong><small>${esc(k.prefix)}… · ${date(k.created_at)}</small></span>${iconBtn("revoke", "trash", "Revoke key", "subtle", k.id)}</div>`).join("")}</div>
 ${field("New key name", input("name", "Training workstation", "", "required maxlength=96"))}`,
    "Create key",
    async (data) => {
      const result = await api("/keys", "POST", { name: data.name });
      keyReveal(result.key);
    },
  );
}
async function settings() {
  if (S.demo) return demoNotice();
  const user = (S.user = await api("/me"));
  dialog(
    "Account settings",
    `<p>${esc(user.email)}</p>
 <div class="box card"><h3>Checkpoint storage</h3><progress value="${user.used}" max="${user.quota}"></progress><small>${bytes(user.used)} of ${bytes(user.quota)} reserved</small></div>
 <div class="box card"><h3>Phone notifications</h3>
 ${user.push_url ? (user.topic ? `<p>Subscribe to this topic in the ntfy app. Keep the address private.</p>${codebox(user.push_url + "/" + user.topic)}${button("push-off", "Disable phone alerts", "bell")}` : `<p>Enable ntfy to share project names, run names and record values with <b>${esc(user.push_url)}</b>. Anyone with the private topic can read them. Configure records in Edit project.</p>${button("push-on", "Enable phone alerts", "bell-ring")}`) : "<p>In-app alerts are available. Set NTFY_URL on the server to enable optional phone alerts.</p>"}</div>
 <div class="row between">${button("delete-account", "Delete account", "trash", "warn subtle")}${button("logout", "Sign out", "log-out")}</div>`,
  );
}
function guide(r) {
  const url = S.demo ? "https://your-lossy.example" : location.origin;
  const invocation = r
    ? `project=${JSON.stringify(S.projects.find((p) => p.id === r.project_id).name)},\n    resume="${r.id}"`
    : `project=${JSON.stringify(project()?.name || "Image classifier")},\n    config={"lr": 0.001}`;
  dialog(
    r ? "Connect this run" : "Python quickstart",
    `<p>Run this from the unpacked project folder. If your host has published the SDK to PyPI, you can install <code>lossy-tracker</code> there instead. Create a training API key in this dashboard.</p>
 ${codebox(`python -m pip install ./client\nexport LOSSY_URL="${url}"\nexport LOSSY_API_KEY="your-key"`)}
 <p>${r ? "Resume this run. Each phase continues at its next step." : "Start a run and send scalar values from your training loop."}</p>
 ${codebox(`import lossy_tracker as lossy\n\nwith lossy.init(\n    ${invocation}\n) as run:\n    run.log({"loss": 0.23})\n    run.test({"accuracy": 0.94})\n    # run.save("best.pt")`)}
 <p class="hint">The context manager marks a run finished on exit. Use run.log_many() for batches. Metrics sync every five seconds.</p>
 <div class="dialog-actions row">${S.demo ? "" : button("keys", "API keys", "key-round")}${button("close", "Done", null, "primary")}</div>`,
    "medium",
  );
}
function parseConfig(raw) {
  const v = JSON.parse(raw || "{}");
  if (!v || typeof v !== "object" || Array.isArray(v)) throw Error("Model settings must be a JSON object.");
  return v;
}
function jsonField(
  config,
  label = "Model settings",
  hint = "JSON defaults for new runs. Existing snapshots are preserved.",
) {
  return field(
    label,
    `<textarea rows="5" name="config" spellcheck="false">${esc(JSON.stringify(config || {}, null, 2))}</textarea>`,
    hint,
  );
}
function projectForm(p) {
  const a = p?.alert;
  form(
    p ? "Edit project" : "New project",
    `${field("Project name", input("name", "Image classifier", p?.name, "required maxlength=96"))}
 ${field("Description", input("description", "Optional", p?.description, "maxlength=500"))}
 ${jsonField(p?.config)}
 <label class="check"><input type="checkbox" name="notify" id="notify" ${a ? "checked" : ""}>Notify me about new records</label>
 <div class="alert-settings" ${a ? "" : "hidden"}>${field("Phase", `<select name="phase"><option value="test">Test</option><option value="train" ${selected(a?.phase, "train")}>Training</option></select>`)}
 ${field("Metric", input("metric", "accuracy", a?.metric || "accuracy", "maxlength=80"))}
 ${field("Record", `<select name="mode"><option value="max">Maximum</option><option value="min" ${selected(a?.mode, "min")}>Minimum</option></select>`)}
 <small>Use the exact logged metric name. The first value sets the baseline across runs.</small></div>`,
    p ? "Save changes" : "Create project",
    async (data) => {
      if (S.demo) return demoNotice();
      const body = {
        name: data.name.trim(),
        description: data.description,
        config: parseConfig(data.config),
        alert: data.notify ? { phase: data.phase, metric: data.metric.trim(), mode: data.mode } : null,
      };
      const updated = await api("/projects" + (p ? "/" + p.id : ""), p ? "PATCH" : "POST", body);
      modal.close();
      if (p) {
        S.projects = S.projects.map((x) => (x.id === p.id ? { ...x, ...updated } : x));
        paint();
      } else await loadWorkspace(updated.id);
      toast(p ? "Project updated" : "Project created");
    },
    p ? button("delete-project", "Delete", "trash", "warn subtle", p.id) : "",
  );
}
function runForm() {
  if (!S.projects.length) return projectForm();
  form(
    "New run",
    `${field("Project", `<select name="project">${S.projects.map((p) => `<option value="${p.id}" ${selected(S.pid, p.id)}>${esc(p.name)}</option>`).join("")}</select>`)}
 ${field("Run name", input("name", "resnet-50-v4", "", "required maxlength=96"))}
 ${jsonField({}, "Run overrides", "These values override matching project defaults. Connect using the Python snippet shown next.")}`,
    "Create run",
    async (data) => {
      if (S.demo) return demoNotice();
      const run = await api("/projects/" + data.project + "/runs", "POST", {
        name: data.name,
        config: parseConfig(data.config),
      });
      S.projects.find((p) => p.id === data.project).run_count++;
      await openProject(data.project, "charts", [run.id]);
      guide(run);
    },
  );
}
function runDetails(r) {
  const stats = ["train", "test"]
    .flatMap((phase) =>
      Object.entries(r.summary[phase]).map(
        ([metric, m]) =>
          `<tr><td>${phase} / ${esc(metric)}</td><td data-label="Step">${m.step}</td><td data-label="Latest">${pretty(m.value)}</td><td data-label="Min">${pretty(m.min)}</td><td data-label="Max">${pretty(m.max)}</td></tr>`,
      ),
    )
    .join("");
  dialog(
    r.name,
    `<div class="row">${badge(r.status)}<span class="hint">Started ${date(r.created_at)}</span></div>
 ${codebox(r.id)}${stats ? `<div class="table-wrap card"><table class="metric-table"><thead><tr><th>Metric</th><th>Step</th><th>Latest</th><th>Min</th><th>Max</th></tr></thead><tbody>${stats}</tbody></table></div>` : ""}
 <h3>Model settings</h3>${configTable(r.config)}
 <div class="dialog-actions row">${S.demo ? "" : button("status", r.status === "running" ? "Finish" : "Resume", null, "", r.id) + button("connect", "Python", "code-xml", "", r.id)}${button("one", "View charts", "chart-line", "primary", r.id)}</div>`,
    "medium",
  );
}
function compare(el) {
  menu(
    el,
    `<div class="menutitle">Compare up to 8 runs</div>
 <div class="options">${S.runs.map((r) => `<label class="check"><input name="compare" type="checkbox" value="${r.id}" ${S.selected.includes(r.id) ? "checked" : ""}>${dot(r.id)}<span>${esc(r.name)}</span></label>`).join("")}</div>
 <div class="row between">${button("clear-selection", "Clear", null, "subtle compact")}${button("apply", "Apply", null, "primary compact")}</div>`,
    "compare",
  );
}
async function selectRuns(ids) {
  if (ids.length > 8 || !ids.length) return toast("Select between 1 and 8 runs.", true);
  popup.hidden = true;
  const epoch = ++S.epoch;
  const old = S.selected;
  S.selected = ids;
  try {
    const series = await loadSeries();
    if (epoch !== S.epoch) return;
    S.series = series;
    S.tab = "charts";
    paint();
  } catch (e) {
    if (S.epoch === epoch) S.selected = old;
    throw e;
  }
}
function uploadDialog(w) {
  const pid = S.pid;
  form(
    "Upload weights",
    `<p>Choose the same file and run to resume an interrupted upload. Each chunk is checked before the full file is verified.</p>
 ${field("Link to run", `<select name="run"><option value="">Project only</option>${S.runs.map((r) => `<option value="${r.id}" ${selected(r.id, w?.run_id)}>${esc(r.name)}</option>`).join("")}</select>`)}
 ${field("Checkpoint", '<input name="file" type="file" required>')}
 <progress id="upload-progress" value="0" max="100"></progress><small id="progress-text">Transfer in chunks up to 4 MiB</small>`,
    "Upload",
    async (data) => {
      if (S.demo) return demoNotice();
      const f = data.file,
        run_id = data.run || null;
      if (!f.size) throw Error("Choose a nonempty checkpoint.");
      if (w && (w.name !== f.name || w.size !== f.size || w.run_id !== run_id))
        throw Error("Choose the original file and run to resume.");
      const controller = (cancelUpload = new AbortController());
      const signal = controller.signal,
        hash = sha256.create();
      const show = (msg, n) => {
        $("#progress-text").textContent = msg + " · " + Math.floor((100 * n) / f.size) + "%";
        $("#upload-progress").value = (100 * n) / f.size;
      };
      let n = 4 * 1024 ** 2;
      for (let offset = 0; offset < f.size; offset += n) {
        signal.throwIfAborted();
        hash.update(new Uint8Array(await f.slice(offset, offset + n).arrayBuffer()));
        show("Reading file", Math.min(offset + n, f.size));
      }
      signal.throwIfAborted();
      const hex = (arr) => Array.from(arr, (x) => x.toString(16).padStart(2, "0")).join("");
      const checksum = hex(hash.digest());
      if (w && w.sha256 !== checksum) throw Error("The file checksum differs. Choose the original file.");
      let file = await api(
        "/projects/" + pid + "/weights",
        "POST",
        { name: f.name, run_id, size: f.size, sha256: checksum },
        {},
        signal,
      );
      n = Math.min(file.max_chunk, n);
      let retries = 0;
      while (file.received < f.size) {
        signal.throwIfAborted();
        const offset = file.received;
        show("Uploading", offset);
        const chunk = new Uint8Array(await f.slice(offset, offset + n).arrayBuffer());
        try {
          file = await api(
            `/weights/${file.id}/chunk?offset=${offset}`,
            "PUT",
            chunk,
            { "Content-Type": "application/octet-stream", "X-Chunk-SHA256": hex(sha256(chunk)) },
            signal,
          );
          retries = 0;
        } catch (e) {
          if (e.status === 413 && chunk.length > 16384) {
            n = Math.max(16384, Math.floor(chunk.length / 2));
            continue;
          }
          if (signal.aborted || retries >= 3 || (e.status && e.status < 500 && e.status !== 429)) throw e;
          await new Promise((ok) => setTimeout(ok, 600 * 2 ** retries++));
        }
      }
      cancelUpload = null;
      modal.close();
      toast(file.status === "ready" ? "Checkpoint already stored" : "Uploaded. Verifying the complete file…");
      await openProject(pid, "weights", S.selected);
    },
  );
}
const getRun = (id) => (S.page === "all" ? S.all : S.runs).find((r) => r.id === id);
const actions = {
  auth: (_, id) => auth(id),
  demo,
  exit: () => {
    reset();
    auth();
  },
  sidebar: () => setDrawer(!document.body.classList.contains("side-open")),
  switcher: (el) =>
    menu(
      el,
      button("projects", "All projects", "layout-grid", "subtle") +
        '<div class="project-choices">' +
        projectLinks() +
        "</div>" +
        button("create-project", "New project", "plus", "subtle"),
      "switcher",
    ),
  close: () => modal.close(),
  refresh: () => sync(true),
  projects: () => showPage("projects"),
  all: () => showPage("all"),
  alerts: () => showPage("alerts"),
  project: (_, id) => openProject(id),
  tab: (_, id) => {
    S.tab = id;
    paint();
  },
  "edit-project": (_, id) => projectForm(id ? S.projects.find((p) => p.id === id) : project()),
  "create-project": () => projectForm(),
  "delete-project": (_, id) => {
    if (S.demo) return demoNotice();
    const p = S.projects.find((p) => p.id === id);
    confirmAction(
      "Delete project?",
      `Permanently delete “${p.name}”, all its runs, metrics, alerts and weights?`,
      "Delete project",
      async () => {
        await api("/projects/" + id, "DELETE");
        await loadWorkspace();
        toast("Project deleted");
      },
    );
  },
  "new-run": runForm,
  details: (_, id) => runDetails(getRun(id)),
  one: (_, id) => {
    modal.close();
    return openProject(getRun(id).project_id, "charts", [id]);
  },
  connect: (_, id) => guide(getRun(id)),
  status: async (_, id) => {
    const r = getRun(id);
    await api("/runs/" + id, "PATCH", { status: r.status === "running" ? "finished" : "running" });
    modal.close();
    await openProject(r.project_id, "runs");
  },
  compare,
  isolate: (_, id) =>
    selectRuns(
      S.selected.length === 1 && S.runs.length > 1
        ? [
            id,
            ...S.runs
              .filter((r) => r.id !== id)
              .slice(0, 2)
              .map((r) => r.id),
          ]
        : [id],
    ),
  apply: () => selectRuns([...popup.querySelectorAll("input:checked")].map((el) => el.value)),
  "clear-selection": () => popup.querySelectorAll("input").forEach((el) => (el.checked = false)),
  layout: () => {
    S.wide = !S.wide;
    renderView();
  },
  expand: (_, i) => expandChart(+i),
  "chart-menu": (el, i) =>
    menu(
      el,
      button("csv", "Export raw CSV", "file-down", "subtle", i) +
        button("png", "Download PNG", "image", "subtle", i),
    ),
  csv: (_, i) => exportCSV(+i),
  png: (_, i) => {
    const canvas = charts[i].canvas;
    const out = document.createElement("canvas");
    out.width = canvas.width;
    out.height = canvas.height;
    const ctx = out.getContext("2d");
    ctx.fillStyle = "white";
    ctx.fillRect(0, 0, out.width, out.height);
    ctx.drawImage(canvas, 0, 0);
    out.toBlob((blob) => downloadData(blob, chartTitle(groups[i]) + ".png"));
  },
  "mark-read": async () => {
    if (!S.demo) await api("/alerts/read", "POST", {});
    S.alerts.forEach((a) => (a.seen = true));
    paint();
  },
  "alert-run": (el, id) => openProject(el.dataset.project, "charts", [id]),
  settings,
  profile: (el) =>
    menu(
      el,
      S.demo
        ? window.STANDALONE
          ? button("guide", "Quickstart", "book-open", "subtle")
          : button("exit", "Exit demo", "log-out", "subtle")
        : button("settings", "Account settings", "settings", "subtle") +
            button("logout", "Sign out", "log-out", "subtle"),
    ),
  keys: keyDialog,
  guide: () => guide(),
  revoke: (_, id) =>
    confirmAction(
      "Revoke key?",
      "Clients using this key will lose access immediately.",
      "Revoke",
      async () => {
        await api("/keys/" + id, "DELETE");
        toast("API key revoked");
      },
    ),
  "push-on": async () => {
    await api("/me/push", "PATCH", { enabled: true });
    await settings();
  },
  "push-off": async () => {
    await api("/me/push", "PATCH", { enabled: false });
    await settings();
  },
  "delete-account": () =>
    form(
      "Delete account?",
      `<p>All projects, runs, checkpoints and credentials will be permanently deleted. Confirm with your password.</p>${field("Password", input("password", "", "", 'type="password" autocomplete="current-password" required'))}`,
      "Delete account",
      async (data) => {
        await api("/me", "DELETE", data);
        reset();
        auth();
        toast("Account deleted");
      },
      "",
      true,
    ),
  logout: async () => {
    await api("/auth/logout", "POST", {});
    reset();
    auth();
  },
  upload: (_, id) => uploadDialog(S.weights.find((w) => w.id === id)),
  "delete-weight": (_, id) =>
    confirmAction(
      "Remove checkpoint?",
      `Permanently remove “${S.weights.find((w) => w.id === id).name}”?`,
      "Remove",
      async () => {
        await api("/weights/" + id, "DELETE");
        await openProject(S.pid, "weights", S.selected);
      },
    ),
  copy: async (el) => {
    const p = el.parentNode.querySelector("pre");
    try {
      await navigator.clipboard.writeText(p.textContent);
      el.innerHTML = icon("check", 16);
    } catch {
      const r = document.createRange();
      r.selectNodeContents(p);
      window.getSelection().removeAllRanges();
      window.getSelection().addRange(r);
    }
  },
  import: async (el) => {
    el.disabled = true;
    el.textContent = "Loading example…";
    try {
      await importExample();
    } finally {
      el.disabled = false;
      el.textContent = "Load example";
    }
  },
};
document.addEventListener("click", async (event) => {
  const el = event.target.closest("[data-a]");
  if (!popup.contains(event.target) || (el && !["clear-selection", "apply"].includes(el.dataset.a)))
    popup.hidden = true;
  if (!el) return;
  if (el.closest("aside") && el.dataset.a !== "sidebar" && el.dataset.a !== "profile") setDrawer(false);
  try {
    await actions[el.dataset.a]?.(el, el.dataset.id);
  } catch (e) {
    toast(e.message, true);
  }
});
document.addEventListener("change", (event) => {
  const t = event.target;
  if (t.id === "smoothing") {
    S.smoothing = Number(t.value);
    renderView();
  }
  if (t.id === "snapshot")
    $("#config-body").innerHTML = configTable(t.value ? getRun(t.value).config : project().config);
  if (t.id === "notify") $(".alert-settings").hidden = !t.checked;
});
document.addEventListener("input", (e) => {
  if (e.target.id === "search") {
    let count = 0;
    document.querySelectorAll("tbody tr").forEach((tr) => {
      tr.hidden = !tr.textContent.toLowerCase().includes(e.target.value.toLowerCase());
      if (!tr.hidden) count++;
    });
    $("#found").textContent = count + " runs";
  }
});
document.addEventListener("submit", async (event) => {
  event.preventDefault();
  const formEl = event.target,
    data = Object.fromEntries(new FormData(formEl));
  const error = formEl.querySelector(".form-error"),
    btn = formEl.querySelector("button:not([type=button])");
  error.textContent = "";
  btn.disabled = true;
  try {
    if (formEl.id === "auth") {
      const result = await api("/auth/" + formEl.dataset.mode, "POST", data);
      if (result.recovery_code) keyReveal(result.recovery_code, "recovery");
      await loadWorkspace();
    } else await handler(data);
  } catch (e) {
    if (e.name !== "AbortError") {
      if (error.isConnected) error.textContent = e.message;
      else toast(e.message, true);
    }
  } finally {
    btn.disabled = false;
  }
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    popup.hidden = true;
    setDrawer(false);
  }
});
window.addEventListener("resize", () => {
  popup.hidden = true;
  if (innerWidth > 820) setDrawer(false);
});
window.addEventListener("scroll", () => (popup.hidden = true));
modal.addEventListener("close", () => {
  cancelUpload?.abort();
  cancelUpload = null;
  enlarged?.destroy();
  enlarged = null;
  if (!modal.open) modal.innerHTML = "";
});
async function boot() {
  Chart.defaults.font.family = "Inter, sans-serif";
  Chart.defaults.font.size = 11.5;
  // Chart.js measures canvas text once at creation.
  if (document.fonts) {
    await Promise.allSettled([document.fonts.load("500 11px Plex"), document.fonts.load("500 14px Inter")]);
  }
  if (window.STANDALONE) return demo();
  try {
    S.info = await api("/info");
    await loadWorkspace();
  } catch (e) {
    auth();
    if (e.status !== 401) toast("Could not reach lossy. Check your connection.", true);
  }
  setInterval(() => sync(), 5000);
}
boot();
