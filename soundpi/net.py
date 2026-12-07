"""Netz: WLAN/Hotspot über NetworkManager (nmcli).

Im Auto kommt das Internet vom Handy-Hotspot. Dieses Modul
- beobachtet den Zustand (online?, getaktet?, welches WLAN, Signal) und meldet Änderungen
  an die Oberflächen (state.network),
- sucht Netze, verbindet, vergisst und markiert Profile als getaktet.

Lesen darf der Dienst selbst (nmcli als Benutzer soundpi, alle `network.poll` Sekunden).
Alles, was etwas ändert, läuft über den Root-Helfer `scripts/wifi.sh` (sudo, feste Verben).
Das WLAN-Passwort geht dabei über die Standardeingabe, nie als Argument.

Eigenes WLAN (Hotspot): Auf Montage ohne Router spannt der Pi selbst ein WLAN auf (Profil
`soundpi-hotspot`, Adresse 10.42.0.1), damit das Handy die Oberfläche erreicht. Findet der Pi
nach dem Start `hotspot_fallback_after` Sekunden lang kein Netz, schaltet er den Hotspot von
selbst ein – so ist er nie unerreichbar. Name/Passwort überleben Neustarts in
<data_dir>/hotspot.json.
"""

from __future__ import annotations

import asyncio
import glob
import hashlib
import io
import logging
import os
import shlex
import shutil
import socket
import time
from pathlib import Path
from typing import TYPE_CHECKING

from aiohttp import web

from .appkeys import SOUNDPI
from .util import read_json, write_json_atomic

try:                     # QR-Code fürs Handy; ohne das Paket gibt es nur Name + Passwort als Text
    import segno
except ImportError:      # pragma: no cover - hängt von der Installation ab
    segno = None

if TYPE_CHECKING:
    from .core import Soundpi

log = logging.getLogger(__name__)

DEFAULT_HELPER = "sudo -n /opt/soundpi/scripts/wifi.sh"
MISSING = "NetworkManager fehlt"
DISABLED = "Netzverwaltung ist abgeschaltet (network.manage)"
HOTSPOT_NAME = "soundpi-hotspot"      # Profilname in NetworkManager (fest, siehe wifi.sh)
HOTSPOT_IP = "10.42.0.1"              # Adresse des Pi bei ipv4.method shared (wifi.sh setzt sie fest)
SCAN_IN_HOTSPOT = ("Während das eigene WLAN läuft, kann Soundpi keine Netze suchen – "
                   "Hotspot erst ausschalten")
QR_MISSING = "QR-Code nicht verfügbar"
# Lease-Dateien des dnsmasq, den NetworkManager für "shared" startet (Pfad je nach Version);
# für Tests über SOUNDPI_LEASES (Glob) umlenkbar.
LEASE_GLOBS = ("/var/lib/NetworkManager/dnsmasq-*.leases", "/run/nm-dnsmasq-*.leases",
               "/var/lib/misc/dnsmasq*.leases")

# Ohne NetworkManager wissen wir nichts – dann so tun, als sei alles in Ordnung
# (sonst würden Online-Quellen ausgegraut und Updates für immer ausgesetzt).
UNKNOWN_STATE = {"online": True, "metered": False, "kind": "unknown", "ssid": "", "signal": 0,
                 "connectivity": "unknown"}
OFFLINE_STATE = {"online": False, "metered": False, "kind": "none", "ssid": "", "signal": 0,
                 "connectivity": "none"}

# Geräteart laut `nmcli device status` -> Art für die Oberfläche; Reihenfolge = Vorrang
# (wie die Routen-Metrik von NetworkManager: Kabel vor WLAN vor Bluetooth).
KINDS = {"ethernet": "ethernet", "wifi": "wifi", "bt": "bluetooth", "bluetooth": "bluetooth"}
RANK = {"ethernet": 0, "wifi": 1, "bluetooth": 2}

WIFI_FIELDS = "ACTIVE,SIGNAL,SECURITY,SSID"

DEMO_STATE = {"online": True, "metered": False, "kind": "wifi", "ssid": "Heimnetz", "signal": 78,
              "connectivity": "full"}
DEMO_SAVED = [{"name": "Heimnetz", "ssid": "Heimnetz", "metered": False, "active": True},
              {"name": "Pixel 8", "ssid": "Pixel 8", "metered": True, "active": False}]
