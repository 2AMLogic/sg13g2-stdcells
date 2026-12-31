#!/usr/bin/env python3
"""PDK-independent static-CMOS cell layout generator (netlist + config -> GDS).

Usage: gen_layouts.py --config CONFIG.json [--out DIR] [--check]

Default mode (re)writes one `<cell>.gds` per config cell under --out (default:
`<config dir>/gds`). `--check` regenerates in memory and exits 1 on any
difference against the files on disk (changed, missing, or stray `.gds`).
Output is byte-deterministic (own GDSII writer, zero timestamps, fixed
ordering), so the check is a byte compare. Exit 2 means the config is invalid;
exit 3 means a cell cannot be placed, or that its finished drawing would break
one of the config's own width or space rules (the reason is named, and no
partial GDS is written for any cell). Where a config sets the optional keys
of issue #494 (`routing_grid_nm`, `nwell_to_edges`, `cont_to_poly_nm`,
`m1_enc_cont_nm`, `m1_min_area_nm2`; contract in layout/README.md), the gate
pitch and the pin grid are two settings, and the finished shapes are measured
against the maximal SG13G2 deck's contact-to-gate, Metal1 endcap-enclosure
and minimum-area rules too.

A cell with the key `stage_order` takes the maze-routed plan of maze.py
instead of the placement model below (issue #496; `_layout_routed`).

The devices come from design/gen_netlists.py (`build`), a `sizing.output_stage`
override included, so layout and netlist agree by construction. The engine
holds no PDK constants: row height, pitch, layer map and every design rule come
from the config's `layout` object (contract in layout/README.md).

Placement model (deliberately small; anything outside it is a named failure):
  * one NMOS diffusion strip (bottom) and one PMOS strip (top), one gate
    column per finger, diffusion shared between neighbouring devices; a device
    of F fingers is F adjacent columns alternating source/drain, joined by a
    poly bridge below the NMOS diffusion and given one gate contact. The NMOS
    and PMOS device share the netlist's common finger count when their widths
    admit the same split on the grid. Otherwise the shorter device occupies
    the first columns of the block, with its tail diffusion net continuing
    under the remaining columns. Poly there clears its diffusion. Extra PMOS
    fingers connect to the common gate via a bridge above the PMOS strip;
  * a strip may hold devices of different drawn finger widths: it is one merged
    polygon whose outer edge is fixed (the NMOS strip grows up, the PMOS strip
    grows down) and whose channel-facing edge steps at the device boundary. A
    valley in that profile leaves a re-entrant notch whose opening in each
    drawn layer is the short run's width minus two overhangs; the
    diffusion/implant space-or-notch rules tolerate it only when the shapes
    merge (opening <= 0) or the opening clears that layer's space minimum, so
    a valley that falls into some layer's forbidden band is a named failure
    rather than a drawn shape. So is a step whose side edge lies under a
    gate: the taller run reaches past the node it shares with the shorter
    one, and where a gate lies within that reach two diffusion heights lie
    under it, which the finished-drawing check refuses;
  * the strips are ordered so each is one or more chains of devices sharing a
    source/drain net, and both orderings have the same gate-net sequence, with
    aligned column blocks. Neighbouring chains are separated by
    a diffusion break: a gap whose width comes from the config's activ and
    PMOS-implant space rules plus the enclosures that overhang it. Both strips
    widen at the union of their break positions to keep gate blocks aligned.
    A strip whose chain continues through the other's break bridges the gap
    with its diffusion, while the strip that breaks parts there; the n-well always bridges (one well, one tap per
    cell). A net the break splits is re-joined in Metal1 on a channel track.
    Fewest breaks first, so a cell that places as single chains keeps its
    ordering and its committed GDS;
  * Metal1 only: VSS/VDD rails on the row edges, vertical stubs from diffusion
    contacts, at most `channel_tracks` horizontal tracks between the strips
    for nets that need joining, one gate contact pad per input. A gate whose
    net is also driven from diffusion (a multi-stage cell's internal net) is a
    terminal of that route, not a standalone pad: its pad grows into a riser
    down to the net's track, the track grows out to meet it, and nets that
    need a riser take the topmost tracks so a riser crosses no other track;
    a four-device folded series stack can instead group its internal nets on
    alternating edges of the active strip, with one Metal1 strap per net, and
    so can a two-device folded stack whose parallel devices are folded too:
    there the stage output's one run takes the channel side facing the
    parallel strip and the stack's input pads take the other side, and a
    folded output inverter straps its output islands on the channel-facing
    row of each strip, one bar joining the two in the first column. Without
    any inverter the two-device stack is a single-stage cell whose pin is
    the stage output: the pin straps on the rail-facing row of the stack
    strip and the junction on the channel-facing one, across the break that
    parts the two stack devices, and the pin's one run takes the channel
    side holding the most of the parallel strip's pin nodes, the input pads
    the other side. An input
    inverter can instead drive a pad in the break next to the stack, sharing
    a track with the stage output over disjoint spans. Alternating straps
    also work for a three-device stack beside single-finger parallel devices,
    whose odd fold chains the stack without a break and starts the
    alternation on the channel-facing edge, so the rail net keeps the
    rail-facing one -- a folded output inverter beside it straps and joins
    its output the same way; and so can that stack without the inverter,
    whose stage output is the cell pin: each strip straps its own pin nodes
    on its channel-facing row and one bar joins the two in the first column,
    an odd fold chaining the stack and an even fold parting it at every
    boundary. An input inverter beside that stack keeps the pin's bar and
    has the track to itself, from its drains to a pad in the break next to
    the gate it drives. A single-stage series-parallel network straps the
    same way in both strips, pin on the rail-facing row and junction on the
    channel-facing one, and the pin's device between the same two nets sits
    in shorter columns past a break: its pin nodes are islands of the pin's
    one channel run, which takes the channel side facing that strip. With an
    output inverter the inverter comes first, parted from the network by a
    break: the run ends at the inverter's gate pad and the cell pin is the
    inverter's drain, its two nodes joined by a bar through the first
    column, over two straps on the channel-facing rows when it is folded.
    Two such series chains from the pin to the rail strap the same way, and
    where, across a break, another net's node takes a strap's row between
    two of the strap's nodes the strap parts there: each part is its own
    strap and, for the pin, its own terminal of the one channel run, whose
    riser leaves at the first end that no junction's strap crosses; a
    junction whose strap would part is a named failure. Beside a direct
    device of one finger, over a complement of one odd fold, the chain
    strip's rail-side devices turn their rail outward and the complement
    takes the pin and its outer junction on the channel-facing row, its
    rail and inner junction on the rail-facing one.
    Two such chains selected by one input (MUX2) take the select inverter
    between them. Its two drains join through the gate poly of the device it
    drives, not in Metal1: each drain has a bar to a contact on a poly stem
    in the break beside that gate, so the stage output's run and the other
    strip's junction strap pass over the join;
  * one well tap (n-well tie to VDD, under the VDD rail) and one substrate tap
    (p-substrate tie to VSS, under the VSS rail) per cell, so the extracted
    device bodies land on VDD/VSS instead of a synthesized well/substrate net.
    The n-well is extended above the row to enclose the well tie. With
    `tap_column_nm` (issue #529; either plan) both ties sit instead in a column
    at the cell's left edge, each beside its own strip and strapped to its rail,
    so no tie meets a mirrored row; the PMOS implant and the n-well then reach
    the top edge and the right edge.
"""
import argparse
import bisect
import heapq
import itertools
import json
import math
import pathlib
import struct
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "design"))
import gen_netlists as gn  # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import maze  # noqa: E402

LAYER_KEYS = ("nwell", "activ", "gatpoly", "psd", "nsd", "cont", "metal1", "metal1_label")
RULE_KEYS = (
    "poly_width_nm", "poly_space_nm", "poly_endcap_nm", "poly_to_activ_nm", "cont_nm", "cont_space_nm",
    "activ_enc_cont_nm", "poly_enc_cont_nm", "m1_width_nm", "m1_space_nm",
    "rail_width_nm", "nwell_enc_pactiv_nm", "nwell_enc_nactiv_nm", "activ_space_nm",
    "sd_enc_activ_nm", "psd_space_nm", "nwell_space_nm",
)
LAYOUT_INT_KEYS = ("row_height_nm", "gate_pitch_nm", "channel_tracks", "n_diff_y0_nm", "p_diff_top_margin_nm")
# Opt-in, so a config that omits them keeps its committed bytes (issue #494):
# the routing grid (spec 0001 rows 2 and 4) defaults to the gate pitch, and
# the three rules are ones the maximal SG13G2 deck asks for and the curated
# one does not model: Cnt.f, M1.c1 and M1.d. `nwell_to_edges` is a flag.
OPTIONAL_LAYOUT_KEYS = ("routing_grid_nm", "tap_column_nm", "cell_width_step_nm")
OPTIONAL_RULE_KEYS = ("cont_to_poly_nm", "m1_enc_cont_nm", "m1_min_area_nm2", "tap_implant_enc_nm",
                      "psd_min_area_nm2", "well_tie_min_height_nm",
                      "nwell_edge_strip_nm", "row_edge_setback_nm")
# Issue #529: `tap_column_nm` moves both body ties off the rails into a column
# that much wider at the cell's left edge, so nothing but Metal1 and the PMOS
# implant and n-well (both drawn to the row edge) meets a mirrored row. Poly
# stops short of both row edges.
# `tap_implant_enc_nm` is the tie implant's reach past the tie diffusion, apart
# from `sd_enc_activ_nm`; `cell_width_step_nm` rounds the cell width up.
# `psd_min_area_nm2` (issue #539) is pSD.k, the p+ implant's minimum area: the
# substrate tie's implant is a polygon on its own, and a short NMOS strip can
# leave it under the minimum at any enclosure the column fits.
# `well_tie_min_height_nm` (issue #545) keeps the well tie at least that tall on
# a short PMOS strip, growing it toward the channel, and draws the n-well bottom
# as under a PMOS strip that tall: Act.d, the diffusion's minimum area, and one
# well line with the neighbouring cells (NW.d at a step between them).
# `nwell_edge_strip_nm` (issue #550) is the other side of that line: a PMOS
# strip taller than it keeps the well tie, and the part of the n-well and PMOS
# implant that runs to the cell edges, at that height, and the deeper part of
# both stands back from the side edges around the strip itself (maze plan
# only), widening the cell until it stands half a well space in from the right
# edge, as it must beside a mirrored copy (NW.b).
# `row_edge_setback_nm` (issue #570; maze plan with `tap_column_nm` only) ends
# the n-well that far under the top row edge and stops the PMOS implant at its
# enclosure of the strip, so neither layer meets the mirrored row's at any x
# offset: at half a well space, the two rows' wells stand a whole space apart.


def routing_grid_nm(lay):
    """The grid every pin label sits on (spec 0001 rows 2 and 4): the config's
    `routing_grid_nm`, or the gate pitch when it names none."""
    return lay.get("routing_grid_nm", lay["gate_pitch_nm"])


