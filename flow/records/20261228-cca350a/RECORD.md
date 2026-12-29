# Comparative post-synthesis benchmark (issue #518)

Record written by `flow/benchmark/run_benchmark.py`; `benchmark.json` is the machine-readable
copy of everything below. Tools: yosys 0.67+post, openroad 26Q3-1510-g6cb3f2b704, iverilog 13.0.
Configuration: `flow/benchmark/configs/sg13g2-compare.json` (sha256 `8623ef6a388ddba69ca47c675495a688278b6c777e45c7c6e80f49f794762644`; the copy that ran is `config.json`).

## Setup

- PDK variant `ihp-sg13g2`, installed version `0.3.0`; required commit `0.3.0` verified.
- Its baseline Liberty: `libs.ref/sg13g2_stdcell/lib/sg13g2_stdcell_typ_1p20V_25C.lib` (in the installed variant; sha256 `7677a8918689f452e80405ad16a83e744709342574f2aedcc507c2758986b396`); cell LEF: `libs.ref/sg13g2_stdcell/lef/sg13g2_stdcell.lef` (in the installed variant; sha256 `c9bbc02d0c2cba3b15cd89a208750d25de882f02a2927ae78ba6422109fb01d0`);
  technology LEF: `libs.ref/sg13g2_stdcell/lef/sg13g2_tech.lef` (in the installed variant; sha256 `a12fecdead5721dc3bd14fb75bd0915c61afba064e38af8c7b69d59d9da05080`); `synth_exclude.cells`: `libs.tech/librelane/sg13g2_stdcell/synth_exclude.cells` (in the installed variant; sha256 `daa0ff683947cd49e0a59c832571bfb6d75759544956f4b962bf4630fab28789`).
- Area mode `lef`: macro width x height from the leg's LEF (um2), for ABC's genlib costs and for every count x area figure; the Liberty `area` is not read.
- Selection: single-output combinational cells (no ff, latch or statetable group) whose output `function` is a Boolean expression naming every input pin and nothing else, not matched by `exclude_patterns`, not listed in `synth_exclude`, on the leg's `allowlist` when it names one, and -- in LEF area mode -- with a LEF macro of positive SIZE dimensions.
- Synthesis: yosys: synth -noabc, then ABC's standard `&nf` mapping script with a 10000 ps delay target over a genlib generated from the selected cells (cell area and Liberty function, unit pin delay); no driving cell, load, buffering or sizing.
- Proof: Yosys miter -equiv -make_outputs of the mapped netlist (cells expanded to their Liberty functions) against the design's RTL, then one sat -prove gold_<output> gate_<output> per output port of the RTL, a vector port as a whole: the record names every output's verdict and an unproven output fails the run; the census rejects any instance outside the selected set and any logic left unmapped.
- Timing: openroad -no_init -exit, one virtual clock with no clock port, report_checks -path_delay max -format json; worst path: arrival at the output port minus arrival at the input port, so the input and output delays are excluded; cross-checked against the slack.
- Constraints on every leg: 10.0 ns clock, 2.0 ns input and 2.0 ns output delays, 0.1 ns input transition, 0.006 pF output load; parasitics: none: pin capacitance only, no wire load model, no estimation (pre-route).
- Delay figures are pre-route and exclude the I/O delays; the same settings apply to every leg of a design,
  so the ratios compare libraries under one flow, not placements.
- Stimulus: seed 1, 1000 vectors per design; per design, `vector_count` words of Python random.Random(seed).getrandbits over the RTL's input ports concatenated in declaration order (first port most significant); every leg applies the same ordered vectors.
- Activity: zero-delay gate-level simulation (Icarus), one vector per cycle: toggles per cycle and high-time fraction of every instance pin, functional toggles only (no glitching).
- Power: set_power_activity on every instance pin, then report_power in the timing session, under the same virtual period, output load and absent parasitics.
- Energy (spec row 11): energy_pj = total power in mW x vector_count x clock_period_ns (mW*ns = pJ); total power is internal + switching + leakage.
- Legs using the PDK library are comparisons against the **installed PDK Liberty**, not the
  re-characterized baseline of `spec/0001-target-specification.md`: their ratios are not verdicts
  on spec rows 10-12.
Designs (top, RTL, how the top was chosen, and why each is compared): `mul4` (`rtl/mul4.v`, top = file stem); `boolmix` (`rtl/boolmix.v`, top = file stem).

## Design `mul4`

RTL: `rtl/mul4.v` (sha256 `55e60bb99f83e62a8a0581b80d96a117ad3a7f355f28ec46a2e9881235685d45`).
Stimulus: `mul4/vectors.txt` (sha256 `90d6d9770d94dd97b4145776ac0931834941828aa1cad04c6dfa1e695dc52150`), inputs a (4 bit), b (4 bit).

| Leg | Instances | Area (um2) | Worst input-to-output delay (ns) | Internal (mW) | Switching (mW) | Leakage (mW) | Total (mW) | Energy (pJ) |
|---|---|---|---|---|---|---|---|---|
| own | 134 | 695.7216 | 1.266 | 0.0109665 | 0.0126902 | 9.89506e-06 | 0.0236666 | 236.666056 |
| pdk_general | 68 | 674.9568 | 1.179 | 0.0106369 | 0.0113449 | 8.58738e-06 | 0.0219904 | 219.904105 |
| pdk_restricted | 134 | 894.4992 | 1.371 | 0.0104703 | 0.0160196 | 1.13855e-05 | 0.0265013 | 265.013132 |
| pdk_control | 68 | 674.9568 | 1.179 | 0.0106369 | 0.0113449 | 8.58738e-06 | 0.0219904 | 219.904105 |

