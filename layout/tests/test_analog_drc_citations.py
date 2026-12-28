"""The T1 item 3 analog citation covers every configured cell (issue #534).

`evidence["3.analog"]` must name exactly one DRC report per cell of
layout/example_config.json, each pinned to the shipped GDS it checked, clean,
and run on the deck the item 4 and 11 analog reports ran on. Tool-free.
"""
import copy
import json
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_run_lvs import (CONFIG, MANIFEST, ROOT, committed_sha,  # noqa: E402
                          pinned_klt, shipped_deck)
import run_lvs  # noqa: E402


def load(path):
    return json.loads((ROOT / path).read_text())


def citation_gaps(evidence, cells):
    """Why `evidence["3.analog"]` does not cover `cells` ([] = it does)."""
    entries = evidence.get("3.analog")
    if not isinstance(entries, list):
        return ["3.analog is not a list of pinned citations"]
    gaps = []
    covered = []
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("file"):
            gaps.append(f"{entry!r}: not a {{file, content_hash}} citation")
            continue
        path = entry["file"]
        cell = pathlib.PurePosixPath(path).stem
        covered.append(cell)
        if cell not in cells:
            gaps.append(f"{path}: {cell} is not a configured cell")
            continue
        rep = load(path)
        stream = f"layout/gds/{cell}.gds"
        digest = "sha256:" + committed_sha(stream)
        if entry.get("content_hash") != digest:
            gaps.append(f"{path}: pin {entry.get('content_hash')} is not {stream}")
        if rep["provenance"]["input"]["content_hash"] != digest:
            gaps.append(f"{path}: report did not check {stream}")
        if rep["file"] != {"path": stream, "scope": "repo"}:
            gaps.append(f"{path}: report names {rep['file']}")
        if rep["status"] != "clean" or rep["violation_count"] != 0:
            gaps.append(f"{path}: {rep['status']}, {rep['violation_count']} violations")
        if rep["provenance"]["klt_version"] != pinned_klt():
            gaps.append(f"{path}: not the pinned klt build")
        if rep["provenance"]["deck"]["content_hash"] != shipped_deck():
            gaps.append(f"{path}: not the shipped deck")
    for cell in cells:
        if covered.count(cell) != 1:
            gaps.append(f"{cell}: cited {covered.count(cell)} times, expected once")
    return gaps


class AnalogDrcCitations(unittest.TestCase):
    def setUp(self):
        self.cells = run_lvs.cell_names(CONFIG)
        self.evidence = json.loads(MANIFEST.read_text())["evidence"]

    def test_every_configured_cell_is_cited_and_pinned(self):
        self.assertEqual(citation_gaps(self.evidence, self.cells), [])

    def test_drc_lvs_and_erc_citations_share_one_deck(self):
        lvs = list(self.evidence["4.analog"])
        erc = []
        for group in self.evidence["11.analog"]:
            erc.append(group[0]["file"])
            lvs.append(group[1])
        for path in [e["file"] for e in self.evidence["3.analog"]] + lvs + erc:
            self.assertEqual(load(path)["provenance"]["deck"]["content_hash"],
                             shipped_deck(), path)

    def test_a_missing_cell_is_reported(self):
        for i, cell in enumerate(self.cells):
            evidence = copy.deepcopy(self.evidence)
            del evidence["3.analog"][i]
            self.assertIn(f"{cell}: cited 0 times, expected once",
                          citation_gaps(evidence, self.cells))

    def test_a_newly_configured_cell_is_reported(self):
        self.assertTrue(citation_gaps(self.evidence, self.cells + ["sg13g2_new_1"]))

    def test_a_missing_pin_is_reported(self):
        unpinned = copy.deepcopy(self.evidence)
        del unpinned["3.analog"][0]["content_hash"]
        self.assertTrue(citation_gaps(unpinned, self.cells))
        bare = copy.deepcopy(self.evidence)
        bare["3.analog"][0] = bare["3.analog"][0]["file"]
        self.assertTrue(citation_gaps(bare, self.cells))


if __name__ == "__main__":
    unittest.main()
