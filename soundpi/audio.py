"""Lautstärke (ALSA amixer), Sprachausgabe (Piper) und Signaltöne."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import shutil
import struct
import wave
from pathlib import Path

log = logging.getLogger(__name__)

_PERCENT_RE = re.compile(r"\[(\d+)%\]")


async def run(*cmd: str, stdin: bytes | None = None, timeout: float = 10) -> tuple[int, str]:
    """Befehl ausführen, (returncode, stdout) zurückgeben. Fehlt das Programm -> (127, "")."""
    if not shutil.which(cmd[0]):
        return 127, ""
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(stdin), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        return 124, ""
    return proc.returncode or 0, out.decode(errors="replace")


class Mixer:
    """Hardware-Lautstärke + Musik-Software-Regler (für Ducking)."""

    def __init__(self, cfg: dict):
        a = cfg["audio"]
        self.card = a["card"]
        self.master = a["master_control"]
        self.music = a["music_control"]
        self.max_volume = int(a["max_volume"])
        self.duck_percent = int(a["duck_percent"])
        self.volume = int(a["start_volume"])
        self.muted = False
        self._ducked = False
        self._available = shutil.which("amixer") is not None
        # Zusätzlicher Empfänger der Lautstärke (async (percent, muted)): der Bluetooth-Ausgang,
        # denn der Hardware-Regler des HAT wirkt dort nicht (btout.py setzt ihn, wenn aktiv)
        self.on_volume = None

    async def _get(self, control: str) -> int | None:
        code, out = await run("amixer", "-M", "-c", self.card, "sget", control)
        if code != 0:
            return None
        m = _PERCENT_RE.search(out)
        return int(m.group(1)) if m else None

    async def _set(self, control: str, percent: int) -> bool:
        code, out = await run("amixer", "-q", "-M", "-c", self.card, "sset", control, f"{percent}%")
        if code not in (0, 127):
            log.warning("amixer %s: %s", control, out.strip())
        return code == 0

    async def init(self) -> None:
        current = await self._get(self.master)
        if current is None:
            log.warning("Mixer '%s' auf Karte '%s' nicht gefunden – Lautstärke nur simuliert",
                        self.master, self.card)
            await self._set(self.master, self.volume)
        else:
            self.volume = current
        await self._set(self.music, 100)

    async def set_volume(self, percent: int) -> int:
        percent = max(0, min(self.max_volume, int(percent)))
        self.volume = percent
        self.muted = False
        await self._set(self.master, percent)
        await self._forward()
        return percent

    async def _forward(self) -> None:
        if self.on_volume is None:
            return
        try:
            await self.on_volume(self.volume, self.muted)
        except Exception as exc:  # noqa: BLE001 - der Bluetooth-Ausgang darf die Lautstärke nicht blockieren
            log.debug("Lautstärke nicht weitergereicht: %s", exc)

    async def change(self, delta: int) -> int:
        return await self.set_volume(self.volume + delta)

    async def set_muted(self, muted: bool) -> None:
        self.muted = muted
        await self._set(self.master, 0 if muted else self.volume)
        await self._forward()

    async def duck(self, on: bool) -> None:
        if on == self._ducked:
            return
        self._ducked = on
        await self._set(self.music, self.duck_percent if on else 100)


def _write_tone(path: Path, notes: list[tuple[float, float]], rate: int = 48000, gain: float = 0.35):
    """Kleine WAV-Datei aus (Frequenz, Dauer)-Paaren erzeugen, mit weichen Flanken."""
    frames = bytearray()
    for freq, dur in notes:
        n = int(rate * dur)
        fade = max(1, int(rate * 0.012))
        for i in range(n):
            env = min(1.0, i / fade, (n - i) / fade)
            v = 0.0 if freq <= 0 else math.sin(2 * math.pi * freq * i / rate)
            s = int(32767 * gain * env * v)
            frames += struct.pack("<hh", s, s)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))


class Speaker:
    """Sprachausgabe über Piper und Signaltöne – auf dem 'voice'-Gerät (nicht geduckt)."""

    def __init__(self, cfg: dict):
        v = cfg["voice"]
        self.device = cfg["audio"]["voice_device"]
        self.model = Path(v["piper_model"])
        self.piper = v["piper_bin"]
        self.sounds = Path(cfg["general"]["data_dir"]) / "sounds"
        self._lock = asyncio.Lock()
        self._rate = 22050
        self._alarm_task: asyncio.Task | None = None
        cfg_json = self.model.with_suffix(self.model.suffix + ".json")
        if cfg_json.is_file():
            try:
                self._rate = int(json.loads(cfg_json.read_text())["audio"]["sample_rate"])
            except (KeyError, ValueError, OSError):
                pass

    def prepare_sounds(self) -> None:
        try:
            self.sounds.mkdir(parents=True, exist_ok=True)
            specs = {
                "wake.wav": [(880, 0.07), (1320, 0.11)],
                "done.wav": [(1320, 0.06), (880, 0.09)],
                "error.wav": [(440, 0.12), (0, 0.04), (330, 0.18)],
                "alarm.wav": [(988, 0.15), (0, 0.08), (988, 0.15), (0, 0.08), (988, 0.15), (0, 0.4)],
                # Klingelton (Freisprechen): zwei kurze Doppeltöne, wird alle 3 s wiederholt
                "ring.wav": [(1046, 0.09), (0, 0.05), (1318, 0.09), (0, 0.18),
                             (1046, 0.09), (0, 0.05), (1318, 0.09), (0, 0.3)],
                "silence.wav": [(0, 0.2)],
            }
            for name, notes in specs.items():
                path = self.sounds / name
                if not path.exists():
                    _write_tone(path, notes)
        except OSError as exc:
            log.warning("Signaltöne konnten nicht erzeugt werden: %s", exc)

    @property
    def tts_available(self) -> bool:
        return self.model.is_file() and shutil.which(self.piper) is not None

    async def play_sound(self, name: str, device: str | None = None) -> None:
        path = self.sounds / name
        if path.exists():
            await run("aplay", "-q", "-D", device or self.device, str(path), timeout=15)

    async def say(self, text: str) -> None:
        if not text:
            return
        if not self.tts_available:
            log.info("TTS nicht verfügbar, Antwort: %s", text)
            return
        async with self._lock:
            piper = await asyncio.create_subprocess_exec(
                self.piper, "--model", str(self.model), "--output-raw",
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            aplay = await asyncio.create_subprocess_exec(
                "aplay", "-q", "-D", self.device, "-r", str(self._rate), "-f", "S16_LE",
                "-c", "1", "-t", "raw",
                stdin=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            )
            assert piper.stdin and piper.stdout and aplay.stdin
            piper.stdin.write(text.encode() + b"\n")
            await piper.stdin.drain()
            piper.stdin.close()
            try:
                while chunk := await piper.stdout.read(4096):
                    aplay.stdin.write(chunk)
                    await aplay.stdin.drain()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                aplay.stdin.close()
                await asyncio.gather(piper.wait(), aplay.wait(), return_exceptions=True)

    # -- Wecker/Timer-Alarm -------------------------------------------------

    @property
    def alarm_active(self) -> bool:
        return self._alarm_task is not None and not self._alarm_task.done()

    def start_alarm(self, repeats: int = 8) -> None:
        async def loop():
            for _ in range(repeats):
                await self.play_sound("alarm.wav")
        if not self.alarm_active:
            self._alarm_task = asyncio.create_task(loop())

    def stop_alarm(self) -> bool:
        if self.alarm_active:
            self._alarm_task.cancel()
            return True
        return False
