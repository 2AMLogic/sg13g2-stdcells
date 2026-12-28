"""The add8 benchmark runner publishes a record only when both legs succeed. No EDA tools."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "flow/benchmark"))

import run_benchmark


def _fake_tools(monkeypatch, fail_sta_of=None):
    """Stand-ins for the external tools; the runner's own file handling stays real."""
    netlist = "module add8; endmodule\n"

    def synthesize(cells, work):
        for name in ("cells.genlib", "synthesize.ys", "yosys.log"):
            (work / name).write_text("")
        (work / "add8.v").write_text(netlist)
        return work / "add8.v"

    def run(argv, cwd, log=None):
        # Only the cell census calls `run` here. Like Yosys, split its command on whitespace.
        command = argv[-1].split(";")[0].split()
        assert command[0] == "read_verilog"
        assert all((cwd / name).is_file() for name in command[1:]), command
        stat = {"modules": {"\\add8": {"num_cells_by_type": {}}}}
        (cwd / "stat.json").write_text(json.dumps(stat))

    def prove_equivalent(netlist, cells, work):
        for name in ("equiv.ys", "equiv.log"):
            (work / name).write_text("")
        return "equivalent"

    def simulate(netlist, cells, work, vectors):
        for name in ("tb.v", "cells_func.v"):
            (work / name).write_text("")
        return {}

    def sta(leg, netlist, activity, work, installed):
        if leg["cell_library"] == fail_sta_of:
            raise SystemExit("klt sta failed")
        (work / "sta.request.json").write_text("{}\n")
        stages = [{"path_ns": 2.0}, {"path_ns": 3.0}]
        return {
            "worst_setup_path": {"startpoint": "a", "endpoint": "y", "slack_ns": 5.0,
                                 "stages": {"stages": stages}},
            "power_breakdown_mw": {"internal": 1.0, "switching": 1.0, "leakage": 0.0, "total": 2.0},
            "power_basis": {},
            "electrical_checks": {"max_capacitance": {"violation_count": 0},
                                  "max_transition": {"violation_count": 0}},
        }

    monkeypatch.setattr(run_benchmark, "liberty_cells", lambda path: {"c": {"area_um2": 1.0, "pins": {}}})
    monkeypatch.setattr(run_benchmark, "tool_version", lambda argv, pattern: "0")
    monkeypatch.setattr(run_benchmark, "installed_pdk", lambda work: work)
    # One instance per leg, so the area ratio is defined.
    real_census = run_benchmark.netlist_cells

    def census(netlist, cells, work):
        real_census(netlist, cells, work)
        return {"c": 1}

    for name, fake in [("synthesize", synthesize), ("run", run), ("netlist_cells", census),
                       ("prove_equivalent", prove_equivalent), ("simulate", simulate), ("sta", sta)]:
        monkeypatch.setattr(run_benchmark, name, fake)


def _main(tmp_path, record):
    return run_benchmark.main(["--scratch", str(tmp_path / "scratch"), "--record", str(record)])


def test_record_destination_may_contain_spaces(tmp_path, monkeypatch):
    _fake_tools(monkeypatch)
    record = tmp_path / "record space" / "run 1"
    assert _main(tmp_path, record) == 0
    assert (record / "benchmark.json").is_file()
    assert (record / "own/add8.v").is_file()
    assert [p.name for p in record.parent.iterdir()] == ["run 1"]


def test_failed_run_leaves_the_destination_free_for_a_retry(tmp_path, monkeypatch):
    record = tmp_path / "records" / "run"
    with monkeypatch.context() as failing:
        _fake_tools(failing, fail_sta_of=run_benchmark.LEGS["baseline"]["cell_library"])
        with pytest.raises(SystemExit, match="klt sta failed"):
            _main(tmp_path, record)
    assert list(record.parent.iterdir()) == []  # no record and no staging left over
    _fake_tools(monkeypatch)
    assert _main(tmp_path, record) == 0
    assert (record / "benchmark.json").is_file()


def test_finished_record_is_not_overwritten(tmp_path, monkeypatch):
    _fake_tools(monkeypatch)
    record = tmp_path / "run"
    record.mkdir()
    with pytest.raises(SystemExit):
        _main(tmp_path, record)
    assert list(record.iterdir()) == []


def test_spaced_scratch_path_is_refused_before_anything_is_written(tmp_path, capsys):
    with pytest.raises(SystemExit):
        run_benchmark.main(["--scratch", str(tmp_path / "scratch space"), "--record", str(tmp_path / "r/run")])
    assert "whitespace" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("inside", ["", "work", "deeper/work"])
def test_scratch_at_or_below_the_record_is_refused_and_the_path_stays_usable(tmp_path, monkeypatch, capsys, inside):
    _fake_tools(monkeypatch)
    record = tmp_path / "run"
    with pytest.raises(SystemExit):
        run_benchmark.main(["--scratch", str(record / inside), "--record", str(record)])
    assert "inside it" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []
    assert _main(tmp_path, record) == 0  # the same --record, with a separate scratch
    assert (record / "benchmark.json").is_file()


