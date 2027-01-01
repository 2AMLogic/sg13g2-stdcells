# design

The cell-family netlist generator (transistor-level SPICE).

## `gen_netlists.py` — PDK-independent static-CMOS generator

Turns a config (process parameters + cell list with boolean output functions)
into deterministic transistor-level SPICE, one `<cell>.spice` per cell. The
engine contains no PDK constants; everything PDK-specific is injected through
the config. stdlib only.

```
# write / check the committed SG13G2 netlists (what CI gates)
python3 design/gen_netlists.py --config layout/example_config.json --out layout/lvs/netlists
python3 design/gen_netlists.py --config layout/example_config.json --out layout/lvs/netlists --check

# write / check a width-scaled fixture set from the same config (the known-bad
# negative-control DUTs of sim/yield/full; also gated by CI)
python3 design/gen_netlists.py --config layout/example_config.json \
    --scale-w 0.5 --fixture-header sim/yield/full/dut-knownbad-header.txt \
    --out sim/yield/full/dut-knownbad --check

# the same for a fixture directory that holds only some of the config's cells
# (the pilot campaign's two known-bad DUTs under sim/yield/dut-knownbad)
python3 design/gen_netlists.py --config layout/example_config.json \
    --scale-w 0.5 --fixture-header sim/yield/dut-knownbad-header.txt \
    --cells sg13g2_inv_1,sg13g2_nand2_1 \
    --out sim/yield/dut-knownbad --check

python3 -m unittest discover -s design/tests   # tests (they use design/example_config.json)
```

`--out` defaults to `<config dir>/netlists`. Exit codes: `0` ok/fresh, `1`
`--check` found changed, missing or stray `.spice` files, `2` invalid config,
function string, flags or fixture header. Output is byte-deterministic (sorted,
no timestamps), so `--check` is a byte compare.

### Width-scaled fixture set (`--scale-w` with `--fixture-header`)

`--scale-w FACTOR --fixture-header HEADER` emits the same cells with every
device `w=` multiplied by FACTOR (a positive decimal or `p/q`; each scaled
width must be a whole number of nm). The scale is applied *after* the finger
counts are chosen, so `ng` — and every other parameter, `l` and `m` included —
is retained: a fixture is the library netlist with its drive current scaled,
nothing else. Because such a set is deliberately not the library, it never
carries the generated header: HEADER is a template of SPICE comment lines
(`*` in column 1, so it can describe the fixture but add no device) in which
`{name}` is the cell name. The two options go together — either alone exits
`2` — so a scaled netlist cannot be written under a header that reads as a
library view, and FACTOR must differ from `1` (also exit `2`): a scale of 1 is
the library, not a fixture set, so no fixture header can be put on the library
itself.

`--cells a,b` restricts a fixture set to those config cells, so a fixture
directory may hold fewer cells than the config does (the pilot campaign's
control covers two of the four cells, the full campaign's all four, from the
one config). `--check` then expects exactly the selected files: the others are
neither missing nor stray when absent, and stray when present. A name the
config does not have exits `2` before anything is written — never a silent
skip — and `--cells` needs the two fixture options: the library netlists are
always the whole config, and write mode prunes what it does not generate. For
the same reason `--cells` needs an explicit `--out` (exit `2` without one): the
default directory is the library's.

### Config contract (`schema_version` 1)

