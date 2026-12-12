/* Synara Studio UI. Vanilla JS, no build step. */
"use strict";

// ------------------------------------------------------------------ helpers
const $ = (sel, root = document) => root.querySelector(sel);

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "html") el.innerHTML = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "value") el.value = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  const add = (c) => {
    if (c == null || c === false) return;
    if (Array.isArray(c)) c.forEach(add);
    else el.append(c.nodeType ? c : document.createTextNode(String(c)));
  };
  kids.forEach(add);
  return el;
}

const I = {
  menu: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M5 8h14M5 12h14M5 16h9"/></svg>',
  plus: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>',
  grid: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><rect x="4" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.5"/></svg>',
  user: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="8" r="4"/><path d="M4.5 20c1.2-3.6 4.1-5 7.5-5s6.3 1.4 7.5 5"/></svg>',
  x: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  check: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
  alert: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 8v5M12 17h.01"/><circle cx="12" cy="12" r="9"/></svg>',
  circle: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="7"/></svg>',
  spin: '<svg class="spin" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M12 3a9 9 0 0 1 9 9"/></svg>',
  out: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M7 17L17 7M8 7h9v9"/></svg>',
  up: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 16V5M7 10l5-5 5 5M5 20h14"/></svg>',
  chev: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg>',
  refresh: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7"/></svg>',
  trash: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/></svg>',
  lock: '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/></svg>',
};
const icon = (name, cls = "") => h("span", { class: "ico " + cls, html: I[name] });

function fmtBytes(n) {
  if (n == null) return "?";
  const u = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  while (n >= 1000 && i < u.length - 1) { n /= 1000; i++; }
  return (i >= 3 ? n.toFixed(2) : i >= 2 ? n.toFixed(1) : n.toFixed(0)) + " " + u[i];
}
function fmtEta(s) {
  if (s == null || !isFinite(s)) return "";
  if (s < 90) return Math.max(1, Math.round(s)) + "s left";
  if (s < 5400) return Math.round(s / 60) + " min left";
  return (s / 3600).toFixed(1) + " h left";
}

async function api(path, opts = {}) {
  const o = { method: opts.method || "GET", headers: {} };
  if (opts.body !== undefined) { o.body = JSON.stringify(opts.body); o.headers["Content-Type"] = "application/json"; if (!opts.method) o.method = "POST"; }
  const r = await fetch(path, o);
  let data = null;
  try { data = await r.json(); } catch (e) { /* not json */ }
  if (!r.ok) throw new Error((data && data.error) || `Request failed (${r.status})`);
  return data;
}

function toast(msg, err = false) {
  const t = h("div", { class: "toast" + (err ? " err" : "") }, msg);
  $("#toasts").append(t);
  setTimeout(() => t.remove(), err ? 6000 : 3200);
}

function comfyUrl() {
  const port = (S.ov && S.ov.comfy.port) || 8188;
  const m = location.hostname.match(/^(.+)-\d+\.proxy\.runpod\.net$/);
  if (m) return `${location.protocol}//${m[1]}-${port}.proxy.runpod.net/`;
  return `${location.protocol}//${location.hostname}:${port}/`;
}

// -------------------------------------------------------------------- state
const S = {
  ov: null, route: "create", modal: null, job: null,
  loraList: null, uploads: [], loraUrl: "", loraErr: null, token: "",
};
const $page = () => $("#page");

// ----------------------------------------------------------------- shell
function render() {
  const app = $("#app");
  const y = window.scrollY;
  app.replaceChildren(h("div", { class: "shell" }, sidebar(), h("main", { class: "main" }, h("div", { id: "page" }, S.route === "loras" ? pageLoras() : pageCreate()))));
  window.scrollTo(0, y);
}
function renderPage() { const p = $page(); if (p) p.replaceChildren(S.route === "loras" ? pageLoras() : pageCreate()); }

function curTheme() {
  try { const t = localStorage.getItem("theme"); if (t === "light" || t === "dark") return t; } catch (e) { /* ignore */ }
  return window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}