| Comparison (numerator / denominator) | Area ratio | Delay ratio | Energy ratio |
|---|---|---|---|
| own/pdk_general | 1.0308x | 1.0738x | 1.0762x |
| own/pdk_restricted | 0.7778x | 0.9234x | 0.893x |

Control: leg `pdk_control` repeats `pdk_general` and reproduced its counts, area, delay and energy exactly (ratios 1.00x, 1.00x and 1.00x); the two netlists are byte-identical.

### own

- Liberty: `views/sg13g2_stdcells_tt_1p20v_25c.lib` (in the project; sha256 `cfbcc5d13d870534f9ddfd09a6a2d8f5eeb237d54f5afb9f4f3f09a06391d376`).
- LEF: `views/sg13g2_stdcells.lef` (in the project; sha256 `977e9505139335d4d6300b7b1bc4637ffce62a4f98edee32961dd75c088cb7d7`); technology LEF: `libs.ref/sg13g2_stdcell/lef/sg13g2_tech.lef` (in the installed variant; sha256 `a12fecdead5721dc3bd14fb75bd0915c61afba064e38af8c7b69d59d9da05080`).
- `synth_exclude.cells`: none.
- Eligible mapping set: 4 cells: sg13g2_inv_1, sg13g2_inv_2, sg13g2_inv_4, sg13g2_nand2_1.
- Excluded cells: none.
- Netlist: `mul4/own/mul4.v` (sha256 `c87f22332a151bbeef0ea2a57a6438de68202f73aaeece666be12ebdf19513b9`), 134 instances,
  every one in the eligible set: True; equivalence to the RTL, output by output: equivalent (p: proven).
- Counts by type, each with its area contribution (count x cell area, um2): sg13g2_inv_1 x43 = 182.0448; sg13g2_nand2_1 x91 = 513.6768.
- Largest area contributions: sg13g2_nand2_1 (73.8 %), sg13g2_inv_1 (26.2 %).
- Total area: 695.7216 um2.
- Worst input-to-output path: b[2] -> p[6], data delay 1.266 ns (27 cells, arrival 3.266 ns, slack 4.734 ns).
- Activity: 121713 toggles over 359 annotated pins (`mul4/own/activity.json`); power report in `mul4/own/power.json`.

### pdk_general

- Liberty: `libs.ref/sg13g2_stdcell/lib/sg13g2_stdcell_typ_1p20V_25C.lib` (in the installed variant; sha256 `7677a8918689f452e80405ad16a83e744709342574f2aedcc507c2758986b396`).
- LEF: `libs.ref/sg13g2_stdcell/lef/sg13g2_stdcell.lef` (in the installed variant; sha256 `c9bbc02d0c2cba3b15cd89a208750d25de882f02a2927ae78ba6422109fb01d0`); technology LEF: `libs.ref/sg13g2_stdcell/lef/sg13g2_tech.lef` (in the installed variant; sha256 `a12fecdead5721dc3bd14fb75bd0915c61afba064e38af8c7b69d59d9da05080`).
- `synth_exclude.cells`: `libs.tech/librelane/sg13g2_stdcell/synth_exclude.cells` (in the installed variant; sha256 `daa0ff683947cd49e0a59c832571bfb6d75759544956f4b962bf4630fab28789`).
- Eligible mapping set: 52 cells: sg13g2_a21o_1, sg13g2_a21o_2, sg13g2_a21oi_1, sg13g2_a21oi_2, sg13g2_a221oi_1, sg13g2_a22oi_1, sg13g2_and2_1, sg13g2_and2_2, sg13g2_and3_1, sg13g2_and3_2, sg13g2_and4_1, sg13g2_and4_2, sg13g2_buf_1, sg13g2_buf_16, sg13g2_buf_2, sg13g2_buf_4, sg13g2_buf_8, sg13g2_dlygate4sd1_1, sg13g2_dlygate4sd2_1, sg13g2_dlygate4sd3_1, sg13g2_inv_1, sg13g2_inv_16, sg13g2_inv_2, sg13g2_inv_4, sg13g2_inv_8, sg13g2_mux2_1, sg13g2_mux2_2, sg13g2_mux4_1, sg13g2_nand2_1, sg13g2_nand2_2, sg13g2_nand2b_1, sg13g2_nand2b_2, sg13g2_nand3_1, sg13g2_nand3b_1, sg13g2_nand4_1, sg13g2_nor2_1, sg13g2_nor2_2, sg13g2_nor2b_1, sg13g2_nor2b_2, sg13g2_nor3_1, sg13g2_nor3_2, sg13g2_nor4_1, sg13g2_nor4_2, sg13g2_o21ai_1, sg13g2_or2_1, sg13g2_or2_2, sg13g2_or3_1, sg13g2_or3_2, sg13g2_or4_1, sg13g2_or4_2, sg13g2_xnor2_1, sg13g2_xor2_1.
- Excluded cells: ff: sg13g2_dfrbp_1, sg13g2_dfrbpq_1, sg13g2_dfrbpq_2, sg13g2_sdfrbp_1, sg13g2_sdfrbp_2, sg13g2_sdfrbpq_1, sg13g2_sdfrbpq_2; function_not_of_all_inputs: sg13g2_ebufn_2, sg13g2_ebufn_4, sg13g2_ebufn_8, sg13g2_einvn_2, sg13g2_einvn_4, sg13g2_einvn_8; latch: sg13g2_dlhq_1, sg13g2_dlhr_1, sg13g2_dlhrq_1, sg13g2_dllr_1, sg13g2_dllrq_1; not_boolean_function: sg13g2_tiehi, sg13g2_tielo; not_single_output: sg13g2_antennanp, sg13g2_decap_4, sg13g2_decap_8, sg13g2_fill_1, sg13g2_fill_2, sg13g2_fill_4, sg13g2_fill_8; synth_exclude: sg13g2_dfrbp_2, sg13g2_lgcp_1, sg13g2_sdfbbp_1, sg13g2_sighold, sg13g2_slgcp_1.
- Netlist: `mul4/pdk_general/mul4.v` (sha256 `973f609b2062dca5c04af0492560bee95c497e7d56cb54e7ee4275a9efb4e820`), 68 instances,
  every one in the eligible set: True; equivalence to the RTL, output by output: equivalent (p: proven).
