import pytest

from soundpi.intents import extract_number, parse, word_to_number


@pytest.mark.parametrize("word,num", [
    ("fünf", 5), ("zwölf", 12), ("zwanzig", 20), ("fünfundzwanzig", 25),
    ("siebenundachtzig", 87), ("hundert", 100), ("40", 40), ("eine", 1), ("banane", None),
])
def test_word_to_number(word, num):
    assert word_to_number(word) == num


def test_extract_split_number():
    assert extract_number("lautstärke auf fünf und dreißig".split()) == 35


@pytest.mark.parametrize("text,name,slots", [
    ("stopp", "pause", {}),
    ("pause bitte", "pause", {}),
    ("weiter", "resume", {}),
    ("nächstes lied", "next", {}),
    ("überspringen", "next", {}),
    ("vorheriges lied", "prev", {}),
    ("lauter", "volume_change", {"steps": 1}),
    ("viel leiser", "volume_change", {"steps": -2}),
    ("lautstärke auf vierzig", "volume_set", {"value": 40}),
    ("lautstärke auf fünfundsechzig prozent", "volume_set", {"value": 65}),
    ("mach die lautstärke hoch", "volume_change", {"steps": 1}),
    ("stumm", "mute", {}),
    ("wie spät ist es", "time", {}),
    ("welches datum haben wir", "date", {}),
    ("wie wird das wetter morgen", "weather", {"day": "morgen"}),
    ("stell einen timer auf fünf minuten", "timer_set", {"seconds": 300}),
    ("timer für eine halbe stunde", "timer_set", {"seconds": 1800}),
    ("timer eine stunde und zehn minuten", "timer_set", {"seconds": 4200}),
    ("timer dreißig sekunden", "timer_set", {"seconds": 30}),
    ("timer fünf und zwanzig minuten", "timer_set", {"seconds": 1500}),
    ("timer abbrechen", "timer_cancel", {}),
    ("wie lange läuft der timer noch", "timer_status", {}),
    ("spiel musik", "play_library", {}),
    ("spiel was", "play_library", {}),
    ("spiel deutschlandfunk", "play_query", {"query": "deutschlandfunk"}),
    ("spiele radio eins live", "play_radio", {"query": "eins live"}),
    ("mach radio an", "play_radio", {"query": ""}),
    ("spiel musik von den beatles", "play_query", {"query": "beatles"}),
    ("spiel die playlist sonntag", "play_playlist", {"query": "sonntag"}),
    ("bitte spiel mal queen", "play_query", {"query": "queen"}),
    ("was läuft gerade", "now_playing", {}),
    ("was kannst du", "help", {}),
    ("erzähl einen witz", "unknown", {}),
    ("", "none", {}),
])
def test_parse(text, name, slots):
    intent = parse(text)
    assert intent.name == name, intent
    for key, value in slots.items():
        assert intent.slots.get(key) == value, intent


@pytest.mark.parametrize("text,query,service", [
    ("spiel queen auf spotify", "queen", "spotify"),
    ("spiel musik von adele auf tidal", "adele", "tidal"),
    ("spiel die playlist chill bei youtube music", "chill", "ytmusic"),
    ("spiele das album thriller von spotify", "thriller", "spotify"),
    ("spiel billie eilish auf youtube", "billie eilish", "ytmusic"),
])
def test_play_with_service(text, query, service):
    intent = parse(text)
    assert intent.name == "play_query", intent
    assert intent.slots == {"query": query, "service": service}


@pytest.mark.parametrize("text,name", [
    ("bluetooth koppeln", "bt_pair"),
    ("mach bluetooth an", "bt_pair"),
    ("bluetooth trennen", "bt_disconnect"),
    ("anruf annehmen", "call_answer"),
    ("ran gehen", "call_answer"),
    ("auflegen", "call_hangup"),
    ("anruf ablehnen", "call_hangup"),
    ("gespräch beenden", "call_hangup"),
    ("wahlwiederholung", "call_redial"),
    ("ruf nochmal die letzte nummer an", "call_redial"),
])
def test_bluetooth_intents(text, name):
    assert parse(text).name == name


@pytest.mark.parametrize("text,on", [
    ("karaoke", True),
    ("gesang raus", True),
    ("mach den gesang weg", True),
    ("karaoke aus", False),
    ("gesang wieder rein", False),
    ("mit gesang bitte", False),
])
def test_karaoke_intents(text, on):
    i = parse(text)
    assert i.name == "karaoke" and i.slots == {"on": on}


@pytest.mark.parametrize("text,name,slots", [
    ("wunschbox auf", "wishes", {"on": True}),
    ("mach die wunschbox zu", "wishes", {"on": False}),
    ("wunschbox schließen", "wishes", {"on": False}),
    ("nächsten wunsch einreihen", "wish_queue", {}),
    ("spiel den wunsch", "wish_queue", {}),
])
def test_wish_intents(text, name, slots):
    i = parse(text)
    assert i.name == name and i.slots == slots
