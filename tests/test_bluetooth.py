"""BluetoothSource gegen ein nachgebautes BlueZ auf einem privaten D-Bus testen."""

import asyncio
import shutil
import subprocess

import pytest

dbus_fast = pytest.importorskip("dbus_fast")
from dbus_fast import Message, MessageType, Variant  # noqa: E402
from dbus_fast.aio import MessageBus  # noqa: E402
from dbus_fast.service import PropertyAccess, ServiceInterface, dbus_property, method  # noqa: E402

from soundpi import config  # noqa: E402
from soundpi.sources.bluetooth import AGENT_PATH, BluetoothSource  # noqa: E402

pytestmark = pytest.mark.skipif(not shutil.which("dbus-daemon"), reason="dbus-daemon fehlt")

DEV = "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF"
PLAYER = DEV + "/player0"


class Adapter(ServiceInterface):
    def __init__(self):
        super().__init__("org.bluez.Adapter1")
        self.p = {"Powered": False, "Alias": "x", "Discoverable": False, "Pairable": False,
                  "DiscoverableTimeout": 180, "PairableTimeout": 0}

    @dbus_property()
    def Powered(self) -> "b": return self.p["Powered"]  # noqa: E704,N802,F821
    @Powered.setter
    def Powered(self, v: "b"): self.p["Powered"] = v  # noqa: E704,N802,F821,F811
    @dbus_property()
    def Alias(self) -> "s": return self.p["Alias"]  # noqa: E704,N802,F821
    @Alias.setter
    def Alias(self, v: "s"): self.p["Alias"] = v  # noqa: E704,N802,F821,F811
    @dbus_property()
    def Discoverable(self) -> "b": return self.p["Discoverable"]  # noqa: E704,N802,F821
    @Discoverable.setter
    def Discoverable(self, v: "b"): self.p["Discoverable"] = v  # noqa: E704,N802,F821,F811
    @dbus_property()
    def Pairable(self) -> "b": return self.p["Pairable"]  # noqa: E704,N802,F821
    @Pairable.setter
    def Pairable(self, v: "b"): self.p["Pairable"] = v  # noqa: E704,N802,F821,F811
    @dbus_property()
    def DiscoverableTimeout(self) -> "u": return self.p["DiscoverableTimeout"]  # noqa: E704,N802,F821
    @DiscoverableTimeout.setter
    def DiscoverableTimeout(self, v: "u"): self.p["DiscoverableTimeout"] = v  # noqa: E704,N802,F821,F811
    @dbus_property()
    def PairableTimeout(self) -> "u": return self.p["PairableTimeout"]  # noqa: E704,N802,F821
    @PairableTimeout.setter
    def PairableTimeout(self, v: "u"): self.p["PairableTimeout"] = v  # noqa: E704,N802,F821,F811


class Device(ServiceInterface):
    def __init__(self):
        super().__init__("org.bluez.Device1")
        self.p = {"Alias": "Pixel 8", "Connected": True, "Paired": False, "Trusted": False}
        self.disconnected = False

    @dbus_property(access=PropertyAccess.READ)
    def Alias(self) -> "s": return self.p["Alias"]  # noqa: E704,N802,F821
    @dbus_property(access=PropertyAccess.READ)
    def Connected(self) -> "b": return self.p["Connected"]  # noqa: E704,N802,F821
    @dbus_property(access=PropertyAccess.READ)
    def Paired(self) -> "b": return self.p["Paired"]  # noqa: E704,N802,F821
    @dbus_property()
    def Trusted(self) -> "b": return self.p["Trusted"]  # noqa: E704,N802,F821
    @Trusted.setter
    def Trusted(self, v: "b"): self.p["Trusted"] = v  # noqa: E704,N802,F821,F811

    @method()
    def Disconnect(self):  # noqa: N802
        self.disconnected = True


class Player(ServiceInterface):
    def __init__(self):
        super().__init__("org.bluez.MediaPlayer1")
        self.status = "playing"
        self.calls = []

    @dbus_property(access=PropertyAccess.READ)
    def Status(self) -> "s": return self.status  # noqa: E704,N802,F821
    @dbus_property(access=PropertyAccess.READ)
    def Device(self) -> "o": return DEV  # noqa: E704,N802,F821
    @dbus_property(access=PropertyAccess.READ)
    def Position(self) -> "u": return 30000  # noqa: E704,N802,F821
    @dbus_property(access=PropertyAccess.READ)
    def Track(self) -> "a{sv}":  # noqa: N802,F821
        return {"Title": Variant("s", "Blinding Lights"), "Artist": Variant("s", "The Weeknd"),
                "Album": Variant("s", "After Hours"), "Duration": Variant("u", 200000)}

    @method()
    def Pause(self):  # noqa: N802
        self.calls.append("Pause")
        self.status = "paused"
        self.emit_properties_changed({"Status": "paused"})

    @method()
    def Next(self):  # noqa: N802
        self.calls.append("Next")


