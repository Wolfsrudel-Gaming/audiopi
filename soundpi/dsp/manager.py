"""Dsp: Zustand und Steuerung des Klangprozessors. DspMixer: Lautstärke über den Main-Fader.

Ablauf einer Änderung (update, load_preset, reset, import_rew, set_hw, load_system):

    Einstellungen prüfen/klemmen -> CamillaDSP-Konfiguration bauen -> schema.check (nur eine
    gültige Konfiguration wird übernommen) -> (entprellt, höchstens ~5-mal pro Sekunde) dsp.json
    speichern -> Konfigdatei schreiben -> SetConfigJson

Mess-Modus (measure_begin/measure_end, für soundpi.measure): eine Mess-Konfiguration (build.
measure_config) ersetzt vorübergehend die normale, der Main-Fader steht fest auf dem Messpegel.
Solange gemessen wird, gehen weder Lautstärke noch Einstellungs-Änderungen an CamillaDSP – sie
werden gemerkt und nach measure_end angewendet.

Beide Dateien werden in einem Zug ersetzt (write_atomic): Im Auto kann der Strom jederzeit weg
sein, und CamillaDSP liest die Konfigdatei beim nächsten Start – noch bevor soundpi-core läuft.
"""

from __future__ import annotations

import asyncio
import copy
import logging
import time
from pathlib import Path

from ..audio import run
from ..util import write_atomic
from . import build, model, response, rew, schema
from .client import CamillaClient, DspError
from .signals import TestSignals

log = logging.getLogger(__name__)

POLL_SECONDS = 2.0
# CamillaDSP nimmt Konfig-Änderungen über eine Warteschlange mit 10 Plätzen an
# (crossbeam_channel::bounded(10) in src/bin.rs); mehr als ~5 pro Sekunde schicken wir nie.
MIN_SEND_INTERVAL = 0.2
# Ab diesen Sprüngen wird beim Umschalten kurz stumm geschaltet (siehe Dsp._send)
BIG_BIQUAD_STEP_DB = 3.0
BIG_GAIN_STEP_DB = 6.0
SETTLE_SECONDS = 0.12
# Rate-Adjust regelt höchstens +-0,5 % (clamp in src/utils/rate_controller.rs)
RATE_LOW, RATE_HIGH = 0.9951, 1.0049
STUCK_SECONDS = 60.0
RESTART_COOLDOWN = 300.0
# Vor dem Umschalten der Hardware (Karte, Layout, Quelle) nie lauter als so viel Prozent
SWITCH_MAX_PERCENT = 30
MEASURE_MIN_DB = -100.0


