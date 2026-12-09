/* Soundpi – Touch-Oberfläche. Reines JS, ohne Build-Schritt. */
"use strict";

const ICONS = {
  play: "M8 5v14l11-7z",
  pause: "M6 5h4v14H6zM14 5h4v14h-4z",
  next: "M6 18l8.5-6L6 6v12zM16 6v12h2V6h-2z",
  prev: "M6 6h2v12H6zm3.5 6l8.5 6V6z",
  stop: "M6 6h12v12H6z",
  mic: "M12 14a3 3 0 003-3V5a3 3 0 00-6 0v6a3 3 0 003 3zm5-3a5 5 0 01-10 0H5a7 7 0 006 6.92V21h2v-3.08A7 7 0 0019 11h-2z",
  phone: "M6.62 10.79c1.44 2.83 3.76 5.14 6.59 6.59l2.2-2.2c.27-.27.67-.36 1.02-.24 1.12.37 2.33.57 3.57.57.55 0 1 .45 1 1V20c0 .55-.45 1-1 1-9.39 0-17-7.61-17-17 0-.55.45-1 1-1h3.5c.55 0 1 .45 1 1 0 1.25.2 2.45.57 3.57.11.35.03.74-.25 1.02l-2.2 2.2z",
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
  cloud: "M19.35 10.04A7.49 7.49 0 0012 4C9.11 4 6.6 5.64 5.35 8.04A5.994 5.994 0 000 14c0 3.31 2.69 6 6 6h13c2.76 0 5-2.24 5-5 0-2.64-2.05-4.78-4.65-4.96z",
  search: "M15.5 14h-.79l-.28-.27A6.47 6.47 0 0016 9.5 6.5 6.5 0 109.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14z",
  bluetooth: "M17.71 7.71L12 2h-1v7.59L6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 11 14.41V22h1l5.71-5.71-4.3-4.29 4.3-4.29zM13 5.83l1.88 1.88L13 9.59V5.83zm1.88 10.46L13 18.17v-3.76l1.88 1.88z",
  backspace: "M22 3H7c-.69 0-1.23.35-1.59.88L0 12l5.41 8.11c.36.53.9.89 1.59.89h15c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zm-3 12.59L17.59 17 14 13.41 10.41 17 9 15.59 12.59 12 9 8.41 10.41 7 14 10.59 17.59 7 19 8.41 15.41 12 19 15.59z",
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
  if (st.kids && st.kids.enabled) { location.href = "/kids"; return; }
  if (st.car && st.car.driving) { location.replace("/car"); return; }   // Fahrsperre: nur die Fahr-Ansicht
  renderCarChips(st);
  const prev = S;
  S = st;
  clockOffset = st.server_time - Date.now() / 1000;
  if (st.ui) Object.assign(UI, st.ui);
  if (st.ui && st.ui.accent) document.documentElement.style.setProperty("--accent", st.ui.accent);
  renderNow();
  renderWishBadge();
  renderParty();
  renderVolume();
  renderVoice(prev);
  renderTimers();
  renderStations();
  renderBluetooth();
  renderCall();
  renderKids();
  renderNet();
  if (st.dj && prev && prev.dj && prev.dj.running !== st.dj.running && view === "system") loadDj();
  else if (st.dj && st.dj.stream && prev && prev.dj && prev.dj.stream && view === "system"
           && (prev.dj.stream.connected !== st.dj.stream.connected || prev.dj.stream.title !== st.dj.stream.title
               || prev.dj.stream.playing !== st.dj.stream.playing)) loadDjStream();
  $("#mic").classList.toggle("muted", st.mic_muted);
  setIcon($("#mic"), st.mic_muted ? "micoff" : "mic");
  $("#mic-off-chip").classList.toggle("hidden", !st.mic_muted);
  $("#sys-mic").classList.toggle("on", !st.mic_muted);
  $("#alarm").classList.toggle("hidden", !st.alarm);
  if (st.alarm) wake();
}

/* --- Navigation ----------------------------------------------------------------- */
const TITLES = { now: "Jetzt", radio: "Radio", streaming: "Streaming", library: "Musik", timer: "Timer", system: "System" };
let view = "now";
function show(v) {
  view = v;
  $$(".nav").forEach((b) => b.classList.toggle("active", b.dataset.view === v));
  $$(".view").forEach((s) => s.classList.toggle("active", s.id === `view-${v}`));
  $("#view-title").textContent = TITLES[v];
  if (v === "library") loadLibrary();
  if (v === "streaming") loadStreaming();
  if (v === "system") { loadSystem(); loadUpdate(); loadNet(false); }
}

/* --- Jetzt läuft ------------------------------------------------------------------ */
const SOURCE_LABEL = { mpd: "Musik", airplay: "AirPlay", spotify: "Spotify Connect", bluetooth: "Bluetooth", demo: "Demo" };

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
    $("span", fb).textContent = isRadio ? n.station || n.album : n.source === "bluetooth" ? n.client || "Bluetooth" : "";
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
  renderDjInfo(n);
  tickProgress();
}

/* --- BPM / Tonart aus der PC-Analyse (Sidecar) + passende Titel ------------------- */
let matchFile = null;
function renderDjInfo(n) {
  const box = $("#np-dj");
  if (!n.analysed || !n.bpm) {
    box.classList.add("hidden"); box.innerHTML = "";
  } else {
    const chips = [`<span>${Math.round(n.bpm)} BPM</span>`];
    if (n.camelot) chips.push(`<span class="key">${esc(n.camelot)}${n.key ? ` · ${esc(n.key)}` : ""}</span>`);
    if (typeof n.lufs === "number") chips.push(`<span class="soft">${n.lufs.toFixed(0)} LUFS</span>`);
    if (n.stems) chips.push(`<span class="soft">Stems</span>`);
    box.innerHTML = chips.join(""); box.classList.remove("hidden");
  }
  const kb = $("#np-karaoke");
  kb.classList.toggle("hidden", !n.karaoke);
  kb.classList.toggle("active", !!n.karaoke_on);
  kb.textContent = n.karaoke_on ? "Karaoke läuft" : "Karaoke";
  const file = n.analysed && n.file ? (n.original || n.file) : null;
  if (file !== matchFile) { matchFile = file; loadMatching(file); }
  loadWave({ ...n, file });
  renderNext(n);
}
function renderNext(n) {
  const a = S.autodj || {};
  const row = $("#np-match");
  const local = n.kind === "library";
  const show = local && (a.available || n.next_title || matchItems.length);
  row.classList.toggle("hidden", !show);
  $(".np-info").classList.toggle("compact", !!(n.analysed && n.bpm));
  if (!show) return;
  $("#np-autodj").classList.toggle("active", !!a.on);
  $("#np-autodj").classList.toggle("hidden", !a.available);
  $("#np-mood").classList.toggle("hidden", !(a.available && a.on));
  $("#np-mood").textContent = `Energie: ${(a.moods && a.moods[a.mood]) || a.mood || "halten"}`;
  const t = $("#np-next-text");
  const wishBy = S.wishes && S.wishes.queued && n.next_file ? S.wishes.queued[n.next_file] : "";
  if (n.next_title) t.innerHTML = `Danach: <b>${esc(n.next_title)}</b>${n.next_artist ? ` – ${esc(n.next_artist)}` : ""}${wishBy ? ` · Wunsch von ${esc(wishBy)}` : ""}`;
  else if (matchItems.length) t.textContent = "Passt danach:";
  else t.textContent = a.on ? "Auto-DJ reiht kurz vor dem Ende einen passenden Titel ein." : "";
}
function initAutoDj() {
  $("#np-party").onclick = safe(toggleParty);
  $("#np-karaoke").onclick = safe(async () => {
    const on = !(S.now && S.now.karaoke_on);
    await api("/api/sidecar/karaoke", { on });
    toast(on ? "Gesang raus – Text auf dem Beamer" : "Gesang wieder drin");
  });
  $("#np-autodj").onclick = safe(async () => {
    const on = !(S.autodj && S.autodj.on);
    const r = await api("/api/sidecar/autodj", { on });
    toast(on ? `Auto-DJ an – Überblendung ${r.crossfade} s` : "Auto-DJ aus");
  });
  $("#np-mood").onclick = safe(async () => {
    const order = ["auto", "calm", "mid", "high"], a = S.autodj || {};
    const mood = order[(order.indexOf(a.mood || "auto") + 1) % order.length];
    const r = await api("/api/sidecar/autodj", { mood });
    toast(mood === "auto" ? "Auto-DJ hält die Energie des laufenden Titels" : `Auto-DJ wählt Titel mit Energie „${r.moods[mood]}“`);
    loadMatching(S.now && S.now.file);
  });
}
let matchItems = [];
async function loadMatching(file) {
  const box = $("#np-match-items");
  matchItems = [];
  box.innerHTML = "";
  if (file) {
    try { matchItems = await api(`/api/sidecar/matching?file=${encodeURIComponent(file)}&limit=2`); } catch (e) { matchItems = []; }
    if (matchFile !== file) return;
    box.innerHTML = matchItems.map((it) => `
      <button data-file="${esc(it.file)}"><b>${esc(it.title)}</b>
        <small>${esc(it.artist || "")}${it.artist ? " · " : ""}${Math.round(it.bpm)} BPM · ${esc(it.camelot || "")}</small></button>`).join("");
    $$("button", box).forEach((b) => b.onclick = safe(async () => {
      await api("/api/sidecar/play", { file: b.dataset.file, enqueue: true });
      toast(`Eingereiht: ${$("b", b).textContent}`);
    }));
  }
  if (S && S.now) renderNext(S.now);
}
/* --- Wunschbox (Gastgeber-Seite) --------------------------------------------------- */
function renderParty() {
  const on = !!(S && S.party && S.party.on);
  const b = $("#np-party");
  if (b) { b.classList.toggle("active", on); b.textContent = on ? "Party läuft" : "Party"; }
  const c = $("#screen-party");
  if (c) { c.classList.toggle("on", on); c.querySelector("span").textContent = on ? "Party-Modus beenden" : "Party-Modus"; }
}
async function toggleParty() {
  const on = !(S && S.party && S.party.on);
  const r = await api("/api/party", { on });
  toast(on ? `Party: Beamer${r.autodj && r.autodj.on ? ", Auto-DJ" : ""}, Wunschbox` : "Party-Modus aus – alles wie vorher");
}
function renderWishBadge() {
  const w = S && S.wishes;
  const b = $("#lib-wishes-n");
  if (!b) return;
  b.textContent = w ? w.open : 0;
  b.classList.toggle("hidden", !(w && w.open));
  if (!$("#wish-dialog").classList.contains("hidden")) loadWishes();
}
const WISH_LABEL = { open: "offen", queued: "eingereiht", done: "gespielt" };
async function loadWishes() {
  const list = $("#wish-list");
  let d;
  try { d = await api("/api/wishes"); } catch (e) { list.innerHTML = `<div class="empty">Wunschbox nicht erreichbar.</div>`; return; }
  $("#wish-url").textContent = d.url ? `Gäste öffnen ${d.url} (QR auf dem Beamer)` : "Keine Netzadresse – WLAN oder Hotspot einschalten.";
  const qr = $("#wish-dialog-qr");
  if (d.url && qr.dataset.url !== d.url) { qr.dataset.url = d.url; qr.src = "/api/wish/qr.svg"; }
  qr.classList.toggle("hidden", !d.url);
  $("#wish-toggle").textContent = d.enabled ? "Wunschbox schließen" : "Wunschbox öffnen";
  if (!d.items.length) { list.innerHTML = `<div class="empty">Noch keine Wünsche. Gäste scannen den QR-Code auf dem Beamer oder öffnen die Adresse oben.</div>`; return; }
  const items = [...d.items].sort((a, b) => (a.status === "open") !== (b.status === "open") ? (a.status === "open" ? -1 : 1) : ((b.votes || 0) - (a.votes || 0)) || (b.at - a.at));
  list.innerHTML = items.map((w) => {
    const m = w.matches && w.matches[0];
    const when = new Date(w.at * 1000).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
    const where = m ? (m.service_label || (m.source === "library" ? "Bibliothek" : "")) : "";
    const sub = [w.name || "Gast", when, WISH_LABEL[w.status] || w.status, w.votes ? `👍 ${w.votes}` : "",
      m ? `Treffer: ${m.title}${m.artist ? " – " + m.artist : ""}${where ? " (" + where + ")" : ""}` : "kein Treffer (Bibliothek, Streaming)"].filter(Boolean).join(" · ");
    const acts = [];
    if (m && w.status === "open") acts.push(`<button class="accent" data-act="queue">${m.uri ? `Einreihen (${where || "Streaming"})` : "Einreihen"}</button>`);
    if (w.status !== "done") acts.push(`<button data-act="done">Erledigt</button>`);
    acts.push(`<button data-act="delete">✕</button>`);
    return `<div class="wish ${w.status}" data-id="${esc(w.id)}"><div><b>${esc(w.text)}</b><small>${esc(sub)}</small></div><div class="acts">${acts.join("")}</div></div>`;
  }).join("");
  $$(".wish button", list).forEach((b) => b.onclick = safe(async () => {
    const id = b.closest(".wish").dataset.id, act = b.dataset.act;
    if (act === "queue") { await api(`/api/wishes/${id}/queue`, {}); toast("Eingereiht"); }
    else if (act === "done") await api(`/api/wishes/${id}/status`, { status: "done" });
    else await api(`/api/wishes/${id}`, undefined, "DELETE");
    loadWishes();
  }));
}
function initWishes() {
  $("#lib-wishes").onclick = () => { $("#wish-dialog").classList.remove("hidden"); loadWishes(); };
  $("#wish-close").onclick = () => $("#wish-dialog").classList.add("hidden");
  $("#wish-clear").onclick = safe(async () => { await api("/api/wishes/clear", { done_only: true }); loadWishes(); });
  $("#wish-toggle").onclick = safe(async () => {
    const on = !(S.wishes && S.wishes.enabled);
    await api("/api/wishes/settings", { enabled: on });
    toast(on ? "Wunschbox geöffnet" : "Wunschbox geschlossen");
    loadWishes();
  });
}
async function loadAnalysedHint() {
  const el = $("#lib-analysed");
  if (!el) return;
  try {
    const s = await api("/api/sidecar/stats");
    el.textContent = s.analysed
      ? `${s.analysed} Titel mit BPM/Tonart analysiert${s.with_stems ? `, ${s.with_stems} mit Stems` : ""} – Vorschläge „Passt danach“ unter Jetzt.`
      : "Tipp: scripts/pc/analyse.py am PC liefert BPM, Tonart und passende Titel (Sidecar neben der Datei).";
    el.classList.remove("hidden");
  } catch (e) { el.classList.add("hidden"); }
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
  if (wave.file === n.file && wave.data) drawWave(pos / n.duration);
}

