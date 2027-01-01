"""Paired post-synthesis `add8` benchmark and configured library comparisons. Stdlib only.

Two entry points share one synthesis, proof and publication policy.

1. The documented `add8` pair (issue #286; spec rows 10-12): this library against the
re-characterized `sg13g2_stdcell` baseline.

        python3 flow/benchmark/run_benchmark.py [--scratch DIR] --record DIR

   Each leg maps `rtl/add8.v` with the same Yosys front end and the same ABC script and
   delay target, proves the mapped netlist equivalent to the RTL, then times it with
   OpenROAD through `klt sta` (netlist mode, virtual clock, identical I/O constraints on
   both legs) under per-pin switching activity from one zero-delay gate-level simulation
   of the same seeded vector set. Area is counts x Liberty `area`. `--own-view ext` maps the
own leg onto the larger cell set of issue #540 (`tie`: the extracted tie-column cells of issues #546 and #564); `--previous DIR` reports the change from an
earlier record.

2. A configured comparison of any number of clockless combinational designs over any
   number of named legs (issue #518), for a port pinning another PDK variant or comparing
   several local libraries:

        python3 flow/benchmark/run_benchmark.py --config CONFIG.json --record DIR
        python3 flow/benchmark/run_benchmark.py --record DIR --check

   Every design runs through every leg in its own work and record directory, named by its
   top module: a design is an RTL path (top = file stem) or a `{rtl, top, why}` object
   naming the top and the reason it is in the comparison (issue #521). Relative paths in
   the configuration resolve against the repository root, or against the configuration's
   own directory when it lives outside the repository, so another project can run a
   pinned copy of this runner on its own checkout unchanged. Each leg selects a mapping
   set from its Liberty -- single-output
   combinational cells whose output is a Boolean function of all inputs, with a LEF macro
   of usable dimensions -- records the set and every excluded cell with its reason, and
   prices cells by LEF macro width x height, so a Liberty without `area` compares like any
   other. The same Yosys/ABC script maps, the same miter + SAT proof gates -- one proof
   per output port, each verdict recorded -- and
   `openroad -no_init -exit` times the netlist under a virtual clock without a clock port
   (`report_checks -format json`), with no added clock pin. Each design's seeded input
   vectors drive a zero-delay gate-level simulation of every leg, and the same OpenSTA
   session reports power under that per-pin activity (spec row 11's energy: total power x
   vectors x virtual period). One leg repeated as a control must reproduce counts, area,
   delay and energy exactly. `--check` re-verifies a record read-only: input and artifact
   hashes, then counts, figures, per-output verdicts, energy and ratios recomputed from
   the saved evidence, without synthesis, simulation or STA. `--check --record-local`
   needs neither the PDK nor the recorded inputs and reads the record directory alone.
   `--check` also verifies an add8 pair record (`check_pair_record`).

For both, the record directory is staged beside its destination and appears there only
after the run succeeds, so a failed run can be retried with the same `--record`; an
existing destination is never overwritten. Outside it only the scratch directory is
written. The scratch path may not be the record or inside it, nor contain whitespace
(`klt sta`'s OpenROAD scripts cannot read such a path).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
from itertools import pairwise
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PDK_VARIANT = "ihp-sg13g2"
RTL = ROOT / "rtl/add8.v"
LEGS = {
    "own": {
        "cell_library": "sg13g2_stdcells",
        "corner": "add8_own_tt_1p20v_25c",
        "lib": ROOT / "views/sg13g2_stdcells_add8_own_tt_1p20v_25c.lib",
        "lef": [ROOT / "views/sg13g2_stdcells.lef"],
    },
    "baseline": {
        "cell_library": "sg13g2_stdcell",
        "corner": "add8_baseline_tt_1p20v_25c",
        "lib": ROOT / "views/sg13g2_stdcell_add8_baseline_tt_1p20v_25c.lib",
        "lef": [],
    },
}
#: Own views whose sidecar records the sha256 of the Liberty and LEF.
HASHED_VIEWS = ("ext", "tie")
#: Own views with tables from extracted netlists, against the schematic baseline. Spec 0001
#: asks for both legs at one netlist level, so their thresholds are not spec verdicts.
#: Each value says what the own leg's tables come from.
MIXED_LEVEL_VIEWS = {
    "ext": "The own leg mixes tables from extracted RC netlists and from schematic netlists, and"
           " the baseline is from schematic netlists.",
    "tie": "The own leg is characterized from extracted RC netlists and the baseline from schematic"
           " netlists.",
}
#: The add8 pair with `nor2_1`, `a21oi_1` and `o21ai_1` added to the own leg (issue #540),
#: selected by `--own-view ext`. The baseline leg is the same.
OWN_VIEWS = {
    "base": LEGS["own"],
    "ext": {
        "cell_library": "sg13g2_stdcells",
        "corner": "add8_ext_tt_1p20v_25c",
        "lib": ROOT / "views/sg13g2_stdcells_add8_ext_tt_1p20v_25c.lib",
        "lef": [ROOT / "views/sg13g2_stdcells_add8_ext.lef"],
    },
    #: The 17 tie-column cells, every table from an extracted netlist (issues #546, #564).
    "tie": {
        "cell_library": "sg13g2_stdcells",
        "corner": "add8_tie_tt_1p20v_25c",
        "lib": ROOT / "views/sg13g2_stdcells_add8_tie_tt_1p20v_25c.lib",
        "lef": [ROOT / "views/sg13g2_stdcells_add8_tie.lef"],
    },
}
#: What the "Own-leg cells" section of a record says about each larger view's sources.
OWN_CELLS_NOTES = {
    "ext": "Schematic and extracted tables are mixed, as are layout settings: this is a post-synthesis"
           " figure and does not show the cells place in one row.",
    "tie": "Every table is from a `klt extract --parasitics` netlist of a layout drawn at a 580 nm gate"
           " pitch. This is a post-synthesis figure and does not show the cells place in one row.",
}
#: Identical on both legs. 10 ns virtual clock and 2 ns I/O delays are the stock
#: baseline run's constraints (flow/request-sta.json); the output load is klt's
#: built-in ABC load for `sg13g2_stdcell`; the input transition is a grid point of
#: both Liberty views.
CONSTRAINTS = {
    "clock_port": "clk",
    "clock_period_ns": 10.0,
    "input_delay_ns": 2.0,
    "output_delay_ns": 2.0,
    "input_transition_ns": 0.1,
    "output_load_pf": 0.006,
    "report_path_stages": True,
}
ABC_DELAY_TARGET_PS = 10000
SEED = 1
VECTOR_COUNT = 1000
TARGETS = {"area": 1.00, "energy": 1.00, "delay": 1.10}

#: Configured comparisons. The constraints are the add8 pair's without its clock port.
#: Schema 4 adds the stimulus, the activity and the power of every leg (spec row 11).
#: Schema 3 (rationale and a proof verdict per output, no energy) and schema 2 (issue
#: #518, one aggregate proof per leg) records still verify.
COMPARISON_SCHEMA_VERSION = 4
PROOF_SCHEMA_VERSION = 3
LEGACY_SCHEMA_VERSION = 2
STIMULUS = {"seed": SEED, "vector_count": VECTOR_COUNT}
POWER_COMPONENTS = ("internal", "switching", "leakage", "total")
#: The line of the OpenSTA transcript that `report_power -format json` follows.
POWER_MARKER = "===POWER==="
#: The record-local scope of `--check`, as it is reported.
SCOPES = {
    False: "full: recorded inputs, artifacts and every recomputed figure",
    True: "record-local: config and artifact hashes, saved evidence and recomputed figures; the PDK, "
          "Liberty, LEF and RTL inputs were not read, so cell selection and cell areas are not re-derived",
}
AREA_MODES = ("lef", "liberty")
TIMING_CONSTRAINTS = {
    "clock_period_ns": 10.0,
    "input_delay_ns": 2.0,
    "output_delay_ns": 2.0,
    "input_transition_ns": 0.1,
    "output_load_pf": 0.006,
}
VIRTUAL_CLOCK = "clk"
COMPARISON_SETTINGS = {
    "area_modes": {
        "lef": "macro width x height from the leg's LEF (um2), for ABC's genlib costs and for every "
               "count x area figure; the Liberty `area` is not read",
        "liberty": "the Liberty `area` of each cell, for the same two purposes",
    },
    "selection": "single-output combinational cells (no ff, latch or statetable group) whose output "
                 "`function` is a Boolean expression naming every input pin and nothing else, not "
                 "matched by `exclude_patterns`, not listed in `synth_exclude`, on the leg's "
                 "`allowlist` when it names one, and -- in LEF area mode -- with a LEF macro of "
                 "positive SIZE dimensions",
    "synthesis": "yosys: synth -noabc, then ABC's standard `&nf` mapping script with a 10000 ps delay "
                 "target over a genlib generated from the selected cells (cell area and Liberty "
                 "function, unit pin delay); no driving cell, load, buffering or sizing",
    "proof": "Yosys miter -equiv -make_outputs of the mapped netlist (cells expanded to their "
             "Liberty functions) against the design's RTL, then one sat -prove gold_<output> "
             "gate_<output> per output port of the RTL, a vector port as a whole: the record "
             "names every output's verdict and an unproven output fails the run; the census "
             "rejects any instance outside the selected set and any logic left unmapped",
    "timing": {
        "tool": "openroad -no_init -exit",
        "clock": "one virtual clock with no clock port",
        "report": "report_checks -path_delay max -format json",
        "delay": "worst path: arrival at the output port minus arrival at the input port, so the "
                 "input and output delays are excluded; cross-checked against the slack",
        "parasitics": "none: pin capacitance only, no wire load model, no estimation (pre-route)",
    },
    "energy": {
        "stimulus": "per design, `vector_count` words of Python random.Random(seed).getrandbits over the RTL's "
                    "input ports concatenated in declaration order (first port most significant); every leg "
                    "applies the same ordered vectors",
        "activity": "zero-delay gate-level simulation (Icarus), one vector per cycle: toggles per cycle and "
                    "high-time fraction of every instance pin, functional toggles only (no glitching)",
        "power": "set_power_activity on every instance pin, then report_power in the timing session, under "
                 "the same virtual period, output load and absent parasitics",
        "derivation": "energy_pj = total power in mW x vector_count x clock_period_ns (mW*ns = pJ); total "
                      "power is internal + switching + leakage",
    },
}


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(argv, cwd: Path, log: str | None = None, env: dict | None = None) -> subprocess.CompletedProcess:
    proc = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, check=False,
                          stdin=subprocess.DEVNULL)
    if log:
        (cwd / log).write_text(
            "$ " + " ".join(map(str, argv)) + "\n\n" + proc.stdout + proc.stderr
        )
    if proc.returncode:
        raise SystemExit(f"{argv[0]} exited {proc.returncode}:\n{proc.stdout}{proc.stderr}"[:4000])
    return proc


def tool_version(argv: list[str], pattern: str) -> str:
    out = subprocess.run(argv, capture_output=True, text=True, check=False).stdout
    match = re.search(pattern, out)
    if not match:
        raise SystemExit(f"cannot read a version from {argv}: {out[:200]!r}")
    return match[1]


# --- Liberty -------------------------------------------------------------------------------


def _groups(text: str, kind: str):
    pattern = rf"^([ \t]*){kind}\s*\((\w*)\)\s*\{{(.*?)^\1\}}"
    for match in re.finditer(pattern, text, re.MULTILINE | re.DOTALL):
        yield match[2], match[3]


def _attr(text: str, key: str) -> str | None:
    match = re.search(rf'^\s*{key}\s*:\s*"?([^";]+)"?;', text, re.MULTILINE)
    return match[1].strip() if match else None


#: Liberty groups that make a cell sequential; `statetable` is matched by pattern because
#: its parenthesised names are not identifiers.
SEQUENTIAL_GROUPS = ("ff", "latch", "statetable")


def liberty_cells(path: Path) -> dict:
    """Area (None when the Liberty gives none), pins and sequential groups of every cell."""
    cells = {}
    for name, body in _groups(Path(path).read_text(), "cell"):
        pins = {}
        for pin, pin_body in _groups(body, "pin"):
            pins[pin] = {
                "direction": _attr(pin_body, "direction"),
                "function": _attr(pin_body, "function"),
                "capacitance_pf": float(_attr(pin_body, "capacitance") or "nan"),
            }
        area = _attr(body, "area")
        cells[name] = {
            "area_um2": float(area) if area is not None else None,
            "pins": pins,
            "sequential": [g for g in SEQUENTIAL_GROUPS if re.search(rf"^[ \t]*{g}\s*\(", body, re.MULTILINE)],
        }
    return cells


def verilog_function(function: str) -> str:
    """A Liberty `function` as a Verilog expression: Liberty's `*`/`+` are AND/OR, not
    arithmetic, and its postfix `'` becomes a prefixed `!` of the negated operand."""
    text = function
    while "'" in text:
        end = text.index("'")
        start = end - 1
        if text[start] == ")":
            depth = 0
            while True:
                depth += {"(": -1, ")": 1}.get(text[start], 0)
                if depth == 0:
                    break
                start -= 1
        else:
            while start >= 0 and (text[start].isalnum() or text[start] == "_"):
                start -= 1
            start += 1
        text = text[:start] + "!" + text[start:end] + text[end + 1:]
    return text.translate(str.maketrans({"*": "&", "+": "|", "!": "~"}))


#: A Liberty `function` token: a name, a constant `'0'`/`'1'`, a Boolean operator (including the
#: postfix NOT `'`), or any other symbol.
_FUNCTION_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|'[01]'|[&|^!()*+']|\S")
_BOOLEAN_OPERATORS = set("&|^!()*+'")
_CONSTANTS = ("'0'", "'1'")


def function_identifiers(function: str) -> set[str] | None:
    """The names a Liberty `function` reads, or None when it is no Boolean expression:
    a constant or any symbol outside the Boolean operators."""
    names = set()
    for token in _FUNCTION_TOKEN.findall(function):
        if token[0].isalpha() or token[0] == "_":
            names.add(token)
        elif token in _CONSTANTS or token[0] not in _BOOLEAN_OPERATORS:
            return None
    return names


def function_models(cells: dict) -> str:
    """A behavioural Verilog module per cell, its `assign` taken from the Liberty function."""
    lines = ["/* Zero-delay models generated from the Liberty `function` of each cell. */"]
    for name, cell in sorted(cells.items()):
        inputs = [p for p, v in cell["pins"].items() if v["direction"] == "input"]
        outputs = {p: verilog_function(v["function"]) for p, v in cell["pins"].items()
                   if v["direction"] == "output"}
        ports = inputs + list(outputs)
        lines += [
            f"module {name} ({', '.join(ports)});",
            *(f"  input {p};" for p in inputs),
            *(f"  output {p};" for p in outputs),
            *(f"  assign {p} = {f};" for p, f in outputs.items()),
            "endmodule",
        ]
    return "\n".join(lines) + "\n"


def blackbox_declarations(cells: dict) -> str:
    lines = ["/* Blackbox declarations of every cell in the Liberty view. */"]
    for name, cell in sorted(cells.items()):
        ports = list(cell["pins"])
        lines += [
            f"module {name} ({', '.join(ports)});",
            *(f"  {v['direction']} {p};" for p, v in cell["pins"].items()),
            "endmodule",
        ]
    return "\n".join(lines) + "\n"


# --- LEF -----------------------------------------------------------------------------------


def lef_macros(paths: list[Path]) -> dict:
    """Name -> (width, height) in um of every MACRO in the LEF files, from its `SIZE`;
    None for a macro without one. A macro defined twice with different sizes is an error."""
    macros = {}
    for path in paths:
        name, size = None, None
        for line in Path(path).read_text().splitlines():
            line = line.split("#", 1)[0].strip()
            if line.startswith("MACRO "):
                name = line.split()[1]
            elif name and line.startswith("SIZE "):
                match = re.fullmatch(r"SIZE\s+(\d+(?:\.\d+)?)\s+BY\s+(\d+(?:\.\d+)?)\s*;", line)
                if not match:
                    raise SystemExit(f"{path.name}: macro {name} has an unreadable SIZE statement: {line}")
                size = (float(match[1]), float(match[2]))
            elif name and line == f"END {name}":
                if name in macros and macros[name] != size:
                    raise SystemExit(f"{path.name}: macro {name} is defined twice with different sizes")
                macros[name] = size
                name, size = None, None
    return macros


# --- cell selection ------------------------------------------------------------------------


def _cell_problem(name: str, cell: dict, macros: dict | None) -> str | None:
    """Why a cell cannot be mapped, or None. The first failing rule is the reason."""
    if cell["sequential"]:
        return cell["sequential"][0]
    pins = cell["pins"]
    if any(v["direction"] not in ("input", "output") for v in pins.values()):
        return "inout_pin"
    outputs = [p for p, v in pins.items() if v["direction"] == "output"]
    if len(outputs) != 1:
        return "not_single_output"
    function = pins[outputs[0]]["function"]
    if not function:
        return "no_output_function"
    names = function_identifiers(function)
    if names is None:
        return "not_boolean_function"
    if names != {p for p, v in pins.items() if v["direction"] == "input"}:
        return "function_not_of_all_inputs"
    if macros is not None:
        if name not in macros:
            return "no_lef_macro"
        if not macros[name] or min(macros[name]) <= 0:
            return "macro_without_size"
    return None


def select_cells(cells: dict, macros: dict | None = None, exclude_patterns=(), synth_exclude=(),
                 allowlist=None) -> tuple[list[str], dict[str, str]]:
    """Split a Liberty's cells into the eligible mapping set and every other cell with its reason.

    Eligible: not named by `exclude_patterns` (regular expressions) nor listed in
    `synth_exclude`, and free of a `_cell_problem`; an `allowlist` further restricts the set.
    `macros` is the LEF macro table in LEF area mode and None in Liberty area mode.
    """
    if allowlist is not None and set(allowlist) - set(cells):
        raise SystemExit(f"allowlist names cells outside the Liberty: {', '.join(sorted(set(allowlist) - set(cells)))}")
    try:
        patterns = [re.compile(p) for p in exclude_patterns]
    except re.error as error:
        raise SystemExit(f"exclude_patterns: {error}")
    eligible, excluded = [], {}
    for name in sorted(cells):
        cell = cells[name]
        if any(p.search(name) for p in patterns):
            excluded[name] = "name_pattern"
            continue
        if name in synth_exclude:
            excluded[name] = "synth_exclude"
            continue
        problem = _cell_problem(name, cell, macros)
        if problem is None and allowlist is not None and name not in allowlist:
            problem = "not_in_allowlist"
        if problem is None and macros is None and cell["area_um2"] is None:
            problem = "no_liberty_area"
        if problem:
            excluded[name] = problem
        else:
            eligible.append(name)
    return eligible, excluded


def cell_areas(eligible: list[str], cells: dict, macros: dict | None, area_mode: str) -> dict[str, float]:
    """The area every count x area figure of a leg uses: LEF macro width x height, or Liberty `area`.

    A selected cell without a usable figure is an error, never a silent zero."""
    if area_mode == "lef":
        for name in eligible:
            if not macros.get(name) or min(macros[name]) <= 0:
                raise SystemExit(f"selected cell {name} has no usable LEF macro dimensions")
        return {n: round(macros[n][0] * macros[n][1], 6) for n in eligible}
    return {n: cells[n]["area_um2"] for n in eligible}


# --- synthesis -----------------------------------------------------------------------------


#: Entries ABC's `&nf` needs to run at all (it segfaults on a genlib without constant and
#: buffer gates). They are no cell of either library, so a netlist that instantiated one
#: would fail the census.
ABC_PLACEHOLDERS = (
    "GATE ABC_ZERO 1 Y=CONST0;",
    "GATE ABC_ONE 1 Y=CONST1;",
    "GATE ABC_BUF 1000 Y=A; PIN * NONINV 1 999 100 0 100 0",
)


def genlib(cells: dict, areas: dict | None = None) -> str:
    """ABC gate library of a Liberty's cells: each cell's area and function, unit pin delay.

    `areas` overrides the cells' Liberty area (LEF area mode)."""
    lines = list(ABC_PLACEHOLDERS)
    for name, cell in sorted(cells.items()):
        outputs = [(p, v["function"]) for p, v in cell["pins"].items() if v["direction"] == "output"]
        if len(outputs) != 1:
            raise SystemExit(f"{name}: only single-output cells can be mapped")
        area = cells[name]["area_um2"] if areas is None else areas[name]
        if area is None:
            raise SystemExit(f"{name}: the Liberty gives no area; run in LEF area mode")
        pin, function = outputs[0]
        lines.append(f"GATE {name} {area} {pin}={function}; PIN * UNKNOWN 1 999 1 0 1 0")
    return "\n".join(lines) + "\n"


