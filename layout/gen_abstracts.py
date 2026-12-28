#!/usr/bin/env python3
"""LEF abstracts and Liberty cell areas from the generated layouts (config + GDS -> views).

Usage: gen_abstracts.py --config CONFIG.json [--gds DIR] [--out DIR] [--lib LIBERTY] [--check]

Default mode writes `<library>.lef` under --out (default: `views/`) and applies
one placement `area` per configured cell to the Liberty view --lib (default:
the TT view under `views/`). `--check` regenerates in memory and exits 1 when
the LEF is missing or stale or when the Liberty lacks the derived areas,
without touching any file. Exit 2 means the config, a GDS stream or the
Liberty view is invalid; exit 3 means a cell cannot be abstracted (the reason
is named, and nothing is written).

The LEF carries one SITE (the gate pitch by the row height, both from the
config) and one MACRO per configured cell. Everything in a MACRO is read from
the cell's committed production GDS: the placement outline is the supply
rails' span (the rails run the full cell width and are centred on the row
edges), each PIN port is the drawn Metal1 of the net the GDS labels with that
pin's name, and the OBS is the Metal1 of every other labelled net. Net
attribution follows connectivity through the conductor stack Metal1 / Cont /
GatPoly (the layer numbers come from the config's `layout.layers`), so a gate
net's pads are one net although only one pad carries the label. Pin names,
directions and uses come from the config; a cell needs no code change here as
long as its GDS and Liberty entry exist. A config or a stream naming a layer
outside the one-metal stack (a second routing layer) is refused by name: such
a cell needs its obstruction published before it is abstracted (spec 0004,
requirement 6).

Before anything is written or compared, the abstract is checked against the
stream it was built from (`check_geometry`): every port rectangle must be
covered by its own net's Metal1, every obstruction must lie on drawn Metal1
and stay clear of every port, and together they must account for all of the
cell's Metal1. The same function is what the tests attack with shifted ports.

Liberty: `klt characterize` writes the view without an `area`; this script
inserts `area : <width x height>;` in um^2 as the first attribute of each
configured cell present in the view, replacing the `area` that cell already
carried, and leaves every other byte alone (cells the config does not name
keep their own `area`).

Stdlib only: no klt, KLayout, OpenROAD or PDK (see .github/workflows/ci.yml).
"""
import argparse
import json
import pathlib
import re
import struct
import sys
from decimal import Decimal

# LEF names the config does not carry: the routing layer of GDS 8/0 in
# sg13g2_tech.lef, and the placement site the flow request names.
METAL1_LEF = "Metal1"
SITE_NAME = "CoreSite"
# The config's layer keys a one-metal abstract accounts for: the conductor
# stack the net attribution reads, and the non-conducting layers such a cell
# draws. A config naming any other layer describes a cell that draws a second
# routing layer, whose obstruction this abstract would not publish; that is
# refused rather than published incomplete (spec 0004, requirement 6).
MODELLED_LAYERS = frozenset(("nwell", "activ", "gatpoly", "psd", "nsd", "cont", "metal1", "metal1_label"))
DEFAULT_LIB = "views/sg13g2_stdcells_tt_1p20v_25c.lib"

# GDSII record types used by gen_layouts.gds_bytes.
_UNITS, _STRNAME = 0x03, 0x06
_BOUNDARY, _PATH, _SREF, _AREF, _TEXT = 0x08, 0x09, 0x0A, 0x0B, 0x0C
_LAYER, _DATATYPE, _XY, _ENDEL, _TEXTTYPE, _STRING = 0x0D, 0x0E, 0x10, 0x11, 0x16, 0x19


class AbstractError(Exception):
    """A cell cannot be abstracted from its stream; the message names why."""


# ---------------------------------------------------------------- GDSII
def _records(data: bytes):
    i = 0
    while i < len(data):
        if i + 4 > len(data):
            raise ValueError("truncated GDSII record header")
        length, rtype, _dtype = struct.unpack_from(">HBB", data, i)
        if length < 4 or i + length > len(data):
            raise ValueError("malformed GDSII record length")
        yield rtype, data[i + 4:i + length]
        i += length


def _gds_real8(b: bytes) -> float:
    sign = -1.0 if b[0] & 0x80 else 1.0
    return sign * (int.from_bytes(b[1:8], "big") / float(1 << 56)) * 16.0 ** ((b[0] & 0x7F) - 64)


