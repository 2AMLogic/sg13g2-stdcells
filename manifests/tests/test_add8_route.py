"""flow/add8-route/run.py (issue #565): parsers, verdict, append-only claim."""
import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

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
#stdCellPinNoAp    = 0
#stdCellPinCnt     = 5
ROUTE stage = detailed_route
#stdCellPinNoAp    = 0
#stdCellPinCnt     = 5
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
    ("unrouted_signal_nets = 0", "unrouted_signal_nets = 2"),
    ("drt_violations = 0", "drt_violations = 4"),
    ("DRT-0198", "DRT-0000"),
    ("placement_legal = 1", "placement_legal = 0"),
])
def test_failing_figures(old, new):
    assert route.route_verdict(route.log_metrics(LOG.replace(old, new), ""), 0, True) == "fail"


@pytest.mark.parametrize("stage,key", [
    ("pin_access", "pin_access_stage_pins_without_access_point"),
    ("detailed_route", "std_cell_pins_without_access_point"),
])
def test_either_pin_access_block_fails_the_route(stage, key):
    old = f"ROUTE stage = {stage}\n#stdCellPinNoAp    = 0"
    assert LOG.count(old) == 1
    metrics = route.log_metrics(LOG.replace(old, old[:-1] + "1"), "")
    assert metrics[key] == 1
    assert route.route_verdict(metrics, 0, True) == "fail"


def test_router_without_a_pin_access_block_is_not_a_pass():
    old = "ROUTE stage = detailed_route\n#stdCellPinNoAp    = 0\n"
    metrics = route.log_metrics(LOG.replace(old, "ROUTE stage = detailed_route\n"), "")
    assert metrics["std_cell_pins_without_access_point"] == route.UNAVAILABLE
    assert route.route_verdict(metrics, 0, True) == "fail"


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


def check_record(record: Path, netlist: dict) -> None:
    """A passing record carries the full census; a failed one, what it reached."""
    data = json.loads((record / "route.json").read_text())
    key = str(route.NETLIST.relative_to(REPO))
    assert data["inputs"][key] == route.sha256(route.NETLIST)
    placed_def = record / "add8.placed.def"
    passed = data["route_verdict"] == "pass"
    if not placed_def.is_file():
        assert not passed
        assert data["openroad_metrics"]["instances"] == route.UNAVAILABLE
        assert data["placement_matches_netlist"] == route.UNAVAILABLE
        return
    placed = route.parse_def(placed_def.read_text())
    matches = {n: c["master"] for n, c in placed["components"].items()} == netlist
    assert data["placement_matches_netlist"] is matches
    if passed:
        assert matches
        assert data["openroad_metrics"]["instances"] == len(netlist)


def test_committed_records_match_the_recorded_netlist():
    records = sorted(REPO.glob("flow/records/*/route.json"))
    assert records
    netlist = route.netlist_masters(route.NETLIST.read_text())
    for path in records:
        check_record(path.parent, netlist)


def test_retained_early_failure_is_a_valid_record(tmp_path):
    data = {"route_verdict": "fail", "placement_matches_netlist": route.UNAVAILABLE,
            "openroad_metrics": {"instances": route.UNAVAILABLE},
            "inputs": {str(route.NETLIST.relative_to(REPO)): route.sha256(route.NETLIST)}}
    (tmp_path / "route.json").write_text(json.dumps(data))
    check_record(tmp_path, {"a": "inv"})
    (tmp_path / "route.json").write_text(json.dumps(data | {"route_verdict": "pass"}))
    with pytest.raises(AssertionError):
        check_record(tmp_path, {"a": "inv"})


def test_recorded_inputs_are_pinned_to_the_benchmark(tmp_path, monkeypatch):
    benchmark = json.loads(route.BENCHMARK.read_text())
    route.check_recorded_inputs(benchmark)
    # A regenerated view, even with a matching sidecar, is not the benchmarked one.
    for name in ("CELL_LEF", "LIBERTY", "PROVENANCE", "NETLIST"):
        changed = tmp_path / name
        changed.write_bytes(getattr(route, name).read_bytes() + b"\n")
        with monkeypatch.context() as patch:
            patch.setattr(route, name, changed)
            with pytest.raises(SystemExit, match="differs from the one recorded"):
                route.check_recorded_inputs(benchmark)