def test_synthesis_does_not_hand_abc_the_callers_tmpdir(tmp_path, monkeypatch):
    monkeypatch.setenv("TMPDIR", str(tmp_path / "tmp space"))
    calls = []

    def fake_subprocess_run(argv, **kwargs):
        calls.append((argv[0], kwargs["cwd"], kwargs["env"]))
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(run_benchmark.subprocess, "run", fake_subprocess_run)
    run_benchmark.synthesize({}, tmp_path)
    [(tool, cwd, env)] = calls
    assert (tool, cwd, env["TMPDIR"]) == ("yosys", tmp_path, ".")
    assert env["PATH"] == os.environ["PATH"]  # the rest of the environment is passed on


# --- configured comparisons (issue #518): parsers, selection and failures, no EDA tools ----

import shutil  # noqa: E402

def _cell(name, pins, *, area=None, groups=""):
    """One Liberty cell in the PDKs' layout: `pins` are (name, direction, function or None)."""
    body = f"    area : {area};\n" if area is not None else ""
    ports = ""
    for pin, direction, function in pins:
        ports += f'    pin ({pin}) {{\n      direction : "{direction}";\n'
        ports += f'      function : "{function}";\n' if function else ""
        ports += "    }\n"
    return f"  cell ({name}) {{\n{body}{groups}{ports}  }}\n"


def _macro(name, size="SIZE 2.0 BY 3.0 ;"):
    return f"MACRO {name}\n  CLASS CORE ;\n  {size}\nEND {name}\n"


#: A Liberty with one cell per selection outcome. `area` is "none", a number, or a conflicting number.
FIXTURE_CELLS = (
    ("nand2", [("A", "input", None), ("B", "input", None), ("Y", "output", "(A*B)'")], {}),
    ("inv", [("A", "input", None), ("Y", "output", "!A")], {}),
    ("dff", [("CLK", "input", None), ("D", "input", None), ("Q", "output", "IQ")], {"groups": '    ff (IQ, IQN) {\n      clocked_on : "CLK";\n      next_state : "D";\n    }\n'}),
    ("lat", [("D", "input", None), ("GATE", "input", None), ("Q", "output", "IQ")], {"groups": '    latch (IQ, IQN) {\n      enable : "GATE";\n    }\n'}),
    ("clkbuf", [("CLK", "input", None), ("GATE", "input", None), ("GCLK", "output", None)],
     {"groups": '    statetable ("CLK GATE", "int_GATE") {\n      table : "L H : L : L", "H L : L : L";\n    }\n'}),
    ("decap", [], {}),
    ("ao22", [("A1", "input", None), ("A2", "input", None), ("B1", "input", None), ("B2", "input", None),
              ("X", "output", "((A1 A2)+(B1 B2))"), ("XN", "output", "((A1 A2)+(B1 B2))'")], {}),
    ("nofunc", [("A", "input", None), ("Y", "output", None)], {}),
    ("tiehi", [("L_HI", "output", "1")], {}),
    ("tribuf", [("A", "input", None), ("TE_B", "input", None), ("Z", "output", "A")], {}),
    ("hold", [("H", "inout", None)], {}),
    ("mux4", [("A0", "input", None), ("A1", "input", None), ("S0", "input", None), ("S1", "input", None),
              ("X", "output", "(A0*(!S0*!S1))+(A1*(S0*S1))")], {}),
    ("nor2", [("A", "input", None), ("B", "input", None), ("Y", "output", "(A+B)'")], {}),
    ("buf1", [("A", "input", None), ("Y", "output", "A")], {}),
    ("nosize", [("A", "input", None), ("Y", "output", "!A")], {}),
)
#: LEF macros: every cell but `mux4`; `nosize` has no SIZE.
FIXTURE_LEF = "VERSION 5.7 ;\n# MACRO commented_out SIZE 9 BY 9 ;\n" + "".join(
    _macro(name, "" if name == "nosize" else "SIZE 2.0 BY 3.0 ;")
    for name in ("nand2", "inv", "dff", "lat", "clkbuf", "decap", "ao22", "nofunc", "tiehi", "tribuf", "hold",
                 "nor2", "buf1", "nosize")) + _macro("nand2_wide", "SIZE 4.0 BY 3.0 ;")


def _liberty(path, area="none"):
    text = "library (fixture) {\n  time_unit : \"1ns\";\n"
    for name, pins, options in FIXTURE_CELLS:
        text += _cell(name, pins, area=None if area == "none" else area, groups=options.get("groups", ""))
    path.write_text(text + "}\n")
    return path


def _lef(path, text=FIXTURE_LEF):
    path.write_text(text)
    return path


