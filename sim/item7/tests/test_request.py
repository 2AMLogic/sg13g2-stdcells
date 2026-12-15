"""Tool-free tests for the T1 item-7 analog ``klt pex`` bench.

Run from the repo root:  python3 -m unittest sim.item7.tests.test_request
-- or ``python3 -m pytest sim/item7/tests``, the ``./check-ci.sh tests`` entry
point, which collects the same ``unittest.TestCase`` classes.

Stdlib only (CI's constraint): no klt, no simulator, no PDK. The committed
record ``sim/item7/records/20261214-054847-d1adf7e`` and the item-5 record it
consumed are read as fixtures -- the builders must re-derive, argument for
argument, the per-cell ``klt pex`` command that record documents, so the tests
pin that derivation against the real tree rather than a mock.
"""

import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sim.characterize.request import CellSpec, cells_from_config
from sim.harness.klt import BATCH_CAPACITY_WAIT_S
from sim.item7 import runner
from sim.item7.request import (
    DECK,
    KINDS,
    PDK,
    TIMEOUT_S,
    PexJob,
    RequestError,
    build_command,
    citations,
    includes_cell_netlist,
    job_for,
    pins_for,
    summarize,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG = REPO_ROOT / "layout" / "example_config.json"
NETLISTS = REPO_ROOT / "layout" / "lvs" / "netlists"
GDS_DIR = REPO_ROOT / "layout" / "gds"
ITEM5_RECORD = "20261214-054632-512b1b4"
ITEM5_DIR = REPO_ROOT / "sim" / "item5" / "records" / ITEM5_RECORD
ITEM7_DIR = REPO_ROOT / "sim" / "item7" / "records"
RECORD = "20261214-054847-d1adf7e"
RECORD_DIR = ITEM7_DIR / RECORD
RECORD_MD = ITEM7_DIR / f"{RECORD}.md"
MANIFEST = REPO_ROOT / "manifests" / "sg13g2-stdcells.json"
PDK_ROOT = "/home/ubuntu/share/pdk"

INV1 = CellSpec("sg13g2_inv_1", inputs=("A",), outputs={"Y": "!A"}, netlist="x")
CELLS = [c.name for c in cells_from_config(CONFIG, NETLISTS)]

#: The committed record's per-cell table: pass / fail / error, schematic-side
#: limit failures, failing-row delta range -- the numbers the record states.
GRADES = {
    "sg13g2_inv_1": (127, 25, 0, 0, 2.08, 6.08),
    "sg13g2_inv_2": (111, 41, 0, 0, 2.04, 7.55),
    "sg13g2_inv_4": (90, 62, 0, 0, 2.03, 13.66),
    "sg13g2_nand2_1": (275, 29, 0, 0, -5.33, -2.00),
}


def documented_command(cell, pins):
    """The per-cell ``klt pex`` command exactly as the committed record spells it."""
    block = re.search(r"```\n(klt pex .*?)```", RECORD_MD.read_text(), re.S).group(1)
    argv = shlex.split(block.replace("\\\n", " "))
    return [a.replace("<cell>", cell).replace("<A[,B],Y,VDD,VSS>", pins) for a in argv]


def committed_report(cell):
    return json.loads((RECORD_DIR / f"{cell}.pex.report.json").read_text())


def fake_envelope(status, failed):
    """The smallest ``klt pex`` envelope the summary reads."""
    delta = [{"measurement": f"m{i}", "delta_pct": 2.0 + 0.1 * i, "status": "fail"}
             for i in range(failed)]
    return {
        "schema_version": 2, "status": status, "passed": 152 - failed, "failed": failed,
        "errored": 0, "schematic_failed": 0, "delta": delta,
        "body_bias": {"status": "biased"},
        "model_mismatch": None,
        "provenance": {"klt_version": "0.0.test", "input": {"content_hash": "sha256:fake"}},
    }


def fake_klt(status="fail", failed=25):
    """A ``run_klt_pex`` stand-in that writes its envelope and exits like klt
    (non-zero on a graded failure) -- paths are repo-relative, as klt sees them."""
    def run(cmd):
        out = (runner.REPO_ROOT / cmd[cmd.index("--envelope-out") + 1]).resolve()
        out.write_text(json.dumps(fake_envelope(status, failed)))
        (out.parent / Path(cmd[cmd.index("-o") + 1]).name).write_text("* extracted\n")
        return subprocess.CompletedProcess(cmd, 3 if status == "fail" else 0, "", "")
    return run


# ------------------------------------------------------------------ pins

class Pins(unittest.TestCase):

    def test_inputs_in_config_order_then_sorted_outputs_then_supplies(self):
        self.assertEqual(pins_for(INV1), "A,Y,VDD,VSS")
        unsorted = CellSpec("c", inputs=("B", "A"), outputs={"Z": "0", "Y": "0"}, netlist="x")
        self.assertEqual(pins_for(unsorted), "B,A,Y,Z,VDD,VSS")

    def test_supply_names_come_from_the_process_config(self):
        cell = CellSpec("c", inputs=("A",), outputs={"Y": "!A"}, netlist="x", vdd="VCC", gnd="GND")
        self.assertEqual(pins_for(cell), "A,Y,VCC,GND")

    def test_committed_config_cells(self):
        got = {c.name: pins_for(c) for c in cells_from_config(CONFIG, NETLISTS)}
        self.assertEqual(got, {
            "sg13g2_inv_1": "A,Y,VDD,VSS", "sg13g2_inv_2": "A,Y,VDD,VSS",
            "sg13g2_inv_4": "A,Y,VDD,VSS", "sg13g2_nand2_1": "A,B,Y,VDD,VSS"})


# --------------------------------------------------------------- pairing

class Pairing(unittest.TestCase):

    def test_job_pairs_gds_with_same_named_item5_requests(self):
        job = job_for(INV1, GDS_DIR, ITEM5_DIR, RECORD_DIR)
        self.assertIsInstance(job, PexJob)
        self.assertEqual(job.cell, "sg13g2_inv_1")
        self.assertEqual(job.layout, GDS_DIR / "sg13g2_inv_1.gds")
        self.assertEqual(job.requests, (ITEM5_DIR / "sg13g2_inv_1.timing.request.json",
                                        ITEM5_DIR / "sg13g2_inv_1.function.request.json"))
        self.assertEqual(job.pins, "A,Y,VDD,VSS")
        self.assertEqual(job.extracted, RECORD_DIR / "sg13g2_inv_1.extracted.spice")
        self.assertEqual(job.report, RECORD_DIR / "sg13g2_inv_1.pex.report.json")
        self.assertEqual(job.inputs, (job.layout, *job.requests))

    def test_every_committed_job_input_exists(self):
        for cell in CELLS:
            job = job_for(cells_from_config(CONFIG, NETLISTS)[CELLS.index(cell)],
                          GDS_DIR, ITEM5_DIR, RECORD_DIR)
            for p in job.inputs:
                self.assertTrue(p.is_file(), p)

    def test_testbench_includes_its_cell_netlist(self):
        spice = (ITEM5_DIR / "sg13g2_inv_1.timing.spice").read_text()
        self.assertTrue(includes_cell_netlist(spice, "sg13g2_inv_1"))
        self.assertFalse(includes_cell_netlist(spice, "sg13g2_inv_2"))
        self.assertFalse(includes_cell_netlist("* no include here\n.tran 1n\n", "sg13g2_inv_1"))

    def test_item5_request_of_another_cell_is_refused_before_klt_runs(self):
        # inv_1's testbenches copied under inv_2's name: the request names a
        # netlist whose .include is still inv_1's, so it is not inv_2's bench
        with tempfile.TemporaryDirectory() as tmp:
            item5 = Path(tmp) / "item5" / "crossed"
            item5.mkdir(parents=True)
            (item5.parent / "crossed.md").write_text("x")
            for cell in CELLS:
                for kind in KINDS:
                    src = "sg13g2_inv_1" if cell == "sg13g2_inv_2" else cell
                    for ext in ("request.json", "spice"):
                        shutil.copy(ITEM5_DIR / f"{src}.{kind}.{ext}",
                                    item5 / f"{cell}.{kind}.{ext}")
            with mock.patch.object(runner, "run_klt_pex") as klt:
                with self.assertRaises(runner.Item7Failed) as cm:
                    runner.run_all(PDK_ROOT, "crossed", item5_records=Path(tmp) / "item5",
                                   records_dir=Path(tmp) / "records")
            klt.assert_not_called()
            self.assertIn("sg13g2_inv_2", str(cm.exception))
            self.assertFalse((Path(tmp) / "records").exists())


# ---------------------------------------------------------------- command

class Command(unittest.TestCase):

    def test_matches_the_committed_record_argument_for_argument(self):
        for cell in cells_from_config(CONFIG, NETLISTS):
            job = job_for(cell, GDS_DIR, ITEM5_DIR, RECORD_DIR)
            self.assertEqual(build_command(job, REPO_ROOT, PDK_ROOT),
                             documented_command(cell.name, job.pins), cell.name)

    def test_paths_are_repo_relative_and_outputs_land_in_the_record(self):
        job = job_for(INV1, GDS_DIR, ITEM5_DIR, RECORD_DIR)
        cmd = build_command(job, REPO_ROOT, PDK_ROOT)
        for flag in ("-o", "--envelope-out"):
            self.assertFalse(os.path.isabs(cmd[cmd.index(flag) + 1]))
        self.assertEqual(cmd[cmd.index("--envelope-out") + 1],
                         f"sim/item7/records/{RECORD}/sg13g2_inv_1.pex.report.json")
        self.assertEqual(cmd[cmd.index("-o") + 1],
                         f"sim/item7/records/{RECORD}/sg13g2_inv_1.extracted.spice")
        self.assertEqual(cmd[2], "layout/gds/sg13g2_inv_1.gds")
        self.assertEqual((cmd[cmd.index("--deck") + 1], cmd[cmd.index("--pdk") + 1],
                          cmd[cmd.index("--timeout-s") + 1]), (DECK, PDK, str(TIMEOUT_S)))

    def test_batch_waits_for_capacity_and_local_does_not(self):
        job = job_for(INV1, GDS_DIR, ITEM5_DIR, RECORD_DIR)
        local = build_command(job, REPO_ROOT, PDK_ROOT)
        batch = build_command(job, REPO_ROOT, PDK_ROOT, backend="batch")
        self.assertNotIn("--wait-for-capacity", local)
        want = local[2:]
        want[want.index("--backend") + 1] = "batch"
        self.assertEqual(batch, ["klt", "pex", "--wait-for-capacity",
                                 str(BATCH_CAPACITY_WAIT_S), *want])

    def test_unknown_backend_is_refused(self):
        job = job_for(INV1, GDS_DIR, ITEM5_DIR, RECORD_DIR)
        with self.assertRaises(RequestError):
            build_command(job, REPO_ROOT, PDK_ROOT, backend="grid")


# ------------------------------------------------------- record collision

class RecordCollision(unittest.TestCase):

    def test_claim_creates_a_fresh_record_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(runner.claim_record_id(Path(tmp), "r"), Path(tmp) / "r")
            self.assertTrue((Path(tmp) / "r").is_dir())

    def test_claim_refuses_an_existing_record_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "r").mkdir()
            (Path(tmp) / "r" / "keep").write_text("bytes")
            with self.assertRaises(runner.RecordExistsError):
                runner.claim_record_id(Path(tmp), "r")
            self.assertEqual((Path(tmp) / "r" / "keep").read_text(), "bytes")

    def test_claim_refuses_an_existing_record_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "r.md").write_text("summary")
            with self.assertRaises(runner.RecordExistsError):
                runner.claim_record_id(Path(tmp), "r")
            self.assertFalse((Path(tmp) / "r").exists())
            self.assertEqual((Path(tmp) / "r.md").read_text(), "summary")

    def test_run_all_never_overwrites_an_existing_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            records = Path(tmp) / "records"
            (records / "r").mkdir(parents=True)
            (records / "r" / "old.pex.report.json").write_text("old")
            (records / "r.md").write_text("old summary")
            with mock.patch.object(runner, "allocate_record_id", return_value="r"), \
                    mock.patch.object(runner, "run_klt_pex") as klt:
                with self.assertRaises(runner.RecordExistsError):
                    runner.run_all(PDK_ROOT, ITEM5_RECORD, records_dir=records)
            klt.assert_not_called()
            self.assertEqual((records / "r" / "old.pex.report.json").read_text(), "old")
            self.assertEqual((records / "r.md").read_text(), "old summary")