- Counts by type, each with its area contribution (count x cell area, um2): sg13g2_a21o_1 x2 = 25.4016; sg13g2_a21oi_1 x2 = 18.144; sg13g2_a221oi_1 x1 = 14.5152; sg13g2_a22oi_1 x3 = 32.6592; sg13g2_and2_1 x5 = 45.36; sg13g2_and3_1 x1 = 12.7008; sg13g2_and4_1 x1 = 14.5152; sg13g2_inv_1 x3 = 16.3296; sg13g2_nand2_1 x12 = 87.0912; sg13g2_nand2b_1 x5 = 45.36; sg13g2_nand3_1 x3 = 27.216; sg13g2_nand3b_1 x2 = 25.4016; sg13g2_nand4_1 x1 = 10.8864; sg13g2_nor2_1 x5 = 36.288; sg13g2_nor2b_1 x3 = 27.216; sg13g2_nor3_1 x1 = 9.072; sg13g2_o21ai_1 x3 = 27.216; sg13g2_or2_1 x3 = 27.216; sg13g2_or3_1 x1 = 12.7008; sg13g2_xnor2_1 x6 = 87.0912; sg13g2_xor2_1 x5 = 72.576.
- Largest area contributions: sg13g2_nand2_1 (12.9 %), sg13g2_xnor2_1 (12.9 %), sg13g2_xor2_1 (10.8 %).
- Total area: 674.9568 um2.
- Worst input-to-output path: b[3] -> p[7], data delay 1.179 ns (9 cells, arrival 3.179 ns, slack 4.821 ns).
- Activity: 77470 toggles over 229 annotated pins (`mul4/pdk_general/activity.json`); power report in `mul4/pdk_general/power.json`.

### pdk_restricted

- Liberty: `libs.ref/sg13g2_stdcell/lib/sg13g2_stdcell_typ_1p20V_25C.lib` (in the installed variant; sha256 `7677a8918689f452e80405ad16a83e744709342574f2aedcc507c2758986b396`).
- LEF: `libs.ref/sg13g2_stdcell/lef/sg13g2_stdcell.lef` (in the installed variant; sha256 `c9bbc02d0c2cba3b15cd89a208750d25de882f02a2927ae78ba6422109fb01d0`); technology LEF: `libs.ref/sg13g2_stdcell/lef/sg13g2_tech.lef` (in the installed variant; sha256 `a12fecdead5721dc3bd14fb75bd0915c61afba064e38af8c7b69d59d9da05080`).
- `synth_exclude.cells`: `libs.tech/librelane/sg13g2_stdcell/synth_exclude.cells` (in the installed variant; sha256 `daa0ff683947cd49e0a59c832571bfb6d75759544956f4b962bf4630fab28789`); allowlist: sg13g2_inv_1, sg13g2_inv_2, sg13g2_inv_4, sg13g2_nand2_1.
- Eligible mapping set: 4 cells: sg13g2_inv_1, sg13g2_inv_2, sg13g2_inv_4, sg13g2_nand2_1.
- Excluded cells: ff: sg13g2_dfrbp_1, sg13g2_dfrbpq_1, sg13g2_dfrbpq_2, sg13g2_sdfrbp_1, sg13g2_sdfrbp_2, sg13g2_sdfrbpq_1, sg13g2_sdfrbpq_2; function_not_of_all_inputs: sg13g2_ebufn_2, sg13g2_ebufn_4, sg13g2_ebufn_8, sg13g2_einvn_2, sg13g2_einvn_4, sg13g2_einvn_8; latch: sg13g2_dlhq_1, sg13g2_dlhr_1, sg13g2_dlhrq_1, sg13g2_dllr_1, sg13g2_dllrq_1; not_boolean_function: sg13g2_tiehi, sg13g2_tielo; not_in_allowlist: sg13g2_a21o_1, sg13g2_a21o_2, sg13g2_a21oi_1, sg13g2_a21oi_2, sg13g2_a221oi_1, sg13g2_a22oi_1, sg13g2_and2_1, sg13g2_and2_2, sg13g2_and3_1, sg13g2_and3_2, sg13g2_and4_1, sg13g2_and4_2, sg13g2_buf_1, sg13g2_buf_16, sg13g2_buf_2, sg13g2_buf_4, sg13g2_buf_8, sg13g2_dlygate4sd1_1, sg13g2_dlygate4sd2_1, sg13g2_dlygate4sd3_1, sg13g2_inv_16, sg13g2_inv_8, sg13g2_mux2_1, sg13g2_mux2_2, sg13g2_mux4_1, sg13g2_nand2_2, sg13g2_nand2b_1, sg13g2_nand2b_2, sg13g2_nand3_1, sg13g2_nand3b_1, sg13g2_nand4_1, sg13g2_nor2_1, sg13g2_nor2_2, sg13g2_nor2b_1, sg13g2_nor2b_2, sg13g2_nor3_1, sg13g2_nor3_2, sg13g2_nor4_1, sg13g2_nor4_2, sg13g2_o21ai_1, sg13g2_or2_1, sg13g2_or2_2, sg13g2_or3_1, sg13g2_or3_2, sg13g2_or4_1, sg13g2_or4_2, sg13g2_xnor2_1, sg13g2_xor2_1; not_single_output: sg13g2_antennanp, sg13g2_decap_4, sg13g2_decap_8, sg13g2_fill_1, sg13g2_fill_2, sg13g2_fill_4, sg13g2_fill_8; synth_exclude: sg13g2_dfrbp_2, sg13g2_lgcp_1, sg13g2_sdfbbp_1, sg13g2_sighold, sg13g2_slgcp_1.
- Netlist: `mul4/pdk_restricted/mul4.v` (sha256 `c87f22332a151bbeef0ea2a57a6438de68202f73aaeece666be12ebdf19513b9`), 134 instances,
  every one in the eligible set: True; equivalence to the RTL, output by output: equivalent (p: proven).