DEMO_SCAN = [{"ssid": "Heimnetz", "signal": 78, "secure": True},
             {"ssid": "Pixel 8", "signal": 64, "secure": True},
             {"ssid": "Nachbar 2,4 GHz", "signal": 31, "secure": True},
             {"ssid": "Freifunk", "signal": 22, "secure": False}]

# Meldungen von nmcli/sudo (englisch, LC_ALL=C.UTF-8) -> kurze Texte fürs Display.
# Reihenfolge zählt: das Erste, was passt, gewinnt.
ERRORS: list[tuple[tuple[str, ...], str]] = [
    (("secrets were required", "no secrets", "802-11-wireless-security", "invalid passphrase",
      "wrong password", "password was not provided"), "Passwort falsch oder fehlt"),
    (("no network with ssid", "network could not be found", "ssid-not-found"), "Netz nicht gefunden"),
    (("ip configuration could not be reserved", "ip-config-unavailable"),
     "Verbunden, aber keine Adresse bekommen"),
    (("timeout", "timed out"), "Zeitüberschreitung beim Verbinden"),
    (("no wi-fi device", "no wifi device", "no suitable device", "device is not available",
      "no device found"), "Kein WLAN-Gerät gefunden"),
    (("is not running", "could not create nmclient"), "NetworkManager läuft nicht"),
    (("unknown connection", "cannot delete unknown"), "Dieses WLAN ist nicht gespeichert"),
    (("supplicant", "association", "disconnected by"), "Verbindung fehlgeschlagen (Passwort? Reichweite?)"),
    (("connection activation failed", "activation failed"),
     "Verbindung fehlgeschlagen (Passwort? Reichweite?)"),
    (("a password is required", "not in the sudoers", "not allowed to", "not authorized",
      "permission denied", "command not found", "no such file"),
     "Keine Berechtigung für WLAN-Einstellungen (Installation prüfen)"),
]


def split_terse(line: str) -> list[str]:
    """Eine Zeile aus `nmcli -t` in Felder zerlegen.

    nmcli trennt Felder mit ':' und maskiert ':' und '\\' in den Werten mit '\\' –
    ein WLAN darf beides im Namen haben.
    """
    fields: list[str] = []
    cur: list[str] = []
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == "\\" and i + 1 < len(line):
            cur.append(line[i + 1])
            i += 2
            continue
        if ch == ":":
            fields.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
        i += 1
    fields.append("".join(cur))
    return fields


def is_metered(value: str) -> bool:
    """Getaktet? nmcli meldet yes / no / unknown / "yes (guessed)"; D-Bus-Namen: guess-yes."""
    v = value.strip().lower()
    return v.startswith("yes") or v == "guess-yes"


def translate_error(code: int, text: str) -> str:
    """Fehlertext von wifi.sh/nmcli/sudo in eine kurze deutsche Meldung übersetzen."""
    for line in text.splitlines():
        if line.startswith("wifi.sh: "):      # eigene Meldungen des Helfers sind schon deutsch
            return line[len("wifi.sh: "):].strip()
    low = text.lower()
    for needles, message in ERRORS:
        if any(n in low for n in needles):
            return message
    if code in (3, 124):
        return "Zeitüberschreitung beim Verbinden"
    return "Das hat nicht geklappt"


def _control_chars(text: str) -> bool:
    return any(ord(c) < 32 or ord(c) == 127 for c in text)


def check_ssid(ssid: str) -> str:
    """Leer = gültig, sonst die Meldung fürs Display (1–32 Bytes, keine Steuerzeichen)."""
    if not isinstance(ssid, str) or not ssid or len(ssid.encode()) > 32 or _control_chars(ssid):
        return "Ungültiger Netzname"
    return ""


def check_password(password: str, required: bool = False) -> str:
    """WPA-Passwort: 8–63 Zeichen, keine Steuerzeichen.

    Beim Verbinden (required=False) darf es auch leer sein (offenes/gespeichertes Netz) oder
    64 Hex-Ziffern lang (fertiger PSK, nmcli nimmt das); das eigene WLAN braucht 8–63 Zeichen.
    """
    if not isinstance(password, str):
        return "Das Passwort enthält unerlaubte Zeichen"
    if not password:
        return "Das Passwort muss 8 bis 63 Zeichen haben" if required else ""
    if not 8 <= len(password.encode()) <= (63 if required else 64):
        return "Das Passwort muss 8 bis 63 Zeichen haben"
    if _control_chars(password):
        return "Das Passwort enthält unerlaubte Zeichen"
    return ""


