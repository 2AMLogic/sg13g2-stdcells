"""Compare ``cell_rise`` / ``cell_fall`` point by point across the TT, FF and SS views.

    python3 -m sim.characterize.compare_corners            # print the report
    python3 -m sim.characterize.compare_corners --write    # rewrite the committed report
    python3 -m sim.characterize.compare_corners --check    # committed report is current

Tool-free (stdlib only). At every (cell, arc, slew, load) point, SS must be
strictly slower than TT and FF strictly faster than TT. Every point where that
does not hold is listed in the report with its three values; nothing is clamped
or dropped. Before any number is read, each view must state ``time_unit`` 1ns and
``capacitive_load_unit`` 1 pF, and every table's template must give input slew
as ``variable_1`` and output load as ``variable_2``: the report's ns and pF
columns assume both. All views must also share TT's delay and slew thresholds,
and every table number must be finite. A view must also be syntactically
complete, and the sidecar and record behind it must name its corner and the same
klt version.

Exceptions are a measured result, not a failure: the exit status is non-zero
only when the views cannot be compared (other units or axis variables,
different cells, arcs, tables, axes or placement areas, or evidence that does
not match its view) or, with ``--check``,
when the committed report is not what the committed views give.

The FF and SS views are not committed yet (issue #544), so the command reports
nothing until they are.

The TT view is ``sg13g2_stdcells_add8_own_tt_1p20v_25c.lib``: the same four
cells as the original TT view, measured with the 3 ns settling window the FF
and SS runs use.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

from .request import corner_block, library_view_name

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
REPORT = HERE / "corner_comparison.md"
TABLES = ("cell_rise", "cell_fall")
#: Every table that must exist, with the same axes, in all three views.
ALL_TABLES = TABLES + ("rise_transition", "fall_transition", "rise_power", "fall_power")
VIEWS = {
    "tt": ROOT / "views" / f"{library_view_name('tt', family='sg13g2_stdcells_add8_own')}.lib",
    "ff": ROOT / "views" / f"{library_view_name('ff')}.lib",
    "ss": ROOT / "views" / f"{library_view_name('ss')}.lib",
}
#: Delay and slew measurement points (percent). Every view must state all of them
#: and agree with TT, or the tables do not measure the same thing.
THRESHOLDS = tuple(f"{kind}_pct_{edge}" for kind in (
    "input_threshold", "output_threshold", "slew_lower_threshold", "slew_upper_threshold")
    for edge in ("rise", "fall")) + ("slew_derate_from_library",)
#: Table -> (template group, variable_1, variable_2) it must be declared with.
_DELAY_AXES = ("lu_table_template", "input_net_transition", "total_output_net_capacitance")
_POWER_AXES = ("power_lut_template", "input_transition_time", "total_output_net_capacitance")
TABLE_AXES = {name: _POWER_AXES if name.endswith("_power") else _DELAY_AXES for name in ALL_TABLES}
#: Settling window of a record written before the runner recorded it: record id
#: -> (window in ns, where that value comes from).
UNRECORDED_SETTLE_NS = {
    "20261228-084638-2de5e05": (3.0, "`sim/characterize/request.py` at commit 2de5e05"),
}


class CompareError(RuntimeError):
    """The views cannot be compared."""


# --------------------------------------------------------------- Liberty
_TOKEN = re.compile(r'/\*.*?\*/|"(?:[^"\\]|\\.)*"|\\\n|[{}();:,]|[^\s{}();:,"\\]+', re.DOTALL)


def parse_liberty(text: str) -> dict:
    """The group tree ``{"name", "args", "attrs", "groups"}`` of a Liberty file."""
    # An unterminated "/*" is kept, so that it fails to parse.
    tokens = [t for t in _TOKEN.findall(text)
              if not (t.startswith("/*") and t.endswith("*/")) and t != "\\\n"]
    pos = 0

    def body(group: dict) -> None:
        nonlocal pos
        while pos < len(tokens) and tokens[pos] != "}":
            key = tokens[pos]
            pos += 1
            if tokens[pos] == ":":
                end = tokens.index(";", pos)
                group["attrs"][key] = " ".join(tokens[pos + 1:end]).strip('"')
                pos = end + 1
                continue
            if tokens[pos] != "(":
                raise CompareError(f"unexpected token {tokens[pos]!r} after {key!r}")
            end = tokens.index(")", pos)
            args = [t.strip('"') for t in tokens[pos + 1:end] if t != ","]
            pos = end + 1
            if pos < len(tokens) and tokens[pos] == "{":
                pos += 1
                child = {"name": key, "args": args, "attrs": {}, "groups": []}
                body(child)
                if pos >= len(tokens):
                    raise CompareError(f"unexpected end of file inside {key!r} {args}")
                pos += 1  # the closing brace
                group["groups"].append(child)
            else:
                group["attrs"][key] = args
                if pos < len(tokens) and tokens[pos] == ";":
                    pos += 1

    root = {"name": "", "args": [], "attrs": {}, "groups": []}
    try:
        body(root)
    except (IndexError, ValueError) as exc:  # a statement cut short
        raise CompareError("unexpected end of file or unterminated statement") from exc
    if pos != len(tokens):
        raise CompareError("unmatched closing brace")
    return root


def _numbers(strings) -> list[float]:
    return [float(v) for s in strings for v in s.split(",") if v.strip()]


def _groups(group: dict, name: str) -> list[dict]:
    return [g for g in group["groups"] if g["name"] == name]


def check_corner(path: Path, library: dict, corner: str) -> None:
    """Refuse a view that does not declare the PVT of the slot it was assigned to."""
    expected = corner_block(corner)
    name = library["attrs"].get("default_operating_conditions")
    groups = _groups(library, "operating_conditions")
    if name != corner or [g["args"] for g in groups] != [[corner]]:
        raise CompareError(f"{path.name}: declares corner {name!r} with operating_conditions "
                           f"{[g['args'] for g in groups]}, assigned to the {corner!r} slot")
    attrs = library["attrs"]
    for source, value, wanted in (
            ("nom_voltage", attrs.get("nom_voltage"), expected["supply_v"]),
            ("nom_temperature", attrs.get("nom_temperature"), expected["temperature_c"]),
            ("voltage", groups[0]["attrs"].get("voltage"), expected["supply_v"]),
            ("temperature", groups[0]["attrs"].get("temperature"), expected["temperature_c"])):
        if value is None or float(value) != wanted:
            raise CompareError(f"{path.name}: {source} is {value!r}, "
                               f"expected {wanted:g} for {corner!r}")


def thresholds_of(path: Path, library: dict) -> dict[str, float]:
    """The library's effective thresholds; cell or pin overrides are refused."""
    values = {}
    for name in THRESHOLDS:
        # Liberty's default derate is 1; the percentages have to be stated.
        value = library["attrs"].get(name, "1" if name == "slew_derate_from_library" else None)
        if value is None:
            raise CompareError(f"{path.name}: {name} is missing")
        values[name] = float(value)

    def refuse_overrides(group: dict) -> None:
        for child in group["groups"]:
            found = sorted(set(child["attrs"]) & set(THRESHOLDS))
            if found:
                raise CompareError(f"{path.name}: {child['name']} {child['args']} overrides {found}")
            refuse_overrides(child)

    refuse_overrides(library)
    return values


