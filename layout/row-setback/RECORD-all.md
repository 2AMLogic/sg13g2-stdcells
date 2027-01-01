# All 17 tie-column masters, safe across offset rows (issue #573)

Append-only. This record redraws the twelve column cells that `RECORD.md`
(issue #571, the five `add8` masters) left, and sweeps all 17 together. It edits
no earlier report. Produced 2027-01-01 on `af5634e` plus this change.

## The cells

`rest/config.json` (eleven cells) is `config.json`'s `process` and `layout`
blocks (row edge setback 310 nm, NMOS strip at 280 nm). `a22oi/config.json` is
the same with the NMOS strip at 360 nm: at 280 nm its census stage order did not
route. Cells and stage orders are those of `../tie/config.json`,
`../tie-maze/config.json` and `../tie-closure/config.json`, except:

* `inv_2` and `inv_4` take the maze plan (`stage_order`), which the setback needs;
* `nand3_1` and `nand4_1` set `split_stacks` (below).

Widths are the drawings named above; placement area is width × 3.36 µm. The
five #571 masters are listed with their values from `RECORD.md`.

| Cell | Old width (nm) | New width (nm) | Old area (µm²) | New area (µm²) | Reports in | New GDS sha256 (first 16) |
|---|---:|---:|---:|---:|---|---|
| `sg13g2_inv_1` | 2100 | 2100 | 7.0560 | 7.0560 | `.` | `4ec84ff20cb63f2c` |
| `sg13g2_nand2_1` | 2940 | 2940 | 9.8784 | 9.8784 | `.` | `77fc4491d3f12960` |
| `sg13g2_nor2_1` | 4200 | 4200 | 14.1120 | 14.1120 | `.` | `0d40b209a4714b21` |
| `sg13g2_a21oi_1` | 5040 | 5040 | 16.9344 | 16.9344 | `.` | `fec523967d6f4a5c` |
| `sg13g2_o21ai_1` | 4620 | **5460** | 15.5232 | 18.3456 | `o21ai/` | `f8b7ca242c631d76` |
| `sg13g2_inv_2` | 2940 | 2940 | 9.8784 | 9.8784 | `rest/` | `5da618785252510d` |
| `sg13g2_inv_4` | 4200 | 4200 | 14.1120 | 14.1120 | `rest/` | `8e0a09ab7a0556d1` |
| `sg13g2_nand2_2` | 4200 | 4200 | 14.1120 | 14.1120 | `rest/` | `45cded517378528e` |
| `sg13g2_nand3_1` | 5040 | 5040 | 16.9344 | 16.9344 | `rest/` | `faa8d621e4ca0d99` |
| `sg13g2_nand4_1` | 6300 | 6300 | 21.1680 | 21.1680 | `rest/` | `e1b3e9b18c8cbeb4` |
| `sg13g2_nor2_2` | 6300 | 6300 | 21.1680 | 21.1680 | `rest/` | `1c4a601275c58cf0` |
| `sg13g2_nor3_1` | 5460 | 5460 | 18.3456 | 18.3456 | `rest/` | `0779990836103814` |
| `sg13g2_a22oi_1` | 6300 | 6300 | 21.1680 | 21.1680 | `a22oi/` | `289f8f9853e92165` |
| `sg13g2_and2_1` | 4200 | 4200 | 14.1120 | 14.1120 | `rest/` | `a247a783ce38bd12` |
| `sg13g2_or2_1` | 5040 | 5040 | 16.9344 | 16.9344 | `rest/` | `6f3c57a061158e0e` |
| `sg13g2_or2_2` | 5880 | 5880 | 19.7568 | 19.7568 | `rest/` | `c151017a44764b1e` |
| `sg13g2_buf_1` | 3360 | 3360 | 11.2896 | 11.2896 | `rest/` | `45711d4ebbc8058d` |
| **17 cells** | 78120 | 78960 | 262.4832 | 265.3056 | | |

The one width change is `o21ai_1`'s, from #571. No LEF or Liberty view is
emitted here, and `views/` and the earlier area comparisons are unchanged.
Logic, pin names, total device widths, the 3360 nm row and the 420 nm grid are
unchanged. Pin positions inside the redrawn cells moved.

## `nand3_1` and `nand4_1`: the series stacks are split

With the strapped netlist `nand4_1` did not route at the setback in any setting
tried (every valid gate order at two fingers, several router schedules, wider
gate pitches, and shorter or more numerous fingers), and `nand3_1` routed only
wider than before or with a shorter minimum well tie. The setback lowers the
PMOS strip by 220 nm, and with it the Metal1 straps down from VDD, which leaves
less height for the horizontal wires.

`split_stacks` (`design/README.md`) draws an F-finger series stack as F
one-finger stacks side by side. The NMOS devices go from three (`nand3_1`) or
four (`nand4_1`) of two fingers to six or eight single-finger devices of half
the width, and the two stacks share no internal node, so no Metal1 strap joins
them. **This is a netlist change**, recorded in
`rest/lvs/netlists/sg13g2_nand3_1.spice` and `sg13g2_nand4_1.spice`: same
function, same total width per gate, different internal-node parasitics and
delay arcs. It has not been simulated; characterization of these two cells has
to use the new netlists.

## Standalone checks

Each of the twelve is `clean` with zero violations on both decks (`*/drc/`) and
`match`, zero errors, `body_verification` `verified` in LVS (`*/lvs/`);
`power_connectivity` is `unchecked` (not applicable to a `subckt-call`
reference). The maximal negative controls are the shipped cell (`inv_2`,
`inv_4`) or the `../tie-maze/control/` drawing (`../tie-closure/control/` for
`nor3_1`). With the five reports of `RECORD.md`, that covers the 17 GDS the
sheets place.

## The sweep

`sweep.py --all` composes the same seven sheets as #571, with the same
orientations, reflection argument and offset rule (`sweep.py` docstring), over
all 289 ordered pairs, self pairs included. Bounds for this geometry: the drawn
shapes overhang a footprint by 130 nm on the left and 0 on the right, the reach
is 1800 nm, so 5 clear sites (2100 nm) are swept past touching on each side.

* Cross-row: every offset of B from -(wb + 5) to wa + 5 sites of 420 nm; the sum
  over the pairs of (wa + wb) / 420 + 11 = 9571 placements per sheet,
  38284 over the four cross-row sheets. A is upright and B is `FS` or `S`; the
  placements with A mirrored are reflections of these.
* Same row: `side`, `side_rm` (B mirrored), `side_ml` (A mirrored), 289 each.
  Both mirrored is the reflection of the upright (B, A).
* Every origin is a multiple of 420 nm and every cell width and the row height
  are too, so each pin stays on the grid in every placement.

`all/coverage.json` holds expected and measured counts per sheet and each
sheet's GDS hash.

| Sheet | Rail | B | Expected | Measured | Curated | Maximal |
|---|---|---|---:|---:|---|---|
| `vdd_fs` | VDD | FS | 9571 | 9571 | clean | clean |
| `vdd_s` | VDD | S | 9571 | 9571 | clean | clean |
| `vss_fs` | VSS | FS | 9571 | 9571 | clean | clean |
| `vss_s` | VSS | S | 9571 | 9571 | clean | clean |
| `side` | same row | N \| N | 289 | 289 | clean | clean |
| `side_rm` | same row | N \| FN | 289 | 289 | clean | clean |
| `side_ml` | same row | FN \| N | 289 | 289 | clean | clean |

The offset negative control is `control/seam_old.gds` of `RECORD.md`: every
maximal sheet request takes it, expecting `NW.a` and `pSD.b`, and all seven
passed.

## Provenance

* klt `0.10.18.dev58+ge5b93e124d5d`.
* Maximal deck `sha256:9516612355c2d96aaffd15281727816b52cda43beffbcc54df42488aaac812db`,
  KLayout application `0.30.12` (klt warns: it was tested against `0.30.14`),
  categories `../pilot/drc/sg13g2_maximal.categories.txt`.
* Curated deck `sha256:ab07a18805eeeba05be85895e1f7f657cf6e1a67bb6850dd9d7f435c39c7756f`,
  KLayout module `0.30.14`.

## What is not established

* The routed `add8` on these masters, its LEF and Liberty views (#572). The
  existing `views/` describe the `../tie/` drawings, not these.
* Three or more rows at once, or more than two cells in a placement.
* ERC, parasitic extraction, timing and simulation of these drawings; the PDK's
  split deck.

## Reproduce

From the repository root, `PDK_ROOT` holding `ihp-sg13g2`:

```sh
B=layout/row-setback
for d in $B/rest $B/a22oi; do
  python3 layout/gen_layouts.py --config $d/config.json
  python3 layout/run_lvs.py --config $d/config.json --out $d/lvs
  for g in $d/gds/*.gds; do n=$(basename $g .gds)
    klt drc $g --deck sg13g2 --top $n --format json -o $d/drc/$n.json
    (cd $d/drc && klt drc $n.maximal.request.json --format json)
  done
done
python3 $B/sweep.py --all --run   # sheets, coverage.json, then both decks on each
```

The sheet GDS under `all/` (about 112 MB per cross-row sheet) are not
committed; CI regenerates them and compares each report's input hash. The
maximal deck took about 9 minutes per cross-row sheet on the producing host.
`python3 $B/sweep.py --tiles REPORT` names the placement of each violation.
