"""Ablage der Messungen: eine JSON-Datei je Messung in <data_dir>/measure/.

    {id, time, name, output, position, mic, cal, level_db, delay_ms, polarity, snr_db, clipped,
     freqs, mag_db, corrected, …}

Höchstens `limit` Messungen (Standard 200) – die ältesten fallen heraus. Kommt ohne numpy aus.
"""

from __future__ import annotations

import bisect
import math
import re
import secrets
import time
from pathlib import Path

from ..util import read_json, write_json_atomic

LIMIT = 200
CURVES = ("freqs", "mag_db")
LEVEL_BAND = (300.0, 3000.0)
_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")


def new_id(now: float | None = None) -> str:
    return time.strftime("%Y%m%d-%H%M%S", time.localtime(now)) + "-" + secrets.token_hex(2)


def head(measurement: dict) -> dict:
    """Kopf einer Messung: alles außer den Kurven."""
    return {k: v for k, v in measurement.items() if k not in CURVES}


def valid_id(mid) -> bool:
    return isinstance(mid, str) and _ID.fullmatch(mid) is not None


class Store:
    def __init__(self, folder: str | Path, limit: int = LIMIT):
        self.folder = Path(folder)
        self.limit = max(1, int(limit))
        self._heads: dict[str, dict] | None = None

    def _path(self, mid: str) -> Path:
        return self.folder / f"{mid}.json"

    def _index(self) -> dict[str, dict]:
        if self._heads is None:
            self._heads = {}
            try:
                paths = sorted(self.folder.glob("*.json"))
            except OSError:
                paths = []
            for path in paths:
                data = read_json(path)
                if isinstance(data, dict) and valid_id(path.stem) and "mag_db" in data:
                    data["id"] = path.stem
                    self._heads[path.stem] = head(data)
        return self._heads

    def list(self) -> list[dict]:
        """Köpfe aller Messungen, neueste zuerst."""
        return sorted(self._index().values(), key=lambda h: (h.get("time") or 0, h["id"]), reverse=True)

    def get(self, mid) -> dict | None:
        if not valid_id(mid) or mid not in self._index():
            return None
        data = read_json(self._path(mid))
        if not isinstance(data, dict):
            return None
        data["id"] = mid
        return data

    def save(self, measurement: dict) -> dict:
        """Messung ablegen (vergibt `id` und `time`, falls sie fehlen) und Überzählige löschen."""
        data = dict(measurement)
        if not data.get("time"):
            data["time"] = round(time.time(), 3)
        if not valid_id(data.get("id")):
            data["id"] = new_id(data["time"])
        while data["id"] in self._index() and measurement.get("id") != data["id"]:
            data["id"] = new_id(data["time"])
        write_json_atomic(self._path(data["id"]), data)
        self._index()[data["id"]] = head(data)
        for old in self.list()[self.limit:]:
            self.delete(old["id"])
        return data

    def delete(self, mid) -> bool:
        if not valid_id(mid) or mid not in self._index():
            return False
        try:
            self._path(mid).unlink()
        except OSError:
            pass
        del self._index()[mid]
        return True

    def clear(self) -> int:
        ids = list(self._index())
        for mid in ids:
            self.delete(mid)
        return len(ids)


def _interp_log(freqs: list[float], values: list[float], at: list[float]) -> list[float]:
    logs = [math.log(f) for f in freqs]
    out = []
    for f in at:
        x = math.log(f)
        i = bisect.bisect_right(logs, x)
        if i <= 0:
            out.append(values[0])
        elif i >= len(logs):
            out.append(values[-1])
        else:
            t = (x - logs[i - 1]) / (logs[i] - logs[i - 1])
            out.append(values[i - 1] + t * (values[i] - values[i - 1]))
    return out


def band_mean(freqs: list[float], mag_db: list[float], band=LEVEL_BAND) -> float:
    vals = [m for f, m in zip(freqs, mag_db) if band[0] <= f <= band[1]] or list(mag_db)
    return sum(vals) / len(vals)


def average(measurements: list[dict], name: str = "") -> dict:
    """Mehrere Messungen energetisch mitteln (Leistung je Frequenz; Pegel werden NICHT angeglichen).

    Kopfdaten kommen von der ersten Messung (Hauptplatz zuerst angeben): Laufzeit, Mikrofon,
    Kalibrierung. Polarität = Mehrheit, Störabstand = schlechtester, übersteuert = irgendeine.
    """
    items = [m for m in measurements if m.get("freqs") and m.get("mag_db")]
    if not items:
        raise ValueError("Keine Messungen zum Mitteln")
    first = items[0]
    freqs = [float(f) for f in first["freqs"]]
    power = [0.0] * len(freqs)
    for m in items:
        mag = [float(v) for v in m["mag_db"]]
        own = [float(f) for f in m["freqs"]]
        if len(own) != len(freqs) or any(abs(a - b) > 1e-3 * b for a, b in zip(own, freqs)):
            mag = _interp_log(own, mag, freqs)
        for i, value in enumerate(mag):
            power[i] += 10.0 ** (value / 10.0)
    mag_db = [round(10.0 * math.log10(max(p / len(items), 1e-30)), 2) for p in power]
    outputs = {m.get("output") for m in items}
    snrs = [m["snr_db"] for m in items if isinstance(m.get("snr_db"), (int, float))]
    band = first.get("level_band") or LEVEL_BAND
    out = {k: v for k, v in first.items() if k not in ("id", "time", "hint") + CURVES}
    out.update({
        "name": name or f"Mittel aus {len(items)} Messungen",
        "output": first.get("output", "") if len(outputs) == 1 else "",
        "position": 0,
        "level_db": round(band_mean(freqs, mag_db, band), 2),
        "polarity": 1 if sum(m.get("polarity") or 0 for m in items) >= 0 else -1,
        "snr_db": min(snrs) if snrs else None,
        "clipped": any(bool(m.get("clipped")) for m in items),
        "corrected": all(bool(m.get("corrected")) for m in items),
        "freqs": freqs,
        "mag_db": mag_db,
        "sources": [m["id"] for m in items if m.get("id")],
    })
    return out
