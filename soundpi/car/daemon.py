"""soundpi-car: der kleine Dienst, der im Auto die GPIOs bedient.

Start: ``/usr/bin/python3 -m soundpi.car.daemon`` (PYTHONPATH=/opt/soundpi), läuft als root.
Nur Standardbibliothek + ``lgpio`` – bewusst unabhängig von soundpi-core und vom venv, damit der Pi
auch dann sauber herunterfährt, wenn soundpi-core hängt.

Aufgaben:

- Zündung lesen, entprellen, nach dem Nachlauf ``systemctl poweroff`` (Logik: ``power.py``).
- Verstärker-Freigabe schalten: erst ``amp_on_delay`` nach "Ton bereit" ein (knackfrei); aus am Ende
  des Nachlaufs VOR dem Herunterfahren und beim Beenden des Dienstes.
- Lenkstock-Fernbedienung abfragen (``matrix.py``) und Tasten melden.
- Optional: Fahrlicht-Eingang lesen (Nachtmodus).

Verbindung zu soundpi-core: ``POST /api/car/event`` für Ereignisse, ``GET /api/car/outputs`` etwa
dreimal pro Sekunde (``amp``, ``extend``). Beides läuft in einem eigenen Thread, die GPIO-Schleife
wartet nie auf das Netz.

Die Selbsthaltung der Stromversorgung (``dtoverlay=gpio-poweroff``) macht der Kernel – dieser Dienst
fasst den Pin nicht an.

Umgebungsvariablen: ``SOUNDPI_CONFIG``, ``SOUNDPI_URL`` (Standard http://127.0.0.1:<http_port>),
``SOUNDPI_CAR_BACKEND`` (``lgpio`` | ``fake``), ``SOUNDPI_CAR_POWEROFF_CMD`` (Standard
``systemctl poweroff``; mit dem Fake-Backend wird ohne diese Variable nur protokolliert),
``SOUNDPI_LOGLEVEL``, ``STATE_DIRECTORY`` (setzt systemd über ``StateDirectory=``; dort liegt die
zuletzt gültige ``[car]``-Einstellung für den Fall, dass die Konfigurationsdatei kaputt ist).

Rückgabewerte: 0 = sauber beendet, 1 = lgpio fehlt (Neustart sinnlos), 2 = GPIO-Fehler,
3 = unerwarteter Fehler (systemd startet neu).

Auf Hardware ungetestet; getestet mit dem Fake-Backend gegen einen nachgebauten Core.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import queue
import shlex
import signal
import subprocess
import sys
import threading
import time
import tomllib
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

from .. import config
from ..util import read_json, write_json_atomic
from . import gpio
from .matrix import MatrixDecoder, MatrixScanner
from .power import POWEROFF, PowerLogic

log = logging.getLogger("soundpi.car")

CORE_TIMEOUT = 20.0       # s ohne Antwort von soundpi-core -> Verstärker auch ohne Core einschalten
AMP_OFF_WAIT = 0.3        # s zwischen "Verstärker aus" und dem Anhalten der Wiedergabe/Herunterfahren
BUTTON_MAX_AGE = 2.0      # s; ältere Tastendrücke werden nicht mehr gemeldet
POWEROFF_RETRY = 90.0     # s; läuft der Pi dann immer noch, erneut versuchen
LIGHT_DEBOUNCE = 0.5      # s


class CoreLink(threading.Thread):
    """Spricht mit soundpi-core. Eigener Thread, damit die GPIO-Schleife nie blockiert."""

    def __init__(self, url: str, *, poll: float = 0.3, timeout: float = 1.5,
                 clock: Callable[[], float] = time.monotonic):
        super().__init__(name="soundpi-car-link", daemon=True)
        self.url = url.rstrip("/")
        self.poll = poll
        self.timeout = timeout
        self.clock = clock
        self.amp = False                       # Wunsch von soundpi-core
        self.shutdown_delay: float | None = None
        self.last_ok: float | None = None      # letzte Antwort von soundpi-core
        self.reconnected = threading.Event()   # Core (wieder) da -> Zustand neu melden
        self._extend = 0
        self._lock = threading.Lock()
        self._queue: queue.Queue = queue.Queue(maxsize=200)
        self._pending = 0                      # Ereignisse in der Schlange oder gerade unterwegs
        self._idle = threading.Condition(self._lock)
        self._halt = threading.Event()
        self._online = False
        # Lokale Verbindung: nie über einen Proxy
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    # -- von der GPIO-Schleife aus -------------------------------------------------------

    def send(self, event: dict) -> None:
        with self._lock:
            if not self._online:
                # Core (noch) nicht erreichbar: verwerfen. Sobald er antwortet, meldet die
                # GPIO-Schleife den ganzen Zustand neu (reconnected -> _resync).
                return
            try:
                self._queue.put_nowait((self.clock(), event))
                self._pending += 1
            except queue.Full:
                log.warning("Ereignis verworfen (Schlange voll): %s", event)

    def take_extend(self) -> int:
        with self._lock:
            value, self._extend = self._extend, 0
            return value

    def flush(self, timeout: float) -> bool:
        """Warten, bis alle Ereignisse zugestellt oder verworfen sind (höchstens ``timeout`` s)."""
        with self._idle:
            return self._idle.wait_for(lambda: self._pending == 0, timeout)

    def stop(self) -> None:
        self._halt.set()

    # -- Thread --------------------------------------------------------------------------

    def run(self) -> None:
        while not self._halt.is_set():
            try:
                stamp, event = self._queue.get(timeout=self.poll)
            except queue.Empty:
                self._done(self._request("GET", "/api/car/outputs", None), 0)
                continue
            if event.get("type") == "button" and self.clock() - stamp > BUTTON_MAX_AGE:
                self._done(None, 1)
                continue
            self._done(self._request("POST", "/api/car/event", event), 1)

    def _request(self, method: str, path: str, payload: dict | None) -> bool:
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(self.url + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                answer = json.loads(resp.read().decode() or "{}")
        except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as exc:
            # HTTPException (IncompleteRead, BadStatusLine …) ist KEIN OSError: stirbt soundpi-core
            # mitten in einer Antwort, darf das diesen Thread nicht beenden.
            log.debug("soundpi-core %s %s: %s", method, path, exc)
            return False
        except Exception as exc:  # noqa: BLE001 – der Thread muss in jedem Fall weiterlaufen
            log.warning("soundpi-core %s %s: unerwarteter Fehler: %r", method, path, exc)
            return False
        if not isinstance(answer, dict):
            return False
        outputs = answer.get("outputs", answer) if method == "POST" else answer
        if isinstance(outputs, dict):
            self._outputs(outputs)
        return True

    def _outputs(self, outputs: dict) -> None:
        with self._lock:
            if "amp" in outputs:
                self.amp = bool(outputs["amp"])
            try:
                extend = int(outputs.get("extend") or 0)
                delay = float(outputs.get("shutdown_delay") or 0)
            except (TypeError, ValueError):
                extend, delay = 0, 0.0
            if extend > 0:
                self._extend = max(self._extend, extend)
            if 1 <= delay <= 86400:
                self.shutdown_delay = delay

    def _done(self, ok: bool | None, finished: int) -> None:
        """ok: True/False = Antwort/keine Antwort, None = nichts gesendet."""
        with self._idle:
            self._pending -= finished
            if ok:
                self.last_ok = self.clock()
                if not self._online:
                    self._online = True
                    log.info("soundpi-core erreichbar (%s)", self.url)
                    self.reconnected.set()
            elif ok is False:
                if self._online:
                    log.warning("soundpi-core antwortet nicht mehr (%s)", self.url)
                self._online = False
                # Alles Wartende verwerfen: der Zustand wird nach dem Wiederverbinden neu gemeldet,
                # alte Tastendrücke sollen dann nicht mehr wirken.
                while True:
                    try:
                        self._queue.get_nowait()
                        self._pending -= 1
                    except queue.Empty:
                        break
            if self._pending <= 0:
                self._pending = 0
                self._idle.notify_all()


class CarDaemon:
    """Die GPIO-Schleife. Für Tests lassen sich Backend, Uhr und Zeiten von außen vorgeben."""

    def __init__(self, cfg: dict, backend: gpio.Backend, url: str, poweroff_cmd: list[str] | None, *,
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep,
                 core_timeout: float = CORE_TIMEOUT, amp_off_wait: float = AMP_OFF_WAIT,
                 boot_grace: float = 300.0, link: CoreLink | None = None):
        car = cfg["car"]
        self.car = car
        self.backend = backend
        self.poweroff_cmd = poweroff_cmd
        self.clock = clock
        self.sleep = sleep
        self.core_timeout = core_timeout
        self.amp_off_wait = amp_off_wait
        self.link = link or CoreLink(url, clock=clock)
        self._stop = threading.Event()

        used: dict[int, str] = {}
        # Den Selbsthaltungs-Pin hält der Kernel (dtoverlay=gpio-poweroff). Ihn zu beanspruchen
        # schlüge fehl; als Verstärker-Pin wäre das ein fataler Fehler in Endlosschleife – und ohne
        # laufenden Dienst führe der Pi nie herunter.
        try:
            hold = int(car.get("hold_pin", -1))
        except (TypeError, ValueError):
            hold = -1
        if hold >= 0:
            used[hold] = "Selbsthaltung (gpio-poweroff, Kernel)"
        self.ignition_pin = self._pin(car.get("ignition_pin", -1), "Zündung", used)
        self.amp_pin = self._pin(car.get("amp_pin", -1), "Verstärker", used)
        self.light_pin = self._pin(car.get("light_pin", -1), "Licht", used)
        self.ignition_active_low = bool(car.get("ignition_active_low", True))
        self.amp_active_low = bool(car.get("amp_active_low", False))
        self.light_active_low = bool(car.get("light_active_low", True))
        self.amp_on_delay = max(0.0, float(car.get("amp_on_delay", 1.0)))

        self.power = PowerLogic(enabled=self.ignition_pin >= 0,
                                debounce=float(car.get("ignition_debounce", 3.0)),
                                shutdown_delay=float(car.get("shutdown_delay", 30)),
                                boot_grace=boot_grace, clock=clock)
        self.scanner: MatrixScanner | None = None
        self.decoder: MatrixDecoder | None = None
        self._steering_cfg = car.get("steering") or {}
        self._used = used

        self.amp_on = False
        self._amp_since: float | None = None
        self._amp_fallback = False
        self._amp_error = False
        self._key_ignored = None
        self.light: bool | None = None
        self._light_raw: bool | None = None
        self._light_since = 0.0
        self._started = clock()
        self.poweroff_at: float | None = None     # Zeitpunkt des Poweroff-Kommandos
        self._poweroff_proc: subprocess.Popen | None = None

    # -- Einrichten ----------------------------------------------------------------------

    @staticmethod
    def _pin(value, label: str, used: dict[int, str]) -> int:
        """Pin-Nummer prüfen. -1 = nicht angeschlossen. Belegte/doppelte Pins werden abgelehnt."""
        try:
            pin = int(value)
        except (TypeError, ValueError):
            log.error("%s: Pin '%s' ist keine Zahl – Funktion aus", label, value)
            return -1
        if pin < 0:
            return -1
        if pin in gpio.RESERVED_PINS:
            log.error("%s: GPIO %s ist vom Audio-HAT belegt (%s) – Funktion aus",
                      label, pin, gpio.RESERVED_PINS[pin])
            return -1
        if pin in used:
            log.error("%s: GPIO %s ist schon für '%s' vergeben – Funktion aus", label, pin, used[pin])
            return -1
        used[pin] = label
        return pin

    def setup(self) -> None:
        """Pins beanspruchen. Nur ein Fehler am Zündungs-Eingang ist fatal, beim Rest wird gewarnt.

        Der Verstärker-Pin ist bewusst nicht fatal: Ließe er sich nicht beanspruchen, startete
        systemd den Dienst endlos neu, die Zündung würde nie überwacht und der Pi führe nie
        herunter (Batterie leer). Lieber kein Ton als kein Herunterfahren.
        """
        if self.amp_pin >= 0:
            # Zuerst und sofort auf "aus": der Verstärker soll beim Start stumm bleiben
            try:
                self.backend.setup_output(self.amp_pin, self._amp_level(False))
            except gpio.GpioError as exc:
                log.error("Verstärker-Freigabe (GPIO %s) nicht nutzbar – Verstärker bleibt aus: %s",
                          self.amp_pin, exc)
                self.amp_pin = -1
        if self.ignition_pin >= 0:
            self.backend.setup_input(self.ignition_pin, self._idle_pull(self.ignition_active_low))
        else:
            log.warning("Kein Zündungs-Pin eingestellt: Zündung gilt als immer an, "
                        "der Pi wird nie von selbst heruntergefahren")
        if self.light_pin >= 0:
            try:
                self.backend.setup_input(self.light_pin, self._idle_pull(self.light_active_low))
            except gpio.GpioError as exc:
                log.error("Licht-Eingang nicht nutzbar: %s", exc)
                self.light_pin = -1
        self._setup_steering()

    @staticmethod
    def _idle_pull(active_low: bool) -> str:
        # ANNAHME: Der Eingang hängt an einem Optokoppler mit offenem Kollektor. Der interne
        # Widerstand zieht deshalb auf den Ruhepegel ("nicht aktiv"); ein abgefallenes Kabel
        # liest sich dann als "aus".
        return gpio.PULL_UP if active_low else gpio.PULL_DOWN

    def _setup_steering(self) -> None:
        st = self._steering_cfg
        if not st.get("enabled"):
            return
        try:
            cols = [int(p) for p in st.get("cols", [])]
            rows = [int(p) for p in st.get("rows", [])]
            for pin in cols + rows:
                if self._pin(pin, "Lenkstock", self._used) != pin:
                    raise ValueError(f"GPIO {pin} ist nicht frei")
            decoder = MatrixDecoder(st.get("keys") or {}, st.get("wheel") or [],
                                    wheel_invert=bool(st.get("wheel_invert", False)),
                                    long_press=float(st.get("long_press", 0.8)),
                                    repeat=float(st.get("repeat", 0.25)),
                                    max_hold=float(st.get("max_hold", 10.0)))
            scanner = MatrixScanner(self.backend, cols, rows, sleep=self.sleep)
            scanner.setup()
        except (ValueError, TypeError, gpio.GpioError) as exc:
            log.error("Lenkstock-Fernbedienung abgeschaltet: %s", exc)
            return
        self.scanner, self.decoder = scanner, decoder
        log.info("Lenkstock-Fernbedienung: Spalten %s, Zeilen %s", cols, rows)

    def hello(self) -> dict:
        st = self._steering_cfg
        return {"type": "hello", "backend": self.backend.name,
                "pins": {"ignition": self.ignition_pin, "amp": self.amp_pin, "light": self.light_pin,
                         "cols": list(st.get("cols", [])) if self.scanner else [],
                         "rows": list(st.get("rows", [])) if self.scanner else []}}

    # -- Schleife --------------------------------------------------------------------------

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        log.info("soundpi-car läuft (Backend %s, Zündung GPIO %s, Verstärker GPIO %s)",
                 self.backend.name, self.ignition_pin, self.amp_pin)
        self.link.start()
        next_slow = 0.0
        try:
            while not self._stop.is_set():
                now = self.clock()
                self.scan(now)
                if now >= next_slow:
                    next_slow = now + 0.1
                    self.tick(now)
                period = 0.01 if self.scanner else 0.1
                rest = period - (self.clock() - now)
                if rest > 0:
                    self.sleep(rest)
        finally:
            self.close()

    def scan(self, now: float) -> None:
        """Lenkstock einmal abfragen und Tasten melden (etwa hundertmal pro Sekunde).

        Ein GPIO-Fehler hier ist NICHT fatal: Er schaltet nur die Fernbedienung ab. Sonst startete
        systemd den Dienst bei einem dauerhaften Fehler endlos neu, die Zündung würde nie lange
        genug beobachtet und der Pi führe nie herunter (Batterie leer).
        """
        scanner, decoder = self.scanner, self.decoder
        if scanner is None or decoder is None:
            return
        try:
            image = scanner.scan()
        except gpio.GpioError as exc:
            log.error("Lenkstock-Fernbedienung abgeschaltet (bis zum Neustart des Dienstes): %s", exc)
            self.scanner = self.decoder = None
            for pin in scanner.cols:        # keine Spalte auf LOW stehen lassen
                try:
                    self.backend.release(pin)
                except gpio.GpioError:
                    pass
            return
        for name, kind in decoder.feed(image, now):
            log.debug("Taste %s (%s)", name, kind)
            self.link.send({"type": "button", "name": name, "event": kind})
        if decoder.ignored != self._key_ignored:
            self._key_ignored = decoder.ignored
            if decoder.ignored is not None:
                log.warning("Lenkstock: Kontakt %s (Spalte,Zeile) ist dauerhaft geschlossen – Taste "
                            "klemmt, Adern verbunden oder [car.steering] passt nicht. Wird "
                            "ignoriert, bis er wieder öffnet.", "%d,%d" % decoder.ignored)

    def tick(self, now: float) -> None:
        """Die langsamen Aufgaben, etwa zehnmal pro Sekunde."""
        if self.link.reconnected.is_set():
            self.link.reconnected.clear()
            self._resync()
        if self.link.shutdown_delay:
            self.power.shutdown_delay = self.link.shutdown_delay
        extend = self.link.take_extend()
        if extend:
            for event in self.power.extend(extend):
                log.info("Nachlauf verlängert: noch %s s", event["in"])
                self.link.send(event)
        raw = self._read_active(self.ignition_pin, self.ignition_active_low) \
            if self.ignition_pin >= 0 else True
        if self.power.state == POWEROFF:
            self._poweroff_watch(now, raw)
        for event in self.power.update(raw):
            self._power_event(event)
        self._light_tick(now)
        self._amp_tick(now)

    def _read_active(self, pin: int, active_low: bool) -> bool:
        level = self.backend.read(pin)
        return level == 0 if active_low else level == 1

    def _resync(self) -> None:
        """soundpi-core ist (wieder) da: sagen, wer wir sind und wie es steht."""
        self.link.send(self.hello())
        if self.power.ignition is not None:
            self.link.send({"type": "ignition", "on": self.power.ignition})
        if self.light is not None:
            self.link.send({"type": "light", "on": self.light})
        left = self.power.remaining()
        if left is not None:
            self.link.send({"type": "shutdown", "in": int(left + 0.999)})

    def _power_event(self, event: dict) -> None:
        kind = event["type"]
        if kind == "poweroff":
            self._poweroff()
            return
        if kind == "ignition":
            log.info("Zündung %s", "an" if event["on"] else "aus")
        elif kind == "shutdown":
            if not self.power.seen_on:
                log.warning("Zündung war seit dem Start nie an – ist der Eingang richtig "
                            "angeschlossen/eingestellt? Herunterfahren erst in %s s", event["in"])
            else:
                log.info("Nachlauf: Herunterfahren in %s s", event["in"])
        elif kind == "shutdown_cancel":
            log.info("Zündung wieder an – Herunterfahren abgebrochen")
        self.link.send(event)

    def _light_tick(self, now: float) -> None:
        if self.light_pin < 0:
            return
        try:
            raw = self._read_active(self.light_pin, self.light_active_low)
        except gpio.GpioError as exc:
            # Nicht fatal (siehe scan): der Nachtmodus richtet sich dann nach der Uhrzeit
            log.error("Licht-Eingang nicht mehr lesbar – abgeschaltet: %s", exc)
            self.light_pin = -1
            return
        if raw != self._light_raw:
            self._light_raw, self._light_since = raw, now
        first = self.light is None
        if first or (raw != self.light and now - self._light_since >= LIGHT_DEBOUNCE):
            self.light = raw
            log.info("Fahrlicht %s", "an" if raw else "aus")
            self.link.send({"type": "light", "on": raw})

    # -- Verstärker ----------------------------------------------------------------------------

    def _amp_level(self, on: bool) -> int:
        return int(on != self.amp_active_low)

    def _set_amp(self, on: bool) -> None:
        if self.amp_pin < 0 or on == self.amp_on:
            return
        try:
            self.backend.write(self.amp_pin, self._amp_level(on))
        except gpio.GpioError as exc:
            # Nicht fatal: Bräche der Dienst hier ab (womöglich mitten im Herunterfahren), bliebe
            # der Pi an. Lieber ein Knacken als eine leere Batterie. Der nächste Durchlauf versucht
            # es erneut.
            if not self._amp_error:
                log.error("Verstärker-Freigabe (GPIO %s) lässt sich nicht schalten: %s",
                          self.amp_pin, exc)
            self._amp_error = True
            return
        self._amp_error = False
        self.amp_on = on
        log.info("Verstärker %s", "ein" if on else "aus")

    def _amp_tick(self, now: float) -> None:
        if self.amp_pin < 0:
            return
        if self.power.state == POWEROFF:
            want = False
        else:
            last = self.link.last_ok if self.link.last_ok is not None else self._started
            if now - last > self.core_timeout:
                # soundpi-core fehlt: Ton läuft trotzdem (CamillaDSP startet allein). Bei Zündung an
                # einschalten; im Nachlauf nur an lassen, nicht neu einschalten.
                want = bool(self.power.ignition) or self.amp_on
                if want and not self._amp_fallback:
                    log.warning("soundpi-core seit %.0f s nicht erreichbar – Verstärker wird "
                                "trotzdem freigegeben", self.core_timeout)
                self._amp_fallback = True
            else:
                want = self.link.amp
                self._amp_fallback = False
        if not want:
            self._amp_since = None
            self._set_amp(False)
            return
        if self._amp_since is None:
            self._amp_since = now
        if now - self._amp_since >= self.amp_on_delay:
            self._set_amp(True)

    # -- Herunterfahren --------------------------------------------------------------------------

    def _poweroff(self) -> None:
        log.warning("Nachlauf vorbei – Verstärker aus, dann Herunterfahren")
        self._amp_since = None
        self._set_amp(False)                      # 1. Verstärker stumm (knackfrei)
        if self.amp_off_wait > 0:
            # 2. Warten, bis der Verstärker wirklich stumm ist – erst DANACH hält soundpi-core die
            #    Wiedergabe an und schaltet den Mixer stumm (Reihenfolge laut audio-chain.md 4.2).
            self.sleep(self.amp_off_wait)
        if self._ignition_back():
            return
        self.link.send({"type": "poweroff"})      # 3. soundpi-core: Musik anhalten, Zustand sichern
        if not self.link.flush(2.0):
            log.warning("soundpi-core hat 'poweroff' nicht bestätigt – fahre trotzdem herunter")
        if self._ignition_back():
            return
        self._run_poweroff()                      # 4. herunterfahren

    def _ignition_back(self) -> bool:
        """Letzter Blick auf die Zündung vor dem Poweroff-Kommando (danach gibt es kein Zurück).

        Liest der Eingang wieder "an", wird abgebrochen und von vorn begonnen: Ist die Zündung
        wirklich an, meldet der nächste Durchlauf "ignition on" (soundpi-core hebt die
        Stummschaltung dann wieder auf); war es nur eine Störung, beginnt ein neuer Nachlauf.
        """
        if self.ignition_pin < 0:
            return False
        try:
            back = self._read_active(self.ignition_pin, self.ignition_active_low)
        except gpio.GpioError as exc:
            log.error("Zündung nicht lesbar (%s) – fahre herunter", exc)
            return False
        if back:
            log.warning("Zündung ist wieder an – Herunterfahren abgebrochen")
            self.power.reset()
        return back

    def _run_poweroff(self) -> None:
        self.poweroff_at = self.clock()
        if not self.poweroff_cmd:
            log.warning("Herunterfahren nur simuliert (Fake-Backend ohne SOUNDPI_CAR_POWEROFF_CMD)")
            return
        try:
            self._poweroff_proc = subprocess.Popen(self.poweroff_cmd, stdin=subprocess.DEVNULL)
        except OSError as exc:
            log.error("Herunterfahren fehlgeschlagen (%s): %s", " ".join(self.poweroff_cmd), exc)

    def _poweroff_watch(self, now: float, ignition_raw: bool) -> None:
        """Nach dem Poweroff-Kommando: Fehler melden; läuft der Pi nach 90 s noch, reagieren."""
        proc = self._poweroff_proc
        if proc is not None and proc.poll() is not None:
            if proc.returncode != 0:
                log.error("Poweroff-Kommando endete mit Code %s", proc.returncode)
            self._poweroff_proc = None
        if self.poweroff_at is None or now - self.poweroff_at < POWEROFF_RETRY:
            return
        if ignition_raw:
            log.warning("Pi läuft noch und die Zündung ist wieder an – normaler Betrieb")
            self.power.reset()
        else:
            log.error("Pi läuft %d s nach dem Poweroff-Kommando noch – neuer Versuch", POWEROFF_RETRY)
            self._run_poweroff()

    def close(self) -> None:
        """Beim Beenden: Verstärker aus, Pins freigeben."""
        self._set_amp(False)                      # meldet einen Fehler selbst, wirft nicht
        self.link.stop()
        try:
            self.backend.close()
        except gpio.GpioError:
            pass
        log.info("soundpi-car beendet")


# ---------------------------------------------------------------------------------
# Start
# ---------------------------------------------------------------------------------

def load_config() -> dict:
    """Konfiguration laden. Ist die Datei kaputt, gilt die zuletzt gültige ``[car]``-Einstellung.

    ``config.load()`` fällt bei einem Tippfehler in der Datei auf die Standardwerte zurück – und
    dort ist ``car.enabled = false``. Der Dienst täte dann nichts mehr: Der Pi führe bei Zündung
    aus nie herunter und leerte die Batterie. Deshalb merkt sich der Dienst die letzte gültige
    Einstellung in seinem eigenen Ordner (``StateDirectory=`` der Unit, gehört root). Ohne
    ``STATE_DIRECTORY`` (Start von Hand, Tests) gibt es dieses Netz nicht.
    """
    cfg = config.load()
    state_dir = os.environ.get("STATE_DIRECTORY", "").split(":")[0]
    if not state_dir:
        return cfg
    keep = Path(state_dir) / "last-good.json"
    path = Path(os.environ.get("SOUNDPI_CONFIG") or config.DEFAULT_PATH)
    broken = False
    if path.is_file():
        try:
            with path.open("rb") as fh:
                tomllib.load(fh)
        except (OSError, tomllib.TOMLDecodeError):
            broken = True
    if broken:
        saved = read_json(keep, None)
        car = saved.get("car") if isinstance(saved, dict) else None
        if isinstance(car, dict) and car.get("enabled"):
            log.error("%s ist fehlerhaft – soundpi-car arbeitet mit der zuletzt gültigen "
                      "[car]-Einstellung weiter, damit der Pi bei Zündung aus herunterfährt", path)
            cfg["car"] = car
            if isinstance(saved.get("http_port"), int):
                cfg["general"]["http_port"] = saved["http_port"]
        else:
            log.error("%s ist fehlerhaft und es gibt keine frühere Einstellung – die Zündung wird "
                      "NICHT überwacht, der Pi fährt nicht von selbst herunter", path)
        return cfg
    try:
        if cfg["car"].get("enabled"):
            data = {"car": cfg["car"], "http_port": int(cfg["general"]["http_port"])}
            if read_json(keep, None) != data:
                write_json_atomic(keep, data, 0o600)
        elif keep.exists():
            keep.unlink()       # bewusst abgeschaltet: später nicht wieder aufleben lassen
    except (OSError, TypeError, ValueError) as exc:
        log.warning("Letzte gültige Einstellung nicht gesichert (%s): %s", keep, exc)
    return cfg


def main() -> int:
    logging.basicConfig(level=os.environ.get("SOUNDPI_LOGLEVEL", "INFO"), stream=sys.stderr,
                        format="%(levelname)s %(name)s: %(message)s")
    stop = threading.Event()
    daemon: CarDaemon | None = None

    def on_signal(signum, _frame) -> None:
        # Erst die Schalter setzen, dann protokollieren: Scheitert die Ausgabe (das Signal kann
        # mitten in einem anderen Schreibzugriff auf stderr eintreffen), endet der Dienst trotzdem.
        stop.set()
        if daemon:
            daemon.stop()
        log.info("Signal %s – beende", signal.Signals(signum).name)

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)

    cfg = load_config()
    car = cfg["car"]
    if not car.get("enabled"):
        # Nicht beenden: mit Restart=always startete systemd den Dienst sonst endlos neu.
        log.info("car.enabled = false – nichts zu tun (Dienst wartet nur)")
        while not stop.wait(3600):
            pass
        return 0

    name = os.environ.get("SOUNDPI_CAR_BACKEND", "lgpio")
    try:
        backend = gpio.open_backend(name, int(car.get("gpio_chip", 0)))
    except gpio.GpioUnavailable as exc:
        log.error("%s", exc)
        return 1
    except gpio.GpioError as exc:
        log.error("GPIO nicht nutzbar: %s", exc)
        return 2

    url = os.environ.get("SOUNDPI_URL") or f"http://127.0.0.1:{int(cfg['general']['http_port'])}"
    cmd_text = os.environ.get("SOUNDPI_CAR_POWEROFF_CMD")
    if cmd_text is None:
        # Mit nachgebildeten Pins niemals den Rechner ausschalten, auf dem gerade entwickelt wird
        poweroff_cmd = None if backend.name == "fake" else ["systemctl", "poweroff"]
    else:
        poweroff_cmd = shlex.split(cmd_text) or None

    daemon = CarDaemon(cfg, backend, url, poweroff_cmd)
    try:
        daemon.setup()
    except gpio.GpioError as exc:
        log.error("GPIO-Einrichtung fehlgeschlagen: %s", exc)
        daemon.close()
        return 2
    if stop.is_set():
        daemon.close()
        return 0
    try:
        daemon.run()
    except gpio.GpioError as exc:
        log.error("GPIO-Fehler im Betrieb: %s", exc)
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001 – alles Unerwartete: Code 3, systemd startet neu
        log.exception("Unerwarteter Fehler")
        sys.exit(3)
