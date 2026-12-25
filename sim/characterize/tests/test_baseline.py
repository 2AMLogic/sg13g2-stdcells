"""Tool-free matched-baseline controls."""

import json
import tempfile
import unittest
from pathlib import Path

from sim.characterize import baseline, runner
from sim.characterize.request import (
    RequestError,
    build_library_request,
    cells_from_config,
)


class BaselineTests(unittest.TestCase):
    def test_requests_match_except_for_library_and_cells(self):
        ours = cells_from_config(runner.DEFAULT_CONFIG, "/netlists")
        cells = baseline.config_cells(baseline.CONFIG)
        for backend in ("batch", "local"):
            ref = build_library_request(cells, "tt", "/pdk", baseline.NAME, backend=backend)
            req = build_library_request(ours, "tt", "/pdk", backend=backend)
            self.assertNotEqual(ref.pop("library"), req.pop("library"))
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