function setTheme(t) {
  try { localStorage.setItem("theme", t); } catch (e) { /* ignore */ }
  document.documentElement.dataset.theme = t;
  render();
}
const LOGO = '<svg width="26" height="22" viewBox="0 0 30 26" fill="none" aria-hidden="true"><path d="M2 24 15 2l13 22" stroke="currentColor" stroke-width="2"/><ellipse cx="15" cy="16" rx="14" ry="5" stroke="#E58FB3" stroke-width="1.5" transform="rotate(-14 15 16)"/></svg>';
function sidebar() {
  const c = S.ov && S.ov.comfy;
  const link = (r, label) => h("a", { href: "#/" + r, class: "navlink" + (S.route === r ? " on" : "") }, label);
  const th = curTheme();
  return h("aside", { class: "side" },
    h("a", { href: "#/create", class: "logo" }, h("span", { html: LOGO }), "SYNARA STUDIO"),
    h("nav", { class: "navlinks" }, link("create", "Workflows"), link("loras", "LoRAs")),
    h("div", { class: "side-foot" },
      h("div", { class: "toggle" },
        h("button", { class: th === "light" ? "on" : "", onclick: () => setTheme("light") }, "Light"),
        h("button", { class: th === "dark" ? "on" : "", onclick: () => setTheme("dark") }, "Dark")),
      h("div", { class: "sidecard" },
        h("span", { class: "label faint" }, "ComfyUI"),
        h("span", { class: "sidestat" }, !c ? "Connecting..." : !c.installed ? "Not installed yet" : c.running ? "Running" : c.starting ? "Starting..." : "Stopped"),
        c && c.running ? h("a", { class: "btn sm", href: comfyUrl(), target: "_blank", rel: "noopener" }, "Open ComfyUI") :
          c && c.installed && !c.starting ? h("button", { class: "btn sm", onclick: startComfy }, "Start ComfyUI") : null),
      h("button", { class: "btn sm", "aria-label": "Studio settings", onclick: openMenu }, "Settings")));
}

// ------------------------------------------------------------- modal root
function closeModal() { S.modal = null; const r = $("#modal-root"); if (r) r.remove(); }
function showModal(content, opts = {}) {
  let root = $("#modal-root");
  if (!root) { root = h("div", { id: "modal-root" }); document.body.append(root); }
  const scrim = h("div", { class: "scrim", onmousedown: (e) => { if (e.target === scrim && opts.dismiss !== false) closeModal(); } },
    h("section", { class: "modal" + (opts.center ? " center" : ""), role: "dialog", "aria-modal": "true" }, content));
  root.replaceChildren(scrim);
}
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && S.modal) closeModal(); });

// ------------------------------------------------------------- workflows
function wfProfile(w) { return w.profiles[w.profiles.length - 1]; }
function installJob() { return S.job && S.job.kind === "install" ? S.job : null; }
function jobWf(job) {
  const m = job && /^Install ([^/]+)\//.exec(job.title || "");
  const ws = (S.ov && S.ov.workflows) || [];
  return (m && ws.find((w) => w.id === m[1])) || ws[0] || null;
}

function pageCreate() {
  const ov = S.ov;
  const wfs = ov ? ov.workflows : [];
  const kindOf = (w) => (w.kind === "video" ? "video" : "image");
  const shown = wfs.filter((w) => !S.filter || kindOf(w) === S.filter);
  const kinds = [...new Set(wfs.map(kindOf))];
  const c = ov && ov.comfy;
  const chip = (k, label) => h("button", { class: "chip" + ((S.filter || "") === k ? " on" : ""), onclick: () => { S.filter = k; renderPage(); } }, label);
  const step = (n, t) => h("div", { class: "step" }, h("span", { class: "label acc" }, n), h("span", null, t));
  return h("div", { class: "page-col" },
    h("div", { class: "headrow" }, h("h1", { class: "hf-h" }, "Workflows"),
      ov ? h("span", { class: "pill" }, `${wfs.length} workflow${wfs.length === 1 ? "" : "s"} · ${fmtBytes(wfs.reduce((a, w) => a + (wfProfile(w).remaining || 0), 0))} to install`) : null),
    h("div", { class: "hl" },
      h("div", { class: "hl-top" },
        h("div", null, h("div", { class: "hl-title" }, "One-click installs"), h("div", { class: "hl-sub" }, "Install a workflow and everything it needs: ComfyUI, custom nodes, models and LoRAs.")),
        h("div", { class: "hl-actions" },
          c && c.running ? h("a", { class: "btn primary", href: comfyUrl(), target: "_blank", rel: "noopener" }, "Open ComfyUI") :
            c && c.installed && !c.starting ? h("button", { class: "btn primary", onclick: startComfy }, "Start ComfyUI") : null)),
      h("div", { class: "steps" }, step("01", "Pick a workflow and press Install"), step("02", "Wait for the downloads to finish"), step("03", "Open ComfyUI and start generating"))),
    kinds.length > 1 ? h("div", { class: "chips" }, chip("", "All"), kinds.map((k) => chip(k, k[0].toUpperCase() + k.slice(1)))) : null,
    !ov ? h("div", { class: "empty" }, "Connecting...") : h("div", { class: "cards" }, shown.map(heroCard)));
}

