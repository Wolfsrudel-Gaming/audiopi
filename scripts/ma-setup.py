#!/usr/bin/env python3
"""Music Assistant für Soundpi einrichten (vom Installer aufgerufen).

- Erststart: Admin-Benutzer anlegen (POST /setup), Zugangsdaten in eine Datei schreiben,
  Einrichtung als abgeschlossen markieren.
- Danach: langlebiges Token für soundpi-core erzeugen und speichern.
- Gibt es schon Benutzer, aber kein Token: mit Benutzername/Passwort anmelden (Rückfrage).

Aufruf: ma-setup.py --url http://127.0.0.1:8095 --token-file F --credentials-file F [--interactive]
Exit-Codes: 0 = Token vorhanden/erstellt, 2 = Server nicht erreichbar, 3 = Anmeldung nötig/fehlgeschlagen,
            4 = Einrichtungsfenster abgelaufen (Music Assistant neu starten und erneut aufrufen)
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import secrets
import sys
from pathlib import Path

import aiohttp

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # /opt/soundpi
from soundpi.ma_client import MaClient, MaError  # noqa: E402

ADMIN_USER = "soundpi"


def write_secret(path: Path, content: str, owner: str | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
    with os.fdopen(fd, "w") as fh:
        fh.write(content)
    if owner:
        import shutil
        shutil.chown(path, user=owner, group=owner)


async def wait_info(session: aiohttp.ClientSession, url: str, timeout: int = 120) -> dict | None:
    for _ in range(timeout // 2):
        try:
            async with session.get(f"{url}/info", timeout=aiohttp.ClientTimeout(total=5)) as r:
                if r.status == 200:
                    return await r.json()
        except (aiohttp.ClientError, asyncio.TimeoutError):
            pass
        await asyncio.sleep(2)
    return None


async def connected(url: str, session: aiohttp.ClientSession, token: str) -> MaClient:
    client = MaClient(url, token, session)
    await client.connect()
    asyncio.create_task(client.run())
    return client


async def enable_player(client: MaClient) -> None:
    """Squeezelite-Modul aktivieren, damit der Player "Soundpi" erscheint."""
    try:
        configs = await client.call("config/providers", provider_domain="squeezelite")
        if not configs:
            await client.call("config/providers/setup", provider_domain="squeezelite")
            print("Squeezelite-Player-Modul aktiviert.")
    except MaError as exc:
        print(f"Squeezelite-Modul konnte nicht aktiviert werden: {exc}", file=sys.stderr)


async def long_lived_token(url: str, session: aiohttp.ClientSession, session_token: str) -> str:
    client = await connected(url, session, session_token)
    try:
        token = await client.call("auth/token/create", name="Soundpi (soundpi-core)")
        try:
            await client.call("config/onboard_complete")
        except MaError:
            pass  # schon abgeschlossen
        await enable_player(client)
    finally:
        await client.close()
    return token


async def login(url: str, session: aiohttp.ClientSession, user: str, password: str) -> str:
    async with session.post(f"{url}/auth/login", json={
        "provider_id": "builtin", "credentials": {"username": user, "password": password},
        "username": user, "password": password,
    }) as r:
        data = await r.json(content_type=None)
    token = data.get("token") or data.get("access_token")
    if not token:
        raise MaError(data.get("error") or f"HTTP {r.status}")
    return token


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8095")
    ap.add_argument("--token-file", required=True)
    ap.add_argument("--credentials-file", required=True)
    ap.add_argument("--owner", default=None, help="Besitzer der Token-Datei (z. B. soundpi)")
    ap.add_argument("--interactive", action="store_true")
    args = ap.parse_args()
    token_file, cred_file = Path(args.token_file), Path(args.credentials_file)

    async with aiohttp.ClientSession() as session:
        info = await wait_info(session, args.url)
        if not info:
            print("Music Assistant antwortet nicht.", file=sys.stderr)
            return 2

        # Vorhandenes Token noch gültig?
        if token_file.is_file() and (old := token_file.read_text().strip()):
            try:
                client = await connected(args.url, session, old)
                await enable_player(client)
                await client.close()
                print("Vorhandenes Music-Assistant-Token ist gültig.")
                return 0
            except (MaError, aiohttp.ClientError):
                print("Gespeichertes Token ungültig – erneuere.")

        async with session.post(f"{args.url}/setup", json={
            "username": ADMIN_USER, "password": (password := secrets.token_urlsafe(12)),
            "device_name": "Soundpi-Installer",
        }) as r:
            data = await r.json(content_type=None)
        if data.get("success"):
            write_secret(cred_file, f"Music Assistant  {args.url.replace('127.0.0.1', '<IP-des-Pi>')}\n"
                                    f"Benutzer: {ADMIN_USER}\nPasswort: {password}\n")
            token = await long_lived_token(args.url, session, data["token"])
            write_secret(token_file, token + "\n", args.owner)
            print(f"Admin-Benutzer '{ADMIN_USER}' angelegt, Zugangsdaten in {cred_file}")
            return 0
        error = str(data.get("error", ""))
        if "not completed within" in error:
            print(error, file=sys.stderr)
            return 4

        # Benutzer existieren schon (z. B. selbst im Browser eingerichtet)
        if not args.interactive:
            print("Music Assistant ist schon eingerichtet – Anmeldung nötig: "
                  "sudo /opt/soundpi/scripts/ma-setup.sh", file=sys.stderr)
            return 3
        print("Music Assistant ist bereits eingerichtet. Bitte mit einem Admin-Konto anmelden.")
        user = input("  Benutzername: ").strip()
        pw = getpass.getpass("  Passwort: ")
        try:
            session_token = await login(args.url, session, user, pw)
            token = await long_lived_token(args.url, session, session_token)
        except Exception as exc:  # noqa: BLE001
            print(f"Anmeldung fehlgeschlagen: {exc}", file=sys.stderr)
            return 3
        write_secret(token_file, token + "\n", args.owner)
        print("Token gespeichert.")
        return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
