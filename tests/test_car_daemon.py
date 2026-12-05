"""Der Dienst soundpi-car als Ganzes: Fake-Backend gegen einen kleinen nachgebauten Core."""

import importlib.util
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from soundpi import config
from soundpi.car import gpio
from soundpi.car.daemon import CarDaemon, CoreLink

REPO = Path(__file__).resolve().parent.parent
IGN, AMP, LIGHT = 27, 25, 12


class FakeCore:
    """Nimmt Ereignisse an und beantwortet /api/car/outputs wie soundpi-core."""

    def __init__(self):
        self.events: list[tuple[float, dict]] = []
        self.outputs = {"amp": False, "extend": 0, "shutdown_delay": 1}
        self.fail = False
        self.hang = 0.0           # s; > 0: Anfrage annehmen, aber nicht beantworten
        self.wake = threading.Event()   # beendet hängende Anfragen vorzeitig (ohne Antwort)
        core = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _reply(self, data):
                body = json.dumps(data).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _extend(self):
                value, core.outputs["extend"] = core.outputs["extend"], 0
                return value

            def _hang(self):
                if not core.hang:
                    return False
                core.wake.wait(core.hang)
                self.close_connection = True
                return True

            def do_GET(self):
                if self._hang():
                    return
                if core.fail or self.path != "/api/car/outputs":
                    self.send_error(500)
                    return
                self._reply({**core.outputs, "extend": self._extend()})

            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                if self._hang():
                    return
                if core.fail or self.path != "/api/car/event":
                    self.send_error(500)
                    return
                core.events.append((time.monotonic(), data))
                if data.get("type") == "poweroff":
                    core.outputs["amp"] = False
                self._reply({"ok": True, "outputs": {"amp": core.outputs["amp"],
                                                     "extend": self._extend()}})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def types(self):
        return [e["type"] for _, e in self.events]

    def of(self, kind):
        return [e for _, e in self.events if e["type"] == kind]

    def time_of(self, kind):
        return next(t for t, e in self.events if e["type"] == kind)

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def wait_for(cond, timeout=6.0, what="Bedingung"):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return
        time.sleep(0.01)
    raise AssertionError(f"Zeitüberschreitung: {what}")


def closed_port_url():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return f"http://127.0.0.1:{port}"


def make_cfg(**car):
    cfg = config.defaults("car")
    cfg["car"].update({"ignition_debounce": 0.2, "shutdown_delay": 1, "amp_on_delay": 0.3, **car})
    return cfg


class Running:
    """Dienst in einem Thread, mit kurzen Zeiten."""

    def __init__(self, cfg, url, tmp_path, **kw):
        self.backend = gpio.FakeBackend()
        self.marker = tmp_path / "poweroff-gerufen"
        cmd = [sys.executable, "-c", f"open({str(self.marker)!r}, 'w').write('aus')"]
        args = dict(core_timeout=20.0, amp_off_wait=0.2, link=CoreLink(url, poll=0.05, timeout=1.0))
        args.update(kw)
        self.daemon = CarDaemon(cfg, self.backend, url, cmd, **args)
        self.thread = threading.Thread(target=self.daemon.run, daemon=True)

    def ignition(self, on):
        self.backend.set_level(IGN, 0 if on else 1)      # active_low: 0 = an

    def start(self, ignition=True):
        self.ignition(ignition)
        self.daemon.setup()
        self.thread.start()
        return self

    def amp(self):
        return self.backend.level_of(AMP)

    def amp_times(self, level):
        return [t for t, pin, lv in self.backend.history if pin == AMP and lv == level]

    def stop(self):
        self.daemon.stop()
        self.thread.join(5)
        assert not self.thread.is_alive()


@pytest.fixture
def core():
    c = FakeCore()
    yield c
    c.close()


