"""Ablauf einer Messung: Klangprozessor umschalten, aplay/arecord gleichzeitig, auswerten, ablegen.

`Measure(app)` hängt am Soundpi-Objekt (core.py) und benutzt davon: `cfg["measure"]`, `data_dir`,
`demo`, `changed()`, `mark_busy()`, `player.pause()`, `dsp` (oder None), `car.driving` (falls es
das Auto-Modul gibt). Vom Klangprozessor werden – defensiv, über getattr – die Haken
`measure_begin(target, reference, corrected, level_db)`, `measure_end()` und `outputs()` benutzt.
Fehlen sie oder gibt es keinen DSP, spielt das Stereo-Signal direkt: Referenz auf dem einen,
Sweep auf dem anderen Kanal (`fl`/`fr`).

Ohne numpy bleibt das Modul ladbar; `available` ist dann False und `problem` erklärt es.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import os
import re
import tempfile
from pathlib import Path

from ..util import read_json, write_json_atomic
from . import calibration, store

try:
    import numpy as np

    from . import eqfit
    from . import sweep as sw
    PROBLEM = ""
except ImportError as exc:                       # pragma: no cover – nur ohne numpy
    np = None
    eqfit = sw = None
    PROBLEM = f"Einmessen braucht das Python-Paket numpy ({exc}). Installieren: sudo apt install python3-numpy"

log = logging.getLogger("soundpi.measure")

RATE = 48000
LEAD_S = 0.3            # Aufnahme beginnt so lange vor der Wiedergabe (analyze_check rechnet damit)
EXTRA_S = 0.5           # Aufnahme läuft so lange nach dem Signal weiter (Puffer, Start von aplay)
TIMEOUT_EXTRA_S = 15.0  # Prozesse dürfen so viel länger brauchen als das Signal dauert
STEPS = ("prepare", "play", "analyze", "done")
LEVEL_RANGE = (-50.0, -10.0)
SWEEP_LIMITS = {"f0": (10.0, 5000.0), "f1": (500.0, 24000.0), "seconds": (1.0, 10.0)}
FORMATS = ("S16_LE", "S32_LE")
DEFAULTS = {"mic_device": "mic", "mic_channel": 0, "mic_channels": 2, "mic_format": "S16_LE",
            "calibration": "flat", "level_db": -30.0, "play_device": "voice"}
SETTINGS_FILE = "measure.json"      # vom Nutzer geänderte [measure]-Werte (<data_dir>/measure.json)
MAX_ALIGN_DELAY_MS = 20.0
MIN_ALIGN_GAIN_DB = -12.0
SNR_GOOD_DB = 40.0
SNR_WEAK_DB = 25.0
DEMO_PAUSE_S = 0.4      # Demo: so lange bleibt jeder Schritt sichtbar

# Ausgänge, wenn es keinen Klangprozessor gibt (das Stereo-Signal spielt direkt)
PLAIN_OUTPUTS = [
    {"index": 0, "key": "fl", "label": "Vorn links", "side": "left", "way": "full", "zone": "front"},
    {"index": 1, "key": "fr", "label": "Vorn rechts", "side": "right", "way": "full", "zone": "front"},
]

# Demo-Modus: nachgebildete Boxen je Ausgang (Filter wie in CamillaDSP, Laufzeit in s)
_HP = {"type": "Highpass", "freq": 70.0, "q": 0.7}
DEMO_BOXES = {
    "fl": {"filters": [_HP, {"type": "Peaking", "freq": 180.0, "gain": 6.0, "q": 3.0},
                       {"type": "Peaking", "freq": 1200.0, "gain": -5.0, "q": 2.0},
                       {"type": "Peaking", "freq": 5000.0, "gain": 4.0, "q": 2.5}],
           "delay": 0.0040, "gain_db": -12.0, "invert": False},
    "fr": {"filters": [_HP, {"type": "Peaking", "freq": 160.0, "gain": 5.0, "q": 2.5},
                       {"type": "Peaking", "freq": 900.0, "gain": -3.0, "q": 2.0},
                       {"type": "Peaking", "freq": 6000.0, "gain": 3.0, "q": 2.0}],
           "delay": 0.0052, "gain_db": -14.0, "invert": False},
    "rl": {"filters": [{"type": "Highpass", "freq": 90.0, "q": 0.7},
                       {"type": "Peaking", "freq": 120.0, "gain": 7.0, "q": 3.0},
                       {"type": "Peaking", "freq": 3000.0, "gain": -4.0, "q": 1.5}],
           "delay": 0.0018, "gain_db": -11.0, "invert": True},
    "rr": {"filters": [{"type": "Highpass", "freq": 90.0, "q": 0.7},
                       {"type": "Peaking", "freq": 130.0, "gain": 6.0, "q": 3.0},
                       {"type": "Peaking", "freq": 2500.0, "gain": -3.0, "q": 1.5}],
           "delay": 0.0026, "gain_db": -12.5, "invert": False},
    "sub": {"filters": [{"type": "Lowpass", "freq": 120.0, "q": 0.7},
                        {"type": "Peaking", "freq": 45.0, "gain": 5.0, "q": 4.0}],
            "delay": 0.0075, "gain_db": -10.0, "invert": False},
}


class MeasureError(ValueError):
    """Fehler mit deutscher Meldung für die Oberfläche; `status` ist der HTTP-Status (400/403/404)."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _num(value, default: float, lo: float, hi: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    if v != v:
        return default
    return min(hi, max(lo, v))


