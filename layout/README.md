# layout

GDS, DRC/LVS reports, and the cell layout generator.

## `gen_layouts.py` — PDK-independent static-CMOS layout generator

Turns the same config `design/gen_netlists.py` reads, plus a `layout` block, into
one deterministic GDSII file per cell. Devices come from `gen_netlists.build`, so
layout and netlist agree by construction. The engine holds no PDK constants:
row height, pitch, layer map and every design rule come from the config. Python
stdlib only (it imports `design/gen_netlists.py` by relative path, so a sibling
pins both files).

```
python3 layout/gen_layouts.py --config layout/example_config.json           # write layout/gds/*.gds
python3 layout/gen_layouts.py --config layout/example_config.json --check   # freshness
python3 layout/gen_abstracts.py --config layout/example_config.json           # views/sg13g2_stdcells.lef + Liberty areas
python3 layout/gen_abstracts.py --config layout/example_config.json --check   # freshness
python3 -m unittest discover -s layout/tests                                # tests
python3 layout/run_lvs.py --config layout/example_config.json               # LVS -> layout/lvs/
python3 layout/run_erc.py --config layout/example_config.json               # ERC -> layout/erc/
klt drc layout/gds/sg13g2_inv_1.gds --deck sg13g2                           # DRC
```

`--out` defaults to `<config dir>/gds`. Exit codes: `0` ok/fresh, `1` `--check`
found changed, missing or stray `.gds`, `2` invalid config, `3` a cell cannot be
placed, or its finished drawing breaks one of the config's own rules (stderr
names the cell and the reason; no GDS is written for any cell).
Output is byte-deterministic (own GDSII writer, zero timestamps, sorted shapes),
so `--check` is a byte compare.

## `gen_abstracts.py` — LEF abstract and Liberty placement areas (issue #510)

Reads the same config and the committed `gds/*.gds` it produced (never the
placement engine) and writes `views/sg13g2_stdcells.lef`: one `SITE` (gate
pitch × row height) and one `MACRO` per cell whose `SIZE` is the supply rails'
span, whose `PIN` ports are the drawn Metal1 of each labelled net, and whose
`OBS` is the Metal1 no label touches. Nets are attributed through Metal1 /
Cont / GatPoly connectivity (same-layer contact, or a Cont between layers; a
Metal1 crossing over poly is not a contact, and diffusion is not a conductor
here — a strip runs through every node of its device). The same run inserts
`area : <width × height>;` as the first attribute of every configured cell in
the in-house TT Liberty and leaves every other byte alone; `--check` rebuilds
both in memory and writes nothing. Exit codes as for `gen_layouts.py`, with `3`
naming a cell that cannot be abstracted (a pin without labelled Metal1, rails
off the row or the site grid, a component carrying two labels). The abstract is
checked against its own stream before it is written or compared
(`check_geometry`: ports covered by their net's Metal1, obstructions on drawn
Metal1 and clear of every port, all Metal1 accounted for); the tests attack
that check with shifted ports. Stdlib only. The contract and the regeneration
sequence are in [views/README.md](../views/README.md).

### Config contract (`schema_version` 1)

The `process` and `cells` objects are exactly `design/README.md`'s contract. The
`layout` object adds (all required positive ints, nm, except `layers`):

```jsonc
"layout": {
  "row_height_nm": 3360,       // cell height; rails are centred on y=0 and y=row height
  "gate_pitch_nm": 420,        // even; poly pitch = node pitch; cell width = (columns+2) * pitch
  "routing_grid_nm": 420,      // optional (issue #494): the grid of every pin label; the pitch when omitted
  "nwell_to_edges": true,      // optional (issue #494): the first and last well run reach the cell edges
  "channel_tracks": 1,         // max Metal1 tracks on the channel floor (more -> exit 3); a run on the gate pads' row is not counted
  "n_diff_y0_nm": 400,         // bottom of the NMOS diffusion
  "p_diff_top_margin_nm": 400, // PMOS diffusion top sits this far below the row top
  "layers": {                  // [layer, datatype], all required
    "nwell": [..], "activ": [..], "gatpoly": [..], "psd": [..], "nsd": [..],
    "cont": [..], "metal1": [..], "metal1_label": [..]
  },
  "rules": {                   // minimum rules used to place shapes
    "poly_width_nm",           // even: a gate stripe is centred on its column
    "poly_space_nm", "poly_endcap_nm", "poly_to_activ_nm",
    "cont_nm", "cont_space_nm", "activ_enc_cont_nm", "poly_enc_cont_nm",
    "m1_width_nm", "m1_space_nm", "rail_width_nm",
    "nwell_enc_pactiv_nm", "nwell_enc_nactiv_nm", "activ_space_nm",
    "sd_enc_activ_nm", "psd_space_nm", "nwell_space_nm",
    "cont_to_poly_nm", "m1_enc_cont_nm", "m1_min_area_nm2"   // optional (issue #494), see below
  }
}
```

Every key in that block is required and a positive int (nm) except `layers`
and the three marked optional: `routing_grid_nm`, `nwell_to_edges` (true or
false) and the last three rules. A config that omits an optional key draws
exactly what it drew before the key existed.