def test_events_amp_sequence_and_poweroff(core, tmp_path):
    run = Running(make_cfg(light_pin=LIGHT), core.url, tmp_path).start()
    try:
        b = run.backend
        assert b.writes[0] == (AMP, 0)                    # Verstärker beim Start sofort auf "aus"
        wait_for(lambda: {"hello", "ignition", "light"} <= set(core.types()), what="Anmeldung")
        hello = core.of("hello")[0]
        assert hello["backend"] == "fake"
        assert hello["pins"] == {"ignition": IGN, "amp": AMP, "light": LIGHT, "cols": [], "rows": []}
        assert core.of("ignition")[0] == {"type": "ignition", "on": True}
        assert core.of("light")[0] == {"type": "light", "on": False}

        # Verstärker: bleibt aus, bis der Core "amp: true" sagt – und dann erst nach amp_on_delay
        time.sleep(0.5)
        assert run.amp() == 0
        wanted = time.monotonic()
        core.outputs["amp"] = True
        wait_for(lambda: run.amp() == 1, what="Verstärker ein")
        delay = run.amp_times(1)[0] - wanted
        assert 0.28 <= delay < 1.5, delay
        core.outputs["amp"] = False                       # z. B. DSP weg -> sofort aus
        wait_for(lambda: run.amp() == 0, what="Verstärker aus")
        core.outputs["amp"] = True
        wait_for(lambda: run.amp() == 1, what="Verstärker wieder ein")

        # Licht-Eingang
        b.set_level(LIGHT, 0)                             # active_low
        wait_for(lambda: {"type": "light", "on": True} in core.of("light"), what="Licht an")

        # Zündung aus -> Nachlauf -> Verstärker aus -> Core benachrichtigt -> Poweroff-Kommando
        run.ignition(False)
        wait_for(lambda: "shutdown" in core.types(), what="Nachlauf gemeldet")
        assert core.of("ignition")[-1] == {"type": "ignition", "on": False}
        assert core.of("shutdown")[0] == {"type": "shutdown", "in": 1}
        assert run.amp() == 1 and not run.marker.exists()     # im Nachlauf spielt es weiter
        wait_for(run.marker.exists, what="Poweroff-Kommando")
        amp_off = run.amp_times(0)[-1]
        assert amp_off < core.time_of("poweroff") <= run.daemon.poweroff_at
        assert run.daemon.poweroff_at - amp_off >= 0.19   # Pause zwischen "stumm" und "aus"
        assert core.types().count("poweroff") == 1
        time.sleep(0.3)
        assert run.amp() == 0                             # bleibt aus, auch wenn der Core "an" sagte
    finally:
        run.stop()
    assert run.backend.closed and run.amp() == 0


def test_cancel_and_extend(core, tmp_path):
    run = Running(make_cfg(), core.url, tmp_path).start()
    try:
        wait_for(lambda: "ignition" in core.types())
        run.ignition(False)
        wait_for(lambda: "shutdown" in core.types(), what="Nachlauf")
        # Zucken kürzer als die Entprellzeit bricht nicht ab; richtiges "an" schon
        run.ignition(True)
        wait_for(lambda: "shutdown_cancel" in core.types(), what="Abbruch")
        assert core.of("ignition")[-1]["on"] is True
        time.sleep(1.4)                                   # länger als der Nachlauf von 1 s
        assert not run.marker.exists() and "poweroff" not in core.types()

        # wieder aus, diesmal am "Display" verlängert
        run.ignition(False)
        wait_for(lambda: len(core.of("shutdown")) == 2, what="zweiter Nachlauf")
        core.outputs["extend"] = 600
        wait_for(lambda: len(core.of("shutdown")) == 3, what="Verlängerung gemeldet")
        assert 598 <= core.of("shutdown")[-1]["in"] <= 600
        assert core.outputs["extend"] == 0                # einmal abgeholt
        time.sleep(1.4)
        assert not run.marker.exists()
        assert 590 < run.daemon.power.remaining() < 600
    finally:
        run.stop()


def test_core_unreachable_amp_and_poweroff_still_work(tmp_path):
    run = Running(make_cfg(), closed_port_url(), tmp_path, core_timeout=0.6).start()
    try:
        started = time.monotonic()
        wait_for(lambda: run.amp() == 1, what="Verstärker ohne Core")
        # erst nach der Wartezeit auf den Core plus amp_on_delay
        assert run.amp_times(1)[0] - started >= 0.85
        run.ignition(False)
        time.sleep(0.6)
        assert run.amp() == 1                             # im Nachlauf bleibt er an
        wait_for(run.marker.exists, what="Poweroff ohne Core")
        assert run.amp_times(0)[-1] < run.daemon.poweroff_at
        assert run.amp() == 0
    finally:
        run.stop()


def test_core_unreachable_ignition_off_keeps_amp_off(tmp_path):
    run = Running(make_cfg(), closed_port_url(), tmp_path, core_timeout=0.3, boot_grace=60)
    run.start(ignition=False)
    try:
        time.sleep(1.2)
        assert run.amp() == 0 and run.amp_times(1) == []
        # Zündung war nie an -> lange Schonfrist statt 1 s
        assert 55 < run.daemon.power.remaining() <= 60 and not run.marker.exists()
    finally:
        run.stop()


