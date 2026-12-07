"""BluetoothSource gegen ein nachgebautes BlueZ auf einem privaten D-Bus testen."""

import asyncio
import json
import shutil
import subprocess

import pytest

dbus_fast = pytest.importorskip("dbus_fast")
from dbus_fast import Message, MessageType, Variant  # noqa: E402
from dbus_fast.aio import MessageBus  # noqa: E402
from dbus_fast.errors import DBusError  # noqa: E402
from dbus_fast.service import PropertyAccess, ServiceInterface, dbus_property, method  # noqa: E402

from soundpi import config  # noqa: E402
from soundpi.sources.bluetooth import AGENT_PATH, BluetoothSource  # noqa: E402

pytestmark = pytest.mark.skipif(not shutil.which("dbus-daemon"), reason="dbus-daemon fehlt")

DEV = "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF"
PLAYER = DEV + "/player0"
DEV_B = "/org/bluez/hci0/dev_11_22_33_44_55_66"
DEV_C = "/org/bluez/hci0/dev_77_88_99_AA_BB_CC"


class Adapter(ServiceInterface):
    def __init__(self):
        super().__init__("org.bluez.Adapter1")
        self.p = {"Powered": False, "Alias": "x", "Discoverable": False, "Pairable": False,
                  "DiscoverableTimeout": 180, "PairableTimeout": 0}
        self.removed = []
        self.scan = []          # Protokoll: "filter:bredr", "start", "stop"
        self.scan_fail = False  # StartDiscovery schlägt fehl (z. B. Adapter kann nicht suchen)

    @method()
    def RemoveDevice(self, device: "o"):  # noqa: N802,F821
        self.removed.append(device)

    @method()
    def SetDiscoveryFilter(self, props: "a{sv}"):  # noqa: N802,F821
        self.scan.append("filter:" + str(props.get("Transport").value if "Transport" in props else "?"))

    @method()
    def StartDiscovery(self):  # noqa: N802
        if self.scan_fail:
            raise DBusError("org.bluez.Error.NotReady", "Resource Not Ready")
        self.scan.append("start")

    @method()
    def StopDiscovery(self):  # noqa: N802
        self.scan.append("stop")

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
    def __init__(self, path=DEV, calls=None, fail=0, **props):
        super().__init__("org.bluez.Device1")
        self.p = {"Alias": "Pixel 8", "Connected": True, "Paired": False, "Trusted": False, **props}
        self.disconnected = False
        self.path = path
        self.calls = calls if calls is not None else []   # gemeinsames Protokoll aller Geräte
        self.fail = fail                                   # so viele Connect()-Versuche scheitern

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
    @dbus_property(access=PropertyAccess.READ)
    def UUIDs(self) -> "as": return self.p.get("UUIDs", [])  # noqa: E704,N802,F821
    @dbus_property(access=PropertyAccess.READ)
    def Class(self) -> "u": return self.p.get("Class", 0)  # noqa: E704,N802,F821
    @dbus_property(access=PropertyAccess.READ)
    def RSSI(self) -> "n": return self.p.get("RSSI", 0)  # noqa: E704,N802,F821

    @method()
    def Disconnect(self):  # noqa: N802
        self.disconnected = True

    @method()
    def Pair(self):  # noqa: N802
        self.calls.append("pair:" + self.path)
        self.p["Paired"] = True
        self.emit_properties_changed({"Paired": True})

    @method()
    def Connect(self):  # noqa: N802
        self.calls.append(self.path)
        if self.fail:   # Handy nicht in Reichweite
            self.fail -= 1
            raise DBusError("org.bluez.Error.Failed", "br-connection-page-timeout")
        self.come_online()

    def come_online(self):
        self.p["Connected"] = True
        self.emit_properties_changed({"Connected": True})


