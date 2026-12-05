"""Zündung/Nachlauf als Zustandsautomat – mit künstlicher Uhr."""

from soundpi.car.power import COUNTDOWN, ON, POWEROFF, PowerLogic


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def make(**kw):
    clock = Clock()
    args = dict(debounce=3.0, on_debounce=0.2, shutdown_delay=30, boot_grace=300, clock=clock)
    args.update(kw)
    return PowerLogic(**args), clock


def run(logic, clock, raw, seconds, step=0.1):
    """Pegel `raw` für `seconds` anlegen, alle Ereignisse einsammeln."""
    events = []
    for _ in range(round(seconds / step)):
        clock.t += step
        events += logic.update(raw)
    return events


def types(events):
    return [e["type"] for e in events]


def test_first_reading_counts_immediately():
    logic, clock = make()
    assert logic.update(True) == [{"type": "ignition", "on": True}]
    assert logic.state == ON and logic.ignition is True
    assert run(logic, clock, True, 60) == []


def test_cranking_dropout_is_ignored():
    logic, clock = make()
    logic.update(True)
    # Anlasser: Zubehör-Plus fällt 2,5 s weg (kürzer als die Entprellzeit von 3 s)
    assert run(logic, clock, False, 2.5) == []
    assert run(logic, clock, True, 1.0) == []
    # und noch einmal kurz – die Zeit beginnt jedes Mal neu
    assert run(logic, clock, False, 2.5) == []
    assert run(logic, clock, True, 5.0) == []
    assert logic.state == ON and logic.remaining() is None


def test_off_then_delay_then_poweroff_once():
    logic, clock = make()
    logic.update(True)
    events = run(logic, clock, False, 3.5)
    assert events == [{"type": "ignition", "on": False}, {"type": "shutdown", "in": 30}]
    assert logic.state == COUNTDOWN and 29 < logic.remaining() <= 30
    assert run(logic, clock, False, 29.0) == []
    assert run(logic, clock, False, 1.5) == [{"type": "poweroff"}]
    assert logic.state == POWEROFF and logic.remaining() is None
    # danach nichts mehr – auch nicht, wenn die Zündung zurückkommt
    assert run(logic, clock, False, 60) == []
    assert run(logic, clock, True, 60) == []


def test_ignition_back_cancels():
    logic, clock = make()
    logic.update(True)
    run(logic, clock, False, 10)
    assert logic.state == COUNTDOWN
    # ein Zucken von 0,1 s bricht noch nicht ab
    assert run(logic, clock, True, 0.1) == []
    assert run(logic, clock, False, 1) == []
    events = run(logic, clock, True, 0.5)
    assert events == [{"type": "ignition", "on": True}, {"type": "shutdown_cancel"}]
    assert logic.state == ON
    assert run(logic, clock, True, 120) == []
    # beim nächsten Ausschalten beginnt der Nachlauf von vorn
    events = run(logic, clock, False, 3.5)
    assert types(events) == ["ignition", "shutdown"] and events[1]["in"] == 30


def test_extend():
    logic, clock = make()
    logic.update(True)
    assert logic.extend(600) == []                       # ohne Nachlauf wirkungslos
    run(logic, clock, False, 13.5)                       # 3 s Entprellen + 10 s Nachlauf
    events = logic.extend(600)
    assert events == [{"type": "shutdown", "in": 600}]
    assert 599 < logic.remaining() <= 600
    assert logic.extend(60) == []                        # kürzer als der Rest: nichts
    assert run(logic, clock, False, 590) == []
    assert types(run(logic, clock, False, 11)) == ["poweroff"]


def test_extend_then_ignition_back():
    logic, clock = make()
    logic.update(True)
    run(logic, clock, False, 5)
    logic.extend(600)
    assert types(run(logic, clock, True, 1)) == ["ignition", "shutdown_cancel"]
    assert run(logic, clock, True, 700) == []


def test_pin_minus_one_never_shuts_down():
    logic, clock = make(enabled=False)
    assert logic.update(True) == [{"type": "ignition", "on": True}]
    assert run(logic, clock, False, 3600) == []          # Pegel egal
    assert logic.ignition is True and logic.state == ON and logic.remaining() is None
    assert logic.extend(600) == []