def test_liberty_without_area_parses_and_lef_area_ignores_liberty_area(tmp_path):
    """The port's Liberty has no `area`; in LEF area mode nothing reads it, whatever it says."""
    missing = run_benchmark.liberty_cells(_liberty(tmp_path / "none.lib"))
    assert {n: c["area_um2"] for n, c in missing.items()} == {name: None for name, _, _ in FIXTURE_CELLS}
    conflicting = run_benchmark.liberty_cells(_liberty(tmp_path / "other.lib", area=777))
    macros = run_benchmark.lef_macros([_lef(tmp_path / "cells.lef")])
    figures = []
    for cells in (missing, conflicting):
        eligible, excluded = run_benchmark.select_cells(cells, macros)
        areas = run_benchmark.cell_areas(eligible, cells, macros, "lef")
        figures.append((eligible, excluded, areas, run_benchmark.genlib({n: cells[n] for n in eligible}, areas)))
    assert figures[0] == figures[1]
    eligible, excluded, areas, genlib = figures[0]
    assert eligible == ["buf1", "inv", "nand2", "nor2"]
    assert areas == {"buf1": 6.0, "inv": 6.0, "nand2": 6.0, "nor2": 6.0}
    assert "GATE nand2 6.0 Y=(A*B)'; PIN * UNKNOWN 1 999 1 0 1 0" in genlib and "777" not in genlib
    assert excluded["mux4"] == "no_lef_macro" and excluded["nosize"] == "macro_without_size"
    # A cell the selection let through without usable dimensions fails, never prices at zero.
    with pytest.raises(SystemExit, match="no usable LEF macro dimensions"):
        run_benchmark.cell_areas(["nosize"], missing, macros, "lef")
    # Liberty area mode reads the Liberty instead and refuses a cell without one.
    eligible_liberty, excluded_liberty = run_benchmark.select_cells(conflicting, None)
    assert "mux4" in eligible_liberty and "nosize" in eligible_liberty
    assert set(excluded_liberty) == set(excluded) - {"mux4", "nosize"}
    _, excluded_missing = run_benchmark.select_cells(missing, None)
    assert excluded_missing["nand2"] == "no_liberty_area"


def test_selection_names_the_reason_of_every_excluded_cell(tmp_path):
    cells = run_benchmark.liberty_cells(_liberty(tmp_path / "l.lib"))
    macros = run_benchmark.lef_macros([_lef(tmp_path / "c.lef")])
    exclude_file = tmp_path / "synth_exclude.cells"
    exclude_file.write_text("# a comment\nbuf1\n\nlat  # trailing comment\n")
    eligible, excluded = run_benchmark.select_cells(
        cells, macros, [r"^nof"], run_benchmark.read_synth_exclude(exclude_file), allowlist=None)
    assert eligible == ["inv", "nand2", "nor2"]
    assert excluded == {
        "dff": "ff", "lat": "synth_exclude", "clkbuf": "statetable", "hold": "inout_pin",
        "decap": "not_single_output", "ao22": "not_single_output", "nofunc": "name_pattern",
        "tiehi": "not_boolean_function", "tribuf": "function_not_of_all_inputs", "mux4": "no_lef_macro",
        "buf1": "synth_exclude", "nosize": "macro_without_size",
    }
    # An allowlist only restricts; a cell it names outside the Liberty is a configuration error.
    eligible, excluded = run_benchmark.select_cells(cells, macros, allowlist=["inv", "nand2", "dff"])
    assert eligible == ["inv", "nand2"] and excluded["nor2"] == "not_in_allowlist" and excluded["dff"] == "ff"
    with pytest.raises(SystemExit, match="outside the Liberty"):
        run_benchmark.select_cells(cells, macros, allowlist=["inv", "nope"])


def test_lef_parser_reads_sizes_and_rejects_a_conflicting_duplicate(tmp_path):
    lef = _lef(tmp_path / "a.lef")
    macros = run_benchmark.lef_macros([lef])
    assert macros["nand2"] == (2.0, 3.0) and macros["nand2_wide"] == (4.0, 3.0) and macros["nosize"] is None
    assert "commented_out" not in macros
    second = _lef(tmp_path / "b.lef", _macro("inv", "SIZE 3.0 BY 3.0 ;"))
    with pytest.raises(SystemExit, match="defined twice with different sizes"):
        run_benchmark.lef_macros([lef, second])


def test_genlib_refuses_a_cell_without_area_in_liberty_mode(tmp_path):
    cells = run_benchmark.liberty_cells(_liberty(tmp_path / "l.lib"))
    with pytest.raises(SystemExit, match="gives no area"):
        run_benchmark.genlib({"nand2": cells["nand2"]})
    with pytest.raises(SystemExit, match="only single-output cells"):
        run_benchmark.genlib({"ao22": cells["ao22"]}, {"ao22": 6.0})


def test_function_identifiers_accepts_only_boolean_expressions():
    ids = run_benchmark.function_identifiers
    assert ids("(A1 A2 + B1)'") == {"A1", "A2", "B1"}
    assert ids("!A ^ B") == {"A", "B"}
    assert ids("A '1'") is None and ids("A + Z") == {"A", "Z"} and ids("A ? B") is None
    assert ids("(A'B')'") == {"A", "B"}
    assert run_benchmark.verilog_function("(A*B)'") == "~(A&B)"
    assert run_benchmark.verilog_function("(A'+B')") == "(~A|~B)"


