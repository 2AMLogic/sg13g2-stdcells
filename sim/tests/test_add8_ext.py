"""The extended add8 view of issue #540 (tool-free)."""

import json
import shutil
from pathlib import Path

import pytest

from sim.characterize import add8_ext, add8_tie
from sim.characterize.runner import TABLES


def test_committed_view_agrees_with_its_sources():
    assert add8_ext.check() == []


LIB = """library (%s) {
  time_unit : "1ns";
  cell (%s) {
    area : 1;
  }
}
"""


def test_merge_appends_the_new_cells_and_keeps_the_old_ones():
    base = LIB % ("base", "old")
    merged = add8_ext.merge_liberty(base, LIB % ("added", "new"), "both")
    assert merged.startswith("library (both) {")
    assert add8_ext.cell_blocks(merged)["old"] == add8_ext.cell_blocks(base)["old"]
    assert sorted(add8_ext.cell_blocks(merged)) == ["new", "old"]


@pytest.mark.parametrize("added, message", [
    (LIB.replace("1ns", "1ps") % ("added", "new"), "different headers"),
    (LIB % ("added", "old"), "both views"),
])
def test_merge_refuses_incompatible_views(added, message):
    with pytest.raises(add8_ext.ViewError, match=message):
        add8_ext.merge_liberty(LIB % ("base", "old"), added, "both")


def test_measure_reproduces_the_committed_record_from_its_own_numbers(tmp_path, monkeypatch):
    """`measure` with klt replaced by the committed run's values: it characterizes the
    extracted netlists and writes a record and sidecar equal to the committed ones."""
    sidecar = json.loads(Path(str(add8_ext.RAW_LIB) + ".provenance").read_text())
    text = (add8_ext.RECORDS_DIR / f"{sidecar['evidence_record']}.md").read_text()
    data = json.loads(text.split("## Data")[1].split("```json")[1].split("```")[0])
    seen = {}

    def run_klt(request, *, workdir, backend, lib_path):
        seen["netlists"] = [c["netlist"] for c in request["cells"]]
        lib_path.write_text("lib\n")
        cells = [{"cell": {"name": c["cell"]}, "leakage": c["leakage"],
                  "simulation": {"engine": c["simulator"]["engine"], "engine_version": c["simulator"]["version"]},
                  "arcs": [{k: {"values": v} if k in TABLES else v for k, v in arc.items()} for arc in c["arcs"]]}
                 for c in data["cells"]]
        return {"corner": data["corner"], "grid": data["axes"], "units": data["units"],
                "provenance": data["klt"]["provenance"], "cells": cells}

    monkeypatch.setattr(add8_ext, "run_klt", run_klt)
    monkeypatch.setattr(add8_ext, "pdk_provenance", lambda pdk_dir: sidecar["pdk"])
    monkeypatch.setattr("sim.characterize.runner.klt_version", lambda: sidecar["klt_version"])
    path = add8_ext.measure(tmp_path, "local", lib=tmp_path / "three.lib", records_dir=tmp_path / "records",
                            supersedes="earlier: why")
    assert "**Supersedes**: earlier: why" in path.read_text()

    assert seen["netlists"] == [str(add8_ext.NETLISTS / f"{c['name']}.spice") for c in add8_ext.folded_cells()]
    written = json.loads(path.read_text().split("## Data")[1].split("```json")[1].split("```")[0])
    assert written["cells"] == data["cells"]
    assert written["netlist_provenance"] == data["netlist_provenance"]
    new = json.loads((tmp_path / "three.lib.provenance").read_text())
    assert written["netlist_sha256"] == add8_ext.netlist_hashes()
    assert written["raw_liberty_sha256"] == add8_ext.sha256(tmp_path / "three.lib")
    per_run = {"repo_commit", "evidence_record"}
    assert {k: v for k, v in new.items() if k not in per_run} == {k: v for k, v in sidecar.items() if k not in per_run}


#: The shape of klt's header: a block comment, then a `comment` attribute ahead of the thresholds.
KLT_LIB = """/*
 * Generated for %(cell)s.
 */
library (%(library)s) {
  comment : "Generated for %(cell)s.";
  input_threshold_pct_rise : 50;
  lu_table_template (t) {
    index_1 ("0.02, 0.05");
  }
  cell (%(cell)s) {
    area : 1;
  }
}
"""


