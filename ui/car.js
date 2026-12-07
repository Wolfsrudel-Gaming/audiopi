/* Soundpi Auto – Fahr-Ansicht. Reines JS, ohne Build-Schritt.
 * Leitlinie: wenige große Ziele, keine Animationen, höchstens zwei Tipps bis zu jeder Fahr-Funktion. */
"use strict";

const ICONS = {
  play: "M8 5v14l11-7z",
  pause: "M6 5h4v14H6zM14 5h4v14h-4z",
  next: "M6 18l8.5-6L6 6v12zM16 6v12h2V6h-2z",
  prev: "M6 6h2v12H6zm3.5 6l8.5 6V6z",
  mic: "M12 14a3 3 0 003-3V5a3 3 0 00-6 0v6a3 3 0 003 3zm5-3a5 5 0 01-10 0H5a7 7 0 006 6.92V21h2v-3.08A7 7 0 0019 11h-2z",
  micoff: "M19 11h-1.7c0 .74-.16 1.43-.43 2.05l1.23 1.23c.56-.98.9-2.09.9-3.28zm-4.02.17c0-.06.02-.11.02-.17V5c0-1.66-1.34-3-3-3S9 3.34 9 5v.18l5.98 5.99zM4.27 3L3 4.27l6.01 6.01V11c0 1.66 1.33 3 2.99 3 .22 0 .44-.03.65-.08l1.66 1.66c-.71.33-1.5.52-2.31.52-2.76 0-5.3-2.1-5.3-5.1H5c0 3.41 2.72 6.23 6 6.72V21h2v-3.28c.91-.13 1.77-.45 2.54-.9L19.73 21 21 19.73 4.27 3z",
  vol: "M3 9v6h4l5 5V4L7 9H3zm13.5 3A4.5 4.5 0 0014 8v8a4.5 4.5 0 002.5-4zM14 3.23v2.06a7 7 0 010 13.42v2.06A9 9 0 0014 3.23z",
  voloff: "M16.5 12A4.5 4.5 0 0014 8v2.18l2.45 2.45a4.2 4.2 0 00.05-.63zm2.5 0c0 .94-.2 1.82-.54 2.64l1.51 1.51A8.8 8.8 0 0021 12a9 9 0 00-7-8.77v2.06A7 7 0 0119 12zM4.27 3L3 4.27 7.73 9H3v6h4l5 5v-6.73l4.25 4.25c-.67.52-1.42.93-2.25 1.18v2.06a9 9 0 003.69-1.81L19.73 21 21 19.73l-9-9L4.27 3zM12 4L9.91 6.09 12 8.18V4z",
  radio: "M3.24 6.15C2.51 6.43 2 7.17 2 8v12a2 2 0 002 2h16a2 2 0 002-2V8c0-1.11-.89-2-2-2H8.3l8.26-3.34L15.88 1 3.24 6.15zM7 20a3 3 0 110-6 3 3 0 010 6zm13-8h-2v-2h-2v2H4V8h16v4z",
  library: "M4 6H2v14a2 2 0 002 2h14v-2H4V6zm16-4H8a2 2 0 00-2 2v12a2 2 0 002 2h12a2 2 0 002-2V4a2 2 0 00-2-2zm-2 5h-3v5.5a2.5 2.5 0 11-2.5-2.5c.57 0 1.08.19 1.5.51V5h4v2z",
  streaming: "M19.35 10.04A7.49 7.49 0 0012 4C9.11 4 6.6 5.64 5.35 8.04A5.994 5.994 0 000 14c0 3.31 2.69 6 6 6h13c2.76 0 5-2.24 5-5 0-2.64-2.05-4.78-4.65-4.96z",
  note: "M12 3v10.55A4 4 0 1014 17V7h4V3h-6z",
  tune: "M3 17v2h6v-2H3zM3 5v2h10V5H3zm10 16v-2h8v-2h-8v-2h-2v6h2zM7 9v2H3v2h4v2h2V9H7zm14 4v-2H11v2h10zm-6-4h2V7h4V5h-4V3h-2v6z",
  close: "M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z",
  back: "M20 11H7.83l5.59-5.59L12 4l-8 8 8 8 1.41-1.41L7.83 13H20v-2z",
  plus: "M19 13h-6v6h-2v-6H5v-2h6V5h2v6h6v2z",
  minus: "M19 13H5v-2h14v2z",
  phone: "M6.62 10.79c1.44 2.83 3.76 5.14 6.59 6.59l2.2-2.2c.27-.27.67-.36 1.02-.24 1.12.37 2.33.57 3.57.57.55 0 1 .45 1 1V20c0 .55-.45 1-1 1-9.39 0-17-7.61-17-17 0-.55.45-1 1-1h3.5c.55 0 1 .45 1 1 0 1.25.2 2.45.57 3.57.11.35.03.74-.25 1.02l-2.2 2.2z",
  bluetooth: "M17.71 7.71L12 2h-1v7.59L6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 11 14.41V22h1l5.71-5.71-4.3-4.29 4.3-4.29zM13 5.83l1.88 1.88L13 9.59V5.83zm1.88 10.46L13 18.17v-3.76l1.88 1.88z",
  wifi: "M1 9l2 2c4.97-4.97 13.03-4.97 18 0l2-2C16.93 2.93 7.08 2.93 1 9zm8 8l3 3 3-3a4.237 4.237 0 00-6 0zm-4-4l2 2a7.074 7.074 0 0110 0l2-2C15.14 9.14 8.87 9.14 5 13z",
  menu: "M3 18h18v-2H3v2zm0-5h18v-2H3v2zm0-7v2h18V6H3z",
  swap: "M6.99 11L3 15l3.99 4v-3H14v-2H6.99v-3zM21 9l-3.99-4v3H10v2h7.01v3L21 9z",
  lock: "M18 8h-1V6A5 5 0 007 6v2H6a2 2 0 00-2 2v10a2 2 0 002 2h12a2 2 0 002-2V10a2 2 0 00-2-2zm-6 9a2 2 0 110-4 2 2 0 010 4zm3.1-9H8.9V6a3.1 3.1 0 016.2 0v2z",
  star: "M12 17.27L18.18 21l-1.64-7.03L22 9.24l-7.19-.61L12 2 9.19 8.63 2 9.24l5.46 4.73L5.82 21z",
  car: "M18.92 6.01C18.72 5.42 18.16 5 17.5 5h-11c-.66 0-1.21.42-1.42 1.01L3 12v8c0 .55.45 1 1 1h1c.55 0 1-.45 1-1v-1h12v1c0 .55.45 1 1 1h1c.55 0 1-.45 1-1v-8l-2.08-5.99zM6.5 16c-.83 0-1.5-.67-1.5-1.5S5.67 13 6.5 13s1.5.67 1.5 1.5S7.33 16 6.5 16zm11 0c-.83 0-1.5-.67-1.5-1.5s.67-1.5 1.5-1.5 1.5.67 1.5 1.5-.67 1.5-1.5 1.5zM5 11l1.5-4.5h11L19 11H5z",
  apps: "M4 8h4V4H4v4zm6 12h4v-4h-4v4zm-6 0h4v-4H4v4zm0-6h4v-4H4v4zm6 0h4v-4h-4v4zm6-10v4h4V4h-4zm-6 4h4V4h-4v4zm6 6h4v-4h-4v4zm0 6h4v-4h-4v4z",
  trash: "M6 19a2 2 0 002 2h8a2 2 0 002-2V7H6v12zM19 4h-3.5l-1-1h-5l-1 1H5v2h14V4z",
};

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
function icon(name) {
  return `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${ICONS[name] || ""}"/></svg>`;
}
function renderIcons(root = document) {
  $$("i[data-icon]", root).forEach((el) => { el.outerHTML = icon(el.dataset.icon); });
}
function setIcon(btn, name) {
  if (btn.dataset.shown === name) return;
  btn.dataset.shown = name;
  const svg = $("svg", btn);
  if (svg) svg.outerHTML = icon(name); else btn.insertAdjacentHTML("afterbegin", icon(name));
}
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function setText(el, text) { if (el.textContent !== text) el.textContent = text; }
function setHtml(el, html) { if (el.dataset.html !== html) { el.dataset.html = html; el.innerHTML = html; } }

