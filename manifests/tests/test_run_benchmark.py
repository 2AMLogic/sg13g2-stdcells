"""The add8 benchmark runner publishes a record only when both legs succeed. No EDA tools."""

import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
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


def _rounded_report(input_arrival, output_arrival, slack):
    return {"checks": [{"path_type": "max", "startpoint": "a", "endpoint": "y", "slack": slack,
                        "source_path": [{"instance": "", "pin": "a", "arrival": input_arrival},
                                        {"instance": "", "pin": "y", "arrival": output_arrival}]}]}


def test_worst_path_allows_the_rounding_of_arrivals_and_slack():
    """Issue #526: each JSON time has four significant digits, rounded independently."""
    constraints = {"clock_period_ns": 10.0, "input_delay_ns": 2.0, "output_delay_ns": 2.0}
    path = run_benchmark.worst_path(_rounded_report(2.000e-09, 8.446e-09, -4.465e-10), constraints)
    assert path["data_path_delay_ns"] == 6.446 and path["slack_ns"] == -0.4465
    with pytest.raises(SystemExit, match="disagrees with slack-derived"):
        run_benchmark.worst_path(_rounded_report(2.000e-09, 8.446e-09, -4.485e-10), constraints)
    # The allowance shrinks with the magnitudes: here it is 0.000105 ns, the gap 0.00015 ns.
    small = {"clock_period_ns": 1.0, "input_delay_ns": 0.2, "output_delay_ns": 0.2}
    with pytest.raises(SystemExit, match="disagrees with slack-derived"):
        run_benchmark.worst_path(_rounded_report(2.000e-10, 8.446e-10, -4.475e-11), small)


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
#: The same cells with a second output `z`, the inverter's.
NETLIST_YZ = (NETLIST.replace("module top(a, b, c, y);", "module top(a, b, c, y, z);")
              .replace("  output y;\n", "  output y;\n  output z;\n").replace("  wire _01_;\n", "")
              .replace(".Y(_01_));", ".Y(z));").replace(".A(_01_), .B(c)", ".A(z), .B(c)"))


def _fake_vcd(netlist, cycles):
    """A VCD of every instance pin of a fake netlist: pin k changes `k % 3 + 1` times."""
    lines = ["$timescale 1ns $end", "$scope module tb $end", "$scope module dut $end"]
    changes, k = {}, 0
    for instance, ports in re.findall(r"^\s*(?!module\b)\w+\s+(\w+)\s*\((.*)\);", netlist, re.MULTILINE):
        lines.append(f"$scope module {instance} $end")
        for pin in re.findall(r"\.(\w+)\(", ports):
            lines.append(f"$var wire 1 n{k} {pin} $end")
            for t in range(min(k % 3 + 1, cycles - 1) + 1):
                changes.setdefault(t, []).append(f"{t % 2}n{k}")
            k += 1
        lines.append("$upscope $end")
    lines += ["$upscope $end", "$upscope $end"]
    for t in sorted(changes):
        lines += [f"#{t}", *changes[t]]
    return "\n".join(lines) + "\n"


def _fake_power(script, liberty_digest, perturbed):
    """A `report_activity_annotation` and `report_power -format json` transcript: switching and
    internal power follow the annotated activity, the Liberty and the clock period."""
    activity = [float(a) for a in re.findall(r"^set_power_activity .* -activity (\S+)", script, re.MULTILINE)]
    period = float(re.search(r"-period (\S+)", script)[1])
    switching = sum(activity) * (1 + liberty_digest % 7) * 1e-5 / period
    parts = {"internal": switching / 2 + (1e-9 if perturbed else 0), "switching": switching, "leakage": 1e-9}
    parts["total"] = sum(parts.values())
    return (f"input {len(activity)}\nunannotated 4\n{run_benchmark.POWER_MARKER}\n"
            + json.dumps({"Combinational": parts, "Total": parts}) + "\n")


def _fake_eda(monkeypatch, outputs=None):
    """Stand-ins for yosys, Icarus and openroad: a fixed mapped netlist, per-output proofs of each
    top's outputs (`outputs`, per top; `["y"]` by default) and a timing report whose delay
    follows the Liberty, so equal legs time equal and others differ. `state["corrupt"]` =
    (top, output) leaves that output unproven in every proof log of that design;
    `state["perturb_power"]` = n changes the power openroad reports at the nth tool call."""
    state = {"calls": [], "commands": [], "perturb": None, "klt_version": "store:f7bca32694fe3d58",
             "outputs": {"top": ["y"], **(outputs or {})}, "corrupt": None, "perturb_power": None}

    def top_of(text, command):
        return re.search(rf"{command} (\w+)", text)[1]

    def run(argv, cwd, log=None, env=None):
        cwd = Path(cwd)
        state["calls"].append(argv[0])
        state["commands"].append(" ".join(argv))
        if argv[0] == "yosys" and "synthesize.ys" in argv:
            top = top_of((cwd / "synthesize.ys").read_text(), "hierarchy -check -top")
            netlist = NETLIST_YZ if "z" in state["outputs"][top] else NETLIST
            (cwd / f"{top}.v").write_text(netlist.replace("module top(", f"module {top}("))
            (cwd / "yosys.log").write_text("")
        elif argv[0] == "yosys" and argv[-1].endswith("stat -json"):
            top = top_of(argv[-1], "hierarchy -top")
            (cwd / "stat.json").write_text(json.dumps({"modules": {f"\\{top}": {"num_cells_by_type": {"\\nand2": 2, "\\inv": 1}}}}))
        elif argv[0] == "yosys" and "write_json" in argv[-1]:
            # The RTL's ports, as the runner asks for them before writing the proof script.
            top = top_of(argv[-1], "hierarchy -check -top")
            ports = {p: {"direction": "input", "bits": [2 + i]} for i, p in enumerate(("a", "b", "c"))}
            ports.update({p: {"direction": "output", "bits": [9 + i]} for i, p in enumerate(state["outputs"][top])})
            (cwd / re.search(r"write_json (\S+)", argv[-1])[1]).write_text(json.dumps({"modules": {top: {"ports": ports}}}))
        elif argv[0] == "yosys":
            # One proof per `sat -prove` the script holds, in a segment its marker names.
            script = (cwd / "equiv.ys").read_text()
            top = re.search(r"rename (\w+) gold", script)[1]
            proven = re.findall(r"^log === PROOF (\S+) ===$", script, re.MULTILINE)
            lines = [f"miter/gold_{o}" for o in proven] + [f"miter/gate_{o}" for o in proven] + ["miter/trigger"]
            for o in proven:
                verdict = "model found: FAIL!" if state["corrupt"] == (top, o) else "no model found: SUCCESS!"
                lines += [f"=== PROOF {o} ===", "Setting up SAT problem:", f"Import proof-constraint: \\gold_{o} = \\gate_{o}",
                          "Solving problem with 65 variables and 159 clauses..", f"SAT proof finished - {verdict}"]
            (cwd / "equiv.log").write_text("\n".join(lines) + "\n")
        elif argv[0] == "iverilog":
            pass
        elif argv[0] == "vvp":
            testbench = (cwd / "tb.v").read_text()
            top = re.search(r"^  (\w+) dut ", testbench, re.MULTILINE)[1]
            cycles = int(re.search(r"repeat \((\d+)\)", testbench)[1])
            (cwd / "tb.vcd").write_text(_fake_vcd((cwd / f"{top}.v").read_text(), cycles))
            (cwd / "vvp.log").write_text(f"VECTORS_APPLIED {cycles}\n")
        elif argv[0] == "openroad":
            liberty = next(p for p in cwd.iterdir() if p.suffix == ".lib")
            digest = int(run_benchmark.sha256(liberty)[:6], 16)
            delay = 0.4 + digest % 300 / 1000
            if state["perturb"] == len(state["calls"]):
                delay += 0.001
            period = float(re.search(r"-period (\S+)", (cwd / "sta.tcl").read_text())[1])
            report = {"checks": [{"path_type": "max", "startpoint": "a", "endpoint": "y", "slack": (period - 4.0 - delay) * 1e-09,
                                  "source_path": [{"instance": "", "pin": "a", "arrival": 2e-09},
                                                  {"instance": "_02_", "pin": "_02_/A", "arrival": 2e-09},
                                                  {"instance": "_02_", "pin": "_02_/Y", "arrival": 2.4e-09},
                                                  {"instance": "", "pin": "y", "arrival": (2.0 + delay) * 1e-09}]}]}
            transcript = "OpenROAD\n" + json.dumps(report) + "\n" + _fake_power(
                (cwd / "sta.tcl").read_text(), digest, state["perturb_power"] == len(state["calls"]))
            (cwd / "openroad.log").write_text(transcript)
            return subprocess.CompletedProcess(argv, 0, transcript, "")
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
    assert set(legs) == set(config["legs"]) and summary["schema_version"] == 4
    # The design's ports once, then per leg: synth, the census read-back, the RTL's ports, the
    # proof, the simulation and openroad.
    assert tools["calls"][:8] == ["yosys"] * 5 + ["iverilog", "vvp", "openroad"]
    for name, leg in legs.items():
        assert (record / "top" / name / "top.v").is_file() and (record / "top" / name / "selection.json").is_file()
        assert leg["instance_counts_by_type"] == {"inv": 1, "nand2": 2}
        assert leg["equivalence"] == {"verdict": "equivalent", "outputs": {"y": "proven"}}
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
    assert design["ratios"]["own/pdk"] == {"area": 1.0, "delay": round(legs["own"]["worst_path"]["data_path_delay_ns"] / legs["pdk"]["worst_path"]["data_path_delay_ns"], 4),
                                          "energy": round(legs["own"]["energy_pj"] / legs["pdk"]["energy_pj"], 4)}
    assert design["ratios"]["own/pdk_restricted"]["area"] == 1.0
    assert design["control"] == {"legs": ["pdk", "pdk_control"], "identical": True, "differences": [],
                                 "area_ratio": 1.0, "delay_ratio": 1.0, "energy_ratio": 1.0, "netlists_identical": True}
    assert "Control: leg `pdk_control` repeats `pdk`" in (record / "RECORD.md").read_text()
    # --check: intact record passes, tool-free, and writes nothing.
    before = {p: (p.stat().st_mtime_ns, run_benchmark.sha256(p)) for p in record.rglob("*") if p.is_file()}
    tools["calls"].clear()
    capsys.readouterr()
    assert run_benchmark.main(["--record", str(record), "--check"]) == 0
    assert tools["calls"] == []
    after = {p: (p.stat().st_mtime_ns, run_benchmark.sha256(p)) for p in record.rglob("*") if p.is_file()}
    assert after == before
    assert json.loads(capsys.readouterr().out) == {"record": str(record), "status": "pass", "problems": 0,
                                                   "scope": run_benchmark.SCOPES[False]}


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
    tools["perturb"] = 29  # the 29th call: openroad on the fourth (control) leg of the only design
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
    (lambda c: c.update({"designs": [{"rtl": "rtl/top.v"}]}), "names rtl, top and why"),
    (lambda c: c.update({"designs": [{"rtl": "rtl/top.v", "top": "top", "why": " "}]}), "names rtl, top and why"),
    (lambda c: c.update({"designs": [{"rtl": "rtl/top.v", "top": "top", "why": "x", "extra": 1}]}), "names rtl, top and why"),
    (lambda c: c.update({"designs": [{"rtl": "rtl/top.v", "top": "2bad", "why": "x"}]}), "is not a Verilog identifier"),
    (lambda c: c.update({"designs": [{"rtl": "rtl/top.v", "top": "other", "why": "x"}]}), "declares no module other \\(the configured top\\)"),
    (lambda c: c.update({"designs": [{"rtl": "rtl/top.v", "top": "top", "why": "two\nlines"}]}), "why must be one line"),
    (lambda c: c.update({"designs": ["rtl/top.v", {"rtl": "rtl/top.v", "top": "top", "why": "x"}]}), "two designs share the top name top"),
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


