import tempfile
import time
import unittest
from pathlib import Path

from tests.helpers import ACCOUNT_ID, TOKEN, FakeTransport, error, ok, standard_handler, stats_answer
from wot_toolset.api import ApiError, WotApi
from wot_toolset.config import Store
from wot_toolset.garage import fetch_garage, renew_token, token_from_callback, token_from_manual_entry


class GarageTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name))
        self.transport = FakeTransport(standard_handler)
        self.api = WotApi("app-1", "eu", "de", transport=self.transport, sleep=lambda s: None)
        self.token = {"access_token": TOKEN, "account_id": ACCOUNT_ID, "nickname": "Tester",
                      "expires_at": int(time.time()) + 86400, "realm": "eu"}

    def test_fetch_takes_the_garage_list_and_resolves_names(self):
        snapshot = fetch_garage(self.api, self.store, self.token)
        info_call = self.transport.calls("account/info")[0]["params"]
        self.assertIn("private.garage", info_call["extra"])
        self.assertEqual(info_call["account_id"], str(ACCOUNT_ID))
        stats_call = self.transport.calls("tanks/stats")[0]["params"]
        self.assertEqual(sorted(stats_call["tank_id"].split(",")), ["52225", "5377", "64001"])
        self.assertIn("random", stats_call["extra"])
        self.assertFalse(snapshot["truncated"])

        by_id = {v["tank_id"]: v for v in snapshot["vehicles"]}
        self.assertEqual(sorted(by_id), [5377, 52225, 64001])
        tiger = by_id[5377]
        self.assertEqual((tiger["name"], tiger["nation"], tiger["tier"], tiger["type"]),
                         ("Tiger I", "germany", 7, "heavyTank"))
        self.assertEqual(tiger["stats"]["battles"], 200)       # random battles, not all modes
        self.assertEqual(tiger["stats"]["battles_all"], 250)
        self.assertEqual(tiger["stats"]["mark_of_mastery"], 3)
        self.assertTrue(by_id[52225]["is_premium"])
        self.assertEqual(snapshot["account"], {"id": ACCOUNT_ID, "nickname": "Tester"})

    def test_vehicle_missing_from_encyclopedia_gets_placeholder_name(self):
        snapshot = fetch_garage(self.api, self.store, self.token)
        unknown = [v for v in snapshot["vehicles"] if v["tank_id"] == 64001][0]
        self.assertIn("64001", unknown["name"])
        self.assertIsNone(unknown["tier"])

    def test_snapshot_is_saved(self):
        fetch_garage(self.api, self.store, self.token)
        saved = self.store.load_api_snapshot("eu", ACCOUNT_ID)
        self.assertEqual(len(saved["vehicles"]), 3)

    def test_encyclopedia_is_cached_between_fetches(self):
        fetch_garage(self.api, self.store, self.token)
        fetch_garage(self.api, self.store, self.token)
        self.assertEqual(len(self.transport.calls("tanks/stats")), 2)
        self.assertEqual(len(self.transport.calls("encyclopedia/vehicles")), 1)

    def test_encyclopedia_cache_expires(self):
        fetch_garage(self.api, self.store, self.token)
        cache = self.store.load_encyclopedia("eu", "de")
        cache["fetchedAt"] = time.time() - 30 * 24 * 3600
        self.store.save_encyclopedia("eu", "de", cache)
        fetch_garage(self.api, self.store, self.token)
        self.assertEqual(len(self.transport.calls("encyclopedia/vehicles")), 2)

    def big_garage_api(self, count, with_garage_list=True, played=None):
        """An account with ``count`` vehicles; tanks/stats is capped at 100 like the real API."""
        ids = list(range(1, count + 1))
        played = set(ids if played is None else played)
        stats = [{"tank_id": i, "all": {"battles": 5, "wins": 2}, "random": {"battles": 5, "wins": 2}}
                 for i in ids if i in played]

        def handler(method, params):
            if method == "account/info":
                record = {"nickname": "Tester"}
                if with_garage_list and "private.garage" in params.get("extra", ""):
                    record["private"] = {"garage": ids}
                return ok({params["account_id"]: record})
            if method == "tanks/stats":
                return ok({params["account_id"]: stats_answer(stats, params)})
            if method == "encyclopedia/vehicles":
                return ok({i: None for i in params["tank_id"].split(",")})
            return error("SOURCE_NOT_AVAILABLE", 504)      # medals: the fetch must cope without them
        transport = FakeTransport(handler)
        return WotApi("app-1", "eu", "de", transport=transport, sleep=lambda s: None), transport

    def test_garage_with_more_than_100_vehicles_is_complete(self):
        api, transport = self.big_garage_api(230)
        snapshot = fetch_garage(api, self.store, self.token)
        self.assertEqual(sorted(v["tank_id"] for v in snapshot["vehicles"]), list(range(1, 231)))
        self.assertFalse(snapshot["truncated"])
        sizes = [len(c["params"]["tank_id"].split(",")) for c in transport.calls("tanks/stats")]
        self.assertEqual(sizes, [100, 100, 30])
        self.assertTrue(all(v["stats"]["battles"] == 5 for v in snapshot["vehicles"]))

    def test_vehicles_without_battles_stay_in_the_garage(self):
        api, _ = self.big_garage_api(4, played=[1, 3])
        snapshot = fetch_garage(api, self.store, self.token)
        by_id = {v["tank_id"]: v for v in snapshot["vehicles"]}
        self.assertEqual(sorted(by_id), [1, 2, 3, 4])
        self.assertEqual(by_id[1]["stats"]["battles"], 5)
        self.assertIsNone(by_id[2]["stats"]["battles"])

    def test_without_garage_list_the_cut_off_is_flagged(self):
        api, transport = self.big_garage_api(230, with_garage_list=False)
        snapshot = fetch_garage(api, self.store, self.token)
        self.assertEqual(len(snapshot["vehicles"]), 100)
        self.assertTrue(snapshot["truncated"])
        self.assertEqual(transport.calls("tanks/stats")[0]["params"]["in_garage"], "1")

    def test_small_garage_without_garage_list_is_not_flagged(self):
        api, _ = self.big_garage_api(12, with_garage_list=False)
        self.assertFalse(fetch_garage(api, self.store, self.token)["truncated"])

    def test_encyclopedia_requests_stay_within_100_ids(self):
        api, transport = self.big_garage_api(230)
        fetch_garage(api, self.store, self.token)
        sizes = [len(c["params"]["tank_id"].split(",")) for c in transport.calls("encyclopedia/vehicles")]
        self.assertEqual(sizes, [100, 100, 30])

    def test_extra_data_is_part_of_the_snapshot(self):
        snapshot = fetch_garage(self.api, self.store, self.token)
        self.assertEqual(snapshot["errors"], [])
        private = snapshot["accountInfo"]["private"]
        self.assertEqual((private["credits"], private["bonds"]), (12345678, 9100))
        self.assertNotIn("grouped_contacts", private, "the contact list must not be stored")
        self.assertEqual(snapshot["tankStats"]["5377"]["all"]["losses"], 115)
        self.assertEqual(snapshot["tankAchievements"]["5377"]["achievements"]["sniper"], 5)
        self.assertEqual(snapshot["accountAchievements"]["achievements"]["warrior"], 12)
        self.assertEqual(snapshot["achievementNames"]["warrior"]["name"], "Krieger")
        self.assertEqual(snapshot["vehicleInfo"]["5377"]["default_profile"]["hp"], 1500)
        stats_call = self.transport.calls("tanks/stats")[0]["params"]
        self.assertNotIn("fields", stats_call)
        self.assertIn("ranked_battles", stats_call["extra"])

    def test_snapshot_never_contains_the_token(self):
        import json
        self.assertNotIn(TOKEN, json.dumps(fetch_garage(self.api, self.store, self.token)))

    def test_failing_extras_are_noted_and_do_not_stop_the_fetch(self):
        api, _ = self.big_garage_api(5)
        snapshot = fetch_garage(api, self.store, self.token)
        self.assertEqual(len(snapshot["vehicles"]), 5)
        self.assertEqual(len(snapshot["errors"]), 3)
        self.assertTrue(all("SOURCE_NOT_AVAILABLE" in e for e in snapshot["errors"]))
        self.assertEqual(snapshot["tankAchievements"], {})

    def test_old_encyclopedia_cache_without_full_entries_is_refreshed(self):
        self.store.save_encyclopedia("eu", "de", {"fetchedAt": time.time(), "vehicles": {"5377": {"name": "alt"}}})
        snapshot = fetch_garage(self.api, self.store, self.token)
        tiger = [v for v in snapshot["vehicles"] if v["tank_id"] == 5377][0]
        self.assertEqual(tiger["name"], "Tiger I")

    def test_null_garage_means_token_of_another_account(self):
        transport = FakeTransport(lambda m, p: ok({p["account_id"]: None}))
        api = WotApi("app-1", transport=transport, sleep=lambda s: None)
        with self.assertRaises(ApiError) as caught:
            fetch_garage(api, self.store, self.token)
        self.assertEqual(str(caught.exception), "NO_GARAGE_DATA")

    def test_expired_token_surfaces_as_auth_error(self):
        self.token["access_token"] = "stale"
        with self.assertRaises(ApiError) as caught:
            fetch_garage(self.api, self.store, self.token)
        self.assertTrue(caught.exception.is_auth_error)

    def test_token_from_callback(self):
        token = token_from_callback({"status": "ok", "access_token": "abc", "account_id": "500123",
                                     "nickname": "Tester", "expires_at": "1900000000"}, "eu")
        self.assertEqual(token, {"access_token": "abc", "account_id": 500123, "nickname": "Tester",
                                 "expires_at": 1900000000, "realm": "eu"})

    def test_callback_error_and_incomplete_callback_are_rejected(self):
        with self.assertRaises(ApiError) as caught:
            token_from_callback({"status": "error", "code": "401", "message": "AUTH_CANCEL"}, "eu")
        self.assertEqual(str(caught.exception), "AUTH_CANCEL")
        with self.assertRaises(ApiError):
            token_from_callback({"status": "ok", "nickname": "x"}, "eu")

    def test_renew_stores_the_new_token(self):
        renewed = renew_token(self.api, self.store, self.token)
        self.assertEqual(renewed["access_token"], "tok-renewed")
        self.assertEqual(self.store.load_token()["access_token"], "tok-renewed")
        self.assertEqual(self.store.load_token()["nickname"], "Tester")

    def test_manual_token_is_verified_and_named(self):
        token = token_from_manual_entry(self.api, "  %s \n" % TOKEN)
        self.assertEqual((token["account_id"], token["nickname"], token["realm"]), (ACCOUNT_ID, "Tester", "eu"))
        with self.assertRaises(ApiError):
            token_from_manual_entry(self.api, "nonsense")


class StoreTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name))

    def test_settings_defaults_and_validation(self):
        self.assertEqual(self.store.load_settings()["realm"], "eu")
        self.store.save_settings({"application_id": "  abc  ", "language": "en", "unknown": "x"})
        settings = self.store.load_settings()
        self.assertEqual(settings["application_id"], "abc")
        self.assertNotIn("unknown", settings)
        with self.assertRaises(ValueError):
            self.store.save_settings({"realm": "moon"})

    def test_valid_token_checks_realm_and_expiry(self):
        self.store.save_token({"access_token": "t", "account_id": 1, "expires_at": time.time() + 3600, "realm": "eu"})
        self.assertIsNotNone(self.store.valid_token("eu"))
        self.assertIsNone(self.store.valid_token("na"))
        self.store.save_token({"access_token": "t", "account_id": 1, "expires_at": time.time() - 1, "realm": "eu"})
        self.assertIsNone(self.store.valid_token("eu"))
        self.assertIsNotNone(self.store.load_token())
        self.store.clear_token()
        self.assertIsNone(self.store.load_token())

    def test_token_file_is_private(self):
        import os
        import stat
        self.store.save_token({"access_token": "t", "account_id": 1, "expires_at": 1, "realm": "eu"})
        if os.name != "nt":
            mode = stat.S_IMODE(os.stat(self.store.token_path).st_mode)
            self.assertEqual(mode, 0o600)


if __name__ == "__main__":
    unittest.main()
