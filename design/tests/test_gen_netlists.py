"""Tests for design/gen_netlists.py against the demo config.

The generated netlists are parsed independently of the generator and checked
with a switch-level truth-table simulation. Models are the demo config's
placeholder names, not any PDK.
"""
import contextlib
import copy
import io
import itertools
import json
import pathlib
import sys
import tempfile
import types
import unittest
from fractions import Fraction

DESIGN = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DESIGN))
import gen_netlists as gn  # noqa: E402

CONFIG = DESIGN / "example_config.json"
CFG = json.loads(CONFIG.read_text())
PROC = CFG["process"]
FILES = gn.generate(CFG, CONFIG.name)
HALF = Fraction(1, 2)
FIXTURE_HEADER = ["* {name} (KNOWN-BAD FIXTURE) -- every w= halved.", "* NOT a library view."]


def one_cell_cfg(inputs, outputs, **proc):
    cfg = copy.deepcopy(CFG)
    cfg["process"].update(proc)
    cfg["cells"] = [{"name": "t", "family": "t", "drive": 1, "inputs": inputs, "outputs": outputs}]
    return cfg


def parse_netlist(text):
    devs, ports = [], None
    for line in text.splitlines():
        if line.startswith(".subckt"):
            ports = line.split()[2:]
        elif line.startswith("X"):
            t = line.split()
            params = dict(p.split("=") for p in t[6:])
            devs.append((t[5], t[1], t[2], t[3], params))
    return ports, devs


def switch_level(devs, vec):
    vdd, vss = PROC["vdd_net"], PROC["vss_net"]
    val = dict(vec, **{vdd: 1, vss: 0})
    for _ in range(len(devs) + 2):
        parent = {}

        def find(x):
            parent.setdefault(x, x)
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        for model, d, g, s, _ in devs:
            gv = val.get(g)
            if gv is None:
                continue
            if (model == PROC["nmos_model"] and gv == 1) or (model == PROC["pmos_model"] and gv == 0):
                parent[find(d)] = find(s)
        new = dict(vec, **{vdd: 1, vss: 0})
        for n in {n for _, d, _, s, _ in devs for n in (d, s)}:
            hi, lo = find(n) == find(vdd), find(n) == find(vss)
            if hi and lo:
                raise AssertionError(f"short between rails via {n}")
            if hi or lo:
                new[n] = int(hi)
        if new == val:
            return val
        val = new
    return val


