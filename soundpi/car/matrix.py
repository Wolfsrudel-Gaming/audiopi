"""Renault-Lenkstock-Fernbedienung: 3×3-Schaltmatrix ohne Widerstände und ohne Dioden.

Aufbau (siehe Recherche ``steering-remote.md``): sechs Adern, je Taste ein Kontakt (≈ 0 Ω) zwischen
einer "Spalte" und einer "Zeile". Das Scrollrad ist ein Drehschalter mit drei Stellungen: ein
gemeinsamer Kontakt ist je Rastung mit genau einer von drei Leitungen verbunden, zwischen zwei
Rastungen kurz mit keiner.

Abfrage (``MatrixScanner``): Spalten einzeln auf LOW ziehen, alle anderen hochohmig lassen
(nie aktiv HIGH – zwei gedrückte Tasten einer Zeile schlössen sonst zwei Ausgänge kurz), nach
kurzer Wartezeit die Zeilen (Eingänge mit Pull-up) lesen.

Auswertung (``MatrixDecoder``, reine Logik):

- Entprellung: ein Bild gilt erst, wenn drei Abfragen hintereinander gleich waren.
- Tasten: kurz = beim Loslassen ``press``; ab ``long_press`` Sekunden einmal ``long`` und danach
  alle ``repeat`` Sekunden ``repeat`` (für Lautstärke beim Halten).
- Geistertasten: Sind mehrere Tasten zugleich geschlossen, lässt sich in einer Matrix ohne Dioden
  nicht mehr sagen, welche echt sind. Dann wird alles verworfen, bis alle Tasten losgelassen sind.
- Klemmende Kontakte: Ein Kontakt, der schon beim Start geschlossen ist oder länger als
  ``max_hold`` Sekunden geschlossen bleibt (korrodierte Taste, zwei Adern verbunden, Radkontakt
  in ``keys`` statt in ``wheel`` eingetragen), meldet nichts (mehr), bis er wieder öffnet. Sonst
  liefe z. B. "lauter" im Dauerfeuer bis zum Anschlag und ließe sich am Display nicht zurückdrehen.
- Rad: nur werten, wenn genau ein Radkontakt geschlossen ist. Die erste Lesung nach dem Start wird
  nur gemerkt. Richtung aus der Reihenfolge der drei Kontakte: 0→1→2→0 = ``wheel_up``, umgekehrt
  ``wheel_down`` (``wheel_invert`` tauscht). Welche Drehrichtung das am Lenkstock ist, hängt vom
  Einbau ab und muss am Fahrzeug ausprobiert werden.

Auf Hardware ungetestet (nur mit dem Fake-Backend).
"""

from __future__ import annotations

import time
from collections import deque
from typing import Callable

from .gpio import PULL_UP, Backend

Pos = tuple[int, int]          # (Spalte, Zeile) als Index in cols/rows


def parse_pos(text: str) -> Pos:
    """"Spalte,Zeile" -> (Spalte, Zeile). Wirft ValueError bei Unsinn."""
    col, sep, row = str(text).partition(",")
    if not sep:
        raise ValueError(f"'{text}' ist nicht 'Spalte,Zeile'")
    pos = (int(col), int(row))
    if not (0 <= pos[0] <= 2 and 0 <= pos[1] <= 2):
        raise ValueError(f"'{text}' liegt außerhalb der 3×3-Matrix")
    return pos


class MatrixScanner:
    """Liest die Matrix über ein GPIO-Backend. ``scan()`` liefert die geschlossenen Kontakte."""

    def __init__(self, backend: Backend, cols: list[int], rows: list[int], *,
                 settle: float = 0.001, sleep: Callable[[float], None] = time.sleep):
        if len(cols) != 3 or len(rows) != 3 or len(set(cols) | set(rows)) != 6:
            raise ValueError("Lenkstock: es braucht 3 Spalten und 3 Zeilen auf 6 verschiedenen Pins")
        self.backend = backend
        self.cols = [int(c) for c in cols]
        self.rows = [int(r) for r in rows]
        # Wartezeit nach dem Umschalten einer Spalte: die Leitung (ggf. mit 10-nF-Entstörkondensator
        # und 10-kΩ-Pull-up, Zeitkonstante 0,1 ms) muss sich erst einschwingen.
        self.settle = settle
        self._sleep = sleep

    def setup(self) -> None:
        for pin in self.cols:
            self.backend.setup_open_drain(pin)
        for pin in self.rows:
            self.backend.setup_input(pin, PULL_UP)

    def scan(self) -> frozenset[Pos]:
        closed: set[Pos] = set()
        for ci, col in enumerate(self.cols):
            self.backend.drive_low(col)
            try:
                if self.settle > 0:
                    self._sleep(self.settle)
                for ri, row in enumerate(self.rows):
                    if self.backend.read(row) == 0:
                        closed.add((ci, ri))
            finally:
                self.backend.release(col)
        return frozenset(closed)


