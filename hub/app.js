// MiA manager page. Talks to the hub: GET api/status, POST api/... with the X-Mia header.
const $ = (id) => document.getElementById(id);
let workspacePort = null;  // from api/status

// --- theme: Auto follows the system setting, Light and Dark are fixed ---
const systemDark = matchMedia("(prefers-color-scheme: dark)");
function applyTheme(pick) {
  localStorage.setItem("mia-theme", pick);
  const dark = pick === "dark" || (pick === "auto" && systemDark.matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  document.querySelectorAll("[data-theme-pick]").forEach((b) => b.classList.toggle("active", b.dataset.themePick === pick));
  setWorkspaceLinks();
}
// The Workspace opens in the theme picked here (it reads ?theme=light|dark); Auto lets it follow the system too.
function setWorkspaceLinks() {
  if (!workspacePort) return;
  const pick = localStorage.getItem("mia-theme") || "auto";
  const href = `${location.protocol}//${location.hostname}:${workspacePort}/` + (pick === "auto" ? "" : `?theme=${pick}`);
  $("workspace").href = $("workspace-open").href = href;
}
systemDark.addEventListener("change", () => applyTheme(localStorage.getItem("mia-theme") || "auto"));
document.querySelectorAll("[data-theme-pick]").forEach((b) => b.addEventListener("click", () => applyTheme(b.dataset.themePick)));
applyTheme(localStorage.getItem("mia-theme") || "auto");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" }[c]));
const post = (path, body) => fetch(path, { method: "POST",
  headers: { "Content-Type": "application/json", "X-Mia": "1" }, body: JSON.stringify(body) });
const api = async (path, body) => (await post(path, body)).json();
const gb = (n) => (n / 1e9).toFixed(1) + " GB";
let pulling = false;
let polling = null;  // follows section 4 while the local model service starts or stops
let localService = null;  // what control said last, incl. whether Ollama is downloaded

async function refresh() {
  const s = await (await fetch("api/status")).json();
  const cur = s.models.find((m) => m.name === s.current);
  const L = s.local;

  $("workspace").classList.toggle("primary", Boolean(cur));
  $("n1").classList.toggle("done", s.providers.some((p) => p.connected) || L.enabled);
  $("n2").classList.toggle("done", Boolean(cur));
  $("banner").className = "banner" + (cur ? " ok" : "");
  $("banner").innerHTML = cur
    ? `<b>Ready.</b> The AI uses <b>${esc(cur.upstream)}</b> (${esc(cur.provider_label)}).`
    : "<b>Start here:</b> connect a free AI model below. It takes about a minute.";
  $("v-base").textContent = `http://localhost:${s.hub_port}`;
  $("v-key").textContent = s.gateway_key;
  workspacePort = s.workspace.port;
  setWorkspaceLinks();
  renderProjectsFolder(s.workspace);
  $("workspace-msg").className = "msg " + (s.workspace.running ? "muted" : "bad");
  $("workspace-msg").textContent = s.workspace.running ? "" : "The Workspace is not running yet. Run ./mia up, or see ./mia logs workspace.";

  $("providers").innerHTML = s.providers.map((p, i) => `
    <div class="box ${p.connected ? "connected" : ""}">
      <div class="row">
        <b class="grow">${esc(p.label)} ${i === 0 ? '<span class="badge rec">Recommended</span>' : ""}
          ${p.connected ? `<span class="badge ok">Connected ${esc(p.key_hint)}</span>` : ""}</b>
        ${p.connected ? `<button class="btn" data-remove="${p.id}">Remove key</button>` : ""}
      </div>
      <div class="muted">${esc(p.about)}</div>
      ${p.connected ? "" : `
        <ol class="steps">
          <li><a href="${esc(p.key_url)}" target="_blank" rel="noopener">Open ${esc(p.label)} ↗</a>. ${esc(p.steps)}</li>
          <li>Paste the key and click Connect:
            <div class="row" style="margin-top:6px">
              <input type="password" id="key-${p.id}" placeholder="Paste the key here" autocomplete="off">
              <button class="btn primary" data-connect="${p.id}">Connect</button>
            </div></li>
        </ol>`}
      <div class="msg" id="msg-${p.id}"></div>
    </div>`).join("");

  // The usual models first; each provider's other current models in a fold below them.
  const more = {};
  const wasOpen = new Set([...document.querySelectorAll("details.more[open]")].map((d) => d.dataset.label));
  s.models.filter((m) => m.more).forEach((m) => (more[m.provider_label] ??= []).push(m));
  $("models").innerHTML = `
    <label class="choice"><input type="radio" name="model" value="" ${s.chosen ? "" : "checked"}>
      <div class="grow"><b>Automatic</b><div class="muted">The first connected model in this list${!s.chosen && cur ? `, now ${esc(cur.upstream)}` : ""}.</div></div></label>` +
    s.models.filter((m) => !m.more).map(modelChoice).join("") +
    Object.entries(more).map(([label, ms]) => `
    <details class="more" data-label="${esc(label)}" ${wasOpen.has(label) || ms.some((m) => m.name === s.chosen) ? "open" : ""}>
      <summary>More models from ${esc(label)} (${ms.length}), as offered now</summary>
      ${ms.map(modelChoice).join("")}
    </details>`).join("");

  function modelChoice(m) {
    return `
    <label class="choice ${m.enabled ? "" : "off"}">
      <input type="radio" name="model" value="${esc(m.name)}" ${m.enabled ? "" : "disabled"} ${s.chosen === m.name ? "checked" : ""}>
      <div class="grow">
        <b>${esc(m.upstream)}</b> <span class="muted">· ${esc(m.provider_label)} · ${esc(m.about)}</span>
        ${m.enabled ? "" : `<div class="muted">Connect ${esc(m.provider_label)} first.</div>`}
        <div class="msg" id="test-${esc(m.name)}"></div>
      </div>
      ${m.enabled ? `<button class="btn" data-test="${esc(m.name)}">Test</button>` : ""}
    </label>`;
  }

  renderLocal(L);
  loadDisk().catch(() => {});
}

// Section 5: what MiA takes on disk, and cleaning up
const NAMES = { hub: "Manager", workspace: "Workspace with the chat", control: "Helper", ollama: "Ollama (runs local models)" };
async function loadDisk() {
  const d = await (await fetch("api/disk")).json();
  const localOn = $("local-on").checked;
  const rows = (d.images?.images || []).map((i) => `
    <div class="item"><div class="grow">${esc(NAMES[i.name] || i.name)} <span class="muted">· program (${esc(i.image)})</span></div>
      <span class="muted">${gb(i.size)}</span>
      ${i.name === "ollama" ? (localOn ? '<span class="muted">switch off section 4 to remove</span>'
                                       : '<button class="btn" data-remove-ollama>Remove</button>') : ""}</div>`);
  if (d.models != null) rows.push(`
    <div class="item"><div class="grow">Local models <span class="muted">· data/ollama</span></div>
      <span class="muted">${gb(d.models)}</span>
      ${d.models ? '<button class="btn" data-delete-all>Delete all</button>' : ""}</div>`);
  else if (d.images?.images?.some((i) => i.name === "ollama")) rows.push(`
    <div class="item"><div class="grow">Local models <span class="muted">· data/ollama</span></div>
      <span class="muted">switch on section 4 to see or delete them, or run ./mia clean</span></div>`);
  const total = (d.images?.images || []).reduce((n, i) => n + i.size, 0) + (d.models || 0);
  $("disk").innerHTML = d.images ? rows.join("") + `<div class="item"><b class="grow">In all</b><b>${gb(total)}</b></div>`
    : '<p class="muted">The helper that measures this is not running. Run ./mia up.</p>';
}

function renderProjectsFolder(W) {
  const P = W.projects;
  $("pf-dir").textContent = P?.dir || (W.projects_chosen ?? "data/projects");
  if (P?.busy) {
    $("pf-msg").className = "msg muted"; $("pf-msg").textContent = "Restarting the Workspace with this folder…";
    setTimeout(() => refresh().catch(() => {}), 2000);
  } else if (P?.error) {
    $("pf-msg").className = "msg bad"; $("pf-msg").textContent = `Could not restart the Workspace: ${P.error}`;
  } else if ($("pf-msg").textContent.startsWith("Restarting")) {
    $("pf-msg").className = "msg ok"; $("pf-msg").textContent = "Done. Reload the Workspace to see the projects in this folder.";
  }
}

async function setProjectsFolder(dir, button) {
  button.disabled = true;
  $("pf-msg").className = "msg muted"; $("pf-msg").textContent = "Checking the folder…";
  const r = await api("api/projects", { dir });
  button.disabled = false;
  if (!r.ok) { $("pf-msg").className = "msg bad"; $("pf-msg").textContent = r.error?.message || "Could not change the folder."; return; }
  $("pf-form").hidden = true;
  $("pf-msg").textContent = "Restarting the Workspace with this folder…";
  refresh();
}

function renderLocal(L) {
  // Section 4: models on this PC
  $("limits").textContent = `${L.memory} of memory and processor cores ${L.cores}`;
  $("local-on").checked = L.enabled;
  $("local-label").textContent = L.enabled ? "On" : "Off";
  $("local-body").hidden = !(L.enabled && L.running);  // downloads need the running service
  // The control container starts and stops Ollama; follow it until it is done.
  const S = L.service, busy = Boolean(S && S.busy);
  localService = S;
  const waiting = busy || (L.enabled && !L.running && S && !S.error);
  clearTimeout(polling);
  polling = null;
  // Only section 4 is redrawn meanwhile (a key being typed in section 1 stays); all of it once done.
  if (waiting) polling = setTimeout(async () => {
    try {
      const L2 = (await (await fetch("api/status")).json()).local;
      const S2 = L2.service;
      if (S2 && S2.busy || (L2.enabled && !L2.running && S2 && !S2.error)) renderLocal(L2); else refresh();
    } catch { polling = null; }
  }, 3000);
  $("local-msg").className = "msg " + (S && S.error ? "bad" : "muted");
  $("local-msg").textContent =
    S && S.error ? `Could not ${S.on ? "start" : "stop"} the local model service: ${S.error}. Try switching again, or run ./mia up.`
    : busy ? (S.on ? "Starting the local model service (the first time it downloads several GB)… " : "Stopping the local model service… ") + (S.line || "")
    : L.enabled && !L.running ? (S ? "Starting the local model service…" : "The helper that starts the local model service is not running yet. If this stays, run ./mia up.")
    : "";
  if (!L.enabled || !L.running) return;
  const names = new Set(L.installed.map((m) => m.name));
  const loaded = new Set(L.loaded);
  const chatTags = L.installed.map((m) => m.name);
  $("autocomplete").innerHTML = [...new Set([L.autocomplete, ...chatTags])].map((n) =>
    `<option ${n === L.autocomplete ? "selected" : ""}>${esc(n)}</option>`).join("");
  $("ac-note").textContent = names.has(L.autocomplete) ? "" : "Not downloaded yet: download it below.";
  $("suggested").innerHTML = L.suggested.map((m) => `
    <div class="item"><div class="grow"><b>${esc(m.name)}</b> <span class="muted">· ${esc(m.size)} · ${esc(m.use)}</span></div>
      ${names.has(m.name) ? '<span class="badge ok">Downloaded</span>' : `<button class="btn" data-pull="${esc(m.name)}">Download</button>`}</div>`).join("");
  $("suggested-hf").innerHTML = L.suggested_hf.map((m) => `
    <div class="item"><div class="grow"><a href="https://huggingface.co/${esc(m.repo)}" target="_blank" rel="noopener">${esc(m.repo.split("/")[1].replace(/-GGUF$/i, ""))}</a>
      <span class="muted">· ${esc(m.size)} · ${esc(m.use)}</span></div>
      ${names.has(m.name) ? '<span class="badge ok">Downloaded</span>' : `<button class="btn" data-pull="${esc(m.name)}">Download</button>`}</div>`).join("");
  $("installed").innerHTML = L.installed.sort((a, b) => a.name.localeCompare(b.name)).map((m) => `
    <div class="item"><b class="grow">${esc(m.name)}</b>
      <span class="muted">${gb(m.size)}${loaded.has(m.name) ? " · in memory" : ""}</span>
      <button class="btn" data-delete="${esc(m.name)}">Delete</button></div>`).join("") +
    (L.installed.length ? `<div class="item"><span class="grow"></span><button class="btn" data-delete-all>Delete all</button></div>`
                        : '<p class="muted">Nothing downloaded yet.</p>');
}

function copy(text, button) {
  navigator.clipboard.writeText(text).then(() => { button.textContent = "Copied"; setTimeout(() => (button.textContent = "Copy"), 1500); });
}

document.addEventListener("click", async (e) => {
  const el = e.target.closest("button");
  if (!el) return;
  const d = el.dataset;
  if (d.tab) {
    document.querySelectorAll("[data-tab]").forEach((b) => b.classList.toggle("active", b === el));
    document.querySelectorAll("[id^=tab-]").forEach((t) => (t.hidden = t.id !== "tab-" + d.tab));
  } else if (d.copy) {
    copy($(d.copy).textContent, el);
  } else if (d.copyText) {
    copy(d.copyText, el);
  } else if (d.connect) {
    const key = $("key-" + d.connect).value.trim(), msg = $("msg-" + d.connect);
    if (!key) { msg.className = "msg bad"; msg.textContent = "Paste the key first."; return; }
    el.disabled = true; msg.className = "msg muted"; msg.textContent = "Checking the key…";
    const r = await api("api/key", { provider: d.connect, key });
    if (r.ok) return refresh();
    el.disabled = false; msg.className = "msg bad"; msg.textContent = r.error;
  } else if (d.remove) {
    if (confirm("Remove this key from MiA?")) { await api("api/key", { provider: d.remove, key: "" }); refresh(); }
  } else if (d.test) {
    e.preventDefault();
    const out = $("test-" + d.test);
    el.disabled = true; out.className = "msg muted"; out.textContent = "Asking the model…";
    const r = await api("api/test", { model: d.test });
    el.disabled = false;
    out.className = "msg " + (r.ok ? "ok" : "bad");
    out.textContent = r.ok ? `Works (${r.seconds}s): ${r.reply}` : r.error;
  } else if (d.delete || "deleteAll" in d) {
    const all = "deleteAll" in d;
    if (confirm(all ? "Delete all downloaded models from this PC? They can be downloaded again later."
                    : `Delete ${d.delete} from this PC?`)) {
      el.disabled = true;
      const r = await api("api/delete", all ? { all: true } : { model: d.delete });
      if (!r.ok) alert(r.error?.message || "Could not delete.");
      refresh();
    }
  } else if (d.pull) {
    pull(d.pull);
  } else if ("pullInput" in d) {
    const name = $("pull-name").value.trim();
    if (name) pull(name).then(() => ($("pull-name").value = ""));
  } else if ("removeOllama" in d) {
    if (!confirm("Remove the Ollama program from this PC? Your downloaded models are kept. Switching on models on this PC downloads it again.")) return;
    el.disabled = true;
    const r = await api("api/cleanup/ollama-program", {});
    $("clean-msg").className = "msg " + (r.ok ? "ok" : "bad");
    $("clean-msg").textContent = r.ok ? "The Ollama program is removed." : r.error?.message || "Could not remove it.";
    loadDisk().catch(() => {});
  } else if ("stop" in d) {
    if (!confirm("Stop MiA? The manager, the Workspace and the chat stop; your work is kept. Start it again with ./mia up.")) return;
    const r = await api("api/cleanup/stop", {});
    $("clean-msg").className = "msg " + (r.ok ? "ok" : "bad");
    $("clean-msg").textContent = r.ok ? "MiA is stopping. You can close this page; start it again with ./mia up." : r.error?.message || "Could not stop MiA.";
  } else if ("pfChange" in d) {
    $("pf-form").hidden = !$("pf-form").hidden;
    if (!$("pf-form").hidden) $("pf-input").focus();
  } else if ("pfSave" in d) {
    const dir = $("pf-input").value.trim();
    if (!dir) { $("pf-msg").className = "msg bad"; $("pf-msg").textContent = "Type the full path of a folder first."; return; }
    setProjectsFolder(dir, el);
  } else if ("pfDefault" in d) {
    setProjectsFolder("", el);
  } else if (d.hfSizes) {
    hfSizes(d.hfSizes, el);
  }
});

// --- Hugging Face: search GGUF models, pick a size, download it into Ollama ---
const count = (n) => n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? Math.round(n / 1e3) + "k" : String(n);
$("hf-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const q = $("hf-query").value.trim(), box = $("hf-results");
  if (!q) return;
  box.innerHTML = '<div class="msg muted">Searching…</div>';
  const r = await fetch("api/hf/search?q=" + encodeURIComponent(q));
  const found = await r.json();
  if (!r.ok) { box.innerHTML = `<div class="msg bad">${esc(found.error?.message || "Search failed.")}</div>`; return; }
  box.innerHTML = found.length ? found.map((m) => `
    <div class="item"><div class="grow"><a href="https://huggingface.co/${esc(m.id)}" target="_blank" rel="noopener">${esc(m.id)}</a>
      <span class="muted">· ${count(m.downloads)} downloads</span></div>
      <button class="btn" data-hf-sizes="${esc(m.id)}">Sizes</button></div>
    <div class="sizes" id="hf-${esc(m.id)}" hidden></div>`).join("")
    : '<div class="msg muted">No GGUF models found. Try other words.</div>';
});