class AgentManager(ServiceInterface):
    def __init__(self):
        super().__init__("org.bluez.AgentManager1")
        self.agent = None

    @method()
    def RegisterAgent(self, agent: "o", capability: "s"):  # noqa: N802,F821
        self.agent = (agent, capability)

    @method()
    def RequestDefaultAgent(self, agent: "o"):  # noqa: N802,F821
        pass


class ObjectManager(ServiceInterface):
    def __init__(self, objs):
        super().__init__("org.freedesktop.DBus.ObjectManager")
        self.objs = objs

    @method()
    def GetManagedObjects(self) -> "a{oa{sa{sv}}}":  # noqa: N802,F821
        out = {}
        for path, ifaces in self.objs.items():
            out[path] = {}
            for iface in ifaces:
                props = {}
                for name in iface.p if hasattr(iface, "p") else []:
                    v = iface.p[name]
                    props[name] = Variant("b" if isinstance(v, bool) else "u" if isinstance(v, int) else "s", v)
                if isinstance(iface, Player):
                    props = {"Status": Variant("s", iface.status), "Device": Variant("o", DEV),
                             "Track": Variant("a{sv}", iface.Track), "Position": Variant("u", 30000)}
                out[path][iface.name] = props
        return out


@pytest.fixture
def dbus_address():
    proc = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"],
                            stdout=subprocess.PIPE, text=True)
    address = proc.stdout.readline().strip()
    yield address
    proc.terminate()
    proc.wait()


def test_bluetooth_source(dbus_address, monkeypatch):
    monkeypatch.setenv("SOUNDPI_DBUS_ADDRESS", dbus_address)

    async def go():
        bus = await MessageBus(bus_address=dbus_address).connect()
        adapter, device, player, agents = Adapter(), Device(), Player(), AgentManager()
        bus.export("/org/bluez/hci0", adapter)
        bus.export(DEV, device)
        bus.export(PLAYER, player)
        bus.export("/org/bluez", agents)
        bus.export("/", ObjectManager({"/org/bluez/hci0": [adapter], DEV: [device], PLAYER: [player]}))
        await bus.request_name("org.bluez")

        cfg = config.load("/nonexistent")
        src = BluetoothSource(cfg)
        await src.start()
        for _ in range(50):
            if src.connected:
                break
            await asyncio.sleep(0.1)
        assert src.connected, src.status_text
        assert agents.agent == (AGENT_PATH, "NoInputNoOutput")
        assert adapter.p["Alias"] == "Soundpi" and adapter.p["Powered"]

        # Titel vom Handy
        snap = src.snapshot()
        assert (snap["status"], snap["title"], snap["artist"], snap["client"]) == \
            ("play", "Blinding Lights", "The Weeknd", "Pixel 8")
        assert snap["duration"] == 200.0

        # Steuerung + Statuswechsel per Signal
        await src.pause()
        await asyncio.sleep(0.2)
        assert player.calls == ["Pause"] and src.status == "pause"

        # Agent: Kopplung nur im Kopplungsmodus
        agent_call = Message(destination=bus.unique_name and src.bus.unique_name, path=AGENT_PATH,
                             interface="org.bluez.Agent1", member="RequestConfirmation",
                             signature="ou", body=[DEV, 123456])
        reply = await bus.call(agent_call)
        assert reply.message_type == MessageType.ERROR and reply.error_name == "org.bluez.Error.Rejected"
        await src.set_pairing(True)
        assert adapter.p["Discoverable"] and adapter.p["Pairable"] and src.info()["pairing"]
        reply = await bus.call(agent_call)
        assert reply.message_type == MessageType.METHOD_RETURN

        # Nach dem Koppeln wird das Gerät als vertraut gespeichert
        device.p["Paired"] = True
        device.emit_properties_changed({"Paired": True})
        await asyncio.sleep(0.3)
        assert device.p["Trusted"] is True

        await src.disconnect()
        assert device.disconnected
        info = src.info()
        assert info["devices"][0]["name"] == "Pixel 8"
        bus.disconnect()
        src.bus.disconnect()

    asyncio.run(go())
