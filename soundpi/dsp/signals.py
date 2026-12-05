"""Testsignale zum Einmessen: rosa Rauschen, Sinus, Sweep, Polaritätstest.

Die Signale entstehen in reinem Python als WAV (48 kHz, 16 Bit, stereo) unter
<data_dir>/testsignals/ und laufen als Schleife über `aplay -D music` – also durch den ganzen
Klangprozessor, so wie Musik. Nach 5 Minuten hört die Wiedergabe von selbst auf.

Pegel: `level_db` ist der Effektivwert (RMS) bezogen auf Vollaussteuerung 1.0 – ein Sinus mit
Spitze 0 dBFS hat hier -3 dB. Standard -20 dB, höchstens -6 dB. Rauschen hat hohe Spitzen; es
wird notfalls leiser gemacht, damit nichts abgeschnitten wird (der tatsächliche Pegel steht im
Ergebnis).
"""

from __future__ import annotations

import array
import asyncio
import io
import logging
import math
import os
import random
import shutil
import sys
import tempfile
import time
import wave
from pathlib import Path

from ..util import write_atomic

log = logging.getLogger(__name__)

RATE = 48000
SIGNALS = ("pink", "pink_left", "pink_right", "sine", "sweep", "polarity")
DEFAULT_LEVEL_DB = -20.0
MAX_LEVEL_DB = -6.0
MIN_LEVEL_DB = -60.0
AUTO_OFF_SECONDS = 300
PEAK_LIMIT = 0.89          # -1 dBFS: höher steuert kein Testsignal aus
MAX_FILES = 8              # ältere Dateien werden aufgeräumt
TMP_PREFIX = ".tmp-"       # halbfertige Dateien (werden erst fertig an ihren Platz geschoben)


def clamp_level(level_db) -> float:
    try:
        level = float(level_db)
    except (TypeError, ValueError, OverflowError):
        level = DEFAULT_LEVEL_DB
    if not math.isfinite(level):
        level = DEFAULT_LEVEL_DB
    return round(max(MIN_LEVEL_DB, min(MAX_LEVEL_DB, level)) * 2) / 2


def clamp_freq(freq) -> int:
    try:
        value = float(freq)
    except (TypeError, ValueError, OverflowError):
        value = 1000.0
    if not math.isfinite(value):
        value = 1000.0
    return int(round(max(20.0, min(20000.0, value))))


# ---------------------------------------------------------------------------------------------
# Erzeugen (Mono-Listen mit Werten -1 ... 1)
# ---------------------------------------------------------------------------------------------

def _rms(samples: list[float]) -> float:
    return math.sqrt(sum(x * x for x in samples) / len(samples)) if samples else 0.0


def _scale_to_rms(samples: list[float], level_db: float) -> tuple[list[float], float]:
    """Auf den gewünschten Effektivwert bringen; bei zu hohen Spitzen leiser. -> (Signal, Pegel)."""
    rms = _rms(samples)
    if rms <= 0:
        return samples, level_db
    factor = 10.0 ** (level_db / 20.0) / rms
    peak = max(abs(x) for x in samples) * factor
    if peak > PEAK_LIMIT:
        factor *= PEAK_LIMIT / peak
    return [x * factor for x in samples], round(20.0 * math.log10(rms * factor), 1)


def pink_noise(seconds: float = 8.0, seed: int = 1) -> list[float]:
    """Rosa Rauschen (-3 dB/Oktave) nach Paul Kellet, als nahtlose Schleife."""
    rng = random.Random(seed)
    n = int(RATE * seconds)
    fade = RATE // 10
    b0 = b1 = b2 = b3 = b4 = b5 = b6 = 0.0
    out = []
    gauss = rng.gauss
    for _ in range(n + fade):
        white = gauss(0.0, 1.0)
        b0 = 0.99886 * b0 + white * 0.0555179
        b1 = 0.99332 * b1 + white * 0.0750759
        b2 = 0.96900 * b2 + white * 0.1538520
        b3 = 0.86650 * b3 + white * 0.3104856
        b4 = 0.55000 * b4 + white * 0.5329522
        b5 = -0.7616 * b5 - white * 0.0168980
        out.append(b0 + b1 + b2 + b3 + b4 + b5 + b6 + white * 0.5362)
        b6 = white * 0.115926
    # Das überstehende Ende in den Anfang einblenden (gleiche Leistung), damit die Schleife
    # ohne Knacken umläuft.
    for i in range(fade):
        w = i / fade
        out[i] = out[i] * math.sqrt(w) + out[n + i] * math.sqrt(1.0 - w)
    return out[:n]