/* --- API ------------------------------------------------------------------------- */
async function api(path, data, method) {
  const opts = { method: method || (data === undefined ? "GET" : "POST"), headers: {} };
  if (data !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(data); }
  const res = await fetch(path, opts);
  let body = null;
  try { body = await res.json(); } catch (e) { /* keine JSON-Antwort */ }
  if (!res.ok) throw new Error((body && (body.error || body.message)) || res.statusText || "Fehler");
  return body || {};
}
let toastTimer;
function toast(msg) {
  const t = $("#toast");
  t.textContent = msg; t.classList.remove("hidden");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.add("hidden"), 2600);
}
const safe = (fn) => async (...a) => { try { return await fn(...a); } catch (e) { toast(e.message || "Fehler"); } };

function confirmDialog(text, yes = "Ja") {
  return new Promise((resolve) => {
    const d = $("#confirm");
    $("#confirm-text").textContent = text;
    $("#confirm-yes").textContent = yes;
    d.classList.remove("hidden");
    const done = (v) => { d.classList.add("hidden"); resolve(v); };
    $("#confirm-yes").onclick = () => done(true);
    $("#confirm-no").onclick = () => done(false);
  });
}

/* --- Zustand ----------------------------------------------------------------------- */
let S = null;               // letzter Zustand vom Server
let connected = false;      // Websocket steht
let clockOffset = 0;        // Serverzeit - lokale Zeit
let limitedSeen = null;     // letzter Zählerstand der Übersteuerungen
let limitedUntil = 0;       // so lange den Hinweis zeigen
let voiceUntil = 0;         // Antwort des Sprachassistenten noch kurz stehen lassen

const car = () => (S && S.car) || {};
const dsp = () => (S && S.dsp) || null;
const net = () => (S && S.network) || null;
const now = () => (S && S.now) || {};
const driving = () => !!car().driving;

function connect() {
  let ws;
  try {
    ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  } catch (e) { setTimeout(connect, 3000); return; }
  ws.onopen = () => { connected = true; renderNotice(); };
  ws.onmessage = (ev) => {
    let msg;
    try { msg = JSON.parse(ev.data); } catch (e) { return; }
    if (msg && msg.type === "state") applyState(msg);
  };
  ws.onclose = () => {
    connected = false;
    renderNotice();
    setTimeout(connect, 1500);
  };
  ws.onerror = () => { try { ws.close(); } catch (e) { /* schon zu */ } };
}

function applyState(st) {
  if (st.kids && st.kids.enabled) { location.replace("/kids"); return; }
  const wasDriving = S ? driving() : null;
  S = st;
  if (typeof st.server_time === "number") clockOffset = st.server_time - Date.now() / 1000;
  const d = dsp();
  if (d) {
    const count = (Number(d.limited) || 0) + (Number(d.clipped) || 0);
    if (limitedSeen !== null ? count > limitedSeen : count > 0) limitedUntil = Date.now() + 10000;
    limitedSeen = count;
  }
  const v = st.voice || {};
  if (v.state && v.state !== "idle") voiceUntil = Date.now() + 2500;
  // Fahrsperre greift: offene Stand-Seiten schließen
  if (wasDriving === false && driving()) {
    if (window.osk) window.osk.close();
    $("#confirm").classList.add("hidden");
    if (!$("#menu").classList.contains("hidden")) showPage("home");
  }
  render();
}

