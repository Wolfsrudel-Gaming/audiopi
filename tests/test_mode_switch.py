"""Betriebsart und Bausteine vom Display aus: /api/system/mode, install.conf/install.json, scripts/mode.sh."""

import asyncio
import os
import subprocess
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

from soundpi import config, core
from soundpi.core import make_app

ROOT = Path(__file__).resolve().parent.parent
MODE_SH = ROOT / "scripts" / "mode.sh"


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


def test_demo_modules_and_full_upgrade(client):
    c, loop = client

    async def go():
        info = (await (await c.get("/api/system")).json())["install"]
        assert info["full"] is False and info["tidal"] is False and info["switchable"] is True
        assert info["modules"] == ["voice", "streaming", "tidal", "bluetooth", "dj"]
        # einen Baustein dazuschalten, ohne die Betriebsart anzufassen
        r = await c.post("/api/system/mode", json={"tidal": True})
        assert r.status == 200
        d = await r.json()
        assert d["args"] == ["--tidal"]
        sysinfo = await (await c.get("/api/system")).json()
        assert sysinfo["install"]["tidal"] is True and sysinfo["install"]["profile"] == "home"
        assert sysinfo["mode_switch"]["running"] is True and sysinfo["mode_switch"]["log"]
        # abschalten
        d = await (await c.post("/api/system/mode", json={"voice": False})).json()
        assert d["args"] == ["--no-voice"]
        assert (await (await c.get("/api/system")).json())["install"]["voice"] is False
        # Vollpaket nachrüsten: alles an, Betriebsart bleibt
        d = await (await c.post("/api/system/mode", json={"full": True})).json()
        assert d["args"] == ["--full"]
        info = (await (await c.get("/api/system")).json())["install"]
        assert info["full"] is True and info["voice"] is True and info["profile"] == "home"
        # Betriebsart + Klangprozessor + Baustein in einem Aufruf
        d = await (await c.post("/api/system/mode", json={"profile": "car", "dsp": False, "bluetooth": False})).json()
        assert d["args"] == ["car", "--no-dsp", "--no-bluetooth"]
        info = (await (await c.get("/api/system")).json())["install"]
        assert info["profile"] == "car" and info["dsp"] is False and info["bluetooth"] is False
        # Fehler
        assert (await c.post("/api/system/mode", json={})).status == 400
        assert (await c.post("/api/system/mode", json={"profile": "boot"})).status == 400
        assert (await c.post("/api/system/mode", json={"multiroom": "alle"})).status == 400

    loop.run_until_complete(go())


def test_install_info_reads_conf_and_result(tmp_path, monkeypatch):
    conf = tmp_path / "install.conf"
    conf.write_text('REPO_DIR="/home/pi/soundpi"\nVOICE=0\nSTREAMING=1\nTIDAL=0\nBT=1\nPROFILE="case"\n'
                    'FULL=1\nDSP=1\nMULTIROOM="server"\n')
    monkeypatch.setattr(core, "INSTALL_CONF", str(conf))
    monkeypatch.setattr(core, "MODE_SCRIPT", str(MODE_SH))
    cfg = config.load("/nonexistent")
    cfg["general"]["data_dir"] = str(tmp_path)
    sp = core.Soundpi(cfg, demo=False)
    info = sp.install_info()
    assert info["profile"] == "case" and info["full"] is True and info["dsp"] is True
    assert info["multiroom"] == "server" and info["voice"] is False and info["tidal"] is False
    assert info["streaming"] is True and info["bluetooth"] is True and info["switchable"] is True
    assert info["result"] is None
    (tmp_path / "install.json").write_text(
        '{"finished": 1765000000.0, "ok": true, "reboot_needed": true, "update": true, "profile": "case", '
        '"full": true, "warnings": ["WM8960 noch nicht aktiv"]}')
    res = sp.install_info()["result"]
    assert res["reboot_needed"] is True and res["warnings"] == ["WM8960 noch nicht aktiv"]
    (tmp_path / "install.json").write_text("kaputt")
    assert sp.install_info()["result"] is None


