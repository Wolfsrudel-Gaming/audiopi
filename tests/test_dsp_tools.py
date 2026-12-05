"""REW-Import und Testsignale."""

import asyncio
import math
import os
import time
import wave
from array import array

import pytest

from soundpi import config
from soundpi.dsp import model, rew, signals
from soundpi.dsp.signals import TestSignals

# -- REW ----------------------------------------------------------------------------------------------

EXPORT = """Filter Settings file

Room EQ V5.20.13
Dated: 01.12.2026 10:00:00

Notes:

Equaliser: Generic
Average 1
Filter  1: ON  PK       Fc    63.0 Hz  Gain  -5.0 dB  Q  4.00
Filter  2: ON  PK       Fc    1250 Hz  Gain   2.5 dB  Q  1.41
Filter  3: ON  None
Filter  4: ON  LS       Fc     120 Hz  Gain   3.0 dB
Filter  5: ON  HS       Fc    8000 Hz  Gain  -2.0 dB
Filter  6: ON  LSQ      Fc     100 Hz  Gain   4.0 dB  Q  0.90
Filter  7: ON  HSQ      Fc   10000 Hz  Gain  -3.0 dB  Q  0.50
Filter  8: ON  LS 12dB  Fc      80 Hz  Gain   2.0 dB
Filter  9: ON  HS 6dB   Fc    5000 Hz  Gain  -2.0 dB
Filter 10: OFF PK       Fc     500 Hz  Gain  -6.0 dB  Q  5.00
Filter 11: ON  LP       Fc    8000 Hz
Filter 12: ON  Modal    Fc    48.0 Hz  Gain  -8.0 dB  Q  9.00  T60 Target   450 ms
Filter 13: ON  NO       Fc     100 Hz  Q  12.00
Filter 14: ON  NO       Fc    50.0 Hz
"""


def test_rew_import():
    entries, notes = rew.parse(EXPORT)
    assert [(e["type"], e["freq"], e["gain"], e["q"]) for e in entries] == [
        ("Peaking", 63.0, -5.0, 4.0), ("Peaking", 1250.0, 2.5, 1.41),
        ("Lowshelf", 120.0, 3.0, 0.71), ("Highshelf", 8000.0, -2.0, 0.71),
        ("Lowshelf", 100.0, 4.0, 0.9), ("Highshelf", 10000.0, -3.0, 0.5),
        ("Lowshelf", 80.0, 2.0, 0.71), ("Notch", 100.0, 0.0, 12.0)]
    assert all(e["enabled"] is True and e["channel"] == "both" for e in entries)
    # was nicht eindeutig geht, wird gemeldet – "None"-Zeilen nicht
    assert len(notes) == 5
    joined = "\n".join(notes)
    for part in ("Filter 9", "Filter 10", "Filter 11", "Filter 12", "Filter 14", "ausgeschaltet", "LP", "MODAL"):
        assert part in joined
    assert "Filter 3" not in joined
    assert all(e["channel"] == "left" for e in rew.parse(EXPORT, "left")[0])
    assert all(e["channel"] == "both" for e in rew.parse(EXPORT, "quatsch")[0])


def test_rew_decimal_comma_and_odd_lines():
    text = ("Filter  1: ON  PK       Fc    63,0 Hz  Gain  -5,5 dB  Q  4,00\n"
            "Filter  2: ON  PK       Fc   1.250,5 Hz  Gain  +2,0 dB  Q  1,41\n"
            "Filter  3: ON  PK       Fc   2,500.0 Hz  Gain  -1.0 dB  Q  2.00\n"
            "Filter  4: ON  PK       Fc    1.2 kHz  Gain  -1.0 dB  Q  2.00\n"
            "filter 5: on pk fc 300 hz gain -2 db q 3\n"
            "Filter  6: ON  PK       Fc    10 Hz  Gain  -3.0 dB  Q  2.00\n"
            "Filter  7: ON  PK       Fc    400 Hz  Gain  -30.0 dB  Q  80\n"
            "Filter  8: ON  PK       Fc    400 Hz  Gain  -3.0 dB\n"
            "Filter  9: ON  PK       Fc    400 Hz  Gain  -3.0 dB  Q  0\n"
            "Das ist keine Filterzeile\n\n")
    entries, notes = rew.parse(text)
    assert [(e["freq"], e["gain"], e["q"]) for e in entries] == [
        (63.0, -5.5, 4.0), (1250.5, 2.0, 1.41), (2500.0, -1.0, 2.0), (1200.0, -1.0, 2.0),
        (300.0, -2.0, 3.0), (400.0, -15.0, 30.0)]
    joined = "\n".join(notes)
    assert "Filter 6" in joined and "außerhalb" in joined          # 10 Hz
    assert "Filter 7" in joined and "begrenzt" in joined           # Gain und Q geklemmt, aber übernommen
    assert "Filter 8" in joined and "Filter 9" in joined
    assert rew.parse("") == ([], []) and rew.parse("irgendein Text\nohne Filter") == ([], [])


