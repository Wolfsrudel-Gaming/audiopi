"""Verbindung zu bluez-alsa (Dienst `org.bluealsa` auf dem System-D-Bus).

bluez-alsa stellt je verbundenem Bluetooth-Gerät Objekte bereit:

  /org/bluealsa/hciX/dev_AA_BB_CC_DD_EE_FF/<typ>/<richtung>   org.bluealsa.PCM1
      typ: a2dpsrc | a2dpsnk | hfphf | hfpag | hsphs | hspag; richtung: sink | source
      Eigenschaften: Device (BlueZ-Pfad), Transport ("A2DP-source", "HFP-HF" …), Mode
      ("sink" = wir spielen hinein, "source" = wir nehmen auf), Running, Rate, Channels,
      Format, Codec, Volume, SoftVolume
  /org/bluealsa/hciX/dev_…/rfcomm                                  org.bluealsa.RFCOMM1
      Eigenschaften: Transport ("HFP-HF" …), Features, Battery; Methode Open() liefert
      einen Socket, über den AT-Befehle zum Handy gehen (Freisprechen).

Dieses Modul beobachtet die Objekte (ObjectManager + Signale), setzt Lautstärken und öffnet
den RFCOMM-Kanal. Genutzt von `handsfree.py` (Telefon) und `btout.py` (Bluetooth-Ausgang).
Ohne bluez-alsa oder ohne dbus-fast bleibt `available` False – nichts bricht.

Hinweis: bewusst ohne `from __future__ import annotations` (dbus-fast liest Signaturen).
"""

import asyncio
import logging
import os
import socket
from typing import Callable

log = logging.getLogger(__name__)

try:
    from dbus_fast import BusType, Message, MessageType, Variant
    from dbus_fast.aio import MessageBus
except ImportError:  # pragma: no cover - nur ohne Paket
    MessageBus = None

SERVICE = "org.bluealsa"
ROOT = "/org/bluealsa"
PCM_IFACE = "org.bluealsa.PCM1"
RFCOMM_IFACE = "org.bluealsa.RFCOMM1"
PROPS_IFACE = "org.freedesktop.DBus.Properties"
RETRY_S = 10.0