class Dsp:
    """Klangprozessor. Braucht von `app` nur: cfg, data_dir, demo, changed(), is_playing()
    (und optional mixer mit volume/set_volume, um vor dem Umschalten leiser zu drehen).

    Der Konstruktor wirft nie: lässt sich aus den Einstellungen keine gültige Konfiguration
    bauen, steht die Ursache in snapshot()["problem"], `available` ist False und es wird mit
    dem nächstbesten Rückfall (Standard-Hardware, Standard-Einstellungen) weitergearbeitet.
    """

    def __init__(self, app):
        self.app = app
        self.demo = bool(getattr(app, "demo", False))
        self.cfg = dict(app.cfg["dsp"])
        self.problem = ""
        self.data_dir = Path(getattr(app, "data_dir", None) or app.cfg["general"]["data_dir"])
        self.settings_path = self.data_dir / "dsp.json"
        self.config_path = Path(self.cfg.get("config_file") or (self.data_dir / "camilladsp.yml"))
        self.presets = model.Presets(self.data_dir / "dsp-presets.json")
        self.systems = model.Systems(self.data_dir / "dsp-systems.json")
        self.settings: dict = model.defaults()
        self.hw: dict = {}
        self.conf: dict | None = None
        # Ausgang vorübergehend umgeleitet (Bluetooth-Lautsprecher, siehe set_output_override):
        # wird nie in die dsp.json geschrieben, wohl aber in die CamillaDSP-Konfigdatei
        self._out_override: dict | None = None
        try:
            self.presets.load()
            self.systems.load()
            self.settings = model.load(self.settings_path, self.cfg)
        except Exception as exc:  # noqa: BLE001 - kaputte Dateien dürfen den Start nicht verhindern
            log.exception("Klang-Einstellungen nicht lesbar")
            self.problem = f"Einstellungen nicht lesbar: {exc}"
        self._build_initial()
        self.signals = TestSignals(app.cfg, self.data_dir, self.demo, on_change=app.changed)
        self.client: CamillaClient | None = None

        # Zustand für die Oberfläche
        self.available = self.demo and self.conf is not None
        self.state = "Running" if self.demo else "offline"
        self.version = "demo" if self.demo else ""
        self.clipped = 0            # GetClippedSamples: Übersteuerungen am Ausgang
        self.limited = 0            # Abfragen mit Spitzenpegel an der Limiter-Schwelle (siehe _poll)
        self.rate_adjust: float | None = None
        self.buffer_level: int | None = None
        self.peak_db: float | None = None
        self.restarts = 0
        self.last_error = ""

        # Main-Fader: Zielwerte (setzt der DspMixer). None = noch nicht festgelegt.
        self.volume_db: float | None = None
        self.speed_db = 0.0
        self.main_mute = False
        self._sent_volume: float | None = None
        self._sent_mute: bool | None = None

        self._response: dict | None = None
        self._sent_conf: dict | None = None
        self._file_text: str | None = None
        self._dirty = False
        self._want_mute = False
        self._config_muting = False
        self._last_flush = 0.0
        self._flush_task: asyncio.Task | None = None
        self._run_task: asyncio.Task | None = None
        self._stuck_since: float | None = None
        self._restart_pending = False
        self._last_restart = 0.0

        # Mess-Modus
        self._measuring = False
        self._measure_conf: dict | None = None
        self._measure_level = 0.0
        self._measure_saved: tuple[float | None, bool] | None = None


    def _effective(self, settings: dict) -> dict:
        """Einstellungen, wie sie gebaut werden: mit umgeleitetem Ausgang statt der gespeicherten Karte."""
        if not self._out_override:
            return settings
        output = {**settings["hw"]["output"], **self._out_override, "map": []}
        return {**settings, "hw": {**settings["hw"], "output": output}}

    def _hw_of(self, settings: dict) -> dict:
        return build.effective_hw(self._effective(settings)["hw"], self.cfg)

    def _try_build(self, settings: dict) -> tuple[dict | None, str]:
        """(Konfiguration, "") oder (None, Fehlertext) – baut und prüft, wirft nie."""
        try:
            conf = build.build_config(self._effective(settings), self.cfg)
        except (ValueError, KeyError, TypeError) as exc:
            return None, str(exc)
        errors = schema.check(conf)
        if errors:
            return None, "erzeugte Konfiguration ungültig: " + "; ".join(errors[:3])
        return conf, ""

    def _build_initial(self) -> None:
        """Konfiguration beim Start bauen; bei Fehlern schrittweise auf Standardwerte zurückfallen."""
        conf, problem = self._try_build(self.settings)
        if conf is None:
            log.error("Klang-Einstellungen ergeben keine gültige Konfiguration (%s) – "
                      "nutze Standard-Hardware", problem)
            self.problem = problem
            # Hardware aus der dsp.json/config.toml verwerfen: Layout stereo, Quelle player,
            # Format/Kanäle wie in der config.toml (soweit gültig)
            safe_hw = model.validate_hw(self.settings["hw"], None)
            safe_hw.update(layout="stereo", source="player")
            if not safe_hw["output"]["device"]:
                safe_hw["output"]["device"] = str(self.cfg.get("playback_device") or "")
            fixed = model.validate({**self.settings, "hw": safe_hw})
            conf, second = self._try_build(fixed)
            if conf is None:
                fixed = model.validate({**model.defaults(), "hw": safe_hw})
                conf, second = self._try_build(fixed)
            if conf is not None:
                self.settings = fixed
            else:
                log.error("Auch die Standard-Einstellungen ergeben keine Konfiguration: %s", second)
        self.conf = conf
        self.hw = self._hw_of(self.settings) if conf is not None else model.hw_from_config(self.cfg)

    # -- Lebenszyklus -------------------------------------------------------------------

    async def start(self) -> None:
        if self.demo:
            return
        # Datei gleich abgleichen: CamillaDSP soll auch nach einem Update/Neustart ohne
        # soundpi-core mit den aktuellen Einstellungen anlaufen.
        if self.conf is not None:
            await asyncio.to_thread(self._write_config, self.conf)
        self.client = CamillaClient(self.cfg["url"])
        self._run_task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        await self.measure_end()
        if self._run_task is not None:
            self._run_task.cancel()
            try:
                await self._run_task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            self._run_task = None
        await self.signals.stop(notify=False)
        await self.flush()
        if self.client is not None:
            await self.client.close()

    # -- Zustand ------------------------------------------------------------------------

    @property
    def headroom_db(self) -> float:
        if self.conf is None:
            return 0.0
        return self.conf["filters"]["headroom"]["parameters"]["gain"]

    @property
    def layout(self) -> str:
        """Wirksames Layout (Alias front_sub bleibt, wie eingestellt)."""
        return self.hw.get("layout") or "stereo"

    def outputs(self) -> list[dict]:
        """Logische Ausgänge des Layouts: [{index, key, label, side, way, zone}]."""
        return build.channel_roles(self.layout)["outputs"]

    @staticmethod
    def layouts() -> list[dict]:
        return build.layouts()

    def snapshot(self) -> dict:
        """state.dsp laut API (plus layout, source, latency_ms, headroom_db, limited, test, problem)."""
        test = self.signals.status()
        return {
            "available": self.available,
            "state": self.state if self.available else "offline",
            "version": self.version,
            "preset": self.settings["preset"],
            "clipped": self.clipped,
            "loudness": self.settings["loudness"]["enabled"],
            "volume_db": None if self.volume_db is None else round(self.volume_db, 1),
            "speed_db": round(self.speed_db, 1),
            "layout": self.layout,
            "source": self.hw.get("source") or "player",
            "latency_ms": None if self.conf is None else build.latency_ms(self.conf),
            "headroom_db": self.headroom_db,
            "limited": self.limited,
            "test": test["signal"] if test else None,
            "measuring": self._measuring,
            "output_override": self._out_override is not None,
            "problem": self.problem,
        }

    def status(self) -> dict:
        """snapshot() plus Messwerte, die sich ständig ändern (nur für GET /api/dsp)."""
        return {**self.snapshot(), "rate_adjust": self.rate_adjust, "buffer_level": self.buffer_level,
                "peak_db": self.peak_db, "restarts": self.restarts, "error": self.last_error,
                "test_signal": self.signals.status()}

    def response(self) -> dict:
        """Frequenzgang `R` zum Zeichnen (wird je Einstellung nur einmal gerechnet)."""
        if self._response is None:
            if self.conf is None:
                zeros = [0.0] * len(response.FREQS)
                self._response = {"freqs": [round(f, 1) for f in response.FREQS], "left": zeros,
                                  "right": list(zeros), "headroom_db": 0.0}
            else:
                self._response = response.display(self.conf, self.headroom_db)
        return self._response

    # -- Ändern -------------------------------------------------------------------------

    async def update(self, partial: dict) -> dict:
        """Teil der Einstellungen ändern (tief zusammenführen, prüfen, anwenden, speichern)."""
        if not isinstance(partial, dict):
            raise ValueError("Einstellungen müssen ein Objekt sein")
        patch = {k: v for k, v in partial.items() if k != "preset"}
        new = model.validate(model.merge(self.settings, patch))
        new["preset"] = self.settings["preset"]
        if model.taste(new) != model.taste(self.settings):
            new["preset"] = ""      # von Hand verändert
        return self._commit(new)

    async def load_preset(self, name: str) -> dict:
        """Preset laden – nur eq, bass, treble, loudness. KeyError, wenn es das Preset nicht gibt."""
        values = self.presets.get(name)
        if values is None:
            raise KeyError(name)
        new = model.validate(model.merge(self.settings, values))
        new["preset"] = name
        return self._commit(new, mute=True)

    async def save_preset(self, name: str) -> str:
        """Aktuellen Geschmacks-EQ als eigenes Preset speichern. ValueError bei ungültigem Namen."""
        name = self.presets.save_user(name, self.settings)
        self.settings = {**self.settings, "preset": name}
        self._schedule()
        self.app.changed()
        return name

    async def delete_preset(self, name: str) -> None:
        """Eigenes Preset löschen (KeyError: unbekannt, ValueError: eingebaut)."""
        self.presets.delete_user(name)
        if self.settings["preset"] == name:
            self.settings = {**self.settings, "preset": ""}
            self._schedule()
        self.app.changed()

    async def reset(self, what: str) -> dict:
        """"eq" = Geschmacks-EQ, "car" = Fahrzeugkorrektur/Weichen/Laufzeit/Pegel, "all" = alles."""
        base = model.defaults()
        if what == "eq":
            new = {**self.settings, **model.taste(base), "preset": base["preset"]}
        elif what == "car":
            new = {**self.settings, **{k: base[k] for k in model.CAR_KEYS}}
        elif what == "all":
            new = base
        else:
            raise ValueError("what muss eq, car oder all sein")
        return self._commit(model.validate(new), mute=True)

    async def import_rew(self, text: str, channel: str = "both") -> tuple[int, list[str]]:
        """REW-Filterliste in die Fahrzeugkorrektur übernehmen -> (Anzahl, Meldungen).

        Ersetzt die vorhandenen Einträge desselben Kanals; die der anderen Kanäle bleiben.
        """
        if channel not in model.PEQ_CHANNELS:
            raise ValueError("channel muss both, left oder right sein")
        entries, notes = rew.parse(text, channel)
        if not entries:
            return 0, notes
        keep = [e for e in self.settings["peq"] if e["channel"] != channel]
        room = model.MAX_PEQ - len(keep)
        if len(entries) > room:
            notes.append(f"Nur {room} von {len(entries)} Filtern übernommen (höchstens {model.MAX_PEQ} insgesamt)")
            entries = entries[:room]
        new = model.validate({**self.settings, "peq": keep + entries})
        self._commit(new, mute=True)
        return len(entries), notes

    # -- Hardware und Systeme ---------------------------------------------------------------

    async def _lower_volume(self) -> None:
        """Vor dem Umschalten der Hardware auf höchstens SWITCH_MAX_PERCENT drehen."""
        mixer = getattr(self.app, "mixer", None)
        volume = getattr(mixer, "volume", None)
        if isinstance(volume, int) and volume > SWITCH_MAX_PERCENT and hasattr(mixer, "set_volume"):
            await mixer.set_volume(SWITCH_MAX_PERCENT)

    async def set_output_override(self, output: dict | None) -> None:
        """Ausgang vorübergehend umleiten (z. B. auf hw:Loopback,0,2 für einen Bluetooth-Lautsprecher).

        `output` = {"device", "format", "channels"} oder None (zurück auf die eingestellte Karte).
        Nicht gespeichert; nach einem Neustart setzt btout.py die Umleitung erneut.
        ValueError, wenn sich damit keine gültige Konfiguration bauen lässt (dann bleibt alles).
        """
        new = None
        if output:
            new = {"device": str(output.get("device") or ""), "format": str(output.get("format") or ""),
                   "channels": int(output.get("channels") or 2)}
            if not new["device"]:
                raise ValueError("Gerät für die Umleitung fehlt")
            if model.LAYOUTS.get(self.layout, 2) > new["channels"]:
                raise ValueError(f"Layout {self.layout} braucht mehr als {new['channels']} Kanäle – "
                                 "für Bluetooth erst auf Stereo umstellen")
        if new == self._out_override:
            return
        old = self._out_override
        self._out_override = new
        conf, problem = self._try_build(self.settings)
        if conf is None:
            self._out_override = old
            raise ValueError(problem)
        self.conf = conf
        self.hw = self._hw_of(self.settings)
        self.problem = ""
        self._response = None
        await self._lower_volume()
        self._schedule(mute=True)
        await self.flush()
        self.app.changed()

    @property
    def output_override(self) -> dict | None:
        return copy.deepcopy(self._out_override)

    async def set_hw(self, partial: dict) -> dict:
        """Hardware-Zuordnung ändern (Teil von hw): prüfen, bauen, leiser drehen, laden, speichern.

        ValueError, wenn sich daraus keine gültige Konfiguration bauen lässt – dann bleibt alles
        wie es war.
        """
        if not isinstance(partial, dict):
            raise ValueError("hw muss ein Objekt sein")
        merged = model.merge(self.settings["hw"], partial)
        new = model.validate({**self.settings, "hw": merged}, model.hw_from_config(self.cfg))
        return await self._switch(new)

    async def _switch(self, new: dict) -> dict:
        if new == self.settings:
            return copy.deepcopy(self.settings)
        conf, problem = self._try_build(new)
        if conf is None:
            raise ValueError(problem)
        await self._lower_volume()
        result = self._commit(new, mute=True, conf=conf)
        await self.flush()
        return result

    def save_system(self, name) -> str:
        """Aktuelle Anlage (hw, Weichen, Laufzeit, Pegel, PEQ ...) unter `name` speichern."""
        name = self.systems.save(name, self.settings)
        self.app.changed()
        return name

    async def load_system(self, name) -> dict:
        """Gespeicherte Anlage laden (KeyError: unbekannt, ValueError: ergibt keine Konfiguration)."""
        values = self.systems.get(name)
        if values is None:
            raise KeyError(name)
        new = model.validate({**self.settings, **values}, model.hw_from_config(self.cfg))
        return await self._switch(new)

    def delete_system(self, name) -> None:
        self.systems.delete(name)
        self.app.changed()

    # -- Mess-Haken (soundpi.measure) ---------------------------------------------------------

    async def measure_begin(self, target: str, reference: str | None = None, corrected: bool = False,
                            level_db: float = -30.0) -> None:
        """Mess-Konfiguration laden: Eingang A/links -> Referenz, B/rechts -> Ziel, Rest stumm.

        Weichen und Schutz-Hochpass des Ziels bleiben, Geschmacks-EQ/Loudness sind aus; mit
        corrected=True bleiben die Korrektur-PEQs des Ziels an. Der Main-Fader steht fest auf
        level_db. ValueError bei unbekanntem Ausgang, RuntimeError wenn CamillaDSP nicht erreichbar.
        """
        conf = build.measure_config(self.settings, self.cfg, target, reference, corrected)
        errors = schema.check(conf)
        if errors:
            raise ValueError("Mess-Konfiguration ungültig: " + "; ".join(errors[:3]))
        await self.flush()
        if not self._measuring:
            self._measure_saved = (self.volume_db, self.main_mute)
        self._measuring = True
        self._measure_conf = conf
        self._measure_level = max(MEASURE_MIN_DB, min(float(level_db), float(self.cfg.get("max_db", 0.0))))
        self.app.changed()
        if self.client is None or not self.available:
            if self.demo:
                return
            raise RuntimeError("CamillaDSP ist nicht erreichbar")
        try:
            self._config_muting = True
            await self.client.set_mute(True)
            self._sent_mute = True
            await asyncio.sleep(build.VOLUME_RAMP_MS / 1000.0 + 0.03)
            await self.client.set_volume(self._measure_level)
            self._sent_volume = self._measure_level
            await self._set_config(conf)
            await asyncio.sleep(SETTLE_SECONDS)
        except DspError as exc:
            self._offline(exc)
            raise RuntimeError(f"CamillaDSP nicht erreichbar: {exc}") from exc
        finally:
            self._config_muting = False
            if self.available:
                try:
                    await self.client.set_mute(False)
                    self._sent_mute = False
                except DspError as exc:
                    self._offline(exc)

    async def measure_end(self) -> None:
        """Normale Konfiguration und vorige Lautstärke wiederherstellen (idempotent, wirft nie)."""
        if not self._measuring:
            return
        self._measuring = False
        self._measure_conf = None
        self._sent_conf = None
        saved, self._measure_saved = self._measure_saved, None
        if saved is not None and self.volume_db is None:
            self.volume_db, self.main_mute = saved
        try:
            if self.client is not None and self.available and self.conf is not None:
                self._config_muting = True
                try:
                    await self.client.set_mute(True)
                    self._sent_mute = True
                    await asyncio.sleep(build.VOLUME_RAMP_MS / 1000.0 + 0.03)
                    await self._set_config(self.conf)
                    if self.volume_db is not None:
                        await self.client.set_volume(self.volume_db)
                        self._sent_volume = self.volume_db
                    await asyncio.sleep(SETTLE_SECONDS)
                finally:
                    self._config_muting = False
                    if self.available:
                        await self.client.set_mute(self.main_mute)
                        self._sent_mute = self.main_mute
        except DspError as exc:
            self._offline(exc)       # beim nächsten Verbinden geht die normale Konfig hinüber
        except Exception:  # noqa: BLE001
            log.exception("Mess-Modus konnte nicht sauber beendet werden")
        finally:
            if self._dirty:
                self._schedule()
            self.app.changed()

    async def reset_clipped(self) -> None:
        self.clipped = 0
        self.limited = 0
        if self.client is not None and self.available:
            try:
                await self.client.reset_clipped_samples()
            except DspError as exc:
                self._offline(exc)
        self.app.changed()

    async def test_signal(self, signal: str, freq=1000, level_db=-20.0) -> dict | None:
        """Testsignal starten oder mit "off" beenden. ValueError/RuntimeError bei Fehlern."""
        if signal == "off":
            await self.signals.stop()
            return None
        return await self.signals.play(signal, freq, level_db)

    def _commit(self, new: dict, mute: bool = False, conf: dict | None = None) -> dict:
        """Einstellungen übernehmen – nur, wenn daraus eine gültige Konfiguration wird (ValueError)."""
        if new != self.settings:
            if conf is None:
                conf, problem = self._try_build(new)
                if conf is None:
                    raise ValueError(problem)
            self.settings = new
            self.conf = conf
            self.hw = self._hw_of(new)
            self.problem = ""
            self._response = None
            self._schedule(mute)
            self.app.changed()
        return copy.deepcopy(self.settings)

    # -- Speichern und Senden (entprellt) -------------------------------------------------

    def _schedule(self, mute: bool = False) -> None:
        self._dirty = True
        self._want_mute = self._want_mute or mute
        if self._flush_task is None or self._flush_task.done():
            self._flush_task = asyncio.create_task(self._flush_loop())

    async def flush(self) -> None:
        """Warten, bis alle ausstehenden Änderungen gespeichert und gesendet sind."""
        while self._flush_task is not None and not self._flush_task.done():
            await asyncio.shield(self._flush_task)

    async def _flush_loop(self) -> None:
        loop = asyncio.get_running_loop()
        while self._dirty:
            wait = self._last_flush + MIN_SEND_INTERVAL - loop.time()
            if wait > 0:
                await asyncio.sleep(wait)
            self._dirty = False
            mute, self._want_mute = self._want_mute, False
            settings, conf = self.settings, self.conf
            self._last_flush = loop.time()
            try:
                await asyncio.to_thread(self._write_files, settings, conf)
                await self._send(conf, mute)
            except Exception:  # noqa: BLE001 - die Schleife darf nicht sterben
                log.exception("Klang-Einstellungen konnten nicht angewendet werden")

    def _write_files(self, settings: dict, conf: dict) -> None:
        try:
            model.save(self.settings_path, settings)
        except OSError as exc:
            log.warning("Klang-Einstellungen nicht gespeichert: %s", exc)
        if not self.demo:
            self._write_config(conf)

    def _write_config(self, conf: dict) -> None:
        text = build.config_text(conf)
        if self._file_text is None:
            try:
                self._file_text = self.config_path.read_text(encoding="utf-8")
            except (OSError, ValueError):
                self._file_text = ""
        if text == self._file_text:
            return
        try:
            write_atomic(self.config_path, text)
            self._file_text = text
        except OSError as exc:
            log.warning("CamillaDSP-Konfiguration %s nicht geschrieben: %s", self.config_path, exc)

    @staticmethod
    def _is_big(old: dict | None, new: dict) -> bool:
        """Ist der Unterschied so groß, dass beim Umschalten ein Knack/Transient droht?"""
        if old is None:
            return False
        if any(old.get(k) != new.get(k) for k in ("devices", "pipeline", "mixers")):
            return True
        for name, fdef in new["filters"].items():
            before = old["filters"].get(name)
            if before == fdef or before is None:
                continue
            a, b = before["parameters"], fdef["parameters"]
            rest_a = {k: v for k, v in a.items() if k != "gain"}
            rest_b = {k: v for k, v in b.items() if k != "gain"}
            step = abs(a.get("gain", 0.0) - b.get("gain", 0.0))
            if fdef["type"] in ("Biquad", "BiquadCombo"):
                # Frequenz, Güte oder Typ geändert, oder ein großer Pegelsprung
                if rest_a != rest_b or step > BIG_BIQUAD_STEP_DB:
                    return True
            elif fdef["type"] == "Gain":
                if rest_a != rest_b or step > BIG_GAIN_STEP_DB:
                    return True
            elif fdef["type"] == "Delay":
                return True
        return False

    async def _send(self, conf: dict, mute: bool = False) -> None:
        """Konfiguration an CamillaDSP geben; bei großen Sprüngen vorher stumm, danach wieder laut.

        Begründung: In CamillaDSP 4.1.3 kann das Ändern von Biquad-Parametern im laufenden
        Betrieb einen lauten Transienten erzeugen – die neuen Koeffizienten treffen auf den
        Speicher des alten Filters. Der Changelog zu 5.0 nennt Spitzen bis zum 16-Fachen der
        Vollaussteuerung beim Tausch eines Peaking-EQ gegen einen 25-Hz-Hochpass; behoben ist das
        erst in 5.0. Kleine Schritte an den Schiebereglern gehen ohne Stummschalten durch (der
        Limiter am Ende deckelt Reste), bei Preset-Wechsel, geänderter Frequenz/Güte, neuer
        Pipeline oder großen Sprüngen blenden wir über den Main-Fader aus und wieder ein.
        """
        if self.client is None or not self.available or conf == self._sent_conf or self._measuring:
            return      # Demo/offline/Messung: beim nächsten Verbinden bzw. measure_end geht sie hinüber
        big = (mute or self._is_big(self._sent_conf, conf)) and not self.main_mute
        try:
            if big:
                self._config_muting = True
                await self.client.set_mute(True)
                self._sent_mute = True
                await asyncio.sleep(build.VOLUME_RAMP_MS / 1000.0 + 0.03)   # Rampe abwarten
            await self._set_config(conf)
            if big:
                await asyncio.sleep(SETTLE_SECONDS)     # Einschwingen der neuen Filter
        except DspError as exc:
            self._offline(exc)
        finally:
            if self._config_muting:
                self._config_muting = False
                try:
                    if self.available:
                        await self.client.set_mute(self.main_mute)
                        self._sent_mute = self.main_mute
                except DspError as exc:
                    self._offline(exc)

    async def _set_config(self, conf: dict) -> None:
        assert self.client is not None
        for attempt in range(4):
            try:
                await self.client.set_config_json(conf)
            except DspError as exc:
                if exc.code == "RateLimitExceededError" and attempt < 3:
                    await asyncio.sleep(0.3)        # Warteschlange voll: letzten Stand nachsenden
                    continue
                if exc.code in ("ConfigValidationError", "ConfigReadError"):
                    # Sollte nie passieren (schema.py prüft dasselbe in den Tests)
                    self.last_error = str(exc)
                    log.error("CamillaDSP lehnt die Konfiguration ab: %s", exc)
                    return
                raise
            self._sent_conf = conf
            self.last_error = ""
            return

    # -- Main-Fader (für den DspMixer) ------------------------------------------------------

    async def set_fader(self, volume_db: float, mute: bool, speed_db: float = 0.0) -> None:
        """Zielwerte für Lautstärke/Stumm merken und – wenn verbunden – setzen."""
        changed = (volume_db, mute, speed_db) != (self.volume_db, self.main_mute, self.speed_db)
        self.volume_db, self.main_mute, self.speed_db = float(volume_db), bool(mute), float(speed_db)
        await self._push_fader()
        if changed:
            self.app.changed()

    async def _push_fader(self) -> None:
        if self.client is None or not self.available or self.volume_db is None or self._measuring:
            return      # CamillaDSP startet mit -40 dB; der Zielwert folgt beim Verbinden/nach der Messung
        try:
            if self._sent_volume != self.volume_db:
                await self.client.set_volume(self.volume_db)
                self._sent_volume = self.volume_db
            # Während eine Konfig stumm umgeschaltet wird, nicht dazwischen laut schalten
            if self._sent_mute != self.main_mute and not (self._config_muting and not self.main_mute):
                await self.client.set_mute(self.main_mute)
                self._sent_mute = self.main_mute
        except DspError as exc:
            self._offline(exc)

    # -- Hintergrund: verbinden, Zustand lesen, Wächter ------------------------------------------

    def _offline(self, exc: Exception | None = None) -> None:
        if self.available:
            log.warning("CamillaDSP nicht mehr erreichbar: %s", exc)
            self.available = False
            self.state = "offline"
            self.app.changed()
        self._sent_conf = None
        self._sent_volume = None
        self._sent_mute = None

    async def _run(self) -> None:
        assert self.client is not None
        while True:
            try:
                if not self.available or not self.client.connected:
                    await self._on_connect()
                await self._poll()
            except DspError as exc:
                self._offline(exc)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - der Wächter muss weiterlaufen
                log.exception("Fehler in der DSP-Überwachung")
            await asyncio.sleep(POLL_SECONDS)

    async def _on_connect(self) -> None:
        assert self.client is not None
        self.version = str(await self.client.get_version())
        self._sent_conf = self._sent_volume = self._sent_mute = None
        self.state = str(await self.client.get_state())
        self.available = True
        log.info("CamillaDSP %s verbunden (%s)", self.version, self.cfg["url"])
        # Erst die Lautstärke (CamillaDSP startet mit -g-40), dann die Konfiguration: ist sie
        # dieselbe wie in der Datei, tut CamillaDSP nichts (config_diff -> None).
        if self._measuring and self._measure_conf is not None:
            await self.client.set_volume(self._measure_level)
            self._sent_volume = self._measure_level
            await self.client.set_mute(False)
            self._sent_mute = False
            await self._set_config(self._measure_conf)
            self.app.changed()
            return
        await self._push_fader()
        if self._sent_mute is None:
            await self.client.set_mute(self.main_mute)
            self._sent_mute = self.main_mute
        if self.conf is not None:
            await self._set_config(self.conf)
        self.app.changed()

    async def _poll(self) -> None:
        assert self.client is not None
        before = self.snapshot()
        self.state = str(await self.client.get_state())
        self.clipped = await self.client.get_clipped_samples()
        self.rate_adjust = await self.client.get_rate_adjust()
        self.buffer_level = await self.client.get_buffer_level()
        peaks = await self.client.get_playback_signal_peak_since(POLL_SECONDS)
        self.peak_db = round(max(peaks), 1) if peaks else None
        # GetClippedSamples zählt nur Übersteuerungen bei der Wandlung ins Ausgabeformat
        # (src/utils/conversions.rs). Mit aktivem Limiter (Clipper unter 0 dBFS) bleibt der
        # Zähler deshalb 0 – ob der Limiter arbeitet, zeigt nur der Spitzenpegel an der Schwelle.
        # Achtung, das ist ein Hinweis und kein Beweis: Der automatische Headroom legt ein voll
        # ausgesteuertes Signal bei höchster Lautstärke genau AUF die Schwelle. Laut gemasterte
        # Musik bei 100 % zählt deshalb hier mit, auch wenn noch nichts gekappt wurde.
        lim = self.settings["limiter"]
        if lim["enabled"] and peaks and self.state == "Running" and max(peaks) >= lim["clip_db"] - 0.05:
            self.limited += 1
        if self._watch_rate(time.monotonic()):
            await self.restart_service()
        if self.snapshot() != before:
            self.app.changed()

    def _watch_rate(self, now: float) -> bool:
        """Wächter für den Rate-Adjust. True = jetzt den Dienst neu starten.

        In 4.1.3 kann der Regler nach langer Laufzeit am Anschlag hängen bleiben (Integralanteil
        läuft auf, behoben erst im 5.0-Zweig, PR #570): der Loopback läuft dann dauerhaft 0,5 %
        daneben und es gibt alle paar Sekunden Aussetzer. Hilfe: Neustart – aber nur in einer
        Spielpause. Der Wert 0.0 heißt nur „noch nie geregelt“ (Startwert in src/bin.rs).
        """
        rate = self.rate_adjust
        if self.state == "Running" and rate is not None and rate > 0.5:
            if rate <= RATE_LOW or rate >= RATE_HIGH:
                if self._stuck_since is None:
                    self._stuck_since = now
                if now - self._stuck_since >= STUCK_SECONDS:
                    self._restart_pending = True
            else:
                self._stuck_since = None
                self._restart_pending = False
        # Steht die Verarbeitung (Stalled/Paused), bleibt der letzte Wert stehen: Vormerkung behalten
        if not self._restart_pending:
            return False
        if self.app.is_playing() or self.signals.active:
            return False
        return now - self._last_restart >= RESTART_COOLDOWN or self._last_restart == 0.0

    async def restart_service(self) -> bool:
        """CamillaDSP neu starten (sudoers erlaubt genau diesen Befehl)."""
        service = str(self.cfg.get("service") or "soundpi-camilladsp")
        log.warning("Rate-Adjust von CamillaDSP hängt am Anschlag (%.4f) – starte %s neu",
                    self.rate_adjust or 0.0, service)
        self._last_restart = time.monotonic()
        self._stuck_since = None
        self._restart_pending = False
        self.rate_adjust = None
        code, out = await run("sudo", "-n", "/usr/bin/systemctl", "restart", service, timeout=20)
        if code != 0:
            log.error("Neustart von %s fehlgeschlagen (Code %s): %s", service, code, out.strip())
            return False
        self.restarts += 1
        return True