def test_rew_thousands_separator_in_frequency():
    """„1,250 Hz“ (englisch) und „2.500 Hz“ (deutsch) sind 1250 und 2500 Hz – als Dezimalzahl
    gelesen lägen sie unter 20 Hz und alle Filter über 1 kHz gingen beim Import verloren."""
    text = ("Filter  1: ON  PK       Fc   1,250 Hz  Gain  -3.0 dB  Q  2.000\n"
            "Filter  2: ON  PK       Fc   2.500 Hz  Gain  -3,00 dB  Q  2,000\n"
            "Filter  3: ON  HSQ      Fc  10,000 Hz  Gain  -2.0 dB  Q  0.707\n"
            "Filter  4: ON  PK       Fc  20.000 Hz  Gain  -1.0 dB  Q  1.000\n"
            # so schreibt REW Frequenzen unter 1 kHz: bleiben Dezimalzahlen
            "Filter  5: ON  PK       Fc  27.60 Hz  Gain  -8.20 dB  Q  3.920\n"
            "Filter  6: ON  PK       Fc  105.0 Hz  Gain  -4.00 dB  Q  1.500\n"
            "Filter  7: ON  PK       Fc  1.250 kHz  Gain  -1.0 dB  Q  1.000\n"
            # 25 kHz darf nicht als 25 Hz ankommen, 0,05 Hz nicht als 50 Hz
            "Filter  8: ON  PK       Fc  25,000 Hz  Gain  -1.0 dB  Q  1.000\n"
            "Filter  9: ON  PK       Fc  0.050 Hz  Gain  -1.0 dB  Q  1.000\n"
            "Filter 10: ON  PK       Fc  63.125 Hz  Gain  -3.0 dB  Q  2.000\n")
    entries, notes = rew.parse(text)
    assert [(e["freq"], e["gain"], e["q"]) for e in entries] == [
        (1250.0, -3.0, 2.0), (2500.0, -3.0, 2.0), (10000.0, -2.0, 0.71), (20000.0, -1.0, 1.0),
        (27.6, -8.2, 3.92), (105.0, -4.0, 1.5), (1250.0, -1.0, 1.0)]
    assert len(notes) == 3 and all("außerhalb" in n for n in notes)
    assert "Filter 8" in notes[0] and "25000 Hz" in notes[0]
    assert "Filter 9" in notes[1] and "0.05 Hz" in notes[1]
    assert "Filter 10" in notes[2] and "63125 Hz" in notes[2]        # mehrdeutig: lieber weglassen
    # Güte und Pegel bleiben Dezimalzahlen, auch mit drei Nachkommastellen
    entry = rew.parse("Filter 1: ON PK Fc 100 Hz Gain -1.250 dB Q 3.920")[0][0]
    assert (entry["gain"], entry["q"]) == (-1.2, 3.92)


def test_rew_limits_number_of_filters():
    text = "\n".join(f"Filter {i:2d}: ON  PK  Fc  {100 * i} Hz  Gain  -1.0 dB  Q  2.00" for i in range(1, 28))
    entries, notes = rew.parse(text)
    assert len(entries) == model.MAX_PEQ == 24 and len(notes) == 3 and "mehr als 24" in notes[0]


# -- Testsignale -----------------------------------------------------------------------------------------

def read_wav(path):
    with wave.open(str(path), "rb") as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (2, 2, 48000)
        data = array("h", w.readframes(w.getnframes()))
    return [x / 32767 for x in data[0::2]], [x / 32767 for x in data[1::2]]


def rms_db(samples):
    return 20 * math.log10(math.sqrt(sum(x * x for x in samples) / len(samples)))


