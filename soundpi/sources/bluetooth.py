"""Bluetooth-Empfang (A2DP) mit Titelanzeige und Steuerung (AVRCP) über BlueZ/D-Bus.

Den Ton spielt bluez-alsa (bluealsa-aplay -> ALSA "music"). Diese Quelle
- liest Titel/Interpret/Status vom Handy (org.bluez.MediaPlayer1),
- steuert Play/Pause/Weiter/Zurück,
- schaltet den Kopplungsmodus ein (sichtbar + koppelbar für ein paar Minuten) und
- beantwortet Kopplungsanfragen ohne PIN (Agent "NoInputNoOutput"), aber nur im Kopplungsmodus.

Hinweis: bewusst ohne `from __future__ import annotations` – dbus-fast liest die
D-Bus-Signaturen aus den Typ-Annotationen der Agent-Methoden.
"""

import asyncio
import logging
import os
import time

from .base import Source

log = logging.getLogger(__name__)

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
        if not (dev.get("Trusted") or self.source.pairing_active):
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
        self.adapter: str | None = None
        self.pairing_until = 0.0
        self.status_text = "nicht verfügbar"
        self._player_path: str | None = None
        self._device_path: str | None = None
        self._pair_task: asyncio.Task | None = None
        self.on_info_change = lambda: None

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
                self.adapter = next((p for p, i in self.objects.items() if "org.bluez.Adapter1" in i), None)
                if not self.adapter:
                    raise RuntimeError("kein Bluetooth-Adapter")
                await self._setup_adapter()
                self.update(connected=True)
                self.status_text = "bereit"
                log.info("Bluetooth bereit (%s)", self.adapter)
                self._refresh()
                await self.bus.wait_for_disconnect()
            except Exception as exc:  # noqa: BLE001
                self.status_text = f"nicht verfügbar ({exc})"
                log.debug("Bluetooth: %s", exc)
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

    async def _setup_adapter(self) -> None:
        a = "org.bluez.Adapter1"
        for prop, sig, val in (("Powered", "b", True), ("Alias", "s", self.name),
                               ("Discoverable", "b", False)):
            try:
                await self._set(self.adapter, a, prop, sig, val)
            except RuntimeError as exc:
                log.warning("Bluetooth %s: %s", prop, exc)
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
            self.objects.setdefault(path, {}).update(_unwrap(ifaces))
        elif msg.member == "InterfacesRemoved":
            path, names = msg.body
            for n in names:
                self.objects.get(path, {}).pop(n, None)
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
        connected = [(p, d) for p, d in self._devices() if d.get("Connected")]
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
        self.on_info_change()

    @property
    def pairing_active(self) -> bool:
        return time.time() < self.pairing_until

    def info(self) -> dict:
        devices = [{"path": p, "name": d.get("Alias") or d.get("Name") or d.get("Address", "?"),
                    "connected": bool(d.get("Connected")), "paired": bool(d.get("Paired"))}
                   for p, d in self._devices() if d.get("Paired") or d.get("Connected")]
        return {"available": bool(self.connected), "status": self.status_text, "name": self.name,
                "pairing": self.pairing_active,
                "pairing_left": max(0, int(self.pairing_until - time.time())),
                "devices": devices}

    # -- Aktionen ------------------------------------------------------------------

    async def set_pairing(self, on: bool) -> None:
        if not self.adapter:
            raise ConnectionError("Bluetooth nicht verfügbar")
        a = "org.bluez.Adapter1"
        if on:
            await self._set(self.adapter, a, "DiscoverableTimeout", "u", self.pair_timeout)
            await self._set(self.adapter, a, "PairableTimeout", "u", self.pair_timeout)
            await self._set(self.adapter, a, "Pairable", "b", True)
            await self._set(self.adapter, a, "Discoverable", "b", True)
            self.pairing_until = time.time() + self.pair_timeout
            if self._pair_task:
                self._pair_task.cancel()
            self._pair_task = asyncio.create_task(self._pairing_end())
        else:
            self.pairing_until = 0.0
            await self._set(self.adapter, a, "Discoverable", "b", False)
        self.on_info_change()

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
        await self._call(BLUEZ, self.adapter, "org.bluez.Adapter1", "RemoveDevice", "o", [path])