function render() {
  if (!S) return;
  renderTheme();
  renderClock();
  renderStatus();
  renderNow();
  renderVolume();
  renderFavs();
  renderNotice();
  renderCall();
  renderPresets();
  renderMenu();
}

/* --- Tag / Nacht ---------------------------------------------------------------------- */
function themeNow() {
  const c = car();
  if (c.theme_now === "day" || c.theme_now === "night") return c.theme_now;
  if (c.theme === "day" || c.theme === "night") return c.theme;
  if (typeof c.night === "boolean") return c.night ? "night" : "day";
  return "night";
}
function renderTheme() {
  const t = themeNow();
  const root = document.documentElement;
  if (root.dataset.theme !== t) root.dataset.theme = t;
}

/* --- Kopfzeile ------------------------------------------------------------------------- */
function renderClock() {
  const d = new Date(Date.now() + clockOffset * 1000);
  setText($("#clock"), `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`);
}
function renderStatus() {
  const n = net();
  const el = $("#net");
  el.classList.toggle("hidden", !n);
  if (n) {
    el.classList.toggle("on", !!n.online && !n.metered);
    el.classList.toggle("warn", !!n.online && !!n.metered);
    el.classList.toggle("off", !n.online);
    setText($("#net-text"), !n.online ? "Offline" : n.metered ? "Getaktet" : n.ssid || (n.kind === "ethernet" ? "Kabel" : "Online"));
  }
  const bt = S.bluetooth;
  const b = $("#bt");
  b.classList.toggle("hidden", !bt || bt.available === false);
  if (bt) {
    const dev = (bt.devices || []).filter((x) => x.connected);
    b.classList.toggle("on", dev.length > 0);
    b.classList.toggle("warn", !!bt.pairing);
    setText($("#bt-text"), bt.pairing ? "Koppeln …" : dev.length ? dev[0].name || "" : "");
  }
  const v = S.voice || {};
  const mic = $("#mic");
  mic.classList.toggle("busy", ["listening", "thinking", "speaking"].includes(v.state));
  mic.classList.toggle("off", !!S.mic_muted);
  setIcon(mic, S.mic_muted ? "micoff" : "mic");
  $("#btn-sound").classList.toggle("hidden", !dsp());
}

/* --- Jetzt läuft ------------------------------------------------------------------------ */
const SOURCE_LABEL = { mpd: "Musik", airplay: "AirPlay", spotify: "Spotify Connect", bluetooth: "Bluetooth", ma: "Streaming", demo: "Demo" };
const KIND_LABEL = { radio: "Radio", library: "Musik", streaming: "Streaming", bluetooth: "Bluetooth", airplay: "AirPlay", spotify: "Spotify Connect" };

function sourceLabel(n) {
  if (!n.source) return "";
  let label = n.kind === "radio" ? "Radio" : SOURCE_LABEL[n.source] || n.label || KIND_LABEL[n.kind] || "";
  if (n.kind === "radio" && n.station && n.title && n.title !== n.station) label += ` · ${n.station}`;
  else if (n.client) label += ` · ${n.client}`;
  return label;
}
function renderNow() {
  const n = now();
  const active = n.source && n.status !== "stop" && (n.title || n.album || n.station);
  const isRadio = n.kind === "radio";
  setText($("#source"), active ? sourceLabel(n) : "");
  setText($("#title"), active ? n.title || n.station || n.album || "" : "Nichts läuft");
  setText($("#artist"), active ? n.artist || (isRadio ? "" : n.album) || "" : "Favorit antippen oder „Quelle“ wählen");

  const img = $("#cover-img"), fb = $("#cover-fallback");
  if (active && n.cover) {
    if (img.dataset.src !== n.cover) { img.dataset.src = n.cover; img.src = n.cover; }
    img.classList.remove("hidden"); fb.classList.add("hidden");
  } else {
    img.classList.add("hidden"); fb.classList.remove("hidden");
    setIcon(fb, isRadio ? "radio" : n.source === "bluetooth" ? "bluetooth" : "note");
  }

  const caps = new Set(n.caps || []);
  setIcon($("#play"), n.status === "play" ? "pause" : "play");
  $("#play").disabled = !!n.source && !caps.has("pause") && !caps.has("play");
  $("#prev").disabled = !caps.has("prev") || isRadio;
  $("#next").disabled = !caps.has("next") || isRadio;
}

/* --- Lautstärke ----------------------------------------------------------------------- */
function renderVolume() {
  const v = Math.max(0, Math.min(100, Number(S.volume) || 0));
  $(".volume").classList.toggle("muted", !!S.muted);
  setText($("#vol-val"), S.muted ? "Stumm" : String(v));
  $("#vol-fill").style.width = `${v}%`;
  setIcon($("#vol-mute"), S.muted ? "voloff" : "vol");
  setText($("span", $("#vol-mute")), S.muted ? "Ton an" : "Stumm");
}

/* --- Favoriten ------------------------------------------------------------------------- */
const FAV_ICON = { radio: "radio", library: "library", streaming: "streaming" };
function favorites() {
  const f = car().favorites;
  return Array.isArray(f) ? f.filter((x) => x && typeof x === "object").slice(0, 6) : [];
}
function renderFavs() {
  const favs = favorites();
  let html;
  if (!favs.length) {
    html = `<div class="favs-empty">Noch keine Favoriten – im Stand unter Menü › Favoriten anlegen</div>`;
  } else {
    html = favs.map((f, i) => `<button class="fav" data-index="${i}">${icon(FAV_ICON[f.kind] || "note")}<span>${esc(f.label || f.ref || "")}</span></button>`).join("");
  }
  setHtml($("#favs"), html);
}