function heroCard(w) {
  const p = wfProfile(w), ov = S.ov, anyJob = installJob(), job = anyJob && jobWf(anyJob) && jobWf(anyJob).id === w.id ? anyJob : null;
  const running = job && job.state === "running";
  const otherBusy = !running && anyJob && anyJob.state === "running";
  const ready = p.ready && !running;
  let actions;
  if (running) {
    actions = h("div", { class: "cardprog" },
      h("div", { class: "prog-line" }, h("span", null, `Installing ${Math.round(job.pct)}%`), h("span", { class: "meta" }, job.speed > 1e5 ? `${fmtBytes(job.speed)}/s` : "Setting up...")),
      h("div", { class: "bar" }, h("i", { style: `width:${job.pct}%` })),
      h("p", { class: "meta" }, "You can close this window. The install keeps running."),
      h("button", { class: "btn", onclick: openProgress }, "View progress"));
  } else if (ready) {
    const up = ov.comfy.running;
    actions = h("div", { class: "btnrow" },
      up ? h("a", { class: "btn primary", href: comfyUrl(), target: "_blank", rel: "noopener" }, "Open ComfyUI") :
        h("button", { class: "btn primary", onclick: startComfy }, "Start ComfyUI"),
      h("button", { class: "btn", onclick: () => openInstall(w, p, "Update") }, "Update"),
      h("button", { class: "btn", onclick: () => openInstall(w, p, "Repair") }, "Repair"));
  } else {
    actions = h("div", { class: "btnrow" },
      h("button", { class: "btn primary", disabled: otherBusy || null, onclick: () => openInstall(w, p, "Install") }, "Install"));
  }
  const kind = (w.kind === "video" ? "VIDEO" : "IMAGE");
  return h("article", { class: "wcard" },
    h("div", { class: "wthumb", style: w.cover ? `background-image:url('${w.cover}')` : "" }, h("span", { class: "tag" }, kind)),
    h("div", { class: "wbody" },
      h("div", { class: "wtitle" }, w.title), h("div", { class: "wdesc" }, w.description),
      h("div", { class: "wmeta" }, ready ? "Installed" : p.remaining ? fmtBytes(p.remaining) + " download" : "Nothing to download"),
      h("div", { class: "wmeta" }, "ComfyUI workflow · " + (p.total || p.count || "") + (p.total || p.count ? " items" : "")),
      actions));
}

async function startComfy() {
  try { await api("/api/comfy", { body: { action: "start" } }); toast("Starting ComfyUI..."); setTimeout(async () => { await loadOverview(); renderPage(); }, 3000); }
  catch (e) { toast(e.message, true); }
}

// ----------------------------------------------------------- install modal
async function openInstall(w, p, verb) {
  if (installJob() && installJob().state === "running") return openProgress();
  S.modal = { type: "install", wf: w.id, profile: p.id, verb };
  showModal(h("p", null, "Checking your system..."));
  try {
    const plan = await api(`/api/plan?workflow=${encodeURIComponent(w.id)}&profile=${encodeURIComponent(p.id)}`);
    if (!S.modal || S.modal.type !== "install") return;
    renderInstall(w, plan);
  } catch (e) { toast(e.message, true); closeModal(); }
}

