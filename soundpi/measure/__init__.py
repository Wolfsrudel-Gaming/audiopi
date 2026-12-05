"""Einmessen: Lautsprecher mit einem Mikrofon vermessen und den Klangprozessor danach einstellen.

Aufbau des Pakets:
  sweep.py        Messsignale (Zeitreferenz + Sweep, rosa Rauschen) und Auswertung (numpy)
  calibration.py  Mikrofon-Kalibrierdateien: lesen, interpolieren, aus Vergleichsmessung ableiten
  eqfit.py        Auto-EQ: Zielkurven und Filtervorschlag (Peaking-Filter)
  store.py        Ablage der Messungen (<data_dir>/measure), energetisches Mitteln
  session.py      Measure: Ablauf einer Messung (CamillaDSP umschalten, aplay/arecord), Angleichen
  api.py          HTTP-Routen /api/measure...

numpy wird nur hier gebraucht. Fehlt es, lässt sich das Paket trotzdem laden; `Measure.available`
ist dann False und die Oberfläche zeigt den Hinweis aus `Measure.problem`.
"""

from __future__ import annotations

from .api import measure_routes
from .session import Measure, MeasureError

__all__ = ["Measure", "MeasureError", "measure_routes"]
