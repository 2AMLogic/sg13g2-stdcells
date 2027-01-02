#!/usr/bin/env python3
"""Place and route the recorded add8 own leg on the tie-column LEF (issue #565).

    PDK_ROOT=<dir containing ihp-sg13g2> python3 flow/add8-route/run.py [--record ID]
        [--views {tie,row-setback}]

`--views` picks the frozen LEF, Liberty and drawings: `tie` (default, issue #565)
or `row-setback`, the masters of issue #571 (issue #572), built by
`setback_views.py`. The netlist is the same for both. The `row-setback` path also
draws a power grid and runs gate-level `klt lvs` and supply `klt erc` on the
streamed layout (issue #588); the `tie` path draws none.

Writes a new `flow/records/<ID>/` (default `<UTC date>-<short HEAD>`): the
OpenROAD log, placed and routed DEF, router violation report, the streamed GDS,
both `klt drc` reports, `route.json` and `RECORD.md`. An existing record is
never written into. A run that fails after the directory is claimed leaves its
diagnostics there with a `fail` verdict. The views and netlist must be the ones
the synthesis benchmark recorded. A missing, mismatched or hung streamout or DRC
dependency blocks the stages that use it, never the routing verdict. DRC, LVS and
ERC results are recorded as they are and do not enter that verdict either.

Needs `openroad` (the Docker wrapper, so the record lies under the repository),
`klayout` and `klt` on PATH. It is not a spec verdict.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SOURCE = REPO / "flow/records/20261231-b7c841a"
NETLIST = SOURCE / "own/add8.v"
BENCHMARK = SOURCE / "benchmark.json"
# Frozen copies of the benchmarked view revision and its five drawn cells:
# `views/` and `layout/` move on as the library grows.
MAXIMAL_TEMPLATE = REPO / "layout/tie/drc/sg13g2_a21oi_1.maximal.request.json"
MAXIMAL_CATEGORIES = REPO / "layout/pilot/drc/sg13g2_maximal.categories.txt"
CONTROL_GDS = REPO / "layout/tie/control/gds/sg13g2_a21oi_1.gds"
UNAVAILABLE = "unavailable"
# --views name -> (frozen input directory, LEF/Liberty file stem, issue)
VIEW_SETS = {"tie": (HERE / "inputs", "sg13g2_stdcells_add8_tie", 565),
             "row-setback": (HERE / "inputs/row-setback", "sg13g2_stdcells_add8_setback", 588)}
# The supply checks of the row-setback path (issue #588): the ERC spec, the
# netlists whose `.subckt` lines give `klt lvs` each master's pins, and the same
# route without a grid, which both checks must fail.
ERC_SPEC = HERE / "erc-spec.json"
NO_GRID_GDS = REPO / "flow/records/20270101-9f0018d/add8.gds"
# The masters of issue #571 as its record verified them (layout/row-setback/RECORD.md).
SETBACK_GDS = {
    "sg13g2_a21oi_1": "fec523967d6f4a5c9566a8708fa6ee490e4f0a86750f9ccf0365aa64db218cd6",
    "sg13g2_inv_1": "4ec84ff20cb63f2c9b9c0aaccd86a07e7b7729f6d63a8a3dd3247c02acc62722",
    "sg13g2_nand2_1": "77fc4491d3f12960f36233202c9c8f803757fb7f52e244dfb8c8fdfc8d9aa6fd",
    "sg13g2_nor2_1": "0d40b209a4714b21428dff4dd7103d5b06a30512eb0ae5c94d18786bddd74ebd",
    "sg13g2_o21ai_1": "f8b7ca242c631d76a19751a24c71213a46ef54990e48521772f79bbf480c7435",
}
PIN_ORDER = {name: REPO / "layout/row-setback" / ("o21ai" if "o21ai" in name else "")
             / f"lvs/netlists/{name}.spice" for name in SETBACK_GDS}


def select_views(name: str) -> None:
    """Point the run at one frozen input set; every path follows from `name`."""
    global INPUTS, CELL_LEF, LIBERTY, PROVENANCE, ISSUE, VIEWS
    INPUTS, stem, ISSUE = VIEW_SETS[name]
    CELL_LEF = INPUTS / f"{stem}.lef"
    LIBERTY = INPUTS / f"{stem}_tt_1p20v_25c.lib"
    PROVENANCE = Path(str(LIBERTY) + ".provenance")
    VIEWS = name


select_views("tie")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def netlist_masters(text: str) -> dict[str, str]:
    """instance name -> master, for every standard-cell instance."""
    return {name: master for master, name in
            re.findall(r"^\s*(sg13g2_\w+)\s+(\S+)\s*\(", text, re.M)}


def parse_def(text: str) -> dict:
    """Rows and placed components of a DEF, in database units."""
    rows = {int(y): {"name": name, "orient": orient} for name, y, orient in
            re.findall(r"^ROW\s+(\S+)\s+\S+\s+-?\d+\s+(-?\d+)\s+(\S+)", text, re.M)}
    section = re.search(r"^COMPONENTS\s+\d+\s*;(.*?)^END COMPONENTS", text, re.M | re.S)
    components = {}
    for name, master, x, y, orient in re.findall(
            r"-\s+(\S+)\s+(\S+)[^;]*?\+\s+(?:PLACED|FIXED)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s+(\S+)\s*;",
            section.group(1) if section else ""):
        components[name] = {"master": master, "x": int(x), "y": int(y), "orient": orient}
    return {"rows": rows, "components": components}


def placement_figures(placed: dict, widths: dict[str, int], site: int) -> dict:
    """Occupied rows and the horizontal neighbour gaps, in sites."""
    by_row: dict[int, list] = {}
    for component in placed["components"].values():
        by_row.setdefault(component["y"], []).append(component)
    gaps: dict[int, int] = {}
    for cells in by_row.values():
        cells.sort(key=lambda c: c["x"])
        for left, right in zip(cells, cells[1:]):
            gap = (right["x"] - left["x"] - widths[left["master"]]) // site
            gaps[gap] = gaps.get(gap, 0) + 1
    occupied = sorted(by_row)
    return {
        "rows_in_floorplan": len(placed["rows"]),
        "rows_occupied": len(occupied),
        "occupied_rows": [{"y_um": y / 1000, "row": placed["rows"][y]["name"],
                           "orient": placed["rows"][y]["orient"], "instances": len(by_row[y])}
                          for y in occupied],
        "orientations": {o: sum(c["orient"] == o for c in placed["components"].values())
                         for o in sorted({c["orient"] for c in placed["components"].values()})},
        "neighbour_gaps_sites": {str(k): gaps[k] for k in sorted(gaps)},
    }


def special_nets(text: str) -> dict[str, dict]:
    """Use, shapes per layer and Metal1 row rails of each net in a DEF's SPECIALNETS."""
    section = re.search(r"^SPECIALNETS\s+\d+\s*;(.*?)^END SPECIALNETS", text, re.M | re.S)
    nets = {}
    for name, body in re.findall(r"^\s*-\s+(\S+)(.*?);", section.group(1) if section else "", re.M | re.S):
        layers: dict[str, int] = {}
        for layer in re.findall(r"(?:ROUTED|NEW)\s+(\S+)\s+[1-9]\d*\s", body):
            layers[layer] = layers.get(layer, 0) + 1
        use = re.search(r"\+ USE (\S+)", body)
        nets[name] = {"use": use.group(1) if use else None, "shapes_by_layer": layers, "rails": [
            {"y": int(y), "x": [int(x1), int(x2)], "width": int(width)} for width, x1, y, x2, y2 in re.findall(
                r"Metal1 (\d+) \+ SHAPE FOLLOWPIN \( (-?\d+) (-?\d+) \) \( (-?\d+) (-?\d+) \)", body) if y == y2]}
    return nets


