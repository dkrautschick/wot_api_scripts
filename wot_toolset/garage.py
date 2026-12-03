"""Read the garage through the Wargaming API.

The public API knows which vehicles are in the garage and their statistics.
It does not expose mounted equipment, consumables or the crew -- that part
comes from the client mod (see client_export.py).
"""
from __future__ import annotations

import time
from typing import Iterable, Optional

from .api import ApiError, WotApi, chunks
from .config import Store

SNAPSHOT_SCHEMA = 1
ENCYCLOPEDIA_MAX_AGE = 14 * 24 * 3600

STATS_FIELDS = (
    "tank_id",
    "in_garage",
    "mark_of_mastery",
    "all.battles",
    "all.wins",
    "random.battles",
    "random.wins",
    "random.damage_dealt",
    "random.xp",
)
VEHICLE_FIELDS = (
    "tank_id",
    "name",
    "short_name",
    "nation",
    "tier",
    "type",
    "is_premium",
    "tag",
    "images.small_icon",
    "images.contour_icon",
)


# tanks/stats answers with at most this many vehicles per call.
STATS_PAGE_LIMIT = 100


def fetch_garage_ids(api: WotApi, account_id: int, access_token: str) -> Optional[list]:
    """Ids of all vehicles in the garage, or None if the API does not tell.

    ``account/info`` lists them in the private field ``garage``. That list is
    complete; ``tanks/stats`` on its own stops at 100 vehicles.
    """
    # First with a field filter to keep the answer small; if the filter hides
    # the extra field, ask again for the whole record.
    for fields in ("private.garage", None):
        data = api.data(
            "account/info",
            {
                "account_id": account_id,
                "access_token": access_token,
                "extra": "private.garage",
                "fields": fields,
            },
        )
        entry = (data or {}).get(str(account_id)) or {}
        garage = (entry.get("private") or {}).get("garage")
        if isinstance(garage, list):
            return [int(tank_id) for tank_id in garage]
    return None


def _stats_call(api: WotApi, account_id: int, access_token: str, extra_params: dict) -> Optional[list]:
    params = {
        "account_id": account_id,
        "access_token": access_token,
        "extra": "random",
        "fields": STATS_FIELDS,
    }
    params.update(extra_params)
    return (api.data("tanks/stats", params) or {}).get(str(account_id))


def fetch_stats_for(api: WotApi, account_id: int, access_token: str, tank_ids: Iterable[int]) -> dict:
    """Statistics for the given vehicles, asked for in batches of 100 ids.

    Vehicles that never fought have no statistics and are missing from the result.
    """
    result = {}
    for batch in chunks(tank_ids):
        for entry in _stats_call(api, account_id, access_token, {"tank_id": batch}) or []:
            result[int(entry["tank_id"])] = entry
    return result


def fetch_garage_stats(api: WotApi, account_id: int, access_token: str) -> list:
    """Fallback without the garage list: statistics filtered by ``in_garage``.

    The API cuts this answer off at 100 vehicles.
    """
    entries = _stats_call(api, account_id, access_token, {"in_garage": 1})
    if entries is None:
        # The API answers null for the account when the token does not belong to it.
        raise ApiError("NO_GARAGE_DATA")
    return entries


def resolve_vehicles(api: WotApi, store: Store, tank_ids: Iterable[int]) -> dict:
    """Names, nation, tier and type for ``tank_ids``, cached on disk per language."""
    cache = store.load_encyclopedia(api.realm, api.language)
    entries = cache.get("vehicles") if isinstance(cache.get("vehicles"), dict) else {}
    fetched_at = float(cache.get("fetchedAt") or 0)
    if time.time() - fetched_at > ENCYCLOPEDIA_MAX_AGE:
        # Names and tiers change with balance patches; start over now and then.
        entries, fetched_at = {}, time.time()

    wanted = [int(t) for t in tank_ids]
    missing = [t for t in wanted if str(t) not in entries]
    for batch in chunks(missing):
        data = api.data(
            "encyclopedia/vehicles",
            {"tank_id": batch, "fields": VEHICLE_FIELDS, "language": api.language},
        )
        for tank_id in batch:
            # Vehicles the encyclopedia does not list come back as null; remember
            # that too, so they are not requested again on every refresh.
            entries[str(tank_id)] = (data or {}).get(str(tank_id)) or {}
    if missing:
        store.save_encyclopedia(api.realm, api.language, {"fetchedAt": fetched_at, "vehicles": entries})
    return {t: entries.get(str(t)) or {} for t in wanted}


