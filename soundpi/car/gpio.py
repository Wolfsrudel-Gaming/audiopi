"""Dünne GPIO-Schicht für den Dienst soundpi-car.

Zwei Backends mit derselben Schnittstelle:

- ``lgpio``: echte Pins über das Paket ``python3-lgpio`` (Zeichengerät /dev/gpiochipN).
- ``fake``:  für Tests und zum Ausprobieren am PC. Pegel lassen sich per Methode oder über eine
  kleine Textdatei setzen, Schreibzugriffe werden mitgeschrieben, geschlossene Kontakte
  einer Schaltmatrix werden elektrisch nachgebildet (inklusive Geistertasten).

Nur Standardbibliothek. ``lgpio`` wird erst beim Öffnen des echten Backends importiert.

HINWEIS: Der lgpio-Teil konnte hier NICHT auf Hardware laufen. Er ist gegen den Quelltext der
Bibliothek geprüft (github.com/joan2937/lg: ``PY_LGPIO/lgpio_extra.py``, ``lgGpio.c``,
``lgpio.h``) und gegen die Doku https://abyz.me.uk/lg/py_lgpio.html:

- ``gpiochip_open(gpiochip)`` -> Handle; ``gpiochip_close(handle)``
- ``gpio_claim_input(handle, gpio, lFlags=0)``; ``gpio_claim_output(handle, gpio, level=0, lFlags=0)``
- ``gpio_read(handle, gpio)`` -> 0/1; ``gpio_write(handle, gpio, level)``; ``gpio_free(handle, gpio)``
- Flags: ``SET_OPEN_DRAIN`` = 8, ``SET_PULL_UP`` = 32, ``SET_PULL_DOWN`` = 64, ``SET_PULL_NONE`` = 128
- Fehler: Ausnahme ``lgpio.error`` (solange ``lgpio.exceptions`` True ist – das ist der Standard)
- Ein einzeln beanspruchter Pin darf mit ``gpio_claim_input``/``gpio_claim_output`` in die andere
  Richtung umgeschaltet werden: ``lgGpio.c`` gibt ihn dabei selbst frei ("auto free if singleton").
  Ist er schon Ausgang, tut ``gpio_claim_output`` NICHTS (auch den Pegel setzt es dann nicht).
- Beim Import legt das Python-Modul im Arbeitsverzeichnis eine Datei ``.lgd-nfyN`` an (FIFO für
  Benachrichtigungen). Deshalb wechselt ``LgpioBackend`` vorher in ein eigenes Verzeichnis.
"""

from __future__ import annotations

import logging
import os
import tempfile
import threading
import time

log = logging.getLogger(__name__)

PULL_UP = "up"
PULL_DOWN = "down"
PULL_NONE = "none"

# Pins, die der WM8960-HAT braucht. Ein versehentlich umgeschalteter I2S-/I2C-Pin legt den Ton lahm.
# GPIO 17 ist der Taster auf dem HAT (schaltet nach Masse): als Ausgang auf HIGH wäre ein
# Tastendruck ein Kurzschluss.
RESERVED_PINS = {2: "I2C (Codec)", 3: "I2C (Codec)", 17: "Taster auf dem HAT",
                 18: "I2S", 19: "I2S", 20: "I2S", 21: "I2S"}


class GpioError(Exception):
    """Ein GPIO-Zugriff ist fehlgeschlagen (Pin belegt, Chip fehlt …)."""


class GpioUnavailable(GpioError):
    """Das Backend gibt es auf diesem Rechner nicht (z. B. python3-lgpio nicht installiert)."""


class Backend:
    """Schnittstelle. Pegel sind immer elektrische Pegel (0 = LOW, 1 = HIGH), BCM-Nummern."""

    name = "?"

    def setup_input(self, pin: int, pull: str = PULL_NONE) -> None:
        raise NotImplementedError

    def setup_output(self, pin: int, level: int = 0) -> None:
        raise NotImplementedError

    def setup_open_drain(self, pin: int) -> None:
        """Pin für Open-Drain-Betrieb vorbereiten; danach ist er losgelassen (hochohmig)."""
        raise NotImplementedError

    def drive_low(self, pin: int) -> None:
        """Open-Drain-Pin aktiv auf LOW ziehen."""
        raise NotImplementedError

    def release(self, pin: int) -> None:
        """Open-Drain-Pin loslassen (hochohmig, mit Pull-up). Nie aktiv HIGH treiben."""
        raise NotImplementedError

    def read(self, pin: int) -> int:
        raise NotImplementedError

    def write(self, pin: int, level: int) -> None:
        raise NotImplementedError

    def close(self) -> None:
        pass