def test_sine_file(tmp_path):
    path, level = signals.make_file(tmp_path, "sine", 1000, -20)
    left, right = read_wav(path)
    assert level == -20.0 and left == right and len(left) == 2 * 48000
    assert rms_db(left) == pytest.approx(-20.0, abs=0.05)
    assert max(left) == pytest.approx(10 ** (-20 / 20) * math.sqrt(2), abs=0.001)
    # 1000 Hz: genau 2000 Nulldurchgänge nach oben, und die Schleife schließt nahtlos
    ups = sum(1 for a, b in zip(left, left[1:]) if a <= 0 < b)
    assert 1999 <= ups <= 2000 and abs(left[0]) < 0.001 and left[-1] < 0 < left[1]
    assert signals.make_file(tmp_path, "sine", 1000, -20) == (path, -20.0)     # schon vorhanden
    other, _ = signals.make_file(tmp_path, "sine", 50.4, -6)
    assert other.name == "sine_50hz_-6.0db.wav" and other != path
    assert signals.clamp_level(0) == -6.0 and signals.clamp_level(-200) == -60.0
    assert signals.clamp_level("x") == -20.0 and signals.clamp_level(None) == -20.0
    assert signals.clamp_freq(5) == 20 and signals.clamp_freq(1e9) == 20000 and signals.clamp_freq("x") == 1000
    with pytest.raises(ValueError):
        signals.make_file(tmp_path, "krach")


def test_pink_noise_files(tmp_path):
    path, level = signals.make_file(tmp_path, "pink", level_db=-20)
    left, right = read_wav(path)
    assert left == right and len(left) == 8 * 48000               # beide Kanäle gleich (korreliert)
    assert level == -20.0 and rms_db(left) == pytest.approx(-20.0, abs=0.1) and max(map(abs, left)) < 0.9
    # rosa: jede Oktave trägt etwa gleich viel Leistung -> tiefe Hälfte deutlich stärker als weißes Rauschen.
    # Grobe Probe ohne FFT: Mittelwert über 48 Samples (Tiefpass ~500 Hz) behält den Großteil der Leistung.
    block = 48
    low = [sum(left[i:i + block]) / block for i in range(0, 48000, block)]
    assert rms_db(low) > rms_db(left[:48000]) - 6                 # bei weißem Rauschen wären es ca. -17 dB
    lpath, _ = signals.make_file(tmp_path, "pink_left", level_db=-20)
    l2, r2 = read_wav(lpath)
    assert l2 == left and not any(r2)
    rpath, _ = signals.make_file(tmp_path, "pink_right", level_db=-20)
    l3, r3 = read_wav(rpath)
    assert r3 == left and not any(l3)
    # sehr laut verlangt: Spitzen dürfen nicht abgeschnitten werden -> tatsächlicher Pegel ist kleiner
    loud, actual = signals.make_file(tmp_path, "pink", level_db=-6)
    ll, _ = read_wav(loud)
    assert max(map(abs, ll)) <= 0.8901 and actual < -6.0 and rms_db(ll) == pytest.approx(actual, abs=0.1)


def test_sweep_and_polarity(tmp_path):
    path, level = signals.make_file(tmp_path, "sweep", level_db=-20)
    left, right = read_wav(path)
    assert left == right and len(left) == 11 * 48000 and level == -20.0
    assert not any(left[-48000 + 10:])                            # Pause am Ende
    # Frequenz steigt: Nulldurchgänge in der ersten Sekunde wenige, in der letzten sehr viele
    def crossings(seg):
        return sum(1 for a, b in zip(seg, seg[1:]) if a <= 0 < b)
    first, last = crossings(left[:48000]), crossings(left[9 * 48000:10 * 48000])
    assert 20 <= first <= 35 and last > 10000                     # 20 -> ~40 Hz bzw. 10 -> 20 kHz
    assert rms_db(left[:10 * 48000]) == pytest.approx(-20.0, abs=0.2)

    ppath, _ = signals.make_file(tmp_path, "polarity", level_db=-20)
    pl, pr = read_wav(ppath)
    third = len(pl) // 3
    assert len(pl) == 3 * third
    assert any(pl[:third]) and not any(pr[:third])                # erst links
    assert any(pr[third:2 * third]) and not any(pl[third:2 * third])       # dann rechts
    assert pl[2 * third:] == pr[2 * third:] and any(pl[2 * third:])        # dann beide, gleichphasig
    assert pl[:third] == pr[third:2 * third]
    # die Impulse sind nur positiv (zeigen die Polung)
    pulse = pl[:48]
    assert max(pulse) > 0.3 and min(pulse) >= 0.0