/* --- Hinweisleiste ----------------------------------------------------------------------- */
function fmtLeft(s) {
  s = Math.max(0, Math.round(s));
  return s >= 90 ? `${Math.round(s / 60)} Min.` : `${s} s`;
}
function notice() {
  const c = car(), d = dsp(), n = net(), v = (S && S.voice) || {};
  if (!connected) return { text: "Keine Verbindung zu Soundpi – verbinde neu …" };
  if (!S) return null;
  if (["listening", "thinking", "speaking"].includes(v.state)) {
    const text = v.state === "listening" ? v.partial || "Ich höre …" : [v.text, v.reply].filter(Boolean).join(" – ") || "…";
    return { text, voice: true };
  }
  if (Date.now() < voiceUntil && v.reply) return { text: v.reply, voice: true };
  if (S.car && c.ignition === false) {
    const left = typeof c.shutdown_in === "number" ? `Zündung aus – schaltet in ${fmtLeft(c.shutdown_in)} ab` : "Zündung aus";
    return { text: left, action: "extend", label: "Länger an" };
  }
  if (typeof c.shutdown_in === "number") return { text: `Schaltet in ${fmtLeft(c.shutdown_in)} ab`, action: "extend", label: "Länger an" };
  if (S.car && c.daemon === false && !c.manual) return { text: "Fahrzeug-Dienst antwortet nicht – Zündung und Tasten ohne Funktion" };
  if (d && (d.available === false || d.state === "offline")) return { text: "Klangprozessor nicht verbunden – kein Ton möglich" };
  if (d && Date.now() < limitedUntil) return { text: "Übersteuerung – Lautstärke oder Bass zurücknehmen" };
  if (n && n.online === false) return { text: "Offline – Radio und Streaming gehen nicht, Musik vom Gerät schon" };
  return null;
}
function renderNotice() {
  const el = $("#notice");
  const n = notice();
  el.classList.toggle("hidden", !n);
  $(".drive").classList.toggle("tight", !!n);
  if (!n) return;
  el.classList.toggle("voice", !!n.voice);
  setText($("#notice-text"), n.text);
  const btn = $("#notice-btn");
  btn.classList.toggle("hidden", !n.action);
  if (n.action) { setText(btn, n.label); btn.dataset.action = n.action; }
}

/* --- Klang-Presets ---------------------------------------------------------------------- */
let presets = null;
async function loadPresets() {
  try {
    const r = await api("/api/dsp");
    presets = Array.isArray(r.presets) ? r.presets : [];
  } catch (e) { presets = presets || []; }
  renderPresets();
}
function renderPresets() {
  const box = $("#presets");
  if ($("#sound").classList.contains("hidden")) return;
  const d = dsp();
  if (!d) { setHtml(box, `<p class="presets-empty">Klangprozessor ist nicht eingeschaltet.</p>`); return; }
  if (presets === null) { setHtml(box, `<p class="presets-empty">Lade …</p>`); return; }
  if (!presets.length) { setHtml(box, `<p class="presets-empty">Keine Presets vorhanden.</p>`); return; }
  const shown = presets.slice(0, 12);
  box.classList.toggle("many", shown.length > 6);
  setHtml(box, shown.map((p) => `<button class="preset ${p.name === d.preset ? "active" : ""}" data-name="${esc(p.name)}">${esc(p.label || p.name)}</button>`).join(""));
}

/* --- Menü ----------------------------------------------------------------------------------- */
const PAGE_TITLE = { home: "Menü", wifi: "WLAN", bt: "Bluetooth", favs: "Favoriten", vehicle: "Fahrzeug" };
let page = "home";
function openSheet(id) { $$(".sheet").forEach((s) => s.classList.toggle("hidden", s.id !== id)); }
function closeSheets() { $$(".sheet").forEach((s) => s.classList.add("hidden")); cancelHold(); }
function showPage(p) {
  if (p !== "home" && driving()) p = "home";
  page = p;
  $$("#menu .page").forEach((el) => el.classList.toggle("hidden", el.dataset.page !== p));
  $("#menu-title").textContent = PAGE_TITLE[p];
  $("#menu-back").classList.toggle("hidden", p === "home");
  if (p === "wifi") { wifiSelected = null; loadWifi(true); }
  if (p === "favs") { favSlot = null; loadFavSources(); }
  renderMenu();
}
function renderMenu() {
  if ($("#menu").classList.contains("hidden")) return;
  const c = car(), locked = driving();
  if (locked && page !== "home") { showPage("home"); return; }
  $$("#theme button").forEach((b) => b.classList.toggle("active", b.dataset.theme === (c.theme || "auto")));
  $("#theme").closest(".row").classList.toggle("hidden", !S.car);
  $("#locked").classList.toggle("hidden", !locked);
  $("#tiles").classList.toggle("hidden", locked);
  if (!locked) {
    const n = net(), bt = S.bluetooth;
    $("[data-go=wifi]").classList.toggle("hidden", !n);
    setText($("#t-wifi"), !n ? "" : !n.online ? "offline" : (n.ssid || "verbunden") + (n.metered ? " · getaktet" : ""));
    $("[data-go=bt]").classList.toggle("hidden", !bt || bt.available === false);
    const dev = bt ? (bt.devices || []).filter((x) => x.connected) : [];
    setText($("#t-bt"), dev.length ? dev[0].name || "verbunden" : "nicht verbunden");
    $("[data-go=favs]").classList.toggle("hidden", !S.car);
    $("[data-go=vehicle]").classList.toggle("hidden", !S.car);
    setText($("#t-vehicle"), c.ignition === false ? "Zündung aus" : "Zündung an");
    $("#link-sound").classList.toggle("hidden", !dsp());
    $("#relock").classList.toggle("hidden", !c.locked);
    $("#leave-car").classList.toggle("hidden", !c.manual);
  }
  if (page === "wifi") renderWifi();
  if (page === "bt") renderBluetooth();
  if (page === "favs") renderFavEdit();
  if (page === "vehicle") renderVehicle();
}

