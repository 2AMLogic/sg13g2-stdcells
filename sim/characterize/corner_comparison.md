# Corner comparison: `cell_rise` and `cell_fall`

Written by `python3 -m sim.characterize.compare_corners --write`; do not edit.

| Corner | View | Record | klt | Settling window (source) |
| --- | --- | --- | --- | --- |
| TT | `views/sg13g2_stdcells_add8_own_tt_1p20v_25c.lib` | `20261228-084638-2de5e05` | `0.10.4.dev57+gc10ca4b5f898` | 3 ns (`sim/characterize/request.py` at commit 2de5e05) |
| FF | `views/sg13g2_stdcells_ff_1p32v_m40c.lib` | `20261229-225052-edfd20b` | `0.10.4.dev57+gc10ca4b5f898` | 3 ns (the record) |
| SS | `views/sg13g2_stdcells_ss_1p08v_125c.lib` | `20261229-212611-edfd20b` | `0.10.4.dev57+gc10ca4b5f898` | 3 ns (the record) |

Points compared (cell, arc, table, slew, load): 250.
Points where SS is not slower than TT or FF is not faster: 0.

- FF / TT delay ratio over all points: 0.567 to 0.792.
- SS / TT delay ratio over all points: 1.275 to 1.667.
