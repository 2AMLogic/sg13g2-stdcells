"""The corner comparison reports exceptions and refuses views it cannot compare."""

import hashlib
import tempfile
import unittest
from pathlib import Path

from sim.characterize import compare_corners as cc
from sim.characterize.request import CellSpec, corner_block
from sim.characterize.runner import netlist_sha256


def pvt(corner):
    block = corner_block(corner)
    v, t = block["supply_v"], block["temperature_c"]
    return (f"nom_voltage : {v}; nom_temperature : {t};\n"
            f"operating_conditions ({corner}) {{ voltage : {v}; temperature : {t}; }}\n"
            f'default_operating_conditions : "{corner}";\n')


THRESHOLDS = "".join(
    f"{name} : {50 if name.startswith(('input_', 'output_')) else 20 if 'lower' in name else 80};\n"
    for name in cc.THRESHOLDS if name != "slew_derate_from_library")


def lib(rise, fall="1, 2", area="4.0", loads="0.1, 0.2"):
    table = lambda name, values: (  # noqa: E731
        f'{name} (t) {{ index_1 ("0.5"); index_2 ("{loads}"); values ( \\\n "{values}" \\\n ); }}')
    return (f"/* c */\nlibrary (l) {{ time_unit : \"1ns\"; capacitive_load_unit (1, pf);\n@PVT@" + THRESHOLDS +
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
            paths[corner].write_text(text.replace("@PVT@", pvt(corner)))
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
        swapped = (good.replace("input_net_transition", "#")
                   .replace("total_output_net_capacitance", "input_net_transition")
                   .replace("#", "total_output_net_capacitance"))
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
        _, tables, _ = cc.view_contents(cc.VIEWS["tt"], "tt")
        self.assertTrue(tables)

    def test_a_view_in_another_corners_slot_is_refused(self):
        for corner in ("ff", "ss"):
            with self.subTest(corner=corner):
                views = {**cc.VIEWS, "ff": cc.VIEWS["tt"], "ss": cc.VIEWS["tt"]}
                with self.assertRaisesRegex(cc.CompareError, "assigned to the"):
                    cc.view_contents(views[corner], corner)
        # The right group name over another corner's supply is refused too.
        texts = {"tt": lib("1, 2"), "ff": lib("0.5, 1"),
                 "ss": lib("2, 3").replace("@PVT@", pvt("ss").replace("1.08", "1.2"))}
        with self.assertRaisesRegex(cc.CompareError, "nom_voltage"):
            cc.compare(self.views(**texts))

    def test_differing_timing_type_is_refused_and_the_default_is_combinational(self):
        def typed(text, kind):
            return text.replace('related_pin : "A";', f'related_pin : "A"; timing_type : {kind};')

        with self.assertRaisesRegex(cc.CompareError, "arcs or tables differ"):
            cc.compare(self.views(tt=lib("1, 2"), ff=typed(lib("0.5, 1"), "rising_edge"),
                                  ss=lib("2, 3")))
        cc.compare(self.views(tt=lib("1, 2"), ff=typed(lib("0.5, 1"), "combinational"),
                              ss=lib("2, 3")))

    def test_values_in_the_wrong_row_are_refused(self):
        def two_slews(rows):
            text = lib("1, 2").replace('index_1 ("0.5")', 'index_1 ("0.5, 0.6")')
            return text.replace('"1, 2"', rows)

        good = two_slews('"1, 2", "3, 4"')
        cc.view_contents(self.views(tt=good)["tt"], "tt")
        for rows in ('"1", "2, 3, 4"', '"1, 2, 3", "4"', '"1, 2, 3, 4"'):
            with self.subTest(rows=rows):
                with self.assertRaisesRegex(cc.CompareError, "does not fill its axes"):
                    cc.view_contents(self.views(tt=two_slews(rows))["tt"], "tt")

    def test_other_measurement_thresholds_are_refused(self):
        good = lib("2, 3")
        changes = [(good.replace(f"{name} : {value};", f"{name} : 30;"), "thresholds differ")
                   for name, value in (("output_threshold_pct_rise", 50),
                                       ("input_threshold_pct_fall", 50),
                                       ("slew_lower_threshold_pct_rise", 20),
                                       ("slew_upper_threshold_pct_fall", 80))]
        changes += [
            (good.replace("cell (x)", "slew_derate_from_library : 0.5;\ncell (x)"),
             "thresholds differ"),
            (good.replace("output_threshold_pct_rise : 50;", ""), "is missing"),
            (good.replace("pin (Y) {", "pin (Y) { output_threshold_pct_rise : 80;"), "overrides")]
        for corner in ("ff", "ss"):
            for bad, message in changes:
                texts = {"tt": lib("1, 2"), "ff": lib("0.5, 1"), "ss": lib("2, 3"), corner: bad}
                with self.subTest(corner=corner, message=message):
                    self.assertNotEqual(bad, good)
                    with self.assertRaisesRegex(cc.CompareError, message):
                        cc.compare(self.views(**texts))

    def test_non_finite_values_are_refused(self):
        for value in ("inf", "-inf", "nan", "1e999"):
            for corner in ("tt", "ff", "ss"):
                texts = {"tt": lib("1, 2"), "ff": lib("0.5, 1"), "ss": lib("2, 3"),
                         corner: lib(f"1, {value}")}
                with self.subTest(corner=corner, value=value):
                    with self.assertRaisesRegex(cc.CompareError,
                                                rf"{corner}\.lib.*cell_rise.*non-finite"):
                        cc.compare(self.views(**texts))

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
