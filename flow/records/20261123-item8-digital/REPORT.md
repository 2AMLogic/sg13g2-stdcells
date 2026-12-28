# T1 item 8 [digital]: add8 baseline characterization report (issue #177)

Aggregates numbers already recorded under `flow/records/`; it measures nothing
new and edits no record. The rows 10-12 section below compares this library's
own cells with a re-characterized `sg13g2_stdcell` baseline; the later
"Baseline numbers" and per-corner tables are the **stock `sg13g2_stdcell`**
only and are not results for this library. No ETH Zurich / EZ130 figure appears
here.

## Spec rows 10-12: owned, measured against the re-characterized baseline

Rows 10 (benchmark cell area vs `sg13g2_stdcell`), 11 (benchmark energy) and
12 (benchmark clock period) of `spec/0001-target-specification.md` are ratios
of this library's cells against the baseline. The paired post-synthesis
measurement is record [`flow/records/20261228-bbebfb5`](../20261228-bbebfb5/RECORD.md)
(issue #286), produced by `flow/benchmark/run_benchmark.py`; `benchmark.json`
there is the machine-readable source of every figure below and
`python3 manifests/check_item8_digital_report.py` recomputes each one from
it. **Rows 10 and 11 miss their target; row 12 meets it.** No bound is
restated or changed.

**Benchmark basis** (`spec/0001-target-specification.md`, items 1-5):
- **Baseline Liberty (item 1):** `views/sg13g2_stdcell_add8_baseline_tt_1p20v_25c.lib`
  (sha256 `21bc1dbc86663a20…`), the 14-cell `sg13g2_stdcell` view
  re-characterized through `klt characterize` at TT / 1.20 V / 25 C
  (record `sim/characterize/records/20261225-182208-26ff124.md`). **Own
  Liberty:** `views/sg13g2_stdcells_add8_own_tt_1p20v_25c.lib` (sha256
  `bad84cd82ccde33a…`), the four cells re-characterized the same way
  (record `sim/characterize/records/20261228-084638-2de5e05.md`). Both views
  come from klt `0.10.4.dev57+gc10ca4b5f898`,
  IHP-Open-PDK `5cccb161`, simulator `ngspice-47`, the same 5×5 slew/load grid and
  the same 3 ns settling window, from the generated schematic-level SPICE
  (`design/gen_netlists.py`) and the PDK's `sg13g2_stdcell.spice` respectively.
- **Flow (item 2):** Yosys 0.67+post / ABC 1.01 and OpenROAD 26Q3-1510 through
  `klt sta`, same `rtl/add8.v` (sha256 `634aa17455f198c2…`), post-synthesis,
  no placement or routing on either leg. Both legs run the same synthesis
  script and drive/load policy: `synth -noabc`, then ABC's standard `&nf` script
  with a 10000 ps delay target over a genlib generated from the leg's own
  Liberty (cell area and function, unit pin delay), with no driving cell, no
  output load and no buffering or sizing. Neither leg is liberty-mapped, because
  ABC's `read_lib` refuses the own view (fewer than three cell classes). The
  effective genlib, script and log are kept per leg. Yosys proved each mapped
  netlist equivalent to the RTL (miter + SAT, cells expanded to their Liberty
  functions) and every instantiated cell is defined in its leg's Liberty.
  This record supersedes [`20261228-aa243f1`](../20261228-aa243f1/RECORD.md),
  whose baseline view names a source commit that is not retrievable, and
  [`20261228-39bba18`](../20261228-39bba18/RECORD.md), whose two legs were
  mapped under different drive/load and sizing settings.
- **Layout DRC qualification:** the measurement is post-synthesis and reads no
  layout geometry, so it carries no DRC claim for the own cells. The DRC state
  of the shipped layouts is the one `STATUS.md` records; the maximal-deck
  work (issue #494) is separate and keeps those layouts byte-identical.
- **Row 12 (item 3):** worst input-to-output path under a 10 ns virtual
  clock with 2 ns input and 2 ns output delays, a
  0.1 ns input transition and a 6 fF output load, at TT, on both legs.
  The delay is the arrival minus the input delay along the reported path.
- **Row 11 (item 4):** energy over 1000 ordered seeded vectors (seed
  1, `a`, `b`, `cin`, one per 10 ns cycle, window
  10000 ns) at the same virtual-clock period as row 12, with the same
  power-report tool (`klt sta`, OpenSTA `report_power`) on both legs. The
  activity is the per-pin toggle count and duty of a zero-delay gate-level
  simulation of each mapped netlist over those vectors (Icarus, cells as their
  Liberty functions), annotated through `constraints.power_activity_pins`
  (`power_basis.activity_source: "pins"`). Energy = `power_breakdown_mw.total`
  × vector count × clock period, in pJ (mW·ns). Functional toggles only: no
  glitch activity and no wire capacitance (netlist mode, no wire-load model).

| Row | Quantity (TT) | Own | Re-characterized baseline | Own / baseline | Target | Verdict |
|---|---|---|---|---|---|---|
| 10 | Mapped cell area, um2 (instances) | 495.3312 (97) | 411.8688 (39) | 1.2026x | <= 1.00x | miss |
| 11 | Energy over 1000 vectors, pJ | 219.647 | 155.32 | 1.4142x | <= 1.00x | miss |
| 12 | Worst input-to-output data-path delay, ns | 1.041045 | 0.97075 | 1.0724x | <= 1.10x | met |

Per-leg detail (both legs: no `max_capacitance` or `max_transition` violation):

| Leg | Mapped cells | Area check: counts x Liberty `area`, um2 | Power, mW (internal / switching / leakage) | Worst path |
|---|---|---|---|---|
| own | sg13g2_inv_1 x37, sg13g2_nand2_1 x60 | 156.6432 + 338.688 = 495.3312 | 0.0219647 (0.00941263 / 0.012545 / 7.01878e-06) | `b[0]` -> `sum[7]`, 21 cell outputs, slack 4.95896 ns |
| baseline | 12 cell types, 39 instances | 411.8688 | 0.015532 (0.00831648 / 0.00721031 / 5.17672e-06) | `a[0]` -> `sum[7]`, 9 cell outputs, slack 5.02925 ns |

**Reading the result.** The own library has two functional classes (an
inverter and a 2-input NAND), so the mapper builds every XOR and carry from
NAND2 and inverter pairs: 97 cells against the baseline's 39, and 1.20× the
area even though each own cell is smaller than its baseline counterpart
(`sg13g2_inv_1` 4.2336 vs 5.4432 um2, `sg13g2_nand2_1` 5.6448 vs 7.2576 um2).
Energy scales with instance count and toggles (117519 vs 59918 pin toggles)
and misses by the most. The own path has 21 cell outputs against the baseline's
9, and its delay is 1.0724x the baseline's, inside row 12's one-sided bound.
These are results for this mapping. The measurement does not separate how much
of the delay comes from the cell selection and how much from the individual arc
delays, and own arcs are not all as fast as their counterparts: at 0.1 ns input
slew and 0.01 pF load the `sg13g2_inv_1` output-rise delay is 0.0912005 ns in
the own Liberty and 0.0798355 ns in the baseline's. Rows 10-12 stay as measured, and no cell was
tuned to move a ratio.

**The PDK-shipped tables below are NOT the ratio denominator.** Benchmark
basis item 1 makes the denominator `sg13g2_stdcell` *re-characterized
through the same `klt characterize` flow*; the tables below instead rest on
the **PDK-shipped** `sg13g2_stdcell` Liberty (deck
`sg13g2_stdcell__typ_1p20V_25C`, `released: false`; PDK `ihp-sg13g2`
`fetched:0.3.0`, resolved from `PDK_ROOT`), which basis item 1 allows to be
reported only "labelled separately". Do not divide this library's numbers by
these figures to claim rows 10-12.

## Baseline numbers (stock `sg13g2_stdcell`, design `add8`)

| Quantity (Benchmark basis item) | Value | Source file | JSON field |
|---|---|---|---|
| Post-synthesis cell area (row 10) | 411.8688 um2 | `flow/records/20261104-df96543/synthesize.json` | `area_um2` |
| Liberty leakage sum (context) | 5.351730900000001 nW | `flow/records/20261104-df96543/synthesize.json` | `leakage_power_nw` |
| ABC critical-path delay, typ corner (row 12 basis 3, synthesis estimate) | 1048.49 ps | `flow/records/20261104-df96543/synthesize.json` | `timing.critical_path_ps` |
| Routed die area (post-layout, labelled separately) | 1674.45 um2 | `flow/records/20261121-be3a384/place-and-route.json` | `die_area_um2` |
| Routed core area (post-layout, labelled separately) | 850.954 um2 | `flow/records/20261121-be3a384/place-and-route.json` | `core_area_um2` |

Area is post-synthesis for row 10, as Benchmark basis item 2 requires; die and
core are post-layout, taps and fill not separately counted.

## Per-corner timing and power (`klt sta`, routed DEF, `flow/records/20261121-be3a384/sta.json`)

Constraint: 10.0 ns virtual `clk`, 2.0 ns input and output delay. The design is
combinational, so Fmax is derived from the worst in-to-out path under that
constraint, not a register-to-register period. No SPEF was supplied, so wire RC
is LEF-capacitance-only (optimistic relative to a post-route estimate;
`spef_annotation` is `null` at all three corners). Power is the engine-default
activity proxy (`power_basis`: `activity_source: engine_default`,
`parasitics: estimate_only`), not a measured-activity figure.

| Corner (`corners[].corner`) | `fmax_mhz` | `worst_slack_ns` | `estimated_power_mw` |
|---|---|---|---|
| `typ_1p20V_25C` | 196.607 | 4.91372 | 0.0063 |
| `fast_1p32V_m40C` | 212.095 | 5.28513 | 0.008 |
| `slow_1p08V_125C` | 175.583 | 4.3047 | 0.005 |

**Power is a default-activity proxy, not energy.** `estimated_power_mw` is
OpenROAD's power metric at the engine's default switching activity
(`power_basis.activity_source` = `engine_default`, `activity` null, parasitics
`estimate_only`). Benchmark basis item 4 requires total energy over one fixed
seeded random-vector set. These stock-flow corner values were run without one
and must not be read as row 11 quantities; row 11 comes only from the paired
benchmark above, which annotates per-pin activity on both legs.

## Evidence status on 2026-11-23

`8.digital` stays uncited and `unmet`. `klt signoff --attest 8` cannot accept an
inventory that owns rows 10-12 with no citation until
2AMLogic/klayout-tools#5856 lands; the rows are deliberately not dropped from
`spec_rows`, and no local checker or "not applicable" record stands in for the
klt field. Re-derive every number above with
`python3 manifests/check_item8_digital_report.py`. Nothing in `check-ci.sh`
runs that script today (`check-ci.sh` is itself hash-pinned in the item 10
envelope, so it is not edited here); enforcement arrives with the
`envelope_checks` entry added when the `8.digital` envelope is attested at
step 4. Until then it is a manual check.

### Attestation update, 2026-11-26

The digital item 8 inventory now cites the three source records under
`benchmark-basis-1-pdk-shipped-liberty`, the separately labelled stock-library
reference allowed by Benchmark basis item 1. Its `area` binding is the same
post-synthesis cell area at each STA corner because all three time the same
mapped netlist. The `fmax` and default-activity `power` bindings use the
corresponding corner in the STA record. Each citation runs
`python3 manifests/check_item8_digital_report.py` to check the tables.

The inventory declares the three ratio rows in `uncited_rows`. Their paired
measurements remain outstanding. [Benchmark tracking issue #286](https://github.com/2AMLogic/sg13g2-stdcells/issues/286)
