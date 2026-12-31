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

**Four combinational cells are generated, DRC-clean on the curated `klt drc`
`sg13g2` deck and LVS-matched.** On the IHP PDK's own `sg13g2_maximal.drc`
they are not clean: see the DRC bullet. Nothing has been taped out, and
nothing has been measured in silicon. Every claim below
names the tracked file that records it; counts are as of `7070e5d`
(`7070e5d7349c420cfd1635bb149ea506c553b4f1`), 2026-12-30, and are re-derived
from those files rather than restated here where they move.

- **Two generators**, which are the unit of work here — not hand-drawn cells.
  `design/gen_netlists.py` emits transistor-level SPICE from a cell config and
  `layout/gen_layouts.py` emits GDS from the same config
  (`layout/example_config.json`); both re-derive and compare their committed
  outputs under `--check`.
- **Four cells** — `sg13g2_inv_1`, `sg13g2_inv_2`, `sg13g2_inv_4`,
  `sg13g2_nand2_1` — with GDS in `layout/gds/`.
- **Placement views**: `views/sg13g2_stdcells.lef` and the matching `area`
  values in `views/sg13g2_stdcells_tt_1p20v_25c.lib` (4.2336, 5.6448, 8.4672
  and 5.6448 um^2 in LEF order; `views/README.md`). These are per-cell
  placement outlines, not a measured block area.
- **DRC clean on the curated `sg13g2` deck**, `klt drc`: every per-cell report
  in `layout/drc/` reads `status: "clean"`, `violation_count: 0` (the notch
  controls under `layout/drc/controls/` are negative evidence and read
  `violations` by construction). That deck does not model five rules of the
  PDK's own `sg13g2_maximal.drc`, and **all four shipped cells fail them on
  it**: `Cnt.f`, `M1.c1`, `pSD.i`, `pSD.j` and `M1.d` (violations: `inv_1` 15,
  `inv_2` 28, `inv_4` 50 in `layout/pilot/drc/shipped/`; `nand2_1` 37, the
  negative control of `layout/pilot/drc/sg13g2_nand2_1.maximal.json`). The
  `sg13cmos5l` cells under `layout/drc/folded-stack/` are not clean on
  `sg13cmos5l_maximal.drc` either, by a supplementary run that is not a record:
  no report or deck hash is committed for it (`layout/README.md`).
- **Those verdicts are standalone.** Two shipped-settings `sg13g2_nand2_1` cells
  side by side fail the curated deck (`psd.space.1`,
  `layout/pilot/abut/drc/shipped_row.json`).
