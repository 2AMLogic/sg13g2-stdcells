"""The corner comparison reports exceptions and refuses views it cannot compare."""

import hashlib
import tempfile
import unittest
from pathlib import Path

from sim.characterize import compare_corners as cc
from sim.characterize.request import CellSpec
from sim.characterize.runner import netlist_sha256


def lib(rise, fall="1, 2", area="4.0", loads="0.1, 0.2"):
    table = lambda name, values: (  # noqa: E731
        f'{name} (t) {{ index_1 ("0.5"); index_2 ("{loads}"); values ( \\\n "{values}" \\\n ); }}')
    return (f"/* c */\nlibrary (l) {{ time_unit : \"1ns\"; capacitive_load_unit (1, pf);\n"
            "lu_table_template (t) { variable_1 : input_net_transition; "
            "variable_2 : total_output_net_capacitance; }\n"
            f"cell (x) {{ area : {area}; pin (Y) {{ timing () {{ related_pin : \"A\"; "
            f"{table('cell_rise', rise)} {table('cell_fall', fall)} }} }} }} }}\n")


class CompareCornersTest(unittest.TestCase):
    def views(self, **texts):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        paths = {}
        for corner, text in texts.items():
            paths[corner] = Path(tmp.name) / f"{corner}.lib"
            paths[corner].write_text(text)
        return paths

    def test_ordered_views_have_no_exceptions(self):
        result = cc.compare(self.views(tt=lib("1, 2"), ff=lib("0.5, 1", "0.5, 1"),
                                       ss=lib("2, 3", "2, 3")))
        self.assertEqual(result["points"], 4)
        self.assertEqual(result["exceptions"], [])

    def test_every_violating_point_is_reported_with_its_values(self):
        # load 0.1: SS equals TT; load 0.2: FF is slower than TT.
        result = cc.compare(self.views(tt=lib("1, 2"), ff=lib("0.5, 2.5", "0.5, 1"),
                                       ss=lib("1, 3", "2, 3")))
        got = [(e["table"], e["load_pf"], e["tt"], e["ff"], e["ss"], e["failed"])
               for e in result["exceptions"]]
        self.assertEqual(got, [("cell_rise", 0.1, 1.0, 0.5, 1.0, ["SS not slower than TT"]),
                               ("cell_rise", 0.2, 2.0, 2.5, 3.0, ["FF not faster than TT"])])

    def test_differing_area_or_axes_is_refused(self):
        for bad in (lib("2, 3", area="5.0"), lib("2, 3", loads="0.1, 0.3")):
            with self.assertRaises(cc.CompareError):
                cc.compare(self.views(tt=lib("1, 2"), ff=lib("0.5, 1"), ss=bad))

    def test_other_units_or_swapped_axes_are_refused(self):
        good = lib("2, 3")
        swapped = (good.replace("input_net_transition", "@")
                   .replace("total_output_net_capacitance", "input_net_transition")
                   .replace("@", "total_output_net_capacitance"))
        for bad, message in (
                (good.replace('"1ns"', '"1ps"'), "time_unit"),
                (good.replace("(1, pf)", "(1, ff)"), "capacitive_load_unit"),
                (swapped, "variables"),
                (good.replace("lu_table_template (t)", "lu_table_template (u)"), "variables")):
            for corner in ("tt", "ff", "ss"):
                texts = {"tt": lib("1, 2"), "ff": lib("0.5, 1"), "ss": good, corner: bad}
                with self.subTest(corner=corner, message=message):
                    with self.assertRaisesRegex(cc.CompareError, message):
                        cc.compare(self.views(**texts))

    def test_committed_tt_view_passes_the_unit_and_axis_checks(self):
        _, tables = cc.view_contents(cc.VIEWS["tt"])
        self.assertTrue(tables)

    def test_netlist_hashes_resolve_relative_to_the_pdk_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "a.spice").write_bytes(b"x\n")
            cells = [CellSpec("a", ("A",), {"Y": "!A"}, "a.spice"),
                     CellSpec("b", ("A",), {"Y": "!A"}, str(Path(tmp) / "a.spice"))]
            digest = hashlib.sha256(b"x\n").hexdigest()
            self.assertEqual(netlist_sha256(cells, tmp), {"a": digest, "b": digest})


class CommittedViewsTest(unittest.TestCase):
    def test_committed_report_is_current(self):
        self.assertEqual(cc.REPORT.read_text(), cc.build_report())


if __name__ == "__main__":
    unittest.main()
