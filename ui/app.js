/* Soundpi – Touch-Oberfläche. Reines JS, ohne Build-Schritt. */
"use strict";

const ICONS = {
  play: "M8 5v14l11-7z",
  pause: "M6 5h4v14H6zM14 5h4v14h-4z",
  next: "M6 18l8.5-6L6 6v12zM16 6v12h2V6h-2z",
  prev: "M6 6h2v12H6zm3.5 6l8.5 6V6z",
  stop: "M6 6h12v12H6z",
  mic: "M12 14a3 3 0 003-3V5a3 3 0 00-6 0v6a3 3 0 003 3zm5-3a5 5 0 01-10 0H5a7 7 0 006 6.92V21h2v-3.08A7 7 0 0019 11h-2z",
  micoff: "M19 11h-1.7c0 .74-.16 1.43-.43 2.05l1.23 1.23c.56-.98.9-2.09.9-3.28zm-4.02.17c0-.06.02-.11.02-.17V5c0-1.66-1.34-3-3-3S9 3.34 9 5v.18l5.98 5.99zM4.27 3L3 4.27l6.01 6.01V11c0 1.66 1.33 3 2.99 3 .22 0 .44-.03.65-.08l1.66 1.66c-.71.33-1.5.52-2.31.52-2.76 0-5.3-2.1-5.3-5.1H5c0 3.41 2.72 6.23 6 6.72V21h2v-3.28c.91-.13 1.77-.45 2.54-.9L19.73 21 21 19.73 4.27 3z",
  vol: "M3 9v6h4l5 5V4L7 9H3zm13.5 3A4.5 4.5 0 0014 8v8a4.5 4.5 0 002.5-4zM14 3.23v2.06a7 7 0 010 13.42v2.06A9 9 0 0014 3.23z",
  voloff: "M16.5 12A4.5 4.5 0 0014 8v2.18l2.45 2.45a4.2 4.2 0 00.05-.63zm2.5 0c0 .94-.2 1.82-.54 2.64l1.51 1.51A8.8 8.8 0 0021 12a9 9 0 00-7-8.77v2.06A7 7 0 0119 12zM4.27 3L3 4.27 7.73 9H3v6h4l5 5v-6.73l4.25 4.25c-.67.52-1.42.93-2.25 1.18v2.06a9 9 0 003.69-1.81L19.73 21 21 19.73l-9-9L4.27 3zM12 4L9.91 6.09 12 8.18V4z",
  radio: "M3.24 6.15C2.51 6.43 2 7.17 2 8v12a2 2 0 002 2h16a2 2 0 002-2V8c0-1.11-.89-2-2-2H8.3l8.26-3.34L15.88 1 3.24 6.15zM7 20a3 3 0 110-6 3 3 0 010 6zm13-8h-2v-2h-2v2H4V8h16v4z",
  library: "M4 6H2v14a2 2 0 002 2h14v-2H4V6zm16-4H8a2 2 0 00-2 2v12a2 2 0 002 2h12a2 2 0 002-2V4a2 2 0 00-2-2zm-2 5h-3v5.5a2.5 2.5 0 11-2.5-2.5c.57 0 1.08.19 1.5.51V5h4v2z",
  note: "M12 3v10.55A4 4 0 1014 17V7h4V3h-6z",
  timer: "M15 1H9v2h6V1zm-4 13h2V8h-2v6zm8.03-6.61l1.42-1.42c-.43-.51-.9-.99-1.41-1.41l-1.42 1.42A8.96 8.96 0 0012 4a9 9 0 109 9c0-2.12-.74-4.07-1.97-5.61zM12 20a7 7 0 110-14 7 7 0 010 14z",
  tune: "M3 17v2h6v-2H3zM3 5v2h10V5H3zm10 16v-2h8v-2h-8v-2h-2v6h2zM7 9v2H3v2h4v2h2V9H7zm14 4v-2H11v2h10zm-6-4h2V7h4V5h-4V3h-2v6z",
  close: "M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z",
  shuffle: "M10.59 9.17L5.41 4 4 5.41l5.17 5.17 1.42-1.41zM14.5 4l2.04 2.04L4 18.59 5.41 20 17.96 7.46 20 9.5V4h-5.5zm.33 9.41l-1.41 1.41 3.13 3.13L14.5 20H20v-5.5l-2.04 2.04-3.13-3.13z",
  back: "M20 11H7.83l5.59-5.59L12 4l-8 8 8 8 1.41-1.41L7.83 13H20v-2z",
  chevron: "M10 6L8.59 7.41 13.17 12l-4.58 4.59L10 18l6-6z",
  plus: "M19 13h-6v6h-2v-6H5v-2h6V5h2v6h6v2z",
  minus: "M19 13H5v-2h14v2z",
  power: "M13 3h-2v10h2V3zm4.83 2.17l-1.42 1.42A6.92 6.92 0 0119 12a7 7 0 11-11.42-5.42L6.17 5.17A8.93 8.93 0 003 12a9 9 0 0018 0c0-2.74-1.23-5.18-3.17-6.83z",
  restart: "M17.65 6.35A7.96 7.96 0 0012 4a8 8 0 108 8h-2a6 6 0 11-1.76-4.24L13 11h7V4l-2.35 2.35z",
  airplay: "M6 22h12l-6-6-6 6zM21 3H3c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h4v-2H3V5h18v12h-4v2h4c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2z",
};

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