def rows_without_rail(text: str, nets: dict[str, dict], height: int = 3360) -> list[str]:
    """`ROW/NET` for each row edge not covered over its whole width by one rail of
    that net: VSS at the bottom of an N row and the top of an FS one, VDD opposite."""
    missing = []
    for name, x, y, orient, count, step in re.findall(
            r"^ROW\s+(\S+)\s+\S+\s+(-?\d+)\s+(-?\d+)\s+(\S+)\s+DO\s+(\d+)\s+BY\s+1\s+STEP\s+(\d+)", text, re.M):
        left, right, bottom = int(x), int(x) + int(count) * int(step), int(y)
        edges = {"VSS": bottom, "VDD": bottom + height}
        if orient == "FS":
            edges = {"VDD": bottom, "VSS": bottom + height}
        for net, edge in sorted(edges.items()):
            if not any(rail["y"] == edge and rail["x"][0] <= left and rail["x"][1] >= right
                       for rail in nets.get(net, {}).get("rails", [])):
                missing.append(f"{name}/{net}")
    return missing


def support_masters(lef: str) -> dict[str, list[str]]:
    """The LEF's filler, tap and endcap macros, by their CLASS."""
    classes = re.findall(r"^MACRO\s+(\S+)\s+CLASS\s+([^;]+?)\s*;", lef, re.M)
    return {kind: [name for name, text in classes if text.startswith(prefix)] for kind, prefix in
            (("filler", "CORE SPACER"), ("tap", "CORE WELLTAP"), ("endcap", "ENDCAP"))}


def power_grid(log: str, routed: str | None, lef: str) -> dict:
    """The supply network of the routed DEF; `unavailable` where the run did not reach it."""
    off = log_figure(log, "supply_pins_off_net")
    grid = {"masters": support_masters(lef),
            "supply_pins_off_net": UNAVAILABLE if off is None else int(off),
            "connected": log_figure(log, "power_grid_connected") == "1",
            "special_nets": UNAVAILABLE, "rows_without_rail": UNAVAILABLE,
            "rail_via_pads_extended": {net: int(log_figure(log, f"rail_via_pads_extended_{net}") or 0)
                                       for net in ("VDD", "VSS")}}
    if routed is not None:
        grid["special_nets"] = special_nets(routed)
        grid["rows_without_rail"] = rows_without_rail(routed, grid["special_nets"])
    return grid


def straddling_rows(violations: list[dict], row_ys: list[int]) -> int:
    """Violations whose marker box spans a boundary between two rows."""
    inner = sorted(row_ys)[1:]
    return sum(any(v["bbox"]["bottom"] < y < v["bbox"]["top"] for y in inner) for v in violations)


def lef_widths(text: str) -> dict[str, int]:
    return {m: round(float(w) * 1000) for m, w in
            re.findall(r"^MACRO\s+(\S+).*?^\s*SIZE\s+([\d.]+)\s+BY", text, re.M | re.S)}


def log_figure(log: str, key: str):
    found = re.findall(rf"^ROUTE {key} = (\S+)\s*$", log, re.M)
    return found[-1] if found else None