```jsonc
{
  "schema_version": 1,
  "process": {                       // every key required
    "supply_v": 1.0,                 // number; printed in the header comment only
    "l_nm": 100,                     // channel length, nm
    "unit_n_nm": 500, "unit_p_nm": 800,   // unit device widths, nm; must be multiples of the grid
    "grid_nm": 10,                   // optional positive int (default 10): width grid for unit widths and fingers
    "finger_max_n": 1000, "finger_max_p": 1200,  // max width per finger, nm (>= 10; unsplittable widths exit 2)
    "nmos_model": "...", "pmos_model": "...",    // model/subckt name per device
    "nmos_prefix": "XMN", "pmos_prefix": "XMP",  // instance-name prefixes (+ index)
    "vdd_net": "VDD", "vss_net": "VSS",          // rails; also the bulk nets
    "device_params": "w={w} l={l} ng={ng} m=1"   // only {w} {l} {ng} placeholders
  },
  // "sizing": optional output-stage override -- "Output-stage sizing override" below
  "cells": [{
    "name": "demo_a21oi_1", "family": "a21oi", "drive": 1,   // drive: int >= 1
    "inputs": ["A1", "A2", "B1"],                            // port order
    "outputs": {"Y": "!((A1*A2)+B1)"}                        // port name -> function
  }]
}
```

Extra keys (e.g. `library`, `scope`) are ignored, so a port may keep its own
metadata in the same file. Cell names must be unique and every variable in a
function must be a declared input.

**Reserved pin names.** The generator mints internal nodes named `n<digits>`,
`<pin>_b` and `<pin>_i`, so no input/output pin may match `n<digits>` or end in
`_b`/`_i` (case-sensitive; `n`, `nA` are fine), equal `vdd_net`/`vss_net`, or
appear in both `inputs` and `outputs`. `validate()` rejects these naming the cell and pin.

**Function syntax.** `!` not, `*` and, `+` or, `^` xor, parentheses. `*`, `+`
and `^` cannot be mixed at one nesting level without parentheses (no precedence
is assumed). Empty or malformed strings are rejected.

