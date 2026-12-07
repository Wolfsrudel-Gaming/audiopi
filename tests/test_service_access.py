"""Service-Zugriff am Display (scripts/service.sh, /api/system/service), Soundkarten-Erkennung im Installer,
ALSA-Vorlagen mit Aufnahmequelle und Software-Master."""

import asyncio
import os
import re
import subprocess
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

from soundpi import config
from soundpi.btout import sink_conf_text
from soundpi.core import make_app

ROOT = Path(__file__).resolve().parent.parent
SERVICE_SH = ROOT / "scripts" / "service.sh"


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


def test_service_api_demo(client):
    c, loop = client

    async def go():
        st = await (await c.get("/api/system/service")).json()
        assert st["available"] is True and st["ssh"] == "off" and st["kiosk"] is True
        r = await c.post("/api/system/service", json={"action": "ssh-on"})
        d = await r.json()
        assert r.status == 200 and d["ok"] and d["service"]["ssh"] == "on"
        d = await (await c.post("/api/system/service", json={"action": "desktop"})).json()
        assert d["service"]["kiosk"] is False
        d = await (await c.post("/api/system/service", json={"action": "kiosk"})).json()
        assert d["service"]["kiosk"] is True
        assert (await c.post("/api/system/service", json={"action": "rm -rf"})).status == 400

    loop.run_until_complete(go())


def test_default_config_reachable_and_capture_key():
    cfg = config.load("/nonexistent")
    assert cfg["general"]["http_host"] == "0.0.0.0"
    assert cfg["audio"]["capture_card"] == ""
    shipped = config.load(str(ROOT / "config" / "soundpi.toml"))
    assert shipped["general"]["http_host"] == "0.0.0.0"


def test_sink_conf_text_capture_variants():
    t = sink_conf_text("Headphones", False, "none")
    assert 'card "Headphones"' in t and "pcm.soundpi_capture {\n    type null" in t
    t = sink_conf_text("wm8960soundcard", True, "")
    assert 'card "Loopback"' in t and "subdevice 2" in t and 'pcm.soundpi_capture {\n    type hw\n    card "wm8960soundcard"' in t
    t = sink_conf_text("DAC", False, "USBMic")
    assert 'card "DAC"' in t and 'card "USBMic"' in t


@pytest.mark.parametrize("name", ["asound.conf", "asound-multiroom.conf", "asound-dsp.conf", "asound-multiroom-dsp.conf"])
def test_asound_templates_use_capture_include(name):
    body = (ROOT / "config" / name).read_text()
    assert 'pcm "soundpi_capture"' in body and 'hw:wm8960soundcard' not in body
    assert "</etc/soundpi/asound-sink.conf>" in body
    if "dsp" not in name:
        assert '"Soundpi Master"' in body
        assert 'slave.pcm "soundpi_master_vol"' in body.split("pcm.voice {")[1].split("}")[0]


def test_shipped_sink_conf_has_both_pcms():
    body = (ROOT / "config" / "asound-sink.conf").read_text()
    assert "pcm.soundpi_sink {" in body and "pcm.soundpi_capture {" in body