def synthesize(cells: dict, work: Path, top: str = "add8", rtl: Path = RTL, areas: dict | None = None) -> Path:
    """Map the RTL of `top` onto one Liberty's cells; the script is the same on every leg.

    ABC's `read_lib` refuses a Liberty with fewer than three cell classes (the own
    view has two), so no leg is liberty-mapped: each uses a gate library generated from
    its Liberty, with unit pin delays, no driving cell, no output load, and no
    buffering or sizing.
    """
    (work / "cells.genlib").write_text(genlib(cells, areas))
    script = "\n".join([
        f"read_verilog {top}_rtl.v",
        f"hierarchy -check -top {top}",
        f"synth -top {top} -noabc",
        f"abc -genlib cells.genlib -D {ABC_DELAY_TARGET_PS}",
        "opt_clean -purge",
        "stat",
        f"write_verilog -noattr {top}.v",
        "",
    ])
    shutil.copyfile(rtl, work / f"{top}_rtl.v")
    (work / "synthesize.ys").write_text(script)
    # Yosys hands ABC its temporary directory, under $TMPDIR, unquoted: a space there breaks
    # the script. "." is this leg's work directory, whatever the caller's TMPDIR is.
    run(["yosys", "-q", "-l", "yosys.log", "synthesize.ys"], work, env={**os.environ, "TMPDIR": "."})
    return work / f"{top}.v"


# --- census and proof ----------------------------------------------------------------------


#: A netlist statement no mapped netlist has: an `assign` of an expression (logic ABC left
#: unmapped) or a behavioural block.
_UNMAPPED = re.compile(r"^\s*(always\b|initial\b|assign\b[^;]*=[^;]*[&|^~!?+])", re.MULTILINE)
#: A cell instance: `type name (` at the head of a port list, with or without the ports on the line.
_INSTANCE = re.compile(r"^\s*(?!module\b)(\w+)\s+\S+\s*\(", re.MULTILINE)
#: A simple identifier, or an escaped one: a backslash, then anything up to the whitespace that ends it.
_PORT_NAME = r"(?:\\(\S+)\s+|([A-Za-z_][\w$]*)\s*)"
#: An output port declaration of a netlist Yosys wrote: `output [7:0] p;`, `output z;`.
_OUTPUT_PORT = re.compile(r"^\s*output\s+(?:wire\s+|reg\s+)?(?:signed\s+)?(?:\[[^\]]*\]\s*)?" + _PORT_NAME + ";",
                          re.MULTILINE)


#: `_INSTANCE` with the instance name, and an input port declaration of a netlist Yosys wrote.
_NAMED_INSTANCE = re.compile(r"^\s*(?!module\b)(\w+)\s+(\S+)\s*\(", re.MULTILINE)
#: Bounds may be negative and run in either direction.
_INPUT_PORT = re.compile(r"^\s*input\s+(?:wire\s+)?(?:signed\s+)?(?:\[\s*(-?\d+)\s*:\s*(-?\d+)\s*\]\s*)?" + _PORT_NAME + ";",
                         re.MULTILINE)
#: The head of the module port list of a netlist Yosys wrote, and one name of that list.
_MODULE_HEAD = re.compile(r"^\s*module\s+(?:\\\S+\s+|[A-Za-z_][\w$]*\s*)\(\s*", re.MULTILINE)
_LISTED_PORT = re.compile(_PORT_NAME + r"(,\s*|\))")


def netlist_census(netlist: Path, selected, scope: str = "its Liberty") -> dict[str, int]:
    """Instance count per cell type of a netlist read as text; fails on logic left unmapped
    (an `assign` of an expression, an `always` block) and on any instance outside `selected`."""
    text = netlist.read_text()
    if _UNMAPPED.search(text):
        raise SystemExit(f"{netlist.name} holds unmapped logic (an assign of an expression or a behavioural block)")
    counts = {}
    for cell in _INSTANCE.findall(text):
        counts[cell] = counts.get(cell, 0) + 1
    unknown = sorted(set(counts) - set(selected))
    if unknown:
        raise SystemExit(f"{netlist.name} instantiates cells outside {scope}: {', '.join(unknown)}")
    return dict(sorted(counts.items()))


def netlist_pins(netlist: str, functions: str) -> set[str]:
    """Every `instance/PIN` of a netlist read as text, the pins of each cell taken from the
    module headers of `cells_func.v`."""
    pins = {name: [p.strip() for p in ports.split(",")]
            for name, ports in re.findall(r"^module (\w+) \(([^)]*)\);", functions, re.MULTILINE)}
    return {f"{instance}/{pin}" for cell, instance in _NAMED_INSTANCE.findall(netlist) for pin in pins[cell]}


def netlist_inputs(text: str) -> dict[str, int]:
    """The input ports a netlist declares and their widths, read as text, in the order of its
    module port list: that order decides which vector bits drive which port."""
    widths = {escaped or simple: abs(int(msb or 0) - int(lsb or 0)) + 1
              for msb, lsb, escaped, simple in _INPUT_PORT.findall(text)}
    ordered = {name: widths[name] for name in netlist_port_order(text) if name in widths}
    if len(ordered) != len(widths):
        raise ValueError("the netlist declares an input that its module port list does not name")
    return ordered


def netlist_port_order(text: str) -> list[str]:
    """The names in the module port list of a netlist, in order."""
    head = _MODULE_HEAD.search(text)
    names, position, separator = [], head.end() if head else 0, ""
    while head and not separator.startswith(")"):
        port = _LISTED_PORT.match(text, position)
        if not port:
            break
        names.append(port[1] or port[2])
        position, separator = port.end(), port[3]
    if not separator.startswith(")"):
        raise ValueError("the netlist's module port list is unreadable")
    return names


def netlist_outputs(text: str) -> set[str]:
    """The output ports a netlist declares, read as text."""
    return {escaped or simple for escaped, simple in _OUTPUT_PORT.findall(text)}


def netlist_cells(netlist: Path, cells: dict, work: Path, top: str = "add8",
                  scope: str = "its Liberty") -> dict[str, int]:
    """Instance count per cell type, read back by Yosys with `cells` declared from the Liberty.

    `netlist` is named relative to `work`: a Yosys command splits on whitespace. The text
    census runs first, so an instance outside `cells` is rejected before any tool runs.
    """
    counted = netlist_census(work / netlist.name, cells, scope)
    (work / "cells_blackbox.v").write_text(blackbox_declarations(cells))
    run(["yosys", "-q", "-p", f"read_verilog cells_blackbox.v {netlist.name}; hierarchy -top {top}; "
                              "tee -o stat.json stat -json"], work)
    by_type = json.loads((work / "stat.json").read_text())["modules"][f"\\{top}"]["num_cells_by_type"]
    counts = {cell.lstrip("\\"): n for cell, n in by_type.items()}
    unknown = sorted(set(counts) - set(cells))
    if unknown:
        raise SystemExit(f"{netlist.name} instantiates cells outside {scope}: {', '.join(unknown)}")
    if counts != counted:
        raise SystemExit(f"{netlist.name}: Yosys counts {counts} but the netlist text reads {counted}")
    return counts


def miter_script(netlist: str, top: str, *proof: str) -> str:
    """The Yosys script that mitres the mapped netlist (cells expanded to their Liberty
    functions by `cells_func.v`) against the RTL (`<top>_rtl.v`) as `gold` and `gate`, then
    runs `proof` on the miter. Both files are read from the script's directory."""
    return "\n".join([
        "read_verilog cells_func.v",
        f"read_verilog {netlist}",
        f"hierarchy -top {top}",
        "flatten",
        "proc",
        "opt_clean",
        f"rename {top} gate",
        f"read_verilog {top}_rtl.v",
        "proc",
        "techmap",
        "opt_clean",
        f"rename {top} gold",
        *proof,
        "",
    ])


def prove_equivalent(netlist: Path, cells: dict, work: Path, top: str = "add8", rtl: Path = RTL) -> str:
    """Mitre the mapped netlist (cells expanded to their Liberty functions) against the RTL."""
    (work / "cells_func.v").write_text(function_models(cells))
    shutil.copyfile(rtl, work / f"{top}_rtl.v")
    script = miter_script(netlist.name, top,
                          "miter -equiv -flatten -make_assert gold gate miter",
                          "sat -verify -prove-asserts -show-ports miter")
    (work / "equiv.ys").write_text(script)
    try:
        run(["yosys", "-q", "-l", "equiv.log", "equiv.ys"], work)
    except SystemExit as error:
        log = work / "equiv.log"
        if not log.is_file() or proof_succeeded(log):
            raise
        raise SystemExit(f"miter proof of {netlist.name} against the RTL did not succeed ({error})") from None
    if not proof_succeeded(work / "equiv.log"):
        raise SystemExit(f"miter proof of {netlist.name} against the RTL did not succeed")
    return "equivalent"


def proof_succeeded(log: Path) -> bool:
    """The proof log holds SAT's success line and no FAIL."""
    text = log.read_text()
    return "SAT proof finished - no model found: SUCCESS!" in text and "FAIL" not in text


#: The miter of the per-output proofs: every output of the design is a pair of its ports,
#: `gold_<output>` and `gate_<output>`, which `select -list` prints one per line.
_OUTPUT_MITER = "miter -equiv -flatten -make_outputs gold gate miter"
_LIST_OUTPUTS = "select -list miter/o:*"
_MITER_OUTPUT = re.compile(r"^miter/gold_(\w+)$", re.MULTILINE)
#: One proof's segment of the log opens at its marker and closes at the next.
_PROOF_MARKER = re.compile(r"^=== PROOF (\S+) ===$", re.MULTILINE)
_SAT_SUCCESS = "SAT proof finished - no model found: SUCCESS!"
_SAT_FAIL = "SAT proof finished - model found: FAIL!"


def proof_lines(outputs: list[str]) -> list[str]:
    """The script lines proving each output in turn, a marker naming the output before its proof."""
    return [line for y in outputs
            for line in (f"log === PROOF {y} ===", f"sat -prove gold_{y} gate_{y} -show-ports miter")]


def rtl_ports(top: str, work: Path) -> dict:
    """The ports of `<top>_rtl.v` in `work` as Yosys reads them, in declaration order, under
    their logical names."""
    run(["yosys", "-q", "-p", f"read_verilog {top}_rtl.v; hierarchy -check -top {top}; proc; "
                              f"write_json {top}_ports.json"], work)
    ports = json.loads((work / f"{top}_ports.json").read_text())["modules"][top]["ports"]
    # write_json keeps the escaping backslash of a name that starts with `$`, `\` or a digit.
    return {name.removeprefix("\\"): port for name, port in ports.items()}


def output_ports(top: str, work: Path) -> list[str]:
    """The output port names of `<top>_rtl.v` in `work`, in declaration order."""
    return [name for name, port in rtl_ports(top, work).items() if port["direction"] == "output"]


def prove_outputs(netlist: Path, cells: dict, work: Path, top: str, rtl: Path) -> dict:
    """Prove the mapped netlist (cells expanded to their Liberty functions) equivalent to
    the RTL, output by output: one SAT proof per output port of the RTL, a vector port as
    a whole, each between a marker naming the output in `equiv.log`.

    Returns `{"verdict": "equivalent", "outputs": {output: "proven"}}`. An unproven output
    fails, naming it; its counterexample is in the log. The proofs run without `-verify`,
    so a failed one does not stop Yosys and one run reports every output.
    """
    (work / "cells_func.v").write_text(function_models(cells))
    shutil.copyfile(rtl, work / f"{top}_rtl.v")
    outputs = output_ports(top, work)
    if not outputs:
        raise SystemExit(f"{top}: the RTL declares no output to prove")
    script = miter_script(netlist.name, top, _OUTPUT_MITER, _LIST_OUTPUTS, *proof_lines(outputs))
    (work / "equiv.ys").write_text(script)
    try:
        run(["yosys", "-q", "-l", "equiv.log", "equiv.ys"], work)
    except SystemExit as error:
        raise SystemExit(f"miter proof of {netlist.name} against the RTL did not run ({error})") from None
    log = (work / "equiv.log").read_text()
    if miter_outputs(log) != set(outputs):
        raise SystemExit(f"miter of {netlist.name}: its gold outputs {', '.join(sorted(miter_outputs(log)))} "
                         f"are not the RTL's {', '.join(outputs)}")
    verdicts = proof_verdicts(log)
    unproven = [y for y in outputs if verdicts.get(y) != "proven"]
    if unproven:
        raise SystemExit(f"{netlist.name} is not equivalent to the RTL: unproven output "
                         f"{', '.join(unproven)} (counterexamples in equiv.log)")
    return {"verdict": "equivalent", "outputs": verdicts}


def miter_outputs(log: str) -> set[str]:
    """The gold outputs that `select -list miter/o:*` printed into a proof log."""
    return set(_MITER_OUTPUT.findall(log))


def proof_verdicts(log: str) -> dict[str, str]:
    """The verdict of every per-output proof in a proof log, in script order: the output its
    `=== PROOF <output> ===` marker names, `proven` when SAT found no counterexample and
    `unproven` when it found one. A segment that constrains another output than its marker
    names, or that holds no SAT verdict, is not evidence: ValueError."""
    markers = list(_PROOF_MARKER.finditer(log))
    verdicts = {}
    for n, marker in enumerate(markers):
        segment = log[marker.end():markers[n + 1].start() if n + 1 < len(markers) else len(log)]
        output = marker[1]
        if f"Import proof-constraint: \\gold_{output} = \\gate_{output}" not in segment:
            raise ValueError(f"the proof segment of {output} constrains another output")
        if _SAT_SUCCESS in segment and "FAIL" not in segment:
            verdicts[output] = "proven"
        elif _SAT_FAIL in segment:
            verdicts[output] = "unproven"
        else:
            raise ValueError(f"the proof segment of {output} holds no SAT verdict")
    return verdicts


# --- PDK install ----------------------------------------------------------------------------


def installed_pdk(work: Path) -> Path:
    """The klt-resolved IHP-Open-PDK install, whose technology LEF both legs read."""
    found = json.loads(run(["klt", "pdk", "find", "--pdk", PDK_VARIANT, "--format", "json"], work).stdout)
    return Path(found["root"]) / PDK_VARIANT