**Topology.** Functions are put in negation normal form; XOR/XNOR and mux
selects use literal-complement structure, with one shared unit inverter per
inverted input. A `!g` output is one inverting stage; a non-inverting output is
an inverting stage (drive `max(1, drive // 2)`) plus an output inverter (full
drive). Device width = unit × stage scale × longest series path through that
device, split into the fewest equal fingers within the finger cap. `unit` is
the process unit width, except for the stage that drives the pin where a
[`sizing.output_stage`](#output-stage-sizing-override-sizingoutput_stage)
override names the cell. Devices on one gate net share its largest finger
count if every width divides into that many fingers on the process grid.
Otherwise each device keeps its own count. A device an `output_stage`
override with `keep_fingers` sizes has one more limit on the shared count
(below). The layout draws the resulting
netlist finger counts and total widths.

**Mux tree (optional cell key `"topology": "mux_tree"`, issue #496).** The
cell's inputs are `A0 A1 A2 A3 S0 S1` in that order and its one output must be
`A[2*S1 + S0]`, checked by truth table. It is drawn as two inverting 2:1 stages
selected by `S0`, a third selected by `S1` that drives the pin, and one unit
inverter per select. Each stage is `!((!s*a) + (s*b))` as one gate. Every device
is one unit wide times its stage scale (the pin's stage takes `drive` and any
`output_stage` override), **without** the series-path stack compensation above.

**Split series stacks (optional cell key `"split_stacks": true`, issue #573).**
A series stack whose devices have F > 1 fingers is written as F one-finger
stacks side by side, each device `w / F` wide with `ng=1`, each stack with its
own internal nodes. Pins, function and total width per gate are unchanged;
internal-node parasitics are not those of the strapped stack. A layout then
needs no wire joining the fingers' internal nodes. A cell with no folded series
stack, a series node whose devices differ in finger count, or a series node that
a gate reads (as between the stages of a multi-stage cell), is refused.

**Netlist shape.** `.subckt <name> <inputs> <sorted outputs> <vdd> <vss>`; one
device line per transistor: `<prefix><i> d g s bulk model <device_params>`.

### Output-stage sizing override (`sizing.output_stage`)

Optional. `process.unit_p_nm` sizes every PMOS in the library; the override
replaces it for **the stage that drives an output pin** of the cells it
selects, and for nothing else, so one family's pull-up can be widened without
touching its input inverters or any other cell.

```jsonc
"sizing": {
  "output_stage": {
    "cells":    { "s5l_nand3_1": { "unit_p_nm": 1680, "keep_fingers": true } },  // selected by cell name
    "families": { "nand4":       { "unit_p_nm": 1680 } }    // selected by family
  }
}
```

- **Which device.** A `!g` output is driven by its inverting stage, and that
  stage's PMOS takes the width. A non-inverting output is driven by its
  output inverter: the override applies to that inverter's PMOS, while the
  internal stage (the `<pin>_i` stage) keeps the process unit width. An
  inverted input's inverter (the `<pin>_b` one) always keeps it. `unit_n_nm`
  does the same for the selected stage's NMOS; each width key is optional and
  at least one is required.
- **Scaling.** The drive and stack compensation apply on top (width =
  override × stage scale × longest series path), and the result is
  finger-split like any other width. A `--scale-w` fixture set scales the
  overridden widths too, after the fold.
- **Fingers.** By default an overridden device shares its gate's finger
  count like any other, so an override can fold it into narrower fingers than
  the override width alone would need. `"keep_fingers": true` beside the
  widths stops that: the device takes a larger count from the other devices
  on its gate only while its fingers stay at least as wide as the override
  width's own fold (the fewest fingers within the cap). Under a 1200 nm cap
  1680 nm folds to 840 nm fingers, so with the key a 1680 nm device beside a
  three-finger NMOS stays at two fingers instead of becoming three of 560 nm,
  while a 3360 nm device beside a four-finger NMOS becomes four of 840 nm.
  The other devices on the gate may still take its count. The key is opt-in
  because unequal counts on a gate can cost a routing track: a cell that
  places on the shared count may not place without it.
- **Validation**, in `validate()`, so both generators refuse the same way
  (exit `2`): the width is a positive integer on the process grid;
  `keep_fingers` is a boolean; a `cells`
  key names a cell of the config and a `families` key a family of it. Every
  level accepts only its own keys, so a misspelt key, an empty override, an
  empty selector map or an empty `output_stage` is refused rather than sizing
  nothing silently.
- **Both forms naming one cell is a conflict, refused.** A cell is sized by a
  cell selector or by a family selector, never by both.

`layout/gen_layouts.py` reads the same devices through `build()`: a resized
cell is drawn with the wider pull-up, or refuses naming the limit as any
other cell does (exit `3`). `layout/gen_controls.py` validates the whole
config and resolves the override for each control's base cell before renaming
it; a resize that changes the column count of a strip drawn with a recorded
forced profile is also refused (exit `3`), naming the control and both counts.

### Scope

`example_config.json` is a test fixture, not a catalog: `design/tests/` loads
it to exercise every topology the engine supports, against a made-up process
(`demo_nmos` / `demo_pmos`, 100 nm / 1.0 V) chosen to be obviously not SG13G2.
The tests parse generator output in memory, so nothing is committed under the
default `--out` for it and no `design/netlists/` directory exists.

This repo's SG13G2 cell config is `layout/example_config.json`. Its generated
netlists are the ones committed, at `layout/lvs/netlists/` — the reference
netlists LVS compared against — and those are what CI gates for freshness,
together with the two fixture sets derived from them, every `w=` halved: the
full campaign's four cells (`sim/yield/full/dut-knownbad/`) and the pilot
campaign's two (`sim/yield/dut-knownbad/`, a `--cells` subset). Nothing here
states an area or energy result.

`design/tests/fixtures/s5l_output_pmos.json` is a second fixture, for the
output-stage override: the 40-cell catalog of 2AMLogic/sg13cmos5l-stdcells
(`design/cells.json` at `d4fe5b8`) with that library's process and one-track
row, and the `sizing.output_stage` override that takes the output PMOS of its
NAND3, NAND3B and NAND4 to 1680 nm. Its `_source` names the upstream revision.
Both generators' tests read it, so the netlist and the layout are checked
against the same override.
