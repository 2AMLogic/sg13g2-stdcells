"""One git-provenance snapshot stamps both the record and its sidecar.

Regression for the false-provenance bug fixed in issue #82: ``characterize_library``
used to snapshot ``git_provenance`` *after* writing the ``.lib`` and the record,
so the sidecar's ``repo_commit`` carried a ``(dirty)`` suffix from the run's own
outputs while the record stamped clean -- two stamps naming different tree states
for one run. The fix captures provenance once, before anything is written, and
threads it through ``record()`` and ``provenance_for()``. These tests pin both
halves of that fix: ``test_characterize_library_snapshots_once_before_writing``
enters ``characterize_library`` and pins the capture-before-write ordering itself
(one snapshot, taken before the record and sidecar writes), and the remaining
tests pin that both stamps agree on an injected snapshot -- all PDK-free.

Issue #178 adds the PDK pin and gives it the same discipline: one
``pdk_provenance()`` snapshot, captured before klt runs or anything is written,
threaded into both the record header and the sidecar. The ``pdk_provenance``
tests below build real throwaway git checkouts, because what they pin is git
behaviour (subdirectory resolution, dirtiness, the foreign-repository refusal)
a mock would merely restate.

Run from the repo root:  python -m pytest sim/tests
"""

import hashlib
import subprocess
from pathlib import Path
import json
import tempfile

import pytest

from sim.characterize import runner
from sim.harness.report import commit_stamp

GIT = {"commit": "a" * 40, "short": "aaaaaaa", "branch": "main", "dirty": False}
GIT_DIRTY = {**GIT, "dirty": True}
PDK = {"name": "IHP-Open-PDK", "revision": "5" * 40}


def record_data():
    """Minimal single-arc payload in the one record shape: run-level blocks plus ``cells``."""
    return {
        "netlist_provenance": "netlist supplied to klt characterize: /tmp/sg13g2_inv_1.spice",
        "corner": {"name": "tt"},
        "backend": "local",
        "klt": {"version": "klt 0.9.2.dev1029", "provenance_version": "0.9.2",
                "provenance": {}},
        "pdk": PDK,
        "axes": {"input_transition_ns": [0.01], "output_load_pf": [0.01]},
        "units": {},
        "cells": [{
            "cell": "sg13g2_inv_1",
            "arcs": [{"related_pin": "A", "output_pin": "Y", "timing_sense": "positive_unate",
                      "side_inputs": {},
                      "cell_rise": [[0.05]], "cell_fall": [[0.06]],
                      "rise_transition": [[0.02]], "fall_transition": [[0.03]],
                      "rise_power": [[0.001]], "fall_power": [[0.002]]}],
            "leakage": 1e-3,
        }],
    }


def write_record(tmp_path, git):
    return runner.record(record_data(), records_dir=tmp_path / "records",
                         repo_root=tmp_path, git=git)


def header_line(path, field):
    return next(line for line in path.read_text().splitlines()
                if line.startswith(f"**{field}**"))


def sidecar(tmp_path, path, git):
    config = tmp_path / "layout" / "example_config.json"
    config.parent.mkdir()
    config.write_text("{}\n")
    library_data = {**record_data(), "record_id": path.stem}
    return runner.provenance_for(config, {"name": "tt"}, library_data, git=git)


def test_record_and_sidecar_stamp_one_tree_state(tmp_path):
    path = write_record(tmp_path, GIT)
    prov = sidecar(tmp_path, path, GIT)
    assert header_line(path, "Repo commit") == f"**Repo commit**: {GIT['commit']}"
    assert prov["repo_commit"] == GIT["commit"]  # no spurious "(dirty)" suffix
    assert header_line(path, "Repo commit") == f"**Repo commit**: {prov['repo_commit']}"


def test_record_and_sidecar_stamp_one_pdk(tmp_path):
    # Issue #178: one pdk_provenance() snapshot threads through both writers,
    # exactly as the git snapshot does -- the record header carries the same
    # name and full SHA the sidecar's pdk object pins.
    path = write_record(tmp_path, GIT)
    prov = sidecar(tmp_path, path, GIT)
    assert header_line(path, "PDK") == f"**PDK**: {PDK['name']} @ {PDK['revision']}"
    assert prov["pdk"] == PDK
    assert header_line(path, "PDK") == (
        f"**PDK**: {prov['pdk']['name']} @ {prov['pdk']['revision']}")


