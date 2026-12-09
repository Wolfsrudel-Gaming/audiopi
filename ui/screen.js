/* Soundpi Beamer-/Party-Bild (/screen). Hängt am WebSocket der Zentrale (role=screen -> Pegel kommen mit).
 * Betriebsarten (System → Beamer): auto, cover, visual, lyrics, text, slideshow, clock. Läuft ohne Bedienung;
 * Tasten: 1–5 Visualisierung, t Farbschema, f Vollbild (nur zum Ausprobieren am PC). */
"use strict";
const $ = (s) => document.querySelector(s);
const WS_URL = (location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws?role=screen";
const qs = new URLSearchParams(location.search);
const FIXED_MODE = qs.get("mode");      // ?mode=visual erzwingt eine Betriebsart (z. B. zweiter Beamer)

let S = null, SC = null;                // Zustand, Beamer-Einstellungen
let L = { rms: [0, 0], peak: [0, 0], beat: 0, bpm: 120, playing: false, source: "synth" };
let ws = null, wsTimer = null, lastLevelAt = 0;
let lyrics = { key: "", synced: [], source: "none" };
let slideIdx = 0, slideTimer = null, slides = [], slideFront = "a";
let coverLoaded = "";

/* --- Verbindung ---------------------------------------------------------------- */
function connect() {
  ws = new WebSocket(WS_URL);
  ws.onopen = () => { $("#offline").classList.add("hidden"); ws.send(JSON.stringify({ type: "subscribe", levels: true })); };
  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.type === "levels") { L = m; lastLevelAt = performance.now(); return; }
    if (m.type === "state") { S = m; SC = m.screen || SC; applyState(); }
  };
  ws.onclose = () => { $("#offline").classList.remove("hidden"); clearTimeout(wsTimer); wsTimer = setTimeout(connect, 2000); };
  ws.onerror = () => ws.close();
}

