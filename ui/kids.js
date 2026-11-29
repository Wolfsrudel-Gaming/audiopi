/* Soundpi Kindermodus. Bewusst schlicht: tippen -> Musik, sonst nichts. */
"use strict";

const P = {
  play: "M8 5v14l11-7z",
  pause: "M6 5h4v14H6zM14 5h4v14h-4z",
  next: "M6 18l8.5-6L6 6v12zM16 6v12h2V6h-2z",
  quiet: "M7 9v6h4l5 5V4l-5 5H7z",
  loud: "M3 9v6h4l5 5V4L7 9H3zm13.5 3A4.5 4.5 0 0014 8v8a4.5 4.5 0 002.5-4zM14 3.23v2.06a7 7 0 010 13.42v2.06A9 9 0 0014 3.23z",
  note: "M12 3v10.55A4 4 0 1014 17V7h4V3h-6z",
  stop: "M6 6h12v12H6z",
};
const $ = (s) => document.querySelector(s);
const svg = (n) => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${P[n]}"/></svg>`;
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

let S = null;
let lastTouch = Date.now();
let tilesKey = "";

async function api(path, data) {
  const r = await fetch(path, {
    method: data === undefined ? "GET" : "POST",
    headers: { "Content-Type": "application/json" },
    body: data === undefined ? undefined : JSON.stringify(data),
  });
  return r.ok ? r.json() : null;
}

/* --- Berührungen: nur ein Finger, kein Dauerfeuer ------------------------------------ */
const active = new Set();
document.addEventListener("pointerdown", (e) => { active.add(e.pointerId); }, true);
const release = (e) => active.delete(e.pointerId);
document.addEventListener("pointerup", release, true);
document.addEventListener("pointercancel", release, true);
document.addEventListener("contextmenu", (e) => e.preventDefault());

const lastPress = new Map();
/** Knopf, der nur bei einem einzelnen, kurzen Tippen reagiert und nicht mehrmals pro Sekunde. */
function tap(el, fn, cooldown = 900) {
  let down = null;
  el.addEventListener("pointerdown", (e) => {
    down = active.size === 1 ? { t: Date.now(), x: e.clientX, y: e.clientY } : null;
  });
  el.addEventListener("pointerup", (e) => {
    if (!down || active.size > 0) { down = null; return; }   // noch ein Finger auf dem Display
    const long = Date.now() - down.t > 2500;
    const moved = Math.hypot(e.clientX - down.x, e.clientY - down.y) > 40;
    down = null;
    if (long || moved) return;
    const key = el.dataset.id || el.id;
    if (Date.now() - (lastPress.get(key) || 0) < cooldown) return;
    lastPress.set(key, Date.now());
    fn(e);
  });
}

/* --- Darstellung ------------------------------------------------------------------------ */
function tileInner(t) {
  const pic = t.image
    ? `<img src="${esc(t.image)}" alt="" onerror="this.remove()">`
    : `<span class="sym">${esc(t.symbol || "🎵")}</span>`;
  return `${pic}<span class="playing">${svg("note")}</span>`;
}

function renderTiles() {
  const k = S.kids;
  const key = JSON.stringify(k.tiles);
  const grid = $("#tiles");
  if (key !== tilesKey) {
    tilesKey = key;
    grid.innerHTML = "";
    grid.classList.toggle("few", k.tiles.length <= 4);
    for (const t of k.tiles) {
      const b = document.createElement("button");
      b.className = "tile";
      b.dataset.id = t.id;
      b.style.background = t.color;
      b.setAttribute("aria-label", t.name);
      b.innerHTML = tileInner(t);
      tap(b, () => api(`/api/kids/play/${t.id}`, {}), 1500);
      grid.appendChild(b);
    }
  }
  $("#empty").classList.toggle("hidden", k.tiles.length > 0);
  const paused = S.now && S.now.status === "pause";
  for (const b of grid.children) {
    const on = b.dataset.id === k.current;
    b.classList.toggle("on", on);
    b.classList.toggle("paused", on && paused);
  }
}

function render() {
  if (!S.kids.enabled) { location.href = "/"; return; }
  renderTiles();
  const n = S.now || {};
  const caps = new Set(n.caps || []);
  const playing = n.status === "play";
  $("#play").innerHTML = svg(playing ? "pause" : "play");
  $("#play").disabled = !n.source || n.status === "stop" && !S.kids.current;
  $("#next").disabled = !(caps.has("next") && n.kind !== "radio" && n.status !== "stop");
  const max = S.kids.max_volume || 100;
  const dots = Math.max(0, Math.min(5, Math.round((S.volume / max) * 5)));
  [...$("#level").children].forEach((d, i) => d.classList.toggle("on", i < dots));
  $("#quieter").disabled = S.volume <= 5;
  $("#louder").disabled = S.volume >= max;
  $("#alarm").classList.toggle("hidden", !S.alarm);
  if (S.alarm) wake();
  renderCalm();
}

