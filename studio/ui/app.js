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
  ov: null, route: "create", kind: "photo",
  sheet: null,          // {mode:'plan'|'progress', wf, profile, everything, plan, acks:Set}
  job: null, logNext: 0, logLines: [],
  uploads: [], loraList: null, gallery: null,
};

// ----------------------------------------------------------------- shell
function render() {
  const app = $("#app");
  const keepScroll = window.scrollY;
  app.replaceChildren(
    h("div", { class: "wrap" }, header(), S.route === "create" ? pageCreate() : S.route === "gallery" ? pageGallery() : pageLoras()),
    nav(),
  );
  window.scrollTo(0, keepScroll);
}

function statusPill() {
  const ov = S.ov;
  if (!ov) return h("span", { class: "pill" }, "Connecting...");
  const gpu = ov.gpu, c = ov.comfy;
  const jobRunning = S.job && S.job.state === "running";
  let dot = "", label = "";
  if (jobRunning) { dot = "warn"; label = `${S.job.kind === "lora" ? "adding LoRA" : "installing"} ${Math.round(S.job.pct)}%`; }
  else if (c.running) { dot = "ok"; label = "ComfyUI running"; }
  else if (c.starting) { dot = "warn"; label = "ComfyUI starting"; }
  else if (!c.installed) { dot = ""; label = "not installed"; }
  else { dot = ""; label = "ComfyUI stopped"; }
  return h("button", { class: "pill", onclick: () => jobRunning ? openProgress() : openMenu(), title: "Status" },
    h("span", { class: "dot " + dot }),
    h("b", null, gpu.present ? gpu.short : "No GPU"),
    gpu.present ? h("span", null, `${Math.round(gpu.vram_gb)} GB`) : null,
    h("span", null, "· " + label));
}

function header() {
  const ov = S.ov;
  const brand = (ov && ov.brand) || "Synara";
  return h("div", null,
    h("div", { class: "top" },
      h("h1", { class: "brand" }, brand, " ", h("span", { class: "serif" }, "Studio")),
      h("div", { class: "top-actions" },
        ov && ov.comfy.running ? h("a", { class: "btn primary", href: comfyUrl(), target: "_blank", rel: "noopener" }, "Open ComfyUI", h("span", { html: I.out })) : null,
        h("button", { class: "icon-btn", "aria-label": "Menu", onclick: openMenu, html: I.menu }),
      )),
    h("div", { class: "status-row" }, statusPill(),
      ov && ov.disk ? h("span", { class: "pill" }, "Disk ", h("b", null, fmtBytes(ov.disk.free)), " free") : null));
}

function nav() {
  const item = (r, label, ic) => h("a", { href: "#/" + r, class: S.route === r ? "on" : "" }, h("span", { html: I[ic] }), label);
  return h("nav", { class: "nav" }, item("create", "Create", "plus"), item("gallery", "Gallery", "grid"), item("loras", "LoRAs", "user"));
}

// ----------------------------------------------------------------- create
function pageCreate() {
  const ov = S.ov;
  const wfs = ov ? ov.workflows.filter((w) => w.kind === S.kind) : [];
  const count = wfs.reduce((a, w) => a + w.profiles.length, 0);
  return h("div", null,
    h("div", { class: "tabs" },
      h("div", null, h("button", { class: "tab active" }, "Workflows")),
      h("div", { class: "seg" },
        h("button", { class: S.kind === "photo" ? "on" : "", onclick: () => { S.kind = "photo"; render(); } }, "Photo"),
        h("button", { class: S.kind === "video" ? "on" : "", onclick: () => { S.kind = "video"; render(); } }, "Video"))),
    h("div", { class: "banner" },
      h("span", null, "One-click installs for your ComfyUI workflows: models, LoRAs, custom nodes and the workflow files."),
      h("button", { class: "btn primary", onclick: () => openPlan(null, null, true) }, "Install everything")),
    h("div", { class: "section-head" },
      h("h2", null, "Your ", h("span", { class: "serif" }, "workflows")),
      h("span", null, count + (S.kind === "photo" ? " photo" : " video") + " workflows")),
    count ? h("div", { class: "grid" }, wfs.flatMap((w) => w.profiles.map((p, i) => card(w, p, i)))) :
      h("div", { class: "empty" }, h("h3", null, ov ? `No ${S.kind} workflows yet` : "Loading..."),
        ov ? 'Add a manifest folder under manifests/ with "kind": "' + S.kind + '" and it shows up here.' : ""),
  );
}

