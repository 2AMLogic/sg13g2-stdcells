# Tie-checked ERC re-run (issue #173; T1 digital item 11)

Append-only: this record re-mints the full `flow/run.sh` baseline on
`9b914d4` with the stock cells' well and substrate taps declared in
`flow/erc-spec.json` `ties[]`, and edits no earlier record. Produced by
`flow/run.sh` on `9b914d4`, stock `sg13g2_stdcell`, klt
`0.10.1.dev15+gc883ff3fa255`, KLayout 0.30.13, IHP-Open-PDK
`fetched:0.3.0` (`PDK_ROOT=~/share/pdk`). No ETH Zurich / EZ130 figure
appears here, and this is not a result for this library's own cells.

## Why this record exists

Every earlier record's `erc.json` reports `erc_status: clean` with zero
findings, yet carries `erc.missing_tie:[]` in `erc_coverage.inapplicable`
under reason `no_ties_declared` -- with `missing_tie_checked` false on the
three later records and absent on `../20261104-df96543/` -- and
`erc.supply_short` inapplicable as well. The tie rule was never computed, so
that zero was vacuous, and `klt signoff` rendered the item
`[UNMET] T1 #11 [digital] reason: supply_spec_incomplete`.

The stock `sg13g2_stdcell` has no separate tap cells (`power.tapless: true`,
`power.tapcell_master: null`): each cell carries its own n-well and
substrate taps. `flow/erc-spec.json` now declares them, so `klt erc`
computes `erc.missing_tie` over the four n-wells the routed `add8` draws (the
four `kind: "well"` bodies beside `vsubs` in `provenance.substrate_bodies`)
and over the substrate outside them:

| Tie | Well region | Tap (on `tap_layer` 1/0) | Rail |
|---|---|---|---|
| `nwell_tap` | drawn n-well 31/0 | minus psd 14/0 (`tap_excludes`) | VDD, `connect_to: Metal1` |
| `substrate_tap` | every n-well's complement (`well_layer: null`, `well_complement_of: ["31/0"]`) | intersected with psd 14/0 (`tap_requires`) | VSS, `connect_to: Metal1` |

The n-well tap is declared by exclusion rather than as the analog spec's
`tap_requires: ["7/0"]` form because the stock GDS draws no nsd 7/0 at all
(`klt layers` on `add8.routed.gds` lists 27 layer/datatype pairs; 14/0 and
31/0 are there, 7/0 is not): `activ` intersected with 7/0 is empty inside
every well, and that form reports four `erc.missing_tie` findings on
`nwell_tap`/VDD.

## ERC results (quoted from `erc.json`)

| Field | Value |
|---|---|
| `erc_status` / `erc_finding_count` / `ties_disclosure` | `clean` / 0 / `null` |
| `erc_coverage.missing_tie_checked` | `true` |
| `erc_coverage.checked[]` (ties) | `erc.missing_tie:["nwell_tap"]`, `erc.missing_tie:["substrate_tap"]` |
| `erc_coverage.checked[]` (supplies) | `erc.net_connectivity:["VDD"]`, `erc.net_connectivity:["VSS"]`, `erc.supply_short`, `erc.supply_short.substrate` |
| `erc_coverage.skipped` / `inapplicable` / `unknown` | `[]` / `[]` / `[]` |
| `erc_coverage.checked_by_assertion` | `[]` |
| `erc_coverage.checked_by_well_assertion` | `erc.missing_tie:["substrate_tap"]` |
| `nets[]` VDD, VSS | `matched_islands: 1`, `expected_islands: 1` each |
| `status` (exit 4) | `not_checked` |

Two of those rows need saying plainly. `checked_by_well_assertion` names the
substrate tie because its region is derived (`well_complement_of`): the
native p-substrate has no drawn tub layer to name, so the well side rests on
that derivation, the same classification `layout/erc/*.json` carries for the
analog partition. Top-level `status: not_checked` is the antenna verdict: the
run passes no `--pdk`, so no antenna limit table is selected; T1 item 11
grades the connectivity rules, not that status.

Negative controls, each run by hand against this record's `add8.routed.gds`
and not committed (the spec variants are one `jq` edit away from
`erc-spec.json`):

| Spec variant | Result |
|---|---|
| `nwell_tap.net: "VSS"` | `violations`, 4 x `erc.missing_tie` on `nwell_tap`/VSS (exit 3) |
| `substrate_tap.net: "VDD"` | `violations`, 1 x `erc.missing_tie` on `substrate_tap`/VDD (exit 3) |
| `nwell_tap.tap_requires: ["7/0"]` (no `tap_excludes`) | `violations`, 4 x `erc.missing_tie` on `nwell_tap`/VDD (exit 3) |
| `ties` removed | `clean`, 0 findings, `missing_tie_checked: false`, `erc.missing_tie:[]` and `erc.supply_short` inapplicable -- the earlier records' state |

## Why the record carries its own `erc-spec.json`

