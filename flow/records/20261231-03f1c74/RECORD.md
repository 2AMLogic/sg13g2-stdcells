# add8 paired post-synthesis benchmark (issue #286)

Record written by `flow/benchmark/run_benchmark.py`; `benchmark.json` is the machine-readable
copy of everything below. Tools: yosys 0.67+post, openroad 26Q3-1510-g6cb3f2b704, klt 0.10.15.dev183+ge5995b9c21b3, iverilog 13.0.

## Legs

### own

- Liberty: `views/sg13g2_stdcells_add8_ext_tt_1p20v_25c.lib` (sha256 `5e7ca69aebd1cbf73b8493aebad6a16e718dc27d532acf1d6a767428851319e4`)
- Netlist: `own/add8.v` (sha256 `ffe41324c6d59346b45bdd8abf44b5e9f68c9432a54ef0cfc7e06cca2a8ea575`), 92 instances:
  sg13g2_a21oi_1 x7, sg13g2_inv_1 x30, sg13g2_nand2_1 x43, sg13g2_nor2_1 x7, sg13g2_o21ai_1 x5
- ABC: genlib generated from the leg's Liberty (cell area and function, unit pin delay), delay target 10000 ps, no driving cell, load, buffering or sizing
- Equivalence to `rtl/add8.v` (Yosys miter + SAT, cells expanded to their Liberty functions): equivalent
- Every instantiated cell is defined in the Liberty: True
- Mapped cell area: 628.9248 um2 (sum of counts x Liberty `area`)
- Worst input-to-output path: b[0] -> sum[7], data-path delay 0.804578 ns
  (13 stages, arrival 2.804578 ns, slack 5.19542 ns under 10.0 ns / 2.0 ns / 2.0 ns)
- Power under 258 annotated pins: 0.0243445 mW (internal 0.0104823, switching 0.0138547, leakage 7.49461e-06); energy 243.445 pJ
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

## Comparison with the spec 0001 rows 10-12 limits (not a spec verdict)

The own leg mixes tables from extracted RC netlists and from schematic netlists, and the baseline is from schematic netlists. Spec 0001 requires both at the same netlist level, so no row here passes or fails the spec; a verdict needs a matched-level measurement.

| Row | Quantity | Own | Baseline | Ratio | Limit | Against the schematic baseline |
|---|---|---|---|---|---|---|
| 10 | Mapped cell area (um2) | 628.9248 | 411.8688 | 1.527x | <= 1.00x | over limit |
| 11 | Energy over 1000 seeded vectors (pJ) | 243.445 | 155.32 | 1.5674x | <= 1.00x | over limit |
| 12 | Worst input-to-output data-path delay (ns) | 0.804578 | 0.97075 | 0.8288x | <= 1.10x | within limit |

## Own-leg cells

Cells of the own Liberty, with the netlist their tables were characterized from and the layout config that gives their area. Schematic and extracted tables are mixed, as are layout settings: this is a post-synthesis figure and does not show the cells place in one row.

| Cell | Instances | Netlist | Layout config |
|---|---|---|---|
| sg13g2_a21oi_1 | 7 | sim/characterize/add8_ext/sg13g2_a21oi_1.spice | `layout/folded/config.json` |
| sg13g2_inv_1 | 30 | schematic (design/gen_netlists.py) | `layout/example_config.json` |
| sg13g2_inv_2 | 0 | schematic (design/gen_netlists.py) | `layout/example_config.json` |
| sg13g2_inv_4 | 0 | schematic (design/gen_netlists.py) | `layout/example_config.json` |
| sg13g2_nand2_1 | 43 | schematic (design/gen_netlists.py) | `layout/example_config.json` |
| sg13g2_nor2_1 | 7 | sim/characterize/add8_ext/sg13g2_nor2_1.spice | `layout/folded/config.json` |
| sg13g2_o21ai_1 | 5 | sim/characterize/add8_ext/sg13g2_o21ai_1.spice | `layout/folded/config.json` |

## Change from `flow/records/20261229-db80fc9`

Compared from the two records' `benchmark.json`. Same: baseline Liberty, baseline netlist, own netlist, RTL, constraints, stimulus, tool versions. Differs: own Liberty.

| Row | Quantity | Previous own | New own | Previous ratio | New ratio |
|---|---|---|---|---|---|
| 10 | Mapped cell area (um2) | 628.9248 | 628.9248 | 1.527x | 1.527x |
| 11 | Energy over 1000 seeded vectors (pJ) | 242.319 | 243.445 | 1.5601x | 1.5674x |
| 12 | Worst input-to-output data-path delay (ns) | 0.80051 | 0.804578 | 0.8246x | 0.8288x |

## Stimulus and derivation

- Seed 1, 1000 ordered vectors on a[7:0], b[7:0], cin (`vectors.txt`, one per 10.0 ns cycle), window 10000.0 ns.
- The energy window starts with the first vector already applied (t = 0): toggles cover the transitions between consecutive vectors, and the change from all-zero inputs to the first vector is not counted.
- Activity source: zero-delay gate-level simulation (Icarus), functional toggles, no glitching; per-pin toggle counts and duty in `<leg>/activity.json`,
  annotated to OpenSTA through `klt sta` `constraints.power_activity_pins` (`power_basis.activity_source: pins`).
- energy_pj = power_breakdown_mw.total * vector_count * clock_period_ns (mW*ns = pJ).

## Reproduction

```
PDK_ROOT=<dir containing ihp-sg13g2> python3 flow/benchmark/run_benchmark.py --record <new record dir> --own-view ext --previous flow/records/20261229-db80fc9
```

`flow/README.md` ("add8 benchmark") describes the flow and its limits.
