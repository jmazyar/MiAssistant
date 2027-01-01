// MiA Workspace server. Two pages, each on its own port, both without a password and for this PC only:
//
//   :8080 (public MIA_WORKSPACE_PORT, 8444)  the Workspace page: projects, files, git, with the chat inside
//   :8081 (public MIA_CHAT_PORT, 8445)       the gate in front of OpenCode's web page (the chat)
//
// OpenCode runs on 127.0.0.1:4097 in the folder of the open project; opening another project
// restarts it there. The chat has a port of its own because its page installs a service worker for
// its whole address, which would take over the Workspace page on a shared one.
//
// In place of a password, only pages opened on this PC are let in:
//   - a request must be addressed to localhost:PORT, so a website cannot reach it by DNS rebinding;
//   - it must not come from another website (Origin, Sec-Fetch-Site); only opening a page is allowed;
//   - changes (POST) need the X-Mia header, which other websites cannot send;
//   - the pages may not be shown in another website's frame (the chat only inside the Workspace).
// GET /mia-health tells whether the chat is up; the internal name workspace:8080 may call only that.
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { createReadStream } from "node:fs";
import fs from "node:fs/promises";
import http from "node:http";
import net from "node:net";
import path from "node:path";

const PROJECTS = "/projects";
const HOME = process.env.HOME || "/home/mia";
const HERE = path.dirname(new URL(import.meta.url).pathname);
const STATE = path.join(HOME, ".mia-project");  // the open project, kept across restarts
const WORKSPACE_PORT = process.env.MIA_WORKSPACE_PORT || "8444";
const CHAT_PORT = process.env.MIA_CHAT_PORT || "8445";
const OPENCODE = 4097;
const INTERNAL = "workspace:8080";
// OpenCode always asks for a password: it gets one made at each start, and the gate adds it.
const password = randomBytes(24).toString("hex");
const auth = "Basic " + Buffer.from(`opencode:${password}`).toString("base64");
// Headers that belong to one connection only, not to be passed on (RFC 9110, 7.6.1)
const HOP = ["connection", "keep-alive", "proxy-connection", "transfer-encoding", "te", "trailer", "upgrade"];
// Git never asks for a password here (it would hang), and may only use https and ssh:
// other transports such as ext:: or file:// can run commands or read the disk.
const GIT_ENV = {
  ...process.env,
  GIT_TERMINAL_PROMPT: "0",
  GIT_ALLOW_PROTOCOL: "https:ssh",
  GIT_SSH_COMMAND: "ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new",
  GIT_OPTIONAL_LOCKS: "0",     // reading the status does not lock out a commit running at the same time
  GIT_LITERAL_PATHSPECS: "1",  // file names such as app/[id]/page.tsx mean just that file
};
const NAME = /^[A-Za-z0-9_][A-Za-z0-9._-]{0,63}$/;
const REPO_URL = /^(https:\/\/|ssh:\/\/|git@)[^\s'"\\]+$/;
const IMAGES = { ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
                 ".webp": "image/webp", ".svg": "image/svg+xml", ".ico": "image/x-icon" };

class Failure extends Error {
  constructor(code, message) { super(message); this.code = code; }
}

const hostsOf = (port) => new Set([`localhost:${port}`, `127.0.0.1:${port}`, `[::1]:${port}`]);
const workspaceHosts = hostsOf(WORKSPACE_PORT);
const chatHosts = hostsOf(CHAT_PORT);

function fromThisPC(req, hosts) {
  if (!hosts.has((req.headers.host || "").toLowerCase())) return false;
  const origin = req.headers.origin;
  if (origin && !hosts.has(origin.toLowerCase().replace(/^https?:\/\//, ""))) return false;
  // Browsers say where a request comes from. The Workspace embeds the chat (same site, other port);
  // from other sites only opening a page is allowed.
  const site = req.headers["sec-fetch-site"];
  return site !== "cross-site" || (req.headers["sec-fetch-mode"] === "navigate" && req.headers["sec-fetch-dest"] === "document");
}

function clean(headers) {
  const out = { ...headers };
  for (const h of HOP) delete out[h];
  return out;
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const portOpen = (port) => new Promise((resolve) => {
  const probe = net.connect(port, "127.0.0.1", () => { probe.destroy(); resolve(true); });
  probe.on("error", () => resolve(false));
});

// --- the chat (OpenCode) ----------------------------------------------------------
let current = null;  // the open project: a folder in /projects, such as "my-app" or "work/api"; null: /projects
let chat = null;

function startChat() {
  const cwd = current ? path.join(PROJECTS, current) : PROJECTS;
  // Its own process group, so stopping it also stops the programs it started.
  const me = spawn("opencode", ["serve", "--hostname", "127.0.0.1", "--port", String(OPENCODE)],
    { cwd, stdio: "inherit", detached: true, env: { ...process.env, OPENCODE_PASSWORD: password } });
  chat = me;
  me.on("error", (e) => { console.error(`opencode could not start: ${e.message}`); if (me === chat) process.exit(1); });
  me.on("exit", (code, signal) => {
    if (me !== chat) return;  // stopped on purpose, to open another project
    console.log(`opencode stopped (${signal || code})`);
    process.exit(code ?? 1);
  });
}

async function restartChat() {
  const old = chat;
  chat = null;
  if (old && old.exitCode === null && old.signalCode === null) {
    const gone = new Promise((r) => old.once("exit", r));
    stopGroup(old, "SIGTERM");
    if (await Promise.race([gone.then(() => true), sleep(5000)]) !== true) stopGroup(old, "SIGKILL");
    await gone;
  }
  for (let i = 0; i < 20 && (await portOpen(OPENCODE)); i++) await sleep(250);  // its children too
  startChat();
  for (let i = 0; i < 60 && !(await portOpen(OPENCODE)); i++) await sleep(500);
}

function stopGroup(child, signal) {
  try { process.kill(-child.pid, signal); } catch { child.kill(signal); }
}

for (const signal of ["SIGTERM", "SIGINT"]) {
  process.on(signal, () => { const c = chat; chat = null; if (c) stopGroup(c, signal); process.exit(0); });
}

// --- running git ------------------------------------------------------------------
function run(cmd, args, { cwd, timeout = 30000 } = {}) {
  return new Promise((resolve) => {
    const p = spawn(cmd, args, { cwd: cwd || projectDir(), env: GIT_ENV, stdio: ["ignore", "pipe", "pipe"] });
    let out = "", err = "";
    p.stdout.setEncoding("utf8").on("data", (d) => { if (out.length < 8e6) out += d; });
    p.stderr.setEncoding("utf8").on("data", (d) => { if (err.length < 1e5) err += d; });
    const timer = setTimeout(() => p.kill("SIGKILL"), timeout);
    p.on("error", (e) => { clearTimeout(timer); resolve({ code: -1, out, err: String(e) }); });
    p.on("close", (code) => { clearTimeout(timer); resolve({ code: code ?? -1, out, err }); });
  });
}

async function git(args, opts) {
  const r = await run("git", args, opts);
  if (r.code !== 0) {
    const text = (r.err || r.out).trim().split("\n").filter((l) => !l.startsWith("hint:")).slice(-4).join("\n");
    throw new Failure(400, text || `git ${args[0]} failed`);
  }
  return r.out;
}

function projectDir() {
  if (!current) throw new Failure(409, "Create or clone a project first.");
  return path.join(PROJECTS, current);
}

// A path inside the open project that exists (symbolic links may not lead out of it).
async function inProject(rel) {
  const root = await fs.realpath(projectDir());
  let real;
  try { real = await fs.realpath(path.resolve(root, String(rel || "."))); }
  catch { throw new Failure(404, "Not found."); }
  if (real !== root && !real.startsWith(root + path.sep)) throw new Failure(403, "That is outside the project.");
  return real;
}

// Paths for git (they may be deleted files): relative, and not leading out of the project.
function gitPaths(paths) {
  if (!Array.isArray(paths) || !paths.length || paths.length > 5000) throw new Failure(400, "No files given.");
  return paths.map((p) => {
    const norm = path.posix.normalize(String(p));
    if (norm.startsWith("/") || norm === ".." || norm.startsWith("../")) throw new Failure(400, "That is outside the project.");
    return norm;
  });
}

const hasHead = async () => (await run("git", ["rev-parse", "--verify", "-q", "HEAD"])).code === 0;
const isRepo = async () => (await run("git", ["rev-parse", "--is-inside-work-tree"])).code === 0;

// --- projects -----------------------------------------------------------------------
async function projects() {
  const entries = await fs.readdir(PROJECTS, { withFileTypes: true }).catch(() => []);
  return entries.filter((e) => e.isDirectory() && NAME.test(e.name)).map((e) => e.name).sort((a, b) => a.localeCompare(b));
}

// A folder inside the projects folder, at any depth ("my-app", "work/client/api"): checked, as
// { rel, full }. Folders are named like projects, so hidden folders and odd names are left out.
async function folderOf(rel) {
  const parts = String(rel ?? "").split("/").filter(Boolean);
  if (!parts.length || parts.length > 10 || !parts.every((p) => NAME.test(p))) throw new Failure(404, "No such folder.");
  const root = await fs.realpath(PROJECTS);
  const full = path.join(PROJECTS, ...parts);
  const real = await fs.realpath(full).catch(() => null);
  if (!real || !real.startsWith(root + path.sep) || !(await fs.stat(real)).isDirectory()) throw new Failure(404, "No such folder.");
  return { rel: parts.join("/"), full };
}

// The folders in a folder of the projects folder, for "Open folder" ("" = the projects folder itself).
async function browse(query) {
  const rel = String(query.get("path") || "");
  const dir = rel ? (await folderOf(rel)).full : PROJECTS;
  const entries = await fs.readdir(dir, { withFileTypes: true }).catch(() => []);
  const isDir = async (e) => e.isDirectory() || (e.isSymbolicLink() && (await fs.stat(path.join(dir, e.name)).catch(() => null))?.isDirectory());
  const folders = [];
  for (const e of entries.slice(0, 2000)) {
    if (!NAME.test(e.name) || !(await isDir(e))) continue;
    folders.push({ name: e.name, git: Boolean(await fs.stat(path.join(dir, e.name, ".git")).catch(() => null)) });
  }
  folders.sort((a, b) => a.name.localeCompare(b.name));
  return { path: rel ? (await folderOf(rel)).rel : "", folders: folders.slice(0, 500),
           git: Boolean(rel && (await fs.stat(path.join(dir, ".git")).catch(() => null))) };
}

async function open(name) {
  name = (await folderOf(name)).rel;
  if (name !== current) {
    current = name;
    await fs.writeFile(STATE, name + "\n");
    await restartChat();
  }
  return { ok: true, project: current };
}

async function newProject({ name }) {
  name = String(name || "").trim();
  if (!NAME.test(name)) throw new Failure(400, "Use letters, digits, dots, dashes or underscores (at most 64), for example my-app.");
  const dir = path.join(PROJECTS, name);
  try { await fs.mkdir(dir); } catch { throw new Failure(409, `There is already a project named ${name}.`); }
  await git(["init", "-q"], { cwd: dir });
  return open(name);
}

async function clone({ url, name }) {
  url = String(url || "").trim();
  if (!REPO_URL.test(url)) throw new Failure(400, "Paste an https:// or git@ address of a repository.");
  name = String(name || "").trim() || url.replace(/\/+$/, "").split(/[/:]/).pop().replace(/\.git$/, "");
  if (!NAME.test(name)) throw new Failure(400, "Give the project a name: letters, digits, dots, dashes or underscores.");
  if ((await projects()).includes(name)) throw new Failure(409, `There is already a project named ${name}.`);
  await git(["clone", "-q", "--", url, name], { cwd: PROJECTS, timeout: 15 * 60000 });
  return open(name);
}

// What would be lost by removing a project: changes not committed, commits not pushed.
async function projectCheck(query) {
  const { rel: name, full: cwd } = await folderOf(query.get("name"));
  if ((await run("git", ["rev-parse", "--is-inside-work-tree"], { cwd })).code !== 0) return { name, git: false };
  const lines = async (args) => (await run("git", args, { cwd })).out.split("\n").filter(Boolean).length;
  const remote = (await lines(["remote"])) > 0;
  return { name, git: true, remote, changes: await lines(["status", "--porcelain", "-uall"]),
           unpushed: await lines(remote ? ["log", "--branches", "--not", "--remotes", "--format=%h"] : ["log", "--all", "--format=%h"]) };
}

// Deletes a project's folder, after its name was typed to confirm.
async function removeProject({ name, confirm }) {
  const folder = await folderOf(name);
  name = folder.rel;
  if (confirm !== name.split("/").pop()) throw new Failure(400, `Type the name of the project (${name.split("/").pop()}) to remove it.`);
  if (name === current) {  // the chat leaves it first
    current = null;
    await fs.writeFile(STATE, "");
    await restartChat();
  }
  await fs.rm(folder.full, { recursive: true, force: true });
  return { ok: true, project: current };
}

// --- files --------------------------------------------------------------------------
async function tree(query) {
  const dir = await inProject(query.get("path"));
  const entries = (await fs.readdir(dir, { withFileTypes: true })).filter((e) => e.name !== ".git").slice(0, 3000);
  const isDir = async (e) => e.isDirectory() || (e.isSymbolicLink() && (await fs.stat(path.join(dir, e.name)).catch(() => null))?.isDirectory());
  const out = await Promise.all(entries.map(async (e) => ({ name: e.name, dir: Boolean(await isDir(e)) })));
  return out.sort((a, b) => (b.dir - a.dir) || a.name.localeCompare(b.name));
}

async function file(query) {
  const full = await inProject(query.get("path"));
  const stat = await fs.stat(full);
  if (!stat.isFile()) throw new Failure(400, "Not a file.");
  if (IMAGES[path.extname(full).toLowerCase()]) return { image: true, size: stat.size };
  if (stat.size > 1024 * 1024) return { tooBig: true, size: stat.size };
  const data = await fs.readFile(full);
  if (data.subarray(0, 8000).includes(0)) return { binary: true, size: stat.size };
  return { text: data.toString("utf8"), size: stat.size };
}

async function raw(query, res) {
  const full = await inProject(query.get("path"));
  const type = IMAGES[path.extname(full).toLowerCase()];
  if (!type || !(await fs.stat(full)).isFile()) throw new Failure(415, "Only pictures are shown.");
  // Pictures made by an AI could carry scripts (SVG): shown only as pictures, never run.
  res.writeHead(200, { "Content-Type": type, "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'",
                       "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store" });
  createReadStream(full).on("error", () => res.destroy()).pipe(res);
}

// --- git --------------------------------------------------------------------------
async function status() {
  if (!(await isRepo())) return { git: false };
  const out = await git(["status", "--porcelain=v1", "--branch", "-z", "-uall"]);
  const parts = out.split("\0");
  const head = (parts.shift() || "").replace(/^## /, "");
  const info = { git: true, branch: "", upstream: "", ahead: 0, behind: 0, staged: [], changes: [] };
  const m = head.match(/^(?:No commits yet on |Initial commit on )?(.+?)(?:\.\.\.(\S+))?(?: \[(.*)\])?$/);
  if (m) {
    info.branch = m[1] === "HEAD (no branch)" ? "detached" : m[1];
    info.upstream = m[2] || "";
    info.ahead = Number((m[3] || "").match(/ahead (\d+)/)?.[1] || 0);
    info.behind = Number((m[3] || "").match(/behind (\d+)/)?.[1] || 0);
  }
  for (let i = 0; i < parts.length; i++) {
    const entry = parts[i];
    if (entry.length < 4) continue;
    const x = entry[0], y = entry[1], file = entry.slice(3);
    if (x === "R" || x === "C") i++;  // the old name follows
    if (x === "?") { info.changes.push({ path: file, code: "U" }); continue; }
    if (x === "U" || y === "U" || (x === "A" && y === "A") || (x === "D" && y === "D")) {
      info.changes.push({ path: file, code: "!" });
      continue;
    }
    if (x !== " ") info.staged.push({ path: file, code: x });
    if (y !== " ") info.changes.push({ path: file, code: y });
  }
  info.remote = (await run("git", ["remote"])).out.trim().split("\n").filter(Boolean)[0] || "";
  return info;
}

async function diff(query) {
  const [file] = gitPaths([query.get("path")]);
  if (query.get("staged") === "1") return { diff: await git(["diff", "--cached", "--", file]) };
  const tracked = (await run("git", ["ls-files", "--error-unmatch", "--", file])).code === 0;
  if (tracked) return { diff: await git(["diff", "--", file]) };
  const r = await run("git", ["diff", "--no-index", "--", "/dev/null", file]);  // a new file
  return { diff: r.out };
}

async function stage({ paths, all }) {
  if (all) await git(["add", "-A"]);
  else await git(["add", "-A", "--", ...gitPaths(paths)]);
  return { ok: true };
}

async function unstage({ paths, all }) {
  const files = all ? ["."] : gitPaths(paths);
  if (await hasHead()) await git(["restore", "--staged", "--", ...files]);
  else await git(["rm", "-r", "-q", "--cached", "--", ...files]);
  return { ok: true };
}

async function commit({ message }) {
  message = String(message || "").trim();
  if (!message) throw new Failure(400, "Write a commit message first.");
  if (message.length > 20000) throw new Failure(400, "The commit message is too long.");
  // Like VS Code: with nothing staged, all changes are committed.
  if ((await run("git", ["diff", "--cached", "--quiet"])).code === 0) await git(["add", "-A"]);
  if ((await run("git", ["diff", "--cached", "--quiet"])).code === 0 && (await hasHead())) {
    throw new Failure(400, "There is nothing to commit.");
  }
  await git(["commit", "-q", "-m", message]);
  return { ok: true };
}

async function push() {
  const info = await status();
  if (!info.git) throw new Failure(400, "This project has no git repository.");
  if (info.upstream) await git(["push", "-q"], { timeout: 5 * 60000 });
  else if (info.remote) await git(["push", "-q", "-u", info.remote, "HEAD"], { timeout: 5 * 60000 });
  else throw new Failure(400, "This project has no remote yet: add one (the address of an empty repository on GitHub or GitLab).");
  return { ok: true };
}

async function pull() {
  await git(["pull", "-q", "--ff-only"], { timeout: 5 * 60000 });
  return { ok: true };
}

async function remote({ url }) {
  url = String(url || "").trim();
  if (!REPO_URL.test(url)) throw new Failure(400, "Paste an https:// or git@ address of a repository.");
  const has = (await run("git", ["remote"])).out.split("\n").includes("origin");
  await git(["remote", has ? "set-url" : "add", "origin", url]);
  return { ok: true };
}

async function log() {
  if (!(await isRepo()) || !(await hasHead())) return [];
  const out = await git(["log", "--graph", "--all", "-n", "150", "--date=relative",
                         "--format=%x1f%h%x1f%D%x1f%s%x1f%an%x1f%ad"]);
  return out.split("\n").filter(Boolean).map((line) => {
    const [graph, hash, refs, subject, author, date] = line.split("\x1f");
    return hash ? { graph, hash, refs, subject, author, date } : { graph };
  });
}

// --- settings: git name and the SSH key ---------------------------------------------
async function info() {
  const key = await fs.readFile(path.join(HOME, ".ssh", "id_ed25519.pub"), "utf8").catch(() => "");
  const cfg = async (k) => (await run("git", ["config", "--global", k], { cwd: HOME })).out.trim();
  return { projects: await projects(), current, chatPort: CHAT_PORT, sshKey: key.trim(),
           gitName: await cfg("user.name"), gitEmail: await cfg("user.email"),
           hubPort: process.env.MIA_HUB_PORT || "8440" };
}

async function sshKey() {
  const file = path.join(HOME, ".ssh", "id_ed25519");
  await fs.mkdir(path.dirname(file), { recursive: true, mode: 0o700 });
  if (!(await fs.stat(file).catch(() => null))) {
    const r = await run("ssh-keygen", ["-q", "-t", "ed25519", "-N", "", "-C", "mia", "-f", file], { cwd: HOME });
    if (r.code !== 0) throw new Failure(500, r.err.trim() || "ssh-keygen failed");
  }
  return info();
}

// --- the Workspace page and its actions ----------------------------------------------
const ACTIONS = {
  "GET /api/info": info, "GET /api/tree": tree, "GET /api/file": file, "GET /api/raw": raw,
  "GET /api/status": status, "GET /api/diff": diff, "GET /api/log": log, "GET /api/project-check": projectCheck,
  "GET /api/browse": browse,
  "POST /api/open": (b) => open(b.project), "POST /api/new": newProject, "POST /api/clone": clone,
  "POST /api/remove": removeProject,
  "POST /api/stage": stage, "POST /api/unstage": unstage, "POST /api/commit": commit,
  "POST /api/push": push, "POST /api/pull": pull, "POST /api/remote": remote, "POST /api/ssh-key": sshKey,
};
const STATIC = { "/": ["index.html", "text/html; charset=utf-8"], "/workspace.js": ["workspace.js", "text/javascript; charset=utf-8"] };
// CSP cannot name [::1]: the Workspace with the chat works as localhost or 127.0.0.1.
const cspOrigins = (port) => `http://localhost:${port} http://127.0.0.1:${port}`;
const chatOrigins = cspOrigins(CHAT_PORT);
const PAGE_HEADERS = {
  "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
  "Content-Security-Policy": `default-src 'self'; frame-src ${chatOrigins}; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'`,
};
let busy = Promise.resolve();  // changes one at a time (git locks its index); reads never wait

function readBody(req) {
  return new Promise((resolve, reject) => {
    let size = 0, data = "";
    req.setEncoding("utf8");
    req.on("data", (d) => { size += d.length; if (size > 1e6) { reject(new Failure(413, "Too much data.")); req.destroy(); } else data += d; });
    req.on("end", () => { try { resolve(data ? JSON.parse(data) : {}); } catch { reject(new Failure(400, "Bad JSON.")); } });
    req.on("error", reject);
  });
}

function reply(res, code, payload, headers = {}) {
  if (res.headersSent) return res.end();
  const body = typeof payload === "string" ? payload : JSON.stringify(payload);
  res.writeHead(code, { "Content-Type": typeof payload === "string" ? "text/plain; charset=utf-8" : "application/json",
                        "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store", ...headers });
  res.end(body);
}

const health = async (res) => { const up = await portOpen(OPENCODE); reply(res, up ? 200 : 503, up ? "up\n" : "starting\n"); };
const refused = (port) => `This MiA page opens only on this PC: http://localhost:${port}\n`;

const workspace = http.createServer(async (req, res) => {
  const url = new URL(req.url, "http://x");
  const host = (req.headers.host || "").toLowerCase();
  if (url.pathname === "/mia-health" && req.method === "GET" && (workspaceHosts.has(host) || host === INTERNAL)) return health(res);
  if (!fromThisPC(req, workspaceHosts)) return reply(res, 403, refused(WORKSPACE_PORT));
  if ((req.method === "GET" || req.method === "HEAD") && STATIC[url.pathname]) {
    const [name, type] = STATIC[url.pathname];
    return reply(res, 200, await fs.readFile(path.join(HERE, name), "utf8"), { ...PAGE_HEADERS, "Content-Type": type });
  }
  const action = ACTIONS[`${req.method} ${url.pathname}`];
  if (!action) return reply(res, 404, { error: "not found" });
  if (req.method === "POST" && req.headers["x-mia"] !== "1") return reply(res, 403, { error: "missing X-Mia header" });
  let task;
  if (req.method === "POST") {
    const body = readBody(req);
    body.catch(() => {});  // handled below, when its turn comes; this only keeps Node from stopping
    task = busy.then(async () => action(await body, res));
    busy = task.catch(() => {});
  } else {
    task = action(url.searchParams, res);
  }
  try {
    const result = await task;
    if (!res.headersSent) reply(res, 200, result);
  } catch (e) {
    if (e instanceof Failure) return reply(res, e.code, { error: e.message });
    if (e.code === "ENOENT") return reply(res, 404, { error: "Not found." });
    console.error(e);
    reply(res, 500, { error: `${e.name}: ${e.message}` });
  }
});

// --- the gate in front of OpenCode ----------------------------------------------------
const gate = http.createServer((req, res) => {
  if (!fromThisPC(req, chatHosts)) return reply(res, 403, refused(CHAT_PORT));
  const headers = clean(req.headers);
  headers.authorization = auth;
  const upstream = http.request({ host: "127.0.0.1", port: OPENCODE, method: req.method, path: req.url, headers }, (r) => {
    const out = clean(r.headers);
    delete out["x-frame-options"];
    // Shown only in this PC's Workspace page, never in another website.
    const own = String(out["content-security-policy"] || "").split(";").map((d) => d.trim())
      .filter((d) => d && !d.startsWith("frame-ancestors"));
    out["content-security-policy"] = [...own, `frame-ancestors 'self' ${cspOrigins(WORKSPACE_PORT)}`].join("; ");
    res.writeHead(r.statusCode, out);
    r.pipe(res);
  });
  upstream.on("error", () => {
    if (res.headersSent) return res.destroy();
    reply(res, 502, "The chat is starting. Reload in a moment.\n");
  });
  req.on("error", () => upstream.destroy());
  res.on("close", () => upstream.destroy());  // the tab was closed: end long answers such as live updates
  req.pipe(upstream);
});

// Live connections (WebSocket): checked the same way, then passed through as they are.
gate.on("upgrade", (req, socket, head) => {
  if (!fromThisPC(req, chatHosts)) return socket.end("HTTP/1.1 403 Forbidden\r\n\r\n");
  const upstream = net.connect(OPENCODE, "127.0.0.1", () => {
    const lines = [`${req.method} ${req.url} HTTP/1.1`];
    for (let i = 0; i < req.rawHeaders.length; i += 2) {
      if (req.rawHeaders[i].toLowerCase() !== "authorization") lines.push(`${req.rawHeaders[i]}: ${req.rawHeaders[i + 1]}`);
    }
    lines.push(`Authorization: ${auth}`);
    upstream.write(lines.join("\r\n") + "\r\n\r\n");
    upstream.write(head);
    socket.pipe(upstream).pipe(socket);
  });
  upstream.on("error", () => socket.destroy());
  socket.on("error", () => upstream.destroy());
});

// --- start --------------------------------------------------------------------------
const saved = (await fs.readFile(STATE, "utf8").catch(() => "")).trim();
current = saved ? await folderOf(saved).then((f) => f.rel, () => null) : null;
startChat();
workspace.listen(8080, "0.0.0.0", () => console.log(`workspace: open http://localhost:${WORKSPACE_PORT}`));
gate.listen(8081, "0.0.0.0");
