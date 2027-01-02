"""The all-extracted add8 view of issues #546 and #564 (tool-free)."""

import json
import shutil

import pytest

from sim.characterize import add8_ext, add8_tie

CELLS = [f"sg13g2_{n}" for n in (
    "a21oi_1", "a22oi_1", "and2_1", "buf_1", "inv_1", "inv_2", "inv_4", "nand2_1", "nand2_2", "nand3_1",
    "nand4_1", "nor2_1", "nor2_2", "nor3_1", "o21ai_1", "or2_1", "or2_2")]


def test_committed_view_agrees_with_its_sources():
    assert add8_tie.check() == []


def test_every_table_is_from_an_extracted_netlist_at_one_gate_pitch():
    cells = json.loads(add8_tie.PROVENANCE.read_text())["cells"]
    assert sorted(cells) == CELLS == sorted(add8_tie.cell_blocks(add8_tie.LIB.read_text()))
    assert sorted(add8_tie.lef_macro_blocks(add8_tie.LEF.read_text())) == CELLS
    assert {c["gate_pitch_nm"] for c in cells.values()} == {580}
    assert all(c["netlist"].startswith("sim/characterize/add8_tie/") for c in cells.values())
    assert add8_tie.baseline_differences() == []


@pytest.mark.parametrize("name", CELLS)
def test_the_simulated_netlist_is_the_extraction_with_only_its_substrate_grounded(name):
    """A floating global substrate couples the instances klt packs into one deck."""
    extraction = (add8_tie.NETLISTS / f"{name}.spice").read_text()
    bench = (add8_tie.BENCH / f"{name}.spice").read_text()
    assert bench.startswith(extraction)
    added = [line for line in bench[len(extraction):].splitlines() if line and not line.startswith("*")]
    assert added == ["Vsubs_ground vsubs 0 DC 0"]
    testbench = (add8_tie.JOBS / name / "testbench.spice").read_text()
    assert f"sim/characterize/add8_tie/bench/{name}.spice\n" in testbench


def test_each_stage_selects_every_cell_once_and_nor3_from_tie_closure():
    found = add8_tie.layout_cells()
    assert sorted(cell["name"] for cell, _, _ in found) == CELLS
    nor3 = next(gds for cell, _, gds in found if cell["name"] == "sg13g2_nor3_1")
    assert nor3 == add8_tie.ROOT / "layout/tie-closure/gds/sg13g2_nor3_1.gds"
    assert add8_tie.sha256(nor3).startswith("979bc4dcfebb91e7")
    assert sorted(add8_tie.layout_views()[1]) == CELLS


def test_a_cell_taken_from_two_sources_is_refused(monkeypatch):
    monkeypatch.setattr(add8_tie, "SOURCES", (*add8_tie.SOURCES, add8_tie.SOURCES[-1]))
    with pytest.raises(add8_tie.ViewError, match="more than one layout source"):
        add8_tie.layout_cells()


@pytest.mark.parametrize("replacement", ["", "Rsubs_ground vsubs 0 2\n", "Rsubs_ground vsubs 0 1e12\n"],
                         ids=["removed", "2ohm", "1Tohm"])
@pytest.mark.parametrize("name", CELLS)
def test_a_floating_substrate_is_not_passed(tmp_path, monkeypatch, name, replacement):
    """The ideal ground removed, or replaced with only a resistance above 1 ohm."""
    bench = shutil.copytree(add8_tie.BENCH, tmp_path / "bench")
    text = (bench / f"{name}.spice").read_text()
    assert "Vsubs_ground vsubs 0 DC 0\n" in text
    (bench / f"{name}.spice").write_text(text.replace("Vsubs_ground vsubs 0 DC 0\n", replacement))
    monkeypatch.setattr(add8_tie, "BENCH", bench)
    monkeypatch.setattr(add8_tie, "_rel", str)
    assert (f"{name}: the simulated netlist is not the extraction with its substrate grounded"
            in add8_tie.extraction_problems())
    assert f"{name}: the job did not include the committed netlist" in add8_tie.check()


def test_a_second_gate_pitch_is_refused(tmp_path, monkeypatch):
    path, gds_dir, names = add8_tie.SOURCES[1]
    config = json.loads(path.read_text())
    config["layout"]["gate_pitch_nm"] = 420
    (tmp_path / "config.json").write_text(json.dumps(config))
    monkeypatch.setattr(add8_tie, "SOURCES", (add8_tie.SOURCES[0], (tmp_path / "config.json", gds_dir, names)))
    with pytest.raises(add8_tie.ViewError, match="more than one gate pitch"):
        add8_tie.characterize(tmp_path)