def test_no_ignition_pin_means_always_on(core, tmp_path):
    run = Running(make_cfg(ignition_pin=-1), core.url, tmp_path).start()
    try:
        wait_for(lambda: "ignition" in core.types())
        assert core.types()[0] == "hello"                 # erst anmelden, dann der Zustand
        assert core.of("ignition") == [{"type": "ignition", "on": True}]
        assert core.of("hello")[0]["pins"]["ignition"] == -1
        time.sleep(0.8)
        assert "shutdown" not in core.types() and not run.marker.exists()
        assert IGN not in run.backend.modes               # Pin wird gar nicht angefasst
    finally:
        run.stop()


def test_buttons_are_reported(core, tmp_path):
    cfg = make_cfg()
    cfg["car"]["steering"].update(enabled=True, long_press=0.3)
    cols, rows = cfg["car"]["steering"]["cols"], cfg["car"]["steering"]["rows"]
    run = Running(cfg, core.url, tmp_path).start()
    try:
        wait_for(lambda: "hello" in core.types())
        assert core.of("hello")[0]["pins"]["cols"] == cols
        b = run.backend
        b.close_contact(cols[0], rows[0])                 # "0,0" = vol_up
        time.sleep(0.1)
        b.open_contact(cols[0], rows[0])
        wait_for(lambda: core.of("button"), what="Taste kurz")
        assert core.of("button")[0] == {"type": "button", "name": "vol_up", "event": "press"}
        b.close_contact(cols[1], rows[2])                 # "1,2" = ok, lang
        wait_for(lambda: len(core.of("button")) >= 2, what="Taste lang")
        assert core.of("button")[1] == {"type": "button", "name": "ok", "event": "long"}
        b.open_contact(cols[1], rows[2])
        # Rad: erste Stellung merken, dann ein Schritt
        b.close_contact(cols[2], rows[0])
        time.sleep(0.15)
        b.open_contact(cols[2], rows[0])
        b.close_contact(cols[2], rows[1])
        wait_for(lambda: any(e["name"] == "wheel_up" for e in core.of("button")), what="Rad")
        assert b.writes == [(AMP, 0)]                     # Matrix-Pins nie aktiv getrieben
    finally:
        run.stop()


def test_resync_after_core_restart(core, tmp_path):
    run = Running(make_cfg(), core.url, tmp_path).start()
    try:
        wait_for(lambda: "ignition" in core.types())
        core.fail = True                                  # Core "hängt"
        time.sleep(0.4)
        before = len(core.events)
        core.fail = False
        wait_for(lambda: len(core.of("hello")) == 2 and len(core.of("ignition")) == 2,
                 what="erneute Anmeldung")
        assert len(core.events) > before
    finally:
        run.stop()


def test_reserved_and_duplicate_pins_are_refused(tmp_path, caplog):
    cfg = make_cfg(amp_pin=18, light_pin=IGN)             # 18 = I2S, 27 = schon Zündung
    run = Running(cfg, closed_port_url(), tmp_path)
    assert run.daemon.amp_pin == -1 and run.daemon.light_pin == -1
    assert run.daemon.ignition_pin == IGN
    run.daemon.setup()
    assert set(run.backend.modes) == {IGN}
    cfg = make_cfg()
    cfg["car"]["steering"].update(enabled=True, cols=[5, 6, 25])   # 25 = Verstärker
    run = Running(cfg, closed_port_url(), tmp_path)
    run.daemon.setup()
    assert run.daemon.scanner is None                     # Lenkstock aus, Rest läuft


# -- Core antwortet kaputt oder gar nicht (Prüfer) ---------------------------------------------

