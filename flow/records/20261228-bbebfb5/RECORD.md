# add8 paired post-synthesis benchmark (issue #286)

Record written by `flow/benchmark/run_benchmark.py`; `benchmark.json` is the machine-readable
copy of everything below. Tools: yosys 0.67+post, openroad 26Q3-1510-g6cb3f2b704, klt 0.10.15.dev183+ge5995b9c21b3, iverilog 13.0.

## Legs

### own

- Liberty: `views/sg13g2_stdcells_add8_own_tt_1p20v_25c.lib` (sha256 `bad84cd82ccde33aa1317dffb1b39ce6e6b4e36b1323fa8d44f9b2d613f0bbe7`)
- Netlist: `own/add8.v` (sha256 `305379f342b895357c37bd64c054b07fd9dcb743bf4cc12d3923646c70e50009`), 97 instances:
  sg13g2_inv_1 x37, sg13g2_nand2_1 x60
- ABC: genlib generated from the leg's Liberty (cell area and function, unit pin delay), delay target 10000 ps, no driving cell, load, buffering or sizing
- Equivalence to `rtl/add8.v` (Yosys miter + SAT, cells expanded to their Liberty functions): equivalent
- Every instantiated cell is defined in the Liberty: True
- Mapped cell area: 495.3312 um2 (sum of counts x Liberty `area`)
- Worst input-to-output path: b[0] -> sum[7], data-path delay 1.041045 ns
  (23 stages, arrival 3.041045 ns, slack 4.95896 ns under 10.0 ns / 2.0 ns / 2.0 ns)
- Power under 254 annotated pins: 0.0219647 mW (internal 0.00941263, switching 0.012545, leakage 7.01878e-06); energy 219.647 pJ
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

## Spec rows 10-12 (own / re-characterized baseline)

| Row | Quantity | Own | Baseline | Ratio | Target | Verdict |
|---|---|---|---|---|---|---|
| 10 | Mapped cell area (um2) | 495.3312 | 411.8688 | 1.2026x | <= 1.00x | miss |
| 11 | Energy over 1000 seeded vectors (pJ) | 219.647 | 155.32 | 1.4142x | <= 1.00x | miss |
| 12 | Worst input-to-output data-path delay (ns) | 1.041045 | 0.97075 | 1.0724x | <= 1.10x | met |

## Stimulus and derivation

- Seed 1, 1000 ordered vectors on a[7:0], b[7:0], cin (`vectors.txt`, one per 10.0 ns cycle), window 10000.0 ns.
- The energy window starts with the first vector already applied (t = 0): toggles cover the transitions between consecutive vectors, and the change from all-zero inputs to the first vector is not counted.
- Activity source: zero-delay gate-level simulation (Icarus), functional toggles, no glitching; per-pin toggle counts and duty in `<leg>/activity.json`,
  annotated to OpenSTA through `klt sta` `constraints.power_activity_pins` (`power_basis.activity_source: pins`).
- energy_pj = power_breakdown_mw.total * vector_count * clock_period_ns (mW*ns = pJ).

## Reproduction

```
PDK_ROOT=<dir containing ihp-sg13g2> python3 flow/benchmark/run_benchmark.py --record <new record dir>
```

`flow/README.md` ("add8 benchmark") describes the flow and its limits.