- Counts by type, each with its area contribution (count x cell area, um2): sg13g2_inv_1 x43 = 234.0576; sg13g2_nand2_1 x91 = 660.4416.
- Largest area contributions: sg13g2_nand2_1 (73.8 %), sg13g2_inv_1 (26.2 %).
- Total area: 894.4992 um2.
- Worst input-to-output path: b[2] -> p[6], data delay 1.371 ns (27 cells, arrival 3.371 ns, slack 4.629 ns).
- Activity: 121713 toggles over 359 annotated pins (`mul4/pdk_restricted/activity.json`); power report in `mul4/pdk_restricted/power.json`.

### pdk_control

- Liberty: `libs.ref/sg13g2_stdcell/lib/sg13g2_stdcell_typ_1p20V_25C.lib` (in the installed variant; sha256 `7677a8918689f452e80405ad16a83e744709342574f2aedcc507c2758986b396`).
- LEF: `libs.ref/sg13g2_stdcell/lef/sg13g2_stdcell.lef` (in the installed variant; sha256 `c9bbc02d0c2cba3b15cd89a208750d25de882f02a2927ae78ba6422109fb01d0`); technology LEF: `libs.ref/sg13g2_stdcell/lef/sg13g2_tech.lef` (in the installed variant; sha256 `a12fecdead5721dc3bd14fb75bd0915c61afba064e38af8c7b69d59d9da05080`).
- `synth_exclude.cells`: `libs.tech/librelane/sg13g2_stdcell/synth_exclude.cells` (in the installed variant; sha256 `daa0ff683947cd49e0a59c832571bfb6d75759544956f4b962bf4630fab28789`).
- Eligible mapping set: 52 cells: sg13g2_a21o_1, sg13g2_a21o_2, sg13g2_a21oi_1, sg13g2_a21oi_2, sg13g2_a221oi_1, sg13g2_a22oi_1, sg13g2_and2_1, sg13g2_and2_2, sg13g2_and3_1, sg13g2_and3_2, sg13g2_and4_1, sg13g2_and4_2, sg13g2_buf_1, sg13g2_buf_16, sg13g2_buf_2, sg13g2_buf_4, sg13g2_buf_8, sg13g2_dlygate4sd1_1, sg13g2_dlygate4sd2_1, sg13g2_dlygate4sd3_1, sg13g2_inv_1, sg13g2_inv_16, sg13g2_inv_2, sg13g2_inv_4, sg13g2_inv_8, sg13g2_mux2_1, sg13g2_mux2_2, sg13g2_mux4_1, sg13g2_nand2_1, sg13g2_nand2_2, sg13g2_nand2b_1, sg13g2_nand2b_2, sg13g2_nand3_1, sg13g2_nand3b_1, sg13g2_nand4_1, sg13g2_nor2_1, sg13g2_nor2_2, sg13g2_nor2b_1, sg13g2_nor2b_2, sg13g2_nor3_1, sg13g2_nor3_2, sg13g2_nor4_1, sg13g2_nor4_2, sg13g2_o21ai_1, sg13g2_or2_1, sg13g2_or2_2, sg13g2_or3_1, sg13g2_or3_2, sg13g2_or4_1, sg13g2_or4_2, sg13g2_xnor2_1, sg13g2_xor2_1.
- Excluded cells: ff: sg13g2_dfrbp_1, sg13g2_dfrbpq_1, sg13g2_dfrbpq_2, sg13g2_sdfrbp_1, sg13g2_sdfrbp_2, sg13g2_sdfrbpq_1, sg13g2_sdfrbpq_2; function_not_of_all_inputs: sg13g2_ebufn_2, sg13g2_ebufn_4, sg13g2_ebufn_8, sg13g2_einvn_2, sg13g2_einvn_4, sg13g2_einvn_8; latch: sg13g2_dlhq_1, sg13g2_dlhr_1, sg13g2_dlhrq_1, sg13g2_dllr_1, sg13g2_dllrq_1; not_boolean_function: sg13g2_tiehi, sg13g2_tielo; not_single_output: sg13g2_antennanp, sg13g2_decap_4, sg13g2_decap_8, sg13g2_fill_1, sg13g2_fill_2, sg13g2_fill_4, sg13g2_fill_8; synth_exclude: sg13g2_dfrbp_2, sg13g2_lgcp_1, sg13g2_sdfbbp_1, sg13g2_sighold, sg13g2_slgcp_1.
- Netlist: `mul4/pdk_control/mul4.v` (sha256 `973f609b2062dca5c04af0492560bee95c497e7d56cb54e7ee4275a9efb4e820`), 68 instances,
  every one in the eligible set: True; equivalence to the RTL, output by output: equivalent (p: proven).