class BrokenCore:
    """Nimmt Verbindungen an und antwortet je nach ``mode`` kaputt oder richtig."""

    def __init__(self):
        self.mode = "truncated"
        self.requests = 0
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.sock.settimeout(0.1)
        self.url = f"http://127.0.0.1:{self.sock.getsockname()[1]}"
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        while not self._stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except OSError:
                continue
            with conn:
                conn.settimeout(1.0)
                try:
                    conn.recv(65536)
                    self.requests += 1
                    if self.mode == "truncated":      # soundpi-core stirbt mitten in der Antwort
                        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                                     b"Content-Length: 100\r\n\r\n{\"amp\": tr")
                    elif self.mode == "garbage":      # irgendein anderer Dienst auf dem Port
                        conn.sendall(b"das ist kein HTTP\r\n\r\n")
                    elif self.mode == "list":         # gültiges JSON, aber kein Objekt
                        body = b"[1, 2, 3]"
                        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n%s"
                                     % (len(body), body))
                    else:
                        body = b'{"amp": true, "extend": 0, "shutdown_delay": 30}'
                        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                                     b"Content-Length: %d\r\n\r\n%s" % (len(body), body))
                except OSError:
                    pass

    def close(self):
        self._stop.set()
        self.thread.join(2)
        self.sock.close()


def test_link_thread_survives_broken_answers():
    """Eine abgeschnittene Antwort (http.client.IncompleteRead ist kein OSError!) darf den
    Netz-Thread nicht beenden – sonst erführe soundpi-core bis zum Neustart des Dienstes nichts mehr."""
    core = BrokenCore()
    link = CoreLink(core.url, poll=0.02, timeout=0.5)
    link.start()
    try:
        for mode in ("truncated", "garbage", "list"):
            core.mode = mode
            seen = core.requests
            wait_for(lambda: core.requests >= seen + 3, what=f"Anfragen im Zustand {mode}")
            assert link.is_alive(), mode
            assert link.last_ok is None and not link.reconnected.is_set() and link.amp is False
            link.send({"type": "button", "name": "vol_up", "event": "press"})   # wird verworfen
            assert link.flush(0.5)
        core.mode = "ok"
        wait_for(lambda: link.reconnected.is_set() and link.amp, what="Verbindung nach den Fehlern")
        assert link.is_alive() and link.shutdown_delay == 30
    finally:
        link.stop()
        link.join(2)
        core.close()
    assert not link.is_alive()


def test_hanging_core_does_not_delay_ignition_or_poweroff(core, tmp_path):
    """soundpi-core nimmt Anfragen an, antwortet aber nicht mehr (hängt): Die GPIO-Schleife läuft
    weiter, und das Herunterfahren verzögert sich höchstens um die Wartezeit auf die Bestätigung."""
    link = CoreLink(core.url, poll=0.05, timeout=0.5)
    run = Running(make_cfg(), core.url, tmp_path, link=link).start()
    try:
        wait_for(lambda: "ignition" in core.types())
        core.outputs["amp"] = True
        wait_for(lambda: run.amp() == 1, what="Verstärker ein")
        core.hang = 30.0
        time.sleep(0.3)
        started = time.monotonic()
        run.ignition(False)
        wait_for(run.marker.exists, 8, "Poweroff trotz hängendem Core")
        took = time.monotonic() - started
        # Entprellen 0,2 + Nachlauf 1 + Verstärker-Pause 0,2 + höchstens 2 s auf den Core warten
        assert took < 0.2 + 1.0 + 0.2 + 2.0 + 0.8, took
        assert run.amp() == 0 and run.amp_times(0)[-1] < run.daemon.poweroff_at
        assert "poweroff" not in core.types()             # der Core hat nichts mehr mitbekommen
    finally:
        run.stop()
        core.hang = 0.0
        core.wake.set()


def test_ignition_back_during_shutdown_sequence_aborts(core, tmp_path):
    """Echte Threads: Zündung kommt zurück, während der Core "poweroff" verarbeitet."""
    run = Running(make_cfg(), core.url, tmp_path).start()
    try:
        core.outputs["amp"] = True
        wait_for(lambda: run.amp() == 1, what="Verstärker ein")
        flush = run.daemon.link.flush

        def flush_with_key_turn(timeout):
            ok = flush(timeout)
            run.ignition(True)
            return ok

        run.daemon.link.flush = flush_with_key_turn
        run.ignition(False)
        wait_for(lambda: "poweroff" in core.types(), what="Core benachrichtigt")
        wait_for(lambda: core.of("ignition")[-1]["on"] is True, what="Zündung wieder an gemeldet")
        core.outputs["amp"] = True                        # der Core gibt den Ton wieder frei
        wait_for(lambda: run.amp() == 1, what="Verstärker wieder ein")
        time.sleep(1.5)
        assert not run.marker.exists()                    # kein Poweroff-Kommando
    finally:
        run.stop()


# -- echter Start als eigener Prozess ---------------------------------------------------------

