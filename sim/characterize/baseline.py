"""Matched schematic-level SG13G2 baseline for the add8 benchmark."""

from __future__ import annotations

import hashlib
import json
import math
import re
import subprocess
from itertools import pairwise
from pathlib import Path

from .request import (
    DEFAULT_CORNER,
    PDK_VARIANT,
    CellSpec,
    RequestError,
    library_view_name,
)

ROOT = Path(__file__).resolve().parents[2]
CONFIG = Path(__file__).with_suffix(".json")
FAMILY = "sg13g2_stdcell"
NAME = library_view_name(DEFAULT_CORNER, family=f"{FAMILY}_add8_baseline")
LIB = ROOT / "views" / f"{NAME}.lib"
SPICE = "libs.ref/sg13g2_stdcell/spice/sg13g2_stdcell.spice"
VENDOR = "libs.ref/sg13g2_stdcell/lib/sg13g2_stdcell_typ_1p20V_25C.lib"


def _groups(text: str, kind: str):
    """Read groups with aligned braces, as written by IHP and klt."""
    pattern = rf"^([ \t]*){kind}\s*\((\w*)\)\s*\{{(.*?)^\1\}}"
    for match in re.finditer(pattern, text, re.MULTILINE | re.DOTALL):
        yield match[2], match[3]


def _attr(text: str, key: str) -> str | None:
    match = re.search(rf'^\s*{key}\s*:\s*"?([^";]+)"?;', text, re.MULTILINE)
    return match[1].strip() if match else None


def config_cells(config: Path, vendor: str | None = None) -> list[CellSpec]:
    """The config pins the PDK's areas for offline checking as well as its logic."""
    cells = [
        CellSpec(c["name"], tuple(c["inputs"]), c["outputs"], SPICE, area=c["area"])
        for c in json.loads(config.read_text())["cells"]
    ]
    if vendor is not None:
        validate(cells, vendor, vendor=True)
    return cells


def validate(cells: list[CellSpec], text: str, *, vendor: bool = False) -> None:
    """Check the selected subset in IHP's file or the entire emitted library."""
    blocks = dict(_groups(text, "cell"))
    if not vendor and sorted(blocks) != sorted(c.name for c in cells):
        raise RequestError("baseline cell set disagrees with config")
    for cell in cells:
        body = blocks.get(cell.name, "")
        area = float(_attr(body, "area") or "nan")
        if not math.isfinite(area) or area <= 0 or area != cell.area:
            raise RequestError(f"{cell.name} area {area} disagrees with config or is not positive")
        pins = dict(_groups(body, "pin"))
        inputs = sorted(n for n, p in pins.items() if _attr(p, "direction") == "input")
        outputs = {
            n: _attr(p, "function") for n, p in pins.items() if _attr(p, "direction") == "output"
        }
        if inputs != sorted(cell.inputs) or outputs != cell.outputs:
            raise RequestError(f"{cell.name} pins or function disagree with config")
        if not vendor:
            # Each baseline cell has one output depending on every input.
            # internal_power groups also have related_pin and must never count.
            for output in outputs:
                arcs = [_attr(t, "related_pin") for _, t in _groups(pins[output], "timing")]
                if sorted(a or "" for a in arcs) != inputs:
                    raise RequestError(
                        f"{cell.name} timing arcs into {output} {arcs} expected {inputs}"
                    )


def _delay(table: str, slew: float, load: float) -> float:
    """Linear slew interpolation at a load shared by both Liberty grids."""

    def numbers(row):
        return [float(v) for v in row.split(",")]

    x, y, *rows = map(numbers, re.findall(r'"([^"]+)"', table))
    j = y.index(load)
    for i, (lo, hi) in enumerate(pairwise(x)):
        if lo <= slew <= hi:
            return rows[i][j] + (rows[i + 1][j] - rows[i][j]) * (slew - lo) / (hi - lo)
    raise RequestError(f"slew {slew} outside reference grid")


