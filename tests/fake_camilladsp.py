"""Nachgebautes CamillaDSP (Websocket-Protokoll v4.1.3) für die Tests.

Antworten haben exakt die Form aus camilladsp `websocket.md` / `enum WsReply` in
src/socketserver.rs. Eine per SetConfigJson gesetzte Konfiguration wird mit
soundpi.dsp.schema geprüft – wie CamillaDSP in zwei Stufen: Einlesen (ConfigReadError) und
validate_config (ConfigValidationError).

    fake = FakeCamilla()
    url = await fake.start()        # ws://127.0.0.1:<port>
    ...
    await fake.stop()
"""

from __future__ import annotations

import asyncio
import json

from aiohttp import WSMsgType, web
from aiohttp.test_utils import TestServer

from soundpi.dsp import schema

# Befehle ohne Argument, die nur einen Wert liefern: Name -> Attribut
_GETTERS = {
    "GetVersion": "version", "GetState": "state", "GetVolume": "volume", "GetMute": "mute",
    "GetClippedSamples": "clipped", "GetRateAdjust": "rate_adjust",
    "GetBufferLevel": "buffer_level", "GetCaptureRate": "capture_rate",
    "GetProcessingLoad": "load", "GetPlaybackSignalPeak": "peak", "GetPlaybackSignalRms": "rms",
    "GetCaptureSignalPeak": "peak", "GetStopReason": "stop_reason",
}


class FakeCamilla:
    def __init__(self, config: dict | None = None):
        self.version = "4.1.3"
        self.state = "Running"
        self.stop_reason = "None"
        self.volume = -40.0             # wie beim Start mit -g-40
        self.mute = False
        self.config = config
        self.clipped = 0
        self.rate_adjust = 1.0
        self.buffer_level = 2048
        self.capture_rate = 48000
        self.load = 3.5
        self.peak = [-12.0, -12.5]
        self.rms = [-20.0, -21.0]
        self.rate_limit = 0             # so viele SetConfigJson mit RateLimitExceededError ablehnen
        self.silent = False             # True: Befehle annehmen, aber nicht antworten
        self.delay = 0.0                # so viele Sekunden mit jeder Antwort warten
        self.log: list = []             # alle Befehle: "Name" oder ("Name", Argument)
        self.set_configs: list[dict] = []
        self.connections = 0
        self._sockets: set[web.WebSocketResponse] = set()
        self._server: TestServer | None = None

    # -- Server -------------------------------------------------------------------------

    def make_app(self) -> web.Application:
        app = web.Application()
        app.router.add_get("/", self._handler)
        return app

    async def start(self, port: int | None = None) -> str:
        kwargs = {"port": port} if port else {}
        self._server = TestServer(self.make_app(), **kwargs)
        await self._server.start_server()
        return f"ws://127.0.0.1:{self._server.port}"

    @property
    def port(self) -> int:
        return self._server.port

    async def stop(self) -> None:
        await self.drop_connections()
        if self._server is not None:
            await self._server.close()
            self._server = None

    async def drop_connections(self) -> None:
        for ws in list(self._sockets):
            await ws.close()

    def commands(self, name: str) -> list:
        """Argumente aller empfangenen Befehle dieses Namens."""
        return [c[1] if isinstance(c, tuple) else None for c in self.log
                if (c[0] if isinstance(c, tuple) else c) == name]

    async def _handler(self, request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        self.connections += 1
        self._sockets.add(ws)
        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    continue
                reply = self.handle(msg.data)
                if self.delay:
                    await asyncio.sleep(self.delay)
                if reply is not None and not self.silent:
                    await ws.send_str(json.dumps(reply))
        finally:
            self._sockets.discard(ws)
        return ws

    # -- Protokoll ----------------------------------------------------------------------

    def handle(self, text: str) -> dict | None:
        try:
            cmd = json.loads(text)
        except ValueError as exc:
            return {"Invalid": {"error": str(exc)}}
        if isinstance(cmd, str):
            name, arg, has_arg = cmd, None, False
        elif isinstance(cmd, dict) and len(cmd) == 1:
            (name, arg), = cmd.items()
            has_arg = True
        else:
            return {"Invalid": {"error": "expected value"}}
        self.log.append((name, arg) if has_arg else name)

        if name in _GETTERS and not has_arg:
            return {name: {"result": "Ok", "value": getattr(self, _GETTERS[name])}}
        if name == "GetPlaybackSignalPeakSince" and self._is_num(arg):
            return {name: {"result": "Ok", "value": self.peak}}
        if name == "SetVolume" and self._is_num(arg):
            self.volume = max(-150.0, min(50.0, float(arg)))    # clamped_volume()
            return {name: {"result": "Ok"}}
        if name == "SetMute" and isinstance(arg, bool):
            self.mute = arg
            return {name: {"result": "Ok"}}
        if name == "ResetClippedSamples" and not has_arg:
            self.clipped = 0
            return {name: {"result": "Ok"}}
        if name == "GetConfigJson" and not has_arg:
            # serde_json::to_string der aktiven Konfig: ein JSON-Text im JSON ("null" ohne Konfig)
            return {name: {"result": "Ok", "value": json.dumps(self.config)}}
        if name == "SetConfigJson" and isinstance(arg, str):
            return {name: {"result": self._config(arg, apply=True)}}
        if name == "ValidateConfigJson" and isinstance(arg, str):
            # WsReply::ValidateConfigJson trägt immer auch `value`: bei Erfolg die geprüfte
            # Konfiguration als JSON-Text, bei einem Fehler den Fehlertext (src/socketserver.rs)
            result = self._config(arg, apply=False)
            value = arg if result == "Ok" else next(iter(result.values()))
            return {name: {"result": result, "value": value}}
        # Unbekannter Befehl oder falscher Argumenttyp: serde kann ihn nicht lesen
        return {"Invalid": {"error": f"unknown variant `{name}` or invalid arguments"}}

    @staticmethod
    def _is_num(value) -> bool:
        return isinstance(value, (int, float)) and not isinstance(value, bool)

    def _config(self, text: str, apply: bool):
        try:
            conf = json.loads(text)
        except ValueError as exc:
            return {"ConfigReadError": str(exc)}
        read, invalid = schema.check_split(conf)
        if read:
            return {"ConfigReadError": read[0]}
        if invalid:
            return {"ConfigValidationError": invalid[0]}
        if apply:
            if self.rate_limit > 0:
                self.rate_limit -= 1
                return "RateLimitExceededError"
            self.config = conf
            self.set_configs.append(conf)
        return "Ok"


class StandInApp:
    """Ersatz für das Soundpi-Objekt aus core.py – nur das, was soundpi.dsp davon benutzt."""

    def __init__(self, cfg: dict, data_dir, demo: bool = False):
        from pathlib import Path

        self.cfg = cfg
        self.data_dir = Path(data_dir)
        self.demo = demo
        self.playing = False
        self.changes = 0
        self.dsp = None
        self.mixer = None

    def changed(self) -> None:
        self.changes += 1

    def is_playing(self) -> bool:
        return self.playing


def make_cfg(tmp_path, layout: str = "stereo", url: str = "ws://127.0.0.1:9") -> dict:
    """Auto-Profil mit Daten- und Konfigdatei im Testordner."""
    import copy

    from soundpi import config

    cfg = copy.deepcopy(config.defaults("car"))
    cfg["general"]["data_dir"] = str(tmp_path)
    cfg["dsp"].update(layout=layout, url=url, config_file=str(tmp_path / "camilladsp.yml"))
    return cfg
