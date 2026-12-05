"""Mikrofon-Kalibrierung: Dateien lesen, interpolieren, aus einer Vergleichsmessung ableiten.

Format (wie Room EQ Wizard, miniDSP, Dayton): Textdatei, je Zeile `Frequenz dB [Phase]`,
getrennt durch Leerzeichen, Tab, Semikolon oder Komma; Dezimalpunkt oder -komma. Zeilen, die
mit `*`, `"`, `#` oder `;` beginnen, sind Kommentare; alles andere ohne Zahl am Anfang
(Kopfzeilen wie `Sens Factor = …`) wird übersprungen.

Die Kurve sagt, um wie viele dB das Mikrofon zu laut (+) oder zu leise (−) aufnimmt; beim
Auswerten wird sie von der Messung abgezogen.

Soundpi schreibt in den Kommentarkopf zusätzlich:

    * label: Anzeigename
    * trust: measured | generic | none     (gemessen / grobe Näherung / keine Korrektur)
    * f_min: 50                            (gültiger Bereich in Hz – außerhalb korrigiert
    * f_max: 12000                          der Auto-EQ nicht)
"""

from __future__ import annotations

import bisect
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..util import write_atomic

TRUST = ("measured", "generic", "none")
COMMENT_CHARS = ('*', '"', '#', ';')
BUILTIN_DIR = Path(os.environ.get(
    "SOUNDPI_MICS", Path(__file__).resolve().parent.parent.parent / "config" / "mics"))
SUFFIXES = (".txt", ".cal")
MAX_BYTES = 256 * 1024
MAX_USER = 40
NAME_LENGTH = 32
LEVEL_BAND = (300.0, 3000.0)

_META = re.compile(r"^(label|trust|f_min|f_max)\s*[:=]\s*(.+)$", re.IGNORECASE)
_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


@dataclass
class Calibration:
    name: str = ""
    freqs: list[float] = field(default_factory=list)
    db: list[float] = field(default_factory=list)
    label: str = ""
    trust: str = "measured"
    f_min: float = 0.0
    f_max: float = 0.0
    builtin: bool = False

    def __post_init__(self):
        if self.trust not in TRUST:
            self.trust = "measured"
        if self.freqs:
            if not self.f_min or self.f_min <= 0:
                self.f_min = self.freqs[0]
            if not self.f_max or self.f_max <= 0:
                self.f_max = self.freqs[-1]
        self._logf = [math.log(f) for f in self.freqs]

    def at(self, freqs) -> list[float]:
        """Korrekturwerte (dB) bei den Frequenzen – linear über log f, an den Rändern konstant."""
        logf, db = self._logf, self.db
        if not logf:
            return [0.0 for _ in freqs]
        out = []
        for f in freqs:
            x = math.log(max(float(f), 1e-6))
            i = bisect.bisect_right(logf, x)
            if i <= 0:
                out.append(db[0])
            elif i >= len(logf):
                out.append(db[-1])
            else:
                t = (x - logf[i - 1]) / (logf[i] - logf[i - 1])
                out.append(db[i - 1] + t * (db[i] - db[i - 1]))
        return out

    def head(self) -> dict:
        return {"name": self.name, "label": self.label or self.name, "trust": self.trust,
                "f_min": round(self.f_min, 1), "f_max": round(self.f_max, 1),
                "builtin": self.builtin}

    def dump(self) -> str:
        lines = ["* Soundpi Mikrofon-Kalibrierung",
                 f"* label: {self.label or self.name}",
                 f"* trust: {self.trust}",
                 f"* f_min: {self.f_min:g}",
                 f"* f_max: {self.f_max:g}",
                 "* Frequenz (Hz)  Abweichung (dB)"]
        lines += [f"{f:.2f}\t{v:.2f}" for f, v in zip(self.freqs, self.db)]
        return "\n".join(lines) + "\n"


def _numbers(line: str) -> list[float]:
    parts = [p.strip(",") for p in re.split(r"[\s;]+", line.strip())]
    parts = [p for p in parts if p]
    if len(parts) == 1:                      # „1000,-0.5“: das Komma trennt die Spalten
        parts = parts[0].split(",")
    out: list[float] = []
    for part in parts[:3]:
        try:
            out.append(float(part.replace(",", ".")))
        except ValueError:
            break
    return out


