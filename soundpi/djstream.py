"""Mixxx-Übertragung: Soundpi nimmt den Live-Stream von Mixxx (Icecast-kompatibel) entgegen.

Mixxx (auf dem Pi oder auf einem Laptop im selben WLAN) sendet über „Live-Übertragung“ (libshout,
Servertyp Icecast 2) seinen Master-Mix als Ogg Vorbis/MP3 an diesen kleinen Server. Daraus macht
Soundpi:

- Titel/Interpret auf dem Beamer und am Display: Mixxx schickt bei jedem Titelwechsel
  ``GET /admin/metadata?mode=updinfo&mount=…&song=…`` (bei Ogg mit „dynamischer Aktualisierung“
  zusätzlich ``artist=``/``title=``), genau wie zu Icecast.
- Echte Pegel und Beat für die Visualisierung: ffmpeg dekodiert den Stream nach S16 48 kHz, daraus
  RMS/Spitze je Kanal (80 ms), ein einfacher Onset-Detektor (Beat 0..1) und eine BPM-Schätzung per
  Autokorrelation (6 s Fenster).
- Optional Wiedergabe über die Anlage (``play``): dieselben PCM-Daten gehen an ``aplay -D music``
  (Laptop legt auf, der Koffer spielt – Verzögerung ca. 0,5–1 s, nur ohne Mixxx auf dem Pi selbst).

Der Server ist absichtlich kein aiohttp-Handler: libshout schickt ``PUT``/``SOURCE`` ohne
Content-Length und streamt bis zum Verbindungsende – das kennt der HTTP-Parser nicht. Deshalb ein
eigener kleiner asyncio-Server (``[dj] stream_port``, Standard 8097) mit HTTP-Basic-Auth
(Login ``source``, Passwort aus ``data_dir/dj-stream.json``).
"""
from __future__ import annotations

import asyncio
import base64
import logging
import math
import secrets
import shutil
import time
from pathlib import Path
from urllib.parse import parse_qs, unquote_plus, urlsplit

from aiohttp import web

try:
    import numpy as np
except ImportError:   # pragma: no cover
    np = None

from .appkeys import SOUNDPI
from .util import read_json, write_json_atomic

log = logging.getLogger("soundpi.djstream")

DEFAULT_PORT = 8097
MOUNT = "/dj/stream"
LOGIN = "source"
RATE = 48000                     # Dekodierrate (= Soundpi-Mischer)
BLOCK = 0.02                     # Analyseblock 20 ms (Onset-Erkennung mit 50 Hz)
BLOCK_BYTES = int(RATE * BLOCK) * 4   # S16 stereo
LEVEL_WINDOW = 4                 # 4 Blöcke = 80 ms für RMS/Spitze
BPM_WINDOW = 300                 # 6 s Onset-Verlauf für die BPM-Schätzung
BPM_MIN, BPM_MAX = 70.0, 180.0
STALE = 1.5                      # s ohne dekodierte Daten -> Pegel gelten nicht mehr
ICE_OK = (b"<?xml version=\"1.0\"?><iceresponse><message>Metadata update successful</message>"
          b"<return>1</return></iceresponse>")


def _parse_head(head: bytes) -> tuple[str, str, str, dict[str, str]]:
    """Anfragekopf -> (Methode, Pfad, Version, Kopfzeilen klein geschrieben)."""
    lines = head.decode("latin-1").split("\r\n")
    parts = lines[0].split(" ")
    if len(parts) < 2:
        raise ValueError("ungültige Anfragezeile")
    method, path = parts[0].upper(), parts[1]
    version = parts[2] if len(parts) > 2 else "HTTP/1.0"
    headers: dict[str, str] = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    return method, path, version, headers


def split_song(song: str) -> tuple[str, str]:
    """„Interpret - Titel“ -> (Interpret, Titel); ohne Trenner ist alles Titel."""
    song = song.strip()
    for sep in (" - ", " – "):
        if sep in song:
            a, t = song.split(sep, 1)
            return a.strip(), t.strip()
    return "", song


