"""LgpioBackend gegen ein Modell der Bibliothek lgpio.

Das echte lgpio gibt es nur auf dem Pi. Damit die Aufruffolgen trotzdem geprüft sind, bildet das
Modul unten das Verhalten nach, das im Quelltext der Bibliothek steht (github.com/joan2937/lg,
``lgGpio.c`` und ``PY_LGPIO/lgpio_extra.py``, gelesen am 2026-12-04):

- ``gpio_claim_input`` auf einem Pin, der schon Eingang ist, tut NICHTS (auch die Flags bleiben);
  ``gpio_claim_output`` auf einem Ausgang tut NICHTS (auch der Pegel bleibt) – ``xSetAsInput`` /
  ``xSetAsOutput``: "nothing to do, already an input/output".
- Wechselt die Richtung, wird der einzelne Pin erst freigegeben und dann neu beansprucht
  ("do auto free if singleton").
- ``gpio_write`` auf einem Eingang macht ihn stillschweigend zum Ausgang OHNE Flags
  ("auto set output if a singleton") – also auch ohne Open-Drain. Das wäre für eine
  Matrix-Spalte gefährlich und darf nie vorkommen.
- Fehler kommen als Ausnahme ``lgpio.error``.
- Beim Import wird im Arbeitsverzeichnis ``.lgd-nfy<N>`` geöffnet.

Das ersetzt keinen Test auf dem Pi: Ob der Kernel Open-Drain so nachbildet wie angenommen, zeigt
erst die Hardware.
"""

import os
import sys

import pytest

from soundpi.car import gpio
from soundpi.car.matrix import MatrixScanner

COLS, ROWS = [5, 6, 26], [22, 23, 16]
AMP, IGN = 25, 27

MODEL = r'''
import os

IMPORT_CWD = os.getcwd()
open(".lgd-nfy0", "wb").close()          # wie das echte Modul: Hilfsdatei im Arbeitsverzeichnis

exceptions = True
SET_ACTIVE_LOW, SET_OPEN_DRAIN, SET_OPEN_SOURCE = 4, 8, 16
SET_PULL_UP, SET_PULL_DOWN, SET_PULL_NONE = 32, 64, 128


class error(Exception):
    pass


lines = {}            # gpio -> {"mode": "in" | "out", "flags": int, "level": int}
contacts = set()      # frozenset({a, b}): geschlossener Schalter zwischen zwei Pins
outside = {}          # gpio -> Pegel von außen
busy = set()          # Pins, die schon jemand anderes hält (z. B. der Kernel)
calls = []            # (name, argumente) in Reihenfolge
chips = {}            # handle -> offen?
checks = []           # Funktionen, die nach jeder Zustandsänderung laufen


def _changed():
    for check in checks:
        check()


def _handle(handle):
    if not chips.get(handle):
        raise error("bad handle")


def _claim(gpio, mode, flags, level=0):
    if gpio in busy:
        raise error("GPIO busy")
    lines[gpio] = {"mode": mode, "flags": int(flags), "level": 1 if level else 0}
    _changed()


def gpiochip_open(gpiochip):
    calls.append(("gpiochip_open", (gpiochip,)))
    if gpiochip != 0:
        raise error("can not open gpiochip")
    handle = len(chips)
    chips[handle] = True
    return handle


def gpiochip_close(handle):
    calls.append(("gpiochip_close", (handle,)))
    _handle(handle)
    chips[handle] = False
    lines.clear()                        # der Kernel gibt alle Leitungen frei
    return 0


def gpio_claim_input(handle, gpio, lFlags=0):
    calls.append(("gpio_claim_input", (handle, gpio, lFlags)))
    _handle(handle)
    if lines.get(gpio, {}).get("mode") == "in":
        return 0                         # "nothing to do, already an input"
    lines.pop(gpio, None)                # "auto free if singleton"
    _changed()                           # dazwischen ist der Pin frei = hochohmig
    _claim(gpio, "in", lFlags)
    return 0


def gpio_claim_output(handle, gpio, level=0, lFlags=0):
    calls.append(("gpio_claim_output", (handle, gpio, level, lFlags)))
    _handle(handle)
    if lines.get(gpio, {}).get("mode") == "out":
        return 0                         # "nothing to do, already an output"
    lines.pop(gpio, None)
    _changed()
    _claim(gpio, "out", lFlags, level)
    return 0


def gpio_free(handle, gpio):
    calls.append(("gpio_free", (handle, gpio)))
    _handle(handle)
    lines.pop(gpio, None)
    _changed()
    return 0


def gpio_write(handle, gpio, level):
    calls.append(("gpio_write", (handle, gpio, level)))
    _handle(handle)
    line = lines.get(gpio)
    if line and line["mode"] == "out":
        line["level"] = 1 if level else 0
        _changed()
    else:
        lines.pop(gpio, None)            # "auto set output if a singleton" – ohne Flags!
        _claim(gpio, "out", 0, level)
    return 0


def drives_low(gpio):
    line = lines.get(gpio)
    return bool(line) and line["mode"] == "out" and line["level"] == 0


def drives_high(gpio):
    """Aktiv HIGH: Ausgang auf 1 ohne Open-Drain (mit Open-Drain lässt der Kernel den Pin los)."""
    line = lines.get(gpio)
    return (bool(line) and line["mode"] == "out" and line["level"] == 1
            and not line["flags"] & SET_OPEN_DRAIN)


def _net(gpio):
    net, todo = {gpio}, [gpio]
    while todo:
        cur = todo.pop()
        for contact in contacts:
            if cur in contact:
                for other in contact - net:
                    net.add(other)
                    todo.append(other)
    return net


def gpio_read(handle, gpio):
    calls.append(("gpio_read", (handle, gpio)))
    _handle(handle)
    if gpio not in lines:
        _claim(gpio, "in", 0)
    net = _net(gpio)
    if any(drives_low(p) for p in net) or any(outside.get(p) == 0 for p in net):
        return 0
    if any(drives_high(p) for p in net) or any(outside.get(p) == 1 for p in net):
        return 1
    return 1 if any(lines.get(p, {}).get("flags", 0) & SET_PULL_UP for p in net) else 0
'''