def log_metrics(log: str, report: str | None) -> dict:
    """Every figure of the OpenROAD session; `unavailable` when not produced."""
    def number(value, kind=int):
        return UNAVAILABLE if value is None else kind(value)

    # pin access reports twice: in the explicit stage and again in the router.
    parts = re.split(r"^ROUTE stage = (\S+)[^\n]*$", log, flags=re.M)
    sections = dict(zip(parts[1::2], parts[2::2]))

    def in_stage(stage, pattern):
        found = re.findall(pattern, sections.get(stage, ""), re.M)
        return found[-1] if found else None

    stages = re.findall(r"^ROUTE stage = (\S+)", log, re.M)

    def check(stage, passed):
        """True/False once the stage was entered, else `unavailable`."""
        return passed if passed or stage in stages else UNAVAILABLE

    wires = re.findall(r"^Total wire length = (\d+(?:\.\d+)?) um", log, re.M)
    return {
        "last_stage": log_figure(log, "stage") or UNAVAILABLE,
        "placement_legal": check("check_placement", log_figure(log, "placement_legal") == "1"),
        "instances": number(log_figure(log, "instances")),
        "core_area_um2": number(log_figure(log, "core_area_um2"), float),
        "die_area_um2": number(log_figure(log, "die_area_um2"), float),
        "instance_area_um2": number(log_figure(log, "instance_area_um2"), float),
        "std_cell_pins": number(in_stage("detailed_route", r"^#stdCellPinCnt\s*=\s*(\d+)")),
        "std_cell_pins_without_access_point":
            number(in_stage("detailed_route", r"^#stdCellPinNoAp\s*=\s*(\d+)")),
        "pin_access_stage_pins_without_access_point":
            number(in_stage("pin_access", r"^#stdCellPinNoAp\s*=\s*(\d+)")),
        "detail_route_complete": check("detailed_route", "DRT-0198] Complete detail routing" in log),
        "design_is_routed": number(log_figure(log, "design_is_routed")),
        "signal_nets": number(log_figure(log, "signal_nets")),
        "unrouted_signal_nets": number(log_figure(log, "unrouted_signal_nets")),
        "drt_violations": number(log_figure(log, "drt_violations")),
        "drc_report_violations": UNAVAILABLE if report is None else report.count("violation type"),
        "wirelength_um": number(wires[-1] if wires and "DRT-0198]" in log else None, float),
        "errors": re.findall(r"^\[ERROR [^\n]*|^Error: [^\n]*", log, re.M),
    }


def route_verdict(metrics: dict, exit_status: int, placement_matches: bool) -> str:
    passed = (exit_status == 0 and placement_matches is True and metrics["detail_route_complete"] is True
              and metrics["placement_legal"] is True and metrics["design_is_routed"] == 1
              and metrics["std_cell_pins_without_access_point"] == 0
              and metrics["pin_access_stage_pins_without_access_point"] == 0
              and metrics["unrouted_signal_nets"] == 0 and metrics["drt_violations"] == 0
              and metrics["drc_report_violations"] == 0)
    return "pass" if passed else "fail"


def claim_record(records: Path, record_id: str) -> Path:
    """Create the record directory; refuse, touching nothing, if it exists."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", record_id):
        raise SystemExit(f"bad record id {record_id!r}")
    record = records / record_id
    try:
        record.mkdir()
    except FileExistsError:
        raise SystemExit(f"refusing to write into existing {record} (records are append-only)")
    return record


def command(argv: list[str], timeout: int = 1800) -> subprocess.CompletedProcess:
    return subprocess.run(argv, cwd=REPO, capture_output=True, text=True, timeout=timeout)


def first_line(argv: list[str]) -> str:
    return command(argv, 600).stdout.strip().splitlines()[0].strip()


def tool_version(argv: list[str]) -> str:
    """The tool's version line, `unavailable` if it is missing, hung or silent."""
    try:
        return first_line(argv)
    except (OSError, subprocess.SubprocessError, IndexError):
        return UNAVAILABLE


def check_recorded_inputs(benchmark: dict) -> None:
    """Refuse views or a netlist other than the ones the benchmark recorded."""
    views = benchmark["own_view_inputs"]
    for path, expected in ((CELL_LEF, views["lef_sha256"]), (LIBERTY, views["liberty_sha256"]),
                           (PROVENANCE, views["provenance_sha256"]),
                           (NETLIST, benchmark["legs"]["own"]["netlist_sha256"])):
        if sha256(path) != expected:
            raise SystemExit(f"{path.name} differs from the one recorded in "
                             f"{BENCHMARK.relative_to(REPO)}")


def check_setback_inputs(benchmark: dict) -> None:
    """The benchmarked netlist, the #571 masters, and views matching their sidecar."""
    sidecar = json.loads(PROVENANCE.read_text())
    if sha256(NETLIST) != benchmark["legs"]["own"]["netlist_sha256"]:
        raise SystemExit(f"{NETLIST.name} differs from the one recorded in {BENCHMARK.relative_to(REPO)}")
    if {name: cell["gds_sha256"] for name, cell in sidecar["cells"].items()} != SETBACK_GDS:
        raise SystemExit(f"{PROVENANCE.name} does not name the five masters of issue #571")
    for path, key in ((CELL_LEF, "lef_sha256"), (LIBERTY, "liberty_sha256")):
        if sha256(path) != sidecar[key]:
            raise SystemExit(f"{path.name} differs from the one its sidecar records")
    if not sidecar.get("timing_basis"):
        raise SystemExit(f"{PROVENANCE.name} does not say where the Liberty's tables come from")


def blocked(blocker: str) -> dict:
    return {"status": "blocked", "blocker": blocker}


def guarded(stage) -> dict:
    """Run one post-route stage; a missing or hung dependency only blocks it."""
    try:
        return stage()
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
        return blocked(f"{type(error).__name__}: {error}")


def drc_summary(report: Path, run: subprocess.CompletedProcess, row_ys: list[int]) -> dict:
    try:
        data = json.loads(report.read_text())
        summary = {"status": data["status"], "violation_count": data["violation_count"],
                   "rule_counts": data["rule_counts"], "exit_status": run.returncode,
                   "straddling_a_row_boundary": straddling_rows(data["violations"], row_ys),
                   "report": report.name}
        if "negative_control" in data:
            summary["negative_control"] = data["negative_control"]["status"]
        return summary
    except (OSError, ValueError, KeyError):
        return {"status": "blocked", "exit_status": run.returncode,
                "blocker": (run.stderr or run.stdout).strip()[-2000:]}


def maximal_deck(variant: Path) -> Path:
    return variant / "libs.tech/klayout/tech/drc/rule_decks/sg13g2_maximal.drc"


def pdk_metadata(variant: Path) -> dict:
    """Version and store digest of the PDK install; unreadable metadata is a diagnostic."""
    version, digest, diagnostics = None, None, []

    def diagnose(path, error):
        diagnostics.append(f"unreadable $PDK_ROOT/{variant.name}/{path.name}: {type(error).__name__}")

    store = variant / ".pdk-store.json"
    if store.is_file():
        try:
            stamp = json.loads(store.read_text())
            if not isinstance(stamp, dict):
                raise ValueError("not an object")
            version, digest = stamp.get("version"), stamp.get("sha256")
        except (OSError, ValueError) as error:
            diagnose(store, error)
    fetched = variant / ".fetched-version"
    if not version and fetched.is_file():
        try:
            version = fetched.read_text().strip()
        except (OSError, ValueError) as error:
            diagnose(fetched, error)
    # without klt's install-source prefix (`store:`, `fetched:`), as the benchmark records it
    return {"version": str(version).split(":", 1)[-1] if version else "unknown",
            "store_sha256": digest or "unknown", "diagnostics": diagnostics}