def installed_version(variant_dir: Path) -> str | None:
    """The version stamp an installed variant carries: the artifact store's, else the fetched release's."""
    store = variant_dir / ".pdk-store.json"
    if store.is_file():
        return json.loads(store.read_text()).get("version")
    fetched = variant_dir / ".fetched-version"
    if fetched.is_file():
        return fetched.read_text().strip()
    return None


def _stamp(version: str | None) -> str | None:
    """A version stamp without klt's install-source prefix (`store:`, `fetched:`)."""
    return version.split(":", 1)[1] if version and ":" in version else version


def find_pdk(pdk: dict, work: Path) -> Path:
    """The installed directory of a PDK variant.

    It is `root` (default `$PDK_ROOT/<variant>`); when that is unset or missing, klt's
    resolver names it.
    """
    variant = pdk["variant"]
    installed = Path(os.path.expandvars(pdk.get("root") or f"$PDK_ROOT/{variant}"))
    found = None
    if "$" in str(installed) or not installed.is_dir():
        found = json.loads(run(["klt", "pdk", "find", "--pdk", variant, "--format", "json"], work).stdout)
        installed = Path(found["root"]) / found["variant"]
    if not installed.is_dir():
        raise SystemExit(f"PDK variant {variant} is not installed under {found['root']}")
    return installed


def pdk_version(installed: Path, work: Path, variant: str) -> str | None:
    """The version stamp of an installed variant: its own files', else klt's."""
    return _stamp(installed_version(installed)) or _stamp(
        json.loads(run(["klt", "pdk", "find", "--pdk", variant, "--format", "json"], work).stdout)
        .get("install", {}).get("version"))


def check_pdk_pin(version: str | None, pin) -> None:
    """A configured commit is required: an install whose stamp cannot be read, or differs
    from the pin, is rejected."""
    if pin is None:
        return
    if version is None:
        raise SystemExit(f"its installed commit cannot be verified (no version stamp), but commit {pin} is required")
    if not version.startswith(str(pin)):
        raise SystemExit(f"installed {version} is not the required commit {pin}")


def resolve_pdk(pdk: dict, work: Path) -> dict:
    """The configured PDK variant: its install directory, version stamp and input files,
    with the commit pin enforced."""
    variant = pdk["variant"]
    installed = find_pdk(pdk, work)
    version = pdk_version(installed, work, variant)
    try:
        check_pdk_pin(version, pdk.get("commit"))
    except SystemExit as error:
        raise SystemExit(f"PDK {variant}: {error}")
    resolved = {"variant": variant, "version": version, "commit": pdk.get("commit"), "installed": installed}
    for key in ("baseline_liberty", "cell_lef", "tech_lef", "synth_exclude"):
        if pdk.get(key) is None:
            resolved[key] = None
            continue
        path = installed / pdk[key]
        if not path.is_file():
            raise SystemExit(f"PDK {variant}: {key} {pdk[key]} is not a file under the variant")
        resolved[key] = path
    for key in ("baseline_liberty", "cell_lef"):
        if resolved[key] is None:
            raise SystemExit(f"PDK {variant}: {key} is required")
    return resolved


# --- clockless timing ----------------------------------------------------------------------


def sta_script(liberty: str, lefs: list[str], netlist: str, top: str, constraints: dict,
               activity: dict | None = None) -> str:
    """The OpenSTA session of a clockless netlist: one virtual clock, no clock port.

    The same I/O delays, input transition, output load and absent parasitics on every leg
    of a comparison. File names are relative to the session directory. With `activity`, every
    listed pin is annotated and the session also reports power.
    """
    c = constraints
    return "\n".join([
        f"read_liberty {liberty}",
        *(f"read_lef {lef}" for lef in lefs),
        f"read_verilog {netlist}",
        f"link_design {top}",
        "set_cmd_units -time ns -capacitance pF",
        f"create_clock -name {VIRTUAL_CLOCK} -period {c['clock_period_ns']}",
        f"set_input_delay {c['input_delay_ns']} -clock {VIRTUAL_CLOCK} [all_inputs]",
        f"set_output_delay {c['output_delay_ns']} -clock {VIRTUAL_CLOCK} [all_outputs]",
        f"set_input_transition {c['input_transition_ns']} [all_inputs]",
        f"set_load {c['output_load_pf']} [all_outputs]",
        "report_checks -path_delay max -group_path_count 1 -endpoint_path_count 1 -format json -digits 9",
        *([] if activity is None else [
            *(f"set_power_activity -pins [get_pins {{{pin}}}] -activity {a['activity']} -duty {a['duty']}"
              for pin, a in sorted(activity.items())),
            "report_activity_annotation",
            f'puts "{POWER_MARKER}"',
            "report_power -format json -digits 9",
        ]),
        "",
    ])


def sta_clockless(liberty: Path, lefs: list[Path], netlist: Path, top: str, constraints: dict,
                  work: Path, activity: dict | None = None) -> tuple[dict, str]:
    """Time a mapped netlist with `openroad -no_init -exit` under a virtual clock.

    The inputs are copied beside the script and named relatively: the containerised
    `openroad` sees only its invocation directory and $PDK_ROOT, and the recorded script
    names no host path. Returns the `report_checks` JSON and the script.
    """
    session = work / "sta"
    session.mkdir()
    lef_copies = [f"{i}_{path.name}" for i, path in enumerate(lefs)]
    for source, name in [(liberty, liberty.name), *zip(lefs, lef_copies), (netlist, netlist.name)]:
        shutil.copyfile(source, session / name)
    script = sta_script(liberty.name, lef_copies, netlist.name, top, constraints, activity)
    (session / "sta.tcl").write_text(script)
    proc = run(["openroad", "-no_init", "-exit", "sta.tcl"], session, "openroad.log")
    shutil.copyfile(session / "openroad.log", work / "openroad.log")
    shutil.rmtree(session)
    return report_json(proc.stdout), script


def report_json(stdout: str) -> dict:
    """The `report_checks -format json` document in an OpenROAD transcript."""
    start = stdout.find('{"checks"')
    if start < 0:
        raise SystemExit("OpenROAD printed no report_checks JSON")
    try:
        report, _ = json.JSONDecoder().raw_decode(stdout, start)
    except ValueError as error:
        raise SystemExit(f"OpenROAD's report_checks JSON is unreadable: {error}")
    if not report["checks"]:
        raise SystemExit("report_checks found no timed path")
    return report


def half_ulp_ns(seconds: float) -> float:
    """The most a time in OpenROAD's JSON (four significant digits, in s) was rounded by, in ns."""
    if not seconds:
        return 0.0
    exponent = int(f"{seconds:.3e}".partition("e")[2])
    return 0.5 * 10.0 ** (exponent - 3) * 1e9


def worst_path(report: dict, constraints: dict) -> dict:
    """The worst (least-slack) max path of a `report_checks` JSON: data delay in ns.

    The delay is the arrival at the output port minus the arrival at the input port, so
    the I/O delays are excluded; it must agree with the slack-derived value to within
    the rounding of the two arrivals and the slack it is compared from.
    """
    path = min((p for p in report["checks"] if p["path_type"] == "max"), key=lambda p: p["slack"])
    stages = path["source_path"]
    if stages[0]["instance"] or stages[-1]["instance"]:
        raise SystemExit(f"the worst path {path['startpoint']} -> {path['endpoint']} does not run port to port")
    c = constraints
    arrival = stages[-1]["arrival"] * 1e9
    delay = arrival - stages[0]["arrival"] * 1e9
    slack = path["slack"] * 1e9
    derived = c["clock_period_ns"] - c["output_delay_ns"] - slack - c["input_delay_ns"]
    reported = (stages[0]["arrival"], stages[-1]["arrival"], path["slack"])
    # 1e-6 ns absorbs binary floating point; it is far below any rounding step here.
    if abs(derived - delay) > sum(map(half_ulp_ns, reported)) + 1e-6:
        raise SystemExit(f"path delay {delay} disagrees with slack-derived {derived}")
    return {
        "startpoint": path["startpoint"],
        "endpoint": path["endpoint"],
        "slack_ns": round(slack, 6),
        "arrival_ns": round(arrival, 6),
        "data_path_delay_ns": round(delay, 6),
        "cells_on_path": (len(stages) - 2) // 2,
    }


def power_report(transcript: str, annotated: int) -> dict:
    """The `report_power -format json` document of a transcript, in W, after checking that
    OpenSTA annotated exactly `annotated` pins."""
    count = re.search(r"^input\s+(\d+)\s*$", transcript, re.MULTILINE)
    if not count or int(count[1]) != annotated or "STA-0363" in transcript:
        raise SystemExit(f"OpenSTA did not annotate the activity of exactly {annotated} pins")
    start = transcript.find("{", transcript.find(POWER_MARKER))
    if POWER_MARKER not in transcript or start < 0:
        raise SystemExit("OpenROAD printed no report_power JSON")
    try:
        return json.JSONDecoder().raw_decode(transcript, start)[0]
    except ValueError as error:
        raise SystemExit(f"OpenROAD's report_power JSON is unreadable: {error}")


def leg_energy(report: dict, vector_count: int, period_ns: float) -> dict:
    """Power in mW and total energy in pJ over the vectors, from a `report_power` JSON in W."""
    power = {k: round(report["Total"][k] * 1e3, 12) for k in POWER_COMPONENTS}
    parts = power["internal"] + power["switching"] + power["leakage"]
    # 1e-6 relative: the report rounds each component to ten significant digits.
    if min(power.values()) < 0 or not abs(parts - power["total"]) <= 1e-6 * power["total"]:
        raise SystemExit(f"total power {power['total']} mW is not internal + switching + leakage")
    for k in POWER_COMPONENTS:
        grouped = sum(group[k] for name, group in report.items() if name != "Total")
        if not abs(grouped - report["Total"][k]) <= 1e-6 * report["Total"][k]:
            raise SystemExit(f"total {k} power is not the sum of the reported groups")
    return {"power_mw": power, "energy_pj": round(power["total"] * vector_count * period_ns, 6)}


# --- stimulus and activity of a comparison --------------------------------------------------


def stimulus_vectors(inputs: list[dict], seed: int, vector_count: int) -> str:
    """One hex word per vector: all input ports concatenated, the first port most significant."""
    width = sum(port["width"] for port in inputs)
    if not width:
        raise SystemExit("the design has no input to stimulate")
    rng = random.Random(seed)
    return "".join(f"{rng.getrandbits(width):0{(width + 3) // 4}x}\n" for _ in range(vector_count))


#: IEEE 1800-2012 reserved words: the simulation runs under `-g2012`, so a module or port of
#: such a name is written as its escaped identifier.
_KEYWORDS = frozenset("""
accept_on alias always always_comb always_ff always_latch and assert assign assume automatic before begin bind bins
binsof bit break buf bufif0 bufif1 byte case casex casez cell chandle checker class clocking cmos config const
constraint context continue cover covergroup coverpoint cross deassign default defparam design disable dist do edge
else end endcase endchecker endclass endclocking endconfig endfunction endgenerate endgroup endinterface endmodule
endpackage endprimitive endprogram endproperty endsequence endspecify endtable endtask enum event eventually expect
export extends extern final first_match for force foreach forever fork forkjoin function generate genvar global
highz0 highz1 if iff ifnone ignore_bins illegal_bins implements implies import incdir include initial inout input
inside instance int integer interconnect interface intersect join join_any join_none large let liblist library local
localparam logic longint macromodule matches medium modport module nand negedge nettype new nexttime nmos nor
noshowcancelled not notif0 notif1 null or output package packed parameter pmos posedge primitive priority program
property protected pull0 pull1 pulldown pullup pulsestyle_ondetect pulsestyle_onevent pure rand randc randcase
randsequence rcmos real realtime ref reg reject_on release repeat restrict return rnmos rpmos rtran rtranif0 rtranif1
s_always s_eventually s_nexttime s_until s_until_with scalared sequence shortint shortreal showcancelled signed small
soft solve specify specparam static string strong strong0 strong1 struct super supply0 supply1 sync_accept_on
sync_reject_on table tagged task this throughout time timeprecision timeunit tran tranif0 tranif1 tri tri0 tri1 triand
trior trireg type typedef union unique unique0 unsigned until until_with untyped use uwire var vectored virtual void
wait wait_order wand weak weak0 weak1 while wildcard wire with within wor xnor xor
""".split())


def verilog_identifier(name: str) -> str:
    """A module or port name as source text: escaped, ending at its space, unless it is a
    simple identifier and no reserved word."""
    simple = re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", name) and name not in _KEYWORDS
    return name if simple else f"\\{name} "


def testbench_name(top: str) -> str:
    """The testbench's module name and file stem, never the design's own: its netlist is `<top>.v`."""
    return "tb_harness" if top == "tb" else "tb"


def stimulus_testbench(top: str, inputs: list[dict], vector_count: int) -> str:
    """Apply one vector per time unit; the first is applied at t = 0, so toggles cover the
    transitions between consecutive vectors only. The duration of a unit does not matter to
    toggles per cycle or to duty."""
    width = sum(port["width"] for port in inputs)
    connections, msb = [], width - 1
    for port in inputs:
        name = verilog_identifier(port["name"])
        connections.append(f".{name}(stim[{msb}:{msb - port['width'] + 1}])")
        msb -= port["width"]
    harness = testbench_name(top)
    return f"""`timescale 1ns/1ns
module {harness};
  reg [{width - 1}:0] stim;
  {verilog_identifier(top)} dut ({", ".join(connections)});
  integer fd, n;
  initial begin
    fd = $fopen("vectors.txt", "r");
    $dumpfile("tb.vcd");
    $dumpvars(0, {harness});
    repeat ({vector_count}) begin
      n = $fscanf(fd, "%h\\n", stim);
      if (n != 1) begin $display("vector read failed"); $finish; end
      #1 ;
    end
    $display("VECTORS_APPLIED %0d", {vector_count});
    $finish;
  end
endmodule
"""


def simulate_activity(netlist: Path, work: Path, vectors: Path, top: str, inputs: list[dict],
                      vector_count: int) -> dict[str, dict]:
    """Activity and duty of every instance pin of a mapped netlist (`cells_func.v` in `work`)."""
    shutil.copyfile(vectors, work / "vectors.txt")
    testbench = f"{testbench_name(top)}.v"
    (work / testbench).write_text(stimulus_testbench(top, inputs, vector_count))
    run(["iverilog", "-g2012", "-o", "sim.vvp", testbench, netlist.name, "cells_func.v"], work, "iverilog.log")
    run(["vvp", "sim.vvp"], work, "vvp.log")
    if f"VECTORS_APPLIED {vector_count}" not in (work / "vvp.log").read_text():
        raise SystemExit("gate-level simulation did not apply every vector")
    measured = vcd_activity(work / "tb.vcd", 1, vector_count, testbench_name(top))
    pins = netlist_pins((work / netlist.name).read_text(), (work / "cells_func.v").read_text())
    if set(measured) != pins:
        raise SystemExit(f"{netlist.name}: the simulation measured {len(measured)} pins, the netlist has {len(pins)}")
    return {pin: {"toggles": a["toggles"], "activity": round(a["activity"], 9), "duty": round(a["duty"], 9)}
            for pin, a in sorted(measured.items())}


# --- configured comparisons (issue #518) ---------------------------------------------------


