"""Kleine Helfer, die mehrere Module brauchen."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path


def write_atomic(path: str | Path, text: str, mode: int = 0o644) -> None:
    """Datei so schreiben, dass sie nie halb fertig herumliegt.

    Im Auto kann der Strom jederzeit weg sein. Deshalb: in eine temporäre Datei im selben Ordner
    schreiben, auf die Karte zwingen (fsync) und erst dann über die alte Datei schieben.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    try:  # auch den Verzeichniseintrag sichern
        dfd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except OSError:
        pass


def write_json_atomic(path: str | Path, data, mode: int = 0o644) -> None:
    write_atomic(path, json.dumps(data, ensure_ascii=False, indent=1), mode)


def read_json(path: str | Path, default=None):
    """JSON-Datei lesen; fehlt sie oder ist sie kaputt, den Standardwert liefern."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
