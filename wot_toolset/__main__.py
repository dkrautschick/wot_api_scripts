"""Command line entry point:  python -m wot_toolset <command>

Without a command the web UI starts.
"""
from __future__ import annotations

import argparse
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import List, Optional

from . import __version__, export
from .api import ApiError, WotApi
from .client_export import ClientExportError, candidate_dirs, find_export, install_mod, load_export
from .config import LANGUAGES, REALMS, Store
from .datasets import build_datasets, select
from .garage import fetch_garage, renew_token, token_from_manual_entry
from .model import build_model
from .server import DEFAULT_PORT, RENEW_BELOW, error_text, make_server, serve

DEFAULT_PACKAGE_GLOB = "wot_toolset.garage_export_*.wotmod"


def _api(store: Store) -> WotApi:
    settings = store.load_settings()
    return WotApi(settings["application_id"], settings["realm"], settings["language"])


def _model(store: Store) -> dict:
    settings = store.load_settings()
    token = store.load_token() or {}
    snapshot = None
    if token.get("account_id"):
        snapshot = store.load_api_snapshot(token.get("realm"), token.get("account_id"))
    document = None
    path = find_export(settings["client_export_path"], settings["game_dir"], token.get("account_id"))
    if path is not None:
        document = load_export(path)
    return build_model(snapshot, document)


def cmd_ui(store: Store, args) -> int:
    serve(store, args.port, open_browser=not args.no_browser)
    return 0


def cmd_config(store: Store, args) -> int:
    changes = {
        key: value
        for key, value in (
            ("application_id", args.application_id),
            ("realm", args.realm),
            ("language", args.language),
            ("client_export_path", args.client_export),
            ("game_dir", args.game_dir),
        )
        if value is not None
    }
    for key in ("client_export_path", "game_dir"):
        # Store absolute paths: the tool is not always started from the same folder.
        if changes.get(key):
            changes[key] = str(Path(changes[key]).expanduser().resolve())
    settings = store.save_settings(changes) if changes else store.load_settings()
    print("Ordner für Einstellungen und Daten: %s" % store.home)
    for key in ("application_id", "realm", "language", "client_export_path", "game_dir"):
        print("  %-20s %s" % (key, settings[key] or "–"))
    return 0


def cmd_login(store: Store, args) -> int:
    if args.token:
        store.save_token(token_from_manual_entry(_api(store), args.token))
        print("Angemeldet als %s." % (store.load_token() or {}).get("nickname", "?"))
        return 0

    server = make_server(store, args.port)
    app = server.app  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    realm = store.load_settings()["realm"]
    before = (store.load_token() or {}).get("access_token")
    url = app.base_url + "/auth/start"
    print("Öffne die Wargaming-Anmeldung im Browser:\n  %s" % url)
    if not args.no_browser:
        webbrowser.open(url)
    deadline = time.time() + 300
    try:
        while time.time() < deadline:
            token = store.valid_token(realm)
            if token and token.get("access_token") != before:
                print("Angemeldet als %s." % (token.get("nickname") or token.get("account_id")))
                return 0
            if app.last_login_error:
                print("Anmeldung fehlgeschlagen: %s" % app.last_login_error, file=sys.stderr)
                return 1
            time.sleep(0.5)
    finally:
        server.shutdown()
        server.server_close()
    print("Keine Anmeldung innerhalb von 5 Minuten.", file=sys.stderr)
    return 1


def cmd_logout(store: Store, args) -> int:
    token = store.load_token()
    if token:
        try:
            _api(store).logout(token["access_token"])
        except ApiError:
            pass
        store.clear_token()
    print("Abgemeldet.")
    return 0


def cmd_fetch(store: Store, args) -> int:
    settings = store.load_settings()
    api = _api(store)
    token = store.valid_token(settings["realm"])
    if token is None:
        raise ApiError("NOT_LOGGED_IN")
    if int(token.get("expires_at") or 0) - time.time() < RENEW_BELOW:
        try:
            token = renew_token(api, store, token)
        except ApiError:
            pass
    snapshot = fetch_garage(api, store, token)
    print("%d Fahrzeuge aus der API geladen (%s)." % (len(snapshot["vehicles"]), token.get("nickname") or token["account_id"]))
    return 0


def cmd_status(store: Store, args) -> int:
    settings = store.load_settings()
    token = store.valid_token(settings["realm"])
    print("Application ID: %s" % ("eingetragen" if settings["application_id"] else "fehlt"))
    if token:
        left = int((int(token["expires_at"]) - time.time()) / 86400)
        print("Anmeldung:      %s, noch %d Tage gültig" % (token.get("nickname") or token["account_id"], left))
    else:
        print("Anmeldung:      keine")
    path = find_export(settings["client_export_path"], settings["game_dir"], (token or {}).get("account_id"))
    if path:
        print("Client-Export:  %s" % path)
    else:
        print("Client-Export:  nicht gefunden. Gesucht in:")
        for directory in candidate_dirs(settings["game_dir"]):
            print("                  %s" % directory)
    return 0