/* --- Ruhebild ----------------------------------------------------------------------------- */
function renderCalm() {
  const pic = $("#calm-pic");
  const t = S.kids.tiles.find((x) => x.id === S.kids.current);
  const playing = S.now && S.now.status === "play";
  const want = playing && t ? (t.image ? `img:${t.image}` : `sym:${t.symbol}`) : "moon";
  if (pic.dataset.v !== want) {
    pic.dataset.v = want;
    pic.style.background = playing && t && !t.image ? t.color : "transparent";
    pic.innerHTML = want === "moon" ? "🌙" : t.image ? `<img src="${esc(t.image)}" alt="">` : esc(t.symbol);
  }
}
function wake() { lastTouch = Date.now(); $("#calm").classList.add("hidden"); }
$("#calm").addEventListener("pointerdown", (e) => { e.stopPropagation(); e.preventDefault(); wake(); }, true);
let lastActivityReport = 0;
document.addEventListener("pointerdown", () => {
  lastTouch = Date.now();
  if (Date.now() - lastActivityReport > 20000) {   // Auto-Update wartet, solange bedient wird
    lastActivityReport = Date.now();
    fetch("/api/activity", { method: "POST" }).catch(() => {});
  }
}, true);
setInterval(() => {
  if (!S) return;
  const calmAfter = (S.kids.calm_after || 15) * 1000;
  if (Date.now() - lastTouch > calmAfter && $("#gate").classList.contains("hidden") && !S.alarm) {
    $("#calm").classList.remove("hidden");
  }
}, 1000);

/* --- Bedienung ------------------------------------------------------------------------------ */
tap($("#play"), () => api("/api/player/toggle", {}), 700);
tap($("#next"), () => api("/api/player/next", {}), 1500);
tap($("#quieter"), () => api("/api/volume", { delta: -8 }), 400);
tap($("#louder"), () => api("/api/volume", { delta: 8 }), 400);
tap($("#alarm-stop"), () => api("/api/alarm/stop", {}), 300);
$("#quieter").innerHTML = svg("quiet");
$("#louder").innerHTML = svg("loud");
$("#next").innerHTML = svg("next");
$("#alarm-stop").innerHTML = svg("stop");

/* --- Elternsperre: Schloss 3 s halten, dann Rechenaufgabe ------------------------------------- */
const lock = $("#lock");
let holdTimer = null;
let holdStart = 0;
function holdTick() {
  const p = Math.min(100, ((Date.now() - holdStart) / 3000) * 100);
  lock.style.setProperty("--p", p);
  if (p >= 100) { stopHold(); openGate(); return; }
  holdTimer = requestAnimationFrame(holdTick);
}
function stopHold() {
  cancelAnimationFrame(holdTimer);
  holdTimer = null;
  lock.classList.remove("holding");
  lock.style.setProperty("--p", 0);
}
lock.addEventListener("pointerdown", (e) => {
  lock.setPointerCapture(e.pointerId);
  holdStart = Date.now();
  lock.classList.add("holding");
  holdTimer = requestAnimationFrame(holdTick);
});
lock.addEventListener("pointerup", stopHold);
lock.addEventListener("pointercancel", stopHold);

function openGate() {
  const a = 2 + Math.floor(Math.random() * 6);
  const b = 3 + Math.floor(Math.random() * 6);
  const right = a + b;
  const options = new Set([right]);
  while (options.size < 4) options.add(right + Math.floor(Math.random() * 9) - 4 || right + 5);
  $("#gate-q").textContent = `${a} + ${b} = ?`;
  $("#gate-a").innerHTML = [...options].sort(() => Math.random() - 0.5)
    .map((n) => `<button data-n="${n}">${n}</button>`).join("");
  $("#gate").classList.remove("hidden");
  $("#gate-a").onclick = async (e) => {
    const btn = e.target.closest("button"); if (!btn) return;
    $("#gate").classList.add("hidden");
    if (Number(btn.dataset.n) === right) {
      await api("/api/kids/mode", { enabled: false });
      location.href = "/";
    }
  };
  // Ohne Antwort nach 20 s wieder schließen
  setTimeout(() => $("#gate").classList.add("hidden"), 20000);
}
$("#gate-cancel").onclick = () => $("#gate").classList.add("hidden");

/* --- Verbindung ------------------------------------------------------------------------------ */
function connect() {
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.type === "state") { S = msg; render(); }
  };
  ws.onclose = () => setTimeout(connect, 1500);
}
connect();