def test_an_edited_netlist_is_neither_characterized_nor_passed(tmp_path, monkeypatch):
    netlists = tmp_path / "sim" / "characterize" / "add8_tie"
    shutil.copytree(add8_tie.NETLISTS, netlists)
    with open(netlists / "sg13g2_nand2_1.spice", "a") as fh:
        fh.write("\n")
    monkeypatch.setattr(add8_tie, "NETLISTS", netlists)
    monkeypatch.setattr(add8_tie, "_rel", lambda p: str(p))
    assert any("not the one the extraction wrote" in p for p in add8_tie.check())
    with pytest.raises(add8_tie.ViewError, match="not the one the extraction wrote"):
        add8_tie.characterize(tmp_path)


def test_a_record_table_that_is_not_the_libertys_is_reported():
    prov = json.loads(add8_tie.PROVENANCE.read_text())
    text = (add8_tie.RECORDS_DIR / f"{prov['evidence_record']}.md").read_text()
    cells = json.loads(text.split("\n## Data\n")[1].split("```json")[1].split("```")[0])["cells"]
    assert add8_tie.table_problems(add8_tie.LIB.read_text(), cells) == []
    inv = next(c for c in cells if c["cell"] == "sg13g2_inv_1")
    inv["arcs"][0]["cell_fall"][0][0] = 0.0203658  # the schematic cell's first fall delay
    assert add8_tie.table_problems(add8_tie.LIB.read_text(), cells) == [
        "sg13g2_inv_1: the record's tables are not the Liberty's"]


def test_job_evidence_for_another_netlist_is_refused(tmp_path):
    name = "sg13g2_inv_1"
    cell = shutil.copytree(add8_tie.JOBS / name, tmp_path / name)
    assert add8_tie.job_evidence(cell, name)[1] == []
    committed = (cell / "sim-report.json").read_text()
    netlist = add8_tie.sha256(add8_tie.BENCH / f"{name}.spice")
    other = {"path": None, "scope": "external", "sha256": "0" * 64}
    for edit in (lambda c: [{**e, "sha256": "0" * 64} if e["sha256"] == netlist else e for e in c],
                 lambda c: [e for e in c if e["sha256"] != netlist],
                 lambda c: [*c, other]):
        report = json.loads(committed)
        report["environment"]["netlist_closure"] = edit(report["environment"]["netlist_closure"])
        (cell / "sim-report.json").write_text(json.dumps(report))
        assert add8_tie.job_evidence(cell, name)[1] == [f"{name}: the job did not include the committed netlist"]


def test_job_evidence_from_a_work_directory_in_another_checkout_is_accepted(tmp_path):
    name = "sg13g2_inv_1"
    cell = shutil.copytree(add8_tie.JOBS / name, tmp_path / name)
    report = json.loads((cell / "sim-report.json").read_text())
    for entry in report["environment"]["netlist_closure"]:
        entry.update(path=None, scope="external")  # what klt writes for the included cell there
    (cell / "sim-report.json").write_text(json.dumps(report))
    assert add8_tie.job_evidence(cell, name)[1] == []


@pytest.mark.parametrize("edit, problem", [
    (lambda r: r.update(job_id="klt-sim-000000000000"), "the batch receipt is not the report's job"),
    (lambda r: r.update(netlist_closure=[{"sha256": "0" * 64}]),
     "the batch receipt's included netlist is not the committed one"),
])
def test_a_receipt_that_disagrees_with_its_report_is_refused(tmp_path, edit, problem):
    name = "sg13g2_inv_1"
    cell = shutil.copytree(add8_tie.JOBS / name, tmp_path / name)
    receipt = json.loads((cell / "batch-receipt.json").read_text())
    edit(receipt)
    (cell / "batch-receipt.json").write_text(json.dumps(receipt))
    assert add8_tie.job_evidence(cell, name)[1] == [f"{name}: {problem}"]


def test_a_resumed_run_missing_a_current_receipt_publishes_nothing(tmp_path, monkeypatch):
    workdir = tmp_path / "work"
    for name in CELLS:
        out = workdir / "out" / "cells" / name
        for kept, source in add8_tie.EVIDENCE.items():
            (out / source).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(add8_tie.JOBS / name / kept, out / source)
    (workdir / "out" / "cells" / "sg13g2_inv_1" / add8_tie.EVIDENCE["batch-receipt.json"]).unlink()
    shutil.copytree(add8_tie.JOBS, workdir / "evidence")  # what an earlier attempt could leave

    def fake_run_klt(request, *, lib_path, **_):
        lib_path.write_text("library (x) {}\n")
        return {}

    for attr, fake in {"run_klt": fake_run_klt, "pdk_provenance": lambda *_: {},
                       "expected_worker_version": lambda *_: None, "verify_worker_pdk": lambda *_: None,
                       "git_provenance": lambda *_: {}, "build_library_request": lambda *a, **k: {},
                       "build_run_data": lambda *_: {}, "build_cell_data": lambda *_: {},
                       "record": lambda *a, **k: pytest.fail("recorded without complete evidence")}.items():
        monkeypatch.setattr(add8_tie, attr, fake)
    lib, lef, jobs = tmp_path / "view.lib", tmp_path / "view.lef", tmp_path / "jobs"
    with pytest.raises(add8_tie.ViewError, match="sg13g2_inv_1: a job evidence file is missing"):
        add8_tie.characterize(tmp_path, lib=lib, lef=lef, workdir=workdir, jobs_dir=jobs)
    assert not (lib.exists() or lef.exists() or jobs.exists())


