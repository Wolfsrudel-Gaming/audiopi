"""Bluetooth-Empfang (A2DP) mit Titelanzeige und Steuerung (AVRCP) über BlueZ/D-Bus.

Den Ton spielt bluez-alsa (bluealsa-aplay -> ALSA "music"). Diese Quelle
- liest Titel/Interpret/Status vom Handy (org.bluez.MediaPlayer1),
- steuert Play/Pause/Weiter/Zurück,
- schaltet den Kopplungsmodus ein (sichtbar + koppelbar für ein paar Minuten),
- beantwortet Kopplungsanfragen ohne PIN (Agent "NoInputNoOutput"), aber nur im Kopplungsmodus und
- ruft nach dem Start die bekannten Handys von selbst an (bluetooth.autoconnect): BlueZ verbindet
  nach einem Kaltstart nichts von allein, und im Auto startet der Pi bei jeder Fahrt kalt,
- sucht Bluetooth-Lautsprecher/Kopfhörer im Kopplungsmodus und koppelt sie von hier aus (scan/pair);
  den Ton dorthin schickt dann btout.py (bluealsa -p a2dp-source),
- bedient mehrere Adapter (internes Pi-Bluetooth hci0 + USB-Stick hci1): alle werden eingeschaltet,
  sichtbar/koppelbar fürs Handy ist nur der Hauptadapter (bluetooth.adapter, leer = hci0), die Suche
  nach Lautsprechern läuft auf allen, und für Lautsprecher/Kopfhörer wird ein Nebenadapter bevorzugt,
  damit Handy und Kopfhörer auf getrennten Funkmodulen laufen. bluez-alsa bedient ohne -i alle Adapter.

Hinweis: bewusst ohne `from __future__ import annotations` – dbus-fast liest die
D-Bus-Signaturen aus den Typ-Annotationen der Agent-Methoden.
"""

import asyncio
import logging
import os
import time
from pathlib import Path

from ..util import read_json, write_json_atomic
from .base import Source

log = logging.getLogger(__name__)

# Dienst-UUIDs (Bluetooth SIG): Wer Ton annimmt (Lautsprecher, Kopfhörer) hat AudioSink, wer Ton
# liefert (Handy) AudioSource; HFP-AG = das Handy als Telefon
UUID_AUDIO_SINK = "0000110b-0000-1000-8000-00805f9b34fb"
UUID_AUDIO_SOURCE = "0000110a-0000-1000-8000-00805f9b34fb"
UUID_HFP_AG = "0000111f-0000-1000-8000-00805f9b34fb"
SCAN_SECONDS = 15
PAIR_TIMEOUT = 45.0
CONNECT_TIMEOUT = 30.0

try:
    from dbus_fast import BusType, Message, MessageType, Variant
    from dbus_fast.aio import MessageBus
    from dbus_fast.errors import DBusError
    from dbus_fast.service import ServiceInterface, method
except ImportError:  # pragma: no cover - nur ohne Paket
    MessageBus = None
    ServiceInterface = object

    def method(*_a, **_k):
        return lambda f: f

BLUEZ = "org.bluez"
AGENT_PATH = "/soundpi/agent"
MAX_RECENT = 8   # so viele zuletzt benutzte Geräte merken