def stream_out(record: Path, variant: Path, masters: dict[str, Path], drawings: dict[str, str],
               census: dict[str, int], scratch: Path) -> dict:
    """Stream the routed DEF to GDS, from the drawings the Liberty sidecar names."""
    routed = record / "add8.routed.def"
    if not routed.is_file():
        return blocked("no routed DEF")
    layer_map = variant / "libs.tech/klayout/tech/sg13g2.map"
    if not layer_map.is_file():
        return blocked(f"no stream layer map at {layer_map}")
    for name, path in sorted(masters.items()):
        if not path.is_file():
            return blocked(f"no drawing {path.name}")
        if sha256(path) != drawings[name]:
            return blocked(f"{path.name} is not the drawing the Liberty sidecar names")
    gds = record / "add8.gds"
    # KLayout expands `$` in the names it is given: hand it copies, as for OpenROAD.
    tech_lef = shutil.copyfile(variant / "libs.ref/sg13g2_stdcell/lef/sg13g2_tech.lef", scratch / "sg13g2_tech.lef")
    layer_map = shutil.copyfile(layer_map, scratch / "sg13g2.map")
    job = scratch / "stream.json"
    job.write_text(json.dumps({
        "def": str(routed), "out": str(gds), "report": str(scratch / "stream-report.json"),
        "tech_lef": str(tech_lef),
        "cell_lef": str(CELL_LEF), "map": str(layer_map),
        "masters": {name: str(path) for name, path in masters.items()},
        "well_regions": VIEWS == "row-setback",
    }))
    run = command(["klayout", "-b", "-r", str(HERE / "stream.py"), "-rd", f"job={job}"])
    if run.stdout or run.stderr:
        (record / "stream.log").write_text(run.stdout + run.stderr)
    done = scratch / "stream-report.json"
    if run.returncode != 0 or not gds.is_file() or not done.is_file():
        return blocked((run.stderr or run.stdout).strip()[-2000:])
    stream = json.loads(done.read_text())
    if stream["placed_masters"] != census:
        return blocked(f"streamed masters differ: {stream['placed_masters']}")
    stream.update(status="ok", gds=gds.name, gds_sha256=sha256(gds))
    return stream


def curated_drc(record: Path, row_ys: list[int]) -> dict:
    rel = record.relative_to(REPO)
    run = command(["klt", "drc", str(rel / "add8.gds"), "--deck", "sg13g2", "--top", "add8",
                   "--portable-paths", "-o", str(rel / "drc-curated.json")])
    return drc_summary(record / "drc-curated.json", run, row_ys)


def maximal_drc(record: Path, variant: Path, scratch: Path, row_ys: list[int]) -> dict:
    """The maximal deck, with the pinned deck hash and category list of the
    committed per-cell requests, and their failing cell as negative control
    (its top renamed: the klayout engine shares the run's top cell name)."""
    deck = maximal_deck(variant)
    if not deck.is_file():
        return blocked(f"no maximal deck at {deck}")
    template = json.loads(MAXIMAL_TEMPLATE.read_text())
    control = record / "drc-control.gds"
    rename = scratch / "rename.py"
    rename.write_text("import pya\nl = pya.Layout()\nl.read(src)\nl.top_cell().name = 'add8'\nl.write(dst)\n")
    run = command(["klayout", "-b", "-r", str(rename), "-rd", f"src={CONTROL_GDS}", "-rd", f"dst={control}"])
    if run.returncode != 0 or not control.is_file():
        return blocked(f"negative control not written: {(run.stderr or run.stdout).strip()[-2000:]}")
    request = {key: template[key] for key in
               ("schema", "engine", "deck_file", "min_klayout_version", "expect_deck_hash",
                "negative_control_categories")}
    request.update(file="add8.gds", top="add8", deck_vars={"topcell": "add8"}, timeout_s=900,
                   negative_control=control.name,
                   expect_rule_categories_file=os.path.relpath(MAXIMAL_CATEGORIES, record),
                   output="drc-maximal.json", portable_paths=True)
    (record / "drc-maximal.request.json").write_text(json.dumps(request, indent=2) + "\n")
    run = command(["klt", "drc", str(record.relative_to(REPO) / "drc-maximal.request.json")])
    return drc_summary(record / "drc-maximal.json", run, row_ys)


def stream_and_check(record: Path, variant: Path, masters: dict[str, Path], drawings: dict[str, str],
                     census: dict[str, int], scratch: Path, row_ys: list[int]) -> tuple[dict, dict]:
    """Stream the routed DEF to GDS, then run each deck on it independently."""
    stream = guarded(lambda: stream_out(record, variant, masters, drawings, census, scratch))
    if stream["status"] != "ok":
        no_gds = blocked(f"no streamed GDS: {stream['blocker']}")
        return stream, {"curated": no_gds, "maximal": no_gds}
    return stream, {"curated": guarded(lambda: curated_drc(record, row_ys)),
                    "maximal": guarded(lambda: maximal_drc(record, variant, scratch, row_ys))}


def report_of(path: Path, run: subprocess.CompletedProcess) -> dict:
    """Keep a klt report printed on stdout; klt exits non-zero on a finding."""
    data = json.loads(run.stdout) if run.stdout.strip() else {}
    if "status" not in data:
        raise ValueError((run.stderr or run.stdout).strip()[-2000:] or "no report")
    path.write_text(run.stdout)
    return data


