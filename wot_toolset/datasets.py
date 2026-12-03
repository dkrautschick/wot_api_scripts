"""Everything the toolset knows, as flat tables.

Each dataset is one table with typed columns: one row per vehicle, per
vehicle and battle mode, per equipment slot, per crew member, per perk and so
on. "Long" tables (one row per vehicle and mode instead of one column per
mode) are deliberate: they filter and pivot well in a spreadsheet.

The tables are built from the API snapshot, the client export and the merged
model. A table without rows is left out.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Iterable, List, Optional

from .export import MASTERY, NATIONS, ROLES, TYPES
from .model import all_tankmen

TEXT, NUMBER, BOOL, DATE = "text", "number", "bool", "date"

MODES = {
    "all": "Alle Gefechte",
    "random": "Zufallsgefechte",
    "clan": "Clangefechte",
    "company": "Kompaniegefechte",
    "team": "Teamgefechte",
    "regular_team": "Feste Teams",
    "stronghold_skirmish": "Bollwerk: Gefechte",
    "stronghold_defense": "Bollwerk: Verteidigung",
    "globalmap": "Weltkarte",
    "epic": "Große Gefechte",
    "ranked_battles": "Ranglistengefechte",
    "ranked_10x10": "Ranglistengefechte 10 gegen 10",
    "fallout": "Stahljagd",
    "historical": "Historische Gefechte",
}

STAT_LABELS = {
    "battles": "Gefechte",
    "wins": "Siege",
    "losses": "Niederlagen",
    "draws": "Unentschieden",
    "survived_battles": "Überlebt",
    "survived": "Überlebt",
    "xp": "Erfahrung",
    "battle_avg_xp": "Ø Erfahrung",
    "avgXP": "Ø Erfahrung",
    "max_xp": "Höchste Erfahrung",
    "maxXP": "Höchste Erfahrung",
    "frags": "Abschüsse",
    "max_frags": "Meiste Abschüsse",
    "maxFrags": "Meiste Abschüsse",
    "avgFrags": "Ø Abschüsse",
    "spotted": "Aufgeklärt",
    "shots": "Schüsse",
    "hits": "Treffer",
    "hits_percents": "Trefferquote %",
    "hitsEfficiency": "Trefferquote",
    "piercings": "Durchschläge",
    "piercings_received": "Durchschläge erhalten",
    "damage_dealt": "Schaden verursacht",
    "damageDealt": "Schaden verursacht",
    "damage_received": "Schaden erhalten",
    "damageReceived": "Schaden erhalten",
    "max_damage": "Höchster Schaden",
    "maxDamage": "Höchster Schaden",
    "avgDamage": "Ø Schaden",
    "avgDamageReceived": "Ø Schaden erhalten",
    "capture_points": "Eroberungspunkte",
    "capturePoints": "Eroberungspunkte",
    "dropped_capture_points": "Verteidigungspunkte",
    "droppedCapturePoints": "Verteidigungspunkte",
    "avg_damage_blocked": "Ø geblockter Schaden",
    "avgDamageBlocked": "Ø geblockter Schaden",
    "damageBlockedByArmor": "Geblockter Schaden",
    "avg_damage_assisted": "Ø Unterstützungsschaden",
    "avg_damage_assisted_radio": "Ø Unterstützung durch Aufklärung",
    "avg_damage_assisted_track": "Ø Unterstützung durch Kettenschäden",
    "avg_damage_assisted_stun": "Ø Unterstützung durch Betäubung",
    "damageAssistedTrack": "Unterstützung durch Kettenschäden",
    "damageAssistedRadio": "Unterstützung durch Aufklärung",
    "radio_assisted_damage": "Unterstützung durch Aufklärung",
    "track_assisted_damage": "Unterstützung durch Kettenschäden",
    "stun_assisted_damage": "Unterstützung durch Betäubung",
    "stun_number": "Betäubungen",
    "tanking_factor": "Panzerungsnutzung",
    "survivalEfficiency": "Überlebensquote",
    "explosion_hits": "Sprengtreffer",
    "explosion_hits_received": "Sprengtreffer erhalten",
    "direct_hits_received": "Treffer erhalten",
    "no_damage_direct_hits_received": "Treffer ohne Schaden erhalten",
    "battles_on_stunning_vehicles": "Gefechte mit Betäubungsfahrzeugen",
    "markOfMastery": "Meisterabzeichen",
    "marksOnGun": "Auszeichnungsmarken",
}

ACCOUNT_LABELS = {
    "nickname": "Spielername",
    "account_id": "Konto-ID",
    "global_rating": "Persönliche Wertung",
    "globalRating": "Persönliche Wertung",
    "clan_id": "Clan-ID",
    "client_language": "Sprache des Clients",
    "created_at": "Konto erstellt",
    "updated_at": "Daten aktualisiert",
    "last_battle_time": "Letztes Gefecht",
    "logout_at": "Zuletzt abgemeldet",
    "credits": "Kreditpunkte",
    "gold": "Gold",
    "bonds": "Anleihen",
    "free_xp": "Freie Erfahrung",
    "freeXP": "Freie Erfahrung",
    "equipCoin": "Komponenten",
    "is_premium": "Premium aktiv",
    "isPremium": "Premium aktiv",
    "premium_expires_at": "Premium läuft bis",
    "premiumExpiresAt": "Premium läuft bis",
    "battle_life_time": "Gefechtszeit in Sekunden",
    "is_bound_to_phone": "Mit Telefon verknüpft",
    "ban_time": "Gesperrt bis",
    "ban_info": "Sperrgrund",
    "vehicleSlots": "Stellplätze",
    "barracksBerths": "Kasernenplätze",
}

DATE_KEYS = {
    "created_at", "updated_at", "last_battle_time", "logout_at", "premium_expires_at", "premiumExpiresAt",
    "expiration_time", "ban_time", "in_garage_updated",
}

ITEM_KINDS = {
    "equipment": "Ausrüstung",
    "consumables": "Verbrauchsmaterial",
    "directives": "Direktive",
    "shells": "Munition",
    "modules": "Modul",
    "crewBooks": "Besatzungsbuch",
    "reserves": "Persönliche Reserve",
}
DEVICE_KINDS = {"regular": "normal", "deluxe": "verbessert", "trophy": "Beute", "modernized": "experimentell"}
CATEGORIES = {
    "firepower": "Feuerkraft",
    "survivability": "Überlebensfähigkeit",
    "mobility": "Beweglichkeit",
    "scouting": "Aufklärung",
}


def col(key: str, label: str, kind: str = TEXT) -> dict:
    return {"key": key, "label": label, "type": kind}


def flatten(value: Any, prefix: str = "") -> Dict[str, Any]:
    """Scalar leaves of nested dicts as ``{"a.b.c": value}``.

    Lists of plain values are joined; lists of records are dropped, because
    they have no place in a single table row.
    """
    result: Dict[str, Any] = {}
    if isinstance(value, dict):
        for key, child in value.items():
            path = "%s.%s" % (prefix, key) if prefix else str(key)
            if isinstance(child, dict):
                result.update(flatten(child, path))
            elif isinstance(child, (list, tuple)):
                if all(not isinstance(item, (dict, list, tuple)) for item in child):
                    result[path] = ", ".join(str(item) for item in child if item is not None)
            else:
                result[path] = child
    return result


def _kind_of(key: str, values: Iterable[Any]) -> str:
    present = [v for v in values if v is not None and v != ""]
    if key.rsplit(".", 1)[-1] in DATE_KEYS and all(isinstance(v, (int, float)) for v in present):
        return DATE
    if present and all(isinstance(v, bool) for v in present):
        return BOOL
    if present and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in present):
        return NUMBER
    return TEXT


def auto_columns(rows: List[dict], fixed: List[dict], labels: Optional[dict] = None) -> List[dict]:
    """``fixed`` columns first, then one column per further key in order of appearance."""
    labels = labels or {}
    known = {column["key"] for column in fixed}
    keys: List[str] = []
    for row in rows:
        for key in row:
            if key not in known and key not in keys:
                keys.append(key)
    columns = list(fixed)
    for key in keys:
        label = labels.get(key) or labels.get(key.rsplit(".", 1)[-1])
        if label and "." in key and key not in labels:
            label = "%s (%s)" % (label, key.rsplit(".", 1)[0])
        columns.append(col(key, label or key, _kind_of(key, (row.get(key) for row in rows))))
    return columns


def _dataset(ds_id: str, title: str, description: str, source: str, columns: List[dict], rows: List[dict]) -> dict:
    return {"id": ds_id, "title": title, "description": description, "source": source,
            "columns": columns, "rows": rows}


def _name(item: Optional[dict]) -> Optional[str]:
    if not item:
        return None
    return item.get("name") or item.get("tag")


def _vehicle_columns() -> List[dict]:
    return [col("vehicleId", "Panzer-ID", NUMBER), col("vehicle", "Panzer"), col("nation", "Nation"),
            col("tier", "Stufe", NUMBER), col("type", "Typ")]


def _vehicle_cells(vehicle: Optional[dict], vehicle_id: Any = None) -> dict:
    vehicle = vehicle or {}
    return {
        "vehicleId": vehicle.get("id", vehicle_id),
        "vehicle": vehicle.get("name") or ("Unbekanntes Fahrzeug (%s)" % vehicle_id if vehicle_id is not None else None),
        "nation": NATIONS.get(vehicle.get("nation"), vehicle.get("nation")),
        "tier": vehicle.get("tier"),
        "type": TYPES.get(vehicle.get("type"), vehicle.get("type")),
    }


def _perks(tankman: dict) -> List[dict]:
    """All perks of a crew member: (perk, role it belongs to or None)."""
    result = [{"skill": skill, "role": None} for skill in tankman.get("skills") or [] if skill]
    for role, skills in (tankman.get("bonusSkills") or {}).items():
        result.extend({"skill": skill, "role": role} for skill in skills or [] if skill)
    return result


# -- the tables ----------------------------------------------------------

def vehicles_table(model: dict) -> dict:
    columns = _vehicle_columns() + [
        col("premium", "Premium", BOOL), col("elite", "Elite", BOOL), col("favorite", "Favorit", BOOL),
        col("rented", "Gemietet", BOOL), col("role", "Rolle"),
        col("battles", "Gefechte", NUMBER), col("wins", "Siege", NUMBER), col("winRate", "Siegrate %", NUMBER),
        col("avgDamage", "Ø Schaden", NUMBER), col("avgXP", "Ø Erfahrung", NUMBER),
        col("mastery", "Meisterabzeichen"), col("marksOnGun", "Auszeichnungsmarken", NUMBER),
        col("equipment1", "Ausrüstung 1"), col("equipment2", "Ausrüstung 2"), col("equipment3", "Ausrüstung 3"),
        col("consumable1", "Verbrauchsmaterial 1"), col("consumable2", "Verbrauchsmaterial 2"),
        col("consumable3", "Verbrauchsmaterial 3"), col("directive", "Direktive"),
        col("crewSeats", "Besatzungsplätze", NUMBER), col("crewFilled", "Plätze besetzt", NUMBER),
        col("perks", "Vorteile gesamt", NUMBER),
        col("gun", "Kanone"), col("turret", "Turm"), col("engine", "Motor"), col("chassis", "Fahrwerk"),
        col("radio", "Funkgerät"),
        col("fieldModSteps", "Feldmodifikation: erreichte Stufen", NUMBER),
        col("fieldModTotal", "Feldmodifikation: Stufen gesamt", NUMBER),
        col("state", "Zustand"), col("crewTraining", "Beschleunigte Ausbildung", BOOL),
        col("vehicleXP", "Erfahrung auf dem Panzer", NUMBER),
        col("sellCredits", "Verkaufspreis in Kreditpunkten", NUMBER),
        col("inApi", "In der API", BOOL), col("inClient", "Im Client-Export", BOOL),
    ]
    rows = []
    for vehicle in model.get("vehicles") or []:
        stats = vehicle.get("stats") or {}
        row = _vehicle_cells(vehicle)
        row.update({
            "premium": vehicle.get("isPremium"), "battles": stats.get("battles"), "wins": stats.get("wins"),
            "winRate": stats.get("winRate"), "avgDamage": stats.get("avgDamage"), "avgXP": stats.get("avgXP"),
            "mastery": MASTERY.get(stats.get("markOfMastery") or 0) or None, "marksOnGun": stats.get("marksOnGun"),
            "inApi": vehicle.get("inApi"), "inClient": vehicle.get("inClient"),
        })
        if vehicle.get("inClient"):
            installed = {key: (vehicle.get(key) or {}).get("installed") or []
                         for key in ("equipment", "consumables", "directives")}
            for index in range(3):
                for key, prefix in (("equipment", "equipment"), ("consumables", "consumable")):
                    items = installed[key]
                    row["%s%d" % (prefix, index + 1)] = _name(items[index]) if index < len(items) else None
            row["directive"] = _name(installed["directives"][0]) if installed["directives"] else None
            crew = vehicle.get("crew") or []
            filled = [seat["tankman"] for seat in crew if seat.get("tankman")]
            modules = vehicle.get("modules") or {}
            field_mods = vehicle.get("fieldModifications") or {}
            condition = vehicle.get("condition") or {}
            row.update({
                "elite": vehicle.get("isElite"), "favorite": vehicle.get("isFavorite"),
                "rented": vehicle.get("isRented"), "role": vehicle.get("role"),
                "crewSeats": len(crew), "crewFilled": len(filled),
                "perks": sum(len(_perks(tankman)) for tankman in filled),
                "gun": _name(modules.get("gun")), "turret": _name(modules.get("turret")),
                "engine": _name(modules.get("engine")), "chassis": _name(modules.get("chassis")),
                "radio": _name(modules.get("radio")),
                "fieldModSteps": field_mods.get("receivedSteps") if field_mods.get("exists") else None,
                "fieldModTotal": field_mods.get("totalSteps") if field_mods.get("exists") else None,
                "state": condition.get("state"), "crewTraining": condition.get("acceleratedCrewTraining"),
                "vehicleXP": vehicle.get("xp"), "sellCredits": condition.get("sellPriceCredits"),
            })
        rows.append(row)
    return _dataset("panzer", "Panzer", "Eine Zeile je Panzer mit den wichtigsten Angaben aus beiden Quellen.",
                    "API und Client", columns, rows)


def _mode_rows(blocks: dict, lead: dict) -> List[dict]:
    rows = []
    for mode, values in blocks.items():
        if not isinstance(values, dict) or not values.get("battles"):
            continue
        row = dict(lead)
        row["mode"] = MODES.get(mode, mode)
        row.update({key: value for key, value in flatten(values).items()})
        battles = values.get("battles")
        if battles and values.get("wins") is not None:
            row["winRate"] = round(100.0 * values["wins"] / battles, 2)
        if battles and values.get("damage_dealt") is not None:
            row["avgDamage"] = round(float(values["damage_dealt"]) / battles, 1)
        rows.append(row)
    return rows


def stats_by_mode_table(model: dict, api: dict) -> dict:
    by_id = {vehicle["id"]: vehicle for vehicle in model.get("vehicles") or []}
    rows = []
    for tank_id, entry in (api.get("tankStats") or {}).items():
        lead = _vehicle_cells(by_id.get(int(tank_id)), int(tank_id))
        rows.extend(_mode_rows(entry, lead))
    fixed = _vehicle_columns() + [col("mode", "Gefechtsart"), col("battles", "Gefechte", NUMBER),
                                  col("wins", "Siege", NUMBER), col("winRate", "Siegrate %", NUMBER),
                                  col("avgDamage", "Ø Schaden", NUMBER)]
    return _dataset("statistik", "Statistik je Gefechtsart",
                    "Eine Zeile je Panzer und Gefechtsart, in der der Panzer Gefechte hat.",
                    "API", auto_columns(rows, fixed, STAT_LABELS), rows)


def account_stats_table(api: dict) -> dict:
    statistics = (api.get("accountInfo") or {}).get("statistics") or {}
    rows = _mode_rows(statistics, {})
    fixed = [col("mode", "Gefechtsart"), col("battles", "Gefechte", NUMBER), col("wins", "Siege", NUMBER),
             col("winRate", "Siegrate %", NUMBER), col("avgDamage", "Ø Schaden", NUMBER)]
    return _dataset("kontostatistik", "Kontostatistik je Gefechtsart",
                    "Die Gesamtwerte des Kontos über alle Panzer, eine Zeile je Gefechtsart.",
                    "API", auto_columns(rows, fixed, STAT_LABELS), rows)


def client_stats_table(model: dict, client: dict) -> dict:
    by_id = {vehicle["id"]: vehicle for vehicle in model.get("vehicles") or []}
    rows = []
    for entry in client.get("vehicles") or []:
        stats = entry.get("stats")
        if not stats or entry.get("intCD") is None:
            continue
        row = _vehicle_cells(by_id.get(int(entry["intCD"])), entry["intCD"])
        row.update({key: value for key, value in stats.items() if key != "markOfMastery"})
        row["mastery"] = MASTERY.get(stats.get("markOfMastery") or 0) or None
        rows.append(row)
    fixed = _vehicle_columns() + [col("battles", "Gefechte", NUMBER), col("wins", "Siege", NUMBER),
                                  col("mastery", "Meisterabzeichen")]
    return _dataset("statistik_client", "Statistik aus dem Client",
                    "Zufallsgefechte je Panzer, wie der Spielclient sie führt.",
                    "Client", auto_columns(rows, fixed, STAT_LABELS), rows)


def loadout_table(model: dict) -> dict:
    columns = _vehicle_columns() + [
        col("kind", "Art"), col("setup", "Belegung", NUMBER), col("active", "Aktive Belegung", BOOL),
        col("slot", "Platz", NUMBER), col("item", "Eingebaut"), col("variant", "Ausführung"),
        col("level", "Stufe des Teils", NUMBER), col("itemCategories", "Kategorie des Teils"),
        col("slotCategories", "Kategorie des Platzes"), col("tag", "Technischer Name"),
    ]
    rows = []
    for vehicle in model.get("vehicles") or []:
        if not vehicle.get("inClient"):
            continue
        slots = vehicle.get("equipmentSlots") or []
        for key in ("equipment", "consumables", "directives"):
            layout = vehicle.get(key) or {}
            setups = layout.get("setups") or [layout.get("installed") or []]
            for setup_index, setup in enumerate(setups):
                for slot_index, item in enumerate(setup):
                    row = _vehicle_cells(vehicle)
                    slot = slots[slot_index] if key == "equipment" and slot_index < len(slots) else {}
                    row.update({
                        "kind": ITEM_KINDS[key], "setup": setup_index + 1,
                        "active": setup_index == (layout.get("active") or 0), "slot": slot_index + 1,
                        "item": _name(item),
                        "variant": DEVICE_KINDS.get((item or {}).get("kind")) if key == "equipment" and item else None,
                        "level": (item or {}).get("level") if key == "equipment" else None,
                        "itemCategories": ", ".join(CATEGORIES.get(c, c) for c in (item or {}).get("categories") or []) or None,
                        "slotCategories": ", ".join(CATEGORIES.get(c, c) for c in slot.get("categories") or []) or None,
                        "tag": (item or {}).get("tag"),
                    })
                    rows.append(row)
    return _dataset("ausruestung", "Ausrüstung, Verbrauchsmaterial und Direktiven",
                    "Eine Zeile je Platz und Belegung. Ein leerer Platz hat kein eingebautes Teil.",
                    "Client", columns, rows)


def shells_table(model: dict) -> dict:
    columns = _vehicle_columns() + [col("shell", "Granate"), col("shellType", "Granatentyp"),
                                    col("count", "Anzahl", NUMBER), col("tag", "Technischer Name")]
    rows = []
    for vehicle in model.get("vehicles") or []:
        for shell in (vehicle.get("shells") or {}).get("installed") or []:
            if not shell:
                continue
            row = _vehicle_cells(vehicle)
            row.update({"shell": _name(shell), "shellType": shell.get("type"), "count": shell.get("count"),
                        "tag": shell.get("tag")})
            rows.append(row)
    return _dataset("munition", "Munition", "Eine Zeile je geladener Granatensorte.", "Client", columns, rows)


def modules_table(model: dict) -> dict:
    labels = (("gun", "Kanone"), ("turret", "Turm"), ("engine", "Motor"), ("chassis", "Fahrwerk"), ("radio", "Funkgerät"))
    columns = _vehicle_columns() + [col("moduleType", "Modulart"), col("module", "Modul"),
                                    col("level", "Stufe des Moduls", NUMBER), col("tag", "Technischer Name")]
    rows = []
    for vehicle in model.get("vehicles") or []:
        for key, label in labels:
            module = (vehicle.get("modules") or {}).get(key)
            if not module:
                continue
            row = _vehicle_cells(vehicle)
            row.update({"moduleType": label, "module": _name(module), "level": module.get("level"), "tag": module.get("tag")})
            rows.append(row)
    return _dataset("module", "Eingebaute Module", "Eine Zeile je eingebautem Modul.", "Client", columns, rows)


def _tankman_cells(tankman: dict, place: str, vehicle: Optional[dict], roles: List[str]) -> dict:
    efficiency = tankman.get("currentVehicleSkillsEfficiency")
    if efficiency is None:
        efficiency = tankman.get("skillsEfficiency")
    return {
        "place": place,
        "vehicle": (vehicle or {}).get("name"),
        "tier": (vehicle or {}).get("tier"),
        "roles": "/".join(ROLES.get(role, role or "") for role in (roles or [tankman.get("role")])),
        "name": tankman.get("name"),
        "rank": tankman.get("rank"),
        "nation": NATIONS.get(tankman.get("nation"), tankman.get("nation")),
        "trainedFor": (tankman.get("nativeVehicle") or {}).get("name"),
        "efficiency": None if efficiency is None else round(float(efficiency) * 100, 1),
        "tankmanId": tankman.get("invID"),
    }


def _all_crew(model: dict, client: dict) -> List[dict]:
    entries = []
    by_id = {vehicle["id"]: vehicle for vehicle in model.get("vehicles") or []}
    for entry in all_tankmen(model):
        place = "Panzer" if entry["vehicleId"] is not None else "Kaserne"
        entries.append({"tankman": entry["tankman"], "place": place, "vehicle": by_id.get(entry["vehicleId"]),
                        "roles": entry["roles"]})
    for tankman in client.get("dismissed") or []:
        if tankman:
            entries.append({"tankman": tankman, "place": "Entlassen", "vehicle": None, "roles": []})
    return entries


def crew_table(model: dict, client: dict) -> dict:
    columns = [
        col("place", "Ort"), col("vehicle", "Panzer"), col("tier", "Stufe", NUMBER), col("roles", "Funktion"),
        col("name", "Name"), col("rank", "Rang"), col("nation", "Nation"), col("trainedFor", "Ausgebildet für"),
        col("efficiency", "Wirkung der Vorteile %", NUMBER), col("perks", "Vorteile", NUMBER),
        col("perksComplete", "Davon voll ausgebildet", NUMBER), col("newPerks", "Noch wählbare Vorteile", NUMBER),
        col("totalXP", "Erfahrung gesamt", NUMBER), col("freeXP", "Nicht verteilte Erfahrung", NUMBER),
        col("female", "Weiblich", BOOL), col("perkList", "Liste der Vorteile"), col("tankmanId", "Besatzungs-ID", NUMBER),
    ]
    rows = []
    for entry in _all_crew(model, client):
        tankman = entry["tankman"]
        perks = _perks(tankman)
        row = _tankman_cells(tankman, entry["place"], entry["vehicle"], entry["roles"])
        row.update({
            "perks": len(perks),
            "perksComplete": sum(1 for perk in perks if (perk["skill"].get("level") or 0) >= 100),
            "newPerks": tankman.get("newSkillsCount"),
            "totalXP": tankman.get("totalXP"), "freeXP": tankman.get("freeXP"), "female": tankman.get("isFemale"),
            "perkList": ", ".join(_name(perk["skill"]) or "?" for perk in perks) or None,
        })
        rows.append(row)
    return _dataset("besatzung", "Besatzung", "Eine Zeile je Besatzungsmitglied: in Panzern, in der Kaserne und entlassen.",
                    "Client", columns, rows)


def perks_table(model: dict, client: dict) -> dict:
    columns = [
        col("place", "Ort"), col("vehicle", "Panzer"), col("tier", "Stufe", NUMBER), col("roles", "Funktion"),
        col("name", "Name"), col("perk", "Vorteil"), col("level", "Ausbildungsstand %", NUMBER),
        col("perkRole", "Gehört zur Funktion"), col("free", "Gratis-Vorteil", BOOL), col("activeNow", "Wirkt gerade", BOOL),
        col("tag", "Technischer Name"), col("tankmanId", "Besatzungs-ID", NUMBER),
    ]
    rows = []
    for entry in _all_crew(model, client):
        tankman = entry["tankman"]
        for perk in _perks(tankman):
            skill = perk["skill"]
            row = _tankman_cells(tankman, entry["place"], entry["vehicle"], entry["roles"])
            for key in ("rank", "nation", "trainedFor", "efficiency"):
                row.pop(key, None)
            row.update({
                "perk": _name(skill), "level": skill.get("level"),
                "perkRole": ROLES.get(perk["role"] or tankman.get("role"), perk["role"] or tankman.get("role")),
                "free": skill.get("isFree"), "activeNow": skill.get("isActive"), "tag": skill.get("tag"),
            })
            rows.append(row)
    return _dataset("vorteile", "Vorteile der Besatzung", "Eine Zeile je gelerntem Vorteil.", "Client", columns, rows)


def depot_table(client: dict) -> dict:
    columns = [col("kind", "Art"), col("item", "Bezeichnung"), col("detail", "Einzelheit"),
               col("level", "Stufe", NUMBER), col("count", "Anzahl", NUMBER), col("tag", "Technischer Name")]
    depot = client.get("depot") or {}
    rows = []
    for key, label in ITEM_KINDS.items():
        for item in depot.get(key) or []:
            if not item:
                continue
            detail = None
            if key == "equipment":
                detail = DEVICE_KINDS.get(item.get("kind"))
            elif key in ("shells", "reserves", "crewBooks"):
                detail = item.get("type")
            name = _name(item) or "Unbekannt (%s)" % item.get("intCD", item.get("id", "?"))
            rows.append({"kind": label, "item": name, "detail": detail,
                         "level": item.get("level"), "count": item.get("count"), "tag": item.get("tag")})
    blueprints = depot.get("blueprints") or {}
    if blueprints.get("universal"):
        rows.append({"kind": "Blaupausen-Fragment", "item": "Universell", "count": blueprints["universal"]})
    for nation, count in sorted((blueprints.get("national") or {}).items()):
        if count:
            rows.append({"kind": "Blaupausen-Fragment", "item": NATIONS.get(nation, nation), "count": count})
    return _dataset("depot", "Depot", "Alles, was nicht eingebaut ist: Ausrüstung, Verbrauchsmaterial, Munition, "
                    "Module, Besatzungsbücher, Reserven und Blaupausen-Fragmente.", "Client", columns, rows)


def account_table(api: dict, client: dict) -> dict:
    columns = [col("source", "Quelle"), col("item", "Angabe"), col("value", "Wert"), col("key", "Technischer Name")]
    rows = []

    def add(source: str, key: str, value: Any) -> None:
        if value is None or isinstance(value, (dict, list)):
            return
        label = ACCOUNT_LABELS.get(key.rsplit(".", 1)[-1], key)
        kind = DATE if key.rsplit(".", 1)[-1] in DATE_KEYS else None
        rows.append({"source": source, "item": label, "value": value, "key": key, "_type": kind})

    info = api.get("accountInfo") or {}
    for key, value in info.items():
        if key not in ("statistics", "private"):
            add("API", key, value)
    for key, value in (info.get("private") or {}).items():
        add("API", "private." + key, value)
    for key, value in (info.get("statistics") or {}).items():
        add("API", "statistics." + key, value)
    for key, value in (client.get("balances") or {}).items():
        add("Client", key, value)
    for key, value in (client.get("account") or {}).items():
        add("Client", "account." + key, value)
    return _dataset("konto", "Konto", "Währungen, Premium und allgemeine Angaben zum Konto, eine Zeile je Angabe.",
                    "API und Client", columns, rows)


def _achievement_rows(record: dict, names: dict, lead: dict) -> List[dict]:
    groups = (("achievements", "Auszeichnung"), ("max_series", "Längste Serie"), ("series", "Laufende Serie"),
              ("frags", "Abschüsse für Auszeichnung"))
    rows = []
    for key, label in groups:
        for name, count in (record.get(key) or {}).items():
            if not count:
                continue
            known = names.get(name) or {}
            row = dict(lead)
            row.update({"group": label, "achievement": known.get("name") or name, "count": count,
                        "section": known.get("section"), "tag": name})
            rows.append(row)
    return rows


def achievements_table(api: dict) -> dict:
    columns = [col("group", "Art"), col("achievement", "Auszeichnung"), col("count", "Anzahl", NUMBER),
               col("section", "Bereich"), col("tag", "Technischer Name")]
    rows = _achievement_rows(api.get("accountAchievements") or {}, api.get("achievementNames") or {}, {})
    return _dataset("auszeichnungen", "Auszeichnungen des Kontos", "Eine Zeile je Auszeichnung oder Serie.",
                    "API", columns, rows)


def tank_achievements_table(model: dict, api: dict) -> dict:
    by_id = {vehicle["id"]: vehicle for vehicle in model.get("vehicles") or []}
    columns = _vehicle_columns() + [col("group", "Art"), col("achievement", "Auszeichnung"),
                                    col("count", "Anzahl", NUMBER), col("section", "Bereich"),
                                    col("tag", "Technischer Name")]
    rows = []
    names = api.get("achievementNames") or {}
    for tank_id, record in (api.get("tankAchievements") or {}).items():
        rows.extend(_achievement_rows(record, names, _vehicle_cells(by_id.get(int(tank_id)), int(tank_id))))
    return _dataset("auszeichnungen_panzer", "Auszeichnungen je Panzer", "Eine Zeile je Panzer und Auszeichnung.",
                    "API", columns, rows)


def tech_table(model: dict, api: dict) -> dict:
    by_id = {vehicle["id"]: vehicle for vehicle in model.get("vehicles") or []}
    rows = []
    for tank_id, info in (api.get("vehicleInfo") or {}).items():
        if not info:
            continue
        row = _vehicle_cells(by_id.get(int(tank_id)), int(tank_id))
        row.update({"priceCredit": info.get("price_credit"), "priceGold": info.get("price_gold")})
        row.update(flatten(info.get("default_profile") or {}))
        rows.append(row)
    fixed = _vehicle_columns() + [col("priceCredit", "Preis in Kreditpunkten", NUMBER),
                                  col("priceGold", "Preis in Gold", NUMBER)]
    return _dataset("technik", "Technische Daten",
                    "Werte der Grundausstattung laut Enzyklopädie, nicht der eigenen Ausbaustufe.",
                    "API", auto_columns(rows, fixed), rows)


def private_records_table(ds_id: str, title: str, description: str, records: Any, model: Optional[dict] = None,
                          id_label: str = "ID") -> dict:
    """A table for private account data that the API returns as ``{id: record or value}``."""
    by_id = {vehicle["id"]: vehicle for vehicle in (model or {}).get("vehicles") or []}
    rows = []
    for key, record in (records or {}).items() if isinstance(records, dict) else []:
        row: Dict[str, Any] = {"id": key}
        if model is not None:
            try:
                row = _vehicle_cells(by_id.get(int(key)), int(key))
            except ValueError:
                pass
        row.update(flatten(record) if isinstance(record, dict) else {"value": record})
        rows.append(row)
    fixed = _vehicle_columns() if model is not None else [col("id", id_label)]
    return _dataset(ds_id, title, description, "API", auto_columns(rows, fixed, {"value": "Stand", "count": "Anzahl",
                    "state": "Zustand", "expiration_time": "Läuft ab"}), rows)


def build_datasets(model: dict, api_snapshot: Optional[dict] = None, client_export: Optional[dict] = None) -> List[dict]:
    api = api_snapshot or {}
    client = client_export or {}
    private = (api.get("accountInfo") or {}).get("private") or {}
    builders: List[Callable[[], dict]] = [
        lambda: vehicles_table(model),
        lambda: stats_by_mode_table(model, api),
        lambda: client_stats_table(model, client),
        lambda: loadout_table(model),
        lambda: shells_table(model),
        lambda: modules_table(model),
        lambda: crew_table(model, client),
        lambda: perks_table(model, client),
        lambda: depot_table(client),
        lambda: account_table(api, client),
        lambda: account_stats_table(api),
        lambda: achievements_table(api),
        lambda: tank_achievements_table(model, api),
        lambda: tech_table(model, api),
        lambda: private_records_table("reserven", "Persönliche Reserven (API)",
                                      "Reserven des Kontos, wie die API sie meldet.", private.get("boosters"),
                                      id_label="Reserve-ID"),
        lambda: private_records_table("mietfahrzeuge", "Gemietete Fahrzeuge", "Laufende Mieten laut API.",
                                      private.get("rented"), model),
        lambda: private_records_table("auftraege", "Persönliche Aufträge", "Stand je Auftrag laut API.",
                                      private.get("personal_missions"), id_label="Auftrags-ID"),
    ]
    datasets = []
    for build in builders:
        dataset = build()
        if dataset["rows"]:
            datasets.append(dataset)
    return datasets


# -- filtering and formatting for exports --------------------------------

def cell_type(dataset: dict, row: dict, column: dict) -> str:
    """Type of one cell; the account table carries it per row."""
    if column["key"] == "value" and row.get("_type"):
        return row["_type"]
    return column["type"]


def select(dataset: dict, query: str = "", columns: Optional[List[str]] = None) -> dict:
    """The dataset reduced to rows containing ``query`` and to the named columns."""
    chosen = [c for c in dataset["columns"] if not columns or c["key"] in columns]
    if columns:
        chosen.sort(key=lambda c: columns.index(c["key"]))
    rows = dataset["rows"]
    needle = (query or "").strip().lower()
    if needle:
        rows = [row for row in rows
                if needle in " ".join(str(row.get(c["key"])) for c in dataset["columns"]
                                      if row.get(c["key"]) is not None).lower()]
    result = dict(dataset)
    result.update({"columns": chosen, "rows": rows})
    return result