- Counts by type, each with its area contribution (count x cell area, um2): sg13g2_a21o_1 x2 = 25.4016; sg13g2_a21oi_1 x2 = 18.144; sg13g2_a221oi_1 x1 = 14.5152; sg13g2_a22oi_1 x3 = 32.6592; sg13g2_and2_1 x5 = 45.36; sg13g2_and3_1 x1 = 12.7008; sg13g2_and4_1 x1 = 14.5152; sg13g2_inv_1 x3 = 16.3296; sg13g2_nand2_1 x12 = 87.0912; sg13g2_nand2b_1 x5 = 45.36; sg13g2_nand3_1 x3 = 27.216; sg13g2_nand3b_1 x2 = 25.4016; sg13g2_nand4_1 x1 = 10.8864; sg13g2_nor2_1 x5 = 36.288; sg13g2_nor2b_1 x3 = 27.216; sg13g2_nor3_1 x1 = 9.072; sg13g2_o21ai_1 x3 = 27.216; sg13g2_or2_1 x3 = 27.216; sg13g2_or3_1 x1 = 12.7008; sg13g2_xnor2_1 x6 = 87.0912; sg13g2_xor2_1 x5 = 72.576.
- Largest area contributions: sg13g2_nand2_1 (12.9 %), sg13g2_xnor2_1 (12.9 %), sg13g2_xor2_1 (10.8 %).
- Total area: 674.9568 um2.
- Worst input-to-output path: b[3] -> p[7], data delay 1.179 ns (9 cells, arrival 3.179 ns, slack 4.821 ns).
- Activity: 77470 toggles over 229 annotated pins (`mul4/pdk_control/activity.json`); power report in `mul4/pdk_control/power.json`.

## Design `boolmix`

RTL: `rtl/boolmix.v` (sha256 `245047c6e431ae3c9d534c20ceee12c557f9b9a8526b826f8afa0a3b1f4eb035`).
Stimulus: `boolmix/vectors.txt` (sha256 `896ce1a695cb9a70f72c8f92631ea0ee2818762298cef3e685967e581baa637e`), inputs a (8 bit), sel (3 bit).

| Leg | Instances | Area (um2) | Worst input-to-output delay (ns) | Internal (mW) | Switching (mW) | Leakage (mW) | Total (mW) | Energy (pJ) |
|---|---|---|---|---|---|---|---|---|
| own | 49 | 256.8384 | 0.559 | 0.00468621 | 0.00589796 | 3.69324e-06 | 0.0105879 | 105.878653 |
| pdk_general | 19 | 190.512 | 0.565 | 0.00364694 | 0.00335239 | 2.4261e-06 | 0.00700176 | 70.017568 |
| pdk_restricted | 49 | 330.2208 | 0.6 | 0.00459081 | 0.00712709 | 4.14194e-06 | 0.011722 | 117.220334 |
| pdk_control | 19 | 190.512 | 0.565 | 0.00364694 | 0.00335239 | 2.4261e-06 | 0.00700176 | 70.017568 |

| Comparison (numerator / denominator) | Area ratio | Delay ratio | Energy ratio |
|---|---|---|---|
| own/pdk_general | 1.3481x | 0.9894x | 1.5122x |
| own/pdk_restricted | 0.7778x | 0.9317x | 0.9032x |

Control: leg `pdk_control` repeats `pdk_general` and reproduced its counts, area, delay and energy exactly (ratios 1.00x, 1.00x and 1.00x); the two netlists are byte-identical.

### own

- Liberty: `views/sg13g2_stdcells_tt_1p20v_25c.lib` (in the project; sha256 `cfbcc5d13d870534f9ddfd09a6a2d8f5eeb237d54f5afb9f4f3f09a06391d376`).
- LEF: `views/sg13g2_stdcells.lef` (in the project; sha256 `977e9505139335d4d6300b7b1bc4637ffce62a4f98edee32961dd75c088cb7d7`); technology LEF: `libs.ref/sg13g2_stdcell/lef/sg13g2_tech.lef` (in the installed variant; sha256 `a12fecdead5721dc3bd14fb75bd0915c61afba064e38af8c7b69d59d9da05080`).
- `synth_exclude.cells`: none.
- Eligible mapping set: 4 cells: sg13g2_inv_1, sg13g2_inv_2, sg13g2_inv_4, sg13g2_nand2_1.
- Excluded cells: none.
- Netlist: `boolmix/own/boolmix.v` (sha256 `ed114fa254d0c56e5a69c2f27ae8052f69c2ab6b48dc4bdc85c55a0c004f3560`), 49 instances,
  every one in the eligible set: True; equivalence to the RTL, output by output: equivalent (y: proven).
