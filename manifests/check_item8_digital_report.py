"""Re-derive every figure in the item 8 digital characterization report
(flow/records/20261123-item8-digital/REPORT.md) from the committed record
files it cites, and verify each metric binding in
manifests/inventories/item8.digital.json against its source object and named
report metric (issue #177). The paired add8 benchmark of spec rows 10-12
(issue #286) is recomputed the same way: cell areas from the mapped netlists
and the Liberty `area` of each leg, energy from the `klt sta` power and the
stimulus window, delay from the reported worst path, and the ratios own /
baseline from those; a row whose pair is incomplete must stay uncited in the
inventory. Stdlib only."""

import hashlib
import json
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT_REL = "flow/records/20261123-item8-digital/REPORT.md"
REPORT = ROOT / REPORT_REL
INVENTORY = ROOT / "manifests/inventories/item8.digital.json"
SYN = "flow/records/20261104-df96543/synthesize.json"
PAR = "flow/records/20261121-be3a384/place-and-route.json"
STA = "flow/records/20261121-be3a384/sta.json"
SYN_FILE = ROOT / SYN
PAR_FILE = ROOT / PAR
STA_FILE = ROOT / STA

sys.path.insert(0, str(ROOT / "flow" / "benchmark"))
import run_benchmark  # noqa: E402
from run_benchmark import (  # noqa: E402
    CONSTRAINTS,
    LEGS,
    SEED,
    TARGETS,
    VECTOR_COUNT,
    liberty_cells,
    write_vectors,
)

AREA_QUANTITY = "Post-synthesis cell area (row 10)"
CORNER_METRICS = (
    ("fmax", "fmax_mhz"),
    ("power", "estimated_power_mw"),
)
#: spec row id -> (benchmark quantity, summary field; None = worst_setup_path.data_path_delay_ns)
PAIR_ROWS = {
    "spec-row-10-benchmark-cell-area": ("area", "area_um2"),
    "spec-row-11-benchmark-energy": ("energy", "energy_pj"),
    "spec-row-12-benchmark-clock-period": ("delay", None),
}
#: benchmark quantity -> the report row's quantity label, which names its unit
ROW_LABELS = {
    "area": "Mapped cell area, um2 (instances)",
    "energy": "Energy over 1000 vectors, pJ",
    "delay": "Worst input-to-output data-path delay, ns",
}
#: benchmark quantity -> the legs' record files its row cites besides benchmark.json. Area
#: reads no timing report, so it stays attestable when one is missing.
ROW_REPORTS = {"area": (), "energy": ("sta.json",), "delay": ("sta.json",)}
BENCH_SECTION = "## Spec rows 10-12:"
NONE_MEASURED = "**No row is measured.**"
#: a verdict on rows 10-12 stated in prose, e.g. "row 12 meets it"
VERDICT_CLAIM = re.compile(
    r"\bno row is measured\b|"
    r"\brows?\s+1[012](?:(?:\s*,\s*|\s+and\s+|\s*-\s*)1[012])*\s+"
    r"(?:miss(?:es)?|meets?|(?:is|are) (?:un)?measured)\b"
)
DETAIL_HEADING = (
    "| Leg | Mapped cells | Area check: counts x Liberty `area`, um2 "
    "| Power, mW (internal / switching / leakage) | Worst path |"
)
#: a ratio as printed, e.g. "1.2026x"; only target bounds and measured rows may supply one
RATIO_TOKEN = re.compile(r"\b(\d+\.\d+)\s*(?:x\b|×)")
PAIR_HEADING = "| Row | Quantity (TT) | Own | Re-characterized baseline | Own / baseline | Target | Verdict |"


def _is_index(token):
    return token.isascii() and token.isdigit() and str(int(token)) == token


def table_rows(text, heading):
    """Read the rows of a Markdown table with the given column headings.

    The table must end at a blank line or the end of the file. Markdown also renders
    indented rows and rows without an opening pipe, so any other line directly after
    the rows rejects the whole table (no rows) instead of being silently dropped.
    """
    lines = iter(text.split("\n"))
    for line in lines:
        if line == heading:
            break
    next(lines, None)  # column separators
    rows = []
    for line in lines:
        if not line.strip(" \t"):
            break
        if not line.startswith("|"):
            return []
        rows.append(tuple(cell.strip() for cell in line.strip("|").split("|")))
    return rows


