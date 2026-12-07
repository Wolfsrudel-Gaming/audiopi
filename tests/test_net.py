"""Netz/WLAN: soundpi/net.py und scripts/wifi.sh gegen ein nachgebautes nmcli.

Das Ersatz-nmcli ist ein Shell-Skript, das feste "terse"-Ausgaben liefert (inkl. eines WLANs
mit Doppelpunkt, Umlaut und Leerzeichen im Namen) und jeden Aufruf mitschreibt. Der echte
Root-Helfer scripts/wifi.sh läuft dagegen – ohne sudo.
"""

import asyncio
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from soundpi import config
from soundpi.appkeys import SOUNDPI
from soundpi import net as netmod
from soundpi.net import (Network, check_password, check_ssid, count_leases, default_hotspot_password,
                         is_metered, net_routes, split_terse, translate_error, wifi_qr_text)

ROOT = Path(__file__).resolve().parent.parent
WIFI_SH = ROOT / "scripts" / "wifi.sh"

TRICKY = "Café: Müller Netz"          # Doppelpunkt, Umlaut, Leerzeichen
U_HOME = "11111111-1111-4111-8111-111111111111"
U_PHONE = "22222222-2222-4222-8222-222222222222"
U_ETH = "33333333-3333-4333-8333-333333333333"
U_NEW = "44444444-4444-4444-8444-444444444444"
U_HS = "66666666-6666-4666-8666-666666666666"

FAKE_NMCLI = r"""#!/bin/bash
# Ersatz für nmcli: feste Antworten aus Dateien neben dem Skript
D="$(dirname "$0")/nm"
printf '%s\n' "$*" >> "$D/calls"
last="${!#}"
case "$*" in
  "-t -f CONNECTIVITY general status"|"networking connectivity check")
    cat "$D/connectivity" ;;
  "-t -f DEVICE,TYPE,STATE,CONNECTION device status")
    [ -f "$D/down" ] && { echo "Error: NetworkManager is not running." >&2; exit 8; }
    if [ -f "$D/hotspot_active" ]; then
      sed 's/^wlan0:wifi:[^:]*:.*/wlan0:wifi:connected:soundpi-hotspot/' "$D/devices"
    else cat "$D/devices"; fi ;;
  "-t -f DEVICE,TYPE device status")
    cut -d: -f1,2 "$D/devices" ;;
  "-t -f NAME,DEVICE,TYPE connection show --active")
    [ -f "$D/hotspot_active" ] && echo "soundpi-hotspot:wlan0:802-11-wireless"
    awk -F: '$3 ~ /^connected/ && $4 != "" {print $4":"$1":"$2}' "$D/devices" ;;
  "-t -f NAME connection show")
    cut -d: -f4- "$D/connections" ;;
  "-g GENERAL.METERED device show "*)
    cat "$D/metered" ;;
  "-t -f ACTIVE,SIGNAL,SECURITY,SSID device wifi list"*)
    cat "$D/wifi" ;;
  "-t -f UUID,TYPE,DEVICE,NAME connection show")
    cat "$D/connections" ;;
  "-g connection.metered connection show uuid "*)
    cat "$D/profile/$last.metered" ;;
  "-g 802-11-wireless.ssid connection show uuid "*)
    cat "$D/profile/$last.ssid" ;;
  *"device wifi connect "*)
    # Argumente hinter "connect": <ssid> [password <pw>] [hidden yes]
    pw=""; ssid=""; hidden=no
    while [ $# -gt 0 ] && [ "$1" != connect ]; do shift; done; shift
    ssid="$1"; shift
    while [ $# -gt 0 ]; do
      case "$1" in password) pw="$2"; shift 2 ;; hidden) hidden="$2"; shift 2 ;; *) echo "Error: unerwartet: $1" >&2; exit 2 ;; esac
    done
    [ -t 0 ] || { IFS= read -r -t 1 stdin_line || true; [ -z "$stdin_line" ] || { echo "Error: Standardeingabe nicht leer" >&2; exit 2; }; }
    printf 'connect|%s|%s%s\n' "$ssid" "$pw" "$([ "$hidden" = yes ] && echo '|hidden')" >> "$D/log"
    last="$ssid"
    if [ ! -f "$D/known/$last" ]; then
      echo "Error: No network with SSID '$last' found." >&2; exit 10
    fi
    # wie das echte nmcli: Profil wird angelegt, auch wenn das Passwort nicht stimmt
    printf '%s:802-11-wireless::%s\n' "NEWUUID" "$last" | sed "s/NEWUUID/$(cat "$D/newuuid")/" >> "$D/connections"
    printf 'unknown\n' > "$D/profile/$(cat "$D/newuuid").metered"
    printf '%s\n' "$last" > "$D/profile/$(cat "$D/newuuid").ssid"
    if [ "$pw" != "$(cat "$D/known/$last")" ]; then
      echo "Error: Connection activation failed: (7) Secrets were required, but not provided." >&2
      exit 4
    fi
    echo "Device 'wlan0' successfully activated with '$(cat "$D/newuuid")'." ;;
  "--wait 45 connection up uuid "*)
    printf 'up|%s\n' "$last" >> "$D/log"
    [ -f "$D/stale/$last" ] && { echo "Error: Connection activation failed: (7) Secrets were required, but not provided." >&2; exit 4; }
    echo "Connection successfully activated (D-Bus active path: /org/freedesktop/NetworkManager/ActiveConnection/7)" ;;
  "connection modify uuid "*)
    printf 'modify|%s\n' "$*" >> "$D/log" ;;
  "connection delete uuid "*)
    printf 'delete|%s\n' "$last" >> "$D/log"
    grep -v "^$last:" "$D/connections" > "$D/connections.new" || true
    mv "$D/connections.new" "$D/connections" ;;
  # --- eigenes WLAN ---
  "device disconnect "*|"device set "*|"--wait 45 device connect "*)
    printf 'dev|%s\n' "$*" >> "$D/log"
    case "$*" in "device set "*) echo "wlan0:autoconnect=yes" > "$D/autoconnect" ;; esac
    case "$*" in "device disconnect "*) rm -f "$D/autoconnect" ;; esac ;;
  "connection add type wifi ifname "*" con-name soundpi-hotspot "*)
    printf 'hsadd|%s\n' "$*" >> "$D/log"
    grep -q ":soundpi-hotspot$" "$D/connections" && { echo "Error: profile exists" >&2; exit 2; }
    echo "'"'"'$(cat "$D/hsuuid")'"'"':802-11-wireless::soundpi-hotspot" >> "$D/connections"
    echo "Connection 'soundpi-hotspot' ($(cat "$D/hsuuid")) successfully added." ;;
  "connection modify id soundpi-hotspot "*)
    printf 'hsmod|%s\n' "$*" >> "$D/log"
    grep -q ":soundpi-hotspot$" "$D/connections" || { echo "Error: unknown connection 'soundpi-hotspot'." >&2; exit 10; } ;;
  "--wait 45 connection up id soundpi-hotspot")
    printf 'hsup\n' >> "$D/log"
    [ -f "$D/hotspot_fail" ] && { echo "Error: Connection activation failed: (1) Failed to determine AP mode support" >&2; exit 4; }
    touch "$D/hotspot_active"
    echo "Connection successfully activated (D-Bus active path: /org/freedesktop/NetworkManager/ActiveConnection/9)" ;;
  "connection down id soundpi-hotspot")
    printf 'hsdown\n' >> "$D/log"
    [ -f "$D/hotspot_active" ] || { echo "Error: 'soundpi-hotspot' is not an active connection." >&2; exit 10; }
    rm -f "$D/hotspot_active" ;;
  *)
    echo "Error: unerwarteter Aufruf: $*" >&2; exit 2 ;;
esac
"""


