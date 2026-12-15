"""Run the item-7 ``klt pex`` bench and commit it as append-only evidence.

One record per invocation: ``sim/item7/records/<id>/`` holds each cell's
``.extracted.spice`` and ``klt pex`` envelope exactly as klt emitted them, and
``sim/item7/records/<id>.md`` summarises the run (the same append-only
convention ``sim/item5`` keeps: nothing is ever overwritten). A fresh record id
is claimed before klt runs, and an id that is already taken -- its directory
or its summary -- is refused rather than reused.

Unlike ``sim/item5``, a run that grades ``fail`` **is** recorded. The
post-layout parasitic delta is a finding to keep, not a broken testbench: T1
#7 [analog] is allowed to stand at ``check_failed`` (#275), and the record is
where the failing rows live. Only a run that produced no envelope at all --
klt itself failed -- raises; that is checked per cell after the inputs have
all been validated, so a bad item-5 record or a missing GDS claims no record.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
from pathlib import Path

from ..characterize.request import cells_from_config
from ..harness.klt import klt_version
from ..harness.report import allocate_record_id, commit_stamp, git_provenance
from .request import (
    PexJob,
    build_command,
    citations,
    includes_cell_netlist,
    job_for,
    summarize,
)

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
RECORDS_DIR = HERE / "records"
DEFAULT_CONFIG = REPO_ROOT / "layout" / "example_config.json"
GDS_DIR = REPO_ROOT / "layout" / "gds"
NETLISTS_DIR = REPO_ROOT / "layout" / "lvs" / "netlists"
ITEM5_RECORDS = REPO_ROOT / "sim" / "item5" / "records"


class Item7Failed(RuntimeError):
    """The bench could not run: bad inputs, or klt produced no envelope."""


class RecordExistsError(Item7Failed):
    """The record id is already taken; nothing was written."""


def run_klt_pex(cmd: list[str]) -> subprocess.CompletedProcess:
    """Run one ``klt pex`` command from the repo root and return the process.

    The exit status is klt's to interpret: a graded ``fail`` exits non-zero
    and still writes ``--envelope-out``, so the caller looks for the envelope,
    not the status.
    """
    return subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True, check=False)


def claim_record_id(records_dir: Path, record_id: str) -> Path:
    """Create ``<records_dir>/<record_id>/`` for a fresh record and return it.

    Append-only: an id whose record directory or summary already exists is
    refused, never reused -- the envelopes a record holds are evidence, and a
    second run must not write over a first one's bytes.
    """
    rec_dir, summary = records_dir / record_id, records_dir / f"{record_id}.md"
    if rec_dir.exists() or summary.exists():
        raise RecordExistsError(
            f"item 7 record {record_id} already exists under {records_dir}; "
            "refusing to overwrite it")
    rec_dir.mkdir(parents=True)
    return rec_dir


def _check_inputs(job: PexJob) -> None:
    """Every input exists, and each request is this cell's own testbench."""
    missing = [str(p) for p in job.inputs if not p.is_file()]
    if missing:
        raise Item7Failed(f"{job.cell}: missing bench inputs {missing}")
    for req in job.requests:
        deck = req.parent / json.loads(req.read_text())["netlist"]
        if not includes_cell_netlist(deck.read_text(), job.cell):
            raise Item7Failed(
                f"{req} is not a {job.cell} testbench: its deck {deck.name} does not "
                f"include layout/lvs/netlists/{job.cell}.spice")


