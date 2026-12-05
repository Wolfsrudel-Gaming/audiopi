"""Dienst soundpi-car mit künstlicher Uhr und nachgebauter Core-Verbindung – Grenzfälle.

Anders als ``test_car_daemon.py`` (echte Threads, echte Zeit, echtes HTTP) wird hier ``tick()``
von Hand aufgerufen. So lassen sich die Augenblicke treffen, in denen im Auto etwas schiefgehen
kann: Zündung kommt mitten im Abschalten zurück, Dienst startet im Nachlauf neu, Pin belegt …
"""

import logging
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from soundpi import config
from soundpi.car import daemon as daemon_mod
from soundpi.car import gpio
from soundpi.car.daemon import CarDaemon
from soundpi.car.power import COUNTDOWN, ON, POWEROFF

REPO = Path(__file__).resolve().parent.parent
IGN, AMP, HOLD = 27, 25, 24


class StubLink:
    """Steht für CoreLink: merkt sich Ereignisse, antwortet sofort."""

    def __init__(self):
        self.amp = False
        self.shutdown_delay = None
        self.last_ok = None
        self.reconnected = threading.Event()
        self.sent: list[dict] = []
        self.extend = 0
        self.on_flush = None
        self.flush_ok = True

    def start(self):
        pass

    def stop(self):
        pass

    def send(self, event):
        self.sent.append(event)

    def take_extend(self):
        value, self.extend = self.extend, 0
        return value

    def flush(self, timeout):
        if self.on_flush:
            self.on_flush()
        return self.flush_ok

    def types(self):
        return [e["type"] for e in self.sent]


class Backend(gpio.FakeBackend):
    """Fake-Backend, bei dem sich einzelne Zugriffe gezielt stören lassen."""

    def __init__(self):
        super().__init__()
        self.fail_read: set[int] = set()
        self.fail_output: set[int] = set()
        self.fail_write: set[int] = set()

    def read(self, pin):
        if pin in self.fail_read:
            raise gpio.GpioError(f"GPIO {pin} nicht lesbar (Test)")
        return super().read(pin)

    def write(self, pin, level):
        if pin in self.fail_write:
            raise gpio.GpioError(f"GPIO {pin} nicht schreibbar (Test)")
        super().write(pin, level)

    def setup_output(self, pin, level=0):
        if pin in self.fail_output:
            raise gpio.GpioError(f"GPIO {pin} belegt (Test)")
        super().setup_output(pin, level)


class Sim:
    def __init__(self, ignition=True, setup=True, **car):
        self.t = 1000.0
        self.backend = Backend()
        self.link = StubLink()
        self.sleeps: list[float] = []
        self.on_sleep = None
        cfg = config.defaults("car")
        cfg["car"].update({"ignition_debounce": 3.0, "shutdown_delay": 30, "amp_on_delay": 1.0, **car})
        # poweroff_cmd=None: das Kommando wird nur vermerkt (daemon.poweroff_at)
        self.daemon = CarDaemon(cfg, self.backend, "http://unbenutzt", None, clock=lambda: self.t,
                                sleep=self._sleep, link=self.link, amp_off_wait=0.3)
        self.ignition(ignition)
        if setup:
            self.daemon.setup()

    def _sleep(self, seconds):
        self.sleeps.append(seconds)
        self.t += seconds
        if self.on_sleep:
            self.on_sleep()

    def ignition(self, on):
        self.backend.set_level(IGN, 0 if on else 1)      # active_low: 0 = an

    def core_alive(self, amp=True):
        self.link.amp, self.link.last_ok = amp, self.t

    def run(self, seconds, core=True):
        for _ in range(round(seconds * 10)):
            self.t += 0.1
            if core:
                self.link.last_ok = self.t
            self.daemon.tick(self.t)

    @property
    def amp(self):
        return self.backend.level_of(AMP)

    @property
    def powered_off(self):
        return self.daemon.poweroff_at is not None

    def to_last_tick_before_poweroff(self):
        """Zündung aus und bis kurz vor Ablauf des Nachlaufs laufen lassen."""
        self.ignition(False)
        self.run(3.5)
        assert self.daemon.power.state == COUNTDOWN
        self.t = self.daemon.power.deadline - 0.05


