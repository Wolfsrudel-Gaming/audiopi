"""Einstellungen -> CamillaDSP-Konfiguration (Format v4.1.3).

    python -m soundpi.dsp.build [--config /etc/soundpi/config.toml] [--settings dsp.json] --out DATEI
    python -m soundpi.dsp.build --print

Logische Ausgänge je Layout (hw.layout; Schlüssel wie in channel_roles(...)["outputs"]):

    stereo          0 fl, 1 fr
    stereo_sub      0 fl, 1 fr, 2 sub1, 3 sub2            (Sub = Mono-Summe L+R, -6 dB)   alias front_sub
    front_rear      0 fl, 1 fr, 2 rl, 3 rr
    front_rear_sub  0 fl, 1 fr, 2 rl, 3 rr, 4 sub1, 5 sub2
    two_way         0 wl, 1 wr, 2 tl, 3 tr                  (aktive 2-Wege-Weiche crossover.low)
    two_way_sub     0 wl, 1 wr, 2 tl, 3 tr, 4 sub1, 5 sub2
    three_way       0 wl, 1 wr, 2 ml, 3 mr, 4 tl, 5 tr      (crossover.mid = TT/MT, crossover.low = MT/HT)

Reihenfolge in der Pipeline (der Main-Fader = Lautstärke sitzt in CamillaDSP immer davor):

    [Live-Eingang -> Stereo] -> Mixer (ab 4 Ausgängen) -> Headroom -> Loudness -> Bass/Höhen
    -> 10 EQ-Bänder -> PEQ -> Hochpass -> Weichen -> Subsonic -> Sub-Tiefpass
    -> Kanalpegel (Balance/Fader/Pegel/Polarität) -> Laufzeit -> Limiter -> [Kanal-Zuordnung hw.map]

Damit Änderungen im laufenden Betrieb nur Filter-Parameter tauschen (keine Unterbrechung, siehe
`config_diff` in camilladsp src/config/utils.rs), bleibt der Aufbau möglichst fest: die zehn
EQ-Bänder, Bass/Höhen, Loudness, Pegel und Laufzeit sind immer vorhanden, auch bei 0 dB / 0 ms.
Hochpass, Subsonic und Limiter werden über `bypassed` am Pipeline-Schritt geschaltet. Die Weichen
(und damit der Hochpass eines Hochtöners) sind nie überbrückbar – auch nicht im Mess-Modus.

Quelle (hw.source): "player" nimmt vom Loopback auf (Taktdrift per enable_rate_adjust, der
Loopback kann seine Rate anpassen). "live" nimmt direkt vom Line-In einer Karte auf: dieselbe
Karte wie die Ausgabe -> ein Takt, kein Rate-Adjust, kleine Blöcke (Latenz < 20 ms); eine andere
Karte -> Rate-Adjust über den asynchronen Resampler (AsyncSinc/Balanced).

Die Ausgabe ist JSON – das ist gültiges YAML und wird von CamillaDSP als Konfigdatei gelesen.
Alle Schlüssel sind gegen src/config/mod.rs geprüft (siehe schema.py).
"""

from __future__ import annotations

import argparse
import copy
import json
import sys

from . import model, response, schema

ALSA_FORMATS = model.ALSA_FORMATS
VOLUME_RAMP_MS = 150.0
# Sub = (L + R) / 2: zweimal -6,02 dB ergibt bei gleichem Signal auf beiden Kanälen genau 0 dB
SUB_SUM_DB = -6.02
OUTPUT_MIXER = "to_outputs"
LIVE_MIXER = "live_in"
MEASURE_MIXER = "measure_in"