class TopologyTest(unittest.TestCase):
    def test_truth_tables_switch_level_all_cells(self):
        for cell in CFG["cells"]:
            ports, devs = parse_netlist(FILES[f"{cell['name']}.spice"])
            self.assertEqual(ports, cell["inputs"] + sorted(cell["outputs"]) + [PROC["vdd_net"], PROC["vss_net"]])
            for bits in itertools.product((0, 1), repeat=len(cell["inputs"])):
                vec = dict(zip(cell["inputs"], bits))
                got = switch_level(devs, vec)
                for pin, fn in cell["outputs"].items():
                    self.assertEqual(got.get(pin), gn.evaluate(gn.parse(fn), vec), f"{cell['name']} {vec} {pin}")

    def test_demo_covers_required_topologies(self):
        fams = {c["family"] for c in CFG["cells"]}
        for f in ("inv", "nand2", "a21oi", "buf", "a21o", "xor2", "xnor2", "mux2", "mux2i"):
            self.assertIn(f, fams)

    def test_non_inverting_has_output_inverter(self):
        _, devs = parse_netlist(FILES["demo_buf_2.spice"])
        self.assertEqual(len(devs), 4)  # stage inverter + output inverter

    def test_xor_shares_complement_literals(self):
        _, devs = parse_netlist(FILES["demo_xor2_1.spice"])
        inverters = [d for d in devs if d[2] in ("A", "B") and d[1].endswith("_b")]
        self.assertEqual(len(inverters), 4)  # one n+p unit inverter each for A and B, not per use

    def test_four_input_stack_compensation(self):
        _, devs = parse_netlist(FILES["demo_nand4_1.spice"])
        nw = {int(p["w"][:-1]) for m, *_, p in devs if m == PROC["nmos_model"]}
        self.assertEqual(nw, {PROC["unit_n_nm"] * 4})

    def test_finger_caps_respected(self):
        for text in FILES.values():
            for model, _, _, _, prm in parse_netlist(text)[1]:
                w, ng = int(prm["w"][:-1]), int(prm["ng"])
                cap = PROC["finger_max_n"] if model == PROC["nmos_model"] else PROC["finger_max_p"]
                self.assertLessEqual(w / ng, cap)
                self.assertEqual(w % ng, 0)

    def test_gate_shared_devices_share_finger_count(self):
        # a layout gate column crosses both pull networks, so every device on
        # one gate net is drawn with the same finger count (the larger); the
        # netlist must state that same decomposition, or resimulating it
        # against the extracted layout compares a different device than the
        # layout drew and folds the representation into the parasitic delta
        _, devs = parse_netlist(FILES["demo_inv_2.spice"])
        per_gate = {}
        for model, _, gate, _, prm in devs:
            per_gate.setdefault(gate, set()).add(int(prm["ng"]))
        self.assertEqual(per_gate, {"A": {2}})

    def test_gate_shared_fold_keeps_total_width(self):
        _, devs = parse_netlist(FILES["demo_inv_2.spice"])
        widths = {(m, int(p["w"][:-1])) for m, _, _, _, p in devs}
        self.assertEqual(widths, {(PROC["nmos_model"], 2 * PROC["unit_n_nm"]),
                                  (PROC["pmos_model"], 2 * PROC["unit_p_nm"])})

    def test_unequal_gate_fingers_keep_each_devices_legal_split(self):
        cfg = one_cell_cfg(["A"], {"Y": "!A"}, unit_n_nm=510, unit_p_nm=1300)
        _, devs = parse_netlist(gn.generate(cfg)["t.spice"])
        self.assertEqual({(p["w"], p["ng"]) for *_, p in devs},
                         {("510n", "1"), ("1300n", "2")})

    def test_config_injection_changes_output(self):
        cfg = copy.deepcopy(CFG)
        cfg["process"].update(nmos_model="other_n", nmos_prefix="MN")
        text = gn.generate(cfg, CONFIG.name)["demo_inv_1.spice"]
        self.assertIn("other_n", text)
        self.assertIn("\nMN0 ", text)
        self.assertNotIn("demo_nmos", text)


