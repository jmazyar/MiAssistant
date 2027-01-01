// MiA Workspace page: projects, files, git and the chat. Plain JS, no build.
"use strict";

// --- theme: ?theme=light|dark is saved, ?theme=auto clears it, else follow the system ----
const darkQuery = matchMedia("(prefers-color-scheme: dark)");
(function initTheme() {
  const asked = new URLSearchParams(location.search).get("theme");
  try {
    if (asked === "light" || asked === "dark") localStorage.setItem("mia-theme", asked);
    else if (asked === "auto") localStorage.removeItem("mia-theme");
  } catch { /* storage may be blocked */ }
  applyTheme();
  darkQuery.addEventListener("change", applyTheme);
})();

function savedTheme() {
  try { const t = localStorage.getItem("mia-theme"); return t === "light" || t === "dark" ? t : ""; }
  catch { return ""; }
}
function applyTheme() {
  document.documentElement.dataset.theme = savedTheme() || (darkQuery.matches ? "dark" : "light");
}

// --- small helpers --------------------------------------------------------------------
const $ = (id) => document.getElementById(id);

// Make an element: el("div", {className: "x", title: "y"}, child, "text", ...)
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node[k] = v;
  }
  for (const c of children) if (c != null) node.append(c);
  return node;
}

// Call the server. Errors are thrown with the server's own message.
async function api(action, body) {
  const opts = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json", "X-Mia": "1" }, body: JSON.stringify(body),
  };
  let res;
  try { res = await fetch("api/" + action, opts); }
  catch { throw new Error("MiA Workspace cannot be reached. Is it running?"); }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.error || `Request failed (${res.status})`);
    err.status = res.status;
    throw err;
  }
  return data;
}
const q = (params) => new URLSearchParams(params).toString();

function setMsg(node, text, ok) {
  node.textContent = text || "";
  node.className = "msg " + (text ? (ok ? "ok" : "bad") : "");
}

// --- state ----------------------------------------------------------------------------
let info = { projects: [], current: null, chatPort: "8445", hubPort: "8440" };
let lastStatus = "";          // the last /api/status reply as text, to see changes
let statusData = null;
const expanded = new Set(loadJSON("mia-ws-expanded", []));  // open folders in the tree
let refreshing = null;        // the running refresh, so two never run at once
let opening = false;

function loadJSON(key, fallback) {
  try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; }
}
function saveExpanded() {
  try { localStorage.setItem("mia-ws-expanded", JSON.stringify([...expanded])); } catch { /* ignore */ }
}

// --- header: projects, chat, manager link ---------------------------------------------
async function loadInfo() {
  info = await api("info");
  const sel = $("project");
  sel.replaceChildren();
  if (!info.current) sel.append(el("option", { value: "", textContent: info.projects.length ? "Choose a project" : "No projects yet" }));
  const listed = info.current && !info.projects.includes(info.current) ? [...info.projects, info.current].sort() : info.projects;
  for (const p of listed) sel.append(el("option", { value: p, textContent: p, selected: p === info.current }));
  sel.disabled = !listed.length;
  $("btn-remove").hidden = !info.current;
  $("hub-link").href = `${location.protocol}//${location.hostname}:${info.hubPort}/`;
  $("empty").hidden = !!info.current;
  for (const id of ["sec-files", "sec-scm", "sec-log"]) $(id).hidden = !info.current;
}

// Load (or reload) the chat; a fresh parameter forces the browser to load it again.
function loadChat(force) {
  const params = new URLSearchParams();
  const theme = savedTheme();
  if (theme) params.set("theme", theme);
  if (force) params.set("mia", Date.now());
  const qs = params.toString();
  $("chat").src = `${location.protocol}//${location.hostname}:${info.chatPort}/${qs ? "?" + qs : ""}`;
}

async function openProject(name) {
  if (!name || name === info.current) return;
  opening = true;
  $("status").textContent = "Opening…";
  $("project").disabled = true;
  try {
    await api("open", { project: name });
    await afterProjectChange();
  } catch (e) {
    alert(e.message);
    await loadInfo().catch(() => {});
  } finally {
    opening = false;
    $("status").textContent = "";
    $("project").disabled = !info.projects.length;
  }
}

// After opening, creating or cloning a project: everything starts over.
async function afterProjectChange() {
  expanded.clear();
  saveExpanded();
  closeViewer();
  $("commit-msg").value = "";
  setMsg($("scm-msg"), "");
  await loadInfo();
  loadChat(true);
  lastStatus = "";
  await refresh(true);
}