/* --- Zustand -> Anzeige ---------------------------------------------------------- */
function now() { return (S && S.now) || {}; }
function playing() { return now().status === "play"; }
function elapsed() {
  const n = now();
  let e = n.elapsed || 0;
  if (n.status === "play" && n.elapsed_at && S.server_time) e += (Date.now() / 1000 - clockOffset) - n.elapsed_at;
  return Math.max(0, e);
}
let clockOffset = 0;
function fmt(s) { s = Math.max(0, Math.round(s)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; }

const VISUALS = ["bars", "rings", "particles", "wave", "tunnel", "light"];
let partyPhase = 0;                      // Party: Cover und Visualisierung im Wechsel, Visualisierungen rotieren
function kidsCalm() { return !FIXED_MODE && !!(S && S.kids && S.kids.enabled && SC && SC.kids_calm !== false); }
function djRunning() { return !!(S && S.dj && S.dj.running); }
function effectiveMode() {
  const m = FIXED_MODE || (SC && SC.mode) || "auto";
  if (SC && SC.text) return "text";
  if (kidsCalm()) return "clock";          // Kindermodus: ruhiges Bild, keine Visualisierung, keine Wunschbox
  if (m !== "auto") return m;
  if (djRunning() && !playing()) return "visual";   // Mixxx legt auf: Visualisierung im festen Takt
  if (playing() || now().status === "pause") return SC && SC.party && playing() && partyPhase % 2 ? "visual" : "cover";
  return slides.length ? "slideshow" : "clock";
}
function currentVisual() {
  if (SC && SC.party) return VISUALS[(partyPhase >> 1) % VISUALS.length];
  return (SC && SC.visual) || "bars";
}
setInterval(() => { if (SC && SC.party) { partyPhase++; applyState(); } }, 30000);

function applyState() {
  if (!S) return;
  clockOffset = Date.now() / 1000 - S.server_time;
  document.body.dataset.theme = (SC && SC.theme) || "neon";
  document.body.dataset.boost = SC && SC.boost ? "1" : "";
  document.body.dataset.blackout = SC && SC.blackout ? "1" : "";
  const n = now();
  const mode = effectiveMode();
  document.body.dataset.mode = mode;
  document.body.dataset.calm = kidsCalm() ? "1" : "";
  // Cover/Titel
  const ds = S.dj && S.dj.stream && S.dj.stream.connected && !playing() ? S.dj.stream : null;
  $("#title").textContent = ds ? (ds.title || "DJ legt auf") : (n.title || (n.source ? (n.label || n.source) : "Soundpi"));
  $("#artist").textContent = ds ? (ds.artist || "") : (n.artist || "");
  $("#album").textContent = ds ? "Mixxx" : (n.album || "");
  $("#corner-src").textContent = n.label || (djRunning() ? "DJ" : "");
  $("#djstrip").classList.toggle("hidden", !(djRunning() && !playing()) || !!(ds && ds.title));
  $("#corner-dj").textContent = ds && ds.bpm ? `${Math.round(ds.bpm)} BPM · live` : "";
  renderWishbox();
  if (!ds) $("#corner-dj").textContent = n.analysed && n.bpm ? `${Math.round(n.bpm)} BPM${n.camelot ? ` · ${n.camelot}` : ""}` : "";
  const img = $("#cover"), fb = $("#cover-fallback");
  if (n.cover) {
    if (coverLoaded !== n.cover) { coverLoaded = n.cover; img.src = n.cover; $("#bg").style.backgroundImage = `url("${n.cover.replace(/"/g, "%22")}")`; }
    img.classList.remove("hidden"); fb.classList.add("hidden"); $("#bg").classList.add("on");
  } else { img.classList.add("hidden"); fb.classList.remove("hidden"); $("#bg").classList.remove("on"); coverLoaded = ""; }
  const wishBy = S.wishes && S.wishes.queued && n.next_file ? S.wishes.queued[n.next_file] : "";
  $("#next").innerHTML = SC && SC.show_next && n.next_title ? `Danach: <b>${esc(n.next_title)}</b>${n.next_artist ? ` – ${esc(n.next_artist)}` : ""}${wishBy ? ` <i>· Wunsch von ${esc(wishBy)}</i>` : ""}` : "";
  // Abschnitte
  const showNow = mode === "cover" || (mode === "lyrics" && !lyrics.synced.length);
  $("#now").classList.toggle("hidden", !showNow);
  $("#now").classList.toggle("big", !lyricsVisible(mode));
  $("#lyrics").classList.toggle("hidden", !lyricsVisible(mode));
  $("#lyrics").classList.toggle("solo", mode === "lyrics");
  $("#lyrics").classList.toggle("with-now", showNow);
  $("#text").classList.toggle("hidden", mode !== "text");
  $("#slides").classList.toggle("hidden", mode !== "slideshow");
  $("#idle").classList.toggle("hidden", mode !== "clock");
  $("#corner-clock").textContent = SC && SC.clock && mode !== "clock" ? clockText() : "";
  $("#viz").style.opacity = mode === "slideshow" || mode === "clock" ? "0.35" : "1";
  if (mode === "text") { $("#text-p").textContent = SC.text; $("#text").classList.toggle("small", SC.text.length > 40); }
  if (mode === "slideshow") startSlides(); else stopSlides();
  $("#name").textContent = S.name || "Soundpi";
  updateLyrics();
}
let wishTick = 0;
function renderWishbox() {
  const w = S && S.wishes, box = $("#wishbox");
  const on = !!(w && w.enabled && SC && SC.wishes !== false) && !kidsCalm();
  box.classList.toggle("hidden", !on);
  if (!on) return;
  const img = $("#wish-qr");
  if (!img.dataset.loaded) { img.dataset.loaded = "1"; img.src = "/api/wish/qr.svg"; img.onerror = () => { img.style.display = "none"; }; }
  const latest = w.latest || [];
  const tick = wishTick++;
  if (w.top && tick % 2 === 0) { $("#wish-latest").textContent = `Top-Wunsch: ${w.top.text} · 👍 ${w.top.votes}`; return; }
  const pick = latest.length ? latest[tick % latest.length] : null;
  $("#wish-latest").textContent = pick ? `Wunsch: ${pick.text}${pick.name ? ` (${pick.name})` : ""}` : (w.open ? `${w.open} Wünsche` : "");
}
function lyricsVisible(mode) {
  return !!(SC && SC.lyrics && lyrics.synced.length && (mode === "lyrics" || mode === "cover") && now().title);
}
function esc(s) { return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }
function clockText() { return new Date().toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" }); }

/* --- Liedtext ---------------------------------------------------------------------- */
async function updateLyrics() {
  const n = now();
  const key = n.title ? `${n.artist || ""}|${n.title}` : "";
  if (key === lyrics.key) return;
  lyrics = { key, synced: [], source: "none" };
  if (!key || !(SC && SC.lyrics)) { applyLyricsLine(); return; }
  try {
    const r = await fetch(`/api/screen/lyrics?artist=${encodeURIComponent(n.artist || "")}&title=${encodeURIComponent(n.title)}&duration=${n.duration || 0}&file=${encodeURIComponent(n.file || "")}`);
    const j = await r.json();
    if (key !== lyrics.key) return;
    lyrics.synced = j.synced || []; lyrics.source = j.source;
  } catch (e) { /* kein Internet: ohne Text */ }
  applyState();
}
function applyLyricsLine() {
  if (!lyrics.synced.length) return;
  const t = elapsed() + 0.3;
  let i = -1;
  while (i + 1 < lyrics.synced.length && lyrics.synced[i + 1][0] <= t) i++;
  const line = (k) => (lyrics.synced[k] ? lyrics.synced[k][1] : "");
  if ($("#ly-now").dataset.i !== String(i)) {
    $("#ly-now").dataset.i = String(i);
    $("#ly-prev").textContent = line(i - 1); $("#ly-now").textContent = i >= 0 ? (line(i) || "♪") : "…"; $("#ly-next").textContent = line(i + 1);
  }
}

/* --- Diaschau ---------------------------------------------------------------------- */
async function loadSlides() {
  try { slides = (await (await fetch("/api/screen/pictures")).json()).pictures || []; } catch (e) { slides = []; }
  if (S) applyState();
}
function startSlides() {
  if (slideTimer || !slides.length) return;
  showSlide();
  slideTimer = setInterval(showSlide, ((SC && SC.slideshow_seconds) || 12) * 1000);
}
function stopSlides() { clearInterval(slideTimer); slideTimer = null; const v = $("#slide-video"); if (v) { v.pause(); v.classList.remove("on"); } }
const VIDEO_RE = /\.(mp4|webm|mov|m4v)$/i;
function showSlide() {
  if (!slides.length) return;
  const url = slides[slideIdx % slides.length]; slideIdx++;
  const vid = $("#slide-video");
  const front = slideFront === "a" ? $("#slide-b") : $("#slide-a"), back = slideFront === "a" ? $("#slide-a") : $("#slide-b");
  if (VIDEO_RE.test(url)) {
    // Videoclip: stumm, läuft bis zum Ende (mindestens die Diaschau-Dauer), dann weiter
    vid.src = url; vid.muted = true; vid.loop = false;
    vid.onloadeddata = () => { vid.classList.add("on"); front.classList.remove("on"); back.classList.remove("on"); };
    vid.onended = () => { vid.classList.remove("on"); if (slideTimer) { clearInterval(slideTimer); slideTimer = null; startSlides(); } };
    vid.play().catch(() => { vid.classList.remove("on"); });
    if (slideTimer) { clearInterval(slideTimer); slideTimer = null; }   // Timer pausiert, bis der Clip zu Ende ist
    return;
  }
  vid.classList.remove("on"); vid.pause();
  front.src = url; front.onload = () => { front.classList.add("on"); back.classList.remove("on"); };
  slideFront = slideFront === "a" ? "b" : "a";
}

/* --- Visualisierung (Canvas 2D, sparsam für den Pi) ------------------------------- */
const cv = $("#viz"), ctx = cv.getContext("2d");
const N = 48; let bars = new Float32Array(N), seeds = Array.from({ length: N }, (_, i) => Math.random() * 6.28 + i);
let particles = [], hue = 0, lastBeat = 0, smooth = 0, smoothPeak = 0, tunnel = 0;
// Qualität: Canvas-Breite; bei zu wenig Bildern pro Sekunde (Pi 4 mit Display + Beamer) automatisch kleiner
let maxW = +(qs.get("width") || 1920), fpsFrames = 0, fpsSince = performance.now(), fpsLow = 0, fps = 0;
function resize() { cv.width = Math.min(window.innerWidth, maxW); cv.height = Math.round(cv.width * window.innerHeight / window.innerWidth); }
window.addEventListener("resize", resize); resize();
function watchFps() {
  fpsFrames++;
  const now = performance.now();
  if (now - fpsSince < 2000) return;
  fps = Math.round(fpsFrames * 1000 / (now - fpsSince)); fpsFrames = 0; fpsSince = now;
  if (document.hidden) return;
  fpsLow = fps < 24 ? fpsLow + 1 : 0;
  if (fpsLow >= 2 && maxW > 960) { maxW = maxW > 1280 ? 1280 : 960; resize(); fpsLow = 0; }   // 1920 → 1280 → 960
  $("#corner-fps").textContent = qs.get("fps") ? `${fps} fps · ${cv.width}px` : "";
}
function cssVar(n) { return getComputedStyle(document.body).getPropertyValue(n).trim() || "#5eead4"; }
function colors() {
  if (document.body.dataset.theme === "rainbow") { hue = (hue + 0.15) % 360; return [`hsl(${hue} 90% 60%)`, `hsl(${(hue + 90) % 360} 90% 60%)`, `hsl(${(hue + 180) % 360} 90% 65%)`]; }
  return [cssVar("--c1"), cssVar("--c2"), cssVar("--c3")];
}
function levelNow() {
  // Pegel glätten; bleiben sie aus (Verbindung weg), langsam ausklingen
  const stale = performance.now() - lastLevelAt > 600;
  const rms = stale ? 0 : ((L.rms[0] || 0) + (L.rms[1] || 0)) / 2;
  const peak = stale ? 0 : Math.max(L.peak[0] || 0, L.peak[1] || 0);
  // Energie-Kurve aus dem Sidecar: leise Stellen ruhiger, laute wilder (0.55 … 1.3)
  const energyK = SC && SC.energy !== false && typeof L.energy === "number" ? 0.55 + 0.75 * L.energy : 1;
  const k = ((SC && SC.intensity) || 1) * energyK;
  smooth += (rms * k - smooth) * 0.35; smoothPeak += (peak * k - smoothPeak) * 0.5;
  const beat = stale ? 0 : (L.beat || 0) * k;
  return { rms: Math.min(1.2, smooth), peak: Math.min(1.2, smoothPeak), beat, build: stale ? 0 : (L.build || 0), drop: !stale && !!L.drop };
}
let flashUntil = 0, lastFlash = 0;
function lwf() { return document.body.dataset.boost ? 1.8 : 1; }   // dickere Linien für schwache Beamer
function drawFlash(w, h, c3, drop) {
  const t = performance.now();
  if (drop && t - lastFlash > 1500) { lastFlash = t; flashUntil = t + 320; }
  if (t < flashUntil) { ctx.globalAlpha = (flashUntil - t) / 320 * 0.55; ctx.fillStyle = c3; ctx.fillRect(0, 0, w, h); ctx.globalAlpha = 1; }
}
function draw() {
  requestAnimationFrame(draw);
  watchFps();
  if (document.body.dataset.blackout) { if (!draw.dark) { ctx.clearRect(0, 0, cv.width, cv.height); draw.dark = true; } return; }   // Beamer dunkel
  draw.dark = false;
  const w = cv.width, h = cv.height; const { rms, peak, beat, build, drop } = levelNow();
  const [c1, c2, c3] = colors(); const visual = currentVisual(); const t = performance.now() / 1000;
  ctx.clearRect(0, 0, w, h);
  // Pseudo-Spektrum aus Pegel + Takt: tiefe "Bänder" folgen dem Takt, hohe dem Pegel/Spitzen
  for (let i = 0; i < N; i++) {
    const f = i / N;
    const target = Math.max(0, (1 - f) * (0.35 * rms + 0.9 * beat) * (0.7 + 0.3 * Math.sin(t * 3 + seeds[i]))
      + f * (0.5 * peak + 0.3 * rms) * (0.6 + 0.4 * Math.sin(t * 7 + seeds[i] * 1.7)) + 0.02 * Math.sin(t * 2 + i));
    bars[i] += (target - bars[i]) * (target > bars[i] ? 0.5 : 0.12);
  }
  const mode = document.body.dataset.mode;
  const soft = mode === "cover" || mode === "lyrics" ? 0.55 : 1;
  ctx.globalAlpha = soft;
  if (visual === "bars") drawBars(w, h, c1, c2);
  else if (visual === "rings") drawRings(w, h, c1, c2, c3, rms, beat, t, build);
  else if (visual === "particles") drawParticles(w, h, c1, c2, c3, rms, beat);
  else if (visual === "wave") drawWave(w, h, c1, c2, rms, beat, t);
  else if (visual === "light") drawLight(w, h, c1, c2, c3, rms, beat, t);
  else drawTunnel(w, h, c1, c2, c3, rms, beat, build);
  ctx.globalAlpha = 1;
  if (mode !== "clock" && mode !== "slideshow") drawFlash(w, h, c3, drop);   // Drop: kurzer Blitz
  drawConfetti(w, h, [c1, c2, c3], Math.min(0.1, (performance.now() - (draw.lastT || performance.now())) / 1000)); draw.lastT = performance.now();
  // Cover "atmet" zum Takt
  const cover = $("#cover-wrap") || document.querySelector(".cover-wrap");
  if (cover && !$("#now").classList.contains("hidden")) cover.style.transform = `scale(${1 + beat * 0.035 + rms * 0.01})`;
  if (lyrics.synced.length) applyLyricsLine();
  const n = now(), ds = S && S.dj && S.dj.stream && S.dj.stream.connected && !playing();
  if (ds) { $("#progress").style.width = "0%"; $("#times").textContent = S.dj.stream.title ? "live vom DJ" : ""; }
  else if (n.duration) { $("#progress").style.width = `${Math.min(100, elapsed() / n.duration * 100)}%`; $("#times").textContent = `${fmt(elapsed())} / ${fmt(n.duration)}`; }
  if ((t | 0) !== draw.lastSec) { draw.lastSec = t | 0; $("#clock").textContent = clockText(); $("#date").textContent = new Date().toLocaleDateString("de-DE", { weekday: "long", day: "numeric", month: "long" }); if (SC && SC.clock && mode !== "clock") $("#corner-clock").textContent = clockText(); }
}
function drawBars(w, h, c1, c2) {
  const g = ctx.createLinearGradient(0, h, 0, h * 0.3); g.addColorStop(0, c1); g.addColorStop(1, c2);
  ctx.fillStyle = g; const bw = w / (N * 2 + 1);
  for (let i = 0; i < N; i++) {
    const v = Math.min(1, bars[i]) * h * 0.55; const x1 = w / 2 + i * bw, x2 = w / 2 - (i + 1) * bw;   // gespiegelt von der Mitte
    ctx.fillRect(x1, h - v, bw * 0.8, v); ctx.fillRect(x2, h - v, bw * 0.8, v);
  }
}
function drawRings(w, h, c1, c2, c3, rms, beat, t, build) {
  const cx = w / 2, cy = h / 2, base = Math.min(w, h) * 0.18;
  ctx.lineWidth = Math.max(2, w / 240) * lwf();
  for (let k = 0; k < 6; k++) {
    const r = base * (1 + k * 0.32) + beat * base * (0.6 - k * 0.08) + Math.sin(t * 1.5 + k) * base * 0.03 + rms * base * 0.4
      + (build || 0) * base * 0.12 * Math.sin(t * 9 + k * 2);   // Aufbau vor dem Drop: Ringe zittern
    ctx.strokeStyle = [c1, c2, c3][k % 3]; ctx.globalAlpha = (0.85 - k * 0.12) * (document.body.dataset.mode === "cover" ? 0.5 : 1);
    ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.stroke();
  }
}
function drawParticles(w, h, c1, c2, c3, rms, beat) {
  if (beat > 0.6 && performance.now() - lastBeat > 180) {
    lastBeat = performance.now();
    for (let i = 0; i < 40; i++) { const a = Math.random() * 6.28, sp = (2 + Math.random() * 6) * (0.5 + rms); particles.push({ x: w / 2, y: h / 2, vx: Math.cos(a) * sp, vy: Math.sin(a) * sp, life: 1, c: [c1, c2, c3][i % 3], r: 2 + Math.random() * 5 }); }
  }
  particles = particles.filter((p) => p.life > 0);
  if (particles.length > 600) particles.splice(0, particles.length - 600);
  for (const p of particles) {
    p.x += p.vx * (w / 1280); p.y += p.vy * (w / 1280); p.vy += 0.03; p.life -= 0.012;
    ctx.globalAlpha = Math.max(0, p.life) * 0.9; ctx.fillStyle = p.c; ctx.beginPath(); ctx.arc(p.x, p.y, p.r * (w / 1280), 0, 6.28); ctx.fill();
  }
  ctx.globalAlpha = 1;
  // Grundpuls
  const r = Math.min(w, h) * (0.06 + beat * 0.08 + rms * 0.05);
  const g = ctx.createRadialGradient(w / 2, h / 2, 0, w / 2, h / 2, r * 3); g.addColorStop(0, c1); g.addColorStop(1, "transparent");
  ctx.fillStyle = g; ctx.beginPath(); ctx.arc(w / 2, h / 2, r * 3, 0, 6.28); ctx.fill();
}
function drawWave(w, h, c1, c2, rms, beat, t) {
  ctx.lineWidth = Math.max(3, w / 200) * lwf();
  for (let k = 0; k < 3; k++) {
    ctx.strokeStyle = k === 1 ? c2 : c1; ctx.globalAlpha = 0.9 - k * 0.25; ctx.beginPath();
    for (let x = 0; x <= w; x += 8) {
      const f = x / w; const amp = h * (0.05 + rms * 0.18 + beat * 0.12) * Math.sin(f * Math.PI);
      const y = h / 2 + Math.sin(f * 12 + t * (2 + k) + k) * amp + Math.sin(f * 31 - t * 5) * amp * 0.3 * bars[(x / 8 | 0) % N];
      if (x === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    }
    ctx.stroke();
  }
  ctx.globalAlpha = 1;
}
function drawTunnel(w, h, c1, c2, c3, rms, beat, build) {
  tunnel = (tunnel + 0.004 + beat * 0.02 + rms * 0.01 + (build || 0) * 0.03) % 1;   // Aufbau: Tunnel beschleunigt
  const cx = w / 2, cy = h / 2; ctx.lineWidth = Math.max(2, w / 300) * lwf();
  for (let k = 0; k < 14; k++) {
    const z = ((k / 14 + tunnel) % 1); const s = Math.pow(z, 2.2); const rw = w * 0.9 * s, rh = h * 0.9 * s;
    ctx.strokeStyle = [c1, c2, c3][k % 3]; ctx.globalAlpha = Math.min(1, z * 1.2) * 0.8;
    ctx.strokeRect(cx - rw / 2, cy - rh / 2, rw, rh);
  }
  ctx.globalAlpha = 1;
}

/* Countdown: ab 10 Minuten vorher Uhr in der Ecke, letzte Minute groß, bei null Text + Konfetti (60 s) */
let confetti = [], cdDoneAt = 0;
function tickCountdown() {
  const el = $("#countdown");
  const at = SC && SC.countdown_at ? +SC.countdown_at : 0;
  if (!at || document.body.dataset.blackout) { el.classList.add("hidden"); confetti = []; return; }
  const left = at - (Date.now() / 1000 - clockOffset);
  if (left > 600 || left < -75) { el.classList.add("hidden"); confetti = []; return; }
  el.classList.remove("hidden");
  const done = left <= 0;
  el.classList.toggle("big", !done && left <= 60);
  el.classList.toggle("done", done);
  if (done) {
    $("#cd-text").textContent = SC.countdown_text || "Jetzt!";
    if (!cdDoneAt || Math.abs(cdDoneAt - at) > 1) { cdDoneAt = at; spawnConfetti(); }
    return;
  }
  const s = Math.ceil(left);
  $("#cd-label").textContent = left <= 60 ? "" : "noch";
  $("#cd-num").textContent = left <= 60 ? String(s) : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
function spawnConfetti() {
  confetti = [];
  for (let i = 0; i < 220; i++) confetti.push({ x: Math.random(), y: -Math.random() * 0.6, vy: 0.08 + Math.random() * 0.12, vx: (Math.random() - 0.5) * 0.05, r: Math.random() * Math.PI, c: i % 3, w: 8 + Math.random() * 10 });
}
function drawConfetti(w, h, cols, dt) {
  if (!confetti.length) return;
  for (const f of confetti) {
    f.y += f.vy * dt; f.x += f.vx * dt + Math.sin(f.y * 12 + f.r) * 0.0015; f.r += dt * 2;
    ctx.save(); ctx.translate(f.x * w, f.y * h); ctx.rotate(f.r); ctx.fillStyle = cols[f.c]; ctx.globalAlpha = 0.9;
    ctx.fillRect(-f.w / 2, -f.w / 4, f.w * (w / 1920), f.w / 2 * (w / 1920)); ctx.restore();
  }
  confetti = confetti.filter(f => f.y < 1.1);
  ctx.globalAlpha = 1;
}
setInterval(tickCountdown, 250);

/* Lichtorgel: der Beamer als Partylicht – drei Felder (Bass/Mitten/Höhen aus dem Pseudo-Spektrum),
   die Farbe wechselt mit jedem Schlag; auf eine helle Wand oder die Decke richten. */
let lightIdx = 0, lightGate = 0;
function drawLight(w, h, c1, c2, c3, rms, beat, t) {
  const now = performance.now();
  if (beat > 0.55 && now - lightGate > 280) { lightGate = now; lightIdx++; }
  const cols = [c1, c2, c3];
  const third = Math.floor(N / 3);
  const band = (a, b) => { let s = 0; for (let i = a; i < b; i++) s += bars[i]; return s / Math.max(1, b - a); };
  const lv = [band(0, third) * 1.3 + beat * 0.6, band(third, 2 * third) * 1.4 + rms * 0.3, band(2 * third, N) * 1.6 + rms * 0.2];
  const boost = document.body.dataset.boost ? 1.25 : 1;
  for (let i = 0; i < 3; i++) {
    const c = cols[(lightIdx + i) % 3];
    const a = Math.min(1, (0.15 + lv[i] * 1.6) * boost);
    const g = ctx.createRadialGradient(w * (i + 0.5) / 3, h / 2, 0, w * (i + 0.5) / 3, h / 2, Math.max(w / 3, h) * 0.9);
    g.addColorStop(0, c); g.addColorStop(1, "rgba(0,0,0,0)");
    ctx.globalAlpha = a; ctx.fillStyle = g; ctx.fillRect(w * i / 3, 0, w / 3 + 2, h);
  }
  // Grundlicht atmet langsam mit dem Pegel
  ctx.globalAlpha = Math.min(0.7, 0.12 + rms * 0.6 + beat * 0.3); ctx.fillStyle = cols[lightIdx % 3]; ctx.fillRect(0, 0, w, h);
  ctx.globalAlpha = 1;
  void t;
}

/* --- Tasten (nur zum Ausprobieren am PC) --------------------------------------------- */
document.addEventListener("keydown", (e) => {
  const vis = VISUALS, themes = ["neon", "warm", "ice", "mono", "rainbow", "contrast"];
  if (e.key >= "1" && e.key <= "6") post({ visual: vis[+e.key - 1] });
  if (e.key === "0") post({ blackout: !(SC && SC.blackout) });
  if (e.key === "t") post({ theme: themes[(themes.indexOf(document.body.dataset.theme) + 1) % themes.length] });
  if (e.key === "b") post({ boost: !(SC && SC.boost) });
  if (e.key === "p") fetch("/api/party", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ on: !(S && S.party && S.party.on) }) }).catch(() => {});
  if (e.key === "f") document.documentElement.requestFullscreen && document.documentElement.requestFullscreen();
});
function post(body) { fetch("/api/screen", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) }).catch(() => {}); }

connect(); loadSlides(); draw();
setInterval(loadSlides, 60000);
