# Roadmap

sg13g2-stdcells is an 8-track standard-cell library for the IHP SG13G2 open PDK,
built by generators and verified through klayout-tools (`klt`) and the open flow.

Status as of 2026-12-30, `main` @ `7070e5d`
(`7070e5d7349c420cfd1635bb149ea506c553b4f1`). Observations that name an earlier
date or revision are of that revision and those settings. The tie-column ERC
status is updated to 2026-12-31, `main` @ `41fd2e8`, and the routed `add8`
result (#565) is of the same date.

`WORK_PLAN.md` (generated from label state) and `WORK_LOG.md` (merged-PR log)
are separate files and are not replaced by this one.

## Where it stands

The ratified target is `spec/0001-target-specification.md` (rows 1-12). Against it:

- **Generators (rows 1-4).** `design/gen_netlists.py` (boolean function to
  static-CMOS netlist) and `layout/gen_layouts.py` (netlist plus process config
  to GDS) are on `main`, both with `--check` gated in CI (#5, #22, #35, #47).
  The generator existing is not the same claim as the geometry rows being met,
  so per row, for the cells it places: row 1 (3.36 um row height) is **met** —
  `layout/example_config.json` sets `row_height_nm: 3360` and
  `Geometry.test_cell_width_follows_pitch` in
  `layout/tests/test_gen_layouts.py` asserts the emitted cell height
  (`H == 3360`).
  Row 2's horizontal pitch (0.42 um) is **met** — widths are multiples of
  `gate_pitch_nm: 420` and neighbouring gate columns are 420 nm apart, at
  half-pitch offsets from the cell edge
  (`Geometry.test_cell_width_follows_pitch` asserts `W == 4 * 420`, and
  `MultiFinger.test_width_grows_with_finger_count` asserts widths of
  `3/4/6 * 420`, both in `layout/tests/test_gen_layouts.py`). The 0.42 um grid on
  both axes is verified for the shipped-cell smoke configuration: the pin-access
  smoke run on the four cells' LEF (`flow/records/20261228-c4e1012/RECORD.md`)
  reads back X and Y tracks on Metal1 through Metal5, and its routed DEF
  (`lef-smoke.def`) records a 420 nm step on both axes for each. Row 3 (Metal1 only) is **met by construction** — the
  only metal entries in the `layout.layers` map in
  `layout/example_config.json` are `metal1` and `metal1_label` (its other six
  are well, diffusion, poly, implant and contact layers), and no generator
  draws a second metal.
  Row 4 (every pin on a grid point) is **met** (#225, measured on the
  regenerated cells):
  `PinOnGrid.test_every_pin_label_is_on_the_routing_grid` in
  `layout/tests/test_gen_layouts.py` asserts every `metal1_label` of every config cell — gate pads, outputs and
  the VSS/VDD rail labels — is a multiple of the same 420 nm on both axes from
  the cell origin and lies on Metal1, and `PinOnGrid.test_row4_off_grid_record` pins that no label is off the
  grid on the four cells (17 of 17 on grid, up from 2 of 17 before #225). The
  generator moved the diffusion nodes onto the grid columns and the gates a
  half pitch between them, so a cell is `(columns + 2)` pitches wide (inv_1
  840 -> 1260 nm). Row 2's 420 nm gate-to-gate spacing is unchanged. DRC and
  LVS were re-recorded on the new streams (below).
- **Cells (row 5: target 40).** Four ship: `sg13g2_inv_1`, `_inv_2`,
  `_inv_4`, `sg13g2_nand2_1`, generated from `layout/example_config.json` with
  GDS in `layout/gds/`. Separately, 17 distinct cells are drawn with an in-cell
  tie column at the pilot-derived settings: `layout/pilot/abuttable/`,
  `layout/tie/` and `layout/tie-maze/`, with `nor3_1` replaced by
  `layout/tie-closure/`. Those drawings are not in the shipped library (see Now).
  Sequential cells (row 6) are out of target scope.
- **DRC (row 7).** Shipped cells: 0 violations on all four under the curated
  `sg13g2` deck (`layout/drc/*.json`; the reports the manifest cites are
  `layout/drc/records/20261228-2304661/`), whose coverage limits each report
  lists. They are not clean on the PDK's `sg13g2_maximal.drc`
  (`layout/pilot/drc/shipped/` for the three inverters; `nand2_1`, 37
  violations, is the negative control in `layout/pilot/RECORD.md`). Spec 0005
  (`spec/0005-maximal-drc-deck.md`) is `RATIFIED (0005-R1); 0005-R2 proposed`:
  cells must be clean standalone on both decks, which the shipped four do not
  yet meet; the placed verdict is not ratified. The 17 tie-column cells are
  clean standalone on both decks
  (`layout/tie-closure/RECORD.md` and the records it names).
- **LVS (row 8): met.** All four `layout/lvs/*.json` are `status: match` with
  `error_count: 0`, closed by the well and substrate taps (#79), re-run at
  67f6c15 after the netlist generator learned the layout's per-gate finger
  fold (the schematic states the drawn fingers now; `inv_1`/`nand2_1`
  netlists are byte-identical to before). The manifest's T1 #4 citation is
  the #415 re-run of those four, `layout/lvs/records/20261215-247f00a/` (the
  set `layout/lvs/current-record` names; klt `0.10.4.dev57+gc10ca4b5f898`,
  also `match`, `error_count: 0`), which supersedes the #393 set
  `layout/lvs/records/20261210-414bbb4/` and the in-place set without editing
  either. The rung above is reached: T1 #7
  cites four graded `klt pex` reports
  (`sim/item7/records/20261214-054847-d1adf7e.md`, re-run against the
  re-characterized view and the item 5 record `20261214-054632-512b1b4`;
  it supersedes `20261124-051500-67f6c15.md`) and stays
  `[UNMET] reason: check_failed` -- `inv_1` 25 / `inv_2` 41 / `inv_4` 62 of
  152 and `nand2_1` 29 of 304 rows leave the Liberty +/- 2 % window on the
  extracted side, bodies all biased, schematic-side limit failures 0 on
  every cell (down from 44 on `inv_2` and 45 on `inv_4`). The pre-layout
  disagreement is resolved: the view was re-characterized from the
  reconciled netlists (#275 ruling, option a), so what remains is measured,
  not a tool gap -- the post-layout parasitic delta at light to medium loads
  (C_Y 0.2-0.45 fF against 1-30 fF bench loads, as the superseded
  `20261124-051500-67f6c15` record measured it on the same GDS), positive on
  the inverters (+2.08 .. +6.08 % `inv_1`, +2.04 .. +7.55 % `inv_2`,
  +2.03 .. +13.66 % `inv_4`, worst at 1 fF and on `inv_4` out to 30 fF) and
  negative on `nand2_1` (-5.33 .. -2.00 % at 1-3 fF). The tolerances are not
  widened.
  The bench is reproducible through `python3 -m sim.item7`
  (`sim/item7/README.md`), attested under T1 #9.
- **Liberty (row 9).** `views/sg13g2_stdcells_tt_1p20v_25c.lib` holds the four
  cells at TT / 1.20 V / 25 C, emitted by `klt characterize` (#40), with a
  provenance sidecar and the record `sim/characterize/records/20261214-054421-c0c15e3.md`
  -- re-characterized on the batch fleet from the reconciled `67f6c15`
  netlists (#275 ruling) with klt `0.10.4.dev57+gc10ca4b5f898`; the controls
  are unchanged, `inv_2` / `inv_4` timing moves by mean -2.38 / -1.07 %
  (`cell_rise`) and +2.33 / +3.84 % (`cell_fall`). Each cell carries its
  placement `area` (#510, below). The stretch corners are delivered for the
  same four cells (#544):
  `views/sg13g2_stdcells_ff_1p32v_m40c.lib` and
  `views/sg13g2_stdcells_ss_1p08v_125c.lib`, from schematic (pre-layout) SPICE
  with a 3 ns settling window. `sim/characterize/corner_comparison.md` compares
  them with the matched 3 ns TT view
  (`views/sg13g2_stdcells_add8_own_tt_1p20v_25c.lib`, not the 2 ns view above):
  over 250 delay points SS is slower than TT and FF faster at every one.
  `./check-ci.sh views` checks both views and the report.
- **Placement views.** `views/sg13g2_stdcells.lef` (#510) gives, on the 3.36 um
  row, `inv_1` 1.26 um / 4.2336 um^2, `inv_2` 1.68 um / 5.6448 um^2, `inv_4`
  2.52 um / 8.4672 um^2 and `nand2_1` 1.68 um / 5.6448 um^2; the TT Liberty
  carries the same areas ([`views/README.md`](views/README.md), checked by
  `./check-ci.sh views`).
- **Corner verification (T1 item 5 analog, row 9): met.** Eight `klt sim`
  envelopes (`sim/item5/records/20261214-054632-512b1b4/`, re-run against the
  re-characterized view and superseding `20261121-135717-f5cb68a/`; issue
  #180) cover the row at its target corner: per cell, the logical function at
  the rails (all input combinations, settled output within 10 mV of the rail
  the Liberty function demands) and delay plus rise/fall transition at every
  (input transition, output load) point of the committed view's 5x5 grid,
  each agreeing with the tabulated value at the same slew and load to within
  2 % (worst observed 0.078 %). Every measurement is limit-checked and
  `spec_row`-tagged `9`, so the report's row coverage is derived, and the
  item's declared row set is row 9 alone (the other eleven rows are graded
  elsewhere or not electrical — disposition in PR #180's description).
- **Digital flow: four separate results** ([`flow/README.md`](flow/README.md)).
  - *Stock-library routed `add8`* (`sg13g2_stdcell`, none of this library's
    cells): routed GDS in `flow/records/20261107-a1a4ec6/`, gate-level LVS in
    `flow/records/20261104-df96543/lvs.json` (the manifest cites the re-run
    `flow/records/20261210-a2ba5ec/lvs.json`), and DRC and ERC re-run in
    `flow/records/20261215-0e8b4d0/`.
  - *Own-library routed pin-access smoke*
    (`flow/records/20261228-c4e1012/RECORD.md`): the four shipped cells placed
    and detail-routed from their LEF with no inaccessible pin, unrouted net or
    router violation. It is not `add8`, not a DRC or LVS signoff and not a
    benchmark.
  - *Paired post-synthesis `add8`* (rows 10-12): this library against the same
    restricted, re-characterized TT PDK view
    ([baseline](views/README.md#matched-add8-baseline)). Not routed.
  - *Own-library routed `add8`* (`flow/records/20270102-285e9d1/RECORD.md`): the
    same netlist on the five row-setback masters, with a power grid: no router
    violation, clean on both DRC decks, gate-level LVS and supply ERC pass (Now,
    item 3). It is not a routed comparison. The first route, on the tie-column
    masters (`flow/records/20261231-7bfb3d2`), had 9 DRC violations per deck.
- **Benchmark (rows 10-12): measured post-synthesis; rows 10 and 11 miss, row
  12 meets.**

  | Record (`flow/records/.../benchmark.json`) | Own cells | Row 10 area (<= 1.00x) | Row 11 energy (<= 1.00x) | Row 12 delay (<= 1.10x) |
  |---|---|---|---|---|
  | `20261228-bbebfb5` | four shipped | 1.2026x, miss | 1.4142x, miss | 1.0724x, met |
  | `20261231-03f1c74` | four plus `nor2_1`, `a21oi_1`, `o21ai_1` | 1.527x, over limit | 1.5674x, over limit | 0.8288x, within limit |

  The three added cells are the `layout/folded/` drawings, characterized from
  extracted netlists; the other four tables are from schematic netlists, as is
  the whole baseline, so the seven-cell ratios are comparisons with the limits
  and not spec verdicts (spec 0001 requires one netlist level for both legs). The
  folded cells use a 0.58 um gate pitch against the shipped 0.42 um and their
  widths are not multiples of 0.42 um, so the seven-cell figures do not show a
  placeable row (`flow/records/20261231-03f1c74/RECORD.md`,
  [`views/README.md`](views/README.md#extended-add8-view)). `20261229-db80fc9`
  and `20261229-f7a180f` are historical: their view was characterized with a
  floating substrate (issue #562). A post-layout
  benchmark would be a separately labelled result
  (`spec/0001-target-specification.md`, "Benchmark basis").
- **Evidence grade.** See the committed
  [`manifests/signoff-report.txt`](manifests/signoff-report.txt)
  (`klt signoff --manifest`) — it contains the evidence tier, the T1 item
  total and the per-item results for each partition. Tracker:
  [#3](https://github.com/2AMLogic/sg13g2-stdcells/issues/3) collects
  the remaining follow-up work.

### What the layout generator can place today

Re-measured on `main` @ `623982b` (2026-12-15) by running
`layout/gen_layouts.py` on one-cell configs for the 23 cells below (drive 1
unless the name says otherwise) under the committed process and layout blocks
of `layout/example_config.json` — the #169 diffusion-break and #170
unequal-finger-count probe, re-run after #256, #349, #385, #386 and #387,
and at `464a8d5` with issue #384's two-series-chain change (2026-12-18),
which parts a pin's strap where a rail drop takes its row across a break:
`nor4_1` moved to the placing row. The single-stage two-input change of
issue #384, re-measured on `186e8c0` (2026-12-19), moves none of the 23:
`nand2_2` has the shape there but its channel is 620 nm shorter than the
sibling's and the strap drawing finds no Metal1-clean spot for the gate
contact of `A`, and `nor2_1` and `nor2_2` keep single-finger NMOS beside
folded PMOS, so their strips do not share one fold. The 23 cell definitions
are the committed catalog
`layout/tests/fixtures/roadmap_placement_census.json`; `RoadmapPlacementCensus`
in `layout/tests/test_gen_layouts.py` reads this table back from the
generator under the same blocks — the nine placements, and for each of the
14 refusals its named limit: the nets, required track count and configured
one-track limit (`channel_tracks`) of the eleven channel-track refusals, and
the full-height poly-bridge requirement at gate nets A, B and S of `xor2_1`,
`xnor2_1` and `mux2_1`. A change to the generator or the config that moves
the table fails `./check-ci.sh tests` instead of leaving it wrong:

| Result | Cells | Reason reported (exit 3) |
|---|---|---|
| places | `inv_1/2/4/8/16`, `nand2_1`, `and2_1`, `buf_1`, `nor4_1` | |
| fails | `nand2_2`, `nor2_1`, `nor2_2`, `or2_1`, `or2_2` | needs 2 channel tracks (`Y` and the stack net `n1`; for `or2`, `n1` and `X_i`), config allows 1 |
| fails | `nand3_1`, `nor3_1`, `o21ai_1`, `a21oi_1` | needs 3 channel tracks (`Y`, `n1`, `n2`; for `nor3_1`, `nets ['Y', 'n1', 'n2'] need 3 channel tracks, config allows 1`), config allows 1 |
| fails | `nand4_1`, `a22oi_1` | needs 4 channel tracks (`Y` or `X`, `n1`, `n2`, `n3`; the break splits the series middles), config allows 1 |
| fails | `xor2_1`, `xnor2_1`, `mux2_1` | `gate net X drives adjacent devices whose NMOS and PMOS finger counts differ; the shared poly bridge needs full-height stripes`, with X = A, B and S respectively; the 550 nm `nwell` opening `mux2_1` used to hit over columns 8..9 is bridged since issue #387 |

No cell reports `needs a diffusion break` any more, and since #385's
floor-aware fold none stops at the 300 nm contact floor either: a device that
would fold below the floor keeps its own taller finger count, and the cell
goes on to its channel-track count (`nor2`, `or2`, `nor3`, `a21oi`) or, once
#386 drew side-by-side same-gate devices and #387 bridged the n-well opening
they met next, to the poly bridge (`xor2`, `xnor2`, `mux2`). The break
geometry itself is measured clean on the recorded `break-pmos-p420` control
(DRC clean on the curated deck, LVS match, `layout/drc/controls/`). The placement model is what
holds the generator to 9 of the 23 cells probed above (row 5 targets 40);
`layout/example_config.json`, which lists four of those nine, is what holds
the committed count at 4.

Two committed records bound that table. The SG13G2 demo census — the 13
cells of `design/example_config.json` under the same layout and process
blocks, pinned by `DiffusionBreaks.test_demo_census_reports_no_diffusion_break`
in `layout/tests/test_gen_layouts.py` — places 5 (`demo_inv_1`, `demo_inv_2`,
`demo_nand2_1`, `demo_buf_2`, `demo_and2_1`) and refuses 8 at the same limits
(`layout/README.md`, "Contact-floor census after the floor-aware fold"). The
SG13CMOS5L folded-stack results are a different process and config, and are
not SG13G2 placements: `s5l_nand4_1`, `s5l_nor4_1`, `s5l_and4_1` and
`s5l_or4_1` place on Metal1 alone only under the sibling's catalog
expressions, process values and layout rules
(`2AMLogic/sg13cmos5l-stdcells@fe3d784`), checked with the curated
`sg13cmos5l` deck — one DRC report is committed,
`layout/drc/folded-stack/s5l_nand4_1.json` (`clean`, 0 violations), and LVS
reports device body verification as `unverified` (`layout/README.md`, "Folded
series stacks on the SG13CMOS5L row";
`spec/0004-second-intra-cell-routing-layer.md`, "Which cells the row
covers"). Since issue #384, `s5l_and2_1` and
`s5l_or2_1` place on the same row by a two-device form of the construction
(`clean` on the same deck, LVS `match`; `layout/README.md`, "Two-input folded
stacks on the SG13CMOS5L row"), and `s5l_and3_1` and `s5l_or3_1` by its
three-device form at an odd fold (`clean`, LVS `match`, bodies `verified`;
`layout/README.md`, "Three-input folded stacks on the SG13CMOS5L row"), and
`s5l_nand3_1`, `s5l_nor3_1` and `s5l_nor3_2` by its single-stage form, without
the inverter (`clean`, LVS `match`, bodies `verified`; `layout/README.md`,
"Single-stage three-input stacks on the SG13CMOS5L row"), and `s5l_and2_2`
and `s5l_or2_2` by its two-device form beside a folded output inverter
(`clean`, LVS `match`, bodies `verified`; `layout/README.md`, "Two-input
folded stacks with a folded output inverter"), and `s5l_and3_2` and
`s5l_or3_2` by its three-device form beside one (`clean`, LVS `match`,
bodies `verified`; `layout/README.md`, "Three-input folded stacks with a
folded output inverter"), and `s5l_a22oi_1` and `s5l_a221oi_1` by two series
chains with the pin's strap parted at the rail drops (`clean`, LVS `match`,
bodies `verified`; `layout/README.md`, "Two series chains on the SG13CMOS5L
row"), and `s5l_nand2_1`, `s5l_nand2_2`, `s5l_nor2_1` and `s5l_nor2_2`, the
shapes row 0004-R1 of `spec/0004` names, by its single-stage two-input form
on Metal1 alone, so no cell is drawn on a second layer (`clean`, LVS
`match`, bodies `verified`; `layout/README.md`, "Single-stage two-input
stacks on the SG13CMOS5L row"). On the SG13G2 config of the table, `nand4_1` still stops
at 4 channel tracks, `nor4_1` places since issue #384 parted the pin's strap
at the rail drops across the breaks, and `s5l_mux4_1` stays blocked on its
own row at the historical settings (`Mux4Metal1Limit` in
`layout/tests/test_gen_layouts.py`; see the re-measurement below). The pinned catalog's two MUX2 cells, `s5l_mux2_1` and `s5l_mux2_2`,
place there too, by the two-series-chains form with the select inverter
between the chains and its two drains joined through the gate poly it drives
(`clean`, LVS `match`, bodies `verified`; `layout/README.md`, "MUX2 with its
select inverter joined through gate poly"). So do its `s5l_xor2_1` and
`s5l_xnor2_1`, with one input inverter joined that way and the other's output
run on the gate pads' row (`clean`, LVS `match`, bodies `verified`;
`layout/README.md`, "XOR2 and XNOR2 with one input inverter joined through
gate poly"), which brings that catalog to 39 of 40.

**Re-measured 2026-12-28 (issue #496): `s5l_mux4_1` places**, from a mux-tree
netlist and a maze-routed Metal1 plan at an 840 nm gate pitch
(`layout/mux4/config.json`), which brings that catalog to 40 of 40 placeable.
It is standalone `clean` on the curated and the maximal SG13CMOS5L deck and LVS
`match` (`layout/mux4/RECORD.md`). Its output stage is weaker than the compound
gate's, it is 16.8 um wide, and it has not been simulated. The compound
netlist on the shipped settings still does not place.

#### At the pilot settings, both plans (issue #531)

Measured 2026-12-29 on the same 23 cell definitions under the `process` and
`layout` blocks of `layout/pilot/config.json` (580 nm gate pitch, 420 nm
routing grid, 3360 nm row) -- **not** the `layout/example_config.json` settings
of the table above. "Pattern plans" is the cell without `stage_order`; "Maze
plan" adds the cell's `stage_order` from
`layout/tests/fixtures/maze_placement_census.json` and `endcap_landing: true`.
Catalog device sizes and finger caps are unchanged. A quoted refusal is a part
of the generator's message. `MazePlanCensus` in
`layout/tests/test_gen_layouts.py` reads every row back from the generator.

| Cell | Pattern plans | Maze plan |
|---|---|---|
| `inv_1` | places, 1740 nm | places, 1740 nm |
| `inv_2` | places, 2320 nm | places, 2320 nm |
| `inv_4` | places, 3480 nm | places, 3480 nm |
| `inv_8` | places, 5800 nm | places, 5800 nm |
| `inv_16` | places, 10440 nm | places, 10440 nm |
| `nand2_1` | places, 2320 nm | places, 2320 nm |
| `and2_1` | refused: no Metal1-clean spot for the gate contact of B | places, 3480 nm |
| `buf_1` | places, 2320 nm | places, 2900 nm |
| `nand2_2` | refused: need 2 channel tracks | places, 3480 nm |
| `nor2_1` | refused: need 2 channel tracks | places, 3480 nm |
| `nor2_2` | refused: need 2 channel tracks | places, 5800 nm |
| `or2_1` | refused: need 2 channel tracks | places, 4640 nm |
| `or2_2` | refused: need 2 channel tracks | places, 5220 nm |
| `nand3_1` | refused: need 3 channel tracks | places, 4640 nm |
| `nor3_1` | refused: need 3 channel tracks | places, 4640 nm |
| `o21ai_1` | refused: need 3 channel tracks | places, 4060 nm |
| `a21oi_1` | refused: need 3 channel tracks | places, 4640 nm |
| `nand4_1` | refused: need 4 channel tracks | places, 5800 nm |
| `a22oi_1` | refused: need 4 channel tracks | places, 5800 nm |
| `nor4_1` | places, 15660 nm | refused: still within the Metal1 space |
| `xor2_1` | refused: drives adjacent devices whose NMOS and PMOS finger counts differ | refused: still within the Metal1 space |
| `xnor2_1` | refused: drives adjacent devices whose NMOS and PMOS finger counts differ | refused: still within the Metal1 space |
| `mux2_1` | refused: drives adjacent devices whose NMOS and PMOS finger counts differ | refused: still within the Metal1 space |

The maze plan places 19 of the 23 and the pattern plans 8; 20 place under one
or the other (`nor4_1` under the pattern plans only). The four maze refusals
mean that a time-bounded random search over stage orders, mirrorings and gate
orders found none the router completes; that is not a proof that none exists.
"Places" means the generator draws the cell and its own width and space checks
pass. Committed DRC and LVS evidence for the maze plan is in
`layout/folded/RECORD.md`, `layout/tie/RECORD.md` and, for ten more cells (one
of which, `nor3_1`, fails beside some cells there), `layout/tie-maze/RECORD.md`;
`layout/tie-closure/RECORD.md` redraws `nor3_1` and closes the pair placements.
None of the widths is optimised, and this census simulates nothing. The
`layout/folded/` drawings of `nor2_1`, `a21oi_1` and `o21ai_1` were later
extracted and characterized for the extended `add8` view
([`views/README.md`](views/README.md#extended-add8-view)).

## Now

The delivered items of the previous edition (LEF abstracts, Liberty areas, FF
and SS views, the paired benchmark, the tie-column drawings) are recorded
above. What their evidence does not yet cover:

1. **Tie-column cells: the missing evidence.** `layout/tie-closure/RECORD.md`
   covers the 17 cells with two-deck standalone DRC, LVS, and all 289 ordered
   pairs `clean` on both decks in each of five placements (side by side,
   upright and with either cell mirrored; stacked across a shared VSS and a
   shared VDD rail). The shared-rail placements are left-aligned. The record
   lists as absent: rows offset in x, longer rows, three or more rows, function
   beyond LVS, ERC, parasitic extraction, Liberty, simulation, latch-up spacing
   of long rows and the PDK's split deck. ERC has since been run
   (2026-12-31, `41fd2e8`, #557; `layout/tie-erc/RECORD.md`): under the
   default spec, each of the 17 cells and an abutted row of them reports one
   `erc.missing_tie` on VSS; with a spec that asserts an enclosing substrate,
   all 18 are `clean`. That second result depends on the parent layout
   providing substrate at one end of the row, and no parent layout of these
   17 was checked (item 3 has one for the five row-setback masters). Antenna
   ratios were not graded.
   All 17 have since been extracted (lumped RC, each cell alone) and
   characterized at TT / 1.20 V / 25 C, and `add8` re-measured with that view
   (#546, #564; `flow/records/20261231-dea9f30`). Other corners and the other
   items above remain outstanding.
2. **Row 5 and what ships.** 40 cells targeted, 17 drawn with the tie column,
   four shipped. Which drawing and which cells the library ships is not
   decided: the shipped four (`layout/example_config.json`, 420 nm gate pitch,
   one channel track) do not meet 0005-R1, and the tie-column set (580 nm gate
   pitch, `layout/pilot/abuttable/`, `layout/tie/`, `layout/tie-maze/`,
   `layout/tie-closure/`) has not been moved into `layout/gds/` or `views/`.
3. **A routed own-library benchmark.** The mapped `add8` own leg of
   `flow/records/20261231-b7c841a` (85 instances, tie-column LEF) has been
   placed in 10 rows and routed ([`flow/records/20261231-7bfb3d2`](flow/records/20261231-7bfb3d2/RECORD.md), issue #565):
   routing `pass` (legal placement, no standard-cell pin without an access
   point, no unrouted signal net, no detailed-router violation; 931.392 um2 of
   instances in a 1227.744 um2 core, 1644 um of wire). The streamed layout is
   **not DRC clean**: 9 violations on each of the curated and PDK maximal decks
   (n-well width and pSD space), all across a boundary between two rows, where
   the pair record above tested only left-aligned cells. The same netlist and
   floorplan on the five `layout/row-setback/` masters (#571, #572) is clean on
   both decks. It now has a **power grid**
   ([`flow/records/20270102-285e9d1`](flow/records/20270102-285e9d1/RECORD.md), #588): unbroken VDD and VSS
   rails on every row under one strap pair per direction, routing `pass`, both
   decks clean, gate-level `klt lvs` `match` with `power_connectivity` `match`,
   and `klt erc` `clean` with one island per supply. Each of the five masters
   alone reports `erc.missing_tie` on VSS; in the routed block it clears, with no
   asserted substrate. The library has **no filler, tap, endcap or decap
   master**, so none is placed. This is one netlist, floorplan and seed, with no
   IR drop, extraction, post-route timing or power and no routed baseline, so the
   paired `add8` comparison remains post-synthesis. Still to do: draw the missing
   support masters if they are wanted, and measure a routed comparison.
4. **Rows 10 and 11.** The four-cell paired record misses them, and the
   17-cell extracted one, not a spec verdict, is over both limits (2.0661x area,
   1.5072x energy, 0.9337x delay; `flow/records/20261231-dea9f30`). The own leg is
   extracted RC and the baseline schematic (spec 0001 requires one level for
   both), so these are comparisons only. Against the seven-cell run kept as
   history (`flow/records/20261231-b7c841a`: 2.2614x, 1.5359x, 0.8737x), more
   cell choices lowered area and energy and raised delay. No cell was tuned to
   move a ratio; `flow/records/20261231-03f1c74` shows that adding three cell
   types to the four shipped ones improved delay and worsened area and energy.

## Next

- **Example-config placement limits.** Under `layout/example_config.json`
  (420 nm gate pitch, `channel_tracks` 1, 3360 nm row), per the census table
  above: `and2_1` places but is not listed in the config; `or2_1` needs 2
  channel tracks, `a21oi_1` and `o21ai_1` need 3. `nor2_1` and `nor2_2` stop at
  `nets ['Y', 'n1'] need 2 channel tracks`: their NMOS parallel devices keep
  one finger beside folded PMOS, and the single-stage two-input construction of
  issue #384 needs one fold on both strips. `nand2_2`, `or2_2` need 2 tracks,
  `nand3_1`/`nor3_1` 3, `nand4_1`/`a22oi_1` 4, and `xor2_1`/`xnor2_1`/`mux2_1`
  stop on the poly bridge limit. At the pilot settings the maze plan places
  all of the channel-track cells without a second track (issue #531; the pilot
  table above), which does not change what the example config can do.
- **SG13CMOS5L row 0004-R1.** The folded `nand2`/`nor2` shapes it names
  (`spec/0004-second-intra-cell-routing-layer.md`, `RATIFIED`) place on Metal1
  alone under the sibling's blocks since issue #384, so its Metal2 trial has
  no cell waiting on it.

## Later

- **The 40-cell set.** Which 40 cells and drive strengths? The spec names
  the families only.
- **Channel tracks or maze routing.** Does the library adopt the pilot-settings
  maze plan, or find room for more Metal1 tracks between the strips on the
  3.36 um row, or use a different topology? `nor4_1` and the XOR/MUX cells are
  the census cells the maze plan does not place.
- **Rows 10-12 beyond `add8`.** Which combinational designs? The spec leaves
  that to the benchmark issue. `flow/records/20261228-cca350a` compares `mul4`
  and `boolmix` against the installed PDK Liberty, not the re-characterized
  baseline, so it gives no row verdict.
- **T1 items 6-7** (statistical evidence, post-layout verification), analog.
  Item 7 has four per-cell `klt pex` reports cited under `7.analog` with
  failing rows (`sim/item7/records/20261214-054847-d1adf7e.md`); what remains
  is a design question, not an evidence-shape one: the committed Liberty view
  against the as-drawn cells, and the light-load parasitic floor. Item 6 is
  `[UNMET] reason: no_evidence`; its proposed statistical row is
  `spec/0003-cell-delay-mismatch-spread.md` (`Status: proposed`). Item 6
  digital is `not applicable`, and items 5 and 7 digital are `[MET]`
  (`manifests/signoff-report.txt`).
- **Sequential cells** (stretch row 6); they wait on setup/hold support in
  `klt characterize`, per the spec.

## Blocked and waiting

- #362 (canonical-YAML binding for the item 10 CI workflow) is `loom:blocked`;
  spec 0002 defers it until a formatting-only workflow edit yields the same
  canonical digest. #523 is held for an operator. #3 stays open as the tracker
  and #56 is an automated hold digest. Open-issue state is as of the date above.
- The klayout-tools issues this roadmap earlier waited on (#5031, #5125,
  #4913, #4914, #4915) are closed. Records made after those fixes include
  `layout/lvs/records/20261215-247f00a/`,
  `layout/erc/records/20261215-247f00a/` and
  `layout/drc/records/20261228-2304661/`.

## Not planned

- Hand-drawn cells: if a cell cannot be generated, the generator is the bug.
- Relaxing a design rule or a ratified spec row to make a check pass.
- Restating ETH Zurich's EZ130 figures as results of this repo.
