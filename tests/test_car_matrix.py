"""Lenkstock-Matrix: Abfrage und Auswertung mit dem Fake-Backend."""

import pytest

from soundpi import config
from soundpi.car import gpio
from soundpi.car.matrix import MatrixDecoder, MatrixScanner, parse_pos

STEERING = config.defaults("car")["car"]["steering"]
COLS, ROWS = STEERING["cols"], STEERING["rows"]
POS = {name: parse_pos(pos) for pos, name in STEERING["keys"].items()}
WHEEL = [parse_pos(p) for p in STEERING["wheel"]]


class Rig:
    """Scanner + Decoder an einem Fake-Backend, mit künstlicher Zeit (10 ms je Abfrage)."""

    def __init__(self, settle=True, **decoder_args):
        self.backend = gpio.FakeBackend()
        self.scanner = MatrixScanner(self.backend, COLS, ROWS, settle=0)
        self.scanner.setup()
        args = dict(wheel_invert=False, long_press=0.8)
        args.update(decoder_args)
        self.decoder = MatrixDecoder(STEERING["keys"], STEERING["wheel"], **args)
        self.now = 0.0
        if settle:
            self.scans(3)       # erstes entprelltes Bild: nichts gedrückt, Rad zwischen zwei Rastungen

    def contact(self, pos, closed=True):
        col, row = COLS[pos[0]], ROWS[pos[1]]
        (self.backend.close_contact if closed else self.backend.open_contact)(col, row)

    def press(self, name):
        self.contact(POS[name])

    def release(self, name):
        self.contact(POS[name], False)

    def wheel(self, index):
        """Rad auf eine Rastung stellen (None = zwischen zwei Rastungen)."""
        for pos in WHEEL:
            self.contact(pos, False)
        if index is not None:
            self.contact(WHEEL[index])

    def scans(self, count=5):
        events = []
        for _ in range(count):
            self.now += 0.01
            events += self.decoder.feed(self.scanner.scan(), self.now)
        return events

    def hold(self, seconds):
        return self.scans(round(seconds / 0.01))


def test_fake_backend_basics(tmp_path):
    b = gpio.FakeBackend()
    b.setup_input(27, gpio.PULL_UP)
    b.setup_input(12, gpio.PULL_DOWN)
    assert (b.read(27), b.read(12)) == (1, 0)             # Ruhepegel = Pull
    b.set_level(27, 0)
    b.set_level(12, 1)
    assert (b.read(27), b.read(12)) == (0, 1)
    b.set_level(27, None)
    assert b.read(27) == 1
    b.setup_output(25, 0)
    b.write(25, 1)
    b.write(25, 0)
    assert b.writes == [(25, 0), (25, 1), (25, 0)] and b.level_of(25) == 0
    assert [h[1:] for h in b.history] == b.writes
    with pytest.raises(gpio.GpioError):
        b.write(27, 1)                                    # Eingang lässt sich nicht schreiben
    with pytest.raises(gpio.GpioError):
        b.read(4)                                         # nie eingerichtet
    with pytest.raises(gpio.GpioError):
        b.drive_low(25)                                   # kein Open-Drain-Pin
    # Pegel aus einer Datei (zum Ausprobieren des Dienstes am PC)
    f = tmp_path / "pegel.txt"
    f.write_text("27=0\n# Kommentar\n12=1\nunsinn\n")
    b2 = gpio.FakeBackend(levels_file=str(f))
    b2.setup_input(27, gpio.PULL_UP)
    b2.setup_input(12, gpio.PULL_DOWN)
    assert (b2.read(27), b2.read(12)) == (0, 1)
    with pytest.raises(gpio.GpioUnavailable):
        gpio.open_backend("gibtsnicht")


def test_scanner_reads_single_contacts_and_never_drives_high():
    rig = Rig()
    assert rig.scanner.scan() == frozenset()
    for col in range(3):
        for row in range(3):
            rig.contact((col, row))
            assert rig.scanner.scan() == frozenset({(col, row)})
            rig.contact((col, row), False)
    b = rig.backend
    assert b.writes == []                                 # Spalten werden nie aktiv getrieben
    assert all(b.modes[c] == "od" and b.out[c] == 1 for c in COLS)   # am Ende alle losgelassen
    assert all(b.modes[r] == "in" and b.pulls[r] == gpio.PULL_UP for r in ROWS)