def test_normal_shutdown_order_amp_then_wait_then_core_then_command():
    sim = Sim()
    sim.core_alive()
    sim.run(2)
    assert sim.amp == 1
    seen = []
    sim.on_sleep = lambda: seen.append((sim.amp, "poweroff" in sim.link.types(), sim.powered_off))
    sim.link.on_flush = lambda: seen.append(("flush", "poweroff" in sim.link.types(), sim.powered_off))
    sim.to_last_tick_before_poweroff()
    sim.run(0.2)
    # 1. Verstärker aus, 2. warten (Core weiß noch nichts, Musik läuft in den stummen Verstärker),
    # 3. Core benachrichtigen und auf die Antwort warten, 4. erst dann das Kommando
    assert seen == [(0, False, False), ("flush", True, False)]
    assert sim.sleeps == [0.3]
    assert sim.powered_off and sim.link.types().count("poweroff") == 1
    sim.core_alive(amp=True)
    sim.run(5)
    assert sim.amp == 0                                 # bleibt aus, egal was der Core sagt
    assert AMP in sim.backend.modes and sim.backend.writes[-1] == (AMP, 0)


def test_ignition_back_while_amp_mutes_aborts_without_bothering_the_core():
    sim = Sim()
    sim.core_alive()
    sim.run(2)
    sim.on_sleep = lambda: sim.ignition(True)           # Schlüssel in den 0,3 s wieder gedreht
    sim.to_last_tick_before_poweroff()
    sim.run(0.1)
    assert not sim.powered_off and "poweroff" not in sim.link.types()
    assert sim.amp == 0
    sim.on_sleep = None
    sim.run(0.3)
    assert sim.daemon.power.state == ON
    assert sim.link.sent[-1] == {"type": "ignition", "on": True}
    sim.run(1.0)
    assert sim.amp == 1                                 # nach amp_on_delay spielt es weiter
    sim.run(120)
    assert not sim.powered_off


def test_ignition_back_while_core_saves_aborts_too():
    sim = Sim()
    sim.core_alive()
    sim.run(2)
    sim.link.on_flush = lambda: sim.ignition(True)
    sim.to_last_tick_before_poweroff()
    sim.run(0.1)
    assert "poweroff" in sim.link.types() and not sim.powered_off
    sim.run(0.3)
    # Der Core hat schon angehalten und stummgeschaltet – "ignition on" hebt das dort wieder auf
    assert sim.link.sent[-1] == {"type": "ignition", "on": True}
    assert sim.daemon.power.state == ON
    sim.run(120)
    assert not sim.powered_off


def test_noise_at_the_last_look_only_costs_one_more_delay():
    """Der letzte Blick liest einmal fälschlich "an": kein Hängenbleiben, neuer Nachlauf, aus."""
    sim = Sim()
    sim.core_alive()
    sim.run(2)

    def spike():
        sim.ignition(True)
        sim.on_sleep = None

    sim.on_sleep = spike
    sim.to_last_tick_before_poweroff()
    sim.run(0.1)
    assert not sim.powered_off
    sim.ignition(False)                                 # war nur eine Störung
    sim.run(0.2)
    assert sim.daemon.power.state == COUNTDOWN
    assert sim.link.sent[-1] == {"type": "shutdown", "in": 30}
    sim.run(31)
    assert sim.powered_off and sim.amp == 0


def test_unreadable_ignition_at_the_last_look_still_powers_off():
    sim = Sim()
    sim.run(2)
    sim.on_sleep = lambda: sim.backend.fail_read.add(IGN)
    sim.to_last_tick_before_poweroff()
    sim.run(0.1)
    assert sim.powered_off


def test_core_not_confirming_poweroff_does_not_stop_the_shutdown():
    sim = Sim()
    sim.core_alive()
    sim.run(2)
    sim.link.flush_ok = False
    sim.to_last_tick_before_poweroff()
    sim.run(0.1)
    assert sim.powered_off


def test_cranking_flicker_never_starts_a_countdown():
    sim = Sim()
    sim.core_alive()
    sim.run(2)
    for _ in range(5):                                  # Anlasser: 2,5 s weg, 1 s da
        sim.ignition(False)
        sim.run(2.5)
        sim.ignition(True)
        sim.run(1.0)
    assert sim.daemon.power.state == ON and sim.amp == 1
    assert "shutdown" not in sim.link.types() and sim.link.types().count("ignition") == 1


def test_restart_in_the_middle_of_the_countdown_powers_off_after_the_grace_period():
    sim = Sim()
    sim.run(2)
    sim.ignition(False)
    sim.run(10)
    assert sim.daemon.power.state == COUNTDOWN
    sim.daemon.close()                                  # systemctl restart soundpi-car
    new = Sim(ignition=False)
    assert new.backend.writes[0] == (AMP, 0)            # beim Start sofort wieder "aus"
    new.run(0.1)
    assert new.link.sent[-1] == {"type": "shutdown", "in": 300}
    new.run(299)
    assert not new.powered_off
    new.run(2)
    assert new.powered_off