def sine(freq: int, seconds: float = 2.0) -> list[float]:
    """Sinus mit ganzzahliger Frequenz – bei ganzen Sekunden läuft die Schleife nahtlos."""
    step = 2.0 * math.pi * freq / RATE
    return [math.sin(step * i) for i in range(int(RATE * seconds))]


def sweep(seconds: float = 10.0, f0: float = 20.0, f1: float = 20000.0, pause: float = 1.0) -> list[float]:
    """Logarithmischer Sinus-Sweep f0 -> f1 mit weichen Flanken, danach eine Pause."""
    n = int(RATE * seconds)
    k = math.log(f1 / f0)
    scale = 2.0 * math.pi * f0 * seconds / k
    fade = RATE // 50
    out = []
    for i in range(n):
        env = min(1.0, i / fade, (n - 1 - i) / fade)
        out.append(env * math.sin(scale * (math.exp(k * i / n) - 1.0)))
    return out + [0.0] * int(RATE * pause)


def _burst(freq: float, seconds: float) -> list[float]:
    n = int(RATE * seconds)
    fade = RATE // 100
    step = 2.0 * math.pi * freq / RATE
    return [min(1.0, i / fade, (n - 1 - i) / fade) * math.sin(step * i) for i in range(n)]


def _pulses(count: int = 3, gap: float = 0.4, width_ms: float = 1.0) -> list[float]:
    """Positive Halbwellen-Impulse: ein Polaritätsprüfer (oder der Blick aufs Oszilloskop) zeigt,
    ob die Membran zuerst nach vorn geht."""
    width = int(RATE * width_ms / 1000.0)
    out: list[float] = []
    for _ in range(count):
        out += [math.sin(math.pi * i / width) for i in range(width)]
        out += [0.0] * int(RATE * gap)
    return out