- Counts by type, each with its area contribution (count x cell area, um2): sg13g2_inv_1 x14 = 59.2704; sg13g2_nand2_1 x35 = 197.568.
- Largest area contributions: sg13g2_nand2_1 (76.9 %), sg13g2_inv_1 (23.1 %).
- Total area: 256.8384 um2.
- Worst input-to-output path: a[5] -> y[0], data delay 0.559 ns (12 cells, arrival 2.559 ns, slack 5.441 ns).
- Activity: 59567 toggles over 133 annotated pins (`boolmix/own/activity.json`); power report in `boolmix/own/power.json`.

### pdk_general

- Liberty: `libs.ref/sg13g2_stdcell/lib/sg13g2_stdcell_typ_1p20V_25C.lib` (in the installed variant; sha256 `7677a8918689f452e80405ad16a83e744709342574f2aedcc507c2758986b396`).
- LEF: `libs.ref/sg13g2_stdcell/lef/sg13g2_stdcell.lef` (in the installed variant; sha256 `c9bbc02d0c2cba3b15cd89a208750d25de882f02a2927ae78ba6422109fb01d0`); technology LEF: `libs.ref/sg13g2_stdcell/lef/sg13g2_tech.lef` (in the installed variant; sha256 `a12fecdead5721dc3bd14fb75bd0915c61afba064e38af8c7b69d59d9da05080`).
- `synth_exclude.cells`: `libs.tech/librelane/sg13g2_stdcell/synth_exclude.cells` (in the installed variant; sha256 `daa0ff683947cd49e0a59c832571bfb6d75759544956f4b962bf4630fab28789`).
- Eligible mapping set: 52 cells: sg13g2_a21o_1, sg13g2_a21o_2, sg13g2_a21oi_1, sg13g2_a21oi_2, sg13g2_a221oi_1, sg13g2_a22oi_1, sg13g2_and2_1, sg13g2_and2_2, sg13g2_and3_1, sg13g2_and3_2, sg13g2_and4_1, sg13g2_and4_2, sg13g2_buf_1, sg13g2_buf_16, sg13g2_buf_2, sg13g2_buf_4, sg13g2_buf_8, sg13g2_dlygate4sd1_1, sg13g2_dlygate4sd2_1, sg13g2_dlygate4sd3_1, sg13g2_inv_1, sg13g2_inv_16, sg13g2_inv_2, sg13g2_inv_4, sg13g2_inv_8, sg13g2_mux2_1, sg13g2_mux2_2, sg13g2_mux4_1, sg13g2_nand2_1, sg13g2_nand2_2, sg13g2_nand2b_1, sg13g2_nand2b_2, sg13g2_nand3_1, sg13g2_nand3b_1, sg13g2_nand4_1, sg13g2_nor2_1, sg13g2_nor2_2, sg13g2_nor2b_1, sg13g2_nor2b_2, sg13g2_nor3_1, sg13g2_nor3_2, sg13g2_nor4_1, sg13g2_nor4_2, sg13g2_o21ai_1, sg13g2_or2_1, sg13g2_or2_2, sg13g2_or3_1, sg13g2_or3_2, sg13g2_or4_1, sg13g2_or4_2, sg13g2_xnor2_1, sg13g2_xor2_1.
- Excluded cells: ff: sg13g2_dfrbp_1, sg13g2_dfrbpq_1, sg13g2_dfrbpq_2, sg13g2_sdfrbp_1, sg13g2_sdfrbp_2, sg13g2_sdfrbpq_1, sg13g2_sdfrbpq_2; function_not_of_all_inputs: sg13g2_ebufn_2, sg13g2_ebufn_4, sg13g2_ebufn_8, sg13g2_einvn_2, sg13g2_einvn_4, sg13g2_einvn_8; latch: sg13g2_dlhq_1, sg13g2_dlhr_1, sg13g2_dlhrq_1, sg13g2_dllr_1, sg13g2_dllrq_1; not_boolean_function: sg13g2_tiehi, sg13g2_tielo; not_single_output: sg13g2_antennanp, sg13g2_decap_4, sg13g2_decap_8, sg13g2_fill_1, sg13g2_fill_2, sg13g2_fill_4, sg13g2_fill_8; synth_exclude: sg13g2_dfrbp_2, sg13g2_lgcp_1, sg13g2_sdfbbp_1, sg13g2_sighold, sg13g2_slgcp_1.
- Netlist: `boolmix/pdk_general/boolmix.v` (sha256 `411dc0823e7493e40d723ed37d0712ad0bfea3dddbf5d7d55e30a32864a3bf5d`), 19 instances,
  every one in the eligible set: True; equivalence to the RTL, output by output: equivalent (y: proven).
- Counts by type, each with its area contribution (count x cell area, um2): sg13g2_a21oi_1 x1 = 9.072; sg13g2_inv_1 x1 = 5.4432; sg13g2_mux2_1 x1 = 18.144; sg13g2_nand2_1 x5 = 36.288; sg13g2_nor2_1 x3 = 21.7728; sg13g2_o21ai_1 x3 = 27.216; sg13g2_xnor2_1 x2 = 29.0304; sg13g2_xor2_1 x3 = 43.5456.
- Largest area contributions: sg13g2_xor2_1 (22.9 %), sg13g2_nand2_1 (19.0 %), sg13g2_xnor2_1 (15.2 %).
- Total area: 190.512 um2.
- Worst input-to-output path: a[4] -> y[0], data delay 0.565 ns (5 cells, arrival 2.565 ns, slack 5.435 ns).
- Activity: 28669 toggles over 61 annotated pins (`boolmix/pdk_general/activity.json`); power report in `boolmix/pdk_general/power.json`.