def test_swapped_polarity_does_not_shut_down_30_seconds_after_boot(caplog):
    """ignition_active_low falsch: bei laufendem Motor liest der Dienst "aus"."""
    sim = Sim(ignition_active_low=False)
    sim.backend.set_level(IGN, 0)                       # Optokoppler zieht auf LOW = Zündung an
    with caplog.at_level(logging.WARNING, logger="soundpi.car"):
        sim.run(60)
    assert not sim.powered_off and sim.daemon.power.state == COUNTDOWN
    assert "nie an" in caplog.text                      # deutlicher Hinweis im Protokoll
    sim.run(250)
    assert sim.powered_off


def test_failed_poweroff_is_retried_until_the_pi_is_off(monkeypatch):
    sim = Sim()
    sim.run(2)
    sim.ignition(False)
    sim.run(34)
    first = sim.daemon.poweroff_at
    assert first is not None
    sim.run(daemon_mod.POWEROFF_RETRY - 5)
    assert sim.daemon.poweroff_at == first
    sim.run(10)
    assert sim.daemon.poweroff_at > first               # neuer Versuch
    assert sim.daemon.power.state == POWEROFF and sim.amp == 0


def test_failed_poweroff_and_ignition_back_returns_to_normal():
    sim = Sim()
    sim.core_alive()
    sim.run(2)
    sim.ignition(False)
    sim.run(34)
    assert sim.powered_off
    sim.ignition(True)
    sim.run(daemon_mod.POWEROFF_RETRY + 1)
    assert sim.daemon.power.state == ON
    assert sim.link.sent[-1] == {"type": "ignition", "on": True}
    sim.core_alive(amp=True)
    sim.run(2)
    assert sim.amp == 1


def test_amp_stays_off_until_core_reports_sound_ready_then_waits():
    sim = Sim()
    sim.run(5)                                          # Core da, sagt aber "amp: false"
    assert sim.amp == 0
    sim.link.amp = True
    sim.run(0.9)
    assert sim.amp == 0                                 # amp_on_delay = 1 s noch nicht um
    sim.run(0.3)
    assert sim.amp == 1
    sim.link.amp = False                                # z. B. CamillaDSP weg
    sim.run(0.1)
    assert sim.amp == 0
    sim.link.amp = True                                 # die Wartezeit beginnt jedes Mal neu
    sim.run(0.9)
    assert sim.amp == 0
    sim.run(0.3)
    assert sim.amp == 1


def test_core_gone_during_countdown_keeps_amp_but_never_switches_it_on_again():
    sim = Sim()
    sim.core_alive()
    sim.run(2)
    sim.ignition(False)
    sim.run(4)
    sim.run(25, core=False)                             # Core seit > 20 s weg, Nachlauf läuft
    assert sim.amp == 1 and sim.daemon.power.state == COUNTDOWN
    sim.run(5, core=False)
    assert sim.powered_off and sim.amp == 0


def test_hold_pin_and_hat_button_are_never_claimed(caplog):
    with caplog.at_level(logging.ERROR, logger="soundpi.car"):
        sim = Sim(amp_pin=HOLD, light_pin=17)           # 24 hält der Kernel, 17 ist der HAT-Taster
    assert sim.daemon.amp_pin == -1 and sim.daemon.light_pin == -1
    assert "Selbsthaltung" in caplog.text and "Taster" in caplog.text
    assert set(sim.backend.modes) == {IGN}
    sim.run(1)
    sim.ignition(False)                                 # die Zündung wird trotzdem überwacht
    sim.run(34)
    assert sim.powered_off
    # Zündung auf dem Selbsthaltungs-Pin: Funktion aus statt Endlos-Neustart
    sim = Sim(ignition_pin=HOLD, setup=False)
    assert sim.daemon.ignition_pin == -1 and sim.daemon.power.enabled is False
    # ohne Selbsthaltung (hold_pin = -1) ist GPIO 24 ein Pin wie jeder andere
    sim = Sim(hold_pin=-1, amp_pin=HOLD)
    assert sim.daemon.amp_pin == HOLD


def test_amp_pin_that_cannot_be_claimed_does_not_stop_ignition_monitoring(caplog):
    sim = Sim(setup=False)
    sim.backend.fail_output.add(AMP)
    with caplog.at_level(logging.ERROR, logger="soundpi.car"):
        sim.daemon.setup()                              # kein GpioError -> kein Endlos-Neustart
    assert sim.daemon.amp_pin == -1 and "Verstärker" in caplog.text
    assert sim.daemon.hello()["pins"]["amp"] == -1
    sim.core_alive()
    sim.run(2)
    sim.ignition(False)
    sim.run(34)
    assert sim.powered_off                              # Batterie bleibt geschützt
    sim.daemon.close()


