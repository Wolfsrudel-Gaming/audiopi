"""PC-Analyse (scripts/pc/analyse.py) auf synthetischem Audio und Sidecar-Lesen/Vorschläge am Pi."""
import asyncio
import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import pytest
from aiohttp.test_utils import TestClient, TestServer

from soundpi import config
from soundpi.appkeys import SOUNDPI
from soundpi.core import make_app
from soundpi.sidecar import Sidecar, bpm_compat, key_compat

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("analyse", ROOT / "scripts" / "pc" / "analyse.py")
analyse = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(analyse)

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg fehlt")


def synth(path: Path, bpm: float = 128.0, chord=(220.0, 261.63, 329.63, 110.0), seconds: float = 24.0,
          sr: int = 22050, amp: float = 0.5, first_beat: float = 0.25) -> None:
    """Klick-Spur mit Akkord (Standard: A-Moll, 128 BPM) als 16-bit-WAV."""
    t = np.arange(int(seconds * sr)) / sr
    x = np.zeros_like(t)
    for f in chord:
        x += 0.12 * np.sin(2 * np.pi * f * t) * (1 + 0.3 * np.sin(2 * np.pi * 0.5 * t))
    rng = np.random.default_rng(1)
    period = 60.0 / bpm
    n = int(0.05 * sr)
    for k in range(int(seconds / period)):
        s = int((first_beat + k * period) * sr)
        if s + n < len(x):
            burst = rng.standard_normal(n) * np.exp(-np.arange(n) / (0.01 * sr))
            x[s:s + n] += (0.9 if k % 4 == 0 else 0.5) * burst
    x = amp * x / np.max(np.abs(x))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((x * 32767).astype("<i2").tobytes())


# -- Analyse ---------------------------------------------------------------------------------
def test_key_and_camelot_tables():
    assert analyse.CAMELOT_MAJOR[0] == "8B" and analyse.CAMELOT_MINOR[9] == "8A"   # C-Dur / A-Moll
    assert set(analyse.CAMELOT_MAJOR.values()) == {f"{n}B" for n in range(1, 13)}
    assert set(analyse.CAMELOT_MINOR.values()) == {f"{n}A" for n in range(1, 13)}
    ch = np.zeros(12)
    for pc in (9, 0, 4):            # A C E
        ch[pc] = 1.0
    k = analyse.estimate_key(ch)
    assert k["camelot"] == "8A" and k["key"] == "A-Moll" and k["key_en"] == "A minor"
    assert analyse.estimate_key(np.zeros(12))["camelot"] == ""


def test_loudness_calibration():
    sr = analyse.SR
    t = np.arange(sr * 5) / sr
    lufs, peak = analyse.loudness((0.1 * np.sin(2 * np.pi * 997 * t)).astype(np.float32))
    assert abs(peak - (-20.0)) < 0.1
    assert abs(lufs - (-23.0)) < 0.3          # BS.1770: 997 Hz, -20 dBFS → -23,0 LKFS
    assert analyse.loudness(np.zeros(sr * 2, dtype=np.float32))[0] == -70.0