function card(w, p, idx) {
  const hue = ((w.hue != null ? w.hue : 28) + idx * 22) % 360;
  const art = h("div", { class: "art", style: w.cover ? `background:url(${w.cover}) center/cover` :
    `background: radial-gradient(120% 90% at 85% 0%, hsl(${hue} 55% 46%) 0%, transparent 60%), radial-gradient(90% 80% at 0% 100%, hsl(${(hue + 40) % 360} 40% 22%) 0%, transparent 70%), hsl(${hue} 25% 14%)` },
    w.cover ? null : h("div", { class: "glyph" }, w.title.charAt(0).toUpperCase()));
  let chip;
  if (p.ready) chip = h("span", { class: "chip ok" }, h("span", { html: I.check }), "Installed");
  else if (p.installed > 0) chip = h("span", { class: "chip" }, `${p.installed}/${p.total} installed`);
  else chip = h("span", { class: "chip" }, "Install", p.remaining ? " · " + fmtBytes(p.remaining) : "");
  return h("button", { class: "card", onclick: () => openPlan(w.id, p.id, false) },
    art, p.badge ? h("span", { class: "tag" }, p.badge) : null,
    h("div", { class: "meta" }, h("h3", null, p.title), h("p", null, p.description),
      h("div", { class: "row" }, h("span", { class: "kind" }, w.kind === "video" ? "Video" : "Photo"), chip)));
}

// ------------------------------------------------------------------ sheet
function closeSheet() {
  S.sheet = null;
  const s = $("#sheet-root");
  if (s) s.remove();
}
function mountSheet(node) {
  let root = $("#sheet-root");
  if (!root) { root = h("div", { id: "sheet-root" }); document.body.append(root); }
  root.replaceChildren(node);
}

async function openPlan(wid, pid, everything) {
  if (S.job && S.job.state === "running" && S.job.kind === "install") return openProgress();
  S.sheet = { mode: "plan", wf: wid, profile: pid, everything: !!everything, plan: null, acks: new Set() };
  mountSheet(h("div", { class: "scrim" }, h("section", { class: "sheet" }, h("div", { class: "sheet-head" }, h("h2", null, "Loading...")))));
  await refreshPlan();
}

async function refreshPlan() {
  const sh = S.sheet;
  if (!sh) return;
  try {
    const q = sh.everything ? "everything=1" : `workflow=${encodeURIComponent(sh.wf)}&profile=${encodeURIComponent(sh.profile)}`;
    sh.plan = await api("/api/plan?" + q);
    renderPlan();
  } catch (e) { toast(e.message, true); closeSheet(); }
}

function sheetShell(title, desc, body, foot) {
  const scrim = h("div", { class: "scrim", onmousedown: (e) => { if (e.target === scrim && !(S.sheet && S.sheet.mode === "progress" && S.job && S.job.state === "running")) closeSheet(); } },
    h("section", { class: "sheet" },
      h("div", { class: "sheet-head" }, h("div", null, h("h2", { html: title }), desc ? h("p", null, desc) : null),
        h("button", { class: "icon-btn", "aria-label": "Close", onclick: closeSheet, html: I.x })),
      h("div", { class: "sheet-body" }, body), foot ? h("div", { class: "sheet-foot" }, foot) : null));
  return scrim;
}

function stateIcon(st) {
  if (st === "installed" || st === "done" || st === "skip") return icon("check", "ok");
  if (st === "warn" || st === "partial" || st === "needs_source") return icon("alert", "warn");
  if (st === "error") return icon("alert", "err");
  if (st === "running") return icon("spin");
  return icon("circle");
}