class Stream:
    """One flat GDSII structure: `boxes` as (layer, datatype, x0, y0, x1, y1) and
    `texts` as (layer, datatype, x, y, text), coordinates in integer nm."""

    def __init__(self, boxes, texts, name):
        self.boxes, self.texts, self.name = boxes, texts, name


def read_stream(path: pathlib.Path) -> Stream:
    data = path.read_bytes()
    scale = None
    boxes, texts, names = [], [], []
    cur = {}
    for rtype, body in _records(data):
        if rtype == _UNITS:
            scale = _gds_real8(body[8:16]) * 1e9      # nm per database unit
        elif rtype == _STRNAME:
            names.append(body.rstrip(b"\0").decode("ascii"))
        elif rtype in (_BOUNDARY, _TEXT):
            cur = {"kind": rtype}
        elif rtype in (_PATH, _SREF, _AREF):
            raise ValueError(f"{path.name}: record type 0x{rtype:02X} is not produced by gen_layouts.py")
        elif rtype == _LAYER:
            cur["layer"] = struct.unpack(">h", body)[0]
        elif rtype in (_DATATYPE, _TEXTTYPE):
            cur["dt"] = struct.unpack(">h", body)[0]
        elif rtype == _XY:
            v = struct.unpack(f">{len(body) // 4}i", body)
            cur["xy"] = v[0::2], v[1::2]
        elif rtype == _STRING:
            cur["text"] = body.rstrip(b"\0").decode("ascii")
        elif rtype == _ENDEL:
            if cur.get("kind") not in (_BOUNDARY, _TEXT) or "xy" not in cur or "layer" not in cur:
                raise ValueError(f"{path.name}: element without layer or geometry")
            if scale is None:
                raise ValueError(f"{path.name}: no UNITS record before the first element")

            def nm(v, scale=scale):
                f = v * scale
                n = round(f)
                if abs(f - n) > 1e-6:
                    raise ValueError(f"{path.name}: coordinate {v} is not a whole nanometre")
                return n

            xs = [nm(v) for v in cur["xy"][0]]
            ys = [nm(v) for v in cur["xy"][1]]
            if cur["kind"] == _BOUNDARY:
                if len(xs) < 4 or len(xs) != len(ys):
                    raise ValueError(f"{path.name}: boundary with {len(xs)} points")
                boxes.append((cur["layer"], cur["dt"], min(xs), min(ys), max(xs), max(ys)))
            else:
                if len(xs) != 1:
                    raise ValueError(f"{path.name}: text with {len(xs)} points")
                texts.append((cur["layer"], cur["dt"], xs[0], ys[0], cur["text"]))
            cur = {}
    if scale is None or len(names) != 1:
        raise ValueError(f"{path.name}: holds {len(names)} structures, expected exactly one")
    return Stream(boxes, texts, names[0])


