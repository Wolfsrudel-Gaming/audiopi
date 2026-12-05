"""Klang-Einstellungen: Standardwerte, Grenzen, Prüfen/Klemmen, Presets, Anlagen („Systeme“).

Die Einstellungen `S` liegen in <data_dir>/dsp.json, eigene Presets in <data_dir>/dsp-presets.json,
Anlagen-Profile in <data_dir>/dsp-systems.json.
Ein Preset betrifft nur den „Geschmacks-EQ“ (eq, bass, treble, loudness) – Korrektur, Weichen,
Laufzeit, Pegel und Hardware-Zuordnung gehören zur Anlage und bleiben beim Preset-Wechsel stehen.
Ein System ist das Gegenstück: alles außer Geschmacks-EQ und Lautstärke (SYSTEM_KEYS).

Hardware-Zuordnung `hw` (SPEC2 2.2): Leere Werte ("" / 0 / []) heißen „wie in config.toml [dsp]“.
`hw_from_config(dspcfg)` füllt sie beim Laden der dsp.json auf; `build.effective_hw` löst sie
ein zweites Mal auf, damit auch Einstellungen ohne hw-Block gebaut werden können.
"""

from __future__ import annotations

import copy
import logging
import math
from pathlib import Path

from ..util import read_json, write_json_atomic

log = logging.getLogger(__name__)