def test_report_json_and_worst_path_exclude_io_offsets():
    report = {"checks": [{"path_type": "max", "startpoint": "a[0]", "endpoint": "y", "slack": 4.857e-09,
                          "source_path": [{"instance": "", "pin": "a[0]", "arrival": 2e-09},
                                          {"instance": "g", "pin": "g/A", "arrival": 2e-09},
                                          {"instance": "g", "pin": "g/Y", "arrival": 2.5e-09},
                                          {"instance": "", "pin": "y", "arrival": 3.143e-09}]}]}
    transcript = "OpenROAD 26Q3\n[INFO ODB-0227] LEF file: x.lef\n" + json.dumps(report) + "\n[WARN ORD-0]\n"
    assert run_benchmark.report_json(transcript) == report
    path = run_benchmark.worst_path(report, run_benchmark.TIMING_CONSTRAINTS)
    assert path == {"startpoint": "a[0]", "endpoint": "y", "slack_ns": 4.857, "arrival_ns": 3.143,
                    "data_path_delay_ns": 1.143, "cells_on_path": 1}
    with pytest.raises(SystemExit, match="no report_checks JSON"):
        run_benchmark.report_json("OpenROAD\n[ERROR STA-0123] no paths\n")
    with pytest.raises(SystemExit, match="no timed path"):
        run_benchmark.report_json('{"checks": []}')
    with pytest.raises(SystemExit, match="disagrees with slack-derived"):
        run_benchmark.worst_path({**report, "checks": [{**report["checks"][0], "slack": 1e-09}]},
                                 run_benchmark.TIMING_CONSTRAINTS)


def test_text_census_rejects_unmapped_logic_and_unresolved_cells(tmp_path):
    netlist = tmp_path / "top.v"
    netlist.write_text("module top(a, b, y);\n  nand2 g1 (.A(a), .B(b), .Y(n1));\n  inv g2 (.A(n1), .Y(y));\nendmodule\n")
    assert run_benchmark.netlist_census(netlist, {"nand2", "inv"}, "the selected set") == {"inv": 1, "nand2": 1}
    with pytest.raises(SystemExit, match="outside the selected set"):
        run_benchmark.netlist_census(netlist, {"inv"}, "the selected set")
    netlist.write_text("module top(a, b, y);\n  assign y = ~(a & b);\nendmodule\n")
    with pytest.raises(SystemExit, match="unmapped logic"):
        run_benchmark.netlist_census(netlist, {"nand2", "inv"}, "the selected set")
    netlist.write_text("module top(a, y);\n  always @* y = a;\nendmodule\n")
    with pytest.raises(SystemExit, match="unmapped logic"):
        run_benchmark.netlist_census(netlist, {"inv"}, "the selected set")


def test_installed_version_reads_the_store_stamp_then_the_fetched_release(tmp_path):
    (tmp_path / "a").mkdir()
    assert run_benchmark.installed_version(tmp_path / "a") is None
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / ".fetched-version").write_text("0.3.0\n")
    assert run_benchmark.installed_version(tmp_path / "b") == "0.3.0"
    (tmp_path / "c").mkdir()
    (tmp_path / "c" / ".pdk-store.json").write_text(json.dumps({"version": "f7bca326", "via": "artifact-broker"}))
    assert run_benchmark.installed_version(tmp_path / "c") == "f7bca326"


@pytest.fixture
def comparison(tmp_path, monkeypatch):
    """A repository-shaped fixture: a local library, a PDK install under $PDK_ROOT and a config."""
    repo = tmp_path / "repo"
    (repo / "rtl").mkdir(parents=True)
    (repo / "views").mkdir()
    (repo / "flow/benchmark/configs").mkdir(parents=True)
    (repo / "rtl/top.v").write_text("module top(input a, input b, input c, output y);\n  assign y = ~(a & b) ^ c;\nendmodule\n")
    _liberty(repo / "views/own.lib", area=777)  # conflicts with the LEF: must not matter
    _lef(repo / "views/own.lef")
    variant = tmp_path / "pdk/fx-fixture"
    for rel in ("libs.ref/fx_stdcell/lib", "libs.ref/fx_stdcell/lef", "libs.tech/librelane/fx_stdcell"):
        (variant / rel).mkdir(parents=True)
    (variant / ".pdk-store.json").write_text(json.dumps({"version": "f7bca32694fe3d58", "via": "artifact-broker"}))
    _liberty(variant / "libs.ref/fx_stdcell/lib/fx_typ.lib")  # no area at all, like the port's
    (variant / "libs.ref/fx_stdcell/lef/fx_stdcell.lef").write_text(FIXTURE_LEF)
    (variant / "libs.ref/fx_stdcell/lef/fx_tech.lef").write_text("VERSION 5.7 ;\nSITE CoreSite\n  CLASS CORE ;\nEND CoreSite\n")
    (variant / "libs.tech/librelane/fx_stdcell/synth_exclude.cells").write_text("buf1\n")
    monkeypatch.setenv("PDK_ROOT", str(tmp_path / "pdk"))
    monkeypatch.setattr(run_benchmark, "ROOT", repo)
    monkeypatch.setattr(run_benchmark, "tool_version", lambda argv, pattern: "0")
    config = {
        "pdk": {"variant": "fx-fixture", "commit": "f7bca32694fe3d58",
                "baseline_liberty": "libs.ref/fx_stdcell/lib/fx_typ.lib",
                "cell_lef": "libs.ref/fx_stdcell/lef/fx_stdcell.lef",
                "tech_lef": "libs.ref/fx_stdcell/lef/fx_tech.lef",
                "synth_exclude": "libs.tech/librelane/fx_stdcell/synth_exclude.cells"},
        "designs": ["rtl/top.v"],
        "legs": {"own": {"liberty": "views/own.lib", "lef": ["views/own.lef"]},
                 "pdk": {"library": "pdk"},
                 "pdk_restricted": {"library": "pdk", "allowlist": ["inv", "nand2"]},
                 "pdk_control": {"library": "pdk"}},
        "comparisons": [["own", "pdk"], ["own", "pdk_restricted"]],
        "control": ["pdk", "pdk_control"],
    }
    config_path = repo / "flow/benchmark/configs/compare.json"
    config_path.write_text(json.dumps(config, indent=1) + "\n")
    tools = _fake_eda(monkeypatch)
    return repo, config_path, config, tools


