"""Bluetooth-Ausgang: Musik des Soundpi an einen Bluetooth-Lautsprecher oder Kopfhörer schicken.

Der Pi ist dabei die A2DP-*Quelle* (bluez-alsa läuft mit `-p a2dp-source`). ALSA-`dmix` kann
nicht direkt auf das `bluealsa`-PCM ausgeben, deshalb geht der Weg über die Loopback-Karte
(Kernel-Modul `snd-aloop`, vom Installer als Karte "Loopback" mit `pcm_substreams=3` geladen):

    alle Quellen -> dmix -> hw:Loopback,0,2  ==>  hw:Loopback,1,2 -> alsaloop -> bluealsa:DEV=…

Der Weiterleiter (`alsaloop`) wird nur gestartet, solange bluez-alsa das PCM des Geräts
(`/org/bluealsa/hciX/dev_…/a2dpsrc/sink`) anbietet. Ist der Lautsprecher weg, spielen die
Quellen unbeirrt weiter in den Loopback; sobald das PCM wieder da ist, läuft der Weiterleiter
wieder los. Zwei Betriebsarten, beim Start aus `app.dsp` und `multiroom.role` abgeleitet:

* "alsa" (kein CamillaDSP, Multiroom aus): die dmix-Senke in /etc/asound.conf heißt
  `soundpi_sink` und steht in einer eigenen Include-Datei (`audio.sink_conf`), die dieses Modul
  umschreibt (DAC-Karte <-> Loopback,0,2). Danach `app.restart_audio()`, damit die Dienste das
  Gerät neu öffnen. Die Lautstärke setzt der Mixer über `set_volume()` am bluez-alsa-PCM.
* "dsp" (CamillaDSP vorhanden): die asound.conf bleibt unangetastet, CamillaDSP spielt per
  `app.dsp.set_output_override(...)` auf hw:Loopback,0,2 statt auf den DAC. Lautstärke bleibt
  im DSP; das bluez-alsa-PCM wird einmal auf 100 % gestellt.
* sonst "unsupported" (Multiroom-Sendeweg belegt den Loopback bereits anders).

Die Wahl wird in <data_dir>/bt-output.json gemerkt und nach einem Neustart wieder aufgenommen.

Noch nie an echter Hardware gelaufen: Formatwahl des Loopback (S16_LE in "alsa", S32_LE in
"dsp" – muss zur dmix-Senke bzw. zur CamillaDSP-Ausgabe passen), Puffer-Parameter von alsaloop
(`bluetooth.loop_opts`), Verhalten beim Funkabriss und das Lautstärke-Wort von bluez-alsa.
"""

from __future__ import annotations

import asyncio
import logging
import os
import shlex
import time
from pathlib import Path

from aiohttp import web

from .appkeys import SOUNDPI
from .bluealsa import address_of
from .util import read_json, write_atomic, write_json_atomic

log = logging.getLogger(__name__)

BLUEZ = "org.bluez"
DEVICE_IFACE = "org.bluez.Device1"
AUDIO_SINK_UUID = "0000110b-0000-1000-8000-00805f9b34fb"    # Gegenstelle ist Lautsprecher/Kopfhörer
A2DP_SOURCE_UUID = "0000110a-0000-1000-8000-00805f9b34fb"   # Gegenstelle liefert Musik (Handy)
HFP_AG_UUID = "0000111f-0000-1000-8000-00805f9b34fb"        # Gegenstelle ist ein Telefon
TRANSPORT = "A2DP-source"
MODE = "sink"

LOOP_PLAYBACK = "hw:Loopback,0,2"    # hier spielen dmix bzw. CamillaDSP hinein
LOOP_CAPTURE = "hw:Loopback,1,2"     # hier liest alsaloop
SINK_FILE_DEFAULT = "/etc/soundpi/asound-sink.conf"
STATE_FILE = "bt-output.json"

PROBLEM_MULTIROOM = "Bluetooth-Ausgang nicht mit Multiroom-Sendeweg"
PROBLEM_DISABLED = "Bluetooth-Ausgang ist abgeschaltet"