def test_cleanup_keeps_directory_small(tmp_path):
    for freq in range(100, 100 + signals.MAX_FILES + 4):
        signals.make_file(tmp_path, "sine", freq, -30)
    assert len(list(tmp_path.glob("*.wav"))) == signals.MAX_FILES
    assert len(list(tmp_path.glob("*.level"))) == signals.MAX_FILES


class FakeProc:
    def __init__(self, fail_after=None):
        self.returncode = None
        self.data = bytearray()
        self.killed = False
        self.fail_after = fail_after
        self.stdin = self

    def write(self, chunk):
        if self.fail_after is not None and len(self.data) >= self.fail_after:
            raise BrokenPipeError
        self.data += chunk

    async def drain(self):
        await asyncio.sleep(0)

    def kill(self):
        self.killed = True
        self.returncode = -9

    async def wait(self):
        return self.returncode


def test_playback_loop_with_aplay(tmp_path, monkeypatch):
    cfg = config.defaults("car")
    started = []
    procs = []

    async def fake_exec(*cmd, **kwargs):
        started.append(cmd)
        procs.append(FakeProc(fail_after=procs and 100000 or None))
        return procs[-1]
    monkeypatch.setattr(signals.asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(signals.shutil, "which", lambda name: "/usr/bin/aplay")
    loop = asyncio.new_event_loop()
    changes = []
    player = TestSignals(cfg, tmp_path, on_change=lambda: changes.append(1))

    async def go():
        assert player.status() is None
        st = await player.play("sine", 440, -25)
        assert st["signal"] == "sine" and st["freq"] == 440 and st["level_db"] == -25.0
        for _ in range(200):
            if procs and len(procs[0].data) > 3 * 2 * 48000 * 4:
                break
            await asyncio.sleep(0.005)
        # aplay bekommt Rohdaten über die Standardeingabe, auf dem Gerät "music", in einer Schleife
        assert started[0] == ("aplay", "-q", "-D", "music", "-t", "raw", "-f", "S16_LE", "-r", "48000", "-c", "2", "-")
        frames = signals.read_frames(tmp_path / "testsignals" / "sine_440hz_-25.0db.wav")
        assert len(procs[0].data) > 3 * len(frames)               # mehr als dreimal durchgelaufen
        assert bytes(procs[0].data[:len(frames)]) == frames
        assert bytes(procs[0].data[len(frames):2 * len(frames)]) == frames
        await player.play("pink", level_db=-30)                   # neues Signal ersetzt das alte
        assert procs[0].killed and player.status()["signal"] == "pink"
        for _ in range(400):                                      # aplay bricht ab (Gerät weg)
            if player.status() is None:
                break
            await asyncio.sleep(0.005)
        assert player.status() is None and len(changes) >= 3
        await player.play("sine")
        await player.stop()
        assert player.status() is None and procs[-1].killed
        with pytest.raises(ValueError):
            await player.play("krach")
    loop.run_until_complete(go())
    loop.close()


def test_auto_off_and_missing_aplay(tmp_path, monkeypatch):
    cfg = config.defaults("car")
    loop = asyncio.new_event_loop()

    async def go():
        monkeypatch.setattr(signals, "AUTO_OFF_SECONDS", 0.1)
        player = TestSignals(cfg, tmp_path, demo=True)
        await player.play("sine", 100)
        assert player.status()["signal"] == "sine"
        await asyncio.sleep(0.25)
        assert player.status() is None                            # von selbst aus
        monkeypatch.setattr(signals.shutil, "which", lambda name: None)
        real = TestSignals(cfg, tmp_path)
        with pytest.raises(RuntimeError, match="aplay"):
            await real.play("sine", 100)
        assert real.status() is None
    loop.run_until_complete(go())
    loop.close()


class QuietProc(FakeProc):
    """Ersatz-aplay, das die Daten wegwirft (für Tests, in denen es länger läuft)."""

    def write(self, chunk):
        pass

    async def drain(self):
        await asyncio.sleep(0.005)


def slow_player(tmp_path, monkeypatch, seconds=0.15):
    """TestSignals mit Ersatz-aplay und künstlich langsamer Datei-Erzeugung (wie auf dem Pi)."""
    procs, changes = [], []

    async def fake_exec(*cmd, **kwargs):
        procs.append(QuietProc())
        return procs[-1]
    real_make = signals.make_file

    def slow_make(*args):
        time.sleep(seconds)
        return real_make(*args)
    monkeypatch.setattr(signals.asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(signals.shutil, "which", lambda name: "/usr/bin/aplay")
    monkeypatch.setattr(signals, "make_file", slow_make)
    player = TestSignals(config.defaults("car"), tmp_path, on_change=lambda: changes.append(1))
    return player, procs, changes


def test_second_signal_during_generation_replaces_the_first(tmp_path, monkeypatch):
    """Zwei Signale kurz nacheinander gewählt, während die erste Datei noch entsteht: es darf
    nur das zweite laufen – nicht beide übereinander, und keines, das sich nicht mehr stoppen lässt."""
    player, procs, changes = slow_player(tmp_path, monkeypatch)
    loop = asyncio.new_event_loop()

    async def go():
        first = asyncio.create_task(player.play("sine", 440, -30))
        await asyncio.sleep(0.03)
        second = asyncio.create_task(player.play("sine", 880, -30))
        a, b = await asyncio.gather(first, second)
        assert a is None and b["freq"] == 880
        await asyncio.sleep(0.05)
        assert len(procs) == 1 and not procs[0].killed
        assert player.status()["freq"] == 880
        await player.stop()
        assert procs[0].killed and player.status() is None
    loop.run_until_complete(go())
    loop.close()


def test_off_during_generation_keeps_it_off(tmp_path, monkeypatch):
    player, procs, changes = slow_player(tmp_path, monkeypatch)
    loop = asyncio.new_event_loop()

    async def go():
        await player.play("sine", 300, -30)
        assert player.status()["freq"] == 300
        for _ in range(200):                                      # bis aplay wirklich läuft
            if procs:
                break
            await asyncio.sleep(0.005)
        task = asyncio.create_task(player.play("sine", 660, -30))
        await asyncio.sleep(0.03)
        await player.stop()                                       # "aus", während die Datei entsteht
        assert await task is None
        await asyncio.sleep(0.05)
        assert player.status() is None and len(procs) == 1 and procs[0].killed
        assert changes                                            # die Oberfläche erfährt davon
    loop.run_until_complete(go())
    loop.close()


def test_files_are_complete_or_absent(tmp_path, monkeypatch):
    """Im Auto fällt der Strom hart weg: Dateien werden mit fsync geschrieben und in einem Zug
    an ihren Platz geschoben; eine trotzdem unbrauchbare Datei wird ersetzt statt benutzt."""
    synced = []
    real_fsync = os.fsync
    monkeypatch.setattr(signals.os, "fsync", lambda fd: (synced.append(fd), real_fsync(fd))[1])
    path, level = signals.make_file(tmp_path, "sine", 200, -30)
    assert len(synced) >= 2                                       # WAV und Pegel-Notiz
    assert sorted(p.name for p in tmp_path.iterdir()) == ["sine_200hz_-30.0db.level", "sine_200hz_-30.0db.wav"]
    good = path.read_bytes()
    path.write_bytes(good[:44])                                   # nur noch der Kopf übrig
    assert signals.make_file(tmp_path, "sine", 200, -30) == (path, level)
    assert path.read_bytes() == good
    path.write_bytes(b"")
    signals.make_file(tmp_path, "sine", 200, -30)
    assert path.read_bytes() == good
    # liegen gebliebene Reste eines abgebrochenen Schreibens werden aufgeräumt
    stale = tmp_path / (signals.TMP_PREFIX + "rest")
    stale.write_bytes(b"x")
    os.utime(stale, (time.time() - 3600, time.time() - 3600))
    signals.make_file(tmp_path, "sine", 201, -30)
    assert not stale.exists()
    assert signals.clamp_level(10 ** 400) == -20.0 and signals.clamp_freq(10 ** 400) == 1000


def test_unreadable_file_ends_playback_instead_of_hanging(tmp_path, monkeypatch):
    player, procs, changes = slow_player(tmp_path, monkeypatch, seconds=0.0)
    loop = asyncio.new_event_loop()

    async def go():
        monkeypatch.setattr(signals, "read_frames", lambda path: b"")        # Datei ohne Audiodaten
        await player.play("sine", 500, -30)
        for _ in range(200):
            if player.status() is None:
                break
            await asyncio.sleep(0.005)
        assert player.status() is None and not procs
        assert not list((tmp_path / "testsignals").glob("*.wav"))             # entsteht beim nächsten Mal neu
        monkeypatch.undo()
        monkeypatch.setattr(signals.shutil, "which", lambda name: None)
        with pytest.raises(RuntimeError):
            await player.play("sine", 500, -30)
    loop.run_until_complete(go())
    loop.close()