# ------------------------------------------------------- graded outcomes

class GradedOutcome(unittest.TestCase):

    def test_graded_failure_is_recorded_not_raised(self):
        with tempfile.TemporaryDirectory() as tmp:
            records = Path(tmp) / "records"
            with mock.patch.object(runner, "run_klt_pex", side_effect=fake_klt("fail", 25)) as klt:
                md = runner.run_all(PDK_ROOT, ITEM5_RECORD, records_dir=records)
            self.assertEqual(md.parent, records)
            self.assertEqual(klt.call_count, len(CELLS))
            # the runner issues the documented command; only the record outputs
            # differ, landing in this run's fresh record instead of the old one
            cmd = klt.call_args_list[0].args[0]
            doc = documented_command("sg13g2_inv_1", "A,Y,VDD,VSS")
            self.assertEqual(cmd[:cmd.index("-o")], doc[:doc.index("-o")])
            out = cmd[cmd.index("-o"):]
            self.assertEqual([f for f in out if f.startswith("-")], ["-o", "--envelope-out"])
            self.assertEqual([Path(p).name for p in out if not p.startswith("-")],
                             ["sg13g2_inv_1.extracted.spice", "sg13g2_inv_1.pex.report.json"])
            self.assertEqual({Path(p).parent.name for p in out if not p.startswith("-")},
                             {md.stem})
            text = md.read_text()
            self.assertIn("check_failed", text)
            self.assertIn(ITEM5_RECORD, text)
            self.assertIn("+2.00 .. +4.40 %", text)
            for cell in CELLS:
                report = records / md.stem / f"{cell}.pex.report.json"
                self.assertEqual(json.loads(report.read_text())["status"], "fail")
                self.assertTrue((records / md.stem / f"{cell}.extracted.spice").is_file())
                self.assertIn(f"{cell}.pex.report.json", text)
            self.assertIn('"content_hash": "sha256:fake"', text)

    def test_all_cells_passing_is_recorded_as_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            records = Path(tmp) / "records"
            with mock.patch.object(runner, "run_klt_pex", side_effect=fake_klt("pass", 0)):
                md = runner.run_all(PDK_ROOT, ITEM5_RECORD, records_dir=records)
            text = md.read_text()
            self.assertNotIn("check_failed", text)
            self.assertIn("pass on every cell", text)

    def test_klt_exit_without_an_envelope_raises_and_writes_no_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            records = Path(tmp) / "records"

            def run(cmd):
                return subprocess.CompletedProcess(cmd, 1, "", "klt: deck not found")

            with mock.patch.object(runner, "run_klt_pex", side_effect=run):
                with self.assertRaises(runner.Item7Failed) as cm:
                    runner.run_all(PDK_ROOT, ITEM5_RECORD, records_dir=records)
            self.assertIn("deck not found", str(cm.exception))
            self.assertIn("sg13g2_inv_1", str(cm.exception))
            self.assertEqual(list(records.glob("*.md")), [])

    def test_unknown_item5_record_fails_before_any_record_is_claimed(self):
        with tempfile.TemporaryDirectory() as tmp:
            records = Path(tmp) / "records"
            with mock.patch.object(runner, "run_klt_pex") as klt:
                with self.assertRaises(runner.Item7Failed):
                    runner.run_all(PDK_ROOT, "19990101-000000-0000000", records_dir=records)
            klt.assert_not_called()
            self.assertFalse(records.exists())


