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

# Battle modes tanks/stats only returns on request.
STATS_EXTRA = ("random", "epic", "ranked_battles", "ranked_10x10", "fallout")
# Private account data that is only returned on request.
ACCOUNT_EXTRA = ("private.garage", "private.boosters", "private.rented", "private.personal_missions")
# tanks/stats answers with at most this many vehicles per call.
STATS_PAGE_LIMIT = 100


def fetch_account(api: WotApi, account_id: int, access_token: str) -> dict:
    """The account record with statistics and, for the token's owner, private data."""
    data = api.data(
        "account/info",
        {"account_id": account_id, "access_token": access_token, "extra": ACCOUNT_EXTRA},
    )
    record = (data or {}).get(str(account_id)) or {}
    private = record.get("private")
    if isinstance(private, dict):
        # The contact list is other people's data and of no use here.
        private.pop("grouped_contacts", None)
    return record


def garage_ids_of(account: dict) -> Optional[list]:
    """Ids of all vehicles in the garage, or None if the API did not tell.

    The list in the private account data is complete; ``tanks/stats`` on its
    own stops at 100 vehicles.
    """
    garage = (account.get("private") or {}).get("garage")
    if isinstance(garage, list):
        return [int(tank_id) for tank_id in garage]
    return None


def _stats_call(api: WotApi, account_id: int, access_token: str, extra_params: dict) -> Optional[list]:
    params = {"account_id": account_id, "access_token": access_token, "extra": STATS_EXTRA}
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


def fetch_tank_achievements(api: WotApi, account_id: int, access_token: str, tank_ids: Iterable[int]) -> dict:
    """Medals and series per vehicle, in batches of 100 ids."""
    result = {}
    for batch in chunks(tank_ids):
        data = api.data(
            "tanks/achievements",
            {"account_id": account_id, "access_token": access_token, "tank_id": batch},
        )
        for entry in (data or {}).get(str(account_id)) or []:
            result[int(entry["tank_id"])] = entry
    return result


def fetch_account_achievements(api: WotApi, account_id: int) -> dict:
    data = api.data("account/achievements", {"account_id": account_id})
    return (data or {}).get(str(account_id)) or {}


def fetch_achievement_names(api: WotApi) -> dict:
    """Technical name of every medal -> its name in the chosen language."""
    data = api.data("encyclopedia/achievements", {"fields": "name,name_i18n,section", "language": api.language})
    names = {}
    for key, entry in (data or {}).items():
        if isinstance(entry, dict):
            names[entry.get("name") or key] = {"name": entry.get("name_i18n") or key, "section": entry.get("section")}
    return names


def resolve_vehicles(api: WotApi, store: Store, tank_ids: Iterable[int]) -> dict:
    """Names, nation, tier and type for ``tank_ids``, cached on disk per language."""
    cache = store.load_encyclopedia(api.realm, api.language)
    entries = cache.get("vehicles") if isinstance(cache.get("vehicles"), dict) else {}
    fetched_at = float(cache.get("fetchedAt") or 0)
    # "full": the cache holds complete entries, not the few fields of version 1.0.
    if not cache.get("full") or time.time() - fetched_at > ENCYCLOPEDIA_MAX_AGE:
        # Names and tiers change with balance patches; start over now and then.
        entries, fetched_at = {}, time.time()

    wanted = [int(t) for t in tank_ids]
    missing = [t for t in wanted if str(t) not in entries]
    for batch in chunks(missing):
        data = api.data("encyclopedia/vehicles", {"tank_id": batch, "language": api.language})
        for tank_id in batch:
            # Vehicles the encyclopedia does not list come back as null; remember
            # that too, so they are not requested again on every refresh.
            entries[str(tank_id)] = (data or {}).get(str(tank_id)) or {}
    if missing:
        store.save_encyclopedia(api.realm, api.language, {"fetchedAt": fetched_at, "full": True, "vehicles": entries})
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


def _optional(errors: list, label: str, call, default):
    """Run a nice-to-have request; a failure is noted and does not stop the fetch."""
    try:
        return call()
    except ApiError as exc:
        if exc.is_auth_error:
            raise
        errors.append("%s: %s" % (label, exc))
        return default


def fetch_garage(api: WotApi, store: Store, token: dict) -> dict:
    """Fetch the garage and everything else the API offers about it.

    The result is saved as a snapshot and returned.
    """
    account_id = int(token["account_id"])
    access_token = token["access_token"]
    errors: list = []

    account = fetch_account(api, account_id, access_token)
    garage_ids = garage_ids_of(account)
    if garage_ids is not None:
        by_id = fetch_stats_for(api, account_id, access_token, garage_ids)
        # Keep every garage vehicle, also those without a single battle.
        stats = [by_id.get(tank_id) or {"tank_id": tank_id} for tank_id in garage_ids]
        truncated = False
    else:
        stats = fetch_garage_stats(api, account_id, access_token)
        truncated = len(stats) >= STATS_PAGE_LIMIT
    tank_ids = [int(entry["tank_id"]) for entry in stats]
    info = resolve_vehicles(api, store, tank_ids)

    snapshot = {
        "schema": SNAPSHOT_SCHEMA,
        "source": "api",
        "realm": api.realm,
        "language": api.language,
        "fetchedAt": int(time.time()),
        "account": {"id": account_id, "nickname": account.get("nickname") or token.get("nickname")},
        # True when the garage list was unavailable and the answer may be cut off.
        "truncated": truncated,
        "vehicles": [_vehicle(entry, info.get(tank_id) or {}) for tank_id, entry in zip(tank_ids, stats)],
        # Everything below feeds the "Daten" view and the exports.
        "accountInfo": account,
        "tankStats": {str(tank_id): entry for tank_id, entry in zip(tank_ids, stats)},
        "vehicleInfo": {str(tank_id): info.get(tank_id) or {} for tank_id in tank_ids},
        "tankAchievements": {
            str(tank_id): entry
            for tank_id, entry in _optional(
                errors, "tanks/achievements",
                lambda: fetch_tank_achievements(api, account_id, access_token, tank_ids), {}).items()
        },
        "accountAchievements": _optional(
            errors, "account/achievements", lambda: fetch_account_achievements(api, account_id), {}),
        "achievementNames": _optional(errors, "encyclopedia/achievements", lambda: fetch_achievement_names(api), {}),
        "errors": errors,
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