# Logische Ausgänge je Layout: (Schlüssel, Beschriftung, Seite, Weg, Zone)
_OUT = {
    "fl": ("Vorn links", "left", "full", "front"), "fr": ("Vorn rechts", "right", "full", "front"),
    "rl": ("Hinten links", "left", "full", "rear"), "rr": ("Hinten rechts", "right", "full", "rear"),
    "wl": ("Tieftöner links", "left", "woofer", "front"), "wr": ("Tieftöner rechts", "right", "woofer", "front"),
    "ml": ("Mitteltöner links", "left", "mid", "front"), "mr": ("Mitteltöner rechts", "right", "mid", "front"),
    "tl": ("Hochtöner links", "left", "tweeter", "front"), "tr": ("Hochtöner rechts", "right", "tweeter", "front"),
    "sub1": ("Subwoofer 1", "both", "sub", "front"), "sub2": ("Subwoofer 2", "both", "sub", "front"),
}
_LAYOUT_KEYS = {
    "stereo": ("fl", "fr"),
    "stereo_sub": ("fl", "fr", "sub1", "sub2"),
    "front_rear": ("fl", "fr", "rl", "rr"),
    "front_rear_sub": ("fl", "fr", "rl", "rr", "sub1", "sub2"),
    "two_way": ("wl", "wr", "tl", "tr"),
    "two_way_sub": ("wl", "wr", "tl", "tr", "sub1", "sub2"),
    "three_way": ("wl", "wr", "ml", "mr", "tl", "tr"),
}


def _r(value: float) -> float:
    """Auf 4 Stellen runden: so schreibt Python nie die Exponentenform, an der YAML-Leser scheitern."""
    return round(float(value), 4) + 0.0


def channel_roles(layout: str) -> dict:
    """Welche Ausgangskanäle sind links/rechts/vorn/hinten/Sub, und welche Rolle hat jeder?

    n        Anzahl logischer Ausgänge
    left/right   Kanäle der Seite (ohne Sub);  main  Kanäle mit dem einstellbaren Hochpass
                 (Breitband und Tieftöner);  front/rear  Zonen;  sub/woofer/mid/tweeter  Wege
    outputs  [{index, key, label, side, way, zone}] in fester Reihenfolge
    """
    name = model.canonical_layout(layout)
    if not name:
        allowed = ", ".join(k for k in model.LAYOUTS if k not in model.LAYOUT_ALIASES)
        raise ValueError(f"Unbekanntes dsp.layout '{layout}' (erlaubt: {allowed})")
    outputs = []
    for i, key in enumerate(_LAYOUT_KEYS[name]):
        label, side, way, zone = _OUT[key]
        outputs.append({"index": i, "key": key, "label": label, "side": side, "way": way, "zone": zone})
    roles = {"n": len(outputs), "layout": name, "outputs": outputs}
    for side in ("left", "right"):
        roles[side] = [o["index"] for o in outputs if o["side"] == side]
    for zone in ("front", "rear"):
        roles[zone] = [o["index"] for o in outputs if o["zone"] == zone and o["way"] != "sub"]
    for way in ("sub", "woofer", "mid", "tweeter"):
        roles[way] = [o["index"] for o in outputs if o["way"] == way]
    roles["main"] = [o["index"] for o in outputs if o["way"] in ("full", "woofer")]
    return roles


def output_index(layout: str, key) -> int:
    """Index eines logischen Ausgangs aus Schlüssel ("tl") oder Nummer. ValueError wenn unbekannt."""
    outputs = channel_roles(layout)["outputs"]
    if isinstance(key, int) and not isinstance(key, bool) and 0 <= key < len(outputs):
        return key
    for out in outputs:
        if out["key"] == key:
            return out["index"]
    raise ValueError(f"Ausgang '{key}' gibt es im Layout {layout} nicht "
                     f"(vorhanden: {', '.join(o['key'] for o in outputs)})")


def layouts() -> list[dict]:
    """Alle Layouts für die Oberfläche: [{name, label, channels}]."""
    return [{"name": name, "label": model.LAYOUT_LABELS[name], "channels": n}
            for name, n in model.LAYOUTS.items() if name not in model.LAYOUT_ALIASES]


def channel_levels(s: dict, layout: str) -> list[dict]:
    """Pegel je Ausgangskanal: Kanalpegel + Balance + Fader (+ Sub-Pegel), dazu stumm/invertiert."""
    roles = channel_roles(layout)
    per_step = model.LIMITS["balance_db_per_step"]
    out = []
    for ch in range(roles["n"]):
        gain = s["gain_db"][ch]
        mute = False
        inverted = bool(s["invert"][ch])
        if ch in roles["sub"]:
            gain += s["sub"]["gain"]
            mute = not s["sub"]["enabled"]
            inverted = inverted != bool(s["sub"]["invert"])
        else:
            # Balance dämpft die Gegenseite: +10 = ganz rechts -> links -20 dB
            if s["balance"] > 0 and ch in roles["left"]:
                gain -= s["balance"] * per_step
            elif s["balance"] < 0 and ch in roles["right"]:
                gain += s["balance"] * per_step
            if roles["rear"]:
                # Fader: +10 = ganz vorn -> hinten -20 dB
                if s["fader"] > 0 and ch in roles["rear"]:
                    gain -= s["fader"] * per_step
                elif s["fader"] < 0 and ch in roles["front"]:
                    gain += s["fader"] * per_step
        out.append({"gain": _r(gain), "mute": mute, "inverted": inverted})
    return out