function renderInstall(w, plan) {
  const m = S.modal, c = plan.checks, t = plan.totals;
  const lic = plan.notices.find((n) => n.ack);
  const gpuBad = c.gpu.need && !c.gpu.ok;
  const diskBad = !c.disk.ok && t.remaining > 0;
  const warn = (txt) => h("div", { class: "warnrow" }, h("span", { html: I.alert }), h("span", null, txt));
  const licenceText = h("p", { class: "fine hidden", id: "lic-text" }, lic ? lic.text : "");
  const body = [
    h("h3", null, `${m.verb} ${w.title}`),
    h("p", null, w.description),
    t.remaining ? h("p", { style: "margin-top:16px" }, h("b", { style: "color:var(--ink)" }, fmtBytes(t.remaining)), " to download." + (lic ? " By installing you accept the " : ""),
      lic ? h("button", { class: "linkbtn", onclick: () => $("#lic-text").classList.toggle("hidden") }, lic.title) : null, lic ? "." : "") :
      h("p", { style: "margin-top:16px" }, m.verb === "Install" ? "Nothing to download." : "Everything will be checked and anything missing re-downloaded."),
    licenceText,
    gpuBad ? warn(c.gpu.have ? `Your GPU has ${Math.round(c.gpu.have)} GB. This workflow needs ${c.gpu.need} GB or more and may run out of memory.` : `No GPU detected. This workflow needs ${c.gpu.need} GB or more.`) : null,
    diskBad ? warn(`Not enough free disk space: ${fmtBytes(c.disk.free)} free, about ${fmtBytes(t.remaining)} needed.`) : null,
    h("div", { class: "foot" },
      h("button", { class: "btn", onclick: closeModal }, "Cancel"),
      h("button", { class: "btn primary", disabled: diskBad || null, onclick: () => startInstall(w, plan) }, gpuBad ? "Install anyway" : m.verb)),
  ];
  showModal(body);
}

async function startInstall(w, plan) {
  const m = S.modal;
  try {
    await api("/api/install", { body: { selection: [{ workflow: m.wf, profile: m.profile }], acks: plan.notices.filter((n) => n.ack).map((n) => n.id) } });
    S.job = null;
    openProgress();
    pollJob();
  } catch (e) { toast(e.message, true); }
}

// ---------------------------------------------------------- progress modal
function openProgress() {
  S.modal = { type: "progress" };
  const refs = { pct: h("div", { class: "big" }, "0%"), bar: h("i"), eta: h("p", null, "Starting...") };
  S.modal.refs = refs;
  showModal([
    h("h3", null, "Installing " + ((jobWf(S.job) || (S.ov && S.ov.workflows[0]) || {}).title || "")),
    h("p", null, "You can close this window. The install keeps running."),
    refs.pct, h("div", { class: "bar" }, refs.bar), h("p", { style: "margin-top:12px" }, refs.eta),
    h("div", { class: "foot" },
      h("button", { class: "btn quiet", onclick: async () => { try { await api("/api/job/cancel", { method: "POST", body: {} }); toast("Cancelling..."); } catch (e) { toast(e.message, true); } } }, "Cancel install"),
      h("button", { class: "btn", onclick: () => { closeModal(); toast("Installing in the background. We will tell you when it is ready."); } }, "Close")),
  ]);
  if (S.job) updateProgressModal(S.job);
}
function updateProgressModal(job) {
  const m = S.modal;
  if (!m || m.type !== "progress" || !m.refs) return;
  m.refs.pct.textContent = Math.round(job.pct) + "%";
  m.refs.bar.style.width = job.pct + "%";
  const live = job.speed > 1e5;
  m.refs.eta.textContent = live ? `Downloading · ${fmtBytes(job.speed)}/s` + (job.eta ? ` · about ${fmtEta(job.eta).replace(" left", "")} left` : "")
    : (job.phase ? job.phase + "..." : "Working...") + " (setting up, this can take a few minutes)";
}

