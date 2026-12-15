"""Tests for layout/run_lvs.py and layout/toolchain_pin.py pure helpers, plus
the shape of the LVS evidence committed under layout/lvs/."""
import contextlib
import hashlib
import io
import json
import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

LAYOUT = pathlib.Path(__file__).resolve().parents[1]
ROOT = LAYOUT.parent
sys.path.insert(0, str(LAYOUT))
import run_lvs  # noqa: E402
import toolchain_pin  # noqa: E402

CONFIG = LAYOUT / "example_config.json"
MANIFEST = ROOT / "manifests" / "sg13g2-stdcells.json"
SHIPPED_DECK_RECORD = LAYOUT / "drc" / "records" / "20261215-247f00a" / "sg13g2_inv_1.json"


def committed_sha(path):
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def pinned_klt():
    """The klt build the item 9 inventory pins (`pins.tools.klt`)."""
    inventory = ROOT / "manifests" / "inventories" / "item9.analog.json"
    return json.loads(inventory.read_text())["pins"]["tools"]["klt"]


def shipped_deck():
    """The deck that build ships, as the DRC re-run record of issue #415
    wrote it down: one deck hash for items 3, 4 and 11."""
    return json.loads(SHIPPED_DECK_RECORD.read_text())["provenance"]["deck"]["content_hash"]

HELP = """usage: klt
positional arguments:
  <command>
    layers              enumerate layers
    drc                 run a headless DRC deck
    lvs                 compare netlists
"""

HELP_WITH_ERC = """usage: klt
positional arguments:
  <command>
    layers              enumerate layers
    drc                 run a headless DRC deck
    erc                 supply/tie connectivity checks
    lvs                 compare netlists
"""


class ToolchainPin(unittest.TestCase):
    def test_advertised(self):
        self.assertEqual(toolchain_pin.advertised_commands(HELP), {"layers", "drc", "lvs"})

    def test_missing_names_command(self):
        self.assertEqual(toolchain_pin.missing_commands(["drc", "extract", "lvs"], HELP),
                         ["extract"])

    def test_pin_lists_lvs_and_extract(self):
        self.assertTrue({"drc", "extract", "lvs"} <= set(toolchain_pin.required_commands()))

    def test_pin_lists_erc(self):
        self.assertIn("erc", toolchain_pin.required_commands())

    def test_missing_names_erc_command(self):
        """The runner fails loudly when klt lacks `erc` (issue #179): the
        shared check names it, so a missing subcommand is never skipped."""
        self.assertEqual(toolchain_pin.missing_commands(["drc", "erc", "lvs"], HELP),
                         ["erc"])
        self.assertEqual(toolchain_pin.missing_commands(["drc", "erc", "lvs"], HELP_WITH_ERC),
                         [])