# ---------------------------------------------------------------------------------------------
# Hardware: Geräte, Quelle, Kanal-Zuordnung
# ---------------------------------------------------------------------------------------------

def alsa_card(device: str) -> str:
    """Kartenname aus einem ALSA-Gerätenamen: "hw:CARD=DAC,DEV=0" / "plughw:DAC,0" -> "DAC"."""
    name = device.split(":", 1)[1] if ":" in device else device
    first = name.split(",")[0].strip()
    if first.upper().startswith("CARD="):
        first = first[5:]
    return first.strip()


def same_card(a: str, b: str) -> bool:
    return bool(a and b) and alsa_card(a) == alsa_card(b)


def effective_hw(hw: dict | None, dspcfg: dict) -> dict:
    """hw-Block mit aufgelösten Standardwerten: leere Angaben kommen aus der config.toml ([dsp])."""
    base = model.hw_from_config(dspcfg)
    h = model.validate_hw(hw, base)
    out = copy.deepcopy(base)
    for key in ("device", "format", "channels", "map"):
        if h["output"][key] not in ("", 0, []):
            out["output"][key] = h["output"][key]
    if h["layout"]:
        out["layout"] = h["layout"]
    if h["source"]:
        out["source"] = h["source"]
    for key in ("device", "format", "channels", "chunksize"):
        if h["live"][key] not in ("", 0):
            out["live"][key] = h["live"][key]
    out["live"]["left"], out["live"]["right"] = h["live"]["left"], h["live"]["right"]
    if not out["layout"]:
        out["layout"] = "stereo"
    if not out["source"]:
        out["source"] = "player"
    if not out["live"]["channels"]:
        out["live"]["channels"] = 2
    if not out["live"]["chunksize"]:
        out["live"]["chunksize"] = 256
    return out


def _format(dev: dict, fmt: str, what: str) -> None:
    fmt = str(fmt or "")
    if fmt:   # leer = CamillaDSP wählt das beste Format
        if fmt not in ALSA_FORMATS:
            raise ValueError(f"{what} '{fmt}' kennt CamillaDSP nicht (erlaubt: {', '.join(ALSA_FORMATS)})")
        dev["format"] = fmt


