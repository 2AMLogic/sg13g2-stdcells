"""The extended add8 view of issue #540 (tool-free)."""

import pytest

from sim.characterize import add8_ext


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