@pytest.fixture
def fake_service(tmp_path):
    """service.sh mit Attrappen für runuser/pgrep/pkill/raspi-config/systemctl und eigener install.conf."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "calls.txt"
    for name, code in {
        "runuser": f"printf 'runuser %s\\n' \"$*\" >>'{calls}'\n",
        "pgrep": "exit ${FAKE_KIOSK_RC:-1}\n",
        "pkill": f"echo pkill >>'{calls}'\n",
        "raspi-config": f"printf 'raspi-config %s\\n' \"$*\" >>'{calls}'\n",
        "systemctl": "[ \"$1\" = is-enabled ] && exit ${FAKE_SSH_RC:-1}; [ \"$1\" = is-active ] && exit ${FAKE_SSH_RC:-1}; exit 0\n",
        "lxterminal": "exit 0\n",
        "setsid": f"printf 'setsid %s\\n' \"$*\" >>'{calls}'\n",
    }.items():
        (bin_dir / name).write_text("#!/bin/sh\n" + code)
        os.chmod(bin_dir / name, 0o755)
    etc = tmp_path / "etc"
    etc.mkdir()
    user = os.environ.get("USER") or subprocess.run(["id", "-un"], capture_output=True, text=True).stdout.strip()
    (etc / "install.conf").write_text(f'TARGET_USER="{user}"\n')
    runtime = tmp_path / "run"
    runtime.mkdir()
    (runtime / "wayland-0").write_text("")
    script = tmp_path / "service.sh"
    text = SERVICE_SH.read_text().replace("ETC=/etc/soundpi", f"ETC={etc}")
    text = text.replace('RUNTIME="/run/user/$USER_UID"', f'RUNTIME="{runtime}"')
    text = text.replace("KIOSK=/opt/soundpi/scripts/kiosk.sh", f"KIOSK={bin_dir}/lxterminal")
    script.write_text(text)
    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}")
    return script, env, calls


def run_svc(fake, *args, **extra):
    script, env, calls = fake
    r = subprocess.run(["bash", str(script), *args], env={**env, **extra}, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr, calls.read_text() if calls.exists() else ""


def test_service_sh_status_and_ssh(fake_service):
    code, out, _ = run_svc(fake_service, "status")
    assert code == 0, out
    assert "ssh=off" in out and "kiosk=0" in out and "session=1" in out and "terminal=lxterminal" in out
    code, out, _ = run_svc(fake_service, "status", FAKE_SSH_RC="0", FAKE_KIOSK_RC="0")
    assert "ssh=on" in out and "kiosk=1" in out
    code, out, calls = run_svc(fake_service, "ssh", "on")
    assert code == 0 and "raspi-config nonint do_ssh 0" in calls and "SSH eingeschaltet" in out
    code, out, calls = run_svc(fake_service, "ssh", "off")
    assert "raspi-config nonint do_ssh 1" in calls


def test_service_sh_terminal_desktop_kiosk(fake_service):
    code, out, calls = run_svc(fake_service, "terminal")
    assert code == 0, out
    assert re.search(r"runuser -u \S+ -- env .*WAYLAND_DISPLAY=wayland-0 setsid -f lxterminal", calls)
    code, out, calls = run_svc(fake_service, "desktop", FAKE_KIOSK_RC="0")
    assert code == 0 and "pkill" in calls
    code, out, calls = run_svc(fake_service, "kiosk", FAKE_KIOSK_RC="0")
    assert code == 0 and "läuft schon" in out
    code, out, calls = run_svc(fake_service, "kiosk")
    assert code == 0 and "setsid -f" in calls and "wird gestartet" in out


@pytest.mark.parametrize("args", [[], ["format"], ["ssh"], ["ssh", "maybe"]])
def test_service_sh_rejects(fake_service, args):
    code, out, _ = run_svc(fake_service, *args)
    assert code == 2, out


def test_service_sh_shellcheck():
    if subprocess.run(["which", "shellcheck"], capture_output=True).returncode != 0:
        pytest.skip("shellcheck fehlt")
    r = subprocess.run(["shellcheck", str(SERVICE_SH)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


def test_installer_card_detection_function(tmp_path):
    """detect_card aus install.sh gegen nachgestellte aplay-Ausgaben."""
    text = (ROOT / "install.sh").read_text()
    m = re.search(r"(alsa_cards\(\) \{.*?\ndetect_card\(\) \{.*?\n\})", text, re.S)
    assert m, "detect_card nicht gefunden"
    funcs = m.group(1)
    cases = [
        ("card 0: vc4hdmi0 [vc4-hdmi-0], device 0: MAI PCM i2s-hifi-0 [MAI PCM i2s-hifi-0]\n"
        "card 1: wm8960soundcard [wm8960-soundcard], device 0: bcm2835-i2s-wm8960-hifi wm8960-hifi-0 []\n", ("", "wm8960soundcard")),
        ("card 0: vc4hdmi0 [vc4-hdmi-0], device 0: MAI PCM\ncard 1: Headphones [bcm2835 Headphones], device 0: bcm2835 Headphones\n"
        "card 5: Loopback [Loopback], device 0: Loopback PCM\n", ("", "Headphones")),
        ("card 1: Headphones [bcm2835 Headphones], device 0: x\ncard 2: Device [USB Audio Device], device 0: USB Audio\n", ("", "Device")),
        ("card 1: Headphones [bcm2835 Headphones], device 0: x\ncard 2: Device [USB Audio Device], device 0: USB Audio\n", ("Headphones", "Headphones")),
        ("card 5: Loopback [Loopback], device 0: Loopback PCM\n", ("", "")),
        ("card 0: vc4hdmi0 [vc4-hdmi-0], device 0: MAI PCM\n", ("", "vc4hdmi0")),
    ]
    for aplay_out, (want, expected) in cases:
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir(exist_ok=True)
        (bin_dir / "aplay").write_text("#!/bin/sh\ncat <<'EOF'\n" + aplay_out + "EOF\n")
        os.chmod(bin_dir / "aplay", 0o755)
        r = subprocess.run(["bash", "-c", funcs + f'\ndetect_card "{want}"'],
                           env=dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}"), capture_output=True, text=True)
        assert r.stdout.strip() == expected, (aplay_out, r.stdout, r.stderr)