def test_ignition_pin_that_cannot_be_claimed_is_fatal():
    sim = Sim(setup=False)
    sim.backend.setup_input = lambda pin, pull=None: (_ for _ in ()).throw(gpio.GpioError("belegt"))
    with pytest.raises(gpio.GpioError):
        sim.daemon.setup()


def test_close_switches_amp_off_and_releases_pins_even_after_a_gpio_error():
    sim = Sim()
    sim.core_alive()
    sim.run(2)
    assert sim.amp == 1
    sim.backend.fail_read.add(IGN)
    stop = threading.Event()
    sim.daemon.sleep = lambda s: stop.set()
    with pytest.raises(gpio.GpioError):
        sim.daemon.run()                                # Lesefehler -> Schleife endet …
    assert sim.amp == 0 and sim.backend.closed          # … aber erst nach "Verstärker aus"


# -- Fehler an Nebensachen dürfen die Zündungs-Überwachung nicht beenden ----------------------

STEERING_ON = {"steering": {**config.defaults("car")["car"]["steering"], "enabled": True}}
COLS, ROWS = STEERING_ON["steering"]["cols"], STEERING_ON["steering"]["rows"]


def test_steering_failure_at_runtime_only_switches_the_remote_off(caplog):
    """Bräche der Dienst ab, startete systemd ihn endlos neu – und der Pi führe nie herunter."""
    sim = Sim(**STEERING_ON)
    assert sim.daemon.scanner is not None
    sim.core_alive()
    sim.run(1)
    sim.daemon.scan(sim.t)
    sim.backend.fail_read.add(ROWS[1])                  # z. B. Pin lässt sich nicht mehr lesen
    with caplog.at_level(logging.ERROR, logger="soundpi.car"):
        sim.daemon.scan(sim.t)                          # wirft nicht
    assert "Lenkstock-Fernbedienung abgeschaltet" in caplog.text
    assert sim.daemon.scanner is None and sim.daemon.decoder is None
    assert all(sim.backend.out[c] == 1 for c in COLS)   # keine Spalte bleibt auf LOW
    sim.daemon.scan(sim.t)                              # und danach ist Ruhe
    sim.ignition(False)                                 # Zündung und Herunterfahren gehen weiter
    sim.run(40)
    assert sim.powered_off


def test_stuck_contact_is_logged_once(caplog):
    sim = Sim(**STEERING_ON)
    sim.backend.close_contact(COLS[0], ROWS[0])         # beim Start schon geschlossen
    with caplog.at_level(logging.WARNING, logger="soundpi.car"):
        for _ in range(300):
            sim.t += 0.01
            sim.daemon.scan(sim.t)
    assert caplog.text.count("dauerhaft geschlossen") == 1 and "0,0" in caplog.text
    assert [e for e in sim.link.sent if e["type"] == "button"] == []


def test_light_failure_at_runtime_is_not_fatal(caplog):
    sim = Sim(light_pin=12)
    sim.core_alive()
    sim.run(1)
    sim.backend.fail_read.add(12)
    with caplog.at_level(logging.ERROR, logger="soundpi.car"):
        sim.run(1)
    assert "Licht-Eingang" in caplog.text and sim.daemon.light_pin == -1
    sim.ignition(False)
    sim.run(40)
    assert sim.powered_off


def test_amp_write_failure_does_not_stop_the_shutdown(caplog):
    sim = Sim()
    sim.core_alive()
    sim.run(2)
    assert sim.amp == 1
    sim.backend.fail_write.add(AMP)
    sim.ignition(False)
    with caplog.at_level(logging.ERROR, logger="soundpi.car"):
        sim.run(40)
    assert sim.powered_off                              # lieber ein Knacken als eine leere Batterie
    assert caplog.text.count("lässt sich nicht schalten") == 1
    sim.daemon.close()                                  # wirft auch beim Beenden nicht
    assert sim.backend.closed


def test_amp_write_failure_is_retried():
    sim = Sim()
    sim.backend.fail_write.add(AMP)
    sim.core_alive()
    sim.run(3)
    assert sim.amp == 0 and not sim.daemon.amp_on
    sim.backend.fail_write.clear()
    sim.run(0.2)
    assert sim.amp == 1 and sim.daemon.amp_on


# -- kaputte Konfigurationsdatei --------------------------------------------------------------