class Player(ServiceInterface):
    def __init__(self, device=DEV, status="playing"):
        super().__init__("org.bluez.MediaPlayer1")
        self.status = status
        self.device = device
        self.calls = []

    @dbus_property(access=PropertyAccess.READ)
    def Status(self) -> "s": return self.status  # noqa: E704,N802,F821
    @dbus_property(access=PropertyAccess.READ)
    def Device(self) -> "o": return self.device  # noqa: E704,N802,F821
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

    @method()
    def Play(self):  # noqa: N802
        self.calls.append("Play")
        self.status = "playing"
        self.emit_properties_changed({"Status": "playing"})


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
    """Nur ein Platzhalter: dbus-fast beantwortet GetManagedObjects selbst (aus den deklarierten
    Eigenschaften aller exportierten Objekte) und sendet InterfacesAdded/-Removed bei export/unexport."""

    def __init__(self, objs):
        super().__init__("org.freedesktop.DBus.ObjectManager")
        self.objs = objs
        self.bus = None

    def add(self, path, ifaces):
        """Objekt nachträglich anmelden (z. B. USB-Stick eingesteckt) -> InterfacesAdded."""
        self.objs[path] = ifaces
        for iface in ifaces:
            self.bus.export(path, iface)

    def remove(self, path):
        """Objekt abmelden (z. B. USB-Stick gezogen) -> InterfacesRemoved."""
        for iface in self.objs.pop(path):
            self.bus.unexport(path, iface)


@pytest.fixture
def dbus_address():
    proc = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"],
                            stdout=subprocess.PIPE, text=True)
    address = proc.stdout.readline().strip()
    yield address
    proc.terminate()
    proc.wait()


def test_bluetooth_source(dbus_address, monkeypatch, tmp_path):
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
        cfg["general"]["data_dir"] = str(tmp_path)
        src = BluetoothSource(cfg)
        src.auto_delay = 0.1
        await src.start()
        for _ in range(50):
            if src.connected:
                break
            await asyncio.sleep(0.1)
        assert src.connected, src.status_text
        assert agents.agent == (AGENT_PATH, "NoInputNoOutput")
        # Das verbundene Handy ist als "zuletzt benutzt" gemerkt (für den nächsten Start)
        assert json.loads((tmp_path / "bluetooth.json").read_text()) == {"recent": ["AA:BB:CC:DD:EE:FF"]}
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
        # War beim Start schon ein Gerät verbunden, ruft der Pi niemanden an
        assert device.calls == []
        bus.disconnect()
        src.bus.disconnect()

    asyncio.run(go())


# -- Von selbst verbinden (bluetooth.autoconnect / autoplay) ---------------------------------

LAST_OM: list = []   # ObjectManager des zuletzt gebauten Fake-BlueZ (für InterfacesAdded/-Removed)


async def fake_bluez(address, devices, players=(), adapters=None):
    """Nachgebautes BlueZ mit mehreren Geräten; players = [(pfad, Player)], adapters = {pfad: Adapter}."""
    bus = await MessageBus(bus_address=address).connect()
    adapters = adapters if adapters is not None else {"/org/bluez/hci0": Adapter()}
    objs = {}
    for path, adapter in adapters.items():
        bus.export(path, adapter)
        objs[path] = [adapter]
    bus.export("/org/bluez", AgentManager())
    for dev in devices:
        bus.export(dev.path, dev)
        objs[dev.path] = [dev]
    for path, player in players:
        bus.export(path, player)
        objs[path] = [player]
    om = ObjectManager(objs)
    om.bus = bus
    bus.export("/", om)
    await bus.request_name("org.bluez")
    LAST_OM[:] = [om]
    return bus


async def start_source(tmp_path, **bt):
    cfg = config.load("/nonexistent")
    cfg["general"]["data_dir"] = str(tmp_path)
    cfg["bluetooth"].update(bt)
    src = BluetoothSource(cfg)
    # Zeiten wie im Betrieb (2 s, 12 s, 60 s), nur stark verkürzt
    src.auto_delay, src.auto_fast, src.auto_slow, src.autoplay_delay = 0.2, 0.15, 0.15, 0.05
    await src.start()
    for _ in range(50):
        if src.connected:
            break
        await asyncio.sleep(0.1)
    assert src.connected, src.status_text
    return src