def fake_post_route(tmp_path, monkeypatch, fail):
    """Run stream_and_check on fake tools; `fail(argv)` raises for one of them."""
    record, variant, scratch = tmp_path / "record", tmp_path / "pdk/v", tmp_path / "scratch"
    layer_map = variant / "libs.tech/klayout/tech/sg13g2.map"
    tech_lef = variant / "libs.ref/sg13g2_stdcell/lef/sg13g2_tech.lef"
    for directory in (record, scratch, tech_lef.parent, route.maximal_deck(variant).parent):
        directory.mkdir(parents=True)
    for path in (record / "add8.routed.def", tech_lef, layer_map, route.maximal_deck(variant)):
        path.write_text("x")

    def command(argv, timeout=0):
        fail(argv)
        if any(a.endswith("stream.py") for a in argv):
            (record / "add8.gds").write_text("gds")
            (scratch / "stream-report.json").write_text('{"placed_masters": {}}')
        elif any(a.startswith("dst=") for a in argv):
            (record / "drc-control.gds").write_text("gds")
        else:
            name = "drc-curated.json" if "--deck" in argv else "drc-maximal.json"
            (record / name).write_text(json.dumps(
                {"status": "clean", "violation_count": 0, "rule_counts": {}, "violations": []}))
        return route.subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(route, "REPO", tmp_path)
    monkeypatch.setattr(route, "MAXIMAL_TEMPLATE", REPO / route.MAXIMAL_TEMPLATE)
    monkeypatch.setattr(route, "command", command)
    return lambda: route.stream_and_check(record, variant, {}, {}, {}, scratch, []), variant


def test_streamout_timeout_is_a_blocker(tmp_path, monkeypatch):
    def fail(argv):
        raise route.subprocess.TimeoutExpired(argv, 1)

    run, _ = fake_post_route(tmp_path, monkeypatch, fail)
    stream, drc = run()
    assert stream["status"] == "blocked" and "TimeoutExpired" in stream["blocker"]
    assert drc["curated"]["status"] == drc["maximal"]["status"] == "blocked"


def test_missing_maximal_deck_leaves_the_curated_deck(tmp_path, monkeypatch):
    run, variant = fake_post_route(tmp_path, monkeypatch, lambda argv: None)
    route.maximal_deck(variant).unlink()
    stream, drc = run()
    assert stream["status"] == "ok" and drc["curated"]["status"] == "clean"
    assert drc["maximal"]["status"] == "blocked" and "maximal deck" in drc["maximal"]["blocker"]


def test_missing_klt_blocks_each_deck(tmp_path, monkeypatch):
    def fail(argv):
        if argv[0] == "klt":
            raise FileNotFoundError("klt")

    run, _ = fake_post_route(tmp_path, monkeypatch, fail)
    stream, drc = run()
    assert stream["status"] == "ok"
    for deck in drc.values():
        assert deck["status"] == "blocked" and "klt" in deck["blocker"]
    assert route.tool_version(["no-such-tool-565"]) == route.UNAVAILABLE


def test_missing_optional_input_is_hashed_as_unavailable(tmp_path):
    hashes = route.input_hashes(tmp_path / "v", {})
    assert hashes["$PDK_ROOT/v/libs.tech/klayout/tech/sg13g2.map"] == route.UNAVAILABLE


def test_runner_inputs_are_frozen_copies_of_what_the_record_used():
    """Regenerating `views/` or `layout/` must not change what is routed."""
    sidecar = json.loads(route.PROVENANCE.read_text())
    frozen = [route.CELL_LEF, route.LIBERTY, route.PROVENANCE,
              *sorted(route.INPUTS.glob("*.gds"))]
    assert all(path.parent == route.INPUTS for path in frozen)
    for path in frozen[3:]:
        assert route.sha256(path) == sidecar["cells"][path.stem]["gds_sha256"]
    recorded = json.loads((REPO / "flow/records/20261231-7bfb3d2/route.json").read_text())["inputs"]
    used = {Path(key).name: value for key, value in recorded.items()}
    assert len(frozen) == 8
    for path in frozen:
        assert route.sha256(path) == used[path.name]