def test_never_seen_on_gets_long_grace():
    """Zündung beim Start aus (falsche Polarität? Kabel ab?) -> nicht nach 30 s abschalten."""
    logic, clock = make()
    assert logic.update(False) == [{"type": "ignition", "on": False}, {"type": "shutdown", "in": 300}]
    assert run(logic, clock, False, 299) == []
    assert types(run(logic, clock, False, 2)) == ["poweroff"]
    # war sie einmal an, gilt danach die normale Zeit
    logic, clock = make()
    logic.update(False)
    run(logic, clock, True, 1)
    assert run(logic, clock, False, 3.5)[1] == {"type": "shutdown", "in": 30}


def test_reset_after_failed_poweroff():
    logic, clock = make()
    logic.update(True)
    run(logic, clock, False, 40)
    assert logic.state == POWEROFF
    logic.reset()
    assert logic.update(True) == [{"type": "ignition", "on": True}]
    assert logic.state == ON


def test_changed_delay_applies_to_next_countdown():
    logic, clock = make()
    logic.update(True)
    logic.shutdown_delay = 5
    assert run(logic, clock, False, 3.5)[1] == {"type": "shutdown", "in": 5}


# -- Grenzfälle, die im Auto wehtun (Prüfer) ---------------------------------------------------

def go_off(logic, clock):
    """Zündung an, dann aus bis der Nachlauf läuft. Liefert die Ereignisse des Ausschaltens."""
    logic.update(True)
    events = run(logic, clock, False, 3.5)
    assert logic.state == COUNTDOWN
    return events


def test_key_turned_back_at_the_last_moment_never_powers_off():
    """Zündung kommt kurz vor Ablauf zurück: die Einschalt-Entprellung (0,2 s) läuft noch,
    wenn die Frist endet – trotzdem darf kein poweroff kommen."""
    logic, clock = make()
    go_off(logic, clock)
    clock.t = logic.deadline - 0.15
    assert logic.update(False) == []
    events = run(logic, clock, True, 1.0)               # Schlüssel wieder gedreht, Frist läuft ab
    assert types(events) == ["ignition", "shutdown_cancel"]
    assert logic.state == ON and run(logic, clock, True, 600) == []


def test_single_on_spike_at_the_deadline_only_delays_poweroff():
    """Ein einzelner Störimpuls "an" genau zum Ablauf verschiebt nur um eine Abfrage."""
    logic, clock = make()
    go_off(logic, clock)
    clock.t = logic.deadline - 0.05
    assert logic.update(False) == []
    clock.t += 0.1
    assert logic.update(True) == []                     # Störung im Augenblick des Ablaufs
    assert logic.state == COUNTDOWN and logic.remaining() == 0
    clock.t += 0.1
    assert types(logic.update(False)) == ["poweroff"]


def test_chattering_input_cannot_keep_the_pi_alive_forever():
    """Wackelkontakt im Nachlauf (an/aus im 0,1-s-Takt): "an" gilt nie, es wird abgeschaltet."""
    logic, clock = make()
    go_off(logic, clock)
    events = []
    for i in range(400):                                # 40 s
        clock.t += 0.1
        events += logic.update(i % 2 == 0)
    assert types(events) == ["poweroff"]


def test_on_off_on_during_countdown_restarts_the_full_delay():
    logic, clock = make()
    go_off(logic, clock)
    run(logic, clock, False, 20)                        # noch rund 10 s
    assert types(run(logic, clock, True, 0.5)) == ["ignition", "shutdown_cancel"]
    events = run(logic, clock, False, 3.5)              # wieder aus: Entprellen von vorn
    assert events == [{"type": "ignition", "on": False}, {"type": "shutdown", "in": 30}]
    clock.t = logic.deadline - 0.15
    assert logic.update(False) == []
    assert types(run(logic, clock, False, 0.5)) == ["poweroff"]


def test_short_on_blip_during_countdown_does_not_cancel():
    """Kürzer als on_debounce "an" (Störung): der Nachlauf läuft unverändert weiter."""
    logic, clock = make()
    go_off(logic, clock)
    deadline = logic.deadline
    run(logic, clock, False, 10)
    assert run(logic, clock, True, 0.1) == []
    assert logic.state == COUNTDOWN and logic.deadline == deadline
    assert types(run(logic, clock, False, 21)) == ["poweroff"]