def spawn(tmp_path, toml, **env):
    conf = tmp_path / "config.toml"
    conf.write_text(toml)
    full = {**os.environ, "PYTHONPATH": str(REPO), "SOUNDPI_CONFIG": str(conf),
            "SOUNDPI_CAR_RUNDIR": str(tmp_path / "run"), "PYTHONUNBUFFERED": "1", **env}
    return subprocess.Popen([sys.executable, "-m", "soundpi.car.daemon"], cwd=tmp_path, env=full,
                            stderr=subprocess.PIPE, text=True)


CAR_TOML = """
[general]
profile = "car"
[car]
ignition_debounce = 0.2
shutdown_delay = 1
amp_on_delay = 0.1
"""


def test_process_end_to_end(core, tmp_path):
    levels = tmp_path / "pegel.txt"
    levels.write_text(f"{IGN}=0\n")
    marker = tmp_path / "aus"
    core.outputs["amp"] = True
    proc = spawn(tmp_path, CAR_TOML, SOUNDPI_URL=core.url, SOUNDPI_CAR_BACKEND="fake",
                 SOUNDPI_CAR_FAKE_FILE=str(levels), SOUNDPI_CAR_POWEROFF_CMD=f"touch {marker}")
    try:
        wait_for(lambda: {"type": "ignition", "on": True} in core.of("ignition"), 10, "Start")
        time.sleep(0.5)
        levels.write_text(f"{IGN}=1\n")
        wait_for(marker.exists, 10, "Poweroff-Kommando")
        assert "poweroff" in core.types()
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(5) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
    log = proc.stderr.read()
    assert log.index("Verstärker ein") < log.index("Verstärker aus") < log.index("soundpi-car beendet")
    assert "Traceback" not in log


def test_process_with_broken_config_still_watches_the_ignition(core, tmp_path):
    """Erst mit gültiger Datei starten, dann einen Tippfehler einbauen: der Pi fährt trotzdem herunter."""
    levels = tmp_path / "pegel.txt"
    levels.write_text(f"{IGN}=0\n")
    marker = tmp_path / "aus"
    env = dict(SOUNDPI_URL=core.url, SOUNDPI_CAR_BACKEND="fake", SOUNDPI_CAR_FAKE_FILE=str(levels),
               SOUNDPI_CAR_POWEROFF_CMD=f"touch {marker}", STATE_DIRECTORY=str(tmp_path / "state"))
    proc = spawn(tmp_path, CAR_TOML, **env)
    try:
        wait_for(lambda: {"type": "ignition", "on": True} in core.of("ignition"), 10, "Start")
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(5) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
    proc.stderr.close()
    core.events.clear()
    proc = spawn(tmp_path, CAR_TOML + "\n[car\nkaputt", **env)
    try:
        wait_for(lambda: {"type": "ignition", "on": True} in core.of("ignition"), 10, "zweiter Start")
        time.sleep(0.5)
        levels.write_text(f"{IGN}=1\n")
        wait_for(marker.exists, 10, "Poweroff-Kommando")
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(5) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
    log = proc.stderr.read()
    assert "zuletzt gültigen" in log and "Traceback" not in log


def test_process_disabled_just_waits(tmp_path):
    proc = spawn(tmp_path, '[general]\nprofile = "home"\n', SOUNDPI_CAR_BACKEND="fake")
    try:
        time.sleep(0.8)
        assert proc.poll() is None                        # läuft, tut nichts
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(5) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
    assert "car.enabled = false" in proc.stderr.read()


@pytest.mark.skipif(importlib.util.find_spec("lgpio") is not None, reason="lgpio ist installiert")
def test_process_without_lgpio_exits_1(tmp_path):
    proc = spawn(tmp_path, CAR_TOML, SOUNDPI_CAR_BACKEND="lgpio")
    try:
        assert proc.wait(10) == 1
    finally:
        if proc.poll() is None:
            proc.kill()
    log = proc.stderr.read()
    assert "python3-lgpio" in log and "Traceback" not in log


def test_daemon_needs_no_aiohttp():
    code = ("import sys; import soundpi.car, soundpi.car.daemon; "
            "bad = [m for m in sys.modules if m.split('.')[0] in ('aiohttp', 'mpd', 'dbus_fast')]; "
            "sys.exit(1 if bad else 0)")
    assert subprocess.run([sys.executable, "-c", code], cwd=REPO).returncode == 0