function renderPlan() {
  const sh = S.sheet, plan = sh.plan;
  const ov = S.ov;
  let title, desc;
  if (sh.everything) { title = 'Install <span class="serif">everything</span>'; desc = "Every workflow, at its fullest profile."; }
  else {
    const w = ov.workflows.find((x) => x.id === sh.wf), p = w.profiles.find((x) => x.id === sh.profile);
    const [first, ...rest] = p.title.split(" ");
    title = `${first} <span class="serif">${rest.join(" ")}</span>`; desc = p.description;
  }
  const t = plan.totals, c = plan.checks;
  const chk = (ok, text, warn) => h("span", { class: "check " + (ok ? "ok" : warn ? "warn" : "bad") }, h("span", { html: ok ? I.check : I.alert }), text);
  const checks = h("div", { class: "checks" },
    c.gpu.need ? chk(c.gpu.ok, c.gpu.have ? `GPU ${Math.round(c.gpu.have)} GB (needs ${c.gpu.need}+)` : "No GPU detected (needs " + c.gpu.need + " GB)", c.gpu.have > 0) : null,
    chk(c.disk.ok, `Disk ${fmtBytes(c.disk.free)} free` + (c.disk.recommended_gb ? ` (50 GB+ volume recommended)`.replace("50", c.disk.recommended_gb) : "")),
    chk(true, t.remaining ? `${fmtBytes(t.remaining)} to download${t.unknown_size ? " + unknown" : ""}` : "Nothing to download"),
    !plan.comfy_pinned ? chk(false, "ComfyUI commit not pinned", true) : null);

  const notices = plan.notices.map((n) => h("div", { class: "notice " + (n.level === "warn" ? "warn" : "") },
    h("b", null, n.title), n.text,
    n.ack ? h("label", null, h("input", { type: "checkbox", checked: sh.acks.has(n.id) || null, onchange: (e) => { e.target.checked ? sh.acks.add(n.id) : sh.acks.delete(n.id); updateInstallBtn(); } }), "I've read this") : null));

  const gpuNote = c.gpu.note && !c.gpu.ok ? h("div", { class: "notice warn" }, h("b", null, "GPU note"), c.gpu.note) : null;

  const tokenRow = ov.settings.hf_token ? null : h("div", { class: "notice" },
    h("b", null, "Hugging Face token (optional)"), "Needed only if a model is gated. Stored on your volume.",
    h("div", { class: "source-row", style: "margin-top:10px" },
      h("input", { class: "field", id: "hf-in", type: "password", placeholder: "hf_..." }),
      h("button", { class: "btn sm", onclick: async () => { const v = $("#hf-in").value.trim(); if (!v) return; await api("/api/settings", { body: { hf_token: v } }); S.ov.settings.hf_token = true; toast("Token saved"); renderPlan(); } }, "Save")));

  const groups = {};
  plan.items.forEach((it) => (groups[it.group] = groups[it.group] || []).push(it));
  const list = Object.entries(groups).map(([g, items]) => h("div", null, h("div", { class: "group-title" }, g), items.map(itemRow)));

  const body = h("div", null, checks, gpuNote, notices, tokenRow, list);
  const ready = t.totals_ready;
  const foot = [
    h("div", { class: "sum" }, h("b", null, `${t.installed} of ${t.count}`), " installed",
      t.needs_source ? h("span", { style: "color:var(--warn)" }, ` · ${t.needs_source} need a link`) : null),
    h("div", { style: "display:flex;gap:10px" },
      t.installed === t.count && t.base_installed && ov.comfy.running ?
        h("a", { class: "btn primary", href: comfyUrl(), target: "_blank", rel: "noopener" }, "Open ComfyUI", h("span", { html: I.out })) : null,
      h("button", { class: "btn primary", id: "install-btn", onclick: startInstall }, installLabel(plan))),
  ];
  mountSheet(sheetShell(title, desc, body, foot));
  updateInstallBtn();
}

function installLabel(plan) {
  const t = plan.totals;
  if (t.installed === t.count && t.base_installed) return "Re-verify";
  return t.remaining ? `Install · ${fmtBytes(t.remaining)}` : "Install";
}

function updateInstallBtn() {
  const b = $("#install-btn");
  if (!b) return;
  const need = S.sheet.plan.notices.filter((n) => n.ack).some((n) => !S.sheet.acks.has(n.id));
  const diskBad = !S.sheet.plan.checks.disk.ok && S.sheet.plan.totals.remaining > 0;
  b.disabled = need || diskBad;
  b.title = need ? "Tick the licence note first" : diskBad ? "Not enough disk space" : "";
}

function itemRow(it) {
  const stTxt = { installed: "Installed", partial: it.have ? `Partial ${fmtBytes(it.have)}` : "Partial", missing: it.why === "updated" ? "Update" : it.why === "deps" ? "Needs deps" : it.why === "pin changed" ? "Re-pin" : "To install" }[it.state] || it.state;
  const blocked = it.needs_source && it.state !== "installed";
  const nofile = it.missing_file && it.state !== "installed";
  const stCls = it.state === "installed" ? "ok" : blocked || nofile ? "warn" : it.state === "partial" ? "warn" : "";
  const sub = [];
  if (it.kind === "node") sub.push(blocked ? "repo URL needed" : it.commit ? "pinned @" + it.commit : "unpinned (latest)");
  if (it.source && it.kind !== "node") sub.push(it.source);
  if (it.detail && it.kind !== "node" && it.kind !== "package") sub.push(it.detail);
  if (it.kind === "package") sub.push(it.detail);
  const row = h("div", { class: "item" },
    stateIcon(blocked || nofile ? "needs_source" : it.state),
    h("div", null,
      h("div", { class: "nm" }, it.label, it.license ? h("small", null, it.license) : null, it.optional ? h("small", null, "optional") : null),
      sub.length || it.note ? h("div", { class: "sub" }, sub.join(" · "), it.note && !blocked ? (sub.length ? " · " : "") + it.note : "") : null),
    h("span", { class: "sz" }, it.size ? fmtBytes(it.size) : it.kind === "model" ? "size ?" : ""),
    h("span", { class: "state " + stCls }, blocked ? "Needs link" : nofile ? "File missing" : stTxt));
  if (blocked) {
    const inp = h("input", { class: "field", placeholder: it.kind === "node" ? "Paste the git repo URL" : "Paste a CivitAI, Hugging Face or direct link", onkeydown: (e) => { if (e.key === "Enter") save.click(); } });
    const save = h("button", { class: "btn sm", onclick: async () => {
      const url = inp.value.trim(); if (!url) return;
      try { await api("/api/source", { body: { key: it.key, url } }); toast("Link saved"); await refreshPlan(); } catch (e) { toast(e.message, true); }
    } }, "Save link");
    if (it.note) row.append(h("div", { class: "source-row sub", style: "margin-top:4px" }, it.note));
    row.append(h("div", { class: "source-row" }, inp, save));
  }
  return row;
}