async function hfSizes(id, button) {
  const box = document.getElementById("hf-" + id);
  if (!box.hidden) { box.hidden = true; return; }
  box.hidden = false;
  box.innerHTML = '<div class="msg muted">Loading…</div>';
  const r = await fetch("api/hf/files?id=" + encodeURIComponent(id));
  const info = await r.json();
  if (!r.ok) { box.innerHTML = `<div class="msg bad">${esc(info.error?.message || "Could not load the sizes.")}</div>`; return; }
  box.innerHTML = info.gated ? '<div class="msg muted">This model needs a sign-in on Hugging Face and cannot be downloaded here.</div>'
    : !info.quants.length ? '<div class="msg muted">No single-file GGUF sizes in this model.</div>'
    : info.quants.map((q) => `
      <div class="item"><div class="grow"><b>${esc(q.tag)}</b> <span class="muted">· ${gb(q.size)}</span>
        ${q.tag === "Q4_K_M" ? '<span class="badge rec">Good balance</span>' : ""}</div>
        <button class="btn" data-pull="${esc(q.model)}">Download</button></div>`).join("");
  button.blur();
}

document.addEventListener("change", async (e) => {
  const t = e.target;
  if (t.name === "model") await api("api/choose", { model: t.value || null });
  else if (t.id === "local-on") {
    // Ask first: the first time this downloads Ollama, and local models use a lot of memory.
    if (t.checked) {
      const limit = $("limits").textContent;
      const question = localService?.downloaded
        ? "Turn on models on this PC?\n\nOllama, the program that runs them, is already downloaded: nothing big is downloaded now. " +
          `While a model runs it uses up to ${limit}. Models you pick are downloaded separately, each with its size shown.`
        : "Turn on models on this PC?\n\nMiA now downloads Ollama, the program that runs them: about 9 GB of disk space, " +
          `which can take a while. While a model runs it uses up to ${limit}. Models you pick are downloaded separately, ` +
          "each with its size shown.\n\nDownload and start it now?";
      if (!confirm(question)) { t.checked = false; return; }
    }
    await api("api/local", { on: t.checked });
  }
  else if (t.id === "autocomplete") await api("api/autocomplete", { model: t.value });
  else return;  // typing a key or a model name must not redraw the page
  refresh();
});

