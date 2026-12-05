"""Netz: WLAN/Hotspot über NetworkManager (nmcli).

Im Auto kommt das Internet vom Handy-Hotspot. Dieses Modul
- beobachtet den Zustand (online?, getaktet?, welches WLAN, Signal) und meldet Änderungen
  an die Oberflächen (state.network),
- sucht Netze, verbindet, vergisst und markiert Profile als getaktet.

Lesen darf der Dienst selbst (nmcli als Benutzer soundpi, alle `network.poll` Sekunden).
Alles, was etwas ändert, läuft über den Root-Helfer `scripts/wifi.sh` (sudo, feste Verben).
Das WLAN-Passwort geht dabei über die Standardeingabe, nie als Argument.
"""

from __future__ import annotations

import asyncio
import logging
import os
import shlex
import shutil
from typing import TYPE_CHECKING

from aiohttp import web

from .appkeys import SOUNDPI

if TYPE_CHECKING:
    from .core import Soundpi

log = logging.getLogger(__name__)

DEFAULT_HELPER = "sudo -n /opt/soundpi/scripts/wifi.sh"
MISSING = "NetworkManager fehlt"
DISABLED = "Netzverwaltung ist abgeschaltet (network.manage)"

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
    (("no wi-fi device", "no wifi device"), "Kein WLAN-Gerät gefunden"),
    (("is not running", "could not create nmclient"), "NetworkManager läuft nicht"),
    (("unknown connection", "cannot delete unknown"), "Dieses WLAN ist nicht gespeichert"),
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
        self._task: asyncio.Task | None = None
        self._lock = asyncio.Lock()        # immer nur eine Änderung gleichzeitig
        self._active: tuple[str, str] = ("", "")   # (Gerät, Profil) der letzten Abfrage
        self._warned = False

    # -- Lebenszyklus --------------------------------------------------------------

    async def start(self) -> None:
        """Beobachtung starten. Wartet nicht auf nmcli, damit der Start des Dienstes nie hängt."""
        if self.demo or not self.manage:
            return
        self._task = asyncio.create_task(self._poll_loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            self._task = None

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
        return dict(self.state) if self.manage else None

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
        for line in out.splitlines():
            f = split_terse(line)
            if len(f) < 4:
                continue
            kind = KINDS.get(f[1])
            if kind and f[2].startswith("connected") and (best is None or RANK[kind] < RANK[best[0]]):
                best = (kind, f[0], f[3])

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
        new = await self._read_state()
        if new == self.state:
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

    async def scan(self) -> list[dict]:
        """Sichtbare WLANs ohne Doppelte, stärkstes Signal zuerst (aktives ganz oben)."""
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

    async def connect(self, ssid: str, password: str = "", metered: bool | None = None) -> tuple[bool, str]:
        if not ssid or len(ssid.encode()) > 32 or any(ord(c) < 32 or ord(c) == 127 for c in ssid):
            return False, "Ungültiger Netzname"
        if password and not 8 <= len(password.encode()) <= 64:
            return False, "Das Passwort muss 8 bis 63 Zeichen haben"
        if any(ord(c) < 32 or ord(c) == 127 for c in password):
            return False, "Das Passwort enthält unerlaubte Zeichen"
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
    return web.json_response(await net.scan())


@net_routes.post("/api/network/connect")
async def network_connect(request):
    data = await _json(request)
    ssid, password, metered = data.get("ssid"), data.get("password") or "", data.get("metered")
    if not isinstance(ssid, str) or not isinstance(password, str):
        return _result(False, "Ungültiger Netzname")
    return _result(*await _net(request).connect(ssid, password,
                                                None if metered is None else bool(metered)))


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