def test_clock_jump_forward_while_ignition_is_on_changes_nothing():
    """Hängt der Rechner (oder springt die Uhr), darf bei durchgehend "an" nichts passieren."""
    logic, clock = make()
    logic.update(True)
    clock.t += 5000
    assert logic.update(True) == []
    assert run(logic, clock, True, 10) == [] and logic.state == ON


def test_stall_with_ignition_back_does_not_power_off():
    """Zündung kommt zurück, während der Dienst hängt: Die erste Lesung nach dem Hänger sagt
    "an" – auch wenn die Frist inzwischen abgelaufen ist, wird nicht abgeschaltet."""
    logic, clock = make()
    go_off(logic, clock)
    run(logic, clock, False, 5)
    clock.t += 120                                      # Dienst stand 2 Minuten
    assert logic.update(True) == []
    assert types(run(logic, clock, True, 0.5)) == ["ignition", "shutdown_cancel"]


def test_stall_with_ignition_still_off_powers_off_at_once():
    logic, clock = make()
    go_off(logic, clock)
    clock.t += 120
    assert types(logic.update(False)) == ["poweroff"]


def test_stall_while_on_then_off_still_needs_the_full_debounce():
    """Ein Hänger darf die Entprellzeit nicht überspringen: eine einzelne Lesung "aus" nach
    langer Pause ist noch kein "aus"."""
    logic, clock = make()
    logic.update(True)
    clock.t += 500
    assert logic.update(False) == []
    assert run(logic, clock, False, 2.5) == []
    assert types(run(logic, clock, False, 1.0)) == ["ignition", "shutdown"]


def test_swapped_polarity_gives_time_to_fix_it():
    """active_low vertauscht: bei Zündung AN liest der Dienst "aus". Statt nach 30 s geht der Pi
    erst nach boot_grace aus – genug Zeit, die Einstellung zu ändern."""
    logic, clock = make()
    events = logic.update(False)                        # Motor läuft, gelesen wird "aus"
    assert events[1] == {"type": "shutdown", "in": 300}
    assert run(logic, clock, False, 299.5) == []
    assert types(run(logic, clock, False, 1)) == ["poweroff"]


def test_restart_in_the_middle_of_a_countdown_still_powers_off():
    """Dienst-Neustart im Nachlauf: der neue Automat weiß nichts vom alten Nachlauf. Er schaltet
    trotzdem ab – spätestens nach boot_grace (Batterie)."""
    logic, clock = make()
    go_off(logic, clock)
    run(logic, clock, False, 10)                        # Nachlauf läuft
    logic, clock = make()                               # Neustart
    assert logic.update(False)[1] == {"type": "shutdown", "in": 300}
    assert types(run(logic, clock, False, 301)) == ["poweroff"]


def test_extend_is_not_cumulative_and_never_shortens():
    logic, clock = make()
    go_off(logic, clock)
    assert logic.extend(600) == [{"type": "shutdown", "in": 600}]
    assert logic.extend(600) == []                      # zweimal drücken = weiter 600 s, nicht 1200
    run(logic, clock, False, 100)
    assert logic.extend(600) == [{"type": "shutdown", "in": 600}]
    assert logic.extend(10) == [] and logic.extend(0) == [] and logic.extend(-5) == []
    assert 599 < logic.remaining() <= 600


def test_extend_after_poweroff_or_while_on_does_nothing():
    logic, clock = make()
    logic.update(True)
    assert logic.extend(600) == []                      # Zündung an: nichts zu verlängern
    run(logic, clock, False, 40)
    assert logic.state == POWEROFF and logic.extend(600) == []


def test_zero_or_negative_times_are_made_safe():
    logic, clock = make(debounce=-1, on_debounce=5, shutdown_delay=0, boot_grace=-3)
    assert logic.debounce == 0 and logic.on_debounce == 0 and logic.shutdown_delay == 1
    logic.update(True)
    assert run(logic, clock, False, 0.1)[1] == {"type": "shutdown", "in": 1}