def test_install_log_tail_strips_colors(tmp_path):
    log = tmp_path / "install.log"
    log.write_text("--- Soundpi-Installation 2026-12-01 ---\n\x1b[1m\x1b[36m==> alt\x1b[0m\n"
                   "--- Soundpi-Installation 2026-12-07 ---\n\n\x1b[1m\x1b[36m==> Pakete installieren\x1b[0m\n"
                   "    \x1b[32m✓\x1b[0m Pakete installiert\n    ! Hinweis\n")
    lines = core.Soundpi.install_log_tail(str(log))
    assert lines == ["==> Pakete installieren", "✓ Pakete installiert", "! Hinweis"]
    assert core.Soundpi.install_log_tail(str(log), lines=1) == ["! Hinweis"]
    assert core.Soundpi.install_log_tail(str(tmp_path / "fehlt")) == []


@pytest.fixture
def fake_system(tmp_path):
    """systemctl/systemd-run als Attrappen, install.conf und ein ausführbarer Ersatz-Installer."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "calls.txt"
    (bin_dir / "systemctl").write_text("#!/bin/sh\n[ \"$1\" = is-active ] && exit 3\nexit 0\n")
    (bin_dir / "systemd-run").write_text(f"#!/bin/sh\nprintf '%s\\n' \"$@\" >>'{calls}'\nexit 0\n")
    for f in ("systemctl", "systemd-run"):
        os.chmod(bin_dir / f, 0o755)
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "install.sh").write_text("#!/bin/sh\nexit 0\n")
    os.chmod(repo / "install.sh", 0o755)
    etc = tmp_path / "etc"
    etc.mkdir()
    (etc / "install.conf").write_text(f'REPO_DIR="{repo}"\nPROFILE="home"\n')
    script = tmp_path / "mode.sh"
    script.write_text(MODE_SH.read_text().replace("ETC=/etc/soundpi", f"ETC={etc}"))
    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}")
    return script, env, calls, repo


def run_mode(fake, *args):
    script, env, calls, _ = fake
    r = subprocess.run(["bash", str(script), *args], env=env, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr, calls.read_text().splitlines() if calls.exists() else []


def test_mode_sh_modules_without_profile(fake_system):
    code, out, calls = run_mode(fake_system, "--tidal", "--no-voice", "--multiroom", "server")
    assert code == 0, out
    assert "--update" in calls and "--profile" not in calls
    assert calls.index("--tidal") < calls.index("--no-voice") < calls.index("--multiroom")
    assert calls[calls.index("--multiroom") + 1] == "server"


def test_mode_sh_profile_and_full(fake_system):
    code, out, calls = run_mode(fake_system, "car", "--full", "--dsp")
    assert code == 0, out
    i = calls.index("--profile")
    assert calls[i + 1] == "car" and "--full" in calls and "--dsp" in calls
    assert calls[-1] == "--dsp" and calls[calls.index("--update") - 1].endswith("install.sh")


@pytest.mark.parametrize("args", [[], ["boot"], ["home", "--kaputt"], ["--multiroom", "alle"], ["--multiroom"]])
def test_mode_sh_rejects_bad_calls(fake_system, args):
    code, out, calls = run_mode(fake_system, *args)
    assert code == 2 and not calls, out


def test_mode_sh_shellcheck():
    if subprocess.run(["which", "shellcheck"], capture_output=True).returncode != 0:
        pytest.skip("shellcheck fehlt")
    r = subprocess.run(["shellcheck", str(MODE_SH)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


def test_installer_accepts_module_flags():
    text = (ROOT / "install.sh").read_text()
    for flag in ("--voice", "--no-voice", "--streaming", "--no-streaming", "--tidal", "--no-tidal",
                 "--bluetooth", "--no-bluetooth", "--full"):
        assert f"    {flag})" in text or f"|{flag})" in text or f"{flag}) " in text, flag
    # Im Update gewinnt die Kommandozeile über install.conf, Vollpaket neu = alle Bausteine an
    assert '[ -n "$VOICE_CLI" ] && VOICE="$VOICE_CLI"' in text
    assert 'FULL_NEW=0; [ "$FULL" = 1 ] && [ "$(saved FULL)" != 1 ] && FULL_NEW=1' in text
    assert '"$DATA/install.json"' in text
