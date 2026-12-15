"""Pure builders for the T1 item-7 analog ``klt pex`` bench.

No simulator, no klt, no filesystem access: everything here is deterministic
and unit-tested (``tests/test_request.py``) so the per-cell ``klt pex`` command
behind a committed record re-derives from the committed sources it reads --
the cell config and one named item-5 record -- and can be compared to what
that record documents, argument for argument.

Per cell, one ``klt pex`` extracts the committed GDS and re-runs that cell's
two item-5 ``klt sim`` testbenches (``timing`` then ``function``, the order
the command names them) on the extracted netlist and on the schematic, per
corner. klt reports the per-row schematic-vs-extracted delta against the
testbenches' own limits -- the committed Liberty view +/- 2 %. The pin order
klt declares to extraction follows the config: inputs in config order, sorted
outputs, then the process config's VDD and VSS nets.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from ..characterize.request import CellSpec
from ..harness.klt import BATCH_CAPACITY_WAIT_S

#: Deck and PDK variant every committed PEX report names: the cells are drawn
#: against the ``sg13g2`` deck of the ``sg13g2`` PDK variant.
DECK = "sg13g2"
PDK = "sg13g2"

#: Per-testbench simulation corner timeout on both sides, the committed
#: record's value (``simulation_timeout_s`` in every committed envelope).
TIMEOUT_S = 1800

#: The two item-5 testbenches every cell is re-run through, in the order the
#: ``klt pex`` command names them.
KINDS = ("timing", "function")

BACKENDS = ("local", "batch")


class RequestError(ValueError):
    """The bench inputs are malformed (raised before klt is ever run)."""


@dataclass(frozen=True)
class PexJob:
    """One cell's ``klt pex`` run, fully described before klt is invoked."""

    cell: str
    layout: Path
    requests: tuple[Path, ...]  # timing then function
    pins: str
    extracted: Path
    report: Path

    @property
    def inputs(self) -> tuple[Path, ...]:
        """The read-only inputs: the layout and both item-5 request documents."""
        return (self.layout, *self.requests)


def pins_for(cell: CellSpec) -> str:
    """``--pins``: inputs in config order, sorted outputs, then VDD and VSS."""
    return ",".join([*cell.inputs, *sorted(cell.outputs), cell.vdd, cell.gnd])


def job_for(cell: CellSpec, gds_dir: Path, item5_dir: Path, record_dir: Path) -> PexJob:
    """Pair ``<gds_dir>/<cell>.gds`` with the same cell's timing and function
    requests from one item-5 record directory; outputs land in ``record_dir``."""
    name = cell.name
    return PexJob(
        cell=name,
        layout=Path(gds_dir) / f"{name}.gds",
        requests=tuple(Path(item5_dir) / f"{name}.{kind}.request.json" for kind in KINDS),
        pins=pins_for(cell),
        extracted=Path(record_dir) / f"{name}.extracted.spice",
        report=Path(record_dir) / f"{name}.pex.report.json",
    )


def build_command(job: PexJob, repo_root: Path, pdk_root, backend: str = "local") -> list[str]:
    """The ``klt pex`` argv for one cell, every path relative to the repo root.

    Run from the repo root so the envelope records its inputs with
    ``scope: "repo"`` exactly as the committed reports do. A batch submit
    waits for fleet capacity (the host rule); ``klt`` rejects the flag on the
    local backend.
    """
    if backend not in BACKENDS:
        raise RequestError(f"backend {backend!r} is not one of {BACKENDS}")

    def rel(p: Path) -> str:
        return os.path.relpath(p, repo_root)

    cmd = [
        "klt", "pex", rel(job.layout), *map(rel, job.requests),
        "--deck", DECK, "--pdk", PDK, "--pdk-root", str(pdk_root),
        "--pins", job.pins, "--top", job.cell, "--backend", backend, "--format", "json",
        "--timeout-s", str(TIMEOUT_S), "-o", rel(job.extracted), "--envelope-out", rel(job.report),
    ]
    if backend == "batch":
        cmd[2:2] = ["--wait-for-capacity", str(BATCH_CAPACITY_WAIT_S)]
    return cmd


def includes_cell_netlist(netlist_text: str, cell: str) -> bool:
    """Whether a testbench deck ``.include``s ``<...>/layout/lvs/netlists/<cell>.spice``.

    The pairing check: an item-5 request is that cell's testbench only if the
    deck it names includes the committed generated netlist of that same cell.
    """
    target = f"layout/lvs/netlists/{cell}.spice"
    for m in re.finditer(r"(?im)^\s*\.(?:include|inc)\s+(\S+)", netlist_text):
        if os.path.normpath(m.group(1).strip("'\"")).endswith(target):
            return True
    return False


def summarize(report: dict) -> dict:
    """The per-cell grade a ``klt pex`` envelope carries, flattened."""
    fails = [d["delta_pct"] for d in report.get("delta", []) if d.get("status") == "fail"]
    return {
        "status": report["status"],
        "passed": report["passed"],
        "failed": report["failed"],
        "errored": report["errored"],
        "schematic_failed": report["schematic_failed"],
        "body_bias": (report.get("body_bias") or {}).get("status"),
        "model_mismatch": (report.get("model_mismatch") or {}).get("kind"),
        "fail_delta_min_pct": min(fails) if fails else None,
        "fail_delta_max_pct": max(fails) if fails else None,
        "klt_version": report["provenance"]["klt_version"],
        "content_hash": report["provenance"]["input"]["content_hash"],
    }


def citations(summary: list[dict]) -> list[dict]:
    """The manifest's ``evidence."7.analog"`` list: one ``{file, content_hash}``
    per envelope, pinning ``provenance.input.content_hash``."""
    return [{"file": s["file"], "content_hash": s["content_hash"]} for s in summary]