class Analyzer:
    """RMS/Spitze/Beat/BPM aus S16-Stereo-Blöcken (20 ms)."""

    def __init__(self) -> None:
        self.rms = [0.0, 0.0]
        self.peak = [0.0, 0.0]
        self.beat = 0.0
        self.bpm = 0.0
        self.last = 0.0
        self._win: list[tuple[float, float, float, float]] = []   # (rms_l, rms_r, peak_l, peak_r)
        self._energy: list[float] = []
        self._onsets: list[float] = []
        self._blocks = 0

    def feed(self, pcm: bytes) -> None:
        n = len(pcm) // 4
        if n == 0:
            return
        if np is not None:
            a = np.frombuffer(pcm[: n * 4], dtype="<i2").reshape(-1, 2).astype(np.float32) / 32768.0
            rl, rr = float(np.sqrt(np.mean(a[:, 0] ** 2))), float(np.sqrt(np.mean(a[:, 1] ** 2)))
            pl, pr = float(np.max(np.abs(a[:, 0]))), float(np.max(np.abs(a[:, 1])))
        else:   # pragma: no cover - ohne numpy (nur Tests ohne Paket)
            import array
            a = array.array("h")
            a.frombytes(pcm[: n * 4])
            sl = sr = 0.0
            pl = pr = 0.0
            for i in range(0, 2 * n, 2):
                l, r = a[i] / 32768.0, a[i + 1] / 32768.0
                sl += l * l
                sr += r * r
                pl, pr = max(pl, abs(l)), max(pr, abs(r))
            rl, rr = math.sqrt(sl / n), math.sqrt(sr / n)
        self._win.append((rl, rr, pl, pr))
        del self._win[:-LEVEL_WINDOW]
        # Anzeige mit Nachlauf (Spitzenwert fällt langsam ab), sonst flackert die Visualisierung bei Kicks
        cur = [sum(w[0] for w in self._win) / len(self._win), sum(w[1] for w in self._win) / len(self._win)]
        self.rms = [max(c, p * 0.85) for c, p in zip(cur, self.rms)]
        self.peak = [max(c, p * 0.9) for c, p in zip([max(w[2] for w in self._win), max(w[3] for w in self._win)], self.peak)]
        # Onset: Energie des Blocks gegen den gleitenden Mittelwert der letzten ~1 s
        e = (rl + rr) / 2
        avg = sum(self._energy[-50:]) / len(self._energy[-50:]) if self._energy else e
        onset = max(0.0, e - 1.25 * avg) / (avg + 1e-4)
        self._energy.append(e)
        del self._energy[:-50]
        self._onsets.append(min(1.0, onset))
        del self._onsets[:-BPM_WINDOW]
        self.beat = max(self.beat * 0.78, min(1.0, onset * 1.5))
        self._blocks += 1
        if self._blocks % 100 == 0 and len(self._onsets) >= BPM_WINDOW // 2:
            self.bpm = self._estimate_bpm()
        self.last = time.time()

    def _estimate_bpm(self) -> float:
        x = self._onsets
        n = len(x)
        mean = sum(x) / n
        lo, hi = int(60.0 / BPM_MAX / BLOCK), int(60.0 / BPM_MIN / BLOCK)
        if np is not None:
            v = np.asarray(x, dtype=np.float32) - mean
            ac = [float(np.dot(v[: n - lag], v[lag:])) / (n - lag) for lag in range(lo, hi + 1)]
            best = max(ac)
            best_lag = lo + ac.index(best)
        else:   # pragma: no cover
            v = [a - mean for a in x]
            best, best_lag = 0.0, 0
            for lag in range(lo, hi + 1):
                sc = sum(v[i] * v[i + lag] for i in range(n - lag)) / (n - lag)
                if sc > best:
                    best, best_lag = sc, lag
        if best_lag == 0 or best <= 1e-6:
            return self.bpm
        bpm = 60.0 / (best_lag * BLOCK)
        while bpm < 85.0:
            bpm *= 2
        while bpm > 170.0:
            bpm /= 2
        return round(bpm, 1)

    def live(self) -> bool:
        return time.time() - self.last < STALE

    @staticmethod
    def to_scale(v: float) -> float:
        """Linearer Pegel (0..1 Vollaussteuerung) -> 0..1 wie beim Klangprozessor (-60 dB .. 0 dB)."""
        if v <= 0:
            return 0.0
        return max(0.0, min(1.0, (20.0 * math.log10(v) + 60.0) / 60.0))