function plainReason(msg, state) {
  msg = msg || "";
  if (state === "needs_source" || /needs a link|no source|link needed/i.test(msg)) return "No download link is available for it yet.";
  if (/451/.test(msg)) return "It is unavailable in your region (HTTP 451).";
  if (/denied|401|403|token/i.test(msg)) return "It needs an access token. Add one in the Studio menu under Access tokens.";
  if (/disk|space/i.test(msg)) return "There is not enough free disk space.";
  return msg || "The download did not finish.";
}

function endModal(job) {
  const bad = job.items.filter((i) => i.state === "error" || i.state === "needs_source");
  const wf = jobWf(job), name = (wf && wf.title) || "Your workflow";
  S.lastWf = wf;
  if (job.state === "cancelled") { closeModal(); toast("Install cancelled. Progress is kept and will resume."); return; }
  if (job.state === "done" || (!bad.length && job.state !== "failed")) {
    S.modal = { type: "ready" };
    showModal([
      h("div", { class: "badge-ico ok", html: I.check.replace('width="16" height="16"', 'width="28" height="28"') }),
      h("h3", null, `${name} is ready`), h("p", null, "Everything is installed and ComfyUI is running."),
      h("div", { class: "foot col" }, h("a", { class: "btn primary lg block", href: comfyUrl(), target: "_blank", rel: "noopener", onclick: closeModal }, "Open ComfyUI", h("span", { html: I.out })))], { center: true });
    return;
  }
  const first = bad[0];
  S.modal = { type: "failed" };
  showModal([
    h("div", { class: "badge-ico warn", html: I.alert.replace('width="16" height="16"', 'width="28" height="28"') }),
    h("h3", null, bad.length > 1 ? `${bad.length} files couldn't be installed` : "One file couldn't be installed"),
    h("p", null, "Everything else is installed. You can retry, or add a missing LoRA yourself from the LoRAs page."),
    first ? h("div", { class: "detail" }, h("b", null, first.label), h("span", null, plainReason(first.msg, first.state))) : null,
    h("div", { class: "foot col" },
      h("button", { class: "btn primary lg block", onclick: retryInstall }, "Retry"),
      h("a", { class: "btn quiet block", href: comfyUrl(), target: "_blank", rel: "noopener", onclick: closeModal }, "Open ComfyUI anyway"))], { center: true });
}

async function retryInstall() {
  const w = S.lastWf || S.ov.workflows[0];
  closeModal();
  if (!w) return;
  await openInstall(w, wfProfile(w), "Install");
}

// ----------------------------------------------------------------- polling
let polling = false;
async function pollJob() {
  if (polling) return;
  polling = true;
  try {
    while (true) {
      const r = await api("/api/job?since=1000000");
      const job = r.job;
      if (!job) { S.job = null; break; }
      S.job = job;
      if (S.route === "create") renderPage();
      else if (S.route === "loras") renderPage();
      updateProgressModal(job);
      if (job.state !== "running") {
        await loadOverview();
        if (job.kind === "install") {
          if (S.modal && S.modal.type === "progress") endModal(job);
          else if (job.state === "done") toast(`${(jobWf(job) || {}).title || "Workflow"} is ready.`);
          else if (job.state !== "cancelled") toast("The install needs attention. Open Workflows to retry.", true);
        } else {
          await loadLoras();
          if (job.state === "failed") { const it = job.items[0]; S.loraErr = { msg: (it && it.msg) || "That LoRA couldn't be installed." }; }
          else { S.loraErr = null; S.loraUrl = ""; toast("LoRA installed."); }
        }
        renderPage();
        break;
      }
      await new Promise((res) => setTimeout(res, 1000));
    }
  } catch (e) { /* transient */ }
  polling = false;
}

async function loadOverview() {
  try {
    S.ov = await api("/api/overview");
    const side = $(".side"); if (side) side.replaceWith(sidebar());
    if (S.ov.job && S.ov.job.state === "running" && !polling) pollJob();
  } catch (e) { /* offline */ }
}

// ------------------------------------------------------------------- loras
function looksLikeLora(u) {
  try {
    const x = new URL(u);
    const host = x.hostname.toLowerCase();
    return /civitai\./.test(host) || host === "huggingface.co" || host === "hf.co" || x.pathname.toLowerCase().endsWith(".safetensors");
  } catch (e) { return false; }
}