// --- files ----------------------------------------------------------------------------
async function loadTree() {
  const root = $("tree");
  if (!info.current) return root.replaceChildren();
  root.replaceChildren(...(await buildLevel("")));
}

// One folder level as <li> items; open folders are loaded again right away.
async function buildLevel(dir) {
  let entries;
  try { entries = await api("tree?" + q({ path: dir || "." })); }
  catch (e) { return [el("li", { className: "muted", textContent: e.message })]; }
  const items = [];
  for (const entry of entries) {
    const full = dir ? `${dir}/${entry.name}` : entry.name;
    const li = el("li");
    const node = el("div", { className: "node" + (entry.dir ? " dir" : ""), title: full, tabIndex: 0 },
      el("span", { className: "tw", textContent: entry.dir ? "▸" : "" }), entry.name);
    li.append(node);
    if (entry.dir) {
      const toggle = () => toggleFolder(full, li, node);
      node.addEventListener("click", toggle);
      node.addEventListener("keydown", (e) => { if (e.key === "Enter") toggle(); });
      if (expanded.has(full)) {
        node.firstChild.textContent = "▾";
        li.append(el("ul", {}, ...(await buildLevel(full))));
      }
    } else {
      node.addEventListener("click", () => openFile(full));
      node.addEventListener("keydown", (e) => { if (e.key === "Enter") openFile(full); });
    }
    items.push(li);
  }
  return items;
}

async function toggleFolder(full, li, node) {
  const open = li.querySelector(":scope > ul");
  if (open) {
    open.remove();
    expanded.delete(full);
    node.firstChild.textContent = "▸";
  } else {
    expanded.add(full);
    node.firstChild.textContent = "▾";
    li.append(el("ul", {}, ...(await buildLevel(full))));
  }
  saveExpanded();
}

// --- viewer over the chat -------------------------------------------------------------
function showViewer(title, ...content) {
  $("viewer-title").textContent = title;
  $("viewer-body").replaceChildren(...content);
  $("viewer-body").scrollTop = 0;
  $("viewer").hidden = false;
}
function closeViewer() { $("viewer").hidden = true; $("viewer-body").replaceChildren(); }
const note = (text) => el("div", { className: "note", textContent: text });
const size = (n) => (n > 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.ceil(n / 1024) + " KB");

async function openFile(path) {
  showViewer(path, note("Loading…"));
  try {
    const f = await api("file?" + q({ path }));
    if (f.image) showViewer(path, el("img", { src: "api/raw?" + q({ path }), alt: path }));
    else if (f.tooBig) showViewer(path, note(`This file is too big to show (${size(f.size)}).`));
    else if (f.binary) showViewer(path, note(`This is a binary file (${size(f.size)}).`));
    else {
      const pre = el("pre");
      const lines = f.text.split("\n");
      if (lines.length > 1 && lines[lines.length - 1] === "") lines.pop();
      lines.forEach((line, i) => pre.append(el("span", { className: "ln", textContent: i + 1 }), line + "\n"));
      showViewer(path, pre);
    }
  } catch (e) { showViewer(path, note(e.message)); }
}

async function openDiff(path, staged) {
  const title = `${path} (${staged ? "staged" : "changes"})`;
  showViewer(title, note("Loading…"));
  try {
    const { diff } = await api("diff?" + q(staged ? { path, staged: 1 } : { path }));
    if (!diff.trim()) return showViewer(title, note("No text changes to show (the file may be binary or only its mode changed)."));
    const pre = el("pre");
    for (const line of diff.replace(/\n$/, "").split("\n")) {
      let cls = "";
      if (/^(diff |index |--- |\+\+\+ |new file|deleted file|similarity|rename |old mode|new mode|Binary)/.test(line)) cls = "meta";
      else if (line.startsWith("@@")) cls = "hunk";
      else if (line.startsWith("+")) cls = "add";
      else if (line.startsWith("-")) cls = "del";
      pre.append(el("span", { className: cls, textContent: line }), "\n");
    }
    showViewer(title, pre);
  } catch (e) { showViewer(title, note(e.message)); }
}