def resolve_field(doc, field):
    """Walk a dotted field path and return (parent, leaf_key, value), or None."""
    if not isinstance(field, str) or not field:
        return None
    parts = field.split(".")
    parent = None
    cur = doc
    for part in parts:
        if isinstance(cur, dict) and part in cur:
            parent = cur
            cur = cur[part]
        elif isinstance(cur, list) and _is_index(part) and int(part) < len(cur):
            parent = cur
            cur = cur[int(part)]
        else:
            return None
    return parent, parts[-1], cur


def check_inventory_bindings(inv, sources, area_row, report_corners):
    """Verify every inventory metric binding against its source object and report row."""
    if not isinstance(inv, dict) or inv.get("report") != REPORT_REL:
        print(f"Inventory report does not match {REPORT_REL}.")
        return False
    inv_corners = inv.get("corners")
    metrics = inv.get("metrics")
    if (
        not isinstance(inv_corners, list)
        or len(inv_corners) != len(set(inv_corners))
        or not isinstance(metrics, dict)
        or set(inv_corners) != set(metrics)
        or set(inv_corners) != set(report_corners)
    ):
        print("Inventory corners or metrics keys do not match the report corners.")
        return False

    for corner in inv_corners:
        corner_metrics = metrics[corner]
        if not isinstance(corner_metrics, dict) or set(corner_metrics) != {
            "area",
            "fmax",
            "power",
        }:
            print(f"Inventory metrics for {corner} must bind area, fmax, and power.")
            return False

        area_binding = corner_metrics["area"]
        if not isinstance(area_binding, dict) or area_binding.get("envelope") != SYN:
            print(f"Inventory {corner}.area must cite {SYN}.")
            return False
        resolved_area = resolve_field(sources[SYN], area_binding.get("field"))
        if resolved_area is None:
            print(
                f"Inventory {corner}.area field {area_binding.get('field')!r} failed to resolve."
            )
            return False
        _, area_leaf, area_val = resolved_area
        if (
            area_binding.get("field") != "area_um2"
            or (f"{area_val} um2", f"`{SYN}`", f"`{area_leaf}`") != area_row[1:]
        ):
            print(
                f"Inventory {corner}.area does not match the report baseline area row."
            )
            return False

        for metric_key, sta_field in CORNER_METRICS:
            binding = corner_metrics[metric_key]
            field_path = binding.get("field") if isinstance(binding, dict) else None
            parts = field_path.split(".") if isinstance(field_path, str) else []
            if (
                not isinstance(binding, dict)
                or binding.get("envelope") != STA
                or len(parts) != 3
                or parts[0] != "corners"
                or not _is_index(parts[1])
            ):
                print(
                    f"Inventory {corner}.{metric_key} must bind corners.<index>.{sta_field} in {STA}."
                )
                return False
            resolved = resolve_field(sources[STA], field_path)
            if resolved is None:
                print(
                    f"Inventory {corner}.{metric_key} field {field_path!r} out of range in {STA}."
                )
                return False
            source_obj, leaf_key, value = resolved
            if (
                not isinstance(source_obj, dict)
                or source_obj.get("corner") != corner
                or leaf_key != sta_field
                or str(value) != report_corners[corner][sta_field]
            ):
                src_corner = (
                    source_obj.get("corner") if isinstance(source_obj, dict) else None
                )
                print(
                    f"Inventory {corner}.{metric_key} ({field_path}) resolved to "
                    f"corner={src_corner!r}, field={leaf_key!r}, value={value!r}; "
                    f"expected {corner!r}.{sta_field}={report_corners[corner][sta_field]!r}."
                )
                return False
    return True


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def netlist_census(netlist):
    """Instance count per cell type of a mapped netlist; None if it holds other logic."""
    text = netlist.read_text()
    if re.search(r"^\s*(always\b|initial\b|assign\b[^;]*=[^;]*[&|^~!?+])", text, re.MULTILINE):
        return None
    return dict(Counter(re.findall(r"^\s*(?!module\b)(\w+)\s+\S+\s*\($", text, re.MULTILINE)))


