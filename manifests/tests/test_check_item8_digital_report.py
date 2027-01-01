"""The attested report and inventory must associate each number with its source."""

import hashlib
import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import check_item8_digital_report as checker
import run_benchmark

BASELINE_LABELS = [
    "Post-synthesis cell area (row 10)",
    "Liberty leakage sum (context)",
    "ABC critical-path delay, typ corner (row 12 basis 3, synthesis estimate)",
    "Routed die area (post-layout, labelled separately)",
    "Routed core area (post-layout, labelled separately)",
]


def test_committed_report_matches():
    assert checker.main() == 0


@pytest.mark.parametrize(
    "first, second",
    [
        ("196.607", "212.095"),  # Fmax at different corners
        ("1674.45 um2", "850.954 um2"),  # die and core area
        *itertools.combinations(BASELINE_LABELS, 2),  # all 10 baseline label swaps
    ],
)
def test_misassigned_values_or_labels_fail(tmp_path, monkeypatch, first, second):
    text = checker.REPORT.read_text()
    assert text.count(first) == text.count(second) == 1
    report = tmp_path / "REPORT.md"
    report.write_text(
        text.replace(first, "SWAP").replace(second, first).replace("SWAP", second)
    )
    monkeypatch.setattr(checker, "REPORT", report)
    assert checker.main() == 1


@pytest.mark.parametrize("i, j", [(0, 1), (0, 2), (1, 2)])
def test_reordered_sta_corners_fail(tmp_path, monkeypatch, i, j):
    sta = json.loads(checker.STA_FILE.read_text())
    sta["corners"][i], sta["corners"][j] = sta["corners"][j], sta["corners"][i]
    sta_file = tmp_path / "sta.json"
    sta_file.write_text(json.dumps(sta))
    monkeypatch.setattr(checker, "STA_FILE", sta_file)
    assert checker.main() == 1


@pytest.mark.parametrize(
    "corner, metric, bad_field",
    [
        ("typ_1p20V_25C", "fmax", "corners.1.fmax_mhz"),
        ("typ_1p20V_25C", "power", "corners.2.estimated_power_mw"),
        ("fast_1p32V_m40C", "fmax", "corners.0.fmax_mhz"),
        ("slow_1p08V_125C", "power", "corners.1.estimated_power_mw"),
        ("typ_1p20V_25C", "fmax", "corners.0.estimated_power_mw"),
        ("typ_1p20V_25C", "power", "corners.0.fmax_mhz"),
    ],
)
def test_misbound_inventory_sta_metric_fails(
    tmp_path, monkeypatch, corner, metric, bad_field
):
    inv = json.loads(checker.INVENTORY.read_text())
    inv["metrics"][corner][metric]["field"] = bad_field
    inv_file = tmp_path / "item8.digital.json"
    inv_file.write_text(json.dumps(inv))
    monkeypatch.setattr(checker, "INVENTORY", inv_file)
    assert checker.main() == 1


def test_equal_values_still_check_corner_and_field_identity(tmp_path, monkeypatch):
    sta = json.loads(checker.STA_FILE.read_text())
    text = checker.REPORT.read_text()
    # Give fast corner the same fmax_mhz as typ, and set worst_slack_ns equal too,
    # so value comparison alone could not catch a wrong corner or wrong field.
    old_fast_fmax = str(sta["corners"][1]["fmax_mhz"])
    old_typ_slack = str(sta["corners"][0]["worst_slack_ns"])
    typ_fmax = sta["corners"][0]["fmax_mhz"]
    sta["corners"][1]["fmax_mhz"] = typ_fmax
    sta["corners"][0]["worst_slack_ns"] = typ_fmax
    sta_file = tmp_path / "sta.json"
    sta_file.write_text(json.dumps(sta))
    report = tmp_path / "REPORT.md"
    report.write_text(
        text.replace(old_fast_fmax, str(typ_fmax)).replace(old_typ_slack, str(typ_fmax))
    )
    monkeypatch.setattr(checker, "STA_FILE", sta_file)
    monkeypatch.setattr(checker, "REPORT", report)
    assert checker.main() == 0

    inv = json.loads(checker.INVENTORY.read_text())
    inv["metrics"]["typ_1p20V_25C"]["fmax"]["field"] = "corners.1.fmax_mhz"
    inv_file = tmp_path / "item8.digital.json"
    inv_file.write_text(json.dumps(inv))
    monkeypatch.setattr(checker, "INVENTORY", inv_file)
    assert checker.main() == 1

    inv["metrics"]["typ_1p20V_25C"]["fmax"]["field"] = "corners.0.worst_slack_ns"
    inv_file.write_text(json.dumps(inv))
    assert checker.main() == 1


