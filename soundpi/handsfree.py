"""Freisprechen: der Pi als Bluetooth-Freisprecheinrichtung (HFP Hands-Free) für ein Handy.

Aufbau
------
bluez-alsa läuft mit `-p hfp-hf` (eigener Stack, kein oFono). Das Handy ist das Audio-Gateway
(AG), der Pi die Hands-Free-Einheit (HF). bluez-alsa übernimmt den Aufbau der Dienstverbindung
(SLC) selbst und stellt uns zwei Dinge über D-Bus bereit (siehe `bluealsa.py`):

* den RFCOMM-Kanal (`…/rfcomm`, `Open()` liefert einen SOCK_SEQPACKET-Socket). Alles, was das
  Handy schickt und bluez-alsa nicht selbst verbraucht, kommt dort als Datagramm an: `RING`,
  `+CIEV: <idx>,<wert>`, `+CLIP: "<nummer>",<typ>`, `+CCWA`, `+BSIR` sowie `OK`/`ERROR` auf
  unsere Befehle. Die Antworten aus dem SLC-Aufbau (`+BRSF`, `+CIND`) werden *nicht*
  weitergereicht – deshalb fragen wir nach dem Öffnen selbst `AT+CIND=?` (Reihenfolge der
  Anzeigen), `AT+CIND?` (aktuelle Werte) und schalten `AT+CLIP=1` (Rufnummer) ein.
  Befehle gehen roh mit `\\r` zum Handy: `ATA` annehmen, `AT+CHUP` auflegen/abweisen,
  `ATD<nummer>;` wählen, `AT+BLDN` Wahlwiederholung.
* zwei PCMs je Handy: `…/hfphf/source` = Stimme des Anrufers (wir nehmen auf), `…/hfphf/sink` =
  unser Mikrofon ins Gespräch (wir spielen hinein). Den Sprachkanal (SCO) öffnet das Handy; erst
  wenn `Running` wahr ist, lassen sich die PCMs öffnen. Dann laufen zwei Prozessketten ohne
  Shell, über eine OS-Pipe verbunden:

      arecord -D bluealsa:DEV=<ADR>,PROFILE=sco | aplay -D voice        (Anrufer -> Lautsprecher)
      arecord -D mic                            | aplay -D bluealsa:…   (Mikrofon -> Handy)

  Format S16_LE mono, Rate aus dem PCM (8000 CVSD, 16000 mSBC, 32000 LC3-SWB). Die Geräte
  `voice` und `mic` sind plug-Geräte und wandeln die Rate. `LIBASOUND_THREAD_SAFE=0` ist ein
  bekannter Pi-Behelf gegen Hänger in der ALSA-Bibliothek.

Zustand
-------
`call` (0/1) und `callsetup` (0 keiner, 1 kommend, 2 wählt, 3 klingelt beim Angerufenen) aus den
Anzeigen ergeben den Status: call=1 -> "active"; sonst callsetup 1 -> "incoming", 2/3 ->
"outgoing"; sonst "idle". `RING` bedeutet immer "incoming". Solange ein Gespräch läuft, wird die
Musik geduckt (`mixer.duck`); bei eingehendem Anruf ohne Sprachkanal klingelt der Pi selbst
(`ring.wav` auf `voice`, alle 3 s), sofern die Datei da ist.

Einstellungen (`[handsfree]` in config.toml): enabled (True), speaker_device ("voice"),
mic_device ("mic"), ring (True). Programme über SOUNDPI_ARECORD/SOUNDPI_APLAY austauschbar
(für Tests, wie in `soundpi/measure`).

Demo-Modus: ohne Hardware meldet `snapshot()` ein "Demo-Handy"; `POST /api/call/demo`
setzt den Zustand, damit sich die Oberfläche durchspielen lässt.

Ungetestet auf echter Hardware: der komplette Weg mit bluez-alsa (Open(), weitergereichte
AT-Zeilen, Zeitpunkt von `Running`), Echo/Latenz der beiden Prozessketten, ob das WM8960-Mikro
über `mic` mit 8/16 kHz brauchbar klingt und ob `+CLIP` bei jedem Handy ankommt. Geprüft wurde
alles nur gegen Socketpaare und Ersatzskripte (tests/test_handsfree.py).
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from dataclasses import asdict, dataclass, field
from typing import Optional

from aiohttp import web

from .appkeys import SOUNDPI
from .bluealsa import RFCOMM_IFACE, Bluealsa, address_of

log = logging.getLogger(__name__)

TRANSPORT = "HFP-HF"
STATUSES = ("idle", "incoming", "outgoing", "active")
NUMBER_RE = re.compile(r"^\+?[0-9*#]{2,20}$")
RING_EVERY_S = 3.0
REPLY_TIMEOUT_S = 5.0
OPEN_RETRY_S = 10.0
STOP_GRACE_S = 2.0

_CIND_ITEM_RE = re.compile(r'\(\s*"([^"]*)"\s*,\s*\([^)]*\)\s*\)')
_CLIP_RE = re.compile(r'^\+CLIP:\s*"([^"]*)"\s*(?:,\s*(\d*))?(?:,\s*"?([^",]*)"?)?(?:,\s*"?([^",]*)"?)?(?:,\s*"([^"]*)")?')


class CallError(ValueError):
    """Aktion gerade nicht möglich (Meldung auf Deutsch, für die Oberfläche)."""


# -- Zeilen vom Handy zerlegen ------------------------------------------------------------


def parse_messages(buf: bytes) -> tuple[list[str], bytes]:
    """Rohdaten in Zeilen zerlegen (Trenner \\r\\n, \\r oder \\n), leere Zeilen weglassen.

    Liefert (Zeilen, Rest ohne Zeilenende). Bei SEQPACKET-Datagrammen ist der Rest normalerweise
    leer; der Puffer deckt trotzdem zerstückelte Zeilen ab.
    """
    text = buf.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    parts = text.split(b"\n")
    rest = parts.pop()
    lines = [p.decode("utf-8", "replace").strip() for p in parts]
    return [ln for ln in lines if ln], rest


def parse_cind_list(line: str) -> list[str]:
    """`+CIND: ("service",(0,1)),("call",(0,1)),…` -> ["service", "call", …] (Reihenfolge = Index)."""
    return [m.group(1).strip().lower() for m in _CIND_ITEM_RE.finditer(line)]


def parse_cind_values(line: str) -> list[int]:
    """`+CIND: 0,0,0,5,3,0,0` -> [0, 0, 0, 5, 3, 0, 0]. Unlesbare Felder werden 0."""
    body = line.split(":", 1)[1] if ":" in line else line
    values = []
    for item in body.split(","):
        item = item.strip()
        try:
            values.append(int(item))
        except ValueError:
            values.append(0)
    return values


def parse_clip(line: str) -> str:
    """`+CLIP: "+491701234567",145[,…]` -> "+491701234567"."""
    m = _CLIP_RE.match(line.strip())
    return m.group(1).strip() if m else ""


def parse_clip_name(line: str) -> str:
    """Optionaler Name im fünften Feld von +CLIP (schicken nur manche Handys)."""
    m = _CLIP_RE.match(line.strip())
    return (m.group(5) or "").strip() if m else ""


def parse_ciev(line: str) -> tuple[int, int]:
    """`+CIEV: 2,1` -> (2, 1); unlesbar -> (0, 0)."""
    body = line.split(":", 1)[1] if ":" in line else line
    try:
        idx, val = body.split(",", 1)
        return int(idx.strip()), int(val.strip())
    except ValueError:
        return 0, 0


def status_from_indicators(ind: dict[str, int]) -> str:
    if ind.get("call", 0) >= 1:
        return "active"
    setup = ind.get("callsetup", 0)
    if setup == 1:
        return "incoming"
    if setup in (2, 3):
        return "outgoing"
    return "idle"


# -- Zustand ----------------------------------------------------------------------------------


@dataclass
class CallState:
    status: str = "idle"       # idle | incoming | outgoing | active
    number: str = ""           # Rufnummer (aus +CLIP oder gewählt)
    name: str = ""             # Name aus +CLIP, sonst Alias des Handys
    since: Optional[float] = None   # time.time(), seit dem das Gespräch läuft
    audio: bool = False        # Sprachketten laufen
    codec: str = ""            # CVSD / mSBC / LC3-SWB (aus dem PCM)
    phone: str = ""            # Alias des verbundenen Handys (oder Adresse)
    phone_path: str = ""       # BlueZ-Pfad des Handys
    problem: str = ""
    linked: bool = False       # AT-Kanal offen
    indicators: dict = field(default_factory=dict)


class Handsfree:
    """Freisprechen über bluez-alsa (HFP-HF). Ein Handy zugleich."""

    def __init__(self, app, bluealsa: Bluealsa | None):
        self.app = app
        self.bluealsa = bluealsa
        cfg = dict((getattr(app, "cfg", None) or {}).get("handsfree", {}) or {})
        self.enabled = bool(cfg.get("enabled", True))
        self.speaker_device = str(cfg.get("speaker_device", "voice"))
        self.mic_device = str(cfg.get("mic_device", "mic"))
        self.ring = bool(cfg.get("ring", True))
        self.call = CallState()
        self._demo = {"status": "idle", "number": ""}
        self._prev_on_change = None
        self._started = False
        # AT-Kanal
        self._rfcomm_path: str = ""
        self._sock = None
        self._reader: asyncio.Task | None = None
        self._init_task: asyncio.Task | None = None
        self._open_task: asyncio.Task | None = None
        self._open_failed_at: dict[str, float] = {}
        self._cmd_lock = asyncio.Lock()
        self._pending: asyncio.Future | None = None
        self._ind_names: list[str] = []
        # Sprachketten
        self._audio_lock = asyncio.Lock()
        self._procs: list[asyncio.subprocess.Process] = []
        self._audio_addr = ""
        self._audio_watch: asyncio.Task | None = None
        self._audio_task: asyncio.Task | None = None
        # Klingeln / Ducking
        self._ring_task: asyncio.Task | None = None
        self._ducked = False
        self._status_task: asyncio.Task | None = None

    # -- Lebenszyklus --------------------------------------------------------------------

    async def start(self) -> None:
        if self._started:
            return
        self._started = True
        if getattr(self.app, "demo", False):
            return
        if not self.enabled:
            log.info("Freisprechen abgeschaltet (handsfree.enabled = false)")
            return
        if self.bluealsa is None:
            log.info("Freisprechen: kein bluez-alsa-Client – nur Anzeige")
            return
        prev = self.bluealsa.on_change
        self._prev_on_change = prev

        def chained() -> None:
            try:
                prev()
            finally:
                self._evaluate()

        self.bluealsa.on_change = chained
        self._evaluate()

    async def stop(self) -> None:
        self._started = False
        if self._prev_on_change is not None and self.bluealsa is not None:
            self.bluealsa.on_change = self._prev_on_change
            self._prev_on_change = None
        for task in (self._open_task, self._audio_task, self._status_task):
            if task and not task.done():
                task.cancel()
        self._close_link()
        self._stop_ring()
        await self._stop_audio()
        if self._ducked:
            await self._duck(False)

    # -- Objekte von bluez-alsa auswerten ---------------------------------------------------

    def _evaluate(self) -> None:
        """Nach jeder Änderung bei bluez-alsa: AT-Kanal auf/zu, Sprachketten an/aus."""
        if not self._started or not self.enabled or self.bluealsa is None:
            return
        rfcomm = self._find_rfcomm()
        if rfcomm is None:
            if self._rfcomm_path:
                log.info("Freisprechen: Handy getrennt")
                self._close_link()
                self._reset_call()
                self.app.changed()
            elif self.call.problem != (self.bluealsa.problem or ""):
                self.call.problem = self.bluealsa.problem or ""
                self.app.changed()
        else:
            path, _props = rfcomm
            if path != self._rfcomm_path and not (self._open_task and not self._open_task.done()):
                failed = self._open_failed_at.get(path, 0.0)
                if time.monotonic() - failed >= OPEN_RETRY_S:
                    self._open_task = asyncio.get_running_loop().create_task(self._open_link(path))
        self._update_phone()

        wanted = self._audio_wanted()
        if wanted and not self._procs and not (self._audio_task and not self._audio_task.done()):
            addr, rate, codec = wanted
            self.call.codec = codec
            self._audio_task = asyncio.get_running_loop().create_task(self._start_audio(addr, rate))
        elif not wanted and (self._procs or self.call.audio) \
                and not (self._audio_task and not self._audio_task.done()):
            self._audio_task = asyncio.get_running_loop().create_task(self._stop_audio())

    def _find_rfcomm(self) -> tuple[str, dict] | None:
        for path, props in self.bluealsa.rfcomms():
            if str(props.get("Transport", "")).upper() == TRANSPORT:
                return path, props
        return None

    def _audio_wanted(self) -> tuple[str, int, str] | None:
        """(Adresse, Rate, Codec) des Handys, dessen HFP-HF-PCM gerade läuft – oder None."""
        for path, props in self.bluealsa.pcms():
            if str(props.get("Transport", "")).upper() != TRANSPORT or not props.get("Running"):
                continue
            addr = address_of(str(props.get("Device") or path))
            try:
                rate = int(props.get("Rate") or 8000)
            except (TypeError, ValueError):
                rate = 8000
            return addr, rate, str(props.get("Codec") or "")
        return None

    def _update_phone(self) -> None:
        path = self._rfcomm_path
        if not path:
            if self.call.phone or self.call.phone_path:
                self.call.phone = self.call.phone_path = ""
            return
        addr = address_of(path)
        alias = ""
        bluez_path = ""
        objects = getattr(getattr(self.app, "bluetooth", None), "objects", None) or {}
        for p, ifaces in objects.items():
            dev = ifaces.get("org.bluez.Device1")
            if dev is None:
                continue
            if str(dev.get("Address", "")).upper() == addr or address_of(p) == addr:
                alias = str(dev.get("Alias") or dev.get("Name") or "")
                bluez_path = p
                break
        rf = self.bluealsa.objects.get(path, {}).get(RFCOMM_IFACE, {})
        self.call.phone_path = bluez_path or str(rf.get("Device") or "")
        self.call.phone = alias or addr
        if not self.call.name and self.call.status != "idle":
            self.call.name = alias

    # -- AT-Kanal --------------------------------------------------------------------------

    async def _open_link(self, path: str) -> None:
        try:
            sock = await self.bluealsa.open_rfcomm(path)
        except Exception as exc:  # noqa: BLE001
            self._open_failed_at[path] = time.monotonic()
            self.call.problem = f"AT-Kanal zum Handy nicht geöffnet ({exc})"
            log.warning("Freisprechen: %s", self.call.problem)
            self.app.changed()
            return
        self._close_link()
        self._rfcomm_path = path
        self._sock = sock
        self._ind_names = []
        self.call.indicators = {}
        self.call.problem = ""
        self.call.linked = True
        self._update_phone()
        log.info("Freisprechen: AT-Kanal zu %s offen", self.call.phone)
        loop = asyncio.get_running_loop()
        self._reader = loop.create_task(self._read_loop(sock))
        self._init_task = loop.create_task(self._init_link())
        self.app.changed()

    def _close_link(self) -> None:
        for task in (self._reader, self._init_task):
            if task and not task.done():
                task.cancel()
        self._reader = self._init_task = None
        if self._pending and not self._pending.done():
            self._pending.set_exception(CallError("Verbindung zum Handy unterbrochen"))
        self._pending = None
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        self._sock = None
        self._rfcomm_path = ""
        self._ind_names = []
        self.call.linked = False

    async def _init_link(self) -> None:
        """Nach dem Öffnen: Anzeigen-Reihenfolge, aktuelle Werte, Rufnummernanzeige."""
        try:
            await self._command("AT+CIND=?")
            await self._command("AT+CIND?")
            reply = await self._command("AT+CLIP=1")
            if reply.startswith("ERROR"):
                log.info("Freisprechen: Handy liefert keine Rufnummern (+CLIP abgelehnt)")
        except CallError as exc:
            log.info("Freisprechen: Einrichtung des AT-Kanals abgebrochen: %s", exc)

    async def _read_loop(self, sock) -> None:
        loop = asyncio.get_running_loop()
        rest = b""
        try:
            while True:
                try:
                    data = await loop.sock_recv(sock, 4096)
                except (OSError, ValueError) as exc:
                    log.info("Freisprechen: AT-Kanal gestört (%s)", exc)
                    break
                if not data:
                    log.info("Freisprechen: Handy hat den AT-Kanal geschlossen")
                    break
                lines, rest = parse_messages(rest + data)
                for line in lines:
                    self._handle_line(line)
        except asyncio.CancelledError:
            return
        # Kanal weg, Objekt vielleicht noch da: aufräumen, nächste Änderung öffnet neu
        path = self._rfcomm_path
        self._reader = None
        self._close_link()
        self._open_failed_at[path] = time.monotonic()
        self._reset_call()
        self.app.changed()

    def _handle_line(self, line: str) -> None:
        log.debug("Handy -> %s", line)
        upper = line.upper()
        if upper == "OK" or upper.startswith("ERROR") or upper.startswith("+CME ERROR"):
            if self._pending and not self._pending.done():
                self._pending.set_result(line)
            return
        if upper.startswith("+CIND:"):
            if "(" in line:
                names = parse_cind_list(line)
                if names:
                    self._ind_names = names
                    log.debug("Freisprechen: Anzeigen %s", names)
            elif self._ind_names:
                values = parse_cind_values(line)
                self.call.indicators = dict(zip(self._ind_names, values))
                self._apply_indicators()
            return
        if upper.startswith("+CIEV:"):
            idx, val = parse_ciev(line)
            if 1 <= idx <= len(self._ind_names):
                self.call.indicators[self._ind_names[idx - 1]] = val
                self._apply_indicators()
            return
        if upper == "RING":
            if self.call.status == "idle":
                self._set_status("incoming")
            return
        if upper.startswith("+CLIP:"):
            number = parse_clip(line)
            name = parse_clip_name(line)
            changed = False
            if number and number != self.call.number:
                self.call.number = number
                changed = True
            if name and name != self.call.name:
                self.call.name = name
                changed = True
            if self.call.status == "idle":
                self._set_status("incoming")
            elif changed:
                self.app.changed()
            return
        if upper.startswith("+CCWA:"):
            log.info("Freisprechen: zweiter Anruf wartet (%s)", parse_clip(line.replace("+CCWA", "+CLIP", 1)))
            return
        # +BSIR, +VGS, +VGM, +BVRA, +BTRH … – nur protokollieren
        log.debug("Freisprechen: unbeachtet: %s", line)

    def _apply_indicators(self) -> None:
        self._set_status(status_from_indicators(self.call.indicators))

    async def _command(self, cmd: str, timeout: float = REPLY_TIMEOUT_S) -> str:
        """AT-Befehl schicken und auf OK/ERROR warten (leer bei Zeitüberschreitung)."""
        sock = self._sock
        if sock is None:
            raise CallError("Kein Handy verbunden")
        loop = asyncio.get_running_loop()
        async with self._cmd_lock:
            if self._sock is not sock:
                raise CallError("Kein Handy verbunden")
            fut = loop.create_future()
            self._pending = fut
            log.debug("-> Handy %s", cmd)
            try:
                await loop.sock_sendall(sock, (cmd + "\r").encode())
            except (OSError, ValueError) as exc:
                self._pending = None
                raise CallError(f"Senden an das Handy fehlgeschlagen ({exc})") from exc
            try:
                reply = await asyncio.wait_for(fut, timeout)
            except asyncio.TimeoutError:
                log.warning("Freisprechen: keine Antwort vom Handy auf %s", cmd)
                reply = ""
            finally:
                if self._pending is fut:
                    self._pending = None
        return str(reply).strip()

    # -- Status, Ducking, Klingeln ----------------------------------------------------------

    def _set_status(self, status: str) -> None:
        if status not in STATUSES or status == self.call.status:
            return
        old = self.call.status
        self.call.status = status
        log.info("Freisprechen: %s -> %s%s", old, status,
                 f" ({self.call.number})" if self.call.number else "")
        if status == "active":
            self.call.since = time.time()
        if status == "idle":
            self.call.since = None
            self.call.number = ""
            self.call.name = ""
        elif not self.call.name:
            self._update_phone()
        if status == "incoming" and self.ring:
            self._start_ring()
        else:
            self._stop_ring()
        if self._status_task and not self._status_task.done():
            self._status_task.cancel()
        self._status_task = asyncio.get_running_loop().create_task(self._after_status(status))
        self.app.changed()

    async def _after_status(self, status: str) -> None:
        if status == "idle":
            await self._stop_audio()
            await self._duck(False)
        else:
            await self._duck(True)

    def _reset_call(self) -> None:
        self.call.indicators = {}
        self._set_status("idle")
        self._stop_ring()
        self.call.codec = ""
        self._update_phone()

    async def _duck(self, on: bool) -> None:
        if on == self._ducked:
            return
        mixer = getattr(self.app, "mixer", None)
        duck = getattr(mixer, "duck", None)
        if duck is None:
            return
        self._ducked = on
        try:
            await duck(on)
        except Exception as exc:  # noqa: BLE001
            log.warning("Freisprechen: Musik leiser/lauter fehlgeschlagen: %s", exc)

    def _start_ring(self) -> None:
        if self._ring_task and not self._ring_task.done():
            return
        self._ring_task = asyncio.get_running_loop().create_task(self._ring_loop())

    def _stop_ring(self) -> None:
        if self._ring_task and not self._ring_task.done():
            self._ring_task.cancel()
        self._ring_task = None

    async def _ring_loop(self) -> None:
        speaker = getattr(self.app, "speaker", None)
        while self.call.status == "incoming":
            if not self.call.audio and speaker is not None:
                try:
                    await speaker.play_sound("ring.wav", self.speaker_device)
                except Exception as exc:  # noqa: BLE001
                    log.debug("Freisprechen: Klingelton: %s", exc)
            await asyncio.sleep(RING_EVERY_S)

    # -- Sprachketten -----------------------------------------------------------------------

    async def _start_audio(self, addr: str, rate: int) -> None:
        async with self._audio_lock:
            if self._procs:
                return
            arecord = os.environ.get("SOUNDPI_ARECORD", "arecord")
            aplay = os.environ.get("SOUNDPI_APLAY", "aplay")
            bt_dev = f"bluealsa:DEV={addr},PROFILE=sco"
            fmt = ["-t", "raw", "-f", "S16_LE", "-c", "1", "-r", str(int(rate))]
            down = ([arecord, "-q", "-D", bt_dev, *fmt], [aplay, "-q", "-D", self.speaker_device, *fmt])
            up = ([arecord, "-q", "-D", self.mic_device, *fmt], [aplay, "-q", "-D", bt_dev, *fmt])
            procs: list[asyncio.subprocess.Process] = []
            try:
                for src, dst in (down, up):
                    procs += await self._spawn_pipe(src, dst)
            except OSError as exc:
                for p in procs:
                    p.kill()
                self.call.problem = f"Sprachweg startet nicht ({exc})"
                log.warning("Freisprechen: %s", self.call.problem)
                self.app.changed()
                return
            self._procs = procs
            self._audio_addr = addr
            self.call.audio = True
            self.call.problem = ""
            log.info("Freisprechen: Sprachkanal zu %s offen (%d Hz, %s)", addr, rate, self.call.codec or "?")
            self._audio_watch = asyncio.get_running_loop().create_task(self._watch_audio(procs))
            self.app.changed()

    @staticmethod
    async def _spawn_pipe(src_cmd: list[str], dst_cmd: list[str]) -> list[asyncio.subprocess.Process]:
        """src_cmd | dst_cmd ohne Shell: stdout von src über eine OS-Pipe in stdin von dst."""
        env = dict(os.environ)
        env["LIBASOUND_THREAD_SAFE"] = "0"
        r, w = os.pipe()
        procs: list[asyncio.subprocess.Process] = []
        try:
            procs.append(await asyncio.create_subprocess_exec(
                *src_cmd, stdin=asyncio.subprocess.DEVNULL, stdout=w,
                stderr=asyncio.subprocess.DEVNULL, env=env))
            procs.append(await asyncio.create_subprocess_exec(
                *dst_cmd, stdin=r, stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL, env=env))
        except OSError:
            for p in procs:
                p.kill()
            raise
        finally:
            os.close(r)
            os.close(w)
        return procs

    async def _watch_audio(self, procs: list) -> None:
        """Endet ein Prozess der Kette vorzeitig, melden (die Kette wird nicht neu gestartet;
        das Handy öffnet den Sprachkanal beim nächsten Mal neu)."""
        waits = [asyncio.ensure_future(p.wait()) for p in procs]
        try:
            done, pending = await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
        except asyncio.CancelledError:
            for w in waits:
                w.cancel()
            return
        for w in pending:
            w.cancel()
        if self._procs is procs or self._procs == procs:
            codes = [p.returncode for p in procs]
            if self._audio_wanted():
                self.call.problem = f"Sprachweg abgebrochen (Rückgabewerte {codes})"
                log.warning("Freisprechen: %s", self.call.problem)
                self.app.changed()

    async def _stop_audio(self) -> None:
        async with self._audio_lock:
            procs, self._procs = self._procs, []
            if self._audio_watch and not self._audio_watch.done():
                self._audio_watch.cancel()
            self._audio_watch = None
            for p in procs:
                if p.returncode is None:
                    try:
                        p.terminate()
                    except ProcessLookupError:
                        pass
            if procs:
                try:
                    await asyncio.wait_for(asyncio.gather(*(p.wait() for p in procs), return_exceptions=True),
                                           STOP_GRACE_S)
                except asyncio.TimeoutError:
                    for p in procs:
                        if p.returncode is None:
                            p.kill()
                    await asyncio.gather(*(p.wait() for p in procs), return_exceptions=True)
                log.info("Freisprechen: Sprachkanal geschlossen")
            changed = self.call.audio
            self.call.audio = False
            self._audio_addr = ""
            if changed:
                self.app.changed()

    # -- Abfragen -----------------------------------------------------------------------------

    @property
    def in_call(self) -> bool:
        if getattr(self.app, "demo", False):
            return self._demo["status"] != "idle"
        return self.call.status != "idle"

    def snapshot(self) -> dict:
        if getattr(self.app, "demo", False):
            st = self._demo["status"]
            return {"available": True, "problem": "", "phone": "Demo-Handy", "status": st,
                    "number": self._demo["number"], "name": "Demo-Handy" if st != "idle" else "",
                    "since": self._demo.get("since"), "audio": st == "active", "codec": "mSBC",
                    "linked": True, "enabled": True, "demo": True}
        c = self.call
        ba = self.bluealsa
        available = bool(self.enabled and ba is not None and ba.available)
        problem = c.problem or ("" if available else (ba.problem if ba is not None else "bluez-alsa nicht aktiv"))
        if not self.enabled:
            problem = "abgeschaltet"
        return {"available": available, "problem": problem,
                "phone": c.phone, "status": c.status, "number": c.number, "name": c.name,
                "since": c.since, "audio": c.audio, "codec": c.codec, "linked": c.linked,
                "enabled": self.enabled}

    def state_dict(self) -> dict:
        return asdict(self.call)

    # -- Aktionen -----------------------------------------------------------------------------

    def _require_link(self) -> None:
        if not self.enabled:
            raise CallError("Freisprechen ist abgeschaltet")
        if self._sock is None:
            raise CallError("Kein Handy verbunden")

    async def answer(self) -> None:
        if getattr(self.app, "demo", False):
            if self._demo["status"] != "incoming":
                raise CallError("Kein eingehender Anruf")
            self.set_demo("active", self._demo["number"])
            return
        self._require_link()
        if self.call.status != "incoming":
            raise CallError("Kein eingehender Anruf")
        reply = await self._command("ATA")
        if reply.upper().startswith("ERROR") or reply.upper().startswith("+CME"):
            raise CallError("Das Handy hat das Annehmen abgelehnt")

    async def hangup(self) -> None:
        if getattr(self.app, "demo", False):
            if self._demo["status"] == "idle":
                raise CallError("Kein Gespräch")
            self.set_demo("idle", "")
            return
        self._require_link()
        if self.call.status == "idle":
            raise CallError("Kein Gespräch")
        reply = await self._command("AT+CHUP")
        if reply.upper().startswith("ERROR") or reply.upper().startswith("+CME"):
            raise CallError("Das Handy hat das Auflegen abgelehnt")

    async def dial(self, number: str) -> None:
        number = re.sub(r"[\s\-/().]", "", str(number or ""))
        if not NUMBER_RE.match(number):
            raise CallError("Ungültige Rufnummer")
        if getattr(self.app, "demo", False):
            if self._demo["status"] != "idle":
                raise CallError("Es läuft schon ein Gespräch")
            self.set_demo("outgoing", number)
            return
        self._require_link()
        if self.call.status != "idle":
            raise CallError("Es läuft schon ein Gespräch")
        reply = await self._command(f"ATD{number};")
        if reply.upper().startswith("ERROR") or reply.upper().startswith("+CME"):
            raise CallError("Das Handy konnte nicht wählen")
        self.call.number = number
        if self.call.status == "idle":
            # Manche Handys melden callsetup erst später – bis dahin "wählt"
            self._set_status("outgoing")

    async def redial(self) -> None:
        if getattr(self.app, "demo", False):
            if self._demo["status"] != "idle":
                raise CallError("Es läuft schon ein Gespräch")
            self.set_demo("outgoing", self._demo.get("last") or "0123456789")
            return
        self._require_link()
        if self.call.status != "idle":
            raise CallError("Es läuft schon ein Gespräch")
        reply = await self._command("AT+BLDN")
        if reply.upper().startswith("ERROR") or reply.upper().startswith("+CME"):
            raise CallError("Wahlwiederholung nicht möglich (keine letzte Nummer?)")
        if self.call.status == "idle":
            self._set_status("outgoing")

    # -- Demo -----------------------------------------------------------------------------------

    def set_demo(self, status: str, number: str = "") -> None:
        if status not in STATUSES:
            raise CallError("Unbekannter Zustand")
        if number:
            self._demo["last"] = number
        self._demo["status"] = status
        self._demo["number"] = "" if status == "idle" else (number or self._demo.get("number", ""))
        self._demo["since"] = time.time() if status == "active" else None
        self.app.changed()


# -- HTTP ------------------------------------------------------------------------------------------

handsfree_routes = web.RouteTableDef()


def _hf(request) -> Handsfree | None:
    return getattr(request.app[SOUNDPI], "handsfree", None)


async def _json(request) -> dict:
    try:
        data = await request.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _missing():
    return web.json_response({"ok": False, "message": "Freisprechen nicht eingerichtet"}, status=404)


async def _action(request, fn, *args):
    hf = _hf(request)
    if hf is None:
        return _missing()
    try:
        await fn(hf, *args)
    except CallError as exc:
        return web.json_response({"ok": False, "message": str(exc)}, status=400)
    return web.json_response({"ok": True, **hf.snapshot()})


@handsfree_routes.get("/api/call")
async def call_get(request):
    hf = _hf(request)
    if hf is None:
        return web.json_response({"available": False, "problem": "Freisprechen nicht eingerichtet",
                                  "status": "idle"})
    return web.json_response(hf.snapshot())


@handsfree_routes.post("/api/call/answer")
async def call_answer(request):
    return await _action(request, Handsfree.answer)


@handsfree_routes.post("/api/call/hangup")
async def call_hangup(request):
    return await _action(request, Handsfree.hangup)


@handsfree_routes.post("/api/call/redial")
async def call_redial(request):
    return await _action(request, Handsfree.redial)


@handsfree_routes.post("/api/call/dial")
async def call_dial(request):
    data = await _json(request)
    return await _action(request, Handsfree.dial, str(data.get("number", "")))


@handsfree_routes.post("/api/call/demo")
async def call_demo(request):
    hf = _hf(request)
    if hf is None:
        return _missing()
    if not getattr(request.app[SOUNDPI], "demo", False):
        return web.json_response({"ok": False, "message": "Nur im Demo-Modus"}, status=400)
    data = await _json(request)
    try:
        hf.set_demo(str(data.get("status", "idle")), str(data.get("number", "")))
    except CallError as exc:
        return web.json_response({"ok": False, "message": str(exc)}, status=400)
    return web.json_response({"ok": True, **hf.snapshot()})
