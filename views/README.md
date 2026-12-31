# views

Generated Liberty views, one per library and characterization corner. The view name is
derived from the corner's supply/temperature pairing in
`sim.harness.corners.CHAR_CORNER_PVT` (`sim.characterize.request.library_view_name`):
`sg13g2_stdcells_<corner>_<supply>v_<temp>c`, with negative temperatures
spelling `m` for minus — so TT/1.20 V/25 C is `sg13g2_stdcells_tt_1p20v_25c.lib`
and FF/1.32 V/-40 C is `sg13g2_stdcells_ff_1p32v_m40c.lib`.

## LEF: `sg13g2_stdcells.lef`

One LEF abstract per configured cell, generated from
`layout/example_config.json` and the committed production GDS in `layout/gds/`
by `layout/gen_abstracts.py`. Do not edit it by hand; regenerate (this also
applies the Liberty areas of the next section):

```
python3 layout/gen_abstracts.py --config layout/example_config.json           # write views/sg13g2_stdcells.lef, apply areas
python3 layout/gen_abstracts.py --config layout/example_config.json --check   # freshness (CI's `views` stage)
```

The file holds one `SITE` (`CoreSite`, the config's gate pitch by its row
height, 0.42 × 3.36 um) and one `MACRO` per cell. Everything in a `MACRO` is
read from the cell's GDS, so a newly configured cell needs no generator change
once its GDS exists: `SIZE` is the supply rails' common span (the rails run the
full cell width and are centred on the row edges), `SYMMETRY X Y` follows from
that, and each `PIN` port is the drawn Metal1 of the net the GDS labels with
the pin's name — attributed through the conductor stack Metal1 / Cont / GatPoly,
so a gate's pads are one net although only one pad carries the label, while a
Metal1 crossing over poly is not a contact. Pin names, directions and uses come
from the config (`inputs`, `outputs`, `process.vdd_net` / `vss_net`). Metal1
no label touches is internal wiring (the `nand2`'s series-stack node) and is
the macro's `OBS`. Before writing or comparing anything, the generator checks
the abstract against the stream it came from: every port covered by its own
net's Metal1, every obstruction on drawn Metal1 and clear of every port, and
the two together accounting for all of the cell's Metal1.

OpenROAD reads the file together with the PDK's `sg13g2_tech.lef`; the two
never load side by side with the stock `sg13g2_stdcell.lef`, whose macros carry
the same names. Pin access on this geometry is recorded by
[`flow/lef-smoke/run.sh`](../flow/lef-smoke/run.sh) (issue #510):
[`records/20261228-c4e1012`](../flow/records/20261228-c4e1012/RECORD.md) places
and detail-routes every shipped cell's signal pins on the 0.42 um track setup
with no inaccessible pin, unrouted net or router violation. That is a
pin-access check, not a foundry DRC signoff.

## Liberty: `sg13g2_stdcells_tt_1p20v_25c.lib`

NLDM Liberty at TT / 1.20 V / 25 C for the cells in `layout/example_config.json`
(spec row 9), emitted by `klt characterize`. Do not edit it by hand; regenerate:

```
python3 -m sim.characterize --pdk-dir <ihp-sg13g2 dir>
python3 layout/gen_abstracts.py --config layout/example_config.json
```

The first command regenerates each cell's SPICE with `design/gen_netlists.py` from the
same config, runs one `cells`-form `klt characterize` request (a single corner,
so it runs locally), rewrites the `.lib` and its `.lib.provenance` sidecar
(klt version, repo commit, corner, config path and SHA-256, the IHP-Open-PDK
commit the `--pdk-dir` checkout was at, evidence record id), and appends a
record under `sim/characterize/records/`. Combinational arcs only. It writes
no `area`. The `--pdk-dir` must be a clean IHP-Open-PDK git checkout — the run
refuses otherwise, and how to make one at the pinned commit is in the root
README ("Reproducing the characterization").

For a run on the batch fleet (`--backend batch`), add
`--work-dir <directory outside the repository>`. The directory is kept, and
repeating the command with it resumes the run: cells already simulated are not
submitted again when a launch is refused for lack of capacity.

The second command re-applies the placement areas: `klt characterize` has just
rewritten the view, so run it after every characterization (for another corner,
add `--lib views/<that view>.lib`). Each cell carries exactly one `area`, in
um^2, equal to its LEF `SIZE` width × height — the placement outline, not the
full drawn bounding box, which includes the rail and well overhangs. It is the
first attribute of the cell group, and removing those generated lines
reproduces `klt characterize`'s output byte for byte: the timing tables are
untouched. `python3 -m sim.characterize.check_library` checks the view against
its sidecar and does not look at `area`; `layout/gen_abstracts.py --check` is
what pins it.

| Cell | Placement size (um) | Area (um^2) |
| --- | --- | ---: |
| `sg13g2_inv_1` | 1.26 × 3.36 | 4.2336 |
| `sg13g2_inv_2` | 1.68 × 3.36 | 5.6448 |
| `sg13g2_inv_4` | 2.52 × 3.36 | 8.4672 |
| `sg13g2_nand2_1` | 1.68 × 3.36 | 5.6448 |

This view keeps the historical 2 ns settling window (`20261214-054421-c0c15e3.md`):
the item 5 and LEF pin-access records pin its bytes. The benchmark's own leg
uses [`sg13g2_stdcells_add8_own_tt_1p20v_25c.lib`](sg13g2_stdcells_add8_own_tt_1p20v_25c.lib),
the same four cells under the request's shared 3 ns window
(`20261228-084638-2de5e05.md`, with placement areas applied), so both
benchmark legs come from klt `0.10.4.dev57+gc10ca4b5f898` at IHP-Open-PDK `5cccb161`.

## FF and SS views

[`sg13g2_stdcells_ff_1p32v_m40c.lib`](sg13g2_stdcells_ff_1p32v_m40c.lib)
(FF / 1.32 V / -40 C) and
[`sg13g2_stdcells_ss_1p08v_125c.lib`](sg13g2_stdcells_ss_1p08v_125c.lib)
(SS / 1.08 V / 125 C) are spec row 9's stretch corners (issue #544), for the
same four cells from schematic SPICE. Each has a sidecar and a record
(`20261229-225052-edfd20b.md` for FF, `20261229-212611-edfd20b.md` for SS),
made with klt `0.10.4.dev57+gc10ca4b5f898` at IHP-Open-PDK `5cccb161`. One
corner per invocation, on the batch fleet:

```
uvx --from "git+https://github.com/2AMLogic/klayout-tools@c10ca4b5f898b7099cb84bd788d2a25292dce632" \
  python3 -m sim.characterize --corner ff --backend batch \
  --pdk-dir <IHP-Open-PDK>/ihp-sg13g2 --work-dir <directory outside the repository>
python3 layout/gen_abstracts.py --config layout/example_config.json --lib views/sg13g2_stdcells_ff_1p32v_m40c.lib
```

Commit one corner's files before running the other, or its stamp reads
`(dirty)`.

Both have the same cells, arcs, tables, table axes and placement areas as the TT
view. The one difference in method is the settling window: 3 ns, against the
2 ns of `sg13g2_stdcells_tt_1p20v_25c.lib`. So
[`corner_comparison.md`](../sim/characterize/corner_comparison.md) compares them
with the 3 ns TT view, `sg13g2_stdcells_add8_own_tt_1p20v_25c.lib`. Over 250
delay points it lists no exception: SS is slower than TT and FF is faster at
every point. CI's `views` stage checks both views, their areas and that the
report is current.

## Extended add8 view

[`sg13g2_stdcells_add8_ext_tt_1p20v_25c.lib`](sg13g2_stdcells_add8_ext_tt_1p20v_25c.lib)
and `sg13g2_stdcells_add8_ext.lef` are a benchmark-only pair (issue #540): the
four cells of the `add8_own` view, byte for byte, plus `nor2_1`, `a21oi_1` and
`o21ai_1` from `layout/folded/`. The sidecar names, per cell, the netlist the
tables came from, the layout config and the GDS hash that give its area.

- **Mixed netlists.** The four shipped cells were characterized from schematic
  SPICE; the three added ones from `klt extract --parasitics` netlists of their
  layouts (`sim/characterize/add8_ext/`), with the extracted substrate net
  hard-tied to ground (`--substrate-tie-ohms 0`, a 1 mohm resistor to node 0).
- **Mixed drawing settings.** The shipped cells use a 0.42 um gate pitch, the
  folded ones 0.58 um, and the folded widths are not multiples of 0.42 um. The
  pair supports post-synthesis mapping and timing. It does not show the cells
  place in one row.

```
PDK_ROOT=<root> python3 -m sim.characterize.add8_ext extract
python3 -m sim.characterize.add8_ext characterize --pdk-dir <IHP-Open-PDK>/ihp-sg13g2  # batch fleet
python3 -m sim.characterize.add8_ext check   # tool-free
```

`characterize` needs the klt revision and PDK commit of the four-cell view, and
records any difference in the sidecar's `differs_from_base`.
Its record holds the sha256 of each simulated netlist and of the raw Liberty;
`merge` and `check` refuse files that do not match them, so a re-extraction needs
a new `characterize` run (`--supersedes` states in its record what it replaces
and why).

The view cites `20261231-015024-bd7db86`, characterized with klt `c10ca4b5f898`,
ngspice-47 and IHP-Open-PDK `5cccb161` from netlists extracted by klt
`f8010b904faa`. The record holds the sha256 of each netlist, GDS and the raw
Liberty. `extract` reproduces the committed netlists with that klt revision
(`uvx --from "git+https://github.com/2AMLogic/klayout-tools@f8010b904faa"`);
another revision may extract different parasitics.

**The substrate tie.** Every test instance of a cell sits in one characterization
deck and they share the netlist's global substrate net. `check`, `merge` and
`characterize` refuse a netlist that ties it to ground through more than 1 ohm.

**Superseded: the floating-substrate view (issue #562).** Until `20261231-015024-bd7db86`,
the netlists tied that net through 1e12 ohm. `20261229-053510-676139b` and the two
records it had itself superseded (`20261229-034153-2256ac5`, whose merge step failed,
and `20261229-035242-3733dd9`, which lacks input hashes) measured those netlists.
The benchmark records that used the resulting Liberty (sha256 `6f0cb7a4…`),
`flow/records/20261229-db80fc9` and `20261229-f7a180f`, are historical; the
benchmark on the grounded view is
[`flow/records/20261231-03f1c74`](../flow/records/20261231-03f1c74/RECORD.md). Grounding the
substrate changed delay and transition tables by at most about 1.3%, internal power
tables by at most about 6%, and reduced the reported average cell leakage of
`a21oi_1` from 722 to 124 pW and of `o21ai_1` from 1162 to 120 pW (`nor2_1`:
86.6 to 86.7 pW). The exact files those records pin are in git at commit
`fc62db8`, for example:

```
git show fc62db8:views/sg13g2_stdcells_add8_ext_tt_1p20v_25c.lib
git show fc62db8:sim/characterize/add8_ext/sg13g2_nor2_1.spice
```

## All-extracted add8 view

[`sg13g2_stdcells_add8_tie_tt_1p20v_25c.lib`](sg13g2_stdcells_add8_tie_tt_1p20v_25c.lib)
and `sg13g2_stdcells_add8_tie.lef` are a benchmark-only pair (issue #546): the
17 tie-column cells (issue #564): `inv_1`, `inv_2`, `inv_4`, `nor2_1`, `a21oi_1`
and `o21ai_1` from `layout/tie/`; `nand2_1` from `layout/pilot/abuttable/`;
`nand2_2`, `nand3_1`, `nand4_1`, `nor2_2`, `a22oi_1`, `and2_1`, `or2_1`, `or2_2`
and `buf_1` from `layout/tie-maze/`; and `nor3_1` from `layout/tie-closure/`
only (the `layout/tie-maze/` drawing of it is not used).
Every table comes from a `klt extract --parasitics` netlist
(`sim/characterize/add8_tie/`) of a layout drawn at a 580 nm gate pitch. One
`klt characterize` request measures all 17, and no other view is merged in.
The sidecar names, per cell, the netlist, the layout config, the GDS hash and
the gate pitch; the record it cites holds the same, with the sha256 of the raw
Liberty. The Liberty is that output plus one `area` line per cell.

- **Not a spec verdict.** The baseline view is from schematic netlists, so a
  ratio of this view to it does not pass or fail spec 0001 rows 10-12.
- **Not a placement claim.** The LEF's SITE is the cells' 0.42 um width step,
  not their 580 nm gate pitch, and the pair supports post-synthesis mapping and
  timing only.
- **Extraction** is lumped RC at the nominal parasitic corner, for each cell
  alone: no neighbours and no routing between cells.

```
PDK_ROOT=<root> python3 -m sim.characterize.add8_tie extract
python3 -m sim.characterize.add8_tie characterize --pdk-dir <IHP-Open-PDK>/ihp-sg13g2  # batch fleet
python3 -m sim.characterize.add8_tie check   # tool-free
```

klt puts every grid point, leakage state and pin probe of a cell in one deck.
The extractions declare a global substrate node with only 1 TOhm to ground, so
those instances would couple through it. The simulated netlists
(`sim/characterize/add8_tie/bench/`) are the extractions plus one 0 V source on
that node, an ideal substrate tie. Replaying the `nand2_1` deck with ngspice-47
at TT gives, for A=B=0 leakage current, 467.944 pA floating, 29.972 pA grounded
and 29.9715 pA grounded with that state simulated alone; the first rise delay is
the same grounded or alone (27.4659 ps).

The view cites
[`20261231-064413-47b3888`](../sim/characterize/records/20261231-064413-47b3888.md),
characterized with klt `c10ca4b5f898`, ngspice-47 and IHP-Open-PDK `5cccb161` from
netlists extracted by klt `0710e2eb06af`. Its benchmark record is
`flow/records/20261231-dea9f30` (`flow/README.md`). Own/baseline there: area
2.0661x, energy 1.5072x, delay 0.9337x (comparisons only, not spec verdicts).

**Earlier records.** `20261231-013907-cfcfe2e` characterized seven of these cells
and backs the benchmark record `flow/records/20261231-b7c841a`; both stay as
history, and the view files they pin are in git at commit `8f44e68`. It had
superseded `20261231-003029-b3b61ce` and `20261229-155841-e972adf`, which were
measured with the substrate floating. For each cell,
`sim/characterize/add8_tie/jobs/<cell>/` holds the simulated testbench, the
worker's report (with the hash of the included cell netlist) and the batch
receipt. The record holds their hashes; `check` refuses files that do not match
them or the committed bench netlist, a batch receipt for another job or netlist, and
record tables that are not the Liberty's. `characterize` runs on the batch fleet
only, and publishes nothing unless this attempt's output holds all three files
for all 17 cells.

`characterize` needs the klt revision and PDK commit of the baseline view. It
refuses cells at more than one gate pitch, and netlists that are not the
parasitic extraction of the committed GDS.

## Matched add8 baseline

[`sg13g2_stdcell_add8_baseline_tt_1p20v_25c.lib`](sg13g2_stdcell_add8_baseline_tt_1p20v_25c.lib)
is a restricted TT view of the PDK cells for the benchmark in
[spec 0001](../spec/0001-target-specification.md). It covers the 12 types in
the original `add8` maps, `sg13g2_inv_1` for ABC inversion and `sg13g2_buf_4`
for the default driver. ABC failed without the inverter in a trial with the
PDK tables. This restriction limits the mapper's choices.

The [config](../sim/characterize/baseline.json) pins the signal pins,
functions and areas from the PDK's `sg13g2_stdcell_typ_1p20V_25C.lib`.
The runner verifies them against that file before characterizing the
shared schematic `sg13g2_stdcell.spice` with the same models, options and
5×5 grid as the four-cell request. The [sidecar](sg13g2_stdcell_add8_baseline_tt_1p20v_25c.lib.provenance)
names the [append-only record](../sim/characterize/records/20261225-182208-26ff124.md). It includes
the mapped counts and a separate comparison with PDK delays at 0.1 ns and
1 fF. Only the re-characterized view supplies the benchmark baseline.

From the repository root, use the [pinned checkout](../README.md#reproducing-the-characterization)
and the same klt revision as the four-cell view. The default backend for
`--baseline` is batch. Set `PDK_ROOT` to the parent of `ihp-sg13g2` and
configure the klt batch fleet. For the single TT run on a host with the
compiled PSP103 model, `--backend local` uses that checkout directly.
Both paths need Yosys with ABC for synthesis and equivalence.

```sh
python3 -m sim.characterize --baseline --pdk-dir "$PDK_ROOT/ihp-sg13g2"
python3 -m sim.characterize.check_library --baseline
```

The runner uses [the flow request](../flow/request-synth.json) with an
isolated `--pdk-root` containing only a link to the staged view under its
own corner name. It runs `klt synthesize --verify-equivalence` and checks
the reported Liberty digest, all mapped types and the equivalence verdict before
publishing. The 10 ns target, `sg13g2_buf_4` driver and 6 fF load describe
this mapping check. The paired benchmark ([flow](../flow/README.md#add8-benchmark-issue-286),
[record `20261228-bbebfb5`](../flow/records/20261228-bbebfb5/RECORD.md)) times
both legs under identical OpenROAD constraints; the four-cell view is measured
with this view's klt revision. Record `20261228-050327-2f392aa.md` is not used:
its source commit is not retrievable.