Every layer in the block is required, including `nsd` (issue #80): each cell
draws an n-well tap, and the sg13g2 deck derives a well tie as
`activ & nsd`, so there is no configuration in which the generator does not
need it. A config without `layout.layers.nsd` is a config error -- exit `2`
naming `nsd`, before any placement work -- not a placement outcome.

The two rules the taps added (issue #73):

* `nwell_enc_nactiv_nm` -- n-well enclosure of the well-tie n+ diffusion
  (sg13g2 `nwell.enclosing.nactiv.1`, 0.24 um). A different rule from
  `nwell_enc_pactiv_nm` (`nwell.enclosing.pactiv.1`, 0.31 um); the n-well top
  edge is placed from this one, so reusing the looser p+ value cannot hide
  which rule actually governs the tie.
* `activ_space_nm` -- diffusion-to-diffusion space (`activ.space.1`, 0.21 um),
  the tap band's clearance from the device strips. The band's *height* stays
  derived (`cont_nm + 2 * activ_enc_cont_nm`), so it is not a config key.

The two rules the notch predicate added (issue #86):

* `psd_space_nm` -- p+ implant space-or-notch (`psd.space.1`, 0.31 um), the
  PMOS strip's implant notch minimum. The deck models no `nsd` space rule, so
  there is deliberately no `nsd_space_nm`: the NMOS strip's implant has
  nothing to violate, which is what makes the notch check strip-asymmetric.
* `nwell_space_nm` -- n-well space-or-notch (`nwell.space.1`, 0.62 um), the
  widest notch minimum the generator bridges (it never emits an n-well notch under it); on the PMOS strip it binds
  wherever `k * gate_pitch_nm` sits between the psd band and 1540 nm.
  Both are required keys: the notch predicate refuses a config that omits one
  (exit `2` naming the key) rather than silently skipping a check.

The keys the PDK's maximal deck added (issue #494; all optional, and none set
by `example_config.json`, whose four cells keep their bytes):

* `routing_grid_nm` -- the grid of every pin label (spec 0001 rows 2 and 4),
  0.42 um for this library. It used to be `gate_pitch_nm` under another name.
  A gate pitch wide enough for `Cnt.f` (see the next key) is not a multiple of
  it, so the two are separate settings: node columns and gates follow the
  pitch, pin labels the grid. An input pad's label reaches the nearest grid
  column by its Metal1 bridge; an output label is a grid point of its net's
  final Metal1; a rail label sits on the first grid column, at the rail centre
  or, where that is off the grid, on the nearest grid row still on the rail. A
  cell with an input, output or rail pin that has no grid point on its Metal1
  does not place (exit `3`). A config that omits the key keeps the earlier
  behaviour, which does not check an input pad without a bridge or a rail
  label against the pitch.
* `cont_to_poly_nm` -- `Cnt.f`, contact on diffusion to gate poly (0.11 um).
  A contact centred on a node column sits `gate_pitch_nm / 2 - poly_width_nm /
  2 - cont_nm / 2` from the gate beside it: 65 nm at the shipped 420 nm pitch,
  so a config that sets the key at 110 refuses that pitch by name, and 510 nm
  is the least pitch that passes. Measured on the finished shapes as well.
* `m1_enc_cont_nm` -- `M1.c1`, Metal1 endcap enclosure of a contact (0.05 um).
  A contact landing is this much wider than its contact on both sides, so a
  wire that ends on the contact may end flush with it: the deck asks for three
  of four sides, or two opposite ones, and that is what the finished-drawing
  check measures. With the key set, a gate pad's Metal1 may also drop toward
  the channel floor, where nothing is in its way, so that its polygon reaches
  the next rule's area.
* `m1_min_area_nm2` -- `M1.d`, Metal1 area (0.09 um2 = 90000). Measured on the
  merged Metal1, each polygon on its own, and a gate pad route under it is
  not offered. The shipped pads' polygons are 0.053 um2 each on
  `sg13g2_nand2_1`.
* `nwell_to_edges` -- not a deck rule: cells abutted along a row are meant to
  share one well, and at 420 nm the rule-derived well happens to reach 40 nm
  past each edge, while a wider pitch leaves it short of them (120 nm at the
  pilot's 580 nm). With the flag the first and last well run reach the edges.
  The generator does not check abutment; the placed fixtures of the NAND2
  pilot and of the shipped settings (`layout/pilot/abut/`, built by
  `layout/pilot/abut.py`) are where it is measured, and both fail there.

Three further keys place the cell beside its neighbours (issue #529; first
used by `layout/pilot/abuttable/config.json`, since #539 by `layout/tie/config.json`
too; both plans take them, the maze-routed one included):

* `tap_column_nm` -- the two body ties leave the rails for a column at the
  cell's left edge; the device columns shift right by this much (before any
  width rounding): the substrate tie beside the NMOS strip, the well tie beside
  the PMOS strip, each strapped to its rail in Metal1. The tie diffusion stands half `activ_space_nm` (rounded
  up to the grid) inside the edge. The PMOS implant reaches the top and right
  edges, and the n-well the top and both sides (past the left edge where the
  well tie's enclosure asks it), so they merge with a neighbour's. In the
  maze-routed plan the two straps are obstacles of the routing, as the rails
  are, and the rail labels move to the first grid column past the devices.
* `tap_implant_enc_nm` (under `rules`; required with `tap_column_nm`) -- the
  tie implant's reach past the tie diffusion, apart from `sd_enc_activ_nm`. The
  substrate tie's p+ implant also reaches the left edge. The tie stands at
  least this far inside the edge. A column too narrow for the tie implant and
  the device implant of the other type to both keep their enclosures is
  refused; neither is clipped. The two tie implants may abut in the channel;
  settings where they would overlap are refused. The n-well ends on the top
  edge, so a `p_diff_top_margin_nm` under `nwell_enc_pactiv_nm` or
  `nwell_enc_nactiv_nm` is refused too. So is a channel in which the n-well,
  reaching down by the larger of those two, would end less than
  `nwell_enc_pactiv_nm` above the substrate tie and NMOS strip (the PDK's
  `NW.d` equals that enclosure; `NW.f`, to the tie, is smaller).
* `cell_width_step_nm` -- the cell width is rounded up to a multiple of this,
  whatever the gate pitch. At 420 it keeps a neighbour's pins on the grid.

A fourth, `psd_min_area_nm2` (under `rules`, issue #539), is `pSD.k`, the p+
implant's minimum area, which the curated deck models as `psd.area.1`. With
`tap_column_nm` the substrate tie's p+ implant is a polygon on its own, and on
a short NMOS strip it can fall under the minimum at any enclosure the column
fits: at the #529 settings (310 / 30 nm) a 500 nm strip leaves it 440 x 560 nm,
246400 nm2, under the 250000 nm2 the PDK asks. The generator refuses that,
naming the `tap_implant_enc_nm` that would meet the minimum and the column it
needs; the config author sets both. Without the key the generator does not
measure it, and without `tap_column_nm` the key does nothing.

A fifth, `well_tie_min_height_nm` (under `rules`, issue #545), keeps the well
tie at least that tall. The tie is otherwise as tall as the PMOS strip, and on
a 400 nm strip it is 300 x 400 nm, 120000 nm2, under the maximal deck's `Act.d`
(0.122 um2); the n-well, reaching down from the strip, also ends higher than a
taller neighbour's, and the maximal deck flags `NW.d` at that step. With the key
the tie grows toward the channel, and the n-well bottom is drawn where a PMOS
strip that tall would put it, so the two cells share one well line. It does
nothing without `tap_column_nm`, or on a strip already that tall.

A sixth, `nwell_edge_strip_nm` (under `rules`, issue #550), is the other side of
that line, for a PMOS strip deeper than the value: the well tie, and the n-well
and PMOS implant that reach the cell edges, stay at the line of a strip that
tall, and the deeper part of both stands back around the strip itself. The cell
is widened until that part ends half `nwell_space_nm` inside the right edge, so
a mirrored copy does not notch the well. Maze plan (`stage_order`) only; the
pattern plans refuse such a strip.

A seventh, `row_edge_setback_nm` (under `rules`, issue #571), lets rows offset
in x abut. The n-well otherwise ends on the top row edge, so two rows' wells and
PMOS implants meet across VDD in a sliver or a slot whenever their cells do not
line up (`NW.a`, `pSD.b`). With the key the n-well ends that far under the edge
and the implant stops at its enclosure of the PMOS strip; at half
`nwell_space_nm` the two rows' wells stand a whole space apart. It is refused
where it would leave the well under its enclosure of the strip. Maze plan with
`tap_column_nm` only.

`tap_column_nm`, `tap_implant_enc_nm`, `well_tie_min_height_nm`,
`nwell_edge_strip_nm`, `row_edge_setback_nm` and `cell_width_step_nm` must be
multiples of the process grid, so that no contact leaves it. With
`tap_column_nm` the finished cell is also measured against a copy of itself,
moved along the row and mirrored about each of its four edges. It is refused
if poly, diffusion or a contact would touch across an edge, if Metal1 would
join other than one supply to itself, if psd would overlap nsd, or if the two
together break a `DRAWN_RULES` width or space. Cells unlike each other are not
checked; `layout/pilot/abut.py --set tie` is where the tie cells are placed
beside the #529 `nand2_1` and the decks grade that.

`sd_enc_activ_nm` already sets what `pSD.i` asks (p+ implant enclosure of a
PMOS gate, 0.30 um): the pilot sets it to 300. `pSD.j` (p+ implant space to an
NMOS gate, 0.30 um) is met by the same value through the substrate tap: its
implant ends `sd_enc_activ_nm` below the NMOS diffusion. A tap band stays
where the diffusion and poly spaces put it while the device implant stops short
of it. Where the implant would reach the band (which refused the config before
#494), the band moves off its rail to one contact enclosure inside its own
implant. So a config that placed before keeps its tap positions, including one
whose band has less than that enclosure.

Before a cell is accepted, its finished shapes are merged per layer and measured
against the widths and spaces above (`DRAWN_RULES`, issue #483): the width of
`gatpoly`, `metal1` and `cont`; the space, notches included, of `gatpoly`,
`metal1`, `cont`, `activ`, `psd` and `nwell`; and `gatpoly` to `activ`,
plus `cont` to `gatpoly` where `cont_to_poly_nm` is set. Distances are
Euclidean, so two shapes that only face each other corner to corner count.
Where `m1_enc_cont_nm` or `m1_min_area_nm2` is set, the merged `metal1` is
measured against it too (above). A pairing that breaks a rule is passed over like one that does
not fit. If no other pairing places, exit `3` names the rule, the measured
distance and its position. Enclosures, `poly_endcap_nm` and `rail_width_nm` are
not measured there.

Also refused there, though it is no width or space (issue #495): a gate over
a side edge of the merged diffusion, so that two diffusion heights lie under
one gate. The device extracted there is neither of the two drawn -- no DRC
rule sees it, and LVS reports its `l` and `w` as wrong. Exit `3` says that two
diffusion heights lie under one gate and where the edge is, and the pairing is
passed over like one that breaks a rule. It is measured on the merged shapes:
a gate over two diffusion rectangles that merge into one height under it is
not refused.

### Placement model and its limits

One NMOS and one PMOS diffusion strip, Metal1 only. A device of F fingers (the
`ng` from `design/gen_netlists.py`) is F adjacent poly columns on the strip,
alternating source and drain; the columns of one device are joined by a poly bridge
below the NMOS diffusion (`poly_width_nm` tall, `poly_to_activ_nm` clear of it) and
share one gate contact. The layout draws the counts chosen by
`design/gen_netlists.py`. Devices on a gate share its largest count when every
width divides into that many fingers on the process grid. Otherwise each keeps
its own legal count (issue #170). A pair occupies a block of `max(n, p)`
columns. The shorter device occupies the first columns. Its tail diffusion
continues under the rest, where poly stops `poly_to_activ_nm` clear of every
nearby run on that strip. The stopped stripe must also extend at least
`poly_endcap_nm` beyond the diffusion it crosses. If the channel cannot fit
both distances, placement exits 3 and reports the available endcap.
The tail has one contact stack at the end of the block. A diffusion break
there gives the next chain its own contact stack on the far side of the gap.
Extra PMOS fingers join the gate on a second poly bridge above the PMOS strip.
The well tap band clears that bridge.

Cell width is `(columns + 2) * gate_pitch_nm` plus one rule-derived gap per
diffusion break. Each gap is rounded up to a whole number of gate pitches,
keeping the node columns on the routing grid. A strip is one or more chains
of devices sharing source/drain nets (issue #169). Both strips share the
gate-net sequence and block boundaries.

A gate whose net is also driven from diffusion (a multi-stage cell's internal
net, e.g. `buf`'s `Y_i`) is routed as a terminal of that net (issue #201):
the gate pad grows into a Metal1 riser running down to the net's channel
track, and the track grows out to meet it, so pad, track and the driving
diffusion stubs are one conductor rather than a labelled island the extractor
reads as a split net. Nets that need a riser take the topmost tracks, so a
riser crosses no other net's track; an ordinary input keeps the standalone
pad. The riser and the widened track are cleared against every other net's
Metal1 at `m1_space_nm` like any other piece of the route.

When all multi-attachment nets do not fit in `channel_tracks` or the channel
height, a non-driven net whose diffusion contacts share one node column joins
directly in Metal1 without taking a horizontal track (issue #256); cells whose
tracks already fit keep their layout byte-identical. If the remaining nets
still exceed `channel_tracks` or channel height, disjoint horizontal spans may
share a single track height (separated by at least `m1_space_nm`, checked
across the complete route including driven pads, risers, stubs and rails).
If every bounded strip pairing (#349's retry, up to `MAX_LAYOUT_ATTEMPTS`)
fails with dedicated tracks, the generator retries the pairings that exceeded
track count or height, in their original order, with sharing enabled (issue #347).
For a multi-stage cell
whose side-hung channel-top pads cannot clear neighbouring poly stripes or
Metal1 stubs, placement falls back to rule-derived straddling poly pads on the
process grid (centred near the gate stripe so adjacent pads split any
`poly_space_nm` shortfall across the pitch), places the topmost driven gate
pad directly on its channel track (moving any net sharing that track height
with it) when vertical rules permit (leaving the upper channel clear for
neighbouring input pins to reach the routing grid), and jogs channel-spanning
Metal1 bars on the cell's outer node columns outward into the cell margin while
keeping every conductor `m1_space_nm` apart, at least `m1_space_nm / 2` inside
the cell edges, and every contact `cont_space_nm` apart.

A strip may hold devices of **different drawn finger widths** (issue #74). Each
strip keeps a fixed outer edge -- the NMOS strip grows up from `n_diff_y0_nm`,
the PMOS strip grows down from `row_height_nm - p_diff_top_margin_nm` -- and its
channel-facing edge steps at the device boundary. The strip is drawn as one
rectangle per run of equal-height columns, each reaching `cont_nm / 2 +
activ_enc_cont_nm` past the node column it shares with its neighbour, so the
runs overlap there and merge into a single stepped polygon. `psd`, `nsd` and the
n-well follow the same step rather than being drawn once over the tallest run,
which would over-enclose the short runs and can break the implant space rule
against a neighbouring cell. Every channel-facing value -- the channel check,
`track_base`, the gate-pad height -- is taken from the **tallest** run, so a
short device cannot loosen a clearance by accident, and each node's contact
stack is sized from the **shorter** of its two columns.

Two limits the step brings with it:

* **A valley in the height profile may not notch narrower than a space rule.**
  `activ.space.1`, `psd.space.1` and `nwell.space.1` are minimum space *or
  notch* rules, so a tall-short-tall run leaves a re-entrant notch in the
  merged polygon whose facing edges can sit under a minimum -- but whether
  one actually does is a function of the short run's width, the pitch and the
  strip, not a yes/no on "has a valley":

  - a short run of `k` columns leaves an opening of
    `k * gate_pitch_nm - 2 * hang` in each layer drawn over it, where `hang` is
    how far that layer's rectangle reaches past the node columns it spans
    (`cont_nm / 2 + activ_enc_cont_nm` for activ; the implant and the n-well
    reach further by `sd_enc_activ_nm` and `nwell_enc_pactiv_nm`, so they are
    the *binding* layers wherever they notch at all);
  - a layer is legal when the opening is **<= 0** -- the taller neighbours'
    rectangles overlap and the layer merges, leaving no notch in it at all --
    or **>= the layer's space minimum**. Strictly between is the forbidden
    band, so legality is *non-monotone* in the pitch: wider can be legal again;
  - the check is **strip-asymmetric**: activ is checked on both strips, psd
    on the PMOS strip only, and the n-well (PMOS strip only) is *bridged*
    rather than refused (below). The sg13g2 deck models no `nsd`
    space rule, so the NMOS strip's implant has nothing to violate -- a notch
    can be legal on NMOS and refused on PMOS at the same geometry. The three
    thresholds live in `layout.rules` as `activ_space_nm`, `psd_space_nm` and
    `nwell_space_nm`; the generator refuses a config that omits one rather
    than silently skipping the check.

  The generator refuses a profile whose valley falls into the forbidden band
  of **activ** (either strip) or **psd** (PMOS), naming the cell, the strip,
  the profile, the offending layer and both numbers -- opening vs. threshold
  (exit `3`); a valley every layer admits is drawn. **The n-well is the
  exception (issue #387):** it is one shape per cell with one tap, so a valley
  whose n-well opening falls in `0 < opening < nwell_space_nm` is not refused;
  the well is drawn over the valley at the shorter taller neighbour's depth
  (`_bridged_nwell_profile`, repeated until no n-well valley is left), which
  merges it there. Activ and psd are still drawn at the real profile, and
  `nwell_space_nm` is unchanged. The predicate is measured, not just asserted:
  `layout/drc/controls/` holds a stub-forced NMOS notch at `gate_pitch_nm`
  840 (admitted: `clean`), a PMOS valley whose only forbidden-band layer is
  the n-well, at 1000 (`notch-pmos-p1000-bridged`: n-well bridged, `clean`),
  and refused controls at 840 (PMOS, one
  `psd.space.1`) and at the shipped 420 (NMOS, one `activ.space.1`). A
  monotone step is a single concave corner, so no notch rule refuses it, but
  it is not always drawable: the taller run reaches `cont_nm / 2 +
  activ_enc_cont_nm` past the node it shares with the shorter one, and where
  a gate lies within that reach two diffusion heights lie under it. At the
  shipped 420 nm pitch the gate beside the step starts
  `gate_pitch_nm / 2 - poly_width_nm / 2` = 145 nm from the node, against a
  150 nm reach, so the finished-drawing check refuses that pairing (issue
  #495, under "Config contract"). Each candidate pairing gets its own profile
  and notch check. The recorded notch controls force the preferred pairing so
  the measurement uses the specified valley.
* **A contact needs `2 * activ_enc_cont_nm + cont_nm` of diffusion height
  (300 nm as shipped), per device.** A device folded below it is refused even
  when the strip's tallest run is far above it, because the contact has to fit
  inside that device's own run.
  Since issue #385 the netlist fold is floor-aware: when sharing a gate's
  largest finger count would fold a device below this height, that device
  keeps its own (taller-finger) count instead, and `gen_netlists.py` and
  `gen_layouts.py` both derive the floor from the config's
  `layout.rules` (`cont_nm + 2 * activ_enc_cont_nm`), so netlist and drawing
  still agree. A config without those rules folds exactly as before.

### Diffusion breaks (issue #169)

A strip orders as chains separated by a **diffusion break** where no ordering
chains everything -- which is the common case once the fold makes devices
even-fingered, because F alternating columns end on the net they started on for
even F, so a continuation needs the next device to start on that same left net.
The pairing search (`order_strips`) tries the fewest distinct break positions
first. A break in either strip shifts both strips' remaining columns, so a
break shared at the same position costs one gap. Within a break budget the
search prefers fewer total breaks across the two strips, then compares device
indices, left nets and break positions. Placement stops at the first successful
draw. If a draw fails, the next candidate starts with fresh geometry. The
generator tries at most 16 distinct pairings per cell and reports the first
failure if all attempts fail. Enumeration retains its 300,000-step cap per
budget and maximum budget of eight gaps. Reaching either search limit falls
back to the deterministic greedy pairing if it has yet to be tried.

The break itself is one gap of
`max(activ_space_nm + 2 * hang, psd_space_nm + 2 * (hang + sd_enc_activ_nm))`
rounded up to a whole number of gate pitches, where `hang` is
`cont_nm / 2 + activ_enc_cont_nm` -- every value from `layout.rules`, no new
key. The quantum is the routing grid: node columns are the grid (issue #225),
so a gap that was not a multiple of `gate_pitch_nm` would shift every column
after the break off it and take that cell's pins off spec row 4's grid
(970 nm needed at the shipped rules, 1260 nm drawn at the 420 nm pitch; the
cost is up to one pitch of width per break, and
`DiffusionBreaks.test_break_cell_pins_stay_on_the_row4_grid` holds it). `nwell_space_nm` does not widen it
because the n-well does not part: it bridges the gap (each side reaches past
the gap's midpoint, so the pieces merge into one well) and the cell keeps its
one well and one tap. Likewise a strip whose chain continues through the
*other* strip's break (a phantom break -- the gap is in the column lattice, not
in this strip's diffusion) bridges it: its activ and implant rectangles reach
to the midpoint and merge, so an unbroken strip stays one diffusion island per
chain. A strip that does break parts its activ and implant by the gap, which
clears `activ_space_nm` on both strips and `psd_space_nm` on the PMOS strip by
construction; the notch predicate skips a valley that spans one of its own
breaks (legal by construction) and measures the n-well's with the bridged
geometry. The taps span the gap: their activ and tie implant are drawn over the
full column range including it, with one contact at every node position on
either side of it.

The break splits whatever net its two sides carried, and every diffusion node
is its own island anyway (the channels separate them), so each net with more
than one attachment needs its Metal1 join on a channel track as before. That
is the named next limit for some of the census cells that used to fail with
`needs a diffusion break` (the others need 2 or 3 channel tracks or stop on the
poly bridge limit; the n-well notch `mux2_1` formerly hit is bridged since #387): `nand4_1` reports `nets ['Y', 'n1', 'n2', 'n3'] need
4 channel tracks, config allows 1`. The channel-routing gap is tracked
separately from this issue.

The capability is measured, not just asserted:
`layout/drc/controls/break-pmos-p420.gds` is the shipped `nand2_1` with one
break forced into its PMOS pairing (the same forcing
`test_gen_layouts.py::DiffusionBreaks` exercises, via `layout/gen_controls.py`),
and its `klt drc --deck sg13g2` report and `klt lvs` match against the
committed `nand2_1` reference netlist sit next to it -- the DRC report with
`activ.space.1`, `psd.space.1` and `nwell.space.1` all in `rules_checked`, the
LVS report showing the split VDD node re-joined by its rail stubs and the body
verification passing on the one bridged well. Recorded on klt
`0.9.3.dev4263+g473bcdb00d05` / klayout `0.30.12`.

Outside that model the generator exits `3` naming the cell and the reason:
* a gate net driving the columns of two devices that are not side by side in
  the gate order (issue #386). Devices that share a gate net and sit adjacent
  are one gate -- a poly bridge below the NMOS strip joins their stripes and
  they get one pad -- and the pairing search tries those orderings first, so
  `{"Y": "!(A*B)", "Z": "!(A*C)"}` places (DRC `clean`, LVS `match`). A split
  net is refused as `gate net X drives the columns of devices that are not
  adjacent in the gate order`: Metal1 cannot join it across the other nets'
  stubs on one layer (measured: a track for the shared net crossed the
  PMOS stubs of every tracked net). The demo xor2/xnor2/mux2i reach this
  point and stop on the poly bridge limit instead (measured on
  `layout/example_config.json`: `gate net X drives adjacent devices whose NMOS
  and PMOS finger counts differ; the shared poly bridge needs full-height
  stripes`, with X = A / B / S respectively; before #387 they
  stopped on the n-well notch, an opening of 550 nm under the 620 nm
  `nwell.space.1` minimum);
* more nets to join than `channel_tracks` -- every extra finger boundary
  re-attaches its net, so a series stack that is folded (`nand2_2`: `Y` and
  `n1`) needs two tracks where the config allows one (a second track does not
  rescue it; the measured limits are in the issue #171 section below), and a
  cell that breaks adds its split nets to that count (`nand4_1`: four);
* a strip whose height profile is tall-short-tall, or a device drawn too short
  for a contact (both above);
* a channel narrower than the two implant enclosures (`2 * sd_enc_activ_nm`),
  where `psd` over the PMOS strip would overlap `nsd` over the NMOS strip;
* a row/channel too short, or no Metal1-clean place for a gate contact -- or,
  for a gate its net drives from diffusion, no Metal1-clean riser from that
  net's track up to the pad (issue #201; the standalone labelled pad that
  would otherwise be drawn is exactly the split net the riser exists to
  avoid, so the refusal is the only other outcome).

A failure message names the device's fingered geometry once (`2 fingers of
250 nm`): the netlist generator states the fold itself, so the netlist and the
drawing cannot disagree on fingering -- there is no separate netlist width for
the message to quote against the drawn one.

#### What still blocks the AND/OR and AOI/OAI families

The original #74 and #169 measurements used one-cell configs to identify
the next limit after allowing mixed finger widths and diffusion breaks.
The AND2 result below includes the #349 pairing retry.

| cell | drawn NMOS / PMOS finger widths | next limit |
|---|---|---|
| `and2_1` | `[1000, 1000, 500]` / `[800]` | places on one channel track with one break gap (8 pitches) |
| `or2_1` | `[250, 500]` / `[800]` | 250 nm fingers are too short for a contact |
| `a21oi_1` | `[250, 500]` / `[800]` | 250 nm fingers are too short for a contact |
| `o21ai_1` | `[500, 1000]` / `[800]` | needs 3 channel tracks (`Y`, `n1`, `n2`), config allows 1 |
| `xor2_1` | `[250, 500]` / `[400, 800]` | 250 nm fingers are too short for a contact |
| `a22oi_1` | `[500]` / `[800]` | needs 4 channel tracks (`X`, `n1`, `n2`, `n3`), config allows 1 |
| `nand4_1` | `[500]` / `[400]` | needs 4 channel tracks (`Y`, `n1`, `n2`, `n3`), config allows 1 |
| `mux2_1` | `[500]` / `[400, 800]` | the 550 nm `nwell` opening over columns 8..9 is bridged since issue #387; the cell then refuses on the poly bridge limit (measured on this row's config: `gate net S drives adjacent devices whose NMOS and PMOS finger counts differ; the shared poly bridge needs full-height stripes`) |

No cell fails with `needs a diffusion break` any more: the break model moved
every one of them to its next named limit, dominated by the one-track channel
(`channel_tracks: 1`) and the 300 nm contact floor. The same holds for the
13-cell demo census of `design/example_config.json` under the committed
layout/process blocks (`test_gen_layouts.py::DiffusionBreaks` asserts it) and
for the 40-cell `2AMLogic/sg13cmos5l-stdcells` census (`d91a3a3`): there 3 of
40 place (the three inverters, unchanged), and of the 21 former break rows 12
now name their channel-track count, 5 the contact floor (`and4_1`, `mux4_1`,
`nand4_1`, `nor4_1`, `or4_1`), 1 formerly an n-well notch (`mux2_1`, bridged since issue #387; the census
row above is from the earlier run) and 3 the
repeated-gate limit (`mux2_2`, `xnor2_1`, `xor2_1`). The break geometry itself places and measures clean on the
recorded `break-pmos-p420` control above.

`test_gen_layouts.py::MixedFingerWidths` measures the stepped NMOS strip on a
wider synthetic AND2 row. The following table includes the normal-generator
AND2 result at the committed pitch.

#### Contact-floor census after the floor-aware fold (issue #385)

Measured on the committed demo config (`design/example_config.json` cells under
the committed layout block) by generating each cell with and without the
floor-aware fold. Rows below are *appended*; the tables above are the earlier
record and are not rewritten.

| cell | before (shared fold) | after (floor-aware fold) |
|---|---|---|
| `demo_nor2_1` | 250 nm fingers too short for a contact | needs 2 channel tracks, config allows 1 |
| `demo_a21o_2`, `demo_a21oi_1` | 250 nm fingers too short for a contact | needs 3 channel tracks, config allows 1 |
| `demo_xor2_1`, `demo_xnor2_1`, `demo_mux2i_1` | 250 nm fingers too short for a contact | gate net drives two different devices (one track model) |

No cell that placed before changes (`test_committed_gds_fresh` and the whole
`test_gen_layouts.py` suite pass), and no rule value is touched.

*Superseded row, after merging #386 (side-by-side same-gate pairings drawn
first):* re-measured on the merged tree, `demo_xor2_1`, `demo_xnor2_1` and
`demo_mux2i_1` no longer stop at the one-track gate-net limit in the table
above; they stop at a 550 nm nwell opening between taller PMOS runs (under
the 620 nm `nwell.space`). The `demo_nor2_1`, `demo_a21o_2` and
`demo_a21oi_1` rows are unchanged.

**The five 4-finger SG13CMOS5L cells (`and4_1`, `nand4_1`, `mux4_1`, `nor4_1`,
`or4_1`) are not yet shown to place.** A synthetic stand-in (unit widths 740 /
1120 nm on the committed rules, `test_shared_fold_is_not_taken_below_the_contact_floor`)
reproduces the exact `diffusion 280 nm tall is too short for a contact: PMOS on
gate A (4 fingers of 280 nm)` message for `nand4`, and with the fold the cell no
longer stops there. It then stops at the next limit -- 4 channel tracks needed
(config allows 1), or, with 4 tracks, a Metal1 overlap of `Y` and `n1` / no
Metal1-clean gate-contact spot -- across rows of 3360-8000 nm and 1-6 tracks
(none placed). The sibling's own config and census (`b1773cd`) were not
available here, so the sibling census was not re-run; those routing limits are
the remaining work for the five cells.

**Routing-limit measurement for the five cells (issue #385, appended).** Same
synthetic stand-in as above (unit widths 740 / 1120 nm, committed rules), each of
`nand4`, `nor4`, `and4`, `or4` drawn at 1, 2, 4 and 6 channel tracks on rows of
3360, 5000 and 8000 nm. None places. `mux4` was not drawn (no stand-in
was written for it). Per limit:

| tracks | row | stops at |
|---|---|---|
| 1, 2 | any | 4 nets need 4 tracks (`Y`, `n1`, `n2`, `n3`; for `and4`/`or4`: `n1`..`n3`, `X_i`) |
| 4, 6 | 3360 nm | channel too short for track 1 |
| 4, 6 | 5000, 8000 nm | `nand4`: Metal1 of `Y` overlaps `n1`; `nor4`: no Metal1-clean gate-contact spot for `A`; `and4`/`or4`: no clean riser from `X_i` to its gate pad |

Why a track-order change does not clear it: on the NMOS strip the series-chain
nodes interleave in x with the output's nodes (for `nand4`: `n1` at 420, 1260, 2100
nm, `Y` at 840, 1680 nm, `n2` at 2520, 3360 nm). Each node's stub rises to its
net's track through every lower track. A prototype that searched every track
order for one with no stub crossing another net's track (tried, not kept) found
none for `nand4`, because the interleaving makes some stub cross some track
whichever net sits lowest. The cheapest limit is therefore not a track-assignment
tweak: it needs either a different stack/strip ordering that groups each net's
nodes, or a second routing layer (Metal2 is not in the layout model). Neither is
done here, and the `channel_tracks` default and every rule value are untouched.
Not met on #385: the five cells placing, and new `klt drc` evidence (no cell
placed). The sibling census was not re-run (its config is not available here).

#### Folded series stacks on the SG13CMOS5L row (issue #385)

Four of the five cells now place on the 3360 nm row with one channel track.
This run used the five catalog expressions, process values and layout rules
from the sibling at `fe3d784`. [Catalog](https://github.com/2AMLogic/sg13cmos5l-stdcells/blob/fe3d784daed80be7886c5341475aaf45efc9e4e0/design/cells.json) · [Configuration](https://github.com/2AMLogic/sg13cmos5l-stdcells/blob/fe3d784daed80be7886c5341475aaf45efc9e4e0/layout/sg13cmos5l-cells.config.json)

| Cell | Width | Placement and verification |
|---|---:|---|
| `s5l_nand4_1`, `s5l_nor4_1` | 11,340 nm | Placed. Zero DRC violations and matching LVS for each. |
| `s5l_and4_1`, `s5l_or4_1` | 13,020 nm | Placed with the output inverter. Zero DRC violations and matching LVS for each. |
| `s5l_mux4_1` | — | The selected pairing stops at `S0`. Adjacent devices in this gate group have unequal finger counts across the two strips. Their shared poly bridge requires full-height stripes. |

After ordinary placement fails, the generator lays the four folded devices
out in electrical order with a diffusion break between blocks. Each series
junction uses one row of contacts and a horizontal Metal1 strap over its
two devices. Successive junctions alternate between the two edges of the
diffusion. The stage output meets the opposite strip in one column. If the
cell has an output inverter, it sits beside that column.

For MUX4, a separate placement probe sorted both strips by gate name, finger
count and original device index, then chose the first legal orientation at
each step. This matched all 15 gate blocks by finger count and cleared the
`S0` bridge. The existing router then requested 15 channel tracks on the
one-track row, including with track sharing enabled. This count applies to
that ordering.

The test regenerates the recorded NAND4 GDS from the local T1 fixture.
`klt drc --check layout/drc/folded-stack/s5l_nand4_1.json --rerun` replays
the curated SG13CMOS5L deck (21 applicable rules). LVS compared each layout
to its generated SPICE netlist with parallel fingers combined. The deck
reports device body verification as `unverified` for both transistor types.
[NAND4 DRC report](drc/folded-stack/s5l_nand4_1.json)

#### Two-input folded stacks on the SG13CMOS5L row (issue #384)

Appended 2026-12-16; the sections above are the earlier record and are not
rewritten. The four-input construction needs a four-device series chain of
4-finger devices beside single-finger parallel devices. The two-input AND/OR
shape is different: **both strips fold**. `s5l_and2_1` draws NMOS `A`, `B` as
two series devices of 2 fingers x 740 nm and PMOS `A`, `B` as two parallel
devices of 2 fingers x 560 nm, beside a single-finger output inverter;
`s5l_or2_1` is the mirror (PMOS 2 x 1120 nm in series, NMOS 2 x 370 nm in
parallel). On `origin/main` at `af83579` both refused at every track count.
Re-measured here with the sibling's census recipe (one pinned catalog cell per
run, `layout.channel_tracks` 1 through 5):

| `channel_tracks` | `s5l_and2_1`, `s5l_or2_1` before this change |
|---:|---|
| 1 | `nets ['n1', 'X_i'] need 2 channel tracks, config allows 1` |
| 2 -- 5 | `channel too short for track 2 of net X_i` |

Two constraints produced that refusal. The pilot addresses both:

* **`n1` and `X_i` interleave inside the folded series device.** A 2-finger
  series device alternates its two nets on successive boundaries, so neither
  can take a channel track without the other's stubs crossing it (the #348
  limit; `spec/0004` names the unmeasured generalisation). The four-input
  strap construction generalises to two devices: the stack's internal net
  takes one Metal1 strap over the series strip's channel-facing contact row,
  and the stage output's own series nodes join on the rail-facing row. In
  `s5l_and2_1` the `n1` strap spans `2440..5120 nm` at `810..970 nm` over its
  three diffusion nodes and the `X_i` strap `2020..3020 nm` at `470..630 nm`
  over its two; the rail node's contacts sit on the rail-facing row and drop
  to the rail. The stack junction stops needing a channel track.
* **The 820 nm channel fits one run under the gate pads.** The folded
  parallel devices alternate the stage output with the rail in a single
  contact row (560 nm fingers hold one row; `s5l_or2_1`'s 370 nm fingers
  too), so no strap can pass along that strip and every output node has to
  reach the channel. Those nodes sit under the stack's own gate pads, so the
  stage output's one run takes the channel side facing the parallel strip and
  the stack's input pads take the other side. With the PMOS strip in parallel
  (`s5l_and2_1`) the run is at pad height, `1610..1770 nm`, and the `A` and
  `B` pads sit on the channel floor (contact at `1230 nm`, labels at
  `y = 1260 nm`); with the NMOS strip in parallel (`s5l_or2_1`) the run is the
  floor track, `1200..1360 nm`, and the pads stay at pad height.

The generator reaches this drawing only after every ordinary pairing and the
shared-track retry have refused, and only for the shape `_folded_two_input`
accepts: two folded series devices with one even finger count, parallel
devices folded with that count, and a single-finger output inverter. Under
the sizing rule a single-finger inverter puts the unit width under the finger
cap, so a folded series device of this shape (twice the unit) folds in
exactly two; the code requires the even fold and nothing more. No cell that placed before this
change changes its bytes (`test_committed_gds_fresh`, the six control GDS,
and the 231 tests that existed before it).

**Measured on the pinned inputs.** Catalog, config and census are
`2AMLogic/sg13cmos5l-stdcells@d4fe5b8`; the four two-input catalog entries
and the pinned process and layout blocks are committed as
`layout/tests/fixtures/s5l_and_or.json` (the blocks parse equal to
`t1_row3360.json`'s: 3360 nm row, 420 nm pitch, 350/330 nm margins, 440 nm
rails, `channel_tracks` left at its pinned 1).

| Cell | Width | Placement, `channel_tracks` 1--5 | DRC, curated `sg13cmos5l` deck | LVS against `design/gen_netlists.py` |
|---|---:|---|---|---|
| `s5l_and2_1` | 5,460 nm (13 pitches) | places; the same GDS at every count | `clean`, 0 violations, 21 rules checked | `match`, 0 errors, 7 nets and 6 devices matched, bodies `verified` |
| `s5l_or2_1` | 5,460 nm (13 pitches) | places; the same GDS at every count | `clean`, 0 violations, 21 rules checked | `match`, 0 errors, 7 nets and 6 devices matched, bodies `verified` |
| `s5l_and2_2`, `s5l_or2_2` | -- | refuse as before (below) | not run | not run |

Both GDS were generated twice in independent processes and compared byte for
byte (`sha256:f4a510b6...` for `s5l_and2_1`, `sha256:f1fb4f98...` for
`s5l_or2_1`; each report's `provenance.input.content_hash`). Tool: klt
`0.10.6.dev77+g9a071cf4049c` (git `9a071cf4049cb569c38e115d6ddfd1d79bbc0931`),
KLayout `0.30.14` -- the build on the host that ran it, not the `klt_install`
commit. Deck `sg13cmos5l`, content hash
`sha256:fabcfa5293acf50dcf62c6212dc74ad5af1a0830143e93a93615b0a19a63690d`,
the hash the committed `s5l_nand4_1.json` already carries. The 21 rules are
`activ.{space,width}.1`, `gatpoly.{space,width}.1`, `metal1.{space,width}.1`
and fifteen `nwell.*`; the deck models no `cont`, GatPoly-to-Activ or implant
rule, so `clean` is a result against those 21, not a sign-off.

Reproduce from the repository root (the generator's write mode prunes its
`--out` directory, so each cell is generated into a scratch directory):

```sh
probe=$(mktemp -d)
for cell in s5l_and2_1 s5l_or2_1; do
  jq --arg cell "$cell" '.cells = [.cells[] | select(.name == $cell)]' \
    layout/tests/fixtures/s5l_and_or.json > "$probe/$cell.json"
  python3 layout/gen_layouts.py --config "$probe/$cell.json" --out "$probe/gds-$cell"
  cmp "$probe/gds-$cell/$cell.gds" layout/drc/folded-stack/$cell.gds   # byte-identical
  klt drc layout/drc/folded-stack/$cell.gds --deck sg13cmos5l --format json \
    -o layout/drc/folded-stack/$cell.json
  klt lvs layout/lvs/folded-stack/$cell.request.json --format json \
    -o layout/lvs/folded-stack/$cell.json
done
jq '.cells = [.cells[] | select(.drive == 1)]' layout/tests/fixtures/s5l_and_or.json \
  > "$probe/s5l-two-input-drive1.json"
python3 design/gen_netlists.py --config "$probe/s5l-two-input-drive1.json" --out layout/lvs/folded-stack
klt drc --check layout/drc/folded-stack/s5l_and2_1.json --rerun   # status: match
klt lvs --check layout/lvs/folded-stack/s5l_and2_1.json --rerun   # status: match
```

The LVS request is `run_lvs.py`'s shape on this deck: reference form
`subckt-call`, `options.combine_devices` on, and
`layout.label_layers: {"metal0": [8, 25]}`. That last field is needed
because the generator writes its names on `Metal1.text` (8/25, the pinned
config's `metal1_label`) while the `sg13cmos5l` deck reads pins from
`Metal1.pin` (8/2). Without it the same two requests still print `match`
with 0 errors, but on one layout pin against five reference pins and a
warning that the top cell has no text on the deck's pin label layers: the
nets pair structurally and no name is bound (measured on both cells; those
reports are not the committed ones). The committed reports pair all seven
nets by name. klt documents the per-request override for this case
(klayout-tools #2656). Committed evidence: the two GDS and
their DRC reports under `layout/drc/folded-stack/`; the two reference
netlists, LVS requests and reports under `layout/lvs/folded-stack/`. CI has
no klt, so `test_gen_layouts.py::FoldedTwoInputStack` regenerates both GDS
byte for byte, re-renders both netlists, and checks each report's recorded
input hashes against the committed bytes; the two `--check --rerun` lines
above were run by hand on the same build (`status: match` for all four
reports).

Supplementary, and not a record: the same two GDS on the `sg13g2` deck,
a different process's deck that enforces 30 rules including the `cont`,
GatPoly-to-Activ and `psd` rules, were also `clean` with 0 violations on the
same build (`klt drc <gds> --deck sg13g2`), as the committed
`s5l_nand4_1.gds` is. Those reports are not committed; the curated deck for
this process is the one above.

Not established by this run: DRC or LVS of either cell abutted with a
neighbour (per-cell reports on the GDS alone), pin access from a router (the
output label of both cells sits on the inverter's output bar at
`(420, 840) nm`, inside the cell, as `s5l_and4_1`'s does), parasitics or
timing of either cell, and the downstream `sg13cmos5l-stdcells` census, which
was not re-run in that repository.

**Cohort assessment.** The 21 height-limited cells are the 25 of the census
less the four folded `nand2`/`nor2` (issue #348's; they still refuse, and
`T1Fixture` still pins their refusals). Two now place. The other 19 refuse
on this generator exactly as on `af83579`, each at `channel_tracks` 1 through
5 (measured on the pinned catalog): the track-count refusal until the count
is allowed, then `channel too short for track 2 of <net>`.

| Group | Cells | Series strip, parallel strip, output inverter (devices x fingers) | Refusal at 1 track (nets) | What keeps it out of this construction |
|---|---|---|---|---|
| folded output inverter | `s5l_and2_2`, `s5l_or2_2` | 2 x 2, 2 x 2, **2 x 2** | 2 (`n1`, `X_i`); at 2--5 tracks `channel too short for track 2 of net X_i` | the inverter is not single-finger: its output has an island at each end of both strips, which needs a join of its own |
| three in series, output inverter | `s5l_and3_1`, `s5l_or3_1`; `s5l_and3_2`, `s5l_or3_2` | 3 x 3, 3 x 1, 1 x 1 (drive 2: 2 x 2) | 3 (`n1`, `n2`, `X_i`) | three devices with an odd fold and single-finger parallel devices: the four-input precondition wants four devices of four fingers |
| three in series, single stage | `s5l_nand3_1`, `s5l_nor3_1`, `s5l_nor3_2` | 3 x 3, 3 x 1, none (`nor3_2`: 3 x 6, 3 x 2) | 3 (`Y`, `n1`, `n2`) | as above, and no output inverter |
| inverted input | `s5l_nand2b_1`, `s5l_nor2b_1`, `s5l_nand3b_1` | a 1 x 1 input inverter beside a 2 x 2 stack over 2 x 2 parallel devices, or a 3 x 3 stack over 3 x 1 | 3 (`Y`, `n1`, `A_N_b`/`B_N_b`); `nand3b_1` 4 | the inverter drives a stack gate, not an output: there is no output inverter, and `Y` is the cell pin |
| series-parallel networks | `s5l_a21o_1`, `s5l_a21o_2`, `s5l_a21oi_1`, `s5l_a21oi_2`, `s5l_o21ai_1`, `s5l_a22oi_1`, `s5l_a221oi_1` | both strips carry a series pair and further devices (`a21oi_2`: 4 fingers throughout) | 3 (`n1`, `n2`, `X_i` or `Y`); `a22oi_1` 4, `a221oi_1` 5 | not one series chain: each strip has its own stack and a second internal net |

Candidates for the same approach, in the order the preconditions suggest
(**proposed follow-up work; none is drawn, placed or checked here**):

1. `s5l_and3_1` and `s5l_or3_1` -- the four-input strap construction at
   three devices and three fingers with the output inverter. With an odd
   device count the alternating edges would start on the channel-facing side
   so the rail net stays on the rail-facing edge; whether the rail node's
   drop and the two junction straps clear each other is unmeasured. `s5l_nand3_1`, `s5l_nor3_1` and `s5l_nor3_2` are the
   single-stage form of the same stack.
2. `s5l_and2_2` and `s5l_or2_2` -- this construction plus a join for a
   folded output inverter, whose output islands sit at both ends of each
   strip. `s5l_and3_2` and `s5l_or3_2` need the same join after item 1.
3. `s5l_nand2b_1` and `s5l_nor2b_1` -- the two-device stack of this
   construction with the input inverter in the place the output inverter
   takes here. `s5l_nand3b_1` adds item 1's stack.

Separate investigation: the seven series-parallel cells. Each strip carries
its own two-device stack plus a device on another net, so two internal nets
per cell share a strip; the one-run channel of this row then has to serve
both, and the four-input and two-input constructions each assume one.

On this generator the pinned 40-cell catalog therefore places 12 cells (the
six buffers and inverters, the four four-input cells, and `s5l_and2_1` and
`s5l_or2_1`) where it placed 10 at `af83579`. That is a generator count on
the sibling's catalog, not a sibling result: `2AMLogic/sg13cmos5l-stdcells`
was not changed.

#### Three-input folded stacks on the SG13CMOS5L row (issue #384)

Appended 2026-12-16; the sections above are the earlier record and are not
rewritten. This is item 1 of the cohort assessment above: the four-input
strap construction at three devices and an odd fold, beside single-finger
parallel devices, with the output inverter. `s5l_and3_1` draws NMOS `A`, `B`,
`C` as three series devices of 3 fingers x 740 nm and PMOS `A`, `B`, `C` as
three parallel devices of 1 finger x 1120 nm, beside a single-finger output
inverter; `s5l_or3_1` is the mirror (PMOS 3 x 1120 nm in series, NMOS 3 x
740 nm in parallel). On `origin/main` at `055b4e9` both refused at every
track count, re-measured here with the census recipe:

| `channel_tracks` | `s5l_and3_1`, `s5l_or3_1` before this change |
|---:|---|
| 1 | `nets ['n1', 'n2', 'X_i'] need 3 channel tracks, config allows 1` |
| 2 | `nets ['n1', 'n2', 'X_i'] need 3 channel tracks, config allows 2` |
| 3 -- 5 | `channel too short for track 2 of net n2` |

The open question the assessment named -- whether the rail node's drop and
the two junction straps clear each other -- is answered by measurement:
they do, and with the NMOS stack the clearance is exactly the Metal1 space.

* **An odd fold chains the stack.** A device of 3 fingers alternates its two
  nets on successive boundaries and so ends on the net it did not start on:
  each stack device ends on the next one's first net. The three devices are
  one diffusion chain, and only the inverter parts from them, at one break.
  (`s5l_and2_1` above breaks between its two stack devices; `s5l_and4_1`
  breaks at every boundary.) The cell is 6,300 nm wide (15 pitches) against
  the four-input cell's 13,020 nm.
* **The alternation starts on the channel-facing edge.** With four nets from
  the stage output to the rail (`X_i`, `n1`, `n2`, `VSS`), the rail net lands
  on the rail-facing edge only if `X_i` takes the channel-facing one. In
  `s5l_and3_1` the `X_i` series nodes and the `n2` junction then share the
  channel-facing contact row, `810..970 nm` (the `X_i` strap `2020..3020 nm`,
  the `n2` strap `3700..5540 nm` over its three diffusion nodes), and the
  `n1` junction takes the rail-facing row: one strap, `2440..4280 nm` at
  `470..630 nm`, over its three. This is the two-input cell's phase turned
  about: there `X_i` sits on the rail-facing row and `n1` on the
  channel-facing one.
* **The rail net drops clear of both straps.** Its three series nodes (the
  inverter's source and the third device's two source nodes) keep their
  contacts on the rail-facing row and drop to the rail at `x = 760..920`,
  `4960..5120` and `5800..5960 nm`: the outer two are 1,520 nm clear of the
  `n1` strap, the middle one 680 nm. The `n2` strap's lower edge, `810 nm`,
  is exactly `m1_space` (180 nm) above the drops' top, `630 nm` -- the
  tightest clearance of this construction, and one the two-input cell does
  not have. In `s5l_or3_1` the mirror puts the `n1` strap at `2730..2890 nm`
  and the `X_i` and `n2` straps at `2050..2210 nm`; the `VDD` drops start at
  `2730 nm`, 520 nm above them.
* **The parallel devices strap, and the run stays at pad height.** The
  single-finger parallel devices turn about to chain (`X_i`, rail; rail,
  `X_i`; `X_i`, rail) behind the same single break, so the parallel strip is
  one diffusion shape and adds no width. Their `X_i` nodes take that strip's
  channel-facing row under one strap, `2020..4700 nm` at `2050..2210 nm` in
  `s5l_and3_1` and at `810..970 nm` in `s5l_or3_1`, as in the four-input
  cell. Both straps begin in the column after the break, where the series
  strip's first output node faces the parallel strip's, so the stage output
  meets the opposite strip in one column: its one run is `700..2180 nm` at
  pad height, `1610..1770 nm`, for **both** cells. The two-input cell ran
  `s5l_or2_1`'s output on the floor track instead because its folded
  parallel devices left it no strap. The `A`, `B` and `C` pads sit on the
  run's row, to its right (contact at `1610 nm`, labels at `y = 1680 nm`).

The generator reaches this drawing by the same route as the two-input one --
after every ordinary pairing and the shared-track retry have refused -- and
only for the shape `_folded_three_input` accepts: three folded series devices
of one odd finger count (three or more), single-finger parallel devices, and
a single-finger output inverter. A 5-finger stack of the same shape places
too (21 pitches; `test_a_five_finger_stack_of_the_same_shape_places`). No
cell that placed before this change changes its bytes: the 12 cells the
pinned catalog placed at `055b4e9` regenerate identically (compared by
sha256, above), `test_committed_gds_fresh` and the six control GDS are
fresh (`./check-ci.sh layouts`), and the 284 tests that existed before
this change pass.

**Measured on the pinned inputs.** Catalog, config and census are
`2AMLogic/sg13cmos5l-stdcells@d4fe5b8`; the four three-input catalog entries
and the pinned process and layout blocks are committed as
`layout/tests/fixtures/s5l_and_or3.json` (the blocks parse equal to
`t1_row3360.json`'s: 3360 nm row, 420 nm pitch, 350/330 nm margins, 440 nm
rails, `channel_tracks` left at its pinned 1).

| Cell | Width | Placement, `channel_tracks` 1--5 | DRC, curated `sg13cmos5l` deck | LVS against `design/gen_netlists.py` |
|---|---:|---|---|---|
| `s5l_and3_1` | 6,300 nm (15 pitches) | places; the same GDS at every count | `clean`, 0 violations, 21 rules checked | `match`, 0 errors, 9 nets and 8 devices matched, bodies `verified` |
| `s5l_or3_1` | 6,300 nm (15 pitches) | places; the same GDS at every count | `clean`, 0 violations, 21 rules checked | `match`, 0 errors, 9 nets and 8 devices matched, bodies `verified` |
| `s5l_and3_2`, `s5l_or3_2` | -- | refuse as before (below) | not run | not run |

Both GDS were generated in three independent processes and compared byte for
byte (`sha256:70b69849...` for `s5l_and3_1`, `sha256:aa0af1ec...` for
`s5l_or3_1`; each report's `provenance.input.content_hash`), and
`gen_layouts.py --check` reports each fresh. Tool: klt
`0.10.6.dev52+ge789374b42b8` (git `e789374b42b8d54e363f1c83c1841348a96c313f`),
KLayout `0.30.14` -- the build on the host that ran it, not the `klt_install`
commit, and not the `0.10.6.dev77` build of the two-input reports. Deck
`sg13cmos5l`, content hash
`sha256:fabcfa5293acf50dcf62c6212dc74ad5af1a0830143e93a93615b0a19a63690d`,
the hash the committed `s5l_nand4_1.json` and `s5l_and2_1.json` carry. The 21
rules are those of the two-input run: `activ.{space,width}.1`,
`gatpoly.{space,width}.1`, `metal1.{space,width}.1` and fifteen `nwell.*`;
the deck models no `cont`, GatPoly-to-Activ or implant rule, so `clean` is a
result against those 21, not a sign-off. LVS pairs the seven pins by name
(`A`, `B`, `C`, `X`, `X_i`, `VDD`, `VSS`); the two stack junctions carry no
label in the layout and pair structurally with the reference's `n1` and
`n2`. The request is the two-input one's shape (`subckt-call`,
`options.combine_devices`, `layout.label_layers: {"metal0": [8, 25]}`).

Reproduce from the repository root. The generators' write mode prunes their
`--out` directory, so the GDS go to a scratch directory first; the reference
netlists do too, because `layout/lvs/folded-stack/` also holds the two-input
netlists, which a two-cell config would prune:

```sh
probe=$(mktemp -d)
for cell in s5l_and3_1 s5l_or3_1; do
  jq --arg cell "$cell" '.cells = [.cells[] | select(.name == $cell)]' \
    layout/tests/fixtures/s5l_and_or3.json > "$probe/$cell.json"
  python3 layout/gen_layouts.py --config "$probe/$cell.json" --out "$probe/gds-$cell"
  cmp "$probe/gds-$cell/$cell.gds" layout/drc/folded-stack/$cell.gds   # byte-identical
  klt drc layout/drc/folded-stack/$cell.gds --deck sg13cmos5l --format json \
    -o layout/drc/folded-stack/$cell.json
  klt lvs layout/lvs/folded-stack/$cell.request.json --format json \
    -o layout/lvs/folded-stack/$cell.json
done
jq '.cells = [.cells[] | select(.drive == 1)]' layout/tests/fixtures/s5l_and_or3.json \
  > "$probe/s5l-three-input-drive1.json"
python3 design/gen_netlists.py --config "$probe/s5l-three-input-drive1.json" --out "$probe/netlists"
cmp "$probe/netlists/s5l_and3_1.spice" layout/lvs/folded-stack/s5l_and3_1.spice
cmp "$probe/netlists/s5l_or3_1.spice" layout/lvs/folded-stack/s5l_or3_1.spice
klt drc --check layout/drc/folded-stack/s5l_and3_1.json --rerun   # status: match
klt lvs --check layout/lvs/folded-stack/s5l_and3_1.json --rerun   # status: match
```

Committed evidence: the two GDS and their DRC reports under
`layout/drc/folded-stack/`; the two reference netlists, LVS requests and
reports under `layout/lvs/folded-stack/`. CI has no klt, so
`test_gen_layouts.py::FoldedThreeInputStack` regenerates both GDS byte for
byte, re-renders both netlists, and checks each report's recorded input
hashes against the committed bytes; the `--check --rerun` lines were run by
hand for both cells on the build above (`status: match` for all four
reports). Supplementary, and not a record: the same two GDS were also
`clean` with 0 violations on the `sg13g2` deck's 30 rules, which include the
`cont`, GatPoly-to-Activ and `psd` rules (`klt drc <gds> --deck sg13g2`);
those reports are not committed.

Not established by this run: DRC or LVS of either cell abutted with a
neighbour (per-cell reports on the GDS alone), pin access from a router (the
output label sits on the inverter's output bar at `(420, 840) nm`, inside
the cell, as the other folded cells' do), parasitics or timing, and the
downstream `sg13cmos5l-stdcells` census, which was not re-run in that
repository.

**Cohort, re-measured on the pinned catalog after this change.** The
generator places 14 of the 40 cells where it placed 12 at `055b4e9`: the six
buffers and inverters, the four four-input cells, `s5l_and2_1`, `s5l_or2_1`,
`s5l_and3_1` and `s5l_or3_1`. The other 17 height-limited cells refuse
exactly as before, each at `channel_tracks` 1 through 5: the track-count
refusal until the count is allowed, then `channel too short for track 2 of
<net>` (`s5l_and2_2`, `s5l_or2_2`: already at 2 tracks). That is a generator
count on the sibling's catalog, not a sibling result.

| Group | Cells | What keeps it out of this construction |
|---|---|---|
| three in series, output inverter | `s5l_and3_2`, `s5l_or3_2` | the inverter is not single-finger (drive 2 folds it in two): its output has an island at each end of both strips, which needs a join of its own; the same limit as `s5l_and2_2` |
| three in series, single stage | `s5l_nand3_1`, `s5l_nor3_1`, `s5l_nor3_2` | no output inverter, so the stage output is the cell pin `Y` and the shape check above declines it; the stack itself is this one's |
| folded output inverter | `s5l_and2_2`, `s5l_or2_2` | as above |
| inverted input | `s5l_nand2b_1`, `s5l_nor2b_1`, `s5l_nand3b_1` | the inverter drives a stack gate, not an output |
| series-parallel networks | `s5l_a21o_1/2`, `s5l_a21oi_1/2`, `s5l_o21ai_1`, `s5l_a22oi_1`, `s5l_a221oi_1` | not one series chain: two internal nets per strip |

The four folded `nand2`/`nor2` cells remain issue #348's. **Proposed follow-up
work; none is drawn, placed or checked here:** the single-stage
`s5l_nand3_1`, `s5l_nor3_1` and `s5l_nor3_2` are this stack without the
inverter -- the stage output would be the pin, as in `s5l_nand4_1` -- and
`s5l_and3_2`/`s5l_or3_2` need the folded-inverter join that
`s5l_and2_2`/`s5l_or2_2` wait for.

#### Single-stage three-input stacks on the SG13CMOS5L row (issue #384)

Appended 2026-12-16; the sections above are the earlier record and are not
rewritten. This is the single-stage form of the stack above: three series
devices from the cell pin to the rail, parallel devices of one finger count
between the pin and the other rail, and no output inverter, so the stage
output is the pin `Y`. `s5l_nand3_1` draws NMOS `A`, `B`, `C` as three series
devices of 3 fingers x 740 nm and PMOS `A`, `B`, `C` as three parallel devices
of 1 finger x 1120 nm; `s5l_nor3_1` is the mirror (PMOS 3 x 1120 nm in series,
NMOS 3 x 740 nm in parallel); `s5l_nor3_2` is the drive-2 mirror (PMOS 3 x 6
fingers x 1120 nm in series, NMOS 3 x 2 fingers x 740 nm in parallel). On
`origin/main` at `dcc7212` all three refused at every track count,
re-measured here with the census recipe:

| `channel_tracks` | the three cells before this change |
|---:|---|
| 1 | `nets ['Y', 'n1', 'n2'] need 3 channel tracks, config allows 1` |
| 2 | `nets ['Y', 'n1', 'n2'] need 3 channel tracks, config allows 2` |
| 3 -- 5 | `channel too short for track 2 of net n1` |

* **The pin straps in both strips and crosses the channel once.** In the
  AND/OR cells the stage output ran from its gate pad to the column where the
  two straps meet. Without the inverter there is no gate to reach: the stack's
  own `Y` nodes strap on the series strip's channel-facing row, the parallel
  devices chain and strap theirs on their channel-facing row, and both straps
  begin in the first column, where one bar one wire wide joins them through
  the channel (`340..500 nm` at `810..2210 nm` in all three cells). `Y` is one
  conductor from strip to strip and takes no channel track, as neither
  junction does. The alternation starts on the channel-facing edge as above,
  so the rail net keeps the rail-facing one.
* **An odd fold chains the stack, an even fold parts it.** `s5l_nand3_1` and
  `s5l_nor3_1` are one diffusion chain per strip with no break, 4,620 nm wide
  (11 pitches). In `s5l_nor3_2` each 6-finger device ends back on its first
  net, so the PMOS stack parts at both boundaries (two gaps of 1,260 nm) while
  the NMOS parallel strip bridges both: 10,920 nm (26 pitches). The rail-side
  junction's strap then crosses a break: the `n1` strap runs `760..6800 nm` at
  `2730..2890 nm` over seven nodes, the first break between its third and
  fourth, and the `n2` strap `4540..10580 nm` at `2050..2210 nm` over seven,
  the second break between its third and fourth.
* **The junctions, measured.** In `s5l_nand3_1` the `n1` strap is
  `760..2600 nm` at `470..630 nm` over its three nodes and the `n2` strap
  `2020..3860 nm` at `810..970 nm` over its three; the `VSS` drops sit at
  `x = 3280..3440` and `4120..4280 nm`, 680 nm clear of the `n1` strap and
  exactly `m1_space` (180 nm) under the `n2` strap's lower edge, the tightest
  clearance of the AND/OR cell too. In `s5l_nor3_1` the `n1` strap is
  `760..2600 nm` at `2730..2890 nm`, the `n2` strap `2020..3860 nm` at
  `2050..2210 nm`, and the `VDD` drops start 520 nm above the `n2` strap. `Y`
  straps over two series nodes and two parallel nodes in each drive-1 cell
  (`340..1340 nm` at `810..970 nm` and `340..3020 nm` at `2050..2210 nm` in
  `s5l_nand3_1`, the mirror in `s5l_nor3_1`) and over four of each in
  `s5l_nor3_2` (`340..3020 nm` at `2050..2210 nm`, `340..10580 nm` at
  `810..970 nm`).
* **The three input pads sit at pad height, to the right of the bar.** The
  contact is at `1610 nm` and the labels at `y = 1680 nm`: one on the middle
  finger of each stack device for the odd folds (`x = 840`, `1680` and
  `2940 nm`) and one per block for `s5l_nor3_2` (`x = 840`, `4200` and
  `7980 nm`). The `Y` label sits on the bar at `(420, 1260) nm`, a grid point.

The generator reaches this drawing by the same route as the AND/OR cells --
after every ordinary pairing and the shared-track retry have refused -- and
only for the shape `_single_stage_three_input` accepts: three folded series
devices of one finger count in a chain from the pin to the rail, and parallel
devices of one finger count between the pin and the other rail. The code
requires a fold (two fingers or more) and nothing more: an odd fold gives the
break-free chain, an even fold the parted stack. Eight other folds of the same
shape (series 2, 4, 5 or 6 fingers over single-finger parallel devices, 3
over 2, 2 over 3, 3 over 4), drawn by refolding the two drive-1 entries with
each device's width scaled by its fold, also place
(`test_other_folds_of_the_same_shape_place`). No cell that placed before this
change changes its bytes: the 14 cells the pinned catalog placed at
`dcc7212` regenerate identically (each GDS compared by sha256 with the
generator at `dcc7212` on the same catalog), `test_committed_gds_fresh` and
the six control GDS are fresh (`./check-ci.sh layouts`), and the 292 tests
that existed before this change pass; three of them now read the three stack
cells of
`UnequalFingerCounts` placing after their fold where they refused on channel
tracks.

**Measured on the pinned inputs.** Catalog, config and census are
`2AMLogic/sg13cmos5l-stdcells@d4fe5b8`; the three single-stage catalog
entries and the pinned process and layout blocks are committed as
`layout/tests/fixtures/s5l_nand_nor3.json` (the blocks parse equal to
`t1_row3360.json`'s: 3360 nm row, 420 nm pitch, 350/330 nm margins, 440 nm
rails, `channel_tracks` left at its pinned 1).

| Cell | Width | Placement, `channel_tracks` 1--5 | DRC, curated `sg13cmos5l` deck | LVS against `design/gen_netlists.py` |
|---|---:|---|---|---|
| `s5l_nand3_1` | 4,620 nm (11 pitches) | places; the same GDS at every count | `clean`, 0 violations, 21 rules checked | `match`, 0 errors, 8 nets and 6 devices matched, 6 pins by name incl. `Y`, bodies `verified` |
| `s5l_nor3_1` | 4,620 nm (11 pitches) | places; the same GDS at every count | `clean`, 0 violations, 21 rules checked | `match`, 0 errors, 8 nets and 6 devices matched, 6 pins by name incl. `Y`, bodies `verified` |
| `s5l_nor3_2` | 10,920 nm (26 pitches) | places; the same GDS at every count | `clean`, 0 violations, 21 rules checked | `match`, 0 errors, 8 nets and 6 devices matched, 6 pins by name incl. `Y`, bodies `verified` |

Each GDS was generated in three independent processes and compared byte for
byte (`sha256:c238688e...` for `s5l_nand3_1`, `sha256:fdfdb788...` for
`s5l_nor3_1`, `sha256:f74f93c0...` for `s5l_nor3_2`; each report's
`provenance.input.content_hash`). Tool: klt `0.10.6.dev82+g0f4a9e37bebf` (git
`0f4a9e37bebf7330ad0f5c40bafbd769539b63ac`), KLayout `0.30.14` -- the build on
the host that ran it, not the `klt_install` commit, and not the
`0.10.6.dev52` build of the AND/OR reports. Deck `sg13cmos5l`, content hash
`sha256:fabcfa5293acf50dcf62c6212dc74ad5af1a0830143e93a93615b0a19a63690d`,
the hash the committed `s5l_nand4_1.json` and `s5l_and3_1.json` carry. The 21
rules are those of the runs above: `activ.{space,width}.1`,
`gatpoly.{space,width}.1`, `metal1.{space,width}.1` and fifteen `nwell.*`;
the deck models no `cont`, GatPoly-to-Activ or implant rule, so `clean` is a
result against those 21, not a sign-off. LVS pairs the six pins by name
(`A`, `B`, `C`, `Y`, `VDD`, `VSS`) with no layout-only or reference-only pin;
the two stack junctions carry no label in the layout and pair structurally
with the reference's `n1` and `n2`. The request is the AND/OR cells' shape
(`subckt-call`, `options.combine_devices`,
`layout.label_layers: {"metal0": [8, 25]}`).

Reproduce from the repository root. The generators' write mode prunes their
`--out` directory, so the GDS and the reference netlists go to a scratch
directory first (`layout/lvs/folded-stack/` also holds the other cells'
netlists):

```sh
probe=$(mktemp -d)
for cell in s5l_nand3_1 s5l_nor3_1 s5l_nor3_2; do
  jq --arg cell "$cell" '.cells = [.cells[] | select(.name == $cell)]' \
    layout/tests/fixtures/s5l_nand_nor3.json > "$probe/$cell.json"
  python3 layout/gen_layouts.py --config "$probe/$cell.json" --out "$probe/gds-$cell"
  cmp "$probe/gds-$cell/$cell.gds" layout/drc/folded-stack/$cell.gds   # byte-identical
  klt drc layout/drc/folded-stack/$cell.gds --deck sg13cmos5l --format json \
    -o layout/drc/folded-stack/$cell.json
  klt lvs layout/lvs/folded-stack/$cell.request.json --format json \
    -o layout/lvs/folded-stack/$cell.json
done
python3 design/gen_netlists.py --config layout/tests/fixtures/s5l_nand_nor3.json \
  --out "$probe/netlists"
for cell in s5l_nand3_1 s5l_nor3_1 s5l_nor3_2; do
  cmp "$probe/netlists/$cell.spice" layout/lvs/folded-stack/$cell.spice
done
klt drc --check layout/drc/folded-stack/s5l_nand3_1.json --rerun   # status: match
klt lvs --check layout/lvs/folded-stack/s5l_nand3_1.json --rerun   # status: match
```

Committed evidence: the three GDS and their DRC reports under
`layout/drc/folded-stack/`; the three reference netlists, LVS requests and
reports under `layout/lvs/folded-stack/`. CI has no klt, so
`test_gen_layouts.py::SingleStageThreeInputStack` regenerates all three GDS
byte for byte, re-renders all three netlists, and checks each report's
recorded input hashes against the committed bytes; the `--check --rerun` lines
were run by hand for all three cells on the build above (`status: match` for
all six reports). Supplementary, and not a record: the same three GDS were
also `clean` with 0 violations on the `sg13g2` deck's 30 rules, which include
the `cont`, GatPoly-to-Activ and `psd` rules (`klt drc <gds> --deck sg13g2`);
the eight refolded variants above were `clean` on both decks too; those
reports are not committed.

Not established by this run: DRC or LVS of any of the three cells abutted
with a neighbour (per-cell reports on the GDS alone), pin access from a
router (the `Y` label sits on the bar at `(420, 1260) nm`, inside the cell,
as the other folded cells' output labels do), parasitics or timing, and the
downstream `sg13cmos5l-stdcells` census, which was not re-run in that
repository.

**Cohort, re-measured on the pinned catalog after this change.** The
generator places 17 of the 40 cells where it placed 14 at `dcc7212`: the six
buffers and inverters, the four four-input cells, `s5l_and2_1`, `s5l_or2_1`,
`s5l_and3_1`, `s5l_or3_1`, and the three cells of this run. Each places with
the same GDS at `channel_tracks` 1 through 5. The 23 others refuse exactly as
before at each count: the track-count refusal until the count is allowed,
then `channel too short for track 2 of <net>` (`s5l_and2_2`, `s5l_or2_2`:
already at 2 tracks). That is a generator count on the sibling's catalog, not
a sibling result.

| Group | Cells | What keeps it out of this construction |
|---|---|---|
| folded output inverter | `s5l_and2_2`, `s5l_or2_2` | the inverter is not single-finger (drive 2 folds it in two): its output has an island at each end of both strips, which needs a join of its own |
| three in series, output inverter | `s5l_and3_2`, `s5l_or3_2` | as above |
| inverted input | `s5l_nand2b_1`, `s5l_nor2b_1`, `s5l_nand3b_1` | the inverter drives a stack gate, not an output: a fourth device in each strip, which neither three-device shape accepts (`s5l_nand3b_1` needs 4 tracks) |
| series-parallel networks | `s5l_a21o_1/2`, `s5l_a21oi_1/2`, `s5l_o21ai_1`, `s5l_a22oi_1`, `s5l_a221oi_1` | not one series chain: two internal nets per strip |
| folded two-input | `s5l_nand2_1/2`, `s5l_nor2_1/2` | issue #348's: at 3 through 5 tracks `Metal1 of Y overlaps n1` (NAND) and no Metal1-clean gate-contact spot for `A` (NOR); implementation follows ratified `spec/0004` |

The five cells outside the height-limited cohort (`s5l_mux2_1`, `s5l_mux2_2`,
`s5l_mux4_1`, `s5l_xnor2_1`, `s5l_xor2_1`) refuse as before as well.
**Proposed follow-up work; none is drawn, placed or checked here:** a join
for the folded output inverter, which `s5l_and2_2`/`s5l_or2_2` and
`s5l_and3_2`/`s5l_or3_2` wait for; the inverted-input variants, whose input
inverter would take the place this run shows the output inverter taking; the
seven series-parallel cells; and the downstream
`sg13cmos5l-stdcells` census and its T1 item 2.

#### Two-input folded stacks with a folded output inverter (issue #384)

Appended 2026-12-16; the sections above are the earlier record and are not
rewritten. This is item 2 of the two-input cohort assessment above: the
two-input AND/OR construction beside an output inverter that is folded too.
Under the sizing rule a drive-2 cell leaves the first stage at unit drive and
doubles the inverter, so `s5l_and2_2` draws the stack of `s5l_and2_1` -- NMOS
`A`, `B` as two series devices of 2 fingers x 740 nm and PMOS `A`, `B` as two
parallel devices of 2 fingers x 560 nm -- beside an inverter of 2 fingers x
740 nm (NMOS) and 2 fingers x 1120 nm (PMOS); `s5l_or2_2` is the mirror
(PMOS 2 x 1120 nm in series, NMOS 2 x 370 nm in parallel, the same
inverter). On `origin/main` at `f666704` both refused at every track count,
re-measured here with the census recipe:

| `channel_tracks` | `s5l_and2_2`, `s5l_or2_2` before this change |
|---:|---|
| 1 | `nets ['n1', 'X_i'] need 2 channel tracks, config allows 1` |
| 2 -- 5 | `channel too short for track 2 of net X_i` |

* **A folded inverter alternates its output with its rail.** Two fingers put
  three diffusion nodes in each strip: the output at `420 nm`, the rail at
  `840 nm`, the output again at `1260 nm`. The single-finger inverter of the
  drive-1 cells has one output node per strip, joined by a full-height bar
  (`470..2890 nm`); the folded one has two per strip, separated by the
  inverter's own source.
* **Both islands take the channel-facing row, under one strap per strip.** In
  both cells the NMOS output islands take the upper contact row, one strap
  `340..1340 nm` at `810..970 nm`, and the PMOS islands the lower one,
  `340..1340 nm` at `2050..2210 nm`. The inverter's rail node between them
  keeps the rail-facing row and drops to its rail clear of the strap: in the
  NMOS strip `x = 760..920 nm` from the rail up to `630 nm`, exactly
  `m1_space` (180 nm) under the strap -- the tightest clearance of this
  construction, in both cells; in the PMOS strip from `2730 nm` up to the
  VDD rail, 520 nm above it. In the drive-1 cells the parallel strip's
  inverter source carries a contact on every row of its fingers (three for
  the PMOS, two for the NMOS); here it keeps the rail-facing one.
* **One bar joins the two straps in the first column.** `340..500 nm` at
  `810..2210 nm`, issue #256's direct join, as the single-stage cells' pin
  bar does it: the output is one conductor of three boxes and takes no
  channel track. Its label sits on the bar at `(420, 1260) nm`, a grid point.
* **The stage output's pad moves to the inverter's second finger.** The
  drive-1 cells put the `X_i` pad on the right side of the first gate column
  (contact centred at `780 nm`). Here that side leaves 55 nm to the second
  finger's stripe, under the 180 nm `poly_space`, and the left side
  (centred at `480 nm`) is on the output's bar. The pad therefore sits
  centred on the second finger's stripe, contact `970..1130 nm` at `1610 nm`
  in both cells, 470 nm clear of the bar, and the stage output's one run
  starts there: `970..5540 nm` at pad height, `1610..1770 nm`, in
  `s5l_and2_2` (the PMOS strip in parallel; the `A` and `B` pads on the
  channel floor, contact at `1230 nm`, labels at `y = 1260 nm`), and on the
  floor track, `1200..1360 nm`, in `s5l_or2_2` (the `A` and `B` pads at pad
  height, labels at `y = 1680 nm`). The run clears the output's NMOS strap
  by 640 nm and 230 nm and its PMOS strap by 280 nm: `X` and `X_i` are
  separate conductors, at least a `m1_space` apart everywhere.
* **The stack is the drive-1 cells'.** The `n1` strap runs `2860..5540 nm`
  over its three nodes, at `810..970 nm` in `s5l_and2_2` and at
  `2050..2210 nm` in `s5l_or2_2`; the stage output's own series nodes join
  at `2440..3440 nm` on the rail-facing row. The cell is 5,880 nm wide
  (14 pitches) against the drive-1 cell's 5,460.

The generator reaches this drawing by the same route as before -- after
every ordinary pairing and the shared-track retry have refused -- and only
for the shape `_folded_two_input` accepts: two folded series devices of one
even finger count, parallel devices folded with that count, and an output
inverter of one finger count on both strips, single-finger or folded. A
folded inverter adds its output to the channel-facing edge of both strips
and moves the parallel strip's rail net to the rail-facing one (the series
strip's rail net already sits there); the leftmost island of each strap is
then a terminal facing the other strip, and the direct join of issue #256
draws the bar. An inverter folded on one strip only, or one whose two strips
end on different nets, is not the shape. An inverter of 3 or 4 fingers on
both strips, drawn by refolding the pinned entries with each finger keeping
its width, places too (15 and 16 pitches;
`test_other_folds_of_the_output_inverter_place`). No cell that placed before
this change changes its bytes: the 17 cells the pinned catalog placed at
`f666704` regenerate identically (each GDS compared by sha256 with the
generator at `f666704` on the same catalog, at `channel_tracks` 1 through
5), `test_committed_gds_fresh` and the six control GDS are fresh
(`./check-ci.sh layouts`), and the 300 tests that existed before this change
pass.

**Measured on the pinned inputs.** Catalog, config and census are
`2AMLogic/sg13cmos5l-stdcells@d4fe5b8`; the two drive-2 catalog entries are
two of the four in the committed `layout/tests/fixtures/s5l_and_or.json`,
unchanged (its process and layout blocks parse equal to `t1_row3360.json`'s:
3360 nm row, 420 nm pitch, 350/330 nm margins, 440 nm rails,
`channel_tracks` left at its pinned 1).

| Cell | Width | Placement, `channel_tracks` 1--5 | DRC, curated `sg13cmos5l` deck | LVS against `design/gen_netlists.py` |
|---|---:|---|---|---|
| `s5l_and2_2` | 5,880 nm (14 pitches) | places; the same GDS at every count | `clean`, 0 violations, 21 rules checked | `match`, 0 errors, 7 nets and 6 devices matched, 5 ports by name incl. `X`, plus the extracted `X_i` pin (layout-only), bodies `verified` |
| `s5l_or2_2` | 5,880 nm (14 pitches) | places; the same GDS at every count | `clean`, 0 violations, 21 rules checked | `match`, 0 errors, 7 nets and 6 devices matched, 5 ports by name incl. `X`, plus the extracted `X_i` pin (layout-only), bodies `verified` |

Each GDS was generated in independent processes and compared byte for byte
(`sha256:f2afbd8a...` for `s5l_and2_2`, `sha256:dd13242e...` for
`s5l_or2_2`; each report's `provenance.input.content_hash`). Tool: klt
`0.10.6.dev83+g7c53cedc8851` (git `7c53cedc88519ed6259050be5c909b45d85d48e7`),
KLayout `0.30.14` -- the build on the host that ran it, not the `klt_install`
commit, and not the `0.10.6.dev82` build of the single-stage reports. Deck
`sg13cmos5l`, content hash
`sha256:fabcfa5293acf50dcf62c6212dc74ad5af1a0830143e93a93615b0a19a63690d`,
the hash the committed `s5l_nand4_1.json` and `s5l_and3_1.json` carry. The 21
rules are those of the runs above: `activ.{space,width}.1`,
`gatpoly.{space,width}.1`, `metal1.{space,width}.1` and fifteen `nwell.*`;
the deck models no `cont`, GatPoly-to-Activ or implant rule, so `clean` is a
result against those 21, not a sign-off. LVS pairs the seven nets. The
reference subcircuit declares five ports, `A`, `B`, `X`, `VDD`, `VSS`, and
the layout side reports six pins (`pins`: layout 6, reference 5, matched 6):
the five ports by name plus `X_i`, the internal stage net, which the
extractor marks as a pin and pairs with the reference's internal `X_I`. The
reports' `pin_set_difference` is `layout_only_pins: ["X_i"]` and no
reference-only pin; the regression asserts it. The stack junction carries
no label in the layout and pairs structurally with the reference's `n1`. The
pinned catalog names the two-input AND/OR output `X`; the issue's acceptance
criterion for this increment says `Y`, which is not a net of these cells, so
the named output pin checked here is `X`. The request is the earlier cells'
shape (`subckt-call`, `options.combine_devices`, `layout.label_layers:
{"metal0": [8, 25]}`).

Reproduce from the repository root. The generators' write mode prunes their
`--out` directory, so the GDS and the reference netlists go to a scratch
directory first (`layout/lvs/folded-stack/` also holds the other cells'
netlists):

```sh
probe=$(mktemp -d)
for cell in s5l_and2_2 s5l_or2_2; do
  jq --arg cell "$cell" '.cells = [.cells[] | select(.name == $cell)]' \
    layout/tests/fixtures/s5l_and_or.json > "$probe/$cell.json"
  python3 layout/gen_layouts.py --config "$probe/$cell.json" --out "$probe/gds-$cell"
  cmp "$probe/gds-$cell/$cell.gds" layout/drc/folded-stack/$cell.gds   # byte-identical
  klt drc layout/drc/folded-stack/$cell.gds --deck sg13cmos5l --format json \
    -o layout/drc/folded-stack/$cell.json
  klt lvs layout/lvs/folded-stack/$cell.request.json --format json \
    -o layout/lvs/folded-stack/$cell.json
done
jq '.cells = [.cells[] | select(.drive == 2)]' layout/tests/fixtures/s5l_and_or.json \
  > "$probe/s5l-two-input-drive2.json"
python3 design/gen_netlists.py --config "$probe/s5l-two-input-drive2.json" --out "$probe/netlists"
cmp "$probe/netlists/s5l_and2_2.spice" layout/lvs/folded-stack/s5l_and2_2.spice
cmp "$probe/netlists/s5l_or2_2.spice" layout/lvs/folded-stack/s5l_or2_2.spice
klt drc --check layout/drc/folded-stack/s5l_and2_2.json --rerun   # status: match
klt lvs --check layout/lvs/folded-stack/s5l_and2_2.json --rerun   # status: match
```

Committed evidence: the two GDS and their DRC reports under
`layout/drc/folded-stack/`; the two reference netlists, LVS requests and
reports under `layout/lvs/folded-stack/`. CI has no klt, so
`test_gen_layouts.py::FoldedTwoInputStack` regenerates both GDS byte for
byte, re-renders both netlists, and checks each report's recorded input
hashes against the committed bytes; the `--check --rerun` lines were run by
hand for both cells on the build above (`status: match` for all four
reports). Supplementary, and not a record: the same two GDS were also
`clean` with 0 violations on the `sg13g2` deck's 30 rules, which include the
`cont`, GatPoly-to-Activ and `psd` rules (`klt drc <gds> --deck sg13g2`);
so were the four refolded variants above, on both decks; those reports are
not committed.

Not established by this run: DRC or LVS of either cell abutted with a
neighbour (per-cell reports on the GDS alone), pin access from a router (the
`X` label sits on the output's bar at `(420, 1260) nm`, inside the cell, as
the other folded cells' output labels do), parasitics or timing -- the
inverter's rail node now has one contact per strip -- and the downstream
`sg13cmos5l-stdcells` census, which was not re-run in that repository.

**Cohort, re-measured on the pinned catalog after this change.** The
generator places 19 of the 40 cells where it placed 17 at `f666704`: the six
buffers and inverters, the four four-input cells, `s5l_and2_1`, `s5l_or2_1`,
`s5l_and2_2`, `s5l_or2_2`, `s5l_and3_1`, `s5l_or3_1`, and the three
single-stage cells. Each places with the same GDS at `channel_tracks` 1
through 5. The 21 others refuse exactly as before at each count, with the
same diagnostic: the track-count refusal until the count is allowed, then,
for all but the folded two-input cells, `channel too short for track 2 of
<net>`. At five tracks `s5l_nand2_1` reports `Metal1 of Y overlaps n1` and
`s5l_nor2_1` a gate-contact placement failure for `A` (last row of the table
below). That is a generator count on the sibling's catalog, not a sibling
result.

| Group | Cells | What keeps it out of this construction |
|---|---|---|
| three in series, output inverter | `s5l_and3_2`, `s5l_or3_2` | a folded inverter beside the three-device stack: this run's join is on the two-device shape only, and the three-input shape check still wants a single-finger inverter |
| inverted input | `s5l_nand2b_1`, `s5l_nor2b_1`, `s5l_nand3b_1` | the inverter drives a stack gate, not an output: a fourth device in each strip, which no shape here accepts |
| series-parallel networks | `s5l_a21o_1/2`, `s5l_a21oi_1/2`, `s5l_o21ai_1`, `s5l_a22oi_1`, `s5l_a221oi_1` | not one series chain: two internal nets per strip |
| folded two-input | `s5l_nand2_1/2`, `s5l_nor2_1/2` | issue #348's: at 3 through 5 tracks `Metal1 of Y overlaps n1` (NAND) and no Metal1-clean gate-contact spot for `A` (NOR); implementation follows ratified `spec/0004` |

The five cells outside the height-limited cohort (`s5l_mux2_1`, `s5l_mux2_2`,
`s5l_mux4_1`, `s5l_xnor2_1`, `s5l_xor2_1`) refuse as before as well.
**Proposed follow-up work; none is drawn, placed or checked here:** this
join on the three-input stack, where the inverter follows a single break and
its rail node is a third rail drop beside the junction straps
(`s5l_and3_2`/`s5l_or3_2`); the inverted-input variants, whose input
inverter would take the place the output inverter takes here; the seven
series-parallel cells; and the downstream `sg13cmos5l-stdcells` census and
its T1 item 2.

#### Three-input folded stacks with a folded output inverter (issue #384)

Appended 2026-12-16; the sections above are the earlier record and are not
rewritten. This is the follow-up the section above names: the three-device
stack of "Three-input folded stacks on the SG13CMOS5L row" beside an output
inverter that is folded too, with the two-input section's join. Under the
sizing rule a drive-2 cell leaves the first stage at unit drive and doubles
the inverter, so `s5l_and3_2` draws the stack of `s5l_and3_1` -- NMOS `A`,
`B`, `C` as three series devices of 3 fingers x 740 nm and PMOS `A`, `B`,
`C` as three parallel devices of 1 finger x 1120 nm -- beside an inverter
of 2 fingers x 740 nm (NMOS) and 2 fingers x 1120 nm (PMOS); `s5l_or3_2` is
the mirror (PMOS 3 x 1120 nm in series, NMOS 1 x 740 nm in parallel, the
same inverter). On `origin/main` at `75ad0cb` both refused at every track
count, re-measured here with the census recipe:

| `channel_tracks` | `s5l_and3_2`, `s5l_or3_2` before this change |
|---:|---|
| 1 | `nets ['n1', 'n2', 'X_i'] need 3 channel tracks, config allows 1` |
| 2 | `nets ['n1', 'n2', 'X_i'] need 3 channel tracks, config allows 2` |
| 3 -- 5 | `channel too short for track 2 of net n2` |

* **The inverter's join is the two-input cells'.** Two fingers put three
  diffusion nodes in each strip of the inverter: the output at `420 nm`, the
  rail at `840 nm`, the output again at `1260 nm`. In both cells the NMOS
  output islands take the upper contact row under one strap,
  `340..1340 nm` at `810..970 nm`, and the PMOS islands the lower one,
  `340..1340 nm` at `2050..2210 nm`. One bar in the first column,
  `340..500 nm` at `810..2210 nm`, issue #256's direct join, makes the
  output one conductor of three boxes that takes no channel track. Its
  label sits on the bar at `(420, 1260) nm`, a grid point.
* **The inverter's rail node is a third rail drop on the series strip.**
  Between its two islands the inverter's source keeps the rail-facing row
  of each strip and drops to its rail, clear of the output's strap beside
  it: in the NMOS strip `x = 760..920 nm` from the rail up to `630 nm`,
  exactly `m1_space` (180 nm) under the strap -- in both cells, whichever
  strip is the series one; in the PMOS strip from `2730 nm` up to the VDD
  rail, 520 nm above it. On the series strip of `s5l_and3_2` the rail net is
  therefore three `VSS` drops, the inverter's and the third device's two
  (`x = 760..920`, `5380..5540` and `6220..6380 nm`); on that of
  `s5l_or3_2` three `VDD` drops at the same x.
* **The stack is the drive-1 cells', one column to the right.** The
  inverter takes one column more, so the break and everything after it move
  one pitch. In `s5l_and3_2` the `X_i` strap is `2440..3440 nm` at
  `810..970 nm`, the `n2` junction `4120..5960 nm` on that row, and the
  `n1` junction the rail-facing row, `2860..4700 nm` at `470..630 nm`; the
  parallel strip straps `X_i` at `2440..5120 nm` on `2050..2210 nm`. In
  `s5l_or3_2` the mirror puts `n1` at `2730..2890 nm` and `X_i`
  (`2440..3440 nm`) and `n2` on `2050..2210 nm`. The rail-side junction's
  strap is again exactly `m1_space` above the middle rail drop's top where
  the stack is the NMOS one, so `s5l_and3_2` carries the drive-1
  construction's tight clearance and the two-input drive-2 one's on the
  same row.
* **The stage output's pad moves to the inverter's second finger.** As in
  the two-input cells the output's bar takes the inverter's first gate
  column, so the `X_i` pad sits centred on the second finger's stripe,
  contact `970..1130 nm` at `1610 nm` in both cells, and the stage output's
  one run starts there: `970..2600 nm` at pad height, `1610..1770 nm`. The
  run clears the output's bar by 470 nm, its NMOS strap by 640 nm and its
  PMOS strap by 280 nm: `X` and `X_i` are separate conductors, at least a
  `m1_space` apart everywhere. The three input pads sit on the run's row to
  its right, each on its device's stripe nearest the run that clears it:
  `A` on its middle finger (contact `3070..3230 nm`), `B` and `C` on their
  first (`3910..4070 nm` and `5170..5330 nm`), labels at `y = 1680 nm`. The
  cell is 6,720 nm wide (16 pitches) against the drive-1 cell's 6,300.

The generator reaches this drawing by the same route as before -- after
every ordinary pairing and the shared-track retry have refused -- and only
for the shape `_folded_three_input` now accepts: three folded series devices
of one odd finger count, single-finger parallel devices, and an output
inverter of one finger count on both strips, single-finger or folded. A
folded inverter adds its output to the channel-facing edge of both strips
(both already hold their rail net on the rail-facing one), which makes the
leftmost island of each strap a terminal facing the other strip, and the
direct join of issue #256 draws the bar. An inverter folded on one strip
only, or one whose two strips end on different nets, is not the shape. An
inverter of 3 or 4 fingers on both strips, drawn by refolding the pinned
entries with each finger keeping its drawn width, places too (17 and 18
pitches; `test_other_folds_of_the_output_inverter_place`). No cell that
placed before this change changes its bytes: the 19 cells the pinned
catalog placed at `75ad0cb` regenerate identically (each GDS compared by
sha256 with the generator at `75ad0cb` on the same catalog, at
`channel_tracks` 1 through 5), `test_committed_gds_fresh` and the six
control GDS are fresh (`./check-ci.sh layouts`), and
`python3 -m pytest layout/tests design/tests` passes: 307 tests and 187
subtests, against 303 and 175 before this change.

**Measured on the pinned inputs.** Catalog, config and census are
`2AMLogic/sg13cmos5l-stdcells@d4fe5b8`; the two drive-2 catalog entries are
two of the four in the committed `layout/tests/fixtures/s5l_and_or3.json`,
unchanged (its process and layout blocks parse equal to `t1_row3360.json`'s:
3360 nm row, 420 nm pitch, 350/330 nm margins, 440 nm rails,
`channel_tracks` left at its pinned 1).

| Cell | Width | Placement, `channel_tracks` 1--5 | DRC, curated `sg13cmos5l` deck | LVS against `design/gen_netlists.py` |
|---|---:|---|---|---|
| `s5l_and3_2` | 6,720 nm (16 pitches) | places; the same GDS at every count | `clean`, 0 violations, 21 rules checked | `match`, 0 errors, 9 nets and 8 devices matched, 6 ports by name incl. `X`, plus the extracted `X_i` pin (layout-only), bodies `verified` |
| `s5l_or3_2` | 6,720 nm (16 pitches) | places; the same GDS at every count | `clean`, 0 violations, 21 rules checked | `match`, 0 errors, 9 nets and 8 devices matched, 6 ports by name incl. `X`, plus the extracted `X_i` pin (layout-only), bodies `verified` |

Each GDS was generated in three independent processes and compared byte for
byte (`sha256:0c1fa09d...` for `s5l_and3_2`, `sha256:3f13dcf4...` for
`s5l_or3_2`; each report's `provenance.input.content_hash`), and the
reproduction below finds each committed GDS byte for byte the generator's
(`cmp`). Tool: klt
`0.10.6.dev83+g7c53cedc8851` (git `7c53cedc88519ed6259050be5c909b45d85d48e7`),
KLayout `0.30.14` -- the build on the host that ran it, not the
`klt_install` commit, and the same build as the two-input folded-inverter
reports. Deck `sg13cmos5l`, content hash
`sha256:fabcfa5293acf50dcf62c6212dc74ad5af1a0830143e93a93615b0a19a63690d`,
the hash the committed `s5l_nand4_1.json` and `s5l_and3_1.json` carry. The
21 rules are those of the runs above: `activ.{space,width}.1`,
`gatpoly.{space,width}.1`, `metal1.{space,width}.1` and fifteen `nwell.*`;
the deck models no `cont`, GatPoly-to-Activ or implant rule, so `clean` is a
result against those 21, not a sign-off. LVS pairs the seven nets of the
drive-1 cell the same way: `A`, `B`, `C`, `X`, `VDD`, `VSS` and `X_i` by
name, and the two stack junctions, which carry no label in the layout,
structurally with the reference's `n1` and `n2`. **How LVS accounts for
`X_i`:** the reference subcircuit declares six ports, `A`, `B`, `C`, `X`,
`VDD`, `VSS`; the layout side reports seven pins (`pins`: layout 7,
reference 6, matched 7) -- the six ports plus `X_i`, the internal stage net,
which the extractor marks as a pin and pairs with the reference's internal
`X_I`. The reports' `pin_set_difference` is
`layout_only_pins: ["X_i"]` and no reference-only pin; the regression
asserts it for all four three-input cells, whose drive-1 reports carry the
same difference. The request is the earlier cells' shape (`subckt-call`,
`options.combine_devices`, `layout.label_layers: {"metal0": [8, 25]}`).

Reproduce from the repository root. The generators' write mode prunes their
`--out` directory, so the GDS and the reference netlists go to a scratch
directory first (`layout/lvs/folded-stack/` also holds the other cells'
netlists):

```sh
probe=$(mktemp -d)
for cell in s5l_and3_2 s5l_or3_2; do
  jq --arg cell "$cell" '.cells = [.cells[] | select(.name == $cell)]' \
    layout/tests/fixtures/s5l_and_or3.json > "$probe/$cell.json"
  python3 layout/gen_layouts.py --config "$probe/$cell.json" --out "$probe/gds-$cell"
  cmp "$probe/gds-$cell/$cell.gds" layout/drc/folded-stack/$cell.gds   # byte-identical
  klt drc layout/drc/folded-stack/$cell.gds --deck sg13cmos5l --format json \
    -o layout/drc/folded-stack/$cell.json
  klt lvs layout/lvs/folded-stack/$cell.request.json --format json \
    -o layout/lvs/folded-stack/$cell.json
done
jq '.cells = [.cells[] | select(.drive == 2)]' layout/tests/fixtures/s5l_and_or3.json \
  > "$probe/s5l-three-input-drive2.json"
python3 design/gen_netlists.py --config "$probe/s5l-three-input-drive2.json" --out "$probe/netlists"
cmp "$probe/netlists/s5l_and3_2.spice" layout/lvs/folded-stack/s5l_and3_2.spice
cmp "$probe/netlists/s5l_or3_2.spice" layout/lvs/folded-stack/s5l_or3_2.spice
klt drc --check layout/drc/folded-stack/s5l_and3_2.json --rerun   # status: match
klt lvs --check layout/lvs/folded-stack/s5l_and3_2.json --rerun   # status: match
```

Committed evidence: the two GDS and their DRC reports under
`layout/drc/folded-stack/`; the two reference netlists, LVS requests and
reports under `layout/lvs/folded-stack/`. CI has no klt, so
`test_gen_layouts.py::FoldedThreeInputStack` regenerates both GDS byte for
byte, re-renders both netlists, and checks each report's recorded input
hashes against the committed bytes; the `--check --rerun` lines were run by
hand for both cells on the build above (`status: match` for all four
reports, and the four reports are byte for byte the same on an independent
rerun). Supplementary, and not a record: the same two GDS were also `clean`
with 0 violations on the `sg13g2` deck's 30 rules, which include the
`cont`, GatPoly-to-Activ and `psd` rules (`klt drc <gds> --deck sg13g2`);
so were the four refolded variants above, on both decks; those reports are
not committed.

Not established by this run: DRC or LVS of either cell abutted with a
neighbour (per-cell reports on the GDS alone), pin access from a router (the
`X` label sits on the output's bar at `(420, 1260) nm`, inside the cell, as
the other folded cells' output labels do), parasitics or timing -- the
inverter's rail node now has one contact per strip -- and the downstream
`sg13cmos5l-stdcells` census, which was not re-run in that repository.

**Cohort, re-measured on the pinned catalog after this change.** The
generator places 21 of the 40 cells where it placed 19 at `75ad0cb`: the six
buffers and inverters, the four four-input cells, `s5l_and2_1`, `s5l_or2_1`,
`s5l_and2_2`, `s5l_or2_2`, `s5l_and3_1`, `s5l_or3_1`, `s5l_and3_2`,
`s5l_or3_2`, and the three single-stage cells. Each places with the same
GDS at `channel_tracks` 1 through 5. The 19 others refuse exactly as before
at each count, with the same diagnostic: the track-count refusal until the
count is allowed, then, for all but the folded two-input cells,
`channel too short for track 2 of <net>`. At five tracks `s5l_nand2_1`
reports `Metal1 of Y overlaps n1` and `s5l_nor2_1` a gate-contact placement
failure for `A` (last row of the table below). That is a generator count on
the sibling's catalog, not a sibling result.

| Group | Cells | What keeps it out of this construction |
|---|---|---|
| inverted input | `s5l_nand2b_1`, `s5l_nor2b_1`, `s5l_nand3b_1` | the inverter drives a stack gate, not an output: a fourth device in each strip, which no shape here accepts |
| series-parallel networks | `s5l_a21o_1/2`, `s5l_a21oi_1/2`, `s5l_o21ai_1`, `s5l_a22oi_1`, `s5l_a221oi_1` | not one series chain: two internal nets per strip |
| folded two-input | `s5l_nand2_1/2`, `s5l_nor2_1/2` | issue #348's: at 3 through 5 tracks `Metal1 of Y overlaps n1` (NAND) and no Metal1-clean gate-contact spot for `A` (NOR); implementation follows ratified `spec/0004` |

The five cells outside the height-limited cohort (`s5l_mux2_1`, `s5l_mux2_2`,
`s5l_mux4_1`, `s5l_xnor2_1`, `s5l_xor2_1`) refuse as before as well, so ten
cells of the 21-cell Metal1 cohort remain. **Proposed follow-up work; none
is drawn, placed or checked here:** the inverted-input variants, whose input
inverter would take the place the output inverter takes here; the seven
series-parallel cells; the four folded `nand2`/`nor2` cells under ratified
`spec/0004` from #348 and #400; and the downstream `sg13cmos5l-stdcells`
census and its T1 item 2.

#### Two-input folded stacks with an input inverter (issue #384)

On 2026-12-16, the one-track generator count rose from **21 to 23 of 40**
on the catalog and row config from `2AMLogic/sg13cmos5l-stdcells` at
`d4fe5b8f60238898c6cf8c7bc3c349a50c7a5f90`. The
[fixture](tests/fixtures/s5l_nand2b_nor2b.json) preserves both catalog
entries, process values, layers and rules. The cells measure 5460 × 3360 nm
at 420 nm pitch, with 350/330 nm diffusion margins and 440 nm rails.

At `46a369f` both cells requested three tracks for `Y`, `n1` and the
inverted input at settings 1 and 2. At settings 3 through 5 they stopped
at `channel too short for track 2 of net n1`. The fallback now uses the
two-input stack's alternating contact rows to strap `n1` and the series
side of `Y` locally. The single-finger inverter sits beside the gate it
drives, on the left for NAND and the right for NOR. Its drains face the
diffusion break shared by both strips. Extending the adjacent gate's poly
into that break puts the driven contact midway across the gap. This leaves
470 nm between the two Metal1 runs on the same track, above the 180 nm
minimum. The external input pads sit on the opposite side of the channel.

| Cell | Track y (nm) | Inverter net and x span (nm) | `Y` x span (nm) | DRC | LVS |
|---|---:|---|---:|---|---|
| `s5l_nand2b_1` | 1610–1770 | `A_N_b` 760–1550 | 2020–5120 | [0 violations](drc/folded-stack/s5l_nand2b_1.json) | [match](lvs/folded-stack/s5l_nand2b_1.json) |
| `s5l_nor2b_1` | 1230–1390 | `B_N_b` 3910–4700 | 340–3440 | [0 violations](drc/folded-stack/s5l_nor2b_1.json) | [match](lvs/folded-stack/s5l_nor2b_1.json) |

LVS matched all six devices and seven nets per cell with verified bodies,
zero errors and zero mismatches. The five reference ports matched by
name (`A_N B Y VDD VSS` and `A B_N Y VDD VSS`). Extraction also reports
one layout-only pin per cell. It pairs `A_N_b` with internal `A_N_B` and
`B_N_b` with internal `B_N_B`. Each net connects both inverter drains to
one NMOS gate and one PMOS gate. The reports give `Y` a separate net ID.
The regression independently checks that the two Metal1 components are
distinct and that only the inverted input has a gate contact.

Two independent one-track generations per cell matched the committed GDS
byte for byte. Settings 2 through 5 gave the same bytes. All four report
replays matched with klt `0.10.6.dev83+g7c53cedc8851` (commit
`7c53cedc88519ed6259050be5c909b45d85d48e7`), KLayout `0.30.14` and the
curated `sg13cmos5l` deck
`sha256:fabcfa5293acf50dcf62c6212dc74ad5af1a0830143e93a93615b0a19a63690d`.
DRC covers 21 rules per isolated cell. Contact, poly-to-active and implant
rules, abutment and router access are outside this check.
As a supplementary check, `klt drc <gds> --deck sg13g2` also found zero
violations across 30 rules per cell, including contact and poly-to-active
checks. The committed reports use the `sg13cmos5l` deck.

To reproduce from the repository root, use separate scratch directories
because the generators prune their output directories. The fresh reports
also matched the committed files byte for byte.

```sh
set -e
probe=$(mktemp -d)
fixture=layout/tests/fixtures/s5l_nand2b_nor2b.json
python3 design/gen_netlists.py --config "$fixture" --out "$probe/netlists"
for cell in s5l_nand2b_1 s5l_nor2b_1; do
  drc=layout/drc/folded-stack/$cell
  lvs=layout/lvs/folded-stack/$cell
  cmp "$probe/netlists/$cell.spice" "$lvs.spice"
  jq --arg cell "$cell" '.cells |= map(select(.name == $cell))' "$fixture" > "$probe/$cell.json"
  for run in 1 2; do
    python3 layout/gen_layouts.py --config "$probe/$cell.json" --out "$probe/$cell-$run"
    cmp "$probe/$cell-$run/$cell.gds" "$drc.gds"
  done
  klt drc "$drc.gds" --deck sg13cmos5l --format json -o "$probe/$cell.drc.json"
  klt lvs "$lvs.request.json" --format json -o "$probe/$cell.lvs.json"
  cmp "$probe/$cell.drc.json" "$drc.json"
  cmp "$probe/$cell.lvs.json" "$lvs.json"
  klt drc --check "$drc.json" --rerun
  klt lvs --check "$lvs.json" --rerun
done
python3 -m pytest layout/tests design/tests
```

For the catalog comparison, use one cell per invocation as above, replacing
the fixture filter with the following command. Set `catalog` and `config`
to the pinned downstream `design/cells.json` and
`layout/sg13cmos5l-cells.config.json`. Run each entry with both the
`46a369f` and current generators at the configured one track.

```sh
jq --slurpfile catalog "$catalog" --arg cell "$cell" \
  '.cells = [$catalog[0].cells[] | select(.name == $cell)]' "$config" > "$probe/$cell.json"
```

All 21 prior placements retained identical GDS bytes. The other 17 cells
retained exit 3 and the same diagnostics, including the five mux and XOR
family cells outside the original cohort. Eight of the original 21
height-limited cells remain. The issue checklist tracks the next steps.

- [x] Route and verify `s5l_nand2b_1` and `s5l_nor2b_1`.
- [ ] Route the three-input stack with an input inverter, `s5l_nand3b_1`.
- [ ] Investigate the seven series-parallel cells (`s5l_a21o_1/2`,
  `s5l_a21oi_1/2`, `s5l_o21ai_1`, `s5l_a22oi_1`, `s5l_a221oi_1`).
- [ ] Track folded `s5l_nand2_1/2` and `s5l_nor2_1/2` under #348 and
  [spec 0004](../spec/0004-second-intra-cell-routing-layer.md).
- [ ] Re-run the downstream census and assess T1 item 2 against the 40-cell target.

#### Three-input folded stack with an input inverter (issue #384)

On 2026-12-17, the one-track generator count rose from **23 to 24 of 40**
on the catalog and row config from `2AMLogic/sg13cmos5l-stdcells` at
`d4fe5b8f60238898c6cf8c7bc3c349a50c7a5f90`. The
[fixture](tests/fixtures/s5l_nand3b.json) preserves the catalog entry,
process values, layers and rules. The cell measures 6300 × 3360 nm at
420 nm pitch, with 350/330 nm diffusion margins and 440 nm rails.

At `daa03b8` the cell requested four tracks for `Y`, `n1`, `n2` and the
inverted input at settings 1 through 3. At settings 4 and 5 it stopped at
`channel too short for track 2 of net n1`. The fallback is now the
[single-stage three-input stack](#single-stage-three-input-stacks-on-the-sg13cmos5l-row-issue-384)
with its input inverter added at one end. The stack is a chain of three
NMOS devices of three 740 nm fingers over three single-finger PMOS devices
of 1120 nm. Its alternating contact rows strap `Y`, `n1` and `n2`, and one
`Y` bar crosses the channel in the stack's first column, so `Y` and both
junctions take no track. The single-finger inverter sits to the left of
the device it drives, whose gate is the output-side gate `A_N_b`. Its
drains face the 1260 nm diffusion break that both strips share. Poly
extended from the driven gate into that break carries the contact at
x = 1470 nm, midway across the gap. The inverter net takes the channel's
one track from its drains at x = 840 nm to that contact and stops 470 nm
short of the `Y` bar, above the 180 nm minimum. The external input pads
sit on the channel floor, at y = 1230–1390 nm.

| Cell | Track y (nm) | Inverter net x span (nm) | `Y` bar x span (nm) | DRC | LVS |
|---|---:|---|---:|---|---|
| `s5l_nand3b_1` | 1610–1770 | `A_N_b` 760–1550 | 2020–2180 | [0 violations](drc/folded-stack/s5l_nand3b_1.json) | [match](lvs/folded-stack/s5l_nand3b_1.json) |

LVS matched all eight devices and nine nets with verified bodies, zero
errors and zero mismatches. The six reference ports matched by name
(`A_N B C Y VDD VSS`). The two junctions paired structurally with `N1`
and `N2`. Extraction also reports one layout-only pin. It pairs `A_N_b`
with internal `A_N_B`: both inverter drains and one NMOS gate and one PMOS
gate of the stack. The reports give `Y` a separate net ID. The regression
independently checks that the two Metal1 components are distinct and that
the inverter net is the only conductor with a horizontal run between the
strips. Pin labels: `A_N` at (420, 1680), `B` at (3360, 1680), `C` at
(4620, 1680), `Y` at (2100, 1260), `VSS` at (420, 0) and `VDD` at
(420, 3360), all on the 420 nm routing grid.

Two independent one-track generations matched the committed GDS byte for
byte. Settings 2 through 5 gave the same bytes. The report replays matched
with klt `0.10.6.dev111+gad2893654833` (commit
`ad289365483358d708fc62ceec7120a4b337845d`), KLayout `0.30.14` and the
curated `sg13cmos5l` deck
`sha256:fabcfa5293acf50dcf62c6212dc74ad5af1a0830143e93a93615b0a19a63690d`.
DRC covers 21 rules per isolated cell. Contact, poly-to-active and implant
rules, abutment and router access are outside this check. As a
supplementary check, `klt drc <gds> --deck sg13g2` also found zero
violations across 30 rules, including contact and poly-to-active checks.
The committed report uses the `sg13cmos5l` deck.

The shape, not only the pinned cell: with the inverter driving the
rail-side gate of the NMOS stack, or either gate of a PMOS stack, the
generator places the cell the same way. So it does for ten other fold
pairs, the stack at 2 to 6 fingers over parallel devices at 1 to 3. The
regression checks those variants for Metal1 spacing, grid labels and
conductor count. Each of the three end variants and ten fold variants was
also run through `klt drc` on both decks with zero violations, and the
three end variants matched their generated reference netlists in `klt lvs`
(nine nets and eight devices each). None of that is committed evidence.

An inverter driving the stack's middle gate is not this shape: the
inverter has no gate to sit beside, and such a cell keeps its four-track
refusal.

To reproduce from the repository root, use separate scratch directories
because the generators prune their output directories. The fresh reports
also matched the committed files byte for byte.

```sh
set -e
probe=$(mktemp -d)
cell=s5l_nand3b_1
drc=layout/drc/folded-stack/$cell
lvs=layout/lvs/folded-stack/$cell
fixture=layout/tests/fixtures/s5l_nand3b.json
python3 design/gen_netlists.py --config "$fixture" --out "$probe/netlists"
cmp "$probe/netlists/$cell.spice" "$lvs.spice"
jq --arg cell "$cell" '.cells |= map(select(.name == $cell))' "$fixture" > "$probe/$cell.json"
for run in 1 2; do
  python3 layout/gen_layouts.py --config "$probe/$cell.json" --out "$probe/$cell-$run"
  cmp "$probe/$cell-$run/$cell.gds" "$drc.gds"
done
klt drc "$drc.gds" --deck sg13cmos5l --format json -o "$probe/$cell.drc.json"
klt lvs "$lvs.request.json" --format json -o "$probe/$cell.lvs.json"
cmp "$probe/$cell.drc.json" "$drc.json"
cmp "$probe/$cell.lvs.json" "$lvs.json"
klt drc --check "$drc.json" --rerun
klt lvs --check "$lvs.json" --rerun
python3 -m pytest layout/tests design/tests
```

For the catalog comparison, use the one-cell `jq` filter from the previous
section on the pinned `design/cells.json` and
`layout/sg13cmos5l-cells.config.json`. Run each entry with both the
`daa03b8` and current generators at the configured one track.

All 23 prior placements retained identical GDS bytes. The other 16 cells
retained exit 3 and the same diagnostics at settings 1 through 5: the
seven series-parallel cells, the four folded `nand2`/`nor2` cells and the
five mux and XOR family cells outside the original cohort. Seven of the
original 21 height-limited cells remain. The issue checklist tracks the
next steps.

- [x] Route and verify `s5l_nand3b_1`.
- [ ] Investigate the seven series-parallel cells (`s5l_a21o_1/2`,
  `s5l_a21oi_1/2`, `s5l_o21ai_1`, `s5l_a22oi_1`, `s5l_a221oi_1`).
- [ ] Track folded `s5l_nand2_1/2` and `s5l_nor2_1/2` under #348 and
  [spec 0004](../spec/0004-second-intra-cell-routing-layer.md).
- [ ] Re-run the downstream census and assess T1 item 2 against the 40-cell target.

#### Single-stage series-parallel networks on the SG13CMOS5L row (issue #384)

Appended 2026-12-18; the sections above are the earlier record and are not
rewritten. On `origin/main` at `20cf2f4` the one-track generator count rose
from **24 to 27 of 40** on the catalog and row config pinned at
`2AMLogic/sg13cmos5l-stdcells` `d4fe5b8f60238898c6cf8c7bc3c349a50c7a5f90`.
The [fixture](tests/fixtures/s5l_series_parallel.json) preserves the three
catalog entries, process values, layers and rules: 3360 nm row, 420 nm
pitch, 350/330 nm diffusion margins, 440 nm rails, `channel_tracks` 1.

The cells are the single-stage two-input networks with three inputs:
`s5l_a21oi_1` and `s5l_a21oi_2` (`Y = !((A1*A2)+B1)`) and `s5l_o21ai_1`
(`Y = !((A1+A2)*B1)`). Before this change each refused at every setting:
at 1 and 2 tracks, `nets ['Y', 'n1', 'n2'] need 3 channel tracks, config
allows N`; at 3 through 5, `channel too short for track 2 of net n1`.

**The shape.** One strip holds a two-device chain from the pin to its rail
(`A1`, `A2`) and a device between the same two nets (`B1`); the other holds
two devices in parallel from the pin to a junction and one from the junction
to its rail. Every device folds with one even finger count: 2, or 4 for
`s5l_a21oi_2`. The chain is the NMOS in the AOI cells and the PMOS in the
OAI cell. Three rules place it:

* An even fold ends on the net it started on, so the chain's devices part
  from each other and the third device parts from both. In the other strip
  the two parallel devices chain on the pin, and the last one parts from
  them at the break both strips share.
* Each strip straps the pin on its rail-facing contact row and its junction
  on the channel-facing one. The rail node in the middle of the junction's
  device keeps the rail-facing row and drops clear of the strap, so neither
  junction takes a track.
* The third device is the narrow one (370 nm fingers in the AOI cells' NMOS,
  560 nm in the OAI cell's PMOS). Its columns hold one contact row, which is
  not the strap's, so its pin nodes are islands: each rises to the pin's one
  channel run. The run takes the channel side facing the strip that holds
  the islands and the input pads take the other side. The run meets each
  strap through the first column.

The generator reaches this drawing only after every ordinary pairing and
the shared-track retry refuse, and only for the shape `_series_parallel`
accepts. A node of a strapped net whose column is too short for the
strap's row is an island of its net's run. Every cell that placed before
has all such nodes on one row, so none of their bytes changes.

| Cell | Width | Pin run (nm) | Input pad labels at y | DRC, curated `sg13cmos5l` deck | LVS against `design/gen_netlists.py` |
|---|---:|---|---:|---|---|
| `s5l_a21oi_1` | 5,880 nm (14 pitches) | `340..5540` at `1200..1360` | 1680 nm | [clean, 0 violations, 21 rules](drc/folded-stack/s5l_a21oi_1.json) | [match](lvs/folded-stack/s5l_a21oi_1.json), 8 nets, 6 devices, 6 pins by name |
| `s5l_a21oi_2` | 8,400 nm (20 pitches) | `340..8060` at `1200..1360` | 1680 nm | [clean, 0 violations, 21 rules](drc/folded-stack/s5l_a21oi_2.json) | [match](lvs/folded-stack/s5l_a21oi_2.json), same counts |
| `s5l_o21ai_1` | 5,880 nm (14 pitches) | `340..5540` at `1610..1770` | 1260 nm | [clean, 0 violations, 21 rules](drc/folded-stack/s5l_o21ai_1.json) | [match](lvs/folded-stack/s5l_o21ai_1.json), same counts |

Read from the drawn geometry of `s5l_a21oi_1`. NMOS: the `Y` strap spans
`340..1340 nm` at `470..630 nm` and the `n1` strap `760..3440 nm` at
`810..970 nm`, over the `VSS` drop at `2940 nm`. PMOS: the `Y` strap spans
`340..3440 nm` at `2730..2890 nm` and the `n2` strap `760..5540 nm` at
`2050..2210 nm`, under the `VDD` drop at `5040 nm`. The `B1` islands rise
from `455 nm` at `4540..4700` and `5380..5540 nm`. The run is the floor
track and the `A1`, `A2` and `B1` pads sit at pad height. `s5l_o21ai_1`
mirrors it: the run is at pad height, the NMOS `n1` strap spans
`760..5540 nm`, the `Y` straps `340..3440 nm` (NMOS) and `340..1340 nm`
(PMOS), the PMOS `n2` strap `760..3440 nm`, and the pads sit on the channel
floor. `s5l_a21oi_2` doubles every block: its `Y` strap spans `340..2180 nm`,
its `n1` strap `760..5120 nm`, and it has three islands. Pin labels:
`A1` at (840, 1680), `A2` at (2520, 1680), `B1` at (4620, 1680) and `Y` at
(420, 840) in `s5l_a21oi_1`; `s5l_o21ai_1` has the same x at y = 1260 nm;
`s5l_a21oi_2` moves `A2` to x = 3360 nm and `B1` to x = 6300 nm. `VSS` and
`VDD` sit at (420, 0) and (420, 3360). All are on the 420 nm routing grid.

**Measured on the pinned inputs.** Two independent generations per cell
gave the committed GDS byte for byte, and so did settings 1 through 5
(`sha256:5127f0d5...` for `s5l_a21oi_1`, `sha256:5778b047...` for
`s5l_a21oi_2`, `sha256:e574dc7b...` for `s5l_o21ai_1`). Tool: klt
`0.10.7.dev147+g8a1ee24b5fdf` (git `8a1ee24b5fdf22708cbf9d7b023400a63a01fc27`),
KLayout `0.30.14`, the build on the host that ran it. Deck `sg13cmos5l`,
content hash
`sha256:fabcfa5293acf50dcf62c6212dc74ad5af1a0830143e93a93615b0a19a63690d`,
the hash the committed `s5l_nand4_1.json` carries. Its 21 rules are the
twenty-one of the earlier sections: `activ`, `gatpoly`, `metal1` and
fifteen `nwell` rules; the deck models no `cont`, GatPoly-to-Activ or
implant rule. LVS matched all six devices and eight nets with verified
bodies, zero errors and zero mismatches. The six reference ports
(`A1 A2 B1 Y VDD VSS`) pair by name and the two junctions structurally
with `N1` and `N2`; no net is a layout-only pin. `klt drc --check --rerun`
and `klt lvs --check --rerun` answer `status: match` on all six reports,
and fresh reports are byte-identical to the committed files. As a
supplementary check that is not a record, `klt drc <gds> --deck sg13g2`
also found zero violations across that deck's 30 rules, which include the
contact and poly-to-active rules.

**Cohort re-measured on the pinned 40-cell catalog** at settings 1 through
5, against the generator at `20cf2f4`: 27 cells place where 24 did. All 24
earlier GDS are byte-identical at every setting. The 13 others refuse as
before, with unchanged diagnostics: `s5l_a21o_1` and `s5l_a21o_2` (the same
networks with an output inverter: 3 tracks requested at settings 1 and 2,
then `channel too short for track 2 of net n2`), `s5l_a22oi_1` (4 tracks
requested at settings 1 through 3), `s5l_a221oi_1` (5 tracks at settings 1
through 4), the four folded
`nand2`/`nor2` (issue #348's, under ratified spec 0004), and the five mux
and XOR family cells outside the original cohort. Four of the original 21
height-limited cells remain.

**Not established:** DRC or LVS of these cells abutted with a neighbour,
router pin access (each output label sits on the first-column riser at
`(420, 840) nm`, inside the cell), parasitics or timing, and the downstream
`sg13cmos5l-stdcells` census and its T1 item 2, which were not re-run in
that repository.

**Proposed follow-up work; none is drawn, placed or checked here.**
`s5l_a21o_1` and `s5l_a21o_2` are these networks with an output inverter,
a fourth device in each strip, which needs the two-input shape's output
join beside this construction's islands. `s5l_a22oi_1` carries two chains
and two parallel pairs, so each strip has two junctions and the pin;
`s5l_a221oi_1` adds a single-finger device to a 3-finger fold.

To reproduce from the repository root, use separate scratch directories
because the generators prune their output directories.

```sh
set -e
probe=$(mktemp -d)
fixture=layout/tests/fixtures/s5l_series_parallel.json
python3 design/gen_netlists.py --config "$fixture" --out "$probe/netlists"
for cell in s5l_a21oi_1 s5l_a21oi_2 s5l_o21ai_1; do
  drc=layout/drc/folded-stack/$cell
  lvs=layout/lvs/folded-stack/$cell
  cmp "$probe/netlists/$cell.spice" "$lvs.spice"
  jq --arg cell "$cell" '.cells |= map(select(.name == $cell))' "$fixture" > "$probe/$cell.json"
  for run in 1 2; do
    python3 layout/gen_layouts.py --config "$probe/$cell.json" --out "$probe/$cell-$run"
    cmp "$probe/$cell-$run/$cell.gds" "$drc.gds"
  done
  klt drc "$drc.gds" --deck sg13cmos5l --format json -o "$probe/$cell.drc.json"
  klt lvs "$lvs.request.json" --format json -o "$probe/$cell.lvs.json"
  cmp "$probe/$cell.drc.json" "$drc.json"
  cmp "$probe/$cell.lvs.json" "$lvs.json"
  klt drc --check "$drc.json" --rerun
  klt lvs --check "$lvs.json" --rerun
done
python3 -m pytest layout/tests design/tests
```

For the catalog comparison, use the one-cell `jq` filter from the earlier
sections on the pinned `design/cells.json` and
`layout/sg13cmos5l-cells.config.json`, with both generators at each
setting from 1 through 5. `./check-ci.sh tests` passed 580 tests.

- [x] Route and verify `s5l_a21oi_1`, `s5l_a21oi_2` and `s5l_o21ai_1`.
- [ ] `s5l_a21o_1` and `s5l_a21o_2`: the same networks with an output inverter.
- [ ] `s5l_a22oi_1` and `s5l_a221oi_1`.
- [ ] Track folded `s5l_nand2_1/2` and `s5l_nor2_1/2` under #348 and
  [spec 0004](../spec/0004-second-intra-cell-routing-layer.md).
- [ ] Re-run the downstream census and assess T1 item 2 against the 40-cell target.

#### Series-parallel network with an output inverter (issue #384)

Appended 2026-12-18; the sections above are the earlier record and are not
rewritten. On `origin/main` at `d3eda05` the one-track generator count rose
from **27 to 29 of 40** on the catalog and row config pinned at
`2AMLogic/sg13cmos5l-stdcells` `d4fe5b8f60238898c6cf8c7bc3c349a50c7a5f90`.
The [fixture](tests/fixtures/s5l_a21o.json) preserves the two catalog
entries, process values, layers and rules: 3360 nm row, 420 nm pitch,
350/330 nm diffusion margins, 440 nm rails, `channel_tracks` 1.

The cells are the network of the section above with the output taken
un-inverted: `s5l_a21o_1` and `s5l_a21o_2` (`X = ((A1*A2)+B1)`). Under the
sizing rule the drive-2 cell keeps the drive-1 network and doubles only the
inverter. Before this change each refused at every setting: at 1 and 2
tracks, `nets ['n1', 'n2', 'X_i'] need 3 channel tracks, config allows N`;
at 3 through 5, `channel too short for track 2 of net n2`.

**The shape.** The same network in the same straps, with the inverter first
and a diffusion break parting it from the network: an inverter of any fold
ends on its rail or back on its own output, never on the network's output,
so the two cannot share a node. Three rules place it:

* The network straps exactly as the single-stage shape does: `X_i` on the
  rail-facing row of each strip, each junction on the channel-facing one,
  and the narrow `B1` device's two `X_i` nodes as islands. `X_i` is the
  inverter's gate now, so its one run ends at that gate's pad instead of a
  pin bar. The run keeps the floor track, the channel side facing the
  islands, and the input pads take the pad height above it.
* The inverter's gate pad clears the pin's bar. A single-finger inverter
  takes the right side of its only gate column, its contact 200 nm from the
  bar; a folded one takes its second finger. The pad's riser drops to the
  run; beside it the inverter's source keeps the rail-facing row and drops
  to its rail.
* The cell pin `X` is the inverter's drain, one node per strip joined by a
  full-height bar in the first node column, issue #256's direct join. A
  folded inverter alternates its drain with its rail, so its two islands per
  strap take the channel-facing row under one strap and the bar spans the two
  straps; between the islands the rail node keeps the rail-facing row and
  drops exactly `m1_space` (180 nm) under the strap, the tight clearance of
  the construction, as in the two-input cells with a folded inverter.

`X` and `X_i` are separate conductors, at least a `m1_space` apart
everywhere.

| Cell | Width | Pin bar (nm) | Gate contact of the inverter (nm) | Pin run (nm) | Input pad labels at y | DRC, curated `sg13cmos5l` deck | LVS against `design/gen_netlists.py` |
|---|---:|---|---|---|---:|---|---|
| `s5l_a21o_1` | 7,560 nm (18 pitches) | `340..500` at `470..2890` | `700..860` at `1610` | `700..7220` at `1200..1360` | 1680 nm | [clean, 0 violations, 21 rules](drc/folded-stack/s5l_a21o_1.json) | [match](lvs/folded-stack/s5l_a21o_1.json), 9 nets, 8 devices, 7 pins matched: 6 by name plus `X_i` (layout-only) |
| `s5l_a21o_2` | 7,980 nm (19 pitches) | `340..500` at `810..2210` over two straps `340..1340` | `970..1130` at `1610` | `970..7640` at `1200..1360` | 1680 nm | [clean, 0 violations, 21 rules](drc/folded-stack/s5l_a21o_2.json) | [match](lvs/folded-stack/s5l_a21o_2.json), same counts |

Read from the drawn geometry of `s5l_a21o_1`. NMOS: the `X` bar spans
`340..500 nm` at `470..2890 nm`; the `X_i` strap `2020..3020 nm` at
`470..630 nm`, rail-facing, over the chain's first device; the `n1` strap
`2440..5120 nm` at `810..970 nm`. PMOS: the `X_i` strap `2020..5120 nm` at
`2730..2890 nm`, over the two parallel devices; the `n2` strap
`2440..7220 nm` at `2050..2210 nm`. The network's first node column
(`x = 2100 nm`) carries both risers, `2020..2180 nm` from `470 nm` up to the
run and from the run up to `2890 nm`. The `X_i` islands rise from `455 nm`
at `6220..6380` and `7060..7220 nm`. The inverter's gate contact is
`700..860 nm` at `1610 nm` and its riser `700..860 nm` at `1200..1770 nm`;
its source drops at `760..920 nm` from the rail to `630 nm`. Pin labels:
`A1` at (2520, 1680), `A2` at (4200, 1680), `B1` at (6300, 1680) and `X` at
(420, 840).

`s5l_a21o_2` is that drawing with a two-finger inverter. The `X` islands
strap `340..1340 nm` at `810..970 nm` in the NMOS strip and at `2050..2210 nm`
in the PMOS strip, and the bar spans `810..2210 nm`. The inverter's source
drops at `760..920 nm` from the rail to `630 nm`, exactly 180 nm under the
strap. The `X_i` pad sits on the inverter's second finger, contact
`970..1130 nm` at `1610 nm`; its run spans `970..7640 nm`; the `X_i` straps
run `2440..3440 nm` (NMOS) and `2440..5540 nm` (PMOS), the risers are at
`2440..2600 nm`, and the islands at `6640..6800` and `7480..7640 nm`. `A1`
sits at (2940, 1680), `A2` at (4620, 1680), `B1` at (6720, 1680) and `X` at
(420, 1260). `VSS` and `VDD` sit at (420, 0) and (420, 3360) in both. Every
external label is on the 420 nm routing grid; the internal `X_i` label sits
on its gate pad at (780, 1690) and (1050, 1690), off the grid, as the AND/OR
cells' does.

**Measured on the pinned inputs.** Two independent generations per cell
gave the committed GDS byte for byte, and so did settings 1 through 5
(`sha256:47873899...` for `s5l_a21o_1`, `sha256:55306454...` for
`s5l_a21o_2`). Tool: klt `0.10.7.dev147+g8a1ee24b5fdf` (git
`8a1ee24b5fdf22708cbf9d7b023400a63a01fc27`), KLayout `0.30.14`, the build
on the host that ran it. Deck `sg13cmos5l`, content hash
`sha256:fabcfa5293acf50dcf62c6212dc74ad5af1a0830143e93a93615b0a19a63690d`,
the hash the committed `s5l_nand4_1.json` carries, and the same 21 rules as
the section above: the deck models no `cont`, GatPoly-to-Activ or implant
rule. LVS matched all eight devices and nine nets with verified bodies, zero
errors and zero mismatches. The six reference ports (`A1 A2 B1 X VDD VSS`)
pair by name; the extractor reports the inverter's gate pad as a seventh,
layout-only pin, `X_i`, which pairs with the reference's internal `X_I`, the
same accounting as the AND/OR cells with an output inverter; the two
junctions pair structurally with `N1` and `N2`. `X` and `X_i` are separate
rows of the correspondence and separate conductors in the drawing.
`klt drc --check --rerun` and `klt lvs --check --rerun` answer `status:
match` on all four reports, and fresh reports are byte-identical to the
committed files. Supplementary, not a record: both GDS are also `clean` with
0 violations on the `sg13g2` deck's 30 rules, which include the contact,
GatPoly-to-Activ and `psd` rules.

**Cohort re-measured on the pinned 40-cell catalog** at settings 1 through
5, against the generator at `d3eda05`: 29 cells place where 27 did. All 27
earlier GDS are byte-identical at every setting (135 runs). The 11 others
refuse as before, with unchanged diagnostics (55 runs): `s5l_a22oi_1` (4
tracks requested at settings 1 through 3, then `channel too short for track
2 of net n1`), `s5l_a221oi_1` (5 tracks at settings 1 through 4, then the
same message), the four folded `nand2`/`nor2` (issue #348's, under ratified
spec 0004), and the five mux and XOR family cells outside the original
cohort. Two of the original 21 height-limited cells remain.

**Not established:** DRC or LVS of these cells abutted with a neighbour,
router pin access (the `X` label sits on the first-column bar at `(420, 840)`
and `(420, 1260)`, inside the cell), parasitics or timing, and the
downstream `sg13cmos5l-stdcells` census and its T1 item 2, which were not
re-run in that repository.

**The construction, not the pinned fold.** An output inverter of 3 or 4
fingers on both strips, each finger keeping its width, places too (20 and 21
pitches), and so does the same network with its chain in the PMOS strip (an
OAI21 whose pin is taken un-inverted; no catalog cell), where the run takes
the pad height and the input pads the channel floor
(`test_other_folds_of_the_output_inverter_place` and
`test_the_mirrored_network_takes_the_other_channel_side`). An inverter
whose two strips fold differently is not the shape: the cell refuses on its
track count.

**Proposed follow-up work; none is drawn, placed or checked here.**
`s5l_a22oi_1` carries two chains in one strip and two parallel pairs in the
other: two junctions on the chain strip and one on the other.
`s5l_a221oi_1` has five devices per strip with an odd PMOS fold (three
fingers) and a mixed NMOS fold (two and one), which the single-stage shape
does not accept.

To reproduce from the repository root, use separate scratch directories
because the generators prune their output directories.

```sh
set -e
probe=$(mktemp -d)
fixture=layout/tests/fixtures/s5l_a21o.json
python3 design/gen_netlists.py --config "$fixture" --out "$probe/netlists"
for cell in s5l_a21o_1 s5l_a21o_2; do
  drc=layout/drc/folded-stack/$cell
  lvs=layout/lvs/folded-stack/$cell
  cmp "$probe/netlists/$cell.spice" "$lvs.spice"
  jq --arg cell "$cell" '.cells |= map(select(.name == $cell))' "$fixture" > "$probe/$cell.json"
  for run in 1 2; do
    python3 layout/gen_layouts.py --config "$probe/$cell.json" --out "$probe/$cell-$run"
    cmp "$probe/$cell-$run/$cell.gds" "$drc.gds"
  done
  klt drc "$drc.gds" --deck sg13cmos5l --format json -o "$probe/$cell.drc.json"
  klt lvs "$lvs.request.json" --format json -o "$probe/$cell.lvs.json"
  cmp "$probe/$cell.drc.json" "$drc.json"
  cmp "$probe/$cell.lvs.json" "$lvs.json"
  klt drc --check "$drc.json" --rerun
  klt lvs --check "$lvs.json" --rerun
done
python3 -m pytest layout/tests design/tests
```

For the catalog comparison, use the one-cell `jq` filter from the earlier
sections on the pinned `design/cells.json` and
`layout/sg13cmos5l-cells.config.json`, with both generators at each setting
from 1 through 5. `python3 -m pytest layout/tests design/tests` passed 335
tests and 280 subtests (326 and 238 before); `./check-ci.sh tests` passed
589 tests.

- [x] Route and verify `s5l_a21o_1` and `s5l_a21o_2`.
- [ ] `s5l_a22oi_1` and `s5l_a221oi_1`.
- [ ] Track folded `s5l_nand2_1/2` and `s5l_nor2_1/2` under #348 and
  [spec 0004](../spec/0004-second-intra-cell-routing-layer.md).
- [ ] Re-run the downstream census and assess T1 item 2 against the 40-cell target.

#### Two series chains on the SG13CMOS5L row (issue #384)

Appended 2026-12-18; the sections above are the earlier record and are not
rewritten. On `origin/main` at `464a8d5` the one-track generator count rose
from **29 to 31 of 40** on the catalog and row config pinned at
`2AMLogic/sg13cmos5l-stdcells` `d4fe5b8f60238898c6cf8c7bc3c349a50c7a5f90`.
The [fixture](tests/fixtures/s5l_a22oi.json) preserves the two catalog
entries, process values, layers and rules: 3360 nm row, 420 nm pitch,
350/330 nm diffusion margins, 440 nm rails, `channel_tracks` 1.

The cells are the two networks with two series chains in the NMOS strip:
`s5l_a22oi_1` (`Y = !((A1*A2)+(B1*B2))`) and `s5l_a221oi_1`
(`Y = !((A1*A2)+(B1*B2)+C1)`). Before this change each refused at every
setting: `s5l_a22oi_1` asked 4 channel tracks at settings 1 through 3 and
`s5l_a221oi_1` 5 at settings 1 through 4 (`nets [...] need N channel tracks,
config allows K`); beyond that, `channel too short for track 2 of net n1`.

**The AOI22 shape.** One strip holds two chains of two folded devices, each
from the pin to its rail (`A1`–`A2` over `n1`, `B1`–`B2` over `n2`); the
other holds the two devices of each chain's pin-side gate in parallel from
the pin to a junction and those of its rail-side gate from the junction to
the other rail. Every device folds with one even count. Four rules place it:

* An even fold ends on the net it started on, so every chain device parts
  from its neighbours and the two parallel pairs part from each other.
* Both strips strap as the single-stage series-parallel network does: the
  pin on the rail-facing contact row of each strip, each junction on the
  channel-facing one, over the rail drop in the middle of the chain's
  rail-side device.
* In the chain strip the pin has one strap per chain, parted by the rail
  drop of the next chain's rail-side device. Each strap is a terminal of
  the pin's one channel run.
* A strap parts only where, across a diffusion break of its own strip,
  another net's node takes its row between two of its nodes. A junction
  whose strap would part is a named failure: only the pin's parts join, on
  its run. The run takes the channel side facing the strip that holds more
  of the pin's straps and the input pads take the other side.

**The AOI221 shape.** The same two chains beside a direct device of one
finger from the pin to the rail, over a complement of one odd fold whose
three stages are the pin-side pair, the rail-side pair and the direct
device's device. Each strip is three chains, the direct device with the
second chain's pin-side device, that chain's rail-side device with the
first chain's, then the first chain's pin-side device: from the left the
gates are `C1`, `B1`, `B2`, `A2`, `A1`. An odd fold ends on the net it did
not start on, so the complement chains where the stack parts. The stack's
rail-side devices turn their rail outward, so the rail drops and the pin's
straps alternate on the rail-facing row. In the complement the rail and the
pin's junction take the rail-facing row, the pin and the junction next to
the rail the channel-facing one. The stack's NMOS devices leave tail
columns under the complement's third finger: their poly stripes stop clear
of the NMOS diffusion and each complement device has a bridge above the
PMOS strip.

The generator reaches these drawings only after every ordinary pairing and
the shared-track retry refuse, and only for the shapes `_two_series_chains`
and `_two_series_chains_direct` accept. A riser leaves a pin strap at its
first end that no junction's strap of the same strip crosses. Every cell
that placed before has no net whose strap parts, so none of their bytes
changes.

| Cell | Width | Pin straps on the chain strip (nm) | Pin strap on the other strip (nm) | Pin run (nm) | Input pad labels at y | DRC, curated `sg13cmos5l` deck | LVS against `design/gen_netlists.py` |
|---|---:|---|---|---|---:|---|---|
| `s5l_a22oi_1` | 7,980 nm (19 pitches) | `340..1340` and `4540..5540` at `470..630` | `340..3440` at `2730..2890` | `340..4700` at `1200..1360` | 1680 nm | [clean, 0 violations, 21 rules](drc/folded-stack/s5l_a22oi_1.json) | [match](lvs/folded-stack/s5l_a22oi_1.json), 10 nets, 8 devices, 7 pins by name |
| `s5l_a221oi_1` | 9,660 nm (23 pitches) | `1600..3020` and `7900..9320` at `470..630` | `5800..8900` at `2050..2210` | `1600..9320` at `1200..1360` | 1680 nm | [clean, 0 violations, 21 rules](drc/folded-stack/s5l_a221oi_1.json) | [match](lvs/folded-stack/s5l_a221oi_1.json), 12 nets, 10 devices, 8 pins by name |

Read from the drawn geometry of `s5l_a22oi_1`. NMOS: the `Y` strap spans
`340..1340 nm` at `470..630 nm` over `A1`, and `4540..5540 nm` over `B1`;
the `n1` strap `760..3440 nm` at `810..970 nm` runs over the `VSS` drop at
`2940 nm`, the `n2` strap `4960..7640 nm` over the `VSS` drop at `7140 nm`.
PMOS: the `Y` strap `340..3440 nm` at `2730..2890 nm`, the `n3` strap
`760..7640 nm` at `2050..2210 nm`, under the `VDD` drops at `5040 nm` and
`7140 nm`. The run is the floor track. One riser climbs the first column,
`340..500 nm` from `470 nm` to the run and from the run to `2890 nm`; the
second leaves `B1`'s first node, `4540..4700 nm` from `470 nm` to the run,
clear of the `n2` strap, which starts one node column to its right. Pin
labels: `A1` at (840, 1680), `A2` at (2520, 1680), `B1` at (4620, 1680),
`B2` at (6720, 1680) and `Y` at (420, 840).

Read from the drawn geometry of `s5l_a221oi_1`. NMOS: `C1`'s rail node drops
in the first column; the `Y` strap `1600..3020 nm` at `470..630 nm` covers
`C1`'s pin node and `B1`; the `B2`–`A2` chain runs `VSS`, `n2`, `VSS`, `n1`,
`VSS` with its three rail nodes dropping on the same row; the `A1` strap
`7900..9320 nm`. The `n2` strap `2020..4700 nm` at `810..970 nm` runs over
the `VSS` drop at `4200 nm`, the `n1` strap `5800..8480 nm` over the `VSS`
drop at `6720 nm`. PMOS: the `n4` strap `760..5120 nm` at `2050..2210 nm`,
the `Y` strap `5800..8900 nm` on the same row, the `n3` strap
`2020..9320 nm` at `2730..2890 nm`, and the `VDD` drops at `420 nm` and
`1260 nm` before it. The run is the floor track. Its risers are
`1600..1760 nm` from `470 nm`, `9160..9320 nm` from `470 nm` -- the right
end of the `A1` strap, because the `n1` strap covers its left -- and
`5800..5960 nm` from the run up to `2210 nm`. Six poly stripes stop at
`1160 nm` over the NMOS tail columns, five bridges join the complement's
fingers at `3100..3230 nm`, and the n-well reaches `3840 nm` around the well
tie above them. Pin labels: `C1` at (420, 1680), `B1` at (1680, 1680),
`B2` at (4200, 1680), `A2` at (6300, 1680), `A1` at (7980, 1680) and `Y` at
(1680, 840). `VSS` and `VDD` sit at (420, 0) and (420, 3360) in both. All
are on the 420 nm routing grid.

**Measured on the pinned inputs.** Three independent generations per cell
gave the committed GDS byte for byte, and so did settings 1 through 5
(`sha256:c6e9c173...` for `s5l_a22oi_1`, `sha256:e9fa6a32...` for
`s5l_a221oi_1`). Tool: klt `0.10.7.dev147+g8a1ee24b5fdf` (git
`8a1ee24b5fdf22708cbf9d7b023400a63a01fc27`), KLayout `0.30.14`, the build
on the host that ran it. Deck `sg13cmos5l`, content hash
`sha256:fabcfa5293acf50dcf62c6212dc74ad5af1a0830143e93a93615b0a19a63690d`,
the hash the committed `s5l_nand4_1.json` carries, and its 21 rules: the
deck models no `cont`, GatPoly-to-Activ or implant rule. LVS matched every
device and net with verified bodies, zero errors and zero mismatches; every
port pairs by name and each unlabelled junction structurally with its
reference net; no net is a layout-only pin. `klt drc --check --rerun` and
`klt lvs --check --rerun` answer `status: match` on all four reports.
Supplementary, not a record: both GDS are also `clean` with 0 violations on
the `sg13g2` deck's 30 rules, which include the contact, GatPoly-to-Activ
and `psd` rules.

**Cohort re-measured on the pinned 40-cell catalog** at settings 1 through
5, against the generator at `464a8d5`: 31 cells place where 29 did. All 29
earlier GDS are byte-identical at every setting (145 runs). The 9 others
refuse as before, with unchanged diagnostics (45 runs): the four folded
`nand2`/`nor2` (issue #348's, under ratified spec 0004), and the five mux
and XOR family cells outside the original cohort. No cell of the original
21-cell Metal1 cohort remains.

**Not established:** DRC or LVS of these cells abutted with a neighbour,
router pin access (the `Y` label sits on the first riser at `(420, 840)` and
`(1680, 840)`, inside the cell), parasitics or timing, and the downstream
`sg13cmos5l-stdcells` census and its T1 item 2, which were not re-run in
that repository.

**The construction, not the pinned folds.** With every finger keeping its
drawn width, AOI22 places at one even fold of 4 or 6 fingers on both strips
(27 and 35 pitches), and AOI221 beside a complement of 1, 5 or 7 odd
fingers or chain devices of 4 or 6 (17 to 43 pitches). Each of those
variants, and both networks with their chains in the PMOS strip (OAI22 and
OAI221, no catalog cells), also measured `clean` on the curated deck and
`match` in LVS in the session that drew them; the tests
(`test_other_folds_of_the_shapes_place`,
`test_the_chains_in_the_pmos_strip_take_the_other_channel_side`) pin
placement, spacing, conductor count and the run's side, not those reports.
A direct device of three fingers and a mixed fold are not the shape: the
cell keeps its track refusal.

**The same rule on the SG13G2 example config.** Under the blocks of
`layout/example_config.json` the parting lets `nor4_1` place where it
stopped at 4 channel tracks: its NMOS strip has one contact row, so the
rail drop of every parallel device parts the pin's strap and each of the
pin's four nodes rises to the one run. That drawing measured `clean` on the
`sg13g2` deck's 30 rules and `match` in LVS with verified bodies in the
same session; no report is committed for it, and `RoadmapPlacementCensus`
and ROADMAP's table record the move. `a22oi_1` keeps its 4-track refusal
there: its NMOS fingers are 500 nm wide, one contact row, so the `n1`
junction's nodes fall on the pin's row and the drawing refuses by name.

To reproduce from the repository root, use separate scratch directories
because the generators prune their output directories.

```sh
set -e
probe=$(mktemp -d)
fixture=layout/tests/fixtures/s5l_a22oi.json
python3 design/gen_netlists.py --config "$fixture" --out "$probe/netlists"
for cell in s5l_a22oi_1 s5l_a221oi_1; do
  drc=layout/drc/folded-stack/$cell
  lvs=layout/lvs/folded-stack/$cell
  cmp "$probe/netlists/$cell.spice" "$lvs.spice"
  jq --arg cell "$cell" '.cells |= map(select(.name == $cell))' "$fixture" > "$probe/$cell.json"
  for run in 1 2; do
    python3 layout/gen_layouts.py --config "$probe/$cell.json" --out "$probe/$cell-$run"
    cmp "$probe/$cell-$run/$cell.gds" "$drc.gds"
  done
  klt drc "$drc.gds" --deck sg13cmos5l --format json -o "$probe/$cell.drc.json"
  klt lvs "$lvs.request.json" --format json -o "$probe/$cell.lvs.json"
  cmp "$probe/$cell.drc.json" "$drc.json"
  cmp "$probe/$cell.lvs.json" "$lvs.json"
  klt drc --check "$drc.json" --rerun
  klt lvs --check "$lvs.json" --rerun
done
python3 -m pytest layout/tests design/tests
```

For the catalog comparison, use the one-cell `jq` filter from the earlier
sections on the pinned `design/cells.json` and
`layout/sg13cmos5l-cells.config.json`, with both generators at each setting
from 1 through 5. On the head synced with `6b47e36` (#457 merged),
`python3 -m pytest layout/tests design/tests` passed 346 tests and 306
subtests and `./check-ci.sh tests` 600 tests; this change alone at
`464a8d5` gave 345 and 302, against 335 and 280 without it.

- [x] Route and verify `s5l_a22oi_1` and `s5l_a221oi_1`.
- [ ] Track folded `s5l_nand2_1/2` and `s5l_nor2_1/2` under #348 and
  [spec 0004](../spec/0004-second-intra-cell-routing-layer.md).
- [ ] Re-run the downstream census and assess T1 item 2 against the 40-cell target.

#### Single-stage two-input stacks on the SG13CMOS5L row (issue #384)

Appended 2026-12-19; the sections above are the earlier record and are not
rewritten. On `origin/main` at `186e8c0` the one-track generator count rose
from **31 to 35 of 40** on the catalog and row config pinned at
`2AMLogic/sg13cmos5l-stdcells` `d4fe5b8f60238898c6cf8c7bc3c349a50c7a5f90`.
The [fixture](tests/fixtures/s5l_nand2_nor2.json) preserves the four folded
two-input catalog entries, process values, layers and rules: 3360 nm row,
420 nm pitch, 350/330 nm diffusion margins, 440 nm rails, `channel_tracks` 1.

**Row 0004-R1 of [`spec/0004`](../spec/0004-second-intra-cell-routing-layer.md), measured.**
The four cells are the shapes that row names, and it permits Metal2 over
Via1 inside them only where Metal1 alone does not place them. The record
lists one Metal1 construction as not measured for them: the alternating-edge
straps of the four-input path on "a two-device chain with folded parallel
devices". This section is that measurement. All four place on Metal1 alone,
so by the row's own definition ("a cell that places on Metal1 alone is never
drawn with a second layer, whatever its name") no cell is drawn on a second
layer, and the row's second-layer requirements (its 2, 3, 5 and 6) are not
exercised. The Metal2 trial stays what the record calls it: a permission,
not a result.

The cells are the single-stage two-input gates whose series devices fold:
`s5l_nand2_1` and `s5l_nand2_2` draw NMOS `A`, `B` in series as 2 and 4
fingers of 740 nm over PMOS `A`, `B` in parallel as 2 and 4 fingers of
560 nm; `s5l_nor2_1` and `s5l_nor2_2` are the mirror (PMOS in series as 2
and 4 fingers of 1120 nm, NMOS in parallel as 2 and 4 fingers of 370 nm).
Before this change each refused at every setting: at one track
`nets ['Y', 'n1'] need 2 channel tracks, config allows 1`; from two tracks
on `Metal1 of Y overlaps n1` for the NAND cells and `no Metal1-clean spot
for the gate contact of A on a grid point` for the NOR cells.

**The shape.** It is the two-input AND/OR construction without the inverter,
so the stage output is the cell pin `Y`. Four rules place it:

* An even fold ends on the net it started on, so the stack parts between its
  two devices at one break, while the parallel devices, which end on the
  pin, carry on.
* The stack straps in the two-input stack's phase: the pin's series nodes on
  the rail-facing contact row of the stack strip, the junction on its
  channel-facing one, the rail's nodes on the rail-facing one. The
  junction's strap runs across the break.
* The folded parallel devices alternate the pin with the rail in one contact
  row, so no strap passes there: every pin node of that strip is a terminal
  of the pin's one channel run. The pin drives no gate, so the run takes the
  channel side holding the most of them and the input pads take the other
  side: pad height for the NAND cells, whose parallel strip is the PMOS, the
  floor track for the NOR cells, whose parallel strip is the NMOS.
* A strap on the parallel strip is refused by the drawing. Tried in the
  session with the three-input stack's edge map there: the rail nodes'
  risers cross the strap in that strip's single contact row, and the gate
  of `A` finds no Metal1-clean spot. That is why the two-input AND/OR shape
  leaves that strip without one.

The generator reaches this drawing by the same route as the other folded
stacks -- after every ordinary pairing and the shared-track retry refuse --
and only for the shape `_single_stage_two_input` accepts: two series devices
from the pin to the rail and two parallel devices from the pin to the other
rail, all with one even fold. An odd or a mixed fold is not the shape: the
cell keeps its track refusal. No cell that placed before this change is the
shape -- a buffer's two stages do not run from a signal to the rail, and the
example config's `nand2_1` has single-finger series devices -- so none of
their bytes changes.

| Cell | Width | Stack strip | Pin strap (nm) | Junction strap (nm) | Pin run (nm) | Input pad labels at y | DRC, curated `sg13cmos5l` deck | LVS against `design/gen_netlists.py` |
|---|---:|---|---|---|---|---:|---|---|
| `s5l_nand2_1` | 3,780 nm (9 pitches) | NMOS | `340..1340` at `470..630` | `760..3440` at `810..970` | `340..3440` at `2170..2330` | 1680 nm | [clean, 0 violations, 21 rules](drc/folded-stack/s5l_nand2_1.json) | [match](lvs/folded-stack/s5l_nand2_1.json), 6 nets, 4 devices, 5 pins by name |
| `s5l_nand2_2` | 5,460 nm (13 pitches) | NMOS | `340..2180` at `470..630` | `760..5120` at `810..970` | `340..5120` at `2170..2330` | 1680 nm | [clean, 0 violations, 21 rules](drc/folded-stack/s5l_nand2_2.json) | [match](lvs/folded-stack/s5l_nand2_2.json), 6 nets, 4 devices, 5 pins by name |
| `s5l_nor2_1` | 3,780 nm (9 pitches) | PMOS | `340..1340` at `2730..2890` | `760..3440` at `2050..2210` | `340..3440` at `830..990` | 1680 nm | [clean, 0 violations, 21 rules](drc/folded-stack/s5l_nor2_1.json) | [match](lvs/folded-stack/s5l_nor2_1.json), 6 nets, 4 devices, 5 pins by name |
| `s5l_nor2_2` | 5,460 nm (13 pitches) | PMOS | `340..2180` at `2730..2890` | `760..5120` at `2050..2210` | `340..5120` at `830..990` | 1680 nm | [clean, 0 violations, 21 rules](drc/folded-stack/s5l_nor2_2.json) | [match](lvs/folded-stack/s5l_nor2_2.json), 6 nets, 4 devices, 5 pins by name |

Read from the drawn geometry of `s5l_nand2_1`. NMOS: the `Y` strap spans
`340..1340 nm` at `470..630 nm` over its two series nodes; the `n1` strap
`760..3440 nm` at `810..970 nm` joins its three nodes across the break and
runs over the `VSS` drop at `2940 nm`, whose top at `630 nm` is exactly
`m1_space` under it -- the tightest clearance of this construction. One
riser climbs the first column, `340..500 nm`, from the strap up to the run.
PMOS: the strip's fingers are 560 nm and hold one contact row,
`2670..2830 nm`; the `Y` nodes at `420`, `1260` and `3360 nm` rise from it to
the run at pad height, `2170..2330 nm`, and the `VDD` nodes at `840` and
`2940 nm` rise to the rail. The input pads sit on the channel floor, their
contacts at `1230 nm`, each with a bar to the grid: `A` at (840, 1680), `B`
at (2520, 1680). `Y` is labelled at (420, 840).

Read from the drawn geometry of `s5l_nor2_1`. The mirror, about the
channel's middle. PMOS: the `Y` strap `340..1340 nm` at `2730..2890 nm`,
the `n1` strap `760..3440 nm` at `2050..2210 nm`, and the `VDD` node at
`2940 nm` dropping from `2730 nm` to the rail, `520 nm` above the strap.
NMOS: 370 nm fingers, one contact row `455..615 nm`; the `Y` nodes rise to
the run on the floor track, `830..990 nm`, the `VSS` nodes at `840` and
`2940 nm` drop to the rail. The riser `340..500 nm` joins the run up to the
`Y` strap. The input pads sit at pad height, their contacts at `1610 nm`:
`A` at (840, 1680), `B` at (2520, 1680). `Y` is labelled at (420, 840).

The drive-2 cells repeat each drawing at four fingers. The pin strap reaches
`2180 nm`, the junction strap `5120 nm`, the stack strip drops two rail
nodes (at `3780` and `4620 nm`), five pin nodes of the parallel strip rise
to the run (`420`, `1260`, `2100`, `4200` and `5040 nm`), and the labels are
`A` at (840, 1680), `B` at (3360, 1680) and `Y` at (420, 840). `VSS` and
`VDD` sit at (420, 0) and (420, 3360) in all four. All are on the 420 nm
routing grid.

**Measured on the pinned inputs.** Three independent generations per cell
gave the committed GDS byte for byte, and so did settings 1 through 5
(`sha256:a456ad94...` for `s5l_nand2_1`, `sha256:1b830b98...` for
`s5l_nand2_2`, `sha256:a56d9b63...` for `s5l_nor2_1`, `sha256:d7d02d57...`
for `s5l_nor2_2`). Tool: klt `0.10.7.dev147+g8a1ee24b5fdf` (git
`8a1ee24b5fdf22708cbf9d7b023400a63a01fc27`), KLayout `0.30.14`, the build
on the host that ran it. Deck `sg13cmos5l`, content hash
`sha256:fabcfa5293acf50dcf62c6212dc74ad5af1a0830143e93a93615b0a19a63690d`,
the hash the committed `s5l_nand4_1.json` carries, and its 21 rules: the
deck models no `cont`, GatPoly-to-Activ or implant rule, so `clean` is a
result against those 21, not a sign-off. LVS matched every device and net
with verified bodies, zero errors and zero mismatches. Each of the five
ports (`A`, `B`, `Y`, `VDD`, `VSS`) pairs by name, and the unlabelled
junction, which carries no label in the layout, pairs structurally with the
reference's `N1`: `Y` and the junction are separate conductors in the
drawing and separate nets in the correspondence. No net is a layout-only
pin. `klt drc --check --rerun` and `klt lvs --check --rerun` answer
`status: match` on all eight reports, and fresh reports are byte-identical
to the committed ones. Supplementary, not a record: all four GDS are also
`clean` with 0 violations on the `sg13g2` deck's 30 rules, which include
the contact, GatPoly-to-Activ and `psd` rules.

The four shapes of `t1_row3360.json` -- `fx_nand2_1`, `fx_nand2_2`,
`fx_nor2_1`, `fx_nor2_2` -- are these cells under their fixture names and
place with the same drawings at every setting. All seven shapes of that
fixture now place, and `T1Fixture` pins the placements.

**The interleave measurements, re-measured in the same change** (the
record's requirement 1). With the strap constructions switched off, the
channel-track router's counts over its whole pairing space are unchanged,
and they remain the record's evidence for the crossing: per track order each
nand2 still loses 8 candidates on `Metal1 of Y overlaps n1` and 24 at the
gate contact, each nor2 all 32 at the gate contact; at the 1260 nm pitch all
32 per order reach the crossing; taller rows (4200 and 4620 nm) place
nothing. With the strap constructions on, all 32 pairings of each cell
place at the fixture geometry, and the first pairing also places at three
tracks, on both taller rows, at the 1260 nm pitch and under either spelling
of the internal net: the drawing does not depend on the pairing the search
offers. `FoldedSeriesFingerInterleave` needed no change: its split fingers
are single-finger devices, which are not this shape.

**Cohort re-measured on the pinned 40-cell catalog** at settings 1 through
5, against the generator at `186e8c0` and again at `1f50893` (#460 merged,
which changes no GDS): 35 cells place where 31 did. All 31
earlier GDS are byte-identical at every setting (155 runs). The 5 others
refuse as before, with unchanged diagnostics (25 runs): `s5l_mux2_1`,
`s5l_mux2_2`, `s5l_mux4_1`, `s5l_xor2_1` and `s5l_xnor2_1`, the mux and XOR
family cells outside the original cohort. Every cell of the census's 25 now
places, the 21-cell Metal1 cohort and these four.

**Not established:** DRC or LVS of these cells abutted with a neighbour,
router pin access (the `Y` label sits on the first riser at `(420, 840)`,
inside the cell), parasitics or timing, and the downstream
`sg13cmos5l-stdcells` census and its T1 item 2, which were not re-run in
that repository.

**The construction, not the pinned folds.** With every finger keeping its
drawn width, each cell places at one even fold of 2, 4 or 6 fingers on both
strips (9, 13 and 17 pitches); the four-finger drawing of a drive-1 cell is
its drive-2 counterpart's. The six-finger NAND2 and NOR2 also measured
`clean` on the curated deck's 21 rules and on the `sg13g2` deck's 30, and
`match` in LVS with verified bodies, in the session that drew them; no
report is committed for them. The factor order does not matter
(`!(B*A)` places like `!(A*B)`, the output-side device's gate second), nor
an input's name.

**The same rule on the SG13G2 example config.** Under the blocks of
`layout/example_config.json` none of the 23 roadmap cells moves
(`RoadmapPlacementCensus` still places 9). `nand2_2` has the shape there
(1000 nm NMOS and 800 nm PMOS fingers, two each), but its channel is 620 nm
shorter than the sibling's (760 nm against 1380 nm) and the strap drawing
finds no Metal1-clean spot for the gate contact of `A`; `nor2_1` and
`nor2_2` keep single-finger NMOS beside folded PMOS there, so their strips
do not share one fold. Each keeps its 2-track refusal, and `nand2_1` places
by its ordinary pairing as before.

To reproduce from the repository root, use separate scratch directories
because the generators prune their output directories.

```sh
set -e
probe=$(mktemp -d)
fixture=layout/tests/fixtures/s5l_nand2_nor2.json
python3 design/gen_netlists.py --config "$fixture" --out "$probe/netlists"
for cell in s5l_nand2_1 s5l_nand2_2 s5l_nor2_1 s5l_nor2_2; do
  drc=layout/drc/folded-stack/$cell
  lvs=layout/lvs/folded-stack/$cell
  cmp "$probe/netlists/$cell.spice" "$lvs.spice"
  jq --arg cell "$cell" '.cells |= map(select(.name == $cell))' "$fixture" > "$probe/$cell.json"
  for run in 1 2; do
    python3 layout/gen_layouts.py --config "$probe/$cell.json" --out "$probe/$cell-$run"
    cmp "$probe/$cell-$run/$cell.gds" "$drc.gds"
  done
  klt drc "$drc.gds" --deck sg13cmos5l --format json -o "$probe/$cell.drc.json"
  klt lvs "$lvs.request.json" --format json -o "$probe/$cell.lvs.json"
  cmp "$probe/$cell.drc.json" "$drc.json"
  cmp "$probe/$cell.lvs.json" "$lvs.json"
  klt drc --check "$drc.json" --rerun
  klt lvs --check "$lvs.json" --rerun
done
python3 -m pytest layout/tests design/tests
```

For the catalog comparison, use the one-cell `jq` filter from the earlier
sections on the pinned `design/cells.json` and
`layout/sg13cmos5l-cells.config.json`, with both generators at each setting
from 1 through 5. On the head synced with `1f50893` (#460 merged),
`python3 -m pytest layout/tests design/tests` passes 358 tests and 369
subtests with this change, 347 and 312 without it, and `./check-ci.sh`
passes every stage with 612 tests.

- [x] Route and verify `s5l_nand2_1`, `s5l_nand2_2`, `s5l_nor2_1` and
  `s5l_nor2_2` on Metal1 alone, the construction row
  [0004-R1 of spec 0004](../spec/0004-second-intra-cell-routing-layer.md)
  names as unmeasured; re-measure `T1Fixture` and both interleave tests.
- [ ] Re-run the downstream census and assess T1 item 2 against the 40-cell target.

#### Why the mux and XOR family stays blocked on the Metal1-only one-track row (issue #384)

> **Superseded in part, 2026-12-23: both MUX2 cells place on this one-track
> row.** See the next section, "MUX2 with its select inverter joined through
> gate poly". Everything below is the earlier record and is not rewritten. Its
> counts and refusals hold for what they model, which joins an inverter's two
> drains in Metal1. That assumption is what made the stage output cross the
> select inverter, and the plan that places does not make it. The open MUX2
> item in the checklist below is closed by that section. XOR2, XNOR2 and MUX4
> stay refused.
>
> **Superseded further, 2026-12-23: XOR2 and XNOR2 place too.** See "XOR2 and
> XNOR2 with one input inverter joined through gate poly". Their checklist
> items below are closed by that section. MUX4 stays refused.

Appended 2026-12-19; the sections above are the earlier record and are not
rewritten. On `origin/main` at `d46b38b` the one-track generator places 35
of the 40 catalog cells pinned at `2AMLogic/sg13cmos5l-stdcells`
`d4fe5b8f60238898c6cf8c7bc3c349a50c7a5f90`, at every setting from 1 through
5. The five others are the mux and XOR family: `s5l_mux2_1`, `s5l_mux2_2`,
`s5l_mux4_1`, `s5l_xnor2_1` and `s5l_xor2_1`. Every cell of the census's 25
places, so this section measures what holds the last four; MUX4 is the next
section's (issue #385). Nothing is placed here. No generator code changes,
so no placed cell's drawing moves, and no cell is drawn on a second layer:
row 0004-R1 of [`spec/0004`](../spec/0004-second-intra-cell-routing-layer.md)
names only the four folded `nand2`/`nor2` cells, and a cell it does not name
stays unplaced until a later record names it. The
[fixture](tests/fixtures/s5l_mux_xor.json) preserves the five catalog
entries, process values, layers and rules of the pinned row, and
`MuxXorMetal1Limit` in `layout/tests/test_gen_layouts.py` pins everything
below.

**The refusals, unchanged.** Each cell exits 3 at every setting from 1
through 5, writing no GDS:

| Cell | Settings 1 through 4 | Setting 5 |
|---|---|---|
| `s5l_mux2_1`, `s5l_mux2_2` | `nets ['n1', 'n2', 'n3', 'S_b', 'X_i'] need 5 channel tracks, config allows K` | `channel too short for track 2 of net n2` |
| `s5l_xor2_1` | `nets ['n1', 'n2', 'n3', 'A_b', 'B_b', 'X_i'] need 6 channel tracks, config allows K` | `nets ['n1', 'n2', 'n3', 'A_b', 'B_b', 'X_i'] need 6 channel tracks, config allows 5` |
| `s5l_xnor2_1` | `nets ['Y', 'n1', 'n2', 'n3', 'A_b', 'B_b'] need 6 channel tracks, config allows K` | `nets ['Y', 'n1', 'n2', 'n3', 'A_b', 'B_b'] need 6 channel tracks, config allows 5` |
| `s5l_mux4_1` | `nets ['X', 'n1', 'n10', 'n11', 'n2', 'n3', 'n4', 'n5', 'n6', 'n7', 'n8', 'n9', 'S0_b', 'S1_b', 'X_i'] need 15 channel tracks, config allows K` | `nets ['X', 'n1', 'n10', 'n11', 'n2', 'n3', 'n4', 'n5', 'n6', 'n7', 'n8', 'n9', 'S0_b', 'S1_b', 'X_i'] need 15 channel tracks, config allows 5` |

**The shape.** Without its inverters each of the four cells is the AOI22
network of "Two series chains on the SG13CMOS5L row": `_two_series_chains`
accepts the eight network devices of each and returns PR #458's plan, the one
that places with a single track. Each cell adds input inverters and, but for
XNOR2, an output inverter:

| Cell | Chains, pin-side gate → rail-side gate | Input inverters | Output inverter |
|---|---|---|---|
| `s5l_mux2_1`, `s5l_mux2_2` | `S` → `A1` over `n2`; `S_b` → `A0` over `n1` | `S` → `S_b` | `X_i` → `X` |
| `s5l_xor2_1` | `A` → `B_b` over `n1`; `A_b` → `B` over `n2` | `A` → `A_b`, `B` → `B_b` | `X_i` → `X` |
| `s5l_xnor2_1` | `A` → `B_b` over `n1`; `A_b` → `B` over `n2` | `A` → `A_b`, `B` → `B_b` | none; `Y` is the stage output |

In every cell each input inverter loads one chain -- its output drives a
device of that chain -- while its own gate drives a device of the other
chain. An input inverter's fingers are 370 nm in NMOS and 560 nm in PMOS,
under the 640 nm two contact rows need, so each strip holds its output
island on one contact row. In the counted construction the two-finger fold
starts on the rail in both strips (VSS, output, VSS in NMOS; VDD, output, VDD
in PMOS), so each strip has one central output island. Two outer islands
with a rail drop between them belong to the opposite orientation, which is
not counted (see the scope paragraph).

**The bound.** An exact count over every arrangement of a cell's blocks --
the four chain devices, its input inverters and its output inverter -- under
the generator's own rules: a chain's two devices are side by side, because
the junction strap crosses only their break; a gate net's devices are side
by side, because the generator refuses a gate net over devices that are not
adjacent in the gate order; the stage output has a node in each chain and
one run joins them, because the rail drops part its straps; and an
inverter's output reaches its load without a run only from the block next to
it, the gap pad of "Two-input folded stacks with an input inverter". An
inverter has a drain node in each strip, so where one sits between the two
chains the stage output's run has to pass its block, and on one Metal1 layer
the two nets cross. An inverter that is not next to its load adds a run of
its own to the nearest load. Lanes are counted at every boundary between
blocks, so two runs of disjoint spans may share a height.

**Scope of the count.** The arrangements are those of a fixed construction:
each input inverter is one block holding both its NMOS and its PMOS device,
as one two-finger fold whose fingers start on the rail in both strips, so
each strip has one central output island. The generator's `order_strips`
admits other pairings, among them ones that split an inverter's NMOS and PMOS
across columns (on the pinned `s5l_mux2_1`, six of its 16 pairings do, and
split pairings exist for `s5l_mux2_2`, `s5l_xor2_1` and `s5l_xnor2_1`), and
an inverter whose fingers start on the opposite net (the output, not the
rail, at each end), which gives two outer output islands; on the pinned
`s5l_mux2_1` all 16 pairings start the two-finger inverter on the rail in
both strips. Neither is in the counts, so the arrangement counts and the
lane and crossing claims here and in the test are results for the fixed
inverter-block construction, not for every pairing the generator can order.

| Cell | Arrangements under the rules | Of those, one where the stage output crosses an inverter | Fewest lanes in an arrangement that crosses nothing |
|---|---:|---:|---:|
| `s5l_mux2_1`, `s5l_mux2_2` | 24 | 16 | 2 |
| `s5l_xor2_1` | 24 | 22 | 3 |
| `s5l_xnor2_1` | 8 | 6 | 3 |

The row configures one channel track, so every arrangement refuses: it
crosses, or it needs two tracks (MUX2) or three (XOR2, XNOR2). Dropping the
gate rule admits a one-lane arrangement without a crossing for each cell,
and each one moves an input inverter away from the device that shares its
gate; the generator refuses that pairing by name, `gate net S drives the
columns of devices that are not adjacent in the gate order` for `s5l_mux2_1`
and the same for gate `A` of `s5l_xnor2_1`, before any routing.

**The channel's capacity, read from the drawn geometry.** The family's
network devices are the AOI22 cell's, 740 nm NMOS and 1120 nm PMOS fingers,
between which the channel is `1090..1910 nm`. From the drawn `s5l_a22oi_1`:
its lowest PMOS contact row starts at `2050 nm`, and beside it two 160 nm
wires fit, at `1200..1360 nm` and `1540..1700 nm`; a third, at
`1880..2040 nm`, would sit 10 nm from that row. Beside a gate pad row at pad
height, `1610..1770 nm`, where the generator puts its pads, one wire fits --
that is the `channel too short for track 2` the MUX2 cells report at setting
5.

**What is established:** under the generator's rules no arrangement of these
blocks, in the fixed inverter-block construction above, places on the one-track row; XOR2 and XNOR2 need three lanes, more
than the channel holds between these devices at any setting; MUX2 needs two,
and the measured clearance beside the drawn AOI22 cell's tallest PMOS contact
row holds two wires but beside a gate pad at pad height only one. Whether MUX2's
pads can sit where two lanes fit, for example in the diffusion breaks, is a
candidate that no column-by-column clearance check here has assigned or drawn. **What is not established:** that no Metal1 routing places any of
them -- MUX2's two-lane arrangement, with its pads in the diffusion breaks,
has not been drawn, and neither has any cell on a second layer; DRC or LVS
of anything drawn that way; MUX4 beyond the next section; and the downstream
`sg13cmos5l-stdcells` census and its T1 item 2, which were not re-run in
that repository. The pinned config sets `channel_tracks` to one, which this
measurement keeps as the experimental baseline; it cites no ratified clause
that requires a decision record for a second Metal1 track, and none is made
or claimed here. A taller row and a second layer each have their own explicit specification
language and would be a `spec/` decision record, not a generator change. A
different netlist decomposition that preserves the catalog function, made
upstream in the generator, is unmeasured follow-up work here; no clause is
cited that requires a record for it.

**Appended 2026-12-19, measured on `origin/main` at `063130d`: the two-lane
arrangement is not a pairing the generator already orders.** `layout_cell`
reports its first pairing's diagnostic, so the `need 5 channel tracks` row
above says nothing about the other fifteen. Drawn one by one with
`_layout_pairing(..., allow_shared=True)`, which lets nets of disjoint spans
share a height (`_shared_tracks`), all 16 pairings `order_strips` yields for
`s5l_mux2_1` and all 16 for `s5l_mux2_2` fail the track fit at settings 1, 3
and 5, and every one routes the same five nets: both NMOS junctions `n1` and
`n2`, the PMOS junction `n3`, `S_b` and `X_i`. Asked what those runs need
when neither the track budget nor the channel height limits it, the packer
lays them on three heights for 10 drive-1 pairings and four for the other 6,
and on three for 8 drive-2 pairings and four for the other 8. In every
pairing `n3` shares its height with no other net. Under the pinned channel
one height fits, between `track_base` at `1200 nm` and the gate pad row at
`1610 nm`.

So a second or a third configured track moves nothing by itself. The
arrangement the bound counts on two lanes exists only where the three
junctions are strapped, as `_two_series_chains` straps them in the network
that places alone, and no plan carries those straps together with the
inverters. The MUX2 experiment below is that plan, not a pad placement in
an existing pairing. This measures the generator's generic pairings under
its interval packer; it is not a clearance check of a strap plan, none being
drawn. `MuxXorMetal1Limit` pins the counts.

**Appended 2026-12-22, measured on `origin/main` at `dfc6027`: one two-lane
candidate for `s5l_mux2_1`, with the `S_b` gate contact in the break beside
the output inverter. The contact places; its wire cannot reach it.** No
generator code changes and nothing is placed. The candidate is the strap plan
the paragraphs above call missing, in one block order: the output inverter
(`X_i` → `X`), the network gates `S_b`, `A0`, `A1`, `S`, then the select
inverter (`S` → `S_b`), its fold starting on the rail. The bound counts that
order on two lanes without a crossing. The network's contact rows are the
ones `_two_series_chains` gives it alone: `X_i` on each strip's rail-facing
row, `n1`, `n2` and `n3` on the channel-facing one. Every device keeps the
fold it has in that plan; the second chain's two devices swap places, so `S`
sits beside the inverter that shares its gate.

Handed that plan with shared heights allowed
(`_layout_pairing(..., allow_shared=True)`), the generator places every strap
and wants a track for two nets where each pairing `order_strips` yields wants
five. It gets through the track fit. At settings 1, 2 and 3 its packer
(`_shared_tracks`) puts both nets on the one height the channel holds, the
floor lane `1200..1360 nm`, because their terminals do not overlap along the
row: `X_i`'s span `2020..9320 nm`, and `S_b`'s are both in the select
inverter's drain column at `10840..11000 nm`. It refuses at gate access, with
`no Metal1-clean riser from the track of internal net S_b up to its gate pad
(neighbouring stubs/tracks in the way)` at all three settings. The `S_b` gate
lies inside `X_i`'s span, so `S_b`'s track, grown from the drain column to a
pad on that gate's stripes, lies on `X_i`'s run. The generator does not try
the two lanes apart; they are measured below by a clearance check and through
a stand-in for the packer.

It draws no Metal1 before that refusal. What it had drawn and counted by
then gives the span's geometry: the output inverter's finger at
`565..695 nm`, the `S_b` gate's two at `2245..2375` and `2665..2795 nm`, and
a break `840..2100 nm` between the node columns. The candidate's two lanes
are the track floor, `1200..1360 nm`, for `X_i`, as in the AOI22 cell, and
pad height, `1610..1770 nm`, for `S_b`. The contact is the gap pad of
"Two-input folded stacks with an input inverter", in the middle of the break
with its poly drawn out from the gate's first finger. Each wire is the track
the generator draws for a driven gate on its lane.

| Net | Shape | Rectangle `(x0, y0, x1, y1)`, nm |
|---|---|---|
| `VSS`, `VDD` | The output inverter's rail drops, at the break's left edge | `(760, -220, 920, 630)`, `(760, 2730, 920, 3580)` |
| `X` | The cell pin's bar in the first column | `(340, 470, 500, 2890)` |
| `X_i` | Gate contact and its poly beside the output inverter's finger | `(700, 1610, 860, 1770)`, poly `(565, 1540, 930, 1840)` |
| `X_i` | Run on the floor lane, from that contact to its last strap end | `(700, 1200, 9320, 1360)` |
| `X_i` | Its two strap ends in the network's first node column, grown to the run | `(2020, 470, 2180, 1360)`, `(2020, 1200, 2180, 2890)` |
| `S_b` | Gate contact in the break and its poly | `(1390, 1610, 1550, 1770)`, poly `(1320, 1540, 2375, 1840)` |
| `S_b` | Wire at pad height, from the contact to the select inverter's drain column | `(1390, 1610, 11000, 1770)` |

The same rectangles are in cells the generator draws on this row: the gap
pad's contact and poly in `s5l_nand2b_1`, and the output inverter's pad, both
rail drops, the pin's bar and both halves of the `X_i` bar in `s5l_a21o_1`,
whose first columns hold the same blocks. Between the output inverter's
finger and the `S_b` gate's second finger the strips hold six diffusion
contacts: the two rail drops, the two `X_i` strap ends, and the first
contact of the `n1` and `n3` straps at `2440..2600 nm`, 260 nm right of the
strap ends. No junction strap enters the break.

- **The contact places.** Its Metal1 landing is 250 nm above `X_i`'s run and
  470 nm left of the bar, against `m1_space` of 180 nm. Its poly is 390 nm
  from the other pad and 290 nm from the gate's second finger, against
  `poly_space` of 180 nm; 450 nm above the NMOS diffusion and 70 nm under
  the PMOS one, against `poly_to_activ` of 70 nm. No other contact is within
  `cont_space` of 180 nm.
- **The wire does not reach it.** `S_b` is driven from the select inverter,
  right of the network. Its wire `(1390, 1610, 11000, 1770)` and the PMOS
  half of `X_i`'s bar `(2020, 1200, 2180, 2890)` overlap over
  `(2020, 1610, 2180, 1770)`, 160 nm in each direction, where `m1_space`
  asks for 180 nm between them. On its lane `S_b`'s Metal1 comes no nearer
  than `x = 2360 nm`, 810 nm short of the landing.
- **Neither lane, and no other height, passes the bar.** Both of `X_i`'s
  strap ends are in that column, the NMOS one on the rail-facing row at
  `470..630 nm` and the PMOS one at `2730..2890 nm`, and `X_i`'s run joins
  them whichever lane it takes. So `X_i`'s Metal1 there spans
  `470..2890 nm`. That leaves 250 nm to each rail, and a wire with its two
  spaces takes 520 nm.

So the first obstruction of this candidate is the stage output's own bar,
not the pad. `S_b`'s poly crosses that column; its Metal1 cannot.

**Handed the two lanes, the generator's own pad placer stops at an input
gate.** With the packer's one lane replaced by the two (a test stand-in,
not a configuration), `place_gates` runs on the plan with the lanes apart.
It tries the driven gates first, each on its own stripes, then the inputs in
gate order. With `X_i` on the floor and `S_b` at pad height it gets past
both driven gates and refuses with `no Metal1-clean spot for the gate
contact of A0 on a grid point (neighbouring stubs/tracks in the way)`: an
input pad sits at pad height, where `S_b`'s wire now runs. With the lanes
swapped it refuses with `no Metal1-clean riser from the track of internal
net S_b up to its gate pad (neighbouring stubs/tracks in the way)`: `S_b`'s
floor wire meets `X_i`'s risers.

**What is established:** for this one candidate, the `S_b` gate contact in
that break is legal by itself and unreachable in Metal1, by a clearance
check of the rectangles above. **What is not established:** a pad on the
`S_b` gate's own stripes, right of the bar, which the placer's refusal at
`A0` reaches past but which is not drawn here; where the pads of `A0`,
`A1` and `S` go beside two occupied lanes; DRC or LVS of anything; the plan
inside the generator; drive 2, XOR2, XNOR2 and MUX4; and the downstream
census. `MuxXorMetal1Limit` pins every rectangle, clearance and refusal in
this note:

```sh
python3 -m unittest layout.tests.test_gen_layouts.MuxXorMetal1Limit
```

**Appended 2026-12-22, measured on `origin/main` at `b01857a`: the same
candidate with its two lanes apart. Four of its five gate nets have a
contact site together. `A0` and `A1` have the same two sites, and those hold
one contact.** No generator code changes and nothing is placed. This takes
up the two questions the note above leaves open, on the same plan with `X_i`
on the floor lane, `1200..1360 nm`, and `S_b` at pad height,
`1610..1770 nm`. Each site is checked with the generator's spacing predicate
against `poly_space` (180 nm), `poly_to_activ` (70 nm), `cont_space`
(180 nm) and `m1_space` (180 nm), as `place_gates` checks a pad: poly of one
gate may merge, and may not come nearer than `poly_space` to a stripe it
does not touch. The Metal1 it is checked against is the generator's own, the
list its pad placer starts from on those lanes: what `build_base_m1` returns
(the straps, the rail drops, the pin's bar, and each lane's terminals grown
to its run) and the rails. The test reads that list from `_layout_pairing`
where the placer refuses at `A0`. It holds the two junction straps the input
sites turn on, both on the NMOS strip's channel-facing contact row: `n1` at
`(2440, 810, 5120, 970)` and `n2` at `(6220, 810, 8900, 970)`.

| Gate | Site | Contact `(x0, y0, x1, y1)`, nm | Poly | Metal1 |
|---|---|---|---|---|
| `X_i` | Beside the output inverter's finger, as in the note above | `(700, 1610, 860, 1770)` | `(565, 1540, 930, 1840)` | Riser `(700, 1200, 860, 1770)` to the run `(700, 1200, 9320, 1360)` |
| `S_b` | Astride its second finger | `(2650, 1610, 2810, 1770)` | `(2580, 1540, 2880, 1840)` | Its wire, `(2650, 1610, 11000, 1770)` |
| `A0` or `A1`, not both | The NMOS break between their gates, grid point `(5460, 840)` or `(5880, 840)` | `(5380, 760, 5540, 920)` or `(5800, 760, 5960, 920)` | Stem `(5310, 150, 5610, 990)` or `(5730, 150, 6030, 990)`, on the gate's finger bridge drawn out to meet it | The contact's own landing |
| `S` | Beside the select inverter's last finger | `(11200, 1610, 11360, 1770)` | `(11065, 1540, 11430, 1840)` | `(11200, 1610, 11420, 1770)` and a bar `(11260, 1600, 11420, 1770)` to grid point `(11340, 1680)` |

- **A pad on the `S_b` gate's own stripes, right of the bar: the second
  finger takes it.** On the first finger none of the 37 contact centres
  `place_gates` tries is legal. Astride the finger the landing is within
  `m1_space` of `X_i`'s bar `(2020, 1200, 2180, 2890)`; beside it, clear of
  the bar, the pad's poly is 55 nm from the second finger. Astride the second
  finger the pad is legal. `S_b`'s wire is its lane, grown from the select
  inverter's drain column to that landing: it starts 470 nm right of the bar
  and runs 250 nm above `X_i`'s run, and the pad's poly is 205 nm from the
  first finger.
- **`A0` and `A1` have no site on their own stripes, at any height.**
  `X_i`'s run and `S_b`'s wire both pass all four fingers. Tried on each
  finger: the same 37 centres at every height on the 5 nm grid from the floor
  pad at `1230 nm` to the pad row at `1610 nm`, 2,849 sites a finger. Each
  has its landing within `m1_space` of a wire. The wires are 250 nm apart,
  and a landing with its two spaces takes 520 nm.
- **One NMOS break holds a site for `A0` and for `A1`, the same two grid
  points.** In this plan the NMOS strip parts at every block. Each break is
  three gate pitches wide and leaves 960 nm between diffusion edges:
  `990..1950`, `3090..4050`, `5190..6150`, `7290..8250` and
  `9390..10350 nm`. The site tried is a contact on a routing-grid point in a
  break. Its poly is a pad-wide stem up from the gate's finger bridge, the
  bridge at `150..280 nm` drawn out under the gate's own diffusion to meet
  it. Under `X_i`'s run a landing clears both the rail and the run on one
  grid row, `y = 840 nm`, and the junction straps run on that row. `n1`'s
  strap crosses the break left of `A0`'s gate and `n2`'s the break right of
  `A1`'s, so a landing there overlaps the strap by 160 nm by 110 nm: at
  `x = 3360` and `3780 nm` for `A0`, at `7560` and `7980 nm` for `A1`. No
  strap crosses the break between the two gates, `5190..6150 nm`. There the
  contact is legal for `A0` and for `A1` at `x = 5460` and `5880 nm`, and
  for neither at any other grid point of any break. Its landing is 540 nm
  above the rail, 280 nm under `X_i`'s run, 260 nm from the nearer strap's
  end and 680 nm from the other's. The stem is 120 nm from the nearer
  diffusion and 540 nm from the other, and the bridge keeps its 70 nm under
  its own gate's diffusion.
- **Together the two inputs do not fit there.** Whichever of the two points
  one input takes, the other input has neither. On the same point the two
  contacts coincide. On the other point the two pads, one 420 nm pitch
  apart and 300 nm wide, leave 120 nm where `poly_space` asks for 180 nm;
  with `A0` on the right-hand point and `A1` on the left, their drawn-out
  bridges overlap as well. So this contact serves `A0` or `A1`, and the
  other input has none of the sites measured here. The obstruction is the
  pitch, not the break's width: between its two diffusion clearances the
  break has 820 nm of poly room, and two pads with their space take 780 nm.
  A contact off the routing grid is not measured.
- **`S` keeps a channel pad.** At pad height on the select inverter's last
  finger its landing is 200 nm right of where `S_b`'s wire ends; its other
  three fingers lie under that wire. The break before the select inverter,
  right of where `X_i`'s run ends, holds break sites for it too, at
  `x = 9660` and `10080 nm` on the rows `y = 840` and `1260 nm`. The break
  left of its network gate holds none: there the `840 nm` row lies under
  `n2`'s strap.
- **Drive 2 is the same network one pitch to the right, with a third net.**
  `s5l_mux2_2` has the drive-1 network and select inverter, with the same
  fold on every device; only its output inverter folds. In the same block
  order the stripes and the terminals of `X_i` and `S_b` sit 420 nm further
  right, and the plan wants a track for `X`, `S_b` and `X_i`: the cell pin's
  output islands are in two columns. Handed the two lanes, the placer stops
  at `A0` as at drive 1.

**What is established:** by a clearance check of rectangles on this drive-1
candidate, with `X_i` and `S_b` on separate lanes: `X_i`, `S_b` and `S` each
have a contact site; `A0` and `A1` have none on their own stripes; the break
contact is legal for either of them only at two grid points of one break;
and with one of them there, the other has neither point. The sites of
`X_i`, `S_b` and `S` and either input on either point are mutually clear. So
four of the five gate nets have a site together, and this candidate does not
yet have one for the fifth. **What is not established:** DRC or LVS of
anything, no layout being drawn. The break contact is not a shape the
generator draws: its gap pad sits in a break at pad height on poly drawn out
from a finger, and it puts no contact below the channel. Also open: a site
for the second input, whether a contact off the routing grid in that break,
another pad shape or another plan, none of them measured; the plan and the
break contact inside the generator; how a router reaches a pin on the
`840 nm` row; the join of `X` at drive 2; XOR2, XNOR2 and MUX4; and the
downstream census. `MuxXorMetal1Limit` pins every rectangle, count and
clearance in this note with the command above, which runs 13 tests.

To reproduce from the repository root, use a scratch directory because the
generators prune their output directories. Every invocation below exits 3
with the message in the first table and writes no GDS, so run them without
`set -e`.

```sh
probe=$(mktemp -d)
fixture=layout/tests/fixtures/s5l_mux_xor.json
for cell in s5l_mux2_1 s5l_mux2_2 s5l_mux4_1 s5l_xnor2_1 s5l_xor2_1; do
  jq --arg cell "$cell" '.cells |= map(select(.name == $cell))' "$fixture" > "$probe/$cell.json"
  for tracks in 1 2 3 4 5; do
    jq --argjson tracks "$tracks" '.layout.channel_tracks = $tracks' "$probe/$cell.json" > "$probe/$cell-$tracks.json"
    python3 layout/gen_layouts.py --config "$probe/$cell-$tracks.json" --out "$probe/gds-$cell-$tracks"
  done
done
python3 -m pytest layout/tests design/tests
```

For the catalog comparison, use the one-cell `jq` filter from the earlier
sections on the pinned `design/cells.json` and
`layout/sg13cmos5l-cells.config.json`, with the generator at each setting
from 1 through 5: 35 cells place at each setting, and the five above refuse
with the diagnostics in the table.

- [x] Measure and pin the limit of the mux and XOR family on the one-track
  row (`MuxXorMetal1Limit`).
- [ ] MUX2 on two channel tracks, as an experiment beyond the one-track
  baseline: the arrangement is named above and not drawn. It takes a plan
  that straps `n1`, `n2` and `n3` as `_two_series_chains` does while holding
  the inverters; no ordered pairing packs under three heights. Measured
  2026-12-22 on one such plan: it counts two nets, and the `S_b` gate
  contact in the break beside the output inverter is closed off by `X_i`'s
  bar. Still open: a pad on the `S_b` gate's own stripes, and the input pads
  beside two occupied lanes.
  Both measured in the second 2026-12-22 note: a pad astride the `S_b`
  gate's second finger is legal, and `A0` and `A1` have no site on their own
  stripes. A contact in an NMOS break is legal for either of them only at
  the two grid points of the break between their gates, and those hold one
  contact, so four of the five gate nets have a site together. Open now: a
  site for the second input; then the plan and the break contact inside the
  generator, and a drawn cell with DRC and LVS; and at drive 2 the join of
  `X`, a third net.
- [ ] XOR2 and XNOR2: a taller row or a second-layer decision record, or,
  as unmeasured follow-up, a different upstream netlist decomposition.
- [ ] Re-run the downstream census and assess T1 item 2 against the 40-cell target.

#### MUX2 with its select inverter joined through gate poly (issue #384)

Appended 2026-12-23; the sections above are the earlier record and are not
rewritten. On `origin/main` at `2b45743` the one-track generator count rose
from **35 to 37 of 40** on the catalog and row config pinned at
`2AMLogic/sg13cmos5l-stdcells` `d4fe5b8f60238898c6cf8c7bc3c349a50c7a5f90`.
The two cells are `s5l_mux2_1` and `s5l_mux2_2`, from the
[fixture](tests/fixtures/s5l_mux_xor.json) of the section above: 3360 nm row,
420 nm pitch, 350/330 nm diffusion margins, 440 nm rails, `channel_tracks` 1.
No second track and no second layer is used.

**What the earlier bound assumed.** It gave the select inverter (`S` → `S_b`)
a Metal1 join between its NMOS and PMOS drains, so the stage output `X_i`
could not pass that block, and every arrangement either crossed it or needed
a second lane. But `S_b` is a gate net. The gate it drives is poly, which
crosses under Metal1, and that poly can be the join.

**The plan.** From the left the gates are `X_i` (the output inverter), `A1`,
`S`, `S` (the select inverter), `S_b`, `A0`. The network straps as in "Two
series chains on the SG13CMOS5L row". The select inverter sits between the
chains, beside the device that shares its gate and the device it drives.

* Each of its drains has a Metal1 bar into the break beside the `S_b` gate,
  ending on a contact.
* A pad-wide poly stem in that break joins the two contacts, and an arm at pad
  height joins the stem to the gate's first finger.
* The inverter's rail contacts take the rail edge of each diffusion and its
  drains the channel edge, so the bars clear the rail drops by `m1_space`.
* `X_i`'s run on the floor track and the PMOS junction `n3`'s strap both pass
  over the stem. `X_i` is the only net on a channel track. `A0`, `A1` and `S`
  keep ordinary pads at pad height above it, so the pad-site problem of the
  two-lane candidate does not arise.

| Cell | Width | DRC, curated `sg13cmos5l` deck | LVS against `design/gen_netlists.py` |
|---|---:|---|---|
| `s5l_mux2_1` | 11,760 nm (28 pitches) | [clean, 0 violations, 21 rules](drc/folded-stack/s5l_mux2_1.json) | [match](lvs/folded-stack/s5l_mux2_1.json), 11 nets, 12 devices, 6 pins by name |
| `s5l_mux2_2` | 12,180 nm (29 pitches) | [clean, 0 violations, 21 rules](drc/folded-stack/s5l_mux2_2.json) | [match](lvs/folded-stack/s5l_mux2_2.json), 11 nets, 12 devices, 6 pins by name |

Five diffusion breaks take 15 of those pitches. Drive 2 is the drive-1 drawing
one pitch to the right, with the output inverter folded and its islands joined
as in `s5l_a21o_2`.

Read from the drawn geometry of `s5l_mux2_1`:

| Net | Shape | Rectangle `(x0, y0, x1, y1)`, nm |
|---|---|---|
| `S_b` | NMOS and PMOS drain bars, Metal1 | `(6640, 760, 7850, 920)`, `(6640, 2460, 7850, 2620)` |
| `S_b` | Their contacts on the stem | `(7690, 760, 7850, 920)`, `(7690, 2460, 7850, 2620)` |
| `S_b` | Stem and arm, poly | `(7620, 690, 7920, 2690)`, `(7620, 1540, 8675, 1840)` |
| `X_i` | Run on the floor track, Metal1 | `(700, 1200, 11420, 1360)` |
| `n3` | PMOS junction strap, Metal1 | `(2020, 2050, 11000, 2210)` |

The stem is 330 nm from the diffusion on either side. The run is 280 nm above
the lower bar, and the `n3` strap 250 nm under the upper one. The generator
checks the stem and arm against diffusion and the other gates, and both
contacts against every other contact, and refuses a setting that breaks one:
for example a 375 nm contact space with a 900 nm unit NMOS on a 980 nm pitch
and a 3920 nm row, where a link contact would be 332 nm from its neighbour.

The stem's width and the arm's height are the gate pad's, 300 nm here: the
contact and its two enclosures, or `poly_width_nm` where that is more. The
height of every cell's gate pads follows the same rule, and the extra goes
into the channel. No committed config sets `poly_width_nm` above 300 nm, so no
committed cell changes.

**Measured on the pinned inputs.** Independent generations, and settings 1
through 5, give the committed GDS byte for byte (`sha256:07291381...` and
`sha256:fcb760f3...`). Tool: klt `0.10.7.dev147+g8a1ee24b5fdf`, KLayout
`0.30.14`, the build of the earlier evidence, run in a throwaway environment
so that the deck is the family's (`sha256:fabcfa52...`). `klt drc --check
--rerun` and `klt lvs --check --rerun` answer `status: match` on all four
reports. LVS verified the bodies, with zero errors and zero mismatches. `X_i`
and `S_b` are layout-only pins, because the extractor reports a labelled
internal gate net as a pin; each pairs with its reference net. Supplementary,
not a record: both cells are also clean and matching on the host's klt
`0.10.11.dev501+g72696387378a`, whose curated deck has moved
(`sha256:9eb87a73...`), and clean on its `sg13g2` deck's 30 rules, which
include the contact and GatPoly-to-Activ rules the curated deck lacks.

**LVS does see the join.** On `s5l_mux2_1` with the stem cut between its two
contacts, or with the upper contact removed, `klt lvs` answers `mismatch`: 12
layout nets against 11, 8 matched. Scratch runs, not committed.

**Cohort re-measured** on the pinned 40-cell catalog at settings 1 through 5
against `518c977`, 200 runs: the 35 earlier cells are byte-identical, and
`s5l_mux4_1`, `s5l_xor2_1` and `s5l_xnor2_1` refuse with unchanged
diagnostics. The generator reaches this plan only after every ordinary pairing
refuses.

**The construction, not the pinned folds.** Four other pairs of finger counts
(network, select inverter), (2, 1), (2, 4), (4, 2) and (4, 4), a renamed data
input, and the select's sense swapped also placed, clean and matching in
scratch runs. The tests pin the placement and the join of all but (4, 4), not
those reports. The mirrored network (chains in the PMOS strip, no catalog
cell) is recognized and does not draw: its other junction's strap is on the
NMOS strip at `810..970 nm`, where the drains' bar has to be at
`760..920 nm`. It keeps its channel-track refusal.

**Not established:** the resistance the poly join adds between either drain
and the other device's load, or any timing (nothing here was extracted with
parasitics or simulated); DRC or LVS abutted with a neighbour; router pin
access; and the downstream census and T1 item 2, which were not re-run there.

**What it changes for XOR2 and XNOR2, not measured.** The bound's three lanes
are the fewest that cross nothing. The arrangements it counts as crossing need
two at fewest (`MuxXorMetal1Limit.BOUND`), still one more than the row
configures. Whether two such joins and two lanes fit has not been drawn or
checked.

To reproduce from the repository root:

```sh
set -e
probe=$(mktemp -d)
fixture=layout/tests/fixtures/s5l_mux_xor.json
klt() { uvx --from "git+https://github.com/2AMLogic/klayout-tools@8a1ee24b5fdf22708cbf9d7b023400a63a01fc27" klt "$@"; }
python3 design/gen_netlists.py --config "$fixture" --out "$probe/netlists"
jq '.cells |= map(select(.family == "mux2"))' "$fixture" > "$probe/mux2.json"
python3 layout/gen_layouts.py --config "$probe/mux2.json" --out "$probe/gds"
for cell in s5l_mux2_1 s5l_mux2_2; do
  drc=layout/drc/folded-stack/$cell
  lvs=layout/lvs/folded-stack/$cell
  cmp "$probe/netlists/$cell.spice" "$lvs.spice"
  cmp "$probe/gds/$cell.gds" "$drc.gds"
  klt drc --check "$drc.json" --rerun
  klt lvs --check "$lvs.json" --rerun
done
python3 -m unittest layout.tests.test_gen_layouts.SelectInverterPolyLink
```

- [x] Route and verify `s5l_mux2_1` and `s5l_mux2_2`.
- [ ] XOR2 and XNOR2: as in the section above.
- [ ] Re-run the downstream census and assess T1 item 2 against the 40-cell target.

#### XOR2 and XNOR2 with one input inverter joined through gate poly (issue #384)

Appended 2026-12-23; the sections above are the earlier record and are not
rewritten. On `origin/main` at `ef7a445` the one-track generator count rose
from **37 to 39 of 40** on the catalog and row config pinned at
`2AMLogic/sg13cmos5l-stdcells` `d4fe5b8f60238898c6cf8c7bc3c349a50c7a5f90`.
The two cells are `s5l_xnor2_1` and `s5l_xor2_1`, from the
[fixture](tests/fixtures/s5l_mux_xor.json) of the sections above: 3360 nm row,
420 nm pitch, 350/330 nm diffusion margins, 440 nm rails, `channel_tracks` 1.
No second layer is used. `s5l_mux4_1` is the one cell left.

**The plan.** From the left the gates are `X_i` (XOR2's output inverter only),
`B_b`, `A`, `A` (its inverter), `A_b`, `B`, `B` (its inverter). The network
straps as in "Two series chains on the SG13CMOS5L row".

* The inverter of `A` sits between the chains and joins its drains through the
  gate of `A_b`, as MUX2's select inverter does.
* The stage output runs on the floor track, over that join. Its PMOS nodes
  are at the left end, so it stops at the `A_b` device.
* The inverter of `B` ends the row. Its output `B_b` joins in Metal1 and runs
  back to its gate at the left on the row the gate pads use, above the stage
  output. **So two Metal1 wires share the channel between `B_b` and `A_b`.**
  `channel_tracks` counts the floor track and not the pads' row, so this
  draws at the pinned setting of 1; the contract line above now says so.
* No input can then have a pad on that row. `B`'s contact is on the channel
  floor, past the end of the stage output. `A`'s is in the NMOS break beside
  its inverter, under the run, on poly raised from the bridge that joins its
  fingers.

| Cell | Width | DRC, curated `sg13cmos5l` deck | LVS against `design/gen_netlists.py` |
|---|---:|---|---|
| `s5l_xnor2_1` | 12,180 nm (29 pitches) | [clean, 0 violations, 21 rules](drc/folded-stack/s5l_xnor2_1.json) | [match](lvs/folded-stack/s5l_xnor2_1.json), 10 nets, 12 devices, 5 pins by name |
| `s5l_xor2_1` | 13,860 nm (33 pitches) | [clean, 0 violations, 21 rules](drc/folded-stack/s5l_xor2_1.json) | [match](lvs/folded-stack/s5l_xor2_1.json), 11 nets, 14 devices, 5 pins by name |

Read from the drawn geometry of `s5l_xnor2_1`; `s5l_xor2_1` is the same
drawing four pitches to the right, its stage output reaching left to the
output inverter:

| Net | Shape | Rectangle `(x0, y0, x1, y1)`, nm |
|---|---|---|
| `Y` | Run on the floor track, Metal1 | `(340, 1200, 6800, 1360)` |
| `B_b` | Run on the pads' row, Metal1 | `(970, 1610, 11420, 1770)` |
| `n3` | PMOS junction strap, Metal1 | `(760, 2050, 9740, 2210)` |
| `A_b` | Stem of the join, poly | `(5940, 690, 6240, 2690)` |
| `A` | Contact; its poly; its Metal1 | `(3700, 760, 3860, 920)`; `(3630, 150, 3930, 990)`; `(3700, 400, 3860, 1020)` |
| `B` | Contact | `(8950, 1230, 9110, 1390)` |

The two runs are 250 nm apart and the `n3` strap is 280 nm above the upper one.

**A narrower drawing was tried and rejected.** `B`'s two devices could meet on
the rail without a break, three pitches narrower. The chain then steps from
740 nm to 370 nm fingers between two gates a pitch apart. Drawn as the
generator draws a step, 5 nm of the taller diffusion lay under the next gate:
DRC was clean and LVS answered `mismatch`. With that diffusion pulled back
70 nm from the gate LVS matched, but the PDK's maximal deck reported `Act.c`:
220 nm of diffusion past the gate where the rule asks for 230 nm. Both rules
together take 300 nm and the gates are 290 nm apart, so both strips part
there.

**Measured on the pinned inputs.** Independent generations, and settings 1
through 5, give the committed GDS byte for byte (`sha256:fdf2cfdf...` and
`sha256:0451f2c2...`). Tool: klt `0.10.7.dev147+g8a1ee24b5fdf`, KLayout
`0.30.14`, the build of the earlier evidence, run in a throwaway environment
(deck `sha256:fabcfa52...`). `klt drc --check --rerun` and `klt lvs --check
--rerun` answer `status: match` on all four reports. LVS verified the bodies,
with zero errors and zero mismatches; `A_b`, `B_b` and `X_i` are layout-only
pins, each paired with its reference net.

**LVS does see the new routing.** On both cells, `klt lvs` answers `mismatch`
with the `B_b` run cut, with `A`'s contact removed, and with the stem of `A_b`
cut. DRC is clean on all six. Scratch runs, not committed.

**Cohort re-measured** against `ef7a445`: the pinned 40-cell catalog at
settings 1 through 5 (200 runs) and every other layout config and fixture in
this directory (41 runs). Only these two cells differ; `s5l_mux4_1` refuses
with an unchanged diagnostic. The generator reaches this plan only after every
ordinary pairing refuses.

**The construction, not the pinned folds.** Five other pairs of finger counts
(network, input inverters), (2, 1), (2, 3), (2, 4), (4, 2) and (4, 4), renamed
inputs, and `demo_xor2_1` and `demo_xnor2_1` of `design/example_config.json`
on a 5000 nm row with 1000/1600 nm unit devices also placed, clean and
matching in scratch runs. The mirrored network (chains in the PMOS strip, no
catalog cell) is recognized and does not draw; it keeps its channel-track
refusal.

**The PDK's own decks, supplementary and not a record.** Run with the KLayout
on this host, the main `sg13cmos5l` deck of the IHP PDK reports nothing on
either cell. Its `sg13cmos5l_maximal.drc` reports five rules on both: `Cnt.f`,
`M1.c1`, `M1.d`, `pSD.i` and `pSD.j`. It reports them on all 28 cells already
in `drc/folded-stack/` too, but for `M1.d` on `s5l_nand2_1`, `s5l_nand2_2` and
`s5l_nand3b_1`. So this plan adds no rule to that list, and **no cell of that
directory is clean on the maximal deck.** The curated deck behind the reports
above does not check these rules.

**Not established:** the resistance the poly join adds, coupling between the
two parallel runs, or any timing (nothing here was extracted with parasitics
or simulated); router access to `A`'s pin on the `840 nm` row; DRC or LVS
abutted with a neighbour; and the downstream census and T1 item 2, which were
not re-run there.

To reproduce from the repository root:

```sh
set -e
probe=$(mktemp -d)
fixture=layout/tests/fixtures/s5l_mux_xor.json
klt() { uvx --from "git+https://github.com/2AMLogic/klayout-tools@8a1ee24b5fdf22708cbf9d7b023400a63a01fc27" klt "$@"; }
python3 design/gen_netlists.py --config "$fixture" --out "$probe/netlists"
jq '.cells |= map(select(.family == "xor2" or .family == "xnor2"))' "$fixture" > "$probe/xor2.json"
python3 layout/gen_layouts.py --config "$probe/xor2.json" --out "$probe/gds"
for cell in s5l_xnor2_1 s5l_xor2_1; do
  drc=layout/drc/folded-stack/$cell
  lvs=layout/lvs/folded-stack/$cell
  cmp "$probe/netlists/$cell.spice" "$lvs.spice"
  cmp "$probe/gds/$cell.gds" "$drc.gds"
  klt drc --check "$drc.json" --rerun
  klt lvs --check "$lvs.json" --rerun
done
python3 -m unittest layout.tests.test_gen_layouts.InputInvertersPadRun
```

- [x] Route and verify `s5l_xnor2_1` and `s5l_xor2_1`.
- [ ] `s5l_mux4_1`: the next section (later placed from another netlist, issue #496).
- [ ] Re-run the downstream census and assess T1 item 2 against the 40-cell target.

#### Why `s5l_mux4_1` stays blocked on the Metal1-only one-track row (issue #385)

`_greedy_pairing` now sub-buckets a repeated gate by finger count when both
strips carry the same mixed finger-count multiset (such as `S0` and `S1`
carrying one 1-finger inverter and two 4-finger stack devices). On the sibling
3360 nm, one-track row (`T1_FIXTURE`, matching `2AMLogic/sg13cmos5l-stdcells@fe3d784`),
`s5l_mux4_1` clears the `S0` shared-poly-bridge refusal inside `gen_layouts.py`
itself and stops directly at the channel-track budget:

| Config override | Result on `s5l_mux4_1` |
|---|---|
| default (`3360 nm`, `1` track) | `nets ['X', 'n1', ..., 'X_i'] need 15 channel tracks, config allows 1` (interval packing reduces that ordering to 9 tracks, still above 1) |
| `3360 nm`, `15` tracks | `channel too short for track 2 of net n1` (only 1 track fits between NMOS contact top and `gate_pad_y`) |
| `20,000 nm`, `15` tracks | `no Metal1-clean riser from the track of internal net S0_b up to its gate pad` |

Three measurements (`test_gen_layouts.py::Mux4Metal1Limit`) bound what the
generator's current Metal1 routing policy (one global channel track per net,
one gate pad per contiguous gate group, strip/stack orderings only) can place
on the 3360 nm, one-track row. They are **graph bounds under the stated
modeled assumptions**, not a proof of physical impossibility for every
routing strategy:

1. **Single-device 555 nm NMOS planar Metal1 height limit.** Eight of the 12
   main-stage NMOS devices have `w = 2220 nm` folded to four `555 nm` fingers
   (`y = 350..905`) between two non-VSS nets (`X_i`/`n1`..`n8`). `contact_ys`
   fits only one contact row (`555 < 2*70 + 2*160 + 180 = 640 nm`). Even
   pushing contacts to the top of diffusion (`y0 = 675`) leaves `115 nm` above
   the lowest legal non-VSS Metal1 wire (`y = 400..560`, `180 nm` above the
   `y <= 220` VSS rail) — `65 nm` below `m1_space_nm = 180 nm` (a planar
   underpass needs `>= 620 nm` finger height, vs `740 nm` in `s5l_nand4_1`).
   Because a 4-finger device alternates `a, b, a, b, a` above the continuous
   VSS rail, PR #405's alternating-edge strip straps cannot draw it in planar
   Metal1. This is a geometric fact about the single device and holds
   independently of the two graph bounds below.
2. **Contiguous-gate-group channel lower bound (modeled).** Exact `2^9` subset
   DP over all `9! = 362,880` orderings of the nine gate groups (`A0..A3`,
   `S0`, `S0_b`, `S1`, `S1_b`, `X_i`) shows that every ordering has at least
   **6** simultaneous multi-device diffusion nets (`X_i`, `n1..n11`) — and
   **8** when driven gate nets (`S0_b`, `S1_b`) are included — crossing a
   single inter-group cut, vs `channel_tracks = 1`. This bounds the generator's
   one-global-track policy, not other routing strategies.
3. **Arbitrary device-ordering bound (modeled).** Exact `2^15` subset DP over
   all 16 finger-matched N/P pairings × all `15!` arbitrary device orderings
   (split gates, poly bridges, optimal track sharing, local adjacent-device
   NMOS straps and PMOS internal nets `n9..n11` omitted) gives a minimum of
   **4** simultaneous channel tracks across a vertical cut (`> 1`). The
   strict-crossing count (nets with terminals on both sides of a device
   block, NMOS subgraph only) gives a minimum of **3**. The census does *not*
   model block height or gate-pad location, so the strict-crossing count is
   not compared against a physical clearance. The `820 nm` channel
   (`1090..1910`) is the figure at the tallest NMOS device and is not an
   upper bound at every block: at the fixture's `A0` block, NMOS diffusion
   ends at `905 nm` and PMOS starts at `1910 nm`, giving `1005 nm` of local
   channel; with the gate-pad Metal1 at `1610..1770 nm`, two `160 nm` wires
   at `910..1070` and `1250..1410 nm` leave `180 nm` between them and
   `200 nm` to the pad (all on the 5 nm grid). Also, the generator places one
   pad per contiguous gate group, so an unrelated device counted by the
   test can have its group's pad elsewhere.

**What is established:** the generator refuses `s5l_mux4_1` on the 3360 nm,
one-track row with the three measured refusals in the table above, and
bounds 2 and 3 show the one-global-track policy cannot be rescued by
reordering. **What is not established:** that no Metal1-only routing (for
example a multi-track local router using the clearance above) could place
it. Showing that would require demonstrating the available clearance at the
same blocks where the bound forces crossings. `s5l_mux4_1` therefore stays
blocked under the current generator policy, as issue #385's fallback accepts;
unblocking it needs a different routing policy, a Metal2 layer (a `spec/`
decision record, outside issue #385) or a different netlist decomposition.
Existing placed layouts, the four placed folded-stack cells, committed GDS and
all rule values stay unchanged.

#### `s5l_mux4_1` placed from a mux-tree netlist, maze-routed (issue #496)

**Later record for the section above**, which stays as measured at its own
settings. `layout/mux4/config.json` places `s5l_mux4_1`: Metal1 only, 3360 nm
row, 420 nm routing grid, 840 nm gate pitch, 16.8 um wide. `klt drc` reports 0
violations on the curated `sg13cmos5l` deck and on `sg13cmos5l_maximal.drc`, and
`klt lvs` reports `match`. It takes two changes, both opt-in:

* `topology: mux_tree` (`design/README.md`) draws the function as three
  inverting 2:1 stages of one-unit devices. That is a weaker output stage than
  the compound gate's, and it has not been simulated.
* the cell key `stage_order` selects the maze-routed plan (`layout/maze.py`)
  instead of the pattern plans. It lists the stages by output net, left to
  right, as `OUT`, `OUT!` (mirrored), or either followed by `:g1,g2,...` to fix
  the stage's gate order. Each stage is one diffusion chain per strip, and all
  signal Metal1 is routed at once, over the channel and over the diffusion.
  The plan does not read `channel_tracks`.

#### Folded devices and mixed finger widths in the maze plan (issue #531)

A device of `F` fingers is `F` gate columns, each drawn at its finger width, so
one strip may step in height. A column may gate one strip only, where the two
strips' finger counts differ: the other strip's diffusion runs on under it
without poly, or has ended. In a `:g1,g2,...` gate order a folded device's net
is listed once per column. Two cell keys control the plan:

* `stage_order`, as above.
* `endcap_landing` (default `false`): a routed contact's Metal1 is only as tall
  as the contact, or a wire if wider, and `contact + 2 * m1_enc_cont_nm` wide,
  so the enclosure is on two opposite sides, as `M1.c1` asks, not on four.

`folded/config.json` places `nor2_1`, `a21oi_1` and `o21ai_1` this way
([`folded/RECORD.md`](folded/RECORD.md)). `ROADMAP.md` carries the 23-cell
census.

The evidence, the netlist diff, the measured track use and what is not
established are in [`mux4/RECORD.md`](mux4/RECORD.md).

#### What blocks buf, folded nand2 and folded nor2 on a 3360 nm row (issues #171, #256, #257, #347)

Originally measured on `bed801e` with one-cell configs; reconciled on
`37806bd` after #256 (PR #341, rescoped by operator ruling to `fx_buf_1`) and
#257 (PR #265) closed, and updated for #347 (`fx_buf_4`). The seven consumer
shapes are the committed fixture `layout/tests/fixtures/t1_row3360.json`
(3360 nm row, 420 nm pitch, margins 350/330, 740/1120 nm unit widths,
1000/1200 nm finger maxima, 5 nm grid, 440 nm rails);
`test_gen_layouts.py::T1Fixture` pins each outcome.

With the #349 pairing retry and #347 shared track heights, **5 of the 9
cells place** at one channel track (`fx_buf_1`, `fx_buf_2`, `fx_buf_4`,
`demo_buf_2`, `demo_and2_1`). The other four exit 3 with their original
diagnostic and zero partial GDS. They are the cells named by row 0004-R1 of
[`spec/0004-second-intra-cell-routing-layer.md`](../spec/0004-second-intra-cell-routing-layer.md)
(decided in #348, closed). The record carries its own status. Drawing these
cells under that row is the implementing issue filed after the record's
ratification.

**Re-measured 2026-12-19 (issue #384): 9 of the 9 cells place** at one
channel track. The four folded shapes place on Metal1 alone by the
single-stage two-input construction, the one row 0004-R1 names as unmeasured
for them, so no cell is drawn on a second layer
([section](#single-stage-two-input-stacks-on-the-sg13cmos5l-row-issue-384);
their catalog counterparts `s5l_nand2_1/2` and `s5l_nor2_1/2` carry the
committed DRC and LVS evidence, clean and matched). They also place at two
and three tracks, on taller rows and at the 1260 nm pitch. The table keeps,
for these four, the refusals the channel-track router alone still gives
them, now read with the strap constructions switched off
(`FoldedSeriesInterleave`): they are the record's evidence for the crossing,
no longer the cells' outcome.
`fx_buf_1` places at `channel_tracks` 1, 2 and 3 (byte-identical across all
three and across two independent CLI runs: 3834 bytes,
`sha256:51363191ac173da205a2d5b74b0009548b78c6e6ca48e8636f897e96192bb9d1`),
passes `klt drc --deck sg13g2` (`clean`, 0 violations across 30 checked rules)
and `layout/run_lvs.py` (`match`, `power_connectivity=unchecked`, 0 errors) on
`klt 0.9.3.dev7280+ga18a99b6fc17` / KLayout `0.30.13` (reproducing PR #341's
`0.9.3.dev7058+g23c034c74a71` record on identical bytes), and puts all four
external pins (`A`, `X`, `VSS`, `VDD`) on the 420 nm routing grid.
`fx_buf_4` places at `channel_tracks` 1, 2 and 3 (byte-identical across all
three and across two independent CLI runs: 6970 bytes,
`sha256:4b5d754c8c2f60f5ddded2b3dcaf93f88ba34827beb308fcac4a2750580da388`),
measures 4620 × 3360 nm (11 × 420 nm pitches, one PMOS diffusion break between
stages, NMOS continuous), passes `klt drc --deck sg13g2` (`clean`, 0 violations
across 30 checked rules) and `layout/run_lvs.py` (`match`,
`power_connectivity=unchecked`, `body_verification=verified`, 0 errors, 5/5
nets and 4/4 devices matched) on `klt 0.9.3.dev7280+ga18a99b6fc17` / KLayout
`0.30.13`, and puts all four external pins (`A` at `(840, 1680)`, `X` at
`(2940, 840)`, `VSS` at `(420, 0)`, `VDD` at `(420, 3360)`) on the 420 nm
routing grid. The four committed GDS (`layout/gds/*.gds`) and recorded controls
(`layout/drc/controls/*.gds`, `layout/erc/controls/*.gds`) stay byte-identical
under `--check`.

| cell | `channel_tracks` 1 | 2 and 3 | routing result |
|---|---|---|---|
| `fx_buf_1` | **places** (DRC clean, LVS match) | **places** (identical GDS) | placed (#256): direct vertical join on `X`, on-track driven pad on `X_i`, straddling poly pads, outer-column bar offsets |
| `fx_buf_2` | **places**, 8 pitches | identical GDS | attempt 3, one gap (#349) |
| `demo_buf_2` | **places**, 8 pitches | places, 8 pitches | attempt 3, one gap (#349) |
| `demo_and2_1` | **places**, 8 pitches | identical GDS | attempt 9, one gap (#349) |
| `fx_buf_4` | **places** (DRC clean, LVS match) | **places** (identical GDS) | placed (#347): shared horizontal track height (`y = 1230..1390`, `X_i` on `x = 180..2660`, `X` on `x = 2860..3860`, 200 nm gap vs 180 nm minimum) over a 1-break strip pairing (4620 × 3360 nm) |
| `fx_nand2_1`, `fx_nand2_2` | **places** (as `s5l_nand2_1`, `s5l_nand2_2`: 9 and 13 pitches, DRC clean, LVS match), since #384; router alone: `nets ['Y', 'n1'] need 2 channel tracks, config allows 1` | **places** (identical GDS); router alone: `Metal1 of Y overlaps n1` | placed (#384): the single-stage two-input stack, the pin's series nodes and the junction on alternating contact rows of the NMOS strip across the break, the PMOS strip's pin nodes on the pin's one run at pad height. Named by row 0004-R1 of [spec/0004](../spec/0004-second-intra-cell-routing-layer.md) (#348, closed) and drawn on Metal1 alone; the crossing stands as the channel-track router's limit (below) |
| `fx_nor2_1`, `fx_nor2_2` | **places** (as `s5l_nor2_1`, `s5l_nor2_2`: 9 and 13 pitches, DRC clean, LVS match), since #384; router alone: `nets ['Y', 'n1'] need 2 channel tracks, config allows 1` | **places** (identical GDS); router alone: `no Metal1-clean spot for the gate contact of A on a grid point` | placed (#384): the mirror, PMOS stack over NMOS parallel devices, the run on the floor track. Same row and record; the gate-contact limit stands as the channel-track router's (below) |

The three new routes each have three finger columns, two pitches for the cell
edges, and a 1260 nm break gap. At 420 nm pitch this gives 3360 nm total.
Two independent one-track CLI generations produced the following streams.
`layout/run_lvs.py` used each cell's generated reference netlist.

| Cell | GDS SHA-256 | LVS | SG13G2 DRC |
|---|---|---|---|
| `fx_buf_2` | `f4a3c6bd739ac80d781785af1911fe8ca1e6067d944c1ee1fd4b1da1d33a9407` | match | clean |
| `demo_buf_2` | `ef6022d149e344df7c808b3763464054807bbd16d44419838c62fdde884fd451` | match | clean |
| `demo_and2_1` | `d007fb4d3315ebc50989969a566a16960eb73c80a982a99fbda23d30843e8495` | match | clean |

On `klt 0.9.3.dev7280+ga18a99b6fc17` with KLayout `0.30.13`, each LVS
report had zero errors and `power_connectivity=unchecked`. The curated
`sg13g2` deck checked 30 rules per stream with zero violations. The distinct
two-track `demo_buf_2` stream (also used at three tracks) passed both checks.
Two synthetic regressions also matched LVS and passed the same 30 DRC rules
after retrying. These were the 4200 nm `DrivenGateRoute` buffer at 420 nm
pitch and the `fx_buf_1` variant with 210 nm Metal1 width.

The 13-cell demo census uses `DESIGN_CELLS` from `design/example_config.json`
and the process and one-track layout from `layout/example_config.json`.
The median of three elapsed times on the same host was **2.173 s before**
(`5f2f8f7`, 3 placed) and **2.039 s after** (5 placed), alternating revisions
and timing one `generate(one_cell_cfg(cell))` call per cell after imports.
`demo_inv_1`, `demo_inv_2` and `demo_nand2_1` kept their baseline bytes.
Six cells still hit the 250 nm contact floor (`demo_nor2_1`, `demo_a21o_2`,
`demo_a21oi_1`, `demo_xor2_1`, `demo_xnor2_1`, `demo_mux2i_1`).
`demo_nand4_1` still needs four tracks. `demo_mux2_1` reported a 550 nm
n-well opening against the 620 nm minimum when this was recorded; the n-well
is bridged since issue #387 and its next limit is the poly bridge (`gate net S drives adjacent devices whose NMOS and PMOS finger counts differ`).

Findings, in the order the issue asked for:

* **Tracks per net over the full width is not the binding limit.** A direct
  vertical join for aligned single-column non-driven nets (`X` in `fx_buf_1`,
  `fx_buf_2`, `demo_buf_2`, `demo_and2_1`) frees the single channel track for
  `X_i` without breaking one-track routing, and sharing one horizontal track
  height between disjoint spans (`X_i` and `X` in `fx_buf_4`) places the
  four-finger output stage on one track as well.
* **The one-, two- and four-finger buffers place.** In
  `fx_buf_1`, both stages are single-finger (`X_i -[A]- VSS -[X_i]- X`), so
  both `X_i` (left) and `X` (right) sit on outer node columns. Joining `X`
  vertically, straddling both poly pads symmetrically off-centre (`600` and
  `1080` nm, splitting the 60 nm `poly_space_nm` shortfall across the 420 nm
  pitch), placing `X_i`'s driven pad directly on its track (`y = 1230..1390`),
  and jogging the two outer vertical Metal1 bars outward into the cell margins
  (`180..340` and `1340..1500` nm, 180 nm clear of the cell edges) leaves room
  for `A` to bridge to the `x = 840` routing grid column (`(840, 1680)`). For
  folded two-finger output stages (`fx_buf_2`, `demo_buf_2`), stage-2 has
  even fingers whose output node `X` sits *between* its gate columns on an
  interior node (`VSS X VSS`), so `X` cannot jog into an outer margin: a pad
  beside `X` leaves 75 nm to `X`'s bar (rule `m1_space_nm` 180), and routing
  `X_i` around `X` exceeds the 720 nm usable Metal1 channel height on the
  preferred pairing. A one-gap pairing clears that obstruction for the two
  drive-2 buffers (#349). In `fx_buf_4` (#347), the same bounded retry, run
  with shared track heights after the dedicated-track pass refuses, finds a
  1-break pairing (one PMOS break between stages, NMOS continuous,
  4620 × 3360 nm) that separates `X_i` (`x = 180..2660`) and `X`
  (`x = 2860..3860`, joining both interior output columns at `x = 2940` and
  `3780`) on one shared horizontal track height (`y = 1230..1390`) with a
  200 nm edge gap (rule `m1_space_nm` 180); `X_i`'s driven gate contact lands
  directly on the track at `x = 2500..2660`, its outer left PMOS bar jogs to
  `180..340`, and `A` bridges to `(840, 1680)` (6 of 32 pairings place when
  forced individually; the other 26 refuse at the driven-gate riser).
* **Folded nand2/nor2: `n1` encloses `Y`.** Two fingers per series device put
  `n1` on three nodes of one strip with the output `Y` (or a rail) between
  them: `n1 Y n1 VSS n1`. Joining the `n1` nodes in Metal1 takes a track over
  `Y`'s node, and `Y` must still climb from that node to the other strip
  through the same span, so `Y` crosses `n1`'s track on any row order. The
  fingers of the two series devices cannot be interleaved in this model (a
  device's fingers are adjacent columns), and an interleaved order leaves `n1` as
  two diffusion islands that only Metal1 can join, so it meets the same
  crossing (not measured with `klt lvs`).
  The `n1`-skip the issue suggested needs adjacent fingers to share the
  diffusion, which only a one-finger-per-device stack does.
  **Re-measured 2026-11-24 (issue #257), after the diffusion break (#169)
  merged: the break does not lift these rows.** The binding arrangement is
  not the three-nodes-on-one-strip count but the fold itself: a folded
  series device alternates its two terminals on successive boundaries
  (`l r l ...`), so `n1` and `Y` interleave *inside the series device's own
  columns*, and a break lands between devices, where neither net is. Break
  pairings do drop `n1` to two islands -- and still cross: whichever net
  takes the upper channel track, the other's far-side stubs cross its band
  inside that span. Measured by exhausting the model's own pairing search
  (`_pairings`: every ordering, orientation and break position) crossed with
  both track assignments (the second reached by renaming `n1` ahead of `Y`;
  neither net is a gate, so the alphabetical track order is the only
  difference), with `layout_cell` as the oracle.
  `test_gen_layouts.py::FoldedSeriesInterleave` checks 32 pairings per track
  order at the fixture geometry (420 nm pitch, 3360 nm row). With either
  `channel_tracks` setting (2 or 3), all 64 candidates per cell fail placement
  (exit 3). For each nand2, 8 report `Metal1 of Y overlaps n1` in the
  original order and 8 report `Metal1 of An overlaps Y` in the reversed
  order. The other 24 pairings in each order fail at the gate contact, as
  do all 32 per order for each nor2. At a synthetic 1260 nm pitch the
  300 nm gate pads fit beside the stripes, and all 32 pairings in each
  order reach the Metal1 crossing for all four cells. Taller rows
  (4200 and 4620 nm) also leave all four cells unplaced.
* **Interleaved fingers (#348), measured 2026-12-10 on the 3360 nm / 420 nm
  fixture, `fx_nand2_1` and `fx_nor2_1`, `channel_tracks` 2.** Operator ruling
  r27 chose to test interleaved fingers inside the Metal1-only rule. The
  experiment splits each folded device into single-finger devices, so the
  pairing search orders the fingers of the two series devices freely, with
  `layout_cell` as the oracle (`FoldedSeriesFingerInterleave`). (1) As the generator stands
  (re-measured after #386's poly bridge for side-by-side same-gate devices),
  of 24576 pairings per cell 16384 are refused: `gate net A drives the
  columns of devices that are not adjacent in the gate order` (interleaving
  puts one gate net on non-adjacent columns; poly cannot cross the other
  net's poly and Metal1 needs tracks the channel does not have). The other 8192 keep a gate's
  fingers adjacent, are bridged, and none place: nand2 1632 at the gate
  contact, 6560 on `Metal1 of Y overlaps n1`; nor2 6080 at the gate contact,
  2112 on the crossing. (2) As an optimistic bound, each finger gets its
  own gate net (a free gate join), searched exhaustively (up to 3 diffusion
  breaks, the generator's whole space: 6144 pairings per cell, fewer than
  (1)'s 24576 because one gate net per finger removes the factor of 4 in
  which physical finger takes which column, while admitting more column
  orderings, 24 instead of 6): none place.
  nand2: 1488 die at the gate contact, 4656 on `Metal1 of Y overlaps n1`;
  nor2: 6072 at the gate contact, 72 on `Metal1 of Y overlaps n1`. So
  interleaving alone does not place the two cells measured (`fx_nand2_1`,
  `fx_nor2_1`); it would also need a gate-join route
  and gate contacts outside the channel. Not measured: `klt lvs`/`klt drc`
  (nothing placed to check), and the `_2` drive strengths `fx_nand2_2`,
  `fx_nor2_2` (no conclusion is drawn for them). #348 chose between that
  model change and a second routing layer (`second-layer`, 2026-12-10) and
  is closed by the decision record (a `spec/` record, below).
* **What would place them** (each is a change to the model, not a tuning):
  interleaved fingers with a net-aware LVS reference, gate contacts outside
  the channel (untested at 420 nm pitch), or a second routing layer (outside
  the ratified Metal1-only rows; a spec decision record), recorded as row
  0004-R1 of
  [`spec/0004-second-intra-cell-routing-layer.md`](../spec/0004-second-intra-cell-routing-layer.md)
  (see the record for its status; no cell is drawn on a second layer).
  The 1260 nm pad-clearance experiment above still reached the Metal1 crossing.
  The diffusion break (#169,
  merged) is measured off this list for nand2/nor2: it cannot land inside a
  device. Closed #171 prerequisites: #256 (placed `fx_buf_1` via PR #341),
  #257 (folded series-stack re-measurement via PR #265), #349 (bounded
  pairing retry) and #347 (placed `fx_buf_4` via shared horizontal track
  height over that retry) and #348 (the second-layer decision, closed by
  `spec/0004`). No open issue owns the remaining unplaced cells
  (`fx_nand2_1`, `fx_nand2_2`, `fx_nor2_1`, `fx_nor2_2`). Drawing them
  under row 0004-R1 is the implementing issue, filed after the record's
  ratification (see the record for its status and that issue's
  requirements).
* **What places them (measured 2026-12-19, issue #384).** The alternating-edge
  Metal1 straps of the four-input path, generalised to the two-device chain
  with folded parallel devices -- the one construction the record names as
  unmeasured, and tried there before the second layer its row permits only
  where Metal1 alone does not place a cell. All four place on Metal1 alone
  at the fixture geometry, and none is drawn on a second layer. The
  previous bullet's list of unplaced cells is therefore empty.
  [`Single-stage two-input stacks on the SG13CMOS5L row`](#single-stage-two-input-stacks-on-the-sg13cmos5l-row-issue-384)
  has the drawings, the committed DRC and LVS of the catalog counterparts,
  and the interleave counts re-measured with the strap constructions off and
  on. The limits above stand as statements about the channel-track router.

### Pin placement on the routing grid (issue #225)

Spec row 4 wants every pin on a grid point of `gate_pitch_nm`, origin at the
cell origin. The diffusion nodes sit on the grid columns (`x = (j + 1) * pitch`)
and the gates a half pitch between them, which is why a cell is `(columns + 2)`
pitches wide: with the nodes at half pitch, no Metal1 that reaches a grid column
can stay `m1_space_nm` clear of the output riser. Rail labels sit on the first
node column; an output label is the grid point deepest inside its net's Metal1;
an input gate's pad is joined by a bridge to a vertical bar on the node column
beside it, long enough to hold a grid y of the channel. The bridge covers the
whole contact and is at least `m1_width_nm` high. The bar is `m1_width_nm`
wide and overlaps the full bridge height. If the bar cannot clear neighbouring
metal, standard placement can use a compact pad with the label at its centre.
The multi-stage fallback tries both adjacent grid columns and reports a
placement error if neither admits the full-width input route. Internal driven
gates keep their label at the pad centre. `PinOnGrid` checks the shipped pins.
A `(columns + 1)`-wide cell from before this change cannot be reproduced.

**Re-recorded 2026-11-23 (issue #225)**, superseding the earlier records of the
same files because the layouts are different GDS: the four `layout/gds/*.gds`,
their `layout/drc/*.json` (still `clean`, 0 violations) and `layout/lvs/*.json`
(still `match`), the four notch controls in `layout/drc/controls/` (regenerated
and re-run; each keeps its outcome: the two admits `clean`, the two refusals
one violation each), `manifests/envelopes/item2.analog.attest.json` (re-attested)
and its manifest pin and `manifests/signoff-report.*`. The reports were
recorded on klt `0.9.3.dev4174+g85b21713e8c0` (KLayout 0.30.12), newer than the
previous set's `0.9.2.dev1022+g2a9c52b27ce7`, so their provenance and the
deck's `content_hash` differ for that reason as well as for the new GDS.

### Unequal finger counts (issue #170)

With the #170 fallback applied to `bea79f8`, all ten cells that previously
failed on the common finger count reach the channel router. Each config allows
one track. The demo row uses the historical `design/example_config.json` at
`39fa6d1` with the layout and process from `layout/example_config.json`.
The consumer rows use `2AMLogic/sg13cmos5l-stdcells` at `d91a3a3`, one cell
from `design/cells.json` per run, with `psd_space_nm=310` and
`nwell_space_nm=620` added to its layout rules.

| Cell | Unequal NMOS / PMOS counts × finger width (nm) | Tracks required |
|---|---|---|
| `demo_nor4_1` | 1 × 500 / 4 × 800 | 4 |
| `s5l_nor3_1` | 1 × 740 / 3 × 1120 | 3 |
| `s5l_nor3_2` | 2 × 740 / 6 × 1120 | 3 |
| `s5l_or3_1`, `s5l_or3_2` | 1 × 740 / 3 × 1120 | 4 (`X`, `n1`, `n2`, `X_i`) |
| `s5l_nand3_1` | 3 × 740 / 1 × 1120 | 3 |
| `s5l_and3_1`, `s5l_and3_2`, `s5l_nand3b_1` | 3 × 740 / 1 × 1120 | 4 |
| `s5l_a221oi_1` | 2 × 740 (1 × 740 on C1) / 3 × 1120 | 5 |

The four committed GDS files are byte-identical to `main` under `--check`.
The fixtures in `layout/tests/test_gen_layouts.py::UnequalFingerCounts` use
a 5 nm grid. The 740/2430 nm and 2100/1120 nm inverters exercise 1:3 and
3:1 counts. The 745/1760 nm and 1700/1125 nm inverters exercise contact
centering when one diffusion height is an odd number of grid steps. Contact
edges stay inside their enclosure on whole grid steps, with ties rounded
toward the lower edge. The drive-2 buffer (500/2430 nm units, 550 nm pitch,
4200 nm row, two tracks) exercises a stopped stripe beside a diffusion step
and a gate driven from diffusion. Two drive-1 fixtures use a 4200 nm row
and one track. The series node occupies one NMOS island in the NAND2
(365/2430 nm units, 420 nm pitch) and one PMOS island in the NOR2
(2430/370 nm units, 550 nm pitch). Only the output needs a channel track.

All seven fixtures passed SG13G2 DRC with zero violations and matched their
generated netlists in LVS using KLayout 0.30.13 with each of the following
klayout-tools revisions.

| klayout-tools revision | DRC | LVS |
|---|---|---|
| `068b0c1da0e8` (superseded bootstrap hint, #378) | `klt drc --deck sg13g2` | Runner request passed to `klt lvs - --format json` (stdout on this revision) |
| `368d3dedaf37` | `klt drc --deck sg13g2` | `python3 layout/run_lvs.py` |

### Well and substrate taps

Every cell gets two tap bands, generated from the config like everything else
(issue #73). Each is one contact tall plus the diffusion enclosure on either
side (`cont_nm + 2 * activ_enc_cont_nm`), spans the device diffusion's x-range,
and carries one contact per node column plus a Metal1 patch merged with its
rail:

* the **substrate tap** below the NMOS strip ties the p-substrate to VSS:
  `activ` + `psd` (the deck's substrate tie is `activ & psd`);
* the **well tap** above the PMOS strip ties the n-well to VDD: `activ` + `nsd`
  (the deck's well tie is `activ & nsd`), and the n-well's top edge moves up to
  `tap top + nwell_enc_nactiv_nm` to enclose it.

Each band is pushed as close to its rail as the diffusion space
(`activ_space_nm`) and the field-poly clearance (`poly_to_activ_nm`) allow. On
all four cells the **poly**, not the diffusion, is what binds on the VSS side --
the endcap below the NMOS strip on a single-finger cell, and the lower finger
bridge on a folded one, which pushes the band 20 nm further down and off the
rail centre (hence the Metal1 patch). A tap implant abuts the device implant of
the opposite type instead of overlapping it. The generator checks the band it
computed against every shape it actually drew and exits `3` naming the conflict
rather than shrinking a clearance.

Sequential cells, multi-row cells, dedicated tap cells, and Metal2 routing are
out of scope for this slice. The generator never relaxes a rule to place a cell;
`channel_tracks` and every `rules` value carried over from the first slice are
unchanged, and `test_gen_layouts.py::MultiFinger::test_no_rule_value_loosened`
asserts the whole `rules` dict by exact equality, so a relaxation cannot pass
unnoticed.

### Pinning from a sibling

A sibling port (e.g. `2AMLogic/sg13cmos5l-stdcells`) pins this repo's generator in
its `reuse.lock.json` by this repo's commit plus the sha256 of
`layout/gen_layouts.py` and `design/gen_netlists.py`, supplies its own config (its
`process`, `layout.layers`, `layout.rules`, geometry), and runs `--check` in CI. It
needs no change to this code; `layout/tests/test_gen_layouts.py::FakeProcess` shows a
second process config producing different output with the same engine.

### Recorded DRC evidence

**Which deck a "DRC clean" claim names here.** Every "clean" in this section
and in `STATUS.md`, for the four shipped cells and for the folded-stack
directory, is the curated `klt drc --deck sg13g2` (or `sg13cmos5l`) deck. On
the IHP PDK's own `sg13g2_maximal.drc` those four cells are **not** clean: the
deck reports `Cnt.f`, `M1.c1`, `pSD.i`, `pSD.j` and `M1.d` on each of them, the
five rules the curated deck lists in `coverage.unmodeled_rules` (reports:
`pilot/drc/shipped/` for the three inverters, the pilot report's negative
control for `nand2_1`). For the folded-stack directory the maximal-deck result
is a supplementary run, not a record. Spec 0005
(proposed, issue #494) would amend row 7 to require both decks; until it is
ratified the shipped cells stay as they are. One pilot cell is clean on both:
see [Pilot on the maximal deck](#pilot-on-the-maximal-deck-issue-494).

`layout/drc/*.json` are `klt drc --deck sg13g2 --format json` reports (curated
deck) for `sg13g2_inv_1`, `sg13g2_inv_2`, `sg13g2_inv_4` and `sg13g2_nand2_1`
generated from `example_config.json`: 0 violations on each. `inv_2` and `inv_4`
are the multi-finger cells (2 and 4 columns).

**These four reports were re-recorded on 2026-11-14** (issue #73), superseding
the 2026-11-07 set, because the tapped layouts are different GDS: the earlier
reports hash layouts with no well or substrate tap and so cannot speak for the
streams now committed. All four were run together on klt
`0.9.2.dev1022+g2a9c52b27ce7` / klayout `0.30.13`, so the split provenance of
the previous set (two reports on klt `0.9.0.dev1379` / klayout `0.30.12`) is
gone; they still carry `klayout_version_mismatch: true`. The deck now models 63
rules, one more than it did for the superseded set (`cont.ongrid.1`, added
upstream; none removed) -- re-running the *unmodified* committed GDS on the
current klt was still clean before the taps were drawn, so nothing in this
re-record is inherited from the version bump.

Those are results against the rules the curated deck models, not a sign-off. The
reports list `coverage.rules_checked` (29 of the deck's 63 rules bite on these
streams; 34 are skipped for layers these cells do not draw). The deck does not
enforce e.g. contact-to-gate spacing or the latch-up and pad rules, so
`coverage.unmodeled_rules` -- `LU.a`, `LU.c`, `LU.c1`, `LU.d`, `LU.d1`,
`Pad.a1`, `Pad.aR`, `Pad.bR`, `Pad.d`, `Pad.d1R`, `Pad.dR`, `Pad.gR`, `Pad.jR`,
`Pad.kR` in every report -- stay unchecked. In particular the latch-up rules are
unmodeled, so these reports do **not** grade tap density or well-tie distance;
what they do check about the new taps is
`nwell.enclosing.nactiv.1` (in `rules_checked` on every report). Note that 0
violations alone never proved a tap exists: the superseded tapless reports were
also clean with that same rule listed as checked, its derived layer simply
empty. The discriminating evidence is the LVS report's
`body_verification.status`, below. The example rule values are this repo's draft
SG13G2 geometry, not ratified spec rows (issue #1).

Multi-input cells with fingers (`nand2_2`, `buf_2`, ...) are not in the config: with
`channel_tracks: 1` they exit `3` (see above), so the second multi-finger cell
is the 4-finger inverter, not a multi-input cell.

**`sg13g2_inv_1` was re-run on 2026-12-10 against the deck klt `0.10.1.dev1514`
ships (issue #392), as a new report beside the four above, which are not
edited.** `layout/drc/sg13g2_inv_1.20261210-8def458.json` supersedes
`layout/drc/sg13g2_inv_1.json` as the T1 #3 analog citation. The GDS is the
same bytes (sha256 `e5942af4...`, both reports' `provenance.input.content_hash`);
what moved is the deck. Measured on `8def458` under klt
`0.10.1.dev1514+g361873286a7c` (git `361873286a7c5a8ec7183f1d12c1d4889cc74969`,
the build `pins.tools.klt` has named since PR #388 landed, run from a
throwaway `uvx` environment): `klt drc --check layout/drc/sg13g2_inv_1.json`
exits `3` on the deck row alone -- recorded `sha256:e5459fe9...`, running
`sha256:715dfae1...` -- and `klt signoff --manifest` rendered the item `[MET]`
with a `deck_drift: stale` line under it. The drift predates the pin roll: the
four reports above were taken on klt `0.9.3.dev4174`, and the sign-off report
committed on `8def458` was rendered by klt `0.10.1.dev692`, a build that
performs no deck-drift check.

The re-run is the `klt drc` command at the top of this file, on the unmodified
committed GDS, KLayout `0.30.14` (`klayout_version_mismatch: false`): `clean`,
0 violations, exit 0. `klt drc --check` passes on the new report in cheap mode
and in full mode (`--rerun`, `drift: []`). No rule was selected with `--rules`
and no waiver was applied.

`klt deck diff` between the two decks (a `klt deck rules --deck sg13g2` report
saved from each build) reports the enforced rule table unchanged -- 68 rules,
none added, removed or re-thresholded -- plus 32 unmodeled rules newly declared
(`M1` .. `M5`, `V1` .. `V4`), which is why the deck hash moved. The coverage
block agrees: `rules_checked` 30 and `rules_skipped` 38 are the same ids as the
superseded report's and `deck_scope` is 25 on both; `unmodeled_rules` grew
14 -> 46 and `unchecked_rules` 1 -> 5 (`NW.b1`, plus `pSD.c`, `pSD.c1`,
`pSD.d`, `pSD.d1`). So this is the same verdict under the same enforced rules,
now on the deck the current build ships, with the deck's fuller disclosure of
what it does not check. It is still the curated deck and still not a released
one (`provenance.deck.released: false`), so the two paragraphs above on what a
clean verdict here does and does not mean apply unchanged.

`manifests/signoff-report.{json,txt}` were regenerated with the same build:
the T1 #3 analog citation reads `deck_drift.state: "current"` and
`input_verified: true`, the text report prints no `deck_drift` line for it, and
the tally is unchanged at **T1 19/22**. No new report was recorded for
`inv_2`, `inv_4` or `nand2_1`: their reports keep deck `sha256:e5459fe9...`,
none of them is cited for T1 item 3 (the citation names `sg13g2_inv_1` only),
and `klt drc --check` on each exits `3` on the deck row alone under klt
`0.10.1.dev1514`.

**`sg13g2_inv_1` was re-run again on 2026-12-15 on the deck klt `0.10.4.dev57`
ships (issue #415), as the dated record
`layout/drc/records/20261215-247f00a/`, which is not an edit of anything
above.** `sg13g2_inv_1.json` there supersedes
`layout/drc/sg13g2_inv_1.20261210-8def458.json` as the T1 #3 analog citation
because the item 9 pin had to move to that build and, since #393, a cited
layout report must be the pinned build's on the deck it ships. Same GDS bytes
(`e5942af4...`), same verdict: `clean`, 0 violations, exit 0, on the same
`klt drc` command, KLayout `0.30.14`, from a throwaway venv on the clean tree
of `247f00a`. `klt deck diff` against the #392 report's deck reports `no
differences` (68 enforced rules, 46 unmodeled, on both sides); the hash
moved (`sha256:715dfae1...` -> `sha256:bcfa8067...`) on what the rule table
does not show, and the one coverage change is `unchecked_rules` 5 -> 7
(`+Cnt.g1`, `+Cnt.g2`). The record's `RECORD.md` quotes the pre-run drift
and the deck comparison. `klt drc --check` passes on the new report in cheap
mode and in full mode; `layout/tests/test_run_lvs.py::CitedRecord` now binds
this report to the pinned build and to the item 3 citation.

### Pilot on the maximal deck (issue #494)

**One cell, `sg13g2_nand2_1`, is clean on both decks**: the curated `sg13g2`
deck every other report in this file names, and the IHP PDK's own
`sg13g2_maximal.drc`. It is drawn by `layout/gen_layouts.py` from
`layout/pilot/config.json`; nothing is hand-edited, and nothing under
`layout/gds/`, `layout/drc/` or `layout/lvs/` moved: `./check-ci.sh layouts`
is unchanged and fresh, and `layout/tests/test_gen_layouts.py::
MaximalDeckPilot` runs the pilot's own `--check` in the CI tests stage. The
operator
ruling of 2026-12-23 on #494 (`target-maximal`) asked for a decision record
and one such cell before any mass regeneration; the record is
`spec/0005-maximal-drc-deck.md` (`RATIFIED (0005-R1); 0005-R2 proposed`) and
the measurements are in
`layout/pilot/RECORD.md`. Measured 2026-12-24 on klt
`0.10.11.dev1089+g2f405e20e83a`:

| Check | Command, from the repository root | Result |
|---|---|---|
| Curated deck | `klt drc layout/pilot/gds/sg13g2_nand2_1.gds --deck sg13g2 --top sg13g2_nand2_1 --format json -o layout/pilot/drc/sg13g2_nand2_1.json` | `status: clean`, `violation_count: 0`; 30 rules checked, 239 unmodelled, the five below among them |
| Maximal deck | `klt drc layout/pilot/drc/sg13g2_nand2_1.maximal.request.json --format json` | `status: clean`, `violation_count: 0`; 272 rule categories, the exact set asserted; KLayout `0.30.12` |
| LVS | `python3 layout/run_lvs.py --config layout/pilot/config.json --out layout/pilot/lvs` | `status: match`, `error_count: 0`; 6 / 6 nets, 4 / 4 devices, 5 / 5 pins |

The maximal-deck run is a committed `klt.drc.request/1` document, so what it
covered is data: `engine: klayout` runs the PDK-native deck through
`klt drc`; `expect_deck_hash` fails the run unless the deck is the bytes
measured here (`sha256:9516612355c2d96aaffd15281727816b52cda43beffbcc54df42488aaac812db`,
the hash the issue's baseline names); `expect_rule_categories_file` names
the deck's 272 category names, so the report covers each one (the names alone
do not show that each rule detects a violation);
`negative_control` runs the same deck on the **shipped**
`layout/gds/sg13g2_nand2_1.gds` first and requires the five rules, which it
reports: 37 violations, `Cnt.f` 20, `M1.c1` 9, `pSD.i` 4, `pSD.j` 2, `M1.d`
2. The control is the proof the deck executed and the measurement of the
shipped cell in the same run. `klt drc --check` passes on both reports in
cheap mode and with `--rerun`. `layout/tests/test_gen_layouts.py::
MaximalDeckPilot` reads them tool-free and hashes each against the bytes it
graded.

#### What the pilot config changes, and why

| Setting | Shipped | Pilot | Rule it serves |
|---|---:|---:|---|
| `gate_pitch_nm` | 420 | 580 | `Cnt.f` needs 510; 580 also lets a gate pad sit between two adjacent gates |
| `routing_grid_nm` | (the pitch) | 420 | rows 2 and 4: every pin label stays on the 0.42 um grid |
| `sd_enc_activ_nm` | 180 | 300 | `pSD.i` (p+ implant enclosure of a PMOS gate) and, through the substrate tap, `pSD.j` |
| `cont_to_poly_nm` | not set | 110 | `Cnt.f` |
| `m1_enc_cont_nm` | not set | 50 | `M1.c1`; every contact landing goes from 160 to 260 nm |
| `m1_min_area_nm2` | not set | 90000 | `M1.d` |
| `nwell_to_edges` | not set | true | not a deck rule: the well reaches both cell edges for row abutment |

**Why 580 nm and not 510.** At the shipped settings with the three rules set
and the pitch left at 420 the generator refuses the cell by name (`gate pitch
420 nm leaves 65 nm ... under cont_to_poly_nm=110 nm`). At 510 nm, the least
pitch that satisfies `Cnt.f`, it still refuses: `no Metal1-clean spot for the
gate contact of A`. The 260 nm landing `M1.c1` asks for leaves 145 nm between
a gate pad and the channel-crossing stub of the next column, where
`m1_space_nm` asks 180. At 580 nm that gap is 180 nm and a pad also clears
the next gate's stripe by 215 nm (`poly_space_nm` 180), so the pads place.
Pitches between 510 and 580 nm were not searched.

**Width.** The cell is 2320 nm wide, against 1680 nm shipped (+38 %), at the
same 3360 nm row height and with the same devices: the pilot's reference
netlist differs from `layout/lvs/netlists/sg13g2_nand2_1.spice` in the header
line that names its config and nowhere else. `pSD.i` and `pSD.j` did not
reach the device widths (1000 nm NMOS, 800 nm PMOS): the tap bands moved off
their rails instead. The substrate tap's band is now y = -270..30 nm (was
-150..150) and the well tap's 3330..3630 nm (was 3210..3510); their implants
reach -570 nm and 3930 nm, and the n-well 3870 nm (was 3750 nm). For a
reference point only, the PDK's own `sg13g2_nand2_1` draws its rails over
x = 0..1.92 um (its GDS, read with KLayout on the host that ran the decks; the
stock library's row height was not read). The shipped cell is 0.875 of that
width and the pilot 1.21. That is one cell's width, not a benchmark: spec 0001
row 10 is still unmeasured, and this is the pressure the ruling expected it
to come under.

**Abutted, this pilot fails** (spec 0005 row 0005-R2, proposed only; the
redraw that passes is [below](#the-abuttable-redraw-issue-529)). Side by
side, its 2320 nm width also puts the copy's pins off the 420 nm grid. `layout/pilot/abut.py` places it against a copy of
itself (side by side, side by side mirrored, and mirrored across each rail), and
every placement reports violations on both decks: the p-implants of side-by-side
cells are 260 nm apart, and across the VSS rail a mirrored tap implant covers the
NFET channel by 170 nm. The shipped cells also fail side by side on the curated
deck (`psd.space.1`), so their `clean` reports are standalone verdicts. Proposed
spec 0005 requires the abutted placements, so the taps must be redrawn before
any regeneration. LVS of abutted cells is not established; ERC, extraction,
Liberty and simulation were not run on the pilot. The other shipped cells were
not drawn at the pilot settings; that is the regeneration step #494 leaves for a
later issue.

### The abuttable redraw (issue #529)

`layout/pilot/abuttable/` holds the same `sg13g2_nand2_1` with its body ties in
a column off the rails (`tap_column_nm` 310, `tap_implant_enc_nm` 30,
`cell_width_step_nm` 420), 2940 nm wide. It reads `clean` on the curated and the
maximal deck alone and in the four abutted placements of spec 0005-R2, and in a
fifth that puts the tie column against its own mirror image; every neighbour
pin stays on the 420 nm grid; LVS reads `match`. The measurements, the choice
against separate tap cells and what is not established are in
`layout/pilot/abuttable/RECORD.md`. No other cell was redrawn, and row 0005-R2
is still proposed.

### The tie column on the inverters and the folded cells (issue #539)

`layout/tie/` holds six more cells with that column: `sg13g2_inv_1`, `inv_2`
and `inv_4` (the pattern plans) and `sg13g2_nor2_1`, `a21oi_1` and `o21ai_1`
(the maze plan, which now takes the three keys; its tie straps are obstacles
of the routing as the rails are). All six read `clean` on both decks alone,
and in seven placements each, 42 total (`layout/pilot/abut.py --set tie`: each against a copy of
itself in the five placements, and side by side with the #529 `nand2_1` in
both orders), every pin on the 420 nm grid, LVS `match`. The column is 320 nm
with a 40 nm implant enclosure here, not the #529 310 / 30: on a 500 nm NMOS
strip the #529 substrate tie's p+ implant is 246400 nm2, under `pSD.k`'s
250000 nm2 (`psd.area.1` on the curated deck), which the generator now
measures through `psd_min_area_nm2`. The widths, the hashes, the coverage and
what is not established are in [`tie/RECORD.md`](tie/RECORD.md). The shipped
cells are not replaced.

### Ten more maze-routed cells (issue #545)

`layout/tie-maze/` holds `nand2_2`, `nand3_1`, `nand4_1`, `nor2_2`, `nor3_1`,
`a22oi_1`, `and2_1`, `or2_1`, `or2_2` and `buf_1` with the column, under the
settings of `layout/tie/` plus `well_tie_min_height_nm`. Nine are clean on both
decks alone, against themselves and beside the seven earlier column cells
(`layout/pilot/abut.py --set tie_maze`); `nor3_1` is not closed. Widths, the
failing rules and what is not established are in
[`tie-maze/RECORD.md`](tie-maze/RECORD.md).

### `nor3_1` closed and every pair abutted (issue #550)

`layout/tie-closure/` holds the redrawn `nor3_1` (`nwell_edge_strip_nm` 800) and
the DRC reports of all 289 ordered pairs of the 17 column cells, composed by
`layout/pilot/abut_sheets.py`. See
[`tie-closure/RECORD.md`](tie-closure/RECORD.md).

### Supply and body-tie ERC on the column cells (issue #557)

`layout/tie-erc/` holds `klt erc` reports for the 17 column cells and one abutted
row of them. Under `layout/erc-spec.json` unchanged all fail on the substrate
strip above the n-well; with the enclosing substrate asserted (`well_boxes`)
all are clean. The assumption, the negative controls and the klt build (not the
pinned one) are in [`tie-erc/RECORD.md`](tie-erc/RECORD.md).

### Offset row abutment of the `add8` masters (issue #571)

`layout/row-setback/` redraws `inv_1`, `nand2_1`, `nor2_1`, `a21oi_1` and
`o21ai_1` with `row_edge_setback_nm` and holds the DRC sweep of all their
ordered pairs at every x offset across both rails
(`layout/row-setback/sweep.py`). `o21ai_1` is 840 nm wider than in `layout/tie/`.
See [`row-setback/RECORD.md`](row-setback/RECORD.md).

Issue #573 redraws the other twelve column cells (`row-setback/rest/`,
`row-setback/a22oi/`), all at their earlier widths, with split series stacks in
`nand3_1` and `nand4_1`, and sweeps all 289 ordered pairs of the 17
(`sweep.py --all`). See [`row-setback/RECORD-all.md`](row-setback/RECORD-all.md).

### Recorded notch and break controls (issues #86, #169)

`layout/drc/controls/` holds the measured counterpart of the height-profile
predicate and of the diffusion break: four stub-forced layouts covering the
predicate's arms (the `opening >= threshold` admit, the `opening <= 0` merged
admit, and the refusal), plus one break-forced layout, each with its
`klt drc --deck sg13g2 --format json` report next to it (and `klt drc --check`
passing against the committed GDS):

* `notch-nmos-p840-admitted` -- an `and2`-shaped row at `gate_pitch_nm` 840
  whose NMOS strip is forced from `[1000, 1000, 500]` to `[1000, 500, 1000]`.
  The predicate admits it (activ opening `840 - 300 = 540 >= 210`; the deck
  models no `nsd` space rule) and the deck agrees: `clean`, 0 violations,
  with `activ.space.1`, `psd.space.1` and `nwell.space.1` all in
  `rules_checked`. This is the row the issue was filed from.
* `notch-pmos-p840-refused` -- the same row with the *PMOS* strip forced to
  `[800, 500, 800]`, drawn only because the predicate was stubbed off. The
  deck flags exactly one `psd.space.1` (`840 - 660 = 180 < 310`), recorded
  via `--negative-control-categories psd.space.1`. This is the row an
  activ-only check would wrongly admit.
* `notch-nmos-p420-refused` -- `inv_4` at the shipped 420 pitch, NMOS forced
  to `[500, 320, 500, 500]`: one `activ.space.1` (`420 - 300 = 120 < 210`),
  the row where refusing every valley was already right.
* `notch-pmos-p600-merged` -- the shipped `inv_4` device set at
  `gate_pitch_nm` 600, PMOS strip forced to `[800, 500, 800, 800]`, drawn
  with `_notch_violation` left live (the predicate admits this row). This is
  the `opening <= 0` arm's measurement: the psd opening `600 - 660 = -60` and
  the n-well opening `600 - 920 = -320` are both negative -- the taller
  neighbours' rectangles overlap, the layers merge, and there is no notch in
  them at all. **It measures the merged arm for psd and nwell only**: activ
  is admitted here on the *other* arm (`600 - 300 = 300 >= 210`), and
  activ's own merged arm (`k * pitch <= 300` at `k = 1`) is reached by no
  shipped-cell geometry at a placeable pitch, so no control covers it. The
  deck agrees the merged rows are clean: `clean`, 0 violations, with all
  three space-or-notch rules in `rules_checked`.
* `notch-pmos-p1000-bridged` -- the same `and2`-shaped row at
  `gate_pitch_nm` 1000, PMOS strip forced to `[800, 500, 800]`, drawn with
  `_notch_violation` live (issue #387). activ (`1000 - 300 = 700 >= 210`) and
  psd (`1000 - 660 = 340 >= 310`) admit the valley; the n-well opening
  `1000 - 920 = 80` is in its forbidden band, so the well is drawn bridged
  over the valley instead of refusing. The deck agrees: `clean`, 0
  violations, with `activ.space.1`, `psd.space.1` and `nwell.space.1` in
  `rules_checked`. Recorded on klt `0.10.1.dev1514+g361873286a7c` / klayout
  `0.30.14` (local, single cell). It exercises the bridge on the PMOS profile
  class of `s5l_mux2_1`; the consumer cell itself was not run here (its config
  is in `2AMLogic/sg13cmos5l-stdcells`, not this repo, and after bridging it
  meets the poly bridge limit on this repo's `demo_mux2_1`).
* `break-pmos-p420` -- the shipped `nand2_1` with one diffusion break forced
  into the PMOS pairing `order_strips` picks (issue #169; the forcing
  `layout/tests/test_gen_layouts.py::DiffusionBreaks` exercises). The PMOS
  activ parts across a 960 nm gap (`1260 - 2 * 150 >= activ_space_nm`; the
  gap is the 970 nm rule need rounded up to three 420 nm pitches), its psd by
  more than `psd_space_nm`, the n-well bridges into one region, the NMOS
  strip bridges the phantom break, and the split VDD node is re-joined by its
  rail stubs. The deck agrees: `clean`, 0 violations, with `activ.space.1`,
  `psd.space.1` and `nwell.space.1` in `rules_checked`; the `.lvs.json` next
  to the DRC report records `klt lvs` matching the committed `nand2_1`
  reference netlist (nets 6/6, devices 4/4, body verification `verified`),
  recorded on klt `0.9.3.dev4263+g473bcdb00d05` / klayout `0.30.12`.
  This row supersedes the record made on the half-pitch phase with a 970 nm
  gap (GDS sha256 `46f490b8...`, klt `0.9.3.dev3062`): main moved the cell onto
  the routing-grid phase (issue #225, `(columns + 2)` pitches wide) and the
  break gap was quantized to whole gate pitches, so the geometry changed and
  the old report no longer described the committed GDS. New GDS sha256
  `6601c09b...`.

The controls are regenerable the way the shipped GDS is:
`python3 layout/gen_controls.py --check` rebuilds every stream in memory and
fails on any drift (`check-ci.sh layouts` runs it on every PR); without
`--check` it rewrites the `.gds` files (the `.json` reports are recorded
evidence and are never touched). The script holds the control table -- per
control the base cell, the `layout` overrides, the forced strip profile and
whether `_notch_violation` was stubbed off, or the `(strip, position)` pair
forcing a diffusion break -- and drives the generator's own drawing engine
with `_strip_profile` or `order_strips` patched, the same forcing
`layout/tests/test_gen_layouts.py::ForcedNotch` and `::DiffusionBreaks`
exercise. Two inputs the per-control notes above do not spell out: the config
cell is renamed to `notch_<strip>_p<pitch>` (or `break_<strip>_p<pitch>`) --
it is the stream's GDS structure name, with `_lib` appended for the library
name (`notch_n_p420_lib` / `notch_n_p420`) -- and the two 840-pitch rows need
`row_height_nm` 4200 and `channel_tracks` 2 alongside the `gate_pitch_nm` 840
bump; the table is the source of truth for both. The committed GDS is
deterministic, and each report's `provenance.input.content_hash` pins the
exact stream it graded. Recorded on klt `0.9.2.dev1029+g76f47afa48f1` /
klayout `0.30.13`, deck `sg13g2` -- except `notch-pmos-p600-merged`, recorded
on klt `0.9.3.dev3+gd5d57daf9a14` (klayout `0.30.13`). The deck's
`content_hash` is byte-identical across the two klt versions
(`sha256:cf6dfeadf75bd95bf89beb0a64e06ed43b65f6ff782df10ae200ea200a73d8e9`,
the value every four reports carry), so the three earlier controls remain
valid evidence without re-recording.

**The two 840-pitch `and2` controls were re-recorded on 2026-11-22** (issue
#201): the driven-gate routing fix above changed their streams -- `and2`'s
internal `X_i` gate now lands on its net's route, which adds one Metal1 box
per stream (the track extension; the pad itself becomes the riser's top) --
so the committed GDS and the two reports next to them were regenerated
together. The verdicts are unchanged: `notch-nmos-p840-admitted` is still
`clean` with 0 violations (`metal1.space.1` and `metal1.width.1` in
`rules_checked`), and `notch-pmos-p840-refused` still flags exactly one
`psd.space.1` at the same bbox (the notch sits in the PMOS strip and is
untouched by Metal1), negative control passing. Both were re-recorded on the
same klt `0.9.2.dev1029+g76f47afa48f1` / klayout `0.30.13` and the same
released deck (`sha256:cf6d...`) as the original set, so all four reports
still carry one deck hash. The two `inv_4`-based controls (420/600) are
byte-unchanged -- an inverter has no driven gate.

### Recorded LVS evidence (issues #42, #73)

`layout/run_lvs.py` runs `klt lvs` (inline extraction, deck `sg13g2`, reference
form `subckt-call`) on every cell in the config against the netlist
`design/gen_netlists.py` generates from the **same** config
(`layout/example_config.json`). It writes `layout/lvs/<cell>.json` and the
reference netlists it compared against, `layout/lvs/netlists/<cell>.spice`.

```
python3 layout/run_lvs.py --config layout/example_config.json           # run, write reports
python3 layout/run_lvs.py --config layout/example_config.json --check   # netlists fresh + klt lvs --check
```

Run from the repo root (klt gets cwd-relative paths). The runner first checks
`klt --help` against `layout/toolchain.json` (`layout/toolchain_pin.py`). Exit
codes: `0` all `match`; `1` tooling error or `--check` drift; `2` invalid
config; `4` reports written but a cell is not `match`.

#### Re-verifying the committed reports (issue #198)

**Which reports (issues #393, #415).** `layout/lvs/current-record` and
`layout/erc/current-record` each name the dated directory under `records/` that
the block manifest cites for T1 items 4 and 11 (today `records/20261215-247f00a`,
klt `0.10.4.dev57`, deck `sha256:bcfa8067...`). `--check` without `--out`
verifies that record. Two superseded sets are kept unedited: the in-place
`layout/{lvs,erc}/<cell>.json` reports (deck `sha256:b2634caf...`) and
`records/20261210-414bbb4` (klt `0.10.1.dev1514`, deck `sha256:715dfae1...`),
both still `drifted` on the deck row under the pinned build. A new re-run is a
new record directory plus a new `current-record` and manifest re-point, never an
edit; each record's `RECORD.md` says why it supersedes.

`--check` re-hashes, through whatever `klt` is first on `PATH`, the layout,
the reference netlist and the bundled `sg13g2` deck each report pins -- so
whether the committed evidence re-verifies is a property of the install, not
only of the tree: a klt build bundling a different deck than the recorded
`provenance.deck.content_hash` drifts on all four reports on a clean tree.
Each report names the toolchain it was minted with --
`provenance.klt_reinstall_spec` (a PEP 508 install requirement for klt) and
`provenance.klayout_version` (the engine wheel). Read them out of any report
(all four carry the same pair), install that exact toolchain into a
throwaway venv -- never into a host-wide install -- and put its `bin` first
on `PATH`, since the runner and `layout/toolchain_pin.py` both shell out to
`klt` by name:

```
python3 -c "import json; p = json.load(open('layout/lvs/sg13g2_inv_1.json'))['provenance']; print(p['klt_reinstall_spec'], p['klayout_version'])"

uv venv /tmp/lvs-verify
uv pip install --python /tmp/lvs-verify/bin/python \
  'klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@2a9c52b27ce7986b4372ae5d73129dac4773e02c' \
  'klayout==0.30.13'
/tmp/lvs-verify/bin/klt --version    # the recorded klt: 0.9.2.dev1022+g2a9c52b27ce7

PATH=/tmp/lvs-verify/bin:$PATH \
  python3 layout/run_lvs.py --config layout/example_config.json --check    # exit 0
git diff --exit-code -- layout/gds layout/lvs    # the check wrote nothing
```

Installing `klayout==<provenance.klayout_version>` alongside the spec pins
the engine wheel too. A newer klt is not disqualified: on
`0.9.3.dev3+gd5d57daf9a14` (klayout `0.30.13`) the same runner check also
exits 0 with every hash `[OK]`, plus one informational
`[DRIFT] provenance.klt_version` line per report, and
`layout/toolchain_pin.py` checks subcommands rather than versions, so the
capability pin does not force the recorded build. Both installs verified at
`aeb7c25`.

**Reading a failure.** The runner's per-cell lines truncate `klt`'s stdout to
200 characters (`do_check` in `layout/run_lvs.py`; the absolute report path
eats about half the budget on its own), which on a drifting install cuts the
output mid-field and hides *which* field drifted. Run the check on one report
directly for the full diagnostic:

```
klt lvs --check layout/lvs/sg13g2_inv_1.json
```

On a host-wide install (`klt 0.9.3.dev2586+g9bac82596e2f`, klayout
`0.30.12`, clean tree at `aeb7c25`) that prints:

```
status: drifted
  [OK] environment.layout_sha256
  [OK] environment.reference_sha256
  [DRIFTED] provenance.deck.content_hash
      expected: sha256:cf6dfead…
      actual:   sha256:eaaf2989…
  [DRIFT] provenance.klt_version: 0.9.2.dev1022+g2a9c52b27ce7 (report) vs 0.9.3.dev2586+g9bac82596e2f (current)
  [DRIFT] provenance.klayout_version: 0.30.13 (report) vs 0.30.12 (current)
```

and exits `3` (the runner folds that into its exit `1`). The prefix is the
signal:

* `[DRIFT]` (singular) is an informational **tool-version** difference
  (`provenance.klt_version`, `provenance.klayout_version`): the checking
  install is not the minting one. It appears in passing runs too -- the
  `0.9.3.dev3` build above graded `status: match`, exit `0` -- so it never
  fails a check on its own.
* `[DRIFTED]` is a failing field, with expected vs actual on the two lines
  under it. In the example the failing field is
  `provenance.deck.content_hash`: that install bundles a different `sg13g2`
  deck than the report recorded, while both input hashes are still `[OK]`,
  so the committed GDS and reference netlist are intact and the *deck* is
  what moved -- re-verify under the recorded build (the recipe above)
  before suspecting the evidence. A `[DRIFTED]` on
  `environment.layout_sha256` or `environment.reference_sha256` instead is a
  real input drift: the committed bytes are not what the report graded, and
  the answer is a re-mint -- a new record, never an edit, the same
  append-only discipline as the supersession chains below.

#### The recorded result (issues #42, #73)

The request sends `options.combine_devices: true`, recorded in each report's
`options` block. It is there because this generator *folds*: a device of F
fingers is F parallel transistors on one gate net in the layout, where the
reference netlist carries a single device with `ng=F`. Combining parallel
devices makes the comparison count the device the netlist declares. It
configures how the two sides are matched, not how strictly -- the nets are
already 1:1 without it (`counts.nets` was 4/4 on both folded cells while their
devices were 4-vs-2 and 8-vs-2), so what it resolves is the folding alone, not
a topology difference being waved through.

**Result (2026-11-14, issue #73): all four cells are `status: match`,
`error_count: 0`, `body_verification.status: verified`, with no
`device.body_unverified` warning.** `power_connectivity.status` is `unchecked`
(it does not apply to the `subckt-call` form, where the rails take part in the
ordinary compare). `device_parameter_coverage` is empty: these are
topology-and-body matches, not W/L-verified ones. That is not a choice made
here -- asking for `options.compare_parameters` on the MOS classes is accepted
and echoed, and then covers nothing while still grading `match`, which is filed
as 2AMLogic/klayout-tools#5653. Until it closes, no report in this directory
claims a device-geometry comparison.

| cell | status | errors | devices (layout / ref / matched) | nets |
| --- | --- | --- | --- | --- |
| `sg13g2_inv_1` | match | 0 | 2 / 2 / 2 | 4 / 4 / 4 |
| `sg13g2_inv_2` | match | 0 | 2 / 2 / 2 | 4 / 4 / 4 |
| `sg13g2_inv_4` | match | 0 | 2 / 2 / 2 | 4 / 4 / 4 |
| `sg13g2_nand2_1` | match | 0 | 4 / 4 / 4 | 6 / 6 / 6 |

**These reports supersede the 2026-11-07 set**, which recorded all four cells as
`mismatch` (12 / 16 / 20 / 18 errors) with `body_verification.status:
unverified`. They are not an edit of those: the earlier reports were a correct
record of tapless layouts, and the layouts themselves have changed. Two things
in this slice moved the verdict, in this order:

1. **The taps.** The earlier reports named the cause as a guess -- no well or
   substrate tap, so the extracted NMOS body sat on the deck-synthesized
   `vsubs` net and the PMOS body on an anonymous well net while the reference
   tied them to `VSS` / `VDD` -- and could not demonstrate it, because
   `hints.same_nets` cannot name an anonymous net
   (2AMLogic/klayout-tools#5125, still open; this slice did not need it to
   close). Drawing the taps settles it: `body_verification` flips to `verified`
   on all four cells, the layout net count drops from 6 to 4 as `vsubs` and the
   anonymous well net collapse into `VSS` / `VDD`, and `sg13g2_inv_1` and
   `sg13g2_nand2_1` reach `match` on the taps alone.
2. **`combine_devices`.** With bodies verified, the two folded cells were still
   `mismatch` -- `sg13g2_inv_2` 14 errors, `sg13g2_inv_4` 18 -- with
   `counts.devices` 4-vs-2 and 8-vs-2 but `counts.nets` already 4/4. That
   residue was finger folding and nothing else, and the option above closes it.

So the signal topology of the folded cells -- the poly bridge and the per-finger
source/drain alternation that the earlier record left unverified -- is now
verified against the generated netlist.

### Signoff manifest and attestation envelopes (issues #75, #103)

Manifest: `manifests/sg13g2-stdcells.json` cites analog items 1 (attested
inventory `manifests/inventories/item1.analog.json`: generator, config and
generated netlists, each netlist freshness-checked), 2 (attested over the four
GDS streams) and 4 (the four LVS reports). `manifests/envelopes/*.json` are
`klt signoff --attest` output. Both analog envelopes were **re-attested** for
issue #73 and their `content_hash` values updated in the manifest: item 1
because the new `rules` keys changed `layout/example_config.json`, item 2
because every GDS was regenerated. Item 2 carries no regeneration claim
(`--generator`/`--regenerated-hash`): for a multi-stream attestation there is
no stated single hash to compare, so it binds the committed bytes only. The
reference netlists under `layout/lvs/netlists/` are byte-unchanged --
`design/gen_netlists.py` never reads the `layout` block -- so item 1's
freshness commands still pass on the same bytes.

`manifests/signoff-report.*` were then regenerated with `klt signoff
--manifest` (written with a shell redirect at the time; `-o` with `--manifest` shipped
later, klayout-tools #5867, and is the current form, see the re-mint sequence
below). **T1 is now 8/22 met, up from 7/22, with `T1 #4 [analog] LVS
clean` MET** on the strength of the reports above; item 3 `[analog]` still
cites only `layout/drc/sg13g2_inv_1.json`, so widening that citation to all
four DRC reports remains open. `klt signoff --manifest
manifests/sg13g2-stdcells.json --check manifests/signoff-report.json` reports
`status: match` against the committed report; the generating run exits `3`
because the block has not reached T1 as a whole, not because a cited check
failed.

**T1 is now 11/22 met, up from 8/22 (issue #75).** Three items the repo had
already recorded but never cited are now cited, each by a `klt signoff
--attest` envelope under `manifests/envelopes/`: `T1 #9 [digital] Testbenches
shipped` (inventory `manifests/inventories/item9.digital.json` — the exhaustive
cocotb check of `rtl/add8.v`, its Makefile and `verification/cold_start.sh`,
whose cold start is *run* by the attestation, not merely declared), and `T1 #10
Repo hygiene` on **both** partitions from the single envelope
`manifests/envelopes/item10.attest.json` (inventory
`manifests/inventories/item10.json` — the three files `README.md` names as its
item 10 inventory, backed by the three dependency-free gates of
`.github/workflows/ci.yml`). No new evidence was produced for any of them; only
the citations were missing. `klt signoff --manifest
manifests/sg13g2-stdcells.json --check manifests/signoff-report.json` reports
`status: match` with `doc_drift: false`, and both new envelopes re-attest
(`klt signoff --attest <n> --inventory <inv> --check <envelope>`, exit 0).

**The envelopes are now gated (issue #103).** When an attested file changes,
its envelope must be re-attested — the same practice as the #73 re-attestation
above — and, until #103, nothing committed noticed when that step was skipped:
`df690f0` edited `README.md` and PR #90 edited `.github/workflows/ci.yml`
without re-attesting item 10, and a re-attestation of item 9 (its
`verification/Makefile` changed in PR #108) went missing the same way. All
three are re-attested here through `klt signoff --attest <n>` (item 10: 6/6
checks pass; item 9: the cocotb cold start passes, 2.0.0/iverilog 13.0, 6/6).
The merge of `main` during PR #112's own fix round brought #105's edit to
`design/gen_netlists.py` — an attested path in item 1's envelope
(`manifests/envelopes/item1.analog.attest.json`) — plus PR #104's edits to
`layout/example_config.json` and the root `README.md` (`9a82f9b`, finalised
in `3df01b7`), turning item 1's and item 10's envelopes red on the post-merge
tree. Both were re-attested at `5e419cc` before the PR could land — item 1,
whose envelope reads `status: pass` with 10/10 checks, and item 10 a second
time (6/6, for the PR #104 `README.md` change) — so unlike the three skipped
steps above, nothing went missing here: the step and its record happened
together.
To close the class, `manifests/check_attestations.py` — new, stdlib Python
only — re-hashes every committed file named by every envelope under
`manifests/envelopes/` (both provenance shapes klt emits) and fails on any
disagreement; `./check-ci.sh attestations` runs it as a CI step, and
`manifests/tests/` pins it (the corrupted-hash negative control included). The
consequence to expect: once this gate is in CI, any edit to an attested file
(`README.md`, `LICENSE`, `.github/workflows/ci.yml`, the item 9 testbench
files, the item 1/2 sources and generated artifacts) turns CI red until the
owning envelope is re-attested — and re-attesting needs `klt`, which CI
deliberately does not have, so the fix is always a local
`klt signoff --attest <n> --inventory <inv> -o <envelope>`, never a change to
the gate. The envelope hash check is deliberately *not* delegated to
`klt signoff --attest --check` in CI: that would break CI's tool-free
constraint; the `klt` check stays the deeper local verification (it also
re-runs each inventory's commands).

**What `pins.tools.klt` means, and the item 9 analog re-mint sequence
(issue #243).** `manifests/inventories/item9.analog.json` is the only
inventory that pins a `klt` build (`pins.tools.klt`). Per `klt signoff`'s own
documentation that pin is *the exact build you intend to run*, compared
literally against the **running** `klt --version` on both `--attest 9` and
`--attest 9 --check`. It is **not** measurement provenance: which `klt` built
a measurement is recorded append-only in
`views/sg13g2_stdcells_tt_1p20v_25c.lib.provenance`,
`sim/characterize/records/` and `sim/item5/records/`, and those are untouched
by a pin bump. Fleet workers' `klt` rolls forward to a new local dev build
(`+g…` label, not installable from PyPI) several times a day, which is why
this paragraph once called bumping the pin to the running build routine
bookkeeping. It is not (issue #415, correcting #243's text after #393): since
#393 the pin is also the build the **cited layout evidence** is asserted to
have been minted with. `layout/tests/test_run_lvs.py::CitedRecord` and
`layout/tests/test_run_erc.py::CitedRecord` fail unless every report cited for
T1 items 3, 4 and 11 carries `provenance.klt_version == pins.tools.klt` on the
deck that build ships, so a pin cannot leave a build until fresh DRC, LVS and
ERC records on the new one exist and are cited, and `klt signoff --manifest`
on the new build marks every citation still on the old deck `deck_drift:
stale`. A `pin klt <committed> (running <current>)` failure exits `3` and
leaves `-o` unwritten. If the running version contains `+unknown`, the pin
check passes with `"unverifiable": true` instead, so a mismatch is survivable
only then.

When a PR edits any of the `testbenches` entries listed in
`manifests/inventories/item9.analog.json` (explicit paths, mostly under
`sim/characterize/`, `sim/item5/` and `sim/harness/`, plus
`design/gen_netlists.py` and `layout/example_config.json`; other files in
those directories, such as `README.md`, `__init__.py` and `records/`, are not
attested), on its final tree:

1. Re-attest on **the already pinned build**. A routine re-attestation never
   edits the pin: install the commit `klt_install` in `layout/toolchain.json`
   names (also every cited report's `provenance.klt_reinstall_spec`) into a
   throwaway venv and put its `bin` first on `PATH`, so the literal comparison
   against the running `klt --version` passes unchanged. **Moving the pin is a
   separate procedure, not a re-attestation step**, because the cited layout
   records have to move first:
   1. on the new build, re-run the cited DRC case (`klt drc`) and the LVS and
      ERC runners (`layout/run_lvs.py --out`, `layout/run_erc.py --out`) into a
      new dated directory under `layout/{drc,lvs,erc}/records/`, each with a
      `RECORD.md` saying what it supersedes, keeping the earlier records;
   2. repoint `layout/{lvs,erc}/current-record`, `SHIPPED_DECK_RECORD` in
      `layout/tests/test_run_lvs.py`, `klt_install` in `layout/toolchain.json`
      and `evidence["3.analog"]`, `["4.analog"]`, `["11.analog"]` in
      `manifests/sg13g2-stdcells.json` at those records, leaving the
      `CitedRecord` assertions as they are;
   3. only then set `pins.tools.klt` in `manifests/inventories/item9.analog.json`
      to the new build's `klt --version`, without the leading `klt ` prefix (so
      it equals `provenance.klt_version`), and continue with step 2 on that
      build.
2. `klt signoff --attest 9 --inventory manifests/inventories/item9.analog.json
   -o manifests/envelopes/item9.analog.attest.json`.
3. `klt signoff --attest 8 --inventory manifests/inventories/item8.analog.json
   -o manifests/envelopes/item8.analog.attest.json` — item 8's envelope
   byte-pins `item9.analog.attest.json` as its spec-row-9 citation, so
   re-minting item 9 stales item 8 until it is re-minted too.
4. Update `evidence["9.analog"].content_hash` in
   `manifests/sg13g2-stdcells.json` to the new `provenance.input.content_hash`
   of `item9.analog.attest.json` (and `evidence["8.analog"].content_hash`
   likewise from the item 8 envelope).
5. Regenerate `manifests/signoff-report.{json,txt}` with `klt signoff
   --manifest manifests/sg13g2-stdcells.json`. Write the JSON with `-o
   manifests/signoff-report.json` (with `--manifest`, `-o` writes the
   rendered report's JSON envelope after a successful render, exit `0` or
   `3`, and only if the bytes changed; a stdout redirect truncates first and
   would zero the committed record on a failed run). The `.txt` half still
   needs a stdout redirect, because `-o` always receives JSON whatever
   `--format` says.
6. Run `./check-ci.sh` (`attestations`, `manifest-pins`, unit tests).

This file itself is not hash-pinned by any envelope, so editing this
paragraph needs no re-mint.

**Re-attested for the #530 sized-device fingering.** The change edits
`design/gen_netlists.py`, an attested path of items 1 and 9; it only affects
configs with a `sizing.output_stage` override, and the committed netlists are
byte-unchanged. Items 1, 9 and 8 were re-minted on the pinned build by the
sequence above, the item 1 pin and `signoff-report.*` regenerated, and the pin
left as it was.

**Re-attested for the #496 mux-tree topology.** The change gives
`design/gen_netlists.py`, an attested path of items 1 and 9, the opt-in
`topology` cell key. The committed netlists are byte-unchanged. Items 1, 9 and
8 were re-minted on the pinned build by the sequence above, the item 1 pin and
`signoff-report.*` regenerated, and the pin left as it was.

**Re-attested for the #385 contact-floor change (PR #388).** The PR edits
`design/gen_netlists.py`, an attested path of items 1 and 9, which turned the
attestations gate red (both envelopes recorded
`sha256:33681465…`, the tree has `sha256:c71bd4eb…`). Measured on the
committed config: `design/gen_netlists.py --config layout/example_config.json
--check --out layout/lvs/netlists` reports all 4 netlists fresh, so the
generator's output for the committed configs is byte-unchanged and the
envelopes' derived-netlist hashes did not move. Items 1, 9 and 8 were re-minted
through `klt signoff --attest` per the sequence above (item 9's `pins.tools.klt`
bumped to the running build, item 8 re-minted because it byte-pins item 9's
envelope) and the manifest pins and `signoff-report.*` regenerated; no recorded
`content_hash` was hand-patched.

**Pin bump for #415.** `pins.tools.klt` moved from
`0.10.1.dev1514+g361873286a7c` to `0.10.4.dev57+gc10ca4b5f898`, the build
every `20261214-*` analog record was produced with, by the pin-bump
procedure above rather than as bookkeeping: on the clean tree of `247f00a`
the cited `sg13g2_inv_1` DRC case and the four-cell LVS and ERC runs were
re-recorded as `layout/{drc,lvs,erc}/records/20261215-247f00a/` (deck
`sha256:715dfae1...` -> `sha256:bcfa8067...`; `klt deck diff` reports the
enforced rule table identical, 68 rules), the two `current-record` pointers,
`SHIPPED_DECK_RECORD`, `klt_install` and the item 3, 4 and 11 citations were
re-pointed, and only then was the pin set. Items 9 and 8 were re-minted on
that build (36/36 and 5/5; item 9's input digest moved to `a03fc868…`, item
8's stays `77913ec0…` because its inventory did not change) and the manifest
pins and `signoff-report.*` regenerated: still **T1 19/22**, with the analog
citations for items 3, 4 and 11 `deck_drift.state: "current"`. The two
`deck_drift: stale` lines left in the report are the digital citations
`flow/records/20261210-8def458/drc.json` and
`flow/records/20261210-a2ba5ec/erc.json`, both minted with the superseded
build on deck `sha256:715dfae1...`; they need a digital re-run on the pinned
build, which is not this issue's analog scope. The #385 paragraph above,
which says the pin was "bumped to the running build", is left as written: it
describes a pre-#393 re-mint, when that was still all a pin move took.

**Re-attested for the #421 generated known-bad fixtures.** The change gives
`design/gen_netlists.py` its `--scale-w` / `--fixture-header` fixture-set mode,
extends `check-ci.sh`'s `netlists` stage to cover the set, and rewrites the
root `README.md` line naming that stage — an attested path of items 1 and 9
(the generator) and two of item 10's four hygiene files — which turned the
attestations gate red (items 1 and 9 recorded `sha256:c71bd4eb…` for the
generator, the tree has `sha256:902397e7…`; item 10 recorded `sha256:6fa9eff6…`
for `README.md` and `sha256:7e1d1855…` for `check-ci.sh`, the tree has
`sha256:9046c054…` and `sha256:a7cde357…`). Measured on the committed config:
both generator checks report all 4 netlists fresh, and the fixture set
(`sim/yield/full/dut-knownbad/`, `--scale-w 0.5`) regenerated in place is
byte-identical to the committed files, so the envelopes' derived-netlist
hashes did not move and the control campaign's recorded artifact hashes still
describe the tree. Items 1, 9, 8 and 10 were re-minted through
`klt signoff --attest` per the sequence above, on the already pinned build
`0.10.4.dev57+gc10ca4b5f898` with `pins.tools.klt` untouched (item 1: 10/10;
item 9: 44/44, cold start passing, input digest unchanged at `3ee0ac92…`;
item 8: 5/5, re-minted because it byte-pins item 9's envelope; item 10: 7/7,
its `netlists-fresh` audit now exercising the fixture check too, input digest
unchanged at `b020ce76…`). Only `evidence["1.analog"].content_hash` moved (to
`aae581e2…`; the generator is an input member of item 1's envelope), and
`signoff-report.*` were regenerated: still **T1 19/22**; no recorded
`content_hash` was hand-patched.

**Re-attested for the #431 documentation and diagnostic fixes.** The change
corrects the root `README.md` `netlists` stage line, which had the fixture
derivation direction reversed, and makes `design/gen_netlists.py` reject
`--scale-w 1` with a diagnostic that names the scale instead of blaming the
config — an attested path of item 10 (`README.md`) and of items 1 and 9 (the
generator), which turned the attestations gate red (items 1 and 9 recorded
`sha256:902397e7…` for the generator, the tree has `sha256:7081bedf…`; item
10 recorded `sha256:9046c054…` for `README.md`, the tree has
`sha256:52eeb0db…`). The generator change touches only its argument validation
and documentation string, so measured on the committed config both generator
checks still report all 4 netlists fresh and the envelopes' derived-netlist
hashes did not move. Items 1, 9, 8 and 10 were re-minted through
`klt signoff --attest` per the sequence above, on the already pinned build
`0.10.4.dev57+gc10ca4b5f898` with `pins.tools.klt` untouched (item 1: 10/10;
item 9: 44/44, cold start passing, input digest unchanged at `3ee0ac92…`;
item 8: 5/5, re-minted because it byte-pins item 9's envelope, input digest
unchanged at `77913ec0…`; item 10: 7/7, input digest unchanged at
`b020ce76…`). Only `evidence["1.analog"].content_hash` moved (to
`266c2977…`), and `signoff-report.*` were regenerated: still **T1 19/22**;
`klt signoff --manifest manifests/sg13g2-stdcells.json --check
manifests/signoff-report.json` reports `status: match`, `doc_drift: false`.
No recorded `content_hash` was hand-patched. The same change corrects the three
quotations of that `--check` command elsewhere in this file — two above, in the
#75 and #103 paragraphs, one abbreviated in the #82 recurrence narrative
further down: a `--manifest` given no path (the report passed to `--check` as
its next token) makes the pinned build exit `2` with `argument --manifest:
expected one argument`.

**Re-attested for the #430 pilot known-bad fixtures.** The change gives
`design/gen_netlists.py` a `--cells` subset selector for its fixture-set mode,
extends `check-ci.sh`'s `netlists` stage to the pilot campaign's two-cell
fixture set (`sim/yield/dut-knownbad/`), and rewrites the root `README.md`
line naming that stage — attested paths of items 1 and 9 (the generator) and
two of item 10's four hygiene files — which turned the attestations gate red
(items 1 and 9 recorded `sha256:7081bedf…` for the generator, the tree has
`sha256:b30cbef6…`; item 10 recorded `sha256:52eeb0db…` for `README.md` and
`sha256:a7cde357…` for `check-ci.sh`, the tree has `sha256:97848c75…` and
`sha256:fd2c64ad…`). Measured on the committed config: all three generator
checks report fresh (4 LVS netlists, 4 full-campaign fixtures, 2 pilot
fixtures), and both fixture sets regenerated in place are byte-identical to
the committed files — the pilot pair keeps `sha256:2282d823…` and
`sha256:8eb00733…`, the two DUT hashes in `sim/yield/reports/mc-knownbad.report.json`
— so the envelopes' derived-netlist hashes did not move and both control
campaigns' recorded artifact hashes still describe the tree. Items 1, 9, 8
and 10 were re-minted through `klt signoff --attest` per the sequence above,
on the already pinned build `0.10.4.dev57+gc10ca4b5f898` with
`pins.tools.klt` untouched (item 1: 10/10; item 9: 44/44, cold start
passing, input digest unchanged at `3ee0ac92…`; item 8: 5/5, re-minted
because it byte-pins item 9's envelope — that pin moved to `74a3c997…`
while item 8's own input digest stays `77913ec0…`; item 10: 7/7, its
`netlists-fresh` audit now exercising the pilot subset check too, input
digest unchanged at `b020ce76…`). Only `evidence["1.analog"].content_hash`
moved (to `b17765d0…`; the generator is an input member of item 1's envelope),
and `signoff-report.*` were regenerated: still **T1 19/22**; no recorded
`content_hash` was hand-patched.

**Digital re-run for #437.** The two `deck_drift: stale` lines the #415 pin
bump above left in the report are cleared. On `0e8b4d0`, with every tracked
file unmodified, the committed routed `add8` GDS was re-checked with `klt drc` and `klt erc`
on the pinned build `0.10.4.dev57+gc10ca4b5f898` and recorded as
`flow/records/20261215-0e8b4d0/` (deck `sha256:715dfae1…` ->
`sha256:bcfa8067…`; same verdicts, the deck's `unchecked_rules` two ids
longer), `evidence["3.digital"]` and the ERC member of `evidence["11.digital"]`
were re-pointed at it, and `signoff-report.*` were regenerated: still **T1
19/22**, with every `deck_drift` field `current` (or `unverifiable` for the
two item 11 members that carry no deck) and none `stale`. No envelope was
re-minted and no recorded `content_hash` changed. The new
`layout/tests/test_digital_deck_citations.py` binds those two citations to
`pinned_klt()` and `shipped_deck()` the way the `CitedRecord` tests above
bind the analog ones, and reads the committed `signoff-report.json` the same
way (rendered by the pinned build, no `stale` deck state at any depth, citing
the manifest's paths), so the next pin move that leaves the digital side
behind fails `./check-ci.sh tests` instead of leaving a `deck_drift` line in
the report.

### Characterization records and their supersession chain (issues #82, #134)

`T1 #8 [analog] Characterization report` is **not** cited, and stays
`no_evidence` — deliberately, with the attestation committed as it graded. Its
inventory (`manifests/inventories/item8.analog.json`) is committed and names
the report `sim/characterize/records/20261115-171205-3462cc8.md` and, for spec
row 9, the Liberty view and its provenance sidecar; its freshness command
(`python3 -m sim.characterize.check_library`, new) re-derives what the sidecar
claims -- library name, cell set, declared corner, config hash and record, but
not the view's delay tables, which the sidecar does not hash. The staleness
that used to block citation is resolved: issue #73 had added two `layout.rules`
keys (`activ_space_nm`, `nwell_enc_nactiv_nm`) for the well and substrate taps
*after* the view was characterized, leaving the sidecar pinning
`layout/example_config.json` at `sha256:1a02f3cc…` — a hash the committed
config no longer had (nothing the characterization consumes changed, but the
sidecar pins the whole file). The view was regenerated against the committed
config, and the freshness command now **passes**: the sidecar pins the
committed config's current hash. What still keeps item 8 at `no_evidence` is
the envelope itself, which is unminted — minting needs a local
`klt signoff --attest` run, and CI deliberately has no klt. The check was
deliberately not weakened to pass: a freshness command that cannot fail is not
evidence. Tracked in issue #82.

**Resolution (2026-11-14, issue #82): the view was regenerated.** Of the two
ways out recorded above, regenerating was taken and narrowing the pin was
rejected — narrowing makes a claim about what provenance must cover (that a
digest over `process` + `cells` is adequate), which belongs in a `spec/`
decision record of its own, deferred until the coarse pin goes stale again;
this regeneration is the first data point on what that recurrence costs. The
regeneration (`python3 -m sim.characterize --pdk-dir
/home/ubuntu/share/pdk/ihp-sg13g2`) ran on a clean worktree and appended
record `sim/characterize/records/20261114-222806-f1cf294.md`; the superseded
record `20261107-222836-6ee1577.md` is kept, append-only. It re-measured under
a newer toolchain — klt 0.9.2.dev247 → 0.9.2.dev1029, ngspice-46 → ngspice-47 —
so any numeric difference between the two records is attributable to that; in
the event the committed `.lib` is byte-identical. Two side findings are
recorded with it: the first regeneration attempt surfaced that the runner
stamped the sidecar's `repo_commit` `(dirty)` from its own outputs (the
`.lib` and record are written before the sidecar is stamped), fixed by
snapshotting git provenance once before the run so the record and its sidecar
always name the same tree state; and regenerating the signoff report exposed a
pre-existing item-10 staleness on `main` — `README.md` was edited (commit
`df690f0`, the Status-block correction) after that envelope was minted —
re-attested here, unchanged checks, so the report reads T1 12/22 with item 8
[analog] `[MET]`. The envelope was re-minted a second time before merge: the update from `main`
moved both pinned files again (`README.md` and `.github/workflows/ci.yml`), so
the committed envelope pins those files' post-merge bytes; the six checks pass
unchanged and the report is byte-identical, still reading T1 12/22. The same
merge also moved `verification/Makefile` (PR #108), which item 9 [digital]'s
envelope pins — main had moved that file without re-minting there, a
staleness this branch inherited — so that envelope was re-minted identically
(cold start re-run, 6/6 checks unchanged); the report stays byte-identical.

**Resolution recurrence (2026-11-15, the data point that paragraph predicted):**
main's PR #104 added three more `layout.rules` keys (`psd_space_nm`,
`nwell_space_nm`, `sd_enc_activ_nm`), staleing the whole-file config pin again
on any merge of this branch — the second recurrence lap in eight days, and the
reason the narrowing option (a `spec/` decision record) is deferred no longer
lightly: it is filed structurally as #110/#116. Regenerated again exactly as
above — `python3 -m sim.characterize --pdk-dir
/home/ubuntu/share/pdk/ihp-sg13g2` on the clean merged tree (`921b1a8`) before
any bookkeeping edit, single corner TT/1.20 V/25 C, local backend — appending
record `sim/characterize/records/20261115-105337-921b1a8.md`, keeping both
superseded records, `.lib` byte-identical yet again. Toolchain moved again
(klt 0.9.2.dev1029 → 0.9.3.dev3+gd5d57daf9a14; ngspice unchanged at 47) and is
named in the record so any numeric difference stays attributable. Items 8 and
10 were re-minted against the merged bytes (item 8's inventory report field
names the new record, so its input digest moved to `6876f546…`, manifest
updated). The report is regenerated with the honest grade, **T1 11/22**, one
below the previous claim: `1.analog` grades `stale_evidence` because main's
#112 re-minted that envelope but left the manifest's `content_hash` entry at
the pre-#112 input digest (`e1e8354a…` vs the envelope's own `d5a5ee9c…`) — a
main-side omission tracked in #116, deliberately not repaired inside this PR
(design sources are not #82's scope); `klt signoff --manifest <manifest> --check
<report>` reads `status: match` because the committed report **is** the fresh
grade, which is the criterion issue #82 actually sets.

**Resolution recurrence, third lap (2026-11-15, this branch's `main` update
`577d620`):** the merge brought #128's `1.analog` manifest-pin fix, so that
item is `[MET]` again and the regenerated report reads **T1 12/22** with
`T1 #8 [analog]` `[MET]` — the committed `manifests/signoff-report.json` is
the authority for the count. Item 8's input digest is `53f4ba2c…` after the
inventory `description` took main's narrowed #122 wording; items 8 and 10 were
re-minted against the merged bytes. The 11/22 sentence above is left as
written — it was true of `206dac1` — exactly as the earlier laps were left in
place.

**Resolution recurrence, fourth lap (2026-11-15, this branch's `main` update
`a100765`):** the merge brought #125's simulator-version recording (`af3b7b3`:
a `simulator` field in the sidecar, `simulator ngspice-47` in the record's
Notes line) and main's own refresh of the view, run on a dirty tree there —
its record stamps `3462cc84… (dirty)`, the exact defect class this branch's
pre-capture fix exists to close. Seven files conflicted; the only code hunk
was `runner.py`'s `render()` Notes line, where both halves are load-bearing and
both are kept: main's simulator key and this branch's doubled-`klt `-prefix
strip. Regenerated exactly as every lap above — `python3 -m sim.characterize
--pdk-dir /home/ubuntu/share/pdk/ihp-sg13g2` on the clean merged
tree (`13dc481`) before any bookkeeping edit, single corner TT/1.20 V/25 C,
local backend — appending record
`sim/characterize/records/20261115-220740-13dc481.md`, keeping all four
superseded records (`6ee1577`, `f1cf294`, `921b1a8`, `3462cc8`). This lap the
`.lib` is **not** byte-identical: exactly one `leakage_power` value moved a
last digit (`78.4631` → `78.4632`; main's run
was on klt 0.9.3.dev3, this run on 0.9.3.dev16+gdcf18e2e0c03, ngspice
unchanged at 47) — the toolchain is named in the record so the difference
stays attributable. Items 8 and 10 were re-minted against the merged bytes
(item 8's inventory `report` field names the new record, so its input digest
moved to `1910e308…`, manifest updated; item 10's README pin refreshed). The
report is regenerated and reads **T1 12/22** with `T1 #8 [analog]` `[MET]` —
the committed `manifests/signoff-report.json` is the authority for the count;
`klt signoff --manifest manifests/sg13g2-stdcells.json --check
manifests/signoff-report.json` reads `status: match`. The 11/22 sentence above
is left as written, exactly as the earlier laps were left in place.

The friction this surfaced is filed as 2AMLogic/klayout-tools#5688: `klt
signoff --attest 8` documents its `citations` as evidence-envelope paths but
checks only that each file exists, delegating all content verification to the
caller's `envelope_checks` command — which it accepts unconstrained, `true`
included. That is precisely why the command behind this repo's item 8 citation
was written to be falsifiable rather than merely present.

Resolution lap (prose corrections per review): the merge prose had dropped one
record from each README's chain — `921b1a8` from `sim/README.md`'s list,
`3462cc8` from `README.md`'s supersession chain — and `sim/README.md`'s Status
line still counted the pre-recurrence tree. Both records are restored,
`sim/README.md`'s Status now counts the committed tree (six records; the
library view characterized five times — four refreshes), and `README.md`
defers the full chain to `sim/characterize/records/` instead of restating it.
Editing `README.md` moved its byte pin in item 10's hygiene envelope, so that
envelope was re-minted (its three audit commands re-run, 6/6; the inventory
digest is unchanged at `50d2ba3a…`, so the manifest is untouched) and
`manifests/signoff-report.*` regenerated byte-identical: still **T1 12/22**,
`--check` reads `status: match`, no `stale_evidence` anywhere. No
characterization was re-run and no record was added — the record chain of the
fourth lap above is unchanged, and the count sentences earlier laps left are
left as written.

**Gate hardening (2026-11-16, issue #134): the freshness command now fails on
a dirty provenance stamp.** The command re-derived library name, cell set,
corner, config hash and record, but never read the `repo_commit` the sidecar
and its record carry — so the two committed records stamped `(dirty)`
(`20261107-222836-6ee1577`, `20261115-171205-3462cc8`) passed every gate in
the repo while citing measurements reproducible from no commit.
`check_library.check()` now reports a finding when the sidecar's
`repo_commit` or the cited record's `**Repo commit**` line carries the dirty
suffix, and the stamp format is one shared definition
(`sim/harness/report.py`'s `commit_stamp`/`is_dirty_stamp`) that the writer
(`runner.py`), the checker and their tests all read, so the suffix cannot
drift apart. The two historical dirty records are kept, append-only — the
check gates what the sidecar cites, not the archive — and the committed
sidecar and its record stamp clean (`13dc481`), so the command still passes
on main's bytes unchanged. The command's own claim (module docstring,
`--help` description, success line) names the stamp check now, per the #122
narrowing discipline. No characterization was re-run and no envelope was
re-minted: none of the edited files is envelope-pinned.

### Recorded ERC evidence (issue #179)

`layout/run_erc.py` runs `klt erc` — the supply and well/substrate-tie checks
T1 item 11 (analog, power delivery, structural) grades — on every cell in the
config, with the shared supply spec `layout/erc-spec.json` and the curated
`sg13g2` deck (`klt lvs` extracts inline with the same deck). It writes
`layout/erc/<cell>.json` and, for the negative controls,
`layout/erc/controls/<stem>.json`.

```
python3 layout/run_erc.py --config layout/example_config.json           # run, write reports
python3 layout/run_erc.py --config layout/example_config.json --check   # klt erc --check per report
```

Run from the repo root (klt gets cwd-relative paths). The runner first checks
`klt --help` against `layout/toolchain.json` (`layout/toolchain_pin.py`; the
pin's `klt_required_commands` grew to `[drc, erc, extract, lvs]` for it). Exit
codes: `0` every cell clean and every control failing as designed; `1`
tooling error or `--check` drift; `2` invalid config / spec (the spec must
declare exactly the config's `vdd_net`/`vss_net` as supplies and tie both);
`4` reports written but a verdict is wrong.

**Install.** One pinned URL for every layout/ runner (#378): `klt_install` in
`layout/toolchain.json` names klt `db1e2f17146d`, the build that produced the
ERC reports (`layout/tests/test_run_erc.py` asserts the pin against the
committed report's `klt_reinstall_spec`). Install it in a throwaway env,
never as the host tool:

```
uvx --from "klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@db1e2f17146dc834ec4aab351ef9ffd8c716d36c" klt --help
uv tool install --force git+https://github.com/2AMLogic/klayout-tools@db1e2f17146dc834ec4aab351ef9ffd8c716d36c   # on a machine you own
```

A klt older than that pin advertises `erc` but predates the `well_complement_of`
tie schema `erc-spec.json` uses: it exits 1 with `ties[1].well_boxes` required
for the null `well_layer`. Both runners print the pinned command when `klt`
lacks a required command, and `run_erc.py` names the schema requirement on a
`well_boxes` failure. `--check` is not just `klt erc --check`:
it also requires each report to name and hash the requested GDS and spec (a
report copied over another cell's fails), re-grades every ordinary cell report
(clean, exactly the configured VDD/VSS with one island each, both ties checked),
and rejects stray control reports.

The spec declares exactly what the cells draw (the config's
`layout.layers` map): a two-level stackup GatPoly (5/0, role `gate`,
`active_layer` activ 1/0) and Metal1 (8/0 with its 8/25 label layer) bridged
by Cont (6/0) — Metal1-only routing, per spec row 3 — with `VDD` and `VSS`
(the config's `process.vdd_net`/`vss_net` names, drawn as the row-edge
Metal1 rails) declared `"kind": "supply"`, and the two tap bands
`layout/gen_layouts.py` draws per cell (issue #73) as `ties[]`:

- `nwell_tap` — the drawn n-well (31/0) with tap `activ ∩ nsd` wired to
  Metal1 and net VDD;
- `substrate_tap` — a native p-substrate with no drawn tub layer: the region
  is the n-well complement (`well_layer: null` + `well_complement_of
  ["31/0"]`), tap `activ ∩ psd`, wired to Metal1 and net VSS.

Both ties carry the implant boolean in `tap_requires`, which is not cosmetic:
a bare `activ` `tap_layer` matches every device source/drain diffusion in the
same region and `klt erc` records the tie as `degenerate_tap_declaration`
(skipped work, `erc_status clean_partial`) — which `klt signoff` refuses to
grade item 11 on. The substrate tie's region is graded
`checked_by_well_assertion` (the complement is a caller assertion the same
way `well_boxes` is; `klt erc` records it in `erc_coverage` and the signoff
report's item 11 citation carries it in `ties_checked_by_well_assertion`).

**Result (2026-11-21): all four cells are `erc_status: clean`, zero
findings, VDD and VSS each resolving to exactly one island, both ties
checked with none skipped.**

| cell | erc_status | findings | VDD islands | VSS islands |
| --- | --- | --- | --- | --- |
| `sg13g2_inv_1` | clean | 0 | 1 | 1 |
| `sg13g2_inv_2` | clean | 0 | 1 | 1 |
| `sg13g2_inv_4` | clean | 0 | 1 | 1 |
| `sg13g2_nand2_1` | clean | 0 | 1 | 1 |

Reports were produced by klt 0.9.3.dev5253+gdb1e2f17146d on klayout 0.30.13
(each report's `provenance`). An earlier run of the same cells (klt
0.9.3.dev2575+g6bd18bbc8637, klayout 0.30.12) was superseded by this one when
the reports were re-run on the current GDS (0c14073); it is kept here as history. One `klt erc` friction is recorded here without
an upstream filing: the first run, without `--deck`, disclosed the
substrate-continuity check as `substrate_isolation_undecidable` and
`klt signoff` correctly refused to grade item 11 on it — the report's own
`missing` list names `--deck` as the resolution, and adding the deck (whose
`nBuLay` declaration makes isolation decidable; the cells draw no nBuLay, so
the substrate is shared and the check is *evaluated*, finding nothing) is the
documented path, not a workaround.

The negative controls are the two streams under `layout/erc/controls/`
(issues #179 and #232): `layout/gen_controls.py`'s ERC table (same script,
second output directory — `layout/erc/controls/` beside
`layout/drc/controls/`) draws `sg13g2_inv_1` with the shipped engine and
filters out one tap band's activ/implant/contact boxes — identified by
y-position alone (the well band is the only `nsd`-polarity activ above
`row_height − p_diff_top_margin`, the substrate band the only
`psd`-polarity activ below `n_diff_y0`), with no generator internals
patched — and `layout/run_erc.py` runs each against the same spec and
**requires** its report to show `erc.missing_tie` (both do:
`well/tub region has no 'nwell_tap' tap contact drawn inside it`, net VDD,
and `well/tub region has no 'substrate_tap' tap contact drawn inside it`,
net VSS). That is the falsifiable half: a spec that cannot fail proves
nothing. The substrate control (issue #232) closes the gap the signoff
grader singles out: `substrate_tap`'s region is the n-well complement, a
caller assertion graded `checked_by_well_assertion` — the one tie whose
clean verdict otherwise rested on the caller's word — and the measured
control shows the assertion is falsifiable anyway (`klt erc` distinguishes
the removed tap from the NMOS source/drain diffusion that remains in the
asserted region, connected to the same VSS net: one `erc.missing_tie`
finding, `erc_status: violations`, no other rule fired). The issue's
suspected risk — that the leftover p-implant diffusion might satisfy the
tie — is thereby refuted by measurement, not assumption.
`gen_controls.py --check` (CI's `layouts` stage) rebuilds both streams.

Manifest: `evidence["11.analog"]` in `manifests/sg13g2-stdcells.json` cites
one group per cell — that cell's ERC report plus its item-4 LVS report
(`net_correspondence` pairs VDD and VSS since #73) — and
`manifests/signoff-report.*` are regenerated: **T1 13/22 at `5c444be`** (15/22 at `3d76ce2`, 16/22 at `b507f4f`; see below), with
`T1 #11 [analog]` `[MET]`, groups 4/4; `klt signoff --manifest
manifests/sg13g2-stdcells.json --check manifests/signoff-report.json` reads
`status: match`. The digital half of item 11 (`flow/erc-spec.json`, declares
no `ties[]`) is separate work, unchanged here.

Regenerated after merging `main` with the signoff build the PR report records
(klt `0.9.3.dev2843+g1a0d5954284b`). The T1 count stays 13/22, but only
because two grades traded places: `T1 #11 [analog]` is newly `[MET]`, and
`T1 #9 [analog]` reads `[UNMET]` `stale_evidence` — its inventory pins
`design/gen_netlists.py`, which changed on `main` after the item 9 envelope was
minted. That regression is not this PR's change (the file is byte-identical to
`main`); re-minting the item 9 envelope is separate work.

Superseded at the `3d76ce2` merge of `main`: `main`'s re-minted item 9
envelope landed in that merge, so at `3d76ce2` `T1 #9 [analog]` reads `[MET]`
again and `manifests/signoff-report.txt` records **T1 15/22 items met** (klt
`0.9.3.dev4116+ga9885c2c7fa3`). Item 11 analog newly `[MET]` is this PR's
contribution; the item 9 recovery is not. The paragraph above is kept as the
observation at `5c444be`.

Superseded again at the `b507f4f` merge of `main`: the regenerated report
records **T1 16/22 items met** (klt `0.9.3.dev4224+gcc049d4d9637`), with
`T1 #9 [analog]` still `[MET]` and `T1 #11 [analog]` `[MET]`, `groups: 4/4`.

Re-rendered at the `e037d3a` head merge of `main` (2026-11-24):
`manifests/signoff-report.json` and `manifests/signoff-report.txt` were both
produced in one pass by a single klt build (`0.9.3.dev5326+g7a0e2ff48fab`), so
the pair carries one provenance stamp. The report still records **T1 16/22
items met**, with `T1 #9 [analog]` `[MET]` and `T1 #11 [analog]` `[MET]`,
`groups: 4/4`; `klt signoff --check` reports `status: match`. This supersedes
the build named in the `b507f4f` paragraph above, which stays as the record of
that merge.

**Per-cell item 3 citations and the digital item 1 attestation (#534).**
`evidence["3.analog"]` now cites one pinned DRC report per configured cell, from
`drc/records/20261228-2304661/`; `tests/test_analog_drc_citations.py` fails on
a missing cell or pin, so a new cell needs its own report here.
`SHIPPED_DECK_RECORD` points at the same record. `evidence["1.digital"]` cites
`manifests/envelopes/item1.digital.attest.json`, attested from
`manifests/inventories/item1.digital.json`, which binds `rtl/add8.v`,
`flow/request-synth.json` and the netlist of
`flow/records/20261210-a2ba5ec/` by recorded digest. An edit to any of them
needs a re-synthesis record before re-attesting; the check itself runs no
synthesis or physical design tool.

## Resized output PMOS on the SG13CMOS5L NAND cells (issue #530)

The fixture `design/tests/fixtures/s5l_output_pmos.json` sets the output PMOS
of `s5l_nand3_1`, `s5l_nand3b_1` and `s5l_nand4_1` to 1680 nm
(`sizing.output_stage`). Each device is now two 840 nm fingers, as
2AMLogic/sg13cmos5l-stdcells decision record 0008 specifies, in the reference
netlist and in the drawing. The override also sets `keep_fingers`: a sized
device then does not take the NMOS's finger count when that would fold it
under 840 nm (`design/README.md`). Without the key the override shares the
gate's count as before, and these three cells do not place. NAND3 and
NAND3B then place with the existing three-input plan. NAND4 needed the
four-input plan to accept two-finger parallel devices, which chain on the
stage output instead of parting at every boundary.

All three fit the 3360 nm row at 420 nm pitch on one channel track, Metal1
only, at their baseline widths:

| Cell | Width, 1120 nm PMOS | Width, 1680 nm PMOS | Row height | NMOS channels (740 nm) | Output PMOS, reference | Output PMOS channels drawn |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| `s5l_nand3_1` | 4620 nm | 4620 nm | 3360 nm | 9 (3 devices x 3) | 3 devices, `w=1680n ng=2` | 6 x 840 nm |
| `s5l_nand3b_1` | 6300 nm | 6300 nm | 3360 nm | 10 (3 x 3, inverter 1) | 3 devices, `w=1680n ng=2` | 6 x 840 nm |
| `s5l_nand4_1` | 11340 nm | 11340 nm | 3360 nm | 16 (4 x 4) | 4 devices, `w=1680n ng=2` | 8 x 840 nm |

NAND3B's input inverter keeps `w=1120n ng=1` on the PMOS (one 1120 nm channel)
and 740 nm on the NMOS. Cell pins and device connectivity are unchanged.

Evidence, appended beside the unresized `folded-stack/` records, which stay as
they were: GDS and DRC reports in `drc/output-stage/`; reference netlists, LVS
requests and reports in `lvs/output-stage/`.

- Tool: klt `0.10.15.dev615+ga14b44f11295` (git `a14b44f11295`), KLayout
  `0.30.14`.
- Deck: `sg13cmos5l`, content hash `sha256:418c3ca2...` (in each report's
  `provenance.deck`), not the `sha256:fabcfa52...` of the `folded-stack/`
  reports. DRC is `clean`, 0 violations; `coverage.rules_checked` and
  `coverage.rules_skipped` in each report list what that does and does not
  cover. The curated deck is not a sign-off deck.
- LVS: `match`, 0 errors, device bodies `verified`, supplies `VDD`/`VSS` and
  NAND3B's inverter net `A_N_b` paired (`A_N_b` is also a layout label with no
  reference pin, as in the unresized report). Each report carries two
  `reference.parameter_dropped` warnings: `ng` is not compared on the
  parallel-combined devices. The finger counts above are therefore checked on
  the drawn geometry by
  `test_gen_layouts.py::OutputStageSizingLayout`, not by LVS.

Replay from the repository root (the generators prune their `--out` directory,
so each cell goes to scratch first):

```sh
probe=$(mktemp -d)
for cell in s5l_nand3_1 s5l_nand3b_1 s5l_nand4_1; do
  jq --arg c "$cell" '.cells |= map(select(.name == $c)) | .cells[0] as $x
    | .sizing.output_stage |= (with_entries(.key as $k | .value |= with_entries(
        select(.key == (if $k == "cells" then $x.name else $x.family end))))
      | with_entries(select(.value != {})))' \
    design/tests/fixtures/s5l_output_pmos.json > "$probe/$cell.json"
  python3 layout/gen_layouts.py --config "$probe/$cell.json" --out "$probe/gds-$cell"
  python3 design/gen_netlists.py --config "$probe/$cell.json" --out "$probe/net-$cell"
  cmp "$probe/gds-$cell/$cell.gds" layout/drc/output-stage/$cell.gds
  cmp "$probe/net-$cell/$cell.spice" layout/lvs/output-stage/$cell.spice
  klt drc --check layout/drc/output-stage/$cell.json --rerun   # status: match
  klt lvs --check layout/lvs/output-stage/$cell.json --rerun   # status: match
done
```

Regenerating and signing off the consumer library stays with
2AMLogic/sg13cmos5l-stdcells#222.