def _grid_points(rect, grid):
    """Every (x, y) on multiples of `grid` inside or on the edge of `rect`."""
    x0, y0, x1, y1 = rect
    return [(x, y) for x in range(-(-x0 // grid) * grid, x1 + 1, grid)
            for y in range(-(-y0 // grid) * grid, y1 + 1, grid)]


class PlaceError(Exception):
    """A cell cannot be placed by this generator; the message names why."""


class _TrackFitError(PlaceError):
    """A track-count or track-height refusal that shared-height tracks or an
    alternative strip pairing may resolve."""


class _DrawnRuleError(PlaceError):
    """A finished drawing that breaks one of the config's own rules."""


# ---------------------------------------------------------------- config
def _posint(v):
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


def validate_layout(config):
    """Raise ValueError on a malformed `layout` block; return it."""
    lay = config.get("layout")
    if not isinstance(lay, dict):
        raise ValueError("config needs a 'layout' object")
    for k in LAYOUT_INT_KEYS:
        if not _posint(lay.get(k)):
            raise ValueError(f"layout.{k} missing or not a positive int")
    layers = lay.get("layers")
    if not isinstance(layers, dict):
        raise ValueError("layout.layers missing")
    for k in LAYER_KEYS:
        v = layers.get(k)
        ok = isinstance(v, list) and len(v) == 2 and all(isinstance(x, int) and not isinstance(x, bool) and 0 <= x < 32768 for x in v)
        if not ok:
            raise ValueError(f"layout.layers.{k} must be [layer, datatype]")
    rules = lay.get("rules")
    if not isinstance(rules, dict):
        raise ValueError("layout.rules missing")
    for k in RULE_KEYS:
        if not _posint(rules.get(k)):
            raise ValueError(f"layout.rules.{k} missing or not a positive int")
    for k in OPTIONAL_LAYOUT_KEYS:
        if k in lay and not _posint(lay[k]):
            raise ValueError(f"layout.{k} must be a positive int")
    for k in OPTIONAL_RULE_KEYS:
        if k in rules and not _posint(rules[k]):
            raise ValueError(f"layout.rules.{k} must be a positive int")
    if ("tap_column_nm" in lay) != ("tap_implant_enc_nm" in rules):
        raise ValueError("layout.tap_column_nm and layout.rules.tap_implant_enc_nm go together")
    if "nwell_edge_strip_nm" in rules:
        if "tap_column_nm" not in lay:
            raise ValueError("layout.rules.nwell_edge_strip_nm needs layout.tap_column_nm")
        if rules.get("well_tie_min_height_nm", 0) > rules["nwell_edge_strip_nm"]:
            raise ValueError("layout.rules.well_tie_min_height_nm may not exceed nwell_edge_strip_nm")
    if "row_edge_setback_nm" in rules and "tap_column_nm" not in lay:
        raise ValueError("layout.rules.row_edge_setback_nm needs layout.tap_column_nm")
    # These move drawn edges across the whole cell, contacts included.
    grid = gn.grid_nm(config.get("process") or {})
    for where, obj, k in (("layout", lay, "tap_column_nm"), ("layout", lay, "cell_width_step_nm"),
                          ("layout.rules", rules, "tap_implant_enc_nm"),
                          ("layout.rules", rules, "well_tie_min_height_nm"),
                          ("layout.rules", rules, "nwell_edge_strip_nm"),
                          ("layout.rules", rules, "row_edge_setback_nm")):
        if k in obj and obj[k] % grid:
            raise ValueError(f"{where}.{k} must be a multiple of the {grid} nm grid")
    if "nwell_to_edges" in lay and not isinstance(lay["nwell_to_edges"], bool):
        raise ValueError("layout.nwell_to_edges must be true or false")
    if lay["gate_pitch_nm"] % 2:
        raise ValueError("layout.gate_pitch_nm must be even (node centres sit on half pitches)")
    if rules["poly_width_nm"] % 2:
        raise ValueError("layout.rules.poly_width_nm must be even (a gate stripe is centred on its column)")
    return lay


def validate(config):
    gn.validate(config)
    validate_layout(config)
    return config


# ---------------------------------------------------------------- ordering
def end_net(l, r, fingers):
    """Net at the far end of a device whose `fingers` columns alternate l, r, l, ..."""
    return r if fingers % 2 else l


def _step_options(devs, i, tail):
    """The orientations device i can take given the previous chain's `tail`
    net (None before the first device): (left, right, starts_new_chain)."""
    d = devs[i]
    if tail is None:
        return [(d[1], d[3], False), (d[3], d[1], False)]
    out = []
    if tail in (d[1], d[3]):
        l, r = (d[1], d[3]) if tail == d[1] else (d[3], d[1])
        out.append((l, r, False))
    for l, r in ((d[1], d[3]), (d[3], d[1])):
        if l != tail:
            out.append((l, r, True))
    return out


def _tail(order, devs):
    """The net the last placed device ends on (where a continuation shares)."""
    i, l, r = order[-1]
    return end_net(l, r, devs[i][5])


def _group_by_gate(ndevs, pdevs):
    """Each gate net as (n_indices, p_indices): the positions, in each strip,
    of the devices it drives."""
    gates = {}
    for i, d in enumerate(ndevs):
        gates.setdefault(d[2], ([], []))[0].append(i)
    for i, d in enumerate(pdevs):
        gates.setdefault(d[2], ([], []))[1].append(i)
    return gates


def _pairings(ndevs, pdevs, budget, cap):
    """Every pairing of the two strips as
    (n_order, n_breaks, p_order, p_breaks) whose gate-net sequence matches
    position by position and whose union of break positions (a break in
    either strip shifts the columns of both, so the union is what costs
    width) has at most `budget` entries. Returns None if `cap` search steps
    are exhausted first: a bounded miss is a quality loss (a wider pairing
    still exists), never a correctness one, so the caller may fall back to
    the greedy pairing. At budget 0 the result set is exactly the single-chain
    model's, and the caller's key keeps that model's pick."""
    n = len(ndevs)
    gates = _group_by_gate(ndevs, pdevs)
    out = []
    steps = [0]

    def extend(k, nord, pord, used_n, used_p, nbrk, pbrk, break_count):
        steps[0] += 1
        if steps[0] > cap:
            raise _SearchExhausted
        if k == n:
            out.append((list(nord), tuple(nbrk), list(pord), tuple(pbrk)))
            return
        ntail = _tail(nord, ndevs) if nord else None
        ptail = _tail(pord, pdevs) if pord else None
        for g in sorted(gates):
            nis, pis = gates[g]
            for i in nis:
                if i in used_n:
                    continue
                for nopt in _step_options(ndevs, i, ntail):
                    for j in pis:
                        if j in used_p:
                            continue
                        for popt in _step_options(pdevs, j, ptail):
                            next_break_count = break_count + (nopt[2] or popt[2])
                            if next_break_count > budget:
                                continue
                            nord.append((i, nopt[0], nopt[1]))
                            pord.append((j, popt[0], popt[1]))
                            used_n.add(i)
                            used_p.add(j)
                            extend(k + 1, nord, pord, used_n, used_p,
                                   nbrk + (k,) if nopt[2] else nbrk,
                                   pbrk + (k,) if popt[2] else pbrk, next_break_count)
                            used_p.discard(j)
                            used_n.discard(i)
                            pord.pop()
                            nord.pop()

    try:
        extend(0, [], [], set(), set(), (), (), 0)
    except _SearchExhausted:
        return None
    return out


class _SearchExhausted(Exception):
    pass


def _greedy_pairing(ndevs, pdevs):
    """A deterministic first-fit pairing for strips too large to search: at
    each position the lowest gate net and device indices win, and each strip
    continues its chain where an orientation allows it, breaking otherwise.
    When a gate's NMOS and PMOS devices share the same mixed finger-count
    multiset, sub-bucket by finger count so equal-finger devices pair across
    strips without splitting the gate group."""
    gates = _group_by_gate(ndevs, pdevs)
    buckets = []
    for g in sorted(gates):
        nis, pis = gates[g]
        nf = sorted(ndevs[i][5] for i in nis)
        pf = sorted(pdevs[j][5] for j in pis)
        if nf == pf and len(set(nf)) > 1:
            for f in sorted(set(nf)):
                buckets.append(([i for i in nis if ndevs[i][5] == f],
                                [j for j in pis if pdevs[j][5] == f]))
        else:
            buckets.append((nis, pis))

    def first_fit(devs, side, tail, used):
        """The lowest unused device of the lowest bucket that has one, in the
        first orientation that continues the chain, or in the first
        orientation at all when only breaking ones remain."""
        for pair in buckets:
            live = [i for i in pair[side] if i not in used]
            if not live:
                continue
            breaking = None
            for i in live:
                for opt in _step_options(devs, i, tail):
                    if not opt[2]:
                        return i, opt[0], opt[1], False
                    if breaking is None:
                        breaking = (i, opt[0], opt[1])
            return (*breaking, True)

    nord, pord, nbrk, pbrk = [], [], (), ()
    used_n, used_p = set(), set()
    for k in range(len(ndevs)):
        i, nl, nr, nnew = first_fit(ndevs, 0, _tail(nord, ndevs) if nord else None, used_n)
        j, pl, pr, pnew = first_fit(pdevs, 1, _tail(pord, pdevs) if pord else None, used_p)
        nord.append((i, nl, nr))
        pord.append((j, pl, pr))
        used_n.add(i)
        used_p.add(j)
        nbrk = nbrk + (k,) if nnew else nbrk
        pbrk = pbrk + (k,) if pnew else pbrk
    return nord, nbrk, pord, pbrk


MAX_LAYOUT_ATTEMPTS = 16


def _break_count(pairing):
    return len(set(pairing[1]).union(pairing[3]))


def _gate_run_starts(gates):
    return [pos for pos, g in enumerate(gates) if pos == 0 or gates[pos - 1] != g]


def _split_gates(pairing, ndevs):
    """Gate nets whose devices are not all side by side in the gate order: the
    split nets a poly bridge cannot join (issue #386). 0 for any cell without
    a repeated gate net, so the preference leaves every such cell's pick alone."""
    gates = [ndevs[i][2] for i, _, _ in pairing[0]]
    starts = _gate_run_starts(gates)
    return len(starts) - len({gates[pos] for pos in starts})


def _pairing_key(pairing, ndevs=None):
    a, abrk, b, bbrk = pairing
    return ((_split_gates(pairing, ndevs) if ndevs else 0),
            len(abrk) + len(bbrk),
            tuple(i for i, _, _ in a), tuple(i for i, _, _ in b),
            tuple(l for _, l, _ in a), tuple(l for _, l, _ in b),
            abrk, bbrk)


def order_strips(ndevs, pdevs):
    """Yield aligned strip pairings in preference order, up to MAX_LAYOUT_ATTEMPTS.

    Both strips widen at every distinct break position. Finish one break
    budget before searching the next, retaining the original tie-breaks
    within each budget. The first draw therefore keeps the original bytes
    whenever the preferred pairing places.
    """
    if len(ndevs) != len(pdevs):
        raise PlaceError(f"{len(ndevs)} NMOS vs {len(pdevs)} PMOS devices: gate columns cannot pair up")
    if sorted(d[2] for d in ndevs) != sorted(d[2] for d in pdevs):
        raise PlaceError("no NMOS/PMOS strip orderings share one gate-net sequence (gate nets cannot align in columns)")
    remaining = MAX_LAYOUT_ATTEMPTS
    for budget in range(max(1, len(ndevs))):
        cand = _pairings(ndevs, pdevs, budget, cap=300_000) if budget < 9 else None
        if cand is None:
            greedy = _greedy_pairing(ndevs, pdevs)
            if _break_count(greedy) >= budget:  # otherwise tried at a completed budget
                yield greedy
            return
        # _pairings admits smaller break counts too. Those draws already failed.
        level = (pairing for pairing in cand if _break_count(pairing) == budget)
        best = heapq.nsmallest(remaining, level, key=lambda p: _pairing_key(p, ndevs))
        yield from best
        remaining -= len(best)
        if not remaining:
            return


def _channel_capacity(track_base, gate_pad_y, R):
    """The number of horizontal Metal1 track heights the channel holds between
    the track floor `track_base` and the gate pads at `gate_pad_y`: each track
    is a wire of m1_width_nm cleared by m1_space_nm above it, so the pitch is
    width plus spacing. 0 when even the first track does not fit."""
    return max(0, (gate_pad_y - track_base) // (R["m1_width_nm"] + R["m1_space_nm"]))


def _shared_tracks(need, driven, net_m1, track_base, gate_pad_y, lay, R):
    """Assign horizontal tracks allowing nets with disjoint diffusion spans to
    share one track height (separated by at least m1_space_nm). Returns a
    {net: (y0, y1)} map if all `need` nets fit within the channel track budget
    and height, else None."""
    mw, ms = R["m1_width_nm"], R["m1_space_nm"]
    step = mw + ms
    max_fit = min(lay["channel_tracks"], _channel_capacity(track_base, gate_pad_y, R))
    if max_fit == 0:
        return None
    spans = {}
    for net in need:
        xs = [(r[0] + r[2]) // 2 for r, _ in net_m1[net]]
        spans[net] = (min(xs) - mw // 2, max(xs) - mw // 2 + mw)
    groups = []  # [right_edge, [net, ...]]
    for net in sorted(need, key=lambda n: (spans[n][0], spans[n][1], n)):
        x0, x1 = spans[net]
        for g in groups:
            if g[0] + ms <= x0:
                g[0] = x1
                g[1].append(net)
                break
        else:
            groups.append([x1, [net]])
    if len(groups) > max_fit:
        return None
    # Place groups containing driven nets on the topmost track heights so a
    # driven-gate riser crosses no other net's track.
    groups.sort(key=lambda g: (any(n in driven for n in g[1]), sorted(g[1])))
    tracks = {}
    for t, (_, nets) in enumerate(groups):
        y0 = track_base + t * step
        for net in nets:
            tracks[net] = (y0, y0 + mw)
    return tracks


# ---------------------------------------------------------------- geometry
class Shapes:
    def __init__(self):
        self.boxes = []   # (layername, x0, y0, x1, y1)
        self.labels = []  # (layername, x, y, text)

    def box(self, layer, x0, y0, x1, y1):
        self.boxes.append((layer, min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))


def _overlap_or_close(a, b, gap):
    return not (a[2] + gap <= b[0] or b[2] + gap <= a[0] or a[3] + gap <= b[1] or b[3] + gap <= a[1])


# The rules a finished drawing is measured against: (rule key, layer, the layer
# its edges face). None faces the layer's own far edge: a width. An optional
# key (OPTIONAL_RULE_KEYS) is measured only where the config names it.
DRAWN_RULES = (
    ("poly_width_nm", "gatpoly", None), ("m1_width_nm", "metal1", None), ("cont_nm", "cont", None),
    ("poly_space_nm", "gatpoly", "gatpoly"), ("m1_space_nm", "metal1", "metal1"),
    ("cont_space_nm", "cont", "cont"), ("activ_space_nm", "activ", "activ"),
    ("psd_space_nm", "psd", "psd"), ("nwell_space_nm", "nwell", "nwell"),
    ("poly_to_activ_nm", "gatpoly", "activ"), ("cont_to_poly_nm", "cont", "gatpoly"),
)


def _closest_facing(a, b, xs, ys):
    """The least distance from an edge of `a` to an edge of `b` that faces it
    from the right or from above, as (squared distance, x, y), else None.

    `a` and `b` are rows of covered cells: cell [j][i] ends at xs[i] and ys[j],
    and the outermost cells are open-ended. Edges that overlap along their
    length are a run apart in some row or column; the others are nearest at
    their corners."""
    found = []
    for turned, rows_a, rows_b, us, vs in ((False, a, b, xs, ys), (True, list(zip(*a)), list(zip(*b)), ys, xs)):
        for v, ra, rb in zip(vs, rows_a, rows_b):
            end = None
            for i, u in enumerate(us):
                if ra[i] and not ra[i + 1]:
                    end = u
                if end is not None and rb[i + 1] and not rb[i]:
                    found.append(((u - end) ** 2, *((v, end) if turned else (end, v))))
    # A corner of `a` and the opposite corner of `b`, up to the right of it
    # and, with the rows read downwards, down to the right.
    for rows_a, rows_b, vs in ((a, b, ys), (a[::-1], b[::-1], ys[::-1])):
        tops, bottoms = [], []
        for j, v in enumerate(vs):
            for i, u in enumerate(xs):
                if rows_a[j][i] and not rows_a[j][i + 1] and not rows_a[j + 1][i]:
                    tops.append((u, v))
                if rows_b[j + 1][i + 1] and not rows_b[j + 1][i] and not rows_b[j][i + 1]:
                    bottoms.append((u, v))
        found.extend(((u2 - u) ** 2 + (v2 - v) ** 2, u, v) for u, v in tops for u2, v2 in bottoms
                     if u <= u2 and (v <= v2 if vs is ys else v2 <= v))
    return min(found, default=None)


def _gate_over_step(gate, diff, xs, ys):
    """The first side edge of the merged diffusion `diff` that the merged poly
    `gate` covers, as (x, y0, y1), else None.

    Both are grids of covered cells as `_drawn_rule_violation` builds them:
    cell [j][i] ends at xs[i] and ys[j]. A gate covers a side edge where it
    lies over both cells a column boundary parts and the diffusion is under
    one of them only: two diffusion heights lie under that gate. The y range
    is the covered part of the edge, in whole rows."""
    def covered(j, i):
        return gate[j][i] and gate[j][i + 1] and diff[j][i] != diff[j][i + 1]

    for i in range(1, len(xs)):
        for j in range(1, len(ys)):
            if not covered(j, i):
                continue
            top = j
            while top > 1 and covered(top - 1, i):
                top -= 1
            bottom = j + 1
            while bottom < len(ys) and covered(bottom, i):
                bottom += 1
            return xs[i], ys[top - 1], ys[bottom - 1]
    return None


def _drawn_rule_violation(boxes, R):
    """The first of DRAWN_RULES the merged shapes of `boxes` break, described,
    else None. A space is also a notch: two edges of one polygon count.
    Refused too, though it is no width or space: a gate covering a side edge
    of the merged diffusion, where the taller of two neighbouring runs reaches
    under the gate beside the shorter (issue #495). It is measured with
    poly_to_activ_nm, on the same merged shapes."""
    for key, layer, other in DRAWN_RULES:
        if key not in R:
            continue
        rects = {name: [b[1:] for b in boxes if b[0] == name] for name in (layer, other)}
        edges = [r for rs in rects.values() for r in rs]
        xs, ys = (sorted({r[k] for r in edges for k in (axis, axis + 2)}) for axis in (0, 1))
        col, row = ({v: i for i, v in enumerate(vs, 1)} for vs in (xs, ys))
        cover = {}
        for name, rs in rects.items():
            cover[name] = grid = [[False] * (len(xs) + 1) for _ in range(len(ys) + 1)]
            for x0, y0, x1, y1 in rs:
                for j in range(row[y0], row[y1]):
                    grid[j][col[x0]:col[x1]] = [True] * (col[x1] - col[x0])
        a = cover[layer]
        if other is None:  # a width is the space between the uncovered sides
            a = [[not c for c in cells] for cells in a]
        b = a if other in (None, layer) else cover[other]
        hits = [_closest_facing(a, b, xs, ys)] + ([] if b is a else [_closest_facing(b, a, xs, ys)])
        hit = min((h for h in hits if h), default=None)
        if hit and hit[0] < R[key] ** 2:
            what = f"{layer} width" if other is None else f"{layer} space" + (f" to {other}" if other != layer else "")
            return f"the finished {what} is {hit[0] ** 0.5:.4g} nm at ({hit[1]}, {hit[2]}), under {key}={R[key]} nm"
        if (layer, other) == ("gatpoly", "activ"):
            step = _gate_over_step(a, b, xs, ys)
            if step:
                return (f"the finished diffusion has a side edge at x {step[0]} nm over y {step[1]}..{step[2]} nm "
                        "under a gate: two diffusion heights lie under one gate")
    return None


def _abutment_violation(boxes, m1, W, H, R, supplies):
    """What a W x H cell breaks beside a copy of itself, described, else None.
    The copy stands in the same row (moved, or mirrored about either side edge)
    or in a mirrored row (mirrored about either rail). `m1` is every Metal1
    rectangle as (net, rect). Across an edge no poly, diffusion or contact may
    touch, Metal1 may touch only on one supply net, psd may not overlap nsd,
    and the merged shapes of the two keep DRAWN_RULES."""
    for case, sx, dx, sy, dy in (("in a row", 1, W, 1, 0), ("mirrored at the right edge", -1, 2 * W, 1, 0),
                                 ("mirrored at the left edge", -1, 0, 1, 0), ("across the VSS rail", 1, 0, -1, 0),
                                 ("across the VDD rail", 1, 0, -1, 2 * H)):
        def image(r):
            xs, ys = sorted((sx * r[0] + dx, sx * r[2] + dx)), sorted((sy * r[1] + dy, sy * r[3] + dy))
            return xs[0], ys[0], xs[1], ys[1]

        def touch(a, b):
            return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]

        copies = [(b[0], *image(b[1:])) for b in boxes]
        for a in boxes:
            for b in copies:
                if a[0] == b[0] and a[0] in ("gatpoly", "activ", "cont") and touch(a[1:], b[1:]):
                    return f"{case}, {a[0]} joins the neighbour's at {a[1:]}"
                if {a[0], b[0]} == {"psd", "nsd"} and _overlap_or_close(a[1:], b[1:], 0):
                    return f"{case}, {a[0]} overlaps the neighbour's {b[0]} at {a[1:]}"
        for net, a in m1:
            for other, b in m1:
                if touch(a, image(b)) and not (net == other and net in supplies):
                    return f"{case}, metal1 of {net} joins the neighbour's {other} at {a}"
        broken = _drawn_rule_violation(boxes + copies, R)
        if broken:
            return f"{case}, {broken}"
    return None


def _rect_area(r):
    return (r[2] - r[0]) * (r[3] - r[1])


def _covered(rects, rect):
    """Whether the union of `rects` covers every point of `rect`: the plane is
    cut at every edge, and each cell of the cut must lie in one rectangle."""
    x0, y0, x1, y1 = rect
    xs = sorted({x0, x1} | {r[k] for r in rects for k in (0, 2) if x0 < r[k] < x1})
    ys = sorted({y0, y1} | {r[k] for r in rects for k in (1, 3) if y0 < r[k] < y1})
    return all(any(r[0] <= a and c <= r[2] and r[1] <= b and d <= r[3] for r in rects)
               for a, c in zip(xs, xs[1:]) for b, d in zip(ys, ys[1:]))


def _m1_enclosure_violation(boxes, enc):
    """The first contact the merged Metal1 encloses by less than `enc` on more
    sides than the endcap rule allows (M1.c1), else None. A contact on a wire
    is held by three of its four sides, or by two opposite ones: the side a
    wire leaves on, and the two a wire passes through it on, may be flush."""
    metal = [b[1:] for b in boxes if b[0] == "metal1"]
    for b in boxes:
        if b[0] != "cont":
            continue
        x0, y0, x1, y1 = b[1:]
        sides = {"left": (x0 - enc, y0, x0, y1), "right": (x1, y0, x1 + enc, y1),
                 "bottom": (x0, y0 - enc, x1, y0), "top": (x0, y1, x1, y1 + enc)}
        held = {side for side, strip in sides.items() if _covered(metal, strip)}
        if len(held) < 3 and held not in ({"left", "right"}, {"bottom", "top"}):
            loose = ", ".join(s for s in sides if s not in held)
            return (f"the finished Metal1 holds the contact at ({x0}, {y0}) by {enc} nm on "
                    f"{len(held)} side(s) only, flush on {loose}, under m1_enc_cont_nm={enc} nm")
    return None


def _m1_area_violation(boxes, minimum):
    """The first isolated polygon of the merged Metal1 under `minimum` area
    (M1.d), else None. Rectangles are merged on the cut plane of their edges,
    so touching pieces of one net are one polygon, whatever drew them."""
    rects = [b[1:] for b in boxes if b[0] == "metal1"]
    xs = sorted({r[k] for r in rects for k in (0, 2)})
    ys = sorted({r[k] for r in rects for k in (1, 3)})
    col = {v: i for i, v in enumerate(xs)}
    row = {v: i for i, v in enumerate(ys)}
    grid = [[False] * len(xs) for _ in ys]
    for x0, y0, x1, y1 in rects:
        for j in range(row[y0], row[y1]):
            grid[j][col[x0]:col[x1]] = [True] * (col[x1] - col[x0])
    seen = [[False] * len(xs) for _ in ys]
    for j0 in range(len(ys) - 1):
        for i0 in range(len(xs) - 1):
            if not grid[j0][i0] or seen[j0][i0]:
                continue
            area, stack, left = 0, [(j0, i0)], (xs[i0], ys[j0])
            seen[j0][i0] = True
            while stack:
                j, i = stack.pop()
                area += (xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j])
                left = min(left, (xs[i], ys[j]))
                for dj, di in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    k, h = j + dj, i + di
                    if 0 <= k < len(ys) - 1 and 0 <= h < len(xs) - 1 and grid[k][h] and not seen[k][h]:
                        seen[k][h] = True
                        stack.append((k, h))
            if area < minimum:
                return (f"the finished Metal1 polygon at ({left[0]}, {left[1]}) is {area} nm2, "
                        f"under m1_min_area_nm2={minimum}")
    return None


def _dev_at(order, devs_, cols_, c):
    """The (folded) device drawn in column `c` of a strip."""
    return devs_[order[cols_[c]][0]]


def _dev_desc(d):
    """A device's fingered geometry, for failure messages.

    The layout uses the finger counts from the netlist generator."""
    return (f"{d[0].upper()}MOS on gate {d[2]} ({d[5]} finger{'' if d[5] == 1 else 's'} "
            f"of {d[4] // d[5]} nm)")


def _strip_profile(order, devs_, cols_):
    """Drawn finger width per column: the strip's height profile."""
    return [d[4] // d[5] for d in (_dev_at(order, devs_, cols_, c) for c in range(len(cols_)))]


def _runs(prof, brk=()):
    """Maximal spans of equal-height columns as [first column, last column,
    height], also cut at the column boundaries in `brk`: the drawing emits one
    rectangle per span, and a break boundary always ends one."""
    out = []
    for c, h in enumerate(prof):
        if out and out[-1][2] == h and out[-1][1] == c - 1 and c not in brk:
            out[-1][1] = c
        else:
            out.append([c, c, h])
    return out


def _notch_violation(prof, pitch, layers, brk=(), edge=None, bridging=frozenset()):
    """The first rule a valley of `prof` would break, or None.

    `layers` maps a drawn layer name to its (hang_nm, threshold_nm): each of
    that layer's rectangles reaches hang_nm past the node columns it spans, so
    a short run sitting between its two taller neighbours leaves an opening of
    k * pitch - 2 * hang in it, where k counts the columns between those
    neighbours. The opening is legal when it is <= 0 (the neighbours'
    rectangles overlap and the layer merges, leaving no notch there at all) or
    >= threshold; strictly between is the layer's forbidden band. Legality is
    therefore non-monotone in the pitch. Per strip the caller passes exactly
    the layers drawn there that have a space-or-notch rule: activ on both
    strips, psd on the PMOS strip only (the sg13g2 deck models no nsd space
    rule, so the NMOS strip's implant has nothing to violate). The n-well is
    not passed by the refusal caller: `_bridged_nwell_profile` is its only
    user, because the well is bridged rather than refused.

    `brk` names this strip's own diffusion-break boundaries. A layer that
    parts at a break is spaced by the break's own rule-derived width, so a
    valley whose span holds a break is legal by construction for it and is
    skipped; a layer in `bridging` (the n-well: the drawing merges it across
    the break) is still measured, with `edge` -- the caller's x-position
    function of (boundary, hang, right-edge?, layer) -- supplying the real
    gap geometry in place of the k * pitch term. Without `brk` (a strip that
    does not break) the verdict is the original contiguous one.
    Returns (layer, opening, threshold, (first column, last column), fill) for
    the first valley and layer in the forbidden band, else None; `fill` is the
    shorter of the valley's two taller neighbours' heights, the height the
    n-well bridge fills the valley to."""
    runs = _runs(prof, brk)
    for i, (c0, c1, h) in enumerate(runs):
        left = [r for r in runs[:i] if r[2] > h]
        right = [r for r in runs[i + 1:] if r[2] > h]
        if not left or not right:
            continue  # monotone terrain or a peak: a single concave corner, no notch
        spans_break = any(left[-1][1] < b <= right[0][0] for b in brk)
        for layer, (hang, thr) in layers.items():
            if spans_break and layer not in bridging:
                continue
            if edge is None:
                opening = (right[0][0] - left[-1][1] - 1) * pitch - 2 * hang
            else:
                opening = (edge(right[0][0], hang, False, layer)
                           - edge(left[-1][1] + 1, hang, True, layer))
            if 0 < opening < thr:
                return layer, opening, thr, (c0, c1), min(left[-1][2], right[0][2])
    return None


def _bridged_nwell_profile(prof, pitch, hang, thr, brk=(), edge=None):
    """The PMOS strip's profile as the n-well draws it: every valley whose
    n-well opening falls in the forbidden band (0 < opening < thr) is filled up
    to its shorter taller neighbour, so the well merges there instead of
    leaving a notch under nwell.space. The well is one shape per cell (one tap),
    so deepening it over a valley only adds well, never a new net. Repeats until
    stable: filling one valley can turn its neighbour into the next valley."""
    prof = list(prof)
    while True:
        hit = _notch_violation(prof, pitch, {"nwell": (hang, thr)}, brk=brk, edge=edge,
                               bridging=frozenset(("nwell",)))
        if not hit:
            return prof
        c0, c1 = hit[3]
        for c in range(c0, c1 + 1):
            prof[c] = hit[4]


def _two_input_stage(d0, d1, p0, p1, rail, other_rail):
    """Two series devices from output to rail and their parallel complements,
    all with the same even fold. The two strips share the gate order."""
    signal, f = d0[1], d0[5]
    return (f >= 2 and f % 2 == 0 and {d1[5], p0[5], p1[5]} == {f}
            and _series_links((d0, d1), rail) is not None
            and p0[1:4] == (signal, d0[2], other_rail)
            and p1[1:4] == (signal, d1[2], other_rail))


def _folded_two_input(stack, parallel, rail, other_rail):
    """The two-input AND/OR shape (issue #384): a series chain of two folded
    devices from the stage output to the rail, its output inverter, and
    parallel devices folded with the same even finger count. Returns
    (stack_order, stack_breaks, parallel_order, parallel_breaks) with the
    inverter first and the stack in electrical order, else None. An even
    fold ends on the net it started on: the stack parts between its devices,
    while the parallel devices, which end on the stage output, carry on.
    The inverter has one finger count on both strips; folded, it alternates
    its output with the rail across its fingers, so each strip holds an
    island of the output at its left end and, for an even finger count, at
    its right end too; an odd count ends the strip on the rail (see
    `_folded_stack`).
    """
    d0, d1, inv = stack
    p0, p1, pinv = parallel
    signal = d0[1]
    if (not _two_input_stage(d0, d1, p0, p1, rail, other_rail)
            or pinv[2] != inv[2]
            or inv[2:4] != (signal, rail) or pinv[2:4] != (signal, other_rail)
            or inv[5] != pinv[5] or (inv[5] > 1 and inv[1] != pinv[1])):
        return None
    sord = [(i, d[1], d[3]) for i, d in ((2, inv), (0, d0), (1, d1))]
    pord = [(i, p[1], p[3]) for i, p in ((2, pinv), (0, p0), (1, p1))]
    return sord, (1, 2), pord, (1,)


def _single_stage_two_input(stack, parallel, rail, other_rail):
    """The single-stage two-input NAND/NOR shape (issue #384, row 0004-R1 of
    spec 0004): a series chain of two folded devices from the cell pin to
    the rail, beside parallel devices of the same even fold between the pin
    and the other rail, with no inverter. Returns (stack_order,
    stack_breaks, parallel_order, parallel_breaks) in electrical order, else
    None. An even fold ends on the net it started on, so the stack parts
    between its devices while the parallel devices, which end on the pin,
    carry on. build() emits the devices in any order: the plan is checked
    against their terminals, gate by gate.
    """
    if len(stack) != 2 or len(parallel) != 2:
        return None
    for i, j in ((0, 1), (1, 0)):
        d0, d1 = stack[i], stack[j]
        for a, b in ((0, 1), (1, 0)):
            if _two_input_stage(d0, d1, parallel[a], parallel[b], rail, other_rail):
                return ([(i, d0[1], d0[3]), (j, d1[1], d1[3])], (1,),
                        [(a, parallel[a][1], parallel[a][3]), (b, parallel[b][1], parallel[b][3])], ())
    return None


def _series_links(devs, rail):
    """The nets along a series stage of `devs` from its output to `rail`,
    (output, end of devs[0], ..., end of devs[-1]); None unless each device
    starts on the net the one before it ends on, the last ends on `rail`
    and no net is on the chain twice."""
    links = (devs[0][1],) + tuple(d[3] for d in devs)
    if (links[-1] != rail or len(set(links)) != len(links)
            or any(d[1] != links[i] for i, d in enumerate(devs))):
        return None
    return links


def _folded_three_input(stack, parallel, rail, other_rail):
    """The three-input AND/OR shape (issue #384): a series chain of three
    folded devices from the stage output to the rail, its output inverter of
    one finger count on both strips, and single-finger parallel devices.
    Returns (stack_order, stack_breaks, parallel_order, parallel_breaks) with
    the inverter first and the stack in electrical order, else None. An odd
    fold ends on the net it did not start on, so each stack device ends on
    the next one's first net: the stack is one chain and only the inverter
    parts from it. The parallel devices turn about to chain the same way.
    A folded inverter alternates its output with the rail across its fingers
    as the two-input shape's does (see `_folded_stack`); its join is in the
    edges. The plan is `_single_stage_three_input`'s for the stack and the
    parallel devices, the inverter and its break put first on both strips.
    """
    d0, d1, d2, inv = stack
    p0, p1, p2, pinv = parallel
    # build() emits the series stage from output to rail: check its actual
    # terminals and its complement before using this topology.
    signal, f = d0[1], d0[5]
    if (f < 3 or f % 2 != 1
            or any((p[1], p[3], p[5]) != (signal, other_rail, 1) for p in (p0, p1, p2))
            or (p0[2], p1[2], p2[2], pinv[2]) != (d0[2], d1[2], d2[2], inv[2])
            or inv[2:4] != (signal, rail) or pinv[2:4] != (signal, other_rail)
            or inv[5] != pinv[5] or (inv[5] > 1 and inv[1] != pinv[1])):
        return None
    plan = _single_stage_three_input((d0, d1, d2), (p0, p1, p2), rail, other_rail)
    if not plan:
        return None
    sord, sbrk, pord, pbrk = plan
    sord.insert(0, (3, inv[1], inv[3]))
    pord.insert(0, (3, pinv[1], pinv[3]))
    return sord, (1,) + tuple(b + 1 for b in sbrk), pord, (1,) + tuple(b + 1 for b in pbrk)


def _single_stage_three_input(stack, parallel, rail, other_rail):
    """The single-stage three-input NAND/NOR shape (issue #384): a series
    chain of three folded devices from the cell pin to the rail, beside
    parallel devices of one finger count between the pin and the other
    rail. Returns (stack_order, stack_breaks, parallel_order,
    parallel_breaks) in electrical order, else None. An odd fold ends on the
    net it did not start on, so the stack is one chain; an even fold ends
    back on its first net, so the stack parts at every boundary. The
    parallel devices chain either way, each turned about where the one
    before ends on the rail.
    """
    if len(stack) != 3 or len(parallel) != 3:
        return None
    d0, d1, d2 = stack
    p0, p1, p2 = parallel
    signal, f = d0[1], d0[5]
    if (f < 2 or {d1[5], d2[5]} != {f} or _series_links(stack, rail) is None
            or len({p[5] for p in parallel}) != 1
            or any((p[1], p[3]) != (signal, other_rail) for p in parallel)):
        return None
    sord = [(i, d[1], d[3]) for i, d in enumerate(stack)]
    pord = [(0, p0[1], p0[3])]
    tail = end_net(p0[1], p0[3], p0[5])
    for i, p in ((1, p1), (2, p2)):
        pord.append((i, p[1], p[3]) if tail == p[1] else (i, p[3], p[1]))
        tail = end_net(*pord[-1][1:], p[5])
    return sord, () if f % 2 else (1, 2), pord, ()


def _input_inverter(network, stack, parallel, rail, other_rail):
    """A folded series stack with an input inverter (issue #384): the
    single-stage shape `network` recognizes (`_single_stage_two_input` or
    `_single_stage_three_input`) beside a single-finger inverter that drives
    the gate of the stack's first or last device.

    build() emits the inverter at any index of either strip. Without it both
    strips are that shape's, so the plan is that shape's -- its breaks, and
    one more beside the inverter -- with the inverter at the end its load is,
    its drains facing the stack across the break both strips share. Both
    strips must hold their gates in one order, which `network` need not
    check. Returns ((stack_order, stack_breaks, parallel_order,
    parallel_breaks), pin, junctions from the pin to the rail), else None.
    """
    single_s = [i for i, d in enumerate(stack) if d[5] == 1]
    if len(single_s) != 1:
        return None
    si, = single_s
    driven, gate = stack[si][1:3]
    single_p = [i for i, p in enumerate(parallel) if p[5] == 1 and p[1] == driven]
    if len(single_p) != 1:
        return None
    pi, = single_p
    keep_s = [i for i in range(len(stack)) if i != si]
    keep_p = [i for i in range(len(parallel)) if i != pi]
    plan = network([stack[i] for i in keep_s], [parallel[i] for i in keep_p], rail, other_rail)
    if not plan:
        return None
    sord, sbrk, pord, pbrk = plan
    sord = [(keep_s[i], l, r) for i, l, r in sord]
    pord = [(keep_p[i], l, r) for i, l, r in pord]
    signal, junctions = sord[0][1], tuple(r for _, _, r in sord[:-1])
    gates = [stack[i][2] for i, _, _ in sord]
    if (stack[si][3] != rail or parallel[pi][2:4] != (gate, other_rail)
            or driven in (signal, *junctions, rail, other_rail, gate)
            or [parallel[i][2] for i, _, _ in pord] != gates or gates.count(driven) != 1):
        return None
    if gates[0] == driven:
        sord.insert(0, (si, rail, driven))
        pord.insert(0, (pi, other_rail, driven))
        sbrk, pbrk = (1,) + tuple(b + 1 for b in sbrk), (1,) + tuple(b + 1 for b in pbrk)
    elif gates[-1] == driven:
        sbrk, pbrk = sbrk + (len(sord),), pbrk + (len(pord),)
        sord.append((si, driven, rail))
        pord.append((pi, driven, other_rail))
    else:
        return None
    return (sord, sbrk, pord, pbrk), signal, junctions


def _series_parallel(stack, parallel, rail, other_rail):
    """The single-stage AOI/OAI shape (issue #384): one strip holds a
    two-device chain from the cell pin to its rail and a device between the
    same two nets; the other holds two devices in parallel from the pin to a
    junction and one from the junction to its rail, every device folded with
    one even finger count. Returns (stack_order, stack_breaks,
    parallel_order, parallel_breaks, (junction, other junction)), else None.
    An even fold ends on the net it started on, so in the first strip the
    chain's devices part from each other and the third device parts from
    both; in the other the two parallel devices chain on the pin and the
    last one parts from them. build() emits the devices in any order: the
    plan is checked against their terminals, gate by gate.
    """
    if len(stack) != 3 or len(parallel) != 3:
        return None
    fold = {d[5] for d in (*stack, *parallel)}
    if len(fold) != 1 or fold.pop() % 2:
        return None
    by_gate = {p[2]: i for i, p in enumerate(parallel)}
    if len(by_gate) != 3:
        return None
    for ic, c in enumerate(stack):
        ends = {c[1], c[3]}
        if rail not in ends or len(ends) != 2:
            continue
        signal, = ends - {rail}
        for ia, a in enumerate(stack):
            junctions = {a[1], a[3]} - {signal}
            if ia == ic or len(junctions) != 1:
                continue
            junction, = junctions
            for ib, b in enumerate(stack):
                if ib in (ic, ia) or {b[1], b[3]} - {rail} != junctions:
                    continue
                pc, pa, pb = (by_gate.get(d[2]) for d in (c, a, b))
                if pc is None or pa is None or pb is None:
                    continue
                others = {parallel[pa][1], parallel[pa][3]} - {signal}
                if (len(others) != 1 or {parallel[pb][1], parallel[pb][3]} != others | {signal}
                        or set(parallel[pc][1:4:2]) != others | {other_rail}
                        or (others | junctions) & {rail, other_rail}):
                    continue
                sord = [(ia, signal, junction), (ib, junction, rail), (ic, signal, rail)]
                pord = [(pa, signal, *others), (pb, signal, *others), (pc, *others, other_rail)]
                return sord, (1, 2), pord, (2,), (junction, *others)
    return None


def _series_parallel_output_inverter(stack, parallel, rail, other_rail):
    """The AOI/OAI network with an output inverter (issue #384): the
    single-stage shape of `_series_parallel` beside an inverter that drives
    the cell pin from the network's output. Returns ((stack_order,
    stack_breaks, parallel_order, parallel_breaks), signal, (junction, other
    junction)), else None. build() emits the inverter at any index of either
    strip; removing it leaves the network in pin-to-rail order on both, so
    the plan is that shape's with the inverter first and one more break
    beside it. An inverter of any fold ends on its rail or back on its own
    output, never on the network's output, so the two always part there.
    The inverter has one finger count on both strips, single-finger or
    folded; folded, it alternates its output with the rail as the two-input
    shape's does (see `_folded_stack`).
    """
    if len(stack) != 4 or len(parallel) != 4:
        return None
    for si, inv in enumerate(stack):
        out, gate = inv[1], inv[2]
        if inv[3] != rail or out in (rail, other_rail) or gate in (rail, other_rail, out):
            continue
        # The inverter's output is no net of the network and its gate drives
        # no other device of its strip.
        if any(d[2] == gate or out in (d[1], d[3]) for i, d in enumerate(stack) if i != si):
            continue
        keep_s = [i for i in range(4) if i != si]
        for pi, pinv in enumerate(parallel):
            if pinv[1:4] != (out, gate, other_rail) or pinv[5] != inv[5]:
                continue
            if any(d[2] == gate or out in (d[1], d[3]) for i, d in enumerate(parallel) if i != pi):
                continue
            keep_p = [i for i in range(4) if i != pi]
            plan = _series_parallel([stack[i] for i in keep_s], [parallel[i] for i in keep_p],
                                    rail, other_rail)
            if not plan:
                continue
            sord, sbrk, pord, pbrk, junctions = plan
            if sord[0][1] != gate:
                continue
            sord = [(keep_s[i], l, r) for i, l, r in sord]
            pord = [(keep_p[i], l, r) for i, l, r in pord]
            sord.insert(0, (si, out, rail))
            pord.insert(0, (pi, out, other_rail))
            return ((sord, (1,) + tuple(b + 1 for b in sbrk),
                     pord, (1,) + tuple(b + 1 for b in pbrk)), gate, junctions)
    return None


def _two_chains(devs, rail, other_rail):
    """Two chains of two devices from one common net to `rail`, read from
    the terminals of exactly four devices: (common net, ((pin-side index,
    rail-side index, junction), ...)) with the chain whose pin-side gate
    sorts first, else None."""

    def ends(d):
        return {d[1], d[3]}

    pin_side = [i for i, d in enumerate(devs) if len(ends(d)) == 2 and not ends(d) & {rail, other_rail}]
    rail_side = [i for i, d in enumerate(devs) if len(ends(d)) == 2 and rail in ends(d)]
    if len(devs) != 4 or len(pin_side) != 2 or len(rail_side) != 2:
        return None
    common = ends(devs[pin_side[0]]) & ends(devs[pin_side[1]])
    if len(common) != 1:
        return None
    signal, = common
    chains = []
    for i in sorted(pin_side, key=lambda i: devs[i][2]):
        junction, = ends(devs[i]) - {signal}
        tail = [k for k in rail_side if ends(devs[k]) == {junction, rail}]
        if len(tail) != 1:
            return None
        chains.append((i, tail[0], junction))
    return signal, chains


def _two_series_chains(stack, parallel, rail, other_rail):
    """The AOI22 shape (issue #384): two chains of two folded devices, each
    from the cell pin to its rail, in one strip. The other strip holds the
    two devices of each chain's pin-side gate in parallel from the pin to a
    junction and those of the rail-side gate from that junction to the other
    rail. Returns (stack_order, stack_breaks, parallel_order,
    parallel_breaks, (first junction, second junction, other junction)),
    else None. An even fold ends on the net it started on, so every stack
    device parts from its neighbours, while the other strip chains each
    parallel pair and parts between the pairs. build() emits the devices in
    any order: the plan is checked against their terminals, gate by gate.
    """
    if len(stack) != 4 or len(parallel) != 4:
        return None
    fold = {d[5] for d in (*stack, *parallel)}
    by_gate = {p[2]: i for i, p in enumerate(parallel)}
    if len(fold) != 1 or fold.pop() % 2 or len(by_gate) != 4 or {d[2] for d in stack} != set(by_gate):
        return None
    found = _two_chains(stack, rail, other_rail)
    if not found:
        return None
    signal, chains = found
    # Which chain is the output-side one comes from the complement's
    # terminals, not from the gate names the chains happen to sort by.
    for (a, b, first), (c, d, second) in (chains, chains[::-1]):
        ends = [{parallel[by_gate[stack[i][2]]][t] for t in (1, 3)} for i in (a, b, c, d)]
        shared = ends[0] & ends[2]
        if (any(len(p) != 2 for p in ends) or ends[0] != ends[1] or ends[2] != ends[3]
                or shared & {signal, rail, other_rail, first, second}
                or ends[0] != shared | {signal} or ends[2] != shared | {other_rail}):
            continue
        other, = shared
        pa, pb, pc, pd = (by_gate[stack[i][2]] for i in (a, b, c, d))
        return ([(a, signal, first), (b, first, rail), (c, signal, second), (d, second, rail)],
                (1, 2, 3),
                [(pa, signal, other), (pb, signal, other), (pc, other, other_rail),
                 (pd, other, other_rail)],
                (2,), (first, second, other))
    return None


def _two_series_chains_direct(stack, parallel, rail, other_rail):
    """The AOI221 shape (issue #384): `_two_series_chains` with a direct
    device of one finger from the cell pin to the rail, over a complement
    of one odd fold. The direct device's complement sits between the
    complement's rail-side junction and the other rail, the second chain's
    pair between the two complement junctions and the first chain's pair
    between the pin and the complement's pin-side junction. Returns
    (stack_order, stack_breaks, parallel_order, parallel_breaks, (first
    chain's junction, second chain's junction, complement's pin-side
    junction, complement's rail-side junction)), else None. Each strip is
    three chains: the direct device with the second chain's pin-side
    device, that chain's rail-side device with the first chain's, then the
    first chain's pin-side device. An odd fold ends on the net it did not
    start on, so the complement chains where the stack parts; the stack's
    rail-side devices turn their rail outward and meet on it.
    """
    if len(stack) != 5 or len(parallel) != 5:
        return None
    by_gate = {p[2]: i for i, p in enumerate(parallel)}
    fold = {p[5] for p in parallel}
    if len(by_gate) != 5 or {d[2] for d in stack} != set(by_gate) or len(fold) != 1 or fold.pop() % 2 == 0:
        return None
    single = [i for i, d in enumerate(stack) if d[5] == 1 and len({d[1], d[3]}) == 2 and rail in (d[1], d[3])]
    if len(single) != 1:
        return None
    e, = single
    keep = [i for i in range(5) if i != e]
    if len({stack[i][5] for i in keep}) != 1 or stack[keep[0]][5] % 2:
        return None
    found = _two_chains([stack[i] for i in keep], rail, other_rail)
    if not found:
        return None
    signal, chains = found
    if signal not in (stack[e][1], stack[e][3]):
        return None
    # Which chain pairs with the direct device comes from the complement's
    # terminals, not from the gate names the chains happen to sort by.
    for (x, y, first), (z, w, second) in (chains, chains[::-1]):
        a, b, c, d = (keep[i] for i in (x, y, z, w))
        ends = [{parallel[by_gate[stack[i][2]]][t] for t in (1, 3)} for i in (e, c, d, b, a)]
        near, far = ends[1] & ends[3], ends[0] & ends[1]
        if (any(len(p) != 2 for p in ends) or len(near) != 1 or len(far) != 1
                or (near | far) & {signal, rail, other_rail, first, second}
                or ends[0] != far | {other_rail} or ends[1] != ends[2] or ends[1] != near | far
                or ends[3] != ends[4] or ends[3] != near | {signal}):
            continue
        near, = near
        far, = far
        pa, pb, pc, pd, pe = (by_gate[stack[i][2]] for i in (a, b, c, d, e))
        return ([(e, rail, signal), (c, signal, second), (d, rail, second), (b, rail, first),
                 (a, signal, first)],
                (2, 4),
                [(pe, other_rail, far), (pc, far, near), (pd, far, near), (pb, near, signal),
                 (pa, signal, near)],
                (2, 4), (first, second, near, far))
    return None


def _chain_breaks(order, devs):
    """The positions of `order` where a strip's chain ends: the device there
    does not start on the net the one before it ends on."""
    return tuple(k for k in range(1, len(order)) if order[k][1] != _tail(order[:k], devs))


def _stage_inverters(devs, rail, other_rail):
    """The devices of one strip that drive a net no other device of the strip
    touches from `rail`: {(output, input): index}."""
    return {(d[1], d[2]): i for i, d in enumerate(devs)
            if d[3] == rail and d[1] not in (rail, other_rail, d[2])
            and sum(d[1] in (x[1], x[3]) for x in devs) == 1}


def _two_series_chains_select(stack, parallel, rail, other_rail):
    """The MUX2 shape (issue #384): the network of `_two_series_chains`, an
    output inverter on the network's output, and a select inverter whose
    input drives one chain and whose output drives the other. Returns
    ((stack_order, stack_breaks, parallel_order, parallel_breaks), signal,
    (first junction, second junction, other junction), select output), else
    None. The output inverter comes first. The select inverter sits between
    the chains, beside the device that shares its gate and the device it
    drives, each chain turned to face it; its fold starts on the rail. Its
    two drains join through the gate poly of the device it drives, in the
    break beside it (`poly_link` of `_layout_pairing`), so the network
    output's run passes over the join. build() emits the devices in any
    order: every one is found by its terminals.
    """
    if len(stack) != 6 or len(parallel) != 6:
        return None

    inv_s = _stage_inverters(stack, rail, other_rail)
    inv_p = _stage_inverters(parallel, other_rail, rail)
    pairs = [key for key in inv_s if key in inv_p]
    for select, output in ((a, b) for a in pairs for b in pairs if a != b):
        si, pi, so, po = inv_s[select], inv_p[select], inv_s[output], inv_p[output]
        if stack[si][5] != parallel[pi][5] or stack[so][5] != parallel[po][5]:
            continue
        keep_s = [i for i in range(6) if i not in (si, so)]
        keep_p = [i for i in range(6) if i not in (pi, po)]
        plan = _two_series_chains([stack[i] for i in keep_s], [parallel[i] for i in keep_p], rail, other_rail)
        if not plan or plan[0][0][1] != output[1]:
            continue
        sord = [(keep_s[i], l, r) for i, l, r in plan[0]]
        pord = [(keep_p[i], l, r) for i, l, r in plan[2]]
        gates = [stack[i][2] for i, _, _ in sord]
        driven, shared = select
        if gates.count(driven) != 1 or gates.count(shared) != 1 or gates.index(driven) // 2 == gates.index(shared) // 2:
            continue

        def chain(gate, last):
            """The positions of the chain holding `gate`, with `gate` last or first."""
            k = gates.index(gate)
            mate = k ^ 1
            return [mate, k] if last else [k, mate]

        left, right = chain(shared, True), chain(driven, False)
        sord = [(so, output[0], rail), *(sord[k] for k in left), (si, rail, driven), *(sord[k] for k in right)]
        pord = [(po, output[0], other_rail), *(pord[k] for k in left), (pi, other_rail, driven),
                *(pord[k] for k in right)]
        return ((sord, _chain_breaks(sord, stack), pord, _chain_breaks(pord, parallel)),
                output[1], plan[4], driven)
    return None


def _two_series_chains_inputs(stack, parallel, rail, other_rail):
    """The XOR2 and XNOR2 shape (issue #384): the network of
    `_two_series_chains` with two input inverters, each driving one chain and
    sharing its input with the other, and an output inverter when the
    network's output is not the cell pin. Returns ((stack_order,
    stack_breaks, parallel_order, parallel_breaks), signal, (first junction,
    second junction, other junction), linked output, far output), else None.
    The chain whose complement pair is on the output comes first, after the
    output inverter, its pin-side device last. The inverter sharing that
    device's gate follows and drives the pin-side device of the second chain
    beside it, through that gate's poly as in `_two_series_chains_select`.
    The other one ends the row beside the second chain's rail-side device,
    whose gate it shares, and its output is the net left to run back to the
    first chain. Both strips part between those two, though they could meet
    on the rail: the inverter's fingers are shorter, and a chain that steps
    in height between two gates a pitch apart has no room for both the
    source/drain extension of the taller device and the poly-to-Activ space
    of the shorter one. build() emits the devices in any order: every one is
    found by its terminals.
    """
    if len(stack) not in (6, 7) or len(parallel) != len(stack):
        return None
    inv_s = _stage_inverters(stack, rail, other_rail)
    inv_p = _stage_inverters(parallel, other_rail, rail)
    pairs = [key for key in inv_s if key in inv_p and stack[inv_s[key]][5] == parallel[inv_p[key]][5]]
    if len(pairs) != len(stack) - 4:
        return None
    keep_s = [i for i in range(len(stack)) if i not in {inv_s[key] for key in pairs}]
    keep_p = [i for i in range(len(stack)) if i not in {inv_p[key] for key in pairs}]
    plan = _two_series_chains([stack[i] for i in keep_s], [parallel[i] for i in keep_p], rail, other_rail)
    if not plan:
        return None
    signal, (first, second, other) = plan[0][0][1], plan[4]
    a, b, c, d = (keep_s[i] for i, _, _ in plan[0])
    pa, pb, pc, pd = (keep_p[i] for i, _, _ in plan[2])
    linked, far = (stack[c][2], stack[a][2]), (stack[b][2], stack[d][2])
    output = [key for key in pairs if key not in (linked, far)]
    if linked not in pairs or far not in pairs or any(key[1] != signal for key in output):
        return None
    sord = [*((inv_s[key], key[0], rail) for key in output), (b, first, rail), (a, signal, first),
            (inv_s[linked], rail, linked[0]), (c, signal, second), (d, second, rail), (inv_s[far], rail, far[0])]
    pord = [*((inv_p[key], key[0], other_rail) for key in output), (pb, signal, other), (pa, signal, other),
            (inv_p[linked], other_rail, linked[0]), (pc, other, other_rail), (pd, other, other_rail),
            (inv_p[far], other_rail, far[0])]
    return ((sord, _chain_breaks(sord, stack), pord, _chain_breaks(pord, parallel)),
            signal, plan[4], linked[0], far[0])


def _series_stack_edges(stack, links, parallel, parallel_rail=None):
    """Contact rows of a simple series stack (issue #463), anchored at the
    rail. `links` names the nets of the `stack` strip in chain order from
    the stage output to the rail; each takes the row its distance from the
    rail gives it, so successive nets alternate between the two rows and
    the rail always sits on the rail-facing one (True: the channel-facing
    row): (False, True, False) for two devices, (True, False, True, False)
    for three and (False, True, False, True, False) for four. Returns the
    strip-to-net map `_layout_pairing` reads. Given `parallel_rail`, the
    `parallel` strip straps the stage output on its channel-facing row and
    that rail on its rail-facing one; without it the strip takes no entry,
    as beside a two-input stack its folded parallel devices alternate
    their output with the rail in one contact row, so no strap passes
    there and every output node of it is a terminal of the output's
    channel run."""
    edges = {stack: {net: bool((len(links) - 1 - i) % 2) for i, net in enumerate(links)}}
    edges[parallel] = {links[0]: True, parallel_rail: False} if parallel_rail is not None else {}
    return edges


def _compound_gate_edges(stack, signal, junctions, rail, parallel, other_rail):
    """Contact rows of a compound-gate network: the series-parallel shape and
    the two series chains, each alone or beside its inverters. The stage
    output takes the rail-facing row of each strip, every junction the
    channel-facing row of its own strip and each strip's rail its
    rail-facing one (True: the channel-facing row). The recognizers name
    the `stack` strip's junctions first and the `parallel` strip's last.
    Returns the strip-to-net map `_layout_pairing` reads, keyed by the
    strips' kinds, so a PMOS `stack` swaps the two."""
    return {stack: {signal: False, **dict.fromkeys(junctions[:-1], True), rail: False},
            parallel: {signal: False, junctions[-1]: True, other_rail: False}}


def _nmos_first(stack, plan):
    """The strip pairing `_layout_pairing` draws, (NMOS order, NMOS breaks,
    PMOS order, PMOS breaks), from a folded plan, which leads with the series
    strip: (stack_order, stack_breaks, parallel_order, parallel_breaks), then
    any nets its recognizer names after them. Each order moves with its own
    breaks as one strip, so a PMOS `stack` swaps the two strips whole."""
    series, complement = plan[:2], plan[2:4]
    nmos, pmos = (series, complement) if stack[0][0] == "n" else (complement, series)
    return (*nmos, *pmos)


def _folded_stack(ndevs, pdevs, proc):
    """Group a folded series chain in electrical order, with its optional
    output inverter first or an input inverter beside its load: four
    devices of four fingers (issue #385), the two- and three-input shapes
    of `_folded_two_input` and `_folded_three_input`, or the single-stage
    shapes of `_single_stage_two_input`, `_single_stage_three_input` and
    `_series_parallel` (issue #384), either of the first two beside an
    input inverter, `_input_inverter`, the last beside an output
    inverter, `_series_parallel_output_inverter`, and two series chains,
    alone or beside a direct device: `_two_series_chains` and
    `_two_series_chains_direct`, or beside a select inverter and an output
    inverter, `_two_series_chains_select`, or beside two input inverters,
    `_two_series_chains_inputs`. Those last two carry a fourth entry, the net
    `_layout_pairing` joins through gate poly (`poly_link`), and the very last
    a fifth, the net it runs on the gate pads' row (`pad_run`).
    Across the stack, successive nets
    alternate between the rail-facing and channel-facing edges of the
    diffusion, the rail net on the rail-facing edge (`_series_stack_edges`).
    Each internal net then spans just its two incident devices on one edge.
    The output inverter of either AND/OR shape alternates its output with
    the rail the same way when it is folded, so its output islands strap on
    the channel-facing edge of each strip and the inverter's rail nodes keep
    the rail-facing one.
    """
    for stack, parallel, rail, other_rail in (
            (ndevs, pdevs, proc["vss_net"], proc["vdd_net"]),
            (pdevs, ndevs, proc["vdd_net"], proc["vss_net"])):
        if len(stack) == 2:
            plan = _single_stage_two_input(stack, parallel, rail, other_rail)
            if plan:
                sord = plan[0]
                pairing = _nmos_first(stack, plan)
                # The two-input stack's phase, the stage output being the
                # cell pin here: it drives no gate, so its one run is free to
                # take the channel side holding most of the parallel strip's
                # pin nodes.
                links = (sord[0][1], sord[0][2], rail)
                return (pairing, _series_stack_edges(stack[0][0], links, parallel[0][0]), sord[0][1])
            continue
        if len(stack) == 3:
            plan = _folded_two_input(stack, parallel, rail, other_rail)
            folded_output = plan is not None and stack[2][5] > 1
            if plan:
                signal, junctions = stack[0][1], (stack[0][3],)
            else:
                inverted = _input_inverter(_single_stage_two_input, stack, parallel, rail, other_rail)
                if inverted:
                    plan, signal, junctions = inverted
            if plan:
                pairing = _nmos_first(stack, plan)
                edges = _series_stack_edges(stack[0][0], (signal, *junctions, rail), parallel[0][0])
                if folded_output:
                    # A folded inverter alternates its output with the rail
                    # across its fingers (X, rail, X, ... per `end_net`), so
                    # each strip holds an island of the output at its left
                    # end, and at its right end too for an even finger
                    # count (an odd one ends on the rail). The islands take
                    # the channel-facing row under one strap, between which
                    # the inverter's rail nodes keep the rail-facing one and
                    # drop clear of it; the leftmost islands, present for
                    # every fold, face each other across the channel.
                    for strip_edges in edges.values():
                        strip_edges[stack[2][1]] = True
                    edges[parallel[0][0]][other_rail] = False
                return pairing, edges, signal
            plan = _single_stage_three_input(stack, parallel, rail, other_rail)
            if plan:
                signal = stack[0][1]
                pairing = _nmos_first(stack, plan)
                links = (signal, stack[0][3], stack[1][3], rail)
                return pairing, _series_stack_edges(stack[0][0], links, parallel[0][0], other_rail), signal
            plan = _series_parallel(stack, parallel, rail, other_rail)
            if plan:
                sord, junctions = plan[0], plan[4]
                signal = sord[0][1]
                pairing = _nmos_first(stack, plan)
                # Each strip straps the pin on its rail-facing row and its
                # junction on the channel-facing one, over the rail drop in
                # the middle of the junction's device. The pin's third
                # device in the stack strip sits in shorter columns, whose
                # contact row is not the strap's: its nodes are islands.
                edges = _compound_gate_edges(stack[0][0], signal, junctions, rail, parallel[0][0], other_rail)
                return pairing, edges, signal
            continue
        if len(stack) == 4:
            plan = _folded_three_input(stack, parallel, rail, other_rail)
            if plan:
                signal = stack[0][1]
                pairing = _nmos_first(stack, plan)
                edges = _series_stack_edges(stack[0][0], (signal, stack[0][3], stack[1][3], rail),
                                            parallel[0][0], other_rail)
                if stack[3][5] > 1:
                    # A folded output inverter alternates its output with the
                    # rail as the two-input shape's does, so its output takes
                    # the channel-facing edge of both strips and the direct
                    # join draws the bar; its rail node keeps the rail-facing
                    # edge, which already holds each strip's rail net.
                    for strip_edges in edges.values():
                        strip_edges[stack[3][1]] = True
                return pairing, edges, signal
            inverted = _input_inverter(_single_stage_three_input, stack, parallel, rail, other_rail)
            if inverted:
                plan, signal, junctions = inverted
                pairing = _nmos_first(stack, plan)
                edges = _series_stack_edges(stack[0][0], (signal, *junctions, rail), parallel[0][0], other_rail)
                return pairing, edges, signal
            inverted = _series_parallel_output_inverter(stack, parallel, rail, other_rail)
            if inverted:
                plan, signal, junctions = inverted
                sord = plan[0]
                pairing = _nmos_first(stack, plan)
                # The network straps as the single-stage shape does: its
                # output on the rail-facing row of each strip, each junction
                # on the channel-facing one. The output is the inverter's
                # gate now, so its run ends at that gate's pad.
                edges = _compound_gate_edges(stack[0][0], signal, junctions, rail, parallel[0][0], other_rail)
                if stack[sord[0][0]][5] > 1:
                    # A folded inverter alternates its output with the rail,
                    # so its output islands strap on the channel-facing edge
                    # of both strips, the inverter's rail nodes keep the
                    # rail-facing one, and the direct join draws the bar.
                    for strip_edges in edges.values():
                        strip_edges[sord[0][1]] = True
                return pairing, edges, signal
            plan = _two_series_chains(stack, parallel, rail, other_rail)
            if plan:
                sord, junctions = plan[0], plan[4]
                signal = sord[0][1]
                pairing = _nmos_first(stack, plan)
                # Both chains strap as the single-stage shape does: the pin on
                # the rail-facing row of each strip, each junction on the
                # channel-facing one. The stack strip's pin has one strap per
                # chain, parted by the rail drop of the chain's second
                # device; each strap is a terminal of the pin's one run.
                edges = _compound_gate_edges(stack[0][0], signal, junctions, rail, parallel[0][0], other_rail)
                return pairing, edges, signal
        if len(stack) == 5:
            plan = _two_series_chains_direct(stack, parallel, rail, other_rail)
            if plan:
                sord = plan[0]
                first, second, near, far = plan[4]
                pairing = _nmos_first(stack, plan)
                # The stack straps as the two series chains do, its
                # rail-side devices turned rail outward so the rail drops
                # and the pin's straps alternate on the rail-facing row. The
                # complement alternates along its chains from the rail: the
                # pin and the junction next to the rail take the
                # channel-facing row, the rail and the pin's junction the
                # rail-facing one.
                edges = {stack[0][0]: {sord[0][2]: False, first: True, second: True, rail: False},
                          parallel[0][0]: {sord[0][2]: True, near: False, far: True, other_rail: False}}
                return pairing, edges, sord[0][2]
        if len(stack) in (6, 7):
            select = (_two_series_chains_select(stack, parallel, rail, other_rail)
                      or _two_series_chains_inputs(stack, parallel, rail, other_rail))
            if select:
                plan, signal, junctions, *links = select
                # The network straps as the two series chains do. The linked
                # inverter's contacts take their rows from the poly link.
                edges = _compound_gate_edges(stack[0][0], signal, junctions, rail, parallel[0][0], other_rail)
                out, output, _ = plan[0][0]
                if stack[out][2] == signal and stack[out][5] > 1:
                    # A folded output inverter straps and joins its output as
                    # beside the series-parallel network.
                    for strip_edges in edges.values():
                        strip_edges[output] = True
                return _nmos_first(stack, plan), edges, signal, *links
        if len(stack) not in (4, 5):
            continue
        # build() emits the series stage from output to rail. Check its
        # actual terminals and its complement before using this topology.
        signal = stack[0][1]
        links = _series_links(stack[:4], rail)
        if links is None or any(d[5] != 4 for d in stack[:4]):
            continue
        # The parallel devices have one finger, or, without the inverter, two
        # each: a single-stage NAND4 whose pull-up is resized (issue #530).
        fold = parallel[0][5]
        if fold not in ((1, 2) if len(stack) == 4 else (1,)):
            continue
        if any(p[2] != s[2] or (p[1], p[3], p[5]) != (signal, other_rail, fold)
               for s, p in zip(stack[:4], parallel[:4])):
            continue
        if len(stack) == 5:
            s, p = stack[4], parallel[4]
            if (s[1] != p[1] or s[2:4] != (signal, rail) or p[2:4] != (signal, other_rail)
                    or s[5] != 1 or p[5] != 1):
                continue

        indices = ([4] if len(stack) == 5 else []) + list(range(4))
        # Orient both strips from the same stage-output column. Each strip
        # breaks where its chain ends: the stack at every boundary, an even
        # fold ending back on its first net, and so does a parallel strip of
        # single-finger devices, each ending on its supply. Two-finger
        # parallel devices end on the stage output and chain on it.
        nord = [(i, ndevs[i][1], ndevs[i][3]) for i in indices]
        pord = [(i, pdevs[i][1], pdevs[i][3]) for i in indices]
        # True selects the contacts on the channel side of each strip.
        return ((nord, _chain_breaks(nord, ndevs), pord, _chain_breaks(pord, pdevs)),
                _series_stack_edges(stack[0][0], links, parallel[0][0], other_rail), signal)


def layout_cell(cell, proc, lay, out_units=None):
    """Return (Shapes, width_nm, height_nm) for one config cell, or raise PlaceError.
    `out_units` is the cell's `sizing.output_stage` override (gn.output_stage_units),
    passed to `build` only when the cell has one."""
    floor = gn.contact_floor_nm(lay)
    c = gn.build(cell, proc, floor) if out_units is None else gn.build(cell, proc, floor, out_units)
    ndevs = [d for d in c.devices if d[0] == "n"]
    pdevs = [d for d in c.devices if d[0] == "p"]
    if "stage_order" in cell:
        try:
            return _layout_routed(cell, proc, lay, c.devices)
        except maze.RouteError as e:
            raise PlaceError(str(e))
    errors = []
    track_fit_failures = []
    for pairing in order_strips(ndevs, pdevs):
        try:
            return _layout_pairing(cell, proc, lay, ndevs, pdevs, pairing)
        except PlaceError as e:
            errors.append(e)
            if isinstance(e, _TrackFitError):
                track_fit_failures.append(pairing)

    for pairing in track_fit_failures:
        try:
            return _layout_pairing(cell, proc, lay, ndevs, pdevs, pairing, allow_shared=True)
        except PlaceError as e:
            errors.append(e)
    folded = _folded_stack(ndevs, pdevs, proc)
    if folded:
        # A fourth entry names the net joined through its own gate poly, a
        # fifth the net that runs on the gate pads' row.
        pairing, edges, signal, *links = folded
        try:
            return _layout_pairing(cell, proc, lay, ndevs, pdevs, pairing, strip_edges_by_net=edges,
                                   stack_signal=signal, **dict(zip(("poly_link", "pad_run"), links)))
        except PlaceError as e:
            errors.append(e)
    # When every draw fails, a rule that stopped a finished one is what stands
    # in the way; otherwise keep the preferred pairing's diagnostic.
    raise next((e for e in errors if isinstance(e, _DrawnRuleError)), errors[0])


def _contact_rows(y0, y1, what, R, grid):
    """Bottom edges of the contacts stacked inside diffusion `y0..y1`, each
    `activ_enc_cont_nm` inside its edges and `cont_space_nm` apart, on the grid,
    the slack shared out above and below."""
    enc, cont = R["activ_enc_cont_nm"], R["cont_nm"]
    room = y1 - y0 - 2 * enc - cont
    if room < 0:
        raise PlaceError(f"diffusion {y1 - y0} nm tall is too short for a contact: {what}")
    # Use grid steps for both the enclosed bottom edges and the pitch.
    lo = (y0 + enc + grid - 1) // grid
    hi = (y1 - enc - cont) // grid
    if hi < lo or cont % grid:
        raise PlaceError(f"diffusion {y0}..{y1} nm cannot enclose a {cont} nm contact on the {grid} nm grid: {what}")
    pitch_steps = (cont + R["cont_space_nm"] + grid - 1) // grid
    intervals, slack = divmod(hi - lo, pitch_steps)
    base = lo + slack // 2
    return [(base + t * pitch_steps) * grid for t in range(intervals + 1)]


def _tie_column(lay, R, grid, H, n_y0, n_y1, p_y0, p_y1, dev_x0):
    """The tie column's x edges (issue #529), or a PlaceError naming the setting
    that leaves no room for it: `tap_x0..tap_x1` its diffusion, `cut_x0` its
    contacts' left edge, `tap_imp_x1` its implant's right edge. The ties span
    the strips `n_y0..n_y1` and `p_y0..p_y1`; `dev_x0` is the device diffusion's
    left edge.

    Each tie is a diffusion beside its own strip, half an activ space in from
    the left edge so a mirrored neighbour's clears it, and no closer than its
    implant enclosure. Its implant reaches the edge, merging with that
    neighbour's, and must end before the device implant of the opposite type
    begins: neither implant is clipped to make room. The contact and the far
    edge round up to the grid, so neither side of the tie falls under the
    contact enclosure."""
    def up(v):
        return -(-v // grid) * grid

    def edges(enc_imp):
        """The column's x edges at a tie implant enclosure of `enc_imp`, and how
        far the device implant of the other type falls short of its own
        enclosure (0 or less: it keeps it)."""
        tap_x0 = up(max(-(-R["activ_space_nm"] // 2), enc_imp))
        cut_x0 = up(tap_x0 + R["activ_enc_cont_nm"])
        tap_x1 = up(cut_x0 + R["cont_nm"] + R["activ_enc_cont_nm"])
        tap_imp_x1 = tap_x1 + enc_imp
        short = max(tap_imp_x1 + R["sd_enc_activ_nm"], tap_x1 + R["activ_space_nm"]) - dev_x0
        return tap_x0, cut_x0, tap_x1, tap_imp_x1, short

    enc_imp = R["tap_implant_enc_nm"]
    # The well ends on the row edge, and the PMOS strip and the well tie both
    # end at p_y1: the top margin has to hold both enclosures.
    well_enc = max(R["nwell_enc_pactiv_nm"], R["nwell_enc_nactiv_nm"])
    if H - p_y1 < well_enc:
        raise PlaceError(f"tap_column_nm ends the n-well on the row edge: p_diff_top_margin_nm="
                         f"{H - p_y1} nm is under the {well_enc} nm n-well enclosure of the PMOS strip "
                         "and the well tie (nwell_enc_pactiv_nm, nwell_enc_nactiv_nm)")
    tap_x0, cut_x0, tap_x1, tap_imp_x1, short = edges(enc_imp)
    if short > 0:
        raise PlaceError(f"tap_column_nm={lay['tap_column_nm']} nm leaves no room for the tie beside the devices: its "
                         f"implant (tap_implant_enc_nm={enc_imp}) and the device implant (sd_enc_activ_nm="
                         f"{R['sd_enc_activ_nm']}) need a column of at least {lay['tap_column_nm'] + short} nm")
    # The substrate tie's p+ implant is a polygon on its own (pSD.k): the device
    # implant of the other type abuts it, the PMOS implant is a strip away.
    minimum = R.get("psd_min_area_nm2")
    height = n_y1 - n_y0 + 2 * enc_imp
    if minimum and tap_imp_x1 * height < minimum:
        that = enc_imp
        while that < H and edges(that)[3] * (n_y1 - n_y0 + 2 * that) < minimum:
            that += grid
        if that >= H:
            raise PlaceError(f"the substrate tie's psd is {tap_imp_x1 * height} nm2 ({tap_imp_x1} x {height} nm), under "
                             f"psd_min_area_nm2={minimum}: no tie implant enclosure below the row height meets it")
        _, _, _, _, short = edges(that)
        fits = f", in a column of at least {lay['tap_column_nm'] + short} nm" if short > 0 else ""
        raise PlaceError(f"the substrate tie's psd is {tap_imp_x1 * height} nm2 ({tap_imp_x1} x {height} nm), under "
                         f"psd_min_area_nm2={minimum}: tap_implant_enc_nm of at least {that} meets it{fits}")
    # The two ties face each other across the channel, each implant reaching
    # enc_imp past its diffusion: they may abut, not overlap.
    if p_y0 - n_y1 < 2 * enc_imp:
        raise PlaceError(f"channel {p_y0 - n_y1} nm between the two ties is narrower than their implant "
                         f"enclosures (2 x tap_implant_enc_nm {enc_imp}): the substrate tie's psd would "
                         "overlap the well tie's nsd")
    # The well reaches down to enclose the PMOS strip and the well tie, and
    # must stop short of the NMOS strip and the substrate tie, which both end
    # at n_y1: a well over the tie turns it into a second well tie, joining the
    # supplies. The distance asked is nwell_enc_pactiv_nm: the PDK's NW.d (well
    # to n+ diffusion) equals that enclosure, and NW.f (to the substrate tie)
    # is smaller.
    clearance = p_y0 - well_enc - n_y1
    if clearance < R["nwell_enc_pactiv_nm"]:
        raise PlaceError(f"the n-well ends {clearance} nm above the substrate tie and the NMOS strip, under "
                         f"nwell_enc_pactiv_nm={R['nwell_enc_pactiv_nm']} nm: the channel {p_y0 - n_y1} nm has to hold "
                         f"that and the {well_enc} nm n-well enclosure (nwell_enc_pactiv_nm, nwell_enc_nactiv_nm)")
    return tap_x0, cut_x0, tap_x1, tap_imp_x1


def _layout_pairing(cell, proc, lay, ndevs, pdevs, pairing, *, allow_shared=False,
                    strip_edges_by_net=None, stack_signal=None, poly_link=None, pad_run=None):
    """Draw one candidate with fresh geometry and routing state. `poly_link`
    names an inverter's output that joins its two drains through the gate
    poly of the next block, which it drives, in the break between them.
    `pad_run` names another inverter's output, whose run to the gate it
    drives takes the gate pads' row over the linked blocks while the stage
    output takes the channel floor under them. The input pads leave that row:
    the gate the linked inverter shares has its contact in the NMOS break
    beside that inverter, and the others sit on the channel floor."""
    R, P = lay["rules"], lay["gate_pitch_nm"]
    G = routing_grid_nm(lay)  # the grid of every pin label; the pitch unless set
    declared_grid = "routing_grid_nm" in lay  # then no label may leave it
    H = lay["row_height_nm"]
    grid = gn.grid_nm(proc)
    nord, nbrk, pord, pbrk = pairing
    nfing = [ndevs[i][5] for i, _, _ in nord]
    pfing = [pdevs[i][5] for i, _, _ in pord]
    # A paired block spans the larger device. Breaks land between blocks.
    blocks = []
    cols = []  # column -> position in the shared gate order
    for pos, (n, p) in enumerate(zip(nfing, pfing)):
        size = max(n, p)
        blocks.append(range(len(cols), len(cols) + size))
        cols.extend([pos] * size)
    N = len(cols)
    # Height profile: devices of different drawn finger widths share a strip, so
    # the strip's channel-facing edge steps from column to column. A valley in
    # it is a re-entrant notch in the merged activ/implant/well polygon, and the
    # space rules there are space-*or-notch* rules: legal only when the shapes
    # merge or the notch opening clears the layer's minimum. Refuse only a
    # valley that falls into some layer's forbidden band, and name the rule it
    # would break; a monotone step or a fully admitted valley is drawn, unless
    # a gate lies over the step's side edge: the taller run's diffusion would
    # then lie under that gate beside the shorter one, which the finished-drawing
    # check refuses (issue #495).
    nprof = _strip_profile(nord, ndevs, cols)
    pprof = _strip_profile(pord, pdevs, cols)
    half_c = R["cont_nm"] // 2
    act_hang = half_c + R["activ_enc_cont_nm"]  # diffusion extent beyond a node-centre
    sd = R["sd_enc_activ_nm"]
    # Diffusion breaks: the column boundaries where a strip's chain ends. Both
    # strips shift by one gap at each break to keep the gate blocks aligned.
    # The activ and PMOS implant must clear their space minimums
    # across it, with the hang each layer reaches past its node columns. The
    # n-well needs no width from its own rule: the drawing bridges the gap with
    # it (one well, one tap), instead of parting it into wells that would each
    # need a tie. Rounded up to a whole number of gate pitches, so every column
    # after a break sits on the pitch: where the routing grid is the pitch
    # (issue #225, every shipped config), a break cell's post-break pins would
    # otherwise leave the row-4 grid.
    nbrk_c = {block.start for k, block in enumerate(blocks) if k in nbrk}
    pbrk_c = {block.start for k, block in enumerate(blocks) if k in pbrk}
    uset = nbrk_c | pbrk_c
    brk_w = max(R["activ_space_nm"] + 2 * act_hang,
                R["psd_space_nm"] + 2 * (act_hang + sd))
    brk_w = -(-brk_w // P) * P
    # Phase (issue #225): diffusion nodes sit on the pitch (x = (j + 1) * P,
    # plus one gap per break to the left) and the gates a half pitch between
    # them; where the routing grid is the pitch, every Metal1 stub on a node,
    # and the rail taps, is on a grid column.
    tap_col = lay.get("tap_column_nm", 0)
    bx = [P + tap_col]  # x of node column boundary j; a gap is inserted after a break
    for j in range(N):
        bx.append(bx[j] + P + (brk_w if j in uset else 0))
    W = bx[N] + P
    step = lay.get("cell_width_step_nm", 1)
    W = -(-W // step) * step
    rail = R["rail_width_nm"]
    vdd, vss = proc["vdd_net"], proc["vss_net"]
    gate_x = [bx[c] + (brk_w if c in uset else 0) + P // 2 for c in range(N)]

    def strip_edges(brkc):
        """Layer-rectangle x edges at column boundaries for one strip: a layer
        rectangle reaches `hang` past its run's node column. At this strip's
        own break each side hangs off its own node (activ and the implants
        part there, by the gap width); at a break of the *other* strip -- a
        phantom break, this strip's chain continues -- both sides reach to the
        gap's midpoint so the rectangles still merge across it. The n-well
        bridges even this strip's own break, keeping one well per cell."""
        def edge(b, hang, right, layer=False):
            bridge = layer == "nwell"
            if b in brkc and not bridge:
                pos = bx[b] + (0 if right else brk_w)
            elif b in uset:
                pos = bx[b] + brk_w // 2
            else:
                pos = bx[b]
            return pos + hang if right else pos - hang
        return edge

    notch_layers = {
        "n": {"activ": (act_hang, R["activ_space_nm"])},
        "p": {"activ": (act_hang, R["activ_space_nm"]),
              "psd": (act_hang + sd, R["psd_space_nm"])},
    }
    # The n-well is not refused: a valley in its forbidden band is bridged
    # (issue #387), the well deepened over it to the shorter taller neighbour.
    nwell_prof = _bridged_nwell_profile(
        pprof, P, act_hang + R["nwell_enc_pactiv_nm"], R["nwell_space_nm"],
        brk=pbrk_c, edge=strip_edges(pbrk_c))
    for kind, order, devs_, prof, brkc in (
            ("N", nord, ndevs, nprof, nbrk_c), ("P", pord, pdevs, pprof, pbrk_c)):
        hit = _notch_violation(prof, P, notch_layers[kind.lower()], brk=brkc,
                               edge=strip_edges(brkc))
        if hit:
            layer, opening, thr, (c0, c1), _ = hit
            raise PlaceError(
                f"{kind}MOS strip height profile {prof} nm notches over columns {c0}..{c1}, leaving an "
                f"opening of {opening} nm in {layer} between the taller runs, under the {thr} nm {layer}.space "
                f"minimum (space-or-notch rule); the short device is {_dev_desc(_dev_at(order, devs_, cols, c0))}")
    n_y0 = lay["n_diff_y0_nm"]
    p_y1 = H - lay["p_diff_top_margin_nm"]
    # Each strip's outer edge is fixed; the channel-facing one steps. Every
    # channel check below reads the *tallest* run, so a short device in the strip
    # cannot loosen a clearance by accident.
    n_y1 = n_y0 + max(nprof)
    p_y0 = p_y1 - max(pprof)
    if p_y0 <= n_y1:
        raise PlaceError(f"row height {H} nm leaves no channel between the NMOS and PMOS strips")
    if P // 2 - R["poly_width_nm"] // 2 < half_c:
        raise PlaceError("gate pitch too small for a contact between two gates")
    # A diffusion contact sits on a node column, a gate a half pitch beside
    # it: that span less half a contact and half a gate is what separates them.
    cont_to_poly = P // 2 - R["poly_width_nm"] // 2 - half_c
    if "cont_to_poly_nm" in R and cont_to_poly < R["cont_to_poly_nm"]:
        raise PlaceError(f"gate pitch {P} nm leaves {cont_to_poly} nm between a diffusion contact and the gate "
                         f"beside it, under cont_to_poly_nm={R['cont_to_poly_nm']} nm")
    S = Shapes()

    # Each strip's diffusion nodes as (net, x, boundary, side): the
    # boundary is the node's column boundary, and side is 'L' or 'R' on the two
    # nodes a this-strip break leaves where one shared node used to be (the
    # column across the gap belongs to the other chain); None elsewhere. A
    # device's F fingers append F boundaries after the head one, alternating
    # l, r, l, ...; a chain shares its boundary nodes, so only a break appends
    # the next chain's head node. After the last crossing the diffusion stays
    # continuous through the tail, so place its one contact site at block end.
    def strip_nodes(order, devs_, brkc):
        out = [(order[0][1], bx[0], 0, None)]
        for k, (i, l, r) in enumerate(order):
            F = devs_[i][5]
            block = blocks[k]
            jc = block.start
            if jc in brkc:
                out.append((l, bx[jc] + brk_w, jc, "R"))
            for finger in range(1, F + 1):
                b = block.stop if finger == F else jc + finger
                net = end_net(l, r, finger)
                out.append((net, bx[b], b, "L" if b in brkc else None))
        return out

    nnodes, pnodes = strip_nodes(nord, ndevs, nbrk_c), strip_nodes(pord, pdevs, pbrk_c)
    node_xs = sorted({x for nodes_ in (nnodes, pnodes) for (_, x, _, _) in nodes_})

    # Poly extents, needed before the well box because the well tap sits poly-clear
    # above the PMOS strip and the n-well has to enclose it.
    pw = R["poly_width_nm"]
    ext = R["poly_endcap_nm"]
    # Fingers of one device are joined by a poly bridge below the NMOS diffusion,
    # poly_to_activ clear of it; only those columns grow down to the bridge.
    # A PMOS device whose fingers include columns its NMOS counterpart does not
    # occupy cannot use that bridge -- those stripes must clear the NMOS
    # diffusion instead of crossing it -- so it gets a second bridge above the
    # PMOS strip, poly_to_activ clear of it in the other direction.
    bridge_y1 = n_y0 - R["poly_to_activ_nm"]
    bridge_y0 = bridge_y1 - pw
    tbridge_y0 = p_y1 + R["poly_to_activ_nm"]
    tbridge_y1 = tbridge_y0 + pw
    top_bridge = [pos for pos, (n, p) in enumerate(zip(nfing, pfing)) if p > n]
    # Devices that share a gate net and sit side by side in the gate order are
    # one gate: a poly bridge joins them like the fingers of one device and
    # they get one pad (issue #386). A gate net split across non-adjacent
    # positions would need a Metal1 join across other nets' stubs.
    gates = [ndevs[i][2] for i, _, _ in nord]
    run_starts = _gate_run_starts(gates)
    run_counts = {}
    for pos in run_starts:
        g = gates[pos]
        run_counts[g] = run_counts.get(g, 0) + 1
    split = [g for g, count in run_counts.items() if count > 1]
    if split:
        raise PlaceError(f"gate net {min(split)} drives the columns of devices that are not adjacent in the gate order; "
                         "only side-by-side devices are joined (by a poly bridge), a Metal1 join would "
                         "cross other nets' stubs")
    gate_groups = [range(start, stop) for start, stop in zip(run_starts, run_starts[1:] + [len(gates)])]
    bridged = set()  # positions whose stripes join a bridge shared with a neighbouring device
    for grp in gate_groups:
        if len(grp) > 1:
            if any(nfing[pos] != pfing[pos] for pos in grp):
                raise PlaceError(f"gate net {gates[grp[0]]} drives adjacent devices whose NMOS and PMOS finger counts "
                                 "differ; the shared poly bridge needs full-height stripes")
            bridged.update(grp)
    multi = any(n > 1 for n in nfing) or bool(bridged)
    poly_y0 = min(n_y0 - ext, bridge_y0) if multi else n_y0 - ext
    poly_y1 = p_y1 + (max(ext, R["poly_to_activ_nm"] + pw) if top_bridge else ext)

    # Well/substrate tap bands, one per rail. Without them extraction puts the
    # NMOS body on the deck-synthesized substrate net and the PMOS body on an
    # anonymous n-well net, so every device body is unverified against the
    # reference netlist's VSS/VDD (issue #73). The band is one contact tall plus
    # the diffusion enclosure on each side, pushed as close to its rail as the
    # diffusion spacing and the field-poly clearance allow -- for a multi-finger
    # cell the poly bridge, not the NMOS diffusion, is what binds on the VSS side.
    if p_y0 - n_y1 <= 2 * sd:
        raise PlaceError(f"channel {p_y0 - n_y1} nm is narrower than the two implant enclosures "
                         f"(2 x sd_enc_activ {sd} nm): psd over the PMOS strip would overlap nsd "
                         "over the NMOS strip, which is not a mask either tool can resolve")
    tap_h = R["cont_nm"] + 2 * R["activ_enc_cont_nm"]
    sub_y1 = min(n_y0 - R["activ_space_nm"], poly_y0 - R["poly_to_activ_nm"])
    well_y0 = max(p_y1 + R["activ_space_nm"], poly_y1 + R["poly_to_activ_nm"])
    # The tap implant abuts the device implant of the opposite type instead of
    # overlapping it: psd over nsd is not a mask either tool can resolve. That
    # implant ends sd_enc_activ from the device diffusion; where it would reach
    # the band, the band moves off its rail, to one contact enclosure inside
    # its own implant (pSD.j of the maximal SG13G2 deck measures the substrate
    # tap's implant to the NMOS diffusion, issue #494). A band the implant does
    # not reach stays put, so configs that placed before keep their bytes.
    if n_y0 - sd <= sub_y1:
        sub_y1 = n_y0 - sd - R["activ_enc_cont_nm"]
    if p_y1 + sd >= well_y0:
        well_y0 = p_y1 + sd + R["activ_enc_cont_nm"]
    sub_y0 = sub_y1 - tap_h
    well_y1 = well_y0 + tap_h
    # The tap column (issue #529): `_tie_column` places it or refuses.
    if "row_edge_setback_nm" in R:
        raise PlaceError("row_edge_setback_nm is drawn by the maze plan (stage_order) only")
    if tap_col:
        if p_y1 - p_y0 > R.get("nwell_edge_strip_nm", H):
            raise PlaceError(f"nwell_edge_strip_nm={R['nwell_edge_strip_nm']} nm is under the {p_y1 - p_y0} nm PMOS "
                             "strip, and only the maze plan (stage_order) stands the deeper well back")
        wt_y0 = min(p_y0, p_y1 - R.get("well_tie_min_height_nm", 0))  # the well tie's bottom
        tap_x0, cut_x0, tap_x1, tap_imp_x1 = _tie_column(lay, R, grid, H, n_y0, n_y1, wt_y0, p_y1,
                                                         bx[0] - act_hang)

    # Diffusion, implants, well: one rectangle per run of equal-height columns,
    # cut at this strip's own breaks. Neighbouring runs each reach `act_hang`
    # past the node column they share, so they overlap there and merge into one
    # stepped polygon; the implants and the n-well follow the same step with
    # their own overhang, so one rectangle over the tallest run would
    # over-enclose the short ones and can break the implant space rule against
    # a neighbouring cell. Across a break the activ and implant rectangles part
    # by the gap width (each hanging off its own node); across a phantom break
    # -- the other strip's break, this strip's chain continues -- and for the
    # n-well at any break, they reach to the gap's midpoint and merge.
    ax0, ax1 = bx[0] - act_hang, bx[N] + act_hang
    nwe = R["nwell_enc_pactiv_nm"]
    active_runs = {"n": [], "p": []}  # drawn left edge, right edge and height
    for strip, prof, brkc in (("n", nprof, nbrk_c), ("p", pprof, pbrk_c)):
        edge = strip_edges(brkc)
        for c0, c1, h in _runs(prof, brkc):
            left, right = edge(c0, act_hang, False), edge(c1 + 1, act_hang, True)
            active_runs[strip].append((left, right, h))
            if strip == "n":
                S.box("activ", left, n_y0, right, n_y0 + h)
                imp_x0, imp_x1 = edge(c0, act_hang + sd, False), edge(c1 + 1, act_hang + sd, True)
                S.box("nsd", imp_x0, n_y0 - sd, imp_x1, n_y0 + h + sd)
            else:
                S.box("activ", left, p_y1 - h, right, p_y1)
                imp_x0, imp_x1 = edge(c0, act_hang + sd, False), edge(c1 + 1, act_hang + sd, True)
                imp_y1 = p_y1 + sd
                if tap_col:
                    # To the row edge and the right cell edge, where the
                    # mirrored or next cell's implant merges with it.
                    imp_y1 = max(imp_y1, H)
                    if c1 == N - 1:
                        imp_x1 = max(imp_x1, W)
                S.box("psd", imp_x0, p_y1 - h - sd, imp_x1, imp_y1)
        if strip == "p":
            for c0, c1, h in _runs(nwell_prof, brkc):
                left, right = (edge(c0, act_hang + nwe, False, "nwell"),
                               edge(c1 + 1, act_hang + nwe, True, "nwell"))
                if lay.get("nwell_to_edges") or tap_col:
                    # Cells abutted along a row share one well: the first and
                    # last run reach the cell edges.
                    left, right = (min(left, 0) if c0 == 0 else left, max(right, W) if c1 == N - 1 else right)
                top = well_y1 + R["nwell_enc_nactiv_nm"]
                bottom = p_y1 - h - nwe
                if tap_col:
                    # The well tie sits in the column, inside the row: enclose
                    # it, and end on the row edge the mirrored row shares.
                    top = H
                    if c0 == 0:
                        # The tie is as tall as the tallest run, which
                        # need not be this one.
                        left = min(left, tap_x0 - R["nwell_enc_nactiv_nm"])
                        bottom = min(bottom, p_y0 - R["nwell_enc_nactiv_nm"])
                    if wt_y0 < p_y0:
                        # A grown tie takes the whole well bottom down with it.
                        bottom = min(bottom, wt_y0 - max(nwe, R["nwell_enc_nactiv_nm"]))
                S.box("nwell", left, bottom, right, top)

    # Poly columns: one stripe per gate column, crossing whichever strip holds
    # a finger there. A stripe whose column the other strip's device does not
    # occupy must clear that strip's diffusion instead of crossing it (a poly
    # edge over node diffusion would be a parasitic channel): it stops
    # poly_to_activ past the tallest run within that distance of either edge.
    poly_gap = R["poly_to_activ_nm"]

    def run_height(c, strip, margin):
        x0, x1 = gate_x[c] - pw // 2 - margin, gate_x[c] + pw // 2 + margin
        return max(h for left, right, h in active_runs[strip] if left < x1 and x0 < right)

    for c, pos in enumerate(cols):
        offset = c - blocks[pos].start
        y0 = min(n_y0 - ext, bridge_y0) if nfing[pos] > 1 or pos in bridged else n_y0 - ext
        y1 = poly_y1
        if offset >= min(nfing[pos], pfing[pos]):
            pmos_only = offset >= nfing[pos]
            # Measure the crossed diffusion under the stripe and the opposite
            # diffusion over the stripe plus its required lateral clearance.
            n_edge = n_y0 + run_height(c, "n", poly_gap if pmos_only else 0)
            p_edge = p_y1 - run_height(c, "p", 0 if pmos_only else poly_gap)
            available = p_edge - n_edge - poly_gap
            if available < ext:
                raise PlaceError(f"stopped poly stripe in column {c} has {available} nm for its endcap "
                                 f"with poly_to_activ_nm={poly_gap} nm, below poly_endcap_nm={ext} nm")
            if pmos_only:
                y0 = n_edge + poly_gap
            else:
                y1 = p_edge - poly_gap
        S.box("gatpoly", gate_x[c] - pw // 2, y0, gate_x[c] + pw // 2, y1)
    for block, n in zip(blocks, nfing):
        if n > 1:
            S.box("gatpoly", gate_x[block.start] - pw // 2, bridge_y0, gate_x[block[n - 1]] + pw // 2, bridge_y1)
    for grp in gate_groups:
        if len(grp) > 1:
            S.box("gatpoly", gate_x[blocks[grp[0]].start] - pw // 2, bridge_y0,
                  gate_x[blocks[grp[-1]][-1]] + pw // 2, bridge_y1)
    for pos in top_bridge:
        block = blocks[pos]
        S.box("gatpoly", gate_x[block.start] - pw // 2, tbridge_y0, gate_x[block[-1]] + pw // 2, tbridge_y1)

    # Tap bands: activ + the tie implant + one contact per node column. The
    # contact is centred in the band, which puts it on the rail for a cell whose
    # band is not pushed off-centre; the Metal1 patch below closes the rest.
    taps = []  # (net, contact y0, contact y1)
    for ty0, ty1, implant, imp_y0, imp_y1, net in (() if tap_col else (
            (sub_y0, sub_y1, "psd", sub_y0 - sd, n_y0 - sd, vss),
            (well_y0, well_y1, "nsd", p_y1 + sd, well_y1 + sd, vdd))):
        S.box("activ", ax0, ty0, ax1, ty1)
        S.box(implant, ax0 - sd, imp_y0, ax1 + sd, imp_y1)
        cy = (ty0 + ty1) // 2 - half_c
        for x in node_xs:
            S.box("cont", x - half_c, cy, x + half_c, cy + R["cont_nm"])
        taps.append((net, cy, cy + R["cont_nm"]))
        # The band was derived from the extreme edges of the device shapes; check
        # it against every shape actually drawn rather than trusting that sum.
        band = (ax0, ty0, ax1, ty1)
        for layer, gap in (("activ", R["activ_space_nm"]), ("gatpoly", R["poly_to_activ_nm"])):
            for b in S.boxes:
                if b[0] == layer and b[1:] != band and _overlap_or_close(band, b[1:], gap):
                    raise PlaceError(f"{net} tap band {ty0}..{ty1} nm is not {gap} nm clear of "
                                     f"{layer} at {b[1:]}")

    # Contacts per node (stacked inside the diffusion) and the M1 stub on them.
    # A landing is one Metal1 endcap enclosure wider than its contact on each
    # side (M1.c1 of the maximal SG13G2 deck): with both sides held, a wire
    # that ends on the contact may end flush with it.
    mw = R["m1_width_nm"]
    cont = R["cont_nm"]
    me = R.get("m1_enc_cont_nm", 0)
    landing_w = max(mw, cont + 2 * me)
    enc = R["activ_enc_cont_nm"]

    def contact_ys(y0, y1, what):
        return _contact_rows(y0, y1, what, R, grid)

    column_m1 = []  # (net, rect): each tie's strap to its rail
    if tap_col:
        strap_x0 = cut_x0 - (landing_w - cont) // 2
        for ty0, ty1, implant, net in ((n_y0, n_y1, "psd", vss), (wt_y0, p_y1, "nsd", vdd)):
            S.box("activ", tap_x0, ty0, tap_x1, ty1)
            S.box(implant, 0, ty0 - R["tap_implant_enc_nm"], tap_imp_x1, ty1 + R["tap_implant_enc_nm"])
            ys = contact_ys(ty0, ty1, f"the {net} tie")
            for cy in ys:
                S.box("cont", cut_x0, cy, cut_x0 + cont, cy + cont)
            y0, y1 = (-rail // 2, ys[-1] + cont) if net == vss else (ys[0], H + rail // 2)
            column_m1.append((net, (strap_x0, y0, strap_x0 + landing_w, y1)))

    # The poly link's inverter block, and the break to the block it drives.
    link_block, link_x, link_cuts, link_poly = range(0), None, [], []
    if poly_link is not None:
        link_pos = gates.index(poly_link) - 1
        if (link_pos < 0 or poly_link not in nord[link_pos][1:] or poly_link not in pord[link_pos][1:]
                or blocks[link_pos].stop not in nbrk_c & pbrk_c):
            raise PlaceError(f"net {poly_link} has no inverter across a common break from the gate it drives")
        link_block = blocks[link_pos]
        link_x = (bx[link_block.stop] + brk_w // 2) // grid * grid

    def in_link(b, bside):
        """Whether the node at boundary `b` belongs to the link's inverter."""
        return (link_block.start < b < link_block.stop or (b == link_block.start and bside == "R")
                or (b == link_block.stop and bside == "L"))

    net_m1 = {}  # net -> list of (rect, side): one per diffusion node
    strip_m1 = []  # local straps across the folded stack's alternating contact rows
    # An output strapped on both strips -- a folded inverter's, whose islands
    # alternate with the rail and so always include the leftmost node of each
    # -- crosses the channel in its first column, as the stage output does.
    crossing = (set(cell["outputs"]) & set(strip_edges_by_net["n"]) & set(strip_edges_by_net["p"])
                if strip_edges_by_net else set())
    for strip, nodes_, order, devs_, prof, side, brkc in (
            ("n", nnodes, nord, ndevs, nprof, "below", nbrk_c),
            ("p", pnodes, pord, pdevs, pprof, "above", pbrk_c)):
        local = {}
        drawn = []  # (net, rect, boundary) of every node of this strip, in column order
        link_drains, link_rail = [], None  # the link inverter's drain contacts, its rail contacts' channel edge
        for net, x, b, bside in nodes_:
            # The node's contact stack has to fit inside every neighbouring
            # column of its own chain, so the contact floor is a per-device
            # limit: a device folded short cannot hold a contact even where its
            # taller neighbour could. Sizing from the shorter column also names
            # that device in the failure.
            cs = [cc for cc in (b - 1 if bside != "R" else -1, b if bside != "L" else N)
                  if 0 <= cc < N]
            c = min(cs, key=lambda cc: prof[cc])
            h = prof[c]
            y0, y1 = (n_y0, n_y0 + h) if strip == "n" else (p_y1 - h, p_y1)
            cys = contact_ys(y0, y1, _dev_desc(_dev_at(order, devs_, cols, c)))
            channel_side = strip_edges_by_net[strip].get(net) if strip_edges_by_net else None
            if channel_side is not None:
                take_upper = channel_side if strip == "n" else not channel_side
                cys = [cys[-1] if take_upper else cys[0]]
            linked = link_block and in_link(b, bside)
            if linked:
                # The rail contacts take the diffusion's rail edge and the
                # drains its channel edge, so the drains' bar clears the rail
                # drops on its way to the break.
                low, high = -(-(y0 + enc) // grid) * grid, (y1 - enc - cont) // grid * grid
                cys = [low if (strip == "n") == (net != poly_link) else high]
            for cy in cys:
                S.box("cont", x - half_c, cy, x + half_c, cy + R["cont_nm"])
            lo, hi = cys[0], cys[-1] + R["cont_nm"]
            if linked and net == poly_link:
                link_drains.append((x - landing_w // 2, lo, x - landing_w // 2 + landing_w, hi))
                continue
            if linked:
                link_rail = hi if strip == "n" else lo
            if net == vss and strip == "n":
                lo = -rail // 2
            elif net == vdd and strip == "p":
                hi = H + rail // 2
            elif net in (vss, vdd):
                raise PlaceError(f"{strip.upper()}MOS diffusion node on rail {net} of the wrong polarity")
            left = x - landing_w // 2
            rect = (left, lo, left + landing_w, hi)
            drawn.append((net, rect, b))
            if channel_side is not None and net not in (vss, vdd):
                local.setdefault(net, []).append((rect, h, b))
            else:
                net_m1.setdefault(net, []).append((rect, side))
        if link_drains:
            # One bar over the drains, past the rail drops, to a contact on
            # the link's poly in the break.
            bar = ((link_rail + R["m1_space_nm"], link_rail + R["m1_space_nm"] + landing_w) if strip == "n"
                   else (link_rail - R["m1_space_nm"] - landing_w, link_rail - R["m1_space_nm"]))
            strip_m1.append((poly_link, (link_drains[0][0], bar[0], link_x - landing_w // 2 + landing_w, bar[1])))
            for x0, y0, x1, y1 in link_drains:
                strip_m1.append((poly_link, (x0, min(y0, bar[0]), x1, max(y1, bar[1]))))
            link_cuts.append((link_x - half_c, bar[0], link_x + half_c, bar[0] + cont))
        straps = []
        for net, items in local.items():
            # All contacts of this net lie on one edge, including across
            # breaks. The leftmost stage-output contact also faces the
            # output contact in the opposite strip. A node in a shorter
            # column, whose contact row is not the strap's, is an island of
            # its net's channel run instead (the series-parallel shape).
            tall = max(h for _, h, _ in items)
            lo, hi = next((r[1], r[3]) for r, h, _ in items if h == tall)
            on_row = [(r, b) for r, h, b in items if (r[1], r[3]) == (lo, hi)]
            off_row = [(r, h) for r, h, _ in items if (r[1], r[3]) != (lo, hi)]
            if any(h >= tall for _, h in off_row):
                raise PlaceError(f"folded stack contacts of {net} do not share a row")
            # Across a diffusion break, another net's node on this row between
            # two of this net's nodes -- the rail drop of the next chain's
            # rail-side device, in the two series chains of issue #384 -- parts
            # the strap there: each part is its own strap and, for the stage
            # output, its own terminal of the channel run. Within a chain the
            # strap stays one.
            row = (lo, max(hi, lo + mw))
            pieces = [[on_row[0]]]
            for rect, b in on_row[1:]:
                (prev, last), = pieces[-1][-1:]
                if (any(last <= k <= b for k in brkc)
                        and any(net2 != net and prev[0] + prev[2] < r2[0] + r2[2] < rect[0] + rect[2]
                                   and r2[1] < row[1] and r2[3] > row[0] for net2, r2, _ in drawn)):
                    pieces.append([])
                pieces[-1].append((rect, b))
            if len(pieces) > 1 and net != stack_signal and net not in crossing:
                raise PlaceError(f"folded stack strap of {net} parts where another net's node takes its row; "
                                 "only the stage output's parts join, on its channel run")
            straps.append((net, row, [[r for r, _ in piece] for piece in pieces], off_row))

        def crossed(net, rect, row):
            """A riser from `rect` up (down) to the channel from the contact
            row `row` crosses a strap of another net of this strip that lies
            between that row and the channel."""
            return any(net2 != net and (row2[0] >= row[1] if strip == "n" else row2[1] <= row[0])
                       and _overlap_or_close((rect[0], 0, rect[2], 1), (p[0][0], 0, p[-1][2], 1), R["m1_space_nm"])
                       for net2, row2, pieces2, _ in straps for p in pieces2)

        for net, row, pieces, off_row in straps:
            for piece in pieces:
                strip_m1.append((net, (piece[0][0], row[0], piece[-1][2], row[1])))
                if net == stack_signal or net in crossing:
                    # The riser leaves the strap at its first end that it can:
                    # the left one, unless a junction's strap runs past it.
                    net_m1.setdefault(net, []).append(
                        (next((rect for rect in (piece[0], piece[-1]) if not crossed(net, rect, row)), piece[0]), side))
            for rect, _ in off_row:
                net_m1.setdefault(net, []).append((rect, side))

    # Gate contacts: a poly pad in the channel, on the column's poly. It
    # encloses the contact and, where it leaves the stripe, is itself a poly
    # line, so it is no lower than the minimum poly width.
    pad_h = max(R["cont_nm"] + 2 * R["poly_enc_cont_nm"], pw)
    gate_pad_y = p_y0 - R["poly_to_activ_nm"] - R["poly_enc_cont_nm"] - R["cont_nm"]
    # The same pad on the channel floor, as high as the NMOS strip allows.
    low_pad_y = -(-(n_y1 + R["poly_to_activ_nm"] + R["poly_enc_cont_nm"]) // grid) * grid
    if p_y0 - R["poly_to_activ_nm"] - pad_h < n_y1 + R["poly_to_activ_nm"]:
        raise PlaceError("channel too short for a gate contact pad")

    def pad_y0(py):
        """Bottom of the poly pad of a gate contact at `py`. A pad taller than
        its contact needs grows away from the strip its contact is placed
        against: up from the channel floor, down from under the PMOS strip."""
        return (py if py == low_pad_y else py + cont + 2 * R["poly_enc_cont_nm"] - pad_h) - R["poly_enc_cont_nm"]

    if poly_link is not None:
        # The link: a pad-wide stem in the break over both contacts, and an
        # arm at pad height to the driven gate's nearest finger, whose bridge
        # joins the others. It carries the net past every Metal1 wire between
        # the two contacts. Like the pad, the stem encloses its contacts and
        # is no narrower than the minimum poly width, rounded up to the grid;
        # it spans the arm, so neither is it shorter.
        arm_y = pad_y0(gate_pad_y)
        stem_half = max(half_c + R["poly_enc_cont_nm"], -(-pw // (2 * grid)) * grid)
        stem = (link_x - stem_half, min(arm_y, *(r[1] - R["poly_enc_cont_nm"] for r in link_cuts)),
                link_x + stem_half, max(arm_y + pad_h, *(r[3] + R["poly_enc_cont_nm"] for r in link_cuts)))
        finger = link_block.stop
        link_poly = [stem, (stem[0], arm_y, gate_x[finger] + pw // 2, arm_y + pad_h)]
        for r in link_poly:
            if any(b[0] == "activ" and _overlap_or_close(r, b[1:], R["poly_to_activ_nm"]) for b in S.boxes):
                raise PlaceError(f"the poly link of net {poly_link} is not clear of the diffusion beside its break")
            if any(_overlap_or_close(r, (gate_x[k] - pw // 2, r[1], gate_x[k] + pw // 2, r[3]), R["poly_space_nm"])
                   for k in range(N) if k != finger):
                raise PlaceError(f"the poly link of net {poly_link} is not clear of another gate")
            S.box("gatpoly", *r)
        for r in link_cuts:
            # Against every diffusion and tap contact, and the link's other one.
            if any(b[0] == "cont" and _overlap_or_close(r, b[1:], R["cont_space_nm"]) for b in S.boxes):
                raise PlaceError(f"a contact of the poly link of net {poly_link} is not "
                                 f"{R['cont_space_nm']} nm clear of another contact")
            S.box("cont", *r)
        S.labels.append(("metal1_label", link_x, link_cuts[0][1] + half_c, poly_link))

    track_base = n_y1 - R["activ_enc_cont_nm"] + R["m1_space_nm"]  # clear the NMOS contact stubs
    break_gate = None
    if pad_run is not None:
        # The linked inverter's input: both channel wires pass over its gates,
        # so its contact goes in the NMOS break before the inverter, under the
        # stage output's run. Its poly rises from the bridge that joins the
        # gate's fingers across the break. The Metal1 fills the height between
        # the rail and the run, and the label takes the highest grid point
        # the contact fits.
        break_gate, start = gates[link_pos], link_block.start
        bar_y0, bar_y1 = rail // 2 + R["m1_space_nm"], track_base - R["m1_space_nm"]
        cy = (bar_y1 - half_c) // G * G
        stem_half = max(half_c + R["poly_enc_cont_nm"], -(-pw // (2 * grid)) * grid)
        for cx in range(-(-bx[start] // G) * G + G, bx[start] + brk_w, G):
            cut = (cx - half_c, cy - half_c, cx + half_c, cy - half_c + cont)
            stem = (cx - stem_half, bridge_y0, cx + stem_half, cut[3] + R["poly_enc_cont_nm"])
            bar = (cx - landing_w // 2, bar_y0, cx - landing_w // 2 + landing_w, bar_y1)
            if (cut[1] >= bar_y0
                    and not any(_overlap_or_close(stem, b[1:], R["poly_to_activ_nm"]) for b in S.boxes if b[0] == "activ")
                    and not any(_overlap_or_close(cut, b[1:], R["cont_space_nm"]) for b in S.boxes if b[0] == "cont")
                    and not any(_overlap_or_close(stem, (gx - pw // 2, stem[1], gx + pw // 2, stem[3]), R["poly_space_nm"])
                                for gx in gate_x)
                    and not any(_overlap_or_close(bar, r, R["m1_space_nm"])
                                for _, r in (*strip_m1, *((n2, r) for n2, att in net_m1.items() for r, _ in att)))):
                break
        else:
            raise PlaceError(f"no clear grid point for the gate contact of {break_gate} in the NMOS break "
                             "beside the inverter it drives")
        S.box("gatpoly", *stem)
        S.box("cont", *cut)
        strip_m1.append((break_gate, bar))
        link_poly.append(stem)
        S.labels.append(("metal1_label", cx, cy, break_gate))

    # A gate pad whose net is also driven from diffusion (a multi-stage cell's
    # internal net, e.g. buf's Y_i) must land on that net's route: a labelled
    # island instead is read by extraction as a split net (issue #201).
    driven = {g for g in gates if g in net_m1}
    # Horizontal tracks for signal nets with more than one attachment: every
    # diffusion node is its own island (the channels separate them, so the
    # merged strip polygon does not tie a net's repeated nodes), and each
    # strip is separate diffusion anyway -- so a net attached more than once
    # needs its Metal1 join on a channel track. That includes a net the break
    # splits across chains; the channel-track budget is the named limit it is.
    # Tracks sit at the channel bottom; gate contact pads sit at the channel top.
    # When all multi-attachment nets do not fit in the channel track budget or
    # channel height, a non-driven net whose diffusion contacts share one node
    # column joins directly in Metal1 without taking a horizontal track (issue
    # #256); cells whose tracks already fit keep their layout byte-identical.
    tracks = {}
    shared_tracks = False
    need = [n for n, att in net_m1.items() if n not in (vss, vdd) and len(att) > 1]
    need.sort(key=lambda net: (net in driven, net))
    direct = set()
    tracks_tight = (len(need) > lay["channel_tracks"]
                    or (len(need) > 1 and len(need) > _channel_capacity(track_base, gate_pad_y, R)))
    if tracks_tight or strip_m1:
        direct = {n for n in need if n not in driven and len({(r[0] + r[2]) // 2 for r, _ in net_m1[n]}) == 1}
        need = [n for n in need if n not in direct]
    # The stack's two stage-output terminals face each other. When an
    # inverter precedes them, the sole horizontal run goes straight to its
    # gate at pad height. place_gates checks it against every other net.
    # A two-input stack (issue #384) hangs the parallel strip's other output
    # nodes on the same run, under the stack's own gate pads: the run then
    # takes the channel side facing the parallel strip, and those pads the
    # other side -- the floor, when the parallel strip is the PMOS one.
    input_pad_y = driven_pad_y = gate_pad_y
    gap_pad = None
    if pad_run is not None and set(need) == {stack_signal, pad_run}:
        # Two wires of the channel, one over the other: the stage output on
        # the floor track and the far inverter's output on the pads' row,
        # which is clear once the input pads leave it. place_gates checks
        # both spans.
        tracks = {stack_signal: (track_base, track_base + mw), pad_run: (gate_pad_y, gate_pad_y + mw)}
        input_pad_y = low_pad_y
        need = []
    elif (strip_m1 and need and stack_signal in cell["outputs"] and len(nbrk_c & pbrk_c) == 1
            and driven == {need[-1]}
            and (need == [stack_signal, need[-1]] or stack_signal in direct)):
        # The input inverter and the output use opposite ends of one track:
        # the output's run, or the bar it joins by where its straps meet in
        # one column. Put the driven contact in the common break and extend
        # its poly from the adjacent finger. This stops its Metal1 before
        # the first output stub. place_gates checks both spans including the
        # landing.
        boundary, = nbrk_c & pbrk_c
        gap_pad = (boundary, (bx[boundary] + brk_w // 2) // grid * grid)
        if stack_signal in strip_edges_by_net["n"]:
            input_pad_y = low_pad_y  # PMOS parallel strip, output run above
        else:
            driven_pad_y = low_pad_y  # NMOS parallel strip, output run below
        tracks = {net: (driven_pad_y, driven_pad_y + mw) for net in need}
        need = []
    elif strip_m1 and need == [stack_signal] and stack_signal in driven:
        spine = next(r[0] + landing_w // 2 for net, r in strip_m1 if net == stack_signal)
        far = [side for rect, side in net_m1[stack_signal] if (rect[0] + rect[2]) // 2 != spine]
        below, above = far.count("below"), far.count("above")
        run_y = track_base if below > above else gate_pad_y
        tracks[stack_signal] = (run_y, run_y + mw)
        if above > below:
            input_pad_y = low_pad_y
        need = []
    elif (strip_m1 and need == [stack_signal] and stack_signal not in driven
          and {side for _, side in net_m1[stack_signal]} == {"below", "above"}):
        # A series-parallel network, or a single-stage two-input stack
        # (issue #384): the pin drives no gate. Both straps end in a channel
        # terminal -- or every pin node of the parallel strip is one -- so
        # the run takes the channel side holding the most pin nodes and
        # their risers stay short; the input pads take the other side.
        # place_gates checks every span.
        below = sum(1 for _, side in net_m1[stack_signal] if side == "below")
        run_y = track_base if below * 2 > len(net_m1[stack_signal]) else gate_pad_y
        tracks[stack_signal] = (run_y, run_y + mw)
        if run_y == gate_pad_y:
            input_pad_y = low_pad_y
        need = []
    fit_err = None
    capacity = _channel_capacity(track_base, gate_pad_y, R)
    if len(need) > lay["channel_tracks"]:
        fit_err = f"nets {need} need {len(need)} channel tracks, config allows {lay['channel_tracks']}"
    elif len(need) > capacity:
        fit_err = f"channel too short for track {capacity + 1} of net {need[capacity]}"
    else:
        for t, net in enumerate(need):
            y0 = track_base + t * (mw + R["m1_space_nm"])
            tracks[net] = (y0, y0 + mw)
    if fit_err is not None:
        if allow_shared:
            packed = _shared_tracks(need, driven, net_m1, track_base, gate_pad_y, lay, R)
            if packed is not None:
                tracks = packed
                shared_tracks = True
                fit_err = None
        if fit_err is not None:
            raise _TrackFitError(fit_err)
    trackless = sorted(n for n in driven if n not in tracks)
    if trackless:
        raise PlaceError(f"gate net(s) {trackless} driven from a single diffusion node: "
                         "no channel track to land the gate pad on")

    def build_base_m1(track_map, outer_shift):
        out = list(strip_m1)
        for net, att in sorted(net_m1.items()):
            if net in track_map:
                ty0, ty1 = track_map[net]
                xs = []
                for rect, side in att:
                    x0, y0, x1, y1 = rect
                    xc = (x0 + x1) // 2
                    if side == "below":
                        out.append((net, (x0, y0, x1, max(y1, ty1))))
                        xs.append(xc)
                    elif xc in outer_shift:
                        bx0 = outer_shift[xc]
                        bx1 = bx0 + mw
                        out.append((net, rect))
                        out.append((net, (min(x0, bx0), y0, max(x1, bx1), y0 + mw)))
                        out.append((net, (bx0, ty0, bx1, y0 + mw)))
                        xs.append(bx0 + mw // 2)
                    else:
                        out.append((net, (x0, min(y0, ty0), x1, y1)))
                        xs.append(xc)
                out.append((net, (min(xs) - mw // 2, ty0, max(xs) + mw // 2, ty1)))
            elif net in direct:
                below = [r for r, side in att if side == "below"]
                above = [r for r, side in att if side == "above"]
                xc = (att[0][0][0] + att[0][0][2]) // 2
                if xc in outer_shift and below and above:
                    bx0 = outer_shift[xc]
                    bx1 = bx0 + mw
                    hi_n = max(r[3] for r in below)
                    lo_p = min(r[1] for r in above)
                    x0, x1 = att[0][0][0], att[0][0][2]
                    for rect, _ in att:
                        out.append((net, rect))
                    out.append((net, (min(x0, bx0), hi_n - mw, max(x1, bx1), hi_n)))
                    out.append((net, (min(x0, bx0), lo_p, max(x1, bx1), lo_p + mw)))
                    out.append((net, (bx0, hi_n - mw, bx1, lo_p + mw)))
                else:
                    x0, x1 = att[0][0][0], att[0][0][2]
                    out.append((net, (x0, min(r[1] for r, _ in att), x1, max(r[3] for r, _ in att))))
            else:
                for rect, _ in att:
                    out.append((net, rect))
        return out

    # Gate pads: one per device (its fingers are bridged), poly + contact + M1, on
    # the first finger/side whose M1 and poly neighbours leave room. A driven
    # gate's Metal1 is a riser from its net's track up to the pad plus the track
    # grown out to meet it, so the pad is a terminal of its net's route
    # (issue #201); an input gate keeps the standalone pad.
    ch_lo, ch_hi = n_y1, p_y0
    grid_ys = sorted((y for y in range((ch_lo // G + 1) * G, ch_hi, G)),
                     key=lambda y: abs(y - (gate_pad_y + half_c)))
    gate_order = sorted(((grp[0], gates[grp[0]]) for grp in gate_groups
                         if gates[grp[0]] not in (poly_link, break_gate)),
                        key=lambda t: (t[1] not in driven, t[0]))
    group_cols = {grp[0]: range(blocks[grp[0]].start, blocks[grp[-1]].stop) for grp in gate_groups}
    pad_half = R["poly_enc_cont_nm"] + half_c
    existing_conts = [b[1:] for b in S.boxes if b[0] == "cont"]

    def input_routes(cx, py, node_columns, *, allow_compact=False):
        # Cover the contact and keep the horizontal run at least one wire wide.
        # Without an endcap enclosure the pad's metal ends flush with the
        # contact's bottom; with one it may also drop toward the channel floor,
        # where nothing is in the way, to reach the Metal1 minimum area.
        left = cx - landing_w // 2
        right, top = left + landing_w, py + landing_w
        minimum = R.get("m1_min_area_nm2")
        for drop in (0, 4 * me) if me else (0,):
            bottom = py - drop
            for gx in node_columns:
                bar_left = gx - mw // 2
                bar_right = bar_left + mw
                bridge = (min(left, bar_left), bottom, max(right, bar_right), top)
                for gy in grid_ys:
                    # Extend past the grid point as far as clearance allows.
                    for e in range(mw // 2, -1, -grid):
                        bar = (bar_left, min(bottom, gy - e), bar_right, max(top, gy + e))
                        if minimum and _rect_area(bridge) + mw * (max(0, bar[3] - top) + max(0, bottom - bar[1])) < minimum:
                            continue
                        yield gx, gy, [bridge, bar]
            if allow_compact:
                compact = (left, bottom, right, top)
                if not declared_grid:
                    yield None, None, [compact]
                else:
                    # The pin is labelled on this pad alone, so it must hold
                    # a point of the declared grid.
                    pts = _grid_points(compact, G)
                    if pts:
                        lx, ly = min(pts, key=lambda p: (abs(p[0] - cx), abs(p[1] - py - half_c), p))
                        yield lx, ly, [compact]

    def driven_route(net, cx, py, track):
        ty0, ty1 = track
        xs = [(r[0] + r[2]) // 2 for r, _ in net_m1[net]] + [cx]
        left, right = min(xs) - mw // 2, max(xs) - mw // 2 + mw
        pad_left = cx - landing_w // 2
        pad = (pad_left, py, pad_left + landing_w, py + cont)
        if ty0 <= pad[1] and pad[3] <= ty1:
            # The track covers the cut vertically. Grow either endpoint to
            # cover the full landing horizontally before checking spacing.
            return [(min(left, pad[0]), ty0, max(right, pad[2]), ty1)]
        wire_left = cx - mw // 2
        riser = (wire_left, min(ty0, py), wire_left + mw, max(ty1, pad[3]))
        return [pad, riser, (left, ty0, right, ty1)]

    def shiftable_outer(track_map):
        """Outer node columns (bx[0], bx[N]) whose channel-spanning bar can jog
        outward into the cell margin without disturbing its diffusion contacts."""
        out = {}
        for xc in (bx[0], bx[N]):
            for net, att in net_m1.items():
                if net in direct:
                    below = [r for r, s in att if s == "below" and (r[0] + r[2]) // 2 == xc]
                    above = [r for r, s in att if s == "above" and (r[0] + r[2]) // 2 == xc]
                    if below and above and max(r[3] for r in below) - min(r[1] for r in below) >= mw and max(r[3] for r in above) - min(r[1] for r in above) >= mw:
                        out[xc] = net
                elif net in track_map:
                    above = [r for r, s in att if s == "above" and (r[0] + r[2]) // 2 == xc]
                    if above and max(r[3] for r in above) - min(r[1] for r in above) >= mw:
                        out[xc] = net
        return out

    rails = [(vss, (0, -rail // 2, W, rail // 2)),
             (vdd, (0, H - rail // 2, W, H + rail // 2))]

    def m1_clean(m1_list):
        all_m1 = m1_list + rails
        for i, (na, ra) in enumerate(all_m1):
            for nb, rb in all_m1[i + 1:]:
                if na != nb and _overlap_or_close(ra, rb, R["m1_space_nm"]):
                    return False
        return True

    def place_gates(track_map, driven_pad_y, *, extended=False, input_pad_y=None):
        """Place gate pads for every device in `gate_order`.

        Standard mode (`extended=False`) tries the two flanking side pads per
        finger with incremental Metal1 checks. Extended mode (`extended=True`,
        issue #256) is the multi-stage fallback: straddling poly pads, on-track
        driven pads when channel height permits, contact-spacing checks, and
        outward-shifted channel bars on the outer node columns (bx[0], bx[N]).
        `input_pad_y` is the contact height of an input pad (`gate_pad_y`
        unless a folded stack moves them to the channel floor).
        """
        input_pad_y = gate_pad_y if input_pad_y is None else input_pad_y
        # A grouped stack reserves its aligned stage-output column as a pin
        # access point. Its folded gates have other columns for their pads.
        outer_cols = shiftable_outer(track_map) if extended and not strip_m1 else {}
        outer_shift = {}
        base_m1 = build_base_m1(track_map, {})
        if not extended and shared_tracks and not m1_clean(base_m1):
            return None, None
        allow_compact = not extended and (not shared_tracks or not grid_ys)
        poly_pads = list(link_poly)
        placed_conts = list(existing_conts) if extended else None
        placed_gate_m1 = []
        placements = []
        edge_margin = R["m1_space_nm"] // 2
        max_straddle = max(0, pad_half - pw // 2)
        half_def = max(0, -(-((2 * pad_half + R["poly_space_nm"] - P + 1) // 2) // grid) * grid)

        def cx_candidates(j):
            if j == 0 and N > 1:
                pref = -min(half_def, max_straddle)
            elif j == N - 1 and N > 1:
                pref = min(half_def, max_straddle)
            else:
                pref = 0
            lo_cx = -(-(gate_x[j] - max_straddle) // grid) * grid
            hi_cx = ((gate_x[j] + max_straddle) // grid) * grid
            xs = list(range(lo_cx, hi_cx + 1, grid))
            for side_cx in (gate_x[j] - pad_half, gate_x[j] + pad_half):
                if side_cx % grid == 0 and side_cx not in xs:
                    xs.append(side_cx)
            xs.sort(key=lambda x: (abs(x - (gate_x[j] + pref)), abs(x - gate_x[j]), x))
            return xs

        def label_columns(cx):
            """Grid columns the Metal1 of a pad contact at `cx` reaches by its
            bridge: every column of the routing grid within half a pitch of it
            plus the straddle, left to right. On a grid equal to the pitch
            these are the node columns beside the gate."""
            reach = P // 2 + max_straddle
            return tuple(gx for gx in range(-(-(cx - reach) // G) * G, cx + reach + 1, G)
                         if mw // 2 <= gx <= W - mw // 2)

        for pos, g in gate_order:
            mine = group_cols[pos]
            py = driven_pad_y if g in driven else input_pad_y
            if extended:
                unshifted_m1 = base_m1 + placed_gate_m1
            else:
                others = [r for n2, r in (*base_m1, *placed_gate_m1) if n2 != g]
                if shared_tracks:
                    others.extend(r for _, r in rails)
            placed = None
            for j in mine:
                if gap_pad is not None and g in driven:
                    boundary, cx = gap_pad
                    if j not in (boundary - 1, boundary):
                        continue
                    cx_items = [(cx, ())]
                elif extended:
                    cx_items = [(cx, label_columns(cx)) for cx in cx_candidates(j)]
                else:
                    cx_items = [(cx, label_columns(cx)) for cx in (gate_x[j] - pad_half, gate_x[j] + pad_half)]
                for cx, node_cols in cx_items:
                    if cx - pad_half < 0 or cx + pad_half > W:
                        continue
                    ppad = (min(cx - pad_half, gate_x[j] - pw // 2), pad_y0(py),
                            max(cx + pad_half, gate_x[j] + pw // 2), pad_y0(py) + pad_h)
                    # The pad merges with its own column's stripe, but the space
                    # rule is blind to nets, so every *other* stripe -- including
                    # the other fingers of the same gate, which the pad only sits
                    # 55 nm from at the shipped pitch -- must be poly_space clear.
                    others_poly = [(gate_x[k] - pw // 2, ppad[1], gate_x[k] + pw // 2, ppad[3])
                                   for k in range(N) if k != j] + poly_pads
                    if any(_overlap_or_close(ppad, r, R["poly_space_nm"]) for r in others_poly):
                        continue
                    crect = None
                    if extended:
                        crect = (cx - half_c, py, cx + half_c, py + cont)
                        if any(_overlap_or_close(crect, r, R["cont_space_nm"]) for r in placed_conts):
                            continue
                    # An input pin's label sits on a grid point (node column x, a grid
                    # y in the channel) that the pad's Metal1 reaches by a vertical
                    # bar on the node column, just long enough. A driven gate's
                    # riser runs from its net's track up to the pad, so the pad
                    # stays a terminal of the net's route (issue #201).
                    if g in driven:
                        cands = [(None, None, driven_route(g, cx, py, track_map[g]))]
                    else:
                        cands = input_routes(cx, py, node_cols, allow_compact=allow_compact)
                    for lx, ly, pieces in cands:
                        if not extended:
                            if any(_overlap_or_close(piece, r, R["m1_space_nm"])
                                   for piece in pieces for r in others):
                                continue
                            placed = (cx, py, pieces, ppad, None, lx, ly, outer_shift, base_m1)
                            break
                        trial_shift = outer_shift
                        next_base = base_m1
                        gate_pieces = [(g, p) for p in pieces]
                        if not m1_clean(unshifted_m1 + gate_pieces):
                            # Try shifting an adjacent outer-column bar outward into the cell margin.
                            adj_outer = []
                            if j == 0 and bx[0] in outer_cols and outer_cols[bx[0]] != g:
                                adj_outer.append((bx[0], -1))
                            if j == N - 1 and bx[N] in outer_cols and outer_cols[bx[N]] != g:
                                adj_outer.append((bx[N], 1))
                            if not adj_outer:
                                continue
                            trial_shift = dict(outer_shift)
                            feasible = True
                            for xc, sdir in adj_outer:
                                if sdir < 0:
                                    bx0 = ((min(p[0] for p in pieces) - R["m1_space_nm"] - mw) // grid) * grid
                                    cur = trial_shift.get(xc, xc - mw // 2)
                                    bx0 = min(bx0, cur)
                                    if bx0 < edge_margin:
                                        feasible = False
                                        break
                                else:
                                    bx0 = -(-(max(p[2] for p in pieces) + R["m1_space_nm"]) // grid) * grid
                                    cur = trial_shift.get(xc, xc - mw // 2)
                                    bx0 = max(bx0, cur)
                                    if bx0 + mw > W - edge_margin:
                                        feasible = False
                                        break
                                trial_shift[xc] = bx0
                            if not feasible:
                                continue
                            next_base = build_base_m1(track_map, trial_shift)
                            if not m1_clean(next_base + placed_gate_m1 + gate_pieces):
                                continue
                        placed = (cx, py, pieces, ppad, crect, lx, ly, trial_shift, next_base)
                        break
                    if placed:
                        break
                if placed:
                    break
            if placed is None:
                return None, g
            cx, py, pieces, ppad, crect, lx, ly, outer_shift, base_m1 = placed
            if ly is None:
                lx, ly = cx, py + half_c
            poly_pads.append(ppad)
            if crect is not None:
                placed_conts.append(crect)
            for piece in pieces:
                placed_gate_m1.append((g, piece))
            placements.append((g, cx, py, ppad, lx, ly))
        return (base_m1 + placed_gate_m1, placements), None

    result, failed_gate = place_gates(tracks, driven_pad_y, extended=bool(strip_m1), input_pad_y=input_pad_y)
    if result is None and driven and not strip_m1:
        attempts = []
        if need and need[-1] in driven:
            top_g = need[-1]
            track_h = max(mw, cont)
            if (low_pad_y >= tracks[top_g][0]
                    and low_pad_y + track_h + R["m1_space_nm"] <= gate_pad_y
                    and pad_y0(low_pad_y) + pad_h + R["poly_to_activ_nm"] <= p_y0):
                low_tracks = dict(tracks)
                top_band = tracks[top_g]
                for net, band in tracks.items():
                    if band == top_band:
                        low_tracks[net] = (low_pad_y, low_pad_y + track_h)
                attempts.append((low_tracks, low_pad_y))
        attempts.append((tracks, gate_pad_y))
        for track_map, dpy in attempts:
            result, failed_gate = place_gates(track_map, dpy, extended=True)
            if result is not None:
                break
    if result is None:
        if failed_gate is None:
            raise PlaceError("shared channel track violates Metal1 spacing")
        if failed_gate in driven:
            raise PlaceError(f"no Metal1-clean riser from the track of internal net {failed_gate} up to its gate pad "
                             "(neighbouring stubs/tracks in the way)")
        raise PlaceError(f"no Metal1-clean spot for the gate contact of {failed_gate} on a grid point (neighbouring stubs/tracks in the way)")
    m1, placements = result
    for _, rect in m1:
        S.box("metal1", *rect)
    for g, cx, py, ppad, lx, ly in placements:
        S.box("gatpoly", *ppad)
        S.box("cont", cx - half_c, py, cx + half_c, py + cont)
        S.labels.append(("metal1_label", lx, ly, g))

    # Rails and output/rail labels.
    S.box("metal1", 0, -rail // 2, W, rail // 2)
    S.box("metal1", 0, H - rail // 2, W, H + rail // 2)
    # Tap Metal1: one patch per tap, covering its contacts and merged with its
    # rail, so a band pushed off the rail centre is still tied to the rail.
    for net, cy0, cy1 in taps:
        ry0, ry1 = (-rail // 2, rail // 2) if net == vss else (H - rail // 2, H + rail // 2)
        hang = max(landing_w // 2, half_c)  # cover the contacts even if M1 is narrower
        patch = (node_xs[0] - hang, min(cy0, ry0), node_xs[-1] + hang, max(cy1, ry1))
        for n2, r in m1:
            if n2 != net and _overlap_or_close(patch, r, R["m1_space_nm"]):
                raise PlaceError(f"{net} tap Metal1 is not {R['m1_space_nm']} nm clear of {n2}")
        S.box("metal1", *patch)
        m1.append((net, patch))
    for net, strap in column_m1:
        for n2, r in m1:
            if n2 != net and _overlap_or_close(strap, r, R["m1_space_nm"]):
                raise PlaceError(f"{net} tie Metal1 is not {R['m1_space_nm']} nm clear of {n2}")
        S.box("metal1", *strap)
        m1.append((net, strap))
    # The rail labels sit on the first routing-grid column: on a grid equal to
    # the pitch, the first node column.
    rail_x = -(-bx[0] // G) * G
    for net, rect in rails:
        y = 0 if net == vss else H
        if declared_grid and y % G:
            # The rail centre is off the grid: the nearest grid row still on
            # the rail's own Metal1, or no cell.
            rows = sorted({py for _, py in _grid_points(rect, G)}, key=lambda py: (abs(py - y), py))
            if not rows:
                raise PlaceError(f"rail {net} has no grid point on its Metal1")
            y = rows[0]
        S.labels.append(("metal1_label", rail_x, y, net))
    for pin in sorted(cell["outputs"]):
        if pin not in net_m1:
            raise PlaceError(f"output {pin} has no diffusion node")
        # A grid point of the output's final Metal1 (stubs grown to the track
        # included): its node column is on the grid in x, so only y needs one.
        pts = [(x, y, min(x - r[0], r[2] - x, y - r[1], r[3] - y))
               for n2, r in m1 if n2 == pin
               for x, y in _grid_points(r, G)]
        if not pts:
            raise PlaceError(f"output {pin} has no grid point on its Metal1")
        x, y, _ = max(pts, key=lambda t: (t[2], -t[1], -t[0]))
        S.labels.append(("metal1_label", x, y, pin))
    for net_a, ra in m1:
        for net_b, rb in m1:
            if net_a != net_b and (ra[0] < rb[2] and rb[0] < ra[2] and ra[1] < rb[3] and rb[1] < ra[3]):
                raise PlaceError(f"Metal1 of {net_a} overlaps {net_b} (routing model cannot separate them)")
    # Each step above checks what it draws against the shapes it knows of. This
    # measures what they merge into, whichever path drew them (issue #483).
    broken = _drawn_rule_violation(S.boxes, R)
    if broken:
        raise _DrawnRuleError(broken)
    # The maximal SG13G2 deck's Metal1 endcap and area rules, where configured.
    for key, measure in (("m1_enc_cont_nm", _m1_enclosure_violation), ("m1_min_area_nm2", _m1_area_violation)):
        if key in R:
            broken = measure(S.boxes, R[key])
            if broken:
                raise _DrawnRuleError(broken)
    # With the ties off the rails the cell claims to abut: measure that too.
    if tap_col:
        rail_m1 = [(vss, (0, -rail // 2, W, rail // 2)), (vdd, (0, H - rail // 2, W, H + rail // 2))]
        broken = _abutment_violation(S.boxes, m1 + rail_m1, W, H, R, (vdd, vss))
        if broken:
            raise _DrawnRuleError(f"beside a copy of itself {broken}")
    return S, W, H


def _layout_routed(cell, proc, lay, devices):
    """The maze-routed plan of maze.py (issue #496): one chain per stage in the
    order `stage_order` names, one gate column per finger at the finger's own
    width, then all signal Metal1 routed at once. The rows,
    taps, implants and rails are the pattern plans' own settings -- the body
    ties on the rails, or in a column at the left edge with `tap_column_nm`
    (issue #529), where the straps to the rails are obstacles of the routing
    like the rails themselves -- and the finished drawing is measured by the
    same checks."""
    R, P, H = lay["rules"], lay["gate_pitch_nm"], lay["row_height_nm"]
    G, grid = routing_grid_nm(lay), gn.grid_nm(proc)
    vss, vdd = proc["vss_net"], proc["vdd_net"]
    tap_col = lay.get("tap_column_nm", 0)
    found = maze.stages(devices, (vss, vdd))
    # "OUT", "OUT!" (mirrored), or either with its gate order: "OUT:g1,g2,...".
    order = []
    entries = cell["stage_order"]
    if not isinstance(entries, list) or not all(isinstance(e, str) for e in entries):
        raise PlaceError("stage_order must be a list of strings")
    for entry in entries:
        name, _, listed = entry.partition(":")
        order.append((name.rstrip("!"), name.endswith("!"), listed.split(",") if listed else None))
    if sorted(n for n, _, _ in order) != sorted(found):
        raise PlaceError(f"stage_order must name each stage once: {sorted(found)}")
    # The channel lies between the tallest finger of each strip.
    hn, hp = (max(d[4] // d[5] for d in devices if d[0] == kind) for kind in "np")

    half_c, cont = R["cont_nm"] // 2, R["cont_nm"]
    act_hang = half_c + R["activ_enc_cont_nm"]
    sd, pw, ext = R["sd_enc_activ_nm"], R["poly_width_nm"], R["poly_endcap_nm"]
    mw, ms, me = R["m1_width_nm"], R["m1_space_nm"], R.get("m1_enc_cont_nm", 0)
    landing = max(mw, cont + 2 * me)
    # A routed contact's Metal1: square, or with `endcap_landing` only as tall as
    # a wire, enclosing the contact on the two sides the endcap rule asks for.
    short = cell.get("endcap_landing", False)
    if not isinstance(short, bool):
        raise PlaceError("endcap_landing must be true or false")
    land_h = max(mw, cont) if short else landing
    rail = R["rail_width_nm"]
    n_y0 = lay["n_diff_y0_nm"]
    p_y1 = H - lay["p_diff_top_margin_nm"]
    n_y1, p_y0 = n_y0 + hn, p_y1 - hp
    if p_y0 <= n_y1:
        raise PlaceError(f"row height {H} nm leaves no channel between the NMOS and PMOS strips")
    cont_to_poly = P // 2 - pw // 2 - half_c
    if cont_to_poly < R.get("cont_to_poly_nm", 0):
        raise PlaceError(f"gate pitch {P} nm leaves {cont_to_poly} nm between a diffusion contact and the gate "
                         f"beside it, under cont_to_poly_nm={R['cont_to_poly_nm']} nm")

    # Columns: node columns a pitch apart, gates midway; two stages' end nodes
    # are a pitch apart too, with no gate between them. The first stands a
    # pitch in from the left edge, and a tie column's width further with
    # `tap_column_nm`, which shifts every device column right.
    x = P + tap_col
    blocks, gates = [], []
    for name, mirrored, listed in order:
        cols, nnets, pnets, nw, pw_ = maze.stage_columns(*found[name], (vss, vdd), listed)
        if mirrored:
            cols, nnets, pnets, nw, pw_ = cols[::-1], nnets[::-1], pnets[::-1], nw[::-1], pw_[::-1]
        xs = [x + k * P for k in range(len(nnets))]
        blocks.append((xs, nnets, pnets, nw, pw_))
        gates += [(xs[k] + P // 2, g, nw[k] is not None, pw_[k] is not None) for k, g in enumerate(cols)]
        x = xs[-1] + P
    step = lay.get("cell_width_step_nm", 1)
    W = -(-x // step) * step
    node_xs = [x for block in blocks for x in block[0]]
    ax0, ax1 = node_xs[0] - act_hang, node_xs[-1] + act_hang
    # A PMOS strip deeper than `nwell_edge_strip_nm` (issue #550): its n-well
    # stands back from the right edge by half a well space, on a wider cell if
    # need be.
    deep = bool(tap_col) and hp > R.get("nwell_edge_strip_nm", H)
    if deep:
        W = -(-max(W, ax1 + R["nwell_enc_pactiv_nm"] + -(-R["nwell_space_nm"] // 2)) // step) * step

    S = Shapes()
    profiles = []  # per block, per strip: the diffusion height under each column
    for xs, nnets, pnets, nw, pw_ in blocks:
        heights_of = []
        for nets, widths, edge, up in ((nnets, nw, n_y0, 1), (pnets, pw_, p_y1, -1)):
            tall = list(widths)
            for k in range(len(tall)):
                # A column that does not gate this strip bridges its two sides
                # at the lower of the fingers next to it.
                if tall[k] is None and nets[k] is not None and nets[k + 1] is not None:
                    tall[k] = min(next(w for w in widths[k::-1] if w), next(w for w in widths[k:] if w))
            a = 0
            for h, run in itertools.groupby(tall):
                b = a + len(list(run))
                if h:
                    y0, y1 = sorted((edge, edge + up * h))
                    S.box("activ", xs[a] - act_hang, y0, xs[b] + act_hang, y1)
                a = b
            heights_of.append(tall)
        profiles.append(heights_of)
    S.box("nsd", ax0 - sd, n_y0 - sd, ax1 + sd, n_y1 + sd)
    # The top of the n-well, and of the PMOS implant that runs to the cell edges.
    setback = R.get("row_edge_setback_nm", 0)
    well_top = H - setback
    imp_top = p_y1 + sd if setback else max(p_y1 + sd, H)
    if setback and well_top - p_y1 < max(R["nwell_enc_pactiv_nm"], R["nwell_enc_nactiv_nm"]):
        raise PlaceError(f"row_edge_setback_nm={setback} nm leaves the n-well {well_top - p_y1} nm over the PMOS "
                         "strip, under its enclosure (nwell_enc_pactiv_nm, nwell_enc_nactiv_nm)")
    # The line down to which the n-well and PMOS implant run to the cell edges,
    # when the PMOS strip is deeper than `nwell_edge_strip_nm`.
    edge_y0 = p_y1 - R["nwell_edge_strip_nm"] if deep else None
    if edge_y0 is not None:
        # Above the line as without it; under it, only the strip's own
        # enclosure, short of both side edges.
        S.box("psd", ax0 - sd, edge_y0 - sd, max(ax1 + sd, W), imp_top)
        S.box("psd", ax0 - sd, p_y0 - sd, ax1 + sd, p_y1)
    elif tap_col:
        # To the top and right cell edges, where the mirrored or next cell's
        # implant merges with it, and past them where its enclosure of the
        # PMOS strip needs more.
        S.box("psd", ax0 - sd, p_y0 - sd, max(ax1 + sd, W), imp_top)
    else:
        S.box("psd", ax0 - sd, p_y0 - sd, ax1 + sd, p_y1 + sd)
    for gx, _, on_n, on_p in gates:
        # A column that gates one strip stops short of the other's diffusion.
        S.box("gatpoly", gx - pw // 2, n_y0 - ext if on_n else n_y1 + R["poly_to_activ_nm"],
              gx + pw // 2, p_y1 + ext if on_p else p_y0 - R["poly_to_activ_nm"])

    rails = [(vss, (0, -rail // 2, W, rail // 2)), (vdd, (0, H - rail // 2, W, H + rail // 2))]
    m1 = list(rails)
    nwe = R["nwell_enc_pactiv_nm"]
    if tap_col:
        # The tie column of the pattern plans (issue #529; `_tie_column`):
        # each tie beside its own strip, its implant to the left edge, a
        # Metal1 strap up from the VSS rail or down from the VDD rail. The
        # n-well encloses the well tie and ends on the top and both side edges.
        wt_y0 = min(p_y0, p_y1 - R.get("well_tie_min_height_nm", 0))  # the well tie's bottom
        if edge_y0 is not None:
            wt_y0 = edge_y0
        tap_x0, cut_x0, tap_x1, tap_imp_x1 = _tie_column(lay, R, grid, H, n_y0, n_y1, wt_y0, p_y1, ax0)
        enc_imp = R["tap_implant_enc_nm"]
        left, right = min(min(ax0 - nwe, 0), tap_x0 - R["nwell_enc_nactiv_nm"]), max(ax1 + nwe, W)
        # As under a PMOS strip that reaches down to the well tie's bottom.
        bottom = min(wt_y0 - nwe, wt_y0 - R["nwell_enc_nactiv_nm"])
        S.box("nwell", left, bottom, right, well_top)
        if edge_y0 is not None:
            # The deeper well: the strip's own enclosure, clear of the next
            # cell's substrate tie (NW.f) and of a like well beside it (NW.b).
            x0, x1 = ax0 - nwe, ax1 + nwe
            if x0 < nwe or W - x1 + tap_x0 < R["nwell_enc_nactiv_nm"] or x0 + W - x1 < R["nwell_space_nm"]:
                raise PlaceError(f"the n-well under nwell_edge_strip_nm cannot stand back from the cell edges: "
                                 f"{x0} nm on the left and {W - x1} nm on the right")
            S.box("nwell", x0, p_y0 - nwe, x1, p_y1)
        strap_x0 = cut_x0 - (landing - cont) // 2
        for ty0, ty1, implant, net in ((n_y0, n_y1, "psd", vss), (wt_y0, p_y1, "nsd", vdd)):
            S.box("activ", tap_x0, ty0, tap_x1, ty1)
            S.box(implant, 0, ty0 - enc_imp, tap_imp_x1, ty1 + enc_imp)
            ys = _contact_rows(ty0, ty1, f"the {net} tie", R, grid)
            for cy in ys:
                S.box("cont", cut_x0, cy, cut_x0 + cont, cy + cont)
            y0, y1 = (-rail // 2, ys[-1] + cont) if net == vss else (ys[0], H + rail // 2)
            m1.append((net, (strap_x0, y0, strap_x0 + landing, y1)))
    else:
        # Taps on the rails, placed as in the pattern plans (see `_layout_pairing`).
        tap_h = cont + 2 * R["activ_enc_cont_nm"]
        sub_y1 = min(n_y0 - R["activ_space_nm"], n_y0 - ext - R["poly_to_activ_nm"])
        well_y0 = max(p_y1 + R["activ_space_nm"], p_y1 + ext + R["poly_to_activ_nm"])
        if n_y0 - sd <= sub_y1:
            sub_y1 = n_y0 - sd - R["activ_enc_cont_nm"]
        if p_y1 + sd >= well_y0:
            well_y0 = p_y1 + sd + R["activ_enc_cont_nm"]
        sub_y0, well_y1 = sub_y1 - tap_h, well_y0 + tap_h
        left, right = ax0 - nwe, ax1 + nwe
        if lay.get("nwell_to_edges"):
            left, right = min(left, 0), max(right, W)
        S.box("nwell", left, p_y0 - nwe, right, well_y1 + R["nwell_enc_nactiv_nm"])
        for ty0, ty1, implant, imp_y0, imp_y1, (net, rrect) in (
                (sub_y0, sub_y1, "psd", sub_y0 - sd, n_y0 - sd, rails[0]),
                (well_y0, well_y1, "nsd", p_y1 + sd, well_y1 + sd, rails[1])):
            S.box("activ", ax0, ty0, ax1, ty1)
            S.box(implant, ax0 - sd, imp_y0, ax1 + sd, imp_y1)
            cy = (ty0 + ty1) // 2 - half_c
            for x in node_xs:
                S.box("cont", x - half_c, cy, x + half_c, cy + cont)
            hang = max(landing // 2, half_c)
            m1.append((net, (node_xs[0] - hang, min(cy, rrect[1]), node_xs[-1] + hang, max(cy + cont, rrect[3]))))

    # Routing lines through every node column, gate column and pin grid point,
    # no further apart than half a wire.
    if (landing // 2) % grid or (mw // 2) % grid or P // 2 % grid or G % grid:
        raise PlaceError(f"the routing lines and Metal1 half widths must be on the {grid} nm grid")
    pad_half = half_c + R["poly_enc_cont_nm"]
    if P - 2 * act_hang < R["activ_space_nm"]:
        raise PlaceError("gate pitch too small to part two stages' diffusion")
    route_x = maze.lines([*node_xs, *(gx for gx, *_ in gates), *range(0, W + 1, G), W], mw // 2, grid)
    y_lo, y_hi = rail // 2 + ms + mw // 2, H - rail // 2 - ms - mw // 2
    route_y = [y for y in maze.lines([*range(0, H + 1, G), H], mw // 2, grid) if y_lo <= y <= y_hi]
    rg = maze.Grid(route_x, route_y, mw, ms, (landing, land_h))
    column = {x: i for i, x in enumerate(route_x)}

    def rows(lo, hi):
        return range(bisect.bisect_left(route_y, lo), bisect.bisect_right(route_y, hi))

    inset = R["activ_enc_cont_nm"] + half_c
    # A rail node: one contact at the rail-side end, on a straight stub.
    n_first, p_last = rows(n_y0 + inset, H)[0], rows(0, p_y1 - inset)[-1]
    diffusion = {}  # net -> terminal point lists of its diffusion nodes
    for (xs, nnets, pnets, nw, pw_), tall in zip(blocks, profiles):
        for nets, widths, heights_of, own, up in ((nnets, nw, tall[0], vss, True), (pnets, pw_, tall[1], vdd, False)):
            # One node: the positions a diffusion runs unbroken between gates.
            nodes, k = [], 0
            while k < len(nets):
                if nets[k] is not None:
                    node = [k]
                    while k < len(widths) and widths[k] is None and nets[k + 1] is not None:
                        k += 1
                        node.append(k)
                    nodes.append(node)
                k += 1
            for node in nodes:
                net, points = nets[node[0]], []
                for k in node:
                    # The taller neighbour reaches over the node.
                    h = max(h for h in heights_of[max(k - 1, 0):k + 1] if h)
                    ys = rows(n_y0 + inset, n_y0 + h - inset) if up else rows(p_y1 - h + inset, p_y1 - inset)
                    if not ys:
                        raise PlaceError("diffusion too short for a contact on the routing step")
                    points += [(column[xs[k]], j) for j in ys]
                if net == own:
                    x, cy = xs[node[0]], route_y[n_first if up else p_last]
                    S.box("cont", x - half_c, cy - half_c, x + half_c, cy + half_c)
                    y0, y1 = (rail // 2, cy + landing // 2) if up else (cy - landing // 2, H - rail // 2)
                    m1.append((net, (x - landing // 2, y0, x + landing // 2, y1)))
                elif net in (vss, vdd):
                    raise PlaceError(f"a diffusion node on rail {net} of the wrong polarity")
                else:
                    diffusion.setdefault(net, []).append(points)
    # A gate column: a poly pad and contact anywhere in the channel.
    gate_rows = rows(n_y1 + R["poly_to_activ_nm"] + pad_half, p_y0 - R["poly_to_activ_nm"] - pad_half)
    if not gate_rows:
        raise PlaceError("channel too short for a gate contact pad")
    gate_terms = {}
    for gx, g, _, _ in gates:
        gate_terms.setdefault(g, []).append([(column[gx], j) for j in gate_rows])
    pins = set(cell["inputs"]) | set(cell["outputs"])
    pin_points = [(column[px], rows(py, py)[0])
                  for px in range(G, W - landing // 2 + 1, G) if px >= landing // 2
                  for py in range(G, H, G) if y_lo <= py <= y_hi]
    nets = {}
    for net in sorted(set(diffusion) | set(gate_terms)):
        terms = diffusion.get(net, []) + gate_terms.get(net, []) + ([pin_points] if net in pins else [])
        if len(terms) > 1:  # a series node on its own takes no contact
            nets[net] = terms
    for net in sorted(pins - set(nets)):
        raise PlaceError(f"pin {net} has no terminal")

    # A pin's grid point is a point of its wire, not a landing.
    bare = {(net, len(nets[net]) - 1) for net in nets if net in pins}
    routed = maze.route(rg, nets, m1, bare)
    for net, (wires, chosen) in sorted(routed.items()):
        m1.extend((net, r) for r in wires)
        ndiff, ngate = len(diffusion.get(net, ())), len(gate_terms.get(net, ()))
        for k, point in enumerate(chosen):
            px, py = route_x[point[0]], route_y[point[1]]
            if k < ndiff + ngate:
                m1.append((net, rg.shape(point, rg.halves[1])))
                S.box("cont", px - half_c, py - half_c, px + half_c, py + half_c)
            if k >= ndiff and k < ndiff + ngate:
                S.box("gatpoly", px - pad_half, py - pad_half, px + pad_half, py + pad_half)
            if k == ndiff + ngate:
                S.labels.append(("metal1_label", px, py, net))
    if "m1_min_area_nm2" in R:
        m1 += _grow_small(m1, ms, R["m1_min_area_nm2"], grid)
    m1 += _fill_notches(m1, ms)

    # The rail labels sit on the first routing-grid column past the devices.
    rail_x = -(-(P + tap_col) // G) * G
    for net, rrect in rails:
        y = 0 if net == vss else H
        if y % G:
            rail_rows = sorted({py for _, py in _grid_points(rrect, G)}, key=lambda py: (abs(py - y), py))
            if not rail_rows:
                raise PlaceError(f"rail {net} has no grid point on its Metal1")
            y = rail_rows[0]
        S.labels.append(("metal1_label", rail_x, y, net))
    for _, r in m1:
        S.box("metal1", *r)
    for i, (na, ra) in enumerate(m1):
        for nb, rb in m1[i + 1:]:
            if na != nb and _closer(ra, rb, ms):
                raise PlaceError(f"Metal1 of {na} at {ra} is within {ms} nm of {nb} at {rb}")
    broken = _drawn_rule_violation(S.boxes, R)
    if broken:
        raise _DrawnRuleError(broken)
    for key, measure in (("m1_enc_cont_nm", _m1_enclosure_violation), ("m1_min_area_nm2", _m1_area_violation)):
        if key in R:
            broken = measure(S.boxes, R[key])
            if broken:
                raise _DrawnRuleError(broken)
    # With the ties off the rails the cell claims to abut: measure that too.
    if tap_col:
        broken = _abutment_violation(S.boxes, m1, W, H, R, (vdd, vss))
        if broken:
            raise _DrawnRuleError(f"beside a copy of itself {broken}")
    return S, W, H


def _closer(a, b, gap):
    """Whether rectangles `a` and `b` are under `gap` apart: corner to corner
    the deck measures the straight distance."""
    dx = max(a[0] - b[2], b[0] - a[2], 0)
    dy = max(a[1] - b[3], b[1] - a[3], 0)
    return dx * dx + dy * dy < gap * gap


def _grow_small(m1, ms, minimum, grid):
    """Extensions that bring each net's undersized Metal1 pieces up to
    `minimum` area (M1.d): a piece of one net is the rectangles that touch one
    another, and a short one grows from its largest rectangle, out of one side,
    where no other net is within `ms`."""
    added = []
    for net in sorted({n for n, _ in m1}):
        left = [r for n, r in m1 if n == net]
        while left:
            piece = [left.pop(0)]
            for r in piece:  # grows while it is walked
                joined = [s for s in left if r[0] <= s[2] and s[0] <= r[2] and r[1] <= s[3] and s[1] <= r[3]]
                piece += joined
                left = [s for s in left if s not in joined]
            boxes = [("metal1", *r) for r in piece]
            if not _m1_area_violation(boxes, minimum):
                continue
            x0, y0, x1, y1 = max(piece, key=lambda r: (_rect_area(r), r))
            for length in range(grid, 10 * ms, grid):
                grown = next((r for r in ((x0, y0, x1 + length, y1), (x0 - length, y0, x1, y1),
                                          (x0, y0, x1, y1 + length), (x0, y0 - length, x1, y1))
                              if not _m1_area_violation(boxes + [("metal1", *r)], minimum)
                              and not any(n != net and _closer(r, o, ms) for n, o in m1 + added)), None)
                if grown:
                    added.append((net, grown))
                    break
    return added


def _fill_notches(m1, ms):
    """Metal1 that closes the sub-space slots between two pieces of one net
    (a space rule counts a polygon's own notches): the strip between two
    rectangles of a net that face each other across less than `ms`, and the
    square between two corners that close. A fill that would come within `ms`
    of another net is left out, for the finished-drawing check to refuse."""
    added, seen = [], {r for _, r in m1}
    work = list(m1)
    for _ in range(3):
        new = []
        for i, (na, a) in enumerate(work):
            for nb, b in work[i + 1:]:
                if na != nb:
                    continue
                x0, x1 = max(a[0], b[0]), min(a[2], b[2])
                y0, y1 = max(a[1], b[1]), min(a[3], b[3])
                dx, dy = x0 - x1, y0 - y1  # positive: a gap on that axis
                if not (0 < dx < ms or 0 < dy < ms) or max(dx, 0) ** 2 + max(dy, 0) ** 2 >= ms * ms:
                    continue
                r = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
                if r[0] == r[2] or r[1] == r[3] or r in seen or _covered([w for _, w in work], r):
                    continue
                if any(n != na and _overlap_or_close(r, o, ms) for n, o in work):
                    continue
                seen.add(r)
                new.append((na, r))
        if not new:
            break
        added += new
        work += new
    return added


# ---------------------------------------------------------------- GDSII
def _rec(rtype, dtype, payload=b""):
    return struct.pack(">HBB", len(payload) + 4, rtype, dtype) + payload


def _real8(x):
    if x == 0:
        return b"\0" * 8
    sign = 0x80 if x < 0 else 0
    x = abs(x)
    exp = 0
    while x >= 1:
        x /= 16
        exp += 1
    while x < 1 / 16:
        x *= 16
        exp -= 1
    mant = int(round(x * (1 << 56)))
    if mant >= 1 << 56:
        mant >>= 4
        exp += 1
    return bytes([sign | (exp + 64)]) + mant.to_bytes(7, "big")


def _str(s):
    b = s.encode("ascii")
    return b + b"\0" if len(b) % 2 else b


def gds_bytes(cell_name, shapes, layers):
    """Deterministic GDSII: 1 nm database unit, zero timestamps, sorted shapes."""
    zero = struct.pack(">12h", *([0] * 12))
    out = [
        _rec(0x00, 2, struct.pack(">h", 600)),
        _rec(0x01, 2, zero),
        _rec(0x02, 6, _str(cell_name + "_lib")),
        _rec(0x03, 5, _real8(1e-3) + _real8(1e-9)),
        _rec(0x05, 2, zero),
        _rec(0x06, 6, _str(cell_name)),
    ]
    for layer, x0, y0, x1, y1 in sorted(shapes.boxes, key=lambda b: (layers[b[0]], b[1:])):
        ln, dt = layers[layer]
        pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
        out += [_rec(0x08, 0), _rec(0x0D, 2, struct.pack(">h", ln)), _rec(0x0E, 2, struct.pack(">h", dt)),
                _rec(0x10, 3, b"".join(struct.pack(">ii", x, y) for x, y in pts)), _rec(0x11, 0)]
    for layer, x, y, text in sorted(shapes.labels, key=lambda t: (layers[t[0]], t[1:])):
        ln, dt = layers[layer]
        out += [_rec(0x0C, 0), _rec(0x0D, 2, struct.pack(">h", ln)), _rec(0x16, 2, struct.pack(">h", dt)),
                _rec(0x10, 3, struct.pack(">ii", x, y)), _rec(0x19, 6, _str(text)), _rec(0x11, 0)]
    out += [_rec(0x07, 0), _rec(0x04, 0)]
    return b"".join(out)


# ---------------------------------------------------------------- driver
def generate(config):
    """Return {filename: bytes}. Raises ValueError (bad config) or PlaceError."""
    validate(config)
    proc, lay = config["process"], config["layout"]
    layers = {k: tuple(v) for k, v in lay["layers"].items()}
    files = {}
    for cell in config["cells"]:
        try:
            shapes, _, _ = layout_cell(cell, proc, lay, gn.output_stage_units(config, cell))
        except (PlaceError, ValueError) as e:
            raise PlaceError(f"cell {cell['name']!r}: {e}")
        files[f"{cell['name']}.gds"] = gds_bytes(cell["name"], shapes, layers)
    return files


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--config", required=True, help="cell/process/layout config JSON (see layout/README.md)")
    ap.add_argument("--out", help="GDS directory (default: <config dir>/gds)")
    ap.add_argument("--check", action="store_true", help="fail if committed GDS differ from regenerated ones")
    a = ap.parse_args(argv)
    cfg_path = pathlib.Path(a.config)
    try:
        files = generate(json.loads(cfg_path.read_text()))
    except (ValueError, OSError) as e:
        print(f"gen_layouts: invalid config {cfg_path}: {e}", file=sys.stderr)
        return 2
    except PlaceError as e:
        print(f"gen_layouts: cannot place: {e}", file=sys.stderr)
        return 3
    outdir = pathlib.Path(a.out) if a.out else cfg_path.resolve().parent / "gds"
    return gn.sync_outputs(
        files, outdir, "*.gds", check=a.check, tool="gen_layouts", script="layout/gen_layouts.py",
        plural="GDS", out_of_date="GDS file(s)",
    )


if __name__ == "__main__":
    sys.exit(main())