/* --- Wellenform aus dem Sidecar im Fortschrittsbalken ---------------------------- */
const wave = { file: null, data: null, intro: 0, outro: 0 };
async function loadWave(n) {
  const file = n.analysed && n.file ? n.file : null;
  if (file === wave.file) return;
  wave.file = file; wave.data = null;
  $("#np-progress").classList.remove("wave"); $("#np-wave").classList.add("hidden");
  if (!file) return;
  try {
    const d = await api(`/api/sidecar?file=${encodeURIComponent(file)}`);
    if (wave.file !== file || !Array.isArray(d.waveform) || !d.waveform.length) return;
    wave.data = d.waveform; wave.intro = d.intro_end || 0; wave.outro = d.outro_start || 0;
    $("#np-progress").classList.add("wave"); $("#np-wave").classList.remove("hidden");
    tickProgress();
  } catch (e) { /* ohne Wellenform bleibt der Balken */ }
}
function drawWave(frac) {
  const c = $("#np-wave"), w = c.clientWidth, h = c.clientHeight;
  if (!w || !h) return;
  const dpr = window.devicePixelRatio || 1;
  if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); }
  const ctx = c.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  const bars = wave.data, n = bars.length, bw = w / n, gap = Math.min(1.5, bw * 0.3);
  const played = getComputedStyle(document.documentElement).getPropertyValue("--text").trim() || "#fff";
  const rest = getComputedStyle(document.documentElement).getPropertyValue("--panel-2").trim() || "#333";
  const dur = S.now.duration || 1;
  for (let i = 0; i < n; i++) {
    const v = Math.max(2, (bars[i] / 100) * h);
    const x = i * bw, done = (i + 0.5) / n <= frac;
    ctx.fillStyle = done ? played : rest;
    ctx.globalAlpha = done ? 1 : 0.9;
    ctx.fillRect(x + gap / 2, (h - v) / 2, Math.max(1, bw - gap), v);
  }
  ctx.globalAlpha = 0.6; ctx.fillStyle = played;
  for (const t of [wave.intro, wave.outro]) {
    if (t > 0 && t < dur) ctx.fillRect((t / dur) * w - 0.5, 0, 1, h);
  }
  ctx.globalAlpha = 1;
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
  initAutoDj();
  initWishes();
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
  if (!lib.artist) loadAnalysedHint();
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

/* --- Streaming (Music Assistant) ---------------------------------------------- */
const st = { tab: "playlists", service: "", query: "" };
const TYPE_LABEL = { artist: "Künstler", album: "Album", playlist: "Playlist", track: "Titel" };
const SVC_SHORT = { spotify: "Spotify", tidal: "Tidal", ytmusic: "YouTube" };

function mcard(it) {
  const art = it.image
    ? `<img src="${esc(it.image)}" alt="" loading="lazy" onerror="this.remove()">` : "";
  const svc = SVC_SHORT[it.service] ? `<span class="svc ${it.service}">${SVC_SHORT[it.service]}</span>` : "";
  const sub = [TYPE_LABEL[it.type], it.subtitle].filter(Boolean).join(" · ");
  const cmp = it.type !== "track" ? `<span class="cmp" data-cmp="1" title="Mit der Bibliothek abgleichen">≡</span>` : "";
  return `<button class="mcard" data-uri="${esc(it.uri)}" data-type="${esc(it.type)}" data-name="${esc(it.name)}">
    <span class="art${it.type === "artist" ? " round" : ""}" style="${badgeStyle(it.name)}">${esc(initials(it.name))}${art}${cmp}</span>
    <b>${esc(it.name)}</b><small>${svc}${esc(sub)}</small></button>`;
}

async function streamingHelp() {
  const grid = $("#st-grid");
  grid.innerHTML = `<div class="empty">Music Assistant ist noch nicht verbunden oder es ist noch kein Konto eingerichtet.<br>
    Unter <b>System → Streaming-Konten</b> steht, wie du Spotify, Tidal und YouTube Music verbindest.</div>`;
}

async function loadStreaming() {
  const grid = $("#st-grid");
  $("#st-query").textContent = st.query || "Suchen in Spotify, Tidal, YouTube Music …";
  $("#st-search").classList.toggle("filled", !!st.query);
  $("#st-clear").classList.toggle("hidden", !st.query);
  $("#st-tabs").classList.toggle("hidden", !!st.query);
  $$("#st-tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === st.tab));
  $$("#st-services button").forEach((b) => b.classList.toggle("active", b.dataset.service === st.service));
  if (!S || !S.streaming || !S.streaming.available) { streamingHelp(); return; }
  grid.innerHTML = `<div class="empty">Lade …</div>`;
  let items;
  try {
    items = st.query
      ? await api(`/api/streaming/search?q=${encodeURIComponent(st.query)}&service=${st.service}`)
      : (await api(`/api/streaming/library/${st.tab}`)).filter((i) => !st.service || i.service === st.service);
  } catch (e) { streamingHelp(); return; }
  if (!items.length) {
    grid.innerHTML = `<div class="empty">${st.query ? `Nichts gefunden für <b>${esc(st.query)}</b>.`
      : "In deiner Bibliothek ist hier noch nichts.<br>Tipp: oben suchen – oder in der Spotify/Tidal/YouTube-App Favoriten anlegen."}</div>`;
    return;
  }
  if (st.query) {
    const groups = ["artist", "playlist", "album", "track"];
    grid.innerHTML = groups.map((g) => {
      const part = items.filter((i) => i.type === g);
      return part.length ? `<div class="group-title">${{ artist: "Künstler", playlist: "Playlists", album: "Alben", track: "Titel" }[g]}</div>` + part.map(mcard).join("") : "";
    }).join("");
  } else grid.innerHTML = items.map(mcard).join("");
  grid.scrollTop = 0;
}

function initStreaming() {
  $("#st-tabs").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    st.tab = b.dataset.tab; loadStreaming();
  });
  $("#st-services").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    st.service = b.dataset.service; loadStreaming();
  });
  $("#st-search").onclick = () => keyboard(st.query, (text) => { st.query = text.trim(); loadStreaming(); });
  $("#st-clear").onclick = () => { st.query = ""; loadStreaming(); };
  $("#st-grid").addEventListener("click", safe(async (e) => {
    const c = e.target.closest(".mcard"); if (!c) return;
    if (e.target.closest(".cmp")) { openCompare(c.dataset.uri, c.dataset.name); return; }
    await api("/api/streaming/play", { uri: c.dataset.uri, type: c.dataset.type });
    show("now");
  }));
  $("#cmp-close").onclick = () => $("#cmp-dialog").classList.add("hidden");
  $("#cmp-export").onclick = safe(async () => {
    const r = await api("/api/compare/export", { uri: cmpState.uri, name: cmpState.name });
    toast(r.missing ? `Einkaufsliste gespeichert: ${r.missing} Titel (${r.path.split("/").pop()})` : "Alles da – nichts zu kaufen.");
  });
}

/* --- Abgleich: Streaming-Liste gegen die eigene Bibliothek ------------------------------ */
let cmpState = { uri: "", name: "" };
async function openCompare(uri, name) {
  cmpState = { uri, name };
  const d = $("#cmp-dialog"), list = $("#cmp-list");
  d.classList.remove("hidden");
  $("#cmp-title").textContent = name || "Abgleich";
  $("#cmp-sum").textContent = "Lade Titel …";
  list.innerHTML = "";
  let r;
  try { r = await api(`/api/compare?uri=${encodeURIComponent(uri)}&name=${encodeURIComponent(name || "")}`); }
  catch (e) { $("#cmp-sum").textContent = "Abgleich nicht möglich: " + (e.message || "Streaming nicht verbunden."); return; }
  $("#cmp-sum").textContent = `${r.owned} von ${r.total} Titeln als Datei da · ${r.missing} fehlen`;
  $("#cmp-export").classList.toggle("hidden", !r.missing);
  list.innerHTML = r.tracks.map((t) => `<div class="cmp-row ${t.owned ? "have" : "miss"}"><span class="mark">${t.owned ? "✓" : "–"}</span><div><b>${esc(t.title)}</b><small>${esc(t.artist || "")}${t.owned ? ` · ${esc(t.owned)}` : ""}</small></div></div>`).join("")
    || `<div class="empty">Keine Titel in dieser Liste.</div>`;
  $("#st-login").onclick = safe(showLogin);
}

/* --- Streaming einrichten (Music Assistant): Vollbild-Seite --------------------------- */
let maTimer = null, maOpenedAt = 0;
const MA_SVC = {
  spotify: { name: "Spotify", need: "Premium-Konto", steps: ["Einstellungen → Musikanbieter → „Spotify“ hinzufügen", "„Anmelden“ antippen – der Browser am Handy öffnet Spotify", "Konto freigeben, zurück zu Music Assistant, speichern"] },
  tidal: { name: "Tidal", need: "HiFi-Konto", steps: ["Einstellungen → Musikanbieter → „Tidal“ hinzufügen", "Link antippen und bei Tidal anmelden", "Zurück zu Music Assistant, speichern"] },
  ytmusic: { name: "YouTube Music", need: "Cookie aus dem Browser", steps: ["Einstellungen → Musikanbieter → „YouTube Music“", "Anleitung in Music Assistant: Cookie aus dem Browser einfügen", "Speichern"] },
};

async function showLogin() { await openMaSetup(); }

async function openMaSetup() {
  $("#ma-sheet").classList.remove("hidden");
  maOpenedAt = Date.now();
  await refreshMaSetup();
  clearInterval(maTimer);
  maTimer = setInterval(refreshMaSetup, 3000);
}
function closeMaSetup() { clearInterval(maTimer); maTimer = null; $("#ma-sheet").classList.add("hidden"); }

