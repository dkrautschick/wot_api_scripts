import csv
import io
import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from tests import fakes
from tests.helpers import ACCOUNT_ID, TOKEN, FakeTransport, standard_handler
from wot_toolset import export
from wot_toolset.api import WotApi
from wot_toolset.client_export import ClientExportError, find_export, install_mod, load_export, mods_version_dir
from wot_toolset.config import Store
from wot_toolset.garage import fetch_garage
from wot_toolset.model import all_tankmen, build_model


def api_snapshot(home):
    api = WotApi("app-1", "eu", "de", transport=FakeTransport(standard_handler), sleep=lambda s: None)
    token = {"access_token": TOKEN, "account_id": ACCOUNT_ID, "nickname": "Tester",
             "expires_at": int(time.time()) + 86400, "realm": "eu"}
    return fetch_garage(api, Store(Path(home)), token)


def client_document():
    # Through JSON, exactly as the toolset reads it from disk.
    return json.loads(json.dumps(fakes.sample_export()))


def rows_of(data: bytes):
    return list(csv.reader(io.StringIO(data.decode("utf-8-sig")), delimiter=";"))


class ModelTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.api = api_snapshot(self.tmp.name)
        self.client = client_document()
        self.model = build_model(self.api, self.client)
        self.by_id = {v["id"]: v for v in self.model["vehicles"]}

    def test_vehicles_are_matched_by_id(self):
        # API: Tiger, Löwe, unknown 64001.  Client: Tiger, T-34.
        self.assertEqual(sorted(self.by_id), [1, 5377, 52225, 64001])
        tiger = self.by_id[5377]
        self.assertTrue(tiger["inApi"] and tiger["inClient"])
        self.assertEqual(tiger["equipment"]["installed"][0]["name"], "Geschützansetzer")
        self.assertEqual(tiger["crew"][0]["tankman"]["name"], "Otto Bäcker")

    def test_differences_between_sources_are_reported(self):
        self.assertEqual(sorted(self.model["onlyInApi"]), [52225, 64001])
        self.assertEqual(self.model["onlyInClient"], [1])
        self.assertFalse(self.model["accountMismatch"])

    def test_client_statistics_win_and_keep_api_mastery(self):
        stats = self.by_id[5377]["stats"]
        self.assertEqual(stats["source"], "client")
        self.assertEqual((stats["battles"], stats["wins"]), (200, 110))
        self.assertEqual(stats["winRate"], 55.0)
        self.assertEqual(stats["markOfMastery"], 3)      # the fake client dossier has none

    def test_api_only_vehicle_has_computed_statistics(self):
        stats = self.by_id[52225]["stats"]
        self.assertEqual(stats["source"], "api")
        self.assertEqual(stats["winRate"], 55.0)
        self.assertEqual(stats["avgDamage"], 1800.0)
        self.assertNotIn("crew", self.by_id[52225])

    def test_zero_battles_do_not_divide(self):
        self.assertIsNone(self.by_id[64001]["stats"]["winRate"])
        self.assertIsNone(self.by_id[64001]["stats"]["avgDamage"])

    def test_order_is_tier_descending(self):
        tiers = [v["tier"] for v in self.model["vehicles"] if v["tier"]]
        self.assertEqual(tiers, sorted(tiers, reverse=True))

    def test_each_source_works_alone(self):
        only_api = build_model(self.api, None)
        self.assertEqual(len(only_api["vehicles"]), 3)
        self.assertEqual(only_api["onlyInApi"], [])       # nothing to compare against
        self.assertIsNone(only_api["sources"]["client"])
        only_client = build_model(None, self.client)
        self.assertEqual(len(only_client["vehicles"]), 2)
        self.assertEqual(only_client["account"], {"name": "Tester", "id": 500123})
        self.assertEqual(build_model(None, None)["vehicles"], [])

    def test_account_mismatch_is_flagged(self):
        self.client["account"]["databaseID"] = 42
        self.assertTrue(build_model(self.api, self.client)["accountMismatch"])

    def test_all_tankmen_includes_barracks(self):
        names = [(t["tankman"]["name"], t["vehicle"]) for t in all_tankmen(self.model)]
        self.assertIn(("Otto Bäcker", "Tiger I"), names)
        self.assertIn(("Iwan Petrow", "T-34"), names)
        self.assertIn(("Hans Müller", None), names)
        self.assertEqual(len(names), 4)


class CsvTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.model = build_model(api_snapshot(self.tmp.name), client_document())

    def test_vehicle_csv(self):
        rows = rows_of(export.to_csv(export.vehicle_rows(self.model)))
        header = rows[0]
        self.assertEqual(len(rows), 1 + 4)
        self.assertTrue(all(len(r) == len(header) for r in rows))
        tiger = dict(zip(header, [r for r in rows if r[3] == "Tiger I"][0]))
        self.assertEqual(tiger["Nation"], "Deutschland")
        self.assertEqual(tiger["Typ"], "Schwerer Panzer")
        self.assertEqual(tiger["Siegrate %"], "55,00")
        self.assertEqual(tiger["Meisterabzeichen"], "1. Klasse")
        self.assertEqual(tiger["Ausrüstung 2"], "Verbesserte Lüftung")
        self.assertEqual(tiger["Verbrauchsmaterial 3"], "")
        self.assertEqual(tiger["Munition"], "60× Pzgr. 39/43, 20× Pzgr. 40/43")
        self.assertEqual(tiger["Besatzung 1"],
                         "Kommandant/Funker: Otto Bäcker – Sechster Sinn, Waffenbrüder (63 %), Funkpeilung (40 %) [Funker]")
        self.assertEqual(tiger["Besatzung 3"], "Fahrer: unbesetzt")
        self.assertEqual(tiger["Quelle"], "API+Client")
        loewe = dict(zip(header, [r for r in rows if r[3] == "Löwe"][0]))
        self.assertEqual((loewe["Premium"], loewe["Ausrüstung 1"], loewe["Quelle"]), ("ja", "", "API"))

    def test_crew_csv(self):
        rows = rows_of(export.to_csv(export.crew_rows(self.model)))
        header = rows[0]
        self.assertTrue(all(len(r) == len(header) for r in rows))
        by_name = {r[3]: dict(zip(header, r)) for r in rows[1:]}
        self.assertEqual(by_name["Hans Müller"]["Panzer"], "Kaserne")
        self.assertEqual(by_name["Hans Müller"]["Funktion"], "Ladeschütze")
        self.assertEqual(by_name["Iwan Petrow"]["Wirkung der Vorteile %"], "75")
        self.assertEqual(by_name["Iwan Petrow"]["Vorteil 1"], "Kupplungsmeister (12 %)")
        self.assertEqual(by_name["Otto Bäcker"]["Vorteil 3"], "Funkpeilung (40 %) [Funker]")

    def test_cells_cannot_become_formulas(self):
        self.model["vehicles"][0]["name"] = "=HYPERLINK(\"http://x\")"
        rows = rows_of(export.to_csv(export.vehicle_rows(self.model)))
        self.assertEqual(rows[1][3], "'=HYPERLINK(\"http://x\")")

    def test_csv_opens_in_excel(self):
        data = export.to_csv(export.vehicle_rows(self.model))
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))      # byte order mark
        self.assertIn(b"\r\n", data)

    def test_json_export_round_trips(self):
        self.assertEqual(json.loads(export.to_json(self.model).decode("utf-8"))["account"]["name"], "Tester")


class ClientExportFileTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)

    def write(self, name, document, age=0):
        path = self.folder / name
        path.write_text(json.dumps(document), encoding="utf-8")
        if age:
            stamp = time.time() - age
            os.utime(path, (stamp, stamp))
        return path

    def test_explicit_file_and_folder(self):
        path = self.write("garage_export_1.json", fakes.sample_export())
        self.assertEqual(find_export(str(path)), path)
        self.assertEqual(find_export(str(self.folder)), path)
        self.assertIsNone(find_export(str(self.folder / "missing")))

    def test_own_account_beats_newer_export_of_another(self):
        own = self.write("garage_export_500123.json", fakes.sample_export(), age=3600)
        self.write("garage_export_777.json", fakes.sample_export())
        self.assertEqual(find_export(str(self.folder), account_id=500123), own)
        self.assertEqual(find_export(str(self.folder)).name, "garage_export_777.json")

    def test_load_rejects_foreign_and_newer_files(self):
        with self.assertRaises(ClientExportError):
            load_export(self.write("a.json", {"hello": "world"}))
        with self.assertRaises(ClientExportError):
            load_export(self.write("b.json", {"source": "client", "schema": 99, "vehicles": []}))
        broken = self.folder / "c.json"
        broken.write_text("{not json", encoding="utf-8")
        with self.assertRaises(ClientExportError):
            load_export(broken)
        document = load_export(self.write("d.json", fakes.sample_export()))
        self.assertEqual(document["_path"], str(self.folder / "d.json"))

    def test_install_mod_uses_version_folder_from_paths_xml(self):
        game = self.folder / "World_of_Tanks_EU"
        game.mkdir()
        (game / "paths.xml").write_text(
            '<root><Paths><Path cacheSubdirs="true">./res_mods/2.4.2.1</Path>'
            '<Path mask="*.wotmod" mode="recursive" root="res">./mods/2.4.2.1</Path></Paths></root>',
            encoding="utf-8")
        self.assertEqual(mods_version_dir(str(game)), game / "mods" / "2.4.2.1")
        old = game / "mods" / "2.4.2.1" / "wot_toolset.garage_export_0.9.0.wotmod"
        old.parent.mkdir(parents=True)
        old.write_bytes(b"old")
        other = old.parent / "someone.else_1.0.wotmod"
        other.write_bytes(b"keep")
        package = self.folder / "wot_toolset.garage_export_1.0.0.wotmod"
        package.write_bytes(b"new")
        target = install_mod(str(package), str(game))
        self.assertEqual(target.read_bytes(), b"new")
        self.assertFalse(old.exists(), "the previous version of this mod must go")
        self.assertTrue(other.exists(), "other people's mods must stay")

    def test_install_mod_needs_a_game_folder(self):
        with self.assertRaises(ClientExportError):
            mods_version_dir(str(self.folder))


if __name__ == "__main__":
    unittest.main()
