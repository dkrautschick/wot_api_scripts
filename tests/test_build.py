import importlib.util
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("mod_build", str(ROOT / "mod" / "build.py"))
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


class BuildTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.pyc = self.folder / "mod_garage_export.pyc"
        self.pyc.write_bytes(b"\x03\xf3\r\n" + b"compiled" * 100)

    def build(self):
        out = self.folder / "dist" / build.package_name("1.0.0")
        build.build_package(str(self.pyc), str(out), "1.0.0")
        return out

    def test_version_comes_from_the_mod_source(self):
        self.assertRegex(build.read_version(), r"^\d+\.\d+\.\d+$")
        self.assertEqual(build.package_name("1.0.0"), "wot_toolset.garage_export_1.0.0.wotmod")

    def test_package_layout(self):
        with zipfile.ZipFile(str(self.build())) as archive:
            names = archive.namelist()
            self.assertEqual(names, [
                "res/", "res/scripts/", "res/scripts/client/", "res/scripts/client/gui/",
                "res/scripts/client/gui/mods/", "res/scripts/client/gui/mods/mod_garage_export.pyc", "meta.xml"])
            self.assertEqual(archive.read("res/scripts/client/gui/mods/mod_garage_export.pyc"), self.pyc.read_bytes())
            meta = archive.read("meta.xml").decode("utf-8")
            self.assertIn("<id>wot_toolset.garage_export</id>", meta)
            self.assertIn("<version>1.0.0</version>", meta)

    def test_package_is_not_compressed(self):
        # The client cannot read compressed .wotmod packages.
        with zipfile.ZipFile(str(self.build())) as archive:
            for info in archive.infolist():
                self.assertEqual(info.compress_type, zipfile.ZIP_STORED, info.filename)
                self.assertEqual(info.compress_size, info.file_size)

    def test_build_is_reproducible(self):
        first = self.build().read_bytes()
        second = self.build().read_bytes()
        self.assertEqual(first, second)

    def test_module_name_matches_what_the_client_loader_accepts(self):
        # gui/mods/__init__.py loads files that start with "mod_" and end with ".pyc"
        name = build.PYC_ARCNAME.rsplit("/", 1)[1]
        self.assertTrue(name.startswith("mod_") and name.endswith(".pyc"))
        self.assertEqual(name, name.lower())
        self.assertTrue(build.PYC_ARCNAME.startswith("res/scripts/client/gui/mods/"))


if __name__ == "__main__":
    unittest.main()
