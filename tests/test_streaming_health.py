"""Music-Assistant-Diagnose am Display: /api/streaming/health, /login, /restart (Demo + Attrappen)."""
import asyncio
import json
import os
import stat

import pytest
from aiohttp.test_utils import TestClient, TestServer

from soundpi import config
from soundpi.appkeys import SOUNDPI
from soundpi.core import Soundpi, make_app


@pytest.fixture
def client(tmp_path):
    cfg = config.load("/nonexistent")
    cfg["general"]["data_dir"] = str(tmp_path)
    app = make_app(cfg, demo=True)
    loop = asyncio.new_event_loop()
    c = TestClient(TestServer(app), loop=loop)
    loop.run_until_complete(c.start_server())
    yield c, loop
    loop.run_until_complete(c.close())


def test_health_demo_and_restart(client):
    c, loop = client

    async def go():
        h = await (await c.get("/api/streaming/health")).json()
        assert h["reachable"] is True and h["service"] == "active" and h["installed"] is True
        login = await (await c.get("/api/streaming/login")).json()
        assert login["health"]["reachable"] is True
        # Dienst "abgestürzt" nachstellen (Demo-Schalter) -> Neustart bringt ihn zurück
        app = c.server.app[SOUNDPI]
        app.demo_ma.update(service="failed, exit-code", reachable=False, log=["mass: Traceback"])
        h = await (await c.get("/api/streaming/health")).json()
        assert h["reachable"] is False and h["service"].startswith("failed") and h["log"] == ["mass: Traceback"]
        r = await (await c.post("/api/streaming/restart", json={})).json()
        assert r["ok"] is True and r["health"]["reachable"] is True and r["health"]["service"] == "active"

    loop.run_until_complete(go())


def _fake_bin(tmp_path, systemctl_out, journal_out, journal_code=0):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "systemctl").write_text("#!/bin/sh\n" + systemctl_out)
    (b / "journalctl").write_text(f"#!/bin/sh\ncat <<'EOT'\n{journal_out}\nEOT\nexit {journal_code}\n")
    (b / "sudo").write_text("#!/bin/sh\necho \"$@\" >>\"$(dirname \"$0\")/calls\"\nexit 0\n")
    for f in b.iterdir():
        f.chmod(f.stat().st_mode | stat.S_IEXEC)
    return b


def test_health_real_failed_unit(tmp_path, monkeypatch):
    """Native Einheit geladen, aber abgestürzt; Port antwortet nicht; Journal lesbar; Installer-Warnung."""
    b = _fake_bin(tmp_path, '''
case "$*" in
  *soundpi-music-assistant-docker*) echo "LoadState=not-found"; echo "ActiveState=inactive"; exit 0 ;;
  *soundpi-music-assistant*) echo "LoadState=loaded"; echo "ActiveState=failed"; echo "SubState=failed"; echo "Result=exit-code"; exit 0 ;;
esac
''', "mass: ModuleNotFoundError: No module named 'aiolibdatachannel'\nsystemd: Failed with result 'exit-code'.")
    monkeypatch.setenv("PATH", f"{b}:{os.environ['PATH']}")
    cfg = config.load("/nonexistent")
    cfg["general"]["data_dir"] = str(tmp_path)
    cfg["music_assistant"]["url"] = "http://127.0.0.1:1"      # nichts lauscht -> nicht erreichbar
    (tmp_path / "install.json").write_text(json.dumps({"finished": 1, "ok": True, "warnings": [
        "Music Assistant ohne Docker nicht einsatzbereit – siehe Protokoll", "segno nicht installiert"]}))
    app = make_app(cfg, demo=False)
    sp: Soundpi = app[SOUNDPI]
    monkeypatch.setattr("soundpi.core.MA_NATIVE_BIN", str(tmp_path / "nope"))
    h = asyncio.run(sp.streaming_health())
    assert h["unit"] == "soundpi-music-assistant"
    assert h["service"] == "failed (failed), exit-code"
    assert h["reachable"] is False and h["installed"] is False
    assert h["log"][0].startswith("mass: ModuleNotFoundError")
    assert h["warnings"] == ["Music Assistant ohne Docker nicht einsatzbereit – siehe Protokoll"]
    assert h["connected"] is False


def test_health_no_unit_and_restart_calls_sudo(tmp_path, monkeypatch):
    b = _fake_bin(tmp_path, 'echo "LoadState=not-found"; exit 0\n', "", journal_code=1)
    monkeypatch.setenv("PATH", f"{b}:{os.environ['PATH']}")
    cfg = config.load("/nonexistent")
    cfg["general"]["data_dir"] = str(tmp_path)
    cfg["music_assistant"]["url"] = "http://127.0.0.1:1"
    app = make_app(cfg, demo=False)
    sp: Soundpi = app[SOUNDPI]
    monkeypatch.setattr("soundpi.core.MA_NATIVE_BIN", str(tmp_path / "nope"))
    h = asyncio.run(sp.streaming_health())
    assert h["unit"] is None and h["service"] is None and h["installed"] is False and h["log"] == []

    loop = asyncio.new_event_loop()
    c = TestClient(TestServer(app), loop=loop)
    loop.run_until_complete(c.start_server())
    try:
        r = loop.run_until_complete(c.post("/api/streaming/restart", json={}))
        d = loop.run_until_complete(r.json())
        assert d["ok"] is True
        assert "systemctl restart soundpi-music-assistant" in (b / "calls").read_text()
    finally:
        loop.run_until_complete(c.close())