def run_main(tmp_path, monkeypatch, damage=lambda inputs, variant: None, pdk_root="pdk",
             on_openroad=lambda argv, repo: None, on_tool=lambda argv: None, views=(None,)):
    """main() on a copy of its inputs, with a passing fake OpenROAD and fake tools."""
    repo, variant = tmp_path / "repo", tmp_path / pdk_root / "ihp-sg13g2"
    for name in ("flow/add8-route", "flow/records/20261231-b7c841a"):
        shutil.copytree(REPO / name, repo / name)
    tech_lef = variant / "libs.ref/sg13g2_stdcell/lef/sg13g2_tech.lef"
    tech_lef.parent.mkdir(parents=True)
    tech_lef.write_text("tech")
    layer_map = variant / "libs.tech/klayout/tech/sg13g2.map"
    layer_map.parent.mkdir(parents=True)
    layer_map.write_text("map")
    damage(repo / "flow/add8-route/inputs", variant)
    spec = importlib.util.spec_from_file_location("add8_copy", repo / "flow/add8-route/run.py")
    copy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(copy)

    def openroad(argv, stdout, **kwargs):
        on_openroad(argv, repo)
        stdout.write(LOG)
        record = Path(stdout.name).parent
        (record / "route.drc.rpt").write_text("")
        components = copy.netlist_masters(copy.NETLIST.read_text())
        (record / "add8.placed.def").write_text(
            f"ROW R0 CoreSite 0 0 N DO 1 BY 1 ;\nCOMPONENTS {len(components)} ;\n" + "".join(
                f" - {n} {m} + PLACED ( 0 0 ) N ;\n" for n, m in components.items())
            + "END COMPONENTS\n")
        (record / "add8.routed.def").write_text("x")
        return SimpleNamespace(returncode=0)

    monkeypatch.setenv("PDK_ROOT", str(variant.parent))
    monkeypatch.setattr(copy, "subprocess", SimpleNamespace(
        run=openroad, STDOUT=None, TimeoutExpired=route.subprocess.TimeoutExpired,
        SubprocessError=route.subprocess.SubprocessError,
        CompletedProcess=route.subprocess.CompletedProcess))
    monkeypatch.setattr(copy, "first_line", lambda argv: "v1")
    monkeypatch.setattr(copy, "tool_version", lambda argv: "v1")
    # every post-route tool call fails, so no layout is produced
    def command(argv, timeout=0):
        on_tool(argv)
        return route.subprocess.CompletedProcess(argv, 1, "", "no tool")

    monkeypatch.setattr(copy, "command", command)
    # one record per entry of `views` (None: no --views), all in one interpreter
    for number, name in enumerate(views, 1):
        assert copy.main(["--record", f"r{number}", *(["--views", name] if name else [])]) == 0
    record = repo / f"flow/records/r{len(views)}"
    data = json.loads((record / "route.json").read_text())
    assert data["route_verdict"] == "pass"
    return data, (record / "RECORD.md").read_text()


@pytest.mark.parametrize("damage,blocker", [
    (lambda path: path.unlink(), "no drawing sg13g2_inv_1.gds"),
    (lambda path: path.write_bytes(b"other"), "not the drawing the Liberty sidecar names"),
])
def test_bad_drawing_blocks_streamout_not_the_route(tmp_path, monkeypatch, damage, blocker):
    data, summary = run_main(tmp_path, monkeypatch,
                             lambda inputs, variant: damage(inputs / "sg13g2_inv_1.gds"))
    assert data["streamout"]["status"] == "blocked" and blocker in data["streamout"]["blocker"]
    for deck in data["klt_drc"].values():
        assert deck["status"] == "blocked" and blocker in deck["blocker"]
    assert blocker in summary


@pytest.mark.parametrize("files,version,digest,diagnosed", [
    ({".pdk-store.json": '{"version": "store:0.3.0", "sha256": "abc"}'}, "0.3.0", "abc", False),
    ({".pdk-store.json": '{"sha256": "abc"}', ".fetched-version": "0.2.0\n"}, "0.2.0", "abc", False),
    ({".pdk-store.json": '{"version": ', ".fetched-version": "0.2.0"}, "0.2.0", "unknown", True),
    ({".pdk-store.json": "[]"}, "unknown", "unknown", True),
])
def test_pdk_metadata_never_suppresses_the_record(tmp_path, monkeypatch, files, version, digest, diagnosed):
    def stamp(inputs, variant):
        for name, text in files.items():
            (variant / name).write_text(text)

    data, summary = run_main(tmp_path, monkeypatch, stamp)
    assert (data["pdk"]["version"], data["pdk"]["store_sha256"]) == (version, digest)
    assert bool(data["pdk"]["diagnostics"]) is diagnosed
    assert ("PDK provenance diagnostic" in summary) is diagnosed


