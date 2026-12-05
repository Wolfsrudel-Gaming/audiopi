"""USB-Musik: soundpi/usb.py, scripts/usb-music.sh (Trockenlauf) und die udev-Regel."""

import asyncio
import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

import soundpi.usb as usb_mod
from soundpi import config
from soundpi.appkeys import SOUNDPI
from soundpi.usb import Usb, clean_label, usb_routes

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "usb-music.sh"
RULES = ROOT / "config" / "99-soundpi-usb.rules"

LABELS = [
    ("MUSIK", "MUSIK"),
    ("Meine Musik", "Meine_Musik"),
    ("_Müllers  Musik!!_", "Muellers_Musik"),
    ("ÄÖÜ äöü ß", "AeOeUe_aeoeue_ss"),
    ("../../etc", "etc"),
    ("..", ""),
    ("-rf", "rf"),
    ("a/b\\c:d", "a_b_c_d"),
    ("x" * 40, "x" * 32),
    ("x" * 31 + "-y", "x" * 31),
    ("1234-ABCD", "1234-ABCD"),
    ("日本語", ""),
    ("", ""),
]


@pytest.mark.parametrize("raw,clean", LABELS)
def test_clean_label(raw, clean):
    assert clean_label(raw) == clean
    assert clean_label(clean) == clean      # sauber bleibt sauber


# -- Skript im Trockenlauf ------------------------------------------------------------

def script(tmp_path, *args, **env):
    environ = {"PATH": os.environ["PATH"], "SOUNDPI_USB_DRYRUN": "1",
               "SOUNDPI_CONFIG": str(tmp_path / "config.toml"),
               "SOUNDPI_MUSIC_DIR": str(tmp_path / "music"),
               "SOUNDPI_USB_ROOT": str(tmp_path / "music" / "usb"),
               "SOUNDPI_USB_STATE": str(tmp_path / "state"),
               "SOUNDPI_URL": "http://127.0.0.1:1", **env}
    r = subprocess.run(["bash", str(SCRIPT), *args], env=environ, capture_output=True, text=True)
    cmds = [ln[2:] for ln in r.stdout.splitlines() if ln.startswith("+ ")]
    return r.returncode, cmds, r.stdout + r.stderr


STICK = {"ID_BUS": "usb", "ID_FS_USAGE": "filesystem", "ID_FS_TYPE": "vfat", "ID_FS_LABEL": "MUSIK",
         "ID_FS_UUID": "1234-ABCD"}


def test_script_add_and_remove(tmp_path):
    target = tmp_path / "music" / "usb" / "MUSIK"
    code, cmds, out = script(tmp_path, "add", "sda1", **STICK)
    assert code == 0, out
    assert cmds == [
        f"mkdir -p {target}",
        f"systemd-mount --collect --fsck=no --automount=no -o ro,nosuid,nodev,noexec,utf8 /dev/sda1 {target}",
        "mpc -q update usb/MUSIK",
        "curl -fs -m 5 -o /dev/null -H Content-Type: application/json --data "
        f'{{"action":"add","label":"MUSIK","path":"{target}"}} http://127.0.0.1:1/api/usb/event',
    ]
    assert not target.exists()                                  # Trockenlauf: nichts angelegt
    assert (tmp_path / "state" / "sda1").read_text() == f"{target}\n"

    code, cmds, out = script(tmp_path, "remove", "/dev/sda1")
    assert code == 0, out
    assert cmds[:2] == [f"systemd-umount {target}", f"rmdir {target}"]
    assert '"action":"remove","label":"MUSIK"' in cmds[2] and len(cmds) == 3
    assert not any("mpc" in c for c in cmds)                    # Datenbank bleibt für das nächste Mal
    assert not (tmp_path / "state" / "sda1").exists()

    # zweites "remove" (oder ein Gerät, das wir nie eingehängt haben): nichts tun
    code, cmds, out = script(tmp_path, "remove", "sda1")
    assert code == 0 and cmds == [] and "nichts zu tun" in out


