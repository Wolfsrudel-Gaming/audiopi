"""DJ-Modus: scripts/dj.sh (Controller erkennen, Mixxx-Einstellungen, Start/Stop), /api/dj, Installer-Schalter."""
import asyncio
import os
import subprocess
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

from soundpi import config
from soundpi.appkeys import SOUNDPI
from soundpi.core import make_app

ROOT = Path(__file__).resolve().parent.parent
DJ_SH = ROOT / "scripts" / "dj.sh"


@pytest.fixture
def fake_dj(tmp_path):
    """dj.sh mit Attrappen: USB-Gerät Numark, ALSA-Karte, Sequencer-Client, mixxx-Programm, runuser/setsid."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "calls.txt"
    for name, code in {
        "runuser": f"printf 'runuser %s\\n' \"$*\" >>'{calls}'\n",
        "setsid": f"printf 'setsid %s\\n' \"$*\" >>'{calls}'\n",
        "pgrep": "exit ${FAKE_MIXXX_RC:-1}\n",
        "pkill": f"echo pkill >>'{calls}'\n",
        "mixxx": "[ \"$1\" = --version ] && echo 'Mixxx 2.5.0 (git ...)'\nexit 0\n",
    }.items():
        (bin_dir / name).write_text("#!/bin/sh\n" + code)
        os.chmod(bin_dir / name, 0o755)
    usb = tmp_path / "usb" / "1-1.3"
    usb.mkdir(parents=True)
    (usb / "idVendor").write_text("15e4\n")
    (usb / "product").write_text("Mixtrack Platinum FX\n")
    (usb / "manufacturer").write_text("Numark\n")
    (tmp_path / "cards").write_text(" 0 [wm8960soundcard]: wm8960-soundcard - wm8960-soundcard\n"
                                    " 2 [PlatinumFX     ]: USB-Audio - Mixtrack Platinum FX\n"
                                    "                      Numark Mixtrack Platinum FX at usb-0000:01:00.0-1.3, high speed\n")
    (tmp_path / "seq").write_text('Client info\n  cur  clients : 3\nClient   0 : "System" [Kernel]\n  Port   0 : "Timer" (Rwe-)\n'
                                  'Client  20 : "Mixtrack Platinum FX" [Kernel]\n  Port   0 : "Mixtrack Platinum FX MIDI 1" (RWeX)\n')
    res = tmp_path / "res"
    res.mkdir()
    (res / "Numark Mixtrack Platinum FX.midi.xml").write_text("<MixxxControllerPreset/>")
    etc = tmp_path / "etc"
    etc.mkdir()
    user = os.environ.get("USER") or subprocess.run(["id", "-un"], capture_output=True, text=True).stdout.strip()
    (etc / "install.conf").write_text(f'TARGET_USER="{user}"\n')
    runtime = tmp_path / "run"
    runtime.mkdir()
    (runtime / "wayland-0").write_text("")
    script = tmp_path / "dj.sh"
    script.write_text(DJ_SH.read_text().replace("ETC=/etc/soundpi", f"ETC={etc}"))
    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", SOUNDPI_USB_SYS=str(tmp_path / "usb"),
               SOUNDPI_ASOUND_CARDS=str(tmp_path / "cards"), SOUNDPI_SEQ_CLIENTS=str(tmp_path / "seq"),
               SOUNDPI_MIXXX_RES=str(res), SOUNDPI_RUNTIME_DIR=str(runtime), SOUNDPI_MIXXX_DIR=str(tmp_path / "mixxx"),
               SOUNDPI_MUSIC_DIR="/srv/soundpi/music")
    return script, env, calls, tmp_path


def run_dj(fake, *args, **extra):
    script, env, calls, _ = fake
    r = subprocess.run(["bash", str(script), *args], env={**env, **extra}, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr, calls.read_text() if calls.exists() else ""


def test_dj_sh_status_detects_controller(fake_dj):
    code, out, _ = run_dj(fake_dj, "status")
    assert code == 0, out
    kv = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    assert kv["installed"] == "1" and kv["version"] == "2.5.0" and kv["running"] == "0" and kv["session"] == "1"
    assert kv["controller"] == "Mixtrack Platinum FX" and kv["card"] == "PlatinumFX"
    assert kv["midi"] == "Mixtrack Platinum FX: Mixtrack Platinum FX MIDI 1"
    assert kv["mapping"] == "Numark Mixtrack Platinum FX.midi.xml" and kv["configured"] == "0"
    code, out, _ = run_dj(fake_dj, "status", FAKE_MIXXX_RC="0")
    assert "running=1" in out


def test_dj_sh_setup_writes_mixxx_config_once(fake_dj):
    script, env, calls, tmp = fake_dj
    code, out, _ = run_dj(fake_dj, "setup")
    assert code == 0, out
    cfg = (tmp / "mixxx" / "mixxx.cfg").read_text()
    assert "[Playlist]\nDirectory /srv/soundpi/music" in cfg
    assert "[Controller]\nMixtrack_Platinum_FX:_Mixtrack_Platinum_FX_MIDI_1 1" in cfg
    assert "[ControllerPreset]\nMixtrack_Platinum_FX:_Mixtrack_Platinum_FX_MIDI_1 Numark Mixtrack Platinum FX.midi.xml" in cfg
    assert "KeyNotation Lancelot" in cfg
    snd = (tmp / "mixxx" / "soundconfig.xml").read_text()
    assert 'api="ALSA"' in snd and 'name="hw:PlatinumFX,0"' in snd and 'type="1"' in snd
    # Zweiter Lauf: nichts doppelt, eigene Änderungen bleiben
    (tmp / "mixxx" / "soundconfig.xml").write_text("<SoundManagerConfig api=\"ALSA\"/>")
    run_dj(fake_dj, "setup")
    assert (tmp / "mixxx" / "mixxx.cfg").read_text().count("Directory /srv/soundpi/music") == 1
    assert (tmp / "mixxx" / "soundconfig.xml").read_text() == "<SoundManagerConfig api=\"ALSA\"/>"
    assert "broadcast=0" in run_dj(fake_dj, "status")[1]
    # Übertragungsprofil nur mit Zugangsdaten auf stdin (nie als Argument)
    r = subprocess.run(["bash", str(script), "setup"], env=env, capture_output=True, text=True, input="broadcast 8097 abcd1234\n")
    assert r.returncode == 0 and "Übertragung :8097" in r.stdout
    prof = (tmp / "mixxx" / "broadcast_profiles" / "Soundpi.bcp.xml").read_text()
    assert "<Servertype>Icecast2</Servertype>" in prof and "<Port>8097</Port>" in prof and "<Password>abcd1234</Password>" in prof
    assert "<Mountpoint>/dj/stream</Mountpoint>" in prof and "<Format>OGG</Format>" in prof
    assert "<MetadataFormat>$artist - $title</MetadataFormat>" in prof and "<OggDynamicUpdate>1</OggDynamicUpdate>" in prof
    assert "broadcast=1" in run_dj(fake_dj, "status")[1]


def test_dj_sh_setup_without_controller_uses_soundpi_output(fake_dj):
    script, env, calls, tmp = fake_dj
    code, out, _ = run_dj(fake_dj, "status", SOUNDPI_USB_SYS=str(tmp / "nope"))
    assert "controller=-" in out and "card=-" in out and "mapping=-" in out
    run_dj(fake_dj, "setup", SOUNDPI_USB_SYS=str(tmp / "nope"))
    snd = (tmp / "mixxx" / "soundconfig.xml").read_text()
    assert 'name="music"' in snd and 'type="1"' not in snd
    assert "[Controller]" not in (tmp / "mixxx" / "mixxx.cfg").read_text()


def test_dj_sh_start_stop(fake_dj):
    code, out, calls = run_dj(fake_dj, "start")
    assert code == 0, out
    assert "setsid -f mixxx -f" in calls and "Vollbild" in out
    code, out, _ = run_dj(fake_dj, "start", FAKE_MIXXX_RC="0")
    assert "läuft schon" in out
    code, out, calls = run_dj(fake_dj, "stop", FAKE_MIXXX_RC="0")
    assert code == 0 and "pkill" in calls and "beendet" in out
    code, out, _ = run_dj(fake_dj, "stop")
    assert "läuft nicht" in out


def test_dj_sh_rejects_without_mixxx_or_session(fake_dj):
    script, env, calls, tmp = fake_dj
    os.remove(tmp / "bin" / "mixxx")
    code, out, _ = run_dj(fake_dj, "start")
    assert code == 1 and "nicht installiert" in out
    code, out, _ = run_dj(fake_dj, "bogus")
    assert code == 2


def test_dj_sh_shellcheck():
    import shutil
    if not shutil.which("shellcheck"):
        pytest.skip("shellcheck fehlt")
    r = subprocess.run(["shellcheck", str(DJ_SH)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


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


def test_dj_api_demo(client):
    c, loop = client

    async def go():
        d = await (await c.get("/api/dj")).json()
        assert d["available"] is True and d["installed"] is True and d["running"] is False
        assert d["controller"] and d["mapping"] and d["card"]
        r = await (await c.post("/api/dj", json={"action": "start"})).json()
        assert r["ok"] is True and r["dj"]["running"] is True
        st = await (await c.get("/api/state")).json()
        assert st["dj"]["running"] is True
        r = await (await c.post("/api/dj", json={"action": "stop"})).json()
        assert r["dj"]["running"] is False
        r = await c.post("/api/dj", json={"action": "bogus"})
        assert r.status == 400
        info = (await (await c.get("/api/system")).json())["install"]
        assert "dj" in info["modules"] and info["dj"] is False
        r = await (await c.post("/api/system/mode", json={"dj": True})).json()
        assert r["ok"] is True and "--dj" in r["args"]
        info = (await (await c.get("/api/system")).json())["install"]
        assert info["dj"] is True

    loop.run_until_complete(go())


def test_dj_status_parses_script_output(tmp_path, monkeypatch):
    """Echter Pfad: /api/dj ruft sudo dj.sh status auf und liest key=value."""
    from soundpi import dj as djmod
    b = tmp_path / "bin"
    b.mkdir()
    (b / "sudo").write_text("#!/bin/sh\ncat <<'EOT'\ninstalled=1\nversion=2.5.0\nrunning=0\nsession=1\n"
                            "controller=Mixtrack Platinum FX\ncard=PlatinumFX\nmidi=Mixtrack Platinum FX: Mixtrack Platinum FX MIDI 1\n"
                            "mapping=Numark Mixtrack Platinum FX.midi.xml\nmusic=/srv/soundpi/music\nuser=pi\nconfigured=1\nEOT\n")
    os.chmod(b / "sudo", 0o755)
    monkeypatch.setenv("PATH", f"{b}:{os.environ['PATH']}")
    script = tmp_path / "dj.sh"
    script.write_text("#!/bin/sh\n")
    os.chmod(script, 0o755)
    monkeypatch.setattr(djmod, "DJ_SCRIPT", str(script))
    cfg = config.load("/nonexistent")
    cfg["general"]["data_dir"] = str(tmp_path)
    app = make_app(cfg, demo=False)
    sp = app[SOUNDPI]
    st = asyncio.new_event_loop().run_until_complete(sp.dj.status())
    assert st["available"] and st["installed"] and st["controller"] == "Mixtrack Platinum FX"
    assert st["card"] == "PlatinumFX" and st["configured"] is True and st["version"] == "2.5.0"


def test_installer_mode_sudoers_know_dj():
    inst = (ROOT / "install.sh").read_text()
    assert "    --dj) DJ=1; DJ_CLI=1 ;;" in inst and "--no-dj) DJ=0; DJ_CLI=0 ;;" in inst
    assert '[ -n "$DJ_CLI" ] && DJ="$DJ_CLI"' in inst and "DJ=$DJ" in inst
    assert "mixxx" in inst
    mode = (ROOT / "scripts" / "mode.sh").read_text()
    assert "--dj|--no-dj" in mode
    sudo = (ROOT / "systemd" / "soundpi.sudoers").read_text()
    assert "/opt/soundpi/scripts/dj.sh" in sudo
    assert "[dj]" in (ROOT / "config" / "soundpi.toml").read_text() or "dj" in config.DEFAULTS
