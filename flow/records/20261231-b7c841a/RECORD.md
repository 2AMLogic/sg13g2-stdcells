# add8 paired post-synthesis benchmark (issue #286)

Record written by `flow/benchmark/run_benchmark.py`; `benchmark.json` is the machine-readable
copy of everything below. Tools: yosys 0.67+post, openroad 26Q3-1510-g6cb3f2b704, klt 0.10.15.dev183+ge5995b9c21b3, iverilog 13.0.

## Legs

### own

- Liberty: `views/sg13g2_stdcells_add8_tie_tt_1p20v_25c.lib` (sha256 `570b88cd16f260bbee6d72d5fa0e14f6f57dbe92b39e3ebf0080adf56d429fe1`)
- Netlist: `own/add8.v` (sha256 `a2e21073400fdfab0ed35b1df57f5f6f84e49c28189a672bfe9cdad922ead45c`), 85 instances:
  sg13g2_a21oi_1 x8, sg13g2_inv_1 x24, sg13g2_nand2_1 x30, sg13g2_nor2_1 x19, sg13g2_o21ai_1 x4
- ABC: genlib generated from the leg's Liberty (cell area and function, unit pin delay), delay target 10000 ps, no driving cell, load, buffering or sizing
- Equivalence to `rtl/add8.v` (Yosys miter + SAT, cells expanded to their Liberty functions): equivalent
- Every instantiated cell is defined in the Liberty: True
- Mapped cell area: 931.392 um2 (sum of counts x Liberty `area`)
- Worst input-to-output path: b[0] -> sum[7], data-path delay 0.848141 ns
  (13 stages, arrival 2.848141 ns, slack 5.15186 ns under 10.0 ns / 2.0 ns / 2.0 ns)
- Power under 243 annotated pins: 0.0238551 mW (internal 0.0103385, switching 0.0135095, leakage 7.13418e-06); energy 238.551 pJ
- max_capacitance / max_transition violations: 0 / 0

### baseline

- Liberty: `views/sg13g2_stdcell_add8_baseline_tt_1p20v_25c.lib` (sha256 `21bc1dbc86663a2084a0224ed30c3f7e21afdc22b023fe2d6135156b8cd3093d`)
- Netlist: `baseline/add8.v` (sha256 `8c2737b3c3906843be699c85a6281bdd9a9f37d48c8563c181b66483be15f58b`), 39 instances:
  sg13g2_a21oi_1 x5, sg13g2_a221oi_1 x1, sg13g2_and2_1 x3, sg13g2_nand2_1 x3, sg13g2_nand2b_1 x3, sg13g2_nor2_1 x4, sg13g2_nor2b_1 x1, sg13g2_nor3_1 x1, sg13g2_o21ai_1 x3, sg13g2_or2_1 x3, sg13g2_xnor2_1 x8, sg13g2_xor2_1 x4
- ABC: genlib generated from the leg's Liberty (cell area and function, unit pin delay), delay target 10000 ps, no driving cell, load, buffering or sizing
- Equivalence to `rtl/add8.v` (Yosys miter + SAT, cells expanded to their Liberty functions): equivalent
- Every instantiated cell is defined in the Liberty: True
- Mapped cell area: 411.8688 um2 (sum of counts x Liberty `area`)
- Worst input-to-output path: a[0] -> sum[7], data-path delay 0.97075 ns
  (11 stages, arrival 2.97075 ns, slack 5.02925 ns under 10.0 ns / 2.0 ns / 2.0 ns)
- Power under 129 annotated pins: 0.015532 mW (internal 0.00831648, switching 0.00721031, leakage 5.17672e-06); energy 155.32 pJ
- max_capacitance / max_transition violations: 0 / 0

Own view checked against its sidecar before mapping: Liberty sha256 `570b88cd16f260bbee6d72d5fa0e14f6f57dbe92b39e3ebf0080adf56d429fe1`, LEF `views/sg13g2_stdcells_add8_tie.lef` sha256 `e881c5359ee36267f82c5d528f255a1f2619583c024b944c9a0be52ba00d222d`, sidecar sha256 `b5986373b72143a30cf7f2c57bc3353fc444fddc2756a077b8325320e39b5f0c`.

