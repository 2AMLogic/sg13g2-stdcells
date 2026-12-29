"""Run ``klt characterize`` and append the raw measurements as an evidence record.

Single corner per invocation. Multi-corner (FF/SS) is one invocation per corner
with ``--backend batch`` -- never a local loop (host rule). Records are
append-only: a new run mints a new record id; nothing is overwritten.

Every run captures the PDK revision of its ``--pdk-dir`` checkout first
(:func:`pdk_provenance`): the IHP-Open-PDK commit, written into the record
header and the view's provenance sidecar. A PDK directory that is not a
clean IHP-Open-PDK git checkout refuses the run before anything is written.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from ..harness.evidence import CharacterizationExtensions
from ..harness.klt import BATCH_CAPACITY_WAIT_S, klt_version
from ..harness.report import allocate_record_id, commit_stamp, git_provenance
from . import baseline
from .request import (DEFAULT_CORNER, CellSpec, build_library_request, cells_from_config,
                      library_view_name)

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
RECORDS_DIR = HERE / "records"

TABLES = ("cell_rise", "cell_fall", "rise_transition", "fall_transition", "rise_power", "fall_power")


class CharacterizeFailed(RuntimeError):
    pass


#: The PDK this library is characterized against, and the origin-URL marker a
#: ``--pdk-dir`` checkout must carry for :func:`pdk_provenance` to accept it.
#: The remote check is what keeps a PDK copied inside another git tree (this
#: repo's, for instance) from acquiring the enclosing project's SHA: the copy
#: resolves to a repository whose origin is not IHP-Open-PDK, and the capture
#: fails loudly instead of stamping a revision the PDK files never had.
PDK_NAME = "IHP-Open-PDK"
_PDK_ORIGIN_MARKER = "ihp-open-pdk"
_HEX_SHA_RE = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


#: Worker-image PDK install version that corresponds to a pinned IHP-Open-PDK
#: revision (tag ``v0.3.0``). A batch run simulates the *worker's* models, so the
#: submitter's checkout SHA may only be stamped when the worker reports the
#: install version mapped here; an unmapped revision refuses batch publication.
WORKER_PDK_VERSIONS = {"5cccb161f7492697cfa52eb14dc03beb00bdca9e": "0.3.0"}


def _install_version(block) -> str | None:
    install = (block.get("pdk") or {}).get("install") if isinstance(block, dict) else None
    return install.get("version") if isinstance(install, dict) else None


def _worker_pdk_versions(report: dict) -> list:
    """One observed install version per worker the report lists.

    A listed fleet member with no ``worker_environment`` contributes ``None``
    (missing evidence), so it fails the comparison instead of being skipped.
    """
    remote = (report.get("environment") or {}).get("remote") or {}
    versions = []
    if remote.get("worker_environment") is not None:
        versions.append(_install_version(remote["worker_environment"]))
    for member in remote.get("fleet") or []:
        env = member.get("worker_environment") if isinstance(member, dict) else None
        versions.append(_install_version(env))
    return versions


def expected_worker_version(pdk: dict) -> str:
    """Worker install version for ``pdk["revision"]``; refuses an unmapped revision."""
    expected = WORKER_PDK_VERSIONS.get(pdk["revision"])
    if expected is None:
        raise CharacterizeFailed(
            f"PDK revision {pdk['revision'][:12]} has no known worker install version; "
            f"cannot verify the batch worker's models match it -- refusing to publish")
    return expected


def verify_worker_pdk(response: dict, pdk: dict, base: Path) -> None:
    """Refuse a batch run whose worker PDK is not the revision about to be stamped.

    Reads each cell's sim report (``simulation.report``) for the worker-observed
    ``pdk.install.version`` and requires it to equal :data:`WORKER_PDK_VERSIONS`
    for ``pdk["revision"]``. Missing evidence fails closed.
    """
    expected = expected_worker_version(pdk)
    seen = []
    for entry in response.get("cells") or []:
        rpt = (entry.get("simulation") or {}).get("report")
        if not rpt:
            raise CharacterizeFailed("batch response carries no sim report; cannot verify worker PDK")
        path = Path(rpt) if Path(rpt).is_absolute() else base / rpt
        try:
            versions = _worker_pdk_versions(json.loads(path.read_text()))
        except (OSError, ValueError) as exc:
            raise CharacterizeFailed(f"cannot read sim report {path} to verify worker PDK: {exc}") from exc
        seen += versions or [None]
    if not seen or any(v != expected for v in seen):
        raise CharacterizeFailed(
            f"batch worker PDK install version {sorted(map(str, set(seen)))} does not match "
            f"{expected!r} expected for {pdk['name']} @ {pdk['revision']}; nothing published")


def pdk_provenance(pdk_dir) -> dict:
    """``{"name": PDK_NAME, "revision": <full commit SHA>}`` of the ``--pdk-dir`` checkout.

    Captured once per run, before klt is called or anything is written, so a
    failing capture leaves no partial artifacts. Refuses to run
    (:class:`CharacterizeFailed`) when the revision cannot be recorded
    honestly:

    - ``pdk_dir`` is not inside a git work tree, or the work tree has no
      commit checked out (a plain unpacked tarball has no revision at all);
    - the enclosing repository's ``origin`` does not name IHP-Open-PDK -- a
      PDK copied into an unrelated git tree must never acquire that tree's
      SHA, and a mirror of unknown provenance is not a pin;
    - the checkout is dirty -- modified or untracked content means the
      simulated models are not the ones the recorded commit describes.

    The variant directory may be a subdirectory of the checkout (the usual
    ``<clone>/ihp-sg13g2`` layout): git resolves from it, the SHA and the
    cleanliness are the whole repository's.
    """
    pdk = Path(pdk_dir).resolve()

    def git(*args: str) -> str:
        try:
            proc = subprocess.run(["git", "-C", str(pdk), *args],
                                  capture_output=True, text=True, check=False)
        except OSError as exc:
            raise CharacterizeFailed(f"PDK revision capture failed: {exc}") from exc
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip().splitlines()
            raise CharacterizeFailed(
                f"cannot determine the PDK revision of {pdk}: git {' '.join(args)} "
                f"exited {proc.returncode}"
                + (f": {detail[-1]}" if detail else ""))
        return proc.stdout.strip()

    if git("rev-parse", "--is-inside-work-tree") != "true":
        raise CharacterizeFailed(
            f"cannot determine the PDK revision of {pdk}: not inside a git work "
            f"tree -- check out IHP-Open-PDK at a named commit and pass its "
            f"ihp-sg13g2 variant directory")
    revision = git("rev-parse", "HEAD")
    if not _HEX_SHA_RE.fullmatch(revision):
        raise CharacterizeFailed(
            f"cannot determine the PDK revision of {pdk}: HEAD is {revision!r}, "
            f"not a commit SHA -- the checkout names no revision to record")
    origin = git("remote", "get-url", "origin")
    if _PDK_ORIGIN_MARKER not in origin.lower():
        raise CharacterizeFailed(
            f"{pdk} is inside a git repository whose origin is {origin!r}, not "
            f"an IHP-Open-PDK checkout -- a PDK copied into another project's "
            f"tree would silently stamp that project's SHA; refusing")
    if git("status", "--porcelain"):
        raise CharacterizeFailed(
            f"the IHP-Open-PDK checkout at {pdk} is dirty -- the models about "
            f"to be simulated would not be the ones commit {revision[:12]} "
            f"describes; re-checkout clean and retry")
    return {"name": PDK_NAME, "revision": revision}


def run_klt(request: dict, *, workdir: Path, backend: str = "local",
            lib_path: Path | None = None, resume: bool = False) -> dict:
    """Write ``request`` to ``workdir``, run klt, return the parsed JSON response.

    Raises :class:`CharacterizeFailed` loudly on a non-zero exit or unparsable output
    (e.g. a missing cell/arc) -- nothing is recorded in that case.

    The caller owns ``workdir`` and its cleanup. ``resume`` reuses the cells
    an earlier attempt in the same ``workdir`` already collected, and
    re-attaches to batch jobs it already submitted.
    """
    scratch = Path(workdir)
    scratch.mkdir(parents=True, exist_ok=True)
    req_path = scratch / "request.json"
    req_path.write_text(json.dumps(request, indent=2) + "\n")
    cmd = ["klt", "characterize", "--format", "json", "--backend", backend,
           "-o", str(scratch / "out"), str(req_path)]
    if lib_path is not None:
        cmd[-1:-1] = ["--lib", str(lib_path)]
    if resume:
        cmd[-1:-1] = ["--resume"]
    if backend == "batch":
        cmd[-1:-1] = ["--wait-for-capacity", str(BATCH_CAPACITY_WAIT_S)]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise CharacterizeFailed(
            f"klt characterize exited {proc.returncode}: {(proc.stdout + proc.stderr).strip()[:2000]}"
        )
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise CharacterizeFailed(f"klt characterize emitted unparsable JSON: {exc}") from exc


def extract_arcs(response: dict, cell: CellSpec) -> list[dict]:
    """Per-arc raw values from the response; fails loudly if the cell/arcs are absent."""
    entries = [e for e in response.get("cells") or [] if e["cell"]["name"] == cell.name]
    if not entries:
        raise CharacterizeFailed(f"cell {cell.name!r} missing from klt response")
    arcs = []
    for arc in entries[0].get("arcs") or []:
        arcs.append({
            "related_pin": arc["related_pin"],
            "output_pin": arc["output_pin"],
            "timing_sense": arc["timing_sense"],
            "side_inputs": arc.get("side_inputs", {}),
            **{t: arc[t]["values"] for t in TABLES if t in arc},
        })
    if not arcs:
        raise CharacterizeFailed(f"cell {cell.name!r} has no timing arcs in klt response")
    missing = [t for a in arcs for t in TABLES[:4] if t not in a]
    if missing:
        raise CharacterizeFailed(f"klt response lacks required tables: {sorted(set(missing))}")
    return arcs


def simulator_of(response: dict, cell: CellSpec) -> dict:
    """Simulator identity for ``cell`` from the response's per-cell ``simulation`` block.

    The library/batch response deliberately nulls the top-level ``simulation``
    key, so the per-cell entry (the same lookup ``extract_arcs`` uses) is the
    only reliable source.
    """
    sim = next((e.get("simulation") for e in response.get("cells") or []
                if e["cell"]["name"] == cell.name), None) or {}
    return {"engine": sim.get("engine"), "version": sim.get("engine_version")}


def simulator_str(data: dict) -> str:
    """``engine-version`` as klt reports it (e.g. ``ngspice-47``); ``unknown`` if absent.

    Reads the first ``cells[]`` entry's ``simulator`` block: one run uses one
    engine, so the first cell's per-cell report stands for the whole run.
    """
    first = (data.get("cells") or [{}])[0]
    sim = first.get("simulator") or {}
    if not sim.get("engine") or not sim.get("version"):
        return "unknown"
    return f"{sim['engine']}-{sim['version']}"


def build_run_data(response: dict, backend: str) -> dict:
    """The run-level blocks of a record payload, shared by every cell of the run."""
    prov = response.get("provenance") or {}
    return {
        "corner": response["corner"],
        "backend": backend,
        "klt": {"version": klt_version(), "provenance_version": prov.get("klt_version"),
                "provenance": prov},
        "axes": {
            "input_transition_ns": response["grid"]["input_transition_ns"],
            "output_load_pf": response["grid"]["output_load_pf"],
        },
        "units": response.get("units", {}),
    }


def build_cell_data(response: dict, cell: CellSpec) -> dict:
    """One ``cells[]`` entry of a record payload: this cell's own measurements."""
    return {
        "cell": cell.name,
        "simulator": simulator_of(response, cell),
        "arcs": extract_arcs(response, cell),
        "leakage": next((e.get("leakage") for e in response.get("cells") or []
                         if e["cell"]["name"] == cell.name), None),
    }


