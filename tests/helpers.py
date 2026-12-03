"""Shared test helpers: a scripted stand-in for the Wargaming API."""
from __future__ import annotations

import json
import urllib.parse
from typing import Callable, List, Optional


class FakeTransport:
    """Answers API calls from a handler function and records every request."""

    def __init__(self, handler: Callable[[str, dict], dict]):
        self.handler = handler
        self.requests: List[dict] = []

    def __call__(self, url: str, body: Optional[bytes], timeout: float) -> bytes:
        parts = urllib.parse.urlsplit(url)
        query = body.decode("ascii") if body is not None else parts.query
        params = {k: v[0] for k, v in urllib.parse.parse_qs(query).items()}
        method = parts.path[len("/wot/"):].strip("/")
        self.requests.append({"method": method, "params": params, "post": body is not None, "url": url})
        return json.dumps(self.handler(method, params)).encode("utf-8")

    def calls(self, method: str) -> List[dict]:
        return [r for r in self.requests if r["method"] == method]


def ok(data, **meta) -> dict:
    return {"status": "ok", "meta": meta, "data": data}


def error(message: str, code: int = 400, field: Optional[str] = None) -> dict:
    return {"status": "error", "error": {"message": message, "code": code, "field": field, "value": None}}


ENCYCLOPEDIA = {
    5377: {"tank_id": 5377, "name": "Tiger I", "short_name": "Tiger I", "nation": "germany", "tier": 7,
           "type": "heavyTank", "is_premium": False, "tag": "G04_PzVI_Tiger_I",
           "images": {"contour_icon": "http://example.invalid/tiger.png"},
           "price_credit": 1390000, "price_gold": 0, "engines": [1, 2],
           "default_profile": {"hp": 1500, "weight": 57500, "speed_forward": 40,
                               "armor": {"hull": {"front": 100, "sides": 80, "rear": 80}},
                               "gun": {"name": "8,8 cm Kw.K. 36 L/56", "caliber": 88, "reload_time": 6.7}}},
    1: {"tank_id": 1, "name": "T-34", "short_name": "T-34", "nation": "ussr", "tier": 5,
        "type": "mediumTank", "is_premium": False, "tag": "R04_T-34", "images": {}},
    52225: {"tank_id": 52225, "name": "Löwe", "short_name": "Löwe", "nation": "germany", "tier": 8,
            "type": "heavyTank", "is_premium": True, "tag": "G51_Lowe", "images": {}},
}

GARAGE_STATS = [
    {"tank_id": 5377, "in_garage": True, "mark_of_mastery": 3,
     "max_xp": 1890, "max_frags": 7, "frags": {"1": 12},
     "all": {"battles": 250, "wins": 130, "losses": 115, "damage_dealt": 300000},
     "clan": {"battles": 0, "wins": 0},
     "random": {"battles": 200, "wins": 108, "damage_dealt": 240000, "xp": 130000}},
    {"tank_id": 52225, "in_garage": True, "mark_of_mastery": 4,
     "all": {"battles": 80, "wins": 44},
     "random": {"battles": 80, "wins": 44, "damage_dealt": 144000, "xp": 60000}},
    # a vehicle the encyclopedia does not know
    {"tank_id": 64001, "in_garage": True, "mark_of_mastery": 0,
     "all": {"battles": 0, "wins": 0}, "random": {"battles": 0, "wins": 0, "damage_dealt": 0, "xp": 0}},
]

PRIVATE = {
    "credits": 12345678, "gold": 2500, "bonds": 9100, "free_xp": 345678, "is_premium": True,
    "premium_expires_at": 1800000000, "battle_life_time": 3600000,
    "boosters": {"5031": {"count": 7, "state": "inactive", "expiration_time": None}},
    "rented": {"52225": {"expiration_time": 1800001000, "compensation_credits": 0, "compensation_gold": 0}},
    "personal_missions": {"101": "DONE", "102": "NONE"},
    "grouped_contacts": {"ungrouped": [1, 2, 3]},
}

TANK_ACHIEVEMENTS = [
    {"tank_id": 5377, "achievements": {"warrior": 2, "sniper": 5}, "max_series": {"armorPiercer": 17}, "series": {}},
    {"tank_id": 52225, "achievements": {"warrior": 1}, "max_series": {}, "series": {}},
]

ACCOUNT_ID = 500123
TOKEN = "tok-secret-1"


def stats_answer(entries: list, params: dict) -> list:
    """What tanks/stats returns: only the asked-for vehicles, and never more than 100."""
    if "tank_id" in params:
        wanted = {int(i) for i in params["tank_id"].split(",")}
        entries = [entry for entry in entries if entry["tank_id"] in wanted]
    return entries[:100]


def standard_handler(method: str, params: dict) -> dict:
    """A healthy API for account 500123 with three vehicles in the garage."""
    if params.get("application_id") != "app-1":
        return error("INVALID_APPLICATION_ID", 407)
    if method == "tanks/stats":
        if params.get("access_token") not in (TOKEN, "tok-renewed"):
            return error("INVALID_ACCESS_TOKEN", 407)
        return ok({params["account_id"]: stats_answer(GARAGE_STATS, params)}, count=1)
    if method == "encyclopedia/vehicles":
        ids = [int(i) for i in params["tank_id"].split(",")]
        return ok({str(i): ENCYCLOPEDIA.get(i) for i in ids}, count=len(ids))
    if method == "auth/prolongate":
        if params.get("access_token") != TOKEN:
            return error("INVALID_ACCESS_TOKEN", 407)
        return ok({"access_token": "tok-renewed", "account_id": ACCOUNT_ID, "expires_at": 4102444800})
    if method == "auth/logout":
        return ok(None)
    if method == "account/info":
        record = {"nickname": "Tester", "global_rating": 7890, "created_at": 1400000000, "clan_id": None,
                  "statistics": {"all": {"battles": 12000, "wins": 6300}, "trees_cut": 4711}}
        if "private.garage" in params.get("extra", "") and params.get("access_token") in (TOKEN, "tok-renewed"):
            record["private"] = dict(PRIVATE, garage=[entry["tank_id"] for entry in GARAGE_STATS])
        return ok({params["account_id"]: record})
    if method == "tanks/achievements":
        wanted = {int(i) for i in params["tank_id"].split(",")}
        return ok({params["account_id"]: [a for a in TANK_ACHIEVEMENTS if a["tank_id"] in wanted]})
    if method == "account/achievements":
        return ok({params["account_id"]: {"achievements": {"warrior": 12, "sniper": 30}, "max_series": {"armorPiercer": 41},
                                          "frags": {"sinai": 3}}})
    if method == "encyclopedia/achievements":
        return ok({"warrior": {"name": "warrior", "name_i18n": "Krieger", "section": "battle"},
                   "sniper": {"name": "sniper", "name_i18n": "Scharfschütze", "section": "battle"}})
    return error("METHOD_NOT_FOUND", 404)