/* Entsperren: 2 s halten, dann bestätigen. Zählt in Schritten herunter (keine Animation). */
const HOLD_MS = 2000;
let holdTimer = null, holdTick = null;
function cancelHold() {
  clearTimeout(holdTimer); clearInterval(holdTick); holdTimer = holdTick = null;
  $("#unlock").classList.remove("holding");
  $("#unlock-text").textContent = "Beifahrer bedient – 2 Sekunden halten";
}
function startHold() {
  cancelHold();
  const start = Date.now();
  const paint = () => {
    const left = Math.max(1, Math.ceil((HOLD_MS - (Date.now() - start)) / 1000));
    $("#unlock-text").textContent = `Weiter halten … ${left}`;
  };
  $("#unlock").classList.add("holding");
  paint();
  holdTick = setInterval(paint, 250);
  holdTimer = setTimeout(safe(async () => {
    cancelHold();
    const ok = await confirmDialog("Bedient der Beifahrer oder steht das Fahrzeug? Der Fahrer achtet auf die Straße.", "Ja, entsperren");
    if (!ok) return;
    await api("/api/car/unlock", { confirm: true });
    toast("Entsperrt – sperrt sich nach 10 Minuten oder beim nächsten Start wieder");
  }), HOLD_MS);
}

/* --- WLAN ------------------------------------------------------------------------------------ */
let wifiNets = null, wifiSaved = [], wifiSelected = null, wifiBusy = false, wifiProblem = "";
async function loadWifi(scan) {
  wifiBusy = true; renderWifi();
  try {
    const info = await api("/api/network");
    wifiSaved = Array.isArray(info.saved) ? info.saved : [];
    wifiProblem = info.ok === false ? info.message || "WLAN-Verwaltung nicht verfügbar" : "";
    if (scan && !wifiProblem) {
      const list = await api("/api/network/scan");
      wifiNets = Array.isArray(list) ? list : [];
      if (!Array.isArray(list) && list.message) wifiProblem = list.message;
    }
  } catch (e) { wifiProblem = e.message || "WLAN-Verwaltung nicht verfügbar"; }
  wifiBusy = false;
  renderWifi();
}
function savedFor(ssid) { return wifiSaved.find((s) => s.ssid === ssid || s.name === ssid) || null; }
function wifiRows() {
  // gesuchte Netze, dazu gespeicherte, die gerade nicht in Reichweite sind
  const rows = (wifiNets || []).map((n) => ({ ...n, saved: n.saved || !!savedFor(n.ssid) }));
  for (const s of wifiSaved) {
    if (!rows.some((r) => r.ssid === s.ssid)) rows.push({ ssid: s.ssid || s.name, signal: null, secure: true, saved: true, active: !!s.active, away: true });
  }
  return rows;
}
function renderWifi() {
  const n = net();
  setText($("#wifi-status"), wifiProblem || (wifiBusy ? "Suche Netze …" : !n ? "" : n.online ? `Verbunden: ${n.ssid || n.kind || "ja"}` : "Nicht verbunden"));
  $("#wifi-scan").disabled = wifiBusy;
  const rows = wifiRows();
  setHtml($("#wifi-list"), rows.length ? rows.map((r) => {
    const s = savedFor(r.ssid);
    const info = [r.active ? "verbunden" : r.saved ? "gespeichert" : r.secure ? "gesichert" : "offen",
      s && s.metered ? "getaktet" : "", r.away ? "nicht in Reichweite" : r.signal != null ? `${r.signal} %` : ""].filter(Boolean).join(" · ");
    return `<li class="${r.active ? "active" : ""} ${r.ssid === wifiSelected ? "selected" : ""}" data-ssid="${esc(r.ssid)}"><span class="name">${esc(r.ssid)}</span><small>${esc(info)}</small></li>`;
  }).join("") : `<li class="empty">${wifiBusy ? "Suche …" : "Keine Netze gefunden"}</li>`);

  const row = rows.find((r) => r.ssid === wifiSelected);
  let html;
  if (!row) {
    html = `<h3>WLAN</h3><p>Netz antippen, um es zu verbinden. „Getaktet“ heißt: Handy-Hotspot mit begrenztem Datenvolumen – Soundpi lädt dann keine Updates.</p>`;
  } else {
    const s = savedFor(row.ssid);
    html = `<h3>${esc(row.ssid)}</h3>
      <p>${row.active ? "Verbunden" : s ? "Gespeichert" : row.secure ? "Gesichert – Passwort nötig" : "Offenes Netz"}</p>
      ${row.active || row.away ? "" : `<button class="btn accent" data-wifi="connect">Verbinden</button>`}
      ${s ? `<button class="btn ${s.metered ? "on" : ""}" data-wifi="metered">Getaktet: ${s.metered ? "an" : "aus"}</button>
             <div class="gap"></div><button class="btn danger" data-wifi="forget">Netz vergessen</button>` : ""}`;
  }
  setHtml($("#wifi-detail"), html);
}
async function wifiAction(action) {
  const rows = wifiRows();
  const row = rows.find((r) => r.ssid === wifiSelected);
  if (!row) return;
  const s = savedFor(row.ssid);
  if (action === "connect") {
    const body = { ssid: row.ssid };
    if (!s && row.secure) {
      const pw = await window.osk.open({ title: `Passwort für „${row.ssid}“`, value: "", password: true });
      if (pw === null) return;
      if (pw.length < 8) { toast("WLAN-Passwörter haben mindestens 8 Zeichen"); return; }
      body.password = pw;
    }
    toast(`Verbinde mit ${row.ssid} …`);
    const r = await api("/api/network/connect", body);
    toast(r.message || (r.ok ? "Verbunden" : "Verbinden fehlgeschlagen"));
  } else if (action === "metered" && s) {
    const r = await api("/api/network/metered", { name: s.name, metered: !s.metered });
    if (r.ok === false) toast(r.message || "Ändern fehlgeschlagen");
  } else if (action === "forget" && s) {
    if (!(await confirmDialog(`„${row.ssid}“ vergessen?`, "Vergessen"))) return;
    const r = await api("/api/network/forget", { name: s.name });
    if (r.ok === false) toast(r.message || "Vergessen fehlgeschlagen"); else wifiSelected = null;
  }
  await loadWifi(action !== "metered");
}