async function refreshMaSetup() {
  if ($("#ma-sheet").classList.contains("hidden")) { clearInterval(maTimer); return; }
  try { renderMaSetup(await api("/api/streaming/login")); }
  catch (e) { $("#ma-main").innerHTML = `<div class="ma-box warn"><h3>Soundpi antwortet nicht</h3><p class="small">${esc(e.message || e)}</p></div>`; }
}

function renderMaSetup(r) {
  const h = r.health || {};
  const installing = !!h.installing;
  const provs = h.providers || [];
  const connectedSvc = provs.filter((p) => p.available).map((p) => p.domain);
  // Schritte: Zustand aus der Gesundheitsprüfung ableiten
  const steps = [
    { t: "Installiert", s: h.installed ? "ok" : installing ? "now" : "bad",
      d: h.installed ? "Python-Umgebung unter /opt/soundpi/ma" : installing ? "wird gerade installiert …" : "noch nicht installiert" },
    { t: "Dienst läuft", s: h.service === "active" ? "ok" : h.service && h.service.startsWith("activating") ? "now" : h.installed ? "bad" : "",
      d: h.service ? `${h.unit || ""} · ${h.service}` : "Dienst nicht eingerichtet" },
    { t: "Antwortet", s: h.reachable ? "ok" : h.service === "active" ? "now" : "",
      d: h.reachable ? "Port 8095 erreichbar" : h.service === "active" ? "startet, dauert beim ersten Mal Minuten" : "nicht erreichbar" },
    { t: "Soundpi angemeldet", s: h.connected ? "ok" : h.reachable ? (h.token ? "now" : "bad") : "",
      d: h.connected ? "verbunden" : h.token ? "Token vorhanden, verbindet …" : "kein Token – Nachinstallieren legt es an" },
    { t: "Konten verbunden", s: connectedSvc.length ? "ok" : h.connected ? "now" : "",
      d: connectedSvc.length ? connectedSvc.map((d) => (MA_SVC[d] || { name: d }).name).join(", ") : "am Handy im Browser erledigen" },
  ];
  $("#ma-steps").innerHTML = steps.map((st, i) => `<li class="${st.s}"><i>${st.s === "ok" ? "✓" : st.s === "bad" ? "!" : i + 1}</i><div><b>${st.t}</b><small>${esc(st.d)}</small></div></li>`).join("");
  $("#ma-stepnote").textContent = installing ? "Bitte Gerät nicht ausschalten." : h.docker ? "Docker ist vorhanden (Ausweg möglich)." : "";

  const url = r.url || h.url || "";
  let main = "";
  if (installing) {
    const lines = h.install_progress || [];
    main += `<div class="ma-box run"><h3>Installation läuft …</h3>
      <p class="small muted">Music Assistant wird geladen und eingerichtet. Mit Internet dauert das 15–40 Minuten (rund 2 GB, zwei Pakete werden übersetzt). Musik läuft währenddessen weiter.</p>
      <div class="ma-bar"><i></i></div>
      <div class="ma-kv"><span>Seit dem Öffnen: <b>${fmtSince(maOpenedAt)}</b></span><span>Protokoll: <b>/var/log/soundpi-install.log</b></span></div>
      <pre class="ma-log" id="ma-plog">${esc(lines.join("\n") || "… warte auf die ersten Zeilen …")}</pre></div>`;
  } else if (!h.reachable) {
    const why = !h.installed ? "Music Assistant ist nicht installiert – die Installation ist fehlgeschlagen oder wurde nie ausgeführt."
      : h.service === "active" ? "Der Dienst läuft, antwortet aber noch nicht. Der erste Start dauert einige Minuten."
      : h.service && h.service.startsWith("failed") ? "Der Dienst ist abgestürzt. Das Protokoll unten zeigt den Grund."
      : "Der Dienst läuft nicht.";
    const jlog = (h.log || []).length ? `<p class="small muted" style="margin-top:8px">Dienst-Protokoll (journal):</p><pre class="ma-log">${esc(h.log.join("\n"))}</pre>` : "";
    const ilog = (h.install_log || []).length ? `<p class="small muted" style="margin-top:8px">Installationsprotokoll (ma-native.sh):</p><pre class="ma-log">${esc(h.install_log.join("\n"))}</pre>` : "";
    const warn = (h.warnings || []).map((w) => `<p class="small" style="color:var(--warn)">${esc(w)}</p>`).join("");
    main += `<div class="ma-box warn"><h3>Music Assistant läuft nicht</h3><p class="small">${esc(why)}</p>${warn}
      <div class="actions">
        <button class="btn" id="ma-restart"><i data-icon="restart"></i>Neu starten</button>
        <button class="btn accent" id="ma-reinstall"><i data-icon="cloud"></i>Nachinstallieren</button>
        <button class="btn" id="ma-docker"><i data-icon="cloud"></i>Über Docker</button>
      </div>
      <p class="small muted">Nachinstallieren: eigene Python-Umgebung neu aufbauen (15–40 Min., braucht Internet). Über Docker: fertiges Paket als Ausweg${h.docker ? "" : ", lädt Docker dazu (~300 MB)"}.</p>
      ${jlog}${ilog}</div>`;
  } else {
    const creds = r.user ? `<dl><dt>Benutzer</dt><dd>${esc(r.user)}</dd><dt>Passwort</dt><dd>${esc(r.password || "nur am Display sichtbar")}</dd></dl>`
      : h.setup_done ? `<p class="small muted">Zugangsdaten stehen auf dem Pi in /etc/soundpi/music-assistant.txt.</p>`
      : `<p class="small muted">Noch kein Admin-Konto – „Nachinstallieren“ legt es an (nur in den ersten 15 Minuten nach dem Start von Music Assistant möglich).</p>`;
    const qr = h.qr && url ? `<img class="qr" alt="QR-Code" src="/api/streaming/qr.svg?u=${encodeURIComponent(url)}">` : "";
    main += `<div class="ma-hero"><div>
        <p class="small muted">Am Handy oder PC im selben WLAN öffnen (QR-Code scannen):</p>
        <div class="big">${esc(url)}</div>${creds}</div>${qr}</div>`;
    main += `<div class="ma-grid">` + (h.services || Object.keys(MA_SVC)).map((d) => {
      const s = MA_SVC[d] || { name: d, need: "", steps: [] };
      const on = connectedSvc.includes(d);
      return `<div class="ma-svc"><h4>${esc(s.name)}<span class="chip ${on ? "on" : ""}">${on ? "verbunden" : "offen"}</span></h4>
        ${s.need ? `<p class="small muted">Braucht: ${esc(s.need)}</p>` : ""}<ol>${s.steps.map((x) => `<li>${esc(x)}</li>`).join("")}</ol></div>`;
    }).join("") + `</div>`;
    main += `<div class="ma-box"><h3>Danach</h3><p class="small muted">Die Bibliothek erscheint unter „Streaming“ auf dem Display, Sprachbefehl „… auf Spotify/Tidal“. Bei Problemen: <b>Neu starten</b> oder <b>Prüfen</b> oben rechts.</p>
      <div class="actions"><button class="btn" id="ma-restart"><i data-icon="restart"></i>Music Assistant neu starten</button></div></div>`;
  }
  $("#ma-main").innerHTML = main;
  renderIcons($("#ma-main"));
  const plog = $("#ma-plog"); if (plog) plog.scrollTop = plog.scrollHeight;
  bindMaButtons();
}