async function startInstall() {
  const sh = S.sheet;
  const body = sh.everything ? { everything: true } : { selection: [{ workflow: sh.wf, profile: sh.profile }] };
  body.acks = [...sh.acks];
  try {
    await api("/api/install", { body });
    S.job = null; S.logLines = []; S.logNext = 0;
    openProgress();
    pollJob();
  } catch (e) { toast(e.message, true); }
}

// --------------------------------------------------------------- progress
let PV = null; // persistent progress view nodes

function openProgress() {
  S.sheet = S.sheet && S.sheet.mode === "progress" ? S.sheet : { mode: "progress" };
  S.sheet.mode = "progress";
  PV = null;
  buildProgress();
  pollJob();
}

function buildProgress() {
  const job = S.job;
  const refs = {};
  refs.pct = h("div", { class: "big-pct" }, "0%");
  refs.phase = h("span", null, "Starting...");
  refs.speed = h("span", null, "");
  refs.bar = h("i");
  refs.list = h("div", null);
  refs.log = h("pre", { class: "logbox" });
  refs.result = h("div");
  refs.foot = h("div", { style: "display:flex;gap:10px;margin-left:auto" });
  refs.rows = {};
  const body = h("div", null, refs.pct,
    h("div", { class: "prog-meta" }, refs.phase, refs.speed),
    h("div", { class: "bar" }, refs.bar), refs.result, refs.list,
    h("details", { class: "log" }, h("summary", null, "Show log"), refs.log));
  const scrim = sheetShell('<span class="serif">Installing</span>', job ? job.title : "", body, refs.foot);
  mountSheet(scrim);
  PV = refs;
  if (job) updateProgress(job);
}