def test_misbound_inventory_area_fails(tmp_path, monkeypatch):
    inv = json.loads(checker.INVENTORY.read_text())
    inv["metrics"]["typ_1p20V_25C"]["area"] = {
        "envelope": checker.PAR,
        "field": "core_area_um2",
    }
    inv_file = tmp_path / "item8.digital.json"
    inv_file.write_text(json.dumps(inv))
    monkeypatch.setattr(checker, "INVENTORY", inv_file)
    assert checker.main() == 1


BENCH_RECORD = "flow/records/20261228-bbebfb5"
ROWS = ("spec-row-10-benchmark-cell-area", "spec-row-11-benchmark-energy", "spec-row-12-benchmark-clock-period")


def _rewire(tmp_path, monkeypatch, edit_benchmark=None, edit_inventory=None):
    """Serve a copy of the record tree and inventory from a temporary root."""
    root = tmp_path / f"root{len(list(tmp_path.iterdir()))}"
    for rel in ("views", "flow/records/20261123-item8-digital", "flow/records/20261104-df96543",
                "flow/records/20261121-be3a384", BENCH_RECORD, "flow/benchmark", "rtl"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(checker.ROOT / rel, root / rel)
    bench = json.loads((root / BENCH_RECORD / "benchmark.json").read_text())
    if edit_benchmark:
        edit_benchmark(bench)
    (root / BENCH_RECORD / "benchmark.json").write_text(json.dumps(bench))
    inv = json.loads(checker.INVENTORY.read_text())
    if edit_inventory:
        edit_inventory(inv)
    inv_file = root / "item8.digital.json"
    inv_file.write_text(json.dumps(inv))
    monkeypatch.setattr(checker, "ROOT", root)
    monkeypatch.setattr(checker, "INVENTORY", inv_file)
    monkeypatch.setattr(checker, "REPORT", root / checker.REPORT_REL)
    return root


def _uncite(*rows):
    def edit(inv):
        for row in rows:
            inv["citations"].pop(row)
        inv["uncited_rows"] = [{"row": row, "issue": 286} for row in rows]

    return edit


SUMMARY = "**Rows 10 and 11 miss their target; row 12 meets it.**"
AREA_AND_DELAY = "**Row 10 misses its target; row 12 meets it.**"


def _unmeasured_report(tmp_path, monkeypatch, numbers, status, sentence):
    lines = []
    for line in checker.REPORT.read_text().splitlines():
        if line.startswith(tuple(f"| {n} |" for n in numbers)):
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            line = "| " + " | ".join([*cells[:2], "-", "-", "-", cells[5], "unmeasured"]) + " |"
        elif line.startswith(("| own |", "| baseline |")):
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            for number in numbers:  # the per-leg columns that carry that row's results
                for column in {10: (1, 2), 11: (3,), 12: (4,)}[number]:
                    cells[column] = "-"
            line = "| " + " | ".join(cells) + " |"
        lines.append(line)
    text = "\n".join(lines).replace("rows 10-12: owned, measured", f"rows 10-12: owned, {status}")
    assert text.count(SUMMARY) == 1
    report = tmp_path / "REPORT.md"
    report.write_text(text.replace(SUMMARY, sentence))
    monkeypatch.setattr(checker, "REPORT", report)


@pytest.mark.parametrize("name", ["own", "baseline"])
def test_missing_leg_fails_cited_rows(tmp_path, monkeypatch, name):
    _rewire(tmp_path, monkeypatch, lambda bench: bench["legs"].update({name: None}))
    assert checker.main() == 1


@pytest.mark.parametrize("row", ROWS)
def test_row_without_citations_fails(tmp_path, monkeypatch, row):
    _rewire(tmp_path, monkeypatch, None, lambda inv: inv["citations"].update({row: []}))
    assert checker.main() == 1


def test_incomplete_energy_pair_leaves_only_row_11_unmeasured(tmp_path, monkeypatch):
    root = _rewire(tmp_path, monkeypatch)
    (root / BENCH_RECORD / "own/activity.json").unlink()
    assert checker.main() == 1  # row 11 cannot stay cited
    monkeypatch.undo()

    root = _rewire(tmp_path, monkeypatch, None, _uncite(ROWS[1]))
    (root / BENCH_RECORD / "own/activity.json").unlink()
    _unmeasured_report(tmp_path, monkeypatch, [11], "partly measured", AREA_AND_DELAY)
    assert checker.main() == 0


@pytest.mark.parametrize(
    "column, value",
    [(2, "219.647"), (3, "155.32"), (4, "1.4142x"), (6, "miss")],
    ids=["missing-leg-value", "other-leg-value", "ratio", "verdict"],
)
def test_unmeasured_row_prints_no_result(tmp_path, monkeypatch, column, value):
    root = _rewire(tmp_path, monkeypatch, None, _uncite(ROWS[1]))
    (root / BENCH_RECORD / "own/activity.json").unlink()
    _unmeasured_report(tmp_path, monkeypatch, [11], "partly measured", AREA_AND_DELAY)
    assert checker.main() == 0
    lines = checker.REPORT.read_text().splitlines()
    index = next(i for i, line in enumerate(lines) if line.startswith("| 11 |"))
    cells = [cell.strip() for cell in lines[index].strip("|").split("|")]
    cells[column] = value
    lines[index] = "| " + " | ".join(cells) + " |"
    checker.REPORT.write_text("\n".join(lines))
    assert checker.main() == 1


ROW_11 = "| 11 | Energy over 1000 vectors, pJ | 219.647 | 155.32 | 1.4142x | <= 1.00x | miss |"
BAD_ROW_11 = ROW_11.replace("1.4142x | <= 1.00x | miss", "0.9000x | <= 1.00x | met")


@pytest.mark.parametrize(
    "replacement",
    [
        ROW_11.replace(", pJ", ", nJ"),  # wrong unit
        f"{BAD_ROW_11}\n{ROW_11}",  # contradictory duplicate before the row
        f"{ROW_11}\n{BAD_ROW_11}",  # ... and after it
        f"{ROW_11}\n{BAD_ROW_11} extra |",  # malformed duplicate
        f" {BAD_ROW_11}\n{ROW_11}",  # indented row, which Markdown still renders
        "",  # row dropped
    ],
)
def test_measured_row_must_appear_once_with_its_unit(tmp_path, monkeypatch, replacement):
    text = checker.REPORT.read_text()
    assert text.count(ROW_11) == 1
    report = tmp_path / "REPORT.md"
    report.write_text(text.replace(ROW_11, replacement))
    monkeypatch.setattr(checker, "REPORT", report)
    assert checker.main() == 1


@pytest.mark.parametrize(
    "trailing",
    [
        f" {BAD_ROW_11}",  # indented
        BAD_ROW_11.lstrip("| "),  # no opening pipe
        f"\t{BAD_ROW_11}",
        f"\x0c\n{BAD_ROW_11}",  # a form feed does not end a line or the table
        f"\xa0\n{BAD_ROW_11}",  # nor is a no-break space a blank line
    ],
    ids=["indented", "no-opening-pipe", "tab", "form-feed", "no-break-space"],
)
def test_row_trailing_the_pair_table_fails(tmp_path, monkeypatch, trailing):
    text = checker.REPORT.read_text()
    last = next(line for line in text.splitlines() if line.startswith("| 12 |"))
    assert text.count(f"{last}\n\n") == 1
    report = tmp_path / "REPORT.md"
    report.write_text(text.replace(f"{last}\n", f"{last}\n{trailing}\n"))
    monkeypatch.setattr(checker, "REPORT", report)
    assert checker.main() == 1


def test_second_pair_table_fails(tmp_path, monkeypatch):
    report = tmp_path / "REPORT.md"
    report.write_text(f"{checker.REPORT.read_text()}\n{checker.PAIR_HEADING}\n|---|\n{BAD_ROW_11}\n")
    monkeypatch.setattr(checker, "REPORT", report)
    assert checker.main() == 1


def test_uncited_rows_pass_without_a_benchmark(tmp_path, monkeypatch):
    _rewire(tmp_path, monkeypatch, None, _uncite(*ROWS))
    assert checker.main() == 1  # the report still prints measured rows
    _unmeasured_report(tmp_path, monkeypatch, [10, 11, 12], "unmeasured", checker.NONE_MEASURED)
    assert checker.main() == 0
    report = checker.REPORT.read_text()
    for stale in (SUMMARY, ""):  # a left-over verdict, or no summary at all
        checker.REPORT.write_text(report.replace(checker.NONE_MEASURED, stale))
        assert checker.main() == 1


@pytest.mark.parametrize(
    "edit",
    [
        lambda text: f"{text}\n{AREA_AND_DELAY}\n",  # correction appended to a stale opening
        lambda text: text.replace(SUMMARY, f"{SUMMARY} {AREA_AND_DELAY}"),  # both in place
        lambda text: f"{text}\nRow 11\nmeets its target.\n",  # unemphasized and wrapped
        lambda text: f"{text.replace(SUMMARY, '')}\n{SUMMARY}\n",  # outside its section
        lambda text: f"{text}\nSpec rows 10-12: owned, partly measured\n",  # second status
    ],
    ids=["appended", "adjacent", "plain-prose", "moved", "second-status"],
)
def test_report_states_one_verdict(tmp_path, monkeypatch, edit):
    report = tmp_path / "REPORT.md"
    report.write_text(edit(checker.REPORT.read_text()))
    monkeypatch.setattr(checker, "REPORT", report)
    assert checker.main() == 1


def test_stale_summary_fails_a_partial_report(tmp_path, monkeypatch):
    root = _rewire(tmp_path, monkeypatch, None, _uncite(ROWS[1]))
    (root / BENCH_RECORD / "own/activity.json").unlink()
    _unmeasured_report(tmp_path, monkeypatch, [11], "partly measured", f"{SUMMARY} {AREA_AND_DELAY}")
    assert checker.main() == 1


def test_area_only_report_needs_no_timing_report(tmp_path, monkeypatch):
    """With a timing report missing, row 10 is still measured."""
    _area_only(tmp_path, monkeypatch)
    assert checker.main() == 0


@pytest.mark.skipif(
    not os.environ.get("KLT_ATTEST"),
    reason="set KLT_ATTEST to a klt whose attester accepts the item 8 inventory",
)
def test_area_only_report_is_attestable(tmp_path, monkeypatch):
    """The same case through a real attester, chosen explicitly and never taken from PATH."""
    checker_source = Path(checker.__file__)
    root = _area_only(tmp_path, monkeypatch)
    assert checker.main() == 0
    shutil.copy(checker.REPORT, root / checker.REPORT_REL)
    (root / "manifests/inventories").mkdir(parents=True)
    shutil.copy(checker_source, root / "manifests")
    inv = json.loads(checker.INVENTORY.read_text())
    for name in ("own", "baseline"):
        inv["envelope_checks"].pop(f"{BENCH_RECORD}/{name}/sta.json")
    (root / "manifests/inventories/item8.digital.json").write_text(json.dumps(inv))
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    attest = subprocess.run(
        [os.environ["KLT_ATTEST"], "signoff", "--attest", "8", "--inventory", "manifests/inventories/item8.digital.json", "-o", "out.json"],
        cwd=root, capture_output=True, text=True, timeout=120,
    )
    assert attest.returncode == 0, attest.stdout + attest.stderr
    envelope = json.loads((root / "out.json").read_text())
    assert envelope["status"] == "pass"
    assert not checker.verdict_claims(envelope["attestation"]["description"])


def _area_only(tmp_path, monkeypatch, edit_benchmark=None):
    root = _rewire(tmp_path, monkeypatch, edit_benchmark, _uncite(*ROWS[1:]))
    (root / BENCH_RECORD / "own/sta.json").unlink()
    _unmeasured_report(tmp_path, monkeypatch, [11, 12], "partly measured", "**Row 10 misses its target.**")
    return root


def test_area_only_report_carries_no_unmeasured_result(tmp_path, monkeypatch):
    _area_only(tmp_path, monkeypatch)
    assert checker.main() == 0
    text = checker.REPORT.read_text()
    assert checker.verdict_claims(text) == checker.verdict_claims("**Row 10 misses its target.**")
    for value in ("1.4142", "1.0724", "219.647", "155.32", "1.041045", "0.97075", "0.0219647", "cell outputs, slack"):
        assert value not in text


@pytest.mark.parametrize(
    "stale",
    [
        "The own delay is 1.0724x the baseline's.",
        "Energy is 1.4142× the baseline's.",
        f"{checker.DETAIL_HEADING}\n|---|\n| own | - | - | 0.0219647 | - |",
    ],
    ids=["delay-ratio", "energy-ratio", "second-detail-table"],
)
def test_area_only_report_rejects_stale_result_text(tmp_path, monkeypatch, stale):
    _area_only(tmp_path, monkeypatch)
    checker.REPORT.write_text(f"{checker.REPORT.read_text()}\n\n{stale}\n")
    assert checker.main() == 1


@pytest.mark.parametrize("column, value", [(3, "0.0219647"), (4, "`b[0]` -> `sum[7]`")])
def test_area_only_detail_table_is_blank_for_unmeasured_rows(tmp_path, monkeypatch, column, value):
    _area_only(tmp_path, monkeypatch)
    lines = checker.REPORT.read_text().splitlines()
    index = next(i for i, line in enumerate(lines) if line.startswith("| own |"))
    cells = [cell.strip() for cell in lines[index].strip("|").split("|")]
    cells[column] = value
    lines[index] = "| " + " | ".join(cells) + " |"
    checker.REPORT.write_text("\n".join(lines))
    assert checker.main() == 1


@pytest.mark.parametrize(
    "claim", ["Rows 10 and 11 miss their target and row 12 meets it.", "Delay is 1.0724x."]
)
def test_inventory_description_states_no_result(tmp_path, monkeypatch, claim):
    _rewire(tmp_path, monkeypatch, None, lambda inv: inv.update(description=f"{inv['description']} {claim}"))
    assert checker.main() == 1


def test_area_rejects_the_other_legs_liberty(tmp_path, monkeypatch):
    """Both views define the own cell names, so a self-consistent repricing must still fail."""

    def reprice(bench):
        own, base = bench["legs"]["own"], bench["legs"]["baseline"]
        cells = run_benchmark.liberty_cells(checker.ROOT / base["liberty"])
        area = round(sum(n * cells[t]["area_um2"] for t, n in own["instance_counts_by_type"].items()), 4)
        own.update(liberty=base["liberty"], liberty_sha256=base["liberty_sha256"], area_um2=area)
        ratio = area / base["area_um2"]
        bench["ratios_own_over_baseline"]["area"] = round(ratio, 4)
        repriced.update(area=f"{area}", ratio=f"{ratio:.4f}x")

    repriced = {}
    _area_only(tmp_path, monkeypatch, reprice)
    text = checker.REPORT.read_text()
    text = text.replace("495.3312 (97)", f"{repriced['area']} (97)").replace("1.2026x", repriced["ratio"])
    text = text.replace("156.6432 + 338.688 = 495.3312", repriced["area"])
    checker.REPORT.write_text(text)
    assert checker.area_of_leg(
        json.loads((checker.ROOT / BENCH_RECORD / "benchmark.json").read_text()), checker.ROOT / BENCH_RECORD, "own"
    ) is None
    assert checker.main() == 1


@pytest.mark.parametrize("key", ["area", "energy", "delay"])
def test_stored_ratio_must_match(tmp_path, monkeypatch, key):
    _rewire(tmp_path, monkeypatch, lambda bench: bench["ratios_own_over_baseline"].update({key: 999}))
    assert checker.main() == 1


@pytest.mark.parametrize("file", ["activity.json", "sta.request.json", "../vectors.txt"])
def test_energy_stimulus_and_annotations_are_checked(tmp_path, monkeypatch, file):
    root = _rewire(tmp_path, monkeypatch)
    path = root / BENCH_RECORD / "own" / file
    if file == "../vectors.txt":
        path = root / BENCH_RECORD / "vectors.txt"
        path.write_text("00 00 0\n" + path.read_text().split("\n", 1)[1])
    else:
        data = json.loads(path.read_text())
        pins = data["constraints"]["power_activity_pins"] if file == "sta.request.json" else list(data.values())
        pins[0]["duty"] += 0.01
        path.write_text(json.dumps(data))
    assert checker.main() == 1


ROW_11_FAILS = "spec-row-11-benchmark-energy: the own leg is incomplete or does not recompute."


@pytest.mark.parametrize(
    "rewrite",
    [
        lambda data: data.replace(b"\n", b"\r\n"),
        lambda data: data.removesuffix(b"\n"),
        lambda data: data + b"\n",
    ],
    ids=["crlf", "no-final-newline", "extra-newline"],
)
def test_energy_vectors_are_compared_byte_for_byte(tmp_path, monkeypatch, capsys, rewrite):
    """A `vectors.txt` holding every seeded vector still fails row 11 when only its line
    endings differ from what the benchmark writes (issue #555)."""
    root = _rewire(tmp_path, monkeypatch)
    path = root / BENCH_RECORD / "vectors.txt"
    original = path.read_bytes()
    path.write_bytes(rewrite(original))
    assert path.read_bytes().split() == original.split() and path.read_bytes() != original
    assert checker.main() == 1
    assert ROW_11_FAILS in capsys.readouterr().out


def _refuse_scratch(monkeypatch):
    def refuse(*args, **kwargs):
        raise OSError("no scratch space")

    for name in ("TemporaryDirectory", "TemporaryFile", "NamedTemporaryFile", "mkdtemp", "mkstemp"):
        monkeypatch.setattr(tempfile, name, refuse)


def test_energy_check_needs_no_scratch_file(monkeypatch, capsys):
    """Row 11 holds the recorded vectors to bytes it generates in memory, so a host that
    cannot create a temporary file still verifies the committed record (issue #555)."""
    _refuse_scratch(monkeypatch)
    assert checker.main() == 0, capsys.readouterr().out
    bench = json.loads((checker.ROOT / BENCH_RECORD / "benchmark.json").read_text())
    for name in ("own", "baseline"):
        assert checker.energy_of_leg(bench, checker.ROOT / BENCH_RECORD, name) == bench["legs"][name]["energy_pj"]


def test_netlist_with_unmapped_logic_has_no_census(tmp_path):
    netlist = tmp_path / "add8.v"
    netlist.write_text("module add8(a, y);\n  assign y = a[0] & a[1];\nendmodule\n")
    assert checker.netlist_census(netlist) is None


def test_runner_census_rejects_unmapped_cells(tmp_path):
    """Logic ABC left as an `assign` and a cell outside the Liberty both fail the census,
    the first by the netlist text alone (issue #518)."""
    netlist = tmp_path / "add8.v"
    netlist.write_text("module add8(input a, input b, output y);\n  assign y = a & b;\nendmodule\n")
    with pytest.raises(SystemExit, match="unmapped logic"):
        run_benchmark.netlist_cells(netlist, {}, tmp_path)
    netlist.write_text("module add8(input a, input b, output y);\n  wire n;\n  sg13g2_nand2_1 g1 (.A(a), .B(b), .Y(n));\n"
                       "  sg13g2_inv_1 g2 (.A(n), .Y(y));\nendmodule\n")
    with pytest.raises(SystemExit, match="outside its Liberty: sg13g2_inv_1, sg13g2_nand2_1"):
        run_benchmark.netlist_cells(netlist, {}, tmp_path)
    if not shutil.which("yosys"):
        pytest.skip("yosys not installed")
    with pytest.raises(SystemExit, match="outside its Liberty: sg13g2_inv_1"):
        run_benchmark.netlist_cells(netlist, {"sg13g2_nand2_1": {"pins": {}}}, tmp_path)


def test_paired_values_cannot_be_swapped_or_edited(tmp_path, monkeypatch):
    text = checker.REPORT.read_text()
    assert text.count("495.3312 (97)") == text.count("411.8688 (39)") == text.count("1.2026x") == 1
    for old, new in (("495.3312 (97)", "411.8688 (39)"), ("1.2026x", "1.0000x"), ("| 12 | Worst input-to-output data-path delay, ns | 1.041045", "| 12 | Worst input-to-output data-path delay, ns | 0.97075")):
        report = tmp_path / "REPORT.md"
        report.write_text(text.replace(old, new))
        monkeypatch.setattr(checker, "REPORT", report)
        assert checker.main() == 1


@pytest.mark.parametrize(
    "edit",
    [
        lambda leg: leg.update(area_um2=411.8688),
        lambda leg: leg.update(equivalence="not_proven"),
        lambda leg: leg.update(instance_counts_by_type={"sg13g2_inv_1": 1}),
        lambda leg: leg["worst_setup_path"].update(data_path_delay_ns=0.97075),
        lambda leg: leg.update(energy_pj=155.32),
    ],
)
def test_summary_must_follow_the_leg_inputs(tmp_path, monkeypatch, edit):
    _rewire(tmp_path, monkeypatch, lambda bench: edit(bench["legs"]["own"]))
    assert checker.main() == 1


@pytest.mark.parametrize("leg", ["own", "baseline"])
def test_benchmark_record_keeps_its_logs(leg):
    """The report says each leg keeps its mapping and proof logs; `*.log` is ignored elsewhere."""
    record = checker.ROOT / BENCH_RECORD / leg
    assert (record / "yosys.log").is_file()
    assert "SAT proof finished - no model found: SUCCESS!" in (record / "equiv.log").read_text()


def test_equivalence_script_names_no_host_path(tmp_path, monkeypatch):
    def fake_run(argv, cwd, log=None):
        (cwd / "equiv.log").write_text("SAT proof finished - no model found: SUCCESS!\n")

    monkeypatch.setattr(run_benchmark, "run", fake_run)
    run_benchmark.prove_equivalent(tmp_path / "add8.v", {}, tmp_path)
    assert str(run_benchmark.ROOT) not in (tmp_path / "equiv.ys").read_text()


def test_row_10_liberty_areas_match_the_placement_checked_view():
    """`check-ci.sh views` checks areas in the TT view only; row 10 divides the add8 view."""
    checked = run_benchmark.liberty_cells(checker.ROOT / "views/sg13g2_stdcells_tt_1p20v_25c.lib")
    own = run_benchmark.liberty_cells(run_benchmark.LEGS["own"]["lib"])
    assert own
    assert {n: c["area_um2"] for n, c in own.items()} == {n: checked[n]["area_um2"] for n in own}


def test_sta_report_of_another_netlist_fails(tmp_path, monkeypatch):
    record = _rewire(tmp_path, monkeypatch) / BENCH_RECORD
    superseded = checker.run_benchmark.ROOT / "flow/records/20261228-39bba18/baseline/sta.json"
    shutil.copyfile(superseded, record / "baseline/sta.json")
    assert checker.main() == 1


@pytest.mark.parametrize("name", ["own", "baseline"])
def test_sta_request_edited_after_the_run_fails(tmp_path, monkeypatch, name):
    record = _rewire(tmp_path, monkeypatch) / BENCH_RECORD
    path = record / name / "sta.request.json"
    request = json.loads(path.read_text())
    request["constraints"]["clock_period_ns"] = 5.0
    path.write_text(json.dumps(request))
    assert checker.main() == 1


@pytest.mark.parametrize("name", ["own", "baseline"])
def test_leg_timed_under_other_constraints_fails(tmp_path, monkeypatch, name):
    """A self-consistent report and request still have to use the shared constraints."""
    record = _rewire(tmp_path, monkeypatch) / BENCH_RECORD
    path = record / name / "sta.request.json"
    request = json.loads(path.read_text())
    request["constraints"]["output_load_pf"] = 0.012
    path.write_text(json.dumps(request))
    report = json.loads((record / name / "sta.json").read_text())
    canonical = json.dumps(request, sort_keys=True, separators=(",", ":")).encode()
    report["provenance"]["request_sha256"] = hashlib.sha256(canonical).hexdigest()
    (record / name / "sta.json").write_text(json.dumps(report))
    assert checker.main() == 1