function fmtSince(t0) {
  const s = Math.max(0, Math.round((Date.now() - t0) / 1000));
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${s % 60} s`;
}

function bindMaButtons() {
  const rs = $("#ma-restart");
  if (rs) rs.onclick = safe(async () => {
    rs.disabled = true; rs.textContent = "Startet …";
    const res = await api("/api/streaming/restart", {});
    toast(res.ok ? "Music Assistant neu gestartet – antwortet in 1–3 Minuten" : `Neustart fehlgeschlagen: ${res.output || ""}`);
    await refreshMaSetup();
  });
  const ri = $("#ma-reinstall");
  if (ri) ri.onclick = safe(async () => {
    if (!(await confirmDialog("Music Assistant nachinstallieren? Braucht Internet, dauert 15–40 Minuten; Musik läuft weiter."))) return;
    await api("/api/system/mode", { streaming: true });
    toast("Installation läuft – Fortschritt hier auf der Seite");
    await refreshMaSetup();
  });
  const rd = $("#ma-docker");
  if (rd) rd.onclick = safe(async () => {
    if (!(await confirmDialog("Music Assistant über Docker installieren? Braucht Internet, dauert 10–20 Minuten; die eigene Python-Umgebung wird nicht mehr genutzt."))) return;
    await api("/api/system/mode", { streaming: true, ma_docker: true });
    toast("Installation über Docker läuft – Fortschritt hier auf der Seite");
    await refreshMaSetup();
  });
}

function initMaSetup() {
  $("#ma-close").onclick = closeMaSetup;
  $("#ma-refresh").onclick = safe(refreshMaSetup);
}

/* --- Bildschirmtastatur ----------------------------------------------------------- */
const KEYS = [
  ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "ß"],
  ["q", "w", "e", "r", "t", "z", "u", "i", "o", "p", "ü"],
  ["a", "s", "d", "f", "g", "h", "j", "k", "l", "ö", "ä"],
  ["y", "x", "c", "v", "b", "n", "m", "-", "'", "&", "BS"],
  ["SPACE", "GO"],
];
let kbdDone = null;
function keyboard(initial, done) {
  kbdDone = done;
  $("#kbd-text").textContent = initial || "";
  $("#kbd").classList.remove("hidden");
}
function initKeyboard() {
  $("#kbd-keys").innerHTML = KEYS.map((row) => `<div class="kbd-row">${row.map((k) => {
    if (k === "BS") return `<button data-k="BS" class="wide" aria-label="Löschen">${icon("backspace")}</button>`;
    if (k === "SPACE") return `<button data-k=" " class="space">Leerzeichen</button>`;
    if (k === "GO") return `<button data-k="GO" class="go">Suchen</button>`;
    return `<button data-k="${esc(k)}">${esc(k)}</button>`;
  }).join("")}</div>`).join("");
  const text = $("#kbd-text");
  $("#kbd-keys").addEventListener("pointerdown", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    e.preventDefault();
    const k = b.dataset.k;
    if (k === "BS") text.textContent = text.textContent.slice(0, -1);
    else if (k === "GO") { $("#kbd").classList.add("hidden"); if (kbdDone) kbdDone(text.textContent); }
    else if (text.textContent.length < 60) text.textContent += k;
  });
  $("#kbd-close").onclick = () => $("#kbd").classList.add("hidden");
}

/* --- Bluetooth -------------------------------------------------------------------- */
let pairTimer = null;
const BT_KIND = { speaker: "Lautsprecher/Kopfhörer", phone: "Handy", other: "Gerät" };
function btOutputFor(path) {
  const o = S.bt_output;
  return !!(o && o.active && (o.device === path || (o.device && o.device.path === path)));
}
function renderBluetooth() {
  const bt = S.bluetooth;
  const btn = $("#bt-pair"), scan = $("#bt-scan");
  if (!bt || !bt.available) {
    $("#bt-status").textContent = bt ? `Nicht verfügbar – ${bt.status}` : "Nicht eingerichtet";
    $("#bt-devices").innerHTML = ""; $("#bt-found").innerHTML = "";
    $("#bt-found-title").classList.add("hidden");
    $("#bt-out").textContent = ""; $("#bt-call").textContent = "";
    btn.disabled = true; scan.disabled = true;
    return;
  }
  btn.disabled = false; scan.disabled = !!bt.scanning;
  const connected = bt.devices.filter((d) => d.connected);
  // Mehrere Funkmodule (internes Bluetooth + USB-Stick): Handy über den Hauptadapter, Kopfhörer über den Rest
  const adapters = bt.adapters || [];
  const multi = adapters.length >= 2;
  const adName = (id) => (id === "hci0" ? "intern" : `Stick ${id || "?"}`);
  const adTag = (id) => (multi && id ? ` · ${adName(id)}` : "");
  const main = adapters.find((a) => a.main) || adapters[0];
  const others = adapters.filter((a) => a !== main).map((a) => adName(a.id)).join(", ");
  const multiHint = multi ? ` – ${adapters.length} Funkmodule: Handy über ${adName(main && main.id)}, Kopfhörer über ${others}.` : "";
  $("#bt-status").textContent = (bt.pairing
    ? `Sichtbar als „${bt.name}“ – jetzt am Handy unter Bluetooth „${bt.name}“ wählen.`
    : bt.pairing_with ? "Kopplung läuft …"
    : connected.length ? `Verbunden mit ${connected.map((d) => d.name).join(", ")}`
    : "Bereit. Handy: „Handy koppeln“, dann am Handy wählen. Lautsprecher: in Kopplungsmodus bringen, dann „Lautsprecher suchen“.") + multiHint;
  btn.classList.toggle("pairing", bt.pairing);
  $("span", btn).textContent = bt.pairing ? `Sichtbar (${bt.pairing_left} s) – beenden` : "Handy koppeln";
  $("span", scan).textContent = bt.scanning ? `Suche läuft (${bt.scan_left} s)` : "Lautsprecher suchen";
  const out = S.bt_output;
  $("#bt-devices").innerHTML = bt.devices.map((d) => {
    const isOut = btOutputFor(d.path);
    const outBtn = d.kind === "speaker" && out && out.available !== false
      ? `<button data-bt="output" data-path="${esc(d.path)}" class="${isOut ? "on" : ""}">${isOut ? "Ausgang aus" : "Als Ausgang"}</button>` : "";
    return `<li class="${d.connected ? "active" : ""}"><i></i>${esc(d.name)} <small>${BT_KIND[d.kind] || ""}${adTag(d.adapter)}${isOut ? " · spielt Soundpi-Ton" : ""}</small>
    <span class="btbtns">${outBtn}${d.connected ? `<button data-bt="disconnect" data-path="${esc(d.path)}">Trennen</button>`
                  : `<button data-bt="connect" data-path="${esc(d.path)}">Verbinden</button><button data-bt="forget" data-path="${esc(d.path)}">Entfernen</button>`}</span></li>`;
  }).join("");
  const found = bt.found || [];
  $("#bt-found-title").classList.toggle("hidden", !found.length && !bt.scanning);
  $("#bt-found-title").textContent = found.length ? "Gefunden – zum Koppeln antippen:" : "Suche … (Lautsprecher muss im Kopplungsmodus sein)";
  $("#bt-found").innerHTML = found.map((d) => `<li class="found" data-bt="pair" data-path="${esc(d.path)}"><i></i>${esc(d.name)}
    <small>${BT_KIND[d.kind] || ""}${adTag(d.adapter)}${d.rssi != null ? ` · Signal ${d.rssi} dBm` : ""}</small></li>`).join("");
  if (!out) $("#bt-out").textContent = "";
  else if (out.available === false) $("#bt-out").textContent = `Bluetooth-Ausgang: ${out.problem || "nicht verfügbar"}`;
  else if (out.mode === "unsupported") $("#bt-out").textContent = `Bluetooth-Ausgang: ${out.problem || "in dieser Betriebsart nicht möglich"}`;
  else if (out.active) $("#bt-out").textContent = `Ausgang: ${(out.device && out.device.name) || "Bluetooth-Lautsprecher"}${out.running ? " – Ton läuft über Bluetooth." : " – wird verbunden …"}${out.problem ? ` (${out.problem})` : ""}`;
  else $("#bt-out").textContent = "Ausgang: Lautsprecher am Soundpi. Ein gekoppelter Bluetooth-Lautsprecher lässt sich oben „Als Ausgang“ wählen.";
  const c = S.call;
  $("#bt-call").textContent = !c ? "" : c.available === false ? `Freisprechen: ${c.problem || "kein Handy mit Telefonprofil verbunden"}`
    : `Freisprechen bereit${c.phone ? ` (${c.phone})` : ""}: Anrufe erscheinen am Display, Sprachbefehl „Anruf annehmen“ / „Auflegen“.`;
  $("#btout-chip").classList.toggle("hidden", !(out && out.active));
  clearTimeout(pairTimer);
  if (bt.pairing || bt.scanning) pairTimer = setTimeout(() => {
    if (!S.bluetooth) return;
    S.bluetooth.pairing_left = Math.max(0, S.bluetooth.pairing_left - 1); S.bluetooth.pairing = S.bluetooth.pairing_left > 0;
    S.bluetooth.scan_left = Math.max(0, (S.bluetooth.scan_left || 0) - 1); S.bluetooth.scanning = S.bluetooth.scan_left > 0;
    renderBluetooth();
  }, 1000);
}
function initBluetooth() {
  $("#bt-pair").onclick = safe(async () => {
    const on = !(S.bluetooth && S.bluetooth.pairing);
    await api("/api/bluetooth/pairing", { on });
    if (on) toast(`Am Handy unter Bluetooth „${S.bluetooth.name}“ wählen`);
  });
  $("#bt-scan").onclick = safe(async () => {
    await api("/api/bluetooth/scan", { seconds: 15 });
    toast("Lautsprecher in den Kopplungsmodus bringen – Treffer erscheinen gleich");
  });
  const onBt = safe(async (e) => {
    const b = e.target.closest("[data-bt]"); if (!b) return;
    const act = b.dataset.bt, path = b.dataset.path;
    if (act === "forget" && !(await confirmDialog("Gerät entfernen?"))) return;
    if (act === "pair") { toast("Kopplung läuft …"); await api("/api/bluetooth/pair", { path }); toast("Gekoppelt"); return; }
    if (act === "connect") { await api("/api/bluetooth/pair", { path }); return; }
    if (act === "output") {
      const on = !btOutputFor(path);
      await api("/api/bluetooth/output", { path: on ? path : null });
      toast(on ? "Ton geht jetzt an den Bluetooth-Lautsprecher" : "Ton wieder am Soundpi");
      return;
    }
    await api(`/api/bluetooth/${act}`, { path });
  });
  $("#bt-devices").addEventListener("click", onBt);
  $("#bt-found").addEventListener("click", onBt);
}

/* --- Telefonat (Freisprechen) ------------------------------------------------------ */
let callHidden = false, callTimer = null;
const CALL_TITLE = { incoming: "Eingehender Anruf", outgoing: "Anruf wird aufgebaut …", active: "Telefonat" };
function fmtCall(sec) { sec = Math.max(0, Math.floor(sec)); return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`; }
function renderCall() {
  const c = S.call;
  const live = !!(c && c.status && c.status !== "idle");
  const ov = $("#call");
  $("#call-chip").classList.toggle("hidden", !live);
  $("#call-chip").classList.toggle("call-active", live && c.status === "active");
  clearTimeout(callTimer);
  if (!live) { ov.classList.add("hidden"); callHidden = false; return; }
  if (c.status === "incoming") { callHidden = false; wake(); }
  ov.classList.toggle("hidden", callHidden);
  ov.dataset.status = c.status;
  $("#call-title").textContent = CALL_TITLE[c.status] || "Anruf";
  const who = [c.name, c.number].filter(Boolean).join(" · ") || "Unbekannte Nummer";
  const dur = c.status === "active" && c.since ? ` · ${fmtCall(Date.now() / 1000 - clockOffset - c.since)}` : "";
  $("#call-sub").textContent = `${who}${dur}${c.phone ? ` · über ${c.phone}` : ""}${c.audio ? "" : c.status === "active" ? " · Ton noch am Handy" : ""}`;
  $("#call-answer").classList.toggle("hidden", c.status !== "incoming");
  $("#call-hangup").textContent = c.status === "incoming" ? "Ablehnen" : "Auflegen";
  $("span", $("#call-chip")).textContent = c.status === "active" ? `Telefonat${dur}` : CALL_TITLE[c.status];
  if (c.status === "active") callTimer = setTimeout(renderCall, 1000);
}
function initCall() {
  $("#call-answer").onclick = safe(async () => { const r = await api("/api/call/answer", {}); if (r && r.ok === false) toast(r.message || "Annehmen nicht möglich"); });
  $("#call-hangup").onclick = safe(async () => { const r = await api("/api/call/hangup", {}); if (r && r.ok === false) toast(r.message || "Auflegen nicht möglich"); });
  $("#call-hide").onclick = () => { callHidden = true; renderCall(); };
  $("#call-chip").onclick = () => { callHidden = false; renderCall(); };
}

/* --- Betriebsart (System) ----------------------------------------------------------- */
let modeInfo = null, modeSwitch = null, modeTimer = null;
const MODE_SHORT = { home: "Zuhause", car: "Auto", case: "Koffer", satellite: "Raum-Empfänger", full: "Vollpaket", screen: "Beamer-Pi" };
const MODULES = [
  ["voice", "Sprachsteuerung (offline)", "Weckwort „Hey Jarvis“, Befehle, Vorlesen – lädt ca. 150 MB Sprachmodelle"],
  ["streaming", "Streaming: Music Assistant", "Spotify, Tidal, YouTube Music am Display – lädt ca. 1 GB"],
  ["tidal", "Tidal Connect (inoffiziell)", "Soundpi in der Tidal-App als Gerät (Docker, ohne Titelanzeige)"],
  ["bluetooth", "Bluetooth", "Empfang vom Handy, Lautsprecher als Ausgang, Freisprechen"],
  ["dj", "DJ-Modus: Mixxx", "Auflegen mit USB-Controller (Numark Mixtrack …), Start am Display – lädt ca. 300 MB"],
];
function renderMode() {
  const card = $("#mode-card");
  if (!modeInfo) { card.classList.add("hidden"); return; }
  card.classList.remove("hidden");
  const m = modeInfo, running = !!(modeSwitch && modeSwitch.running), res = m.result || null;
  $("#mode-modules").innerHTML = MODULES.map(([k, label, hint]) =>
    `<div class="krow mod"><span>${label}<small>${esc(hint)}</small></span><button class="toggle ${m[k] ? "on" : ""}" data-module="${k}" role="switch" aria-checked="${!!m[k]}" ${running ? "disabled" : ""}><span></span></button></div>`).join("");
  $("#mode-full").classList.toggle("hidden", !!m.full || m.switchable === false);
  $("#mode-full").disabled = running;
  $("#mode-reboot").classList.toggle("hidden", running || !(res && res.reboot_needed));
  const logLines = running || (modeSwitch && modeSwitch.state === "failed") ? (modeSwitch.log || [])
    : res && res.warnings && res.warnings.length ? res.warnings.map((w) => "! " + w) : [];
  $("#mode-log").classList.toggle("hidden", !logLines.length);
  $("#mode-log").textContent = logLines.join("\n");
  const modes = Object.keys(m.modes || MODE_SHORT);
  $("#mode-chips").innerHTML = modes.map((k) => `<button data-mode="${k}" class="${k === m.profile ? "on" : ""}" ${running ? "disabled" : ""} title="${esc((m.modes || {})[k] || "")}">${MODE_SHORT[k] || k}</button>`).join("");
  $("#mode-dsp").classList.toggle("on", !!m.dsp);
  $("#mode-dsp").disabled = running;
  $("#mode-mr").innerHTML = [["off", "aus"], ["server", "Zentrale"], ["client", "Empfänger"]].map(([k, l]) =>
    `<button data-mr="${k}" class="${k === m.multiroom ? "on" : ""}" ${running ? "disabled" : ""}>${l}</button>`).join("");
  const when = res && res.finished ? new Date(res.finished * 1000).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" }) : "";
  $("#mode-info").textContent = running ? "Installation wird geändert – fehlende Bausteine werden geladen, Dienste starten neu. Das dauert je nach Umfang ein bis zehn Minuten …"
    : modeSwitch && modeSwitch.state === "failed" ? "Die letzte Änderung ist fehlgeschlagen – Protokoll unten bzw. journalctl -u soundpi-mode"
    : `${(m.modes || {})[m.profile] || m.profile}${m.full ? " · Vollpaket: alle Bausteine sind installiert." : ""}${when ? ` · zuletzt geändert ${when}` : ""}${res && res.reboot_needed ? " · Neustart nötig." : ""}`;
  $("#mode-note").textContent = m.switchable === false ? "Umschalten am Display ist nicht eingerichtet (Installer erneut ausführen)."
    : m.full ? "Umschalten dauert ein bis zwei Minuten; Musik stoppt dabei kurz."
    : "Umschalten und Bausteine lädt der Pi selbst nach (Internet nötig). „Vollpaket nachrüsten“ holt alles auf einmal – danach ist jede Betriebsart sofort da.";
  clearTimeout(modeTimer);
  if (running) modeTimer = setTimeout(loadSystem, 5000);
}
async function changeMode(body, text) {
  if (!(await confirmDialog(text))) return;
  const r = await api("/api/system/mode", body);
  if (r.ok === false) { toast(r.output || "Wechsel nicht gestartet"); return; }
  toast("Wechsel gestartet – bitte warten");
  modeSwitch = { running: true, state: "activating" }; renderMode();
  setTimeout(loadSystem, 3000);
}
function initMode() {
  $("#mode-chips").addEventListener("click", safe(async (e) => {
    const b = e.target.closest("[data-mode]"); if (!b || !modeInfo || b.dataset.mode === modeInfo.profile) return;
    await changeMode({ profile: b.dataset.mode }, `Betriebsart auf „${MODE_SHORT[b.dataset.mode] || b.dataset.mode}“ umstellen? Dienste starten neu, die Musik stoppt kurz.`);
  }));
  $("#mode-dsp").onclick = safe(async () => {
    if (!modeInfo) return;
    const on = !modeInfo.dsp;
    await changeMode({ profile: modeInfo.profile, dsp: on }, on ? "Klangprozessor einschalten? Equalizer, Weichen und Einmessen werden verfügbar; Dienste starten neu."
      : "Klangprozessor ausschalten? Lautstärke läuft dann direkt am HAT; Dienste starten neu.");
  });
  $("#mode-mr").addEventListener("click", safe(async (e) => {
    const b = e.target.closest("[data-mr]"); if (!b || !modeInfo || b.dataset.mr === modeInfo.multiroom) return;
    const l = { off: "aus", server: "Zentrale (verteilt Musik an weitere Räume, ca. 0,6 s Verzögerung)", client: "Empfänger" }[b.dataset.mr];
    await changeMode({ profile: modeInfo.profile, multiroom: b.dataset.mr }, `Multiroom auf „${l}“ stellen? Dienste starten neu.`);
  }));
  $("#mode-modules").addEventListener("click", safe(async (e) => {
    const b = e.target.closest("[data-module]"); if (!b || !modeInfo) return;
    const k = b.dataset.module, on = !modeInfo[k], [, label] = MODULES.find(([key]) => key === k) || [k, k];
    await changeMode({ [k]: on }, on ? `„${label}“ dazuschalten? Fehlende Programme werden geladen (Internet nötig); Dienste starten neu.`
      : `„${label}“ abschalten? Die Dienste werden gestoppt, Programmdateien bleiben; Dienste starten neu.`);
  }));
  $("#mode-full").onclick = safe(() => changeMode({ full: true },
    "Vollpaket nachrüsten? Alle Bausteine (Sprache, Streaming, Tidal Connect, Bluetooth, DJ-Modus, Klangprozessor, Fahrzeug, Multiroom) werden geladen – bis zu 2 GB, dauert einige Minuten. Danach lässt sich jede Betriebsart hier sofort wählen."));
  $("#mode-reboot").onclick = safe(async () => {
    if (!(await confirmDialog("Soundpi jetzt neu starten? Die Änderung braucht einen Neustart."))) return;
    await api("/api/system/reboot", {});
    toast("Neustart …");
  });
}