class FakeNM:
    """Dateien, aus denen das Ersatz-nmcli antwortet."""

    def __init__(self, tmp: Path):
        self.d = tmp / "nm"
        (self.d / "profile").mkdir(parents=True)
        (self.d / "known").mkdir()
        (self.d / "stale").mkdir()
        self.bin = tmp / "nmcli"
        self.bin.write_text(FAKE_NMCLI)
        self.bin.chmod(0o755)
        self.set("connectivity", "full")
        self.set("devices", "wlan0:wifi:connected:Heim",
                 "eth0:ethernet:unavailable:",
                 "lo:loopback:connected (externally):lo",
                 "docker0:bridge:connected (externally):docker0",
                 "p2p-dev-wlan0:wifi-p2p:disconnected:")
        self.set("metered", "no (guessed)")
        self.set("wifi", "yes:71:WPA2:Heim",
                 "no:55:WPA2:Heim",                       # zweiter Zugangspunkt, gleiches Netz
                 "no:64:WPA2 WPA3:" + TRICKY.replace(":", "\\:"),
                 "no:40::Freifunk",
                 "no:33:WPA2:",                           # verstecktes Netz
                 "no:20:WPA1:Back\\\\slash")
        self.set("connections", f"{U_HOME}:802-11-wireless:wlan0:Heim",
                 f"{U_PHONE}:802-11-wireless::Mein Handy",
                 f"{U_ETH}:802-3-ethernet::Kabel")
        self.profile(U_HOME, "unknown", "Heim")
        self.profile(U_PHONE, "yes", "Pixel\\: 8")
        self.set("newuuid", U_NEW)
        self.set("hsuuid", U_HS)
        (self.d / "known" / TRICKY).write_text("geheim-1234")
        (self.d / "known" / "Freifunk").write_text("")
        (self.d / "known" / "Pixel: 8").write_text("neues-passwort")

    def set(self, name: str, *lines: str) -> None:
        (self.d / name).write_text("\n".join(lines) + "\n")

    def profile(self, uuid: str, metered: str, ssid: str) -> None:
        (self.d / "profile" / f"{uuid}.metered").write_text(metered + "\n")
        (self.d / "profile" / f"{uuid}.ssid").write_text(ssid + "\n")

    def read(self, name: str) -> list[str]:
        p = self.d / name
        return p.read_text().splitlines() if p.exists() else []


@pytest.fixture
def nm(tmp_path, monkeypatch):
    fake = FakeNM(tmp_path)
    monkeypatch.setenv("SOUNDPI_NMCLI", str(fake.bin))
    monkeypatch.setenv("SOUNDPI_WIFI_CMD", f"bash {WIFI_SH}")
    return fake


BASE_STATE = {"online": True, "metered": False, "kind": "wifi", "ssid": "Heim", "signal": 71,
              "connectivity": "full"}
HS_OFF = {"active": False, "ssid": "Soundpi", "password": "montage-2026", "ip": "10.42.0.1",
          "url": "http://10.42.0.1:8080", "reachable": True, "clients": None, "auto": False,
          "qr": netmod.segno is not None}


def make_env(tmp_path, demo=False, fallback=False, **network):
    cfg = config.defaults("car")
    cfg["general"]["data_dir"] = str(tmp_path)
    cfg["general"]["http_host"] = "0.0.0.0"
    cfg["network"].update({"hotspot_password": "montage-2026", "hotspot_fallback": fallback}, **network)
    changes = []
    sp = SimpleNamespace(cfg=cfg, demo=demo, data_dir=tmp_path, changed=lambda: changes.append(1))
    sp.network = Network(sp)
    app = web.Application()
    app[SOUNDPI] = sp
    app.add_routes(net_routes)
    loop = asyncio.new_event_loop()
    c = TestClient(TestServer(app), loop=loop)
    loop.run_until_complete(c.start_server())
    return c, loop, sp, changes


@pytest.fixture
def env(nm, tmp_path):
    c, loop, sp, changes = make_env(tmp_path)
    yield c, loop, sp, changes, nm
    loop.run_until_complete(sp.network.stop())
    loop.run_until_complete(c.close())
    loop.close()


# -- Hilfsfunktionen ---------------------------------------------------------------