function icon(name) {
  return `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${ICONS[name] || ""}"/></svg>`;
}
function renderIcons(root = document) {
  $$("[data-icon]", root).forEach((el) => {
    if (el.tagName === "I") el.outerHTML = icon(el.dataset.icon);
  });
}
function setIcon(btn, name) { btn.innerHTML = icon(name); }
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function hue(str) { let h = 0; for (const c of str) h = (h * 31 + c.charCodeAt(0)) % 360; return h; }
function initials(name) {
  const w = name.replace(/[^\p{L}\p{N} ]/gu, " ").trim().split(/\s+/);
  return (w.length > 1 ? w[0][0] + w[1][0] : name.slice(0, 2)).toUpperCase();
}
function badgeStyle(name) { const h = hue(name); return `background:linear-gradient(135deg,hsl(${h} 70% 50%),hsl(${(h + 40) % 360} 70% 35%))`; }
function fmtTime(s) {
  s = Math.max(0, Math.floor(s));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}` : `${m}:${String(sec).padStart(2, "0")}`;
}

/* --- API ------------------------------------------------------------------ */
async function api(path, data, method) {
  const opts = { method: method || (data === undefined ? "GET" : "POST"), headers: {} };
  if (data !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(data); }
  const res = await fetch(path, opts);
  if (!res.ok) throw new Error((await res.text()) || res.statusText);
  return res.json();
}
let toastTimer;
function toast(msg) {
  const t = $("#toast");
  t.textContent = msg; t.classList.add("show");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove("show"), 2600);
}
const safe = (fn) => async (...a) => { try { return await fn(...a); } catch (e) { toast(e.message || "Fehler"); } };

/* --- Zustand ----------------------------------------------------------------- */
let S = null;               // letzter Zustand vom Server
let clockOffset = 0;        // Serverzeit - lokale Zeit
let draggingVolume = false;
let stations = [];
let lastPlayAt = Date.now();
let lastTouch = Date.now();
const UI = { idle_clock_after: 90, dim_after: 600 };

function connect() {
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onopen = () => $("#offline-chip").classList.add("hidden");
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.type === "state") applyState(msg);
  };
  ws.onclose = () => {
    $("#offline-chip").classList.remove("hidden");
    setTimeout(connect, 1500);
  };
}

function applyState(st) {
  const prev = S;
  S = st;
  clockOffset = st.server_time - Date.now() / 1000;
  if (st.ui) Object.assign(UI, st.ui);
  if (st.ui && st.ui.accent) document.documentElement.style.setProperty("--accent", st.ui.accent);
  renderNow();
  renderVolume();
  renderVoice(prev);
  renderTimers();
  renderStations();
  $("#mic").classList.toggle("muted", st.mic_muted);
  setIcon($("#mic"), st.mic_muted ? "micoff" : "mic");
  $("#mic-off-chip").classList.toggle("hidden", !st.mic_muted);
  $("#sys-mic").classList.toggle("on", !st.mic_muted);
  $("#alarm").classList.toggle("hidden", !st.alarm);
  if (st.alarm) wake();
}

/* --- Navigation ----------------------------------------------------------------- */
const TITLES = { now: "Jetzt", radio: "Radio", library: "Musik", timer: "Timer", system: "System" };
let view = "now";
function show(v) {
  view = v;
  $$(".nav").forEach((b) => b.classList.toggle("active", b.dataset.view === v));
  $$(".view").forEach((s) => s.classList.toggle("active", s.id === `view-${v}`));
  $("#view-title").textContent = TITLES[v];
  if (v === "library") loadLibrary();
  if (v === "system") loadSystem();
}

/* --- Jetzt läuft ------------------------------------------------------------------ */
const SOURCE_LABEL = { mpd: "Musik", airplay: "AirPlay", spotify: "Spotify", demo: "Demo" };

function renderNow() {
  const n = S.now || {};
  const active = n.source && n.status !== "stop" && (n.title || n.album);
  if (n.status === "play") lastPlayAt = Date.now();
  const showIdle = !active || (n.status !== "play" && Date.now() - lastPlayAt > UI.idle_clock_after * 1000);
  $("#np").classList.toggle("hidden", showIdle);
  $("#idle").classList.toggle("hidden", !showIdle);
  $("#backdrop").classList.toggle("on", !showIdle && !!n.cover);
  if (showIdle) return;

  const isRadio = n.kind === "radio";
  let label = isRadio ? "Radio" : SOURCE_LABEL[n.source] || n.label;
  if (n.client) label += ` · ${n.client}`;
  $("#np-source").textContent = label;
  $("#np-title").textContent = n.title || n.album || "";
  $("#np-artist").textContent = n.artist || "";
  $("#np-album").textContent = isRadio ? n.station || n.album : n.album || "";

  const img = $("#np-cover"), fb = $("#np-cover-fallback");
  if (n.cover) {
    if (img.dataset.src !== n.cover) {
      img.dataset.src = n.cover;
      img.src = n.cover;
      $("#backdrop").style.backgroundImage = `url("${n.cover.replace(/"/g, "%22")}")`;
    }
    img.classList.remove("hidden"); fb.classList.add("hidden");
  } else {
    img.classList.add("hidden"); fb.classList.remove("hidden");
    $("span", fb).textContent = isRadio ? n.station || n.album : "";
  }

  const caps = new Set(n.caps || []);
  setIcon($("#btn-play"), n.status === "play" ? "pause" : "play");
  $("#btn-play").disabled = !caps.has("pause") && !caps.has("play");
  $("#btn-prev").disabled = !caps.has("prev") || isRadio;
  $("#btn-next").disabled = !caps.has("next") || isRadio;
  const hint = $("#np-hint");
  if (n.source === "spotify") {
    hint.textContent = "Gesteuert wird in der Spotify-App. Lautstärke geht hier.";
    hint.classList.remove("hidden");
  } else hint.classList.add("hidden");

  $("#np-live").classList.toggle("hidden", !isRadio);
  $("#np-progress").classList.toggle("hidden", isRadio || !n.duration);
  tickProgress();
}