/* --- Service / Zugriff (System): SSH, Terminal, Desktop – ohne SSH ans System -------- */
let svc = null;
function renderService() {
  const card = $("#svc-card");
  if (!svc || !svc.available) { card.classList.toggle("hidden", !svc || !svc.problem); if (svc && svc.problem) $("#svc-info").textContent = svc.problem; return; }
  card.classList.remove("hidden");
  const host = netHost ? `${netHost}.local` : (netIp || "<adresse>");
  $("#svc-ssh").classList.toggle("on", svc.ssh === "on");
  $("#svc-ssh").setAttribute("aria-checked", svc.ssh === "on");
  $("#svc-ssh-hint").textContent = svc.ssh === "on" ? `an – ssh ${svc.user || "pi"}@${host}${netIp ? ` (${netIp})` : ""}` : "aus";
  $("#svc-info").textContent = svc.session === false ? "Keine Desktop-Sitzung gefunden – Terminal und Desktop gehen nur am Display."
    : svc.kiosk === false ? "Die Vollbild-Oberfläche ist beendet; der Desktop ist am Display zu sehen."
    : "Oberfläche läuft im Vollbild am Display.";
  $("#svc-terminal").disabled = svc.session === false || !svc.terminal;
  $("#svc-desktop").classList.toggle("hidden", svc.kiosk === false);
  $("#svc-kiosk").classList.toggle("hidden", svc.kiosk !== false);
}
async function loadService() {
  try { svc = await api("/api/system/service"); } catch (e) { svc = null; }
  renderService();
}
async function serviceAction(action, text) {
  if (text && !(await confirmDialog(text))) return;
  const r = await api("/api/system/service", { action });
  toast(r.output || (r.ok ? "Erledigt" : "Fehlgeschlagen"));
  if (r.service) { svc = r.service; renderService(); }
}
function initService() {
  $("#svc-ssh").onclick = safe(() => serviceAction(svc && svc.ssh === "on" ? "ssh-off" : "ssh-on",
    svc && svc.ssh === "on" ? "SSH-Zugang ausschalten?" : "SSH-Zugang einschalten? Anmeldung mit dem Benutzer und Passwort des Pi."));
  $("#svc-terminal").onclick = safe(() => serviceAction("terminal"));
  $("#svc-desktop").onclick = safe(() => serviceAction("desktop", "Oberfläche beenden und den Desktop zeigen? Zurück geht es über das Symbol „Soundpi“ auf dem Desktop oder vom Handy aus."));
  $("#svc-kiosk").onclick = safe(() => serviceAction("kiosk"));
}

/* --- Beamer / Party-Bild (System): /screen steuern ---------------------------------------- */
let screenCfg = null;
const SCREEN_MODE_SHORT = { auto: "Automatisch", cover: "Cover", visual: "Visualisierung", lyrics: "Liedtext", text: "Ankündigung", slideshow: "Diaschau", clock: "Uhr" };
function renderScreen() {
  if (!screenCfg) return;
  const s = screenCfg;
  const chip = (list, key, cur, short) => Object.keys(list).map((k) => `<button data-${key}="${k}" class="${k === cur ? "on" : ""}" title="${esc(list[k])}">${esc(short ? short[k] || k : list[k].split(" (")[0])}</button>`).join("");
  $("#screen-modes").innerHTML = chip(s.modes, "smode", s.mode, SCREEN_MODE_SHORT);
  $("#screen-themes").innerHTML = chip(s.themes, "stheme", s.theme);
  $("#screen-visuals").innerHTML = chip(s.visuals, "svisual", s.visual);
  const host = netHost ? `${netHost}.local` : (netIp || "<adresse>");
  $("#screen-info").textContent = `Adresse für Beamer, Fernseher oder zweiten Pi: http://${host}:8080/screen` +
    `${s.viewers ? ` · ${s.viewers} Anzeige${s.viewers > 1 ? "n" : ""} verbunden` : " · noch keine Anzeige verbunden"}` +
    ` · Pegel ${s.levels_source === "dsp" ? "vom Klangprozessor" : "zum Takt nachgebildet"}` +
    ` · Diaschau: ${s.pictures ? `${s.pictures} Bilder` : "keine Bilder"} in ${s.pictures_dir}`;
  $("#screen-text-off").classList.toggle("hidden", !s.text);
  $("#screen-text").querySelector("span").textContent = s.text ? `Ankündigung: „${s.text.slice(0, 24)}${s.text.length > 24 ? "…" : ""}“` : "Ankündigung …";
  $("#screen-wishes").classList.toggle("on", s.wishes !== false);
  $("#screen-boost").classList.toggle("on", !!s.boost);
  $("#screen-blackout").classList.toggle("on", !!s.blackout);
  $("#screen-blackout").querySelector("span").textContent = s.blackout ? "Beamer wieder an" : "Beamer dunkel";
  renderCountdown();
  renderParty();
  $("#screen-window").classList.toggle("on", !!(svc && svc.screen));
  $("#screen-window").querySelector("span").textContent = svc && svc.screen ? "Beamer-Fenster schließen" : "Beamer am 2. HDMI";
  $("#screen-note").textContent = "Party-Modus: Cover und Visualisierung im Wechsel, Visualisierungen rotieren, Auto-DJ (Stimmung Party) und Wunschbox an – „beenden“ stellt alles zurück. „Kleiner Beamer“: reines Schwarz, kräftige Farben, dicke Linien; dazu das Farbschema Kontrast. „Lichtorgel“: der Beamer als Partylicht an Wand oder Decke. „Beamer dunkel“ für Reden und Pausen. Liedtexte kommen von LRCLIB (Internet), zeitsynchron wie Karaoke. „Beamer am 2. HDMI“ öffnet ein zweites Fenster rechts neben dem Display (X11, Bildschirme nebeneinander anordnen). Ein alter Pi 4 als Beamer-Pi: sudo ./install.sh --profile screen --screen-server <diese adresse>.";
}
async function loadScreen() {
  try { screenCfg = await api("/api/screen"); } catch (e) { screenCfg = null; }
  renderScreen();
}
async function setScreen(body) {
  screenCfg = await api("/api/screen", body); renderScreen();
}
function initScreen() {
  const pick = (sel, key) => $(sel).addEventListener("click", safe(async (e) => {
    const b = e.target.closest(`[data-${key}]`); if (!b) return;
    await setScreen({ [{ smode: "mode", stheme: "theme", svisual: "visual" }[key]]: b.dataset[key] });
  }));
  pick("#screen-modes", "smode"); pick("#screen-themes", "stheme"); pick("#screen-visuals", "svisual");
  $("#screen-text").onclick = safe(async () => {
    const ask = (opts) => window.osk && window.osk.open ? window.osk.open(opts) : Promise.resolve(prompt(opts.title, opts.value));
    const text = await ask({ title: "Ankündigung auf dem Beamer (z. B. „Buffet ist eröffnet“)", value: (screenCfg && screenCfg.text) || "" });
    if (text === null) return;
    await setScreen({ text, text_seconds: 60 });
    toast(text ? "Ankündigung läuft 60 Sekunden auf dem Beamer" : "Ankündigung entfernt");
  });
  $("#screen-text-off").onclick = safe(() => setScreen({ text: "" }));
  $("#screen-wishes").onclick = safe(() => setScreen({ wishes: !(screenCfg && screenCfg.wishes !== false) }));
  $("#screen-boost").onclick = safe(() => setScreen({ boost: !(screenCfg && screenCfg.boost) }));
  $("#screen-blackout").onclick = safe(() => setScreen({ blackout: !(screenCfg && screenCfg.blackout) }));
  initCountdown();
  $("#screen-party").onclick = safe(async () => { await toggleParty(); await loadScreen(); });
  $("#screen-window").onclick = safe(async () => {
    const on = !(svc && svc.screen);
    await serviceAction(on ? "screen-on" : "screen-off", on ? "Zweites Fenster mit dem Party-Bild für einen Beamer am zweiten HDMI-Ausgang öffnen? Es erscheint rechts neben dem Display." : null);
    renderScreen();
  });
}

