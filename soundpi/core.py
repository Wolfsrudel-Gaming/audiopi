"""soundpi-core: Web-Oberfläche, API, Player, Assistent.

Start: python -m soundpi.core   (Demo am PC: SOUNDPI_DEMO=1 python -m soundpi.core)
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import socket
import time
from collections import OrderedDict
from pathlib import Path

from aiohttp import ClientSession, WSMsgType, web

try:                     # QR-Code für die Music-Assistant-Adresse (Handy-Kamera); ohne segno nur Text
    import segno
except ImportError:      # pragma: no cover
    segno = None

from . import __version__, config
from .assistant import Assistant, Timers
from .audio import Mixer, Speaker, run
from .appkeys import SOUNDPI, UI_DIR
from .bluealsa import Bluealsa
from .btout import BtOutput, btout_routes
from .car.api import car_routes
from .car.controller import Car
from .dj import Dj
from .dj import routes as dj_routes
from .dsp.api import dsp_routes
from .dsp.manager import Dsp, DspMixer
from .handsfree import Handsfree, handsfree_routes
from .kids import Kids
from .kids import routes as kids_routes
from .multiroom import Multiroom, multiroom_routes
from .measure import Measure, measure_routes
from .net import Network, net_routes
from .player import Player
from .screen import Screen
from .screen import routes as screen_routes
from .sidecar import Sidecar
from .sidecar import routes as sidecar_routes
from .wishes import Wishes
from .wishes import routes as wishes_routes
from .party import Party
from .party import routes as party_routes
from .djstream import DjStream
from .djstream import routes as djstream_routes
from .compare import Compare
from .compare import routes as compare_routes
from .sources import AirplaySource, DemoSource, MpdSource, SpotifySource
from .sources.bluetooth import BluetoothSource
from .sources.music_assistant import MusicAssistantSource
from .usb import Usb, usb_routes
from .util import write_json_atomic

log = logging.getLogger("soundpi")

SERVICES = ["soundpi-core", "soundpi-camilladsp", "soundpi-car", "soundpi-voice", "mpd", "raspotify",
            "shairport-sync", "soundpi-music-assistant", "soundpi-squeezelite", "soundpi-tidal-connect",
            "bluealsa", "bluealsa-aplay", "snapserver", "snapclient"]
INSTALL_CONF = "/etc/soundpi/install.conf"
MODE_SCRIPT = "/opt/soundpi/scripts/mode.sh"
INSTALL_LOG = "/var/log/soundpi-install.log"
SERVICE_SCRIPT = "/opt/soundpi/scripts/service.sh"   # SSH an/aus, Terminal/Desktop/Oberfläche am Display
SERVICE_ACTIONS = ("ssh-on", "ssh-off", "terminal", "desktop", "kiosk", "screen-on", "screen-off")
MA_UNITS = ("soundpi-music-assistant", "soundpi-music-assistant-docker")   # nativ (uv) bzw. Docker
MA_NATIVE_BIN = "/opt/soundpi/ma/venv/bin/mass"
MA_INSTALL_LOG = "/var/log/soundpi-ma-install.log"   # schreibt scripts/ma-native.sh
# Bausteine, die sich am Display einzeln dazu- oder abschalten lassen (Schlüssel in install.conf -> API-Name)
MODULES = {"VOICE": "voice", "STREAMING": "streaming", "TIDAL": "tidal", "BT": "bluetooth", "DJ": "dj"}
SYSTEM_ACTIONS = {  # jede Liste: Dienste, die einzeln neu gestartet werden
    # Reihenfolge: erst der Klangprozessor (belegt den DAC), dann die Quellen
    "restart-audio": ["soundpi-camilladsp", "mpd", "raspotify", "shairport-sync", "soundpi-squeezelite",
                      "bluealsa-aplay"],
    "restart-streaming": ["soundpi-music-assistant", "soundpi-tidal-connect"],
    "restart-voice": ["soundpi-voice"],
    "reboot": None,
    "poweroff": None,
}


DEMO_BT = {"available": True, "status": "bereit", "name": "Soundpi", "pairing": False,
           "pairing_left": 0, "scanning": False, "scan_left": 0, "found": [], "pairing_with": None,
           "devices": [{"path": "/demo/dev", "name": "Pixel 8", "connected": True, "paired": True,
                        "kind": "phone", "address": "AA:BB:CC:DD:EE:FF"}]}


class Soundpi:
    def __init__(self, cfg: dict, demo: bool = False):
        self.cfg = cfg
        self.demo = demo
        self.data_dir = Path(cfg["general"]["data_dir"])
        self.profile = cfg["general"].get("profile", "home")
        # Demo: nachgestellte Installation (Vollpaket nachrüsten, Bausteine schalten) ohne Installer
        self.demo_install = {"full": False, "dsp": bool(cfg["dsp"].get("enabled")), "multiroom": "off",
                             "voice": True, "streaming": True, "tidal": False, "bluetooth": True, "dj": False}
        self._demo_switch_until = 0.0
        self.demo_ma = {"unit": "soundpi-music-assistant", "service": "active", "reachable": True, "log": []}
        self.demo_service = {"ssh": "off", "kiosk": True, "session": True, "user": "pi", "terminal": "lxterminal",
                             "screen": False}
        # Klangprozessor (CamillaDSP): Lautstärke läuft dann über dessen Main-Fader
        self.dsp: Dsp | None = None
        if cfg["dsp"].get("enabled"):
            try:
                self.dsp = Dsp(self)
            except Exception as exc:          # kaputte dsp.json o. Ä. darf den Core nicht verhindern
                log.error("Klangprozessor nicht nutzbar, Lautstärke läuft über ALSA: %s", exc)
        self.mixer = DspMixer(cfg, self.dsp) if self.dsp else Mixer(cfg)
        self.dj = Dj(self)   # DJ-Modus: Mixxx + USB-Controller (scripts/dj.sh)
        self.screen = Screen(self)   # Beamer-/Party-Bild (/screen)
        self.sidecar = Sidecar(self)  # BPM/Tonart/Lautheit aus <Titel>.soundpi.json (PC-Analyse)
        self.wishes = Wishes(self)    # Wunschbox für Gäste (/wish)
        self.party = Party(self)      # Party-Modus: Beamer + Auto-DJ + Wunschbox mit einem Schalter
        self.compare = Compare(self)  # Streaming-Liste gegen die Bibliothek abgleichen, Einkaufsliste
        self.djstream = DjStream(self)  # Mixxx-Übertragung (Icecast-kompatibel): Titel, Pegel, Laptop-Mix
        self.speaker = Speaker(cfg)
        if demo:
            self.sources = [DemoSource()]
        else:
            self.sources = [MpdSource(cfg), AirplaySource(cfg), SpotifySource(cfg)]
            if cfg["music_assistant"].get("enabled"):
                self.sources.append(MusicAssistantSource(cfg))
            if cfg["bluetooth"].get("enabled"):
                bt = BluetoothSource(cfg)
                bt.on_info_change = self.changed
                self.sources.append(bt)
        # bluez-alsa (D-Bus): gemeinsam für Freisprechen und Bluetooth-Ausgang; im Demo-Betrieb None
        bt_on = bool(cfg["bluetooth"].get("enabled"))
        self.bluealsa: Bluealsa | None = Bluealsa(self.changed) if bt_on and not demo else None
        self.handsfree: Handsfree | None = Handsfree(self, self.bluealsa) \
            if bt_on and cfg["handsfree"].get("enabled") else None
        self.btout: BtOutput | None = BtOutput(self, self.bluealsa) \
            if bt_on and cfg["bluetooth"].get("output") else None
        if self.btout and hasattr(self.mixer, "on_volume"):
            # Ohne Klangprozessor wirkt der HAT-Regler nicht auf den Bluetooth-Lautsprecher
            self.mixer.on_volume = self.btout.set_volume
        self.player = Player(self.sources, cfg["radio"], self.changed)
        self.timers = Timers(self)
        self.assistant = Assistant(self)
        self.kids = Kids(self)
        self.network = Network(self)
        self.usb = Usb(self)
        self.multiroom = Multiroom(self)
        # Einmessen (Sweep über den Klangprozessor, Aufnahme per arecord); ohne numpy: available=False
        self.measure = Measure(self)
        # Betrieb im Auto: Zündung, Fahrsperre, Lenkradtasten (GPIOs bedient der Dienst soundpi-car)
        self.car: Car | None = Car(self) if cfg["car"].get("enabled") else None
        self.last_station: dict | None = None
        self.mic_muted = False
        # Letzte "Benutzung": Musik lief, Display berührt oder Sprachbefehl (für Auto-Update)
        self.last_busy = 0.0
        self.voice = {"state": "idle", "partial": "", "text": "", "reply": "", "at": 0.0,
                      "online": False}
        self.clients: set[web.WebSocketResponse] = set()
        self.http: ClientSession | None = None
        self._dirty: asyncio.Handle | None = None
        self._covers: OrderedDict[str, tuple[bytes, str]] = OrderedDict()
        self._voice_lock = asyncio.Lock()

    # -- Lebenszyklus ------------------------------------------------------------

    async def startup(self, app: web.Application) -> None:
        self.http = ClientSession()
        self._load_state()
        self.kids.load()
        self.speaker.prepare_sounds()
        if self.dsp:
            await self.dsp.start()
        if not self.demo:
            # Einmal kurz über 'music' spielen, damit ALSA den Softvol-Regler anlegt
            await self.speaker.play_sound("silence.wav", self.cfg["audio"]["music_device"])
            await self.mixer.init()
            if self._saved.get("volume") is not None:
                await self.set_volume(self._saved["volume"])
        else:
            self.voice["online"] = True
        await self.player.start()
        if self.bluealsa:
            await self.bluealsa.start()
        if self.btout:
            await self.btout.start()
        if self.handsfree:
            await self.handsfree.start()
        await self.network.start()
        await self.usb.start()
        await self.multiroom.start()
        await self.measure.start()
        if self.car:
            await self.car.start()
        self._busy_task = asyncio.create_task(self._busy_watch())
        self.sidecar.start()
        await self.djstream.start()
        log.info("Soundpi %s bereit auf http://%s:%s", __version__,
                 self.cfg["general"]["http_host"], self.cfg["general"]["http_port"])

    async def cleanup(self, app: web.Application) -> None:
        self._save_state()
        await self.screen.close()
        await self.djstream.close()
        await self.sidecar.stop()
        if self.car:
            await self.car.stop()
        if self.handsfree:
            await self.handsfree.stop()
        if self.btout:
            await self.btout.stop()
        if self.bluealsa:
            await self.bluealsa.stop()
        await self.measure.stop()
        await self.multiroom.stop()
        await self.usb.stop()
        await self.network.stop()
        if self.dsp:
            await self.dsp.stop()
        for t in self.timers.items.values():
            t["task"].cancel()
        self.speaker.stop_alarm()
        if getattr(self, "_busy_task", None):
            self._busy_task.cancel()
        for ws in list(self.clients):
            await ws.close()
        if self.http:
            await self.http.close()

    def _load_state(self) -> None:
        self._saved = {}
        try:
            self._saved = json.loads((self.data_dir / "state.json").read_text())
        except (OSError, ValueError):
            pass
        self.mic_muted = bool(self._saved.get("mic_muted", False))
        name = self._saved.get("last_station")
        self.last_station = next((s for s in self.cfg["radio"] if s["name"] == name), None)

    def _save_state(self) -> None:
        try:
            write_json_atomic(self.data_dir / "state.json", {
                "volume": self.mixer.volume, "mic_muted": self.mic_muted,
                "last_station": self.last_station["name"] if self.last_station else None,
            })
        except OSError as exc:
            log.debug("Zustand nicht gespeichert: %s", exc)

    # -- Zustand an die Oberfläche --------------------------------------------------

    def now(self) -> dict:
        """Laufender Titel samt Sidecar-Feldern (bpm, camelot, key, lufs, beat_offset, analysed)."""
        n = self.player.snapshot()
        n.update(self.sidecar.for_now(n))
        return n

    def state(self) -> dict:
        return {
            "type": "state",
            "name": self.cfg["general"]["name"],
            "profile": self.profile,
            "dsp": self.dsp.snapshot() if self.dsp else None,
            "car": self.car.snapshot() if self.car else None,
            "network": self.network.snapshot(),
            "usb": self.usb.snapshot(),
            "multiroom": self.multiroom.snapshot(),
            "measure": self.measure.snapshot(),
            "now": self.now(),
            "volume": self.mixer.volume,
            "muted": self.mixer.muted,
            "mic_muted": self.mic_muted,
            # Sprachdienst soll zuhören? (Mikro an, kein Telefonat und – im Kindermodus – erlaubt)
            "listen": not self.mic_muted and self.kids.listening_allowed() and not self.in_call,
            "call": self.handsfree.snapshot() if self.handsfree else None,
            "bt_output": self.btout.snapshot() if self.btout else None,
            "dj": {**self.dj.snapshot(), "stream": self.djstream.brief()},
            "screen": self.screen.brief(),
            "autodj": self.sidecar.autodj_snapshot(),
            "wishes": self.wishes.brief(),
            "party": self.party.brief(),
            "kids": self.kids.snapshot(),
            "voice": self.voice,
            "timers": self.timers.snapshot(),
            "alarm": self.speaker.alarm_active,
            "station": self.last_station["name"] if self.last_station else None,
            "streaming": self.streaming_info(),
            "bluetooth": self.bluetooth.info() if self.bluetooth else (DEMO_BT if self.demo else None),
            "server_time": time.time(),
            "demo": self.demo,
            "ui": self.cfg["ui"],
        }

    @property
    def in_call(self) -> bool:
        return bool(self.handsfree and self.handsfree.in_call)

    async def restart_services(self, action: str) -> list[str]:
        """Dienste einer SYSTEM_ACTIONS-Liste neu starten (sudoers erlaubt genau diese). Fehler als Liste."""
        services = SYSTEM_ACTIONS.get(action) or []
        if self.demo:
            return []
        installed = await self.system_info()
        failed = []
        for svc in services:
            if installed["services"].get(svc) == "unbekannt":
                continue  # nicht installiert
            code, out = await run("sudo", "-n", "/usr/bin/systemctl", "restart", svc, timeout=60)
            if code != 0:
                failed.append(f"{svc}: {out.strip()[:80]}")
        return failed

    async def restart_audio(self) -> None:
        """Alle Audio-Dienste neu starten (nach Änderung von asound-sink.conf durch den Bluetooth-Ausgang)."""
        failed = await self.restart_services("restart-audio")
        if failed:
            log.warning("Audio-Dienste nicht alle neu gestartet: %s", "; ".join(failed))

    def install_info(self) -> dict:
        """Auswahl der Installation (/etc/soundpi/install.conf): Betriebsart, Vollpaket, Bausteine …

        "result" = Ergebnis des letzten Installer-Laufs (/var/lib/soundpi/install.json): Warnungen,
        Neustart nötig. "switchable" = Umschalten am Display möglich (scripts/mode.sh vorhanden).
        """
        info = {"profile": self.profile, "full": False, "dsp": bool(self.dsp), "multiroom": "off",
                "streaming": bool(self.cfg["music_assistant"].get("enabled")),
                "bluetooth": bool(self.cfg["bluetooth"].get("enabled")), "tidal": False,
                "voice": bool(self.cfg["voice"].get("enabled")), "dj": bool(self.cfg["dj"].get("enabled")),
                "switchable": self.demo,
                "modes": config.MODES, "modules": list(MODULES.values()), "result": None}
        if self.demo:
            info.update(self.demo_install)
            return info
        try:
            for line in Path(INSTALL_CONF).read_text().splitlines():
                if "=" not in line or line.startswith("#"):
                    continue
                key, value = line.split("=", 1)
                value = value.strip().strip('"')
                if key == "PROFILE":
                    info["profile"] = value or info["profile"]
                elif key == "FULL":
                    info["full"] = value == "1"
                elif key == "DSP":
                    info["dsp"] = value == "1"
                elif key == "MULTIROOM":
                    info["multiroom"] = value or "off"
                elif key in MODULES:
                    info[MODULES[key]] = value == "1"
            info["switchable"] = os.access(MODE_SCRIPT, os.X_OK)
        except OSError:
            pass
        try:
            result = json.loads((self.data_dir / "install.json").read_text())
            if isinstance(result, dict):
                info["result"] = {k: result.get(k) for k in ("finished", "ok", "reboot_needed", "warnings",
                                                             "profile", "full", "update")}
        except (OSError, ValueError):
            pass
        return info

    async def streaming_health(self) -> dict:
        """Läuft Music Assistant wirklich? Dienst-Zustand, Port (:8095) und letzte Journalzeilen fürs Display.

        "Verbindung abgelehnt" am Handy heißt fast immer: der Dienst läuft nicht (Installation ohne Docker
        fehlgeschlagen oder noch nicht fertig, erster Start dauert Minuten). Das hier zeigt es am Display,
        statt nur eine Adresse auszugeben.
        """
        ma = self.streaming
        mac = self.cfg["music_assistant"]
        url = mac["url"]
        health = {"enabled": bool(mac.get("enabled", True)),
                  "connected": bool(ma and ma.connected), "status": ma.status_text if ma else "nicht installiert",
                  "unit": None, "service": None, "installed": False, "reachable": False, "log": [],
                  "warnings": [], "url": url, "services": list(mac.get("services") or []),
                  "token": Path(mac["token_file"]).is_file(),
                  "setup_done": Path(mac["credentials_file"]).is_file(),
                  "installing": False, "install_progress": [], "providers": [], "qr": segno is not None}
        if self.demo:
            sw = await self.mode_switch_status()
            demo = {**health, **self.demo_ma, "installed": True, "token": True, "setup_done": True,
                    "installing": bool(sw and sw.get("running")), "install_progress": (sw or {}).get("log", [])}
            if demo["reachable"]:
                demo["connected"] = True
                demo["providers"] = [{"domain": "spotify", "name": "Spotify", "available": True},
                                     {"domain": "tidal", "name": "Tidal", "available": False}]
            return demo
        sw = await self.mode_switch_status()
        if sw and sw.get("running"):
            health["installing"] = True
            health["install_progress"] = sw.get("log", [])
        for unit in MA_UNITS:
            code, out = await run("systemctl", "show", unit, "-p", "LoadState,ActiveState,SubState,Result",
                                  timeout=5)
            props = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
            if code != 0 or props.get("LoadState") != "loaded":
                continue
            health["unit"] = unit
            health["service"] = props.get("ActiveState", "unknown")
            if props.get("SubState") and props["SubState"] not in ("running", "dead"):
                health["service"] += f" ({props['SubState']})"
            if props.get("Result") not in (None, "", "success"):
                health["service"] += f", {props['Result']}"
            break
        health["installed"] = os.access(MA_NATIVE_BIN, os.X_OK) or health["unit"] == MA_UNITS[1]
        try:
            async with ClientSession() as s, s.get(url, timeout=3) as r:
                health["reachable"] = r.status < 500
        except Exception:  # noqa: BLE001 - jede Verbindungsstörung = nicht erreichbar
            health["reachable"] = False
        if health["unit"]:
            code, out = await run("journalctl", "-u", health["unit"], "-n", "12", "--no-pager", "-o", "cat",
                                  timeout=8)
            lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
            if code == 0 and lines and not lines[0].startswith("-- No entries"):
                health["log"] = lines[-12:]
            elif code != 0 and out.strip():
                health["log"] = [out.strip().splitlines()[0][:160]]
        result = self.install_info().get("result") or {}
        health["warnings"] = [w for w in result.get("warnings", []) if "Music Assistant" in w or "ma-" in w]
        health["install_log"] = [] if health["reachable"] else self.install_log_tail(MA_INSTALL_LOG, 15, marker="--- ma-native.sh")
        health["docker"] = shutil.which("docker") is not None
        if ma and ma.connected and ma.client:
            # Welche Musikanbieter sind in MA schon eingerichtet? (Schritt „Konten verbinden“ am Display)
            try:
                provs = await asyncio.wait_for(ma.client.call("providers"), 4)
                health["providers"] = [
                    {"domain": p.get("domain"), "name": p.get("name") or p.get("domain"),
                     "available": bool(p.get("available", True))}
                    for p in provs or [] if isinstance(p, dict) and p.get("type") == "music"
                    and p.get("domain") in health["services"]]
            except Exception as exc:  # noqa: BLE001 - nur Anzeige
                log.debug("providers: %s", exc)
        return health

    async def service_status(self) -> dict:
        """Service-Zugriff (scripts/service.sh status): SSH, Oberfläche, Desktop-Sitzung, Benutzer."""
        info = {"available": False, "ssh": None, "kiosk": None, "session": None, "user": None, "terminal": None,
                "screen": None}
        if self.demo:
            return {**info, **self.demo_service, "available": True}
        if not os.access(SERVICE_SCRIPT, os.X_OK):
            return info
        code, out = await run("sudo", "-n", SERVICE_SCRIPT, "status", timeout=10)
        if code != 0:
            info["problem"] = out.strip()[:200]
            return info
        for line in out.splitlines():
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            key, value = key.strip(), value.strip()
            if key == "ssh":
                info["ssh"] = value
            elif key in ("kiosk", "session", "screen"):
                info[key] = value == "1"
            elif key == "user":
                info["user"] = value
            elif key == "terminal":
                info["terminal"] = None if value == "-" else value
        info["available"] = True
        return info

    @staticmethod
    def install_log_tail(path: str = INSTALL_LOG, lines: int = 12, marker: str = "--- Soundpi-Installation") -> list[str]:
        """Letzte Zeilen des laufenden/letzten Installer-Laufs (ohne Farbcodes) für das Display."""
        try:
            with open(path, "rb") as f:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                f.seek(max(0, size - 16000))
                text = f.read().decode("utf-8", "replace")
        except OSError:
            return []
        if marker in text:
            text = text[text.rindex(marker):]
        out = []
        for line in text.splitlines():
            line = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", line).rstrip()
            if line.strip() and not line.startswith(marker):
                out.append(line.strip())
        return out[-lines:]

    @property
    def streaming(self) -> MusicAssistantSource | None:
        src = self.player.sources.get("ma")
        return src if isinstance(src, MusicAssistantSource) else None

    @property
    def bluetooth(self) -> BluetoothSource | None:
        src = self.player.sources.get("bluetooth")
        return src if isinstance(src, BluetoothSource) else None

    def streaming_info(self) -> dict | None:
        ma = self.streaming
        if not ma:
            return {"available": True, "demo": True} if self.demo else None
        return {"available": ma.connected, "status": ma.status_text, "services": ma.services}

    def changed(self) -> None:
        """Änderung melden – mehrere Änderungen werden kurz gesammelt."""
        if self._dirty is None:
            loop = asyncio.get_event_loop()
            self._dirty = loop.call_later(0.05, lambda: asyncio.create_task(self._broadcast()))

    def broadcast(self, msg: dict) -> None:
        """Eine Nachricht an alle WebSocket-Clients (z. B. Mess-Fortschritt) – nicht blockierend."""
        try:
            asyncio.get_running_loop().create_task(self._broadcast(msg))
        except RuntimeError:
            pass

    async def _broadcast(self, msg: dict | None = None) -> None:
        if msg is None:
            self._dirty = None
            msg = self.state()
        data = json.dumps(msg)
        for ws in list(self.clients):
            try:
                await ws.send_str(data)
            except (ConnectionError, RuntimeError):
                self.clients.discard(ws)

    # -- Aktionen ------------------------------------------------------------------

    async def set_volume(self, value: int) -> None:
        if self.kids.enabled:
            value = min(int(value), self.kids.max_volume)
        await self.mixer.set_volume(value)
        self._save_state()
        self.changed()

    def mark_busy(self) -> None:
        self.last_busy = time.time()

    def is_playing(self) -> bool:
        return any(s.status == "play" for s in self.player.sources.values())

    async def _busy_watch(self) -> None:
        while True:
            if self.is_playing() or self.voice["state"] != "idle":
                self.mark_busy()
            await asyncio.sleep(5)

    def idle_info(self) -> dict:
        busy = self.is_playing() or self.voice["state"] != "idle"
        if busy:
            self.mark_busy()
        return {"playing": self.is_playing(), "busy": busy,
                "idle_for": 0.0 if busy else round(time.time() - self.last_busy, 1),
                # Über den Handy-Hotspot (getaktet) lädt das Auto-Update nichts
                "metered": self.network.metered, "online": self.network.online}

    async def voice_ptt(self) -> dict:
        """Zuhören ohne Weckwort auslösen (Mikrofon-Taste am Display, Lenkradtaste)."""
        if self.mic_muted:
            return {"ok": False, "reason": "Mikrofon stumm"}
        if not self.voice["online"]:
            return {"ok": False, "reason": "Sprachdienst nicht aktiv"}
        await self._broadcast({"type": "ptt"})
        return {"ok": True}

    async def set_voice(self, **fields) -> None:
        self.voice.update(fields, at=time.time())
        active = self.voice["state"] in ("listening", "thinking", "speaking")
        await self.mixer.duck(active)
        self.changed()

    async def voice_command(self, text: str, alt: str = "") -> dict:
        async with self._voice_lock:
            text = (text or "").strip()
            alt = (alt or "").strip()
            if not text and not alt:
                await self.set_voice(state="idle", partial="")
                return {"intent": "none", "reply": ""}
            await self.set_voice(state="thinking", text=text or alt, partial="", reply="")
            intent, reply = await self.assistant.handle(text, alt)
            await self.set_voice(state="speaking" if reply else "idle", reply=reply)
            if reply and self.speaker.tts_available:
                await self.speaker.say(reply)
            elif reply:
                # Ohne Sprachausgabe die Antwort wenigstens lesbar anzeigen
                await asyncio.sleep(min(5.0, 1.5 + len(reply) / 25))
            elif intent.name not in ("pause", "none", "timer_cancel"):
                await self.speaker.play_sound("done.wav")
            await self.set_voice(state="idle")
            self._save_state()
            return {"intent": intent.name, "slots": intent.slots, "reply": reply}

    async def ring(self, text: str) -> None:
        self.speaker.start_alarm()
        self.changed()
        await self.set_voice(state="speaking", text="", reply=text)
        await asyncio.sleep(2.5)
        await self.speaker.say(text)
        await self.set_voice(state="idle")

    async def mode_switch_status(self) -> dict | None:
        """Läuft gerade ein Wechsel der Betriebsart/Bausteine (systemd-Einheit soundpi-mode)?

        Liefert dazu die letzten Zeilen des Installer-Protokolls, damit das Display den Fortschritt zeigt.
        """
        if self.demo:
            if time.time() < self._demo_switch_until:
                return {"running": True, "state": "active",
                        "log": ["==> Pakete installieren", "✓ Pakete installiert", "==> Programm installieren",
                                "✓ Programm in /opt/soundpi", "==> Dienste starten"]}
            return None
        code, out = await run("systemctl", "is-active", "soundpi-mode.service", timeout=3)
        word = (out.strip().splitlines() or [""])[0]
        if word in ("active", "activating"):
            return {"running": True, "state": word, "log": self.install_log_tail()}
        if word == "failed":
            return {"running": False, "state": "failed", "log": self.install_log_tail()}
        return None

    async def addresses(self) -> list[dict]:
        """IPv4-Adressen je Schnittstelle [{"iface", "ip", "default": bool}], die mit der Standardroute zuerst.

        `hostname -I` nennt irgendeine Adresse zuerst – bei Kabel + WLAN, Docker-Brücke oder altem Lease
        zeigte das Display dann eine Adresse, die die FRITZ!Box gar nicht kennt. Hier zählt die Route.
        """
        code, out = await run("ip", "-4", "-o", "addr", "show", "scope", "global", timeout=3)
        if code != 0:
            code, out = await run("hostname", "-I")
            return [{"iface": "", "ip": w, "default": n == 0} for n, w in enumerate(out.split())] if code == 0 else []
        addrs = []
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 4 and parts[2] == "inet":
                iface = parts[1].rstrip(":")
                if iface.startswith(("docker", "veth", "br-", "lo")):
                    continue   # Container-Brücken sind vom Handy aus nicht erreichbar
                addrs.append({"iface": iface, "ip": parts[3].split("/")[0], "default": False})
        code, out = await run("ip", "-4", "route", "show", "default", timeout=3)
        words = out.split() if code == 0 else []
        dev = next((words[i + 1] for i, w in enumerate(words[:-1]) if w == "dev"), None)
        for a in addrs:
            a["default"] = a["iface"] == dev
        addrs.sort(key=lambda a: (not a["default"], a["iface"]))
        return addrs

    async def system_info(self) -> dict:
        info: dict = {"version": __version__, "hostname": socket.gethostname(), "demo": self.demo}
        try:
            info["temp"] = int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000
        except (OSError, ValueError):
            info["temp"] = None
        code, out = await run("vcgencmd", "get_throttled")
        info["throttled"] = out.strip().split("=")[-1] if code == 0 else None
        info["ips"] = await self.addresses()
        info["ip"] = info["ips"][0]["ip"] if info["ips"] else None
        try:
            info["uptime"] = float(Path("/proc/uptime").read_text().split()[0])
        except (OSError, ValueError):
            info["uptime"] = None
        # Speicherplatz des Datenträgers, auf dem die Musik liegt (alles lokal: Musik, Streaming-Daten)
        music_dir = self.cfg.get("mpd", {}).get("music_dir") or "/srv/soundpi/music"
        try:
            usage = shutil.disk_usage(music_dir if os.path.isdir(music_dir) else "/")
            info["disk"] = {"total": usage.total, "free": usage.free, "path": music_dir}
        except OSError:
            info["disk"] = None
        services = {}
        for svc in SERVICES:
            code, out = await run("systemctl", "is-active", svc, timeout=3)
            word = (out.strip().splitlines() or [""])[0]
            services[svc] = word if word in ("active", "inactive", "failed", "activating",
                                             "deactivating") else "unbekannt"
        info["services"] = services
        info["tts"] = self.speaker.tts_available
        info["voice_online"] = self.voice["online"]
        info["install"] = self.install_info()
        info["mode_switch"] = await self.mode_switch_status()
        port = self.cfg["general"]["http_port"]
        info["url"] = f"http://{info['ip']}:{port}" if info["ip"] and \
            self.cfg["general"]["http_host"] == "0.0.0.0" else None
        return info


# ---------------------------------------------------------------------------------
# HTTP-Routen
# ---------------------------------------------------------------------------------

routes = web.RouteTableDef()


def sp(request: web.Request) -> Soundpi:
    return request.app[SOUNDPI]


async def body(request: web.Request) -> dict:
    if request.content_type == "application/json":
        try:
            return await request.json()
        except ValueError:
            return {}
    return dict(await request.post())


@routes.get("/")
async def index(request):
    app = sp(request)
    if app.kids.enabled:
        raise web.HTTPFound("/kids")
    # Im Auto ist die Fahr-Ansicht die Startseite. "Alle Funktionen" (?full=1) gibt es nur,
    # solange die Fahrsperre nicht greift.
    if app.car and app.car.active and (app.car.driving or "full" not in request.query):
        raise web.HTTPFound("/car")
    return web.FileResponse(UI_DIR / "index.html", headers={"Cache-Control": "no-cache"})


@routes.get("/sound")
async def sound_page(request):
    """Klangseite: Equalizer, Einmessen. Während der Fahrt gesperrt."""
    app = sp(request)
    if app.kids.enabled:
        raise web.HTTPFound("/kids")
    if app.car and app.car.driving:
        raise web.HTTPFound("/car")
    page = UI_DIR / "sound.html"
    if not page.is_file():
        raise web.HTTPNotFound()
    return web.FileResponse(page, headers={"Cache-Control": "no-cache"})


@routes.get("/api/state")
async def get_state(request):
    return web.json_response(sp(request).state())


@routes.get("/ws")
async def websocket(request):
    app = sp(request)
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(request)
    role = request.query.get("role", "ui")
    app.clients.add(ws)
    if role == "voice":
        app.voice["online"] = True
        app.changed()
    if role == "screen":
        app.screen.subscribe(ws)   # Beamer-Seite: Pegel für die Visualisierung mitschicken
    await ws.send_str(json.dumps(app.state()))
    try:
        async for msg in ws:
            if msg.type == WSMsgType.ERROR:
                break
            if msg.type == WSMsgType.TEXT:
                try:
                    data = json.loads(msg.data)
                except ValueError:
                    continue
                if isinstance(data, dict) and data.get("type") == "subscribe":
                    if data.get("levels"):
                        app.screen.subscribe(ws)
                    else:
                        app.screen.unsubscribe(ws)
    finally:
        app.clients.discard(ws)
        app.screen.unsubscribe(ws)
        if role == "voice":
            app.voice["online"] = False
            await app.set_voice(state="idle")
    return ws


@routes.post("/api/player/{action}")
async def player_action(request):
    app = sp(request)
    action = request.match_info["action"]
    if action not in ("play", "pause", "toggle", "next", "prev", "stop", "disconnect"):
        raise web.HTTPNotFound()
    if action in ("pause", "toggle", "stop") and app.speaker.stop_alarm():
        app.changed()
        return web.json_response({"ok": True})
    ok = await app.player.command(action)
    return web.json_response({"ok": ok})


@routes.post("/api/volume")
async def volume(request):
    app = sp(request)
    data = await body(request)
    if "value" in data:
        await app.set_volume(int(float(data["value"])))
    elif "delta" in data:
        await app.set_volume(app.mixer.volume + int(float(data["delta"])))
    elif "muted" in data:
        await app.mixer.set_muted(bool(data["muted"]))
        app.changed()
    return web.json_response({"volume": app.mixer.volume, "muted": app.mixer.muted})


@routes.get("/api/radio")
async def radio_list(request):
    return web.json_response([{"index": i, "name": s["name"]}
                              for i, s in enumerate(sp(request).cfg["radio"])])


@routes.post("/api/radio/play")
async def radio_play(request):
    app = sp(request)
    data = await body(request)
    stations = app.cfg["radio"]
    try:
        station = stations[int(data["index"])]
    except (KeyError, ValueError, IndexError):
        raise web.HTTPBadRequest(text="index fehlt")
    ok = await app.player.play_station(station)
    if ok:
        app.last_station = station
        app._save_state()
    return web.json_response({"ok": ok})


async def _library(request):
    lib = sp(request).player.library
    if not lib or not lib.connected:
        raise web.HTTPServiceUnavailable(text="Musikbibliothek nicht erreichbar")
    return lib


@routes.get("/api/library/artists")
async def lib_artists(request):
    return web.json_response(await (await _library(request)).artists())


@routes.get("/api/library/albums")
async def lib_albums(request):
    return web.json_response(await (await _library(request)).albums(request.query.get("artist")))


@routes.get("/api/library/playlists")
async def lib_playlists(request):
    return web.json_response(await (await _library(request)).playlists())


@routes.post("/api/library/play")
async def lib_play(request):
    lib = await _library(request)
    data = await body(request)
    ok = await lib.play_library(artist=data.get("artist"), album=data.get("album"),
                                playlist=data.get("playlist"), shuffle=bool(data.get("shuffle")))
    return web.json_response({"ok": ok})


@routes.get("/api/cover/{source}")
async def cover(request):
    app = sp(request)
    src = app.player.sources.get(request.match_info["source"])
    result = None
    if isinstance(src, AirplaySource):
        result = src.cover_data
    elif isinstance(src, MpdSource) and request.query.get("uri"):
        uri = request.query["uri"]
        result = app._covers.get(uri)
        if result is None:
            result = await src.cover_bytes(uri)
            if result:
                app._covers[uri] = result
                while len(app._covers) > 30:
                    app._covers.popitem(last=False)
    if not result:
        raise web.HTTPNotFound()
    return web.Response(body=result[0], content_type=result[1],
                        headers={"Cache-Control": "max-age=3600"})


@routes.post("/api/hooks/spotify")
async def spotify_hook(request):
    app = sp(request)
    src = app.player.sources.get("spotify")
    if isinstance(src, SpotifySource):
        src.handle_event(await body(request))
    return web.json_response({"ok": True})


@routes.post("/api/voice/event")
async def voice_event(request):
    app = sp(request)
    data = await body(request)
    state = data.get("state", "idle")
    if state == "listening" and app.voice["state"] != "listening":
        app.speaker.stop_alarm()
        await app.set_voice(state="listening", partial="", text="", reply="")
        await app.speaker.play_sound("wake.wav")
    elif state == "listening":
        await app.set_voice(partial=data.get("partial", ""))
    else:
        await app.set_voice(state=state, partial="")
    return web.json_response({"ok": True})


@routes.post("/api/voice/command")
async def voice_command(request):
    data = await body(request)
    return web.json_response(await sp(request).voice_command(data.get("text", ""),
                                                             data.get("alt", "")))


@routes.post("/api/voice/ptt")
async def voice_ptt(request):
    return web.json_response(await sp(request).voice_ptt())


@routes.post("/api/voice/mute")
async def voice_mute(request):
    app = sp(request)
    data = await body(request)
    app.mic_muted = bool(data.get("muted", not app.mic_muted))
    app._save_state()
    app.changed()
    return web.json_response({"mic_muted": app.mic_muted})


@routes.post("/api/timer")
async def timer_add(request):
    app = sp(request)
    data = await body(request)
    seconds = int(float(data.get("seconds", 0)))
    if not 0 < seconds <= 86400:
        raise web.HTTPBadRequest(text="seconds 1..86400")
    t = app.timers.add(seconds)
    return web.json_response({"id": t["id"]})


@routes.delete("/api/timer/{tid}")
async def timer_delete(request):
    app = sp(request)
    tid = request.match_info["tid"]
    n = app.timers.cancel(None if tid == "all" else int(tid))
    return web.json_response({"cancelled": n})


@routes.post("/api/alarm/stop")
async def alarm_stop(request):
    app = sp(request)
    app.speaker.stop_alarm()
    app.changed()
    return web.json_response({"ok": True})


@routes.post("/api/say")
async def say(request):
    data = await body(request)
    asyncio.create_task(sp(request).speaker.say(data.get("text", "")))
    return web.json_response({"ok": True})


@routes.get("/api/weather")
async def weather(request):
    app = sp(request)
    if not app.cfg["weather"].get("enabled"):
        return web.json_response(None)
    data = await app.assistant.weather()
    if not data:
        return web.json_response(None)
    from .assistant import WMO
    cur = data.get("current", {})
    daily = data.get("daily", {})
    return web.json_response({
        "place": app.cfg["weather"].get("place", ""),
        "temp": cur.get("temperature_2m"), "code": cur.get("weather_code"),
        "text": WMO.get(cur.get("weather_code"), ""),
        "max": (daily.get("temperature_2m_max") or [None])[0],
        "min": (daily.get("temperature_2m_min") or [None])[0],
    })


# -- Streaming (Music Assistant) ------------------------------------------------

DEMO_ITEMS = [
    {"uri": "demo://1", "name": "Discover Weekly", "type": "playlist", "subtitle": "Spotify",
     "image": None, "service": "spotify", "service_label": "Spotify"},
    {"uri": "demo://2", "name": "Mein Mix", "type": "playlist", "subtitle": "Tidal",
     "image": None, "service": "tidal", "service_label": "Tidal"},
    {"uri": "demo://3", "name": "Supermix", "type": "playlist", "subtitle": "YouTube Music",
     "image": None, "service": "ytmusic", "service_label": "YouTube Music"},
    {"uri": "demo://4", "name": "Queen", "type": "artist", "subtitle": "",
     "image": None, "service": "tidal", "service_label": "Tidal"},
]


def _streaming(request):
    ma = sp(request).streaming
    if not ma or not ma.connected:
        raise web.HTTPServiceUnavailable(text="Music Assistant nicht verbunden")
    return ma


@routes.get("/api/streaming/search")
async def streaming_search(request):
    q = request.query.get("q", "").strip()
    service = request.query.get("service") or None
    if sp(request).demo:
        return web.json_response([i for i in DEMO_ITEMS if not service or i["service"] == service])
    if not q:
        return web.json_response([])
    return web.json_response(await _streaming(request).search(q, service))


@routes.get("/api/streaming/library/{kind}")
async def streaming_library(request):
    kind = request.match_info["kind"]
    if kind not in ("playlists", "albums", "artists"):
        raise web.HTTPNotFound()
    if sp(request).demo:
        return web.json_response([i for i in DEMO_ITEMS if i["type"] + "s" == kind])
    return web.json_response(await _streaming(request).library(kind))


@routes.post("/api/streaming/play")
async def streaming_play(request):
    data = await body(request)
    if sp(request).demo:
        await sp(request).player.sources["demo"].next()
        return web.json_response({"ok": True})
    uri = data.get("uri", "")
    shuffle = True if data.get("type") in ("artist", "playlist") else None
    await _streaming(request).play_uri(uri, shuffle=shuffle)
    return web.json_response({"ok": True})


@routes.get("/api/streaming/login")
async def streaming_login(request):
    """Zugangsdaten für die Music-Assistant-Weboberfläche (zum Verbinden der Konten)."""
    app = sp(request)
    path = Path(app.cfg["music_assistant"]["credentials_file"])
    try:
        text = path.read_text()
    except OSError:
        text = ""
    info = await app.system_info()
    port = app.cfg["music_assistant"]["url"].rsplit(":", 1)[-1].strip("/")
    url = f"http://{info['ip']}:{port}" if info.get("ip") else None
    user = next((ln.split(":", 1)[1].strip() for ln in text.splitlines() if ln.startswith("Benutzer")), None)
    pw = next((ln.split(":", 1)[1].strip() for ln in text.splitlines() if ln.startswith("Passwort")), None)
    if request.remote not in ("127.0.0.1", "::1"):
        pw = None  # Passwort nur am Display selbst anzeigen, nicht im WLAN
    return web.json_response({"url": url, "user": user, "password": pw, "health": await app.streaming_health()})


@routes.get("/api/streaming/qr.svg")
async def streaming_qr(request):
    """QR-Code mit der Music-Assistant-Adresse (Handy-Kamera → Browser öffnet sie). Ohne segno: 404."""
    app = sp(request)
    info = await app.system_info()
    port = app.cfg["music_assistant"]["url"].rsplit(":", 1)[-1].strip("/")
    if segno is None or not info.get("ip"):
        return web.Response(status=404, text="QR-Code nicht verfügbar")
    import io
    qr = segno.make(f"http://{info['ip']}:{port}", error="m")
    buf = io.BytesIO()
    qr.save(buf, kind="svg", scale=6, border=2, dark="#000", light="#fff", xmldecl=True)
    return web.Response(body=buf.getvalue(), content_type="image/svg+xml", headers={"Cache-Control": "no-store"})


@routes.get("/api/streaming/health")
async def streaming_health(request):
    """Zustand von Music Assistant: {"service": "active|failed|inactive|…", "reachable": bool, "log": [...]}."""
    return web.json_response(await sp(request).streaming_health())


@routes.post("/api/streaming/restart")
async def streaming_restart(request):
    """Music-Assistant-Dienst neu starten (sudoers SOUNDPI_RESTART) – vom Display aus, ohne SSH."""
    app = sp(request)
    if app.demo:
        app.demo_ma.update(service="active", reachable=True, log=["Demo: Music Assistant neu gestartet"])
        return web.json_response({"ok": True, "demo": True, "health": await app.streaming_health()})
    health = await app.streaming_health()
    unit = health["unit"] or MA_UNITS[0]
    code, out = await run("sudo", "-n", "systemctl", "restart", unit, timeout=60)
    return web.json_response({"ok": code == 0, "output": out.strip()[:300], "health": await app.streaming_health()})


# -- Bluetooth ------------------------------------------------------------------

def _bt(request) -> BluetoothSource:
    bt = sp(request).bluetooth
    if not bt or not bt.connected:
        raise web.HTTPServiceUnavailable(text="Bluetooth nicht verfügbar")
    return bt


@routes.post("/api/bluetooth/pairing")
async def bt_pairing(request):
    data = await body(request)
    bt = _bt(request)
    await bt.set_pairing(bool(data.get("on", True)))
    return web.json_response(bt.info())


@routes.post("/api/bluetooth/disconnect")
async def bt_disconnect(request):
    data = await body(request)
    await _bt(request).disconnect(data.get("path"))
    return web.json_response({"ok": True})


@routes.post("/api/bluetooth/forget")
async def bt_forget(request):
    data = await body(request)
    if not data.get("path"):
        raise web.HTTPBadRequest(text="path fehlt")
    await _bt(request).forget(data["path"])
    return web.json_response({"ok": True})


@routes.post("/api/bluetooth/scan")
async def bt_scan(request):
    """Lautsprecher/Kopfhörer im Kopplungsmodus suchen; Treffer laufend in state.bluetooth.found."""
    data = await body(request)
    app = sp(request)
    if app.demo:
        DEMO_BT["found"] = [{"path": "/demo/speaker", "name": "JBL Flip", "kind": "speaker", "rssi": -48}]
        DEMO_BT["scanning"] = False
        app.changed()
        return web.json_response(DEMO_BT)
    bt = _bt(request)
    try:
        bt.start_scan(int(data.get("seconds") or 15))
    except ConnectionError as exc:
        raise web.HTTPServiceUnavailable(text=str(exc))
    return web.json_response(bt.info())


@routes.post("/api/bluetooth/pair")
async def bt_pair(request):
    """Gefundenes Gerät koppeln und verbinden ({"path": …}); bei Lautsprechern danach als Ausgang wählbar."""
    data = await body(request)
    if not data.get("path"):
        raise web.HTTPBadRequest(text="path fehlt")
    app = sp(request)
    if app.demo:
        DEMO_BT["devices"].append({"path": data["path"], "name": "JBL Flip", "connected": True,
                                   "paired": True, "kind": "speaker", "address": "11:22:33:44:55:66"})
        DEMO_BT["found"] = []
        app.changed()
        return web.json_response({"ok": True})
    try:
        await _bt(request).pair(data["path"])
    except ConnectionError as exc:
        raise web.HTTPBadGateway(text=str(exc))
    return web.json_response({"ok": True})


# -- Updates ----------------------------------------------------------------------

@routes.get("/api/update")
async def update_info(request):
    app = sp(request)
    def read(path):
        try:
            return json.loads(Path(path).read_text())
        except (OSError, ValueError):
            return {}
    version = read(UI_DIR.parent / "VERSION.json")
    status = read(app.data_dir / "update.json")
    if app.demo:
        return web.json_response({"version": {"commit": "demo", "branch": "main", "date": "", "subject": ""},
                                  "status": {"result": "current", "message": "Soundpi ist aktuell"},
                                  "auto": True, "next_run": None, "running": False,
                                  "push": {"connected": True, "server": "https://ntfy.sh",
                                           "topic": "soundpi-demo1234"},
                                  "idle": app.idle_info()})
    code, out = await run("systemctl", "is-enabled", "soundpi-update.timer", timeout=5)
    auto = {"enabled": True, "disabled": False}.get(out.strip())
    push = read(app.data_dir / "update-push.json")
    if request.remote not in ("127.0.0.1", "::1"):
        push.pop("topic", None)  # geheimer Kanalname nur am Display selbst
    _, nxt = await run("systemctl", "show", "soundpi-update.timer", "-p", "NextElapseUSecRealtime",
                       "--value", timeout=5)
    _, active = await run("systemctl", "is-active", "soundpi-update-now.service", "soundpi-update.service",
                          timeout=5)
    return web.json_response({"version": version, "status": status, "auto": auto,
                              "next_run": nxt.strip() or None, "push": push,
                              "idle": app.idle_info(),
                              "running": "activating" in active})


@routes.post("/api/activity")
async def activity(request):
    """Das Display meldet Berührungen (gedrosselt), damit Updates nicht mitten in der Bedienung kommen."""
    sp(request).mark_busy()
    return web.json_response({"ok": True})


@routes.get("/api/idle")
async def idle(request):
    return web.json_response(sp(request).idle_info())


@routes.post("/api/update/check")
async def update_check(request):
    if sp(request).demo:
        return web.json_response({"ok": True})
    code, out = await run("sudo", "-n", "/usr/bin/systemctl", "start", "--no-block",
                          "soundpi-update-now.service", timeout=15)
    return web.json_response({"ok": code == 0, "output": out.strip()})


@routes.post("/api/update/auto")
async def update_auto(request):
    on = bool((await body(request)).get("on", True))
    if sp(request).demo:
        return web.json_response({"ok": True, "auto": on})
    code, out = await run("sudo", "-n", "/usr/bin/systemctl", "enable" if on else "disable", "--now",
                          "soundpi-update.timer", "soundpi-update-listen.service", timeout=15)
    return web.json_response({"ok": code == 0, "auto": on, "output": out.strip()})


@routes.get("/api/system")
async def system(request):
    return web.json_response(await sp(request).system_info())


@routes.post("/api/system/{action}")
async def system_action(request):
    app = sp(request)
    action = request.match_info["action"]
    if action not in SYSTEM_ACTIONS:
        raise web.HTTPNotFound()
    if app.demo:
        return web.json_response({"ok": True, "demo": True})
    services = SYSTEM_ACTIONS[action]
    if services is None:
        code, out = await run("sudo", "-n", "/usr/bin/systemctl", action, timeout=30)
        return web.json_response({"ok": code == 0, "output": out.strip()})
    failed = await app.restart_services(action)
    return web.json_response({"ok": not failed, "output": "; ".join(failed)})


@routes.get("/api/system/service")
async def system_service(request):
    """Service-Zugriff: {"available", "ssh": "on|off", "kiosk": bool, "session": bool, "user", "terminal"}."""
    return web.json_response(await sp(request).service_status())


@routes.post("/api/system/service")
async def system_service_action(request):
    """Service-Aktion am Display: {"action": "ssh-on|ssh-off|terminal|desktop|kiosk"} – ohne SSH ans System.

    terminal öffnet ein Terminalfenster über der Oberfläche, desktop beendet die Vollbild-Oberfläche
    (Desktop sichtbar), kiosk startet sie wieder; ssh-on/-off schaltet den SSH-Zugang.
    """
    app = sp(request)
    data = await body(request)
    action = str(data.get("action") or "")
    if action not in SERVICE_ACTIONS:
        raise web.HTTPBadRequest(text=f"Unbekannte Aktion: {action}")
    if app.demo:
        if action.startswith("ssh-"):
            app.demo_service["ssh"] = action[4:]
        elif action == "terminal" and os.environ.get("SOUNDPI_DEMO_MA_DOWN"):
            app.demo_ma.update(service="failed, exit-code", reachable=False,
                               log=["mass: ModuleNotFoundError: No module named 'aiolibdatachannel'"])
        elif action in ("desktop", "kiosk"):
            app.demo_service["kiosk"] = action == "kiosk"
        elif action in ("screen-on", "screen-off"):
            app.demo_service["screen"] = action == "screen-on"
        return web.json_response({"ok": True, "demo": True, "output": f"Demo: {action}",
                                  "service": await app.service_status()})
    if not os.access(SERVICE_SCRIPT, os.X_OK):
        raise web.HTTPServiceUnavailable(text="Service-Zugriff nicht eingerichtet (scripts/service.sh fehlt)")
    args = ["ssh", action[4:]] if action.startswith("ssh-") else ["screen", action[7:]] if action.startswith("screen-") else [action]
    code, out = await run("sudo", "-n", SERVICE_SCRIPT, *args, timeout=30)
    return web.json_response({"ok": code == 0, "output": out.strip(), "service": await app.service_status()})


@routes.post("/api/system/mode")
async def system_mode(request):
    """Betriebsart oder Bausteine ändern – alles vom Display aus, ohne SSH.

    Body: {"profile": "home|car|case|satellite|full"?, "dsp": bool?, "multiroom": "off|server|client"?,
           "voice"|"streaming"|"tidal"|"bluetooth"|"dj": bool?, "full": true?, "ma_docker": true?}
    Ohne "profile" bleibt die Betriebsart; "full": true rüstet eine abgespeckte Installation zum
    Vollpaket nach (alle Bausteine). Ruft scripts/mode.sh (sudo), das install.sh --update mit der
    neuen Auswahl im Hintergrund startet; fehlende Bausteine werden nachgeladen, soundpi-core wird
    neu gestartet. Antwort kommt sofort, Fortschritt über /api/system (mode_switch).
    """
    app = sp(request)
    data = await body(request)
    profile = str(data.get("profile") or "")
    if profile and profile not in config.MODES:
        raise web.HTTPBadRequest(text=f"Unbekannte Betriebsart: {profile}")
    args = [profile] if profile else []
    if "dsp" in data and data["dsp"] is not None:
        args.append("--dsp" if data["dsp"] else "--no-dsp")
    if data.get("multiroom"):
        if data["multiroom"] not in ("off", "server", "client"):
            raise web.HTTPBadRequest(text="multiroom: off, server oder client")
        args += ["--multiroom", str(data["multiroom"])]
    modules = {}
    for name in MODULES.values():
        if name in data and data[name] is not None:
            modules[name] = bool(data[name])
            args.append(f"--{name}" if modules[name] else f"--no-{name}")
    if data.get("full"):
        args.append("--full")
    if data.get("ma_docker"):
        args.append("--ma-docker")   # Music Assistant über Docker, wenn die Python-Umgebung nicht baut
    if not args:
        raise web.HTTPBadRequest(text="Nichts zu ändern (profile, dsp, multiroom, Baustein oder full angeben)")
    if app.demo:
        if profile:
            app.profile = profile
        if "dsp" in data and data["dsp"] is not None:
            app.demo_install["dsp"] = bool(data["dsp"])
        if data.get("multiroom"):
            app.demo_install["multiroom"] = data["multiroom"]
        if data.get("full"):
            app.demo_install["full"] = True
            app.demo_install.update({name: True for name in MODULES.values()})
        app.demo_install.update(modules)
        app._demo_switch_until = time.time() + 6
        app.changed()
        return web.json_response({"ok": True, "demo": True, "profile": profile or app.profile, "args": args})
    if not app.install_info()["switchable"]:
        raise web.HTTPServiceUnavailable(text="Wechsel der Betriebsart nicht eingerichtet (scripts/mode.sh fehlt)")
    if app.is_playing():
        await app.player.command("pause")
    code, out = await run("sudo", "-n", MODE_SCRIPT, *args, timeout=30)
    return web.json_response({"ok": code == 0, "output": out.strip(), "profile": profile or None, "args": args})


def make_app(cfg: dict, demo: bool = False) -> web.Application:
    app = web.Application()
    soundpi = Soundpi(cfg, demo=demo)
    app[SOUNDPI] = soundpi
    app.add_routes(routes)
    app.add_routes(kids_routes)
    app.add_routes(dsp_routes)
    app.add_routes(car_routes)
    app.add_routes(net_routes)
    app.add_routes(usb_routes)
    app.add_routes(multiroom_routes)
    app.add_routes(measure_routes)
    app.add_routes(handsfree_routes)
    app.add_routes(btout_routes)
    app.add_routes(dj_routes)
    app.add_routes(screen_routes)
    app.add_routes(sidecar_routes)
    app.add_routes(wishes_routes)
    app.add_routes(party_routes)
    app.add_routes(compare_routes)
    app.add_routes(djstream_routes)
    app.router.add_static("/ui/", UI_DIR, append_version=False)
    app.on_startup.append(soundpi.startup)
    app.on_cleanup.append(soundpi.cleanup)
    return app


def main() -> None:
    logging.basicConfig(level=os.environ.get("SOUNDPI_LOGLEVEL", "INFO"),
                        format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
    cfg = config.load()
    demo = os.environ.get("SOUNDPI_DEMO") == "1"
    if demo:
        cfg["general"]["data_dir"] = os.environ.get("SOUNDPI_DATA", "/tmp/soundpi-demo")
    web.run_app(make_app(cfg, demo), host=cfg["general"]["http_host"],
                port=int(cfg["general"]["http_port"]), print=None)


if __name__ == "__main__":
    main()