def test_pdk_path_is_literal_and_no_startup_file_is_read(tmp_path, monkeypatch):
    """A `$` in PDK_ROOT reaches neither Tcl nor KLayout; `~/.openroad` is not run."""
    seen = {}

    def inspect_openroad(argv, repo):
        seen["argv"] = argv
        seen["prelude"] = (repo / argv[-1]).read_text()
        lef = re.search(r'set ::env\(ROUTE_TECH_LEF\) "(.*)"', seen["prelude"]).group(1)
        seen["routed_lef"] = (repo / lef).read_text()

    def inspect_tool(argv):
        if any(a.endswith("stream.py") for a in argv):
            job = json.loads(Path(argv[-1].removeprefix("job=")).read_text())
            seen["stream"] = {key: (job[key], Path(job[key]).read_text()) for key in ("tech_lef", "map")}

    run_main(tmp_path, monkeypatch, pdk_root="Lab $Archive",
             on_openroad=inspect_openroad, on_tool=inspect_tool)
    assert "-no_init" in seen["argv"]
    assert "Archive" not in seen["prelude"]
    assert seen["routed_lef"] == "tech"
    for key, text in (("tech_lef", "tech"), ("map", "map")):
        path, content = seen["stream"][key]
        assert content == text
        assert "$" not in path


@pytest.mark.parametrize("views,flag,issue", [
    ((None,), 0, 565),
    (("tie",), 0, 565),
    (("row-setback",), 1, 588),
    (("row-setback", "tie"), 0, 565),
    (("row-setback", None), 0, 565),
    (("tie", "row-setback"), 1, 588),
])
def test_views_alone_pick_the_inputs_and_pin_access(tmp_path, monkeypatch, views, flag, issue):
    """Neither an inherited variable nor an earlier call changes what a view routes."""
    monkeypatch.setenv("ROUTE_DEFAULT_ACCESS_POINTS", str(1 - flag))
    preludes = []
    data, summary = run_main(tmp_path, monkeypatch, views=views,
                             on_openroad=lambda argv, repo: preludes.append((repo / argv[-1]).read_text()))
    last = preludes[-1]
    assert last.count(f"set ::env(ROUTE_DEFAULT_ACCESS_POINTS) {flag}\n") == 1
    assert last.index("ROUTE_DEFAULT_ACCESS_POINTS") < last.index("source ")
    assert last.count(f"set ::env(ROUTE_POWER_GRID) {flag}\n") == 1
    assert bool(data["power_grid"]) is ("supply_checks" in data) is bool(flag)
    assert ("**No power grid.**" in summary) is (not flag)
    stem = "row-setback/sg13g2_stdcells_add8_setback" if issue == 588 else "inputs/sg13g2_stdcells_add8_tie"
    assert f"{stem}.lef" in last and f"{stem}_tt_1p20v_25c.lib" in last
    assert data["issue"] == issue
    assert any(k.endswith("setback_views.py") for k in data["inputs"]) is (issue == 588)
    assert all(("row-setback/" in k) is (issue == 588)
               for k in data["inputs"] if k.startswith("flow/add8-route/inputs/"))