`klt erc` echoes the spec path as given, `"spec": "erc-spec.json"`, relative
to `flow/`. `klt signoff` resolves that against the ERC report's own
directory first and then the grading process's cwd (the repository root), so
a record without the spec beside `erc.json` grades
`[UNMET] T1 #11 [digital] reason: supply_spec_incomplete` even with the ties
declared and checked. That was reproduced on this build before the re-run:
the tie-checked ERC of the `../20261124-32b1130/` geometry graded `unmet`
with no spec beside the report and `met` with one beside it.

`flow/run.sh` now copies the spec into the record. The copy's sha256
`096839a3d91ab279add74a09d729f613797fbef9a6e446605a3ee544b6718c47` equals
`erc.json` `provenance.spec.content_hash`, so the grader re-hashes the
document and grades the declarations this run actually checked.

## The rest of the baseline (re-run unchanged)

| Artifact | Role |
|---|---|
| `erc-spec.json` | The ERC spec this record ran (`flow/erc-spec.json` at `9b914d4`), copied in |
| `synthesize.json`, `add8_synth.v` | `klt synthesize` (`request-synth.json`), Yosys on `rtl/add8.v` |
| `place-and-route.json`, `add8.routed.gds`, `add8.routed.v` | `klt place-and-route` (`request-par.json`, `power.preset: sg13g2`) to `target_stage: route` |
| `extract.json`, `lvs.json` | `klt extract` / `klt lvs` (`request-lvs.json`, gate-level-verilog reference) |
| `erc.json`, `drc.json` | `klt erc` (above) / `klt drc` on the routed GDS |
| `add8.routed.def`, `sta.json` | `klt sta` (`request-sta.json`) on the committed DEF copy |
| `functional-verification.json` | `klt functional-verification` (`../verification/request-fv.json`): the exhaustive `verification/test_add8.py` bench (2^17 cases) on Icarus / cocotb |

What is identical to `../20261124-32b1130/`, and what is not:

- `add8.routed.gds` sha256
  `3a3336d6ce0bf0383fad65c3ad885f68a3cbbd83fde0971721a5daea61f2f1fd`:
  byte-identical to `../20261107-a1a4ec6/`, `../20261121-be3a384/` and
  `../20261124-32b1130/` (same seed and request, deterministic P&R), and
  equal to `erc.json` `provenance.input.content_hash`.
- `add8.routed.def` sha256
  `3c692108ddda21013a3e4c69cc219b41516a7367c000a79601f2825de7d7aa68`:
  byte-identical to `../20261124-32b1130/`, and equal to this record's
  `sta.json` `provenance.input.content_hash`.
- `add8.routed.v` is byte-identical. `add8_synth.v` differs in the Yosys
  banner line only (compiler string `Clang ... 18.1.3` to `GNU ... 13.3.0`).
- The FV report's `provenance.input.content_hash`
  (`sha256:634aa17455f198c207f1e8a6492fdb601dfba8c54016f4905e9ea6131a53e139`)
  is `rtl/add8.v`, the `1.digital` synthesize pin.

STA (`corners[]`, constraint set `clk` 10.0 ns, 2.0 ns input/output delays):

| Corner | timing_status | setup WNS (ns) | hold WNS (ns) | fmax (MHz) |
|---|---|---|---|---|
| `typ_1p20V_25C` (TT) | constrained | 4.91372 | 4.03743 | 196.607 |
| `fast_1p32V_m40C` (FF) | constrained | 5.28513 | 4.02772 | 212.095 |
| `slow_1p08V_125C` (SS) | constrained | 4.3047 | 4.05772 | 175.583 |

Corner for corner the same as `../20261124-32b1130/` and
`../20261121-be3a384/`.

P&R power (`place-and-route.json` `power`): `pdn: true`,
`global_connect: true`, `tapless: true`, straps on Metal1, TopMetal1 and
TopMetal2; 166 components placed, 0 tapcells, 0 endcaps, 127 fillers; VDD
and VSS each 4 followpin segments, 23 stripe segments, 21 vias. LVS:
`status: match`, `power_connectivity.status: match` over `VDD`, `VSS`. DRC:
`clean`, 0 violations, with the deck's coverage limits unchanged in kind (9
layers in the stream without rules, 8 rules skipped, 60 checked).

## Gates

`flow/run.sh` ends in `flow/check-evidence.sh` (six-argument form); all five
gates hold on this record. Gate 3 (0 ERC findings, one island per supply)
passed on the earlier records too: it does not read `erc_coverage`, which is
why the tie entries above were checked by hand and are quoted here.

## Reproduce

`PDK_ROOT=<dir containing ihp-sg13g2> flow/run.sh` mints a new record under a
new `<date>-<sha>`. The ERC half alone:

```sh
klt erc flow/records/20261203-9b914d4/add8.routed.gds \
  flow/records/20261203-9b914d4/erc-spec.json --top add8 --deck sg13g2 --format json
```