def test_dirty_snapshot_marks_both_stamps(tmp_path):
    path = write_record(tmp_path, GIT_DIRTY)
    prov = sidecar(tmp_path, path, GIT_DIRTY)
    assert header_line(path, "Repo commit") == f"**Repo commit**: {commit_stamp(GIT_DIRTY)}"
    assert prov["repo_commit"] == commit_stamp(GIT_DIRTY)


def test_notes_line_names_klt_once(tmp_path):
    path = write_record(tmp_path, GIT)
    notes = header_line(path, "Notes")
    assert "klt 0.9.2.dev1029," in notes
    assert "klt klt" not in notes


def repo_status() -> str:
    return subprocess.run(["git", "status", "--porcelain"], cwd=runner.REPO_ROOT,
                          capture_output=True, text=True, check=False).stdout


def library_response():
    """One-cell library-shaped ``klt characterize`` response (1x1 grid, one arc)."""
    return {
        "corner": {"name": "tt"},
        "grid": {"input_transition_ns": [0.01], "output_load_pf": [0.01]},
        "units": {},
        "provenance": {"klt_version": "0.9.2"},
        "cells": [{"cell": {"name": "sg13g2_inv_1"},
                   "arcs": [{"related_pin": "A", "output_pin": "Y",
                             "timing_sense": "positive_unate", "side_inputs": {},
                             "cell_rise": {"values": [[0.05]]},
                             "cell_fall": {"values": [[0.06]]},
                             "rise_transition": {"values": [[0.02]]},
                             "fall_transition": {"values": [[0.03]]},
                             "rise_power": {"values": [[0.001]]},
                             "fall_power": {"values": [[0.002]]}}],
                   "simulation": {"engine": "ngspice", "engine_version": "47"},
                   "leakage": 1e-3}],
    }


def fake_netlists(config, out):
    """Stand-in for the generator: one placeholder netlist per configured cell."""
    out.mkdir(parents=True)
    for cell in json.loads(Path(config).read_text())["cells"]:
        (out / f"{cell['name']}.spice").write_text(f"* {cell['name']}\n")


def write_config(tmp_path):
    config = tmp_path / "layout" / "example_config.json"
    config.parent.mkdir(exist_ok=True)
    config.write_text(json.dumps(
        {"process": {}, "cells": [{"name": "sg13g2_inv_1", "inputs": ["A"],
                                   "outputs": {"Y": "!A"}}]}) + "\n")
    return config


def test_characterize_library_snapshots_once_before_writing(tmp_path, monkeypatch):
    """``characterize_library`` captures git provenance once, before any write.

    The first consultation sees a clean ``a``-commit tree; every later one sees a
    dirty ``b``-commit tree. A regression to the pre-#82 shape -- snapshotting
    after the writes via ``record()``/``provenance_for()``'s fallbacks -- flips
    both stamps to the dirty ``b`` commit and the consultation count past one.

    The PDK snapshot (#178) is pinned the same way: captured before anything
    else, once, and threaded into both the record header and the sidecar.
    """
    calls = []
    pdk_calls = []

    def snapshot(root):
        calls.append(root)
        if len(calls) == 1:
            return GIT
        return {**GIT, "commit": "b" * 40, "short": "bbbbbbb", "dirty": True}

    def pdk_snapshot(pdk_dir):
        pdk_calls.append(pdk_dir)
        return PDK

    config = write_config(tmp_path)

    monkeypatch.setattr(runner, "git_provenance", snapshot)
    monkeypatch.setattr(runner, "pdk_provenance", pdk_snapshot)
    monkeypatch.setattr(runner, "generate_netlists", fake_netlists)
    monkeypatch.setattr(runner, "run_klt", lambda request, *, workdir,
                        backend="local", lib_path=None: library_response())
    status_before = repo_status()

    path = runner.characterize_library(config, "tt", tmp_path / "pdk",
                                       lib_path=tmp_path / "out.lib",
                                       records_dir=tmp_path / "records")

    assert header_line(path, "Repo commit") == f"**Repo commit**: {GIT['commit']}"
    prov = json.loads((tmp_path / "out.lib.provenance").read_text())
    assert prov["repo_commit"] == GIT["commit"]  # no spurious "(dirty)" suffix
    assert header_line(path, "Repo commit") == f"**Repo commit**: {prov['repo_commit']}"
    assert calls == [runner.REPO_ROOT]  # consulted exactly once, before the writes
    assert header_line(path, "PDK") == f"**PDK**: {PDK['name']} @ {PDK['revision']}"
    assert prov["pdk"] == PDK  # one snapshot, both writers
    assert pdk_calls == [tmp_path / "pdk"]  # captured before anything ran
    assert repo_status() == status_before  # nothing written inside the repository
    record_data = json.loads(path.read_text().split("```json\n", 1)[1].split("```", 1)[0])
    assert record_data["netlist_sha256"] == {
        "sg13g2_inv_1": hashlib.sha256(b"* sg13g2_inv_1\n").hexdigest()}
    assert record_data["settle_ns"] == 3.0