# Mittenfrequenzen des 10-Band-Equalizers (Oktavabstand)
BANDS = [31.5, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
EQ_Q = 1.41                 # eine Oktave breit
BASS_FREQ = 100.0           # Shelf für "Bass"
TREBLE_FREQ = 10000.0       # Shelf für "Höhen"
SHELF_Q = 0.7
SUBSONIC_Q = 0.707          # Butterworth 2. Ordnung
SUB_LOWPASS_ORDER = 4       # Linkwitz-Riley 24 dB/Oktave
MAX_PEQ = 24
MAX_CHANNELS = 8                # logische Ausgänge (three_way braucht 6, Reserve bis 8)
MAX_PHYSICAL_CHANNELS = 32      # Kanäle der Soundkarte (hw.output.channels)
MAX_USER_PRESETS = 12
MAX_SYSTEMS = 12
PRESET_NAME_LENGTH = 24

# Ausgangskanäle je Layout (hw.layout bzw. dsp.layout in der config.toml). "front_sub" ist der
# alte Name von "stereo_sub" und bleibt gültig (LAYOUT_ALIASES).
LAYOUTS = {"stereo": 2, "stereo_sub": 4, "front_sub": 4, "front_rear": 4, "front_rear_sub": 6,
           "two_way": 4, "two_way_sub": 6, "three_way": 6}
LAYOUT_ALIASES = {"front_sub": "stereo_sub"}
LAYOUT_LABELS = {
    "stereo": "Stereo",
    "stereo_sub": "Stereo + Subwoofer",
    "front_rear": "Vorn + hinten",
    "front_rear_sub": "Vorn + hinten + Subwoofer",
    "two_way": "2-Wege aktiv",
    "two_way_sub": "2-Wege aktiv + Subwoofer",
    "three_way": "3-Wege aktiv",
}
# Schlüssel der logischen Ausgänge (channel_roles(...)["outputs"][i]["key"])
OUTPUT_KEYS = ("fl", "fr", "rl", "rr", "wl", "wr", "ml", "mr", "tl", "tr", "sub1", "sub2")
PEQ_TYPES = ("Peaking", "Lowshelf", "Highshelf", "Notch")
PEQ_CHANNELS = ("both", "left", "right") + OUTPUT_KEYS
HIGHPASS_ORDERS = (2, 4, 8)   # Linkwitz-Riley: nur gerade Ordnungen
# Weichen: LR = Linkwitz-Riley (Ordnung 2/4/8), BW = Butterworth (1..8)
CROSSOVER_TYPES = ("LR", "BW")
CROSSOVER_ORDERS = {"LR": (2, 4, 8), "BW": (1, 2, 3, 4, 5, 6, 7, 8)}
SOURCES = ("player", "live")
TARGETS = ("flat", "house", "harman", "car", "custom")   # Zielkurven (nur Info für die Oberfläche)
# Formate des ALSA-Backends (enum AlsaSampleFormat in src/config/mod.rs)
ALSA_FORMATS = ("S16_LE", "S24_3_LE", "S24_4_LE", "S32_LE", "F32_LE", "F64_LE")

# Der Teil der Einstellungen, den ein Preset setzt
TASTE_KEYS = ("eq", "bass", "treble", "loudness")
# Der Teil, der zum Fahrzeug/zur Anlage gehört (Zurücksetzen mit what="car")
CAR_KEYS = ("balance", "fader", "highpass", "subsonic", "sub", "crossover", "invert", "delay_ms",
            "gain_db", "peq", "headroom", "limiter")
# Ein „System“ (Anlagen-Profil) speichert alles außer Geschmacks-EQ und Lautstärke
SYSTEM_KEYS = ("hw",) + CAR_KEYS + ("target",)

# Hardware-Zuordnung: leere Werte = aus config.toml [dsp] übernehmen (hw_from_config)
HW_DEFAULTS: dict = {
    "output": {"device": "", "format": "", "channels": 0, "map": []},
    "layout": "",
    "source": "",
    "live": {"device": "", "format": "", "channels": 0, "left": 0, "right": 1, "chunksize": 0},
}

DEFAULTS: dict = {
    "preset": "neutral",
    "eq": [0.0] * len(BANDS),
    "bass": 0.0,
    "treble": 0.0,
    "loudness": {"enabled": True, "reference_db": -15.0, "low_boost": 6.0, "high_boost": 4.0},
    "balance": 0.0,
    "fader": 0.0,
    "highpass": {"enabled": False, "freq": 110.0, "order": 4},
    "subsonic": {"enabled": False, "freq": 28.0},
    "sub": {"enabled": False, "lowpass": 90.0, "gain": 0.0, "invert": False},
    # Aktive Weichen: "low" = Tieftöner/Mitteltöner <-> Hochtöner, "mid" = Tieftöner <-> Mitteltöner
    "crossover": {"low": {"freq": 2500.0, "order": 4, "type": "LR"},
                  "mid": {"freq": 400.0, "order": 4, "type": "LR"}},
    "invert": [False] * MAX_CHANNELS,
    "delay_ms": [0.0] * MAX_CHANNELS,
    "gain_db": [0.0] * MAX_CHANNELS,
    "peq": [],
    "target": "flat",
    "headroom": "auto",
    "limiter": {"enabled": True, "clip_db": -1.0},
    "hw": copy.deepcopy(HW_DEFAULTS),
}

# Grenzen je Feld – die Oberfläche baut daraus ihre Regler.
LIMITS: dict = {
    "eq": {"min": -12.0, "max": 12.0, "step": 0.5},
    "bass": {"min": -12.0, "max": 12.0, "step": 0.5},
    "treble": {"min": -12.0, "max": 12.0, "step": 0.5},
    "loudness": {
        # CamillaDSP erlaubt -100 ... +20; über 0 dB wäre Loudness schon bei voller Lautstärke aktiv.
        "reference_db": {"min": -40.0, "max": 0.0, "step": 1.0},
        "low_boost": {"min": 0.0, "max": 12.0, "step": 0.5},
        "high_boost": {"min": 0.0, "max": 12.0, "step": 0.5},
    },
    "balance": {"min": -10.0, "max": 10.0, "step": 1.0},
    "fader": {"min": -10.0, "max": 10.0, "step": 1.0},
    "highpass": {"freq": {"min": 40.0, "max": 250.0, "step": 5.0}, "order": list(HIGHPASS_ORDERS)},
    "subsonic": {"freq": {"min": 15.0, "max": 60.0, "step": 1.0}},
    "sub": {"lowpass": {"min": 40.0, "max": 200.0, "step": 5.0},
            "gain": {"min": -12.0, "max": 6.0, "step": 0.5}},
    "crossover": {"low": {"freq": {"min": 800.0, "max": 8000.0, "step": 10.0}},
                  "mid": {"freq": {"min": 100.0, "max": 1500.0, "step": 5.0}},
                  "types": list(CROSSOVER_TYPES),
                  "orders": {k: list(v) for k, v in CROSSOVER_ORDERS.items()}},
    "delay_ms": {"min": 0.0, "max": 50.0, "step": 0.05},
    "gain_db": {"min": -24.0, "max": 0.0, "step": 0.5},
    "peq": {"max": MAX_PEQ, "types": list(PEQ_TYPES), "channels": list(PEQ_CHANNELS),
            "freq": {"min": 20.0, "max": 20000.0, "step": 0.1},
            "gain": {"min": -15.0, "max": 6.0, "step": 0.1},
            "q": {"min": 0.3, "max": 30.0, "step": 0.01}},
    "headroom": {"min": -24.0, "max": 0.0, "step": 0.5},
    "limiter": {"clip_db": {"min": -12.0, "max": 0.0, "step": 0.5}},
    # Balance/Fader dämpfen die Gegenseite um so viele dB je Schritt (10 Schritte = -20 dB)
    "balance_db_per_step": 2.0,
    "hw": {"channels": {"min": 0, "max": MAX_PHYSICAL_CHANNELS}, "formats": list(ALSA_FORMATS),
           "layouts": [k for k in LAYOUTS if k not in LAYOUT_ALIASES], "sources": list(SOURCES),
           "live": {"channels": {"min": 1, "max": MAX_PHYSICAL_CHANNELS},
                    "chunksize": {"min": 32, "max": 8192}}},
}

BUILTIN_PRESETS: dict[str, dict] = {
    "neutral": {
        "label": "Neutral",
        "eq": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0], "bass": 0, "treble": 0,
        "loudness": {"enabled": True, "reference_db": -15, "low_boost": 6, "high_boost": 4},
    },
    # Fahrgeräusch verdeckt vor allem Bass und Brillanz: beides leicht anheben. Die Anhebung
    # liegt bewusst im Oberbass (125–250 Hz) – darunter können kleine Lautsprecher mit Hochpass
    # nichts liefern (Recherche kangoo-speakers.md, 4.1).
    "fahrt": {
        "label": "Fahrt",
        "eq": [0, 1, 2.5, 1.5, 0, 0, 0, 1, 2, 1], "bass": 2, "treble": 1.5,
        "loudness": {"enabled": True, "reference_db": -12, "low_boost": 6, "high_boost": 4},
    },
    # Leise hören: das Ohr braucht dann mehr Bass und Höhen -> Loudness früher und kräftiger.
    "leise": {
        "label": "Leise",
        "eq": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0], "bass": 0, "treble": 0,
        "loudness": {"enabled": True, "reference_db": -8, "low_boost": 10, "high_boost": 6},
    },
    "bass": {
        "label": "Bass",
        "eq": [1, 3, 2, 0, 0, 0, 0, 0, 0, 0], "bass": 5, "treble": 0,
        "loudness": {"enabled": True, "reference_db": -15, "low_boost": 6, "high_boost": 4},
    },
    # Hörbuch/Podcast: Sprachverständlichkeit (2–4 kHz) rauf, Dröhnen unten weg.
    "stimme": {
        "label": "Stimme",
        "eq": [-6, -4, -2, 0, 0, 1, 3, 3, 0, -1], "bass": -4, "treble": 0,
        "loudness": {"enabled": False, "reference_db": -15, "low_boost": 6, "high_boost": 4},
    },
}