@pytest.mark.parametrize("old, new", [
    ("input_threshold_pct_rise : 50", "input_threshold_pct_rise : 10"),
    ("0.02, 0.05", "0.022, 0.05"),
])
def test_merge_compares_the_header_after_the_comment_attribute(old, new):
    base = KLT_LIB % {"library": "base", "cell": "old"}
    added = KLT_LIB % {"library": "added", "cell": "new"}
    assert sorted(add8_ext.cell_blocks(add8_ext.merge_liberty(base, added, "both"))) == ["new", "old"]
    with pytest.raises(add8_ext.ViewError, match="different headers"):
        add8_ext.merge_liberty(base, added.replace(old, new), "both")


@pytest.mark.parametrize("stale, message", [
    ("sg13g2_nor2_1.spice", "netlist is not the one"),
    ("three_cells.lib", "is not the Liberty record"),
])
def test_stale_characterization_inputs_are_neither_merged_nor_passed(tmp_path, monkeypatch, stale, message):
    """A re-extracted netlist or an edited raw Liberty cannot be published under the old record."""
    netlists = tmp_path / "add8_ext"
    shutil.copytree(add8_ext.NETLISTS, netlists)
    with open(netlists / stale, "a") as fh:
        fh.write("\n")
    monkeypatch.setattr(add8_ext, "ROOT", tmp_path)
    monkeypatch.setattr(add8_ext, "NETLISTS", netlists)
    monkeypatch.setattr(add8_ext, "RAW_LIB", netlists / "three_cells.lib")
    monkeypatch.setattr(add8_ext, "CONFIG", add8_ext.CONFIG)
    for name in ("LIB", "LEF", "PROVENANCE"):
        monkeypatch.setattr(add8_ext, name, tmp_path / name)
    assert any(message in p for p in add8_ext.characterization_problems())
    with pytest.raises(add8_ext.ViewError, match=message):
        add8_ext.merge()
    assert not any((tmp_path / name).exists() for name in ("LIB", "LEF", "PROVENANCE"))


def test_check_and_merge_each_build_the_folded_abstracts_once(tmp_path, monkeypatch):
    build, builds = add8_ext.gen_abstracts.build, []
    monkeypatch.setattr(add8_ext.gen_abstracts, "build", lambda *a: builds.append(a) or build(*a))
    assert add8_ext.check() == []
    assert len(builds) == 1

    committed = (add8_ext.LIB, add8_ext.LEF)
    for name in ("LIB", "LEF", "PROVENANCE"):
        monkeypatch.setattr(add8_ext, name, tmp_path / name)
    monkeypatch.setattr(add8_ext, "_rel", str)  # the outputs are outside the repo
    add8_ext.merge()
    assert len(builds) == 2
    assert [(tmp_path / n).read_bytes() for n in ("LIB", "LEF")] == [p.read_bytes() for p in committed]


@pytest.mark.parametrize("ohms, grounded", [("0.001", True), ("1", True), ("1e+12", False), ("1k", False)])
def test_substrate_tie_must_be_low_impedance(ohms, grounded):
    netlist = f".GLOBAL vsubs\n.SUBCKT c A VSS\nCA A vsubs 1e-16\nRvsubs_dctie vsubs 0 {ohms}\n.ENDS c\n"
    assert (add8_ext.substrate_tie_problems("c", netlist) == []) is grounded


@pytest.mark.parametrize("name", [c["name"] for c in add8_ext.folded_cells()])
def test_characterization_inputs_hold_the_substrate_at_ground(name):
    """Issue #562: the netlists first characterized tied the shared substrate through 1e12 ohm."""
    netlist = (add8_ext.NETLISTS / f"{name}.spice").read_text()
    assert add8_ext.substrate_tie_problems(name, netlist) == []
    floating = netlist.replace("Rvsubs_dctie vsubs 0 0.001", "Rvsubs_dctie vsubs 0 1e+12")
    assert floating != netlist
    assert add8_ext.substrate_tie_problems(name, floating)