/* --- Bluetooth -------------------------------------------------------------------------------- */
let pairTimer = null;
function btIsOutput(path) { const o = S && S.bt_output; return !!(o && o.active && o.device && o.device.path === path); }
function renderBluetooth() {
  const bt = S.bluetooth;
  if (!bt) return;
  const dev = bt.devices || [];
  const on = dev.filter((d) => d.connected);
  setText($("#bt-status"), bt.available === false ? bt.status || "Bluetooth nicht verfügbar"
    : bt.pairing ? `Jetzt am Handy unter Bluetooth „${bt.name || "Soundpi"}“ wählen.`
    : bt.pairing_with ? "Kopplung läuft …"
    : bt.scanning ? "Suche läuft – Lautsprecher in den Kopplungsmodus bringen."
    : on.length ? `Verbunden mit ${on.map((d) => d.name).join(", ")}.` : "Bereit. Handy: „Handy koppeln“. Lautsprecher: Kopplungsmodus, dann „Lautsprecher suchen“.");
  const btn = $("#bt-pair");
  btn.classList.toggle("on", !!bt.pairing);
  btn.disabled = bt.available === false;
  setText($("span", btn), bt.pairing ? `Sichtbar (${bt.pairing_left || 0} s) – beenden` : "Handy koppeln");
  const scan = $("#bt-scan");
  scan.disabled = bt.available === false || !!bt.scanning;
  setText($("span", scan), bt.scanning ? `Suche (${bt.scan_left || 0} s)` : "Lautsprecher suchen");
  const out = S.bt_output;
  setText($("#bt-out"), !out || out.available === false ? "" : out.active
    ? `Ton geht an ${(out.device && out.device.name) || "Bluetooth-Lautsprecher"}${out.running ? "" : " (verbinde …)"}` : "");
  const found = bt.found || [];
  const rows = dev.map((d) => {
    const isOut = btIsOutput(d.path);
    const outBtn = d.kind === "speaker" && out && out.available !== false
      ? `<button class="btn ${isOut ? "on" : ""}" data-bt="output" data-path="${esc(d.path)}">${isOut ? "Ausgang aus" : "Ausgang"}</button>` : "";
    return `<li class="${d.connected ? "active" : ""}"><span class="name">${esc(d.name || "Gerät")}</span>${outBtn}
    ${d.connected ? `<button class="btn" data-bt="disconnect" data-path="${esc(d.path)}">Trennen</button>`
                  : `<button class="btn" data-bt="connect" data-path="${esc(d.path)}">Verbinden</button><button class="btn danger" data-bt="forget" data-path="${esc(d.path)}">Entfernen</button>`}</li>`;
  }).concat(found.map((d) => `<li class="found"><span class="name">${esc(d.name)}</span><small>gefunden</small>
    <button class="btn accent" data-bt="pair" data-path="${esc(d.path)}">Koppeln</button></li>`));
  setHtml($("#bt-devices"), rows.length ? rows.join("") : `<li class="empty">Noch kein Gerät gekoppelt</li>`);
  clearTimeout(pairTimer);
  if (bt.pairing || bt.scanning) pairTimer = setTimeout(() => {
    const b = S && S.bluetooth;
    if (!b) return;
    b.pairing_left = Math.max(0, (b.pairing_left || 0) - 1);
    b.pairing = b.pairing_left > 0;
    b.scan_left = Math.max(0, (b.scan_left || 0) - 1);
    b.scanning = b.scan_left > 0;
    renderStatus(); renderMenu();
  }, 1000);
}

/* --- Telefonat (Freisprechen) ----------------------------------------------------------------- */
let callTimer = null;
const CALL_TITLE = { incoming: "Eingehender Anruf", outgoing: "Anruf wird aufgebaut …", active: "Telefonat" };
function renderCall() {
  const c = S && S.call;
  const live = !!(c && c.status && c.status !== "idle");
  const box = $("#call");
  clearTimeout(callTimer);
  box.classList.toggle("hidden", !live);
  if (!live) return;
  box.dataset.status = c.status;
  setText($("#call-title"), CALL_TITLE[c.status] || "Anruf");
  const who = [c.name, c.number].filter(Boolean).join(" · ") || "Unbekannte Nummer";
  const dur = c.status === "active" && c.since ? ` · ${fmtLeft(Math.max(0, Date.now() / 1000 + clockOffset - c.since))}` : "";
  setText($("#call-sub"), `${who}${dur}`);
  $("#call-answer").classList.toggle("hidden", c.status !== "incoming");
  setText($("#call-hangup"), c.status === "incoming" ? "Ablehnen" : "Auflegen");
  if (c.status === "active") callTimer = setTimeout(renderCall, 1000);
}