def test_split_terse_and_metered():
    assert split_terse("wlan0:wifi:connected:Heim") == ["wlan0", "wifi", "connected", "Heim"]
    assert split_terse(r"no:64:WPA2:Café\: Müller Netz") == ["no", "64", "WPA2", TRICKY]
    assert split_terse(r"a\\:b\:c:") == ["a\\", "b:c", ""]
    assert split_terse("") == [""]
    assert [is_metered(v) for v in ("yes", "yes (guessed)", "guess-yes", "YES\n")] == [True] * 4
    assert [is_metered(v) for v in ("no", "no (guessed)", "guess-no", "unknown", "")] == [False] * 5


def test_translate_error():
    t = translate_error
    assert t(4, "Error: Connection activation failed: (7) Secrets were required, but not provided.") \
        == "Passwort falsch oder fehlt"
    assert t(10, "Error: No network with SSID 'x' found.") == "Netz nicht gefunden"
    assert t(3, "Error: Timeout 45 sec expired.") == "Zeitüberschreitung beim Verbinden"
    assert t(124, "") == "Zeitüberschreitung beim Verbinden"
    assert "keine Adresse" in t(4, "Error: Connection activation failed: IP configuration could not "
                                   "be reserved (no available address, timeout, etc.).")
    assert t(2, "wifi.sh: Das Passwort muss 8 bis 64 Zeichen haben") == "Das Passwort muss 8 bis 64 Zeichen haben"
    assert "Berechtigung" in t(1, "sudo: a password is required")
    assert t(1, "irgendwas") == "Das hat nicht geklappt"
    # Verbindung scheitert ohne Angabe eines Grunds (zu weit weg, Passwort vom Router abgelehnt)
    assert t(4, "Error: Connection activation failed: (53) The Wi-Fi network could not be found.") \
        == "Netz nicht gefunden"
    assert t(4, "Error: Connection activation failed: (1) Unknown reason") \
        == "Verbindung fehlgeschlagen (Passwort? Reichweite?)"
    assert t(4, "Error: Connection activation failed: (8) 802.11 supplicant disconnected") \
        == "Verbindung fehlgeschlagen (Passwort? Reichweite?)"
    assert t(1, "Error: No suitable device found for this connection (device wlan0 not available)") \
        == "Kein WLAN-Gerät gefunden"
    assert t(10, "Error: No network with SSID 'Heim' found.") == "Netz nicht gefunden"


def test_checks_and_qr_text():
    assert check_ssid("Heim") == "" and check_ssid("ä" * 16) == ""
    assert check_ssid("") and check_ssid("ä" * 17) and check_ssid("a\tb") and check_ssid(5)
    assert check_password("") == "" and check_password("", required=True)
    assert check_password("12345678") == "" and check_password("kurz") and check_password("x" * 65)
    assert check_password("abc\ndefgh") and check_password(None)
    assert wifi_qr_text("Soundpi", "soundpi-1234") == "WIFI:T:WPA;S:Soundpi;P:soundpi-1234;;"
    assert wifi_qr_text('Ca;fé:"x"', "a,b\\c") == 'WIFI:T:WPA;S:Ca\\;fé\\:\\"x\\";P:a\\,b\\\\c;;'
    assert wifi_qr_text("Offen", "") == "WIFI:T:nopass;S:Offen;;"
    pw = default_hotspot_password()
    assert pw.startswith("soundpi-") and len(pw) == 12 and pw[8:].isdigit()
    assert pw == default_hotspot_password()      # stabil, nicht ausgewürfelt


def test_count_leases(tmp_path):
    assert count_leases(str(tmp_path / "nix*.leases")) is None
    far = int(__import__("time").time()) + 3600
    (tmp_path / "dnsmasq-wlan0.leases").write_text(
        f"{far} aa:bb:cc:dd:ee:01 10.42.0.23 Pixel-8 01:aa:bb:cc:dd:ee:01\n"
        f"{far} aa:bb:cc:dd:ee:02 10.42.0.24 iPhone *\n"
        f"{far - 7200} aa:bb:cc:dd:ee:03 10.42.0.25 alt *\n"        # abgelaufen
        f"{far} aa:bb:cc:dd:ee:01 10.42.0.23 Pixel-8 *\n"           # doppelt
        "kaputt\n")
    assert count_leases(str(tmp_path / "dnsmasq-*.leases")) == 2
    (tmp_path / "dnsmasq-wlan0.leases").write_text("")
    assert count_leases(str(tmp_path / "dnsmasq-*.leases")) == 0


# -- Zustand -----------------------------------------------------------------------

def test_state_and_poll(env):
    c, loop, sp, changes, nm = env
    net = sp.network

    async def go():
        await net.refresh()
        assert net.snapshot() == {**BASE_STATE, "hotspot": HS_OFF}
        assert net.online and not net.metered
        r = await (await c.get("/api/network")).json()
        assert r["state"]["ssid"] == "Heim" and "ok" not in r
        assert r["saved"] == [
            {"name": "Heim", "ssid": "Heim", "metered": False, "active": True},
            {"name": "Mein Handy", "ssid": "Pixel: 8", "metered": True, "active": False}]

        # Wechsel auf den Handy-Hotspot (NetworkManager rät "getaktet"), ohne Internet
        nm.set("devices", "wlan0:wifi:connected:Mein Handy", "eth0:ethernet:unavailable:")
        nm.set("wifi", "yes:48:WPA2:Pixel\\: 8", "no:30:WPA2:Heim")
        nm.set("metered", "yes (guessed)")
        nm.set("connectivity", "limited")
        net.poll = 0.05
        n = len(changes)
        await net.start()
        for _ in range(100):
            if len(changes) > n and net.metered:
                break
            await asyncio.sleep(0.05)
        assert net.snapshot() == {"online": False, "metered": True, "kind": "wifi", "ssid": "Pixel: 8",
                                  "signal": 48, "connectivity": "limited", "hotspot": HS_OFF}
        assert "networking connectivity check" in nm.read("calls")   # nach Wechsel neu geprüft

        # Kabel hat Vorrang vor WLAN; "unknown" (Prüfung aus) gilt bei Verbindung als online
        nm.set("devices", "wlan0:wifi:connected:Mein Handy", "eth0:ethernet:connected:Kabel")
        nm.set("metered", "no")
        nm.set("connectivity", "unknown")
        await net.refresh()
        assert net.snapshot() == {"online": True, "metered": False, "kind": "ethernet", "ssid": "",
                                  "signal": 0, "connectivity": "unknown", "hotspot": HS_OFF}

        # Nichts verbunden
        nm.set("devices", "wlan0:wifi:disconnected:", "eth0:ethernet:unavailable:")
        nm.set("connectivity", "none")
        await net.refresh()
        st = net.snapshot()
        assert (st["online"], st["kind"], st["metered"]) == (False, "none", False)

    loop.run_until_complete(go())


