# Status

```
Area (measured, post-layout): not yet measured
Design stage: layout-DRC-LVS-clean
```

<!-- The two fields above are a fixed-location summary a chip-level integrator
     reads without parsing the prose below, so the keys, their spelling, and
     their order do not change — only their values, which are kept current with
     what this repo has produced and recorded evidence for.

     Area (measured, post-layout): the as-built area of a DRC-clean,
     LVS-matched layout, as a number with units (e.g. 1.059 mm²), taken from
     this repo's own committed measurement. Never a target, a plan, or an
     estimate — the ratified bound is the AREA row of the target-specification
     table in README.md. Until such a measurement is committed, the literal
     "not yet measured" — a DRC-clean, LVS-matched layout existing is not a
     measured area.

     Design stage: exactly one token, from this ladder, in order —
     spec | schematic-sim | layout-DRC-LVS-clean | extracted-verified | silicon
     — describing what this repo has produced and recorded evidence for, never
     what it is aiming at. One token; not a range, not a hedge, not prose. -->

**Four combinational cells are generated, DRC-clean and LVS-matched.** Nothing
has been taped out, and nothing has been measured in silicon. Every claim below
names the tracked file that records it; counts are as of `2546575`, 2026-11-14,
and are re-derived from those files rather than restated here where they move.

- **Two generators**, which are the unit of work here — not hand-drawn cells.
  `design/gen_netlists.py` emits transistor-level SPICE from a cell config and
  `layout/gen_layouts.py` emits GDS from the same config
  (`layout/example_config.json`); both re-derive and compare their committed
  outputs under `--check`.
- **Four cells** — `sg13g2_inv_1`, `sg13g2_inv_2`, `sg13g2_inv_4`,
  `sg13g2_nand2_1` — with GDS in `layout/gds/`.
- **DRC clean**, `klt drc`: every per-cell report in `layout/drc/` reads
  `status: "clean"`, `violation_count: 0` (the notch controls under
  `layout/drc/controls/` are negative evidence and read `violations` by
  construction).
- **LVS matched**, `klt lvs`: every report in `layout/lvs/` reads
  `status: "match"`, `error_count: 0`, `body_verification.status: "verified"`.
- **Pre-layout SPICE characterization**:
  `sim/characterize/records/20261121-045231-9214168.md` (the record the
  committed Liberty view cites; superseded originals
  `20261115-220740-13dc481.md`, `20261115-171205-3462cc8.md`,
  `20261115-105337-921b1a8.md`, `20261114-222806-f1cf294.md` and
  `20261107-222836-6ee1577.md` — the full chain is whatever
  `sim/characterize/records/` holds), raw per-arc delay, transition and
  energy tables from `klt characterize`, recorded as
  `Data provenance: simulated` (supersedes, append-only, the records above
  after #73's and #104's config edits and successive main-branch updates
  staled the view's provenance pin — see #82; this one is the first pinned
  to an IHP-Open-PDK commit, #178 — its measured tables are byte-identical
  to the previous view's).
- **One Liberty view**: `views/sg13g2_stdcells_tt_1p20v_25c.lib`, real
  `klt characterize` output covering all four cells at TT / 1.20 V / 25 C (spec
  row 9) — a single corner, combinational arcs only. It is not itself the
  characterization report cited for T1 item #8 — the record behind it is —
  and its `.provenance` sidecar pins the committed config's SHA-256, fresh as
  of that record.
- **Digital half**: the `add8` synthesis and place-and-route flow runs on the
  stock `sg13g2_stdcell` baseline, not yet on this library's cells —
  `flow/records/20261107-a1a4ec6/drc.json` (`clean`) and
  `flow/records/20261104-df96543/lvs.json` (`match`).
- **A graded signoff verdict**: `manifests/signoff-report.txt`, produced by
  `klt signoff` against klayout-tools' own `docs/design-evidence-tiers.md`. It
  reads `tier: none`; the current per-item T1 count is in that file rather than
  restated here, because open work moves it. The analog half of T1 #7
  (post-layout verification) is `[UNMET]`; its digital half and both halves of
  #8 (characterization report) are `[MET]`, each cited via a freshness-checked
  envelope — the digital #7 through an SDF-annotated `klt
  functional-verification` run on the routed `add8` netlist
  (`flow/records/20261203-d0b7a0a/RECORD.md`).

All four cells pass DRC and match their schematics in LVS, placing the library
at `Design stage: layout-DRC-LVS-clean`. The `extracted-verified` stage
requires passing post-layout checks on the cells. Their PEX reports have
failing rows, so the analog half of T1 #7 is `[UNMET] reason: check_failed`.

Caveats the reports record themselves, rather than suppress: the DRC and LVS
runs both carry `provenance.klayout_version_mismatch: true` and
`provenance.deck.released: false`, and the DRC coverage block on `sg13g2_inv_1`
reports `rules_skipped=34` and `layers_in_stream_without_rules=1 (8/25)` against
a `deck_scope` of 20. That is genuine tool output, and `klt signoff` grades the
DRC and LVS items `[MET]` on it — but it is not a signoff against a released
deck, and this block does not claim to be one.

Deliberately not being built yet, and what each waits on:

- **Sequential cells.** Flip-flops and latches need a setup/hold constraint
  search, which is strictly harder than a combinational arc sweep. The
  combinational set comes first; sequential cells wait on that machinery
  working.
- **Liberty at the FF and SS corners.** The committed `.lib` is TT only (spec
  row 9's target); the two-corner stretch goal waits on a multi-corner
  `klt characterize` run and the evidence record for it.
- **The synthesis benchmark on this library.** The area/timing/energy comparison
  in the target-specification table
  ([README.md](README.md#target-specification)) needs a `.lib` spanning enough
  of the cell set to synthesize against; four cells is not that set. It waits on
  the combinational cell count reaching target scope, and on the benchmark basis
  in the decision record.
- **Any claim about beating `sg13g2_stdcell`.** The reference numbers in this
  repo are ETH Zurich's, measured with commercial tools on their own library.
  Nothing here restates them as ours, and nothing will until this repo has
  produced its own measurement on its own cells.