def _vehicle(stats: dict, info: dict) -> dict:
    random_stats = stats.get("random") or {}
    all_stats = stats.get("all") or {}
    tank_id = int(stats["tank_id"])
    images = info.get("images") or {}
    return {
        "tank_id": tank_id,
        "name": info.get("name") or "Unbekanntes Fahrzeug (%d)" % tank_id,
        "short_name": info.get("short_name") or info.get("name") or str(tank_id),
        "nation": info.get("nation"),
        "tier": info.get("tier"),
        "type": info.get("type"),
        "is_premium": bool(info.get("is_premium")),
        "tag": info.get("tag"),
        "icon": images.get("contour_icon") or images.get("small_icon"),
        "stats": {
            "battles": random_stats.get("battles"),
            "wins": random_stats.get("wins"),
            "damage_dealt": random_stats.get("damage_dealt"),
            "xp": random_stats.get("xp"),
            "battles_all": all_stats.get("battles"),
            "wins_all": all_stats.get("wins"),
            "mark_of_mastery": stats.get("mark_of_mastery"),
        },
    }


def fetch_garage(api: WotApi, store: Store, token: dict) -> dict:
    """Fetch the garage, save it as a snapshot and return it."""
    account_id = int(token["account_id"])
    access_token = token["access_token"]
    garage_ids = fetch_garage_ids(api, account_id, access_token)
    if garage_ids is not None:
        by_id = fetch_stats_for(api, account_id, access_token, garage_ids)
        # Keep every garage vehicle, also those without a single battle.
        stats = [by_id.get(tank_id) or {"tank_id": tank_id} for tank_id in garage_ids]
        truncated = False
    else:
        stats = fetch_garage_stats(api, account_id, access_token)
        truncated = len(stats) >= STATS_PAGE_LIMIT
    info = resolve_vehicles(api, store, [entry["tank_id"] for entry in stats])
    snapshot = {
        "schema": SNAPSHOT_SCHEMA,
        "source": "api",
        "realm": api.realm,
        "language": api.language,
        "fetchedAt": int(time.time()),
        "account": {"id": account_id, "nickname": token.get("nickname")},
        # True when the garage list was unavailable and the answer may be cut off.
        "truncated": truncated,
        "vehicles": [_vehicle(entry, info.get(int(entry["tank_id"])) or {}) for entry in stats],
    }
    store.save_api_snapshot(snapshot)
    return snapshot


def token_from_callback(params: dict, realm: str) -> dict:
    """Turn the parameters Wargaming appends to the redirect address into a token record."""
    if params.get("status") != "ok":
        raise ApiError(str(params.get("message") or "AUTH_ERROR"), code=_int(params.get("code")))
    if not params.get("access_token") or not params.get("account_id"):
        raise ApiError("AUTH_ERROR")
    return {
        "access_token": params["access_token"],
        "account_id": int(params["account_id"]),
        "nickname": params.get("nickname") or "",
        "expires_at": _int(params.get("expires_at")) or 0,
        "realm": realm,
    }


def renew_token(api: WotApi, store: Store, token: dict) -> dict:
    """Extend the stored token by another two weeks."""
    fresh = api.prolongate(token["access_token"])
    token = dict(token)
    token.update(
        {
            "access_token": fresh["access_token"],
            "account_id": int(fresh["account_id"]),
            "expires_at": int(fresh["expires_at"]),
        }
    )
    store.save_token(token)
    return token


def token_from_manual_entry(api: WotApi, access_token: str) -> dict:
    """Build a token record from a token the user pasted by hand.

    Renewing it proves that it is valid and tells us which account it belongs to.
    """
    fresh = api.prolongate(access_token.strip())
    account_id = int(fresh["account_id"])
    nickname = ""
    try:
        info = api.data("account/info", {"account_id": account_id, "fields": "nickname"})
        nickname = ((info or {}).get(str(account_id)) or {}).get("nickname") or ""
    except ApiError:
        pass
    return {
        "access_token": fresh["access_token"],
        "account_id": account_id,
        "nickname": nickname,
        "expires_at": int(fresh["expires_at"]),
        "realm": api.realm,
    }


def _int(value) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