# ---------------------------------------------------------------- geometry
def _touching(a, b):
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def _overlapping(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _bands(rects):
    """Disjoint rectangles covering the union of `rects`: one per merged x-run per y-band."""
    ys = sorted({r[1] for r in rects} | {r[3] for r in rects})
    out = []
    for y0, y1 in zip(ys, ys[1:]):
        xs = sorted((r[0], r[2]) for r in rects if r[1] <= y0 and r[3] >= y1)
        start = end = None
        for a, b in xs:
            if end is not None and a <= end:
                end = max(end, b)
            else:
                if end is not None:
                    out.append([start, y0, end, y1])
                start, end = a, b
        if end is not None:
            out.append([start, y0, end, y1])
    return out


def _area(rects) -> int:
    """Area of the union of rectangles in nm^2."""
    return sum((r[2] - r[0]) * (r[3] - r[1]) for r in _bands(rects))


def _decompose(rects):
    """`_bands` with vertically adjacent runs of the same x-extent merged."""
    merged = []
    for r in _bands(rects):
        if merged and merged[-1][0] == r[0] and merged[-1][2] == r[2] and merged[-1][3] == r[1]:
            merged[-1][3] = r[3]
        else:
            merged.append(r)
    return [tuple(r) for r in merged]


def _covered(rect, rects) -> bool:
    """True when the union of `rects` covers `rect` exactly."""
    x0, y0, x1, y1 = rect
    inside = [(max(x0, r[0]), max(y0, r[1]), min(x1, r[2]), min(y1, r[3]))
              for r in rects if _overlapping(rect, r)]
    return _area(inside) == (x1 - x0) * (y1 - y0)


def _on(point, rect) -> bool:
    return rect[0] <= point[0] <= rect[2] and rect[1] <= point[1] <= rect[3]


def _nets(stream: Stream, layers: dict):
    """Attribute every Metal1 box of `stream` to the net its label names.

    Returns `(nets, metal1)`: `{net name: [rect, ...]}` and every Metal1 rect.
    Connectivity runs through the conductor stack: shapes of one layer that
    touch are one conductor, and a Cont joins the Metal1 and/or GatPoly it
    lands on, so a gate's pads are one net although only one pad carries the
    label. Metal1 crossing over GatPoly joins nothing (no contact), and
    diffusion is left out on purpose -- a diffusion strip runs through every
    node of its device, so as a conductor it would short them. Metal1 that
    no label touches is internal wiring (a series stack's node, a stage
    output) and is left out of `nets`, which is what the macro obstructs. A
    component carrying two different labels is a short and is an error.
    """
    m1, ct, po, lbl = (tuple(layers[k]) for k in ("metal1", "cont", "gatpoly", "metal1_label"))
    boxes = [b for b in stream.boxes if (b[0], b[1]) in (m1, ct, po)]
    rects = [b[2:] for b in boxes]

    def connected(i, j):
        a, b = boxes[i], boxes[j]
        if (a[0], a[1]) == (b[0], b[1]) or ct in ((a[0], a[1]), (b[0], b[1])):
            return _touching(rects[i], rects[j])
        return False      # Metal1 over GatPoly: a crossing, not a contact

    parent = list(range(len(rects)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(rects)):
        for j in range(i):
            if connected(i, j):
                parent[find(i)] = find(j)
    metal1 = [rects[i] for i, b in enumerate(boxes) if (b[0], b[1]) == m1]
    for t in stream.texts:
        if (t[0], t[1]) == lbl and not any(_on(t[2:4], r) for r in metal1):
            raise AbstractError(f"{stream.name}: label {t[4]!r} at ({t[2]}, {t[3]}) nm is not on Metal1")
    members = {}
    for i, b in enumerate(boxes):
        if (b[0], b[1]) == m1:
            members.setdefault(find(i), []).append(rects[i])
    nets = {}
    for group in members.values():
        labels = sorted({t[4] for t in stream.texts if (t[0], t[1]) == lbl and any(_on(t[2:4], r) for r in group)})
        if len(labels) > 1:
            r = group[0]
            raise AbstractError(
                f"{stream.name}: Metal1 at x {r[0]}..{r[2]}, y {r[1]}..{r[3]} nm carries the labels "
                + ", ".join(map(repr, labels)))
        if labels:
            nets[labels[0]] = group
    # Metal1 in no labelled component is internal wiring (a series stack's
    # node, a stage output): it is what the macro obstructs.
    return nets, metal1


def cell_outline(stream: Stream, nets: dict, row_height: int, pitch: int, vss: str, vdd: str):
    """The placement outline `(width, height)` in nm, or AbstractError.

    The width is the common span of the two supply rails, which must run from
    x = 0 and be centred on the row edges (VSS at 0, VDD at the row height);
    the height is the config's row height, which the rail centres must agree
    with. A width off the site grid does not fit the row.
    """
    rails = {}
    for net, edge in ((vss, 0), (vdd, row_height)):
        if net not in nets:
            raise AbstractError(f"{stream.name}: supply net {net} has no labelled Metal1")
        centred = [r for r in nets[net] if r[1] + r[3] == 2 * edge]
        if not centred:
            raise AbstractError(f"{stream.name}: net {net} has no rail centred on y = {edge} nm")
        rails[net] = max(centred, key=lambda r: r[2] - r[0])
    if len({(r[0], r[2]) for r in rails.values()}) != 1 or rails[vss][0] != 0:
        spans = ", ".join(f"{net} x {r[0]}..{r[2]} nm" for net, r in sorted(rails.items()))
        raise AbstractError(f"{stream.name}: supply rails disagree on the placement width ({spans})")
    width = rails[vss][2]
    if width % pitch:
        raise AbstractError(f"{stream.name}: width {width} nm is not a multiple of the {pitch} nm site")
    return width, row_height


def _expected_pins(config, cell) -> dict:
    proc = config["process"]
    pins = {pin: ("INPUT", "SIGNAL") for pin in cell["inputs"]}
    pins.update({pin: ("OUTPUT", "SIGNAL") for pin in cell["outputs"]})
    pins[proc["vdd_net"]], pins[proc["vss_net"]] = ("INOUT", "POWER"), ("INOUT", "GROUND")
    return pins


# ---------------------------------------------------------------- LEF
def _um(nm: int) -> str:
    return format(Decimal(nm).scaleb(-3).normalize(), "f")


def macro_text(name, cell, size, nets, metal1, config):
    """One MACRO: the pins' ports from `nets`, every other Metal1 rect as OBS."""
    width, height = size
    proc = config["process"]
    pins = _expected_pins(config, cell)
    supplies = (proc["vdd_net"], proc["vss_net"])
    full = all(any(r[0] == 0 and r[2] == width for r in nets[net]) for net in supplies)
    # X: both rails span the width and sit centred on the row edges, so the
    # flipped cell abuts the same rails. Y: both rails span the full width.
    sym_x = full and all(any(r[0] == 0 and r[2] == width and r[1] + r[3] == 2 * edge for r in nets[net])
                         for net, edge in zip(supplies, (height, 0)))
    sym_y = full
    out = [f"MACRO {name}", "  CLASS CORE ;", "  ORIGIN 0 0 ;", f"  FOREIGN {name} 0 0 ;",
           f"  SIZE {_um(width)} BY {_um(height)} ;",
           "  SYMMETRY " + " ".join(s for s, ok in (("X", sym_x), ("Y", sym_y)) if ok) + " ;",
           f"  SITE {SITE_NAME} ;"]
    ports = set()
    for pin in sorted(pins):
        if pin not in nets:
            raise AbstractError(f"{name}: pin {pin!r} has no labelled Metal1")
        direction, use = pins[pin]
        ports.update(nets[pin])
        out += [f"  PIN {pin}", f"    DIRECTION {direction} ;", f"    USE {use} ;"]
        if pin in supplies and sym_y:
            out.append("    SHAPE ABUTMENT ;")
        out += ["    PORT", f"      LAYER {METAL1_LEF} ;"]
        out += [f"        RECT {_um(r[0])} {_um(r[1])} {_um(r[2])} {_um(r[3])} ;" for r in _decompose(nets[pin])]
        out += ["    END", f"  END {pin}"]
    internal = [r for r in metal1 if r not in ports]
    if internal:
        out += ["  OBS", f"    LAYER {METAL1_LEF} ;"]
        out += [f"      RECT {_um(r[0])} {_um(r[1])} {_um(r[2])} {_um(r[3])} ;" for r in _decompose(internal)]
        out.append("  END")
    out += [f"END {name}", ""]
    return "\n".join(out)


def lef_text(config, streams: dict) -> str:
    """The LEF for every configured cell in `streams` ({cell name: Stream})."""
    lay = config["layout"]
    pitch, row_height = lay["gate_pitch_nm"], lay["row_height_nm"]
    layers = {k: tuple(v) for k, v in lay["layers"].items()}
    proc = config["process"]
    parts = ["# Generated by layout/gen_abstracts.py from the cell config and its gds/ streams; do not edit.",
             "VERSION 5.7 ;", 'BUSBITCHARS "[]" ;', 'DIVIDERCHAR "/" ;', "",
             f"SITE {SITE_NAME}", "  CLASS CORE ;", "  SYMMETRY Y ;",
             f"  SIZE {_um(pitch)} BY {_um(row_height)} ;", f"END {SITE_NAME}", ""]
    cells = {c["name"]: c for c in config["cells"]}
    unmodelled = sorted(set(layers) - MODELLED_LAYERS)
    if unmodelled:
        raise AbstractError(
            f"config layout.layers names {', '.join(unmodelled)}, which this abstract does not cover: a cell "
            f"drawing a second routing layer needs its obstruction published before it is abstracted "
            f"(spec 0004, requirement 6)")
    named = set(layers.values())
    for name, stream in streams.items():
        drawn = sorted(({b[:2] for b in stream.boxes} | {t[:2] for t in stream.texts}) - named)
        if drawn:
            raise AbstractError(f"{stream.name}: draws layer(s) {drawn} that layout.layers does not name")
        nets, metal1 = _nets(stream, layers)
        outline = cell_outline(stream, nets, row_height, pitch, proc["vss_net"], proc["vdd_net"])
        parts.append(macro_text(name, cells[name], outline, nets, metal1, config))
    return "\n".join(parts)


# ---------------------------------------------------------------- checking
_NUM = r"(-?\d+(?:\.\d+)?)"


def _to_nm(value: str) -> int:
    d = Decimal(value).scaleb(3)
    if d != d.to_integral_value():
        raise ValueError(f"LEF coordinate {value!r} um is finer than 1 nm")
    return int(d)


def parse_lef(text: str) -> dict:
    """Parse the subset of LEF this module writes: `{"site": ..., "macros": {name: {...}}}`."""
    lines = [ln.split("#", 1)[0].strip() for ln in text.splitlines()]
    site, macros = None, {}
    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("SITE "):
            site = {"name": ln.split()[1]}
            while not lines[i].startswith("END"):
                m = re.match(rf"SIZE\s+{_NUM}\s+BY\s+{_NUM}\s*;", lines[i])
                if m:
                    site["size"] = (_to_nm(m.group(1)), _to_nm(m.group(2)))
                i += 1
        elif ln.startswith("MACRO "):
            name = ln.split()[1]
            mac = macros[name] = {"pins": {}, "obs": [], "size": None, "site": None, "symmetry": [],
                                  "foreign": None, "class": None}
            pin, layer, in_port, in_obs = None, None, False, False
            while True:
                i += 1
                ln = lines[i]
                if ln == f"END {name}":
                    break
                if ln == "PORT":
                    in_port = True
                    continue
                if ln == "OBS":
                    in_obs = True
                    continue
                if ln == "END":
                    in_port = in_obs = False
                    if pin is not None and layer is None:
                        pin = None
                    continue
                if ln.startswith("END "):
                    pin, layer = None, None
                    continue
                if ln.startswith("PIN "):
                    pin = mac["pins"][ln.split()[1]] = {"direction": None, "use": None, "rects": []}
                    layer = None
                    continue
                m = re.match(rf"SIZE\s+{_NUM}\s+BY\s+{_NUM}\s*;", ln)
                if m:
                    mac["size"] = (_to_nm(m.group(1)), _to_nm(m.group(2)))
                    continue
                m = re.match(r"SITE\s+(\S+)\s*;", ln)
                if m:
                    mac["site"] = m.group(1)
                    continue
                m = re.match(r"SYMMETRY\s+([XY ]+);", ln)
                if m:
                    mac["symmetry"] = m.group(1).split()
                    continue
                m = re.match(r"FOREIGN\s+(\S+)\s+", ln)
                if m:
                    mac["foreign"] = m.group(1)
                    continue
                m = re.match(r"CLASS\s+(\S+(?: \S+)?)\s*;", ln)
                if m:
                    mac["class"] = m.group(1)
                    continue
                m = re.match(r"DIRECTION\s+(\S+)\s*;", ln)
                if m and pin is not None:
                    pin["direction"] = m.group(1)
                    continue
                m = re.match(r"USE\s+(\S+)\s*;", ln)
                if m and pin is not None:
                    pin["use"] = m.group(1)
                    continue
                m = re.match(r"LAYER\s+(\S+)\s*;", ln)
                if m:
                    layer = m.group(1)
                    continue
                m = re.match(rf"RECT\s+{_NUM}\s+{_NUM}\s+{_NUM}\s+{_NUM}\s*;", ln)
                if m:
                    rect = tuple(_to_nm(g) for g in m.groups())
                    if in_port and pin is not None:
                        pin["rects"].append((layer, rect))
                    elif in_obs:
                        mac["obs"].append((layer, rect))
        i += 1
    return {"site": site, "macros": macros}


def check_geometry(lef: dict, config, streams: dict) -> list:
    """Findings of a parsed LEF against the streams it claims to abstract; [] is sound."""
    lay = config["layout"]
    layers = {k: tuple(v) for k, v in lay["layers"].items()}
    proc = config["process"]
    pitch, row_height = lay["gate_pitch_nm"], lay["row_height_nm"]
    problems = []
    site = lef["site"]
    if not site or site["name"] != SITE_NAME or site.get("size") != (pitch, row_height):
        problems.append(f"SITE {SITE_NAME} of size {pitch} x {row_height} nm is missing or differs")
    cells = {c["name"]: c for c in config["cells"]}
    for name in sorted(set(cells) - set(lef["macros"])):
        problems.append(f"MACRO {name} is missing")
    for name in sorted(set(lef["macros"]) - set(cells)):
        problems.append(f"MACRO {name} is not a configured cell")
    for name, mac in sorted(lef["macros"].items()):
        if name not in cells or name not in streams:
            continue
        stream = streams[name]
        unnamed = sorted(({b[:2] for b in stream.boxes} | {t[:2] for t in stream.texts}) - set(layers.values()))
        if unnamed:
            problems.append(f"MACRO {name}: the stream draws layer(s) {unnamed} that layout.layers does not name")
        nets, metal1 = _nets(stream, layers)
        try:
            outline = cell_outline(stream, nets, row_height, pitch, proc["vss_net"], proc["vdd_net"])
        except AbstractError as exc:
            problems.append(str(exc))
            continue
        if mac["size"] != outline:
            problems.append(f"MACRO {name}: SIZE {mac['size']} nm but the rails outline "
                            f"{outline[0]} x {outline[1]} nm")
        if mac["site"] != SITE_NAME:
            problems.append(f"MACRO {name}: SITE {mac['site']!r}, not {SITE_NAME!r}")
        if mac["foreign"] != name or mac["class"] != "CORE":
            problems.append(f"MACRO {name}: CLASS {mac['class']!r} / FOREIGN {mac['foreign']!r} are not "
                            f"those of a standard cell")
        expected = _expected_pins(config, cells[name])
        for pin in sorted(set(expected) - set(mac["pins"])):
            problems.append(f"MACRO {name}: PIN {pin} is missing")
        for pin in sorted(set(mac["pins"]) - set(expected)):
            problems.append(f"MACRO {name}: PIN {pin} is not a pin of the cell")
        ports = []
        for pin, p in sorted(mac["pins"].items()):
            if pin not in expected:
                continue
            if (p["direction"], p["use"]) != expected[pin]:
                problems.append(f"MACRO {name}: PIN {pin} is {p['direction']}/{p['use']}, the config "
                                f"says {expected[pin][0]}/{expected[pin][1]}")
            if not p["rects"]:
                problems.append(f"MACRO {name}: PIN {pin} has no port")
            for layer, r in p["rects"]:
                ports.append((pin, layer, r))
                if layer != METAL1_LEF:
                    problems.append(f"MACRO {name}: PIN {pin} port lies on LAYER {layer}, not {METAL1_LEF}")
                elif pin not in nets or not _covered(r, nets[pin]):
                    problems.append(f"MACRO {name}: PIN {pin} port {r} nm is not covered by the Metal1 "
                                    f"of net {pin}")
        for layer, r in mac["obs"]:
            if layer != METAL1_LEF:
                problems.append(f"MACRO {name}: OBS lies on LAYER {layer}, not {METAL1_LEF}")
            elif not _covered(r, metal1):
                problems.append(f"MACRO {name}: OBS {r} nm is not on drawn Metal1")
            for pin, l2, q in ports:
                if l2 == layer and _overlapping(q, r):
                    problems.append(f"MACRO {name}: OBS {r} nm overlaps the port of PIN {pin}")
        exposed = [r for _, _, r in ports] + [r for _, r in mac["obs"]]
        for r in metal1:
            if not _covered(r, exposed):
                problems.append(f"MACRO {name}: Metal1 at {r} nm is neither a port nor obstructed")
    return problems


# ---------------------------------------------------------------- Liberty
_CELL_OPEN = re.compile(r"^(\s*)cell\s*\(\s*([A-Za-z0-9_]+)\s*\)\s*\{\s*$")
_AREA_LINE = re.compile(r"^\s*area\s*:\s*([^;]+);\s*$")


def _line_depths(lines: list) -> list:
    """Brace depth at the start of each line, ignoring comments and strings."""
    depths, depth, in_comment, in_string = [], 0, False, False
    for line in lines:
        depths.append(depth)
        j = 0
        while j < len(line):
            c = line[j]
            if in_comment:
                if line.startswith("*/", j):
                    in_comment, j = False, j + 1
            elif in_string:
                if c == '"':
                    in_string = False
            elif line.startswith("/*", j):
                in_comment, j = True, j + 1
            elif c == '"':
                in_string = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
            j += 1
    return depths


def _scan_cells(text: str) -> list:
    """One brace-depth scan of a Liberty view: `[(header, cell, indent, areas), ...]`
    for every depth-1 `cell (...) {` line, in order. `header` is that line's index
    and `areas` the `[(line index, value), ...]` of the group's depth-2 `area`
    lines, which run to the next line of depth 1: the cell-level areas the
    reader reports and the writer replaces. Both share this one recognition of
    a cell and of its areas, so the rules for either live here only."""
    lines = text.split("\n")
    depths = _line_depths(lines)
    groups = []
    for header, line in enumerate(lines):
        m = _CELL_OPEN.match(line) if depths[header] == 1 else None
        if not m:
            continue
        areas = []
        for n in range(header + 1, len(lines)):
            if depths[n] == 1:
                break
            a = _AREA_LINE.match(lines[n])
            if a and depths[n] == 2:
                areas.append((n, a.group(1).strip()))
        groups.append((header, m.group(2), m.group(1), areas))
    return groups


def _cell_names(groups: list) -> set:
    return {cell for _, cell, _, _ in groups}


def _cell_areas(groups: list) -> dict:
    """`{cell: [value, ...]}` over the cell-level areas of scanned `groups`."""
    areas = {}
    for _, cell, _, found in groups:
        for _, value in found:
            areas.setdefault(cell, []).append(value)
    return areas


def liberty_cells(text: str) -> set:
    return _cell_names(_scan_cells(text))


def liberty_areas(text: str) -> dict:
    """`{cell: value}` for every cell-level `area` attribute of a Liberty view."""
    return _cell_areas(_scan_cells(text))


def apply_areas(text: str, areas: dict) -> str:
    """Insert `area : <um^2>;` as the first attribute of each cell named in
    `areas`, dropping every cell-level `area` that cell already carried (its
    placement area is the one its layout fixes). Every other byte of `text` is
    kept: a cell `areas` does not name keeps its own `area`, so a view holding
    other libraries' cells beside the configured ones loses nothing."""
    return _rewrite_areas(text, areas, _scan_cells(text))


def strip_areas(text: str, cells=None) -> str:
    """`text` without the cell-level `area` of every cell in `cells` (of every
    cell when None): the view as `klt characterize` wrote it, byte for byte."""
    groups = _scan_cells(text)
    strip = _cell_names(groups) if cells is None else set(cells)
    return _rewrite_areas(text, {}, groups, strip)


def _rewrite_areas(text: str, areas: dict, groups: list, strip=frozenset()) -> str:
    """`text` with the scanned cell-level `area` lines of every cell in `areas`
    or `strip` dropped and `area : <um^2>;` inserted after the header of every
    cell in `areas`, in the header's indent."""
    insert = {header: f"{indent}  area : {areas[cell]};" for header, cell, indent, _ in groups if cell in areas}
    drop = {n for _, cell, _, found in groups if cell in areas or cell in strip for n, _ in found}
    out = []
    for n, line in enumerate(text.split("\n")):
        if n in drop:
            continue
        out.append(line)
        if n in insert:
            out.append(insert[n])
    return "\n".join(out)


def area_string(width: int, height: int) -> str:
    """The placement area in um^2 of integer-nm dimensions, without trailing zeros."""
    return format((Decimal(width * height) / Decimal(10 ** 6)).normalize(), "f")


# ---------------------------------------------------------------- driver
def build(config, gds_dir: pathlib.Path):
    """`(lef text, {cell: area string})` for every configured cell, self-checked against the streams."""
    streams = {}
    for cell in config["cells"]:
        path = gds_dir / f"{cell['name']}.gds"
        if not path.is_file():
            raise ValueError(f"{path}: GDS of cell {cell['name']!r} is missing")
        streams[cell["name"]] = read_stream(path)
    text = lef_text(config, streams)
    parsed = parse_lef(text)
    problems = check_geometry(parsed, config, streams)
    if problems:
        raise AbstractError("the generated abstract disagrees with its streams:\n  " + "\n  ".join(problems))
    return text, {name: area_string(*mac["size"]) for name, mac in parsed["macros"].items()}


def _load_config(path: pathlib.Path):
    try:
        config = json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path}: not parseable JSON ({exc})")
    if not isinstance(config, dict) or not isinstance(config.get("cells"), list) \
            or not all(isinstance(c, dict) and isinstance(c.get("name"), str) for c in config["cells"]) \
            or not config["cells"]:
        raise ValueError("config needs a non-empty 'cells' list of objects with a 'name'")
    for key in ("inputs", "outputs"):
        if not all(isinstance(c.get(key), (list, dict)) for c in config["cells"]):
            raise ValueError(f"every cell needs an 'inputs' list and an 'outputs' mapping ({key})")
    if not isinstance(config.get("library"), str):
        raise ValueError("config needs a 'library' name")
    for key in ("process", "layout"):
        if not isinstance(config.get(key), dict):
            raise ValueError(f"config needs a {key!r} object")
    proc, lay = config["process"], config["layout"]
    for key in ("vdd_net", "vss_net"):
        if not isinstance(proc.get(key), str) or not proc[key]:
            raise ValueError(f"process.{key} missing")
    for key in ("row_height_nm", "gate_pitch_nm"):
        v = lay.get(key)
        if not isinstance(v, int) or isinstance(v, bool) or v <= 0:
            raise ValueError(f"layout.{key} missing or not a positive int")
    if not isinstance(lay.get("layers"), dict):
        raise ValueError("layout.layers missing")
    for key in ("metal1", "metal1_label", "cont", "gatpoly"):
        v = lay["layers"].get(key)
        if not isinstance(v, list) or len(v) != 2 or not all(isinstance(x, int) for x in v):
            raise ValueError(f"layout.layers.{key} must be [layer, datatype]")
    names = [c["name"] for c in config["cells"]]
    if len(set(names)) != len(names):
        raise ValueError("cell names repeat")
    return config


def check(config, gds_dir: pathlib.Path, lef_path: pathlib.Path, lib_path: pathlib.Path) -> list:
    """Freshness findings for the committed LEF and Liberty; [] means fresh. Reads only."""
    text, areas = build(config, gds_dir)
    problems = []
    if not lef_path.is_file():
        problems.append(f"missing: {lef_path}")
    elif lef_path.read_text() != text:
        problems.append(f"stale: {lef_path} differs from the abstract regenerated from the GDS")
    if not lib_path.is_file():
        problems.append(f"missing: {lib_path}")
        return problems
    lib = lib_path.read_text()
    groups = _scan_cells(lib)
    present, have = _cell_names(groups), _cell_areas(groups)
    for cell, area in sorted(areas.items()):
        if cell not in present:
            continue
        found = have.get(cell, [])
        if len(found) != 1:
            what = "no area" if not found else f"{len(found)} areas ({', '.join(found)})"
            problems.append(f"stale: {lib_path}: cell {cell} carries {what}, the layout's placement "
                            f"area is {area}")
        elif found[0] != area:
            problems.append(f"stale: {lib_path}: cell {cell} area is {found[0]}, the layout's "
                            f"placement area is {area}")
    if not problems and lib != _rewrite_areas(lib, areas, groups):
        problems.append(f"stale: {lib_path} is not the view with the layout's placement areas applied "
                        f"(an area is misplaced)")
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--config", required=True, help="cell/process/layout config JSON (see layout/README.md)")
    ap.add_argument("--gds", help="GDS directory (default: <config dir>/gds)")
    ap.add_argument("--out", help="LEF directory (default: views/ beside the config's directory)")
    ap.add_argument("--lib", help=f"Liberty view to receive the areas (default: {DEFAULT_LIB})")
    ap.add_argument("--check", action="store_true",
                    help="fail if the committed LEF or Liberty areas differ; write nothing")
    a = ap.parse_args(argv)
    cfg_path = pathlib.Path(a.config)
    repo = cfg_path.resolve().parent.parent
    try:
        config = _load_config(cfg_path)
    except (OSError, ValueError) as e:
        print(f"gen_abstracts: invalid config {cfg_path}: {e}", file=sys.stderr)
        return 2
    gds_dir = pathlib.Path(a.gds) if a.gds else cfg_path.resolve().parent / "gds"
    out_dir = pathlib.Path(a.out) if a.out else repo / "views"
    lib_path = pathlib.Path(a.lib) if a.lib else repo / DEFAULT_LIB
    lef_path = out_dir / f"{config['library']}.lef"
    try:
        if a.check:
            problems = check(config, gds_dir, lef_path, lib_path)
            for p in problems:
                print(p, file=sys.stderr)
            if problems:
                print(f"gen_abstracts: {len(problems)} finding(s); run python3 layout/gen_abstracts.py "
                      f"--config {cfg_path}", file=sys.stderr)
                return 1
            print(f"gen_abstracts: {lef_path} and the placement areas in {lib_path} are fresh")
            return 0
        text, areas = build(config, gds_dir)
        if not lib_path.is_file():
            raise ValueError(f"{lib_path}: Liberty view is missing")
        lib = lib_path.read_text()
        out_dir.mkdir(parents=True, exist_ok=True)
        lef_path.write_text(text)
        lib_path.write_text(apply_areas(lib, areas))
        print(f"gen_abstracts: wrote {lef_path} ({len(areas)} macros) and applied {len(areas)} areas to {lib_path}")
        return 0
    except AbstractError as e:
        print(f"gen_abstracts: cannot abstract: {e}", file=sys.stderr)
        return 3
    except (OSError, ValueError) as e:
        print(f"gen_abstracts: invalid input: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