# ---------------------------------------------------------------------------------
# Fake-Backend
# ---------------------------------------------------------------------------------

class FakeBackend(Backend):
    """Nachgebildete Pins.

    - ``set_level(pin, 0|1)``: Pegel, den die Außenwelt an einen Eingang legt (None = nichts dran).
    - ``close_contact(a, b)`` / ``open_contact(a, b)``: Schalter zwischen zwei Pins (Matrix-Taste).
      Beim Lesen wird das ganze so verbundene Netz betrachtet: zieht irgendein Pin darin auf LOW,
      ist das Netz LOW – genau so entstehen in einer Matrix ohne Dioden die Geistertasten.
    - ``writes``: Liste aller Schreibzugriffe ``(pin, pegel)`` in Reihenfolge; ``history`` zusätzlich
      mit Zeitstempel ``(monotonic, pin, pegel)``.
    - ``levels_file``: Textdatei mit Zeilen ``27=0`` – wird bei Änderung neu gelesen
      (zum Ausprobieren des Dienstes am PC: ``SOUNDPI_CAR_FAKE_FILE``).
    """

    name = "fake"

    def __init__(self, levels: dict[int, int] | None = None, levels_file: str | None = None):
        self._lock = threading.RLock()
        self.modes: dict[int, str] = {}        # "in" | "out" | "od"
        self.pulls: dict[int, str] = {}
        self.out: dict[int, int] = {}          # vom Pi getriebener Pegel (bei "od": 0 = zieht, 1 = los)
        self.levels: dict[int, int] = dict(levels or {})
        self.contacts: set[frozenset[int]] = set()
        self.writes: list[tuple[int, int]] = []
        self.history: list[tuple[float, int, int]] = []
        self.closed = False
        self._file = levels_file
        self._file_sig: tuple | None = None
        self._file_checked = 0.0

    # -- Bedienung aus Tests ---------------------------------------------------------

    def set_level(self, pin: int, level: int | None) -> None:
        with self._lock:
            if level is None:
                self.levels.pop(pin, None)
            else:
                self.levels[pin] = 1 if level else 0

    def close_contact(self, a: int, b: int) -> None:
        with self._lock:
            self.contacts.add(frozenset((a, b)))

    def open_contact(self, a: int, b: int) -> None:
        with self._lock:
            self.contacts.discard(frozenset((a, b)))

    def open_all(self) -> None:
        with self._lock:
            self.contacts.clear()

    def level_of(self, pin: int) -> int | None:
        """Zuletzt geschriebener Pegel eines Ausgangs (None = nie geschrieben)."""
        with self._lock:
            return self.out.get(pin)

    # -- Backend-Schnittstelle ---------------------------------------------------------

    def setup_input(self, pin: int, pull: str = PULL_NONE) -> None:
        with self._lock:
            self.modes[pin] = "in"
            self.pulls[pin] = pull
            self.out.pop(pin, None)

    def setup_output(self, pin: int, level: int = 0) -> None:
        with self._lock:
            self.modes[pin] = "out"
            self._record(pin, level)

    def setup_open_drain(self, pin: int) -> None:
        with self._lock:
            self.modes[pin] = "od"
            self.pulls[pin] = PULL_UP
            self.out[pin] = 1

    def drive_low(self, pin: int) -> None:
        with self._lock:
            self._need(pin, "od")
            self.out[pin] = 0

    def release(self, pin: int) -> None:
        with self._lock:
            self._need(pin, "od")
            self.out[pin] = 1

    def write(self, pin: int, level: int) -> None:
        with self._lock:
            self._need(pin, "out")
            self._record(pin, level)

    def read(self, pin: int) -> int:
        with self._lock:
            if pin not in self.modes:
                raise GpioError(f"GPIO {pin} ist nicht eingerichtet")
            self._reload_file()
            net = self._net(pin)
            driven = [self.out[p] for p in net if self.modes.get(p) == "out"]
            pulled_low = any(self.modes.get(p) == "od" and self.out.get(p) == 0 for p in net)
            if pulled_low or 0 in driven:
                return 0
            if 1 in driven:
                return 1
            outside = [self.levels[p] for p in net if p in self.levels]
            if outside:
                return 0 if 0 in outside else 1
            if any(self.pulls.get(p) == PULL_UP for p in net if self.modes.get(p) in ("in", "od")):
                return 1
            return 0

    def close(self) -> None:
        self.closed = True

    # -- intern -------------------------------------------------------------------------

    def _need(self, pin: int, mode: str) -> None:
        if self.modes.get(pin) != mode:
            raise GpioError(f"GPIO {pin} ist nicht als '{mode}' eingerichtet")

    def _record(self, pin: int, level: int) -> None:
        level = 1 if level else 0
        self.out[pin] = level
        self.writes.append((pin, level))
        self.history.append((time.monotonic(), pin, level))
        log.debug("fake: GPIO %s <- %s", pin, level)

    def _net(self, pin: int) -> set[int]:
        net, todo = {pin}, [pin]
        while todo:
            cur = todo.pop()
            for contact in self.contacts:
                if cur in contact:
                    for other in contact:
                        if other not in net:
                            net.add(other)
                            todo.append(other)
        return net

    def _reload_file(self) -> None:
        if not self._file:
            return
        now = time.monotonic()
        if now - self._file_checked < 0.1:
            return
        self._file_checked = now
        try:
            st = os.stat(self._file)
            sig = (st.st_mtime_ns, st.st_size)
            if sig == self._file_sig:
                return
            with open(self._file, encoding="utf-8") as fh:
                text = fh.read()
            self._file_sig = sig
        except OSError:
            return
        for line in text.splitlines():
            key, sep, value = line.partition("=")
            try:
                if sep:
                    self.levels[int(key.strip())] = 1 if int(value.strip()) else 0
            except ValueError:
                continue


