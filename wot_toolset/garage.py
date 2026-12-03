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


def fetch_garage_stats(api: WotApi, account_id: int, access_token: str) -> list:
    """Statistics of every vehicle that is in the garage right now."""
    data = api.data(
        "tanks/stats",
        {
            "account_id": account_id,
            "access_token": access_token,
            "in_garage": 1,
            "extra": "random",
            "fields": STATS_FIELDS,
        },
    )
    entries = (data or {}).get(str(account_id))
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
    stats = fetch_garage_stats(api, account_id, token["access_token"])
    info = resolve_vehicles(api, store, [entry["tank_id"] for entry in stats])
    snapshot = {
        "schema": SNAPSHOT_SCHEMA,
        "source": "api",
        "realm": api.realm,
        "language": api.language,
        "fetchedAt": int(time.time()),
        "account": {"id": account_id, "nickname": token.get("nickname")},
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
