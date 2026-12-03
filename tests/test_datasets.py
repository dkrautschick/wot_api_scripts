import csv
import io
import json
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
import zipfile

from tests.test_model_export import api_snapshot, client_document
from wot_toolset import export, xlsx
from wot_toolset.datasets import build_datasets, flatten, select
from wot_toolset.model import build_model

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def read_sheet(workbook: bytes, number: int):
    """Rows of one sheet as lists of (text, style) per cell, by column letter."""
    with zipfile.ZipFile(io.BytesIO(workbook)) as archive:
        root = ET.fromstring(archive.read("xl/worksheets/sheet%d.xml" % number))
    rows = []
    for row in root.find("m:sheetData", NS):
        cells = {}
        for cell in row:
            letter = "".join(ch for ch in cell.get("r") if ch.isalpha())
            text = cell.find("m:is/m:t", NS)
            value = cell.find("m:v", NS)
            cells[letter] = (text.text if text is not None else value.text, cell.get("s"))
        rows.append(cells)
    return rows


class DatasetsTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.api = api_snapshot(cls.tmp.name)
        cls.client = client_document()
        cls.model = build_model(cls.api, cls.client)
        cls.datasets = build_datasets(cls.model, cls.api, cls.client)
        cls.by_id = {d["id"]: d for d in cls.datasets}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def rows(self, dataset_id, **match):
        return [r for r in self.by_id[dataset_id]["rows"] if all(r.get(k) == v for k, v in match.items())]

    def test_all_tables_are_built(self):
        self.assertEqual(sorted(self.by_id), sorted([
            "panzer", "statistik", "statistik_client", "ausruestung", "munition", "module", "besatzung", "vorteile",
            "depot", "konto", "kontostatistik", "auszeichnungen", "auszeichnungen_panzer", "technik", "reserven",
            "mietfahrzeuge", "auftraege"]))

    def test_every_table_is_consistent(self):
        for dataset in self.datasets:
            keys = [c["key"] for c in dataset["columns"]]
            self.assertEqual(len(keys), len(set(keys)), dataset["id"])
            self.assertTrue(all(c["label"] and c["type"] in ("text", "number", "bool", "date") for c in dataset["columns"]))
            for row in dataset["rows"]:
                extra = set(row) - set(keys) - {"_type"}
                self.assertFalse(extra, "%s has cells without a column: %s" % (dataset["id"], extra))

    def test_vehicle_table_joins_both_sources(self):
        tiger = self.rows("panzer", vehicle="Tiger I")[0]
        self.assertEqual((tiger["nation"], tiger["tier"], tiger["type"]), ("Deutschland", 7, "Schwerer Panzer"))
        self.assertEqual((tiger["equipment2"], tiger["consumable1"]), ("Verbesserte Lüftung", "Kleiner Reparaturkasten"))
        self.assertEqual((tiger["crewSeats"], tiger["crewFilled"], tiger["perks"]), (4, 2, 4))
        self.assertEqual((tiger["fieldModSteps"], tiger["fieldModTotal"]), (3, 8))
        self.assertEqual(tiger["sellCredits"], 695000)
        self.assertTrue(tiger["inApi"] and tiger["inClient"])
        loewe = self.rows("panzer", vehicle="Löwe")[0]
        self.assertIsNone(loewe.get("equipment1"))
        self.assertFalse(loewe["inClient"])

    def test_statistics_are_one_row_per_vehicle_and_mode(self):
        tiger = self.rows("statistik", vehicle="Tiger I")
        self.assertEqual(sorted(r["mode"] for r in tiger), ["Alle Gefechte", "Zufallsgefechte"])   # clan has 0 battles
        everything = [r for r in tiger if r["mode"] == "Alle Gefechte"][0]
        self.assertEqual((everything["battles"], everything["losses"], everything["winRate"]), (250, 115, 52.0))
        self.assertEqual(everything["avgDamage"], 1200.0)
        labels = {c["key"]: c["label"] for c in self.by_id["statistik"]["columns"]}
        self.assertEqual(labels["losses"], "Niederlagen")
        self.assertEqual(self.rows("kontostatistik")[0]["battles"], 12000)

    def test_loadout_table_lists_every_slot_of_every_setup(self):
        tiger = self.rows("ausruestung", vehicle="Tiger I", kind="Ausrüstung")
        self.assertEqual(len(tiger), 6)                    # 2 setups x 3 slots
        active = [r for r in tiger if r["active"]]
        self.assertEqual([r["item"] for r in active], ["Geschützansetzer", "Verbesserte Lüftung", "Entspiegelte Optik"])
        self.assertEqual(active[1]["variant"], "verbessert")
        self.assertEqual(active[0]["slotCategories"], "Feuerkraft")
        spare = [r for r in tiger if not r["active"]]
        self.assertIsNone(spare[2]["item"])                # the empty slot stays as a row
        self.assertEqual(len(self.rows("ausruestung", vehicle="Tiger I", kind="Verbrauchsmaterial")), 3)

    def test_crew_and_perk_tables(self):
        crew = {r["name"]: r for r in self.by_id["besatzung"]["rows"]}
        self.assertEqual((crew["Otto Bäcker"]["place"], crew["Otto Bäcker"]["roles"]), ("Panzer", "Kommandant/Funker"))
        self.assertEqual((crew["Otto Bäcker"]["perks"], crew["Otto Bäcker"]["perksComplete"]), (3, 1))
        self.assertEqual(crew["Hans Müller"]["place"], "Kaserne")
        self.assertEqual(crew["Fritz Lang"]["place"], "Entlassen")
        self.assertEqual(crew["Iwan Petrow"]["efficiency"], 75.0)
        perks = self.rows("vorteile", name="Otto Bäcker")
        self.assertEqual([(p["perk"], p["level"], p["perkRole"]) for p in perks],
                         [("Sechster Sinn", 100, "Kommandant"), ("Waffenbrüder", 63, "Kommandant"),
                          ("Funkpeilung", 40, "Funker")])
        self.assertTrue(perks[0]["free"])

    def test_depot_table_covers_all_kinds(self):
        kinds = {r["kind"] for r in self.by_id["depot"]["rows"]}
        self.assertEqual(kinds, {"Ausrüstung", "Verbrauchsmaterial", "Munition", "Besatzungsbuch",
                                 "Persönliche Reserve", "Blaupausen-Fragment"})
        self.assertEqual(self.rows("depot", item="Universell")[0]["count"], 42)
        self.assertEqual(self.rows("depot", item="Deutschland")[0]["count"], 12)
        self.assertEqual(self.rows("depot", kind="Munition", item="Unbekannt (777)")[0]["count"], 5)

    def test_account_table_has_both_sources_and_typed_dates(self):
        api_credits = self.rows("konto", source="API", item="Kreditpunkte")[0]
        self.assertEqual(api_credits["value"], 12345678)
        self.assertEqual(self.rows("konto", source="Client", item="Anleihen")[0]["value"], 9100)
        premium = self.rows("konto", source="API", item="Premium läuft bis")[0]
        self.assertEqual(premium["_type"], "date")
        self.assertFalse([r for r in self.by_id["konto"]["rows"] if "grouped_contacts" in r["key"]])

    def test_achievements_use_names_of_the_chosen_language(self):
        account = {r["tag"]: r for r in self.by_id["auszeichnungen"]["rows"]}
        self.assertEqual((account["warrior"]["achievement"], account["warrior"]["count"]), ("Krieger", 12))
        self.assertEqual(account["armorPiercer"]["group"], "Längste Serie")
        self.assertEqual(account["armorPiercer"]["achievement"], "armorPiercer")     # no translation known
        tiger = self.rows("auszeichnungen_panzer", vehicle="Tiger I", tag="sniper")[0]
        self.assertEqual((tiger["achievement"], tiger["count"]), ("Scharfschütze", 5))

    def test_technical_data_is_flattened(self):
        tiger = self.rows("technik", vehicle="Tiger I")[0]
        self.assertEqual((tiger["hp"], tiger["armor.hull.front"], tiger["gun.reload_time"]), (1500, 100, 6.7))
        self.assertEqual(tiger["priceCredit"], 1390000)
        types = {c["key"]: c["type"] for c in self.by_id["technik"]["columns"]}
        self.assertEqual((types["hp"], types["gun.name"]), ("number", "text"))

    def test_private_tables(self):
        self.assertEqual(self.rows("reserven")[0], {"id": "5031", "count": 7, "state": "inactive", "expiration_time": None})
        rented = self.rows("mietfahrzeuge")[0]
        self.assertEqual((rented["vehicle"], rented["expiration_time"]), ("Löwe", 1800001000))
        types = {c["key"]: c["type"] for c in self.by_id["mietfahrzeuge"]["columns"]}
        self.assertEqual(types["expiration_time"], "date")
        self.assertEqual(len(self.rows("auftraege")), 2)

    def test_tables_without_data_are_left_out(self):
        only_api = build_datasets(build_model(self.api, None), self.api, None)
        ids = {d["id"] for d in only_api}
        self.assertIn("statistik", ids)
        self.assertFalse(ids & {"ausruestung", "besatzung", "vorteile", "depot", "munition", "module"})
        self.assertEqual(build_datasets(build_model(None, None)), [])
        only_client = {d["id"] for d in build_datasets(build_model(None, self.client), None, self.client)}
        self.assertFalse(only_client & {"statistik", "technik", "auszeichnungen"})
        self.assertIn("besatzung", only_client)

    def test_flatten(self):
        self.assertEqual(flatten({"a": 1, "b": {"c": 2, "d": {"e": "x"}}, "list": [1, 2], "records": [{"n": 1}]}),
                         {"a": 1, "b.c": 2, "b.d.e": "x", "list": "1, 2"})

    def test_select_filters_rows_and_columns(self):
        picked = select(self.by_id["panzer"], "löwe", ["tier", "vehicle"])
        self.assertEqual([c["key"] for c in picked["columns"]], ["tier", "vehicle"])
        self.assertEqual([r["vehicle"] for r in picked["rows"]], ["Löwe"])
        self.assertEqual(len(select(self.by_id["panzer"])["rows"]), len(self.by_id["panzer"]["rows"]))
        self.assertEqual(select(self.by_id["panzer"], "gibt es nicht")["rows"], [])

    # -- exports ------------------------------------------------------------
    def test_csv_of_a_table(self):
        data = export.dataset_csv(select(self.by_id["panzer"], "tiger", ["vehicle", "premium", "winRate", "battles"]))
        rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig")), delimiter=";"))
        self.assertEqual(rows, [["Panzer", "Premium", "Siegrate %", "Gefechte"], ["Tiger I", "nein", "55", "200"]])

    def test_csv_formats_dates_and_decimals(self):
        self.assertEqual(export.format_cell(6.7, "number"), "6,7")
        self.assertEqual(export.format_cell(1200.0, "number"), "1200")
        self.assertEqual(export.format_cell(True, "bool"), "ja")
        self.assertEqual(export.format_cell(None, "date"), "")
        self.assertEqual(export.format_cell(1800000000, "date"),
                         time.strftime("%Y-%m-%d %H:%M", time.localtime(1800000000)))

    def test_zip_holds_one_csv_per_table(self):
        with zipfile.ZipFile(io.BytesIO(export.datasets_zip(self.datasets))) as archive:
            self.assertEqual(sorted(archive.namelist()), sorted("%s.csv" % d["id"] for d in self.datasets))
            self.assertIn("Otto Bäcker", archive.read("besatzung.csv").decode("utf-8-sig"))

    def test_json_export_has_no_internal_keys(self):
        tables = json.loads(export.datasets_json(self.datasets).decode("utf-8"))
        konto = [t for t in tables if t["id"] == "konto"][0]
        self.assertNotIn("_type", konto["rows"][0])
        self.assertEqual(len(tables), len(self.datasets))

    def test_workbook_structure(self):
        workbook = export.datasets_xlsx(self.datasets)
        with zipfile.ZipFile(io.BytesIO(workbook)) as archive:
            names = archive.namelist()
            for part in ("[Content_Types].xml", "_rels/.rels", "xl/workbook.xml", "xl/styles.xml",
                         "xl/_rels/workbook.xml.rels"):
                self.assertIn(part, names)
                ET.fromstring(archive.read(part))               # every part is well-formed XML
            book = ET.fromstring(archive.read("xl/workbook.xml"))
            sheets = [s.get("name") for s in book.find("m:sheets", NS)]
            self.assertEqual(len(sheets), len(self.datasets) + 1)
            self.assertEqual(sheets[0], "Übersicht")
            self.assertTrue(all(len(n) <= 31 for n in sheets) and len(set(sheets)) == len(sheets))
            self.assertEqual(len([n for n in names if n.startswith("xl/worksheets/")]), len(sheets))

    def test_workbook_cells_are_typed(self):
        workbook = export.datasets_xlsx(self.datasets)
        overview = read_sheet(workbook, 1)
        self.assertEqual(overview[0]["A"], ("Tabelle", "1"))                       # bold header
        self.assertEqual(overview[1]["A"][0], "Panzer")
        number = 2 + [d["id"] for d in self.datasets].index("panzer")
        panzer = read_sheet(workbook, number)
        header = {letter: cell[0] for letter, cell in panzer[0].items()}
        tiger = [r for r in panzer[1:] if r.get("B", ("",))[0] == "Tiger I"][0]
        by_label = {header[letter]: cell for letter, cell in tiger.items()}
        self.assertEqual(by_label["Stufe"][0], "7")                              # a number, not text
        self.assertEqual(by_label["Premium"][0], "nein")
        self.assertEqual(by_label["Ausrüstung 2"][0], "Verbesserte Lüftung")
        # dates are Excel day counts with the date style
        number = 2 + [d["id"] for d in self.datasets].index("mietfahrzeuge")
        rented = read_sheet(workbook, number)
        date_cells = [cell for cell in rented[1].values() if cell[1] == "2"]
        self.assertEqual(len(date_cells), 1)
        self.assertAlmostEqual(float(date_cells[0][0]), xlsx.excel_date(1800001000), places=4)

    def test_workbook_survives_awkward_text(self):
        workbook = xlsx.write_workbook([
            ("A/B: [x]?*", [("Spalte <1>", "text")], [[("=1+1 & <tag> \x07 \"q\"", "text")], [(None, "text")]]),
            ("a/b: [x]?*", [("n", "number")], [[(1.5, "number")]]),
        ])
        with zipfile.ZipFile(io.BytesIO(workbook)) as archive:
            book = ET.fromstring(archive.read("xl/workbook.xml"))
            names = [s.get("name") for s in book.find("m:sheets", NS)]
        self.assertEqual(len({n.lower() for n in names}), 2)
        self.assertFalse(any(ch in n for n in names for ch in "[]:*?/\\"))
        self.assertEqual(read_sheet(workbook, 1)[1]["A"][0], "=1+1 & <tag>  \"q\"")    # text, control char removed

    def test_sheet_helpers(self):
        self.assertEqual([xlsx.column_letter(i) for i in (0, 25, 26, 27, 701, 702)], ["A", "Z", "AA", "AB", "ZZ", "AAA"])
        long_names = xlsx.sheet_names(["Ausrüstung, Verbrauchsmaterial und Direktiven"] * 3)
        self.assertEqual(len(set(long_names)), 3)
        self.assertTrue(all(len(n) <= 31 for n in long_names))


if __name__ == "__main__":
    unittest.main()