NETLIST = ("module top(a, b, c, y);\n  input a;\n  input b;\n  input c;\n  output y;\n"
           "  wire _00_;\n  wire _01_;\n  nand2 _02_ (.A(a), .B(b), .Y(_00_));\n  inv _03_ (.A(_00_), .Y(_01_));\n"
           "  nand2 _04_ (.A(_01_), .B(c), .Y(y));\nendmodule\n")


def _fake_eda(monkeypatch):
    """Stand-ins for yosys and openroad: a fixed mapped netlist, a passing proof and a timing
    report whose delay follows the Liberty, so equal legs time equal and others differ."""
    state = {"calls": [], "perturb": None, "klt_version": "store:f7bca32694fe3d58"}

    def run(argv, cwd, log=None, env=None):
        cwd = Path(cwd)
        state["calls"].append(argv[0])
        if argv[0] == "yosys" and "synthesize.ys" in argv:
            (cwd / "top.v").write_text(NETLIST)
            (cwd / "yosys.log").write_text("")
        elif argv[0] == "yosys" and argv[-1].endswith("stat -json"):
            (cwd / "stat.json").write_text(json.dumps({"modules": {"\\top": {"num_cells_by_type": {"\\nand2": 2, "\\inv": 1}}}}))
        elif argv[0] == "yosys":
            (cwd / "equiv.log").write_text("SAT proof finished - no model found: SUCCESS!\n")
        elif argv[0] == "openroad":
            liberty = next(p for p in cwd.iterdir() if p.suffix == ".lib")
            digest = int(run_benchmark.sha256(liberty)[:6], 16)
            delay = 0.4 + digest % 300 / 1000
            if state["perturb"] == len(state["calls"]):
                delay += 0.001
            report = {"checks": [{"path_type": "max", "startpoint": "a", "endpoint": "y", "slack": (6.0 - delay) * 1e-09,
                                  "source_path": [{"instance": "", "pin": "a", "arrival": 2e-09},
                                                  {"instance": "_02_", "pin": "_02_/A", "arrival": 2e-09},
                                                  {"instance": "_02_", "pin": "_02_/Y", "arrival": 2.4e-09},
                                                  {"instance": "", "pin": "y", "arrival": (2.0 + delay) * 1e-09}]}]}
            (cwd / "openroad.log").write_text("OpenROAD\n" + json.dumps(report))
            return subprocess.CompletedProcess(argv, 0, json.dumps(report), "")
        elif argv[0] == "klt":
            found = {"root": os.environ["PDK_ROOT"], "variant": "fx-fixture", "install": {"version": state["klt_version"]}}
            return subprocess.CompletedProcess(argv, 0, json.dumps(found), "")
        else:
            raise AssertionError(f"unexpected tool {argv}")
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(run_benchmark, "run", run)
    return state


def _run(repo, config_path, record, tmp_path):
    return run_benchmark.main(["--config", str(config_path), "--record", str(record), "--scratch", str(tmp_path / "scratch")])