DEMO_SPEAKER = "/demo/speaker"
DEMO_DEVICES = [
    {"path": DEMO_SPEAKER, "name": "JBL Flip", "address": "AA:BB:CC:00:11:22", "connected": False,
     "paired": True, "speaker": True, "phone": False},
    {"path": "/demo/dev", "name": "Pixel 8", "address": "11:22:33:44:55:66", "connected": True,
     "paired": True, "speaker": False, "phone": True},
]

SINK_HEADER = "# Von soundpi-core geschrieben (Bluetooth-Ausgang) – nicht von Hand ändern.\n"


class BtOutputError(ValueError):
    """Fehler, dessen Text dem Nutzer gezeigt werden kann (deutsch)."""


def sink_conf_text(card: str, bluetooth: bool, capture: str = "") -> str:
    """Inhalt der Include-Datei: dmix-Senke `soundpi_sink` und Aufnahmequelle `soundpi_capture`.

    capture: Karte für die Aufnahme ("" = wie card, "none" = keine Aufnahme -> Stille).
    """
    if bluetooth:
        body = 'pcm.soundpi_sink {\n    type hw\n    card "Loopback"\n    device 0\n    subdevice 2\n}\n'
    else:
        body = f'pcm.soundpi_sink {{\n    type hw\n    card "{card}"\n    device 0\n}}\n'
    cap = capture or card
    if cap == "none":
        body += 'pcm.soundpi_capture {\n    type null\n}\n'
    else:
        body += f'pcm.soundpi_capture {{\n    type hw\n    card "{cap}"\n    device 0\n}}\n'
    return SINK_HEADER + body