function tickProgress() {
  if (!S || !S.now || !S.now.duration) return;
  const n = S.now;
  let pos = n.elapsed;
  if (n.status === "play") pos += Date.now() / 1000 + clockOffset - n.elapsed_at;
  pos = Math.min(pos, n.duration);
  $("#np-progress .fill").style.width = `${(pos / n.duration) * 100}%`;
  $("#np-progress .pos").textContent = fmtTime(pos);
  $("#np-progress .dur").textContent = fmtTime(n.duration);
}

/* --- Lautstärke ------------------------------------------------------------------- */
function paintVolume(v) {
  $("#vol-slider .fill").style.width = `${v}%`;
  $("#vol-slider .thumb").style.left = `${v}%`;
  $("#vol-val").textContent = v;
}
function renderVolume() {
  $(".volume").classList.toggle("muted", S.muted);
  setIcon($("#vol-mute"), S.muted ? "voloff" : "vol");
  if (!draggingVolume) paintVolume(S.volume);
}
function initSlider() {
  const el = $("#vol-slider");
  let sendTimer = null, pending = null;
  const valueAt = (e) => {
    const r = el.getBoundingClientRect();
    return Math.round(Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)) * 100);
  };
  const send = () => {
    if (pending === null) return;
    api("/api/volume", { value: pending }).catch(() => {});
    pending = null;
  };
  el.addEventListener("pointerdown", (e) => {
    draggingVolume = true; el.classList.add("drag"); el.setPointerCapture(e.pointerId);
    pending = valueAt(e); paintVolume(pending); send();
  });
  el.addEventListener("pointermove", (e) => {
    if (!draggingVolume) return;
    pending = valueAt(e); paintVolume(pending);
    if (!sendTimer) sendTimer = setTimeout(() => { sendTimer = null; send(); }, 90);
  });
  const end = () => { if (!draggingVolume) return; draggingVolume = false; el.classList.remove("drag"); send(); };
  el.addEventListener("pointerup", end);
  el.addEventListener("pointercancel", end);
}