def test_comparison_runs_every_design_through_every_leg_and_checks_read_only(comparison, tmp_path, capsys):
    repo, config_path, config, tools = comparison
    record = tmp_path / "records" / "run"
    assert _run(repo, config_path, record, tmp_path) == 0
    summary = json.loads((record / "benchmark.json").read_text())
    assert summary["kind"] == "comparison" and summary["status"] == "pass"
    assert summary["pdk"]["version"] == "f7bca32694fe3d58" and summary["pdk"]["commit"] == "f7bca32694fe3d58"
    legs = summary["designs"]["top"]["legs"]
    assert set(legs) == set(config["legs"]) and tools["calls"][:4] == ["yosys", "yosys", "yosys", "openroad"]
    for name, leg in legs.items():
        assert (record / "top" / name / "top.v").is_file() and (record / "top" / name / "selection.json").is_file()
        assert leg["instance_counts_by_type"] == {"inv": 1, "nand2": 2} and leg["equivalence"] == "equivalent"
        # LEF macro width x height, never the Liberty's 777 or none.
        assert leg["cell_area_um2"] == {n: 6.0 for n in leg["eligible_cells"]}
        assert leg["area_um2"] == 18.0 and leg["area_by_type_um2"] == {"inv": 6.0, "nand2": 12.0}
        assert leg["worst_path"]["data_path_delay_ns"] == round(leg["worst_path"]["arrival_ns"] - 2.0, 6)
    assert legs["own"]["eligible_cells"] == ["buf1", "inv", "nand2", "nor2"] and "buf1" not in legs["own"]["excluded_cells"]
    assert legs["pdk"]["eligible_cells"] == ["inv", "nand2", "nor2"]
    assert legs["pdk_restricted"]["eligible_cells"] == ["inv", "nand2"]
    assert legs["pdk_restricted"]["excluded_cells"]["nor2"] == "not_in_allowlist"
    assert legs["pdk"]["excluded_cells"]["buf1"] == "synth_exclude" and legs["pdk"]["synth_exclude"]["in"] == "pdk"
    assert legs["own"]["synth_exclude"] is None and legs["own"]["liberty"]["in"] == "repo"
    assert legs["own"]["lef"] == [{"path": "views/own.lef", "sha256": run_benchmark.sha256(repo / "views/own.lef"), "in": "repo"}]
    design = summary["designs"]["top"]
    assert design["ratios"]["own/pdk"] == {"area": 1.0, "delay": round(legs["own"]["worst_path"]["data_path_delay_ns"] / legs["pdk"]["worst_path"]["data_path_delay_ns"], 4)}
    assert design["ratios"]["own/pdk_restricted"]["area"] == 1.0
    assert design["control"] == {"legs": ["pdk", "pdk_control"], "identical": True, "differences": [],
                                 "area_ratio": 1.0, "delay_ratio": 1.0, "netlists_identical": True}
    assert "Control: leg `pdk_control` repeats `pdk`" in (record / "RECORD.md").read_text()
    # --check: intact record passes, tool-free, and writes nothing.
    before = {p: (p.stat().st_mtime_ns, run_benchmark.sha256(p)) for p in record.rglob("*") if p.is_file()}
    tools["calls"].clear()
    capsys.readouterr()
    assert run_benchmark.main(["--record", str(record), "--check"]) == 0
    assert tools["calls"] == []
    after = {p: (p.stat().st_mtime_ns, run_benchmark.sha256(p)) for p in record.rglob("*") if p.is_file()}
    assert after == before
    assert json.loads(capsys.readouterr().out) == {"record": str(record), "status": "pass", "problems": 0}


@pytest.mark.parametrize("damage", ["input", "artifact", "figure", "pdk_stamp", "unlisted", "settings", "digest"])
def test_check_fails_on_a_changed_input_artifact_or_summary_figure(comparison, tmp_path, capsys, damage):
    repo, config_path, config, tools = comparison
    record = tmp_path / "records" / "run"
    assert _run(repo, config_path, record, tmp_path) == 0
    summary_path = record / "benchmark.json"
    if damage == "input":
        (repo / "rtl/top.v").write_text("module top(input a, input b, input c, output y);\n  assign y = a;\nendmodule\n")
        expected = "RTL rtl/top.v changed since the run"
    elif damage == "artifact":
        (record / "top/own/top.v").write_text(NETLIST.replace("inv _03_", "inv _05_"))
        expected = "top/own: artifact top.v changed since the run"
    elif damage == "figure":
        summary = json.loads(summary_path.read_text())
        summary["designs"]["top"]["legs"]["own"]["area_um2"] = 17.0
        summary_path.write_text(json.dumps(summary))
        expected = "top/own: the area figures differ from counts x cell area"
    elif damage == "pdk_stamp":
        (tmp_path / "pdk/fx-fixture/.pdk-store.json").write_text(json.dumps({"version": "0.0.0"}))
        expected = "installed 0.0.0 is not the required commit f7bca32694fe3d58"
    elif damage == "unlisted":
        (record / "top/pdk/extra.txt").write_text("not listed\n")
        expected = "files that benchmark.json does not list"
    elif damage == "settings":
        summary = json.loads(summary_path.read_text())
        summary["settings"]["comparisons"] = [["own", "pdk"]]
        summary_path.write_text(json.dumps(summary))
        expected = "recorded settings differ from the configuration that ran"
    else:
        summary = json.loads(summary_path.read_text())
        summary["designs"]["top"]["legs"]["own"]["netlist_sha256"] = "0" * 64
        summary_path.write_text(json.dumps(summary))
        expected = "netlist digest in the summary differs from the netlist"
    assert run_benchmark.main(["--record", str(record), "--check"]) == 1
    assert expected in capsys.readouterr().err


