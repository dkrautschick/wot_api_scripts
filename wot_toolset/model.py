"""Merge the API snapshot and the client export into one garage model.

Vehicles are matched by id: the API's ``tank_id`` is the same number as the
client's vehicle ``intCD``. Either source may be missing.
"""
from __future__ import annotations

from typing import Any, List, Optional

EMPTY_LAYOUT = {"installed": [], "active": 0, "setups": []}


def _win_rate(battles: Optional[int], wins: Optional[int]) -> Optional[float]:
    if not battles or wins is None:
        return None
    return round(100.0 * wins / battles, 2)


def _per_battle(total: Optional[float], battles: Optional[int]) -> Optional[float]:
    if not battles or total is None:
        return None
    return round(float(total) / battles, 1)


def _from_api(entry: dict) -> dict:
    stats = entry.get("stats") or {}
    battles = stats.get("battles")
    return {
        "id": int(entry["tank_id"]),
        "name": entry.get("name"),
        "shortName": entry.get("short_name"),
        "nation": entry.get("nation"),
        "tier": entry.get("tier"),
        "type": entry.get("type"),
        "isPremium": bool(entry.get("is_premium")),
        "tag": entry.get("tag"),
        "icon": entry.get("icon"),
        "inApi": True,
        "inClient": False,
        "stats": {
            "battles": battles,
            "wins": stats.get("wins"),
            "winRate": _win_rate(battles, stats.get("wins")),
            "avgDamage": _per_battle(stats.get("damage_dealt"), battles),
            "avgXP": _per_battle(stats.get("xp"), battles),
            "markOfMastery": stats.get("mark_of_mastery"),
            "marksOnGun": None,
            "source": "api",
        },
    }


def _client_stats(stats: Optional[dict]) -> Optional[dict]:
    if not stats or stats.get("battles") is None:
        return None
    battles = stats.get("battles")
    return {
        "battles": battles,
        "wins": stats.get("wins"),
        "winRate": _win_rate(battles, stats.get("wins")),
        "avgDamage": _round(stats.get("avgDamage")),
        "avgXP": _round(stats.get("avgXP")),
        "markOfMastery": stats.get("markOfMastery"),
        "marksOnGun": stats.get("marksOnGun"),
        "source": "client",
    }


def _round(value: Any) -> Optional[float]:
    try:
        return round(float(value), 1)
    except (TypeError, ValueError):
        return None


def _layout(value: Any) -> dict:
    if not isinstance(value, dict):
        return dict(EMPTY_LAYOUT)
    return {
        "installed": value.get("installed") or [],
        "active": value.get("active") or 0,
        "setups": value.get("setups") or [],
    }


def _apply_client(vehicle: dict, entry: dict) -> dict:
    """Add what only the client knows; fill basics the API did not deliver."""
    for target, source in (
        ("name", "name"),
        ("shortName", "shortName"),
        ("nation", "nation"),
        ("tier", "tier"),
        ("type", "type"),
        ("tag", "tag"),
    ):
        if not vehicle.get(target):
            vehicle[target] = entry.get(source)
    vehicle["isPremium"] = bool(vehicle.get("isPremium") or entry.get("isPremium"))
    vehicle["inClient"] = True
    vehicle["role"] = entry.get("role")
    vehicle["isElite"] = bool(entry.get("isElite"))
    vehicle["isFavorite"] = bool(entry.get("isFavorite"))
    vehicle["isRented"] = bool(entry.get("isRented"))
    vehicle["isCrewFull"] = bool(entry.get("isCrewFull"))
    vehicle["xp"] = entry.get("xp")
    vehicle["modules"] = entry.get("modules") or {}
    vehicle["equipment"] = _layout(entry.get("equipment"))
    vehicle["equipmentSlots"] = entry.get("equipmentSlots") or []
    vehicle["consumables"] = _layout(entry.get("consumables"))
    vehicle["directives"] = _layout(entry.get("directives"))
    vehicle["shells"] = _layout(entry.get("shells"))
    vehicle["crew"] = entry.get("crew") or []
    vehicle["fieldModifications"] = entry.get("fieldModifications") or {}
    vehicle["condition"] = entry.get("condition") or {}

    client_stats = _client_stats(entry.get("stats"))
    if client_stats:
        api_stats = vehicle.get("stats") or {}
        # The client's dossier is the fresher of the two; the API lags a little.
        if client_stats.get("markOfMastery") is None:
            client_stats["markOfMastery"] = api_stats.get("markOfMastery")
        vehicle["stats"] = client_stats
    return vehicle