/* --- Sprache ---------------------------------------------------------------------- */
let voiceHideTimer;
function renderVoice(prev) {
  const v = S.voice;
  const ov = $("#voice");
  const active = ["listening", "thinking", "speaking"].includes(v.state);
  $("#mic").classList.toggle("busy", active);
  const prevState = prev && prev.voice.state;
  if (active) {
    clearTimeout(voiceHideTimer);
    wake();
    ov.classList.remove("hidden");
    ov.dataset.state = v.state;
    const text = v.state === "listening" ? v.partial : v.text;
    const t = $("#voice-text");
    t.textContent = text || (v.state === "listening" ? "Ich höre …" : "");
    t.classList.toggle("placeholder", !text);
    $("#voice-reply").textContent = v.state === "listening" ? "" : v.reply || "";
  } else if (prevState && prevState !== "idle" && v.state === "idle") {
    // Antwort kurz stehen lassen
    voiceHideTimer = setTimeout(() => ov.classList.add("hidden"), v.reply ? 2500 : 600);
  }
}

/* --- Radio ------------------------------------------------------------------------- */
let renderedStationKey = "";
function renderStations() {
  if (!stations.length) return;
  const n = (S && S.now) || {};
  const current = n.kind === "radio" && n.status !== "stop" ? n.station : null;
  const key = `${current}|${n.status}|${stations.length}`;
  if (key === renderedStationKey) return;
  renderedStationKey = key;
  $("#stations").innerHTML = stations.map((s) => {
    const on = s.name === current;
    return `<button class="tile${on ? " active" : ""}" data-index="${s.index}">
      <span class="badge" style="${badgeStyle(s.name)}">${esc(initials(s.name))}</span>
      ${on ? `<span class="eq${n.status === "play" ? "" : " paused"}"><i></i><i></i><i></i></span>` : ""}
      <b>${esc(s.name)}</b></button>`;
  }).join("");
}
async function loadStations() {
  try { stations = await api("/api/radio"); renderedStationKey = ""; renderStations(); } catch (e) { /* später erneut */ }
}