async def until(cond, seconds=5.0):
    for _ in range(int(seconds / 0.05)):
        if cond():
            return True
        await asyncio.sleep(0.05)
    return False


def known(path, calls, **props):
    return Device(path, calls, **{"Connected": False, "Paired": True, "Trusted": True, **props})


def test_autoconnect_last_used_first(dbus_address, monkeypatch, tmp_path):
    monkeypatch.setenv("SOUNDPI_DBUS_ADDRESS", dbus_address)
    # Zuletzt benutzt wurde B; A ist ebenfalls bekannt; C ist gekoppelt, aber nicht vertraut
    (tmp_path / "bluetooth.json").write_text(json.dumps({"recent": ["11:22:33:44:55:66"]}))

    async def go():
        calls = []
        a = known(DEV, calls, fail=99, Alias="Altes Handy")       # nie in Reichweite
        b = known(DEV_B, calls, fail=2, Alias="Pixel 8")          # kommt beim dritten Versuch
        c = known(DEV_C, calls, Trusted=False, Alias="Fremd")
        player = Player(DEV_B, status="paused")
        bus = await fake_bluez(dbus_address, [a, b, c], [(DEV_B + "/player0", player)])
        src = await start_source(tmp_path, autoplay=True)
        assert src.status == "stop"

        assert await until(lambda: b.p["Connected"]), calls
        # B immer zuerst, dann A; nach dem Erfolg ist Schluss; C wurde nie angerufen
        assert calls == [DEV_B, DEV, DEV_B, DEV, DEV_B]
        assert await until(lambda: src.snapshot().get("client") == "Pixel 8")
        # Autoplay: genau ein "Play" an das frisch verbundene Handy
        assert await until(lambda: player.calls == ["Play"]), player.calls
        assert await until(lambda: src.status == "play")
        await asyncio.sleep(0.6)
        assert calls == [DEV_B, DEV, DEV_B, DEV, DEV_B] and player.calls == ["Play"]
        assert json.loads((tmp_path / "bluetooth.json").read_text())["recent"][0] == "11:22:33:44:55:66"

        # Später getrennt (z. B. am Handy): der Pi ruft nicht gleich wieder an
        b.p["Connected"] = False
        b.emit_properties_changed({"Connected": False})
        await asyncio.sleep(0.6)
        assert calls == [DEV_B, DEV, DEV_B, DEV, DEV_B]
        bus.disconnect()
        src.bus.disconnect()

    asyncio.run(go())


def test_autoconnect_remembers_new_device_and_skips_playing(dbus_address, monkeypatch, tmp_path):
    monkeypatch.setenv("SOUNDPI_DBUS_ADDRESS", dbus_address)
    (tmp_path / "bluetooth.json").write_text(json.dumps({"recent": ["AA:BB:CC:DD:EE:FF"]}))

    async def go():
        calls = []
        a = known(DEV, calls, fail=99)
        b = known(DEV_B, calls)
        player = Player(DEV_B, status="playing")       # Handy spielt schon -> kein "Play" nötig
        bus = await fake_bluez(dbus_address, [a, b], [(DEV_B + "/player0", player)])
        src = await start_source(tmp_path, autoplay=True)
        assert await until(lambda: b.p["Connected"]), calls
        assert calls == [DEV, DEV_B]                   # zuletzt benutztes (A) zuerst, dann B
        assert await until(lambda: src.recent[:1] == ["11:22:33:44:55:66"])
        assert json.loads((tmp_path / "bluetooth.json").read_text()) == {
            "recent": ["11:22:33:44:55:66", "AA:BB:CC:DD:EE:FF"]}
        await asyncio.sleep(0.4)
        assert player.calls == []

        # Vergessen entfernt das Gerät auch aus der Merkliste
        await src.forget(DEV_B)
        assert json.loads((tmp_path / "bluetooth.json").read_text()) == {"recent": ["AA:BB:CC:DD:EE:FF"]}
        bus.disconnect()
        src.bus.disconnect()

    asyncio.run(go())