### pdk_restricted

- Liberty: `libs.ref/sg13g2_stdcell/lib/sg13g2_stdcell_typ_1p20V_25C.lib` (in the installed variant; sha256 `7677a8918689f452e80405ad16a83e744709342574f2aedcc507c2758986b396`).
- LEF: `libs.ref/sg13g2_stdcell/lef/sg13g2_stdcell.lef` (in the installed variant; sha256 `c9bbc02d0c2cba3b15cd89a208750d25de882f02a2927ae78ba6422109fb01d0`); technology LEF: `libs.ref/sg13g2_stdcell/lef/sg13g2_tech.lef` (in the installed variant; sha256 `a12fecdead5721dc3bd14fb75bd0915c61afba064e38af8c7b69d59d9da05080`).
- `synth_exclude.cells`: `libs.tech/librelane/sg13g2_stdcell/synth_exclude.cells` (in the installed variant; sha256 `daa0ff683947cd49e0a59c832571bfb6d75759544956f4b962bf4630fab28789`); allowlist: sg13g2_inv_1, sg13g2_inv_2, sg13g2_inv_4, sg13g2_nand2_1.
- Eligible mapping set: 4 cells: sg13g2_inv_1, sg13g2_inv_2, sg13g2_inv_4, sg13g2_nand2_1.
- Excluded cells: ff: sg13g2_dfrbp_1, sg13g2_dfrbpq_1, sg13g2_dfrbpq_2, sg13g2_sdfrbp_1, sg13g2_sdfrbp_2, sg13g2_sdfrbpq_1, sg13g2_sdfrbpq_2; function_not_of_all_inputs: sg13g2_ebufn_2, sg13g2_ebufn_4, sg13g2_ebufn_8, sg13g2_einvn_2, sg13g2_einvn_4, sg13g2_einvn_8; latch: sg13g2_dlhq_1, sg13g2_dlhr_1, sg13g2_dlhrq_1, sg13g2_dllr_1, sg13g2_dllrq_1; not_boolean_function: sg13g2_tiehi, sg13g2_tielo; not_in_allowlist: sg13g2_a21o_1, sg13g2_a21o_2, sg13g2_a21oi_1, sg13g2_a21oi_2, sg13g2_a221oi_1, sg13g2_a22oi_1, sg13g2_and2_1, sg13g2_and2_2, sg13g2_and3_1, sg13g2_and3_2, sg13g2_and4_1, sg13g2_and4_2, sg13g2_buf_1, sg13g2_buf_16, sg13g2_buf_2, sg13g2_buf_4, sg13g2_buf_8, sg13g2_dlygate4sd1_1, sg13g2_dlygate4sd2_1, sg13g2_dlygate4sd3_1, sg13g2_inv_16, sg13g2_inv_8, sg13g2_mux2_1, sg13g2_mux2_2, sg13g2_mux4_1, sg13g2_nand2_2, sg13g2_nand2b_1, sg13g2_nand2b_2, sg13g2_nand3_1, sg13g2_nand3b_1, sg13g2_nand4_1, sg13g2_nor2_1, sg13g2_nor2_2, sg13g2_nor2b_1, sg13g2_nor2b_2, sg13g2_nor3_1, sg13g2_nor3_2, sg13g2_nor4_1, sg13g2_nor4_2, sg13g2_o21ai_1, sg13g2_or2_1, sg13g2_or2_2, sg13g2_or3_1, sg13g2_or3_2, sg13g2_or4_1, sg13g2_or4_2, sg13g2_xnor2_1, sg13g2_xor2_1; not_single_output: sg13g2_antennanp, sg13g2_decap_4, sg13g2_decap_8, sg13g2_fill_1, sg13g2_fill_2, sg13g2_fill_4, sg13g2_fill_8; synth_exclude: sg13g2_dfrbp_2, sg13g2_lgcp_1, sg13g2_sdfbbp_1, sg13g2_sighold, sg13g2_slgcp_1.
- Netlist: `boolmix/pdk_restricted/boolmix.v` (sha256 `ed114fa254d0c56e5a69c2f27ae8052f69c2ab6b48dc4bdc85c55a0c004f3560`), 49 instances,
  every one in the eligible set: True; equivalence to the RTL, output by output: equivalent (y: proven).
- Counts by type, each with its area contribution (count x cell area, um2): sg13g2_inv_1 x14 = 76.2048; sg13g2_nand2_1 x35 = 254.016.
- Largest area contributions: sg13g2_nand2_1 (76.9 %), sg13g2_inv_1 (23.1 %).
- Total area: 330.2208 um2.
- Worst input-to-output path: a[5] -> y[0], data delay 0.6 ns (12 cells, arrival 2.6 ns, slack 5.4 ns).
- Activity: 59567 toggles over 133 annotated pins (`boolmix/pdk_restricted/activity.json`); power report in `boolmix/pdk_restricted/power.json`.

### pdk_control

