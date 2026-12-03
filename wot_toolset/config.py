"""Local settings, the login token and cached data.

Everything lives in one folder outside the repository, so secrets never end
up in git:

    Windows:  %APPDATA%\\wot_toolset
    other:    ~/.config/wot_toolset

Set the environment variable WOT_TOOLSET_HOME to use a different folder.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Optional

REALMS = {
    "eu": "api.worldoftanks.eu",
    "na": "api.worldoftanks.com",
    "asia": "api.worldoftanks.asia",
}

LANGUAGES = ("de", "en", "pl", "fr", "es", "cs", "tr", "ru", "zh-cn", "zh-tw", "th", "vi", "ko")

DEFAULT_SETTINGS = {
    "application_id": "",
    "realm": "eu",
    "language": "de",
    # Empty = find the newest export of the client mod automatically.
    "client_export_path": "",
    "game_dir": "",
}


def home_dir() -> Path:
    override = os.environ.get("WOT_TOOLSET_HOME")
    if override:
        return Path(override)
    appdata = os.environ.get("APPDATA")
    if os.name == "nt" and appdata:
        return Path(appdata) / "wot_toolset"
    return Path.home() / ".config" / "wot_toolset"


def _read_json(path: Path, default: Any) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def _write_json(path: Path, data: Any, private: bool = False) -> None:
    """Write atomically; ``private`` restricts the file to the current user."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        if private and os.name != "nt":
            os.chmod(tmp_name, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=1)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


class Store:
    """Reads and writes the files in the toolset's home folder."""

    def __init__(self, home: Optional[Path] = None):
        self.home = Path(home) if home else home_dir()

    # -- settings ---------------------------------------------------------
    @property
    def settings_path(self) -> Path:
        return self.home / "settings.json"

    def load_settings(self) -> dict:
        settings = dict(DEFAULT_SETTINGS)
        stored = _read_json(self.settings_path, {})
        if isinstance(stored, dict):
            settings.update({k: v for k, v in stored.items() if k in DEFAULT_SETTINGS})
        return settings

    def save_settings(self, changes: dict) -> dict:
        settings = self.load_settings()
        for key, value in changes.items():
            if key not in DEFAULT_SETTINGS:
                continue
            value = str(value or "").strip()
            if key == "realm" and value not in REALMS:
                raise ValueError("Unbekannte Region: %s" % value)
            if key == "language" and value not in LANGUAGES:
                raise ValueError("Unbekannte Sprache: %s" % value)
            settings[key] = value
        _write_json(self.settings_path, settings)
        return settings

    # -- login token ------------------------------------------------------
    @property
    def token_path(self) -> Path:
        return self.home / "token.json"

    def load_token(self) -> Optional[dict]:
        token = _read_json(self.token_path, None)
        if not isinstance(token, dict) or not token.get("access_token"):
            return None
        return token

    def save_token(self, token: dict) -> None:
        _write_json(self.token_path, token, private=True)

    def clear_token(self) -> None:
        try:
            self.token_path.unlink()
        except OSError:
            pass

    def valid_token(self, realm: str) -> Optional[dict]:
        """The stored token if it belongs to ``realm`` and has not expired."""
        token = self.load_token()
        if not token or token.get("realm") != realm:
            return None
        if int(token.get("expires_at") or 0) <= time.time() + 60:
            return None
        return token

    # -- data -------------------------------------------------------------
    def api_snapshot_path(self, realm: str, account_id: Any) -> Path:
        return self.home / "data" / ("garage_api_%s_%s.json" % (realm, account_id))

    def load_api_snapshot(self, realm: str, account_id: Any) -> Optional[dict]:
        return _read_json(self.api_snapshot_path(realm, account_id), None)

    def save_api_snapshot(self, snapshot: dict) -> None:
        path = self.api_snapshot_path(snapshot["realm"], snapshot["account"]["id"])
        _write_json(path, snapshot)

    def encyclopedia_path(self, realm: str, language: str) -> Path:
        return self.home / "cache" / ("vehicles_%s_%s.json" % (realm, language))

    def load_encyclopedia(self, realm: str, language: str) -> dict:
        data = _read_json(self.encyclopedia_path(realm, language), {})
        return data if isinstance(data, dict) else {}

    def save_encyclopedia(self, realm: str, language: str, data: dict) -> None:
        _write_json(self.encyclopedia_path(realm, language), data)