class MatrixDecoder:
    """Macht aus Abfragebildern Ereignisse ``(name, "press" | "long" | "repeat")``."""

    def __init__(self, keys: dict[str, str], wheel: list[str], *, wheel_invert: bool = False,
                 long_press: float = 0.8, repeat: float = 0.25, stable: int = 3,
                 max_hold: float = 10.0):
        self.keys: dict[Pos, str] = {parse_pos(pos): str(name) for pos, name in keys.items()}
        self.wheel: list[Pos] = [parse_pos(pos) for pos in wheel]
        if self.wheel and len(set(self.wheel)) != 3:
            raise ValueError("Lenkstock: das Rad braucht drei verschiedene Kontakte (oder keine)")
        overlap = set(self.wheel) & set(self.keys)
        if overlap:
            raise ValueError(f"Lenkstock: Kontakt {sorted(overlap)} ist Taste und Rad zugleich")
        self.wheel_invert = bool(wheel_invert)
        self.long_press = float(long_press)
        self.repeat = float(repeat)
        self.max_hold = float(max_hold)       # s; länger hält niemand eine Taste (0 = keine Grenze)
        self.ignored: Pos | None = None       # Kontakt, der gerade als "klemmt" ignoriert wird
        self._history: deque[frozenset[Pos]] = deque(maxlen=max(1, int(stable)))
        self._stable: frozenset[Pos] = frozenset()
        self._active: Pos | None = None       # gerade gehaltene Taste
        self._since = 0.0
        self._long_sent = False
        self._next_repeat = 0.0
        # Gesperrt = nichts melden, bis alle Tasten los sind (mehrere Tasten, klemmender Kontakt).
        # Am Anfang gesperrt: was beim Start schon geschlossen ist, hat niemand eben gedrückt.
        self._blocked = True
        self._at_start = True
        self._settled = False                 # gibt es schon ein entprelltes Bild?
        self._wheel_pos: int | None = None

    def feed(self, closed: frozenset[Pos], now: float) -> list[tuple[str, str]]:
        """Ein Abfragebild verarbeiten. ``now`` = monotone Zeit in Sekunden."""
        self._history.append(frozenset(closed))
        if len(self._history) == self._history.maxlen and len(set(self._history)) == 1:
            self._stable = self._history[-1]
            self._settled = True
        if not self._settled:
            return []
        events: list[tuple[str, str]] = []
        wheel_set = set(self.wheel)
        pressed = {pos for pos in self._stable if pos not in wheel_set}
        self._keys(pressed, now, events)
        self._wheel(pressed, events)
        return events

    def _keys(self, pressed: set[Pos], now: float, events: list[tuple[str, str]]) -> None:
        if self._blocked:
            if not pressed:
                self._blocked, self._at_start, self.ignored = False, False, None
            elif self._at_start and len(pressed) == 1:
                self.ignored = next(iter(pressed))      # schon beim Start geschlossen
            return
        if len(pressed) > 1 or (self._active is not None and pressed and self._active not in pressed):
            # Mehrere Tasten oder Wechsel ohne Loslassen: nicht eindeutig -> verwerfen
            self._active, self._blocked = None, True
            return
        if self._active is None:
            if pressed:
                self._active = next(iter(pressed))
                self._since, self._long_sent = now, False
            return
        name = self.keys.get(self._active)
        if not pressed:
            if name and not self._long_sent:
                events.append((name, "press"))
            self._active = None
            return
        if self.max_hold > 0 and now - self._since >= self.max_hold:
            # Klemmt: nichts mehr melden (vor allem keine Wiederholungen), bis der Kontakt öffnet
            self.ignored, self._active, self._blocked = self._active, None, True
            return
        if not self._long_sent:
            if now - self._since >= self.long_press:
                self._long_sent, self._next_repeat = True, now + self.repeat
                if name:
                    events.append((name, "long"))
        elif self.repeat > 0 and now >= self._next_repeat:
            self._next_repeat = now + self.repeat
            if name:
                events.append((name, "repeat"))

    def _wheel(self, pressed: set[Pos], events: list[tuple[str, str]]) -> None:
        if not self.wheel or len(pressed) > 1:
            return
        closed = [i for i, pos in enumerate(self.wheel) if pos in self._stable]
        if len(closed) != 1:
            return      # zwischen zwei Rastungen (0) oder Phantomkontakt (2+)
        pos = closed[0]
        if self._wheel_pos is None:
            self._wheel_pos = pos       # erste Lesung nur merken
            return
        if pos == self._wheel_pos:
            return
        up = (pos - self._wheel_pos) % 3 == 1
        self._wheel_pos = pos
        if self.wheel_invert:
            up = not up
        events.append(("wheel_up" if up else "wheel_down", "press"))