def gate_lvs(record: Path, gds: Path, prefix: str = "") -> dict:
    """Gate-level LVS of `gds` against the frozen netlist, supplies included."""
    spice = record / f"{prefix}add8.gate.spice"
    run = command(["klt", "extract", str(gds.relative_to(REPO)), "--deck", "sg13g2", "--top", "add8",
                   "--abstract-cells", "sg13g2_*", "--def-net-names", "-o", str(spice.relative_to(REPO)),
                   "--format", "json"])
    if run.returncode != 0 or not spice.is_file():
        return blocked(f"klt extract: {(run.stderr or run.stdout).strip()[-2000:]}")
    (record / f"{prefix}extract.json").write_text(run.stdout)
    request = record / f"{prefix}lvs.request.json"
    request.write_text(json.dumps({
        "layout": {"netlist": spice.name, "top": "add8"},
        "reference": {"netlist": os.path.relpath(NETLIST, record), "top": "add8", "form": "gate-level-verilog",
                      "pin_order_files": [os.path.relpath(PIN_ORDER[n], record) for n in sorted(PIN_ORDER)]},
        # by name, so that exchanged supplies fail too, not only inconsistent ones
        "options": {"power_connectivity": {"expected_nets": {"VDD": "VDD", "VSS": "VSS"}}},
    }, indent=2) + "\n")
    run = command(["klt", "lvs", str(request.relative_to(REPO)), "--format", "json"])
    data = report_of(record / f"{prefix}lvs.json", run)
    power = data["power_connectivity"]
    errors = [m for m in data["mismatches"] if m.get("severity") == "error"]
    return {"status": data["status"], "power_connectivity": power["status"], "power_pins": power["power_pins"],
            "instances": power["instance_count"], "first_mismatch": (errors + power["findings"] + [None])[0],
            "exit_status": run.returncode, "report": f"{prefix}lvs.json"}


def supply_erc(record: Path, gds: Path, top: str, name: str) -> dict:
    """`klt erc` with the spec copied beside the report, antenna rules from the PDK."""
    run = command(["klt", "erc", str(gds.relative_to(REPO)), str((record / "erc-spec.json").relative_to(REPO)),
                   "--top", top, "--deck", "sg13g2", "--pdk", "ihp-sg13g2", "--omit-antenna-tables", "--format", "json"])
    data = report_of(record / name, run)
    coverage = data["erc_coverage"]
    ties = [t["name"] for t in json.loads(ERC_SPEC.read_text())["ties"]]

    def graded(tie):
        entry = f'erc.missing_tie:["{tie}"]'
        return next((key for key in ("checked", "skipped", "inapplicable", "unknown")
                     if any(entry in str(item) for item in coverage[key])), "absent")

    counts: dict[str, int] = {}
    for finding in data["erc_findings"]:
        counts[finding["rule"]] = counts.get(finding["rule"], 0) + 1
    return {"status": data["erc_status"], "antenna_status": data["status"], "findings": counts,
            "islands": {net["name"]: net["matched_islands"] for net in data["nets"]},
            "ties": {tie: graded(tie) for tie in ties}, "exit_status": run.returncode, "report": name}


def supply_checks(record: Path, stream: dict, masters: dict[str, Path]) -> dict:
    """LVS and ERC of the new stream; the no-grid stream and each master alone as controls."""
    shutil.copyfile(ERC_SPEC, record / "erc-spec.json")
    gds = record / "add8.gds"
    no_gds = blocked(f"no streamed GDS: {stream.get('blocker')}") if stream["status"] != "ok" else None
    return {
        "lvs": no_gds or guarded(lambda: gate_lvs(record, gds)),
        "erc": no_gds or guarded(lambda: supply_erc(record, gds, "add8", "erc.json")),
        "no_grid_lvs": guarded(lambda: gate_lvs(record, NO_GRID_GDS, "no-grid-")),
        "no_grid_erc": guarded(lambda: supply_erc(record, NO_GRID_GDS, "add8", "no-grid-erc.json")),
        "cells_erc": {name: guarded(lambda: supply_erc(record, masters[name], name, f"{name}.erc.json"))
                      for name in sorted(masters)},
    }


def input_hashes(variant: Path, masters: dict[str, Path]) -> dict:
    """sha256 of every input; `unavailable` for a file that cannot be read."""
    def digest(path):
        try:
            return sha256(path)
        except OSError:
            return UNAVAILABLE

    paths = [NETLIST, BENCHMARK, CELL_LEF, LIBERTY, PROVENANCE, *[masters[m] for m in sorted(masters)],
             HERE / "run.py", HERE / "route.tcl", HERE / "stream.py",
             MAXIMAL_TEMPLATE, MAXIMAL_CATEGORIES, CONTROL_GDS]
    if VIEWS == "row-setback":
        paths += [HERE / "setback_views.py", ERC_SPEC, NO_GRID_GDS, *PIN_ORDER.values()]
    hashes = {str(p.relative_to(REPO)): digest(p) for p in paths}
    for path in (variant / "libs.ref/sg13g2_stdcell/lef/sg13g2_tech.lef",
                 variant / "libs.tech/klayout/tech/sg13g2.map", maximal_deck(variant)):
        hashes[f"$PDK_ROOT/{path.relative_to(variant.parent)}"] = digest(path)
    return dict(sorted(hashes.items()))