def test_sudoers_allows_both_units():
    text = open("systemd/soundpi.sudoers").read()
    assert "systemctl restart soundpi-music-assistant," in text
    assert "systemctl restart soundpi-music-assistant-docker," in text


def test_addresses_prefers_default_route(tmp_path, monkeypatch):
    """Kabel + WLAN + Docker: die Adresse an der Standardroute zuerst, Docker-Brücke nie."""
    b = tmp_path / "bin"
    b.mkdir()
    (b / "ip").write_text('''#!/bin/sh
case "$*" in
  *addr*) cat <<'EOT'
2: eth0    inet 192.168.178.168/24 brd 192.168.178.255 scope global dynamic eth0\\       valid_lft 800sec
3: wlan0    inet 192.168.178.40/24 brd 192.168.178.255 scope global dynamic noprefixroute wlan0\\       valid_lft 86000sec
4: docker0    inet 172.17.0.1/16 brd 172.17.255.255 scope global docker0\\       valid_lft forever
EOT
;;
  *route*) echo "default via 192.168.178.1 dev wlan0 proto dhcp src 192.168.178.40 metric 600" ;;
esac
''')
    (b / "ip").chmod(0o755)
    monkeypatch.setenv("PATH", f"{b}:{os.environ['PATH']}")
    cfg = config.load("/nonexistent")
    cfg["general"]["data_dir"] = str(tmp_path)
    sp: Soundpi = make_app(cfg, demo=False)[SOUNDPI]
    addrs = asyncio.run(sp.addresses())
    assert [a["ip"] for a in addrs] == ["192.168.178.40", "192.168.178.168"]
    assert addrs[0]["iface"] == "wlan0" and addrs[0]["default"] is True and addrs[1]["default"] is False


def test_mode_ma_docker_arg_and_install_log(client, tmp_path, monkeypatch):
    c, loop = client

    async def go():
        r = await (await c.post("/api/system/mode", json={"streaming": True, "ma_docker": True})).json()
        assert r["ok"] is True and r["args"] == ["--streaming", "--ma-docker"]

    loop.run_until_complete(go())
    log = tmp_path / "ma.log"
    log.write_text("--- ma-native.sh install 2026-12-07 06:00:00 (Music Assistant 2.10.15)\n    alt\n--- fertig: ok\n"
                   "--- ma-native.sh install 2026-12-07 06:30:00 (Music Assistant 2.10.15)\n"
                   "    Python 3.14.6\nerror: Failed to build aiolibdatachannel\n  Caused by: cmake failed\n"
                   "--- fertig: FEHLER (Code 1)\n")
    lines = Soundpi.install_log_tail(str(log), 15, marker="--- ma-native.sh")
    assert lines == ["Python 3.14.6", "error: Failed to build aiolibdatachannel", "Caused by: cmake failed",
                     "--- fertig: FEHLER (Code 1)"]


def test_mode_sh_accepts_ma_docker():
    text = open("scripts/mode.sh").read()
    assert "--ma-docker)" in text or "|--ma-docker)" in text


def test_ma_native_sh_structure():
    """Schutz vor stillen Abbrüchen: Protokoll, Vorprüfung, tmp auf der SD-Karte, Wiederholung."""
    text = open("scripts/ma-native.sh").read()
    assert 'LOG=/var/log/soundpi-ma-install.log' in text
    assert 'export TMPDIR="$DATA/.tmp"' in text
    assert "preflight\n" in text and "retry 2 as_soundpi" in text
    assert "--quiet --python \"$MA/venv/bin/python\" \\\\" not in text   # Hauptinstallation nicht mehr stumm
    assert "cmd_install 2>&1 | tee -a \"$LOG\"" in text
    # Das Wheel allein startet nicht (hass_client fehlt): requirements_all.txt der Version gehört dazu
    assert 'MA_REQS_URL="https://raw.githubusercontent.com/music-assistant/server/${MA_VERSION}/requirements_all.txt"' in text
    assert '-r "$reqs" "music-assistant@${MA_WHEEL_URL}"' in text
    assert "import music_assistant.controllers.webserver" in text


def test_health_setup_fields_and_qr(client):
    """Neue Felder für die Einrichtungsseite (Schritte, Konten, Fortschritt) und QR-Code-Route."""
    pytest.importorskip("segno")
    c, loop = client

    async def go():
        h = await (await c.get("/api/streaming/health")).json()
        assert set(h["services"]) >= {"spotify", "tidal", "ytmusic"}
        assert h["token"] is True and h["setup_done"] is True and h["installing"] is False
        assert h["install_progress"] == [] and h["qr"] is True
        assert {"domain", "name", "available"} <= set(h["providers"][0])
        r = await c.get("/api/streaming/qr.svg")
        assert r.status == 200 and r.headers["Content-Type"].startswith("image/svg+xml")
        body = await r.text()
        assert "<svg" in body

    loop.run_until_complete(go())


def test_ui_setup_page_wired():
    """Vollbild-Seite statt Dialog: Markup, Stile und Skript passen zusammen."""
    html = open("ui/index.html", encoding="utf-8").read()
    js = open("ui/app.js", encoding="utf-8").read()
    css = open("ui/app.css", encoding="utf-8").read()
    for i in ("ma-sheet", "ma-steps", "ma-main", "ma-close", "ma-refresh"):
        assert f'id="{i}"' in html, i
    assert "renderLogin" not in js and "initMaSetup();" in js
    for s in ("ma-restart", "ma-reinstall", "ma-docker", "/api/streaming/qr.svg", "/api/streaming/login"):
        assert s in js, s
    assert ".fullsheet" in css and ".ma-steps" in css and "overflow-y: auto" in css
