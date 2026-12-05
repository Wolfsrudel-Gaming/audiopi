"""Beide Hälften zusammen: Dienst soundpi-car (Fake-Pins) gegen die echten Routen und die Klasse Car.

Die anderen Tests prüfen jede Hälfte gegen einen Nachbau der anderen. Hier reden sie wirklich
über HTTP miteinander – so fiele auf, wenn sich beide Seiten über Feldnamen oder Abläufe nicht
einig wären. Echte Zeit, kurze Fristen.
"""

import asyncio
import threading
import time

from aiohttp import web

from soundpi.appkeys import SOUNDPI
from soundpi.car import gpio
from soundpi.car.api import car_routes
from soundpi.car.controller import Car
from soundpi.car.daemon import CarDaemon
from test_car_controller import FakeApp

IGN, AMP = 27, 25
COLS, ROWS = [5, 6, 26], [22, 23, 16]


def wait_for(cond, timeout, what):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return
        time.sleep(0.02)
    raise AssertionError(f"Zeit abgelaufen: {what}")


class Core(threading.Thread):
    """Die Routen von soundpi-core mit einem Stand-in für das Soundpi-Objekt, in eigenem Thread."""

    def __init__(self, tmp_path, **car_cfg):
        super().__init__(daemon=True)
        self.fake = FakeApp(tmp_path, demo=False, **car_cfg)
        self.car = self.fake.car = Car(self.fake)
        self.loop = asyncio.new_event_loop()
        self.url = ""
        self.ready = threading.Event()

    def run(self):
        asyncio.set_event_loop(self.loop)
        app = web.Application()
        app[SOUNDPI] = self.fake
        app.add_routes(car_routes)
        self.runner = web.AppRunner(app)

        async def start():
            await self.fake.player.start()
            await self.car.start()
            await self.runner.setup()
            site = web.TCPSite(self.runner, "127.0.0.1", 0)
            await site.start()
            self.url = "http://127.0.0.1:%d" % site._server.sockets[0].getsockname()[1]
        self.loop.run_until_complete(start())
        self.ready.set()
        self.loop.run_forever()

    def call(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(5)

    def stop(self):
        async def down():
            await self.car.stop()
            await self.runner.cleanup()
        self.call(down())
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.join(5)


def test_daemon_and_core_agree_on_the_protocol(tmp_path):
    car_cfg = {"ignition_debounce": 0.2, "shutdown_delay": 2, "shutdown_extend": 30,
               "amp_on_delay": 0.1, "resume": False}
    core = Core(tmp_path, **car_cfg)
    core.start()
    assert core.ready.wait(5)
    car, fake = core.car, core.fake
    cfg = fake.cfg
    cfg["car"]["steering"]["enabled"] = True
    backend = gpio.FakeBackend({IGN: 0})                # active_low: 0 = Zündung an
    daemon = CarDaemon(cfg, backend, core.url, None, amp_off_wait=0.05)
    daemon.setup()
    thread = threading.Thread(target=daemon.run, daemon=True)
    thread.start()
    try:
        # Anmelden, Zündung, Verstärker
        wait_for(lambda: car.daemon_alive and car.daemon_info.get("backend") == "fake", 5, "hello")
        assert car.daemon_info["pins"]["ignition"] == IGN and car.daemon_info["pins"]["cols"] == COLS
        wait_for(lambda: backend.level_of(AMP) == 1, 5, "Verstärker ein")
        assert car.ignition and car.driving and car.shutdown_in is None

        # Lenkstock: "lauter" kurz drücken
        before = fake.mixer.volume
        backend.close_contact(COLS[0], ROWS[0])         # "0,0" = vol_up
        time.sleep(0.1)
        backend.open_contact(COLS[0], ROWS[0])
        wait_for(lambda: fake.mixer.volume > before, 5, "Taste lauter")

        # Zündung aus -> Nachlauf erscheint im Zustand, Fahrsperre endet
        backend.set_level(IGN, 1)
        wait_for(lambda: car.shutdown_in is not None, 5, "Nachlauf")
        assert not car.ignition and not car.driving

        # "Noch an lassen" am Display -> der Dienst verlängert wirklich
        core.loop.call_soon_threadsafe(car.extend)
        wait_for(lambda: (daemon.power.remaining() or 0) > 20, 5, "Verlängerung im Dienst")
        wait_for(lambda: (car.shutdown_in or 0) > 20, 5, "Verlängerung im Zustand")

        # Zündung wieder an -> abgebrochen
        backend.set_level(IGN, 0)
        wait_for(lambda: car.ignition and car.shutdown_in is None, 5, "Abbruch")
        assert daemon.power.remaining() is None and backend.level_of(AMP) == 1

        # Zündung aus und ablaufen lassen: Verstärker aus, Core hält an und sichert, dann Poweroff
        core.call(fake.player.command("play"))
        wait_for(lambda: fake.player.snapshot().get("status") == "play", 5, "Wiedergabe")
        time.sleep(1.2)                                 # Car merkt sich einmal je Sekunde, was läuft
        backend.set_level(IGN, 1)
        wait_for(lambda: daemon.poweroff_at is not None, 10, "Poweroff")
        assert backend.level_of(AMP) == 0
        assert fake.player.snapshot().get("status") != "play" and fake.mixer.muted
        assert not car.amp_wanted()
        assert car.last and car.last["playing"] is True  # nach dem nächsten Start geht es weiter
        assert (tmp_path / "car.json").is_file()
    finally:
        daemon.stop()
        thread.join(5)
        core.stop()
    assert backend.closed and not thread.is_alive()