# --- PDK revision capture (issue #178) ---------------------------------------


PDK_ORIGIN = "https://github.com/IHP-GmbH/IHP-Open-PDK.git"


def make_pdk_checkout(root: Path, origin: str = PDK_ORIGIN,
                      commit: bool = True) -> tuple[Path, str]:
    """A throwaway IHP-Open-PDK-shaped git checkout; returns ``(variant, HEAD SHA)``.

    The variant lives in an ``ihp-sg13g2`` subdirectory, the layout a real
    clone has, so the subdirectory-resolution path is the one exercised.
    """
    repo = root / "IHP-Open-PDK"
    variant = repo / "ihp-sg13g2"
    models = variant / "libs.tech" / "ngspice" / "models"
    models.mkdir(parents=True)
    (models / "cornerMOSlv.lib").write_text("* corner models\n")

    def git(*args: str) -> str:
        proc = subprocess.run(
            ["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *args],
            cwd=repo, capture_output=True, text=True, check=True)
        return proc.stdout.strip()

    git("init", "-q", "-b", "main")
    git("remote", "add", "origin", origin)
    if commit:
        git("add", "-A")
        git("commit", "-q", "-m", "pdk fixture")
        return variant, git("rev-parse", "HEAD")
    return variant, ""


def test_pdk_provenance_reads_variant_subdirectory_commit(tmp_path):
    variant, sha = make_pdk_checkout(tmp_path)
    assert runner.pdk_provenance(variant) == {"name": "IHP-Open-PDK", "revision": sha}
    assert runner.pdk_provenance(variant / "libs.tech")["revision"] == sha  # any depth


def test_pdk_provenance_rejects_dirty_checkout(tmp_path):
    variant, _ = make_pdk_checkout(tmp_path)
    (variant / "libs.tech" / "ngspice" / "models" / "cornerMOSlv.lib").write_text(
        "* tampered\n")
    with pytest.raises(runner.CharacterizeFailed, match="dirty"):
        runner.pdk_provenance(variant)
    (variant / "libs.tech" / "ngspice" / "models" / "stray.lib").write_text("extra\n")
    with pytest.raises(runner.CharacterizeFailed, match="dirty"):
        runner.pdk_provenance(variant)


def test_pdk_provenance_rejects_missing_revision(tmp_path):
    variant, _ = make_pdk_checkout(tmp_path, commit=False)
    with pytest.raises(runner.CharacterizeFailed, match="cannot determine"):
        runner.pdk_provenance(variant)


def test_pdk_provenance_rejects_directory_outside_any_git_tree(tmp_path):
    plain = tmp_path / "just-a-directory" / "ihp-sg13g2"
    plain.mkdir(parents=True)
    with pytest.raises(runner.CharacterizeFailed, match="cannot determine"):
        runner.pdk_provenance(plain)


def test_pdk_provenance_rejects_foreign_git_tree(tmp_path):
    # A PDK copied inside an unrelated repository (this repo's shape) must
    # never acquire the enclosing project's SHA: clean and committed does not
    # help when the repository is not IHP-Open-PDK's own.
    variant, sha = make_pdk_checkout(tmp_path, "https://github.com/2AMLogic/sg13g2-stdcells.git")
    with pytest.raises(runner.CharacterizeFailed, match="not an IHP-Open-PDK"):
        runner.pdk_provenance(variant)
    assert sha  # the refusal is about identity, not a missing commit


def test_characterize_library_refuses_unpinnable_pdk_before_any_write(tmp_path, monkeypatch):
    """A PDK the runner cannot pin refuses the run before klt or any write.

    ``run_klt`` and ``generate_netlists`` set flags when called; both must
    stay clear, and no view, sidecar or record may exist afterwards.
    """
    ran = []

    def refuse(pdk_dir):
        ran.append("pdk_provenance")
        raise runner.CharacterizeFailed("cannot determine the PDK revision")

    monkeypatch.setattr(runner, "pdk_provenance", refuse)
    monkeypatch.setattr(runner, "generate_netlists",
                        lambda config, out: ran.append("gen_netlists"))
    monkeypatch.setattr(runner, "run_klt",
                        lambda request, *, workdir, backend="local",
                        lib_path=None: ran.append("klt") or {})

    config = write_config(tmp_path)
    lib = tmp_path / "out.lib"

    with pytest.raises(runner.CharacterizeFailed, match="cannot determine"):
        runner.characterize_library(config, "tt", tmp_path / "pdk", lib_path=lib,
                                    records_dir=tmp_path / "records")
    assert ran == ["pdk_provenance"]
    assert not lib.exists()
    assert not Path(str(lib) + ".provenance").exists()
    assert not (tmp_path / "records").exists()


# --- Scratch-dir hygiene of characterize_library (issue #149) ---------------

def fake_klt(returncode=0, stdout="", stderr=""):
    def run(cmd, **_kwargs):
        if "--version" in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout="klt 9.9.9-test", stderr="")
        return subprocess.CompletedProcess(cmd, returncode, stdout=stdout, stderr=stderr)
    return run


