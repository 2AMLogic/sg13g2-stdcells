"""The extended add8 view of issue #540 (tool-free)."""

import json
from pathlib import Path

import pytest

from sim.characterize import add8_ext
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
    path = add8_ext.measure(tmp_path, lib=tmp_path / "three.lib", records_dir=tmp_path / "records")

    assert seen["netlists"] == [str(add8_ext.NETLISTS / f"{c['name']}.spice") for c in add8_ext.folded_cells()]
    written = json.loads(path.read_text().split("## Data")[1].split("```json")[1].split("```")[0])
    assert written["cells"] == data["cells"]
    assert written["netlist_provenance"] == data["netlist_provenance"]
    new = json.loads((tmp_path / "three.lib.provenance").read_text())
    per_run = {"repo_commit", "evidence_record"}
    assert {k: v for k, v in new.items() if k not in per_run} == {k: v for k, v in sidecar.items() if k not in per_run}
