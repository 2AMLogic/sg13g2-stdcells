"""Tests for layout/gen_layouts.py: config validation, determinism, --check
exit codes, named placement failures, and a second (fake) process config."""
import contextlib
import copy
import hashlib
import io
import itertools
import json
import math
import pathlib
import re
import subprocess
import sys
import tempfile
import types
import unittest
from collections import Counter, defaultdict
from functools import partial
from unittest.mock import patch

LAYOUT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAYOUT))
import gen_controls as gc  # noqa: E402
import gen_layouts as gl  # noqa: E402

CONFIG = LAYOUT / "example_config.json"
CFG = json.loads(CONFIG.read_text())
DESIGN_CELLS = json.loads((LAYOUT.parent / "design" / "example_config.json").read_text())["cells"]
T1_FIXTURE = json.loads((LAYOUT / "tests" / "fixtures" / "t1_row3360.json").read_text())
ROADMAP_CENSUS = json.loads((LAYOUT / "tests" / "fixtures" / "roadmap_placement_census.json").read_text())["cells"]
S5L_AND_OR = json.loads((LAYOUT / "tests" / "fixtures" / "s5l_and_or.json").read_text())
S5L_AND_OR3 = json.loads((LAYOUT / "tests" / "fixtures" / "s5l_and_or3.json").read_text())
S5L_NAND_NOR3 = json.loads((LAYOUT / "tests" / "fixtures" / "s5l_nand_nor3.json").read_text())
S5L_NAND2B_NOR2B = json.loads((LAYOUT / "tests" / "fixtures" / "s5l_nand2b_nor2b.json").read_text())
S5L_NAND3B = json.loads((LAYOUT / "tests" / "fixtures" / "s5l_nand3b.json").read_text())
S5L_SERIES_PARALLEL = json.loads((LAYOUT / "tests" / "fixtures" / "s5l_series_parallel.json").read_text())
S5L_A21O = json.loads((LAYOUT / "tests" / "fixtures" / "s5l_a21o.json").read_text())
S5L_A22OI = json.loads((LAYOUT / "tests" / "fixtures" / "s5l_a22oi.json").read_text())
S5L_NAND2_NOR2 = json.loads((LAYOUT / "tests" / "fixtures" / "s5l_nand2_nor2.json").read_text())
S5L_MUX_XOR = json.loads((LAYOUT / "tests" / "fixtures" / "s5l_mux_xor.json").read_text())
S5L_OUTPUT_PMOS = json.loads((LAYOUT.parent / "design" / "tests" / "fixtures" / "s5l_output_pmos.json").read_text())
INPUT_INVERTER_NETS = {"s5l_nand2b_1": "A_N_b", "s5l_nor2b_1": "B_N_b"}
FOLDED_STACK_DRC = LAYOUT / "drc" / "folded-stack"
FOLDED_STACK_LVS = LAYOUT / "lvs" / "folded-stack"
PILOT = json.loads((LAYOUT / "pilot" / "config.json").read_text())
PILOT_ROOT = LAYOUT / "pilot"
AND2 = {"name": "x_and2_1", "family": "and2", "drive": 1,
        "inputs": ["A", "B"], "outputs": {"X": "(A*B)"}}
NOR2 = {"name": "x_nor2_1", "family": "nor2", "drive": 1,
        "inputs": ["A", "B"], "outputs": {"Y": "!(A+B)"}}


def run(*args):
    """The CLI in-process: a .returncode / .stdout / .stderr result."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = gl.main(list(args))
    return types.SimpleNamespace(returncode=rc, stdout=out.getvalue(), stderr=err.getvalue())


@contextlib.contextmanager
def run_config(cfg):
    with tempfile.TemporaryDirectory() as directory:
        config = pathlib.Path(directory) / "c.json"
        config.write_text(json.dumps(cfg))
        result = run("--config", str(config))
        yield result, config.parent / "gds"


def read_gds_boxes(data):
    """Independent minimal GDS reader: [(layer, datatype, xs, ys)] for BOUNDARYs."""
    import struct
    i, out, cur = 0, [], {}
    while i < len(data):
        n, rt, _dt = struct.unpack(">HBB", data[i:i + 4])
        body = data[i + 4:i + n]
        if rt == 0x0D:
            cur["l"] = struct.unpack(">h", body)[0]
        elif rt == 0x0E:
            cur["d"] = struct.unpack(">h", body)[0]
        elif rt == 0x10 and "d" in cur:
            v = struct.unpack(f">{len(body) // 4}i", body)
            out.append((cur["l"], cur["d"], v[0::2], v[1::2]))
            cur = {}
        elif rt == 0x11:
            cur = {}
        i += n
    return out


def gds_rectangles(data, layout):
    """Read emitted boundaries as (layer name, x0, y0, x1, y1)."""
    layers = {tuple(pair): layer for layer, pair in layout["layers"].items()}
    return [(layers[l, d], min(xs), min(ys), max(xs), max(ys))
            for l, d, xs, ys in read_gds_boxes(data)]


def one_cell_cfg(cell, base=CFG):
    """`base` generating `cell` alone."""
    return {**copy.deepcopy(base), "cells": [cell]}


def fake_process_cfg():
    """The committed config on a second process: other model and rail names, a
    taller, wider row."""
    cfg = copy.deepcopy(CFG)
    cfg["process"].update(nmos_model="fake_n", pmos_model="fake_p", vdd_net="PWR", vss_net="GND", l_nm=200)
    lay = cfg["layout"]
    lay["row_height_nm"] = 4800
    lay["gate_pitch_nm"] = 600
    lay["rules"].update(m1_width_nm=200, m1_space_nm=220, rail_width_nm=200, poly_width_nm=200)
    return cfg


@contextlib.contextmanager
def shared_fold_forced():
    """Draw the netlist's shared fold even where it is below the contact floor
    (issue #385 keeps such a device at its own count): the layout's own floor
    check then still has something to refuse."""
    with patch.object(gl.gn, "contact_floor_nm", return_value=0):
        yield


def assert_bad_config(tc, mutate):
    """A committed config mutated by `mutate` is refused by validate() as a
    ValueError; the message is returned."""
    cfg = copy.deepcopy(CFG)
    mutate(cfg)
    with tc.assertRaises(ValueError) as cm:
        gl.generate(cfg)
    return str(cm.exception)


def assert_place_error(tc, cfg, *fragments, regex=None, cli=False):
    """`gl.generate(cfg)` refuses as a PlaceError naming every `fragment` (and
    matching `regex`); with `cli` the CLI refuses the same way: exit 3, the
    fragments on stderr, and no GDS directory written. The message is returned."""
    with tc.assertRaises(gl.PlaceError) as cm:
        gl.generate(cfg)
    msg = str(cm.exception)
    for fragment in fragments:
        tc.assertIn(fragment, msg)
    if regex is not None:
        tc.assertRegex(msg, regex)
    if cli:
        with run_config(cfg) as (r, gds):
            tc.assertEqual(r.returncode, 3)
            for fragment in fragments:
                tc.assertIn(fragment, r.stderr)
            if regex is not None:
                tc.assertRegex(r.stderr, regex)
            tc.assertFalse(gds.exists())
    return msg


def assert_committed_reports(tc, cell):
    """Tool-free (CI has no klt): the committed folded-stack DRC and LVS
    reports of `cell` grade exactly the committed evidence -- a clean DRC on
    the family's shared deck over the committed GDS, and a verified LVS match
    of that GDS against the committed reference netlist, each hashed to the
    committed bytes. Returns (netlist bytes, drc report, lvs report) for the
    family's own assertions."""
    gds = (FOLDED_STACK_DRC / f"{cell}.gds").read_bytes()
    spice = (FOLDED_STACK_LVS / f"{cell}.spice").read_bytes()
    drc = json.loads((FOLDED_STACK_DRC / f"{cell}.json").read_text())
    tc.assertEqual((drc["status"], drc["violation_count"], drc["deck"]), ("clean", 0, "sg13cmos5l"))
    tc.assertEqual(drc["file"], {"path": f"layout/drc/folded-stack/{cell}.gds", "scope": "repo"})
    tc.assertEqual(drc["provenance"]["input"]["content_hash"], "sha256:" + hashlib.sha256(gds).hexdigest())
    tc.assertEqual(drc["provenance"]["deck"]["content_hash"],
                   json.loads((FOLDED_STACK_DRC / "s5l_nand4_1.json").read_text())["provenance"]["deck"]["content_hash"])
    lvs = json.loads((FOLDED_STACK_LVS / f"{cell}.json").read_text())
    tc.assertEqual((lvs["status"], lvs["error_count"], lvs["mismatch_count"]), ("match", 0, 0))
    tc.assertEqual((lvs["body_verification"]["status"], lvs["warnings"]), ("verified", []))
    tc.assertEqual(lvs["environment"]["layout_sha256"], hashlib.sha256(gds).hexdigest())
    tc.assertEqual(lvs["environment"]["reference_sha256"], hashlib.sha256(spice).hexdigest())
    return spice, drc, lvs


def channel_levels(cell, base):
    """The channel's y levels for `cell`, built from `base`, and the break
    width: (rules, pitch, n_y1, p_y0, gate_pad_y, low_pad_y, floor, brk_w)."""
    lay, proc = base["layout"], base["process"]
    R, H, grid, P = lay["rules"], lay["row_height_nm"], gl.gn.grid_nm(proc), lay["gate_pitch_nm"]
    built = gl.gn.build(cell, proc, gl.gn.contact_floor_nm(lay))
    n_y1 = lay["n_diff_y0_nm"] + max(d[4] // d[5] for d in built.devices if d[0] == "n")
    p_y0 = H - lay["p_diff_top_margin_nm"] - max(d[4] // d[5] for d in built.devices if d[0] == "p")
    gate_pad_y = p_y0 - R["poly_to_activ_nm"] - R["poly_enc_cont_nm"] - R["cont_nm"]
    low_pad_y = -(-(n_y1 + R["poly_to_activ_nm"] + R["poly_enc_cont_nm"]) // grid) * grid
    floor = n_y1 - R["activ_enc_cont_nm"] + R["m1_space_nm"]
    hang = R["cont_nm"] // 2 + R["activ_enc_cont_nm"]
    brk_w = max(R["activ_space_nm"] + 2 * hang, R["psd_space_nm"] + 2 * (hang + R["sd_enc_activ_nm"]))
    return R, P, n_y1, p_y0, gate_pad_y, low_pad_y, floor, -(-brk_w // P) * P


def assert_evidence_bytes(tc, cell, base):
    """`base` generates `cell` as the committed folded-stack GDS, byte for
    byte, at every track count and in two independent CLI runs."""
    gds = f"{cell['name']}.gds"
    committed = (FOLDED_STACK_DRC / gds).read_bytes()
    cfg = one_cell_cfg(cell, base)
    for tracks in (1, 2, 3, 4, 5):
        cfg["layout"]["channel_tracks"] = tracks
        tc.assertEqual(gl.generate(cfg)[gds], committed, tracks)
    cfg["layout"]["channel_tracks"] = 1
    for _ in range(2):
        with run_config(cfg) as (r, out):
            tc.assertEqual(r.returncode, 0, r.stderr)
            tc.assertEqual((out / gds).read_bytes(), committed)


def assert_fallback_draws_last(tc, cell, base):
    """The folded-stack plan is drawn once, after every ordinary pairing of
    `cell` refused."""
    with patch.object(gl, "_layout_pairing", wraps=gl._layout_pairing) as draw:
        gl.layout_cell(cell, base["process"], {**base["layout"], "channel_tracks": 1})
    folded = [i for i, call in enumerate(draw.call_args_list) if call.kwargs.get("strip_edges_by_net")]
    tc.assertGreater(draw.call_count, 1)
    tc.assertEqual(folded, [draw.call_count - 1])


class Validation(unittest.TestCase):
    def test_missing_layout_block(self):
        assert_bad_config(self, lambda c: c.pop("layout"))

    def test_missing_rule(self):
        assert_bad_config(self, lambda c: c["layout"]["rules"].pop("m1_width_nm"))

    def test_missing_notch_space_rule(self):
        """The notch predicate reads psd_space_nm / nwell_space_nm; a config
        without one must exit 2 naming the key, not silently skip a check."""
        assert_bad_config(self, lambda c: c["layout"]["rules"].pop("psd_space_nm"))
        assert_bad_config(self, lambda c: c["layout"]["rules"].pop("nwell_space_nm"))

    def test_bad_layer(self):
        assert_bad_config(self, lambda c: c["layout"]["layers"].update(metal1=[8]))

    def test_odd_pitch(self):
        assert_bad_config(self, lambda c: c["layout"].update(gate_pitch_nm=421))

    def test_netlist_side_validation_still_applies(self):
        assert_bad_config(self, lambda c: c["process"].pop("l_nm"))

    def test_schema_version_must_be_1(self):
        assert_bad_config(self, lambda c: c.update(schema_version=99))
        assert_bad_config(self, lambda c: c.pop("schema_version"))
        assert_bad_config(self, lambda c: c.update(schema_version=True))

    def test_cli_exit_2(self):
        with run_config({}) as (r, _):
            self.assertEqual(r.returncode, 2)


class Determinism(unittest.TestCase):
    def test_two_runs_identical(self):
        self.assertEqual(CFG_FILES, gl.generate(copy.deepcopy(CFG)))

    def test_committed_gds_fresh(self):
        r = run("--config", str(CONFIG), "--check")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_check_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            cfg = d / "c.json"
            cfg.write_text(json.dumps(CFG))
            self.assertEqual(run("--config", str(cfg), "--check").returncode, 1)  # missing
            self.assertEqual(run("--config", str(cfg)).returncode, 0)
            self.assertEqual(run("--config", str(cfg), "--check").returncode, 0)
            edited = copy.deepcopy(CFG)
            edited["layout"]["rules"]["rail_width_nm"] += 10
            cfg.write_text(json.dumps(edited))
            self.assertEqual(run("--config", str(cfg), "--check").returncode, 1)  # changed
            (d / "gds" / "stray.gds").write_bytes(b"")
            cfg.write_text(json.dumps(CFG))
            self.assertEqual(run("--config", str(cfg), "--check").returncode, 1)  # stray


class Geometry(unittest.TestCase):
    def test_common_fold_contacts_in_an_odd_height_strip(self):
        cell = cell_named("sg13g2_inv_1")
        cfg = one_cell_cfg(cell)
        cfg["process"].update(grid_nm=5, unit_n_nm=745, unit_p_nm=1120)
        lay = cfg["layout"]
        lay.update(n_diff_y0_nm=350, p_diff_top_margin_nm=330)

        data = gl.generate(cfg)[cell["name"] + ".gds"]
        # Both NMOS nodes should keep two cuts, with each edge on the 5 nm grid.
        cuts = sorted(
            (min(xs), min(ys), max(xs), max(ys))
            for layer, dt, xs, ys in read_gds_boxes(data)
            if [layer, dt] == lay["layers"]["cont"] and 350 <= min(ys) < 1095
        )
        self.assertEqual(
            cuts,
            [
                (340, 470, 500, 630),
                (340, 810, 500, 970),
                (760, 470, 920, 630),
                (760, 810, 920, 970),
            ],
        )

    def test_common_fold_refuses_when_no_grid_point_meets_contact_enclosure(self):
        cfg = one_cell_cfg(cell_named("sg13g2_inv_1"))
        cfg["process"].update(grid_nm=5, unit_n_nm=305)
        cfg["layout"]["rules"]["activ_enc_cont_nm"] = 72
        # The enclosure allows a bottom edge at 472 or 473 nm.
        assert_place_error(
            self,
            cfg,
            "cannot enclose a 160 nm contact on the 5 nm grid",
            "NMOS on gate A (1 finger of 305 nm)",
        )

    def test_gds_is_parseable_and_on_layout_grid(self):
        files = CFG_FILES
        L = {tuple(v): k for k, v in CFG["layout"]["layers"].items()}
        for name, data in files.items():
            boxes = read_gds_boxes(data)
            seen = {L[(l, d)] for l, d, _, _ in boxes}
            self.assertTrue({"activ", "gatpoly", "cont", "metal1", "nwell", "psd"} <= seen, name)
            for _, _, xs, ys in boxes:
                self.assertTrue(all(x >= -1000 for x in xs + ys))

    def test_cell_width_follows_pitch(self):
        S, W, H = layout_of(cell_named("sg13g2_nand2_1"))
        self.assertEqual((W, H), (4 * 420, 3360))


def cell_named(name, cells=CFG["cells"]):
    return next(c for c in cells if c["name"] == name)


CFG_FILES = gl.generate(CFG)  # the committed GDS, and its cells' layouts: built once, shared read-only
CFG_LAYOUTS = {c["name"]: gl.layout_cell(c, CFG["process"], CFG["layout"]) for c in CFG["cells"]}


def layout_of(cell, cfg=CFG):
    """A config cell's (shapes, width, height); the committed config's come from CFG_LAYOUTS."""
    if cfg is CFG:
        return CFG_LAYOUTS[cell["name"]]
    return gl.layout_cell(cell, cfg["process"], cfg["layout"])


def off_grid_labels(S, pitch):
    """Spec row 4's check over one cell's shapes, against row 2's routing grid.

    The grid is `pitch` on both axes with its origin at the cell origin: the
    rails are centred on y=0 and y=row_height_nm (= 8 * pitch), so the grid's
    (0, 0) is the cell's. Every `metal1_label` -- the gate pads, the outputs
    and the VSS/VDD rail labels -- must lie at a multiple of `pitch` on both
    axes and on a Metal1 shape. Returns [(text, x, y, why)] for the labels
    that fail, in drawing order."""
    metal = [b[1:] for b in S.boxes if b[0] == "metal1"]
    out = []
    for layer, x, y, text in S.labels:
        if layer != "metal1_label":
            continue
        axes = [a for a, v in (("x", x), ("y", y)) if v % pitch]
        why = ["off grid on " + " and ".join(axes)] if axes else []
        if not any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in metal):
            why.append("not on Metal1")
        if why:
            out.append((text, x, y, " and ".join(why)))
    return out


class PinOnGrid(unittest.TestCase):
    """Spec row 4, pin access: every pin on a grid point (issue #221).

    Row 2's routing grid is `gate_pitch_nm` in every shipped config -- the
    routing-grid key (`routing_grid_nm`, issue #494) is optional and none sets
    it -- with its origin at the cell origin: the rails are centred on
    y=0 and y=row_height_nm = 8 * pitch, so both are grid lines and the cell's
    (0, 0) is a grid point. The row is **met** (issue #225): the generator
    puts the diffusion nodes on the grid columns (x = (j + 1) * pitch) and the
    gates a half pitch between them, so a cell is (columns + 2) pitches wide;

      * a rail label sits on the first node column, on its rail;
      * an output label is a grid point of the net's final Metal1, on its
        node column;
      * an input gate's pad reaches the node column beside it by a vertical
        Metal1 bar up to a grid y in the channel.

    The label of an *internal* net's gate pad (a multi-stage cell's `X_i`)
    stays on the pad centre. It is still checked: `off_grid_labels()` tests
    every `metal1_label` with no exemption, so a shipped multi-stage cell would
    fail this row for that label."""

    P = CFG["layout"]["gate_pitch_nm"]
    maxDiff = None
    OFF_GRID_RECORD = {}  # cell name -> [(label, x, y)] of its off-grid labels: none (#225)

    def offenders(self, cells):
        """One line per failing label of {cell name: shapes}."""
        return [f"{name}: {text} at ({x}, {y}) -- {why}"
                for name, S in cells.items() for text, x, y, why in off_grid_labels(S, self.P)]

    def assert_on_grid(self, cells):
        self.assertEqual(self.offenders(cells), [],
                         f"every pin label at a multiple of {self.P} nm from the cell origin, and on Metal1")

    def test_grid_origin_is_the_cell_origin(self):
        """The rails are centred on y=0 and y=row_height_nm = 8 * pitch: both
        are grid lines, so the cell origin is a grid point and the top rail
        lies on the grid."""
        self.assertEqual(CFG["layout"]["row_height_nm"], 8 * self.P)
        for cell in CFG["cells"]:
            S, W, H = layout_of(cell)
            rails = sorted((b[2] + b[4]) // 2 for b in S.boxes if b[0] == "metal1" and b[1] == 0 and b[3] == W)
            self.assertEqual(rails, [0, H], cell["name"])

    def test_every_pin_label_is_on_the_routing_grid(self):
        """Row 4's assertion over every config cell (ROADMAP's row-4 sentence
        cites this test)."""
        self.assert_on_grid({c["name"]: layout_of(c)[0] for c in CFG["cells"]})

    def test_input_bridge_covers_contact_and_reaches_grid_at_configured_width(self):
        # Exercise both ordinary side-hung pads and the tight buffer fallback.
        fake = fake_process_cfg()
        for base, name, width in ((fake, "sg13g2_inv_1", 140), (fake, "sg13g2_inv_1", 200),
                                  (T1_FIXTURE, "fx_buf_1", 200), (T1_FIXTURE, "fx_buf_1", 210)):
            with self.subTest(cell=name, m1_width_nm=width):
                cell = cell_named(name, base["cells"])
                cfg = one_cell_cfg(cell, base)
                lay = cfg["layout"]
                lay["rules"]["m1_width_nm"] = width  # contacts remain 160 nm
                data = gl.generate(cfg)[name + ".gds"]
                shapes, _, _ = gl.layout_cell(cell, cfg["process"], lay)
                # Use the pin label to trace the metal and contact boxes read from GDS.
                shapes.boxes = gds_rectangles(data, lay)
                self.assertNotIn("A", [item[0] for item in off_grid_labels(shapes, lay["gate_pitch_nm"])])
                metal, contacts = m1_route(shapes, "A")
                (contact,) = contacts
                self.assertTrue(cont_on_poly(shapes, contact))
                _, left, bottom, right, top = contact
                self.assertTrue(any(x0 <= left and y0 <= bottom and x1 >= right and y1 >= top
                                    for x0, y0, x1, y1 in metal))
                for x0, y0, x1, y1 in metal:
                    self.assertGreaterEqual(min(x1 - x0, y1 - y0), width)

    def test_row4_off_grid_record(self):
        """The measurement ROADMAP quotes, pinned so it is CI-checked: no
        shipped cell has an off-grid label. A failure here means the
        generator's pin placement moved: re-measure, then update the record
        and ROADMAP's row-4 sentence together."""
        found = {c["name"]: off_grid_labels(layout_of(c)[0], self.P) for c in CFG["cells"]}
        self.assertEqual({n: [o[:3] for o in off] for n, off in found.items() if off}, self.OFF_GRID_RECORD)
        self.assertTrue(all(o[3].startswith("off grid") for off in found.values() for o in off),
                        "a label is not on Metal1")

    def rail_only(self):
        """inv_1 with only its two rail labels, the committed cells' only
        on-grid ones: a control's clean baseline (the boxes are shared read-only)."""
        S = copy.copy(layout_of(cell_named("sg13g2_inv_1"))[0])
        S.labels = [l for l in S.labels if l[3] in (CFG["process"]["vss_net"], CFG["process"]["vdd_net"])]
        return S

    def test_control_baseline_passes(self):
        self.assert_on_grid({"sg13g2_inv_1": self.rail_only()})

    def assert_shifted_label_fails(self, dx, dy, why):
        """inv_1's last rail label moved by (dx, dy): the check fails naming
        exactly that label, at its new position, with `why`."""
        S = self.rail_only()
        layer, x, y, text = S.labels[-1]
        S.labels[-1] = (layer, x + dx, y + dy, text)
        cells = {"sg13g2_inv_1": S}
        self.assertEqual(self.offenders(cells), [f"sg13g2_inv_1: {text} at ({x + dx}, {y + dy}) -- {why}"])
        with self.assertRaises(AssertionError):
            self.assert_on_grid(cells)

    def test_control_one_label_moved_off_the_grid_fails_naming_it(self):
        """One DBU (the GDS unit, 1 nm) on either axis, or the half pitch the
        generator's own labels carry: the check fails on exactly that label."""
        for dx, dy, axes in ((1, 0, "x"), (0, 1, "y"), (self.P // 2, 0, "x")):
            self.assert_shifted_label_fails(dx, dy, f"off grid on {axes}")

    def test_control_label_on_the_grid_but_off_metal_fails_naming_it(self):
        self.assert_shifted_label_fails(0, self.P, "not on Metal1")


class DeclaredGrid(unittest.TestCase):
    """A config that names `routing_grid_nm` gets every external label on that
    grid and on Metal1, or no GDS (PR #504 review)."""

    PILOT = json.loads((pathlib.Path(__file__).resolve().parent.parent / "pilot" / "config.json").read_text())

    def nand2(self, base, **layout):
        cfg = one_cell_cfg(cell_named("sg13g2_nand2_1", base["cells"]), base)
        cfg["layout"].update(layout)
        return cfg

    def assert_drawn_on_grid(self, cfg):
        with run_config(cfg) as (r, gds):
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue((gds / "sg13g2_nand2_1.gds").exists())
        S = layout_of(cfg["cells"][0], cfg)[0]
        self.assertEqual(sorted(t for _, _, _, t in S.labels), ["A", "B", "VDD", "VSS", "Y"])
        self.assertEqual(off_grid_labels(S, cfg["layout"]["routing_grid_nm"]), [])
        return S

    def test_an_input_pad_without_a_bridge_is_not_labelled_off_grid(self):
        """At a 470 nm pitch the compact input pad places with no grid point on
        it: it used to be labelled at its centre, B at (1325, 1940)."""
        self.assert_drawn_on_grid(self.nand2(CFG, gate_pitch_nm=470, routing_grid_nm=420))

    def test_a_rail_label_moves_to_a_grid_row_on_its_rail(self):
        S = self.assert_drawn_on_grid(self.nand2(CFG, routing_grid_nm=380))
        self.assertEqual([y for _, _, y, t in S.labels if t == "VDD"], [3420])

    def test_a_rail_with_no_grid_point_is_refused(self):
        """VDD spans y = 3210..3510: no multiple of 400 falls on it."""
        assert_place_error(self, self.nand2(self.PILOT, routing_grid_nm=400),
                           "rail VDD has no grid point on its Metal1", cli=True)


class MultiFinger(unittest.TestCase):
    def test_two_finger_inverter_places(self):
        S, W, H = layout_of(cell_named("sg13g2_inv_2"))
        self.assertEqual((W, H), (4 * 420, 3360))
        cols = [b for b in S.boxes if b[0] == "gatpoly" and b[4] - b[2] > 1000]  # full-height stripes
        self.assertEqual(sorted((b[1] + b[3]) // 2 for b in cols), [630, 1050])

    def test_width_grows_with_finger_count(self):
        w = {n: layout_of(cell_named(n))[1] for n in ("sg13g2_inv_1", "sg13g2_inv_2", "sg13g2_inv_4")}
        self.assertEqual(w, {"sg13g2_inv_1": 3 * 420, "sg13g2_inv_2": 4 * 420, "sg13g2_inv_4": 6 * 420})

    def test_fingers_share_a_gate_bridge_and_one_pad(self):
        S, _, _ = layout_of(cell_named("sg13g2_inv_4"))
        pw = CFG["layout"]["rules"]["poly_width_nm"]
        bridges = [b for b in S.boxes if b[0] == "gatpoly" and b[4] - b[2] == pw and b[3] - b[1] > pw]
        self.assertEqual(len(bridges), 1)
        self.assertEqual(sum(1 for lbl in S.labels if lbl[3] == "A"), 1)

    def test_single_finger_cell_has_no_bridge(self):
        S, _, _ = layout_of(cell_named("sg13g2_inv_1"))
        pw = CFG["layout"]["rules"]["poly_width_nm"]
        self.assertEqual(sum(1 for b in S.boxes if b[0] == "gatpoly" and b[4] - b[2] == pw and b[3] - b[1] > pw), 0)

    def test_multi_finger_output_deterministic(self):
        self.assertEqual(CFG_FILES["sg13g2_inv_4.gds"], gl.generate(copy.deepcopy(CFG))["sg13g2_inv_4.gds"])

    def test_series_stack_of_fingers_still_exits_3_with_reason(self):
        cfg = copy.deepcopy(CFG)
        cfg["cells"].append({"name": "x_nand2_2", "family": "nand2", "drive": 2, "inputs": ["A", "B"], "outputs": {"Y": "!(A*B)"}})
        assert_place_error(self, cfg, "x_nand2_2", "channel tracks", cli=True)

    def test_even_finger_series_stack_needs_two_tracks(self):
        """The break model places nand4's even-finger series stack as two
        chains, but the stack's middle net is split across them, so with one
        track the refusal is the channel-track one, naming the split net."""
        cfg = one_cell_cfg({"name": "x_nand4_1", "family": "nand4", "drive": 1,
                            "inputs": ["A", "B", "C", "D"], "outputs": {"Y": "!(A*B*C*D)"}})
        assert_place_error(self, cfg, "x_nand4_1", "channel tracks", "'n2'", cli=True)

    def test_no_rule_value_loosened(self):
        self.assertEqual(CFG["layout"]["rules"], {
            "poly_width_nm": 130, "poly_space_nm": 180, "poly_endcap_nm": 180, "poly_to_activ_nm": 70, "cont_nm": 160,
            "cont_space_nm": 180, "activ_enc_cont_nm": 70, "poly_enc_cont_nm": 70, "m1_width_nm": 160, "m1_space_nm": 180,
            "rail_width_nm": 160, "nwell_enc_pactiv_nm": 310, "nwell_enc_nactiv_nm": 240, "activ_space_nm": 210,
            "sd_enc_activ_nm": 180, "psd_space_nm": 310, "nwell_space_nm": 620})
        self.assertEqual(CFG["layout"]["channel_tracks"], 1)


def tap_bands(S, H):
    """The two tap `activ` rectangles: the only ones outside the row's strips."""
    return sorted((b for b in S.boxes if b[0] == "activ" and (b[2] < 0 or b[4] > H)), key=lambda b: b[2])


class Taps(unittest.TestCase):
    """Well/substrate taps (issue #73): without them extraction puts the device
    bodies on a synthesized substrate net and an anonymous well net."""

    def bands(self, name, cfg=CFG):
        S, W, H = layout_of(cell_named(name), cfg)
        bands = tap_bands(S, H)
        self.assertEqual(len(bands), 2, f"{name}: expected one tap band per rail")
        return S, W, H, bands[0], bands[1]

    def test_every_cell_gets_both_taps(self):
        for cell in CFG["cells"]:
            S, W, H, sub, well = self.bands(cell["name"])
            R = CFG["layout"]["rules"]
            tap_h = R["cont_nm"] + 2 * R["activ_enc_cont_nm"]
            self.assertEqual(sub[4] - sub[2], tap_h, cell["name"])   # derived, not a config key
            self.assertEqual(well[4] - well[2], tap_h, cell["name"])
            self.assertLess(sub[2], 0, cell["name"])                 # the VSS band straddles y=0
            self.assertGreater(well[4], H, cell["name"])             # the VDD band straddles y=H

    def test_tap_implants_are_the_tie_type_and_do_not_overlap(self):
        for cell in CFG["cells"]:
            S, W, H, sub, well = self.bands(cell["name"])
            # well tie is activ & nsd, substrate tie is activ & psd (sg13g2 deck)
            for band, layer in ((sub, "psd"), (well, "nsd")):
                cover = [b for b in S.boxes if b[0] == layer
                         and b[1] <= band[1] and b[2] <= band[2] and b[3] >= band[3] and b[4] >= band[4]]
                self.assertTrue(cover, f"{cell['name']}: {layer} does not cover its tie band")
            psd = [b for b in S.boxes if b[0] == "psd"]
            nsd = [b for b in S.boxes if b[0] == "nsd"]
            for a in psd:  # opposite implants over one area is not a real mask
                for b in nsd:
                    self.assertFalse(a[1] < b[3] and b[1] < a[3] and a[2] < b[4] and b[2] < a[4],
                                     f"{cell['name']}: psd {a[1:]} overlaps nsd {b[1:]}")

    def test_tap_has_one_contact_per_node_column_on_its_rail(self):
        R = CFG["layout"]["rules"]
        rail = R["rail_width_nm"]
        for cell in CFG["cells"]:
            S, W, H, sub, well = self.bands(cell["name"])
            for band, ry in ((sub, 0), (well, H)):
                conts = [b for b in S.boxes if b[0] == "cont" and band[2] <= b[2] and b[4] <= band[4]]
                self.assertEqual(len(conts), W // CFG["layout"]["gate_pitch_nm"] - 1, cell["name"])  # one per node column
                for c in conts:  # enclosed by the band diffusion
                    self.assertGreaterEqual(c[2] - band[2], R["activ_enc_cont_nm"], cell["name"])
                    self.assertGreaterEqual(band[4] - c[4], R["activ_enc_cont_nm"], cell["name"])
                # a Metal1 shape merged with the rail covers the contacts
                patch = [b for b in S.boxes if b[0] == "metal1" and b[1] <= conts[0][1] and b[3] >= conts[-1][3]
                         and b[2] <= min(c[2] for c in conts) and b[4] >= max(c[4] for c in conts)]
                self.assertTrue(patch, f"{cell['name']}: tap contacts at y={ry} are not covered by Metal1")
                self.assertTrue(any(b[2] <= ry - rail // 2 and b[4] >= ry + rail // 2 for b in patch),
                                f"{cell['name']}: tap Metal1 at y={ry} is not merged with its rail")

    def test_vss_band_is_poly_bound_not_diffusion_bound(self):
        """The poly caps the VSS band on every cell -- its endcap below the NMOS
        strip on a single-finger cell, and the lower finger bridge on a folded
        one. Reading the NMOS diffusion alone would place the band too high."""
        R, lay = CFG["layout"]["rules"], CFG["layout"]
        diffusion_bound = lay["n_diff_y0_nm"] - R["activ_space_nm"]
        for name in ("sg13g2_inv_1", "sg13g2_inv_2", "sg13g2_inv_4", "sg13g2_nand2_1"):
            S, _, _, sub, _ = self.bands(name)
            poly_y0 = min(b[2] for b in S.boxes if b[0] == "gatpoly")
            self.assertEqual(sub[4], poly_y0 - R["poly_to_activ_nm"], name)
            self.assertLess(sub[4], diffusion_bound, name)
        # and the folded cells sit lower still, because the bridge is below the endcap
        single = self.bands("sg13g2_inv_1")[3][4]
        for name in ("sg13g2_inv_2", "sg13g2_inv_4"):
            self.assertLess(self.bands(name)[3][4], single, name)

    def test_nwell_extends_to_enclose_the_well_tie(self):
        R = CFG["layout"]["rules"]
        for cell in CFG["cells"]:
            S, W, H, sub, well = self.bands(cell["name"])
            nwell = [b for b in S.boxes if b[0] == "nwell"]
            self.assertEqual(len(nwell), 1, cell["name"])
            nw = nwell[0]
            self.assertEqual(nw[4], well[4] + R["nwell_enc_nactiv_nm"], cell["name"])
            self.assertGreater(nw[4], H + R["rail_width_nm"] // 2, cell["name"])  # above the row, as the rule needs
            for lo, hi in ((nw[1], well[1]), (well[3], nw[3])):  # and on both sides
                self.assertGreaterEqual(abs(hi - lo), R["nwell_enc_nactiv_nm"], cell["name"])

    def test_missing_nsd_layer_names_nsd(self):
        # nsd is a required layer (issue #80): a config without it is an
        # exit-2 config error from validate(), not a per-cell placement
        # failure -- the message names the key and no cell.
        msg = assert_bad_config(self, lambda c: c["layout"]["layers"].pop("nsd"))
        self.assertIn("layout.layers.nsd", msg)
        self.assertNotIn("sg13g2_inv_1", msg)

    def test_malformed_nsd_layer_is_a_config_error(self):
        msg = assert_bad_config(self, lambda c: c["layout"]["layers"].update(nsd=[7]))  # not [layer, datatype]
        self.assertIn("layout.layers.nsd must be [layer, datatype]", msg)
        self.assertNotIn("sg13g2_inv_1", msg)

    def test_a_wider_implant_pushes_the_band_off_its_rail(self):
        """Issue #494: `sd_enc_activ_nm` 260 nm (> activ_space_nm) used to be a
        named failure, the device implant swallowing the band. pSD.j of the
        maximal deck measures that implant to the NMOS diffusion, so the band
        now stays one contact enclosure inside it and moves off its rail
        instead: 80 nm here, its Metal1 patch closing the rest to the rail."""
        cfg = copy.deepcopy(CFG)
        cfg["layout"]["rules"]["sd_enc_activ_nm"] = 260
        R, lay = cfg["layout"]["rules"], cfg["layout"]
        S, W, H, sub, well = self.bands("sg13g2_inv_1", cfg)
        self.assertEqual(sub[4], lay["n_diff_y0_nm"] - 260 - R["activ_enc_cont_nm"])
        self.assertEqual(well[2], H - lay["p_diff_top_margin_nm"] + 260 + R["activ_enc_cont_nm"])
        self.assertEqual(tuple(self.bands("sg13g2_inv_1")[k][e] for k, e in ((3, 4), (4, 2))), (150, 3210))
        conts = [b for b in S.boxes if b[0] == "cont" and sub[2] <= b[2] and b[4] <= sub[4]]
        rail = R["rail_width_nm"]
        self.assertTrue(any(b[0] == "metal1" and b[1] <= conts[0][1] and b[3] >= conts[-1][3]
                            and b[2] <= conts[0][2] and b[4] >= rail // 2 for b in S.boxes))

    def test_an_implant_short_of_the_band_leaves_it_in_place(self):
        """A config with none of the issue #494 keys that placed before them
        keeps its tap positions. 190..240 nm of sd_enc_activ leaves the
        implant short of the band but less than a contact enclosure past it;
        moving the band there takes it too close to the field poly of a copy
        mirrored across the shared rail."""
        for sd in (190, 200, 240):
            cfg = copy.deepcopy(CFG)
            cfg["layout"]["rules"]["sd_enc_activ_nm"] = sd
            for cell in cfg["cells"]:
                _, _, _, sub, well = self.bands(cell["name"], cfg)
                _, _, _, sub0, well0 = self.bands(cell["name"])
                self.assertEqual((sub[2], sub[4], well[2], well[4]),
                                 (sub0[2], sub0[4], well0[2], well0[4]), (cell["name"], sd))

    def test_taps_follow_the_second_process(self):
        """FakeProcess geometry: taps come from the config, with no engine change."""
        cfg = fake_process_cfg()
        lay = cfg["layout"]
        R = lay["rules"]
        for name in ("sg13g2_inv_1", "sg13g2_inv_4"):
            S, W, H, sub, well = self.bands(name, cfg)
            self.assertEqual((sub[4] - sub[2], well[4] - well[2]),
                             (R["cont_nm"] + 2 * R["activ_enc_cont_nm"],) * 2, name)
            self.assertEqual(well[2], lay["row_height_nm"] - lay["p_diff_top_margin_nm"]
                             + R["poly_endcap_nm"] + R["poly_to_activ_nm"], name)
            nw = next(b for b in S.boxes if b[0] == "nwell")
            self.assertEqual(nw[4], well[4] + R["nwell_enc_nactiv_nm"], name)
            self.assertEqual(len([b for b in S.boxes if b[0] == "cont" and sub[2] <= b[2] <= sub[4]]),
                             W // lay["gate_pitch_nm"] - 1, name)


def wide_cfg(cell=AND2, pitch=840):
    """A wider two-track row fits AND2's 1000 nm series pair and 500 nm inverter."""
    cfg = copy.deepcopy({**CFG, "cells": [cell]})
    cfg["layout"].update(row_height_nm=4200, gate_pitch_nm=pitch, channel_tracks=2)
    return cfg


def strip_runs(S, lay, strip, layer="activ", offset=0):
    """Select device runs left to right using the strip edge plus a y offset."""
    if strip == "n":
        index, edge = 2, lay["n_diff_y0_nm"]
    else:
        index, edge = 4, lay["row_height_nm"] - lay["p_diff_top_margin_nm"]
    runs = (box for box in S.boxes if box[0] == layer and box[index] == edge + offset)
    return sorted(runs, key=lambda box: box[1])


class MixedFingerWidths(unittest.TestCase):
    """One diffusion strip, devices of different drawn finger widths (issue #74).

    No cell in `example_config.json` has a mixed-width strip -- every candidate
    that does is still blocked by a limit this slice does not lift (a second
    channel track, a contact floor, gate-net realignment), so the capability is
    exercised on synthetic configs, the way `FakeProcess` exercises a second
    process. `channel_tracks` and every `rules` value in the committed config are
    untouched; see `test_no_rule_value_loosened`."""

    def test_mixed_width_strip_places(self):
        cfg = wide_cfg()
        S, W, H = gl.layout_cell(cfg["cells"][0], cfg["process"], cfg["layout"])
        self.assertEqual((W, H), (5 * 840, 4200))

    def test_activ_really_steps(self):
        cfg = wide_cfg()
        lay = cfg["layout"]
        S, _, _ = gl.layout_cell(cfg["cells"][0], cfg["process"], lay)
        runs = strip_runs(S, lay, "n")
        self.assertEqual([b[4] - b[2] for b in runs], [1000, 500])  # two heights, not one
        self.assertEqual(len({b[4] - b[2] for b in strip_runs(S, lay, "p")}), 1)  # PMOS is uniform
        # Consecutive runs overlap in x, so the two rectangles merge into one
        # stepped polygon instead of leaving a gap at the shared node column.
        act_hang = CFG["layout"]["rules"]["cont_nm"] // 2 + CFG["layout"]["rules"]["activ_enc_cont_nm"]
        for a, b in zip(runs, runs[1:]):
            self.assertEqual(a[3] - b[1], 2 * act_hang, "runs must overlap at the shared node")

    def test_implants_and_well_follow_the_step(self):
        """One rectangle over the tallest run would over-enclose the short one."""
        cfg = wide_cfg()
        lay, R = cfg["layout"], cfg["layout"]["rules"]
        sd = R["sd_enc_activ_nm"]
        S, _, _ = gl.layout_cell(cfg["cells"][0], cfg["process"], lay)
        for strip, implant in (("n", "nsd"), ("p", "psd")):
            for run in strip_runs(S, lay, strip):
                cover = [b for b in S.boxes if b[0] == implant
                         and b[1] <= run[1] - sd and b[2] <= run[2] - sd
                         and b[3] >= run[3] + sd and b[4] >= run[4] + sd]
                self.assertTrue(cover, f"{implant} does not enclose the run at {run[1:]}")
                self.assertTrue(any(b[4] - b[2] == (run[4] - run[2]) + 2 * sd for b in cover),
                                f"{implant} over {run[1:]} is not sized to that run")
        nwell = [b for b in S.boxes if b[0] == "nwell"]
        for run in strip_runs(S, lay, "p"):
            self.assertTrue(any(b[2] <= run[2] - R["nwell_enc_pactiv_nm"] for b in nwell), run[1:])

    def test_mixed_width_output_is_byte_deterministic(self):
        cfg = wide_cfg()
        a = gl.generate(cfg)
        self.assertEqual(a, gl.generate(wide_cfg()))
        self.assertEqual(set(a), {"x_and2_1.gds"})
        self.assertTrue(read_gds_boxes(a["x_and2_1.gds"]))

    def test_committed_cells_still_draw_one_run_per_strip(self):
        """The uniform-width cells must not pick up a spurious step."""
        for cell in CFG["cells"]:
            S, _, _ = layout_of(cell_named(cell["name"]))
            for strip in ("n", "p"):
                self.assertEqual(len(strip_runs(S, CFG["layout"], strip)), 1, cell["name"])

    def test_device_folded_below_the_contact_floor_is_named(self):
        """nor2's NMOS folds to 250 nm fingers, under the 300 nm a contact needs
        (2 * activ_enc_cont + cont). The floor is per device, so it fires even
        though the strip's tallest run is 800 nm."""
        with shared_fold_forced():
            assert_place_error(self, wide_cfg(NOR2), "x_nor2_1", "too short for a contact", "250", cli=True)

    def test_floor_aware_fold_keeps_the_device_contactable(self):
        """Issue #385: with the floor known, nor2's NMOS keeps one 500 nm finger
        instead of sharing the PMOS's 2 x 250 nm, so the contact floor is not
        what stops the cell any more."""
        with self.assertRaises(gl.PlaceError) as cm:
            gl.generate(wide_cfg(NOR2))
        self.assertNotIn("too short for a contact", str(cm.exception))

    def test_failure_message_names_one_fingered_geometry(self):
        """The netlist generator states the fold itself (its `build` folds
        devices on a gate net to the shared count), so the netlist and the
        drawing cannot disagree on fingering and the message names one
        geometry -- nor2's NMOS is 2 fingers of 250 nm in both (issue #272
        dropped the layout-side fold that made the two differ)."""
        with shared_fold_forced():
            msg = assert_place_error(self, wide_cfg(NOR2), "2 fingers of 250 nm")
        self.assertNotIn("netlist 500 nm", msg)

    def test_shared_fold_is_not_taken_below_the_contact_floor(self):
        """Issue #385: nand4's NMOS stack folds to 4 fingers, and sharing that
        count with the 1120 nm PMOS would draw 4 x 280 nm fingers, under the
        300 nm a contact needs. The PMOS keeps its own count and the folded
        series nodes join on alternating edges of the NMOS strip."""
        cfg = one_cell_cfg({"name": "x_nand4_1", "family": "nand4", "drive": 1,
                            "inputs": list("ABCD"), "outputs": {"Y": "!(A*B*C*D)"}})
        cfg["process"].update(unit_n_nm=740, unit_p_nm=1120)
        floor = gl.gn.contact_floor_nm(cfg["layout"])
        self.assertEqual(floor, 300)
        built = gl.gn.build(cfg["cells"][0], cfg["process"], floor)
        self.assertTrue(all(w // ng >= floor for _, _, _, _, w, ng in built.devices))
        self.assertEqual({ng for k, _, g, _, _, ng in built.devices if k == "p" and g == "A"}, {1})
        # Without the floor the shared fold is still taken (byte-identical default).
        plain = gl.gn.build(cfg["cells"][0], cfg["process"])
        self.assertEqual({ng for k, _, g, _, _, ng in plain.devices if k == "p" and g == "A"}, {4})
        self.assertIn("x_nand4_1.gds", gl.generate(cfg))

    def test_unequal_nor4_places_with_its_pin_strap_parted(self):
        """The four-finger PMOS stack beside one-finger NMOS devices places at
        this pitch and two tracks (issue #384): the NMOS strip has one contact
        row, so the rail drop of every parallel device parts the pin's strap
        there, and each of the pin's four nodes rises to the pin's one run."""
        cell = {"name": "x_nor4_1", "family": "nor4", "drive": 1,
                "inputs": ["A", "B", "C", "D"], "outputs": {"Y": "!(A+B+C+D)"}}
        cfg = wide_cfg(cell)
        lay = cfg["layout"]
        P, mw, ms = lay["gate_pitch_nm"], lay["rules"]["m1_width_nm"], lay["rules"]["m1_space_nm"]
        self.assertIn("x_nor4_1.gds", gl.generate(cfg))
        S, W, H = gl.layout_cell(cell, cfg["process"], lay)
        self.assertEqual(W, (2 + 4 * 4 + 3 * 2) * P)  # four blocks and three two-pitch gaps
        boxes, roots = m1_components(S)
        assert_m1_spacing(self, boxes, roots, ms)
        self.assertEqual(len(set(roots)), 10)  # A, B, C, D, Y, VSS, VDD and the three stack junctions
        y_boxes = m1_route(S, "Y")[0]
        built = gl.gn.build(cell, cfg["process"], gl.gn.contact_floor_nm(lay))
        n_y1 = lay["n_diff_y0_nm"] + max(d[4] // d[5] for d in built.devices if d[0] == "n")
        floor = n_y1 - lay["rules"]["activ_enc_cont_nm"] + ms
        nodes = sorted(b for b in y_boxes if b[2] - b[0] == mw and b[3] == floor + mw and b[1] < floor)
        # Four nodes, one per parallel device, each grown from its landing up to the run.
        self.assertEqual([(b[0], b[1]) for b in nodes], [(P - mw // 2 + k * 6 * P, nodes[0][1]) for k in range(4)])
        self.assertGreater(nodes[0][1], lay["n_diff_y0_nm"])  # on the NMOS strip's one contact row
        self.assertEqual(len({b[1] for b in nodes}), 1)
        run, = [b for b in y_boxes if b[2] - b[0] > b[3] - b[1] and nodes[0][1] < b[1] < floor + mw]
        self.assertEqual(run, (P - mw // 2, floor, 19 * P + mw // 2, floor + mw))
        # Over the first node's riser, one bar climbs the first column to the stack's strap.
        bar, = [b for b in y_boxes if b[2] - b[0] == mw and b[3] > H // 2]
        self.assertEqual((bar[0], bar[1], bar[2], bar[3]), (P - mw // 2, floor, P + mw // 2, max(b[3] for b in y_boxes)))

    def test_implants_may_not_meet_in_the_channel(self):
        """Both implants grow `sd_enc_activ` into the channel, so a channel that
        clears the strips can still leave psd over nsd -- not a real mask."""
        cfg = wide_cfg()
        cfg["layout"]["rules"] = dict(cfg["layout"]["rules"], sd_enc_activ_nm=900)
        assert_place_error(self, cfg, "sd_enc_activ")


class DiffusionBreaks(unittest.TestCase):
    """Several diffusion chains per strip, separated by a diffusion break
    (issue #169): the break is a rule-derived gap, both strips shift at the
    union of their break positions so poly columns still cross both, the
    continuing strip bridges the other's break with its own diffusion, the
    n-well bridges every break (one well, one tap), and a net the break splits
    must be re-joined in Metal1 like any multi-node net -- the channel-track
    budget is the named limit it is, and some census break cells hit it next
    (others hit the contact floor; the n-well notch is bridged since #387). The geometry tests
    force the same single break as the recorded `break-pmos-p420` control,
    whose DRC report and LVS match are committed in layout/drc/controls/."""

    A22OI = {"name": "x_a22oi_1", "family": "a22oi", "drive": 1,
             "inputs": ["A1", "A2", "B1", "B2"], "outputs": {"X": "!((A1*A2)+(B1*B2))"}}

    def force_break(self, strip="p", at=1):
        """The shared forcing (`gen_controls.forced_break`), entered for the
        rest of the test: one diffusion break forced into the pairing the
        model picks, keeping everything else about it."""
        self.enterContext(gc.forced_break(strip, at))

    def forced(self, cfg=None):
        cfg = cfg or CFG
        return gl.layout_cell(cell_named("sg13g2_nand2_1"), cfg["process"], cfg["layout"])

    def test_forced_break_places_and_parts_the_strip(self):
        self.force_break("p", 1)
        S, W, H = self.forced()
        # (N+2)*pitch + one gap: the 970 nm rule need rounded up to 3 pitches
        self.assertEqual((W, H), (4 * 420 + 1260, 3360))
        lay = CFG["layout"]
        pruns = strip_runs(S, lay, "p")
        self.assertEqual(len(pruns), 2, "the PMOS strip must part at its break")

    def test_break_gap_meets_the_space_rules(self):
        R, lay = CFG["layout"]["rules"], CFG["layout"]
        self.force_break("p", 1)
        S, _, _ = self.forced()
        act_hang = R["cont_nm"] // 2 + R["activ_enc_cont_nm"]
        pruns = strip_runs(S, lay, "p")
        self.assertGreaterEqual(pruns[1][1] - pruns[0][3], R["activ_space_nm"])
        psd = strip_runs(S, lay, "p", layer="psd", offset=R["sd_enc_activ_nm"])
        self.assertEqual(len(psd), 2)
        self.assertGreaterEqual(psd[1][1] - psd[0][3], R["psd_space_nm"])
        gap = pruns[1][1] - pruns[0][3] + 2 * act_hang  # the break width between node centres
        self.assertGreaterEqual(gap, 970)  # the rule need (psd binds) ...
        self.assertEqual(gap, 1260)  # ... rounded up to whole gate pitches (node columns stay on the grid)
        self.assertEqual(gap % CFG["layout"]["gate_pitch_nm"], 0)

    def test_break_cell_pins_stay_on_the_row4_grid(self):
        """The gap is a whole number of gate pitches, so node columns after a
        break are still routing-grid columns (issue #225 phase) and spec row 4's
        `off_grid_labels` is empty for a break cell, for a PMOS-strip break."""
        P = CFG["layout"]["gate_pitch_nm"]
        self.force_break("p", 1)
        S, W, _ = self.forced()
        self.assertEqual(off_grid_labels(S, P), [])
        self.assertEqual(W % P, 0)

    def test_continuing_strip_bridges_the_break(self):
        """The NMOS chain runs through the PMOS break: one activ run spans
        the gap, so the unbroken strip's diffusion stays continuous."""
        self.force_break("p", 1)
        lay = CFG["layout"]
        S, _, _ = self.forced()
        nruns = strip_runs(S, lay, "n")
        self.assertEqual(len(nruns), 1)
        pruns = strip_runs(S, lay, "p")
        self.assertLess(pruns[0][3], nruns[0][3])  # the gap is inside the NMOS span

    def test_nwell_bridges_the_break_as_one_well(self):
        self.force_break("p", 1)
        S, W, H = self.forced()
        nwell = sorted((b for b in S.boxes if b[0] == "nwell"), key=lambda b: b[1])
        # A uniform strip that breaks draws one box per chain, but each
        # reaches past the gap's midpoint, so the two merge into one region:
        # one well, one tap -- no nwell_space is owed across the break.
        self.assertEqual(len(nwell), 2)
        for a, b in zip(nwell, nwell[1:]):
            self.assertLessEqual(b[1], a[3], "the n-well boxes must overlap across the break")
        self.assertLessEqual(nwell[0][1], 420 - (CFG["layout"]["rules"]["cont_nm"] // 2
                                                 + CFG["layout"]["rules"]["activ_enc_cont_nm"]
                                                 + CFG["layout"]["rules"]["nwell_enc_pactiv_nm"]))
        self.assertGreater(nwell[-1][3], W)

    def test_break_width_comes_from_the_rules(self):
        cfg = copy.deepcopy(CFG)
        # The binding rule grows the gap: need 970 -> 1370, so the gap goes from
        # 3 to 4 pitches. (+100 would stay inside the 1260 nm quantum.)
        cfg["layout"]["rules"]["psd_space_nm"] += 400
        self.force_break("p", 1)
        a = self.forced()[1]
        b = self.forced(cfg)[1]
        self.assertEqual(b - a, CFG["layout"]["gate_pitch_nm"])

    def test_break_output_is_byte_deterministic(self):
        def gen():
            with gc.forced_break("p", 1):
                return gl.generate(copy.deepcopy(CFG))
        a, b = gen(), gen()
        self.assertEqual(a, b)
        self.assertTrue(read_gds_boxes(a["sg13g2_nand2_1.gds"]))

    def test_committed_config_names_the_split_nets(self):
        """a22oi's strips order only as two chains each; every internal net
        then has nodes in both chains and the split is named per net, with
        the break no longer the failure. The AOI22 shape issue #384 places on
        the SG13CMOS5L row refuses under these blocks first, its NMOS fingers
        being one contact row (`TwoSeriesChains`), so the cell keeps this one."""
        msg = assert_place_error(self, one_cell_cfg(self.A22OI),
                                 "x_a22oi_1", "channel tracks", "'X'", "'n1'", "'n2'", "'n3'")
        self.assertNotIn("diffusion break", msg)

    def test_demo_census_reports_no_diffusion_break(self):
        """AC of issue #169: every demo cell either places or names a different
        limit. demo_xor2_1 / demo_mux2_1 / demo_a21oi_1 land on their measured
        next limits. Issue #385 moved demo_a21oi_1 off the contact floor (a
        floor-aware fold) onto the channel-track limit. demo_xor2_1 and
        demo_mux2_1 met a 550 nm nwell opening once issue #386 made
        side-by-side same-gate pairings the first drawn; the opening is
        bridged since issue #387, and with #385's fold they now stop at the
        poly bridge's equal-finger-count limit instead."""
        limits = {}  # cell name -> the limit it refuses naming; absent: it places
        for cell in DESIGN_CELLS:
            try:
                gl.generate(one_cell_cfg(cell))
            except gl.PlaceError as e:
                limits[cell["name"]] = str(e)
                self.assertNotIn("diffusion break", str(e), cell["name"])
        self.assertEqual({c["name"] for c in DESIGN_CELLS} - limits.keys(),
                         {"demo_inv_1", "demo_inv_2", "demo_nand2_1", "demo_buf_2", "demo_and2_1"})
        for name, fragment in (("demo_xor2_1", "poly bridge needs full-height stripes"),
                               ("demo_mux2_1", "poly bridge needs full-height stripes"),
                               ("demo_a21oi_1", "need 3 channel tracks")):
            self.assertIn(name, limits, f"{name} places instead of naming its limit")
            self.assertIn(fragment, limits[name], name)


class RoadmapPlacementCensus(unittest.TestCase):
    """The 23-cell table under `ROADMAP.md`, "What the layout generator can
    place today", read back from the generator instead of re-derived by hand
    (issue #428): the cells are the committed catalog
    `layout/tests/fixtures/roadmap_placement_census.json`, each generated alone
    (the PR #425 probe, `one_cell_cfg`) under the committed process and layout
    blocks of `layout/example_config.json`. Nine place -- `nor4_1` since issue
    #384 parted the pin's strap in the NMOS strip at the rail drops across the
    breaks; the other fourteen refuse naming the limit the table's reason
    column carries, so a change to the generator or the config that moves the
    table fails here instead of leaving it silently wrong."""

    PLACES = {"inv_1", "inv_2", "inv_4", "inv_8", "inv_16", "nand2_1", "and2_1", "buf_1", "nor4_1"}
    # cell -> (channel tracks it needs, the nets that need them)
    TRACKS = {
        "nand2_2": (2, ["Y", "n1"]), "nor2_1": (2, ["Y", "n1"]), "nor2_2": (2, ["Y", "n1"]),
        "or2_1": (2, ["n1", "X_i"]), "or2_2": (2, ["n1", "X_i"]),
        "nand3_1": (3, ["Y", "n1", "n2"]), "nor3_1": (3, ["Y", "n1", "n2"]),
        "o21ai_1": (3, ["Y", "n1", "n2"]), "a21oi_1": (3, ["Y", "n1", "n2"]),
        "nand4_1": (4, ["Y", "n1", "n2", "n3"]), "a22oi_1": (4, ["X", "n1", "n2", "n3"]),
    }
    # cell -> the gate net whose shared poly bridge needs full-height stripes
    BRIDGE = {"xor2_1": "A", "xnor2_1": "B", "mux2_1": "S"}
    TRACKS_RE = r"nets (\[.*?\]) need (\d+) channel tracks, config allows (\d+)"
    BRIDGE_TEXT = ("drives adjacent devices whose NMOS and PMOS finger counts differ; "
                   "the shared poly bridge needs full-height stripes")

    @classmethod
    def setUpClass(cls):
        cls.limits = {}  # cell name -> the limit it refuses naming; absent: it places
        for cell in ROADMAP_CENSUS:
            try:
                gl.generate(one_cell_cfg(cell))
            except gl.PlaceError as e:
                cls.limits[cell["name"]] = str(e)

    def test_catalog_is_the_23_table_cells(self):
        names = [c["name"] for c in ROADMAP_CENSUS]
        self.assertEqual(len(names), 23)
        self.assertEqual(len(set(names)), 23)
        self.assertEqual(set(names), self.PLACES | self.TRACKS.keys() | self.BRIDGE.keys())

    def test_exactly_the_nine_table_cells_place(self):
        placed = {c["name"] for c in ROADMAP_CENSUS} - self.limits.keys()
        self.assertEqual(placed, self.PLACES)
        self.assertEqual(len(self.limits), 14)
        for name, msg in self.limits.items():
            self.assertNotIn("diffusion break", msg, name)  # the table: no cell reports a break any more

    def test_channel_track_refusals_name_count_nets_and_config_limit(self):
        """Eleven cells stop at the channel-track budget: the message names the
        nets, the count they need and the configured limit -- not the bridge."""
        allowed = CFG["layout"]["channel_tracks"]
        self.assertEqual(allowed, 1)  # the table's "config allows 1"
        for name, (need, nets) in self.TRACKS.items():
            self.assertIn(name, self.limits, f"{name} places instead of naming its limit")
            m = re.search(self.TRACKS_RE, self.limits[name])
            self.assertIsNotNone(m, self.limits[name])
            self.assertEqual((m.group(1), int(m.group(2)), int(m.group(3))), (repr(nets), need, allowed), name)
            self.assertNotIn("poly bridge", self.limits[name], name)

    def test_poly_bridge_refusals_name_full_height_stripes_and_gate_net(self):
        """xor2_1, xnor2_1 and mux2_1 stop one limit later, at the poly bridge:
        a gate net over adjacent devices whose NMOS and PMOS finger counts
        differ cannot share a bridge unless the stripes run the full height."""
        for name, gate in self.BRIDGE.items():
            self.assertIn(name, self.limits, f"{name} places instead of naming its limit")
            self.assertIn(f"gate net {gate} {self.BRIDGE_TEXT}", self.limits[name], name)
            self.assertNotIn("channel tracks", self.limits[name], name)


class GreedyFallback(unittest.TestCase):
    """The first-fit pairing `order_strips` falls back to when the bounded
    search exhausts its step cap (strips too large to search): at each
    position the lowest gate net and device indices win, and each strip
    independently takes the first orientation that continues its chain, or
    the first orientation at all when only breaking ones remain. The cap
    fires only on strips far larger than any census cell, so the fallback is
    asserted directly (the way NotchPredicate asserts its predicate), on a
    pairing with repeated gate nets and a break in each strip at a position
    where the other strip continues -- the tie-breaking the fallback owns,
    frozen from the nested-scan implementation it replaces (issue #269)."""

    def dev(self, kind, l, g, r, fingers=1):
        return (kind, l, g, r, 500 * fingers, fingers)

    def test_search_cap_offers_the_greedy_pairing_once(self):
        nd = [self.dev("n", "X", "A", "Y"), self.dev("n", "Y", "B", "Z")]
        pd = [self.dev("p", "P", "A", "Q"), self.dev("p", "Q", "B", "R")]
        greedy = gl._greedy_pairing(nd, pd)
        with patch.object(gl, "_pairings", return_value=None):
            self.assertEqual(list(gl.order_strips(nd, pd)), [greedy])
        # If the cap fires at budget one, greedy has already been offered.
        zero = gl._pairings(nd, pd, 0, cap=300_000)
        with patch.object(gl, "_pairings", side_effect=[zero, None]):
            tried = list(gl.order_strips(nd, pd))
            self.assertCountEqual(tried, zero)
            self.assertEqual(tried.count(greedy), 1)

    def test_repeated_gates_and_asymmetric_breaks(self):
        ndevs = [self.dev("n", "Y", "A", "Z", fingers=2),  # even fingers: the chain ends on its left net
                 self.dev("n", "Y", "A", "X"),
                 self.dev("n", "M", "B", "K"),  # no free B device continues X: the NMOS strip parts here
                 self.dev("n", "K", "B", "W")]
        pdevs = [self.dev("p", "Q", "A", "Z"),
                 self.dev("p", "Z", "A", "V"),
                 self.dev("p", "V", "B", "T"),  # continues its chain where the NMOS strip parts ...
                 self.dev("p", "R", "B", "S")]  # ... and parts where the NMOS strip continues
        self.assertEqual(gl._greedy_pairing(ndevs, pdevs), (
            [(0, "Y", "Z"), (1, "Y", "X"), (2, "M", "K"), (3, "K", "W")], (2,),
            [(0, "Q", "Z"), (1, "Z", "V"), (2, "V", "T"), (3, "R", "S")], (3,),
        ))

    def test_matching_finger_multisets_pair_equal_fingers_inside_a_gate(self):
        ndevs = [self.dev("n", "X_i", "A", "n1", fingers=4),
                 self.dev("n", "S0_b", "S0", "VSS", fingers=1),
                 self.dev("n", "n3", "S0", "n4", fingers=4),
                 self.dev("n", "n7", "S0", "n8", fingers=4)]
        pdevs = [self.dev("p", "n11", "A", "VDD", fingers=4),
                 self.dev("p", "S0_b", "S0", "VDD", fingers=1),
                 self.dev("p", "n9", "S0", "n10", fingers=4),
                 self.dev("p", "n11", "S0", "VDD", fingers=4)]
        nord, _, pord, _ = gl._greedy_pairing(ndevs, pdevs)
        self.assertEqual([ndevs[i][2] for i, _, _ in nord], ["A", "S0", "S0", "S0"])
        self.assertEqual([ndevs[i][5] for i, _, _ in nord], [pdevs[j][5] for j, _, _ in pord])


class UnequalFingerCounts(unittest.TestCase):
    """A gate net whose devices cannot share the larger netlist finger count
    (the shorter width does not divide on the grid) falls back to each
    device's own netlist count (issue #170): the gate net's columns become a
    block of max(n, p) columns, the shorter device occupies only the first
    few, the remaining block columns carry no channel for it (the diffusion
    node spans them, the poly clears the strip), and a PMOS device with
    NMOS-free finger columns gets a second poly bridge above the PMOS strip.
    No width is ever rounded.

    The three stack shapes the issue measured on the 5 nm grid (740 nm vs
    three PMOS fingers, 1480 nm vs six, 1120 nm vs three NMOS fingers) refused
    on channel-track capacity until issue #384's single-stage three-input
    construction placed them; their tests read the unequal fold back from
    that drawing, and the
    inverter fixtures exercise 3-vs-1 and 2-vs-1 blocks in both directions."""

    NOR3 = {"name": "x_nor3_1", "family": "nor3", "drive": 1,
            "inputs": ["A", "B", "C"], "outputs": {"Y": "!(A+B+C)"}}
    NOR3D2 = {"name": "x_nor3_2", "family": "nor3", "drive": 2,
              "inputs": ["A", "B", "C"], "outputs": {"Y": "!(A+B+C)"}}
    NAND3 = {"name": "x_nand3_1", "family": "nand3", "drive": 1,
             "inputs": ["A", "B", "C"], "outputs": {"Y": "!(A*B*C)"}}
    INVP3 = {"name": "x_inv_p3", "family": "inv", "drive": 1,
             "inputs": ["A"], "outputs": {"Y": "!A"}}
    INVN3 = {"name": "x_inv_n3", "family": "inv", "drive": 1,
             "inputs": ["A"], "outputs": {"Y": "!A"}}

    def cfg5(self, unit_n, unit_p, cell):
        """5 nm grid, the SG13CMOS5L sizing class from the issue (units and
        finger caps), one cell."""
        cfg = copy.deepcopy(CFG)
        cfg["process"].update(grid_nm=5, unit_n_nm=unit_n, unit_p_nm=unit_p,
                              finger_max_n=1000, finger_max_p=1200)
        cfg["cells"] = [copy.deepcopy(cell)]
        return cfg

    def p3_cfg(self):
        # PMOS 2430 nm ng=3 (3 x 810 nm) opposite an NMOS 740 nm ng=1: 740
        # does not divide by 3 x 5, so the counts stay unequal.
        cfg = self.cfg5(740, 2430, self.INVP3)
        cfg["layout"].update(n_diff_y0_nm=350, p_diff_top_margin_nm=330)
        return cfg

    def n3_cfg(self):
        # NMOS 2100 nm ng=3 (3 x 700 nm) opposite a PMOS 1120 nm ng=1: 1120
        # does not divide by 3 x 5 either -- the fold in the other direction.
        cfg = self.cfg5(2100, 1120, self.INVN3)
        cfg["layout"].update(n_diff_y0_nm=350, p_diff_top_margin_nm=330)
        return cfg

    def stripes(self, S, lay):
        """One poly stripe per gate column, left to right (width poly_width_nm,
        taller than wide; the bridges are wider than tall)."""
        pw = lay["rules"]["poly_width_nm"]
        return sorted((b for b in S.boxes if b[0] == "gatpoly"
                       and b[3] - b[1] == pw and b[4] - b[2] > pw), key=lambda b: b[1])

    def crossings(self, S, lay, strip):
        """Per gate column: the channel height where its stripe crosses the
        strip's activ (the transistor width drawn there), else 0."""
        edge = lay["n_diff_y0_nm"] if strip == "n" else lay["row_height_nm"] - lay["p_diff_top_margin_nm"]
        i = 2 if strip == "n" else 4  # activ box edge anchored on the strip's outer edge
        runs = [b for b in S.boxes if b[0] == "activ" and b[i] == edge]
        out = []
        for s in self.stripes(S, lay):
            h = 0
            for r in runs:
                if s[1] < r[3] and r[1] < s[3] and s[2] < r[4] and r[2] < s[4]:
                    h = max(h, r[4] - r[2])
            out.append(h)
        return out

    def test_pmos_heavier_fallback_places_with_a_top_bridge(self):
        cfg = self.p3_cfg()
        S, W, H = gl.layout_cell(cfg["cells"][0], cfg["process"], cfg["layout"])
        self.assertEqual((W, H), (5 * 420, 3360))  # 3 gate columns + 2 pitches
        R, lay = cfg["layout"]["rules"], cfg["layout"]
        p_y1 = H - lay["p_diff_top_margin_nm"]
        bridges = [b for b in S.boxes if b[0] == "gatpoly" and b[4] - b[2] == R["poly_width_nm"] and b[3] - b[1] > R["poly_width_nm"]]
        self.assertEqual(len(bridges), 1)
        self.assertGreaterEqual(bridges[0][2], p_y1 + R["poly_to_activ_nm"])  # above the PMOS strip
        # the NMOS-free columns' stripes stop above the NMOS diffusion instead
        # of crossing it, poly_to_activ clear of the tallest run they pass
        n_y0, ss = lay["n_diff_y0_nm"], self.stripes(S, lay)
        self.assertEqual(ss[0][2], n_y0 - R["poly_endcap_nm"])      # column 0 crosses both strips
        for s in ss[1:]:
            self.assertEqual(s[2], n_y0 + 740 + R["poly_to_activ_nm"])

    def test_nmos_heavier_fallback_places_with_the_low_bridge(self):
        cfg = self.n3_cfg()
        S, W, H = gl.layout_cell(cfg["cells"][0], cfg["process"], cfg["layout"])
        self.assertEqual((W, H), (5 * 420, 3360))
        R, lay = cfg["layout"]["rules"], cfg["layout"]
        bridges = [b for b in S.boxes if b[0] == "gatpoly" and b[4] - b[2] == R["poly_width_nm"] and b[3] - b[1] > R["poly_width_nm"]]
        self.assertEqual(len(bridges), 1)  # the usual bridge below the NMOS strip
        self.assertLessEqual(bridges[0][4], lay["n_diff_y0_nm"] - R["poly_to_activ_nm"])
        # the PMOS-free columns' stripes stop below the PMOS diffusion
        p_y1 = H - lay["p_diff_top_margin_nm"]
        for s in self.stripes(S, lay)[1:]:
            self.assertEqual(s[4], p_y1 - 1120 - R["poly_to_activ_nm"])

    def test_reordered_pmos_blocks_reach_the_contact_height_limit(self):
        cell = {"name": "x_and", "family": "and2", "drive": 1,
                "inputs": ["A", "B"], "outputs": {"Y": "!(!A+!B)"}}
        cfg = self.cfg5(350, 1440, cell)
        # Gates A, B, B_b, A_b need 2, 2, 3, 3 columns. Indexing both
        # device lists by the NMOS order truncates the final PMOS bridge.
        with shared_fold_forced(), \
                self.assertRaisesRegex(gl.PlaceError, r"diffusion 175 nm tall is too short for a contact: NMOS on gate A "):
            gl.generate(cfg)

    def test_poly_stop_clears_adjacent_diffusion_on_both_strips(self):
        buf = {"name": "x_buf", "family": "buf", "drive": 2,
               "inputs": ["A"], "outputs": {"Y": "A"}}
        for n, p in ((500, 2430), (2430, 500)):
            cfg = self.cfg5(n, p, buf)
            lay = cfg["layout"]
            # The third stripe is beside a step from 500 to 1000 nm.
            # Its lateral gap to the tall run is 60 nm or exactly 70 nm.
            for pitch, height in ((550, 1000), (570, 500)):
                with self.subTest(n=n, p=p, pitch=pitch):
                    lay.update(gate_pitch_nm=pitch, row_height_nm=4200, channel_tracks=2)
                    shapes, _, _ = layout_of(buf, cfg)
                    stripe = self.stripes(shapes, lay)[2]
                    gap = lay["rules"]["poly_to_activ_nm"]
                    if n < p:
                        self.assertEqual(stripe[2], lay["n_diff_y0_nm"] + height + gap)
                    else:
                        self.assertEqual(stripe[4], lay["row_height_nm"] - lay["p_diff_top_margin_nm"] - height - gap)

    def test_stopped_stripe_must_fit_endcap_and_clearance(self):
        for cfg, row, pmos_only in ((self.p3_cfg(), 4540, True), (self.n3_cfg(), 4810, False)):
            cell, lay = cfg["cells"][0], cfg["layout"]
            with self.subTest(cell=cell["name"]):
                lay.update(row_height_nm=row, n_diff_y0_nm=1120, p_diff_top_margin_nm=1120)
                lay["rules"]["poly_endcap_nm"] = 700
                assert_place_error(self, cfg, cell["name"], "stopped poly stripe", "680 nm",
                                   "poly_to_activ_nm=70 nm", "poly_endcap_nm=700 nm", cli=True)

                # The channel is 750 nm wide here. Both stopped stripes fit
                # exactly when the two rules divide it into 680 nm and 70 nm.
                lay["rules"]["poly_endcap_nm"] = 680
                shapes, _, _ = layout_of(cell, cfg)
                n_run, = strip_runs(shapes, lay, "n")
                p_run, = strip_runs(shapes, lay, "p")
                _, second, third = self.stripes(shapes, lay)
                for stripe in (second, third):
                    tip = stripe[2] if pmos_only else stripe[4]
                    self.assertEqual((tip - n_run[4], p_run[2] - tip),
                                     (70, 680) if pmos_only else (680, 70))

    def test_diffusion_break_follows_the_entire_unequal_block(self):
        buf = {"name": "x_buf", "family": "buf", "drive": 2,
               "inputs": ["A"], "outputs": {"Y": "A"}}
        for n, p, strip in ((500, 2430, "n"), (2430, 500, "p")):
            with self.subTest(strip=strip):
                cfg = self.cfg5(n, p, buf)
                lay = cfg["layout"]
                lay.update(gate_pitch_nm=550, row_height_nm=4200, channel_tracks=2)
                with gc.forced_break(strip, 1):
                    shapes, _, _ = layout_of(buf, cfg)
                # The shorter first device ends after one crossing. Its tail
                # extends across two more columns before the diffusion breaks.
                first, second = strip_runs(shapes, lay, strip)
                stripes = self.stripes(shapes, lay)
                self.assertLess(stripes[2][3], first[3])
                self.assertLess(first[3], second[1])
                self.assertLess(second[1], stripes[3][1])
                self.assertEqual(self.crossings(shapes, lay, strip),
                                 [500, 0, 0, 1000, 0, 0, 0, 0, 0])

    def test_two_finger_fallback_contacts_fit_on_the_grid(self):
        for n, p, row, stack in ((745, 1760, 3360, [470, 810]),
                                 (1700, 1125, 4200, [2885, 3225, 3565])):
            with self.subTest(n=n, p=p):
                cell = self.INVP3 if n < p else self.INVN3
                cfg = self.cfg5(n, p, cell)
                lay = cfg["layout"]
                lay.update(row_height_nm=row, n_diff_y0_nm=350, p_diff_top_margin_nm=330)
                data = gl.generate(cfg)[cell["name"] + ".gds"]
                contacts = [(xs, ys) for layer, dt, xs, ys in read_gds_boxes(data)
                            if [layer, dt] == lay["layers"]["cont"]]
                grid = cfg["process"]["grid_nm"]
                self.assertTrue(all(v % grid == 0 for xs, ys in contacts for v in xs + ys))
                # All cuts of the first node in the odd-height strip survive
                # snapping, centred within one grid step of equal enclosure.
                lo, hi = (350, 350 + n) if n < p else (row - 330 - p, row - 330)
                first_cut_x = lay["gate_pitch_nm"] - lay["rules"]["cont_nm"] // 2
                self.assertEqual(sorted(min(ys) for xs, ys in contacts
                                        if min(xs) == first_cut_x and lo <= min(ys) < hi), stack)

    def test_fallback_refuses_when_no_grid_point_meets_contact_enclosure(self):
        cfg = self.cfg5(305, 1760, self.INVP3)
        cfg["layout"]["rules"]["activ_enc_cont_nm"] = 72
        # A 160 nm cut would fit at y=472 or 473, both off the 5 nm grid.
        with self.assertRaisesRegex(gl.PlaceError, r"cannot enclose a 160 nm contact on the 5 nm grid"):
            gl.generate(cfg)

    def test_drawn_width_equals_netlist_width_and_unused_columns_do_not_cross(self):
        """Read the emitted poly/activ intersections per strip, count them per
        device and sum their channel widths against gen_netlists' own device
        list: a tail column that drew a crossing would be an extra transistor
        even though the fold bookkeeping summed correctly."""
        sys.path.insert(0, str(LAYOUT.parent / "design"))
        import gen_netlists as gn
        for cfg, nfing, pfing in ((self.p3_cfg(), 1, 3), (self.n3_cfg(), 3, 1)):
            cell, proc, lay = cfg["cells"][0], cfg["process"], cfg["layout"]
            S, W, H = gl.layout_cell(cell, proc, lay)
            want = {(d[0], d[2]): (d[4], d[5]) for d in gn.build(cell, proc).devices}
            self.assertEqual(want, {("n", "A"): (740 if nfing == 1 else 2100, nfing),
                                    ("p", "A"): (2430 if pfing == 3 else 1120, pfing)})
            for strip, fingers, per in (("n", nfing, 740 if nfing == 1 else 700),
                                        ("p", pfing, 810 if pfing == 3 else 1120)):
                cr = self.crossings(S, lay, strip)
                self.assertEqual(cr, [per] * fingers + [0] * (3 - fingers), strip)
                self.assertEqual(sum(cr), want[("n" if strip == "n" else "p", "A")][0])

    def test_tail_columns_introduce_no_node_transition(self):
        """The shorter device's block columns carry its tail diffusion node:
        the strip's activ stays one run across the whole block, so the unused
        columns neither break the chain nor add a source/drain edge."""
        cfg = self.p3_cfg()
        S, _, _ = gl.layout_cell(cfg["cells"][0], cfg["process"], cfg["layout"])
        lay = cfg["layout"]
        for strip in ("n", "p"):
            edge = lay["n_diff_y0_nm"] if strip == "n" else lay["row_height_nm"] - lay["p_diff_top_margin_nm"]
            i = 2 if strip == "n" else 4
            runs = [b for b in S.boxes if b[0] == "activ" and b[i] == edge]
            self.assertEqual(len(runs), 1, f"{strip} strip is not one run")

    def test_series_tail_uses_one_contact_site_per_island(self):
        for cell, n, p, pitch, short_strip in (
                (cell_named("sg13g2_nand2_1"), 365, 2430, 420, "n"),
                (NOR2, 2430, 370, 550, "p")):
            with self.subTest(cell=cell["name"]):
                cfg = self.cfg5(n, p, cell)
                lay = cfg["layout"]
                lay.update(row_height_nm=4200, gate_pitch_nm=pitch, channel_tracks=1)
                shapes, _, _ = layout_of(cell, cfg)
                # The series strip has two single fingers and three islands.
                # Its complement has six real crossings and seven islands.
                for strip in ("n", "p"):
                    run, = strip_runs(shapes, lay, strip)
                    sites = sorted({(x0 + x1) // 2 for layer, x0, y0, x1, y1 in shapes.boxes
                                    if layer == "cont" and run[2] <= y0 and y1 <= run[4]})
                    columns = (1, 4, 7) if strip == short_strip else range(1, 8)
                    self.assertEqual(sites, [c * pitch for c in columns])

                # A real break splits the series node n1 into two islands.
                with gc.forced_break(short_strip, 1):
                    assert_place_error(self, cfg, "nets ['Y', 'n1'] need 2 channel tracks")

    def assert_stack_places_after_the_fold(self, cell, n_cross, p_cross):
        """The fold drew each device's own finger count (the channel width per
        gate column, read back from the drawing), and the single-stage
        three-input construction of issue #384 then places the stack where the
        router stopped at three channel tracks. With that construction
        declined, the refusal is that limit again."""
        cfg = self.cfg5(740, 1120, cell)
        name = cell["name"]
        first = gl.generate(cfg)[name + ".gds"]
        self.assertEqual(gl.generate(copy.deepcopy(cfg))[name + ".gds"], first)
        S, _, _ = gl.layout_cell(cfg["cells"][0], cfg["process"], cfg["layout"])
        self.assertEqual(self.crossings(S, cfg["layout"], "n"), n_cross)
        self.assertEqual(self.crossings(S, cfg["layout"], "p"), p_cross)
        with patch.object(gl, "_single_stage_three_input", return_value=None):
            assert_place_error(self, cfg, name, "need 3 channel tracks, config allows 1", cli=True)

    def test_three_finger_complement_folds_and_places(self):
        """740 nm NMOS opposite three PMOS fingers (the nor3 shape)."""
        self.assert_stack_places_after_the_fold(self.NOR3, [740, 0, 0] * 3, [1120] * 9)

    def test_six_finger_complement_with_diffusion_breaks_folds_and_places(self):
        """Drive 2: a six-finger PMOS stack, parted at every boundary, beside two-finger NMOS."""
        self.assert_stack_places_after_the_fold(self.NOR3D2, [740, 740, 0, 0, 0, 0] * 3, [1120] * 18)

    def test_pmos_fold_direction_folds_and_places(self):
        """1120 nm PMOS opposite three NMOS fingers (the nand3 shape)."""
        self.assert_stack_places_after_the_fold(self.NAND3, [740] * 9, [1120, 0, 0] * 3)

    def test_demo_nor4_1_places_at_10_nm(self):
        """The historical 10 nm demo, a four-finger PMOS over a one-finger
        NMOS, places on one track since issue #384 parted the pin's strap in
        the NMOS strip at the rail drops; it used to stop at 4 tracks."""
        cell = {"name": "demo_nor4_1", "family": "nor4", "drive": 1,
                "inputs": ["A", "B", "C", "D"], "outputs": {"Y": "!(A+B+C+D)"}}
        cfg = one_cell_cfg(cell)
        with run_config(cfg) as (run, gds):
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertTrue(read_gds_boxes((gds / "demo_nor4_1.gds").read_bytes()))
        S, W, _ = gl.layout_cell(cell, cfg["process"], cfg["layout"])
        self.assertEqual(W, (2 + 4 * 4 + 3 * 3) * cfg["layout"]["gate_pitch_nm"])  # three three-pitch gaps

    def test_unequal_count_output_is_byte_deterministic(self):
        for cfg in (self.p3_cfg(), self.n3_cfg()):
            name = cfg["cells"][0]["name"]
            a = gl.generate(cfg)
            self.assertEqual(a[name + ".gds"], gl.generate(copy.deepcopy(cfg))[name + ".gds"])
            self.assertTrue(read_gds_boxes(a[name + ".gds"]))


def m1_components(S):
    """Metal1 boxes grouped into connected components: two boxes whose edges
    touch or that overlap are one conductor, the way extraction merges
    abutting metal."""
    boxes = [b[1:] for b in S.boxes if b[0] == "metal1"]
    parent = list(range(len(boxes)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, a in enumerate(boxes):
        for j in range(i):
            b = boxes[j]
            if a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]:
                parent[find(i)] = find(j)
    return boxes, [find(i) for i in range(len(boxes))]


def m1_label_root(S, text):
    """`m1_components(S)`, and the root of the component carrying the
    `metal1_label` `text`."""
    boxes, roots = m1_components(S)
    lx, ly = next((x, y) for lay, x, y, t in S.labels if lay == "metal1_label" and t == text)
    root = next(roots[i] for i, b in enumerate(boxes) if b[0] <= lx <= b[2] and b[1] <= ly <= b[3])
    return boxes, roots, root


def assert_m1_spacing(tc, boxes, roots, space):
    for i, rect in enumerate(boxes):
        for j in range(i):
            if roots[i] != roots[j]:
                tc.assertFalse(gl._overlap_or_close(rect, boxes[j], space), (rect, boxes[j]))


def merged_runs(boxes, *layers):
    """For every row and every column between two box edges, the merged
    [start, end] runs that each of `layers` covers there, one list per layer."""
    for along, across in ((1, 2), (2, 1)):
        edges = sorted({b[k] for b in boxes if b[0] in layers for k in (across, across + 2)})
        for lo, hi in zip(edges, edges[1:]):
            row = []
            for layer in layers:
                runs = []
                for a, b in sorted((b[along], b[along + 2]) for b in boxes
                                   if b[0] == layer and b[across] <= lo and hi <= b[across + 2]):
                    if runs and a <= runs[-1][1]:
                        runs[-1][1] = max(runs[-1][1], b)
                    else:
                        runs.append([a, b])
                row.append(runs)
            yield row


def min_width(S, layer):
    """The narrowest place of a layer's merged shapes: the shortest run they
    cover along any row or any column. The boxes that draw a shape do not each
    have to be as wide as the layer's minimum, but what they merge into does."""
    return min(b - a for (runs,) in merged_runs(S.boxes, layer) for a, b in runs)


def min_space(S, one, other):
    """The least distance between the merged shapes of layer `one` and those
    of `other` (the same layer: its own space). Two shapes side by side are
    measured along the row or column they share, two that are not, from corner
    to corner."""
    gaps = [gap for ones, others in merged_runs(S.boxes, one, other) for p in ones for q in others
            for gap in (q[0] - p[1], p[0] - q[1]) if gap >= 0]
    for _, ax0, ay0, ax1, ay1 in (b for b in S.boxes if b[0] == one):
        for _, bx0, by0, bx1, by1 in (b for b in S.boxes if b[0] == other):
            dx, dy = max(bx0 - ax1, ax0 - bx1), max(by0 - ay1, ay0 - by1)
            if dx > 0 and dy > 0:
                gaps.append(math.hypot(dx, dy))
    return min(gaps)


def m1_route(S, text):
    """(Metal1 boxes, contacts under them) of the component carrying a
    net label: reading the drawn geometry, not the generator's bookkeeping."""
    boxes, roots, root = m1_label_root(S, text)
    comp = [b for i, b in enumerate(boxes) if roots[i] == root]
    conts = [c for c in S.boxes if c[0] == "cont"
             and any(c[1] < b[2] and b[0] < c[3] and c[2] < b[3] and b[1] < c[4] for b in comp)]
    return comp, conts


def cont_on_poly(S, cont):
    return any(cont[1] < p[3] and p[1] < cont[3] and cont[2] < p[4] and p[2] < cont[4]
               for p in S.boxes if p[0] == "gatpoly")


def assert_driven_route(tc, S, net, row_height):
    """Assert that a driven internal gate net is one Metal1 conductor reaching
    both its gate poly contact and its driving NMOS and PMOS drain contacts."""
    _, conts = m1_route(S, net)
    tc.assertTrue(any(cont_on_poly(S, c) for c in conts), f"no gate contact on the {net} route")
    mid = row_height // 2
    diffs = [c for c in conts if not cont_on_poly(S, c)]
    tc.assertTrue(any((c[2] + c[4]) // 2 < mid for c in diffs), f"{net} does not reach the NMOS strip")
    tc.assertTrue(any((c[2] + c[4]) // 2 > mid for c in diffs), f"{net} does not reach the PMOS strip")


def poly_component(S, rect):
    """The gate poly rectangles connected to `rect`, by touch or overlap."""
    polys = [b[1:] for b in S.boxes if b[0] == "gatpoly"]
    found, todo = {rect}, [rect]
    while todo:
        r = todo.pop()
        for q in polys:
            if q not in found and gl._overlap_or_close(r, q, 1):
                found.add(q)
                todo.append(q)
    return found


def assert_poly_linked(tc, S, net):
    """`net` is two Metal1 conductors, one on each strip's drains, joined by
    one gate poly component and by nothing else: each has one contact on that
    poly, in the break. For a cell of the `S5L_MUX_XOR` row. Returns (the two
    contacts, the poly)."""
    lay = S5L_MUX_XOR["layout"]
    boxes, roots = m1_components(S)
    assert_m1_spacing(tc, boxes, roots, lay["rules"]["m1_space_nm"])
    lower, cuts = m1_route(S, net)
    cut, = [c[1:] for c in cuts if cont_on_poly(S, c)]
    poly = poly_component(S, next(b[1:] for b in S.boxes if b[0] == "gatpoly"
                                  and gl._overlap_or_close(b[1:], cut, 0)))
    on_poly = sorted((c[1:] for c in S.boxes if c[0] == "cont"
                      and any(gl._overlap_or_close(c[1:], q, 0) for q in poly)), key=lambda c: c[1])
    tc.assertEqual(len(on_poly), 2)
    tc.assertEqual(on_poly[0], cut)
    other = next(roots[i] for i, b in enumerate(boxes) if gl._overlap_or_close(b, on_poly[1], 0))
    upper = [b for i, b in enumerate(boxes) if roots[i] == other]
    tc.assertFalse(set(upper) & set(lower))
    for metal, upper_strip in ((lower, False), (upper, True)):
        drains = [c for c in S.boxes if c[0] == "cont" and not cont_on_poly(S, c)
                  and any(gl._overlap_or_close(c[1:], b, 0) for b in metal)]
        tc.assertTrue(drains)
        tc.assertEqual({c[2] > lay["row_height_nm"] // 2 for c in drains}, {upper_strip})
    return on_poly, poly


class DrivenGateRoute(unittest.TestCase):
    """A gate whose net is also driven from diffusion -- buf's internal Y_i,
    the first stage's output feeding the second stage's gate -- is a terminal
    of that net's Metal1 route, not a standalone labelled pad (issue #201).
    Before the fix this exact fixture generated cleanly and LVS split Y_i:
    6 layout nets for the reference's 5, one net.split, two device.unmatched,
    with the pad's left edge 515 nm from its track's right edge."""

    def buf_cfg(self, **layout_over):
        cfg = copy.deepcopy(CFG)
        cfg["process"].update(grid_nm=5, unit_n_nm=900, unit_p_nm=2430)
        cfg["layout"].update(row_height_nm=4200, gate_pitch_nm=550, channel_tracks=2)
        cfg["layout"].update(layout_over)
        cfg["cells"] = [{"name": "buf", "family": "buf", "drive": 2,
                         "inputs": ["A"], "outputs": {"Y": "A"}}]
        return cfg

    def buf_layout(self, cfg):
        """The buffer of `cfg`, a `buf_cfg()`: (shapes, width, height)."""
        return gl.layout_cell(cfg["cells"][0], cfg["process"], cfg["layout"])

    def test_driven_gate_is_a_terminal_of_its_nets_route(self):
        cfg = self.buf_cfg()
        S, _, _ = self.buf_layout(cfg)
        assert_driven_route(self, S, "Y_i", cfg["layout"]["row_height_nm"])

    def test_metal1_covers_contacts_wider_than_the_wire(self):
        # The tight buffer lands its driven gate on the track. The taller
        # buffer reaches its gate through a riser.
        tight = one_cell_cfg(cell_named("fx_buf_1", T1_FIXTURE["cells"]), T1_FIXTURE)
        for cfg, driven_net in ((tight, "X_i"), (self.buf_cfg(), "Y_i")):
            name = cfg["cells"][0]["name"]
            with self.subTest(cell=name):
                lay = cfg["layout"]
                lay["rules"]["m1_width_nm"] = 140
                self.assertEqual(lay["rules"]["cont_nm"], 160)
                data = gl.generate(cfg)[name + ".gds"]
                shapes, _, height = self.buf_layout(cfg)
                shapes.boxes = gds_rectangles(data, lay)
                assert_driven_route(self, shapes, driven_net, height)
                metal, roots = m1_components(shapes)
                assert_m1_spacing(self, metal, roots, lay["rules"]["m1_space_nm"])
                cuts = [box[1:] for box in shapes.boxes if box[0] == "cont"]
                uncovered = [(x0, y0, x1, y1) for x0, y0, x1, y1 in cuts
                             if not any(left <= x0 and bottom <= y0 and right >= x1 and top >= y1
                                        for left, bottom, right, top in metal)]
                self.assertEqual(uncovered, [])

    def test_input_gate_keeps_its_standalone_pad(self):
        S, _, _ = self.buf_layout(self.buf_cfg())
        comp, conts = m1_route(S, "A")
        self.assertEqual(len(conts), 1, "an input pad should carry exactly its gate contact")
        self.assertTrue(cont_on_poly(S, conts[0]))

    def test_nets_stay_separate_conductors(self):
        S = self.buf_layout(self.buf_cfg())[0]
        seen = set()
        for text in ("A", "Y_i", "Y", "VSS", "VDD"):
            root = m1_label_root(S, text)[2]
            self.assertNotIn(root, seen, f"{text} shares Metal1 with another labelled net")
            seen.add(root)

    def test_placed_buffer_is_byte_deterministic(self):
        cfg = self.buf_cfg()
        self.assertEqual(gl.generate(cfg), gl.generate(self.buf_cfg()))

    def test_retry_connects_driven_gate_after_crowded_pairing_refuses(self):
        cfg = self.buf_cfg(gate_pitch_nm=420)
        with patch.object(gl, "MAX_LAYOUT_ATTEMPTS", 1):
            assert_place_error(self, cfg, "buf", regex=r"riser|gate contact of A", cli=True)
        S, _, H = self.buf_layout(cfg)
        assert_driven_route(self, S, "Y_i", H)

    def test_break_selected_buffer_beside_inverter_is_placed_or_refused(self):
        """A buffer on A beside an inverter on B needs an automatic diffusion
        break (issue #169 review). Its internal gate net Y_i must either be
        one conductor with the first stage's drains, or the cell must be
        refused naming Y_i and the riser -- never drawn with Y_i's pad as an
        island (the split LVS reports as net.split)."""
        cfg = copy.deepcopy(CFG)
        cfg["layout"].update(row_height_nm=6200, gate_pitch_nm=840, channel_tracks=5)
        cfg["cells"] = [{"name": "probe", "family": "probe", "drive": 1,
                         "inputs": ["A", "B"], "outputs": {"Y": "A", "Z": "!B"}}]
        try:
            S, W, H = gl.layout_cell(cfg["cells"][0], cfg["process"], cfg["layout"])
        except gl.PlaceError as e:
            self.assertIn("Y_i", str(e))
            self.assertIn("riser", str(e))
            return
        assert_driven_route(self, S, "Y_i", cfg["layout"]["row_height_nm"])


def notch_layers(cfg=CFG):
    """The per-strip layer tables the notch predicate checks, from the config:
    activ on both strips, psd and the n-well on the PMOS strip only (the deck
    models no nsd space rule), each entry as (hang_nm, threshold_nm)."""
    R = cfg["layout"]["rules"]
    act = R["cont_nm"] // 2 + R["activ_enc_cont_nm"]
    return {
        "n": {"activ": (act, R["activ_space_nm"])},
        "p": {"activ": (act, R["activ_space_nm"]),
              "psd": (act + R["sd_enc_activ_nm"], R["psd_space_nm"]),
              "nwell": (act + R["nwell_enc_pactiv_nm"], R["nwell_space_nm"])},
    }


class NotchPredicate(unittest.TestCase):
    """A valley in a strip's height profile is a re-entrant notch whose
    legality is per run, per layer and per strip (issue #86): a short run of k
    columns leaves an opening of k * gate_pitch_nm - 2 * hang in each layer
    drawn over it, legal when the opening is <= 0 (the taller neighbours'
    shapes merge) or >= that layer's space minimum. The table below is the
    shipped rules' verdicts; the rows the generator admits or refuses are
    also measured, not just asserted -- see the controls in layout/drc/controls/.
    No cell reachable through design/gen_netlists.py produces a notched
    profile, so the predicate is asserted directly."""

    def hit(self, prof, pitch, strip):
        r = gl._notch_violation(prof, pitch, notch_layers()[strip])
        return None if r is None else r[:3]

    def valley(self, k):
        return [1000] + [500] * k + [1000]

    def test_band_table(self):
        # (pitch, k, NMOS verdict, PMOS verdict); None = admitted, otherwise
        # (layer, opening, threshold)
        table = [
            (420, 1, ("activ", 120, 210), ("activ", 120, 210)),  # the shipped refusal is correct
            (420, 2, None, ("psd", 180, 310)),                   # strip-asymmetric: same valley, one strip fine
            (420, 3, None, ("nwell", 340, 620)),
            (420, 4, None, None),
            (560, 1, None, None),                                # implant/well openings go negative: merged
            (600, 1, None, None),                                # the pitch notch-pmos-p600-merged was recorded at
            (840, 1, None, ("psd", 180, 310)),                   # an activ-only check would wrongly admit this
            (1000, 1, None, ("nwell", 80, 620)),                 # the n-well is the binding layer here
        ]
        for pitch, k, n, p in table:
            prof = self.valley(k)
            self.assertEqual(self.hit(prof, pitch, "n"), n, f"P={pitch} k={k} NMOS")
            self.assertEqual(self.hit(prof, pitch, "p"), p, f"P={pitch} k={k} PMOS")

    def test_band_edges(self):
        self.assertIsNone(self.hit(self.valley(1), 510, "n"))   # opening exactly 210 == activ_space_nm
        self.assertEqual(self.hit(self.valley(1), 500, "n"), ("activ", 200, 210))  # one below refuses
        self.assertIsNone(self.hit(self.valley(1), 660, "p"))   # psd opening exactly 0: shapes touch
        self.assertIsNone(self.hit(self.valley(1), 280, "p"))   # every opening <= 0: merged, no notch

    def test_no_valley_no_check(self):
        self.assertIsNone(self.hit([500], 420, "n"))              # single run
        self.assertIsNone(self.hit([500, 1000], 420, "n"))        # monotone up
        self.assertIsNone(self.hit([1000, 1000, 500], 420, "n"))  # monotone down
        self.assertIsNone(self.hit([500, 1000, 500], 420, "n"))   # a peak, not a notch
        self.assertIsNone(self.hit([500, 1000, 500], 420, "p"))   # ...on either strip

    def test_two_valleys(self):
        prof = [1000, 500, 1000, 500, 1000]
        self.assertEqual(self.hit(prof, 420, "n"), ("activ", 120, 210))  # the first valley refuses
        self.assertIsNone(self.hit(prof, 840, "n"))                      # both admitted at the wider pitch

    def test_wide_short_run_scales_the_opening(self):
        # k counts columns: a two-column valley at the shipped pitch leaves a
        # 540 nm activ opening where a one-column valley leaves 120 nm
        self.assertIsNone(self.hit(self.valley(2), 420, "n"))
        self.assertEqual(self.hit(self.valley(1), 420, "n"), ("activ", 120, 210))

    def test_unequal_tall_heights_either_side(self):
        # the notch is shallower on one side; the rule is depth-independent, so
        # the verdict depends only on the opening
        self.assertEqual(self.hit([1000, 500, 700], 420, "n"), ("activ", 120, 210))
        self.assertIsNone(self.hit([1000, 500, 700], 640, "n"))  # 640 - 300 = 340 >= 210


class ForcedNotch(unittest.TestCase):
    """End-to-end refusal and admission, with a strip's drawn profile forced
    the way issue #86's original measurement forced it (no reachable cell
    notches, so the profile cannot arise on its own). The forcing is the
    control generator's own `forced_strip_profile` -- the code the recorded
    controls in layout/drc/controls/ were produced with."""

    def force(self, strip, prof, notch_off=False):
        """The shared forcing (`gen_controls.forced_strip_profile`), entered
        for the rest of the test: `prof` handed back for `strip`'s devices --
        and, for drawing a refused notch (the DRC controls), the check itself."""
        self.enterContext(gc.forced_strip_profile(strip, prof, notch_off))

    def test_pmos_notch_refused_naming_cell_strip_layer_and_numbers(self):
        cfg = wide_cfg(pitch=840)
        self.force("p", [800, 500, 800])
        assert_place_error(
            self, cfg,
            "x_and2_1",                                   # the cell
            "PMOS strip height profile [800, 500, 800]",  # the strip and the profile
            "psd",                                        # the offending layer
            "180 nm",                                     # the opening: 840 - 2 * (150 + 180)
            "310 nm",                                     # the threshold: psd_space_nm
        )
        # the identical valley on the NMOS strip is fine -- psd/nwell do not
        # bind there and activ admits it; only the PMOS strip refuses the cell
        self.assertIsNone(gl._notch_violation([800, 500, 800], 840, notch_layers()["n"]))

    def test_admitted_nmos_notch_places_and_draws(self):
        cfg = wide_cfg(pitch=840)
        self.force("n", [1000, 500, 1000])
        S, W, H = gl.layout_cell(cfg["cells"][0], cfg["process"], cfg["layout"])
        self.assertEqual(W, 5 * 840)
        runs = strip_runs(S, cfg["layout"], "n")
        self.assertEqual(sorted(b[4] - b[2] for b in runs), [500, 1000, 1000])  # the notch is really drawn

    def test_admitted_pmos_merged_valley_places_and_draws(self):
        """issue #114: the `opening <= 0` merged admit, measured as
        layout/drc/controls/notch-pmos-p600-merged. The shipped inv_4 device
        set at pitch 600 with the PMOS strip forced to [800, 500, 800, 800]:
        activ admits on the >= threshold arm (600 - 300 = 300 >= 210) while
        psd (600 - 660 = -60) and nwell (600 - 920 = -320) merge, so the
        predicate admits the row with the check live."""
        cfg = copy.deepcopy(CFG)
        cfg["layout"]["gate_pitch_nm"] = 600
        cell = next(c for c in cfg["cells"] if c["name"] == "sg13g2_inv_4")
        self.force("p", [800, 500, 800, 800])
        S, W, H = gl.layout_cell(cell, cfg["process"], cfg["layout"])
        self.assertEqual(W, 6 * 600)  # (N + 2) * pitch for N = 4 columns
        R = cfg["layout"]["rules"]
        hang = R["cont_nm"] // 2 + R["activ_enc_cont_nm"]
        pitch = cfg["layout"]["gate_pitch_nm"]
        runs = strip_runs(S, cfg["layout"], "p")
        self.assertEqual(sorted(b[4] - b[2] for b in runs), [500, 800, 800])  # the merged valley is really drawn
        self.assertEqual(sorted(b[3] - b[1] for b in runs),                     # runs [800] [500] [800 800]:
                         [pitch + 2 * hang, pitch + 2 * hang, 2 * pitch + 2 * hang])  # the tall side is two columns
        self.assertIsNone(gl._notch_violation([800, 500, 800, 800], 600, notch_layers()["p"]))

    def test_pmos_nwell_notch_is_bridged_not_refused(self):
        """issue #387: at pitch 1000 the valley [800, 500, 800] leaves 80 nm in
        the n-well (1000 - 2 * 460), inside the 620 nm forbidden band, while
        activ (700) and psd (340) clear their minimums. The well is deepened
        over the valley to the taller neighbours, so it draws as one rectangle
        per run of the *bridged* profile, with no opening left; the notch
        predicate itself still reports the raw valley."""
        cfg = wide_cfg(pitch=1000)
        self.force("p", [800, 500, 800])
        self.assertEqual(gl._notch_violation([800, 500, 800], 1000, notch_layers()["p"])[0], "nwell")
        S, W, H = gl.layout_cell(cfg["cells"][0], cfg["process"], cfg["layout"])
        R = cfg["layout"]["rules"]
        nwell = [b for b in S.boxes if b[0] == "nwell"]
        self.assertEqual(len(nwell), 1)          # one merged well, no valley left
        self.assertEqual(len({b[2] for b in nwell}), 1)
        # the diffusion still draws the real valley: only the well is bridged
        runs = strip_runs(S, cfg["layout"], "p")
        self.assertEqual(sorted(b[4] - b[2] for b in runs), [500, 800, 800])
        self.assertLessEqual(nwell[0][2], min(b[2] for b in runs if b[4] - b[2] == 800) - R["nwell_enc_pactiv_nm"])

    def test_bridged_nwell_profile_fills_to_the_shorter_neighbour(self):
        lay = notch_layers()["p"]["nwell"]
        hang, thr = lay
        self.assertEqual(gl._bridged_nwell_profile([1000, 500, 800], 1000, hang, thr), [1000, 800, 800])
        self.assertEqual(gl._bridged_nwell_profile([1000, 800, 500], 1000, hang, thr), [1000, 800, 500])  # monotone step
        self.assertEqual(gl._bridged_nwell_profile([1000, 500, 1000, 600, 800], 1000, hang, thr),
                         [1000, 1000, 1000, 800, 800])
        # the consumer's s5l_mux2_1 PMOS profile (issue #387 AC1) fills flat
        self.assertEqual(gl._bridged_nwell_profile([1120] * 6 + [560, 560] + [1120] * 3, 500, hang, thr),
                         [1120] * 11)
        # an opening that clears the minimum, or merges, is left alone
        self.assertEqual(gl._bridged_nwell_profile([800, 500, 800], 1600, hang, thr), [800, 500, 800])
        self.assertEqual(gl._bridged_nwell_profile([800, 500, 800], 840, hang, thr), [800, 500, 800])


SHARED_A = {"name": "x_shared_1", "family": "nand2", "drive": 1, "inputs": ["A", "B", "C"],
            "outputs": {"Y": "!(A*B)", "Z": "!(A*C)"}}  # gate net A drives two devices
TWO_OUT = {"name": "x_twoout_1", "family": "inv", "drive": 1, "inputs": ["A"],
           "outputs": {"Y1": "!A", "Y2": "!A"}}


class SharedGateNet(unittest.TestCase):
    """Issue #386: one gate net feeding the columns of two different devices.

    Devices that sit side by side in the gate order are one gate: a poly bridge
    joins their stripes and they get a single pad. A split net that is not
    side by side is refused under its own name (the old message is gone)."""

    def pairings(self, cell):
        c = gl.gn.build(cell, CFG["process"])
        nd = [d for d in c.devices if d[0] == "n"]
        pd = [d for d in c.devices if d[0] == "p"]
        return nd, pd

    def test_shared_gate_cells_place(self):
        for cell in (SHARED_A, TWO_OUT):
            with self.subTest(cell=cell["name"]):
                S, W, H = layout_of(cell, one_cell_cfg(cell))
                self.assertEqual([t for _, _, _, t in S.labels if t == "A"], ["A"])  # one pad, one label
                self.assertGreater(W, 0)

    def test_bridge_joins_the_adjacent_columns(self):
        """The poly bridge runs under the NMOS strip across every column of the
        two devices that share A, so extraction sees one gate net."""
        cfg = one_cell_cfg(SHARED_A)
        S, _, _ = layout_of(SHARED_A, cfg)
        R, pw = cfg["layout"]["rules"], cfg["layout"]["rules"]["poly_width_nm"]
        n_y0 = cfg["layout"]["n_diff_y0_nm"]
        bridges = [b for b in S.boxes if b[0] == "gatpoly" and b[4] - b[2] == pw and b[4] < n_y0]
        wide = max(bridges, key=lambda b: b[3] - b[1])
        stripes = sorted(b for b in S.boxes if b[0] == "gatpoly" and b[3] - b[1] == pw and b[4] - b[2] > 1000)
        self.assertGreater(wide[3] - wide[1], 2 * cfg["layout"]["gate_pitch_nm"])
        self.assertEqual(sum(wide[1] <= b[1] and b[3] <= wide[3] for b in stripes), 2)  # the two A stripes, not B or C

    def test_adjacent_pairing_is_tried_within_the_attempt_budget(self):
        """Within a break budget the side-by-side pairings sort first, so one
        is among the MAX_LAYOUT_ATTEMPTS drawn; a cell with no repeated gate
        net has nothing split, so its pick is left alone."""
        nd, pd = self.pairings(SHARED_A)
        self.assertIn(0, [gl._split_gates(p, nd) for p in gl.order_strips(nd, pd)])
        inv = gl.gn.build(CFG["cells"][0], CFG["process"])
        nd1 = [d for d in inv.devices if d[0] == "n"]
        pd1 = [d for d in inv.devices if d[0] == "p"]
        for p in gl.order_strips(nd1, pd1):
            self.assertEqual(gl._split_gates(p, nd1), 0)

    def test_split_gate_net_named(self):
        nd, pd = self.pairings(SHARED_A)
        split = next(p for p in gl._pairings(nd, pd, 1, cap=300_000) if gl._split_gates(p, nd))
        with self.assertRaises(gl.PlaceError) as cm:
            gl._layout_pairing(SHARED_A, CFG["process"], CFG["layout"], nd, pd, split)
        self.assertIn("gate net A", str(cm.exception))
        self.assertIn("not adjacent", str(cm.exception))
        self.assertNotIn("one track model", str(cm.exception))

    def test_gate_run_starts_shared_by_pairing_and_drawing(self):
        self.assertEqual(gl._gate_run_starts([]), [])
        self.assertEqual(gl._gate_run_starts(["A"]), [0])
        self.assertEqual(gl._gate_run_starts(["A", "A"]), [0])
        self.assertEqual(gl._gate_run_starts(["A", "B", "C"]), [0, 1, 2])
        self.assertEqual(gl._gate_run_starts(["A", "A", "B", "A"]), [0, 2, 3])
        self.assertEqual(gl._gate_run_starts(["B", "A", "B", "A"]), [0, 1, 2, 3])
        nd, pd = self.pairings(SHARED_A)
        adj = next(p for p in gl.order_strips(nd, pd) if [nd[i][2] for i, _, _ in p[0]] == ["B", "A", "A", "C"])
        with patch.object(gl, "_gate_run_starts", wraps=gl._gate_run_starts) as helper:
            self.assertEqual(gl._split_gates(adj, nd), 0)
            gl._layout_pairing(SHARED_A, CFG["process"], CFG["layout"], nd, pd, adj, allow_shared=True)
        self.assertEqual(helper.call_count, 2)
        self.assertEqual([c.args for c in helper.call_args_list], [(["B", "A", "A", "C"],), (["B", "A", "A", "C"],)])

    def test_multiple_split_gates_name_alphabetically_first(self):
        nd = [("n", "VSS", g, f"n{k}", 500, 1) for k, g in enumerate(["B", "A", "B", "A"])]
        pd = [("p", "VDD", g, f"p{k}", 500, 1) for k, g in enumerate(["B", "A", "B", "A"])]
        nord = [(k, d[1], d[3]) for k, d in enumerate(nd)]
        pord = [(k, d[1], d[3]) for k, d in enumerate(pd)]
        pairing = (nord, (1, 2, 3), pord, (1, 2, 3))
        self.assertEqual(gl._split_gates(pairing, nd), 2)
        with self.assertRaises(gl.PlaceError) as cm:
            gl._layout_pairing(SHARED_A, CFG["process"], CFG["layout"], nd, pd, pairing)
        self.assertIn("gate net A", str(cm.exception))
        self.assertIn("not adjacent", str(cm.exception))

    def test_adjacent_finger_mismatch_preserves_position_order(self):
        nd = [("n", "VSS", g, f"n{k}", 500, 1) for k, g in enumerate(["B", "B", "A", "A"])]
        pd = [("p", "VDD", g, f"p{k}", 500 * (2 if k in (1, 3) else 1), 2 if k in (1, 3) else 1)
              for k, g in enumerate(["B", "B", "A", "A"])]
        nord = [(k, d[1], d[3]) for k, d in enumerate(nd)]
        pord = [(k, d[1], d[3]) for k, d in enumerate(pd)]
        pairing = (nord, (1, 2, 3), pord, (1, 2, 3))
        self.assertEqual(gl._split_gates(pairing, nd), 0)
        with self.assertRaises(gl.PlaceError) as cm:
            gl._layout_pairing(SHARED_A, CFG["process"], CFG["layout"], nd, pd, pairing)
        self.assertIn("gate net B", str(cm.exception))
        self.assertIn("poly bridge needs full-height stripes", str(cm.exception))

    def test_demo_xor2_names_a_different_limit(self):
        """The demo xor2 no longer reaches the old refusal: on a taller-device
        process its ordinary pairings stop on a different named limit, and the
        cell places by the plan of `InputInvertersPadRun`."""
        cfg = copy.deepcopy(CFG)
        cfg["process"].update(unit_n_nm=1000, unit_p_nm=1600, finger_max_n=1000, finger_max_p=1600)
        cfg["layout"]["row_height_nm"] = 5000
        xor = next(c for c in DESIGN_CELLS if c["name"] == "demo_xor2_1")
        self.assertEqual([*gl.generate({**cfg, "cells": [xor]})], ["demo_xor2_1.gds"])
        with patch.object(gl, "_folded_stack", return_value=None), self.assertRaises(gl.PlaceError) as cm:
            gl.generate({**cfg, "cells": [xor]})
        self.assertNotIn("drives the columns of two different devices", str(cm.exception))
        self.assertIn("channel tracks", str(cm.exception))  # the n-well notch (#169) is bridged since #387


class Failures(unittest.TestCase):
    def test_unplaceable_cell_named_and_nothing_written(self):
        cfg = copy.deepcopy(CFG)
        cfg["cells"].append({"name": "x_xor2_1", "family": "xor2", "drive": 1, "inputs": ["A", "B"], "outputs": {"X": "(A^B)"}})
        assert_place_error(self, cfg, "x_xor2_1", "poly bridge needs full-height stripes", cli=True)  # the n-well notch is bridged since #387; #385 fold stops xor2 at the bridge limit

    def test_row_too_short(self):
        cfg = copy.deepcopy(CFG)
        cfg["layout"]["row_height_nm"] = 2000
        assert_place_error(self, cfg)


class T1Fixture(unittest.TestCase):
    """Issues #171, #256 and #257: the consumer shapes (buffer, folded nand2,
    folded nor2) on a 3360 nm row at 420 nm pitch, margins 350/330, from a
    committed synthetic config so the consumer case is exercised here without
    reading another repo.

    Reconciled #171 result after #256 (PR #341), #257 (PR #265), #347 and
    #349: `fx_buf_1` places on one channel track via direct vertical join on
    aligned single-column nets, straddling gate pads and outer-column
    vertical-bar offsets; `fx_buf_2`, `demo_buf_2` and `demo_and2_1` place
    through a bounded strip-pairing retry (#349); `fx_buf_4` places on one
    channel track via disjoint horizontal spans sharing one track height over
    the same bounded retry (#347). The four folded shapes (`fx_nand2_1`,
    `fx_nand2_2`, `fx_nor2_1`, `fx_nor2_2`) place since issue #384 drew them
    on Metal1 alone with the two-input stack's alternating contact rows
    (`SingleStageTwoInputStack`, row 0004-R1 of spec 0004); before that each
    exited 3 with `nets ['Y', 'n1'] need 2 channel tracks, config allows 1`
    and wrote no partial GDS. `FoldedSeriesInterleave` pins what the
    channel-track router alone still does with them."""

    FOLDED = ("fx_nand2_1", "fx_nand2_2", "fx_nor2_1", "fx_nor2_2")

    def one(self, cell, tracks):
        cfg = one_cell_cfg(cell, T1_FIXTURE)
        cfg["layout"]["channel_tracks"] = tracks
        return cfg

    def test_geometry_is_the_consumer_sizing(self):
        lay = T1_FIXTURE["layout"]
        self.assertEqual((lay["row_height_nm"], lay["gate_pitch_nm"], lay["n_diff_y0_nm"], lay["p_diff_top_margin_nm"]),
                         (3360, 420, 350, 330))
        self.assertEqual([c["name"] for c in T1_FIXTURE["cells"]],
                         ["fx_buf_1", "fx_buf_2", "fx_buf_4", "fx_nand2_1", "fx_nand2_2", "fx_nor2_1", "fx_nor2_2"])

    def assert_placed_buffer_geometry(self, S, W, H, lay, grid):
        R = lay["rules"]
        assert_driven_route(self, S, "X_i", H)
        # Input A keeps its standalone gate contact.
        _, a_conts = m1_route(S, "A")
        self.assertEqual(len(a_conts), 1)
        self.assertTrue(cont_on_poly(S, a_conts[0]))
        # All five labelled nets stay electrically separate conductors.
        seen = {}
        for net in ("A", "X_i", "X", "VSS", "VDD"):
            root = m1_label_root(S, net)[2]
            self.assertNotIn(root, seen.values(), f"{net} shares Metal1 with another labelled net")
            seen[net] = root
        # Different Metal1 conductors clear m1_space_nm; signal shapes clear cell boundaries by half-space.
        boxes, roots = m1_components(S)
        rail_roots = {seen["VSS"], seen["VDD"]}
        for i, ra in enumerate(boxes):
            if roots[i] not in rail_roots:
                self.assertGreaterEqual(ra[0], R["m1_space_nm"] // 2)
                self.assertLessEqual(ra[2], W - R["m1_space_nm"] // 2)
        assert_m1_spacing(self, boxes, roots, R["m1_space_nm"])
        # Every contact sits on the process grid.
        for layer, x0, y0, x1, y1 in S.boxes:
            if layer == "cont":
                self.assertEqual([v % grid for v in (x0, y0, x1, y1)], [0, 0, 0, 0])
        # External pins sit on the 420 nm routing grid (only internal X_i may sit off-grid).
        off_pins = [item for item in off_grid_labels(S, lay["gate_pitch_nm"]) if item[0] != "X_i"]
        self.assertEqual(off_pins, [])

    def test_fx_buf_1_places_deterministically_with_driven_route_and_separate_output(self):
        cell = cell_named("fx_buf_1", T1_FIXTURE["cells"])
        lay = T1_FIXTURE["layout"]
        grid = T1_FIXTURE["process"]["grid_nm"]
        first = gl.generate(self.one(cell, 1))["fx_buf_1.gds"]
        self.assertTrue(read_gds_boxes(first))
        for _ in range(2):
            with run_config(self.one(cell, 1)) as (r, gds):
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual((gds / "fx_buf_1.gds").read_bytes(), first)
        for tracks in (1, 2, 3):
            with self.subTest(channel_tracks=tracks):
                cfg = self.one(cell, tracks)
                self.assertEqual(gl.generate(cfg)["fx_buf_1.gds"], first)
                S, W, H = gl.layout_cell(cell, cfg["process"], cfg["layout"])
                self.assertEqual((W, H), (4 * lay["gate_pitch_nm"], lay["row_height_nm"]))
                self.assert_placed_buffer_geometry(S, W, H, lay, grid)

    def test_preferred_fx_buf_1_pairing_refuses_when_full_width_input_cannot_reach_grid(self):
        cfg = self.one(cell_named("fx_buf_1", T1_FIXTURE["cells"]), 1)
        cfg["layout"]["rules"]["m1_width_nm"] = 210
        with patch.object(gl, "MAX_LAYOUT_ATTEMPTS", 1):
            assert_place_error(self, cfg, "fx_buf_1", "no Metal1-clean spot for the gate contact of A", cli=True)

    def test_fx_buf_4_places_deterministically_with_shared_track_and_both_output_columns(self):
        cell = cell_named("fx_buf_4", T1_FIXTURE["cells"])
        lay = T1_FIXTURE["layout"]
        R, grid = lay["rules"], T1_FIXTURE["process"]["grid_nm"]
        first = gl.generate(self.one(cell, 1))["fx_buf_4.gds"]
        self.assertTrue(read_gds_boxes(first))
        for _ in range(2):
            with run_config(self.one(cell, 1)) as (r, gds):
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual((gds / "fx_buf_4.gds").read_bytes(), first)
        for tracks in (1, 2, 3):
            with self.subTest(channel_tracks=tracks):
                cfg = self.one(cell, tracks)
                self.assertEqual(gl.generate(cfg)["fx_buf_4.gds"], first)
                S, W, H = gl.layout_cell(cell, cfg["process"], cfg["layout"])
                self.assertEqual((W, H), (11 * lay["gate_pitch_nm"], lay["row_height_nm"]))
                self.assert_placed_buffer_geometry(S, W, H, lay, grid)
                # Output X connects both interior output diffusion columns on NMOS and PMOS.
                _, x_conts = m1_route(S, "X")
                mid = H // 2
                n_cols = {(c[1] + c[3]) // 2 for c in x_conts if (c[2] + c[4]) // 2 < mid}
                p_cols = {(c[1] + c[3]) // 2 for c in x_conts if (c[2] + c[4]) // 2 > mid}
                self.assertEqual(len(n_cols), 2)
                self.assertEqual(n_cols, p_cols)
                # X and X_i share one horizontal track height in the channel with >= m1_space_nm horizontal gap.
                mw = R["m1_width_nm"]
                xi_boxes, _ = m1_route(S, "X_i")
                x_boxes, _ = m1_route(S, "X")
                xi_bars = [b for b in xi_boxes if b[3] - b[1] == mw and b[2] - b[0] > mw]
                x_bars = [b for b in x_boxes if b[3] - b[1] == mw and b[2] - b[0] > mw]
                shared = [(a, b) for a in xi_bars for b in x_bars if (a[1], a[3]) == (b[1], b[3])]
                self.assertTrue(shared, "expected X_i and X horizontal spans to share one track height")
                xi_x0 = min(a[0] for a, _ in shared)
                xi_x1 = max(a[2] for a, _ in shared)
                x_x0 = min(b[0] for _, b in shared)
                x_x1 = max(b[2] for _, b in shared)
                gap = max(x_x0 - xi_x1, xi_x0 - x_x1)
                self.assertGreaterEqual(gap, R["m1_space_nm"])

    def test_later_track_fit_refusals_retry_after_an_initial_notch(self):
        cell = {"name": "mixed", "family": "buf", "drive": 4,
                "inputs": ["A", "B"], "outputs": {"X": "A", "Y": "!B"}}
        cfg = self.one(cell, 1)
        cfg["process"].update(unit_n_nm=540, unit_p_nm=720)
        cfg["layout"].update(gate_pitch_nm=600, row_height_nm=3600)

        # The first two pairings used to notch the well; the n-well is bridged
        # now (#387), so refuse them synthetically to keep this retry premise.
        # The next two exhaust their dedicated tracks and still fail with
        # sharing. Keep the first error.
        real = gl._layout_pairing
        seen = []

        def refuse_first_two(*a, **k):
            if not k.get("allow_shared") and len(seen) < 2:
                seen.append(a[-1])
                raise gl.PlaceError("cell 'mixed': synthetic opening of 280 nm in nwell")
            return real(*a, **k)

        with patch.object(gl, "MAX_LAYOUT_ATTEMPTS", 4), \
                patch.object(gl, "_layout_pairing", side_effect=refuse_first_two):
            assert_place_error(self, cfg, "opening of 280 nm in nwell")

        # The fifth pairing fits with sharing. Retry only the track-fit
        # refusals, in their original order, after exhausting dedicated tracks.
        seen.clear()
        with patch.object(gl, "_layout_pairing", side_effect=refuse_first_two) as draw, run_config(cfg) as (r, gds):
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(read_gds_boxes((gds / "mixed.gds").read_bytes()))
        calls = draw.call_args_list
        dedicated = [call.args[-1] for call in calls if not call.kwargs.get("allow_shared")]
        shared = [call.args[-1] for call in calls if call.kwargs.get("allow_shared")]
        self.assertEqual(len(dedicated), gl.MAX_LAYOUT_ATTEMPTS)
        self.assertEqual(shared, dedicated[2:5])
        self.assertTrue(all(call.kwargs.get("allow_shared") for call in calls[len(dedicated):]))

    def test_fx_buf_4_rejects_shared_span_whose_gate_extension_violates_spacing(self):
        cell = cell_named("fx_buf_4", T1_FIXTURE["cells"])
        # Base diffusion spans still clear by > 1000 nm, but the 200 nm gap between
        # X_i's driven-gate extension and X violates a 210 nm m1_space_nm rule.
        cfg = self.one(cell, 1)
        cfg["layout"]["rules"]["m1_space_nm"] = 210
        assert_place_error(self, cfg, "fx_buf_4", "need 2 channel tracks, config allows 1", cli=True)

        # A forced pairing whose base diffusion spans are disjoint ((340..1340) vs
        # (2440..4280)) but whose stage-2 gate block sits inside X's span must refuse.
        c = gl.gn.build(cell, T1_FIXTURE["process"])
        nd = [d for d in c.devices if d[0] == "n"]
        pd = [d for d in c.devices if d[0] == "p"]
        bad_pairing = ([(0, "X_i", "VSS"), (1, "X", "VSS")], (1,),
                       [(0, "X_i", "VDD"), (1, "X", "VDD")], (1,))
        self.assertIn(bad_pairing, gl._pairings(nd, pd, len(nd) - 1, cap=300_000))
        with patch.object(gl, "order_strips", return_value=[bad_pairing]), self.assertRaises(gl.PlaceError):
            gl.layout_cell(cell, T1_FIXTURE["process"], self.one(cell, 1)["layout"])

    def test_fx_buf_4_exhaustive_pairings_place_six_of_thirty_two(self):
        cell = cell_named("fx_buf_4", T1_FIXTURE["cells"])
        proc = T1_FIXTURE["process"]
        lay = self.one(cell, 1)["layout"]
        c = gl.gn.build(cell, proc)
        nd = [d for d in c.devices if d[0] == "n"]
        pd = [d for d in c.devices if d[0] == "p"]
        pairings = gl._pairings(nd, pd, len(nd) - 1, cap=300_000)
        self.assertEqual(len(pairings), 32)
        placed = 0
        for pairing in pairings:
            with patch.object(gl, "order_strips", return_value=[pairing]):
                try:
                    S, W, H = gl.layout_cell(cell, proc, lay)
                except gl.PlaceError:
                    continue
                placed += 1
                self.assertEqual((W, H), (11 * lay["gate_pitch_nm"], lay["row_height_nm"]))
                self.assert_placed_buffer_geometry(S, W, H, lay, proc["grid_nm"])
        self.assertEqual(placed, 6)

    def test_the_four_folded_shapes_place_deterministically(self):
        """Issue #384: each folded shape places at every setting with the
        same bytes across two independent CLI runs, all five labels on the
        routing grid, and `Y` a conductor of its own."""
        lay = T1_FIXTURE["layout"]
        for cell in T1_FIXTURE["cells"]:
            if cell["name"] not in self.FOLDED:
                continue
            first = gl.generate(self.one(cell, 1))[cell["name"] + ".gds"]
            self.assertTrue(read_gds_boxes(first), cell["name"])
            for tracks in (1, 2, 3):
                with self.subTest(cell=cell["name"], channel_tracks=tracks):
                    cfg = self.one(cell, tracks)
                    self.assertEqual(gl.generate(cfg)[cell["name"] + ".gds"], first)
                    S, W, H = gl.layout_cell(cell, cfg["process"], cfg["layout"])
                    self.assertEqual((W, H), ((13 if cell["drive"] == 2 else 9) * lay["gate_pitch_nm"], lay["row_height_nm"]))
                    self.assertEqual(off_grid_labels(S, lay["gate_pitch_nm"]), [])
                    boxes, roots = m1_components(S)
                    assert_m1_spacing(self, boxes, roots, lay["rules"]["m1_space_nm"])
                    self.assertEqual(len({m1_label_root(S, t)[2] for t in ("A", "B", "Y", "VSS", "VDD")}), 5)
            for _ in range(2):
                with run_config(self.one(cell, 1)) as (r, gds):
                    self.assertEqual(r.returncode, 0, r.stderr)
                    self.assertEqual((gds / f"{cell['name']}.gds").read_bytes(), first)

    def test_failure_is_deterministic_and_writes_no_gds(self):
        # The strap constructions of the folded stacks are switched off: left
        # to its pairings and channel tracks alone, the router refuses this
        # cell the same way at every draw, and the fallback is never reached.
        cfg = self.one(cell_named("fx_nand2_1", T1_FIXTURE["cells"]), 2)
        with patch.object(gl, "_folded_stack", return_value=None), \
                patch.object(gl, "_layout_pairing", wraps=gl._layout_pairing) as draw, run_config(cfg) as (r, gds):
            self.assertEqual(r.returncode, 3)
            self.assertEqual(r.stderr, "gen_layouts: cannot place: cell 'fx_nand2_1': "
                                       "Metal1 of Y overlaps n1 (routing model cannot separate them)\n")
            self.assertFalse(gds.exists())
        self.assertEqual(draw.call_count, gl.MAX_LAYOUT_ATTEMPTS)
        tried = [call.args[-1] for call in draw.call_args_list]
        for i, pairing in enumerate(tried):
            self.assertNotIn(pairing, tried[:i])

    def test_first_success_stops_at_the_first_budget_and_draw(self):
        cfg = self.one(cell_named("fx_buf_1", T1_FIXTURE["cells"]), 1)
        with (patch.object(gl, "_pairings", wraps=gl._pairings) as search,
              patch.object(gl, "_layout_pairing", wraps=gl._layout_pairing) as draw):
            gl.generate(cfg)
        draw.assert_called_once()
        search.assert_called_once()
        self.assertEqual(search.call_args.args[2], 0)

    def test_retry_places_eight_pitch_cells_deterministically(self):
        for name, cells, base, attempts in (
                ("fx_buf_2", T1_FIXTURE["cells"], T1_FIXTURE, 3),
                ("demo_buf_2", DESIGN_CELLS, CFG, 3),
                ("demo_and2_1", DESIGN_CELLS, CFG, 9),
        ):
            with self.subTest(cell=name):
                cfg = one_cell_cfg(cell_named(name, cells), base)
                with patch.object(gl, "_layout_pairing", wraps=gl._layout_pairing) as draw, run_config(cfg) as (r, gds):
                    self.assertEqual(r.returncode, 0, r.stderr)
                    self.assertEqual(draw.call_count, attempts)
                    first = (gds / f"{name}.gds").read_bytes()
                with run_config(cfg) as (r, gds):
                    self.assertEqual(r.returncode, 0, r.stderr)
                    self.assertEqual((gds / f"{name}.gds").read_bytes(), first)
                # The VSS rail in the emitted GDS spans the full cell width.
                rail = cfg["layout"]["rules"]["rail_width_nm"]
                self.assertIn(("metal1", 0, -rail // 2, 8 * 420, rail // 2),
                              gds_rectangles(first, cfg["layout"]))
                for tracks in (2, 3):
                    cfg["layout"]["channel_tracks"] = tracks
                    _, width, _ = gl.layout_cell(cfg["cells"][0], cfg["process"], cfg["layout"])
                    self.assertEqual(width, 8 * 420)


class FoldedSeriesInterleave(unittest.TestCase):
    """Issue #257, re-measured after the diffusion break (#169) merged: the
    break does not lift the folded nand2/nor2 rows of `t1_row3360.json`. A
    folded series device alternates its two terminals on successive
    boundaries (l r l ...), so the internal node `n1` and the output `Y`
    interleave *inside the series device's own columns* -- a break lands
    between devices, where neither net is, so no ordering separates them:
    whichever net takes the upper channel track, the other's far-side stubs
    cross its band inside that span. The measurement exhausts the model's
    own pairing search (`_pairings`: every ordering, orientation and break
    position) crossed with both track assignments -- the second reached by
    renaming `n1` ahead of `Y`, neither net being a gate, so the
    alphabetical track order is the only difference -- with `layout_cell`
    itself as the oracle.

    Since issue #384 the cells place: `_single_stage_two_input` straps the
    stack on alternating contact rows, whatever the pairing. That
    construction is switched off in the pairing counts here, so the oracle
    stays the channel-track router and its crossing, which row 0004-R1 of
    spec 0004 cites; the last test pins the construction's own result."""

    CELLS = [c for c in T1_FIXTURE["cells"] if c["family"] in ("nand2", "nor2")]

    def pairings(self, cell):
        """Every (n_order, n_breaks, p_order, p_breaks) the search space
        holds: `_pairings` at the maximum break budget (`len(nd) - 1`)."""
        c = gl.gn.build(cell, T1_FIXTURE["process"])
        nd = [d for d in c.devices if d[0] == "n"]
        pd = [d for d in c.devices if d[0] == "p"]
        cand = gl._pairings(nd, pd, len(nd) - 1, cap=300_000)
        self.assertIsNotNone(cand)
        return cand

    def renamed_build(self):
        """A `gn.build` with `n1` renamed ahead of `Y`, swapping the two
        channel tracks: neither net is a gate net, so the alphabetical track
        order is the only thing the rename changes."""
        build = gl.gn.build

        def patched(cell, proc, *floor):
            c = gl.gn.Cell(cell["name"], proc, *floor)
            c.devices = [(k, "An" if d == "n1" else d, g, "An" if s == "n1" else s, w, ng)
                         for (k, d, g, s, w, ng) in build(cell, proc, *floor).devices]
            return c

        return patched

    def outcomes(self, cell, tracks, pitch=None, row=None, straps=False, spellings=("n1", "An"), first=False):
        """Count layout_cell outcomes for each spelling of the internal net
        in `spellings`, over every pairing or (`first`) only the first. The
        strap constructions of the folded stacks are switched off unless
        `straps` says otherwise."""
        lay = copy.deepcopy(T1_FIXTURE["layout"])
        lay["channel_tracks"] = tracks
        if pitch is not None:
            lay["gate_pitch_nm"] = pitch
        if row is not None:
            lay["row_height_nm"] = row
        proc = T1_FIXTURE["process"]
        summary = {}
        for internal_net in spellings:
            counts = Counter()
            with patch.object(gl.gn, "build", gl.gn.build if internal_net == "n1" else self.renamed_build()), \
                    contextlib.ExitStack() as stack:
                if not straps:
                    stack.enter_context(patch.object(gl, "_folded_stack", return_value=None))
                # Each pairing embeds the terminal names from this build.
                pairings = self.pairings(cell)
                self.assertEqual(len(pairings), 32)
                for pairing in pairings[:1] if first else pairings:
                    with patch.object(gl, "order_strips", return_value=[pairing]):
                        try:
                            gl.layout_cell(cell, proc, lay)
                            verdict = "placed"
                        except gl.PlaceError as e:
                            verdict = str(e).partition(" (")[0]
                            if verdict.startswith("no Metal1-clean spot for the gate contact of "):
                                verdict = "gate-contact spot"
                    counts[verdict] += 1
            summary[internal_net] = counts
        return summary

    def test_exhausts_the_pairing_space_at_the_fixture_geometry(self):
        """The channel-track router alone: every candidate of all four cells
        fails, at the crossing or at the gate contact."""
        for cell in self.CELLS:
            for tracks in (2, 3):
                with self.subTest(cell=cell["name"], channel_tracks=tracks):
                    if cell["family"] == "nand2":
                        expected = {
                            "n1": {"Metal1 of Y overlaps n1": 8, "gate-contact spot": 24},
                            "An": {"Metal1 of An overlaps Y": 8, "gate-contact spot": 24},
                        }
                    else:
                        expected = {"n1": {"gate-contact spot": 32}, "An": {"gate-contact spot": 32}}
                    self.assertEqual(self.outcomes(cell, tracks), expected)

    def test_taller_rows_lift_nothing(self):
        """The channel-track router alone, on taller rows."""
        for cell in self.CELLS:
            for row in (4200, 4620):
                with self.subTest(cell=cell["name"], row_height_nm=row):
                    for counts in self.outcomes(cell, 2, row=row).values():
                        self.assertNotIn("placed", counts)

    def test_a_pitch_that_fits_the_pads_leaves_only_the_crossing(self):
        """At a 1260 nm pitch the 300 nm gate pads fit beside the poly
        stripes, so the pad-crowding failure of the 420 nm fixture drops out
        and every candidate of all four cells dies on the Y/n1 Metal1
        crossing itself: the crossing, not the pad, is the pitch- and
        row-height-independent limit of the channel-track router (the
        recorded README numbers)."""
        for cell in self.CELLS:
            with self.subTest(cell=cell["name"]):
                self.assertEqual(self.outcomes(cell, 2, pitch=1260),
                                 {"n1": {"Metal1 of Y overlaps n1": 32},
                                  "An": {"Metal1 of An overlaps Y": 32}})

    def test_the_strap_construction_places_every_candidate(self):
        """Issue #384: with the strap constructions on, all 32 pairings of
        each cell place at the fixture geometry -- the drawing does not
        depend on the pairing the search offers -- and the first pairing
        also places at three tracks, on the taller rows, at the 1260 nm
        pitch and under either spelling of the internal net."""
        for cell in self.CELLS:
            with self.subTest(cell=cell["name"], channel_tracks=2):
                counts = self.outcomes(cell, 2, straps=True, spellings=("n1",))
                self.assertEqual(counts, {"n1": Counter({"placed": 32})})
            for tracks, pitch, row in ((3, None, None), (2, None, 4200), (2, None, 4620), (2, 1260, None)):
                with self.subTest(cell=cell["name"], channel_tracks=tracks, pitch=pitch, row=row):
                    counts = self.outcomes(cell, tracks, pitch=pitch, row=row, straps=True, first=True)
                    self.assertEqual(counts, {"n1": Counter({"placed": 1}), "An": Counter({"placed": 1})})


class FoldedSeriesFingerInterleave(unittest.TestCase):
    """Issue #348 (operator ruling: test interleaved fingers inside the
    Metal1-only rule). Interleaving is modelled by splitting every folded
    device into single-finger devices, so the pairing search may order the
    fingers of the two series devices freely, with `layout_cell` as the
    oracle. Two measurements: (1) as the generator stands, most pairings are
    refused because a gate net drives the columns of devices that are not
    adjacent in the gate order, and the bridged remainder is refused at the
    gate contact or by a Metal1 crossing;
    (2) as an optimistic bound, each finger gets its own gate net (a gate
    join that costs nothing), and still no pairing places. If a generator
    change places one of these cells, these tests failing are the signal
    to re-measure the README entry "Interleaved fingers (#348)"."""

    CELLS = [c for c in T1_FIXTURE["cells"] if c["name"] in ("fx_nand2_1", "fx_nor2_1")]

    @staticmethod
    def split_build(rename_gates):
        build = gl.gn.build

        def patched(cell, proc, min_finger_nm=0):
            c = build(cell, proc, min_finger_nm)
            out = []
            for k, d, g, s, w, ng in c.devices:
                assert w % ng == 0, f"width {w} does not split into {ng} equal fingers"
                for i in range(ng):
                    out.append((k, d, f"{g}{i}" if rename_gates and i else g, s, w // ng, 1))
            c.devices = out
            return c

        return patched

    def verdicts(self, cell, rename_gates, budget):
        lay = copy.deepcopy(T1_FIXTURE["layout"])
        lay["channel_tracks"] = 2
        proc = T1_FIXTURE["process"]
        counts = Counter()
        with patch.object(gl.gn, "build", self.split_build(rename_gates)):
            c = gl.gn.build(cell, proc)
            nd = [d for d in c.devices if d[0] == "n"]
            pd = [d for d in c.devices if d[0] == "p"]
            cand = gl._pairings(nd, pd, budget, cap=300_000)
            self.assertTrue(cand)
            for pairing in cand:
                with patch.object(gl, "order_strips", return_value=[pairing]):
                    try:
                        gl.layout_cell(cell, proc, lay)
                        counts["placed"] += 1
                    except gl.PlaceError as e:
                        v = str(e).partition(" (")[0]
                        if v.startswith("no Metal1-clean spot for the gate contact of "):
                            v = "gate-contact spot"
                        elif v.startswith("gate net ") and "not adjacent in the gate order" in v:
                            v = "gate net not adjacent"
                        counts[v] += 1
        return counts

    def test_split_fingers_still_place_nothing_with_a_shared_gate_net(self):
        # Since #386 the generator bridges side-by-side same-gate devices, so
        # the pairings that keep a gate's fingers adjacent get past the
        # shared-gate refusal; the rest (16384 of 24576) are still refused.
        expected = {
            "fx_nand2_1": {"gate net not adjacent": 16384,
                           "gate-contact spot": 1632, "Metal1 of Y overlaps n1": 6560},
            "fx_nor2_1": {"gate net not adjacent": 16384,
                          "gate-contact spot": 6080, "Metal1 of Y overlaps n1": 2112},
        }
        for cell in self.CELLS:
            with self.subTest(cell=cell["name"]):
                self.assertEqual(dict(self.verdicts(cell, False, 3)), expected[cell["name"]])

    def test_free_gate_joins_still_place_nothing(self):
        for cell in self.CELLS:
            with self.subTest(cell=cell["name"]):
                # budget 3 is the generator's whole space for 4 split devices
                expected = {
                    "fx_nand2_1": {"gate-contact spot": 1488, "Metal1 of Y overlaps n1": 4656},
                    "fx_nor2_1": {"gate-contact spot": 6072, "Metal1 of Y overlaps n1": 72},
                }[cell["name"]]
                self.assertEqual(dict(self.verdicts(cell, True, 3)), expected)


class FoldedFourInputStack(unittest.TestCase):
    def test_sibling_row_places_both_stack_polarities_and_output_inverters(self):
        for family, pin, expr in (("nand4", "Y", "!(A*B*C*D)"), ("nor4", "Y", "!(A+B+C+D)"),
                                  ("and4", "X", "(A*B*C*D)"), ("or4", "X", "(A+B+C+D)")):
            cell = dict(name=f"s5l_{family}_1", family=family, drive=1, inputs=list("ABCD"), outputs={pin: expr})
            with self.subTest(family=family):
                shapes, _, h = layout_of(cell, T1_FIXTURE)
                self.assertEqual(h, 3360)
                boxes, roots = m1_components(shapes)
                assert_m1_spacing(self, boxes, roots, T1_FIXTURE["layout"]["rules"]["m1_space_nm"])
                # Four inputs, two rails, an output and the three series
                # junctions each form one conductor. A second stage adds
                # its driven gate as a separate conductor.
                pins = ["A", "B", "C", "D", "VSS", "VDD", pin]
                if pin == "X":
                    pins.append("X_i")
                    assert_driven_route(self, shapes, "X_i", h)
                self.assertEqual(len(set(roots)), len(pins) + 3)
                self.assertEqual(len({m1_label_root(shapes, p)[2] for p in pins}), len(pins))
                for _, x, y, label in shapes.labels:
                    if label in cell["inputs"] + [pin]:
                        pitch = T1_FIXTURE["layout"]["gate_pitch_nm"]
                        self.assertEqual((x % pitch, y % pitch), (0, 0), label)
                if family == "nand4":
                    evidence = LAYOUT / "drc" / "folded-stack" / f"{cell['name']}.gds"
                    self.assertEqual(gl.generate(one_cell_cfg(cell, T1_FIXTURE))[evidence.name],
                                     evidence.read_bytes())


class FoldedTwoInputStack(unittest.TestCase):
    """Issue #384: the two-input AND/OR shape -- a two-device folded series
    stack, parallel devices folded with the same finger count and an output
    inverter -- on the SG13CMOS5L 3360 nm row, from the pinned catalog
    entries of `s5l_and_or.json` (its process and layout blocks are
    `t1_row3360.json`'s). After every ordinary pairing refuses, the stack's
    internal net takes one strap over the series strip's channel-facing
    contact row (the four-input construction, PR #405), and the stage
    output's one run takes the channel side facing the parallel strip, with
    the stack's input pads on the other side: the channel floor when the
    parallel strip is the PMOS one (`s5l_and2_1`), the usual pad height when
    it is the NMOS one (`s5l_or2_1`).

    The drive-2 cells (`s5l_and2_2`, `s5l_or2_2`) put the same stack beside
    an inverter folded in two. Its output then has an island at each end of
    each strip: both islands take that strip's channel-facing contact row
    under one strap, the inverter's rail node between them keeps the
    rail-facing row and drops clear of the strap, and the two straps meet in
    the first column on one bar through the channel (issue #256's direct
    join). The output's bar leaves the inverter's first gate column no room
    for its pad, so the stage output's pad moves to the inverter's second
    finger."""

    PLACED = {"s5l_and2_1": "n", "s5l_or2_1": "p"}  # cell -> its series strip
    FOLDED_INVERTER = {"s5l_and2_2": "n", "s5l_or2_2": "p"}  # cell -> its series strip
    INVERTER_PITCHES = {1: 13, 2: 14, 3: 15, 4: 16}  # output-inverter fingers -> cell width, in gate pitches

    def one(self, cell, tracks=1):
        cfg = one_cell_cfg(cell_named(cell, S5L_AND_OR["cells"]), T1_FIXTURE)
        cfg["layout"]["channel_tracks"] = tracks
        return cfg

    def test_fixture_is_the_pinned_row_and_the_two_input_family(self):
        self.assertEqual([c["name"] for c in S5L_AND_OR["cells"]],
                         ["s5l_and2_1", "s5l_and2_2", "s5l_or2_1", "s5l_or2_2"])
        for key in ("process", "layout"):
            self.assertEqual(S5L_AND_OR[key], T1_FIXTURE[key], key)
        fold = [(d[0], d[5]) for d in gl.gn.build(S5L_AND_OR["cells"][0], T1_FIXTURE["process"]).devices]
        self.assertEqual(fold, [("n", 2), ("n", 2), ("p", 2), ("p", 2), ("n", 1), ("p", 1)])
        for cell in S5L_AND_OR["cells"]:
            fingers = {d[5] for d in gl.gn.build(cell, T1_FIXTURE["process"]).devices}
            self.assertEqual(fingers, {2} if cell["drive"] == 2 else {1, 2}, cell["name"])

    def test_drive_one_cells_place_deterministically_at_every_track_count(self):
        lay = T1_FIXTURE["layout"]
        for cell in self.PLACED:
            with self.subTest(cell=cell):
                entry = cell_named(cell, S5L_AND_OR["cells"])
                assert_evidence_bytes(self, entry, T1_FIXTURE)
                S, W, H = gl.layout_cell(entry, T1_FIXTURE["process"], T1_FIXTURE["layout"])
                self.assertEqual((W, H), (13 * lay["gate_pitch_nm"], lay["row_height_nm"]))

    def test_placed_geometry(self):
        H = T1_FIXTURE["layout"]["row_height_nm"]
        for cell, series in {**self.PLACED, **self.FOLDED_INVERTER}.items():
            with self.subTest(cell=cell):
                cfg = self.one(cell)
                S, _, _ = gl.layout_cell(cfg["cells"][0], cfg["process"], cfg["layout"])
                entry = cell_named(cell, S5L_AND_OR["cells"])
                R, pitch, n_y1, p_y0, gate_pad_y, low_pad_y, track_base, *_ = channel_levels(entry, T1_FIXTURE)
                mw = R["m1_width_nm"]
                boxes, roots = m1_components(S)
                assert_m1_spacing(self, boxes, roots, R["m1_space_nm"])
                assert_driven_route(self, S, "X_i", H)
                # A, B, X_i, X, VSS, VDD and the stack junction: one conductor each.
                named = {m1_label_root(S, p)[2] for p in ("A", "B", "X_i", "X", "VSS", "VDD")}
                self.assertEqual(len(set(roots)), len(named) + 1)
                junction = [b for i, b in enumerate(boxes) if roots[i] not in named]
                # The junction is one strap on the series strip's channel-facing half,
                # over its three diffusion nodes (the first device's middle, the second's ends).
                self.assertEqual(len(junction), 1)
                strap = junction[0]
                lay = T1_FIXTURE["layout"]
                lo, hi = (lay["n_diff_y0_nm"], n_y1) if series == "n" else (p_y0, H - lay["p_diff_top_margin_nm"])
                self.assertTrue(lo <= strap[1] and strap[3] <= hi, strap)
                self.assertEqual((strap[1] + strap[3]) // 2 > (lo + hi) // 2, series == "n")
                conts = [c for c in S.boxes if c[0] == "cont"
                         and c[1] < strap[2] and strap[0] < c[3] and c[2] < strap[3] and strap[1] < c[4]]
                self.assertEqual(len(conts), 3)
                self.assertEqual({c[2] for c in conts}, {strap[1]})  # one contact row
                self.assertEqual(len({c[1] for c in conts}), 3)
                self.assertTrue(all(strap[0] <= c[1] and c[3] <= strap[2] for c in conts))
                # The stage output's one horizontal run, and the stack's input pads, sit on
                # opposite sides of the channel: the run faces the parallel strip.
                run_y, pad_y = (gate_pad_y, low_pad_y) if series == "n" else (track_base, gate_pad_y)
                xi_boxes, _ = m1_route(S, "X_i")
                bars = [b for b in xi_boxes if b[3] - b[1] == mw and b[2] - b[0] > mw]
                runs = [b for b in bars if n_y1 < b[1] and b[3] < p_y0]
                self.assertTrue(runs)
                self.assertEqual({b[1] for b in runs}, {run_y})
                self.assertGreater(max(b[2] for b in runs) - min(b[0] for b in runs), 9 * pitch)
                # The stage output's own series-strip nodes join on the strip's rail-facing half,
                # clear of the junction strap: the interleaving that blocked the ordinary pairings.
                own = [b for b in bars if b not in runs]
                self.assertEqual(len(own), 1)
                self.assertEqual((own[0][1] + own[0][3]) // 2 > (lo + hi) // 2, series == "p")
                for pin in ("A", "B"):
                    _, pad_conts = m1_route(S, pin)
                    self.assertEqual(len(pad_conts), 1)
                    self.assertTrue(cont_on_poly(S, pad_conts[0]))
                    self.assertEqual(pad_conts[0][2], pad_y)
                    self.assertEqual(run_y > pad_y, series == "n")
                # External pins sit on the routing grid (only internal X_i may sit off it).
                off = [item[0] for item in off_grid_labels(S, pitch) if item[0] != "X_i"]
                self.assertEqual(off, [])

    def test_the_fallback_runs_once_after_every_ordinary_pairing_refuses(self):
        for cell in ("s5l_and2_1", "s5l_and2_2", "s5l_or2_2"):
            with self.subTest(cell=cell):
                assert_fallback_draws_last(self, cell_named(cell, S5L_AND_OR["cells"]), T1_FIXTURE)

    def test_folded_output_inverter_joins_its_islands(self):
        lay = T1_FIXTURE["layout"]
        H = lay["row_height_nm"]
        for cell, series in self.FOLDED_INVERTER.items():
            with self.subTest(cell=cell):
                parallel = "p" if series == "n" else "n"
                cfg = self.one(cell)
                S, _, _ = gl.layout_cell(cfg["cells"][0], cfg["process"], cfg["layout"])
                entry = cell_named(cell, S5L_AND_OR["cells"])
                R, pitch, n_y1, p_y0, gate_pad_y, low_pad_y, track_base, *_ = channel_levels(entry, T1_FIXTURE)
                mw, ms, cont = R["m1_width_nm"], R["m1_space_nm"], R["cont_nm"]
                boxes, roots = m1_components(S)
                assert_m1_spacing(self, boxes, roots, ms)
                assert_driven_route(self, S, "X_i", H)

                def strip_rows(strip):
                    """Contact rows of a strip's diffusion, lowest first."""
                    lo, hi = ((lay["n_diff_y0_nm"], n_y1) if strip == "n"
                              else (p_y0, H - lay["p_diff_top_margin_nm"]))
                    return sorted({(c[2], c[4]) for c in S.boxes if c[0] == "cont" and lo <= c[2] and c[4] <= hi})

                all_rows = {"n": strip_rows("n"), "p": strip_rows("p")}
                rows = {"n": max(all_rows["n"]), "p": min(all_rows["p"])}  # the channel-facing ones
                # The output is one conductor of three boxes: on each strip one strap
                # over the inverter's two output islands, on that strip's channel-facing
                # contact row, and one bar through the channel in the first node column
                # joining them. No output contact sits on a gate.
                x_boxes, x_conts = m1_route(S, "X")
                self.assertEqual(len(x_conts), 4)
                self.assertFalse(any(cont_on_poly(S, c) for c in x_conts))
                straps = [b for b in x_boxes if b[3] - b[1] == cont]
                self.assertEqual(len(straps), 2, x_boxes)
                for strip in ("n", "p"):
                    strap = next(b for b in straps if (b[1], b[3]) == rows[strip])
                    self.assertEqual((strap[0], strap[2]), (pitch - mw // 2, 3 * pitch + mw // 2), strap)
                    conts = [c for c in x_conts if (c[2], c[4]) == rows[strip]]
                    self.assertEqual({c[1] for c in conts}, {pitch - mw // 2, 3 * pitch - mw // 2}, strip)
                bars = [b for b in x_boxes if b[3] - b[1] > cont]
                self.assertEqual(len(bars), 1, x_boxes)
                bar = bars[0]
                self.assertEqual((bar[0], bar[2]), (pitch - mw // 2, pitch + mw // 2))
                self.assertEqual((bar[1], bar[3]), (rows["n"][0], rows["p"][1]))
                self.assertLess(bar[1], n_y1)
                self.assertGreater(bar[3], p_y0)
                # The inverter's rail node between the islands keeps the rail-facing row
                # of its own fingers and drops to its rail, clear of the strap beside
                # it: by exactly the Metal1 space where the parallel strip is the NMOS
                # one, the tight clearance of this construction.
                rail = "VSS" if parallel == "n" else "VDD"
                rail_root = m1_label_root(S, rail)[2]
                drops = [b for i, b in enumerate(boxes) if roots[i] == rail_root
                         and b[2] - b[0] == mw and b[0] == 2 * pitch - mw // 2]
                self.assertEqual(len(drops), 1, drops)
                drop = drops[0]
                if parallel == "n":
                    self.assertEqual((drop[1], drop[3]), (-R["rail_width_nm"] // 2, rows["n"][0] - ms))
                else:
                    self.assertEqual((drop[1], drop[3]), (all_rows["p"][-1][0], H + R["rail_width_nm"] // 2))
                self.assertGreaterEqual(rows["n"][0] - drop[3] if parallel == "n" else drop[1] - rows["p"][1], ms)
                # The output's bar takes the inverter's first gate column, so the stage
                # output's pad sits on its second finger, clear of the bar; its one run
                # starts there and takes the channel side facing the parallel strip, the
                # stack's input pads the other side, as in the drive-1 cells.
                xi_boxes, xi_conts = m1_route(S, "X_i")
                pad = [c for c in xi_conts if cont_on_poly(S, c)]
                self.assertEqual(len(pad), 1)
                self.assertEqual((pad[0][1] + pad[0][3]) // 2, 5 * pitch // 2)
                self.assertEqual(pad[0][2], gate_pad_y)
                self.assertGreaterEqual(pad[0][1], bar[2] + ms)
                xi_bars = [b for b in xi_boxes if b[3] - b[1] == mw and b[2] - b[0] > mw]
                runs = [b for b in xi_bars if n_y1 < b[1] and b[3] < p_y0]
                run_y, pad_y = (gate_pad_y, low_pad_y) if series == "n" else (track_base, gate_pad_y)
                self.assertEqual({(b[1], b[3]) for b in runs}, {(run_y, run_y + mw)}, xi_boxes)
                self.assertEqual(min(b[0] for b in runs), pad[0][1])
                self.assertGreater(max(b[2] for b in runs) - min(b[0] for b in runs), 9 * pitch)
                for pin in ("A", "B"):
                    _, pad_conts = m1_route(S, pin)
                    self.assertEqual(len(pad_conts), 1)
                    self.assertTrue(cont_on_poly(S, pad_conts[0]))
                    self.assertEqual(pad_conts[0][2], pad_y)
                    self.assertEqual(run_y > pad_y, series == "n")
                # External pins sit on the routing grid (only internal X_i may sit off
                # it); the output label sits on its bar, in the channel.
                off = [item[0] for item in off_grid_labels(S, pitch) if item[0] != "X_i"]
                self.assertEqual(off, [])
                self.assertEqual([(x, y) for _, x, y, t in S.labels if t == "X"], [(pitch, 3 * pitch)])

    def test_drive_two_cells_place_deterministically_at_every_track_count(self):
        lay = T1_FIXTURE["layout"]
        for cell in self.FOLDED_INVERTER:
            with self.subTest(cell=cell):
                entry = cell_named(cell, S5L_AND_OR["cells"])
                assert_evidence_bytes(self, entry, T1_FIXTURE)
                S, W, H = gl.layout_cell(entry, T1_FIXTURE["process"], T1_FIXTURE["layout"])
                self.assertEqual((W, H), (self.INVERTER_PITCHES[2] * lay["gate_pitch_nm"], lay["row_height_nm"]))

    def test_other_folds_of_the_output_inverter_place(self):
        """The join, not the pinned fold: an output inverter of 3 or 4 fingers
        on both strips, each finger keeping its drawn width, places too, one
        gate pitch wider per finger."""
        lay = T1_FIXTURE["layout"]
        mw, cont = lay["rules"]["m1_width_nm"], lay["rules"]["cont_nm"]
        build = gl.gn.build

        def refolder(fingers):
            def refold(cell, proc, floor):
                built = build(cell, proc, floor)
                built.devices = [(k, d, g, s, w * fingers // ng, fingers) if d in cell["outputs"]
                                 else (k, d, g, s, w, ng) for k, d, g, s, w, ng in built.devices]
                return built
            return refold

        for cell in self.FOLDED_INVERTER:
            for fingers in (3, 4):
                with self.subTest(cell=cell, fingers=fingers):
                    cfg = self.one(cell)
                    with patch.object(gl.gn, "build", side_effect=refolder(fingers)):
                        first = gl.generate(cfg)[f"{cell}.gds"]
                        self.assertEqual(gl.generate(cfg)[f"{cell}.gds"], first)
                        S, W, H = gl.layout_cell(cfg["cells"][0], cfg["process"], cfg["layout"])
                    self.assertEqual((W, H), (self.INVERTER_PITCHES[fingers] * lay["gate_pitch_nm"], lay["row_height_nm"]))
                    boxes, roots = m1_components(S)
                    assert_m1_spacing(self, boxes, roots, lay["rules"]["m1_space_nm"])
                    self.assertEqual(len(set(roots)), 7)
                    self.assertEqual({t for _, _, _, t in S.labels}, {"A", "B", "X_i", "X", "VSS", "VDD"})
                    x_boxes, x_conts = m1_route(S, "X")
                    self.assertEqual(len([b for b in x_boxes if b[3] - b[1] > cont]), 1)  # one bar through the channel
                    self.assertEqual(len(x_conts), 2 * ((fingers + 2) // 2))  # the islands, one contact each
                    self.assertFalse(any(cont_on_poly(S, c) for c in x_conts))

    def test_shape_takes_an_inverter_of_one_fold_on_both_strips(self):
        proc = T1_FIXTURE["process"]

        def refold(devs, count, which=(2,)):
            return [(k, d, g, s, w, count) if i in which else (k, d, g, s, w, ng)
                    for i, (k, d, g, s, w, ng) in enumerate(devs)]

        for cell, series in self.FOLDED_INVERTER.items():
            with self.subTest(cell=cell):
                devices = gl.gn.build(cell_named(cell, S5L_AND_OR["cells"]), proc).devices
                stack_devs = [d for d in devices if d[0] == series]
                par_devs = [d for d in devices if d[0] != series]
                parallel = "p" if series == "n" else "n"
                rail, other = ("VSS", "VDD") if series == "n" else ("VDD", "VSS")
                j1 = stack_devs[0][3]
                sord, sbrk, pord, pbrk = gl._folded_two_input(stack_devs, par_devs, rail, other)
                self.assertEqual((sord, sbrk, pord, pbrk),
                                 ([(2, "X", rail), (0, "X_i", j1), (1, j1, rail)], (1, 2),
                                  [(2, "X", other), (0, "X_i", other), (1, "X_i", other)], (1,)))
                # The stack junction takes the channel-facing edge and the rail net the
                # rail-facing one; the inverter's output takes the channel-facing edge of
                # both strips, and its rail node in the parallel strip the rail-facing one.
                edges = {series: {"X_i": False, j1: True, rail: False, "X": True}, parallel: {"X": True, other: False}}
                pairing = (sord, sbrk, pord, pbrk) if series == "n" else (pord, pbrk, sord, sbrk)
                self.assertEqual(gl._folded_stack([d for d in devices if d[0] == "n"],
                                                  [d for d in devices if d[0] == "p"], proc), (pairing, edges, "X_i"))
                # An inverter folded on one strip only, at another fold on the other
                # strip, or one whose strips end on different nets, is not this shape.
                split_drain = [(k, "Y" if i == 2 else d, g, s, w, ng) for i, (k, d, g, s, w, ng) in enumerate(par_devs)]
                for stack_devs_, par_devs_ in ((stack_devs, refold(par_devs, 1)),
                                               (refold(stack_devs, 3), refold(par_devs, 4)),
                                               (stack_devs, split_drain)):
                    self.assertIsNone(gl._folded_two_input(stack_devs_, par_devs_, rail, other))
        # The three-input cells with a folded inverter are not this two-input shape;
        # they are FoldedThreeInputStack's: the three-input plan, four devices per
        # strip behind one break, stage output X_i.
        for name in ("s5l_and3_2", "s5l_or3_2"):
            built = gl.gn.build(cell_named(name, S5L_AND_OR3["cells"]), proc)
            pairing, edges, signal = gl._folded_stack([d for d in built.devices if d[0] == "n"],
                                                      [d for d in built.devices if d[0] == "p"], proc)
            self.assertEqual(signal, "X_i")
            self.assertEqual((len(pairing[0]), len(pairing[2])), (4, 4))
        # The single-stage folded nand2/nor2 shapes are not this one: without
        # the inverter they are SingleStageTwoInputStack's (issue #384), and
        # `_folded_stack` never offers a two-device strip to this shape.
        built = gl.gn.build(cell_named("fx_nand2_1", T1_FIXTURE["cells"]), proc)
        nd = [d for d in built.devices if d[0] == "n"]
        pd = [d for d in built.devices if d[0] == "p"]
        pairing, edges, signal = gl._folded_stack(nd, pd, proc)
        self.assertEqual((signal, edges), ("Y", {"n": {"Y": False, "n1": True, "VSS": False}, "p": {}}))
        self.assertEqual((len(pairing[0]), len(pairing[2])), (2, 2))
        self.assertEqual(gl._single_stage_two_input(nd, pd, "VSS", "VDD"), pairing)  # the stack is the NMOS here

    def test_shape_needs_an_even_fold_on_both_strips(self):
        built = gl.gn.build(cell_named("s5l_and2_1", S5L_AND_OR["cells"]), T1_FIXTURE["process"])
        nd = [d for d in built.devices if d[0] == "n"]
        pd = [d for d in built.devices if d[0] == "p"]
        self.assertEqual(gl._folded_two_input(nd, pd, "VSS", "VDD"),
                         ([(2, "X", "VSS"), (0, "X_i", "n1"), (1, "n1", "VSS")], (1, 2),
                          [(2, "X", "VDD"), (0, "X_i", "VDD"), (1, "X_i", "VDD")], (1,)))

        def refold(devs, count, which=(0, 1)):
            return [(k, d, g, s, w, count) if i in which else (k, d, g, s, w, ng)
                    for i, (k, d, g, s, w, ng) in enumerate(devs)]

        self.assertIsNone(gl._folded_two_input(refold(nd, 3), refold(pd, 3), "VSS", "VDD"))
        self.assertIsNone(gl._folded_two_input(nd, refold(pd, 1), "VSS", "VDD"))
        # The same stack beside an inverter folded on both strips is the same plan;
        # the inverter's join is in the edges
        # (test_shape_takes_an_inverter_of_one_fold_on_both_strips).
        self.assertEqual(gl._folded_two_input(refold(nd, 2, (2,)), refold(pd, 2, (2,)), "VSS", "VDD"),
                         gl._folded_two_input(nd, pd, "VSS", "VDD"))

    def test_a_four_finger_stack_of_the_same_shape_places(self):
        pitch = T1_FIXTURE["layout"]["gate_pitch_nm"]
        cfg = self.one("s5l_and2_1")
        build = gl.gn.build

        def twice_folded(cell, proc, floor):
            built = build(cell, proc, floor)
            built.devices = [(k, d, g, s, w * 2, ng * 2) if ng == 2 else (k, d, g, s, w, ng)
                             for k, d, g, s, w, ng in built.devices]
            return built

        with patch.object(gl.gn, "build", side_effect=twice_folded):
            first = gl.generate(cfg)["s5l_and2_1.gds"]
            self.assertEqual(gl.generate(cfg)["s5l_and2_1.gds"], first)
            S, W, H = gl.layout_cell(cfg["cells"][0], cfg["process"], cfg["layout"])
        self.assertEqual((W, H), (17 * pitch, T1_FIXTURE["layout"]["row_height_nm"]))
        boxes, roots = m1_components(S)
        assert_m1_spacing(self, boxes, roots, T1_FIXTURE["layout"]["rules"]["m1_space_nm"])
        self.assertEqual(len(set(roots)), 7)
        self.assertEqual({t for _, _, _, t in S.labels}, {"A", "B", "X_i", "X", "VSS", "VDD"})

    def test_committed_reports_grade_the_committed_bytes(self):
        """Tool-free (CI has no klt): the reports beside the evidence GDS
        grade exactly the committed GDS and reference netlist, and that
        netlist is the generator's, from the same catalog entry."""
        proc, lay = T1_FIXTURE["process"], T1_FIXTURE["layout"]
        for entry in S5L_AND_OR["cells"] + S5L_NAND2B_NOR2B["cells"]:
            cell = entry["name"]
            with self.subTest(cell=cell):
                internal = INPUT_INVERTER_NETS.get(cell, "X_i")
                ports = [*entry["inputs"], *entry["outputs"], "VDD", "VSS"]
                source = ("s5l_nand2b_nor2b.json" if cell in INPUT_INVERTER_NETS
                          else f"s5l-two-input-drive{entry['drive']}.json")
                spice, drc, lvs = assert_committed_reports(self, cell)
                self.assertEqual(len(drc["coverage"]["rules_checked"]), 21)
                self.assertEqual(lvs["counts"]["nets"]["matched"], 7)
                self.assertEqual(lvs["counts"]["devices"], {"layout": 6, "reference": 6, "matched": 6})
                # Every port pairs by name. The unlabelled junction pairs structurally with n1.
                corr = lvs["net_correspondence"]
                self.assertEqual(len(corr), 7)
                self.assertEqual({(n["layout"], n["reference"]) for n in corr if n["layout"][0] != "\\"},
                                 {(p, p) for p in ports} | {(internal, internal.upper())})
                self.assertEqual({n["reference"] for n in corr if n["layout"][0] == "\\"}, {"N1"})
                self.assertTrue(all(n["pin"] for n in corr if n["layout"][0] != "\\"))
                # The extractor also labels the internal net as a layout pin.
                self.assertEqual(lvs["counts"]["pins"], {"layout": 6, "reference": 5, "matched": 6})
                diff = lvs["pin_set_difference"]
                self.assertEqual((diff["layout_only_pins"], diff["reference_only_pins"]), ([internal], []))
                self.assertEqual(re.search(r"^\.subckt \S+ (.*)$", spice.decode(), re.MULTILINE).group(1).split(), ports)
                self.assertEqual(spice.decode(), gl.gn.render(entry, proc, source, gl.gn.contact_floor_nm(lay)))
                if cell in INPUT_INVERTER_NETS:
                    by_name = {n["layout"]: n for n in corr}
                    self.assertNotEqual(by_name[internal]["layout_id"], by_name["Y"]["layout_id"])
                    # Two inverter diffusions drive one gate on each strip. Extraction
                    # can exchange the MOS source and drain when combining fingers.
                    terminals = by_name[internal]["layout_structural_id"].split(",")
                    self.assertEqual(len(terminals), 4)
                    self.assertEqual(sum(t.endswith(".g") for t in terminals), 2)


class FoldedThreeInputStack(unittest.TestCase):
    """Issue #384: the three-input AND/OR shape -- a three-device folded
    series stack, single-finger parallel devices and an output inverter --
    on the SG13CMOS5L 3360 nm row, from the pinned catalog entries of
    `s5l_and_or3.json` (its process and layout blocks are
    `t1_row3360.json`'s). It is the four-input strap construction at an odd
    fold: each stack device ends on the next one's first net, so the stack is
    one chain behind a single break, and the alternating edges start on the
    channel-facing side, which keeps the rail net on the rail-facing one.
    The stage output's own series nodes and the rail-side junction take the
    channel-facing contact row of the series strip, the output-side junction
    the rail-facing row: three straps, with the rail node's drops clear of
    both. The parallel devices chain too and strap their output on their
    channel-facing row, so the stage output meets the opposite strip in one
    column and its one run stays at pad height for both cells, where the
    `A`, `B` and `C` pads sit beside it.

    The drive-2 cells (`s5l_and3_2`, `s5l_or3_2`) put the same stack beside
    an inverter folded in two, as the two-input drive-2 cells do
    (`FoldedTwoInputStack`): both output islands of a strip take its
    channel-facing contact row under one strap, the inverter's rail node
    between them keeps the rail-facing row of each strip and drops clear of
    the strap -- on the series strip a third rail drop beside the two
    junction straps -- and the two straps meet in the first column on one
    bar through the channel. The stack and its junctions are the drive-1
    cells', and the stage output's pad moves to the inverter's second
    finger, where its one run starts."""

    PLACED = {"s5l_and3_1": "n", "s5l_or3_1": "p"}  # cell -> its series strip
    FOLDED_INVERTER = {"s5l_and3_2": "n", "s5l_or3_2": "p"}  # cell -> its series strip
    PITCHES = {1: 15, 2: 16, 3: 17, 4: 18}  # output-inverter fingers -> cell width, in gate pitches

    def one(self, cell, tracks=1):
        cfg = one_cell_cfg(cell_named(cell, S5L_AND_OR3["cells"]), T1_FIXTURE)
        cfg["layout"]["channel_tracks"] = tracks
        return cfg

    @staticmethod
    def strips(cell):
        """(series strip, parallel strip, rail net, other rail net) of a placed cell."""
        series = {**FoldedThreeInputStack.PLACED, **FoldedThreeInputStack.FOLDED_INVERTER}[cell]
        return (series, "p" if series == "n" else "n",
                "VSS" if series == "n" else "VDD", "VDD" if series == "n" else "VSS")

    def test_fixture_is_the_pinned_row_and_the_three_input_family(self):
        self.assertEqual([c["name"] for c in S5L_AND_OR3["cells"]],
                         ["s5l_and3_1", "s5l_and3_2", "s5l_or3_1", "s5l_or3_2"])
        for key in ("process", "layout"):
            self.assertEqual(S5L_AND_OR3[key], T1_FIXTURE[key], key)
        fold = {"s5l_and3_1": [("n", 3), ("n", 3), ("n", 3), ("p", 1), ("p", 1), ("p", 1), ("n", 1), ("p", 1)],
                "s5l_or3_1": [("n", 1), ("n", 1), ("n", 1), ("p", 3), ("p", 3), ("p", 3), ("n", 1), ("p", 1)],
                # drive 2 doubles the inverter and leaves the first stage at unit drive
                "s5l_and3_2": [("n", 3), ("n", 3), ("n", 3), ("p", 1), ("p", 1), ("p", 1), ("n", 2), ("p", 2)],
                "s5l_or3_2": [("n", 1), ("n", 1), ("n", 1), ("p", 3), ("p", 3), ("p", 3), ("n", 2), ("p", 2)]}
        for cell, want in fold.items():
            self.assertEqual([(d[0], d[5]) for d in gl.gn.build(cell_named(cell, S5L_AND_OR3["cells"]),
                                                                T1_FIXTURE["process"]).devices], want, cell)
        for cell in S5L_AND_OR3["cells"]:
            fingers = {d[5] for d in gl.gn.build(cell, T1_FIXTURE["process"]).devices}
            self.assertEqual(fingers, {1, 2, 3} if cell["drive"] == 2 else {1, 3}, cell["name"])  # drive 2: the inverter folds

    def test_drive_one_cells_place_deterministically_at_every_track_count(self):
        lay = T1_FIXTURE["layout"]
        for cell in self.PLACED:
            with self.subTest(cell=cell):
                entry = cell_named(cell, S5L_AND_OR3["cells"])
                assert_evidence_bytes(self, entry, T1_FIXTURE)
                S, W, H = gl.layout_cell(entry, T1_FIXTURE["process"], T1_FIXTURE["layout"])
                self.assertEqual((W, H), (self.PITCHES[1] * lay["gate_pitch_nm"], lay["row_height_nm"]))

    def test_drive_two_cells_place_deterministically_at_every_track_count(self):
        lay = T1_FIXTURE["layout"]
        for cell in self.FOLDED_INVERTER:
            with self.subTest(cell=cell):
                entry = cell_named(cell, S5L_AND_OR3["cells"])
                assert_evidence_bytes(self, entry, T1_FIXTURE)
                S, W, H = gl.layout_cell(entry, T1_FIXTURE["process"], T1_FIXTURE["layout"])
                # The drive-1 cell's width plus the inverter's second finger.
                self.assertEqual((W, H), (self.PITCHES[2] * lay["gate_pitch_nm"], lay["row_height_nm"]))

    def test_placed_geometry(self):
        """The stack, its two junction straps, the rail drops and the stage
        output's run: the same drawing for all four cells, the drive-2 ones
        beside their folded inverter (whose own join is
        `test_folded_output_inverter_joins_its_islands`)."""
        H = T1_FIXTURE["layout"]["row_height_nm"]
        lay = T1_FIXTURE["layout"]
        for cell, series in {**self.PLACED, **self.FOLDED_INVERTER}.items():
            with self.subTest(cell=cell):
                cfg = self.one(cell)
                S, _, _ = gl.layout_cell(cfg["cells"][0], cfg["process"], cfg["layout"])
                entry = cell_named(cell, S5L_AND_OR3["cells"])
                R, pitch, n_y1, p_y0, gate_pad_y, *_ = channel_levels(entry, T1_FIXTURE)
                mw, ms, cont = R["m1_width_nm"], R["m1_space_nm"], R["cont_nm"]
                boxes, roots = m1_components(S)
                assert_m1_spacing(self, boxes, roots, ms)
                assert_driven_route(self, S, "X_i", H)
                # A, B, C, X_i, X, VSS, VDD and the two stack junctions: one conductor each.
                named = {m1_label_root(S, p)[2] for p in ("A", "B", "C", "X_i", "X", "VSS", "VDD")}
                self.assertEqual(len(set(roots)), len(named) + 2)
                junctions = [b for i, b in enumerate(boxes) if roots[i] not in named]
                self.assertEqual(len(junctions), 2)

                def on(band, rect):
                    """`rect` is a strap: it spans exactly the contact row `band`."""
                    return rect[1] == band[0] and rect[3] == band[1]

                # The series strip's outermost contact rows: the rail-facing one, which
                # the rail net drops to, and the channel-facing one.
                lo, hi = ((lay["n_diff_y0_nm"], n_y1) if series == "n"
                          else (p_y0, H - lay["p_diff_top_margin_nm"]))
                rows = {c[2] for c in S.boxes if c[0] == "cont" and lo <= c[2] and c[4] <= hi}
                rail_y = (min(rows), min(rows) + cont) if series == "n" else (max(rows), max(rows) + cont)
                channel_y = (max(rows), max(rows) + cont) if series == "n" else (min(rows), min(rows) + cont)
                rail = "VSS" if series == "n" else "VDD"
                # Each junction is one strap over three diffusion nodes on one row of the
                # series strip: the output-side one on the rail-facing row, the rail-side
                # one on the channel-facing row, the two in electrical order.
                out_side, rail_side = sorted(junctions, key=lambda b: b[0])
                self.assertTrue(on(rail_y, out_side), (out_side, rail_y))
                self.assertTrue(on(channel_y, rail_side), (rail_side, channel_y))
                self.assertLess(out_side[0], rail_side[0])
                for strap in (out_side, rail_side):
                    conts = [c for c in S.boxes if c[0] == "cont" and strap[1] == c[2] and strap[3] == c[4]
                             and strap[0] <= c[1] and c[3] <= strap[2]]
                    self.assertEqual(len(conts), 3, strap)
                    self.assertEqual(len({c[1] for c in conts}), 3, strap)
                # The rail net's three series nodes (the inverter's source and the third
                # device's two) sit on the rail-facing row and drop to the rail, each
                # laterally clear of the output-side strap; the rail-side strap clears
                # their tops by the Metal1 space -- exactly so, with the NMOS stack.
                edge = -R["rail_width_nm"] // 2 if series == "n" else H + R["rail_width_nm"] // 2
                rail_root = m1_label_root(S, rail)[2]
                drops = [b for i, b in enumerate(boxes) if roots[i] == rail_root and b[2] - b[0] == mw
                         and min(b[1], b[3]) == min(rail_y[0], edge) and max(b[1], b[3]) == max(rail_y[1], edge)]
                self.assertEqual(len(drops), 3, drops)
                for d in drops:
                    self.assertTrue(d[2] + ms <= out_side[0] or out_side[2] + ms <= d[0], (d, out_side))
                gap = channel_y[0] - rail_y[1] if series == "n" else rail_y[0] - channel_y[1]
                self.assertGreaterEqual(gap, ms)
                if series == "n":
                    self.assertEqual(gap, ms)  # the tight clearance of this construction
                # The stage output's own series nodes share the channel-facing row, clear of
                # the rail-side junction, and the parallel strip's output nodes strap on
                # that strip's channel-facing row, in the same column.
                xi_boxes, xi_conts = m1_route(S, "X_i")
                self.assertEqual({c[2] for c in xi_conts if c[2] in (rail_y[0], channel_y[0])}, {channel_y[0]})
                straps = [b for b in xi_boxes if b[3] - b[1] == cont and b[2] - b[0] > 2 * pitch
                          and not (n_y1 < b[1] and b[3] < p_y0)]
                self.assertEqual(len(straps), 2, straps)
                self.assertEqual({b[0] for b in straps}, {straps[0][0]})
                series_strap = next(b for b in straps if on(channel_y, b))
                self.assertLess(series_strap[0], out_side[0])
                self.assertTrue(series_strap[2] + ms <= rail_side[0], (series_strap, rail_side))
                # The stage output's one run is at pad height for both cells, from its gate
                # pad to the column the two straps meet in.
                runs = [b for b in xi_boxes if n_y1 < b[1] and b[3] < p_y0 and b[3] - b[1] == mw and b[2] - b[0] > mw]
                self.assertEqual(len(runs), 1, runs)
                run = runs[0]
                self.assertEqual((run[1], run[3]), (gate_pad_y, gate_pad_y + mw))
                self.assertEqual(run[2], straps[0][0] + mw)
                # The three input pads sit on the same row, to the right of the run.
                for pin in ("A", "B", "C"):
                    _, pad_conts = m1_route(S, pin)
                    self.assertEqual(len(pad_conts), 1)
                    self.assertTrue(cont_on_poly(S, pad_conts[0]))
                    self.assertEqual(pad_conts[0][2], gate_pad_y)
                    _, _, root = m1_label_root(S, pin)
                    pad = [b for i, b in enumerate(boxes) if roots[i] == root]
                    self.assertTrue(all(b[0] >= run[2] + ms for b in pad), (pin, pad, run))
                # External pins sit on the routing grid (only internal X_i may sit off it).
                off = [item[0] for item in off_grid_labels(S, pitch) if item[0] != "X_i"]
                self.assertEqual(off, [])

    def test_the_fallback_runs_once_after_every_ordinary_pairing_refuses(self):
        for cell in {**self.PLACED, **self.FOLDED_INVERTER}:
            with self.subTest(cell=cell):
                assert_fallback_draws_last(self, cell_named(cell, S5L_AND_OR3["cells"]), T1_FIXTURE)

    def test_the_single_stage_stacks_are_not_this_shape(self):
        proc = T1_FIXTURE["process"]
        # The single-stage three-input stacks are SingleStageThreeInputStack's, not this shape.
        for family, expr in (("nand3", "!(A*B*C)"), ("nor3", "!(A+B+C)")):
            cell = dict(name=f"s5l_{family}_1", family=family, drive=1, inputs=["A", "B", "C"], outputs={"Y": expr})
            built = gl.gn.build(cell, proc)
            ndevs, pdevs = ([d for d in built.devices if d[0] == k] for k in ("n", "p"))
            self.assertIsNone(gl._folded_two_input(ndevs, pdevs, "VSS", "VDD"))
            self.assertEqual(gl._folded_stack(ndevs, pdevs, proc)[2], "Y")  # the single-stage plan, pin Y

    def test_folded_output_inverter_joins_its_islands(self):
        lay = T1_FIXTURE["layout"]
        H = lay["row_height_nm"]
        for cell, series in self.FOLDED_INVERTER.items():
            with self.subTest(cell=cell):
                cfg = self.one(cell)
                S, _, _ = gl.layout_cell(cfg["cells"][0], cfg["process"], cfg["layout"])
                entry = cell_named(cell, S5L_AND_OR3["cells"])
                R, pitch, n_y1, p_y0, gate_pad_y, low_pad_y, track_base, *_ = channel_levels(entry, T1_FIXTURE)
                mw, ms, cont = R["m1_width_nm"], R["m1_space_nm"], R["cont_nm"]
                boxes, roots = m1_components(S)
                assert_m1_spacing(self, boxes, roots, ms)
                assert_driven_route(self, S, "X_i", H)

                def strip_rows(strip):
                    """Contact rows of a strip's diffusion, lowest first."""
                    lo, hi = ((lay["n_diff_y0_nm"], n_y1) if strip == "n"
                              else (p_y0, H - lay["p_diff_top_margin_nm"]))
                    return sorted({(c[2], c[4]) for c in S.boxes if c[0] == "cont" and lo <= c[2] and c[4] <= hi})

                all_rows = {"n": strip_rows("n"), "p": strip_rows("p")}
                rows = {"n": max(all_rows["n"]), "p": min(all_rows["p"])}  # the channel-facing ones
                rail_rows = {"n": min(all_rows["n"]), "p": max(all_rows["p"])}  # the rail-facing ones
                # The output is one conductor of three boxes: on each strip one strap
                # over the inverter's two output islands, on that strip's channel-facing
                # contact row, and one bar through the channel in the first node column
                # joining them. No output contact sits on a gate.
                x_boxes, x_conts = m1_route(S, "X")
                self.assertEqual(len(x_conts), 4)
                self.assertFalse(any(cont_on_poly(S, c) for c in x_conts))
                straps = [b for b in x_boxes if b[3] - b[1] == cont]
                self.assertEqual(len(straps), 2, x_boxes)
                for strip in ("n", "p"):
                    strap = next(b for b in straps if (b[1], b[3]) == rows[strip])
                    self.assertEqual((strap[0], strap[2]), (pitch - mw // 2, 3 * pitch + mw // 2), strap)
                    conts = [c for c in x_conts if (c[2], c[4]) == rows[strip]]
                    self.assertEqual({c[1] for c in conts}, {pitch - mw // 2, 3 * pitch - mw // 2}, strip)
                bars = [b for b in x_boxes if b[3] - b[1] > cont]
                self.assertEqual(len(bars), 1, x_boxes)
                bar = bars[0]
                self.assertEqual((bar[0], bar[2]), (pitch - mw // 2, pitch + mw // 2))
                self.assertEqual((bar[1], bar[3]), (rows["n"][0], rows["p"][1]))
                self.assertLess(bar[1], n_y1)
                self.assertGreater(bar[3], p_y0)
                # The inverter's rail node between the islands keeps the rail-facing row
                # of its own fingers on each strip and drops to its rail, clear of the
                # output strap beside it: by exactly the Metal1 space in the NMOS strip
                # whichever strip is the series one -- the tight clearance of this
                # construction, shared with the rail-side junction strap.
                for strip, rail, edge in (("n", "VSS", -R["rail_width_nm"] // 2),
                                          ("p", "VDD", H + R["rail_width_nm"] // 2)):
                    rail_root = m1_label_root(S, rail)[2]
                    drops = [b for i, b in enumerate(boxes) if roots[i] == rail_root
                             and b[2] - b[0] == mw and b[0] == 2 * pitch - mw // 2]
                    self.assertEqual(len(drops), 1, (strip, drops))
                    facing = rail_rows[strip]
                    self.assertEqual((drops[0][1], drops[0][3]),
                                     (edge, facing[1]) if strip == "n" else (facing[0], edge), strip)
                self.assertEqual(rows["n"][0] - rail_rows["n"][1], ms)
                self.assertGreaterEqual(rail_rows["p"][0] - rows["p"][1], ms)
                # The series strip's rail net is three drops -- the inverter's source
                # and the third device's two source nodes -- each on the rail-facing row.
                rail = "VSS" if series == "n" else "VDD"
                edge = -R["rail_width_nm"] // 2 if series == "n" else H + R["rail_width_nm"] // 2
                facing = rail_rows[series]
                _, _, rail_root = m1_label_root(S, rail)
                drops = [b for i, b in enumerate(boxes) if roots[i] == rail_root and b[2] - b[0] == mw
                         and min(b[1], b[3]) == min(facing[0], edge) and max(b[1], b[3]) == max(facing[1], edge)]
                self.assertEqual(len(drops), 3, drops)
                # The output's bar takes the inverter's first gate column, so the stage
                # output's pad sits on its second finger, clear of the bar; its one run
                # starts there and stays at pad height for both cells, the stack's three
                # input pads on the same row beside it, to the right of the run.
                xi_boxes, xi_conts = m1_route(S, "X_i")
                pad = [c for c in xi_conts if cont_on_poly(S, c)]
                self.assertEqual(len(pad), 1)
                self.assertEqual((pad[0][1] + pad[0][3]) // 2, 5 * pitch // 2)
                self.assertEqual(pad[0][2], gate_pad_y)
                self.assertGreaterEqual(pad[0][1], bar[2] + ms)
                # X and X_i are separate conductors, a Metal1 space apart everywhere.
                for a in xi_boxes:
                    for b in x_boxes:
                        self.assertFalse(gl._overlap_or_close(a, b, ms), (a, b))
                xi_bars = [b for b in xi_boxes if b[3] - b[1] == mw and b[2] - b[0] > mw]
                runs = [b for b in xi_bars if n_y1 < b[1] and b[3] < p_y0]
                self.assertEqual({(b[1], b[3]) for b in runs}, {(gate_pad_y, gate_pad_y + mw)}, xi_boxes)
                self.assertEqual(len(runs), 1, runs)
                self.assertEqual(runs[0][0], pad[0][1])
                run = runs[0]
                for pin in ("A", "B", "C"):
                    _, pad_conts = m1_route(S, pin)
                    self.assertEqual(len(pad_conts), 1)
                    self.assertTrue(cont_on_poly(S, pad_conts[0]))
                    self.assertEqual(pad_conts[0][2], gate_pad_y)
                    _, _, root = m1_label_root(S, pin)
                    pin_boxes = [b for i, b in enumerate(boxes) if roots[i] == root]
                    self.assertTrue(all(b[0] >= run[2] + ms for b in pin_boxes), (pin, pin_boxes, run))
                # External pins sit on the routing grid (only internal X_i may sit off
                # it); the output label sits on its bar, in the channel.
                off = [item[0] for item in off_grid_labels(S, pitch) if item[0] != "X_i"]
                self.assertEqual(off, [])
                self.assertEqual([(x, y) for _, x, y, t in S.labels if t == "X"], [(pitch, 3 * pitch)])

    def test_other_folds_of_the_output_inverter_place(self):
        """The join, not the pinned fold: an output inverter of 3 or 4 fingers
        on both strips, each finger keeping its drawn width, places too, one
        gate pitch wider per finger."""
        lay = T1_FIXTURE["layout"]
        cont = lay["rules"]["cont_nm"]
        build = gl.gn.build

        def refolder(fingers):
            def refold(cell, proc, floor):
                built = build(cell, proc, floor)
                built.devices = [(k, d, g, s, w * fingers // ng, fingers) if d in cell["outputs"]
                                 else (k, d, g, s, w, ng) for k, d, g, s, w, ng in built.devices]
                return built
            return refold

        for cell in self.FOLDED_INVERTER:
            for fingers in (3, 4):
                with self.subTest(cell=cell, fingers=fingers):
                    cfg = self.one(cell)
                    with patch.object(gl.gn, "build", side_effect=refolder(fingers)):
                        first = gl.generate(cfg)[f"{cell}.gds"]
                        self.assertEqual(gl.generate(cfg)[f"{cell}.gds"], first)
                        S, W, H = gl.layout_cell(cfg["cells"][0], cfg["process"], cfg["layout"])
                    self.assertEqual((W, H), (self.PITCHES[fingers] * lay["gate_pitch_nm"], lay["row_height_nm"]))
                    boxes, roots = m1_components(S)
                    assert_m1_spacing(self, boxes, roots, lay["rules"]["m1_space_nm"])
                    # A, B, C, X_i, X, VSS, VDD and the two stack junctions.
                    self.assertEqual(len(set(roots)), 9)
                    self.assertEqual({t for _, _, _, t in S.labels}, {"A", "B", "C", "X_i", "X", "VSS", "VDD"})
                    x_boxes, x_conts = m1_route(S, "X")
                    self.assertEqual(len([b for b in x_boxes if b[3] - b[1] > cont]), 1)  # one bar through the channel
                    self.assertEqual(len(x_conts), 2 * ((fingers + 2) // 2))  # the islands, one contact each
                    self.assertFalse(any(cont_on_poly(S, c) for c in x_conts))

    def test_shape_takes_an_inverter_of_one_fold_on_both_strips(self):
        proc = T1_FIXTURE["process"]

        def refold(devs, count, which=(3,)):
            return [(k, d, g, s, w, count) if i in which else (k, d, g, s, w, ng)
                    for i, (k, d, g, s, w, ng) in enumerate(devs)]

        for cell, series in self.FOLDED_INVERTER.items():
            with self.subTest(cell=cell):
                _, parallel, rail, other = self.strips(cell)
                devices = gl.gn.build(cell_named(cell, S5L_AND_OR3["cells"]), proc).devices
                stack_devs = [d for d in devices if d[0] == series]
                par_devs = [d for d in devices if d[0] == parallel]
                j1, j2 = stack_devs[0][3], stack_devs[1][3]
                sord = [(3, "X", rail), (0, "X_i", j1), (1, j1, j2), (2, j2, rail)]
                pord = [(3, "X", other), (0, "X_i", other), (1, other, "X_i"), (2, "X_i", other)]
                # The same plan as the drive-1 cells'; the inverter's join is in the edges:
                # its output takes the channel-facing edge of both strips.
                self.assertEqual(gl._folded_three_input(stack_devs, par_devs, rail, other), (sord, (1,), pord, (1,)))
                edges = {series: {"X_i": True, j1: False, j2: True, rail: False, "X": True},
                         parallel: {"X_i": True, other: False, "X": True}}
                pairing = (sord, (1,), pord, (1,)) if series == "n" else (pord, (1,), sord, (1,))
                self.assertEqual(gl._folded_stack([d for d in devices if d[0] == "n"],
                                                  [d for d in devices if d[0] == "p"], proc), (pairing, edges, "X_i"))
                # An inverter folded on one strip only, at another fold on the other
                # strip, or one whose strips end on different nets, is not this shape.
                split_drain = [(k, "Y" if i == 3 else d, g, s, w, ng) for i, (k, d, g, s, w, ng) in enumerate(par_devs)]
                for stack_devs_, par_devs_ in ((refold(stack_devs, 1), par_devs),
                                               (refold(stack_devs, 3), refold(par_devs, 2)),
                                               (stack_devs, split_drain)):
                    self.assertIsNone(gl._folded_three_input(stack_devs_, par_devs_, rail, other))

    def test_shape_needs_an_odd_fold_on_the_stack_and_single_finger_parallel_devices(self):
        proc = T1_FIXTURE["process"]
        for cell in self.PLACED:
            with self.subTest(cell=cell):
                series, parallel, rail, other = self.strips(cell)
                devices = gl.gn.build(cell_named(cell, S5L_AND_OR3["cells"]), proc).devices
                stack_devs = [d for d in devices if d[0] == series]
                par_devs = [d for d in devices if d[0] == parallel]
                j1, j2 = stack_devs[0][3], stack_devs[1][3]
                sord = [(3, "X", rail), (0, "X_i", j1), (1, j1, j2), (2, j2, rail)]
                pord = [(3, "X", other), (0, "X_i", other), (1, other, "X_i"), (2, "X_i", other)]
                self.assertEqual(gl._folded_three_input(stack_devs, par_devs, rail, other), (sord, (1,), pord, (1,)))
                # The odd fold starts the alternation on the channel-facing side (True);
                # the rail net keeps the rail-facing edge, in the parallel strip too.
                edges = {series: {"X_i": True, j1: False, j2: True, rail: False}, parallel: {"X_i": True, other: False}}
                pairing = (sord, (1,), pord, (1,)) if series == "n" else (pord, (1,), sord, (1,))
                self.assertEqual(gl._folded_stack([d for d in devices if d[0] == "n"],
                                                  [d for d in devices if d[0] == "p"], proc), (pairing, edges, "X_i"))

                def refold(devs, count, which=(0, 1, 2)):
                    return [(k, d, g, s, w, count) if i in which else (k, d, g, s, w, ng)
                            for i, (k, d, g, s, w, ng) in enumerate(devs)]

                # An even fold on the stack, a mixed one, a folded parallel device or an
                # inverter folded on one strip only is not this shape (one folded on both
                # is: test_shape_takes_an_inverter_of_one_fold_on_both_strips).
                for stack_devs_, par_devs_ in ((refold(stack_devs, 2), refold(par_devs, 1, ())),
                                               (refold(stack_devs, 4), refold(par_devs, 1, ())),
                                               (refold(stack_devs, 2, (1,)), refold(par_devs, 1, ())),
                                               (refold(stack_devs, 3), refold(par_devs, 2, (0, 1, 2))),
                                               (refold(stack_devs, 3), refold(par_devs, 2, (3,))),
                                               (refold(stack_devs, 2, (3,)), refold(par_devs, 1, ()))):
                    self.assertIsNone(gl._folded_three_input(stack_devs_, par_devs_, rail, other))
                # A stack whose devices do not chain -- the second one's drain on
                # another net -- is not this topology.
                broken = [(d[0], "other", *d[2:]) if i == 1 else d for i, d in enumerate(stack_devs)]
                self.assertIsNone(gl._folded_three_input(broken, par_devs, rail, other))

    def test_shape_takes_its_stack_plan_from_the_single_stage_shape(self):
        """Issue #456: the plan of the stack and its parallel devices is the
        single-stage three-input shape's, asked of the first three devices of
        each strip; the output inverter and its break go first on both."""
        proc = T1_FIXTURE["process"]
        for cell in {**self.PLACED, **self.FOLDED_INVERTER}:
            with self.subTest(cell=cell):
                series, parallel, rail, other = self.strips(cell)
                devices = gl.gn.build(cell_named(cell, S5L_AND_OR3["cells"]), proc).devices
                stack_devs = [d for d in devices if d[0] == series]
                par_devs = [d for d in devices if d[0] == parallel]
                single = gl._single_stage_three_input
                with patch.object(gl, "_single_stage_three_input", wraps=single) as stage:
                    self.assertIsNotNone(gl._folded_three_input(stack_devs, par_devs, rail, other))
                stage.assert_called_once_with(tuple(stack_devs[:3]), tuple(par_devs[:3]),
                                               rail, other)

    def test_a_five_finger_stack_of_the_same_shape_places(self):
        pitch = T1_FIXTURE["layout"]["gate_pitch_nm"]
        build = gl.gn.build

        def five_folded(cell, proc, floor):
            built = build(cell, proc, floor)
            built.devices = [(k, d, g, s, w * 5 // 3, 5) if ng == 3 else (k, d, g, s, w, ng)
                             for k, d, g, s, w, ng in built.devices]
            return built

        with patch.object(gl.gn, "build", side_effect=five_folded):
            for cell in self.PLACED:
                with self.subTest(cell=cell):
                    cfg = self.one(cell)
                    first = gl.generate(cfg)[f"{cell}.gds"]
                    self.assertEqual(gl.generate(cfg)[f"{cell}.gds"], first)
                    S, W, H = gl.layout_cell(cfg["cells"][0], cfg["process"], cfg["layout"])
                    self.assertEqual((W, H), (21 * pitch, T1_FIXTURE["layout"]["row_height_nm"]))
                    boxes, roots = m1_components(S)
                    assert_m1_spacing(self, boxes, roots, T1_FIXTURE["layout"]["rules"]["m1_space_nm"])
                    self.assertEqual(len(set(roots)), 9)
                    self.assertEqual({t for _, _, _, t in S.labels}, {"A", "B", "C", "X_i", "X", "VSS", "VDD"})

    def test_committed_reports_grade_the_committed_bytes(self):
        """Tool-free (CI has no klt): the reports beside the evidence GDS
        grade exactly the committed GDS and reference netlist, and that
        netlist is the generator's, from the same catalog entry."""
        proc, lay = T1_FIXTURE["process"], T1_FIXTURE["layout"]
        for cell in {**self.PLACED, **self.FOLDED_INVERTER}:
            with self.subTest(cell=cell):
                entry = cell_named(cell, S5L_AND_OR3["cells"])
                spice, _, lvs = assert_committed_reports(self, cell)
                self.assertEqual(lvs["counts"]["nets"]["matched"], 9)
                self.assertEqual(lvs["counts"]["devices"], {"layout": 8, "reference": 8, "matched": 8})
                # Every pin pairs by name, the output X among them; the two stack junctions,
                # unlabelled in the layout, pair structurally with the reference's n1 and n2.
                corr = lvs["net_correspondence"]
                self.assertEqual(len(corr), 9)
                self.assertEqual({(n["layout"], n["reference"]) for n in corr if n["layout"][0] != "\\"},
                                 {("A", "A"), ("B", "B"), ("C", "C"), ("X", "X"), ("X_i", "X_I"),
                                  ("VDD", "VDD"), ("VSS", "VSS")})
                self.assertEqual({n["reference"] for n in corr if n["layout"][0] == "\\"}, {"N1", "N2"})
                self.assertTrue(all(n["pin"] for n in corr if n["layout"][0] != "\\"))
                # The reference declares six ports; the extractor also marks the internal
                # stage net X_i as a layout pin, which pairs with the reference's internal
                # X_I. A change in the interface shows here.
                self.assertEqual(lvs["counts"]["pins"], {"layout": 7, "reference": 6, "matched": 7})
                diff = lvs["pin_set_difference"]
                self.assertEqual((diff["layout_only_pins"], diff["reference_only_pins"]), (["X_i"], []))
                self.assertEqual(re.search(r"^\.subckt \S+ (.*)$", spice.decode(), re.M).group(1).split(),
                                 ["A", "B", "C", "X", "VDD", "VSS"])
                self.assertEqual(spice.decode(), gl.gn.render(entry, proc,
                                                               f"s5l-three-input-drive{entry['drive']}.json",
                                                               gl.gn.contact_floor_nm(lay)))


class SingleStageThreeInputStack(unittest.TestCase):
    """Issue #384: the single-stage three-input NAND/NOR shape -- a three-device
    folded series stack from the pin to the rail, parallel devices of one
    finger count between the pin and the other rail, and no output inverter
    -- on the SG13CMOS5L 3360 nm row, from the pinned catalog entries of
    `s5l_nand_nor3.json` (its process and layout blocks are
    `t1_row3360.json`'s). It is the three-input AND/OR construction without
    the inverter, so the stage output is the cell pin `Y`. The stack's own
    `Y` nodes strap on the series strip's channel-facing contact row, the
    parallel devices chain and strap theirs on their channel-facing row, and
    the two straps meet in the first column on one bar through the channel:
    `Y` is one conductor, and neither it nor either junction takes a channel
    track. An odd fold ends each stack device on the next one's first net, so
    `s5l_nand3_1` and `s5l_nor3_1` (3 fingers over single-finger parallel
    devices) chain without a break; an even fold ends back on its first net,
    so `s5l_nor3_2` (6 over 2) parts the stack at every boundary and its
    rail-side junction straps across the break."""

    PLACED = {"s5l_nand3_1": "n", "s5l_nor3_1": "p", "s5l_nor3_2": "p"}  # cell -> its series strip
    PITCHES = {"s5l_nand3_1": 11, "s5l_nor3_1": 11, "s5l_nor3_2": 26}  # cell width, in gate pitches
    Y_NODES = {"s5l_nand3_1": 4, "s5l_nor3_1": 4, "s5l_nor3_2": 8}  # Y diffusion contacts, both strips
    JUNCTION_NODES = {"s5l_nand3_1": 3, "s5l_nor3_1": 3, "s5l_nor3_2": 7}  # diffusion contacts per junction strap

    def one(self, cell, tracks=1):
        cfg = one_cell_cfg(cell_named(cell, S5L_NAND_NOR3["cells"]), T1_FIXTURE)
        cfg["layout"]["channel_tracks"] = tracks
        return cfg

    @staticmethod
    def strips(cell):
        """(series strip, parallel strip, rail net, other rail net) of a placed cell."""
        series = SingleStageThreeInputStack.PLACED[cell]
        return (series, "p" if series == "n" else "n",
                "VSS" if series == "n" else "VDD", "VDD" if series == "n" else "VSS")

    def test_fixture_is_the_pinned_row_and_the_single_stage_family(self):
        self.assertEqual([c["name"] for c in S5L_NAND_NOR3["cells"]], ["s5l_nand3_1", "s5l_nor3_1", "s5l_nor3_2"])
        for key in ("process", "layout"):
            self.assertEqual(S5L_NAND_NOR3[key], T1_FIXTURE[key], key)
        fold = {"s5l_nand3_1": [("n", 3)] * 3 + [("p", 1)] * 3,
                "s5l_nor3_1": [("n", 1)] * 3 + [("p", 3)] * 3,
                "s5l_nor3_2": [("n", 2)] * 3 + [("p", 6)] * 3}
        for cell, want in fold.items():
            built = gl.gn.build(cell_named(cell, S5L_NAND_NOR3["cells"]), T1_FIXTURE["process"])
            # Six devices and no output inverter: the stack's first net is the pin.
            self.assertEqual([(d[0], d[5]) for d in built.devices], want, cell)
            self.assertEqual(list(cell_named(cell, S5L_NAND_NOR3["cells"])["outputs"]), ["Y"], cell)
            series, parallel, rail, other = self.strips(cell)
            stack = [d for d in built.devices if d[0] == series]
            self.assertEqual([d[1] for d in stack] + [stack[2][3]], ["Y", stack[0][3], stack[1][3], rail], cell)
            self.assertEqual({(d[1], d[3]) for d in built.devices if d[0] == parallel}, {("Y", other)}, cell)

    def test_cells_place_deterministically_at_every_track_count(self):
        lay = T1_FIXTURE["layout"]
        for cell in self.PLACED:
            with self.subTest(cell=cell):
                entry = cell_named(cell, S5L_NAND_NOR3["cells"])
                assert_evidence_bytes(self, entry, T1_FIXTURE)
                S, W, H = gl.layout_cell(entry, T1_FIXTURE["process"], T1_FIXTURE["layout"])
                self.assertEqual((W, H), (self.PITCHES[cell] * lay["gate_pitch_nm"], lay["row_height_nm"]))

    def test_placed_geometry(self):
        lay = T1_FIXTURE["layout"]
        H = lay["row_height_nm"]
        for cell, series in self.PLACED.items():
            with self.subTest(cell=cell):
                cfg = self.one(cell)
                S, _, _ = gl.layout_cell(cfg["cells"][0], cfg["process"], cfg["layout"])
                parallel = self.strips(cell)[1]
                entry = cell_named(cell, S5L_NAND_NOR3["cells"])
                R, pitch, n_y1, p_y0, gate_pad_y, *_ = channel_levels(entry, T1_FIXTURE)
                mw, ms, cont = R["m1_width_nm"], R["m1_space_nm"], R["cont_nm"]
                boxes, roots = m1_components(S)
                assert_m1_spacing(self, boxes, roots, ms)
                # A, B, C, Y, VSS, VDD and the two stack junctions: one conductor each,
                # and each junction is one strap.
                named = {m1_label_root(S, p)[2] for p in ("A", "B", "C", "Y", "VSS", "VDD")}
                junction_roots = {roots[i] for i in range(len(boxes)) if roots[i] not in named}
                self.assertEqual((len(set(roots)), len(junction_roots)), (len(named) + 2, 2))
                junctions = [b for i, b in enumerate(boxes) if roots[i] in junction_roots]
                self.assertEqual(len(junctions), 2)

                def strip_rows(strip):
                    """(rail-facing, channel-facing) contact rows of a diffusion strip."""
                    lo, hi = ((lay["n_diff_y0_nm"], n_y1) if strip == "n"
                              else (p_y0, H - lay["p_diff_top_margin_nm"]))
                    rows = sorted({c[2] for c in S.boxes if c[0] == "cont" and lo <= c[2] and c[4] <= hi})
                    return (((rows[0], rows[0] + cont), (rows[1], rows[1] + cont)) if strip == "n"
                            else ((rows[-1], rows[-1] + cont), (rows[-2], rows[-2] + cont)))

                def on(band, rect):
                    """`rect` is a strap: it spans exactly the contact row `band`."""
                    return rect[1] == band[0] and rect[3] == band[1]

                rail_y, channel_y = strip_rows(series)
                # Each junction is one strap over its diffusion nodes on one row of the
                # series strip, inside the diffusion: the output-side one on the rail-facing
                # row, the rail-side one on the channel-facing row, in electrical order.
                out_side, rail_side = sorted(junctions, key=lambda b: b[0])
                self.assertTrue(on(rail_y, out_side), (out_side, rail_y))
                self.assertTrue(on(channel_y, rail_side), (rail_side, channel_y))
                self.assertLess(out_side[0], rail_side[0])
                for strap in (out_side, rail_side):
                    conts = [c for c in S.boxes if c[0] == "cont" and strap[1] == c[2] and strap[3] == c[4]
                             and strap[0] <= c[1] and c[3] <= strap[2]]
                    self.assertEqual(len(conts), self.JUNCTION_NODES[cell], strap)
                    self.assertEqual(len({c[1] for c in conts}), len(conts), strap)
                # Y is one conductor from strip to strip: one bar, one wire wide, in the
                # first node column, from the series strip's channel-facing row to the
                # parallel strip's; its diffusion contacts sit in both strips and none
                # sits on a gate. It takes no channel track: the bar is its only box that
                # spans the channel, and no junction box reaches it.
                y_boxes, y_conts = m1_route(S, "Y")
                spans = [b for b in y_boxes if b[1] < n_y1 and b[3] > p_y0]
                self.assertEqual(len(spans), 1, y_boxes)
                bar = spans[0]
                self.assertEqual((bar[0], bar[2]), (pitch - mw // 2, pitch + mw // 2))
                straps = [b for b in y_boxes if b not in spans]
                self.assertEqual(len(straps), 2, y_boxes)
                self.assertEqual({b[0] for b in straps}, {bar[0]})
                self.assertEqual((bar[1], bar[3]), (min(s[1] for s in straps), max(s[3] for s in straps)))
                series_strap = next(s for s in straps if on(channel_y, s))
                self.assertEqual(series_strap[3] - series_strap[1], cont)
                par_channel_y = strip_rows(parallel)[1]
                par_strap = next(s for s in straps if s is not series_strap)
                self.assertTrue(on(par_channel_y, par_strap), (par_strap, par_channel_y))
                self.assertEqual(len(y_conts), self.Y_NODES[cell])
                self.assertTrue(any(c[4] <= n_y1 for c in y_conts), "Y does not reach the NMOS strip")
                self.assertTrue(any(c[2] >= p_y0 for c in y_conts), "Y does not reach the PMOS strip")
                self.assertFalse(any(cont_on_poly(S, c) for c in y_conts))
                self.assertTrue(all(b[3] <= n_y1 if series == "n" else p_y0 <= b[1] for b in junctions))
                # The three input pads sit at pad height, to the right of the bar, one
                # contact each, on its own gate poly; every label is an external pin on
                # the routing grid.
                for pin in ("A", "B", "C"):
                    _, pad_conts = m1_route(S, pin)
                    self.assertEqual(len(pad_conts), 1)
                    self.assertTrue(cont_on_poly(S, pad_conts[0]))
                    self.assertEqual(pad_conts[0][2], gate_pad_y)
                    pad = [b for i, b in enumerate(boxes) if roots[i] == m1_label_root(S, pin)[2]]
                    self.assertTrue(all(b[0] >= bar[2] + ms for b in pad), (pin, pad, bar))
                self.assertEqual(off_grid_labels(S, pitch), [])

    def test_the_fallback_runs_once_after_every_ordinary_pairing_refuses(self):
        assert_fallback_draws_last(self, cell_named("s5l_nor3_2", S5L_NAND_NOR3["cells"]), T1_FIXTURE)

    def test_shape_needs_a_three_device_chain_and_parallel_devices_of_one_fold(self):
        proc = T1_FIXTURE["process"]
        for cell, series in self.PLACED.items():
            with self.subTest(cell=cell):
                parallel, rail, other = self.strips(cell)[1:]
                devices = gl.gn.build(cell_named(cell, S5L_NAND_NOR3["cells"]), proc).devices
                stack_devs = [d for d in devices if d[0] == series]
                par_devs = [d for d in devices if d[0] == parallel]
                j1, j2 = stack_devs[0][3], stack_devs[1][3]
                f, g = stack_devs[0][5], par_devs[0][5]
                # An odd fold chains the stack; an even fold parts it at every boundary.
                sbrk = (1, 2) if f % 2 == 0 else ()
                # The parallel devices chain, each turned about where the one before
                # ends on the rail (an odd fold); an even fold ends on Y every time.
                pord = ([(0, "Y", other), (1, "Y", other), (2, "Y", other)] if g % 2 == 0
                        else [(0, "Y", other), (1, other, "Y"), (2, "Y", other)])
                sord = [(0, "Y", j1), (1, j1, j2), (2, j2, rail)]
                self.assertEqual(gl._single_stage_three_input(stack_devs, par_devs, rail, other),
                                 (sord, sbrk, pord, ()))
                # The alternation starts on the channel-facing side (True), so the rail
                # net keeps the rail-facing edge, in the parallel strip too.
                edges = {series: {"Y": True, j1: False, j2: True, rail: False}, parallel: {"Y": True, other: False}}
                pairing = (sord, sbrk, pord, ()) if series == "n" else (pord, (), sord, sbrk)
                self.assertEqual(gl._folded_stack([d for d in devices if d[0] == "n"],
                                                  [d for d in devices if d[0] == "p"], proc), (pairing, edges, "Y"))

                def refold(devs, count, which=(0, 1, 2)):
                    return [(k, d, g_, s, w, count) if i in which else (k, d, g_, s, w, ng)
                            for i, (k, d, g_, s, w, ng) in enumerate(devs)]

                # A stack device at another fold, an unfolded stack, an inverter appended
                # to the stack, a two-device stack, a stack that does not chain, parallel
                # devices at mixed folds or on other nets: not this shape.
                k, _, gate, w = par_devs[2][0], par_devs[2][1], par_devs[2][2], par_devs[2][4]
                off_net = [(k, d, g_, s, w_, ng) if i != 1 else (k, "other", g_, s, w_, ng)
                           for i, (k, d, g_, s, w_, ng) in enumerate(stack_devs)]
                for stack_devs_, par_devs_ in (
                        (refold(stack_devs, f + 1, (1,)), par_devs),
                        (refold(stack_devs, 1), par_devs),
                        (stack_devs + [(series, "X", "Y", rail, stack_devs[0][4], 1)], par_devs),
                        (stack_devs[:2], par_devs[:2]),
                        (off_net, par_devs),
                        (stack_devs, refold(par_devs, g + 1, (1,))),
                        (stack_devs, par_devs[:2] + [(k, "Z", gate, other, w, par_devs[2][5])])):
                    self.assertIsNone(gl._single_stage_three_input(stack_devs_, par_devs_, rail, other))

    def test_other_folds_of_the_same_shape_place(self):
        """The shape, not the pinned fold: a series stack of 2 to 6 fingers over
        parallel devices of 1 to 4, with each device's width scaled with its
        fold so a finger keeps its drawn width."""
        pitch = T1_FIXTURE["layout"]["gate_pitch_nm"]
        build = gl.gn.build

        def refolder(series, sf, pf):
            def refold(cell, proc, floor):
                built = build(cell, proc, floor)
                built.devices = [(k, d, g, s, w * (sf if k == series else pf) // ng, sf if k == series else pf)
                                 for k, d, g, s, w, ng in built.devices]
                return built
            return refold

        widths = {(2, 1): 14, (4, 1): 20, (5, 1): 17, (6, 1): 26, (3, 2): 11, (2, 3): 17, (3, 4): 14}
        for cell, series in self.PLACED.items():
            for (sf, pf), want in widths.items():
                with self.subTest(cell=cell, series=sf, parallel=pf):
                    cfg = self.one(cell)
                    with patch.object(gl.gn, "build", side_effect=refolder(series, sf, pf)):
                        first = gl.generate(cfg)[f"{cell}.gds"]
                        self.assertEqual(gl.generate(cfg)[f"{cell}.gds"], first)
                        S, W, H = gl.layout_cell(cfg["cells"][0], cfg["process"], cfg["layout"])
                    self.assertEqual((W, H), (want * pitch, T1_FIXTURE["layout"]["row_height_nm"]))
                    boxes, roots = m1_components(S)
                    assert_m1_spacing(self, boxes, roots, T1_FIXTURE["layout"]["rules"]["m1_space_nm"])
                    self.assertEqual(len(set(roots)), 8)  # six pins and the two junctions
                    self.assertEqual({t for _, _, _, t in S.labels}, {"A", "B", "C", "Y", "VSS", "VDD"})
                    y_boxes, y_conts = m1_route(S, "Y")
                    self.assertEqual(len([b for b in y_boxes if b[3] - b[1] > b[2] - b[0]]), 1)  # one bar through the channel
                    self.assertFalse(any(cont_on_poly(S, c) for c in y_conts))

    def test_committed_reports_grade_the_committed_bytes(self):
        """Tool-free (CI has no klt): the reports beside the evidence GDS
        grade exactly the committed GDS and reference netlist, and that
        netlist is the generator's, from the same catalog entry."""
        proc, lay = T1_FIXTURE["process"], T1_FIXTURE["layout"]
        for cell in self.PLACED:
            with self.subTest(cell=cell):
                spice, drc, lvs = assert_committed_reports(self, cell)
                self.assertEqual(len(drc["coverage"]["rules_checked"]), 21)
                self.assertEqual(lvs["counts"]["nets"]["matched"], 8)
                self.assertEqual(lvs["counts"]["devices"], {"layout": 6, "reference": 6, "matched": 6})
                # Every pin pairs by name, Y among them; the two stack junctions, unlabelled
                # in the layout, pair structurally with the reference's n1 and n2.
                corr = lvs["net_correspondence"]
                self.assertEqual(len(corr), 8)
                self.assertEqual({(n["layout"], n["reference"]) for n in corr if n["layout"][0] != "\\"},
                                 {("A", "A"), ("B", "B"), ("C", "C"), ("Y", "Y"), ("VDD", "VDD"), ("VSS", "VSS")})
                self.assertEqual({n["reference"] for n in corr if n["layout"][0] == "\\"}, {"N1", "N2"})
                self.assertTrue(all(n["pin"] for n in corr if n["layout"][0] != "\\"))
                self.assertEqual(lvs["pin_set_difference"]["layout_only_pins"], [])
                self.assertEqual(lvs["pin_set_difference"]["reference_only_pins"], [])
                self.assertEqual(spice.decode(), gl.gn.render(cell_named(cell, S5L_NAND_NOR3["cells"]), proc,
                                                               "s5l_nand_nor3.json", gl.gn.contact_floor_nm(lay)))


class SeriesChainCheck(unittest.TestCase):
    """Issue #446: the folded-stack recognizers share one definition of a
    series stage. `_series_links` names its nets from the stage output to the
    rail, or rejects it; the two-input AND/OR and NAND2B shapes (#459), the
    single-stage two-input shape, the three-input AND/OR shape, the
    single-stage three-input shape and the four-input construction each ask
    it."""

    def test_series_links_needs_a_contiguous_distinct_chain_to_the_rail(self):
        def dev(start, end):
            return ("n", start, "G", end, 500, 3)

        self.assertEqual(gl._series_links([dev("Y", "n1"), dev("n1", "n2"), dev("n2", "VSS")], "VSS"),
                         ("Y", "n1", "n2", "VSS"))
        for devs in ([dev("Y", "n1"), dev("other", "n2"), dev("n2", "VSS")],  # a device off the chain
                     [dev("Y", "n1"), dev("n1", "n2"), dev("n2", "VDD")],  # it ends off the rail
                     [dev("Y", "n1"), dev("n1", "Y"), dev("Y", "VSS")],  # the output twice
                     [dev("VSS", "n1"), dev("n1", "n2"), dev("n2", "VSS")]):  # the rail is the output too
            with self.subTest(devs=devs):
                self.assertIsNone(gl._series_links(devs, "VSS"))

    def test_every_folded_series_shape_asks_the_one_chain_check(self):
        proc, lay = T1_FIXTURE["process"], T1_FIXTURE["layout"]
        nand4 = dict(name="s5l_nand4_1", family="nand4", drive=1, inputs=list("ABCD"), outputs={"Y": "!(A*B*C*D)"})
        # Each cell's series strip is its NMOS: where its chain's devices sit in that
        # strip, the chain's links, and the contact row each one takes (True: the
        # channel-facing one), in the links' order. A two-input chain is two devices:
        # alone on the strip in the single-stage cell, before the output inverter in
        # the AND/OR cell, after the input inverter build() emits first in the NAND2B
        # cell. A three-input chain is three: alone on the strip in the single-stage
        # cell, before the output inverter in the AND3 cell, after the input inverter
        # build() emits first in the NAND3B cell.
        shapes = ((cell_named("s5l_nand2_1", S5L_NAND2_NOR2["cells"]), (0, 1), ("Y", "n1", "VSS"), (False, True, False)),
                  (cell_named("s5l_and2_1", S5L_AND_OR["cells"]), (0, 1), ("X_i", "n1", "VSS"), (False, True, False)),
                  (cell_named("s5l_nand2b_1", S5L_NAND2B_NOR2B["cells"]), (1, 2), ("Y", "n1", "VSS"), (False, True, False)),
                  (cell_named("s5l_and3_1", S5L_AND_OR3["cells"]), (0, 1, 2), ("X_i", "n1", "n2", "VSS"), (True, False, True, False)),
                  (cell_named("s5l_nand3_1", S5L_NAND_NOR3["cells"]), (0, 1, 2), ("Y", "n1", "n2", "VSS"), (True, False, True, False)),
                  (cell_named("s5l_nand3b_1", S5L_NAND3B["cells"]), (1, 2, 3), ("Y", "n1", "n2", "VSS"), (True, False, True, False)),
                  (nand4, (0, 1, 2, 3), ("Y", "n1", "n2", "n3", "VSS"), (False, True, False, True, False)))
        for cell, chain, links, rows in shapes:
            with self.subTest(cell=cell["name"]):
                devices = gl.gn.build(cell, proc, gl.gn.contact_floor_nm(lay)).devices
                nd, pd = ([d for d in devices if d[0] == k] for k in ("n", "p"))
                with patch.object(gl, "_series_links", wraps=gl._series_links) as check:
                    _, edges, signal = gl._folded_stack(nd, pd, proc)
                self.assertEqual(check.call_count, 1)
                self.assertEqual((list(check.call_args.args[0]), check.call_args.args[1]),
                                 ([nd[i] for i in chain], "VSS"))
                self.assertEqual(signal, links[0])
                self.assertEqual({net: edges["n"][net] for net in links}, dict(zip(links, rows)))
                # A stack that does not chain -- its second device starting on another
                # net -- or that chains but puts one net on it twice, is none of the
                # shapes. The repeated-net stack stays contiguous (each device starts
                # where the last ended) so only the uniqueness check can refuse it:
                # output -> VSS -> ... -> VSS.
                broken = [(d[0], "other", *d[2:]) if i == chain[1] else d for i, d in enumerate(nd)]
                repeated = [(d[0], d[1] if i == chain[0] else "VSS", d[2], "VSS", *d[4:]) if i in chain else d
                            for i, d in enumerate(nd)]
                for stack in (broken, repeated):
                    self.assertIsNone(gl._folded_stack(stack, pd, proc))


class RailAnchoredContactRows(unittest.TestCase):
    """Issue #463: the contact rows of every simple series stack come from
    one rule, `_series_stack_edges`, which reads each net's row off its
    distance from the rail."""

    def test_each_link_takes_the_row_its_distance_from_the_rail_gives_it(self):
        for links, rows in ((("Y", "n1", "VSS"), (False, True, False)),
                            (("Y", "n1", "n2", "VSS"), (True, False, True, False)),
                            (("Y", "n1", "n2", "n3", "VSS"), (False, True, False, True, False))):
            with self.subTest(links=links):
                stack = dict(zip(links, rows))
                # Without a parallel rail the parallel strip's map stays empty: its
                # folded devices alternate their output with the rail in one row.
                self.assertEqual(gl._series_stack_edges("n", links, "p"), {"n": stack, "p": {}})
                # With one it straps the stage output and that rail.
                self.assertEqual(gl._series_stack_edges("n", links, "p", "VDD"),
                                 {"n": stack, "p": {"Y": True, "VDD": False}})
                self.assertEqual(gl._series_stack_edges("p", links, "n", "VSS"),
                                 {"p": stack, "n": {"Y": True, "VSS": False}})


class CompoundGateContactRows(unittest.TestCase):
    """Issue #487: the contact rows of every compound-gate network -- the
    series-parallel shape alone or beside an output inverter, two series
    chains and the MUX2 built on them -- come from one rule,
    `_compound_gate_edges`: the stage output on the rail-facing row of each
    strip, each junction on the channel-facing row of its own strip and each
    strip's rail on its rail-facing one. AOI221 keeps its own map."""

    # One catalog cell per recognizer, its series stack NMOS as build() emits it,
    # and whether the shape's rows are the shared rule's.
    SHAPES = ((S5L_SERIES_PARALLEL, "s5l_a21oi_1", "_series_parallel", True),
              (S5L_A21O, "s5l_a21o_1", "_series_parallel_output_inverter", True),
              (S5L_A22OI, "s5l_a22oi_1", "_two_series_chains", True),
              (S5L_MUX_XOR, "s5l_mux2_1", "_two_series_chains_select", True),
              (S5L_A22OI, "s5l_a221oi_1", "_two_series_chains_direct", False))

    def test_each_junction_takes_the_channel_facing_row_of_its_own_strip(self):
        # The series-parallel network names one junction of each strip, the two
        # series chains two of the stack strip's before the other strip's.
        for junctions, stack in ((("n1", "n2"), {"Y": False, "n1": True}),
                                 (("n1", "n2", "n3"), {"Y": False, "n1": True, "n2": True})):
            with self.subTest(junctions=junctions):
                self.assertEqual(gl._compound_gate_edges("n", "Y", junctions, "VSS", "p", "VDD"),
                                 {"n": {**stack, "VSS": False}, "p": {"Y": False, junctions[-1]: True, "VDD": False}})
                # Keyed by the strips' kinds: a PMOS stack swaps the two.
                self.assertEqual(gl._compound_gate_edges("p", "Y", junctions, "VDD", "n", "VSS"),
                                 {"p": {**stack, "VDD": False}, "n": {"Y": False, junctions[-1]: True, "VSS": False}})

    def test_every_compound_gate_shape_asks_the_one_rule_in_both_polarities(self):
        for cfg, name, recognizer, shared in self.SHAPES:
            proc = cfg["process"]
            vss, vdd = proc["vss_net"], proc["vdd_net"]
            devices = gl.gn.build(cell_named(name, cfg["cells"]), proc, gl.gn.contact_floor_nm(cfg["layout"])).devices
            # The same network with the strips' roles swapped -- every NMOS a
            # PMOS, each rail the other one -- is the shape with a PMOS stack.
            rails = {vss: vdd, vdd: vss}
            mirror = [("p" if d[0] == "n" else "n", rails.get(d[1], d[1]), d[2], rails.get(d[3], d[3]), *d[4:])
                      for d in devices]
            for kind, devs in (("n", devices), ("p", mirror)):
                with self.subTest(cell=name, stack=kind):
                    nd, pd = ([d for d in devs if d[0] == k] for k in ("n", "p"))
                    stack, parallel, rail, other_rail = (nd, pd, vss, vdd) if kind == "n" else (pd, nd, vdd, vss)
                    found = getattr(gl, recognizer)(stack, parallel, rail, other_rail)
                    # The inverter shapes return their plan beside the nets they name.
                    signal, junctions = ((found[1], found[2]) if isinstance(found[0], tuple)
                                         else (found[0][0][1], found[4]))
                    with patch.object(gl, "_compound_gate_edges", wraps=gl._compound_gate_edges) as rule:
                        self.assertIsNotNone(gl._folded_stack(nd, pd, proc))
                    if shared:
                        rule.assert_called_once_with(stack[0][0], signal, junctions, rail, parallel[0][0], other_rail)
                    else:
                        # AOI221's complement straps the pin and the junction next
                        # to the rail on the channel-facing row: its map is its own.
                        rule.assert_not_called()


class NmosFirstPairing(unittest.TestCase):
    """Issue #472: a folded plan leads with its series strip, and one rule,
    `_nmos_first`, turns it into the NMOS-first pairing `_layout_pairing`
    draws. Each strip's order moves with its own breaks, so a PMOS stack swaps
    the two strips whole. Every shape of `_folded_stack` that plans
    series-first asks it; the four-device construction builds both orders
    directly."""

    # One catalog cell per recognizer, its series stack NMOS as build() emits it.
    SHAPES = ((S5L_NAND2_NOR2, "s5l_nand2_1", gl._single_stage_two_input),
              (S5L_AND_OR, "s5l_and2_1", gl._folded_two_input),
              (S5L_NAND2B_NOR2B, "s5l_nand2b_1", partial(gl._input_inverter, gl._single_stage_two_input)),
              (S5L_NAND_NOR3, "s5l_nand3_1", gl._single_stage_three_input),
              (S5L_SERIES_PARALLEL, "s5l_a21oi_1", gl._series_parallel),
              (S5L_AND_OR3, "s5l_and3_1", gl._folded_three_input),
              (S5L_NAND3B, "s5l_nand3b_1", partial(gl._input_inverter, gl._single_stage_three_input)),
              (S5L_A21O, "s5l_a21o_1", gl._series_parallel_output_inverter),
              (S5L_A22OI, "s5l_a22oi_1", gl._two_series_chains),
              (S5L_A22OI, "s5l_a221oi_1", gl._two_series_chains_direct))

    def test_each_order_moves_with_its_own_breaks(self):
        sord, sbrk, pord, pbrk = [(0, "Y", "n1"), (1, "n1", "RAIL")], (1,), [(1, "Y", "OTHER"), (0, "Y", "OTHER")], ()
        nmos, pmos = [("n", "Y", "A", "n1", 740, 2)], [("p", "Y", "A", "n1", 1120, 2)]
        # The nets a recognizer names after its strips are not part of the pairing.
        for plan in ((sord, sbrk, pord, pbrk), (sord, sbrk, pord, pbrk, ("n1", "n2"))):
            with self.subTest(plan=len(plan)):
                self.assertEqual(gl._nmos_first(nmos, plan), (sord, sbrk, pord, pbrk))
                self.assertEqual(gl._nmos_first(pmos, plan), (pord, pbrk, sord, sbrk))

    def test_every_series_first_shape_asks_the_one_rule_in_both_polarities(self):
        for cfg, name, recognizer in self.SHAPES:
            proc = cfg["process"]
            vss, vdd = proc["vss_net"], proc["vdd_net"]
            devices = gl.gn.build(cell_named(name, cfg["cells"]), proc, gl.gn.contact_floor_nm(cfg["layout"])).devices
            # The same network with the strips' roles swapped -- every NMOS a
            # PMOS, each rail the other one -- is the shape with a PMOS stack.
            rails = {vss: vdd, vdd: vss}
            mirror = [("p" if d[0] == "n" else "n", rails.get(d[1], d[1]), d[2], rails.get(d[3], d[3]), *d[4:])
                      for d in devices]
            for kind, devs in (("n", devices), ("p", mirror)):
                with self.subTest(cell=name, stack=kind):
                    nd, pd = ([d for d in devs if d[0] == k] for k in ("n", "p"))
                    stack, parallel, rail, other_rail = (nd, pd, vss, vdd) if kind == "n" else (pd, nd, vdd, vss)
                    found = recognizer(stack, parallel, rail, other_rail)
                    # The inverter shapes return their plan beside the nets they name.
                    plan = found[0] if isinstance(found[0], tuple) else found
                    with patch.object(gl, "_nmos_first", wraps=gl._nmos_first) as rule:
                        pairing, _, _ = gl._folded_stack(nd, pd, proc)
                    rule.assert_called_once_with(stack, plan)
                    self.assertEqual(pairing, plan[:4] if kind == "n" else (*plan[2:4], *plan[:2]))
                    # Each strip holds its own devices, on their own terminals.
                    for devs_, order in ((nd, pairing[0]), (pd, pairing[2])):
                        self.assertEqual([{left, right} for _, left, right in order],
                                         [{devs_[i][1], devs_[i][3]} for i, _, _ in order])
        # The four-device construction orders both strips by index itself.
        nand4 = dict(name="s5l_nand4_1", family="nand4", drive=1, inputs=list("ABCD"), outputs={"Y": "!(A*B*C*D)"})
        devices = gl.gn.build(nand4, T1_FIXTURE["process"], gl.gn.contact_floor_nm(T1_FIXTURE["layout"])).devices
        with patch.object(gl, "_nmos_first", wraps=gl._nmos_first) as rule:
            self.assertIsNotNone(gl._folded_stack(*([d for d in devices if d[0] == k] for k in ("n", "p")),
                                                  T1_FIXTURE["process"]))
        rule.assert_not_called()


class ChannelCapacity(unittest.TestCase):
    """Issue #466: how many horizontal Metal1 track heights the channel
    holds, between its track floor and the gate pads, is one calculation,
    `_channel_capacity`, and the direct-join guard, the dedicated plan and
    the shared packer each read it."""

    @staticmethod
    def channel(cell, cfg):
        """The channel of `cell` drawn alone on `cfg`: (track floor, gate pad
        row, rules). The floor clears the contact stubs of the tallest NMOS
        finger, the pad row hangs under the tallest PMOS finger."""
        lay, proc = cfg["layout"], cfg["process"]
        built = gl.gn.build(cell, proc, gl.gn.contact_floor_nm(lay))
        n_y1 = lay["n_diff_y0_nm"] + max(d[4] // d[5] for d in built.devices if d[0] == "n")
        p_y0 = lay["row_height_nm"] - lay["p_diff_top_margin_nm"] - max(d[4] // d[5] for d in built.devices if d[0] == "p")
        R = lay["rules"]
        return (n_y1 - R["activ_enc_cont_nm"] + R["m1_space_nm"],
                p_y0 - R["poly_to_activ_nm"] - R["poly_enc_cont_nm"] - R["cont_nm"], R)

    @staticmethod
    def drawn(cell, base, tracks, capacity=None):
        """The GDS of `cell` generated alone on `base` at `tracks` configured
        tracks, the channel's capacity forced to `capacity` when given."""
        cfg = one_cell_cfg(cell, base)
        cfg["layout"]["channel_tracks"] = tracks
        if capacity is None:
            return gl.generate(cfg)[cell["name"] + ".gds"]
        with patch.object(gl, "_channel_capacity", return_value=capacity):
            return gl.generate(cfg)[cell["name"] + ".gds"]

    def test_counts_each_track_height_that_clears_the_gate_pads(self):
        """Track t fits while `track_base + t * pitch + m1_width_nm +
        m1_space_nm <= gate_pad_y`, the pitch the width plus the spacing. The
        helper counts the tracks that fit, for every width, spacing and pair
        of levels, and none once the pad row is at or below the floor."""
        for mw, ms in itertools.product(range(1, 6), repeat=2):
            R = {"m1_width_nm": mw, "m1_space_nm": ms}
            pitch = mw + ms
            for track_base in (0, 5, 1010):
                fits = {gate_pad_y: sum(1 for t in range(8) if track_base + t * pitch + mw + ms <= gate_pad_y)
                        for gate_pad_y in range(track_base - 2 * pitch, track_base + 6 * pitch + 1)}
                wrong = [gate_pad_y for gate_pad_y, n in fits.items()
                         if gl._channel_capacity(track_base, gate_pad_y, R) != n]
                with self.subTest(mw=mw, ms=ms, track_base=track_base):
                    self.assertEqual(wrong, [])

    def test_direct_join_guard_reads_the_capacity(self):
        """`buf_1` needs two tracks, for X_i and X. One configured track joins
        X directly in its one column (issue #256); two or more leave each net
        its own track when the channel holds both heights, which is the
        guard's physical test. The example row holds two beside `buf_1`'s
        strips, so two and three configured tracks draw X_i and X a track
        each; the capacity read as one keeps the one-track layout at both
        settings, byte for byte. Beside `fx_buf_1` the T1 row holds one, so
        two and three configured tracks keep the direct join; read as two,
        the guard stands aside and X takes a track of its own."""
        cell = cell_named("buf_1", ROADMAP_CENSUS)
        self.assertEqual(gl._channel_capacity(*self.channel(cell, one_cell_cfg(cell))), 2)
        joined = self.drawn(cell, CFG, 1)
        self.assertNotEqual(self.drawn(cell, CFG, 2), joined)
        self.assertEqual(self.drawn(cell, CFG, 2), self.drawn(cell, CFG, 3))
        for tracks in (2, 3):
            with self.subTest(cell="buf_1", tracks=tracks):
                self.assertEqual(self.drawn(cell, CFG, tracks, capacity=1), joined)
                self.assertEqual(self.drawn(cell, CFG, tracks, capacity=2), self.drawn(cell, CFG, tracks))
        cell = cell_named("fx_buf_1", T1_FIXTURE["cells"])
        self.assertEqual(gl._channel_capacity(*self.channel(cell, one_cell_cfg(cell, T1_FIXTURE))), 1)
        joined = self.drawn(cell, T1_FIXTURE, 1)
        self.assertEqual([self.drawn(cell, T1_FIXTURE, t) for t in (2, 3)], [joined, joined])
        for tracks in (2, 3):
            with self.subTest(cell="fx_buf_1", tracks=tracks):
                self.assertEqual(self.drawn(cell, T1_FIXTURE, tracks, capacity=1), joined)
                self.assertNotEqual(self.drawn(cell, T1_FIXTURE, tracks, capacity=2), joined)

    def test_dedicated_plan_names_the_first_track_past_the_capacity(self):
        """The plan gives the nets a track each, in order, and refuses at the
        first track the channel is too short for: number `capacity + 1`, of
        net `need[capacity]`. The configured limit keeps its own diagnostic
        and its precedence: at one track `nand2_2` names the config limit
        whatever the channel holds. The example row holds one height beside
        `nand2_2`'s strips, so its unforced plan at two tracks refuses the
        second track, of n1; read as two, the plan fits and the pairing
        fails further on, on a gate contact."""
        cell = cell_named("nand2_2", ROADMAP_CENSUS)
        cfg = one_cell_cfg(cell)
        self.assertEqual(gl._channel_capacity(*self.channel(cell, cfg)), 1)
        built = gl.gn.build(cell, cfg["process"], gl.gn.contact_floor_nm(cfg["layout"]))
        ndevs = [d for d in built.devices if d[0] == "n"]
        pdevs = [d for d in built.devices if d[0] == "p"]
        pairing = next(gl.order_strips(ndevs, pdevs))
        config_limit = "nets ['Y', 'n1'] need 2 channel tracks, config allows 1"
        too_short = "channel too short for track 2 of net n1"
        for tracks, capacity, refusal in ((1, 0, config_limit), (1, 2, config_limit), (2, 0, "channel too short for track 1 of net Y"),
                                          (2, 1, too_short), (5, 1, too_short)):
            with self.subTest(tracks=tracks, capacity=capacity):
                cfg["layout"]["channel_tracks"] = tracks
                with patch.object(gl, "_channel_capacity", return_value=capacity):
                    with self.assertRaises(gl._TrackFitError) as cm:
                        gl._layout_pairing(cell, cfg["process"], cfg["layout"], ndevs, pdevs, pairing)
                self.assertEqual(str(cm.exception), refusal)
        cfg["layout"]["channel_tracks"] = 2
        with self.assertRaises(gl._TrackFitError) as cm:
            gl._layout_pairing(cell, cfg["process"], cfg["layout"], ndevs, pdevs, pairing)
        self.assertEqual(str(cm.exception), too_short)
        with patch.object(gl, "_channel_capacity", return_value=2):
            with self.assertRaises(gl.PlaceError) as cm:
                gl._layout_pairing(cell, cfg["process"], cfg["layout"], ndevs, pdevs, pairing)
        self.assertNotIsInstance(cm.exception, gl._TrackFitError)
        self.assertIn("no Metal1-clean spot for the gate contact of A", str(cm.exception))

    def test_shared_packer_offers_heights_up_to_the_capacity(self):
        """The packer lays its groups on at most `channel_tracks` heights and
        at most `capacity` of them: two nets whose spans overlap take a height
        each, two with disjoint spans share one, and with no height on offer
        it packs nothing. At two configured tracks `fx_buf_4`'s X and X_i,
        whose spans are disjoint, pack on the one height the T1 row holds
        beside its strips (issue #347); with the capacity read as zero the
        packer has nothing to offer and the plan's refusal stands."""
        R = {"m1_width_nm": 160, "m1_space_nm": 180}

        def attachments(x):
            return [((x, 900, x + 160, 1060), "below")]

        overlapping = {"a": attachments(1000), "b": attachments(1100)}
        disjoint = {"a": attachments(1000), "b": attachments(2000)}
        for tracks, capacity in ((1, 1), (2, 1), (2, 2), (5, 2), (3, 4), (1, 5), (4, 0)):
            with self.subTest(tracks=tracks, capacity=capacity):
                with patch.object(gl, "_channel_capacity", return_value=capacity):
                    laid = gl._shared_tracks(["a", "b"], set(), overlapping, 1010, 1860, {"channel_tracks": tracks}, R)
                    shared = gl._shared_tracks(["a", "b"], set(), disjoint, 1010, 1860, {"channel_tracks": tracks}, R)
                offered = min(tracks, capacity)
                self.assertEqual(laid, {"a": (1010, 1170), "b": (1350, 1510)} if offered >= 2 else None)
                self.assertEqual(shared, {"a": (1010, 1170), "b": (1010, 1170)} if offered >= 1 else None)
        cell = cell_named("fx_buf_4", T1_FIXTURE["cells"])
        self.assertEqual(gl._channel_capacity(*self.channel(cell, one_cell_cfg(cell, T1_FIXTURE))), 1)
        self.assertEqual(self.drawn(cell, T1_FIXTURE, 2), self.drawn(cell, T1_FIXTURE, 1))
        self.assertNotEqual(self.drawn(cell, T1_FIXTURE, 2, capacity=2), self.drawn(cell, T1_FIXTURE, 1))
        cfg = one_cell_cfg(cell, T1_FIXTURE)
        cfg["layout"]["channel_tracks"] = 2
        with patch.object(gl, "_channel_capacity", return_value=0):
            assert_place_error(self, cfg, "fx_buf_4", "channel too short for track 1 of net X")


class SharedInputInverter(unittest.TestCase):
    """Issue #490: one recognizer, `_input_inverter`, places the input
    inverter beside the two- and the three-device stack, so each condition it
    sets on the inverter and its load holds for both."""

    SHAPES = ((S5L_NAND2B_NOR2B, "s5l_nand2b_1", gl._single_stage_two_input, ("n1",)),
              (S5L_NAND3B, "s5l_nand3b_1", gl._single_stage_three_input, ("n1", "n2")))

    def test_each_condition_on_the_inverter_refuses_both_stacks(self):
        def edit(devs, gate, **changes):
            """`devs` with the device on `gate` having terminals replaced."""
            return [d[:1] + tuple(changes.get(k, d[i]) for i, k in enumerate("dgs", 1)) + d[4:] if d[2] == gate else d
                    for d in devs]

        def rename(devs, old, new):
            return [d[:1] + tuple(new if t == old else t for t in d[1:4]) + d[4:] for d in devs]

        for cfg, name, network, junctions in self.SHAPES:
            proc = cfg["process"]
            devices = gl.gn.build(cell_named(name, cfg["cells"]), proc, gl.gn.contact_floor_nm(cfg["layout"])).devices
            nd, pd = ([d for d in devices if d[0] == k] for k in ("n", "p"))
            recognize = partial(gl._input_inverter, network)
            self.assertEqual(recognize(nd, pd, "VSS", "VDD")[1:], ("Y", junctions))
            for why, stack, parallel in (
                    ("the inverter ends off the rail", edit(nd, "A_N", s="other"), pd),
                    ("its complement has another gate", nd, edit(pd, "A_N", g="other")),
                    ("its complement ends off the other rail", nd, edit(pd, "A_N", s="VSS")),
                    ("it drives a junction of the stack", rename(nd, "A_N_b", "n1"), rename(pd, "A_N_b", "n1")),
                    ("it drives its own gate", rename(nd, "A_N", "A_N_b"), rename(pd, "A_N", "A_N_b")),
                    ("it drives two gates", rename(nd, "B", "A_N_b"), rename(pd, "B", "A_N_b"))):
                with self.subTest(cell=name, why=why):
                    self.assertIsNone(recognize(stack, parallel, "VSS", "VDD"))


class FoldedInputInverter(unittest.TestCase):
    """Issue #384: a single-finger inverter drives one gate of the folded pair."""

    def test_pinned_cells_regenerate_the_evidence_at_every_track_count(self):
        self.assertEqual({cell["name"]: (cell["inputs"], cell["outputs"]) for cell in S5L_NAND2B_NOR2B["cells"]},
                         {"s5l_nand2b_1": (["A_N", "B"], {"Y": "!(!A_N*B)"}),
                          "s5l_nor2b_1": (["A", "B_N"], {"Y": "!(A+!B_N)"})})
        for cell in S5L_NAND2B_NOR2B["cells"]:
            filename = cell["name"] + ".gds"
            evidence = (FOLDED_STACK_DRC / filename).read_bytes()
            cfg = one_cell_cfg(cell, S5L_NAND2B_NOR2B)
            for tracks in range(1, 6):
                with self.subTest(cell=cell["name"], tracks=tracks):
                    cfg["layout"]["channel_tracks"] = tracks
                    self.assertEqual(gl.generate(cfg)[filename], evidence)

    def test_plan_checks_the_inverter_and_its_load(self):
        proc = S5L_NAND2B_NOR2B["process"]
        for cell in S5L_NAND2B_NOR2B["cells"]:
            with self.subTest(cell=cell["name"]):
                devices = gl.gn.build(cell, proc).devices
                nd, pd = ([d for d in devices if d[0] == k] for k in ("n", "p"))
                self.assertIsNone(gl._single_stage_three_input(nd, pd, "VSS", "VDD"))
                self.assertIsNone(gl._single_stage_three_input(pd, nd, "VDD", "VSS"))
                pairing, _, signal = gl._folded_stack(nd, pd, proc)
                self.assertEqual(signal, "Y")
                net = INPUT_INVERTER_NETS[cell["name"]]
                for devs, order in ((nd, pairing[0]), (pd, pairing[2])):
                    # The inverter faces the first gate for NAND, the last for NOR.
                    self.assertEqual([devs[i][2] for i, _, _ in order],
                                     ["A_N", net, "B"] if net == "A_N_b" else ["A", net, "B_N"])
                # No matching inverter drain, or no stage gate driven by that drain.
                split = [(k, "other" if d == net else d, g, s, w, f) for k, d, g, s, w, f in pd]
                self.assertIsNone(gl._folded_stack(nd, split, proc))
                unloaded = [(k, d, "other" if g == net else g, s, w, f) for k, d, g, s, w, f in devices]
                self.assertIsNone(gl._folded_stack([d for d in unloaded if d[0] == "n"],
                                                   [d for d in unloaded if d[0] == "p"], proc))

    def test_plan_follows_the_terminals_in_any_device_order(self):
        """The two-input stack is read from its terminals, so every order of
        either strip's devices gives the same drawing (issue #490)."""
        proc = S5L_NAND2B_NOR2B["process"]

        def drawn(nd, pd):
            (nord, nbrk, pord, pbrk), edges, signal = gl._folded_stack(nd, pd, proc)
            return ([(nd[i], l, r) for i, l, r in nord], nbrk, [(pd[i], l, r) for i, l, r in pord], pbrk, edges, signal)

        for cell in S5L_NAND2B_NOR2B["cells"]:
            devices = gl.gn.build(cell, proc).devices
            nd, pd = ([d for d in devices if d[0] == k] for k in ("n", "p"))
            for ns, ps in itertools.product(itertools.permutations(nd), itertools.permutations(pd)):
                with self.subTest(cell=cell["name"], n=[d[2] for d in ns], p=[d[2] for d in ps]):
                    self.assertEqual(drawn(ns, ps), drawn(nd, pd))

    def test_one_track_joins_the_inverter_and_output_separately(self):
        proc, lay = S5L_NAND2B_NOR2B["process"], S5L_NAND2B_NOR2B["layout"]
        self.assertEqual((proc, lay), (T1_FIXTURE["process"], T1_FIXTURE["layout"]))
        pitch = lay["gate_pitch_nm"]
        lo = lay["n_diff_y0_nm"] + proc["unit_n_nm"]
        hi = lay["row_height_nm"] - lay["p_diff_top_margin_nm"] - proc["unit_p_nm"]

        def runs(rects):
            """Horizontal Metal1 levels between the strips."""
            return {(b, t) for left, b, right, t in rects if lo <= b < t <= hi and right - left > t - b}

        for cell in S5L_NAND2B_NOR2B["cells"]:
            with self.subTest(cell=cell["name"]):
                net = INPUT_INVERTER_NETS[cell["name"]]
                S, W, H = gl.layout_cell(cell, proc, lay)
                self.assertEqual((W, H), (13 * pitch, lay["row_height_nm"]))
                boxes, roots = m1_components(S)
                assert_m1_spacing(self, boxes, roots, lay["rules"]["m1_space_nm"])
                self.assertEqual(len(set(roots)), 7)  # five pins, inverter output, stack junction
                labels = {*cell["inputs"], "Y", "VDD", "VSS", net}
                self.assertEqual({t for _, _, _, t in S.labels}, labels)
                self.assertEqual(len({m1_label_root(S, t)[2] for t in labels}), len(labels))
                self.assertFalse([t for t, *_ in off_grid_labels(S, pitch) if t != net])
                assert_driven_route(self, S, net, H)
                y_boxes, y_cuts = m1_route(S, "Y")
                self.assertEqual(len(y_cuts), 5)  # two series islands and three parallel ones
                self.assertFalse(any(cont_on_poly(S, c) for c in y_cuts))
                inv_boxes, inv_cuts = m1_route(S, net)
                self.assertEqual(sum(cont_on_poly(S, c) for c in inv_cuts), 1)
                self.assertEqual(len(runs(y_boxes)), 1)
                self.assertEqual(runs(y_boxes), runs(inv_boxes))


class SingleStageInputInverter(unittest.TestCase):
    """Issue #384: a single-finger input inverter beside the three-device
    stack whose first or last gate it drives, on the SG13CMOS5L 3360 nm row,
    from the pinned catalog entry of `s5l_nand3b.json` (its process and
    layout blocks are `t1_row3360.json`'s). It is the single-stage
    three-input construction with the inverter added at one end of the
    stack, its drains facing the stack across the one break both strips
    share. The stack straps as it does without the inverter -- `Y` on the
    channel-facing row of each strip, one bar through the channel, each
    junction on its own row -- so `Y` takes no track. The inverter net takes
    the channel's one track alone, from its drains to a contact midway
    across the break on poly extended from the gate it drives, and stops
    short of the `Y` bar. The external input pads sit on the channel floor,
    the other side of the channel."""

    NET = "A_N_b"
    PITCHES = 15
    ENDS = {"x_nand3b_last_1": (["B", "C", "A_N"], "!(B*C*!A_N)", "n"),
            "x_nor3b_first_1": (["C_N", "A", "B"], "!(!C_N+A+B)", "p"),
            "x_nor3b_last_1": (["A", "B", "C_N"], "!(A+B+!C_N)", "p")}

    def cfg(self, cell, tracks=1):
        cfg = one_cell_cfg(cell, S5L_NAND3B)
        cfg["layout"]["channel_tracks"] = tracks
        return cfg

    def assert_routed(self, cell, cfg):
        """`cell` places as this shape and returns its shapes, read from the
        drawn geometry: every pin, the inverter net and each of the two
        junctions is its own conductor; `Y` is two straps and one bar through
        the channel and takes no track; the inverter net is one conductor
        from both inverter drains to one gate contact, with a single
        horizontal run between the strips that clears the `Y` bar; each
        input has one pad; every external label sits on the routing grid."""
        lay, proc = cfg["layout"], cfg["process"]
        H, pitch = lay["row_height_nm"], lay["gate_pitch_nm"]
        mw, ms = lay["rules"]["m1_width_nm"], lay["rules"]["m1_space_nm"]
        S, W, _ = gl.layout_cell(cell, proc, lay)
        self.assertEqual(W, self.PITCHES * pitch)
        _, pitch, n_y1, p_y0, *_ = channel_levels(cell, S5L_NAND3B)
        boxes, roots = m1_components(S)
        assert_m1_spacing(self, boxes, roots, ms)
        inverted, = [p for p in cell["inputs"] if p.endswith("_N")]
        net = inverted + "_b"
        labels = {*cell["inputs"], "Y", proc["vdd_net"], proc["vss_net"], net}
        self.assertEqual({t for _, _, _, t in S.labels}, labels)
        named = {m1_label_root(S, t)[2] for t in labels}
        self.assertEqual(len(named), len(labels))
        junctions = [b for i, b in enumerate(boxes) if roots[i] not in named]
        self.assertEqual((len(set(roots)), len(junctions)), (len(labels) + 2, 2))
        self.assertEqual([t for t, *_ in off_grid_labels(S, pitch)], [net])
        series = "n" if max(d[5] for d in gl.gn.build(cell, proc).devices if d[0] == "n") > 1 else "p"
        self.assertTrue(all(b[3] <= n_y1 if series == "n" else p_y0 <= b[1] for b in junctions), junctions)
        y_boxes, y_cuts = m1_route(S, "Y")
        bars = [b for b in y_boxes if b[1] < n_y1 and b[3] > p_y0]
        self.assertEqual([b[2] - b[0] for b in bars], [mw], y_boxes)
        self.assertEqual([b for b in y_boxes if n_y1 <= b[1] and b[3] <= p_y0 and b[2] - b[0] > b[3] - b[1]], [])
        self.assertFalse(any(cont_on_poly(S, c) for c in y_cuts))
        self.assertTrue(any(c[4] <= n_y1 for c in y_cuts), "Y does not reach the NMOS strip")
        self.assertTrue(any(c[2] >= p_y0 for c in y_cuts), "Y does not reach the PMOS strip")
        net_boxes, net_cuts = m1_route(S, net)
        assert_driven_route(self, S, net, H)
        self.assertEqual(sum(cont_on_poly(S, c) for c in net_cuts), 1)
        runs = [b for b in net_boxes if n_y1 <= b[1] and b[3] <= p_y0 and b[2] - b[0] > b[3] - b[1]]
        self.assertEqual(len(runs), 1, net_boxes)
        self.assertFalse(gl._overlap_or_close(runs[0], bars[0], ms), (runs[0], bars[0]))
        for pin in cell["inputs"]:
            pad, = m1_route(S, pin)[1]
            self.assertTrue(cont_on_poly(S, pad), pin)
        return S

    def test_fixture_is_the_pinned_row_and_entry(self):
        entry, = S5L_NAND3B["cells"]
        self.assertEqual((entry["name"], entry["drive"], entry["inputs"], entry["outputs"]),
                         ("s5l_nand3b_1", 1, ["A_N", "B", "C"], {"Y": "!(!A_N*B*C)"}))
        for key in ("process", "layout"):
            self.assertEqual(S5L_NAND3B[key], T1_FIXTURE[key], key)
        built = gl.gn.build(entry, S5L_NAND3B["process"], gl.gn.contact_floor_nm(S5L_NAND3B["layout"]))
        self.assertEqual([(d[0], d[1], d[2], d[3], d[5]) for d in built.devices],
                         [("n", "A_N_b", "A_N", "VSS", 1), ("p", "A_N_b", "A_N", "VDD", 1),
                          ("n", "Y", "A_N_b", "n1", 3), ("n", "n1", "B", "n2", 3), ("n", "n2", "C", "VSS", 3),
                          ("p", "Y", "A_N_b", "VDD", 1), ("p", "Y", "B", "VDD", 1), ("p", "Y", "C", "VDD", 1)])
        self.assertEqual({d[4] // d[5] for d in built.devices if d[0] == "n"}, {740})
        self.assertEqual({d[4] // d[5] for d in built.devices if d[0] == "p"}, {1120})

    def test_pinned_cell_regenerates_the_evidence_at_every_track_count(self):
        """Every track setting from 1 to 5 and two independent CLI runs give
        the committed evidence GDS byte for byte."""
        cell, = S5L_NAND3B["cells"]
        filename = cell["name"] + ".gds"
        evidence = (FOLDED_STACK_DRC / filename).read_bytes()
        for tracks in range(1, 6):
            with self.subTest(tracks=tracks):
                self.assertEqual(gl.generate(self.cfg(cell, tracks))[filename], evidence)
        for _ in range(2):
            with run_config(self.cfg(cell)) as (r, gds):
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual((gds / filename).read_bytes(), evidence)

    def test_plan_is_the_single_stage_stack_with_the_inverter_beside_its_load(self):
        proc = S5L_NAND3B["process"]
        cell, = S5L_NAND3B["cells"]
        devices = gl.gn.build(cell, proc).devices
        nd, pd = ([d for d in devices if d[0] == k] for k in ("n", "p"))
        self.assertIsNone(gl._single_stage_three_input(nd, pd, "VSS", "VDD"))
        self.assertIsNone(gl._single_stage_three_input(pd, nd, "VDD", "VSS"))
        self.assertEqual(gl._folded_stack(nd, pd, proc),
                         (([(0, "VSS", self.NET), (1, "Y", "n1"), (2, "n1", "n2"), (3, "n2", "VSS")], (1,),
                           [(0, "VDD", self.NET), (1, "Y", "VDD"), (2, "VDD", "Y"), (3, "Y", "VDD")], (1,)),
                          {"n": {"Y": True, "n1": False, "n2": True, "VSS": False}, "p": {"Y": True, "VDD": False}},
                          "Y"))
        for rename in (
                lambda k, d, g, s, w, f: (k, "other" if d == self.NET and k == "p" else d, g, s, w, f),
                lambda k, d, g, s, w, f: (k, d, "other" if g == self.NET else g, s, w, f),
                lambda k, d, g, s, w, f: (k, d, "other" if g == "B" and k == "p" else g, s, w, f)):
            renamed = [rename(*d) for d in devices]
            self.assertIsNone(gl._folded_stack([d for d in renamed if d[0] == "n"],
                                                [d for d in renamed if d[0] == "p"], proc))
        middle = {"name": "x_nand3b_mid_1", "family": "nand3b", "drive": 1, "inputs": ["B", "A_N", "C"],
                  "outputs": {"Y": "!(B*!A_N*C)"}}
        devices = gl.gn.build(middle, proc).devices
        nd, pd = ([d for d in devices if d[0] == k] for k in ("n", "p"))
        self.assertIsNone(gl._folded_stack(nd, pd, proc))
        assert_place_error(self, self.cfg(middle), middle["name"], "need 4 channel tracks, config allows 1", cli=True)

    def test_pinned_geometry(self):
        """The measured cell, 6300 x 3360 nm: the inverter, a break of three
        pitches, then the stack. The inverter net runs at pad height from
        the inverter's drains at x = 840 nm to its contact at x = 1470 nm;
        the `Y` bar at x = 2100 nm is 470 nm beyond the run's end."""
        lay = S5L_NAND3B["layout"]
        H = lay["row_height_nm"]
        cell, = S5L_NAND3B["cells"]
        S = self.assert_routed(cell, self.cfg(cell))
        R, pitch, n_y1, p_y0, gate_pad_y, low_pad_y, *_ = channel_levels(cell, S5L_NAND3B)
        mw, cont, pw = R["m1_width_nm"], R["cont_nm"], R["poly_width_nm"]
        self.assertEqual((n_y1, p_y0, gate_pad_y, low_pad_y), (1090, 1910, 1610, 1230))
        gap_mid = (2 * pitch + 5 * pitch) // 2

        def strip_rows(strip):
            """(rail-facing, channel-facing) contact rows of a diffusion strip."""
            lo, hi = ((lay["n_diff_y0_nm"], n_y1) if strip == "n"
                      else (p_y0, H - lay["p_diff_top_margin_nm"]))
            rows = sorted({c[2] for c in S.boxes if c[0] == "cont" and lo <= c[2] and c[4] <= hi})
            pair = (rows[0], rows[-1]) if strip == "n" else (rows[-1], rows[0])
            return tuple((y, y + cont) for y in pair)

        rail_row, channel_row = strip_rows("n")
        par_rail_row, par_channel_row = strip_rows("p")
        boxes, roots = m1_components(S)
        y_boxes, y_cuts = m1_route(S, "Y")
        bar, = [b for b in y_boxes if b[1] < n_y1 and b[3] > p_y0]
        self.assertEqual(bar, (5 * pitch - mw // 2, channel_row[0], 5 * pitch + mw // 2, par_channel_row[1]))
        self.assertEqual(sorted(b for b in y_boxes if b is not bar),
                         [(bar[0], channel_row[0], 7 * pitch + mw // 2, channel_row[1]),
                          (bar[0], par_channel_row[0], 11 * pitch + mw // 2, par_channel_row[1])])
        self.assertEqual(sorted((c[1] + cont // 2, c[2]) for c in y_cuts),
                         [(5 * pitch, channel_row[0]), (5 * pitch, par_channel_row[0]),
                          (7 * pitch, channel_row[0]), (11 * pitch, par_channel_row[0])])
        named = {m1_label_root(S, t)[2] for t in ("A_N", "B", "C", "Y", "VSS", "VDD", self.NET)}
        junctions = sorted((b for i, b in enumerate(boxes) if roots[i] not in named), key=lambda b: b[0])
        self.assertEqual(junctions, [(6 * pitch - mw // 2, rail_row[0], 10 * pitch + mw // 2, rail_row[1]),
                                     (9 * pitch - mw // 2, channel_row[0], 13 * pitch + mw // 2, channel_row[1])])
        for strap, row, cols in ((junctions[0], rail_row, (6, 8, 10)), (junctions[1], channel_row, (9, 11, 13))):
            self.assertEqual(sorted((c[1] + cont // 2, c[2]) for c in S.boxes if c[0] == "cont"
                                    and strap[0] <= c[1] and c[3] <= strap[2] and (c[2], c[4]) == row),
                             [(k * pitch, row[0]) for k in cols])
        net_boxes, net_cuts = m1_route(S, self.NET)
        self.assertEqual((min(b[0] for b in net_boxes), min(b[1] for b in net_boxes),
                          max(b[2] for b in net_boxes), max(b[3] for b in net_boxes)),
                         (2 * pitch - mw // 2, rail_row[0], gap_mid + mw // 2, par_rail_row[1]))
        run, = [b for b in net_boxes if b[2] - b[0] > b[3] - b[1]]
        self.assertEqual(run, (2 * pitch - mw // 2, gate_pad_y, gap_mid + mw // 2, gate_pad_y + mw))
        self.assertEqual(bar[0] - run[2], 470)
        drains = [c for c in net_cuts if not cont_on_poly(S, c)]
        self.assertEqual((len(drains), {c[1] + cont // 2 for c in drains}), (5, {2 * pitch}))
        gate, = [c for c in net_cuts if cont_on_poly(S, c)]
        self.assertEqual((gate[1] + cont // 2, gate[2], gate[4]), (gap_mid, gate_pad_y, gate_pad_y + cont))
        pad, = [p[1:] for p in S.boxes if p[0] == "gatpoly" and p[1] <= gate[1] and gate[3] <= p[3]
                and p[2] <= gate[2] and gate[4] <= p[4]]
        self.assertEqual((pad[2], pad[1]), (5 * pitch + pitch // 2 + pw // 2, gate_pad_y - R["poly_enc_cont_nm"]))
        self.assertGreaterEqual(pad[0] - (pitch + pitch // 2 + pw // 2), R["poly_space_nm"])
        for pin in cell["inputs"]:
            pad_cont, = m1_route(S, pin)[1]
            self.assertEqual((pad_cont[2], cont_on_poly(S, pad_cont)), (low_pad_y, True), pin)
        self.assertTrue(all(b[2] <= 2 * pitch - mw // 2 - R["m1_space_nm"] for b in m1_route(S, "A_N")[0]))
        self.assertEqual(sorted((t, x, y) for _, x, y, t in S.labels),
                         [("A_N", pitch, 4 * pitch), (self.NET, gap_mid, gate_pad_y + cont // 2),
                          ("B", 8 * pitch, 4 * pitch), ("C", 11 * pitch, 4 * pitch),
                          ("VDD", pitch, H), ("VSS", pitch, 0), ("Y", 5 * pitch, 3 * pitch)])

    def test_the_inverter_drives_either_end_of_either_stack(self):
        """The shape, not the catalog: the inverter driving the rail-side
        gate of the NMOS stack, or either gate of a PMOS stack, sits beside
        that gate with its drain facing the break, and the cell places the
        same way."""
        proc = S5L_NAND3B["process"]
        for name, (inputs, expr, series) in self.ENDS.items():
            with self.subTest(cell=name):
                cell = {"name": name, "family": name.split("_")[1], "drive": 1, "inputs": inputs,
                        "outputs": {"Y": expr}}
                devices = gl.gn.build(cell, proc).devices
                nd, pd = ([d for d in devices if d[0] == k] for k in ("n", "p"))
                pairing, edges, signal = gl._folded_stack(nd, pd, proc)
                self.assertEqual(signal, "Y")
                inverted, = [p for p in inputs if p.endswith("_N")]
                for order, devs, brk in ((pairing[0], nd, pairing[1]), (pairing[2], pd, pairing[3])):
                    self.assertEqual(len(brk), 1)
                    end = order[0] if brk[0] == 1 else order[-1]
                    toward_break = end[2] if brk[0] == 1 else end[1]
                    self.assertEqual((devs[end[0]][5], toward_break), (1, inverted + "_b"))
                logic = [d for d in (nd if series == "n" else pd) if d[5] > 1]
                rail, other = ("VSS", "VDD") if series == "n" else ("VDD", "VSS")
                self.assertEqual(edges, {series: {"Y": True, logic[0][3]: False, logic[1][3]: True, rail: False},
                                         "p" if series == "n" else "n": {"Y": True, other: False}})
                cfg = self.cfg(cell)
                first = gl.generate(cfg)[name + ".gds"]
                self.assertEqual(gl.generate(cfg)[name + ".gds"], first)
                self.assert_routed(cell, cfg)

    def test_the_fallback_runs_once_after_every_ordinary_pairing_refuses(self):
        cell, = S5L_NAND3B["cells"]
        assert_fallback_draws_last(self, cell, S5L_NAND3B)

    def test_other_folds_of_the_shape_place(self):
        """The shape, not the pinned fold: the stack at 2 to 6 fingers over
        parallel devices at 1 to 3, the inverter kept at one finger, each
        device's width scaled with its fold so a finger keeps its drawn
        width. An even fold parts the stack at every boundary and its
        junction straps cross the breaks."""
        cell, = S5L_NAND3B["cells"]
        lay = S5L_NAND3B["layout"]
        pitch = lay["gate_pitch_nm"]
        build = gl.gn.build

        def refolder(sf, pf):
            def refold(name_cell, proc, floor):
                built = build(name_cell, proc, floor)

                def refolded(k, d, g, s, w, ng):
                    f = 1 if g == "A_N" else sf if k == "n" else pf
                    return k, d, g, s, w * f // ng, f
                built.devices = [refolded(*device) for device in built.devices]
                return built
            return refold

        widths = {(2, 1): 18, (3, 1): 15, (4, 1): 24, (5, 1): 21, (6, 1): 30,
                  (3, 2): 15, (4, 2): 24, (2, 3): 21, (5, 3): 21}
        for (sf, pf), want in widths.items():
            with self.subTest(stack=sf, parallel=pf):
                cfg = self.cfg(cell)
                with patch.object(gl.gn, "build", side_effect=refolder(sf, pf)):
                    first = gl.generate(cfg)[cell["name"] + ".gds"]
                    self.assertEqual(gl.generate(cfg)[cell["name"] + ".gds"], first)
                    S, W, H = gl.layout_cell(cell, cfg["process"], cfg["layout"])
                self.assertEqual((W, H), (want * pitch, lay["row_height_nm"]))
                boxes, roots = m1_components(S)
                assert_m1_spacing(self, boxes, roots, lay["rules"]["m1_space_nm"])
                self.assertEqual(len(set(roots)), 9, "six pins, the inverter net and the two junctions")
                self.assertEqual({t for _, _, _, t in S.labels}, {"A_N", "B", "C", "Y", "VSS", "VDD", self.NET})
                y_boxes, y_cuts = m1_route(S, "Y")
                self.assertEqual(len([b for b in y_boxes if b[3] - b[1] > b[2] - b[0]]), 1, "the Y bar")
                self.assertFalse(any(cont_on_poly(S, c) for c in y_cuts))
                self.assertEqual(sum(cont_on_poly(S, c) for c in m1_route(S, self.NET)[1]), 1)

    def test_committed_reports_grade_the_committed_bytes(self):
        """Tool-free (CI has no klt): the reports beside the evidence GDS
        grade exactly the committed GDS and reference netlist, and that
        netlist is the generator's, from the same catalog entry. Every port
        pairs by name; the two unlabelled junctions pair structurally with
        n1 and n2. The extractor also marks the inverter's output as a
        layout pin, which pairs with the reference's internal A_N_B: a net
        of both inverter drains and one NMOS and one PMOS gate, distinct
        from `Y`."""
        proc, lay = S5L_NAND3B["process"], S5L_NAND3B["layout"]
        entry, = S5L_NAND3B["cells"]
        spice, drc, lvs = assert_committed_reports(self, entry["name"])
        self.assertEqual(len(drc["coverage"]["rules_checked"]), 21)
        self.assertEqual(lvs["counts"]["nets"]["matched"], 9)
        self.assertEqual(lvs["counts"]["devices"], {"layout": 8, "reference": 8, "matched": 8})
        corr = lvs["net_correspondence"]
        self.assertEqual(len(corr), 9)
        ports = [*entry["inputs"], "Y", "VDD", "VSS"]
        self.assertEqual({(n["layout"], n["reference"]) for n in corr if n["layout"][0] != "\\"},
                         {(p, p) for p in ports} | {(self.NET, self.NET.upper())})
        self.assertEqual({n["reference"] for n in corr if n["layout"][0] == "\\"}, {"N1", "N2"})
        self.assertTrue(all(n["pin"] for n in corr if n["layout"][0] != "\\"))
        self.assertEqual(lvs["counts"]["pins"], {"layout": 7, "reference": 6, "matched": 7})
        diff = lvs["pin_set_difference"]
        self.assertEqual((diff["layout_only_pins"], diff["reference_only_pins"]), ([self.NET], []))
        self.assertEqual(re.search(r"^\.subckt \S+ (.*)$", spice.decode(), re.MULTILINE).group(1).split(), ports)
        self.assertEqual(spice.decode(), gl.gn.render(entry, proc, "s5l_nand3b.json", gl.gn.contact_floor_nm(lay)))
        by_name = {n["layout"]: n for n in corr}
        self.assertNotEqual(by_name[self.NET]["layout_id"], by_name["Y"]["layout_id"])
        terminals = by_name[self.NET]["layout_structural_id"].split(",")
        self.assertEqual((len(terminals), sum(t.endswith(".g") for t in terminals)), (4, 2))


class SeriesParallelStack(unittest.TestCase):
    """Issue #384: the single-stage series-parallel networks -- AOI21 and
    OAI21 -- on the SG13CMOS5L 3360 nm row with one configured channel
    track, from the pinned catalog entries of `s5l_series_parallel.json`
    (its process and layout blocks are `t1_row3360.json`'s). One strip
    holds a two-device chain from the pin to its rail and a device between
    the same two nets; the other holds two devices in parallel from the pin
    to a junction and one from the junction to its rail, all folded with one
    even finger count. Each strip straps the pin on its rail-facing contact
    row and its junction on the channel-facing one, over the rail drop in
    the middle of the junction's device. The chain's devices part from each
    other and from the third device; the third sits in shorter columns,
    whose contact row is not the strap's, so its pin nodes are islands that
    rise to the pin's one channel run. That run takes the channel side
    facing the strip holding the islands and the input pads take the other."""

    PITCHES = {"s5l_a21oi_1": 14, "s5l_a21oi_2": 20, "s5l_o21ai_1": 14}
    # right edge of the pin's strap on the stack strip and on the other strip
    STRAP_ENDS = {"s5l_a21oi_1": (1340, 3440), "s5l_a21oi_2": (2180, 5120), "s5l_o21ai_1": (1340, 3440)}
    STACK = {"s5l_a21oi_1": "n", "s5l_a21oi_2": "n", "s5l_o21ai_1": "p"}
    N_ROWS = ((470, 630), (810, 970))  # NMOS contact rows of a 740 nm finger: rail-facing, channel-facing
    P_ROWS = ((2050, 2210), (2730, 2890))  # PMOS contact rows of a 1120 nm finger: channel-facing, rail-facing

    def cfg(self, cell, tracks=1):
        cfg = one_cell_cfg(cell, S5L_SERIES_PARALLEL)
        cfg["layout"]["channel_tracks"] = tracks
        return cfg

    def strips(self, cell):
        built = gl.gn.build(cell, S5L_SERIES_PARALLEL["process"], gl.gn.contact_floor_nm(S5L_SERIES_PARALLEL["layout"]))
        return ([d for d in built.devices if d[0] == "n"], [d for d in built.devices if d[0] == "p"])

    def test_fixture_is_the_pinned_row_and_entries(self):
        self.assertEqual([c["name"] for c in S5L_SERIES_PARALLEL["cells"]], list(self.PITCHES))
        for key in ("layout", "process"):
            self.assertEqual(S5L_SERIES_PARALLEL[key], T1_FIXTURE[key])
        self.assertEqual([c["outputs"]["Y"] for c in S5L_SERIES_PARALLEL["cells"]],
                         ["!((A1*A2)+B1)", "!((A1*A2)+B1)", "!((A1+A2)*B1)"])
        self.assertEqual([c["drive"] for c in S5L_SERIES_PARALLEL["cells"]], [1, 2, 1])
        for cell in S5L_SERIES_PARALLEL["cells"]:
            for d in self.strips(cell)[0] + self.strips(cell)[1]:
                self.assertEqual(d[5], 4 if cell["drive"] == 2 else 2, cell["name"])

    def test_shape_is_read_from_the_terminals_in_electrical_order(self):
        proc = S5L_SERIES_PARALLEL["process"]
        for cell in S5L_SERIES_PARALLEL["cells"]:
            nd, pd = self.strips(cell)
            stack, other = (nd, pd) if self.STACK[cell["name"]] == "n" else (pd, nd)
            rail, other_rail = ("VSS", "VDD") if self.STACK[cell["name"]] == "n" else ("VDD", "VSS")
            with self.subTest(cell=cell["name"]):
                plan = gl._series_parallel(stack, other, rail, other_rail)
                junction, other_junction = ("n1", "n2") if stack is nd else ("n2", "n1")
                self.assertEqual((plan[1], plan[3], plan[4]), ((1, 2), (2,), (junction, other_junction)))
                self.assertEqual([(stack[i][2], l, r) for i, l, r in plan[0]],
                                 [("A1", "Y", junction), ("A2", junction, rail), ("B1", "Y", rail)])
                self.assertEqual([(other[i][2], l, r) for i, l, r in plan[2]],
                                 [("A1", "Y", other_junction), ("A2", "Y", other_junction),
                                  ("B1", other_junction, other_rail)])
                # build() may emit the devices in any order: the plan follows the gates.
                order = [2, 0, 1]
                shuffled = ([stack[i] for i in order], [other[i] for i in order])
                again = gl._series_parallel(*shuffled, rail, other_rail)
                self.assertEqual([(shuffled[0][i][2], l, r) for i, l, r in again[0]],
                                 [(stack[i][2], l, r) for i, l, r in plan[0]])
                pairing, edges, signal = gl._folded_stack(nd, pd, proc)
                self.assertEqual(signal, "Y")
                self.assertEqual(edges, {self.STACK[cell["name"]]: {"Y": False, junction: True, rail: False},
                                         "p" if self.STACK[cell["name"]] == "n" else "n":
                                             {"Y": False, other_junction: True, other_rail: False}})
                nord, nbrk, pord, pbrk = pairing
                self.assertEqual((nbrk, pbrk), ((1, 2), (2,)) if self.STACK[cell["name"]] == "n" else ((2,), (1, 2)))

                def refold(devs, count, which=None):
                    return [(k, d, g, s, w, count) if which is None or i in which else (k, d, g, s, w, ng)
                            for i, (k, d, g, s, w, ng) in enumerate(devs)]

                # An odd fold chains differently, a mixed fold does not align, and a
                # device off the network is not this shape.
                mixed = 6 if stack[0][5] == 4 else 4
                self.assertIsNone(gl._series_parallel(refold(stack, 3), refold(other, 3), rail, other_rail))
                self.assertIsNone(gl._series_parallel(refold(stack, mixed, (0,)), other, rail, other_rail))
                self.assertIsNotNone(gl._series_parallel(refold(stack, mixed), refold(other, mixed), rail, other_rail))
                off = [(k, "other", g, s, w, ng) if i == 2 else (k, d, g, s, w, ng)
                       for i, (k, d, g, s, w, ng) in enumerate(stack)]
                self.assertIsNone(gl._series_parallel(off, other, rail, other_rail))
                self.assertIsNone(gl._series_parallel(stack, other[:2], rail, other_rail))
                self.assertIsNone(gl._folded_stack(off, pd if stack is nd else nd, proc))

    def test_the_fallback_runs_once_after_every_ordinary_pairing_refuses(self):
        for cell in S5L_SERIES_PARALLEL["cells"]:
            with self.subTest(cell=cell["name"]):
                assert_fallback_draws_last(self, cell, S5L_SERIES_PARALLEL)

    def test_gds_is_byte_identical_across_track_counts_and_independent_runs(self):
        for entry in S5L_SERIES_PARALLEL["cells"]:
            with self.subTest(cell=entry["name"]):
                assert_evidence_bytes(self, entry, S5L_SERIES_PARALLEL)

    def assert_routed(self, entry):
        """`entry` places as this shape and returns its shapes, read from the
        drawn geometry: every pin and each junction is its own conductor and
        every label sits on the routing grid; the pin is one conductor of two
        straps, one on the rail-facing row of each strip, one bar through the
        first column, one run on a single track and the islands of the
        shorter third device; each junction is one strap on the
        channel-facing row of its strip, clear of the rail drop under it;
        each input has one pad on the far side of the run."""
        cfg = self.cfg(entry)
        lay, proc = cfg["layout"], cfg["process"]
        R, pitch = lay["rules"], lay["gate_pitch_nm"]
        mw, ms = R["m1_width_nm"], R["m1_space_nm"]
        name = entry["name"]
        stack = self.STACK[name]
        S, W, _ = gl.layout_cell(entry, proc, lay)
        self.assertEqual(W, self.PITCHES[name] * pitch)
        R, pitch, n_y1, p_y0, gate_pad_y, low_pad_y, *_ = channel_levels(entry, S5L_SERIES_PARALLEL)
        boxes, roots = m1_components(S)
        assert_m1_spacing(self, boxes, roots, ms)
        labels = {*entry["inputs"], "Y", proc["vdd_net"], proc["vss_net"]}
        self.assertEqual({t for _, _, _, t in S.labels}, labels)
        self.assertEqual(off_grid_labels(S, pitch), [])
        named = {m1_label_root(S, t)[2] for t in labels}
        self.assertEqual(len(named), len(labels))
        junctions = [b for i, b in enumerate(boxes) if roots[i] not in named]
        self.assertEqual((len(set(roots)), len(junctions)), (len(labels) + 2, 2))
        n_j, = [b for b in junctions if b[3] <= n_y1]
        p_j, = [b for b in junctions if b[1] >= p_y0]
        self.assertEqual((n_j[1], n_j[3]), self.N_ROWS[1])
        self.assertEqual((p_j[1], p_j[3]), self.P_ROWS[0])
        # The rail drop under each junction strap is the one rail stub inside the
        # strap's span: it starts on the rail-facing row and clears the strap.
        n_drops = [b for b in m1_route(S, proc["vss_net"])[0] if n_j[0] < b[0] and b[2] < n_j[2] and b[2] - b[0] == mw]
        p_drops = [b for b in m1_route(S, proc["vdd_net"])[0] if p_j[0] < b[0] and b[2] < p_j[2] and b[2] - b[0] == mw]
        self.assertEqual(({b[3] for b in n_drops}, {b[1] for b in p_drops}), ({self.N_ROWS[0][1]}, {self.P_ROWS[1][0]}))
        self.assertGreaterEqual(n_j[1] - max(b[3] for b in n_drops), ms)
        self.assertGreaterEqual(min(b[1] for b in p_drops) - p_j[3], ms)
        y_boxes, y_cuts = m1_route(S, "Y")
        self.assertFalse(any(cont_on_poly(S, c) for c in y_cuts))
        runs = [b for b in y_boxes if n_y1 <= b[1] and b[3] <= p_y0 and b[2] - b[0] > b[3] - b[1]]
        self.assertEqual(len(runs), 1, y_boxes)
        run = runs[0]
        floor = n_y1 - R["activ_enc_cont_nm"] + ms
        self.assertEqual((run[1], run[3]), (floor, floor + mw) if stack == "n" else (gate_pad_y, gate_pad_y + mw))
        self.assertEqual([b for b in y_boxes if n_y1 <= b[1] and b[3] <= p_y0 and b not in runs
                          and b[2] - b[0] > b[3] - b[1]], [])
        # The run meets the two straps through the first column: one riser from each.
        column = sorted(b for b in y_boxes if (b[0], b[2] - b[0]) == (pitch - mw // 2, mw)
                        and b[1] < p_y0 and b[3] > n_y1)
        self.assertEqual([(b[1], b[3]) for b in column],
                         [(self.N_ROWS[0][0], run[3]), (run[1], self.P_ROWS[1][1])], y_boxes)
        straps = [b for b in y_boxes if (b[3] <= n_y1 or b[1] >= p_y0) and b[2] - b[0] > b[3] - b[1]]
        n_strap, = [b for b in straps if b[3] <= n_y1]
        p_strap, = [b for b in straps if b[1] >= p_y0]
        self.assertEqual((n_strap[1], n_strap[3]), self.N_ROWS[0])
        self.assertEqual((p_strap[1], p_strap[3]), self.P_ROWS[1])
        # The stack strip's strap spans the chain's first device; the other strip's spans its two parallel devices.
        for strap in (n_strap, p_strap):
            self.assertEqual(strap[0], pitch - mw // 2)
        stack_strap, other_strap = (n_strap, p_strap) if stack == "n" else (p_strap, n_strap)
        self.assertEqual((stack_strap[2], other_strap[2]), self.STRAP_ENDS[name])
        islands = [b for b in y_boxes if b not in (run, *column, n_strap, p_strap)]
        fingers = self.strips(entry)[0][0][5]
        self.assertEqual(len(islands), fingers // 2 + 1, y_boxes)
        self.assertEqual([(b[2] - b[0]) for b in islands], [mw] * len(islands))
        self.assertTrue(all(b[0] > other_strap[2] for b in islands), y_boxes)
        self.assertEqual((run[0], run[2]), (column[0][0], max(b[2] for b in islands)))
        for pin in entry["inputs"]:
            pad, = m1_route(S, pin)[1]
            self.assertTrue(cont_on_poly(S, pad), pin)
            pad_boxes = m1_route(S, pin)[0]
            y0, y1 = min(b[1] for b in pad_boxes), max(b[3] for b in pad_boxes)
            # The pad's label sits on the channel's grid point nearest its contact row.
            pad_y = low_pad_y if stack == "p" else gate_pad_y
            grid_y = pitch * ((n_y1 // pitch + 1) if stack == "p" else (gate_pad_y + R["cont_nm"] // 2) // pitch)
            self.assertEqual((y0, y1), (min(pad_y, grid_y - mw // 2), pad_y + R["cont_nm"]))
            if stack == "p":
                self.assertLessEqual(y1 + ms, run[1])
            else:
                self.assertGreaterEqual(y0 - ms, run[3])
        return S

    def test_each_cell_places_with_one_pin_run_and_strapped_junctions(self):
        for entry in S5L_SERIES_PARALLEL["cells"]:
            with self.subTest(cell=entry["name"]):
                self.assert_routed(entry)

    def test_a_cell_that_is_not_this_shape_keeps_its_refusal(self):
        """Neither the ordinary pairings nor the fallback place a network whose
        two strips do not share one even fold: the refusal is the track one."""
        cell = copy.deepcopy(cell_named("s5l_a21oi_1", S5L_SERIES_PARALLEL["cells"]))
        cfg = one_cell_cfg(cell, S5L_SERIES_PARALLEL)
        build = gl.gn.build

        def mixed(cell_, proc, floor):
            built = build(cell_, proc, floor)
            built.devices = [(k, d, g, s, w * 2, ng * 2) if i == 2 else (k, d, g, s, w, ng)
                             for i, (k, d, g, s, w, ng) in enumerate(built.devices)]
            return built

        with patch.object(gl.gn, "build", side_effect=mixed):
            assert_place_error(self, cfg, "need 3 channel tracks, config allows 1")

    def test_committed_reports_grade_the_committed_bytes(self):
        """Tool-free (CI has no klt): the reports beside the evidence GDS
        grade exactly the committed GDS and reference netlist, and that
        netlist is the generator's, from the same catalog entry. Every port
        pairs by name and each unlabelled junction pairs structurally with
        its reference net; no net is a layout-only pin."""
        proc, lay = S5L_SERIES_PARALLEL["process"], S5L_SERIES_PARALLEL["layout"]
        for entry in S5L_SERIES_PARALLEL["cells"]:
            with self.subTest(cell=entry["name"]):
                spice, drc, lvs = assert_committed_reports(self, entry["name"])
                self.assertEqual(len(drc["coverage"]["rules_checked"]), 21)
                self.assertEqual(lvs["counts"]["nets"], {"layout": 8, "reference": 8, "matched": 8})
                self.assertEqual(lvs["counts"]["devices"], {"layout": 6, "reference": 6, "matched": 6})
                self.assertEqual(lvs["counts"]["pins"], {"layout": 6, "reference": 6, "matched": 6})
                corr = lvs["net_correspondence"]
                ports = [*entry["inputs"], "Y", "VDD", "VSS"]
                self.assertEqual({(n["layout"], n["reference"]) for n in corr if n["layout"][0] != "\\"},
                                 {(p, p) for p in ports})
                self.assertEqual({n["reference"] for n in corr if n["layout"][0] == "\\"}, {"N1", "N2"})
                self.assertTrue(all(n["pin"] for n in corr if n["layout"][0] != "\\"))
                diff = lvs["pin_set_difference"]
                self.assertEqual((diff["layout_only_pins"], diff["reference_only_pins"]), ([], []))
                self.assertEqual(re.search(r"^\.subckt \S+ (.*)$", spice.decode(), re.MULTILINE).group(1).split(),
                                 ports)
                self.assertEqual(spice.decode(),
                                 gl.gn.render(entry, proc, "s5l_series_parallel.json", gl.gn.contact_floor_nm(lay)))


class SeriesParallelOutputInverter(unittest.TestCase):
    """Issue #384: the two-input series-parallel network with an output
    inverter -- the AOI21 network whose pin is taken un-inverted -- on the
    SG13CMOS5L 3360 nm row with one configured channel track, from the
    pinned catalog entries of `s5l_a21o.json` (its process and layout blocks
    are `t1_row3360.json`'s). The inverter comes first and a diffusion break
    parts it from the network, which straps as the single-stage shape does:
    its output on the rail-facing contact row of each strip, each junction on
    the channel-facing one. That output is the inverter's gate now, so its
    one run ends at the gate's pad; it keeps the channel side facing the
    strip that holds the islands of the shorter third device and the input
    pads take the other side. The cell pin is the inverter's drain, one node
    per strip joined by a bar through the channel in the first node column; a
    folded inverter straps its two output islands on the channel-facing row
    of each strip first, as the two-input shape's does."""

    PITCHES = {"s5l_a21o_1": 18, "s5l_a21o_2": 19}
    FINGERS = {"s5l_a21o_1": 1, "s5l_a21o_2": 2}  # the inverter's, on both strips
    PAD = {"s5l_a21o_1": 780, "s5l_a21o_2": 1050}  # x of the inverter's gate contact
    # The same network with its chain in the PMOS strip (an OAI21 whose pin is
    # taken un-inverted): no catalog cell, the shape's other orientation.
    O21A = [{"name": "x_o21a_1", "family": "o21a", "drive": 1, "inputs": ["A1", "A2", "B1"],
             "outputs": {"X": "((A1+A2)*B1)"}},
            {"name": "x_o21a_2", "family": "o21a", "drive": 2, "inputs": ["A1", "A2", "B1"],
             "outputs": {"X": "((A1+A2)*B1)"}}]
    N_ROWS = ((470, 630), (810, 970))  # NMOS contact rows of a 740 nm finger: rail-facing, channel-facing
    P_ROWS = ((2050, 2210), (2730, 2890))  # PMOS contact rows of a 1120 nm finger: channel-facing, rail-facing

    def cfg(self, cell, tracks=1):
        cfg = one_cell_cfg(cell, S5L_A21O)
        cfg["layout"]["channel_tracks"] = tracks
        return cfg

    def strips(self, cell):
        built = gl.gn.build(cell, S5L_A21O["process"], gl.gn.contact_floor_nm(S5L_A21O["layout"]))
        return [d for d in built.devices if d[0] == "n"], [d for d in built.devices if d[0] == "p"]

    def halves(self, cell):
        """(chain strip, parallel strip, chain rail, other rail): the strips
        in the orientation the network's chain gives them."""
        nd, pd = self.strips(cell)
        return (nd, pd, "VSS", "VDD") if cell["outputs"]["X"] == "((A1*A2)+B1)" else (pd, nd, "VDD", "VSS")

    def test_fixture_is_the_pinned_row_and_entries(self):
        self.assertEqual([c["name"] for c in S5L_A21O["cells"]], list(self.PITCHES))
        for key in ("layout", "process"):
            self.assertEqual(S5L_A21O[key], T1_FIXTURE[key])
        self.assertEqual([c["outputs"]["X"] for c in S5L_A21O["cells"]], ["((A1*A2)+B1)"] * 2)
        self.assertEqual([c["drive"] for c in S5L_A21O["cells"]], [1, 2])
        for cell in S5L_A21O["cells"]:
            # Under the sizing rule the drive-2 cell keeps the drive-1 network and doubles only the inverter.
            network, inverter = [], []
            for d in self.strips(cell)[0] + self.strips(cell)[1]:
                (inverter if d[2] == "X_i" else network).append(d)
            self.assertEqual({d[5] for d in network}, {2}, cell["name"])
            self.assertEqual({d[5] for d in inverter}, {self.FINGERS[cell["name"]]}, cell["name"])
            self.assertEqual({(d[0], d[4] // d[5]) for d in inverter}, {("n", 740), ("p", 1120)})

    def test_shape_is_read_from_the_terminals_in_electrical_order(self):
        for cell in S5L_A21O["cells"] + self.O21A:
            with self.subTest(cell=cell["name"]):
                stack, other, rail, other_rail = self.halves(cell)
                a, b = ("n1", "n2") if stack[0][0] == "n" else ("n2", "n1")
                plan = gl._series_parallel_output_inverter(stack, other, rail, other_rail)
                self.assertEqual(plan[1:], ("X_i", (a, b)))
                sord, sbrk, pord, pbrk = plan[0]
                self.assertEqual((sbrk, pbrk), ((1, 2, 3), (1, 3)))
                self.assertEqual([(stack[i][2], l, r) for i, l, r in sord],
                                 [("X_i", "X", rail), ("A1", "X_i", a), ("A2", a, rail), ("B1", "X_i", rail)])
                self.assertEqual([(other[i][2], l, r) for i, l, r in pord],
                                 [("X_i", "X", other_rail), ("A1", "X_i", b), ("A2", "X_i", b), ("B1", b, other_rail)])
                # build() may emit the devices in any order: the plan follows the gates.
                order = [2, 3, 0, 1]
                shuffled = ([stack[i] for i in order], [other[i] for i in order])
                again = gl._series_parallel_output_inverter(*shuffled, rail, other_rail)
                self.assertEqual([(shuffled[0][i][2], l, r) for i, l, r in again[0][0]],
                                 [(stack[i][2], l, r) for i, l, r in sord])
                self.assertEqual([(shuffled[1][i][2], l, r) for i, l, r in again[0][2]],
                                 [(other[i][2], l, r) for i, l, r in pord])
                self.assertEqual((again[0][1], again[0][3]), (sbrk, pbrk))
                pairing, edges, signal = gl._folded_stack(*self.strips(cell), S5L_A21O["process"])
                self.assertEqual(signal, "X_i")
                self.assertEqual((pairing[1], pairing[3]), ((sbrk, pbrk) if stack[0][0] == "n" else (pbrk, sbrk)))
                # A folded inverter adds its output to the channel-facing edge of both strips.
                out = {"X": True} if stack[3][5] > 1 else {}
                self.assertEqual(edges, {stack[0][0]: {"X_i": False, a: True, rail: False, **out},
                                         other[0][0]: {"X_i": False, b: True, other_rail: False, **out}})

                def edit(devs, which, **changes):
                    """`devs` with the devices `which` selects having their
                    terminal fields replaced by `changes`, by field name."""
                    return [d[:1] + tuple(changes.get(k, d[i + 1]) for i, k in enumerate(("d", "g", "s", "w", "ng")))
                            if which(i, d) else d for i, d in enumerate(devs)]

                def inverter(_, d):
                    return d[2] == "X_i"

                def network(_, d):
                    return d[2] != "X_i"

                # The inverter has one fold on both strips, ends on its rail, drives the
                # network from a net of its own and takes no net of it; the network keeps
                # the single-stage shape. Otherwise none of this is the shape.
                for label, s, p in (
                        ("one fold", edit(stack, inverter, ng=4, w=2960), other),
                        ("source", edit(stack, inverter, s="n1"), other),
                        ("output on a network net", edit(stack, inverter, d="n1"), edit(other, inverter, d="n2")),
                        ("gate drives another device", edit(stack, inverter, g="A1"), edit(other, inverter, g="A1")),
                        ("odd network fold", edit(stack, network, ng=3, w=2220), other),
                        ("a device short", stack[:3], other)):
                    with self.subTest(not_the_shape=label):
                        self.assertIsNone(gl._series_parallel_output_inverter(s, p, rail, other_rail))
                # Facing the strips the other way round is not the network either.
                self.assertIsNone(gl._series_parallel_output_inverter(other, stack, rail, other_rail))

    def test_the_fallback_runs_once_after_every_ordinary_pairing_refuses(self):
        for cell in S5L_A21O["cells"]:
            with self.subTest(cell=cell["name"]):
                assert_fallback_draws_last(self, cell, S5L_A21O)

    def test_gds_is_byte_identical_across_track_counts_and_independent_runs(self):
        for entry in S5L_A21O["cells"]:
            with self.subTest(cell=entry["name"]):
                assert_evidence_bytes(self, entry, S5L_A21O)

    def test_each_cell_places_with_one_stage_run_and_a_joined_output(self):
        for entry in S5L_A21O["cells"]:
            with self.subTest(cell=entry["name"]):
                self.assert_routed(entry)

    def assert_routed(self, entry):
        """`entry` places as this shape; read from the drawn geometry, every
        pin and each junction is its own conductor and each external label
        sits on the routing grid; the pin and the stage net that drives the
        inverter are separate conductors. The pin is one bar through the
        channel in the first node column, over two straps first when the
        inverter is folded. The stage net is one conductor of two straps on
        the rail-facing row of each strip, two risers through the network's
        first node column, one run on the floor track, the two islands of the
        shorter third device and the inverter's gate pad with its riser. Each
        junction is one strap on the channel-facing row of its strip; each
        input has one pad above the run."""
        cfg = self.cfg(entry)
        lay, proc = cfg["layout"], cfg["process"]
        H = lay["row_height_nm"]
        R, pitch, n_y1, p_y0, gate_pad_y, low_pad_y, floor, brk_w = channel_levels(entry, S5L_A21O)
        mw, ms, cont = R["m1_width_nm"], R["m1_space_nm"], R["cont_nm"]
        name = entry["name"]
        fingers = self.FINGERS[name]
        S, W, _ = gl.layout_cell(entry, proc, lay)
        self.assertEqual(W, self.PITCHES[name] * pitch)
        boxes, roots = m1_components(S)
        assert_m1_spacing(self, boxes, roots, ms)
        labels = {*entry["inputs"], "X_i", "X", proc["vss_net"], proc["vdd_net"]}
        self.assertEqual({t for _, _, _, t in S.labels}, labels)
        # External pins sit on the routing grid; only the internal stage net
        # may sit off it, on the inverter's gate pad.
        self.assertEqual([item[0] for item in off_grid_labels(S, pitch)], ["X_i"])
        named = {m1_label_root(S, t)[2] for t in labels}
        self.assertEqual(len(named), len(labels))
        # The pin and the stage net are separate conductors.
        self.assertNotEqual(m1_label_root(S, "X")[2], m1_label_root(S, "X_i")[2])
        junctions = [b for i, b in enumerate(boxes) if roots[i] not in named]
        self.assertEqual(len(junctions), 2)
        n_j, = [b for b in junctions if b[3] <= n_y1]
        p_j, = [b for b in junctions if b[1] >= p_y0]
        self.assertEqual((n_j[1], n_j[3]), self.N_ROWS[1])
        self.assertEqual((p_j[1], p_j[3]), self.P_ROWS[0])
        network = pitch * (fingers + 1) + brk_w  # the network's first node column: one break past the inverter
        self.assertEqual((n_j[0], p_j[0]), (network + pitch - mw // 2,) * 2)
        self.assertEqual(p_j[2], W - pitch + mw // 2)
        # The rail drop under each junction strap is the one rail stub inside the
        # strap's span: it starts on the rail-facing row and clears the strap.
        n_drops = [b for b in m1_route(S, proc["vss_net"])[0] if n_j[0] < b[0] and b[2] < n_j[2] and b[2] - b[0] == mw]
        p_drops = [b for b in m1_route(S, proc["vdd_net"])[0] if p_j[0] < b[0] and b[2] < p_j[2] and b[2] - b[0] == mw]
        self.assertEqual((len(n_drops), len(p_drops)), (1, 1))
        self.assertEqual(({b[3] for b in n_drops}, {b[1] for b in p_drops}), ({self.N_ROWS[0][1]}, {self.P_ROWS[1][0]}))
        self.assertGreaterEqual(n_j[1] - max(b[3] for b in n_drops), ms)
        self.assertGreaterEqual(min(b[1] for b in p_drops) - p_j[3], ms)

        # The pin: the inverter's drain, one node per strap, joined by one bar
        # through the channel in the first node column. Folded, the inverter
        # alternates its output with its rail, so its two islands per strip take
        # the channel-facing row under one strap first.
        x_boxes, x_cuts = m1_route(S, "X")
        self.assertFalse(any(cont_on_poly(S, c) for c in x_cuts))
        straps = [b for b in x_boxes if b[3] - b[1] == cont]
        bar, = [b for b in x_boxes if b[3] - b[1] > cont]
        self.assertEqual((bar[0], bar[2]), (pitch - mw // 2, pitch + mw // 2))
        self.assertLess(bar[1], n_y1)
        self.assertGreater(bar[3], p_y0)
        self.assertEqual(len(straps), 2 if fingers > 1 else 0)
        if fingers > 1:
            for rows in (self.N_ROWS[1], self.P_ROWS[0]):  # the channel-facing row of each strip
                strap = next(b for b in straps if (b[1], b[3]) == rows)
                self.assertEqual((strap[0], strap[2]), (pitch - mw // 2, (fingers + 1) * pitch + mw // 2))
            self.assertEqual((bar[1], bar[3]), (self.N_ROWS[1][0], self.P_ROWS[0][1]))
            self.assertEqual(len(x_cuts), 2 * (fingers // 2 + 1))
        else:
            self.assertEqual((bar[1], bar[3]), (self.N_ROWS[0][0], self.P_ROWS[1][1]))
        self.assertEqual([(x, y) for _, x, y, t in S.labels if t == "X"],
                         [(pitch, 2 * pitch if fingers == 1 else 3 * pitch)])
        # The inverter's rail node beside the pin's node keeps the rail-facing row
        # and drops to its rail: exactly one Metal1 space under the pin's strap
        # when the inverter is folded, the tight clearance of this construction.
        vss = m1_label_root(S, proc["vss_net"])[2]
        drop, = [b for i, b in enumerate(boxes) if roots[i] == vss
                 and b[2] - b[0] == mw and b[0] == 2 * pitch - mw // 2]
        self.assertEqual((drop[1], drop[3]), (-R["rail_width_nm"] // 2, self.N_ROWS[0][1]))
        if fingers > 1:
            self.assertEqual(self.N_ROWS[1][0] - drop[3], ms)

        # The stage net: the inverter's gate, the network's output and its
        # islands are one conductor.
        xi_boxes, xi_cuts = m1_route(S, "X_i")
        assert_driven_route(self, S, "X_i", H)
        pad, = [c for c in xi_cuts if cont_on_poly(S, c)]
        px0, py0, px1, py1 = pad[1:]
        self.assertEqual((py0, py1), (gate_pad_y, gate_pad_y + cont))
        self.assertEqual((px0 + px1) // 2, self.PAD[name])
        self.assertGreaterEqual(px0, bar[2] + ms)
        # Beside the inverter's only finger when it is single, on its second
        # finger when it is folded.
        stripe = pitch + pitch // 2
        self.assertEqual(self.PAD[name], stripe + pitch if fingers > 1 else stripe + cont // 2 + R["poly_enc_cont_nm"])
        self.assertEqual(sorted((b[1], b[3]) for b in xi_boxes if (b[0], b[2]) == (px0, px1)),
                         [(floor, py1), (py0, py1)])  # the pad and its riser to the run
        runs = [b for b in xi_boxes if n_y1 <= b[1] and b[3] <= p_y0 and b[2] - b[0] > b[3] - b[1]]
        self.assertEqual({(b[1], b[3]) for b in runs}, {(floor, floor + mw)})  # one track, on the channel floor
        straps = [b for b in xi_boxes if (b[3] <= n_y1 or b[1] >= p_y0) and b[2] - b[0] > b[3] - b[1]]
        n_strap, = [b for b in straps if b[3] <= n_y1]
        p_strap, = [b for b in straps if b[1] >= p_y0]
        # Both straps start in the network's first node column on the rail-facing
        # row: over the chain's first device, and over the two parallel devices.
        self.assertEqual(((n_strap[0], n_strap[1], n_strap[3]), (p_strap[0], p_strap[1], p_strap[3])),
                         ((network - mw // 2, *self.N_ROWS[0]), (network - mw // 2, *self.P_ROWS[1])))
        self.assertEqual((n_strap[2], p_strap[2]),
                         (network + 2 * pitch + mw // 2, network + 4 * pitch + brk_w + mw // 2))
        # The run meets the two straps through that column: one riser from each.
        self.assertEqual(sorted((b[1], b[3]) for b in xi_boxes
                                if (b[0], b[2] - b[0]) == (network - mw // 2, mw) and b[1] < p_y0 and b[3] > n_y1),
                         [(self.N_ROWS[0][0], floor + mw), (floor, self.P_ROWS[1][1])])
        pads = {(px0, floor, px1, py1), (px0, py0, px1, py1)}
        islands = [b for b in xi_boxes if b not in runs and b not in straps
                   and b not in pads and b[0] != network - mw // 2]
        # The chain strip's third device is the narrow one: its two output nodes
        # are islands.
        self.assertEqual(len(islands), 2, xi_boxes)
        self.assertEqual({b[2] - b[0] for b in islands}, {mw})
        self.assertTrue(all(b[0] > max(n_strap[2], p_strap[2]) and b[3] == floor + mw and b[1] < n_y1
                            for b in islands), islands)
        self.assertEqual((min(b[0] for b in runs), max(b[2] for b in runs)), (px0, max(b[2] for b in islands)))
        # Each input has one pad above the run, labelled on the grid point of a
        # node column of its device.
        grid_y = pitch * ((gate_pad_y + cont // 2) // pitch)
        for pin, k in zip(entry["inputs"], (1, 5, 10)):
            pad_boxes, cuts = m1_route(S, pin)
            cut, = cuts
            self.assertTrue(cont_on_poly(S, cut), pin)
            self.assertEqual(cut[2], gate_pad_y)
            self.assertEqual((min(b[1] for b in pad_boxes), max(b[3] for b in pad_boxes)),
                             (grid_y - mw // 2, gate_pad_y + cont))
            self.assertGreaterEqual(min(b[1] for b in pad_boxes) - ms, floor + mw)
            self.assertIn((pin, network + k * pitch, grid_y), [(t, x, y) for _, x, y, t in S.labels])
        return S

    def test_the_mirrored_network_takes_the_other_channel_side(self):
        """The shape's other orientation: the chain in the PMOS strip, so the
        islands are up there. The run takes the pad height and the input pads
        the channel floor; everything else mirrors the pinned cells."""
        lay, proc = S5L_A21O["layout"], S5L_A21O["process"]
        R, H = lay["rules"], lay["row_height_nm"]
        mw, cont = R["m1_width_nm"], R["cont_nm"]
        for cell, pitches in zip(self.O21A, self.PITCHES.values()):
            with self.subTest(cell=cell["name"]):
                gds = cell["name"] + ".gds"
                cfg = self.cfg(cell)
                S, W, _ = gl.layout_cell(cell, proc, lay)
                self.assertEqual(W, pitches * lay["gate_pitch_nm"])
                boxes, roots = m1_components(S)
                assert_m1_spacing(self, boxes, roots, R["m1_space_nm"])
                self.assertEqual(len(set(roots)), 9)  # A1, A2, B1, X_i, X, VSS, VDD and the two junctions
                self.assertEqual({t for _, _, _, t in S.labels}, {"A1", "A2", "B1", "X_i", "X", "VSS", "VDD"})
                self.assertEqual([item[0] for item in off_grid_labels(S, lay["gate_pitch_nm"])], ["X_i"])
                assert_driven_route(self, S, "X_i", H)
                _, pitch, n_y1, p_y0, gate_pad_y, low_pad_y, *_ = channel_levels(cell, S5L_A21O)
                runs = [b for b in m1_route(S, "X_i")[0] if n_y1 <= b[1] and b[3] <= p_y0 and b[2] - b[0] > b[3] - b[1]]
                self.assertEqual({(b[1], b[3]) for b in runs}, {(gate_pad_y, gate_pad_y + mw)})
                for pin in cell["inputs"]:
                    cut, = m1_route(S, pin)[1]
                    self.assertEqual(cut[2], low_pad_y)
                self.assertEqual(len([b for b in m1_route(S, "X")[0] if b[3] - b[1] > cont]), 1)  # one bar through the channel
                first = gl.generate(cfg)[gds]
                self.assertEqual(gl.generate(self.cfg(cell, 5))[gds], first)

    def test_other_folds_of_the_output_inverter_place(self):
        """The construction, not the pinned fold: an output inverter of 3 or 4
        fingers on both strips, each finger keeping its drawn width, places
        too, one gate pitch wider per finger."""
        lay = S5L_A21O["layout"]
        cont = lay["rules"]["cont_nm"]
        build = gl.gn.build

        def refolder(fingers):
            def refold(cell, proc, floor):
                built = build(cell, proc, floor)
                built.devices = [(k, d, g, s, w * fingers // ng, fingers) if d in cell["outputs"]
                                 else (k, d, g, s, w, ng) for k, d, g, s, w, ng in built.devices]
                return built
            return refold

        for cell in S5L_A21O["cells"]:
            for fingers in (3, 4):
                with self.subTest(cell=cell["name"], fingers=fingers):
                    gds = cell["name"] + ".gds"
                    cfg = self.cfg(cell)
                    with patch.object(gl.gn, "build", side_effect=refolder(fingers)):
                        first = gl.generate(cfg)[gds]
                        self.assertEqual(gl.generate(cfg)[gds], first)
                        S, W, H = gl.layout_cell(cell, cfg["process"], cfg["layout"])
                    self.assertEqual(W, (self.PITCHES[cell["name"]] + fingers - self.FINGERS[cell["name"]])
                                     * lay["gate_pitch_nm"])
                    boxes, roots = m1_components(S)
                    assert_m1_spacing(self, boxes, roots, lay["rules"]["m1_space_nm"])
                    self.assertEqual(len(set(roots)), 9)
                    self.assertEqual({t for _, _, _, t in S.labels}, {"A1", "A2", "B1", "X_i", "X", "VSS", "VDD"})
                    x_boxes, x_cuts = m1_route(S, "X")
                    self.assertEqual(len([b for b in x_boxes if b[3] - b[1] > cont]), 1)  # one bar through the channel
                    self.assertEqual(len(x_cuts), 2 * (fingers // 2 + 1))  # the islands, one contact each
                    self.assertFalse(any(cont_on_poly(S, c) for c in x_cuts))
                    assert_driven_route(self, S, "X_i", H)

    def test_a_cell_that_is_not_this_shape_keeps_its_refusal(self):
        """Neither the ordinary pairings nor the fallback place a network whose
        two strips do not share one even fold: the refusal is the track one."""
        cell = copy.deepcopy(cell_named("s5l_a21o_1", S5L_A21O["cells"]))
        cfg = self.cfg(cell)
        build = gl.gn.build

        def mixed(cell_, proc, floor):
            built = build(cell_, proc, floor)
            built.devices = [(k, d, g, s, w * 2, ng * 2) if i == 2 else (k, d, g, s, w, ng)
                             for i, (k, d, g, s, w, ng) in enumerate(built.devices)]
            return built

        with patch.object(gl.gn, "build", side_effect=mixed):
            assert_place_error(self, cfg, "need 3 channel tracks, config allows 1")

    def test_committed_reports_grade_the_committed_bytes(self):
        """Tool-free (CI has no klt): the reports beside the evidence GDS
        grade exactly the committed GDS and reference netlist, and that
        netlist is the generator's, from the same catalog entry. Every port
        pairs by name and the stage net with the reference's internal one --
        the extractor reports the inverter's gate pad as a pin -- and each
        unlabelled junction pairs structurally with its reference net."""
        proc, lay = S5L_A21O["process"], S5L_A21O["layout"]
        for entry in S5L_A21O["cells"]:
            with self.subTest(cell=entry["name"]):
                spice, drc, lvs = assert_committed_reports(self, entry["name"])
                self.assertEqual(len(drc["coverage"]["rules_checked"]), 21)
                self.assertEqual(lvs["counts"]["nets"], {"layout": 9, "reference": 9, "matched": 9})
                self.assertEqual(lvs["counts"]["devices"], {"layout": 8, "reference": 8, "matched": 8})
                self.assertEqual(lvs["counts"]["pins"], {"layout": 7, "reference": 6, "matched": 7})
                corr = lvs["net_correspondence"]
                ports = [*entry["inputs"], "X", "VDD", "VSS"]
                self.assertEqual({(n["layout"], n["reference"]) for n in corr if n["layout"][0] != "\\"},
                                  {(p, p) for p in ports} | {("X_i", "X_I")})
                self.assertEqual({n["reference"] for n in corr if n["layout"][0] == "\\"}, {"N1", "N2"})
                self.assertTrue(all(n["pin"] for n in corr if n["layout"][0] != "\\"))
                diff = lvs["pin_set_difference"]
                self.assertEqual((diff["layout_only_pins"], diff["reference_only_pins"]), (["X_i"], []))
                self.assertEqual(re.search(r"^\.subckt \S+ (.*)$", spice.decode(), re.MULTILINE).group(1).split(),
                                 ports)
                self.assertEqual(spice.decode(),
                                 gl.gn.render(entry, proc, "s5l_a21o.json", gl.gn.contact_floor_nm(lay)))


class TwoSeriesChains(unittest.TestCase):
    """Issue #384: two series chains of folded devices from the cell pin to
    its rail in one strip -- AOI22 alone, AOI221 beside a direct device of
    one finger -- on the SG13CMOS5L 3360 nm row with one configured channel
    track, from the pinned catalog entries of `s5l_a22oi.json` (its process
    and layout blocks are `t1_row3360.json`'s). Each strip straps the pin on
    its rail-facing contact row and each chain-strip junction on the
    channel-facing one, as the single-stage series-parallel network does. In
    the chain strip the pin takes one strap per chain: the rail drop of the
    next chain's rail-side device parts it, and every strap is a terminal of
    the pin's one channel run, whose riser leaves at the strap's first end
    that no junction's strap crosses. AOI221's complement is three stages of
    one odd fold, its rail-side stage beside the direct device: the pin and
    the junction next to the rail take that strip's channel-facing row, the
    rail and the pin's junction its rail-facing one."""

    PITCHES = {"s5l_a22oi_1": 19, "s5l_a221oi_1": 23}
    # finger counts of (the other strip's devices, the chain strip's devices, the direct device)
    FOLDS = {"s5l_a22oi_1": (2, 2, 0), "s5l_a221oi_1": (3, 2, 1)}
    # Drawn at the pinned pitch (420 nm) and break width (1260 nm): the pin's
    # straps on the chain strip and on the other strip, each junction strap as
    # (net, strip, x0, x1, channel-facing?), the x0 of the rail drop under each
    # chain-strip junction strap, the pin's risers between its straps and the
    # run, the run's span and the pin's label.
    DRAWN = {
        "s5l_a22oi_1": {"chain": [(340, 1340), (4540, 5540)], "other": (340, 3440), "other_channel_facing": False,
                        "junctions": [("n1", "n", 760, 3440, True), ("n2", "n", 4960, 7640, True),
                                      ("n3", "p", 760, 7640, True)],
                        "drops": [2860, 7060],
                        "risers": [(340, 470, 500, 1360), (340, 1200, 500, 2890), (4540, 470, 4700, 1360)],
                        "run": (340, 4700), "label": (420, 840)},
        "s5l_a221oi_1": {"chain": [(1600, 3020), (7900, 9320)], "other": (5800, 8900),
                         "other_channel_facing": True,
                         "junctions": [("n2", "n", 2020, 4700, True), ("n1", "n", 5800, 8480, True),
                                       ("n3", "p", 2020, 9320, False), ("n4", "p", 760, 5120, True)],
                         "drops": [4120, 6640],
                         "risers": [(1600, 470, 1760, 1360), (9160, 470, 9320, 1360), (5800, 1200, 5960, 2210)],
                         "run": (1600, 9320), "label": (1680, 840)}}
    # The same networks with their chains in the PMOS strip (OAI22, OAI221):
    # no catalog cell; the shapes' other orientation, with the junctions the
    # sizing rule numbers there: (first chain's, second chain's, the other
    # strip's pin-side one, its rail-side one).
    MIRRORS = [{"name": "x_o22ai_1", "family": "o22ai", "drive": 1, "inputs": ["A1", "A2", "B1", "B2"],
                "outputs": {"Y": "!((A1+A2)*(B1+B2))"}, "junctions": ("n2", "n3", "n1")},
               {"name": "x_o221ai_1", "family": "o221ai", "drive": 1, "inputs": ["A1", "A2", "B1", "B2", "C1"],
                "outputs": {"Y": "!((A1+A2)*(B1+B2)*C1)"}, "junctions": ("n3", "n4", "n1", "n2")}]
    # Fold variants of the pinned cells checked beside the pinned folds, each
    # finger keeping its drawn width: (other strip, chain strip, direct device).
    OTHER_FOLDS = {"s5l_a22oi_1": [(4, 4, 0), (6, 6, 0)],
                   "s5l_a221oi_1": [(1, 2, 1), (3, 4, 1), (5, 2, 1), (5, 4, 1), (7, 2, 1), (3, 6, 1)]}
    N_ROWS = ((470, 630), (810, 970))  # NMOS contact rows of a 740 nm finger: rail-facing, channel-facing
    P_ROWS = ((2050, 2210), (2730, 2890))  # PMOS contact rows of a 1120 nm finger: channel-facing, rail-facing

    def cfg(self, cell, tracks=1):
        cfg = one_cell_cfg(cell, S5L_A22OI)
        cfg["layout"]["channel_tracks"] = tracks
        return cfg

    def strips(self, cell):
        built = gl.gn.build(cell, S5L_A22OI["process"], gl.gn.contact_floor_nm(S5L_A22OI["layout"]))
        return [d for d in built.devices if d[0] == "n"], [d for d in built.devices if d[0] == "p"]

    def row(self, strip, channel_facing):
        """The contact row of `strip` on the edge `channel_facing` selects."""
        return (self.N_ROWS if strip == "n" else self.P_ROWS)[channel_facing if strip == "n" else not channel_facing]

    def refold(self, cell, folds):
        """A patch of build() that gives the chain strip's devices, the other
        strip's devices and the direct device the finger counts of `folds`.
        The chain strip is the NMOS of the AOI families and the PMOS of the
        OAI ones."""
        other, chain, direct = folds
        kind = "n" if cell["family"].startswith("a") else "p"
        build = gl.gn.build

        def refolded(cell_, proc, floor):
            built = build(cell_, proc, floor)
            rails = (proc["vss_net"], proc["vdd_net"])
            built.devices = [(k, d, g, s, w // ng * count, count)
                             for k, d, g, s, w, ng in built.devices
                             for count in [direct if d in cell_["outputs"] and s in rails
                                           else chain if k == kind else other]]
            return built
        return patch.object(gl.gn, "build", side_effect=refolded)

    def halves(self, cell):
        """(chain strip, other strip, chain rail, other rail, the shape's
        recognizer): the strips in the orientation the family gives them."""
        nd, pd = self.strips(cell)
        if cell["family"].startswith("a"):
            return nd, pd, "VSS", "VDD", gl._two_series_chains_direct if len(nd) == 5 else gl._two_series_chains
        return pd, nd, "VDD", "VSS", gl._two_series_chains_direct if len(pd) == 5 else gl._two_series_chains

    def junctions(self, cell):
        """(first chain's junction, second chain's, the other strip's pin-side
        junction, its rail-side junction or None), as the sizing rule numbers
        them for `cell`."""
        named = {"s5l_a22oi_1": ("n1", "n2", "n3"), "s5l_a221oi_1": ("n1", "n2", "n3", "n4")}
        named.update({m["name"]: m["junctions"] for m in self.MIRRORS})
        return named[cell["name"]] + (None,) * (4 - len(named[cell["name"]]))

    def test_fixture_is_the_pinned_row_and_entries(self):
        self.assertEqual([c["name"] for c in S5L_A22OI["cells"]], list(self.PITCHES))
        for key in ("layout", "process"):
            self.assertEqual(S5L_A22OI[key], T1_FIXTURE[key])
        self.assertEqual([[*c["inputs"]] for c in S5L_A22OI["cells"]], [["A1", "A2", "B1", "B2"], ["A1", "A2", "B1", "B2", "C1"]])
        self.assertEqual([c["outputs"]["Y"] for c in S5L_A22OI["cells"]],
                         ["!((A1*A2)+(B1*B2))", "!((A1*A2)+(B1*B2)+C1)"])
        self.assertEqual([c["drive"] for c in S5L_A22OI["cells"]], [1, 1])
        for cell in S5L_A22OI["cells"]:
            nd, pd = self.strips(cell)
            other, chain, direct = self.FOLDS[cell["name"]]
            self.assertEqual({(d[5], d[4] // d[5]) for d in pd}, {(other, 1120)}, cell["name"])
            direct_devices = [d for d in nd if (d[1], d[3]) == ("Y", "VSS")]
            self.assertEqual({(d[5], d[4] // d[5]) for d in nd if d not in direct_devices}, {(chain, 740)}, cell["name"])
            self.assertEqual({(d[5], d[4] // d[5]) for d in direct_devices}, {(direct, 740)} if direct else set(), cell["name"])

    def test_shape_is_read_from_the_terminals_in_electrical_order(self):
        proc = S5L_A22OI["process"]

        def edit(devs, which, **changes):
            """`devs` with the devices `which` selects having their
            terminal fields replaced by `changes`, by field name."""
            return [d[:1] + tuple(changes.get(k, d[i + 1]) for i, k in enumerate(("d", "g", "s", "w", "ng")))
                    if which(i, d) else d for i, d in enumerate(devs)]

        def every(_, d):
            return True

        for cell in S5L_A22OI["cells"] + self.MIRRORS:
            with self.subTest(cell=cell["name"]):
                stack, parallel, rail, other_rail, recognize = self.halves(cell)
                direct_shape = len(stack) == 5
                sord, sbrk, pord, pbrk, junctions = recognize(stack, parallel, rail, other_rail)
                first, second, near, far = self.junctions(cell)
                if direct_shape:
                    self.assertEqual(junctions, (first, second, near, far))
                    self.assertEqual((sbrk, pbrk), ((2, 4), (2, 4)))
                    self.assertEqual([(stack[i][2], l, r) for i, l, r in sord],
                                     [("C1", rail, "Y"), ("B1", "Y", second), ("B2", rail, second),
                                      ("A2", rail, first), ("A1", "Y", first)])
                    self.assertEqual([(parallel[i][2], l, r) for i, l, r in pord],
                                     [("C1", other_rail, far), ("B1", far, near), ("B2", far, near),
                                      ("A2", near, "Y"), ("A1", "Y", near)])
                    other_edges = {"Y": True, near: False, far: True, other_rail: False}
                else:
                    self.assertEqual(junctions, (first, second, near))
                    self.assertEqual((sbrk, pbrk), ((1, 2, 3), (2,)))
                    self.assertEqual([(stack[i][2], l, r) for i, l, r in sord],
                                     [("A1", "Y", first), ("A2", first, rail), ("B1", "Y", second), ("B2", second, rail)])
                    self.assertEqual([(parallel[i][2], l, r) for i, l, r in pord],
                                     [("A1", "Y", near), ("A2", "Y", near),
                                      ("B1", near, other_rail), ("B2", near, other_rail)])
                    other_edges = {"Y": False, near: True, other_rail: False}
                # build() may emit the devices in any order: the plan follows the gates.
                order = [len(stack) - 1] + list(range(len(stack) - 1))
                shuffled = ([stack[i] for i in order], [parallel[i] for i in order])
                again = recognize(*shuffled, rail, other_rail)
                self.assertEqual([(shuffled[0][i][2], l, r) for i, l, r in again[0]],
                                 [(stack[i][2], l, r) for i, l, r in sord])
                self.assertEqual([(shuffled[1][i][2], l, r) for i, l, r in again[2]],
                                 [(parallel[i][2], l, r) for i, l, r in pord])
                self.assertEqual((again[1], again[3], again[4]), (sbrk, pbrk, junctions))
                pairing, edges, signal = gl._folded_stack(*self.strips(cell), proc)
                self.assertEqual(signal, "Y")
                self.assertEqual((pairing[1], pairing[3]), (sbrk, pbrk) if stack[0][0] == "n" else (pbrk, sbrk))
                self.assertEqual(edges, {stack[0][0]: {"Y": False, first: True, second: True, rail: False},
                                         parallel[0][0]: other_edges})
                # An odd or a mixed fold, a device off the network and a device
                # short are not the shape; nor are the strips the other way round.
                self.assertIsNone(recognize(edit(stack, every, ng=3), edit(parallel, every, ng=3), rail, other_rail))
                self.assertIsNone(recognize(edit(stack, lambda i, d: i == 0, ng=4), parallel, rail, other_rail))
                self.assertIsNone(recognize(edit(stack, lambda i, d: i == 0, d="other"), parallel, rail, other_rail))
                self.assertIsNone(recognize(stack[:-1], parallel[:-1], rail, other_rail))
                self.assertIsNone(recognize(parallel, stack, rail, other_rail))
                if direct_shape:
                    # The direct device has one finger, the chain devices one even
                    # fold and the complement one odd fold.
                    self.assertIsNone(recognize(edit(stack, lambda i, d: d[5] == 1, ng=3), parallel, rail, other_rail))
                    self.assertIsNone(recognize(edit(stack, lambda i, d: d[5] != 1, ng=1), parallel, rail, other_rail))
                    self.assertIsNone(recognize(stack, edit(parallel, every, ng=2), rail, other_rail))
                    self.assertIsNone(recognize(stack, edit(parallel, lambda i, d: i == 0, ng=5), rail, other_rail))

    def test_the_fallback_runs_once_after_every_ordinary_pairing_refuses(self):
        for cell in S5L_A22OI["cells"]:
            with self.subTest(cell=cell["name"]):
                assert_fallback_draws_last(self, cell, S5L_A22OI)

    def test_gds_is_byte_identical_across_track_counts_and_independent_runs(self):
        for entry in S5L_A22OI["cells"]:
            with self.subTest(cell=entry["name"]):
                assert_evidence_bytes(self, entry, S5L_A22OI)

    def test_each_cell_places_with_one_pin_run_and_strapped_junctions(self):
        for entry in S5L_A22OI["cells"]:
            with self.subTest(cell=entry["name"]):
                self.assert_routed(entry)

    def assert_routed(self, entry):
        """`entry` places as this shape; read from the drawn geometry, every
        pin and each junction is its own conductor, each label sits on the
        routing grid and no two conductors are closer than one Metal1 space.
        The pin is one conductor of one strap per chain on the chain strip's
        rail-facing row, one strap on the other strip, one riser from each
        strap and one run on the floor track; a chain strip's riser leaves at
        the strap's end that the junction beside it does not cover. Each
        junction is one strap on its row, and the rail drop under each
        chain-strip junction's strap clears it by one Metal1 space. Each input
        has one pad above the run, labelled on the grid."""
        cfg = self.cfg(entry)
        lay, proc = cfg["layout"], cfg["process"]
        R, pitch, n_y1, p_y0, gate_pad_y, _, floor, *_ = channel_levels(entry, S5L_A22OI)
        mw, ms, cont = R["m1_width_nm"], R["m1_space_nm"], R["cont_nm"]
        name = entry["name"]
        drawn = self.DRAWN[name]
        S, W, _ = gl.layout_cell(entry, proc, lay)
        self.assertEqual(W, self.PITCHES[name] * pitch)
        chain_kind = "n"  # both catalog cells carry their chains in the NMOS strip
        boxes, roots = m1_components(S)
        assert_m1_spacing(self, boxes, roots, ms)
        labels = {*entry["inputs"], "Y", proc["vss_net"], proc["vdd_net"]}
        self.assertEqual({t for _, _, _, t in S.labels}, labels)
        self.assertEqual(off_grid_labels(S, pitch), [])
        named = {m1_label_root(S, t)[2] for t in labels}
        self.assertEqual(len(named), len(labels))
        # Each junction is one conductor: one strap on its strip's row.
        junctions = [b for i, b in enumerate(boxes) if roots[i] not in named]
        self.assertEqual(sorted((b[0], b[2]) for b in junctions), sorted((j[2], j[3]) for j in drawn["junctions"]))
        for net, strip, x0, x1, channel_facing in drawn["junctions"]:
            strap, = [b for b in junctions if (b[0], b[2]) == (x0, x1)]
            self.assertEqual((strap[1], strap[3]), self.row(strip, channel_facing), net)
        self.assertEqual(len({roots[i] for i, b in enumerate(boxes) if b in junctions}), len(junctions))
        # The rail drop under each chain-strip junction strap is the one rail
        # stub inside the strap's span: from the rail to the rail-facing row's
        # top, exactly one Metal1 space under the strap.
        rail_boxes = m1_route(S, proc["vss_net"])[0]
        chain_junctions = [j for j in drawn["junctions"] if j[1] == "n"]
        for junction, drop_x in zip(chain_junctions, drawn["drops"]):
            drop, = [b for b in rail_boxes if junction[2] < b[0] and b[2] < junction[3] and b[2] - b[0] == mw]
            self.assertEqual((drop[0], drop[1], drop[3]), (drop_x, -R["rail_width_nm"] // 2, self.N_ROWS[0][1]))
            self.assertEqual(self.N_ROWS[1][0] - drop[3], ms)
        # The pin: one conductor, driving no gate. Its straps sit on the chain
        # strip's rail-facing row and on the other strip's row for the pin;
        # one riser leaves each strap for the run on the floor track.
        y_boxes, y_cuts = m1_route(S, "Y")
        self.assertFalse(any(cont_on_poly(S, c) for c in y_cuts))
        runs = [b for b in y_boxes if n_y1 <= b[1] and b[3] <= p_y0 and b[2] - b[0] > b[3] - b[1]]
        run, = runs
        self.assertEqual(run, (drawn["run"][0], floor, drawn["run"][1], floor + mw))
        chain_row, other_row = self.row(chain_kind, False), self.row("p", drawn["other_channel_facing"])
        straps = [(x0, chain_row[0], x1, chain_row[1]) for x0, x1 in drawn["chain"]]
        straps.append((drawn["other"][0], other_row[0], drawn["other"][1], other_row[1]))
        self.assertEqual(sorted((b[0], b[1], b[2], b[3]) for b in y_boxes if b[3] <= n_y1 or b[1] >= p_y0),
                         sorted(straps))
        self.assertEqual(sorted(b for b in y_boxes if b is not run and (b[3] > n_y1 and b[1] < p_y0)),
                         sorted(drawn["risers"]), y_boxes)
        self.assertEqual([l for l in S.labels if l[3] == "Y"], [("metal1_label", *drawn["label"], "Y")])
        # Each input has one pad above the run: its contact on poly at pad height,
        # its Metal1 clear of the run, its label on the grid point of the node
        # column the pad's bar comes down on.
        grid_y = pitch * ((gate_pad_y + cont // 2) // pitch)
        for pin in entry["inputs"]:
            pad_boxes, cuts = m1_route(S, pin)
            cut, = cuts
            self.assertTrue(cont_on_poly(S, cut), pin)
            self.assertEqual(cut[2], gate_pad_y)
            self.assertEqual((min(b[1] for b in pad_boxes), max(b[3] for b in pad_boxes)), (grid_y - mw // 2, gate_pad_y + cont))
            self.assertGreaterEqual(min(b[1] for b in pad_boxes) - ms, floor + mw)
            bar, = [b for b in pad_boxes if b[2] - b[0] == mw]
            self.assertEqual([(t, x, y) for _, x, y, t in S.labels if t == pin], [(pin, bar[0] + mw // 2, grid_y)])
        return S

    def test_the_chains_in_the_pmos_strip_take_the_other_channel_side(self):
        """The shapes' other orientation: the chains in the PMOS strip, so the
        pin's parted straps are up there. The run takes the pad height and the
        input pads the channel floor; everything else mirrors the pinned cells."""
        for cell, name in zip(self.MIRRORS, self.PITCHES):
            with self.subTest(cell=cell["name"]):
                cfg = self.cfg(cell)
                lay = cfg["layout"]
                R = lay["rules"]
                mw = R["m1_width_nm"]
                S, W, _ = gl.layout_cell(cell, cfg["process"], lay)
                self.assertEqual(W, self.PITCHES[name] * lay["gate_pitch_nm"])
                boxes, roots = m1_components(S)
                assert_m1_spacing(self, boxes, roots, R["m1_space_nm"])
                self.assertEqual(len(set(roots)), len(self.DRAWN[name]["junctions"]) + len(cell["inputs"]) + 3)
                self.assertEqual({t for _, _, _, t in S.labels}, {*cell["inputs"], "Y", "VSS", "VDD"})
                self.assertEqual(off_grid_labels(S, lay["gate_pitch_nm"]), [])
                _, _, n_y1, p_y0, gate_pad_y, low_pad_y, *_ = channel_levels(cell, S5L_A22OI)
                runs = [b for b in m1_route(S, "Y")[0] if n_y1 <= b[1] and b[3] <= p_y0 and b[2] - b[0] > b[3] - b[1]]
                self.assertEqual({(b[1], b[3]) for b in runs}, {(gate_pad_y, gate_pad_y + mw)})
                for pin in cell["inputs"]:
                    cut, = m1_route(S, pin)[1]
                    self.assertEqual(cut[2], low_pad_y)
                # Two straps on the chain strip's rail-facing row, one on the other
                # strip, at the x of the AOI cells' (the same blocks).
                straps = [b for b in m1_route(S, "Y")[0] if (b[3] <= n_y1 or b[1] >= p_y0) and b[2] - b[0] > b[3] - b[1]]
                self.assertEqual(sorted((b[1] >= p_y0, b[0], b[2]) for b in straps),
                                 sorted([(True, x0, x1) for x0, x1 in self.DRAWN[name]["chain"]]
                                        + [(False, *self.DRAWN[name]["other"])]))
                gds = cell["name"] + ".gds"
                first = gl.generate(cfg)[gds]
                self.assertEqual(gl.generate(self.cfg(cell, 5))[gds], first)

    def test_other_folds_of_the_shapes_place(self):
        """The construction, not the pinned folds: one even fold of 4 or 6
        fingers on both strips places AOI22; a complement of 1, 3, 5 or 7
        odd fingers beside chain devices of 2, 4 or 6 places AOI221, each
        finger keeping its drawn width. The cell grows by one pitch per
        finger each block gains."""
        lay = S5L_A22OI["layout"]
        ms = lay["rules"]["m1_space_nm"]
        for cell in S5L_A22OI["cells"]:
            for fold in self.OTHER_FOLDS[cell["name"]]:
                with self.subTest(cell=cell["name"], folds=fold), self.refold(cell, fold):
                    gds = cell["name"] + ".gds"
                    cfg = self.cfg(cell)
                    first = gl.generate(cfg)[gds]
                    self.assertEqual(gl.generate(cfg)[gds], first)
                    S, W, _ = gl.layout_cell(cell, cfg["process"], cfg["layout"])
                    # Four or five blocks of the wider strip's fingers (the direct
                    # device's block is as wide as its complement), three or two
                    # break gaps, and the two margin pitches.
                    blocks = 4 * max(fold[0], fold[1]) + (max(fold[0], 1) if fold[2] else 0)
                    self.assertEqual(W, (2 + blocks + (6 if fold[2] else 9)) * lay["gate_pitch_nm"])
                    boxes, roots = m1_components(S)
                    assert_m1_spacing(self, boxes, roots, ms)
                    self.assertEqual(len(set(roots)), len(cell["inputs"]) + 3 + (4 if fold[2] else 3))
                    self.assertEqual({t for _, _, _, t in S.labels}, {*cell["inputs"], "Y", "VSS", "VDD"})
                    self.assertEqual(off_grid_labels(S, lay["gate_pitch_nm"]), [])
                    y_boxes, y_cuts = m1_route(S, "Y")
                    self.assertFalse(any(cont_on_poly(S, c) for c in y_cuts))
                    _, _, n_y1, p_y0, _, _, floor, *_ = channel_levels(cell, S5L_A22OI)
                    self.assertEqual(len([b for b in y_boxes if n_y1 <= b[1] and b[3] <= p_y0]), 1)  # one run

    def test_an_input_rename_does_not_change_the_placement(self):
        """Which chain is the output-side one follows from the network's
        terminals, not from the order the gate names sort in: renaming A1
        to Z1 (in the input list and the expression) puts the other chain
        first by name, and the AOI cells and their OAI mirrors still place
        on the one channel track through the generator's entry point, the
        pinned cells' GDS unchanged."""
        for cell in S5L_A22OI["cells"]:
            pinned = gl.generate(self.cfg(cell))[cell["name"] + ".gds"]
            mirror = copy.deepcopy(cell)
            mirror["name"] = cell["name"].replace("a2", "o2")
            mirror["family"] = cell["family"].replace("a2", "o2")
            mirror["outputs"] = {"Y": cell["outputs"]["Y"].replace("*", "#").replace("+", "*").replace("#", "+")}
            for variant in (cell, mirror):
                renamed = copy.deepcopy(variant)
                renamed["inputs"] = ["Z1" if n == "A1" else n for n in variant["inputs"]]
                renamed["outputs"] = {"Y": variant["outputs"]["Y"].replace("A1", "Z1")}
                with self.subTest(cell=variant["name"]):
                    out = gl.generate(self.cfg(renamed))
                    self.assertIn(renamed["name"] + ".gds", out)
            self.assertEqual(gl.generate(self.cfg(cell))[cell["name"] + ".gds"], pinned)

    def test_a_parted_junction_is_a_named_failure(self):
        """Under the committed SG13G2 blocks the AOI22 cell's NMOS fingers
        are 500 nm wide, one contact row: the alternation has no second row,
        a junction's nodes fall on the pin's row between its own, and the
        drawing refuses by name -- so the cell keeps its channel-track one."""
        cell = copy.deepcopy(DiffusionBreaks.A22OI)
        cfg = one_cell_cfg(cell)
        built = gl.gn.build(cell, cfg["process"], gl.gn.contact_floor_nm(cfg["layout"]))
        nd, pd = [d for d in built.devices if d[0] == "n"], [d for d in built.devices if d[0] == "p"]
        pairing, edges, signal = gl._folded_stack(nd, pd, cfg["process"])
        self.assertEqual(edges["n"]["n1"], True)
        with self.assertRaises(gl.PlaceError) as refusal:
            gl._layout_pairing(cell, cfg["process"], cfg["layout"], nd, pd, pairing,
                               strip_edges_by_net=edges, stack_signal=signal)
        self.assertIn("folded stack strap of n1 parts where another net's node takes its row", str(refusal.exception))
        assert_place_error(self, cfg, "x_a22oi_1", "channel tracks", cli=True)

    def test_a_cell_that_is_not_this_shape_keeps_its_refusal(self):
        """Neither the ordinary pairings nor the fallback place a network whose
        two strips do not share one fold: the refusal is the track one."""
        cell = copy.deepcopy(cell_named("s5l_a22oi_1", S5L_A22OI["cells"]))
        cfg = self.cfg(cell)
        build = gl.gn.build

        def mixed(cell_, proc, floor):
            built = build(cell_, proc, floor)
            built.devices = [(k, d, g, s, w * 2, ng * 2) if i == 2 else (k, d, g, s, w, ng)
                             for i, (k, d, g, s, w, ng) in enumerate(built.devices)]
            return built
        with patch.object(gl.gn, "build", side_effect=mixed):
            assert_place_error(self, cfg, "need 4 channel tracks, config allows 1")

    def test_committed_reports_grade_the_committed_bytes(self):
        """Tool-free (CI has no klt): the reports beside the evidence GDS
        grade exactly the committed GDS and reference netlist, and that
        netlist is the generator's, from the same catalog entry. Every port
        pairs by name and each unlabelled junction pairs structurally with
        its reference net; no net is a layout-only pin."""
        proc, lay = S5L_A22OI["process"], S5L_A22OI["layout"]
        for entry in S5L_A22OI["cells"]:
            with self.subTest(cell=entry["name"]):
                junctions = 3 if entry["name"] == "s5l_a22oi_1" else 4
                spice, drc, lvs = assert_committed_reports(self, entry["name"])
                self.assertEqual(len(drc["coverage"]["rules_checked"]), 21)
                nets, devices, pins = len(entry["inputs"]) + 3 + junctions, 2 * len(entry["inputs"]), len(entry["inputs"]) + 3
                self.assertEqual(lvs["counts"]["nets"], {"layout": nets, "reference": nets, "matched": nets})
                self.assertEqual(lvs["counts"]["devices"], {"layout": devices, "reference": devices, "matched": devices})
                self.assertEqual(lvs["counts"]["pins"], {"layout": pins, "reference": pins, "matched": pins})
                corr = lvs["net_correspondence"]
                ports = [*entry["inputs"], "Y", "VDD", "VSS"]
                self.assertEqual({(n["layout"], n["reference"]) for n in corr if n["layout"][0] != "\\"},
                                 {(p, p) for p in ports})
                self.assertEqual({n["reference"] for n in corr if n["layout"][0] == "\\"},
                                 {"N%d" % k for k in range(1, junctions + 1)})
                self.assertTrue(all(n["pin"] for n in corr if n["layout"][0] != "\\"))
                diff = lvs["pin_set_difference"]
                self.assertEqual((diff["layout_only_pins"], diff["reference_only_pins"]), ([], []))
                self.assertEqual(re.search(r"^\.subckt \S+ (.*)$", spice.decode(), re.MULTILINE).group(1).split(), ports)
                self.assertEqual(spice.decode(), gl.gn.render(entry, proc, "s5l_a22oi.json", gl.gn.contact_floor_nm(lay)))


class SingleStageTwoInputStack(unittest.TestCase):
    """Issue #384, row 0004-R1 of `spec/0004`: the single-stage two-input
    NAND/NOR shape -- a two-device folded series chain from the cell pin to
    the rail, beside parallel devices folded with the same even count and no
    inverter -- on the SG13CMOS5L 3360 nm row with one configured channel
    track, from the pinned catalog entries of `s5l_nand2_nor2.json` (its
    process and layout blocks are `t1_row3360.json`'s). It is the two-input
    AND/OR construction without the inverter, so the stage output is the cell
    pin `Y`, in that stack's phase: the pin's series nodes strap on the stack
    strip's rail-facing contact row and the junction on its channel-facing
    one, across the break that parts the two stack devices. The folded
    parallel devices alternate the pin with the rail in one contact row, so
    no strap passes there: every pin node of that strip is a terminal of the
    pin's one channel run, which takes the channel side holding the most of
    them, and the input pads take the other side. The record names this
    construction as not measured for these cells and keeps a cell that
    places on Metal1 alone off the second layer."""

    PITCHES = {"s5l_nand2_1": 9, "s5l_nand2_2": 13, "s5l_nor2_1": 9, "s5l_nor2_2": 13}  # cell width, in gate pitches
    STACK = {"nand2": "n", "nor2": "p"}  # family -> its series strip
    # Drawn at the pinned pitch (420 nm) and break width (1260 nm): the pin's
    # strap on the stack strip and the junction strap as (x0, x1), the x0 of
    # each rail drop in the stack strip, the pin's node columns on the
    # parallel strip and the input labels.
    DRAWN = {
        "s5l_nand2_1": {"pin": (340, 1340), "junction": (760, 3440), "drops": [2860],
                        "nodes": [420, 1260, 3360], "inputs": {"A": (840, 1680), "B": (2520, 1680)}},
        "s5l_nand2_2": {"pin": (340, 2180), "junction": (760, 5120), "drops": [3700, 4540],
                        "nodes": [420, 1260, 2100, 4200, 5040], "inputs": {"A": (840, 1680), "B": (3360, 1680)}},
        "s5l_nor2_1": {"pin": (340, 1340), "junction": (760, 3440), "drops": [2860],
                       "nodes": [420, 1260, 3360], "inputs": {"A": (840, 1680), "B": (2520, 1680)}},
        "s5l_nor2_2": {"pin": (340, 2180), "junction": (760, 5120), "drops": [3700, 4540],
                       "nodes": [420, 1260, 2100, 4200, 5040], "inputs": {"A": (840, 1680), "B": (3360, 1680)}},
    }
    PIN_LABEL = (420, 840)
    N_ROWS_740 = ((470, 630), (810, 970))  # NMOS contact rows of a 740 nm finger: rail-facing, channel-facing
    P_ROWS_1120 = ((2050, 2210), (2730, 2890))  # PMOS contact rows of a 1120 nm finger: channel-facing, rail-facing
    N_ROW_370 = (455, 615)  # the one contact row of a 370 nm NMOS finger
    P_ROW_560 = (2670, 2830)  # the one contact row of a 560 nm PMOS finger

    def cfg(self, cell, tracks=1):
        cfg = one_cell_cfg(cell, S5L_NAND2_NOR2)
        cfg["layout"]["channel_tracks"] = tracks
        return cfg

    def draw(self, cell, tracks=1):
        """`cell` drawn alone on the fixture at `tracks`."""
        cfg = self.cfg(cell, tracks)
        return gl.layout_cell(cell, cfg["process"], cfg["layout"])

    @staticmethod
    def strips(cell):
        built = gl.gn.build(cell, S5L_NAND2_NOR2["process"], gl.gn.contact_floor_nm(S5L_NAND2_NOR2["layout"]))
        return [d for d in built.devices if d[0] == "n"], [d for d in built.devices if d[0] == "p"]

    def halves(self, cell):
        """(stack, parallel, stack rail, other rail): the strips in the
        orientation `cell`'s family gives them."""
        nd, pd = self.strips(cell)
        return (nd, pd, "VSS", "VDD") if self.STACK[cell["family"]] == "n" else (pd, nd, "VDD", "VSS")

    def rows(self, cell):
        """(stack rows, parallel row): the stack strip's contact rows as
        (rail-facing, channel-facing) and the parallel strip's one row."""
        if self.STACK[cell["family"]] == "n":
            return self.N_ROWS_740, self.P_ROW_560
        return self.P_ROWS_1120[::-1], self.N_ROW_370

    def refold(self, fold):
        """A patch of build() that gives every device `fold` fingers, each
        keeping its drawn width."""
        build = gl.gn.build

        def refolded(cell_, proc, floor):
            built = build(cell_, proc, floor)
            built.devices = [(k, d, g, s, w // ng * fold, fold) for k, d, g, s, w, ng in built.devices]
            return built
        return patch.object(gl.gn, "build", side_effect=refolded)

    def test_fixture_is_the_pinned_row_and_entries(self):
        self.assertEqual([c["name"] for c in S5L_NAND2_NOR2["cells"]], list(self.PITCHES))
        for key in ("layout", "process"):
            self.assertEqual(S5L_NAND2_NOR2[key], T1_FIXTURE[key], key)
        self.assertEqual([c["drive"] for c in S5L_NAND2_NOR2["cells"]], [1, 2, 1, 2])
        self.assertEqual([[*c["inputs"]] for c in S5L_NAND2_NOR2["cells"]], [["A", "B"]] * 4)
        self.assertEqual([c["outputs"]["Y"] for c in S5L_NAND2_NOR2["cells"]], ["!(A*B)", "!(A*B)", "!(A+B)", "!(A+B)"])
        for cell in S5L_NAND2_NOR2["cells"]:
            fold = 2 * cell["drive"]
            n_width, p_width = (740, 560) if cell["family"] == "nand2" else (370, 1120)
            nd, pd = self.strips(cell)
            # Four devices and no inverter: every device folds with the same
            # even count, the width the sizing rule gives it.
            self.assertEqual({(d[5], d[4] // d[5]) for d in nd}, {(fold, n_width)}, cell["name"])
            self.assertEqual({(d[5], d[4] // d[5]) for d in pd}, {(fold, p_width)}, cell["name"])
            stack, parallel, rail, other = self.halves(cell)
            self.assertEqual([d[1] for d in stack] + [stack[1][3]], ["Y", "n1", rail], cell["name"])
            self.assertEqual([(d[2], d[1], d[3]) for d in parallel], [(d[2], "Y", other) for d in stack], cell["name"])

    def test_shape_is_read_from_the_terminals_in_electrical_order(self):
        proc = S5L_NAND2_NOR2["process"]

        def edit(devs, which, **changes):
            """`devs` with the devices `which` selects having their terminal
            fields replaced by `changes`, by field name."""
            return [d[:1] + tuple(changes.get(k, d[i + 1]) for i, k in enumerate(("d", "g", "s", "w", "ng")))
                    if which(i, d) else d for i, d in enumerate(devs)]

        def every(_, d):
            return True

        for cell in S5L_NAND2_NOR2["cells"]:
            with self.subTest(cell=cell["name"]):
                stack, parallel, rail, other_rail = self.halves(cell)
                recognize = gl._single_stage_two_input
                sord, sbrk, pord, pbrk = recognize(stack, parallel, rail, other_rail)
                self.assertEqual((sbrk, pbrk), ((1,), ()))
                self.assertEqual([(stack[i][2], l, r) for i, l, r in sord], [("A", "Y", "n1"), ("B", "n1", rail)])
                self.assertEqual([(parallel[i][2], l, r) for i, l, r in pord], [("A", "Y", other_rail), ("B", "Y", other_rail)])
                # build() may emit the devices in any order: the plan follows
                # the terminals, so the shuffled strips give the same drawing.
                shuffled = (stack[::-1], parallel[::-1])
                again = recognize(*shuffled, rail, other_rail)
                self.assertEqual((again[1], again[3]), (sbrk, pbrk))
                self.assertEqual([(shuffled[0][i][2], l, r) for i, l, r in again[0]],
                                 [(stack[i][2], l, r) for i, l, r in sord])
                self.assertEqual([(shuffled[1][i][2], l, r) for i, l, r in again[2]],
                                 [(parallel[i][2], l, r) for i, l, r in pord])
                pairing, edges, signal = gl._folded_stack(*self.strips(cell), proc)
                self.assertEqual(signal, "Y")
                self.assertEqual((pairing[1], pairing[3]), (sbrk, pbrk) if stack[0][0] == "n" else (pbrk, sbrk))
                self.assertEqual(edges, {stack[0][0]: {"Y": False, "n1": True, rail: False}, parallel[0][0]: {}})
                # An odd or a mixed fold, a device off the chain, a parallel
                # device on other nets and another device count are not the shape.
                self.assertIsNone(recognize(edit(stack, every, ng=3), edit(parallel, every, ng=3), rail, other_rail))
                self.assertIsNone(recognize(edit(stack, lambda i, d: i == 0, ng=stack[0][5] + 2), parallel, rail, other_rail))
                self.assertIsNone(recognize(edit(stack, lambda i, d: i == 0, d="other"), parallel, rail, other_rail))
                self.assertIsNone(recognize(stack, edit(parallel, lambda i, d: i == 0, s=rail), rail, other_rail))
                self.assertIsNone(recognize(stack + stack[:1], parallel + parallel[:1], rail, other_rail))
                self.assertIsNone(recognize(stack[:1], parallel[:1], rail, other_rail))
                # A stack that does not chain -- its second device starting on
                # another net -- is none of the shapes.
                broken = [(d[0], "other", *d[2:]) if i == 1 else d for i, d in enumerate(stack)]
                self.assertIsNone(gl._folded_stack(broken, parallel, proc) if stack[0][0] == "n"
                                  else gl._folded_stack(parallel, broken, proc))

    def test_the_fallback_runs_once_after_every_ordinary_pairing_refuses(self):
        for cell in S5L_NAND2_NOR2["cells"]:
            with self.subTest(cell=cell["name"]):
                assert_fallback_draws_last(self, cell, S5L_NAND2_NOR2)

    def test_gds_is_byte_identical_across_track_counts_and_independent_runs(self):
        for entry in S5L_NAND2_NOR2["cells"]:
            with self.subTest(cell=entry["name"]):
                assert_evidence_bytes(self, entry, S5L_NAND2_NOR2)

    def test_each_cell_places_with_one_pin_run_and_a_strapped_junction(self):
        for entry in S5L_NAND2_NOR2["cells"]:
            with self.subTest(cell=entry["name"]):
                self.assert_routed(entry)

    def assert_routed(self, entry):
        """`entry` places as this shape; read from the drawn geometry, the
        pin, the junction, each input and each rail are their own conductors,
        each label sits on the routing grid and no two conductors are closer
        than one Metal1 space. On the stack strip the pin is one strap on the
        rail-facing row and the junction one strap on the channel-facing row,
        clear of the rail drops between them. Every pin node of the parallel
        strip rises to the pin's one channel run, which takes the channel
        side holding the most of them; the pin's riser joins its stack strap
        to the run in the first column. Each input has one pad on the other
        side, clear of the run."""
        cfg = self.cfg(entry)
        lay, proc = cfg["layout"], cfg["process"]
        R, pitch, n_y1, p_y0, gate_pad_y, low_pad_y, floor, *_ = channel_levels(entry, S5L_NAND2_NOR2)
        mw, ms, rail_w = R["m1_width_nm"], R["m1_space_nm"], R["rail_width_nm"]
        name, drawn = entry["name"], self.DRAWN[entry["name"]]
        stack = self.STACK[entry["family"]]
        (rail_row, channel_row), parallel_row = self.rows(entry)
        S, W, _ = gl.layout_cell(entry, proc, lay)
        self.assertEqual(W, self.PITCHES[name] * pitch)
        boxes, roots = m1_components(S)
        assert_m1_spacing(self, boxes, roots, ms)
        labels = {*entry["inputs"], "Y", proc["vss_net"], proc["vdd_net"]}
        self.assertEqual({t for _, _, _, t in S.labels}, labels)
        self.assertEqual(off_grid_labels(S, pitch), [])
        named = {m1_label_root(S, t)[2] for t in labels}
        self.assertEqual(len(named), len(labels))
        # The junction is one conductor: one strap on the stack strip's
        # channel-facing row, from its first node to the cell's last.
        junction, = [b for i, b in enumerate(boxes) if roots[i] not in named]
        self.assertEqual(junction, (drawn["junction"][0], channel_row[0], drawn["junction"][1], channel_row[1]))
        # The stack strip's rail nodes drop from its rail-facing row to the
        # rail, clear of the junction strap.
        stack_rail = proc["vss_net"] if stack == "n" else proc["vdd_net"]
        drops = [b for b in m1_route(S, stack_rail)[0] if b[2] - b[0] == mw
                 and drawn["junction"][0] < b[0] and b[2] < drawn["junction"][1]]
        self.assertEqual([b[0] for b in drops], drawn["drops"])
        for drop in drops:
            self.assertEqual((drop[1], drop[3]), (-rail_w // 2, rail_row[1]) if stack == "n"
                             else (rail_row[0], lay["row_height_nm"] + rail_w // 2))
        self.assertGreaterEqual(channel_row[0] - rail_row[1] if stack == "n" else rail_row[0] - channel_row[1], ms)
        # The pin drives no gate. Its strap sits on the stack strip's
        # rail-facing row, one riser joins it to the run in the first column,
        # and every pin node of the parallel strip rises to the run.
        y_boxes, y_cuts = m1_route(S, "Y")
        self.assertFalse(any(cont_on_poly(S, c) for c in y_cuts))
        run, = [b for b in y_boxes if n_y1 <= b[1] and b[3] <= p_y0 and b[2] - b[0] > b[3] - b[1]]
        run_y = gate_pad_y if stack == "n" else floor  # the side holding most of the parallel strip's pin nodes
        self.assertEqual(run, (drawn["pin"][0], run_y, drawn["junction"][1], run_y + mw))
        half = mw // 2
        strap = (drawn["pin"][0], rail_row[0], drawn["pin"][1], rail_row[1])
        riser = (drawn["pin"][0], rail_row[0] if stack == "n" else run_y, drawn["pin"][0] + mw,
                 run_y + mw if stack == "n" else rail_row[1])
        stubs = [(x - half, run_y if stack == "n" else parallel_row[0], x + half,
                  parallel_row[1] if stack == "n" else run_y + mw) for x in drawn["nodes"]]
        self.assertEqual(sorted(y_boxes), sorted([strap, run, riser, *stubs]), y_boxes)
        self.assertEqual([l for l in S.labels if l[3] == "Y"], [("metal1_label", *self.PIN_LABEL, "Y")])
        # Each input has one pad on the side away from the run: its contact on
        # poly there, its Metal1 clear of the run, and its label on the grid.
        pad_y = low_pad_y if stack == "n" else gate_pad_y
        for pin, label in drawn["inputs"].items():
            pad_boxes, cuts = m1_route(S, pin)
            cut, = cuts
            self.assertTrue(cont_on_poly(S, cut), pin)
            self.assertEqual(cut[2], pad_y)
            pad_m1 = (min(b[1] for b in pad_boxes), max(b[3] for b in pad_boxes))
            if stack == "n":  # the run is at pad height, the pads on the channel floor
                self.assertLessEqual(pad_m1[1] + ms, run[1])
            else:  # the run is on the floor track, the pads at pad height
                self.assertGreaterEqual(pad_m1[0] - ms, run[3])
            self.assertEqual([(t, x, y) for _, x, y, t in S.labels if t == pin], [(pin, *label)])
        return S

    def test_the_t1_fixture_shapes_place_with_the_same_drawing(self):
        """`fx_nand2_1`, `fx_nand2_2`, `fx_nor2_1` and `fx_nor2_2` of
        `t1_row3360.json` are the four cells under their fixture names: each
        places on its own fixture at every track setting with the drawing of
        its catalog counterpart."""
        for fx, name in zip(("fx_nand2_1", "fx_nand2_2", "fx_nor2_1", "fx_nor2_2"), self.PITCHES):
            with self.subTest(cell=fx):
                fixture_cell = cell_named(fx, T1_FIXTURE["cells"])
                catalog_cell = cell_named(name, S5L_NAND2_NOR2["cells"])
                want = self.draw(catalog_cell)
                for tracks in (1, 2, 3):
                    cfg = one_cell_cfg(fixture_cell, T1_FIXTURE)
                    cfg["layout"]["channel_tracks"] = tracks
                    got = gl.layout_cell(fixture_cell, cfg["process"], cfg["layout"])
                    self.assertEqual((got[0].boxes, got[0].labels, got[1:]), (want[0].boxes, want[0].labels, want[1:]))
                self.assertTrue(read_gds_boxes(gl.generate(one_cell_cfg(fixture_cell, T1_FIXTURE))[fx + ".gds"]))

    def test_other_folds_of_the_shape_place(self):
        """The construction, not the pinned folds: one even fold of 2, 4 or 6
        fingers on both strips places each cell, every finger keeping its
        drawn width. The cell grows by two pitches per finger, one per block,
        and holds one break gap."""
        lay = S5L_NAND2_NOR2["layout"]
        for entry in S5L_NAND2_NOR2["cells"]:
            for fold in (2, 4, 6):
                with self.subTest(cell=entry["name"], fold=fold), self.refold(fold):
                    gds = entry["name"] + ".gds"
                    cfg = self.cfg(entry)
                    first = gl.generate(cfg)[gds]
                    self.assertEqual(gl.generate(cfg)[gds], first)
                    S, W, _ = gl.layout_cell(entry, cfg["process"], cfg["layout"])
                    self.assertEqual(W, (2 * fold + 5) * lay["gate_pitch_nm"])
                    boxes, roots = m1_components(S)
                    assert_m1_spacing(self, boxes, roots, lay["rules"]["m1_space_nm"])
                    # Two inputs, the pin, two rails and the junction: one conductor each.
                    self.assertEqual(len(set(roots)), len(entry["inputs"]) + 4)
                    self.assertEqual({t for _, _, _, t in S.labels}, {*entry["inputs"], "Y", "VSS", "VDD"})
                    self.assertEqual(off_grid_labels(S, lay["gate_pitch_nm"]), [])
                    y_boxes, y_cuts = m1_route(S, "Y")
                    self.assertFalse(any(cont_on_poly(S, c) for c in y_cuts))
                    _, _, n_y1, p_y0, *_ = channel_levels(entry, S5L_NAND2_NOR2)
                    self.assertEqual(len([b for b in y_boxes if n_y1 <= b[1] and b[3] <= p_y0]), 1)  # one run

    def test_the_factor_order_and_the_input_names_do_not_change_the_drawing(self):
        """The plan follows the terminals: `!(B*A)` places like `!(A*B)`,
        the output-side device's gate second, and an input rename moves
        nothing but the label."""
        cell = cell_named("s5l_nand2_1", S5L_NAND2_NOR2["cells"])
        pinned, W, H = self.draw(cell)
        swapped = copy.deepcopy(cell)
        swapped["outputs"] = {"Y": "!(B*A)"}
        other, w, h = self.draw(swapped)
        self.assertEqual((w, h), (W, H))
        boxes, roots = m1_components(other)
        assert_m1_spacing(self, boxes, roots, S5L_NAND2_NOR2["layout"]["rules"]["m1_space_nm"])

        def gates(S):
            return sorted((x, t) for _, x, _, t in S.labels if t in cell["inputs"])
        self.assertEqual(gates(pinned), [(840, "A"), (2520, "B")])
        self.assertEqual(gates(other), [(840, "B"), (2520, "A")])
        renamed = copy.deepcopy(cell)
        renamed["inputs"] = ["Z", "B"]
        renamed["outputs"] = {"Y": "!(Z*B)"}
        S = self.draw(renamed)[0]
        self.assertEqual(S.boxes, pinned.boxes)
        self.assertEqual(sorted(S.labels), sorted(("metal1_label", x, y, "Z" if t == "A" else t)
                                                  for _, x, y, t in pinned.labels))
        with run_config(self.cfg(renamed)) as (run, out):
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertTrue((out / "s5l_nand2_1.gds").exists())

    def test_a_cell_that_is_not_this_shape_keeps_its_refusal(self):
        """Neither the ordinary pairings nor the fallback place the cell when
        its two strips do not share one fold: the refusal is the track one."""
        cell = copy.deepcopy(cell_named("s5l_nand2_1", S5L_NAND2_NOR2["cells"]))
        cfg = self.cfg(cell)
        build = gl.gn.build

        def mixed(cell_, proc, floor):
            built = build(cell_, proc, floor)
            built.devices = [(k, d, g, s, w * 2, ng * 2) if k == "p" else (k, d, g, s, w, ng)
                             for k, d, g, s, w, ng in built.devices]
            return built
        with patch.object(gl.gn, "build", side_effect=mixed):
            assert_place_error(self, cfg, "need 2 channel tracks, config allows 1")

    def test_committed_reports_grade_the_committed_bytes(self):
        """Tool-free (CI has no klt): the reports beside the evidence GDS
        grade exactly the committed GDS and reference netlist, and that
        netlist is the generator's, from the same catalog entry. Every port
        pairs by name and the unlabelled junction pairs structurally with
        its reference net; no net is a layout-only pin."""
        proc, lay = S5L_NAND2_NOR2["process"], S5L_NAND2_NOR2["layout"]
        for entry in S5L_NAND2_NOR2["cells"]:
            with self.subTest(cell=entry["name"]):
                spice, drc, lvs = assert_committed_reports(self, entry["name"])
                self.assertEqual(len(drc["coverage"]["rules_checked"]), 21)
                for what, count in (("nets", 6), ("devices", 4), ("pins", 5)):
                    self.assertEqual(lvs["counts"][what], {"layout": count, "reference": count, "matched": count}, what)
                corr = lvs["net_correspondence"]
                ports = [*entry["inputs"], "Y", "VDD", "VSS"]
                self.assertEqual({(n["layout"], n["reference"]) for n in corr if n["layout"][0] != "\\"},
                                 {(p, p) for p in ports})
                self.assertEqual({n["reference"] for n in corr if n["layout"][0] == "\\"}, {"N1"})
                self.assertTrue(all(n["pin"] for n in corr if n["layout"][0] != "\\"))
                diff = lvs["pin_set_difference"]
                self.assertEqual((diff["layout_only_pins"], diff["reference_only_pins"]), ([], []))
                self.assertEqual(re.search(r"^\.subckt \S+ (.*)$", spice.decode(), re.MULTILINE).group(1).split(), ports)
                self.assertEqual(spice.decode(), gl.gn.render(entry, proc, "s5l_nand2_nor2.json", gl.gn.contact_floor_nm(lay)))


class Mux4MazeRouted(unittest.TestCase):
    """Issue #496: `s5l_mux4_1` placed from `layout/mux4/config.json` -- three
    inverting 2:1 stages and two select inverters, maze-routed (layout/maze.py)
    -- and the evidence committed under `layout/mux4/`. Tool-free, as CI has no
    klt: every report is read and hashed against the bytes it graded."""

    FIVE = ["Cnt.f", "M1.c1", "M1.d", "pSD.i", "pSD.j"]
    MAXIMAL_DECK = "sha256:e793b434ff6a2fc0fd44a3bbad3688ca6019aa89bdb8367632a848d1b6586bf9"
    ROOT = LAYOUT / "mux4"

    @classmethod
    def setUpClass(cls):
        def load(path):
            return json.loads((cls.ROOT / path).read_text())

        cls.cfg = load("config.json")
        cls.cell = cls.cfg["cells"][0]
        cls.gds = (cls.ROOT / "gds" / "s5l_mux4_1.gds").read_bytes()
        cls.sha = "sha256:" + hashlib.sha256(cls.gds).hexdigest()
        cls.curated = load("drc/s5l_mux4_1.json")
        cls.maximal = load("drc/s5l_mux4_1.maximal.json")
        cls.lvs = load("lvs/s5l_mux4_1.json")
        cls.netlist = (cls.ROOT / "lvs" / "netlists" / "s5l_mux4_1.spice").read_bytes()
        cls.drawn = layout_of(cls.cell, cls.cfg)

    def test_two_runs_give_the_committed_bytes(self):
        for _ in range(2):
            self.assertEqual(gl.generate(copy.deepcopy(self.cfg)), {"s5l_mux4_1.gds": self.gds})
        r = run("--config", str(self.ROOT / "config.json"), "--check")
        self.assertEqual((r.returncode, r.stdout), (0, "gen_layouts: 1 GDS fresh\n"))

    def test_the_cell_is_the_catalog_s_on_the_row_the_grid_and_metal1(self):
        catalog = next(c for c in S5L_MUX_XOR["cells"] if c["name"] == "s5l_mux4_1")
        self.assertEqual({k: self.cell[k] for k in catalog}, catalog)
        self.assertEqual(self.cfg["process"], S5L_MUX_XOR["process"])
        lay = self.cfg["layout"]
        self.assertEqual((lay["row_height_nm"], lay["routing_grid_nm"], lay["channel_tracks"]), (3360, 420, 1))
        self.assertEqual(lay["rules"]["rail_width_nm"], S5L_MUX_XOR["layout"]["rules"]["rail_width_nm"])
        S, W, H = self.drawn
        self.assertEqual(H, 3360)
        self.assertEqual(off_grid_labels(S, 420), [])
        self.assertEqual(sorted(l[3] for l in S.labels), sorted([*catalog["inputs"], "X", "VDD", "VSS"]))
        self.assertEqual({b[0] for b in S.boxes}, {"activ", "cont", "gatpoly", "metal1", "nsd", "psd", "nwell"})

    def test_the_netlist_is_the_multiplexer_on_all_64_inputs(self):
        """Switch-level: with each input at each value, every net is tied to
        exactly one rail through conducting devices, and X is the catalog
        expression."""
        devices = gl.gn.build(self.cell, self.cfg["process"]).devices
        self.assertEqual(len(devices), 28)
        expr = gl.gn.parse(self.cell["outputs"]["X"])
        for bits in itertools.product((0, 1), repeat=6):
            env = dict(zip(self.cell["inputs"], bits))
            value = dict(env, VDD=1, VSS=0)
            for _ in range(len(devices)):
                reached = {}
                for rail in ("VDD", "VSS"):
                    seen = {rail}
                    for _ in range(len(devices)):
                        for kind, d, g, src, _w, _ng in devices:
                            if value.get(g) == (kind == "n") and (d in seen) != (src in seen):
                                other = src if d in seen else d
                                if other not in ("VDD", "VSS"):
                                    seen.add(other)
                    reached[rail] = seen - {rail}
                for net in ("S0_b", "S1_b", "X0_i", "X1_i", "X"):
                    high, low = net in reached["VDD"], net in reached["VSS"]
                    self.assertFalse(high and low, (bits, net))
                    if high or low:
                        value[net] = int(high)
            self.assertEqual(value.get("X"), gl.gn.evaluate(expr, env), bits)

    def test_the_reference_netlist_is_the_config_s(self):
        self.assertEqual(gl.gn.render(self.cell, self.cfg["process"], "config.json",
                                      gl.gn.contact_floor_nm(self.cfg["layout"])), self.netlist.decode())

    def test_clean_on_the_curated_deck(self):
        drc = self.curated
        self.assertEqual((drc["status"], drc["violation_count"], drc["deck"]), ("clean", 0, "sg13cmos5l"))
        self.assertEqual(drc["provenance"]["input"]["content_hash"], self.sha)
        self.assertEqual(drc["coverage"]["layers_in_stream_without_rules"], ["8/25"])

    def test_clean_on_the_maximal_deck_with_a_control_that_fails(self):
        drc = self.maximal
        self.assertEqual((drc["status"], drc["violation_count"], drc["engine"]), ("clean", 0, "klayout"))
        self.assertEqual(drc["provenance"]["input"]["content_hash"], self.sha)
        self.assertEqual(drc["provenance"]["deck"]["content_hash"], self.MAXIMAL_DECK)
        self.assertIs(drc["coverage_assertion"]["satisfied"], True)
        self.assertEqual((drc["coverage_assertion"]["missing_names"], drc["coverage_assertion"]["unexpected_names"]),
                         ([], []))
        control = drc["negative_control"]
        self.assertEqual(control["status"], "passed")
        self.assertEqual(sorted(control["rules_found"]), self.FIVE)
        cfg = json.loads((self.ROOT / "control" / "config.json").read_text())
        self.assertEqual(gl.generate(cfg)["s5l_mux2_1.gds"],
                         (self.ROOT / "control" / "gds" / "s5l_mux2_1.gds").read_bytes())

    def test_the_layout_matches_its_netlist(self):
        lvs = self.lvs
        self.assertEqual((lvs["status"], lvs["error_count"], lvs["mismatch_count"]), ("match", 0, 0))
        self.assertEqual(lvs["environment"]["layout_sha256"], self.sha.removeprefix("sha256:"))
        self.assertEqual(lvs["environment"]["reference_sha256"], hashlib.sha256(self.netlist).hexdigest())
        self.assertEqual(lvs["counts"]["devices"], {"layout": 28, "reference": 28, "matched": 28})
        self.assertEqual(lvs["counts"]["nets"], {"layout": 22, "reference": 22, "matched": 22})
        self.assertEqual(lvs["counts"]["pins"], {"layout": 9, "reference": 9, "matched": 9})

    def test_stage_order_is_refused_by_name_when_it_is_wrong(self):
        cfg = copy.deepcopy(self.cfg)
        cfg["cells"][0]["stage_order"] = cfg["cells"][0]["stage_order"][1:]
        assert_place_error(self, cfg, "s5l_mux4_1", "stage_order must name each stage once")

    def test_a_pitch_under_cnt_f_is_refused_not_drawn(self):
        cfg = copy.deepcopy(self.cfg)
        cfg["layout"]["gate_pitch_nm"] = 440
        with self.assertRaisesRegex(gl.PlaceError, "cont_to_poly_nm"):
            gl.generate(cfg)


MAZE_CENSUS = json.loads((LAYOUT / "tests" / "fixtures" / "maze_placement_census.json").read_text())
PILOT_CFG = json.loads((LAYOUT / "pilot" / "config.json").read_text())
FOLDED_CFG = json.loads((LAYOUT / "folded" / "config.json").read_text())


class MazePlanFolding(unittest.TestCase):
    """Issue #531: the maze-routed plan draws folded devices at their finger
    width and steps a strip between two finger widths."""

    def drawn(self, name):
        cell = next(c for c in FOLDED_CFG["cells"] if c["name"] == name)
        return gl.layout_cell(cell, FOLDED_CFG["process"], FOLDED_CFG["layout"])

    def strip_heights(self, S, bottom):
        """Heights of the diffusion boxes standing on the NMOS strip's edge."""
        return {y1 - y0 for layer, _, y0, _, y1 in S.boxes if layer == "activ" and y0 == bottom}

    def test_a_folded_device_is_one_column_per_finger_at_its_finger_width(self):
        S, _, _ = self.drawn("sg13g2_nor2_1")
        lay = FOLDED_CFG["layout"]
        # PMOS: two devices of 1600 nm in two fingers; NMOS: two single 500 nm.
        self.assertEqual(sum(b[0] == "gatpoly" and b[4] - b[2] > 1000 for b in S.boxes), 4)
        top = lay["row_height_nm"] - lay["p_diff_top_margin_nm"]
        self.assertEqual({y1 - y0 for layer, _, y0, _, y1 in S.boxes if layer == "activ" and y1 == top}, {800})
        self.assertEqual(self.strip_heights(S, lay["n_diff_y0_nm"]), {500})

    def test_a_strip_holds_two_finger_widths(self):
        S, _, _ = self.drawn("sg13g2_o21ai_1")
        self.assertEqual(self.strip_heights(S, FOLDED_CFG["layout"]["n_diff_y0_nm"]), {500, 1000})

    def test_a_gate_order_lists_one_net_per_column(self):
        cfg = one_cell_cfg(dict(FOLDED_CFG["cells"][0], stage_order=["Y:A,B"]), FOLDED_CFG)
        assert_place_error(self, cfg, "sg13g2_nor2_1", "no gate order gives unbroken chains")

    def test_endcap_landing_must_be_a_boolean(self):
        cfg = one_cell_cfg(dict(FOLDED_CFG["cells"][0], endcap_landing="yes"), FOLDED_CFG)
        assert_place_error(self, cfg, "endcap_landing must be true or false")

    def test_grid_lines_keep_every_required_position(self):
        self.assertEqual(gl.maze.lines([0, 290, 420], 80, 5), [0, 70, 145, 215, 290, 355, 420])


class FoldedEvidence(unittest.TestCase):
    """The committed cells and reports under `layout/folded/`, hashed against
    the bytes they graded (CI has no klt)."""

    ROOT = LAYOUT / "folded"

    def test_the_config_is_the_catalog_under_the_pilot_settings(self):
        self.assertEqual(FOLDED_CFG["process"], PILOT_CFG["process"])
        self.assertEqual(FOLDED_CFG["layout"], PILOT_CFG["layout"])
        catalog = {"sg13g2_" + c["name"]: c for c in ROADMAP_CENSUS}
        for cell in FOLDED_CFG["cells"]:
            want = dict(catalog[cell["name"]], name=cell["name"])
            self.assertEqual({k: cell[k] for k in want}, want)

    def test_the_committed_bytes_are_fresh(self):
        r = run("--config", str(self.ROOT / "config.json"), "--check")
        self.assertEqual((r.returncode, r.stdout), (0, "gen_layouts: 3 GDS fresh\n"))

    def test_every_report_grades_the_committed_bytes(self):
        for cell in FOLDED_CFG["cells"]:
            name = cell["name"]
            sha = hashlib.sha256((self.ROOT / "gds" / f"{name}.gds").read_bytes()).hexdigest()
            for suffix, deck_engine in (("", None), (".maximal", "klayout")):
                drc = json.loads((self.ROOT / "drc" / f"{name}{suffix}.json").read_text())
                self.assertEqual((drc["status"], drc["violation_count"]), ("clean", 0), name)
                self.assertEqual(drc["provenance"]["input"]["content_hash"], "sha256:" + sha, name)
                if deck_engine:
                    self.assertEqual(drc["engine"], deck_engine)
                else:
                    self.assertEqual(drc["deck"], "sg13g2")
            netlist = (self.ROOT / "lvs" / "netlists" / f"{name}.spice").read_bytes()
            self.assertEqual(netlist.decode(), gl.gn.render(cell, FOLDED_CFG["process"], "config.json",
                                                            gl.gn.contact_floor_nm(FOLDED_CFG["layout"])))
            lvs = json.loads((self.ROOT / "lvs" / f"{name}.json").read_text())
            self.assertEqual((lvs["status"], lvs["error_count"]), ("match", 0), name)
            self.assertEqual(lvs["environment"]["layout_sha256"], sha)
            self.assertEqual(lvs["environment"]["reference_sha256"], hashlib.sha256(netlist).hexdigest())


class MazePlanCensus(unittest.TestCase):
    """ROADMAP.md's pilot-settings table (issue #531), every row read back from
    the generator: the pattern plans, and the maze plan with the committed
    `stage_order` of fixtures/maze_placement_census.json."""

    ROW = re.compile(r"^\| `(\w+)` \| (places|refused)(?:, (\d+) nm|: ([^|]+?)) \| (places|refused)(?:, (\d+) nm|: ([^|]+?)) \|$")

    @classmethod
    def setUpClass(cls):
        text = (LAYOUT.parent / "ROADMAP.md").read_text()
        section = text.split("#### At the pilot settings, both plans (issue #531)")[1].split("\n## ")[0]
        cls.rows = {m[1]: (m.groups()[1:4], m.groups()[4:]) for m in map(cls.ROW.match, section.splitlines()) if m}

    def check(self, cell, row):
        verdict, width, reason = row
        cfg = one_cell_cfg(cell, PILOT_CFG)
        if verdict == "places":
            self.assertEqual(gl.layout_cell(cell, cfg["process"], cfg["layout"])[1], int(width), cell["name"])
        else:
            assert_place_error(self, cfg, cell["name"], reason)

    def test_the_table_and_the_fixture_cover_the_23_cells(self):
        names = [c["name"] for c in ROADMAP_CENSUS]
        self.assertEqual(list(self.rows), names)
        self.assertEqual(sorted([*MAZE_CENSUS["places"], *MAZE_CENSUS["refused"]]), sorted(names))
        self.assertEqual({n for n in names if self.rows[n][1][0] == "places"}, set(MAZE_CENSUS["places"]))

    def test_the_pattern_plan_column(self):
        for cell in ROADMAP_CENSUS:
            with self.subTest(cell["name"]):
                self.check(cell, self.rows[cell["name"]][0])

    def test_the_maze_plan_column(self):
        # A refusal is a router that gave up; a short bound shows the same
        # message in a fraction of the time of the full 200 rounds.
        for cell in ROADMAP_CENSUS:
            name = cell["name"]
            placed = name in MAZE_CENSUS["places"]
            order = MAZE_CENSUS["places" if placed else "refused"][name]
            with self.subTest(name), patch.object(gl.maze, "MAX_ROUNDS", gl.maze.MAX_ROUNDS if placed else 20):
                self.check(dict(cell, stage_order=order, endcap_landing=True), self.rows[name][1])


class Mux4Metal1Limit(unittest.TestCase):
    """Issue #385: s5l_mux4_1 on the sibling 3360 nm, one-track, Metal1-only
    row at the historical settings -- the shipped 420 nm pitch, the compound
    netlist and the pattern plans. Issue #496 places the cell from another
    netlist and config (`Mux4MazeRouted`); what is pinned here still holds for
    these settings. Pins the generator's refusal (past the S0 shared-poly-bridge error),
    the single-device 555 nm NMOS planar Metal1 height limit, and the exact
    subset-DP channel-track lower bounds across all contiguous gate-group
    orderings and all finger-matched N/P pairings x 15! device orderings."""

    @staticmethod
    def mux4_cell():
        return {
            "name": "s5l_mux4_1",
            "family": "mux4",
            "drive": 1,
            "inputs": ["A0", "A1", "A2", "A3", "S0", "S1"],
            "outputs": {"X": "(A0*(!S0*!S1))+(A1*(S0*!S1))+(A2*(!S0*S1))+(A3*(S0*S1))"},
        }

    @staticmethod
    def mux4_devices():
        proc, lay = T1_FIXTURE["process"], T1_FIXTURE["layout"]
        built = gl.gn.build(Mux4Metal1Limit.mux4_cell(), proc, gl.gn.contact_floor_nm(lay))
        ndevs = [d for d in built.devices if d[0] == "n"]
        pdevs = [d for d in built.devices if d[0] == "p"]
        return ndevs, pdevs

    @staticmethod
    def min_max_cut(n, net_masks):
        all_m = (1 << n) - 1
        dp = [99] * (1 << n)
        dp[0] = 0
        for s in range(1, all_m):
            comp = all_m ^ s
            cut = sum(1 for m in net_masks if (m & s) and (m & comp))
            best = 99
            tmp = s
            while tmp:
                lsb = tmp & -tmp
                best = min(best, dp[s ^ lsb])
                tmp ^= lsb
            dp[s] = max(cut, best)
        return min(dp[all_m ^ (1 << v)] for v in range(n))

    @staticmethod
    def min_strict_over(n, net_masks):
        all_m = (1 << n) - 1
        incident = [0] * n
        for idx, nm in enumerate(net_masks):
            for v in range(n):
                if nm & (1 << v):
                    incident[v] |= 1 << idx
        dp = [99] * (1 << n)
        dp[0] = 0
        for s in range(1, 1 << n):
            comp = all_m ^ s
            active = 0
            if comp:
                for idx, nm in enumerate(net_masks):
                    if (nm & s) and (nm & comp):
                        active |= 1 << idx
            best = 99
            tmp = s
            while tmp:
                lsb = tmp & -tmp
                v = lsb.bit_length() - 1
                prev = dp[s ^ lsb]
                if prev < best:
                    best = min(best, max(prev, (active & ~incident[v]).bit_count()))
                tmp ^= lsb
            dp[s] = best
        return dp[all_m]

    @staticmethod
    def min_channel_cut_with_local_n_and_poly(ndevs, pdevs, pairs, rails):
        n = len(pairs)
        all_m = (1 << n) - 1
        gates = [ndevs[ni][2] for ni, _ in pairs]
        diff_n, diff_p, gate_m = defaultdict(int), defaultdict(int), defaultdict(int)
        for v, (ni, pi) in enumerate(pairs):
            bit = 1 << v
            dn, dp = ndevs[ni], pdevs[pi]
            gate_m[dn[2]] |= bit
            for net in (dn[1], dn[3]):
                if net not in rails:
                    diff_n[net] |= bit
            for net in (dp[1], dp[3]):
                if net not in rails:
                    diff_p[net] |= bit
        global_masks = [
            diff_n["X_i"] | diff_p["X_i"] | gate_m["X_i"],
            diff_n["S0_b"] | diff_p["S0_b"] | gate_m["S0_b"],
            diff_n["S1_b"] | diff_p["S1_b"] | gate_m["S1_b"],
            gate_m["S0"],
            gate_m["S1"],
        ]
        n_only = [m for net, m in diff_n.items() if net not in ("X_i", "S0_b", "S1_b", "X")]
        all_chan = global_masks + n_only
        n_only_set = set(n_only)
        save_adj = [0] * n
        for u in range(n):
            for v in range(n):
                if u != v and (
                    (gates[u] == gates[v] and gates[u] in ("S0", "S1", "S0_b", "S1_b"))
                    or ((1 << u) | (1 << v)) in n_only_set
                ):
                    save_adj[u] |= 1 << v
        base = [0] * (1 << n)
        for s in range(1, all_m):
            comp = all_m ^ s
            base[s] = sum(1 for m in all_chan if (m & s) and (m & comp))
        for k in range(1, 10):
            reach = [0] * (1 << n)
            for v in range(n):
                reach[1 << v] = 1 << v
            for s in range(1, all_m):
                r = reach[s]
                if not r:
                    continue
                bc = base[s]
                if bc > k + 1:
                    continue
                comp = all_m ^ s
                if bc <= k:
                    nxt = comp
                else:
                    nxt = 0
                    tmp = r
                    while tmp:
                        lu = tmp & -tmp
                        nxt |= save_adj[lu.bit_length() - 1]
                        tmp ^= lu
                    nxt &= comp
                while nxt:
                    lv = nxt & -nxt
                    reach[s | lv] |= lv
                    nxt ^= lv
            if reach[all_m]:
                return k
        return 99

    def test_mux4_clears_poly_bridge_and_stops_at_track_budget(self):
        cfg = one_cell_cfg(self.mux4_cell(), T1_FIXTURE)
        assert_place_error(self, cfg, "s5l_mux4_1", "need 15 channel tracks, config allows 1")
        ndevs, pdevs = self.mux4_devices()
        pairing = gl._greedy_pairing(ndevs, pdevs)
        with patch.object(gl, "order_strips", return_value=[pairing]):
            cfg_15 = copy.deepcopy(cfg)
            cfg_15["layout"]["channel_tracks"] = 15
            assert_place_error(self, cfg_15, "s5l_mux4_1", "channel too short for track 2 of net n1")
            cfg_tall = copy.deepcopy(cfg_15)
            cfg_tall["layout"]["row_height_nm"] = 20000
            assert_place_error(
                self, cfg_tall, "s5l_mux4_1",
                "no Metal1-clean riser from the track of internal net S0_b up to its gate pad",
            )
        lay_shared = copy.deepcopy(cfg_tall["layout"])
        lay_shared["channel_tracks"] = 8
        with self.assertRaises(gl._TrackFitError):
            gl._layout_pairing(self.mux4_cell(), T1_FIXTURE["process"], lay_shared, ndevs, pdevs, pairing, allow_shared=True)
        lay_shared["channel_tracks"] = 9
        with self.assertRaises(gl.PlaceError) as cm:
            gl._layout_pairing(self.mux4_cell(), T1_FIXTURE["process"], lay_shared, ndevs, pdevs, pairing, allow_shared=True)
        self.assertIn("no Metal1-clean riser from the track of internal net S0_b up to its gate pad", str(cm.exception))

    def test_four_finger_555nm_nmos_cannot_fit_two_row_planar_metal1(self):
        ndevs, _ = self.mux4_devices()
        lay = T1_FIXTURE["layout"]
        r = lay["rules"]
        vss = T1_FIXTURE["process"]["vss_net"]
        non_rail_4f = [d for d in ndevs if d[5] == 4 and vss not in (d[1], d[3])]
        self.assertEqual(len(non_rail_4f), 8)
        heights = {d[4] // d[5] for d in non_rail_4f}
        self.assertEqual(heights, {555})
        h = 555
        n_y0 = lay["n_diff_y0_nm"]
        n_y1 = n_y0 + h
        self.assertLess(h, 2 * r["activ_enc_cont_nm"] + 2 * r["cont_nm"] + r["cont_space_nm"])
        lowest_wire_top = r["rail_width_nm"] // 2 + r["m1_space_nm"] + r["m1_width_nm"]
        highest_cont_bot = n_y1 - r["activ_enc_cont_nm"] - r["cont_nm"]
        self.assertEqual(highest_cont_bot - lowest_wire_top, 115)
        self.assertLess(highest_cont_bot - lowest_wire_top, r["m1_space_nm"])

    def test_contiguous_gate_groups_exhaust_channel_budget(self):
        # Graph bound under the modeled assumption of contiguous gate groups
        # and one global track; no block height or gate-pad location is used.
        ndevs, pdevs = self.mux4_devices()
        rails = {T1_FIXTURE["process"]["vdd_net"], T1_FIXTURE["process"]["vss_net"]}
        gate_names = sorted({d[2] for d in ndevs})
        g2i = {g: i for i, g in enumerate(gate_names)}
        diff_n, diff_p = defaultdict(int), defaultdict(int)
        gate_bit = {g: 1 << i for i, g in enumerate(gate_names)}
        for d in ndevs:
            for net in (d[1], d[3]):
                if net not in rails:
                    diff_n[net] |= 1 << g2i[d[2]]
        for d in pdevs:
            for net in (d[1], d[3]):
                if net not in rails:
                    diff_p[net] |= 1 << g2i[d[2]]
        all_nets = set(diff_n) | set(diff_p)
        diff_12 = [m for net in all_nets if (m := diff_n[net] | diff_p[net]) & (m - 1)]
        all_14 = [m for net in all_nets if (m := diff_n[net] | diff_p[net] | gate_bit.get(net, 0)) & (m - 1)]
        self.assertEqual(self.min_max_cut(len(gate_names), diff_12), 6)
        self.assertEqual(self.min_max_cut(len(gate_names), all_14), 8)

    def test_arbitrary_device_orderings_exhaust_metal1_capacity(self):
        # Graph bound only: the strict-crossing count carries no block height
        # or gate-pad location, so it is not a physical clearance proof.
        ndevs, pdevs = self.mux4_devices()
        rails = {T1_FIXTURE["process"]["vdd_net"], T1_FIXTURE["process"]["vss_net"]}
        n_nets = defaultdict(int)
        for v, d in enumerate(ndevs):
            bit = 1 << v
            n_nets[d[2]] |= bit
            for net in (d[1], d[3]):
                if net not in rails:
                    n_nets[net] |= bit
        n_masks = [m for m in n_nets.values() if m & (m - 1)]
        self.assertEqual(self.min_strict_over(len(ndevs), n_masks), 3)

        ngrp, pgrp = defaultdict(list), defaultdict(list)
        for i, d in enumerate(ndevs):
            ngrp[(d[2], d[5])].append(i)
        for i, d in enumerate(pdevs):
            pgrp[(d[2], d[5])].append(i)
        choices = [[list(zip(ngrp[k], pp)) for pp in itertools.permutations(pgrp[k])] for k in sorted(ngrp)]
        pairings = [[pair for sub in combo for pair in sub] for combo in itertools.product(*choices)]
        self.assertEqual(len(pairings), 16)
        min_cuts = {self.min_channel_cut_with_local_n_and_poly(ndevs, pdevs, p, rails) for p in pairings}
        self.assertEqual(min_cuts, {4})


class MuxXorMetal1Limit(unittest.TestCase):
    """Issue #384: the mux and XOR family of the pinned catalog on the sibling
    3360 nm, one-track, Metal1-only row -- `s5l_mux2_1`, `s5l_mux2_2`,
    `s5l_xor2_1` and `s5l_xnor2_1`; `s5l_mux4_1` is `Mux4Metal1Limit` (issue
    #385). All four place since `SelectInverterPolyLink` and
    `InputInvertersPadRun`, by plans outside this class's model: the inverter
    between the chains joins its drains through gate poly, so the stage
    output's run does pass its block. What is pinned here for them is the
    ordinary pairings and the Metal1-only model.
    Pins the generator's refusal at every track setting, the shape each
    cell adds to the AOI22 network that places (PR #458), and an exact bound
    over every arrangement of that shape. The bound is a graph bound under
    the modeled assumptions, not a proof of physical impossibility for every
    routing strategy: a chain's two devices are side by side (the junction
    strap crosses only their break), a gate net's devices are side by side
    (the generator's refusal), the stage output has a node in each chain and
    one run joins them (the pin's straps are parted by the rail drops), an
    inverter's output reaches its load without a run only from the adjacent
    block (the gap pad of `_input_inverter`), and an inverter has a
    drain node in each strip, so the stage output's run cannot pass its block
    on one Metal1 layer. The arrangements are those of the fixed inverter-block
    construction (each input inverter one block holding both its devices, its
    fingers starting on the rail in both strips); pairings of `order_strips`
    that split an inverter across columns are not counted."""

    CELLS = ("s5l_mux2_1", "s5l_mux2_2", "s5l_xnor2_1", "s5l_xor2_1")  # the catalog's order
    # cell -> (the nets the generator counts, how many tracks it says they
    # need, its refusal once the channel is too short for the second track)
    REFUSAL = {
        "s5l_mux2_1": (["n1", "n2", "n3", "S_b", "X_i"], 5, "channel too short for track 2 of net n2"),
        "s5l_mux2_2": (["n1", "n2", "n3", "S_b", "X_i"], 5, "channel too short for track 2 of net n2"),
        "s5l_mux4_1": (["X", "n1", "n10", "n11", "n2", "n3", "n4", "n5", "n6", "n7", "n8", "n9", "S0_b", "S1_b", "X_i"], 15, None),
        "s5l_xnor2_1": (["Y", "n1", "n2", "n3", "A_b", "B_b"], 6, None),
        "s5l_xor2_1": (["n1", "n2", "n3", "A_b", "B_b", "X_i"], 6, None),
    }
    # cell -> the AOI22 network's chains from the pin-side gate to the
    # rail-side gate, over their junction
    CHAINS = {"s5l_mux2_1": [("S", "A1", "n2"), ("S_b", "A0", "n1")],
              "s5l_mux2_2": [("S", "A1", "n2"), ("S_b", "A0", "n1")],
              "s5l_xnor2_1": [("A", "B_b", "n1"), ("A_b", "B", "n2")],
              "s5l_xor2_1": [("A", "B_b", "n1"), ("A_b", "B", "n2")]}
    # cell -> (output, gate) of its input inverters, then of its output inverter
    INVERTERS = {"s5l_mux2_1": ([("S_b", "S")], [("X", "X_i")]),
                 "s5l_mux2_2": ([("S_b", "S")], [("X", "X_i")]),
                 "s5l_xnor2_1": ([("A_b", "A"), ("B_b", "B")], []),
                 "s5l_xor2_1": ([("A_b", "A"), ("B_b", "B")], [("X", "X_i")])}
    # cell -> every arrangement that keeps the chains and the gate nets side
    # by side, as {(the stage output crosses an inverter, channel lanes): how
    # many}, and the fewest lanes of an arrangement that crosses nothing
    BOUND = {"s5l_mux2_1": (Counter({(True, 2): 12, (True, 1): 4, (False, 2): 8}), 2),
             "s5l_mux2_2": (Counter({(True, 2): 12, (True, 1): 4, (False, 2): 8}), 2),
             "s5l_xnor2_1": (Counter({(True, 3): 2, (True, 2): 4, (False, 3): 2}), 3),
             "s5l_xor2_1": (Counter({(True, 3): 14, (True, 2): 8, (False, 3): 2}), 3)}

    @staticmethod
    def cell(name):
        return next(c for c in S5L_MUX_XOR["cells"] if c["name"] == name)

    def cfg(self, name, tracks=1):
        cfg = one_cell_cfg(self.cell(name), S5L_MUX_XOR)
        cfg["layout"]["channel_tracks"] = tracks
        return cfg

    @staticmethod
    def ordinary_pairings(name):
        """The generator without the fallback plan that places `name`
        (`SelectInverterPolyLink`, `InputInvertersPadRun`); MUX4, which has
        none, as it is."""
        return (contextlib.nullcontext() if name == "s5l_mux4_1"
                else patch.object(gl, "_folded_stack", return_value=None))

    def parts(self, cell):
        """(network NMOS, network PMOS, input-inverter NMOS and PMOS,
        output-inverter NMOS and PMOS): the devices `build()` emits for
        `cell`. An inverter is one NMOS and one PMOS device on one gate whose
        two drains are a net's only diffusion terminals and whose sources are
        the rails; the other devices are the network."""
        proc, lay = S5L_MUX_XOR["process"], S5L_MUX_XOR["layout"]
        rails = (proc["vss_net"], proc["vdd_net"])
        devs = gl.gn.build(cell, proc, gl.gn.contact_floor_nm(lay)).devices
        drains = defaultdict(list)
        for d in devs:
            drains[d[1]].append(d)
        pairs = [ds for ds in drains.values() if len(ds) == 2 and {d[0] for d in ds} == {"n", "p"}
                 and len({d[2] for d in ds}) == 1 and all(d[3] in rails for d in ds)]
        outs = set(cell["outputs"])
        inverters = [d for ds in pairs for d in ds]

        def pick(kind, inverters_only, output=None):
            return [d for d in devs if d[0] == kind and (d in inverters) == inverters_only
                    and (output is None or (d[1] in outs) == output)]
        return (pick("n", False), pick("p", False), pick("n", True, False), pick("p", True, False),
                pick("n", True, True), pick("p", True, True))

    def test_fixture_is_the_pinned_row_and_entries(self):
        self.assertEqual([c["name"] for c in S5L_MUX_XOR["cells"]], list(self.REFUSAL))
        for key in ("layout", "process"):
            self.assertEqual(S5L_MUX_XOR[key], T1_FIXTURE[key], key)
        self.assertEqual([c["drive"] for c in S5L_MUX_XOR["cells"]], [1, 2, 1, 1, 1])
        self.assertEqual([[*c["outputs"]] for c in S5L_MUX_XOR["cells"]], [["X"], ["X"], ["X"], ["Y"], ["X"]])
        self.assertEqual([c["outputs"]["Y"] for c in S5L_MUX_XOR["cells"] if "Y" in c["outputs"]], ["!(A^B)"])
        self.assertEqual([c["family"] for c in S5L_MUX_XOR["cells"]], ["mux2", "mux2", "mux4", "xnor2", "xor2"])

    def test_every_cell_refuses_at_every_track_setting(self):
        proc, lay = S5L_MUX_XOR["process"], S5L_MUX_XOR["layout"]
        for name, (nets, need, past) in self.REFUSAL.items():
            devs = gl.gn.build(self.cell(name), proc, gl.gn.contact_floor_nm(lay)).devices
            pairings = list(gl.order_strips([d for d in devs if d[0] == "n"], [d for d in devs if d[0] == "p"]))
            for tracks in (1, 2, 3, 4, 5):
                with (self.subTest(cell=name, tracks=tracks), self.ordinary_pairings(name),
                      patch.object(gl, "order_strips", return_value=pairings)):
                    if past is not None and tracks == 5:
                        assert_place_error(self, self.cfg(name, tracks), name, past)
                        continue
                    msg = assert_place_error(self, self.cfg(name, tracks), name,
                                             f"need {need} channel tracks, config allows {tracks}",
                                             cli=tracks == 1)
                    self.assertIn(f"nets {nets} need {need}", msg)

    def test_the_network_alone_is_the_aoi22_shape_that_places(self):
        """Without its inverters each cell is the two-series-chains network
        PR #458 routes with one track: `_two_series_chains` accepts it."""
        vss, vdd = S5L_MUX_XOR["process"]["vss_net"], S5L_MUX_XOR["process"]["vdd_net"]
        for name in self.CELLS:
            with self.subTest(cell=name):
                net_n, net_p, in_n, in_p, out_n, out_p = self.parts(self.cell(name))
                self.assertEqual((len(net_n), len(net_p)), (4, 4))
                self.assertIsNotNone(gl._two_series_chains(net_n, net_p, vss, vdd))
                signal, chains = gl._two_chains(net_n, vss, vdd)
                inputs, outputs = self.INVERTERS[name]
                self.assertEqual(signal, "X_i" if outputs else "Y")
                self.assertEqual([(net_n[a][2], net_n[b][2], j) for a, b, j in chains], self.CHAINS[name])
                self.assertEqual(sorted((d[1], d[2]) for d in in_n), sorted(inputs))
                self.assertEqual(sorted((d[1], d[2]) for d in in_p), sorted(inputs))
                self.assertEqual(sorted((d[1], d[2]) for d in out_n), sorted(outputs))
                self.assertEqual(sorted((d[1], d[2]) for d in out_p), sorted(outputs))

    # cell -> (how many ordered pairings the packer lays on each number of lane
    # heights, when neither the track budget nor the channel height limits it)
    FEWEST_HEIGHTS = {"s5l_mux2_1": Counter({3: 10, 4: 6}), "s5l_mux2_2": Counter({3: 8, 4: 8})}

    def test_with_its_inverters_no_ordered_mux2_pairing_packs_under_three_lane_heights(self):
        """The two-lane arrangement is not a pad placement away in a pairing
        the generator already orders. `layout_cell` reports its first
        pairing's diagnostic, so `need 5 channel tracks` says nothing about
        the other fifteen. Drawn one by one with `allow_shared=True`, which
        lets nets of disjoint spans share a height (`_shared_tracks`), every
        pairing `order_strips` yields for a MUX2 cell fails the track fit at
        settings 1, 3 and 5, and every one routes the same five nets: both
        NMOS junctions, the PMOS junction, `S_b` and `X_i`. Asked without the
        channel's height limit, the packer lays them on three heights at
        fewest (`FEWEST_HEIGHTS`), with the PMOS junction alone on its height
        in every pairing. The network places alone because
        `_two_series_chains` straps those junctions instead; this measures
        the generic pairings under the packer, not a strap plan."""
        real = gl._shared_tracks
        for name, fewest in self.FEWEST_HEIGHTS.items():
            cfg = self.cfg(name, 5)
            proc, lay = S5L_MUX_XOR["process"], cfg["layout"]
            cell = self.cell(name)
            built = gl.gn.build(cell, proc, gl.gn.contact_floor_nm(lay))
            ndevs = [d for d in built.devices if d[0] == "n"]
            pdevs = [d for d in built.devices if d[0] == "p"]
            pairings = list(gl.order_strips(ndevs, pdevs))
            for tracks in (1, 3, 5):
                with self.subTest(cell=name, tracks=tracks):
                    lay["channel_tracks"] = tracks
                    unpacked, heights, capacity = [], [], set()

                    def spy(need, driven, net_m1, track_base, gate_pad_y, lay_, R):
                        unpacked.append(tuple(need))
                        # heights that fit between the track floor and the gate
                        # pad row, whatever `channel_tracks` is configured to
                        step = R["m1_width_nm"] + R["m1_space_nm"]
                        capacity.add(sum(1 for t in range(len(need))
                                         if track_base + t * step + step <= gate_pad_y))
                        heights.append(real(need, driven, net_m1, track_base, 100 * gate_pad_y,
                                            {**lay_, "channel_tracks": len(need)}, R))
                        return real(need, driven, net_m1, track_base, gate_pad_y, lay_, R)

                    with patch.object(gl, "_shared_tracks", spy):
                        for pairing in pairings:
                            with self.assertRaises(gl._TrackFitError):
                                gl._layout_pairing(cell, proc, lay, ndevs, pdevs, pairing,
                                                   allow_shared=True)
                    self.assertEqual(len(pairings), 16)
                    self.assertEqual(len(unpacked), 16)
                    self.assertEqual(set(unpacked), {("n1", "n2", "n3", "S_b", "X_i")})
                    self.assertEqual(capacity, {1})
                    packed = Counter(len({y0 for y0, _ in h.values()}) for h in heights)
                    self.assertEqual(packed, fewest)
                    self.assertGreater(min(packed), max(capacity))
                    for h in heights:
                        self.assertEqual([n for n, (y0, _) in h.items() if y0 == h["n3"][0]], ["n3"])

    def test_each_input_inverter_loads_the_other_chain_than_its_input_drives(self):
        """The inverter sits between the chains when it is beside its load
        and the device that shares its gate; beside only one of them, its
        output needs a run of its own. An input inverter's fingers hold one
        contact row in each strip. The assertions below read only width and
        finger count, not orientation; the counted construction starts the
        fold on the rail, one central output island per strip, and the two
        outer islands of the opposite orientation are not counted."""
        vss = S5L_MUX_XOR["process"]["vss_net"]
        R = S5L_MUX_XOR["layout"]["rules"]
        for name in self.CELLS:
            with self.subTest(cell=name):
                parts = self.parts(self.cell(name))
                net_n = parts[0]
                chains = gl._two_chains(net_n, vss, S5L_MUX_XOR["process"]["vdd_net"])[1]
                chain_of = {net_n[i][2]: ci for ci, (a, b, _) in enumerate(chains) for i in (a, b)}
                for d in parts[2]:
                    self.assertEqual({chain_of[x[2]] for x in net_n if x[2] == d[1]}, {1 - chain_of[d[2]]})
                for d in (*parts[2], *parts[3]):
                    self.assertEqual(d[5] % 2, 0)
                    self.assertGreaterEqual(d[5], 2)
                    self.assertLess(d[4] // d[5], 2 * R["activ_enc_cont_nm"] + 2 * R["cont_nm"] + R["cont_space_nm"])

    def model(self, name):
        """(`blocks`, `chain_of`): the four chain devices by gate, the input
        inverters by output and gate, and the output inverter, if any."""
        parts = self.parts(self.cell(name))
        vss, vdd = S5L_MUX_XOR["process"]["vss_net"], S5L_MUX_XOR["process"]["vdd_net"]
        net_n = parts[0]
        chains = gl._two_chains(net_n, vss, vdd)[1]
        chain_of = {net_n[i][2]: ci for ci, (a, b, _) in enumerate(chains) for i in (a, b)}
        blocks = [("dev", g) for g in chain_of] + [("inv", d[1], d[2]) for d in parts[2]]
        return blocks + ([("out",)] if parts[4] else []), chain_of

    def lanes(self, name, order, gate_rule=True):
        """(crossing, lanes) of one arrangement `order`, or None when a
        chain's two devices are not side by side or, with `gate_rule`, when an
        input inverter is not beside the device that shares its gate. The
        stage output's run joins its chains (and the output inverter's gate);
        an inverter strictly between them crosses it; an inverter not beside
        its load adds a run to the nearest load. Lanes are counted at every
        boundary between blocks, where two runs of disjoint spans could
        share a height."""
        chain_of = self.model(name)[1]
        pos = {b: k for k, b in enumerate(order)}
        for ci in (0, 1):
            at = sorted(pos[b] for b in order if b[0] == "dev" and chain_of[b[1]] == ci)
            if at[1] - at[0] != 1:
                return None
        stage = [pos[b] for b in order if b[0] in ("dev", "out")]
        lo, hi = min(stage), max(stage)
        runs, crossing = [(lo, hi)], False
        for b in order:
            if b[0] != "inv":
                continue
            _, out, gate = b
            shared = [pos[x] for x in order if x[0] == "dev" and x[1] == gate]
            loads = [pos[x] for x in order if x[0] == "dev" and x[1] == out]
            if gate_rule and min(abs(pos[b] - p) for p in shared) != 1:
                return None
            crossing = crossing or lo < pos[b] < hi
            if min(abs(pos[b] - p) for p in loads) != 1:
                runs.append((min([pos[b]] + loads), max([pos[b]] + loads)))
        return crossing, max(sum(1 for a, z in runs if a <= k < z) for k in range(len(order) - 1))

    def test_no_arrangement_under_the_gate_rule_fits_one_channel_track(self):
        for name in self.CELLS:
            with self.subTest(cell=name):
                blocks, _ = self.model(name)
                found, free = Counter(), Counter()
                for order in itertools.permutations(blocks):
                    for gate_rule, into in ((True, found), (False, free)):
                        verdict = self.lanes(name, order, gate_rule)
                        if verdict is not None:
                            into[verdict] += 1
                self.assertEqual(found, self.BOUND[name][0])
                self.assertNotIn((False, 1), found)
                self.assertEqual(min(lanes for crossing, lanes in found if not crossing), self.BOUND[name][1])
                # Only an arrangement that splits an input gate reaches one lane without crossing.
                self.assertEqual([lanes for crossing, lanes in free if not crossing and lanes == 1], [1])

    def test_the_generator_refuses_the_split_input_gate(self):
        """The one-lane arrangements without a crossing put an input inverter
        away from the device that shares its gate; the generator refuses
        that pairing by name, before any routing."""
        proc, lay = S5L_MUX_XOR["process"], S5L_MUX_XOR["layout"]

        def strip(devs, kind, want):
            """`want` -- (gate, drain) pairs -- as the strip's order: the device of `kind` with that gate and drain, by its index among its kind, and the breaks that order needs (where a device does not start on the net its predecessor ends on)."""
            kind_devs = [x for x in devs if x[0] == kind]
            order = []
            for gate, drain in want:
                i, d = next((i, x) for i, x in enumerate(kind_devs) if x[2] == gate and x[1] == drain)
                order.append((i, d[1], d[3]))
            self.assertEqual(sorted(i for i, _, _ in order), list(range(len(kind_devs))))  # every device, once
            breaks = tuple(k for k in range(1, len(order)) if order[k][1] != gl._tail(order[:k], kind_devs))
            return order, breaks
        for name, want_n, want_p, split in (
                ("s5l_mux2_1", [("S", "S_b"), ("S_b", "X_i"), ("A0", "n1"), ("S", "X_i"), ("A1", "n2"), ("X_i", "X")],
                 [("S", "S_b"), ("S_b", "X_i"), ("A0", "X_i"), ("S", "n3"), ("A1", "n3"), ("X_i", "X")], "S"),
                ("s5l_xnor2_1", [("A", "A_b"), ("A_b", "Y"), ("B", "n2"), ("B_b", "n1"), ("A", "Y"), ("B", "B_b")],
                 [("A", "A_b"), ("A_b", "n3"), ("B", "n3"), ("B_b", "Y"), ("A", "Y"), ("B", "B_b")], "A")):
            with self.subTest(cell=name):
                devs = gl.gn.build(self.cell(name), proc, gl.gn.contact_floor_nm(lay)).devices
                (n_order, n_brk), (p_order, p_brk) = strip(devs, "n", want_n), strip(devs, "p", want_p)
                pairing = (n_order, n_brk, p_order, p_brk)
                with patch.object(gl, "order_strips", return_value=[pairing]), self.ordinary_pairings(name):
                    assert_place_error(self, self.cfg(name), name,
                                       f"gate net {split} drives the columns of devices that are not adjacent in the gate order")

    def test_the_tallest_devices_leave_room_for_two_wires_and_no_third(self):
        """Read from the drawn AOI22 cell, which has the family's 740 nm NMOS
        and 1120 nm PMOS fingers: beside its lowest PMOS contact row the
        channel takes two Metal1 wires and not a third, and beside a gate
        pad row, which is where the generator puts its pads, one."""
        cell = next(c for c in S5L_A22OI["cells"] if c["name"] == "s5l_a22oi_1")
        lay = S5L_A22OI["layout"]
        R, H = lay["rules"], lay["row_height_nm"]
        S, _, _ = gl.layout_cell(cell, S5L_A22OI["process"], lay)
        conts = [b[1:] for b in S.boxes if b[0] == "cont"]
        activ = [b[1:] for b in S.boxes if b[0] == "activ"]
        n_top = max(r[3] for r in activ if r[3] < H // 2)
        p_bottom = min(r[1] for r in activ if r[1] > H // 2)
        p_rows = sorted({r[1] for r in conts if r[1] >= p_bottom})  # the PMOS diffusion's, not the gate pads'
        self.assertEqual((n_top, p_bottom, p_rows[0]), (1090, 1910, 2050))
        step = R["m1_width_nm"] + R["m1_space_nm"]
        floor = n_top - R["activ_enc_cont_nm"] + R["m1_space_nm"]
        wires = [floor + k * step for k in range(3)]
        self.assertEqual([y for y in wires if y + R["m1_width_nm"] + R["m1_space_nm"] <= p_rows[0]], [1200, 1540])
        pad_y = p_bottom - R["poly_to_activ_nm"] - R["poly_enc_cont_nm"] - R["cont_nm"]
        self.assertEqual([y for y in wires if y + R["m1_width_nm"] + R["m1_space_nm"] <= pad_y], [1200])

    # The two-lane candidate of the "MUX2 gate-pad clearance" increment: the
    # blocks from left to right, each strip's devices as (gate, left net,
    # right net). The output inverter, the network gates `S_b`, `A0`, `A1`,
    # `S`, then the select inverter, whose fold starts on the rail.
    CANDIDATE = {"n": [("X_i", "X", "VSS"), ("S_b", "X_i", "n1"), ("A0", "n1", "VSS"), ("A1", "n2", "VSS"),
                       ("S", "X_i", "n2"), ("S", "VSS", "S_b")],
                 "p": [("X_i", "X", "VDD"), ("S_b", "X_i", "n3"), ("A0", "X_i", "n3"), ("A1", "n3", "VDD"),
                       ("S", "n3", "VDD"), ("S", "VDD", "S_b")]}
    CANDIDATE_BLOCKS = [("out",), ("dev", "S_b"), ("dev", "A0"), ("dev", "A1"), ("dev", "S"), ("inv", "S_b", "S")]

    def candidate(self, name="s5l_mux2_1"):
        """(cell, NMOS devices, PMOS devices, pairing, strap rows, stage
        output) of `CANDIDATE` on the drive-1 fixture entry, or on the MUX2
        entry `name`. The strap rows
        are the generator's own for the network alone (`_two_series_chains`
        through `_folded_stack`): the pin on each strip's rail-facing contact
        row, every junction on the channel-facing one."""
        proc, lay = S5L_MUX_XOR["process"], S5L_MUX_XOR["layout"]
        cell = self.cell(name)
        devs = gl.gn.build(cell, proc, gl.gn.contact_floor_nm(lay)).devices
        pairing, by_kind = [], {}
        for kind in "np":
            kind_devs = by_kind[kind] = [d for d in devs if d[0] == kind]
            order = [(next(i for i, d in enumerate(kind_devs) if d[2] == gate and {d[1], d[3]} == {left, right}),
                      left, right) for gate, left, right in self.CANDIDATE[kind]]
            self.assertEqual(sorted(i for i, _, _ in order), list(range(len(kind_devs))))  # every device, once
            pairing += [order, tuple(k for k in range(1, len(order))
                                     if order[k][1] != gl._tail(order[:k], kind_devs))]
        net_n, net_p = self.parts(cell)[:2]
        _, rows, signal = gl._folded_stack(net_n, net_p, proc)
        return cell, by_kind["n"], by_kind["p"], tuple(pairing), rows, signal

    def draw_candidate(self, tracks, lanes=None, name="s5l_mux2_1"):
        """Hand `candidate(name)` to `_layout_pairing`, shared heights allowed,
        and return (its refusal, what it had drawn and counted when it
        reached the track fit): the shapes below Metal1, each net's diffusion
        terminals, the nets it wants a track for, the track floor, the gate
        pad height and the lanes the packer answered with. The packer is the
        generator's own `_shared_tracks` unless `lanes`, a net -> (y0, y1)
        map, stands in for its answer, so the generator's own pad placer runs
        on heights the row does not configure. A refusal of the pad placer
        also leaves `metal1`, the (net, rectangle) list it checks a pad
        against: the generator's own `build_base_m1` on those lanes -- the
        straps, the rail drops, each net's terminals grown to its run -- and
        its rails, read from `_layout_pairing`'s frame where it refused."""
        cell, ndevs, pdevs, pairing, rows, signal = self.candidate(name)
        lay = {**S5L_MUX_XOR["layout"], "channel_tracks": tracks}
        seen = {}
        real = gl._shared_tracks

        class Recorder(gl.Shapes):
            def __init__(self):
                super().__init__()
                seen["shapes"] = self

        def packer(need, driven, net_m1, track_base, gate_pad_y, lay_, R):
            packed = real(need, driven, net_m1, track_base, gate_pad_y, lay_, R) if lanes is None else lanes
            seen.update(need=list(need), driven=set(driven), net_m1=net_m1, track_base=track_base,
                        gate_pad_y=gate_pad_y, packed=packed)
            return packed

        with patch.object(gl, "Shapes", Recorder), patch.object(gl, "_shared_tracks", packer):
            try:
                gl._layout_pairing(cell, S5L_MUX_XOR["process"], lay, ndevs, pdevs, pairing, allow_shared=True,
                                   strip_edges_by_net=rows, stack_signal=signal)
            except gl.PlaceError as refusal:
                # `assertRaises` clears the frames it catches, so catch here.
                tb, local = refusal.__traceback__, {}
                while tb is not None:
                    if tb.tb_frame.f_code is gl._layout_pairing.__code__:
                        local = tb.tb_frame.f_locals
                    tb = tb.tb_next
                if "rails" in local:  # past the track fit: the pad placer refused
                    seen["metal1"] = local["build_base_m1"](local["tracks"], {}) + local["rails"]
                return str(refusal), seen
        self.fail(f"_layout_pairing drew {name} where every caller expects a refusal")

    def test_the_strap_plan_in_the_named_order_is_the_two_lane_arrangement(self):
        """The plan PR #465 found missing, in the order the increment names:
        the network's junctions strapped as `_two_series_chains` straps them,
        with both inverters in the strips. The bound counts that order on two
        lanes without a crossing, and `_layout_pairing`, handed the plan,
        wants a track for two nets, `S_b` and `X_i`, where every pairing
        `order_strips` yields wants five. With shared heights allowed it
        gets through the track fit at every setting: the two nets' terminals
        do not overlap along the row, so its packer puts both on the one
        height the channel holds, the floor lane. It refuses at gate access
        instead, at `S_b`'s riser, and never has the two lanes apart."""
        self.assertEqual(sorted(self.CANDIDATE_BLOCKS), sorted(self.model("s5l_mux2_1")[0]))
        self.assertEqual(self.lanes("s5l_mux2_1", self.CANDIDATE_BLOCKS), (False, 2))
        for kind in "np":
            self.assertEqual([gate for gate, _, _ in self.CANDIDATE[kind]], ["X_i", "S_b", "A0", "A1", "S", "S"])
        cell, _, _, (_, nbrk, _, pbrk), rows, signal = self.candidate()
        self.assertEqual((nbrk, pbrk), ((1, 2, 3, 4, 5), (1, 3, 5)))
        self.assertEqual(signal, "X_i")
        # Each network device keeps the fold `_two_series_chains` gives it;
        # the second chain's two devices swap places, which puts `S` beside
        # the inverter that shares its gate.
        net_n, net_p = self.parts(cell)[:2]
        plan_n, _, plan_p, _ = gl._folded_stack(net_n, net_p, S5L_MUX_XOR["process"])[0]
        for kind, devs, plan in (("n", net_n, plan_n), ("p", net_p, plan_p)):
            self.assertEqual([(devs[i][2], left, right) for i, left, right in plan],
                             [self.CANDIDATE[kind][k] for k in (1, 2, 4, 3)])
        self.assertEqual(rows, {"n": {"X_i": False, "n1": True, "n2": True, "VSS": False},
                                "p": {"X_i": False, "n3": True, "VDD": False}})
        R = S5L_MUX_XOR["layout"]["rules"]
        for tracks in (1, 2, 3):
            with self.subTest(tracks=tracks):
                msg, seen = self.draw_candidate(tracks)
                self.assertEqual((seen["need"], seen["driven"]), (["S_b", "X_i"], {"S_b", "X_i"}))
                # One height fits under the pad row, and the packer gives it
                # to both: `S_b`'s terminals, in the select inverter's drain
                # column, are 1520 nm right of `X_i`'s last.
                self.assertEqual(gl._channel_capacity(seen["track_base"], seen["gate_pad_y"], R), 1)
                span = {net: (min(r[0] for r, _ in seen["net_m1"][net]), max(r[2] for r, _ in seen["net_m1"][net]))
                        for net in seen["need"]}
                self.assertEqual(span, {"S_b": (10840, 11000), "X_i": (2020, 9320)})
                self.assertEqual(seen["packed"], {"S_b": (1200, 1360), "X_i": (1200, 1360)})
                self.assertEqual(msg, "no Metal1-clean riser from the track of internal net S_b up to its gate pad "
                                      "(neighbouring stubs/tracks in the way)")

    def test_the_s_b_gate_contact_in_the_break_is_closed_off_by_the_stage_output_bar(self):
        """The increment's one candidate: the `S_b` gate contact in the break
        between the output inverter and the `S_b` network gate, `X_i` on the
        floor lane and `S_b` on the lane at pad height. Finger positions,
        diffusion contacts, strap ends and rail drops are read from what
        `_layout_pairing` draws for `candidate()`; the contact is the gap pad
        `_input_inverter` puts in such a break, and each wire is the
        track `driven_route` and `build_base_m1` would draw on its lane.

        The contact places with legal spacing. Its wire does not reach it:
        `S_b` is driven from the select inverter, right of the network, and
        both ends of `X_i`'s straps rise in the network's first node column,
        so `X_i`'s Metal1 there runs from the NMOS rail-facing contact row to
        the PMOS one, whichever lane its run takes. `S_b`'s wire overlaps
        that bar, and no Metal1 passes it below or above. This is a clearance
        check of one drawn span, not DRC, and not a verdict on a pad on the
        `S_b` gate's own stripes, right of the bar."""
        proc, lay = S5L_MUX_XOR["process"], S5L_MUX_XOR["layout"]
        R, H, grid = lay["rules"], lay["row_height_nm"], proc["grid_nm"]
        vss, vdd = proc["vss_net"], proc["vdd_net"]
        mw, space, cont, rail = R["m1_width_nm"], R["m1_space_nm"], R["cont_nm"], R["rail_width_nm"]
        refusal, seen = self.draw_candidate(1)
        # No earlier obstruction: the straps place and the track fit passes,
        # both nets on the floor lane. The generator's refusal is `S_b`'s
        # riser on that shared lane, and it draws no Metal1 before it.
        self.assertEqual(refusal, "no Metal1-clean riser from the track of internal net S_b up to its gate pad "
                                  "(neighbouring stubs/tracks in the way)")
        boxes, ends = seen["shapes"].boxes, seen["net_m1"]
        self.assertFalse([b for b in boxes if b[0] == "metal1"])

        # Finger positions: the full-height poly stripes of the output
        # inverter's one finger and of the `S_b` gate's two.
        stripes = sorted({(b[1], b[3]) for b in boxes if b[0] == "gatpoly" and b[4] - b[2] > H // 2})
        out_gate, sb_first, sb_second = stripes[:3]
        self.assertEqual(stripes[:3], [(565, 695), (2245, 2375), (2665, 2795)])
        # Rail drops and strap ends bounding the break, as Metal1 landings.
        drops = sorted(r for net in (vss, vdd) for r, _ in ends[net] if r[2] < sb_first[0])
        self.assertEqual(drops, [(760, -220, 920, 630), (760, 2730, 920, 3580)])
        strap_end = {side: r for r, side in ends["X_i"] if r[2] < sb_first[0]}
        self.assertEqual(strap_end, {"below": (2020, 470, 2180, 630), "above": (2020, 2730, 2180, 2890)})
        self.assertEqual([r for r, _ in ends["X"]], [(340, 470, 500, 970), (340, 2050, 500, 2890)])
        self.assertEqual([r for r, _ in ends["S_b"]], [(10840, 455, 11000, 615), (10840, 2670, 11000, 2830)])
        # Why the lane the packer shares fails: the `S_b` gate lies inside
        # `X_i`'s span and `S_b`'s terminals right of it, so a floor track
        # from them to a pad on the gate's stripes lies on `X_i`'s run.
        x_span = (min(r[0] for r, _ in ends["X_i"]), max(r[2] for r, _ in ends["X_i"]))
        self.assertTrue(x_span[0] < sb_first[0] < sb_second[1] < x_span[1] < ends["S_b"][0][0][0])
        # Diffusion contacts between the output inverter's gate and the `S_b`
        # gate's second finger: the two rail drops, `X_i`'s two strap ends,
        # and the first contact of each strip's junction strap (`n1`, `n3`),
        # 260 nm right of the strap ends. No junction strap enters the break.
        activ = [b[1:] for b in boxes if b[0] == "activ"]
        device = sorted(b[1:] for b in boxes if b[0] == "cont" and lay["n_diff_y0_nm"] <= b[2]
                        and b[4] <= H - lay["p_diff_top_margin_nm"] and out_gate[1] < b[1] and b[3] < sb_second[0])
        self.assertEqual(device, [(760, 470, 920, 630), (760, 2730, 920, 2890), (2020, 470, 2180, 630),
                                  (2020, 2730, 2180, 2890), (2440, 810, 2600, 970), (2440, 2050, 2600, 2210)])
        for c in device:
            self.assertTrue(any(a[0] + R["activ_enc_cont_nm"] <= c[0] and c[2] <= a[2] - R["activ_enc_cont_nm"]
                                and a[1] + R["activ_enc_cont_nm"] <= c[1] and c[3] <= a[3] - R["activ_enc_cont_nm"]
                                for a in activ), c)
        n_top = max(a[3] for a in activ if a[1] == lay["n_diff_y0_nm"])
        p_bottom = min(a[1] for a in activ if a[3] == H - lay["p_diff_top_margin_nm"])
        self.assertEqual((n_top, p_bottom), (1090, 1910))

        # The lanes: `X_i` on the track floor, `S_b` at pad height.
        floor = (seen["track_base"], seen["track_base"] + mw)
        high = (seen["gate_pad_y"], seen["gate_pad_y"] + mw)
        self.assertEqual((floor, high), ((1200, 1360), (1610, 1770)))
        # The `S_b` gate contact in the break: the gap pad, its poly drawn
        # out from the gate's first finger.
        left_x, right_x = ((r[0] + r[2]) // 2 for r in (drops[0], strap_end["below"]))
        cx = (left_x + right_x) // 2 // grid * grid
        pad_enc = R["poly_enc_cont_nm"]
        cut = (cx - cont // 2, high[0], cx + cont // 2, high[0] + cont)
        tab = (cut[0] - pad_enc, cut[1] - pad_enc, sb_first[1], cut[3] + pad_enc)
        self.assertEqual((left_x, right_x, cx), (840, 2100, 1470))
        self.assertEqual((cut, tab), ((1390, 1610, 1550, 1770), (1320, 1540, 2375, 1840)))
        # `X_i`'s own pad, beside the output inverter's finger, and its run.
        x_cx = (out_gate[0] + out_gate[1]) // 2 + pad_enc + cont // 2
        x_cut = (x_cx - cont // 2, high[0], x_cx + cont // 2, high[0] + cont)
        x_tab = (out_gate[0], x_cut[1] - pad_enc, x_cut[2] + pad_enc, x_cut[3] + pad_enc)
        x_riser = (x_cut[0], floor[0], x_cut[2], x_cut[3])
        x_run = (x_cut[0], floor[0], max(r[2] for r, _ in ends["X_i"]), floor[1])
        self.assertEqual((x_cut, x_tab, x_run),
                         ((700, 1610, 860, 1770), (565, 1540, 930, 1840), (700, 1200, 9320, 1360)))
        # The bar: each strap end grown to the run, as `build_base_m1` grows it.
        below, above = strap_end["below"], strap_end["above"]
        bar_n = (below[0], below[1], below[2], max(below[3], floor[1]))
        bar_p = (above[0], min(above[1], floor[0]), above[2], above[3])
        self.assertEqual((bar_n, bar_p), ((2020, 470, 2180, 1360), (2020, 1200, 2180, 2890)))
        # `S_b`'s wire: from the pad's landing to its driver's column.
        s_run = (cut[0], high[0], max(r[2] for r, _ in ends["S_b"]), high[1])
        self.assertEqual(s_run, (1390, 1610, 11000, 1770))
        x_bar = (ends["X"][0][0][0], ends["X"][0][0][1], ends["X"][0][0][2], ends["X"][1][0][3])

        # The same shapes in cells the generator draws on this row: the gap
        # pad in `s5l_nand2b_1`, the output inverter's pad and the bar in
        # `s5l_a21o_1`, whose first columns hold the same blocks.
        for fixture in (S5L_NAND2B_NOR2B, S5L_A21O):
            self.assertEqual((fixture["layout"], fixture["process"]), (lay, proc))
        nand2b = gl.layout_cell(cell_named("s5l_nand2b_1", S5L_NAND2B_NOR2B["cells"]), proc, lay)[0].boxes
        a21o = gl.layout_cell(cell_named("s5l_a21o_1", S5L_A21O["cells"]), proc, lay)[0].boxes
        for shape in (("gatpoly", *tab), ("cont", *cut)):
            self.assertIn(shape, nand2b)
        for shape in (("gatpoly", *x_tab), ("cont", *x_cut), ("metal1", *x_riser), ("metal1", *bar_n),
                      ("metal1", *bar_p), ("metal1", *x_bar), ("metal1", *drops[0]), ("metal1", *drops[1])):
            self.assertIn(shape, a21o)

        def close(metal):
            """Pairs of different nets nearer than m1_space, by the
            generator's own predicate, with their x and y gaps; a negative
            gap is an overlap."""
            return [(na, a, nb, b, max(a[0], b[0]) - min(a[2], b[2]), max(a[1], b[1]) - min(a[3], b[3]))
                    for i, (na, a) in enumerate(metal) for nb, b in metal[i + 1:]
                    if na != nb and gl._overlap_or_close(a, b, space)]

        fixed = [(vss, drops[0]), (vdd, drops[1]), ("X", x_bar), ("X_i", x_riser), ("X_i", x_run),
                 ("X_i", bar_n), ("X_i", bar_p)]
        # The contact places: its landing is 250 nm above `X_i`'s run and
        # 470 nm left of the bar, its poly 390 nm from the other pad, 290 nm
        # from the next stripe and poly_to_activ under the PMOS diffusion.
        self.assertEqual(close(fixed + [("S_b", cut)]), [])
        self.assertEqual((cut[1] - x_run[3], bar_p[0] - cut[2]), (250, 470))
        other_poly = [b[1:] for b in boxes if b[0] == "gatpoly" and (b[1], b[3]) != sb_first] + [x_tab]
        self.assertFalse([p for p in other_poly if gl._overlap_or_close(tab, p, R["poly_space_nm"])])
        self.assertEqual((tab[0] - x_tab[2], sb_second[0] - tab[2]), (390, 290))
        self.assertFalse([a for a in activ if gl._overlap_or_close(tab, a, R["poly_to_activ_nm"])])
        self.assertEqual((tab[1] - n_top, p_bottom - tab[3], R["poly_to_activ_nm"]), (450, 70, 70))
        other_cuts = [b[1:] for b in boxes if b[0] == "cont"] + [x_cut]
        self.assertFalse([c for c in other_cuts if gl._overlap_or_close(cut, c, R["cont_space_nm"])])
        self.assertEqual((cut[0] - tab[0], tab[3] - cut[3]), (pad_enc, pad_enc))
        self.assertTrue(tab[0] < sb_first[0] and tab[2] == sb_first[1])  # one poly with the gate's first finger
        # The wire does not: it overlaps the PMOS half of `X_i`'s bar by a
        # full wire width in both directions, where m1_space asks for 180 nm.
        self.assertEqual(close(fixed + [("S_b", s_run)]), [("X_i", bar_p, "S_b", s_run, -160, -160)])
        self.assertEqual((space, mw), (180, 160))
        # On its lane `S_b`'s Metal1 comes no nearer than m1_space right of
        # the bar, 810 nm short of the landing.
        self.assertEqual((bar_p[2] + space, bar_p[2] + space - cut[2]), (2360, 810))
        # Either lane for `X_i` leaves the same bar, and no wire passes it:
        # 250 nm to each rail, where a wire and its two spaces take 520 nm.
        for lane in (floor, high):
            self.assertLessEqual(min(above[1], lane[0]), max(below[3], lane[1]))
        self.assertEqual((bar_n[1], bar_p[3]), (470, 2890))
        self.assertEqual((bar_n[1] - rail // 2, H - rail // 2 - bar_p[3], space + mw + space), (250, 250, 520))

    def test_handed_two_lanes_the_pad_placer_stops_at_the_first_input_gate(self):
        """What the generator's own placer does with the plan on two lanes,
        which its packer does not give it: `draw_candidate`'s `lanes` stand
        in for the packer's answer. It places driven gates first, on their
        own stripes, then the inputs in gate order. With `X_i` on the floor
        and `S_b` at pad height it places both driven pads and names `A0`: an
        input pad sits at pad height, under `S_b`'s wire. Swapped, `S_b`'s
        floor wire meets `X_i`'s risers and it names `S_b`. Neither draws a
        cell."""
        seen = self.draw_candidate(2)[1]
        mw = S5L_MUX_XOR["layout"]["rules"]["m1_width_nm"]
        floor = (seen["track_base"], seen["track_base"] + mw)
        high = (seen["gate_pad_y"], seen["gate_pad_y"] + mw)
        self.assertEqual(set(seen["packed"].values()), {floor})  # the packer's own answer: one lane
        for lanes, refusal in (
                ({"X_i": floor, "S_b": high}, "no Metal1-clean spot for the gate contact of A0 on a grid point "
                                              "(neighbouring stubs/tracks in the way)"),
                ({"S_b": floor, "X_i": high}, "no Metal1-clean riser from the track of internal net S_b up to its "
                                              "gate pad (neighbouring stubs/tracks in the way)")):
            with self.subTest(lanes=lanes):
                msg, handed = self.draw_candidate(2, lanes)
                self.assertEqual((msg, handed["packed"]), (refusal, lanes))

    def two_lane_plan(self):
        """`candidate()` as `_layout_pairing` had it when the pad placer
        refused at `A0`, handed `X_i` on the track floor and `S_b` at pad
        height: (the two lanes, the boxes below Metal1, the Metal1 as (net,
        rectangle), each gate's stripes). The Metal1 is the generator's own,
        the list its pad placer checks a pad against (`draw_candidate`'s
        `metal1`): the straps, the rail drops, the pin's bar, each lane's
        terminals grown to its run, and the rails. A junction's strap joins
        its net's contacts across the diffusion breaks of its chain, so it is
        read from the generator and not rebuilt here."""
        proc, lay = S5L_MUX_XOR["process"], S5L_MUX_XOR["layout"]
        H, mw = lay["row_height_nm"], lay["rules"]["m1_width_nm"]
        seen = self.draw_candidate(2)[1]
        lanes = {"X_i": (seen["track_base"], seen["track_base"] + mw),
                 "S_b": (seen["gate_pad_y"], seen["gate_pad_y"] + mw)}
        refusal, seen = self.draw_candidate(2, lanes)
        self.assertEqual(refusal, "no Metal1-clean spot for the gate contact of A0 on a grid point "
                                  "(neighbouring stubs/tracks in the way)")
        boxes, metal = seen["shapes"].boxes, seen["metal1"]
        self.assertEqual(sorted({net for net, _ in metal}),
                         sorted(["S_b", proc["vdd_net"], proc["vss_net"], "X", "X_i", "n1", "n2", "n3"]))
        _, ndevs, _, pairing, _, _ = self.candidate()
        gates = [ndevs[i][2] for i, _, _ in pairing[0] for _ in range(ndevs[i][5])]
        stripes = sorted({(b[1], b[3]) for b in boxes if b[0] == "gatpoly" and b[4] - b[2] > H // 2})
        self.assertEqual(len(gates), len(stripes))
        by_gate = defaultdict(list)
        for gate, stripe in zip(gates, stripes):
            by_gate[gate].append(stripe)
        return lanes, boxes, metal, dict(by_gate)

    def test_on_two_lanes_the_inputs_have_no_site_on_their_stripes_and_one_break_serves_one_of_them(self):
        """The two questions PR #476 left open, on the same candidate with
        `X_i` on the track floor and `S_b` at pad height. Every site is
        checked with the generator's own predicate against poly_space,
        poly_to_activ, cont_space and m1_space, as `place_gates` checks a
        pad, and against the generator's own Metal1 for those lanes, its
        straps included; poly of one gate may merge, and may not come nearer
        than poly_space to a stripe it does not touch.

        A pad on the `S_b` gate's own stripes, right of `X_i`'s bar: none on
        the first finger, the pad astride the second one is legal, and
        `S_b`'s wire leaves it on the lane at pad height.

        The input pads: both lanes pass every finger of `A0` and `A1`, 250 nm
        apart, so no pad on those stripes is Metal1-clean at any height from
        the floor pad to the pad row. Below the lanes the NMOS strip parts at
        every block, three pitches wide. The straps of the junctions `n1` and
        `n2` each cross the break inside their chain, on the one grid row
        between the rail and the floor lane. So a contact on a routing-grid
        point, on poly drawn up from the gate's own finger bridge, is legal
        for `A0` and for `A1` only in the break between the two chains: the
        same two grid points for both. Together no pair of them is legal. On
        one point the contacts coincide; on the two, a pitch apart, the pads
        leave 120 nm where poly_space asks for 180 nm. This contact serves
        one of the two inputs, and the other is left with none of the sites
        measured here. `S` keeps a pad on the select inverter's last finger,
        right of where `S_b`'s wire ends. So four of the five gate nets have
        a site together, not five. This is a clearance check of rectangles,
        not DRC or LVS; the generator draws no pad below the channel, and
        nothing is drawn."""
        proc, lay = S5L_MUX_XOR["process"], S5L_MUX_XOR["layout"]
        R, H, P, grid = lay["rules"], lay["row_height_nm"], lay["gate_pitch_nm"], proc["grid_nm"]
        mw, space, cont, pw = R["m1_width_nm"], R["m1_space_nm"], R["cont_nm"], R["poly_width_nm"]
        enc = R["poly_enc_cont_nm"]
        pad_half = enc + cont // 2
        lanes, boxes, metal, by_gate = self.two_lane_plan()
        floor, high = lanes["X_i"], lanes["S_b"]
        self.assertEqual((floor, high), ((1200, 1360), (1610, 1770)))
        self.assertEqual(by_gate, {"X_i": [(565, 695)], "S_b": [(2245, 2375), (2665, 2795)],
                                   "A0": [(4345, 4475), (4765, 4895)], "A1": [(6445, 6575), (6865, 6995)],
                                   "S": [(8545, 8675), (8965, 9095), (10645, 10775), (11065, 11195)]})
        poly = [b[1:] for b in boxes if b[0] == "gatpoly"]
        conts = [b[1:] for b in boxes if b[0] == "cont"]
        activ = [b[1:] for b in boxes if b[0] == "activ"]
        placed = []  # (gate, contact, its poly rectangles, its Metal1 rectangles)

        def broken(gate, cut, polys, pieces, among=None):
            """The rules a contact site of `gate` breaks against what is
            drawn and against the sites `among`: those placed so far, unless
            given."""
            among = placed if among is None else among
            x0, x1 = by_gate[gate][0][0], by_gate[gate][-1][1]
            drawn = [(o, x0 <= o[0] and o[2] <= x1) for o in poly]
            drawn += [(o, g == gate) for g, _, ps, _ in among for o in ps]
            other_m1 = [r for net, r in metal if net != gate] + [r for g, _, _, ms in among if g != gate for r in ms]
            why = set()
            if any(gl._overlap_or_close(p, o, R["poly_space_nm"]) and not (mine and gl._overlap_or_close(p, o, 0))
                   for p in polys for o, mine in drawn):
                why.add("poly_space")
            if any(gl._overlap_or_close(p, a, R["poly_to_activ_nm"]) for p in polys for a in activ):
                why.add("poly_to_activ")
            if any(gl._overlap_or_close(cut, c, R["cont_space_nm"]) for c in conts + [c for _, c, _, _ in among]):
                why.add("cont_space")
            if any(gl._overlap_or_close(m, r, space) for m in pieces for r in other_m1):
                why.add("m1_space")
            return why

        def stripe_pad(stripe, cx, py):
            """`place_gates`'s pad on a stripe: its contact and its poly."""
            return ((cx - cont // 2, py, cx + cont // 2, py + cont),
                    (min(cx - pad_half, stripe[0]), py - enc, max(cx + pad_half, stripe[1]), py + cont + enc))

        def candidates(stripe):
            """The contact centres `place_gates` tries on a stripe: astride
            it on the grid, and beside it on either flank, nearest first."""
            gx, straddle = (stripe[0] + stripe[1]) // 2, pad_half - pw // 2
            xs = set(range(-(-(gx - straddle) // grid) * grid, (gx + straddle) // grid * grid + 1, grid))
            return sorted(xs | {gx - pad_half, gx + pad_half}, key=lambda x: (abs(x - gx), x))

        # `X_i`: the pad beside the output inverter's finger and its riser to
        # the floor run, the rectangles `s5l_a21o_1` draws (PR #476).
        x_cut, x_poly = stripe_pad(by_gate["X_i"][0], sum(by_gate["X_i"][0]) // 2 + pad_half, high[0])
        x_run = (x_cut[0], floor[0], max(r[2] for net, r in metal if net == "X_i"), floor[1])
        x_m1 = [x_cut, (x_cut[0], floor[0], x_cut[2], x_cut[3]), x_run]
        self.assertEqual((x_cut, x_poly, x_run), ((700, 1610, 860, 1770), (565, 1540, 930, 1840), (700, 1200, 9320, 1360)))
        self.assertEqual(broken("X_i", x_cut, [x_poly], x_m1), set())
        placed.append(("X_i", x_cut, [x_poly], x_m1))

        # `S_b` on its own stripes. Its wire is its lane, grown from the
        # select inverter's drain column to the landing, as `driven_route`
        # grows a track that covers the contact.
        s_end = max(r[2] for net, r in metal if net == "S_b")
        bar = next(r for net, r in metal if net == "X_i" and r[1] == floor[0] and r[3] > high[1])
        self.assertEqual((s_end, bar), (11000, (2020, 1200, 2180, 2890)))

        def s_b_site(stripe, cx):
            cut, pad = stripe_pad(stripe, cx, high[0])
            return cut, pad, (cut[0], high[0], s_end, high[1])
        first, second = by_gate["S_b"]
        why_first = {cx: broken("S_b", cut, [pad], [wire])
                     for cx in candidates(first) for cut, pad, wire in [s_b_site(first, cx)]}
        # Astride the first finger the landing is within m1_space of the bar;
        # beside it, clear of the bar, the pad's poly is 55 nm from the
        # second finger.
        self.assertTrue(all(why_first.values()))
        self.assertEqual(why_first[sum(first) // 2 + pad_half], {"poly_space"})
        self.assertEqual({cx for cx, why in why_first.items() if "m1_space" not in why}, {sum(first) // 2 + pad_half})
        self.assertEqual(second[0] - (sum(first) // 2 + 2 * pad_half), 55)
        s_cx = candidates(second)[0]
        s_cut, s_poly, s_wire = s_b_site(second, s_cx)
        self.assertEqual((s_cx, s_cut, s_poly, s_wire),
                         (2730, (2650, 1610, 2810, 1770), (2580, 1540, 2880, 1840), (2650, 1610, 11000, 1770)))
        self.assertEqual(broken("S_b", s_cut, [s_poly], [s_wire]), set())
        self.assertEqual((s_wire[0] - bar[2], s_wire[1] - x_run[3], s_poly[0] - first[1]), (470, 250, 205))
        placed.append(("S_b", s_cut, [s_poly], [s_wire]))

        # The input pads on their own stripes: no site for `A0` or `A1` at
        # any height. Both wires pass all four fingers, and the 250 nm
        # between them is less than a landing with its two spaces.
        low_pad_y = -(-(max(a[3] for a in activ if a[1] == lay["n_diff_y0_nm"])
                        + R["poly_to_activ_nm"] + enc) // grid) * grid
        self.assertEqual((low_pad_y, high[0] - floor[1], space + cont + space), (1230, 250, 520))
        for gate in ("A0", "A1"):
            tried = [broken(gate, cut, [pad], [cut]) for stripe in by_gate[gate] for cx in candidates(stripe)
                     for py in range(low_pad_y, high[0] + 1, grid) for cut, pad in [stripe_pad(stripe, cx, py)]]
            self.assertEqual(len(tried), 2 * 37 * 77)
            self.assertTrue(all("m1_space" in why for why in tried), gate)
            for stripe in by_gate[gate]:
                self.assertTrue(max(x_run[0], s_wire[0]) < stripe[0] - pad_half
                                and stripe[1] + pad_half < min(x_run[2], s_wire[2]))

        # The NMOS strip's breaks, and a contact in one: on a routing-grid
        # point, its poly a pad-wide stem up from the gate's finger bridge,
        # which is drawn out under the gate's own diffusion to meet it.
        n_islands = sorted(a for a in activ if a[1] == lay["n_diff_y0_nm"])
        breaks = [(a[2], b[0]) for a, b in zip(n_islands, n_islands[1:])]
        self.assertEqual(breaks, [(990, 1950), (3090, 4050), (5190, 6150), (7290, 8250), (9390, 10350)])
        # Three gate pitches from the last node column before a break to the first one after it.
        self.assertEqual({x1 - x0 + cont + 2 * R["activ_enc_cont_nm"] for x0, x1 in breaks}, {3 * P})
        bridge = {gate: next(p for p in poly if (p[0], p[2], p[3] - p[1]) == (fingers[0][0], fingers[-1][1], pw))
                  for gate, fingers in by_gate.items() if len(fingers) > 1}
        self.assertEqual({(b[1], b[3]) for b in bridge.values()}, {(150, 280)})

        def break_pad(gate, gx, gy):
            cut = (gx - cont // 2, gy - cont // 2, gx + cont // 2, gy + cont // 2)
            b = bridge[gate]
            stem = (gx - pad_half, b[1], gx + pad_half, cut[3] + enc)
            return cut, [stem, (min(stem[0], b[0]), b[1], max(stem[2], b[2]), b[3])]

        def break_sites(gate, among=None):
            return [(gx, gy) for x0, x1 in breaks for gx in range(-(-x0 // P) * P, x1 + 1, P)
                    for gy in range(P, H // 2, P)
                    for cut, polys in [break_pad(gate, gx, gy)] if not broken(gate, cut, polys, [cut], among)]
        # The junction straps, the generator's own. Each joins its net's
        # contacts on the strip's channel-facing row across the break inside
        # its chain: `n1` from the `S_b` gate to `A0`, `n2` from `A1` to `S`.
        # That row holds the one grid row between the rail and the floor
        # lane, so under a strap a landing on it overlaps the strap: in the
        # break left of `A0`'s gate, and in the one right of `A1`'s, which is
        # also the one left of `S`'s network gate.
        straps = [(net, r) for net, r in metal if net in ("n1", "n2")]
        self.assertEqual(straps, [("n1", (2440, 810, 5120, 970)), ("n2", (6220, 810, 8900, 970))])
        (_, n1), (_, n2) = straps
        self.assertEqual([[k for k, (x0, x1) in enumerate(breaks) if r[0] < x0 and x1 < r[2]] for r in (n1, n2)],
                         [[1], [3]])
        for gate, strap, columns in (("A0", n1, (3360, 3780)), ("A1", n2, (7560, 7980)), ("S", n2, (7560, 7980))):
            for gx in columns:
                with self.subTest(gate=gate, gx=gx):
                    cut, polys = break_pad(gate, gx, 2 * P)
                    self.assertEqual(broken(gate, cut, polys, [cut]), {"m1_space"})
                    self.assertEqual((min(cut[2], strap[2]) - max(cut[0], strap[0]),
                                      min(cut[3], strap[3]) - max(cut[1], strap[1])), (160, 110))
        # Legal for either input only in the break between the two chains,
        # which no strap crosses, on that row: the same two grid points for
        # both. (`S`'s bridge already crosses the break before the select
        # inverter, where `X_i`'s run has ended and a channel-height row is
        # clear too.)
        sites = [(5460, 840), (5880, 840)]
        self.assertEqual((break_sites("A0"), break_sites("A1")), (sites, sites))
        self.assertEqual(break_sites("S"), [(9660, 840), (9660, 1260), (10080, 840), (10080, 1260)])
        in_break = {}
        for gate, point, cut, stem, arm in (
                ("A0", sites[0], (5380, 760, 5540, 920), (5310, 150, 5610, 990), (4345, 150, 5610, 280)),
                ("A0", sites[1], (5800, 760, 5960, 920), (5730, 150, 6030, 990), (4345, 150, 6030, 280)),
                ("A1", sites[0], (5380, 760, 5540, 920), (5310, 150, 5610, 990), (5310, 150, 6995, 280)),
                ("A1", sites[1], (5800, 760, 5960, 920), (5730, 150, 6030, 990), (5730, 150, 6995, 280))):
            with self.subTest(gate=gate, point=point):
                self.assertEqual(break_pad(gate, *point), (cut, [stem, arm]))
                self.assertEqual(broken(gate, cut, [stem, arm], [cut]), set())
                self.assertEqual((point[0] % P, point[1] % P), (0, 0))
                # Landing: over the rail, under `X_i`'s run, between the two
                # straps. Poly: between the two gates' diffusions, and the
                # bridge's own 70 nm under its gate's.
                left = point == sites[0]
                self.assertEqual((cut[1] - R["rail_width_nm"] // 2, floor[0] - cut[3]), (540, 280))
                self.assertEqual((cut[0] - n1[2], n2[0] - cut[2]), (260, 680) if left else (680, 260))
                self.assertEqual((stem[0] - breaks[2][0], breaks[2][1] - stem[2]), (120, 540) if left else (540, 120))
                self.assertEqual((lay["n_diff_y0_nm"] - arm[3], R["poly_to_activ_nm"]), (70, 70))
                in_break[gate, point] = (gate, cut, [stem, arm], [cut])
        # The obstruction is the pitch, not the break: two pads a pitch apart
        # leave 120 nm of poly space, and the break has room for two pads and
        # their space between its diffusions' clearances. Off the routing
        # grid is not measured.
        self.assertEqual((sites[1][0] - sites[0][0] - 2 * pad_half, R["poly_space_nm"]), (120, 180))
        self.assertEqual((breaks[2][1] - breaks[2][0] - 2 * R["poly_to_activ_nm"], 4 * pad_half + R["poly_space_nm"]),
                         (820, 780))

        # `S`: a pad at pad height on the select inverter's last finger, with
        # the bar `input_routes` draws to a grid point on the node column
        # beside it. No candidate on its other three fingers is clean at that
        # height; they lie under `S_b`'s wire.
        last = by_gate["S"][-1]
        for stripe in by_gate["S"][:-1]:
            self.assertTrue(all("m1_space" in broken("S", cut, [pad], [cut])
                                for cx in candidates(stripe) for cut, pad in [stripe_pad(stripe, cx, high[0])]))
        cut, pad = stripe_pad(last, sum(last) // 2 + pad_half, high[0])
        node_x, grid_y = sum(last) // 2 + P // 2, 4 * P
        pieces = [(min(cut[0], node_x - mw // 2), cut[1], max(cut[2], node_x + mw // 2), cut[3]),
                  (node_x - mw // 2, min(cut[1], grid_y - mw // 2), node_x + mw // 2, max(cut[3], grid_y + mw // 2))]
        self.assertEqual((cut, pad, pieces), ((11200, 1610, 11360, 1770), (11065, 1540, 11430, 1840),
                                              [(11200, 1610, 11420, 1770), (11260, 1600, 11420, 1770)]))
        self.assertEqual(broken("S", cut, [pad], pieces), set())
        self.assertEqual((cut[0] - s_wire[2], (node_x % P, grid_y % P)), (200, (0, 0)))
        placed.append(("S", cut, [pad], pieces))

        # The inputs together. Beside the three sites placed, either input is
        # clear on either point of the break, and then the other input has
        # neither: on the same point the two contacts coincide, on the other
        # one the pads are those 120 nm apart. With no site on its stripes
        # either, that input has none of the sites measured here: four of the
        # five gate nets have a site together.
        self.assertEqual([gate for gate, _, _, _ in placed], ["X_i", "S_b", "S"])
        self.assertEqual(sorted(by_gate), sorted([gate for gate, _, _, _ in placed] + ["A0", "A1"]))
        for (gate, point), site in in_break.items():
            other = "A1" if gate == "A0" else "A0"
            with self.subTest(gate=gate, point=point):
                self.assertEqual(broken(*site), set())
                self.assertEqual({at: broken(*in_break[other, at], placed + [site]) for at in sites},
                                 {at: {"poly_space"} if at != point else {"poly_space", "cont_space", "m1_space"}
                                  for at in sites})
                self.assertEqual(break_sites(other, placed + [site]), [])

    def test_at_drive_2_the_same_plan_counts_the_cell_pin_as_a_third_net(self):
        """`s5l_mux2_2` has the drive-1 network and select inverter; only its
        output inverter folds. In the same block order its network sits one
        pitch further right, and the plan wants a track for a third net: the
        cell pin `X`, whose output islands are now in two columns. Handed the
        two lanes for `X_i` and `S_b`, the placer stops at `A0` as at drive
        1. The join of `X` beside two lanes is not measured."""
        lay = S5L_MUX_XOR["layout"]
        P, H, mw = lay["gate_pitch_nm"], lay["row_height_nm"], lay["rules"]["m1_width_nm"]
        drawn = {}
        for name in ("s5l_mux2_1", "s5l_mux2_2"):
            _, ndevs, pdevs, pairing, rows, signal = self.candidate(name)
            seen = self.draw_candidate(2, name=name)[1]
            lanes = {"X_i": (seen["track_base"], seen["track_base"] + mw),
                     "S_b": (seen["gate_pad_y"], seen["gate_pad_y"] + mw)}
            stripes = sorted({(b[1], b[3]) for b in seen["shapes"].boxes if b[0] == "gatpoly" and b[4] - b[2] > H // 2})
            drawn[name] = (pairing, rows, signal, [d[5] for d in ndevs + pdevs if d[2] != "X_i"], seen["need"], stripes,
                           {net: seen["net_m1"][net] for net in ("S_b", "X_i")},
                           self.draw_candidate(2, lanes, name)[0])
        one, two = drawn["s5l_mux2_1"], drawn["s5l_mux2_2"]
        self.assertEqual(one[:4], two[:4])  # one plan, and the same fold on every device but the output inverter's
        self.assertEqual((one[4], two[4]), (["S_b", "X_i"], ["X", "S_b", "X_i"]))
        self.assertEqual(two[5][2:], [(x0 + P, x1 + P) for x0, x1 in one[5][1:]])
        self.assertEqual(two[6], {net: [((x0 + P, y0, x1 + P, y1), side) for (x0, y0, x1, y1), side in att]
                                  for net, att in one[6].items()})
        self.assertEqual(one[7], two[7])
        self.assertIn("gate contact of A0", two[7])


class GatePadPolyWidth(unittest.TestCase):
    """A gate pad that leaves its stripe is a poly line as high as the pad, so
    the pad is no lower than `poly_width_nm` even where its contact needs
    less. The extra height goes into the channel, on either side of it, and
    each pad keeps its clearance from the strip it is placed against."""

    def test_a_pad_is_as_high_as_the_poly_is_wide(self):
        # An input pad on the channel floor and one under the PMOS strip.
        entry, floor, roof = cell_named("s5l_nor2b_1", S5L_NAND2B_NOR2B["cells"]), 1160, 1840
        for width, height in ((290, 300), (300, 300), (320, 320), (360, 360)):
            with self.subTest(width=width):
                lay = copy.deepcopy(S5L_NAND2B_NOR2B["layout"])
                lay["gate_pitch_nm"] = 560
                lay["rules"]["poly_width_nm"] = width
                S, _, _ = gl.layout_cell(entry, {**S5L_NAND2B_NOR2B["process"], "l_nm": width}, lay)
                self.assertEqual(min_width(S, "gatpoly"), width)
                pads = {(b[2], b[4]) for b in S.boxes if b[0] == "gatpoly" and floor <= b[2] and b[4] <= roof}
                self.assertEqual(pads, {(floor, floor + height), (roof - height, roof)})


class SelectInverterPolyLink(unittest.TestCase):
    """Issue #384: the two MUX2 cells of the pinned catalog on the SG13CMOS5L
    3360 nm row with one configured channel track. The network is
    `TwoSeriesChains`'s, with an output inverter first and the select inverter
    between the chains, beside the device that shares its gate and the device
    it drives. Its two drains do not meet in Metal1: each has a bar to a
    contact in the break beside the driven gate, and that gate's poly joins
    the two contacts. So the stage output's run and the PMOS junction's strap
    pass over the join, and the stage output's is the only channel run."""

    CELLS = ("s5l_mux2_1", "s5l_mux2_2")
    PITCHES = {"s5l_mux2_1": 28, "s5l_mux2_2": 29}
    SHIFT = {"s5l_mux2_1": 0, "s5l_mux2_2": 420}  # the folded output inverter's extra pitch
    # The network's drawing at drive 1, nm; drive 2 is one pitch to the right.
    STRAPS = {"n2": (2020, 810, 4700, 970), "n1": (8740, 810, 11420, 970), "n3": (2020, 2050, 11000, 2210)}
    BARS = [(6640, 760, 7850, 920), (6640, 2460, 7850, 2620)]
    CUTS = [(7690, 760, 7850, 920), (7690, 2460, 7850, 2620)]
    STEM, ARM = (7620, 690, 7920, 2690), (7620, 1540, 8675, 1840)
    RUN_END = 11420
    # The mirrored network, its chains in the PMOS strip: no catalog cell.
    MIRROR = {"name": "x_mux2_oai_1", "family": "mux2", "drive": 1, "inputs": ["A0", "A1", "S"],
              "outputs": {"X": "(S+A0)*(!S+A1)"}}

    @staticmethod
    def entry(name):
        return cell_named(name, S5L_MUX_XOR["cells"])

    def cfg(self, cell, tracks=1):
        cfg = one_cell_cfg(cell, S5L_MUX_XOR)
        cfg["layout"]["channel_tracks"] = tracks
        return cfg

    def draw(self, cell):
        return gl.layout_cell(cell, S5L_MUX_XOR["process"], S5L_MUX_XOR["layout"])

    def strips(self, cell):
        built = gl.gn.build(cell, S5L_MUX_XOR["process"], gl.gn.contact_floor_nm(S5L_MUX_XOR["layout"]))
        return [d for d in built.devices if d[0] == "n"], [d for d in built.devices if d[0] == "p"]

    @staticmethod
    def refold(network, select):
        """A patch of build() giving the network's devices and the select
        inverter these finger counts, each finger keeping its drawn width."""
        build = gl.gn.build

        def refolded(cell, proc, floor):
            built = build(cell, proc, floor)
            built.devices = [(k, d, g, s, w // ng * count, count) for k, d, g, s, w, ng in built.devices
                             for count in [ng if d in cell["outputs"] else select if d == "S_b" else network]]
            return built
        return patch.object(gl.gn, "build", side_effect=refolded)

    def test_shape_is_read_from_the_terminals(self):
        for name in self.CELLS:
            with self.subTest(cell=name):
                nd, pd = self.strips(self.entry(name))
                want_n = [("X_i", "X", "VSS"), ("A1", "n2", "VSS"), ("S", "X_i", "n2"), ("S", "VSS", "S_b"),
                          ("S_b", "X_i", "n1"), ("A0", "n1", "VSS")]
                want_p = [("X_i", "X", "VDD"), ("A1", "n3", "VDD"), ("S", "n3", "VDD"), ("S", "VDD", "S_b"),
                          ("S_b", "X_i", "n3"), ("A0", "X_i", "n3")]
                # build() may emit the devices in any order: the plan follows the terminals.
                for turn in range(6):
                    stack, parallel = nd[turn:] + nd[:turn], pd[-turn:] + pd[:-turn]
                    (sord, sbrk, pord, pbrk), signal, junctions, link = gl._two_series_chains_select(
                        stack, parallel, "VSS", "VDD")
                    self.assertEqual([(stack[i][2], l, r) for i, l, r in sord], want_n)
                    self.assertEqual([(parallel[i][2], l, r) for i, l, r in pord], want_p)
                    self.assertEqual((sbrk, pbrk), ((1, 2, 3, 4, 5), (1, 3, 4)))
                    self.assertEqual((signal, set(junctions[:2]), junctions[2], link), ("X_i", {"n1", "n2"}, "n3", "S_b"))
                pairing, edges, signal, link = gl._folded_stack(nd, pd, S5L_MUX_XOR["process"])
                self.assertEqual((pairing[1], pairing[3], signal, link), ((1, 2, 3, 4, 5), (1, 3, 4), "X_i", "S_b"))
                output = {"X": True} if name == "s5l_mux2_2" else {}
                self.assertEqual(edges, {"n": {"X_i": False, "n1": True, "n2": True, "VSS": False, **output},
                                         "p": {"X_i": False, "n3": True, "VDD": False, **output}})

    def test_other_shapes_are_not_taken(self):
        nd, pd = self.strips(self.entry("s5l_mux2_1"))

        def edit(devs, which, **changes):
            return [d[:1] + tuple(changes.get(k, d[i + 1]) for i, k in enumerate(("d", "g", "s", "w", "ng")))
                    if which(d) else d for d in devs]

        def select(d):
            return d[1] == "S_b"

        def output(d):
            return d[1] == "X"
        take = gl._two_series_chains_select
        self.assertIsNotNone(take(nd, pd, "VSS", "VDD"))
        self.assertIsNone(take(pd, nd, "VDD", "VSS"))  # the chains are in the NMOS strip
        self.assertIsNone(take(nd[:-1], pd[:-1], "VSS", "VDD"))
        self.assertIsNone(take(edit(nd, select, ng=1), pd, "VSS", "VDD"))  # one fold on both strips
        self.assertIsNone(take(edit(nd, output, ng=3), pd, "VSS", "VDD"))
        self.assertIsNone(take(edit(nd, select, s="VDD"), pd, "VSS", "VDD"))  # no inverter
        # A select inverter whose input drives no device of the network.
        self.assertIsNone(take(edit(nd, select, g="T"), edit(pd, select, g="T"), "VSS", "VDD"))
        # One whose input drives the chain its output drives: nothing to sit between.
        self.assertIsNone(take(edit(nd, select, g="A0"), edit(pd, select, g="A0"), "VSS", "VDD"))
        # XOR2 has two input inverters, XNOR2 two and no output inverter, MUX4 more devices.
        for name in ("s5l_xor2_1", "s5l_xnor2_1", "s5l_mux4_1"):
            self.assertIsNone(take(*self.strips(self.entry(name)), "VSS", "VDD"), name)
        self.assertIsNone(gl._folded_stack(*self.strips(self.entry("s5l_mux4_1")), S5L_MUX_XOR["process"]))

    def test_the_fallback_runs_once_after_every_ordinary_pairing_refuses(self):
        with patch.object(gl, "_layout_pairing", wraps=gl._layout_pairing) as draw:
            self.draw(self.entry("s5l_mux2_1"))
        linked = [i for i, call in enumerate(draw.call_args_list) if call.kwargs.get("poly_link")]
        self.assertGreater(draw.call_count, 1)
        self.assertEqual(linked, [draw.call_count - 1])

    def test_gds_is_the_evidence_at_every_track_count_and_in_independent_runs(self):
        for name in self.CELLS:
            with self.subTest(cell=name):
                assert_evidence_bytes(self, self.entry(name), S5L_MUX_XOR)

    def assert_linked(self, S):
        return assert_poly_linked(self, S, "S_b")

    def test_the_select_inverter_joins_its_drains_through_the_gate_it_drives(self):
        lay = S5L_MUX_XOR["layout"]
        R, H = lay["rules"], lay["row_height_nm"]
        for name in self.CELLS:
            with self.subTest(cell=name):
                S, W, _ = self.draw(self.entry(name))
                dx = self.SHIFT[name]

                def at(r):
                    return (r[0] + dx, r[1], r[2] + dx, r[3])
                self.assertEqual(W, self.PITCHES[name] * lay["gate_pitch_nm"])
                cuts, poly = self.assert_linked(S)
                self.assertEqual(cuts, [at(r) for r in self.CUTS])
                stem, arm = at(self.STEM), at(self.ARM)
                self.assertLessEqual({stem, arm}, poly)
                # The driven gate: its two stripes, over both strips, are the
                # only full-height poly of that component.
                self.assertEqual(sorted(r[0] for r in poly if r[1] < 350 and r[3] > 3030), [8545 + dx, 8965 + dx])
                boxes, _ = m1_components(S)
                for r in (*self.BARS, *self.STRAPS.values()):
                    self.assertIn(at(r), boxes)
                # The rail drops beside the drains end one Metal1 space from the bars.
                drops = sorted(b for b in boxes if b[0] in (6220 + dx, 7060 + dx) and b[2] - b[0] == R["m1_width_nm"])
                self.assertEqual({b[3] for b in drops if b[3] < H // 2}, {self.BARS[0][1] - R["m1_space_nm"]})
                self.assertEqual({b[1] for b in drops if b[1] > H // 2}, {self.BARS[1][3] + R["m1_space_nm"]})
                # Two other nets' wires pass over the stem, between its contacts.
                run, = [b for b in m1_route(S, "X_i")[0] if b[1] == 1200 and b[0] < 2000 and b[2] - b[0] > 2000]
                self.assertEqual(run[1:], (1200, self.RUN_END + dx, 1360))
                for wire in (run, at(self.STRAPS["n3"])):
                    self.assertTrue(wire[0] < stem[0] and stem[2] < wire[2] and cuts[0][3] < wire[1] and wire[3] < cuts[1][1])
                # Clear of every diffusion and of every poly it does not join.
                for r in (stem, arm):
                    self.assertFalse(any(gl._overlap_or_close(r, b[1:], R["poly_to_activ_nm"])
                                         for b in S.boxes if b[0] == "activ"))
                    self.assertFalse(any(gl._overlap_or_close(r, b[1:], R["poly_space_nm"])
                                         for b in S.boxes if b[0] == "gatpoly" and b[1:] not in poly))

    def test_every_other_net_is_one_metal1_conductor_on_one_channel_run(self):
        lay = S5L_MUX_XOR["layout"]
        for name in self.CELLS:
            with self.subTest(cell=name):
                S, _, H = self.draw(self.entry(name))
                self.assertEqual({t for _, _, _, t in S.labels}, {"A0", "A1", "S", "S_b", "X_i", "X", "VSS", "VDD"})
                boxes, roots = m1_components(S)
                # Eight labelled nets, `S_b` as two conductors, and three junctions.
                self.assertEqual(len(set(roots)), 12)
                self.assertEqual({t for t, *_ in off_grid_labels(S, lay["gate_pitch_nm"])}, {"S_b", "X_i"})  # no pins
                assert_driven_route(self, S, "X_i", H)
                self.assertFalse(any(cont_on_poly(S, c) for c in m1_route(S, "X")[1]))
                for pin in ("A0", "A1", "S"):  # one pad each, at pad height above the run
                    cut, = m1_route(S, pin)[1]
                    self.assertTrue(cont_on_poly(S, cut))
                    self.assertEqual(cut[2], 1610)

    def test_other_folds_and_names_place(self):
        """The construction, not the pinned folds: the cell grows by one pitch
        for every finger a block gains, and a one-finger select inverter faces
        its drain to the break. A renamed data input draws the pinned
        geometry. With the select's sense swapped the expression puts the
        other pair on the output side of the PMOS strip, so the stage
        output's strap there is over the first chain; that places too."""
        lay, entry = S5L_MUX_XOR["layout"], self.entry("s5l_mux2_1")
        for network, select in ((2, 1), (2, 4), (4, 2)):
            with self.subTest(network=network, select=select), self.refold(network, select):
                S, W, _ = self.draw(entry)
                self.assertEqual(W, (2 + 15 + 1 + 4 * network + select) * lay["gate_pitch_nm"])
                self.assert_linked(S)
        S, width, _ = self.draw(entry)
        renamed, _, _ = self.draw({**entry, "inputs": ["A1", "S", "Z0"], "outputs": {"X": "(!S*Z0)+(S*A1)"}})
        self.assertEqual(sorted(renamed.boxes), sorted(S.boxes))
        swapped, W, _ = self.draw({**entry, "outputs": {"X": "(S*A0)+(!S*A1)"}})
        self.assertEqual(W, width)
        self.assert_linked(swapped)
        for shapes, strap in ((S, (8320, 11420)), (swapped, (2020, 5120))):  # the output's PMOS strap
            self.assertEqual([(b[0], b[2]) for b in m1_route(shapes, "X_i")[0] if (b[1], b[3]) == (2730, 2890)], [strap])

    def test_the_links_contacts_keep_the_contact_space(self):
        """The link's two contacts sit in the break, off the rows the strips'
        own contacts share, so the contact space is checked for them. On a
        980 nm pitch their nearest neighbours, the driven device's rail
        contacts, are 330 nm away in x and on another row. With a 250 nm
        contact space both drives place and every pair of contacts is legal;
        with 375 nm the link refuses by name, and the cells with it."""
        proc = {**S5L_MUX_XOR["process"], "unit_n_nm": 900}

        def layout(space):
            lay = copy.deepcopy(S5L_MUX_XOR["layout"])
            lay.update(gate_pitch_nm=980, row_height_nm=3920)
            lay["rules"]["cont_space_nm"] = space
            return lay
        for name in self.CELLS:
            with self.subTest(cell=name):
                entry = self.entry(name)
                S, _, _ = gl.layout_cell(entry, proc, layout(250))
                self.assert_linked(S)
                conts = [b[1:] for b in S.boxes if b[0] == "cont"]
                self.assertEqual([(a, b) for i, a in enumerate(conts) for b in conts[:i]
                                  if math.hypot(max(0, a[0] - b[2], b[0] - a[2]), max(0, a[1] - b[3], b[1] - a[3])) < 250],
                                 [])
                tight = layout(375)
                built = gl.gn.build(entry, proc, gl.gn.contact_floor_nm(tight))
                nd, pd = ([d for d in built.devices if d[0] == kind] for kind in "np")
                pairing, edges, signal, link = gl._folded_stack(nd, pd, proc)
                with self.assertRaisesRegex(gl.PlaceError, "contact of the poly link of net S_b is not 375 nm clear"):
                    gl._layout_pairing(entry, proc, tight, nd, pd, pairing,
                                       strip_edges_by_net=edges, stack_signal=signal, poly_link=link)
                assert_place_error(self, {**self.cfg(entry), "process": proc, "layout": tight}, name, cli=True)

    def test_the_link_and_the_gate_pads_keep_the_poly_width(self):
        """The link's stem and arm and the gate pads are sized by the contact
        they enclose, 300 nm, and by the poly width where that is more. At
        320 nm, on a 560 nm pitch, both drives place and no merged poly is
        narrower. The wider stem needs its room: on a 3920 nm row it just
        clears the diffusion beside the break at 250 nm poly to Activ. At
        260 nm, where a 300 nm stem still would, the link refuses by name,
        and the cells with it."""
        def layout(width, clear=70, row=3360):
            lay = copy.deepcopy(S5L_MUX_XOR["layout"])
            lay.update(gate_pitch_nm=560, row_height_nm=row)
            lay["rules"].update(poly_width_nm=width, poly_to_activ_nm=clear)
            return {**S5L_MUX_XOR["process"], "l_nm": width}, lay
        for name in self.CELLS:
            entry = self.entry(name)
            for width, *where in ((300,), (320,), (320, 250, 3920), (300, 260, 3920)):
                with self.subTest(cell=name, width=width, where=where):
                    S, _, _ = gl.layout_cell(entry, *layout(width, *where))
                    self.assert_linked(S)
                    self.assertEqual(min_width(S, "gatpoly"), width)
            with self.subTest(cell=name, refused=True):
                proc, tight = layout(320, 260, 3920)
                built = gl.gn.build(entry, proc, gl.gn.contact_floor_nm(tight))
                nd, pd = ([d for d in built.devices if d[0] == kind] for kind in "np")
                pairing, edges, signal, link = gl._folded_stack(nd, pd, proc)
                with self.assertRaisesRegex(gl.PlaceError, "poly link of net S_b is not clear of the diffusion"):
                    gl._layout_pairing(entry, proc, tight, nd, pd, pairing,
                                       strip_edges_by_net=edges, stack_signal=signal, poly_link=link)
                assert_place_error(self, {**self.cfg(entry), "process": proc, "layout": tight}, name, cli=True)

    def test_the_mirrored_network_keeps_its_refusal(self):
        """With the chains in the PMOS strip the other junction's strap is in
        the NMOS strip, on the 740 nm fingers' channel-facing row, and crosses
        the select inverter there. Its drains' bar has to clear the rail drops
        below it, which puts it on the strap: the plan is recognized and does
        not draw, and the cell keeps the ordinary pairings' refusal."""
        nd, pd = self.strips(self.MIRROR)
        pairing, edges, signal, link = gl._folded_stack(nd, pd, S5L_MUX_XOR["process"])
        self.assertEqual((signal, link, edges["n"]), ("X_i", "S_b", {"X_i": False, "n1": True, "VSS": False}))
        with self.assertRaises(gl.PlaceError):
            gl._layout_pairing(self.MIRROR, S5L_MUX_XOR["process"], S5L_MUX_XOR["layout"], nd, pd, pairing,
                               strip_edges_by_net=edges, stack_signal=signal, poly_link=link)
        bar, strap = self.BARS[0], self.STRAPS["n1"]
        self.assertTrue(bar[1] < strap[3] and strap[1] < bar[3])  # the two rows overlap in y
        assert_place_error(self, self.cfg(self.MIRROR), "need 5 channel tracks, config allows 1")

    def test_committed_reports_grade_the_committed_bytes(self):
        """Tool-free (CI has no klt): the reports beside the evidence GDS
        grade exactly the committed GDS and reference netlist, and that
        netlist is the generator's, from the same catalog entry. The two
        drains' conductors are one net in the match: `S_b` pairs with the
        reference's internal net and no net is left over on either side."""
        proc, lay = S5L_MUX_XOR["process"], S5L_MUX_XOR["layout"]
        for name in self.CELLS:
            with self.subTest(cell=name):
                spice, drc, lvs = assert_committed_reports(self, name)
                self.assertEqual(len(drc["coverage"]["rules_checked"]), 21)
                self.assertEqual(lvs["counts"]["nets"], {"layout": 11, "reference": 11, "matched": 11})
                self.assertEqual(lvs["counts"]["devices"], {"layout": 12, "reference": 12, "matched": 12})
                ports = ["A0", "A1", "S", "X", "VDD", "VSS"]
                corr = lvs["net_correspondence"]
                self.assertEqual({(n["layout"], n["reference"]) for n in corr if n["layout"][0] != "\\"},
                                 {(p, p) for p in ports} | {("X_i", "X_I"), ("S_b", "S_B")})
                self.assertEqual({n["reference"] for n in corr if n["layout"][0] == "\\"}, {"N1", "N2", "N3"})
                diff = lvs["pin_set_difference"]
                self.assertEqual((diff["layout_only_pins"], diff["reference_only_pins"]), (["S_b", "X_i"], []))
                self.assertEqual(re.search(r"^\.subckt \S+ (.*)$", spice.decode(), re.MULTILINE).group(1).split(), ports)
                self.assertEqual(spice.decode(), gl.gn.render(self.entry(name), proc, "s5l_mux_xor.json",
                                                              gl.gn.contact_floor_nm(lay)))


class InputInvertersPadRun(unittest.TestCase):
    """Issue #384: `s5l_xnor2_1` and `s5l_xor2_1` of the pinned catalog on the
    SG13CMOS5L 3360 nm row with one configured channel track. The network is
    `TwoSeriesChains`'s. The inverter of `A` sits between the chains and joins
    its drains through the gate it drives, as MUX2's select inverter does. The
    inverter of `B` ends the row, and its output `B_b` runs back to its gate
    on the pads' row, over the stage output's run on the channel floor. So
    neither input has a pad on that row: `A`'s contact is in the NMOS break
    beside its inverter and `B`'s on the floor past the stage output's end."""

    CELLS = ("s5l_xnor2_1", "s5l_xor2_1")
    PITCHES = {"s5l_xnor2_1": 29, "s5l_xor2_1": 33}
    SHIFT = {"s5l_xnor2_1": 0, "s5l_xor2_1": 1680}  # the output inverter and its break
    SIGNAL = {"s5l_xnor2_1": "Y", "s5l_xor2_1": "X_i"}
    # The XNOR2's drawing, nm; the XOR2's is four pitches to the right.
    STRAPS = [(340, 810, 3020, 970), (7060, 810, 9740, 970), (760, 2050, 9740, 2210)]  # n1, n2, n3
    BARS = [(4960, 760, 6170, 920), (4960, 2460, 6170, 2620)]
    CUTS = [(6010, 760, 6170, 920), (6010, 2460, 6170, 2620)]
    STEM = (5940, 690, 6240, 2690)
    FLOOR = {"s5l_xnor2_1": (340, 1200, 6800, 1360), "s5l_xor2_1": (700, 1200, 8480, 1360)}  # not shifted
    PAD_RUN = (970, 1610, 11420, 1770)
    PIN_A = {"cut": (3700, 760, 3860, 920), "poly": (3630, 150, 3930, 990), "metal": (3700, 400, 3860, 1020)}
    CUT_B = (8950, 1230, 9110, 1390)
    # The mirrored network, its chains in the PMOS strip: no catalog cell.
    MIRROR = {"name": "x_xnor2_oai_1", "family": "xnor2", "drive": 1, "inputs": ["A", "B"],
              "outputs": {"Y": "!((A+!B)*(!A+B))"}}

    @staticmethod
    def entry(name):
        return cell_named(name, S5L_MUX_XOR["cells"])

    def draw(self, cell):
        return gl.layout_cell(cell, S5L_MUX_XOR["process"], S5L_MUX_XOR["layout"])

    def strips(self, cell, lay=S5L_MUX_XOR["layout"]):
        built = gl.gn.build(cell, S5L_MUX_XOR["process"], gl.gn.contact_floor_nm(lay))
        return [d for d in built.devices if d[0] == "n"], [d for d in built.devices if d[0] == "p"]

    def at(self, name, r):
        return (r[0] + self.SHIFT[name], r[1], r[2] + self.SHIFT[name], r[3])

    def test_shape_is_read_from_the_terminals(self):
        for name in self.CELLS:
            with self.subTest(cell=name):
                nd, pd = self.strips(self.entry(name))
                sig = self.SIGNAL[name]
                want_n = [("B_b", "n1", "VSS"), ("A", sig, "n1"), ("A", "VSS", "A_b"),
                          ("A_b", sig, "n2"), ("B", "n2", "VSS"), ("B", "VSS", "B_b")]
                want_p = [("B_b", sig, "n3"), ("A", sig, "n3"), ("A", "VDD", "A_b"),
                          ("A_b", "n3", "VDD"), ("B", "n3", "VDD"), ("B", "VDD", "B_b")]
                # Both strips part before the last inverter: its fingers are shorter.
                breaks = ((1, 2, 3, 4, 5), (2, 3, 5))
                if sig == "X_i":
                    want_n, want_p = [("X_i", "X", "VSS"), *want_n], [("X_i", "X", "VDD"), *want_p]
                    breaks = tuple((1, *(k + 1 for k in brk)) for brk in breaks)
                # build() may emit the devices in any order: the plan follows the terminals.
                for turn in range(len(nd)):
                    stack, parallel = nd[turn:] + nd[:turn], pd[-turn:] + pd[:-turn]
                    (sord, sbrk, pord, pbrk), signal, junctions, link, run = gl._two_series_chains_inputs(
                        stack, parallel, "VSS", "VDD")
                    self.assertEqual([(stack[i][2], l, r) for i, l, r in sord], want_n)
                    self.assertEqual([(parallel[i][2], l, r) for i, l, r in pord], want_p)
                    self.assertEqual((sbrk, pbrk), breaks)
                    self.assertEqual((signal, junctions, link, run), (sig, ("n1", "n2", "n3"), "A_b", "B_b"))
                _, edges, *rest = gl._folded_stack(nd, pd, S5L_MUX_XOR["process"])
                self.assertEqual(rest, [sig, "A_b", "B_b"])
                self.assertEqual(edges, {"n": {sig: False, "n1": True, "n2": True, "VSS": False},
                                         "p": {sig: False, "n3": True, "VDD": False}})

    def test_other_shapes_are_not_taken(self):
        def edit(devs, output, **changes):
            return [d[:1] + tuple(changes.get(k, d[i + 1]) for i, k in enumerate(("d", "g", "s", "w", "ng")))
                    if d[1] == output else d for d in devs]
        take = gl._two_series_chains_inputs
        nd, pd = self.strips(self.entry("s5l_xor2_1"))
        self.assertIsNotNone(take(nd, pd, "VSS", "VDD"))
        self.assertIsNone(take(pd, nd, "VDD", "VSS"))  # the chains are in the NMOS strip
        self.assertIsNone(take(nd[:-1], pd, "VSS", "VDD"))
        for output in ("A_b", "B_b", "X"):  # one fold on both strips
            self.assertIsNone(take(edit(nd, output, ng=3), pd, "VSS", "VDD"), output)
        self.assertIsNone(take(edit(nd, "B_b", s="VDD"), pd, "VSS", "VDD"))  # no inverter
        # An input inverter whose input drives no device of the network.
        self.assertIsNone(take(edit(nd, "B_b", g="T"), edit(pd, "B_b", g="T"), "VSS", "VDD"))
        # An output inverter on another net than the network's output.
        self.assertIsNone(take(edit(nd, "X", g="B"), edit(pd, "X", g="B"), "VSS", "VDD"))
        # Without an output inverter the device count is XNOR2's; MUX2's select plan stays its own.
        for name in ("s5l_mux2_1", "s5l_mux2_2", "s5l_mux4_1"):
            self.assertIsNone(take(*self.strips(self.entry(name)), "VSS", "VDD"), name)

    def test_the_fallback_runs_once_after_every_ordinary_pairing_refuses(self):
        for name in self.CELLS:
            with self.subTest(cell=name):
                assert_fallback_draws_last(self, self.entry(name), S5L_MUX_XOR)

    def test_gds_is_the_evidence_at_every_track_count_and_in_independent_runs(self):
        for name in self.CELLS:
            with self.subTest(cell=name):
                assert_evidence_bytes(self, self.entry(name), S5L_MUX_XOR)

    def test_two_wires_share_the_channel_over_the_poly_join(self):
        lay = S5L_MUX_XOR["layout"]
        R, H = lay["rules"], lay["row_height_nm"]
        for name in self.CELLS:
            with self.subTest(cell=name):
                S, W, _ = self.draw(self.entry(name))
                sig = self.SIGNAL[name]
                self.assertEqual(W, self.PITCHES[name] * lay["gate_pitch_nm"])
                cuts, poly = assert_poly_linked(self, S, "A_b")
                self.assertEqual(cuts, [self.at(name, r) for r in self.CUTS])
                stem = self.at(name, self.STEM)
                self.assertIn(stem, poly)
                boxes, roots = m1_components(S)
                for r in (*self.BARS, *self.STRAPS):
                    self.assertIn(self.at(name, r), boxes)
                floor, run, strap = self.FLOOR[name], self.at(name, self.PAD_RUN), self.at(name, self.STRAPS[2])
                self.assertIn(floor, m1_route(S, sig)[0])
                self.assertIn(run, m1_route(S, "B_b")[0])
                # Bottom to top over the stem: the stage output, `B_b` and the
                # PMOS junction, each a Metal1 space from the next and all
                # between the join's two contacts.
                levels = [cuts[0], floor, run, strap, cuts[1]]
                for lower, upper in zip(levels, levels[1:]):
                    self.assertGreaterEqual(upper[1] - lower[3], R["m1_space_nm"])
                for wire in (floor, run, strap):
                    self.assertTrue(wire[0] < stem[0] and stem[2] < wire[2])
                # `B_b` is one conductor from its gate to both drains.
                assert_driven_route(self, S, "B_b", H)
                if sig == "X_i":
                    assert_driven_route(self, S, sig, H)
                # Seven labelled nets of XNOR2, eight of XOR2 and its output,
                # `A_b` as two conductors, and three junctions.
                self.assertEqual({t for *_, t in S.labels}, {"A", "B", "A_b", "B_b", "VSS", "VDD"}
                                 | ({"X_i", "X"} if sig == "X_i" else {"Y"}))
                self.assertEqual(len(set(roots)), len({t for *_, t in S.labels}) + 1 + 3)

    def test_the_inputs_keep_off_the_pads_row(self):
        lay = S5L_MUX_XOR["layout"]
        R, P = lay["rules"], lay["gate_pitch_nm"]
        for name in self.CELLS:
            with self.subTest(cell=name):
                S, _, _ = self.draw(self.entry(name))
                self.assertEqual({t for t, *_ in off_grid_labels(S, P)} - {"X_i"}, {"A_b", "B_b"})  # no pins
                metal, (cut,) = m1_route(S, "A")
                pin = {k: self.at(name, r) for k, r in self.PIN_A.items()}
                self.assertEqual((metal, cut[1:]), ([pin["metal"]], pin["cut"]))
                # Its poly rises from the bridge that joins the gate's fingers
                # across the break, clear of the diffusion on either side.
                bridge = next(b[1:] for b in S.boxes if b[0] == "gatpoly" and b[1] < pin["poly"][0] - P
                              and b[3] > pin["poly"][2] + P and b[4] < lay["n_diff_y0_nm"])
                self.assertIn(pin["poly"], poly_component(S, bridge))
                self.assertFalse(any(gl._overlap_or_close(pin["poly"], b[1:], R["poly_to_activ_nm"])
                                     for b in S.boxes if b[0] == "activ"))
                # The metal fills the height the VSS rail and the run leave.
                self.assertEqual((pin["metal"][1] - lay["rules"]["rail_width_nm"] // 2, self.FLOOR[name][1] - pin["metal"][3]),
                                 (R["m1_space_nm"], R["m1_space_nm"]))
                # `B`'s contact is past the stage output's end, under `B_b`'s run.
                cut, = m1_route(S, "B")[1]
                self.assertEqual(cut[1:], self.at(name, self.CUT_B))
                self.assertGreater(cut[1], self.FLOOR[name][2])
                for pin_name in ("A", "B"):
                    self.assertTrue(cont_on_poly(S, m1_route(S, pin_name)[1][0]))

    def test_other_folds_and_names_place(self):
        """The construction, not the pinned folds: the cell grows by one pitch
        for every finger a block gains. Renamed inputs draw the pinned
        geometry."""
        build = gl.gn.build
        for name in self.CELLS:
            entry, out = self.entry(name), 4 if "xor" in name else 0  # the output inverter and its break
            for network, inverter in ((2, 1), (2, 3), (2, 4), (4, 2)):
                def refolded(cell, proc, floor, n=network, i=inverter):
                    built = build(cell, proc, floor)
                    built.devices = [(k, d, g, s, w // ng * count, count) for k, d, g, s, w, ng in built.devices
                                     for count in [ng if d == "X" else i if d in ("A_b", "B_b") else n]]
                    return built
                with self.subTest(cell=name, network=network, inverter=inverter), patch.object(gl.gn, "build", refolded):
                    S, W, _ = self.draw(entry)
                    self.assertEqual(W, (2 + 15 + out + 4 * network + 2 * inverter) * S5L_MUX_XOR["layout"]["gate_pitch_nm"])
                    assert_poly_linked(self, S, "A_b")
                    assert_driven_route(self, S, "B_b", S5L_MUX_XOR["layout"]["row_height_nm"])
            with self.subTest(cell=name, renamed=True):
                expr, = entry["outputs"].values()
                pin, = entry["outputs"]
                renamed = {**entry, "inputs": ["Z", "C"], "outputs": {pin: expr.replace("A", "Z").replace("B", "C")}}
                self.assertEqual(sorted(self.draw(renamed)[0].boxes), sorted(self.draw(entry)[0].boxes))

    def test_the_mirrored_network_keeps_its_refusal(self):
        """With the chains in the PMOS strip the plan is recognized and does
        not draw, as MUX2's does not: the cell keeps its channel-track
        diagnostic."""
        nd, pd = self.strips(self.MIRROR)
        self.assertEqual(gl._folded_stack(nd, pd, S5L_MUX_XOR["process"])[2:], ("Y", "A_b", "B_b"))
        assert_place_error(self, one_cell_cfg(self.MIRROR, S5L_MUX_XOR), "need 6 channel tracks, config allows 1")

    def test_a_break_with_no_room_for_the_contact_refuses_by_name(self):
        """The contact's poly is 120 nm from the diffusion on its nearer side,
        at either grid point of the break. At 120 nm poly to Activ it draws;
        at 125 nm it refuses by name."""
        entry = self.entry("s5l_xnor2_1")

        def draw(gap):
            lay = copy.deepcopy(S5L_MUX_XOR["layout"])
            lay["rules"]["poly_to_activ_nm"] = gap
            lay["row_height_nm"] += 420  # room for the pads themselves
            nd, pd = self.strips(entry, lay)
            pairing, edges, signal, link, run = gl._folded_stack(nd, pd, S5L_MUX_XOR["process"])
            return gl._layout_pairing(entry, S5L_MUX_XOR["process"], lay, nd, pd, pairing, strip_edges_by_net=edges,
                                      stack_signal=signal, poly_link=link, pad_run=run)
        self.assertEqual(draw(120)[1], self.PITCHES["s5l_xnor2_1"] * 420)
        with self.assertRaisesRegex(gl.PlaceError, "no clear grid point for the gate contact of A in the NMOS break"):
            draw(125)

    def test_committed_reports_grade_the_committed_bytes(self):
        """Tool-free (CI has no klt): the reports beside the evidence GDS
        grade exactly the committed GDS and reference netlist, and that
        netlist is the generator's, from the same catalog entry. No net is
        left over on either side."""
        proc, lay = S5L_MUX_XOR["process"], S5L_MUX_XOR["layout"]
        for name, nets, devices in (("s5l_xnor2_1", 10, 12), ("s5l_xor2_1", 11, 14)):
            with self.subTest(cell=name):
                spice, drc, lvs = assert_committed_reports(self, name)
                self.assertEqual(len(drc["coverage"]["rules_checked"]), 21)
                self.assertEqual(lvs["counts"]["nets"], dict.fromkeys(("layout", "reference", "matched"), nets))
                self.assertEqual(lvs["counts"]["devices"], dict.fromkeys(("layout", "reference", "matched"), devices))
                ports = ["A", "B", *self.entry(name)["outputs"], "VDD", "VSS"]
                inner = ["A_b", "B_b"] + (["X_i"] if name == "s5l_xor2_1" else [])
                corr = lvs["net_correspondence"]
                self.assertEqual({(n["layout"], n["reference"]) for n in corr if n["layout"][0] != "\\"},
                                 {(p, p) for p in ports} | {(n, n.upper()) for n in inner})
                self.assertEqual({n["reference"] for n in corr if n["layout"][0] == "\\"}, {"N1", "N2", "N3"})
                diff = lvs["pin_set_difference"]
                self.assertEqual((diff["layout_only_pins"], diff["reference_only_pins"]), (inner, []))
                self.assertEqual(re.search(r"^\.subckt \S+ (.*)$", spice.decode(), re.MULTILINE).group(1).split(), ports)
                self.assertEqual(spice.decode(), gl.gn.render(self.entry(name), proc, "s5l_mux_xor.json",
                                                              gl.gn.contact_floor_nm(lay)))


class DrawnRules(unittest.TestCase):
    """Issue #483: the finished shapes keep the config's own widths and
    spaces, or the config is refused by the name of the rule. The five cases
    are the issue's; each used to exit 0 with the violation in its GDS."""

    # case: (base config, cell, process changes, layout changes, rule changes,
    #        rule at stake, its measure on the drawing, the violation unchecked,
    #        exit code)
    CASES = {
        "neighbouring tap contacts": (
            CFG, "sg13g2_inv_1", {}, {}, {"cont_space_nm": 300},
            "cont_space_nm", lambda S: min_space(S, "cont", "cont"), 230, 3),
        "contacts on different rows": (
            CFG, "sg13g2_inv_2", {}, {"gate_pitch_nm": 760}, {"cont_space_nm": 330},
            "cont_space_nm", lambda S: min_space(S, "cont", "cont"), math.hypot(140, 171.5), 3),
        "rail lower than the Metal1 width": (
            CFG, "sg13g2_inv_1", {}, {"gate_pitch_nm": 500}, {"m1_width_nm": 180},
            "m1_width_nm", lambda S: min_width(S, "metal1"), 160, 3),
        "odd poly width": (
            CFG, "sg13g2_inv_1", {"l_nm": 135}, {}, {"poly_width_nm": 135},
            "poly_width_nm", lambda S: min_width(S, "gatpoly"), 134, 2),
        "stripe beside a taller diffusion": (
            S5L_AND_OR, "s5l_and2_2", {"l_nm": 330, "unit_n_nm": 440},
            {"gate_pitch_nm": 920, "row_height_nm": 6000, "channel_tracks": 4},
            {"poly_width_nm": 330, "poly_space_nm": 330, "poly_to_activ_nm": 160, "cont_space_nm": 380},
            "poly_to_activ_nm", lambda S: min_space(S, "gatpoly", "activ"), 145, 0),
    }

    def config(self, base, cell, process, layout, rules):
        cfg = one_cell_cfg(cell_named(cell, base["cells"]), base)
        cfg["process"].update(process)
        cfg["layout"].update(layout)
        cfg["layout"]["rules"].update(rules)
        return cfg

    def test_each_case_is_drawn_to_its_rule_or_refused_by_its_name(self):
        for case, (*change, rule, measure, unchecked, code) in self.CASES.items():
            with self.subTest(case=case):
                cfg = self.config(*change)
                limit = cfg["layout"]["rules"][rule]
                # Without the check the preferred drawing has the violation, so
                # the measure below can see it.
                with patch.object(gl, "_drawn_rule_violation", return_value=None):
                    S, _, _ = gl.layout_cell(cfg["cells"][0], cfg["process"], cfg["layout"])
                self.assertLess(measure(S), limit)
                self.assertAlmostEqual(measure(S), unchecked, delta=2)
                with run_config(cfg) as (r, gds):
                    self.assertEqual(r.returncode, code, r.stderr)
                    if code:
                        self.assertIn(rule, r.stderr)
                        self.assertFalse(gds.exists())
                        continue
                    boxes = gds_rectangles((gds / f"{change[1]}.gds").read_bytes(), cfg["layout"])
                self.assertGreaterEqual(measure(types.SimpleNamespace(boxes=boxes)), limit)

    def test_every_drawn_rule_is_measured_on_the_merged_shapes(self):
        """(rule, limit, shapes, distance) -- None where the rule holds."""
        g, m, c, a = "gatpoly", "metal1", "cont", "activ"
        rows = [
            ("m1_width_nm", 10, [(m, 0, 0, 5, 40), (m, 5, 0, 10, 40)], None),       # two halves, one wire
            ("m1_width_nm", 10, [(m, 0, 0, 9, 40)], 9),
            ("m1_width_nm", 10, [(m, 0, 0, 20, 20), (m, 16, 17, 40, 40)], 5),       # a neck between two corners
            ("poly_width_nm", 10, [(g, 0, 0, 40, 9)], 9),
            ("cont_nm", 10, [(c, 0, 0, 10, 9)], 9),
            ("m1_space_nm", 10, [(m, 0, 0, 20, 20), (m, 30, 0, 50, 20)], None),     # exactly the minimum
            ("m1_space_nm", 10, [(m, 0, 0, 20, 20), (m, 29, 0, 50, 20)], 9),
            ("poly_space_nm", 10, [(g, 0, 0, 20, 40), (g, 29, 0, 50, 40), (g, 0, 30, 50, 40)], 9),  # a notch
            ("cont_space_nm", 10, [(c, 0, 0, 20, 20), (c, 26, 28, 46, 48)], None),  # corner to corner: 6, 8
            ("cont_space_nm", 10, [(c, 0, 0, 20, 20), (c, 23, 24, 43, 44)], 5),
            ("cont_space_nm", 10, [(c, 0, 24, 20, 44), (c, 23, 0, 43, 20)], 5),     # the other diagonal
            ("cont_nm", 10, [(c, 0, 0, 20, 20), (c, 20, 20, 40, 40)], 0),           # touching corners
            ("m1_space_nm", 30, [(m, 0, 0, 20, 40), (m, 0, 20, 45, 40), (m, 25, 20, 45, 60)], None),  # a filled bend
            ("activ_space_nm", 10, [(a, 0, 0, 20, 20), (a, 0, 29, 20, 40)], 9),
            ("psd_space_nm", 10, [("psd", 0, 0, 20, 20), ("psd", 29, 0, 50, 20)], 9),
            ("nwell_space_nm", 10, [("nwell", 0, 0, 20, 20), ("nwell", 29, 0, 50, 20)], 9),
            ("poly_to_activ_nm", 10, [(a, 0, 0, 40, 20), (g, 15, -10, 25, 30)], None),  # a gate crosses it
            ("poly_to_activ_nm", 10, [(a, 0, 0, 40, 20), (g, 49, 0, 60, 20)], 9),
            ("poly_to_activ_nm", 10, [(g, 0, 0, 40, 20), (a, 49, 0, 60, 20)], 9),
            ("poly_to_activ_nm", 10, [(a, 0, 0, 40, 20), (g, 43, 24, 60, 40)], 5),
            # A gate over the low part of a stepped diffusion, beside the high part.
            ("poly_to_activ_nm", 10, [(a, 0, 0, 60, 20), (a, 0, 0, 16, 40), (g, 25, -10, 35, 50)], 9),
            ("cont_to_poly_nm", 10, [(c, 0, 0, 20, 20), (g, 29, 0, 60, 20)], 9),
        ]
        self.assertEqual({r[0] for r in rows}, {r[0] for r in gl.DRAWN_RULES})
        for rule, limit, boxes, distance in rows:
            with self.subTest(rule=rule, boxes=boxes):
                found = gl._drawn_rule_violation(boxes, {**dict.fromkeys(gl.RULE_KEYS, 1), rule: limit})
                if distance is None:
                    self.assertIsNone(found)
                else:
                    self.assertIn(f"is {distance} nm at", found)
                    self.assertIn(f"{rule}={limit} nm", found)

    def test_a_refusal_names_the_rule_even_after_an_unrelated_failure(self):
        """The first pairing of this cell has no room for a gate contact; a
        later one is finished, with contacts too close. The contact space is
        what stands between the config and a drawing."""
        cfg = self.config(S5L_AND_OR3, "s5l_or3_2", {}, {"row_height_nm": 4960, "channel_tracks": 4},
                          {"cont_space_nm": 360, "m1_space_nm": 150})
        with patch.object(gl, "_drawn_rule_violation", return_value=None):
            gl.generate(cfg)
        assert_place_error(self, cfg, "s5l_or3_2", "cont_space_nm=360 nm", cli=True)


def stepped_buf_cfg():
    """Issue #495's config: the committed one on a 4200 nm row with
    `finger_max_p` 1600, drawing only a drive-2 buffer. Its input inverter
    draws 500/800 nm fingers beside the 1000/1600 nm ones of its output
    inverter, so the preferred pairing steps each strip inside one chain, at
    the node the two devices share."""
    cfg = copy.deepcopy(CFG)
    cfg["layout"]["row_height_nm"] = 4200
    cfg["process"]["finger_max_p"] = 1600
    cfg["cells"] = [{"name": "x_buf_2", "family": "buf", "drive": 2, "inputs": ["A"], "outputs": {"X": "A"}}]
    return cfg


def gates_crossing_both_strips(S, lay):
    """A drawing's gate stripes, left to right: the gatpoly boxes that cross
    the NMOS and the PMOS strip alike."""
    low, high = lay["n_diff_y0_nm"], lay["row_height_nm"] - lay["p_diff_top_margin_nm"]
    return sorted((b for b in S.boxes if b[0] == "gatpoly" and b[2] <= low and b[4] >= high), key=lambda b: b[1])


def diffusion_heights(S, lay, gate, strip):
    """The heights the *merged* diffusion of `strip` has under `gate`: one per
    span of the gate between diffusion edges, the tallest run covering that
    span. A gate crossing one height gives a set of one."""
    edge = lay["n_diff_y0_nm"] if strip == "n" else lay["row_height_nm"] - lay["p_diff_top_margin_nm"]
    runs = [b for b in strip_runs(S, lay, strip) if b[1] < gate[3] and gate[1] < b[3]]
    xs = sorted({x for b in runs for x in (b[1], b[3]) if gate[1] < x < gate[3]} | {gate[1], gate[3]})
    return {max(b[4] - edge if strip == "n" else edge - b[2] for b in runs if b[1] <= x0 and x1 <= b[3])
            for x0, x1 in zip(xs, xs[1:])}


class GateOverDiffusionStep(unittest.TestCase):
    """Issue #495: where a chain steps from a taller device to a shorter one,
    the taller run reaches `cont_nm / 2 + activ_enc_cont_nm` (150 nm as
    shipped) past the node they share, and the next gate starts
    `gate_pitch_nm / 2 - poly_width_nm / 2` (145 nm) from it: 5 nm of the
    taller diffusion lie under that gate. No width or space measures it and
    DRC is clean; only LVS reports the device it makes. The finished-drawing
    check refuses it by name, on the merged diffusion, and the next pairing
    is tried."""

    STEP = "two diffusion heights lie under one gate"

    def test_buf_2_places_with_one_diffusion_height_under_every_gate(self):
        """The CLI draws the cell: two gates, the two columns its four
        one-finger devices share, each over one height in each strip."""
        cfg = stepped_buf_cfg()
        lay = cfg["layout"]
        with run_config(cfg) as (r, gds):
            self.assertEqual(r.returncode, 0, r.stderr)
            S = types.SimpleNamespace(boxes=gds_rectangles((gds / "x_buf_2.gds").read_bytes(), lay))
        self.assertEqual([((g[1], g[3]), sorted(diffusion_heights(S, lay, g, "n")), sorted(diffusion_heights(S, lay, g, "p")))
                          for g in gates_crossing_both_strips(S, lay)],
                         [((565, 695), [500], [800]), ((2245, 2375), [1000], [1600])])

    def test_without_the_check_the_preferred_pairing_draws_the_step(self):
        """The drawing the check refuses, seen with the check stubbed off the
        way `gen_controls.forced_strip_profile` stubs it: the issue's gate at
        x 565..695, with the taller diffusion under its last 5 nm. The next
        gate overlaps the same two rectangles too, but the shorter one lies
        inside the taller there, so one height is under it."""
        cfg = stepped_buf_cfg()
        with patch.object(gl, "_drawn_rule_violation", return_value=None):
            files = gl.generate(cfg)
        S = types.SimpleNamespace(boxes=gds_rectangles(files["x_buf_2.gds"], cfg["layout"]))
        gates = gates_crossing_both_strips(S, cfg["layout"])
        heights = [diffusion_heights(S, cfg["layout"], g, "n") for g in gates]
        self.assertEqual([((g[1], g[3]), sorted(h)) for g, h in zip(gates, heights)],
                         [((565, 695), [500, 1000]), ((985, 1115), [1000])])
        self.assertEqual(diffusion_heights(S, cfg["layout"], gates[0], "p"), {800, 1600})
        self.assertEqual(diffusion_heights(S, cfg["layout"], gates[1], "p"), {1600})

    def test_the_step_is_refused_by_name_and_the_next_pairing_places(self):
        """The NMOS step edge is x 690 nm, over y 900..1400 nm (400 + 500 to
        400 + 1000). The pairing that then places keeps the two inverters
        apart with a diffusion break: a refusal costs width, not placement."""
        cfg = stepped_buf_cfg()
        cell, proc, lay = cfg["cells"][0], cfg["process"], cfg["layout"]
        built = gl.gn.build(cell, proc, gl.gn.contact_floor_nm(lay))
        ndevs, pdevs = [d for d in built.devices if d[0] == "n"], [d for d in built.devices if d[0] == "p"]
        with self.assertRaises(gl._DrawnRuleError) as cm:
            gl._layout_pairing(cell, proc, lay, ndevs, pdevs, next(gl.order_strips(ndevs, pdevs)))
        self.assertIn(self.STEP, str(cm.exception))
        self.assertIn("at x 690 nm over y 900..1400 nm", str(cm.exception))
        self.assertEqual(gl.layout_cell(cell, proc, lay)[1], 7 * 420)

    def test_the_check_measures_the_merged_diffusion(self):
        """(what, shapes, where the message puts the edge) -- None where no
        gate covers a side edge. Every width and space is switched off: the
        table is about the step alone. The diffusion steps up at x = 40, its
        edge over y 20..40, unless the row says otherwise."""
        a, g = "activ", "gatpoly"
        low, high = [(a, 0, 0, 40, 20)], [(a, 40, 0, 90, 40)]
        rows = [
            ("a gate crosses the short run", low + high + [(g, 10, -10, 30, 50)], None),
            ("a gate crosses the tall one", low + high + [(g, 50, -10, 70, 50)], None),
            ("the gate begins on the edge, so does not cross it", low + high + [(g, 40, -10, 60, 50)], None),
            ("the gate clears the diffusion in y", low + high + [(g, 30, 45, 50, 60)], None),
            ("the short box lies inside the tall one", [(a, 0, 0, 90, 40), (a, 0, 0, 40, 20), (g, 30, -10, 50, 50)], None),
            ("a gate covers the edge", low + high + [(g, 30, -10, 50, 50)], "at x 40 nm over y 20..40 nm"),
            ("two gate boxes stacked: one gate", low + high + [(g, 30, -10, 50, 30), (g, 30, 30, 50, 50)],
             "at x 40 nm over y 20..40 nm"),
            ("two gate boxes side by side: one gate", low + high + [(g, 30, -10, 40, 50), (g, 40, -10, 50, 50)],
             "at x 40 nm over y 20..40 nm"),
            ("a PMOS strip, its outer edge on top", [(a, 0, 20, 40, 60), (a, 40, 0, 90, 60), (g, 30, -10, 50, 70)],
             "at x 40 nm over y 0..20 nm"),
        ]
        for what, boxes, edge in rows:
            with self.subTest(what):
                found = gl._drawn_rule_violation(boxes, dict.fromkeys(gl.RULE_KEYS, 0))
                if edge is None:
                    self.assertIsNone(found)
                else:
                    self.assertIn(self.STEP, found)
                    self.assertIn(edge, found)

    def test_a_step_clear_of_the_gates_is_still_drawn(self):
        """and2's mixed-width NMOS strip at pitch 840 is a monotone step that
        ends clear of every gate: the step is drawn, and each of the three
        gates crosses one height."""
        cfg = wide_cfg()
        S, _, _ = gl.layout_cell(cfg["cells"][0], cfg["process"], cfg["layout"])
        self.assertEqual([b[4] - b[2] for b in strip_runs(S, cfg["layout"], "n")], [1000, 500])
        gates = gates_crossing_both_strips(S, cfg["layout"])
        self.assertEqual(len(gates), 3)
        for gate in gates:
            for strip in ("n", "p"):
                self.assertEqual(len(diffusion_heights(S, cfg["layout"], gate, strip)), 1, (gate[1], gate[3], strip))


class FakeProcess(unittest.TestCase):
    """A second process (different names, layers, geometry) needs no code change."""

    def test_fake_process(self):
        cfg = fake_process_cfg()
        lay = cfg["layout"]
        lay["layers"] = {k: [50 + i, 3] for i, k in enumerate(lay["layers"])}
        base, fake = CFG_FILES, gl.generate(cfg)
        self.assertEqual(set(base), set(fake))
        self.assertNotEqual(base["sg13g2_inv_1.gds"], fake["sg13g2_inv_1.gds"])
        layers = {(l, d) for data in fake.values() for l, d, _, _ in read_gds_boxes(data)}
        self.assertTrue(all(l >= 50 and d == 3 for l, d in layers))
        S, W, H = gl.layout_cell(cfg["cells"][0], cfg["process"], lay)
        self.assertEqual((W, H), (3 * 600, 4800))


class OutputStageSizingLayout(unittest.TestCase):
    """A `sizing.output_stage` override reaches the drawing through the `build`
    the netlist uses (issue #469), on the fixture that reproduces the consumer's
    case (design/tests/fixtures/s5l_output_pmos.json: the 40-cell SG13CMOS5L
    catalog, its process and its one-track row, output PMOS 1680 nm on NAND3,
    NAND3B and NAND4). Each cell is drawn alone under the fixture's own
    override and its outcome is recorded. The three consumer cells draw each
    output PMOS as two 840 nm fingers at their baseline width (issue #530),
    with committed DRC and LVS evidence under layout/{drc,lvs}/output-stage/.
    The layout never falls back to the unresized cell."""

    PROC, LAY = S5L_OUTPUT_PMOS["process"], S5L_OUTPUT_PMOS["layout"]
    LAYERS = {k: tuple(v) for k, v in LAY["layers"].items()}
    # cell -> width_nm (baseline, 1680 nm output PMOS): the cells of the catalog the wider pull-up still fits
    PLACES = {"s5l_inv_1": (1260, 1680), "s5l_nand2_1": (3780, 3780), "s5l_buf_1": (1680, 3360)}
    # the consumer's three: (width_nm, NMOS channels of 740 nm, resized PMOS
    # channels of 840 nm, other PMOS channels of 1120 nm). The width is the
    # baseline's. NAND3B's one 1120 nm PMOS is its input inverter.
    CONSUMER = {
        "s5l_nand3_1": (4620, 9, 6, 0),
        "s5l_nand3b_1": (6300, 10, 6, 1),
        "s5l_nand4_1": (11340, 16, 8, 0),
    }

    def alone(self, name, sizing=True):
        """The fixture reduced to its cell `name`: with `sizing`, the selector
        that sizes it kept as written (by cell, or by family); else no override."""
        cfg = copy.deepcopy(S5L_OUTPUT_PMOS)
        cell = cfg["cells"] = [cell_named(name, cfg["cells"])]
        if not sizing:
            del cfg["sizing"]
            return cfg
        stage = cfg["sizing"]["output_stage"]
        for form, key in (("cells", "name"), ("families", "family")):
            stage[form] = {n: rule for n, rule in stage.get(form, {}).items() if n == cell[0][key]}
        cfg["sizing"]["output_stage"] = {form: rules for form, rules in stage.items() if rules}
        return cfg

    def sized(self, name):
        """The fixture's cell `name` alone with its family's output PMOS at 1680 nm."""
        cfg = self.alone(name, sizing=False)
        cfg["sizing"] = {"output_stage": {"families": {cfg["cells"][0]["family"]: {"unit_p_nm": 1680}}}}
        return cfg

    def pmos_fingers(self, shapes, height):
        """The drawn PMOS finger widths: the PMOS diffusion's activ heights beyond the tap band's."""
        floor = gl.gn.contact_floor_nm(self.LAY)
        return {b[4] - b[2] for b in shapes.boxes if b[0] == "activ" and b[2] > height // 2 and b[4] - b[2] > floor}

    def test_a_resized_cell_that_fits_is_drawn_with_the_resized_fingers(self):
        """The override reaches the drawing: the GDS differs from the baseline,
        the cell width grows where the fold needs columns, and the drawn PMOS
        fingers are the built devices' -- buf_1 grows only its output
        inverter (1680 nm in two fingers), its internal stage keeping the unit width."""
        draw = lambda cfg: gl.layout_cell(cfg["cells"][0], self.PROC, self.LAY, gl.gn.output_stage_units(cfg, cfg["cells"][0]))  # noqa: E731
        for name, widths in self.PLACES.items():
            with self.subTest(cell=name):
                base, sized = self.alone(name, sizing=False), self.sized(name)
                S0, W0, H0 = draw(base)
                S1, W1, H1 = draw(sized)
                self.assertEqual(((W0, H0), (W1, H1)), ((widths[0], 3360), (widths[1], 3360)))
                built = gl.gn.build(sized["cells"][0], self.PROC, gl.gn.contact_floor_nm(self.LAY), gl.gn.output_stage_units(sized, sized["cells"][0]))
                self.assertEqual(self.pmos_fingers(S1, H1), {w // ng for k, _, _, _, w, ng in built.devices if k == "p"})
                self.assertIn(840, self.pmos_fingers(S1, H1))
                self.assertNotIn(840, self.pmos_fingers(S0, H0))
                gds = gl.generate(sized)
                self.assertEqual(gds, {f"{name}.gds": gl.gds_bytes(name, S1, self.LAYERS)})
                self.assertNotEqual(gds[f"{name}.gds"], gl.generate(base)[f"{name}.gds"])
        S, _, _ = draw(self.sized("s5l_buf_1"))
        self.assertEqual(self.pmos_fingers(S, 3360), {1120, 840})

    def channels(self, shapes, height):
        """Drawn (NMOS, PMOS) channel widths: each gate stripe's crossings of
        each strip's diffusion, the tap bands crossing none."""
        boxes = lambda layer: [b[1:] for b in shapes.boxes if b[0] == layer]  # noqa: E731
        found = [Counter(), Counter()]
        for px0, py0, px1, py1 in set(boxes("gatpoly")):
            heights = {(ay0, ay1) for ax0, ay0, ax1, ay1 in boxes("activ")
                       if ax0 <= px0 and px1 <= ax1 and py0 < ay0 and ay1 < py1}
            for ay0, ay1 in heights:
                found[ay0 > height // 2][ay1 - ay0] += 1
        return found

    def test_the_consumer_cells_draw_two_840_nm_fingers_per_output_pmos(self):
        """Reference and drawing agree: every resized device is ng=2 in the
        netlist and two 840 nm channels in the layout; every other width stays."""
        for name, (width, nmos, resized, other) in self.CONSUMER.items():
            with self.subTest(cell=name):
                cfg, plain = self.alone(name), self.alone(name, sizing=False)
                cell = cfg["cells"][0]
                units = gl.gn.output_stage_units(cfg, cell)
                self.assertEqual(units, {"n": None, "p": 1680, "keep_fingers": True})
                floor = gl.gn.contact_floor_nm(self.LAY)
                built = gl.gn.build(cell, self.PROC, floor, units)
                before = gl.gn.build(cell, self.PROC, floor)
                self.assertEqual([d[:4] for d in built.devices], [d[:4] for d in before.devices])
                self.assertEqual({d[4:] for d in built.devices if d[0] == "p" and d[1] == "Y"}, {(1680, 2)})
                self.assertEqual([d for d in built.devices if d[0] == "n" or d[1] != "Y"],
                                 [d for d in before.devices if d[0] == "n" or d[1] != "Y"])
                S, W, H = gl.layout_cell(cell, self.PROC, self.LAY, units)
                self.assertEqual((W, H), (width, 3360))
                self.assertEqual(gl.layout_cell(plain["cells"][0], self.PROC, self.LAY)[1:], (width, 3360))
                self.assertEqual(self.channels(S, H), [Counter({740: nmos}), Counter({840: resized}) + Counter({1120: other})])

    def test_without_keep_fingers_shared_folds_still_place(self):
        """These cells fit one channel track only with the output devices on
        their gates' shared fold, under the cap or over it, with one device
        kind resized or both."""
        for name, rule in (("s5l_nand2_1", {"unit_p_nm": 1120}), ("s5l_nand2_1", {"unit_p_nm": 1140}),
                           ("s5l_nor2_1", {"unit_n_nm": 740}),
                           ("s5l_nand2_1", {"unit_n_nm": 1480, "unit_p_nm": 2240}),
                           ("s5l_a21oi_1", {"unit_n_nm": 1480, "unit_p_nm": 2240}),
                           ("s5l_a21oi_2", {"unit_n_nm": 1480, "unit_p_nm": 2240}),
                           ("s5l_buf_1", {"unit_n_nm": 1680, "unit_p_nm": 2520}),
                           ("s5l_inv_2", {"unit_n_nm": 2520, "unit_p_nm": 1680})):
            with self.subTest(cell=name, rule=rule):
                cfg = self.alone(name, sizing=False)
                cfg["sizing"] = {"output_stage": {"cells": {name: rule}}}
                self.assertEqual(list(gl.generate(cfg)), [f"{name}.gds"])

    def test_the_committed_evidence_is_what_the_generators_produce(self):
        """Tool-free (CI has no klt): the committed GDS and reference netlist
        regenerate byte for byte from the fixture, and the DRC and LVS reports
        grade those bytes."""
        drc_dir, lvs_dir = LAYOUT / "drc" / "output-stage", LAYOUT / "lvs" / "output-stage"
        for name in self.CONSUMER:
            with self.subTest(cell=name):
                cfg = self.alone(name)
                gds = (drc_dir / f"{name}.gds").read_bytes()
                spice = (lvs_dir / f"{name}.spice").read_bytes()
                self.assertEqual(gl.generate(cfg), {f"{name}.gds": gds})
                self.assertEqual(gl.gn.generate(cfg, f"{name}.json")[f"{name}.spice"].encode(), spice)
                drc = json.loads((drc_dir / f"{name}.json").read_text())
                self.assertEqual((drc["status"], drc["violation_count"], drc["deck"]), ("clean", 0, "sg13cmos5l"))
                self.assertEqual(drc["provenance"]["input"]["content_hash"], "sha256:" + hashlib.sha256(gds).hexdigest())
                lvs = json.loads((lvs_dir / f"{name}.json").read_text())
                self.assertEqual((lvs["status"], lvs["error_count"], lvs["body_verification"]["status"]),
                                 ("match", 0, "verified"))
                self.assertEqual(lvs["counts"]["devices"]["matched"], lvs["counts"]["devices"]["reference"])
                self.assertEqual(lvs["environment"]["layout_sha256"], hashlib.sha256(gds).hexdigest())
                self.assertEqual(lvs["environment"]["reference_sha256"], hashlib.sha256(spice).hexdigest())

    def test_invalid_sizing_exits_2_on_the_shared_validation_path(self):
        """A selector naming no cell of the config is refused before any GDS is
        written, with the path the netlist generator refuses it by."""
        cfg = self.alone("s5l_nand3_1")
        cfg["sizing"] = {"output_stage": {"cells": {"s5l_nand3_1": {"unit_p_nm": 1680}},
                                          "families": {"nand9": {"unit_p_nm": 1680}}}}
        with run_config(cfg) as (r, gds):
            self.assertEqual((r.returncode, r.stdout), (2, ""))
            self.assertIn("sizing.output_stage.families['nand9']: the config has no family 'nand9'", r.stderr)
            self.assertFalse(gds.exists())


class MaximalDeckKeys(unittest.TestCase):
    """Issue #494: the keys a cell needs to pass the PDK's maximal SG13G2 deck,
    each opt-in so a config that omits it keeps its committed bytes.

    `routing_grid_nm` separates row 2's grid from the gate pitch, so a pitch
    wide enough for `Cnt.f` leaves every pin on 0.42 um. `cont_to_poly_nm`
    (Cnt.f) is refused at a pitch too small for it and measured on the
    finished shapes; `m1_enc_cont_nm` (M1.c1) widens every contact landing
    and is measured on the finished Metal1; `m1_min_area_nm2` (M1.d) is
    measured on the merged Metal1 and sizes the gate pads' routes."""

    def alone(self, layout=None, rules=None):
        cfg = one_cell_cfg(cell_named("sg13g2_nand2_1"), CFG)
        cfg["layout"].update(layout or {})
        cfg["layout"]["rules"].update(rules or {})
        return cfg

    def test_the_routing_grid_is_the_pitch_unless_a_config_sets_it(self):
        self.assertEqual(gl.routing_grid_nm(CFG["layout"]), CFG["layout"]["gate_pitch_nm"])
        self.assertEqual(gl.routing_grid_nm({**CFG["layout"], "routing_grid_nm": 420}), 420)
        for bad in (0, -420, 4.2, "420", True, None):
            with self.subTest(routing_grid_nm=bad):
                assert_bad_config(self, lambda c, bad=bad: c["layout"].update(routing_grid_nm=bad))

    def test_the_optional_rules_are_positive_ints_when_present(self):
        for key in gl.OPTIONAL_RULE_KEYS:
            for bad in (0, -1, 1.5, "1", True):
                with self.subTest(key=key, value=bad):
                    assert_bad_config(self, lambda c, key=key, bad=bad: c["layout"]["rules"].update({key: bad}))

    def test_nwell_to_edges_is_a_flag(self):
        assert_bad_config(self, lambda c: c["layout"].update(nwell_to_edges="yes"))

    def test_a_pitch_too_small_for_a_contact_beside_a_gate_is_refused_by_name(self):
        """Cnt.f: 420 nm leaves 65 nm between a diffusion contact and the gate
        beside it (the issue's baseline), 110 nm are asked for."""
        cfg = self.alone(rules={"cont_to_poly_nm": 110})
        assert_place_error(self, cfg, "gate pitch 420 nm leaves 65 nm", "cont_to_poly_nm=110 nm", cli=True)
        self.assertEqual(510 // 2 - 65 - 80, 110)  # the least pitch that passes

    def test_without_the_key_the_shipped_pitch_still_places(self):
        """The key is opt-in: the committed config names none of them and its
        four cells draw as before."""
        self.assertFalse(set(gl.OPTIONAL_RULE_KEYS) & set(CFG["layout"]["rules"]))
        self.assertNotIn("routing_grid_nm", CFG["layout"])
        self.assertEqual(CFG_FILES, gl.generate(copy.deepcopy(CFG)))

    def test_the_landing_is_one_endcap_wider_on_each_side(self):
        """A diffusion contact's Metal1 is 160 nm wide as shipped and 260 nm
        with a 50 nm endcap, and still ends flush on its last contact: three
        sides held is all M1.c1 asks of a wire that ends there."""
        for base, rules, landing in ((CFG, {}, 160), (PILOT, {"m1_enc_cont_nm": 50}, 260)):
            with self.subTest(landing=landing):
                cfg = one_cell_cfg(cell_named("sg13g2_nand2_1"), base)
                cfg["layout"]["rules"].update(rules)
                S, _, _ = layout_of(cfg["cells"][0], cfg)
                metal = [b[1:] for b in S.boxes if b[0] == "metal1"]
                low, high = cfg["layout"]["n_diff_y0_nm"], cfg["layout"]["n_diff_y0_nm"] + 1000
                widths = {min(b[2] - b[0] for b in metal
                              if b[0] <= (c[1] + c[3]) // 2 <= b[2] and b[1] <= (c[2] + c[4]) // 2 <= b[3])
                          for c in S.boxes if c[0] == "cont" and low < (c[2] + c[4]) // 2 < high}
                self.assertEqual(widths, {landing})

    def test_m1_endcap_enclosure_is_measured_on_the_merged_metal(self):
        """(what, Metal1 boxes, None where the contact is held) -- one contact
        at (0, 0) and a 50 nm endcap."""
        m, c = "metal1", "cont"
        rows = [
            ("a wire flush on three sides", [(c, 0, 0, 160, 160), (m, 0, 0, 160, 500)], 1),
            ("a landing one endcap wider", [(c, 0, 0, 160, 160), (m, -50, 0, 210, 500)], None),
            ("a contact on a rail", [(c, 100, 0, 260, 160), (m, 0, 0, 1000, 160)], None),
            ("the shipped gate pad", [(c, 400, 1860, 560, 2020), (m, 340, 1860, 560, 2020), (m, 340, 1860, 500, 2130)], 1),
            ("a landing that drops below the contact", [(c, 0, 0, 160, 160), (m, 0, -50, 160, 210)], None),
        ]
        for what, boxes, held in rows:
            with self.subTest(what):
                found = gl._m1_enclosure_violation(boxes, 50)
                if held is None:
                    self.assertIsNone(found)
                else:
                    self.assertIn(f"by 50 nm on {held} side(s) only", found)
                    self.assertIn("under m1_enc_cont_nm=50 nm", found)
        self.assertIsNone(gl._m1_enclosure_violation(rows[0][1], 0))

    def test_m1_area_is_measured_on_the_merged_metal(self):
        m = "metal1"
        big = (m, 0, 0, 300, 300)
        self.assertIsNone(gl._m1_area_violation([big], 90000))
        self.assertIsNone(gl._m1_area_violation([(m, 0, 0, 300, 150), (m, 0, 150, 300, 300)], 90000))
        found = gl._m1_area_violation([big, (m, 1000, 0, 1160, 160)], 90000)
        self.assertIn("at (1000, 0) is 25600 nm2, under m1_min_area_nm2=90000", found)
        self.assertIsNone(gl._m1_area_violation([big, (m, 1000, 0, 1160, 160)], 25600))

    def test_the_gate_pads_reach_the_minimum_area_only_by_the_rule(self):
        """M1.d: without `m1_min_area_nm2` the generator draws the pilot's
        second gate pad as 77 000 nm2 of Metal1 in the 280 nm its track and the
        PMOS stub leave it; with the rule that route is not offered and the
        pad drops toward the channel floor instead."""
        cfg = copy.deepcopy(PILOT)
        cfg["layout"]["rules"].pop("m1_min_area_nm2")
        S, _, _ = layout_of(cfg["cells"][0], cfg)
        self.assertIn("is 77000 nm2, under m1_min_area_nm2=90000", gl._m1_area_violation(S.boxes, 90000))
        S, _, _ = layout_of(PILOT["cells"][0], PILOT)
        self.assertIsNone(gl._m1_area_violation(S.boxes, 90000))


class AbuttedPilot(unittest.TestCase):
    """Issue #494: the abutted placements `layout/pilot/abut.py` composes, and
    the DRC reports on them. Tool-free. The pilot FAILS every placement (row
    0005-R2, proposed only); spec 0005 records that, so a later clean result must be a new record."""

    # (curated, maximal) violation counts per GDS
    COUNTS = {"pilot_row": (2, 2), "pilot_row_my": (2, 2), "pilot_vss": (5, 2), "pilot_vdd": (6, 5),
              "shipped_row": (2, 76), "shipped_row_my": (2, 76), "shipped_vss": (0, 76), "shipped_vdd": (0, 74)}

    def test_the_committed_placements_are_fresh(self):
        r = subprocess.run([sys.executable, str(PILOT_ROOT / "abut.py"), "--check"], capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, "abut: 8 GDS fresh\n"), r.stderr)

    def test_the_neighbour_s_pins_on_the_common_grid_read_as_recorded(self):
        """Spec 0005-R2: 2320 nm is not a multiple of 420 nm, so the pilot's
        side-by-side neighbours leave the grid; 1680 nm is, so the shipped
        settings' do not."""
        sys.path.insert(0, str(PILOT_ROOT))
        self.addCleanup(sys.path.remove, str(PILOT_ROOT))
        import abut

        found = abut.off_grid_pins()
        self.assertEqual(set(found), set(self.COUNTS))
        self.assertEqual({n: [p[0] for p in pins] for n, pins in found.items() if pins},
                         {n: ["A", "B", "VDD", "VSS", "Y"] for n in ("pilot_row", "pilot_row_my")})
        for name, offset in (("pilot_row", 220), ("pilot_row_my", 20)):
            self.assertEqual({(x % 420, y % 420) for _, x, y in found[name]}, {(offset, 0)}, name)
        self.assertIn(("A", 2740, 2100), found["pilot_row"])
        self.assertIn(("A", 4220, 2100), found["pilot_row_my"])

    def test_each_report_grades_its_gds_and_reads_as_recorded(self):
        for name, counts in self.COUNTS.items():
            gds = (PILOT_ROOT / "abut" / f"{name}.gds").read_bytes()
            sha = "sha256:" + hashlib.sha256(gds).hexdigest()
            for suffix, count in zip((".json", ".maximal.json"), counts):
                with self.subTest(report=name + suffix):
                    d = json.loads((PILOT_ROOT / "abut" / "drc" / (name + suffix)).read_text())
                    self.assertEqual(d["provenance"]["input"]["content_hash"], sha)
                    self.assertEqual((d["status"], d["violation_count"]),
                                     ("violations" if count else "clean", count))
                    if suffix == ".maximal.json":
                        self.assertEqual(d["provenance"]["deck"]["content_hash"], MaximalDeckPilot.MAXIMAL_DECK)
                        self.assertTrue(d["coverage_assertion"]["satisfied"])


class MaximalDeckPilot(unittest.TestCase):
    """Issue #494's pilot: `sg13g2_nand2_1` drawn by the generator from
    `layout/pilot/config.json` at a 580 nm gate pitch on the 0.42 um routing
    grid, and the evidence committed under `layout/pilot/` -- tool-free, as
    CI has no klt: every report is read and hashed against the bytes it
    graded."""

    FIVE = ["Cnt.f", "M1.c1", "M1.d", "pSD.i", "pSD.j"]
    MAXIMAL_DECK = "sha256:9516612355c2d96aaffd15281727816b52cda43beffbcc54df42488aaac812db"

    @classmethod
    def setUpClass(cls):
        cls.cfg = json.loads((PILOT_ROOT / "config.json").read_text())
        cls.gds = (PILOT_ROOT / "gds" / "sg13g2_nand2_1.gds").read_bytes()
        cls.sha = "sha256:" + hashlib.sha256(cls.gds).hexdigest()
        cls.curated = json.loads((PILOT_ROOT / "drc" / "sg13g2_nand2_1.json").read_text())
        cls.maximal = json.loads((PILOT_ROOT / "drc" / "sg13g2_nand2_1.maximal.json").read_text())
        cls.lvs = json.loads((PILOT_ROOT / "lvs" / "sg13g2_nand2_1.json").read_text())
        cls.netlist = (PILOT_ROOT / "lvs" / "netlists" / "sg13g2_nand2_1.spice").read_bytes()

    def test_the_committed_gds_is_the_generator_s_byte_for_byte(self):
        self.assertEqual(gl.generate(copy.deepcopy(self.cfg)), {"sg13g2_nand2_1.gds": self.gds})
        r = run("--config", str(PILOT_ROOT / "config.json"), "--check")
        self.assertEqual((r.returncode, r.stdout), (0, "gen_layouts: 1 GDS fresh\n"))

    def test_rows_1_2_and_4_hold_at_the_wider_pitch(self):
        lay = self.cfg["layout"]
        S, W, H = layout_of(self.cfg["cells"][0], self.cfg)
        self.assertEqual((H, lay["row_height_nm"]), (8 * 420, 8 * 420))
        self.assertEqual((lay["routing_grid_nm"], W), (420, 4 * lay["gate_pitch_nm"]))
        self.assertEqual(off_grid_labels(S, lay["routing_grid_nm"]), [])
        self.assertEqual(sorted(l[3] for l in S.labels), ["A", "B", "VDD", "VSS", "Y"])
        # The wider pitch is what Cnt.f asks for: 290 - 65 - 80 = 145 nm.
        self.assertGreaterEqual(lay["gate_pitch_nm"] // 2 - lay["rules"]["poly_width_nm"] // 2 - 80, 110)

    def test_the_shipped_cells_are_untouched_and_still_fail_the_five_rules(self):
        r = run("--config", str(CONFIG), "--check")
        self.assertEqual(r.returncode, 0, r.stderr)
        control = self.maximal["negative_control"]
        self.assertEqual((control["file"], control["status"], control["violation_count"]),
                         ({"path": "layout/gds/sg13g2_nand2_1.gds", "scope": "repo"}, "passed", 37))
        self.assertEqual(sorted(control["rules_found"]), self.FIVE)

    def test_the_pilot_is_clean_on_the_curated_deck(self):
        drc = self.curated
        self.assertEqual((drc["status"], drc["violation_count"], drc["deck"]), ("clean", 0, "sg13g2"))
        self.assertEqual(drc["file"], {"path": "layout/pilot/gds/sg13g2_nand2_1.gds", "scope": "repo"})
        self.assertEqual(drc["provenance"]["input"]["content_hash"], self.sha)
        # What "DRC clean" means on this deck: the five rules are not modelled.
        self.assertTrue(set(self.FIVE) <= set(drc["coverage"]["unmodeled_rules"]))

    def test_the_pilot_is_clean_on_the_maximal_deck(self):
        drc = self.maximal
        self.assertEqual((drc["status"], drc["violation_count"], drc["engine"]), ("clean", 0, "klayout"))
        self.assertEqual(drc["file"], {"path": "layout/pilot/gds/sg13g2_nand2_1.gds", "scope": "repo"})
        self.assertEqual(drc["provenance"]["input"]["content_hash"], self.sha)
        self.assertTrue(drc["deck"].endswith("/ihp-sg13g2/libs.tech/klayout/tech/drc/rule_decks/sg13g2_maximal.drc"))
        self.assertEqual(drc["provenance"]["deck"]["content_hash"], self.MAXIMAL_DECK)
        self.assertEqual(drc["provenance"]["klayout_version"], "0.30.12")
        # Every category the deck declares ran: 272 names, none missing.
        self.assertIs(drc["coverage_assertion"]["satisfied"], True)
        self.assertEqual((drc["coverage_assertion"]["missing_names"], drc["coverage_assertion"]["unexpected_names"]),
                         ([], []))

    def test_the_shipped_inverters_fail_the_maximal_deck_as_recorded(self):
        for cell, count in (("inv_1", 15), ("inv_2", 28), ("inv_4", 50)):
            with self.subTest(cell=cell):
                name = f"sg13g2_{cell}"
                drc = json.loads((PILOT_ROOT / "drc" / "shipped" / f"{name}.maximal.json").read_text())
                gds = (PILOT_ROOT.parent / "gds" / f"{name}.gds").read_bytes()
                self.assertEqual((drc["status"], drc["violation_count"]), ("violations", count))
                self.assertEqual(sorted(drc["rule_counts"]), self.FIVE)
                self.assertEqual(drc["provenance"]["input"]["content_hash"],
                                 "sha256:" + hashlib.sha256(gds).hexdigest())
                self.assertEqual(drc["provenance"]["deck"]["content_hash"], self.MAXIMAL_DECK)
                self.assertIs(drc["coverage_assertion"]["satisfied"], True)

    def test_the_signoff_report_qualifies_the_shipped_cells_drc_claim(self):
        report = json.loads((PILOT_ROOT.parents[1] / "manifests" / "signoff-report.json").read_text())
        item = next(i for i in report["items"] if (i["id"], i["partition"]) == (3, "analog"))
        for word in ["curated klt sg13g2 deck only", "sg13g2_maximal.drc", *self.FIVE]:
            self.assertIn(word, item["partition_boundary"])

    def test_the_status_surfaces_agree_with_the_record(self):
        """A flip of spec 0005's status line reaches every place that repeats it."""
        root = PILOT_ROOT.parents[1]
        status = "RATIFIED (0005-R1); 0005-R2 proposed"
        for path in ("spec/0005-maximal-drc-deck.md", "spec/README.md", "STATUS.md", "layout/README.md"):
            with self.subTest(path=path):
                self.assertIn(status, (root / path).read_text())
        for path in ("manifests/sg13g2-stdcells.json", "manifests/signoff-report.json",
                     "manifests/signoff-report.txt"):
            with self.subTest(path=path):
                text = (root / path).read_text()
                self.assertIn("spec 0005 row 0005-R1, RATIFIED", text)
                self.assertNotIn("spec 0005, proposed", text)

    def test_the_pilot_matches_its_netlist(self):
        lvs = self.lvs
        self.assertEqual((lvs["status"], lvs["error_count"], lvs["mismatch_count"]), ("match", 0, 0))
        self.assertEqual(lvs["layout"], {"path": "layout/pilot/gds/sg13g2_nand2_1.gds", "scope": "repo"})
        self.assertEqual(lvs["reference"], {"path": "layout/pilot/lvs/netlists/sg13g2_nand2_1.spice", "scope": "repo"})
        self.assertEqual(lvs["environment"]["layout_sha256"], self.sha.removeprefix("sha256:"))
        self.assertEqual(lvs["environment"]["reference_sha256"], hashlib.sha256(self.netlist).hexdigest())
        self.assertEqual(lvs["counts"]["nets"], {"layout": 6, "reference": 6, "matched": 6})
        self.assertEqual(lvs["counts"]["devices"], {"layout": 4, "reference": 4, "matched": 4})

    def test_the_pilot_keeps_the_shipped_netlist_s_devices(self):
        """No width changed: the two netlists differ in the header line that
        names their config, and nowhere else."""
        shipped = (LAYOUT / "lvs" / "netlists" / "sg13g2_nand2_1.spice").read_text().splitlines()
        pilot = self.netlist.decode().splitlines()
        self.assertEqual([l for l in pilot if not l.startswith("* sg13g2_nand2_1")],
                         [l for l in shipped if not l.startswith("* sg13g2_nand2_1")])
        self.assertEqual(gl.gn.render(self.cfg["cells"][0], self.cfg["process"], "config.json",
                                      gl.gn.contact_floor_nm(self.cfg["layout"])), self.netlist.decode())



class AbuttablePilot(unittest.TestCase):
    """Issue #529: the pilot redrawn with its body ties in a column off the
    rails, clean alone and abutted on both decks. Tool-free: the reports are
    read and hashed against the bytes they graded."""

    ROOT_ = PILOT_ROOT / "abuttable"
    PLACEMENTS = ("row", "row_my", "vss", "vdd", "row_left")

    @classmethod
    def setUpClass(cls):
        cls.cfg = json.loads((cls.ROOT_ / "config.json").read_text())
        cls.gds = cls.ROOT_ / "gds" / "sg13g2_nand2_1.gds"

    def reports(self):
        yield self.gds, self.ROOT_ / "drc" / "sg13g2_nand2_1"
        for case in self.PLACEMENTS:
            name = f"abuttable_{case}"
            yield self.ROOT_ / "abut" / f"{name}.gds", self.ROOT_ / "abut" / "drc" / name

    def test_the_cell_and_placements_are_fresh(self):
        self.assertEqual(gl.generate(copy.deepcopy(self.cfg)), {"sg13g2_nand2_1.gds": self.gds.read_bytes()})
        r = subprocess.run([sys.executable, str(PILOT_ROOT / "abut.py"), "--set", "abuttable", "--check"],
                           capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, "abut: 5 GDS fresh\n"), r.stderr)

    def test_every_pin_of_every_instance_is_on_the_grid(self):
        sys.path.insert(0, str(PILOT_ROOT))
        self.addCleanup(sys.path.remove, str(PILOT_ROOT))
        import abut

        S, W, H = layout_of(self.cfg["cells"][0], self.cfg)
        self.assertEqual((W, W % 420, H), (2940, 0, 3360))
        self.assertEqual(off_grid_labels(S, 420), [])
        found = abut.off_grid_pins(abut.ABUTTABLE_CONFIGS, abut.ABUTTABLE_CASES)
        self.assertEqual(found, {f"abuttable_{case}": [] for case in self.PLACEMENTS})

    def test_the_record_states_the_drawn_edges_and_the_curated_coverage(self):
        S, _, H = layout_of(self.cfg["cells"][0], self.cfg)
        well = min(b[1] for b in S.boxes if b[0] == "nwell")
        poly_y0 = min(b[2] for b in S.boxes if b[0] == "gatpoly")
        poly_y1 = max(b[4] for b in S.boxes if b[0] == "gatpoly")
        self.assertEqual((well, poly_y0, poly_y1, H), (-130, 220, 3140, 3360))
        text = " ".join((self.ROOT_ / "RECORD.md").read_text().split())
        self.assertIn(f"reaches {-well} nm past the left edge", text)
        self.assertIn(f"y = {poly_y0} and {poly_y1} nm", text)
        for _, stem in self.reports():
            coverage = json.loads(stem.with_name(stem.name + ".json").read_text())["coverage"]
            for key in ("rules_skipped", "deck_scope", "layers_in_stream_without_rules"):
                for item in coverage[key]:
                    self.assertIn(f"`{item}`", text, f"{stem.name}: {key}")

    def test_both_decks_read_clean_alone_and_abutted(self):
        for gds, stem in self.reports():
            sha = "sha256:" + hashlib.sha256(gds.read_bytes()).hexdigest()
            for suffix in (".json", ".maximal.json"):
                with self.subTest(report=stem.name + suffix):
                    d = json.loads(stem.with_name(stem.name + suffix).read_text())
                    self.assertEqual((d["status"], d["violation_count"]), ("clean", 0))
                    self.assertEqual(d["provenance"]["input"]["content_hash"], sha)
                    if suffix == ".maximal.json":
                        self.assertEqual(d["provenance"]["deck"]["content_hash"], MaximalDeckPilot.MAXIMAL_DECK)
                        self.assertIs(d["coverage_assertion"]["satisfied"], True)
                    else:
                        self.assertEqual(d["deck"], "sg13g2")

    def test_the_maximal_deck_verdict_carries_its_negative_control(self):
        d = json.loads((self.ROOT_ / "drc" / "sg13g2_nand2_1.maximal.json").read_text())
        control = d["negative_control"]
        self.assertEqual((control["status"], control["violation_count"], sorted(control["rules_found"])),
                         ("passed", 37, MaximalDeckPilot.FIVE))

    def test_the_cell_matches_its_netlist_with_its_bodies_tied(self):
        lvs = json.loads((self.ROOT_ / "lvs" / "sg13g2_nand2_1.json").read_text())
        netlist = (self.ROOT_ / "lvs" / "netlists" / "sg13g2_nand2_1.spice").read_bytes()
        self.assertEqual((lvs["status"], lvs["error_count"], lvs["mismatch_count"]), ("match", 0, 0))
        self.assertEqual(lvs["environment"]["layout_sha256"], hashlib.sha256(self.gds.read_bytes()).hexdigest())
        self.assertEqual(lvs["environment"]["reference_sha256"], hashlib.sha256(netlist).hexdigest())
        # Six nets: A, B, Y, the series node, VDD, VSS -- no floating body.
        self.assertEqual(lvs["counts"]["nets"], {"layout": 6, "reference": 6, "matched": 6})
        self.assertEqual(netlist.decode(), gl.gn.render(self.cfg["cells"][0], self.cfg["process"], "config.json",
                                                        gl.gn.contact_floor_nm(self.cfg["layout"])))

    def test_no_tie_comes_near_a_rail(self):
        """What lets a mirrored row share a rail: no diffusion or contact
        within half an activ or contact space of either row edge."""
        S, _, H = layout_of(self.cfg["cells"][0], self.cfg)
        R = self.cfg["layout"]["rules"]
        for layer, space in (("activ", R["activ_space_nm"]), ("cont", R["cont_space_nm"])):
            for _, _, y0, _, y1 in (b for b in S.boxes if b[0] == layer):
                self.assertTrue(space / 2 <= y0 and y1 <= H - space / 2, (layer, y0, y1))

    def test_ties_and_device_implants_keep_their_enclosures(self):
        """Every emitted rectangle, both tie types and both device strips, at
        the pilot settings and at ones that move the tie or its contacts."""
        for rules, column in (({}, 310), ({"tap_implant_enc_nm": 120}, 410),
                              ({"activ_enc_cont_nm": 75}, 340)):
            with self.subTest(rules=rules):
                cfg = copy.deepcopy(self.cfg)
                cfg["layout"]["rules"].update(rules)
                cfg["layout"]["tap_column_nm"] = column
                R = cfg["layout"]["rules"]
                S, _, _ = layout_of(cfg["cells"][0], cfg)
                boxes = {k: [b[1:] for b in S.boxes if b[0] == k] for k in ("activ", "cont", "nsd", "psd")}
                ties = sorted((a for a in boxes["activ"] if a[2] - a[0] < 500), key=lambda a: a[1])
                devices = sorted((a for a in boxes["activ"] if a not in ties), key=lambda a: a[1])
                self.assertEqual((len(ties), len(devices)), (2, 2))

                def margin(inner, outer):
                    return min(inner[0] - outer[0], inner[1] - outer[1], outer[2] - inner[2], outer[3] - inner[3])

                for shapes, implants, enc in ((ties, ("psd", "nsd"), R["tap_implant_enc_nm"]),
                                              (devices, ("nsd", "psd"), R["sd_enc_activ_nm"])):
                    for activ, implant in zip(shapes, implants):
                        best = max(margin(activ, i) for i in boxes[implant])
                        self.assertGreaterEqual(best, enc, (implant, activ))
                for tie in ties:
                    cuts = [c for c in boxes["cont"] if margin(c, tie) >= 0]
                    self.assertTrue(cuts, tie)
                    for cut in cuts:
                        self.assertGreaterEqual(margin(cut, tie), R["activ_enc_cont_nm"], (cut, tie))

    def test_a_column_too_narrow_for_both_implants_is_refused(self):
        for key, value in (("tap_column_nm", 300), ("tap_implant_enc_nm", 700)):
            with self.subTest(key=key, value=value):
                cfg = copy.deepcopy(self.cfg)
                (cfg["layout"] if key == "tap_column_nm" else cfg["layout"]["rules"])[key] = value
                with self.assertRaisesRegex(gl.PlaceError, "need a column of at least"):
                    layout_of(cfg["cells"][0], cfg)

    def test_the_well_encloses_the_pmos_strip_and_the_tie_at_the_row_edge(self):
        """The well ends on the row edge, so the top margin holds both
        enclosures or the placement is refused."""
        for rules, need in (({}, 310), ({"nwell_enc_nactiv_nm": 350}, 350)):
            with self.subTest(rules=rules):
                cfg = copy.deepcopy(self.cfg)
                cfg["layout"]["rules"].update(rules)
                R = cfg["layout"]["rules"]
                cfg["layout"]["p_diff_top_margin_nm"] = need
                S, _, H = layout_of(cfg["cells"][0], cfg)
                wells = [b[1:] for b in S.boxes if b[0] == "nwell"]
                pmos = [b[1:] for b in S.boxes if b[0] == "activ" and b[4] == H - need]
                self.assertEqual(len(pmos), 2)  # the strip and the well tie
                for activ in pmos:
                    enc = R["nwell_enc_nactiv_nm" if activ[2] - activ[0] < 500 else "nwell_enc_pactiv_nm"]
                    best = max(min(activ[0] - w[0], activ[1] - w[1], w[2] - activ[2], w[3] - activ[3])
                               for w in wells)
                    self.assertGreaterEqual(best, enc, activ)
                cfg["layout"]["p_diff_top_margin_nm"] = need - 10
                with self.assertRaisesRegex(gl.PlaceError, f"under the {need} nm n-well enclosure"):
                    layout_of(cfg["cells"][0], cfg)

    def test_tie_implants_that_would_overlap_in_the_channel_are_refused(self):
        """A column wide enough in x, so only the y clearance can refuse."""
        cfg = copy.deepcopy(self.cfg)
        cfg["layout"]["tap_column_nm"] = 2300
        # Implants this deep also come near the neighbour's across the edges;
        # a small psd space leaves the y clearance as the only thing tested.
        cfg["layout"]["rules"]["psd_space_nm"] = 40
        S, _, _ = layout_of(cfg["cells"][0], cfg)
        ties = sorted((b[1:] for b in S.boxes if b[0] == "activ" and b[3] - b[1] < 500), key=lambda a: a[1])
        channel = ties[1][1] - ties[0][3]
        cfg["layout"]["rules"]["tap_implant_enc_nm"] = channel // 2
        S, _, _ = layout_of(cfg["cells"][0], cfg)  # abutting is allowed
        cfg["layout"]["rules"]["tap_implant_enc_nm"] = 800
        with self.assertRaisesRegex(gl.PlaceError, "between the two ties"):
            layout_of(cfg["cells"][0], cfg)

    def test_a_cell_that_cannot_abut_itself_is_refused(self):
        """Each places alone; beside a copy it shorts or breaks a space."""
        for rules, layout, why in (
                # Gate poly reaches both rails and joins the mirrored row's.
                ({"poly_endcap_nm": 400}, {}, "across the VSS rail, gatpoly joins"),
                # Poly stops short of the rail but under poly_space_nm apart.
                ({"poly_endcap_nm": 320}, {}, "across the VSS rail.*gatpoly space"),
                # Tie implant under psd_space_nm from the neighbour's implant.
                ({"tap_implant_enc_nm": 380}, {"tap_column_nm": 2300}, "psd space")):
            with self.subTest(rules=rules):
                cfg = copy.deepcopy(self.cfg)
                cfg["layout"].update(layout)
                cfg["layout"]["rules"].update(rules)
                if why == "psd space":
                    # Another pairing fails the area rule first and would be
                    # the one reported.
                    del cfg["layout"]["rules"]["m1_min_area_nm2"]
                with self.assertRaisesRegex(gl.PlaceError, why):
                    layout_of(cfg["cells"][0], cfg)

    def test_each_abutment_direction_is_measured(self):
        """One implant square 50 nm inside each edge: 100 nm from its copy."""
        R = self.cfg["layout"]["rules"]
        W, H = 2000, 3000
        for box, why in (((50, 1000, 250, 1200), "left edge"), ((1750, 1000, 1950, 1200), "in a row|right edge"),
                         ((900, 50, 1100, 250), "VSS rail"), ((900, 2750, 1100, 2950), "VDD rail")):
            with self.subTest(box=box):
                self.assertRegex(gl._abutment_violation([("psd", *box)], [], W, H, R, ()), why)
        self.assertIsNone(gl._abutment_violation([("psd", 900, 1000, 1100, 1200)], [], W, H, R, ()))

    def test_values_off_the_grid_are_refused(self):
        for key, value in (("tap_column_nm", 311), ("cell_width_step_nm", 421), ("tap_implant_enc_nm", 31)):
            with self.subTest(key=key):
                cfg = copy.deepcopy(self.cfg)
                (cfg["layout"]["rules"] if key == "tap_implant_enc_nm" else cfg["layout"])[key] = value
                with self.assertRaisesRegex(ValueError, f"{key} must be a multiple of the 10 nm grid"):
                    gl.validate(cfg)

    def test_the_new_keys_are_checked(self):
        for drop in ("tap_column_nm", "tap_implant_enc_nm"):
            with self.subTest(without=drop):
                cfg = copy.deepcopy(self.cfg)
                (cfg["layout"] if drop == "tap_column_nm" else cfg["layout"]["rules"]).pop(drop)
                with self.assertRaisesRegex(ValueError, "go together"):
                    gl.validate(cfg)
        for key in ("tap_column_nm", "cell_width_step_nm"):
            for bad in (0, -1, 1.5, "1", True):
                with self.subTest(key=key, value=bad):
                    cfg = copy.deepcopy(self.cfg)
                    cfg["layout"][key] = bad
                    with self.assertRaises(ValueError):
                        gl.validate(cfg)

    def test_the_width_step_is_set_apart_from_the_pitch(self):
        cfg = copy.deepcopy(self.cfg)
        cfg["layout"]["cell_width_step_nm"] = 1680
        self.assertEqual(layout_of(cfg["cells"][0], cfg)[1], 3360)

TIE_ROOT = LAYOUT / "tie"
TIE_CFG = json.loads((TIE_ROOT / "config.json").read_text())
FOLDED_CELLS = FOLDED_CFG["cells"]
INVERTER_CELLS = [c for c in CFG["cells"] if c["family"] == "inv"]
TIE_KEYS = {"tap_column_nm": 320, "cell_width_step_nm": 420}
TIE_RULES = {"tap_implant_enc_nm": 40, "psd_min_area_nm2": 250000}
TIE_WIDTHS = {"sg13g2_inv_1": (1740, 2100), "sg13g2_inv_2": (2320, 2940), "sg13g2_inv_4": (3480, 4200),
              "sg13g2_nor2_1": (3480, 4200), "sg13g2_a21oi_1": (4640, 5040), "sg13g2_o21ai_1": (4060, 4620)}
TIE_PLACEMENTS = ("row", "row_my", "vss", "vdd", "row_left", "with_nand2_1", "after_nand2_1")
CURATED_DECK = "sha256:789879d45726d1c53e23e10c81beadab09be23121de330965428cb7df882d592"


def without_tie_keys(cfg):
    """`cfg` with the four tie-column keys dropped: the same cells, rail taps."""
    cfg = copy.deepcopy(cfg)
    for key in TIE_KEYS:
        cfg["layout"].pop(key, None)
    for key in TIE_RULES:
        cfg["layout"]["rules"].pop(key, None)
    return cfg


class TieColumnCells(unittest.TestCase):
    """Issue #539: `inv_1`, `inv_2`, `inv_4` (pattern plans) and `nor2_1`,
    `a21oi_1`, `o21ai_1` (maze plan) drawn with the tie column of issue #529,
    clean alone and abutted on both decks. Tool-free: the reports are read and
    hashed against the bytes they graded."""

    PLACEMENTS = TIE_PLACEMENTS

    @classmethod
    def setUpClass(cls):
        cls.cells = {c["name"]: c for c in TIE_CFG["cells"]}
        cls.plain = without_tie_keys(TIE_CFG)

    def drawn(self, name, cfg=None):
        return layout_of(self.cells[name], TIE_CFG if cfg is None else cfg)

    def placements_of(self, name):
        return [f"tie_{name.removeprefix('sg13g2_')}_{case}" for case in self.PLACEMENTS]

    def reports(self):
        for name in self.cells:
            yield TIE_ROOT / "gds" / f"{name}.gds", TIE_ROOT / "drc" / name
            for top in self.placements_of(name):
                yield TIE_ROOT / "abut" / f"{top}.gds", TIE_ROOT / "abut" / "drc" / top

    # -- the generator -----------------------------------------------------
    def test_the_config_is_both_catalogs_under_the_pilot_settings_plus_the_column(self):
        self.assertEqual(TIE_CFG["process"], PILOT_CFG["process"])
        self.assertEqual(TIE_CFG["layout"], {**PILOT_CFG["layout"], **TIE_KEYS,
                                             "rules": {**PILOT_CFG["layout"]["rules"], **TIE_RULES}})
        self.assertEqual(TIE_CFG["cells"], INVERTER_CELLS + FOLDED_CELLS)

    def test_without_the_keys_the_maze_plan_draws_what_it_committed(self):
        """The folded cells' bytes do not move when the keys are absent."""
        layers = {k: tuple(v) for k, v in FOLDED_CFG["layout"]["layers"].items()}
        for cell in FOLDED_CELLS:
            S, _, _ = layout_of(cell, FOLDED_CFG)
            self.assertEqual(gl.gds_bytes(cell["name"], S, layers),
                             (LAYOUT / "folded" / "gds" / f"{cell['name']}.gds").read_bytes())

    def test_every_cell_is_wider_by_the_column_and_on_the_grid(self):
        for name, (plain, tie) in TIE_WIDTHS.items():
            with self.subTest(cell=name):
                S, W, H = self.drawn(name)
                self.assertEqual((self.drawn(name, self.plain)[1], W, H), (plain, tie, 3360))
                self.assertEqual(W % 420, 0)
                self.assertEqual(off_grid_labels(S, 420), [])

    def test_every_pin_of_every_placement_is_on_the_grid(self):
        sys.path.insert(0, str(PILOT_ROOT))
        self.addCleanup(sys.path.remove, str(PILOT_ROOT))
        import abut

        found = abut.off_grid_pins(abut.TIE_CONFIGS, abut.ABUTTABLE_CASES)
        self.assertEqual(set(found), {t for name in self.cells for t in self.placements_of(name)})
        self.assertEqual(found, {t: [] for t in found})

    def test_the_column_is_the_same_in_both_plans(self):
        """Both ties beside their strips at x 110..410, their implants to the
        left edge, the PMOS implant to the top and right edges, the well past
        the left edge and to the top and right, and no poly within 200 nm of
        a rail."""
        R, lay = TIE_CFG["layout"]["rules"], TIE_CFG["layout"]
        for name in self.cells:
            with self.subTest(cell=name):
                S, W, H = self.drawn(name)
                boxes = {k: [b[1:] for b in S.boxes if b[0] == k]
                         for k in ("activ", "psd", "nsd", "nwell", "gatpoly")}
                devices = [a for a in boxes["activ"] if a[0] >= 500]
                ties = sorted((a for a in boxes["activ"] if a[0] < 500), key=lambda a: a[1])
                n_y1 = max(a[3] for a in devices if a[1] == lay["n_diff_y0_nm"])
                self.assertEqual(ties, [(110, 400, 410, n_y1), (110, H - 1200, 410, H - 400)])
                self.assertIn((0, 400 - R["tap_implant_enc_nm"], 450, n_y1 + R["tap_implant_enc_nm"]), boxes["psd"])
                self.assertIn((0, H - 1200 - R["tap_implant_enc_nm"], 450, H - 400 + R["tap_implant_enc_nm"]),
                              boxes["nsd"])
                self.assertIn((450, H - 1200 - R["sd_enc_activ_nm"], W, H), boxes["psd"])
                self.assertEqual(min(w[0] for w in boxes["nwell"]), 110 - R["nwell_enc_nactiv_nm"])
                self.assertEqual((max(w[2] for w in boxes["nwell"]), max(w[3] for w in boxes["nwell"])), (W, H))
                self.assertGreaterEqual(min(p[1] for p in boxes["gatpoly"]), 200)
                self.assertLessEqual(max(p[3] for p in boxes["gatpoly"]), H - 200)

    def test_no_tie_comes_near_a_rail(self):
        """What lets a mirrored row share a rail: no diffusion or contact
        within half an activ or contact space of either row edge."""
        R = TIE_CFG["layout"]["rules"]
        for name in self.cells:
            S, _, H = self.drawn(name)
            for layer, space in (("activ", R["activ_space_nm"]), ("cont", R["cont_space_nm"])):
                for _, _, y0, _, y1 in (b for b in S.boxes if b[0] == layer):
                    self.assertTrue(space / 2 <= y0 and y1 <= H - space / 2, (name, layer, y0, y1))

    def test_ties_and_device_implants_keep_their_enclosures(self):
        """The multi-finger inverters and the maze cells: every emitted
        rectangle, both tie types and both device strips, at the recorded
        settings and at ones that move the tie or its contacts."""
        for rules, column in (({}, 320), ({"tap_implant_enc_nm": 120}, 410), ({"activ_enc_cont_nm": 75}, 350)):
            cfg = copy.deepcopy(TIE_CFG)
            cfg["layout"]["rules"].update(rules)
            cfg["layout"]["tap_column_nm"] = column
            R = cfg["layout"]["rules"]
            for name in TIE_WIDTHS:
                with self.subTest(cell=name, rules=rules):
                    S, _, _ = self.drawn(name, cfg)
                    boxes = {k: [b[1:] for b in S.boxes if b[0] == k] for k in ("activ", "cont", "nsd", "psd")}
                    ties = sorted((a for a in boxes["activ"] if a[0] < 500), key=lambda a: a[1])
                    devices = sorted((a for a in boxes["activ"] if a[0] >= 500), key=lambda a: a[1])
                    self.assertEqual(len(ties), 2)

                    def margin(inner, outer):
                        return min(inner[0] - outer[0], inner[1] - outer[1], outer[2] - inner[2], outer[3] - inner[3])

                    # A tie's implant is the other type's; a device's is its strip's.
                    for shapes, pick, enc in ((ties, lambda a: "nsd" if a[1] > 1000 else "psd", R["tap_implant_enc_nm"]),
                                              (devices, lambda a: "psd" if a[1] > 1000 else "nsd",
                                               R["sd_enc_activ_nm"])):
                        for activ in shapes:
                            best = max(margin(activ, i) for i in boxes[pick(activ)])
                            self.assertGreaterEqual(best, enc, (pick(activ), activ))
                    for tie in ties:
                        cuts = [c for c in boxes["cont"] if margin(c, tie) >= 0]
                        self.assertTrue(cuts, tie)
                        for cut in cuts:
                            self.assertGreaterEqual(margin(cut, tie), R["activ_enc_cont_nm"], (cut, tie))

    def test_the_substrate_tie_s_psd_meets_its_minimum_area(self):
        """pSD.k: the #529 column leaves it 3600 nm2 short on a 500 nm NMOS
        strip; the refusal names the enclosure and the column that meet it."""
        for name in self.cells:
            with self.subTest(cell=name):
                S, _, _ = self.drawn(name)
                tie = min((b[1:] for b in S.boxes if b[0] == "psd"), key=lambda a: a[1])
                self.assertGreaterEqual((tie[2] - tie[0]) * (tie[3] - tie[1]), 250000)
                self.assertEqual(tie, (0, 360, 450, 1440 if name == "sg13g2_o21ai_1" else 940))
        cfg = copy.deepcopy(TIE_CFG)
        cfg["layout"]["tap_column_nm"], cfg["layout"]["rules"]["tap_implant_enc_nm"] = 310, 30
        for name, cell in self.cells.items():
            with self.subTest(cell=name, settings="the #529 column"):
                if name == "sg13g2_o21ai_1":  # a 1000 nm NMOS strip: the #529 column is large enough
                    self.drawn(name, cfg)
                    continue
                assert_place_error(self, one_cell_cfg(cell, cfg), "the substrate tie's psd is 246400 nm2 (440 x 560 nm)",
                                   "under psd_min_area_nm2=250000", "tap_implant_enc_nm of at least 40 meets it, "
                                   "in a column of at least 320 nm")
        cfg["layout"]["rules"]["tap_implant_enc_nm"] = 40
        assert_place_error(self, one_cell_cfg(self.cells["sg13g2_inv_1"], cfg), "need a column of at least 320 nm")
        cfg["layout"]["tap_column_nm"] = 320
        self.assertEqual(self.drawn("sg13g2_inv_1", cfg)[1], 2100)
        # Without the key the generator does not measure it: the #529 column draws.
        cfg = copy.deepcopy(self.plain)
        cfg["layout"].update(tap_column_nm=310, cell_width_step_nm=420)
        cfg["layout"]["rules"]["tap_implant_enc_nm"] = 30
        self.assertEqual(self.drawn("sg13g2_inv_1", cfg)[1], 2100)

    def test_the_maze_plan_refuses_what_the_pattern_plan_refuses(self):
        for name in ("sg13g2_nor2_1", "sg13g2_a21oi_1", "sg13g2_o21ai_1"):
            cell = self.cells[name]
            for keys, rules, why in (
                    ({"tap_column_nm": 300}, {}, "need a column of at least 320 nm"),
                    ({}, {"tap_implant_enc_nm": 700}, "need a column of at least"),
                    ({}, {"poly_endcap_nm": 400}, "across the VSS rail, gatpoly joins"),
                    ({"tap_column_nm": 1800}, {"tap_implant_enc_nm": 800}, "between the two ties")):
                with self.subTest(cell=name, keys=keys, rules=rules):
                    cfg = without_tie_keys(TIE_CFG)
                    cfg["layout"].update(TIE_KEYS, **keys)
                    cfg["layout"]["rules"].update(TIE_RULES, **rules)
                    assert_place_error(self, one_cell_cfg(cell, cfg), why)
            cfg = copy.deepcopy(TIE_CFG)
            cfg["layout"]["p_diff_top_margin_nm"] = 300
            assert_place_error(self, one_cell_cfg(cell, cfg), "under the 310 nm n-well enclosure")
            for key, value in (("tap_column_nm", 321), ("cell_width_step_nm", 421), ("tap_implant_enc_nm", 41)):
                with self.subTest(cell=name, key=key):
                    cfg = copy.deepcopy(TIE_CFG)
                    (cfg["layout"]["rules"] if key in TIE_RULES else cfg["layout"])[key] = value
                    with self.assertRaisesRegex(ValueError, f"{key} must be a multiple of the 10 nm grid"):
                        gl.validate(one_cell_cfg(cell, cfg))

    def test_the_well_stops_short_of_the_substrate_tie(self):
        """Both plans: a well grown down by the well tie's enclosure would cover
        the substrate tie and join VDD to VSS. At a 900 nm top margin the
        channel holds a 450 nm enclosure and the 310 nm to the strip below."""
        for name in ("sg13g2_inv_1", "sg13g2_nor2_1"):
            cell = self.cells[name]
            for enc in (240, 450, 460, 900):
                with self.subTest(cell=name, nwell_enc_nactiv_nm=enc):
                    cfg = copy.deepcopy(TIE_CFG)
                    cfg["layout"]["p_diff_top_margin_nm"] = 900
                    cfg["layout"]["rules"]["nwell_enc_nactiv_nm"] = enc
                    if enc > 450:
                        assert_place_error(self, one_cell_cfg(cell, cfg), "above the substrate tie and the NMOS strip",
                                           "under nwell_enc_pactiv_nm=310 nm")
                        continue
                    S, _, _ = self.drawn(name, cfg)
                    tie = min((b[1:] for b in S.boxes if b[0] == "activ" and b[1] < 500), key=lambda a: a[1])
                    well = min(b[2] for b in S.boxes if b[0] == "nwell")
                    self.assertGreaterEqual(well - tie[3], 310)

    def test_the_maze_plan_keeps_its_enclosures_past_the_cell_edges(self):
        """Where the row's top or right edge is nearer the PMOS strip than the
        implant's or the n-well's enclosure, the shape runs past the edge."""
        for keys, rules, layer, side, key in (
                ({"tap_column_nm": 430}, {"sd_enc_activ_nm": 410}, "psd", 3, "sd_enc_activ_nm"),
                ({"tap_column_nm": 720, "p_diff_top_margin_nm": 460}, {"nwell_enc_pactiv_nm": 460},
                 "nwell", 2, "nwell_enc_pactiv_nm")):
            cfg = copy.deepcopy(TIE_CFG)
            cfg["layout"].update(keys)
            cfg["layout"]["rules"].update(rules)
            with self.subTest(layer=layer):
                S, W, H = self.drawn("sg13g2_nor2_1", cfg)
                self.assertEqual(W % 420, 0)
                pmos = max((b[1:] for b in S.boxes if b[0] == "activ"), key=lambda a: (a[3], a[2]))
                drawn = max(b[1:][side] for b in S.boxes if b[0] == layer)
                self.assertEqual(drawn - pmos[side], cfg["layout"]["rules"][key])
                self.assertGreater(drawn, (None, None, W, H)[side])

    def test_the_area_key_is_checked_on_its_own(self):
        """It needs no other key, takes a positive int, and is not a length:
        an area off the grid is fine."""
        cfg = without_tie_keys(TIE_CFG)
        cfg["layout"]["rules"]["psd_min_area_nm2"] = 250001
        self.assertEqual(gl.layout_cell(self.cells["sg13g2_inv_1"], cfg["process"], cfg["layout"])[1], 1740)
        for bad in (0, -1, 1.5, "1", True):
            with self.subTest(value=bad):
                cfg = copy.deepcopy(TIE_CFG)
                cfg["layout"]["rules"]["psd_min_area_nm2"] = bad
                with self.assertRaisesRegex(ValueError, "psd_min_area_nm2 must be a positive int"):
                    gl.validate(cfg)

    def test_the_keys_absent_leave_the_maze_plan_s_width_and_rail_taps(self):
        for name, (plain, _) in TIE_WIDTHS.items():
            with self.subTest(cell=name):
                S, W, _ = self.drawn(name, self.plain)
                self.assertEqual(W, plain)
                activ = [b[1:] for b in S.boxes if b[0] == "activ"]
                # Rail taps: a diffusion band under each rail; no tie column.
                self.assertTrue(all(a[2] - a[0] >= 500 for a in activ), activ)
                self.assertLess(min(a[1] for a in activ), TIE_CFG["layout"]["n_diff_y0_nm"] - 300)
                self.assertGreater(max(a[3] for a in activ), 3360 - TIE_CFG["layout"]["p_diff_top_margin_nm"] + 300)

    # -- the committed evidence ---------------------------------------------
    def test_the_cells_and_placements_are_fresh(self):
        self.assertEqual(gl.generate(copy.deepcopy(TIE_CFG)),
                         {f"{n}.gds": (TIE_ROOT / "gds" / f"{n}.gds").read_bytes() for n in self.cells})
        r = run("--config", str(TIE_ROOT / "config.json"), "--check")
        self.assertEqual((r.returncode, r.stdout), (0, "gen_layouts: 6 GDS fresh\n"), r.stderr)
        r = subprocess.run([sys.executable, str(PILOT_ROOT / "abut.py"), "--set", "tie", "--check"],
                           capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, "abut: 42 GDS fresh\n"), r.stderr)

    def test_the_earlier_gds_are_byte_identical(self):
        """Every GDS under layout/gds/, layout/pilot/ (both abut/ sets and
        abuttable/) and layout/folded/gds/ is still what its config draws."""
        for config, count in ((CONFIG, 4), (PILOT_ROOT / "config.json", 1),
                              (PILOT_ROOT / "abuttable" / "config.json", 1), (LAYOUT / "folded" / "config.json", 3)):
            with self.subTest(config=str(config)):
                r = run("--config", str(config), "--check")
                self.assertEqual((r.returncode, r.stdout), (0, f"gen_layouts: {count} GDS fresh\n"), r.stderr)
        for case, count in (("pilot", 8), ("abuttable", 5)):
            r = subprocess.run([sys.executable, str(PILOT_ROOT / "abut.py"), "--set", case, "--check"],
                               capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout), (0, f"abut: {count} GDS fresh\n"), r.stderr)

    def test_both_decks_read_clean_alone_and_abutted(self):
        for gds, stem in self.reports():
            sha = "sha256:" + hashlib.sha256(gds.read_bytes()).hexdigest()
            for suffix in (".json", ".maximal.json"):
                with self.subTest(report=stem.name + suffix):
                    d = json.loads(stem.with_name(stem.name + suffix).read_text())
                    self.assertEqual((d["status"], d["violation_count"]), ("clean", 0))
                    self.assertEqual(d["provenance"]["input"]["content_hash"], sha)
                    self.assertEqual(d["provenance"]["deck"]["content_hash"], MaximalDeckPilot.MAXIMAL_DECK
                                     if suffix == ".maximal.json" else CURATED_DECK)
                    if suffix == ".maximal.json":
                        self.assertIs(d["coverage_assertion"]["satisfied"], True)
                        self.assertEqual((d["provenance"]["klayout_version"], d["engine"]), ("0.30.12", "klayout"))
                    else:
                        self.assertEqual((d["deck"], d["provenance"]["klayout_version"]), ("sg13g2", "0.30.14"))

    def test_the_maximal_verdicts_carry_their_negative_controls(self):
        """0005-R1: the control is in the request that produced the report. The
        inverters fail theirs on the shipped cell, the folded cells on
        `control/`'s cell of the same name."""
        for name, count in (("sg13g2_inv_1", 15), ("sg13g2_inv_2", 28), ("sg13g2_inv_4", 50),
                            ("sg13g2_nor2_1", 4), ("sg13g2_a21oi_1", 6), ("sg13g2_o21ai_1", 5)):
            with self.subTest(cell=name):
                folded = not name.startswith("sg13g2_inv")
                path = f"layout/tie/control/gds/{name}.gds" if folded else f"layout/gds/{name}.gds"
                rules = ["pSD.i"] if folded else MaximalDeckPilot.FIVE
                d = json.loads((TIE_ROOT / "drc" / f"{name}.maximal.json").read_text())
                control = d["negative_control"]
                self.assertEqual((control["status"], control["violation_count"], sorted(control["rules_found"])),
                                 ("passed", count, rules))
                self.assertEqual(control["file"], {"path": path, "scope": "repo"})

    def test_the_folded_controls_are_the_tie_cells_but_for_one_rule(self):
        cfg = json.loads((TIE_ROOT / "control" / "config.json").read_text())
        expected = copy.deepcopy(TIE_CFG)
        expected["layout"]["rules"]["sd_enc_activ_nm"] = 180
        expected["cells"] = FOLDED_CELLS
        expected["_source"] = cfg["_source"]
        self.assertEqual(cfg, expected)
        r = run("--config", str(TIE_ROOT / "control" / "config.json"), "--check")
        self.assertEqual((r.returncode, r.stdout), (0, "gen_layouts: 3 GDS fresh\n"), r.stderr)

    def test_every_cell_matches_its_netlist_with_its_bodies_tied(self):
        floor = gl.gn.contact_floor_nm(TIE_CFG["layout"])
        for name, cell in self.cells.items():
            with self.subTest(cell=name):
                gds = (TIE_ROOT / "gds" / f"{name}.gds").read_bytes()
                netlist = (TIE_ROOT / "lvs" / "netlists" / f"{name}.spice").read_bytes()
                lvs = json.loads((TIE_ROOT / "lvs" / f"{name}.json").read_text())
                self.assertEqual((lvs["status"], lvs["error_count"]), ("match", 0))
                self.assertEqual(lvs["environment"]["layout_sha256"], hashlib.sha256(gds).hexdigest())
                self.assertEqual(lvs["environment"]["reference_sha256"], hashlib.sha256(netlist).hexdigest())
                # The only warnings are the reference's dropped `ng` on a folded device:
                # the compare confirms total widths, not the finger count.
                self.assertEqual(lvs["mismatch_count"], len(lvs["mismatches"]))
                self.assertEqual({(m["severity"], m["category"]) for m in lvs["mismatches"]} - {("warning", "reference.parameter_dropped")}, set())
                # The layout's nets are the netlist's own: no separate body net.
                nets = {n for d in gl.gn.build(cell, TIE_CFG["process"], floor).devices for n in d[1:4]}
                self.assertEqual(lvs["counts"]["nets"], {"layout": len(nets), "reference": len(nets), "matched": len(nets)})
                self.assertEqual(netlist.decode(), gl.gn.render(cell, TIE_CFG["process"], "config.json", floor))

    def test_the_record_states_the_widths_the_hashes_and_the_finding(self):
        text = " ".join((TIE_ROOT / "RECORD.md").read_text().split())
        for name, (plain, tie) in TIE_WIDTHS.items():
            sha = hashlib.sha256((TIE_ROOT / "gds" / f"{name}.gds").read_bytes()).hexdigest()[:16]
            with self.subTest(cell=name):
                self.assertIn(f"`{name}` | {plain} | {tie} | +{tie - plain} | `{sha}`", text)
        for word in ("sha256:9516612355c2d96aaffd15281727816b52cda43beffbcc54df42488aaac812db",
                     "sha256:789879d45726d1c53e23e10c81beadab09be23121de330965428cb7df882d592",
                     "klt `0.10.15.dev766+gf8010b904faa`", "246400 nm2", "psd.area.1", "pSD.k", "42 placements",
                     "0 violations"):
            with self.subTest(word=word):
                self.assertIn(word, text)
        for _, stem in self.reports():
            coverage = json.loads(stem.with_name(stem.name + ".json").read_text())["coverage"]
            for key in ("rules_skipped", "deck_scope", "layers_in_stream_without_rules"):
                for item in coverage[key]:
                    self.assertIn(f"`{item}`", text, f"{stem.name}: {key}")


TIE_MAZE_ROOT = LAYOUT / "tie-maze"
TIE_MAZE_CFG = json.loads((TIE_MAZE_ROOT / "config.json").read_text())
# cell -> (width without a tie column, width with it)
TIE_MAZE_WIDTHS = {"sg13g2_nand2_2": (3480, 4200), "sg13g2_nand3_1": (4640, 5040), "sg13g2_nand4_1": (5800, 6300),
                   "sg13g2_nor2_2": (5800, 6300), "sg13g2_nor3_1": (4640, 5040), "sg13g2_a22oi_1": (5800, 6300),
                   "sg13g2_and2_1": (3480, 4200), "sg13g2_or2_1": (4640, 5040), "sg13g2_or2_2": (5220, 5880),
                   "sg13g2_buf_1": (2900, 3360)}
# The one cell not closed: its placements that fail the maximal deck, and why.
TIE_MAZE_OPEN = {
    **{f"tie_maze_nor3_1_after_{o}.maximal.json": ["NW.d"]
       for o in ("nand2_1", "inv_1", "inv_2", "inv_4", "nor2_1", "a21oi_1", "o21ai_1")},
    **{f"tie_maze_nor3_1_with_{o}{suffix}": rules for o in ("nand2_1", "o21ai_1")
       for suffix, rules in ((".json", ["nwell.space.pactiv.1", "psd.space.1"]), (".maximal.json", ["NW.f", "pSD.b"]))},
}
# The curated deck of the klt build these reports were recorded on.
TIE_MAZE_CURATED_DECK = "sha256:55dca7944aba10166036ba324a32d2c7ae919e8b69ab7021c25b4f4e8387d7be"


class TieColumnMazeCells(unittest.TestCase):
    """Issue #545: ten more maze-routed cells with the tie column, each alone,
    against itself and beside the #539 and #529 cells. `nor3_1` is not closed:
    some of its mixed placements fail, and their reports say on which rules."""

    @classmethod
    def setUpClass(cls):
        cls.cells = {c["name"]: c for c in TIE_MAZE_CFG["cells"]}
        sys.path.insert(0, str(PILOT_ROOT))
        cls.addClassCleanup(sys.path.remove, str(PILOT_ROOT))
        import abut

        cls.abut = abut

    def placements_of(self, name):
        stem = name.removeprefix("sg13g2_")
        others = ["nand2_1", "inv_1", "inv_2", "inv_4", "nor2_1", "a21oi_1", "o21ai_1"]
        cases = [*TIE_PLACEMENTS[:5], *(f"{side}_{o}" for o in others for side in ("with", "after"))]
        return [f"tie_maze_{stem}_{case}" for case in cases]

    def test_the_config_is_the_tie_settings_plus_the_well_tie_height(self):
        self.assertEqual(TIE_MAZE_CFG["process"], TIE_CFG["process"])
        rules = {**TIE_CFG["layout"]["rules"], "well_tie_min_height_nm": 800}
        self.assertEqual(TIE_MAZE_CFG["layout"], {**TIE_CFG["layout"], "rules": rules})
        self.assertEqual(list(self.cells), list(TIE_MAZE_WIDTHS))

    def test_every_cell_is_on_the_grid_at_its_recorded_width(self):
        for name, (_, width) in TIE_MAZE_WIDTHS.items():
            with self.subTest(cell=name):
                S, W, H = layout_of(self.cells[name], TIE_MAZE_CFG)
                self.assertEqual((W, H, W % 420), (width, 3360, 0))
                self.assertEqual(off_grid_labels(S, 420), [])

    def test_a_short_pmos_strip_takes_the_well_line_of_an_800_nm_one(self):
        """`nand3_1` and `nand4_1` have 400 nm PMOS fingers."""
        for name in ("sg13g2_nand3_1", "sg13g2_nand4_1"):
            without = copy.deepcopy(TIE_MAZE_CFG)
            del without["layout"]["rules"]["well_tie_min_height_nm"]
            for cfg, tie_y0, well_y0 in ((TIE_MAZE_CFG, 2160, 1850), (without, 2560, 2250)):
                with self.subTest(cell=name, tie_y0=tie_y0):
                    S, _, _ = layout_of(self.cells[name], cfg)
                    self.assertIn(("activ", 110, tie_y0, 410, 2960), S.boxes)
                    self.assertEqual(min(b[2] for b in S.boxes if b[0] == "nwell"), well_y0)

    def test_the_pattern_plan_takes_the_well_tie_height_too(self):
        cfg = copy.deepcopy(TIE_CFG)
        cfg["layout"]["rules"]["well_tie_min_height_nm"] = 1000
        S, _, _ = layout_of(cfg["cells"][0], cfg)
        self.assertIn(("activ", 110, 1960, 410, 2960), S.boxes)
        self.assertEqual({b[2] for b in S.boxes if b[0] == "nwell"}, {1650})

    def test_a_height_the_strip_already_has_changes_nothing(self):
        cfg = copy.deepcopy(TIE_CFG)
        cfg["layout"]["rules"]["well_tie_min_height_nm"] = 800
        for cell in cfg["cells"]:
            with self.subTest(cell=cell["name"]):
                self.assertEqual(layout_of(cell, cfg)[0].boxes, layout_of(cell, TIE_CFG)[0].boxes)

    def test_the_well_tie_height_is_checked(self):
        for bad, message in ((805, "multiple of the 10 nm grid"), (0, "positive int"), (True, "positive int")):
            with self.subTest(value=bad):
                cfg = copy.deepcopy(TIE_MAZE_CFG)
                cfg["layout"]["rules"]["well_tie_min_height_nm"] = bad
                with self.assertRaisesRegex(ValueError, message):
                    gl.validate(cfg)

    def test_the_cells_controls_and_placements_are_fresh(self):
        for path in ("config.json", "control/config.json"):
            r = run("--config", str(TIE_MAZE_ROOT / path), "--check")
            self.assertEqual((r.returncode, r.stdout), (0, "gen_layouts: 10 GDS fresh\n"), r.stderr)
        r = subprocess.run([sys.executable, str(PILOT_ROOT / "abut.py"), "--set", "tie_maze", "--check"],
                           capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, "abut: 190 GDS fresh\n"), r.stderr)

    def test_every_pin_of_every_placement_is_on_the_grid(self):
        found = self.abut.off_grid_pins(self.abut.TIE_MAZE_CONFIGS, self.abut.ABUTTABLE_CASES)
        self.assertEqual(set(found), {t for name in self.cells for t in self.placements_of(name)})
        self.assertEqual(found, {t: [] for t in found})

    def test_both_decks_read_as_recorded(self):
        """Clean everywhere but the placements `TIE_MAZE_OPEN` names."""
        reports = []
        for name in self.cells:
            reports.append((TIE_MAZE_ROOT / "gds" / f"{name}.gds", TIE_MAZE_ROOT / "drc" / name))
            reports += [(TIE_MAZE_ROOT / "abut" / f"{t}.gds", TIE_MAZE_ROOT / "abut" / "drc" / t)
                        for t in self.placements_of(name)]
        dirty = {}
        for gds, stem in reports:
            sha = "sha256:" + hashlib.sha256(gds.read_bytes()).hexdigest()
            for suffix, deck in ((".json", TIE_MAZE_CURATED_DECK),
                                 (".maximal.json", MaximalDeckPilot.MAXIMAL_DECK)):
                with self.subTest(report=stem.name + suffix):
                    d = json.loads(stem.with_name(stem.name + suffix).read_text())
                    self.assertEqual(d["provenance"]["input"]["content_hash"], sha)
                    self.assertEqual(d["provenance"]["deck"]["content_hash"], deck)
                    if suffix == ".maximal.json":
                        self.assertIs(d["coverage_assertion"]["satisfied"], True)
                    if d["status"] == "clean":
                        self.assertEqual(d["violation_count"], 0)
                    else:
                        self.assertEqual(d["status"], "violations")
                        dirty[stem.name + suffix] = sorted({v["rule"] for v in d["violations"]})
        self.assertEqual(dirty, TIE_MAZE_OPEN)

    def test_the_maximal_verdicts_carry_their_negative_controls(self):
        control_cfg = json.loads((TIE_MAZE_ROOT / "control" / "config.json").read_text())
        expected = copy.deepcopy(TIE_MAZE_CFG)
        expected["layout"]["rules"]["sd_enc_activ_nm"] = 180
        expected["_source"] = control_cfg["_source"]
        self.assertEqual(control_cfg, expected)
        for name in self.cells:
            with self.subTest(cell=name):
                control = json.loads((TIE_MAZE_ROOT / "drc" / f"{name}.maximal.json").read_text())["negative_control"]
                self.assertEqual((control["status"], control["rules_found"]), ("passed", ["pSD.i"]))
                self.assertEqual(control["file"], {"path": f"layout/tie-maze/control/gds/{name}.gds", "scope": "repo"})

    def test_every_cell_matches_its_netlist(self):
        floor = gl.gn.contact_floor_nm(TIE_MAZE_CFG["layout"])
        for name, cell in self.cells.items():
            with self.subTest(cell=name):
                gds = (TIE_MAZE_ROOT / "gds" / f"{name}.gds").read_bytes()
                netlist = (TIE_MAZE_ROOT / "lvs" / "netlists" / f"{name}.spice").read_bytes()
                lvs = json.loads((TIE_MAZE_ROOT / "lvs" / f"{name}.json").read_text())
                self.assertEqual((lvs["status"], lvs["error_count"]), ("match", 0))
                self.assertEqual(lvs["environment"]["layout_sha256"], hashlib.sha256(gds).hexdigest())
                self.assertEqual(lvs["environment"]["reference_sha256"], hashlib.sha256(netlist).hexdigest())
                self.assertEqual({(m["severity"], m["category"]) for m in lvs["mismatches"]}
                                 - {("warning", "reference.parameter_dropped")}, set())
                self.assertEqual(netlist.decode(), gl.gn.render(cell, TIE_MAZE_CFG["process"], "config.json", floor))

    def test_the_record_states_the_widths_and_the_hashes(self):
        text = " ".join((TIE_MAZE_ROOT / "RECORD.md").read_text().split())
        for name, (plain, width) in TIE_MAZE_WIDTHS.items():
            sha = hashlib.sha256((TIE_MAZE_ROOT / "gds" / f"{name}.gds").read_bytes()).hexdigest()[:16]
            with self.subTest(cell=name):
                self.assertIn(f"`{name}` | {plain} | {width} | +{width - plain} | `{sha}`", text)


TIE_CLOSURE_ROOT = LAYOUT / "tie-closure"
TIE_CLOSURE_CFG = json.loads((TIE_CLOSURE_ROOT / "config.json").read_text())
TIE_CLOSURE_CURATED_DECK = "sha256:d90f217c3d428d3fa561e77ed43c34ed5671f5b085ee0f97c0896bdf2b4ccc40"


class TieColumnClosure(unittest.TestCase):
    """Issue #550: `nor3_1` with its deep n-well stood back from the edges, and
    every ordered pair of the 17 tie-column cells abutted. Tool-free: the pair
    sheets are regenerated and hashed against the reports."""

    NOR3 = "sg13g2_nor3_1"

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(PILOT_ROOT))
        cls.addClassCleanup(sys.path.remove, str(PILOT_ROOT))
        import abut_sheets

        cls.sheets = abut_sheets
        cls.cell = TIE_CLOSURE_CFG["cells"][0]

    def report(self, path, gds, suffix, deck):
        d = json.loads(path.with_name(path.name + suffix).read_text())
        self.assertEqual(d["provenance"]["input"]["content_hash"], "sha256:" + hashlib.sha256(gds).hexdigest())
        self.assertEqual(d["provenance"]["deck"]["content_hash"], deck)
        if suffix == ".maximal.json":
            self.assertIs(d["coverage_assertion"]["satisfied"], True)
        return d

    DECKS = ((".json", TIE_CLOSURE_CURATED_DECK), (".maximal.json", MaximalDeckPilot.MAXIMAL_DECK))

    def test_the_config_is_the_tie_maze_nor3_plus_the_edge_strip(self):
        rules = {**TIE_MAZE_CFG["layout"]["rules"], "nwell_edge_strip_nm": 800}
        self.assertEqual(TIE_CLOSURE_CFG["layout"], {**TIE_MAZE_CFG["layout"], "rules": rules})
        self.assertEqual(TIE_CLOSURE_CFG["process"], TIE_MAZE_CFG["process"])
        self.assertEqual(TIE_CLOSURE_CFG["cells"],
                         [c for c in TIE_MAZE_CFG["cells"] if c["name"] == self.NOR3])

    def test_the_deep_well_and_implant_stand_back_from_the_edges(self):
        S, W, H = layout_of(self.cell, TIE_CLOSURE_CFG)
        self.assertEqual((W, H), (5460, 3360))
        self.assertEqual(off_grid_labels(S, 420), [])
        boxes = lambda layer: sorted(b[1:] for b in S.boxes if b[0] == layer)
        # to the edges at the 800 nm strip's line; deeper only around the strip
        self.assertEqual(boxes("nwell"), [(-130, 1850, 5460, 3360), (440, 1450, 4840, 2960)])
        self.assertEqual(boxes("psd"), [(0, 360, 450, 940), (450, 1460, 4830, 2960), (450, 1860, 5460, 3360)])
        self.assertIn(("activ", 110, 2160, 410, 2960), S.boxes)
        # half a well space on the right, so a mirrored copy does not notch it
        self.assertGreaterEqual(2 * (W - 4840), TIE_CLOSURE_CFG["layout"]["rules"]["nwell_space_nm"])

    def test_a_strip_at_the_line_draws_what_it_did(self):
        cfg = copy.deepcopy(TIE_MAZE_CFG)
        cfg["layout"]["rules"]["nwell_edge_strip_nm"] = 800
        for cell in cfg["cells"]:
            if cell["name"] != self.NOR3:
                with self.subTest(cell=cell["name"]):
                    self.assertEqual(layout_of(cell, cfg)[0].boxes, layout_of(cell, TIE_MAZE_CFG)[0].boxes)

    def test_the_edge_strip_rule_is_checked(self):
        for key, value, message in (("nwell_edge_strip_nm", 805, "multiple of the 10 nm grid"),
                                    ("nwell_edge_strip_nm", 700, "may not exceed nwell_edge_strip_nm")):
            with self.subTest(value=value):
                cfg = copy.deepcopy(TIE_CLOSURE_CFG)
                cfg["layout"]["rules"][key] = value
                with self.assertRaisesRegex(ValueError, message):
                    gl.validate(cfg)

    def test_the_pattern_plan_refuses_a_deeper_strip(self):
        cfg = copy.deepcopy(TIE_CFG)
        cfg["layout"]["rules"]["nwell_edge_strip_nm"] = 700
        with self.assertRaisesRegex(gl.PlaceError, "only the maze plan"):
            layout_of(cfg["cells"][0], cfg)

    def test_the_cell_is_fresh_clean_and_matches(self):
        for path in ("config.json", "control/config.json"):
            r = run("--config", str(TIE_CLOSURE_ROOT / path), "--check")
            self.assertEqual((r.returncode, r.stdout), (0, "gen_layouts: 1 GDS fresh\n"), r.stderr)
        gds = (TIE_CLOSURE_ROOT / "gds" / f"{self.NOR3}.gds").read_bytes()
        for suffix, deck in self.DECKS:
            d = self.report(TIE_CLOSURE_ROOT / "drc" / self.NOR3, gds, suffix, deck)
            self.assertEqual((d["status"], d["violation_count"]), ("clean", 0))
        self.assertEqual((d["negative_control"]["status"], d["negative_control"]["rules_found"]),
                         ("passed", ["pSD.i"]))
        lvs = json.loads((TIE_CLOSURE_ROOT / "lvs" / f"{self.NOR3}.json").read_text())
        netlist = (TIE_CLOSURE_ROOT / "lvs" / "netlists" / f"{self.NOR3}.spice").read_bytes()
        self.assertEqual((lvs["status"], lvs["error_count"], lvs["body_verification"]["status"]),
                         ("match", 0, "verified"))
        self.assertEqual(lvs["environment"]["layout_sha256"], hashlib.sha256(gds).hexdigest())
        self.assertEqual(lvs["environment"]["reference_sha256"], hashlib.sha256(netlist).hexdigest())

    # layout/tie-closure/RECORD.md "The 17 cells", in the order of its sheets' tiles
    CATALOG = [("nand2_1", "abuttable"), ("inv_1", "tie"), ("inv_2", "tie"), ("inv_4", "tie"),
               ("nor2_1", "tie"), ("a21oi_1", "tie"), ("o21ai_1", "tie"), ("nand2_2", "tie_maze"),
               ("nand3_1", "tie_maze"), ("nand4_1", "tie_maze"), ("nor2_2", "tie_maze"),
               ("nor3_1", "tie_closure"), ("a22oi_1", "tie_maze"), ("and2_1", "tie_maze"),
               ("or2_1", "tie_maze"), ("or2_2", "tie_maze"), ("buf_1", "tie_maze")]

    def test_the_catalog_is_the_record_s_17_cells_in_sheet_order(self):
        import abut

        self.assertEqual(list(abut.TIE_CLOSURE_CELLS.items()), [(f"sg13g2_{n}", s) for n, s in self.CATALOG])
        self.assertEqual(self.sheets.CELLS, [f"sg13g2_{n}" for n, _ in self.CATALOG])
        self.assertEqual(self.sheets.tile_pair({"left": 11 * 21000, "bottom": 12 * 15120}),
                         ("sg13g2_a22oi_1", self.NOR3))
        # fixed: neither a later cell of a config nor an importer can add to it
        with self.assertRaises(TypeError):
            abut.TIE_CLOSURE_CELLS["sg13g2_nor4_1"] = "tie_maze"
        for cell, source in abut.TIE_CLOSURE_CELLS.items():
            with self.subTest(cell=cell):
                names = [c["name"] for c in json.loads(abut.ALL_CONFIGS[source].read_text())["cells"]]
                self.assertIn(cell, names)
        # every sheet places the catalog's drawings; the control alone swaps in
        # issue #545's nor3_1
        configs = {source: json.loads(path.read_text()) for source, path in abut.ALL_CONFIGS.items()}
        for sheet in self.sheets.SHEETS:
            with self.subTest(sheet=sheet):
                sources = dict(abut.TIE_CLOSURE_CELLS)
                if sheet == self.sheets.CONTROL:
                    sources[self.NOR3] = "tie_maze"
                drawn = self.sheets.drawings(sheet)
                self.assertEqual(list(drawn), self.sheets.CELLS)
                self.assertEqual({c: d[3] for c, d in drawn.items()}, {c: configs[n] for c, n in sources.items()})

    def test_the_helper_alone_knows_the_closure_config(self):
        """The sheets used to add `tie_closure` to abut's lookup table on import."""
        code = ("import json, sys; sys.path.insert(0, sys.argv[1]); import abut; "
                "before = dict(abut.ALL_CONFIGS); w = abut.placed('tie_closure', 'sg13g2_nor3_1')[1]; "
                "import abut_sheets; "
                "print(json.dumps([sorted(before), w, before == abut.ALL_CONFIGS, sorted(abut.SETS)]))")
        r = subprocess.run([sys.executable, "-c", code, str(PILOT_ROOT)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout),
                         [["abuttable", "pilot", "shipped", "tie", "tie_closure", "tie_maze"], 5460, True,
                          ["abuttable", "pilot", "tie", "tie_maze"]])

    def test_the_sheets_hold_every_ordered_pair_of_the_17_cells(self):
        configs = (PILOT_ROOT / "abuttable" / "config.json", TIE_ROOT / "config.json",
                   TIE_MAZE_ROOT / "config.json")
        cells = {c["name"] for p in configs for c in json.loads(p.read_text())["cells"]}
        self.assertEqual((len(cells), set(self.sheets.CELLS)), (17, cells))
        self.assertEqual(list(self.sheets.MODES), ["side", "side_rm", "side_ml", "vss", "vdd"])
        for sheet in self.sheets.SHEETS:
            with self.subTest(sheet=sheet):
                drawn = self.sheets.drawings(sheet)
                placed = list(self.sheets.placements(sheet, drawn))
                self.assertEqual(sorted((a, b) for a, b, *_ in placed),
                                 sorted((a, b) for a in cells for b in cells))
                self.assertEqual(len({tile for _, _, tile, _, _ in placed}), 289)
                self.assertEqual(self.sheets.off_grid_pins(sheet), [])
                # nothing dropped: each cell is on the sheet 34 times
                self.assertEqual(len(self.sheets.compose(sheet, drawn).boxes),
                                 34 * sum(len(d[0].boxes) for d in drawn.values()))
                self.assertEqual({d[1] for n, d in drawn.items() if n == self.NOR3},
                                 {5040 if sheet == self.sheets.CONTROL else 5460})

    def test_every_pair_reads_clean_and_the_control_does_not(self):
        control = self.sheets.gds(self.sheets.CONTROL)
        for sheet in self.sheets.MODES:
            gds = self.sheets.gds(sheet)
            for suffix, deck in self.DECKS:
                with self.subTest(report=sheet + suffix):
                    d = self.report(TIE_CLOSURE_ROOT / "abut" / "drc" / sheet, gds, suffix, deck)
                    self.assertEqual((d["status"], d["violation_count"]), ("clean", 0))
            nc = d["negative_control"]
            self.assertEqual((nc["status"], nc["rules_found"]), ("passed", ["NW.d", "NW.f", "pSD.b"]))
            self.assertEqual(nc["file"]["path"], f"layout/tie-closure/abut/{self.sheets.CONTROL}.gds")
        found = {}
        for suffix, deck in self.DECKS:
            d = self.report(TIE_CLOSURE_ROOT / "abut" / "drc" / self.sheets.CONTROL, control, suffix, deck)
            self.assertEqual(d["status"], "violations")
            found[suffix] = {(*self.sheets.tile_pair(v["bbox"]), v["rule"]) for v in d["violations"]}
        # the placements issue #545 recorded as failing are among them
        for name in TIE_MAZE_OPEN:
            case = name.removeprefix("tie_maze_nor3_1_").split(".")[0]
            side, other = case.split("_", 1)
            pair = (self.NOR3, f"sg13g2_{other}")
            if side == "after":
                pair = pair[::-1]
            suffix = ".maximal.json" if name.endswith(".maximal.json") else ".json"
            with self.subTest(recorded=name):
                self.assertEqual(sorted(r for a, b, r in found[suffix] if (a, b) == pair), TIE_MAZE_OPEN[name])


ROW_ROOT = LAYOUT / "row-setback"
ROW_CURATED_DECK = "sha256:ab07a18805eeeba05be85895e1f7f657cf6e1a67bb6850dd9d7f435c39c7756f"


class RowSetbackAbutment(unittest.TestCase):
    """Issue #571: the five `add8` masters with their well and PMOS implant set
    back from the top row edge, abutted across rows at every x offset.
    Tool-free: the sheets are regenerated and hashed against the reports."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROW_ROOT))
        cls.addClassCleanup(sys.path.remove, str(ROW_ROOT))
        import sweep

        cls.sweep = sweep
        cls.cells = sweep.drawings()
        cls.coverage = json.loads((ROW_ROOT / "sweep" / "coverage.json").read_text())

    def report(self, path, gds, suffix):
        d = json.loads(path.with_name(path.name + suffix).read_text())
        self.assertEqual(d["provenance"]["input"]["content_hash"], "sha256:" + hashlib.sha256(gds).hexdigest())
        if suffix == ".maximal.json":
            self.assertEqual(d["provenance"]["deck"]["content_hash"], self.sweep.MAXIMAL_DECK)
            self.assertIs(d["coverage_assertion"]["satisfied"], True)
        else:
            self.assertEqual(d["provenance"]["deck"]["content_hash"], ROW_CURATED_DECK)
        return d

    def clean(self, path, gds, control):
        """Both reports clean, and the maximal one's negative control passed
        with exactly the rule categories in `control`."""
        for suffix in (".json", ".maximal.json"):
            d = self.report(path, gds, suffix)
            self.assertEqual((d["status"], d["violation_count"]), ("clean", 0), path.name + suffix)
        nc = d.get("negative_control")
        self.assertIsNotNone(nc, path.name)
        self.assertEqual((nc["status"], nc["rules_found"]), ("passed", control), path.name)

    def test_the_masters_are_fresh_and_keep_their_pins(self):
        for config, count in (("config.json", 4), ("o21ai/config.json", 1)):
            r = run("--config", str(ROW_ROOT / config), "--check")
            self.assertEqual((r.returncode, r.stdout), (0, f"gen_layouts: {count} GDS fresh\n"), r.stderr)
        old = self.sweep.drawings(self.sweep.OLD)
        for name, (shapes, width, _) in self.cells.items():
            with self.subTest(cell=name):
                self.assertEqual(sorted(t for *_, t in shapes.labels), sorted(t for *_, t in old[name][0].labels))
                self.assertEqual(off_grid_labels(shapes, 420), [])
        self.assertEqual({n: (old[n][1], self.cells[n][1]) for n in self.cells},
                         {"inv_1": (2100, 2100), "nand2_1": (2940, 2940), "nor2_1": (4200, 4200),
                          "a21oi_1": (5040, 5040), "o21ai_1": (4620, 5460)})

    def test_the_well_and_implant_stand_back_from_the_top_edge(self):
        for name, (shapes, _, _) in self.cells.items():
            with self.subTest(cell=name):
                top = {layer: max(b[4] for b in shapes.boxes if b[0] == layer) for layer in ("nwell", "psd")}
                self.assertEqual(top["nwell"], 3360 - 310)
                self.assertLessEqual(top["psd"], 3360 - 310 // 2 - 10)
                self.assertLess(max(b[4] for b in shapes.boxes if b[0] in ("activ", "gatpoly")), 3360)

    def test_each_master_is_clean_and_matches(self):
        for name, config in self.sweep.NEW.items():
            base, cell = config.parent, f"sg13g2_{name}"
            with self.subTest(cell=cell):
                gds = (base / "gds" / f"{cell}.gds").read_bytes()
                shipped = name in ("inv_1", "nand2_1")  # the others are controlled by `tie/control/`
                self.clean(base / "drc" / cell, gds,
                           ["Cnt.f", "M1.c1", "M1.d", "pSD.i", "pSD.j"] if shipped else ["pSD.i"])
                lvs = json.loads((base / "lvs" / f"{cell}.json").read_text())
                netlist = (base / "lvs" / "netlists" / f"{cell}.spice").read_bytes()
                self.assertEqual((lvs["status"], lvs["error_count"], lvs["body_verification"]["status"]),
                                 ("match", 0, "verified"))
                self.assertEqual(lvs["environment"]["layout_sha256"], hashlib.sha256(gds).hexdigest())
                self.assertEqual(lvs["environment"]["reference_sha256"], hashlib.sha256(netlist).hexdigest())

    def test_the_baseline_seam_fails_before_and_is_clean_after(self):
        where = ROW_ROOT / "control"
        for name in self.sweep.SEAMS:
            self.assertEqual((where / f"{name}.gds").read_bytes(), self.sweep.seam_gds(name), name)
        boxes = [{"left": 10370, "bottom": 26594, "right": 10920, "top": 27166},
                 {"left": 10920, "bottom": 26571, "right": 10950, "top": 27189}]
        for suffix, rules in ((".json", ("nwell.width.1", "psd.space.1")), (".maximal.json", ("NW.a", "pSD.b"))):
            d = self.report(where / "drc" / "seam_old", (where / "seam_old.gds").read_bytes(), suffix)
            self.assertEqual([(v["rule"], v["bbox"]) for v in d["violations"]], list(zip(rules, boxes)))
        self.clean(where / "drc" / "seam_new", (where / "seam_new.gds").read_bytes(), ["NW.a", "pSD.b"])

    def test_the_sheets_hold_every_ordered_pair_at_every_offset(self):
        names = {"inv_1", "nand2_1", "nor2_1", "a21oi_1", "o21ai_1"}
        self.assertEqual(set(self.cells), names)
        _, _, clear = self.sweep.bound(self.cells)
        reached = self.sweep.REACH_NM
        combos = set()
        for sheet in self.sweep.SHEETS:
            with self.subTest(sheet=sheet):
                found = list(self.sweep.cases(sheet, self.cells))
                self.assertEqual([c["tile"] for c in found], list(range(self.sweep.expected_count(self.cells, sheet))))
                by_pair = defaultdict(list)
                for c in found:
                    by_pair[c["a"], c["b"]].append(c["offset_sites"])
                self.assertEqual(set(by_pair), {(a, b) for a in names for b in names})
                if sheet in self.sweep.SIDE:
                    continue
                combos.add((found[0]["rail"], found[0]["orient_a"], found[0]["orient_b"]))
                for (a, b), offsets in by_pair.items():
                    wa, wb = self.cells[a][1], self.cells[b][1]
                    self.assertEqual(offsets, list(range(offsets[0], offsets[-1] + 1)))
                    # past touching on both sides by more than any rule reaches, drawn overhang included
                    drawn = lambda n: (min(s[1] for s in self.cells[n][0].boxes), max(s[3] for s in self.cells[n][0].boxes))
                    orient_b = found[0]["orient_b"]
                    b0, b1 = drawn(b) if orient_b == "FS" else (wb - drawn(b)[1], wb - drawn(b)[0])
                    self.assertGreaterEqual(offsets[-1] * 420 + b0 - drawn(a)[1], reached, (a, b))
                    self.assertGreaterEqual(drawn(a)[0] - (offsets[0] * 420 + b1), reached, (a, b))
                    self.assertTrue({-wb // 420, 0, wa // 420} <= set(offsets))
        self.assertEqual(combos, {(r, "N", o) for r in ("vdd", "vss") for o in ("FS", "S")})
        self.assertEqual(clear, self.coverage["clear_sites"])

    def test_a_sheet_measures_the_overhang_once(self):
        """Issue #577: the clear sites are one number for a sheet, so listing a
        cross-row sheet scans the drawn boxes once, not once per ordered pair;
        a side sheet, and a sheet of no cells, not at all."""
        for sheet in self.sweep.SHEETS:
            with self.subTest(sheet=sheet):
                with patch.object(self.sweep, "bound", wraps=self.sweep.bound) as bound:
                    found = list(self.sweep.cases(sheet, self.cells))
                    scans = bound.call_count
                    self.assertEqual(list(self.sweep.cases(sheet, {})), [])
                    self.assertEqual(bound.call_count, scans)
                self.assertEqual(scans, 0 if sheet in self.sweep.SIDE else 1)
                self.assertEqual(len(found), self.sweep.expected_count(self.cells, sheet))

    def test_the_sheets_are_clean_and_the_counts_are_recorded(self):
        files = {sheet: self.sweep.gds(sheet) for sheet in self.sweep.SHEETS}
        self.assertEqual(self.sweep.coverage(files), self.coverage)
        self.assertEqual(self.coverage["cross_row_total"], {"expected": 2980, "measured": 2980})
        self.assertEqual(self.coverage["by_rail"], {"vdd": 1490, "vss": 1490})
        self.assertEqual(self.coverage["by_orient_b"], {"FS": 1490, "S": 1490})
        for sheet, data in files.items():
            with self.subTest(sheet=sheet):
                self.assertEqual(self.coverage["sheets"][sheet]["expected"], self.coverage["sheets"][sheet]["measured"])
                self.clean(ROW_ROOT / "sweep" / "drc" / sheet, data, ["NW.a", "pSD.b"])
                # nothing dropped: every box of every placed cell is on the sheet
                boxes = sum(len(self.cells[c["a"]][0].boxes) + len(self.cells[c["b"]][0].boxes)
                            for c in self.sweep.cases(sheet, self.cells))
                self.assertEqual(len(self.sweep.compose(sheet, self.cells).boxes), boxes)

    def test_a_marker_names_its_placement(self):
        for case in list(self.sweep.cases("vdd_s", self.cells))[::97]:
            x, y = case["origin_a"]
            box = {"left": x - 100, "bottom": y + 3000}
            self.assertEqual(self.sweep.tile_case("vdd_s", self.cells, box), case)

    def test_a_marker_of_a_control_names_the_seam(self):
        for name in self.sweep.SEAMS:
            report = ROW_ROOT / "control" / "drc" / f"{name}.maximal.json"
            if name == "seam_new":
                report = report.with_name("seam_old.maximal.json")
            out = io.StringIO()
            with patch.object(sys, "argv", ["sweep.py", "--tiles", str(report)]), \
                    contextlib.redirect_stdout(out):
                self.assertEqual(self.sweep.main(), 0)
            self.assertEqual(out.getvalue().splitlines(),
                             [f"{rule} a21oi_1 N inv_1 FS vdd 11" for rule in ("NW.a", "pSD.b")])

    def test_a_run_rejects_a_failed_or_stale_drc(self):
        '''A checkout already holds reports, so a failing `klt` must not be
        able to leave them to be read as this run's verdict.'''
        gds = ROW_ROOT / "control" / "seam_new.gds"
        current = "sha256:" + hashlib.sha256(gds.read_bytes()).hexdigest()
        earlier = json.dumps({"status": "clean", "provenance": {"input": {"content_hash": current}}})
        stale = json.dumps({"provenance": {"input": {"content_hash": "sha256:0"}}})
        with tempfile.TemporaryDirectory() as tmp:
            report = pathlib.Path(tmp) / "report.json"

            def drc(code, writes):
                script = "import pathlib, sys\n"
                if writes is not None:
                    script += f"pathlib.Path({str(report)!r}).write_text({writes!r})\n"
                script += f"print('tool diagnostic', file=sys.stderr)\nsys.exit({code})"
                report.write_text(earlier)
                return self.sweep.drc([sys.executable, "-c", script], tmp, report, gds, 0)

            for code, writes, message in ((1, None, "exit 1, expected 0\ntool diagnostic"),
                                          (3, earlier, "exit 3, expected 0"),
                                          (0, None, "wrote no report"),
                                          (0, stale, "not of the current seam_new.gds")):
                with self.subTest(message=message):
                    with self.assertRaisesRegex(RuntimeError, message):
                        drc(code, writes)
                    self.assertEqual(report.read_text(), earlier)
            self.assertEqual(drc(0, earlier), json.loads(earlier))

    def test_the_setback_rule_is_checked(self):
        cfg = json.loads((ROW_ROOT / "config.json").read_text())
        cell = cfg["cells"][0]
        for value, exc, message in ((305, ValueError, "multiple of the 10 nm grid"),
                                    (320, gl.PlaceError, "under its enclosure")):
            with self.subTest(value=value):
                bad = copy.deepcopy(cfg)
                bad["layout"]["rules"]["row_edge_setback_nm"] = value
                with self.assertRaisesRegex(exc, message):
                    layout_of(cell, bad) if exc is gl.PlaceError else gl.validate(bad)
        bad = copy.deepcopy(cfg)
        del bad["layout"]["tap_column_nm"]
        for key in ("psd_min_area_nm2", "well_tie_min_height_nm", "nwell_edge_strip_nm", "tap_implant_enc_nm"):
            del bad["layout"]["rules"][key]
        with self.assertRaisesRegex(ValueError, "row_edge_setback_nm needs"):
            gl.validate(bad)
        with self.assertRaisesRegex(gl.PlaceError, "maze plan"):
            without = copy.deepcopy(cell)
            del without["stage_order"]
            layout_of(without, cfg)


# issue #573: cell -> (committed config set that drew it before, its width there)
ROW_REST = {"inv_2": ("tie", 2940), "inv_4": ("tie", 4200), "nand2_2": ("tie_maze", 4200),
            "nand3_1": ("tie_maze", 5040), "nand4_1": ("tie_maze", 6300), "nor2_2": ("tie_maze", 6300),
            "nor3_1": ("tie_closure", 5460), "a22oi_1": ("tie_maze", 6300), "and2_1": ("tie_maze", 4200),
            "or2_1": ("tie_maze", 5040), "or2_2": ("tie_maze", 5880), "buf_1": ("tie_maze", 3360)}


class RowSetbackAll(unittest.TestCase):
    """Issue #573: the other twelve tie-column masters with the row edge
    setback, and all 17 abutted across rows and within a row. Tool-free, like
    RowSetbackAbutment, whose report checks it reuses."""

    report = RowSetbackAbutment.report
    clean = RowSetbackAbutment.clean
    test_a_sheet_measures_the_overhang_once = RowSetbackAbutment.test_a_sheet_measures_the_overhang_once

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROW_ROOT))
        cls.addClassCleanup(sys.path.remove, str(ROW_ROOT))
        import sweep

        cls.sweep = sweep
        sys.path.insert(0, str(LAYOUT / "pilot"))
        cls.addClassCleanup(sys.path.remove, str(LAYOUT / "pilot"))
        cls.cells = sweep.drawings(sweep.ALL)
        cls.coverage = json.loads((ROW_ROOT / "all" / "coverage.json").read_text())

    def test_the_seventeen_masters_are_the_tie_column_set(self):
        import abut_sheets

        self.assertEqual(sorted(f"sg13g2_{n}" for n in self.cells), sorted(abut_sheets.CELLS))
        self.assertEqual(set(self.cells), set(self.sweep.NEW) | set(ROW_REST))

    def test_the_masters_are_fresh_and_keep_their_interfaces(self):
        for config, count in (("rest/config.json", 11), ("a22oi/config.json", 1)):
            r = run("--config", str(ROW_ROOT / config), "--check")
            self.assertEqual((r.returncode, r.stdout), (0, f"gen_layouts: {count} GDS fresh\n"), r.stderr)
        import abut

        for name, (source, old_width) in ROW_REST.items():
            with self.subTest(cell=name):
                old_shapes, width, _, _ = abut.placed(source, f"sg13g2_{name}")
                shapes, new_width, _ = self.cells[name]
                self.assertEqual((width, new_width), (old_width, old_width))
                self.assertEqual(sorted(t for *_, t in shapes.labels), sorted(t for *_, t in old_shapes.labels))
                self.assertEqual(off_grid_labels(shapes, 420), [])
                top = {layer: max(b[4] for b in shapes.boxes if b[0] == layer) for layer in ("nwell", "psd")}
                self.assertEqual(top["nwell"], 3360 - 310)
                self.assertLessEqual(top["psd"], 3360 - 310 // 2 - 10)

    def test_each_master_is_clean_and_matches(self):
        for name in ROW_REST:
            base, cell = self.sweep.ALL[name].parent, f"sg13g2_{name}"
            with self.subTest(cell=cell):
                gds = (base / "gds" / f"{cell}.gds").read_bytes()
                shipped = name in ("inv_2", "inv_4")
                self.clean(base / "drc" / cell, gds,
                           ["Cnt.f", "M1.c1", "M1.d", "pSD.i", "pSD.j"] if shipped else ["pSD.i"])
                lvs = json.loads((base / "lvs" / f"{cell}.json").read_text())
                netlist = (base / "lvs" / "netlists" / f"{cell}.spice").read_bytes()
                self.assertEqual((lvs["status"], lvs["error_count"], lvs["body_verification"]["status"]),
                                 ("match", 0, "verified"))
                self.assertEqual(lvs["environment"]["layout_sha256"], hashlib.sha256(gds).hexdigest())
                self.assertEqual(lvs["environment"]["reference_sha256"], hashlib.sha256(netlist).hexdigest())

    def test_the_record_tabulates_the_counts_of_each_sheet(self):
        record = (ROW_ROOT / "RECORD-all.md").read_text()
        rows = re.findall(r"(?m)^\| `((?:vdd|vss|side)\w*)` \|.*\| (\d+) \| (\d+) \| clean \| clean \|$", record)
        self.assertEqual({name: (int(e), int(m)) for name, e, m in rows},
                         {name: (s["expected"], s["measured"]) for name, s in self.coverage["sheets"].items()})
        cross = self.coverage["sheets"]["vdd_fs"]["expected"]
        self.assertIn(f"= {cross} placements per sheet", record)

    def test_the_sheets_are_of_all_ordered_pairs_clean_and_counted(self):
        names = set(self.cells)
        files = {sheet: self.sweep.gds(sheet, self.sweep.ALL) for sheet in self.sweep.SHEETS}
        self.assertEqual(self.sweep.coverage(files, self.sweep.ALL), self.coverage)
        self.assertEqual(self.coverage["cross_row_total"], {"expected": 38284, "measured": 38284})
        self.assertEqual(self.coverage["by_rail"], {"vdd": 19142, "vss": 19142})
        self.assertEqual(self.coverage["by_orient_b"], {"FS": 19142, "S": 19142})
        _, _, clear = self.sweep.bound(self.cells)
        for sheet, data in files.items():
            with self.subTest(sheet=sheet):
                found = list(self.sweep.cases(sheet, self.cells))
                by_pair = defaultdict(list)
                for c in found:
                    by_pair[c["a"], c["b"]].append(c["offset_sites"])
                    self.assertEqual([v % 420 for v in (*c["origin_a"], *c["origin_b"])], [0] * 4)
                self.assertEqual(set(by_pair), {(a, b) for a in names for b in names})
                self.assertEqual(len(by_pair), 289)
                if sheet not in self.sweep.SIDE:
                    for (a, b), offsets in by_pair.items():
                        wa, wb = self.cells[a][1] // 420, self.cells[b][1] // 420
                        self.assertEqual(offsets, list(range(-(wb + clear), wa + clear + 1)))
                self.clean(ROW_ROOT / "all" / "drc" / sheet, data, ["NW.a", "pSD.b"])


if __name__ == "__main__":
    unittest.main()
