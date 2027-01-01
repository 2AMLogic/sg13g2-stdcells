# add8 routed on the row-setback LEF (issue #572)

**Routing verdict: `pass`.** DRC is reported separately below.
Produced by `flow/add8-route/run.py` on `9f0018d`; the figures are
in `route.json`. Append-only: a later run gets a new `records/<id>/`.

```
PDK_ROOT=<dir containing ihp-sg13g2> python3 flow/add8-route/run.py --views row-setback --record <new id>
```

Input netlist: the own leg of [`../20261231-b7c841a`](../20261231-b7c841a/RECORD.md),
85 instances: sg13g2_a21oi_1 x8, sg13g2_inv_1 x24, sg13g2_nand2_1 x30, sg13g2_nor2_1 x19, sg13g2_o21ai_1 x4.
OpenROAD `26Q3-1510-g6cb3f2b704`, KLayout 0.30.12, `klt 0.10.18.dev58+ge5b93e124d5d`,
IHP-Open-PDK `ihp-sg13g2` `0.3.0` (store `b3943b5757f106b62bf54d3477f76e4ea6deed9ff3e9772dab598e03b9f4b863`).

## Masters and views

The masters are the five verified by [issue #571](../../../layout/row-setback/RECORD.md),
frozen in `flow/add8-route/inputs/row-setback/` with their LEF. The floorplan of
`route.tcl` is unchanged from record `20261231-7bfb3d2`: die 40.74 x 41.16 um,
core 36.54 x 33.60 um; `o21ai_1` is 0.84 um wider, so utilisation rises.
One router setting differs: `pin_access` takes OpenROAD's default number of
access points instead of `-min_access_points 1`, which finds no valid access
pattern for `nand2_1` on these masters (`DRT-0085`).
**Timing data is retained, not measured:** the Liberty's tables are those of the
tie-column view (characterized on the earlier drawings); only cell `area` is
new. The placer and router read it, but no timing figure here follows from it.

## Place and route

| Quantity | Value | Source |
|---|---|---|
| Placed instances | 85 | `ROUTE instances` in the log; DEF `COMPONENTS` |
| Instance names and masters equal the recorded netlist | True | `add8.placed.def` against the recorded `add8.v` |
| Rows occupied / in floorplan | 10 / 10 | DEF `ROW` and component y |
| Placement legal | True | `check_placement` |
| Core area (um2) | 1227.744 | OpenDB core rectangle |
| Die area (um2) | 1676.8584 | OpenDB die rectangle |
| Instance area (um2) | 942.6816 | sum of LEF master width x height |
| Instance / core area | 0.7678 | the two rows above |
| Standard-cell pins / without access point | 243 / 0 | the detailed router's pin access: `#stdCellPinCnt`, `#stdCellPinNoAp` |
| Without access point in the explicit `pin_access` stage | 0 | `#stdCellPinNoAp` |
| Signal nets / unrouted | 102 / 0 | non-supply nets with two or more terminals; those without a wire (`route.tcl`) |
| Detail routing completed | True | `DRT-0198` |
| Final detailed-router violations | 0 (count) / 0 (report) | `detailed_route_num_drvs`; `route.drc.rpt` |
| Routed wirelength (um) | 1545.0 | last `Total wire length` in the log |

Orientations: {'FS': 43, 'N': 42}. Gaps between horizontal
neighbours, in 0.42 um sites (gap: pairs): {'0': 45, '2': 6, '3': 5, '4': 6, '5': 3, '6': 6, '7': 2, '8': 1, '9': 1}.

## DRC on the streamed layout

`add8.gds` (sha256 `3946f05579ab2b470e7688c43439af9065c9eb6afe04f64ab65327a43edba891`): routed DEF with each LEF macro replaced by its drawn row-setback cell; every LEF pin rectangle lies on that cell's Metal1.

| Deck | Result |
|---|---|
| curated `sg13g2` (`drc-curated.json`) | clean, 0 violations (none), 0 of them across a row boundary |
| PDK maximal (`drc-maximal.json`) | clean, 0 violations (none), 0 of them across a row boundary; negative control passed |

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
| `flow/add8-route/inputs/row-setback/sg13g2_a21oi_1.gds` | `fec523967d6f4a5c9566a8708fa6ee490e4f0a86750f9ccf0365aa64db218cd6` |
| `flow/add8-route/inputs/row-setback/sg13g2_inv_1.gds` | `4ec84ff20cb63f2c9b9c0aaccd86a07e7b7729f6d63a8a3dd3247c02acc62722` |
| `flow/add8-route/inputs/row-setback/sg13g2_nand2_1.gds` | `77fc4491d3f12960f36233202c9c8f803757fb7f52e244dfb8c8fdfc8d9aa6fd` |
| `flow/add8-route/inputs/row-setback/sg13g2_nor2_1.gds` | `0d40b209a4714b21428dff4dd7103d5b06a30512eb0ae5c94d18786bddd74ebd` |
| `flow/add8-route/inputs/row-setback/sg13g2_o21ai_1.gds` | `f8b7ca242c631d76a19751a24c71213a46ef54990e48521772f79bbf480c7435` |
| `flow/add8-route/inputs/row-setback/sg13g2_stdcells_add8_setback.lef` | `7b4b2299c7c1fcc6edf6c81d5e82747fb3b32b24308d367b25528a76cebebef1` |
| `flow/add8-route/inputs/row-setback/sg13g2_stdcells_add8_setback_tt_1p20v_25c.lib` | `2bba98c852a1d74e1899ff35efc0c5a0173eb52e20a5955deb12113ca297a14a` |
| `flow/add8-route/inputs/row-setback/sg13g2_stdcells_add8_setback_tt_1p20v_25c.lib.provenance` | `ab21cbded4efaf3cbcdcf9a0c1e3fd03a21e9ee8d46bba274e664e0cff858b06` |
| `flow/add8-route/route.tcl` | `06798729e21f19cba055040f5917420a90d73b367959f6512ba432e4805d148b` |
| `flow/add8-route/run.py` | `e7ed29a66609e8b55a306c174d519b3f9087f7ecbbe5546fb6f957e931a421ac` |
| `flow/add8-route/setback_views.py` | `53757f2dfe6e31ac42b4e9cb8fbf1265e744c483c56dfe05f8f87e6967ce7dbf` |
| `flow/add8-route/stream.py` | `8c603f4a4d304f6b71e2e13a0a2d03e1d7f403f0b828bdef6f26fee415a99fb3` |
| `flow/records/20261231-b7c841a/benchmark.json` | `915eafa58478b9ee7876f4190959aef6980a6c36a78020fdc44082b5489d505f` |
| `flow/records/20261231-b7c841a/own/add8.v` | `a2e21073400fdfab0ed35b1df57f5f6f84e49c28189a672bfe9cdad922ead45c` |
| `layout/pilot/drc/sg13g2_maximal.categories.txt` | `39d118cb6cca7dd57859a46c59c9d1fb9ca759d3ba3a72b3c25e136018769915` |
| `layout/tie/control/gds/sg13g2_a21oi_1.gds` | `bd10983d25cd36ba8e8eac0d90cb70e2e8c6f32972a13df5fbbee034fb02b464` |
| `layout/tie/drc/sg13g2_a21oi_1.maximal.request.json` | `ca946c83dbc5683970b89c30e6364f82cdf82567b61eadf5e0b49af29777969a` |
