"""The extracted row-setback cells of issue #589 (tool-free)."""

import re

import pytest

from sim.characterize import add8_setback, add8_tie

CELLS = [f"sg13g2_{n}" for n in ("a21oi_1", "inv_1", "nand2_1", "nor2_1", "o21ai_1")]


def test_committed_evidence_agrees_with_its_sources():
    assert add8_setback.check() == []
    assert sorted(add8_setback.view_sources()) == CELLS
    assert sorted(add8_setback.cell_blocks(add8_setback.RAW_LIB.read_text())) == CELLS


def test_the_run_has_the_tie_columns_settings():
    """The grid, corner, simulator, PDK and settling window of the tie-column record."""
    data = add8_setback.record_data()
    record = re.search(r'"evidence_record": "([^"]+)"', add8_setback.Path(
        f"{add8_setback.TIE_LIB}.provenance").read_text())[1]
    text = (add8_setback.RECORDS_DIR / f"{record}.md").read_text()
    tie = add8_setback.json.loads(text.split("\n## Data\n")[1].split("```json")[1].split("```")[0])
    for key in ("axes", "corner", "pdk", "units", "backend"):
        assert data[key] == tie[key]
    assert data["klt"]["version"] == tie["klt"]["version"]
    assert {str(c["simulator"]) for c in data["cells"] + tie["cells"]} == {
        "{'engine': 'ngspice', 'version': '47'}"}
    assert data["settle_ns"] == 3.0


@pytest.mark.parametrize("name", CELLS)
def test_the_simulated_netlist_is_the_extraction_with_its_substrate_grounded(name):
    extraction = (add8_setback.NETLISTS / f"{name}.spice").read_text()
    assert (add8_setback.BENCH / f"{name}.spice").read_text() == extraction + add8_tie.SUBSTRATE_TIE


def test_o21ai_input_c_is_two_fingers_of_the_same_total_width():
    def fingers(path):
        text = re.sub(r"\n\+", "", path.read_text())
        return sorted((m[1], float(m[2])) for m in re.finditer(
            r"^X\S+ \S+ C__t\d+ .*sg13_lv_(\w+) .*?\bW=([\d.]+)U", text, re.MULTILINE))

    name = "sg13g2_o21ai_1.spice"
    assert fingers(add8_tie.NETLISTS / name) == [("nmos", 1.0), ("pmos", 0.8)]
    assert fingers(add8_setback.NETLISTS / name) == [("nmos", 0.5)] * 2 + [("pmos", 0.4)] * 2


def test_comparison_holds_every_arc_and_edge_of_every_cell():
    for cell, values in add8_setback.measurements(add8_setback.RAW_LIB.read_text()).items():
        pins = len({arc for metric, _, arc, _ in values if metric == "delay"})
        assert pins == {"sg13g2_inv_1": 1, "sg13g2_nand2_1": 2, "sg13g2_nor2_1": 2}.get(cell, 3)
        for metric in ("delay", "transition", "internal energy"):
            assert sum(k[0] == metric for k in values) == 2 * pins
    assert add8_setback.comparison().count("\n| delay | ns | `C -> Y` |") == 2


def test_another_klt_build_is_refused(monkeypatch, tmp_path):
    monkeypatch.setattr(add8_setback, "klt_version", lambda: "klt 0.0.0")
    with pytest.raises(add8_setback.ViewError, match="extract needs klt 0.10.16"):
        add8_setback.extract("/pdk")
    with pytest.raises(add8_setback.ViewError, match="characterize needs klt 0.10.4"):
        add8_setback.characterize(tmp_path)