def run_all(pdk_root, item5_record: str, backend: str = "local",
            config: Path = DEFAULT_CONFIG, gds_dir: Path = GDS_DIR,
            item5_records: Path = ITEM5_RECORDS,
            records_dir: Path = RECORDS_DIR) -> Path:
    """Run ``klt pex`` for every config cell against one item-5 record.

    ``item5_record`` names an existing record under ``item5_records`` whose
    per-cell timing and function requests are re-run on both sides; the
    return value is the summary ``<records_dir>/<id>.md``.
    """
    git = git_provenance(REPO_ROOT)
    item5_dir = item5_records / item5_record
    if not (item5_records / f"{item5_record}.md").is_file():
        raise Item7Failed(f"no item 5 record {item5_record} under {item5_records}")

    record_id = allocate_record_id(REPO_ROOT, records_dir, git=git)
    jobs = [job_for(cell, gds_dir, item5_dir, records_dir / record_id)
            for cell in cells_from_config(config, NETLISTS_DIR)]
    for job in jobs:
        _check_inputs(job)
    claim_record_id(records_dir, record_id)

    summary, commands = [], []
    for job in jobs:
        cmd = build_command(job, REPO_ROOT, pdk_root, backend)
        proc = run_klt_pex(cmd)
        if not job.report.is_file():
            raise Item7Failed(
                f"klt pex exited {proc.returncode} on {job.cell} without writing "
                f"{job.report}: {(proc.stdout + proc.stderr).strip()[:2000]}")
        grade = summarize(json.loads(job.report.read_text()))
        grade.update({"cell": job.cell,
                      "file": os.path.relpath(job.report, REPO_ROOT)})
        summary.append(grade)
        commands.append(shlex.join(cmd))

    md = records_dir / f"{record_id}.md"
    md.write_text(_render(record_id, git, item5_record, backend, summary, commands))
    return md


def _delta_range(grade: dict) -> str:
    lo, hi = grade["fail_delta_min_pct"], grade["fail_delta_max_pct"]
    if lo is None:
        return "none"
    return f"{lo:+.2f} .. {hi:+.2f} %"


def _render(record_id: str, git: dict, item5_record: str, backend: str,
            summary: list[dict], commands: list[str]) -> str:
    failing = [s for s in summary if s["status"] != "pass"]
    if failing:
        outcome = (f"**check_failed** -- {len(failing)} of {len(summary)} cells have "
                   "failing rows. T1 #7 [analog] reads `[UNMET] reason: check_failed`; "
                   "limits are the testbenches' own (committed Liberty view +/- 2 %), "
                   "unchanged, and no row is relaxed or hidden")
    else:
        outcome = "**pass on every cell**"
    lines = [
        f"# {record_id}", "",
        "**Kind**: `klt pex` post-layout deltas (T1 item 7 [analog]), TT / 1.20 V / 25 C",
        f"**Repo commit**: {commit_stamp(git)}",
        f"**Item 5 record**: `{item5_record}` (`sim/item5/records/{item5_record}/`) -- each "
        "cell's timing and function requests re-run unmodified on the schematic and on the "
        "extracted netlist",
        f"**klt**: {next((s['klt_version'] for s in summary), klt_version().removeprefix('klt '))},"
        f" {backend} backend, `--deck sg13g2 --pdk sg13g2`",
        f"**Outcome**: {outcome}", "",
        "Per cell (`pass / fail / error`, schematic-side limit failures, body bias, "
        "failing-row delta range, device model comparison):", "",
    ]
    for s in summary:
        lines.append(
            f"- `{s['file']}` (`{s['cell']}`): {s['passed']} / {s['failed']} / {s['errored']}, "
            f"schematic_failed {s['schematic_failed']}, body_bias {s['body_bias']}, "
            f"failing rows {_delta_range(s)}, model_mismatch {s['model_mismatch']}; "
            f"`provenance.input.content_hash` `{s['content_hash']}`")
    lines += ["", "Command per cell, run from the repo root:", "", "```",
              *commands, "```", "",
              "## Citations (manifest evidence entries)", "", "```json",
              json.dumps(citations(summary), indent=2), "```", ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    import argparse

    ap = argparse.ArgumentParser(
        prog="python3 -m sim.item7",
        description="Run klt pex on every config cell against one item-5 record "
                    "and append the evidence record.")
    ap.add_argument("--pdk-root", default=os.environ.get("PDK_ROOT"),
                    help="IHP-Open-PDK root, the directory holding ihp-sg13g2/ "
                         "(default: $PDK_ROOT)")
    ap.add_argument("--item5-record", required=True,
                    help="existing sim/item5/records/<id> whose per-cell timing and "
                         "function requests are re-run on both sides")
    ap.add_argument("--backend", default="local", choices=["local", "batch"])
    args = ap.parse_args(argv)
    if not args.pdk_root:
        ap.error("--pdk-root is required (or set PDK_ROOT)")
    print(run_all(args.pdk_root, args.item5_record, backend=args.backend))
    return 0
