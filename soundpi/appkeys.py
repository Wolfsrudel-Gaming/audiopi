"""Gemeinsame Konstanten für die Web-App (eigenes Modul, damit `python -m soundpi.core`
und `import soundpi.core` dieselben Objekte sehen)."""

import os
from pathlib import Path

from aiohttp import web

SOUNDPI: web.AppKey = web.AppKey("soundpi", object)
UI_DIR = Path(os.environ.get("SOUNDPI_UI", Path(__file__).resolve().parent.parent / "ui"))
