# flow

Synthesis and place-and-route recipes (Yosys, OpenROAD), driven through klt.

## Structural power delivery (T1 item 11)

**Every `klt place-and-route` request in this directory carries a `power`
block, and every digital claim built on one is gated on three reads, not
one.** Without `request.power`, `klt place-and-route` still reaches
`target_stage: "route"` and reports `status: "ok"` having run no `tapcell`,
no `global_connect`, no `pdngen` and no filler placement — the routed DEF
has no `SPECIALNETS` section at all, and gate-level LVS still reports
`match`, because a signal-only compare has nothing to say about power. That
is the exact shape `sky130-fpga#41` and `sky130-usb2-phy#59` shipped with.

**`power.row_rail.emitted: true` in a response is not evidence of a PDN
either.** It is a `sky130_fd_sc_hd`-only routing-obstruction fallback
(klayout-tools issue #1442): a real, drawn row-rail shape that keeps the
router from treating a standard cell's own `VPWR`/`VGND` rail as open space
even when `request.power` was omitted entirely. It draws no strap grid, runs
no `tapcell`, and inserts no filler — `emitted: true` only means the
fallback fired, never that a PDN exists.

The three gates, and where each is read:

1. **`power.pdn: true`** in the P&R response, with a named tapcell master.
2. **`power_connectivity.status: "match"`** in a `klt lvs` response — which
   requires `reference.form: "gate-level-verilog"`, the only reference form
   for which `klt lvs` runs the power/ground half of the compare at all.
   Gate on **both** `status` and `power_connectivity.status`; the exit code
   reflects the signal verdict only.
3. **A `klt erc` supply read** declaring `power_net`/`ground_net` as
   `"kind": "supply"` over every strap layer, with `ties[]` entries for the
   library's well and substrate taps, reporting one electrical island per
   supply and zero `missing_tie`. An undeclared tie is not a clean one: with
   no `ties[]` the run records `erc.missing_tie` as inapplicable
   (`no_ties_declared`) and still reports zero findings, so read
   `erc_coverage.missing_tie_checked` and the `erc.missing_tie:["<name>"]`
   entries under `erc_coverage.checked[]`, not the finding count alone.

## Baseline run (issue #9)

`request-synth.json`, `request-par.json` (with `power: {"preset": "sg13g2"}`),
`request-lvs.json` and `erc-spec.json` run the combinational `rtl/add8.v` on
the stock `sg13g2_stdcell`: `flow/run.sh` writes a new, append-only
`records/<date>-<sha>/` (including a copy of `erc-spec.json`, which `klt
signoff` resolves beside `erc.json` -- `records/20261203-9b914d4/RECORD.md`
says why) and ends with `check-evidence.sh`, which rejects a
request without a `power` block (`test-check-evidence.sh` proves it). Results,
caveats and the metric definitions are in
`records/20261104-df96543/RECORD.md`.

The earlier note that gate 1 was "unreachable on this PDK today" is
superseded: klayout-tools#2441, #2444 and #2447 are closed, and
`power.preset: "sg13g2"` reaches `power.pdn: true` at `target_stage: route`.
The library has no tap/endcap cells (`tapcell_master: null`, `tapless: true`),
so the P&R `tapcell` step has nothing to insert; the stock cells carry their
well and substrate taps inside every cell, and `erc-spec.json` `ties[]`
declares those, so gate 3's `missing_tie` is computed on the routed stream
(issue #173, `records/20261203-9b914d4/RECORD.md`). The records before that
declaration (`20261104-df96543`, `20261107-a1a4ec6`, `20261121-be3a384`,
`20261124-32b1130`) carry an `erc.json` whose `erc.missing_tie` is
inapplicable under `no_ties_declared`, with `missing_tie_checked` false (or,
on the oldest, absent): their zero finding count says nothing about ties.
(That record's note that `klt drc` was not run
is superseded: `flow/run.sh` now copies the routed GDS into the record and
runs `klt drc`; see `records/20261107-a1a4ec6/RECORD.md`, which quotes the
deck's coverage limits. `GDS_HASH_ONLY=1` keeps only a sha256 and size. T1
item 3's DRC citation is now `records/20261215-0e8b4d0/RECORD.md`: the same
routed GDS, re-checked with `klt drc` and `klt erc` on the deck the pinned
klt `0.10.4.dev57` ships (issue #437), which also supersedes the item 11 ERC
citation; the `20261210-8def458` re-run on klt `0.10.1.dev1514` (issue
#392) and the 20261107 `drc.json` are superseded for that item and kept
unchanged.)

## LEF pin-access smoke (issue #510)

`lef-smoke/run.sh` is an OpenROAD run, not a klt flow: `klt place-and-route`
selects the stock PDK library, so its records cannot speak for this library's
own abstract. It reads the installed IHP-Open-PDK's `sg13g2_tech.lef`
unmodified together with `views/sg13g2_stdcells.lef` and the TT Liberty,
builds the 0.42 um × 0.42 um track setup (spec rows 2 and 4) by setting the
vertical Metal2 and Metal4 to the LEF site's pitch before `make_tracks` —
overriding only the track grid leaves `place_pins` on the layer's own 0.48 um
pitch — and places and detail-routes `lef-smoke/smoke.v`: four of each shipped
cell, chained so every signal pin sits on a routed net, at 81 % utilisation so
the cells abut. The run passes only if the placement is legal, every
standard-cell pin has an access point (`#stdCellPinNoAp = 0`), the design is
fully routed and the detailed router reports no violation. It records
`lef-smoke.json` (every figure, with each input's sha256), the session log, the
routed `DEF` and the violation report under `records/<id>/`, and
`layout/tests/test_gen_abstracts.py` ties the committed LEF to the latest
passing record: a changed LEF needs a new run.

```
PDK_ROOT=<dir holding ihp-sg13g2> flow/lef-smoke/run.sh
```

Record: `records/20261228-c4e1012/RECORD.md`. This exercises pin access on the
shipped geometry; it is not a `klt drc`/LVS signoff and not a benchmark result.

## add8 routed on the tie-column LEF (issue #565)

`add8-route/run.py` places and routes the recorded own-leg netlist of
[`records/20261231-b7c841a`](records/20261231-b7c841a/RECORD.md) with OpenROAD,
on `sg13g2_tech.lef` and the seven-cell tie-column LEF / Liberty that benchmark
used (the grid set up as in the smoke run above), streams the routed DEF to GDS with the
drawn tie-column cells, and runs `klt drc` with the curated and PDK maximal
decks. From the repository root:

```
PDK_ROOT=<dir containing ihp-sg13g2> python3 flow/add8-route/run.py [--record <new id>]
```

The LEF, Liberty, its sidecar and the five drawn cells are frozen copies in
[`add8-route/inputs/`](add8-route/inputs/), so the run does not change when
`views/` or `layout/tie/` are regenerated. The first three are checked against
the hashes in the benchmark record before routing, the cells against the sidecar
at streamout: a missing or different drawing blocks streamout and both decks,
not the routing verdict. The technology
LEF and stream map are read from copies under `flow/build/`, so a `$` in
`PDK_ROOT` is not expanded by Tcl or KLayout, and OpenROAD runs with `-no_init`,
so no `~/.openroad` changes the run. Record
`20261231-7bfb3d2` lists them by their `views/` and `layout/tie/gds/` paths at
the time; the bytes are the same.

It refuses an existing record, and exits non-zero unless the routing verdict is
`pass`; the DRC results do not enter that verdict. It needs `openroad`,
`klayout` and `klt`, so CI does not run it
(`manifests/tests/test_add8_route.py` covers its parsers and verdict).

Record: [`records/20261231-7bfb3d2`](records/20261231-7bfb3d2/RECORD.md). Measured on
this block: routing `pass` (85 instances in 10 rows, legal; 243 standard-cell
pins, none without an access point; 102 signal nets, none unrouted; 0 router
violations; 1227.744 um2 core, 931.392 um2 instances, 1644 um of wire). DRC on
the streamed layout: 9 violations on each deck (2 n-well width, 7 pSD space),
all across a row boundary. **The routed design has no power grid**, and no
tapcells or fillers. It is evidence for one netlist, floorplan and placement
seed on one block: not LVS, not post-route timing or power, not a comparison
with another library and not a spec verdict.

### On the row-setback masters (issue #572)

```
PDK_ROOT=<dir containing ihp-sg13g2> python3 flow/add8-route/run.py --views row-setback [--record <new id>]
```

The same netlist and floorplan, on the five masters of
[`layout/row-setback/`](../layout/row-setback/RECORD.md) (issue #571), frozen
with their LEF and a five-cell Liberty in
[`add8-route/inputs/row-setback/`](add8-route/inputs/row-setback/).
`add8-route/setback_views.py [--check]` builds that directory. The Liberty is
characterized from the parasitic extraction of these masters (issue #589,
[`sim/characterize/add8_setback/`](../sim/characterize/add8_setback/RECORD.md));
its sidecar links each GDS by SHA-256 to the record and the tables. One router
setting differs from the default path: `pin_access` takes OpenROAD's default
number of access points, because `-min_access_points 1` finds no valid access
pattern for `nand2_1` (`DRT-0085`). Without `--views`, the run above is
unchanged.

Record: [`records/20270101-9f0018d`](records/20270101-9f0018d/RECORD.md).
Measured on this block: routing `pass` (85 instances in 10 rows, legal; 243
standard-cell pins, none without an access point; 102 signal nets, none
unrouted; 0 router violations; 1227.744 um2 core, 942.682 um2 instances,
1545 um of wire). DRC on the streamed layout: clean on both decks. That record has
no power grid and no LVS.

#### Power grid, LVS and ERC (issue #588)

The same command now also draws a power grid, after the unchanged placement, and
runs gate-level `klt lvs` and supply `klt erc` on the streamed layout. The default
`tie` path draws none. This is OpenROAD run directly, not `klt place-and-route`, so
there is no `power` response block and `check-evidence.sh` does not apply. The three
gates above are met by:

1. **Grid:** `SPECIALNETS` for VDD and VSS in the routed DEF, a full-width rail of each
   on every row, and OpenROAD `check_power_grid`. No tap master is named because the
   LEF has none, nor a filler, endcap or decap; the cells carry their own ties.
2. **LVS:** `status` and `power_connectivity.status`, with VDD and VSS expected by name.
3. **ERC:** [`add8-route/erc-spec.json`](add8-route/erc-spec.json): the stackup of
   `erc-spec.json` with the ties of `layout/erc-spec.json`, and no `well_boxes`.

The straps use the dimensions of IHP's LibreLane config. The rails keep this library's
0.16 um: `route.tcl` explains why a wider one violates Metal1 spacing at `o21ai_1`.

Record: [`records/20270102-285e9d1`](records/20270102-285e9d1/RECORD.md). Routing `pass`
(0 router violations, 102 signal nets, none unrouted); DRC clean on both decks; LVS `match` /
`match`; ERC `clean`, one island per supply, both ties checked. `erc.missing_tie`, which
each of the five masters reports alone, clears in the routed block. The no-grid stream
of `20270101-9f0018d` is the control: `power_connectivity` `mismatch`, and 11 VDD and 14
VSS islands. No IR drop, extraction, timing or power; not a spec verdict.

Both records above read the earlier Liberty of this directory (in git at `4566616`),
whose tables were the tie-column view's. The route has not been repeated with the
characterized one. A new record quotes the timing basis from the sidecar of the
Liberty it read (`timing_basis` in `route.json`).

## Post-route verification (T1 item 7, issue #176)

`request-par.json` sets `post_route_spef` and `post_route_sdf`, so
`klt place-and-route` writes the post-route SDF in the same OpenSTA session
that reads the extracted SPEF — one layout, one netlist, one delay file.
`flow/run.sh` copies that SDF into the record as `add8.routed.sdf`, next to
the `add8.routed.v` it was written for (the envelope's own
`spef_sta.sdf_path` names gitignored scratch), derives `request-fv-sdf.json`
into the record with `flow/gen-request-fv-sdf.sh`, and runs the exhaustive
`verification/test_add8.py` bench through `klt functional-verification` with
`options.sdf` into `functional-verification-sdf.json`. The request's `pdk`
block resolves the `sg13g2_stdcell` behavioural models from the installed
PDK. In klt `c883ff3`, the individual input hashes are portable, but
`functional-verification --check` combines the source hashes in absolute-path
order. Moving the PDK can therefore change the aggregate hash. The
[record's input check](records/20261203-d0b7a0a/RECORD.md#checking-the-recorded-inputs)
shows how to verify the request, cell model, netlist and SDF in either layout.

The routed request is the RTL request, `verification/request-fv.json`, with
the post-route inputs applied, so the bench the RTL and the routed
regression share is declared once (issue #363). `gen-request-fv-sdf.sh` reads
the engine, HDL top, testbench module and testcase, coverage, trace and
timescale from the RTL request and supplies only what the routed run adds:
the routed netlist in place of the RTL sources, the record-relative
`testbench.search_path`, the `pdk` block, `ADD8_SETTLE_NS` and the
`options.sdf` block. `flow/test-gen-request-fv-sdf.sh`, run by CI as
`./check-ci.sh request-fv-sdf`, regenerates the requests committed in
`records/20261203-d0b7a0a` from the RTL request byte for byte, and checks
that an edit to each shared setting in the RTL request reaches the routed
one.

`check-evidence.sh` takes that report as an optional seventh argument (gate
6): a passing run whose `environment.sdf.annotated` is the JSON boolean
`true`, the predicate `klt signoff` applies to a digital item 7 citation. An
unannotated pass is still valid item 5 evidence but `not_post_layout` for
item 7, so the gate rejects it.

The bench samples `ADD8_SETTLE_NS` after each stimulus (default 1 ns, which
the zero-delay RTL and gate-level runs keep). The annotated run sets it from
the record's own `sta.json`: the 1 ns default is shorter than the worst
carry path once real delays are back-annotated. `SETTLE_NS` overrides the
value in `flow/run.sh`; the figure and its source are quoted in the record's
`RECORD.md`.

Cold start: `PDK_ROOT=<dir containing ihp-sg13g2> flow/run.sh`.

## add8 benchmark (issue #286)

`benchmark/run_benchmark.py` measures spec rows 10-12 of
`spec/0001-target-specification.md`: this library's four TT cells (`views/sg13g2_stdcells_add8_own_tt_1p20v_25c.lib`,
the shared 3 ns request) against the re-characterized `sg13g2_stdcell` view,
one flow for both legs, post-synthesis
(the stage the ratified benchmark basis fixes). Record:
[`records/20261228-bbebfb5`](records/20261228-bbebfb5/RECORD.md).

```
PDK_ROOT=<dir containing ihp-sg13g2> python3 flow/benchmark/run_benchmark.py --record flow/records/<new id>
```

The larger cell set of issue #540 (the same four cells plus `nor2_1`, `a21oi_1`
and `o21ai_1`, [`views/README.md`](../views/README.md#extended-add8-view)) is the
same run with another own leg:

```
PDK_ROOT=<dir containing ihp-sg13g2> python3 flow/benchmark/run_benchmark.py \
  --own-view ext --previous flow/records/20261229-db80fc9 --record flow/records/<new id>
```

Record: [`records/20261231-03f1c74`](records/20261231-03f1c74/RECORD.md). Area and
energy are over the row 10 and 11 limits (1.527x and 1.5674x) and delay is within
the row 12 limit (0.8288x). The own leg mixes extracted and schematic tables and
the baseline is schematic, so none of these is a spec verdict. It supersedes `records/20261229-db80fc9` and
`records/20261229-f7a180f`, which are historical results from a view whose three
extracted cells were characterized with a floating substrate (issue #562,
[`views/README.md`](../views/README.md#extended-add8-view)). Against `db80fc9`,
with the same tools, mapped netlists and constraints, area is unchanged, energy
goes from 242.319 to 243.445 pJ and delay from 0.80051 to 0.804578 ns.

The all-extracted view of issues #546 and #564 (17 tie-column cells,
[`views/README.md`](../views/README.md#all-extracted-add8-view)) is the own leg
selected by `--own-view tie`:

```
PDK_ROOT=<dir containing ihp-sg13g2> python3 flow/benchmark/run_benchmark.py \
  --own-view tie --previous flow/records/20261231-b7c841a --record flow/records/<new id>
```

Record: [`records/20261231-dea9f30`](records/20261231-dea9f30/RECORD.md). Area and
energy are over the row 10 and 11 limits (2.0661x and 1.5072x) and delay is within
the row 12 limit (0.9337x). The own leg is extracted RC and the baseline
schematic, so these are comparisons only and none is a spec verdict (spec 0001
requires one netlist level for both). It maps 64 instances of eight types; the
other nine cells of the view are unused. Verify it, without running a tool, with
`run_benchmark.py --check --record flow/records/20261231-dea9f30` ("Checking an add8
pair record" below).

The seven-cell run, [`records/20261231-b7c841a`](records/20261231-b7c841a/RECORD.md)
(2.2614x area, 1.5359x energy, 0.8737x delay, 85 instances of five types), stays
as history. With the same tools, baseline and constraints, the 17-cell view gives
less area and energy and more delay. The seven-cell record supersedes `records/20261231-9529e7c` and
`records/20261229-7f40683`: their view was characterized with every test
instance sharing one floating substrate node, which moved the energy and delay
figures (1.5218x, 0.8685x) and the leakage. `7f40683` also calls row 12 met and
did not check the view against its sidecar. It does not supersede the
mixed-view record `20261231-03f1c74` (or its predecessor `20261229-db80fc9`),
which measures other layouts and another netlist mix.

The paragraphs below describe the flow; where they count the own leg's cell
classes, they mean the four-cell run.

The record appears at `--record` only after both legs succeed, so a failed run
can be retried with the same path; an existing record is never overwritten. The
`--record` path may contain spaces. The scratch path (`--scratch`, default under
`$TMPDIR`) may not: the OpenROAD scripts `klt sta` generates cannot read such a
path. Nor may it be the `--record` path or lie inside it. The runner refuses
both before writing anything. A `$TMPDIR` with spaces is fine once `--scratch`
names a path without them.

Both legs run one Yosys script: `synth -noabc`, then ABC's standard `&nf` script
with a 10000 ps delay target over a genlib generated from the leg's own Liberty
(cell area and function, unit pin delay; no driving cell, load, buffering or
sizing). ABC's `read_lib` refuses a Liberty with fewer than three cell classes,
so neither leg is liberty-mapped. A Yosys miter + SAT proof against
`rtl/add8.v` (cells expanded to their Liberty functions) and a cell census that
rejects anything outside the Liberty gate every netlist. `klt sta` in netlist mode then times
each netlist under one constraint set (10 ns virtual clock, 2 ns input and
output delays, 0.1 ns input transition, 6 fF output load, no wire-load model)
with per-pin switching activity from an Icarus zero-delay simulation of the
same 1000 seeded vectors (seed 1, `benchmark` writes `vectors.txt`), applied
through `constraints.power_activity_pins`. The energy window starts with the first
vector already applied: toggles cover the transitions between consecutive vectors,
not the change from all-zero inputs to the first one. Area is counts x Liberty `area`,
energy is `power_breakdown_mw.total` x vectors x clock period (mW·ns = pJ),
delay is the worst path's arrival minus its input delay.

Limits, identical on both legs: functional toggles only (no glitch activity),
pin capacitance only (no wires), and no sizing on the own leg (two cell
classes, one NAND drive). `python3 manifests/check_item8_digital_report.py`
recomputes every figure in the item 8 report from the record, and rejects a timing
report whose netlist, Liberty or request digest differs from the leg's own.

### Checking an add8 pair record

```
python3 flow/benchmark/run_benchmark.py --record flow/records/<id> --check
python3 flow/benchmark/run_benchmark.py --record flow/records/<id> --check --record-local
```

The check holds `vectors.txt` to the seed, each netlist to its recorded hash and
instance counts, `equiv.ys`/`equiv.log` to a successful proof, and `sta.request.json`
and `sta.json` to that netlist, Liberty hash and activity. It recomputes rows 10-12
and their ratios. A full check also re-hashes the RTL, both Liberty files and, where
recorded, the own view's LEF and sidecar, and takes cell areas from the Liberty;
`--record-local` reads none of those. The pair's record holds no artifact hash list and
no OpenROAD transcript, so power and path figures are only as good as the committed
`sta.json` and `activity.json`.

A record passes a full check only while the views it names are unchanged:
`20261231-9529e7c` and `20261231-b7c841a` now pass record-local only. Records from
before the own view's input hashes were recorded, or with the earlier proof script
(`20261228-39bba18`, `20261228-aa243f1`), do not pass either check.

## Configured comparisons (issues #518, #521)

`benchmark/run_benchmark.py --config` runs the same mapping, proof and timing
policy over any number of clockless combinational designs and any number of
named legs, so a port can compare its library with another PDK variant's
without editing the runner. The `add8` pair above is unchanged and still
supports the item 8 report; this mode is a second entry point sharing its
helpers.

```
PDK_ROOT=<dir> python3 flow/benchmark/run_benchmark.py --config flow/benchmark/configs/<config>.json --record flow/records/<new id>
python3 flow/benchmark/run_benchmark.py --record flow/records/<id> --check
python3 flow/benchmark/run_benchmark.py --record flow/records/<id> --check --record-local
```

Every design runs through every leg, each in its own work directory
(`<scratch>/<design>/<leg>/`) and record directory (`<record>/<design>/<leg>/`),
both named by the design's top module. A design is either an RTL path, whose file
stem is the top (`"rtl/mul4.v"`), or an object naming the RTL, the top module and
the reason the design is in the comparison:

```json
"designs": ["rtl/mul4.v",
            {"rtl": "rtl/arith.v", "top": "multi_out", "why": "two outputs, one a vector: each needs its own proof"}]
```

`top` must be a Verilog identifier the RTL declares, `why` one line; two designs
may not share a top. The rationale is published as the design's `why` in
`benchmark.json` and in `RECORD.md`, and the top names every script, directory and
record entry of the design: synthesis (`hierarchy -top`), the census read-back,
the miter, `link_design` and the record's own tree. Paths resolve against the
project root: the repository root for a configuration inside the repository, or
the configuration's own directory for one outside it, so another project runs a
pinned copy of this runner on its own checkout without editing it:

```
PDK_ROOT=<dir> python3 <pinned sg13g2-stdcells>/flow/benchmark/run_benchmark.py --config <port>/compare.json --record <port>/records/<id>
```

Here `<port>/compare.json` names the port's `rtl/`, `views/` and legs relative to
its own directory (absolute paths and `$VAR` expansions work as everywhere).
The PDK variant is resolved from `pdk.root` (default `$PDK_ROOT/<variant>`, else
klt's resolver) and its Liberty, cell LEF, technology LEF and
`synth_exclude.cells` are named relative to that directory; a leg naming
`library: "pdk"` uses them, a leg naming `liberty` (and `lef`) is a local library
whose paths are relative to the project root. When `pdk.commit` is set the
installed version stamp (the artifact store's `.pdk-store.json`, the fetched
release's `.fetched-version`, else klt's) must start with it, and an install
whose stamp cannot be read is refused; this is checked before any tool runs, so
nothing is published on a mismatch. `comparisons` lists
`[numerator, denominator]` leg pairs and `control` a leg paired with its repeat.
Records: [`records/20261228-cca350a`](records/20261228-cca350a/RECORD.md) (area,
delay and energy) and [`records/20261228-629d72c`](records/20261228-629d72c/RECORD.md)
(area and delay, written before energy).

Results of `20261228-cca350a`, ratios own / other (seed 1, 1000 vectors, 10 ns).
Both are **installed PDK Liberty** comparisons against the shipped
`sg13g2_stdcell` view, not the re-characterized baseline that
`spec/0001-target-specification.md` bounds in rows 10-12, so none is a verdict on
those rows:

| Design | Against | Area | Delay | Energy | Energy, own / other (pJ) |
|---|---|---|---|---|---|
| `mul4` | `pdk_general` | 1.0308x | 1.0738x | 1.0762x | 236.666056 / 219.904105 |
| `mul4` | `pdk_restricted` | 0.7778x | 0.9234x | 0.8930x | 236.666056 / 265.013132 |
| `boolmix` | `pdk_general` | 1.3481x | 0.9894x | 1.5122x | 105.878653 / 70.017568 |
| `boolmix` | `pdk_restricted` | 0.7778x | 0.9317x | 0.9032x | 105.878653 / 117.220334 |

`pdk_control` repeats `pdk_general` and reads 1.00x on all three for both designs.

Per leg the runner reads the Liberty and the LEF, selects the mapping set and
records it with every excluded cell and its reason in `selection.json`:
eligible are single-output combinational cells (no `ff`, `latch` or
`statetable` group) whose output `function` is a Boolean expression naming
every input pin and nothing else (so tri-state enables and tie cells drop out),
that are not matched by the leg's or the configuration's `exclude_patterns`
(regular expressions), not listed in `synth_exclude.cells`, on the leg's
`allowlist` when it names one, and -- in LEF area mode -- have a LEF macro of
positive `SIZE`. A cell with no macro is excluded (`no_lef_macro`), a macro
without a usable size too (`macro_without_size`); a leg left with nothing to map
with fails.

`area_mode` prices every cell for both ABC's genlib costs and every count x area
figure: `lef` (the default) takes macro width x height from the leg's LEF and
never reads the Liberty `area`, so a Liberty without `area` -- the SG13CMOS5L
port's -- compares like any other and a conflicting one cannot skew it;
`liberty` takes the Liberty `area` and excludes cells without one. Synthesis is
the shared policy: `synth -noabc`, then ABC's standard `&nf` script with the
10000 ps delay target over a genlib of the selected cells (cell area and Liberty
function, unit pin delay; no driving cell, load, buffering or sizing). A text
census rejects any instance outside the selected set and any logic left
unmapped (`assign` of an expression, `always`), Yosys reads the counts back,
and a Yosys miter + SAT proof against the design's RTL gates every netlist --
one proof per output port of the RTL, a vector port as a whole. The miter
exposes each output as `gold_<output>` and `gate_<output>`; each
`sat -prove gold_<output> gate_<output>` runs between a marker naming the output
in `equiv.log`, without `-verify`, so one run reports every output. The record
names every output's verdict; an unproven output fails the run naming it, with
its counterexample in the log, and nothing is published. A netlist that lacks
an output, or resizes one, cannot be mitred at all.

Energy is spec row 11's metric, total energy over seeded vectors. Each design gets
one `<design>/vectors.txt`: `vector_count` words of Python
`random.Random(seed).getrandbits` over the RTL's input ports concatenated in
declaration order, first port most significant. The configuration sets them as
`"stimulus": {"seed": 1, "vector_count": 1000}` (the defaults). Every leg applies
those vectors, in order, to its netlist in a zero-delay Icarus simulation
(`<leg>/tb.v`, one vector per cycle), which yields toggles per cycle and duty for
every instance pin (`<leg>/activity.json`). The timing session annotates each pin
with `set_power_activity` and runs `report_power` under the same virtual period
and output load (`<leg>/power.json`; the run fails unless OpenSTA reports exactly
that many annotated pins). `energy_pj` is total power (internal + switching +
leakage, mW) x vectors x period (ns), and every comparison records its
numerator / denominator `energy` ratio. The VCD is not kept.

Timing adds no clock pin: `openroad -no_init
-exit` reads the leg's Liberty, the technology and cell LEF and the netlist,
creates one virtual clock with no clock port, applies the same constraints on
every leg (`constraints`: 10 ns clock, 2 ns input and output delays, 0.1 ns
input transition, 6 fF output load) with no parasitics (pin capacitance only, no
wire load model, no estimation), and `report_checks -path_delay max -format
json` gives the worst path; the recorded delay is the arrival at the output port
minus the arrival at the input port, so the I/O delays are excluded, and it is
cross-checked against the slack. The inputs are copied beside the script and
named relatively: the containerised `openroad` sees only its invocation
directory and `$PDK_ROOT`, and the recorded `sta.tcl` names no host path.

`benchmark.json` (schema 4, `kind: comparison`) records the tool versions, the
settings, every input's sha256 (RTL, Liberty, LEF, `synth_exclude.cells`, the
configuration, which is copied to `config.json`) and every artifact's, plus per
design its rationale and per leg the eligible set, the exclusions, counts by
type, each type's area contribution, the total area, the proof verdict per
output (`equivalence.outputs`), the worst path, activity totals, power by component
and energy, the comparison ratios and the control. The control leg must reproduce
counts, area, delay and energy exactly (ratios 1.00); a mismatch fails the run and nothing is published, like
every other failure.

`--check` is read-only and runs no EDA tool: it re-hashes every input and
artifact against `benchmark.json`, then recomputes the selection, the genlib,
the counts from the netlist text, the areas from the LEF, the per-output
verdicts from the proof log (`equiv.ys` must be the miter of this netlist for
exactly the outputs the log proves, those must be all the miter's outputs and
every output the netlist declares, and the recorded verdicts must be the log's),
the delay from the saved timing JSON, the ratios and the control, and reports
every difference. For energy it regenerates the vectors and the testbench, checks
that the activity covers every instance pin and is what `sta.tcl` annotated, that
`power.json` and `sta.json` are the reports in `openroad.log`, that every toggle
count and duty is one the vector count can produce, and recomputes power, energy and the
energy ratios; a schema 4 record without that evidence fails. It does not
re-simulate, so it takes the toggle counts themselves as recorded (hashed).

Both modes hold the recorded PDK, RTL and leg inputs, allowlist and exclusion
patterns to `config.json` (a full check resolves the configured paths as the run
did; a record-local check compares their text, so for `$VAR` and absolute paths
only the trailing path components), and reject a symbolic link or a file name that leads outside the
record.

`--check --record-local` reads only the record directory, for a machine without
the PDK: it checks the configuration and artifact hashes and recomputes the same
figures, taking the selection and cell areas from the record (checked against its
own `selection.json`, genlib and function models). The RTL, Liberty, LEF and
`synth_exclude.cells` are not read, so it says nothing about whether they still
match; the output's `scope` says which check ran. The pytest stage of CI verifies
`20261228-629d72c` and `20261228-cca350a` this way.

A record of schema 3 (no energy) verifies without the energy checks, and one of
schema 2 (written before the per-output proofs,
like `20261228-629d72c`) verifies by its one aggregate proof per leg, as it was
written. A record from another project resolves its files against the directory
of the recorded configuration path. `manifests/tests/test_run_benchmark.py`
covers the parsers, the selection rules, the LEF-area independence from Liberty
`area`, the commit pin, the control and census failures, the design metadata,
the per-output verdicts and their failure case (with a real Yosys when one is
installed), the other-project path resolution, and `--check` on an intact
record, a changed input, a changed artifact, an edited figure, edited
per-output evidence and a proof that covers fewer outputs than the netlist; the
stimulus with default and other settings, energy arithmetic, an unequal-energy
control, missing or inconsistent energy evidence, activity counted from a real
simulation (with Icarus, when installed), and the two committed records with
edited copies of the newer one.

Limits: pre-route synthesis figures under one constraint set (no wires, no
sizing), so the ratios compare libraries under the flow, not placements; the
delay excludes the I/O delays and is not a clock period. Energy counts functional
toggles only (no glitches), pin capacitance only, and the power of cell instances:
charging a net driven directly by an input port is not included.
