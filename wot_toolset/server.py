"""Local web UI.

A small HTTP server that only listens on 127.0.0.1. It serves the page in
``web/`` and a JSON API for it, and it receives the redirect of the
Wargaming.net login.

The login token never leaves this process: the browser page only learns
whether a login exists, not the token itself.
"""
from __future__ import annotations

import json
import mimetypes
import secrets
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional, Tuple

from . import __version__, export
from .api import ApiError, WotApi
from .client_export import ClientExportError, candidate_dirs, find_export, load_export
from .config import LANGUAGES, REALMS, Store
from .datasets import build_datasets, select
from .garage import fetch_garage, renew_token, token_from_callback, token_from_manual_entry
from .model import build_model

WEB_DIR = Path(__file__).resolve().parent / "web"
DEFAULT_PORT = 8765
MAX_BODY = 64 * 1024
POST_HEADER = "X-WoT-Toolset"
LOGIN_NONCE_TTL = 15 * 60
# Renew the token when it has less than this left.
RENEW_BELOW = 3 * 24 * 3600

ERROR_TEXT = {
    "APPLICATION_ID_NOT_SPECIFIED": "Es ist keine Application ID eingetragen. Trage sie unter „Einstellungen“ ein.",
    "INVALID_APPLICATION_ID": "Die Application ID ist ungültig. Prüfe sie auf developers.wargaming.net unter „My Applications“.",
    "INVALID_IP_ADDRESS": "Die Application ID gehört zu einer Server-Anwendung mit IP-Beschränkung. Lege eine Anwendung vom Typ „Standalone“ an.",
    "APPLICATION_IS_BLOCKED": "Die Anwendung wurde von Wargaming gesperrt.",
    "INVALID_ACCESS_TOKEN": "Die Anmeldung ist abgelaufen oder ungültig. Melde dich neu an.",
    "AUTH_CANCEL": "Die Anmeldung wurde abgebrochen.",
    "AUTH_EXPIRED": "Die Anmeldung hat zu lange gedauert. Starte sie neu.",
    "AUTH_ERROR": "Die Anmeldung ist fehlgeschlagen. Starte sie neu.",
    "REQUEST_LIMIT_EXCEEDED": "Zu viele Anfragen an die API. Warte kurz und lade erneut.",
    "SOURCE_NOT_AVAILABLE": "Die Wargaming-API ist gerade nicht erreichbar. Versuche es später erneut.",
    "NO_GARAGE_DATA": "Die API liefert für dieses Konto keine Garagendaten. Melde dich neu an.",
    "NOT_LOGGED_IN": "Du bist nicht angemeldet. Melde dich zuerst bei Wargaming an.",
    "LOGIN_LINK_EXPIRED": "Dieser Anmelde-Link ist nicht mehr gültig. Starte die Anmeldung neu.",
}


def error_text(error: Exception) -> str:
    message = str(error)
    if message in ERROR_TEXT:
        return ERROR_TEXT[message]
    if message.startswith("NETWORK_ERROR"):
        return "Keine Verbindung zur Wargaming-API. Prüfe die Internetverbindung. (%s)" % message
    if isinstance(error, ApiError):
        return "Die Wargaming-API meldet einen Fehler: %s" % message
    return message