/* --- Favoriten bearbeiten --------------------------------------------------------------------- */
let favSlot = null;                 // gewählter Platz (0…5) oder null
let favSources = { radio: [], library: [] };
async function loadFavSources() {
  const [radio, lists] = await Promise.all([
    api("/api/radio").catch(() => []),
    api("/api/library/playlists").catch(() => []),
  ]);
  favSources = {
    radio: Array.isArray(radio) ? radio.map((r) => (r && r.name) || "").filter(Boolean) : [],
    library: Array.isArray(lists) ? lists.filter((x) => typeof x === "string") : [],
  };
  renderFavEdit();
}
/* Was gerade läuft, als Favorit – soweit der Zustand genug verrät (Sender, Streaming-URI). */
function currentAsFavorite() {
  const n = now();
  if (n.kind === "radio" && (n.station || S.station)) {
    const name = n.station || S.station;
    return { kind: "radio", label: name, ref: name };
  }
  if (n.uri && typeof n.uri === "string") return { kind: "streaming", label: n.album || n.title || "Streaming", ref: n.uri };
  if (n.playlist && typeof n.playlist === "string") return { kind: "library", label: n.playlist, ref: n.playlist };
  return null;
}
function renderFavEdit() {
  const favs = favorites();
  const slots = [];
  for (let i = 0; i < 6; i++) {
    const f = favs[i];
    // Plätze werden lückenlos gespeichert: nur belegte und der nächste freie sind wählbar
    const usable = i <= favs.length;
    slots.push(`<div class="slot ${f ? "" : "empty"} ${favSlot === i ? "selected" : ""}">
      <button class="pick-slot" data-slot="${i}" ${usable ? "" : "disabled"}><span class="num">${i + 1}</span><span class="name">${esc(f ? f.label || f.ref : usable ? "frei – antippen" : "frei")}</span></button>
      ${f ? `<button class="del" data-del="${i}" aria-label="Favorit ${i + 1} löschen">${icon("trash")}</button>` : ""}</div>`);
  }
  setHtml($("#fav-slots"), slots.join(""));
  const pick = $("#fav-pick");
  pick.classList.toggle("hidden", favSlot === null);
  setText($("#fav-hint"), favSlot === null ? "Platz antippen, dann Sender oder Playlist wählen. Papierkorb löscht den Platz."
    : `Platz ${favSlot + 1}: Was soll hier liegen?`);
  if (favSlot === null) return;
  const cur = currentAsFavorite();
  const btn = (f, cls = "") => `<button class="${cls}" data-fav="${esc(JSON.stringify(f))}">${esc(cls ? `Läuft gerade: ${f.label}` : f.label)}</button>`;
  let html = cur ? btn(cur, "current") : "";
  if (favSources.radio.length) html += `<h4>Radio</h4>` + favSources.radio.map((name) => btn({ kind: "radio", label: name, ref: name })).join("");
  if (favSources.library.length) html += `<h4>Playlists</h4>` + favSources.library.map((name) => btn({ kind: "library", label: name, ref: name })).join("");
  if (!html) html = `<h4>Keine Sender oder Playlists gefunden</h4>`;
  setHtml(pick, html);
}
async function saveFavorites(list) {
  await api("/api/car/favorites", { favorites: list.map((f) => ({ kind: f.kind, label: f.label, ref: f.ref })) });
}

/* --- Fahrzeug --------------------------------------------------------------------------------- */
function renderVehicle() {
  const c = car(), d = dsp();
  const yes = (v, a, b) => (v == null ? `<b>–</b>` : v ? `<b class="ok">${a}</b>` : `<b class="bad">${b}</b>`);
  const rows = [
    ["Zündung", yes(c.ignition, "an", "aus")],
    [c.manual ? "Betrieb" : "Fahrzeug-Dienst", c.manual ? "<b>Handbetrieb (Koffer)</b>" : yes(c.daemon, "läuft", "antwortet nicht")],
    ["Verstärker", yes(c.amp, "an", "aus")],
    ["Fahrsperre", `<b>${c.locked ? (c.driving ? "aktiv" : "aufgehoben") : "abgeschaltet"}</b>`],
  ];
  if (typeof c.speed_kmh === "number") rows.push(["Geschwindigkeit", `<b>${Math.round(c.speed_kmh)} km/h</b>`]);
  const temp = [c.temp, c.temperature, S.temp].find((t) => typeof t === "number");
  if (temp !== undefined) rows.push(["Temperatur", `<b class="${temp >= 75 ? "bad" : ""}">${Math.round(temp)} °C</b>`]);
  if (d) rows.push(["Klangprozessor", yes(d.available !== false && d.state !== "offline", d.state || "läuft", "nicht verbunden")]);
  setHtml($("#vehicle-list"), rows.map(([k, v]) => `<li><span class="name">${k}</span>${v}</li>`).join(""));
  setText($("#extend-info"), typeof c.shutdown_in === "number"
    ? `Zündung ist aus. Soundpi fährt in ${fmtLeft(c.shutdown_in)} herunter.`
    : c.ignition === false ? "Zündung ist aus." : "Nach Zündung aus läuft Soundpi kurz weiter und fährt dann sauber herunter. Hier lässt sich der Nachlauf verlängern.");
}