class Measure:
    """Einmessen: Zustand, Ablauf, Zugriff auf Ablage und Kalibrierungen."""

    demo_pause = DEMO_PAUSE_S

    def __init__(self, app):
        self.app = app
        self.available = np is not None
        self.problem = PROBLEM
        self.busy = False
        self.step = ""
        self.last: dict | None = None          # Kopf der letzten Messung (ohne Kurven)
        self.error = ""
        self._procs: list[asyncio.subprocess.Process] = []
        data_dir = Path(getattr(app, "data_dir", "."))
        self.store = store.Store(data_dir / "measure")
        builtin = Path(os.environ.get("SOUNDPI_MICS",
                                      Path(__file__).resolve().parents[2] / "config" / "mics"))
        self.library = calibration.Library(data_dir / "mics", builtin)
        self._settings_path = data_dir / SETTINGS_FILE
        cfg = getattr(app, "cfg", None) or {}
        section = cfg.setdefault("measure", {}) if isinstance(cfg, dict) else {}
        merged = {**DEFAULTS, **{k: v for k, v in section.items() if k in DEFAULTS}}
        saved = read_json(self._settings_path, {}) or {}
        merged.update({k: v for k, v in saved.items() if k in DEFAULTS})
        section.update(merged)
        self.cfg = section

    # -- Lebenslauf / Zustand -----------------------------------------------------------------

    async def start(self) -> None:
        for folder in (self.store.folder, self.library.user_dir):
            try:
                Path(folder).mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                log.warning("Einmessen: Ordner %s nicht anlegbar: %s", folder, exc)

    async def stop(self) -> None:
        for proc in list(self._procs):
            if proc.returncode is None:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
        self._procs.clear()

    def snapshot(self) -> dict:
        return {"available": self.available, "busy": self.busy, "step": self.step}

    def info(self) -> dict:
        """Alles für `GET /api/measure`."""
        return {
            **self.snapshot(),
            "problem": self.problem,
            "error": self.error,
            "mic": {"device": self.cfg["mic_device"], "channel": int(self.cfg["mic_channel"]),
                    "channels": int(self.cfg["mic_channels"]), "format": self.cfg["mic_format"],
                    "calibration": self.cfg["calibration"]},
            "mics": self.mics(),
            "calibrations": self.library.list(),
            "targets": list(eqfit.TARGETS) if eqfit else [],
            "smoothings": list(sw.SMOOTHING) if sw else [],
            "outputs": self.outputs(),
            "measurements": self.store.list(),
            "level_db": float(self.cfg["level_db"]),
            "level_range": list(LEVEL_RANGE),
            "dsp": self.app.dsp is not None if hasattr(self.app, "dsp") else False,
            "last": self.last,
        }

    def _set_step(self, step: str) -> None:
        self.step = step
        mark = getattr(self.app, "mark_busy", None)
        if callable(mark):
            mark()
        sender = getattr(self.app, "broadcast", None)
        if callable(sender):
            result = sender({"type": "measure", "step": step, "busy": self.busy})
            if inspect.isawaitable(result):
                asyncio.ensure_future(result)
        self.app.changed()

    # -- Ausgänge / Mikrofone -----------------------------------------------------------------

    def outputs(self) -> list[dict]:
        dsp = getattr(self.app, "dsp", None)
        getter = getattr(dsp, "outputs", None)
        if dsp is not None and callable(getter):
            try:
                outs = getter()
                if outs:
                    return [dict(o) for o in outs]
            except Exception as exc:        # noqa: BLE001 – der DSP ist Fremdcode
                log.warning("Einmessen: dsp.outputs() fehlgeschlagen: %s", exc)
        return [dict(o) for o in PLAIN_OUTPUTS]

    def _output(self, key) -> dict:
        outs = self.outputs()
        for o in outs:
            if o.get("key") == key:
                return o
        raise MeasureError(f"Unbekannter Ausgang „{key}“ (möglich: {', '.join(o['key'] for o in outs)})")

    def mics(self) -> list[dict]:
        """Aufnahmegeräte aus /proc/asound (Karten mit pcm*c), das eingestellte immer dabei."""
        root = Path(os.environ.get("SOUNDPI_PROC_ASOUND", "/proc/asound"))
        found: list[dict] = []
        try:
            cards = (root / "cards").read_text(encoding="utf-8", errors="replace")
        except OSError:
            cards = ""
        names: dict[int, tuple[str, str]] = {}
        for line in cards.splitlines():
            m = re.match(r"\s*(\d+)\s+\[(\S+)\s*\]:\s*(.*)", line)
            if m:
                names[int(m.group(1))] = (m.group(2), m.group(3).split(" - ")[-1].strip())
        for index, (card_id, label) in sorted(names.items()):
            try:
                pcms = sorted(p for p in (root / f"card{index}").iterdir()
                              if re.fullmatch(r"pcm\d+c", p.name))
            except OSError:
                pcms = []
            for pcm in pcms:
                dev = int(pcm.name[3:-1])
                try:
                    info = (pcm / "info").read_text(encoding="utf-8", errors="replace")
                    pcm_name = next((ln.split(":", 1)[1].strip() for ln in info.splitlines()
                                     if ln.startswith("name:")), "")
                except OSError:
                    pcm_name = ""
                text = label if not pcm_name or pcm_name == label else f"{label} – {pcm_name}"
                found.append({"device": f"plughw:CARD={card_id},DEV={dev}", "label": text})
        current = str(self.cfg["mic_device"])
        if current and all(m["device"] != current for m in found):
            label = "Mikrofone des HAT (mic)" if current == "mic" else current
            found.insert(0, {"device": current, "label": label})
        return found

    # -- Einstellungen ------------------------------------------------------------------------

    def set_config(self, **kw) -> dict:
        new = dict(self.cfg)
        if "mic_device" in kw:
            dev = str(kw["mic_device"] or "").strip()
            if not dev or len(dev) > 80 or not re.fullmatch(r"[\w:=,.\-]+", dev):
                raise MeasureError("Ungültiges Aufnahmegerät")
            new["mic_device"] = dev
        if "mic_channel" in kw:
            new["mic_channel"] = int(_num(kw["mic_channel"], 0, 0, 31))
        if "mic_channels" in kw:
            new["mic_channels"] = int(_num(kw["mic_channels"], 2, 1, 32))
        if "mic_format" in kw:
            fmt = str(kw["mic_format"]).upper()
            if fmt not in FORMATS:
                raise MeasureError(f"Aufnahmeformat muss {' oder '.join(FORMATS)} sein")
            new["mic_format"] = fmt
        if "calibration" in kw:
            name = str(kw["calibration"] or "flat")
            if self.library.get(name) is None:
                raise MeasureError(f"Kalibrierung „{name}“ gibt es nicht")
            new["calibration"] = name
        if "level_db" in kw:
            new["level_db"] = _num(kw["level_db"], DEFAULTS["level_db"], *LEVEL_RANGE)
        if "play_device" in kw:
            dev = str(kw["play_device"] or "").strip()
            if not re.fullmatch(r"[\w:=,.\-]+", dev):
                raise MeasureError("Ungültiges Wiedergabegerät")
            new["play_device"] = dev
        if new["mic_channel"] >= new["mic_channels"]:
            raise MeasureError("Mikrofon-Kanal liegt außerhalb der Kanalzahl")
        self.cfg.update(new)
        try:
            write_json_atomic(self._settings_path, {k: self.cfg[k] for k in DEFAULTS})
        except OSError as exc:
            log.warning("Einmessen: Einstellungen nicht gespeichert: %s", exc)
        self.app.changed()
        return dict(self.cfg)

    # -- Messen -------------------------------------------------------------------------------

    def _require(self) -> None:
        if not self.available:
            raise MeasureError(self.problem or "Einmessen nicht verfügbar")
        car = getattr(self.app, "car", None)
        if car is not None and getattr(car, "driving", False):
            raise MeasureError("Während der Fahrt ist Einmessen gesperrt", status=403)
        if self.busy:
            raise MeasureError("Messung läuft")

    async def _begin(self, target: str, reference: str | None, corrected: bool) -> None:
        """Musik anhalten, Mess-Konfiguration in den Klangprozessor laden."""
        player = getattr(self.app, "player", None)
        pause = getattr(player, "pause", None)
        if callable(pause):
            try:
                result = pause()
                if inspect.isawaitable(result):
                    await result
            except Exception as exc:        # noqa: BLE001
                log.warning("Einmessen: Musik nicht pausiert: %s", exc)
        begin = getattr(getattr(self.app, "dsp", None), "measure_begin", None)
        if callable(begin):
            await begin(target, reference, bool(corrected), float(self.cfg["level_db"]))

    async def _end(self) -> None:
        end = getattr(getattr(self.app, "dsp", None), "measure_end", None)
        if callable(end):
            try:
                await end()
            except Exception as exc:        # noqa: BLE001
                log.error("Einmessen: Klangprozessor nicht zurückgeschaltet: %s", exc)

    def _plain(self, stereo, target: str, reference: str | None):
        """Ohne Klangprozessor: Kanäle so legen, dass der Sweep auf dem Ziel-Lautsprecher landet,
        und den Messpegel digital nachbilden (−10 dB = voll)."""
        gain = 10.0 ** (min(0.0, float(self.cfg["level_db"]) + 10.0) / 20.0)
        data = np.asarray(stereo, dtype=np.float64) * gain
        if target == "fl":
            data = data[:, ::-1]
        if reference == target:
            data[:, 0 if target == "fr" else 1] = 0.0
        return np.round(data).astype(np.int16)

    def _has_dsp_hooks(self) -> bool:
        dsp = getattr(self.app, "dsp", None)
        return dsp is not None and callable(getattr(dsp, "measure_begin", None))

    def _demo_box(self, key: str, reference: str, corrected: bool, position: int) -> dict:
        box = DEMO_BOXES.get(key) or (DEMO_BOXES["sub"] if key.startswith("s") else DEMO_BOXES["fr"])
        ref = DEMO_BOXES.get(reference, box)
        filters = list(box["filters"])
        delay, gain, invert = box["delay"], box["gain_db"], box["invert"]
        dsp = getattr(self.app, "dsp", None)
        settings = getattr(dsp, "settings", None) if dsp is not None else None
        if isinstance(settings, dict):
            out = next((o for o in self.outputs() if o.get("key") == key), None)
            idx = int(out["index"]) if out and "index" in out else -1
            side = out.get("side") if out else None
            delays = settings.get("delay_ms") or []
            gains = settings.get("gain_db") or []
            inverts = settings.get("invert") or []
            if 0 <= idx < len(delays):
                delay += float(delays[idx]) / 1000.0
            if 0 <= idx < len(gains):
                gain += float(gains[idx])
            if 0 <= idx < len(inverts) and inverts[idx]:
                invert = not invert
            if corrected:
                filters += [p for p in settings.get("peq") or []
                            if p.get("enabled", True) and p.get("channel", "both") in ("both", side)]
        return {"filters": filters, "delay": delay + 0.0002 * (position - 1), "ref_delay": ref["delay"],
                "invert": invert, "gain_db": gain + 0.3 * ((position % 3) - 1),
                "ref_gain_db": ref["gain_db"], "noise_db": -80.0, "lead": LEAD_S,
                "seed": position}

    async def _record_and_play(self, stereo, workdir: Path):
        """WAV schreiben, arecord starten, kurz später aplay; Aufnahme als float-Kanal zurück."""
        wav = workdir / "play.wav"
        raw = workdir / "rec.raw"
        sw.write_wav(wav, stereo, RATE)
        seconds = len(stereo) / RATE
        frames = int((seconds + LEAD_S + EXTRA_S) * RATE)
        arecord = os.environ.get("SOUNDPI_ARECORD", "arecord")
        aplay = os.environ.get("SOUNDPI_APLAY", "aplay")
        rec_cmd = [arecord, "-q", "-D", str(self.cfg["mic_device"]), "-f", str(self.cfg["mic_format"]),
                   "-c", str(int(self.cfg["mic_channels"])), "-r", str(RATE), "-t", "raw",
                   "-s", str(frames), str(raw)]
        play_cmd = [aplay, "-q", "-D", str(self.cfg["play_device"]), str(wav)]
        try:
            rec = await asyncio.create_subprocess_exec(*rec_cmd, stdout=asyncio.subprocess.DEVNULL,
                                                       stderr=asyncio.subprocess.PIPE)
        except OSError as exc:
            raise MeasureError(f"Aufnahmeprogramm {arecord} startet nicht: {exc}") from exc
        self._procs.append(rec)
        await asyncio.sleep(LEAD_S)
        if rec.returncode is not None:
            err = (await rec.stderr.read()).decode("utf-8", "replace").strip()
            raise MeasureError(f"Aufnahme auf „{self.cfg['mic_device']}“ fehlgeschlagen: {err[-200:]}")
        try:
            play = await asyncio.create_subprocess_exec(*play_cmd, stdout=asyncio.subprocess.DEVNULL,
                                                        stderr=asyncio.subprocess.PIPE)
        except OSError as exc:
            rec.kill()
            raise MeasureError(f"Wiedergabeprogramm {aplay} startet nicht: {exc}") from exc
        self._procs.append(play)
        timeout = seconds + LEAD_S + EXTRA_S + TIMEOUT_EXTRA_S
        try:
            (_, play_err), (_, rec_err) = await asyncio.wait_for(
                asyncio.gather(play.communicate(), rec.communicate()), timeout)
        except asyncio.TimeoutError:
            for p in (play, rec):
                if p.returncode is None:
                    p.kill()
            raise MeasureError("Wiedergabe oder Aufnahme hängt (Zeitüberschreitung)")
        finally:
            for p in (play, rec):
                if p in self._procs:
                    self._procs.remove(p)
        if play.returncode:
            raise MeasureError(f"Wiedergabe auf „{self.cfg['play_device']}“ fehlgeschlagen: "
                               f"{play_err.decode('utf-8', 'replace').strip()[-200:]}")
        if rec.returncode:
            raise MeasureError(f"Aufnahme auf „{self.cfg['mic_device']}“ fehlgeschlagen: "
                               f"{rec_err.decode('utf-8', 'replace').strip()[-200:]}")
        try:
            data = sw.read_raw(raw, str(self.cfg["mic_format"]), int(self.cfg["mic_channels"]),
                                  int(self.cfg["mic_channel"]))
        except (OSError, ValueError) as exc:
            raise MeasureError(f"Aufnahme nicht lesbar: {exc}") from exc
        if len(data) < frames // 2:
            raise MeasureError("Aufnahme ist zu kurz – liefert das Mikrofon Daten?")
        return data

    async def _capture(self, stereo, target: str, reference: str, corrected: bool, position: int):
        """Aufnahme einer Wiedergabe – echt (Prozesse) oder nachgebildet (Demo)."""
        if getattr(self.app, "demo", False):
            if self.demo_pause:
                await asyncio.sleep(self.demo_pause)
            box = self._demo_box(target, reference, corrected, position)
            return sw.simulate(stereo, RATE, **box)
        if not self._has_dsp_hooks():
            stereo = self._plain(stereo, target, reference)
        with tempfile.TemporaryDirectory(prefix="soundpi-measure-") as tmp:
            return await self._record_and_play(stereo, Path(tmp))

    def _sweep_args(self, sweep_cfg) -> dict:
        args = {"f0": 20.0, "f1": 20000.0, "seconds": 3.0}
        if isinstance(sweep_cfg, dict):
            for key, (lo, hi) in SWEEP_LIMITS.items():
                if key in sweep_cfg:
                    args[key] = _num(sweep_cfg[key], args[key], lo, hi)
        if args["f1"] <= args["f0"] * 2:
            raise MeasureError("Sweep: Endfrequenz muss mindestens eine Oktave über der Startfrequenz liegen")
        return args

    async def run(self, output: str, reference: str | None = None, position: int = 1,
                  name: str = "", corrected: bool = False, sweep: dict | None = None) -> dict:
        """Eine Messung: Sweep über `output`, Zeitreferenz über `reference` (Standard: erster Ausgang)."""
        self._require()
        target = self._output(output)["key"]
        outs = self.outputs()
        reference = self._output(reference)["key"] if reference else outs[0]["key"]
        position = int(_num(position, 1, 1, 99))
        args = self._sweep_args(sweep)
        cal = self.library.get(self.cfg["calibration"])
        self.busy, self.error = True, ""
        try:
            self._set_step("prepare")
            await self._begin(target, reference, corrected)
            signal = sw.make_signal(**args)
            self._set_step("play")
            rec = await self._capture(signal.stereo, target, reference, bool(corrected), position)
            self._set_step("analyze")
            try:
                res = sw.analyze(rec, signal, cal=cal)
            except ValueError as exc:
                raise MeasureError(f"Auswertung fehlgeschlagen: {exc}") from exc
            hint = ""
            if not res["ref_ok"]:
                hint = "Zeitreferenz nicht gehört – Laufzeit unbrauchbar. Spielt der Referenz-Lautsprecher?"
            elif res["clipped"]:
                hint = "Aufnahme übersteuert – Mikrofon-Verstärkung oder Messpegel senken."
            elif res["snr_db"] < SNR_WEAK_DB:
                hint = "Störabstand gering – leiser im Raum oder Messpegel anheben."
            record = {
                "name": str(name or "").strip()[:60] or f"{target} Position {position}",
                "output": target,
                "reference": reference,
                "position": position,
                "mic": {"device": self.cfg["mic_device"], "channel": int(self.cfg["mic_channel"])},
                "cal": cal.name if cal else "flat",
                "cal_trust": cal.trust if cal else "none",
                "play_level_db": float(self.cfg["level_db"]),
                "corrected": bool(corrected),
                "sweep": args,
                "hint": hint,
                **res,
            }
            saved = self.store.save(record)
            self.last = store.head(saved)
            self._set_step("done")
            return saved
        except MeasureError as exc:
            self.error = str(exc)
            raise
        except Exception as exc:
            self.error = f"Messung fehlgeschlagen: {exc}"
            log.exception("Einmessen: Messung fehlgeschlagen")
            raise MeasureError(self.error) from exc
        finally:
            await self._end()
            self.busy = False
            self._set_step("" if self.error else self.step)

    async def check(self, output: str) -> dict:
        """Pegelprobe: 1 s Stille, 2 s rosa Rauschen über `output`."""
        self._require()
        target = self._output(output)["key"]
        self.busy, self.error = True, ""
        try:
            self._set_step("play")
            await self._begin(target, target, False)
            stereo = sw.make_check(RATE)
            rec = await self._capture(stereo, target, target, False, 1)
            self._set_step("analyze")
            try:
                res = sw.analyze_check(rec, RATE, lead=LEAD_S)
            except ValueError as exc:
                raise MeasureError(f"Auswertung fehlgeschlagen: {exc}") from exc
            res["output"] = target
            if res["clipped"]:
                res["ok"], res["hint"] = False, "Übersteuert – Mikrofon-Verstärkung zurücknehmen oder Messpegel senken."
            elif res["signal_db"] < -60.0:
                res["ok"], res["hint"] = False, "Kaum Signal – spielt der Lautsprecher? Mikrofon-Verstärkung oder Messpegel erhöhen."
            elif res["snr_db"] >= SNR_GOOD_DB:
                res["ok"], res["hint"] = True, "Gut – Störabstand reicht für die Messung."
            elif res["snr_db"] >= SNR_WEAK_DB:
                res["ok"], res["hint"] = True, "Brauchbar, aber knapp – leiser im Raum oder Messpegel etwas anheben."
            else:
                res["ok"], res["hint"] = False, "Zu laut im Raum oder zu leise gespielt – Störabstand zu gering."
            self._set_step("done")
            return res
        except MeasureError as exc:
            self.error = str(exc)
            raise
        except Exception as exc:
            self.error = f"Pegelprobe fehlgeschlagen: {exc}"
            log.exception("Einmessen: Pegelprobe fehlgeschlagen")
            raise MeasureError(self.error) from exc
        finally:
            await self._end()
            self.busy = False
            self._set_step("" if self.error else self.step)

    # -- Ablage -------------------------------------------------------------------------------

    def _get(self, mid) -> dict:
        m = self.store.get(mid)
        if m is None:
            raise MeasureError(f"Messung „{mid}“ gibt es nicht", status=404)
        return m

    def _many(self, ids) -> list[dict]:
        if isinstance(ids, str):
            ids = [ids]
        if not isinstance(ids, (list, tuple)) or not ids:
            raise MeasureError("Keine Messungen angegeben")
        return [self._get(i) for i in ids]

    def delete(self, mid) -> None:
        if not self.store.delete(mid):
            raise MeasureError(f"Messung „{mid}“ gibt es nicht", status=404)
        self.app.changed()

    def clear(self) -> int:
        n = self.store.clear()
        self.last = None
        self.app.changed()
        return n

    def average(self, ids, name: str = "") -> dict:
        items = self._many(ids)
        try:
            out = store.average(items, str(name or "").strip()[:60])
        except ValueError as exc:
            raise MeasureError(str(exc)) from exc
        saved = self.store.save(out)
        self.app.changed()
        return saved

    # -- Auto-EQ ------------------------------------------------------------------------------

    def fit(self, ids, target: str = "flat", f_lo=None, f_hi=None, max_filters=8,
            smoothing: str | None = None) -> dict:
        """Filtervorschlag; der gültige Bereich der Kalibrierung begrenzt f_lo/f_hi."""
        if not self.available:
            raise MeasureError(self.problem)
        items = self._many(ids)
        m = store.average(items) if len(items) > 1 else items[0]
        if target not in eqfit.TARGET_NAMES:
            raise MeasureError(f"Unbekannte Zielkurve „{target}“")
        if smoothing is not None and smoothing not in sw.SMOOTHING:
            raise MeasureError(f"Unbekannte Glättung „{smoothing}“")
        lo = _num(f_lo, 20.0, 10.0, 20000.0)
        hi = _num(f_hi, 20000.0, 10.0, 24000.0)
        cal = self.library.get(m.get("cal") or "")
        hint = ""
        if cal:
            if cal.f_min > 0:
                lo = max(lo, cal.f_min)
            if cal.f_max > 0:
                hi = min(hi, cal.f_max)
            if cal.trust == "none":
                hint = "Ohne Mikrofon-Korrektur: dem Vorschlag nur im Bass und bei breiten Korrekturen trauen."
            elif cal.trust == "generic":
                hint = f"Grobe Korrekturkurve ({cal.label or cal.name}): Vorschlag ist nur eine Näherung."
        if hi <= lo * 1.2:
            raise MeasureError("Kein nutzbarer Frequenzbereich (Kalibrierung oder Grenzen prüfen)")
        try:
            result = eqfit.fit(m["freqs"], m["mag_db"], target, lo, hi,
                               max_filters=int(_num(max_filters, 8, 0, 12)), smoothing=smoothing)
        except ValueError as exc:
            raise MeasureError(str(exc)) from exc
        result.update({"ids": [x["id"] for x in items], "output": m.get("output", ""),
                       "cal": cal.head() if cal else None, "hint": hint})
        return result

    def _channel(self, channel) -> str:
        channel = str(channel or "both")
        if channel in ("both", "left", "right"):
            return channel
        side = self._output(channel).get("side")
        if side not in ("left", "right"):
            raise MeasureError(f"Ausgang „{channel}“ hat keine Seite (links/rechts) – Kanal „both“ verwenden")
        return side

    def _dsp(self):
        dsp = getattr(self.app, "dsp", None)
        if dsp is None or not callable(getattr(dsp, "update", None)):
            raise MeasureError("Klangprozessor ist nicht eingeschaltet – Filter lassen sich nicht übernehmen")
        return dsp

    async def apply(self, filters, channel="both", replace: bool = True) -> dict:
        """Vorgeschlagene Filter als Korrektur-PEQs in den Klangprozessor schreiben."""
        from ..dsp import model

        dsp = self._dsp()
        channel = self._channel(channel)
        if not isinstance(filters, list):
            raise MeasureError("Filter müssen eine Liste sein")
        new = []
        for raw in filters:
            if not isinstance(raw, dict) or "freq" not in raw:
                raise MeasureError("Filter braucht mindestens „freq“")
            kind = str(raw.get("type", "Peaking"))
            if kind not in model.PEQ_TYPES:
                raise MeasureError(f"Filtertyp „{kind}“ nicht erlaubt")
            new.append({"enabled": True, "type": kind, "freq": float(raw["freq"]),
                        "gain": float(raw.get("gain", 0.0)), "q": float(raw.get("q", 1.0)),
                        "channel": channel})
        settings = getattr(dsp, "settings", {}) or {}
        current = [dict(p) for p in settings.get("peq", []) if isinstance(p, dict)]
        kept = [p for p in current if p.get("channel", "both") != channel] if replace else current
        peq = kept + new
        if len(peq) > model.MAX_PEQ:
            raise MeasureError(f"Höchstens {model.MAX_PEQ} Korrekturfilter – weniger Filter wählen "
                               f"oder vorhandene ersetzen ({len(kept)} bleiben, {len(new)} neu)")
        result = await dsp.update({"peq": peq})
        self.app.changed()
        return {"ok": True, "channel": channel, "count": len(new),
                "peq": (result or {}).get("peq", peq) if isinstance(result, dict) else peq}

    # -- Angleichen ---------------------------------------------------------------------------

    async def align(self, ids, apply: bool = False) -> dict:
        """Laufzeit, Pegel und Polung aus je einer Messung pro Ausgang angleichen."""
        items = self._many(ids)
        per: dict[str, dict] = {}
        for m in items:
            key = m.get("output") or ""
            if key and key not in per:          # erste Messung je Ausgang zählt (neueste zuerst gelistet)
                per[key] = m
        if len(per) < 2:
            raise MeasureError("Zum Angleichen Messungen von mindestens zwei Ausgängen wählen")
        delays = {k: m.get("delay_ms") for k, m in per.items()}
        if any(not isinstance(v, (int, float)) for v in delays.values()):
            raise MeasureError("Eine Messung hat keine Laufzeit (Zeitreferenz nicht gehört)")
        refs = {m.get("reference") for m in per.values()}
        latest = max(delays.values())
        quietest = min(float(m.get("level_db", 0.0)) for m in per.values())
        out = {
            "delay_ms": {k: round(min(MAX_ALIGN_DELAY_MS, max(0.0, latest - v)) / 0.05) * 0.05
                         for k, v in delays.items()},
            "gain_db": {k: round(max(MIN_ALIGN_GAIN_DB, quietest - float(m.get("level_db", 0.0))) / 0.5) * 0.5
                        for k, m in per.items()},
            "invert": {k: (m.get("polarity") == -1) for k, m in per.items()},
            "ids": {k: m["id"] for k, m in per.items()},
            "applied": False,
            "hint": "" if len(refs) == 1 else "Die Messungen haben verschiedene Referenz-Lautsprecher – Laufzeiten nicht vergleichbar.",
        }
        if len(refs) != 1 and apply:
            raise MeasureError(out["hint"])
        if apply:
            dsp = self._dsp()
            outs = {o["key"]: o for o in self.outputs()}
            settings = getattr(dsp, "settings", {}) or {}
            delay_list = list(settings.get("delay_ms") or [])
            gain_list = list(settings.get("gain_db") or [])
            invert_list = settings.get("invert")
            n = max(len(delay_list), len(gain_list), max((int(o.get("index", 0)) for o in outs.values()), default=-1) + 1)
            delay_list += [0.0] * (n - len(delay_list))
            gain_list += [0.0] * (n - len(gain_list))
            has_invert = isinstance(invert_list, list)
            invert_list = list(invert_list) + [False] * (n - len(invert_list)) if has_invert else None
            for key in per:
                o = outs.get(key)
                if o is None:
                    raise MeasureError(f"Ausgang „{key}“ gibt es im aktuellen Layout nicht")
                idx = int(o["index"])
                delay_list[idx] = out["delay_ms"][key]
                gain_list[idx] = out["gain_db"][key]
                if has_invert:
                    invert_list[idx] = out["invert"][key]
            patch = {"delay_ms": delay_list, "gain_db": gain_list}
            if has_invert:
                patch["invert"] = invert_list
            elif any(out["invert"].values()):
                out["hint"] = (out["hint"] + " " if out["hint"] else "") + \
                    "Verpolung lässt sich in diesem Layout nicht automatisch korrigieren – Kabel am Lautsprecher tauschen."
            await dsp.update(patch)
            out["applied"] = True
            self.app.changed()
        return out

    # -- Kalibrierungen -----------------------------------------------------------------------

    def add_calibration(self, name, text: str, label: str = "", trust: str | None = None) -> dict:
        try:
            cal = self.library.save(name, text, label, trust)
        except ValueError as exc:
            raise MeasureError(str(exc)) from exc
        self.app.changed()
        return cal.head()

    def delete_calibration(self, name) -> None:
        try:
            self.library.delete(name)
        except KeyError:
            raise MeasureError(f"Kalibrierung „{name}“ gibt es nicht", status=404) from None
        except ValueError as exc:
            raise MeasureError(str(exc)) from exc
        if self.cfg["calibration"] == name:
            self.set_config(calibration="flat")
        self.app.changed()

    def _uncorrected(self, m: dict) -> dict:
        """Gespeicherte Kurve ohne Mikrofon-Korrektur (die wurde beim Messen abgezogen)."""
        cal_name = m.get("cal") or "flat"
        cal = self.library.get(cal_name)
        if cal is None:
            raise MeasureError(f"Kalibrierung „{cal_name}“ der Messung {m['id']} gibt es nicht mehr")
        corr = cal.at(m["freqs"])
        return {**m, "mag_db": [round(v + c, 2) for v, c in zip(m["mag_db"], corr)]}

    def calibrate(self, reference_id, own_id, reference_cal=None, name="", label="") -> dict:
        """Eigenes Mikrofon aus einer Vergleichsmessung kalibrieren (siehe calibration.derive)."""
        if not self.available:
            raise MeasureError(self.problem)
        ref_m = self._get(reference_id)
        own_m = self._get(own_id)
        cal_name = reference_cal or ref_m.get("cal") or "flat"
        ref_cal = self.library.get(cal_name)
        if ref_cal is None:
            raise MeasureError(f"Kalibrierung „{cal_name}“ gibt es nicht")
        try:
            cal = calibration.derive(self._uncorrected(ref_m), self._uncorrected(own_m), ref_cal,
                                     name=calibration.clean_name(name), label=str(label or name).strip())
            cal = self.library.add(cal)
        except ValueError as exc:
            raise MeasureError(str(exc)) from exc
        self.app.changed()
        return cal.head()


__all__ = ["Measure", "MeasureError", "DEFAULTS", "PLAIN_OUTPUTS", "DEMO_BOXES"]