def view_contents(path: Path, corner: str) -> tuple[dict, dict, dict]:
    """``(areas, tables, thresholds)`` of one view, which must declare ``corner``.

    ``areas`` maps cell to its ``area`` string; ``tables`` maps
    ``(cell, output pin, related pin, when, sense, timing type, table)`` to
    ``(slews, loads, values)`` with ``values`` flattened slew-major.
    """
    if not path.is_file():
        raise CompareError(f"{path}: view is missing")
    try:
        root = parse_liberty(path.read_text())
    except CompareError as exc:
        raise CompareError(f"{path.name}: {exc}") from exc
    libraries = _groups(root, "library")
    if len(libraries) != 1:
        raise CompareError(f"{path.name}: expected one library group")
    check_corner(path, libraries[0], corner)
    thresholds = thresholds_of(path, libraries[0])
    attrs = libraries[0]["attrs"]
    if attrs.get("time_unit") != "1ns":
        raise CompareError(f"{path.name}: time_unit is {attrs.get('time_unit')!r}, expected '1ns'")
    if attrs.get("capacitive_load_unit") != ["1", "pf"]:
        raise CompareError(f"{path.name}: capacitive_load_unit is "
                           f"{attrs.get('capacitive_load_unit')!r}, expected (1, pf)")
    templates = {(g["name"], g["args"][0]): g["attrs"]
                 for g in libraries[0]["groups"] if g["name"].endswith("_template")}
    areas, tables = {}, {}
    for cell in _groups(libraries[0], "cell"):
        name = cell["args"][0]
        areas[name] = cell["attrs"].get("area")
        for pin in _groups(cell, "pin"):
            for group in _groups(pin, "timing") + _groups(pin, "internal_power"):
                # Liberty's default for a timing group that names no timing_type.
                kind_of_arc = (group["attrs"].get("timing_type", "combinational")
                               if group["name"] == "timing" else "")
                arc = (name, pin["args"][0], group["attrs"].get("related_pin", ""),
                       group["attrs"].get("when", ""), group["attrs"].get("timing_sense", ""), kind_of_arc)
                for table in group["groups"]:
                    key = arc + (table["name"],)
                    if table["name"] not in ALL_TABLES:
                        raise CompareError(f"{path.name}: unexpected table {table['name']!r}")
                    kind, *variables = TABLE_AXES[table["name"]]
                    template = table["args"][0] if table["args"] else ""
                    declared = templates.get((kind, template), {})
                    found = (declared.get("variable_1"), declared.get("variable_2"))
                    if found != tuple(variables):
                        raise CompareError(
                            f"{path.name}: {key} uses {kind} {template!r} with variables "
                            f"{found}, expected {tuple(variables)}")
                    if key in tables:
                        raise CompareError(f"{path.name}: duplicate table {key}")
                    # A table's own index overrides the one its template declares.
                    effective = {**declared, **table["attrs"]}
                    missing = [a for a in ("index_1", "index_2", "values") if a not in effective]
                    if missing:
                        raise CompareError(f"{path.name}: {key} has no {', '.join(missing)}")
                    slews = _numbers(effective["index_1"])
                    loads = _numbers(effective["index_2"])
                    # One quoted string per slew, one value per load in each.
                    rows = [_numbers([row]) for row in table["attrs"]["values"]]
                    if len(rows) != len(slews) or any(len(row) != len(loads) for row in rows):
                        raise CompareError(f"{path.name}: {key} does not fill its axes: rows of "
                                           f"{[len(row) for row in rows]} values for "
                                           f"{len(slews)} slews x {len(loads)} loads")
                    values = [v for row in rows for v in row]
                    if not all(math.isfinite(v) for v in slews + loads + values):
                        raise CompareError(f"{path.name}: {key} holds a non-finite number")
                    tables[key] = (slews, loads, values)
    if not tables:
        raise CompareError(f"{path.name}: no tables")
    return areas, tables, thresholds


