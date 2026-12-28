"""Tests for layout/run_erc.py, plus the shape of the ERC evidence committed
under layout/erc/."""
import contextlib
import io
import json
import os
import pathlib
import shutil
import sys
import tempfile
import unittest
from unittest import mock

LAYOUT = pathlib.Path(__file__).resolve().parents[1]
ROOT = LAYOUT.parent
sys.path.insert(0, str(LAYOUT))
import run_erc  # noqa: E402
import toolchain_pin  # noqa: E402

MANIFEST = ROOT / "manifests" / "sg13g2-stdcells.json"


def pinned_klt():
    """The klt build the item 9 inventory pins (`pins.tools.klt`)."""
    inventory = ROOT / "manifests" / "inventories" / "item9.analog.json"
    return json.loads(inventory.read_text())["pins"]["tools"]["klt"]


def cited_lvs_deck():
    """The deck the cited LVS record ran on: an item 11 group pairs an ERC
    report with an LVS report, and both must have seen one deck."""
    lvs = toolchain_pin.current_record(LAYOUT / "lvs") / "sg13g2_inv_1.json"
    return json.loads(lvs.read_text())["provenance"]["deck"]["content_hash"]


class Command(unittest.TestCase):
    def test_build_command_names_top_and_spec(self):
        cmd = run_erc.build_command("layout/gds/sg13g2_inv_1.gds",
                                    "layout/erc-spec.json", "sg13g2_inv_1")
        self.assertEqual(cmd, ["klt", "erc", "layout/gds/sg13g2_inv_1.gds",
                               "layout/erc-spec.json", "--deck", "sg13g2",
                               "--format", "json", "--top", "sg13g2_inv_1"])

    def test_build_command_without_top(self):
        """Negative-control streams carry one top cell, so no --top is passed."""
        cmd = run_erc.build_command("layout/erc/controls/missing-tie-nwell-inv1.gds",
                                    "layout/erc-spec.json", None)
        self.assertNotIn("--top", cmd)

    def test_supplies_come_from_the_config_or_its_parsed_document(self):
        self.assertEqual(run_erc.supply_names(LAYOUT / "example_config.json"), ["VDD", "VSS"])
        config = json.loads((LAYOUT / "example_config.json").read_text())
        self.assertEqual(run_erc.supply_names(config), ["VDD", "VSS"])


class Grading(unittest.TestCase):
    """cell_ok takes the configured rails and the parsed spec -- the one
    verdict the CLI grades run and check reports with. Every failure fixture
    is otherwise clean, so each fails for the one reason it names."""

    SUPPLIES = ["VDD", "VSS"]
    SPEC = {"ties": [{"name": "nwell_tap"}, {"name": "substrate_tap"}]}
    CLEAN = {"erc_status": "clean", "erc_finding_count": 0,
             "nets": [{"name": "VDD", "matched_islands": 1, "expected_islands": 1},
                      {"name": "VSS", "matched_islands": 1, "expected_islands": 1}],
             "erc_coverage": {"checked": ['erc.missing_tie:["nwell_tap"]',
                                          'erc.missing_tie:["substrate_tap"]'],
                              "skipped": []}}
    MISSING_TIE = {"rule": "erc.missing_tie", "net": "VDD", "layer": "nwell_tap"}

    def grade(self, report, supplies=SUPPLIES, spec=SPEC):
        return run_erc.cell_ok(report, supplies, spec)

    def vary(self, **over):
        rep = json.loads(json.dumps(self.CLEAN))
        for k, v in over.items():
            if k.endswith(".*"):
                rep[k[:-2]] = v
            else:
                rep[k] = v
        return rep

    def test_cell_ok(self):
        self.assertTrue(self.grade(self.CLEAN))

    def test_cell_ok_rejects_an_unclean_or_degenerate_report(self):
        self.assertFalse(self.grade(self.vary(erc_status="clean_partial")))
        self.assertFalse(self.grade(self.vary(erc_finding_count=1,
                                              erc_findings=[self.MISSING_TIE])))
        self.assertFalse(self.grade(self.vary(**{"erc_coverage.*": {
            "checked": self.CLEAN["erc_coverage"]["checked"],
            "skipped": [{"id": "erc.missing_tie", "reason": "degenerate_tap_declaration"}]}})))

    def test_cell_ok_requires_exactly_the_configured_rails_one_island_each(self):
        vdd, vss = self.CLEAN["nets"]

        def nets(*rows):
            return self.grade(self.vary(**{"nets.*": list(rows)}))
        self.assertFalse(nets(vdd, {**vss, "name": "GND"}))
        self.assertFalse(nets(vdd))
        self.assertFalse(nets({**vdd, "matched_islands": 2}, vss))
        self.assertFalse(nets({**vdd, "expected_islands": 2}, vss))
        self.assertFalse(nets({**vdd, "matched_islands": 2, "expected_islands": 2}, vss))
        self.assertFalse(self.grade(self.CLEAN, supplies=["VDD", "GND"]))

    def test_cell_ok_requires_every_declared_tie_checked(self):
        self.assertFalse(self.grade(self.vary(**{"erc_coverage.*": {
            "checked": self.CLEAN["erc_coverage"]["checked"][:1], "skipped": []}})))
        self.assertFalse(self.grade(self.CLEAN, spec={
            "ties": self.SPEC["ties"] + [{"name": "third_tap"}]}))

    def test_control_ok_requires_missing_tie(self):
        self.assertFalse(run_erc.control_ok({"erc_findings": []}))
        self.assertTrue(run_erc.control_ok({"erc_findings": [self.MISSING_TIE]}))
        self.assertTrue(run_erc.control_ok(
            {"erc_findings": [{"rule": "erc.floating_gate"}, self.MISSING_TIE]}))