function updateProgress(job) {
  if (!PV || !S.sheet || S.sheet.mode !== "progress") return;
  const P = PV;
  if (!P.built || P.jobId !== job.id) {
    P.jobId = job.id; P.built = true; P.rows = {};
    const groups = {};
    job.items.forEach((it) => (groups[it.group] = groups[it.group] || []).push(it));
    P.list.replaceChildren(...Object.entries(groups).map(([g, items]) => h("div", null, h("div", { class: "group-title" }, g), items.map((it) => {
      const r = { ico: h("span"), msg: h("div", { class: "sub" }), bar: h("i"), st: h("span", { class: "state" }), sz: h("span", { class: "sz" }) };
      r.barWrap = h("div", { class: "bar sm hidden" }, r.bar);
      r.root = h("div", { class: "item" }, r.ico, h("div", null, h("div", { class: "nm" }, it.label), r.msg, r.barWrap), r.sz, r.st);
      P.rows[it.key] = r;
      return r.root;
    }))));
  }
  P.pct.textContent = Math.round(job.pct) + "%";
  P.bar.style.width = job.pct + "%";
  P.phase.textContent = job.phase + (job.state === "running" ? "" : "");
  P.speed.textContent = job.state === "running" && job.speed > 1e5 ? `${fmtBytes(job.speed)}/s · ${fmtEta(job.eta)}` : "";
  for (const it of job.items) {
    const r = P.rows[it.key]; if (!r) continue;
    const ico = stateIcon(it.state);
    r.ico.replaceWith(ico); r.ico = ico;
    r.msg.textContent = it.state === "running" && it.total ? (it.msg || `${fmtBytes(it.done)} of ${fmtBytes(it.total)}`) : it.msg || it.detail || "";
    if (it.state === "error") r.msg.style.color = "var(--err)"; else if (it.state === "warn" || it.state === "needs_source") r.msg.style.color = "var(--warn)"; else r.msg.style.color = "";
    r.barWrap.classList.toggle("hidden", !(it.state === "running" && it.total));
    r.bar.style.width = it.total ? Math.min(100, (100 * it.done) / it.total) + "%" : "0";
    r.sz.textContent = it.total ? fmtBytes(it.total) : "";
    const label = { pending: "Waiting", running: "Working", done: "Done", skip: "Already there", warn: "Warning", error: "Failed", needs_source: "Needs link" }[it.state];
    r.st.textContent = label; r.st.className = "state " + ({ done: "ok", skip: "ok", warn: "warn", needs_source: "warn", error: "err" }[it.state] || "");
  }
  const atBottom = P.log.scrollTop + P.log.clientHeight >= P.log.scrollHeight - 30;
  P.log.textContent = S.logLines.join("\n");
  if (atBottom) P.log.scrollTop = P.log.scrollHeight;

  const done = job.state !== "running";
  const n = job.counts;
  if (done && !P.finalShown) {
    P.finalShown = true;
    const cls = job.state === "done" ? "ok" : job.state === "attention" ? "warn" : "err";
    const msg = {
      done: job.kind === "lora" ? "LoRA added to your library." : "All set. ComfyUI is running and your workflows are in its workflow list.",
      attention: `Finished, but ${n.error + n.needs_source} item(s) need attention. Fix them above and run the install again; finished items are skipped.`,
      failed: "The install stopped early. See the failing item above or the log.", cancelled: "Cancelled. Partial downloads are kept and will resume.",
    }[job.state];
    P.result.replaceChildren(h("div", { class: "result " + cls }, msg, n.warn ? h("div", { class: "muted", style: "margin-top:6px;font-size:13px" }, `${n.warn} warning(s).`) : null));
    P.foot.replaceChildren(
      h("button", { class: "btn", onclick: closeSheet }, "Close"),
      job.open_comfy ? h("a", { class: "btn primary", href: comfyUrl(), target: "_blank", rel: "noopener" }, "Open ComfyUI", h("span", { html: I.out })) :
        job.kind === "install" ? h("button", { class: "btn primary", onclick: () => { closeSheet(); if (S.lastPlan) openPlan(S.lastPlan.wf, S.lastPlan.profile, S.lastPlan.everything); } }, "Back to plan") : null);
  }
  if (!done && !P.cancelBtn) {
    P.cancelBtn = h("button", { class: "btn danger", onclick: async () => { await api("/api/job/cancel", { method: "POST", body: {} }); toast("Cancelling..."); } }, "Cancel");
    P.foot.replaceChildren(P.cancelBtn);
  }
}

// ----------------------------------------------------------------- polling
let polling = false;
async function pollJob() {
  if (polling) return;
  polling = true;
  try {
    while (true) {
      const r = await api("/api/job?since=" + S.logNext);
      const job = r.job;
      if (!job) { S.job = null; break; }
      if (!S.job || S.job.id !== job.id) { S.logLines = []; S.logNext = 0; if (S.job) { /* new job */ } }
      const prev = S.job;
      S.logLines.push(...job.log.lines);
      if (S.logLines.length > 3000) S.logLines = S.logLines.slice(-2500);
      S.logNext = job.log.next;
      S.job = job;
      if (S.sheet && S.sheet.mode === "progress") updateProgress(job);
      updatePillOnly();
      if (job.state !== "running") {
        await loadOverview();
        if (S.route === "loras") { await loadLoras(); }
        render();
        if (S.sheet && S.sheet.mode === "progress") updateProgress(job);
        break;
      }
      await new Promise((r) => setTimeout(r, 1000));
    }
  } catch (e) { /* transient */ }
  polling = false;
}
function updatePillOnly() {
  const sr = $(".status-row");
  if (sr) sr.firstChild.replaceWith(statusPill());
}

async function loadOverview() {
  try {
    S.ov = await api("/api/overview");
    if (S.ov.job && S.ov.job.state === "running" && !polling) pollJob();
  } catch (e) { /* offline */ }
}