def uses_leg_liberty(leg, name):
    """Cell names are shared between views, so a leg must name its own Liberty."""
    return leg["liberty"] == str(LEGS[name]["lib"].relative_to(run_benchmark.ROOT))


def area_of_leg(bench, record, name):
    """Row 10: instance counts of the mapped netlist x the leg's own Liberty `area`."""
    leg = bench["legs"][name]
    if not uses_leg_liberty(leg, name):
        return None
    liberty = ROOT / leg["liberty"]
    netlist = record / name / "add8.v"
    cells = liberty_cells(liberty)
    counts = netlist_census(netlist)
    if (
        _digest(liberty) != leg["liberty_sha256"]
        or _digest(netlist) != leg["netlist_sha256"]
        or counts is None
        or counts != leg["instance_counts_by_type"]
        or set(counts) - set(cells)
        or sum(counts.values()) != leg["instance_count"]
        or not leg["cells_in_liberty"]
        or leg["equivalence"] != "equivalent"
    ):
        return None
    area = sum(n * cells[t]["area_um2"] for t, n in counts.items())
    return leg["area_um2"] if abs(area - leg["area_um2"]) <= 1e-6 else None


def sta_of_leg(bench, record, name):
    """The leg's STA report and request, only if the report was produced from the leg's
    netlist, Liberty and that request, under the shared constraints; else None."""
    leg = bench["legs"][name]
    spec = LEGS[name]
    sta = json.loads((record / name / "sta.json").read_text())
    request = json.loads((record / name / "sta.request.json").read_text())
    netlist_hash = _digest(record / name / "add8.v")
    liberty_hash = _digest(ROOT / leg["liberty"])
    constraints = dict(request["constraints"])
    constraints.pop("power_activity_pins", None)
    # klt's `request_sha256`: the request as canonical (sorted, compact) JSON.
    canonical = json.dumps(request, sort_keys=True, separators=(",", ":")).encode()
    provenance = sta["provenance"]
    if (
        sta["status"] != "ok"
        or not uses_leg_liberty(leg, name)
        or liberty_hash != leg["liberty_sha256"]
        or netlist_hash != leg["netlist_sha256"]
        or provenance["input"]["content_hash"] != f"sha256:{netlist_hash}"
        or provenance["deck"]["content_hash"] != f"sha256:{liberty_hash}"
        or provenance["request_sha256"] != hashlib.sha256(canonical).hexdigest()
        or constraints != CONSTRAINTS
        or bench["constraints"] != CONSTRAINTS
        or {k: v for k, v in request.items() if k != "constraints"}
        != {
            "verilog": "add8.v",
            "hdl_toplevel": "add8",
            "pdk": {"cell_library": spec["cell_library"], "corner": spec["corner"]},
        }
    ):
        return None
    return sta, request


def energy_of_leg(bench, record, name):
    """Row 11: annotated power x stimulus window, with the stimulus and annotations checked."""
    leg = bench["legs"][name]
    stimulus, constraints = bench["stimulus"], bench["constraints"]
    bound = sta_of_leg(bench, record, name)
    if bound is None:
        return None
    sta, request = bound
    activity = json.loads((record / name / "activity.json").read_text())
    annotated = [
        {"pins": [pin], "activity": round(a["activity"], 6), "duty": round(a["duty"], 6)}
        for pin, a in sorted(activity.items())
    ]
    with tempfile.TemporaryDirectory() as scratch:
        expected = Path(scratch) / "vectors.txt"
        write_vectors(expected)
        same_vectors = expected.read_bytes() == (record / "vectors.txt").read_bytes()
    energy = sta["power_breakdown_mw"]["total"] * stimulus["vector_count"] * constraints["clock_period_ns"]
    if (
        not same_vectors
        or (stimulus["seed"], stimulus["vector_count"]) != (SEED, VECTOR_COUNT)
        or not annotated
        or request["constraints"]["power_activity_pins"] != annotated
        or any(a["activity"] != a["toggles"] / VECTOR_COUNT for a in activity.values())
        or len(activity) != leg["activity_pins"]
        or sum(a["toggles"] for a in activity.values()) != leg["activity_toggles"]
        or sta["power_basis"]["activity_source"] != "pins"
        or abs(energy - leg["energy_pj"]) > 1e-6
    ):
        return None
    return leg["energy_pj"]