# ------------------------------------------------------- summary of a report

class Summary(unittest.TestCase):

    def test_summary_reproduces_the_committed_record_table(self):
        for cell, (passed, failed, errored, schematic_failed, lo, hi) in GRADES.items():
            s = summarize(committed_report(cell))
            self.assertEqual((s["status"], s["passed"], s["failed"], s["errored"],
                              s["schematic_failed"]), ("fail", passed, failed, errored, schematic_failed),
                             cell)
            self.assertAlmostEqual(s["fail_delta_min_pct"], lo, places=2, msg=cell)
            self.assertAlmostEqual(s["fail_delta_max_pct"], hi, places=2, msg=cell)
            self.assertEqual((s["body_bias"], s["model_mismatch"]),
                             ("biased", None if cell in ("sg13g2_inv_1", "sg13g2_nand2_1")
                              else "count_only"), cell)
            self.assertEqual(s["klt_version"], "0.10.4.dev57+gc10ca4b5f898")

    def test_summary_delta_range_is_empty_when_nothing_fails(self):
        s = summarize(fake_envelope("pass", 0))
        self.assertEqual((s["fail_delta_min_pct"], s["fail_delta_max_pct"]), (None, None))

    def test_citations_match_the_manifest_7_analog_entries(self):
        # the runner's manifest citation block is the committed manifest's shape
        want = json.loads(MANIFEST.read_text())["evidence"]["7.analog"]
        got = citations([summarize(committed_report(c)) | {"cell": c,
                                                           "file": f"sim/item7/records/{RECORD}/{c}.pex.report.json"}
                         for c in CELLS])
        self.assertEqual(got, want)


if __name__ == "__main__":
    unittest.main()