const pull = (name) => download("api/pull", { model: name }, name, $("pull-status"));

// Runs a download that reports NDJSON progress ({status, completed, total} or {error}) into box.
async function download(path, body, name, box) {
  if (pulling) { alert("Another download is running. Wait until it is done."); return; }
  pulling = true;
  box.innerHTML = `<div class="msg muted">Downloading ${esc(name)}…</div><progress max="100"></progress>`;
  const text = box.querySelector("div"), bar = box.querySelector("progress");
  try {
    const r = await post(path, body);
    if (!r.ok) throw new Error((await r.json()).error.message);
    const reader = r.body.getReader(), dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      const lines = buf.split("\n"); buf = lines.pop();
      for (const line of lines.filter(Boolean)) {
        const p = JSON.parse(line);
        if (p.error) throw new Error(p.error);
        if (p.total) bar.value = Math.floor((p.completed || 0) * 100 / p.total);
        text.textContent = `${name}: ` + (p.total ? `${p.status ? p.status + ", " : ""}${gb(p.completed || 0)} of ${gb(p.total)}` : p.status);
      }
    }
    box.innerHTML = `<div class="msg ok">${esc(name)} is ready.</div>`;
  } catch (err) {
    box.innerHTML = `<div class="msg bad">${esc(err.message)}</div>`;
  } finally {
    pulling = false;
    refresh();
  }
}

refresh().catch(() => { $("banner").textContent = "The MiA hub is not reachable. Run ./mia up."; });