def compare(views: dict[str, Path]) -> dict:
    """Point-by-point comparison of the ``tt``, ``ff`` and ``ss`` views."""
    contents = {corner: view_contents(path, corner) for corner, path in views.items()}
    areas, tables, thresholds = contents["tt"]
    for corner in ("ff", "ss"):
        other_areas, other, other_thresholds = contents[corner]
        if other_thresholds != thresholds:
            differ = sorted(k for k in thresholds if thresholds[k] != other_thresholds[k])
            raise CompareError(f"{corner}: measurement thresholds differ from TT: {differ}")
        if other_areas != areas:
            raise CompareError(f"{corner}: cells or placement areas differ from TT: "
                               f"{other_areas} != {areas}")
        if set(other) != set(tables):
            raise CompareError(f"{corner}: arcs or tables differ from TT: "
                               f"{sorted(set(other) ^ set(tables))}")
        for key, (slews, loads, _) in tables.items():
            if other[key][:2] != (slews, loads):
                raise CompareError(f"{corner}: table axes of {key} differ from TT")
    exceptions, points = [], 0
    ratios = {"ff": [], "ss": []}
    for key in sorted(tables):
        if key[-1] not in TABLES:
            continue
        slews, loads, tt = tables[key]
        ff, ss = contents["ff"][1][key][2], contents["ss"][1][key][2]
        for i, slew in enumerate(slews):
            for j, load in enumerate(loads):
                n = i * len(loads) + j
                points += 1
                failed = []
                if not ss[n] > tt[n]:
                    failed.append("SS not slower than TT")
                if not ff[n] < tt[n]:
                    failed.append("FF not faster than TT")
                if tt[n] != 0:
                    ratios["ff"].append(ff[n] / tt[n])
                    ratios["ss"].append(ss[n] / tt[n])
                if failed:
                    exceptions.append({"cell": key[0], "arc": f"{key[2]}->{key[1]}", "when": key[3],
                                       "table": key[-1], "slew_ns": slew, "load_pf": load,
                                       "tt": tt[n], "ff": ff[n], "ss": ss[n], "failed": failed})
    if not points:
        raise CompareError("no cell_rise / cell_fall points to compare")
    return {"points": points, "exceptions": exceptions,
            "ratios": {c: (min(r), max(r)) for c, r in ratios.items() if r}}


