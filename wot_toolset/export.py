"""Write the garage model as CSV or JSON.

CSV files use UTF-8 with a byte order mark and ``;`` as separator by default,
which is what a German Excel opens correctly with a double click.
"""
from __future__ import annotations

import csv
import io
import json
import time
import zipfile
from typing import List, Optional

from .model import all_tankmen

NATIONS = {
    "ussr": "UdSSR",
    "germany": "Deutschland",
    "usa": "USA",
    "china": "China",
    "france": "Frankreich",
    "uk": "Großbritannien",
    "japan": "Japan",
    "czech": "Tschechoslowakei",
    "sweden": "Schweden",
    "poland": "Polen",
    "italy": "Italien",
}
TYPES = {
    "lightTank": "Leichter Panzer",
    "mediumTank": "Mittlerer Panzer",
    "heavyTank": "Schwerer Panzer",
    "AT-SPG": "Jagdpanzer",
    "SPG": "Selbstfahrlafette",
}
ROLES = {
    "commander": "Kommandant",
    "gunner": "Richtschütze",
    "driver": "Fahrer",
    "radioman": "Funker",
    "loader": "Ladeschütze",
}
MASTERY = {0: "", 1: "3. Klasse", 2: "2. Klasse", 3: "1. Klasse", 4: "Panzerass"}

# How many columns each slot group gets in the vehicle table.
EQUIPMENT_SLOTS = 3
CONSUMABLE_SLOTS = 3
MAX_CREW = 6


def _name(item: Optional[dict]) -> str:
    if not item:
        return ""
    return item.get("name") or item.get("tag") or ""


def _slots(layout: Optional[dict], count: int) -> List[str]:
    installed = (layout or {}).get("installed") or []
    names = [_name(item) for item in installed[:count]]
    return names + [""] * (count - len(names))


def skill_text(skill: Optional[dict]) -> str:
    if not skill:
        return ""
    name = _name(skill)
    level = skill.get("level")
    if level is None or level >= 100:
        return name
    return "%s (%s %%)" % (name, level)


def tankman_skills(tankman: dict) -> List[str]:
    """Main perks first, then the perks of additional roles."""
    texts = [skill_text(s) for s in tankman.get("skills") or [] if s]
    for role, skills in sorted((tankman.get("bonusSkills") or {}).items()):
        for skill in skills or []:
            if skill:
                texts.append("%s [%s]" % (skill_text(skill), ROLES.get(role, role)))
    return texts


def _crew_cell(seat: dict) -> str:
    tankman = seat.get("tankman")
    roles = "/".join(ROLES.get(r, r) for r in seat.get("roles") or [])
    if not tankman:
        return "%s: unbesetzt" % roles if roles else "unbesetzt"
    skills = ", ".join(tankman_skills(tankman))
    return "%s: %s%s" % (roles or ROLES.get(tankman.get("role"), tankman.get("role") or ""),
                         tankman.get("name") or "",
                         " – " + skills if skills else "")


def _percent(value) -> str:
    if value is None:
        return ""
    return ("%.2f" % value).replace(".", ",")