@needs_ffmpeg
def test_analyse_synthetic_tracks(tmp_path):
    a = tmp_path / "Test Artist" / "Album"
    a.mkdir(parents=True)
    synth(a / "amoll128.wav")
    synth(a / "cdur95.wav", bpm=95.0, chord=(261.63, 329.63, 392.0, 130.8))
    d = analyse.analyse(a / "amoll128.wav")
    assert abs(d["bpm"] - 128.0) < 1.0 and d["bpm_confidence"] > 0.5
    assert d["camelot"] == "8A" and d["key"] == "A-Moll"
    assert abs(d["beat_offset"] - 0.25) < 0.08
    assert -40 < d["lufs"] < -5 and d["peak_db"] <= 0
    assert d["gain_db"] + d["peak_db"] <= -1.0 + 1e-6
    assert len(d["waveform"]) == analyse.WAVEFORM_BINS and max(d["waveform"]) == 100
    assert len(d["energy"]) == 12 and d["duration"] == 24.0
    assert d["stems"] is None and d["soundpi_sidecar"] == 1
    json.dumps(d)                                   # keine numpy-Typen
    d2 = analyse.analyse(a / "cdur95.wav")
    assert abs(d2["bpm"] - 95.0) < 1.0 and d2["camelot"] == "8B"
    # Kommandozeile: schreibt Sidecars, überspringt beim zweiten Lauf, --force rechnet neu
    assert analyse.main(["--jobs", "1", "-q", str(tmp_path)]) == 0
    sc = a / "amoll128.soundpi.json"
    assert sc.exists() and (a / "cdur95.soundpi.json").exists()
    saved = json.loads(sc.read_text())
    assert saved["file"] == "amoll128.wav" and saved["camelot"] == "8A"
    assert analyse.find_audio([str(tmp_path)]) == [a / "amoll128.wav", a / "cdur95.wav"]
    assert not analyse.needs_analysis(a / "amoll128.wav", force=False, stems=False)
    assert analyse.needs_analysis(a / "amoll128.wav", force=False, stems=True)   # Stems fehlen noch
    assert analyse.needs_analysis(a / "amoll128.wav", force=True, stems=False)


@needs_ffmpeg
def test_stems_with_fake_demucs(tmp_path, monkeypatch):
    fake = tmp_path / "demucs.py"
    fake.write_text(
        "import sys, pathlib\n"
        "args = sys.argv[1:]\n"
        "out = pathlib.Path(args[args.index('-o') + 1]) / 'htdemucs' / pathlib.Path(args[-1]).stem\n"
        "out.mkdir(parents=True)\n"
        "for s in ('drums', 'bass', 'other', 'vocals'):\n"
        "    (out / f'{s}.mp3').write_bytes(b'ID3')\n"
    )
    monkeypatch.setenv("SOUNDPI_DEMUCS", f"{sys.executable} {fake}")
    song = tmp_path / "song.wav"
    synth(song, seconds=8.0)
    d = analyse.analyse(song, stems=True)
    assert d["stems"]["dir"] == "song.stems" and set(d["stems"]["files"]) == {"drums", "bass", "other", "vocals"}
    assert (tmp_path / "song.stems" / "vocals.mp3").exists()
    # Fehlender Demucs → None statt Abbruch
    monkeypatch.setenv("SOUNDPI_DEMUCS", "/nonexistent/demucs")
    assert analyse.separate_stems(song, log=lambda *_: None) is None


def test_analyse_missing_ffmpeg(tmp_path, monkeypatch):
    monkeypatch.setenv("SOUNDPI_FFMPEG", "/nonexistent/ffmpeg")
    with pytest.raises(RuntimeError, match="ffmpeg"):
        analyse.decode(tmp_path / "x.wav")


def test_sync_sh_shellcheck_and_help():
    sh = ROOT / "scripts" / "pc" / "sync.sh"
    assert sh.stat().st_mode & stat.S_IXUSR
    if shutil.which("shellcheck"):
        subprocess.run(["shellcheck", str(sh)], check=True)
    out = subprocess.run([str(sh), "--help"], capture_output=True, text=True, check=True).stdout
    assert "soundpi.local" in out


# -- Verträglichkeit --------------------------------------------------------------------------
def test_compat_rules():
    assert key_compat("8A", "8A") == 1.0
    assert key_compat("8A", "9A") == 0.9 and key_compat("1A", "12A") == 0.9
    assert key_compat("8A", "8B") == 0.8
    assert key_compat("8A", "10A") == 0.0 and key_compat("", "8A") == 0.0 and key_compat("13A", "1A") == 0.0
    assert bpm_compat(128, 128) == 1.0
    assert 0.4 < bpm_compat(128, 132) < 0.7
    assert bpm_compat(128, 140) == 0.0
    assert 0.5 < bpm_compat(64, 128) <= 0.6          # doppeltes Tempo zählt gedämpft
    assert bpm_compat(0, 128) == 0.0