/* --- DJ-Modus (System): Mixxx mit USB-Controller starten -------------------------------- */
let dj = null;
let djStream = null;
function renderDj() {
  const card = $("#dj-card");
  const on = dj && (dj.enabled || dj.running);
  card.classList.toggle("hidden", !on);
  if (!on) return;
  if (!dj.available) {
    $("#dj-info").textContent = dj.problem || "DJ-Modus ist eingeschaltet, aber scripts/dj.sh fehlt – Installer erneut ausführen.";
    $("#dj-steps").innerHTML = ""; $("#dj-start").disabled = true; return;
  }
  const steps = [
    { ok: dj.installed, t: "Mixxx", d: dj.installed ? `Version ${dj.version || "?"}` : "nicht installiert – Baustein oben dazuschalten" },
    { ok: !!dj.controller, t: "Controller (USB)", d: dj.controller || "kein DJ-Controller erkannt – einstecken, dann „Prüfen“" },
    { ok: !!dj.card, t: "Audio", d: dj.card ? `über den Controller (${dj.card}): Master + Vorhören` : "über Soundpi-Gerät „music“ (nur Master, kein Vorhören)", soft: true },
    { ok: !!dj.mapping, t: "Tastenbelegung", d: dj.mapping ? dj.mapping.replace(".midi.xml", "") : "kein passendes Mapping – in Mixxx unter Einstellungen → Controller wählen", soft: true },
  ];
  $("#dj-steps").innerHTML = steps.map((s, i) => `<div class="${s.ok ? "ok" : s.soft ? "" : "bad"}"><i>${s.ok ? "✓" : i + 1}</i><div><b>${s.t}</b><small>${esc(s.d)}</small></div></div>`).join("");
  $("#dj-info").textContent = dj.running ? `Mixxx läuft im Vollbild${dj.since ? ` seit ${new Date(dj.since * 1000).toLocaleTimeString("de-DE", { timeStyle: "short" })}` : ""} – Soundpi pausiert solange.`
    : dj.session === false ? "Keine Desktop-Sitzung – Mixxx läuft nur am Display des Pi."
    : "Mixxx ist ein freies DJ-Programm (zwei Decks, Sync, Loops, Effekte). Musik aus dem Soundpi-Ordner; Streaming-Dienste gehen in Mixxx nicht.";
  $("#dj-start").classList.toggle("hidden", !!dj.running);
  $("#dj-start").disabled = !dj.installed || dj.session === false;
  $("#dj-stop").classList.toggle("hidden", !dj.running);
  $("#dj-note").textContent = dj.card ? "Master-Ausgang des Controllers an den Verstärker bzw. Live-Eingang des Koffers; Kopfhörer an den Controller. Beim ersten Start: Musikordner bestätigen, danach merkt sich Mixxx alles."
    : "Ohne Controller-Audio spielt Mixxx über die Soundpi-Anlage; Vorhören mit Kopfhörer geht dann nicht.";
}
/* --- Countdown auf dem Beamer ------------------------------------------------------------ */
function renderCountdown() {
  const s = screenCfg || {};
  const at = s.countdown_at ? new Date(s.countdown_at * 1000) : null;
  const fmtT = (d) => d.toLocaleTimeString("de-DE", { timeStyle: "short" });
  $("#cd-when").textContent = at ? `Countdown bis ${fmtT(at)} Uhr – Text: „${s.countdown_text || ""}“` : "Kein Countdown gesetzt.";
  $("#screen-countdown").classList.toggle("on", !!at);
  $("#screen-countdown").querySelector("span").textContent = at ? `Countdown ${fmtT(at)}` : "Countdown …";
  $("#cd-off").classList.toggle("hidden", !at);
}
function initCountdown() {
  const ask = (opts) => window.osk && window.osk.open ? window.osk.open(opts) : Promise.resolve(prompt(opts.title, opts.value));
  $("#screen-countdown").onclick = safe(async () => { renderCountdown(); $("#cd-overlay").classList.remove("hidden"); });
  $("#cd-close").onclick = () => $("#cd-overlay").classList.add("hidden");
  $("#cd-off").onclick = safe(async () => { await setScreen({ countdown_at: 0 }); renderCountdown(); toast("Countdown aus"); });
  $("#cd-text-btn").onclick = safe(async () => {
    const text = await ask({ title: "Text bei null (z. B. „Frohes neues Jahr!“)", value: (screenCfg && screenCfg.countdown_text) || "" });
    if (text === null) return;
    await setScreen({ countdown_text: text }); renderCountdown();
  });
  $("#cd-presets").onclick = safe(async (e) => {
    const b = e.target.closest("button[data-cd]"); if (!b) return;
    const v = b.dataset.cd, now = new Date(); let at;
    if (v === "midnight") { at = new Date(now); at.setHours(24, 0, 0, 0); }
    else if (v === "time") {
      const t = await ask({ title: "Uhrzeit (HH:MM)", value: "00:00" }); if (t === null) return;
      const m = /^(\d{1,2})[:.](\d{2})$/.exec(t.trim()); if (!m) { toast("Uhrzeit bitte als HH:MM"); return; }
      at = new Date(now); at.setHours(+m[1], +m[2], 0, 0); if (at <= now) at.setDate(at.getDate() + 1);
    } else { at = new Date(now.getTime() + (+v) * 60000); }
    await setScreen({ countdown_at: Math.round(at.getTime() / 1000) }); renderCountdown();
    toast(`Countdown bis ${at.toLocaleTimeString("de-DE", { timeStyle: "short" })} Uhr`);
  });
}
function renderDjStream() {
  const st = djStream, box = $("#dj-stream");
  box.classList.toggle("hidden", !st || !st.listening);
  if (!st || !st.listening) return;
  const song = st.title ? `${st.artist ? st.artist + " – " : ""}${st.title}` : "";
  $("#dj-stream-state").textContent = st.connected ? (st.live ? `läuft · ${st.bpm ? Math.round(st.bpm) + " BPM" : "Pegel live"}` : "verbunden") : "wartet";
  $("#dj-stream-state").className = "pill" + (st.connected ? " on" : "");
  $("#dj-stream-info").textContent = st.connected
    ? `Mixxx sendet seinen Mix${st.peer && st.peer !== "127.0.0.1" ? ` von ${st.peer}` : ""}${song ? ` – gerade: ${song}` : ""}. Der Beamer zeigt Titel und echte Pegel${st.playing ? ", die Anlage spielt den Mix" : ""}.`
    : `Mixxx (auf dem Pi oder einem Laptop im WLAN) kann seinen Mix hierher senden: Beamer mit Titel und echten Pegeln${st.aplay ? ", auf Wunsch Wiedergabe über die Anlage" : ""}. In Mixxx: Einstellungen → Live-Übertragung, Profil „Soundpi“ (wird beim Start angelegt), dann Optionen → Live-Übertragung (Strg+L).${st.ffmpeg ? "" : " ffmpeg fehlt: nur Titel, keine Pegel."}`;
  $("#dj-cred").innerHTML = [["Server (Icecast 2)", st.url ? st.url.replace(/\/dj\/stream$/, "") : `Port ${st.port}`], ["Mount", st.mount], ["Login / Passwort", `${st.login} / ${st.password}`]]
    .map(([k, v]) => `<div><small>${k}</small><code>${esc(v)}</code></div>`).join("");
  const b = $("#dj-stream-play");
  b.classList.toggle("on", !!st.play);
  b.classList.toggle("hidden", !st.aplay);
  b.querySelector("span").textContent = st.play ? "Spielt über die Anlage" : "Über die Anlage spielen";
  b.title = "Nur für Mixxx auf einem Laptop – läuft Mixxx hier am Pi, bleibt die Wiedergabe aus (Audio kommt vom Controller).";
}
async function loadDjStream() {
  try { djStream = await api("/api/dj/stream"); } catch (e) { djStream = null; }
  renderDjStream();
}
async function loadDj() {
  try { dj = await api("/api/dj"); } catch (e) { dj = null; }
  renderDj();
  await loadDjStream();
}
async function djAction(action, text) {
  if (text && !(await confirmDialog(text))) return;
  const r = await api("/api/dj", { action });
  toast(r.output || (r.ok ? "Erledigt" : "Fehlgeschlagen"));
  if (r.dj) { dj = r.dj; renderDj(); }
}
function initDj() {
  $("#dj-start").onclick = safe(() => djAction("start", "Mixxx im Vollbild starten? Die Soundpi-Wiedergabe pausiert; zurück zur Oberfläche über „Mixxx beenden“ (auch vom Handy aus) oder Mixxx schließen."));
  $("#dj-stop").onclick = safe(() => djAction("stop", "Mixxx beenden?"));
  $("#dj-refresh").onclick = safe(loadDj);
  $("#dj-stream-play").onclick = safe(async () => {
    djStream = await api("/api/dj/stream", { play: !(djStream && djStream.play) });
    renderDjStream();
    toast(djStream.play ? "Laptop-Mix läuft über die Anlage, sobald Mixxx sendet" : "Wiedergabe des Mixes aus");
  });
}

/* --- Scrollen mit Maus-artigen Touch-Displays: Ziehen in Listen/Karten scrollt ----------- */
function initDragScroll() {
  let el = null, startY = 0, startTop = 0, moved = false, pid = null, suppress = false;
  const scrollable = (t) => {
    for (let n = t; n && n !== document.body; n = n.parentElement) {
      const o = getComputedStyle(n).overflowY;
      if ((o === "auto" || o === "scroll") && n.scrollHeight > n.clientHeight + 2) return n;
    }
    return null;
  };
  document.addEventListener("pointerdown", (e) => {
    if (e.pointerType === "touch" || e.button !== 0 || e.target.closest(".slider, input, textarea, #kbd, .osk")) return;
    el = scrollable(e.target); if (!el) return;
    startY = e.clientY; startTop = el.scrollTop; moved = false; pid = e.pointerId;
  }, true);
  document.addEventListener("pointermove", (e) => {
    if (!el || e.pointerId !== pid) return;
    const dy = e.clientY - startY;
    if (!moved && Math.abs(dy) < 8) return;
    moved = true; el.scrollTop = startTop - dy;
  }, true);
  const end = () => { if (!el) return; const was = moved; el = null; if (was) { suppress = true; setTimeout(() => { suppress = false; }, 80); } };
  document.addEventListener("pointerup", end, true);
  document.addEventListener("pointercancel", end, true);
  document.addEventListener("click", (e) => { if (suppress) { e.stopPropagation(); e.preventDefault(); } }, true);
}

/* --- Fahr-Ansicht (Handbetrieb im Koffer) und Klangseite ------------------------- */
function renderCarChips(st) {
  const manual = !!(st.car && st.car.manual);
  $("#car-on").classList.toggle("hidden", !manual);
  $("#car-card").classList.toggle("hidden", !manual);
  $("#sound-chip").classList.toggle("hidden", !st.dsp);
}
function initCar() {
  const start = safe(async () => { await api("/api/car/mode", { active: true }); location.href = "/car"; });
  $("#car-on").onclick = start;
  $("#car-start").onclick = start;
}