def _number(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return ("%.1f" % value).replace(".", ",")
    return str(value)


def vehicle_rows(model: dict) -> List[List[str]]:
    header = (
        ["Nation", "Stufe", "Typ", "Panzer", "Premium", "Gefechte", "Siege", "Siegrate %",
         "Ø Schaden", "Ø EP", "Meisterabzeichen", "Auszeichnungsmarken"]
        + ["Ausrüstung %d" % (i + 1) for i in range(EQUIPMENT_SLOTS)]
        + ["Verbrauchsmaterial %d" % (i + 1) for i in range(CONSUMABLE_SLOTS)]
        + ["Direktive", "Munition"]
        + ["Besatzung %d" % (i + 1) for i in range(MAX_CREW)]
        + ["Quelle"]
    )
    rows = [header]
    for vehicle in model.get("vehicles") or []:
        stats = vehicle.get("stats") or {}
        shells = ", ".join(
            "%s× %s" % (s.get("count") or 0, _name(s))
            for s in ((vehicle.get("shells") or {}).get("installed") or [])
            if s
        )
        crew = [_crew_cell(seat) for seat in (vehicle.get("crew") or [])[:MAX_CREW]]
        crew += [""] * (MAX_CREW - len(crew))
        sources = [name for flag, name in (("inApi", "API"), ("inClient", "Client")) if vehicle.get(flag)]
        rows.append(
            [
                NATIONS.get(vehicle.get("nation"), vehicle.get("nation") or ""),
                _number(vehicle.get("tier")),
                TYPES.get(vehicle.get("type"), vehicle.get("type") or ""),
                vehicle.get("name") or "",
                "ja" if vehicle.get("isPremium") else "nein",
                _number(stats.get("battles")),
                _number(stats.get("wins")),
                _percent(stats.get("winRate")),
                _number(stats.get("avgDamage")),
                _number(stats.get("avgXP")),
                MASTERY.get(stats.get("markOfMastery") or 0, ""),
                _number(stats.get("marksOnGun")),
            ]
            + _slots(vehicle.get("equipment"), EQUIPMENT_SLOTS)
            + _slots(vehicle.get("consumables"), CONSUMABLE_SLOTS)
            + _slots(vehicle.get("directives"), 1)
            + [shells]
            + crew
            + ["+".join(sources)]
        )
    return rows


def crew_rows(model: dict) -> List[List[str]]:
    tankmen = all_tankmen(model)
    width = max([len(tankman_skills(entry["tankman"])) for entry in tankmen] or [0])
    header = (
        ["Panzer", "Stufe", "Funktion", "Name", "Nation", "Ausgebildet für", "Wirkung der Vorteile %", "Neue Vorteile"]
        + ["Vorteil %d" % (i + 1) for i in range(width)]
    )
    rows = [header]
    for entry in tankmen:
        tankman = entry["tankman"]
        roles = entry["roles"] or [tankman.get("role")]
        efficiency = tankman.get("currentVehicleSkillsEfficiency")
        if efficiency is None:
            efficiency = tankman.get("skillsEfficiency")
        skills = tankman_skills(tankman)
        rows.append(
            [
                entry["vehicle"] or "Kaserne",
                _number(entry["vehicleTier"]),
                "/".join(ROLES.get(r, r or "") for r in roles),
                tankman.get("name") or "",
                NATIONS.get(tankman.get("nation"), tankman.get("nation") or ""),
                (tankman.get("nativeVehicle") or {}).get("name") or "",
                "" if efficiency is None else _number(round(float(efficiency) * 100)),
                _number(tankman.get("newSkillsCount") or 0),
            ]
            + skills
            + [""] * (width - len(skills))
        )
    return rows


def _safe_cell(value: str) -> str:
    """Keep spreadsheet programs from running a cell as a formula.

    Names come from game data and from the API; a value that starts with
    ``=``, ``+``, ``-`` or ``@`` would otherwise be evaluated on opening.
    """
    text = "" if value is None else str(value)
    if text[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def to_csv(rows: List[List[str]], delimiter: str = ";") -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=delimiter, lineterminator="\r\n")
    writer.writerows([[_safe_cell(cell) for cell in row] for row in rows])
    return buffer.getvalue().encode("utf-8-sig")


def to_json(model: dict) -> bytes:
    return json.dumps(model, ensure_ascii=False, indent=1).encode("utf-8")


# -- tables of the "Daten" view -------------------------------------------

def format_cell(value, kind: str) -> str:
    """One cell as text for CSV: German decimal comma, ja/nein, readable dates."""
    if value is None:
        return ""
    if isinstance(value, bool) or kind == "bool":
        return "ja" if value else "nein"
    if kind == "date" and isinstance(value, (int, float)):
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(value))
    if isinstance(value, float):
        return ("%.2f" % value).rstrip("0").rstrip(".").replace(".", ",")
    return str(value)


def dataset_rows(dataset: dict) -> List[List[str]]:
    """Header and rows of a dataset as text cells."""
    from .datasets import cell_type

    columns = dataset["columns"]
    rows = [[column["label"] for column in columns]]
    for row in dataset["rows"]:
        rows.append([format_cell(row.get(column["key"]), cell_type(dataset, row, column)) for column in columns])
    return rows


def dataset_csv(dataset: dict, delimiter: str = ";") -> bytes:
    return to_csv(dataset_rows(dataset), delimiter)


def datasets_zip(datasets: List[dict], delimiter: str = ";") -> bytes:
    """All tables as CSV files in one ZIP archive."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for dataset in datasets:
            archive.writestr("%s.csv" % dataset["id"], dataset_csv(dataset, delimiter))
    return buffer.getvalue()


def datasets_xlsx(datasets: List[dict]) -> bytes:
    """All tables in one Excel workbook, with an overview sheet in front."""
    from . import xlsx
    from .datasets import cell_type

    overview_rows = [
        [(dataset["title"], "text"), (len(dataset["rows"]), "number"), (dataset["source"], "text"),
         (dataset["description"], "text")]
        for dataset in datasets
    ]
    sheets = [("Übersicht", [("Tabelle", "text"), ("Zeilen", "number"), ("Quelle", "text"), ("Inhalt", "text")],
               overview_rows)]
    for dataset in datasets:
        columns = dataset["columns"]
        rows = [
            [(row.get(column["key"]), cell_type(dataset, row, column)) for column in columns]
            for row in dataset["rows"]
        ]
        sheets.append((dataset["title"], [(column["label"], column["type"]) for column in columns], rows))
    return xlsx.write_workbook(sheets)


def datasets_json(datasets: List[dict]) -> bytes:
    cleaned = []
    for dataset in datasets:
        keys = [column["key"] for column in dataset["columns"]]
        cleaned.append({
            "id": dataset["id"], "title": dataset["title"], "description": dataset["description"],
            "source": dataset["source"], "columns": dataset["columns"],
            "rows": [{key: row.get(key) for key in keys} for row in dataset["rows"]],
        })
    return json.dumps(cleaned, ensure_ascii=False, indent=1).encode("utf-8")