// ----------------------------------------------------------------- gallery
function pageGallery() {
  const g = S.gallery;
  return h("div", null,
    h("div", { class: "section-head", style: "margin-top:30px" }, h("h2", null, "Your ", h("span", { class: "serif" }, "gallery")),
      h("button", { class: "btn sm", onclick: loadGallery }, h("span", { html: I.refresh }), "Refresh")),
    !g ? h("div", { class: "empty" }, "Loading...") :
      !g.length ? h("div", { class: "empty" }, h("h3", null, "Nothing generated yet"), "Images from ComfyUI's output folder appear here.") :
        h("div", { class: "masonry" }, g.map((it) => {
          const src = "/api/file?p=" + encodeURIComponent(it.path);
          return h("button", { class: "tile", onclick: () => lightbox(it, src) },
            it.video ? h("video", { src, muted: true, preload: "metadata" }) : h("img", { src, loading: "lazy", alt: it.path }));
        })));
}
function lightbox(it, src) {
  const lb = h("div", { class: "lightbox", onclick: (e) => { if (e.target === lb) lb.remove(); } },
    h("button", { class: "icon-btn x", onclick: () => lb.remove(), html: I.x }),
    it.video ? h("video", { src, controls: true, autoplay: true, loop: true }) : h("img", { src }));
  document.body.append(lb);
  const esc = (e) => { if (e.key === "Escape") { lb.remove(); document.removeEventListener("keydown", esc); } };
  document.addEventListener("keydown", esc);
}
async function loadGallery() {
  try { S.gallery = (await api("/api/gallery")).items; } catch (e) { S.gallery = []; }
  if (S.route === "gallery") render();
}