def default_hotspot_password() -> str:
    """„soundpi-“ + vier Ziffern, stabil für dieses Gerät.

    Ohne eingetragenes Passwort soll nach jedem Neustart dasselbe gelten (es steht ja auf dem
    Display und im QR-Code, und das Handy merkt es sich). Deshalb wird es aus Rechnername,
    WLAN-MAC und machine-id abgeleitet statt ausgewürfelt – gleiche Hardware, gleiches Passwort;
    zwei Soundpis nebeneinander bekommen verschiedene.
    """
    parts = [socket.gethostname()]
    for path in sorted(glob.glob("/sys/class/net/wl*/address")) + ["/etc/machine-id"]:
        try:
            parts.append(Path(path).read_text().strip())
        except OSError:
            pass
    digest = hashlib.sha256("|".join(parts).encode()).hexdigest()
    return f"soundpi-{int(digest[:8], 16) % 10000:04d}"


def wifi_qr_text(ssid: str, password: str) -> str:
    """Inhalt des WLAN-QR-Codes (Android/iOS): WIFI:T:WPA;S:<ssid>;P:<pw>;; mit maskierten Sonderzeichen."""
    def esc(v: str) -> str:
        return "".join("\\" + c if c in '\\;,":' else c for c in v)
    if not password:
        return f"WIFI:T:nopass;S:{esc(ssid)};;"
    return f"WIFI:T:WPA;S:{esc(ssid)};P:{esc(password)};;"


def count_leases(pattern: str | None = None) -> int | None:
    """Verbundene Geräte im Hotspot aus den dnsmasq-Leases; None, wenn keine Datei lesbar ist."""
    patterns = [pattern] if pattern else list(LEASE_GLOBS)
    files = [f for pat in patterns for f in glob.glob(pat)]
    if not files:
        return None
    now = time.time()
    seen: set[str] = set()
    readable = False
    for f in files:
        try:
            text = Path(f).read_text()
        except OSError:
            continue
        readable = True
        for line in text.splitlines():
            fields = line.split()
            if len(fields) < 3:
                continue
            try:
                expires = int(fields[0])
            except ValueError:
                continue
            if expires == 0 or expires > now:     # 0 = unbegrenzt
                seen.add(fields[1])
    return len(seen) if readable else None