// --- source control -------------------------------------------------------------------
function renderStatus(s) {
  statusData = s;
  $("no-git").hidden = s.git;
  $("scm-main").hidden = !s.git;
  if (!s.git) return;
  const br = $("branch");
  br.replaceChildren("Branch ", el("b", { textContent: s.branch || "?" }));
  if (s.upstream) br.append(` ↑${s.ahead} ↓${s.behind}`, el("span", { className: "muted", textContent: ` → ${s.upstream}` }));
  else br.append(el("span", { className: "muted", textContent: s.remote ? " (not pushed yet)" : " (no remote)" }));
  $("staged-title").textContent = `Staged changes (${s.staged.length})`;
  $("changes-title").textContent = `Changes (${s.changes.length})`;
  $("unstage-all").hidden = !s.staged.length;
  $("stage-all").hidden = !s.changes.length;
  $("staged").replaceChildren(...s.staged.map((f) => fileRow(f, true)));
  $("changes").replaceChildren(...s.changes.map((f) => fileRow(f, false)));
}

const CODE_TITLES = { M: "Modified", A: "Added", D: "Deleted", R: "Renamed", C: "Copied", U: "Untracked", T: "Type changed", "!": "Conflict" };

function fileRow(f, staged) {
  const cut = f.path.lastIndexOf("/");
  const name = f.path.slice(cut + 1), folder = cut > 0 ? f.path.slice(0, cut) : "";
  const label = staged ? "Unstage" : "Stage";
  const btn = el("button", {
    className: "icon", type: "button", textContent: staged ? "−" : "+", title: `${label} ${f.path}`, ariaLabel: `${label} ${f.path}`,
    onclick: (e) => { e.stopPropagation(); gitAction(staged ? "unstage" : "stage", { paths: [f.path] }); },
  });
  return el("div", { className: "row", title: f.path, tabIndex: 0, onclick: () => openDiff(f.path, staged),
                     onkeydown: (e) => { if (e.key === "Enter") openDiff(f.path, staged); } },
    el("span", { className: "name" }, el("b", { textContent: name }), folder ? el("span", { textContent: folder }) : null),
    btn,
    el("span", { className: "code " + (f.code === "!" ? "x" : f.code), textContent: f.code, title: CODE_TITLES[f.code] || f.code }));
}

// Run a git action, show its result, then refresh everything.
async function gitAction(action, body = {}, done) {
  const buttons = document.querySelectorAll("#scm button");
  buttons.forEach((b) => { b.disabled = true; });
  const busyText = { push: "Pushing…", pull: "Pulling…", commit: "Committing…" }[action];
  if (busyText) setMsg($("scm-msg"), busyText, true);
  try {
    await api(action, body);
    setMsg($("scm-msg"), done || "", true);
    return true;
  } catch (e) {
    setMsg($("scm-msg"), e.message, false);
    return false;
  } finally {
    buttons.forEach((b) => { b.disabled = false; });
    await refresh(true);
  }
}

async function doCommit() {
  const message = $("commit-msg").value.trim();
  if (!message) return setMsg($("scm-msg"), "Write a commit message first.", false);
  if (await gitAction("commit", { message }, "Committed.")) $("commit-msg").value = "";
}

function doPush() {
  if (statusData && statusData.git && !statusData.remote && !statusData.upstream) return openDialog("dlg-remote");
  return gitAction("push", {}, "Pushed.");
}

// --- history --------------------------------------------------------------------------
async function loadLog() {
  const box = $("log");
  if (!info.current) return box.replaceChildren();
  let rows;
  try { rows = await api("log"); } catch (e) { return box.replaceChildren(el("div", { className: "muted", textContent: e.message })); }
  if (!rows.length) return box.replaceChildren(el("div", { className: "muted", textContent: "No commits yet." }));
  box.replaceChildren(...rows.map((r) => {
    const row = el("div", { className: "commit" }, el("span", { className: "graph", textContent: r.graph }));
    if (!r.hash) return row;
    row.title = `${r.hash}  ${r.subject}\n${r.author} · ${r.date}`;
    row.append(el("span", { className: "hash", textContent: r.hash }));
    for (const ref of (r.refs || "").split(", ").filter(Boolean)) row.append(el("span", { className: "ref", textContent: ref }));
    row.append(el("span", { className: "subj", textContent: r.subject }),
               el("span", { className: "who", textContent: `${r.author} · ${r.date}` }));
    return row;
  }));
}