class Spec(unittest.TestCase):
    def test_spec_declares_supplies_and_both_ties(self):
        """T1 item 11 analog needs every supply kind:supply and the two tap
        ties the generator draws, or `klt signoff` renders the item
        supply_spec_incomplete."""
        spec = json.loads((LAYOUT / "erc-spec.json").read_text())
        self.assertEqual([n["name"] for n in spec["nets"] if n["kind"] == "supply"],
                         ["VDD", "VSS"])
        self.assertEqual([t["name"] for t in spec["ties"]],
                         ["nwell_tap", "substrate_tap"])
        self.assertEqual([t["net"] for t in spec["ties"]], ["VDD", "VSS"])
        # a bare activ tap_layer would match every source/drain diffusion and
        # grade degenerate; both ties narrow with the real implant boolean
        for tie in spec["ties"]:
            self.assertEqual(tie["tap_layer"], "1/0")
            self.assertTrue(tie["tap_requires"], tie["name"])
        self.assertEqual(spec["ties"][0]["well_layer"], "31/0")
        self.assertIsNone(spec["ties"][1]["well_layer"])


class RecordedEvidence(unittest.TestCase):
    """The committed reports are the claim; assert what they actually say.
    Two sets are committed (issue #393): the in-place reports under
    layout/erc/, superseded and kept, and the dated record
    layout/erc/current-record cites. Both are read."""

    def reports(self):
        for d in (LAYOUT / "erc", toolchain_pin.current_record(LAYOUT / "erc")):
            for cell in run_erc.cell_names(LAYOUT / "example_config.json"):
                name = f"{d.relative_to(LAYOUT)}/{cell}"
                yield name, json.loads((d / f"{cell}.json").read_text())

    def test_every_cell_clean_one_island_per_supply_no_skipped_tie(self):
        # the spec committed beside the reports is the one they ran with
        spec = json.loads((LAYOUT / "erc-spec.json").read_text())
        spec_sha = run_erc.sha(LAYOUT / "erc-spec.json")
        seen = 0
        for name, rep in self.reports():
            self.assertTrue(run_erc.cell_ok(rep, ["VDD", "VSS"], spec), name)
            self.assertEqual(rep["erc_status"], "clean", name)
            self.assertEqual(run_erc.supply_islands(rep),
                             [("VDD", 1, 1), ("VSS", 1, 1)], name)
            self.assertEqual(run_erc.missing_ties(rep), [], name)
            self.assertEqual(run_erc.degenerate_ties(rep), [], name)
            self.assertEqual(rep["provenance"]["spec"]["content_hash"], spec_sha, name)
            seen += 1
        self.assertEqual(seen, 8)

    def test_negative_control_shows_missing_tie(self):
        rep = json.loads((LAYOUT / "erc" / "controls" / "missing-tie-nwell-inv1.json").read_text())
        findings = run_erc.missing_ties(rep)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["net"], "VDD")
        self.assertEqual(findings[0]["layer"], "nwell_tap")

    def test_negative_control_shows_missing_tie_substrate(self):
        """The substrate tie's region is a caller assertion (the n-well
        complement), the half the signoff grader flags as resting on the
        caller's word -- its control must falsify it anyway (issue #232)."""
        rep = json.loads((LAYOUT / "erc" / "controls" / "missing-tie-substrate-inv1.json").read_text())
        findings = run_erc.missing_ties(rep)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["net"], "VSS")
        self.assertEqual(findings[0]["layer"], "substrate_tap")

    def test_control_streams_present_for_the_runner(self):
        """run_erc fails loudly with no control streams; the committed recipe
        (layout/gen_controls.py) must keep exactly the tabulated set on disk."""
        import gen_controls as gc
        self.assertEqual([s for s, _ in run_erc.controls(LAYOUT / "erc")],
                         [r["stem"] for r in gc.ERC_TABLE])