def test_config_problems_are_reported_under_the_configurations_name(comparison, tmp_path):
    """A design that fails its file check still has the configuration named above the problem."""
    repo, config_path, config, tools = comparison
    config["designs"] = ["rtl/top.v", {"rtl": "rtl/other.v", "top": "other", "why": "a file that is not there"}]
    config_path.write_text(json.dumps(config))
    with pytest.raises(SystemExit) as refused:
        _run(repo, config_path, tmp_path / "records" / "run", tmp_path)
    assert str(refused.value).startswith(f"{config_path}:\n  design rtl/other.v is not a file")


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


# --- design metadata, per-output proof evidence and the project root (issue #521) -----------

#: A two-output design, a vector and a scalar, whose top `calc` is not its file stem.
CALC = ("module calc(input [1:0] a, input [1:0] b, output [1:0] y, output z);\n"
        "  assign y = a ^ b;\n  assign z = |a;\nendmodule\n")
CALC_WHY = "a vector and a scalar output under a top that is not the file stem"


def _add_calc(repo, config):
    (repo / "rtl/arithmetic.v").write_text(CALC)
    config["designs"].append({"rtl": "rtl/arithmetic.v", "top": "calc", "why": CALC_WHY})


def _edit_summary(record, edit):
    """Edit a record's benchmark.json through `edit(summary)` and write it back."""
    path = record / "benchmark.json"
    summary = json.loads(path.read_text())
    edit(summary)
    path.write_text(json.dumps(summary))


def _rehash(record, summary, top, name, *artifacts):
    """Let benchmark.json vouch for edited artifacts, as a consistent edit would."""
    leg = summary["designs"][top]["legs"][name]
    for artifact in artifacts:
        leg["artifacts"][artifact] = run_benchmark.sha256(record / top / name / artifact)


def test_design_entry_names_its_top_and_rationale(comparison, tmp_path):
    """A `{rtl, top, why}` design runs under its top everywhere, beside the string design."""
    repo, config_path, config, tools = comparison
    tools["outputs"]["calc"] = ["y", "z"]
    _add_calc(repo, config)
    config_path.write_text(json.dumps(config))
    record = tmp_path / "records" / "run"
    assert _run(repo, config_path, record, tmp_path) == 0
    summary = json.loads((record / "benchmark.json").read_text())
    assert sorted(summary["designs"]) == ["calc", "top"] and summary["schema_version"] == 4
    calc = summary["designs"]["calc"]
    assert calc["why"] == CALC_WHY and calc["rtl"]["path"] == "rtl/arithmetic.v"
    assert summary["designs"]["top"]["why"] is None
    assert sorted(p.name for p in record.iterdir()) == ["RECORD.md", "benchmark.json", "calc", "config.json", "top"]
    proofs = "log === PROOF y ===\nsat -prove gold_y gate_y -show-ports miter\nlog === PROOF z ===\nsat -prove gold_z gate_z -show-ports miter\n"
    for name in config["legs"]:
        out = record / "calc" / name
        assert (out / "calc.v").is_file() and not (out / "arithmetic.v").exists()
        assert "hierarchy -check -top calc" in (out / "synthesize.ys").read_text()
        equiv = (out / "equiv.ys").read_text()
        assert ("hierarchy -top calc" in equiv and "rename calc gold" in equiv and "read_verilog calc_rtl.v" in equiv
                and proofs in equiv)
        assert "link_design calc" in (out / "sta.tcl").read_text()
        assert calc["legs"][name]["equivalence"] == {"verdict": "equivalent", "outputs": {"y": "proven", "z": "proven"}}
    assert any("read_verilog cells_blackbox.v calc.v; hierarchy -top calc;" in c for c in tools["commands"])
    md = (record / "RECORD.md").read_text()
    assert "## Design `calc`" in md and f"Rationale: {CALC_WHY}." in md
    assert "`calc` (`rtl/arithmetic.v`, top `calc`, not the file stem `arithmetic`): " in md
    assert "equivalence to the RTL, output by output: equivalent (y: proven; z: proven)" in md
    assert run_benchmark.main(["--record", str(record), "--check"]) == 0


@pytest.mark.parametrize("output", ["z", "y"])
def test_unproven_output_fails_the_run_and_names_the_output(comparison, tmp_path, output):
    """A corrupted output, scalar or vector, fails the run naming itself; nothing is published."""
    repo, config_path, config, tools = comparison
    tools["outputs"]["calc"] = ["y", "z"]
    tools["corrupt"] = ("calc", output)
    _add_calc(repo, config)
    config_path.write_text(json.dumps(config))
    record = tmp_path / "records" / "run"
    with pytest.raises(SystemExit, match=rf"calc\.v is not equivalent to the RTL: unproven output {output} "):
        _run(repo, config_path, record, tmp_path)
    assert list(record.parent.iterdir()) == []  # no record and no staging left over
    # One run reported every output: the other one was still proved.
    [log] = (tmp_path / "scratch").glob("run-*/calc/own/equiv.log")
    other = {"y": "z", "z": "y"}[output]
    assert run_benchmark.proof_verdicts(log.read_text()) == {output: "unproven", other: "proven"}
    tools["corrupt"] = None
    assert _run(repo, config_path, record, tmp_path) == 0  # the same --record is usable