def test_autoconnect_phone_connects_itself(dbus_address, monkeypatch, tmp_path):
    """Verbindet sich das Handy von selbst, hört der Pi auf zu rufen – Autoplay gilt trotzdem."""
    monkeypatch.setenv("SOUNDPI_DBUS_ADDRESS", dbus_address)

    async def go():
        calls = []
        a = known(DEV, calls, fail=99)
        b = known(DEV_B, calls, Trusted=False)         # wird vom Pi nicht angerufen
        player = Player(DEV_B, status="paused")
        bus = await fake_bluez(dbus_address, [a, b], [(DEV_B + "/player0", player)])
        src = await start_source(tmp_path, autoplay=True)
        assert await until(lambda: len(calls) >= 2)
        assert set(calls) == {DEV}
        b.come_online()
        assert await until(lambda: player.calls == ["Play"]), player.calls
        n = len(calls)
        await asyncio.sleep(0.6)
        assert len(calls) == n and player.calls == ["Play"]
        bus.disconnect()
        src.bus.disconnect()

    asyncio.run(go())


def test_autoconnect_not_while_pairing_or_disabled(dbus_address, monkeypatch, tmp_path):
    monkeypatch.setenv("SOUNDPI_DBUS_ADDRESS", dbus_address)

    async def go():
        calls = []
        a = known(DEV, calls, fail=99)
        bus = await fake_bluez(dbus_address, [a])

        # abgeschaltet: niemand wird angerufen
        off = await start_source(tmp_path / "aus", autoconnect=False)
        await asyncio.sleep(0.8)
        assert calls == [] and off._auto_task is None
        off.bus.disconnect()

        # im Kopplungsmodus ruht das Anrufen und geht danach weiter
        src = await start_source(tmp_path / "an")
        await src.set_pairing(True)
        calls.clear()
        await asyncio.sleep(0.8)
        assert calls == []
        await src.set_pairing(False)
        assert await until(lambda: len(calls) >= 2), calls
        assert not (tmp_path / "an" / "bluetooth.json").exists()   # nichts verbunden, nichts gemerkt
        bus.disconnect()
        src.bus.disconnect()

    asyncio.run(go())


def test_autoconnect_already_connected_no_autoplay(dbus_address, monkeypatch, tmp_path):
    """Startet nur der Dienst neu (z. B. nach einem Update) und das Handy ist noch verbunden,
    wird weder angerufen noch ungefragt Musik gestartet."""
    monkeypatch.setenv("SOUNDPI_DBUS_ADDRESS", dbus_address)

    async def go():
        calls = []
        a = known(DEV, calls, Connected=True)
        b = known(DEV_B, calls, fail=99)
        player = Player(DEV, status="paused")
        bus = await fake_bluez(dbus_address, [a, b], [(PLAYER, player)])
        src = await start_source(tmp_path, autoplay=True)
        await asyncio.sleep(0.9)
        assert calls == [] and player.calls == [] and src.status == "pause"
        bus.disconnect()
        src.bus.disconnect()

    asyncio.run(go())


# -- Mehrere Adapter (internes Bluetooth + USB-Stick) --------------------------------------------

HCI0, HCI1, HCI2 = "/org/bluez/hci0", "/org/bluez/hci1", "/org/bluez/hci2"
UUID_SINK = "0000110b-0000-1000-8000-00805f9b34fb"
UUID_SOURCE = "0000110a-0000-1000-8000-00805f9b34fb"
JBL = "dev_F0_F1_F2_F3_F4_F5"
PHONE = "dev_AA_BB_CC_DD_EE_FF"