// ------------------------------------------------------------------- loras
function pageLoras() {
  const ov = S.ov;
  const loraJob = S.job && S.job.kind === "lora" ? S.job : null;
  const linkIn = h("input", { class: "field", id: "lora-link", placeholder: "https://civitai.com/models/...", onkeydown: (e) => { if (e.key === "Enter") addBtn.click(); } });
  const addBtn = h("button", { class: "btn primary", onclick: async () => {
    const url = linkIn.value.trim(); if (!url) return;
    try { await api("/api/loras/link", { body: { url } }); linkIn.value = ""; S.job = null; S.logNext = 0; pollJob(); toast("Downloading..."); render(); } catch (e) { toast(e.message, true); }
  } }, "Add");
  const fileIn = h("input", { type: "file", accept: ".safetensors", multiple: true, class: "hidden", onchange: (e) => { uploadFiles([...e.target.files]); e.target.value = ""; } });
  const up = h("button", { class: "upload", onclick: () => fileIn.click(),
    ondragover: (e) => { e.preventDefault(); up.classList.add("drag"); }, ondragleave: () => up.classList.remove("drag"),
    ondrop: (e) => { e.preventDefault(); up.classList.remove("drag"); uploadFiles([...e.dataTransfer.files]); } },
    h("span", { html: I.up }), "Upload a .safetensors file");

  const tokenIn = h("input", { class: "field", type: "password", placeholder: ov && ov.settings.civitai_token ? "Token saved. Paste a new one to replace" : "CivitAI API key" });
  const lib = S.loraList;
  return h("div", { class: "two" },
    h("div", null, h("h2", null, "Add a LoRA"),
      h("div", { class: "box" }, h("h4", null, "Add by link"), h("p", null, "A CivitAI page, a Hugging Face file or a direct link to a .safetensors file"),
        h("div", { class: "inline" }, linkIn, addBtn),
        loraJob ? h("div", { class: "upl" }, h("div", { class: "r" }, h("div", null, h("span", null, loraJob.items[0] ? loraJob.items[0].label : "LoRA"), h("span", { class: "muted" }, loraJob.state === "running" ? Math.round(loraJob.pct) + "%" : loraJob.state === "done" ? "Added" : (loraJob.items[0] && loraJob.items[0].msg) || loraJob.state)),
          h("div", { class: "bar sm" }, h("i", { style: `width:${loraJob.pct}%` })))) : null,
        h("div", { class: "or" }, "or"), up, fileIn,
        h("div", { class: "upl", id: "uploads" }, S.uploads.map(uploadRow)),
        h("details", { class: "acc", style: "background:var(--bg);margin-top:16px" }, h("summary", null, h("span", null, "CivitAI token · for 18+ LoRAs"), h("span", { html: I.chev })),
          h("div", { class: "acc-body" }, h("div", { class: "inline" }, tokenIn, h("button", { class: "btn", onclick: async () => { const v = tokenIn.value.trim(); if (!v) return; await api("/api/settings", { body: { civitai_token: v } }); toast("Token saved"); await loadOverview(); render(); } }, "Save"))))),
      h("details", { class: "acc" }, h("summary", null, h("span", null, "Upload help"), h("span", { html: I.chev })),
        h("div", { class: "acc-body" },
          h("p", { style: "margin:0 0 8px" }, "Big files are sent in 32 MB pieces so they get through the RunPod proxy, and an interrupted upload resumes where it stopped."),
          h("p", { style: "margin:0" }, "You can also drop files straight into ", h("code", null, "/workspace/ComfyUI/models/loras"), " from Jupyter or ", h("code", null, "runpodctl send"), "."))),
    ),
    h("div", null, h("h2", null, "Library"),
      !lib ? h("div", { class: "empty" }, "Loading...") :
        !lib.length ? h("div", { class: "empty" }, h("h3", null, "No LoRAs yet"), "Paste a link or upload a .safetensors file.") :
          h("div", null, lib.map(loraRow)),
      h("div", { class: "foot-note" }, "LoRAs live in ", h("code", null, "ComfyUI/models/loras"), " on your volume, next to the other models."),
    ));
}
function loraRow(l) {
  return h("div", { class: "lib-row" }, h("div", { class: "nm", title: l.name }, l.name),
    l.partial ? h("span", { class: "badge" }, "incomplete") : null,
    l.managed ? h("span", { class: "badge" }, "workflow") : null,
    h("span", { class: "sz" }, fmtBytes(l.size)),
    l.managed ? null : h("button", { class: "icon-btn", style: "width:34px;height:34px", "aria-label": "Delete " + l.name, title: "Delete",
      onclick: async () => { if (!confirm(`Delete ${l.name}?`)) return; try { await api("/api/loras/" + encodeURIComponent(l.name), { method: "DELETE" }); await loadLoras(); } catch (e) { toast(e.message, true); } }, html: I.trash }));
}
function uploadRow(u) {
  return h("div", { class: "r" }, h("div", null, h("span", null, u.name), h("span", { class: u.error ? "" : "muted", style: u.error ? "color:var(--err)" : "" }, u.error || (u.done ? "Done" : Math.round((100 * u.sent) / u.total) + "%"))),
    u.error ? null : h("div", { class: "bar sm" }, h("i", { style: `width:${(100 * u.sent) / u.total}%` })));
}
async function loadLoras() {
  try { S.loraList = (await api("/api/loras")).items; } catch (e) { S.loraList = []; }
  if (S.route === "loras") render();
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
    if (!f.name.toLowerCase().endsWith(".safetensors")) { toast(`${f.name}: only .safetensors files`, true); continue; }
    const u = { name: f.name, total: f.size, sent: 0, done: false, error: null };
    S.uploads.push(u); render();
    try {
      let offset = 0, tries = 0;
      while (offset < f.size) {
        const end = Math.min(offset + CHUNK, f.size);
        const url = `/api/loras/chunk?name=${encodeURIComponent(f.name)}&offset=${offset}&total=${f.size}`;
        const base = offset;
        const res = await postChunk(url, f.slice(offset, end), (loaded) => { u.sent = base + loaded; refreshUploads(); });
        if (res.status === 409 && res.json && typeof res.json.have === "number" && tries++ < 5) { offset = res.json.have; u.sent = offset; continue; }
        if (res.status !== 200) throw new Error((res.json && res.json.error) || `Upload failed (${res.status})`);
        offset = end; u.sent = offset; tries = 0; refreshUploads();
      }
      u.done = true; toast(`${f.name} uploaded`);
    } catch (e) { u.error = e.message; toast(e.message, true); }
    await loadLoras();
  }
  setTimeout(() => { S.uploads = S.uploads.filter((u) => !u.done); if (S.route === "loras") render(); }, 4000);
}
function refreshUploads() {
  const el = $("#uploads");
  if (el) el.replaceChildren(...S.uploads.map(uploadRow));
}