@pytest.fixture
def lg(tmp_path, monkeypatch):
    """Modell als Modul ``lgpio`` bereitstellen; liefert (modul, arbeitsverzeichnis)."""
    moddir = tmp_path / "modul"
    moddir.mkdir()
    (moddir / "lgpio.py").write_text(MODEL)
    rundir = tmp_path / "run"
    monkeypatch.chdir(tmp_path)                           # stellt das Verzeichnis am Ende wieder her
    monkeypatch.syspath_prepend(str(moddir))
    monkeypatch.delitem(sys.modules, "lgpio", raising=False)
    monkeypatch.setenv("SOUNDPI_CAR_RUNDIR", str(rundir))
    monkeypatch.delenv("SOUNDPI_CAR_OPEN_DRAIN", raising=False)
    yield rundir
    sys.modules.pop("lgpio", None)


def model():
    return sys.modules["lgpio"]


def test_import_happens_in_the_private_run_directory(lg):
    backend = gpio.LgpioBackend()
    assert backend.name == "lgpio"
    m = model()
    assert os.path.samefile(m.IMPORT_CWD, lg)             # erst wechseln, dann importieren
    assert (lg / ".lgd-nfy0").exists()
    assert m.calls == [("gpiochip_open", (0,))]


def test_amp_output_ignition_input_and_pulls(lg):
    b = gpio.LgpioBackend()
    m = model()
    b.setup_output(AMP, 0)
    assert m.lines[AMP] == {"mode": "out", "flags": 0, "level": 0}
    b.write(AMP, 1)
    assert m.lines[AMP]["level"] == 1
    # Noch einmal einrichten (Pin ist schon Ausgang): lgpio beansprucht nicht neu und setzt den
    # Pegel nicht – der Pegel muss trotzdem stimmen ("aus" beim Start des Dienstes!)
    b.setup_output(AMP, 0)
    assert m.lines[AMP]["level"] == 0
    for pull, flag in ((gpio.PULL_UP, m.SET_PULL_UP), (gpio.PULL_DOWN, m.SET_PULL_DOWN),
                       (gpio.PULL_NONE, m.SET_PULL_NONE)):
        m.lines.pop(IGN, None)
        b.setup_input(IGN, pull)
        assert m.lines[IGN] == {"mode": "in", "flags": flag, "level": 0}
    m.lines.pop(IGN)
    b.setup_input(IGN, gpio.PULL_UP)
    assert b.read(IGN) == 1                               # Ruhepegel über den Pull-up
    m.outside[IGN] = 0
    assert b.read(IGN) == 0
    # Argumentreihenfolge: (handle, gpio, pegel|flags) – wie in lgpio_extra.py
    assert ("gpio_claim_output", (0, AMP, 0, 0)) in m.calls
    assert ("gpio_claim_input", (0, IGN, m.SET_PULL_UP)) in m.calls
    assert ("gpio_write", (0, AMP, 1)) in m.calls and ("gpio_read", (0, IGN)) in m.calls