def test_script_filesystems_and_labels(tmp_path):
    mount = lambda cmds: next(c for c in cmds if c.startswith("systemd-mount"))  # noqa: E731
    code, cmds, _ = script(tmp_path, "add", "sdb2", **{**STICK, "ID_FS_TYPE": "ext4", "ID_FS_LABEL": ""})
    assert "-o ro,nosuid,nodev,noexec,noload /dev/sdb2" in mount(cmds)
    assert mount(cmds).endswith("/usb/1234-ABCD")               # ohne Namen: UUID
    code, cmds, _ = script(tmp_path, "add", "sdb1", **{**STICK, "ID_FS_TYPE": "ntfs"})
    assert "-t ntfs3 -o ro,nosuid,nodev,noexec /dev/sdb1" in mount(cmds)
    code, cmds, _ = script(tmp_path, "add", "sdb1", **{**STICK, "ID_FS_TYPE": "exfat"})
    assert "-o ro,nosuid,nodev,noexec /dev/sdb1" in mount(cmds)
    code, cmds, _ = script(tmp_path, "add", "sdc1", **{**STICK, "ID_FS_LABEL": "", "ID_FS_UUID": ""})
    assert mount(cmds).endswith("/usb/sdc1")                    # weder Name noch UUID: Gerätename
    # Jede Einhängung ist nur lesend
    for fs in ("vfat", "exfat", "ntfs", "ext2", "ext3", "ext4"):
        code, cmds, _ = script(tmp_path, "add", "sdd1", **{**STICK, "ID_FS_TYPE": fs})
        assert code == 0 and "-o ro,nosuid,nodev,noexec" in mount(cmds), fs


@pytest.mark.parametrize("raw,clean", [(r, c) for r, c in LABELS if c])
def test_script_label_matches_python(tmp_path, raw, clean):
    """Shell und Python säubern den Namen gleich (sonst lehnt der Core die Meldung ab)."""
    code, cmds, out = script(tmp_path, "add", "sda1", **{**STICK, "ID_FS_LABEL": raw})
    assert code == 0, out
    assert cmds[0] == f"mkdir -p {tmp_path / 'music' / 'usb' / clean}"


def test_script_refuses(tmp_path):
    # kein USB-Gerät (SD-Karte, SATA), kein Dateisystem, unbekanntes Dateisystem -> nichts tun
    for props in ({**STICK, "ID_BUS": "ata"}, {**STICK, "ID_BUS": ""},
                  {**STICK, "ID_FS_USAGE": "other", "ID_FS_TYPE": "swap"},
                  {**STICK, "ID_FS_USAGE": "crypto", "ID_FS_TYPE": "crypto_LUKS"},
                  {**STICK, "ID_FS_USAGE": "raid"}, {**STICK, "ID_FS_TYPE": "zfs_member"},
                  {**STICK, "ID_FS_TYPE": ""}):
        code, cmds, out = script(tmp_path, "add", "sda1", **props)
        assert code == 0 and cmds == [], (props, out)
    for dev in ("mmcblk0p2", "sda1"):                           # ohne Eigenschaften: nichts tun
        code, cmds, out = script(tmp_path, "add", dev)
        assert code == 0 and cmds == [], out
    # falscher Aufruf
    for args in ((), ("add",), ("add", "sda1", "x"), ("mount", "sda1"), ("add", "sda1;reboot"),
                 ("add", "../sda1"), ("add", "sd a1"), ("remove", "$(reboot)")):
        code, cmds, out = script(tmp_path, *args, **STICK)
        assert code == 2 and cmds == [], args
    assert not (tmp_path / "state").exists()

    # Manipulierter Merkzettel: nur Ordner direkt unter mount_root werden entfernt
    (tmp_path / "state").mkdir()
    for evil in ("/etc", f"{tmp_path}/music/usb/../../x", f"{tmp_path}/music/usb/a/b",
                 f"{tmp_path}/music/usb/..", f"{tmp_path}/music/usb/", ""):
        (tmp_path / "state" / "sda1").write_text(evil + "\n")
        code, cmds, out = script(tmp_path, "remove", "sda1")
        assert code == 0 and cmds == [], evil