def load_config(path: Path) -> dict:
    """Read and validate a comparison configuration (flow/README.md, "Configured comparisons")."""
    try:
        config = json.loads(Path(path).read_text())
    except ValueError as error:
        raise SystemExit(f"{path}: not JSON: {error}")
    if not isinstance(config, dict):
        raise SystemExit(f"{path}: the configuration must be a JSON object")
    problems = []
    project = project_root(path)
    designs = config.get("designs")
    if not isinstance(designs, list) or not designs:
        problems.append("designs must be a non-empty list of RTL paths or {rtl, top, why} objects")
        designs = []
    specs = []
    for design in designs:
        if isinstance(design, str) and design:
            specs.append(design_spec(design))
            continue
        spec = tuple(design.get(k) for k in DESIGN_KEYS) if isinstance(design, dict) else None
        if (not spec or set(design) != set(DESIGN_KEYS)
                or not all(isinstance(v, str) and v.strip() for v in spec)):
            problems.append(f"design {design!r}: an object names rtl, top and why, each a non-empty string, "
                            "and nothing else; a string is an RTL path whose file stem is the top")
            continue
        if not _IDENTIFIER.fullmatch(design["top"]):
            problems.append(f"design {design['rtl']}: top {design['top']!r} is not a Verilog identifier")
        elif len(design["why"].strip().splitlines()) > 1:
            problems.append(f"design {design['rtl']}: why must be one line")
        else:
            specs.append(spec)
    for rtl, top, _ in specs:
        file = _read(rtl, project)
        if not file.is_file():
            problems.append(f"design {rtl} is not a file")
        elif not re.search(rf"^\s*module\s+{re.escape(top)}\b", file.read_text(), re.MULTILINE):
            problems.append(f"design {rtl} declares no module {top}"
                            + (" (the top is the file stem)" if top == Path(rtl).stem else " (the configured top)"))
    tops = [top for _, top, _ in specs]
    problems += [f"two designs share the top name {t}" for t in sorted(set(tops)) if tops.count(t) > 1]
    legs = config.get("legs")
    if not isinstance(legs, dict) or not legs or not all(isinstance(l, dict) for l in legs.values()):
        problems.append("legs must be a non-empty object of named legs")
        legs = {}
    for name, leg in legs.items():
        if not name or any(c.isspace() or c == "/" for c in name):
            problems.append(f"leg name {name!r} must not be empty or contain whitespace or a slash")
        if ("library" in leg) == ("liberty" in leg):
            problems.append(f"leg {name}: name exactly one of library (the PDK's) or liberty (a local library)")
        elif leg.get("library", "pdk") != "pdk":
            problems.append(f"leg {name}: library must be \"pdk\"")
        for key in ("lef", "exclude_patterns"):
            if key in leg and (not isinstance(leg[key], list) or not all(isinstance(p, str) for p in leg[key])):
                problems.append(f"leg {name}: {key} must be a list of strings")
        if "allowlist" in leg and (not isinstance(leg["allowlist"], list) or not leg["allowlist"]
                                   or not all(isinstance(c, str) for c in leg["allowlist"])):
            problems.append(f"leg {name}: allowlist must be a non-empty list of cell names")
        if "liberty" in leg and not leg.get("lef") and config.get("area_mode", "lef") == "lef":
            problems.append(f"leg {name}: a local library in LEF area mode needs its lef")
    for key in ("comparisons", "exclude_patterns"):
        if not isinstance(config.get(key, []), list):
            problems.append(f"{key} must be a list")
    for pair in config.get("comparisons", []):
        if (not isinstance(pair, list) or len(pair) != 2
                or any(not isinstance(n, str) or n not in legs for n in pair) or pair[0] == pair[1]):
            problems.append(f"comparison {pair!r} must name two distinct legs as [numerator, denominator]")
    control = config.get("control")
    if control is not None and (not isinstance(control, list) or len(control) != 2
                                or any(not isinstance(n, str) or n not in legs for n in control)):
        problems.append("control must name two legs as [leg, its repeat]")
    if config.get("area_mode", "lef") not in AREA_MODES:
        problems.append(f"area_mode must be one of {', '.join(AREA_MODES)}")
    constraints = config.get("constraints", {})
    if (not isinstance(constraints, dict) or set(constraints) - set(TIMING_CONSTRAINTS)
            or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0
                       for v in constraints.values())):
        problems.append(f"constraints may only set {', '.join(TIMING_CONSTRAINTS)}, each to a positive number")
    stimulus = config.get("stimulus", {})
    if (not isinstance(stimulus, dict) or set(stimulus) - set(STIMULUS)
            or not all(type(v) is int for v in stimulus.values())
            or stimulus.get("seed", SEED) < 0 or stimulus.get("vector_count", VECTOR_COUNT) < 2):
        problems.append("stimulus may only set seed (an integer >= 0) and vector_count (an integer >= 2)")
    if not config.get("comparisons"):
        problems.append("comparisons must name at least one [numerator, denominator] pair of legs")
    pdk = config.get("pdk")
    if (not isinstance(pdk, dict) or not isinstance(pdk.get("variant"), str) or not pdk["variant"]
            or pdk.get("baseline_liberty") is None or pdk.get("cell_lef") is None):
        problems.append("pdk must name variant, baseline_liberty and cell_lef")
    else:
        for key in ("commit", "root", "baseline_liberty", "cell_lef", "tech_lef", "synth_exclude"):
            if pdk.get(key) is not None and not isinstance(pdk[key], str):
                problems.append(f"pdk.{key} must be a string or null")
    if problems:
        raise SystemExit(f"{path}:\n  " + "\n  ".join(problems))
    config.setdefault("area_mode", "lef")
    config["constraints"] = {**TIMING_CONSTRAINTS, **config.get("constraints", {})}
    config["stimulus"] = {**STIMULUS, **config.get("stimulus", {})}
    config.setdefault("exclude_patterns", [])
    for leg in legs.values():
        leg.setdefault("lef", [])
        leg.setdefault("exclude_patterns", [])
    return config


#: The keys of a design object: its RTL file, its top module and the reason it is compared.
DESIGN_KEYS = ("rtl", "top", "why")
#: An explicit top module: a Verilog identifier, usable as a directory name and a Yosys argument.
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def design_spec(design) -> tuple[str, str, str | None]:
    """A validated design entry as (RTL path, top module, rationale): a string is the RTL
    path of a design whose top is the file stem, with no rationale; an object names all three.
    The rationale is stripped, so the record publishes it as one line."""
    if isinstance(design, str):
        return design, Path(design).stem, None
    return design["rtl"], design["top"], design["why"].strip()


def project_root(config_path: Path) -> Path:
    """The directory a configuration's relative paths resolve against: the repository root
    for a configuration inside it, else the configuration's own directory, so another
    project runs a pinned copy of this runner on its own checkout without editing it."""
    config_path = Path(config_path).resolve()
    return ROOT if config_path.is_relative_to(ROOT) else config_path.parent


def _read(path, project: Path) -> Path:
    """A configured path: absolute or `$VAR`-expanded, else relative to the project root
    (`project_root`)."""
    resolved = Path(os.path.expandvars(str(path)))
    return resolved if resolved.is_absolute() else Path(project) / resolved


def _relative(path: Path, base: Path) -> str:
    path, base = Path(path), Path(base)
    return str(path.relative_to(base)) if path.is_relative_to(base) else str(path)


def _file_entry(path: Path, where: str, installed: Path, project: Path) -> dict:
    """A recorded input: its sha256 and its path, relative to the installed PDK variant
    (`where` = pdk) or to the project root (`repo`); absolute when under neither."""
    path = Path(path)
    return {"path": _relative(path, installed if where == "pdk" else project), "sha256": sha256(path), "in": where}


def _input_path(entry: dict, installed: Path, project: Path) -> Path:
    return (installed if entry["in"] == "pdk" else Path(project)) / entry["path"]


def comparison_legs(config: dict, pdk: dict, project: Path) -> dict:
    """Every leg's inputs: Liberty, LEF files, `synth_exclude.cells`, allowlist and name patterns,
    each a (path, where) pair; the PDK's own files are where = pdk."""
    legs = {}
    for name, leg in config["legs"].items():
        if "library" in leg:
            liberty, lefs, synth_exclude = (pdk["baseline_liberty"], "pdk"), [(pdk["cell_lef"], "pdk")], (pdk["synth_exclude"], "pdk")
        else:
            liberty = (_read(leg["liberty"], project), "repo")
            lefs = [(_read(p, project), "repo") for p in leg["lef"]]
            synth_exclude = (_read(leg["synth_exclude"], project), "repo") if leg.get("synth_exclude") else None
        tech_lef = ((_read(leg["tech_lef"], project), "repo") if leg.get("tech_lef")
                    else ((pdk["tech_lef"], "pdk") if pdk["tech_lef"] else None))
        for path, _ in [liberty, *lefs, *([synth_exclude] if synth_exclude else []), *([tech_lef] if tech_lef else [])]:
            if not path.is_file():
                raise SystemExit(f"leg {name}: {path} is not a file")
        if "allowlist" in leg:
            unknown = sorted(set(leg["allowlist"]) - set(liberty_cells(liberty[0])))
            if unknown:
                raise SystemExit(f"leg {name}: allowlist names cells outside its Liberty: {', '.join(unknown)}")
        legs[name] = {
            "liberty": liberty,
            "lef": lefs,
            "tech_lef": tech_lef,
            "synth_exclude": synth_exclude,
            "allowlist": list(leg["allowlist"]) if "allowlist" in leg else None,
            "exclude_patterns": [*config["exclude_patterns"], *leg["exclude_patterns"]],
        }
    return legs


def read_synth_exclude(path: Path | None) -> list[str]:
    """The cell names a PDK's `synth_exclude.cells` lists, one per line; `#` comments."""
    if path is None:
        return []
    return [line.split("#", 1)[0].strip() for line in Path(path).read_text().splitlines()
            if line.split("#", 1)[0].strip()]


def run_leg(leg: dict, rtl: Path, top: str, config: dict, work: Path, out: Path, installed: Path,
            project: Path, vectors: Path, inputs: list[dict]) -> dict:
    """One leg on one design: select, map, prove output by output, simulate the stimulus, time and
    measure power; the record files go to `out`."""
    cells = liberty_cells(leg["liberty"][0])
    macros = lef_macros([path for path, _ in leg["lef"]]) if config["area_mode"] == "lef" else None
    exclude = read_synth_exclude(leg["synth_exclude"][0] if leg["synth_exclude"] else None)
    eligible, excluded = select_cells(cells, macros, leg["exclude_patterns"], exclude, leg["allowlist"])
    if not eligible:
        raise SystemExit(f"{top}/{out.name}: no eligible cell is left to map with")
    selected = {n: cells[n] for n in eligible}
    areas = cell_areas(eligible, cells, macros, config["area_mode"])
    selection = {"area_mode": config["area_mode"], "eligible_cells": eligible,
                 "excluded_cells": excluded, "cell_area_um2": areas}
    (out / "selection.json").write_text(json.dumps(selection, indent=1, sort_keys=True) + "\n")
    netlist = synthesize(selected, work, top, rtl, areas)
    for generated in ("cells.genlib", "synthesize.ys", "yosys.log", netlist.name):
        shutil.copyfile(work / generated, out / generated)
    counts = netlist_cells(netlist, selected, work, top, "the selected set")
    equivalence = prove_outputs(netlist, selected, work, top, rtl)
    for generated in ("equiv.ys", "equiv.log", "cells_func.v"):
        shutil.copyfile(work / generated, out / generated)
    lefs = [path for path, _ in ([leg["tech_lef"]] if leg["lef"] and leg["tech_lef"] else []) + leg["lef"]]
    count = config["stimulus"]["vector_count"]
    activity = simulate_activity(netlist, work, vectors, top, inputs, count)
    (out / "activity.json").write_text(json.dumps(activity, indent=1, sort_keys=True) + "\n")
    testbench = f"{testbench_name(top)}.v"
    shutil.copyfile(work / testbench, out / testbench)
    report, script = sta_clockless(leg["liberty"][0], lefs, out / netlist.name, top, config["constraints"], work,
                                   activity)
    (out / "sta.tcl").write_text(script)
    shutil.copyfile(work / "openroad.log", out / "openroad.log")
    (out / "sta.json").write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    power = power_report((out / "openroad.log").read_text(), len(activity))
    (out / "power.json").write_text(json.dumps(power, indent=1, sort_keys=True) + "\n")
    return {
        **leg_energy(power, count, config["constraints"]["clock_period_ns"]),
        "activity_pins": len(activity),
        "activity_toggles": sum(a["toggles"] for a in activity.values()),
        "liberty": _file_entry(*leg["liberty"], installed, project),
        "lef": [_file_entry(path, where, installed, project) for path, where in leg["lef"]],
        "tech_lef": _file_entry(*leg["tech_lef"], installed, project) if lefs and leg["tech_lef"] else None,
        "synth_exclude": _file_entry(*leg["synth_exclude"], installed, project) if leg["synth_exclude"] else None,
        "allowlist": leg["allowlist"],
        "exclude_patterns": leg["exclude_patterns"],
        "eligible_cells": eligible,
        "excluded_cells": excluded,
        "cell_area_um2": areas,
        "netlist": netlist.name,
        "netlist_sha256": sha256(out / netlist.name),
        "instance_count": sum(counts.values()),
        "instance_counts_by_type": counts,
        "area_um2": round(sum(n * areas[t] for t, n in counts.items()), 6),
        "area_by_type_um2": {t: round(n * areas[t], 6) for t, n in counts.items()},
        "equivalence": equivalence,
        "cells_in_selected_set": set(counts) <= set(eligible),
        "worst_path": worst_path(report, config["constraints"]),
        "artifacts": {p.name: sha256(p) for p in sorted(out.iterdir())},
    }


def _ratio(numerator: float, denominator: float, what: str, legs: tuple[str, str]) -> float:
    if denominator == 0:
        raise SystemExit(f"{what} of leg {legs[1]} is zero: no ratio to {legs[0]} can be formed")
    return round(numerator / denominator, 4)


#: The figures a repeated leg must reproduce exactly, besides the worst path's data delay.
CONTROL_FIGURES = ("instance_counts_by_type", "area_by_type_um2", "area_um2")


def _control_figures(first: dict, second: dict) -> list[str]:
    """The figures in which `second` departs from `first`."""
    differences = [k for k in CONTROL_FIGURES if first[k] != second[k]]
    if first["worst_path"]["data_path_delay_ns"] != second["worst_path"]["data_path_delay_ns"]:
        differences.append("data_path_delay_ns")
    differences += [k for k in ("power_mw", "energy_pj") if first.get(k) != second.get(k)]
    return differences


def _leg_ratios(legs: dict, pair: tuple[str, str], energy: bool) -> dict:
    """The numerator/denominator ratios of a pair of legs; energy only where records hold it."""
    a, b = (legs[name] for name in pair)
    ratios = {
        "area": _ratio(a["area_um2"], b["area_um2"], "area", pair),
        "delay": _ratio(a["worst_path"]["data_path_delay_ns"], b["worst_path"]["data_path_delay_ns"], "delay", pair),
    }
    if energy:
        ratios["energy"] = _ratio(a["energy_pj"], b["energy_pj"], "energy", pair)
    return ratios


def run_design(record: Path, scratch: Path, design, config: dict, legs: dict, installed: Path,
               project: Path) -> dict:
    """Every leg on one design, each in its own work and record directory named by the top,
    then the ratios and the control. A control that does not reproduce its leg fails the run."""
    rtl_path, top, why = design_spec(design)
    rtl = _read(rtl_path, project)
    (record / top).mkdir()
    (scratch / top).mkdir(parents=True)
    shutil.copyfile(rtl, scratch / top / f"{top}_rtl.v")
    inputs = [{"name": name, "width": len(port["bits"])}
              for name, port in rtl_ports(top, scratch / top).items() if port["direction"] == "input"]
    vectors = record / top / "vectors.txt"
    vectors.write_text(stimulus_vectors(inputs, **config["stimulus"]))
    stimulus = {**config["stimulus"], "inputs": inputs, "file": vectors.name, "sha256": sha256(vectors)}
    summaries = {}
    for name, leg in legs.items():
        work = scratch / top / name
        work.mkdir(parents=True)
        out = record / top / name
        out.mkdir()
        summaries[name] = run_leg(leg, rtl, top, config, work, out, installed, project, vectors, inputs)
    ratios = {f"{a}/{b}": _leg_ratios(summaries, (a, b), True) for a, b in config["comparisons"]}
    control = None
    if config.get("control"):
        a, b = config["control"]
        first, second = summaries[a], summaries[b]
        differences = _control_figures(first, second)
        if differences:
            raise SystemExit(f"{top}: control leg {b} does not reproduce {a}: {', '.join(differences)} differ")
        control = {
            "legs": [a, b],
            "identical": True,
            "differences": [],
            **{f"{k}_ratio": v for k, v in _leg_ratios(summaries, (a, b), True).items()},
            "netlists_identical": first["netlist_sha256"] == second["netlist_sha256"],
        }
    return {"rtl": _file_entry(rtl, "repo", installed, project), "why": why, "stimulus": stimulus,
            "legs": summaries, "ratios": ratios, "control": control}


def _describe(entry) -> str:
    if not entry:
        return "none"
    return f"`{entry['path']}` ({'in the installed variant' if entry['in'] == 'pdk' else 'in the project'};" \
           f" sha256 `{entry['sha256']}`)"


def _exclusions(excluded: dict[str, str]) -> str:
    reasons = sorted(set(excluded.values()))
    return "; ".join(f"{r}: {', '.join(n for n in excluded if excluded[n] == r)}" for r in reasons) or "none"


def _design(top: str, design: dict) -> str:
    """A design as RECORD.md names it: its top, its RTL and how the top was chosen."""
    stem = Path(design["rtl"]["path"]).stem
    chosen = "top = file stem" if top == stem else f"top `{top}`, not the file stem `{stem}`"
    return f"`{top}` (`{design['rtl']['path']}`, {chosen})" + (f": {design['why']}" if design["why"] else "")


def _equivalence(equivalence: dict) -> str:
    """A leg's proof verdicts, one per output: `equivalent (cout: proven; sum: proven)`."""
    return f"{equivalence['verdict']} (" + "; ".join(f"{o}: {v}" for o, v in equivalence["outputs"].items()) + ")"