class DspMixer:
    """Ersatz für soundpi.audio.Mixer, wenn der Klangprozessor läuft.

    Gesamtlautstärke = Main-Fader von CamillaDSP (1 % ... 100 % -> dsp.min_db ... dsp.max_db,
    0 % = stumm). Ducking bleibt beim ALSA-Softvol-Regler vor dem DSP (audio.music_control auf
    der Karte audio.music_control_card), weil die Sprachausgabe denselben Weg durch den DSP nimmt
    und nicht leiser werden soll.
    """

    def __init__(self, cfg: dict, dsp: Dsp):
        a, d = cfg["audio"], cfg["dsp"]
        self.dsp = dsp
        self.card = a.get("music_control_card") or a["card"]
        self.music = a["music_control"]
        self.max_volume = int(a["max_volume"])
        self.duck_percent = int(a["duck_percent"])
        self.volume = max(0, min(self.max_volume, int(a["start_volume"])))
        self.muted = False
        self.max_db = float(d["max_db"])
        self.min_db = float(d["min_db"])
        if self.min_db >= self.max_db:
            log.error("dsp.min_db muss kleiner als dsp.max_db sein – nutze %s dB", self.max_db - 49.5)
            self.min_db = self.max_db - 49.5
        self.speed_offset = 0.0
        self._ducked = False

    def percent_to_db(self, percent: int) -> float:
        """1 % = min_db, 100 % = max_db, linear in dB. (0 % wird zusätzlich stumm geschaltet.)"""
        percent = max(1, min(100, int(percent)))
        return round(self.min_db + (percent - 1) / 99.0 * (self.max_db - self.min_db), 2)

    def db_to_percent(self, db: float) -> int:
        span = self.max_db - self.min_db
        return max(1, min(100, int(round(1 + (db - self.min_db) / span * 99.0))))

    async def _soft(self, percent: int) -> bool:
        code, out = await run("amixer", "-q", "-M", "-c", self.card, "sset", self.music, f"{percent}%")
        if code not in (0, 127):
            log.warning("amixer %s: %s", self.music, out.strip())
        return code == 0

    async def _apply(self) -> None:
        base = self.percent_to_db(self.volume)
        # Tempo-Anhebung nie über max_db und nie über die eingestellte Höchstlautstärke
        ceiling = min(self.max_db, self.percent_to_db(self.max_volume))
        db = min(ceiling, base + self.speed_offset) if self.volume > 0 else base
        await self.dsp.set_fader(db, self.muted or self.volume <= 0, max(0.0, db - base))

    async def init(self) -> None:
        await self._soft(100)
        # Ist CamillaDSP noch nicht erreichbar, merkt sich Dsp den Wert und setzt ihn beim Verbinden
        await self._apply()

    async def set_volume(self, percent: int) -> int:
        percent = max(0, min(self.max_volume, int(percent)))
        self.volume = percent
        self.muted = False
        await self._apply()
        return percent

    async def change(self, delta: int) -> int:
        return await self.set_volume(self.volume + delta)

    async def set_muted(self, muted: bool) -> None:
        self.muted = bool(muted)
        await self._apply()

    async def duck(self, on: bool) -> None:
        if on == self._ducked:
            return
        self._ducked = on
        await self._soft(self.duck_percent if on else 100)

    async def set_speed_offset(self, db: float) -> float:
        """Tempoabhängige Anhebung in dB (>= 0). Liefert die tatsächlich wirksame Anhebung."""
        self.speed_offset = max(0.0, float(db))
        await self._apply()
        return self.dsp.speed_db
