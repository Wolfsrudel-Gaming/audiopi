"""Wunschbox: Gäste-Seite /wish, API, Treffer aus der Bibliothek, Einreihen, Beamer-/Display-Zustand."""
import asyncio
import json

import pytest
from aiohttp.test_utils import TestClient, TestServer

from soundpi import config
from soundpi.appkeys import SOUNDPI
from soundpi.core import make_app


@pytest.fixture
def env(tmp_path):
    cfg = config.load("/nonexistent")
    cfg["general"]["data_dir"] = str(tmp_path)
    app = make_app(cfg, demo=True)
    loop = asyncio.new_event_loop()
    c = TestClient(TestServer(app), loop=loop)
    loop.run_until_complete(c.start_server())
    yield c, loop, app[SOUNDPI], tmp_path
    loop.run_until_complete(c.close())
    loop.close()


def test_wish_flow(env):
    c, loop, sp, tmp = env
    w = sp.wishes

    async def go():
        page = await (await c.get("/wish")).text()
        assert "Wunschbox" in page and "/api/wish" in page
        pub = await (await c.get("/api/wish")).json()
        assert pub["enabled"] and pub["items"] == [] and pub["now"]["title"] == "Morgenlicht"
        # Gast schickt einen Wunsch mit Treffer in der Bibliothek
        r = await c.post("/api/wish", json={"text": "  nachtzug  ", "name": "Anna"})
        assert r.status == 200
        j = await r.json()
        assert j["ok"] and j["matches"] == 1
        # Ratenbegrenzung je Absender, Validierung
        assert (await c.post("/api/wish", json={"text": "noch einer"})).status == 429
        w._last_by.clear()
        assert (await c.post("/api/wish", json={"text": "x"})).status == 400
        w._last_by.clear()
        r = await c.post("/api/wish", json={"text": "Irgendwas Unbekanntes", "name": "B" * 50})
        assert r.status == 200 and (await r.json())["matches"] == 0
        # Zustand für Display und Beamer
        st = await (await c.get("/api/state")).json()
        assert st["wishes"]["open"] == 2 and st["wishes"]["latest"][0]["text"] == "Irgendwas Unbekanntes"
        assert st["wishes"]["latest"][1] == {"text": "nachtzug", "name": "Anna"} and st["wishes"]["top"] is None
        assert st["screen"]["wishes"] is True
        pub = await (await c.get("/api/wish")).json()
        assert [i["name"] for i in pub["items"]] == ["B" * 30, "Anna"] and "by" not in pub["items"][0]
        assert pub["items"][1]["match"] == {"title": "Nachtzug", "artist": "Lena Sommer", "where": "Bibliothek"}
        assert pub["items"][0]["match"] is None and pub["items"][0]["votes"] == 0
        # Gastgeber: volle Liste, einreihen, erledigen, löschen
        full = await (await c.get("/api/wishes")).json()
        assert full["open"] == 2 and full["items"][1]["matches"][0]["file"] == "Lena Sommer/Fernweh/Nachtzug.flac"
        assert full["items"][1]["matches"][0]["source"] == "library" and "voters" not in full["items"][1]
        wid = full["items"][1]["id"]
        r = await (await c.post(f"/api/wishes/{wid}/queue", json={})).json()
        assert r["status"] == "queued" and sp.player.library.queued == ["Lena Sommer/Fernweh/Nachtzug.flac"]
        unknown = full["items"][0]["id"]
        assert (await c.post(f"/api/wishes/{unknown}/queue", json={})).status == 400
        assert (await c.post("/api/wishes/nope/queue", json={})).status == 404
        r = await (await c.post(f"/api/wishes/{unknown}/status", json={"status": "done"})).json()
        assert r["status"] == "done"
        assert (await c.post(f"/api/wishes/{unknown}/status", json={"status": "weird"})).status == 400
        assert sp.state()["wishes"]["open"] == 0
        saved = json.loads((tmp / "wishes.json").read_text())
        assert len(saved["items"]) == 2 and saved["settings"]["enabled"] is True
        r = await (await c.post("/api/wishes/clear", json={"done_only": True})).json()
        assert r["removed"] == 2 and w.items == []
        # Schließen → Gäste bekommen 403, Beamer blendet aus
        r = await (await c.post("/api/wishes/settings", json={"enabled": False})).json()
        assert r["enabled"] is False
        w._last_by.clear()
        assert (await c.post("/api/wish", json={"text": "zu spät"})).status == 403
        assert (await (await c.get("/api/wish")).json())["enabled"] is False
        # Beamer-Einstellung
        s = await (await c.post("/api/screen", json={"wishes": False})).json()
        assert s["wishes"] is False
        # Löschen
        await c.post("/api/wishes/settings", json={"enabled": True})
        w._last_by.clear()
        wid = (await (await c.post("/api/wish", json={"text": "Morgenlicht"})).json())["id"]
        assert (await c.delete(f"/api/wishes/{wid}")).status == 200 and w.items == []

    loop.run_until_complete(go())