class CitedRecord(unittest.TestCase):
    """The record layout/erc/current-record cites is the ERC half of the T1
    item 11 analog claim since issue #393: re-run on the deck the pinned klt
    build ships, because `klt erc --check` drifts on the deck row of every
    in-place report, controls included, under that build."""

    MISSING_TIE = {"missing-tie-nwell-inv1": ("VDD", "nwell_tap"),
                   "missing-tie-substrate-inv1": ("VSS", "substrate_tap")}

    def setUp(self):
        self.record = toolchain_pin.current_record(LAYOUT / "erc")
        self.spec = json.loads((LAYOUT / "erc-spec.json").read_text())

    def report(self, *parts):
        return json.loads((self.record.joinpath(*parts).read_text()))

    def test_the_record_holds_the_four_cell_two_control_reports_and_their_record(self):
        cells = run_erc.cell_names(LAYOUT / "example_config.json")
        stems = list(self.MISSING_TIE)
        self.assertEqual(toolchain_pin.stray_reports(self.record, cells), [])
        self.assertEqual(sorted(p.stem for p in self.record.glob("*.json")), sorted(cells))
        self.assertEqual(toolchain_pin.stray_reports(self.record / "controls", stems,
                                                     "stray control report"), [])
        self.assertEqual(sorted(p.stem for p in (self.record / "controls").glob("*.json")), sorted(stems))
        self.assertTrue((self.record / "RECORD.md").is_file())

    def test_every_cell_report_is_clean_on_the_deck_the_pinned_build_ships(self):
        for cell in run_erc.cell_names(LAYOUT / "example_config.json"):
            rep = self.report(f"{cell}.json")
            self.assertTrue(run_erc.cell_ok(rep, ["VDD", "VSS"], self.spec), cell)
            self.assertEqual(rep["provenance"]["spec"]["content_hash"],
                             run_erc.sha(LAYOUT / "erc-spec.json"), cell)
            self.assertEqual(rep["provenance"]["klt_version"], pinned_klt(), cell)
            self.assertEqual(rep["provenance"]["deck"]["content_hash"], cited_lvs_deck(), cell)

    def test_every_report_names_the_committed_stream_and_spec(self):
        for cell in run_erc.cell_names(LAYOUT / "example_config.json"):
            rep = self.report(f"{cell}.json")
            self.assertEqual(rep["file"], {"path": f"layout/gds/{cell}.gds", "scope": "repo"}, cell)
            self.assertEqual(rep["spec"], "layout/erc-spec.json", cell)
            self.assertEqual(rep["provenance"]["input"]["content_hash"],
                             run_erc.sha(LAYOUT / "gds" / f"{cell}.gds"), cell)

    def test_each_control_still_shows_its_missing_tie(self):
        for stem, (net, layer) in self.MISSING_TIE.items():
            rep = self.report("controls", f"{stem}.json")
            self.assertEqual(rep["file"], {"path": f"layout/erc/controls/{stem}.gds", "scope": "repo"}, stem)
            self.assertEqual(rep["provenance"]["input"]["content_hash"],
                             run_erc.sha(LAYOUT / "erc" / "controls" / f"{stem}.gds"), stem)
            self.assertEqual(rep["provenance"]["deck"]["content_hash"], cited_lvs_deck(), stem)
            self.assertEqual(rep["erc_status"], "violations", stem)
            self.assertEqual([(f["net"], f["layer"]) for f in run_erc.missing_ties(rep)],
                             [(net, layer)], stem)
            self.assertEqual(rep["erc_finding_count"], 1, stem)

    def test_the_manifest_cites_this_record_beside_the_cited_lvs_report(self):
        groups = json.loads(MANIFEST.read_text())["evidence"]["11.analog"]
        self.assertEqual(len(groups), 4)
        for erc_pin, lvs in groups:
            cell = pathlib.Path(erc_pin["file"]).stem
            self.assertEqual(erc_pin["file"],
                             (self.record.relative_to(ROOT) / f"{cell}.json").as_posix())
            self.assertEqual(erc_pin["content_hash"], self.report(f"{cell}.json")["provenance"]["input"]["content_hash"])
            self.assertEqual(lvs, (toolchain_pin.current_record(LAYOUT / "lvs").relative_to(ROOT)
                                   / f"{cell}.json").as_posix())