def load(name):
    spec = importlib.util.spec_from_file_location(name, REPO / f"flow/add8-route/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SETBACK_LIB = "sg13g2_stdcells_add8_setback_tt_1p20v_25c.lib"


def test_setback_inputs_are_what_the_generator_writes():
    """The LEF and Liberty follow from the frozen masters and klt's output for them."""
    views = load("setback_views")
    files = views.build()
    assert {p.name: p.read_bytes() for p in views.OUT.iterdir()} == files
    sidecar = json.loads(files[SETBACK_LIB + ".provenance"])
    assert {n: c["gds_sha256"] for n, c in sidecar["cells"].items()} == route.SETBACK_GDS
    text = files[SETBACK_LIB].decode()
    assert views.gen_abstracts.strip_areas(text) == views.add8_setback.RAW_LIB.read_text()
    assert views.gen_abstracts.liberty_areas(text) == {
        n: [c["area_um2"]] for n, c in sidecar["cells"].items()}
    assert re.search(r"^library \((\w+)\)", text, re.MULTILINE)[1] == sidecar["library"] == SETBACK_LIB[:-4]
    for comment in re.findall(r"cell\(s\): ([^.]+)\.", text):
        assert sorted(comment.split(", ")) == sorted(route.SETBACK_GDS)


@pytest.mark.parametrize("legacy", [False, True])
def test_record_takes_the_timing_basis_from_the_sidecar_it_read(tmp_path, monkeypatch, legacy):
    """Tables kept from the tie-column view pass the input check; the record must not call them measured."""
    current = json.loads((route.VIEW_SETS["row-setback"][0] / f"{SETBACK_LIB}.provenance").read_text())
    kept = "Retained from the tie-column view. NOT measured on these masters."

    def damage(inputs, variant):
        if not legacy:
            return
        # The pair before issue #589: another Liberty, and a sidecar that hashes it correctly.
        liberty = inputs / "row-setback" / SETBACK_LIB
        liberty.write_bytes((inputs / "sg13g2_stdcells_add8_tie_tt_1p20v_25c.lib").read_bytes())
        sidecar = {"cells": current["cells"], "lef_sha256": current["lef_sha256"],
                   "liberty_sha256": route.sha256(liberty), "timing_basis": kept}
        Path(f"{liberty}.provenance").write_text(json.dumps(sidecar))

    data, summary = run_main(tmp_path, monkeypatch, damage, views=("row-setback",))
    used, other = (kept, current["timing_basis"]) if legacy else (current["timing_basis"], kept)
    text = " ".join(summary.split())
    assert data["timing_basis"] == used
    assert used in text and other not in text
    assert ("parasitic extraction of these masters" in text) is (not legacy)


@pytest.fixture(scope="module")
def setback_tree(tmp_path_factory):
    """A copy of what `setback_views.py --check` reads."""
    repo = tmp_path_factory.mktemp("setback") / "repo"
    skip = shutil.ignore_patterns("__pycache__", "add8_ext", "add8_tie", "tests")
    for name in ("flow/add8-route", "layout/row-setback", "sim/characterize", "sim/harness"):
        shutil.copytree(REPO / name, repo / name, ignore=skip)
    for path in (REPO / "layout").glob("*.py"):
        shutil.copyfile(path, repo / path.relative_to(REPO))
    shutil.copytree(REPO / "design", repo / "design", ignore=skip)
    return repo


def setback_check(repo):
    return subprocess.run([sys.executable, str(repo / "flow/add8-route/setback_views.py"), "--check"],
                          capture_output=True, text=True, cwd=repo)


def test_an_unchanged_setback_copy_is_fresh(setback_tree):
    done = setback_check(setback_tree)
    assert (done.returncode, done.stdout) == (0, "pass\n"), done.stderr


def first_table_value(data):
    """`data`, a Liberty, with the first digit of its first delay value changed."""
    at = data.index(b'"', data.index(b"values (", data.index(b"cell_rise"))) + 3
    return data[:at] + (b"9" if data[at:at + 1] != b"9" else b"8") + data[at + 1:]


def first_digest(data):
    """`data` with the first recorded SHA-256 changed in one character."""
    at = re.search(rb'_sha256": "', data).end()
    return data[:at] + (b"1" if data[at:at + 1] == b"0" else b"0") + data[at + 1:]


SETBACK_INPUTS = "flow/add8-route/inputs/row-setback"
EVIDENCE = "sim/characterize/add8_setback"


@pytest.mark.parametrize("name,edit", [
    ("layout/row-setback/gds/sg13g2_inv_1.gds", lambda data: data + b"\0"),
    ("layout/row-setback/o21ai/gds/sg13g2_o21ai_1.gds", lambda data: data + b"\0"),
    (f"{SETBACK_INPUTS}/sg13g2_o21ai_1.gds", lambda data: data + b"\0"),
    (f"{EVIDENCE}/sg13g2_o21ai_1.spice", lambda data: data + b"\n"),
    (f"{EVIDENCE}/bench/sg13g2_o21ai_1.spice", lambda data: data.replace(b"vsubs 0 DC 0", b"vsubs 0 DC 1")),
    (f"{EVIDENCE}/sg13g2_nor2_1.extract.json", lambda data: data + b"\n"),
    (f"{EVIDENCE}/jobs/sg13g2_inv_1/testbench.spice", lambda data: data + b"\n"),
    (f"{EVIDENCE}/run.json", first_digest),
    (f"{EVIDENCE}/five_cells.lib", first_table_value),
    (f"{EVIDENCE}/comparison.md", lambda data: data + b"\n"),
    (f"{SETBACK_INPUTS}/{SETBACK_LIB}", first_table_value),
    (f"{SETBACK_INPUTS}/{SETBACK_LIB}.provenance", first_digest),
    ("RECORD", first_digest),
])
def test_an_edited_setback_link_is_stale(setback_tree, name, edit):
    if name == "RECORD":
        run = json.loads((setback_tree / EVIDENCE / "run.json").read_text())
        name = f"sim/characterize/records/{run['evidence_record']}.md"
    path = setback_tree / name
    committed = path.read_bytes()
    assert edit(committed) != committed
    path.write_bytes(edit(committed))
    try:
        done = setback_check(setback_tree)
    finally:
        path.write_bytes(committed)
    # A reported problem, not a crash.
    assert done.returncode == 1 and done.stdout and not done.stderr, done.stderr


def test_setback_inputs_are_checked(tmp_path, monkeypatch):
    copy = load("run")
    assert copy.INPUTS == route.INPUTS and copy.ISSUE == 565
    copy.select_views("row-setback")
    benchmark = json.loads(copy.BENCHMARK.read_text())
    copy.check_setback_inputs(benchmark)
    for name in ("CELL_LEF", "LIBERTY", "NETLIST"):
        changed = tmp_path / name
        changed.write_bytes(getattr(copy, name).read_bytes() + b"\n")
        with monkeypatch.context() as patch:
            patch.setattr(copy, name, changed)
            with pytest.raises(SystemExit, match="differs from the one"):
                copy.check_setback_inputs(benchmark)
    committed, changed = copy.PROVENANCE.read_text(), tmp_path / "provenance"
    monkeypatch.setattr(copy, "PROVENANCE", changed)
    for edit, message in ((lambda s: s["cells"]["sg13g2_inv_1"].update(gds_sha256="0" * 64), "five masters"),
                          (lambda s: s.pop("timing_basis"), "where the Liberty's tables come from")):
        sidecar = json.loads(committed)
        edit(sidecar)
        changed.write_text(json.dumps(sidecar))
        with pytest.raises(SystemExit, match=message):
            copy.check_setback_inputs(benchmark)


GRID_DEF = """ROW R0 CoreSite 2100 3360 N DO 10 BY 1 STEP 420 0 ;
ROW R1 CoreSite 2100 6720 FS DO 10 BY 1 STEP 420 0 ;
SPECIALNETS 2 ;
    - VDD ( PIN VDD ) ( * VDD ) + USE POWER
      + ROUTED TopMetal1 2200 + SHAPE STRIPE ( 3000 3250 ) ( 3000 7070 )
      NEW Metal1 160 + SHAPE FOLLOWPIN ( 2100 6720 ) ( 6300 6720 )
      NEW Metal1 0 + SHAPE STRIPE ( 3000 6720 ) via1 ;
    - VSS ( PIN VSS ) ( * VSS ) + USE GROUND
      + ROUTED Metal1 160 + SHAPE FOLLOWPIN ( 2100 3360 ) ( 6300 3360 )
      NEW Metal1 160 + SHAPE FOLLOWPIN ( 2100 10080 ) ( 6300 10080 ) ;
END SPECIALNETS
"""


def test_special_nets_and_rails():
    nets = route.special_nets(GRID_DEF)
    assert nets["VDD"]["use"] == "POWER" and nets["VSS"]["use"] == "GROUND"
    assert nets["VDD"]["shapes_by_layer"] == {"TopMetal1": 1, "Metal1": 1}  # the via is not a shape
    assert route.rows_without_rail(GRID_DEF, nets) == []
    # a rail that stops short, one on the other net's edge, and no section at all
    for old, new, missing in (
            ("( 2100 6720 ) ( 6300 6720 )", "( 2100 6720 ) ( 5880 6720 )", ["R0/VDD", "R1/VDD"]),
            ("( 2100 10080 ) ( 6300 10080 )", "( 2100 6720 ) ( 6300 6720 )", ["R1/VSS"]),
            ("SPECIALNETS", "NETS", ["R0/VDD", "R0/VSS", "R1/VDD", "R1/VSS"])):
        text = GRID_DEF.replace(old, new)
        assert route.rows_without_rail(text, route.special_nets(text)) == missing


def test_support_masters_come_from_the_lef_class():
    lef = (route.VIEW_SETS["row-setback"][0] / "sg13g2_stdcells_add8_setback.lef").read_text()
    assert route.support_masters(lef) == {"filler": [], "tap": [], "endcap": []}
    lef += "MACRO f\n  CLASS CORE SPACER ;\nMACRO t\n  CLASS CORE WELLTAP ;\nMACRO e\n  CLASS ENDCAP PRE ;\n"
    assert route.support_masters(lef) == {"filler": ["f"], "tap": ["t"], "endcap": ["e"]}


def test_erc_spec_is_the_two_committed_specs_without_an_assertion():
    """Every strap layer from the flow's spec, the generator's own taps, no `well_boxes`."""
    spec = json.loads(route.ERC_SPEC.read_text())
    flow = json.loads((REPO / "flow/erc-spec.json").read_text())
    cells = json.loads((REPO / "layout/erc-spec.json").read_text())
    assert all(spec[key] == flow[key] for key in ("stackup", "vias", "nets"))
    assert spec["ties"] == cells["ties"]
    assert all("well_boxes" not in tie for tie in spec["ties"])


def test_committed_power_grid_records_hold_together():
    """The figures of a record with a grid follow from its own DEF, stream and reports."""
    paths = [p for p in sorted(REPO.glob("flow/records/*/route.json")) if json.loads(p.read_text())["power_grid"]]
    assert paths
    for path in paths:
        record, data = path.parent, json.loads(path.read_text())
        grid, checks = data["power_grid"], data["supply_checks"]
        routed = (record / "add8.routed.def").read_text()
        assert route.special_nets(routed) == grid["special_nets"]
        assert route.rows_without_rail(routed, grid["special_nets"]) == grid["rows_without_rail"]
        digest = route.sha256(record / "add8.gds")
        assert data["streamout"]["gds_sha256"] == digest
        for name in ("drc-curated.json", "drc-maximal.json", "extract.json", "erc.json"):
            report = json.loads((record / name).read_text())
            assert report["provenance"]["input"]["content_hash"] == f"sha256:{digest}", name
        lvs, erc = (json.loads((record / name).read_text()) for name in ("lvs.json", "erc.json"))
        assert checks["lvs"]["status"] == lvs["status"]
        assert checks["lvs"]["power_connectivity"] == lvs["power_connectivity"]["status"]
        assert checks["erc"]["status"] == erc["erc_status"]
        assert checks["erc"]["islands"] == {n["name"]: n["matched_islands"] for n in erc["nets"]}


def test_latest_power_grid_record_passes_and_its_controls_fail():
    path = [p for p in sorted(REPO.glob("flow/records/*/route.json"))
            if json.loads(p.read_text())["power_grid"]][-1]
    data = json.loads(path.read_text())
    grid, checks = data["power_grid"], data["supply_checks"]
    assert data["route_verdict"] == "pass"
    assert grid["rows_without_rail"] == [] and grid["supply_pins_off_net"] == 0 and grid["connected"]
    assert [data["klt_drc"][deck]["status"] for deck in ("curated", "maximal")] == ["clean", "clean"]
    assert (checks["lvs"]["status"], checks["lvs"]["power_connectivity"]) == ("match", "match")
    assert checks["erc"]["status"] == "clean" and checks["erc"]["islands"] == {"VDD": 1, "VSS": 1}
    assert set(checks["erc"]["ties"].values()) == {"checked"}
    assert checks["no_grid_lvs"]["power_connectivity"] == "mismatch"
    assert checks["no_grid_erc"]["status"] == "violations"
    assert all(cell["findings"] == {"erc.missing_tie": 1} for cell in checks["cells_erc"].values())
