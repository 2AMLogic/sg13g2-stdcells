# rtl

Verilog sources.

| File | What it is |
|---|---|
| `add8.v` | 8-bit combinational adder with carry in/out. The benchmark design for the `sg13g2_stdcell` baseline run (issue #9). Combinational only: this library has no sequential cells in scope, so a design with flops could never be remapped onto it. Not the final benchmark choice; if #1 names one it replaces this. |
| `mul4.v` | 4 x 4 unsigned multiplier, clockless. Comparison design for the configured library benchmark (issue #518): carry-heavy, every product bit a wide cone of partial products. |
| `boolmix.v` | Irregular Boolean logic (majority terms, a parity fold, a priority mux), clockless. Second comparison design for the configured library benchmark (issue #518), shaped unlike `mul4.v`. |