// --- refresh: status, files and history -------------------------------------------------
// With force, everything is loaded again; otherwise only when the git status changed.
function refresh(force) {
  if (refreshing) return refreshing.then(() => (force ? refresh(true) : undefined));
  refreshing = (async () => {
    try {
      if (!info.current) { lastStatus = ""; return; }
      let s;
      try { s = await api("status"); }
      catch (e) {
        if (e.status === 409) { await loadInfo(); return; }  // the project is gone
        throw e;
      }
      const text = JSON.stringify(s);
      if (!force && text === lastStatus) return;
      lastStatus = text;
      renderStatus(s);
      await Promise.all([loadTree(), loadLog()]);
    } catch (e) {
      setMsg($("scm-msg"), e.message, false);
    } finally {
      refreshing = null;
    }
  })();
  return refreshing;
}

setInterval(() => {
  if (document.visibilityState === "visible" && !opening) refresh(false);
}, 3000);
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible" && !opening) refresh(false); });

// --- dialogs --------------------------------------------------------------------------
function openDialog(id) {
  const dlg = $(id);
  dlg.querySelectorAll(".msg").forEach((m) => setMsg(m, ""));
  dlg.showModal();
}

// A form dialog: Cancel closes it; OK runs the action and keeps it open on errors.
function formDialog(id, msgId, action) {
  const dlg = $(id), form = dlg.querySelector("form");
  form.addEventListener("submit", async (e) => {
    if (e.submitter && e.submitter.value === "cancel") return;
    e.preventDefault();
    const buttons = form.querySelectorAll("button");
    buttons.forEach((b) => { b.disabled = true; });
    try {
      await action();
      form.reset();
      dlg.close();
    } catch (err) {
      setMsg($(msgId), err.message, false);
    } finally {
      buttons.forEach((b) => { b.disabled = false; });
    }
  });
}

formDialog("dlg-new", "new-msg", async () => {
  setMsg($("new-msg"), "Creating…", true);
  await api("new", { name: $("new-name").value.trim() });
  await afterProjectChange();
});

formDialog("dlg-clone", "clone-msg", async () => {
  setMsg($("clone-msg"), "Cloning… this can take a while for big repositories.", true);
  await api("clone", { url: $("clone-url").value.trim(), name: $("clone-name").value.trim() });
  await afterProjectChange();
});

formDialog("dlg-remove", "remove-msg", async () => {
  const name = $("remove-name").textContent;  // the open project, maybe in a folder: "work/api"
  setMsg($("remove-msg"), "Removing…", true);
  await api("remove", { name, confirm: $("remove-confirm").value.trim() });
  await afterProjectChange();
});

// "Open folder": browse the projects folder and open any folder in it as the project.
let browsing = "";
async function browseTo(rel) {
  try {
    const b = await api("browse?" + q({ path: rel }));
    browsing = b.path;
    const parts = browsing ? browsing.split("/") : [];
    $("browse-crumbs").replaceChildren(
      el("button", { type: "button", textContent: "projects", onclick: () => browseTo("") }),
      ...parts.flatMap((p, i) => [el("span", { textContent: "/" }),
        el("button", { type: "button", textContent: p, onclick: () => browseTo(parts.slice(0, i + 1).join("/")) })]));
    $("browse-list").replaceChildren(...(b.folders.length ? b.folders.map((f) => el("li", {},
      el("button", { type: "button", onclick: () => browseTo(browsing ? `${browsing}/${f.name}` : f.name) },
        el("span", { textContent: "📁 " + f.name }), f.git ? el("span", { className: "git", textContent: "git" }) : "")))
      : [el("li", { className: "none", textContent: "No folders in here." })]));
    $("browse-open").disabled = !browsing;
    $("browse-open").textContent = browsing ? `Open ${parts[parts.length - 1]}` : "Open this folder";
    setMsg($("browse-msg"), "");
  } catch (e) { setMsg($("browse-msg"), e.message, false); }
}
$("btn-browse").addEventListener("click", () => {
  openDialog("dlg-browse");
  const cur = info.current || "";
  browseTo(cur.includes("/") ? cur.split("/").slice(0, -1).join("/") : "");
});
$("browse-cancel").addEventListener("click", () => $("dlg-browse").close());
$("browse-open").addEventListener("click", async () => {
  $("dlg-browse").close();
  await openProject(browsing);
});