# ---------------------------------------------------------------------------------------------
# Prüfen und Klemmen
# ---------------------------------------------------------------------------------------------

def _num(value, default: float, lo: float, hi: float, step: float = 0.0) -> float:
    """Zahl lesen, auf den Bereich klemmen, aufs Raster runden. Unbrauchbares -> Standardwert."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        if not isinstance(value, str):
            return default
        try:
            value = float(value.replace(",", "."))
        except ValueError:
            return default
    try:
        value = float(value)
    except OverflowError:       # ganze Zahl mit hunderten Stellen
        return default
    if not math.isfinite(value):
        return default
    value = max(lo, min(hi, value))
    if step:
        value = round(value / step) * step
    return round(value, 4) + 0.0     # + 0.0 macht aus -0.0 eine 0.0


def _lim(value, default: float, limit: dict) -> float:
    return _num(value, default, limit["min"], limit["max"], limit.get("step", 0.0))


def _bool(value, default: bool) -> bool:
    return value if isinstance(value, bool) else default


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _list(value, default: list[float], limit: dict) -> list[float]:
    """Liste fester Länge; zu kurze Listen werden mit dem Standardwert aufgefüllt."""
    items = value if isinstance(value, list) else []
    return [_lim(items[i] if i < len(items) else default[i], default[i], limit)
            for i in range(len(default))]


def _bool_list(value, default: list[bool]) -> list[bool]:
    """Liste fester Länge aus true/false (0/1 zählt auch); zu kurze Listen werden aufgefüllt."""
    items = value if isinstance(value, list) else []
    out = []
    for i in range(len(default)):
        v = items[i] if i < len(items) else default[i]
        if isinstance(v, int) and not isinstance(v, bool) and v in (0, 1):
            v = bool(v)
        out.append(_bool(v, default[i]))
    return out


def _int(value, default: int, lo: int, hi: int) -> int:
    """Ganze Zahl im Bereich; Gleitkommazahlen ohne Nachkommateil zählen auch."""
    if isinstance(value, bool):
        return default
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        value = int(value.strip())
    if not isinstance(value, int):
        return default
    return max(lo, min(hi, value))


def _text(value, default: str = "", length: int = 120) -> str:
    return value.strip()[:length] if isinstance(value, str) else default


def canonical_layout(layout) -> str:
    """Layout-Name ohne Alias; "" wenn unbekannt."""
    if not isinstance(layout, str) or layout not in LAYOUTS:
        return ""
    return LAYOUT_ALIASES.get(layout, layout)


def hw_from_config(dspcfg: dict | None) -> dict:
    """Vollständiger hw-Block aus den Standardwerten der config.toml ([dsp])."""
    d = _dict(dspcfg)
    live = _dict(d.get("live"))
    out = validate_hw({
        "output": {"device": d.get("playback_device", ""), "format": d.get("playback_format", ""),
                   "channels": d.get("playback_channels", 0), "map": d.get("playback_map", [])},
        "layout": d.get("layout", "stereo"),
        "source": d.get("source", "player"),
        "live": {"device": live.get("device", ""), "format": live.get("format", ""),
                 "channels": live.get("channels", 2), "left": live.get("left", 0),
                 "right": live.get("right", 1), "chunksize": live.get("chunksize", 256)},
    }, strict=False)
    # Ein unbekanntes Layout / eine unbekannte Quelle aus der config.toml nicht stillschweigend
    # ersetzen: build.build_config meldet es als ValueError (der Dsp-Manager fängt das ab)
    for key in ("layout", "source"):
        if isinstance(d.get(key), str) and d[key] and d[key] != out[key]:
            out[key] = d[key]
    if isinstance(d.get("playback_format"), str) and d["playback_format"] != out["output"]["format"]:
        out["output"]["format"] = d["playback_format"]
    if isinstance(live.get("format"), str) and live["format"] != out["live"]["format"]:
        out["live"]["format"] = live["format"]
    return out


def validate_hw(raw, base: dict | None = None, strict: bool = True) -> dict:
    """hw-Block prüfen. `base` liefert die Werte für fehlende oder leere Angaben ("" / 0 / [];
    ohne base bleiben sie leer = „aus config.toml“). Mit strict=True wird ein falscher Wert durch
    den aus `base` ersetzt, mit strict=False durch den neutralen Standardwert (stereo, player)."""
    b = validate_hw(base, None) if base is not None and base is not HW_DEFAULTS else copy.deepcopy(HW_DEFAULTS)
    d = _dict(raw)
    out_raw, bo = _dict(d.get("output")), b["output"]
    fmt = out_raw.get("format", bo["format"])
    mapping = out_raw.get("map", bo["map"])
    if not isinstance(mapping, list):
        mapping = bo["map"]
    mapping = [_int(m, -1, 0, MAX_PHYSICAL_CHANNELS - 1) for m in mapping[:MAX_CHANNELS]]
    if any(m < 0 for m in mapping) or len(set(mapping)) != len(mapping):
        mapping = []        # ein physischer Kanal darf nur einmal belegt sein
    out: dict = {"output": {
        "device": _text(out_raw.get("device"), bo["device"]) or bo["device"],
        "format": fmt if fmt in ALSA_FORMATS else bo["format"],
        "channels": _int(out_raw.get("channels"), bo["channels"], 0, MAX_PHYSICAL_CHANNELS) or bo["channels"],
        "map": mapping or bo["map"],
    }}
    layout = d.get("layout", b["layout"]) or b["layout"]
    if layout not in LAYOUTS and layout != "":
        layout = b["layout"] if strict else "stereo"
    out["layout"] = layout
    source = d.get("source", b["source"]) or b["source"]
    if source not in SOURCES and source != "":
        source = b["source"] if strict else "player"
    out["source"] = source
    live_raw, bl = _dict(d.get("live")), b["live"]
    lim = LIMITS["hw"]["live"]
    fmt = live_raw.get("format", bl["format"])
    channels = _int(live_raw.get("channels"), bl["channels"], 0, lim["channels"]["max"])
    chunk = live_raw.get("chunksize", bl["chunksize"])
    chunk = 0 if chunk in (0, None) else _int(chunk, bl["chunksize"], lim["chunksize"]["min"], lim["chunksize"]["max"])
    live = {
        "device": _text(live_raw.get("device"), bl["device"]) or bl["device"],
        "format": fmt if fmt in ALSA_FORMATS else bl["format"],
        "channels": channels or bl["channels"],
        "left": _int(live_raw.get("left"), bl["left"], 0, MAX_PHYSICAL_CHANNELS - 1),
        "right": _int(live_raw.get("right"), bl["right"], 0, MAX_PHYSICAL_CHANNELS - 1),
        "chunksize": chunk or bl["chunksize"],
    }
    channels = live["channels"]
    if channels and (live["left"] >= channels or live["right"] >= channels):
        live["left"], live["right"] = 0, min(1, channels - 1)
    out["live"] = live
    return out


def _peq_entry(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    kind = raw.get("type", "Peaking")
    if kind not in PEQ_TYPES or "freq" not in raw:
        return None
    lim = LIMITS["peq"]
    freq = _lim(raw.get("freq"), 0.0, lim["freq"])
    if freq <= 0:
        return None
    channel = raw.get("channel", "both")
    return {
        "enabled": _bool(raw.get("enabled"), True),
        "type": kind,
        "freq": freq,
        # Ein Notch hat keine Verstärkung
        "gain": 0.0 if kind == "Notch" else _lim(raw.get("gain"), 0.0, lim["gain"]),
        "q": _lim(raw.get("q"), SHELF_Q if kind.endswith("shelf") else 1.0, lim["q"]),
        "channel": channel if channel in PEQ_CHANNELS else "both",
    }


def _crossover(raw, default: dict, limit: dict) -> dict:
    c = _dict(raw)
    kind = c.get("type", default["type"])
    if kind not in CROSSOVER_TYPES:
        kind = default["type"]
    order = _int(c.get("order"), default["order"], 1, 8)
    if order not in CROSSOVER_ORDERS[kind]:
        # z. B. Typ auf LR gewechselt, Ordnung 3 steht noch: nächste gültige gerade Ordnung
        order = min(CROSSOVER_ORDERS[kind], key=lambda o: (abs(o - order), -o))
    return {"freq": _lim(c.get("freq"), default["freq"], limit["freq"]), "order": order, "type": kind}


def validate(data, hw_base: dict | None = None) -> dict:
    """Beliebige Eingabe in gültige, vollständige Einstellungen verwandeln.

    Unbekannte Schlüssel fallen weg, falsche Typen werden durch den Standardwert ersetzt,
    Zahlen auf ihren Bereich geklemmt und aufs Raster gerundet. Listen je Ausgang (delay_ms,
    gain_db, invert) werden auf MAX_CHANNELS verlängert – alte dsp.json-Dateien mit vier
    Einträgen bleiben so verlustfrei lesbar. `hw_base` (z. B. hw_from_config) füllt leere
    Hardware-Angaben auf.
    """
    d = _dict(data)
    out: dict = {}
    preset = d.get("preset", DEFAULTS["preset"])
    out["preset"] = preset.strip()[:PRESET_NAME_LENGTH] if isinstance(preset, str) else ""
    out["eq"] = _list(d.get("eq"), DEFAULTS["eq"], LIMITS["eq"])
    out["bass"] = _lim(d.get("bass"), 0.0, LIMITS["bass"])
    out["treble"] = _lim(d.get("treble"), 0.0, LIMITS["treble"])

    ld, lo = DEFAULTS["loudness"], _dict(d.get("loudness"))
    out["loudness"] = {
        "enabled": _bool(lo.get("enabled"), ld["enabled"]),
        "reference_db": _lim(lo.get("reference_db"), ld["reference_db"], LIMITS["loudness"]["reference_db"]),
        "low_boost": _lim(lo.get("low_boost"), ld["low_boost"], LIMITS["loudness"]["low_boost"]),
        "high_boost": _lim(lo.get("high_boost"), ld["high_boost"], LIMITS["loudness"]["high_boost"]),
    }
    out["balance"] = _lim(d.get("balance"), 0.0, LIMITS["balance"])
    out["fader"] = _lim(d.get("fader"), 0.0, LIMITS["fader"])

    hd, hp = DEFAULTS["highpass"], _dict(d.get("highpass"))
    order = hp.get("order", hd["order"])
    out["highpass"] = {
        "enabled": _bool(hp.get("enabled"), hd["enabled"]),
        "freq": _lim(hp.get("freq"), hd["freq"], LIMITS["highpass"]["freq"]),
        "order": int(order) if not isinstance(order, bool) and order in HIGHPASS_ORDERS else hd["order"],
    }
    sd, ss = DEFAULTS["subsonic"], _dict(d.get("subsonic"))
    out["subsonic"] = {
        "enabled": _bool(ss.get("enabled"), sd["enabled"]),
        "freq": _lim(ss.get("freq"), sd["freq"], LIMITS["subsonic"]["freq"]),
    }
    bd, sub = DEFAULTS["sub"], _dict(d.get("sub"))
    out["sub"] = {
        "enabled": _bool(sub.get("enabled"), bd["enabled"]),
        "lowpass": _lim(sub.get("lowpass"), bd["lowpass"], LIMITS["sub"]["lowpass"]),
        "gain": _lim(sub.get("gain"), bd["gain"], LIMITS["sub"]["gain"]),
        "invert": _bool(sub.get("invert"), bd["invert"]),
    }
    xd, xo = DEFAULTS["crossover"], _dict(d.get("crossover"))
    out["crossover"] = {k: _crossover(xo.get(k), xd[k], LIMITS["crossover"][k]) for k in ("low", "mid")}
    if out["crossover"]["mid"]["freq"] >= out["crossover"]["low"]["freq"]:
        # Tief/Mittel-Trennung muss unter Mittel/Hoch liegen: eine Oktave darunter
        step = LIMITS["crossover"]["mid"]["freq"]["step"]
        out["crossover"]["mid"]["freq"] = _lim(out["crossover"]["low"]["freq"] / 2.0, xd["mid"]["freq"],
                                               {**LIMITS["crossover"]["mid"]["freq"], "step": step})
    out["invert"] = _bool_list(d.get("invert"), DEFAULTS["invert"])
    out["delay_ms"] = _list(d.get("delay_ms"), DEFAULTS["delay_ms"], LIMITS["delay_ms"])
    out["gain_db"] = _list(d.get("gain_db"), DEFAULTS["gain_db"], LIMITS["gain_db"])

    peq = d.get("peq") if isinstance(d.get("peq"), list) else []
    out["peq"] = [e for e in (_peq_entry(raw) for raw in peq) if e][:MAX_PEQ]
    target = d.get("target", DEFAULTS["target"])
    out["target"] = _text(target, DEFAULTS["target"], 24) or DEFAULTS["target"]

    head = d.get("headroom", "auto")
    if isinstance(head, bool) or not isinstance(head, (int, float)):
        out["headroom"] = "auto"
    else:
        # Unbrauchbare Zahl (NaN, unendlich): lieber "auto" als "fest 0 dB" = gar keine Reserve
        fixed = _lim(head, 1.0, LIMITS["headroom"])
        out["headroom"] = "auto" if fixed > 0.0 else fixed

    md, lm = DEFAULTS["limiter"], _dict(d.get("limiter"))
    out["limiter"] = {
        "enabled": _bool(lm.get("enabled"), md["enabled"]),
        "clip_db": _lim(lm.get("clip_db"), md["clip_db"], LIMITS["limiter"]["clip_db"]),
    }
    out["hw"] = validate_hw(d.get("hw"), hw_base)
    return out


def defaults(hw_base: dict | None = None) -> dict:
    return validate(DEFAULTS, hw_base)


def merge(base: dict, patch) -> dict:
    """Tiefes Zusammenführen: Wörterbücher werden gemischt, alles andere (auch Listen) ersetzt."""
    out = copy.deepcopy(base)
    if not isinstance(patch, dict):
        return out
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def taste(settings: dict) -> dict:
    """Der Geschmacks-EQ-Teil der Einstellungen (das, was ein Preset speichert)."""
    return {k: copy.deepcopy(settings[k]) for k in TASTE_KEYS}


def system(settings: dict) -> dict:
    """Der Anlagen-Teil der Einstellungen (das, was ein System speichert) – ohne Lautstärke."""
    return {k: copy.deepcopy(settings[k]) for k in SYSTEM_KEYS}


def load(path: str | Path, dspcfg: dict | None = None) -> dict:
    """Einstellungen aus dsp.json lesen (fehlt die Datei: Standardwerte). Mit `dspcfg` werden
    fehlende/leere Hardware-Angaben aus der config.toml ([dsp]) übernommen."""
    return validate(read_json(path, {}), hw_from_config(dspcfg) if dspcfg is not None else None)


def save(path: str | Path, settings: dict) -> None:
    write_json_atomic(path, settings)


# ---------------------------------------------------------------------------------------------
# Presets
# ---------------------------------------------------------------------------------------------

class Presets:
    """Eingebaute und eigene Presets. Eigene liegen in <data_dir>/dsp-presets.json."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.user: dict[str, dict] = {}

    def load(self) -> None:
        self.user = {}
        stored = read_json(self.path, {})
        items = stored.get("presets") if isinstance(stored, dict) else None
        for item in items if isinstance(items, list) else []:
            name = self.clean_name(item.get("name")) if isinstance(item, dict) else ""
            if name and not self._is_builtin(name) and len(self.user) < MAX_USER_PRESETS:
                self.user[name] = taste(validate(item))

    def _save(self) -> None:
        try:
            write_json_atomic(self.path, {"presets": [{"name": n, **v} for n, v in self.user.items()]})
        except OSError as exc:
            log.warning("Presets nicht gespeichert: %s", exc)

    @staticmethod
    def clean_name(name) -> str:
        if not isinstance(name, str):
            return ""
        # Schrägstriche stören in der URL von DELETE /api/dsp/presets/{name}
        name = " ".join(name.replace("/", " ").replace("\\", " ").split())
        return name[:PRESET_NAME_LENGTH].strip()

    @staticmethod
    def _is_builtin(name: str) -> bool:
        low = name.casefold()
        return any(low in (key, p["label"].casefold()) for key, p in BUILTIN_PRESETS.items())

    def list(self) -> list[dict]:
        out = [{"name": key, "label": p["label"], "builtin": True} for key, p in BUILTIN_PRESETS.items()]
        out += [{"name": name, "label": name, "builtin": False} for name in self.user]
        return out

    def get(self, name: str) -> dict | None:
        """Geschmacks-EQ eines Presets (eq, bass, treble, loudness) oder None."""
        if name in BUILTIN_PRESETS:
            return taste(validate(BUILTIN_PRESETS[name]))
        if name in self.user:
            return copy.deepcopy(self.user[name])
        return None

    def save_user(self, name, settings: dict) -> str:
        """Aktuellen Geschmacks-EQ unter `name` speichern. Liefert den bereinigten Namen."""
        name = self.clean_name(name)
        if not name:
            raise ValueError("Bitte einen Namen angeben")
        if self._is_builtin(name):
            raise ValueError(f"„{name}“ ist ein eingebautes Preset – bitte einen anderen Namen wählen")
        if name not in self.user and len(self.user) >= MAX_USER_PRESETS:
            raise ValueError(f"Höchstens {MAX_USER_PRESETS} eigene Presets – bitte erst eines löschen")
        self.user[name] = taste(validate(settings))
        self._save()
        return name

    def delete_user(self, name: str) -> None:
        if name in BUILTIN_PRESETS:
            raise ValueError("Eingebaute Presets lassen sich nicht löschen")
        if name not in self.user:
            raise KeyError(name)
        del self.user[name]
        self._save()