## Comparison with the spec 0001 rows 10-12 limits (not a spec verdict)

The own leg is characterized from extracted RC netlists and the baseline from schematic netlists. Spec 0001 requires both at the same netlist level, so no row here passes or fails the spec; a verdict needs a matched-level measurement.

| Row | Quantity | Own | Baseline | Ratio | Limit | Against the schematic baseline |
|---|---|---|---|---|---|---|
| 10 | Mapped cell area (um2) | 931.392 | 411.8688 | 2.2614x | <= 1.00x | over limit |
| 11 | Energy over 1000 seeded vectors (pJ) | 238.551 | 155.32 | 1.5359x | <= 1.00x | over limit |
| 12 | Worst input-to-output data-path delay (ns) | 0.848141 | 0.97075 | 0.8737x | <= 1.10x | within limit |

## Own-leg cells

Cells of the own Liberty, with the netlist their tables were characterized from and the layout config that gives their area. Every table is from a `klt extract --parasitics` netlist of a layout drawn at a 580 nm gate pitch. This is a post-synthesis figure and does not show the cells place in one row.

| Cell | Instances | Netlist | Layout config |
|---|---|---|---|
| sg13g2_a21oi_1 | 8 | sim/characterize/add8_tie/sg13g2_a21oi_1.spice | `layout/tie/config.json` |
| sg13g2_inv_1 | 24 | sim/characterize/add8_tie/sg13g2_inv_1.spice | `layout/tie/config.json` |
| sg13g2_inv_2 | 0 | sim/characterize/add8_tie/sg13g2_inv_2.spice | `layout/tie/config.json` |
| sg13g2_inv_4 | 0 | sim/characterize/add8_tie/sg13g2_inv_4.spice | `layout/tie/config.json` |
| sg13g2_nand2_1 | 30 | sim/characterize/add8_tie/sg13g2_nand2_1.spice | `layout/pilot/abuttable/config.json` |
| sg13g2_nor2_1 | 19 | sim/characterize/add8_tie/sg13g2_nor2_1.spice | `layout/tie/config.json` |
| sg13g2_o21ai_1 | 4 | sim/characterize/add8_tie/sg13g2_o21ai_1.spice | `layout/tie/config.json` |

## Change from `flow/records/20261229-db80fc9`

Compared from the two records' `benchmark.json`. Same: baseline Liberty, baseline netlist, RTL, constraints, stimulus, tool versions. Differs: own Liberty, own netlist.

| Row | Quantity | Previous own | New own | Previous ratio | New ratio |
|---|---|---|---|---|---|
| 10 | Mapped cell area (um2) | 628.9248 | 931.392 | 1.527x | 2.2614x |
| 11 | Energy over 1000 seeded vectors (pJ) | 242.319 | 238.551 | 1.5601x | 1.5359x |
| 12 | Worst input-to-output data-path delay (ns) | 0.80051 | 0.848141 | 0.8246x | 0.8737x |

## Stimulus and derivation

- Seed 1, 1000 ordered vectors on a[7:0], b[7:0], cin (`vectors.txt`, one per 10.0 ns cycle), window 10000.0 ns.
- The energy window starts with the first vector already applied (t = 0): toggles cover the transitions between consecutive vectors, and the change from all-zero inputs to the first vector is not counted.
- Activity source: zero-delay gate-level simulation (Icarus), functional toggles, no glitching; per-pin toggle counts and duty in `<leg>/activity.json`,
  annotated to OpenSTA through `klt sta` `constraints.power_activity_pins` (`power_basis.activity_source: pins`).
- energy_pj = power_breakdown_mw.total * vector_count * clock_period_ns (mW*ns = pJ).

## Reproduction

```
PDK_ROOT=<dir containing ihp-sg13g2> python3 flow/benchmark/run_benchmark.py --record <new record dir> --own-view tie --previous flow/records/20261229-db80fc9
```

`flow/README.md` ("add8 benchmark") describes the flow and its limits.