# -- Am Pi: Demo-App -------------------------------------------------------------------------
@pytest.fixture
def env(tmp_path):
    cfg = config.load("/nonexistent")
    cfg["general"]["data_dir"] = str(tmp_path)
    music = tmp_path / "music"
    music.mkdir()
    cfg["mpd"]["music_dir"] = str(music)
    app = make_app(cfg, demo=True)
    loop = asyncio.new_event_loop()
    c = TestClient(TestServer(app), loop=loop)
    loop.run_until_complete(c.start_server())
    yield c, loop, app[SOUNDPI], music
    loop.run_until_complete(c.close())
    loop.close()


def test_demo_now_matching_play(env):
    c, loop, sp, music = env

    async def go():
        st = await (await c.get("/api/state")).json()
        n = st["now"]
        assert n["file"] == "Die Wellenreiter/Küstenstraße/Morgenlicht.flac"
        assert n["analysed"] is True and n["bpm"] == 124.0 and n["camelot"] == "8A" and n["key"] == "A-Moll"
        d = await (await c.get("/api/sidecar")).json()
        assert d["analysed"] and d["bpm"] == 124.0 and d["file"] == n["file"]
        s = await (await c.get("/api/sidecar/stats")).json()
        assert s["analysed"] == 6 and s["with_stems"] == 0
        m = await (await c.get("/api/sidecar/matching")).json()
        files = [x["file"] for x in m]
        assert files[0] == "Lena Sommer/Fernweh/Nachtzug.flac"              # 9A, 126 BPM: Nachbar + Tempo
        assert files[1] == "Lena Sommer/Fernweh/Sternenstaub.flac"          # 8B, 125 BPM: Dur-Partner
        assert "Die Wellenreiter/Küstenstraße/Ebbe.flac" in files           # 7A, 62 BPM (halbes Tempo)
        assert "Trio Grau/Stille Tage/Fensterbank.flac" not in files        # 3B passt nicht
        assert n["file"] not in files
        assert m[0]["title"] == "Nachtzug" and m[0]["artist"] == "Lena Sommer" and m[0]["score"] >= m[-1]["score"]
        assert (await (await c.get("/api/sidecar/matching?limit=1")).json())[0]["file"] == files[0]
        # Einreihen / sofort spielen
        r = await (await c.post("/api/sidecar/play", json={"file": files[0], "enqueue": True})).json()
        assert r["ok"] and sp.player.library.queued == [files[0]]
        r = await (await c.post("/api/sidecar/play", json={"file": "Lena Sommer/Fernweh/Nachtzug.flac"})).json()
        assert r["ok"]
        n = sp.now()
        assert n["title"] == "Nachtzug" and n["bpm"] == 126.0 and n["camelot"] == "9A"
        assert (await c.post("/api/sidecar/play", json={})).status == 400
        # Unbekannte Datei ohne Sidecar: keine Felder, nur analysed=False
        assert sp.sidecar.for_now({"file": "x/y.flac"}) == {"analysed": False}
        assert sp.sidecar.for_now({"file": ""}) == {}
        # Beamer-Pegel nutzen BPM/Offset aus dem Sidecar
        lv = await sp.screen.levels()
        assert lv["bpm"] == 126.0 and lv["source"] == "synth"
        # .lrc neben der Datei hat Vorrang vor Demo/LRCLIB
        lrc = music / "Lena Sommer" / "Fernweh"
        lrc.mkdir(parents=True)
        (lrc / "Nachtzug.lrc").write_text("[00:01.00]Erste Zeile\n[00:03.50]Zweite Zeile\n")
        ly = await (await c.get("/api/screen/lyrics?artist=Lena%20Sommer&title=Nachtzug&file="
                                "Lena%20Sommer/Fernweh/Nachtzug.flac")).json()
        assert ly["source"] == "lrc" and ly["synced"] == [[1.0, "Erste Zeile"], [3.5, "Zweite Zeile"]]
        ly = await (await c.get("/api/screen/lyrics?artist=Lena%20Sommer&title=Nachtzug")).json()
        assert ly["source"] == "demo"

    loop.run_until_complete(go())


# -- Am Pi: echte Dateien lesen -------------------------------------------------------------------
class _App:
    demo = False

    def __init__(self, music):
        self.cfg = {"mpd": {"music_dir": str(music)}}
        self.player = None


