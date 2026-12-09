"""Beamer-/Party-Bild (/screen): Bild zum Ton für Beamer, Fernseher oder einen zweiten Pi.

Die Seite ui/screen.html hängt am WebSocket (/ws?role=screen) und zeigt je nach Betriebsart Cover,
Titel, Visualisierung (Pegel vom Klangprozessor, sonst zum Takt nachgebildet), Ankündigungstexte,
Liedtexte (LRCLIB, zeitsynchron) oder eine Diaschau aus /srv/soundpi/pictures. Gesteuert wird sie
von der Hauptoberfläche (System → Beamer) über /api/screen. Einstellungen liegen in
<data_dir>/screen.json. Ein zweiter Pi mit Profil "screen" zeigt die Seite der Zentrale im Kiosk.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import random
import re
import time
from pathlib import Path

from aiohttp import web

from .appkeys import SOUNDPI, UI_DIR
from .util import write_json_atomic

log = logging.getLogger("soundpi.screen")

MODES = {"auto": "Automatisch (Cover + Visualisierung, sonst Uhr/Diaschau)", "cover": "Cover und Titel",
         "visual": "Nur Visualisierung", "lyrics": "Liedtext", "text": "Ankündigung", "slideshow": "Diaschau",
         "clock": "Uhr"}
THEMES = {"neon": "Neon (türkis/magenta)", "warm": "Warm (orange/rot)", "ice": "Eis (blau/weiß)",
          "mono": "Schwarz-weiß", "rainbow": "Regenbogen (wandert)",
          "contrast": "Kontrast (weiß/gelb, für schwache Beamer)"}
VISUALS = {"bars": "Balken", "rings": "Ringe", "particles": "Funken", "wave": "Welle", "tunnel": "Tunnel",
           "light": "Lichtorgel"}
PICTURE_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp", ".gif")
VIDEO_SUFFIXES = (".mp4", ".webm", ".mov", ".m4v")     # stumme Clips in der Diaschau (Chromium: H.264/VP9)
DJ_BPM = 124.0                                          # Takt für die Visualisierung, wenn Mixxx auflegt
DEFAULTS = {"mode": "auto", "theme": "neon", "visual": "bars", "text": "", "text_until": 0.0, "clock": True,
            "slideshow_seconds": 12, "intensity": 1.0, "lyrics": True, "show_next": True, "wishes": True,
            "boost": False, "kids_calm": True, "energy": True, "party": False, "blackout": False,
            "countdown_at": 0.0, "countdown_text": "Frohes neues Jahr!"}
LRC_LINE = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\](.*)")
DEMO_LYRICS = [(0.0, "Soundpi – Demo"), (4.0, "Dieser Text läuft zeitsynchron mit"), (8.0, "zum Takt der Musik"),
               (12.0, "Zeile für Zeile, wie Karaoke"), (16.0, "Liedtexte kommen von LRCLIB"), (20.0, "(frei, ohne Konto)")]


def parse_lrc(text: str) -> list[list]:
    """LRC-Text ("[mm:ss.xx] Zeile") -> [[sekunden, zeile], …], sortiert; Zeilen ohne Zeitstempel fallen weg."""
    out = []
    for raw in text.splitlines():
        stamps = []
        rest = raw
        while True:
            m = LRC_LINE.match(rest)
            if not m:
                break
            stamps.append(int(m.group(1)) * 60 + float(m.group(2)))
            rest = m.group(3)
        line = rest.strip()
        for t in stamps:
            out.append([round(t, 2), line])
    out.sort(key=lambda x: x[0])
    return out


class Screen:
    def __init__(self, app):
        self.app = app
        self.cfg = app.cfg.get("screen", {})
        self.path = Path(app.cfg["general"]["data_dir"]) / "screen.json"
        self.pictures_dir = Path(self.cfg.get("pictures_dir") or "/srv/soundpi/pictures")
        self.lyrics_dir = Path(app.cfg["general"]["data_dir"]) / "lyrics"
        self.settings = dict(DEFAULTS)
        self._load()
        self.subscribers: set[web.WebSocketResponse] = set()
        self._pump: asyncio.Task | None = None
        self._lyrics_cache: dict[str, dict] = {}
        self._energy_prev: float | None = None

    # -- Einstellungen -------------------------------------------------------------
    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text())
            if isinstance(data, dict):
                self.settings.update({k: data[k] for k in DEFAULTS if k in data})
        except (OSError, ValueError):
            pass

    def _save(self) -> None:
        try:
            write_json_atomic(self.path, self.settings)
        except OSError as exc:
            log.warning("screen.json nicht gespeichert: %s", exc)

    def update(self, data: dict) -> dict:
        s = self.settings
        if "mode" in data:
            if data["mode"] not in MODES:
                raise web.HTTPBadRequest(text=f"Unbekannte Betriebsart: {data['mode']}")
            s["mode"] = data["mode"]
        if "theme" in data:
            if data["theme"] not in THEMES:
                raise web.HTTPBadRequest(text=f"Unbekanntes Farbschema: {data['theme']}")
            s["theme"] = data["theme"]
        if "visual" in data:
            if data["visual"] not in VISUALS:
                raise web.HTTPBadRequest(text=f"Unbekannte Visualisierung: {data['visual']}")
            s["visual"] = data["visual"]
        if "text" in data:
            s["text"] = str(data["text"] or "")[:200].strip()
            seconds = data.get("text_seconds")
            s["text_until"] = (time.time() + max(3, min(3600, float(seconds)))) if s["text"] and seconds else \
                (time.time() + 3600 * 24 if s["text"] else 0.0)
        for key in ("clock", "lyrics", "show_next", "wishes", "boost", "kids_calm", "energy", "party", "blackout"):
            if key in data:
                s[key] = bool(data[key])
        if "countdown_at" in data:
            # Zeitpunkt als Unix-Sekunden (0 = aus); Vergangenheit > 2 Min. wird verworfen
            try:
                at = float(data["countdown_at"] or 0)
            except (TypeError, ValueError):
                raise web.HTTPBadRequest(text="countdown_at: Unix-Sekunden erwartet")
            s["countdown_at"] = at if at > time.time() - 120 else 0.0
        if "countdown_text" in data:
            s["countdown_text"] = str(data["countdown_text"] or "")[:80].strip() or DEFAULTS["countdown_text"]
        if "slideshow_seconds" in data:
            s["slideshow_seconds"] = max(3, min(120, int(data["slideshow_seconds"])))
        if "intensity" in data:
            s["intensity"] = max(0.2, min(2.0, float(data["intensity"])))
        self._save()
        self.app.changed()
        return self.snapshot()

    def pictures(self) -> list[str]:
        """Bilder und Videoclips der Diaschau (Dateinamen, sortiert)."""
        try:
            return sorted(p.name for p in self.pictures_dir.iterdir()
                          if p.is_file() and p.suffix.lower() in PICTURE_SUFFIXES + VIDEO_SUFFIXES
                          and not p.name.startswith("."))
        except OSError:
            return []

    def _dj_running(self) -> bool:
        dj = getattr(self.app, "dj", None)
        stream = getattr(self.app, "djstream", None)
        return bool(dj and dj.snapshot().get("running")) or bool(stream and stream.connected)

    def brief(self) -> dict:
        """Für jede Zustandsmeldung (ohne Dateizugriffe): Einstellungen + gültige Ankündigung."""
        s = dict(self.settings)
        if s["text"] and s["text_until"] and s["text_until"] < time.time():
            s["text"] = ""
        if s.get("countdown_at") and s["countdown_at"] < time.time() - 120:
            s["countdown_at"] = 0.0
        return s

    def snapshot(self) -> dict:
        s = dict(self.settings)
        if s["text"] and s["text_until"] and s["text_until"] < time.time():
            s["text"] = ""
        s["pictures"] = len(self.pictures())
        s["pictures_dir"] = str(self.pictures_dir)
        s["modes"] = MODES
        s["themes"] = THEMES
        s["visuals"] = VISUALS
        s["levels_source"] = "dsp" if self._dsp_ready() else "synth"
        s["viewers"] = len(self.subscribers)
        return s

    # -- Pegel für die Visualisierung ---------------------------------------------
    def _dsp_ready(self) -> bool:
        dsp = self.app.dsp
        return bool(dsp and dsp.client is not None and getattr(dsp, "available", False))

    async def levels(self) -> dict:
        """{"rms": [l, r] 0..1, "peak": [..], "beat": 0..1, "bpm", "source": "dsp|synth", "playing": bool}"""
        now = self.app.now()
        playing = now.get("status") == "play"
        bpm = float(now.get("bpm") or 0) or 120.0
        elapsed = float(now.get("elapsed") or 0.0)
        if playing and now.get("elapsed_at"):
            elapsed += time.time() - float(now["elapsed_at"])
        dj = False
        stream = getattr(self.app, "djstream", None)
        live = stream.levels() if stream else None
        if live and not playing:
            # Mixxx überträgt seinen Mix: echte Pegel, Beat und BPM aus dem dekodierten Stream
            return {**live, "playing": True, "dj": True, "t": time.time() - (stream.since or time.time())}
        if not playing and self._dj_running():
            # Mixxx legt auf: Soundpi hört nichts (außer über den Klangprozessor) – Visualisierung läuft im festen Takt
            dj, playing, bpm, elapsed = True, True, DJ_BPM, time.time() % 3600
        offset = float(now.get("beat_offset") or 0.0)   # erster Schlag aus der PC-Analyse
        phase = ((elapsed - offset) * bpm / 60.0) % 1.0
        beat = math.exp(-phase * 7.0) if playing else 0.0
        out = {"beat": round(beat, 3), "bpm": bpm, "playing": playing, "source": "synth", "t": elapsed, "dj": dj}
        energy = 0.85 if dj else 1.0
        if self.settings.get("energy", True) and playing and not dj:
            en = self.app.sidecar.energy_at(now.get("file") or "", elapsed) if hasattr(self.app, "sidecar") else None
            if en:
                energy = en["energy"]
                # drop: deutlicher Energiesprung in den gerade begonnenen Abschnitt (erste 0,4 s)
                prev_rise = energy - (self._energy_prev if self._energy_prev is not None else energy)
                out.update(energy=energy, ahead=en["ahead"], build=round(max(0.0, min(1.0, en["rise"] * 2.5)), 3),
                           drop=bool(prev_rise >= 0.25 and en["in_step"] < 0.4))
                self._energy_prev = energy if en["in_step"] >= 0.4 else self._energy_prev
                if self._energy_prev is None:
                    self._energy_prev = energy
        if self._dsp_ready():
            try:
                rms = await asyncio.wait_for(self.app.dsp.client.playback_rms(), 0.3)
                peak = await asyncio.wait_for(self.app.dsp.client.playback_peak(), 0.3)
                to_lin = lambda db: max(0.0, min(1.0, (float(db) + 60.0) / 60.0))  # noqa: E731
                out.update(rms=[round(to_lin(v), 3) for v in rms[:2]], peak=[round(to_lin(v), 3) for v in peak[:2]],
                           source="dsp")
                return out
            except Exception as exc:   # Klangprozessor antwortet nicht -> nachgebildet
                log.debug("Pegel vom Klangprozessor: %s", exc)
        if not playing:
            out.update(rms=[0.0, 0.0], peak=[0.0, 0.0])
            return out
        bar = (elapsed * bpm / 60.0 / 4.0) % 1.0           # Takt-Verlauf für etwas Bewegung
        base = (0.35 + 0.15 * math.sin(bar * 2 * math.pi)) * (0.4 + 0.6 * energy)
        l = base + 0.45 * beat * (0.5 + 0.5 * energy) + random.uniform(-0.04, 0.04)
        r = base + 0.45 * beat * (0.5 + 0.5 * energy) + random.uniform(-0.04, 0.04)
        out.update(rms=[round(max(0.0, min(1.0, l)), 3), round(max(0.0, min(1.0, r)), 3)],
                   peak=[round(min(1.0, l + 0.2), 3), round(min(1.0, r + 0.2), 3)])
        return out

    def subscribe(self, ws: web.WebSocketResponse) -> None:
        self.subscribers.add(ws)
        if self._pump is None or self._pump.done():
            self._pump = asyncio.get_running_loop().create_task(self._pump_levels())

    def unsubscribe(self, ws: web.WebSocketResponse) -> None:
        self.subscribers.discard(ws)

    async def _pump_levels(self) -> None:
        """Pegel ~12× pro Sekunde an die Beamer-Seiten schicken, solange eine zuschaut."""
        try:
            while self.subscribers:
                msg = json.dumps({"type": "levels", **await self.levels()})
                for ws in list(self.subscribers):
                    try:
                        await ws.send_str(msg)
                    except (ConnectionError, RuntimeError):
                        self.subscribers.discard(ws)
                await asyncio.sleep(0.08)
        except asyncio.CancelledError:
            pass

    async def close(self) -> None:
        if self._pump:
            self._pump.cancel()

    # -- Liedtexte (LRCLIB, zeitsynchron) -----------------------------------------
    async def lyrics(self, artist: str, title: str, duration: float = 0.0, file: str = "") -> dict:
        """{"synced": [[t, zeile], …], "plain": "…", "source": "lrc|lrclib|demo|cache|none"}

        Eine `.lrc`-Datei neben dem Titel (gleicher Name) hat Vorrang vor LRCLIB.
        """
        artist, title = artist.strip(), title.strip()
        if title.endswith(" (Karaoke)"):
            title = title[: -len(" (Karaoke)")]
        if file:
            file = self.app.sidecar.original_for(file)
            text = self.app.sidecar.lrc_text(file)
            if text:
                synced = parse_lrc(text)
                plain = "" if synced else "\n".join(l for l in text.splitlines() if l.strip())
                return {"synced": synced, "plain": plain, "source": "lrc"}
        if not title:
            return {"synced": [], "plain": "", "source": "none"}
        if self.app.demo:
            return {"synced": [[t, line] for t, line in DEMO_LYRICS], "plain": "", "source": "demo"}
        key = hashlib.sha1(f"{artist.lower()}|{title.lower()}".encode()).hexdigest()[:16]
        if key in self._lyrics_cache:
            return self._lyrics_cache[key]
        cache = self.lyrics_dir / f"{key}.json"
        try:
            data = json.loads(cache.read_text())
            self._lyrics_cache[key] = data
            return data
        except (OSError, ValueError):
            pass
        data = {"synced": [], "plain": "", "source": "none"}
        if self.settings.get("lyrics") and self.app.http is not None:
            params = {"artist_name": artist, "track_name": title}
            if duration:
                params["duration"] = str(int(duration))
            try:
                async with self.app.http.get("https://lrclib.net/api/get", params=params, timeout=6,
                                             headers={"User-Agent": "Soundpi (https://github.com/Wolfsrudel-Gaming/audiopi)"}) as r:
                    if r.status == 200:
                        j = await r.json()
                        data = {"synced": parse_lrc(j.get("syncedLyrics") or ""), "plain": j.get("plainLyrics") or "",
                                "source": "lrclib"}
                    elif r.status == 404:
                        data["source"] = "none"
            except Exception as exc:
                log.debug("LRCLIB: %s", exc)
                return data   # nicht zwischenspeichern, später erneut versuchen
        try:
            self.lyrics_dir.mkdir(parents=True, exist_ok=True)
            write_json_atomic(cache, data)
        except OSError:
            pass
        self._lyrics_cache[key] = data
        return data


routes = web.RouteTableDef()


def _screen(request) -> Screen:
    return request.app[SOUNDPI].screen


@routes.get("/screen")
async def screen_page(request):
    """Beamer-/Party-Bild – für Beamer, Fernseher, zweiten Pi; keine Bedienung nötig."""
    return web.FileResponse(UI_DIR / "screen.html", headers={"Cache-Control": "no-cache"})


@routes.get("/api/screen")
async def screen_get(request):
    return web.json_response(_screen(request).snapshot())


@routes.post("/api/screen")
async def screen_set(request):
    """{"mode", "theme", "visual", "text", "text_seconds", "clock", "slideshow_seconds", "intensity", "lyrics",
    "show_next", "wishes", "boost", "kids_calm", "energy", "party", "blackout"}"""
    try:
        data = await request.json()
    except ValueError:
        data = {}
    return web.json_response(_screen(request).update(data if isinstance(data, dict) else {}))


@routes.get("/api/screen/levels")
async def screen_levels(request):
    return web.json_response(await _screen(request).levels())


@routes.get("/api/screen/pictures")
async def screen_pictures(request):
    s = _screen(request)
    names = s.pictures()
    return web.json_response({"dir": str(s.pictures_dir), "pictures": [f"/pictures/{n}" for n in names],
                              "videos": [f"/pictures/{n}" for n in names if n.lower().endswith(VIDEO_SUFFIXES)]})


@routes.get("/pictures/{name}")
async def screen_picture(request):
    s = _screen(request)
    name = request.match_info["name"]
    if "/" in name or name.startswith(".") or name not in s.pictures():
        raise web.HTTPNotFound()
    return web.FileResponse(s.pictures_dir / name, headers={"Cache-Control": "max-age=3600"})


@routes.get("/api/screen/lyrics")
async def screen_lyrics(request):
    q = request.query
    try:
        duration = float(q.get("duration") or 0)
    except ValueError:
        duration = 0.0
    return web.json_response(await _screen(request).lyrics(q.get("artist", ""), q.get("title", ""), duration,
                                                           q.get("file", "")))
