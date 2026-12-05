"""Tempo-Lautstärke: Kennlinie, Nachführung und der gpsd-Client gegen einen nachgebauten gpsd."""

import asyncio
import json

from soundpi.car.speed import GpsdSpeed, SpeedSource, SpeedVolume, speed_offset_db


def test_curve():
    args = (40, 0.1, 8.0)
    assert speed_offset_db(None, *args) == 0.0
    assert speed_offset_db(0, *args) == 0.0
    assert speed_offset_db(40, *args) == 0.0                  # Einsatzpunkt
    assert abs(speed_offset_db(50, *args) - 1.0) < 1e-9
    assert abs(speed_offset_db(100, *args) - 6.0) < 1e-9
    assert speed_offset_db(130, *args) == 8.0                 # gedeckelt
    assert speed_offset_db(250, *args) == 8.0
    assert speed_offset_db(100, 40, 0, 8) == 0.0              # Unsinn in der Konfiguration -> nichts
    assert speed_offset_db(100, 40, 0.1, -3) == 0.0


def test_gpsd_lines():
    seen = []
    src = GpsdSpeed()
    src.on_speed = seen.append
    src.handle_line(b'{"class":"VERSION","release":"3.25"}\n')
    src.handle_line(b'{"class":"SKY","satellites":[]}\n')
    assert seen == []
    src.handle_line(b'{"class":"TPV","mode":3,"speed":13.89}\n')       # m/s
    assert abs(seen[-1] - 50.0) < 0.01
    src.handle_line('{"class":"TPV","mode":2,"speed":0.0}')
    assert seen[-1] == 0.0
    src.handle_line(b'{"class":"TPV","mode":3,"speed":-0.3}')          # Rauschen im Stand
    assert seen[-1] == 0.0
    for line in (b'{"class":"TPV","mode":1,"speed":13.9}',             # keine Position
                 b'{"class":"TPV","mode":3}',                          # kein Tempo
                 b'{"class":"TPV","mode":3,"speed":"schnell"}',
                 b'{"class":"TPV","mode":"x","speed":3}'):
        seen.clear()
        src.handle_line(line)
        assert seen == [None], line
    seen.clear()
    src.handle_line(b"kein json\n")
    src.handle_line(b"[1, 2]\n")
    assert seen == []


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class Mixer:
    def __init__(self):
        self.offsets = []

    def set_speed_offset(self, db):
        self.offsets.append(db)


class App:
    def __init__(self, mixer=None):
        self.mixer = mixer or Mixer()
        self.kids = type("Kids", (), {"enabled": False})()


CFG = {"start_kmh": 40, "db_per_kmh": 0.1, "max_db": 8.0}


def drive(sv, clock, kmh, seconds):
    """`seconds` lang im Sekundentakt Messwerte liefern und nachführen."""
    for _ in range(seconds):
        clock.t += 1.0
        sv.on_speed(kmh)
        sv.step(1.0)


def test_slow_follow_up_and_down():
    clock = Clock()
    sv = SpeedVolume(App(), CFG, source=SpeedSource(), clock=clock)
    assert sv.kmh is None and sv.step(1.0) == 0.0
    drive(sv, clock, 120, 1)
    assert sv.kmh == 120 and sv.offset_db == 1.0              # Ziel 8 dB, aber höchstens 1 dB/s
    drive(sv, clock, 120, 3)
    assert sv.offset_db == 4.0
    drive(sv, clock, 120, 10)
    assert sv.offset_db == 8.0
    # Abbremsen: Tempo wird geglättet, die Anhebung fällt höchstens 0,5 dB/s
    before = sv.offset_db
    drive(sv, clock, 0, 1)
    assert 0 < sv.kmh < 120 and before - sv.offset_db <= 0.5 + 1e-9
    drive(sv, clock, 0, 30)
    assert sv.offset_db == 0.0 and sv.kmh < 1


def test_signal_loss_holds_then_returns_to_zero():
    clock = Clock()
    sv = SpeedVolume(App(), CFG, source=SpeedSource(), clock=clock)
    drive(sv, clock, 100, 10)
    assert sv.offset_db == 6.0
    for _ in range(20):                                       # Tunnel: 20 s kein Signal
        clock.t += 1.0
        sv.on_speed(None)
        sv.step(1.0)
    assert sv.offset_db == 6.0 and sv.kmh is not None         # gehalten
    for _ in range(15):
        clock.t += 1.0
        sv.step(1.0)
    assert sv.kmh is None and 0 < sv.offset_db < 6.0          # nach 30 s langsam zurück
    for _ in range(15):
        clock.t += 1.0
        sv.step(1.0)
    assert sv.offset_db == 0.0


