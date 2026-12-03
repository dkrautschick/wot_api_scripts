"""Find and read the garage export written by the client mod.

The mod (mod/mod_garage_export.py) writes
``<preferences dir>/wot_toolset/garage_export_<accountDBID>.json`` each time
the hangar is shown. The preferences dir is the folder that holds the
game's preferences.xml, normally %APPDATA%\\Wargaming.net\\WorldOfTanks.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Iterable, List, Optional

SUPPORTED_SCHEMA = 1
EXPORT_DIR_NAME = "wot_toolset"
EXPORT_GLOB = "garage_export_*.json"


class ClientExportError(Exception):
    pass


def candidate_dirs(game_dir: str = "") -> List[Path]:
    """Folders in which the mod may have written its export."""
    dirs: List[Path] = []
    appdata = os.environ.get("APPDATA")
    if appdata:
        dirs.append(Path(appdata) / "Wargaming.net" / "WorldOfTanks" / EXPORT_DIR_NAME)
    # Wine / Proton keep the Windows profile below the prefix.
    home = Path.home()
    dirs.append(home / "AppData" / "Roaming" / "Wargaming.net" / "WorldOfTanks" / EXPORT_DIR_NAME)
    if game_dir:
        # Fallback location the mod uses when the preferences dir is unknown.
        dirs.append(Path(game_dir) / "mods" / "configs" / EXPORT_DIR_NAME)
    unique: List[Path] = []
    for directory in dirs:
        if directory not in unique:
            unique.append(directory)
    return unique


def _newest(paths: Iterable[Path]) -> Optional[Path]:
    existing = [p for p in paths if p.is_file()]
    if not existing:
        return None
    return max(existing, key=lambda p: p.stat().st_mtime)


def find_export(explicit_path: str = "", game_dir: str = "", account_id: Optional[int] = None) -> Optional[Path]:
    """Path of the export to use, or None when there is none.

    ``explicit_path`` may be a file or a folder. Without it the usual folders
    are searched; the export of ``account_id`` wins over newer ones of other
    accounts.
    """
    if explicit_path:
        path = Path(os.path.expandvars(os.path.expanduser(explicit_path)))
        if path.is_file():
            return path
        search_dirs = [path] if path.is_dir() else []
    else:
        search_dirs = candidate_dirs(game_dir)

    found: List[Path] = []
    for directory in search_dirs:
        if directory.is_dir():
            found.extend(directory.glob(EXPORT_GLOB))
    if account_id is not None:
        own = [p for p in found if p.name == "garage_export_%s.json" % account_id]
        if own:
            return _newest(own)
    return _newest(found)


def load_export(path: Path) -> dict:
    try:
        with Path(path).open("r", encoding="utf-8") as handle:
            document = json.load(handle)
    except OSError as exc:
        raise ClientExportError("Datei nicht lesbar: %s" % exc)
    except ValueError:
        raise ClientExportError("Die Datei ist kein gültiges JSON: %s" % path)
    if not isinstance(document, dict) or document.get("source") != "client":
        raise ClientExportError("Die Datei ist kein Garagen-Export des Client-Mods: %s" % path)
    if int(document.get("schema") or 0) > SUPPORTED_SCHEMA:
        raise ClientExportError(
            "Der Export hat ein neueres Format (%s) als dieses Toolset versteht (%s). Bitte das Toolset aktualisieren."
            % (document.get("schema"), SUPPORTED_SCHEMA)
        )
    if not isinstance(document.get("vehicles"), list):
        raise ClientExportError("Der Export enthält keine Fahrzeugliste: %s" % path)
    document["_path"] = str(path)
    return document


# -- installing the mod package ------------------------------------------

def mods_version_dir(game_dir: str) -> Path:
    """``<game>/mods/<version>``, read from the game's own paths.xml.

    The client only loads packages from the folder named after its current
    version, e.g. mods/2.4.2.1.
    """
    root = Path(os.path.expandvars(os.path.expanduser(game_dir)))
    paths_xml = root / "paths.xml"
    try:
        content = paths_xml.read_text(encoding="utf-8", errors="replace")
    except OSError:
        raise ClientExportError("paths.xml nicht gefunden. Ist das der Spielordner? %s" % root)
    match = re.search(r"<Path[^>]*\*\.wotmod[^>]*>\s*\./(mods/[^<\s]+)\s*</Path>", content)
    if not match:
        raise ClientExportError("In paths.xml steht kein Mod-Ordner: %s" % paths_xml)
    return root / match.group(1)


def install_mod(wotmod_path: str, game_dir: str) -> Path:
    """Copy the built .wotmod package into the game's current mods folder."""
    source = Path(wotmod_path)
    if not source.is_file():
        raise ClientExportError("Mod-Paket nicht gefunden: %s" % source)
    target_dir = mods_version_dir(game_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    # Remove older versions of this mod; two versions side by side would both load.
    # Package names are "<mod id>_<version>.wotmod".
    prefix = source.name.rsplit("_", 1)[0]
    for old in target_dir.glob(prefix + "_*.wotmod"):
        if old.name != source.name:
            old.unlink()
    target = target_dir / source.name
    shutil.copyfile(str(source), str(target))
    return target