/* --- Bedienung --------------------------------------------------------------------------------- */
function init() {
  renderIcons();

  // Fahr-Ansicht
  $("#play").onclick = safe(() => api("/api/player/toggle", {}));
  $("#next").onclick = safe(() => api("/api/player/next", {}));
  $("#prev").onclick = safe(() => api("/api/player/prev", {}));
  $("#vol-up").onclick = safe(() => api("/api/volume", { delta: 5 }));
  $("#vol-down").onclick = safe(() => api("/api/volume", { delta: -5 }));
  $("#vol-mute").onclick = safe(() => api("/api/volume", { muted: !(S && S.muted) }));
  $("#mic").onclick = safe(async () => {
    if (S && S.mic_muted) { toast("Mikrofon ist aus"); return; }
    const r = await api("/api/voice/ptt", {});
    if (!r.ok) toast(r.reason || "Sprachsteuerung nicht verfügbar");
  });
  $("#btn-source").onclick = safe(async () => {
    const r = await api("/api/car/source", { dir: 1 });
    toast(r.ok ? `Quelle: ${KIND_LABEL[r.source] || r.source}` : "Keine andere Quelle verfügbar");
  });
  $("#favs").addEventListener("click", safe(async (e) => {
    const b = e.target.closest(".fav"); if (!b) return;
    const r = await api("/api/car/favorites/play", { index: Number(b.dataset.index) });
    if (!r.ok) toast("Favorit gerade nicht abspielbar");
  }));
  $("#notice-btn").onclick = safe(async () => {
    if ($("#notice-btn").dataset.action !== "extend") return;
    const r = await api("/api/car/extend", {});
    toast(r.extend ? `Bleibt ${fmtLeft(r.extend)} länger an` : "Bleibt länger an");
  });

  // Klang
  $("#btn-sound").onclick = () => { openSheet("sound"); renderPresets(); loadPresets(); };
  $("#presets").addEventListener("click", safe(async (e) => {
    const b = e.target.closest(".preset"); if (!b) return;
    await api("/api/dsp/preset", { name: b.dataset.name });
    closeSheets();
    toast(`Klang: ${b.textContent}`);
  }));

  // Menü
  $("#btn-menu").onclick = () => { openSheet("menu"); showPage("home"); };
  $$("[data-close]").forEach((b) => { b.onclick = closeSheets; });
  $("#menu-back").onclick = () => {
    if (page === "favs" && favSlot !== null) { favSlot = null; renderFavEdit(); return; }
    showPage("home");
  };
  $("#theme").addEventListener("click", safe(async (e) => {
    const b = e.target.closest("[data-theme]"); if (!b) return;
    await api("/api/car/theme", { theme: b.dataset.theme });
  }));
  const unlock = $("#unlock");
  unlock.addEventListener("pointerdown", (e) => { e.preventDefault(); startHold(); });
  for (const ev of ["pointerup", "pointerleave", "pointercancel"]) unlock.addEventListener(ev, () => { if (holdTimer) cancelHold(); });
  unlock.addEventListener("contextmenu", (e) => e.preventDefault());
  $("#tiles").addEventListener("click", (e) => {
    const b = e.target.closest("[data-go]"); if (b) showPage(b.dataset.go);
  });
  $("#relock").onclick = safe(async () => { await api("/api/car/lock", {}); closeSheets(); });
  $("#leave-car").onclick = safe(async () => { await api("/api/car/mode", { active: false }); location.replace("/"); });

  // WLAN
  $("#wifi-scan").onclick = () => loadWifi(true);
  $("#wifi-list").addEventListener("click", (e) => {
    const li = e.target.closest("li[data-ssid]"); if (!li) return;
    wifiSelected = li.dataset.ssid; renderWifi();
  });
  $("#wifi-detail").addEventListener("click", safe(async (e) => {
    const b = e.target.closest("[data-wifi]"); if (b) await wifiAction(b.dataset.wifi);
  }));

  // Bluetooth
  $("#bt-pair").onclick = safe(async () => {
    const on = !(S && S.bluetooth && S.bluetooth.pairing);
    await api("/api/bluetooth/pairing", { on });
  });
  $("#bt-scan").onclick = safe(async () => { await api("/api/bluetooth/scan", { seconds: 15 }); });
  $("#bt-devices").addEventListener("click", safe(async (e) => {
    const b = e.target.closest("[data-bt]"); if (!b) return;
    const act = b.dataset.bt, path = b.dataset.path;
    if (act === "forget" && !(await confirmDialog("Gerät entfernen?", "Entfernen"))) return;
    if (act === "pair" || act === "connect") { toast("Verbinde …"); await api("/api/bluetooth/pair", { path }); return; }
    if (act === "output") { await api("/api/bluetooth/output", { path: btIsOutput(path) ? null : path }); return; }
    await api(`/api/bluetooth/${act}`, { path });
  }));
  // Telefonat
  $("#call-answer").onclick = safe(async () => { const r = await api("/api/call/answer", {}); if (r && r.ok === false) toast(r.message || "Nicht möglich"); });
  $("#call-hangup").onclick = safe(async () => { const r = await api("/api/call/hangup", {}); if (r && r.ok === false) toast(r.message || "Nicht möglich"); });

  // Favoriten bearbeiten
  $("#fav-slots").addEventListener("click", safe(async (e) => {
    const del = e.target.closest("[data-del]");
    if (del) {
      const list = favorites(); list.splice(Number(del.dataset.del), 1);
      favSlot = null;
      await saveFavorites(list);
      return;
    }
    const s = e.target.closest("[data-slot]");
    if (s && !s.disabled) { favSlot = favSlot === Number(s.dataset.slot) ? null : Number(s.dataset.slot); renderFavEdit(); }
  }));
  $("#fav-pick").addEventListener("click", safe(async (e) => {
    const b = e.target.closest("[data-fav]"); if (!b || favSlot === null) return;
    const list = favorites();
    list[Math.min(favSlot, list.length)] = JSON.parse(b.dataset.fav);
    favSlot = null;
    await saveFavorites(list);
    toast("Favorit gespeichert");
  }));

  // Fahrzeug
  $("#extend").onclick = safe(async () => {
    const r = await api("/api/car/extend", {});
    toast(r.extend ? `Bleibt ${fmtLeft(r.extend)} länger an` : "Bleibt länger an");
  });

  // Berührungen melden (Ruhe-Erkennung für Updates), höchstens alle 20 s
  let lastPing = 0;
  document.addEventListener("pointerdown", () => {
    if (Date.now() - lastPing < 20000) return;
    lastPing = Date.now();
    fetch("/api/activity", { method: "POST" }).catch(() => {});
  }, true);
  document.addEventListener("contextmenu", (e) => e.preventDefault());

  setInterval(() => { renderClock(); renderNotice(); }, 1000);
  renderNotice();
  renderCall();
  connect();
  // Falls der Websocket hängt: Zustand einmal direkt holen
  api("/api/state").then((st) => { if (!S && st && st.type === "state") applyState(st); }).catch(() => {});
}

init();