def _matches(vehicle: dict, args) -> bool:
    if args.tier and vehicle.get("tier") not in args.tier:
        return False
    if args.nation and vehicle.get("nation") not in args.nation:
        return False
    if args.type and vehicle.get("type") not in args.type:
        return False
    if args.search and args.search.lower() not in (vehicle.get("name") or "").lower():
        return False
    return True


def cmd_list(store: Store, args) -> int:
    model = _model(store)
    vehicles = [v for v in model["vehicles"] if _matches(v, args)]
    if not vehicles:
        print("Keine Fahrzeuge. Lade zuerst Daten mit „fetch“ oder installiere den Client-Mod.")
        return 0
    for vehicle in vehicles:
        stats = vehicle.get("stats") or {}
        rate = "%5.1f %%" % stats["winRate"] if stats.get("winRate") is not None else "      –"
        print(
            "%2s  %-16s %-34s %6s Gefechte  %s"
            % (
                vehicle.get("tier") or "?",
                export.NATIONS.get(vehicle.get("nation"), vehicle.get("nation") or "?")[:16],
                (vehicle.get("name") or "?")[:34],
                stats.get("battles") if stats.get("battles") is not None else "–",
                rate,
            )
        )
        if not args.details or not vehicle.get("inClient"):
            continue
        for label, key in (("Ausrüstung", "equipment"), ("Verbrauchsmaterial", "consumables"), ("Direktive", "directives")):
            names = [item.get("name") or "?" for item in (vehicle.get(key) or {}).get("installed") or [] if item]
            if names:
                print("      %-19s %s" % (label + ":", ", ".join(names)))
        for seat in vehicle.get("crew") or []:
            tankman = seat.get("tankman")
            roles = "/".join(export.ROLES.get(r, r) for r in seat.get("roles") or [])
            if not tankman:
                print("      %-19s unbesetzt" % (roles + ":"))
                continue
            skills = ", ".join(export.tankman_skills(tankman)) or "keine Vorteile"
            print("      %-19s %s – %s" % (roles + ":", tankman.get("name") or "?", skills))
    print("\n%s" % ("1 Fahrzeug" if len(vehicles) == 1 else "%d Fahrzeuge" % len(vehicles)))
    return 0


def _datasets(store: Store) -> list:
    settings = store.load_settings()
    token = store.load_token() or {}
    snapshot = None
    if token.get("account_id"):
        snapshot = store.load_api_snapshot(token.get("realm"), token.get("account_id"))
    document = None
    path = find_export(settings["client_export_path"], settings["game_dir"], token.get("account_id"))
    if path is not None:
        document = load_export(path)
    return build_datasets(build_model(snapshot, document), snapshot, document)


def cmd_tables(store: Store, args) -> int:
    datasets = _datasets(store)
    if not datasets:
        print("Keine Daten. Lade zuerst die Garage mit „fetch“ oder installiere den Client-Mod.")
        return 0
    for dataset in datasets:
        print("%-24s %6d Zeilen  %s" % (dataset["id"], len(dataset["rows"]), dataset["title"]))
    return 0


def cmd_export(store: Store, args) -> int:
    out = Path(args.out)
    if args.what == "daten":
        datasets = _datasets(store)
        suffix = out.suffix.lower()
        if suffix == ".zip":
            data = export.datasets_zip(datasets, args.delimiter)
        elif suffix == ".json":
            data = export.datasets_json(datasets)
        elif suffix == ".xlsx":
            data = export.datasets_xlsx(datasets)
        else:
            raise ValueError("Für „daten“ muss die Zieldatei auf .xlsx, .zip oder .json enden.")
        out.write_bytes(data)
        print("Geschrieben: %s (%d Tabellen)" % (out.resolve(), len(datasets)))
        return 0
    if args.what == "tabelle":
        matches = [d for d in _datasets(store) if d["id"] == args.id]
        if not matches:
            raise ValueError("Tabelle „%s“ gibt es nicht. „tabellen“ zeigt alle." % args.id)
        columns = [c for c in (args.spalten or "").split(",") if c] or None
        out.write_bytes(export.dataset_csv(select(matches[0], args.suche or "", columns), args.delimiter))
        print("Geschrieben: %s" % out.resolve())
        return 0
    model = _model(store)
    if args.what == "json":
        data = export.to_json(model)
    elif args.what == "besatzung":
        data = export.to_csv(export.crew_rows(model), args.delimiter)
    else:
        data = export.to_csv(export.vehicle_rows(model), args.delimiter)
    out.write_bytes(data)
    print("Geschrieben: %s" % out.resolve())
    return 0


