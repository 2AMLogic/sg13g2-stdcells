"""Tool-free checks on the tie-column ERC record, layout/tie-erc/ (issue #557).

CI has no klt, so these re-hash the layout and spec each committed report
names, require every report to be present, and re-read the verdicts.
"""
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
REC = ROOT / "layout" / "tie-erc"
sys.path.insert(0, str(REC))
import make_inputs as mi  # noqa: E402
import run as tie_run  # noqa: E402

JOBS = tie_run.jobs()
IDS = [j[0].relative_to(REC).as_posix() for j in JOBS]


def load(path):
    return json.loads(path.read_text())


def test_covers_17_cells_and_the_row():
    assert len(mi.CELLS) == 17
    assert len(JOBS) == 2 * (17 + 1) + 2


# RECORD.md "The abutted row": the closure record's table order, nor3_1 last
ROW_ORDER = {
    "pilot/abuttable": ["nand2_1"],
    "tie": ["inv_1", "inv_2", "inv_4", "nor2_1", "a21oi_1", "o21ai_1"],
    "tie-maze": ["nand2_2", "nand3_1", "nand4_1", "nor2_2", "a22oi_1", "and2_1", "or2_1", "or2_2", "buf_1"],
    "tie-closure": ["nor3_1"],
}


def test_the_row_is_the_closure_catalog_in_the_recorded_order():
    want = [(f"sg13g2_{c}", d) for d, cells in ROW_ORDER.items() for c in cells]
    assert list(mi.CELLS) == [c for c, _ in want]
    assert [mi.cell_gds(c) for c in mi.CELLS] == [
        ROOT / "layout" / d / "gds" / f"{c}.gds" for c, d in want]
    # one catalog: the pair sheets' cells and drawings, with nor3_1 moved to the
    # end here and left where the sheets' tiles have it there
    catalog = mi.abut.TIE_CLOSURE_CELLS
    assert mi.CELLS == dict(catalog)
    assert (list(catalog).index("sg13g2_nor3_1"), list(mi.CELLS).index("sg13g2_nor3_1")) == (11, 16)
    assert [c for c in catalog if c != "sg13g2_nor3_1"] == list(mi.CELLS)[:16]


def test_a_drawing_that_is_not_the_committed_gds_is_refused(monkeypatch):
    cell = "sg13g2_nor3_1"
    assert mi.drawn(cell)[1] == 5460
    # the committed file of the other nor3_1: a valid GDS of the same cell name
    other = ROOT / "layout" / "tie-maze" / "gds" / f"{cell}.gds"
    assert other.read_bytes() != mi.cell_gds(cell).read_bytes()
    monkeypatch.setattr(mi, "cell_gds", lambda c: other)
    with pytest.raises(SystemExit, match="is not what its config draws"):
        mi.drawn(cell)
    with pytest.raises(SystemExit, match="is not what its config draws"):
        mi.generate()


def test_no_report_missing_or_stray():
    on_disk = {p for d in ("default", "asserted", "controls") for p in (REC / d).glob("*.json")}
    assert on_disk == {j[0] for j in JOBS}


def test_generated_inputs_are_fresh():
    assert mi.stale(mi.generate()) == []


@pytest.mark.parametrize("rep,gds,spec,top", JOBS, ids=IDS)
def test_report_hashes_its_committed_layout_and_spec(rep, gds, spec, top, monkeypatch):
    monkeypatch.chdir(ROOT)  # reports name paths relative to the repo root
    assert tie_run.run_erc.binding_problems(load(rep), gds, spec) == []


def test_stale_hash_is_reported(monkeypatch):
    monkeypatch.chdir(ROOT)
    rep, gds, spec, _ = JOBS[0]
    doc = load(rep)
    doc["provenance"]["input"]["content_hash"] = "sha256:0"
    doc["provenance"]["spec"]["content_hash"] = "sha256:0"
    assert len(tie_run.run_erc.binding_problems(doc, gds, spec)) == 2


def test_asserted_verdicts_and_controls():
    assert tie_run.verdict_problems({j[0]: load(j[0]) for j in JOBS}) == []


@pytest.mark.parametrize("name", [*mi.CELLS, mi.ROW])
def test_default_spec_result_is_as_recorded(name):
    doc = load(REC / "default" / f"{name}.json")
    assert doc["erc_status"] == "violations"
    assert [(n, m) for n, m, _ in tie_run.run_erc.supply_islands(doc)] == [("VDD", 1), ("VSS", 1)]
    (finding,) = doc["erc_findings"]
    assert (finding["rule"], finding["net"]) == ("erc.missing_tie", "VSS")
    assert (finding["bbox"]["bottom"], finding["bbox"]["top"]) == (3360, 3440)