def test_check_rejects_an_edited_delay_and_ratio_together(comparison, tmp_path, capsys):
    """A figure edited consistently with another is still not what the evidence says."""
    repo, config_path, config, tools = comparison
    record = tmp_path / "records" / "run"
    assert _run(repo, config_path, record, tmp_path) == 0
    summary_path = record / "benchmark.json"
    summary = json.loads(summary_path.read_text())
    own = summary["designs"]["top"]["legs"]["own"]
    own["worst_path"]["data_path_delay_ns"] = round(own["worst_path"]["data_path_delay_ns"] + 0.01, 6)
    summary["designs"]["top"]["ratios"]["own/pdk"]["delay"] = 1.5
    summary_path.write_text(json.dumps(summary))
    assert run_benchmark.main(["--record", str(record), "--check"]) == 1
    err = capsys.readouterr().err
    assert "worst path differs from the saved timing report" in err and "ratios differ from the legs' figures" in err


def test_config_without_control_publishes_and_exits_zero(comparison, tmp_path, capsys):
    repo, config_path, config, _ = comparison
    del config["control"]
    config_path.write_text(json.dumps(config, indent=1) + "\n")
    record = tmp_path / "records" / "no-control"
    assert _run(repo, config_path, record, tmp_path) == 0
    assert json.loads(capsys.readouterr().out)["control"] == {"top": None}
    assert json.loads((record / "benchmark.json").read_text())["designs"]["top"]["control"] is None
    assert "Control: leg" not in (record / "RECORD.md").read_text()
    assert run_benchmark.main(["--record", str(record), "--check"]) == 0


def test_control_mismatch_fails_the_run_and_publishes_nothing(comparison, tmp_path):
    repo, config_path, config, tools = comparison
    tools["perturb"] = 16  # the sixteenth call: openroad on the fourth (control) leg of the only design
    record = tmp_path / "records" / "run"
    with pytest.raises(SystemExit, match="control leg pdk_control does not reproduce pdk: data_path_delay_ns differ"):
        _run(repo, config_path, record, tmp_path)
    assert list(record.parent.iterdir()) == []  # no record and no staging left over
    assert _run(repo, config_path, record, tmp_path) == 0  # the same --record is usable


@pytest.mark.parametrize("pin, damage, message", [
    ("f7bca32694fe3d58", "mismatch", "installed 0000000 is not the required commit f7bca32694fe3d58"),
    ("f7bca32694fe3d58", "unverifiable", "installed commit cannot be verified"),
    ("f7bca32694fe3d58", "none", "is not the required commit"),
    ("f7bca32694fe3d58", "none", "is not the required commit"),
    (None, "unverifiable", None),
])
def test_commit_pin_is_checked_before_any_tool_runs(comparison, tmp_path, pin, damage, message):
    repo, config_path, config, tools = comparison
    variant = tmp_path / "pdk/fx-fixture"
    if damage == "mismatch":
        (variant / ".pdk-store.json").write_text(json.dumps({"version": "0000000"}))
    elif damage == "unverifiable":
        (variant / ".pdk-store.json").unlink()  # and the fake klt reports no version either
        tools["klt_version"] = None
    else:
        (variant / ".pdk-store.json").unlink()  # klt's resolver still stamps the install
    config["pdk"]["commit"] = pin
    config_path.write_text(json.dumps(config))
    record = tmp_path / "records" / "run"
    if pin is None or damage == "none":
        assert _run(repo, config_path, record, tmp_path) == 0  # unstamped installs run without a pin, or on klt's stamp
        version = json.loads((record / "benchmark.json").read_text())["pdk"]["version"]
        assert version == (None if pin is None else "f7bca32694fe3d58")
        return
    with pytest.raises(SystemExit, match=message):
        _run(repo, config_path, record, tmp_path)
    assert [c for c in tools["calls"] if c != "klt"] == [] and not record.exists()


def test_missing_pdk_file_or_leg_input_is_reported_before_any_tool_runs(comparison, tmp_path):
    repo, config_path, config, tools = comparison
    (tmp_path / "pdk/fx-fixture/libs.tech/librelane/fx_stdcell/synth_exclude.cells").unlink()
    with pytest.raises(SystemExit, match="synth_exclude .* is not a file under the variant"):
        _run(repo, config_path, tmp_path / "r1", tmp_path)
    (tmp_path / "pdk/fx-fixture/libs.tech/librelane/fx_stdcell/synth_exclude.cells").write_text("buf1\n")
    (repo / "views/own.lef").unlink()
    with pytest.raises(SystemExit, match="leg own: .* is not a file"):
        _run(repo, config_path, tmp_path / "r2", tmp_path)
    assert tools["calls"] == []


