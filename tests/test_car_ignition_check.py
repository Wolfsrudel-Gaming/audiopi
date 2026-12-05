"""scripts/ignition-check.sh mit nachgebautem pinctrl/reboot (das Skript selbst ist experimentell)."""

import os
import stat
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "ignition-check.sh"


@pytest.fixture
def box(tmp_path):
    """Verzeichnis mit falschem `pinctrl`, `reboot` und `sleep`; liefert eine Start-Funktion."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    called = tmp_path / "reboot-gerufen"

    def tool(name, body):
        path = bindir / name
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(path.stat().st_mode | stat.S_IEXEC)

    tool("reboot", f'echo "$@" > "{called}"\n')
    tool("sleep", "exit 0\n")

    def run(action="poweroff", pinctrl='echo "27: ip    pu | lo // GPIO27 = input"',
            env_text="IGNITION_PIN=27\nIGNITION_ACTIVE_LOW=1\n", with_pinctrl=True):
        if with_pinctrl:
            tool("pinctrl", f'echo "$@" >> "{tmp_path}/pinctrl-args"\n{pinctrl}\n')
        elif (bindir / "pinctrl").exists():
            (bindir / "pinctrl").unlink()
        env_file = tmp_path / "car-ignition.env"
        if env_text is None:
            env_file.unlink(missing_ok=True)
        else:
            env_file.write_text(env_text)
        if called.exists():
            called.unlink()
        # PATH nur mit den nachgebauten Werkzeugen; das Skript hängt die Systempfade selbst an
        env = {"PATH": str(bindir), "SOUNDPI_IGNITION_ENV": str(env_file),
               "SOUNDPI_KMSG": str(tmp_path / "kmsg-gibt-es-nicht")}
        proc = subprocess.run(["/bin/sh", str(SCRIPT), action], env=env, capture_output=True,
                              text=True, timeout=20)
        assert proc.returncode == 0, proc.stderr
        return called.read_text().strip() if called.exists() else None, proc
    return run, tmp_path


def test_script_is_executable():
    assert os.access(SCRIPT, os.X_OK)


def test_reboots_when_ignition_is_back(box):
    run, tmp = box
    rebooted, proc = run()
    assert rebooted == "-ff" and "Neustart statt Ausschalten" in proc.stderr
    # erst den Ruhe-Widerstand setzen (aktiv-LOW -> Pull-up), dann dreimal lesen
    assert (tmp / "pinctrl-args").read_text().splitlines() == ["set 27 pu"] + ["get 27"] * 3


def test_normal_poweroff_when_ignition_is_off(box):
    run, _ = box
    assert run(pinctrl='echo "27: ip    pu | hi // GPIO27 = input"')[0] is None


def test_active_high_polarity(box):
    run, tmp = box
    env = "IGNITION_PIN=27\nIGNITION_ACTIVE_LOW=0\n"
    assert run(pinctrl='echo "27: ip    pd | hi // GPIO27 = input"', env_text=env)[0] == "-ff"
    assert (tmp / "pinctrl-args").read_text().splitlines()[0] == "set 27 pd"   # aktiv-HIGH -> Pull-down
    assert run(pinctrl='echo "27: ip    pd | lo // GPIO27 = input"', env_text=env)[0] is None


def test_only_on_poweroff(box):
    run, _ = box
    for action in ("reboot", "halt", "kexec", ""):
        assert run(action=action)[0] is None


def test_every_error_means_normal_poweroff(box):
    run, _ = box
    assert run(env_text=None)[0] is None                                  # Datei fehlt
    assert run(env_text="IGNITION_ACTIVE_LOW=1\n")[0] is None             # kein Pin
    assert run(env_text="IGNITION_PIN=-1\n")[0] is None                   # nicht angeschlossen
    assert run(env_text="IGNITION_PIN=27; touch /tmp/x\n")[0] is None     # wird nicht ausgeführt
    assert run(pinctrl="exit 1")[0] is None                               # pinctrl scheitert
    assert run(pinctrl='echo "unverständlich"')[0] is None
    assert run(pinctrl="true")[0] is None                                 # leere Ausgabe


def test_flickering_ignition_does_not_reboot(box):
    run, tmp = box
    # zweite Lesung sagt "aus" -> kein Neustart (Aufruf 1 = "set", 2 = erste, 3 = zweite Lesung)
    flicker = (f'n=$(wc -l < "{tmp}/pinctrl-args")\n'
               'if [ "$n" -eq 3 ]; then echo "27: ip pu | hi // GPIO27 = input"; '
               'else echo "27: ip pu | lo // GPIO27 = input"; fi')
    (tmp / "pinctrl-args").unlink(missing_ok=True)
    assert run(pinctrl=flicker)[0] is None
    assert (tmp / "pinctrl-args").read_text().splitlines() == ["set 27 pu", "get 27", "get 27"]


def test_failing_pull_setup_is_not_fatal(box):
    run, tmp = box
    # "pinctrl set" scheitert (ältere Version?) -> trotzdem lesen; Zündung an -> Neustart
    only_get = ('case "$1" in set) exit 1 ;; esac\n'
                'echo "27: ip    pu | lo // GPIO27 = input"')
    assert run(pinctrl=only_get)[0] == "-ff"


def test_env_file_without_polarity_defaults_to_active_low(box):
    run, _ = box
    assert run(env_text="IGNITION_PIN=27\n")[0] == "-ff"
