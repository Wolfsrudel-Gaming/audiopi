"""MaClient + MusicAssistantSource gegen einen nachgebauten Music-Assistant-Server."""

import asyncio
import json

from aiohttp import WSMsgType, web
from aiohttp.test_utils import TestServer

from soundpi import config
from soundpi.ma_client import MaClient, MaError
from soundpi.sources.music_assistant import MusicAssistantSource, item_services

TOKEN = "good-token"
PLAYER = {"player_id": "sq1", "name": "Soundpi", "provider": "squeezelite", "playback_state": "idle",
          "elapsed_time": 0, "elapsed_time_last_updated": 0, "current_media": None}
QUEUE = {"queue_id": "sq1", "current_item": None, "elapsed_time": 0}
ARTIST_SPOTIFY = {"name": "Queen", "uri": "spotify://artist/1", "media_type": "artist",
                  "provider_mappings": [{"provider_domain": "spotify"}],
                  "image": {"type": "thumb", "path": "https://img/queen.jpg", "remotely_accessible": True}}
ARTIST_TIDAL = {"name": "Queen", "uri": "tidal://artist/9", "media_type": "artist",
                "provider_mappings": [{"provider_domain": "tidal"}], "metadata": {"images": [
                    {"type": "thumb", "path": "x/y.jpg", "provider": "tidal", "remotely_accessible": False}]}}
TRACK = {"name": "Bohemian Rhapsody", "uri": "tidal://track/5", "media_type": "track",
         "provider_mappings": [{"provider_domain": "tidal"}], "artists": [{"name": "Queen"}]}