// Before removing, say what would be lost.
async function openRemove() {
  const name = info.current;
  if (!name) return;
  $("remove-name").textContent = name;
  $("remove-confirm").placeholder = name.split("/").pop();
  openDialog("dlg-remove");
  $("remove-loss").textContent = "Checking for work that is not saved elsewhere…";
  try {
    const c = await api("project-check?" + q({ name }));
    const lost = [];
    if (c.git && c.changes) lost.push(`${c.changes} change${c.changes === 1 ? "" : "s"} not committed`);
    if (c.git && c.unpushed) lost.push(`${c.unpushed} commit${c.unpushed === 1 ? "" : "s"} ${c.remote ? "not pushed" : "that exist only here (no remote)"}`);
    if (!c.git) lost.push("it is not a git repository, so nothing of it is kept anywhere else");
    setMsg($("remove-loss"), lost.length ? `Lost for good: ${lost.join("; ")}.`
      : "Everything is committed and pushed: the remote keeps a copy.", !lost.length);
  } catch (e) { setMsg($("remove-loss"), e.message, false); }
}

formDialog("dlg-remote", "remote-msg", async () => {
  await api("remote", { url: $("remote-url").value.trim() });
  gitAction("push", {}, "Pushed.");  // its result shows in the source control panel
});

// Git & SSH settings
function renderGitDialog() {
  $("git-name").textContent = info.gitName || "(not set)";
  $("git-email").textContent = info.gitEmail || "(not set)";
  $("ssh-has").hidden = !info.sshKey;
  $("ssh-none").hidden = !!info.sshKey;
  $("ssh-key").textContent = info.sshKey || "";
}

$("btn-git").addEventListener("click", async () => {
  await loadInfo().catch(() => {});
  renderGitDialog();
  openDialog("dlg-git");
});
$("git-close").addEventListener("click", () => $("dlg-git").close());
$("ssh-create").addEventListener("click", async () => {
  $("ssh-create").disabled = true;
  try {
    const fresh = await api("ssh-key", {});
    info = { ...info, ...fresh };
    renderGitDialog();
    setMsg($("git-msg"), "SSH key created.", true);
  } catch (e) { setMsg($("git-msg"), e.message, false); }
  finally { $("ssh-create").disabled = false; }
});
$("ssh-copy").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText(info.sshKey); setMsg($("git-msg"), "Copied.", true); }
  catch {
    getSelection().selectAllChildren($("ssh-key"));  // no clipboard access: select it for Ctrl+C
    setMsg($("git-msg"), "Press Ctrl+C to copy the selected key.", true);
  }
});

// --- side panel width -----------------------------------------------------------------
(function initResizer() {
  const side = $("side"), bar = $("resizer");
  const saved = Number(loadJSON("mia-ws-width", 0));
  if (saved >= 200) side.style.width = saved + "px";
  bar.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    bar.setPointerCapture(e.pointerId);
    bar.classList.add("dragging");
    document.body.classList.add("dragging");  // keeps the iframe from catching the mouse
    const move = (ev) => { side.style.width = Math.max(200, Math.min(ev.clientX, innerWidth * 0.7)) + "px"; };
    const up = () => {
      bar.removeEventListener("pointermove", move);
      bar.classList.remove("dragging");
      document.body.classList.remove("dragging");
      try { localStorage.setItem("mia-ws-width", parseInt(side.style.width, 10)); } catch { /* ignore */ }
    };
    bar.addEventListener("pointermove", move);
    bar.addEventListener("pointerup", up, { once: true });
  });
})();

// --- wiring ---------------------------------------------------------------------------
$("project").addEventListener("change", (e) => openProject(e.target.value));
$("btn-new").addEventListener("click", () => openDialog("dlg-new"));
$("btn-clone").addEventListener("click", () => openDialog("dlg-clone"));
$("btn-remove").addEventListener("click", openRemove);
$("files-refresh").addEventListener("click", (e) => { e.preventDefault(); loadTree(); });  // not the <summary> toggle
$("btn-commit").addEventListener("click", doCommit);
$("btn-pull").addEventListener("click", () => gitAction("pull", {}, "Pulled."));
$("btn-push").addEventListener("click", doPush);
$("stage-all").addEventListener("click", () => gitAction("stage", { all: true }));
$("unstage-all").addEventListener("click", () => gitAction("unstage", { all: true }));
$("commit-msg").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); doCommit(); }
});
$("viewer-close").addEventListener("click", closeViewer);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("viewer").hidden && !document.querySelector("dialog[open]")) closeViewer();
});

// --- start ----------------------------------------------------------------------------
(async function start() {
  try { await loadInfo(); }
  catch (e) { $("status").textContent = e.message; }
  loadChat(false);
  await refresh(true);
})();