class CheckMode(unittest.TestCase):
    """Runner-level `--check` regressions: `klt erc --check` is stubbed to
    pass (it only rehashes what each report embeds), so every failure below is
    the runner's own binding/grading of the requested inputs. The reports
    under test are the cited record's (layout/erc/current-record), which the
    scratch tree carries along with its pointer."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        for sub in ("gds", "erc"):
            shutil.copytree(LAYOUT / sub, pathlib.Path(self.tmp, "layout", sub))
        for f in ("erc-spec.json", "example_config.json"):
            shutil.copy(LAYOUT / f, pathlib.Path(self.tmp, "layout", f))
        self.old = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(os.chdir, self.old)
        self.record = toolchain_pin.current_record(pathlib.Path("layout/erc"))

    def run_check(self, *extra):
        argv = ["--config", "layout/example_config.json", "--check", *extra]
        ok = mock.Mock(returncode=0, stdout="", stderr="")
        err = io.StringIO()
        with mock.patch.object(run_erc.toolchain_pin, "check_commands", return_value=[]), \
                mock.patch.object(run_erc.subprocess, "run", return_value=ok), \
                contextlib.redirect_stderr(err):
            rc = run_erc.main(argv)
        return rc, err.getvalue()

    def edit(self, rel, fn):
        p = pathlib.Path(self.tmp, rel)
        doc = json.loads(p.read_text())
        fn(doc)
        p.write_text(json.dumps(doc))

    def test_pristine_passes(self):
        self.assertEqual(self.run_check(), (0, ""))

    def test_check_parses_the_config_and_spec_once(self):
        real = pathlib.Path.read_text
        reads = []

        def counting(path, *args, **kwargs):
            reads.append(path.name)
            return real(path, *args, **kwargs)

        with mock.patch.object(pathlib.Path, "read_text", counting):
            rc, _ = self.run_check()
        self.assertEqual(rc, 0)
        self.assertEqual(reads.count("example_config.json"), 1)
        self.assertEqual(reads.count("erc-spec.json"), 1)

    def test_report_copied_over_another_cell_fails(self):
        shutil.copy(self.record / "sg13g2_inv_2.json", self.record / "sg13g2_inv_1.json")
        rc, err = self.run_check()
        self.assertEqual(rc, 1)
        self.assertIn("sg13g2_inv_1: report names layout", err)

    def test_wrong_gds_dir_fails(self):
        rc, err = self.run_check("--gds", "/nonexistent")
        self.assertEqual(rc, 1)
        self.assertIn("missing", err)

    def test_other_spec_fails(self):
        shutil.copy("layout/erc-spec.json", "layout/other-spec.json")
        rc, err = self.run_check("--spec", "layout/other-spec.json")
        self.assertEqual(rc, 1)
        self.assertIn("report names spec", err)

    def test_edited_gds_fails(self):
        with open("layout/gds/sg13g2_inv_1.gds", "ab") as f:
            f.write(b"\0")
        rc, err = self.run_check()
        self.assertEqual(rc, 1)
        self.assertIn("layout hash does not match", err)

    def test_stray_control_report_fails(self):
        shutil.copy(self.record / "controls" / "missing-tie-nwell-inv1.json",
                    self.record / "controls" / "retired.json")
        rc, err = self.run_check()
        self.assertEqual(rc, 1)
        self.assertIn("stray control report retired.json", err)

    def test_ordinary_cell_with_violation_fails_check(self):
        def breakit(d):
            d["erc_status"] = "violations"
            d["erc_finding_count"] = 1
            d["erc_findings"] = [Grading.MISSING_TIE]
        self.edit(self.record / "sg13g2_inv_1.json", breakit)
        rc, err = self.run_check()
        self.assertEqual(rc, 1)
        self.assertIn("not a clean supply/tie verdict", err)

    def test_vdd_only_spec_is_invalid(self):
        def vdd_only(d):
            d["nets"] = [n for n in d["nets"] if n["name"] == "VDD"]
            d["ties"] = [t for t in d["ties"] if t["net"] == "VDD"]
        self.edit("layout/erc-spec.json", vdd_only)
        rc, err = self.run_check()
        self.assertEqual(rc, 2)
        self.assertIn("invalid spec", err)

    def test_report_missing_a_tie_or_rail_fails(self):
        self.edit(self.record / "sg13g2_inv_1.json", lambda d: d["nets"].pop())
        rc, err = self.run_check()
        self.assertEqual(rc, 1)

    def test_ordinary_cell_with_an_unchecked_tie_fails_check(self):
        def untie(d):
            d["erc_coverage"]["checked"].remove('erc.missing_tie:["substrate_tap"]')
        self.edit(self.record / "sg13g2_inv_1.json", untie)
        rc, err = self.run_check()
        self.assertEqual((rc, err.count("not a clean supply/tie verdict")), (1, 1))

    def test_cell_ok_requires_configured_rails_and_ties(self):
        rep = json.loads((LAYOUT / "erc" / "sg13g2_inv_1.json").read_text())
        spec = json.loads((LAYOUT / "erc-spec.json").read_text())
        self.assertTrue(run_erc.cell_ok(rep, ["VDD", "VSS"], spec))
        self.assertFalse(run_erc.cell_ok(rep, ["VDD", "GND"], spec))
        rep["erc_coverage"]["checked"].remove('erc.missing_tie:["substrate_tap"]')
        self.assertFalse(run_erc.cell_ok(rep, ["VDD", "VSS"], spec))


class RunnerCli(unittest.TestCase):
    """run_erc.main with klt stubbed: the flags it takes, and the exit code
    and stderr of its config rejection and capability preflight."""

    def test_help_lists_the_flags(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as stop:
            run_erc.main(["--help"])
        self.assertEqual(stop.exception.code, 0)
        text = " ".join(out.getvalue().split())
        self.assertIn("[-h] --config CONFIG [--spec SPEC] [--gds GDS] [--out OUT] [--check]",
                      text)
        self.assertIn("Run `klt erc` (supply + well/substrate-tie checks) on every generated "
                      "cell.", text)

    def test_invalid_config_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = pathlib.Path(tmp, "missing.json")
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(run_erc.main(["--config", str(missing), "--check"]), 2)
            self.assertTrue(err.getvalue().startswith("run_erc: invalid config: [Errno 2]"),
                            err.getvalue())
            no_process = pathlib.Path(tmp, "no-process.json")
            no_process.write_text('{"cells": [{"name": "c"}]}')
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(run_erc.main(["--config", str(no_process), "--check"]), 2)
        self.assertEqual(err.getvalue(), "run_erc: invalid config: 'process'\n")

    def test_missing_erc_exits_1_naming_the_shared_install_hint(self):
        err = io.StringIO()
        check = mock.patch.object(run_erc.toolchain_pin, "check_commands", return_value=["erc"])
        with check, contextlib.redirect_stderr(err):
            rc = run_erc.main(["--config", str(LAYOUT / "example_config.json"), "--check"])
        expected = f"run_erc: klt lacks ['erc']; install: {run_erc.toolchain_pin.install_hint()}\n"
        self.assertEqual((rc, err.getvalue()), (1, expected))

    def test_a_missing_current_record_exits_2_naming_the_pointer(self):
        err = io.StringIO()
        missing = run_erc.toolchain_pin.RecordError("layout/erc/current-record is missing")
        with mock.patch.object(run_erc.toolchain_pin, "current_record", side_effect=missing), \
                contextlib.redirect_stderr(err):
            rc = run_erc.main(["--config", str(LAYOUT / "example_config.json"), "--check"])
        self.assertEqual(rc, 2)
        self.assertIn("layout/erc/current-record is missing", err.getvalue())


class Install(unittest.TestCase):
    def test_install_hint_is_the_report_producing_build(self):
        rep = json.loads((toolchain_pin.current_record(LAYOUT / "erc") / "sg13g2_inv_1.json").read_text())
        self.assertEqual(rep["provenance"]["klt_reinstall_spec"],
                         "klayout-tools @ " + run_erc.toolchain_pin.install_hint())
        self.assertIn("well_complement_of", run_erc.SCHEMA_HINT)

    def test_well_boxes_failure_names_the_schema_requirement(self):
        bad = mock.Mock(returncode=1, stdout="", stderr="ties[1].well_boxes required")
        err = io.StringIO()
        with mock.patch.object(run_erc.subprocess, "run", return_value=bad), \
                contextlib.redirect_stderr(err):
            self.assertIsNone(run_erc.run_klt_erc(["klt"], pathlib.Path("x")))
        self.assertIn(run_erc.toolchain_pin.install_hint(), err.getvalue())


if __name__ == "__main__":
    unittest.main()