def test_script_reads_mount_root_from_config(tmp_path):
    (tmp_path / "config.toml").write_text(
        '[general]\nmount_root = "/falsch"\n\n  [usb]   # Stick\n'
        f'mount_root = "{tmp_path}/anders/usb/"   # Kommentar\n\n[network]\nmount_root = "/auch/falsch"\n')
    code, cmds, out = script(tmp_path, "add", "sda1", SOUNDPI_USB_ROOT="", **STICK)
    assert cmds[0] == f"mkdir -p {tmp_path}/anders/usb/MUSIK", out
    assert not any(c.startswith("mpc") for c in cmds) and "nicht im Musikordner" in out
    # Datei fehlt oder Unsinn -> Standardwert
    for text in (None, '[usb]\nmount_root = "relativ/pfad"\n', '[usb]\nmount_root = "/a/../b"\n'):
        if text is None:
            (tmp_path / "config.toml").unlink()
        else:
            (tmp_path / "config.toml").write_text(text)
        code, cmds, out = script(tmp_path, "add", "sda1", SOUNDPI_USB_ROOT="",
                                 SOUNDPI_MUSIC_DIR="/srv/soundpi/music", **STICK)
        assert cmds[0] == "mkdir -p /srv/soundpi/music/usb/MUSIK", out
        assert "mpc -q update usb/MUSIK" in cmds


