"""Soundpi im Auto: Zündung, Herunterfahren, Verstärker-Freigabe, Lenkstock-Tasten, Fahrsperre.

Zwei Hälften, die nur über HTTP miteinander reden:

- Dienst ``soundpi-car`` (``python3 -m soundpi.car.daemon``): System-Python, läuft als root,
  nur Standardbibliothek + ``lgpio``. Module: ``gpio``, ``power``, ``matrix``, ``daemon``.
- Teil von soundpi-core (venv, aiohttp): ``controller`` (Klasse ``Car``), ``api`` (``car_routes``),
  ``speed`` (Tempo-Lautstärke über gpsd).

WICHTIG: Dieses Paket-Modul importiert bewusst nichts – der Dienst darf weder aiohttp noch
andere venv-Pakete brauchen.
"""