@pytest.mark.parametrize("when", ["before", "during"])
def test_a_gds_its_extraction_did_not_read_is_not_characterized(tmp_path, monkeypatch, when):
    """An edited layout under an unchanged netlist is refused before submission, and one
    edited while the job runs leaves no Liberty, sidecar or record."""
    gds = tmp_path / "gds"
    shutil.copytree(add8_ext.GDS_DIR, gds)
    monkeypatch.setattr(add8_ext, "GDS_DIR", gds)

    def edit():
        with open(gds / "sg13g2_nor2_1.gds", "ab") as fh:
            fh.write(b"\0")

    submitted = []

    def run_klt(request, *, workdir, backend, lib_path):
        submitted.append(request)
        lib_path.write_text("lib\n")
        edit()
        return {}

    monkeypatch.setattr(add8_ext, "run_klt", run_klt)
    monkeypatch.setattr(add8_ext, "pdk_provenance", lambda pdk_dir: {})
    monkeypatch.setattr(add8_ext, "build_run_data", lambda response, backend: {})
    monkeypatch.setattr(add8_ext, "build_cell_data", lambda response, cell: {})
    monkeypatch.setattr(add8_ext, "build_library_request", lambda *a, **k: {})
    if when == "before":
        edit()
        assert "sg13g2_nor2_1: the extraction read another GDS" in add8_ext.characterization_problems()
    message = "extraction read another GDS" if when == "before" else "changed while"
    with pytest.raises(add8_ext.ViewError, match=message):
        add8_ext.measure(tmp_path, "local", lib=tmp_path / "three.lib", records_dir=tmp_path / "records")
    assert len(submitted) == (when == "during")
    assert not list(tmp_path.glob("three.lib*")) and not (tmp_path / "records").exists()


@pytest.mark.parametrize("keys", [("gds", "gds_sha256", "netlist", "netlist_sha256"),
                                  ("gds", "gds_sha256"), ("netlist", "netlist_sha256"),
                                  ("tables_from",), ("layout_config",)])
def test_check_refuses_a_cell_described_by_another_cells_sources(tmp_path, monkeypatch, keys):
    """A path and its hash that agree with each other must also be the named cell's own."""
    prov = json.loads(add8_ext.PROVENANCE.read_text())
    cells = prov["cells"]
    names = ["sg13g2_nor2_1", "sg13g2_a21oi_1"]
    if keys[0] in ("tables_from", "layout_config"):
        names = ["sg13g2_nor2_1", "sg13g2_inv_1"]  # a folded and a four-cell-view cell
    first, second = (cells[n] for n in names)
    for key in keys:
        assert first[key] != second[key]
        first[key], second[key] = second[key], first[key]
    swapped = tmp_path / "swapped.provenance"
    swapped.write_text(json.dumps(prov))
    monkeypatch.setattr(add8_ext, "PROVENANCE", swapped)
    assert sorted(p.split(":")[0] for p in add8_ext.check()) == sorted(names)


CELL = {"name": "sg13g2_x", "inputs": ["B", "A"], "outputs": {"Z": "B", "Y": "!A"}}


def extract_x(root: Path, **substrate) -> Path:
    """`extract_cell` of ``CELL`` with ``root`` as the repo root; returns the output directory."""
    out = root / "sim" / "out"
    out.mkdir(parents=True, exist_ok=True)
    add8_ext.extract_cell(CELL, root / "layout" / "gds" / "sg13g2_x.gds", out, "/pdk", **substrate)
    return out


@pytest.mark.parametrize("ohms, flag", [("0", ["--substrate-tie-ohms", "0"]), (None, [])],
                         ids=["hard-tied", "as-extracted"])
def test_extract_cell_runs_one_klt_command_with_the_substrate_choice_it_is_given(
        tmp_path, monkeypatch, klt_extract, ohms, flag):
    """Inputs in the config's order, then the outputs by name, then the supplies; paths
    relative to the directory klt runs in; klt's stdout kept as the report, byte for byte."""
    monkeypatch.setattr(add8_ext, "ROOT", tmp_path)
    out = extract_x(tmp_path, substrate_tie_ohms=ohms)
    assert klt_extract.calls == [(
        ["klt", "extract", "layout/gds/sg13g2_x.gds", "--deck", "sg13g2", "--parasitics", *flag,
         "--pins", "B,A,Y,Z,VDD,VSS", "--top", "sg13g2_x", "--pdk", "sg13g2", "--pdk-root", "/pdk",
         "-o", "sim/out/sg13g2_x.spice", "--format", "json"],
        {"cwd": tmp_path, "capture_output": True, "text": True, "check": False})]
    assert (out / "sg13g2_x.extract.json").read_bytes() == klt_extract.stdout.encode()
    assert sorted(p.name for p in out.iterdir()) == ["sg13g2_x.extract.json", "sg13g2_x.spice"]


def test_extract_cell_has_no_default_substrate_choice(tmp_path, monkeypatch, klt_extract):
    """The two views differ in it on purpose, so a caller states it."""
    monkeypatch.setattr(add8_ext, "ROOT", tmp_path)
    with pytest.raises(TypeError, match="substrate_tie_ohms"):
        extract_x(tmp_path)
    assert klt_extract.calls == []