/* --- Netz / WLAN (System) --------------------------------------------------------- */
let netNets = null, netSaved = [], netSel = null, netBusy = false, netProblem = "", netIp = null, netHost = "soundpi";
let netMsg = "", netHsBusy = false, netQrKey = "";   // letzte Fehlermeldung (bleibt stehen), Hotspot-Umschalten läuft, QR-Stand
function netHotspot() { return (S && S.network && S.network.hotspot) || null; }
function netSavedFor(ssid) { return netSaved.find((x) => x.ssid === ssid || x.name === ssid) || null; }
function netRows() {
  const rows = (netNets || []).map((n) => ({ ...n, saved: n.saved || !!netSavedFor(n.ssid) }));
  for (const x of netSaved) {
    if (!rows.some((r) => r.ssid === x.ssid)) rows.push({ ssid: x.ssid || x.name, signal: null, secure: true, saved: true, active: !!x.active, away: true });
  }
  return rows;
}
async function loadNet(scan) {
  netBusy = true; renderNet();
  try {
    const info = await api("/api/network");
    netSaved = Array.isArray(info.saved) ? info.saved : [];
    netProblem = info.ok === false ? info.message || "WLAN-Verwaltung nicht verfügbar" : "";
    if (scan && !netProblem) {
      const list = await api("/api/network/scan");
      netNets = Array.isArray(list) ? list : [];
      if (!Array.isArray(list) && list.message) netProblem = list.message;
    }
  } catch (e) { netProblem = e.message || "WLAN-Verwaltung nicht verfügbar"; }
  netBusy = false;
  renderNet();
}
function renderNet() {
  const n = S && S.network;
  const hs = netHotspot();
  const hsOn = !!(hs && hs.active);
  const host = netHost;
  let status = netProblem || "";
  if (!status) {
    if (netBusy) status = "Suche Netze …";
    else if (!n) status = "Netzstatus unbekannt";
    else if (hsOn && n.kind === "none") status = `Eigenes WLAN „${hs.ssid}“ aktiv${hs.auto ? " (automatisch, kein Netz gefunden)" : ""}${hs.clients != null ? ` · ${hs.clients} Gerät${hs.clients === 1 ? "" : "e"}` : ""}`;
    else if (!n.online) status = n.kind && n.kind !== "none" ? `Verbunden (${n.kind === "wifi" ? n.ssid || "WLAN" : n.kind}), aber kein Internet` : "Nicht verbunden";
    else status = n.kind === "wifi" ? `WLAN „${n.ssid}“${n.signal ? ` · ${n.signal} %` : ""}${n.metered ? " · getaktet" : ""}`
      : n.kind === "ethernet" ? "Kabel (LAN)" : `Verbunden (${n.kind})`;
  }
  setTextSafe("#net-status", status);
  setTextSafe("#net-addr", hsOn ? `Vom Handy im eigenen WLAN: ${hs.url || "http://" + hs.ip}` : netIp ? `Adresse ${netIp} · im Browser: http://${host}.local` : "");
  const msg = $("#net-msg");
  if (msg) { msg.textContent = netMsg; msg.classList.toggle("hidden", !netMsg); }
  $("#net-scan").disabled = netBusy || hsOn;
  renderHotspot(hs);
  const rows = netRows();
  $("#net-list").innerHTML = rows.length ? rows.map((r) => {
    const x = netSavedFor(r.ssid);
    const info = [r.active ? "verbunden" : r.saved ? "gespeichert" : r.secure ? "gesichert" : "offen",
      x && x.metered ? "getaktet" : "", r.away ? "nicht in Reichweite" : r.signal != null ? `${r.signal} %` : ""].filter(Boolean).join(" · ");
    const btns = r.ssid === netSel ? `<span class="netbtns">
        ${r.active || r.away ? "" : `<button data-net="connect">Verbinden</button>`}
        ${x ? `<button data-net="metered">${x.metered ? "Getaktet: an" : "Getaktet: aus"}</button><button class="danger" data-net="forget">Vergessen</button>` : ""}
      </span>` : "";
    return `<li class="${r.active ? "active" : ""} ${r.ssid === netSel ? "sel" : ""}" data-ssid="${esc(r.ssid)}"><i></i>${esc(r.ssid)}<small>${esc(info)}</small>${btns}</li>`;
  }).join("") : `<li class="empty">${netBusy ? "Suche …" : netNets ? "Keine Netze gefunden" : "„Netze suchen“ antippen"}</li>`;
}
function setTextSafe(sel, t) { const el = $(sel); if (el) el.textContent = t; }
function renderHotspot(hs) {
  const tog = $("#net-hs"), box = $("#net-hs-box");
  if (!tog || !box) return;
  const on = !!(hs && hs.active);
  tog.classList.toggle("on", on);
  tog.disabled = netHsBusy || !hs || !!netProblem;
  setTextSafe("#net-hs-sub", !hs ? "Nicht verfügbar" : netHsBusy ? "Wird umgeschaltet …"
    : on ? (hs.auto ? "Automatisch eingeschaltet, weil kein Netz gefunden wurde" : "Läuft – das Heimnetz ist dafür getrennt")
    : "Für Orte ohne Router: Soundpi spannt selbst ein WLAN auf");
  box.classList.toggle("hidden", !on);
  if (!on) return;
  setTextSafe("#net-hs-ssid", hs.ssid || "");
  setTextSafe("#net-hs-pw", hs.password || "");
  setTextSafe("#net-hs-url", hs.url || `http://${hs.ip}`);
  const warn = $("#net-hs-warn");
  warn.textContent = hs.reachable === false ? "Die Oberfläche ist nur am Display freigegeben – in /etc/soundpi/config.toml http_host = \"0.0.0.0\" setzen (Installer erneut ausführen)." : "";
  warn.classList.toggle("hidden", !warn.textContent);
  const img = $("#net-hs-qr");
  const key = `${hs.ssid}\u0000${hs.password}`;
  if (hs.qr === false) { img.classList.add("hidden"); netQrKey = ""; return; }
  if (key !== netQrKey) {                      // nur neu laden, wenn sich Name/Passwort geändert haben
    netQrKey = key;
    img.classList.remove("hidden");
    img.onerror = () => img.classList.add("hidden");     // 404: kein segno auf dem Pi
    img.src = `/api/network/hotspot/qr.svg?v=${Date.now()}`;
  }
}
async function hotspotEdit() {
  const hs = netHotspot() || { ssid: "Soundpi", password: "" };
  const ask = (opts) => window.osk && window.osk.open ? window.osk.open(opts)
    : new Promise((resolve) => keyboard(opts.value, resolve));
  const ssid = await ask({ title: "Name des eigenen WLANs (1–32 Zeichen)", value: hs.ssid || "", layout: "text" });
  if (ssid === null) return;
  if (!ssid.trim() || ssid.length > 32) { toast("Der Netzname muss 1 bis 32 Zeichen haben"); return; }
  const pw = await ask({ title: `Passwort für „${ssid}“ (8–63 Zeichen)`, value: hs.password || "", layout: "text" });
  if (pw === null) return;
  if (pw.length < 8 || pw.length > 63) { toast("Das Passwort muss 8 bis 63 Zeichen haben"); return; }
  const r = await api("/api/network/hotspot", { ssid, password: pw });
  netMsg = r.ok === false ? r.message || "Ändern fehlgeschlagen" : "";
  toast(r.message || (r.ok ? "Gespeichert" : "Ändern fehlgeschlagen"));
  if (r.hotspot && S && S.network) { S.network.hotspot = r.hotspot; }
  renderNet();
}
async function hotspotToggle() {
  const hs = netHotspot();
  if (!hs || netHsBusy) return;
  const on = !hs.active;
  const text = on ? `Eigenes WLAN „${hs.ssid}“ einschalten? Die Verbindung zum Heimnetz wird dafür getrennt.`
    : "Eigenes WLAN ausschalten? Soundpi verbindet sich wieder mit bekannten Netzen.";
  if (!(await confirmDialog(text))) return;
  netHsBusy = true; netMsg = ""; renderNet();
  try {
    const r = await api("/api/network/hotspot", { on });
    netMsg = r.ok === false ? r.message || "Umschalten fehlgeschlagen" : "";
    toast(r.message || (r.ok ? "OK" : "Umschalten fehlgeschlagen"));
    if (r.hotspot && S && S.network) { S.network.hotspot = r.hotspot; }
  } catch (e) { netMsg = e.message || "Umschalten fehlgeschlagen"; toast(netMsg); }
  netHsBusy = false;
  renderNet();
  setTimeout(loadSystem, 3000);
}
function infoDialog(html) { $("#info-body").innerHTML = html; $("#info").classList.remove("hidden"); }
async function netAction(action, ssid) {
  const row = netRows().find((r) => r.ssid === ssid);
  if (!row) return;
  const x = netSavedFor(row.ssid);
  if (action === "connect") {
    const body = { ssid: row.ssid };
    if (!x && row.secure) {
      const pw = await window.osk.open({ title: `Passwort für „${row.ssid}“`, value: "", password: true });
      if (pw === null) return;
      if (pw.length < 8) { toast("WLAN-Passwörter haben mindestens 8 Zeichen"); return; }
      body.password = pw;
    }
    toast(`Verbinde mit ${row.ssid} …`);
    netMsg = ""; renderNet();
    let r;
    try { r = await api("/api/network/connect", body); } catch (e) { r = { ok: false, message: e.message }; }
    // Der Toast verschwindet nach 2,6 s – die Fehlermeldung bleibt in der Karte stehen (#net-msg)
    netMsg = r.ok ? "" : `„${row.ssid}“: ${r.message || "Verbinden fehlgeschlagen"}`;
    toast(r.message || (r.ok ? "Verbunden" : "Verbinden fehlgeschlagen"));
    setTimeout(loadSystem, 3000);
  } else if (action === "metered" && x) {
    const r = await api("/api/network/metered", { name: x.name, metered: !x.metered });
    netMsg = r.ok === false ? r.message || "Ändern fehlgeschlagen" : "";
    if (r.ok === false) toast(netMsg);
  } else if (action === "forget" && x) {
    if (!(await confirmDialog(`„${row.ssid}“ vergessen?`))) return;
    const r = await api("/api/network/forget", { name: x.name });
    netMsg = r.ok === false ? r.message || "Vergessen fehlgeschlagen" : "";
    if (r.ok === false) toast(netMsg); else netSel = null;
  }
  await loadNet(action !== "metered");
}
function initNet() {
  $("#net-scan").onclick = safe(() => loadNet(true));
  $("#net-hs").onclick = safe(hotspotToggle);
  $("#net-hs-edit").onclick = safe(hotspotEdit);
  $("#net-list").onclick = safe(async (e) => {
    const b = e.target.closest("button[data-net]");
    const li = e.target.closest("li[data-ssid]");
    if (!li) return;
    if (b) { await netAction(b.dataset.net, li.dataset.ssid); return; }
    netSel = netSel === li.dataset.ssid ? null : li.dataset.ssid;
    renderNet();
  });
  $("#net-info").onclick = () => infoDialog(`<h3>Feste Adresse im Heimnetz</h3>
    <p>Soundpi holt sich seine Adresse per DHCP vom Router. Damit sie gleich bleibt, im Router eine
    <b>Reservierung</b> für das Gerät „${esc(netHost)}“ anlegen (FRITZ!Box: Heimnetz → Netzwerk →
    Gerät bearbeiten → „Diesem Netzwerkgerät immer die gleiche IPv4-Adresse zuweisen“).</p>
    <p>Ohne feste Adresse erreichst du Soundpi im selben Netz unter <b>http://${esc(netHost)}.local</b>
    (Apple, Linux, Android ab 12, Windows 10+). Falls das nicht geht: die Adresse oben in der Karte ablesen.</p>
    <p>Ein Handy-Hotspot: Netz verbinden und „Getaktet: an“ setzen – dann lädt Soundpi dort keine Updates.</p>
    <p><b>Ohne Router</b> (Montage, Auto): „Eigenes WLAN“ einschalten – das Handy verbindet sich mit dem
    Soundpi-WLAN (QR-Code) und öffnet <b>http://10.42.0.1:8080</b>. Findet Soundpi nach dem Start kein
    Netz, schaltet er das eigene WLAN von selbst ein.</p>`);
}

/* --- Kindermodus (Elternseite) --------------------------------------------------- */
const KIND_LABEL = { radio: "Radio", library: "Eigene Musik", streaming: "Streaming" };
function kidsTileFor(kind, ref) {
  return S && S.kids ? S.kids.tiles.find((t) => t.kind === kind && JSON.stringify(t.ref) === JSON.stringify(ref)) : null;
}

/** Gedrückthalten (0,6 s) auf Elementen eines Containers; der folgende Klick wird geschluckt. */
function longPress(container, selector, handler) {
  let timer = null, fired = false, start = null;
  container.addEventListener("pointerdown", (e) => {
    const el = e.target.closest(selector); if (!el) return;
    fired = false; start = { x: e.clientX, y: e.clientY };
    timer = setTimeout(() => { fired = true; handler(el); }, 600);
  });
  const cancel = () => clearTimeout(timer);
  container.addEventListener("pointerup", cancel);
  container.addEventListener("pointercancel", cancel);
  container.addEventListener("pointermove", (e) => {
    if (start && Math.hypot(e.clientX - start.x, e.clientY - start.y) > 15) cancel();
  });
  container.addEventListener("click", (e) => {
    if (fired) { e.stopPropagation(); e.preventDefault(); fired = false; }
  }, true);
}

function kidsSheet(item) {
  const existing = kidsTileFor(item.kind, item.ref);
  $("#sheet-title").textContent = item.name;
  const full = S.kids.tiles.length >= S.kids.max_tiles;
  $("#sheet-actions").innerHTML = existing
    ? `<button class="btn danger" data-a="drop">Aus dem Kindermodus entfernen</button>`
    : `<button class="btn accent" data-a="add" ${full ? "disabled" : ""}>🧸 Für Kinder: als Kachel hinzufügen</button>
       ${full ? `<p class="muted small">Schon ${S.kids.max_tiles} Kacheln – bitte erst eine entfernen. Wenige Kacheln sind für Kleinkinder einfacher.</p>` : ""}`;
  $("#sheet-actions").insertAdjacentHTML("beforeend", `<button class="btn ghost" data-a="close">Abbrechen</button>`);
  $("#sheet").classList.remove("hidden");
  $("#sheet-actions").onclick = safe(async (e) => {
    const a = e.target.closest("[data-a]"); if (!a) return;
    $("#sheet").classList.add("hidden");
    if (a.dataset.a === "add") {
      await api("/api/kids/tiles", item);
      toast("Kachel für den Kindermodus gespeichert");
    } else if (a.dataset.a === "drop") {
      await api(`/api/kids/tiles/${existing.id}`, undefined, "DELETE");
      toast("Kachel entfernt");
    }
  });
}