def comparison(vendor: str, data: dict) -> list[str]:
    """Informational comparison to the unconditional vendor arc for each pin pair."""
    blocks = dict(_groups(vendor, "cell"))
    slew, load = 0.1, 0.001
    i = data["axes"]["input_transition_ns"].index(slew)
    j = data["axes"]["output_load_pf"].index(load)
    lines = [
        "## PDK comparison",
        "",
        f"Delay in ns at {slew} ns input slew and {load} pF load. Both grids include this load.",
        f"The PDK column uses the unconditional timing group in `{VENDOR}`",
        "with linear interpolation between adjacent slews. The baseline uses klt's",
        "sensitizing vector at the measured grid point. These values are for context only.",
        "",
        "| Cell | Arc | Baseline rise | PDK rise | Baseline fall | PDK fall |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for cell in data["cells"]:
        name = cell["cell"]
        pins = dict(_groups(blocks[name], "pin"))
        for arc in cell["arcs"]:
            src, dst = arc["related_pin"], arc["output_pin"]
            (timing,) = (
                t
                for _, t in _groups(pins[dst], "timing")
                if _attr(t, "related_pin") == src and not _attr(t, "when")
            )
            row = f"| {name} | {src} → {dst} |"
            for edge in ("cell_rise", "cell_fall"):
                ((_, table),) = _groups(timing, edge)
                row += f" {arc[edge][i][j]:.6g} | {_delay(table, slew, load):.6g} |"
            lines.append(row)
    return lines


def synthesize(lib: Path, cells: list[CellSpec], scratch: Path) -> dict:
    """Resolve just the staged view through a scratch klt PDK root and prove add8."""
    root = scratch / "overlay"
    variant = root / PDK_VARIANT
    (variant / "libs.tech").mkdir(parents=True)
    link = variant / "libs.ref" / FAMILY / "lib" / LIB.name
    link.parent.mkdir(parents=True)
    link.symlink_to(lib.resolve())
    source = ROOT / "flow/request-synth.json"
    request = json.loads(source.read_text())
    request["sources"] = [str((source.parent / s).resolve()) for s in request["sources"]]
    request["pdk"]["corner"] = NAME.removeprefix(FAMILY + "_")
    path = scratch / "synthesize.json"
    path.write_text(json.dumps(request))
    proc = subprocess.run(
        [
            "klt",
            "synthesize",
            "--format",
            "json",
            "--verify-equivalence",
            "--pdk",
            PDK_VARIANT,
            "--pdk-root",
            str(root),
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode:
        raise RequestError(f"add8 synthesis failed: {proc.stdout}{proc.stderr}")
    report = json.loads(proc.stdout)
    # Keep the portable report fields, omitting temporary artifact paths.
    summary = {
        "liberty": LIB.name,
        "equivalence": report["equivalence"]["status"],
        **{
            key: report[key]
            for key in (
                "status",
                "engine",
                "engine_version",
                "hdl_toplevel",
                "provenance",
                "abc_constr",
                "clock_targets",
                "netlist_sha256",
                "instance_count",
                "instance_counts_by_type",
                "area_um2",
                "cells_without_area",
            )
        },
    }
    validate_synthesis(summary, lib, {c.name for c in cells})
    return summary


def validate_synthesis(report: dict, lib: Path, cells: set[str]) -> None:
    """Bind the add8 mapping to the checked Liberty bytes at publication and in CI."""
    digest = "sha256:" + hashlib.sha256(lib.read_bytes()).hexdigest()
    if report["liberty"] != LIB.name or report["provenance"]["deck"]["content_hash"] != digest:
        raise RequestError("add8 synthesis used a different Liberty view")
    counts = report["instance_counts_by_type"]
    if (
        report["hdl_toplevel"] != "add8"
        or report["status"] != "ok"
        or report["equivalence"] != "equivalent"
        or report["cells_without_area"]
        or not counts
        or set(counts) - cells
        or sum(counts.values()) != report["instance_count"]
    ):
        raise RequestError(f"incomplete add8 mapping against {NAME}: {counts}")