def _when(side_inputs: dict) -> str:
    return " & ".join(f"{k}={v}" for k, v in sorted(side_inputs.items()))


def evidence_for(data: dict, cell: dict) -> list[CharacterizationExtensions]:
    """One validated extension per arc and per (slew, load) grid point of ``cell``.

    ``data`` is the record payload supplying the run-level blocks (``corner``,
    ``axes``, ``netlist_provenance``); ``cell`` is one entry of its ``cells``
    list. The scalar fields summarise the rise/fall tables: delay and
    transition are the worse (larger) of the two edges, energy is the Liberty
    internal energy of one full cycle (rise_power + fall_power). The full
    tables stay in the record's Data block.
    """
    corner = data["corner"]["name"]
    slews = data["axes"]["input_transition_ns"]
    loads = data["axes"]["output_load_pf"]
    exts = []
    for arc in cell["arcs"]:
        missing = [t for t in ("rise_power", "fall_power") if t not in arc]
        if missing:
            raise CharacterizeFailed(
                f"arc {arc['related_pin']}->{arc['output_pin']} lacks energy tables: {missing}"
            )
        for i, slew in enumerate(slews):
            for j, load in enumerate(loads):
                ext = CharacterizationExtensions(
                    data_provenance="simulated",
                    cell=cell["cell"],
                    arc_related_pin=arc["related_pin"],
                    arc_when=_when(arc["side_inputs"]),
                    arc_sense=arc["timing_sense"],
                    input_slew_ns=slew,
                    output_load_pf=load,
                    delay_ns=max(arc["cell_rise"][i][j], arc["cell_fall"][i][j]),
                    transition_ns=max(arc["rise_transition"][i][j], arc["fall_transition"][i][j]),
                    energy_pj=arc["rise_power"][i][j] + arc["fall_power"][i][j],
                    corner=corner,
                    netlist_provenance=data["netlist_provenance"],
                )
                ext.validate()
                exts.append(ext)
    return exts