class ParserTest(unittest.TestCase):
    def test_rejects_mixed_operators(self):
        for bad in ("A^B*C", "A+B^C", "A*B+C", "!(A*B+C)"):
            with self.assertRaises(ValueError, msg=bad):
                gn.parse(bad)
        self.assertEqual(gn.evaluate(gn.parse("A^B^C"), {"A": 1, "B": 1, "C": 1}), 1)

    def test_rejects_empty_and_malformed(self):
        for bad in ("", "   ", "A*", "(A*B", "A B", "*A"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                gn.parse(bad)

    def test_single_input_cell(self):
        self.assertEqual(len(gn.generate(one_cell_cfg(["A"], {"Y": "!A"}))), 1)

    def bad(self, mutate):
        cfg = copy.deepcopy(CFG)
        mutate(cfg)
        with self.assertRaises(ValueError):
            gn.generate(cfg)

    def test_invalid_config_rejected(self):
        self.bad(lambda c: c["cells"][0].update(outputs={"Y": "!Z"}))
        self.bad(lambda c: c["process"].pop("unit_n_nm"))
        self.bad(lambda c: c["cells"][0].update(outputs={"Y": ""}))

    def test_schema_version_must_be_1(self):
        self.bad(lambda c: c.update(schema_version=99))
        self.bad(lambda c: c.pop("schema_version"))
        self.bad(lambda c: c.update(schema_version=True))


class PinNameAndGridTest(unittest.TestCase):
    def test_reserved_pin_names_rejected(self):
        bad = [(["n1"], {"Y": "!n1"}), (["A_b"], {"Y": "!A_b"}), (["A"], {"Y_i": "!A"}),
               (["A"], {"Y_b": "!A"}), (["VDD"], {"Y": "!VDD"}), (["A"], {"VSS": "!A"}),
               (["A", "B"], {"A": "!B"}), (["n12"], {"Y": "!n12"})]
        for ins, outs in bad:
            with self.assertRaises(ValueError, msg=(ins, outs)) as cm:
                gn.generate(one_cell_cfg(ins, outs))
            self.assertIn("'t'", str(cm.exception))

    def test_legal_pin_names_accepted(self):
        for ins, outs in [(["n"], {"Y": "!n"}), (["nA"], {"Y": "!nA"}), (["A_B"], {"Y": "!A_B"}),
                          (["A1", "S"], {"X": "A1*S"})]:
            gn.generate(one_cell_cfg(ins, outs))

    def test_grid_nm(self):
        with self.assertRaises(ValueError):
            gn.generate(one_cell_cfg(["A"], {"Y": "!A"}, unit_n_nm=505))
        gn.generate(one_cell_cfg(["A"], {"Y": "!A"}, unit_n_nm=505, grid_nm=5))
        for bad in (0, -5, 2.5, True, "5"):
            with self.assertRaises(ValueError, msg=bad):
                gn.generate(one_cell_cfg(["A"], {"Y": "!A"}, grid_nm=bad))

    def test_grid_drives_finger_split(self):
        c = gn.Cell("t", dict(PROC, grid_nm=5, finger_max_n=300))
        c.add("n", "a", "b", "c", 505)  # only 101 fingers of 5 nm fit the 5 nm grid under the cap
        self.assertEqual(c.devices[0][5], 101)
        with self.assertRaises(ValueError):
            gn.Cell("t", dict(PROC, finger_max_n=300)).add("n", "a", "b", "c", 505)


class ScaledFixtureTest(unittest.TestCase):
    """A width-scaled fixture set: the same cells with every w= scaled after
    the finger counts were chosen, under a comment-only fixture header."""

    def test_scaling_touches_w_only(self):
        plain = gn.generate(CFG, CONFIG.name)
        scaled = gn.generate(CFG, CONFIG.name, HALF, FIXTURE_HEADER)
        for name, text in scaled.items():
            body = [line for line in text.splitlines() if not line.startswith("*")]
            ref = [line for line in plain[name].splitlines() if not line.startswith("*")]
            self.assertEqual([line[:1] for line in body], [line[:1] for line in ref], name)
            for new, old in zip(body, ref):
                if not new.startswith("X"):
                    self.assertEqual(new, old)
                    continue
                self.assertEqual(new.split()[:6], old.split()[:6])
                new_p = dict(p.split("=") for p in new.split()[6:])
                old_p = dict(p.split("=") for p in old.split()[6:])
                self.assertEqual(int(new_p.pop("w")[:-1]) * 2, int(old_p.pop("w")[:-1]))
                self.assertEqual(new_p, old_p)

    def test_finger_counts_are_chosen_before_scaling(self):
        """demo_inv_2's 1000 n / 1600 n pair is folded to ng=2 (see
        test_gate_shared_devices_share_finger_count); halved first, 500 n /
        800 n would fit in one finger, so the scale must come after the fold."""
        text = gn.generate(CFG, CONFIG.name, HALF, FIXTURE_HEADER)["demo_inv_2.spice"]
        self.assertEqual({(p["w"], p["ng"]) for *_, p in parse_netlist(text)[1]},
                         {("500n", "2"), ("800n", "2")})

    def test_fixture_header_replaces_the_library_header(self):
        lines = gn.generate(CFG, CONFIG.name, HALF, FIXTURE_HEADER)["demo_inv_1.spice"].splitlines()
        self.assertEqual(lines[:3], ["* demo_inv_1 (KNOWN-BAD FIXTURE) -- every w= halved.",
                                     "* NOT a library view.",
                                     ".subckt demo_inv_1 A Y VDD VSS"])

    def test_header_is_comment_lines_with_the_name_placeholder_only(self):
        for bad in ([], ["* ok", ""], ["* ok", "XMN0 Y A VSS VSS demo_nmos w=1n"],
                    ["* {0}"], ["* {"], ["* }"]):
            with self.assertRaises(ValueError, msg=bad):
                gn.generate(CFG, CONFIG.name, HALF, bad)

    def test_scale_and_header_go_together(self):
        """A scaled set under the generated (library) header would read as a library view."""
        with self.assertRaises(ValueError):
            gn.generate(CFG, CONFIG.name, HALF)
        with self.assertRaises(ValueError):
            gn.generate(CFG, CONFIG.name, fixture_header=FIXTURE_HEADER)

    def test_unit_scale_is_not_a_fixture_set(self):
        """Scale 1 under a fixture header is the library labelled as a fixture."""
        for unit in (1, Fraction(1), Fraction("1.0"), Fraction(2, 2)):
            with self.assertRaises(ValueError, msg=unit) as cm:
                gn.generate(CFG, CONFIG.name, unit, FIXTURE_HEADER)
            self.assertIn("scale_w must differ from 1", str(cm.exception))
            self.assertNotIn("go together", str(cm.exception))

    def test_scale_is_positive_and_keeps_whole_nm(self):
        for bad in (0, Fraction(-1, 2), Fraction(1, 3)):
            with self.assertRaises(ValueError, msg=bad):
                gn.generate(CFG, CONFIG.name, bad, FIXTURE_HEADER)

    def test_cells_emits_only_the_named_subset(self):
        """`cells` is what a fixture directory holding fewer cells than the
        config holds: exactly the named cells, each the same bytes as its
        file in the whole set, whichever order they are named in."""
        full = gn.generate(CFG, CONFIG.name, HALF, FIXTURE_HEADER)
        names = ["demo_nand2_1", "demo_inv_1"]  # not config order, on purpose
        sub = gn.generate(CFG, CONFIG.name, HALF, FIXTURE_HEADER, names)
        self.assertEqual(set(sub), {f"{n}.spice" for n in names})
        self.assertEqual(sub, {name: full[name] for name in sub})
        self.assertEqual(sub, gn.generate(CFG, CONFIG.name, HALF, FIXTURE_HEADER, names[::-1]))

    def test_unknown_cell_is_an_error_not_a_skip(self):
        with self.assertRaises(ValueError) as cm:
            gn.generate(CFG, CONFIG.name, HALF, FIXTURE_HEADER, ["demo_inv_1", "nope"])
        self.assertIn("'nope'", str(cm.exception))
        for cell in CFG["cells"]:  # the message names what is selectable
            self.assertIn(cell["name"], str(cm.exception))
        with self.assertRaises(ValueError):  # selecting nothing would prune the directory
            gn.generate(CFG, CONFIG.name, HALF, FIXTURE_HEADER, [])

    def test_cells_accepts_an_iterator_like_a_list(self):
        """The selection is read once: an iterator must neither come back empty
        (the unknown-name check spending it) nor bypass the empty-selection error."""
        names = ["demo_inv_1", "demo_nand2_1"]
        want = gn.generate(CFG, CONFIG.name, HALF, FIXTURE_HEADER, names)
        self.assertEqual(len(want), 2)
        self.assertEqual(gn.generate(CFG, CONFIG.name, HALF, FIXTURE_HEADER, iter(names)), want)
        with self.assertRaises(ValueError):
            gn.generate(CFG, CONFIG.name, HALF, FIXTURE_HEADER, iter([]))
        with self.assertRaises(ValueError):
            gn.generate(CFG, CONFIG.name, HALF, FIXTURE_HEADER, iter(["demo_inv_1", "nope"]))

    def test_cells_needs_the_fixture_set(self):
        """A partial directory is a fixture's shape, never the library's: write
        mode prunes what the selection does not name, which on the library
        directory would delete netlists."""
        with self.assertRaises(ValueError):
            gn.generate(CFG, CONFIG.name, cells=["demo_inv_1"])


class DeterminismAndCheckTest(unittest.TestCase):
    def run_cli(self, *args):
        """The CLI in-process: a .returncode / .stdout / .stderr result."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = gn.main(list(args))
        return types.SimpleNamespace(returncode=rc, stdout=out.getvalue(), stderr=err.getvalue())

    def test_two_runs_identical(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            self.assertEqual(self.run_cli("--config", str(CONFIG), "--out", a).returncode, 0)
            self.assertEqual(self.run_cli("--config", str(CONFIG), "--out", b).returncode, 0)
            fa = {p.name: p.read_bytes() for p in pathlib.Path(a).glob("*.spice")}
            fb = {p.name: p.read_bytes() for p in pathlib.Path(b).glob("*.spice")}
            self.assertEqual(fa, fb)
            self.assertEqual(len(fa), len(CFG["cells"]))

    def test_check_detects_stale_missing_and_stray(self):
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td)
            self.assertEqual(self.run_cli("--config", str(CONFIG), "--out", td).returncode, 0)
            self.assertEqual(self.run_cli("--config", str(CONFIG), "--out", td, "--check").returncode, 0)
            (out / "demo_inv_1.spice").write_text("x\n")
            (out / "demo_inv_2.spice").unlink()
            (out / "demo_extra_1.spice").write_text("x\n")
            r = self.run_cli("--config", str(CONFIG), "--out", td, "--check")
            self.assertEqual(r.returncode, 1)
            for word in ("stale", "missing", "stray"):
                self.assertIn(word, r.stderr)

    def test_check_rejects_crlf_rewrite_and_leaves_input_intact(self):
        # a CRLF rewrite changes no line content, so the check must compare
        # the exact bytes the generator writes, not normalized text (#196)
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td)
            self.assertEqual(self.run_cli("--config", str(CONFIG), "--out", td).returncode, 0)
            spice = out / "demo_inv_1.spice"
            crlf = spice.read_bytes().replace(b"\n", b"\r\n")
            spice.write_bytes(crlf)
            r = self.run_cli("--config", str(CONFIG), "--out", td, "--check")
            self.assertEqual(r.returncode, 1)
            self.assertIn("stale", r.stderr)
            self.assertEqual(spice.read_bytes(), crlf)  # --check writes nothing

    def test_check_fails_on_empty_dir(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(self.run_cli("--config", str(CONFIG), "--out", td, "--check").returncode, 1)

    def test_bad_config_exit_2(self):
        with tempfile.TemporaryDirectory() as td:
            bad = pathlib.Path(td) / "bad.json"
            bad.write_text("{}")
            self.assertEqual(self.run_cli("--config", str(bad), "--out", td).returncode, 2)

    def _run_bad(self, **proc_over):
        cfg = copy.deepcopy(CFG)
        cfg["process"].update(proc_over)
        with tempfile.TemporaryDirectory() as td:
            c = pathlib.Path(td) / "c.json"
            c.write_text(json.dumps(cfg))
            return self.run_cli("--config", str(c), "--out", td)

    def test_off_grid_unit_width_exit_2(self):
        self.assertEqual(self._run_bad(unit_n_nm=505).returncode, 2)
        self.assertEqual(self._run_bad(unit_p_nm=805).returncode, 2)

    def test_finger_cap_below_grid_exit_2(self):
        self.assertEqual(self._run_bad(finger_max_n=5).returncode, 2)

    def test_cli_writes_and_checks_the_fixture_set(self):
        with tempfile.TemporaryDirectory() as td:
            header = pathlib.Path(td) / "header.txt"
            header.write_text("\n".join(FIXTURE_HEADER) + "\n")
            argv = ("--config", str(CONFIG), "--scale-w", "0.5", "--fixture-header", str(header),
                    "--out", td)
            r = self.run_cli(*argv, "--check")
            self.assertEqual((r.returncode, r.stderr.count("missing: ")), (1, len(FILES)))
            self.assertEqual(self.run_cli(*argv).returncode, 0)
            want = gn.generate(CFG, CONFIG.name, HALF, FIXTURE_HEADER)
            got = {p.name: p.read_bytes() for p in pathlib.Path(td).glob("*.spice")}
            self.assertEqual(got, {name: text.encode() for name, text in want.items()})
            r = self.run_cli(*argv, "--check")
            self.assertEqual((r.returncode, r.stdout.strip()), (0, f"gen_netlists: {len(FILES)} netlists fresh"))
            victim = pathlib.Path(td) / "demo_inv_1.spice"
            victim.write_text(victim.read_text().replace("w=250n", "w=240n"))
            r = self.run_cli(*argv, "--check")
            self.assertEqual(r.returncode, 1)
            self.assertIn(f"stale: {victim}", r.stderr)
            self.assertIn("-XMN0 Y A VSS VSS demo_nmos w=240n", r.stderr)
            self.assertIn("+XMN0 Y A VSS VSS demo_nmos w=250n", r.stderr)

    def test_cli_writes_and_checks_a_cell_subset(self):
        """--cells: the unselected config cells are neither missing nor stray
        when absent, a stray when present; the selected files are gated exactly
        like a whole set, and the repair hint repeats the selector."""
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td)
            header = out / "header.txt"
            header.write_text("\n".join(FIXTURE_HEADER) + "\n")
            argv = ("--config", str(CONFIG), "--scale-w", "0.5", "--fixture-header", str(header),
                    "--cells", "demo_nand2_1,demo_inv_1", "--out", td)
            r = self.run_cli(*argv, "--check")
            self.assertEqual((r.returncode, r.stderr.count("missing: ")), (1, 2))
            for absent in ("demo_inv_2", "demo_inv_4", "stray"):
                self.assertNotIn(absent, r.stderr)
            self.assertEqual(self.run_cli(*argv).returncode, 0)
            want = gn.generate(CFG, CONFIG.name, HALF, FIXTURE_HEADER, ["demo_nand2_1", "demo_inv_1"])
            got = {p.name: p.read_bytes() for p in out.glob("*.spice")}
            self.assertEqual(got, {name: text.encode() for name, text in want.items()})
            r = self.run_cli(*argv, "--check")
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "gen_netlists: 2 netlists fresh"))
            stray = out / "demo_inv_2.spice"  # a config cell, but not a selected one
            stray.write_text("x\n")
            r = self.run_cli(*argv, "--check")
            self.assertEqual((r.returncode, r.stderr.count("stray: ")), (1, 1))
            self.assertIn(f"stray: {stray} is not selected by --cells", r.stderr)
            stray.unlink()
            victim = out / "demo_inv_1.spice"
            victim.write_text(victim.read_text().replace("w=250n", "w=240n"))
            r = self.run_cli(*argv, "--check")
            self.assertEqual(r.returncode, 1)
            self.assertIn(f"stale: {victim}", r.stderr)
            self.assertIn(f"--cells demo_nand2_1,demo_inv_1 --out {td}", r.stderr)
            victim.unlink()
            r = self.run_cli(*argv, "--check")
            self.assertEqual((r.returncode, r.stderr.count("missing: ")), (1, 1))
            self.assertIn(f"missing: {victim}", r.stderr)

    def test_cli_rejects_unknown_cell_before_writing(self):
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td)
            header = out / "header.txt"
            header.write_text("\n".join(FIXTURE_HEADER) + "\n")
            kept = out / "demo_inv_1.spice"
            kept.write_text("committed fixture, must survive a refused run\n")
            r = self.run_cli("--config", str(CONFIG), "--scale-w", "0.5", "--fixture-header", str(header),
                             "--cells", "demo_inv_1,nope", "--out", td)
            self.assertEqual((r.returncode, r.stdout), (2, ""))
            self.assertIn("gen_netlists: --cells: unknown cell 'nope'", r.stderr)
            self.assertIn(f"(the config has {', '.join(c['name'] for c in CFG['cells'])})", r.stderr)
            self.assertEqual(kept.read_text(), "committed fixture, must survive a refused run\n")

    def test_cli_cells_without_out_leaves_the_library_alone(self):
        """A subset write prunes its directory; without --out that would be the
        library's default one. It must be refused with every library file intact."""
        with tempfile.TemporaryDirectory() as td:
            cfg = pathlib.Path(td) / "config.json"
            cfg.write_text(CONFIG.read_text())
            header = pathlib.Path(td) / "header.txt"
            header.write_text("\n".join(FIXTURE_HEADER) + "\n")
            self.assertEqual(self.run_cli("--config", str(cfg)).returncode, 0)
            lib = pathlib.Path(td) / "netlists"
            before = {p.name: p.read_bytes() for p in lib.glob("*.spice")}
            self.assertEqual(len(before), len(CFG["cells"]))
            with self.assertRaises(SystemExit) as cm:
                self.run_cli("--config", str(cfg), "--scale-w", "0.5", "--fixture-header", str(header),
                             "--cells", "demo_inv_1,demo_nand2_1")
            self.assertEqual(cm.exception.code, 2)
            self.assertEqual({p.name: p.read_bytes() for p in lib.glob("*.spice")}, before)

    def test_cli_rejects_cells_without_the_fixture_flags(self):
        """--cells on the library netlists would prune the cells not named."""
        with self.assertRaises(SystemExit) as cm:
            gn.main(["--config", str(CONFIG), "--cells", "demo_inv_1", "--out", "unused"])
        self.assertEqual(cm.exception.code, 2)

    def test_cli_rejects_scale_without_header_and_vice_versa(self):
        for flags in (["--scale-w", "0.5"], ["--fixture-header", "header.txt"]):
            with self.assertRaises(SystemExit) as cm:
                gn.main(["--config", str(CONFIG), *flags, "--out", "unused"])
            self.assertEqual(cm.exception.code, 2)

    def test_cli_rejects_unit_scale_naming_the_scale_not_the_config(self):
        with tempfile.TemporaryDirectory() as td:
            header = pathlib.Path(td) / "header.txt"
            header.write_text("\n".join(FIXTURE_HEADER) + "\n")
            for spelling in ("1", "1.0", "2/2"):
                err = io.StringIO()
                with contextlib.redirect_stderr(err), self.assertRaises(SystemExit, msg=spelling) as cm:
                    gn.main(["--config", str(CONFIG), "--scale-w", spelling, "--fixture-header", str(header), "--out", td])
                self.assertEqual(cm.exception.code, 2, spelling)
                self.assertIn("--scale-w must differ from 1", err.getvalue(), spelling)
                self.assertNotIn("invalid config", err.getvalue(), spelling)
            self.assertEqual(list(pathlib.Path(td).glob("*.spice")), [])

    def test_cli_rejects_non_comment_fixture_header(self):
        with tempfile.TemporaryDirectory() as td:
            header = pathlib.Path(td) / "header.txt"
            header.write_text("* ok\n.subckt rogue\n")
            r = self.run_cli("--config", str(CONFIG), "--scale-w", "0.5", "--fixture-header", str(header), "--out", td)
            self.assertEqual((r.returncode, r.stdout), (2, ""))
            self.assertIn(f"fixture header {header}: every line must be a comment", r.stderr)
            self.assertEqual(list(pathlib.Path(td).glob("*.spice")), [])


if __name__ == "__main__":
    unittest.main()