def test_proof_log_parser_reads_each_outputs_verdict():
    log = ("miter/trigger\nmiter/gate_y\nmiter/gold_y\nmiter/gold_z\n=== PROOF y ===\nSetting up SAT problem:\n"
           "Import proof-constraint: \\gold_y = \\gate_y\nSAT proof finished - no model found: SUCCESS!\n"
           "=== PROOF z ===\nImport proof-constraint: \\gold_z = \\gate_z\nSAT proof finished - model found: FAIL!\n")
    assert run_benchmark.miter_outputs(log) == {"y", "z"}
    assert list(run_benchmark.proof_verdicts(log)) == ["y", "z"]  # script order
    assert run_benchmark.proof_verdicts(log) == {"y": "proven", "z": "unproven"}
    assert run_benchmark.proof_verdicts("no proof ran") == {} and run_benchmark.miter_outputs("") == set()
    with pytest.raises(ValueError, match="segment of y constrains another output"):
        run_benchmark.proof_verdicts(log.replace("\\gold_y = \\gate_y", "\\gold_y = \\gate_z"))
    with pytest.raises(ValueError, match="segment of z holds no SAT verdict"):
        run_benchmark.proof_verdicts(log.replace("SAT proof finished - model found: FAIL!\n", ""))


@pytest.mark.parametrize("damage, expected", [
    ("verdict", "top/own: the recorded equivalence differs from the proof log's per-output verdicts"),
    ("dropped", "top/own: the recorded equivalence differs from the proof log's per-output verdicts"),
    ("log", "top/own: the proof log leaves y unproven"),
    ("listing", "top/own: the miter's gold outputs y, z are not the proven outputs y"),
    ("constraint", "top/own: the evidence does not recompute (ValueError('the proof segment of y constrains another output'))"),
    ("segment", "top/own: the evidence does not recompute (ValueError('the proof segment of y holds no SAT verdict'))"),
    ("script", "top/own: equiv.ys is not the per-output miter of this netlist against the RTL for the outputs the log proves"),
])
def test_check_rejects_edited_per_output_evidence(comparison, tmp_path, capsys, damage, expected):
    """A record whose per-output verdicts are not what its proof log and script say fails --check."""
    repo, config_path, config, tools = comparison
    record = tmp_path / "records" / "run"
    assert _run(repo, config_path, record, tmp_path) == 0
    out = record / "top/own"
    log_path, script_path = out / "equiv.log", out / "equiv.ys"
    log = log_path.read_text()
    if damage == "verdict":
        _edit_summary(record, lambda s: s["designs"]["top"]["legs"]["own"]["equivalence"]["outputs"].update({"y": "unproven"}))
    elif damage == "dropped":
        _edit_summary(record, lambda s: s["designs"]["top"]["legs"]["own"]["equivalence"].update({"outputs": {}}))
    elif damage == "log":
        log_path.write_text(log.replace("no model found: SUCCESS!", "model found: FAIL!"))
    elif damage == "listing":
        log_path.write_text(log.replace("miter/gold_y\n", "miter/gold_y\nmiter/gold_z\n"))
    elif damage == "constraint":
        log_path.write_text(log.replace("\\gold_y = \\gate_y", "\\gold_y = \\gate_z"))
    elif damage == "segment":
        log_path.write_text(log.replace("SAT proof finished - no model found: SUCCESS!\n", ""))
    else:
        script_path.write_text(script_path.read_text().replace("select -list miter/o:*\n", ""))
    _edit_summary(record, lambda s: _rehash(record, s, "top", "own", "equiv.log", "equiv.ys"))
    capsys.readouterr()
    assert run_benchmark.main(["--record", str(record), "--check"]) == 1
    assert expected in capsys.readouterr().err


def test_check_refuses_a_proof_that_covers_fewer_outputs_than_the_netlist(comparison, tmp_path, capsys):
    """Log and script edited consistently, to prove one of two outputs, still fail --check:
    the proven outputs must be every output the recorded netlist declares."""
    repo, config_path, config, tools = comparison
    tools["outputs"]["calc"] = ["y", "z"]
    _add_calc(repo, config)
    config_path.write_text(json.dumps(config))
    record = tmp_path / "records" / "run"
    assert _run(repo, config_path, record, tmp_path) == 0
    out = record / "calc" / "own"
    log = (out / "equiv.log").read_text()
    # Drop z's proof from the log, from the miter's listing in it, and from the script.
    log = log[:log.index("=== PROOF z ===")].replace("miter/gold_z\n", "").replace("miter/gate_z\n", "")
    (out / "equiv.log").write_text(log)
    (out / "equiv.ys").write_text((out / "equiv.ys").read_text()
                                  .replace("log === PROOF z ===\nsat -prove gold_z gate_z -show-ports miter\n", ""))

    def drop_z(summary):
        del summary["designs"]["calc"]["legs"]["own"]["equivalence"]["outputs"]["z"]
        _rehash(record, summary, "calc", "own", "equiv.log", "equiv.ys")

    _edit_summary(record, drop_z)
    capsys.readouterr()
    assert run_benchmark.main(["--record", str(record), "--check"]) == 1
    err = capsys.readouterr().err
    # The one problem of the leg: the consistent edit satisfies every other check.
    assert [line for line in err.splitlines() if line.startswith("calc/own:")] == [
        "calc/own: the proven outputs y are not every output of the netlist, y, z"]


def test_rationale_is_published_on_one_line(comparison, tmp_path):
    """A rationale with surrounding whitespace passes the one-line rule and is published stripped."""
    repo, config_path, config, tools = comparison
    tools["outputs"]["calc"] = ["y", "z"]
    (repo / "rtl/arithmetic.v").write_text(CALC)
    config["designs"] = [{"rtl": "rtl/arithmetic.v", "top": "calc", "why": "  padded rationale  \n"}]
    config_path.write_text(json.dumps(config))
    record = tmp_path / "records" / "run"
    assert _run(repo, config_path, record, tmp_path) == 0
    assert json.loads((record / "benchmark.json").read_text())["designs"]["calc"]["why"] == "padded rationale"
    assert "Rationale: padded rationale.\n" in (record / "RECORD.md").read_text()
    assert run_benchmark.main(["--record", str(record), "--check"]) == 0


def _strip_energy(out, leg):
    """Turn a leg into one written before energy: no activity, power or annotation."""
    for key in ("power_mw", "energy_pj", "activity_pins", "activity_toggles"):
        del leg[key]
    for name in ("activity.json", "power.json", "tb.v"):
        (out / name).unlink()
        del leg["artifacts"][name]
    script = (out / "sta.tcl").read_text()
    (out / "sta.tcl").write_text(script[:script.index("set_power_activity")])
    leg["artifacts"]["sta.tcl"] = run_benchmark.sha256(out / "sta.tcl")