def _blank(vehicle_id: int) -> dict:
    return {
        "id": vehicle_id,
        "name": None,
        "shortName": None,
        "nation": None,
        "tier": None,
        "type": None,
        "isPremium": False,
        "tag": None,
        "icon": None,
        "inApi": False,
        "inClient": False,
        "stats": {
            "battles": None,
            "wins": None,
            "winRate": None,
            "avgDamage": None,
            "avgXP": None,
            "markOfMastery": None,
            "marksOnGun": None,
            "source": None,
        },
    }


def _sort_key(vehicle: dict):
    return (-(vehicle.get("tier") or 0), vehicle.get("nation") or "", (vehicle.get("name") or "").lower())


def all_tankmen(model: dict) -> List[dict]:
    """Every crew member of the model as a flat list, with where he sits."""
    result = []
    for vehicle in model.get("vehicles", []):
        for seat in vehicle.get("crew") or []:
            tankman = seat.get("tankman")
            if tankman:
                result.append(
                    {
                        "tankman": tankman,
                        "vehicle": vehicle.get("name"),
                        "vehicleId": vehicle.get("id"),
                        "vehicleTier": vehicle.get("tier"),
                        "roles": seat.get("roles") or [],
                    }
                )
    for tankman in model.get("barracks") or []:
        result.append({"tankman": tankman, "vehicle": None, "vehicleId": None, "vehicleTier": None, "roles": []})
    return result


def build_model(api_snapshot: Optional[dict] = None, client_export: Optional[dict] = None) -> dict:
    vehicles = {}
    for entry in (api_snapshot or {}).get("vehicles") or []:
        vehicle = _from_api(entry)
        vehicles[vehicle["id"]] = vehicle
    for entry in (client_export or {}).get("vehicles") or []:
        if entry.get("intCD") is None:
            continue
        vehicle_id = int(entry["intCD"])
        vehicles[vehicle_id] = _apply_client(vehicles.get(vehicle_id) or _blank(vehicle_id), entry)

    ordered = sorted(vehicles.values(), key=_sort_key)
    both = bool(api_snapshot) and bool(client_export)

    api_account = (api_snapshot or {}).get("account") or {}
    client_account = (client_export or {}).get("account") or {}
    client_info = (client_export or {}).get("client") or {}
    model = {
        "account": {
            "name": api_account.get("nickname") or client_account.get("name"),
            "id": api_account.get("id") or client_account.get("databaseID"),
        },
        "sources": {
            "api": None
            if not api_snapshot
            else {
                "fetchedAt": api_snapshot.get("fetchedAt"),
                "realm": api_snapshot.get("realm"),
                "vehicles": len(api_snapshot.get("vehicles") or []),
                "truncated": bool(api_snapshot.get("truncated")),
                "errors": api_snapshot.get("errors") or [],
            },
            "client": None
            if not client_export
            else {
                "exportedAt": client_export.get("exportedAt"),
                "path": client_export.get("_path"),
                "version": client_info.get("version"),
                "realm": client_info.get("realm"),
                "vehicles": len(client_export.get("vehicles") or []),
                "errors": client_export.get("errors") or [],
            },
        },
        "vehicles": ordered,
        "barracks": (client_export or {}).get("barracks") or [],
        "depot": (client_export or {}).get("depot") or {},
        # Differences only mean something when both sources are loaded.
        "onlyInApi": [v["id"] for v in ordered if both and not v["inClient"]],
        "onlyInClient": [v["id"] for v in ordered if both and not v["inApi"]],
        "accountMismatch": bool(
            both
            and api_account.get("id")
            and client_account.get("databaseID")
            and int(api_account["id"]) != int(client_account["databaseID"])
        ),
    }
    return model