def render_comparison(b: dict) -> str:
    """RECORD.md of a comparison: the setup, then every design's legs, ratios and control."""
    s = b["settings"]
    c = s["constraints"]
    pdk = b["pdk"]
    lines = [
        "# Comparative post-synthesis benchmark (issue #518)",
        "",
        "Record written by `flow/benchmark/run_benchmark.py`; `benchmark.json` is the machine-readable",
        "copy of everything below. Tools: " + ", ".join(f"{k} {v}" for k, v in b["tools"].items()) + ".",
        f"Configuration: `{b['config']['path']}` (sha256 `{b['config']['sha256']}`; the copy that ran is `config.json`).",
        "", "## Setup", "",
        f"- PDK variant `{pdk['variant']}`, installed version `{pdk['version']}`"
        + (f"; required commit `{pdk['commit']}` verified" if pdk["commit"] else "; no commit pin") + ".",
        f"- Its baseline Liberty: {_describe(pdk['liberty'])}; cell LEF: {_describe(pdk['cell_lef'])};",
        f"  technology LEF: {_describe(pdk['tech_lef'])}; `synth_exclude.cells`: {_describe(pdk['synth_exclude'])}.",
        f"- Area mode `{s['area_mode']}`: {COMPARISON_SETTINGS['area_modes'][s['area_mode']]}.",
        f"- Selection: {COMPARISON_SETTINGS['selection']}.",
        f"- Synthesis: {COMPARISON_SETTINGS['synthesis']}.",
        f"- Proof: {COMPARISON_SETTINGS['proof']}.",
        f"- Timing: {COMPARISON_SETTINGS['timing']['tool']}, {COMPARISON_SETTINGS['timing']['clock']},"
        f" {COMPARISON_SETTINGS['timing']['report']}; {COMPARISON_SETTINGS['timing']['delay']}.",
        f"- Constraints on every leg: {c['clock_period_ns']} ns clock, {c['input_delay_ns']} ns input and"
        f" {c['output_delay_ns']} ns output delays, {c['input_transition_ns']} ns input transition,"
        f" {c['output_load_pf']} pF output load; parasitics: {COMPARISON_SETTINGS['timing']['parasitics']}.",
        "- Delay figures are pre-route and exclude the I/O delays; the same settings apply to every leg of a design,",
        "  so the ratios compare libraries under one flow, not placements.",
        f"- Stimulus: seed {s['stimulus']['seed']}, {s['stimulus']['vector_count']} vectors per design;"
        f" {COMPARISON_SETTINGS['energy']['stimulus']}.",
        f"- Activity: {COMPARISON_SETTINGS['energy']['activity']}.",
        f"- Power: {COMPARISON_SETTINGS['energy']['power']}.",
        f"- Energy (spec row 11): {COMPARISON_SETTINGS['energy']['derivation']}.",
        *(["- Legs using the PDK library are comparisons against the **installed PDK Liberty**, not the",
           "  re-characterized baseline of `spec/0001-target-specification.md`: their ratios are not verdicts",
           "  on spec rows 10-12."] if any(leg["liberty"]["in"] == "pdk"
                                          for d in b["designs"].values() for leg in d["legs"].values()) else []),
        "Designs (top, RTL, how the top was chosen, and why each is compared): "
        + "; ".join(_design(t, d) for t, d in b["designs"].items()) + ".",
        "",
    ]
    for top, design in b["designs"].items():
        lines += [f"## Design `{top}`", "",
                  f"RTL: `{design['rtl']['path']}` (sha256 `{design['rtl']['sha256']}`)."]
        if design["why"]:
            lines.append(f"Rationale: {design['why']}.")
        lines.append(f"Stimulus: `{top}/{design['stimulus']['file']}` (sha256 `{design['stimulus']['sha256']}`), inputs "
                     + ", ".join(f"{p['name']} ({p['width']} bit)" for p in design["stimulus"]["inputs"]) + ".")
        lines += ["", "| Leg | Instances | Area (um2) | Worst input-to-output delay (ns) | Internal (mW) |"
                      " Switching (mW) | Leakage (mW) | Total (mW) | Energy (pJ) |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for name, leg in design["legs"].items():
            lines.append(f"| {name} | {leg['instance_count']} | {leg['area_um2']} | {leg['worst_path']['data_path_delay_ns']} | "
                         + " | ".join(f"{leg['power_mw'][k]:.6g}" for k in POWER_COMPONENTS)
                         + f" | {leg['energy_pj']} |")
        lines += ["", "| Comparison (numerator / denominator) | Area ratio | Delay ratio | Energy ratio |",
                  "|---|---|---|---|"]
        for pair, ratio in design["ratios"].items():
            lines.append(f"| {pair} | {ratio['area']}x | {ratio['delay']}x | {ratio['energy']}x |")
        if design["control"]:
            a, b2 = design["control"]["legs"]
            lines += ["", f"Control: leg `{b2}` repeats `{a}` and reproduced its counts, area, delay and"
                          f" energy exactly (ratios 1.00x, 1.00x and 1.00x); the two netlists are"
                          + (" byte-identical." if design["control"]["netlists_identical"] else " not byte-identical.")]
        for name, leg in design["legs"].items():
            w = leg["worst_path"]
            by_area = sorted(leg["area_by_type_um2"].items(), key=lambda kv: -kv[1])[:3]
            lines += [
                "", f"### {name}", "",
                f"- Liberty: {_describe(leg['liberty'])}.",
                "- LEF: " + ("; ".join(_describe(e) for e in leg["lef"]) or "none")
                + (f"; technology LEF: {_describe(leg['tech_lef'])}" if leg["tech_lef"] else "") + ".",
                f"- `synth_exclude.cells`: {_describe(leg['synth_exclude']) if leg['synth_exclude'] else 'none'}"
                + (f"; allowlist: {', '.join(leg['allowlist'])}" if leg["allowlist"] else "")
                + (f"; excluded name patterns: {', '.join(leg['exclude_patterns'])}" if leg["exclude_patterns"] else "") + ".",
                f"- Eligible mapping set: {len(leg['eligible_cells'])} cells: {', '.join(leg['eligible_cells'])}.",
                f"- Excluded cells: {_exclusions(leg['excluded_cells'])}.",
                f"- Netlist: `{top}/{name}/{leg['netlist']}` (sha256 `{leg['netlist_sha256']}`), {leg['instance_count']} instances,",
                f"  every one in the eligible set: {leg['cells_in_selected_set']}; equivalence to the RTL, output by output: {_equivalence(leg['equivalence'])}.",
                "- Counts by type, each with its area contribution (count x cell area, um2): "
                + ("; ".join(f"{t} x{n} = {leg['area_by_type_um2'][t]}" for t, n in leg["instance_counts_by_type"].items())
                   or "none") + ".",
                "- Largest area contributions: "
                + (", ".join(f"{t} ({round(a / leg['area_um2'] * 100, 1)} %)" for t, a in by_area if a) or "none") + ".",
                f"- Total area: {leg['area_um2']} um2.",
                f"- Worst input-to-output path: {w['startpoint']} -> {w['endpoint']}, data delay {w['data_path_delay_ns']} ns"
                f" ({w['cells_on_path']} cells, arrival {w['arrival_ns']} ns, slack {w['slack_ns']} ns).",
                f"- Activity: {leg['activity_toggles']} toggles over {leg['activity_pins']} annotated pins"
                f" (`{top}/{name}/activity.json`); power report in `{top}/{name}/power.json`.",
            ]
        lines.append("")
    lines += [
        "## Checking this record", "",
        "```",
        "python3 flow/benchmark/run_benchmark.py --record <this record> --check",
        "```",
        "",
        "re-verifies every input and artifact hash and recomputes the selection, counts, areas, delays, energy and",
        "ratios from the saved evidence and the inputs without running synthesis, simulation or STA; it writes",
        "nothing. Adding `--record-local` checks the record directory alone, without the PDK or the other inputs.",
        "", "## Reproduction", "",
        "```",
        "PDK_ROOT=<dir containing the variant> python3 flow/benchmark/run_benchmark.py --config "
        f"{b['config']['path']} --record <new record dir>",
        "```",
        "",
        '`flow/README.md` ("Configured comparisons") describes the configuration and its limits.',
    ]
    return "\n".join(lines) + "\n"


def build_comparison(record: Path, scratch: Path, config: dict, config_path: Path) -> dict:
    """Resolve the inputs, then run every design through every leg; returns `benchmark.json`'s content."""
    pdk_inputs = resolve_pdk(config["pdk"], scratch)
    installed = pdk_inputs["installed"]
    project = project_root(config_path)
    legs = comparison_legs(config, pdk_inputs, project)
    tools = {
        "yosys": tool_version(["yosys", "-V"], r"Yosys (\S+)"),
        "openroad": tool_version(["openroad", "-version"], r"(\S[^\n]*?)\s*(?:\n|$)"),
        "iverilog": tool_version(["iverilog", "-V"], r"Icarus Verilog version (\S+)"),
    }
    shutil.copyfile(config_path, record / "config.json")
    designs = {}
    for design in config["designs"]:
        designs[design_spec(design)[1]] = run_design(record, scratch, design, config, legs, installed, project)
    summary = {
        "schema_version": COMPARISON_SCHEMA_VERSION,
        "kind": "comparison",
        "status": "pass",
        "config": {"path": _relative(config_path, ROOT), "sha256": sha256(config_path)},
        "tools": tools,
        "pdk": {
            "variant": pdk_inputs["variant"],
            "version": pdk_inputs["version"],
            "commit": pdk_inputs["commit"],
            "liberty": _file_entry(pdk_inputs["baseline_liberty"], "pdk", installed, project),
            "cell_lef": _file_entry(pdk_inputs["cell_lef"], "pdk", installed, project),
            "tech_lef": _file_entry(pdk_inputs["tech_lef"], "pdk", installed, project) if pdk_inputs["tech_lef"] else None,
            "synth_exclude": _file_entry(pdk_inputs["synth_exclude"], "pdk", installed, project) if pdk_inputs["synth_exclude"] else None,
        },
        "settings": {
            "area_mode": config["area_mode"],
            "constraints": config["constraints"],
            "abc": {"library": "genlib generated from each leg's selected cells (cell area and Liberty function, unit pin delay)",
                    "script": f"synth -noabc; abc -genlib <leg> -D {ABC_DELAY_TARGET_PS}",
                    "delay_target_ps": ABC_DELAY_TARGET_PS, "driving_cell": None, "load_ff": None, "buffering_sizing": False},
            "selection": COMPARISON_SETTINGS["selection"],
            "proof": COMPARISON_SETTINGS["proof"],
            "timing": COMPARISON_SETTINGS["timing"],
            "stimulus": config["stimulus"],
            "energy": COMPARISON_SETTINGS["energy"],
            "comparisons": config["comparisons"],
            "control": config.get("control"),
        },
        "designs": designs,
    }
    (record / "benchmark.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    (record / "RECORD.md").write_text(render_comparison(summary))
    return summary


# --- checking a comparison record ----------------------------------------------------------

#: Failures of the recompute that are the record's problem, not the checker's.
_EVIDENCE_ERRORS = (KeyError, IndexError, TypeError, ValueError, OSError, ZeroDivisionError, AttributeError)


def _plain(name) -> bool:
    """A single path component: joined to a directory it cannot name anything outside it."""
    return isinstance(name, str) and name not in ("", ".", "..") and "/" not in name and "\0" not in name


def record_links(record: Path) -> list[str]:
    """Symbolic links inside a record. A run writes none, and a link can resolve outside the
    record, to evidence a copy of the record would not hold."""
    return [f"{path.relative_to(record)} is a symbolic link; a record holds its own files"
            for path in sorted(Path(base) / n for base, dirs, files in os.walk(record) for n in dirs + files)
            if path.is_symlink()]


def record_names(summary: dict) -> list[str]:
    """Every name `benchmark.json` has the checker open under the record must be one component."""
    names = []
    for top, design in summary["designs"].items():
        names.append(top)
        if "stimulus" in design:
            names.append(design["stimulus"]["file"])
        for name, leg in design["legs"].items():
            names += [name, leg["netlist"], *leg["artifacts"]]
    return [f"{name!r} is not a file name inside the record" for name in names if not _plain(name)]


def _names_path(entry: dict | None, configured: str, where: str, bases: dict) -> bool:
    """Whether a recorded input is the configured one. With the base of `where` known (a full
    check) the configured path is resolved as the run resolved it. Without it only the text is
    compared: a path with `$VAR`, or an absolute one, was recorded as it resolved on the host
    that ran, so the recorded path and the configured one's literal tail must end alike."""
    if entry is None or entry.get("in") != where:
        return False
    base = bases[where]
    if base is not None:
        resolved = _read(configured, base) if where == "repo" else Path(base) / configured
        return entry["path"] == _relative(resolved, base)
    recorded, parts = Path(entry["path"]).parts, Path(configured).parts
    variables = [i for i, part in enumerate(parts) if "$" in part]
    if not variables and not Path(configured).is_absolute():
        return recorded == parts
    if variables:
        parts = parts[variables[-1] + 1:]
    elif Path(entry["path"]).is_absolute():
        return recorded == parts
    length = min(len(recorded), len(parts))
    return recorded[len(recorded) - length:] == parts[len(parts) - length:]


def check_pdk_settings(recorded: dict, configured: dict, bases: dict) -> list[str]:
    """The recorded PDK is the configured one: variant, commit pin and each input file."""
    problems = []
    if (recorded["variant"], recorded["commit"]) != (configured["variant"], configured.get("commit")):
        problems.append("the recorded PDK variant or commit differs from the configuration that ran")
    try:
        check_pdk_pin(recorded["version"], configured.get("commit"))
    except SystemExit as error:
        problems.append(f"the recorded PDK version: {error}")
    for key, name in (("liberty", "baseline_liberty"), ("cell_lef", "cell_lef"), ("tech_lef", "tech_lef"),
                      ("synth_exclude", "synth_exclude")):
        path = configured.get(name)
        if not (recorded[key] is None if path is None else _names_path(recorded[key], path, "pdk", bases)):
            problems.append(f"the recorded PDK {key} is not the {name} the configuration names")
    return problems


def check_leg_settings(leg: dict, configured: dict, config: dict, pdk: dict, bases: dict) -> list[str]:
    """A recorded leg ran with its settings in `config.json`: the same inputs, allowlist and
    exclusion patterns, and no eligible cell those two forbid. Opens no file; `bases` are the
    directories configured paths resolve against (`_names_path`)."""
    problems = []
    allowlist = configured.get("allowlist")
    patterns = [*config.get("exclude_patterns", []), *configured.get("exclude_patterns", [])]
    if leg["allowlist"] != allowlist:
        problems.append("the recorded allowlist differs from the configuration that ran")
    if leg["exclude_patterns"] != patterns:
        problems.append("the recorded exclusion patterns differ from the configuration that ran")
    matched = {n for n in [*leg["eligible_cells"], *leg["excluded_cells"]]
               if any(re.search(p, n) for p in patterns)}
    forbidden = sorted(n for n in leg["eligible_cells"]
                       if n in matched or (allowlist is not None and n not in allowlist))
    if forbidden:
        problems.append(f"eligible cells the configuration forbids: {', '.join(forbidden)}")
    if any((reason == "name_pattern") != (name in matched) for name, reason in leg["excluded_cells"].items()):
        problems.append("the name_pattern exclusions are not those of the configured patterns")
    if allowlist is not None and any(leg["excluded_cells"].get(n) == "not_in_allowlist" for n in allowlist):
        problems.append("an allowlisted cell is excluded as not in the allowlist")

    if "library" in configured:
        same = (leg["liberty"] == pdk["liberty"] and leg["lef"] == [pdk["cell_lef"]]
                and leg["synth_exclude"] == pdk["synth_exclude"])
    else:
        lefs = configured.get("lef", [])
        exclude = configured.get("synth_exclude")
        same = (_names_path(leg["liberty"], configured["liberty"], "repo", bases)
                and len(leg["lef"]) == len(lefs)
                and all(_names_path(e, c, "repo", bases) for e, c in zip(leg["lef"], lefs))
                and (_names_path(leg["synth_exclude"], exclude, "repo", bases) if exclude
                     else leg["synth_exclude"] is None))
    if not leg["lef"]:
        same = same and leg["tech_lef"] is None
    elif configured.get("tech_lef"):
        same = same and _names_path(leg["tech_lef"], configured["tech_lef"], "repo", bases)
    else:
        same = same and leg["tech_lef"] == pdk["tech_lef"]
    if not same:
        problems.append("the recorded inputs are not those the configuration names")
    return problems


def check_record(record: Path, record_local: bool = False) -> list[str]:
    """Re-verify a comparison record read-only; returns its problems.

    First every input and artifact hash is recomputed against `benchmark.json`. Only when
    they all match are counts, areas, delays, per-output verdicts and ratios re-derived --
    from the record's own evidence (netlists, proof logs, timing JSON) and from the inputs
    (Liberty, LEF, `synth_exclude.cells`) -- without running a tool. A record of schema 2
    (issue #518) verifies by its one aggregate proof per leg, as it was written. Energy is
    recomputed for every record of the current schema, which must hold its evidence.

    `record_local` reads nothing outside `record`: the recorded inputs are not opened, and
    the cell selection and cell areas are checked for consistency instead of re-derived.
    """
    problems = []

    def bad(message):
        problems.append(message)

    # Before anything is read or hashed: nothing under the record may lead outside it.
    links = record_links(record)
    if links:
        return links
    summary = json.loads((record / "benchmark.json").read_text())
    versions = (COMPARISON_SCHEMA_VERSION, PROOF_SCHEMA_VERSION, LEGACY_SCHEMA_VERSION)
    if summary.get("kind") != "comparison" or summary.get("schema_version") not in versions:
        raise SystemExit(f"{record} is not a comparison record of schema version {versions[0]}, or of {versions[1]} "
                         f"or {versions[2]} which still verify")
    legacy = summary["schema_version"] == LEGACY_SCHEMA_VERSION
    energy = summary["schema_version"] == COMPARISON_SCHEMA_VERSION
    if summary.get("status") != "pass":
        bad("the record's status is not pass")
    names = record_names(summary)
    if names:
        return names
    config_path = record / "config.json"
    if not config_path.is_file() or sha256(config_path) != summary["config"]["sha256"]:
        bad("config.json is missing or differs from the hash in benchmark.json")
        return problems
    config = json.loads(config_path.read_text())
    project, installed, variant = None, None, (config.get("pdk") or {}).get("variant", "?")
    if not record_local:
        # The configuration's own location is recorded; a configuration outside the repository
        # made its directory the project root (project_root).
        project = project_root(ROOT / summary["config"]["path"])
        try:
            installed = find_pdk(config.get("pdk") or {}, record)
            version = pdk_version(installed, record, variant)
            if version != summary["pdk"]["version"]:
                bad(f"PDK {variant}: installed version {version} is not the recorded {summary['pdk']['version']}")
            try:
                check_pdk_pin(version, (config.get("pdk") or {}).get("commit"))
            except SystemExit as error:
                bad(f"PDK {variant}: {error}")
            for key in ("liberty", "cell_lef", "tech_lef", "synth_exclude"):
                _verify_input(summary["pdk"][key], installed, project, f"PDK {key}", bad)
        except SystemExit as error:
            bad(f"PDK {variant}: {error}")
    for top, design in summary["designs"].items():
        if not record_local:
            _verify_input(design["rtl"], installed, project, f"{top}: RTL", bad)
        for name, leg in design["legs"].items():
            where = f"{top}/{name}"
            if not record_local:
                _verify_input(leg["liberty"], installed, project, f"{where}: Liberty", bad)
                _verify_input(leg["tech_lef"], installed, project, f"{where}: technology LEF", bad)
                _verify_input(leg["synth_exclude"], installed, project, f"{where}: synth_exclude.cells", bad)
                for entry in leg["lef"]:
                    _verify_input(entry, installed, project, f"{where}: LEF", bad)
            out = record / top / name
            for artifact, digest in leg["artifacts"].items():
                if not (out / artifact).is_file():
                    bad(f"{where}: artifact {artifact} is missing")
                elif sha256(out / artifact) != digest:
                    bad(f"{where}: artifact {artifact} changed since the run")
            if not out.is_dir() or {p.name for p in out.iterdir()} - set(leg["artifacts"]):
                bad(f"{where}: the record holds files that benchmark.json does not list")
    settings = summary["settings"]
    recorded = {"comparisons": settings["comparisons"], "control": settings["control"],
                "constraints": settings["constraints"], "area_mode": settings["area_mode"]}
    if recorded != {"comparisons": config["comparisons"], "control": config.get("control"),
                    "constraints": {**TIMING_CONSTRAINTS, **config.get("constraints", {})},
                    "area_mode": config.get("area_mode", "lef")}:
        bad("the recorded settings differ from the configuration that ran")
    if energy and settings.get("stimulus") != {**STIMULUS, **config.get("stimulus", {})}:
        bad("the recorded stimulus settings differ from the configuration that ran")
    bases = {"repo": project, "pdk": installed}
    problems.extend(check_pdk_settings(summary["pdk"], config["pdk"], bases))
    # benchmark.json is written with sorted keys, so compare the names as sets.
    specs = {top: (rtl, why) for rtl, top, why in map(design_spec, config["designs"])}
    if sorted(summary["designs"]) != sorted(specs) or any(
            sorted(design["legs"]) != sorted(config["legs"]) for design in summary["designs"].values()):
        bad("the recorded designs or legs differ from the configuration that ran")
    else:
        for top, design in summary["designs"].items():
            rtl, why = specs[top]
            if not _names_path(design["rtl"], rtl, "repo", bases):
                bad(f"{top}: the recorded RTL is not the one the configuration names")
            if not legacy and design["why"] != why:
                bad(f"{top}: the recorded rationale differs from the configuration that ran")
    if problems:
        return problems
    for top, design in summary["designs"].items():
        for name, leg in design["legs"].items():
            out = record / top / name
            try:
                problems.extend(f"{top}/{name}: {p}" for p in
                                check_leg_settings(leg, config["legs"][name], config, summary["pdk"], bases))
            except (*_EVIDENCE_ERRORS, re.error) as error:
                problems.append(f"{top}/{name}: the leg settings cannot be checked ({error!r})")
            try:
                problems.extend(check_leg(out, leg, top, settings, installed, project, legacy, energy, record_local))
                if energy:
                    problems.extend(check_energy(out, leg, design["stimulus"], top, settings))
            except SystemExit as error:
                problems.append(f"{top}/{name}: {error}")
            except _EVIDENCE_ERRORS as error:
                problems.append(f"{top}/{name}: the evidence does not recompute ({error!r})")
        try:
            if energy:
                problems.extend(check_stimulus(record / top, design["stimulus"], top, settings))
            problems.extend(check_design(design, top, settings, energy))
        except SystemExit as error:
            problems.append(f"{top}: {error}")
        except _EVIDENCE_ERRORS as error:
            problems.append(f"{top}: the evidence does not recompute ({error!r})")
    return problems


# --- checking an add8 pair record ----------------------------------------------------------

#: What `--check` reads of an add8 pair record, as it is reported.
PAIR_SCOPES = {
    False: "full: recorded inputs and view hashes, mapped netlists, equivalence evidence and rows 10-12 "
           "recomputed from the saved activity and timing reports",
    True: "record-local: mapped netlists, equivalence evidence and rows 10-12 against the record's own files; "
          "the inputs outside it (Liberty, LEF, sidecar, RTL, earlier record) were not read, so cell "
          "areas are not re-derived",
}


def is_pair_record(summary: dict) -> bool:
    """A record `build_record` wrote: the add8 pair, not a configured comparison."""
    return (summary.get("kind"), summary.get("schema_version"), summary.get("design")) == ("generic", 1, "add8")


def check_pair_leg(record: Path, b: dict, name: str, spec: dict, record_local: bool) -> tuple[dict, list[str]]:
    """One leg of an add8 pair record; returns its recomputed row 10-12 figures and its problems."""
    leg, out, problems = b["legs"][name], record / name, []

    def need(ok, message):
        if not ok:
            problems.append(f"{name}: {message}")

    netlist = out / "add8.v"
    netlist_hash = sha256(netlist)
    functions = (out / "cells_func.v").read_text()
    counts = leg["instance_counts_by_type"]
    need(leg["liberty"] == _relative(spec["lib"], ROOT), "the Liberty is not the one of the recorded view")
    need(leg["netlist"] == netlist.name and leg["netlist_sha256"] == netlist_hash,
         "add8.v is not the netlist whose hash is recorded")
    need(netlist_census(netlist, counts, "the recorded cell counts") == counts
         and leg["instance_count"] == sum(counts.values()), "the instance counts are not the netlist's")

    area = round(sum(leg["area_by_type_um2"].values()), 6)
    if not record_local:
        cells = liberty_cells(spec["lib"])
        need(sha256(spec["lib"]) == leg["liberty_sha256"], f"{leg['liberty']} changed since the run")
        need(functions == function_models(cells), "cells_func.v does not model the Liberty's functions")
        by_type = {t: round(n * cells[t]["area_um2"], 6) for t, n in sorted(counts.items())}
        need(leg["area_by_type_um2"] == by_type, "the areas by type are not counts x Liberty `area`")
        area = round(sum(n * cells[t]["area_um2"] for t, n in counts.items()), 6)
    need(leg["area_um2"] == area and set(leg["area_by_type_um2"]) == set(counts),
         "the recorded area does not recompute")

    script = miter_script(netlist.name, "add8", "miter -equiv -flatten -make_assert gold gate miter",
                          "sat -verify -prove-asserts -show-ports miter")
    need((out / "equiv.ys").read_text() == script and proof_succeeded(out / "equiv.log")
         and leg["equivalence"] == "equivalent" and leg["cells_in_liberty"] is True,
         "the equivalence evidence does not show this netlist equivalent to the RTL")

    activity = json.loads((out / "activity.json").read_text())
    need(set(activity) == netlist_pins(netlist.read_text(), functions)
         and all(_possible_activity(
             {**a, "activity": round(a["activity"], 9), "duty": round(a["duty"], 9)}, VECTOR_COUNT)
             for a in activity.values()), "activity.json is not a possible activity of the netlist's pins")
    need((leg["activity_pins"], leg["activity_toggles"])
         == (len(activity), sum(a["toggles"] for a in activity.values())),
         "the recorded activity totals differ from activity.json")

    request = json.loads((out / "sta.request.json").read_text())
    annotated = [{"pins": [pin], "activity": round(a["activity"], 6), "duty": round(a["duty"], 6)}
                 for pin, a in sorted(activity.items())]
    need(request == {"verilog": netlist.name, "hdl_toplevel": "add8",
                     "pdk": {"cell_library": spec["cell_library"], "corner": spec["corner"]},
                     "constraints": {**CONSTRAINTS, "power_activity_pins": annotated}},
         "sta.request.json is not the request of this netlist's activity and the shared constraints")
    report = json.loads((out / "sta.json").read_text())
    provenance = report["provenance"]
    canonical = json.dumps(request, sort_keys=True, separators=(",", ":")).encode()
    need(report["status"] == "ok"
         and provenance["input"]["content_hash"] == f"sha256:{netlist_hash}"
         and provenance["deck"]["content_hash"] == f"sha256:{leg['liberty_sha256']}"
         and provenance["request_sha256"] == hashlib.sha256(canonical).hexdigest(),
         "sta.json was not produced from this netlist, Liberty and request")

    corner = report if "corners" not in report else report["corners"][0]
    stages = corner["worst_setup_path"]["stages"]["stages"]
    delay = round(stages[-1]["path_ns"] - stages[0]["path_ns"], 6)
    power = corner["power_breakdown_mw"]["total"]
    energy = round(power * VECTOR_COUNT * CONSTRAINTS["clock_period_ns"], 6)
    need(leg["power_breakdown_mw"] == corner["power_breakdown_mw"] and leg["power_mw"] == power
         and corner["power_basis"]["activity_source"] == "pins" and leg["energy_pj"] == energy,
         "the recorded power or energy differs from sta.json")
    need(leg["worst_setup_path"]["data_path_delay_ns"] == delay,
         "the recorded delay differs from sta.json")
    return {"area": area, "energy": energy, "delay": delay}, problems


def check_pair_record(record: Path, record_local: bool = False) -> list[str]:
    """Re-verify an add8 pair record read-only, running no tool; returns its problems.

    `record_local` reads nothing outside `record`."""
    links = record_links(record)
    if links:
        return links
    b = json.loads((record / "benchmark.json").read_text())
    problems = []

    def need(ok, message):
        if not ok:
            problems.append(message)

    try:
        view = b.get("own_view", "base")
        legs = {**LEGS, "own": OWN_VIEWS[view]}
        need(sorted(b["legs"]) == sorted(legs), "the record does not hold exactly the own and baseline legs")
        need(b["status"] == "pass", "the record's status is not pass")
        need(b["constraints"] == CONSTRAINTS and b["targets"] == TARGETS,
             "the recorded constraints or targets are not the benchmark's")
        vectors, encoded = seeded_vectors()
        need(encoded == (record / "vectors.txt").read_bytes(), "vectors.txt is not the seeded vector sequence")
        stimulus = b["stimulus"]
        need((stimulus["seed"], stimulus["vector_count"], stimulus["first_vector"], stimulus["last_vector"])
             == (SEED, VECTOR_COUNT, vectors[0], vectors[-1]), "the recorded stimulus is not the benchmark's")

        own_inputs = b.get("own_view_inputs")
        need(own_inputs is not None or view not in HASHED_VIEWS, f"the {view} view's input hashes are not recorded")
        if own_inputs:
            need(own_inputs["liberty_sha256"] == b["legs"]["own"]["liberty_sha256"],
                 "own_view_inputs and the own leg record different Liberty hashes")
        if not record_local:
            need(b["rtl"] == {"path": _relative(RTL, ROOT), "sha256": sha256(RTL)}, "the RTL changed since the run")
            if own_inputs:
                lib = legs["own"]["lib"]
                sidecar = Path(str(lib) + ".provenance")
                lef, = legs["own"]["lef"]
                need(own_inputs["lef"] == _relative(lef, ROOT), "the LEF is not the one of the recorded view")
                for key, path in (("liberty_sha256", lib), ("lef_sha256", lef), ("provenance_sha256", sidecar)):
                    need(own_inputs[key] == sha256(path), f"own view: {key} does not match {_relative(path, ROOT)}")
                need(b["own_cells"] == json.loads(sidecar.read_text())["cells"],
                     "own_cells differs from the view's sidecar")
            if "previous" in b:
                need(b["previous"] == previous_figures(ROOT / b["previous"]["record"]),
                     "the `previous` block differs from the earlier record it names")

        figures = {}
        for name, spec in legs.items():
            figures[name], found = check_pair_leg(record, b, name, spec, record_local)
            problems.extend(found)
        exact = {k: figures["own"][k] / figures["baseline"][k] for k in TARGETS}
        need(b["ratios_own_over_baseline"] == {k: round(v, 4) for k, v in exact.items()},
             "the recorded ratios differ from the recomputed ones")
        need(b["meets_target"] == {k: v <= TARGETS[k] for k, v in exact.items()},
             "the recorded target comparisons differ from the recomputed ones")
    except SystemExit as error:
        problems.append(str(error))
    except _EVIDENCE_ERRORS as error:
        problems.append(f"the evidence does not recompute ({error!r})")
    return problems


def check_stimulus(out: Path, stimulus: dict, top: str, settings: dict) -> list[str]:
    """A design's vectors are exactly those its recorded seed, count and input ports generate."""
    problems = []
    if {k: stimulus[k] for k in STIMULUS} != settings["stimulus"]:
        problems.append(f"{top}: the stimulus seed or vector count differs from the settings")
    vectors = out / stimulus["file"]
    if not vectors.is_file() or sha256(vectors) != stimulus["sha256"]:
        problems.append(f"{top}: {stimulus['file']} is missing or changed since the run")
    elif vectors.read_text() != stimulus_vectors(stimulus["inputs"], **settings["stimulus"]):
        problems.append(f"{top}: {stimulus['file']} is not the vector sequence of the recorded seed and count")
    return problems


def _possible_activity(pin: dict, count: int) -> bool:
    """Whether `count` samples of one signal can give these figures: a whole number of toggles,
    high in a whole number of samples, and enough high and low samples for its runs."""
    toggles, duty = pin["toggles"], pin["duty"]
    if type(toggles) is not int or not 0 <= toggles < count or not 0 <= duty <= 1:
        return False
    high = round(duty * count)
    if duty != round(high / count, 9) or pin["activity"] != round(toggles / count, 9):
        return False
    if not toggles:
        return high in (0, count)
    return (toggles + 1) // 2 <= min(high, count - high)


def check_energy(out: Path, leg: dict, stimulus: dict, top: str, settings: dict) -> list[str]:
    """Recompute one leg's energy from its activity and power evidence, and hold its timing
    report to the same transcript."""
    problems = []
    where = f"{top}/{out.name}"

    def bad(message):
        problems.append(f"{where}: {message}")

    testbench = f"{testbench_name(top)}.v"
    missing = {"activity.json", "power.json", testbench, "openroad.log"} - set(leg["artifacts"])
    if missing:
        bad(f"the energy evidence {', '.join(sorted(missing))} is not recorded")
        return problems
    count = settings["stimulus"]["vector_count"]
    netlist = (out / leg["netlist"]).read_text()
    if list(netlist_inputs(netlist).items()) != [(p["name"], p["width"]) for p in stimulus["inputs"]]:
        bad("the stimulated ports are not the netlist's inputs, in the order of its port list")
    if (out / testbench).read_text() != stimulus_testbench(top, stimulus["inputs"], count):
        bad(f"{testbench} is not the testbench of this stimulus")
    activity = json.loads((out / "activity.json").read_text())
    if set(activity) != netlist_pins(netlist, (out / "cells_func.v").read_text()):
        bad("activity.json does not cover exactly the netlist's instance pins")
    if not all(_possible_activity(a, count) for a in activity.values()):
        bad("activity.json holds an inconsistent toggle count, activity or duty")
    if (leg["activity_pins"], leg["activity_toggles"]) != (len(activity), sum(a["toggles"] for a in activity.values())):
        bad("the recorded activity totals differ from activity.json")
    lefs = ([leg["tech_lef"]] if leg["tech_lef"] else []) + leg["lef"]
    script = sta_script(Path(leg["liberty"]["path"]).name, [f"{i}_{Path(e['path']).name}" for i, e in enumerate(lefs)],
                        leg["netlist"], top, settings["constraints"], activity)
    if (out / "sta.tcl").read_text() != script:
        bad("sta.tcl does not annotate the recorded activity")
    if json.loads((out / "sta.json").read_text()) != report_json((out / "openroad.log").read_text()):
        bad("sta.json differs from the timing report in openroad.log")
    power = json.loads((out / "power.json").read_text())
    if power != power_report((out / "openroad.log").read_text(), len(activity)):
        bad("power.json differs from the power report in openroad.log")
    expected = leg_energy(power, count, settings["constraints"]["clock_period_ns"])
    if {k: leg[k] for k in expected} != expected:
        bad("the recorded power or energy differs from the power report")
    return problems


def _verify_input(entry: dict | None, installed: Path, project: Path, label: str, bad) -> None:
    if entry is None or (entry.get("in") == "pdk" and installed is None):
        return  # an unresolved PDK is reported once, above
    try:
        path = _input_path(entry, installed, project)
    except TypeError:
        bad(f"{label}: the record names no base for {entry}")
        return
    if not path.is_file():
        bad(f"{label} {entry['path']} is missing")
    elif sha256(path) != entry["sha256"]:
        bad(f"{label} {entry['path']} changed since the run")


def check_proof(out: Path, leg: dict, top: str, bad) -> None:
    """Recompute a leg's per-output verdicts from `equiv.ys` and `equiv.log`: the script must
    be the per-output miter of this netlist for exactly the outputs the log proves, those
    must be all the miter's gold outputs and every output the netlist declares (the miter
    refuses a netlist whose outputs differ from the RTL's), and the recorded verdicts must
    be the log's."""
    equiv = (out / "equiv.ys").read_text()
    log = (out / "equiv.log").read_text()
    verdicts = proof_verdicts(log)
    outputs = list(verdicts)
    if equiv != miter_script(leg["netlist"], top, _OUTPUT_MITER, _LIST_OUTPUTS, *proof_lines(outputs)):
        bad("equiv.ys is not the per-output miter of this netlist against the RTL for the outputs the log proves")
    if miter_outputs(log) != set(outputs):
        bad(f"the miter's gold outputs {', '.join(sorted(miter_outputs(log)))} are not the proven outputs {', '.join(outputs)}")
    declared = netlist_outputs((out / leg["netlist"]).read_text())
    if set(outputs) != declared:
        bad(f"the proven outputs {', '.join(outputs)} are not every output of the netlist, {', '.join(sorted(declared))}")
    if leg["equivalence"] != {"verdict": "equivalent", "outputs": verdicts}:
        bad("the recorded equivalence differs from the proof log's per-output verdicts")
    unproven = [y for y, v in verdicts.items() if v != "proven"]
    if unproven:
        bad(f"the proof log leaves {', '.join(unproven)} unproven")


def check_legacy_proof(out: Path, leg: dict, top: str, bad) -> None:
    """Recompute a schema 2 leg's aggregate verdict: one miter with `-make_assert`, one
    `sat -verify -prove-asserts`, and the log's success."""
    equiv = (out / "equiv.ys").read_text()
    if (f"read_verilog {leg['netlist']}" not in equiv or f"hierarchy -top {top}" not in equiv
            or "miter -equiv -flatten -make_assert gold gate miter" not in equiv
            or "sat -verify -prove-asserts" not in equiv):
        bad("equiv.ys is not the miter of this netlist against the RTL")
    if not proof_succeeded(out / "equiv.log") or leg["equivalence"] != "equivalent":
        bad("the proof log does not show a successful SAT proof")


#: A cell of a generated genlib: its name and area (ABC's placeholders are no library cells).
_GATE = re.compile(r"^GATE (?!ABC_)(\S+) (\S+) ", re.MULTILINE)


def check_leg(out: Path, leg: dict, top: str, settings: dict, installed: Path, project: Path,
              legacy: bool, energy: bool, record_local: bool = False) -> list[str]:
    """Recompute one leg's selection, genlib, counts, area, proof verdicts and delay from its files.

    `record_local` takes the selection and cell areas from the record and checks that the
    saved selection, genlib and function models agree with them."""
    problems = []
    where = f"{top}/{out.name}"

    def bad(message):
        problems.append(f"{where}: {message}")

    area_mode = settings["area_mode"]
    if record_local:
        eligible, excluded, areas = leg["eligible_cells"], leg["excluded_cells"], leg["cell_area_um2"]
        selection = {"area_mode": area_mode, "eligible_cells": eligible, "excluded_cells": excluded,
                     "cell_area_um2": areas}
        if json.loads((out / "selection.json").read_text()) != selection:
            bad("selection.json disagrees with the recorded selection")
        genlib_areas = {n: float(a) for n, a in _GATE.findall((out / "cells.genlib").read_text())}
        if sorted(areas) != eligible or genlib_areas != areas:
            bad("cells.genlib does not price the eligible cells at the recorded areas")
        modules = re.findall(r"^module (\w+) ", (out / "cells_func.v").read_text(), re.MULTILINE)
        if modules != eligible:
            bad("cells_func.v does not model exactly the eligible cells")
    else:
        lefs = [_input_path(e, installed, project) for e in leg["lef"]]
        cells = liberty_cells(_input_path(leg["liberty"], installed, project))
        macros = lef_macros(lefs) if area_mode == "lef" else None
        exclude = read_synth_exclude(_input_path(leg["synth_exclude"], installed, project)) if leg["synth_exclude"] else []
        eligible, excluded = select_cells(cells, macros, leg["exclude_patterns"], exclude, leg["allowlist"])
        selected = {n: cells[n] for n in eligible}
        if eligible != leg["eligible_cells"]:
            bad("the eligible mapping set differs from the recorded one")
        if excluded != leg["excluded_cells"]:
            bad("the excluded cells or their reasons differ from the recorded ones")
        areas = cell_areas(eligible, cells, macros, area_mode)
        if areas != leg["cell_area_um2"]:
            bad("the per-cell areas differ from the recorded ones")
        selection = {"area_mode": area_mode, "eligible_cells": eligible, "excluded_cells": excluded, "cell_area_um2": areas}
        if json.loads((out / "selection.json").read_text()) != selection:
            bad("selection.json disagrees with what the inputs select")
        if (out / "cells.genlib").read_text() != genlib(selected, areas):
            bad("cells.genlib is not the genlib of the selected cells")
        if (out / "cells_func.v").read_text() != function_models(selected):
            bad("cells_func.v is not the function model of the selected cells")
    if legacy:
        check_legacy_proof(out, leg, top, bad)
    else:
        check_proof(out, leg, top, bad)
    if sha256(out / leg["netlist"]) != leg["netlist_sha256"]:
        bad("the netlist digest in the summary differs from the netlist")
    counts = netlist_census(out / leg["netlist"], eligible, "the selected set")
    if counts != leg["instance_counts_by_type"] or sum(counts.values()) != leg["instance_count"]:
        bad("the instance counts differ from the netlist")
    if not leg["cells_in_selected_set"]:
        bad("the summary places an instance outside the selected set")
    area_by_type = {t: round(n * areas[t], 6) for t, n in counts.items()}
    if area_by_type != leg["area_by_type_um2"] or round(sum(area_by_type.values()), 6) != leg["area_um2"]:
        bad("the area figures differ from counts x cell area")
    report = json.loads((out / "sta.json").read_text())
    if worst_path(report, settings["constraints"]) != leg["worst_path"]:
        bad("the worst path differs from the saved timing report")
    lef_entries = ([leg["tech_lef"]] if leg["tech_lef"] else []) + leg["lef"]
    lef_names = [f"{i}_{Path(e['path']).name}" for i, e in enumerate(lef_entries)]
    # A schema with energy annotates activity in the same session; check_energy compares that script.
    # The schema version selects, never the files a record happens to hold.
    if not energy and (out / "sta.tcl").read_text() != sta_script(
            Path(leg["liberty"]["path"]).name, lef_names, leg["netlist"], top, settings["constraints"]):
        bad("sta.tcl is not the OpenSTA session of this leg's inputs and the shared constraints")
    return problems


def check_design(design: dict, top: str, settings: dict, energy: bool = False) -> list[str]:
    """Recompute the ratios and the control of one design from its legs' figures."""
    problems = []

    def bad(message):
        problems.append(f"{top}: {message}")

    legs = design["legs"]
    if sorted(design["ratios"]) != sorted(f"{a}/{b}" for a, b in settings["comparisons"]):
        bad("the ratios do not cover exactly the configured comparisons")
    for pair, ratio in design["ratios"].items():
        a, b = pair.split("/")
        if a not in legs or b not in legs or ratio != _leg_ratios(legs, (a, b), energy):
            bad(f"the {pair} ratios differ from the legs' figures")
    control = design["control"]
    if settings["control"] is None:
        if control is not None:
            bad("no control is configured but the record reports one")
        return problems
    a, b = settings["control"]
    if a not in legs or b not in legs:
        bad("the configured control names legs the record lacks")
        return problems
    differences = _control_figures(legs[a], legs[b])
    expected = {
        "legs": [a, b],
        "identical": not differences,
        "differences": differences,
        **{f"{k}_ratio": v for k, v in _leg_ratios(legs, (a, b), energy).items()},
        "netlists_identical": legs[a]["netlist_sha256"] == legs[b]["netlist_sha256"],
    }
    if control != expected:
        bad(f"the control report differs from the legs' figures")
    if differences:
        bad(f"control leg {b} does not reproduce {a}: {', '.join(differences)} differ")
    return problems




# --- the add8 pair (issue #286) -----------------------------------------------------------


def overlay_root(leg: dict, work: Path, installed: Path) -> Path:
    """A scratch PDK root that resolves only this leg's Liberty and LEF for klt.

    The files are copied rather than linked: the containerised `openroad` mounts
    only the invocation directory and $PDK_ROOT, so a link into the repository
    would be unreadable inside the engine.
    """
    variant = work / "overlay" / PDK_VARIANT
    (variant / "libs.tech").mkdir(parents=True)
    lib_ref = variant / "libs.ref" / leg["cell_library"]
    (lib_ref / "lib").mkdir(parents=True)
    shutil.copyfile(leg["lib"], lib_ref / "lib" / leg["lib"].name)
    lef = lib_ref / "lef"
    lef.mkdir()
    pdk_lef = installed / "libs.ref/sg13g2_stdcell/lef"
    lefs = leg["lef"] or [pdk_lef / "sg13g2_stdcell.lef"]
    # `klt sta` finds a library's cell LEF by the library's name, whatever the view is called,
    # so a leg has exactly one cell LEF; more than one fails here.
    (cell_lef,) = lefs
    shutil.copyfile(cell_lef, lef / f"{leg['cell_library']}.lef")
    shutil.copyfile(pdk_lef / "sg13g2_tech.lef", lef / "sg13g2_tech.lef")
    return work / "overlay"


# --- activity ------------------------------------------------------------------------------


def seeded_vectors() -> tuple[list[int], bytes]:
    """The add8 stimulus: the seeded words and the bytes of the `vectors.txt` that holds them.

    One `a b cin` line per word, each ended by one LF. A check compares these bytes with a
    record's file directly, so it needs no scratch file to know what the run wrote."""
    rng = random.Random(SEED)
    vectors = [rng.getrandbits(17) for _ in range(VECTOR_COUNT)]
    text = "".join(f"{v >> 9:02x} {(v >> 1) & 0xff:02x} {v & 1:x}\n" for v in vectors)
    return vectors, text.encode("ascii")


def write_vectors(path: Path) -> list[int]:
    vectors, encoded = seeded_vectors()
    path.write_bytes(encoded)
    return vectors


TESTBENCH = """`timescale 1ns/1ps
// Applies one vector per {period} ns cycle, {count} cycles from t = 0. The first vector is
// applied at t = 0, so the recorded window starts in that vector's state: toggles cover the
// transitions between consecutive vectors, not the one from the all-zero declaration values.
module tb;
  reg clk = 0;
  reg [7:0] a = 0, b = 0;
  reg cin = 0;
  wire [7:0] sum;
  wire cout;
  add8 dut (.clk(clk), .a(a), .b(b), .cin(cin), .sum(sum), .cout(cout));
  always #{half} clk = ~clk;
  integer f, n;
  initial begin
    f = $fopen("vectors.txt", "r");
    $dumpfile("tb.vcd");
    $dumpvars(0, tb);
    repeat ({count}) begin
      n = $fscanf(f, "%h %h %h\\n", a, b, cin);
      if (n != 3) begin $display("vector read failed"); $finish; end
      #{period} ;
    end
    $display("ADD8_VECTORS_APPLIED %0d", {count});
    $finish;
  end
endmodule
"""


def vcd_activity(vcd: Path, period_ns: float, vector_count: int = VECTOR_COUNT,
                 harness: str = "tb") -> dict[str, dict]:
    """Toggles and high-time fraction of every `dut.<instance>.<pin>` signal in a VCD."""
    ids = {}
    changes = {}
    scope: list[str] = []
    time = 0
    text = vcd.read_text()
    scale = {"1ps": 1e-3, "10ps": 1e-2, "100ps": 1e-1, "1ns": 1, "10ns": 10}
    unit = re.search(r"\$timescale\s+(\S+)\s+\$end", text)[1]
    window = round(vector_count * period_ns / scale[unit])
    for line in text.splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "$scope":
            scope.append(parts[2])
            continue
        if parts[0] == "$upscope":
            scope.pop()
            continue
        if parts[0] == "$var":
            if len(parts) >= 5 and parts[2] == "1":
                # Icarus gives pins on one net one VCD id, so an id can name several pins.
                if len(scope) == 3 and scope[:2] == [harness, "dut"]:
                    ids.setdefault(parts[3], []).append(f"{scope[2]}/{parts[4]}")
            continue
        if parts[0][0] == "#":
            time = int(parts[0][1:])
            continue
        if parts[0][0] in "01":
            for name in ids.get(parts[0][1:], []):
                changes.setdefault(name, []).append((time, parts[0][0] == "1"))
    activity = {}
    for name, events in changes.items():
        toggles = sum(1 for (_, v0), (_, v1) in pairwise(events) if v0 != v1)
        high = 0
        level = False
        last = 0
        for t, v in events:
            high += (t - last) * level
            level, last = v, t
        high += (window - last) * level
        activity[name] = {"toggles": toggles, "activity": toggles / vector_count, "duty": high / window}
    return activity


def simulate(netlist: Path, cells: dict, work: Path, vectors: Path) -> dict[str, dict]:
    (work / "cells_func.v").write_text(function_models(cells))
    shutil.copyfile(vectors, work / "vectors.txt")
    (work / "tb.v").write_text(TESTBENCH.format(period=int(CONSTRAINTS["clock_period_ns"]),
                                                half=int(CONSTRAINTS["clock_period_ns"] / 2),
                                                count=VECTOR_COUNT))
    run(["iverilog", "-g2012", "-o", "sim.vvp", "tb.v", netlist.name, "cells_func.v"], work, "iverilog.log")
    run(["vvp", "sim.vvp"], work, "vvp.log")
    if f"ADD8_VECTORS_APPLIED {VECTOR_COUNT}" not in (work / "vvp.log").read_text():
        raise SystemExit("gate-level simulation did not apply every vector")
    return vcd_activity(work / "tb.vcd", CONSTRAINTS["clock_period_ns"])


def sta(leg: dict, netlist: Path, activity: dict, work: Path, installed: Path) -> dict:
    """`klt sta` in netlist mode under the shared constraints and the per-pin activity."""
    request = {
        "verilog": netlist.name,
        "hdl_toplevel": "add8",
        "pdk": {"cell_library": leg["cell_library"], "corner": leg["corner"]},
        "constraints": {
            **CONSTRAINTS,
            "power_activity_pins": [
                {"pins": [pin], "activity": round(a["activity"], 6), "duty": round(a["duty"], 6)}
                for pin, a in sorted(activity.items())
            ],
        },
    }
    (work / "sta.request.json").write_text(json.dumps(request, indent=2) + "\n")
    proc = run(
        ["klt", "sta", "--format", "json", "--pdk", PDK_VARIANT, "--pdk-root",
         str(overlay_root(leg, work, installed)), "--work-dir", "sta", "sta.request.json"],
        work, "klt-sta.log",
    )
    report = json.loads(proc.stdout)
    if report["status"] != "ok":
        raise SystemExit(f"klt sta: {report['status']}")
    shutil.rmtree(work / "overlay")
    shutil.rmtree(work / "sta" / "openroad-logs", ignore_errors=True)
    return report


# --- legs and record of the add8 pair -------------------------------------------------------


def leg_summary(name: str, leg: dict, cells: dict, netlist: Path, counts: dict, equivalence: str,
                sta_report: dict, activity: dict) -> dict:
    corner = sta_report if "corners" not in sta_report else {"corner": sta_report["corners"][0], **sta_report["corners"][0]}
    stages = corner["worst_setup_path"]["stages"]["stages"]
    c = CONSTRAINTS
    derived = c["clock_period_ns"] - c["output_delay_ns"] - corner["worst_setup_path"]["slack_ns"] - c["input_delay_ns"]
    path_delay = stages[-1]["path_ns"] - stages[0]["path_ns"]
    if abs(derived - path_delay) > 2e-4:
        raise SystemExit(f"{name}: path delay {path_delay} disagrees with slack-derived {derived}")
    power_mw = corner["power_breakdown_mw"]["total"]
    return {
        "liberty": str(leg["lib"].relative_to(ROOT)),
        "liberty_sha256": sha256(leg["lib"]),
        "netlist": netlist.name,
        "netlist_sha256": sha256(netlist),
        "instance_count": sum(counts.values()),
        "instance_counts_by_type": dict(sorted(counts.items())),
        "area_um2": round(sum(n * cells[t]["area_um2"] for t, n in counts.items()), 6),
        "area_by_type_um2": {t: round(n * cells[t]["area_um2"], 6) for t, n in sorted(counts.items())},
        "equivalence": equivalence,
        "cells_in_liberty": set(counts) <= set(cells),
        "worst_setup_path": {
            "startpoint": corner["worst_setup_path"]["startpoint"],
            "endpoint": corner["worst_setup_path"]["endpoint"],
            "slack_ns": corner["worst_setup_path"]["slack_ns"],
            "arrival_ns": stages[-1]["path_ns"],
            "data_path_delay_ns": round(path_delay, 6),
            "stages": len(stages),
        },
        "power_mw": power_mw,
        "power_breakdown_mw": corner["power_breakdown_mw"],
        "power_basis": corner["power_basis"],
        "energy_pj": round(power_mw * VECTOR_COUNT * c["clock_period_ns"], 6),
        "activity_pins": len(activity),
        "activity_toggles": sum(a["toggles"] for a in activity.values()),
        "max_capacitance_violations": corner["electrical_checks"]["max_capacitance"]["violation_count"],
        "max_transition_violations": corner["electrical_checks"]["max_transition"]["violation_count"],
    }


def render_record(b: dict) -> str:
    r = b["ratios_own_over_baseline"]
    lines = [
        f"# {b['design']} paired post-synthesis benchmark (issue #286)",
        "",
        f"Record written by `flow/benchmark/run_benchmark.py`; `benchmark.json` is the machine-readable",
        f"copy of everything below. Tools: " + ", ".join(f"{k} {v}" for k, v in b["tools"].items()) + ".",
        "", "## Legs", "",
    ]
    for name, leg in b["legs"].items():
        w = leg["worst_setup_path"]
        lines += [
            f"### {name}",
            "",
            f"- Liberty: `{leg['liberty']}` (sha256 `{leg['liberty_sha256']}`)",
            f"- Netlist: `{name}/add8.v` (sha256 `{leg['netlist_sha256']}`), {leg['instance_count']} instances:",
            "  " + ", ".join(f"{k} x{n}" for k, n in leg["instance_counts_by_type"].items()),
            f"- ABC: {leg['abc']['library']}, delay target {leg['abc']['delay_target_ps']} ps,"
            " no driving cell, load, buffering or sizing",
            f"- Equivalence to `rtl/add8.v` (Yosys miter + SAT, cells expanded to their Liberty functions): {leg['equivalence']}",
            f"- Every instantiated cell is defined in the Liberty: {leg['cells_in_liberty']}",
            f"- Mapped cell area: {leg['area_um2']} um2 (sum of counts x Liberty `area`)",
            f"- Worst input-to-output path: {w['startpoint']} -> {w['endpoint']}, data-path delay {w['data_path_delay_ns']} ns",
            f"  ({w['stages']} stages, arrival {w['arrival_ns']} ns, slack {w['slack_ns']} ns under {b['constraints']['clock_period_ns']} ns /"
            f" {b['constraints']['input_delay_ns']} ns / {b['constraints']['output_delay_ns']} ns)",
            f"- Power under {leg['activity_pins']} annotated pins: {leg['power_mw']} mW"
            f" (internal {leg['power_breakdown_mw']['internal']}, switching {leg['power_breakdown_mw']['switching']},"
            f" leakage {leg['power_breakdown_mw']['leakage']}); energy {leg['energy_pj']} pJ",
            f"- max_capacitance / max_transition violations: {leg['max_capacitance_violations']} / {leg['max_transition_violations']}",
            "",
        ]
    mixed = b.get("own_view") in MIXED_LEVEL_VIEWS
    if "own_view_inputs" in b:
        v = b["own_view_inputs"]
        lines += [f"Own view checked against its sidecar before mapping: Liberty sha256 `{v['liberty_sha256']}`,"
                  f" LEF `{v['lef']}` sha256 `{v['lef_sha256']}`, sidecar sha256 `{v['provenance_sha256']}`.", ""]
    if mixed:
        lines += [
            "## Comparison with the spec 0001 rows 10-12 limits (not a spec verdict)", "",
            f"{MIXED_LEVEL_VIEWS[b['own_view']]} Spec 0001 requires both at the same netlist level, so no row here passes or"
            " fails the spec; a verdict needs a matched-level measurement.", "",
            "| Row | Quantity | Own | Baseline | Ratio | Limit | Against the schematic baseline |",
        ]
    else:
        lines += [
            "## Spec rows 10-12 (own / re-characterized baseline)", "",
            "| Row | Quantity | Own | Baseline | Ratio | Target | Verdict |",
        ]
    lines += ["|---|---|---|---|---|---|---|"]
    o, a = b["legs"]["own"], b["legs"]["baseline"]
    rows = [
        ("10", "Mapped cell area (um2)", f"{o['area_um2']}", f"{a['area_um2']}"),
        ("11", f"Energy over {b['stimulus']['vector_count']} seeded vectors (pJ)", f"{o['energy_pj']}", f"{a['energy_pj']}"),
        ("12", "Worst input-to-output data-path delay (ns)", f"{o['worst_setup_path']['data_path_delay_ns']}", f"{a['worst_setup_path']['data_path_delay_ns']}"),
    ]
    words = ("within limit", "over limit") if mixed else ("met", "miss")
    for (row, label, ov, av), key in zip(rows, ("area", "energy", "delay")):
        lines.append(f"| {row} | {label} | {ov} | {av} | {r[key]}x | <= {b['targets'][key]:.2f}x | {words[not b['meets_target'][key]]} |")
    if "own_cells" in b:
        used = b["legs"]["own"]["instance_counts_by_type"]
        lines += [
            "", "## Own-leg cells", "",
            "Cells of the own Liberty, with the netlist their tables were characterized from and the"
            " layout config that gives their area. " + OWN_CELLS_NOTES[b.get("own_view", "ext")],
            "", "| Cell | Instances | Netlist | Layout config |", "|---|---|---|---|",
        ]
        lines += [f"| {name} | {used.get(name, 0)} | {cell['netlist']} | `{cell['layout_config']}` |"
                  for name, cell in sorted(b["own_cells"].items())]
    if "previous" in b:
        prev = b["previous"]
        lines += [
            "", f"## Change from `{prev['record']}`", "",
            # A block written before `inputs` was kept has nothing to compare.
            compare_inputs(prev["inputs"], comparison_inputs(b)) if "inputs" in prev
            else "This record does not hold the earlier record's inputs, so none are compared.", "",
            "| Row | Quantity | Previous own | New own | Previous ratio | New ratio |",
            "|---|---|---|---|---|---|",
        ]
        for (row, label, ov, _), key in zip(rows, ("area", "energy", "delay")):
            lines.append(f"| {row} | {label} | {prev['own'][key]} | {ov} | {prev['ratios'][key]}x | {r[key]}x |")
    lines += [
        "", "## Stimulus and derivation", "",
        f"- Seed {b['stimulus']['seed']}, {b['stimulus']['vector_count']} ordered vectors on a[7:0], b[7:0], cin (`vectors.txt`, one per"
        f" {b['constraints']['clock_period_ns']} ns cycle), window {b['stimulus']['window_ns']} ns.",
        "- The energy window starts with the first vector already applied (t = 0): toggles cover the transitions"
        " between consecutive vectors, and the change from all-zero inputs to the first vector is not counted.",
        f"- Activity source: {b['stimulus']['activity_source']}; per-pin toggle counts and duty in `<leg>/activity.json`,",
        "  annotated to OpenSTA through `klt sta` `constraints.power_activity_pins` (`power_basis.activity_source: pins`).",
        f"- {b['stimulus']['energy_derivation']}.",
        "", "## Reproduction", "",
        "```",
        "PDK_ROOT=<dir containing ihp-sg13g2> python3 flow/benchmark/run_benchmark.py --record <new record dir>"
        + (f" --own-view {b['own_view']}" if "own_view" in b else "")
        + (f" --previous {b['previous']['record']}" if "previous" in b else ""),
        "```",
        "",
        '`flow/README.md` ("add8 benchmark") describes the flow and its limits.',
    ]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scratch", type=Path, default=Path(os.environ.get("TMPDIR", "/tmp")) / "add8-benchmark")
    ap.add_argument("--record", type=Path, required=True, help="record directory to write, or with --check to verify")
    ap.add_argument("--config", type=Path,
                    help="comparison configuration (flow/README.md); without it the documented add8 pair runs")
    ap.add_argument("--check", action="store_true",
                    help="read-only: re-verify an existing comparison or add8 pair record, running no tool")
    ap.add_argument("--record-local", action="store_true",
                    help="with --check: read only the record directory (no PDK, no recorded inputs)")
    ap.add_argument("--own-view", choices=sorted(OWN_VIEWS), default="base",
                    help="the add8 pair's own-leg Liberty and LEF (default: %(default)s)")
    ap.add_argument("--previous", type=Path,
                    help="an earlier add8 record to report the change in figures and ratios against")
    args = ap.parse_args(argv)
    record = args.record.resolve()
    if (args.config or args.check) and (args.own_view != "base" or args.previous):
        ap.error("--own-view and --previous apply to a run of the add8 pair only")
    if args.record_local and not args.check:
        ap.error("--record-local only qualifies --check")
    if args.check:
        if args.config:
            ap.error("--check verifies an existing record from its own config copy; it takes no --config")
        if not record.is_dir():
            ap.error(f"record {str(record)!r} does not exist")
        summary_path = record / "benchmark.json"
        pair = summary_path.is_file() and is_pair_record(json.loads(summary_path.read_text()))
        problems = (check_pair_record if pair else check_record)(record, args.record_local)
        scope = (PAIR_SCOPES if pair else SCOPES)[args.record_local]
        for problem in problems:
            print(problem, file=sys.stderr)
        print(json.dumps({"record": str(record), "status": "pass" if not problems else "fail",
                          "problems": len(problems), "scope": scope}, indent=1))
        return 1 if problems else 0
    scratch_root = args.scratch.resolve()
    if any(c.isspace() for c in str(scratch_root)):
        ap.error(f"scratch path {str(scratch_root)!r} contains whitespace, which `klt sta`'s OpenROAD "
                 "scripts cannot read; pass --scratch (or set TMPDIR) to a path without it")
    if record.exists():
        ap.error(f"record {str(record)!r} already exists; records are never overwritten")
    if scratch_root.is_relative_to(record):
        # Creating the scratch directory would create the record, and publishing would fail.
        ap.error(f"scratch path {str(scratch_root)!r} is the record {str(record)!r} or inside it; "
                 "pass a --scratch outside --record")
    scratch_root.mkdir(parents=True, exist_ok=True)
    # A directory of this invocation's own: concurrent runs and existing files are never touched.
    scratch = Path(tempfile.mkdtemp(prefix="run-", dir=scratch_root))
    record.parent.mkdir(parents=True, exist_ok=True)
    # Beside the destination, so publishing is one rename.
    with tempfile.TemporaryDirectory(prefix=".staging-", dir=record.parent) as holder:
        staged = Path(holder) / "record"
        staged.mkdir()
        if args.config:
            config_path = args.config.resolve()
            summary = build_comparison(staged, scratch, load_config(config_path), config_path)
        else:
            summary = build_record(staged, scratch, args.own_view, args.previous)
        # Fails if another run published a record here in the meantime.
        staged.rename(record)
    if args.config:
        print(json.dumps({"designs": {t: d["ratios"] for t, d in summary["designs"].items()},
                          "control": {t: d["control"] and d["control"]["identical"]
                                      for t, d in summary["designs"].items()}}, indent=1))
    else:
        print(json.dumps({"ratios": summary["ratios_own_over_baseline"], "meets": summary["meets_target"]}, indent=1))
    return 0 if summary["status"] == "pass" else 1


def verify_view(view: str) -> dict:
    """The hashes of an own view's Liberty and LEF, checked against its sidecar before use.

    Only views whose sidecar records them (`HASHED_VIEWS`) are checked. The sidecar
    and the Liberty must both name the selected library (another view's complete
    bundle agrees with itself), and a missing or different hash stops the run, so
    a sidecar never describes other files.
    """
    if view not in HASHED_VIEWS:
        return {}
    leg = OWN_VIEWS[view]
    sidecar = Path(str(leg["lib"]) + ".provenance")
    prov = json.loads(sidecar.read_text())
    lef, = leg["lef"]
    found = {}
    for key, path in (("liberty_sha256", leg["lib"]), ("lef_sha256", lef)):
        found[key] = sha256(path)
        if prov.get(key) != found[key]:
            raise SystemExit(f"{path}: sha256 {found[key]} is not the {key} of {sidecar} ({prov.get(key)})")
    library = leg["lib"].stem
    named = re.search(r"^library \((\w+)\)", leg["lib"].read_text(), re.MULTILINE)
    for path, name in ((sidecar, prov.get("library")), (leg["lib"], named and named[1])):
        if name != library:
            raise SystemExit(f"{path}: names library {name}, not the selected {library}")
    return {**found, "lef": _relative(lef, ROOT), "provenance_sha256": sha256(sidecar),
            "cells": prov["cells"]}


def comparison_inputs(data: dict) -> dict:
    """What an add8 summary records about its inputs, for comparing one record with another."""
    return {
        **{f"{leg} {kind}": data["legs"][leg][f"{kind.lower()}_sha256"]
           for leg in ("baseline", "own") for kind in ("Liberty", "netlist")},
        "RTL": data["rtl"]["sha256"],
        "constraints": data["constraints"],
        "stimulus": data["stimulus"],
        "tool versions": data["tools"],
    }


def compare_inputs(previous: dict, new: dict) -> str:
    """Which recorded inputs are the same in two records and which differ; nothing else is claimed."""
    same = [k for k in new if previous[k] == new[k]]
    differ = [k for k in new if previous[k] != new[k]]
    return (f"Compared from the two records' `benchmark.json`. Same: {', '.join(same) or 'none'}."
            f" Differs: {', '.join(differ) or 'none'}.")


def previous_figures(previous: Path) -> dict:
    """The own-leg figures and ratios of an earlier add8 record, bound to its bytes."""
    path = previous.resolve() / "benchmark.json"
    data = json.loads(path.read_text())
    own = data["legs"]["own"]
    return {
        "record": _relative(previous.resolve(), ROOT),
        "benchmark_sha256": sha256(path),
        "own": {"area": own["area_um2"], "energy": own["energy_pj"],
                "delay": own["worst_setup_path"]["data_path_delay_ns"]},
        "ratios": data["ratios_own_over_baseline"],
        "inputs": comparison_inputs(data),
    }


def build_record(record: Path, scratch: Path, own_view: str = "base", previous: Path | None = None) -> dict:
    """Run both legs, writing every record file into `record`; returns `benchmark.json`'s content."""
    earlier = previous_figures(previous) if previous else None
    verified = verify_view(own_view)  # before any tool maps with the view
    vectors = write_vectors(record / "vectors.txt")
    tools = {
        "yosys": tool_version(["yosys", "-V"], r"Yosys (\S+)"),
        "openroad": tool_version(["openroad", "-version"], r"(\S[^\n]*?)\s*(?:\n|$)"),
        "klt": tool_version(["klt", "--version"], r"klt (\S+)"),
        "iverilog": tool_version(["iverilog", "-V"], r"Icarus Verilog version (\S+)"),
    }
    installed = installed_pdk(scratch)
    legs = {}
    for name, leg in {**LEGS, "own": OWN_VIEWS[own_view]}.items():
        work = scratch / name
        work.mkdir()
        cells = liberty_cells(leg["lib"])
        out = record / name
        out.mkdir()
        netlist = synthesize(cells, work)
        for generated in ("cells.genlib", "synthesize.ys", "yosys.log"):
            shutil.copyfile(work / generated, out / generated)
        shutil.copyfile(netlist, out / "add8.v")
        counts = netlist_cells(netlist, cells, work)
        equivalence = prove_equivalent(netlist, cells, work)
        shutil.copyfile(work / "equiv.ys", out / "equiv.ys")
        shutil.copyfile(work / "equiv.log", out / "equiv.log")
        activity = simulate(out / "add8.v", cells, work, record / "vectors.txt")
        (out / "activity.json").write_text(json.dumps(activity, indent=1, sort_keys=True) + "\n")
        shutil.copyfile(work / "tb.v", out / "tb.v")
        shutil.copyfile(work / "cells_func.v", out / "cells_func.v")
        report = sta(leg, out / "add8.v", activity, work, installed)
        (out / "sta.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        shutil.copyfile(work / "sta.request.json", out / "sta.request.json")
        for generated in sorted((work / "sta").glob("*.tcl")):
            shutil.copyfile(generated, out / generated.name)
        legs[name] = leg_summary(name, leg, cells, out / "add8.v", counts, equivalence, report, activity)
        legs[name]["abc"] = {"library": "genlib generated from the leg's Liberty (cell area and function, "
                                        "unit pin delay)", "driving_cell": None, "load_ff": None,
                             "buffering_sizing": False, "delay_target_ps": ABC_DELAY_TARGET_PS}
    own, base = legs["own"], legs["baseline"]
    exact = {
        "area": own["area_um2"] / base["area_um2"],
        "energy": own["energy_pj"] / base["energy_pj"],
        "delay": own["worst_setup_path"]["data_path_delay_ns"] / base["worst_setup_path"]["data_path_delay_ns"],
    }
    ratios = {k: round(v, 4) for k, v in exact.items()}
    summary = {
        "schema_version": 1,
        "kind": "generic",
        "status": "pass" if all(l["equivalence"] == "equivalent" and l["cells_in_liberty"] for l in legs.values()) else "fail",
        "design": "add8",
        "rtl": {"path": str(RTL.relative_to(ROOT)), "sha256": sha256(RTL)},
        "corner": "tt / 1.20 V / 25 C",
        "tools": tools,
        "constraints": CONSTRAINTS,
        "stimulus": {"seed": SEED, "vector_count": VECTOR_COUNT, "first_vector": vectors[0],
                     "last_vector": vectors[-1], "inputs": ["a[7:0]", "b[7:0]", "cin"],
                     "activity_source": "zero-delay gate-level simulation (Icarus), functional toggles, no glitching",
                     "window_ns": VECTOR_COUNT * CONSTRAINTS["clock_period_ns"],
                     "energy_derivation": "energy_pj = power_breakdown_mw.total * vector_count * clock_period_ns (mW*ns = pJ)"},
        "legs": legs,
        "ratios_own_over_baseline": ratios,
        "targets": TARGETS,
        "meets_target": {k: exact[k] <= TARGETS[k] for k in exact},
    }
    if own_view != "base":
        summary["own_view"] = own_view
        if verified:
            if verify_view(own_view) != verified or own["liberty_sha256"] != verified["liberty_sha256"]:
                raise SystemExit(f"the {own_view} view changed while it was being benchmarked")
            summary["own_cells"] = verified.pop("cells")
            summary["own_view_inputs"] = verified
        else:
            sidecar = Path(str(OWN_VIEWS[own_view]["lib"]) + ".provenance")
            summary["own_cells"] = json.loads(sidecar.read_text())["cells"]
    if earlier:
        summary["previous"] = earlier
    (record / "benchmark.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    (record / "RECORD.md").write_text(render_record(summary))
    return summary


if __name__ == "__main__":
    sys.exit(main())