def scratch_names():
    """Every scratch dir of either prefix under the (hermetic) temp root."""
    root = Path(tempfile.gettempdir())
    return sorted(p.name for pat in ("klt-characterize-*", "sg13g2-char-*", "sg13g2-lib-*")
                  for p in root.glob(pat))


def hermetic_tempdir(tmp_path, monkeypatch):
    """Point tempfile at ``tmp_path`` so scratch-dir census is hermetic."""
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))


def scratch_run_setup(tmp_path, monkeypatch, run):
    config = write_config(tmp_path)
    hermetic_tempdir(tmp_path, monkeypatch)
    monkeypatch.setattr(runner, "pdk_provenance", lambda pdk_dir: PDK)
    monkeypatch.setattr(runner, "generate_netlists", fake_netlists)
    monkeypatch.setattr(runner.subprocess, "run", run)
    monkeypatch.setattr(runner, "git_provenance", lambda repo_root: GIT)
    return config


def test_characterize_library_leaves_no_scratch_dir(tmp_path, monkeypatch):
    """Regression (issue #149): ``run_klt``'s ``workdir=None`` fallback leaked
    one ``/tmp/klt-characterize-*`` dir per call; the caller now owns a
    TemporaryDirectory and passes ``workdir=``."""
    config = scratch_run_setup(tmp_path, monkeypatch,
                               fake_klt(stdout=json.dumps(library_response())))
    records_dir = tmp_path / "records"

    before = scratch_names()
    path = runner.characterize_library(config, "tt", "/nonexistent-pdk",
                                       lib_path=tmp_path / "out.lib",
                                       records_dir=records_dir)

    assert scratch_names() == before
    assert list(records_dir.glob("*.md")) == [path]  # not vacuously green


def test_characterize_library_failure_cleans_scratch_and_reports(tmp_path, monkeypatch):
    """The CharacterizeFailed path must also reap the scratch dir and keep
    carrying klt's output in the exception message."""
    config = scratch_run_setup(tmp_path, monkeypatch,
                               fake_klt(1, stderr="boom: missing cell arc"))

    before = scratch_names()
    with pytest.raises(runner.CharacterizeFailed) as excinfo:
        runner.characterize_library(config, "tt", "/nonexistent-pdk",
                                    lib_path=tmp_path / "out.lib",
                                    records_dir=tmp_path / "records")

    assert "boom: missing cell arc" in str(excinfo.value)
    assert scratch_names() == before


# --- batch worker PDK binding (PR #411 review) ---------------------------------


def _batch_run(tmp_path, monkeypatch, worker_version, revision, remote=None, calls=None):
    config = write_config(tmp_path)
    lib = tmp_path / "out.lib"
    lib.write_text("PREVIOUS\n")

    def fake_run(request, *, workdir, backend="local", lib_path=None):
        workdir.mkdir(parents=True, exist_ok=True)
        rpt = workdir / "report.json"
        if calls is not None:
            calls.append(request)
        env = {"pdk": {"install": {"version": worker_version}}}
        rpt.write_text(json.dumps({"environment": {"remote": remote or {
            "worker_environment": env}}}))
        lib_path.write_text("NEW\n")
        resp = library_response()
        resp["cells"][0]["simulation"]["report"] = str(rpt)
        return resp

    monkeypatch.setattr(runner, "git_provenance", lambda root: GIT)
    monkeypatch.setattr(runner, "pdk_provenance",
                        lambda d: {"name": runner.PDK_NAME, "revision": revision})
    monkeypatch.setattr(runner, "generate_netlists", fake_netlists)
    monkeypatch.setattr(runner, "run_klt", fake_run)
    return config, lib


