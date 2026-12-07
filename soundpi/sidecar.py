"""Sidecar-Daten neben Musikdateien: BPM, Tonart (Camelot), Lautheit, Wellenform, Stems.

Erzeugt am PC mit `scripts/pc/analyse.py` (`<Titel>.soundpi.json`, Endung der Musikdatei ersetzt),
kopiert nach `/srv/soundpi/music`. Hier nur lesen: aktueller Titel (`for_now`), Index aller Sidecars
(`index`, gecacht), harmonisch passende Titel (`matching`: Camelot-Nachbarn + Tempo ±8 %).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import time
from pathlib import Path

from aiohttp import web

from .appkeys import SOUNDPI

log = logging.getLogger(__name__)

SUFFIX = ".soundpi.json"
INDEX_TTL = 60.0
BPM_TOLERANCE = 0.08
AUTODJ_DEFAULTS = {"on": False, "crossfade": 4, "lead": 25, "mood": "auto"}   # lead = Sekunden vor dem Ende einreihen
MOODS = {"auto": None, "calm": 0.3, "mid": 0.55, "high": 0.85}   # Ziel-Energie (0..1) der nächsten Titel; auto = wie jetzt
MOOD_LABELS = {"auto": "halten", "calm": "ruhig", "mid": "mittel", "high": "Party"}
AUTODJ_HISTORY = 25
# Demo-Bibliothek (Titel der Demo-Quelle + ein paar weitere, damit „passende Titel" etwas zeigen)
DEMO = {
    "Die Wellenreiter/Küstenstraße/Morgenlicht.flac": {"bpm": 124.0, "camelot": "8A", "key": "A-Moll", "lufs": -9.8,
                                                      "karaoke": "Morgenlicht.karaoke.mp3",
                                                      "tags": {"title": "Morgenlicht", "artist": "Die Wellenreiter"}},
    "Lena Sommer/Fernweh/Nachtzug.flac": {"bpm": 126.0, "camelot": "9A", "key": "E-Moll", "lufs": -8.9,
                                          "tags": {"title": "Nachtzug", "artist": "Lena Sommer"}},
    "Trio Grau/Stille Tage/Kaffee & Regen.flac": {"bpm": 92.0, "camelot": "5B", "key": "D#-Dur", "lufs": -14.2,
                                                  "tags": {"title": "Kaffee & Regen", "artist": "Trio Grau"}},
    "Lena Sommer/Fernweh/Sternenstaub.flac": {"bpm": 125.0, "camelot": "8B", "key": "C-Dur", "lufs": -9.1,
                                              "tags": {"title": "Sternenstaub", "artist": "Lena Sommer"}},
    "Die Wellenreiter/Küstenstraße/Ebbe.flac": {"bpm": 62.0, "camelot": "7A", "key": "D-Moll", "lufs": -12.0,
                                                "tags": {"title": "Ebbe", "artist": "Die Wellenreiter"}},
    "Trio Grau/Stille Tage/Fensterbank.flac": {"bpm": 128.0, "camelot": "3B", "key": "C#-Dur", "lufs": -10.0,
                                               "tags": {"title": "Fensterbank", "artist": "Trio Grau"}},
}


def _demo_waveform(seed: str, n: int = 240) -> list[int]:
    """Deterministische Wellenform für die Demo (ruhiges Intro, voller Mittelteil, Ausklang)."""
    import math
    out = []
    h = int(hashlib.sha1(seed.encode()).hexdigest()[:8], 16)
    for i in range(n):
        x = i / n
        env = 0.35 + 0.65 * min(1.0, x / 0.12) * min(1.0, (1 - x) / 0.15)
        wobble = 0.75 + 0.25 * math.sin(i * 0.9 + h % 7) * math.cos(i * 0.23 + h % 5)
        out.append(int(round(100 * env * wobble)))
    top = max(out) or 1
    return [int(round(100 * v / top)) for v in out]


def _demo_energy(seed: str, duration: float = 214.0, step: float = 2.0) -> list[int]:
    """Energie je 2 s für die Demo: leises Intro, Aufbau, „Drop“ bei etwa einem Drittel, voller Mittelteil, Ausklang."""
    n = max(1, int(duration / step))
    wave = _demo_waveform(seed, n)
    out = []
    for i, v in enumerate(wave):
        x = i / n
        if x < 0.2:
            env = 0.3 + 0.3 * x / 0.2                      # Aufbau
        elif x < 0.32:
            env = 0.45 + 0.5 * (x - 0.2) / 0.12            # Steigerung bis zum Drop
        elif x < 0.85:
            env = 1.0
        else:
            env = 1.0 - 0.6 * (x - 0.85) / 0.15
        out.append(int(round(min(100, max(5, env * (60 + 0.4 * v))))))
    return out


for _k, _v in DEMO.items():
    _v.setdefault("waveform", _demo_waveform(_k))
    _v.setdefault("duration", 214.0)
    _v.setdefault("energy", _demo_energy(_k))
    _v.setdefault("intro_end", 24.0)
    _v.setdefault("outro_start", 184.0)
    _v.setdefault("beat_offset", 0.2)

KARAOKE_MARK = ".karaoke"
ENERGY_STEP = 2.0          # Sekunden je Energie-Wert im Sidecar (analyse.py energy_curve)
FIELDS = ("bpm", "bpm_confidence", "beat_offset", "key", "camelot", "key_confidence", "lufs", "peak_db",
          "gain_db", "intro_end", "outro_start", "stems")


def camelot_parts(code: str) -> tuple[int, str] | None:
    code = (code or "").strip().upper()
    if len(code) < 2 or code[-1] not in "AB" or not code[:-1].isdigit():
        return None
    n = int(code[:-1])
    return (n, code[-1]) if 1 <= n <= 12 else None


def key_compat(a: str, b: str) -> float:
    """Harmonische Verträglichkeit nach Camelot-Rad: 1 gleich, 0.9 Nachbar, 0.8 Dur/Moll-Partner, sonst 0."""
    pa, pb = camelot_parts(a), camelot_parts(b)
    if not pa or not pb:
        return 0.0
    (na, la), (nb, lb) = pa, pb
    if la == lb:
        if na == nb:
            return 1.0
        if (na - nb) % 12 in (1, 11):
            return 0.9
        return 0.0
    return 0.8 if na == nb else 0.0


def bpm_compat(a: float, b: float, tol: float = BPM_TOLERANCE) -> float:
    """1 bei gleichem Tempo, linear bis 0 bei ±tol; halbes/doppeltes Tempo zählt gedämpft."""
    if not a or not b:
        return 0.0
    best = 0.0
    for factor, weight in ((1.0, 1.0), (2.0, 0.6), (0.5, 0.6)):
        diff = abs(b * factor / a - 1.0)
        if diff < tol:
            best = max(best, weight * (1.0 - diff / tol))
    return best


class Sidecar:
    def __init__(self, app) -> None:
        self.app = app
        self.music_dir = Path(app.cfg.get("mpd", {}).get("music_dir") or "/srv/soundpi/music")
        self._cache: dict[str, tuple[float, dict | None]] = {}
        self._index: dict[str, dict] = {}
        self._index_at = 0.0
        self.autodj = dict(AUTODJ_DEFAULTS)
        self._autodj_path = Path(app.cfg.get("general", {}).get("data_dir") or "/var/lib/soundpi") / "autodj.json"
        try:
            saved = json.loads(self._autodj_path.read_text(encoding="utf-8"))
            self.autodj.update({k: saved[k] for k in AUTODJ_DEFAULTS if k in saved})
        except (OSError, ValueError):
            pass
        self.autodj["on"] = bool(self.autodj["on"])
        self._history: list[str] = []
        self._task: asyncio.Task | None = None
        self._last_enqueued_for = ""

    # -- Karaoke-Datei ↔ Original ------------------------------------------------------------
    @staticmethod
    def is_karaoke(file: str) -> bool:
        stem = file.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        return stem.endswith(KARAOKE_MARK)

    def original_for(self, file: str) -> str:
        """„Album/Titel.karaoke.mp3“ → Original „Album/Titel.<ext>“ (über die Sidecar-Nachbarn gefunden)."""
        if not self.is_karaoke(file):
            return file
        folder, _, name = file.rpartition("/")
        stem = name.rsplit(".", 1)[0][: -len(KARAOKE_MARK)]
        if self.app.demo:
            for k in DEMO:
                if k.startswith(folder + "/" if folder else "") and k.rsplit("/", 1)[-1].rsplit(".", 1)[0] == stem:
                    return k
            return file
        base = self.music_dir / folder if folder else self.music_dir
        try:
            for p in base.iterdir():
                if p.is_file() and p.stem == stem and not p.name.endswith((".json", ".lrc", ".txt")):
                    return f"{folder}/{p.name}" if folder else p.name
        except OSError:
            pass
        return file

    def karaoke_for(self, file: str) -> str | None:
        """Relativer Pfad der Karaoke-Datei zum Original (laut Sidecar, Datei muss existieren)."""
        orig = self.original_for(file)
        data = self.load(orig)
        name = (data or {}).get("karaoke")
        if not name or "/" in name:
            return None
        folder = orig.rpartition("/")[0]
        rel = f"{folder}/{name}" if folder else name
        if self.app.demo or (self.music_dir / rel).is_file():
            return rel
        return None

    # -- Lesen -----------------------------------------------------------------------------
    def path_for(self, file: str) -> Path | None:
        if not file or "://" in file or file.startswith("/") or ".." in file.split("/"):
            return None
        return (self.music_dir / file).with_suffix(SUFFIX)

    def load(self, file: str) -> dict | None:
        """Sidecar des Titels (relativer Pfad wie bei MPD) oder None; gecacht nach Änderungszeit."""
        if self.app.demo:
            return DEMO.get(file)
        p = self.path_for(file)
        if p is None:
            return None
        try:
            mtime = p.stat().st_mtime
        except OSError:
            self._cache.pop(file, None)
            return None
        hit = self._cache.get(file)
        if hit and hit[0] == mtime:
            return hit[1]
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or "bpm" not in data:
                data = None
        except (OSError, ValueError) as exc:
            log.debug("Sidecar %s: %s", p, exc)
            data = None
        self._cache[file] = (mtime, data)
        return data

    def for_now(self, now: dict) -> dict:
        """Felder, die in `now` eingemischt werden (nur bei lokalen Titeln mit Sidecar)."""
        file = now.get("file")
        if not file:
            return {}
        orig = self.original_for(file)
        data = self.load(orig)
        if not data:
            return {"analysed": False}
        out = {k: data[k] for k in FIELDS if k in data}
        out["analysed"] = True
        karaoke = self.karaoke_for(orig)
        if karaoke:
            out["karaoke"] = karaoke
            out["karaoke_on"] = file != orig
            if file != orig:
                out["original"] = orig
        return out

    def energy_at(self, file: str, t: float, ahead: float = 8.0) -> dict | None:
        """Energie des Titels an Stelle t (0..1) + Blick nach vorn: {"energy", "ahead", "step", "rise"}.

        `energy` im Sidecar ist RMS je ENERGY_STEP s (0..100). `rise` = Energiesprung zum nächsten
        Abschnitt (positiv = Drop/Aufbau kommt), `ahead` = Mittel der nächsten `ahead` Sekunden.
        """
        if not file:
            return None
        data = self.load(self.original_for(file))
        curve = (data or {}).get("energy")
        if not curve or not isinstance(curve, list):
            return None
        n = len(curve)
        i = max(0, min(n - 1, int(t / ENERGY_STEP)))
        cur = float(curve[i]) / 100.0
        k = max(1, int(ahead / ENERGY_STEP))
        nxt = curve[i + 1: i + 1 + k] or [curve[i]]
        return {"energy": round(cur, 3), "ahead": round(sum(nxt) / len(nxt) / 100.0, 3),
                "rise": round(float(nxt[0]) / 100.0 - cur, 3), "step": ENERGY_STEP,
                "in_step": round(t - i * ENERGY_STEP, 2)}

    # -- Index / passende Titel -----------------------------------------------------------
    def index(self, force: bool = False) -> dict[str, dict]:
        if self.app.demo:
            return {k: {**v, "file": k} for k, v in DEMO.items()}
        if not force and time.monotonic() - self._index_at < INDEX_TTL:
            return self._index
        idx: dict[str, dict] = {}
        root = self.music_dir
        if root.is_dir():
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if not d.startswith(".") and not d.endswith(".stems")]
                for fn in filenames:
                    if not fn.endswith(SUFFIX):
                        continue
                    sc = Path(dirpath) / fn
                    try:
                        data = json.loads(sc.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        continue
                    if not isinstance(data, dict) or "bpm" not in data:
                        continue
                    audio = self._audio_for(sc, data)
                    if not audio:
                        continue
                    rel = str(audio.relative_to(root))
                    idx[rel] = {"file": rel, "bpm": data.get("bpm"), "camelot": data.get("camelot"),
                                "key": data.get("key"), "lufs": data.get("lufs"), "duration": data.get("duration"),
                                "stems": bool(data.get("stems")), "tags": data.get("tags") or {}}
        self._index, self._index_at = idx, time.monotonic()
        return idx

    @staticmethod
    def _audio_for(sidecar: Path, data: dict) -> Path | None:
        stem = sidecar.name[: -len(SUFFIX)]
        named = data.get("file")
        if named and (sidecar.parent / named).is_file() and Path(named).stem == stem:
            return sidecar.parent / named
        for p in sidecar.parent.iterdir():
            if p.is_file() and p.stem == stem and p.suffix.lower() not in (".json", ".lrc", ".txt"):
                return p
        return None

    @staticmethod
    def mean_energy(e: dict) -> float | None:
        """Mittlere Energie eines Titels 0..1: aus der Kurve `energy[]`, ersatzweise aus der Lautheit (LUFS)."""
        curve = e.get("energy") or []
        lufs = e.get("lufs")
        from_lufs = max(0.0, min(1.0, (float(lufs) + 20.0) / 12.0)) if lufs is not None else None   # -20 → 0, -8 → 1
        if curve:
            c = sum(float(v) for v in curve) / len(curve) / 100.0
            return round(0.6 * c + 0.4 * from_lufs, 3) if from_lufs is not None else round(c, 3)
        return from_lufs

    def matching(self, file: str | None, limit: int = 8, mood: str | None = None) -> list[dict]:
        """Harmonisch passende Titel zum gegebenen (oder laufenden) Titel, beste zuerst.

        `mood` (Auto-DJ-Stimmung): ruhig/mittel/Party ziehen Titel mit passender Energie nach vorn,
        `auto` hält die Energie des laufenden Titels."""
        if file is None:
            file = self.app.player.snapshot().get("file") or ""
        file = self.original_for(file) if file else file
        cur = self.load(file) if file else None
        if not cur:
            return []
        mood = mood or self.autodj.get("mood") or "auto"
        target = MOODS.get(mood)
        if target is None:
            target = self.mean_energy(cur)
        out = []
        for rel, e in self.index().items():
            if rel == file:
                continue
            k = key_compat(cur.get("camelot", ""), e.get("camelot", ""))
            b = bpm_compat(float(cur.get("bpm") or 0), float(e.get("bpm") or 0))
            if k <= 0 or b <= 0:
                continue
            score = 0.6 * k + 0.4 * b
            energy = self.mean_energy(e)
            if target is not None and energy is not None:
                score *= 0.75 + 0.25 * (1.0 - min(1.0, abs(energy - target) / 0.5))   # bis −25 % bei falscher Stimmung
            out.append({**self._display(rel, e), "energy": energy, "score": round(score, 3)})
        out.sort(key=lambda x: -x["score"])
        return out[:limit]

    @staticmethod
    def _display(rel: str, e: dict) -> dict:
        tags = e.get("tags") or {}
        parts = rel.rsplit("/", 1)
        title = tags.get("title") or Path(parts[-1]).stem
        artist = tags.get("artist") or tags.get("album_artist") or (parts[0].split("/")[0] if len(parts) > 1 else "")
        return {"file": rel, "title": title, "artist": artist, "bpm": e.get("bpm"), "camelot": e.get("camelot"),
                "key": e.get("key"), "lufs": e.get("lufs"), "stems": bool(e.get("stems"))}

    def stats(self) -> dict:
        idx = self.index()
        return {"analysed": len(idx), "with_stems": sum(1 for e in idx.values() if e.get("stems")),
                "music_dir": str(self.music_dir)}

    # -- Abspielen ------------------------------------------------------------------------
    async def play(self, file: str, enqueue: bool = False) -> bool:
        lib = self.app.player.library
        if not lib or not hasattr(lib, "play_file"):
            return False
        if file not in self.index() and not self.app.demo:
            # auch nicht analysierte Titel dürfen gespielt werden, aber nur echte Dateien im Musikordner
            if not (self.music_dir / file).is_file():
                return False
        try:
            return bool(await lib.play_file(file, enqueue=enqueue))
        except (ConnectionError, OSError) as exc:
            log.warning("Sidecar-Abspielen %s: %s", file, exc)
            return False

    # -- Karaoke: Gesang raus / rein an gleicher Stelle ------------------------------------------
    async def set_karaoke(self, on: bool) -> dict:
        now = self.app.now()
        file = now.get("file") or ""
        if not file or not now.get("karaoke"):
            raise ValueError("Für diesen Titel gibt es keine Karaoke-Datei")
        target = now["karaoke"] if on else now.get("original") or self.original_for(file)
        lib = self.app.player.library
        if not lib or not hasattr(lib, "swap_file"):
            raise ValueError("Karaoke geht nur mit der lokalen Musik")
        if target != file:
            await lib.swap_file(target)
        screen = self.app.screen
        if on and screen.settings.get("mode") != "lyrics":
            self._screen_mode_before = screen.settings.get("mode", "auto")
            screen.update({"mode": "lyrics"})
        elif not on and getattr(self, "_screen_mode_before", None):
            screen.update({"mode": self._screen_mode_before})
            self._screen_mode_before = None
        self.app.changed()
        return {"on": on, "file": target}

    # -- Auto-DJ: passenden Titel rechtzeitig einreihen -------------------------------------
    def autodj_snapshot(self) -> dict:
        return {**AUTODJ_DEFAULTS, **self.autodj, "available": bool(self.index()),
                "last": self._history[-1] if self._history else None, "moods": MOOD_LABELS}

    async def set_autodj(self, on: bool | None = None, crossfade: int | None = None, lead: int | None = None,
                         mood: str | None = None) -> dict:
        if mood is not None:
            if mood not in MOODS:
                raise ValueError(f"Unbekannte Stimmung: {mood}")
            self.autodj["mood"] = mood
        if crossfade is not None:
            self.autodj["crossfade"] = max(0, min(15, int(crossfade)))
        if lead is not None:
            self.autodj["lead"] = max(10, min(90, int(lead)))
        if on is not None:
            self.autodj["on"] = bool(on)
        try:
            self._autodj_path.parent.mkdir(parents=True, exist_ok=True)
            self._autodj_path.write_text(json.dumps(self.autodj), encoding="utf-8")
        except OSError as exc:
            log.warning("Auto-DJ-Einstellungen: %s", exc)
        lib = self.app.player.library
        if lib and hasattr(lib, "set_crossfade"):
            try:
                await lib.set_crossfade(self.autodj["crossfade"] if self.autodj["on"] else 0)
            except (ConnectionError, OSError) as exc:
                log.debug("Crossfade: %s", exc)
        if self.autodj["on"]:
            await self.autodj_step()
        self.app.changed()
        return self.autodj_snapshot()

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.get_running_loop().create_task(self._autodj_loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            self._task = None

    async def _autodj_loop(self) -> None:
        while True:
            try:
                await asyncio.sleep(2.0)
                if self.autodj["on"]:
                    await self.autodj_step()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 – Auto-DJ darf den Core nicht reißen
                log.exception("Auto-DJ")

    async def autodj_step(self) -> str | None:
        """Kurz vor dem Ende eines analysierten Titels (ohne Nachfolger) den besten passenden einreihen."""
        now = self.app.now()
        file = now.get("file") or ""
        if not file or now.get("status") != "play" or not now.get("analysed"):
            return None
        if file not in self._history:
            self._history.append(file)
            del self._history[:-AUTODJ_HISTORY]
        if now.get("next_file") or self._last_enqueued_for == file:
            return None
        duration = float(now.get("duration") or 0)
        pos = float(now.get("elapsed") or 0) + (time.time() - float(now.get("elapsed_at") or time.time()))
        lead = float(self.autodj["lead"])
        outro = float(now.get("outro_start") or 0)
        if outro and duration - outro > lead:
            lead = min(60.0, duration - outro)
        if duration <= 0 or duration - pos > lead:
            return None
        cands = [m for m in self.matching(file, limit=30) if m["file"] not in self._history]
        if not cands:
            cands = self.matching(file, limit=30)       # alles schon gespielt: Wiederholung erlauben
        if not cands:
            return None
        pick = cands[0]["file"]
        if await self.play(pick, enqueue=True):
            self._last_enqueued_for = file
            self._history.append(pick)
            del self._history[:-AUTODJ_HISTORY]
            log.info("Auto-DJ: %s → %s", file, pick)
            self.app.changed()
            return pick
        return None

    # -- Liedtext-Datei neben dem Titel ------------------------------------------------------
    def lrc_text(self, file: str) -> str | None:
        if self.app.demo:
            p = (self.music_dir / file).with_suffix(".lrc") if file and not file.startswith("/") else None
        else:
            p = self.path_for(file)
            p = p.with_suffix("").with_suffix(".lrc") if p else None
        if not p:
            return None
        try:
            return p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None

    @staticmethod
    def key_for(file: str) -> str:
        return hashlib.sha1(file.encode()).hexdigest()[:12]


# -- HTTP ----------------------------------------------------------------------------------------
routes = web.RouteTableDef()


def _sc(request) -> Sidecar:
    return request.app[SOUNDPI].sidecar


@routes.get("/api/sidecar")
async def sidecar_get(request):
    sc = _sc(request)
    file = request.query.get("file") or sc.app.player.snapshot().get("file") or ""
    data = sc.load(file) if file else None
    if not data:
        return web.json_response({"file": file, "analysed": False, **sc.stats()})
    slim = {k: v for k, v in data.items() if k not in ("energy",)}
    return web.json_response({"file": file, "analysed": True, **slim})


@routes.get("/api/sidecar/matching")
async def sidecar_matching(request):
    sc = _sc(request)
    try:
        limit = max(1, min(30, int(request.query.get("limit", 8))))
    except ValueError:
        limit = 8
    return web.json_response(sc.matching(request.query.get("file"), limit))


@routes.get("/api/sidecar/stats")
async def sidecar_stats(request):
    return web.json_response(_sc(request).stats())


@routes.get("/api/sidecar/autodj")
async def sidecar_autodj_get(request):
    return web.json_response(_sc(request).autodj_snapshot())


@routes.post("/api/sidecar/autodj")
async def sidecar_autodj_set(request):
    try:
        data = await request.json()
    except ValueError:
        data = {}
    try:
        try:
            snap = await _sc(request).set_autodj(on=data.get("on"), crossfade=data.get("crossfade"), lead=data.get("lead"),
                                                 mood=data.get("mood"))
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc))
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text="ungültige Werte")
    return web.json_response(snap)


@routes.post("/api/sidecar/karaoke")
async def sidecar_karaoke(request):
    try:
        data = await request.json()
    except ValueError:
        data = {}
    try:
        return web.json_response(await _sc(request).set_karaoke(bool(data.get("on", True))))
    except ValueError as exc:
        raise web.HTTPBadRequest(text=str(exc))
    except (ConnectionError, OSError) as exc:
        raise web.HTTPServiceUnavailable(text=str(exc))


@routes.post("/api/sidecar/play")
async def sidecar_play(request):
    try:
        data = await request.json()
    except ValueError:
        data = {}
    file = str(data.get("file") or "")
    if not file:
        raise web.HTTPBadRequest(text="file fehlt")
    ok = await _sc(request).play(file, enqueue=bool(data.get("enqueue")))
    return web.json_response({"ok": ok})
