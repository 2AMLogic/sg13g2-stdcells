#!/usr/bin/env python3
"""Place and route the recorded add8 own leg on the tie-column LEF (issue #565).

    PDK_ROOT=<dir containing ihp-sg13g2> python3 flow/add8-route/run.py [--record ID]
        [--views {tie,row-setback}]

`--views` picks the frozen LEF, Liberty and drawings: `tie` (default, issue #565)
or `row-setback`, the masters of issue #571 (issue #572), built by
`setback_views.py`. The netlist is the same for both.

Writes a new `flow/records/<ID>/` (default `<UTC date>-<short HEAD>`): the
OpenROAD log, placed and routed DEF, router violation report, the streamed GDS,
both `klt drc` reports, `route.json` and `RECORD.md`. An existing record is
never written into. A run that fails after the directory is claimed leaves its
diagnostics there with a `fail` verdict. The views and netlist must be the ones
the synthesis benchmark recorded. A missing, mismatched or hung streamout or DRC
dependency blocks the stages that use it, never the routing verdict.

Needs `openroad` (the Docker wrapper, so the record lies under the repository),
`klayout` and `klt` on PATH. It draws no power grid and is not a spec verdict.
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
             "row-setback": (HERE / "inputs/row-setback", "sg13g2_stdcells_add8_setback", 572)}
# The masters of issue #571 as its record verified them (layout/row-setback/RECORD.md).
SETBACK_GDS = {
    "sg13g2_a21oi_1": "fec523967d6f4a5c9566a8708fa6ee490e4f0a86750f9ccf0365aa64db218cd6",
    "sg13g2_inv_1": "4ec84ff20cb63f2c9b9c0aaccd86a07e7b7729f6d63a8a3dd3247c02acc62722",
    "sg13g2_nand2_1": "77fc4491d3f12960f36233202c9c8f803757fb7f52e244dfb8c8fdfc8d9aa6fd",
    "sg13g2_nor2_1": "0d40b209a4714b21428dff4dd7103d5b06a30512eb0ae5c94d18786bddd74ebd",
    "sg13g2_o21ai_1": "f8b7ca242c631d76a19751a24c71213a46ef54990e48521772f79bbf480c7435",
}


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
        paths.append(HERE / "setback_views.py")
    hashes = {str(p.relative_to(REPO)): digest(p) for p in paths}
    for path in (variant / "libs.ref/sg13g2_stdcell/lef/sg13g2_tech.lef",
                 variant / "libs.tech/klayout/tech/sg13g2.map", maximal_deck(variant)):
        hashes[f"$PDK_ROOT/{path.relative_to(variant.parent)}"] = digest(path)
    return dict(sorted(hashes.items()))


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
    setback = data["issue"] == 572
    title = "row-setback" if setback else "tie-column"
    option = " --views row-setback" if setback else ""
    note = ""
    if setback:
        note = f"""
## Masters and views

The masters are the five verified by [issue #571](../../../layout/row-setback/RECORD.md),
frozen in `flow/add8-route/inputs/row-setback/` with their LEF. The floorplan of
`route.tcl` is unchanged from record `20261231-7bfb3d2`: die 40.74 x 41.16 um,
core 36.54 x 33.60 um; `o21ai_1` is 0.84 um wider, so utilisation rises.
One router setting differs: `pin_access` takes OpenROAD's default number of
access points instead of `-min_access_points 1`, which finds no valid access
pattern for `nand2_1` on these masters (`DRT-0085`).
**Timing data is retained, not measured:** the Liberty's tables are those of the
tie-column view (characterized on the earlier drawings); only cell `area` is
new. The placer and router read it, but no timing figure here follows from it.
"""
    stream = (f"`add8.gds` (sha256 `{s['gds_sha256']}`): routed DEF with each LEF macro replaced by "
              f"its drawn {title} cell; every LEF pin rectangle lies on that cell's Metal1."
              if s["status"] == "ok" else f"Streamout blocked: {s['blocker']}")
    pdk_notes = "".join(f"\nPDK provenance diagnostic: {d}.\n" for d in data["pdk"]["diagnostics"])
    return f"""# add8 routed on the {title} LEF (issue #{data['issue']})

**Routing verdict: `{data['route_verdict']}`.** DRC is reported separately below.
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

## Scope

- **No power grid.** No PDN, tapcells, fillers, endcaps or `global_connect`: the
  cells' VDD and VSS rails join only where placed cells abut them, gaps are
  left empty, and no supply is delivered or checked.
- One netlist, one floorplan, one placement seed. It
  covers the cell pairs and offsets this placement exercises and no others.
- No LVS, parasitic extraction, post-route timing or power; no comparison with
  a baseline library. This is not a verdict on any row of spec 0001.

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
        "power_grid": False,
        "streamout": stream,
        "klt_drc": drc,
    }
    (record / "route.json").write_text(json.dumps(data, indent=2) + "\n")
    (record / "RECORD.md").write_text(render(data))
    print(f"add8-route: {data['route_verdict']}; record: {record.relative_to(REPO)}")
    return 0 if data["route_verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