function pageLoras() {
  const loraJob = S.job && S.job.kind === "lora" ? S.job : null;
  const busy = S.job && S.job.state === "running";
  const linkIn = h("input", { class: "field" + (S.linkBad ? " bad" : ""), placeholder: "CivitAI or Hugging Face link", value: S.loraUrl, "aria-label": "LoRA link",
    oninput: (e) => { S.loraUrl = e.target.value; }, onkeydown: (e) => { if (e.key === "Enter") addLink(); } });
  const fileIn = h("input", { type: "file", accept: ".safetensors", multiple: true, class: "hidden", onchange: (e) => { uploadFiles([...e.target.files]); e.target.value = ""; } });
  const up = h("button", { class: "upload", onclick: () => fileIn.click(),
    ondragover: (e) => { e.preventDefault(); up.classList.add("drag"); }, ondragleave: () => up.classList.remove("drag"),
    ondrop: (e) => { e.preventDefault(); up.classList.remove("drag"); uploadFiles([...e.dataTransfer.files]); } },
    h("span", { html: I.up }), "Upload a .safetensors file");
  const lib = S.loraList;
  const rows = [];
  if (loraJob && loraJob.state === "running") {
    const it = loraJob.items[0];
    rows.push(h("div", { class: "row col" },
      h("div", { class: "top2" }, h("div", { class: "nm" }, it && it.label !== "LoRA" ? it.label : "Installing LoRA..."), h("span", { class: "sz" }, Math.round(loraJob.pct) + "%"),
        h("button", { class: "btn quiet sm", onclick: () => api("/api/job/cancel", { method: "POST", body: {} }) }, "Cancel")),
      h("div", { class: "bar sm" }, h("i", { style: `width:${loraJob.pct}%` }))));
  }
  if (S.loraErr && !(loraJob && loraJob.state === "running")) rows.push(errorRow());
  S.uploads.forEach((u) => rows.push(h("div", { class: "row col" },
    h("div", { class: "top2" }, h("div", { class: "nm" }, u.name), u.error ? h("span", { class: "sz", style: "color:var(--err)" }, u.error) : h("span", { class: "sz" }, u.done ? "Done" : Math.round((100 * u.sent) / u.total) + "%")),
    u.error ? null : h("div", { class: "bar sm" }, h("i", { style: `width:${(100 * u.sent) / u.total}%` })))));
  (lib || []).forEach((l) => rows.push(loraRow(l)));
  return h("div", { class: "page-col" },
    h("div", { class: "headrow" }, h("h1", { class: "hf-h" }, "LoRAs")),
    h("div", { class: "narrow" },
      h("p", { class: "sub", style: "margin:0 0 20px" }, "Add your own LoRAs to use in ComfyUI. Paste a link or upload a file."),
      h("div", { class: "card" }, h("h4", null, "Add by link"), h("p", null, "A CivitAI or Hugging Face page."),
        h("div", { class: "inline" }, linkIn, h("button", { class: "btn primary", disabled: busy || null, onclick: addLink }, "Install")),
        S.linkBad ? h("div", { class: "errtxt" }, "That link is not a LoRA. Use a CivitAI or Hugging Face page, or a .safetensors file.") : null,
        h("div", { class: "or" }, "or"), up, fileIn)),
    h("div", { class: "lib" }, h("h4", { style: "margin-top:8px" }, "Your LoRAs"),
      !lib ? h("div", { class: "empty" }, "Loading...") :
        !rows.length ? h("div", { class: "empty" }, h("b", null, "No LoRAs yet"), "Install one from a link or upload a file.") : rows));
}