def test_two_adapters(dbus_address, monkeypatch, tmp_path):
    """Zwei Funkmodule: beide an, sichtbar nur hci0, Suche auf beiden, Kopfhörer über den Stick."""
    monkeypatch.setenv("SOUNDPI_DBUS_ADDRESS", dbus_address)

    async def go():
        calls = []
        a0, a1 = Adapter(), Adapter()
        # Kopfhörer (AudioSink) und Handy (AudioSource) werden auf beiden Adaptern gefunden, ungekoppelt
        jbl0 = Device(f"{HCI0}/{JBL}", calls, Alias="JBL Tune 510BT", Connected=False, UUIDs=[UUID_SINK],
                      Class=0x240404, RSSI=-40)
        jbl1 = Device(f"{HCI1}/{JBL}", calls, Alias="JBL Tune 510BT", Connected=False, UUIDs=[UUID_SINK],
                      Class=0x240404, RSSI=-60)
        ph0 = Device(f"{HCI0}/{PHONE}", calls, Alias="Pixel 8", Connected=False, UUIDs=[UUID_SOURCE], RSSI=-70)
        ph1 = Device(f"{HCI1}/{PHONE}", calls, Alias="Pixel 8", Connected=False, UUIDs=[UUID_SOURCE], RSSI=-50)
        bus = await fake_bluez(dbus_address, [jbl0, jbl1, ph0, ph1], adapters={HCI0: a0, HCI1: a1})
        src = await start_source(tmp_path, autoconnect=False)

        # beide eingeschaltet und benannt, keiner sichtbar
        assert src.adapters == [HCI0, HCI1] and src.adapter == HCI0
        assert a0.p["Powered"] and a1.p["Powered"]
        assert a0.p["Alias"] == a1.p["Alias"] == "Soundpi"
        assert not a0.p["Discoverable"] and not a1.p["Discoverable"]
        info = src.info()
        assert [(a["id"], a["main"], a["powered"], a["name"]) for a in info["adapters"]] == \
            [("hci0", True, True, "Soundpi"), ("hci1", False, True, "Soundpi")]

        # Kopplungsmodus fürs Handy: nur der Hauptadapter wird sichtbar/koppelbar
        await src.set_pairing(True)
        assert a0.p["Discoverable"] and a0.p["Pairable"]
        assert not a1.p["Discoverable"] and not a1.p["Pairable"]
        await src.set_pairing(False)
        assert not a0.p["Discoverable"]

        # Suche läuft auf beiden Adaptern (Filter bredr), auch wenn einer nicht kann
        a1.scan_fail = True
        src.start_scan(3)
        assert await until(lambda: src.info()["scanning"])
        assert a0.scan == ["filter:bredr", "start"] and a1.scan == ["filter:bredr"]
        found = {d["name"]: d for d in src.info()["found"]}
        # jedes Gerät nur einmal; Kopfhörer über den Nebenadapter (trotz schwächerem Signal),
        # Handy über den Hauptadapter
        assert len(src.info()["found"]) == 2
        assert found["JBL Tune 510BT"]["adapter"] == "hci1" and found["JBL Tune 510BT"]["path"] == jbl1.path
        assert found["JBL Tune 510BT"]["kind"] == "speaker"
        assert found["Pixel 8"]["adapter"] == "hci0" and found["Pixel 8"]["path"] == ph0.path
        src._scan_task.cancel()
        await asyncio.sleep(0.2)
        assert a0.scan == ["filter:bredr", "start", "stop"] and a1.scan == ["filter:bredr"]
        a1.scan_fail = False

        # Koppeln geht an den Gerätepfad auf dem Stick; der Adapter steckt im Pfad
        await src.pair(jbl1.path)
        assert calls == ["pair:" + jbl1.path, jbl1.path] and jbl1.p["Trusted"] and jbl1.p["Connected"]
        devs = {d["path"]: d for d in src.info()["devices"]}
        assert devs[jbl1.path]["adapter"] == "hci1" and devs[jbl1.path]["kind"] == "speaker"
        assert jbl0.path not in devs                 # die ungekoppelte Kopie auf hci0 ist kein "Gerät"
        # Kopfhörer sind keine Quelle: kein Titel, Status bleibt "stop"
        assert src.status == "stop"

        # Entfernen: RemoveDevice beim richtigen Adapter
        await src.forget(jbl1.path)
        assert a1.removed == [jbl1.path] and a0.removed == []

        # Noch ein Stick eingesteckt: wird eingeschaltet und aufgenommen
        a2 = Adapter()
        LAST_OM[0].add(HCI2, [a2])
        assert await until(lambda: src.adapters == [HCI0, HCI1, HCI2] and a2.p["Powered"])
        assert a2.p["Alias"] == "Soundpi" and not a2.p["Discoverable"] and src.adapter == HCI0
        assert [a["id"] for a in src.info()["adapters"]] == ["hci0", "hci1", "hci2"]

        # Hauptadapter weg: der nächste übernimmt
        LAST_OM[0].remove(HCI0)
        assert await until(lambda: src.adapters == [HCI1, HCI2])
        assert src.adapter == HCI1 and src.info()["adapters"][0]["main"]
        LAST_OM[0].remove(HCI1)
        assert await until(lambda: src.adapter == HCI2)
        bus.disconnect()
        src.bus.disconnect()

    asyncio.run(go())