def fake_server(log):
    async def ws_handler(request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        await ws.send_json({"server_version": "2.10.14", "schema_version": 65,
                            "base_url": "http://ma:8095"})
        async for msg in ws:
            if msg.type != WSMsgType.TEXT:
                continue
            m = json.loads(msg.data)
            cmd, args, mid = m["command"], m.get("args", {}), m["message_id"]
            log.append((cmd, args))
            if cmd == "auth":
                ok = args.get("token") == TOKEN
                await ws.send_json({"message_id": mid, "result": {"authenticated": ok}} if ok else
                                   {"message_id": mid, "error_code": 20, "details": "bad token"})
            elif cmd == "players/all":
                await ws.send_json({"message_id": mid, "result": [PLAYER], "partial": True})
                await ws.send_json({"message_id": mid, "result": []})
            elif cmd == "player_queues/all":
                await ws.send_json({"message_id": mid, "result": [QUEUE]})
            elif cmd == "music/search":
                await ws.send_json({"message_id": mid, "result": {
                    "artists": [ARTIST_TIDAL, ARTIST_SPOTIFY], "albums": [], "playlists": [],
                    "tracks": [TRACK]}})
            elif cmd == "music/playlists/playlist_tracks":
                assert args == {"item_id": "7", "provider_instance_id_or_domain": "tidal"}
                await ws.send_json({"message_id": mid, "result": [TRACK, {"name": "Radio Ga Ga", "uri": "tidal://track/6",
                                    "media_type": "track", "artists": [{"name": "Queen"}], "duration": 343}]})
            elif cmd == "player_queues/play_media":
                await ws.send_json({"message_id": mid, "result": None})
                playing = {**PLAYER, "playback_state": "playing", "elapsed_time": 3,
                           "current_media": {"uri": args["media"], "title": "Bohemian Rhapsody",
                                             "artist": "Queen", "album": "A Night at the Opera",
                                             "image_url": "http://ma/img.jpg", "duration": 355}}
                await ws.send_json({"event": "queue_updated", "object_id": "sq1", "data": {
                    **QUEUE, "current_item": {"name": "x", "media_item": TRACK}}})
                await ws.send_json({"event": "player_updated", "object_id": "sq1", "data": playing})
            elif cmd == "players/cmd/pause":
                await ws.send_json({"message_id": mid, "result": None})
                await ws.send_json({"event": "player_updated", "object_id": "sq1",
                                    "data": {**PLAYER, "playback_state": "paused"}})
            else:
                await ws.send_json({"message_id": mid, "error_code": 999, "details": f"unknown {cmd}"})
        return ws

    app = web.Application()
    app.router.add_get("/ws", ws_handler)
    return TestServer(app)


def test_client_and_source(tmp_path):
    log = []

    async def go():
        server = fake_server(log)
        await server.start_server()
        url = str(server.make_url("")).rstrip("/")
        import aiohttp
        async with aiohttp.ClientSession() as session:
            # falsches Token
            bad = MaClient(url, "nope", session)
            try:
                await bad.connect()
                raise AssertionError("Anmeldung hätte scheitern müssen")
            except MaError:
                pass

            client = MaClient(url, TOKEN, session)
            await client.connect()
            task = asyncio.create_task(client.run())
            await client.load_state()
            assert list(client.players) == ["sq1"]  # Teilergebnisse zusammengesetzt
            try:
                await client.call("gibt/es/nicht")
                raise AssertionError("Fehler erwartet")
            except MaError as exc:
                assert "unknown" in str(exc)
            assert client.item_image(ARTIST_SPOTIFY) == "https://img/queen.jpg"
            assert client.item_image(ARTIST_TIDAL).startswith("http://ma:8095/imageproxy?path=")
            await client.close()
            await task

        # Quelle
        token_file = tmp_path / "tok"
        token_file.write_text(TOKEN)
        cfg = config.load("/nonexistent")
        cfg["music_assistant"].update(url=url, token_file=str(token_file))
        src = MusicAssistantSource(cfg)
        await src.start()
        for _ in range(50):
            if src.connected and src._player():
                break
            await asyncio.sleep(0.05)
        assert src.connected and src.player_id == "sq1"

        # Dienst-Wunsch "auf Tidal" -> Tidal-Künstler, sonst Vorrang laut Config (Spotify zuerst)
        assert await src.search_and_play("queen", "tidal") == "Queen"
        assert log[-1] == ("player_queues/play_media",
                           {"queue_id": "sq1", "media": "tidal://artist/9", "option": "replace",
                            "shuffle": True})
        assert await src.search_and_play("queen") == "Queen"
        assert log[-1][1]["media"] == "spotify://artist/1"
        await asyncio.sleep(0.1)
        snap = src.snapshot()
        assert (snap["status"], snap["title"], snap["label"], snap["cover"]) == \
            ("play", "Bohemian Rhapsody", "Tidal", "http://ma/img.jpg")
        assert await src.search_and_play("bohemian rhapsody") == "Bohemian Rhapsody von Queen"

        results = await src.search("queen", service="spotify")
        assert [(r["type"], r["service"]) for r in results] == [("artist", "spotify")]
        # Wunschbox: nur Titel, Einreihen hinter den laufenden Titel
        tracks = await src.search_tracks("bohemian")
        assert tracks == [{"uri": "tidal://track/5", "title": "Bohemian Rhapsody", "artist": "Queen", "service": "tidal",
                           "service_label": "Tidal", "image": None, "source": "streaming"}]
        await src.play_uri("tidal://track/5", option="next")
        assert log[-1] == ("player_queues/play_media", {"queue_id": "sq1", "media": "tidal://track/5", "option": "next"})
        # Abgleich holt die Titel einer Playlist über den Client
        from soundpi.compare import Compare

        class App:
            demo = False
            streaming = src
            cfg = {"mpd": {"music_dir": str(tmp_path)}}

            class player:
                library = None

        tracks = await Compare(App()).tracks("tidal://playlist/7")
        assert tracks == [{"title": "Bohemian Rhapsody", "artist": "Queen", "uri": "tidal://track/5", "duration": 0},
                          {"title": "Radio Ga Ga", "artist": "Queen", "uri": "tidal://track/6", "duration": 343}]

        await src.pause()
        await asyncio.sleep(0.1)
        assert src.status == "pause"
        await src._session.close()
        await server.close()

    asyncio.run(go())


def test_item_services():
    assert item_services(ARTIST_TIDAL) == ["tidal"]
    assert item_services({"uri": "ytmusic://track/1"}) == ["ytmusic"]
    assert item_services({"uri": "library://track/1", "provider_mappings": []}) == []
