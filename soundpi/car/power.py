"""Zündung und kontrolliertes Herunterfahren – reine Logik ohne GPIO, mit einstellbarer Uhr.

Ablauf:

1. Der Dienst liest regelmäßig den rohen Zündungspegel und ruft ``update(roh)``.
2. "Aus" gilt erst, wenn der Pegel ``debounce`` Sekunden lang aus war. So lösen kurze Aussetzer
   beim Anlassen (Zubehör-Plus fällt kurz weg) nichts aus. "An" gilt schon nach ``on_debounce``.
3. Nach "aus" läuft der Nachlauf (``shutdown_delay``). Kommt die Zündung zurück, wird abgebrochen.
   ``extend(s)`` verlängert den Nachlauf ("noch 10 Minuten an lassen").
4. Am Ende des Nachlaufs kommt genau einmal ``poweroff`` – aber nie in einem Augenblick, in dem
   der Eingang gerade "an" liest.

Sonderfälle:

- ``enabled=False`` (``ignition_pin = -1``): die Zündung gilt immer als an, es wird nie
  heruntergefahren.
- War die Zündung seit dem Start des Dienstes noch nie an, dauert der erste Nachlauf mindestens
  ``boot_grace`` Sekunden. Grund: Bei falscher Polarität oder losem Kabel führe der Pi sonst
  30 s nach jedem Start wieder herunter – und man käme nicht mehr an die Einstellungen.

``update`` und ``extend`` liefern Ereignisse als Wörterbücher im Format von ``POST /api/car/event``:
``{"type": "ignition", "on": bool}``, ``{"type": "shutdown", "in": s}``,
``{"type": "shutdown_cancel"}``, ``{"type": "poweroff"}``.
"""

from __future__ import annotations

import math
import time
from typing import Callable

# Zustände
INIT = "init"            # noch keine Lesung
ON = "on"                # Zündung an
COUNTDOWN = "countdown"  # Zündung aus, Nachlauf läuft
POWEROFF = "poweroff"    # Herunterfahren ausgelöst


def _seconds(value: float) -> int:
    """Auf ganze Sekunden aufrunden – ohne dass Rundungsreste aus 600 s 601 machen."""
    return max(0, math.ceil(value - 1e-6))


class PowerLogic:
    def __init__(self, *, enabled: bool = True, debounce: float = 3.0, on_debounce: float = 0.2,
                 shutdown_delay: float = 30.0, boot_grace: float = 300.0,
                 clock: Callable[[], float] = time.monotonic):
        self.enabled = enabled
        self.debounce = max(0.0, float(debounce))
        self.on_debounce = max(0.0, min(float(on_debounce), self.debounce))
        self.shutdown_delay = max(1.0, float(shutdown_delay))
        self.boot_grace = max(0.0, float(boot_grace))
        self.clock = clock
        self.state = INIT
        self.ignition: bool | None = None     # entprellter Zustand
        self.seen_on = False                  # war die Zündung seit dem Start schon einmal an?
        self.deadline: float | None = None
        self._raw: bool | None = None
        self._raw_since = 0.0

    def remaining(self) -> float | None:
        """Sekunden bis zum Herunterfahren, None wenn kein Nachlauf läuft."""
        if self.state != COUNTDOWN or self.deadline is None:
            return None
        return max(0.0, self.deadline - self.clock())

    def update(self, raw_on: bool) -> list[dict]:
        """Rohen Zündungspegel verarbeiten (True = an). Liefert die neuen Ereignisse."""
        events: list[dict] = []
        if not self.enabled:
            if self.state == INIT:
                self.state, self.ignition, self.seen_on = ON, True, True
                events.append({"type": "ignition", "on": True})
            return events
        if self.state == POWEROFF:
            return events
        now = self.clock()
        raw = bool(raw_on)
        if raw != self._raw:
            self._raw, self._raw_since = raw, now
        if self.ignition is None:
            self._switch(raw, now, events)          # die erste Lesung gilt sofort
        elif raw != self.ignition:
            needed = self.on_debounce if raw else self.debounce
            if now - self._raw_since >= needed:
                self._switch(raw, now, events)
        if self.state == COUNTDOWN and self.deadline is not None and now >= self.deadline and not raw:
            # "and not raw": Liest der Eingang gerade "an" (Schlüssel im letzten Moment wieder
            # gedreht, die Einschalt-Entprellung läuft noch), wird NICHT heruntergefahren. Bleibt er
            # an, bricht _switch den Nachlauf ab; fällt er wieder ab, kommt poweroff sofort.
            self.state, self.deadline = POWEROFF, None
            events.append({"type": "poweroff"})
        return events

    def _switch(self, on: bool, now: float, events: list[dict]) -> None:
        self.ignition = on
        events.append({"type": "ignition", "on": on})
        if on:
            self.seen_on = True
            if self.state == COUNTDOWN:
                events.append({"type": "shutdown_cancel"})
            self.state, self.deadline = ON, None
        else:
            delay = self.shutdown_delay if self.seen_on else max(self.shutdown_delay, self.boot_grace)
            self.state, self.deadline = COUNTDOWN, now + delay
            events.append({"type": "shutdown", "in": _seconds(delay)})

    def extend(self, seconds: float) -> list[dict]:
        """Nachlauf verlängern: ab jetzt noch mindestens ``seconds``. Ohne Nachlauf wirkungslos."""
        if self.state != COUNTDOWN or self.deadline is None or seconds <= 0:
            return []
        now = self.clock()
        wanted = now + float(seconds)
        if wanted <= self.deadline:
            return []
        self.deadline = wanted
        return [{"type": "shutdown", "in": _seconds(wanted - now)}]

    def reset(self) -> None:
        """Nach einem gescheiterten Herunterfahren wieder von vorn beginnen."""
        self.state, self.ignition, self.deadline = INIT, None, None
        self._raw = None