function errorRow() {
  const msg = S.loraErr.msg;
  const needsTok = /denied|401|403|token/i.test(msg);
  const hf = /hugging/i.test(msg);
  if (!needsTok) return h("div", { class: "row col" }, h("div", { class: "top2" }, h("div", { class: "nm", style: "white-space:normal;color:var(--err)" }, plainReason(msg)),
    h("button", { class: "btn quiet sm", onclick: () => { S.loraErr = null; renderPage(); } }, "Dismiss")));
  const inp = h("input", { class: "field", type: "password", placeholder: hf ? "Hugging Face token" : "CivitAI token", oninput: (e) => { S.token = e.target.value; } });
  return h("div", { class: "row col" }, h("div", { class: "tok" },
    h("p", null, "This LoRA needs a " + (hf ? "Hugging Face" : "CivitAI") + " token."),
    h("div", { class: "inline" }, inp, h("button", { class: "btn primary", onclick: async () => {
      const v = S.token.trim(); if (!v) return;
      try { await api("/api/settings", { body: { [hf ? "hf_token" : "civitai_token"]: v } }); S.token = ""; S.loraErr = null; await addLink(true); } catch (e) { toast(e.message, true); }
    } }, "Save and retry")),
    h("a", { href: hf ? "https://huggingface.co/settings/tokens" : "https://civitai.com/user/account", target: "_blank", rel: "noopener", style: "display:inline-block;margin-top:8px;font-size:13px" }, "Where do I get a token?")));
}

async function addLink(retry) {
  const url = (S.loraUrl || "").trim();
  if (!url) return;
  if (!looksLikeLora(url)) { S.linkBad = true; renderPage(); return; }
  S.linkBad = false; S.loraErr = null;
  try { await api("/api/loras/link", { body: { url } }); S.job = null; pollJob(); if (!retry) toast("Installing LoRA..."); renderPage(); }
  catch (e) { S.loraErr = { msg: e.message }; renderPage(); }
}

function loraRow(l) {
  return h("div", { class: "row" }, h("div", { class: "nm", title: l.name }, l.name),
    l.partial ? h("span", { class: "sz" }, "incomplete") : null,
    h("span", { class: "sz" }, fmtBytes(l.size)),
    l.managed ? null : h("button", { class: "icon-btn", style: "width:36px;height:36px;border:0", "aria-label": "Delete " + l.name, title: "Delete",
      onclick: async () => { if (!confirm(`Delete ${l.name}?`)) return; try { await api("/api/loras/" + encodeURIComponent(l.name), { method: "DELETE" }); await loadLoras(); } catch (e) { toast(e.message, true); } }, html: I.trash }));
}
async function loadLoras() {
  try { S.loraList = (await api("/api/loras")).items; } catch (e) { S.loraList = []; }
  if (S.route === "loras") renderPage();
}

const CHUNK = 32 * 1024 * 1024;
function postChunk(url, blob, onprog) {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open("POST", url);
    x.upload.onprogress = (e) => e.lengthComputable && onprog(e.loaded);
    x.onload = () => { let j = {}; try { j = JSON.parse(x.responseText); } catch (e) { /* ignore */ } resolve({ status: x.status, json: j }); };
    x.onerror = () => reject(new Error("Network error"));
    x.send(blob);
  });
}
async function uploadFiles(files) {
  for (const f of files) {
    if (!f.name.toLowerCase().endsWith(".safetensors")) { toast(`${f.name} is not a LoRA. Use a .safetensors file.`, true); continue; }
    const u = { name: f.name, total: f.size, sent: 0, done: false, error: null };
    S.uploads.push(u); renderPage();
    try {
      let offset = 0, tries = 0;
      while (offset < f.size) {
        const end = Math.min(offset + CHUNK, f.size);
        const url = `/api/loras/chunk?name=${encodeURIComponent(f.name)}&offset=${offset}&total=${f.size}`;
        const base = offset;
        const res = await postChunk(url, f.slice(offset, end), (loaded) => { u.sent = base + loaded; renderPage(); });
        if (res.status === 409 && res.json && typeof res.json.have === "number" && tries++ < 5) { offset = res.json.have; u.sent = offset; continue; }
        if (res.status !== 200) throw new Error((res.json && res.json.error) || `Upload failed (${res.status})`);
        offset = end; u.sent = offset; tries = 0; renderPage();
      }
      u.done = true;
    } catch (e) { u.error = e.message; }
    await loadLoras();
  }
  setTimeout(() => { S.uploads = S.uploads.filter((u) => !u.done); renderPage(); }, 2500);
}

