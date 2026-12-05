"""Klangprozessor: Equalizer, Loudness, Weichen, Laufzeit und Begrenzer über CamillaDSP 4.1.3.

Aufbau des Pakets:
  model.py     Einstellungen (Standardwerte, Grenzen, Prüfen), Presets, Anlagen-Profile (Systems)
  biquad.py    Biquad-Koeffizienten wie in CamillaDSP (reines Python)
  response.py  Frequenzgang und automatischer Headroom aus der erzeugten Konfiguration
  build.py     Einstellungen -> CamillaDSP-Konfiguration (auch als Programm: python -m soundpi.dsp.build)
  schema.py    statischer Prüfer für erzeugte Konfigurationen (aus dem Rust-Quelltext abgeleitet)
  client.py    Websocket-Client für CamillaDSP
  devices.py   ALSA-Karten aus /proc/asound (Ausgänge/Eingänge für die Hardware-Zuordnung)
  manager.py   Dsp (Zustand, Anwenden, Wächter, Mess-Haken) und DspMixer (Lautstärke über den Main-Fader)
  api.py       HTTP-Routen /api/dsp...
  signals.py   Testsignale (rosa Rauschen, Sinus, Sweep, Polarität)
  rew.py       Import der Filterliste aus Room EQ Wizard

Die Namen Dsp, DspMixer und dsp_routes werden erst beim Zugriff geladen, damit
`python -m soundpi.dsp.build` ohne aiohttp auskommt.
"""

from __future__ import annotations

__all__ = ["Dsp", "DspMixer", "dsp_routes"]


def __getattr__(name: str):
    if name in ("Dsp", "DspMixer"):
        from . import manager
        return getattr(manager, name)
    if name == "dsp_routes":
        from .api import dsp_routes
        return dsp_routes
    raise AttributeError(name)