class SharedRunner(unittest.TestCase):
    """The runner plumbing every layout/ runner imports from toolchain_pin:
    one CLI skeleton, one preflight diagnostic, one --check bookkeeping."""

    def test_load_json_accepts_a_path_or_an_already_parsed_document(self):
        doc = toolchain_pin.load_json(CONFIG)
        self.assertEqual(doc["process"]["vdd_net"], "VDD")
        self.assertIs(toolchain_pin.load_json(doc), doc)
        self.assertEqual(toolchain_pin.cell_names(doc), toolchain_pin.cell_names(CONFIG))

    def test_parse_runner_args_defaults_beside_the_config(self):
        a, cfgdir, gds, out = toolchain_pin.parse_runner_args(
            "Doc.\n", "lvs", ["--config", str(CONFIG)])
        self.assertEqual((cfgdir, gds, out), (LAYOUT, LAYOUT / "gds", LAYOUT / "lvs"))
        self.assertEqual((a.config, a.check), (str(CONFIG), False))

    def test_parse_runner_args_keeps_explicit_paths_and_extra_flags(self):
        argv = ["--config", str(CONFIG), "--spec", "s", "--gds", "g", "--out", "o", "--check"]
        a, cfgdir, gds, out = toolchain_pin.parse_runner_args(
            "Doc.\n", "erc", argv, extra_flags=("--spec",))
        self.assertEqual((cfgdir, a.spec, gds, out, a.check),
                         (LAYOUT, "s", pathlib.Path("g"), pathlib.Path("o"), True))

    def test_ensure_commands_is_one_preflight_diagnostic(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), \
                mock.patch.object(toolchain_pin, "check_commands", return_value=[]):
            self.assertEqual(toolchain_pin.ensure_commands("run_x"), 0)
        with contextlib.redirect_stderr(err), \
                mock.patch.object(toolchain_pin, "check_commands", return_value=["drc", "erc"]):
            self.assertEqual(toolchain_pin.ensure_commands("run_x"), 1)
        with contextlib.redirect_stderr(err), \
                mock.patch.object(toolchain_pin, "check_commands", side_effect=OSError("no klt")):
            self.assertEqual(toolchain_pin.ensure_commands("run_x"), 1)
        hint = toolchain_pin.install_hint()
        self.assertEqual(err.getvalue(),
                         f"run_x: klt lacks ['drc', 'erc']; install: {hint}\n"
                         "run_x: cannot run klt: no klt\n")

    def test_check_report_fresh_names_a_missing_or_stale_report(self):
        calls = []

        def stale(rep):
            calls.append(rep)
            return types.SimpleNamespace(returncode=1, stdout="x" * 250, stderr="")

        with tempfile.TemporaryDirectory() as tmp:
            rep = pathlib.Path(tmp) / "c.json"
            self.assertEqual(toolchain_pin.check_report_fresh("c", rep, "lvs", stale),
                             [f"c: report {rep} missing"])
            self.assertEqual(calls, [])
            rep.write_text("{}")
            self.assertEqual(toolchain_pin.check_report_fresh("c", rep, "lvs", stale),
                             [f"c: klt lvs --check exit 1: {'x' * 200}"])
            self.assertEqual(calls, [rep])
            self.assertEqual(toolchain_pin.check_report_fresh("control c", rep, "erc", stale),
                             [f"control c: klt erc --check exit 1: {'x' * 200}"])

    def test_stray_reports_are_sorted_and_labelled(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            for name in ("c.json", "a.json", "b.json"):
                (d / name).write_text("{}")
            self.assertEqual(toolchain_pin.stray_reports(d, ["c"]),
                             ["stray report a.json", "stray report b.json"])
            self.assertEqual(toolchain_pin.stray_reports(d, ["a", "b", "c"]), [])
            self.assertEqual(toolchain_pin.stray_reports(d / "controls", set()), [])
            (d / "controls").mkdir()
            (d / "controls" / "z.json").write_text("{}")
            strays = toolchain_pin.stray_reports(d / "controls", set(), "stray control report")
            self.assertEqual(strays, ["stray control report z.json"])

    def test_emit_check_errors_is_the_exit_tail(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(toolchain_pin.emit_check_errors([]), 0)
            self.assertEqual(toolchain_pin.emit_check_errors(["first", "second"]), 1)
        self.assertEqual(err.getvalue(), "first\nsecond\n")


class CurrentRecord(unittest.TestCase):
    """`current_record`: the directory `<root>/current-record` names, and the
    refusals that keep a pointer from naming anything but a directory under
    its own root (issue #393)."""

    RECORD = pathlib.Path("records") / "20261210-414bbb4"

    def root(self, pointer=None):
        root = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()), "lvs")
        (root / self.RECORD).mkdir(parents=True)
        if pointer is not None:
            (root / toolchain_pin.CURRENT_RECORD).write_text(pointer, encoding="utf-8")
        return root

    def test_it_is_the_directory_the_pointer_names(self):
        root = self.root("records/20261210-414bbb4\n")
        self.assertEqual(toolchain_pin.current_record(root), root / self.RECORD)

    def test_without_a_pointer_it_is_a_config_error(self):
        root = self.root()
        with self.assertRaises(toolchain_pin.RecordError) as bad:
            toolchain_pin.current_record(root)
        self.assertIsInstance(bad.exception, ValueError)
        pointer = toolchain_pin.relpath(root / toolchain_pin.CURRENT_RECORD)
        self.assertIn(f"{pointer} is missing", str(bad.exception))

    def test_a_pointer_to_nothing_is_a_config_error(self):
        root = self.root("records/19990101-deadbee\n")
        with self.assertRaises(toolchain_pin.RecordError) as bad:
            toolchain_pin.current_record(root)
        self.assertIn("records/19990101-deadbee", str(bad.exception))
        self.assertIn("not a directory", str(bad.exception))

    def test_a_pointer_may_not_name_anything_outside_its_root(self):
        for pointer in ("", "  \n", ".\n", "../erc\n", "/tmp\n", "records/../../erc\n"):
            with self.subTest(pointer=pointer), self.assertRaises(toolchain_pin.RecordError):
                toolchain_pin.current_record(self.root(pointer))