def test_main_adapter_from_config_and_single_adapter_found(dbus_address, monkeypatch, tmp_path):
    """bluetooth.adapter wählt den Hauptadapter; mit einem Adapter bekommt der Kopfhörer eben den."""
    monkeypatch.setenv("SOUNDPI_DBUS_ADDRESS", dbus_address)

    async def go():
        a0, a1 = Adapter(), Adapter()
        jbl0 = Device(f"{HCI0}/{JBL}", [], Alias="JBL Tune", Connected=False, UUIDs=[UUID_SINK], RSSI=-40)
        bus = await fake_bluez(dbus_address, [jbl0], adapters={HCI0: a0, HCI1: a1})
        src = await start_source(tmp_path / "a", autoconnect=False, adapter="hci1")
        assert src.adapter == HCI1 and [a["main"] for a in src.info()["adapters"]] == [False, True]
        await src.set_pairing(True)
        assert a1.p["Discoverable"] and not a0.p["Discoverable"]
        await src.set_pairing(False)
        # Gefunden nur auf hci0 (= Nebenadapter): wird so gezeigt
        src.start_scan(3)
        assert await until(lambda: src.info()["found"])
        assert src.info()["found"][0]["adapter"] == "hci0"
        src._scan_task.cancel()
        await asyncio.sleep(0.1)   # StopDiscovery noch über den offenen Bus
        src.bus.disconnect()

        # Unbekannter Wunsch-Adapter -> Rückfall auf hci0
        src = await start_source(tmp_path / "b", autoconnect=False, adapter="hci7")
        assert src.adapter == HCI0
        src.bus.disconnect()
        bus.disconnect()

        # Nur ein Adapter: Kopfhörer über diesen, Eintrag trägt trotzdem den Adapter
        a0 = Adapter()
        jbl0 = Device(f"{HCI0}/{JBL}", [], Alias="JBL Tune", Connected=False, UUIDs=[UUID_SINK], RSSI=-40)
        bus = await fake_bluez(dbus_address, [jbl0], adapters={HCI0: a0})
        src = await start_source(tmp_path / "c", autoconnect=False)
        assert len(src.info()["adapters"]) == 1
        src.start_scan(3)
        assert await until(lambda: src.info()["found"])
        assert src.info()["found"] == [{"path": jbl0.path, "name": "JBL Tune", "kind": "speaker",
                                       "rssi": -40, "adapter": "hci0"}]
        src._scan_task.cancel()
        await asyncio.sleep(0.1)
        bus.disconnect()
        src.bus.disconnect()

    asyncio.run(go())
