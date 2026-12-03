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
           "images": {"contour_icon": "http://example.invalid/tiger.png"}},
    1: {"tank_id": 1, "name": "T-34", "short_name": "T-34", "nation": "ussr", "tier": 5,
        "type": "mediumTank", "is_premium": False, "tag": "R04_T-34", "images": {}},
    52225: {"tank_id": 52225, "name": "Löwe", "short_name": "Löwe", "nation": "germany", "tier": 8,
            "type": "heavyTank", "is_premium": True, "tag": "G51_Lowe", "images": {}},
}

GARAGE_STATS = [
    {"tank_id": 5377, "in_garage": True, "mark_of_mastery": 3,
     "all": {"battles": 250, "wins": 130},
     "random": {"battles": 200, "wins": 108, "damage_dealt": 240000, "xp": 130000}},
    {"tank_id": 52225, "in_garage": True, "mark_of_mastery": 4,
     "all": {"battles": 80, "wins": 44},
     "random": {"battles": 80, "wins": 44, "damage_dealt": 144000, "xp": 60000}},
    # a vehicle the encyclopedia does not know
    {"tank_id": 64001, "in_garage": True, "mark_of_mastery": 0,
     "all": {"battles": 0, "wins": 0}, "random": {"battles": 0, "wins": 0, "damage_dealt": 0, "xp": 0}},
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
        record = {"nickname": "Tester"}
        if params.get("extra") == "private.garage" and params.get("access_token") in (TOKEN, "tok-renewed"):
            record["private"] = {"garage": [entry["tank_id"] for entry in GARAGE_STATS]}
        return ok({params["account_id"]: record})
    return error("METHOD_NOT_FOUND", 404)
