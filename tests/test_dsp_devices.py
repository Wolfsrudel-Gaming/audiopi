"""ALSA-Geräte aus einem nachgebauten /proc/asound (tests/fixtures/proc_asound)."""

from pathlib import Path

from soundpi.dsp import devices

FIXTURE = Path(__file__).parent / "fixtures" / "proc_asound"


def test_scan_lists_outputs_and_inputs_without_loopback(monkeypatch):
    monkeypatch.setenv("SOUNDPI_PROC_ASOUND", str(FIXTURE))
    found = devices.scan()
    assert set(found) == {"outputs", "inputs"}
    assert [d["device"] for d in found["outputs"]] == ["hw:CARD=wm8960soundcard,DEV=0", "hw:CARD=UMC404HD,DEV=0"]
    assert [d["device"] for d in found["inputs"]] == ["hw:CARD=wm8960soundcard,DEV=0", "hw:CARD=UMC404HD,DEV=0"]
    wm, usb = found["outputs"]
    # I2S-Codec: /proc kennt die Fähigkeiten nicht -> leer = unbekannt
    assert wm == {"device": "hw:CARD=wm8960soundcard,DEV=0", "card": "wm8960soundcard",
                  "name": "bcm2835-i2s-wm8960-hifi wm8960-hifi-0", "channels": [], "formats": [], "rates": [], "usb": False}
    assert usb["card"] == "UMC404HD" and usb["usb"] is True and usb["name"] == "USB Audio"
    assert usb["channels"] == [4] and usb["formats"] == ["S16_LE", "S32_LE"]
    assert usb["rates"] == [44100, 48000, 88200, 96000, 176400, 192000]
    assert found["inputs"][1]["formats"] == ["S32_LE"] and found["inputs"][1]["channels"] == [4]
    assert all(d["card"] != "Loopback" for d in found["outputs"] + found["inputs"])


def test_scan_with_explicit_root_and_missing_tree(tmp_path):
    assert devices.scan(FIXTURE)["outputs"][1]["usb"] is True
    assert devices.scan(tmp_path / "gibt_es_nicht") == {"outputs": [], "inputs": []}
    # Karte ohne PCM-Verzeichnisse und kaputte Zeilen stören nicht
    (tmp_path / "cards").write_text(" 0 [Foo            ]: Bar - Baz\n      Beschreibung\nunsinn\n")
    assert devices.scan(tmp_path) == {"outputs": [], "inputs": []}
    (tmp_path / "card0" / "pcm0p").mkdir(parents=True)
    out = devices.scan(tmp_path)["outputs"]
    assert out == [{"device": "hw:CARD=Foo,DEV=0", "card": "Foo", "name": "Baz – Beschreibung", "channels": [],
                    "formats": [], "rates": [], "usb": False}]


def test_parsers():
    cards = devices.parse_cards(" 3 [DAC            ]: USB-Audio - DAC\n                      Firma DAC at usb-1\n")
    assert cards == [{"index": 3, "id": "DAC", "driver": "USB-Audio", "description": "DAC – Firma DAC at usb-1"}]
    stream = devices.parse_stream("Playback:\n  Interface 1\n    Format: S16_LE S24_3LE\n    Channels: 2\n"
                                  "    Rates: 44100, 48000\n  Interface 1\n    Format: S32_LE\n    Channels: 8\n"
                                  "    Rates: 96000\n")
    assert stream == {"Playback": {"channels": [2, 8], "formats": ["S16_LE", "S24_3LE", "S32_LE"],
                                   "rates": [44100, 48000, 96000]}}
    assert devices.parse_stream("") == {} and devices.parse_cards("") == []
