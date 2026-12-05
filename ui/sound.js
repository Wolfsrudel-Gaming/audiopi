/* Soundpi – Klang-Seite (/sound). Reines JS ohne Build-Schritt.
 * Fünf Reiter: Klang, Lautsprecher, Einmessen, Eingang, Räume. Zustand kommt über /ws
 * (state, measure) und GET /api/state; Einstellungen über /api/dsp, /api/measure, /api/multiroom.
 * Fehlende Backends (404) zeigen einen ruhigen Hinweis statt Fehlermeldungen. */
"use strict";

const ICONS = {
  back: "M20 11H7.83l5.59-5.59L12 4l-8 8 8 8 1.41-1.41L7.83 13H20v-2z",
  close: "M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z",
  play: "M8 5v14l11-7z",
  stop: "M6 6h12v12H6z",
  check: "M9 16.17L4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41z",
  trash: "M6 19a2 2 0 002 2h8a2 2 0 002-2V7H6v12zM19 4h-3.5l-1-1h-5l-1 1H5v2h14V4z",
  save: "M17 3H5a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2V7l-4-4zm-5 16a3 3 0 110-6 3 3 0 010 6zm3-10H5V5h10v4z",
  down: "M7 10l5 5 5-5z",
  file: "M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8l-6-6zm-1 7V3.5L18.5 9H13z",
  tune: "M3 17v2h6v-2H3zM3 5v2h10V5H3zm10 16v-2h8v-2h-8v-2h-2v6h2zM7 9v2H3v2h4v2h2V9H7zm14 4v-2H11v2h10zm-6-4h2V7h4V5h-4V3h-2v6z",
  speaker: "M17 2H7a2 2 0 00-2 2v16a2 2 0 002 2h10a2 2 0 002-2V4a2 2 0 00-2-2zm-5 2a2 2 0 110 4 2 2 0 010-4zm0 16a5 5 0 110-10 5 5 0 010 10zm0-8a3 3 0 100 6 3 3 0 000-6z",
  mic: "M12 14a3 3 0 003-3V5a3 3 0 00-6 0v6a3 3 0 003 3zm5-3a5 5 0 01-10 0H5a7 7 0 006 6.92V21h2v-3.08A7 7 0 0019 11h-2z",
  input: "M15 7v4H5v2h10v4l5-5-5-5zM4 5h8V3H4a2 2 0 00-2 2v14a2 2 0 002 2h8v-2H4V5z",
  rooms: "M12 3L2 12h3v8h6v-6h2v6h6v-8h3L12 3z",
  vol: "M3 9v6h4l5 5V4L7 9H3zm13.5 3A4.5 4.5 0 0014 8v8a4.5 4.5 0 002.5-4z",
  voloff: "M16.5 12A4.5 4.5 0 0014 8v2.18l2.45 2.45a4.2 4.2 0 00.05-.63zM4.27 3L3 4.27 7.73 9H3v6h4l5 5v-6.73l4.25 4.25c-.67.52-1.42.93-2.25 1.18v2.06a9 9 0 003.69-1.81L19.73 21 21 19.73l-9-9L4.27 3zM12 4L9.91 6.09 12 8.18V4z",
  edit: "M3 17.25V21h3.75L17.81 9.94l-3.75-3.75L3 17.25zM20.71 7.04a1 1 0 000-1.41l-2.34-2.34a1 1 0 00-1.41 0l-1.83 1.83 3.75 3.75 1.83-1.83z",
};

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
function icon(name) {
  return `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${ICONS[name] || ""}"/></svg>`;
}
function renderIcons(root = document) {
  $$("i[data-icon]", root).forEach((el) => { el.outerHTML = icon(el.dataset.icon); });
}
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function setText(el, text) { if (el && el.textContent !== text) el.textContent = text; }
function setHtml(el, html) { if (el && el.dataset.html !== html) { el.dataset.html = html; el.innerHTML = html; } }
const num = (v, d = 0) => (typeof v === "number" && Number.isFinite(v) ? v : d);
const fmt = (v, digits = 1, unit = "") => {
  const n = num(v);
  const s = (Math.abs(n) < 1e-9 ? 0 : n).toFixed(digits).replace(".", ",");
  return `${n > 0 && unit === " dB" ? "+" : ""}${s}${unit}`;
};
const signed = (v, d = 1) => (num(v) > 0.001 ? "+" : "") + fmt(v, d);
const fmtHz = (f) => (f >= 1000 ? `${(f / 1000).toFixed(f % 1000 ? 1 : 0).replace(".", ",")} kHz` : `${Math.round(f)} Hz`);
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const roundStep = (v, step) => (step ? Math.round(v / step) * step : v);

/* --- API, Meldungen ------------------------------------------------------------------- */
class ApiError extends Error { constructor(msg, status, body) { super(msg); this.status = status; this.body = body; } }
async function api(path, data, method) {
  const opts = { method: method || (data === undefined ? "GET" : "POST"), headers: {} };
  if (data !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(data); }
  const res = await fetch(path, opts);
  let body = null;
  try { body = await res.json(); } catch (e) { /* keine JSON-Antwort */ }
  if (!res.ok) {
    const msg = (body && (body.error || body.message)) || (res.status === 404 ? "Nicht verfügbar" : res.statusText || "Fehler");
    throw new ApiError(msg, res.status, body);
  }
  return body || {};
}
/* GET, der bei 404 (Backend fehlt) still null liefert */
async function tryGet(path) {
  try { return await api(path); } catch (e) { if (e.status === 404) return null; throw e; }
}
let toastTimer;
function toast(msg) {
  const t = $("#toast");
  t.textContent = msg; t.classList.remove("hidden");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.add("hidden"), 2800);
}
const safe = (fn) => async (...a) => { try { return await fn(...a); } catch (e) { toast(e.message || "Fehler"); } };

function confirmDialog(text, yes = "Ja", bodyHtml = "", no = "Abbrechen") {
  return new Promise((resolve) => {
    const d = $("#confirm");
    $("#confirm-text").textContent = text;
    $("#confirm-yes").textContent = yes;
    $("#confirm-no").textContent = no;
    $("#confirm-no").classList.toggle("hidden", no === null);
    const body = $("#confirm-body");
    body.classList.toggle("hidden", !bodyHtml);
    body.innerHTML = bodyHtml || "";
    d.classList.remove("hidden");
    const done = (v) => { d.classList.add("hidden"); resolve(v); };
    $("#confirm-yes").onclick = () => done(true);
    $("#confirm-no").onclick = () => done(false);
  });
}
const infoDialog = (text, bodyHtml = "") => confirmDialog(text, "OK", bodyHtml, null);

/* Auswahl aus einer Liste großer Tasten -> Promise(value | null) */
function pick({ title, options, value }) {
  return new Promise((resolve) => {
    const sheet = $("#picker");
    $("#picker-title").textContent = title || "";
    const box = $("#picker-options");
    box.innerHTML = options.length
      ? options.map((o, i) => `<button data-i="${i}" class="${o.value === value ? "active" : ""}"><span>${esc(o.label)}</span>${o.sub ? `<small>${esc(o.sub)}</small>` : ""}</button>`).join("")
      : `<button class="empty" disabled><span>Keine Auswahl vorhanden</span></button>`;
    sheet.classList.remove("hidden");
    const done = (v) => { sheet.classList.add("hidden"); resolve(v); };
    box.onclick = (e) => { const b = e.target.closest("button[data-i]"); if (b) done(options[Number(b.dataset.i)].value); };
    $("#picker-cancel").onclick = () => done(null);
  });
}
async function askNumber(title, value, lo, hi, step) {
  const t = await window.osk.open({ title: `${title} (${fmt(lo, 0)} … ${fmt(hi, 0)})`, value: String(value).replace(".", ","), layout: "num" });
  if (t === null) return null;
  const v = parseFloat(String(t).replace(",", "."));
  if (!Number.isFinite(v)) { toast("Keine Zahl"); return null; }
  return roundStep(clamp(v, lo, hi), step);
}

/* --- Bedienelemente ------------------------------------------------------------------- */
/* Stepper: −, Wert (Tipp = Tastatur), + */
function stepper(el, cfg) {
  const { value, min, max, step, onChange, format, title, keyboard = true } = cfg;
  const f = format || ((v) => fmt(v, step < 1 ? 1 : 0));
  setHtml(el, `<button data-d="-1" aria-label="weniger">−</button><button class="val" ${keyboard ? "" : "disabled"}>${esc(f(value))}</button><button data-d="1" aria-label="mehr">+</button>`);
  el.onclick = safe(async (e) => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.d) { await onChange(roundStep(clamp(value + Number(b.dataset.d) * step, min, max), step)); return; }
    const v = await askNumber(title || "Wert", value, min, max, step);
    if (v !== null) await onChange(v);
  });
}
function toggle(el, on, onChange) {
  el.classList.toggle("on", !!on);
  el.onclick = safe(() => onChange(!on));
}
function setPick(el, label, sub) {
  setHtml($("span", el), esc(label || "–") + (sub ? ` <small class="muted">${esc(sub)}</small>` : ""));
}