class DjStream:
    def __init__(self, app):
        self.app = app
        self.cfg = app.cfg.get("dj", {})
        self.demo = app.demo
        self.path = Path(app.cfg.get("general", {}).get("data_dir") or "/var/lib/soundpi") / "dj-stream.json"
        data = read_json(self.path, {}) or {}
        self.password: str = data.get("password") or secrets.token_hex(4)
        self.play: bool = bool(data.get("play", False))
        if not data.get("password"):
            self._save()
        port = self.cfg.get("stream_port")
        self.port = DEFAULT_PORT if port is None else int(port)   # 0 = freier Port (Tests)
        self.host = self.cfg.get("stream_host", "0.0.0.0")
        self.server: asyncio.base_events.Server | None = None
        self.analyzer = Analyzer()
        self.connected = False
        self.since: float | None = None
        self.peer = ""
        self.content_type = ""
        self.artist = ""
        self.title = ""
        self.song_at: float | None = None
        self.bytes = 0
        self.decoder: asyncio.subprocess.Process | None = None
        self.player: asyncio.subprocess.Process | None = None
        self._reader: asyncio.Task | None = None
        self.ffmpeg = shutil.which("ffmpeg")
        self.aplay = shutil.which("aplay")
        self.player_device = "music"
        self.error = ""
        self._tasks: set[asyncio.Task] = set()

    # -- Lebenszyklus ------------------------------------------------------------
    @property
    def enabled(self) -> bool:
        return bool(self.cfg.get("enabled")) or self.demo or bool(self.cfg.get("stream_always"))

    async def start(self) -> None:
        if self.server or not self.enabled:
            return
        try:
            self.server = await asyncio.start_server(self._handle, self.host, self.port, reuse_address=True)
        except OSError as exc:
            self.error = f"Port {self.port}: {exc}"
            log.warning("Mixxx-Übertragung: Server auf Port %s nicht gestartet: %s", self.port, exc)
            return
        self.port = self.server.sockets[0].getsockname()[1]
        log.info("Mixxx-Übertragung: warte auf Port %s, Mount %s", self.port, MOUNT)

    async def close(self) -> None:
        if self.server:
            self.server.close()
            for t in list(self._tasks):      # offene Verbindungen beenden, sonst wartet wait_closed() ewig
                t.cancel()
            try:
                await asyncio.wait_for(self.server.wait_closed(), 2)
            except asyncio.TimeoutError:
                pass
            self.server = None
        await self._stop_decoder()

    def _save(self) -> None:
        try:
            write_json_atomic(self.path, {"password": self.password, "play": self.play}, 0o600)
        except OSError as exc:
            log.debug("dj-stream.json: %s", exc)

    # -- Zustand -----------------------------------------------------------------
    async def url(self) -> str:
        """Adresse für Mixxx auf einem Laptop (die erste Adresse mit Standardroute, sonst hostname.local)."""
        try:
            addrs = await self.app.addresses()
        except Exception:   # pragma: no cover - ip-Befehl fehlt
            addrs = []
        host = addrs[0]["ip"] if addrs else f"{self.app.cfg['general'].get('hostname') or 'soundpi'}.local"
        return f"http://{host}:{self.port}{MOUNT}"

    def snapshot(self) -> dict:
        return {"listening": self.server is not None, "port": self.port, "mount": MOUNT, "login": LOGIN,
                "password": self.password, "connected": self.connected, "since": self.since, "peer": self.peer,
                "format": self.content_type, "artist": self.artist, "title": self.title, "song_at": self.song_at,
                "bytes": self.bytes, "decoder": bool(self.decoder), "ffmpeg": bool(self.ffmpeg),
                "play": self.play, "playing": bool(self.player), "aplay": bool(self.aplay),
                "live": self.analyzer.live(), "bpm": self.analyzer.bpm, "error": self.error}

    def brief(self) -> dict:
        return {"connected": self.connected, "artist": self.artist, "title": self.title, "play": self.play,
                "playing": bool(self.player), "live": self.analyzer.live(), "bpm": self.analyzer.bpm}

    def levels(self) -> dict | None:
        """Echte Pegel, solange dekodierte Daten frisch sind; sonst None."""
        a = self.analyzer
        if not (self.connected and a.live()):
            return None
        return {"rms": [round(a.to_scale(v), 3) for v in a.rms], "peak": [round(a.to_scale(v), 3) for v in a.peak],
                "beat": round(a.beat, 3), "bpm": a.bpm or 0.0, "source": "stream"}

    async def set_play(self, on: bool) -> None:
        self.play = bool(on)
        self._save()
        if self.connected:
            await self._sync_player()
        self.app.changed()

    def set_song(self, song: str = "", artist: str = "", title: str = "") -> None:
        if not (artist or title):
            artist, title = split_song(unquote_plus(song))
        if (artist, title) != (self.artist, self.title):
            self.artist, self.title, self.song_at = artist, title, time.time()
            log.info("Mixxx spielt: %s – %s", artist, title)
            self.app.changed()

    # -- Verbindungen ------------------------------------------------------------
    def _auth_ok(self, headers: dict[str, str]) -> bool:
        auth = headers.get("authorization", "")
        if not auth.lower().startswith("basic "):
            return False
        try:
            user, _, pw = base64.b64decode(auth[6:].strip()).decode("utf-8", "replace").partition(":")
        except (ValueError, UnicodeError):
            return False
        return user in (LOGIN, "admin") and secrets.compare_digest(pw, self.password)

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        if task:
            self._tasks.add(task)
        try:
            await self._handle_conn(reader, writer)
        finally:
            self._tasks.discard(task)

    async def _handle_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        peer = writer.get_extra_info("peername") or ("?", 0)
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
            method, path, version, headers = _parse_head(head[:-4])
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError, ValueError) as exc:
            log.debug("Mixxx-Übertragung: unbrauchbare Anfrage von %s: %s", peer, exc)
            writer.close()
            return
        try:
            if not self._auth_ok(headers):
                await self._reply(writer, "401 Unauthorized", b"Zugangsdaten falsch",
                                  'WWW-Authenticate: Basic realm="Soundpi"')
                return
            url = urlsplit(path)
            if method == "GET" and url.path == "/admin/metadata":
                q = parse_qs(url.query, keep_blank_values=True)
                self.set_song(song=q.get("song", [""])[0], artist=q.get("artist", [""])[0],
                              title=q.get("title", [""])[0])
                await self._reply(writer, "200 OK", ICE_OK, "Content-Type: text/xml")
                return
            if method in ("PUT", "SOURCE", "POST") and url.path == MOUNT:
                if self.connected:
                    await self._reply(writer, "403 Forbidden", b"Mountpoint in use")
                    return
                await self._source(reader, writer, headers, version, peer)
                return
            await self._reply(writer, "404 Not Found", b"Nur " + MOUNT.encode())
        except (ConnectionError, asyncio.CancelledError):
            pass
        finally:
            writer.close()

    async def _reply(self, writer: asyncio.StreamWriter, status: str, body: bytes = b"", *extra: str) -> None:
        head = [f"HTTP/1.0 {status}", "Server: Soundpi", f"Content-Length: {len(body)}", "Connection: close", *extra]
        writer.write(("\r\n".join(head) + "\r\n\r\n").encode("latin-1") + body)
        try:
            await writer.drain()
        except ConnectionError:
            pass

    async def _source(self, reader, writer, headers, version, peer) -> None:
        if headers.get("expect", "").lower() == "100-continue":
            writer.write(b"HTTP/1.1 100 Continue\r\n\r\n")
        else:
            writer.write(f"{version} 200 OK\r\nServer: Soundpi\r\n\r\n".encode("latin-1"))
        await writer.drain()
        self.connected, self.since, self.peer = True, time.time(), str(peer[0])
        self.content_type = headers.get("content-type", "")
        self.bytes = 0
        self.analyzer = Analyzer()
        self.song_at = None
        name = headers.get("ice-name", "")
        log.info("Mixxx-Übertragung von %s (%s, %s)", self.peer, self.content_type or "?", name or "ohne Namen")
        await self._start_decoder()
        self.app.changed()
        try:
            while True:
                chunk = await reader.read(16384)
                if not chunk:
                    break
                self.bytes += len(chunk)
                if self.decoder and self.decoder.stdin and not self.decoder.stdin.is_closing():
                    try:
                        self.decoder.stdin.write(chunk)
                        await self.decoder.stdin.drain()
                    except (ConnectionError, RuntimeError):
                        await self._stop_decoder()
        finally:
            self.connected, self.since = False, None
            await self._stop_decoder()
            log.info("Mixxx-Übertragung beendet (%d KB)", self.bytes // 1024)
            self.app.changed()

    # -- ffmpeg (Dekodieren) und aplay (Wiedergabe) ------------------------------
    async def _start_decoder(self) -> None:
        if not self.ffmpeg:
            return
        try:
            self.decoder = await asyncio.create_subprocess_exec(
                self.ffmpeg, "-nostdin", "-loglevel", "error", "-probesize", "65536", "-analyzeduration", "0",
                "-fflags", "nobuffer", "-flags", "low_delay", "-i", "pipe:0", "-f", "s16le", "-ac", "2",
                "-ar", str(RATE), "pipe:1", stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL)
        except OSError as exc:
            log.warning("ffmpeg startet nicht: %s", exc)
            self.decoder = None
            return
        self._reader = asyncio.get_running_loop().create_task(self._read_pcm(self.decoder))
        await self._sync_player()

    async def _read_pcm(self, proc) -> None:
        try:
            while True:
                block = await proc.stdout.readexactly(BLOCK_BYTES)
                self.analyzer.feed(block)
                if self.player and self.player.stdin and not self.player.stdin.is_closing():
                    try:
                        self.player.stdin.write(block)
                        await self.player.stdin.drain()
                    except (ConnectionError, RuntimeError):
                        await self._stop_player()
        except (asyncio.IncompleteReadError, asyncio.CancelledError):
            pass

    async def _sync_player(self) -> None:
        want = self.play and self.decoder is not None and not self._local_mixxx()
        if want and not self.player:
            await self._start_player()
        elif not want and self.player:
            await self._stop_player()

    def _local_mixxx(self) -> bool:
        dj = getattr(self.app, "dj", None)
        return bool(dj and dj.snapshot().get("running"))

    async def _start_player(self) -> None:
        if not self.aplay:
            return
        if self.app.is_playing():
            try:
                await self.app.player.command("pause")   # die Anlage gehört dem Laptop-DJ
            except Exception as exc:   # pragma: no cover - Player ohne Quelle
                log.debug("pause vor Laptop-DJ: %s", exc)
        try:
            self.player = await asyncio.create_subprocess_exec(
                self.aplay, "-q", "-D", self.player_device, "-f", "S16_LE", "-c", "2", "-r", str(RATE), "-t", "raw",
                "--buffer-time=400000", "-", stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL)
            log.info("Laptop-Mix läuft über die Anlage (aplay -D %s)", self.player_device)
        except OSError as exc:
            log.warning("aplay startet nicht: %s", exc)
            self.player = None

    async def _stop_player(self) -> None:
        proc, self.player = self.player, None
        if proc:
            if proc.stdin:
                proc.stdin.close()
            try:
                await asyncio.wait_for(proc.wait(), 2)
            except asyncio.TimeoutError:
                proc.kill()

    async def _stop_decoder(self) -> None:
        proc, self.decoder = self.decoder, None
        if self._reader:
            self._reader.cancel()
            self._reader = None
        if proc:
            if proc.stdin:
                proc.stdin.close()
            try:
                await asyncio.wait_for(proc.wait(), 2)
            except asyncio.TimeoutError:
                proc.kill()
        await self._stop_player()


routes = web.RouteTableDef()


@routes.get("/api/dj/stream")
async def stream_status(request):
    """Mixxx-Übertragung: Zugangsdaten für Mixxx, Verbindung, Titel, Pegelquelle, Wiedergabe."""
    s = request.app[SOUNDPI].djstream
    return web.json_response({**s.snapshot(), "url": await s.url()})


@routes.post("/api/dj/stream")
async def stream_settings(request):
    """{"play": bool} – Laptop-Mix über die Anlage spielen (nicht, wenn Mixxx auf dem Pi läuft)."""
    s = request.app[SOUNDPI].djstream
    data = await request.json()
    if "play" in data:
        await s.set_play(bool(data["play"]))
    return web.json_response({**s.snapshot(), "url": await s.url()})