// -------------------------------------------------------------------- menu
function openMenu() {
  const ov = S.ov;
  const theme = (() => { try { return localStorage.getItem("theme") || "system"; } catch (e) { return "system"; } })();
  const setTheme = (t) => {
    try { t === "system" ? localStorage.removeItem("theme") : localStorage.setItem("theme", t); } catch (e) { /* ignore */ }
    if (t === "system") delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t;
    openMenu();
  };
  const seg = h("div", { class: "seg" }, ["system", "light", "dark"].map((t) => h("button", { class: theme === t ? "on" : "", onclick: () => setTheme(t) }, t[0].toUpperCase() + t.slice(1))));
  const tokenRow = (label, key, ph, hint) => {
    const set = ov.settings[key];
    const inp = h("input", { class: "field", type: "password", placeholder: set ? "Saved. Paste a new one to replace" : ph });
    return h("div", { class: "mstack" }, h("div", { class: "lbl" }, label, h("span", null, hint)),
      h("div", { class: "inline" }, inp,
        h("button", { class: "btn", onclick: async () => { const v = inp.value.trim(); if (!v) return; await api("/api/settings", { body: { [key]: v } }); toast(label + " saved"); await loadOverview(); openMenu(); } }, "Save"),
        set ? h("button", { class: "btn", title: "Remove", onclick: async () => { await api("/api/settings", { body: { [key]: "" } }); await loadOverview(); openMenu(); } }, "Clear") : null));
  };
  const c = ov.comfy;
  const comfyAct = (action) => async () => { try { await api("/api/comfy", { body: { action } }); toast("ComfyUI: " + action); setTimeout(async () => { await loadOverview(); render(); }, 2500); } catch (e) { toast(e.message, true); } };
  const body = h("div", null,
    h("div", { class: "mrow" }, h("b", null, "Appearance"), seg),
    tokenRow("Hugging Face token", "hf_token", "hf_...", "gated models"),
    tokenRow("CivitAI token", "civitai_token", "CivitAI API key", "18+ LoRAs"),
    tokenRow("GitHub token", "github_token", "ghp_...", "private node repos"),
    h("div", { class: "mrow" }, h("div", null, h("b", null, "ComfyUI"), h("div", { class: "sub muted", style: "font-size:12.5px;margin-top:2px" },
      !c.installed ? "Not installed yet" : c.running ? `Running · v${c.version || "?"} · port ${c.port}` : c.starting ? "Starting..." : "Stopped")),
      h("div", { style: "display:flex;gap:8px" },
        c.installed && !c.running && !c.starting ? h("button", { class: "btn sm", onclick: comfyAct("start") }, "Start") : null,
        c.running ? h("button", { class: "btn sm", onclick: comfyAct("restart") }, "Restart") : null,
        c.running ? h("button", { class: "btn sm", onclick: comfyAct("stop") }, "Stop") : null,
        c.installed ? h("button", { class: "btn sm", onclick: showComfyLog }, "Log") : null)),
    h("div", { class: "mfoot" }, h("span", null, ov.gpu.present ? `${ov.gpu.name} · ${ov.gpu.vram_gb} GB` : "No GPU detected"),
      h("span", null, `disk ${fmtBytes(ov.disk.free)} free of ${fmtBytes(ov.disk.total)} · v${ov.version}`)));
  const scrim = h("div", { class: "scrim", onmousedown: (e) => { if (e.target === scrim) closeSheet(); } },
    h("section", { class: "sheet narrow" }, h("div", { class: "sheet-head" }, h("h2", null, "Studio ", h("span", { class: "serif" }, "menu")),
      h("button", { class: "icon-btn", onclick: closeSheet, "aria-label": "Close", html: I.x })), h("div", { class: "sheet-body", style: "padding-bottom:22px" }, body)));
  S.sheet = { mode: "menu" };
  mountSheet(scrim);
}
async function showComfyLog() {
  const txt = await (await fetch("/api/comfy/log?tail=300")).text();
  const scrim = h("div", { class: "scrim", onmousedown: (e) => { if (e.target === scrim) closeSheet(); } },
    h("section", { class: "sheet" }, h("div", { class: "sheet-head" }, h("h2", null, "ComfyUI ", h("span", { class: "serif" }, "log")),
      h("button", { class: "icon-btn", onclick: closeSheet, html: I.x })), h("div", { class: "sheet-body", style: "padding-bottom:24px" }, h("pre", { class: "logbox", style: "max-height:60vh" }, txt || "(empty)"))));
  mountSheet(scrim);
}

// ----------------------------------------------------------------- routing
function route() {
  const r = (location.hash.replace(/^#\/?/, "") || "create").split("/")[0];
  S.route = ["create", "gallery", "loras"].includes(r) ? r : "create";
  if (S.route === "gallery") loadGallery();
  if (S.route === "loras") loadLoras();
  render();
}
window.addEventListener("hashchange", route);
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && S.sheet && !(S.sheet.mode === "progress" && S.job && S.job.state === "running")) closeSheet(); });

// remember the plan target so "Back to plan" works after a run
const _openPlan = openPlan;
openPlan = async function (w, p, e) { S.lastPlan = { wf: w, profile: p, everything: e }; return _openPlan(w, p, e); };

(async function init() {
  route();
  await loadOverview();
  render();
  if (S.ov && S.ov.job) { S.job = null; pollJob(); }
  setInterval(async () => {
    if (document.hidden || (S.sheet && S.sheet.mode !== "menu")) return;
    const before = JSON.stringify(S.ov && [S.ov.comfy, S.ov.disk.free > 0]);
    await loadOverview();
    if (JSON.stringify(S.ov && [S.ov.comfy, S.ov.disk.free > 0]) !== before && !S.sheet) render();
  }, 6000);
})();
