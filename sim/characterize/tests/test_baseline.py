"""Tool-free matched-baseline controls."""

import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from sim.characterize import baseline, check_library, runner
from sim.characterize.request import (
    RequestError,
    build_library_request,
    cells_from_config,
)


class BaselineTests(unittest.TestCase):
    def test_committed_baseline(self):
        self.assertEqual(check_library.check(baseline.LIB), [])
        cells = {c.name for c in baseline.config_cells(baseline.CONFIG)}
        # The original flow map defines the subset. Future maps may differ.
        netlist = baseline.ROOT / "flow/records/20261203-d0b7a0a/add8_synth.v"
        mapped = set(re.findall(r"sg13g2_\w+", netlist.read_text()))
        self.assertEqual(cells, mapped | {"sg13g2_buf_4", "sg13g2_inv_1"})

    def test_missing_timing_arc_and_wrong_area_fail_freshness(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = Path(tmp) / baseline.LIB.name
            shutil.copyfile(str(baseline.LIB) + ".provenance", str(lib) + ".provenance")
            text = baseline.LIB.read_text()
            for pattern, replacement, expected in (
                (r"^      timing \(\) \{.*?^      \}", "", "timing arcs"),
                (r"^    area : [^;]+;", "    area : 0;", "area"),
            ):
                mutant, n = re.subn(
                    pattern, replacement, text, count=1, flags=re.MULTILINE | re.DOTALL
                )
                self.assertEqual(n, 1)
                lib.write_text(mutant)
                findings = check_library.check(lib)
                self.assertTrue(any(expected in p for p in findings), findings)

    def test_pdk_comparison_interpolates_slew_at_fixed_load(self):
        table = """
          index_1 ("0.05, 0.25");
          index_2 ("0.001, 0.1");
          values ("0.1, 1", "0.3, 2");
        """
        self.assertAlmostEqual(baseline._delay(table, 0.1, 0.001), 0.15)

    def test_wrong_synthesis_input_is_rejected(self):
        prov = json.loads(Path(str(baseline.LIB) + ".provenance").read_text())
        record = runner.RECORDS_DIR / (prov["evidence_record"] + ".md")
        with tempfile.TemporaryDirectory() as tmp:
            wrong = record.read_text().replace(baseline.LIB.name, Path(baseline.VENDOR).name)
            (Path(tmp) / record.name).write_text(wrong)
            problems = check_library.check(baseline.LIB, records_dir=Path(tmp))
            self.assertTrue(any("different Liberty" in p for p in problems), problems)

    def test_requests_match_except_for_library_and_cells(self):
        ours = cells_from_config(runner.DEFAULT_CONFIG, "/netlists")
        cells = baseline.config_cells(baseline.CONFIG)
        for backend in ("batch", "local"):
            ref = build_library_request(cells, "tt", "/pdk", baseline.NAME, backend=backend)
            req = build_library_request(ours, "tt", "/pdk", backend=backend)
            self.assertNotEqual(ref.pop("library"), req.pop("library"))
            self.assertEqual(ref["options"]["settle_ns"], 3.0)
            req.pop("cells")
            for cell in ref.pop("cells"):
                self.assertGreater(cell["area"], 0)
                self.assertEqual(Path(cell["netlist"]), Path("/pdk") / baseline.SPICE)
            self.assertEqual(req, ref)

    def test_bad_function_or_area_rejected_against_pdk(self):
        vendor = """  cell (sg13g2_and2_1) {
    area : 9.072;
    pin (X) {
      direction : "output";
      function : "(A*B)";
    }
    pin (A) {
      direction : "input";
    }
    pin (B) {
      direction : "input";
    }
  }"""
        cell = next(
            c
            for c in json.loads(baseline.CONFIG.read_text())["cells"]
            if c["name"] == "sg13g2_and2_1"
        )
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config.json"
            config.write_text(json.dumps({"cells": [cell]}))
            baseline.config_cells(config, vendor)
            for field, bad, error in (("outputs", {"X": "(A+B)"}, "function"), ("area", 1, "area")):
                config.write_text(json.dumps({"cells": [{**cell, field: bad}]}))
                with self.assertRaisesRegex(RequestError, error):
                    baseline.config_cells(config, vendor)
