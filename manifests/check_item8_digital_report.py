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
import sys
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
from run_benchmark import TARGETS, liberty_cells  # noqa: E402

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
PAIR_HEADING = "| Row | Quantity (TT) | Own | Re-characterized baseline | Own / baseline | Target | Verdict |"


def _is_index(token):
    return token.isascii() and token.isdigit() and str(int(token)) == token


def table_rows(text, heading):
    """Read the rows of a Markdown table with the given column headings."""
    lines = iter(text.splitlines())
    for line in lines:
        if line == heading:
            break
    next(lines, None)  # column separators
    rows = []
    for line in lines:
        if not line.startswith("|"):
            break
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


def recompute_leg(bench, record, name):
    """Recompute one leg of the paired benchmark from its committed inputs.

    Area is counts x Liberty `area`; delay is the worst path's arrival minus its
    input delay; energy is the annotated power times the stimulus window.
    """
    leg = bench["legs"][name]
    liberty = ROOT / leg["liberty"]
    cells = liberty_cells(liberty)
    counts = leg["instance_counts_by_type"]
    if _digest(liberty) != leg["liberty_sha256"]:
        print(f"{name}: Liberty digest does not match benchmark.json.")
        return None
    if _digest(record / name / "add8.v") != leg["netlist_sha256"]:
        print(f"{name}: netlist digest does not match benchmark.json.")
        return None
    if set(counts) - set(cells) or not leg["cells_in_liberty"] or leg["equivalence"] != "equivalent":
        print(f"{name}: mapped netlist is not proven or uses a cell outside its Liberty.")
        return None
    area = sum(n * cells[t]["area_um2"] for t, n in counts.items())
    sta = json.loads((record / name / "sta.json").read_text())
    stages = sta["worst_setup_path"]["stages"]["stages"]
    delay = round(stages[-1]["path_ns"] - stages[0]["path_ns"], 6)
    stimulus, constraints = bench["stimulus"], bench["constraints"]
    energy = round(
        sta["power_breakdown_mw"]["total"] * stimulus["vector_count"] * constraints["clock_period_ns"], 6
    )
    if (
        sta["power_basis"]["activity_source"] != "pins"
        or abs(area - leg["area_um2"]) > 1e-6
        or abs(delay - leg["worst_setup_path"]["data_path_delay_ns"]) > 1e-6
        or abs(energy - leg["energy_pj"]) > 1e-6
        or sum(counts.values()) != leg["instance_count"]
    ):
        print(f"{name}: benchmark.json disagrees with its Liberty, netlist or sta.json.")
        return None
    return {
        "area": f"{leg['area_um2']}",
        "energy": f"{leg['energy_pj']}",
        "delay": f"{leg['worst_setup_path']['data_path_delay_ns']}",
        "instances": leg["instance_count"],
    }


ROW_NUMBERS = {"area": 10, "energy": 11, "delay": 12}


def summary_sentence(met):
    """The report's one-line verdict, spelled from the per-row results."""
    order = ("area", "energy", "delay")

    def clause(keys, verb, pronoun):
        nums = [ROW_NUMBERS[k] for k in order if met[k] is (verb == "meet")]
        if not nums:
            return None
        listed = [str(n) for n in nums]
        if len(listed) == 1:
            return f"row {listed[0]} {verb}{('e' if verb == 'miss' else '')}s"
        joined = " and ".join([", ".join(listed[:-1]), listed[-1]] if len(listed) > 2 else listed)
        return f"rows {joined} {verb}"

    miss, meet = clause(("area", "energy", "delay"), "miss", None), clause(("area", "energy", "delay"), "meet", None)
    if miss is None:
        return f"**{meet[0].upper() + meet[1:]}{' their target' if ' and ' in meet else ' its target'}.**"
    if meet is None:
        return f"**{miss[0].upper() + miss[1:]} their target.**"
    return f"**{miss[0].upper() + miss[1:]} their target; {meet} it.**"


def check_paired_rows(inv, text):
    """Recompute rows 10-12 and require each cited row to be a complete pair."""
    cited = {row: row in inv.get("citations", {}) for row in PAIR_ROWS}
    uncited = {entry["row"] for entry in inv.get("uncited_rows", [])}
    bench_files = sorted(
        {f for row in PAIR_ROWS if cited[row] for f in inv["citations"][row] if f.endswith("/benchmark.json")}
    )
    legs = None
    if bench_files:
        if len(bench_files) != 1:
            print("Rows 10-12 must cite one paired benchmark record.")
            return False
        record = (ROOT / bench_files[0]).parent
        bench = json.loads((ROOT / bench_files[0]).read_text())
        legs = {
            name: bench["legs"].get(name) is not None and recompute_leg(bench, record, name)
            for name in ("own", "baseline")
        }
        if not all(legs.values()):
            print("A leg of the paired benchmark is missing or does not recompute.")
            return False
        rows = table_rows(text, PAIR_HEADING)
        ratios = {}
        for (row_id, (key, _)), row in zip(PAIR_ROWS.items(), rows):
            own, base = legs["own"][key], legs["baseline"][key]
            ratio = f"{float(own) / float(base):.4f}"
            met = float(ratio) <= TARGETS[key]
            ratios[key] = met
            cells_own = f"{own} ({legs['own']['instances']})" if key == "area" else own
            cells_base = f"{base} ({legs['baseline']['instances']})" if key == "area" else base
            if row[0] != row_id.split("-")[2] or row[2:4] != (cells_own, cells_base) or row[4] != f"{ratio}x" or (
                row[5], row[6]
            ) != (f"<= {TARGETS[key]:.2f}x", "met" if met else "miss"):
                print(f"Report row {row[0]} differs from the recomputed pair.")
                return False
        if ratios != bench["meets_target"]:
            print("benchmark.json verdicts differ from the recomputed ratios.")
            return False
        if summary_sentence(ratios) not in text:
            print("Report summary sentence does not match the recomputed verdicts.")
            return False
    for row_id, is_cited in cited.items():
        if is_cited == (row_id in uncited) or (is_cited and legs is None):
            print(f"{row_id}: citation and uncited_rows disagree on whether its pair is complete.")
            return False
    if ("rows 10-12: owned, measured" in text.lower()) != (legs is not None):
        print("Report measured status for rows 10-12 disagrees with the inventory.")
        return False
    return True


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