# ---------------------------------------------------------------------------------
# lgpio-Backend (auf Hardware ungetestet, siehe Kopf der Datei)
# ---------------------------------------------------------------------------------

def _private_workdir() -> None:
    """In ein eigenes, beschreibbares Verzeichnis wechseln, bevor lgpio importiert wird.

    Das Python-Modul lgpio öffnet beim Import ``.lgd-nfyN`` im Arbeitsverzeichnis. Ohne diesen
    Wechsel läge die Datei in ``/`` oder der Import scheiterte in einem schreibgeschützten Ordner.
    """
    wanted = os.environ.get("SOUNDPI_CAR_RUNDIR", "/run/soundpi-car")
    try:
        os.makedirs(wanted, mode=0o700, exist_ok=True)
        os.chdir(wanted)
        return
    except OSError as exc:
        log.debug("Arbeitsverzeichnis %s nicht nutzbar: %s", wanted, exc)
    try:
        os.chdir(tempfile.mkdtemp(prefix="soundpi-car-"))
    except OSError as exc:
        log.warning("Kein eigenes Arbeitsverzeichnis für lgpio: %s", exc)


class LgpioBackend(Backend):
    """Echte Pins über lgpio.

    Open-Drain für die Matrix-Spalten, zwei Arten (Umgebungsvariable ``SOUNDPI_CAR_OPEN_DRAIN``):

    - ``switch`` (Standard): Pin wird zwischen "Eingang mit Pull-up" und "Ausgang LOW" umgeschaltet.
      Braucht nur die einfachsten Funktionen von lgpio; kostet zwei Systemaufrufe je Umschaltung.
    - ``flag``: Pin wird einmal als Ausgang mit ``SET_OPEN_DRAIN`` beansprucht, danach genügt
      ``gpio_write``. Der BCM2711 kennt kein Open-Drain; der Kernel bildet es nach, indem er bei
      "1" auf Eingang schaltet. ANNAHME: das Verhalten ist aus der Kernel-Doku abgeleitet
      (gpiolib, "open drain emulation") und hier nicht gemessen.

    Losgelassene Spalten bekommen in beiden Fällen einen Pull-up. Das ist wichtig: GPIO 9–27 haben
    nach dem Einschalten einen Pull-down; eine gedrückte Taste würde sonst ihre Zeile über diesen
    Pull-down auf einen halben Pegel ziehen.
    """

    name = "lgpio"

    def __init__(self, chip: int = 0, open_drain: str | None = None):
        _private_workdir()
        try:
            import lgpio  # noqa: PLC0415 – absichtlich erst hier
        except ImportError as exc:
            raise GpioUnavailable(
                "Das Python-Modul 'lgpio' fehlt. Bitte installieren: sudo apt install python3-lgpio "
                "(soundpi-car läuft mit dem System-Python, nicht im venv)") from exc
        except OSError as exc:  # z. B. Arbeitsverzeichnis nicht beschreibbar
            raise GpioError(f"lgpio lässt sich nicht laden: {exc}") from exc
        self._lg = lgpio
        self._od_flag = (open_drain or os.environ.get("SOUNDPI_CAR_OPEN_DRAIN", "switch")) == "flag"
        self._pull = {PULL_UP: lgpio.SET_PULL_UP, PULL_DOWN: lgpio.SET_PULL_DOWN,
                      PULL_NONE: lgpio.SET_PULL_NONE}
        self._claimed: set[int] = set()
        self._h = self._call("gpiochip_open", int(chip))

    def _call(self, func: str, *args):
        try:
            return getattr(self._lg, func)(*args)
        except Exception as exc:  # noqa: BLE001 – lgpio.error, TypeError bei kaputter Installation …
            raise GpioError(f"lgpio.{func}{args}: {exc}") from exc

    def setup_input(self, pin: int, pull: str = PULL_NONE) -> None:
        self._call("gpio_claim_input", self._h, pin, self._pull[pull])
        self._claimed.add(pin)

    def setup_output(self, pin: int, level: int = 0) -> None:
        level = 1 if level else 0
        self._call("gpio_claim_output", self._h, pin, level)
        self._call("gpio_write", self._h, pin, level)  # falls der Pin schon Ausgang war
        self._claimed.add(pin)

    def setup_open_drain(self, pin: int) -> None:
        if self._od_flag:
            self._call("gpio_claim_output", self._h, pin, 1,
                       self._lg.SET_OPEN_DRAIN | self._lg.SET_PULL_UP)
            self._call("gpio_write", self._h, pin, 1)
        else:
            self._call("gpio_claim_input", self._h, pin, self._lg.SET_PULL_UP)
        self._claimed.add(pin)

    def drive_low(self, pin: int) -> None:
        if self._od_flag:
            self._call("gpio_write", self._h, pin, 0)
        else:
            self._call("gpio_claim_output", self._h, pin, 0)

    def release(self, pin: int) -> None:
        if self._od_flag:
            self._call("gpio_write", self._h, pin, 1)
        else:
            self._call("gpio_claim_input", self._h, pin, self._lg.SET_PULL_UP)

    def read(self, pin: int) -> int:
        return 1 if self._call("gpio_read", self._h, pin) else 0

    def write(self, pin: int, level: int) -> None:
        self._call("gpio_write", self._h, pin, 1 if level else 0)

    def close(self) -> None:
        for pin in sorted(self._claimed):
            try:
                self._lg.gpio_free(self._h, pin)
            except Exception:  # noqa: BLE001
                pass
        self._claimed.clear()
        try:
            self._lg.gpiochip_close(self._h)
        except Exception:  # noqa: BLE001
            pass


def open_backend(name: str = "lgpio", chip: int = 0) -> Backend:
    """Backend öffnen. ``fake`` liest Startpegel aus der Umgebung (nur zum Ausprobieren):

    ``SOUNDPI_CAR_FAKE_LEVELS="27=0,12=1"`` und/oder ``SOUNDPI_CAR_FAKE_FILE=/pfad/pegel.txt``.
    """
    if name == "fake":
        levels: dict[int, int] = {}
        for part in os.environ.get("SOUNDPI_CAR_FAKE_LEVELS", "").split(","):
            key, sep, value = part.partition("=")
            try:
                if sep:
                    levels[int(key)] = 1 if int(value) else 0
            except ValueError:
                log.warning("SOUNDPI_CAR_FAKE_LEVELS: '%s' nicht verstanden", part)
        return FakeBackend(levels, os.environ.get("SOUNDPI_CAR_FAKE_FILE") or None)
    if name == "lgpio":
        return LgpioBackend(chip)
    raise GpioUnavailable(f"Unbekanntes GPIO-Backend '{name}' (möglich: lgpio, fake)")