@pytest.mark.parametrize("mode", ["switch", "flag"])
def test_matrix_scan_never_drives_high_and_never_two_columns(lg, mode):
    b = gpio.LgpioBackend(open_drain=mode)
    m = model()
    problems = []
    most_low = [0]

    def check():
        low = [c for c in COLS if m.drives_low(c)]
        most_low[0] = max(most_low[0], len(low))
        if len(low) > 1:
            problems.append(f"zwei Spalten zugleich auf LOW: {low}")
        for pin in COLS + ROWS:
            if m.drives_high(pin):
                problems.append(f"GPIO {pin} aktiv auf HIGH")
        for row in ROWS:
            if row in m.lines and m.lines[row]["mode"] != "in":
                problems.append(f"Zeile {row} ist kein Eingang")

    m.checks.append(check)
    scanner = MatrixScanner(b, COLS, ROWS, settle=0)
    scanner.setup()
    for row in ROWS:
        assert m.lines[row] == {"mode": "in", "flags": m.SET_PULL_UP, "level": 0}
    assert scanner.scan() == frozenset()
    # jeder einzelne Kontakt
    for ci, col in enumerate(COLS):
        for ri, row in enumerate(ROWS):
            m.contacts.add(frozenset((col, row)))
            assert scanner.scan() == frozenset({(ci, ri)})
            m.contacts.clear()
    # zwei Tasten einer Zeile (die Lage, in der HIGH an einer Spalte ein Kurzschluss wäre)
    m.contacts.update({frozenset((COLS[0], ROWS[1])), frozenset((COLS[2], ROWS[1]))})
    assert scanner.scan() == frozenset({(0, 1), (2, 1)})
    # drei Ecken eines Rechtecks -> die vierte erscheint als Geistertaste
    m.contacts.add(frozenset((COLS[0], ROWS[2])))
    assert scanner.scan() == frozenset({(0, 1), (2, 1), (0, 2), (2, 2)})
    m.contacts.clear()
    for _ in range(50):
        scanner.scan()
    assert problems == []
    assert most_low[0] == 1                               # es wurde wirklich getrieben
    # nach der Abfrage: alle Spalten losgelassen und mit Pull-up
    for col in COLS:
        line = m.lines[col]
        assert not m.drives_low(col) and line["flags"] & m.SET_PULL_UP
        if mode == "flag":
            assert line["mode"] == "out" and line["flags"] & m.SET_OPEN_DRAIN and line["level"] == 1
        else:
            assert line["mode"] == "in"
    if mode == "switch":
        # in dieser Betriebsart wird eine Spalte nie mit gpio_write angefasst (das machte sie bei
        # einem Eingang stillschweigend zum Push-Pull-Ausgang)
        assert not [c for c in m.calls if c[0] == "gpio_write" and c[1][1] in COLS]
    else:
        # hier nur nach dem Beanspruchen mit Open-Drain
        first = {c: next(i for i, call in enumerate(m.calls) if call[1][1:2] == (c,)) for c in COLS}
        for col in COLS:
            assert m.calls[first[col]] == ("gpio_claim_output",
                                           (0, col, 1, m.SET_OPEN_DRAIN | m.SET_PULL_UP))


@pytest.mark.parametrize("mode", ["switch", "flag"])
def test_column_is_released_when_reading_a_row_fails(lg, mode):
    b = gpio.LgpioBackend(open_drain=mode)
    m = model()
    scanner = MatrixScanner(b, COLS, ROWS, settle=0)
    scanner.setup()
    real_read = m.gpio_read

    def broken_read(handle, pin):
        if pin == ROWS[1]:
            raise m.error("bad read")
        return real_read(handle, pin)

    m.gpio_read = broken_read
    with pytest.raises(gpio.GpioError):
        scanner.scan()
    assert not any(m.drives_low(c) or m.drives_high(c) for c in COLS)


def test_errors_become_gpio_errors_and_close_frees_everything(lg):
    b = gpio.LgpioBackend()
    m = model()
    m.busy.add(24)                                        # hält der Kernel (gpio-poweroff)
    with pytest.raises(gpio.GpioError) as err:
        b.setup_output(24, 0)
    assert "busy" in str(err.value) and not isinstance(err.value, gpio.GpioUnavailable)
    b.setup_output(AMP, 0)
    b.write(AMP, 1)
    b.setup_input(IGN, gpio.PULL_UP)
    b.close()
    assert m.lines == {} and m.chips == {0: False}        # Verstärker-Pin frei = hochohmig
    freed = [c[1][1] for c in m.calls if c[0] == "gpio_free"]
    assert sorted(freed) == [AMP, IGN] and m.calls[-1] == ("gpiochip_close", (0,))
    b.close()                                             # zweimal schließen stört nicht


def test_wrong_chip_and_missing_module(lg, monkeypatch):
    with pytest.raises(gpio.GpioError) as err:
        gpio.LgpioBackend(chip=7)
    assert not isinstance(err.value, gpio.GpioUnavailable)   # Neustart sinnvoll (Code 2)
    # Modul fehlt -> GpioUnavailable (Code 1, kein Neustart)
    sys.modules.pop("lgpio", None)
    monkeypatch.setattr(sys, "path", [p for p in sys.path if not p.endswith("modul")])
    monkeypatch.setitem(sys.modules, "lgpio", None)       # Import schlägt mit ImportError fehl
    with pytest.raises(gpio.GpioUnavailable) as err:
        gpio.LgpioBackend()
    assert "python3-lgpio" in str(err.value)