class App:
    """Everything the UI can do, independent of HTTP."""

    def __init__(self, store: Store, port: int = DEFAULT_PORT, api_factory=WotApi):
        self.store = store
        self.port = port
        self._api_factory = api_factory
        self._lock = threading.Lock()
        self._login_nonces = {}
        self.last_login_error: Optional[str] = None

    # -- helpers ----------------------------------------------------------
    @property
    def base_url(self) -> str:
        return "http://127.0.0.1:%d" % self.port

    def api(self) -> WotApi:
        settings = self.store.load_settings()
        return self._api_factory(settings["application_id"], settings["realm"], settings["language"])

    def _known_account(self) -> Tuple[Optional[str], Optional[int]]:
        """Realm and account of the last login, even if that login has expired."""
        token = self.store.load_token()
        if not token:
            return None, None
        return token.get("realm"), token.get("account_id")

    def _client_export(self) -> Tuple[Optional[dict], Optional[str]]:
        settings = self.store.load_settings()
        _, account_id = self._known_account()
        path = find_export(settings["client_export_path"], settings["game_dir"], account_id)
        if path is None:
            return None, None
        try:
            return load_export(path), None
        except ClientExportError as exc:
            return None, str(exc)

    # -- read -------------------------------------------------------------
    def state(self) -> dict:
        settings = self.store.load_settings()
        token = self.store.valid_token(settings["realm"])
        document, export_error = self._client_export()
        return {
            "version": __version__,
            "settings": settings,
            "realms": sorted(REALMS),
            "languages": list(LANGUAGES),
            "auth": {
                "loggedIn": token is not None,
                "nickname": token.get("nickname") if token else None,
                "accountId": token.get("account_id") if token else None,
                "expiresAt": token.get("expires_at") if token else None,
                "lastError": self.last_login_error,
            },
            "clientExport": {
                "found": document is not None,
                "path": document.get("_path") if document else None,
                "error": export_error,
                "searched": [str(p) for p in candidate_dirs(settings["game_dir"])],
            },
        }

    def _sources(self) -> Tuple[Optional[dict], Optional[dict]]:
        realm, account_id = self._known_account()
        snapshot = self.store.load_api_snapshot(realm, account_id) if account_id else None
        document, _ = self._client_export()
        return snapshot, document

    def garage(self) -> dict:
        return build_model(*self._sources())

    def datasets(self) -> list:
        """All tables of the "Daten" view."""
        snapshot, document = self._sources()
        return build_datasets(build_model(snapshot, document), snapshot, document)

    def dataset(self, dataset_id: str) -> dict:
        for dataset in self.datasets():
            if dataset["id"] == dataset_id:
                return dataset
        raise KeyError(dataset_id)

    # -- write ------------------------------------------------------------
    def save_settings(self, changes: dict) -> dict:
        self.store.save_settings(changes)
        return self.state()

    def refresh_api(self) -> dict:
        with self._lock:
            settings = self.store.load_settings()
            api = self.api()
            token = self.store.valid_token(settings["realm"])
            if token is None:
                raise ApiError("NOT_LOGGED_IN")
            if int(token.get("expires_at") or 0) - time.time() < RENEW_BELOW:
                try:
                    token = renew_token(api, self.store, token)
                except ApiError:
                    pass  # the current token still works until it expires
            try:
                fetch_garage(api, self.store, token)
            except ApiError as exc:
                if exc.is_auth_error:
                    self.store.clear_token()
                raise
        return self.garage()

    def login_start(self) -> str:
        """Address to send the browser to for the Wargaming login."""
        api = self.api()
        now = time.time()
        self._login_nonces = {n: t for n, t in self._login_nonces.items() if now - t < LOGIN_NONCE_TTL}
        nonce = secrets.token_urlsafe(24)
        self._login_nonces[nonce] = now
        self.last_login_error = None
        return api.login_url("%s/auth/callback/%s" % (self.base_url, nonce))

    def login_callback(self, nonce: str, params: dict) -> None:
        """Take the token from the redirect. ``nonce`` proves we asked for it."""
        started = self._login_nonces.pop(nonce, None)
        if started is None or time.time() - started > LOGIN_NONCE_TTL:
            raise ApiError("LOGIN_LINK_EXPIRED")
        settings = self.store.load_settings()
        self.store.save_token(token_from_callback(params, settings["realm"]))

    def login_with_token(self, access_token: str) -> dict:
        if not access_token or not access_token.strip():
            raise ApiError("INVALID_ACCESS_TOKEN")
        self.store.save_token(token_from_manual_entry(self.api(), access_token))
        self.last_login_error = None
        return self.state()

    def logout(self) -> dict:
        token = self.store.load_token()
        if token:
            try:
                self.api().logout(token["access_token"])
            except ApiError:
                pass  # the local token is removed either way
            self.store.clear_token()
        return self.state()

    # -- exports ----------------------------------------------------------
    def export_tables(self, name: str, query: str = "", columns: Optional[list] = None) -> Tuple[bytes, str]:
        """``daten.xlsx``, ``daten.zip``, ``daten.json`` or ``<table id>.csv``."""
        if name == "daten.xlsx":
            return (export.datasets_xlsx(self.datasets()),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        if name == "daten.zip":
            return export.datasets_zip(self.datasets()), "application/zip"
        if name == "daten.json":
            return export.datasets_json(self.datasets()), "application/json; charset=utf-8"
        if name.endswith(".csv"):
            dataset = select(self.dataset(name[: -len(".csv")]), query, columns)
            return export.dataset_csv(dataset), "text/csv; charset=utf-8"
        raise KeyError(name)

    def export_file(self, name: str) -> Tuple[bytes, str]:
        model = self.garage()
        if name == "panzer.csv":
            return export.to_csv(export.vehicle_rows(model)), "text/csv; charset=utf-8"
        if name == "besatzung.csv":
            return export.to_csv(export.crew_rows(model)), "text/csv; charset=utf-8"
        if name == "garage.json":
            return export.to_json(model), "application/json; charset=utf-8"
        raise KeyError(name)


class Handler(BaseHTTPRequestHandler):
    server_version = "wot-toolset/" + __version__
    app: App  # set by make_server

    # -- plumbing ---------------------------------------------------------
    def log_message(self, format, *args):  # noqa: A002 - signature of the base class
        # The default log prints request lines; the login redirect carries the
        # token in its query string, so request lines must not be logged.
        return

    def _host_allowed(self) -> bool:
        """Reject requests that reach us under a foreign host name (DNS rebinding)."""
        host = (self.headers.get("Host") or "").lower()
        return host in ("127.0.0.1:%d" % self.app.port, "localhost:%d" % self.app.port)

    def _send(self, status: int, body: bytes, content_type: str, extra: Optional[dict] = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, payload) -> None:
        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _error(self, status: int, error: Exception) -> None:
        self._json(status, {"error": error_text(error), "code": str(error)})

    def _redirect(self, location: str) -> None:
        self._send(302, b"", "text/plain; charset=utf-8", {"Location": location})

    def _static(self, name: str) -> None:
        path = (WEB_DIR / name).resolve()
        if WEB_DIR not in path.parents or not path.is_file():
            self._send(404, b"Nicht gefunden", "text/plain; charset=utf-8")
            return
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if content_type.startswith("text/") or content_type.endswith(("javascript", "json")):
            content_type += "; charset=utf-8"
        self._send(200, path.read_bytes(), content_type)

    # -- GET --------------------------------------------------------------
    def do_GET(self):  # noqa: N802 - name required by http.server
        if not self._host_allowed():
            self._send(403, b"Forbidden", "text/plain; charset=utf-8")
            return
        url = urllib.parse.urlsplit(self.path)
        path = url.path
        try:
            if path in ("/", "/index.html"):
                self._static("index.html")
            elif path.startswith("/static/"):
                self._static(path[len("/static/"):])
            elif path == "/api/state":
                self._json(200, self.app.state())
            elif path == "/api/garage":
                self._json(200, self.app.garage())
            elif path == "/api/datasets":
                self._json(200, [
                    {key: value for key, value in dataset.items() if key != "rows"} | {"rowCount": len(dataset["rows"])}
                    for dataset in self.app.datasets()
                ])
            elif path.startswith("/api/datasets/"):
                self._json(200, self.app.dataset(urllib.parse.unquote(path[len("/api/datasets/"):])))
            elif path.startswith("/export/daten/") or path in ("/export/daten.xlsx", "/export/daten.zip", "/export/daten.json"):
                name = urllib.parse.unquote(path.rsplit("/", 1)[1])
                params = urllib.parse.parse_qs(url.query)
                columns = [c for c in (params.get("cols") or [""])[0].split(",") if c]
                body, content_type = self.app.export_tables(name, (params.get("q") or [""])[0], columns or None)
                self._send(200, body, content_type, {"Content-Disposition": 'attachment; filename="%s"' % name})
            elif path.startswith("/export/"):
                name = path[len("/export/"):]
                body, content_type = self.app.export_file(name)
                self._send(200, body, content_type, {"Content-Disposition": 'attachment; filename="%s"' % name})
            elif path == "/auth/start":
                self._redirect(self.app.login_start())
            elif path.startswith("/auth/callback/"):
                self._login_callback(path[len("/auth/callback/"):], url.query)
            else:
                self._send(404, b"Nicht gefunden", "text/plain; charset=utf-8")
        except KeyError:
            self._send(404, b"Nicht gefunden", "text/plain; charset=utf-8")
        except (ApiError, ClientExportError, ValueError) as exc:
            if path == "/auth/start":
                self.app.last_login_error = error_text(exc)
                self._redirect("/")
            else:
                self._error(400, exc)

    do_HEAD = do_GET  # noqa: N815

    def _login_callback(self, nonce: str, query: str) -> None:
        params = {k: v[0] for k, v in urllib.parse.parse_qs(query).items()}
        try:
            self.app.login_callback(nonce, params)
            self.app.last_login_error = None
        except ApiError as exc:
            self.app.last_login_error = error_text(exc)
        # Leave the address with the token behind straight away.
        self._redirect("/")

    # -- POST -------------------------------------------------------------
    def do_POST(self):  # noqa: N802
        if not self._host_allowed():
            self._send(403, b"Forbidden", "text/plain; charset=utf-8")
            return
        # A page on another site cannot set this header without a CORS
        # preflight, which this server never answers. That keeps other
        # websites from triggering actions here.
        if self.headers.get(POST_HEADER) != "1":
            self._send(403, b"Forbidden", "text/plain; charset=utf-8")
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY:
            self._send(413, b"Too large", "text/plain; charset=utf-8")
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            if not isinstance(payload, dict):
                raise ValueError("Ungültige Anfrage")
        except (ValueError, UnicodeDecodeError):
            self._json(400, {"error": "Ungültige Anfrage"})
            return

        path = urllib.parse.urlsplit(self.path).path
        try:
            if path == "/api/settings":
                self._json(200, self.app.save_settings(payload))
            elif path == "/api/refresh":
                self._json(200, self.app.refresh_api())
            elif path == "/api/token":
                self._json(200, self.app.login_with_token(str(payload.get("access_token") or "")))
            elif path == "/api/logout":
                self._json(200, self.app.logout())
            else:
                self._send(404, b"Nicht gefunden", "text/plain; charset=utf-8")
        except (ApiError, ClientExportError, ValueError) as exc:
            self._error(400, exc)


def make_server(store: Store, port: int = DEFAULT_PORT, api_factory=WotApi) -> ThreadingHTTPServer:
    app = App(store, port, api_factory)
    handler = type("BoundHandler", (Handler,), {"app": app})
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    # Port 0 asks the system for a free port; the app must know the real one.
    app.port = server.server_address[1]
    server.app = app  # type: ignore[attr-defined]
    return server


def serve(store: Store, port: int = DEFAULT_PORT, open_browser: bool = True, start_path: str = "/") -> None:
    server = make_server(store, port)
    url = server.app.base_url + start_path  # type: ignore[attr-defined]
    print("WoT-Toolset läuft auf %s  (Beenden mit Strg+C)" % server.app.base_url)  # type: ignore[attr-defined]
    if open_browser:
        threading.Timer(0.4, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nBeendet.")
    finally:
        server.server_close()
