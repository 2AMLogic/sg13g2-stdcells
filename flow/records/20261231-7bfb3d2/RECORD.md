# add8 routed on the tie-column LEF (issue #565)

**Routing verdict: `pass`.** DRC is reported separately below.
Produced by `flow/add8-route/run.py` on `7bfb3d2`; the figures are
in `route.json`. Append-only: a later run gets a new `records/<id>/`.

```
PDK_ROOT=<dir containing ihp-sg13g2> python3 flow/add8-route/run.py --record <new id>
```

Input netlist: the own leg of [`../20261231-b7c841a`](../20261231-b7c841a/RECORD.md),
85 instances: sg13g2_a21oi_1 x8, sg13g2_inv_1 x24, sg13g2_nand2_1 x30, sg13g2_nor2_1 x19, sg13g2_o21ai_1 x4.
OpenROAD `26Q3-1510-g6cb3f2b704`, KLayout 0.30.12, `klt 0.10.18.dev3+g0f00d46a4054`,
IHP-Open-PDK `ihp-sg13g2` `0.3.0` (store `b3943b5757f106b62bf54d3477f76e4ea6deed9ff3e9772dab598e03b9f4b863`).

## Place and route

| Quantity | Value | Source |
|---|---|---|
| Placed instances | 85 | `ROUTE instances` in the log; DEF `COMPONENTS` |
| Instance names and masters equal the recorded netlist | True | `add8.placed.def` against the recorded `add8.v` |
| Rows occupied / in floorplan | 10 / 10 | DEF `ROW` and component y |
| Placement legal | True | `check_placement` |
| Core area (um2) | 1227.744 | OpenDB core rectangle |
| Die area (um2) | 1676.8584 | OpenDB die rectangle |
| Instance area (um2) | 931.392 | sum of LEF master width x height |
| Instance / core area | 0.7586 | the two rows above |
| Standard-cell pins / without access point | 243 / 0 | `pin_access`: `#stdCellPinCnt`, `#stdCellPinNoAp` |
| Signal nets / unrouted | 102 / 0 | non-supply nets with two or more terminals; those without a wire (`route.tcl`) |
| Detail routing completed | True | `DRT-0198` |
| Final detailed-router violations | 0 (count) / 0 (report) | `detailed_route_num_drvs`; `route.drc.rpt` |
| Routed wirelength (um) | 1644.0 | last `Total wire length` in the log |

Orientations: {'FS': 41, 'N': 44}. Gaps between horizontal
neighbours, in 0.42 um sites (gap: pairs): {'0': 42, '2': 8, '3': 6, '4': 6, '5': 2, '6': 5, '7': 2, '8': 3, '10': 1}.

## DRC on the streamed layout

`add8.gds` (sha256 `d05178f84eb3bbb83be545e5f2e64bc268676419305489e12b75193c88355aea`): routed DEF with each LEF macro replaced by its drawn tie-column cell; every LEF pin rectangle lies on that cell's Metal1.

| Deck | Result |
|---|---|
| curated `sg13g2` (`drc-curated.json`) | violations, 9 violations (nwell.width.1 x2, psd.space.1 x7), 9 of them across a row boundary |
| PDK maximal (`drc-maximal.json`) | violations, 9 violations (NW.a x2, pSD.b x7), 9 of them across a row boundary; negative control passed |

## Scope

- **No power grid.** No PDN, tapcells, fillers, endcaps or `global_connect`: the
  cells' VDD and VSS rails join only where placed cells abut them, gaps are
  left empty, and no supply is delivered or checked.
- One netlist, one floorplan, one placement seed. It
  covers the cell pairs and offsets this placement exercises and no others.
- No LVS, parasitic extraction, post-route timing or power; no comparison with
  a baseline library. This is not a verdict on any row of spec 0001.

## Inputs (sha256)

| File | sha256 |
|---|---|
| `$PDK_ROOT/ihp-sg13g2/libs.ref/sg13g2_stdcell/lef/sg13g2_tech.lef` | `a12fecdead5721dc3bd14fb75bd0915c61afba064e38af8c7b69d59d9da05080` |
| `$PDK_ROOT/ihp-sg13g2/libs.tech/klayout/tech/drc/rule_decks/sg13g2_maximal.drc` | `9516612355c2d96aaffd15281727816b52cda43beffbcc54df42488aaac812db` |
| `$PDK_ROOT/ihp-sg13g2/libs.tech/klayout/tech/sg13g2.map` | `7a359ddacd8f4517b5986e6cc46c436ba2232aaf6951f7d0f2849c920f338207` |
| `flow/add8-route/route.tcl` | `1396d279b81d38800b36ec359062350a2ceb5740bd6be9679a078d060b94ddf1` |
| `flow/add8-route/run.py` | `979be6507c760301877f396aef369adc6fa6a3f11342a2756b0310a2c32b6d9d` |
| `flow/add8-route/stream.py` | `8c603f4a4d304f6b71e2e13a0a2d03e1d7f403f0b828bdef6f26fee415a99fb3` |
| `flow/records/20261231-b7c841a/own/add8.v` | `a2e21073400fdfab0ed35b1df57f5f6f84e49c28189a672bfe9cdad922ead45c` |
| `layout/pilot/abuttable/gds/sg13g2_nand2_1.gds` | `12f5c03f36eda8245819d88932b902fb7cb243a664ecc76ecb41a589a55b09ba` |
| `layout/pilot/drc/sg13g2_maximal.categories.txt` | `39d118cb6cca7dd57859a46c59c9d1fb9ca759d3ba3a72b3c25e136018769915` |
| `layout/tie/control/gds/sg13g2_a21oi_1.gds` | `bd10983d25cd36ba8e8eac0d90cb70e2e8c6f32972a13df5fbbee034fb02b464` |
| `layout/tie/drc/sg13g2_a21oi_1.maximal.request.json` | `ca946c83dbc5683970b89c30e6364f82cdf82567b61eadf5e0b49af29777969a` |
| `layout/tie/gds/sg13g2_a21oi_1.gds` | `c2cf826daa0b4e9928258d1508bce596d43c0e1ca34ec8b428d6b3a9c46cead7` |
| `layout/tie/gds/sg13g2_inv_1.gds` | `0ceae59f8f160fb996cffe2e5479004f5ca074fa5faec4bf18d3b00bcbd3ed97` |
| `layout/tie/gds/sg13g2_nor2_1.gds` | `592120c8c6212209bb201af323b6c7043e6fc3a845d49e4b5181162201a456c2` |
| `layout/tie/gds/sg13g2_o21ai_1.gds` | `8cdef0111794192e8d631f9b22a5e82767d2af64bc60e5559edebb106eabe960` |
| `views/sg13g2_stdcells_add8_tie.lef` | `e881c5359ee36267f82c5d528f255a1f2619583c024b944c9a0be52ba00d222d` |
| `views/sg13g2_stdcells_add8_tie_tt_1p20v_25c.lib` | `570b88cd16f260bbee6d72d5fa0e14f6f57dbe92b39e3ebf0080adf56d429fe1` |
| `views/sg13g2_stdcells_add8_tie_tt_1p20v_25c.lib.provenance` | `b5986373b72143a30cf7f2c57bc3353fc444fddc2756a077b8325320e39b5f0c` |