def parse(text: str, name: str = "", trust: str | None = None, builtin: bool = False) -> Calibration:
    """Kalibrierdatei lesen. ValueError mit deutscher Meldung, wenn nichts Brauchbares drinsteht."""
    meta: dict[str, str] = {}
    points: dict[float, float] = {}
    for raw in text.lstrip("﻿").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line[0] in COMMENT_CHARS:
            match = _META.match(line.lstrip('*"#; \t').rstrip('" \t'))
            if match:
                meta[match.group(1).lower()] = match.group(2).strip()
            continue
        nums = _numbers(line)
        if len(nums) < 2 or not math.isfinite(nums[0]) or not math.isfinite(nums[1]):
            continue
        freq, value = nums[0], nums[1]
        if freq <= 0:
            continue
        if abs(value) > 60.0:
            raise ValueError(f"Unplausibler Wert bei {freq:g} Hz: {value:g} dB")
        points[freq] = value
    if len(points) < 2:
        raise ValueError("Keine Kalibrierdaten gefunden (erwartet: Zeilen „Frequenz dB“)")
    freqs = sorted(points)

    def number(key: str) -> float:
        try:
            return float(meta.get(key, "0").replace(",", "."))
        except ValueError:
            return 0.0

    return Calibration(name=name, freqs=freqs, db=[points[f] for f in freqs],
                       label=meta.get("label", ""),
                       trust=trust or meta.get("trust", "measured").lower(),
                       f_min=max(number("f_min"), 0.0), f_max=max(number("f_max"), 0.0),
                       builtin=builtin)


def derive(reference_measurement: dict, own_measurement: dict, reference_cal: Calibration,
           name: str = "", label: str = "") -> Calibration:
    """Kalibrierung für das eigene Mikrofon aus einer Vergleichsmessung.

    Gleiche Box, gleicher Ort, nacheinander mit dem Referenz-Mikrofon und dem eigenen gemessen.
    Beide Messungen müssen OHNE Mikrofon-Korrektur vorliegen (`freqs`, `mag_db`); die Kurve des
    Referenz-Mikrofons ist `reference_cal`. Ergebnis: Unterschied der beiden Mikrofone, über
    1/3 Oktave geglättet, im Mittel 300 Hz–3 kHz auf 0 dB gesetzt (die Empfindlichkeit zählt
    nicht). Gültig ist der Bereich, in dem beide Messungen genug Signal haben.
    """
    import numpy as np

    from . import sweep

    f = np.asarray(reference_measurement["freqs"], dtype=float)
    ref = np.asarray(reference_measurement["mag_db"], dtype=float)
    own_f = np.asarray(own_measurement["freqs"], dtype=float)
    own = np.asarray(own_measurement["mag_db"], dtype=float)
    if len(f) < 3 or len(f) != len(ref) or len(own_f) != len(own):
        raise ValueError("Messung ohne Kurve")
    if len(own_f) != len(f) or not np.allclose(own_f, f, rtol=1e-3):
        own = np.interp(np.log(f), np.log(own_f), own)
    truth = ref - np.asarray(reference_cal.at(f))            # so klingt die Box wirklich
    diff = sweep.smooth(f, own - truth, "1/3", domain="db")
    diff = diff - sweep.band_mean(f, diff, LEVEL_BAND)
    ok = ((ref > sweep.band_mean(f, ref, LEVEL_BAND) - 20.0)
          & (own > sweep.band_mean(f, own, LEVEL_BAND) - 20.0)
          & (f >= reference_cal.f_min) & (f <= reference_cal.f_max))
    best, start = (0, 0), None
    for i, flag in enumerate(list(ok) + [False]):             # längster zusammenhängender Bereich
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            if i - start > best[1] - best[0]:
                best = (start, i)
            start = None
    lo, hi = best
    if hi - lo < 3:
        raise ValueError("Die Messungen haben keinen gemeinsamen brauchbaren Bereich")
    diff[:lo], diff[hi:] = diff[lo], diff[hi - 1]             # außerhalb nichts Erfundenes
    return Calibration(name=name, freqs=[round(float(v), 2) for v in f],
                       db=[round(float(v), 2) for v in diff], label=label or name,
                       trust="measured" if reference_cal.trust == "measured" else "generic",
                       f_min=float(f[lo]), f_max=float(f[hi - 1]))