def test_sidecar_files_index_and_safety(tmp_path):
    music = tmp_path / "music"
    (music / "A" / "B").mkdir(parents=True)
    (music / "A" / "B" / "song.mp3").write_bytes(b"x")
    (music / "A" / "B" / "song.soundpi.json").write_text(json.dumps(
        {"soundpi_sidecar": 1, "file": "song.mp3", "bpm": 120.0, "camelot": "8A", "key": "A-Moll", "lufs": -10,
         "beat_offset": 0.1, "stems": {"dir": "song.stems"}, "tags": {"title": "Song", "artist": "Band"},
         "energy": [1, 2]}))
    (music / "A" / "B" / "other.flac").write_bytes(b"x")
    (music / "A" / "B" / "other.soundpi.json").write_text(json.dumps({"bpm": 121.0, "camelot": "9A"}))
    (music / "A" / "B" / "kaputt.soundpi.json").write_text("{nicht json")
    (music / "A" / "B" / "verwaist.soundpi.json").write_text(json.dumps({"bpm": 100}))   # keine Musikdatei dazu
    (music / "A" / "B" / "song.stems").mkdir()
    (music / "A" / "B" / "song.stems" / "drums.soundpi.json").write_text(json.dumps({"bpm": 1}))
    sc = Sidecar(_App(music))
    assert sc.load("A/B/song.mp3")["bpm"] == 120.0
    assert sc.load("A/B/song.mp3")["bpm"] == 120.0          # Cache
    assert sc.load("A/B/kaputt.mp3") is None and sc.load("A/B/none.mp3") is None
    assert sc.load("../etc/passwd") is None and sc.load("/abs.mp3") is None and sc.load("http://x/y.mp3") is None
    now = sc.for_now({"file": "A/B/song.mp3"})
    assert now["analysed"] and now["camelot"] == "8A" and now["beat_offset"] == 0.1 and now["stems"]
    assert "energy" not in now and "waveform" not in now
    idx = sc.index(force=True)
    assert set(idx) == {"A/B/song.mp3", "A/B/other.flac"}
    assert idx["A/B/song.mp3"]["stems"] is True and idx["A/B/song.mp3"]["tags"]["title"] == "Song"
    st = sc.stats()
    assert st["analysed"] == 2 and st["with_stems"] == 1
    m = sc.matching("A/B/song.mp3")
    assert [x["file"] for x in m] == ["A/B/other.flac"]
    assert m[0]["title"] == "other" and m[0]["artist"] == "A"
    assert sc.matching("A/B/none.mp3") == []
    # geänderte Datei → Cache verfällt
    p = music / "A" / "B" / "song.soundpi.json"
    p.write_text(json.dumps({"bpm": 99.0}))
    os.utime(p, (p.stat().st_atime, p.stat().st_mtime + 5))
    assert sc.load("A/B/song.mp3")["bpm"] == 99.0
    # Liedtext-Datei
    (music / "A" / "B" / "song.lrc").write_text("[00:01.00]Hallo\n")
    assert sc.lrc_text("A/B/song.mp3").startswith("[00:01.00]")
    assert sc.lrc_text("A/B/other.flac") is None


def test_docs_mention_sidecar():
    readme = (ROOT / "README.md").read_text()
    assert "analyse.py" in readme and "soundpi.json" in readme
    assert "sidecar" in (ROOT / "CLAUDE.md").read_text().lower()