class Network:
    def __init__(self, app: "Soundpi"):
        self.app = app
        cfg = app.cfg.get("network", {})
        self.manage = bool(cfg.get("manage", True))
        self.poll = max(2.0, float(cfg.get("poll", 15)))
        self.demo = bool(app.demo)
        self.nmcli = os.environ.get("SOUNDPI_NMCLI", "nmcli")
        self.helper = shlex.split(os.environ.get("SOUNDPI_WIFI_CMD", DEFAULT_HELPER))
        self.problem: str | None = None if self.manage else DISABLED
        if self.manage and not self.demo and shutil.which(self.nmcli) is None:
            self.problem = MISSING
        self.state: dict = dict(DEMO_STATE if self.demo else UNKNOWN_STATE)
        self._demo_saved = [dict(s) for s in DEMO_SAVED]
        self._demo_uplink = ""             # Demo: Netz, das vor dem Hotspot verbunden war
        self._task: asyncio.Task | None = None
        self._fallback_task: asyncio.Task | None = None
        self._lock = asyncio.Lock()        # immer nur eine Änderung gleichzeitig
        self._active: tuple[str, str] = ("", "")   # (Gerät, Profil) der letzten Abfrage
        self._warned = False

        # Eigenes WLAN: Name/Passwort aus config.toml, überstimmt von <data_dir>/hotspot.json
        # (was am Display geändert wurde); leeres Passwort -> festes Geräte-Passwort.
        general = app.cfg.get("general", {})
        data_dir = getattr(app, "data_dir", None) or general.get("data_dir")
        self._hotspot_file: Path | None = Path(data_dir) / "hotspot.json" if data_dir else None
        self.hotspot_ssid = str(cfg.get("hotspot_ssid") or general.get("name") or "Soundpi")[:32]
        self.hotspot_password = str(cfg.get("hotspot_password") or "")
        self.hotspot_fallback = bool(cfg.get("hotspot_fallback", True))
        self.hotspot_fallback_after = max(10.0, float(cfg.get("hotspot_fallback_after", 90)))
        saved = read_json(self._hotspot_file, {}) if self._hotspot_file else {}
        if isinstance(saved, dict):
            if not check_ssid(saved.get("ssid", "")):
                self.hotspot_ssid = saved["ssid"]
            if isinstance(saved.get("password"), str) and not check_password(saved["password"], True):
                self.hotspot_password = saved["password"]
        if check_password(self.hotspot_password, True):
            self.hotspot_password = default_hotspot_password()
        self.hotspot_active = False
        self.hotspot_auto = False          # True = vom Rückfall eingeschaltet, nicht von Hand
        self._hotspot_clients: int | None = None
        # Oberfläche vom Handy erreichbar? Nur wenn der Core nicht bloß am Display lauscht.
        self._reachable = str(general.get("http_host", "127.0.0.1")) in ("0.0.0.0", "::", "")
        self._port = int(general.get("http_port", 8080))

    # -- Lebenszyklus --------------------------------------------------------------

    async def start(self) -> None:
        """Beobachtung starten. Wartet nicht auf nmcli, damit der Start des Dienstes nie hängt."""
        if self.demo or not self.manage:
            return
        self._task = asyncio.create_task(self._poll_loop())
        if self.hotspot_fallback:
            self._fallback_task = asyncio.create_task(self._fallback())

    async def stop(self) -> None:
        for name in ("_task", "_fallback_task"):
            task = getattr(self, name)
            if task:
                task.cancel()
                setattr(self, name, None)

    async def _fallback(self) -> None:
        """Nach dem Start ohne Netz geblieben? Dann eigenes WLAN aufspannen (einmalig).

        Ohne Router (Montage, Auto ohne Handy-Hotspot) wäre der Pi sonst unerreichbar: kein
        WLAN, keine Oberfläche vom Handy. Wartet `hotspot_fallback_after` Sekunden, damit ein
        langsam startender Router oder das Handy noch eine Chance haben.
        """
        try:
            await asyncio.sleep(self.hotspot_fallback_after)
            await self.refresh()
            if self.problem or self.hotspot_active or self.state["kind"] != "none":
                return
            log.info("Kein Netz nach %.0f s – eigenes WLAN „%s“ wird eingeschaltet",
                     self.hotspot_fallback_after, self.hotspot_ssid)
            ok, message = await self.hotspot_on(auto=True)
            if not ok:
                log.warning("Eigenes WLAN konnte nicht gestartet werden: %s", message)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - der Rückfall darf den Dienst nie stören
            log.warning("Rückfall auf eigenes WLAN fehlgeschlagen: %s", exc)

    async def _poll_loop(self) -> None:
        while True:
            try:
                await self.refresh()
            except Exception as exc:  # noqa: BLE001 - die Schleife darf nie sterben
                log.warning("Netzabfrage fehlgeschlagen: %s", exc)
            await asyncio.sleep(self.poll)

    # -- Zustand ---------------------------------------------------------------------

    def snapshot(self) -> dict | None:
        """Für state.network; None, wenn die Netzverwaltung abgeschaltet ist."""
        return {**self.state, "hotspot": self.hotspot_state()} if self.manage else None

    def hotspot_state(self) -> dict:
        return {"active": self.hotspot_active, "ssid": self.hotspot_ssid,
                "password": self.hotspot_password, "ip": HOTSPOT_IP,
                "url": f"http://{HOTSPOT_IP}:{self._port}", "reachable": self._reachable,
                "clients": self._hotspot_clients if self.hotspot_active else None,
                "auto": self.hotspot_active and self.hotspot_auto,
                "qr": segno is not None}

    @property
    def online(self) -> bool:
        return bool(self.state["online"])

    @property
    def metered(self) -> bool:
        return bool(self.state["metered"])

    async def _exec(self, argv: list[str], stdin: str | None = None,
                    timeout: float = 15.0) -> tuple[int, str, str]:
        env = {**os.environ, "LC_ALL": "C.UTF-8"}   # englische Meldungen, UTF-8 für Umlaute
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv, env=env,
                stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        except OSError as exc:
            return 127, "", str(exc)
        try:
            out, err = await asyncio.wait_for(
                proc.communicate(stdin.encode() if stdin is not None else None), timeout)
        except asyncio.TimeoutError:
            try:
                proc.kill()
            except (ProcessLookupError, PermissionError):
                pass   # sudo-Prozesse gehören root; wifi.sh begrenzt die Laufzeit selbst
            return 124, "", "timeout"
        return proc.returncode or 0, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")

    async def _nm(self, *args: str, timeout: float = 10.0) -> tuple[int, str, str]:
        return await self._exec([self.nmcli, *args], timeout=timeout)

    async def _helper(self, *args: str, stdin: str | None = None,
                      timeout: float = 30.0) -> tuple[int, str, str]:
        code, out, err = await self._exec([*self.helper, *args], stdin=stdin, timeout=timeout)
        if code != 0:
            # Nie die Standardeingabe protokollieren (Passwort)
            log.warning("wifi.sh %s: Code %s: %s", args[0], code, (err or out).strip()[:200])
        return code, out, err

    async def _read_state(self) -> dict:
        if shutil.which(self.nmcli) is None:
            self.problem = MISSING
            return dict(UNKNOWN_STATE)
        code, out, err = await self._nm("-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "status")
        if code != 0:
            if not self._warned:
                log.warning("nmcli antwortet nicht (%s) – Netzstatus unbekannt", (err or out).strip()[:120])
                self._warned = True
            self.problem = MISSING
            return dict(UNKNOWN_STATE)
        self.problem = None
        self._warned = False

        best: tuple[str, str, str] | None = None     # (Art, Gerät, Profil)
        hotspot = False
        for line in out.splitlines():
            f = split_terse(line)
            if len(f) < 4:
                continue
            kind = KINDS.get(f[1])
            if kind == "wifi" and f[3] == HOTSPOT_NAME:
                hotspot = True          # eigenes WLAN: das Funkmodul ist belegt, aber kein Internet
                continue
            if kind and f[2].startswith("connected") and (best is None or RANK[kind] < RANK[best[0]]):
                best = (kind, f[0], f[3])
        # Zur Sicherheit auch die aktiven Verbindungen fragen (Gerätestatus kann hinterherhinken)
        if not hotspot:
            code, out_act, _ = await self._nm("-t", "-f", "NAME,DEVICE,TYPE", "connection", "show", "--active")
            hotspot = code == 0 and any(split_terse(ln)[0] == HOTSPOT_NAME for ln in out_act.splitlines())
        if hotspot != self.hotspot_active:
            self.hotspot_active = hotspot
            if not hotspot:
                self.hotspot_auto = False
        self._hotspot_clients = count_leases(os.environ.get("SOUNDPI_LEASES")) if hotspot else None

        # Hat sich die Verbindung geändert oder waren wir offline, neu prüfen lassen;
        # sonst reicht der Wert, den NetworkManager ohnehin pflegt (spart Datenvolumen).
        active = (best[1], best[2]) if best else ("", "")
        connectivity = ""
        if best and (active != self._active or not self.state["online"]):
            code, out, _ = await self._nm("networking", "connectivity", "check", timeout=12.0)
            if code == 0:
                connectivity = out.strip()
        if not connectivity:
            code, out, _ = await self._nm("-t", "-f", "CONNECTIVITY", "general", "status")
            connectivity = out.strip() if code == 0 else "unknown"
        connectivity = (connectivity.splitlines() or ["unknown"])[0].strip() or "unknown"
        self._active = active

        if not best:
            return {**OFFLINE_STATE, "connectivity": connectivity}
        kind, device, profile = best
        state = {"online": True, "metered": False, "kind": kind, "ssid": "", "signal": 0,
                 "connectivity": connectivity}
        # "unknown" = NetworkManager prüft die Verbindung nicht -> verbunden gilt als online
        if connectivity in ("none", "limited", "portal"):
            state["online"] = False
        code, out, _ = await self._nm("-g", "GENERAL.METERED", "device", "show", device)
        if code == 0:
            state["metered"] = is_metered(out)
        if kind == "wifi":
            state["ssid"] = profile
            code, out, _ = await self._nm("-t", "-f", WIFI_FIELDS, "device", "wifi", "list",
                                          "ifname", device, "--rescan", "no")
            for row in self._parse_wifi(out if code == 0 else ""):
                if row["active"]:
                    state["ssid"], state["signal"] = row["ssid"], row["signal"]
                    break
        return state

    async def refresh(self) -> bool:
        """Zustand neu lesen; True, wenn sich etwas geändert hat (dann geht es an die Oberflächen)."""
        if self.demo or not self.manage:
            return False
        before = (self.hotspot_active, self._hotspot_clients)
        new = await self._read_state()
        if new == self.state:
            if before != (self.hotspot_active, self._hotspot_clients):
                self.app.changed()
                return True
            return False
        if new["kind"] != self.state["kind"] or new["metered"] != self.state["metered"] \
                or new["online"] != self.state["online"]:
            log.info("Netz: %s%s, %s%s", new["kind"], f" „{new['ssid']}“" if new["ssid"] else "",
                     "online" if new["online"] else "offline", ", getaktet" if new["metered"] else "")
        self.state = new
        self.app.changed()
        return True

    # -- Listen ------------------------------------------------------------------------

    @staticmethod
    def _parse_wifi(text: str) -> list[dict]:
        rows = []
        for line in text.splitlines():
            f = split_terse(line)
            if len(f) < 4:
                continue
            ssid = ":".join(f[3:])
            if not ssid:
                continue        # verstecktes Netz
            try:
                signal = max(0, min(100, int(f[1])))
            except ValueError:
                signal = 0
            rows.append({"ssid": ssid, "signal": signal, "secure": f[2].strip() not in ("", "--"),
                         "active": f[0].strip() in ("yes", "*")})
        return rows

    async def saved(self) -> list[dict]:
        """Gespeicherte WLANs: [{"name", "ssid", "metered", "active"}]."""
        if self.demo:
            return [dict(s) for s in self._demo_saved]
        if self.problem:
            return []
        code, out, _ = await self._helper("saved")
        if code != 0:
            return []
        rows = []
        for line in out.splitlines():
            f = split_terse(line)
            if len(f) < 5:
                continue
            active = f[1] == "yes"
            metered = f[2] == "yes"
            if active and self.state["kind"] == "wifi":
                metered = self.metered      # was gerade wirklich gilt (auch "geraten")
            rows.append({"name": f[3], "ssid": f[4] or f[3], "metered": metered, "active": active})
        rows.sort(key=lambda r: (not r["active"], r["name"].lower()))
        return rows

    def scan_blocked(self) -> str:
        """Meldung, wenn gerade nicht gesucht werden kann (ein Funkmodul: Hotspot ODER Suche)."""
        return SCAN_IN_HOTSPOT if self.hotspot_active else ""

    async def scan(self) -> list[dict]:
        """Sichtbare WLANs ohne Doppelte, stärkstes Signal zuerst (aktives ganz oben)."""
        if self.hotspot_active:
            return []
        if self.demo:
            known = {s["ssid"] for s in self._demo_saved}
            return [{**n, "saved": n["ssid"] in known, "active": n["ssid"] == self.state["ssid"]}
                    for n in DEMO_SCAN]
        async with self._lock:
            code, out, _ = await self._helper("scan", timeout=40.0)
        if code != 0:   # ohne Root-Helfer wenigstens die letzte bekannte Liste
            code, out, _ = await self._nm("-t", "-f", WIFI_FIELDS, "device", "wifi", "list",
                                          "--rescan", "no")
        known = {s["ssid"] for s in await self.saved()}
        nets: dict[str, dict] = {}
        for row in self._parse_wifi(out if code == 0 else ""):
            old = nets.get(row["ssid"])
            if old:
                old["signal"] = max(old["signal"], row["signal"])
                old["active"] = old["active"] or row["active"]
                old["secure"] = old["secure"] or row["secure"]
            else:
                nets[row["ssid"]] = {"ssid": row["ssid"], "signal": row["signal"],
                                     "secure": row["secure"], "saved": row["ssid"] in known,
                                     "active": row["active"]}
        return sorted(nets.values(), key=lambda n: (not n["active"], -n["signal"], n["ssid"].lower()))

    # -- Ändern (über den Root-Helfer) ---------------------------------------------------

    async def connect(self, ssid: str, password: str = "", metered: bool | None = None,
                      hidden: bool = False) -> tuple[bool, str]:
        if check_ssid(ssid):
            return False, check_ssid(ssid)
        if check_password(password):
            return False, check_password(password)
        if self.hotspot_active:
            return False, "Erst das eigene WLAN (Hotspot) ausschalten"
        if self.demo:
            self.state = {**DEMO_STATE, "ssid": ssid, "metered": bool(metered), "signal": 64}
            for s in self._demo_saved:
                s["active"] = False
            entry = next((s for s in self._demo_saved if s["ssid"] == ssid), None)
            if entry is None:
                entry = {"name": ssid, "ssid": ssid, "metered": bool(metered), "active": True}
                self._demo_saved.append(entry)
            entry["active"] = True
            if metered is not None:
                entry["metered"] = bool(metered)
            self.state["metered"] = entry["metered"]
            self.app.changed()
            return True, f"Verbunden mit {ssid}"
        if self.problem:
            return False, self.problem
        args = ["connect", ssid]
        if metered is not None:
            args.append("metered" if metered else "normal")
        if hidden:
            args.append("hidden")
        async with self._lock:
            # Das Passwort geht über die Standardeingabe – Argumente sind für alle Benutzer sichtbar
            code, out, err = await self._helper(*args, stdin=password + "\n", timeout=90.0)
        await self.refresh()
        if code == 0:
            return True, f"Verbunden mit {ssid}"
        return False, translate_error(code, err + "\n" + out)

    async def forget(self, name: str) -> tuple[bool, str]:
        if not name:
            return False, "Name fehlt"
        if self.demo:
            gone = next((s for s in self._demo_saved if s["name"] == name), None)
            if not gone:
                return False, "Dieses WLAN ist nicht gespeichert"
            self._demo_saved.remove(gone)
            if gone["active"]:
                self.state = dict(OFFLINE_STATE)
            self.app.changed()
            return True, f"{name} vergessen"
        if self.problem:
            return False, self.problem
        async with self._lock:
            code, out, err = await self._helper("forget", name)
        await self.refresh()
        if code == 0:
            return True, f"{name} vergessen"
        return False, translate_error(code, err + "\n" + out)

    async def set_metered(self, name: str, metered: bool) -> tuple[bool, str]:
        if not name:
            return False, "Name fehlt"
        text = "getaktet (Handy-Hotspot)" if metered else "nicht getaktet"
        if self.demo:
            entry = next((s for s in self._demo_saved if s["name"] == name), None)
            if not entry:
                return False, "Dieses WLAN ist nicht gespeichert"
            entry["metered"] = bool(metered)
            if entry["active"]:
                self.state["metered"] = bool(metered)
            self.app.changed()
            return True, f"{name}: {text}"
        if self.problem:
            return False, self.problem
        async with self._lock:
            code, out, err = await self._helper("metered", name, "yes" if metered else "no")
        await self.refresh()
        if code == 0:
            return True, f"{name}: {text}"
        return False, translate_error(code, err + "\n" + out)

    # -- Eigenes WLAN (Hotspot) ------------------------------------------------------------

    def set_hotspot_credentials(self, ssid: str | None, password: str | None) -> str:
        """Name/Passwort für diesen und spätere Starts merken (hotspot.json, nicht config.toml).

        Liefert eine Fehlermeldung oder "" (dann ist gespeichert).
        """
        if ssid is not None and check_ssid(ssid):
            return check_ssid(ssid)
        if password is not None and check_password(password, required=True):
            return check_password(password, required=True)
        if ssid is not None:
            self.hotspot_ssid = ssid
        if password is not None:
            self.hotspot_password = password
        if self._hotspot_file:
            try:
                write_json_atomic(self._hotspot_file,
                                  {"ssid": self.hotspot_ssid, "password": self.hotspot_password}, 0o600)
            except OSError as exc:
                log.warning("hotspot.json nicht geschrieben: %s", exc)
        return ""

    async def hotspot_on(self, auto: bool = False) -> tuple[bool, str]:
        if self.problem:
            return False, self.problem
        if self.demo:
            if not self.hotspot_active:       # Demo: welches Netz war verbunden? (für das Ausschalten)
                self._demo_uplink = next((s["ssid"] for s in self._demo_saved if s["active"]), "")
                for s in self._demo_saved:
                    s["active"] = False
            self.hotspot_active, self.hotspot_auto = True, auto
            self._hotspot_clients = 0
            self.state = dict(OFFLINE_STATE)
            self.app.changed()
            return True, f"Eigenes WLAN „{self.hotspot_ssid}“ läuft"
        async with self._lock:
            # Passwort über die Standardeingabe: sudo protokolliert Argumente im Journal
            code, out, err = await self._helper("hotspot", "on", self.hotspot_ssid,
                                                stdin=self.hotspot_password + "\n", timeout=90.0)
        if code == 0:
            self.hotspot_active, self.hotspot_auto = True, auto
        await self.refresh()
        if code == 0:
            self.hotspot_auto = auto          # refresh() setzt es nur beim Abschalten zurück
            self.app.changed()
            return True, f"Eigenes WLAN „{self.hotspot_ssid}“ läuft"
        return False, translate_error(code, err + "\n" + out)

    async def hotspot_off(self) -> tuple[bool, str]:
        if self.problem:
            return False, self.problem
        if self.demo:
            self.hotspot_active = self.hotspot_auto = False
            self._hotspot_clients = None
            active = next((s for s in self._demo_saved if s["ssid"] == self._demo_uplink), None)
            if active:
                active["active"] = True
            self.state = {**DEMO_STATE, "ssid": active["ssid"], "metered": active["metered"]} \
                if active else dict(OFFLINE_STATE)
            self.app.changed()
            return True, "Eigenes WLAN aus – verbindet sich wieder mit bekannten Netzen"
        async with self._lock:
            code, out, err = await self._helper("hotspot", "off", timeout=90.0)
        if code == 0:
            self.hotspot_active = self.hotspot_auto = False
        await self.refresh()
        if code == 0:
            self.app.changed()
            return True, "Eigenes WLAN aus – verbindet sich wieder mit bekannten Netzen"
        return False, translate_error(code, err + "\n" + out)


# ---------------------------------------------------------------------------------
# HTTP-Routen
# ---------------------------------------------------------------------------------

net_routes = web.RouteTableDef()


def _net(request) -> Network:
    return request.app[SOUNDPI].network


async def _json(request) -> dict:
    try:
        data = await request.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _result(ok: bool, message: str):
    return web.json_response({"ok": ok, "message": message})


@net_routes.get("/api/network")
async def network_get(request):
    net = _net(request)
    data: dict = {"state": net.snapshot(), "saved": await net.saved()}
    if net.problem:
        data.update(ok=False, message=net.problem)
    return web.json_response(data)


@net_routes.get("/api/network/scan")
async def network_scan(request):
    net = _net(request)
    if net.problem:
        return _result(False, net.problem)
    if net.scan_blocked():
        return _result(False, net.scan_blocked())
    return web.json_response(await net.scan())


@net_routes.post("/api/network/connect")
async def network_connect(request):
    data = await _json(request)
    ssid, password, metered = data.get("ssid"), data.get("password") or "", data.get("metered")
    if not isinstance(ssid, str) or not isinstance(password, str):
        return _result(False, "Ungültiger Netzname")
    return _result(*await _net(request).connect(ssid, password,
                                                None if metered is None else bool(metered),
                                                hidden=bool(data.get("hidden", False))))


@net_routes.post("/api/network/hotspot")
async def network_hotspot(request):
    """{"on": bool, "ssid"?: str, "password"?: str} – Name/Passwort gelten sofort und nach Neustart
    (hotspot.json); ohne "on" werden nur Name/Passwort geändert (bei laufendem Hotspot neu angewandt)."""
    net = _net(request)
    data = await _json(request)
    ssid, password, on = data.get("ssid"), data.get("password"), data.get("on")
    if ssid is not None and not isinstance(ssid, str):
        return _result(False, "Ungültiger Netzname")
    if password is not None and not isinstance(password, str):
        return _result(False, "Das Passwort enthält unerlaubte Zeichen")
    if ssid is not None or password is not None:
        error = net.set_hotspot_credentials(ssid, password)
        if error:
            return _result(False, error)
    if on is None:
        if net.hotspot_active:                   # neue Daten sofort anwenden
            ok, message = await net.hotspot_on(auto=net.hotspot_auto)
        else:
            ok, message = True, "Name und Passwort gespeichert"
    elif on:
        ok, message = await net.hotspot_on()
    else:
        ok, message = await net.hotspot_off()
    return web.json_response({"ok": ok, "message": message, "hotspot": net.hotspot_state()})


@net_routes.get("/api/network/hotspot/qr.svg")
async def network_hotspot_qr(request):
    """WLAN-QR-Code (Kamera-App am Handy verbindet direkt). Ohne das Paket segno: 404."""
    net = _net(request)
    if segno is None or not net.manage:
        return web.Response(status=404, text=QR_MISSING)
    qr = segno.make(wifi_qr_text(net.hotspot_ssid, net.hotspot_password), error="m")
    buf = io.BytesIO()
    # save() statt svg_inline(): nur so steht xmlns drin, das <img src> für SVG braucht
    qr.save(buf, kind="svg", scale=6, border=2, dark="#000", light="#fff", xmldecl=True)
    return web.Response(body=buf.getvalue(), content_type="image/svg+xml",
                        headers={"Cache-Control": "no-store"})


@net_routes.post("/api/network/forget")
async def network_forget(request):
    name = (await _json(request)).get("name")
    return _result(*await _net(request).forget(name if isinstance(name, str) else ""))


@net_routes.post("/api/network/metered")
async def network_metered(request):
    data = await _json(request)
    name = data.get("name")
    return _result(*await _net(request).set_metered(name if isinstance(name, str) else "",
                                                    bool(data.get("metered", True))))