class BtOutput:
    """Ausgang auf einen Bluetooth-Lautsprecher: Gerät verbinden, Kette umschalten, Weiterleiter hüten."""

    connect_timeout = 20.0    # s, bis das bluez-alsa-PCM nach Connect() da sein muss
    resume_timeout = 30.0     # s nach dem Start auf das gemerkte Gerät warten (BlueZ-Autoconnect)
    restart_delay = 2.0       # s Pause, bevor ein abgestürzter Weiterleiter neu startet
    restart_gap = 5.0         # s Mindestabstand zwischen zwei Starts
    reconnect_every = 60.0    # s: aktives Gerät ohne PCM erneut anrufen
    poll_s = 1.0              # s zwischen zwei Prüfungen im Hüter
    stop_grace = 2.0          # s nach SIGTERM, bevor SIGKILL kommt

    def __init__(self, app, bluealsa):
        self.app = app
        self.bluealsa = bluealsa
        b = app.cfg.get("bluetooth", {}) or {}
        self.enabled = bool(b.get("output", True))
        self.loop_opts = str(b.get("loop_opts", "-t 200000"))
        self.loop_cmd = os.environ.get("SOUNDPI_ALSALOOP") or str(b.get("loop_cmd", "alsaloop"))
        self.loop_format = str(b.get("loop_format", "") or "")   # leer = nach Betriebsart
        audio = app.cfg.get("audio", {}) or {}
        self.card = str(audio.get("card", "wm8960soundcard"))
        self.capture = str(audio.get("capture_card", "") or "")
        self.sink_conf = Path(audio.get("sink_conf", SINK_FILE_DEFAULT))
        self._file = Path(app.cfg["general"]["data_dir"]) / STATE_FILE

        self.active_path: str | None = None    # BlueZ-Pfad des gewählten Geräts
        self.running = False                   # Weiterleiter läuft und PCM ist da
        self._chain_mode: str | None = None    # Betriebsart, in der die Kette umgeschaltet wurde
        self._proc: asyncio.subprocess.Process | None = None
        self._task: asyncio.Task | None = None          # Hüter
        self._resume_task: asyncio.Task | None = None
        self._lock = asyncio.Lock()
        self._wakeup = asyncio.Event()
        self._last_start = 0.0
        self._last_connect_try = 0.0
        self._volume: tuple[int, bool] | None = None    # zuletzt vom Mixer gemeldet

        # Änderungen bei bluez-alsa mitbekommen – den bestehenden Rückruf dabei nicht abhängen.
        # (Im Demo-Betrieb gibt der Core None herein – dann gibt es nichts zu beobachten.)
        if bluealsa is not None:
            previous = getattr(bluealsa, "on_change", None) or (lambda: None)

            def chained() -> None:
                previous()
                self._wakeup.set()

            bluealsa.on_change = chained

    def _available(self) -> bool:
        """bluez-alsa vorhanden und am D-Bus verbunden?"""
        return self.bluealsa is not None and bool(self.bluealsa.available)

    def _pcm(self, device: str) -> tuple[str, dict] | None:
        """Abspiel-PCM (A2DP-Quelle, Richtung sink) des Geräts bei bluez-alsa, falls vorhanden."""
        if self.bluealsa is None:
            return None
        return self.bluealsa.pcm_for(device, TRANSPORT, MODE)

    # -- Betriebsart -----------------------------------------------------------------

    @property
    def mode(self) -> str:
        if self.app.demo:
            return "alsa"
        if getattr(self.app, "dsp", None) is not None:
            return "dsp"
        role = str((self.app.cfg.get("multiroom") or {}).get("role", "off") or "off")
        return "alsa" if role == "off" else "unsupported"

    def _forward_format(self, mode: str) -> str:
        return self.loop_format or ("S32_LE" if mode == "dsp" else "S16_LE")

    # -- Lebenszyklus ----------------------------------------------------------------

    async def start(self) -> None:
        """Beim Start: Senken-Datei prüfen und ein gemerktes Gerät wieder aufnehmen."""
        if self.app.demo or not self.enabled or self.mode == "unsupported":
            return
        saved = read_json(self._file, None)
        address = saved.get("address") if isinstance(saved, dict) else None
        if self.mode == "alsa" and not address:
            self._ensure_sink_normal()
        if address:
            self._resume_task = asyncio.create_task(self._resume(str(address), saved.get("path")))

    async def stop(self) -> None:
        """Dienst endet: Weiterleiter beenden, Kette und gemerkte Wahl unangetastet lassen."""
        for t in (self._resume_task, self._task):
            if t:
                t.cancel()
        self._resume_task = self._task = None
        await self._stop_proc()
        self.running = False

    def _ensure_sink_normal(self) -> None:
        """Nach einem Absturz kann die Senke noch auf dem Loopback stehen – zurückdrehen."""
        try:
            if not self.sink_conf.exists():
                write_atomic(self.sink_conf, sink_conf_text(self.card, False, self.capture))
            elif "Loopback" in self.sink_conf.read_text(encoding="utf-8"):
                log.warning("Senke stand noch auf Bluetooth ohne gemerktes Gerät – zurück auf %s", self.card)
                write_atomic(self.sink_conf, sink_conf_text(self.card, False, self.capture))
                asyncio.create_task(self._restart_audio())
        except OSError as exc:
            log.warning("Senken-Datei %s: %s", self.sink_conf, exc)

    async def _resume(self, address: str, path_hint: str | None) -> None:
        """Gemerktes Gerät nach dem Neustart: bis zu ~30 s auf dessen PCM warten, dann aktivieren."""
        log.info("Bluetooth-Ausgang: warte auf gemerktes Gerät %s", address)
        deadline = time.monotonic() + self.resume_timeout
        path = None
        while time.monotonic() < deadline:
            path = self._path_for_address(address) or path
            if self._available() and self._pcm(address):
                break
            await self._sleep_or_wakeup(self.poll_s)
        path = path or self._path_for_address(address) or path_hint
        if not path:
            log.warning("Bluetooth-Ausgang: Gerät %s ist BlueZ nicht bekannt – Wahl bleibt gemerkt", address)
            return
        if not self._pcm(address):
            try:
                await self._connect_device(path)
            except BtOutputError as exc:
                log.info("Bluetooth-Ausgang: %s – warte weiter", exc)
        async with self._lock:
            if self.active_path:
                return
            try:
                await self._chain_enable()
            except Exception as exc:  # noqa: BLE001
                log.error("Bluetooth-Ausgang: Kette nicht umgeschaltet: %s", exc)
                return
            self.active_path = path
            self._ensure_supervisor()
        self.app.changed()

    # -- Geräte ---------------------------------------------------------------------

    def _bluez_objects(self) -> dict:
        bt = getattr(self.app, "bluetooth", None)
        return getattr(bt, "objects", None) or {}

    def _device(self, path: str) -> dict | None:
        return (self._bluez_objects().get(path) or {}).get(DEVICE_IFACE)

    def _path_for_address(self, address: str) -> str | None:
        want = address.upper()
        for path, ifaces in self._bluez_objects().items():
            dev = ifaces.get(DEVICE_IFACE)
            if dev is not None and self._address(path, dev) == want:
                return path
        return None

    @staticmethod
    def _address(path: str, dev: dict) -> str:
        return str(dev.get("Address") or address_of(path)).upper()

    def _entry(self, path: str, dev: dict) -> dict:
        uuids = {str(u).lower() for u in (dev.get("UUIDs") or [])}
        address = self._address(path, dev)
        return {"path": path, "name": str(dev.get("Alias") or dev.get("Name") or address),
                "address": address, "connected": bool(dev.get("Connected")),
                "paired": bool(dev.get("Paired")), "speaker": AUDIO_SINK_UUID in uuids,
                "phone": bool(uuids & {A2DP_SOURCE_UUID, HFP_AG_UUID})}

    def devices(self) -> list[dict]:
        """Gekoppelte oder verbundene BlueZ-Geräte, Lautsprecher zuerst."""
        if self.app.demo:
            return [dict(d, connected=d["connected"] or d["path"] == self.active_path) for d in DEMO_DEVICES]
        out = []
        for path, ifaces in self._bluez_objects().items():
            dev = ifaces.get(DEVICE_IFACE)
            if dev and (dev.get("Paired") or dev.get("Connected")):
                out.append(self._entry(path, dev))
        out.sort(key=lambda d: (not d["speaker"], d["name"].lower()))
        return out

    def _device_info(self) -> dict | None:
        if not self.active_path:
            return None
        entry = next((d for d in self.devices() if d["path"] == self.active_path), None)
        if entry is None:
            return {"name": address_of(self.active_path), "address": address_of(self.active_path),
                    "path": self.active_path}
        return {"name": entry["name"], "address": entry["address"], "path": entry["path"]}

    # -- Zustand ----------------------------------------------------------------------

    def snapshot(self) -> dict:
        if self.app.demo:
            return {"available": True, "problem": "", "mode": "alsa", "active": bool(self.active_path),
                    "device": self._device_info(), "running": bool(self.active_path),
                    "devices": self.devices()}
        mode = self.mode
        available = self.enabled and mode != "unsupported" and bool(self._available())
        if not self.enabled:
            problem = PROBLEM_DISABLED
        elif mode == "unsupported":
            problem = PROBLEM_MULTIROOM
        elif self.bluealsa is None:
            problem = "bluez-alsa nicht eingerichtet"
        elif not self._available():
            problem = f"bluez-alsa: {getattr(self.bluealsa, 'problem', '') or 'nicht verbunden'}"
        else:
            problem = ""
        return {"available": available, "problem": problem, "mode": mode,
                "active": bool(self.active_path), "device": self._device_info(),
                "running": bool(self.active_path) and self.running, "devices": self.devices()}

    # -- Aktionen ---------------------------------------------------------------------

    async def select(self, path: str) -> None:
        """Gerät verbinden, Kette umschalten, Weiterleiter starten und die Wahl merken."""
        if self.app.demo:
            entry = next((d for d in DEMO_DEVICES if d["path"] == path), None)
            if entry is None:
                raise BtOutputError("Unbekanntes Bluetooth-Gerät")
            if not entry["speaker"]:
                raise BtOutputError(f"{entry['name']} ist ein Handy, kein Lautsprecher")
            self.active_path = path
            self.app.changed()
            return
        if not self.enabled:
            raise BtOutputError(PROBLEM_DISABLED)
        mode = self.mode
        if mode == "unsupported":
            raise BtOutputError(PROBLEM_MULTIROOM)
        if not self._available():
            raise BtOutputError("bluez-alsa läuft nicht – Bluetooth-Ausgang nicht möglich")
        dev = self._device(path)
        if dev is None:
            raise BtOutputError("Unbekanntes Bluetooth-Gerät")
        entry = self._entry(path, dev)
        if entry["phone"] and not entry["speaker"]:
            raise BtOutputError(f"{entry['name']} ist ein Handy, kein Lautsprecher")

        async with self._lock:
            if self.active_path == path:
                self._ensure_supervisor()
                self.app.changed()
                return
            if self.active_path:
                await self._deactivate()
            if not self._pcm(path):
                await self._connect_device(path)
                if not await self._wait_pcm(path, self.connect_timeout):
                    raise BtOutputError(f"{entry['name']} verbunden, aber bluez-alsa bietet kein "
                                        f"Abspiel-PCM an (läuft bluealsa mit -p a2dp-source?)")
            try:
                await self._chain_enable()
            except BtOutputError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise BtOutputError(f"Audio-Kette nicht umgeschaltet: {exc}") from exc
            self.active_path = path
            self._persist(entry["address"], path)
            self._ensure_supervisor()
            log.info("Bluetooth-Ausgang: %s (%s) gewählt, Betriebsart %s", entry["name"], entry["address"], mode)
        self.app.changed()

    async def off(self) -> None:
        """Zurück auf den eingebauten Ausgang."""
        if self.app.demo:
            self.active_path = None
            self.app.changed()
            return
        async with self._lock:
            await self._deactivate()
        self.app.changed()

    async def set_volume(self, percent: int, muted: bool = False) -> None:
        """Lautstärke des Mixers an das bluez-alsa-PCM des aktiven Geräts weitergeben."""
        self._volume = (int(percent), bool(muted))
        if self.app.demo or not self.active_path:
            return
        pcm = self._pcm(self.active_path)
        if not pcm:
            return
        try:
            await self.bluealsa.set_volume(pcm[0], int(percent), bool(muted))
        except Exception as exc:  # noqa: BLE001
            log.warning("Bluetooth-Lautstärke: %s", exc)

    # -- Verbinden --------------------------------------------------------------------

    async def _connect_device(self, path: str) -> None:
        """Lautsprecher anrufen: Connect(), zur Not ConnectProfile(Audio Sink)."""
        bt = getattr(self.app, "bluetooth", None)
        if bt is None or not hasattr(bt, "_call") or (hasattr(bt, "bus") and bt.bus is None):
            raise BtOutputError("Bluetooth nicht verfügbar")
        dev = self._device(path) or {}
        name = str(dev.get("Alias") or dev.get("Name") or address_of(path))
        self._last_connect_try = time.monotonic()
        attempts = []
        if not dev.get("Connected"):
            attempts.append(("Connect", "", []))
        attempts.append(("ConnectProfile", "s", [AUDIO_SINK_UUID]))
        last: Exception | None = None
        for member, sig, body in attempts:
            try:
                await asyncio.wait_for(bt._call(BLUEZ, path, DEVICE_IFACE, member, sig, body),
                                       self.connect_timeout)
                return
            except asyncio.TimeoutError:
                last = TimeoutError("Zeitüberschreitung")
            except Exception as exc:  # noqa: BLE001
                last = exc
            log.info("Bluetooth-Ausgang %s %s: %s", name, member, last)
        raise BtOutputError(f"{name} nicht erreichbar ({last})")

    async def _wait_pcm(self, path: str, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while not self._pcm(path):
            left = deadline - time.monotonic()
            if left <= 0:
                return False
            await self._sleep_or_wakeup(min(left, self.poll_s))
        return True

    async def _sleep_or_wakeup(self, seconds: float) -> None:
        """Schlafen, aber bei einer Änderung von bluez-alsa oder einem Prozessende früher aufwachen."""
        try:
            await asyncio.wait_for(self._wakeup.wait(), seconds)
        except asyncio.TimeoutError:
            pass
        self._wakeup.clear()

    # -- Kette ------------------------------------------------------------------------

    async def _restart_audio(self) -> None:
        restart = getattr(self.app, "restart_audio", None)
        if restart is None:
            log.warning("app.restart_audio fehlt – Dienste öffnen das Gerät erst nach Neustart neu")
            return
        await restart()

    async def _chain_enable(self) -> None:
        mode = self.mode
        if mode == "dsp":
            await self.app.dsp.set_output_override({"device": LOOP_PLAYBACK, "format": "S32_LE", "channels": 2})
        else:
            try:
                write_atomic(self.sink_conf, sink_conf_text(self.card, True, self.capture))
            except OSError as exc:
                raise BtOutputError(f"Senken-Datei {self.sink_conf} nicht beschreibbar: {exc}") from exc
            await self._restart_audio()
        self._chain_mode = mode

    async def _chain_restore(self) -> None:
        mode, self._chain_mode = self._chain_mode, None
        if mode == "dsp":
            await self.app.dsp.set_output_override(None)
        elif mode == "alsa":
            write_atomic(self.sink_conf, sink_conf_text(self.card, False, self.capture))
            await self._restart_audio()

    async def _deactivate(self) -> None:
        """Hüter und Weiterleiter beenden, Kette zurück, Wahl vergessen (unter dem Lock)."""
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            self._task = None
        await self._stop_proc()
        self.running = False
        self.active_path = None
        try:
            await self._chain_restore()
        except Exception as exc:  # noqa: BLE001
            log.error("Bluetooth-Ausgang: Kette nicht zurückgeschaltet: %s", exc)
        try:
            self._file.unlink()
        except FileNotFoundError:
            pass
        except OSError as exc:
            log.warning("Bluetooth-Ausgang: %s nicht gelöscht: %s", self._file, exc)
        log.info("Bluetooth-Ausgang aus")

    def _persist(self, address: str, path: str) -> None:
        try:
            write_json_atomic(self._file, {"address": address, "path": path})
        except OSError as exc:
            log.warning("Bluetooth-Ausgang: Wahl nicht gemerkt: %s", exc)

    # -- Weiterleiter -----------------------------------------------------------------

    def forward_argv(self, address: str) -> list[str]:
        """Aufruf von alsaloop: Loopback-Aufnahme -> bluealsa-PCM des Geräts (Plug-Typ, rechnet um)."""
        fmt = self._forward_format(self._chain_mode or self.mode)
        return [self.loop_cmd, "-C", LOOP_CAPTURE, "-P", f"bluealsa:DEV={address},PROFILE=a2dp",
                "-c", "2", "-r", "48000", "-f", fmt, *shlex.split(self.loop_opts)]

    def _ensure_supervisor(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._supervise())

    async def _supervise(self) -> None:
        """Weiterleiter hüten: starten, sobald das PCM da ist; neu starten nach Absturz;
        anhalten, wenn das PCM verschwindet; das Gerät gelegentlich erneut anrufen."""
        try:
            while self.active_path:
                path = self.active_path
                pcm = self._pcm(path) if self._available() else None
                alive = self._proc is not None and self._proc.returncode is None
                if pcm is None:
                    if alive or self.running:
                        log.info("Bluetooth-Ausgang: PCM weg – Weiterleiter angehalten")
                        await self._stop_proc()
                        self.running = False
                        self.app.changed()
                    if time.monotonic() - self._last_connect_try >= self.reconnect_every:
                        try:
                            await self._connect_device(path)
                        except BtOutputError as exc:
                            log.debug("Bluetooth-Ausgang: %s", exc)
                elif not alive:
                    if self._proc is not None:   # war gestartet und ist gestorben
                        self._proc = None
                        if self.running:
                            self.running = False
                            self.app.changed()
                        await asyncio.sleep(self.restart_delay)
                    wait = self._last_start + self.restart_gap - time.monotonic()
                    if wait > 0:
                        await asyncio.sleep(wait)
                    if self.active_path != path or not self._pcm(path):
                        continue
                    await self._start_proc(pcm[0], address_of(str(pcm[1].get("Device", path))))
                elif not self.running:
                    self.running = True
                    self.app.changed()
                await self._sleep_or_wakeup(self.poll_s)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.error("Bluetooth-Ausgang: Hüter beendet: %s", exc)
            self.running = False
            self.app.changed()

    async def _start_proc(self, pcm_path: str, address: str) -> None:
        argv = self.forward_argv(address)
        self._last_start = time.monotonic()
        try:
            self._proc = await asyncio.create_subprocess_exec(
                *argv, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE)
        except OSError as exc:
            log.error("Bluetooth-Ausgang: %s nicht gestartet: %s", argv[0], exc)
            self._proc = None
            self.running = False
            return
        log.info("Bluetooth-Ausgang: Weiterleiter gestartet (%s)", " ".join(argv))
        asyncio.create_task(self._watch_exit(self._proc))
        self.running = True
        await self._apply_volume(pcm_path)
        self.app.changed()

    async def _apply_volume(self, pcm_path: str) -> None:
        """Beim Start des Weiterleiters: DSP-Betrieb 100 %, sonst die Mixer-Lautstärke."""
        if self._chain_mode == "dsp":
            percent, muted = 100, False
        elif self._volume is not None:
            percent, muted = self._volume
        else:
            mixer = getattr(self.app, "mixer", None)
            percent = int(getattr(mixer, "volume", 100) or 0) if mixer is not None else 100
            muted = bool(getattr(mixer, "muted", False)) if mixer is not None else False
        try:
            await self.bluealsa.set_volume(pcm_path, percent, muted)
        except Exception as exc:  # noqa: BLE001
            log.warning("Bluetooth-Lautstärke nicht gesetzt: %s", exc)

    async def _watch_exit(self, proc: asyncio.subprocess.Process) -> None:
        """stderr mitlesen (sonst blockiert alsaloop an der vollen Pipe) und das Ende melden."""
        tail: list[str] = []
        try:
            if proc.stderr is not None:
                while True:
                    line = await proc.stderr.readline()
                    if not line:
                        break
                    tail = (tail + [line.decode(errors="replace").rstrip()])[-5:]
            await proc.wait()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.debug("Weiterleiter-Protokoll: %s", exc)
        if proc is self._proc and self.active_path:
            log.warning("Bluetooth-Ausgang: Weiterleiter beendet (Code %s)%s", proc.returncode,
                        (": " + " | ".join(tail)) if tail else "")
        self._wakeup.set()

    async def _stop_proc(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None or proc.returncode is not None:
            return
        try:
            proc.terminate()
            await asyncio.wait_for(proc.wait(), self.stop_grace)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
        except ProcessLookupError:
            pass


# -- HTTP ------------------------------------------------------------------------------

btout_routes = web.RouteTableDef()


def _btout(request: web.Request) -> BtOutput:
    return request.app[SOUNDPI].btout


@btout_routes.get("/api/bluetooth/output")
async def api_btout_get(request: web.Request) -> web.Response:
    return web.json_response(_btout(request).snapshot())


@btout_routes.post("/api/bluetooth/output")
async def api_btout_post(request: web.Request) -> web.Response:
    """{"path": "<BlueZ-Pfad>"} wählt ein Gerät, {"path": null} oder {"off": true} schaltet ab."""
    bt = _btout(request)
    try:
        data = await request.json()
    except Exception:  # noqa: BLE001
        data = {}
    if not isinstance(data, dict):
        data = {}
    try:
        if data.get("off") or ("path" in data and data["path"] is None):
            await bt.off()
        elif isinstance(data.get("path"), str) and data["path"]:
            await bt.select(data["path"])
        else:
            raise BtOutputError("Angabe 'path' fehlt")
    except BtOutputError as exc:
        return web.json_response({"ok": False, "message": str(exc)}, status=400)
    return web.json_response({"ok": True, **bt.snapshot()})
