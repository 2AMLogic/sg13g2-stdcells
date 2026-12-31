#!/usr/bin/env python3
"""Run (or `--check`) the `klt erc` reports of the tie-column ERC record.

    python3 layout/tie-erc/run.py            # write the reports
    python3 layout/tie-erc/run.py --check    # `klt erc --check` every report

Run from the repository root. Reports, under layout/tie-erc/:

  default/   the 17 cells and the row under layout/erc-spec.json
  asserted/  the same 18 streams under specs/<name>.json
  controls/  the two negative controls under inv_1's asserted spec

Exit 0: asserted cells and row clean, each control shows a missing tie the
intact cell does not. Exit 1: klt failed or `--check` drift. Exit 4: a verdict
is wrong. default/ verdicts are recorded as measured and not gated here.
"""
import argparse
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import make_inputs as mi  # noqa: E402
import run_erc  # noqa: E402

SUPPLIES = ["VDD", "VSS"]


def jobs():
    """(report, layout, spec, top) for every report of the record."""
    streams = {c: (mi.cell_gds(c), c) for c in mi.CELLS}
    streams[mi.ROW] = (HERE / f"{mi.ROW}.gds", mi.ROW)
    out = []
    for name, (gds, top) in streams.items():
        out.append((HERE / "default" / f"{name}.json", gds, mi.BASE_SPEC, top))
        out.append((HERE / "asserted" / f"{name}.json", gds, HERE / "specs" / f"{name}.json", top))
    for stem in mi.CONTROLS:
        out.append((HERE / "controls" / f"{stem}.json", HERE / "controls" / f"{stem}.gds",
                    HERE / "specs" / f"{mi.CONTROL_CELL}.json", None))
    return out


def new_missing_ties(control, intact):
    """The control's erc.missing_tie findings that the intact cell does not have."""
    def key(f):
        return json.dumps([f.get("net"), f.get("bbox")])

    have = {key(f) for f in run_erc.missing_ties(intact)}
    return [f for f in run_erc.missing_ties(control) if key(f) not in have]


def verdict_problems(reports):
    """`reports` is {path: document} for every job."""
    bad = []
    spec = json.loads(mi.BASE_SPEC.read_text())
    for name in [*mi.CELLS, mi.ROW]:
        doc = reports[HERE / "asserted" / f"{name}.json"]
        if not run_erc.cell_ok(doc, SUPPLIES, spec):
            bad.append(run_erc.summarize(name, doc))
    intact = reports[HERE / "asserted" / f"{mi.CONTROL_CELL}.json"]
    for stem, implant in mi.CONTROLS.items():
        net = {"nsd": "VDD", "psd": "VSS"}[implant]
        new = new_missing_ties(reports[HERE / "controls" / f"{stem}.json"], intact)
        if [f.get("net") for f in new] != [net]:
            bad.append(f"control {stem}: expected one new missing tie on {net}, got {new}")
    return bad


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    bad, reports = [], {}
    for rep, gds, spec, top in jobs():
        if args.check:
            what = rep.relative_to(HERE).as_posix()
            problems = run_erc.toolchain_pin.check_report_fresh(what, rep, "erc", run_erc.check_report)
            if not problems:
                reports[rep] = json.loads(rep.read_text())
                problems = [f"{what}: {b}"
                            for b in run_erc.binding_problems(reports[rep], gds, spec)]
            bad += problems
        else:
            rep.parent.mkdir(exist_ok=True)
            doc = run_erc.run_klt_erc(run_erc.build_command(gds, spec, top), rep)
            if doc is None:
                return 1
            reports[rep] = doc
            print(run_erc.summarize(rep.relative_to(HERE).as_posix(), doc))
    if args.check and bad:
        return run_erc.toolchain_pin.emit_check_errors(bad)
    wrong = verdict_problems(reports)
    run_erc.toolchain_pin.emit_check_errors(wrong)
    return 4 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