class ReportDir(unittest.TestCase):
    """`report_dir`: an explicit --out names the report directory; without
    one, --check reads the record the root cites and a run rewrites the
    in-place set, as it always has."""

    RECORD = CurrentRecord.RECORD

    def argv(self, pointer=None):
        cfgdir = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()), "layout")
        (cfgdir / "lvs" / self.RECORD).mkdir(parents=True)
        if pointer is not None:
            (cfgdir / "lvs" / toolchain_pin.CURRENT_RECORD).write_text(pointer, encoding="utf-8")
        return ["--config", str(cfgdir / "example_config.json")]

    def report_dir(self, argv):
        a, cfgdir, _, _ = toolchain_pin.parse_runner_args("Doc.\n", "lvs", argv)
        return toolchain_pin.report_dir(a, cfgdir, "lvs")

    def test_an_explicit_out_names_the_directory_in_either_mode(self):
        for extra in ([], ["--check"]):
            argv = self.argv() + ["--out", "elsewhere"] + extra
            with self.subTest(extra=extra):
                self.assertEqual(self.report_dir(argv), pathlib.Path("elsewhere"))

    def test_check_without_out_reads_the_current_record(self):
        argv = self.argv("records/20261210-414bbb4\n") + ["--check"]
        self.assertEqual(self.report_dir(argv), pathlib.Path(argv[1]).parent / "lvs" / self.RECORD)

    def test_a_run_without_out_rewrites_the_in_place_set(self):
        argv = self.argv("records/20261210-414bbb4\n")
        self.assertEqual(self.report_dir(argv), pathlib.Path(argv[1]).parent / "lvs")

    def test_check_without_a_current_record_is_a_config_error(self):
        with self.assertRaises(toolchain_pin.RecordError):
            self.report_dir(self.argv() + ["--check"])


