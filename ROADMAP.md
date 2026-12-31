# Roadmap

sg13g2-stdcells is an 8-track standard-cell library for the IHP SG13G2 open PDK,
built by generators and verified through klayout-tools (`klt`) and the open flow.

Status as of 2026-12-15, `main` @ `623982b`.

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
  `3/4/6 * 420`, both in `layout/tests/test_gen_layouts.py`); the vertical grid is not
  separately checked. Row 3 (Metal1 only) is **met by construction** — the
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
- **Cells (row 5: target 40).** Four are generated from
  `layout/example_config.json`: `sg13g2_inv_1`, `_inv_2`, `_inv_4`,
  `sg13g2_nand2_1`. Sequential cells (row 6) are out of target scope.
- **DRC (row 7).** `layout/drc/*.json`: 0 violations on all four cells under
  the curated `sg13g2` deck, whose coverage limits each report lists.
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
  (`cell_rise`) and +2.33 / +3.84 % (`cell_fall`). It carries no `area`
  attribute.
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
- **Benchmark (rows 10-12): not started on this library.** `flow/records/`
  holds the `add8` baseline on the stock `sg13g2_stdcell` only: synthesis,
  place-and-route with all three power gates, gate-level LVS `match`, routed
  GDS and a clean `klt drc` (#9, #41).
  Row 10 stays unmeasured; what is known is the geometry it starts from. As
  built under the `(columns + 2) * 420 nm` pin-on-grid phasing (#225), at the
  3360 nm row height (`layout/gen_layouts.py` over `layout/example_config.json`,
  `main` @ `623982b`, 2026-12-15): `sg13g2_inv_1` 1260 nm / 4.2336 um^2,
  `sg13g2_inv_2` 1680 nm / 5.6448 um^2, `sg13g2_inv_4` 2520 nm / 8.4672 um^2,
  `sg13g2_nand2_1` 1680 nm / 5.6448 um^2; sum 7140 nm / 23.9904 um^2. The
  stock `sg13g2_stdcell` (IHP-Open-PDK v0.3.0 LEF, `CoreSite` 0.48 x 3.78 um)
  draws the same four cells at 1.44 / 1.92 / 2.88 / 1.92 um wide, 30.8448 um^2
  summed, so the same site count (17) on a smaller site gives 7/9 (about
  0.778x) per cell and summed. That is geometric headroom of about 22 % below
  row 10's `<= 1.00x` target, not a result: #225 spent the 1-pitch margin the
  off-grid `(columns + 1)` widths had (5460 nm, +30.8 % to 7140 nm), and
  diffusion-break and multi-track column overheads and post-synthesis drive
  sizing are still to draw from it. The `<= 0.80x` stretch is not covered by
  the site-count geometry alone.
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
own row. The pinned catalog's two MUX2 cells, `s5l_mux2_1` and `s5l_mux2_2`,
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
of which, `nor3_1`, is not abuttable), `layout/tie-maze/RECORD.md`. None of the widths is
optimised, and nothing here has been simulated.

## Now

#73-#76, filed 2026-11-14 against the previous edition of this list, all
closed on 2026-11-14 through merged PRs #79/#83/#84/#85. Three of the four
items (taps and LVS; README Status; the item 8 citation, the old item 2 — see
the note below the list) were delivered in full and are dropped; the
surviving remainder of the fourth is the list below, judged against each
item's own done-criterion, not against whether its issue closed.

1. **Add the AND/OR and AOI/OAI cells.** #74's generator half merged as
   PR #85 — one strip may now hold devices of different finger widths — but
   it added no cell, and none of the four is in `layout/example_config.json`
   yet. `and2_1` places since #349's pairing retry — one channel track, one
   break gap, and the `demo_and2_1` stream measured DRC `clean` and LVS
   `match` in `layout/README.md` ("What still blocks the AND/OR and AOI/OAI
   families"; the table under "What blocks buf, folded nand2 and folded nor2
   on a 3360 nm row") — so the generator no longer blocks it. The other
   three are blocked by a further limit, named in the placement table above:
   `or2_1` needs 2 channel tracks, `a21oi_1` and `o21ai_1` need 3 (the
   contact floor that stopped `or2_1` and `a21oi_1` no longer does, since
   #385's floor-aware fold). Done when `and2_1`, `or2_1`, `a21oi_1` and
   `o21ai_1` are in `layout/example_config.json` with committed GDS,
   netlists and clean `klt drc` reports, and the unit tests cover the new
   cases. At the pilot settings the maze plan places all four (issue #531,
   the table above); none of them is in `layout/example_config.json` for it.

The previous edition's item 2 — cite the characterization evidence for T1
item 8 and regrade — is delivered and leaves the list.
`manifests/sg13g2-stdcells.json` cites `evidence.8.analog` and
`evidence.8.digital` through `manifests/envelopes/item8.analog.attest.json`
and `manifests/envelopes/item8.digital.attest.json`, and
`manifests/signoff-report.txt` records `[MET] T1 #8` on both partitions, each
through an envelope whose artifact it re-hashed and matched. The analog
envelope was first cited by PR #98 (closing #82, the provenance staleness
that blocked it) and the digital one by PR #287 (#177); PR #416 re-minted
the analog one. The `[UNMET] ... reason: no_evidence` line it replaced is
gone.

## Next

- **Channel tracks beyond one** in `gen_layouts.py` (the diffusion breaks of
  #169 landed; the census cells that used to fail with `needs a diffusion
  break` now name their next limit — for several of them a channel-track
  count: `nand4_1`/`a22oi_1` need 4, `nand3_1`/`nor3_1`/`o21ai_1`/`a21oi_1`
  3, `nand2_2`/`nor2_1`/`nor2_2`/`or2_1`/`or2_2` 2; `and2_1` and `buf_1`
  place since #349 and #256, `nor4_1` since #384; the rest stop on the poly bridge limit (the
  n-well notch is bridged since #387) — see the placement table above).
  Overlaps the Now cell additions, which edit the same file. Done when those
  cells are generated, DRC-clean on the curated deck (not on the PDK's maximal
  deck, spec 0005) and LVS-matched. At the pilot settings the maze plan now
  places all of the channel-track cells named here without a second track
  (issue #531; all but `nor4_1`, table above).
- **`nor2` placement.** Done when `nor2_1` and `nor2_2` generate without
  relaxing a rule; the PR states whether the fix is sizing or geometry. On
  the example config both still stop at `nets ['Y', 'n1'] need 2 channel
  tracks`: their NMOS parallel devices keep one finger there beside folded
  PMOS, and the single-stage two-input construction of issue #384 needs one
  fold on both strips. Under the sibling's blocks the folded `nand2`/`nor2`
  shapes named by ratified row 0004-R1 of
  `spec/0004-second-intra-cell-routing-layer.md` (`Status: RATIFIED`) place
  since issue #384, by geometry and on Metal1 alone -- no cell is drawn on a
  second layer, and the row's Metal2 trial has not been needed. At the pilot
  settings `nor2_1` (`layout/folded/RECORD.md`) and `nor2_2` (census only) place
  by the maze plan, by geometry: catalog sizes unchanged (issue #531).
- **Cell area in the Liberty view** (row 10 needs it). Done (#510): each cell
  in the `.lib` carries one `area` equal to its LEF `SIZE` width × height,
  derived from the generated layout's placement outline and re-applied by
  `layout/gen_abstracts.py` after every characterization
  ([views/README.md](views/README.md)).
- **LEF abstracts in `views/`** with the 0.42 um track definition the
  benchmark basis requires. Done (#510): `views/sg13g2_stdcells.lef` is
  generated from the config and the shipped GDS, and the 0.42 um track setup
  is the one `flow/lef-smoke/smoke.tcl` builds from the site before
  `make_tracks` (the stock tech LEF pitches Metal2 and Metal4 at 0.48 um).
  `flow/records/20261228-c4e1012` places and detail-routes every shipped
  cell's signal pins on it with no inaccessible pin, unrouted net or router
  violation — a pin-access check, not a DRC signoff. Pointing the benchmark
  run itself at this LEF (instead of the stock library) is still to do.

## Later

- **The 40-cell set.** Which 40 cells and drive strengths? The spec names
  the families only.
- **Two channel tracks** (`nand2_2`, `nor2`, `or2`, every folded series
  stack, and since #169 every break cell: the split nets join in Metal1 too).
  It is the named next limit for `nand4_1`, `a22oi_1`, `nand3_1`,
  `o21ai_1` and `a21oi_1` as well; `and2_1` and `buf_1` left it when #349
  and #256 placed them, `nor4_1` when #384 parted its pin's strap. Does the 3.36 um row leave room for more
  Metal1 tracks between the strips under the ratified geometry — and the
  stubs-over-track crossings more nets bring — or do these cells need a
  different topology?
- **Rows 10-12 benchmark** against the [restricted, re-characterized
  add8 baseline](views/README.md#matched-add8-baseline) (#506). Which
  combinational designs beyond `add8`? The spec leaves that to the benchmark issue.
- **T1 items 6-7** (statistical evidence, post-layout verification). Item 7's
  evidence question is answered for this library: four per-cell `klt pex`
  reports, cited under `7.analog` (see the LVS row above) -- what remains is
  a design question, not an evidence-shape one: the committed Liberty view
  against the as-drawn cells, and the light-load parasitic floor. Item 6
  analog is `[UNMET] reason: no_evidence`; its proposed statistical row is
  the decision record `spec/0003-cell-delay-mismatch-spread.md`
  (`Status: proposed`, from #182, closed). Item 5 left this list on both
  partitions: analog through the `sim/item5/` envelopes (#180), digital
  through the #175 records (`flow/records/20261124-32b1130/`), each
  `[MET] T1 #5` in the committed report.
- **Stretch corners** (FF, SS) and **sequential cells** (stretch row 6); the
  latter waits on setup/hold support in `klt characterize`, per the spec.

## Blocked and waiting

- Not the old Now list: #73-#76 all closed on 2026-11-14 through merged PRs
  #79/#83/#84/#85, and what they left undone is the Now list above, not a
  waiting item. #82, which once blocked the T1 item-8 citation, closed on
  2026-11-16 with PR #98; the citation is on `main` (see the note under
  Now). Nothing in this roadmap is waiting on an issue being filed: the four
  shapes row 0004-R1 of `spec/0004` names place on Metal1 alone since issue
  #384, so the row's second-layer trial has no cell waiting for it (`nor2`
  placement under Next stays open for the example config only).
- #59, #62 and #69 were simplification proposals awaiting maintainer
  approval; all three have since closed as completed, so nothing here waits
  on them. #3 stays open as the tracker and #56 is an automated hold digest.
- Nothing is currently waiting on an open klayout-tools issue: #5031, #5125,
  #4913, #4914 and #4915 are all closed. Of the records made before those
  fixes, #393 re-ran LVS and ERC on the deck the shipped klt carries
  (`layout/lvs/records/20261210-414bbb4/`,
  `layout/erc/records/20261210-414bbb4/`, `flow/records/20261210-a2ba5ec/`,
  where `[MET] T1 #11 [digital]` reads `power_connectivity=match` instead of
  the `supply_spec_incomplete` of `flow/records/20261203-9b914d4/`), and #415
  (PR #424, merged) re-ran DRC, LVS and ERC on the pinned klt
  (`layout/drc/records/20261215-247f00a/`,
  `layout/lvs/records/20261215-247f00a/`,
  `layout/erc/records/20261215-247f00a/`).

## Not planned

- Hand-drawn cells: if a cell cannot be generated, the generator is the bug.
- Relaxing a design rule or a ratified spec row to make a check pass.
- Restating ETH Zurich's EZ130 figures as results of this repo.