def test_a_gds_its_extraction_did_not_read_is_neither_characterized_nor_passed(tmp_path, monkeypatch):
    """The tie-maze drawing of `nor3_1`, which the view does not take, under the tie-closure netlist."""
    config, _, names = add8_tie.SOURCES[-1]
    assert names == ("sg13g2_nor3_1",)
    shutil.copyfile(add8_tie.ROOT / "layout/tie-maze/gds/sg13g2_nor3_1.gds", tmp_path / "sg13g2_nor3_1.gds")
    monkeypatch.setattr(add8_tie, "SOURCES", (*add8_tie.SOURCES[:-1], (config, tmp_path, names)))
    monkeypatch.setattr(add8_tie, "_rel", str)
    assert add8_tie.extraction_problems() == ["sg13g2_nor3_1: the extraction read another GDS"]
    assert "sg13g2_nor3_1: the extraction read another GDS" in add8_tie.check()
    with pytest.raises(add8_tie.ViewError, match="sg13g2_nor3_1: the extraction read another GDS"):
        add8_tie.characterize(tmp_path)


#: The committed extractions, wherever a test points the module.
COMMITTED = add8_tie.NETLISTS


@pytest.fixture
def tie_tree(tmp_path, monkeypatch):
    """`extract` aimed at an empty tree laid out like the repo; returns its netlist directory."""
    sources = []
    for config, gds_dir, names in add8_tie.SOURCES:
        mirror = tmp_path / config.relative_to(add8_tie.ROOT)
        mirror.parent.mkdir(parents=True)
        shutil.copyfile(config, mirror)
        sources.append((mirror, tmp_path / gds_dir.relative_to(add8_tie.ROOT), names))
    netlists = tmp_path / COMMITTED.relative_to(add8_tie.ROOT)
    netlists.parent.mkdir(parents=True)
    monkeypatch.setattr(add8_tie, "SOURCES", tuple(sources))
    monkeypatch.setattr(add8_tie, "NETLISTS", netlists)
    monkeypatch.setattr(add8_tie, "BENCH", netlists / "bench")
    monkeypatch.setattr(add8_ext, "ROOT", tmp_path)
    return netlists


def test_extract_leaves_every_substrate_as_extracted_and_grounds_it_in_the_bench(
        tmp_path, tie_tree, klt_extract, committed_command):
    """One command per cell: the one its committed report and netlist record, with no
    substrate flag. The simulated netlist is what klt wrote at `-o` plus the ground source."""
    add8_tie.extract("/pdk")
    names = [cell["name"] for cell, _, _ in add8_tie.layout_cells()]
    assert sorted(names) == CELLS
    assert [argv for argv, _ in klt_extract.calls] == [
        committed_command(COMMITTED, name, [], "/pdk") for name in names]
    assert all(kwargs == {"cwd": tmp_path, "capture_output": True, "text": True, "check": False}
               for _, kwargs in klt_extract.calls)
    written = {str(p.relative_to(tie_tree)): p.read_text() for p in tie_tree.rglob("*") if p.is_file()}
    assert written == {
        **{f"{name}.extract.json": klt_extract.stdout for name in names},
        **{f"{name}.spice": klt_extract.netlist for name in names},
        **{f"bench/{name}.spice": klt_extract.netlist + add8_tie.SUBSTRATE_TIE for name in names}}
    reports = [json.loads((COMMITTED / f"{name}.extract.json").read_text()) for name in names]
    assert {r["parasitics"]["substrate_dc_tie"]["mode"] for r in reports} == {"shunt"}


def test_a_failed_extraction_stops_before_any_bench_is_written(tie_tree, klt_extract):
    klt_extract.returncode, klt_extract.stdout, klt_extract.stderr = 1, "", "no such layer"
    with pytest.raises(add8_tie.ViewError, match="klt extract failed on sg13g2_inv_1: no such layer"):
        add8_tie.extract("/pdk")
    assert len(klt_extract.calls) == 1 and list(tie_tree.iterdir()) == []


def test_an_extraction_without_the_global_substrate_gets_no_bench(tie_tree, klt_extract):
    klt_extract.netlist = ".SUBCKT c A VSS\n.ENDS c\n"
    with pytest.raises(add8_tie.ViewError, match="sg13g2_inv_1: the extraction declares no global vsubs"):
        add8_tie.extract("/pdk")
    assert not list((tie_tree / "bench").iterdir())