@pytest.mark.parametrize("edit, message", [
    (lambda c: c["legs"]["own"].update({"liberty": "views/own.lib", "library": "pdk"}), "exactly one of library"),
    (lambda c: c["legs"]["pdk"].pop("library"), "exactly one of library"),
    (lambda c: c["legs"].update({"own": {"liberty": "views/own.lib"}}), "needs its lef"),
    (lambda c: c.update({"comparisons": [["own", "nope"]]}), "must name two distinct legs"),
    (lambda c: c.update({"control": ["own"]}), "control must name two legs"),
    (lambda c: c.update({"area_mode": "macro"}), "area_mode must be one of"),
    (lambda c: c.update({"constraints": {"clock_port": "clk"}}), "constraints may only set"),
    (lambda c: c["legs"]["pdk_restricted"].update({"allowlist": ["inv", "ghost"]}), "outside its Liberty"),
    (lambda c: c.update({"designs": ["rtl/other.v"]}), "is not a file"),
    (lambda c: c["pdk"].update({"variant": None}), "pdk must name variant"),
    (lambda c: c.pop("comparisons"), "at least one"),
])
def test_config_validation_rejects_malformed_configurations(comparison, tmp_path, edit, message):
    repo, config_path, config, tools = comparison
    edit(config)
    config_path.write_text(json.dumps(config))
    with pytest.raises(SystemExit, match=message):
        _run(repo, config_path, tmp_path / "records" / "run", tmp_path)
    assert tools["calls"] == []


def test_leg_with_no_eligible_cell_fails_before_mapping(comparison, tmp_path):
    repo, config_path, config, tools = comparison
    config["legs"]["pdk_restricted"]["allowlist"] = ["mux4"]  # no LEF macro in the PDK's cell LEF
    config_path.write_text(json.dumps(config))
    with pytest.raises(SystemExit, match="no eligible cell is left to map with"):
        _run(repo, config_path, tmp_path / "records" / "run", tmp_path)
    assert not (tmp_path / "records" / "run").exists()


def test_netlist_outside_the_selected_set_or_left_unmapped_fails_the_leg(comparison, tmp_path, monkeypatch):
    repo, config_path, config, tools = comparison
    real_run = run_benchmark.run
    for netlist, message in [(NETLIST.replace("nand2 _02_", "mux4 _02_"), "outside the selected set: mux4"),
                             (NETLIST.replace("inv _03_ (.A(_00_), .Y(_01_));", "assign _01_ = ~_00_;"), "unmapped logic")]:
        monkeypatch.setattr(run_benchmark, "run", real_run)

        def run(argv, cwd, log=None, env=None):
            result = real_run(argv, cwd, log, env)
            if "synthesize.ys" in argv:
                (Path(cwd) / "top.v").write_text(netlist)
            return result

        monkeypatch.setattr(run_benchmark, "run", run)
        with pytest.raises(SystemExit, match=message):
            _run(repo, config_path, tmp_path / "records" / "run", tmp_path)
        assert not (tmp_path / "records" / "run").exists()


def test_check_refuses_a_legacy_record(tmp_path):
    (tmp_path / "r").mkdir()
    (tmp_path / "r/benchmark.json").write_text(json.dumps({"kind": "generic", "schema_version": 1}))
    with pytest.raises(SystemExit, match="not a comparison record"):
        run_benchmark.main(["--record", str(tmp_path / "r"), "--check"])
    with pytest.raises(SystemExit):
        run_benchmark.main(["--record", str(tmp_path / "r"), "--check", "--config", "c.json"])


@pytest.mark.skipif(not shutil.which("yosys"), reason="yosys not installed")
def test_miter_rejects_a_corrupted_output(tmp_path):
    """A netlist whose output differs from the RTL is caught by the SAT proof."""
    rtl = tmp_path / "design.v"  # module `top`: the top is the design's, the file name is the leg's
    rtl.write_text("module top(input a, input b, output y);\n  assign y = a & b;\nendmodule\n")
    cells = run_benchmark.liberty_cells(_liberty(tmp_path / "l.lib"))
    netlist = tmp_path / "top.v"
    netlist.write_text("module top(a, b, y);\n  input a, b;\n  output y;\n  nand2 g1 (.A(a), .B(b), .Y(y));\nendmodule\n")  # y = ~(a & b)
    with pytest.raises(SystemExit, match="did not succeed"):
        run_benchmark.prove_equivalent(netlist, {"nand2": cells["nand2"]}, tmp_path, "top", rtl)
    netlist.write_text("module top(a, b, y);\n  input a, b;\n  output y;\n  wire n;\n  nand2 g1 (.A(a), .B(b), .Y(n));\n  inv g2 (.A(n), .Y(y));\nendmodule\n")
    assert run_benchmark.prove_equivalent(netlist, {"nand2": cells["nand2"], "inv": cells["inv"]}, tmp_path, "top", rtl) == "equivalent"


@pytest.mark.skipif(not shutil.which("yosys"), reason="yosys not installed")
def test_yosys_readback_counts_the_selected_cells(tmp_path):
    netlist = tmp_path / "top.v"
    netlist.write_text("module top(a, b, y);\n  input a, b;\n  output y;\n  wire n;\n  nand2 g1 (.A(a), .B(b), .Y(n));\n  inv g2 (.A(n), .Y(y));\nendmodule\n")
    cells = run_benchmark.liberty_cells(_liberty(tmp_path / "l.lib"))
    assert run_benchmark.netlist_cells(netlist, {"nand2": cells["nand2"], "inv": cells["inv"]}, tmp_path, "top",
                                       "the selected set") == {"inv": 1, "nand2": 1}