def test_a_failed_extraction_is_raised_with_klts_output_and_leaves_no_report(tmp_path, monkeypatch, klt_extract):
    monkeypatch.setattr(add8_ext, "ROOT", tmp_path)
    klt_extract.returncode, klt_extract.stdout, klt_extract.stderr = 2, "partial report\n", "deck error\n"
    with pytest.raises(add8_ext.ViewError) as raised:
        extract_x(tmp_path, substrate_tie_ohms="0")
    assert str(raised.value) == "klt extract failed on sg13g2_x: partial report\ndeck error\n"
    assert len(klt_extract.calls) == 1 and list((tmp_path / "sim" / "out").iterdir()) == []
    klt_extract.stderr = "e" * 5000
    with pytest.raises(add8_ext.ViewError) as raised:
        extract_x(tmp_path, substrate_tie_ohms=None)
    assert len(str(raised.value)) == 4000


def test_extract_hard_ties_the_substrate_of_every_folded_cell(tmp_path, monkeypatch, klt_extract, committed_command):
    """One command per cell: the one its committed report and netlist record, with the tie."""
    committed = add8_ext.NETLISTS
    gds_dir = tmp_path / add8_ext.GDS_DIR.relative_to(add8_ext.ROOT)
    netlists = tmp_path / committed.relative_to(add8_ext.ROOT)
    netlists.parent.mkdir(parents=True)
    for name, value in {"ROOT": tmp_path, "GDS_DIR": gds_dir, "NETLISTS": netlists}.items():
        monkeypatch.setattr(add8_ext, name, value)
    add8_ext.extract("/pdk")
    names = [c["name"] for c in add8_ext.folded_cells()]
    assert len(names) == 3
    assert [argv for argv, _ in klt_extract.calls] == [
        committed_command(committed, name, ["--substrate-tie-ohms", "0"], "/pdk") for name in names]
    assert all(kwargs["cwd"] == tmp_path for _, kwargs in klt_extract.calls)
    assert {p.name: p.read_text() for p in netlists.iterdir()} == {
        **{f"{name}.extract.json": klt_extract.stdout for name in names},
        **{f"{name}.spice": klt_extract.netlist for name in names}}
    reports = [json.loads((committed / f"{name}.extract.json").read_text()) for name in names]
    assert {r["parasitics"]["substrate_dc_tie"]["mode"] for r in reports} == {"hard"}


#: (cell, the directory of its report and netlist, its GDS) for each committed extraction of both add8 views.
EXTRACTIONS = [
    *((c["name"], add8_ext.NETLISTS, add8_ext.GDS_DIR / f"{c['name']}.gds") for c in add8_ext.folded_cells()),
    *((cell["name"], add8_tie.NETLISTS, gds) for cell, _, gds in add8_tie.layout_cells())]


@pytest.mark.parametrize("name, netlists, gds", EXTRACTIONS, ids=[f"{n.name}-{name}" for name, n, _ in EXTRACTIONS])
def test_report_digests_bind_each_committed_extraction_to_its_gds_and_netlist(name, netlists, gds):
    report = json.loads((netlists / f"{name}.extract.json").read_text())
    gds, netlist, other = add8_ext.sha256(gds), add8_ext.sha256(netlists / f"{name}.spice"), "0" * 64
    read, wrote = f"{name}: the extraction read another GDS", f"{name}: the netlist is not the one the extraction wrote"
    problems = add8_ext.report_digest_problems
    assert problems(name, report, gds, netlist) == []
    assert problems(name, report, other, netlist) == [read]
    assert problems(name, report, gds, other) == [wrote]
    assert problems(name, report, other, other) == [read, wrote]
    assert problems(name, report, netlist, gds) == [read, wrote]  # each digest is compared with its own field
    bare = report["netlist_sha256"].removeprefix("sha256:")
    for spelling in (bare, "sha256:" + bare):
        respelled = {**report, "netlist_sha256": spelling}
        assert problems(name, respelled, gds, netlist) == []
        assert problems(name, respelled, gds, other) == [wrote]


def test_both_views_check_all_twenty_committed_extractions():
    assert len(EXTRACTIONS) == 20 and len({(n, name) for name, n, _ in EXTRACTIONS}) == 20
    assert add8_ext.extraction_problems() == [] == add8_tie.extraction_problems()