def delay_of_leg(bench, record, name):
    """Row 12: the worst path's arrival minus its input delay."""
    stored = bench["legs"][name]["worst_setup_path"]["data_path_delay_ns"]
    bound = sta_of_leg(bench, record, name)
    if bound is None:
        return None
    sta, _ = bound
    stages = sta["worst_setup_path"]["stages"]["stages"]
    return stored if abs(stages[-1]["path_ns"] - stages[0]["path_ns"] - stored) <= 1e-6 else None


RECOMPUTE = {"area": area_of_leg, "energy": energy_of_leg, "delay": delay_of_leg}
ROW_NUMBERS = {"area": 10, "energy": 11, "delay": 12}


def summary_sentence(met):
    """The report's one-line verdict, spelled from the per-row results."""
    if not met:
        return NONE_MEASURED
    order = ("area", "energy", "delay")

    def clause(verb):
        nums = [ROW_NUMBERS[k] for k in order if met.get(k) is (verb == "meet")]
        if not nums:
            return None
        listed = [str(n) for n in nums]
        if len(listed) == 1:
            return f"row {listed[0]} {verb}{('e' if verb == 'miss' else '')}s"
        joined = " and ".join([", ".join(listed[:-1]), listed[-1]] if len(listed) > 2 else listed)
        return f"rows {joined} {verb}"

    miss, meet = clause("miss"), clause("meet")
    if miss is None:
        return f"**{meet[0].upper() + meet[1:]}{' their target' if ' and ' in meet else ' its target'}.**"
    target = "their target" if " and " in miss else "its target"
    if meet is None:
        return f"**{miss[0].upper() + miss[1:]} {target}.**"
    return f"**{miss[0].upper() + miss[1:]} {target}; {meet} it.**"


def check_paired_row(row_id, key, files, row):
    """Recompute one cited row from its own pair of inputs; return whether it meets, or None."""
    bench_files = [f for f in files if f.endswith("/benchmark.json")]
    if len(bench_files) != 1:
        print(f"{row_id}: must cite one paired benchmark record.")
        return None
    record_rel = bench_files[0].removesuffix("/benchmark.json")
    # klt accepts only envelopes as citations, so a row names its record's summary and, for
    # energy and delay, both timing reports; the other inputs (netlists, activity, vectors)
    # are read from that record.
    required = {bench_files[0]} | {
        f"{record_rel}/{name}/{report}" for name in ("own", "baseline") for report in ROW_REPORTS[key]
    }
    if set(files) != required:
        print(f"{row_id}: citations must be exactly {sorted(required)}.")
        return None
    record = ROOT / record_rel
    bench = json.loads((ROOT / bench_files[0]).read_text())
    values = {}
    for name in ("own", "baseline"):
        try:
            values[name] = RECOMPUTE[key](bench, record, name)
        except (KeyError, TypeError, OSError, IndexError, ValueError):
            values[name] = None
        if values[name] is None:
            print(f"{row_id}: the {name} leg is incomplete or does not recompute.")
            return None
    own, base = values["own"], values["baseline"]
    # The verdict is taken on the unrounded ratio; four places are for display only.
    exact = own / base
    met = exact <= TARGETS[key]
    if bench["ratios_own_over_baseline"].get(key) != round(exact, 4) or bench["meets_target"].get(key) is not met:
        print(f"{row_id}: benchmark.json ratio or verdict differs from the recomputed pair.")
        return None
    cell = {name: f"{values[name]}" for name in values}
    if key == "area":
        cell = {name: f"{v} ({bench['legs'][name]['instance_count']})" for name, v in cell.items()}
    expected = (cell["own"], cell["baseline"], f"{exact:.4f}x", f"<= {TARGETS[key]:.2f}x", "met" if met else "miss")
    if row[2:] != expected:
        print(f"{row_id}: report row differs from the recomputed pair.")
        return None
    return met