def polarity_segment() -> tuple[list[float], list[float]]:
    """(Impulse, Ton) eines Abschnitts des Polaritätstests."""
    return _pulses(), _burst(200.0, 1.2) + [0.0] * (RATE // 2)


def render(signal: str, freq: int = 1000, level_db: float = DEFAULT_LEVEL_DB
           ) -> tuple[list[float], list[float], float]:
    """Signal erzeugen -> (links, rechts, tatsächlicher Pegel in dB RMS)."""
    if signal in ("pink", "pink_left", "pink_right"):
        mono, level = _scale_to_rms(pink_noise(), level_db)
        silent = [0.0] * len(mono)
        if signal == "pink_left":
            return mono, silent, level
        if signal == "pink_right":
            return silent, mono, level
        return mono, mono, level           # beide Kanäle gleich (korreliert)
    if signal == "sine":
        mono, level = _scale_to_rms(sine(freq), level_db)
        return mono, mono, level
    if signal == "sweep":
        tone = sweep()
        active = tone[:-RATE]              # Pegel gilt für den Sweep, nicht für die Pause
        factor = 10.0 ** (level_db / 20.0) / _rms(active)
        factor = min(factor, PEAK_LIMIT)
        mono = [x * factor for x in tone]
        return mono, mono, round(20.0 * math.log10(_rms(active) * factor), 1)
    if signal == "polarity":
        pulses, tone = polarity_segment()
        amp = min(PEAK_LIMIT, 10.0 ** (level_db / 20.0) * math.sqrt(2.0))
        pulse_amp = min(PEAK_LIMIT, amp * 3.0)
        seg = [x * pulse_amp for x in pulses] + [x * amp for x in tone]
        silent = [0.0] * len(seg)
        # erst links, dann rechts, dann beide
        return seg + silent + seg, silent + seg + seg, round(20.0 * math.log10(amp / math.sqrt(2.0)), 1)
    raise ValueError(f"Unbekanntes Testsignal '{signal}'")


def _write_bytes_atomic(path: Path, data: bytes) -> None:
    """Wie util.write_atomic, aber für Binärdaten: temporäre Datei im selben Ordner, auf die
    Karte zwingen (fsync), dann über das Ziel schieben – nie eine halbe Datei, auch wenn der
    Strom wegfällt."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=TMP_PREFIX, dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_wav(path: Path, left: list[float], right: list[float]) -> None:
    """Stereo-WAV schreiben (16 Bit), in einem Zug ersetzt."""
    data = array.array("h", bytes(4 * len(left)))
    data[0::2] = array.array("h", [int(round(max(-1.0, min(1.0, x)) * 32767)) for x in left])
    data[1::2] = array.array("h", [int(round(max(-1.0, min(1.0, x)) * 32767)) for x in right])
    if sys.byteorder == "big":
        data.byteswap()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(data.tobytes())
    _write_bytes_atomic(path, buf.getvalue())


def make_file(directory: Path, signal: str, freq: int = 1000, level_db: float = DEFAULT_LEVEL_DB
              ) -> tuple[Path, float]:
    """WAV-Datei für das Signal anlegen (oder die vorhandene nehmen) -> (Pfad, tatsächlicher Pegel)."""
    if signal not in SIGNALS:
        raise ValueError(f"Unbekanntes Testsignal '{signal}'")
    level_db = clamp_level(level_db)
    name = f"{signal}_{clamp_freq(freq)}hz" if signal == "sine" else signal
    path = Path(directory) / f"{name}_{level_db:+.1f}db.wav"
    note = path.with_suffix(".level")
    if path.is_file() and note.is_file():
        try:
            # Nur eine Datei mit Inhalt nehmen (44 Bytes = bloßer WAV-Kopf)
            if path.stat().st_size > 44:
                return path, float(note.read_text())
        except (OSError, ValueError):
            pass
    left, right, level = render(signal, clamp_freq(freq), level_db)
    write_wav(path, left, right)
    write_atomic(note, str(level))      # zuletzt: gibt es die Notiz, ist die WAV-Datei vollständig
    _cleanup(Path(directory), keep=path)
    return path, level


def _cleanup(directory: Path, keep: Path) -> None:
    for stale in directory.glob(TMP_PREFIX + "*"):     # Reste nach einem Stromausfall
        try:
            if time.time() - stale.stat().st_mtime > 60:
                stale.unlink()
        except OSError:
            pass
    files = sorted(directory.glob("*.wav"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[MAX_FILES:]:
        if old != keep:
            for p in (old, old.with_suffix(".level")):
                try:
                    p.unlink()
                except OSError:
                    pass


def read_frames(path: Path) -> bytes:
    with wave.open(str(path), "rb") as w:
        return w.readframes(w.getnframes())


# ---------------------------------------------------------------------------------------------
# Abspielen
# ---------------------------------------------------------------------------------------------

class TestSignals:
    """Spielt ein Testsignal als Schleife über das ALSA-Gerät `music`."""

    __test__ = False     # kein pytest-Testfall, auch wenn der Name so anfängt

    def __init__(self, cfg: dict, data_dir: str | Path, demo: bool = False, on_change=None):
        self.device = cfg["audio"]["music_device"]
        self.directory = Path(data_dir) / "testsignals"
        self.demo = demo
        self.on_change = on_change or (lambda: None)
        self.active: dict | None = None
        self._task: asyncio.Task | None = None
        self._proc: asyncio.subprocess.Process | None = None
        # Zählt jede Bedienung (Start und Stopp). Das Erzeugen einer Datei dauert auf dem Pi
        # Sekunden; kommt währenddessen eine neuere Bedienung, gilt die – nicht die alte.
        self._request = 0
        self._make_lock = asyncio.Lock()

    def status(self) -> dict | None:
        """None oder {"signal", "freq", "level_db", "remaining"}."""
        if not self.active:
            return None
        return {**{k: self.active[k] for k in ("signal", "freq", "level_db")},
                "remaining": max(0, int(self.active["until"] - time.monotonic()))}

    async def play(self, signal: str, freq=1000, level_db=DEFAULT_LEVEL_DB) -> dict | None:
        """Signal starten (ein laufendes wird ersetzt). Löst ValueError/RuntimeError aus.

        Liefert den Zustand danach. Wurde während des Erzeugens schon wieder ausgeschaltet oder
        ein anderes Signal gewählt, startet dieses hier nicht mehr (dann der Zustand der neueren
        Bedienung, also auch None).
        """
        if signal not in SIGNALS:
            raise ValueError(f"Unbekanntes Testsignal '{signal}'")
        await self.stop(notify=False)
        mine = self._request
        freq = clamp_freq(freq)
        try:
            async with self._make_lock:
                if mine == self._request:
                    # Das Erzeugen dauert auf dem Pi einige Sekunden: nicht im Ereignis-Loop rechnen
                    path, level = await asyncio.to_thread(make_file, self.directory, signal, freq, level_db)
        except OSError as exc:
            self.on_change()
            raise RuntimeError(f"Testsignal konnte nicht erzeugt werden: {exc}") from exc
        if mine != self._request:
            self.on_change()        # das vorher laufende Signal ist jedenfalls aus
            return self.status()
        if not self.demo and not shutil.which("aplay"):
            self.on_change()
            raise RuntimeError("aplay nicht gefunden – Testsignal kann nicht gespielt werden")
        self.active = {"signal": signal, "freq": freq, "level_db": level, "file": str(path),
                       "until": time.monotonic() + AUTO_OFF_SECONDS}
        self._task = asyncio.create_task(self._run(path))
        self.on_change()
        return self.status()

    async def stop(self, notify: bool = True) -> None:
        self._request += 1
        task, self._task = self._task, None
        was_active, self.active = self.active, None
        if task is not None:
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        if was_active and notify:
            self.on_change()

    async def _run(self, path: Path) -> None:
        try:
            if self.demo:
                await asyncio.sleep(AUTO_OFF_SECONDS)
            else:
                await asyncio.wait_for(self._feed(path), AUTO_OFF_SECONDS)
        except asyncio.TimeoutError:
            log.info("Testsignal nach %d s automatisch beendet", AUTO_OFF_SECONDS)
        except (OSError, RuntimeError) as exc:
            log.warning("Testsignal abgebrochen: %s", exc)
        except (wave.Error, EOFError) as exc:
            # Beschädigte Datei: wegwerfen, beim nächsten Mal entsteht sie neu
            log.warning("Testsignal-Datei %s ist unbrauchbar (%s) – wird neu erzeugt", path, exc)
            for broken in (path, path.with_suffix(".level")):
                try:
                    broken.unlink()
                except OSError:
                    pass
        finally:
            await self._kill()
            if self._task is asyncio.current_task():     # von selbst zu Ende, nicht durch stop()
                self._task = None
                self.active = None
                self.on_change()

    async def _feed(self, path: Path) -> None:
        """aplay liest die Daten von der Standardeingabe; so läuft die Schleife ohne Lücke."""
        frames = await asyncio.to_thread(read_frames, path)
        if not frames:
            raise EOFError("keine Audiodaten")      # sonst liefe die Schleife unten ohne Pause
        self._proc = await asyncio.create_subprocess_exec(
            "aplay", "-q", "-D", self.device, "-t", "raw", "-f", "S16_LE", "-r", str(RATE), "-c", "2", "-",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL)
        assert self._proc.stdin
        chunk = RATE // 5 * 4      # 0,2 s
        try:
            while True:
                for pos in range(0, len(frames), chunk):
                    self._proc.stdin.write(frames[pos:pos + chunk])
                    await self._proc.stdin.drain()
                if self._proc.returncode is not None:
                    raise RuntimeError(f"aplay beendet (Code {self._proc.returncode})")
        except (BrokenPipeError, ConnectionResetError) as exc:
            raise RuntimeError("aplay hat die Wiedergabe beendet") from exc

    async def _kill(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None or proc.returncode is not None:
            return
        try:
            proc.kill()
            await proc.wait()
        except ProcessLookupError:
            pass