class RunnerCli(unittest.TestCase):
    """run_lvs.main with klt stubbed: the flags it takes, and the exit code
    and stderr of its capability preflight."""

    def preflight(self, **behaviour):
        err = io.StringIO()
        with mock.patch.object(run_lvs.toolchain_pin, "check_commands", **behaviour), \
                contextlib.redirect_stderr(err):
            rc = run_lvs.main(["--config", str(CONFIG), "--check"])
        return rc, err.getvalue()

    def test_a_missing_current_record_exits_2_naming_the_pointer(self):
        with mock.patch.object(run_lvs.toolchain_pin, "current_record",
                               side_effect=toolchain_pin.RecordError("layout/lvs/current-record is missing")), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            rc = run_lvs.main(["--config", str(CONFIG), "--check"])
        self.assertEqual(rc, 2)
        self.assertIn("layout/lvs/current-record is missing", err.getvalue())

    def preflight(self, **behaviour):
        err = io.StringIO()
        with mock.patch.object(run_lvs.toolchain_pin, "check_commands", **behaviour), \
                contextlib.redirect_stderr(err):
            rc = run_lvs.main(["--config", str(CONFIG), "--check"])
        return rc, err.getvalue()

    def test_help_lists_the_flags(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as stop:
            run_lvs.main(["--help"])
        self.assertEqual(stop.exception.code, 0)
        text = " ".join(out.getvalue().split())
        self.assertIn("[-h] --config CONFIG [--gds GDS] [--out OUT] [--check]", text)
        self.assertIn("Run `klt lvs` on every generated cell against its generator netlist.",
                      text)

    def test_missing_command_exits_1_naming_it_and_the_install_hint(self):
        hint = toolchain_pin.install_hint()
        self.assertEqual(self.preflight(return_value=["lvs"]),
                         (1, f"run_lvs: klt lacks ['lvs']; install: {hint}\n"))

    def test_unrunnable_klt_exits_1(self):
        self.assertEqual(self.preflight(side_effect=OSError("no klt")),
                         (1, "run_lvs: cannot run klt: no klt\n"))


class Request(unittest.TestCase):
    def test_build_request_multifinger_cell(self):
        q = run_lvs.build_request("sg13g2_inv_4", "layout/gds", "layout/lvs/netlists")
        self.assertEqual(q["layout"]["top"], "sg13g2_inv_4")
        self.assertTrue(q["layout"]["file"].endswith("layout/gds/sg13g2_inv_4.gds"))
        self.assertTrue(q["reference"]["netlist"].endswith("netlists/sg13g2_inv_4.spice"))
        self.assertEqual(q["reference"]["form"], "subckt-call")
        # the generator folds a device into F parallel fingers, so extraction
        # sees F transistors where the reference netlist carries one with ng=F
        self.assertIs(q["options"]["combine_devices"], True)

    def test_cells_come_from_example_config(self):
        self.assertEqual(run_lvs.cell_names(LAYOUT / "example_config.json"),
                         ["sg13g2_inv_1", "sg13g2_inv_2", "sg13g2_inv_4", "sg13g2_nand2_1"])

    def test_power_ok_and_summary(self):
        rep = {"status": "mismatch", "error_count": 3,
               "power_connectivity": {"status": "unchecked"}}
        self.assertTrue(run_lvs.power_ok(rep))
        self.assertFalse(run_lvs.power_ok({"power_connectivity": {"status": "mismatch"}}))
        self.assertIn("mismatch", run_lvs.summarize("c", rep))


class RecordedEvidence(unittest.TestCase):
    """The committed reports are the claim; assert what they actually say.
    Two sets are committed (issue #393): the in-place reports under
    layout/lvs/, superseded and kept, and the dated record
    layout/lvs/current-record cites. Both are read."""

    def reports(self):
        cells = run_lvs.cell_names(LAYOUT / "example_config.json")
        for d in (LAYOUT / "lvs", toolchain_pin.current_record(LAYOUT / "lvs")):
            for cell in cells:
                name = f"{d.relative_to(LAYOUT)}/{cell}"
                yield name, json.loads((d / f"{cell}.json").read_text())

    def test_every_cell_matches_with_its_bodies_verified(self):
        seen = 0
        for name, rep in self.reports():
            self.assertEqual(rep["status"], "match", name)
            self.assertEqual(rep["error_count"], 0, name)
            # the discriminating evidence that the taps are real -- a tapless
            # layout DRCs clean too, but grades body_verification 'unverified'
            self.assertEqual(rep["body_verification"]["status"], "verified", name)
            self.assertNotIn("device.body_unverified", rep.get("category_counts", {}), name)
            self.assertIs(rep["options"]["combine_devices"], True, name)
            seen += 1
        self.assertEqual(seen, 8)

    def test_device_and_net_counts_pair_up(self):
        for name, rep in self.reports():
            for what in ("devices", "nets"):
                c = rep["counts"][what]
                self.assertEqual(c["layout"], c["reference"], f"{name} {what}")
                self.assertEqual(c["matched"], c["reference"], f"{name} {what}")


class CitedRecord(unittest.TestCase):
    """The record layout/lvs/current-record cites is the T1 item 4 analog
    claim since issue #393: re-run on the deck the pinned klt build ships,
    because `klt lvs --check` drifts on the deck row of every in-place
    report under that build."""

    def setUp(self):
        self.record = toolchain_pin.current_record(LAYOUT / "lvs")
        self.cells = run_lvs.cell_names(CONFIG)

    def reports(self):
        for cell in self.cells:
            yield cell, json.loads((self.record / f"{cell}.json").read_text())

    def cited(self, cell):
        return (self.record.relative_to(ROOT) / f"{cell}.json").as_posix()

    def test_the_record_holds_the_four_cell_reports_and_their_record(self):
        self.assertEqual(toolchain_pin.stray_reports(self.record, self.cells), [])
        self.assertEqual(sorted(p.stem for p in self.record.glob("*.json")), sorted(self.cells))
        self.assertTrue((self.record / "RECORD.md").is_file())

    def test_every_report_is_the_pinned_build_on_the_deck_it_ships(self):
        in_place = json.loads((LAYOUT / "lvs" / "sg13g2_inv_1.json").read_text())
        superseded_deck = in_place["provenance"]["deck"]["content_hash"]
        for cell, rep in self.reports():
            self.assertEqual(rep["provenance"]["klt_version"], pinned_klt(), cell)
            self.assertEqual(rep["provenance"]["deck"]["content_hash"], shipped_deck(), cell)
            self.assertNotEqual(shipped_deck(), superseded_deck)

    def test_every_report_names_the_committed_layout_and_reference_netlist(self):
        for cell, rep in self.reports():
            self.assertEqual(rep["layout"], {"path": f"layout/gds/{cell}.gds", "scope": "repo"}, cell)
            self.assertEqual(rep["reference"],
                             {"path": f"layout/lvs/netlists/{cell}.spice", "scope": "repo"}, cell)
            self.assertEqual(rep["environment"]["layout_sha256"],
                             committed_sha(f"layout/gds/{cell}.gds"), cell)
            self.assertEqual(rep["environment"]["reference_sha256"],
                             committed_sha(f"layout/lvs/netlists/{cell}.spice"), cell)

    def test_the_manifest_cites_this_record_for_items_4_and_11(self):
        evidence = json.loads(MANIFEST.read_text())["evidence"]
        self.assertEqual(evidence["4.analog"], [self.cited(cell) for cell in self.cells])
        self.assertEqual(len(evidence["11.analog"]), len(self.cells))
        for group in evidence["11.analog"]:
            cell = pathlib.Path(group[0]["file"]).stem
            self.assertEqual(group[1], self.cited(cell))

    def test_the_shipped_deck_record_is_the_pinned_builds_and_the_item_3_citation(self):
        """`shipped_deck()` stands in for the deck the pinned build ships, so
        the DRC report it reads must itself be that build's, and be the one
        report `evidence["3.analog"]` cites: two pointers at one report."""
        drc = json.loads(SHIPPED_DECK_RECORD.read_text())
        self.assertEqual(drc["provenance"]["klt_version"], pinned_klt())
        self.assertEqual(json.loads(MANIFEST.read_text())["evidence"]["3.analog"],
                         SHIPPED_DECK_RECORD.relative_to(ROOT).as_posix())


class DoCheckTest(unittest.TestCase):
    """--check against a scratch copy of the reference netlists.

    The netlist leg runs the real generator --check (stdlib Python, no klt);
    only the per-report `klt lvs --check` call (check_report) is patched, so
    every matrix case below exercises the same freshness check CI runs.
    """

    def setUp(self):
        self.out = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory())) / "lvs"
        self.netlists = self.out / "netlists"
        self.cells = run_lvs.cell_names(CONFIG)
        self.assertEqual(run_lvs.gen_netlists(CONFIG, self.netlists), 0)
        self.out.mkdir(parents=True, exist_ok=True)
        for cell in self.cells:
            (self.out / f"{cell}.json").write_text("{}")

    def snapshot(self):
        return {p.name: p.read_bytes()
                for d in (self.netlists, self.out) for p in sorted(d.iterdir()) if p.is_file()}

    def do_check(self, report_exit=0):
        fake = types.SimpleNamespace(returncode=report_exit, stdout="stale", stderr="")
        with mock.patch.object(run_lvs, "check_report", return_value=fake) as rep, \
                contextlib.redirect_stderr(io.StringIO()):
            rc = run_lvs.do_check(self.cells, self.out, self.netlists, str(CONFIG))
        present = [c for c in self.cells if (self.out / f"{c}.json").exists()]
        self.assertEqual(rep.call_count, len(present))  # every present report re-checked
        return rc

    def test_fresh_netlists_and_reports_pass(self):
        self.assertEqual(self.do_check(report_exit=0), 0)

    def test_crlf_netlist_rejected_and_left_intact(self):
        spice = self.netlists / f"{self.cells[0]}.spice"
        crlf = spice.read_bytes().replace(b"\n", b"\r\n")
        spice.write_bytes(crlf)
        before = self.snapshot()
        self.assertEqual(self.do_check(), 1)
        self.assertEqual(self.snapshot(), before)

    def test_missing_netlist_rejected(self):
        (self.netlists / f"{self.cells[0]}.spice").unlink()
        self.assertEqual(self.do_check(), 1)

    def test_edited_netlist_rejected(self):
        (self.netlists / f"{self.cells[0]}.spice").write_text("x\n")
        self.assertEqual(self.do_check(), 1)

    def test_stray_netlist_rejected(self):
        # a .spice from a retired cell must not outlive the freshness check
        (self.netlists / "sg13g2_retired_1.spice").write_text("x\n")
        self.assertEqual(self.do_check(), 1)

    def test_stale_report_with_fresh_netlists_rejected(self):
        self.assertEqual(self.do_check(report_exit=1), 1)

    def test_missing_report_rejected(self):
        (self.out / f"{self.cells[0]}.json").unlink()
        self.assertEqual(self.do_check(), 1)

    def test_stray_report_rejected(self):
        (self.out / "sg13g2_retired_1.json").write_text("{}")
        self.assertEqual(self.do_check(), 1)

    def test_netlist_and_report_drift_reported_in_one_run(self):
        (self.netlists / "sg13g2_retired_1.spice").write_text("x\n")
        (self.out / f"{self.cells[0]}.json").unlink()
        self.assertEqual(self.do_check(report_exit=1), 1)


if __name__ == "__main__":
    unittest.main()