def clean_name(name) -> str:
    """Dateiname aus einem frei eingegebenen Namen: Kleinbuchstaben, Ziffern, Bindestrich."""
    text = str(name or "").strip().lower().translate(_UMLAUTS)
    for suffix in SUFFIXES:
        if text.endswith(suffix):
            text = text[:-len(suffix)]
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:NAME_LENGTH].strip("-")
    if not text:
        raise ValueError("Name fehlt")
    return text


class Library:
    """Mitgelieferte Kalibrierungen (config/mics) und eigene (<data_dir>/mics)."""

    def __init__(self, user_dir: str | Path, builtin_dir: str | Path | None = None):
        self.user_dir = Path(user_dir)
        self.builtin_dir = Path(builtin_dir) if builtin_dir else BUILTIN_DIR
        self._cache: dict[Path, tuple[float, Calibration | None]] = {}

    def _read(self, path: Path, builtin: bool) -> Calibration | None:
        try:
            mtime = path.stat().st_mtime
        except OSError:
            return None
        cached = self._cache.get(path)
        if cached and cached[0] == mtime:
            return cached[1]
        try:
            cal = parse(path.read_text(encoding="utf-8", errors="replace"), path.stem, builtin=builtin)
            if builtin and not cal.label:
                cal.label = path.stem
        except (OSError, ValueError):
            cal = None
        self._cache[path] = (mtime, cal)
        return cal

    def _scan(self) -> dict[str, Calibration]:
        found: dict[str, Calibration] = {}
        for folder, builtin in ((self.user_dir, False), (self.builtin_dir, True)):
            try:
                paths = sorted(p for p in folder.iterdir() if p.suffix in SUFFIXES)
            except OSError:
                continue
            for path in paths:
                cal = self._read(path, builtin)
                if cal:
                    found[path.stem] = cal          # mitgelieferte gewinnen bei gleichem Namen
        return found

    def is_builtin(self, name: str) -> bool:
        return any((self.builtin_dir / f"{name}{s}").is_file() for s in SUFFIXES)

    def list(self) -> list[dict]:
        cals = self._scan().values()
        order = {"none": 0, "generic": 1, "measured": 2}
        return [c.head() for c in sorted(cals, key=lambda c: (not c.builtin, order[c.trust], c.name))]

    def get(self, name) -> Calibration | None:
        return self._scan().get(str(name or ""))

    def add(self, cal: Calibration) -> Calibration:
        """Eigene Kalibrierung speichern (Name wird bereinigt; mitgelieferte bleiben geschützt)."""
        cal.name = clean_name(cal.name)
        if self.is_builtin(cal.name):
            raise ValueError("Dieser Name gehört zu einer mitgelieferten Kalibrierung")
        existing = [h for h in self.list() if not h["builtin"] and h["name"] != cal.name]
        if len(existing) >= MAX_USER:
            raise ValueError(f"Höchstens {MAX_USER} eigene Kalibrierungen")
        cal.builtin = False
        cal.label = (cal.label or cal.name)[:60]
        write_atomic(self.user_dir / f"{cal.name}.txt", cal.dump())
        return cal

    def save(self, name, text: str, label: str = "", trust: str | None = None) -> Calibration:
        """Hochgeladene Datei prüfen und unter `name` ablegen."""
        if len(text.encode("utf-8", errors="replace")) > MAX_BYTES:
            raise ValueError("Datei ist zu groß")
        cal = parse(text, clean_name(name), trust=trust if trust in TRUST else None)
        if label:
            cal.label = str(label).strip()
        return self.add(cal)

    def delete(self, name) -> None:
        name = str(name or "")
        if self.is_builtin(name):
            raise ValueError("Mitgelieferte Kalibrierungen lassen sich nicht löschen")
        removed = False
        if re.fullmatch(r"[a-z0-9-]+", name):
            for suffix in SUFFIXES:
                path = self.user_dir / f"{name}{suffix}"
                if path.is_file():
                    path.unlink()
                    self._cache.pop(path, None)
                    removed = True
        if not removed:
            raise KeyError(name)