- Liberty: `libs.ref/sg13g2_stdcell/lib/sg13g2_stdcell_typ_1p20V_25C.lib` (in the installed variant; sha256 `7677a8918689f452e80405ad16a83e744709342574f2aedcc507c2758986b396`).
- LEF: `libs.ref/sg13g2_stdcell/lef/sg13g2_stdcell.lef` (in the installed variant; sha256 `c9bbc02d0c2cba3b15cd89a208750d25de882f02a2927ae78ba6422109fb01d0`); technology LEF: `libs.ref/sg13g2_stdcell/lef/sg13g2_tech.lef` (in the installed variant; sha256 `a12fecdead5721dc3bd14fb75bd0915c61afba064e38af8c7b69d59d9da05080`).
- `synth_exclude.cells`: `libs.tech/librelane/sg13g2_stdcell/synth_exclude.cells` (in the installed variant; sha256 `daa0ff683947cd49e0a59c832571bfb6d75759544956f4b962bf4630fab28789`).
- Eligible mapping set: 52 cells: sg13g2_a21o_1, sg13g2_a21o_2, sg13g2_a21oi_1, sg13g2_a21oi_2, sg13g2_a221oi_1, sg13g2_a22oi_1, sg13g2_and2_1, sg13g2_and2_2, sg13g2_and3_1, sg13g2_and3_2, sg13g2_and4_1, sg13g2_and4_2, sg13g2_buf_1, sg13g2_buf_16, sg13g2_buf_2, sg13g2_buf_4, sg13g2_buf_8, sg13g2_dlygate4sd1_1, sg13g2_dlygate4sd2_1, sg13g2_dlygate4sd3_1, sg13g2_inv_1, sg13g2_inv_16, sg13g2_inv_2, sg13g2_inv_4, sg13g2_inv_8, sg13g2_mux2_1, sg13g2_mux2_2, sg13g2_mux4_1, sg13g2_nand2_1, sg13g2_nand2_2, sg13g2_nand2b_1, sg13g2_nand2b_2, sg13g2_nand3_1, sg13g2_nand3b_1, sg13g2_nand4_1, sg13g2_nor2_1, sg13g2_nor2_2, sg13g2_nor2b_1, sg13g2_nor2b_2, sg13g2_nor3_1, sg13g2_nor3_2, sg13g2_nor4_1, sg13g2_nor4_2, sg13g2_o21ai_1, sg13g2_or2_1, sg13g2_or2_2, sg13g2_or3_1, sg13g2_or3_2, sg13g2_or4_1, sg13g2_or4_2, sg13g2_xnor2_1, sg13g2_xor2_1.
- Excluded cells: ff: sg13g2_dfrbp_1, sg13g2_dfrbpq_1, sg13g2_dfrbpq_2, sg13g2_sdfrbp_1, sg13g2_sdfrbp_2, sg13g2_sdfrbpq_1, sg13g2_sdfrbpq_2; function_not_of_all_inputs: sg13g2_ebufn_2, sg13g2_ebufn_4, sg13g2_ebufn_8, sg13g2_einvn_2, sg13g2_einvn_4, sg13g2_einvn_8; latch: sg13g2_dlhq_1, sg13g2_dlhr_1, sg13g2_dlhrq_1, sg13g2_dllr_1, sg13g2_dllrq_1; not_boolean_function: sg13g2_tiehi, sg13g2_tielo; not_single_output: sg13g2_antennanp, sg13g2_decap_4, sg13g2_decap_8, sg13g2_fill_1, sg13g2_fill_2, sg13g2_fill_4, sg13g2_fill_8; synth_exclude: sg13g2_dfrbp_2, sg13g2_lgcp_1, sg13g2_sdfbbp_1, sg13g2_sighold, sg13g2_slgcp_1.
- Netlist: `boolmix/pdk_control/boolmix.v` (sha256 `411dc0823e7493e40d723ed37d0712ad0bfea3dddbf5d7d55e30a32864a3bf5d`), 19 instances,
  every one in the eligible set: True; equivalence to the RTL, output by output: equivalent (y: proven).
- Counts by type, each with its area contribution (count x cell area, um2): sg13g2_a21oi_1 x1 = 9.072; sg13g2_inv_1 x1 = 5.4432; sg13g2_mux2_1 x1 = 18.144; sg13g2_nand2_1 x5 = 36.288; sg13g2_nor2_1 x3 = 21.7728; sg13g2_o21ai_1 x3 = 27.216; sg13g2_xnor2_1 x2 = 29.0304; sg13g2_xor2_1 x3 = 43.5456.
- Largest area contributions: sg13g2_xor2_1 (22.9 %), sg13g2_nand2_1 (19.0 %), sg13g2_xnor2_1 (15.2 %).
- Total area: 190.512 um2.
- Worst input-to-output path: a[4] -> y[0], data delay 0.565 ns (5 cells, arrival 2.565 ns, slack 5.435 ns).
- Activity: 28669 toggles over 61 annotated pins (`boolmix/pdk_control/activity.json`); power report in `boolmix/pdk_control/power.json`.

## Checking this record

```
python3 flow/benchmark/run_benchmark.py --record <this record> --check
```

re-verifies every input and artifact hash and recomputes the selection, counts, areas, delays, energy and
ratios from the saved evidence and the inputs without running synthesis, simulation or STA; it writes
nothing. Adding `--record-local` checks the record directory alone, without the PDK or the other inputs.

## Reproduction

```
PDK_ROOT=<dir containing the variant> python3 flow/benchmark/run_benchmark.py --config flow/benchmark/configs/sg13g2-compare.json --record <new record dir>
```

`flow/README.md` ("Configured comparisons") describes the configuration and its limits.