def test_check_verifies_a_schema_2_record_by_its_aggregate_proof(comparison, tmp_path, capsys):
    """A record written before the per-output proofs (issue #518) still verifies as it was."""
    repo, config_path, config, tools = comparison
    record = tmp_path / "records" / "run"
    assert _run(repo, config_path, record, tmp_path) == 0

    def to_schema_2(summary):
        summary["schema_version"] = run_benchmark.LEGACY_SCHEMA_VERSION
        for top, design in summary["designs"].items():
            del design["why"], design["stimulus"]
            for ratio in design["ratios"].values():
                del ratio["energy"]
            del design["control"]["energy_ratio"]
            for name, leg in design["legs"].items():
                _strip_energy(record / top / name, leg)
                (record / top / name / "equiv.ys").write_text(run_benchmark.miter_script(
                    leg["netlist"], top, "miter -equiv -flatten -make_assert gold gate miter",
                    "sat -verify -prove-asserts -show-ports miter"))
                (record / top / name / "equiv.log").write_text("SAT proof finished - no model found: SUCCESS!\n")
                leg["equivalence"] = "equivalent"
                _rehash(record, summary, top, name, "equiv.ys", "equiv.log")

    _edit_summary(record, to_schema_2)
    capsys.readouterr()
    assert run_benchmark.main(["--record", str(record), "--check"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "pass"
    (record / "top/pdk/equiv.log").write_text("SAT proof finished - model found: FAIL!\n")
    _edit_summary(record, lambda s: _rehash(record, s, "top", "pdk", "equiv.log"))
    assert run_benchmark.main(["--record", str(record), "--check"]) == 1
    assert "top/pdk: the proof log does not show a successful SAT proof" in capsys.readouterr().err


def test_another_project_runs_the_runner_on_its_own_checkout(comparison, tmp_path, monkeypatch):
    """A configuration outside the runner's repository resolves its relative paths against its
    own directory, so a port compares its own RTL and views without editing the runner."""
    repo, config_path, config, tools = comparison  # `repo` stands for the pinned runner's checkout
    port = tmp_path / "port"
    (port / "rtl").mkdir(parents=True)
    (port / "views").mkdir()
    (port / "rtl/top.v").write_text("module top(input a, input b, input c, output y);\n  assign y = a & (b | ~c);\nendmodule\n")
    (port / "rtl/other.v").write_text("module other(output y);\n  assign y = 1;\nendmodule\n")
    shutil.copyfile(repo / "views/own.lib", port / "views/own.lib")
    shutil.copyfile(repo / "views/own.lef", port / "views/own.lef")
    tools["outputs"]["other"] = ["y"]
    monkeypatch.setenv("PORT_ROOT", str(port))
    config["designs"] = [{"rtl": "rtl/top.v", "top": "top", "why": "the port's own copy of the design"},
                         {"rtl": "$PORT_ROOT/rtl/other.v", "top": "other", "why": "named through an environment variable"}]
    port_config = port / "compare.json"
    port_config.write_text(json.dumps(config))
    record = tmp_path / "records" / "port"
    assert _run(repo, port_config, record, tmp_path) == 0
    summary = json.loads((record / "benchmark.json").read_text())
    assert summary["config"]["path"] == str(port_config)
    top = summary["designs"]["top"]
    # The port's file, never the runner's of the same relative name.
    assert top["rtl"] == {"path": "rtl/top.v", "sha256": run_benchmark.sha256(port / "rtl/top.v"), "in": "repo"}
    assert top["rtl"]["sha256"] != run_benchmark.sha256(repo / "rtl/top.v")
    assert top["legs"]["own"]["liberty"] == {"path": "views/own.lib", "sha256": run_benchmark.sha256(port / "views/own.lib"), "in": "repo"}
    assert top["legs"]["own"]["lef"][0]["path"] == "views/own.lef" and top["legs"]["pdk"]["liberty"]["in"] == "pdk"
    assert top["why"] == "the port's own copy of the design"
    assert summary["designs"]["other"]["rtl"]["path"] == "rtl/other.v"
    assert f"Configuration: `{port_config}`" in (record / "RECORD.md").read_text()
    assert run_benchmark.main(["--record", str(record), "--check"]) == 0
    # Inside the runner's repository the same relative paths still mean the runner's files.
    record = tmp_path / "records" / "in-repo"
    assert _run(repo, config_path, record, tmp_path) == 0
    own = json.loads((record / "benchmark.json").read_text())["designs"]["top"]["legs"]["own"]
    assert own["liberty"]["sha256"] == run_benchmark.sha256(repo / "views/own.lib")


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
def test_per_output_proof_names_the_unproven_output_with_real_yosys(tmp_path):
    """A valid mapping proves every output; a corrupted one, vector or scalar, fails naming itself."""
    rtl = tmp_path / "arithmetic.v"
    rtl.write_text(CALC)
    cells = run_benchmark.liberty_cells(_liberty(tmp_path / "l.lib"))
    selected = {n: cells[n] for n in ("nand2", "inv", "nor2")}
    xor = "nand2 gn{0} (.A(a[{0}]), .B(b[{0}]), .Y(n{0}));\n  nand2 gp{0} (.A(a[{0}]), .B(n{0}), .Y(p{0}));\n  nand2 gq{0} (.A(b[{0}]), .B(n{0}), .Y(q{0}));\n  "
    header = "module calc(a, b, y, z);\n  input [1:0] a, b;\n  output [1:0] y;\n  output z;\n  "
    good = header + "wire n0, n1, p0, p1, q0, q1, s;\n  " + xor.format(0) + xor.format(1) + "nand2 gy0 (.A(p0), .B(q0), .Y(y[0]));\n  nand2 gy1 (.A(p1), .B(q1), .Y(y[1]));\n  nor2 gr (.A(a[0]), .B(a[1]), .Y(s));\n  inv gg (.A(s), .Y(z));\nendmodule\n"
    netlist = tmp_path / "calc.v"
    netlist.write_text(good)
    assert run_benchmark.prove_outputs(netlist, selected, tmp_path, "calc", rtl) == {
        "verdict": "equivalent", "outputs": {"y": "proven", "z": "proven"}}
    assert "model found: FAIL!" not in (tmp_path / "equiv.log").read_text()
    # The scalar output: z = ~(a[0] & a[1]) is not |a.
    netlist.write_text(good.replace("nor2 gr (.A(a[0]), .B(a[1]), .Y(s));\n  inv gg (.A(s), .Y(z));", "nand2 gr (.A(a[0]), .B(a[1]), .Y(z));"))
    with pytest.raises(SystemExit, match="calc.v is not equivalent to the RTL: unproven output z"):
        run_benchmark.prove_outputs(netlist, selected, tmp_path, "calc", rtl)
    log = run_benchmark.proof_verdicts((tmp_path / "equiv.log").read_text())
    assert log == {"y": "proven", "z": "unproven"}
    assert "model found: FAIL!" in (tmp_path / "equiv.log").read_text()  # the counterexample is on record
    # One bit of the vector output: y[1] = nor(p1, q1) is not the xor's last NAND.
    netlist.write_text(good.replace("nand2 gy1 (.A(p1), .B(q1), .Y(y[1]));", "nor2 gy1 (.A(p1), .B(q1), .Y(y[1]));"))
    with pytest.raises(SystemExit, match="unproven output y "):
        run_benchmark.prove_outputs(netlist, selected, tmp_path, "calc", rtl)
    assert run_benchmark.proof_verdicts((tmp_path / "equiv.log").read_text()) == {"y": "unproven", "z": "proven"}
    # A netlist lacking an output cannot be mitred at all.
    netlist.write_text(good.replace("  inv gg (.A(s), .Y(z));\n", "").replace("output z;", "").replace("a, b, y, z", "a, b, y"))
    with pytest.raises(SystemExit, match="did not run"):
        run_benchmark.prove_outputs(netlist, selected, tmp_path, "calc", rtl)


@pytest.mark.skipif(not shutil.which("yosys"), reason="yosys not installed")
def test_yosys_readback_counts_the_selected_cells(tmp_path):
    netlist = tmp_path / "top.v"
    netlist.write_text("module top(a, b, y);\n  input a, b;\n  output y;\n  wire n;\n  nand2 g1 (.A(a), .B(b), .Y(n));\n  inv g2 (.A(n), .Y(y));\nendmodule\n")
    cells = run_benchmark.liberty_cells(_liberty(tmp_path / "l.lib"))
    assert run_benchmark.netlist_cells(netlist, {"nand2": cells["nand2"], "inv": cells["inv"]}, tmp_path, "top",
                                       "the selected set") == {"inv": 1, "nand2": 1}


# --- energy: stimulus, activity, power and the committed records (issue #535) ---------------

REPO = Path(__file__).resolve().parents[2]
#: The committed comparisons the dependency-free CI verifies from their own files: the one
#: written before energy, and the one that carries it.
LEGACY_RECORD = REPO / "flow/records/20261228-629d72c"
ENERGY_RECORD = REPO / "flow/records/20261228-cca350a"


@pytest.mark.parametrize("stimulus, seed, count", [(None, 1, 1000), ({"seed": 7, "vector_count": 64}, 7, 64)])
def test_every_leg_applies_the_seeded_vectors_and_energy_follows_the_settings(comparison, tmp_path, stimulus, seed, count):
    repo, config_path, config, tools = comparison
    if stimulus:
        config.update({"stimulus": stimulus, "constraints": {"clock_period_ns": 4.0, "output_load_pf": 0.009}})
    config_path.write_text(json.dumps(config))
    record = tmp_path / "records" / "run"
    assert _run(repo, config_path, record, tmp_path) == 0
    summary = json.loads((record / "benchmark.json").read_text())
    assert summary["settings"]["stimulus"] == {"seed": seed, "vector_count": count}
    rng = random.Random(seed)
    assert (record / "top/vectors.txt").read_text() == "".join(f"{rng.getrandbits(3):x}\n" for _ in range(count))
    period = 4.0 if stimulus else 10.0
    design = summary["designs"]["top"]
    assert design["stimulus"]["inputs"] == [{"name": n, "width": 1} for n in "abc"]
    for name, leg in design["legs"].items():
        out = record / "top" / name
        testbench = (out / "tb.v").read_text()
        assert f"repeat ({count})" in testbench and "top dut (.a(stim[2:2]), .b(stim[1:1]), .c(stim[0:0]));" in testbench
        activity = json.loads((out / "activity.json").read_text())
        script = (out / "sta.tcl").read_text()
        assert f"-period {period}\n" in script and f"set_load {0.009 if stimulus else 0.006} " in script
        for pin, a in activity.items():
            assert a["activity"] == round(a["toggles"] / count, 9)
            assert f"set_power_activity -pins [get_pins {{{pin}}}] -activity {a['activity']} -duty {a['duty']}\n" in script
        power = leg["power_mw"]
        assert power["total"] == pytest.approx(power["internal"] + power["switching"] + power["leakage"])
        assert leg["energy_pj"] == pytest.approx(power["total"] * count * period, abs=1e-6)
        assert leg["activity_pins"] == len(activity) == 8


@pytest.mark.parametrize("stimulus", [{"seed": -1}, {"vector_count": 1}, {"seed": True}, {"vectors": 9}, [1]])
def test_config_rejects_a_malformed_stimulus(comparison, tmp_path, stimulus):
    repo, config_path, config, tools = comparison
    config["stimulus"] = stimulus
    config_path.write_text(json.dumps(config))
    with pytest.raises(SystemExit, match="stimulus may only set"):
        _run(repo, config_path, tmp_path / "records" / "run", tmp_path)
    assert tools["calls"] == []


def test_control_with_unequal_energy_publishes_nothing(comparison, tmp_path):
    repo, config_path, config, tools = comparison
    tools["perturb_power"] = 29  # openroad on the control leg
    record = tmp_path / "records" / "run"
    with pytest.raises(SystemExit, match="control leg pdk_control does not reproduce pdk: power_mw"):
        _run(repo, config_path, record, tmp_path)
    assert list(record.parent.iterdir()) == []


@pytest.mark.parametrize("damage, expected", [
    ("missing", "the energy evidence activity.json is not recorded"),
    ("annotation", "OpenSTA did not annotate the activity of exactly"),
    ("vectors", "vectors.txt is not the vector sequence of the recorded seed and count"),
    ("activity", "activity.json holds an inconsistent toggle count, activity or duty"),
    ("power", "power.json differs from the power report in openroad.log"),
])
def test_check_rejects_missing_or_inconsistent_energy_evidence(comparison, tmp_path, capsys, damage, expected):
    repo, config_path, config, tools = comparison
    record = tmp_path / "records" / "run"
    assert _run(repo, config_path, record, tmp_path) == 0
    out = record / "top/own"

    def edit(summary):
        design = summary["designs"]["top"]
        if damage == "missing":
            (out / "activity.json").unlink()
            del design["legs"]["own"]["artifacts"]["activity.json"]
        elif damage == "annotation":
            log = out / "openroad.log"
            log.write_text(log.read_text().replace("input 8", "input 7"))
            _rehash(record, summary, "top", "own", "openroad.log")
        elif damage == "vectors":
            vectors = record / "top/vectors.txt"
            vectors.write_text("0\n" * 1000)
            design["stimulus"]["sha256"] = run_benchmark.sha256(vectors)
        elif damage == "activity":
            path = out / "activity.json"
            activity = json.loads(path.read_text())
            next(iter(activity.values()))["activity"] = 0.9
            path.write_text(json.dumps(activity))
            _rehash(record, summary, "top", "own", "activity.json")
        else:
            path = out / "power.json"
            power = json.loads(path.read_text())
            power = {group: {k: 2 * v for k, v in values.items()} for group, values in power.items()}
            path.write_text(json.dumps(power))
            _rehash(record, summary, "top", "own", "power.json")

    _edit_summary(record, edit)
    capsys.readouterr()
    assert run_benchmark.main(["--record", str(record), "--check"]) == 1
    assert expected in capsys.readouterr().err


@pytest.mark.skipif(not (shutil.which("iverilog") and shutil.which("vvp")), reason="Icarus not installed")
def test_activity_from_a_real_simulation_counts_toggles_between_vectors(tmp_path):
    """Four vectors through an inverter and a NAND, counted by hand."""
    cells = run_benchmark.liberty_cells(_liberty(tmp_path / "l.lib"))
    (tmp_path / "cells_func.v").write_text(run_benchmark.function_models({n: cells[n] for n in ("inv", "nand2")}))
    netlist = tmp_path / "top.v"
    netlist.write_text("module top(a, y);\n  input [1:0] a;\n  output y;\n  wire n;\n"
                       "  inv g1 (.A(a[1]), .Y(n));\n  nand2 g2 (.A(n), .B(a[0]), .Y(y));\nendmodule\n")
    vectors = tmp_path / "v.txt"
    vectors.write_text("0\n1\n3\n2\n")  # a[1] = 0 0 1 1, a[0] = 0 1 1 0
    activity = run_benchmark.simulate_activity(netlist, tmp_path, vectors, "top", [{"name": "a", "width": 2}], 4)
    assert {pin: (a["toggles"], a["duty"]) for pin, a in activity.items()} == {
        "g1/A": (1, 0.5), "g1/Y": (1, 0.5), "g2/A": (1, 0.5), "g2/B": (2, 0.5), "g2/Y": (2, 0.75)}


def _check_record_local(record, capsys):
    capsys.readouterr()
    status = run_benchmark.main(["--record", str(record), "--check", "--record-local"])
    captured = capsys.readouterr()
    return status, json.loads(captured.out), captured.err


@pytest.mark.parametrize("record, schema", [(LEGACY_RECORD, 3), (ENERGY_RECORD, 4)])
def test_committed_comparison_verifies_without_tools_or_pdk(record, schema, monkeypatch, capsys):
    monkeypatch.delenv("PDK_ROOT", raising=False)
    monkeypatch.setattr(run_benchmark, "run", lambda *a, **k: pytest.fail("a tool ran"))
    summary = json.loads((record / "benchmark.json").read_text())
    assert summary["schema_version"] in ((2, 3) if schema == 3 else (4,))
    assert sorted(summary["designs"]) == ["boolmix", "mul4"]
    status, out, err = _check_record_local(record, capsys)
    assert (status, out["status"], err) == (0, "pass", "")
    assert out["scope"].startswith("record-local")
    for design in summary["designs"].values():
        assert sorted(design["legs"]) == ["own", "pdk_control", "pdk_general", "pdk_restricted"]
        assert sorted(design["ratios"]) == ["own/pdk_general", "own/pdk_restricted"]
        metrics = ["area", "delay"] + (["energy"] if schema == 4 else [])
        assert all(sorted(r) == metrics for r in design["ratios"].values())


def _committed_copy(tmp_path):
    record = tmp_path / "record"
    shutil.copytree(ENERGY_RECORD, record)
    return record


@pytest.mark.parametrize("damage, expected", [
    ("energy", "mul4/own: the recorded power or energy differs from the power report"),
    ("energy_ratio", "mul4: the own/pdk_general ratios differ from the legs' figures"),
    ("area", "mul4/own: the area figures differ from counts x cell area"),
    ("delay", "mul4/own: the worst path differs from the saved timing report"),
    ("bytes", "mul4/own: artifact activity.json changed since the run"),
    ("vectors", "mul4: vectors.txt is missing or changed since the run"),
])
def test_committed_comparison_rejects_edits(tmp_path, capsys, damage, expected):
    record = _committed_copy(tmp_path)

    def edit(summary):
        design = summary["designs"]["mul4"]
        leg = design["legs"]["own"]
        if damage == "energy":
            leg["energy_pj"] += 1.0
        elif damage == "energy_ratio":
            design["ratios"]["own/pdk_general"]["energy"] = 0.5
        elif damage == "area":
            leg["area_um2"] += 1.0
        elif damage == "delay":
            leg["worst_path"]["data_path_delay_ns"] += 0.1

    if damage in ("bytes", "vectors"):
        path = record / ("mul4/own/activity.json" if damage == "bytes" else "mul4/vectors.txt")
        path.write_bytes(path.read_bytes() + b" ")
    else:
        _edit_summary(record, edit)
    status, _, err = _check_record_local(record, capsys)
    assert status == 1 and expected in err


def test_committed_comparison_rejects_a_control_with_unequal_energy(tmp_path, capsys):
    """Power, energy and ratios edited consistently on the control leg: only the control objects."""
    record = _committed_copy(tmp_path)
    out = record / "mul4/pdk_control"

    def edit(summary):
        design = summary["designs"]["mul4"]
        leg = design["legs"]["pdk_control"]
        power = json.loads((out / "power.json").read_text())
        for group in ("Combinational", "Total"):
            for key in ("switching", "total"):
                power[group][key] += 1e-6
        (out / "power.json").write_text(json.dumps(power))
        log = (out / "openroad.log").read_text()
        head = log[:log.index(run_benchmark.POWER_MARKER)]
        (out / "openroad.log").write_text(f"{head}{run_benchmark.POWER_MARKER}\n{json.dumps(power)}\n")
        leg.update(run_benchmark.leg_energy(power, 1000, 10.0))
        design["control"]["energy_ratio"] = run_benchmark._leg_ratios(
            design["legs"], ("pdk_general", "pdk_control"), True)["energy"]
        _rehash(record, summary, "mul4", "pdk_control", "power.json", "openroad.log")

    _edit_summary(record, edit)
    status, _, err = _check_record_local(record, capsys)
    assert status == 1
    assert "mul4: control leg pdk_control does not reproduce pdk_general: power_mw, energy_pj differ" in err
    assert "mul4/pdk_control:" not in err


@pytest.mark.parametrize("edit_leg_too, expected", [
    (False, "mul4/pdk_restricted: the recorded allowlist differs from the configuration that ran"),
    (True, "mul4/pdk_restricted: eligible cells the configuration forbids: sg13g2_inv_2, sg13g2_inv_4, sg13g2_nand2_1"),
])
def test_committed_comparison_holds_each_leg_to_its_allowlist(tmp_path, capsys, edit_leg_too, expected):
    record = _committed_copy(tmp_path)
    allowlist = ["sg13g2_inv_1", "sg13g2_nand2_2"]
    config = json.loads((record / "config.json").read_text())
    config["legs"]["pdk_restricted"]["allowlist"] = allowlist
    (record / "config.json").write_text(json.dumps(config))

    def edit(summary):
        summary["config"]["sha256"] = run_benchmark.sha256(record / "config.json")
        if edit_leg_too:
            for design in summary["designs"].values():
                design["legs"]["pdk_restricted"]["allowlist"] = allowlist

    _edit_summary(record, edit)
    status, _, err = _check_record_local(record, capsys)
    assert status == 1 and expected in err


def test_committed_comparison_holds_each_leg_to_its_exclusion_patterns(tmp_path, capsys):
    record = _committed_copy(tmp_path)
    config = json.loads((record / "config.json").read_text())
    config["exclude_patterns"] = ["nand2_1$"]
    (record / "config.json").write_text(json.dumps(config))

    def edit(summary):
        summary["config"]["sha256"] = run_benchmark.sha256(record / "config.json")
        for design in summary["designs"].values():
            for leg in design["legs"].values():
                leg["exclude_patterns"] = ["nand2_1$"]

    _edit_summary(record, edit)
    status, _, err = _check_record_local(record, capsys)
    assert status == 1 and "eligible cells the configuration forbids: sg13g2_nand2_1" in err


@pytest.mark.parametrize("activity_file", [False, True])
def test_legacy_timing_script_is_checked_whatever_files_the_record_holds(tmp_path, capsys, activity_file):
    record = tmp_path / "record"
    shutil.copytree(LEGACY_RECORD, record)
    out = record / "mul4/own"
    script = (out / "sta.tcl").read_text()
    assert "0.006" in script
    (out / "sta.tcl").write_text(script.replace("0.006", "0.060"))
    artifacts = ["sta.tcl"]
    if activity_file:
        (out / "activity.json").write_text("{}\n")
        artifacts.append("activity.json")
    _edit_summary(record, lambda s: _rehash(record, s, "mul4", "own", *artifacts))
    status, _, err = _check_record_local(record, capsys)
    assert status == 1 and "mul4/own: sta.tcl is not the OpenSTA session" in err


@pytest.mark.parametrize("path", ["config.json", "mul4", "mul4/own", "mul4/own/activity.json", "mul4/vectors.txt"])
def test_committed_comparison_rejects_evidence_linked_from_outside(tmp_path, capsys, path):
    record = _committed_copy(tmp_path)
    outside = tmp_path / "outside"
    (record / path).rename(outside)
    (record / path).symlink_to(outside)
    status, _, err = _check_record_local(record, capsys)
    assert status == 1 and f"{path} is a symbolic link" in err


@pytest.mark.parametrize("field", ["artifact", "netlist", "vectors"])
def test_committed_comparison_rejects_names_that_leave_the_record(tmp_path, capsys, field):
    record = _committed_copy(tmp_path)

    def edit(summary):
        design = summary["designs"]["mul4"]
        if field == "artifact":
            design["legs"]["own"]["artifacts"]["../../../outside"] = "0" * 64
        elif field == "netlist":
            design["legs"]["own"]["netlist"] = str(tmp_path / "outside")
        else:
            design["stimulus"]["file"] = "../../outside"

    _edit_summary(record, edit)
    status, _, err = _check_record_local(record, capsys)
    assert status == 1 and "is not a file name inside the record" in err


def test_netlist_ports_are_read_with_signed_ranges_and_escaped_names():
    netlist = ("module m(a, b, c, \\ref , y, \\do );\n"
               "  input signed [3:0] a;\n  wire signed [3:0] a;\n  input [0:3] b;\n  input [2:-1] c;\n"
               "  input \\ref ;\n  output signed [3:0] y;\n  output \\do ;\n")
    assert run_benchmark.netlist_inputs(netlist) == {"a": 4, "b": 4, "c": 4, "ref": 1}
    assert run_benchmark.netlist_outputs(netlist) == {"y", "do"}


@pytest.mark.skipif(not all(map(shutil.which, ("yosys", "iverilog", "vvp"))), reason="yosys or Icarus not installed")
def test_a_design_named_tb_with_awkward_ports_simulates(tmp_path):
    """A top named like the testbench, keyword port names and signed, ascending and negative ranges."""
    cells = run_benchmark.liberty_cells(_liberty(tmp_path / "l.lib"))
    (tmp_path / "cells_func.v").write_text(run_benchmark.function_models({"nand2": cells["nand2"]}))
    (tmp_path / "rtl.v").write_text(
        "module tb(input signed [3:0] a, input [0:3] b, input [2:-1] c, input ref, output y);\n"
        "  nand2 g1 (.A(a[0] ), .B(ref), .Y(y));\nendmodule\n")
    subprocess.run(["yosys", "-q", "-p", "read_verilog -lib cells_func.v; read_verilog rtl.v; "
                    "hierarchy -top tb; write_verilog -noattr -noexpr tb.v"], cwd=tmp_path, check=True)
    netlist = (tmp_path / "tb.v").read_text()
    widths = run_benchmark.netlist_inputs(netlist)
    assert widths == {"a": 4, "b": 4, "c": 4, "ref": 1}
    inputs = [{"name": name, "width": width} for name, width in widths.items()]
    vectors = tmp_path / "v.txt"
    vectors.write_text("0000\n0003\n")  # ref is the last bit, a[0] is bit 9 of the 13
    activity = run_benchmark.simulate_activity(tmp_path / "tb.v", tmp_path, vectors, "tb", inputs, 2)
    assert activity["g1/B"]["toggles"] == 1
    assert (tmp_path / "tb_harness.v").is_file() and (tmp_path / "tb.v").read_text() == netlist


def _edit_config(record, edit):
    """Edit the record's config.json and let benchmark.json vouch for it."""
    config = json.loads((record / "config.json").read_text())
    edit(config)
    (record / "config.json").write_text(json.dumps(config))
    _edit_summary(record, lambda s: s["config"].update(sha256=run_benchmark.sha256(record / "config.json")))


@pytest.mark.parametrize("damage, expected", [
    ("synth_exclude", "the recorded PDK synth_exclude is not the synth_exclude the configuration names"),
    ("tech_lef", "the recorded PDK tech_lef is not the tech_lef the configuration names"),
    ("commit", "the recorded PDK variant or commit differs"),
    ("liberty", "mul4/own: the recorded inputs are not those the configuration names"),
    ("rtl", "mul4: the recorded RTL is not the one the configuration names"),
])
def test_committed_comparison_binds_inputs_to_the_configuration(tmp_path, capsys, monkeypatch, damage, expected):
    record = _committed_copy(tmp_path)

    def edit(config):
        if damage in ("synth_exclude", "tech_lef"):
            config["pdk"][damage] = "retired/file"
        elif damage == "commit":
            config["pdk"]["commit"] = "9.9.9"
        elif damage == "liberty":
            config["legs"]["own"]["liberty"] = str(tmp_path / "missing.lib")
        else:
            config["designs"] = ["retired/rtl/mul4.v", "rtl/boolmix.v"]

    _edit_config(record, edit)
    # A record-local check resolves nothing against the checkout the record came from.
    monkeypatch.setattr(run_benchmark, "project_root", lambda path: pytest.fail("looked up the project root"))
    status, _, err = _check_record_local(record, capsys)
    assert status == 1 and expected in err


@pytest.mark.parametrize("edit", [
    lambda c: c["pdk"].update(synth_exclude="retired/synth_exclude.cells"),
    lambda c: c["legs"]["own"].update(liberty="/nonexistent/own.lib"),
    lambda c: c.update(designs=["retired/rtl/top.v"]),
])
def test_full_check_binds_inputs_to_the_resolved_configuration(comparison, tmp_path, capsys, edit):
    repo, config_path, _, _ = comparison
    record = tmp_path / "record"
    assert _run(repo, config_path, record, tmp_path) == 0
    _edit_config(record, edit)
    capsys.readouterr()
    assert run_benchmark.main(["--record", str(record), "--check"]) == 1
    assert "the configuration names" in capsys.readouterr().err


@pytest.mark.parametrize("entry, configured, expected", [
    ("views/own.lib", "$LIBS/views/own.lib", True),
    ("views/own.lib", "/elsewhere/views/own.lib", True),
    ("/opt/libs/own.lib", "$LIBS/own.lib", True),
    ("/opt/libs/own.lib", "/opt/libs/own.lib", True),
    ("/opt/libs/own.lib", "/srv/libs/own.lib", False),
    ("views/own.lib", "$LIBS/views/other.lib", False),
    ("views/own.lib", "retired/views/own.lib", False),
])
def test_a_recorded_path_is_compared_by_text_without_its_base(entry, configured, expected):
    recorded = {"path": entry, "in": "repo"}
    assert run_benchmark._names_path(recorded, configured, "repo", {"repo": None}) is expected


def test_committed_comparison_holds_timing_to_the_transcript(tmp_path, capsys):
    record = _committed_copy(tmp_path)
    path = record / "mul4/own/sta.json"
    report = json.loads(path.read_text())
    check = report["checks"][0]
    check["slack"] -= 1e-9
    check["source_path"][-1]["arrival"] += 1e-9
    path.write_text(json.dumps(report))
    _edit_summary(record, lambda s: _rehash(record, s, "mul4", "own", "sta.json"))
    status, _, err = _check_record_local(record, capsys)
    assert status == 1 and "mul4/own: sta.json differs from the timing report in openroad.log" in err


@pytest.mark.parametrize("toggles, duty", [(531.5, 0.5), (531, 0.0), (531, 0.1), (0, 0.5), (2, 0.0005)])
def test_committed_comparison_rejects_impossible_activity(tmp_path, capsys, toggles, duty):
    record = _committed_copy(tmp_path)
    path = record / "mul4/own/activity.json"
    activity = json.loads(path.read_text())
    activity[min(activity)] = {"toggles": toggles, "activity": round(toggles / 1000, 9), "duty": duty}
    path.write_text(json.dumps(activity))
    _edit_summary(record, lambda s: _rehash(record, s, "mul4", "own", "activity.json"))
    status, _, err = _check_record_local(record, capsys)
    assert status == 1 and "activity.json holds an inconsistent toggle count, activity or duty" in err


@pytest.mark.skipif(not all(map(shutil.which, ("yosys", "iverilog", "vvp"))), reason="yosys or Icarus not installed")
def test_a_keyword_top_with_an_escaped_port_simulates(tmp_path):
    cells = run_benchmark.liberty_cells(_liberty(tmp_path / "l.lib"))
    (tmp_path / "cells_func.v").write_text(run_benchmark.function_models({"nand2": cells["nand2"]}))
    (tmp_path / "rtl.v").write_text("module priority(input \\data-in , input b, output y);\n"
                                    "  nand2 g1 (.A(\\data-in ), .B(b), .Y(y));\nendmodule\n")
    subprocess.run(["yosys", "-q", "-p", "read_verilog -lib cells_func.v; read_verilog rtl.v; "
                    "hierarchy -top priority; write_verilog -noattr -noexpr priority.v"], cwd=tmp_path, check=True)
    widths = run_benchmark.netlist_inputs((tmp_path / "priority.v").read_text())
    assert widths == {"data-in": 1, "b": 1}
    inputs = [{"name": name, "width": width} for name, width in widths.items()]
    vectors = tmp_path / "v.txt"
    vectors.write_text("0\n2\n")
    activity = run_benchmark.simulate_activity(tmp_path / "priority.v", tmp_path, vectors, "priority", inputs, 2)
    assert activity["g1/A"]["toggles"] == 1


def test_netlist_inputs_follow_the_module_port_list():
    netlist = "module m(\\b[0] , y, a);\n  input a;\n  input [1:0] \\b[0] ;\n  output y;\nendmodule\n"
    assert list(run_benchmark.netlist_inputs(netlist).items()) == [("b[0]", 2), ("a", 1)]


def test_committed_comparison_rejects_swapped_stimulus_ports(tmp_path, capsys):
    record = _committed_copy(tmp_path)

    def edit(summary):
        design = summary["designs"]["boolmix"]
        stimulus = design["stimulus"]
        ports = {p["name"]: p for p in stimulus["inputs"]}
        stimulus["inputs"] = [ports[{"a": "sel", "sel": "a"}.get(p["name"], p["name"])] for p in stimulus["inputs"]]
        for name in design["legs"]:
            testbench = run_benchmark.stimulus_testbench("boolmix", stimulus["inputs"],
                                                         summary["settings"]["stimulus"]["vector_count"])
            (record / "boolmix" / name / "tb.v").write_text(testbench)
            _rehash(record, summary, "boolmix", name, "tb.v")

    _edit_summary(record, edit)
    status, _, err = _check_record_local(record, capsys)
    assert status == 1 and "in the order of its port list" in err


def test_committed_comparison_holds_total_power_to_the_groups(tmp_path, capsys):
    record = _committed_copy(tmp_path)

    def edit(summary):
        out = record / "mul4/own"
        power = json.loads((out / "power.json").read_text())
        power["Total"] = {k: 2 * v for k, v in power["Total"].items()}
        (out / "power.json").write_text(json.dumps(power))
        log = (out / "openroad.log").read_text()
        head, marker, report = log.partition(run_benchmark.POWER_MARKER)
        start = report.index("{")
        end = start + json.JSONDecoder().raw_decode(report, start)[1] - start
        (out / "openroad.log").write_text(head + marker + report[:start] + json.dumps(power) + report[end:])
        _rehash(record, summary, "mul4", "own", "power.json", "openroad.log")

    _edit_summary(record, edit)
    status, _, err = _check_record_local(record, capsys)
    assert status == 1 and "total internal power is not the sum of the reported groups" in err


@pytest.mark.skipif(not all(map(shutil.which, ("yosys", "iverilog", "vvp"))), reason="yosys or Icarus not installed")
@pytest.mark.parametrize("name", ["$mode", "1in", "\\x"])
def test_an_escaped_port_has_one_logical_name_through_synthesis_and_simulation(tmp_path, name):
    cells = run_benchmark.liberty_cells(_liberty(tmp_path / "l.lib"))
    (tmp_path / "cells_func.v").write_text(run_benchmark.function_models({"nand2": cells["nand2"]}))
    (tmp_path / "top_rtl.v").write_text(f"module top(input \\{name} , input b, output y);\n"
                                        f"  assign y = ~(\\{name} & b);\nendmodule\n")
    (tmp_path / "mapped.v").write_text(f"module top(input \\{name} , input b, output y);\n"
                                        f"  nand2 g1 (.A(\\{name} ), .B(b), .Y(y));\nendmodule\n")
    subprocess.run(["yosys", "-q", "-p", "read_verilog -lib cells_func.v; read_verilog mapped.v; "
                    "hierarchy -top top; write_verilog -noattr -noexpr top.v"], cwd=tmp_path, check=True)
    ports = run_benchmark.rtl_ports("top", tmp_path)
    inputs = [{"name": n, "width": len(p["bits"])} for n, p in ports.items() if p["direction"] == "input"]
    assert [p["name"] for p in inputs] == [name, "b"]
    assert list(run_benchmark.netlist_inputs((tmp_path / "top.v").read_text())) == [name, "b"]
    vectors = tmp_path / "v.txt"
    vectors.write_text("0\n2\n")
    activity = run_benchmark.simulate_activity(tmp_path / "top.v", tmp_path, vectors, "top", inputs, 2)
    assert activity["g1/A"]["toggles"] == 1


def test_own_view_and_previous_record(tmp_path, monkeypatch):
    _fake_tools(monkeypatch)
    first, second = tmp_path / "first", tmp_path / "second"
    assert _main(tmp_path, first) == 0
    assert run_benchmark.main(["--scratch", str(tmp_path / "scratch"), "--record", str(second),
                               "--own-view", "ext", "--previous", str(first)]) == 0
    old, new = (json.loads((r / "benchmark.json").read_text()) for r in (first, second))
    assert "own_view" not in old and "previous" not in old
    assert new["legs"]["own"]["liberty"] == "views/sg13g2_stdcells_add8_ext_tt_1p20v_25c.lib"
    assert new["legs"]["baseline"]["liberty"] == old["legs"]["baseline"]["liberty"]
    assert new["previous"]["ratios"] == old["ratios_own_over_baseline"]
    text = (second / "RECORD.md").read_text()
    assert "## Change from" in text and "--own-view ext --previous" in text
    assert new["previous"]["inputs"] == run_benchmark.comparison_inputs(old)
    assert run_benchmark.compare_inputs(new["previous"]["inputs"], run_benchmark.comparison_inputs(new)) in text


@pytest.mark.parametrize("earlier, later, differ", [
    ("20261228-aa243f1", "20261229-f7a180f", "baseline Liberty, own Liberty, own netlist"),
    ("20261228-bbebfb5", "20261229-f7a180f", "own Liberty, own netlist"),
    ("20261229-f7a180f", "20261229-f7a180f", "none"),
])
def test_the_comparison_text_follows_the_selected_records(earlier, later, differ):
    records = run_benchmark.ROOT / "flow" / "records"
    new = json.loads((records / later / "benchmark.json").read_text())
    previous = run_benchmark.previous_figures(records / earlier)
    text = run_benchmark.render_record({**new, "previous": previous})
    assert f" Differs: {differ}." in text
    assert "LEF differ" not in text


@pytest.mark.parametrize("record", sorted(
    p.parent.name for p in (run_benchmark.ROOT / "flow" / "records").glob("*/benchmark.json")
    if "previous" in json.loads(p.read_text())))
def test_every_committed_record_with_a_previous_block_renders(record):
    data = json.loads((run_benchmark.ROOT / "flow" / "records" / record / "benchmark.json").read_text())
    assert f"## Change from `{data['previous']['record']}`" in run_benchmark.render_record(data)


def test_own_view_is_refused_with_check(tmp_path):
    with pytest.raises(SystemExit):
        run_benchmark.main(["--record", str(tmp_path), "--check", "--own-view", "ext"])


def test_a_view_that_is_not_its_sidecars_stops_before_mapping(tmp_path, monkeypatch):
    """The earlier mixed Liberty beside the tie sidecar (PR #556 review)."""
    _fake_tools(monkeypatch)
    view = dict(run_benchmark.OWN_VIEWS["tie"])
    lib = tmp_path / view["lib"].name
    lib.write_bytes(run_benchmark.OWN_VIEWS["ext"]["lib"].read_bytes())
    Path(str(lib) + ".provenance").write_bytes(Path(str(view["lib"]) + ".provenance").read_bytes())
    monkeypatch.setitem(run_benchmark.OWN_VIEWS, "tie", {**view, "lib": lib})
    monkeypatch.setattr(run_benchmark, "synthesize", lambda *a: pytest.fail("mapped with a stale sidecar"))
    with pytest.raises(SystemExit, match="liberty_sha256"):
        run_benchmark.main(["--scratch", str(tmp_path / "s"), "--record", str(tmp_path / "r"), "--own-view", "tie"])
    assert not (tmp_path / "r").exists()


def test_another_views_complete_bundle_stops_before_mapping(tmp_path, monkeypatch):
    """The ext Liberty, LEF and matching sidecar under the tie names (PR #556 review)."""
    _fake_tools(monkeypatch)
    view, other = run_benchmark.OWN_VIEWS["tie"], run_benchmark.OWN_VIEWS["ext"]
    lib, lef = tmp_path / view["lib"].name, tmp_path / view["lef"][0].name
    lib.write_bytes(other["lib"].read_bytes())
    lef.write_bytes(other["lef"][0].read_bytes())
    Path(str(lib) + ".provenance").write_bytes(Path(str(other["lib"]) + ".provenance").read_bytes())
    monkeypatch.setitem(run_benchmark.OWN_VIEWS, "tie", {**view, "lib": lib, "lef": [lef]})
    monkeypatch.setattr(run_benchmark, "synthesize", lambda *a: pytest.fail("mapped with another view"))
    with pytest.raises(SystemExit, match="names library sg13g2_stdcells_add8_ext"):
        run_benchmark.main(["--scratch", str(tmp_path / "s"), "--record", str(tmp_path / "r"), "--own-view", "tie"])
    assert not (tmp_path / "r").exists()


def test_extracted_against_schematic_is_not_reported_as_a_spec_verdict():
    data = json.loads((run_benchmark.ROOT / "flow" / "records" / "20261231-9529e7c" / "benchmark.json").read_text())
    text = run_benchmark.render_record(data)
    assert "not a spec verdict" in text and "within limit" in text
    assert "| met |" not in text and "| miss |" not in text


# --- --check on the add8 pair's records -----------------------------------------------------

TIE_RECORD = run_benchmark.ROOT / "flow/records/20261231-dea9f30"


def _check_pair(record, *flags):
    return run_benchmark.main(["--record", str(record), "--check", *flags])


@pytest.mark.parametrize("flags", [(), ("--record-local",)])
def test_check_accepts_the_committed_tie_pair_record(flags, capsys):
    assert _check_pair(TIE_RECORD, *flags) == 0, capsys.readouterr().err


def _alter_pair_value(*path, value):
    def edit(record):
        summary = json.loads((record / "benchmark.json").read_text())
        target = summary
        for key in path[:-1]:
            target = target[key]
        assert target[path[-1]] != value
        target[path[-1]] = value
        (record / "benchmark.json").write_text(json.dumps(summary))
    return edit


def _alter_pair_file(name, old, new):
    def edit(record):
        text = (record / name).read_text()
        assert old in text
        (record / name).write_text(text.replace(old, new, 1))
    return edit


@pytest.mark.parametrize(("edit", "message"), [
    (_alter_pair_value("ratios_own_over_baseline", "area", value=1.0), "ratios differ"),
    (_alter_pair_value("meets_target", "energy", value=True), "target comparisons differ"),
    (_alter_pair_value("legs", "own", "area_um2", value=400.0), "area does not recompute"),
    (_alter_pair_value("legs", "own", "energy_pj", value=100.0), "energy differs"),
    (_alter_pair_value("legs", "own", "worst_setup_path", "data_path_delay_ns", value=0.1), "delay differs"),
    (_alter_pair_value("legs", "baseline", "liberty_sha256", value="0" * 64), "changed since the run"),
    (_alter_pair_value("legs", "own", "netlist_sha256", value="0" * 64), "netlist whose hash"),
    (_alter_pair_value("own_view_inputs", "lef_sha256", value="0" * 64), "lef_sha256 does not match"),
    (_alter_pair_value("rtl", "sha256", value="0" * 64), "RTL changed"),
    (_alter_pair_file("own/add8.v", "module", "// edited\nmodule"), "netlist whose hash"),
    (_alter_pair_file("own/equiv.log", "SUCCESS!", "FAIL!"), "equivalent to the RTL"),
    (_alter_pair_file("vectors.txt", "\n", " \n"), "seeded vector sequence"),
])
def test_check_rejects_an_altered_tie_pair_record(tmp_path, capsys, edit, message):
    record = tmp_path / "record"
    shutil.copytree(TIE_RECORD, record)
    edit(record)
    assert _check_pair(record) == 1
    assert message in capsys.readouterr().err


def test_check_of_a_pair_record_needs_no_scratch_file(monkeypatch, capsys):
    """The vectors are held to bytes generated in memory, so the check reads a record on a host
    that cannot create a temporary file (issue #555)."""
    def refuse(*args, **kwargs):
        raise OSError("no scratch space")

    for name in ("TemporaryDirectory", "TemporaryFile", "NamedTemporaryFile", "mkdtemp", "mkstemp"):
        monkeypatch.setattr(tempfile, name, refuse)
    assert _check_pair(TIE_RECORD) == 0, capsys.readouterr().err


# --- the add8 pair's seeded stimulus ---------------------------------------------------------


def test_writer_writes_the_seeded_bytes_and_returns_the_words(tmp_path):
    """`write_vectors` writes `seeded_vectors`' bytes unchanged and returns its words. Each
    LF-ended line decodes to its word, so the file a simulation reads and the first and last
    vector a summary names are one sequence (issue #555)."""
    vectors, encoded = run_benchmark.seeded_vectors()
    assert run_benchmark.write_vectors(tmp_path / "vectors.txt") == vectors
    assert (tmp_path / "vectors.txt").read_bytes() == encoded
    rng = random.Random(run_benchmark.SEED)
    assert vectors == [rng.getrandbits(17) for _ in range(run_benchmark.VECTOR_COUNT)]
    assert b"\r" not in encoded and encoded.endswith(b"\n")
    lines = encoded.decode("ascii").split("\n")[:-1]
    assert [len(line) for line in lines] == [len("aa bb c")] * len(vectors)
    fields = [[int(field, 16) for field in line.split(" ")] for line in lines]
    assert [a << 9 | b << 1 | cin for a, b, cin in fields] == vectors


def test_committed_add8_records_hold_the_seeded_bytes():
    """Every committed add8 record's `vectors.txt` is byte for byte what the writer generates,
    and its summary names that sequence's first and last word (issue #555)."""
    vectors, encoded = run_benchmark.seeded_vectors()
    recorded = sorted((run_benchmark.ROOT / "flow/records").glob("*/vectors.txt"))
    assert recorded
    for path in recorded:
        assert path.read_bytes() == encoded, path
        stimulus = json.loads((path.parent / "benchmark.json").read_text())["stimulus"]
        assert (stimulus["first_vector"], stimulus["last_vector"]) == (vectors[0], vectors[-1]), path
