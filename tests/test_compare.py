"""Abgleich Streaming-Liste ↔ Bibliothek, Einkaufsliste."""
import asyncio

import pytest
from aiohttp.test_utils import TestClient, TestServer

from soundpi import config
from soundpi.appkeys import SOUNDPI
from soundpi.compare import norm_artist, norm_title, parse_uri
from soundpi.core import make_app


@pytest.fixture
def env(tmp_path):
    cfg = config.load("/nonexistent")
    cfg["general"]["data_dir"] = str(tmp_path)
    cfg["mpd"]["music_dir"] = str(tmp_path / "music")
    app = make_app(cfg, demo=True)
    loop = asyncio.new_event_loop()
    c = TestClient(TestServer(app), loop=loop)
    loop.run_until_complete(c.start_server())
    yield c, loop, app[SOUNDPI], tmp_path
    loop.run_until_complete(c.close())
    loop.close()


@pytest.mark.parametrize("a,b,same", [
    ("Bohemian Rhapsody", "Bohemian Rhapsody - 2011 Remaster", True),
    ("Sternenstaub", "Sternenstaub (feat. Trio Grau)", True),
    ("Blinding Lights", "Blinding Lights (Radio Edit)", True),
    ("Levitating", "Levitating feat. DaBaby", True),
    ("Kaffee & Regen", "Kaffee & Regen (Live)", False),     # Live-Fassung ist ein anderer Titel
    ("Nachtzug", "Nachtzug II", False),
])
def test_norm_title(a, b, same):
    assert (norm_title(a) == norm_title(b)) is same


def test_norm_artist_and_uri():
    assert norm_artist("Lena Sommer feat. Trio Grau") == "lenasommer"
    assert parse_uri("tidal://playlist/12ab") == ("tidal", "playlist", "12ab")
    assert parse_uri("spotify://album/x") == ("spotify", "album", "x")
    with pytest.raises(ValueError):
        parse_uri("nix")


def test_compare_demo_and_export(env):
    c, loop, sp, tmp = env

    async def go():
        r = await (await c.get("/api/compare?uri=demo://2&name=Mein%20Mix")).json()
        assert (r["total"], r["owned"], r["missing"], r["name"]) == (6, 3, 3, "Mein Mix")
        by = {t["title"]: t["owned"] for t in r["tracks"]}
        assert by["Morgenlicht"] == "Die Wellenreiter/Küstenstraße/Morgenlicht.flac"
        assert by["Nachtzug (feat. Trio Grau)"] == "Lena Sommer/Fernweh/Nachtzug.flac"
        assert by["Kaffee & Regen - 2024 Remaster"] == "Trio Grau/Stille Tage/Kaffee & Regen.flac"
        assert by["Bohemian Rhapsody"] is None and by["Dancing Queen"] is None
        # Live-Fassung zählt nicht als vorhanden
        r3 = await (await c.get("/api/compare?uri=demo://3")).json()
        assert {t["title"]: bool(t["owned"]) for t in r3["tracks"]} == {"Nachtzug": True, "Kaffee & Regen (Live)": False}
        assert (await c.get("/api/compare?uri=demo://99")).status == 400
        assert (await c.get("/api/compare?uri=")).status == 400
        # Cache: zweiter Aufruf liefert dieselbe Zeit, force erneuert
        r2 = await (await c.get("/api/compare?uri=demo://2")).json()
        assert r2["at"] == r["at"]
        r2 = await (await c.get("/api/compare?uri=demo://2&force=1")).json()
        assert r2["at"] >= r["at"]
        # Einkaufsliste im Musikordner
        e = await (await c.post("/api/compare/export", json={"uri": "demo://2", "name": "Mein Mix"})).json()
        assert e["ok"] and e["missing"] == 3
        path = tmp / "music" / "Einkaufsliste – Mein Mix.txt"
        assert e["path"] == str(path) and path.is_file()
        text = path.read_text(encoding="utf-8")
        assert text.startswith("Einkaufsliste: Mein Mix\n3 von 6 Titeln fehlen als Datei")
        assert "Queen – Bohemian Rhapsody" in text and "ABBA – Dancing Queen" in text and "Morgenlicht" not in text
        # Ohne fehlende Titel: Hinweis statt Liste
        e = await (await c.post("/api/compare/export", json={"uri": "demo://4", "name": "Queen: /bad\\name"})).json()
        assert e["missing"] == 2
        assert (tmp / "music" / "Einkaufsliste – Queen badname.txt").is_file()

    loop.run_until_complete(go())


def test_compare_without_ma(tmp_path):
    from soundpi.compare import Compare

    class App:
        demo = False
        streaming = None
        cfg = {"mpd": {"music_dir": str(tmp_path)}}

        class player:
            library = None

    c = Compare(App())
    with pytest.raises(ConnectionError):
        asyncio.run(c.tracks("tidal://playlist/1"))
    with pytest.raises(ValueError):
        asyncio.run(c.tracks("tidal://track/1"))
    assert c.export({"name": "", "uri": "x", "total": 0, "tracks": []}).name == "Einkaufsliste – Liste.txt"
    assert "nichts zu kaufen" in (tmp_path / "Einkaufsliste – Liste.txt").read_text()