def render(record_id: str, git: dict, data: dict, exts: list[CharacterizationExtensions]) -> str:
    """``data`` is the one-shape record payload: run-level blocks plus a ``cells`` list."""
    lines = [f"# {record_id}", "", "**Kind**: characterization (raw klt characterize measurements)",
             f"**Repo commit**: {commit_stamp(git)}", ""]
    pdk = data.get("pdk")
    if pdk:
        lines.insert(3, f"**PDK**: {pdk['name']} @ {pdk['revision']}")
    if data.get("supersedes"):
        lines.insert(-1, f"**Supersedes**: {data['supersedes']}")
    klt_ver = str(data['klt']['version']).removeprefix("klt ")
    lines += [(f"**Notes**: klt {klt_ver}, backend {data['backend']}, "
               f"simulator {simulator_str(data)}; "
               "delay/transition = worse of rise/fall, energy = rise + fall internal energy."), ""]
    if "synthesis" in data:
        synth = data["synthesis"]
        counts = synth["instance_counts_by_type"]
        lines += [
            "## Restricted add8 baseline", "",
            f"Mapping was restricted to the {len(data['cells'])} cells in `{synth['liberty']}`.",
            "These are the 12 cell types in the previous add8 maps plus sg13g2_inv_1",
            "for ABC inversion and sg13g2_buf_4 for the built-in driving constraint.",
            "Successful mapping does not establish that the subset is sufficient for a benchmark.",
            "Use the same drive, load and delay target on both legs.", "",
            f"The shared request now allows {data['settle_ns']:g} ns for settling.",
            "The default 2 ns window failed klt's settle check on sg13g2_a221oi_1",
            "at 0.4 ns and 0.1 pF. Regenerate both legs with the shared window",
            "for the benchmark. The original four-cell view retains the historical window.", "",
            f"Yosys proved the {synth['instance_count']}-instance netlist equivalent to add8.",
            "The synthesis report in Data includes the Liberty digest and ABC constraints.", "",
            "| Mapped cell | Instances |", "| --- | ---: |",
            *(f"| {name} | {n} |" for name, n in sorted(counts.items())), "",
            *data["comparison"], "",
        ]
        data = {key: value for key, value in data.items() if key != "comparison"}
    for ext in exts:
        lines += [f"### {ext.cell} {ext.arc_related_pin} slew {ext.input_slew_ns} ns, load {ext.output_load_pf} pF",
                  *ext.render_lines(), ""]
    lines += ["", "## Data", "", "```json", json.dumps(data, indent=2, sort_keys=True), "```", ""]
    return "\n".join(lines)


