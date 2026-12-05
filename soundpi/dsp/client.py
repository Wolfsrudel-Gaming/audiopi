"""Schlanker Websocket-Client für CamillaDSP (Protokoll v4.1.3).

Protokoll (camilladsp `websocket.md`, `enum WsCommand`/`WsReply`/`WsResult` in src/socketserver.rs):

  -> "GetVersion"                      Befehl ohne Argument: JSON-Text
  -> {"SetVolume": -20.0}              Befehl mit Argument: Objekt mit einem Schlüssel
  -> {"SetFaderVolume": [1, -12.0]}    mehrere Argumente: Liste
  <- {"GetVersion": {"result": "Ok", "value": "4.1.3"}}
  <- {"SetVolume": {"result": "Ok"}}
  <- {"SetConfigJson": {"result": {"ConfigValidationError": "…"}}}   Fehler mit Text
  <- {"SetFaderVolume": {"result": "InvalidFaderError"}}             Fehler ohne Text
  <- {"Invalid": {"error": "…"}}                                     Befehl nicht lesbar

Antworten tragen keine Kennung, sie kommen in der Reihenfolge der Befehle. Deshalb läuft immer
nur ein Befehl gleichzeitig (Sperre). Bricht die Verbindung ab, baut der nächste Aufruf sie neu auf.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import aiohttp

log = logging.getLogger(__name__)

_NO_ARG = object()


class DspError(Exception):
    """CamillaDSP nicht erreichbar oder Befehl abgelehnt. `code` = Fehlername von CamillaDSP."""

    def __init__(self, message: str, code: str = ""):
        super().__init__(message)
        self.code = code


class CamillaClient:
    def __init__(self, url: str, session: aiohttp.ClientSession | None = None, timeout: float = 5.0):
        self.url = url
        self.timeout = timeout
        self._session = session
        self._own_session = session is None
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._lock = asyncio.Lock()

    @property
    def connected(self) -> bool:
        return self._ws is not None and not self._ws.closed

    async def connect(self) -> None:
        """Verbindung aufbauen (wird von call() bei Bedarf selbst aufgerufen)."""
        async with self._lock:
            await self._connect()

    async def _connect(self) -> None:
        if self.connected:
            return
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
            self._own_session = True
        try:
            self._ws = await asyncio.wait_for(
                self._session.ws_connect(self.url, max_msg_size=0), self.timeout)
        except (aiohttp.ClientError, OSError, asyncio.TimeoutError) as exc:
            self._ws = None
            raise DspError(f"CamillaDSP nicht erreichbar ({self.url}): {exc or type(exc).__name__}",
                           "offline") from exc

    async def _drop(self) -> None:
        ws, self._ws = self._ws, None
        if ws is not None:
            try:
                await ws.close()
            except Exception:  # noqa: BLE001 - Verbindung ist ohnehin verloren
                pass

    async def close(self) -> None:
        async with self._lock:
            await self._drop()
            if self._own_session and self._session is not None:
                await self._session.close()
                self._session = None

    async def call(self, command: str, arg: Any = _NO_ARG) -> Any:
        """Befehl senden, Antwort abwarten, `value` zurückgeben (None bei Befehlen ohne Wert).

        Löst DspError aus, wenn CamillaDSP nicht erreichbar ist (code "offline") oder den Befehl
        ablehnt (code = z. B. "ConfigValidationError", "RateLimitExceededError").
        """
        async with self._lock:
            await self._connect()
            assert self._ws is not None
            try:
                await self._ws.send_str(json.dumps(command if arg is _NO_ARG else {command: arg}))
                msg = await self._ws.receive(timeout=self.timeout)
            except (aiohttp.ClientError, OSError, asyncio.TimeoutError, RuntimeError) as exc:
                # Nach einer Zeitüberschreitung käme die alte Antwort beim nächsten Befehl an:
                # Verbindung verwerfen, der nächste Aufruf verbindet neu.
                await self._drop()
                raise DspError(f"Verbindung zu CamillaDSP gestört: {exc or type(exc).__name__}",
                               "offline") from exc
            except asyncio.CancelledError:
                # Mitten im Befehl abgebrochen: seine Antwort käme sonst beim nächsten Befehl an
                await self._drop()
                raise
            if msg.type != aiohttp.WSMsgType.TEXT:
                await self._drop()
                raise DspError("Verbindung zu CamillaDSP getrennt", "offline")
            try:
                reply = json.loads(msg.data)
            except ValueError as exc:
                await self._drop()
                raise DspError("Unlesbare Antwort von CamillaDSP", "protocol") from exc
        if not isinstance(reply, dict) or not reply:
            raise DspError(f"Unerwartete Antwort von CamillaDSP: {reply!r}", "protocol")
        if "Invalid" in reply:
            raise DspError(f"CamillaDSP versteht '{command}' nicht: "
                           f"{(reply['Invalid'] or {}).get('error', '')}", "Invalid")
        body = reply.get(command)
        if not isinstance(body, dict):
            async with self._lock:
                await self._drop()      # Antwort gehört zu einem anderen Befehl: neu aufsetzen
            raise DspError(f"Antwort passt nicht zu '{command}': {reply!r}", "protocol")
        result = body.get("result")
        if result != "Ok":
            if isinstance(result, dict) and result:
                code, text = next(iter(result.items()))
                raise DspError(f"{command}: {code}: {text}", code)
            raise DspError(f"{command}: {result}", str(result))
        return body.get("value")

    # -- Befehle ------------------------------------------------------------------------

    async def get_version(self) -> str:
        return await self.call("GetVersion")

    async def get_state(self) -> str:
        """Running | Paused | Inactive | Starting | Stalled"""
        return await self.call("GetState")

    async def get_stop_reason(self) -> Any:
        return await self.call("GetStopReason")

    async def get_volume(self) -> float:
        return float(await self.call("GetVolume"))

    async def set_volume(self, db: float) -> None:
        """Main-Fader in dB. CamillaDSP klemmt auf -150 ... +50 und zusätzlich auf volume_limit."""
        await self.call("SetVolume", float(db))

    async def get_mute(self) -> bool:
        return bool(await self.call("GetMute"))

    async def set_mute(self, mute: bool) -> None:
        await self.call("SetMute", bool(mute))

    async def get_config_json(self) -> dict | None:
        """Aktive Konfiguration (CamillaDSP liefert sie als JSON-Text im JSON)."""
        text = await self.call("GetConfigJson")
        return json.loads(text) if text else None

    async def set_config_json(self, conf: dict | str) -> None:
        """Neue Konfiguration setzen. Der Wert muss ein Text sein, der JSON enthält."""
        await self.call("SetConfigJson", conf if isinstance(conf, str) else json.dumps(conf))

    async def validate_config_json(self, conf: dict | str) -> None:
        await self.call("ValidateConfigJson", conf if isinstance(conf, str) else json.dumps(conf))

    async def get_clipped_samples(self) -> int:
        return int(await self.call("GetClippedSamples"))

    async def reset_clipped_samples(self) -> None:
        await self.call("ResetClippedSamples")

    async def get_rate_adjust(self) -> float:
        """Korrekturfaktor des Rate-Adjust (1.0 = keine Korrektur; 0.0 = noch nie geregelt)."""
        return float(await self.call("GetRateAdjust"))

    async def get_buffer_level(self) -> int:
        return int(await self.call("GetBufferLevel"))

    async def get_capture_rate(self) -> int:
        return int(await self.call("GetCaptureRate"))

    async def get_processing_load(self) -> float:
        return float(await self.call("GetProcessingLoad"))

    async def get_playback_signal_peak(self) -> list[float]:
        """Spitzenpegel je Ausgangskanal im letzten Block, in dB (leer, solange nichts gemessen ist)."""
        return list(await self.call("GetPlaybackSignalPeak") or [])

    async def get_playback_signal_peak_since(self, seconds: float) -> list[float]:
        return list(await self.call("GetPlaybackSignalPeakSince", float(seconds)) or [])

    async def get_playback_signal_rms(self) -> list[float]:
        return list(await self.call("GetPlaybackSignalRms") or [])

    async def get_capture_signal_peak(self) -> list[float]:
        return list(await self.call("GetCaptureSignalPeak") or [])