def test_scanner_rejects_bad_pin_lists():
    b = gpio.FakeBackend()
    with pytest.raises(ValueError):
        MatrixScanner(b, [5, 6], [22, 23, 16])
    with pytest.raises(ValueError):
        MatrixScanner(b, [5, 6, 26], [22, 23, 5])         # Pin doppelt


@pytest.mark.parametrize("name", sorted(POS))
def test_every_key_short_press(name):
    rig = Rig()
    rig.press(name)
    assert rig.scans(10) == []                            # kurz: erst beim Loslassen
    rig.release(name)
    assert rig.scans(5) == [(name, "press")]
    assert rig.scans(20) == []


def test_long_press_and_repeat():
    rig = Rig()
    rig.press("ok")
    assert rig.hold(0.7) == []
    assert rig.hold(0.2) == [("ok", "long")]              # ab 0,8 s genau einmal
    events = rig.hold(1.0)
    assert events and set(events) == {("ok", "repeat")} and 3 <= len(events) <= 4
    rig.release("ok")
    assert rig.scans(10) == []                            # nach "lang" kein "kurz" mehr
    # danach wieder normal
    rig.press("mute")
    rig.scans(5)
    rig.release("mute")
    assert rig.scans(5) == [("mute", "press")]


def test_repeat_can_be_switched_off():
    rig = Rig(repeat=0)
    rig.press("vol_up")
    assert rig.hold(3.0) == [("vol_up", "long")]


def test_bounce_gives_exactly_one_event():
    rig = Rig()
    # Prellen beim Drücken: Kontakt flackert bei jeder Abfrage
    for i in range(8):
        rig.contact(POS["vol_up"], i % 2 == 0)
        assert rig.scans(1) == []
    rig.press("vol_up")
    assert rig.scans(10) == []
    # Prellen beim Loslassen
    events = []
    for i in range(8):
        rig.contact(POS["vol_up"], i % 2 == 1)
        events += rig.scans(1)
    rig.release("vol_up")
    events += rig.scans(10)
    assert events == [("vol_up", "press")]


def test_spike_shorter_than_three_scans_is_ignored():
    rig = Rig()
    rig.press("mute")
    assert rig.scans(2) == []
    rig.release("mute")
    assert rig.scans(10) == []


def test_two_keys_are_discarded_until_all_released():
    rig = Rig()
    rig.press("vol_up")
    rig.press("vol_down")
    assert rig.hold(1.5) == []                            # auch kein "lang"
    rig.release("vol_up")
    assert rig.hold(1.5) == []                            # die übrige Taste zählt nicht mehr
    rig.release("vol_down")
    assert rig.scans(5) == []
    # zweite Taste kommt dazu, während die erste gehalten wird
    rig.press("ok")
    rig.scans(5)
    rig.press("mute")
    rig.scans(5)
    rig.release("ok")
    rig.release("mute")
    assert rig.scans(5) == []
    # danach geht es normal weiter
    rig.press("ok")
    rig.scans(5)
    rig.release("ok")
    assert rig.scans(5) == [("ok", "press")]


def test_ghost_contact_on_wheel_is_rejected():
    """Zwei Tasten einer Spalte + Rad in einer dritten Leitung -> Phantomkontakt am Rad."""
    rig = Rig()
    rig.wheel(1)                                          # Kontakt Spalte 2 – Zeile 1
    assert rig.scans(5) == []                             # erste Lesung nur merken
    rig.press("vol_up")                                   # Spalte 0 – Zeile 0
    rig.press("vol_down")                                 # Spalte 0 – Zeile 1
    seen = rig.scanner.scan()
    assert WHEEL[0] in seen and WHEEL[1] in seen          # (2,0) ist ein Phantom
    assert rig.scans(20) == []                            # weder Taste noch Rad-Schritt
    rig.release("vol_up")
    rig.release("vol_down")
    assert rig.scans(5) == []
    rig.wheel(None)
    rig.scans(3)
    rig.wheel(2)
    assert rig.scans(5) == [("wheel_up", "press")]        # Rad-Stellung blieb richtig gemerkt


def test_wheel_both_directions():
    rig = Rig()
    rig.wheel(0)
    assert rig.scans(5) == []                             # Startstellung: kein Ereignis
    events = []
    for pos in (1, 2, 0, 1):                              # 0→1→2→0→1
        rig.wheel(None)                                   # zwischen den Rastungen kein Kontakt
        events += rig.scans(3)
        rig.wheel(pos)
        events += rig.scans(4)
    assert events == [("wheel_up", "press")] * 4
    events = []
    for pos in (0, 2, 1):                                 # 1→0→2→1
        rig.wheel(None)
        events += rig.scans(3)
        rig.wheel(pos)
        events += rig.scans(4)
    assert events == [("wheel_down", "press")] * 3