/* --- Bibliothek --------------------------------------------------------------------- */
const lib = { tab: "artists", artist: null };
async function loadLibrary() {
  const list = $("#lib-list");
  $("#lib-crumb").classList.toggle("hidden", !lib.artist);
  $(".lib-bar").classList.toggle("hidden", !!lib.artist);
  $$("#lib-tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === lib.tab));
  let items, kind;
  try {
    if (lib.artist) {
      $("#lib-crumb-title").textContent = lib.artist;
      items = await api(`/api/library/albums?artist=${encodeURIComponent(lib.artist)}`); kind = "album";
    } else if (lib.tab === "artists") { items = await api("/api/library/artists"); kind = "artist"; }
    else if (lib.tab === "albums") { items = await api("/api/library/albums"); kind = "album"; }
    else { items = await api("/api/library/playlists"); kind = "playlist"; }
  } catch (e) {
    list.innerHTML = `<div class="empty">Die Musikbibliothek ist gerade nicht erreichbar.</div>`;
    return;
  }
  if (!items.length) {
    list.innerHTML = `<div class="empty">Noch keine Musik gefunden.<br>Kopiere Dateien nach <b>/srv/soundpi/music</b> (z.&nbsp;B. per USB-Stick oder Netzwerk).</div>`;
    return;
  }
  list.innerHTML = items.map((name) => `
    <button class="item" data-kind="${kind}" data-name="${esc(name)}">
      <span class="ava" style="${badgeStyle(name)}">${esc(initials(name))}</span>
      <span>${esc(name)}</span>${icon(kind === "artist" ? "chevron" : "play")}
    </button>`).join("");
  list.scrollTop = 0;
}

/* --- Timer ----------------------------------------------------------------------- */
let stepMinutes = 5;
function renderTimers() {
  const list = $("#timer-list");
  const timers = (S.timers || []).slice().sort((a, b) => a.ends_at - b.ends_at);
  const chip = $("#timer-chip");
  chip.classList.toggle("hidden", !timers.length);
  if (!timers.length) {
    list.innerHTML = `<p class="timer-empty">Kein Timer aktiv. Tipp: „Stell einen Timer auf zehn Minuten“.</p>`;
    return;
  }
  const keyNow = timers.map((t) => t.id).join(",");
  if (list.dataset.key !== keyNow) {
    list.dataset.key = keyNow;
    list.innerHTML = timers.map((t) => `
      <div class="timer-item" data-id="${t.id}">
        <div class="left"><b>--:--</b><small>${esc(t.label)}</small><div class="ring"><div></div></div></div>
        <button class="ctl small" data-cancel="${t.id}" aria-label="Löschen">${icon("close")}</button>
      </div>`).join("");
  }
  tickTimers();
}
function tickTimers() {
  if (!S || !S.timers) return;
  const now = Date.now() / 1000 + clockOffset;
  const timers = S.timers.slice().sort((a, b) => a.ends_at - b.ends_at);
  timers.forEach((t) => {
    const el = $(`.timer-item[data-id="${t.id}"]`);
    const left = t.ends_at - now;
    if (el) {
      $("b", el).textContent = fmtTime(left);
      $(".ring div", el).style.width = `${Math.max(0, (left / t.seconds) * 100)}%`;
    }
  });
  if (timers.length) $("#timer-chip b").textContent = fmtTime(timers[0].ends_at - now);
}
function initTimer() {
  const presets = [1, 3, 5, 10, 15, 20, 30, 60];
  $("#timer-presets").innerHTML = presets.map((m) =>
    `<button data-min="${m}">${m < 60 ? m : 1}<small>${m < 60 ? "Minuten" : "Stunde"}</small></button>`).join("");
  $("#timer-presets").addEventListener("click", safe(async (e) => {
    const b = e.target.closest("button"); if (!b) return;
    await api("/api/timer", { seconds: Number(b.dataset.min) * 60 });
    toast(`Timer ${b.dataset.min} min gestartet`);
  }));
  const paint = () => { $("#t-val").textContent = stepMinutes; };
  $("#t-minus").onclick = () => { stepMinutes = Math.max(1, stepMinutes - (stepMinutes > 10 ? 5 : 1)); paint(); };
  $("#t-plus").onclick = () => { stepMinutes = Math.min(240, stepMinutes + (stepMinutes >= 10 ? 5 : 1)); paint(); };
  $("#t-start").onclick = safe(async () => { await api("/api/timer", { seconds: stepMinutes * 60 }); toast(`Timer ${stepMinutes} min gestartet`); });
  $("#timer-list").addEventListener("click", safe(async (e) => {
    const b = e.target.closest("[data-cancel]"); if (!b) return;
    await api(`/api/timer/${b.dataset.cancel}`, undefined, "DELETE");
  }));
}

/* --- System -------------------------------------------------------------------- */
const EXAMPLES = ["Spiel Deutschlandfunk", "Spiel Musik", "Lauter", "Lautstärke auf dreißig",
  "Nächstes Lied", "Stopp", "Wie spät ist es", "Wie wird das Wetter", "Timer fünf Minuten", "Was läuft"];
function fmtUptime(s) { if (s == null) return "–"; const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return h ? `${h} h ${m} min` : `${m} min`; }
async function loadSystem() {
  let info;
  try { info = await api("/api/system"); } catch (e) { return; }
  const throttled = info.throttled;
  const rows = [
    ["Temperatur", info.temp != null ? `${info.temp.toFixed(1)} °C` : "–", info.temp > 75],
    ["Stromversorgung", throttled == null ? "–" : throttled === "0x0" ? "OK" : `Warnung (${throttled})`, throttled && throttled !== "0x0"],
    ["IP-Adresse", info.ip || "–"],
    ["Laufzeit", fmtUptime(info.uptime)],
    ["Sprachausgabe", info.tts ? "bereit" : "nicht installiert", !info.tts],
    ["Version", info.version + (info.demo ? " (Demo)" : "")],
  ];
  if (info.url) rows.push(["Vom Handy", info.url]);
  $("#sys-status").innerHTML = rows.map(([k, v, bad]) => `<dt>${k}</dt><dd class="${bad ? "bad" : ""}">${esc(v)}</dd>`).join("");
  $("#sys-services").innerHTML = Object.entries(info.services || {}).map(([name, st]) =>
    `<li class="${st === "active" ? "active" : st === "failed" ? "failed" : ""}"><i></i>${esc(name)}<em>${esc(st)}</em></li>`).join("");
  $("#sys-wake").textContent = info.voice_online
    ? "Sprachdienst aktiv. Weckwort sagen oder auf das Mikrofon tippen. Testbefehle:"
    : "Sprachdienst nicht verbunden. Testbefehle funktionieren trotzdem:";
}
function initSystem() {
  $("#sys-examples").innerHTML = EXAMPLES.map((t) => `<button>${esc(t)}</button>`).join("");
  $("#sys-examples").addEventListener("click", safe(async (e) => {
    const b = e.target.closest("button"); if (!b) return;
    await api("/api/voice/command", { text: b.textContent });
  }));
  $("#sys-mic").onclick = safe(() => api("/api/voice/mute", { muted: !S.mic_muted }));
  $$("[data-action]").forEach((b) => {
    b.onclick = async () => {
      const a = b.dataset.action;
      const needsConfirm = { reboot: "Soundpi neu starten?", poweroff: "Soundpi ausschalten?" }[a];
      if (needsConfirm && !(await confirmDialog(needsConfirm))) return;
      try {
        const r = await api(`/api/system/${a}`, {});
        toast(r.ok ? "Erledigt" : "Fehlgeschlagen: " + (r.output || ""));
        setTimeout(loadSystem, 2500);
      } catch (e) { toast(e.message); }
    };
  });
  setInterval(() => { if (view === "system") loadSystem(); }, 10000);
}
function confirmDialog(text) {
  return new Promise((resolve) => {
    const d = $("#confirm");
    $("#confirm-text").textContent = text;
    d.classList.remove("hidden");
    const done = (v) => { d.classList.add("hidden"); resolve(v); };
    $("#confirm-yes").onclick = () => done(true);
    $("#confirm-no").onclick = () => done(false);
  });
}

/* --- Uhr, Wetter, Dimmen ---------------------------------------------------------- */
const WD = ["Sonntag", "Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag"];
const MO = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"];
function tickClock() {
  const d = new Date();
  const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  $("#clock").textContent = hm;
  $("#idle-clock").textContent = hm;
  $("#idle-date").textContent = `${WD[d.getDay()]}, ${d.getDate()}. ${MO[d.getMonth()]}`;
  if (UI.dim_after > 0 && Date.now() - lastTouch > UI.dim_after * 1000 && !(S && S.now && S.now.status === "play")) {
    $("#dim").classList.remove("hidden");
  }
}
async function loadWeather() {
  try {
    const w = await api("/api/weather");
    $("#idle-weather").textContent = w && w.temp != null
      ? `${w.place ? w.place + " · " : ""}${Math.round(w.temp)} °C, ${w.text} · ${Math.round(w.min)}° / ${Math.round(w.max)}°` : "";
  } catch (e) { /* offline */ }
}
function wake() { lastTouch = Date.now(); $("#dim").classList.add("hidden"); }

/* --- Start ------------------------------------------------------------------------- */
function init() {
  renderIcons();
  document.addEventListener("contextmenu", (e) => e.preventDefault());
  document.addEventListener("pointerdown", () => { lastTouch = Date.now(); }, true);
  $("#dim").addEventListener("pointerdown", (e) => { e.stopPropagation(); e.preventDefault(); wake(); });

  $$(".nav").forEach((b) => (b.onclick = () => show(b.dataset.view)));
  $("#btn-play").onclick = safe(() => api("/api/player/toggle", {}));
  $("#btn-next").onclick = safe(() => api("/api/player/next", {}));
  $("#btn-prev").onclick = safe(() => api("/api/player/prev", {}));
  $("#vol-up").onclick = safe(() => api("/api/volume", { delta: 5 }));
  $("#vol-down").onclick = safe(() => api("/api/volume", { delta: -5 }));
  $("#vol-mute").onclick = safe(() => api("/api/volume", { muted: !S.muted }));
  $("#mic").onclick = safe(async () => {
    if (S && S.mic_muted) { toast("Mikrofon ist aus – unter System einschalten"); return; }
    const r = await api("/api/voice/ptt", {});
    if (!r.ok) toast(r.reason || "Sprachsteuerung nicht verfügbar");
  });
  $("#voice").onclick = () => $("#voice").classList.add("hidden");
  $("#alarm-stop").onclick = safe(() => api("/api/alarm/stop", {}));

  $("#stations").addEventListener("click", safe(async (e) => {
    const t = e.target.closest(".tile"); if (!t) return;
    const r = await api("/api/radio/play", { index: Number(t.dataset.index) });
    if (r.ok) show("now"); else toast("Radio nicht erreichbar");
  }));
  $("#idle-radio").onclick = safe(async () => {
    const last = stations.find((s) => S && s.name === S.station) || stations[0];
    if (!last) { show("radio"); return; }
    const r = await api("/api/radio/play", { index: last.index });
    if (!r.ok) toast("Radio nicht erreichbar");
  });
  $("#idle-shuffle").onclick = safe(async () => {
    const r = await api("/api/library/play", { shuffle: true });
    if (!r.ok) toast("Keine Musik in der Bibliothek");
  });

  $("#lib-tabs").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    lib.tab = b.dataset.tab; lib.artist = null; loadLibrary();
  });
  $("#lib-back").onclick = () => { lib.artist = null; loadLibrary(); };
  $("#lib-shuffle").onclick = safe(async () => {
    const r = await api("/api/library/play", { shuffle: true });
    if (r.ok) show("now"); else toast("Keine Musik in der Bibliothek");
  });
  $("#lib-play-artist").onclick = safe(async () => {
    await api("/api/library/play", { artist: lib.artist, shuffle: true }); show("now");
  });
  $("#lib-list").addEventListener("click", safe(async (e) => {
    const b = e.target.closest(".item"); if (!b) return;
    const { kind, name } = b.dataset;
    if (kind === "artist") { lib.artist = name; loadLibrary(); return; }
    const payload = kind === "album" ? { album: name, artist: lib.artist || undefined } : { playlist: name };
    const r = await api("/api/library/play", payload);
    if (r.ok) show("now"); else toast("Konnte nicht abgespielt werden");
  }));

  initSlider();
  initTimer();
  initSystem();
  loadStations();
  loadWeather();
  setInterval(loadWeather, 15 * 60 * 1000);
  tickClock();
  setInterval(() => { tickClock(); tickProgress(); tickTimers(); if (S) renderNow(); }, 1000);
  connect();
}

document.addEventListener("DOMContentLoaded", init);