def _unwrap(value):
    if MessageBus is not None and isinstance(value, Variant):
        value = value.value
    if isinstance(value, dict):
        return {k: _unwrap(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_unwrap(v) for v in value]
    return value


class _Agent(ServiceInterface):
    """Kopplung ohne PIN – nur erlaubt, solange der Kopplungsmodus aktiv ist."""

    def __init__(self, source: "BluetoothSource"):
        super().__init__("org.bluez.Agent1")
        self.source = source

    def _check(self, device: str) -> None:
        if device == self.source.pair_path:
            log.info("Kopplung mit %s (von uns angestoßen) angenommen", device)
            return
        if not self.source.pairing_active:
            log.info("Kopplung von %s abgelehnt (Kopplungsmodus aus)", device)
            raise DBusError("org.bluez.Error.Rejected", "Kopplungsmodus ist aus")
        log.info("Kopplung mit %s angenommen", device)

    @method()
    def Release(self):  # noqa: N802
        pass

    @method()
    def RequestPinCode(self, device: "o") -> "s":  # noqa: N802, F821
        self._check(device)
        return "0000"

    @method()
    def DisplayPinCode(self, device: "o", pincode: "s"):  # noqa: N802, F821
        pass

    @method()
    def RequestPasskey(self, device: "o") -> "u":  # noqa: N802, F821
        self._check(device)
        return 0

    @method()
    def DisplayPasskey(self, device: "o", passkey: "u", entered: "q"):  # noqa: N802, F821
        pass

    @method()
    def RequestConfirmation(self, device: "o", passkey: "u"):  # noqa: N802, F821
        self._check(device)

    @method()
    def RequestAuthorization(self, device: "o"):  # noqa: N802, F821
        self._check(device)

    @method()
    def AuthorizeService(self, device: "o", uuid: "s"):  # noqa: N802, F821
        dev = self.source.objects.get(device, {}).get("org.bluez.Device1", {})
        if not (dev.get("Trusted") or self.source.pairing_active or device == self.source.pair_path):
            raise DBusError("org.bluez.Error.Rejected", "Gerät nicht vertraut")

    @method()
    def Cancel(self):  # noqa: N802
        pass


class BluetoothSource(Source):
    id = "bluetooth"
    label = "Bluetooth"
    caps = frozenset({"play", "pause", "next", "prev", "stop", "disconnect"})

    def __init__(self, cfg: dict):
        super().__init__()
        b = cfg["bluetooth"]
        self.name = b.get("name") or cfg["general"]["name"]
        self.pair_timeout = int(b.get("pair_timeout", 120))
        self.bus = None
        self.objects: dict[str, dict[str, dict]] = {}
        # Alle Adapter-Pfade (/org/bluez/hciX, sortiert) und der Hauptadapter für Handy-Kopplung/Sichtbarkeit
        self.adapters: list[str] = []
        self.adapter: str | None = None
        self.adapter_pref = str(b.get("adapter") or "").strip()
        self.pairing_until = 0.0
        self.status_text = "nicht verfügbar"
        self._player_path: str | None = None
        self._device_path: str | None = None
        self._pair_task: asyncio.Task | None = None
        # Suche nach Lautsprechern/Kopfhörern (wir koppeln) – Zeitpunkt des Endes, 0 = aus
        self.scanning_until = 0.0
        self._scan_task: asyncio.Task | None = None
        # Gerät, das wir gerade selbst koppeln (der Agent stimmt dafür auch ohne Kopplungsmodus zu)
        self.pair_path: str | None = None
        self.on_info_change = lambda: None
        # Von selbst verbinden: gekoppelte + vertraute Geräte nach dem Start anrufen
        self.autoconnect = bool(b.get("autoconnect", True))
        self.autoplay = bool(b.get("autoplay", False))
        self.auto_delay = 2.0        # s nach "Bluetooth bereit" bis zum ersten Versuch
        self.auto_fast = 12.0        # s zwischen den Runden am Anfang ...
        self.auto_fast_for = 120.0   # ... so lange, danach
        self.auto_slow = 60.0        # s zwischen den Runden
        self.auto_timeout = 20.0     # s, die ein einzelner Verbindungsversuch dauern darf
        self.autoplay_delay = 1.5    # s nach dem Verbinden bis "Play" (Handy braucht einen Moment)
        self.autoplay_window = 20.0  # s, in denen nach dem Verbinden auf die Steuerung gewartet wird
        self._auto_task: asyncio.Task | None = None
        self._connected_event = asyncio.Event()
        self._autoplay_path: str | None = None
        self._autoplay_until = 0.0
        # Zuletzt benutzte Geräte (Adressen, neuestes zuerst) – überlebt den Neustart
        self._recent_file = Path(cfg["general"]["data_dir"]) / "bluetooth.json"
        stored = read_json(self._recent_file, {})
        recent = stored.get("recent") if isinstance(stored, dict) else None
        self.recent: list[str] = [a for a in recent if isinstance(a, str)][:MAX_RECENT] \
            if isinstance(recent, list) else []

    # -- Verbindung ------------------------------------------------------------

    async def start(self) -> None:
        if MessageBus is None:
            self.status_text = "Paket dbus-fast fehlt"
            return
        asyncio.create_task(self._run())

    async def _connect_bus(self):
        address = os.environ.get("SOUNDPI_DBUS_ADDRESS")  # nur für Tests
        if address:
            return await MessageBus(bus_address=address).connect()
        return await MessageBus(bus_type=BusType.SYSTEM).connect()

    async def _run(self) -> None:
        while True:
            try:
                self.bus = await self._connect_bus()
                self.bus.add_message_handler(self._on_message)
                await self._call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                 "AddMatch", "s", [f"type='signal',sender='{BLUEZ}'"])
                reply = await self._call(BLUEZ, "/", "org.freedesktop.DBus.ObjectManager",
                                         "GetManagedObjects")
                self.objects = {path: _unwrap(ifaces) for path, ifaces in reply.body[0].items()}
                self.adapters = sorted(p for p, i in self.objects.items() if "org.bluez.Adapter1" in i)
                self.adapter = self._pick_main()
                if not self.adapter:
                    raise RuntimeError("kein Bluetooth-Adapter")
                await self._setup_adapter()
                self.update(connected=True)
                self.status_text = "bereit"
                log.info("Bluetooth bereit (Hauptadapter %s, alle: %s)", self.adapter,
                         ", ".join(self._adapter_id(a) for a in self.adapters))
                self._refresh()
                if self.autoconnect:
                    self._auto_task = asyncio.create_task(self._autoconnect_loop())
                await self.bus.wait_for_disconnect()
            except Exception as exc:  # noqa: BLE001
                self.status_text = f"nicht verfügbar ({exc})"
                log.debug("Bluetooth: %s", exc)
            if self._auto_task:
                self._auto_task.cancel()
                self._auto_task = None
            self.update(connected=False, status="stop")
            await asyncio.sleep(15)

    async def _call(self, dest, path, iface, member, signature="", body=None):
        reply = await self.bus.call(Message(destination=dest, path=path, interface=iface,
                                            member=member, signature=signature, body=body or []))
        if reply.message_type == MessageType.ERROR:
            raise RuntimeError(f"{member}: {reply.error_name} {reply.body}")
        return reply

    async def _set(self, path, iface, prop, sig, value) -> None:
        await self._call(BLUEZ, path, "org.freedesktop.DBus.Properties", "Set", "ssv",
                         [iface, prop, Variant(sig, value)])

    # -- Adapter ------------------------------------------------------------------------

    @staticmethod
    def _adapter_id(path: str) -> str:
        """'/org/bluez/hci1' -> 'hci1'."""
        return path.rsplit("/", 1)[-1]

    def _adapter_of(self, path: str) -> str:
        """Adapter eines Geräts aus dem Objektpfad ('/org/bluez/hciX/dev_…' -> '/org/bluez/hciX')."""
        if "/dev_" in path:
            return path.rsplit("/dev_", 1)[0]
        return self.adapter or ""

    def _pick_main(self) -> str | None:
        """Hauptadapter: bluetooth.adapter (z. B. 'hci1'), sonst hci0, sonst der erste."""
        if not self.adapters:
            return None
        if self.adapter_pref:
            want = f"/org/bluez/{self.adapter_pref}"
            if want in self.adapters:
                return want
            log.warning("Bluetooth-Adapter %s nicht da – nehme %s", self.adapter_pref,
                        self._adapter_id(self.adapters[0]))
        default = "/org/bluez/hci0"
        return default if default in self.adapters else self.adapters[0]

    async def _power_adapter(self, path: str) -> None:
        """Adapter einschalten und benennen; sichtbar wird keiner von selbst (set_pairing, nur Hauptadapter)."""
        a = "org.bluez.Adapter1"
        for prop, sig, val in (("Powered", "b", True), ("Alias", "s", self.name),
                               ("Discoverable", "b", False)):
            try:
                await self._set(path, a, prop, sig, val)
                self.objects.setdefault(path, {}).setdefault(a, {})[prop] = val
            except RuntimeError as exc:
                log.warning("Bluetooth %s %s: %s", self._adapter_id(path), prop, exc)

    def _adapter_added(self, path: str) -> None:
        """USB-Stick eingesteckt: einschalten und aufnehmen; ohne Hauptadapter wird er es."""
        if path in self.adapters:
            return
        self.adapters = sorted(self.adapters + [path])
        if not self.adapter:
            self.adapter = self._pick_main()
        log.info("Bluetooth-Adapter %s dazugekommen", self._adapter_id(path))
        if self.bus:
            asyncio.create_task(self._power_adapter(path))

    def _adapter_removed(self, path: str) -> None:
        if path not in self.adapters:
            return
        self.adapters.remove(path)
        self.objects.pop(path, None)
        log.info("Bluetooth-Adapter %s entfernt", self._adapter_id(path))
        if path == self.adapter:
            self.adapter = self._pick_main()
            if self.adapter:
                log.info("Hauptadapter ist jetzt %s", self._adapter_id(self.adapter))
                if self.pairing_active:   # Sichtbarkeit auf den Nachfolger übertragen
                    asyncio.create_task(self._set_visible(self.adapter, True))

    async def _setup_adapter(self) -> None:
        for path in self.adapters:
            await self._power_adapter(path)
        try:
            self.bus.export(AGENT_PATH, _Agent(self))
            await self._call(BLUEZ, "/org/bluez", "org.bluez.AgentManager1", "RegisterAgent", "os",
                             [AGENT_PATH, "NoInputNoOutput"])
            await self._call(BLUEZ, "/org/bluez", "org.bluez.AgentManager1", "RequestDefaultAgent",
                             "o", [AGENT_PATH])
        except RuntimeError as exc:
            log.warning("Bluetooth-Agent: %s", exc)

    # -- Signale -----------------------------------------------------------------

    def _on_message(self, msg) -> None:
        if msg.message_type != MessageType.SIGNAL:
            return
        if msg.member == "PropertiesChanged" and msg.interface == "org.freedesktop.DBus.Properties":
            iface, changed, _invalid = msg.body
            props = self.objects.setdefault(msg.path, {}).setdefault(iface, {})
            changed = _unwrap(changed)
            props.update(changed)
            if iface == "org.bluez.Device1" and changed.get("Paired") and not props.get("Trusted"):
                asyncio.create_task(self._trust(msg.path))
        elif msg.member == "InterfacesAdded":
            path, ifaces = msg.body
            ifaces = _unwrap(ifaces)
            self.objects.setdefault(path, {}).update(ifaces)
            if "org.bluez.Adapter1" in ifaces:
                self._adapter_added(path)
        elif msg.member == "InterfacesRemoved":
            path, names = msg.body
            for n in names:
                self.objects.get(path, {}).pop(n, None)
            if "org.bluez.Adapter1" in names:
                self._adapter_removed(path)
        else:
            return
        self._refresh()

    async def _trust(self, path: str) -> None:
        try:
            await self._set(path, "org.bluez.Device1", "Trusted", "b", True)
            log.info("Gerät %s als vertraut gespeichert", path)
        except RuntimeError as exc:
            log.warning("Trusted setzen: %s", exc)

    # -- Zustand -----------------------------------------------------------------

    def _devices(self) -> list[tuple[str, dict]]:
        return [(p, i["org.bluez.Device1"]) for p, i in self.objects.items() if "org.bluez.Device1" in i]

    def _refresh(self) -> None:
        # Lautsprecher/Kopfhörer (Bluetooth-Ausgang, btout.py) sind keine Quelle
        connected = [(p, d) for p, d in self._devices() if d.get("Connected") and self._kind(d) != "speaker"]
        players = [(p, i["org.bluez.MediaPlayer1"]) for p, i in self.objects.items()
                   if "org.bluez.MediaPlayer1" in i]
        transports = [(p, i["org.bluez.MediaTransport1"]) for p, i in self.objects.items()
                      if "org.bluez.MediaTransport1" in i]
        player = next(((p, pl) for p, pl in players
                       if any(pl.get("Device") == dp for dp, _ in connected)), None)
        self._player_path = player[0] if player else None
        dev_path = player[1].get("Device") if player else (connected[0][0] if connected else None)
        self._device_path = dev_path
        dev = self.objects.get(dev_path, {}).get("org.bluez.Device1", {}) if dev_path else {}
        streaming = any(t.get("State") == "active" and t.get("Device") == dev_path for _, t in transports)

        if not dev_path:
            self.update(status="stop", title="", artist="", album="", cover=None, duration=0.0,
                        extra={"kind": "bluetooth"})
        else:
            pl = player[1] if player else {}
            track = pl.get("Track") or {}
            st = pl.get("Status")
            status = {"playing": "play", "paused": "pause"}.get(st) if st else None
            if status is None:
                status = "play" if streaming else "pause"
            fields = dict(status=status, title=track.get("Title", "") or "",
                          artist=track.get("Artist", "") or "", album=track.get("Album", "") or "",
                          cover=None, duration=(track.get("Duration") or 0) / 1000,
                          extra={"kind": "bluetooth", "client": dev.get("Alias") or dev.get("Name", "")})
            if "Position" in pl:
                fields["elapsed"] = (pl.get("Position") or 0) / 1000
            if not fields["title"]:
                fields["title"] = "Bluetooth-Audio" if status == "play" else ""
            self.update(**fields)
            self._remember(dev_path, dev)
            self._connected_event.set()
            self._maybe_autoplay()
        self.on_info_change()

    # -- Von selbst verbinden ----------------------------------------------------------

    @staticmethod
    def _address(path: str, dev: dict) -> str:
        """Adresse des Geräts; fehlt die Eigenschaft, steckt sie im Objektpfad (…/dev_AA_BB_…)."""
        return str(dev.get("Address") or path.rsplit("/dev_", 1)[-1].replace("_", ":"))

    def _remember(self, path: str, dev: dict) -> None:
        """Verbundenes Gerät als "zuletzt benutzt" merken (nur schreiben, wenn sich etwas ändert)."""
        address = self._address(path, dev)
        if self.recent[:1] == [address]:
            return
        self.recent = ([address] + [a for a in self.recent if a != address])[:MAX_RECENT]
        try:
            write_json_atomic(self._recent_file, {"recent": self.recent})
        except OSError as exc:
            log.warning("Bluetooth-Gerät nicht gemerkt: %s", exc)

    def _candidates(self) -> list[str]:
        """Gekoppelte + vertraute Geräte, zuletzt benutztes zuerst.

        Ohne "vertraut" würde BlueZ bei jedem Dienst nach einem Agenten fragen – und der
        eigene Agent stimmt nur im Kopplungsmodus zu.
        """
        found = [(p, self._address(p, d)) for p, d in self._devices()
                 if d.get("Paired") and d.get("Trusted") and not d.get("Blocked")]
        order = {a: n for n, a in enumerate(self.recent)}
        found.sort(key=lambda pa: (order.get(pa[1], len(order)), pa[0]))
        return [p for p, _ in found]

    def _connected_path(self) -> str | None:
        return next((p for p, d in self._devices() if d.get("Connected")), None)

    async def _autoconnect_loop(self) -> None:
        """Nach dem Start die bekannten Handys anrufen, bis eines verbunden ist.

        Anfangs alle ~12 s, nach 2 Minuten alle 60 s. Sobald ein Gerät verbunden ist (egal,
        wer angerufen hat), ist Schluss: Trennt jemand später bewusst, wird nicht dagegen
        angearbeitet; kurze Funkabrisse behandelt BlueZ selbst (ReconnectAttempts).
        """
        try:
            await asyncio.sleep(self.auto_delay)
            if self._connected_path():
                return   # war schon verbunden (z. B. Neustart nur des Dienstes): nichts anfassen
            self._connected_event.clear()
            started = time.monotonic()
            while True:
                path = self._connected_path()
                if not path and not self.pairing_active:
                    path = await self._autoconnect_round()
                if path:
                    self._arm_autoplay(path)
                    return
                pause = self.auto_fast if time.monotonic() - started < self.auto_fast_for \
                    else self.auto_slow
                try:   # früher aufwachen, wenn sich das Handy von selbst verbindet
                    await asyncio.wait_for(self._connected_event.wait(), pause)
                except asyncio.TimeoutError:
                    pass
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.warning("Bluetooth-Autoconnect beendet: %s", exc)

    async def _autoconnect_round(self) -> str | None:
        """Alle Kandidaten einmal der Reihe nach versuchen; Pfad des verbundenen Geräts oder None."""
        for path in self._candidates():
            if self._connected_path() or self.pairing_active:
                break
            try:
                await asyncio.wait_for(self._call(BLUEZ, path, "org.bluez.Device1", "Connect"),
                                       self.auto_timeout)
            except (RuntimeError, asyncio.TimeoutError) as exc:
                # Normal, solange das Handy nicht in der Nähe ist
                log.debug("Bluetooth-Autoconnect %s: %s", path, exc or "Zeitüberschreitung")
                continue
            log.info("Bluetooth: von selbst verbunden mit %s", path)
            return path
        return self._connected_path()

    def _arm_autoplay(self, path: str) -> None:
        if not self.autoplay:
            return
        self._autoplay_path = path
        self._autoplay_until = time.monotonic() + self.autoplay_window
        self._maybe_autoplay()

    def _maybe_autoplay(self) -> None:
        """Sobald die Steuerung (MediaPlayer1) des frisch verbundenen Handys da ist: Play."""
        if not self._autoplay_path:
            return
        if time.monotonic() > self._autoplay_until:
            self._autoplay_path = None
            return
        player = self.objects.get(self._player_path or "", {}).get("org.bluez.MediaPlayer1")
        if player is None or player.get("Device") != self._autoplay_path:
            return
        self._autoplay_path = None
        if player.get("Status") != "playing":
            asyncio.create_task(self._autoplay(self._player_path))

    async def _autoplay(self, player_path: str) -> None:
        await asyncio.sleep(self.autoplay_delay)
        try:
            await self._call(BLUEZ, player_path, "org.bluez.MediaPlayer1", "Play")
            log.info("Bluetooth: Wiedergabe am Handy gestartet")
        except Exception as exc:  # noqa: BLE001
            log.info("Bluetooth-Autoplay: %s", exc)

    @property
    def pairing_active(self) -> bool:
        return time.time() < self.pairing_until

    @staticmethod
    def _kind(dev: dict) -> str:
        """"speaker" (Lautsprecher/Kopfhörer: nimmt Ton an), "phone" (liefert Ton/Telefon), "other"."""
        uuids = {str(u).lower() for u in dev.get("UUIDs") or []}
        if uuids & {UUID_AUDIO_SOURCE, UUID_HFP_AG}:   # Handys bieten oft zusätzlich AudioSink an
            return "phone"
        if UUID_AUDIO_SINK in uuids:
            return "speaker"
        major = (int(dev.get("Class") or 0) >> 8) & 0x1F
        if major == 0x04:          # Hauptklasse Audio/Video (z. B. Lautsprecher ohne UUID-Liste)
            return "speaker"
        if major == 0x02:          # Telefon
            return "phone"
        return "other"

    def found(self) -> list[dict]:
        """Bei der Suche gefundene, noch nicht gekoppelte Geräte mit Namen (stärkstes Signal zuerst)."""
        best: dict[str, dict] = {}
        for p, d in self._devices():
            name = d.get("Alias") or d.get("Name")
            if d.get("Paired") or not name:
                continue
            kind = self._kind(d)
            entry = {"path": p, "name": str(name), "kind": kind, "rssi": d.get("RSSI"),
                     "adapter": self._adapter_id(self._adapter_of(p))}
            # Dasselbe Gerät auf mehreren Adaptern gefunden: einmal zeigen. Lautsprecher/Kopfhörer
            # über einen Nebenadapter (nicht den des Handys), alles andere über den Hauptadapter.
            on_main = self._adapter_of(p) == self.adapter
            rank = ((on_main if kind == "speaker" else not on_main),
                    -(entry["rssi"] if isinstance(entry["rssi"], int) else -999))
            address = self._address(p, d)
            if address not in best or rank < best[address][0]:
                best[address] = (rank, entry)
        out = [e for _, e in best.values()]
        out.sort(key=lambda x: -(x["rssi"] if isinstance(x["rssi"], int) else -999))
        return out

    def info(self) -> dict:
        devices = [{"path": p, "name": d.get("Alias") or d.get("Name") or d.get("Address", "?"),
                    "connected": bool(d.get("Connected")), "paired": bool(d.get("Paired")),
                    "kind": self._kind(d), "address": self._address(p, d),
                    "adapter": self._adapter_id(self._adapter_of(p))}
                   for p, d in self._devices() if d.get("Paired") or d.get("Connected")]
        adapters = []
        for path in self.adapters:
            a = self.objects.get(path, {}).get("org.bluez.Adapter1", {})
            adapters.append({"id": self._adapter_id(path), "path": path, "main": path == self.adapter,
                             "powered": bool(a.get("Powered")),
                             "name": str(a.get("Alias") or a.get("Name") or self._adapter_id(path))})
        scanning = time.time() < self.scanning_until
        return {"available": bool(self.connected), "status": self.status_text, "name": self.name,
                "adapters": adapters,
                "pairing": self.pairing_active,
                "pairing_left": max(0, int(self.pairing_until - time.time())),
                "devices": devices,
                "scanning": scanning,
                "scan_left": max(0, int(self.scanning_until - time.time())),
                "found": self.found() if (scanning or self.scanning_until) else [],
                "pairing_with": self.pair_path}

    # -- Lautsprecher/Kopfhörer suchen und koppeln (wir sind der Anfragende) -----------------

    def start_scan(self, seconds: int = SCAN_SECONDS) -> None:
        """Suche nach Geräten im Kopplungsmodus starten (läuft im Hintergrund, Ergebnis in info()["found"])."""
        if not self.adapters:
            raise ConnectionError("Bluetooth nicht verfügbar")
        if self._scan_task and not self._scan_task.done():
            return
        self._scan_task = asyncio.create_task(self._scan(max(3, min(60, int(seconds)))))

    async def _start_discovery(self, adapter: str) -> bool:
        a = "org.bluez.Adapter1"
        try:
            # nur klassisches Bluetooth (Lautsprecher, Kopfhörer, Handys) – kein BLE-Rauschen
            await self._call(BLUEZ, adapter, a, "SetDiscoveryFilter", "a{sv}",
                             [{"Transport": Variant("s", "bredr")}])
        except RuntimeError as exc:
            log.debug("SetDiscoveryFilter %s: %s", self._adapter_id(adapter), exc)
        try:
            await self._call(BLUEZ, adapter, a, "StartDiscovery")
        except RuntimeError as exc:
            if "InProgress" not in str(exc):
                log.warning("Bluetooth-Suche auf %s: %s", self._adapter_id(adapter), exc)
                return False
        return True

    async def _scan(self, seconds: int) -> None:
        # Auf allen Adaptern suchen – ein Fehler je Adapter wird nur protokolliert
        adapters = list(self.adapters)
        results = await asyncio.gather(*(self._start_discovery(a) for a in adapters))
        started = [a for a, ok in zip(adapters, results) if ok]
        if not started:
            self.status_text = "Suche nicht möglich (kein Adapter sucht)"
            self.on_info_change()
            return
        self.scanning_until = time.time() + seconds
        self.on_info_change()
        try:
            await asyncio.sleep(seconds)
        finally:
            self.scanning_until = 0.0001   # 0 = nie gesucht; sonst bleibt die Fundliste sichtbar
            for adapter in started:
                try:
                    await self._call(BLUEZ, adapter, "org.bluez.Adapter1", "StopDiscovery")
                except RuntimeError as exc:
                    log.debug("StopDiscovery %s: %s", self._adapter_id(adapter), exc)
            self.on_info_change()

    async def pair(self, path: str) -> None:
        """Gefundenes Gerät koppeln, als vertraut speichern und verbinden (z. B. Lautsprecher).

        Pair/Connect gehen an den Gerätepfad, der Adapter steckt darin (/org/bluez/hciX/dev_…).
        """
        if not self.adapters:
            raise ConnectionError("Bluetooth nicht verfügbar")
        dev = self.objects.get(path, {}).get("org.bluez.Device1")
        if dev is None:
            raise ConnectionError("Gerät nicht (mehr) gefunden – bitte neu suchen")
        self.pair_path = path
        self.on_info_change()
        try:
            if not dev.get("Paired"):
                try:
                    await asyncio.wait_for(self._call(BLUEZ, path, "org.bluez.Device1", "Pair"), PAIR_TIMEOUT)
                except asyncio.TimeoutError:
                    raise ConnectionError("Kopplung dauert zu lange – ist das Gerät im Kopplungsmodus?")
                except RuntimeError as exc:
                    if "AlreadyExists" not in str(exc):
                        raise ConnectionError(f"Kopplung fehlgeschlagen: {exc}")
            await self._trust(path)
            try:
                await asyncio.wait_for(self._call(BLUEZ, path, "org.bluez.Device1", "Connect"), CONNECT_TIMEOUT)
            except asyncio.TimeoutError:
                raise ConnectionError("Gekoppelt, aber Verbinden dauert zu lange")
            except RuntimeError as exc:
                if "AlreadyConnected" not in str(exc):
                    raise ConnectionError(f"Gekoppelt, aber Verbinden fehlgeschlagen: {exc}")
        finally:
            self.pair_path = None
            self.on_info_change()

    # -- Aktionen ------------------------------------------------------------------

    async def set_pairing(self, on: bool) -> None:
        """Kopplungsmodus fürs Handy – sichtbar und koppelbar ist nur der Hauptadapter."""
        if not self.adapter:
            raise ConnectionError("Bluetooth nicht verfügbar")
        if on:
            await self._set_visible(self.adapter, True)
            self.pairing_until = time.time() + self.pair_timeout
            if self._pair_task:
                self._pair_task.cancel()
            self._pair_task = asyncio.create_task(self._pairing_end())
        else:
            self.pairing_until = 0.0
            await self._set_visible(self.adapter, False)
        self.on_info_change()

    async def _set_visible(self, adapter: str, on: bool) -> None:
        a = "org.bluez.Adapter1"
        if on:
            await self._set(adapter, a, "DiscoverableTimeout", "u", self.pair_timeout)
            await self._set(adapter, a, "PairableTimeout", "u", self.pair_timeout)
            await self._set(adapter, a, "Pairable", "b", True)
        await self._set(adapter, a, "Discoverable", "b", on)

    async def _pairing_end(self) -> None:
        await asyncio.sleep(self.pair_timeout)
        self.pairing_until = 0.0
        self.on_info_change()

    async def _player(self, member: str) -> None:
        if not self._player_path:
            raise ConnectionError("Kein Bluetooth-Gerät mit Steuerung verbunden")
        await self._call(BLUEZ, self._player_path, "org.bluez.MediaPlayer1", member)

    async def play(self) -> None:
        await self._player("Play")

    async def pause(self) -> None:
        await self._player("Pause")

    async def next(self) -> None:
        await self._player("Next")

    async def prev(self) -> None:
        await self._player("Previous")

    async def stop(self) -> None:
        await self._player("Pause")

    async def disconnect(self, path: str | None = None) -> None:
        path = path or self._device_path
        if path:
            await self._call(BLUEZ, path, "org.bluez.Device1", "Disconnect")

    async def forget(self, path: str) -> None:
        dev = self.objects.get(path, {}).get("org.bluez.Device1", {})
        await self._call(BLUEZ, self._adapter_of(path), "org.bluez.Adapter1", "RemoveDevice", "o", [path])
        address = self._address(path, dev)
        if address in self.recent:
            self.recent.remove(address)
            try:
                write_json_atomic(self._recent_file, {"recent": self.recent})
            except OSError as exc:
                log.warning("Bluetooth-Geräteliste nicht gespeichert: %s", exc)