def test_kids_mode_blocks_boost():
    clock = Clock()
    app = App()
    sv = SpeedVolume(app, CFG, source=SpeedSource(), clock=clock)
    app.kids.enabled = True
    drive(sv, clock, 130, 10)
    assert sv.offset_db == 0.0
    app.kids.enabled = False
    drive(sv, clock, 130, 2)
    assert sv.offset_db == 2.0


def test_apply_calls_mixer_only_on_change():
    loop = asyncio.new_event_loop()

    async def go():
        clock = Clock()
        app = App()
        sv = SpeedVolume(app, CFG, source=SpeedSource(), clock=clock)
        await sv.apply()
        await sv.apply()
        assert app.mixer.offsets == [0.0]
        drive(sv, clock, 100, 2)
        await sv.apply()
        await sv.apply()
        assert app.mixer.offsets == [0.0, 2.0]

        # asynchroner Setter geht auch
        class AsyncMixer(Mixer):
            async def set_speed_offset(self, db):
                self.offsets.append(("async", db))
        app2 = App(AsyncMixer())
        sv2 = SpeedVolume(app2, CFG, source=SpeedSource(), clock=clock)
        await sv2.apply()
        assert app2.mixer.offsets == [("async", 0.0)]

        # Mixer ohne die Methode (heutiger Stand) oder mit Fehler: kein Absturz
        app3 = App(object())
        await SpeedVolume(app3, CFG, source=SpeedSource(), clock=clock).apply()

        class Broken(Mixer):
            def set_speed_offset(self, db):
                raise RuntimeError("DSP weg")
        await SpeedVolume(App(Broken()), CFG, source=SpeedSource(), clock=clock).apply()
    loop.run_until_complete(go())
    loop.close()


def test_gpsd_client_against_fake_gpsd():
    """Echter TCP-Verkehr: WATCH wird geschickt, TPV gelesen, nach Abbruch neu verbunden."""
    loop = asyncio.new_event_loop()

    async def go():
        watches = []
        connections = []

        async def handle(reader, writer):
            connections.append(writer)
            writer.write(b'{"class":"VERSION","release":"3.25","proto_major":3}\n')
            watches.append(await reader.readline())
            writer.write(b'{"class":"DEVICES","devices":[]}\n{"class":"WATCH","enable":true}\n')
            speed = 10.0 if len(connections) == 1 else 20.0
            writer.write(json.dumps({"class": "TPV", "mode": 3, "speed": speed}).encode() + b"\n")
            await writer.drain()
            if len(connections) == 1:
                writer.close()                                # gpsd "stürzt ab"
            else:
                await reader.read()                           # offen lassen

        server = await asyncio.start_server(handle, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        seen = []
        src = GpsdSpeed("127.0.0.1", port, retry=0.05)
        src.on_speed = seen.append
        task = asyncio.create_task(src.run())
        for _ in range(300):
            if len(connections) >= 2 and 72.0 in [round(v, 3) for v in seen if v is not None]:
                break
            await asyncio.sleep(0.01)
        assert watches[0] == b'?WATCH={"enable":true,"json":true};\n' and len(watches) == 2
        values = [round(v, 3) if v is not None else None for v in seen]
        assert values == [36.0, None, 72.0]                   # 10 m/s, Verbindung weg, 20 m/s
        assert src.connected is True
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        for writer in connections:
            writer.close()
        server.close()
        await server.wait_closed()
    loop.run_until_complete(go())
    loop.close()


def test_gpsd_not_running_keeps_trying_and_speed_volume_runs():
    loop = asyncio.new_event_loop()

    async def go():
        import socket
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        app = App()
        sv = SpeedVolume(app, {**CFG, "gpsd_host": "127.0.0.1", "gpsd_port": port})
        sv.STEP = 0.02
        sv.source.retry = 0.02
        await sv.start()
        await asyncio.sleep(0.2)
        assert sv.kmh is None and app.mixer.offsets == [0.0]  # läuft, hebt nichts an
        await sv.stop()
    loop.run_until_complete(go())
    loop.close()