def test_scan(env):
    c, loop, sp, changes, nm = env

    async def go():
        await sp.network.refresh()
        nets = await (await c.get("/api/network/scan")).json()
        assert [n["ssid"] for n in nets] == ["Heim", TRICKY, "Freifunk", "Back\\slash"]   # ohne Doppelte
        assert nets[0] == {"ssid": "Heim", "signal": 71, "secure": True, "saved": True, "active": True}
        assert nets[1] == {"ssid": TRICKY, "signal": 64, "secure": True, "saved": False, "active": False}
        assert nets[2]["secure"] is False
        assert any("--rescan yes" in ln for ln in nm.read("calls"))

    loop.run_until_complete(go())


# -- Verbinden, Vergessen, Getaktet --------------------------------------------------

def test_connect_new_hotspot(env):
    c, loop, sp, changes, nm = env

    async def go():
        post = lambda path, d: c.post(path, json=d)  # noqa: E731
        # falsches Passwort -> deutsche Meldung, das halb angelegte Profil ist wieder weg
        r = await (await post("/api/network/connect", {"ssid": TRICKY, "password": "falsch-9999"})).json()
        assert r == {"ok": False, "message": "Passwort falsch oder fehlt"}
        assert nm.read("log") == [f"connect|{TRICKY}|falsch-9999", f"delete|{U_NEW}"]
        assert not any(U_NEW in ln for ln in nm.read("connections"))

        # richtiges Passwort, als Handy-Hotspot markiert
        r = await (await post("/api/network/connect",
                              {"ssid": TRICKY, "password": "geheim-1234", "metered": True})).json()
        assert r == {"ok": True, "message": f"Verbunden mit {TRICKY}"}
        log = nm.read("log")
        assert log[-2] == f"connect|{TRICKY}|geheim-1234"
        assert log[-1] == (f"modify|connection modify uuid {U_NEW} connection.autoconnect yes "
                           "connection.autoconnect-retries 0 connection.metered yes "
                           "connection.autoconnect-priority 10")
        # Kein --ask mehr (liest nur vom Terminal): Passwort geht als Argument an nmcli, der Netzname
        # kommt als EIN Argument an; in der Ausgabe von wifi.sh ist das Passwort maskiert
        calls = "\n".join(nm.read("calls"))
        assert "--ask" not in calls
        assert f"--wait 45 device wifi connect {TRICKY} password geheim-1234" in calls
        assert "hidden" not in calls

        # Heimnetz (nicht getaktet): höhere Priorität, NetworkManager darf weiter selbst raten
        nm.set("connections", *[ln for ln in nm.read("connections") if U_NEW not in ln])
        r = await (await post("/api/network/connect",
                              {"ssid": TRICKY, "password": "geheim-1234", "metered": False})).json()
        assert r["ok"] and nm.read("log")[-1].endswith(
            "connection.metered unknown connection.autoconnect-priority 20")

        # offenes Netz ohne Passwort und ohne Angabe: neues Profil bekommt Heim-Priorität
        nm.set("newuuid", "55555555-5555-4555-8555-555555555555")
        r = await (await post("/api/network/connect", {"ssid": "Freifunk"})).json()
        assert r["ok"], r
        assert nm.read("log")[-2] == "connect|Freifunk|"
        assert nm.read("log")[-1].endswith("connection.autoconnect-retries 0 connection.autoconnect-priority 20")
        assert not any("password" in ln and "Freifunk" in ln for ln in nm.read("calls"))

        # verstecktes Netz: "hidden yes" an nmcli
        nm.set("connections", *[ln for ln in nm.read("connections") if "Freifunk" not in ln])
        (nm.d / "known" / "Versteckt").write_text("geheim-1234")
        r = await (await post("/api/network/connect",
                              {"ssid": "Versteckt", "password": "geheim-1234", "hidden": True})).json()
        assert r["ok"], r
        assert nm.read("log")[-2] == "connect|Versteckt|geheim-1234|hidden"
        assert "device wifi connect Versteckt password geheim-1234 hidden yes" in "\n".join(nm.read("calls"))

        # unbekanntes Netz, ungültige Eingaben
        r = await (await post("/api/network/connect", {"ssid": "Gibtsnicht", "password": "12345678"})).json()
        assert r == {"ok": False, "message": "Netz nicht gefunden"}
        n = len(nm.read("calls"))
        for bad in ({}, {"ssid": ""}, {"ssid": "x" * 33}, {"ssid": "a\nb"}, {"ssid": 5},
                    {"ssid": "Heim", "password": "kurz"}, {"ssid": "Heim", "password": "x" * 65},
                    {"ssid": "Heim", "password": "abc\ndefgh"}):
            r = await (await post("/api/network/connect", bad)).json()
            assert r["ok"] is False and r["message"], bad
        assert len(nm.read("calls")) == n          # nichts davon erreicht nmcli

    loop.run_until_complete(go())


