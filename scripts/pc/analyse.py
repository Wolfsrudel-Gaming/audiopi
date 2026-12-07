#!/usr/bin/env python3
"""Songanalyse am PC: BPM, Tonart (Camelot), Lautheit, Wellenform – als Sidecar neben die Musikdatei.

Läuft zuhause auf dem PC/Laptop (Windows, macOS, Linux), nicht auf dem Pi:
    python3 analyse.py ~/Musik                # alle neuen Dateien unter ~/Musik
    python3 analyse.py --stems Party/*.mp3    # zusätzlich Stems (Gesang/Drums/Bass/Rest) mit Demucs
    python3 analyse.py --force --jobs 4 ~/Musik

Braucht nur Python ≥ 3.10, numpy und ffmpeg (im PATH). Stems brauchen zusätzlich `pip install demucs`
(und eine Grafikkarte ist hilfreich – auf der CPU dauert ein Lied einige Minuten).

Ergebnis je Titel: `<Titel>.soundpi.json` (Endung der Musikdatei ersetzt), optional `<Titel>.stems/`.
Beides danach mit `sync.sh` (oder per Netzlaufwerk) nach /srv/soundpi/music auf den Pi kopieren –
der Pi zeigt BPM/Tonart an, schlägt passende Titel vor und bildet die Beamer-Pegel zum echten Takt nach.

Nur Rechnen mit numpy (FFT); keine librosa/essentia, damit die Installation am PC trivial bleibt.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

VERSION = 1
AUDIO_EXT = {".mp3", ".flac", ".wav", ".ogg", ".oga", ".opus", ".m4a", ".aac", ".wma", ".aiff", ".aif", ".alac"}
SR = 22050                 # reicht für BPM/Tonart, hält die Rechenzeit klein
N_FFT = 2048
HOP = 512
FRAMES_PER_SEC = SR / HOP  # ≈ 43
TARGET_LUFS = -14.0        # Streaming-üblich; Mixxx/Spotify normalisieren ähnlich
WAVEFORM_BINS = 240

# Krumhansl-Kessler-Profile (Dur/Moll), Tonart-Erkennung über Korrelation mit dem Chromagramm
MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
NOTES_DE = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "B", "H"]     # deutsch: B = Bb, H = B
NOTES_EN = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
# Camelot-Rad: Dur = B, Moll = A; C-Dur = 8B, A-Moll = 8A (Quintenzirkel)
CAMELOT_MAJOR = {0: "8B", 7: "9B", 2: "10B", 9: "11B", 4: "12B", 11: "1B", 6: "2B", 1: "3B", 8: "4B", 3: "5B", 10: "6B", 5: "7B"}
CAMELOT_MINOR = {9: "8A", 4: "9A", 11: "10A", 6: "11A", 1: "12A", 8: "1A", 3: "2A", 10: "3A", 5: "4A", 0: "5A", 7: "6A", 2: "7A"}


def sidecar_path(audio: Path) -> Path:
    return audio.with_suffix(".soundpi.json")


def stems_dir(audio: Path) -> Path:
    return audio.with_suffix(".stems")


# -- Dekodieren ------------------------------------------------------------------------
def ffmpeg_bin() -> str:
    return os.environ.get("SOUNDPI_FFMPEG") or shutil.which("ffmpeg") or "ffmpeg"


def decode(path: Path, sr: int = SR) -> np.ndarray:
    """Mono float32 via ffmpeg. Wirft RuntimeError, wenn ffmpeg fehlt oder die Datei kaputt ist."""
    cmd = [ffmpeg_bin(), "-v", "error", "-nostdin", "-i", str(path), "-vn", "-f", "f32le", "-ac", "1",
           "-ar", str(sr), "-"]
    try:
        proc = subprocess.run(cmd, capture_output=True, check=False)
    except FileNotFoundError as exc:
        raise RuntimeError("ffmpeg nicht gefunden – bitte installieren (https://ffmpeg.org) und in den PATH legen") from exc
    if proc.returncode != 0 or not proc.stdout:
        raise RuntimeError(proc.stderr.decode(errors="replace").strip() or "ffmpeg lieferte keine Daten")
    return np.frombuffer(proc.stdout, dtype=np.float32)


def tags(path: Path) -> dict:
    """Titel/Interpret/Album per ffprobe (für die Anzeige der Vorschläge am Pi)."""
    probe = os.environ.get("SOUNDPI_FFPROBE") or shutil.which("ffprobe")
    if not probe:
        return {}
    cmd = [probe, "-v", "error", "-show_entries", "format_tags=title,artist,album,album_artist,genre",
           "-of", "json", str(path)]
    try:
        out = subprocess.run(cmd, capture_output=True, check=False, timeout=30).stdout
        t = json.loads(out or b"{}").get("format", {}).get("tags", {})
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {}
    return {k.lower(): str(v) for k, v in t.items() if str(v).strip()}


# -- Spektrum -------------------------------------------------------------------------------
def stft_mag(x: np.ndarray, n_fft: int = N_FFT, hop: int = HOP) -> np.ndarray:
    """Betragsspektrum (frames × bins), Hann-Fenster, in Blöcken gerechnet (RAM)."""
    if len(x) < n_fft:
        x = np.pad(x, (0, n_fft - len(x)))
    win = np.hanning(n_fft).astype(np.float32)
    n_frames = 1 + (len(x) - n_fft) // hop
    out = np.empty((n_frames, n_fft // 2 + 1), dtype=np.float32)
    step = 2048
    for start in range(0, n_frames, step):
        idx = np.arange(start, min(start + step, n_frames))
        frames = np.lib.stride_tricks.as_strided(
            x, shape=(n_frames, n_fft), strides=(x.strides[0] * hop, x.strides[0]))[idx]
        out[idx] = np.abs(np.fft.rfft(frames * win, axis=1))
    return out


def onset_envelope(mag: np.ndarray) -> np.ndarray:
    """Spektraler Fluss (log), lokal mittelwertbereinigt, halbwellen-gleichgerichtet."""
    logm = np.log1p(mag * 10.0)
    flux = np.diff(logm, axis=0, prepend=logm[:1])
    env = np.maximum(flux, 0.0).sum(axis=1)
    win = int(FRAMES_PER_SEC)  # ~1 s gleitender Mittelwert
    kernel = np.ones(win) / win
    local = np.convolve(env, kernel, mode="same")
    env = np.maximum(env - local, 0.0)
    if env.max() > 0:
        env /= env.max()
    return env.astype(np.float32)


# -- Tempo ---------------------------------------------------------------------------------
def estimate_bpm(env: np.ndarray, bpm_min: float = 60.0, bpm_max: float = 200.0) -> tuple[float, float]:
    """(bpm, Konfidenz 0..1) aus der Autokorrelation der Onset-Kurve mit Tempo-Vorlieben um 120."""
    n = len(env)
    if n < int(FRAMES_PER_SEC * 4):
        return 0.0, 0.0
    e = env - env.mean()
    spec = np.fft.rfft(e, 2 * n)
    acf = np.fft.irfft(spec * np.conj(spec))[:n]
    if acf[0] <= 0:
        return 0.0, 0.0
    acf /= acf[0]
    lag_min = int(FRAMES_PER_SEC * 60.0 / bpm_max)
    lag_max = min(int(FRAMES_PER_SEC * 60.0 / bpm_min), n // 2 - 1)
    if lag_max <= lag_min + 2:
        return 0.0, 0.0
    lags = np.arange(lag_min, lag_max + 1)
    bpms = 60.0 * FRAMES_PER_SEC / lags
    # log-normale Vorliebe (wie librosa): Schwerpunkt 120 BPM, Breite ~1 Oktave
    prior = np.exp(-0.5 * (np.log2(bpms / 120.0) / 1.0) ** 2)
    score = acf[lags].copy()
    # Harmonische stützen: der echte Takt hat auch bei 2× Periode Energie
    double = np.clip(2 * lags, 0, n - 1)
    score = (score + 0.5 * acf[double]) / 1.5
    score *= prior
    best = int(np.argmax(score))
    lag = float(lags[best])
    # parabolische Verfeinerung auf der rohen Autokorrelation (ohne Vorliebe, sonst verschoben)
    li = int(lags[best])
    if 1 <= li < n - 1:
        y0, y1, y2 = float(acf[li - 1]), float(acf[li]), float(acf[li + 1])
        denom = (y0 - 2 * y1 + y2)
        if denom != 0:
            lag = li + 0.5 * (y0 - y2) / denom
    lag = _refine_period(acf, lag)
    bpm = 60.0 * FRAMES_PER_SEC / lag
    conf = float(max(0.0, min(1.0, acf[int(round(lag))])))
    return round(float(bpm), 2), round(conf, 3)


def _refine_period(acf: np.ndarray, lag: float, harmonics: int = 16, step: float = 0.005) -> float:
    """Periode feiner bestimmen: Summe der Autokorrelation an den Vielfachen k·P (lange Lags = genau)."""
    n = len(acf)
    k = np.arange(1, max(2, min(harmonics, int((n - 2) // (lag + 1)))) + 1)
    cands = np.arange(lag - 1.0, lag + 1.0 + step / 2, step)
    pos = cands[:, None] * k[None, :]
    i0 = np.floor(pos).astype(int)
    fr = pos - i0
    ok = i0[:, -1] + 1 < n
    if not ok.any():
        return lag
    i0, fr, cands = i0[ok], fr[ok], cands[ok]
    score = (acf[i0] * (1 - fr) + acf[i0 + 1] * fr).sum(axis=1)
    return float(cands[int(np.argmax(score))])


def beat_offset(env: np.ndarray, bpm: float) -> float:
    """Zeitpunkt (s) des ersten Schlags: Kammfilter über die Onset-Kurve bei fester Periode."""
    if bpm <= 0:
        return 0.0
    period = FRAMES_PER_SEC * 60.0 / bpm
    n = len(env)
    best, best_off = -1.0, 0.0
    for off in np.linspace(0, period, 48, endpoint=False):
        idx = np.round(np.arange(off, n, period)).astype(int)
        idx = idx[idx < n]
        s = float(env[idx].sum()) if len(idx) else 0.0
        if s > best:
            best, best_off = s, float(off)
    # halbe Fensterlänge dazu: der Fluss steigt, sobald der Schlag ins Fenster rutscht
    return round(best_off * HOP / SR + (N_FFT / 2) / SR, 3)


# -- Tonart -------------------------------------------------------------------------------
def chroma(mag: np.ndarray) -> np.ndarray:
    freqs = np.fft.rfftfreq(N_FFT, 1.0 / SR)
    use = (freqs >= 55.0) & (freqs <= 4200.0)
    midi = np.round(12 * np.log2(freqs[use] / 440.0) + 69).astype(int)
    pc = midi % 12
    power = (mag[:, use] ** 2).sum(axis=0)
    out = np.zeros(12)
    np.add.at(out, pc, power)
    if out.sum() > 0:
        out /= out.sum()
    return out


def estimate_key(ch: np.ndarray) -> dict:
    """Beste von 24 Tonarten über Korrelation; Camelot + deutscher/englischer Name."""
    if ch.sum() <= 0:
        return {"key": "", "key_en": "", "camelot": "", "key_confidence": 0.0, "mode": ""}
    scores = []
    for root in range(12):
        for mode, prof in (("major", MAJOR_PROFILE), ("minor", MINOR_PROFILE)):
            p = np.roll(prof, root)
            c = np.corrcoef(ch, p)[0, 1]
            scores.append((float(c), root, mode))
    scores.sort(reverse=True)
    (c1, root, mode), (c2, *_) = scores[0], scores[1]
    conf = max(0.0, min(1.0, (c1 - c2) * 4 + 0.3)) if c1 > 0 else 0.0
    de = f"{NOTES_DE[root]}-{'Dur' if mode == 'major' else 'Moll'}"
    en = f"{NOTES_EN[root]} {mode}"
    cam = CAMELOT_MAJOR[root] if mode == "major" else CAMELOT_MINOR[root]
    return {"key": de, "key_en": en, "camelot": cam, "key_confidence": round(conf, 3), "mode": mode}


# -- Lautheit (ITU-R BS.1770, K-Bewertung im Frequenzbereich) -------------------------------
_K1_B = (1.53512485958697, -2.69169618940638, 1.19839281085285)
_K1_A = (1.0, -1.69065929318241, 0.73248077421585)
_K2_B = (1.0, -2.0, 1.0)
_K2_A = (1.0, -1.99004745483398, 0.99007225036621)


def _biquad_mag(f: np.ndarray, b, a, fs: float = 48000.0) -> np.ndarray:
    z = np.exp(-1j * 2 * np.pi * f / fs)
    num = b[0] + b[1] * z + b[2] * z ** 2
    den = a[0] + a[1] * z + a[2] * z ** 2
    return np.abs(num / den)


def k_weight(x: np.ndarray) -> np.ndarray:
    """K-bewertetes Signal: Betragsgang der ITU-Biquads (48 kHz) per FFT auf das Signal gelegt."""
    n = len(x)
    spec = np.fft.rfft(x.astype(np.float64))
    f = np.fft.rfftfreq(n, 1.0 / SR)
    gain = _biquad_mag(f, _K1_B, _K1_A) * _biquad_mag(f, _K2_B, _K2_A)
    return np.fft.irfft(spec * gain, n)


def loudness(x: np.ndarray) -> tuple[float, float]:
    """(integrierte Lautheit LUFS, Spitzenpegel dBFS) mit absolutem (-70) und relativem (-10 LU) Gate."""
    peak = float(np.max(np.abs(x))) if len(x) else 0.0
    peak_db = 20 * math.log10(peak) if peak > 0 else -120.0
    if len(x) < SR:
        return -70.0, round(peak_db, 2)
    y = k_weight(x)
    block, hop = int(0.4 * SR), int(0.1 * SR)
    n_blocks = 1 + (len(y) - block) // hop
    idx = np.arange(n_blocks)[:, None] * hop + np.arange(block)[None, :]
    ms = (y[idx] ** 2).mean(axis=1)
    lk = -0.691 + 10 * np.log10(np.maximum(ms, 1e-12))
    keep = lk > -70.0
    if not keep.any():
        return -70.0, round(peak_db, 2)
    rel = -0.691 + 10 * math.log10(ms[keep].mean()) - 10.0
    keep &= lk > rel
    if not keep.any():
        return -70.0, round(peak_db, 2)
    lufs = -0.691 + 10 * math.log10(ms[keep].mean())
    return round(lufs, 2), round(peak_db, 2)


# -- Wellenform / Energie -------------------------------------------------------------------
def waveform(x: np.ndarray, bins: int = WAVEFORM_BINS) -> list[int]:
    if len(x) == 0:
        return [0] * bins
    edges = np.linspace(0, len(x), bins + 1).astype(int)
    peaks = np.array([np.abs(x[a:b]).max() if b > a else 0.0 for a, b in zip(edges[:-1], edges[1:])])
    top = peaks.max() or 1.0
    return [int(round(100 * p / top)) for p in peaks]


def energy_curve(x: np.ndarray, seconds: float = 2.0) -> list[int]:
    """RMS je ~2 s in 0..100 (Verlauf für Beamer-Farben, Intro/Outro)."""
    step = int(seconds * SR)
    if len(x) < step:
        return [100]
    n = len(x) // step
    rms = np.sqrt((x[: n * step].reshape(n, step) ** 2).mean(axis=1))
    top = rms.max() or 1.0
    return [int(round(100 * r / top)) for r in rms]


def intro_outro(energy: list[int], seconds: float = 2.0) -> tuple[float, float]:
    """Ende des Intros / Beginn des Outros: erstes/letztes Stück mit ≥ 60 % der Medianenergie."""
    if not energy:
        return 0.0, 0.0
    thr = 0.6 * float(np.median([e for e in energy if e > 0] or [0]))
    first = next((i for i, e in enumerate(energy) if e >= thr), 0)
    last = next((i for i in range(len(energy) - 1, -1, -1) if energy[i] >= thr), len(energy) - 1)
    return round(first * seconds, 1), round((last + 1) * seconds, 1)


# -- Stems (Demucs) -----------------------------------------------------------------------------
def demucs_cmd() -> list[str]:
    custom = os.environ.get("SOUNDPI_DEMUCS")
    if custom:
        return custom.split()
    return [sys.executable, "-m", "demucs"]


def separate_stems(audio: Path, model: str = "htdemucs", mp3: bool = True, log=print,
                   two_stems: bool = False) -> dict | None:
    """Demucs aufrufen, Ergebnis nach <Titel>.stems/ legen. None, wenn Demucs fehlt oder scheitert.

    two_stems: nur Gesang/Rest trennen (schneller) – reicht für Karaoke.
    """
    out = stems_dir(audio)
    with tempfile.TemporaryDirectory(prefix="soundpi-stems-") as tmp:
        cmd = demucs_cmd() + ["-n", model, "-o", tmp]
        if two_stems:
            cmd += ["--two-stems", "vocals"]
        if mp3:
            cmd += ["--mp3", "--mp3-bitrate", "192"]
        cmd.append(str(audio))
        try:
            proc = subprocess.run(cmd, capture_output=True, check=False)
        except FileNotFoundError:
            log("  Demucs nicht gefunden: pip install demucs")
            return None
        if proc.returncode != 0:
            log("  Demucs fehlgeschlagen: " + proc.stderr.decode(errors="replace").strip()[-400:])
            return None
        produced = [p for p in Path(tmp).rglob("*") if p.is_file() and p.suffix.lower() in (".mp3", ".wav", ".flac")]
        if not produced:
            log("  Demucs lieferte keine Dateien")
            return None
        out.mkdir(exist_ok=True)
        files = {}
        for p in produced:
            dest = out / p.name
            shutil.move(str(p), dest)
            files[p.stem] = dest.name
    return {"dir": out.name, "model": model, "files": files}


def karaoke_path(audio: Path) -> Path:
    return audio.with_name(audio.stem + ".karaoke.mp3")


def render_karaoke(audio: Path, stems: dict, tag: dict, log=print) -> str | None:
    """Instrumental (alles außer Gesang) als <Titel>.karaoke.mp3 mit Tags „… (Karaoke)“, Genre Karaoke.

    MPD indiziert die Datei wie jeden Titel; Soundpi hält sie über das Genre aus „Alles zufällig“ heraus
    und tauscht sie per Knopf an gleicher Stelle gegen das Original.
    """
    files = stems.get("files") or {}
    sdir = audio.parent / stems["dir"]
    if "no_vocals" in files:
        inputs = [sdir / files["no_vocals"]]
    else:
        inputs = [sdir / files[k] for k in ("drums", "bass", "other") if k in files]
    if not inputs or not all(p.is_file() for p in inputs):
        log("  Karaoke: keine Stems ohne Gesang gefunden")
        return None
    out = karaoke_path(audio)
    cmd = [ffmpeg_bin(), "-v", "error", "-y", "-nostdin"]
    for p in inputs:
        cmd += ["-i", str(p)]
    if len(inputs) > 1:
        cmd += ["-filter_complex", f"amix=inputs={len(inputs)}:normalize=0:dropout_transition=0"]
    title = tag.get("title") or audio.stem
    meta = {"title": f"{title} (Karaoke)", "genre": "Karaoke", "comment": "Soundpi Karaoke (Demucs)"}
    for k in ("artist", "album_artist", "date"):
        if tag.get(k):
            meta[k] = tag[k]
    if tag.get("album"):
        meta["album"] = f"{tag['album']} (Karaoke)"
    for k, v in meta.items():
        cmd += ["-metadata", f"{k}={v}"]
    cmd += ["-vn", "-codec:a", "libmp3lame", "-q:a", "3", str(out)]
    proc = subprocess.run(cmd, capture_output=True, check=False)
    if proc.returncode != 0:
        log("  Karaoke: ffmpeg fehlgeschlagen: " + proc.stderr.decode(errors="replace").strip()[-300:])
        return None
    return out.name


# -- Analyse eines Titels ----------------------------------------------------------------------
def analyse(audio: Path, *, stems: bool = False, karaoke: bool = False, target_lufs: float = TARGET_LUFS,
            log=print) -> dict:
    x = decode(audio)
    duration = len(x) / SR
    mag = stft_mag(x)
    env = onset_envelope(mag)
    bpm, bpm_conf = estimate_bpm(env)
    key = estimate_key(chroma(mag))
    lufs, peak_db = loudness(x)
    gain = target_lufs - lufs
    if peak_db + gain > -1.0:               # Spitzen nicht über -1 dBFS schieben
        gain = -1.0 - peak_db
    energy = energy_curve(x)
    intro_end, outro_start = intro_outro(energy)
    data = {
        "soundpi_sidecar": VERSION,
        "file": audio.name,
        "analysed": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "duration": round(duration, 2),
        "bpm": bpm,
        "bpm_confidence": bpm_conf,
        "beat_offset": beat_offset(env, bpm),
        **key,
        "lufs": lufs,
        "peak_db": peak_db,
        "gain_db": round(gain, 2),
        "target_lufs": target_lufs,
        "intro_end": intro_end,
        "outro_start": outro_start,
        "waveform": waveform(x),
        "energy": energy,
        "tags": tags(audio),
        "stems": None,
        "karaoke": None,
    }
    if stems or karaoke:
        data["stems"] = separate_stems(audio, log=log, two_stems=karaoke and not stems)
        if data["stems"]:
            data["karaoke"] = render_karaoke(audio, data["stems"], data["tags"], log=log)
    return data


def needs_analysis(audio: Path, force: bool, stems: bool, karaoke: bool = False) -> bool:
    sc = sidecar_path(audio)
    if force or not sc.exists():
        return True
    try:
        if sc.stat().st_mtime < audio.stat().st_mtime:
            return True
        if stems or karaoke:
            old = json.loads(sc.read_text(encoding="utf-8"))
            if stems and not old.get("stems"):
                return True
            if karaoke and not old.get("karaoke"):
                return True
    except (OSError, ValueError):
        return True
    return False


def find_audio(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    for p in paths:
        path = Path(p).expanduser()
        if path.is_dir():
            found += sorted(q for q in path.rglob("*") if q.is_file() and q.suffix.lower() in AUDIO_EXT
                            and ".stems" not in q.parent.name and not q.stem.endswith(".karaoke"))
        elif path.is_file():
            found.append(path)
        else:
            print(f"übersprungen (nicht gefunden): {p}", file=sys.stderr)
    return found


def _work(args: tuple) -> tuple[str, dict | None, str]:
    path, stems, karaoke, target, quiet = args
    audio = Path(path)
    try:
        data = analyse(audio, stems=stems, karaoke=karaoke, target_lufs=target,
                       log=(lambda *_: None) if quiet else print)
        sidecar_path(audio).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        return path, data, ""
    except Exception as exc:  # noqa: BLE001 – ein kaputter Titel bricht nicht den Lauf ab
        return path, None, str(exc)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Soundpi-Songanalyse am PC: BPM, Tonart, Lautheit, Wellenform, Stems.")
    ap.add_argument("paths", nargs="+", help="Musikdateien oder Ordner (werden rekursiv durchsucht)")
    ap.add_argument("--force", "-f", action="store_true", help="auch schon analysierte Titel neu rechnen")
    ap.add_argument("--stems", action="store_true", help="vier Stems mit Demucs erzeugen (pip install demucs) + Karaoke-Datei")
    ap.add_argument("--karaoke", action="store_true", help="nur Gesang/Rest trennen (schneller) und <Titel>.karaoke.mp3 erzeugen")
    ap.add_argument("--jobs", "-j", type=int, default=max(1, (os.cpu_count() or 2) // 2),
                    help="parallele Titel (Standard: halbe CPU-Zahl; mit --stems besser 1)")
    ap.add_argument("--target-lufs", type=float, default=TARGET_LUFS, help="Ziel-Lautheit für gain_db (Standard -14)")
    ap.add_argument("--quiet", "-q", action="store_true")
    a = ap.parse_args(argv)

    files = find_audio(a.paths)
    todo = [f for f in files if needs_analysis(f, a.force, a.stems, a.karaoke)]
    if not a.quiet:
        print(f"{len(files)} Titel gefunden, {len(todo)} zu analysieren"
              + (" (mit Stems)" if a.stems else " (mit Karaoke)" if a.karaoke else ""))
    if not todo:
        return 0
    jobs = 1 if (a.stems or a.karaoke) else max(1, a.jobs)
    work = [(str(f), a.stems, a.karaoke, a.target_lufs, a.quiet) for f in todo]
    t0 = time.time()
    ok = failed = 0
    if jobs > 1 and len(work) > 1:
        from multiprocessing import Pool
        with Pool(jobs) as pool:
            results = pool.imap_unordered(_work, work)
            for i, (path, data, err) in enumerate(results, 1):
                ok, failed = _report(i, len(work), path, data, err, ok, failed, a.quiet)
    else:
        for i, w in enumerate(work, 1):
            path, data, err = _work(w)
            ok, failed = _report(i, len(work), path, data, err, ok, failed, a.quiet)
    if not a.quiet:
        print(f"fertig: {ok} analysiert, {failed} Fehler, {time.time() - t0:.0f} s")
    return 1 if failed and not ok else 0


def _report(i, n, path, data, err, ok, failed, quiet):
    name = Path(path).name
    if data is None:
        failed += 1
        print(f"[{i}/{n}] FEHLER {name}: {err}", file=sys.stderr)
    else:
        ok += 1
        if not quiet:
            stems = (" +Stems" if data.get("stems") else "") + (" +Karaoke" if data.get("karaoke") else "")
            print(f"[{i}/{n}] {name}: {data['bpm']:.1f} BPM · {data['camelot']} ({data['key']}) · "
                  f"{data['lufs']:.1f} LUFS · {data['duration']:.0f} s{stems}")
    return ok, failed


if __name__ == "__main__":
    sys.exit(main())
