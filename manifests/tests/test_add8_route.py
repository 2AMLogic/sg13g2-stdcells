"""flow/add8-route/run.py (issue #565): parsers, verdict, append-only claim."""
import importlib.util
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("add8_route", REPO / "flow/add8-route/run.py")
route = importlib.util.module_from_spec(spec)
spec.loader.exec_module(route)

LOG = """ROUTE stage = placement
ROUTE placement_legal = 1
ROUTE core_area_um2 = 100.0
ROUTE die_area_um2 = 140.0
ROUTE instance_area_um2 = 70.0
ROUTE instances = 2
ROUTE stage = pin_access
#stdCellPinCnt     = 5
#stdCellPinNoAp    = 0
[INFO DRT-0198] Complete detail routing.
Total wire length = 12 um.
ROUTE design_is_routed = 1
ROUTE drt_violations = 0
ROUTE signal_nets = 3
ROUTE unrouted_signal_nets = 0
ROUTE stage = done
"""


def test_passing_log():
    metrics = route.log_metrics(LOG, "")
    assert metrics["wirelength_um"] == 12.0 and metrics["std_cell_pins"] == 5
    assert route.route_verdict(metrics, 0, True) == "pass"
    assert route.route_verdict(metrics, 1, True) == "fail"
    assert route.route_verdict(metrics, 0, False) == "fail"


@pytest.mark.parametrize("old,new", [
    ("#stdCellPinNoAp    = 0", "#stdCellPinNoAp    = 1"),
    ("unrouted_signal_nets = 0", "unrouted_signal_nets = 2"),
    ("drt_violations = 0", "drt_violations = 4"),
    ("DRT-0198", "DRT-0000"),
    ("placement_legal = 1", "placement_legal = 0"),
])
def test_failing_figures(old, new):
    assert route.route_verdict(route.log_metrics(LOG.replace(old, new), ""), 0, True) == "fail"


def test_stopped_run_marks_figures_unavailable():
    metrics = route.log_metrics("ROUTE stage = placement\n[ERROR DPL-0036] failed\n", None)
    assert metrics["last_stage"] == "placement"
    assert metrics["errors"] == ["[ERROR DPL-0036] failed"]
    for key in ("instances", "wirelength_um", "drt_violations", "unrouted_signal_nets",
                "drc_report_violations", "std_cell_pins_without_access_point"):
        assert metrics[key] == route.UNAVAILABLE
    assert metrics["placement_legal"] == metrics["detail_route_complete"] == route.UNAVAILABLE
    assert route.route_verdict(metrics, 1, False) == "fail"


def test_existing_record_is_left_intact(tmp_path):
    record = route.claim_record(tmp_path, "r1")
    (record / "route.json").write_text("evidence")
    with pytest.raises(SystemExit, match="append-only"):
        route.claim_record(tmp_path, "r1")
    assert [p.name for p in record.iterdir()] == ["route.json"]
    assert (record / "route.json").read_text() == "evidence"


def test_placement_figures():
    placed = route.parse_def(
        "ROW R0 CoreSite 0 0 N DO 20 BY 1 STEP 420 0 ;\n"
        "ROW R1 CoreSite 0 3360 FS DO 20 BY 1 STEP 420 0 ;\n"
        "COMPONENTS 3 ;\n - a inv + PLACED ( 0 0 ) N ;\n"
        " - b inv + PLACED ( 1260 0 ) N ;\n - c inv + PLACED ( 0 3360 ) FS ;\nEND COMPONENTS\n")
    figures = route.placement_figures(placed, {"inv": 840}, 420)
    assert figures["rows_occupied"] == 2
    assert figures["neighbour_gaps_sites"] == {"1": 1}
    assert figures["orientations"] == {"FS": 1, "N": 2}
    boxes = [{"bbox": {"bottom": 3000, "top": 3700}}, {"bbox": {"bottom": 100, "top": 700}}]
    assert route.straddling_rows(boxes, list(placed["rows"])) == 1


def test_committed_records_match_the_recorded_netlist():
    records = sorted(REPO.glob("flow/records/*/route.json"))
    assert records
    netlist = route.netlist_masters(route.NETLIST.read_text())
    for path in records:
        data = json.loads(path.read_text())
        key = str(route.NETLIST.relative_to(REPO))
        assert data["inputs"][key] == route.sha256(route.NETLIST)
        placed = route.parse_def((path.parent / "add8.placed.def").read_text())
        assert {n: c["master"] for n, c in placed["components"].items()} == netlist
        assert data["openroad_metrics"]["instances"] == len(netlist)