- **One pilot cell clean standalone on both decks, not abutted**: `layout/pilot/` holds a generator-drawn
  `sg13g2_nand2_1` that reads `status: "clean"` under `klt drc --deck sg13g2`
  and, through `klt drc --engine klayout`, under `sg13g2_maximal.drc`
  (`sha256:9516612355c2...`, KLayout 0.30.12), and `status: "match"` under
  `klt lvs`. Placed against a copy of itself it fails both decks
  (`layout/pilot/abut/drc/`), and side by side its width puts the neighbour's pins off the
  0.42 um grid. It is 2320 nm wide, against 1680 nm shipped, and nothing else was
  redrawn. A second pilot, `layout/pilot/abuttable/` (#529: the same cell with
  its body ties off the rails, 2940 nm wide), reads `clean` on both decks alone
  and abutted against copies of itself, with the neighbour's pins on grid, and
  `match` under LVS. That is one cell beside itself, not a placeable library.
  `layout/tie/` (#539) draws six more cells with the column -- `inv_1`, `inv_2`,
  `inv_4`, `nor2_1`, `a21oi_1`, `o21ai_1` at the pilot's settings -- `clean` on
  both decks alone and in seven placements each (42 total), beside itself and beside the #529
  `nand2_1`, pins on grid, LVS `match`. That is seven cells, not the shipped
  library: `layout/gds/` is unchanged.
  `layout/tie-maze/` (#545) draws ten more: `nand2_2`, `nand3_1`, `nand4_1`,
  `nor2_2`, `nor3_1`, `a22oi_1`, `and2_1`, `or2_1`, `or2_2`, `buf_1`. All ten
  read `clean` on both decks alone and `match` under LVS. Nine are also clean
  against themselves and beside the seven earlier column cells; `nor3_1` fails
  beside some of them (`NW.d`, `NW.f`, `pSD.b`; `layout/tie-maze/RECORD.md`).
  `layout/tie-closure/` (#550) redraws `nor3_1` one pin pitch wider (5460 nm)
  with its deep n-well and PMOS implant stood back from the cell edges: `clean`
  on both decks, LVS `match`. With it, all 289 ordered pairs of the 17
  column cells are `clean` on both decks side by side (upright, and with either
  one mirrored) and stacked across a shared VSS and a shared VDD rail (left
  edges aligned; `layout/tie-closure/RECORD.md`).
  **Drawn cells against row 5 (target 40): 17 with the tie column, all 17
  closed** on DRC, LVS and pairwise abutment. Rows offset in x were not run,
  and pairwise closure does not extract or characterize them
  (`layout/tie-closure/RECORD.md`, "What is not established"). All 17 were
  extracted and characterized separately, at TT only and each cell alone, for the
  all-extracted add8 view (#546, #564, below). ERC was run
  later (2026-12-31, `41fd2e8`, #557; `layout/tie-erc/RECORD.md`): under
  `layout/erc-spec.json` unchanged, each of the 17 cells and an abutted row of
  them reads `violations`, one `erc.missing_tie` on VSS; with a spec that
  asserts an enclosing substrate, all 18 are `clean`. The `clean` result
  depends on the parent layout providing substrate at one end of the row, and
  no parent layout was checked. Antenna ratios were not graded.
  Spec 0005 (#494) is `RATIFIED (0005-R1); 0005-R2 proposed`: the
  two-deck standalone requirement is in force, and the four shipped cells do
  not yet meet it; the placed verdict (0005-R2) is not ratified.
- **LVS matched**, `klt lvs`: every report in `layout/lvs/` reads
  `status: "match"`, `error_count: 0`, `body_verification.status: "verified"`.
- **Pre-layout SPICE characterization**:
  `sim/characterize/records/20261214-054421-c0c15e3.md` (the record the
  committed Liberty view cites — re-characterized on the Spot batch fleet
  from the reconciled `67f6c15` netlists under the #275 operator ruling, klt
  `0.10.4.dev57+gc10ca4b5f898`, IHP-Open-PDK `5cccb161`; the controls
  `sg13g2_inv_1` and `sg13g2_nand2_1` are unchanged and `sg13g2_inv_2` /
  `sg13g2_inv_4` timing moves by a few percent; it supersedes, append-only,
  `20261121-045231-9214168.md` — the first pinned to an IHP-Open-PDK
  commit, #178 — and the originals `20261115-220740-13dc481.md`,
  `20261115-171205-3462cc8.md`, `20261115-105337-921b1a8.md`,
  `20261114-222806-f1cf294.md` and `20261107-222836-6ee1577.md`, the full
  chain being whatever `sim/characterize/records/` holds), raw per-arc
  delay, transition and energy tables from `klt characterize`, recorded as
  `Data provenance: simulated`.
- **The TT Liberty view**: `views/sg13g2_stdcells_tt_1p20v_25c.lib`, real
  `klt characterize` output covering all four cells at TT / 1.20 V / 25 C (spec
  row 9's target), combinational arcs only. It is not itself the
  characterization report cited for T1 item #8 — the record behind it is —
  and its `.provenance` sidecar pins the committed config's SHA-256, fresh as
  of that record.
- **FF and SS Liberty views (spec row 9's stretch, issue #544)**:
  `views/sg13g2_stdcells_ff_1p32v_m40c.lib` (FF / 1.32 V / -40 C, record
  `sim/characterize/records/20261229-225052-edfd20b.md`) and
  `views/sg13g2_stdcells_ss_1p08v_125c.lib` (SS / 1.08 V / 125 C, record
  `20261229-212611-edfd20b.md`), the same four cells from schematic SPICE
  (pre-layout), with a 3 ns settling window, klt `0.10.4.dev57+gc10ca4b5f898`,
  IHP-Open-PDK `5cccb161`.
  [`sim/characterize/corner_comparison.md`](sim/characterize/corner_comparison.md)
  compares 250 `cell_rise` / `cell_fall` points with the 3 ns TT view: SS is
  slower than TT and FF faster at every one (FF / TT 0.567 to 0.792, SS / TT
  1.275 to 1.667).
- **Digital half**, three separate results (`flow/README.md`):
  - *Stock-library routed `add8`* (`sg13g2_stdcell`, none of this library's
    cells): `flow/records/20261104-df96543/lvs.json` (`match`), with updated
    DRC (`clean`) and ERC (`clean`) in `flow/records/20261215-0e8b4d0/`.
  - *Own-library routed pin-access smoke*
    (`flow/records/20261228-c4e1012/RECORD.md`): the four shipped cells,
    placed and detail-routed with every signal pin accessible. Not `add8`, not
    a DRC or LVS signoff, not a benchmark.
  - *Paired post-synthesis `add8`* (spec rows 10-12, issue #286), below. This
    library has no routed `add8`.
- **The paired `add8` benchmark, four cells**:
  `flow/records/20261228-bbebfb5/benchmark.json`, this library's four TT cells
  against the restricted, `klt characterize` re-characterized `sg13g2_stdcell`
  view, one Yosys/ABC/OpenROAD flow post-synthesis. Own / baseline: area
  495.3312 / 411.8688 um2 (1.2026x, row 10 misses <= 1.00x), energy 219.647 /
  155.32 pJ over 1000 seeded vectors at 10 ns (1.4142x, row 11 misses
  <= 1.00x), worst input-to-output delay 1.041045 / 0.97075 ns (1.0724x, row 12
  meets <= 1.10x). Both Liberty views come from klt 0.10.4 at IHP-Open-PDK
  `5cccb161` with the shared 3 ns settling window.
- **The same benchmark with three more cells (issue #540)**:
  `flow/records/20261231-03f1c74/benchmark.json` adds `nor2_1`, `a21oi_1` and
  `o21ai_1` from `layout/folded/` to the own leg, same method and baseline.
  Own / baseline: area 628.9248 / 411.8688 um2 (1.527x, over the row 10 limit
  of 1.00x), energy 243.445 / 155.32 pJ (1.5674x, over the row 11 limit of
  1.00x), delay 0.804578 / 0.97075 ns (0.8288x, within the row 12 limit of
  1.10x). These are not spec verdicts: spec 0001 requires the same netlist level
  on both legs. Area and energy are worse than with four cells, delay is better. The three added cells are characterized from extracted
  netlists and the other four from schematic ones, their layouts use different
  gate pitches (0.58 and 0.42 um, folded widths off the 0.42 um grid), and
  nothing shows they place in one row (`views/README.md`, "Extended add8
  view").
  `20261229-db80fc9` and `20261229-f7a180f` are historical results from a
  floating-substrate view (issue #562).
- **The same benchmark from extracted netlists only (issues #546, #564)**:
  `flow/records/20261231-dea9f30/benchmark.json`, the own leg mapped with the
  17 tie-column cells (tables: `sim/characterize/records/20261231-064413-47b3888.md`),
  every table from a `klt extract --parasitics` netlist at one 580 nm gate pitch,
  same method and baseline. Own / baseline: area 850.9536 / 411.8688 um2 (2.0661x,
  over the row 10 limit of 1.00x), energy 234.104 / 155.32 pJ (1.5072x, over the
  row 11 limit of 1.00x), delay 0.906359 / 0.97075 ns (0.9337x, within the row 12
  limit of 1.10x). The earlier seven-cell run, `flow/records/20261231-b7c841a`
  (2.2614x, 1.5359x, 0.8737x), stays as history. These compare extracted RC cells with a schematic-netlist
  baseline, so they are not spec verdicts: spec 0001 requires the same netlist
  level on both legs, and no matched-level measurement exists yet.
  Post-synthesis: nothing shows these cells place in one row
  (`views/README.md`, "All-extracted add8 view").
- **Configured comparisons with energy (issue #535)**:
  `flow/records/20261228-cca350a/benchmark.json`, `mul4` and `boolmix`, area /
  delay / total energy over 1000 seeded vectors at 10 ns, post-synthesis. These
  are **installed PDK Liberty** comparisons against the shipped `sg13g2_stdcell`
  view, not the re-characterized baseline of spec rows 10-12, and so change no
  row verdict. Own / PDK general mapping set: `mul4` 1.0308x / 1.0738x / 1.0762x,
  `boolmix` 1.3481x / 0.9894x / 1.5122x. Own / PDK restricted to its `inv` and
  `nand2_1`: `mul4` 0.7778x / 0.9234x / 0.8930x, `boolmix` 0.7778x / 0.9317x /
  0.9032x. The repeated PDK control leg reads 1.00x throughout.
- **A graded signoff verdict**: `manifests/signoff-report.txt`, produced by
  `klt signoff` against klayout-tools' own `docs/design-evidence-tiers.md`. It
  reads `tier: none`; the current per-item T1 count is in that file rather than
  restated here, because open work moves it. The analog half of T1 #7
  (post-layout verification) is `[UNMET]`; its digital half and both halves of
  #8 (characterization report) are `[MET]`, each cited via a freshness-checked
  envelope — the digital #7 through an SDF-annotated `klt
  functional-verification` run on the routed `add8` netlist
  (`flow/records/20261203-d0b7a0a/RECORD.md`).

All four cells pass the curated deck's DRC and match their schematics in LVS,
placing the library at `Design stage: layout-DRC-LVS-clean`. The `extracted-verified` stage
requires passing post-layout checks on the cells. Their PEX reports have
failing rows, so the analog half of T1 #7 is `[UNMET] reason: check_failed`:
`sim/item7/records/20261214-054847-d1adf7e.md`, re-run against the
re-characterized view and the item 5 record `20261214-054632-512b1b4`, grades
`sg13g2_inv_1` 25 of 152, `sg13g2_inv_2` 41 of 152, `sg13g2_inv_4` 62 of 152
and `sg13g2_nand2_1` 29 of 304 rows outside the Liberty +/- 2 % window on the
extracted side, with **zero schematic-side limit failures on every cell** —
the pre-fold Liberty disagreement (44 and 45 rows on `inv_2` and `inv_4`) is
resolved. What remains is the post-layout parasitic delta at light to medium
loads: positive on the inverters (+2.08 .. +6.08 % on `inv_1`, +2.04 ..
+7.55 % on `inv_2`, +2.03 .. +13.66 % on `inv_4`, worst at 1 fF and, on
`inv_4`, persisting to 30 fF) and negative on `nand2_1` (-5.33 .. -2.00 % at
1-3 fF). The grade and the +/- 2 % tolerance are unchanged; no row is relaxed
or hidden, and the bench reproduces through `python3 -m sim.item7`
(`sim/item7/README.md`).

Caveats the reports record themselves, rather than suppress: the DRC and LVS
runs both carry `provenance.deck.released: false` and
`provenance.klayout_version_mismatch: false`, and the DRC coverage block of
the report the manifest cites first for T1 #3 analog,
`layout/drc/records/20261228-2304661/sg13g2_inv_1.json` (klt
`0.10.4.dev57+gc10ca4b5f898`), lists 38 rules in `rules_skipped` and
`layers_in_stream_without_rules` holding the one entry `8/25` (the config's
`metal1_label` layer) against a `deck_scope` of 25. The five reports directly
under `layout/drc/` and the `20261215-247f00a` set are earlier records, kept
unedited. Those values are read from the committed reports, not retyped; on
`7070e5d` every line this prints ends `38 25 ['8/25'] False False`:

```
python3 -c 'import glob,json
for p in sorted(glob.glob("layout/drc/records/*/sg13g2_*.json")):
    d = json.load(open(p)); c = d["coverage"]; print(p, len(c["rules_skipped"]), len(c["deck_scope"]), c["layers_in_stream_without_rules"], d["provenance"]["klayout_version_mismatch"], d["provenance"]["deck"]["released"])'
```

The four LVS reports the manifest cites, `layout/lvs/records/20261215-247f00a/`
(the set `layout/lvs/current-record` names; all `match`), read the same two
flags; the earlier `layout/lvs/records/20261210-414bbb4/` set and the in-place
`layout/lvs/*.json` they supersede are kept unedited. `klt signoff`
repeats the DRC counts on its `[MET] T1 #3 [analog]` line
(`manifests/signoff-report.txt`), and grades the DRC and LVS items `[MET]` on
that output — but it is not a signoff against a released deck, and this block
does not claim to be one.

Deliberately not being built yet, and what each waits on:

- **Sequential cells.** Flip-flops and latches need a setup/hold constraint
  search, which is strictly harder than a combinational arc sweep. The
  combinational set comes first; sequential cells wait on that machinery
  working.
- **A routed or post-layout benchmark on this library**, and a choice of which
  drawn cells ship toward row 5 (`ROADMAP.md`, "Now").
- **Benchmark rows 10 and 11.** All three measurements
  (`flow/records/20261228-bbebfb5`, four cells; `20261231-03f1c74`, seven with
  mixed netlist levels, not a spec verdict; `20261231-dea9f30`, 17 from
  extracted netlists only, not a spec verdict) are over the area and energy
  bounds and within the delay bound. The added cells are
  larger than the two the first netlist used, and the mapping script, which
  ran unchanged, chose a larger netlist although the old mapping stays
  available within the new set. No cell was tuned to move a ratio.
- **Any claim about beating `sg13g2_stdcell`.** The reference numbers in this
  repo are ETH Zurich's, measured with commercial tools on their own library.
  Nothing here restates them as ours. This repo's paired records
  (`flow/records/20261231-03f1c74`) measure its own cells' area, energy and
  delay post-synthesis only, against a re-characterized PDK baseline; a routed
  `add8` on this library's cells has not been run.