@needs_ffmpeg
def test_karaoke_render_with_fake_demucs(tmp_path, monkeypatch):
    """Zwei-Stem-Trennung (Attrappe schreibt echte WAVs) → <Titel>.karaoke.mp3 mit Tags, Sidecar-Verweis."""
    fake = tmp_path / "demucs.py"
    fake.write_text(
        "import sys, pathlib, wave, numpy as np\n"
        "args = sys.argv[1:]\n"
        "assert '--two-stems' in args and args[args.index('--two-stems') + 1] == 'vocals', args\n"
        "out = pathlib.Path(args[args.index('-o') + 1]) / 'htdemucs' / pathlib.Path(args[-1]).stem\n"
        "out.mkdir(parents=True)\n"
        "sr = 22050; t = np.arange(sr * 2) / sr\n"
        "for name, f in (('vocals', 440.0), ('no_vocals', 110.0)):\n"
        "    x = (0.3 * np.sin(2 * np.pi * f * t) * 32767).astype('<i2')\n"
        "    with wave.open(str(out / f'{name}.wav'), 'wb') as w:\n"
        "        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(x.tobytes())\n"
    )
    monkeypatch.setenv("SOUNDPI_DEMUCS", f"{sys.executable} {fake}")
    album = tmp_path / "Band" / "Album"
    album.mkdir(parents=True)
    song = album / "Lied.wav"
    synth(song, seconds=6.0)
    d = analyse.analyse(song, karaoke=True)
    assert d["stems"]["files"] == {"vocals": "vocals.wav", "no_vocals": "no_vocals.wav"}
    assert d["karaoke"] == "Lied.karaoke.mp3" and (album / "Lied.karaoke.mp3").stat().st_size > 1000
    if shutil.which("ffprobe"):
        tags = analyse.tags(album / "Lied.karaoke.mp3")
        assert tags["title"] == "Lied (Karaoke)" and tags["genre"] == "Karaoke"
    # Karaoke-Datei zählt nicht als eigener Titel; Sidecar ohne Karaoke → nochmal nötig
    assert analyse.find_audio([str(album)]) == [song]
    analyse.sidecar_path(song).write_text(json.dumps({**d, "karaoke": None}))
    assert analyse.needs_analysis(song, force=False, stems=False, karaoke=True)
    analyse.sidecar_path(song).write_text(json.dumps(d))
    assert not analyse.needs_analysis(song, force=False, stems=False, karaoke=True)
    # Vier Stems → amix der drei ohne Gesang
    sd = album / "Lied.stems"
    for n in ("drums", "bass", "other"):
        shutil.copy(sd / "no_vocals.wav", sd / f"{n}.wav")
    name = analyse.render_karaoke(song, {"dir": "Lied.stems", "files": {"drums": "drums.wav", "bass": "bass.wav",
                                                                       "other": "other.wav", "vocals": "vocals.wav"}},
                                  {"title": "Lied", "artist": "Band", "album": "Album"})
    assert name == "Lied.karaoke.mp3"
    assert analyse.render_karaoke(song, {"dir": "Lied.stems", "files": {"vocals": "vocals.wav"}}, {}, log=lambda *_: None) is None


def test_karaoke_lookup_on_pi(tmp_path):
    music = tmp_path / "music"
    (music / "Band" / "Album").mkdir(parents=True)
    (music / "Band" / "Album" / "Lied.flac").write_bytes(b"x")
    (music / "Band" / "Album" / "Lied.karaoke.mp3").write_bytes(b"x")
    (music / "Band" / "Album" / "Lied.soundpi.json").write_text(json.dumps(
        {"bpm": 100.0, "camelot": "1A", "karaoke": "Lied.karaoke.mp3"}))
    sc = Sidecar(_App(music))
    assert sc.is_karaoke("Band/Album/Lied.karaoke.mp3") and not sc.is_karaoke("Band/Album/Lied.flac")
    assert sc.original_for("Band/Album/Lied.karaoke.mp3") == "Band/Album/Lied.flac"
    assert sc.original_for("Band/Album/Lied.flac") == "Band/Album/Lied.flac"
    assert sc.karaoke_for("Band/Album/Lied.flac") == "Band/Album/Lied.karaoke.mp3"
    assert sc.karaoke_for("Band/Album/Lied.karaoke.mp3") == "Band/Album/Lied.karaoke.mp3"
    n = sc.for_now({"file": "Band/Album/Lied.karaoke.mp3"})
    assert n["analysed"] and n["bpm"] == 100.0 and n["karaoke_on"] and n["original"] == "Band/Album/Lied.flac"
    n = sc.for_now({"file": "Band/Album/Lied.flac"})
    assert n["karaoke"] == "Band/Album/Lied.karaoke.mp3" and n["karaoke_on"] is False and "original" not in n
    (music / "Band" / "Album" / "Lied.karaoke.mp3").unlink()
    assert sc.karaoke_for("Band/Album/Lied.flac") is None   # Datei fehlt → kein Knopf