def test_wishes_persist_and_limits(tmp_path):
    from soundpi.wishes import WISH_MAX, Wishes

    class App:
        demo = True
        cfg = {"general": {"data_dir": str(tmp_path), "name": "Soundpi"}}

        def changed(self):
            pass

        class player:
            library = None

    app = App()
    w = Wishes(app)
    w.items = [{"id": f"i{n}", "text": f"w{n}", "status": "open", "at": n} for n in range(WISH_MAX + 20)]
    w._save()
    w2 = Wishes(app)
    assert len(w2.items) == WISH_MAX and w2.items[-1]["id"] == f"i{WISH_MAX + 19}"
    assert w2.brief()["open"] == WISH_MAX and len(w2.brief()["latest"]) == 3
    assert w2.url({"url": "http://1.2.3.4:8080"}) == "http://1.2.3.4:8080/wish"
    assert w2.url({"url": None}) is None
    assert w2.url({"url": None, "hostname": "soundpi"}) == "http://soundpi.local:8080/wish"
    (tmp_path / "wishes.json").write_text("{kaputt")
    assert Wishes(app).items == []


def test_mpd_search_without_playing(tmp_path):
    """MpdSource.search liefert Treffer ohne die Wiedergabe anzufassen (gegen echten mpd, falls vorhanden)."""
    pytest.importorskip("mpd")
    from tests.test_autodj import _wav, _free_port  # noqa: F401 – nur Hilfsfunktionen
    import shutil
    import socket
    import subprocess
    import time
    if not shutil.which("mpd"):
        pytest.skip("mpd fehlt")
    music = tmp_path / "music" / "Band" / "Album"
    music.mkdir(parents=True)
    _wav(music / "Sonnenlied.wav")
    (tmp_path / "pl").mkdir()
    port = _free_port()
    conf = tmp_path / "mpd.conf"
    conf.write_text(
        f'music_directory "{tmp_path / "music"}"\nplaylist_directory "{tmp_path / "pl"}"\n'
        f'db_file "{tmp_path / "db"}"\nlog_file "{tmp_path / "log"}"\nbind_to_address "127.0.0.1"\nport "{port}"\n'
        'audio_output {\n  type "null"\n  name "null"\n  mixer_type "none"\n}\n')
    proc = subprocess.Popen(["mpd", "--no-daemon", str(conf)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                    break
            except OSError:
                time.sleep(0.2)
        from soundpi.sources.mpd_source import MpdSource
        src = MpdSource({"mpd": {"host": "127.0.0.1", "port": port}})

        async def go():
            await src.client.connect("127.0.0.1", port)
            await src.client.update()
            for _ in range(50):
                if await src.client.listall():
                    break
                await asyncio.sleep(0.1)
            src.connected = True
            hits = await src.search("sonnen")
            assert hits == [{"file": "Band/Album/Sonnenlied.wav", "title": "Sonnenlied.wav", "artist": ""}]
            assert await src.search("gibtsnicht") == []
            assert (await src.client.status())["state"] == "stop"
            src.client.disconnect()

        asyncio.run(go())
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def test_wish_streaming_match_and_votes(env):
    c, loop, sp, tmp = env
    w = sp.wishes

    async def go():
        # Streaming-Treffer (Demo: feste Tidal/Spotify-Titel) – Einreihen über die Warteschlange
        r = await (await c.post("/api/wish", json={"text": "bohemian", "name": "Tom"})).json()
        assert r["matches"] == 1 and r["match"] == {"title": "Bohemian Rhapsody", "artist": "Queen", "where": "Tidal"}
        wid = r["id"]
        full = await (await c.get("/api/wishes")).json()
        m = full["items"][0]["matches"][0]
        assert m["uri"] == "demo://track/1" and m["source"] == "streaming" and m["service"] == "tidal"
        # Bibliothek vor Streaming, wenn beides passt
        w._last_by.clear()
        r = await (await c.post("/api/wish", json={"text": "queen"})).json()
        full = await (await c.get("/api/wishes")).json()
        assert [x["source"] for x in full["items"][0]["matches"]] == ["streaming", "streaming"]
        other = full["items"][0]["id"]
        # Stimmen: je Absender einmal, nur für offene Wünsche
        v = await (await c.post(f"/api/wish/{wid}/vote")).json()
        assert v == {"ok": True, "counted": True, "votes": 1}
        v = await (await c.post(f"/api/wish/{wid}/vote")).json()
        assert v["counted"] is False and v["votes"] == 1
        assert (await c.post("/api/wish/nope/vote")).status == 404
        st = await (await c.get("/api/state")).json()
        assert st["wishes"]["top"] == {"text": "bohemian", "name": "Tom", "votes": 1}
        pub = await (await c.get("/api/wish")).json()
        assert {i["id"]: i["votes"] for i in pub["items"]} == {wid: 1, other: 0}
        assert json.loads((tmp / "wishes.json").read_text())["items"][-2]["votes"] == 1
        # Einreihen des Streaming-Treffers: Demo-Warteschlange bekommt die URI
        r = await (await c.post(f"/api/wishes/{wid}/queue", json={})).json()
        assert r["status"] == "queued" and r["uri"] == "demo://track/1" and "voters" not in r
        assert sp.player.library.queued[-1] == "Bohemian Rhapsody – Queen"
        # gezielt zweiten Treffer wählen
        r = await (await c.post(f"/api/wishes/{other}/queue", json={"uri": "demo://track/2"})).json()
        assert r["uri"] == "demo://track/2"
        # eingereihte Wünsche bekommen keine Stimmen mehr, geschlossen → 403
        assert (await (await c.post(f"/api/wish/{other}/vote")).json())["counted"] is False
        await c.post("/api/wishes/settings", json={"enabled": False})
        assert (await c.post(f"/api/wish/{wid}/vote")).status == 403
        assert sp.state()["wishes"]["top"] is None   # keine offenen mehr

    loop.run_until_complete(go())


def test_wish_queue_streaming_without_ma(tmp_path):
    """Ohne Demo und ohne verbundenen Music Assistant ist Einreihen eines Streaming-Treffers ein klarer Fehler."""
    import asyncio as aio
    from soundpi.wishes import Wishes

    class Lib:
        async def search(self, text, limit=3):
            return []

    class App:
        demo = False
        streaming = None
        cfg = {"general": {"data_dir": str(tmp_path), "name": "Soundpi"}}

        def changed(self):
            pass

        class player:
            library = Lib()

    w = Wishes(App())
    item = aio.run(w.add("irgendwas", "", "1.2.3.4"))
    assert item["matches"] == []
    with pytest.raises(ValueError):
        aio.run(w.queue(item["id"]))
    item["matches"] = [{"uri": "tidal://track/1", "title": "x", "source": "streaming"}]
    with pytest.raises(ValueError, match="nicht verbunden"):
        aio.run(w.queue(item["id"]))


def test_wish_voice_and_queued_credit(env):
    c, loop, sp, tmp = env

    async def go():
        _, reply = await sp.assistant.handle("wunschbox zu")
        assert reply == "Die Wunschbox ist zu." and sp.wishes.settings["enabled"] is False
        _, reply = await sp.assistant.handle("wunschbox auf")
        assert reply.startswith("Die Wunschbox ist offen") and sp.wishes.settings["enabled"] is True
        _, reply = await sp.assistant.handle("nächsten wunsch einreihen")
        assert reply == "Kein offener Wunsch mit passendem Titel."
        await c.post("/api/wish", json={"text": "unbekannt"})
        sp.wishes._last_by.clear()
        await c.post("/api/wish", json={"text": "nachtzug", "name": "Anna"})
        sp.wishes._last_by.clear()
        r = await (await c.post("/api/wish", json={"text": "morgenlicht", "name": "Ben"})).json()
        await c.post(f"/api/wish/{r['id']}/vote")          # Ben hat eine Stimme → kommt zuerst dran
        _, reply = await sp.assistant.handle("nächsten wunsch einreihen")
        assert reply == "Eingereiht: Morgenlicht von Ben."
        st = sp.state()
        assert st["wishes"]["queued"] == {"Die Wellenreiter/Küstenstraße/Morgenlicht.flac": "Ben"}
        assert st["now"]["next_file"] == "Die Wellenreiter/Küstenstraße/Morgenlicht.flac"
        _, reply = await sp.assistant.handle("spiel den wunsch")
        assert reply == "Eingereiht: Nachtzug von Anna."
        _, reply = await sp.assistant.handle("nächsten wunsch einreihen")
        assert reply == "Kein offener Wunsch mit passendem Titel."

    loop.run_until_complete(go())
