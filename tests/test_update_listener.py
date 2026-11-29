"""Push-Empfänger gegen einen nachgebauten ntfy-Server."""

import asyncio
import json

from aiohttp import web
from aiohttp.test_utils import TestServer

from soundpi import config
from soundpi import update_listener as ul


def test_listener_triggers_update(tmp_path, monkeypatch):
    topic_file = tmp_path / "update-topic"
    topic_file.write_text("soundpi-geheim123\n")
    monkeypatch.setattr(ul, "TOPIC_FILE", topic_file)
    trigger_log = tmp_path / "triggered"
    requested = []

    async def stream(request):
        requested.append(request.path)
        resp = web.StreamResponse()
        await resp.prepare(request)
        for ev in ({"event": "open"}, {"event": "keepalive"},
                   {"event": "message", "message": "main abc1234"},
                   {"event": "message", "message": "main def5678"}):  # zweite: gebündelt
            await resp.write((json.dumps(ev) + "\n").encode())
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.3)
        return resp

    async def go():
        app = web.Application()
        app.router.add_get("/{topic}/json", stream)
        server = TestServer(app)
        await server.start_server()
        cfg = config.load("/nonexistent")
        cfg["general"]["data_dir"] = str(tmp_path)
        cfg["update"]["push_server"] = str(server.make_url("")).rstrip("/")
        listener = ul.Listener(cfg, trigger_cmd=["sh", "-c", f"echo x >> {trigger_log}"])
        task = asyncio.create_task(listener.run())
        await asyncio.sleep(0.6)
        status = json.loads((tmp_path / "update-push.json").read_text())
        task.cancel()
        await server.close()
        return status

    status = asyncio.run(go())
    assert requested[0] == "/soundpi-geheim123/json"
    assert status["configured"] and status["last_message"] == "main abc1234"
    assert trigger_log.read_text().count("x") == 1  # mehrere Meldungen -> eine Prüfung


def test_listener_without_topic(tmp_path, monkeypatch):
    monkeypatch.setattr(ul, "TOPIC_FILE", tmp_path / "fehlt")
    cfg = config.load("/nonexistent")
    cfg["general"]["data_dir"] = str(tmp_path)

    async def go():
        task = asyncio.create_task(ul.Listener(cfg).run())
        await asyncio.sleep(0.1)
        task.cancel()

    asyncio.run(go())
    assert json.loads((tmp_path / "update-push.json").read_text())["configured"] is False
