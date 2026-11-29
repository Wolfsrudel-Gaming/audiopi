"""soundpi-voice: Mikrofon -> Weckwort -> Spracherkennung (Vosk) -> Befehl an soundpi-core.

Alles läuft offline auf dem Pi. Die Auswertung des Befehls und die Antwort übernimmt
soundpi-core (POST /api/voice/command), dieser Dienst ist nur "das Ohr".

Start: python -m soundpi.voice
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import threading
import time

import aiohttp

from . import config

log = logging.getLogger("soundpi.voice")

RATE = 16000
CHUNK_SAMPLES = 1280            # 80 ms – Blockgröße für openWakeWord
CHUNK_BYTES = CHUNK_SAMPLES * 2


class Microphone:
    """Liest 16-kHz-Mono-Audio über arecord (ALSA dsnoop 'mic') in eine asyncio-Queue."""

    def __init__(self, device: str, loop: asyncio.AbstractEventLoop):
        self.device = device
        self.loop = loop
        self.queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=200)
        self.muted = False
        self._proc: subprocess.Popen | None = None
        threading.Thread(target=self._run, name="mic", daemon=True).start()

    def _put(self, chunk: bytes) -> None:
        if self.queue.full():
            self.queue.get_nowait()
        self.queue.put_nowait(chunk)

    def _run(self) -> None:
        while True:
            if self.muted:
                time.sleep(0.3)
                continue
            cmd = ["arecord", "-q", "-D", self.device, "-f", "S16_LE", "-r", str(RATE),
                   "-c", "1", "-t", "raw"]
            try:
                self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            except FileNotFoundError:
                log.error("arecord fehlt (Paket alsa-utils)")
                time.sleep(30)
                continue
            log.info("Mikrofon aktiv (%s)", self.device)
            assert self._proc.stdout
            while not self.muted:
                chunk = self._proc.stdout.read(CHUNK_BYTES)
                if len(chunk) < CHUNK_BYTES:
                    break
                self.loop.call_soon_threadsafe(self._put, chunk)
            self._proc.terminate()
            err = self._proc.stderr.read().decode(errors="replace").strip() if self._proc.stderr else ""
            self._proc.wait()
            if not self.muted:
                log.warning("arecord beendet, Neustart in 3 s. %s", err)
                time.sleep(3)
            else:
                log.info("Mikrofon stummgeschaltet")

    def flush(self) -> None:
        while not self.queue.empty():
            self.queue.get_nowait()


class OwwWake:
    """openWakeWord – vortrainierte Modelle wie 'hey_jarvis', 'alexa', 'hey_mycroft'."""

    def __init__(self, model_name: str, threshold: float):
        import numpy as np
        from openwakeword.model import Model
        self.np = np
        self.threshold = threshold
        self.model = Model(wakeword_models=[model_name], inference_framework="onnx")
        log.info("Weckwort-Erkennung: openWakeWord '%s'", model_name)

    def detect(self, chunk: bytes) -> bool:
        scores = self.model.predict(self.np.frombuffer(chunk, dtype=self.np.int16))
        return max(scores.values(), default=0) >= self.threshold

    def reset(self) -> None:
        self.model.reset()


class VoskWake:
    """Ersatz-Weckwort über Vosk – keine Zusatzpakete, beliebiges deutsches Wort.

    Nutzt bewusst den vollen Erkenner: Mit eingeschränkter Grammatik würde Vosk fast jedes
    Geräusch auf das Weckwort abbilden ("Komm her, Peter" -> "computer").
    """

    def __init__(self, model, words: list[str]):
        from vosk import KaldiRecognizer
        self.words = [w.lower() for w in words]
        self.rec = KaldiRecognizer(model, RATE)
        log.info("Weckwort-Erkennung: Vosk %s", self.words)

    def detect(self, chunk: bytes) -> bool:
        if self.rec.AcceptWaveform(chunk):
            text = json.loads(self.rec.Result()).get("text", "")
        else:
            text = json.loads(self.rec.PartialResult()).get("partial", "")
        # auch Verschmelzungen wie "computerspiel" erkennen
        return any(tok.startswith(w) for tok in text.split() for w in self.words)

    def reset(self) -> None:
        self.rec.Reset()


class Voice:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.v = cfg["voice"]
        g = cfg["general"]
        host = "127.0.0.1" if g["http_host"] in ("0.0.0.0", "::") else g["http_host"]
        self.base = f"http://{host}:{g['http_port']}"
        self.ptt = asyncio.Event()
        self.mic: Microphone | None = None
        self.session: aiohttp.ClientSession | None = None

    async def post(self, path: str, data: dict, timeout: float = 60) -> dict:
        try:
            async with self.session.post(self.base + path, json=data, timeout=timeout) as r:
                return await r.json()
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as exc:
            log.warning("Core nicht erreichbar (%s): %s", path, exc)
            return {}

    async def watch_core(self) -> None:
        """WebSocket zum Core: Mikrofon-Stumm-Status und Push-to-Talk empfangen."""
        while True:
            try:
                async with self.session.ws_connect(self.base + "/ws?role=voice", heartbeat=20) as ws:
                    log.info("Mit soundpi-core verbunden")
                    async for msg in ws:
                        if msg.type != aiohttp.WSMsgType.TEXT:
                            continue
                        data = json.loads(msg.data)
                        if data.get("type") == "state" and self.mic:
                            # "listen" berücksichtigt Mikro-Stummschaltung und Kindermodus
                            listen = data.get("listen", not data.get("mic_muted"))
                            self.mic.muted = not listen
                        elif data.get("type") == "ptt":
                            self.ptt.set()
            except (aiohttp.ClientError, OSError) as exc:
                log.debug("WebSocket: %s", exc)
            await asyncio.sleep(2)

    def load_models(self):
        from vosk import Model, SetLogLevel
        SetLogLevel(-1)
        path = self.v["vosk_model"]
        if not os.path.isdir(path):
            raise FileNotFoundError(f"Vosk-Modell fehlt: {path}")
        log.info("Lade Spracherkennung …")
        model = Model(path)
        self._grammar = self.grammar()
        wake = None
        if self.v["wake_engine"] == "openwakeword":
            try:
                wake = OwwWake(self.v["wake_model"], float(self.v["wake_threshold"]))
            except Exception as exc:  # noqa: BLE001 - Fallback statt Absturz
                log.warning("openWakeWord nicht nutzbar (%s) – weiche auf Vosk aus", exc)
        if wake is None:
            wake = VoskWake(model, self.v["vosk_wake_words"])
        return model, wake

    def grammar(self) -> str:
        """Befehlswortschatz + Sendernamen für den eingeschränkten Zweit-Erkenner."""
        from .intents import GRAMMAR_WORDS, normalize
        words = set(GRAMMAR_WORDS)
        for st in self.cfg.get("radio", []):
            for name in [st["name"], *st.get("aliases", [])]:
                words.update(normalize(name).split())
        # Ziffern ("swr3") und ss-Schreibweisen kennt das Vosk-Modell nicht
        words = {w for w in words if w.isalpha() and w != "dreissig"}
        return json.dumps(sorted(words) + ["[unk]"], ensure_ascii=False)

    async def listen_command(self, model) -> tuple[str, str]:
        """Befehl aufnehmen. Gibt (freier Text, Text des Befehlswortschatz-Erkenners) zurück."""
        from vosk import KaldiRecognizer
        rec = KaldiRecognizer(model, RATE)
        alt = KaldiRecognizer(model, RATE, self._grammar)
        alt_text = ""
        timeout = float(self.v["command_timeout"])
        silence = float(self.v["silence_timeout"])
        start = time.monotonic()
        last_partial, changed_at, sent_at = "", start, 0.0
        while True:
            now = time.monotonic()
            if now - start > timeout:
                break
            if last_partial and now - changed_at > silence:
                break
            if not last_partial and now - start > 4.0:
                break  # nichts gesagt
            try:
                chunk = await asyncio.wait_for(self.mic.queue.get(), 0.5)
            except asyncio.TimeoutError:
                continue
            if alt.AcceptWaveform(chunk):
                alt_text = (alt_text + " " + json.loads(alt.Result()).get("text", "")).strip()
            if rec.AcceptWaveform(chunk):
                text = json.loads(rec.Result()).get("text", "")
                if text:
                    return text, self._alt_final(alt, alt_text)
            else:
                partial = json.loads(rec.PartialResult()).get("partial", "")
                if partial != last_partial:
                    last_partial, changed_at = partial, time.monotonic()
                    if time.monotonic() - sent_at > 0.25:
                        sent_at = time.monotonic()
                        asyncio.create_task(self.post("/api/voice/event",
                                                      {"state": "listening", "partial": partial}))
        text = json.loads(rec.FinalResult()).get("text", "") or last_partial
        return text, self._alt_final(alt, alt_text)

    @staticmethod
    def _alt_final(alt, alt_text: str) -> str:
        final = json.loads(alt.FinalResult()).get("text", "")
        return " ".join(w for w in f"{alt_text} {final}".split() if w != "[unk]")

    async def run(self) -> None:
        self.session = aiohttp.ClientSession()
        asyncio.create_task(self.watch_core())
        if not self.v.get("enabled", True):
            log.info("Sprachsteuerung in der Konfiguration deaktiviert")
            await asyncio.Event().wait()
        try:
            model, wake = await asyncio.to_thread(self.load_models)
        except (FileNotFoundError, ImportError) as exc:
            log.error("Sprachsteuerung nicht verfügbar: %s", exc)
            await asyncio.Event().wait()
        self.mic = Microphone(self.v["mic_device"], asyncio.get_running_loop())
        log.info("Bereit – warte auf Weckwort")
        while True:
            get = asyncio.create_task(self.mic.queue.get())
            ptt = asyncio.create_task(self.ptt.wait())
            done, _ = await asyncio.wait({get, ptt}, return_when=asyncio.FIRST_COMPLETED)
            triggered = ptt in done
            if not triggered:
                ptt.cancel()
                triggered = await asyncio.to_thread(wake.detect, get.result())
            else:
                get.cancel()
            if not triggered:
                continue
            self.ptt.clear()
            log.info("Weckwort erkannt")
            await self.post("/api/voice/event", {"state": "listening"})
            self.mic.flush()  # Signalton nicht mit erkennen
            text, alt = await self.listen_command(model)
            log.info("Erkannt: %r (Befehlswortschatz: %r)", text, alt)
            await self.post("/api/voice/command", {"text": text, "alt": alt})
            # Während der Antwort aufgenommenes Audio verwerfen (keine Selbst-Auslösung)
            self.mic.flush()
            wake.reset()


def main() -> None:
    logging.basicConfig(level=os.environ.get("SOUNDPI_LOGLEVEL", "INFO"),
                        format="%(levelname)s %(name)s: %(message)s")
    asyncio.run(Voice(config.load()).run())


if __name__ == "__main__":
    main()