def pair_table(text):
    """The report's rows 10-12 keyed by row number; None unless the table appears once and
    holds each row exactly once, with its quantity label, and nothing else."""
    rows = table_rows(text, PAIR_HEADING)
    labels = {str(ROW_NUMBERS[key]): label for key, label in ROW_LABELS.items()}
    if (
        text.splitlines().count(PAIR_HEADING) != 1
        or sorted(row[0] for row in rows) != sorted(labels)
        or any(len(row) != 7 or row[1] != labels[row[0]] for row in rows)
    ):
        return None
    return {row[0]: row for row in rows}


def verdict_claims(text):
    """Every rows 10-12 verdict the text states, ignoring emphasis and line wrapping."""
    return VERDICT_CLAIM.findall(" ".join(text.replace("*", "").split()).lower())


def check_summary(text, met):
    """The benchmark section gives the status and the summary of the measured rows, and
    the report states no other status or verdict anywhere."""
    status = "measured" if len(met) == len(PAIR_ROWS) else "partly measured" if met else "unmeasured"
    if re.findall(r"rows 10-12: owned, (\w+(?: measured)?)", text.lower()) != [status]:
        print(f"Report status for rows 10-12 must read {status!r}, once.")
        return False
    sentence = summary_sentence(met)
    section = text.partition(f"\n{BENCH_SECTION}")[2].partition("\n## ")[0]
    if sentence not in section or verdict_claims(text) != verdict_claims(sentence):
        print(f"The only rows 10-12 verdict in the report must be, in its section: {sentence}")
        return False
    return True


def detail_row(name, record, met):
    """One per-leg detail row; a column whose spec row is unmeasured prints "-"."""
    cells = area = power = path = "-"
    if "area" in met:
        leg = json.loads((record / "benchmark.json").read_text())["legs"][name]
        counts = leg["instance_counts_by_type"]
        area = f"{leg['area_um2']}"
        if len(counts) > 2:
            cells = f"{len(counts)} cell types, {leg['instance_count']} instances"
        else:
            lib = liberty_cells(ROOT / leg["liberty"])
            cells = ", ".join(f"{t} x{n}" for t, n in sorted(counts.items()))
            terms = " + ".join(f"{round(n * lib[t]['area_um2'], 4)}" for t, n in sorted(counts.items()))
            area = f"{terms} = {area}"
    if "energy" in met or "delay" in met:
        sta = json.loads((record / name / "sta.json").read_text())
    if "energy" in met:
        p = sta["power_breakdown_mw"]
        power = f"{p['total']} ({p['internal']} / {p['switching']} / {p['leakage']})"
    if "delay" in met:
        worst = sta["worst_setup_path"]
        outputs = len(worst["stages"]["stages"]) - 2  # the two ports are not cells
        path = (
            f"`{worst['startpoint']}` -> `{worst['endpoint']}`, "
            f"{outputs} cell outputs, slack {worst['slack_ns']} ns"
        )
    return (name, cells, area, power, path)


def check_result_text(inv, text, met, records):
    """Result-bearing text outside the paired table follows the measured rows too."""
    description = inv.get("description", "")
    if verdict_claims(description) or RATIO_TOKEN.search(description):
        print("The inventory description must not state rows 10-12 results.")
        return False
    allowed = {f"{TARGETS[key]:.2f}" for key in ROW_NUMBERS} | {f"{ratio:.4f}" for _, ratio in met.values()}
    stray = sorted(set(RATIO_TOKEN.findall(text)) - allowed)
    if stray:
        print(f"Report prints ratios that no measured row supplies: {stray}")
        return False
    rows = table_rows(text, DETAIL_HEADING)
    if len(records) > 1:
        print("Rows 10-12 must cite the same benchmark record.")
        return False
    record = next(iter(records), None)
    expected = [detail_row(name, record, met) for name in ("own", "baseline")]
    if text.splitlines().count(DETAIL_HEADING) != 1 or rows != expected:
        print(f"The per-leg detail table must read: {expected}")
        return False
    return True