def _devices(dspcfg: dict, hw: dict, n_logical: int) -> dict:
    samplerate, chunksize = int(dspcfg["samplerate"]), int(dspcfg["chunksize"])
    if samplerate <= 0 or chunksize <= 0:
        raise ValueError("dsp.samplerate und dsp.chunksize müssen größer als 0 sein")
    out = hw["output"]
    n_play = int(out["channels"]) or n_logical
    if out["map"]:
        if len(out["map"]) < n_logical:
            raise ValueError(f"hw.output.map braucht {n_logical} Einträge für das Layout {hw['layout']}")
        highest = max(out["map"][:n_logical])
        if out["channels"] and highest >= n_play:
            raise ValueError(f"hw.output.map nennt Kanal {highest}, die Karte hat nur {n_play} Kanäle")
        n_play = max(n_play, highest + 1)
    if n_play < n_logical:
        raise ValueError(f"Das Layout {hw['layout']} braucht {n_logical} Kanäle, "
                         f"hw.output.channels ist {n_play}")
    if not out["device"]:
        raise ValueError("hw.output.device (dsp.playback_device) ist leer")
    playback = {"type": "Alsa", "channels": n_play, "device": str(out["device"])}
    _format(playback, out["format"], "hw.output.format")

    devices: dict = {"samplerate": samplerate, "chunksize": chunksize}
    if hw["source"] not in model.SOURCES:
        raise ValueError(f"Unbekannte Quelle hw.source '{hw['source']}' (erlaubt: {', '.join(model.SOURCES)})")
    if hw["source"] == "live":
        live = hw["live"]
        if not live["device"]:
            raise ValueError("hw.live.device ist leer – welcher Eingang soll aufgenommen werden?")
        capture = {"type": "Alsa", "channels": int(live["channels"]), "device": str(live["device"])}
        _format(capture, live["format"], "hw.live.format")
        devices["chunksize"] = int(live["chunksize"])
        if same_card(live["device"], out["device"]):
            # Ein Quarz für Aufnahme und Wiedergabe: nichts zu regeln, kleinster Puffer
            devices["enable_rate_adjust"] = False
            devices["target_level"] = devices["chunksize"]
        else:
            # Zwei Takte: Drift über den asynchronen Resampler ausgleichen (Alsa-Aufnahme ohne
            # Loopback kann ihre Rate nicht selbst anpassen, src/alsa_backend/device.rs)
            devices["enable_rate_adjust"] = True
            devices["resampler"] = {"type": "AsyncSinc", "profile": "Balanced"}
            devices["capture_samplerate"] = samplerate
            devices["target_level"] = 2 * devices["chunksize"]
    else:
        capture = {"type": "Alsa", "channels": 2, "device": str(dspcfg["capture_device"])}
        _format(capture, dspcfg.get("capture_format"), "dsp.capture_format")
        # Gleicht die Taktdrift zwischen Loopback (System-Timer) und DAC (Quarz) aus
        devices["enable_rate_adjust"] = True
        # Soll-Füllstand des Ausgabepuffers: nicht zu knapp, sonst Aussetzer beim Einpendeln
        devices["target_level"] = 2 * chunksize
    devices.update({
        "volume_ramp_time": VOLUME_RAMP_MS,
        # Der Main-Fader kommt nie über max_db – auch nicht, wenn jemand anderes den Websocket bedient
        "volume_limit": _r(dspcfg.get("max_db", 0.0)),
        "capture": capture,
        "playback": playback,
    })
    return devices


def latency_ms(conf: dict) -> float:
    """Geschätzte Laufzeit durch CamillaDSP: (chunksize + target_level) / rate."""
    dev = conf["devices"]
    target = dev.get("target_level", dev["chunksize"])
    return round((dev["chunksize"] + target) / dev["samplerate"] * 1000.0, 1)


def _src(channel: int, gain: float = 0.0) -> dict:
    return {"channel": channel, "gain": gain, "scale": "dB", "inverted": False}


def _mixer(layout: str) -> dict:
    """Stereo-Eingang auf die logischen Ausgänge des Layouts verteilen."""
    roles = channel_roles(layout)
    mapping = []
    for out in roles["outputs"]:
        if out["side"] == "left":
            sources = [_src(0)]
        elif out["side"] == "right":
            sources = [_src(1)]
        else:
            sources = [_src(0, SUB_SUM_DB), _src(1, SUB_SUM_DB)]
        mapping.append({"dest": out["index"], "sources": sources})
    desc = f"Stereo auf {model.LAYOUT_LABELS[roles['layout']]}"
    if roles["sub"]:
        desc += " (Sub = Mono-Summe)"
    return {"description": desc, "channels": {"in": 2, "out": roles["n"]}, "mapping": mapping}


def _live_mixer(live: dict) -> dict | None:
    """Eingangskanäle left/right der Live-Quelle -> Stereo; None, wenn der Eingang schon Stereo ist."""
    n, left, right = int(live["channels"]), int(live["left"]), int(live["right"])
    if n == 2 and (left, right) == (0, 1):
        return None
    if left >= n or right >= n:
        raise ValueError(f"hw.live.left/right müssen kleiner als hw.live.channels ({n}) sein")
    return {"description": "Live-Eingang auf Stereo", "channels": {"in": n, "out": 2},
            "mapping": [{"dest": 0, "sources": [_src(left)]}, {"dest": 1, "sources": [_src(right)]}]}


