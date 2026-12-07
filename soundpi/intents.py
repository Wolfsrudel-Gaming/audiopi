"""Deutsche Sprachbefehle -> Intent. Bewusst regelbasiert: schnell, offline, nachvollziehbar.

Vosk liefert Kleinbuchstaben und Zahlen als Wörter ("fünf minuten"), deshalb gibt es
hier einen kleinen Zahlwort-Parser.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_UNITS = {
    "null": 0, "ein": 1, "eins": 1, "eine": 1, "einen": 1, "einer": 1, "zwei": 2, "zwo": 2,
    "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7, "acht": 8, "neun": 9,
}
_TEENS = {
    "zehn": 10, "elf": 11, "zwölf": 12, "dreizehn": 13, "vierzehn": 14, "fünfzehn": 15,
    "sechzehn": 16, "siebzehn": 17, "achtzehn": 18, "neunzehn": 19,
}
_TENS = {
    "zwanzig": 20, "dreißig": 30, "dreissig": 30, "vierzig": 40, "fünfzig": 50,
    "sechzig": 60, "siebzig": 70, "achtzig": 80, "neunzig": 90,
}
_UNIT_STEMS = {"ein": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6,
               "sieben": 7, "sieb": 7, "acht": 8, "neun": 9}


def word_to_number(word: str) -> int | None:
    """Ein einzelnes Wort ('25', 'fünfundzwanzig', 'hundert') in eine Zahl umwandeln."""
    w = word.strip().lower()
    if w.isdigit():
        return int(w)
    if w in ("halbe", "halben"):
        return None
    total = 0
    if w.startswith(("hundert", "einhundert")):
        total = 100
        w = w.removeprefix("ein").removeprefix("hundert").removeprefix("und")
        if not w:
            return total
    if w in _UNITS:
        return total + _UNITS[w]
    if w in _TEENS:
        return total + _TEENS[w]
    if w in _TENS:
        return total + _TENS[w]
    if "und" in w:
        unit, _, tens = w.partition("und")
        if unit in _UNIT_STEMS and tens in _TENS:
            return total + _UNIT_STEMS[unit] + _TENS[tens]
    return None


def extract_number(tokens: list[str]) -> int | None:
    """Erste Zahl in einer Tokenliste finden, auch zusammengesetzt ('fünf und zwanzig')."""
    for i, tok in enumerate(tokens):
        n = word_to_number(tok)
        if n is None:
            continue
        # "fünf und zwanzig" (von Vosk getrennt erkannt)
        if n < 10 and i + 2 < len(tokens) and tokens[i + 1] == "und":
            tens = word_to_number(tokens[i + 2])
            if tens is not None and tens % 10 == 0 and 20 <= tens <= 90:
                return n + tens
        # "hundert" allein nach Zahl ("ein hundert")
        if i + 1 < len(tokens) and tokens[i + 1] == "hundert" and n < 10:
            return n * 100
        return n
    return None


@dataclass
class Intent:
    name: str
    slots: dict = field(default_factory=dict)
    text: str = ""


# Typische Fehlhörer/Verschmelzungen der kleinen Vosk-Modelle
_FIXES = [
    (r"\b(spiele?|mach|starte)(musik|radio|was|weiter|lauter|leiser)\b", r"\1 \2"),
    (r"^(?:shop|schopp|top|stop|stoppt|stoppe)$", "stopp"),
    (r"\bein slave\b", "eins live"),
    (r"\bnächste lied\b", "nächstes lied"),
]


def normalize(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^\wäöü%\s-]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    for pattern, repl in _FIXES:
        text = re.sub(pattern, repl, text)
    return text


# Wortschatz für den zweiten, eingeschränkten Erkenner (Vosk-Grammatik). Freie Begriffe
# (Interpreten) erkennt der normale Erkenner; dieser hilft bei kurzen Befehlen.
GRAMMAR_WORDS = """
spiel spiele mach starte stopp stop halt pause anhalten weiter fortsetzen aus an ab
nächstes nächster nächste vorheriges vorheriger zurück lied titel song überspringen
lauter leiser viel etwas lautstärke auf prozent stumm ton musik radio sender playlist
von die der das den ein eine einen bitte mal noch jetzt
timer wecker minute minuten sekunde sekunden stunde stunden halbe viertelstunde stell stelle
für abbrechen löschen wie lange spät ist es uhr uhrzeit welcher tag datum heute
wetter morgen was läuft gerade kannst du hilfe
auf bei über spotify tidal youtube bluetooth koppeln verbinden trennen
anruf anrufen annehmen abnehmen rangehen auflegen ablehnen gespräch telefon wahlwiederholung
""".split() + list(_UNITS) + list(_TEENS) + list(_TENS) + ["hundert", "und"]


_FILLER = r"(?:bitte |mal |doch |jetzt |noch |mir |uns |einfach )*"
_PLAY_VERB = r"(?:spiel|spiele|spielt|abspielen|leg|lege|mach|mache|starte|start|hör|höre|hören)"


def _has(text: str, *words: str) -> bool:
    return any(re.search(rf"\b{w}\b", text) for w in words)


def parse(raw: str) -> Intent:
    text = normalize(raw)
    tokens = text.split()
    if not text:
        return Intent("none", text=raw)

    def intent(name: str, **slots) -> Intent:
        return Intent(name, slots, raw)

    # --- Telefonat (Freisprechen) ----------------------------------------
    if _has(text, "auflegen", "aufgelegt", "ablehnen", "wegdrücken") \
            or (_has(text, "anruf", "gespräch", "telefonat") and _has(text, "beenden", "beende", "aus")):
        return intent("call_hangup")
    if _has(text, "annehmen", "abnehmen", "rangehen", "ran gehen", "entgegennehmen") \
            or (_has(text, "anruf", "telefon") and _has(text, "an", "ja")):
        return intent("call_answer")
    if _has(text, "wahlwiederholung") or (_has(text, "nochmal", "noch mal", "erneut", "wieder", "zuletzt")
                                          and _has(text, "anrufen", "anruf", "wählen", "nummer")):
        return intent("call_redial")

    # --- Party-Modus --------------------------------------------------------
    if _has(text, "party", "partymodus", "party-modus", "partymode", "feiern"):
        off = _has(text, "aus", "beenden", "stopp", "stop", "vorbei", "ende", "schluss")
        return intent("party", on=not off)

    # --- Wunschbox ----------------------------------------------------------
    if _has(text, "wunschbox", "wunschliste", "wünsche", "wunsch"):
        if _has(text, "einreihen", "abspielen", "spielen", "spiel", "nächster", "nächsten", "erfüllen", "dran"):
            return intent("wish_queue")
        if _has(text, "zu", "schließen", "schliessen", "aus", "sperren", "dicht"):
            return intent("wishes", on=False)
        return intent("wishes", on=True)

    # --- Karaoke ----------------------------------------------------------
    if _has(text, "karaoke", "gesang raus", "ohne gesang", "instrumental", "gesang weg"):
        off = _has(text, "aus", "beenden", "stopp", "stop", "wieder rein", "mit gesang")
        return intent("karaoke", on=not off)
    if _has(text, "gesang") and _has(text, "rein", "an", "zurück", "wieder", "mit gesang"):
        return intent("karaoke", on=False)

    # --- Bluetooth --------------------------------------------------------
    if _has(text, "bluetooth", "blue tooth", "blutooth"):
        if _has(text, "trennen", "aus", "beenden", "abmelden"):
            return intent("bt_disconnect")
        return intent("bt_pair")

    # --- Alarm / Timer ----------------------------------------------------
    if _has(text, "timer", "wecker", "kurzzeitwecker", "eieruhr"):
        if _has(text, "stopp", "stop", "abbrechen", "lösch", "lösche", "löschen", "beenden", "aus"):
            return intent("timer_cancel")
        if _has(text, "wie lange", "wie viel", "wieviel", "restzeit", "noch"):
            return intent("timer_status")
        seconds = _parse_duration(tokens)
        if seconds:
            return intent("timer_set", seconds=seconds)
        return intent("timer_status")

    # --- Lautstärke -------------------------------------------------------
    if _has(text, "stumm", "ton aus", "mute", "stummschalten"):
        return intent("mute")
    if _has(text, "ton an", "laut schalten"):
        return intent("unmute")
    if _has(text, "lautstärke", "volume", "lautstaerke") or re.search(r"\bauf \S+ prozent\b", text):
        n = extract_number(tokens)
        if n is not None:
            return intent("volume_set", value=max(0, min(100, n)))
        if _has(text, "hoch", "rauf", "lauter", "erhöhen", "mehr"):
            return intent("volume_change", steps=1)
        if _has(text, "runter", "leiser", "senken", "weniger"):
            return intent("volume_change", steps=-1)
        return intent("volume_status")
    if _has(text, "lauter", "leiser"):
        steps = 2 if _has(text, "viel", "deutlich", "etwas mehr") else 1
        return intent("volume_change", steps=steps if "lauter" in text else -steps)

    # --- Info -------------------------------------------------------------
    if _has(text, "wie spät", "uhrzeit", "wie viel uhr", "wieviel uhr", "welche zeit"):
        return intent("time")
    if _has(text, "datum", "welcher tag", "welchen tag", "der wievielte", "welches datum"):
        return intent("date")
    if _has(text, "wetter", "temperatur", "regnet", "regen", "wie warm", "wie kalt"):
        day = "morgen" if _has(text, "morgen") else "heute"
        return intent("weather", day=day)
    if _has(text, "was läuft", "was spielt", "welches lied", "welcher song", "wer singt",
            "was ist das für", "wie heisst das lied", "wie heißt das lied"):
        return intent("now_playing")
    if _has(text, "was kannst du", "hilfe", "welche befehle"):
        return intent("help")

    # --- Transport --------------------------------------------------------
    if re.fullmatch(rf"{_FILLER}(?:stopp?|halt|pause|pausieren|anhalten|ruhe|aus|musik aus|"
                    rf"musik stopp?|hör auf|aufhören|sei still)(?: bitte)?", text):
        return intent("pause")
    if _has(text, "pause", "pausieren", "anhalten") and not _has(text, "keine pause"):
        return intent("pause")
    if _has(text, "nächste", "nächstes", "nächster", "nächsten", "überspringen", "skip", "skippen"):
        return intent("next")
    if _has(text, "vorherige", "vorheriges", "vorheriger", "letzte lied", "letztes lied",
            "noch mal", "nochmal", "von vorne"):
        return intent("prev")
    if re.fullmatch(rf"{_FILLER}(?:weiter|weiterspielen|weiter spielen|fortsetzen|play|"
                    rf"mach weiter|spiel weiter|musik an|abspielen)(?: bitte)?", text):
        return intent("resume")

    # --- Abspielen --------------------------------------------------------
    m = re.match(rf"^{_FILLER}{_PLAY_VERB}\b\s*{_FILLER}(.*)$", text)
    if m or text.startswith(("radio ", "sender ")):
        rest = (m.group(1) if m else text).strip()
        rest = re.sub(r"\b(ab|an|vor|ein)$", "", rest).strip()
        return _parse_play(rest, intent)

    return Intent("unknown", {}, raw)


# "… auf Spotify", "… von Tidal", "… bei YouTube Music"
_SERVICE_RE = re.compile(
    r"\s+(?:auf|bei|über|von|mit|aus|in)\s+(?:der |dem )?"
    r"(spotify|tidal|youtube(?: music)?|you tube(?: music)?|yt music)$")
SERVICE_DOMAINS = {"spotify": "spotify", "tidal": "tidal"}


def _service(word: str) -> str:
    return SERVICE_DOMAINS.get(word, "ytmusic")


def _parse_play(rest: str, intent) -> Intent:
    rest = re.sub(r"^(?:etwas|was|irgendwas|ein bisschen|ein wenig)\s*", "", rest)
    m = _SERVICE_RE.search(rest)
    if m:
        service = _service(m.group(1))
        query = rest[:m.start()].strip()
        query = re.sub(r"^(?:musik|lieder|songs|das album|album|die playlist|playlist|was|etwas)"
                       r"(?: (?:von|vom))?\s*", "", query)
        query = re.sub(r"^(?:von|vom|das|den|die|der) ", "", query).strip()
        return intent("play_query", query=query, service=service)
    if rest in ("", "musik", "die musik", "meine musik", "lieder", "songs", "zufällig",
                "zufallsmusik", "irgendwas", "mix", "shuffle"):
        return intent("play_library")
    radio = re.match(r"^(?:das |den )?(?:radio|sender|radiosender)\s*(.*)$", rest)
    if radio:
        return intent("play_radio", query=radio.group(1).strip())
    pl = re.match(r"^(?:die |meine )?playlist\s+(.*)$", rest)
    if pl:
        return intent("play_playlist", query=pl.group(1).strip())
    rest = re.sub(r"^(?:musik|lieder|songs|das album|album|was|etwas) (?:von|vom) ", "", rest)
    rest = re.sub(r"^(?:von|vom|das|den|die|der) ", "", rest)
    rest = re.sub(r" (?:auf|im) (?:radio|soundpi)$", "", rest)
    return intent("play_query", query=rest)


def _parse_duration(tokens: list[str]) -> int:
    """'fünf minuten', 'eine halbe stunde', 'eine stunde und zehn minuten' -> Sekunden."""
    text = " ".join(tokens)
    if re.search(r"\bhalbe(?:n)? stunde\b", text):
        return 1800
    if re.search(r"\bviertel ?stunde\b", text):
        return 900
    total, number = 0, None
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        n = word_to_number(tok)
        if n is not None:
            # "fünf und zwanzig"
            if n < 10 and i + 2 < len(tokens) and tokens[i + 1] == "und":
                tens = word_to_number(tokens[i + 2])
                if tens is not None and tens % 10 == 0 and tens >= 20:
                    n += tens
                    i += 2
            number = n
        elif tok.startswith("stunde"):
            total += (number or 1) * 3600
            number = None
        elif tok.startswith("minute"):
            total += (number or 1) * 60
            number = None
        elif tok.startswith("sekunde"):
            total += (number or 1)
            number = None
        i += 1
    if total == 0 and number:
        total = number * 60  # "Timer fünf" -> Minuten
    return total


HELP_TEXT = (
    "Du kannst zum Beispiel sagen: Spiel Deutschlandfunk. Spiel Musik von einer Band. "
    "Lauter, leiser oder Lautstärke auf vierzig. Nächstes Lied. Stopp. "
    "Stell einen Timer auf fünf Minuten. Wie spät ist es? Wie wird das Wetter?"
)