def _unwrap(value):
    if MessageBus is not None and isinstance(value, Variant):
        value = value.value
    if isinstance(value, dict):
        return {k: _unwrap(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_unwrap(v) for v in value]
    return value


def address_of(bluez_path: str) -> str:
    """BlueZ-Gerätepfad (…/dev_AA_BB_CC_DD_EE_FF[/…]) -> "AA:BB:CC:DD:EE:FF"."""
    part = bluez_path.split("/dev_", 1)[-1].split("/", 1)[0]
    return part.replace("_", ":").upper()


def volume_word(percent: int, channels: int, maximum: int) -> int:
    """Lautstärke als 16-Bit-Wort von bluez-alsa: je Kanal ein Byte (Bit 7 = stumm).

    A2DP: 0–127, SCO: 0–15. Bei zwei Kanälen steht links im oberen Byte.
    """
    level = round(max(0, min(100, int(percent))) * maximum / 100)
    return (level << 8) | level if channels >= 2 else level


class Bluealsa:
    def __init__(self, on_change: Callable[[], None] = lambda: None):
        self.on_change = on_change
        self.bus = None
        self.objects: dict[str, dict[str, dict]] = {}
        self.available = False
        self.problem = "nicht verbunden"
        self._task: asyncio.Task | None = None
        self._ready = asyncio.Event()

    # -- Lebenszyklus --------------------------------------------------------------

    async def start(self) -> None:
        if MessageBus is None:
            self.problem = "Paket dbus-fast fehlt"
            return
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            self._task = None
        if self.bus:
            try:
                self.bus.disconnect()
            except Exception:  # noqa: BLE001
                pass
            self.bus = None
        self.available = False

    async def _connect_bus(self):
        address = os.environ.get("SOUNDPI_DBUS_ADDRESS")  # nur für Tests
        if address:
            return await MessageBus(bus_address=address, negotiate_unix_fd=True).connect()
        return await MessageBus(bus_type=BusType.SYSTEM, negotiate_unix_fd=True).connect()

    async def _run(self) -> None:
        while True:
            try:
                self.bus = await self._connect_bus()
                self.bus.add_message_handler(self._on_message)
                await self._call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                 "AddMatch", "s", [f"type='signal',sender='{SERVICE}'"])
                reply = await self._call(SERVICE, ROOT, "org.freedesktop.DBus.ObjectManager",
                                         "GetManagedObjects")
                self.objects = {path: _unwrap(ifaces) for path, ifaces in reply.body[0].items()}
                self.available = True
                self.problem = ""
                self._ready.set()
                log.info("bluez-alsa verbunden (%d Objekte)", len(self.objects))
                self.on_change()
                await self.bus.wait_for_disconnect()
                self.problem = "Verbindung verloren"
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                self.problem = f"bluez-alsa nicht erreichbar ({exc})"
                log.debug("bluez-alsa: %s", exc)
            self.available = False
            self._ready.clear()
            self.objects = {}
            self.on_change()
            await asyncio.sleep(RETRY_S)

    async def wait_ready(self, timeout: float) -> bool:
        try:
            await asyncio.wait_for(self._ready.wait(), timeout)
            return True
        except asyncio.TimeoutError:
            return False

    # -- D-Bus-Hilfen ----------------------------------------------------------------

    async def _call(self, dest, path, iface, member, signature="", body=None):
        reply = await self.bus.call(Message(destination=dest, path=path, interface=iface,
                                            member=member, signature=signature, body=body or []))
        if reply.message_type == MessageType.ERROR:
            raise RuntimeError(f"{member}: {reply.error_name} {reply.body}")
        return reply

    def _on_message(self, msg) -> None:
        if msg.message_type != MessageType.SIGNAL:
            return
        if msg.member == "PropertiesChanged" and msg.interface == PROPS_IFACE:
            iface, changed, _invalid = msg.body
            self.objects.setdefault(msg.path, {}).setdefault(iface, {}).update(_unwrap(changed))
        elif msg.member == "InterfacesAdded":
            path, ifaces = msg.body
            self.objects.setdefault(path, {}).update(_unwrap(ifaces))
        elif msg.member == "InterfacesRemoved":
            path, names = msg.body
            for n in names:
                self.objects.get(path, {}).pop(n, None)
            if not self.objects.get(path):
                self.objects.pop(path, None)
        else:
            return
        self.on_change()

    # -- Objekte ------------------------------------------------------------------------

    def pcms(self) -> list[tuple[str, dict]]:
        return [(p, i[PCM_IFACE]) for p, i in self.objects.items() if PCM_IFACE in i]

    def rfcomms(self) -> list[tuple[str, dict]]:
        return [(p, i[RFCOMM_IFACE]) for p, i in self.objects.items() if RFCOMM_IFACE in i]

    def pcm_for(self, device: str, transport: str, mode: str) -> tuple[str, dict] | None:
        """PCM eines Geräts: device = BlueZ-Pfad oder Adresse, transport z. B. "HFP-HF"
        oder "A2DP-source", mode "sink"/"source"."""
        want = address_of(device) if device else ""
        for path, props in self.pcms():
            if (not want or address_of(str(props.get("Device", path))) == want) \
                    and str(props.get("Transport", "")).lower() == transport.lower() \
                    and str(props.get("Mode", "")).lower() == mode.lower():
                return path, props
        return None

    def rfcomm_for(self, device: str) -> tuple[str, dict] | None:
        want = address_of(device)
        for path, props in self.rfcomms():
            if address_of(path) == want:
                return path, props
        return None

    # -- Aktionen -------------------------------------------------------------------------

    async def set_volume(self, pcm_path: str, percent: int, muted: bool = False) -> None:
        props = self.objects.get(pcm_path, {}).get(PCM_IFACE, {})
        channels = int(props.get("Channels", 2) or 2)
        maximum = 15 if str(props.get("Transport", "")).upper().startswith(("HFP", "HSP")) else 127
        word = volume_word(0 if muted else percent, channels, maximum)
        if muted:
            word |= 0x8080 if channels >= 2 else 0x80
        await self._call(SERVICE, pcm_path, PROPS_IFACE, "Set", "ssv",
                         [PCM_IFACE, "Volume", Variant("q", word)])

    async def open_rfcomm(self, path: str) -> socket.socket:
        """AT-Kanal zum Handy öffnen (SOCK_SEQPACKET). Nur ein Nutzer gleichzeitig."""
        reply = await self._call(SERVICE, path, RFCOMM_IFACE, "Open")
        fds = list(getattr(reply, "unix_fds", []) or [])
        if not fds:
            raise RuntimeError("Open: kein Dateideskriptor erhalten")
        fd = fds[0]
        sock = socket.socket(fileno=os.dup(fd))
        try:
            os.close(fd)
        except OSError:
            pass
        sock.setblocking(False)
        return sock