def render_supply(data: dict) -> str:
    """The power grid, LVS and ERC sections of a row-setback record (issue #588)."""
    grid, checks, stream = data["power_grid"], data["supply_checks"], data["streamout"]
    nets = grid["special_nets"] if isinstance(grid["special_nets"], dict) else {}

    def net_row(name):
        net = nets.get(name)
        if net is None:
            return f"| {name} | not in `SPECIALNETS` | | |"
        layers = ", ".join(f"{k} x{v}" for k, v in sorted(net["shapes_by_layer"].items()))
        widths = ", ".join(str(w / 1000) for w in sorted({rail["width"] for rail in net["rails"]}))
        return f"| {name} | {net['use']} | {len(net['rails'])} x {widths or '-'} um | {layers} |"

    gaps = grid["rows_without_rail"]
    if gaps == UNAVAILABLE:
        rails = "Rails: unavailable (no routed DEF)."
    elif gaps:
        rails = f"**Row edges without a full-width rail:** {', '.join(gaps)}."
    else:
        rails = ("Every row has one unbroken Metal1 VDD rail and one VSS rail over its whole width, "
                 "so both cross every gap between cells.")
    masters = ", ".join(f"{kind}: {', '.join(names) or 'none'}" for kind, names in grid["masters"].items())

    def lvs(result):
        if result["status"] == "blocked":
            return f"could not run: {result['blocker']} | "
        first = result["first_mismatch"]
        text = "" if first is None else str(first.get("description", first)).replace("|", "/").split(" -- ")[0]
        return f"`{result['status']}` | `{result['power_connectivity']}`{f' ({text})' if text else ''}"

    def erc(result):
        if result["status"] == "blocked":
            return f"could not run: {result['blocker']} | | | "
        found = ", ".join(f"{k} x{v}" for k, v in sorted(result["findings"].items())) or "none"
        ties = ", ".join(f"{k} {v}" for k, v in result["ties"].items())
        return f"`{result['status']}` | {found} | {result['islands']['VDD']} / {result['islands']['VSS']} | {ties}"

    def tie_findings(result):
        return None if result["status"] == "blocked" else result["findings"].get("erc.missing_tie", 0)

    routed, no_grid = tie_findings(checks["erc"]), tie_findings(checks["no_grid_erc"])
    alone = [tie_findings(result) for result in checks["cells_erc"].values()]
    checked = checks["erc"]["status"] != "blocked" and set(checks["erc"]["ties"].values()) == {"checked"}
    if routed == 0 and checked and alone and all(alone):
        disposition = (
            "**`erc.missing_tie` clears in this parent.** Each of the five masters alone reports it on VSS: its\n"
            "n-well spans the cell, which cuts the strip above it off from the tapped substrate. In the routed\n"
            "block both ties are checked and there is no finding.")
        if no_grid == 0:
            disposition += (" It is also absent from the same placement without\na grid: "
                            "the placement clears it, where substrate continues around the n-wells, not the grid.")
    else:
        disposition = (f"`erc.missing_tie` findings: routed block {routed}, no-grid block {no_grid}, "
                       f"masters alone {alone} (None: not run). **It is not shown to clear.**")
    cells = "\n".join(f"| `{name}` alone | {erc(result)} |" for name, result in checks["cells_erc"].items())
    wells = ""
    if "nwell_regions" in stream:
        wells = (f"\nThe stream has {stream['nwell_regions']} separate n-well regions and "
                 f"{stream['substrate_regions']} substrate region(s). ERC asks for one connected tap per\n"
                 "region, so it does not show that every cell's own substrate tap is connected.")
    return f"""## Power grid

`global_connect`, then `pdngen`, after placement, so the placement does not depend
on the grid. Strap widths, spacings, pitches and offsets are those of IHP's LibreLane
config; the rail is this library's drawn 0.16 um, with 0.22 um pads under the via
stacks (`route.tcl` says why). Pads drawn on to a neighbouring finger of their own
net, to leave no notch: VDD {grid['rail_via_pads_extended']['VDD']}, VSS {grid['rail_via_pads_extended']['VSS']}.

| Net | `USE` in `SPECIALNETS` | Row rails | Shapes (vias not counted) |
|---|---|---|---|
{net_row('VDD')}
{net_row('VSS')}

- {rails}
- Instance supply pins not on the net of their name: {grid['supply_pins_off_net']}. OpenROAD
  `check_power_grid` passed on both nets: {grid['connected']}.
- **Support masters in the LEF: {masters}.** The library has none, so none was placed and
  none was drawn by hand. The cells carry their own well and substrate ties.

## Gate-level LVS

`klt lvs` of the streamed layout against the frozen `add8.v`, each cell a black box
and each VDD / VSS pin expected on the net of its name.

| Layout | `status` | `power_connectivity.status` |
|---|---|---|
| `add8.gds` (`lvs.json`) | {lvs(checks['lvs'])} |
| control: the no-grid stream of `20270101-9f0018d` (`no-grid-lvs.json`) | {lvs(checks['no_grid_lvs'])} |

## Supply ERC

`klt erc` with `erc-spec.json` (copied from `flow/add8-route/`). The spec has no
`well_boxes`: the substrate is the layout's own bounding box minus the n-wells drawn in it.
klt lists the substrate tie under `checked_by_well_assertion` for that subtraction.

| Layout | `erc_status` | Findings | Islands VDD / VSS | Ties |
|---|---|---|---|---|
| `add8.gds` (`erc.json`) | {erc(checks['erc'])} |
| control: no grid (`no-grid-erc.json`) | {erc(checks['no_grid_erc'])} |
{cells}

{disposition}{wells}
This is about these five row-setback masters, not the 17 streams of `layout/tie-erc/`.
Report `status` with the PDK antenna rules, `add8.gds`: `{checks['erc'].get('antenna_status', UNAVAILABLE)}`.

"""