def cmd_install_mod(store: Store, args) -> int:
    game_dir = args.game_dir or store.load_settings()["game_dir"]
    if not game_dir:
        print("Gib den Spielordner an: --game-dir \"C:\\Games\\World_of_Tanks_EU\"", file=sys.stderr)
        return 2
    package = args.package
    if not package:
        dist = Path(__file__).resolve().parent.parent / "dist"
        found = sorted(dist.glob(DEFAULT_PACKAGE_GLOB))
        if not found:
            print(
                "Kein Mod-Paket in %s. Baue es zuerst mit „python mod/build.py“ (Python 2.7)\n"
                "oder lade es aus dem GitHub-Actions-Lauf herunter und gib es mit --package an." % dist,
                file=sys.stderr,
            )
            return 2
        package = str(found[-1])
    target = install_mod(package, game_dir)
    store.save_settings({"game_dir": game_dir})
    print("Mod installiert: %s\nStarte das Spiel neu; der Export entsteht, sobald die Garage geladen ist." % target)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m wot_toolset",
        description="World-of-Tanks-Garage aus der Wargaming-API und aus dem Spielclient auslesen.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command")

    ui = sub.add_parser("ui", help="Web-Oberfläche starten (Standard)")
    ui.add_argument("--port", type=int, default=DEFAULT_PORT)
    ui.add_argument("--no-browser", action="store_true", help="Browser nicht automatisch öffnen")
    ui.set_defaults(func=cmd_ui)

    config = sub.add_parser("config", help="Einstellungen anzeigen oder ändern")
    config.add_argument("--application-id")
    config.add_argument("--realm", choices=sorted(REALMS))
    config.add_argument("--language", choices=LANGUAGES)
    config.add_argument("--client-export", help="Pfad zur Export-Datei des Client-Mods (leer = automatisch suchen)")
    config.add_argument("--game-dir", help="Spielordner, z. B. C:\\Games\\World_of_Tanks_EU")
    config.set_defaults(func=cmd_config)

    login = sub.add_parser("login", help="Bei Wargaming anmelden")
    login.add_argument("--port", type=int, default=DEFAULT_PORT)
    login.add_argument("--no-browser", action="store_true")
    login.add_argument("--token", help="vorhandenen access_token verwenden statt der Browser-Anmeldung")
    login.set_defaults(func=cmd_login)

    sub.add_parser("logout", help="Abmelden und Token löschen").set_defaults(func=cmd_logout)
    sub.add_parser("fetch", help="Garage aus der API laden").set_defaults(func=cmd_fetch)
    sub.add_parser("status", help="Zeigen, was eingerichtet ist").set_defaults(func=cmd_status)

    listing = sub.add_parser("list", help="Garage im Terminal ausgeben")
    listing.add_argument("--tier", type=int, action="append", help="nur diese Stufe (mehrfach möglich)")
    listing.add_argument("--nation", action="append", help="z. B. germany, ussr (mehrfach möglich)")
    listing.add_argument("--type", action="append", choices=sorted(export.TYPES), help="Fahrzeugtyp")
    listing.add_argument("--search", help="Teil des Panzernamens")
    listing.add_argument("--details", action="store_true", help="Ausrüstung und Besatzung mit ausgeben")
    listing.set_defaults(func=cmd_list)

    exporting = sub.add_parser("export", help="Garage als Datei speichern")
    exporting.add_argument("what", choices=("panzer", "besatzung", "json", "daten", "tabelle"),
                           help="daten = alle Tabellen (.xlsx, .zip oder .json); tabelle = eine Tabelle als CSV")
    exporting.add_argument("out", help="Zieldatei")
    exporting.add_argument("--id", help="für „tabelle“: Kennung der Tabelle, siehe „tabellen“")
    exporting.add_argument("--suche", help="für „tabelle“: nur Zeilen mit diesem Text")
    exporting.add_argument("--spalten", help="für „tabelle“: Spalten-Schlüssel, durch Komma getrennt")
    exporting.add_argument("--delimiter", default=";", help="Trennzeichen für CSV (Standard ;)")
    exporting.set_defaults(func=cmd_export)

    sub.add_parser("tabellen", help="Alle Tabellen der Ansicht „Daten“ auflisten").set_defaults(func=cmd_tables)

    install = sub.add_parser("install-mod", help="Client-Mod in den Spielordner kopieren")
    install.add_argument("--game-dir", help="Spielordner, z. B. C:\\Games\\World_of_Tanks_EU")
    install.add_argument("--package", help="Pfad zur .wotmod-Datei (Standard: neueste in dist/)")
    install.set_defaults(func=cmd_install_mod)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        args = parser.parse_args(["ui"] + list(argv or sys.argv[1:]))
    store = Store()
    try:
        return args.func(store, args)
    except (ApiError, ClientExportError, ValueError) as exc:
        print("Fehler: %s" % error_text(exc), file=sys.stderr)
        return 1
    except OSError as exc:
        print("Fehler: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
