"""Tests for layout/gen_abstracts.py: the LEF abstract and the Liberty areas it
derives from the config and the committed GDS, the geometry check that ties a
port to its net's metal (and fails a shifted one), the `--check` exit codes,
and the pin-access record the committed LEF is backed by. Stdlib only."""
import contextlib
import hashlib
import io
import json
import pathlib
import re
import shutil
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

LAYOUT = pathlib.Path(__file__).resolve().parents[1]
ROOT = LAYOUT.parent
sys.path.insert(0, str(LAYOUT))
import gen_abstracts as ga  # noqa: E402
import gen_layouts as gl  # noqa: E402

CONFIG = LAYOUT / "example_config.json"
GDS = LAYOUT / "gds"
LEF = ROOT / "views" / "sg13g2_stdcells.lef"
LIB = ROOT / "views" / "sg13g2_stdcells_tt_1p20v_25c.lib"
CFG = ga._load_config(CONFIG)
CELLS = {c["name"]: c for c in CFG["cells"]}
STREAMS = {name: ga.read_stream(GDS / f"{name}.gds") for name in CELLS}
LAYERS = {k: tuple(v) for k, v in CFG["layout"]["layers"].items()}
# Placement outlines in nm (the issue's verified baseline).
OUTLINES = {"sg13g2_inv_1": (1260, 3360), "sg13g2_inv_2": (1680, 3360),
            "sg13g2_inv_4": (2520, 3360), "sg13g2_nand2_1": (1680, 3360)}
AREAS = {"sg13g2_inv_1": "4.2336", "sg13g2_inv_2": "5.6448",
         "sg13g2_inv_4": "8.4672", "sg13g2_nand2_1": "5.6448"}
PIN_OF = {name: ga._expected_pins(CFG, cell) for name, cell in CELLS.items()}


def run(*args):
    """The CLI in-process: a .returncode / .stdout / .stderr result."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = ga.main(list(args))
    return types.SimpleNamespace(returncode=rc, stdout=out.getvalue(), stderr=err.getvalue())


def shift_port(text, macro, pin, dx=0, dy=0, which=0):
    """`text` with the `which`-th RECT of MACRO `macro`'s PIN `pin` moved by (dx, dy) nm."""
    lines, in_macro, in_pin, seen = text.split("\n"), False, False, 0
    for n, line in enumerate(lines):
        s = line.strip()
        if s.startswith("MACRO "):
            in_macro = s == f"MACRO {macro}"
        elif in_macro and s == f"PIN {pin}":
            in_pin = True
        elif in_macro and in_pin and s == f"END {pin}":
            in_pin = False
        elif in_macro and in_pin and s.startswith("RECT"):
            if seen == which:
                x0, y0, x1, y1 = (int(ga._to_nm(v)) for v in re.findall(r"-?\d+(?:\.\d+)?", s))
                lines[n] = (f"        RECT {ga._um(x0 + dx)} {ga._um(y0 + dy)} "
                            f"{ga._um(x1 + dx)} {ga._um(y1 + dy)} ;")
                return "\n".join(lines)
            seen += 1
    raise AssertionError(f"RECT {which} of PIN {pin} in MACRO {macro} not found")


def synth_stream(name, shapes, labels):
    """A Stream written through gen_layouts' own GDS writer: `shapes` are
    (layer, x0, y0, x1, y1), `labels` are (layer, x, y, text), all in nm."""
    s = gl.Shapes()
    for layer, x0, y0, x1, y1 in shapes:
        s.box(layer, x0, y0, x1, y1)
    for layer, x, y, text in labels:
        s.labels.append((layer, x, y, text))
    with tempfile.TemporaryDirectory() as d:
        path = pathlib.Path(d) / f"{name}.gds"
        path.write_bytes(gl.gds_bytes(name, s, LAYERS))
        return ga.read_stream(path)


# A one-site cell with both rails and both taps: the minimum a stream needs.
RAILS = [("metal1", 0, -80, 420, 80), ("metal1", 0, 3280, 420, 3440),
         ("metal1", 100, -80, 320, 80), ("metal1", 100, 3280, 320, 3440)]
RAIL_LABELS = [("metal1_label", 210, 0, "VSS"), ("metal1_label", 210, 3360, "VDD")]
GATE = [("metal1", 340, 1860, 500, 2130), ("cont", 400, 1860, 560, 2020),
        ("gatpoly", 330, 1790, 695, 2090)]