def test_connect_saved_network(env):
    c, loop, sp, changes, nm = env

    async def go():
        post = lambda d: c.post("/api/network/connect", json=d)  # noqa: E731
        # Gespeichertes Netz antippen (ohne Passwort): Profil aktivieren, Einstellungen behalten
        r = await (await post({"ssid": "Pixel: 8"})).json()
        assert r == {"ok": True, "message": "Verbunden mit Pixel: 8"}
        assert nm.read("log") == [
            f"up|{U_PHONE}",
            f"modify|connection modify uuid {U_PHONE} connection.autoconnect yes "
            "connection.autoconnect-retries 0"]                # getaktet/Priorität unverändert

        # Das Passwort am Handy wurde geändert: gespeichertes Profil scheitert ...
        (nm.d / "stale" / U_PHONE).write_text("x")
        r = await (await post({"ssid": "Pixel: 8"})).json()
        assert r == {"ok": False, "message": "Passwort falsch oder fehlt"}
        assert any(U_PHONE in ln for ln in nm.read("connections"))     # altes Profil bleibt
        # ... mit neuem Passwort klappt es; das doppelte alte Profil wird entfernt und
        # "getaktet" ohne weitere Angabe übernommen
        r = await (await post({"ssid": "Pixel: 8", "password": "neues-passwort"})).json()
        assert r["ok"], r
        log = nm.read("log")
        assert log[-3:] == [
            "connect|Pixel: 8|neues-passwort", f"delete|{U_PHONE}",
            f"modify|connection modify uuid {U_NEW} connection.autoconnect yes "
            "connection.autoconnect-retries 0 connection.metered yes connection.autoconnect-priority 10"]
        assert any("password neues-passwort" in ln for ln in nm.read("calls"))

    loop.run_until_complete(go())


def test_forget_and_metered(env):
    c, loop, sp, changes, nm = env

    async def go():
        post = lambda path, d: c.post(path, json=d)  # noqa: E731
        r = await (await post("/api/network/metered", {"name": "Heim", "metered": True})).json()
        assert r["ok"] and "getaktet" in r["message"]
        assert nm.read("log")[-1] == (f"modify|connection modify uuid {U_HOME} connection.metered yes "
                                      "connection.autoconnect-priority 10")
        r = await (await post("/api/network/metered", {"name": "Mein Handy", "metered": False})).json()
        assert r["ok"] and nm.read("log")[-1].endswith(f"uuid {U_PHONE} connection.metered no "
                                                       "connection.autoconnect-priority 20")

        # Ethernet-Profile sind tabu, Unbekanntes wird abgelehnt
        n = len(nm.read("log"))
        for name in ("Kabel", "Gibtsnicht", "", "Heim; rm -rf /"):
            r = await (await post("/api/network/forget", {"name": name})).json()
            assert r["ok"] is False, name
        r = await (await post("/api/network/forget", {"name": "Kabel"})).json()
        assert r["message"] == "Kein gespeichertes WLAN mit diesem Namen"
        assert len(nm.read("log")) == n

        r = await (await post("/api/network/forget", {"name": "Mein Handy"})).json()
        assert r == {"ok": True, "message": "Mein Handy vergessen"}
        assert nm.read("log")[-1] == f"delete|{U_PHONE}"
        saved = (await (await c.get("/api/network")).json())["saved"]
        assert [s["name"] for s in saved] == ["Heim"]

    loop.run_until_complete(go())


# -- wifi.sh direkt: nur feste Verben ----------------------------------------------------

def wifi(nm, *args, stdin=""):
    r = subprocess.run(["bash", str(WIFI_SH), *args], input=stdin, capture_output=True, text=True,
                       env={"PATH": "/usr/bin:/bin", "SOUNDPI_NMCLI": str(nm.bin)})
    return r.returncode, r.stdout, r.stderr


def test_wifi_sh_verbs(nm):
    code, out, _ = wifi(nm, "status")
    assert code == 0 and out.splitlines()[:2] == ["connectivity:full", "wlan0:wifi:connected:Heim"]
    code, out, _ = wifi(nm, "saved")
    assert code == 0 and out.splitlines() == [f"{U_HOME}:yes:unknown:Heim:Heim",
                                              f"{U_PHONE}:no:yes:Mein Handy:Pixel\\: 8"]
    code, out, _ = wifi(nm, "scan")
    assert code == 0 and len(out.splitlines()) == 6

    n = len(nm.read("calls"))
    for args in ((), ("bogus",), ("status", "extra"), ("connect",), ("connect", "a", "metered", "x"),
                 ("connect", "Heim", "--wait"), ("connect", ""), ("connect", "x" * 33),
                 ("connect", "a\tb"), ("connect", "Heim", "metered", "normal"),
                 ("connect", "Heim", "hidden", "hidden", "x"), ("forget",), ("forget", "a", "b"),
                 ("metered", "Heim"), ("metered", "Heim", "maybe"), ("device", "wifi", "list"),
                 ("connection", "delete", U_ETH), ("hotspot",), ("hotspot", "an"), ("hotspot", "on"),
                 ("hotspot", "on", ""), ("hotspot", "on", "x" * 33, "passwort1"),
                 ("hotspot", "on", "Soundpi", "kurz"), ("hotspot", "on", "Soundpi", "x" * 64),
                 ("hotspot", "off", "extra")):
        code, out, err = wifi(nm, *args)
        assert code == 2 and err.startswith("wifi.sh: "), args
    assert len(nm.read("calls")) == n              # nichts davon erreicht nmcli

    # Passwort zu kurz / mit Steuerzeichen -> abgelehnt, bevor nmcli läuft
    for pw in ("kurz\n", "abc\tdefgh\n", "x" * 65 + "\n"):
        code, _, err = wifi(nm, "connect", TRICKY, stdin=pw)
        assert code == 2 and "Passwort" in err
    assert not nm.read("log")

    # Die Grenze gilt in Bytes: 17 mal "ä" sind 34 Bytes -> zu lang für eine SSID (max. 32)
    code, _, err = wifi(nm, "connect", "ä" * 17)
    assert code == 2 and "Netzname" in err
    # Hotspot-Passwort ohne Argument und ohne Eingabe -> fehlt
    code, _, err = wifi(nm, "hotspot", "on", "Soundpi")
    assert code == 2 and "Passwort fehlt" in err
    assert not nm.read("log")