def test_wheel_invert_and_start_between_detents():
    rig = Rig(wheel_invert=True)
    assert rig.scans(5) == []                             # Start zwischen zwei Rastungen
    rig.wheel(1)
    assert rig.scans(5) == []                             # erste gültige Lesung nur merken
    rig.wheel(2)
    assert rig.scans(5) == [("wheel_down", "press")]
    rig.wheel(1)
    assert rig.scans(5) == [("wheel_up", "press")]


def test_wheel_with_two_contacts_or_bounce():
    rig = Rig()
    rig.wheel(0)
    rig.scans(5)
    rig.contact(WHEEL[1])                                 # kurz zwei Kontakte zugleich
    assert rig.scans(5) == []
    rig.contact(WHEEL[0], False)                          # jetzt eindeutig Stellung 1
    assert rig.scans(5) == [("wheel_up", "press")]
    # Prellen: Kontakt 2 flackert, bleibt dann
    events = []
    for i in range(6):
        rig.wheel(2 if i % 2 else 1)
        events += rig.scans(1)
    rig.wheel(2)
    events += rig.scans(5)
    assert events == [("wheel_up", "press")]


def test_wheel_works_while_one_key_is_held():
    rig = Rig()
    rig.wheel(0)
    rig.scans(5)
    rig.press("ok")
    rig.scans(5)
    rig.wheel(1)
    assert rig.scans(5) == [("wheel_up", "press")]
    rig.release("ok")
    assert rig.scans(5) == [("ok", "press")]


def test_unmapped_contact_gives_no_event_but_blocks():
    keys = {k: v for k, v in STEERING["keys"].items() if v != "ok"}
    decoder = MatrixDecoder(keys, STEERING["wheel"])
    ok, mute = frozenset({POS["ok"]}), frozenset({POS["mute"]})
    now = 0.0

    def feed(picture, n=5):
        nonlocal now
        out = []
        for _ in range(n):
            now += 0.01
            out += decoder.feed(picture, now)
        return out
    assert feed(ok) == [] and feed(frozenset()) == []
    assert feed(ok | mute) == [] and feed(mute) == [] and feed(frozenset()) == []
    assert feed(mute) == [] and feed(frozenset()) == [("mute", "press")]


def test_config_errors():
    for bad in ("3,0", "0,3", "-1,0", "a,b", "1"):
        with pytest.raises(ValueError):
            parse_pos(bad)
    with pytest.raises(ValueError):
        MatrixDecoder({"2,0": "ok"}, ["2,0", "2,1", "2,2"])      # Taste und Rad zugleich
    with pytest.raises(ValueError):
        MatrixDecoder({}, ["2,0", "2,1"])                         # Rad braucht drei Kontakte
    assert MatrixDecoder({"0,0": "ok"}, []).feed(frozenset(), 0.0) == []   # ohne Rad erlaubt


# -- Grenzfälle (Prüfer) -----------------------------------------------------------------------

def test_scanner_pulls_exactly_one_column_low_at_a_time():
    """Bei jeder Zeilen-Lesung ist genau eine Spalte auf LOW; vor dem Ziehen der nächsten ist die
    vorige losgelassen – auch mit mehreren gedrückten Tasten und Geisterkontakten."""
    rig = Rig()
    b = rig.backend
    at_read, at_drive = [], []
    real_read, real_drive = b.read, b.drive_low

    def read(pin):
        at_read.append(tuple(c for c in COLS if b.out.get(c) == 0))
        return real_read(pin)

    def drive_low(pin):
        at_drive.append(tuple(c for c in COLS if b.out.get(c) == 0))
        real_drive(pin)

    b.read, b.drive_low = read, drive_low
    for pos in ((0, 0), (0, 1), (1, 1), (2, 2)):          # drei Ecken eines Rechtecks + Rad
        rig.contact(pos)
    assert (1, 0) in rig.scanner.scan()                   # Geistertaste ist da
    rig.scans(20)
    assert at_drive and all(low == () for low in at_drive)
    assert {low for low in at_read} == {(c,) for c in COLS}
    assert b.writes == [] and all(b.out[c] == 1 for c in COLS)