GOOD_TOML = """
[general]
profile = "car"
http_port = 8123
[car]
ignition_pin = 22
ignition_active_low = false
shutdown_delay = 45
"""


def _load(monkeypatch, tmp_path, text, state=True):
    conf = tmp_path / "config.toml"
    if text is None:
        conf.unlink(missing_ok=True)
    else:
        conf.write_text(text)
    monkeypatch.setenv("SOUNDPI_CONFIG", str(conf))
    if state:
        monkeypatch.setenv("STATE_DIRECTORY", str(tmp_path / "state"))
    else:
        monkeypatch.delenv("STATE_DIRECTORY", raising=False)
    return daemon_mod.load_config()


def test_broken_config_file_keeps_the_last_good_car_settings(monkeypatch, tmp_path, caplog):
    """Ein Tippfehler in config.toml darf nicht heißen: Zündung unbeobachtet, Batterie leer."""
    keep = tmp_path / "state" / "last-good.json"
    cfg = _load(monkeypatch, tmp_path, GOOD_TOML)
    assert cfg["car"]["enabled"] and keep.is_file()
    assert keep.stat().st_mode & 0o777 == 0o600
    stamp = keep.stat().st_mtime_ns
    _load(monkeypatch, tmp_path, GOOD_TOML)
    assert keep.stat().st_mtime_ns == stamp             # unverändert -> nicht neu geschrieben
    with caplog.at_level(logging.ERROR):
        cfg = _load(monkeypatch, tmp_path, GOOD_TOML + "\n[car\nshutdown_delay = ")
    assert "zuletzt gültigen" in caplog.text
    car = cfg["car"]
    assert car["enabled"] and car["ignition_pin"] == 22 and car["ignition_active_low"] is False
    assert car["shutdown_delay"] == 45 and cfg["general"]["http_port"] == 8123
    assert car["steering"]["keys"]["0,0"] == "vol_up"   # auch die verschachtelten Teile sind da
    assert keep.is_file()                               # und die Sicherung bleibt für das nächste Mal
    CarDaemon(cfg, gpio.FakeBackend(), "http://unbenutzt", None, link=StubLink()).setup()


def test_broken_config_without_history_says_so_loudly(monkeypatch, tmp_path, caplog):
    with caplog.at_level(logging.ERROR):
        cfg = _load(monkeypatch, tmp_path, "[car\n")
    assert not cfg["car"]["enabled"]
    assert "NICHT überwacht" in caplog.text


def test_car_switched_off_on_purpose_forgets_the_last_good_settings(monkeypatch, tmp_path):
    keep = tmp_path / "state" / "last-good.json"
    _load(monkeypatch, tmp_path, GOOD_TOML)
    assert keep.is_file()
    cfg = _load(monkeypatch, tmp_path, '[general]\nprofile = "home"\n')
    assert not cfg["car"]["enabled"] and not keep.exists()
    cfg = _load(monkeypatch, tmp_path, "[car\n")       # später kaputt: bleibt aus
    assert not cfg["car"]["enabled"]


def test_last_good_settings_need_a_state_directory_and_survive_garbage(monkeypatch, tmp_path):
    cfg = _load(monkeypatch, tmp_path, GOOD_TOML, state=False)
    assert cfg["car"]["enabled"] and not (tmp_path / "state").exists()
    keep = tmp_path / "state" / "last-good.json"
    keep.parent.mkdir()
    keep.write_text("{kaputt")
    assert not _load(monkeypatch, tmp_path, "[car\n")["car"]["enabled"]
    keep.write_text('["liste"]')
    assert not _load(monkeypatch, tmp_path, "[car\n")["car"]["enabled"]
    keep.unlink()
    keep.mkdir()                                        # lässt sich nicht schreiben: nur Warnung
    assert _load(monkeypatch, tmp_path, GOOD_TOML)["car"]["enabled"]


def test_daemon_modules_need_nothing_but_the_standard_library():
    """Mit -S gibt es kein site-packages: jedes Fremdpaket (aiohttp …) ließe den Import scheitern."""
    code = (f"import sys; sys.path.insert(0, {str(REPO)!r}); "
            "import soundpi.car.daemon, soundpi.car.gpio, soundpi.car.matrix, soundpi.car.power; "
            "bad = sorted(m for m in sys.modules if 'site-packages' in "
            "(getattr(sys.modules[m], '__file__', None) or '')); "
            "print(bad); sys.exit(1 if bad else 0)")
    proc = subprocess.run([sys.executable, "-S", "-c", code], capture_output=True, text=True,
                          cwd="/", env={"PATH": "/usr/bin:/bin"})
    assert proc.returncode == 0, proc.stdout + proc.stderr