def check_paired_rows(inv, text):
    """Each of rows 10-12 is either a complete recomputed pair or declared unmeasured."""
    citations = inv.get("citations", {})
    uncited = {entry["row"] for entry in inv.get("uncited_rows", [])}
    rows = pair_table(text)
    if rows is None:
        print("The rows 10-12 table must hold each row once, with its quantity and unit.")
        return False
    met, ratios, records = {}, {}, set()
    for row_id, (key, _) in PAIR_ROWS.items():
        is_cited = row_id in citations
        if is_cited == (row_id in uncited):
            print(f"{row_id}: must be exactly one of cited or uncited.")
            return False
        row = rows[str(ROW_NUMBERS[key])]
        if is_cited:
            met[key] = check_paired_row(row_id, key, citations[row_id], row)
            if met[key] is None:
                return False
            ratios[key] = (met[key], float(row[4].removesuffix("x")))
            records.update(ROOT / f.removesuffix("/benchmark.json") for f in citations[row_id] if f.endswith("/benchmark.json"))
        elif row[2:] != ("-", "-", "-", f"<= {TARGETS[key]:.2f}x", "unmeasured"):
            print(f"{row_id}: an uncited row must print no value or ratio and read unmeasured.")
            return False
    return check_summary(text, met) and check_result_text(inv, text, ratios, records)


def main():
    text = REPORT.read_text()
    syn = json.loads(SYN_FILE.read_text())
    par = json.loads(PAR_FILE.read_text())
    sta = json.loads(STA_FILE.read_text())
    inv = json.loads(INVENTORY.read_text())
    quantities = [
        (AREA_QUANTITY, f"{syn['area_um2']} um2", f"`{SYN}`", "`area_um2`"),
        (
            "Liberty leakage sum (context)",
            f"{syn['leakage_power_nw']} nW",
            f"`{SYN}`",
            "`leakage_power_nw`",
        ),
        (
            "ABC critical-path delay, typ corner (row 12 basis 3, synthesis estimate)",
            f"{syn['timing']['critical_path_ps']} ps",
            f"`{SYN}`",
            "`timing.critical_path_ps`",
        ),
        (
            "Routed die area (post-layout, labelled separately)",
            f"{par['die_area_um2']} um2",
            f"`{PAR}`",
            "`die_area_um2`",
        ),
        (
            "Routed core area (post-layout, labelled separately)",
            f"{par['core_area_um2']} um2",
            f"`{PAR}`",
            "`core_area_um2`",
        ),
    ]
    baseline_rows = table_rows(
        text, "| Quantity (Benchmark basis item) | Value | Source file | JSON field |"
    )
    if sorted(baseline_rows) != sorted(quantities):
        print(
            "Baseline quantities differ from the cited synthesis or place-and-route fields."
        )
        return 1
    corners = [
        (
            f"`{c['corner']}`",
            str(c["fmax_mhz"]),
            str(c["worst_slack_ns"]),
            str(c["estimated_power_mw"]),
        )
        for c in sta["corners"]
    ]
    corner_rows = table_rows(
        text,
        "| Corner (`corners[].corner`) | `fmax_mhz` | `worst_slack_ns` | `estimated_power_mw` |",
    )
    if f"`{STA}`" not in text or sorted(corner_rows) != sorted(corners):
        print(f"Per-corner timing or power differs from {STA}.")
        return 1
    report_corners = {
        row[0][1:-1]: {
            "fmax_mhz": row[1],
            "worst_slack_ns": row[2],
            "estimated_power_mw": row[3],
        }
        for row in corner_rows
    }
    if len(report_corners) != len(corner_rows):
        print("Duplicate corner rows in report.")
        return 1
    area_row = next(row for row in baseline_rows if row[0] == AREA_QUANTITY)
    if not check_inventory_bindings(
        inv, {SYN: syn, PAR: par, STA: sta}, area_row, report_corners
    ):
        return 1
    if not check_paired_rows(inv, text):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