def test_wifi_sh_hotspot(nm):
    # Einschalten: WLAN trennen, Profil anlegen, hochfahren; Passwort kommt über die Standardeingabe
    code, out, err = wifi(nm, "hotspot", "on", "Soundpi Bau", stdin="montage-2026\n")
    assert code == 0 and out.strip() == "ok 10.42.0.1", err
    log = nm.read("log")
    assert log[0] == "dev|device disconnect wlan0"
    assert log[1].startswith("hsadd|connection add type wifi ifname wlan0 con-name soundpi-hotspot autoconnect no ssid Soundpi Bau -- ")
    for want in ("802-11-wireless.mode ap", "802-11-wireless.band bg", "ipv4.method shared",
                 "ipv4.addresses 10.42.0.1/24", "ipv6.method disabled", "wifi-sec.key-mgmt wpa-psk",
                 "wifi-sec.psk montage-2026", "connection.autoconnect no"):
        assert want in log[1], want
    assert log[2] == "hsup"
    assert (nm.d / "hotspot_active").exists()
    # Das Profil zählt nicht als gespeichertes WLAN
    code, out, _ = wifi(nm, "saved")
    assert code == 0 and "soundpi-hotspot" not in out
    # Keine Suche nötig: Status zeigt das eigene WLAN als Verbindung von wlan0
    code, out, _ = wifi(nm, "status")
    assert "wlan0:wifi:connected:soundpi-hotspot" in out

    # Zweites Einschalten (neuer Name/Passwort als Argument): Profil wird geändert, nicht neu angelegt
    code, out, err = wifi(nm, "hotspot", "on", "Soundpi", "neues-passwort")
    assert code == 0, err
    log = nm.read("log")
    assert log[-2].startswith("hsmod|connection modify id soundpi-hotspot 802-11-wireless.mode ap")
    assert "802-11-wireless.ssid Soundpi " in log[-2] and "wifi-sec.psk neues-passwort" in log[-2]
    assert log[-1] == "hsup"
    assert sum(":soundpi-hotspot" in ln for ln in nm.read("connections")) == 1

    # Ausschalten: Verbindung beenden, Profil bleibt, Funk wieder frei (autoconnect, device connect)
    code, out, err = wifi(nm, "hotspot", "off")
    assert code == 0 and out.strip() == "ok", err
    assert nm.read("log")[-3:] == ["hsdown", "dev|device set wlan0 autoconnect yes",
                                   "dev|--wait 45 device connect wlan0"]
    assert not (nm.d / "hotspot_active").exists()
    assert any(":soundpi-hotspot" in ln for ln in nm.read("connections"))
    # Nochmal aus, obwohl schon aus: kein Fehler
    assert wifi(nm, "hotspot", "off")[0] == 0

    # Hochfahren scheitert: Meldung (mit maskiertem Passwort), Funk wieder freigegeben, Code 1
    (nm.d / "hotspot_fail").write_text("x")
    code, out, err = wifi(nm, "hotspot", "on", "Soundpi", stdin="montage-2026\n")
    assert code == 1 and "activation failed" in err and "montage-2026" not in err
    assert nm.read("log")[-1] == "dev|device set wlan0 autoconnect yes"


