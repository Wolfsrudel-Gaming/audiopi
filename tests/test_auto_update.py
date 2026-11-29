"""scripts/auto-update.sh mit echtem Git-"GitHub" (bare repo), Ersatz-Installer und Ersatz-Core."""

import http.server
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "auto-update.sh"
pytestmark = pytest.mark.skipif(not (shutil.which("sudo") and shutil.which("flock")),
                                reason="sudo/flock fehlt")

FAKE_INSTALL = """#!/bin/bash
echo "$(git -C "$(dirname "$0")" rev-parse --short HEAD) $*" >> "$INSTALL_LOG"
[ -f "$(dirname "$0")/BROKEN" ] && exit 1
exit 0
"""


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


@pytest.fixture
def env(tmp_path):
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    seed = tmp_path / "seed"
    subprocess.run(["git", "clone", "-q", str(origin), str(seed)], check=True)
    for k, v in (("user.email", "t@t"), ("user.name", "t")):
        git(seed, "config", k, v)
    (seed / "install.sh").write_text(FAKE_INSTALL)
    (seed / "install.sh").chmod(0o755)
    (seed / "README").write_text("v1\n")
    git(seed, "add", "-A")
    git(seed, "commit", "-qm", "v1")
    git(seed, "push", "-q", "origin", "main")
    repo = tmp_path / "soundpi"
    subprocess.run(["git", "clone", "-q", str(origin), str(repo)], check=True)

    # Ersatz-Core: liefert /api/idle und /api/state aus Dateien
    www = tmp_path / "www"
    (www / "api").mkdir(parents=True)
    state = www / "api" / "idle"
    state.write_text(json.dumps({"idle_for": 3600}))
    (www / "api" / "state").write_text("{}")
    handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(www), **k)  # noqa: E731
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    conf = tmp_path / "install.conf"
    conf.write_text(f'REPO_DIR="{repo}"\nTARGET_USER="{os.environ.get("USER", "root") or "root"}"\n')
    statusf = tmp_path / "update.json"
    log = tmp_path / "install.log"
    environ = {**os.environ, "SOUNDPI_INSTALL_CONF": str(conf), "SOUNDPI_UPDATE_STATUS": str(statusf),
               "SOUNDPI_URL": f"http://127.0.0.1:{httpd.server_address[1]}",
               "SOUNDPI_UPDATE_LOCK": str(tmp_path / "lock"), "INSTALL_LOG": str(log)}

    def run(*args):
        r = subprocess.run(["bash", str(SCRIPT), *args], env=environ, capture_output=True, text=True)
        return r.returncode, json.loads(statusf.read_text()), r.stdout + r.stderr

    def publish(msg, broken=False):
        (seed / "README").write_text(msg + "\n")
        if broken:
            (seed / "BROKEN").write_text("x")
        elif (seed / "BROKEN").exists():
            (seed / "BROKEN").unlink()
        git(seed, "add", "-A")
        git(seed, "commit", "-qm", msg)
        git(seed, "push", "-q", "origin", "main")
        return git(seed, "rev-parse", "HEAD")

    yield {"run": run, "publish": publish, "repo": repo, "state": state, "log": log}
    httpd.shutdown()


def installs(e):
    return e["log"].read_text().splitlines() if e["log"].exists() else []


def test_update_flow(env):
    e = env
    code, st, out = e["run"]()
    assert code == 0 and st["result"] == "current", out
    assert installs(e) == []

    # Neue Version, aber vor 2 Minuten lief noch Musik / wurde bedient -> warten
    v2 = e["publish"]("v2 neue Funktion")
    e["state"].write_text(json.dumps({"idle_for": 120}))
    code, st, out = e["run"]()
    assert st["result"] == "waiting" and "5 Minuten" in st["message"], out
    assert git(e["repo"], "rev-parse", "HEAD") != v2 and installs(e) == []

    # 5 Minuten Ruhe -> eingespielt
    e["state"].write_text(json.dumps({"idle_for": 301}))
    code, st, out = e["run"]()
    assert code == 0 and st["result"] == "updated", out
    assert "v2 neue Funktion" in st["message"] and st["commit"] == v2
    assert git(e["repo"], "rev-parse", "HEAD") == v2
    assert installs(e) == [f"{v2[:7]} --update"]

    # Kaputte Version -> Rückfall auf v2, als "schlecht" gemerkt
    v3 = e["publish"]("v3 kaputt", broken=True)
    code, st, out = e["run"]()
    assert code == 1 and st["result"] == "failed", out
    assert st["bad_commit"] == v3 and st["commit"] == v2
    assert git(e["repo"], "rev-parse", "HEAD") == v2
    assert installs(e)[-2:] == [f"{v3[:7]} --update", f"{v2[:7]} --update"]

    # Nächste Nacht: dieselbe kaputte Version nicht nochmal versuchen
    n = len(installs(e))
    code, st, out = e["run"]()
    assert st["result"] == "failed" and "warte auf eine neuere" in st["message"], out
    assert len(installs(e)) == n

    # Reparierte Version -> eingespielt; "Jetzt" auch während Musik läuft
    e["state"].write_text(json.dumps({"idle_for": 0, "playing": True}))
    v4 = e["publish"]("v4 repariert")
    code, st, out = e["run"]("--now")
    assert code == 0 and st["result"] == "updated" and st["commit"] == v4, out


def test_local_changes_block_update(env):
    e = env
    e["publish"]("v2")
    (e["repo"] / "README").write_text("lokal geändert\n")
    code, st, out = e["run"]()
    assert code == 1 and st["result"] == "error" and "Lokale Änderungen" in st["message"], out
    assert installs(e) == []


def test_core_unreachable_still_updates(env):
    """Antwortet der Core gar nicht, darf das Update trotzdem kommen (es könnte ihn reparieren)."""
    e = env
    e["state"].unlink()  # /api/idle -> 404
    v2 = e["publish"]("v2")
    (e["state"].parent / "state").write_text("{}")
    code, st, out = e["run"]()
    assert st["result"] == "updated" and st["commit"] == v2, out