def test_scanner_releases_the_column_when_a_read_fails():
    rig = Rig()
    b = rig.backend
    real_read = b.read

    def read(pin):
        if pin == ROWS[1]:
            raise gpio.GpioError("Lesefehler (Test)")
        return real_read(pin)

    b.read = read
    with pytest.raises(gpio.GpioError):
        rig.scanner.scan()
    assert all(b.out[c] == 1 for c in COLS)               # keine Spalte bleibt auf LOW hängen


def test_line_shorted_to_ground_gives_no_events_and_no_crash():
    """Scheuerstelle: eine Zeile liegt dauerhaft auf Masse -> in jeder Spalte "gedrückt"."""
    rig = Rig()
    rig.wheel(0)
    rig.scans(5)
    rig.backend.set_level(ROWS[0], 0)
    assert rig.hold(3.0) == []                            # keine Taste, kein Dauerfeuer
    rig.backend.set_level(ROWS[0], None)
    assert rig.scans(5) == []
    rig.press("ok")                                       # danach geht es normal weiter
    rig.scans(5)
    rig.release("ok")
    assert rig.scans(5) == [("ok", "press")]


def test_key_held_at_start_and_wheel_between_detents():
    """Was beim Start des Dienstes schon geschlossen ist, hat niemand eben gedrückt: ignorieren."""
    rig = Rig(settle=False)
    rig.press("vol_up")                                   # klemmt oder falsch verdrahtet
    assert rig.hold(5.0) == []                            # kein "long", kein Dauerfeuer "lauter"
    assert rig.decoder.ignored == POS["vol_up"]
    rig.wheel(1)                                          # Rad rastet erst jetzt ein: nur merken
    assert rig.scans(5) == []
    rig.wheel(None)
    rig.wheel(2)
    assert rig.scans(5) == [("wheel_up", "press")]        # das Rad geht trotzdem
    rig.release("vol_up")
    assert rig.scans(5) == [] and rig.decoder.ignored is None   # auch kein "press" beim Öffnen
    rig.press("vol_up")
    rig.scans(5)
    rig.release("vol_up")
    assert rig.scans(5) == [("vol_up", "press")]          # danach normal


def test_bouncing_start_gives_nothing_until_the_first_stable_image():
    rig = Rig(settle=False)
    for closed in (True, False, True, False, True):       # prellt: nie drei gleiche Bilder
        rig.contact(POS["mute"], closed)
        assert rig.scans(1) == []
    assert rig.hold(2.0) == []                            # jetzt stabil geschlossen = beim Start zu
    rig.release("mute")
    assert rig.scans(5) == []


def test_stuck_key_stops_repeating_and_is_ignored_until_it_opens():
    """Korrodierte Taste oder zwei verbundene Adern: "lauter" darf nicht ewig weiterlaufen."""
    rig = Rig(long_press=0.8, repeat=0.25, max_hold=10.0)
    rig.press("vol_up")
    events = rig.hold(60.0)
    assert events[0] == ("vol_up", "long") and set(events[1:]) == {("vol_up", "repeat")}
    assert len(events) <= 1 + round((10.0 - 0.8) / 0.25)  # nach max_hold ist Schluss
    assert rig.decoder.ignored == POS["vol_up"]
    assert rig.hold(60.0) == []
    rig.press("vol_down")                                 # zweite Taste dazu: weiter nichts
    assert rig.hold(2.0) == []
    rig.release("vol_down")
    rig.release("vol_up")
    assert rig.scans(5) == [] and rig.decoder.ignored is None
    rig.press("vol_down")
    rig.scans(5)
    rig.release("vol_down")
    assert rig.scans(5) == [("vol_down", "press")]


def test_two_keys_are_not_reported_as_stuck():
    rig = Rig()
    rig.press("vol_up")
    rig.press("vol_down")
    rig.hold(1.0)
    rig.release("vol_up")
    assert rig.hold(1.0) == [] and rig.decoder.ignored is None


def test_max_hold_can_be_switched_off():
    rig = Rig(long_press=0.5, repeat=0.5, max_hold=0)
    rig.press("vol_up")
    assert len(rig.hold(30.0)) >= 55 and rig.decoder.ignored is None


def test_long_press_gives_no_press_on_release_and_repeat_stops():
    rig = Rig(long_press=0.5, repeat=0.2)
    rig.press("vol_up")
    events = rig.hold(1.0)
    assert events[0] == ("vol_up", "long") and set(events[1:]) == {("vol_up", "repeat")}
    assert 2 <= len(events) - 1 <= 3
    rig.release("vol_up")
    assert rig.hold(1.0) == []                            # kein "press", keine Wiederholung mehr