/* Senkrechter Touch-Schieberegler (Equalizer) */
function vslider(el, cfg) {
  const { min, max, step, onInput, onChange } = cfg;
  let value = cfg.value;
  if (!el.dataset.ready) {
    el.dataset.ready = "1";
    el.innerHTML = `<div class="track"></div><div class="zero"></div><div class="thumb"></div>`;
    let drag = false;
    const calc = (y) => {
      const r = el.getBoundingClientRect();
      const t = clamp((y - r.top - 12) / (r.height - 24), 0, 1);
      return roundStep(max - t * (max - min), step);
    };
    el.onpointerdown = (e) => { drag = true; el.classList.add("drag"); el.setPointerCapture(e.pointerId); el._set(calc(e.clientY), false); };
    el.onpointermove = (e) => { if (drag) el._set(calc(e.clientY), false); };
    el.onpointerup = el.onpointercancel = (e) => { if (!drag) return; drag = false; el.classList.remove("drag"); el._set(calc(e.clientY), true); };
  }
  const paint = () => { const h = el.clientHeight || 170; $(".thumb", el).style.top = `${12 + (1 - (value - min) / (max - min)) * (h - 24)}px`; };
  el._set = (v, final) => { value = v; paint(); if (final) onChange(v); else onInput(v); };
  el._paint = (v) => { value = v; paint(); };
  paint();
}
/* Waagerechter Schieberegler (Lautstärke der Räume) */
function hslider(el, cfg) {
  const { min, max, step, onInput, onChange } = cfg;
  let value = cfg.value;
  if (!el.dataset.ready) {
    el.dataset.ready = "1";
    el.innerHTML = `<div class="track"><div class="fill"></div></div><div class="thumb"></div>`;
    let drag = false;
    const calc = (x) => {
      const r = el.getBoundingClientRect();
      return roundStep(min + clamp((x - r.left - 22) / (r.width - 44), 0, 1) * (max - min), step);
    };
    el.onpointerdown = (e) => { drag = true; el.classList.add("drag"); el.setPointerCapture(e.pointerId); el._set(calc(e.clientX), false); };
    el.onpointermove = (e) => { if (drag) el._set(calc(e.clientX), false); };
    el.onpointerup = el.onpointercancel = (e) => { if (!drag) return; drag = false; el.classList.remove("drag"); el._set(calc(e.clientX), true); };
  }
  const paint = () => {
    const p = (value - min) / (max - min);
    $(".fill", el).style.width = `${p * 100}%`;
    $(".thumb", el).style.left = `calc(22px + ${p} * (100% - 44px))`;
  };
  el._set = (v, final) => { value = v; paint(); if (final) onChange(v); else onInput(v); };
  el._paint = (v) => { if (!el.classList.contains("drag")) { value = v; paint(); } };
  paint();
}
/* Höchstens alle `ms` einen Aufruf durchlassen, der letzte kommt immer */
function throttle(fn, ms) {
  let t = null, last = 0, pending = null;
  return (...a) => {
    pending = a;
    const run = () => { last = Date.now(); t = null; const p = pending; pending = null; fn(...p); };
    if (Date.now() - last >= ms && !t) run(); else if (!t) t = setTimeout(run, ms - (Date.now() - last));
  };
}

/* --- Kurven (Canvas) -------------------------------------------------------------------- */
function cssVar(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
const F_LO = 20, F_HI = 20000;
function drawCurves(canvas, series, opts = {}) {
  const w = canvas.clientWidth, h = canvas.clientHeight;
  if (!w || !h) return;
  const dpr = window.devicePixelRatio || 1;
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr); }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  const pad = { l: 38, r: 10, t: 10, b: 22 };
  const pw = w - pad.l - pad.r, ph = h - pad.t - pad.b;
  const lx = (f) => pad.l + (Math.log10(clamp(f, F_LO, F_HI)) - Math.log10(F_LO)) / (Math.log10(F_HI) - Math.log10(F_LO)) * pw;
  // Y-Bereich: aus den Daten, mindestens ±6 dB, auf 3 dB gerundet
  let lo = -6, hi = 6;
  const all = series.flatMap((s) => (s.values || []).filter((v) => Number.isFinite(v)));
  if (opts.relative === false && all.length) {
    lo = Math.min(...all); hi = Math.max(...all);
    const mid = (lo + hi) / 2, half = Math.max(6, (hi - lo) / 2 + 2);
    lo = mid - half; hi = mid + half;
  } else if (all.length) {
    lo = Math.min(-6, Math.floor(Math.min(...all) / 3) * 3 - 1);
    hi = Math.max(6, Math.ceil(Math.max(...all) / 3) * 3 + 1);
  }
  const ly = (v) => pad.t + (1 - (v - lo) / (hi - lo)) * ph;
  ctx.font = "11px Inter, system-ui, sans-serif";
  ctx.fillStyle = cssVar("--muted"); ctx.strokeStyle = cssVar("--grid"); ctx.lineWidth = 1;
  [20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000].forEach((f) => {
    const x = lx(f);
    ctx.beginPath(); ctx.moveTo(x, pad.t); ctx.lineTo(x, pad.t + ph); ctx.stroke();
    ctx.textAlign = f === 20 ? "left" : f === 20000 ? "right" : "center";
    ctx.fillText(f >= 1000 ? `${f / 1000}k` : String(f), x, h - 7);
  });
  const stepY = (hi - lo) > 40 ? 12 : (hi - lo) > 20 ? 6 : 3;
  for (let v = Math.ceil(lo / stepY) * stepY; v <= hi; v += stepY) {
    const y = ly(v);
    ctx.strokeStyle = v === 0 ? cssVar("--line") : cssVar("--grid");
    ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke();
    ctx.textAlign = "right"; ctx.fillText(`${v > 0 ? "+" : ""}${v}`, pad.l - 5, y + 4);
  }
  series.forEach((s) => {
    const fr = s.freqs || [], va = s.values || [];
    if (!fr.length || fr.length !== va.length) return;
    ctx.beginPath(); ctx.lineWidth = s.width || 2.2; ctx.strokeStyle = s.color; ctx.globalAlpha = s.alpha ?? 1;
    ctx.setLineDash(s.dash || []);
    let started = false;
    for (let i = 0; i < fr.length; i++) {
      if (!Number.isFinite(va[i]) || fr[i] < F_LO || fr[i] > F_HI) continue;
      const x = lx(fr[i]), y = clamp(ly(va[i]), pad.t - 2, pad.t + ph + 2);
      if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y);
    }
    ctx.stroke(); ctx.setLineDash([]); ctx.globalAlpha = 1;
  });
  if (opts.note) { ctx.fillStyle = cssVar("--muted"); ctx.textAlign = "left"; ctx.fillText(opts.note, pad.l + 6, pad.t + 14); }
}

/* --- Zustand --------------------------------------------------------------------------- */
let S = null;               // /api/state bzw. WebSocket
let D = null;               // GET /api/dsp (settings, presets, limits, bands, response, hw?, outputs?, layouts?)
let dspMissing = false;     // 404: Klangprozessor aus
let DEV = null;             // GET /api/dsp/devices
let SYS = null;             // GET /api/dsp/systems
let M = null;               // GET /api/measure
let MR = null;              // GET /api/multiroom
let clockOffset = 0;
let tab = "sound";
let mstep = "mic";

const dspState = () => (S && S.dsp) || null;
const settings = () => (D && D.settings) || {};
const limits = () => (D && D.limits) || {};
const HW = () => (D && D.hw && typeof D.hw === "object" ? D.hw : null);
const layoutNow = () => (HW() && HW().layout) || (D && D.layout) || (dspState() && dspState().layout) || "stereo";

const LAYOUT_LABELS = {
  stereo: "Stereo", stereo_sub: "Stereo + Subwoofer", front_rear: "Vorn + hinten", front_rear_sub: "Vorn + hinten + Subwoofer",
  two_way: "2-Wege aktiv", two_way_sub: "2-Wege aktiv + Subwoofer", three_way: "3-Wege aktiv",
};
const OUT_LABEL = {
  fl: ["Vorn links", "left", "full", "front"], fr: ["Vorn rechts", "right", "full", "front"],
  rl: ["Hinten links", "left", "full", "rear"], rr: ["Hinten rechts", "right", "full", "rear"],
  wl: ["Tieftöner links", "left", "woofer", "front"], wr: ["Tieftöner rechts", "right", "woofer", "front"],
  ml: ["Mitteltöner links", "left", "mid", "front"], mr: ["Mitteltöner rechts", "right", "mid", "front"],
  tl: ["Hochtöner links", "left", "tweeter", "front"], tr: ["Hochtöner rechts", "right", "tweeter", "front"],
  sub1: ["Subwoofer 1", "both", "sub", "front"], sub2: ["Subwoofer 2", "both", "sub", "front"],
};
const LAYOUT_KEYS = {
  stereo: ["fl", "fr"], stereo_sub: ["fl", "fr", "sub1", "sub2"], front_sub: ["fl", "fr", "sub1", "sub2"],
  front_rear: ["fl", "fr", "rl", "rr"], front_rear_sub: ["fl", "fr", "rl", "rr", "sub1", "sub2"],
  two_way: ["wl", "wr", "tl", "tr"], two_way_sub: ["wl", "wr", "tl", "tr", "sub1", "sub2"],
  three_way: ["wl", "wr", "ml", "mr", "tl", "tr"],
};
/* Logische Ausgänge: vom Server (outputs) oder aus dem Layout abgeleitet */
function outputs() {
  if (D && Array.isArray(D.outputs) && D.outputs.length) return D.outputs;
  if (M && Array.isArray(M.outputs) && M.outputs.length) return M.outputs;
  return (LAYOUT_KEYS[layoutNow()] || LAYOUT_KEYS.stereo).map((key, index) => {
    const [label, side, way, zone] = OUT_LABEL[key];
    return { index, key, label, side, way, zone };
  });
}
const outLabel = (key) => (outputs().find((o) => o.key === key) || {}).label || (OUT_LABEL[key] || [key])[0];
function layoutList() {
  if (D && Array.isArray(D.layouts) && D.layouts.length) return D.layouts.map((l) => (typeof l === "string" ? { name: l, label: LAYOUT_LABELS[l] || l } : l));
  const names = (limits().hw && limits().hw.layouts) || Object.keys(LAYOUT_LABELS);
  return names.map((n) => ({ name: n, label: LAYOUT_LABELS[n] || n }));
}