# --------------------------------------------------------------- report
def run_facts(view: Path, corner: str) -> dict:
    """Record id, klt version and settling window behind ``view``, from its sidecar and record.

    Both must name the ``corner`` slot the view fills and the same klt version,
    and the sidecar must name the view's library.
    """
    try:
        prov = json.loads(Path(str(view) + ".provenance").read_text())
        record = prov["evidence_record"]
        text = (HERE / "records" / f"{record}.md").read_text()
        data = json.loads(text.split("\n## Data\n")[1].split("```json")[1].split("```")[0])
        library = _groups(parse_liberty(view.read_text()), "library")[0]["args"][0]
        if prov["library"] != library:
            raise CompareError(f"{view.name}: sidecar is for library {prov['library']!r}, "
                               f"the view is {library!r}")
        for source, declared in (("sidecar", prov["corner"]), (f"record {record}", data["corner"])):
            if declared != corner_block(corner):
                raise CompareError(f"{view.name}: {source} names corner {declared}, "
                                   f"expected {corner_block(corner)}")
        klt, recorded = prov["klt_version"], data["klt"]["version"]
        if klt != recorded:
            raise CompareError(f"{view.name}: sidecar names {klt!r}, "
                               f"record {record} names {recorded!r}")
    except (OSError, IndexError, KeyError, TypeError, ValueError) as exc:
        raise CompareError(f"{view.name}: unreadable sidecar or record: {exc!r}") from exc
    if "settle_ns" in data:
        settle, source = data["settle_ns"], "the record"
    elif record in UNRECORDED_SETTLE_NS:
        settle, source = UNRECORDED_SETTLE_NS[record]
    else:
        raise CompareError(f"record {record} names no settling window")
    return {"record": record, "klt": klt.removeprefix("klt "),
            "settle_ns": settle, "settle_source": source}


def render(result: dict, views: dict[str, Path], facts: dict[str, dict]) -> str:
    lines = ["# Corner comparison: `cell_rise` and `cell_fall`", "",
             "Written by `python3 -m sim.characterize.compare_corners --write`; do not edit.", "",
             "| Corner | View | Record | klt | Settling window (source) |",
             "| --- | --- | --- | --- | --- |"]
    for corner in ("tt", "ff", "ss"):
        f = facts[corner]
        lines.append(f"| {corner.upper()} | `views/{views[corner].name}` | `{f['record']}` | "
                     f"`{f['klt']}` | {f['settle_ns']:g} ns ({f['settle_source']}) |")
    lines += ["", f"Points compared (cell, arc, table, slew, load): {result['points']}.",
              f"Points where SS is not slower than TT or FF is not faster: "
              f"{len(result['exceptions'])}.", ""]
    for corner in ("ff", "ss"):
        low, high = result["ratios"][corner]
        lines.append(f"- {corner.upper()} / TT delay ratio over all points: {low:.3f} to {high:.3f}.")
    if result["exceptions"]:
        lines += ["", "## Exceptions", "",
                  "| Cell | Arc | When | Table | Slew (ns) | Load (pF) | TT (ns) | FF (ns) "
                  "| SS (ns) | Failed |",
                  "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |"]
        for e in result["exceptions"]:
            lines.append(f"| {e['cell']} | {e['arc']} | {e['when']} | {e['table']} | "
                         f"{e['slew_ns']:g} | {e['load_pf']:g} | {e['tt']:g} | {e['ff']:g} | "
                         f"{e['ss']:g} | {'; '.join(e['failed'])} |")
    return "\n".join(lines) + "\n"


def build_report(views: dict[str, Path] = VIEWS) -> str:
    result = compare(views)
    return render(result, views, {c: run_facts(p, c) for c, p in views.items()})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m sim.characterize.compare_corners")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="rewrite the committed report")
    mode.add_argument("--check", action="store_true", help="fail if the committed report is stale")
    args = ap.parse_args(argv)
    try:
        report = build_report()
    except CompareError as exc:
        print(f"cannot compare: {exc}", file=sys.stderr)
        return 2
    if args.write:
        REPORT.write_text(report)
    elif args.check:
        if not REPORT.is_file() or REPORT.read_text() != report:
            print(f"stale: {REPORT.relative_to(ROOT)}; rewrite it with --write", file=sys.stderr)
            return 1
        print(f"fresh: {REPORT.relative_to(ROOT)}")
    else:
        print(report, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