function renderKids() {
  const k = S.kids;
  if (!k) return;
  $("#kids-info").textContent = k.tiles.length
    ? `${k.tiles.length} von ${k.max_tiles} Kacheln. Neue Kachel: unter Radio, Musik oder Streaming etwas gedrückt halten.`
    : "Noch keine Kacheln. Unter Radio, Musik oder Streaming etwas gedrückt halten → „Für Kinder“.";
  $("#ks-max_volume").textContent = `${k.max_volume} %`;
  $("#ks-sleep_minutes").textContent = k.sleep_minutes ? `${k.sleep_minutes} min` : "aus";
  $("#ks-calm_after").textContent = `${k.calm_after} s`;
  $("#ks-voice").classList.toggle("on", k.voice);
  if (!$("#kedit").classList.contains("hidden")) renderKidsEditor();
}

let symbolFor = null;
function renderKidsEditor() {
  const k = S.kids;
  $("#kedit-list").innerHTML = k.tiles.length ? k.tiles.map((t, i) => `
    <div class="krow2" data-id="${t.id}">
      <span class="kpic" style="background:${t.color}">${t.image ? `<img src="${esc(t.image)}" alt="">` : esc(t.symbol || "🎵")}</span>
      <b>${esc(t.name)}<small>${KIND_LABEL[t.kind]}</small></b>
      <button data-k="sym" aria-label="Bild ändern">${esc(t.symbol || "🖼")}</button>
      <button data-k="up" ${i === 0 ? "disabled" : ""} aria-label="Nach vorn">↑</button>
      <button data-k="down" ${i === k.tiles.length - 1 ? "disabled" : ""} aria-label="Nach hinten">↓</button>
      <button data-k="del" aria-label="Entfernen">✕</button>
    </div>`).join("") : `<p class="muted">Noch keine Kacheln.</p>`;
  const sym = $("#kedit-symbols");
  sym.classList.toggle("hidden", !symbolFor);
  if (symbolFor) sym.innerHTML = k.symbols.map((x) => `<button data-sym="${x}">${x}</button>`).join("");
}

function initKids() {
  const start = async () => {
    if (!S.kids.tiles.length && !(await confirmDialog("Noch keine Kacheln eingerichtet. Trotzdem einschalten?"))) return;
    if (!(await confirmDialog("Kindermodus einschalten? Zurück: Schloss oben rechts 3 Sekunden halten."))) return;
    await api("/api/kids/mode", { enabled: true });
    location.href = "/kids";
  };
  $("#kids-on").onclick = start;
  $("#kids-start").onclick = start;
  $$("[data-ks]").forEach((b) => {
    b.onclick = safe(() => {
      const key = b.dataset.ks;
      return api("/api/kids/settings", { [key]: (S.kids[key] || 0) + Number(b.dataset.d) });
    });
  });
  $("#ks-voice").onclick = safe(() => api("/api/kids/settings", { voice: !S.kids.voice }));
  $("#kids-edit").onclick = () => { symbolFor = null; renderKidsEditor(); $("#kedit").classList.remove("hidden"); };
  $("#kedit-ok").onclick = () => $("#kedit").classList.add("hidden");
  $("#kedit-list").addEventListener("click", safe(async (e) => {
    const b = e.target.closest("[data-k]"); if (!b) return;
    const id = b.closest(".krow2").dataset.id;
    if (b.dataset.k === "del") await api(`/api/kids/tiles/${id}`, undefined, "DELETE");
    if (b.dataset.k === "up") await api(`/api/kids/tiles/${id}`, { move: -1 });
    if (b.dataset.k === "down") await api(`/api/kids/tiles/${id}`, { move: 1 });
    if (b.dataset.k === "sym") { symbolFor = symbolFor === id ? null : id; renderKidsEditor(); }
  }));
  $("#kedit-symbols").addEventListener("click", safe(async (e) => {
    const b = e.target.closest("[data-sym]"); if (!b || !symbolFor) return;
    await api(`/api/kids/tiles/${symbolFor}`, { symbol: b.dataset.sym, use_image: false });
    symbolFor = null;
  }));
  $("#sheet").addEventListener("click", (e) => { if (e.target.id === "sheet") $("#sheet").classList.add("hidden"); });

  // Gedrückthalten auf Radio, Musik, Streaming -> Kachel für Kinder
  longPress($("#stations"), ".tile", (el) => {
    const st = stations.find((x) => x.index === Number(el.dataset.index));
    if (st) kidsSheet({ kind: "radio", name: st.name, ref: { station: st.name } });
  });
  longPress($("#lib-list"), ".item", (el) => {
    const { kind, name } = el.dataset;
    kidsSheet({ kind: "library", name, ref: { [kind]: name } });
  });
  longPress($("#st-grid"), ".mcard", (el) => {
    const img = el.querySelector("img");
    kidsSheet({ kind: "streaming", name: el.querySelector("b").textContent,
                ref: { uri: el.dataset.uri, type: el.dataset.type }, image: img ? img.src : null });
  });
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
function fmtGb(b) { return `${(b / 1e9).toFixed(b < 1e10 ? 1 : 0)} GB`; }
function fmtUptime(s) { if (s == null) return "–"; const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return h ? `${h} h ${m} min` : `${m} min`; }
async function loadSystem() {
  let info;
  try { info = await api("/api/system"); } catch (e) { return; }
  netIp = info.ip || null; if (info.hostname) netHost = info.hostname; renderNet();
  modeInfo = info.install || null; modeSwitch = info.mode_switch || null; renderMode();
  loadService();
  loadDj();
  loadScreen();
  const throttled = info.throttled;
  const rows = [
    ["Temperatur", info.temp != null ? `${info.temp.toFixed(1)} °C` : "–", info.temp > 75],
    ["Stromversorgung", throttled == null ? "–" : throttled === "0x0" ? "OK" : `Warnung (${throttled})`, throttled && throttled !== "0x0"],
    ["IP-Adresse", (info.ips || []).length > 1
      ? info.ips.map((a) => `${a.ip}${a.iface ? ` (${a.iface}${a.default ? ", Standard" : ""})` : ""}`).join(" · ")
      : info.ip || "–"],
    ["Laufzeit", fmtUptime(info.uptime)],
    ["Speicher", info.disk ? `${fmtGb(info.disk.free)} frei von ${fmtGb(info.disk.total)}` : "–", info.disk && info.disk.free < 2e9],
    ["Sprachausgabe", info.tts ? "bereit" : "nicht installiert", !info.tts],
    ["Version", info.version + (info.demo ? " (Demo)" : "")],
  ];
  if (info.url) rows.push(["Vom Handy", info.url + (info.hostname ? ` oder http://${info.hostname}.local:${info.url.split(":").pop()}` : "")]);
  $("#sys-status").innerHTML = rows.map(([k, v, bad]) => `<dt>${k}</dt><dd class="${bad ? "bad" : ""}">${esc(v)}</dd>`).join("");
  $("#sys-services").innerHTML = Object.entries(info.services || {}).map(([name, st]) =>
    `<li class="${st === "active" ? "active" : st === "failed" ? "failed" : ""}"><i></i>${esc(name)}<em>${esc(st)}</em></li>`).join("");
  const s = S && S.streaming;
  $("#st-status").textContent = !s ? "Nicht installiert" : s.available
    ? "Music Assistant verbunden. Hier Spotify, Tidal und YouTube Music mit deinem Konto verbinden."
    : `Music Assistant: ${s.status || "nicht verbunden"}`;
  $("#sys-wake").textContent = info.voice_online
    ? "Sprachdienst aktiv. Weckwort sagen oder auf das Mikrofon tippen. Testbefehle:"
    : "Sprachdienst nicht verbunden. Testbefehle funktionieren trotzdem:";
}
/* --- Updates ------------------------------------------------------------------------ */
const UPD_TEXT = { current: "✓", updated: "✓", waiting: "⏳", failed: "⚠", error: "⚠" };
let updAuto = null;
function fmtWhen(ts) {
  if (!ts) return "";
  const d = new Date(ts * 1000);
  return `${d.toLocaleDateString("de-DE")} ${d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" })}`;
}
async function loadUpdate() {
  let u;
  try { u = await api("/api/update"); } catch (e) { return; }
  const v = u.version || {};
  $("#upd-version").textContent = v.commit
    ? `Version ${v.commit}${v.date ? " vom " + v.date : ""}${v.branch ? " (" + v.branch + ")" : ""}` : "Version unbekannt";
  const st = u.status || {};
  $("#upd-status").textContent = u.running ? "Update läuft gerade …"
    : st.result ? `${UPD_TEXT[st.result] || ""} ${st.message}${st.checked_at ? " – geprüft " + fmtWhen(st.checked_at) : ""}`
    : "Noch nicht geprüft.";
  const p = u.push || {};
  $("#upd-push").innerHTML = !u.auto ? ""
    : p.last_message_at ? `Sofort-Meldung von GitHub aktiv ✓ (zuletzt ${fmtWhen(p.last_message_at)})`
    : p.topic ? `Für Sofort-Updates einmalig im GitHub-Repo unter Settings → Secrets and variables → Actions
       das Secret <b>SOUNDPI_NTFY_TOPIC</b> = <b>${esc(p.topic)}</b> anlegen${p.connected ? " (Empfang bereit)" : ""}.
       Bis dahin: Abgleich alle 10 Minuten.`
    : "Prüft alle 10 Minuten. Eingespielt wird nach 5 Min. ohne Musik und Bedienung.";
  updAuto = u.auto;
  $("#upd-auto").classList.toggle("on", !!u.auto);
  $("#upd-auto").disabled = u.auto === null || u.auto === undefined;
}
function initUpdate() {
  $("#upd-auto").onclick = safe(async () => {
    const r = await api("/api/update/auto", { on: !updAuto });
    if (!r.ok) toast("Konnte nicht umschalten");
    loadUpdate();
  });
  $("#upd-now").onclick = safe(async () => {
    if (!(await confirmDialog("Jetzt nach Updates suchen? Gibt es eine neue Version, wird sie sofort eingespielt – die Musik stoppt kurz."))) return;
    const r = await api("/api/update/check", {});
    toast(r.ok ? "Suche nach Updates …" : "Konnte Update nicht starten");
    setTimeout(loadUpdate, 3000);
  });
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
  setInterval(() => { if (view === "system") { loadSystem(); loadUpdate(); } }, 10000);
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
let lastActivityReport = 0;
function reportActivity() {
  if (Date.now() - lastActivityReport < 20000) return;   // höchstens alle 20 s
  lastActivityReport = Date.now();
  fetch("/api/activity", { method: "POST" }).catch(() => {});
}
function wake() { lastTouch = Date.now(); $("#dim").classList.add("hidden"); }

/* --- Start ------------------------------------------------------------------------- */
function init() {
  renderIcons();
  document.addEventListener("contextmenu", (e) => e.preventDefault());
  document.addEventListener("pointerdown", () => { lastTouch = Date.now(); reportActivity(); }, true);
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

  $("#info-ok").onclick = () => $("#info").classList.add("hidden");
  initStreaming();
  initKids();
  initCar();
  initUpdate();
  initKeyboard();
  initBluetooth();
  initCall();
  initMode();
  initService();
  initDragScroll();
  initMaSetup();
  initDj();
  initScreen();
  initSlider();
  initTimer();
  initSystem();
  initNet();
  loadStations();
  loadWeather();
  setInterval(loadWeather, 15 * 60 * 1000);
  tickClock();
  setInterval(() => { tickClock(); tickProgress(); tickTimers(); if (S) renderNow(); }, 1000);
  connect();
}

document.addEventListener("DOMContentLoaded", init);
