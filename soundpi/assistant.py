"""Führt erkannte Sprachbefehle aus und formuliert die Antwort."""

from __future__ import annotations

import asyncio
import datetime as dt
import itertools
import logging
import time
from typing import TYPE_CHECKING

from .intents import HELP_TEXT, Intent, parse

if TYPE_CHECKING:
    from .core import Soundpi

log = logging.getLogger(__name__)

WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
          "September", "Oktober", "November", "Dezember"]
WMO = {
    0: "klar", 1: "überwiegend klar", 2: "teils bewölkt", 3: "bedeckt", 45: "neblig", 48: "neblig",
    51: "leichter Nieselregen", 53: "Nieselregen", 55: "starker Nieselregen",
    61: "leichter Regen", 63: "Regen", 65: "starker Regen", 66: "gefrierender Regen",
    67: "gefrierender Regen", 71: "leichter Schneefall", 73: "Schneefall", 75: "starker Schneefall",
    77: "Schneegriesel", 80: "Regenschauer", 81: "Regenschauer", 82: "heftige Regenschauer",
    85: "Schneeschauer", 86: "Schneeschauer", 95: "Gewitter", 96: "Gewitter mit Hagel",
    99: "Gewitter mit Hagel",
}


def say_duration(seconds: int) -> str:
    seconds = int(round(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append("eine Stunde" if h == 1 else f"{h} Stunden")
    if m:
        parts.append("eine Minute" if m == 1 else f"{m} Minuten")
    if s and not h:
        parts.append("eine Sekunde" if s == 1 else f"{s} Sekunden")
    if not parts:
        return "null Sekunden"
    return " und ".join(parts) if len(parts) <= 2 else ", ".join(parts[:-1]) + " und " + parts[-1]


class Timers:
    def __init__(self, app: "Soundpi"):
        self.app = app
        self.items: dict[int, dict] = {}
        self._ids = itertools.count(1)

    def add(self, seconds: int, label: str = "") -> dict:
        tid = next(self._ids)
        timer = {"id": tid, "seconds": seconds, "ends_at": time.time() + seconds,
                 "label": label or say_duration(seconds)}
        timer["task"] = asyncio.create_task(self._run(tid, seconds))
        self.items[tid] = timer
        self.app.changed()
        return timer

    async def _run(self, tid: int, seconds: int) -> None:
        await asyncio.sleep(seconds)
        timer = self.items.pop(tid, None)
        self.app.changed()
        if timer:
            await self.app.ring(f"Der Timer über {timer['label']} ist abgelaufen.")

    def cancel(self, tid: int | None = None) -> int:
        ids = [tid] if tid else list(self.items)
        n = 0
        for i in ids:
            t = self.items.pop(i, None)
            if t:
                t["task"].cancel()
                n += 1
        self.app.changed()
        return n

    def snapshot(self) -> list[dict]:
        return [{k: v for k, v in t.items() if k != "task"} for t in self.items.values()]


class Assistant:
    def __init__(self, app: "Soundpi"):
        self.app = app
        self._weather_cache: tuple[float, dict] | None = None

    async def handle(self, text: str, alt: str = "") -> tuple[Intent, str]:
        intent = parse(text)
        if alt:
            # Zweiter Erkenner (nur Befehlswörter + Sender) ist bei kurzen Befehlen genauer
            second = parse(alt)
            if intent.name in ("unknown", "none") and second.name not in ("unknown", "none"):
                intent = second
            elif intent.name.startswith("play_") and second.name.startswith("play_"):
                find = self.app.player.find_station
                if find(second.slots.get("query", ""), 0.8) and \
                        not find(intent.slots.get("query", ""), 0.8):
                    intent = second
        log.info("Befehl %r / %r -> %s %s", text, alt, intent.name, intent.slots)
        handler = getattr(self, f"_i_{intent.name}", None)
        try:
            reply = await handler(**intent.slots) if handler else "Das habe ich leider nicht verstanden."
        except Exception:  # noqa: BLE001 - Assistent darf nicht abstürzen
            log.exception("Fehler bei %s", intent.name)
            reply = "Da ist leider etwas schiefgegangen."
        return intent, reply

    # -- Transport ------------------------------------------------------------

    async def _i_none(self) -> str:
        return ""

    async def _i_unknown(self) -> str:
        return "Das habe ich leider nicht verstanden."

    async def _i_pause(self) -> str:
        if self.app.speaker.stop_alarm():
            return ""
        if not self.app.player.is_playing():
            return ""
        if await self.app.player.command("pause"):
            return ""
        return "Spotify steuerst du bitte direkt in der Spotify-App."

    async def _i_resume(self) -> str:
        return "" if await self.app.player.command("play") else "Hier gibt es gerade nichts fortzusetzen."

    async def _i_next(self) -> str:
        if await self.app.player.command("next"):
            return ""
        return "Zum nächsten Titel kann ich hier leider nicht springen."

    async def _i_prev(self) -> str:
        if await self.app.player.command("prev"):
            return ""
        return "Zurückspringen geht hier leider nicht."

    # -- Lautstärke -------------------------------------------------------------

    async def _i_volume_set(self, value: int) -> str:
        await self.app.set_volume(value)
        return ""

    async def _i_volume_change(self, steps: int) -> str:
        await self.app.set_volume(self.app.mixer.volume + steps * self.app.cfg["audio"]["volume_step"])
        return ""

    async def _i_volume_status(self) -> str:
        return f"Die Lautstärke steht auf {self.app.mixer.volume} Prozent."

    async def _i_mute(self) -> str:
        await self.app.mixer.set_muted(True)
        self.app.changed()
        return ""

    async def _i_unmute(self) -> str:
        await self.app.mixer.set_muted(False)
        self.app.changed()
        return ""

    # -- Abspielen ---------------------------------------------------------------

    async def _i_play_library(self) -> str:
        lib = self.app.player.library
        if not lib or not lib.connected:
            return "Die Musikbibliothek ist gerade nicht erreichbar."
        if await lib.play_library(shuffle=True):
            return "Okay, ich spiele deine Musik."
        return "In deiner Musikbibliothek habe ich noch keine Lieder gefunden."

    async def _i_play_radio(self, query: str) -> str:
        player = self.app.player
        if not player.stations:
            return "Es sind keine Radiosender eingerichtet."
        station = player.find_station(query) if query else None
        if query and not station:
            return f"Den Sender {query} kenne ich leider nicht."
        station = station or self.app.last_station or player.stations[0]
        return await self._start_station(station)

    async def _start_station(self, station: dict) -> str:
        if await self.app.player.play_station(station):
            self.app.last_station = station
            return f"Hier ist {station['name']}."
        return "Das Radio ist gerade nicht erreichbar."

    async def _i_play_playlist(self, query: str) -> str:
        lib = self.app.player.library
        if not lib or not lib.connected:
            return "Die Musikbibliothek ist gerade nicht erreichbar."
        import difflib
        names = await lib.playlists()
        match = difflib.get_close_matches(query, [n.lower() for n in names], n=1, cutoff=0.5)
        if not match:
            return f"Eine Playlist {query} habe ich nicht gefunden."
        name = next(n for n in names if n.lower() == match[0])
        await lib.play_library(playlist=name)
        return f"Ich spiele die Playlist {name}."

    async def _i_play_query(self, query: str, service: str | None = None) -> str:
        """Reihenfolge: Radiosender (genau) -> eigene Musik -> Streaming -> Sender (ähnlich)."""
        from .sources.music_assistant import SERVICE_LABELS
        player = self.app.player
        ma = self.app.streaming
        if service:
            label = SERVICE_LABELS.get(service, service)
            if not ma or not ma.connected:
                return f"{label} ist über Music Assistant noch nicht eingerichtet."
            found = await ma.search_and_play(query, service)
            return f"Ich spiele {found} auf {label}." if found else \
                f"Auf {label} habe ich zu {query} nichts gefunden."
        station = player.find_station(query, cutoff=0.8)
        if station:
            return await self._start_station(station)
        lib = player.library
        if lib and lib.connected:
            found = await lib.search_and_play(query)
            if found:
                return f"Ich spiele {found}."
        if ma and ma.connected:
            found = await ma.search_and_play(query)
            if found:
                label = ma.extra.get("service_label")
                return f"Ich spiele {found}" + (f" von {label}." if label and label != "Musik" else ".")
        station = player.find_station(query, cutoff=0.55)
        if station:
            return await self._start_station(station)
        return f"Zu {query} habe ich leider nichts gefunden."

    # -- Bluetooth ------------------------------------------------------------------

    async def _i_wishes(self, on: bool = True) -> str:
        w = self.app.wishes
        w.update_settings({"enabled": on})
        if not on:
            return "Die Wunschbox ist zu."
        b = w.brief()
        return "Die Wunschbox ist offen" + (f", {b['open']} Wünsche warten." if b["open"] else ". Der QR-Code steht auf dem Beamer.")

    async def _i_wish_queue(self) -> str:
        try:
            item = await self.app.wishes.queue_next()
        except ValueError as exc:
            return f"Einreihen hat nicht geklappt: {exc}"
        if not item:
            return "Kein offener Wunsch mit passendem Titel."
        m = (item.get("matches") or [{}])[0]
        who = f" von {item['name']}" if item.get("name") else ""
        return f"Eingereiht: {m.get('title') or item['text']}{who}."

    async def _i_party(self, on: bool = True) -> str:
        snap = await self.app.party.set(on)
        if not on:
            return "Party-Modus aus, alles wie vorher."
        parts = ["Beamer auf Party"]
        if snap["autodj"].get("on"):
            parts.append("Auto-DJ an")
        parts.append("Wunschbox offen")
        return "Party-Modus an: " + ", ".join(parts) + "."

    async def _i_karaoke(self, on: bool = True) -> str:
        try:
            await self.app.sidecar.set_karaoke(on)
        except ValueError:
            return "Für diesen Titel habe ich keine Karaoke-Fassung." if on else "Es läuft gerade kein Karaoke."
        except (ConnectionError, OSError):
            return "Die Musik ist gerade nicht erreichbar."
        return "Gesang ist raus, der Text läuft auf dem Beamer." if on else "Gesang ist wieder drin."

    async def _i_bt_pair(self) -> str:
        bt = self.app.bluetooth
        if not bt or not bt.connected:
            return "Bluetooth ist nicht verfügbar."
        await bt.set_pairing(True)
        return (f"Bluetooth ist für {bt.pair_timeout // 60} Minuten sichtbar. "
                f"Wähle am Handy {bt.name}.")

    async def _i_bt_disconnect(self) -> str:
        bt = self.app.bluetooth
        if not bt or not bt.connected or not bt.info()["devices"]:
            return "Es ist kein Bluetooth-Gerät verbunden."
        await bt.disconnect()
        return "Bluetooth getrennt."

    # -- Telefonat (Freisprechen) --------------------------------------------------

    def _call(self):
        hf = getattr(self.app, "handsfree", None)
        if hf is None or not hf.snapshot().get("available"):
            return None
        return hf

    async def _i_call_answer(self) -> str:
        hf = self._call()
        if hf is None:
            return "Es ist kein Handy zum Telefonieren verbunden."
        try:
            await hf.answer()
        except ValueError as exc:   # CallError
            return str(exc)
        return ""   # keine Sprachausgabe ins Gespräch hinein

    async def _i_call_hangup(self) -> str:
        hf = self._call()
        if hf is None:
            return "Es läuft kein Telefonat."
        try:
            await hf.hangup()
        except ValueError as exc:
            return str(exc)
        return "Aufgelegt."

    async def _i_call_redial(self) -> str:
        hf = self._call()
        if hf is None:
            return "Es ist kein Handy zum Telefonieren verbunden."
        try:
            await hf.redial()
        except ValueError as exc:
            return str(exc)
        return "Ich rufe die letzte Nummer an."

    # -- Info ---------------------------------------------------------------------

    async def _i_now_playing(self) -> str:
        s = self.app.player.snapshot()
        if s["status"] == "stop" or not s.get("title"):
            return "Gerade läuft nichts."
        if s.get("kind") == "radio":
            what = f"{s['title']} von {s['artist']}" if s.get("artist") else s["title"]
            return f"Auf {s.get('station', 'dem Radio')} läuft {what}."
        return f"Das ist {s['title']}" + (f" von {s['artist']}." if s.get("artist") else ".")

    async def _i_time(self) -> str:
        now = dt.datetime.now()
        return f"Es ist {now.hour} Uhr {now.minute:d}." if now.minute else f"Es ist {now.hour} Uhr."

    async def _i_date(self) -> str:
        d = dt.date.today()
        return f"Heute ist {WEEKDAYS[d.weekday()]}, der {d.day}. {MONTHS[d.month - 1]}."

    async def _i_help(self) -> str:
        return HELP_TEXT

    async def _i_weather(self, day: str = "heute") -> str:
        w = self.app.cfg["weather"]
        if not w.get("enabled"):
            return "Die Wettervorhersage ist nicht eingerichtet."
        data = await self.weather()
        if not data:
            return "Ich kann das Wetter gerade nicht abrufen."
        place = w.get("place", "")
        daily = data["daily"]
        idx = 1 if day == "morgen" else 0
        desc = WMO.get(daily["weather_code"][idx], "wechselhaft")
        tmax, tmin = round(daily["temperature_2m_max"][idx]), round(daily["temperature_2m_min"][idx])
        if idx == 0:
            cur = round(data["current"]["temperature_2m"])
            return (f"In {place} ist es gerade {cur} Grad und {WMO.get(data['current']['weather_code'], desc)}. "
                    f"Heute bis {tmax} Grad, nachts {tmin} Grad.")
        return f"Morgen in {place}: {desc}, zwischen {tmin} und {tmax} Grad."

    async def weather(self) -> dict | None:
        if self._weather_cache and time.time() - self._weather_cache[0] < 900:
            return self._weather_cache[1]
        w = self.app.cfg["weather"]
        params = {
            "latitude": w["latitude"], "longitude": w["longitude"], "timezone": "auto",
            "current": "temperature_2m,weather_code",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min", "forecast_days": 2,
        }
        try:
            async with self.app.http.get("https://api.open-meteo.com/v1/forecast", params=params,
                                         timeout=8) as resp:
                data = await resp.json()
            self._weather_cache = (time.time(), data)
            return data
        except Exception as exc:  # noqa: BLE001
            log.warning("Wetter: %s", exc)
            return None

    # -- Timer ------------------------------------------------------------------------

    async def _i_timer_set(self, seconds: int) -> str:
        if seconds > 24 * 3600:
            return "Timer gehen höchstens 24 Stunden."
        self.app.timers.add(seconds)
        return f"Timer für {say_duration(seconds)} läuft."

    async def _i_timer_cancel(self) -> str:
        if self.app.speaker.stop_alarm():
            return ""
        n = self.app.timers.cancel()
        return "Kein Timer aktiv." if not n else ("Timer gelöscht." if n == 1 else f"{n} Timer gelöscht.")

    async def _i_timer_status(self) -> str:
        items = sorted(self.app.timers.items.values(), key=lambda t: t["ends_at"])
        if not items:
            return "Es läuft gerade kein Timer."
        left = say_duration(items[0]["ends_at"] - time.time())
        return f"Noch {left}." if len(items) == 1 else f"{len(items)} Timer, der nächste in {left}."