def record(data: dict, records_dir: Path = RECORDS_DIR, repo_root: Path = REPO_ROOT,
           git: dict | None = None) -> Path:
    """Append one record. Never overwrites: exclusive-create, new id on collision.

    ``data`` is the one-shape payload -- run-level blocks plus a ``cells``
    list; a single-cell run records a list of one (one record per run).
    ``git`` is a pre-captured :func:`git_provenance` snapshot; callers that write
    other tracked artifacts around the record pass the snapshot taken before any
    write so the record's stamp describes the tree the measurement ran on.
    """
    records_dir.mkdir(parents=True, exist_ok=True)
    git = git or git_provenance(repo_root)
    exts = [e for cell in data["cells"] for e in evidence_for(data, cell)]
    while True:
        record_id = allocate_record_id(repo_root, records_dir, git=git)
        path = records_dir / f"{record_id}.md"
        try:
            with open(path, "x") as fh:
                fh.write(render(record_id, git, {**data, "record_id": record_id}, exts))
            return path
        except FileExistsError:  # raced: mint another
            continue


DEFAULT_CONFIG = REPO_ROOT / "layout" / "example_config.json"


def default_lib_path(corner: str = DEFAULT_CORNER, *, is_baseline: bool = False) -> Path:
    """The corner-named default Liberty view path: ``views/<library_view_name>``."""
    if is_baseline:
        return baseline.LIB
    return REPO_ROOT / "views" / f"{library_view_name(corner)}.lib"