@pytest.mark.skipif(not shutil.which("shellcheck"), reason="shellcheck fehlt")
def test_script_shellcheck():
    r = subprocess.run(["shellcheck", str(SCRIPT)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


def test_udev_rule():
    text = RULES.read_text()
    rules = [ln for ln in text.replace("\\\n", " ").splitlines() if ln.strip() and not ln.startswith("#")]
    assert len(rules) == 2
    add, remove = rules
    for rule in rules:
        assert 'SUBSYSTEM=="block"' in rule and 'ENV{ID_BUS}=="usb"' in rule
        assert "/opt/soundpi/scripts/usb-music.sh" in rule and rule.rstrip().endswith('%k"')
    assert 'ACTION=="add"' in add and 'ENV{ID_FS_USAGE}=="filesystem"' in add and " add %k" in add
    assert 'ACTION=="remove"' in remove and " remove %k" in remove


# -- Core-Seite ---------------------------------------------------------------------------

class FakeMpd:
    def __init__(self):
        self._song_uri = ""
        self.status = "stop"
        self.stopped = 0

    async def stop(self):
        self.stopped += 1
        self.status = "stop"


@pytest.fixture
def env(tmp_path, monkeypatch):
    cfg = config.defaults("car")
    cfg["general"]["data_dir"] = str(tmp_path)
    root = tmp_path / "music" / "usb"
    cfg["usb"]["mount_root"] = str(root)
    (root / "ALT").mkdir(parents=True)          # steckte schon beim Start
    (root / "LEER").mkdir()                     # Ordner ohne Stick (Rest von früher)
    (root / "datei.txt").write_text("x")
    monkeypatch.setattr(usb_mod, "is_mount", lambda p: Path(p).name == "ALT")

    changes = []
    mpd = FakeMpd()
    sp = SimpleNamespace(cfg=cfg, demo=False, changed=lambda: changes.append(1),
                         player=SimpleNamespace(sources={"mpd": mpd}))
    sp.usb = Usb(sp)

    @web.middleware
    async def fake_remote(request, handler):    # Absender für den Test vorgeben
        if "X-Test-Remote" in request.headers:
            request = request.clone(remote=request.headers["X-Test-Remote"])
        return await handler(request)

    app = web.Application(middlewares=[fake_remote])
    app[SOUNDPI] = sp
    app.add_routes(usb_routes)
    loop = asyncio.new_event_loop()
    c = TestClient(TestServer(app), loop=loop)
    loop.run_until_complete(c.start_server())
    yield c, loop, sp, changes, mpd, root
    loop.run_until_complete(c.close())
    loop.close()


def test_usb_events(env):
    c, loop, sp, changes, mpd, root = env

    async def go():
        await sp.usb.start()
        assert sp.usb.snapshot() == [{"label": "ALT", "path": str(root / "ALT")}]
        assert changes

        post = lambda d, **kw: c.post("/api/usb/event", json=d, **kw)  # noqa: E731
        n = len(changes)
        r = await post({"action": "add", "label": "MUSIK", "path": str(root / "MUSIK")})
        assert r.status == 200
        data = await r.json()
        assert data["ok"] and data["label"] == "MUSIK" and len(data["usb"]) == 2
        assert sp.usb.snapshot() == [{"label": "ALT", "path": str(root / "ALT")},
                                     {"label": "MUSIK", "path": str(root / "MUSIK")}]
        assert len(changes) == n + 1
        await post({"action": "add", "label": "MUSIK", "path": str(root / "MUSIK")})   # doppelt: egal
        assert len(sp.usb.snapshot()) == 2

        # Unbrauchbare Meldungen
        for bad in ({"action": "add", "label": "../etc", "path": "/etc"},
                    {"action": "add", "label": "MUSIK", "path": "/etc/MUSIK"},
                    {"action": "add", "label": "MUSIK", "path": str(root / "x" / "MUSIK")},
                    {"action": "add", "label": "", "path": str(root)},
                    {"action": "add", "label": "Meine Musik", "path": str(root / "Meine Musik")},
                    {"action": "add", "label": 5}, {"action": "format", "label": "MUSIK"},
                    {"label": "MUSIK"}, ["add"]):
            r = await post(bad)
            assert r.status == 400 and (await r.json())["ok"] is False, bad
        r = await c.post("/api/usb/event", data="kein json")
        assert r.status == 400
        assert len(sp.usb.snapshot()) == 2

        # Nur vom Gerät selbst
        r = await post({"action": "remove", "label": "MUSIK"}, headers={"X-Test-Remote": "192.168.1.50"})
        assert r.status == 403 and len(sp.usb.snapshot()) == 2
        r = await post({"action": "add", "label": "V6", "path": str(root / "V6")},
                       headers={"X-Test-Remote": "::1"})
        assert r.status == 200

        # Abziehen: läuft gerade ein Titel von einem ANDEREN Ort, spielt er weiter
        mpd._song_uri, mpd.status = "Alben/Lied.flac", "play"
        r = await post({"action": "remove", "label": "V6", "path": str(root / "V6")})
        assert r.status == 200 and mpd.stopped == 0
        mpd._song_uri = "usb/MUSIK2/Lied.mp3"            # ähnlicher Name, anderer Stick
        await post({"action": "remove", "label": "ALT"})
        assert mpd.stopped == 0
        # ... läuft ein Titel vom abgezogenen Stick, wird angehalten
        mpd._song_uri = "usb/MUSIK/Album/Lied.mp3"
        r = await post({"action": "remove", "label": "MUSIK", "path": str(root / "MUSIK")})
        assert (await r.json())["usb"] == [] and mpd.stopped == 1
        await post({"action": "remove", "label": "MUSIK"})   # schon weg: kein Fehler
        assert sp.usb.snapshot() == [] and mpd.stopped == 1

    loop.run_until_complete(go())


def test_usb_without_mount_root(tmp_path):
    cfg = config.defaults("home")
    cfg["usb"]["mount_root"] = str(tmp_path / "gibt" / "es" / "nicht")
    sp = SimpleNamespace(cfg=cfg, demo=False, changed=lambda: None)
    usb = Usb(sp)
    asyncio.run(usb.start())
    assert usb.snapshot() == []
    # ohne Player (Stand-in) darf das Abmelden nicht scheitern
    assert asyncio.run(usb.handle_event("remove", "MUSIK")) == {
        "label": "MUSIK", "path": str(tmp_path / "gibt" / "es" / "nicht" / "MUSIK")}