def test_batch_worker_pdk_mismatch_refuses_and_keeps_published_view(tmp_path, monkeypatch):
    import pytest
    rev = next(iter(runner.WORKER_PDK_VERSIONS))
    config, lib = _batch_run(tmp_path, monkeypatch, "0.2.0", rev)
    with pytest.raises(runner.CharacterizeFailed, match="does not match"):
        runner.characterize_library(config, "tt", tmp_path / "pdk", lib_path=lib,
                                    backend="batch", records_dir=tmp_path / "records")
    assert lib.read_text() == "PREVIOUS\n"
    assert not (tmp_path / "out.lib.provenance").exists()
    assert not (tmp_path / "records").exists()


def test_batch_unmapped_local_revision_refuses(tmp_path, monkeypatch):
    import pytest
    calls = []
    config, lib = _batch_run(tmp_path, monkeypatch, "0.3.0", "d" * 40, calls=calls)
    with pytest.raises(runner.CharacterizeFailed, match="no known worker install"):
        runner.characterize_library(config, "tt", tmp_path / "pdk", lib_path=lib,
                                    backend="batch", records_dir=tmp_path / "records")
    assert calls == []  # refused before any batch submission
    assert lib.read_text() == "PREVIOUS\n"


def test_batch_fleet_member_without_evidence_refuses_and_keeps_published_view(
        tmp_path, monkeypatch):
    import pytest
    rev = next(iter(runner.WORKER_PDK_VERSIONS))
    good = {"pdk": {"install": {"version": "0.3.0"}}}
    remote = {"fleet": [{"job_id": "a", "worker_environment": good}, {"job_id": "b"}]}
    config, lib = _batch_run(tmp_path, monkeypatch, "0.3.0", rev, remote=remote)
    with pytest.raises(runner.CharacterizeFailed, match="does not match"):
        runner.characterize_library(config, "tt", tmp_path / "pdk", lib_path=lib,
                                    backend="batch", records_dir=tmp_path / "records")
    assert lib.read_text() == "PREVIOUS\n"
    assert not (tmp_path / "out.lib.provenance").exists()
    assert not (tmp_path / "records").exists()


def test_batch_matching_worker_pdk_publishes(tmp_path, monkeypatch):
    rev = next(iter(runner.WORKER_PDK_VERSIONS))
    config, lib = _batch_run(tmp_path, monkeypatch, "0.3.0", rev)
    runner.characterize_library(config, "tt", tmp_path / "pdk", lib_path=lib,
                                backend="batch", records_dir=tmp_path / "records")
    assert lib.read_text() == "NEW\n"


def test_work_dir_is_kept_and_resumes_without_reusing_a_staged_view(tmp_path, monkeypatch):
    """A failed attempt's ``--work-dir`` survives so its cells can be resumed
    (issue #544); a view staged by an earlier attempt is never published."""
    config = write_config(tmp_path)
    work = tmp_path / "work-dir"
    work.mkdir()
    (work / "staged.lib").write_text("STALE\n")
    seen = {}

    def fake_run(request, *, workdir, backend="local", lib_path=None, resume=False):
        seen.update(workdir=workdir, resume=resume, staged=lib_path.exists())
        return library_response()

    monkeypatch.setattr(runner, "git_provenance", lambda root: GIT)
    monkeypatch.setattr(runner, "pdk_provenance", lambda pdk_dir: PDK)
    monkeypatch.setattr(runner, "generate_netlists", fake_netlists)
    monkeypatch.setattr(runner, "run_klt", fake_run)

    runner.characterize_library(config, "tt", tmp_path / "pdk", lib_path=tmp_path / "out.lib",
                                records_dir=tmp_path / "records", work_dir=work)

    assert seen == {"workdir": work / "work", "resume": True, "staged": False}
    assert work.is_dir()
    assert not (tmp_path / "out.lib").exists()