# ---------------------------------------------------------------------------------------------
# Anlagen-Profile („Systeme“)
# ---------------------------------------------------------------------------------------------

class Systems:
    """Gespeicherte Anlagen: Name -> vollständiger Satz (SYSTEM_KEYS) in <data_dir>/dsp-systems.json.

    Ein System beschreibt die Hardware (Karte, Layout, Quelle), Weichen, Laufzeit, Pegel,
    Polarität, Korrektur-PEQ und Schutzfilter – nicht die Lautstärke und nicht den Geschmacks-EQ.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.items: dict[str, dict] = {}

    def load(self) -> None:
        self.items = {}
        stored = read_json(self.path, {})
        systems = stored.get("systems") if isinstance(stored, dict) else None
        for name, values in (systems.items() if isinstance(systems, dict) else []):
            clean = self.clean_name(name)
            if clean and len(self.items) < MAX_SYSTEMS:
                self.items[clean] = system(validate(values))

    def _save(self) -> None:
        try:
            write_json_atomic(self.path, {"systems": self.items})
        except OSError as exc:
            log.warning("Systeme nicht gespeichert: %s", exc)

    clean_name = staticmethod(Presets.clean_name)

    def list(self) -> list[dict]:
        return [{"name": name, "layout": values["hw"]["layout"] or "stereo",
                 "device": values["hw"]["output"]["device"]} for name, values in self.items.items()]

    def get(self, name) -> dict | None:
        return copy.deepcopy(self.items.get(name)) if isinstance(name, str) else None

    def save(self, name, settings: dict) -> str:
        """Anlagen-Teil der Einstellungen unter `name` speichern. Liefert den bereinigten Namen."""
        name = self.clean_name(name)
        if not name:
            raise ValueError("Bitte einen Namen angeben")
        if name not in self.items and len(self.items) >= MAX_SYSTEMS:
            raise ValueError(f"Höchstens {MAX_SYSTEMS} Systeme – bitte erst eines löschen")
        self.items[name] = system(validate(settings))
        self._save()
        return name

    def delete(self, name) -> None:
        if not isinstance(name, str) or name not in self.items:
            raise KeyError(name)
        del self.items[name]
        self._save()