def _output_mixer(hw: dict, n_logical: int, n_play: int) -> dict | None:
    """Logische Ausgänge auf die physischen Kanäle der Karte (hw.output.map); None bei 1:1."""
    mapping = list(hw["output"]["map"][:n_logical]) or list(range(n_logical))
    if n_play == n_logical and mapping == list(range(n_logical)):
        return None
    return {"description": "Zuordnung auf die Kanäle der Soundkarte",
            "channels": {"in": n_logical, "out": n_play},
            "mapping": [{"dest": phys, "sources": [_src(i)]} for i, phys in enumerate(mapping)]}


# ---------------------------------------------------------------------------------------------
# Filter
# ---------------------------------------------------------------------------------------------

def _peq_filter(entry: dict, fmax: float) -> dict:
    freq = _r(min(entry["freq"], fmax))
    if not entry["enabled"]:
        # Ausgeschaltet = neutrales Filter am selben Platz; so bleibt die Pipeline unverändert
        params = {"type": "Peaking", "freq": freq, "q": 1.0, "gain": 0.0}
    elif entry["type"] == "Notch":
        params = {"type": "Notch", "freq": freq, "q": _r(entry["q"])}
    else:
        params = {"type": entry["type"], "freq": freq, "q": _r(entry["q"]), "gain": _r(entry["gain"])}
    return {"type": "Biquad", "parameters": params}


def _crossover_filter(xo: dict, kind: str, fmax: float, description: str) -> dict:
    """Weichenfilter als BiquadCombo: Linkwitz-Riley (kaskadierte Butterworth-Biquads, Ordnung
    2/4/8) oder Butterworth (1..8) – genau die Typen, die CamillaDSP 4.1.3 selbst anbietet
    (src/filters/biquadcombo.rs)."""
    family = "LinkwitzRiley" if xo["type"] == "LR" else "Butterworth"
    return {"type": "BiquadCombo", "description": description,
            "parameters": {"type": f"{family}{'Highpass' if kind == 'hp' else 'Lowpass'}",
                           "freq": _r(min(xo["freq"], fmax)), "order": int(xo["order"])}}


def _crossover_steps(s: dict, roles: dict, filters: dict, fmax: float) -> list[dict]:
    """Weichen-Schritte je Weg. Nie überbrückt: der Hochpass schützt den Hochtöner."""
    steps: list[dict] = []
    low, mid = s["crossover"]["low"], s["crossover"]["mid"]
    if roles["tweeter"]:
        filters["xo_low_hp"] = _crossover_filter(low, "hp", fmax, "Weiche: Hochpass Hochtöner")
        steps.append({"type": "Filter", "description": "Weiche Hochtöner", "channels": list(roles["tweeter"]),
                      "names": ["xo_low_hp"]})
    if roles["mid"]:
        filters["xo_mid_hp"] = _crossover_filter(mid, "hp", fmax, "Weiche: Hochpass Mitteltöner")
        filters["xo_low_lp"] = _crossover_filter(low, "lp", fmax, "Weiche: Tiefpass Mitteltöner")
        steps.append({"type": "Filter", "description": "Weiche Mitteltöner", "channels": list(roles["mid"]),
                      "names": ["xo_mid_hp", "xo_low_lp"]})
        filters["xo_mid_lp"] = _crossover_filter(mid, "lp", fmax, "Weiche: Tiefpass Tieftöner")
        steps.append({"type": "Filter", "description": "Weiche Tieftöner", "channels": list(roles["woofer"]),
                      "names": ["xo_mid_lp"]})
    elif roles["woofer"]:
        filters["xo_low_lp"] = _crossover_filter(low, "lp", fmax, "Weiche: Tiefpass Tieftöner")
        steps.append({"type": "Filter", "description": "Weiche Tieftöner", "channels": list(roles["woofer"]),
                      "names": ["xo_low_lp"]})
    return steps