// -------------------------------------------------------------------- menu
function openMenu() {
  const ov = S.ov;
  if (!ov) return;
  S.modal = { type: "menu" };
  const c = ov.comfy;
  const act = (action) => async () => { try { await api("/api/comfy", { body: { action } }); toast("ComfyUI: " + action); setTimeout(async () => { await loadOverview(); openMenu(); renderPage(); }, 2500); } catch (e) { toast(e.message, true); } };
  const tokenField = (label, key, ph) => {
    const inp = h("input", { class: "field", type: "password", placeholder: ov.settings[key] ? "Saved. Paste a new one to replace" : ph });
    return h("div", null, h("label", null, label), h("div", { class: "inline" }, inp,
      h("button", { class: "btn", onclick: async () => { const v = inp.value.trim(); if (!v) return; try { await api("/api/settings", { body: { [key]: v } }); toast(label + " saved"); await loadOverview(); openMenu(); } catch (e) { toast(e.message, true); } } }, "Save")));
  };
  showModal([
    h("div", { style: "display:flex;justify-content:space-between;align-items:center;margin-bottom:16px" }, h("h3", { style: "margin:0" }, "Studio"),
      h("button", { class: "icon-btn", "aria-label": "Close", onclick: closeModal, html: I.x })),
    h("div", { class: "mrow" }, h("div", null, h("b", null, "ComfyUI"), h("small", null, !c.installed ? "Not installed yet" : c.running ? "Running" : c.starting ? "Starting..." : "Stopped")),
      h("div", { style: "display:flex;gap:8px" },
        c.installed && !c.running && !c.starting ? h("button", { class: "btn sm", onclick: act("start") }, "Start") : null,
        c.running ? h("button", { class: "btn sm", onclick: act("restart") }, "Restart") : null,
        c.installed ? h("button", { class: "btn quiet sm", onclick: showComfyLog }, "Log") : null)),
    h("div", { class: "mrow" }, h("div", null, h("b", null, "System"),
      h("small", null, ov.gpu.present ? `${ov.gpu.name} · ${Math.round(ov.gpu.vram_gb)} GB VRAM` : "No GPU detected"),
      h("small", null, `${fmtBytes(ov.disk.free)} free of ${fmtBytes(ov.disk.total)}`))),
    h("div", { class: "mrow" }, h("div", null, h("b", null, "ComfyUI theme"), h("small", null, "Haloform Dark. Import it in ComfyUI under Settings > Appearance > Color Palette.")),
      h("a", { class: "btn sm", href: "/haloform-dark.json", download: "comfyui-haloform-dark.json" }, "Download")),
    h("details", { class: "acc" }, h("summary", null, h("span", null, "Access tokens", h("small", null, "Hugging Face, CivitAI")), h("span", { html: I.chev })),
      h("div", { class: "stack" }, h("p", { class: "fine", style: "margin:0" }, "Only needed for some downloads."),
        tokenField("Hugging Face", "hf_token", "hf_..."), tokenField("CivitAI", "civitai_token", "API key"))),
    h("p", { class: "fine" }, "Synara Studio v" + ov.version),
  ]);
}
async function showComfyLog() {
  const txt = await (await fetch("/api/comfy/log?tail=300")).text();
  S.modal = { type: "log" };
  showModal([h("h3", null, "ComfyUI log"), h("pre", { class: "log" }, txt || "(empty)"), h("div", { class: "foot" }, h("button", { class: "btn", onclick: openMenu }, "Back"))]);
}

// ----------------------------------------------------------------- routing
function route() {
  const r = (location.hash.replace(/^#\/?/, "") || "create").split("/")[0];
  S.route = r === "loras" ? "loras" : "create";
  if (S.route === "loras") loadLoras();
  render();
}
window.addEventListener("hashchange", route);

(async function init() {
  route();
  await loadOverview();
  render();
  if (S.ov && S.ov.job) { S.job = null; pollJob(); }
  setInterval(async () => {
    if (document.hidden || S.modal) return;
    const before = JSON.stringify(S.ov && [S.ov.comfy, S.ov.workflows.map((w) => w.profiles.map((p) => p.ready))]);
    await loadOverview();
    if (JSON.stringify(S.ov && [S.ov.comfy, S.ov.workflows.map((w) => w.profiles.map((p) => p.ready))]) !== before && S.route === "create") renderPage();
  }, 6000);
})();