class CommittedLef(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = LEF.read_text()
        cls.lef = ga.parse_lef(cls.text)
        cls.generated, cls.areas = ga.build(CFG, GDS)

    def test_regenerating_from_the_streams_is_byte_identical(self):
        self.assertEqual(self.generated, self.text)
        self.assertEqual(self.areas, AREAS)
        self.assertEqual(ga.check_geometry(self.lef, CFG, STREAMS), [])

    def test_site_is_the_gate_pitch_by_the_row_height(self):
        site = self.lef["site"]
        self.assertEqual(site, {"name": ga.SITE_NAME,
                                "size": (CFG["layout"]["gate_pitch_nm"], CFG["layout"]["row_height_nm"])})

    def test_one_macro_per_configured_cell_with_the_placement_outline(self):
        self.assertEqual(sorted(self.lef["macros"]), sorted(OUTLINES))
        for name, mac in self.lef["macros"].items():
            with self.subTest(cell=name):
                self.assertEqual(mac["size"], OUTLINES[name])
                self.assertEqual(mac["size"][0] % CFG["layout"]["gate_pitch_nm"], 0)
                self.assertEqual(mac["site"], ga.SITE_NAME)
                self.assertEqual((mac["class"], mac["foreign"]), ("CORE", name))
                self.assertEqual(mac["symmetry"], ["X", "Y"])
                self.assertIn(f"MACRO {name}\n  CLASS CORE ;\n  ORIGIN 0 0 ;\n  FOREIGN {name} 0 0 ;", self.text)

    def test_pins_follow_the_config(self):
        for name, cell in CELLS.items():
            mac = self.lef["macros"][name]
            self.assertEqual(set(mac["pins"]), set(PIN_OF[name]))
            for pin, (direction, use) in PIN_OF[name].items():
                self.assertEqual((mac["pins"][pin]["direction"], mac["pins"][pin]["use"]), (direction, use))
        for supply, use in (("VDD", "POWER"), ("VSS", "GROUND")):
            self.assertIn(f"  PIN {supply}\n    DIRECTION INOUT ;\n    USE {use} ;\n    SHAPE ABUTMENT ;\n    PORT\n"
                          f"      LAYER Metal1 ;\n", self.text)
        for name, (width, height) in OUTLINES.items():
            block = self.text.split(f"MACRO {name}\n", 1)[1].split("\nEND ", 1)[0]
            self.assertIn(f"        RECT 0 {ga._um(height - 80)} {ga._um(width)} {ga._um(height + 80)} ;",
                          block.split("  PIN VDD\n", 1)[1].split("  END VDD", 1)[0])
            self.assertIn(f"        RECT 0 -0.08 {ga._um(width)} 0.08 ;",
                          block.split("  PIN VSS\n", 1)[1].split("  END VSS", 1)[0])
        self.assertEqual(self.text.count("    SHAPE ABUTMENT ;"), 2 * len(OUTLINES))

    def test_every_port_is_exactly_its_labelled_net_metal(self):
        for name, stream in STREAMS.items():
            nets, metal1 = ga._nets(stream, LAYERS)
            self.assertEqual(set(nets), set(PIN_OF[name]))
            for pin, p in self.lef["macros"][name]["pins"].items():
                rects = [r for _, r in p["rects"]]
                self.assertTrue(all(layer == ga.METAL1_LEF for layer, _ in p["rects"]))
                self.assertEqual(rects, ga._decompose(nets[pin]))
                for r in rects:
                    self.assertTrue(ga._covered(r, nets[pin]), (name, pin, r))
                for r in nets[pin]:
                    self.assertTrue(ga._covered(r, rects), (name, pin, r))

    def test_obs_protects_internal_metal_and_clears_the_ports(self):
        # The nand2's series-stack node: a Metal1 stub no label touches.
        self.assertEqual([r for _, r in self.lef["macros"]["sg13g2_nand2_1"]["obs"]], [(760, 480, 920, 1320)])
        for name in ("sg13g2_inv_1", "sg13g2_inv_2", "sg13g2_inv_4"):
            self.assertEqual(self.lef["macros"][name]["obs"], [])
        self.assertEqual(self.text.count("  OBS\n"), 1)


class Connectivity(unittest.TestCase):
    """Net attribution follows the conductor stack, not bare overlap."""

    def test_a_metal1_crossing_over_poly_is_not_a_contact(self):
        # sg13g2_inv_4: the VSS stub of column 2 runs over the gate bridge.
        nets, _ = ga._nets(STREAMS["sg13g2_inv_4"], LAYERS)
        self.assertEqual(set(nets), {"A", "Y", "VSS", "VDD"})
        self.assertIn((1180, -80, 1340, 730), nets["VSS"])
        self.assertNotIn((1180, -80, 1340, 730), nets["A"])
        self.assertIn((565, 200, 1955, 330), [b[2:] for b in STREAMS["sg13g2_inv_4"].boxes if b[:2] == (5, 0)])

    def test_two_gate_pads_on_one_poly_net_are_one_net(self):
        shapes = RAILS + GATE + [("gatpoly", 665, 1790, 1030, 2090), ("cont", 770, 1860, 930, 2020),
                                 ("metal1", 710, 1860, 870, 2130)]
        nets, metal1 = ga._nets(synth_stream("x", shapes, RAIL_LABELS + [("metal1_label", 420, 2100, "A")]), LAYERS)
        self.assertEqual(nets["A"], [(340, 1860, 500, 2130), (710, 1860, 870, 2130)])
        self.assertEqual(set(nets), {"A", "VSS", "VDD"})

    def test_unlabelled_metal_is_internal_and_a_two_label_component_is_refused(self):
        shapes = RAILS + GATE + [("metal1", 710, 1860, 870, 2130)]
        nets, metal1 = ga._nets(synth_stream("x", shapes, RAIL_LABELS + [("metal1_label", 420, 2100, "A")]), LAYERS)
        self.assertEqual(sorted(nets), ["A", "VDD", "VSS"])
        self.assertEqual(len(metal1), 6)
        with self.assertRaisesRegex(ga.AbstractError, "carries the labels 'A', 'B'"):
            ga._nets(synth_stream("x", shapes, RAIL_LABELS + [("metal1_label", 420, 2100, "A"),
                                                               ("metal1_label", 420, 2000, "B")]), LAYERS)
        with self.assertRaisesRegex(ga.AbstractError, "label 'Z' at \\(420, 1000\\) nm is not on Metal1"):
            ga._nets(synth_stream("x", shapes, RAIL_LABELS + [("metal1_label", 420, 2100, "A"),
                                                               ("metal1_label", 420, 1000, "Z")]), LAYERS)

    def test_a_second_routing_layer_is_refused_by_name(self):
        # spec 0004, requirement 6: a cell drawing Metal2 needs its obstruction
        # published first; the abstract must not silently omit it.
        config = {**CFG, "layout": {**CFG["layout"], "layers": {**CFG["layout"]["layers"], "metal2": [49, 0]}}}
        with self.assertRaisesRegex(ga.AbstractError, "layout.layers names metal2, which this abstract does not cover"):
            ga.build(config, GDS)
        self.assertEqual(ga.build(CFG, GDS)[0], LEF.read_text())
        extra = ga.Stream(STREAMS["sg13g2_inv_1"].boxes + [(49, 0, 100, 1000, 900, 1160)],
                          STREAMS["sg13g2_inv_1"].texts, "sg13g2_inv_1")
        findings = ga.check_geometry(ga.parse_lef(LEF.read_text()), CFG, {**STREAMS, "sg13g2_inv_1": extra})
        self.assertEqual(findings, ["MACRO sg13g2_inv_1: the stream draws layer(s) [(49, 0)] that layout.layers "
                                    "does not name"])
        with tempfile.TemporaryDirectory() as d:
            for cell in CELLS:
                shutil.copy(GDS / f"{cell}.gds", pathlib.Path(d) / f"{cell}.gds")
            shapes = gl.Shapes()
            shapes.box("metal2", 100, 1000, 900, 1160)
            shapes.labels.append(("metal1_label", 210, 0, "VSS"))
            (pathlib.Path(d) / "sg13g2_inv_1.gds").write_bytes(
                gl.gds_bytes("sg13g2_inv_1", shapes, {**LAYERS, "metal2": (49, 0)}))
            with self.assertRaisesRegex(ga.AbstractError, r"sg13g2_inv_1: draws layer\(s\) \[\(49, 0\)\]"):
                ga.build(CFG, pathlib.Path(d))

    def test_outline_refuses_rails_off_the_row_or_off_the_site_grid(self):
        s, nets = STREAMS["sg13g2_inv_1"], {"VSS": [(0, -80, 1260, 80)], "VDD": [(0, 3280, 1260, 3440)]}
        self.assertEqual(ga.cell_outline(s, nets, 3360, 420, "VSS", "VDD"), (1260, 3360))
        with self.assertRaisesRegex(ga.AbstractError, "width 1250 nm is not a multiple of the 420 nm site"):
            ga.cell_outline(s, {"VSS": [(0, -80, 1250, 80)], "VDD": [(0, 3280, 1250, 3440)]}, 3360, 420, "VSS", "VDD")
        with self.assertRaisesRegex(ga.AbstractError, "net VDD has no rail centred on y = 3360 nm"):
            ga.cell_outline(s, {"VSS": [(0, -80, 1260, 80)], "VDD": [(0, 3200, 1260, 3360)]}, 3360, 420, "VSS", "VDD")
        with self.assertRaisesRegex(ga.AbstractError, "disagree on the placement width"):
            ga.cell_outline(s, {"VSS": [(0, -80, 1260, 80)], "VDD": [(0, 3280, 1680, 3440)]}, 3360, 420, "VSS", "VDD")
        with self.assertRaisesRegex(ga.AbstractError, "supply net VSS has no labelled Metal1"):
            ga.cell_outline(s, {"VDD": [(0, 3280, 1260, 3440)]}, 3360, 420, "VSS", "VDD")


class ShiftedPort(unittest.TestCase):
    """The negative test of the acceptance criteria: a port moved off its net
    fails the geometry check, also when it lands on another net's metal."""

    @classmethod
    def setUpClass(cls):
        cls.text = LEF.read_text()

    def findings(self, text):
        return ga.check_geometry(ga.parse_lef(text), CFG, STREAMS)

    def test_port_shifted_on_to_another_nets_metal_fails(self):
        # inv_1 PIN A's lower band (340..560, 1860..2020) moved up 1000 nm: it now
        # lies inside the VDD stub (340..500, 2310..3440).
        moved = shift_port(self.text, "sg13g2_inv_1", "A", dy=1000, which=0)
        self.assertIn("RECT 0.34 2.86 0.56 3.02 ;", moved)
        findings = self.findings(moved)
        self.assertIn("MACRO sg13g2_inv_1: PIN A port (340, 2860, 560, 3020) nm is not covered by the Metal1 "
                      "of net A", findings)
        # and the metal the port left is now unprotected
        self.assertIn("MACRO sg13g2_inv_1: Metal1 at (340, 1860, 500, 2130) nm is neither a port nor obstructed",
                      findings)
        self.assertTrue(all(f.startswith("MACRO sg13g2_inv_1: ") for f in findings), findings)

    def test_port_shifted_on_to_a_neighbouring_nets_pad_fails(self):
        # nand2 PIN B's band moved left 840 nm on to PIN A's pad.
        moved = shift_port(self.text, "sg13g2_nand2_1", "B", dx=-840, which=1)
        findings = self.findings(moved)
        self.assertIn("MACRO sg13g2_nand2_1: PIN B port (340, 2020, 500, 2130) nm is not covered by the Metal1 "
                      "of net B", findings)
        self.assertIn("MACRO sg13g2_nand2_1: Metal1 at (1180, 1860, 1340, 2130) nm is neither a port nor obstructed",
                      findings)
        self.assertEqual(len(findings), 2, findings)

    def test_port_shifted_on_to_empty_space_fails(self):
        moved = shift_port(self.text, "sg13g2_inv_1", "Y", dy=-500, which=0)
        findings = self.findings(moved)
        self.assertIn("MACRO sg13g2_inv_1: PIN Y port (760, 70, 920, 2310) nm is not covered by the Metal1 of "
                      "net Y", findings)
        self.assertIn("MACRO sg13g2_inv_1: Metal1 at (760, 1010, 920, 2810) nm is neither a port nor obstructed",
                      findings)
        self.assertEqual(len(findings), 2, findings)

    def test_unshifted_text_passes(self):
        self.assertEqual(self.findings(shift_port(self.text, "sg13g2_inv_1", "A")), [])

    def test_obs_overlapping_a_port_fails(self):
        moved = self.text.replace("      RECT 0.76 0.48 0.92 1.32 ;\n", "      RECT 0.76 1.6 0.92 1.8 ;\n")
        findings = self.findings(moved)
        self.assertEqual(sorted(set(findings)), [
            "MACRO sg13g2_nand2_1: Metal1 at (760, 480, 920, 1320) nm is neither a port nor obstructed",
            "MACRO sg13g2_nand2_1: OBS (760, 1600, 920, 1800) nm overlaps the port of PIN Y"])
        # it overlaps two of PIN Y's rectangles, so the overlap is reported twice
        self.assertEqual(len(findings), 3, findings)

    def test_dropping_the_obs_leaves_metal_unprotected(self):
        moved = re.sub(r"  OBS\n    LAYER Metal1 ;\n      RECT [^\n]*\n  END\n", "", self.text)
        self.assertNotIn("OBS", moved)
        self.assertEqual(self.findings(moved), ["MACRO sg13g2_nand2_1: Metal1 at (760, 480, 920, 1320) nm is "
                                                 "neither a port nor obstructed"])

    def test_wrong_size_site_direction_or_pin_set_is_a_finding(self):
        moved = self.text.replace("SIZE 1.26 BY 3.36 ;\n  SYMMETRY", "SIZE 1.68 BY 3.36 ;\n  SYMMETRY")
        self.assertIn("MACRO sg13g2_inv_1: SIZE (1680, 3360) nm but the rails outline 1260 x 3360 nm",
                      self.findings(moved))
        moved = self.text.replace("  PIN A\n    DIRECTION INPUT ;", "  PIN A\n    DIRECTION OUTPUT ;", 1)
        self.assertIn("MACRO sg13g2_inv_1: PIN A is OUTPUT/SIGNAL, the config says INPUT/SIGNAL", self.findings(moved))
        moved = self.text.replace("  SITE CoreSite ;\n  PIN A", "  SITE Elsewhere ;\n  PIN A", 1)
        self.assertIn("MACRO sg13g2_inv_1: SITE 'Elsewhere', not 'CoreSite'", self.findings(moved))
        moved = self.text.replace("SIZE 0.42 BY 3.36 ;", "SIZE 0.48 BY 3.36 ;")
        self.assertIn("SITE CoreSite of size 420 x 3360 nm is missing or differs", self.findings(moved))
        moved = re.sub(r"  PIN VSS\n.*?  END VSS\n", "", self.text, count=1, flags=re.S)
        self.assertIn("MACRO sg13g2_inv_1: PIN VSS is missing", self.findings(moved))
        moved = re.sub(r"MACRO sg13g2_inv_2\n.*?END sg13g2_inv_2\n", "", self.text, count=1, flags=re.S)
        self.assertIn("MACRO sg13g2_inv_2 is missing", self.findings(moved))
        moved = self.text + "MACRO sg13g2_extra\n  CLASS CORE ;\nEND sg13g2_extra\n"
        self.assertIn("MACRO sg13g2_extra is not a configured cell", self.findings(moved))
        other = {**CFG, "cells": [{**CELLS["sg13g2_inv_1"], "outputs": {"Z": "!A"}}]}
        findings = ga.check_geometry(ga.parse_lef(self.text), other, STREAMS)
        self.assertIn("MACRO sg13g2_inv_1: PIN Y is not a pin of the cell", findings)
        self.assertIn("MACRO sg13g2_inv_1: PIN Z is missing", findings)


class LibertyAreas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = LIB.read_text()
        cls.areas = {k: v[0] for k, v in ga.liberty_areas(cls.lib).items()}

    def test_exactly_one_placement_area_per_cell_matching_the_lef(self):
        lef = ga.parse_lef(LEF.read_text())
        self.assertEqual(ga.liberty_areas(self.lib), {name: [a] for name, a in AREAS.items()})
        for name, area in self.areas.items():
            self.assertEqual(area, ga.area_string(*lef["macros"][name]["size"]))
            self.assertEqual(area, ga.area_string(*OUTLINES[name]))

    def test_areas_are_the_first_attribute_of_their_cell_group(self):
        for name in AREAS:
            m = re.search(rf"^  cell \({name}\) {{\n(    [^\n]*)\n", self.lib, re.M)
            self.assertEqual(m.group(1), f"    area : {AREAS[name]};")

    def test_stripping_the_areas_leaves_the_rest_and_reapplying_reproduces_the_view(self):
        stripped = ga.strip_areas(self.lib)
        self.assertEqual(ga.liberty_areas(stripped), {})
        self.assertEqual(ga.apply_areas(stripped, self.areas), self.lib)
        self.assertEqual(ga.apply_areas(self.lib, self.areas), self.lib)
        committed, strip = self.lib.split("\n"), stripped.split("\n")
        self.assertEqual(len(committed), len(strip) + 4)
        self.assertEqual([l for l in committed if l.startswith("    area")],
                         [f"    area : {a};" for a in (AREAS["sg13g2_inv_1"], AREAS["sg13g2_inv_2"],
                                                       AREAS["sg13g2_inv_4"], AREAS["sg13g2_nand2_1"])])
        # The timing tables: the stripped view is the committed one minus those lines, in order.
        it = iter(strip)
        self.assertTrue(all(any(l == s for s in it) for l in committed if not l.startswith("    area")))

    def test_apply_areas_replaces_in_place_and_leaves_the_rest_alone(self):
        lib = ('library (x) {\n  cell (a) {\n    area : 1.0;\n    foo : 1;\n    pin (A) {\n      area : 9;\n'
               '    }\n    area : 1.5;\n  }\n  cell (b) {\n    area : 7;\n    foo : 2;\n  }\n}\n')
        out = ga.apply_areas(lib, {"a": "4.2336"})
        self.assertEqual(out, ('library (x) {\n  cell (a) {\n    area : 4.2336;\n    foo : 1;\n    pin (A) {\n      area : 9;\n'
                               '    }\n  }\n  cell (b) {\n    area : 7;\n    foo : 2;\n  }\n}\n'))
        self.assertEqual(ga.liberty_areas(out), {"a": ["4.2336"], "b": ["7"]})
        self.assertEqual(ga.liberty_cells(out), {"a", "b"})
        # a cell outside the config keeps its area even in the committed view's shape
        view = ga.apply_areas(LIB.read_text(), {k: v[0] for k, v in ga.liberty_areas(LIB.read_text()).items()
                                                 if k == "sg13g2_inv_1"})
        self.assertEqual(ga.liberty_areas(view)["sg13g2_inv_2"], ["5.6448"])

    def test_brace_depth_ignores_comments_and_strings(self):
        lib = ('/* { }} */\nlibrary (x) {\n  comment : "a { b }";\n  cell (a) {\n    /* } */ foo : 1;\n'
               '    area : 2;\n  }\n}\n')
        self.assertEqual(ga.liberty_cells(lib), {"a"})
        self.assertEqual(ga.liberty_areas(lib), {"a": ["2"]})
        out = ga.apply_areas(lib, {"a": "3"})
        self.assertEqual(out.split("\n")[4], "    area : 3;")
        self.assertNotIn("area : 2", out)

    def test_repeated_cell_groups_are_read_together_and_rewritten_each(self):
        lib = ('library (x) {\n  cell (a) {\n    area : 1;\n  }\n  cell (a) {\n    area : 2;\n  }\n'
               '  cell (b) {\n    area : 3;\n  }\n}\n')
        self.assertEqual(ga.liberty_cells(lib), {"a", "b"})
        self.assertEqual(ga.liberty_areas(lib), {"a": ["1", "2"], "b": ["3"]})
        self.assertEqual(ga.apply_areas(lib, {"a": "9"}),
                         'library (x) {\n  cell (a) {\n    area : 9;\n  }\n  cell (a) {\n    area : 9;\n  }\n'
                         '  cell (b) {\n    area : 3;\n  }\n}\n')
        self.assertEqual(ga.strip_areas(lib, ["b"]),
                         'library (x) {\n  cell (a) {\n    area : 1;\n  }\n  cell (a) {\n    area : 2;\n  }\n'
                         '  cell (b) {\n  }\n}\n')
        self.assertEqual(ga.strip_areas(lib), 'library (x) {\n  cell (a) {\n  }\n  cell (a) {\n  }\n  cell (b) {\n  }\n}\n')

    def test_the_freshness_check_walks_the_liberty_braces_once(self):
        # The names, the areas and the canonical rewrite come from one scan of the view.
        with patch.object(ga, "_line_depths", side_effect=ga._line_depths) as walk:
            self.assertEqual(ga.check(CFG, GDS, LEF, LIB), [])
        self.assertEqual(walk.call_count, 1)
        self.assertEqual(walk.call_args.args[0], LIB.read_text().split("\n"))

    def test_area_string(self):
        self.assertEqual([ga.area_string(*d) for d in ((1260, 3360), (420, 3360), (1000, 1000), (4000, 1000),
                                                        (210, 100), (1, 1))],
                         ["4.2336", "1.4112", "1", "4", "0.021", "0.000001"])


class Geometry(unittest.TestCase):
    def test_gds_real8_and_records(self):
        data = (GDS / "sg13g2_inv_1.gds").read_bytes()
        units = [body for rtype, body in ga._records(data) if rtype == ga._UNITS][0]
        self.assertAlmostEqual(ga._gds_real8(units[:8]), 1e-3, places=12)
        self.assertAlmostEqual(ga._gds_real8(units[8:]), 1e-9, places=15)
        self.assertEqual(ga._gds_real8(bytes([0x80]) + bytes(7)), 0.0)
        self.assertEqual(ga._gds_real8(bytes([0x41]) + bytes(7)), 0.0)    # zero mantissa, any exponent

    def test_stream_reads_the_drawn_boxes_and_labels_in_nm(self):
        s = STREAMS["sg13g2_inv_1"]
        self.assertEqual(s.name, "sg13g2_inv_1")
        self.assertIn((8, 0, 0, -80, 1260, 80), s.boxes)
        self.assertEqual(sorted(t[4] for t in s.texts), ["A", "VDD", "VSS", "Y"])
        self.assertEqual({(t[0], t[1]) for t in s.texts}, {(8, 25)})

    def test_malformed_streams_are_refused(self):
        with tempfile.TemporaryDirectory() as d:
            bad = pathlib.Path(d) / "bad.gds"
            bad.write_bytes(b"\x00\x06\x00\x02\x00\x00\x00\x04")
            with self.assertRaises(ValueError):
                ga.read_stream(bad)
            bad.write_bytes((GDS / "sg13g2_inv_1.gds").read_bytes()[:-3])
            with self.assertRaises(ValueError):
                ga.read_stream(bad)
            with self.assertRaises(OSError):
                ga.read_stream(pathlib.Path(d) / "none.gds")

    def test_decompose_area_and_coverage(self):
        l = [(340, 1860, 500, 2130), (340, 1860, 560, 2020)]
        self.assertEqual(ga._decompose(l), [(340, 1860, 560, 2020), (340, 2020, 500, 2130)])
        self.assertEqual(ga._area(l), 220 * 160 + 160 * 110)
        self.assertEqual(ga._decompose([(760, 570, 920, 1170), (760, 1010, 920, 2810)]), [(760, 570, 920, 2810)])
        self.assertEqual(ga._decompose([(0, 0, 10, 10), (20, 0, 30, 10)]), [(0, 0, 10, 10), (20, 0, 30, 10)])
        self.assertTrue(ga._covered((340, 1860, 560, 2020), l))
        self.assertFalse(ga._covered((340, 1860, 560, 2130), l))
        self.assertFalse(ga._covered((0, 0, 1, 1), [(1, 0, 2, 1)]))     # touching is not covering

    def test_um(self):
        self.assertEqual([ga._um(v) for v in (0, -80, 500, 1260, 3360, 5)], ["0", "-0.08", "0.5", "1.26", "3.36", "0.005"])
        with self.assertRaises(ValueError):
            ga._to_nm("0.0005")


class Cli(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self._tmp.name)
        shutil.copytree(ROOT / "views", self.dir / "views")
        self.out = self.dir / "views"
        self.lib = self.out / "sg13g2_stdcells_tt_1p20v_25c.lib"
        self.lef = self.out / "sg13g2_stdcells.lef"

    def tearDown(self):
        self._tmp.cleanup()

    def snapshot(self):
        return {p.name: p.read_bytes() for p in self.out.iterdir() if p.name.startswith("sg13g2_stdcells")}

    def check(self):
        return run("--config", str(CONFIG), "--out", str(self.out), "--lib", str(self.lib), "--check")

    def test_check_passes_on_the_committed_views(self):
        r = self.check()
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertIn("are fresh", r.stdout)

    def test_check_leaves_files_untouched_and_fails_on_missing_or_stale(self):
        self.lef.unlink()
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn(f"missing: {self.lef}", r.stderr)
        self.lef.write_text("MACRO nothing\nEND nothing\n")
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn(f"stale: {self.lef} differs from the abstract regenerated from the GDS", r.stderr)
        self.lef.write_text(LEF.read_text())
        self.lib.unlink()
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn(f"missing: {self.lib}", r.stderr)
        self.assertEqual(sorted(self.snapshot()), [
            "sg13g2_stdcells.lef",
            "sg13g2_stdcells_add8_ext.lef",
            "sg13g2_stdcells_add8_ext_tt_1p20v_25c.lib",
            "sg13g2_stdcells_add8_ext_tt_1p20v_25c.lib.provenance",
            "sg13g2_stdcells_add8_own_tt_1p20v_25c.lib",
            "sg13g2_stdcells_add8_own_tt_1p20v_25c.lib.provenance",
            "sg13g2_stdcells_add8_tie.lef",
            "sg13g2_stdcells_add8_tie_tt_1p20v_25c.lib",
            "sg13g2_stdcells_add8_tie_tt_1p20v_25c.lib.provenance",
            "sg13g2_stdcells_ff_1p32v_m40c.lib",
            "sg13g2_stdcells_ff_1p32v_m40c.lib.provenance",
            "sg13g2_stdcells_ss_1p08v_125c.lib",
            "sg13g2_stdcells_ss_1p08v_125c.lib.provenance",
            "sg13g2_stdcells_tt_1p20v_25c.lib.provenance",
        ])

    def test_check_fails_on_missing_wrong_or_misplaced_areas_without_writing(self):
        lib = self.lib.read_text()
        self.lib.write_text(ga.strip_areas(lib))
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("cell sg13g2_inv_1 carries no area, the layout's placement area is 4.2336", r.stderr)
        self.assertIn("cell sg13g2_nand2_1 carries no area, the layout's placement area is 5.6448", r.stderr)
        before = self.snapshot()
        self.lib.write_text(lib.replace("area : 4.2336;", "area : 4.2337;"))
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("cell sg13g2_inv_1 area is 4.2337, the layout's placement area is 4.2336", r.stderr)
        self.lib.write_text(lib.replace("    area : 4.2336;\n", "").replace(
            "    cell_leakage_power : 41.4199;", "    cell_leakage_power : 41.4199;\n    area : 4.2336;"))
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("an area is misplaced", r.stderr)
        self.lib.write_text(lib.replace("    area : 4.2336;\n", "    area : 4.2336;\n    area : 4.2336;\n"))
        self.assertIn("cell sg13g2_inv_1 carries 2 areas (4.2336, 4.2336)", self.check().stderr)
        self.assertEqual(self.snapshot()["sg13g2_stdcells.lef"], before["sg13g2_stdcells.lef"])

    def test_write_mode_regenerates_the_views_and_is_idempotent(self):
        self.lef.unlink()
        self.lib.write_text(ga.strip_areas(LIB.read_text()))
        r = run("--config", str(CONFIG), "--out", str(self.out), "--lib", str(self.lib))
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertIn("wrote", r.stdout)
        self.assertEqual(self.snapshot()["sg13g2_stdcells.lef"], LEF.read_bytes())
        self.assertEqual(self.lib.read_text(), LIB.read_text())
        self.assertEqual(run("--config", str(CONFIG), "--out", str(self.out), "--lib", str(self.lib)).returncode, 0)
        self.assertEqual(self.lib.read_text(), LIB.read_text())
        self.assertEqual(self.check().returncode, 0)

    def test_invalid_inputs_exit_2_and_place_failures_exit_3_without_writing(self):
        before = self.snapshot()
        bad = self.dir / "bad.json"
        bad.write_text("{ not json")
        self.assertEqual(run("--config", str(bad), "--out", str(self.out), "--lib", str(self.lib)).returncode, 2)
        bad.write_text(json.dumps({**CFG, "layout": {**CFG["layout"], "gate_pitch_nm": 0}}))
        cli = ("--config", str(bad), "--gds", str(GDS), "--out", str(self.out), "--lib", str(self.lib))
        r = run(*cli)
        self.assertEqual(r.returncode, 2)
        self.assertIn("layout.gate_pitch_nm", r.stderr)
        bad.write_text(json.dumps({**CFG, "cells": [{**CELLS["sg13g2_inv_1"], "name": "sg13g2_none"}]}))
        r = run(*cli)
        self.assertEqual(r.returncode, 2)
        self.assertIn("GDS of cell 'sg13g2_none' is missing", r.stderr)
        bad.write_text(json.dumps(CFG))
        with patch.object(ga, "lef_text", side_effect=ga.AbstractError("cell 'x': pin 'A' has no labelled Metal1")):
            r = run(*cli)
        self.assertEqual(r.returncode, 3)
        self.assertIn("cannot abstract: cell 'x': pin 'A' has no labelled Metal1", r.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_missing_liberty_in_write_mode_writes_nothing(self):
        self.lib.unlink()
        r = run("--config", str(CONFIG), "--out", str(self.out), "--lib", str(self.lib))
        self.assertEqual(r.returncode, 2)
        self.assertFalse(self.lib.exists())

    def test_a_new_cell_needs_no_code_change(self):
        # A configured cell whose GDS exists is abstracted: a synthetic two-input
        # cell with an internal stub, written through gen_layouts' GDS writer.
        cell = {"name": "x_nand2_1", "family": "nand2", "drive": 1, "inputs": ["A", "B"], "outputs": {"Y": "!(A*B)"}}
        shapes = [("metal1", 0, -80, 420, 80), ("metal1", 0, 3280, 420, 3440),           # rails
                  ("metal1", 340, 480, 420, 1670),                                          # pin stub
                  ("metal1", 100, 480, 260, 1320),                                       # internal stub
                  ("metal1", 340, 1860, 420, 2130),                                         # pin pad A
                  ("metal1", 100, 1860, 260, 2130)]                                         # pin pad B
        labels = [("metal1_label", 210, 0, "VSS"), ("metal1_label", 210, 3360, "VDD"),
                  ("metal1_label", 420, 840, "Y"), ("metal1_label", 420, 2100, "A"),
                  ("metal1_label", 210, 2100, "B")]
        config = {**CFG, "library": "x", "cells": [cell]}
        d = pathlib.Path(self._tmp.name) / "new"
        (d / "gds").mkdir(parents=True)
        s = gl.Shapes()
        for layer, x0, y0, x1, y1 in shapes:
            s.box(layer, x0, y0, x1, y1)
        for layer, x, y, text in labels:
            s.labels.append((layer, x, y, text))
        (d / "gds" / "x_nand2_1.gds").write_bytes(gl.gds_bytes(cell["name"], s, LAYERS))
        (d / "c.json").write_text(json.dumps(config))
        (d / "views").mkdir()
        (d / "views" / "x.lib").write_text("library (x) {\n  cell (x_nand2_1) {\n    foo : 1;\n  }\n  cell (gone) {\n"
                                           "    area : 7;\n  }\n}\n")
        r = run("--config", str(d / "c.json"), "--out", str(d / "views"), "--lib", str(d / "views" / "x.lib"))
        self.assertEqual((r.returncode, r.stderr), (0, ""), r.stderr)
        text = (d / "views" / "x.lef").read_text()
        parsed = ga.parse_lef(text)
        self.assertEqual(parsed["macros"]["x_nand2_1"]["size"], (420, 3360))
        self.assertEqual(parsed["macros"]["x_nand2_1"]["obs"], [(ga.METAL1_LEF, (100, 480, 260, 1320))])
        self.assertEqual(sorted(parsed["macros"]["x_nand2_1"]["pins"]), ["A", "B", "VDD", "VSS", "Y"])
        self.assertEqual((d / "views" / "x.lib").read_text(),
                         "library (x) {\n  cell (x_nand2_1) {\n    area : 1.4112;\n    foo : 1;\n  }\n  cell (gone) {\n"
                         "    area : 7;\n  }\n}\n")
        self.assertEqual(run("--config", str(d / "c.json"), "--out", str(d / "views"), "--lib",
                            str(d / "views" / "x.lib"), "--check").returncode, 0)


class PinAccessRecord(unittest.TestCase):
    """The committed LEF is backed by a passing OpenROAD pin-access record whose
    inputs hash to the committed files; a changed LEF needs a new record."""

    def test_latest_record_passes_and_matches_the_committed_lef_and_inputs(self):
        records = sorted((ROOT / "flow" / "records").glob("*/lef-smoke.json"))
        self.assertTrue(records, "no flow/records/<id>/lef-smoke.json: run flow/lef-smoke/run.sh")
        rec = json.loads(records[-1].read_text())
        sha = lambda p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest()
        self.assertEqual(rec["status"], "pass", records[-1])
        self.assertEqual(rec["inputs"]["cell_lef"]["sha256"], sha("views/sg13g2_stdcells.lef"), records[-1])
        self.assertEqual(rec["inputs"]["liberty"]["sha256"], sha("views/sg13g2_stdcells_tt_1p20v_25c.lib"))
        self.assertEqual(rec["inputs"]["netlist"]["sha256"], sha("flow/lef-smoke/smoke.v"))
        self.assertEqual(rec["inputs"]["script"]["sha256"], sha("flow/lef-smoke/smoke.tcl"))
        self.assertEqual(rec["pdk"]["name"], "IHP-Open-PDK")
        self.assertEqual(rec["openroad"]["version"], "26Q3-1510-g6cb3f2b704")
        self.assertEqual(rec["route"], {"exit_status": 0, "design_is_routed": 1, "drt_violations": 0,
                                        "drc_report_violations": 0, "nets": 24, "complete": 1, "wire_length": "182"})
        self.assertEqual(rec["pin_access"], {"std_cell_pins": 36, "std_cell_pins_without_access_point": 0,
                                             "valid_via_access_points": 38, "valid_planar_access_points": 0})
        self.assertEqual(rec["track_setup"], {"site_um": "0.42", "layers": ["Metal1", "Metal2", "Metal3", "Metal4",
                                                                           "Metal5"], "pitch_um": "0.42",
                                              "all_layers_at_site_pitch": 1})
        self.assertEqual(rec["placement"], {"instances": 16, "utilization": "0.810", "check": "legal"})
        self.assertEqual(sorted(p.name for p in records[-1].parent.iterdir()),
                         ["RECORD.md", "lef-smoke.def", "lef-smoke.drc.rpt", "lef-smoke.json", "lef-smoke.openroad.txt"])
        self.assertEqual((records[-1].parent / "lef-smoke.drc.rpt").read_text(), "")
        d = (records[-1].parent / "lef-smoke.def").read_text()
        self.assertIn("TRACKS X 420 DO 51 STEP 420 LAYER Metal2 ;", d)
        self.assertIn("TRACKS Y 420 DO 35 STEP 420 LAYER Metal4 ;", d)
        log = (records[-1].parent / "lef-smoke.openroad.txt").read_text()
        self.assertIn("[INFO DRT-0198] Complete detail routing.", log)
        self.assertIn("#stdCellPinNoAp        = 0", log)


if __name__ == "__main__":
    unittest.main()