def build_config(settings: dict, dspcfg: dict) -> dict:
    """CamillaDSP-Konfiguration als Wörterbuch. `settings` wird vorher geprüft/geklemmt.

    Die Hardware kommt aus settings["hw"]; leere Angaben dort aus `dspcfg` (config.toml [dsp]).
    ValueError, wenn sich daraus keine gültige Konfiguration bauen lässt.
    """
    s = model.validate(settings)
    hw = effective_hw(s["hw"], dspcfg)
    layout = hw["layout"]
    roles = channel_roles(layout)
    n = roles["n"]
    all_ch = list(range(n))
    devices = _devices(dspcfg, hw, n)
    fmax = devices["samplerate"] * 0.45      # Filterfrequenzen müssen unter samplerate/2 bleiben

    loud = s["loudness"]
    filters: dict = {
        "headroom": {"type": "Gain", "description": "Reserve für Anhebungen",
                     "parameters": {"gain": 0.0, "scale": "dB"}},
        # Ausgeschaltet = Anhebung 0 (statt den Filter zu entfernen): keine neue Pipeline nötig
        "loudness": {"type": "Loudness", "description": "Gehörrichtige Lautstärke am Main-Fader",
                     "parameters": {"fader": "Main", "reference_level": _r(loud["reference_db"]),
                                    "low_boost": _r(loud["low_boost"] if loud["enabled"] else 0.0),
                                    "high_boost": _r(loud["high_boost"] if loud["enabled"] else 0.0),
                                    "attenuate_mid": False}},
        "bass": {"type": "Biquad", "parameters": {
            "type": "Lowshelf", "freq": _r(min(model.BASS_FREQ, fmax)), "q": model.SHELF_Q,
            "gain": _r(s["bass"])}},
        "treble": {"type": "Biquad", "parameters": {
            "type": "Highshelf", "freq": _r(min(model.TREBLE_FREQ, fmax)), "q": model.SHELF_Q,
            "gain": _r(s["treble"])}},
    }
    common = ["headroom", "loudness", "bass", "treble"]
    for i, (freq, gain) in enumerate(zip(model.BANDS, s["eq"]), start=1):
        filters[f"eq_{i}"] = {"type": "Biquad", "parameters": {
            "type": "Peaking", "freq": _r(min(freq, fmax)), "q": model.EQ_Q, "gain": _r(gain)}}
        common.append(f"eq_{i}")

    # Korrektur: "both" auf allen Kanälen, "left"/"right" auf der Seite, sonst auf genau einem Ausgang
    peq_side: dict[str, list[str]] = {"left": [], "right": []}
    peq_out: dict[str, list[str]] = {}
    for i, entry in enumerate(s["peq"], start=1):
        filters[f"peq_{i}"] = _peq_filter(entry, fmax)
        channel = entry["channel"]
        if channel == "both":
            common.append(f"peq_{i}")
        elif channel in peq_side:
            peq_side[channel].append(f"peq_{i}")
        elif channel in _LAYOUT_KEYS[roles["layout"]]:
            peq_out.setdefault(channel, []).append(f"peq_{i}")
        # PEQ für einen Ausgang, den dieses Layout nicht hat: bleibt gespeichert, wirkt nicht

    pipeline: list[dict] = []
    mixers: dict = {}
    if hw["source"] == "live":
        live_mixer = _live_mixer(hw["live"])
        if live_mixer is not None:
            mixers[LIVE_MIXER] = live_mixer
            pipeline.append({"type": "Mixer", "name": LIVE_MIXER})
    if n > 2:
        mixers[f"to_{layout}"] = _mixer(layout)
        pipeline.append({"type": "Mixer", "name": f"to_{layout}"})
    pipeline.append({"type": "Filter", "description": "Headroom, Loudness, Klangregler, Equalizer",
                     "channels": all_ch, "names": common})
    for side in ("left", "right"):
        if peq_side[side]:
            pipeline.append({"type": "Filter", "description": f"Fahrzeugkorrektur {side}",
                             "channels": list(roles[side]), "names": peq_side[side]})
    for out in roles["outputs"]:
        if out["key"] in peq_out:
            pipeline.append({"type": "Filter", "description": f"Korrektur {out['key']}",
                             "channels": [out["index"]], "names": peq_out[out["key"]]})

    hp = s["highpass"]
    filters["highpass"] = {"type": "BiquadCombo", "description": "Hochpass für die Lautsprecher",
                           "parameters": {"type": "LinkwitzRileyHighpass",
                                          "freq": _r(min(hp["freq"], fmax)), "order": int(hp["order"])}}
    pipeline.append({"type": "Filter", "description": "Hochpass", "channels": list(roles["main"]),
                     "names": ["highpass"], "bypassed": not hp["enabled"]})
    pipeline.extend(_crossover_steps(s, roles, filters, fmax))
    filters["subsonic"] = {"type": "Biquad", "description": "Schutz vor Membranhub ganz unten",
                           "parameters": {"type": "Highpass", "freq": _r(min(s["subsonic"]["freq"], fmax)),
                                          "q": model.SUBSONIC_Q}}
    pipeline.append({"type": "Filter", "description": "Subsonic", "channels": all_ch,
                     "names": ["subsonic"], "bypassed": not s["subsonic"]["enabled"]})
    if roles["sub"]:
        filters["sub_lowpass"] = {"type": "BiquadCombo", "description": "Tiefpass für den Subwoofer",
                                  "parameters": {"type": "LinkwitzRileyLowpass",
                                                 "freq": _r(min(s["sub"]["lowpass"], fmax)),
                                                 "order": model.SUB_LOWPASS_ORDER}}
        pipeline.append({"type": "Filter", "description": "Subwoofer-Tiefpass",
                         "channels": list(roles["sub"]), "names": ["sub_lowpass"]})

    for ch, level in enumerate(channel_levels(s, layout)):
        filters[f"level_{ch}"] = {"type": "Gain", "parameters": {
            "gain": level["gain"], "scale": "dB", "inverted": level["inverted"], "mute": level["mute"]}}
        filters[f"delay_{ch}"] = {"type": "Delay", "parameters": {
            "delay": _r(s["delay_ms"][ch]), "unit": "ms", "subsample": False}}
        pipeline.append({"type": "Filter", "description": f"Pegel und Laufzeit Kanal {ch}",
                         "channels": [ch], "names": [f"level_{ch}", f"delay_{ch}"]})

    # In CamillaDSP 4.1.3 ist "Limiter" ein Clipper. soft_clip bleibt aus: die weiche Kennlinie
    # verformt das Signal schon unterhalb der Schwelle (src/filters/limiter.rs).
    filters["limiter"] = {"type": "Limiter", "description": "Sicherheitsnetz gegen Übersteuern",
                          "parameters": {"clip_limit": _r(s["limiter"]["clip_db"]), "soft_clip": False}}
    pipeline.append({"type": "Filter", "description": "Limiter", "channels": all_ch,
                     "names": ["limiter"], "bypassed": not s["limiter"]["enabled"]})

    output_mixer = _output_mixer(hw, n, devices["playback"]["channels"])
    if output_mixer is not None:
        mixers[OUTPUT_MIXER] = output_mixer
        pipeline.append({"type": "Mixer", "name": OUTPUT_MIXER})

    conf: dict = {
        "title": "Soundpi",
        "description": f"Von soundpi-core erzeugt (Layout {layout}, Quelle {hw['source']}) - nicht von Hand ändern",
        "devices": devices,
        "filters": filters,
        "pipeline": pipeline,
    }
    if mixers:
        conf["mixers"] = mixers
    filters["headroom"]["parameters"]["gain"] = headroom_db(conf, s, dspcfg)
    return conf