@pytest.mark.skipif(not shutil.which("shellcheck"), reason="shellcheck fehlt")
def test_wifi_sh_shellcheck():
    r = subprocess.run(["shellcheck", str(WIFI_SH)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


# -- ohne NetworkManager, Demo ------------------------------------------------------------

def test_without_networkmanager(tmp_path, monkeypatch):
    monkeypatch.setenv("SOUNDPI_NMCLI", str(tmp_path / "gibt-es-nicht"))
    monkeypatch.setenv("SOUNDPI_WIFI_CMD", f"bash {WIFI_SH}")
    c, loop, sp, changes = make_env(tmp_path)

    async def go():
        await sp.network.start()
        assert sp.network.snapshot() == {"online": True, "metered": False, "kind": "unknown",
                                         "ssid": "", "signal": 0, "connectivity": "unknown", "hotspot": HS_OFF}
        r = await (await c.get("/api/network")).json()
        assert r["ok"] is False and r["message"] == "NetworkManager fehlt" and r["saved"] == []
        assert r["state"]["kind"] == "unknown"
        missing = {"ok": False, "message": "NetworkManager fehlt"}
        assert await (await c.get("/api/network/scan")).json() == missing
        assert await (await c.post("/api/network/connect", json={"ssid": "Heim"})).json() == missing
        assert await (await c.post("/api/network/forget", json={"name": "Heim"})).json() == missing
        assert await (await c.post("/api/network/metered", json={"name": "Heim"})).json() == missing
        r = await (await c.post("/api/network/hotspot", json={"on": True})).json()
        assert r["ok"] is False and r["message"] == "NetworkManager fehlt"
        await sp.network.stop()

    loop.run_until_complete(go())
    loop.run_until_complete(c.close())
    loop.close()


def test_networkmanager_not_running(env):
    c, loop, sp, changes, nm = env

    async def go():
        (nm.d / "down").write_text("x")
        await sp.network.refresh()
        assert sp.network.snapshot()["kind"] == "unknown" and sp.network.online
        assert (await (await c.get("/api/network/scan")).json())["message"] == "NetworkManager fehlt"
        (nm.d / "down").unlink()                   # kommt später doch -> erholt sich von selbst
        await sp.network.refresh()
        assert sp.network.snapshot()["kind"] == "wifi" and sp.network.problem is None

    loop.run_until_complete(go())


def test_managed_off(tmp_path):
    cfg = config.defaults("home")
    cfg["network"]["manage"] = False
    net = Network(SimpleNamespace(cfg=cfg, demo=False, changed=lambda: None))
    assert net.snapshot() is None and net.online and not net.metered
    assert asyncio.run(net.connect("Heim")) == (False, "Netzverwaltung ist abgeschaltet (network.manage)")


def test_demo(tmp_path, monkeypatch):
    monkeypatch.setenv("SOUNDPI_NMCLI", str(tmp_path / "gibt-es-nicht"))
    monkeypatch.setenv("SOUNDPI_WIFI_CMD", str(tmp_path / "gibt-es-nicht"))
    c, loop, sp, changes = make_env(tmp_path, demo=True)

    async def go():
        await sp.network.start()
        r = await (await c.get("/api/network")).json()
        assert r["state"]["online"] and r["state"]["kind"] == "wifi" and len(r["saved"]) == 2
        nets = await (await c.get("/api/network/scan")).json()
        assert nets[0]["active"] and nets[0]["saved"] and {"ssid", "signal", "secure"} <= set(nets[0])
        r = await (await c.post("/api/network/connect",
                                json={"ssid": "Freifunk", "metered": True})).json()
        assert r["ok"] and changes
        r = await (await c.get("/api/network")).json()
        assert r["state"]["ssid"] == "Freifunk" and r["state"]["metered"] is True
        assert [s["name"] for s in r["saved"] if s["active"]] == ["Freifunk"]
        r = await (await c.post("/api/network/metered", json={"name": "Freifunk", "metered": False})).json()
        assert r["ok"] and sp.network.metered is False
        r = await (await c.post("/api/network/forget", json={"name": "Freifunk"})).json()
        assert r["ok"]
        r = await (await c.get("/api/network")).json()
        assert len(r["saved"]) == 2 and r["state"]["kind"] == "none"
        assert (await (await c.post("/api/network/forget", json={"name": "Nie gesehen"})).json())["ok"] is False

        # Eigenes WLAN in der Demo: an (Netz weg), Suche gesperrt, QR da, aus (wieder Heimnetz)
        r = await (await c.post("/api/network/connect", json={"ssid": "Heimnetz"})).json()
        assert r["ok"]
        r = await (await c.post("/api/network/hotspot", json={"on": True})).json()
        assert r["ok"] and r["hotspot"]["active"] and r["hotspot"]["ssid"] == "Soundpi"
        st = (await (await c.get("/api/network")).json())["state"]
        assert st["kind"] == "none" and st["hotspot"]["active"] and st["hotspot"]["clients"] == 0
        scan = await (await c.get("/api/network/scan")).json()
        assert scan["ok"] is False and "Hotspot" in scan["message"]
        r = await (await c.post("/api/network/connect", json={"ssid": "Freifunk"})).json()
        assert r["ok"] is False
        if netmod.segno is not None:
            resp = await c.get("/api/network/hotspot/qr.svg")
            assert resp.status == 200 and resp.content_type == "image/svg+xml"
            assert "<svg" in await resp.text()
        r = await (await c.post("/api/network/hotspot", json={"on": False})).json()
        assert r["ok"] and not r["hotspot"]["active"]
        st = (await (await c.get("/api/network")).json())["state"]
        assert st["kind"] == "wifi" and st["ssid"] == "Heimnetz"

    loop.run_until_complete(go())
    loop.run_until_complete(c.close())
    loop.close()


# -- eigenes WLAN (Hotspot) über die Attrappe --------------------------------------------------

def test_hotspot_on_off(env):
    c, loop, sp, changes, nm = env
    net = sp.network

    async def go():
        await net.refresh()
        assert net.snapshot()["hotspot"] == HS_OFF
        # Einschalten: Helfer bekommt das Passwort über die Standardeingabe, nicht als Argument
        r = await (await c.post("/api/network/hotspot", json={"on": True})).json()
        assert r["ok"] and r["message"] == "Eigenes WLAN „Soundpi“ läuft", r
        assert r["hotspot"]["active"] is True and r["hotspot"]["auto"] is False
        assert r["hotspot"]["ip"] == "10.42.0.1" and r["hotspot"]["url"] == "http://10.42.0.1:8080"
        log = nm.read("log")
        assert log[0] == "dev|device disconnect wlan0" and "wifi-sec.psk montage-2026" in log[1] and log[2] == "hsup"
        st = net.snapshot()
        assert st["kind"] == "none" and st["online"] is False and st["hotspot"]["active"]
        assert st["hotspot"]["clients"] is None          # keine Lease-Datei lesbar
        assert changes

        # Suchen/Verbinden sind gesperrt, solange das Funkmodul als Access Point läuft
        r = await (await c.get("/api/network/scan")).json()
        assert r == {"ok": False, "message": netmod.SCAN_IN_HOTSPOT}
        r = await (await c.post("/api/network/connect", json={"ssid": "Heim"})).json()
        assert r["ok"] is False and "Hotspot" in r["message"]
        assert "scan" not in "\n".join(nm.read("calls")).replace("--rescan", "")

        # Name/Passwort ändern, während es läuft: gespeichert (hotspot.json) und sofort angewandt
        r = await (await c.post("/api/network/hotspot", json={"ssid": "Soundpi Bau", "password": "baustelle-1"})).json()
        assert r["ok"] and r["hotspot"]["ssid"] == "Soundpi Bau" and r["hotspot"]["password"] == "baustelle-1"
        assert nm.read("log")[-2].startswith("hsmod|") and "wifi-sec.psk baustelle-1" in nm.read("log")[-2]
        saved = (sp.data_dir / "hotspot.json").read_text()
        assert "Soundpi Bau" in saved and "baustelle-1" in saved
        for bad in ({"ssid": ""}, {"ssid": "x" * 33}, {"password": "kurz"}, {"password": "x" * 64},
                    {"ssid": 5}, {"password": ["a"]}, {"ssid": "a\nb"}):
            r = await (await c.post("/api/network/hotspot", json=bad)).json()
            assert r["ok"] is False and r["message"], bad
        assert net.hotspot_ssid == "Soundpi Bau"

        # Ausschalten
        r = await (await c.post("/api/network/hotspot", json={"on": False})).json()
        assert r["ok"] and "bekannten Netzen" in r["message"] and r["hotspot"]["active"] is False
        assert nm.read("log")[-3] == "hsdown"
        assert net.snapshot()["kind"] == "wifi" and net.snapshot()["ssid"] == "Heim"

        # Fehler beim Hochfahren -> deutsche Meldung, Zustand bleibt aus
        (nm.d / "hotspot_fail").write_text("x")
        r = await (await c.post("/api/network/hotspot", json={"on": True})).json()
        assert r == {"ok": False, "message": "Verbindung fehlgeschlagen (Passwort? Reichweite?)",
                     "hotspot": {**HS_OFF, "ssid": "Soundpi Bau", "password": "baustelle-1"}}

    loop.run_until_complete(go())


def test_hotspot_detected_externally_and_clients(env, tmp_path, monkeypatch):
    """Jemand hat den Hotspot von Hand (nmcli) gestartet: der Zustand erkennt ihn trotzdem,
    zählt verbundene Geräte aus den Leases, und meldet das Ende."""
    c, loop, sp, changes, nm = env
    net = sp.network
    leases = tmp_path / "leases"
    leases.mkdir()
    monkeypatch.setenv("SOUNDPI_LEASES", str(leases / "dnsmasq-*.leases"))

    async def go():
        (nm.d / "hotspot_active").write_text("x")
        far = int(__import__("time").time()) + 600
        (leases / "dnsmasq-wlan0.leases").write_text(f"{far} aa:bb:cc:dd:ee:01 10.42.0.23 Pixel *\n")
        await net.refresh()
        st = net.snapshot()
        assert st["hotspot"]["active"] and st["hotspot"]["clients"] == 1 and st["hotspot"]["auto"] is False
        assert st["kind"] == "none"
        n = len(changes)
        (leases / "dnsmasq-wlan0.leases").write_text(f"{far} aa:bb:cc:dd:ee:01 10.42.0.23 Pixel *\n"
                                                      f"{far} aa:bb:cc:dd:ee:02 10.42.0.24 iPhone *\n")
        assert await net.refresh() is True and len(changes) == n + 1      # neue Zahl -> Oberfläche
        assert net.snapshot()["hotspot"]["clients"] == 2
        (nm.d / "hotspot_active").unlink()
        await net.refresh()
        assert net.snapshot()["hotspot"]["active"] is False and net.snapshot()["kind"] == "wifi"

    loop.run_until_complete(go())


def test_hotspot_fallback(nm, tmp_path):
    """Kein Netz nach dem Start -> eigenes WLAN von selbst, mit Kennzeichen auto."""
    nm.set("devices", "wlan0:wifi:disconnected:", "eth0:ethernet:unavailable:")
    nm.set("connectivity", "none")
    c, loop, sp, changes = make_env(tmp_path, fallback=True, hotspot_fallback_after=0.2)
    net = sp.network
    net.hotspot_fallback_after = 0.2         # __init__ hebt kleine Werte auf 10 s an

    async def go():
        await net.start()
        for _ in range(100):
            if net.hotspot_active:
                break
            await asyncio.sleep(0.05)
        assert net.hotspot_active and net.hotspot_auto
        st = net.snapshot()["hotspot"]
        assert st["active"] and st["auto"] is True and st["ssid"] == "Soundpi"
        assert "hsup" in nm.read("log")
        # Von Hand ausgeschaltet -> auto weg; der Rückfall kommt nicht wieder
        r = await (await c.post("/api/network/hotspot", json={"on": False})).json()
        assert r["ok"] and r["hotspot"]["auto"] is False
        await asyncio.sleep(0.5)
        assert not net.hotspot_active
        await net.stop()

    loop.run_until_complete(go())
    loop.run_until_complete(c.close())
    loop.close()


def test_hotspot_fallback_not_when_connected(nm, tmp_path):
    c, loop, sp, changes = make_env(tmp_path, fallback=True)
    net = sp.network
    net.hotspot_fallback_after = 0.1

    async def go():
        await net.start()
        await asyncio.sleep(0.6)
        assert not net.hotspot_active and "hsup" not in nm.read("log")
        await net.stop()

    loop.run_until_complete(go())
    loop.run_until_complete(c.close())
    loop.close()


def test_hotspot_json_loaded_and_default_password(nm, tmp_path):
    (tmp_path / "hotspot.json").write_text('{"ssid": "Bauwagen", "password": "geheim-9876"}')
    c, loop, sp, changes = make_env(tmp_path)
    assert (sp.network.hotspot_ssid, sp.network.hotspot_password) == ("Bauwagen", "geheim-9876")
    loop.run_until_complete(c.close()); loop.close()

    # Kaputte/ungültige Datei -> Werte aus config.toml; leeres Passwort -> festes Geräte-Passwort
    (tmp_path / "hotspot.json").write_text('{"ssid": "", "password": "kurz"}')
    c, loop, sp, changes = make_env(tmp_path, hotspot_password="")
    assert sp.network.hotspot_ssid == "Soundpi"
    assert sp.network.hotspot_password == default_hotspot_password()
    loop.run_until_complete(c.close()); loop.close()
    (tmp_path / "hotspot.json").write_text("kein json")
    c, loop, sp, changes = make_env(tmp_path, hotspot_ssid="Koffer")
    assert sp.network.hotspot_ssid == "Koffer" and sp.network.hotspot_password == "montage-2026"
    loop.run_until_complete(c.close()); loop.close()


def test_hotspot_qr_route(env, monkeypatch):
    c, loop, sp, changes, nm = env

    async def go():
        if netmod.segno is not None:
            resp = await c.get("/api/network/hotspot/qr.svg")
            assert resp.status == 200 and resp.content_type == "image/svg+xml"
            body = await resp.text()
            assert body.startswith("<?xml") and 'xmlns="http://www.w3.org/2000/svg"' in body
            assert resp.headers["Cache-Control"] == "no-store"
            import segno
            # Inhalt stimmt: derselbe Code wie aus dem erwarteten Text
            buf = __import__("io").BytesIO()
            segno.make(wifi_qr_text("Soundpi", "montage-2026"), error="m").save(
                buf, kind="svg", scale=6, border=2, dark="#000", light="#fff", xmldecl=True)
            assert body == buf.getvalue().decode()
        # ohne segno: 404 mit Text
        monkeypatch.setattr(netmod, "segno", None)
        resp = await c.get("/api/network/hotspot/qr.svg")
        assert resp.status == 404 and await resp.text() == "QR-Code nicht verfügbar"
        assert (await (await c.get("/api/network")).json())["state"]["hotspot"]["qr"] is False

    loop.run_until_complete(go())