def render(data: dict) -> str:
    m, p, s = data["openroad_metrics"], data["placement"], data["streamout"]
    drc = data["klt_drc"]

    def cell(result):
        if result["status"] == "blocked":
            return f"could not run: {result['blocker']}"
        rules = ", ".join(f"{k} x{v}" for k, v in sorted(result["rule_counts"].items())) or "none"
        control = (f"; negative control {result['negative_control']}"
                   if "negative_control" in result else "")
        return (f"{result['status']}, {result['violation_count']} violations ({rules}), "
                f"{result['straddling_a_row_boundary']} of them across a row boundary{control}")

    masters = ", ".join(f"{k} x{v}" for k, v in sorted(data["netlist_masters"].items()))
    rows = [
        ("Placed instances", m["instances"], "`ROUTE instances` in the log; DEF `COMPONENTS`"),
        ("Instance names and masters equal the recorded netlist", data["placement_matches_netlist"],
         "`add8.placed.def` against the recorded `add8.v`"),
        ("Rows occupied / in floorplan", f"{p.get('rows_occupied', UNAVAILABLE)} / {p.get('rows_in_floorplan', UNAVAILABLE)}",
         "DEF `ROW` and component y"),
        ("Placement legal", m["placement_legal"], "`check_placement`"),
        ("Core area (um2)", m["core_area_um2"], "OpenDB core rectangle"),
        ("Die area (um2)", m["die_area_um2"], "OpenDB die rectangle"),
        ("Instance area (um2)", m["instance_area_um2"], "sum of LEF master width x height"),
        ("Instance / core area", data["utilization"], "the two rows above"),
        ("Standard-cell pins / without access point",
         f"{m['std_cell_pins']} / {m['std_cell_pins_without_access_point']}",
         "the detailed router's pin access: `#stdCellPinCnt`, `#stdCellPinNoAp`"),
        ("Without access point in the explicit `pin_access` stage",
         m["pin_access_stage_pins_without_access_point"], "`#stdCellPinNoAp`"),
        ("Signal nets / unrouted", f"{m['signal_nets']} / {m['unrouted_signal_nets']}",
         "non-supply nets with two or more terminals; those without a wire (`route.tcl`)"),
        ("Detail routing completed", m["detail_route_complete"], "`DRT-0198`"),
        ("Final detailed-router violations",
         f"{m['drt_violations']} (count) / {m['drc_report_violations']} (report)",
         "`detailed_route_num_drvs`; `route.drc.rpt`"),
        ("Routed wirelength (um)", m["wirelength_um"], "last `Total wire length` in the log"),
    ]
    table = "\n".join(f"| {a} | {b} | {c} |" for a, b, c in rows)
    inputs = "\n".join(f"| `{k}` | `{v}` |" for k, v in data["inputs"].items())
    failure = ""
    if data["route_verdict"] != "pass":
        errors = "\n".join(m["errors"]) or "(no error line; see the figures above)"
        failure = (f"\nFailure: OpenROAD exit status {data['openroad_exit_status']}, "
                   f"last stage `{m['last_stage']}`.\n\n```\n{errors}\n```\n")
    setback = bool(data["power_grid"])
    title = "row-setback" if setback else "tie-column"
    heading = ", with a power grid" if setback else ""
    option = " --views row-setback" if setback else ""
    note = ""
    if setback:
        # The sidecar's own words: an earlier Liberty of these masters also passes the
        # input check, and its tables were not measured on them.
        basis = textwrap.fill(f"Timing basis, as the Liberty's sidecar states it: {data['timing_basis']}", 88)
        note = f"""
## Masters and views

The masters are the five verified by [issue #571](../../../layout/row-setback/RECORD.md),
frozen in `flow/add8-route/inputs/row-setback/` with their LEF. The floorplan of
`route.tcl` is unchanged from record `20261231-7bfb3d2`: die 40.74 x 41.16 um,
core 36.54 x 33.60 um; `o21ai_1` is 0.84 um wider, so utilisation rises.
One router setting differs: `pin_access` takes OpenROAD's default number of
access points instead of `-min_access_points 1`, which finds no valid access
pattern for `nand2_1` on these masters (`DRT-0085`).

{basis}
The sidecar names the characterization record. The placer and router read the
Liberty, but no timing figure here follows from it.
"""
    stream = (f"`add8.gds` (sha256 `{s['gds_sha256']}`): routed DEF with each LEF macro replaced by "
              f"its drawn {title} cell; every LEF pin rectangle lies on that cell's Metal1."
              if s["status"] == "ok" else f"Streamout blocked: {s['blocker']}")
    supply, power_scope, not_run = "", """- **No power grid.** No PDN, tapcells, fillers, endcaps or `global_connect`: the
  cells' VDD and VSS rails join only where placed cells abut them, gaps are
  left empty, and no supply is delivered or checked.
""", """- No LVS, parasitic extraction, post-route timing or power; no comparison with
  a baseline library. This is not a verdict on any row of spec 0001.
"""
    if setback:
        supply = render_supply(data)
        power_scope = """- **No filler, tap, endcap or decap cell**: the gaps between cells hold the Metal1
  rails and nothing else. Metal density was not checked (the maximal deck's category
  list has no density rule); latch-up was checked only by that deck's `LU.*` rules.
- **Connectivity only.** No IR drop, electromigration or current limit was computed;
  one strap pair per direction is what fits this core, not a sized grid.
- The LVS treats each cell as a black box, so it does not see a route touching
  metal inside a cell. Each master has its own transistor-level LVS (issue #571).
- ERC joins a tap to its rail by overlap with Metal1, not through the contact.
"""
        not_run = """- No parasitic extraction, post-route timing or power; no comparison with a
  baseline library. This is not a verdict on any row of spec 0001.
"""
    pdk_notes = "".join(f"\nPDK provenance diagnostic: {d}.\n" for d in data["pdk"]["diagnostics"])
    return f"""# add8 routed on the {title} LEF{heading} (issue #{data['issue']})

**Routing verdict: `{data['route_verdict']}`.** {'DRC, LVS and ERC are' if setback else 'DRC is'} reported separately below.
Produced by `flow/add8-route/run.py` on `{data['repo_commit']}`; the figures are
in `route.json`. Append-only: a later run gets a new `records/<id>/`.

```
PDK_ROOT=<dir containing ihp-sg13g2> python3 flow/add8-route/run.py{option} --record <new id>
```

Input netlist: the own leg of [`../20261231-b7c841a`](../20261231-b7c841a/RECORD.md),
{sum(data['netlist_masters'].values())} instances: {masters}.
OpenROAD `{data['tools']['openroad']}`, {data['tools']['klayout']}, `{data['tools']['klt']}`,
IHP-Open-PDK `ihp-sg13g2` `{data['pdk']['version']}` (store `{data['pdk']['store_sha256']}`).
{pdk_notes}{note}
## Place and route

| Quantity | Value | Source |
|---|---|---|
{table}
{failure}
Orientations: {p.get('orientations', UNAVAILABLE)}. Gaps between horizontal
neighbours, in 0.42 um sites (gap: pairs): {p.get('neighbour_gaps_sites', UNAVAILABLE)}.

## DRC on the streamed layout

{stream}

| Deck | Result |
|---|---|
| curated `sg13g2` (`drc-curated.json`) | {cell(drc['curated'])} |
| PDK maximal (`drc-maximal.json`) | {cell(drc['maximal'])} |

{supply}## Scope

{power_scope}- One netlist, one floorplan, one placement seed. It
  covers the cell pairs and offsets this placement exercises and no others.
{not_run}
## Inputs (sha256)

| File | sha256 |
|---|---|
{inputs}
"""


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--record", help="record id (default: <UTC date>-<short HEAD>)")
    parser.add_argument("--views", choices=tuple(VIEW_SETS), default="tie",
                        help="frozen input set (default: tie)")
    args = parser.parse_args(argv)
    select_views(args.views)
    pdk_root = os.environ.get("PDK_ROOT")
    if not pdk_root:
        raise SystemExit("set PDK_ROOT to the directory holding ihp-sg13g2")
    variant = Path(pdk_root).resolve() / "ihp-sg13g2"
    tech_lef = variant / "libs.ref/sg13g2_stdcell/lef/sg13g2_tech.lef"
    if not tech_lef.is_file():
        raise SystemExit(f"no technology LEF at {tech_lef}")

    check = check_setback_inputs if VIEWS == "row-setback" else check_recorded_inputs
    check(json.loads(BENCHMARK.read_text()))

    netlist = netlist_masters(NETLIST.read_text())
    census: dict[str, int] = {}
    for master in netlist.values():
        census[master] = census.get(master, 0) + 1
    provenance = json.loads(PROVENANCE.read_text())
    # Only streamout reads the drawings, so it is what checks them.
    masters = {name: INPUTS / Path(provenance["cells"][name]["gds"]).name for name in census}
    drawings = {name: provenance["cells"][name]["gds_sha256"] for name in census}

    head = first_line(["git", "rev-parse", "--short", "HEAD"])
    tools = {"openroad": first_line(["openroad", "-version"]),
             "klayout": tool_version(["klayout", "-v"]), "klt": tool_version(["klt", "--version"])}
    hashes = input_hashes(variant, masters)
    record_id = args.record or f"{datetime.datetime.now(datetime.timezone.utc):%Y%m%d}-{head}"
    record = claim_record(REPO / "flow/records", record_id)
    scratch = REPO / "flow/build/add8-route" / record_id
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir(parents=True)
    # Every file is named relative to the repository, so the log carries no
    # checkout path, and no `$PDK_ROOT` text is ever read as Tcl: the technology
    # LEF is copied in.
    env = {key: path.relative_to(REPO) for key, path in (
        ("ROUTE_TECH_LEF", Path(shutil.copyfile(tech_lef, scratch / "sg13g2_tech.lef"))),
        ("ROUTE_CELL_LEF", CELL_LEF), ("ROUTE_LIBERTY", LIBERTY),
        ("ROUTE_NETLIST", NETLIST), ("ROUTE_OUT", record))}
    prelude = scratch / "env.tcl"
    prelude.write_text("".join(f'set ::env({k}) "{v}"\n' for k, v in env.items())
                       # set for both views: a native openroad would inherit the caller's value
                       + f"set ::env(ROUTE_DEFAULT_ACCESS_POINTS) {int(VIEWS == 'row-setback')}\n"
                       + f"set ::env(ROUTE_POWER_GRID) {int(VIEWS == 'row-setback')}\n"
                       + f'source "{(HERE / "route.tcl").relative_to(REPO)}"\n')
    os.environ["PDK_ROOT"] = str(variant.parent)
    with (record / "openroad.log").open("w") as log_file:
        try:
            status = subprocess.run(["openroad", "-no_init", "-no_splash", "-exit", str(prelude.relative_to(REPO))],
                                    cwd=REPO, stdout=log_file, stderr=subprocess.STDOUT, timeout=1800).returncode
        except subprocess.TimeoutExpired:
            status = 124
    (record / "route.guide").unlink(missing_ok=True)
    log = (record / "openroad.log").read_text()
    report = record / "route.drc.rpt"
    metrics = log_metrics(log, report.read_text() if report.is_file() else None)

    placement, matches, row_ys = {}, UNAVAILABLE, []
    placed_def = record / "add8.placed.def"
    if placed_def.is_file():
        placed = parse_def(placed_def.read_text())
        row_ys = list(placed["rows"])
        matches = {n: c["master"] for n, c in placed["components"].items()} == netlist
        placement = placement_figures(placed, lef_widths(CELL_LEF.read_text()), 420)
    utilization = (round(metrics["instance_area_um2"] / metrics["core_area_um2"], 4)
                   if UNAVAILABLE not in (metrics["instance_area_um2"], metrics["core_area_um2"])
                   else UNAVAILABLE)
    stream, drc = stream_and_check(record, variant, masters, drawings, census, scratch, row_ys)

    grid, checks = False, {}
    if VIEWS == "row-setback":
        routed_def = record / "add8.routed.def"
        grid = power_grid(log, routed_def.read_text() if routed_def.is_file() else None, CELL_LEF.read_text())
        checks = {"timing_basis": provenance["timing_basis"],
                  "supply_checks": supply_checks(record, stream, masters)}

    data = {
        "issue": ISSUE,
        "route_verdict": route_verdict(metrics, status, matches),
        "repo_commit": head,
        "tools": tools,
        "pdk": {"name": "IHP-Open-PDK", "variant": "ihp-sg13g2", **pdk_metadata(variant)},
        "inputs": hashes,
        "netlist_masters": census,
        "openroad_exit_status": status,
        "openroad_metrics": metrics,
        "placement_matches_netlist": matches,
        "placement": placement,
        "utilization": utilization,
        "power_grid": grid,
        "streamout": stream,
        "klt_drc": drc,
        **checks,
    }
    (record / "route.json").write_text(json.dumps(data, indent=2) + "\n")
    (record / "RECORD.md").write_text(render(data))
    print(f"add8-route: {data['route_verdict']}; record: {record.relative_to(REPO)}")
    return 0 if data["route_verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