def headroom_db(conf: dict, settings: dict, dspcfg: dict) -> float:
    """Wert des Headroom-Stellers: fest eingestellt oder automatisch aus dem Frequenzgang."""
    if settings["headroom"] == "auto":
        return _r(response.auto_headroom(conf, float(dspcfg.get("max_db", 0.0))))
    return _r(min(0.0, settings["headroom"]))


# ---------------------------------------------------------------------------------------------
# Mess-Konfiguration (für soundpi.measure)
# ---------------------------------------------------------------------------------------------

def measure_config(settings: dict, dspcfg: dict, target, reference=None, corrected: bool = False) -> dict:
    """Konfiguration zum Einmessen eines Ausgangs.

    Eingang A (links) -> Referenz-Ausgang, Eingang B (rechts) -> Ziel-Ausgang, alle anderen
    Ausgänge stumm. Weichen und Schutz-Hochpass bleiben, Geschmacks-EQ und Loudness sind aus,
    Balance/Fader neutral, Headroom 0 dB; mit corrected=True bleiben die Korrektur-PEQs des
    Ziel-Ausgangs (both, seine Seite, sein Schlüssel) aktiv. Aufgenommen wird immer vom Loopback
    (Quelle "player"): das Messsignal kommt aus Soundpi selbst, nicht vom Live-Eingang.
    Die Lautstärke (Main-Fader) setzt der Aufrufer.
    """
    s = model.validate(settings)
    hw = effective_hw(s["hw"], dspcfg)
    roles = channel_roles(hw["layout"])
    t = output_index(hw["layout"], target)
    r = None if reference is None else output_index(hw["layout"], reference)
    out = roles["outputs"][t]
    keep = {"both", out["side"], out["key"]} if corrected else set()
    m = {**s, "eq": [0.0] * len(model.BANDS), "bass": 0.0, "treble": 0.0,
         "loudness": {**s["loudness"], "enabled": False}, "balance": 0.0, "fader": 0.0,
         "peq": [e for e in s["peq"] if e["channel"] in keep], "headroom": 0.0,
         "hw": {**hw, "source": "player"}}
    if out["way"] == "sub":
        m["sub"] = {**s["sub"], "enabled": True}
    conf = build_config(m, dspcfg)
    n = roles["n"]
    # Eingangs-Mixer ersetzen: nur Ziel (und Referenz) bekommen Signal
    # Referenz = Ziel ist erlaubt (Messung des Referenz-Lautsprechers selbst): Chirps und Sweep
    # liegen zeitlich getrennt, beide Eingänge gehen dann auf denselben Ausgang.
    mapping = [{"dest": t, "sources": [_src(1)] + ([_src(0)] if r == t else [])}]
    if r is not None and r != t:
        mapping.insert(0, {"dest": r, "sources": [_src(0)]})
    conf.setdefault("mixers", {})
    conf["mixers"].pop(f"to_{hw['layout']}", None)
    conf["mixers"][MEASURE_MIXER] = {"description": "Messung: A -> Referenz, B -> Ziel",
                                     "channels": {"in": 2, "out": n}, "mapping": mapping}
    conf["pipeline"] = [step for step in conf["pipeline"]
                        if not (step["type"] == "Mixer" and step["name"] == f"to_{hw['layout']}")]
    conf["pipeline"].insert(0, {"type": "Mixer", "name": MEASURE_MIXER})
    for ch in range(n):
        if ch not in (t, r):
            conf["filters"][f"level_{ch}"]["parameters"]["mute"] = True
    conf["description"] = f"Messung Ausgang {out['key']} (Referenz {None if r is None else roles['outputs'][r]['key']})"
    conf["filters"]["headroom"]["parameters"]["gain"] = 0.0
    return conf