function connect() {
  let ws;
  try { ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`); } catch (e) { setTimeout(connect, 3000); return; }
  ws.onmessage = (ev) => {
    let msg;
    try { msg = JSON.parse(ev.data); } catch (e) { return; }
    if (!msg) return;
    if (msg.type === "state") applyState(msg);
    else if (msg.type === "measure") { if (M) { M.step = msg.step || ""; if (typeof msg.busy === "boolean") M.busy = msg.busy; } renderMeasureProgress(); }
  };
  ws.onclose = () => setTimeout(connect, 1500);
  ws.onerror = () => { try { ws.close(); } catch (e) { /* schon zu */ } };
}
function applyState(st) {
  if (st.kids && st.kids.enabled) { location.replace("/kids"); return; }
  const wasDriving = S ? !!(S.car && S.car.driving) : null;
  S = st;
  if (typeof st.server_time === "number") clockOffset = st.server_time - Date.now() / 1000;
  // Fahrsperre greift gerade: zurück zur Fahr-Ansicht (dort ist die Seite ohnehin umgeleitet)
  if (wasDriving === false && st.car && st.car.driving) { if (window.osk) window.osk.close(); location.replace("/car"); return; }
  if (st.measure && M) { M.busy = !!st.measure.busy; M.step = st.measure.step || ""; }
  if (st.multiroom) MR = st.multiroom;
  renderTheme(); renderClock(); renderChips(); renderSignals(); renderMeasureProgress(); renderLatency();
  if (tab === "rooms") renderRooms();
}
function renderTheme() {
  const c = (S && S.car) || {};
  const t = c.theme_now === "day" || c.theme_now === "night" ? c.theme_now
    : c.theme === "day" || c.theme === "night" ? c.theme
      : typeof c.night === "boolean" ? (c.night ? "night" : "day") : "night";
  if (document.documentElement.dataset.theme !== t) { document.documentElement.dataset.theme = t; drawAll(); }
}
function renderClock() {
  const d = new Date(Date.now() + clockOffset * 1000);
  setText($("#clock"), `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`);
}

/* --- Reiter ---------------------------------------------------------------------------- */
function showTab(name) {
  tab = name;
  $$("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  $$(".pane").forEach((p) => p.classList.toggle("active", p.dataset.pane === name));
  if (name === "sound") renderSound();
  if (name === "speakers") { renderSpeakers(); if (!DEV && !dspMissing) loadDevices(); if (!SYS && !dspMissing) loadSystems(); }
  if (name === "measure") { if (!M) loadMeasure(); else renderMeasure(); }
  if (name === "input") { renderInput(); if (!DEV && !dspMissing) loadDevices(); }
  if (name === "rooms") { if (!MR) loadMultiroom(); else renderRooms(); }
}

/* --- DSP laden / ändern --------------------------------------------------------------- */
async function loadDsp() {
  try {
    D = await api("/api/dsp"); dspMissing = false;
  } catch (e) {
    if (e.status === 404) { dspMissing = true; D = null; } else toast(e.message);
  }
  renderSound(); renderSpeakers(); renderInput();
}
function takeResult(r) {
  if (!r || !D) return;
  if (r.settings) D.settings = r.settings;
  if (r.response) D.response = r.response;
  if (r.presets) D.presets = r.presets;
  if (r.hw) D.hw = r.hw;
  if (r.outputs) D.outputs = r.outputs;
  if (r.layout) D.layout = r.layout;
}
async function dspPost(partial) { takeResult(await api("/api/dsp", partial)); renderSound(); renderSpeakers(); }
const dspPostLive = throttle((partial) => api("/api/dsp", partial).then((r) => { takeResult(r); drawResponse(); }).catch(() => {}), 180);
async function hwPost(partial) {
  const r = await api("/api/dsp/hw", partial);
  takeResult(r);
  if (!r.hw && r.settings && r.settings.hw) D.hw = { ...D.hw, ...r.settings.hw };
  renderSpeakers(); renderInput();
}

/* ===== 1 Klang ========================================================================= */
const dragging = new Set();
function renderSound() {
  const pane = $('[data-pane="sound"]');
  if (dspMissing || !D) {
    setHtml(pane, `<div class="unavailable" style="grid-column: 1 / -1">${icon("tune")}<b>Klangprozessor nicht verfügbar</b><span>Der Klangprozessor ist ausgeschaltet oder antwortet nicht. Einschalten in der Konfiguration: [dsp] enabled = true.</span></div>`);
    return;
  }
  if (!$("#eq")) return;   // Seite wurde oben ersetzt – passiert nur, wenn der DSP erst später kommt
  const s = settings(), L = limits();
  const bands = D.bands || [31.5, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000];
  const eqL = L.eq || { min: -12, max: 12, step: 0.5 };
  const eqBox = $("#eq");
  if (!eqBox.children.length) {
    eqBox.innerHTML = bands.map((f, i) => `<div class="band" data-i="${i}"><button class="v">0</button><div class="vslider"></div><div class="f">${esc(fmtHz(f))}</div></div>`).join("");
    $$(".band", eqBox).forEach((band) => {
      const i = Number(band.dataset.i);
      const setVal = (v) => { const el = $(".v", band); el.textContent = signed(v); el.classList.toggle("nz", Math.abs(v) > 0.01); };
      vslider($(".vslider", band), {
        min: eqL.min, max: eqL.max, step: eqL.step, value: 0,
        onInput: (v) => { dragging.add(i); setVal(v); const eq = [...(settings().eq || [])]; eq[i] = v; D.settings.eq = eq; dspPostLive({ eq }); },
        onChange: safe(async (v) => { dragging.delete(i); setVal(v); const eq = [...(settings().eq || [])]; eq[i] = v; await dspPost({ eq }); }),
      });
      $(".v", band).onclick = safe(async () => { const eq = [...(settings().eq || [])]; eq[i] = 0; await dspPost({ eq }); });
    });
  }
  (s.eq || []).forEach((v, i) => {
    if (dragging.has(i)) return;
    const band = eqBox.children[i]; if (!band) return;
    const el = $(".v", band); setText(el, signed(v)); el.classList.toggle("nz", Math.abs(v) > 0.01);
    $(".vslider", band)._paint(v);
  });
  const presets = D.presets || [];
  const cur = presets.find((p) => p.name === s.preset);
  setText($("#eq-preset-note"), cur ? `Preset „${cur.label || cur.name}“` : s.preset === "" ? "von Hand verändert" : "");
  setHtml($("#presets"), presets.length
    ? presets.map((p) => `<button data-name="${esc(p.name)}" class="${p.name === s.preset ? "active" : ""} ${p.builtin ? "" : "user"}">${esc(p.label || p.name)}</button>`).join("")
    : `<p class="note">Keine Presets.</p>`);
  $("#preset-delete").disabled = !cur || cur.builtin !== false;
  // Loudness / Hochpass / Balance
  toggle($("#loudness"), s.loudness && s.loudness.enabled, (on) => dspPost({ loudness: { enabled: on } }));
  toggle($("#highpass"), s.highpass && s.highpass.enabled, (on) => dspPost({ highpass: { enabled: on } }));
  const hpL = (L.highpass && L.highpass.freq) || { min: 40, max: 250, step: 5 };
  stepper($("#hp-step"), { value: num(s.highpass && s.highpass.freq, 110), ...hpL, title: "Hochpass (Hz)", format: (v) => fmtHz(v), onChange: (v) => dspPost({ highpass: { freq: v } }) });
  const balL = L.balance || { min: -10, max: 10, step: 1 };
  stepper($("#bal-step"), { value: num(s.balance), ...balL, title: "Balance", keyboard: false,
    format: (v) => (v === 0 ? "Mitte" : v < 0 ? `L ${Math.abs(v)}` : `R ${v}`), onChange: (v) => dspPost({ balance: v }) });
  renderChips(); renderSignals(); drawResponse();
}
function renderChips() {
  const box = $("#dsp-chips"); if (!box) return;
  const d = dspState() || (D && D.status) || {};
  const chips = [];
  if (d.available === false) chips.push(`<span class="chip bad"><i></i>Prozessor offline</span>`);
  // Tipp auf eine Warnung setzt die Zähler zurück (Nachfrage im Dialog)
  if (num(d.clipped) > 0) chips.push(`<button class="chip bad" data-clip><i></i>Übersteuert: ${num(d.clipped)}</button>`);
  if (num(d.limited) > 0) chips.push(`<button class="chip warn" data-clip><i></i>Pegel an der Grenze: ${num(d.limited)}×</button>`);
  if (!chips.length) chips.push(`<span class="chip ok"><i></i>Pegel in Ordnung</span>`);
  if (typeof d.headroom_db === "number") chips.push(`<span class="chip">Reserve ${fmt(d.headroom_db, 1, " dB")}</span>`);
  setHtml(box, chips.join(""));
  box.onclick = safe(async (e) => {
    if (!e.target.closest("[data-clip]")) return;
    if (!(await confirmDialog("Zähler für Übersteuerung und Pegelgrenze zurücksetzen?", "Zurücksetzen"))) return;
    await api("/api/dsp/clip/reset", {}); if (S && S.dsp) { S.dsp.clipped = 0; S.dsp.limited = 0; } renderChips();
  });
}
function renderSignals() {
  const box = $("#signals"); if (!box) return;
  const d = dspState() || {};
  const active = d.test || null;
  $$("button", box).forEach((b) => b.classList.toggle("on", !!active && b.dataset.signal === active));
}
function drawResponse() {
  const c = $("#curve"); if (!c || !D || !D.response) return;
  const r = D.response;
  drawCurves(c, [
    { freqs: r.freqs, values: r.left, color: cssVar("--curve-l") },
    { freqs: r.freqs, values: r.right, color: cssVar("--curve-r"), dash: [6, 4] },
  ]);
}
function drawAll() { drawResponse(); drawMeasureCurve(); }

function bindSound() {
  $("#presets").onclick = safe(async (e) => {
    const b = e.target.closest("button[data-name]"); if (!b) return;
    takeResult(await api("/api/dsp/preset", { name: b.dataset.name })); renderSound();
  });
  $("#preset-save").onclick = safe(async () => {
    const name = await window.osk.open({ title: "Name des Presets", value: "" });
    if (name === null || !name.trim()) return;
    takeResult(await api("/api/dsp/presets", { name: name.trim() })); renderSound(); toast(`Preset „${name.trim()}“ gespeichert`);
  });
  $("#preset-delete").onclick = safe(async () => {
    const name = settings().preset; if (!name) return;
    if (!(await confirmDialog(`Preset „${name}“ löschen?`, "Löschen"))) return;
    takeResult(await api(`/api/dsp/presets/${encodeURIComponent(name)}`, undefined, "DELETE")); renderSound();
  });
  $("#signals").onclick = safe(async (e) => {
    const b = e.target.closest("button[data-signal]"); if (!b) return;
    const sig = b.dataset.signal;
    const r = await api("/api/dsp/test", sig === "off" ? { signal: "off" } : { signal: sig, freq: 1000, level_db: -20 });
    if (S && S.dsp) S.dsp.test = r.test ? r.test.signal : null;
    renderSignals();
    if (r.test) toast(`Testsignal läuft (${fmt(r.test.level_db, 0)} dB) – Stopp zum Beenden`);
  });
  $("#rew-import").onclick = () => pickFile(safe(async (text, fileName) => {
    const ch = await pick({ title: "Filter übernehmen für", value: "both",
      options: [{ value: "both", label: "Beide Kanäle" }, { value: "left", label: "Links" }, { value: "right", label: "Rechts" },
        ...outputs().map((o) => ({ value: o.key, label: o.label, sub: o.key }))] });
    if (ch === null) return;
    let r;
    try { r = await api("/api/dsp/import", { text, channel: ch }); } catch (e) {
      const sk = (e.body && e.body.skipped) || [];
      await infoDialog(e.message, sk.length ? `<ul>${sk.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""); return;
    }
    takeResult(r); renderSound();
    const sk = r.skipped || [];
    await infoDialog(`${r.imported} Filter aus „${fileName}“ übernommen`, sk.length ? `<p class="muted small" style="text-align:left">Übersprungen:</p><ul>${sk.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : "");
  }));
}
function pickFile(cb) {
  const inp = $("#file");
  inp.value = "";
  inp.onchange = () => {
    const f = inp.files && inp.files[0]; if (!f) return;
    const rd = new FileReader();
    rd.onload = () => cb(String(rd.result || ""), f.name);
    rd.readAsText(f);
  };
  inp.click();
}

/* ===== 2 Lautsprecher ================================================================== */
async function loadDevices() { try { DEV = await tryGet("/api/dsp/devices"); } catch (e) { DEV = null; } renderSpeakers(); renderInput(); }
async function loadSystems() {
  try { const r = await tryGet("/api/dsp/systems"); SYS = r === null ? null : (Array.isArray(r) ? r : r.systems || []); } catch (e) { SYS = null; }
  renderSystems();
}
function deviceLabel(dev, list) {
  const d = (list || []).find((x) => x.device === dev);
  return d ? d.name || d.card || dev : dev || "Standard aus Konfiguration";
}
function renderSpeakers() {
  const pane = $('[data-pane="speakers"]'); if (!pane || !$("#layouts")) return;
  if (dspMissing || !D) {
    $("#hw-unavailable").classList.remove("hidden"); $("#speakers-scroll").classList.add("hidden");
    setHtml($("#hw-unavailable"), `${icon("speaker")}<b>Klangprozessor nicht verfügbar</b>`);
    setHtml($("#layouts"), ""); setHtml($("#outs"), ""); return;
  }
  $("#speakers-scroll").classList.remove("hidden");
  const hw = HW(), s = settings(), L = limits();
  const lay = layoutNow();
  setHtml($("#layouts"), layoutList().map((l) => `<button data-layout="${esc(l.name)}" class="${l.name === lay ? "active" : ""}" ${hw ? "" : "disabled"}><span>${esc(l.label)}</span><small>${(LAYOUT_KEYS[l.name] || []).length} Kanäle</small></button>`).join(""));
  setHtml($("#outs"), outputs().map((o) => `<span><b>${o.index + 1}</b>${esc(o.label)}</span>`).join(""));
  // Soundkarte
  const outDev = hw ? hw.output.device : "";
  const outs = DEV ? DEV.outputs : [];
  setPick($("#card-pick"), hw ? deviceLabel(outDev, outs) : "nicht verfügbar", hw && hw.output.format ? hw.output.format : "");
  $("#card-pick").disabled = !hw;
  setText($("#card-note"), !hw ? "Hardware-Zuordnung ist auf diesem Stand nicht verfügbar – Geräte stehen in der Konfiguration ([dsp])."
    : DEV === null ? "Geräteliste nicht verfügbar – Auswahl per Konfiguration." : outs.length ? `${outs.length} Ausgabegerät${outs.length === 1 ? "" : "e"} gefunden.` : "Keine Soundkarte gefunden.");
  $("#hw-unavailable").classList.toggle("hidden", !!hw);
  if (!hw) setHtml($("#hw-unavailable"), `${icon("speaker")}<b>Aufbau und Kanalzuordnung nicht verfügbar</b><span>Weichen, Verzögerung, Pegel und Polung lassen sich trotzdem einstellen.</span>`);
  $("#map-card").classList.toggle("hidden", !hw);
  // Kanalzuordnung
  if (hw) {
    const dev = outs.find((x) => x.device === outDev);
    const nPhys = hw.output.channels || (dev && Array.isArray(dev.channels) && dev.channels.length ? Math.max(...dev.channels) : outputs().length);
    const map = hw.output.map && hw.output.map.length ? hw.output.map : outputs().map((o) => o.index);
    setHtml($("#map"), outputs().map((o) => `<div class="row"><div class="label">${esc(o.label)}<small>${esc(o.key)}</small></div><button class="pick" data-map="${o.index}"><span>Kanal ${num(map[o.index], o.index) + 1}</span>${icon("down")}</button></div>`).join(""));
    $("#map").onclick = safe(async (e) => {
      const b = e.target.closest("button[data-map]"); if (!b) return;
      const i = Number(b.dataset.map);
      const opts = Array.from({ length: Math.max(nPhys, outputs().length) }, (_, k) => ({ value: k, label: `Kanal ${k + 1}`, sub: outputs().filter((o) => num(map[o.index], o.index) === k).map((o) => o.label).join(", ") }));
      const v = await pick({ title: `${outLabel(outputs()[i].key)} → Kanal der Soundkarte`, options: opts, value: num(map[i], i) });
      if (v === null) return;
      const next = outputs().map((o) => num(map[o.index], o.index));
      const j = next.indexOf(v);
      if (j >= 0) next[j] = next[i];   // tauschen, jeder Kanal nur einmal
      next[i] = v;
      await hwPost({ output: { map: next } });
    });
  }
  // Weichen
  const ways = new Set(outputs().map((o) => o.way));
  const xo = s.crossover || {};
  const xoL = L.crossover || {};
  const rows = [];
  if (ways.has("tweeter")) rows.push(["low", ways.has("mid") ? "Mitteltöner ↔ Hochtöner" : "Tieftöner ↔ Hochtöner", (xoL.low && xoL.low.freq) || { min: 800, max: 8000, step: 10 }]);
  if (ways.has("mid")) rows.push(["mid", "Tieftöner ↔ Mitteltöner", (xoL.mid && xoL.mid.freq) || { min: 100, max: 1500, step: 5 }]);
  const xoBox = $("#xo");
  if (!rows.length && !ways.has("sub")) setHtml(xoBox, `<p class="note">Beim Aufbau „${esc(LAYOUT_LABELS[lay] || lay)}“ gibt es keine aktive Weiche.</p>`);
  else {
    setHtml(xoBox, rows.map(([k, label]) => `<div class="row wrap" data-xo="${k}"><div class="label">${label}<small>Trennfrequenz · Ordnung · Typ</small></div><div class="stepper" data-f="${k}"></div><button class="pick" data-order="${k}"><span></span>${icon("down")}</button><div class="seg" data-type="${k}"><button data-t="LR">LR</button><button data-t="BW">BW</button></div></div>`).join("")
      + (ways.has("sub") ? `<div class="row wrap"><div class="label">Subwoofer<small>Tiefpass · Pegel · Polung</small></div><div class="stepper" data-f="sub"></div><div class="stepper" data-subgain></div><button class="btn" data-subinv>Polung</button><button class="toggle" data-subon><span></span></button></div>` : ""));
    rows.forEach(([k, , lim]) => {
      const c = xo[k] || {};
      stepper($(`[data-f="${k}"]`, xoBox), { value: num(c.freq, 1000), ...lim, title: "Trennfrequenz (Hz)", format: fmtHz, onChange: (v) => dspPost({ crossover: { [k]: { freq: v } } }) });
      const ob = $(`[data-order="${k}"]`, xoBox);
      setPick(ob, `${num(c.order, 4)}. Ordnung`);
      ob.onclick = safe(async () => {
        const orders = (xoL.orders && xoL.orders[c.type || "LR"]) || (c.type === "BW" ? [1, 2, 3, 4, 5, 6, 7, 8] : [2, 4, 8]);
        const v = await pick({ title: "Ordnung der Weiche", value: c.order, options: orders.map((o) => ({ value: o, label: `${o}. Ordnung`, sub: `${o * 6} dB/Oktave` })) });
        if (v !== null) await dspPost({ crossover: { [k]: { order: v } } });
      });
      const seg = $(`[data-type="${k}"]`, xoBox);
      $$("button", seg).forEach((b) => b.classList.toggle("active", b.dataset.t === (c.type || "LR")));
      seg.onclick = safe(async (e) => {
        const b = e.target.closest("button[data-t]"); if (!b) return;
        const t = b.dataset.t;
        const orders = (xoL.orders && xoL.orders[t]) || (t === "BW" ? [1, 2, 3, 4, 5, 6, 7, 8] : [2, 4, 8]);
        const order = orders.includes(c.order) ? c.order : 4;
        await dspPost({ crossover: { [k]: { type: t, order } } });
      });
    });
    if (ways.has("sub")) {
      const sub = s.sub || {}; const subL = L.sub || {};
      stepper($('[data-f="sub"]', xoBox), { value: num(sub.lowpass, 90), ...(subL.lowpass || { min: 40, max: 200, step: 5 }), title: "Tiefpass Subwoofer (Hz)", format: fmtHz, onChange: (v) => dspPost({ sub: { lowpass: v } }) });
      stepper($("[data-subgain]", xoBox), { value: num(sub.gain), ...(subL.gain || { min: -12, max: 6, step: 0.5 }), title: "Pegel Subwoofer (dB)", format: (v) => fmt(v, 1, " dB"), onChange: (v) => dspPost({ sub: { gain: v } }) });
      const inv = $("[data-subinv]", xoBox); inv.classList.toggle("on", !!sub.invert); inv.onclick = safe(() => dspPost({ sub: { invert: !sub.invert } }));
      toggle($("[data-subon]", xoBox), sub.enabled, (on) => dspPost({ sub: { enabled: on } }));
    }
  }
  // Je Ausgang
  const dl = L.delay_ms || { min: 0, max: 50, step: 0.05 }, gl = L.gain_db || { min: -24, max: 0, step: 0.5 };
  const box = $("#perout");
  setHtml(box, outputs().map((o) => `<div class="outrow" data-i="${o.index}"><div class="label">${esc(o.label)}<small>${esc(o.key)}</small></div><div class="stepper" data-delay></div><div class="stepper" data-gain></div><button class="btn" data-inv>Polung</button></div>`).join(""));
  outputs().forEach((o) => {
    const row = box.children[o.index]; if (!row) return;
    const i = o.index;
    stepper($("[data-delay]", row), { value: num((s.delay_ms || [])[i]), min: dl.min, max: dl.max, step: 0.25, title: `${o.label}: Verzögerung (ms)`, format: (v) => `${fmt(v, 2)} ms`,
      onChange: (v) => { const a = [...(s.delay_ms || Array(8).fill(0))]; a[i] = v; return dspPost({ delay_ms: a }); } });
    stepper($("[data-gain]", row), { value: num((s.gain_db || [])[i]), ...gl, title: `${o.label}: Pegel (dB)`, format: (v) => fmt(v, 1, " dB"),
      onChange: (v) => { const a = [...(s.gain_db || Array(8).fill(0))]; a[i] = v; return dspPost({ gain_db: a }); } });
    const inv = $("[data-inv]", row);
    inv.classList.toggle("on", !!(s.invert || [])[i]);
    inv.onclick = safe(() => { const a = [...(s.invert || Array(8).fill(false))]; a[i] = !a[i]; return dspPost({ invert: a }); });
  });
  renderSystems();
}
function renderSystems() {
  const box = $("#systems"); if (!box) return;
  const list = SYS || [];
  $("#system-save").disabled = SYS === null;
  if (SYS === null) { setHtml(box, `<p class="note">Anlagen-Profile sind auf diesem Stand nicht verfügbar.</p>`); return; }
  setHtml(box, list.length ? list.map((x) => `<div class="row"><div class="label">${esc(x.name)}<small>${esc(LAYOUT_LABELS[x.layout] || x.layout || "")}${x.device ? " · " + esc(x.device) : ""}</small></div><button class="btn" data-load="${esc(x.name)}">Laden</button><button class="btn sq danger" data-del="${esc(x.name)}" aria-label="Löschen">${icon("trash")}</button></div>`).join("")
    : `<p class="note">Noch kein Profil gespeichert. Ein Profil merkt sich Aufbau, Soundkarte, Weichen, Laufzeit, Pegel und Korrektur.</p>`);
  box.onclick = safe(async (e) => {
    const l = e.target.closest("button[data-load]"), d = e.target.closest("button[data-del]");
    if (l) {
      if (!(await confirmDialog(`Anlage „${l.dataset.load}“ laden? Lautstärke wird auf 30 % gesenkt.`, "Laden"))) return;
      const r = await api("/api/dsp/system/load", { name: l.dataset.load }); takeResult(r);
      if (r.hw) D.hw = r.hw;
      await loadDsp(); toast(`Anlage „${l.dataset.load}“ geladen`);
    } else if (d) {
      if (!(await confirmDialog(`Profil „${d.dataset.del}“ löschen?`, "Löschen"))) return;
      await api("/api/dsp/system/delete", { name: d.dataset.del }); await loadSystems();
    }
  });
}
function bindSpeakers() {
  $("#layouts").onclick = safe(async (e) => {
    const b = e.target.closest("button[data-layout]"); if (!b || b.dataset.layout === layoutNow()) return;
    const n = (LAYOUT_KEYS[b.dataset.layout] || []).length;
    if (!(await confirmDialog(`Aufbau „${LAYOUT_LABELS[b.dataset.layout] || b.dataset.layout}“ (${n} Kanäle) einstellen? Lautstärke wird auf 30 % gesenkt.`, "Umstellen"))) return;
    await hwPost({ layout: b.dataset.layout, output: { map: [] } });
  });
  $("#card-pick").onclick = safe(async () => {
    const hw = HW(); if (!hw) return;
    const outs = (DEV && DEV.outputs) || [];
    const v = await pick({ title: "Soundkarte für die Ausgabe", value: hw.output.device,
      options: outs.map((d) => ({ value: d.device, label: d.name || d.card || d.device, sub: `${d.device} · ${(d.channels || []).join("/") || "?"} Kanäle${d.usb ? " · USB" : ""}` })) });
    if (v === null || v === hw.output.device) return;
    if (!(await confirmDialog("Soundkarte wechseln? Die Lautstärke wird auf 30 % gesenkt.", "Wechseln"))) return;
    const d = outs.find((x) => x.device === v) || {};
    const formats = d.formats || [];
    const format = formats.includes(hw.output.format) ? hw.output.format : (formats[0] || hw.output.format);
    await hwPost({ output: { device: v, format, channels: 0, map: [] } });
    toast("Soundkarte umgestellt");
  });
  $("#system-save").onclick = safe(async () => {
    const name = await window.osk.open({ title: "Name der Anlage", value: "" });
    if (name === null || !name.trim()) return;
    await api("/api/dsp/system/save", { name: name.trim() }); await loadSystems(); toast(`Anlage „${name.trim()}“ gespeichert`);
  });
}

/* ===== 3 Einmessen ===================================================================== */
const msel = new Set();          // ausgewählte Messungen (ids)
const mcurves = {};              // id -> {freqs, mag_db}
let fitResult = null, fitChannel = "", alignResult = null;
let checkOut = "", runOut = "", position = 1, corrected = false, target = "flat";
let calRef = null, calOwn = null, calRefCal = "";
let mMissing = false;

async function loadMeasure() {
  try { M = await tryGet("/api/measure"); mMissing = M === null; } catch (e) { M = null; mMissing = false; toast(e.message); }
  if (M && S && S.measure) { M.busy = !!S.measure.busy; }
  renderMeasure();
}
const measurements = () => (M && Array.isArray(M.measurements) ? M.measurements : []);
const mById = (id) => measurements().find((m) => m.id === id);
function mTitle(m) {
  return m.name || `${outLabel(m.output)}${m.position ? ` · Position ${m.position}` : ""}`;
}
function mSub(m) {
  const parts = [];
  if (m.time) { const d = new Date(num(m.time) * (num(m.time) > 1e11 ? 1 : 1000)); parts.push(`${String(d.getDate()).padStart(2, "0")}.${String(d.getMonth() + 1).padStart(2, "0")} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`); }
  if (typeof m.level_db === "number") parts.push(`${fmt(m.level_db, 1)} dB`);
  if (typeof m.delay_ms === "number") parts.push(`${fmt(m.delay_ms, 2)} ms`);
  if (typeof m.snr_db === "number") parts.push(`SNR ${fmt(m.snr_db, 0)}`);
  if (m.polarity === -1) parts.push("verpolt?");
  if (m.corrected) parts.push("mit Korrektur");
  if (m.clipped) parts.push("übersteuert");
  return parts.join(" · ");
}
function renderMList(ul) {
  const list = measurements();
  setHtml(ul, list.length ? list.map((m) => `<li class="${msel.has(m.id) ? "sel" : ""}" data-id="${esc(m.id)}"><button class="name"><span>${esc(mTitle(m))}</span><small>${esc(mSub(m))}</small></button><button class="btn sq danger" data-del="${esc(m.id)}" aria-label="Löschen">${icon("trash")}</button></li>`).join("")
    : `<li class="empty">Noch keine Messung. Unter „Messen“ den ersten Lautsprecher messen.</li>`);
  ul.onclick = safe(async (e) => {
    const del = e.target.closest("button[data-del]");
    if (del) {
      if (!(await confirmDialog(`Messung „${mTitle(mById(del.dataset.del) || {})}“ löschen?`, "Löschen"))) return;
      const r = await api(`/api/measure/${encodeURIComponent(del.dataset.del)}`, undefined, "DELETE");
      msel.delete(del.dataset.del); if (M) M.measurements = r.measurements || measurements().filter((m) => m.id !== del.dataset.del);
      renderMeasure(); return;
    }
    const li = e.target.closest("li[data-id]"); if (!li) return;
    if (msel.has(li.dataset.id)) msel.delete(li.dataset.id); else msel.add(li.dataset.id);
    fitResult = null; alignResult = null;
    renderMeasure();
  });
}
function renderMeasureProgress() {
  const el = $("#m-progress"); if (!el) return;
  const st = (S && S.measure) || M || {};
  const step = st.step || "";
  const busy = !!st.busy;
  el.classList.toggle("hidden", !busy && !step);
  const text = { prepare: "Vorbereiten …", play: "Messton läuft – bitte Ruhe …", analyze: "Auswerten …" }[step] || (busy ? "Messung läuft …" : "");
  setText($("span", el), text);
  ["#check", "#run", "#fit", "#apply", "#align", "#align-apply", "#calibrate", "#m-average"].forEach((id) => { const b = $(id); if (b && busy) b.disabled = true; });
  if (!busy && M) renderMeasureButtons();
}
function renderMeasureButtons() {
  const n = msel.size;
  $("#check").disabled = !M || !M.available;
  $("#run").disabled = !M || !M.available;
  $("#m-average").disabled = n < 2;
  $("#m-delete").disabled = n < 1;
  $("#m-clear").disabled = measurements().length < 1;
  $("#fit").disabled = n < 1 || !M || !M.available;
  $("#apply").disabled = !fitResult || !(fitResult.filters || []).length;
  $("#align").disabled = n < 2;
  $("#align-apply").disabled = !alignResult;
  $("#calibrate").disabled = !calRef || !calOwn;
}
function renderMeasure() {
  const pane = $('[data-pane="measure"]'); if (!pane) return;
  const un = $("#m-unavailable");
  $$("#msteps button").forEach((b) => b.classList.toggle("active", b.dataset.step === mstep));
  if (!M) {
    un.classList.remove("hidden"); $$(".mstep").forEach((s) => s.classList.remove("active"));
    setHtml(un, mMissing ? `${icon("mic")}<b>Einmessen nicht verfügbar</b><span>Das Mess-Modul ist auf diesem Stand nicht eingebunden.</span>` : `${icon("mic")}<span>Lade …</span>`);
    return;
  }
  if (M.available === false) {
    un.classList.remove("hidden");
    setHtml(un, `${icon("mic")}<b>Einmessen nicht verfügbar</b><span>${esc(M.problem || "Das Mess-Modul meldet keinen Grund.")}</span>`);
  } else un.classList.add("hidden");
  $$(".mstep").forEach((s) => s.classList.toggle("active", s.dataset.mstep === mstep));
  const outs = outputs();
  if (!checkOut || !outs.find((o) => o.key === checkOut)) checkOut = outs[0] ? outs[0].key : "";
  if (!runOut || !outs.find((o) => o.key === runOut)) runOut = outs[0] ? outs[0].key : "";
  // 1 Mikrofon
  const mic = M.mic || {};
  setPick($("#mic-pick"), ((M.mics || []).find((x) => x.device === mic.device) || {}).label || mic.device || "–");
  stepper($("#mic-ch"), { value: num(mic.channel), min: 0, max: Math.max(1, num(mic.channels, 2) - 1), step: 1, keyboard: false, format: (v) => `Kanal ${v + 1}`, onChange: (v) => measureConfig({ mic_channel: v }) });
  const cals = M.calibrations || [];
  const cal = cals.find((c) => c.name === mic.calibration);
  const TRUST = { measured: "genau", generic: "grob", none: "keine Korrektur" };
  setPick($("#cal-pick"), cal ? cal.label || cal.name : mic.calibration || "–");
  setText($("#cal-note"), cal ? `Vertrauen: ${TRUST[cal.trust] || cal.trust || "?"}${cal.f_min && cal.f_max ? ` · gültig ${fmtHz(cal.f_min)} – ${fmtHz(cal.f_max)}` : ""}` : "Ohne Korrekturkurve: Pegel, Laufzeit, Polung und Bass sind trotzdem verlässlich.");
  $("#cal-delete").disabled = !cal || cal.trust === "none" || cal.builtin === true;
  stepper($("#level-step"), { value: num(M.level_db, -30), min: -50, max: -10, step: 2, title: "Messpegel (dB)", format: (v) => `${fmt(v, 0)} dB`, onChange: (v) => measureConfig({ level_db: v }) });
  setPick($("#check-out"), outLabel(checkOut));
  // 2 Messen
  setPick($("#run-out"), outLabel(runOut));
  stepper($("#pos-step"), { value: position, min: 1, max: 99, step: 1, keyboard: false, format: (v) => `Pos. ${v}`, onChange: (v) => { position = v; renderMeasure(); } });
  toggle($("#corrected"), corrected, (on) => { corrected = on; renderMeasure(); });
  renderMList($("#mlist")); renderMList($("#flist")); renderMList($("#alist"));
  // 3 Korrektur
  const targets = (M.targets || []).map((t) => (typeof t === "string" ? { name: t, label: t } : t));
  if (targets.length && !targets.find((t) => t.name === target)) target = targets[0].name;
  setPick($("#target-pick"), (targets.find((t) => t.name === target) || {}).label || target);
  setPick($("#fit-channel"), fitChannelLabel());
  setText($("#fit-note"), fitResult
    ? `${(fitResult.filters || []).length} Filter · Abweichung ${fmt(fitResult.error_before, 1)} → ${fmt(fitResult.error_after, 1)} dB${fitResult.hint ? " · " + fitResult.hint : ""}`
    : msel.size ? `${msel.size} Messung${msel.size === 1 ? "" : "en"} gewählt – „Vorschlag“ rechnet die Korrekturfilter.` : "Links Messungen wählen (mehrere Positionen werden gemittelt).");
  drawMeasureCurve();
  // 4 Angleichen
  renderAlign();
  // 5 Kalibrieren
  setPick($("#cal-ref"), calRef && mById(calRef) ? mTitle(mById(calRef)) : "wählen");
  setPick($("#cal-own"), calOwn && mById(calOwn) ? mTitle(mById(calOwn)) : "wählen");
  if (!calRefCal && cals.length) calRefCal = (cals.find((c) => c.trust === "measured") || cals[0]).name;
  setPick($("#cal-refcal"), (cals.find((c) => c.name === calRefCal) || {}).label || calRefCal || "–");
  setHtml($("#callist"), cals.length ? cals.map((c) => `<li><div class="name"><span>${esc(c.label || c.name)}</span><small>${esc(TRUST[c.trust] || c.trust || "")}${c.f_min && c.f_max ? ` · ${fmtHz(c.f_min)} – ${fmtHz(c.f_max)}` : ""}</small></div>${c.name === mic.calibration ? `<span class="chip ok"><i></i>aktiv</span>` : ""}</li>`).join("") : `<li class="empty">Keine Kurven.</li>`);
  renderMeasureButtons(); renderMeasureProgress();
}
function fitChannelAuto() {
  const keys = new Set([...msel].map((id) => (mById(id) || {}).output).filter(Boolean));
  if (keys.size === 1) return [...keys][0];
  const sides = new Set([...keys].map((k) => (OUT_LABEL[k] || [])[1]));
  if (sides.size === 1 && (sides.has("left") || sides.has("right"))) return [...sides][0];
  return "both";
}
function fitChannelLabel() {
  const ch = fitChannel || fitChannelAuto();
  return ({ both: "Beide", left: "Links", right: "Rechts" })[ch] || outLabel(ch);
}
async function fetchCurve(id) {
  if (mcurves[id]) return mcurves[id];
  const m = await api(`/api/measure/${encodeURIComponent(id)}`);
  mcurves[id] = { freqs: m.freqs || [], mag_db: m.mag_db || [] };
  return mcurves[id];
}
function drawMeasureCurve() {
  const c = $("#mcurve"); if (!c) return;
  const ids = [...msel];
  const missing = ids.filter((id) => !mcurves[id]);
  if (missing.length) { Promise.all(missing.map((id) => fetchCurve(id).catch(() => null))).then(() => drawMeasureCurve()); }
  const series = [];
  ids.forEach((id, i) => { const k = mcurves[id]; if (k) series.push({ freqs: k.freqs, values: k.mag_db, color: cssVar("--curve-l"), alpha: i === 0 ? 1 : 0.45, width: i === 0 ? 2.2 : 1.5 }); });
  const base = series[0] ? series[0].freqs : null;
  if (fitResult && base) {
    if (Array.isArray(fitResult.target_curve) && fitResult.target_curve.length === base.length) series.push({ freqs: base, values: fitResult.target_curve, color: cssVar("--curve-t"), dash: [6, 4] });
    if (Array.isArray(fitResult.predicted) && fitResult.predicted.length === base.length) series.push({ freqs: base, values: fitResult.predicted, color: cssVar("--curve-p") });
  }
  drawCurves(c, series, { relative: false, note: series.length ? "" : "Messung wählen" });
}
async function measureConfig(partial) {
  const r = await api("/api/measure/config", partial);
  if (r.config && M) { M.mic = { device: r.config.mic_device, channel: r.config.mic_channel, channels: r.config.mic_channels, calibration: r.config.calibration }; M.level_db = r.config.level_db; }
  renderMeasure();
}
function renderAlign() {
  const box = $("#align-result");
  if (!alignResult) { setHtml(box, msel.size >= 2 ? "„Berechnen“ vergleicht Laufzeit, Pegel und Polung der gewählten Messungen." : "Noch kein Ergebnis."); return; }
  const keys = Object.keys(alignResult.delay_ms || {});
  setHtml(box, `<table class="align"><tr><th>Lautsprecher</th><th>Verzögerung</th><th>Pegel</th><th>Polung</th></tr>${keys.map((k) => `<tr><td>${esc(outLabel(k))}</td><td class="num">${fmt((alignResult.delay_ms || {})[k], 2)} ms</td><td class="num">${fmt((alignResult.gain_db || {})[k], 1, " dB")}</td><td>${(alignResult.invert || {})[k] ? '<span class="warn">umkehren</span>' : "normal"}</td></tr>`).join("")}</table>${alignResult.hint ? `<p class="warn" style="margin-top:8px">${esc(alignResult.hint)}</p>` : ""}${alignResult.applied ? `<p class="ok" style="margin-top:8px">Übernommen.</p>` : ""}`);
}
function bindMeasure() {
  $("#msteps").onclick = (e) => { const b = e.target.closest("button[data-step]"); if (b) { mstep = b.dataset.step; renderMeasure(); } };
  $("#mic-pick").onclick = safe(async () => {
    const v = await pick({ title: "Aufnahmegerät", value: (M.mic || {}).device, options: (M.mics || []).map((x) => ({ value: x.device, label: x.label || x.name || x.device, sub: x.device })) });
    if (v !== null) await measureConfig({ mic_device: v });
  });
  $("#cal-pick").onclick = safe(async () => {
    const TRUST = { measured: "genau", generic: "grob", none: "keine Korrektur" };
    const v = await pick({ title: "Korrekturkurve des Mikrofons", value: (M.mic || {}).calibration, options: (M.calibrations || []).map((c) => ({ value: c.name, label: c.label || c.name, sub: TRUST[c.trust] || c.trust || "" })) });
    if (v !== null) await measureConfig({ calibration: v });
  });
  $("#cal-upload").onclick = () => pickFile(safe(async (text, fileName) => {
    const name = await window.osk.open({ title: "Name der Korrekturkurve", value: fileName.replace(/\.[^.]+$/, "").slice(0, 24) });
    if (name === null || !name.trim()) return;
    const r = await api("/api/measure/calibration", { name: name.trim(), text, label: name.trim() });
    if (M) M.calibrations = r.calibrations || M.calibrations;
    if (r.calibration && r.calibration.name) await measureConfig({ calibration: r.calibration.name }); else renderMeasure();
    toast("Korrekturkurve gespeichert");
  }));
  $("#cal-delete").onclick = safe(async () => {
    const name = (M.mic || {}).calibration; if (!name) return;
    if (!(await confirmDialog(`Kurve „${name}“ löschen?`, "Löschen"))) return;
    const r = await api(`/api/measure/calibration/${encodeURIComponent(name)}`, undefined, "DELETE");
    if (M) M.calibrations = r.calibrations || M.calibrations;
    await loadMeasure();
  });
  const pickOut = async (title, cur) => pick({ title, value: cur, options: outputs().map((o) => ({ value: o.key, label: o.label, sub: o.key })) });
  $("#check-out").onclick = safe(async () => { const v = await pickOut("Lautsprecher für die Pegelprobe", checkOut); if (v !== null) { checkOut = v; renderMeasure(); } });
  $("#run-out").onclick = safe(async () => { const v = await pickOut("Lautsprecher messen", runOut); if (v !== null) { runOut = v; renderMeasure(); } });
  $("#check").onclick = safe(async () => {
    const lamp = $("#ampel .lamp"), p = $("#ampel p");
    lamp.className = "lamp"; setText(p, "Spielt Rauschen …");
    if (M) M.busy = true; renderMeasureProgress();
    let r;
    try { r = await api("/api/measure/check", { output: checkOut }); } finally { if (M) { M.busy = false; M.step = ""; } renderMeasureProgress(); }
    const snr = num(r.snr_db);
    lamp.className = `lamp ${r.clipped ? "bad" : r.ok ? (snr >= 40 ? "ok" : "warn") : "bad"}`;
    setText(p, `${r.hint || ""} Störabstand ${fmt(snr, 0)} dB (Signal ${fmt(r.signal_db, 0)} dB, Grundgeräusch ${fmt(r.noise_db, 0)} dB).`);
  });
  $("#run").onclick = safe(async () => {
    if (M) M.busy = true; renderMeasureProgress();
    let r;
    try { r = await api("/api/measure/run", { output: runOut, position, corrected }); } finally { if (M) { M.busy = false; M.step = ""; } renderMeasureProgress(); }
    const m = r.measurement || {};
    if (m.id) { mcurves[m.id] = { freqs: m.freqs || [], mag_db: m.mag_db || [] }; }
    await loadMeasure();
    if (m.id) { msel.add(m.id); renderMeasure(); }
    toast(m.clipped ? "Messung übersteuert – Pegel senken" : `Gemessen: ${outLabel(runOut)}${typeof m.snr_db === "number" ? `, Störabstand ${fmt(m.snr_db, 0)} dB` : ""}`);
  });
  $("#m-average").onclick = safe(async () => {
    const name = await window.osk.open({ title: "Name der gemittelten Messung", value: "Mittel " + outLabel((mById([...msel][0]) || {}).output) });
    if (name === null) return;
    const r = await api("/api/measure/average", { ids: [...msel], name: name.trim() });
    const m = r.measurement || {};
    if (m.id) mcurves[m.id] = { freqs: m.freqs || [], mag_db: m.mag_db || [] };
    msel.clear(); if (m.id) msel.add(m.id);
    await loadMeasure();
  });
  $("#m-delete").onclick = safe(async () => {
    if (!(await confirmDialog(`${msel.size} Messung${msel.size === 1 ? "" : "en"} löschen?`, "Löschen"))) return;
    for (const id of [...msel]) { await api(`/api/measure/${encodeURIComponent(id)}`, undefined, "DELETE"); msel.delete(id); }
    await loadMeasure();
  });
  $("#m-clear").onclick = safe(async () => {
    if (!(await confirmDialog("Alle Messungen löschen?", "Alle löschen"))) return;
    await api("/api/measure/clear", {}); msel.clear(); fitResult = null; alignResult = null; await loadMeasure();
  });
  $("#target-pick").onclick = safe(async () => {
    const targets = (M.targets || []).map((t) => (typeof t === "string" ? { name: t, label: t } : t));
    const v = await pick({ title: "Zielkurve", value: target, options: targets.map((t) => ({ value: t.name, label: t.label || t.name })) });
    if (v !== null) { target = v; fitResult = null; renderMeasure(); }
  });
  $("#fit-channel").onclick = safe(async () => {
    const v = await pick({ title: "Filter übernehmen für", value: fitChannel || fitChannelAuto(),
      options: [{ value: "both", label: "Beide Kanäle" }, { value: "left", label: "Links" }, { value: "right", label: "Rechts" }, ...outputs().map((o) => ({ value: o.key, label: o.label, sub: o.key }))] });
    if (v !== null) { fitChannel = v; renderMeasure(); }
  });
  $("#fit").onclick = safe(async () => {
    const r = await api("/api/measure/fit", { ids: [...msel], target });
    fitResult = r; renderMeasure();
  });
  $("#apply").onclick = safe(async () => {
    if (!fitResult) return;
    const ch = fitChannel || fitChannelAuto();
    const r = await api("/api/measure/apply", { filters: fitResult.filters, channel: ch, replace: true });
    toast(`${num(r.count, (fitResult.filters || []).length)} Korrekturfilter übernommen (${fitChannelLabel()}) – jetzt „mit Korrektur messen“`);
    await loadDsp();
  });
  $("#align").onclick = safe(async () => { alignResult = await api("/api/measure/align", { ids: [...msel] }); renderMeasure(); });
  $("#align-apply").onclick = safe(async () => {
    if (!(await confirmDialog("Verzögerung, Pegel und Polung in den Klangprozessor übernehmen?", "Übernehmen"))) return;
    alignResult = await api("/api/measure/align", { ids: [...msel], apply: true }); alignResult.applied = true; renderMeasure(); await loadDsp();
  });
  const pickM = (title, cur) => pick({ title, value: cur, options: measurements().map((m) => ({ value: m.id, label: mTitle(m), sub: mSub(m) })) });
  $("#cal-ref").onclick = safe(async () => { const v = await pickM("Messung mit dem Referenz-Mikrofon", calRef); if (v !== null) { calRef = v; renderMeasure(); } });
  $("#cal-own").onclick = safe(async () => { const v = await pickM("Messung mit dem eigenen Mikrofon", calOwn); if (v !== null) { calOwn = v; renderMeasure(); } });
  $("#cal-refcal").onclick = safe(async () => {
    const v = await pick({ title: "Korrekturkurve des Referenz-Mikrofons", value: calRefCal, options: (M.calibrations || []).map((c) => ({ value: c.name, label: c.label || c.name, sub: c.trust || "" })) });
    if (v !== null) { calRefCal = v; renderMeasure(); }
  });
  $("#calibrate").onclick = safe(async () => {
    const name = await window.osk.open({ title: "Name für dein Mikrofon", value: "Mein Mikrofon" });
    if (name === null || !name.trim()) return;
    const r = await api("/api/measure/calibrate", { reference_id: calRef, own_id: calOwn, reference_cal: calRefCal, name: name.trim(), label: name.trim() });
    if (M) M.calibrations = r.calibrations || M.calibrations;
    toast(`Korrekturkurve „${name.trim()}“ gespeichert`);
    if (r.calibration && r.calibration.name) await measureConfig({ calibration: r.calibration.name }); else renderMeasure();
  });
}

/* ===== 4 Eingang ======================================================================== */
function renderInput() {
  if (!$("#source-seg")) return;
  const hw = HW();
  const un = $("#in-unavailable"), card = $("#in-card");
  if (dspMissing || !D || !hw) {
    un.classList.remove("hidden"); card.classList.add("hidden");
    setHtml(un, `${icon("input")}<b>Eingangswahl nicht verfügbar</b><span>${dspMissing || !D ? "Der Klangprozessor ist nicht eingeschaltet." : "Die Umschaltung ist auf diesem Stand nicht eingebunden; die Quelle steht in der Konfiguration ([dsp] source)."}</span>`);
    $$("#source-seg button").forEach((b) => { b.classList.toggle("active", b.dataset.source === ((dspState() || {}).source || "player")); b.disabled = true; });
    renderLatency(); return;
  }
  un.classList.add("hidden"); card.classList.remove("hidden");
  const src = hw.source || "player";
  $$("#source-seg button").forEach((b) => { b.classList.toggle("active", b.dataset.source === src); b.disabled = false; });
  const live = hw.live || {};
  const ins = (DEV && DEV.inputs) || [];
  const dev = ins.find((x) => x.device === live.device);
  const nCh = live.channels || (dev && Array.isArray(dev.channels) && dev.channels.length ? Math.max(...dev.channels) : 2);
  setPick($("#in-pick"), deviceLabel(live.device, ins), live.device && hw.output.device && live.device.split(",")[0] === hw.output.device.split(",")[0] ? "gleiche Karte" : "");
  stepper($("#in-left"), { value: num(live.left), min: 0, max: Math.max(0, nCh - 1), step: 1, keyboard: false, format: (v) => `Kanal ${v + 1}`, onChange: (v) => hwPost({ live: { left: v } }) });
  stepper($("#in-right"), { value: num(live.right, 1), min: 0, max: Math.max(0, nCh - 1), step: 1, keyboard: false, format: (v) => `Kanal ${v + 1}`, onChange: (v) => hwPost({ live: { right: v } }) });
  setPick($("#in-chunk"), live.chunksize ? `${live.chunksize} Samples` : "Standard");
  renderLatency();
}
function renderLatency() {
  const el = $("#latency"); if (!el) return;
  const d = dspState() || {};
  setText(el, typeof d.latency_ms === "number" ? `${fmt(d.latency_ms, 1)} ms` : "–");
  el.classList.toggle("muted", typeof d.latency_ms !== "number");
}
function bindInput() {
  $("#source-seg").onclick = safe(async (e) => {
    const b = e.target.closest("button[data-source]"); if (!b || !HW() || b.dataset.source === HW().source) return;
    if (b.dataset.source === "live" && !(await confirmDialog("Auf den Live-Eingang umschalten? Die Lautstärke wird auf 30 % gesenkt; Radio, Musik und Streaming sind dann stumm.", "Umschalten"))) return;
    await hwPost({ source: b.dataset.source });
  });
  $("#in-pick").onclick = safe(async () => {
    const hw = HW(); if (!hw) return;
    const ins = (DEV && DEV.inputs) || [];
    const out = (hw.output.device || "").split(",")[0];
    const v = await pick({ title: "Eingangsgerät", value: hw.live.device,
      options: ins.map((d) => ({ value: d.device, label: d.name || d.card || d.device, sub: `${d.device} · ${(d.channels || []).join("/") || "?"} Kanäle${d.device.split(",")[0] === out ? " · gleiche Karte wie Ausgabe" : ""}` })) });
    if (v === null || v === hw.live.device) return;
    const d = ins.find((x) => x.device === v) || {};
    const formats = d.formats || [];
    await hwPost({ live: { device: v, format: formats.includes(hw.live.format) ? hw.live.format : (formats[0] || ""), channels: 0, left: 0, right: 1 } });
  });
  $("#in-chunk").onclick = safe(async () => {
    const hw = HW(); if (!hw) return;
    const v = await pick({ title: "Blockgröße", value: hw.live.chunksize || 0,
      options: [{ value: 0, label: "Standard" }, ...[64, 128, 256, 512, 1024, 2048].map((n) => ({ value: n, label: `${n} Samples`, sub: `≈ ${fmt(n / 48, 1)} ms je Block bei 48 kHz` }))] });
    if (v !== null) await hwPost({ live: { chunksize: v } });
  });
}

/* ===== 5 Räume ========================================================================== */
const roomVolLive = {};
async function loadMultiroom() {
  try { MR = await api("/api/multiroom"); } catch (e) { MR = { role: "off", online: false, rooms: [], error: e.message }; }
  renderRooms();
}
function renderRooms() {
  const ul = $("#rooms"); if (!ul || ul.querySelector(".drag")) return;
  const mr = MR || (S && S.multiroom) || null;
  const off = $("#rooms-off");
  const ROLE = { server: "Dieser Soundpi verteilt die Musik", client: "Dieser Soundpi ist Empfänger" };
  if (!mr || mr.role === "off" || !mr.role) {
    off.classList.remove("hidden"); ul.classList.add("hidden");
    setHtml($("#rooms-state"), "aus"); $("#rooms-state").className = "chip";
    setHtml(off, `${icon("rooms")}<b>Multiroom ist ausgeschaltet</b><span>Dieser Soundpi als Zentrale:</span><code class="note">sudo ./install.sh --multiroom server</code><span>Zweiter Pi als Raum-Empfänger:</span><code class="note">sudo ./install.sh --profile satellite --multiroom-server soundpi.local</code><span class="small">Anleitung: docs/multiroom/README.md</span>`);
    return;
  }
  off.classList.add("hidden"); ul.classList.remove("hidden");
  const st = $("#rooms-state");
  setHtml(st, `<i></i>${mr.online ? (mr.stream === "playing" ? "spielt" : "bereit") : "Server nicht erreichbar"}`);
  st.className = `chip ${mr.online ? "ok" : "bad"}`;
  setText($("#rooms-head .label"), `${ROLE[mr.role] || "Räume"}${mr.server ? ` · ${mr.server}` : ""}`);
  const rooms = mr.rooms || [];
  if (!rooms.length) { setHtml(ul, `<li class="empty">${mr.online ? "Noch kein Raum verbunden." : "Multiroom-Server antwortet nicht – ist snapserver gestartet?"}</li>`); return; }
  const html = rooms.map((r) => `<li class="room ${r.connected ? "" : "off"}" data-id="${esc(r.id)}">
      <div class="who"><b>${esc(r.name)}${r.self ? " (hier)" : ""}</b><small class="${r.connected ? "" : "bad"}">${esc(r.kind || "Gerät")}${r.host ? " · " + esc(r.host) : ""} · ${r.connected ? "verbunden" : "getrennt"} · Ausgleich ${num(r.latency_ms) > 0 ? "+" : ""}${num(r.latency_ms)} ms</small></div>
      <div class="vol"><button class="btn sq ${r.muted ? "on" : ""}" data-mute aria-label="Stumm">${icon(r.muted ? "voloff" : "vol")}</button><div class="hslider"></div><span class="num">${num(r.volume)}</span></div>
      <div class="ctl"><button class="btn sq" data-lat="-10" aria-label="10 ms früher">−10</button><button class="btn sq" data-lat="10" aria-label="10 ms später">+10</button><button class="btn sq" data-rename aria-label="Umbenennen">${icon("edit")}</button>${r.connected ? "" : `<button class="btn sq danger" data-forget aria-label="Vergessen">${icon("trash")}</button>`}</div>
    </li>`).join("");
  setHtml(ul, html);
  rooms.forEach((r) => {
    const li = ul.querySelector(`li[data-id="${CSS.escape(r.id)}"]`); if (!li) return;
    const sl = $(".hslider", li);
    const send = throttle((v) => api("/api/multiroom/room", { id: r.id, volume: v }).catch(() => {}), 200);
    hslider(sl, { min: 0, max: 100, step: 1, value: roomVolLive[r.id] ?? num(r.volume),
      onInput: (v) => { roomVolLive[r.id] = v; setText($(".num", li), String(v)); send(v); },
      onChange: safe(async (v) => { delete roomVolLive[r.id]; setText($(".num", li), String(v)); await api("/api/multiroom/room", { id: r.id, volume: v }); }) });
  });
  ul.onclick = safe(async (e) => {
    const li = e.target.closest("li[data-id]"); if (!li) return;
    const id = li.dataset.id, room = rooms.find((x) => x.id === id) || {};
    if (e.target.closest("[data-mute]")) { await api("/api/multiroom/room", { id, muted: !room.muted }); await loadMultiroom(); }
    else if (e.target.closest("[data-lat]")) { await api("/api/multiroom/room", { id, latency_ms: num(room.latency_ms) + Number(e.target.closest("[data-lat]").dataset.lat) }); await loadMultiroom(); }
    else if (e.target.closest("[data-rename]")) {
      const name = await window.osk.open({ title: "Name des Raums", value: room.name || "" });
      if (name === null || !name.trim()) return;
      await api("/api/multiroom/room", { id, name: name.trim() }); await loadMultiroom();
    } else if (e.target.closest("[data-forget]")) {
      if (!(await confirmDialog(`Raum „${room.name}“ aus der Liste entfernen?`, "Vergessen"))) return;
      await api("/api/multiroom/forget", { id }); await loadMultiroom();
    }
  });
}

/* --- Start ------------------------------------------------------------------------------ */
function backTarget() { return S && S.car && S.car.active ? "/car" : "/"; }
async function init() {
  renderIcons();
  $("#back").onclick = () => { location.href = backTarget(); };
  $("#tabs").onclick = (e) => { const b = e.target.closest("button[data-tab]"); if (b) showTab(b.dataset.tab); };
  bindSound(); bindSpeakers(); bindMeasure(); bindInput();
  window.addEventListener("resize", drawAll);
  setInterval(renderClock, 10000);
  try { applyState(await api("/api/state")); } catch (e) { /* kommt über den WebSocket */ }
  connect();
  await loadDsp();
  showTab((location.hash || "").replace("#", "") || "sound");
}
document.addEventListener("DOMContentLoaded", init);
