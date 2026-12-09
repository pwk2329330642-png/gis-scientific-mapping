"""Offline syntax/configuration tests, never a substitute for native integration tests."""
import ast
import contextlib
import copy
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import contract
import desktop

HERE = Path(__file__).resolve().parent


def example():
    return json.loads((HERE / "job.example.json").read_text(encoding="utf-8"),
                      object_pairs_hook=contract.unique_keys)


def spec(backend):
    # Strings for schema validation, never executable paths or test files on disk.
    j = example()
    names = {"qgis": ("qgis-bin.exe", ".qgz", "3.40.0"),
             "arcmap": ("ArcMap.exe", ".mxd", "10.8.2"),
             "pro": ("ArcGISPro.exe", ".aprx", "3.3.2")}
    exe, suffix, version = names[backend]
    root = "X:\\syntax-check-only\\"
    j.update(backend=backend, desktop_requested=True, software=root + exe, interpreter=root + "python.exe",
             template=root + "base" + suffix, version=version, output=root + "new",
             sha256=dict.fromkeys(j["sha256"], "0" * 64))
    j["layers"]["Study area"] = root + "area.shp"
    if backend == "qgis":
        j["qgis_prefix"] = root + "apps\\qgis"
    else:
        del j["qgis_prefix"]
    if backend == "arcmap":
        j["layout"] = "PAGE_LAYOUT"
    return j


class StaticChecks(unittest.TestCase):
    def test_syntax(self):
        for path in HERE.glob("*.py"):
            ast.parse(path.read_bytes(), str(path))
        # A parser check, NOT execution under ArcMap Python. lib2to3 is optional on Python 3.13+.
        if sys.version_info[:2] < (3, 13):
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                from lib2to3.refactor import RefactoringTool
            parser = RefactoringTool([])
            for name in ("contract.py", "worker.py", "esri_native.py"):
                parser.refactor_string((HERE / name).read_text(encoding="ascii") + "\n", name)

    def test_profiles(self):
        for backend in ("qgis", "arcmap", "pro"):
            contract.validate(spec(backend), check_files=False)
        with self.assertRaisesRegex(ValueError, "request"):
            contract.validate(example(), check_files=False)

    def test_reject_bad_config(self):
        for key, value in [("backend", "auto"), ("version", "10.0"), ("software", "ArcMap.exe"),
                           ("desktop_requested", 1), ("interpreter", r"C:\launcher.bat"),
                           ("template", r"C:\base.aprx"), ("output", r"C:\maps\..\old"),
                           ("output", r"\\server\share\output"), ("sha256", {}),
                           ("layers", {"Study area": r"C:\page.png"}), ("study_layer", "other"),
                           ("layout", "*"), ("editable_text", {"Name": "<dyn field>"}),
                           ("extra_option", "ignore errors")]:
            with self.subTest(key=key):
                j = spec("arcmap")
                j[key] = value
                with self.assertRaises(ValueError):
                    contract.validate(j, check_files=False)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            json.loads('{"backend":"qgis","backend":"pro"}', object_pairs_hook=contract.unique_keys)

    def test_run_requires_both_gates(self):
        with patch.object(desktop.subprocess, "run", side_effect=AssertionError("unexpected launch")):
            with self.assertRaisesRegex(ValueError, "confirm-desktop-export"):
                desktop.main(["run", "not read"])
            with self.assertRaisesRegex(ValueError, "request"):
                desktop.main(["run", str(HERE / "job.example.json"), "--confirm-desktop-export"])

    def test_path_validation_never_launches(self):
        j = spec("pro")
        # Supply only file-system facts; never fabricate a project or a GIS return value.
        with patch("contract.os.name", "nt"), patch("contract.os.path.isfile", return_value=True), \
                patch("contract.os.path.isdir", return_value=True), patch("contract.os.path.lexists", return_value=False), \
                patch("contract.digest", return_value="0" * 64), \
                patch.object(desktop.subprocess, "run", side_effect=AssertionError("unexpected launch")):
            with patch("desktop.open", return_value=io.StringIO(json.dumps(j))), \
                    contextlib.redirect_stdout(io.StringIO()) as output:
                desktop.main(["validate", "in-memory"])
                self.assertIn("NOT tested", output.getvalue())
            wrong = copy.deepcopy(j)
            wrong["sha256"]["template"] = "f" * 64
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                contract.validate(wrong)
            with patch("contract.os.path.lexists", return_value=True), \
                    self.assertRaisesRegex(ValueError, "no overwrite"):
                contract.validate(j)
            with patch("contract.os.path.isfile", side_effect=lambda path: not path.endswith(".prj")), \
                    self.assertRaisesRegex(ValueError, "Incomplete shapefile"):
                contract.validate(j)


if __name__ == "__main__":
    unittest.main(verbosity=2)