def config_text(conf: dict) -> str:
    """Konfiguration als JSON-Text (gültiges YAML) für die Datei dsp.config_file."""
    return json.dumps(conf, ensure_ascii=False, indent=1) + "\n"


# ---------------------------------------------------------------------------------------------
# Aufruf als Programm (nutzt der Installer, damit CamillaDSP schon vor soundpi-core starten kann)
# ---------------------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    from .. import config as sp_config
    from ..util import write_atomic

    ap = argparse.ArgumentParser(prog="python -m soundpi.dsp.build",
                                 description="CamillaDSP-Konfiguration für Soundpi erzeugen")
    ap.add_argument("--config", help="Soundpi-Konfiguration (Standard: $SOUNDPI_CONFIG bzw. "
                                     f"{sp_config.DEFAULT_PATH})")
    ap.add_argument("--settings", help="Klang-Einstellungen (dsp.json); ohne Angabe: Standardwerte")
    ap.add_argument("--out", help="Zieldatei, wird in einem Zug ersetzt")
    ap.add_argument("--print", action="store_true", dest="show", help="Konfiguration ausgeben")
    args = ap.parse_args(argv)
    if not args.out and not args.show:
        ap.error("--out DATEI oder --print angeben")

    cfg = sp_config.load(args.config)
    settings = model.load(args.settings, cfg["dsp"]) if args.settings else model.defaults()
    try:
        conf = build_config(settings, cfg["dsp"])
    except (ValueError, KeyError, TypeError) as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1
    errors = schema.check(conf)
    if errors:
        print("Fehler: erzeugte Konfiguration ist ungültig:\n  " + "\n  ".join(errors), file=sys.stderr)
        return 1
    text = config_text(conf)
    if args.out:
        write_atomic(args.out, text)
    if args.show:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