DEFAULT_LIB = default_lib_path()


def generate_netlists(config: Path, out: Path) -> None:
    """Emit the config's SPICE with the repo generator."""
    proc = subprocess.run(
        ["python3", str(REPO_ROOT / "design" / "gen_netlists.py"), "--config", str(config),
         "--out", str(out)], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise CharacterizeFailed(f"gen_netlists failed: {(proc.stdout + proc.stderr).strip()[:2000]}")


def netlist_sha256(cells, pdk_dir) -> dict[str, str]:
    """sha256 of the netlist file each cell is simulated from, by cell name.

    A relative ``CellSpec.netlist`` is relative to the PDK directory, as the
    request builder resolves it.
    """
    return {c.name: hashlib.sha256((Path(pdk_dir) / c.netlist).read_bytes()).hexdigest()
            for c in cells}


def provenance_for(config: Path, corner: dict, data: dict, git: dict | None = None) -> dict:
    git = git or git_provenance(REPO_ROOT)
    rel = os.path.relpath(config, REPO_ROOT)
    prov = {
        "library": data.get("library") or library_view_name(corner["name"]),
        "klt_version": data["klt"]["version"],
        "simulator": simulator_str(data),
        "repo_commit": commit_stamp(git),
        "corner": corner,
        "config": rel,
        "config_sha256": hashlib.sha256(Path(config).read_bytes()).hexdigest(),
        "cells": [c["cell"] for c in data["cells"]],
        "evidence_record": data.get("record_id"),
    }
    if data.get("pdk"):
        prov["pdk"] = data["pdk"]
    return prov


def characterize_library(config: Path, corner: str, pdk_dir, lib_path: Path | None = None,
                         backend: str = "local", records_dir: Path = RECORDS_DIR,
                         supersedes: str | None = None, *, is_baseline: bool = False,
                         work_dir: Path | None = None) -> Path:
    """Characterize every cell of ``config`` into one committed ``.lib`` + sidecar + record.

    The view defaults to the corner-named path under ``views/``
    (:func:`default_lib_path`), and the request's ``library.name`` is the name
    derived from the same corner -- view name and contents never disagree.

    The PDK revision is captured from the ``pdk_dir`` checkout before klt
    runs (:func:`pdk_provenance`), so a checkout that is dirty, foreign or
    not a git checkout at all refuses the run before anything is written.

    Scratch files go to a temporary directory unless ``work_dir`` is given.
    A ``work_dir`` (outside the repository) is kept, so that a run that failed
    part way, for example on fleet capacity, can be repeated with the same
    directory without losing the cells already simulated.
    """
    pdk = pdk_provenance(pdk_dir)
    if backend == "batch":
        expected_worker_version(pdk)  # refuse before any paid fleet submission
    lib_path = lib_path or default_lib_path(corner, is_baseline=is_baseline)
    name = baseline.NAME if is_baseline else library_view_name(corner)
    git = git_provenance(REPO_ROOT)
    with (contextlib.nullcontext(work_dir) if work_dir
          else tempfile.TemporaryDirectory(prefix="sg13g2-lib-")) as tmp:
        tmp = Path(tmp)
        tmp.mkdir(parents=True, exist_ok=True)
        if is_baseline:
            if corner != DEFAULT_CORNER or lib_path.resolve() == DEFAULT_LIB:
                raise CharacterizeFailed("baseline requires TT and a separate output view")
            if pdk != json.loads(Path(str(DEFAULT_LIB) + ".provenance").read_text())["pdk"]:
                raise CharacterizeFailed("baseline must use the committed TT view's PDK revision")
            vendor = (Path(pdk_dir) / baseline.VENDOR).read_text()
            cells = baseline.config_cells(config, vendor)
            netlist = baseline.SPICE
        else:
            generate_netlists(config, tmp / "netlists")
            cells = cells_from_config(config, tmp / "netlists")
            netlist = f"design/gen_netlists.py --config {os.path.relpath(config, REPO_ROOT)}"
        request = build_library_request(cells, corner, pdk_dir,
                                        library_name=name, backend=backend)
        simulated = netlist_sha256(cells, pdk_dir)  # of the bytes about to be simulated
        staged_lib = tmp / "staged.lib"  # klt writes here; published only after verification
        staged_lib.unlink(missing_ok=True)  # never publish an earlier attempt's view
        response = run_klt(request, backend=backend, workdir=tmp / "work", lib_path=staged_lib,
                           **({"resume": True} if work_dir else {}))
        if backend == "batch":
            verify_worker_pdk(response, pdk, tmp / "work")
        data = {**build_run_data(response, backend), "pdk": pdk,
                "netlist_provenance": netlist,
                "netlist_sha256": simulated,
                "settle_ns": request["options"]["settle_ns"],
                "cells": [build_cell_data(response, c) for c in cells]}
        if is_baseline:
            baseline.validate(cells, staged_lib.read_text())
            data["library"] = name
            data["comparison"] = baseline.comparison(vendor, data)
            data["synthesis"] = baseline.synthesize(staged_lib, cells, tmp)
        if staged_lib.exists():
            lib_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(staged_lib, lib_path)
    if supersedes:
        data["supersedes"] = supersedes
    path = record(data, records_dir=records_dir, git=git)
    data["record_id"] = path.stem
    prov = provenance_for(config, response["corner"], data, git=git)
    Path(str(lib_path) + ".provenance").write_text(json.dumps(prov, indent=2, sort_keys=True) + "\n")
    return path


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="python3 -m sim.characterize")
    ap.add_argument("--pdk-dir", default=os.environ.get("SG13G2_PDK_PATH") or
                    os.path.join(os.environ.get("PDK_ROOT", ""), "ihp-sg13g2"))
    ap.add_argument("--baseline", action="store_true",
                    help="characterize the restricted add8 PDK baseline at TT (default backend: batch)")
    ap.add_argument("--backend", choices=["local", "batch"])
    from ..harness.corners import CHAR_CORNER_PVT
    ap.add_argument("--corner", default=DEFAULT_CORNER, choices=list(CHAR_CORNER_PVT),
                    help="characterization corner (default: %(default)s)")
    ap.add_argument("--config", type=Path, help="override the selected library's cell config")
    ap.add_argument("--lib", type=Path, default=None,
                    help="Liberty output path (default: the corner-named view path "
                         "under views/)")
    ap.add_argument("--supersedes", default=None,
                    help="optional supersession reason recorded in the record header")
    ap.add_argument("--work-dir", type=Path, default=None,
                    help="keep scratch files here and resume an earlier attempt "
                         "(default: a temporary directory)")
    args = ap.parse_args(argv)
    config = args.config or (baseline.CONFIG if args.baseline else DEFAULT_CONFIG)
    backend = args.backend or ("batch" if args.baseline else "local")
    lib = args.lib or default_lib_path(args.corner, is_baseline=args.baseline)
    kwargs = {"lib_path": lib.resolve(), "backend": backend, "is_baseline": args.baseline}
    if args.supersedes:
        kwargs["supersedes"] = args.supersedes
    if args.work_dir:
        kwargs["work_dir"] = args.work_dir.resolve()
    print(characterize_library(config.resolve(), args.corner, Path(args.pdk_dir).resolve(), **kwargs))
    return 0
