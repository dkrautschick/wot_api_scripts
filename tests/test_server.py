import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from tests import fakes
from tests.helpers import ACCOUNT_ID, TOKEN, FakeTransport, standard_handler
from wot_toolset.api import WotApi
from wot_toolset.config import Store
from wot_toolset.server import make_server


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class ServerTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.store = Store(self.home / "home")
        self.transport = FakeTransport(standard_handler)

        def api_factory(application_id, realm, language):
            return WotApi(application_id, realm, language, transport=self.transport, sleep=lambda s: None)

        self.store.save_settings({"application_id": "app-1", "client_export_path": str(self.home / "exports")})
        self.server = make_server(self.store, 0, api_factory)
        self.app = self.server.app
        self.base = self.app.base_url
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.opener = urllib.request.build_opener(NoRedirect)

    # -- helpers ----------------------------------------------------------
    def request(self, path, body=None, headers=None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(self.base + path, data=data, headers=headers or {})
        try:
            with self.opener.open(request, timeout=5) as response:
                return response.status, dict(response.headers), response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read()

    def get_json(self, path):
        status, _, body = self.request(path)
        self.assertEqual(status, 200, body)
        return json.loads(body.decode("utf-8"))

    def post(self, path, body=None):
        status, _, data = self.request(path, body or {}, {"X-WoT-Toolset": "1", "Content-Type": "application/json"})
        return status, json.loads(data.decode("utf-8"))

    def login(self):
        self.store.save_token({"access_token": TOKEN, "account_id": ACCOUNT_ID, "nickname": "Tester",
                               "expires_at": int(time.time()) + 10 * 86400, "realm": "eu"})

    def write_client_export(self):
        folder = self.home / "exports"
        folder.mkdir(exist_ok=True)
        (folder / ("garage_export_%d.json" % ACCOUNT_ID)).write_text(json.dumps(fakes.sample_export()), encoding="utf-8")

    # -- pages ------------------------------------------------------------
    def test_page_and_assets_are_served_with_strict_headers(self):
        status, headers, body = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn(b"<title>WoT-Garage</title>", body)
        self.assertEqual(headers["Content-Security-Policy"], "default-src 'self'; frame-ancestors 'none'")
        self.assertEqual(headers["Referrer-Policy"], "no-referrer")
        for asset in ("/static/app.js", "/static/style.css"):
            self.assertEqual(self.request(asset)[0], 200)

    def test_static_cannot_leave_the_web_folder(self):
        for path in ("/static/../server.py", "/static/%2e%2e/config.py", "/static/..%2fserver.py"):
            self.assertEqual(self.request(path)[0], 404, path)

    def test_foreign_host_header_is_refused(self):
        # DNS rebinding: a foreign name that resolves to 127.0.0.1
        status, _, _ = self.request("/api/garage", headers={"Host": "evil.example:%d" % self.app.port})
        self.assertEqual(status, 403)

    def test_post_without_marker_header_is_refused(self):
        status, _, _ = self.request("/api/logout", {}, {"Content-Type": "application/json"})
        self.assertEqual(status, 403)
        status, _, _ = self.request("/api/settings", {"application_id": "stolen"}, {"Content-Type": "text/plain"})
        self.assertEqual(status, 403)
        self.assertEqual(self.store.load_settings()["application_id"], "app-1")

    # -- state and data ---------------------------------------------------
    def test_empty_start(self):
        state = self.get_json("/api/state")
        self.assertFalse(state["auth"]["loggedIn"])
        self.assertFalse(state["clientExport"]["found"])
        self.assertEqual(self.get_json("/api/garage")["vehicles"], [])

    def test_state_never_contains_the_token(self):
        self.login()
        status, _, body = self.request("/api/state")
        self.assertEqual(status, 200)
        self.assertNotIn(TOKEN.encode(), body)
        state = json.loads(body.decode("utf-8"))
        self.assertEqual((state["auth"]["loggedIn"], state["auth"]["nickname"]), (True, "Tester"))

    def test_refresh_needs_login(self):
        status, body = self.post("/api/refresh")
        self.assertEqual(status, 400)
        self.assertEqual(body["code"], "NOT_LOGGED_IN")
        self.assertIn("angemeldet", body["error"])

    def test_refresh_loads_api_and_merges_client_export(self):
        self.login()
        self.write_client_export()
        status, garage = self.post("/api/refresh")
        self.assertEqual(status, 200)
        self.assertEqual(sorted(v["id"] for v in garage["vehicles"]), [1, 5377, 52225, 64001])
        self.assertEqual(garage["sources"]["api"]["vehicles"], 3)
        self.assertEqual(garage["sources"]["client"]["vehicles"], 2)
        # the snapshot survives: a plain GET shows the same garage
        self.assertEqual(len(self.get_json("/api/garage")["vehicles"]), 4)

    def test_token_close_to_expiry_is_renewed_on_refresh(self):
        self.store.save_token({"access_token": TOKEN, "account_id": ACCOUNT_ID, "nickname": "Tester",
                               "expires_at": int(time.time()) + 3600, "realm": "eu"})
        status, _ = self.post("/api/refresh")
        self.assertEqual(status, 200)
        self.assertEqual(self.store.load_token()["access_token"], "tok-renewed")

    def test_rejected_token_is_dropped(self):
        self.store.save_token({"access_token": "stale", "account_id": ACCOUNT_ID, "nickname": "Tester",
                               "expires_at": int(time.time()) + 10 * 86400, "realm": "eu"})
        status, body = self.post("/api/refresh")
        self.assertEqual((status, body["code"]), (400, "INVALID_ACCESS_TOKEN"))
        self.assertIsNone(self.store.load_token())

    def test_client_export_alone_is_enough(self):
        self.write_client_export()
        garage = self.get_json("/api/garage")
        self.assertEqual([v["name"] for v in garage["vehicles"]], ["Tiger I", "T-34"])
        self.assertIsNone(garage["sources"]["api"])

    def test_broken_client_export_is_reported_not_fatal(self):
        folder = self.home / "exports"
        folder.mkdir()
        (folder / "garage_export_1.json").write_text("{broken", encoding="utf-8")
        state = self.get_json("/api/state")
        self.assertFalse(state["clientExport"]["found"])
        self.assertIn("JSON", state["clientExport"]["error"])
        self.assertEqual(self.get_json("/api/garage")["vehicles"], [])

    def test_settings_are_saved_and_validated(self):
        status, state = self.post("/api/settings", {"language": "en", "realm": "na"})
        self.assertEqual(status, 200)
        self.assertEqual((state["settings"]["language"], state["settings"]["realm"]), ("en", "na"))
        status, body = self.post("/api/settings", {"realm": "moon"})
        self.assertEqual(status, 400)
        self.assertIn("Region", body["error"])

    # -- login ------------------------------------------------------------
    def start_login(self):
        status, headers, _ = self.request("/auth/start")
        self.assertEqual(status, 302)
        location = urllib.parse.urlsplit(headers["Location"])
        self.assertEqual(location.netloc, "api.worldoftanks.eu")
        redirect = urllib.parse.parse_qs(location.query)["redirect_uri"][0]
        self.assertTrue(redirect.startswith(self.base + "/auth/callback/"))
        return redirect[len(self.base):]

    def test_login_round_trip(self):
        callback = self.start_login()
        query = urllib.parse.urlencode({"status": "ok", "access_token": TOKEN, "nickname": "Tester",
                                        "account_id": ACCOUNT_ID, "expires_at": int(time.time()) + 86400})
        # Wargaming appends its parameters with "?&"; that must parse too.
        status, headers, _ = self.request(callback + "?&" + query)
        self.assertEqual((status, headers["Location"]), (302, "/"))
        token = self.store.load_token()
        self.assertEqual((token["access_token"], token["account_id"], token["realm"]), (TOKEN, ACCOUNT_ID, "eu"))
        self.assertTrue(self.get_json("/api/state")["auth"]["loggedIn"])

    def test_callback_link_works_only_once_and_only_with_our_nonce(self):
        query = "?" + urllib.parse.urlencode({"status": "ok", "access_token": "planted", "account_id": 1})
        self.request("/auth/callback/guessed" + query)
        self.assertIsNone(self.store.load_token(), "a callback we did not start must not store a token")
        self.assertIn("nicht mehr gültig", self.get_json("/api/state")["auth"]["lastError"])

        callback = self.start_login()
        self.request(callback + query.replace("planted", TOKEN))
        self.request(callback + query)
        self.assertEqual(self.store.load_token()["access_token"], TOKEN, "a used link must not work twice")

    def test_cancelled_login_is_reported(self):
        callback = self.start_login()
        self.request(callback + "?status=error&code=401&message=AUTH_CANCEL")
        self.assertIsNone(self.store.load_token())
        self.assertIn("abgebrochen", self.get_json("/api/state")["auth"]["lastError"])

    def test_login_without_application_id_explains_itself(self):
        self.store.save_settings({"application_id": ""})
        status, headers, _ = self.request("/auth/start")
        self.assertEqual((status, headers["Location"]), (302, "/"))
        self.assertIn("Application ID", self.get_json("/api/state")["auth"]["lastError"])

    def test_manual_token_and_logout(self):
        status, state = self.post("/api/token", {"access_token": TOKEN})
        self.assertEqual(status, 200)
        self.assertTrue(state["auth"]["loggedIn"])
        self.assertEqual(self.store.load_token()["access_token"], "tok-renewed")
        status, body = self.post("/api/token", {"access_token": ""})
        self.assertEqual(status, 400)
        status, state = self.post("/api/logout")
        self.assertFalse(state["auth"]["loggedIn"])
        self.assertIsNone(self.store.load_token())
        self.assertEqual(len(self.transport.calls("auth/logout")), 1)

    # -- tables of the data view ------------------------------------------
    def test_tables_list_and_single_table(self):
        self.login()
        self.write_client_export()
        self.post("/api/refresh")
        tables = self.get_json("/api/datasets")
        ids = [t["id"] for t in tables]
        self.assertIn("panzer", ids)
        self.assertIn("vorteile", ids)
        self.assertTrue(all("rows" not in t and t["rowCount"] > 0 for t in tables))
        panzer = self.get_json("/api/datasets/panzer")
        self.assertEqual(len(panzer["rows"]), 4)
        self.assertEqual(self.request("/api/datasets/gibtsnicht")[0], 404)
        self.assertNotIn(TOKEN.encode(), self.request("/api/datasets/konto")[2])

    def test_table_csv_respects_search_and_column_choice(self):
        self.write_client_export()
        status, headers, body = self.request("/export/daten/panzer.csv?q=tiger&cols=vehicle,tier")
        self.assertEqual(status, 200)
        self.assertIn('filename="panzer.csv"', headers["Content-Disposition"])
        self.assertEqual(body.decode("utf-8-sig").strip().splitlines(), ["Panzer;Stufe", "Tiger I;7"])
        self.assertEqual(self.request("/export/daten/unbekannt.csv")[0], 404)

    def test_all_tables_download_as_workbook_zip_and_json(self):
        import io
        import zipfile
        self.write_client_export()
        status, headers, body = self.request("/export/daten.xlsx")
        self.assertEqual(status, 200)
        self.assertIn("spreadsheetml", headers["Content-Type"])
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            self.assertIn("xl/workbook.xml", archive.namelist())
        with zipfile.ZipFile(io.BytesIO(self.request("/export/daten.zip")[2])) as archive:
            self.assertIn("besatzung.csv", archive.namelist())
        self.assertTrue(json.loads(self.request("/export/daten.json")[2].decode("utf-8")))

    def test_no_tables_without_data(self):
        self.assertEqual(self.get_json("/api/datasets"), [])

    # -- exports ----------------------------------------------------------
    def test_exports_download(self):
        self.write_client_export()
        status, headers, body = self.request("/export/panzer.csv")
        self.assertEqual(status, 200)
        self.assertIn('filename="panzer.csv"', headers["Content-Disposition"])
        self.assertIn("Tiger I", body.decode("utf-8-sig"))
        self.assertIn("Otto Bäcker", self.request("/export/besatzung.csv")[2].decode("utf-8-sig"))
        self.assertEqual(json.loads(self.request("/export/garage.json")[2].decode("utf-8"))["account"]["name"], "Tester")
        self.assertEqual(self.request("/export/passwd")[0], 404)


if __name__ == "__main__":
    unittest.main()
