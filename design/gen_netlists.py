#!/usr/bin/env python3
"""PDK-independent static-CMOS SPICE netlist generator.

Usage: gen_netlists.py --config CONFIG.json [--out DIR] [--check]
       gen_netlists.py --config CONFIG.json --scale-w FACTOR --fixture-header HEADER [--cells NAMES] [--out DIR] [--check]

Default mode (re)writes one `<cell>.spice` per config cell under --out
(default: `<config dir>/netlists`). `--check` regenerates in memory and exits
1 on any difference against the files on disk (changed, missing, or stray
`.spice` files). Output is deterministic (sorted, no timestamps), so the check
is a byte compare. Exit 2 means the config, a function string, the flags or
the fixture header is invalid.

The engine holds no PDK constants: supply, geometry, unit widths, finger caps,
device model names, device-name prefixes and rail names all come from the
config's `process` object (contract in design/README.md).

Width-scaled fixture set. `--scale-w FACTOR --fixture-header HEADER` emits the
same cells with every device `w=` multiplied by FACTOR (a positive decimal or
`p/q`), applied after the finger counts are chosen, so `ng` and every other
parameter are retained; each scaled width must be a whole number of nm. Such a
set is deliberately not the library, so it never carries the generated header:
HEADER is a template of SPICE comment lines (`*` in column 1, so it can
describe the fixture but add no device) in which `{name}` is the cell name.
The two options go together; either alone exits 2. FACTOR must also differ
from 1 (exit 2): a scale of 1 is the library, not a fixture set.

Cell subset. `--cells a,b` restricts a fixture set to those config cells, so
a fixture directory may hold fewer cells than the config does: --check then
expects exactly the selected files -- the others are neither missing nor stray
when absent, and stray when present. A name the config does not have exits 2
before anything is written; it is never a silent skip. The library netlists
are always the whole config (write mode prunes what is not generated), so
--cells needs the two fixture options.

Topology. Each output function is parsed into an AST (`!` `*` `^` `+`) and put
in negation normal form over literals; XOR is expanded to (a*!b)+(!a*b), and a
mux is written the same way with its select literal and complement. The parser
is strict: `*`, `+` and `^` may not be mixed at one nesting level without
parentheses, so no precedence between them is assumed. A literal that appears
inverted gets one shared unit inverter per cell. The remaining function g is
positive in its literals, so static CMOS applies directly: pull-down = g (AND
series, OR parallel), pull-up = the dual, stage output = !g.
  * output is `!g`            -> one inverting stage drives the pin;
  * output is `g` (non-inv.)  -> an inverting stage then an output inverter.

Sizing rule (numbers injected):
  * a device's width is unit * stage_scale * D, where D is the longest series
    path through that device in its own pull network (stack compensation);
  * stage_scale is the cell's drive for the stage that drives the pin; for the
    first stage of a non-inverting cell it is max(1, drive // 2); input
    inverters for inverted literals are unit size;
  * unit is the process unit width, except for the stage that drives an
    output pin (the inverting stage of a `!g` output, the output inverter of
    a non-inverting one) when the config's `sizing.output_stage` override
    names the cell or its family: that stage takes the override's unit width
    per device kind. Every other stage -- input inverters, a non-inverting
    cell's internal stage -- and a kind the override leaves out keeps the
    process value;
  * the width is the TOTAL device width, split into `ng` equal fingers, each
    at most finger_max_n / finger_max_p;
  * devices on one gate net share its largest `ng` if every width divides
    into that many fingers on the grid. Otherwise they keep their own legal
    counts. The layout uses these same counts for the drawn devices.
    A device whose shared fold would be shorter than the diffusion-contact
    height (`layout.rules` cont_nm + 2 * activ_enc_cont_nm, when the config
    has one) keeps its own count instead (issue #385). So does a device of an
    override with `keep_fingers` whose shared fold would be shorter than the
    override width's own fold (issue #530).
"""
import argparse
import difflib
import json
import pathlib
import re
import sys
from fractions import Fraction

TOKEN_RE = re.compile(r"\s*(?:([A-Za-z_][A-Za-z0-9_]*)|(.))")
OPS = {"*": "and", "+": "or", "^": "xor"}

PROCESS_KEYS = {
    "supply_v": (int, float),
    "l_nm": int,
    "unit_n_nm": int,
    "unit_p_nm": int,
    "finger_max_n": int,
    "finger_max_p": int,
    "nmos_model": str,
    "pmos_model": str,
    "nmos_prefix": str,
    "pmos_prefix": str,
    "vdd_net": str,
    "vss_net": str,
    "device_params": str,
}


# ---------------------------------------------------------------- parsing
def parse(expr):
    toks = []
    for m in TOKEN_RE.finditer(expr):
        if m.group(1):
            toks.append(("id", m.group(1)))
        elif m.group(2) and m.group(2).strip():
            toks.append((m.group(2), m.group(2)))
    pos = [0]

    def peek():
        return toks[pos[0]][0] if pos[0] < len(toks) else None

    def take(kind):
        if peek() != kind:
            raise ValueError(f"expected {kind!r} in {expr!r}")
        pos[0] += 1
        return toks[pos[0] - 1][1]

    def atom():
        if peek() == "!":
            take("!")
            return ("not", atom())
        if peek() == "(":
            take("(")
            e = chain()
            take(")")
            return e
        return ("var", take("id"))

    def chain():
        first = atom()
        sym = peek()
        if sym not in OPS:
            return first
        items = [first]
        while peek() == sym:
            take(sym)
            items.append(atom())
        if peek() in OPS:
            raise ValueError(f"mixed operators without parentheses in {expr!r}")
        return (OPS[sym], items)

    e = chain()
    if pos[0] != len(toks):
        raise ValueError(f"trailing input in {expr!r}")
    return e


def evaluate(e, env):
    k = e[0]
    if k == "var":
        return env[e[1]]
    if k == "not":
        return 1 - evaluate(e[1], env)
    if k == "and":
        return int(all(evaluate(x, env) for x in e[1]))
    if k == "or":
        return int(any(evaluate(x, env) for x in e[1]))
    r = 0
    for x in e[1]:
        r ^= evaluate(x, env)
    return r


def nnf(e, neg=False):
    """Negation normal form: ('lit', name, inverted) / ('and'|'or', [..])."""
    k = e[0]
    if k == "var":
        return ("lit", e[1], neg)
    if k == "not":
        return nnf(e[1], not neg)
    if k == "xor":
        a = e[1][0]
        for b in e[1][1:]:
            a = ("or", [("and", [a, ("not", b)]), ("and", [("not", a), b])])
        return nnf(a, neg)
    op = k if not neg else ("or" if k == "and" else "and")
    kids = [nnf(x, neg) for x in e[1]]
    flat = []
    for kid in kids:
        flat.extend(kid[1] if kid[0] == op else [kid])
    return flat[0] if len(flat) == 1 else (op, flat)


def split_output_inversion(e):
    neg = False
    while e[0] == "not":
        neg, e = not neg, e[1]
    return neg, e


# ---------------------------------------------------------------- networks
def depth_for(t, kind):
    """Series depth of a subtree in the n (AND series) or p (OR series) network."""
    if t[0] == "lit":
        return 1
    ds = [depth_for(x, kind) for x in t[1]]
    series = (t[0] == "and") == (kind == "n")
    return sum(ds) if series else max(ds)


class Cell:
    def __init__(self, name, proc, min_finger_nm=0):
        self.name = name
        self.proc = proc
        self.min_finger_nm = min_finger_nm
        self.devices = []  # (kind, drain, gate, source, w_nm, ng)
        self.finger_floor = {}  # device index -> shortest finger an override allows it
        self.counter = 0

    def node(self, hint="n"):
        self.counter += 1
        return f"{hint}{self.counter}"

    def fold(self, kind, w_nm):
        """The fewest equal fingers of `w_nm` within the kind's finger cap."""
        cap = self.proc["finger_max_n"] if kind == "n" else self.proc["finger_max_p"]
        grid = grid_nm(self.proc)
        ng = 1
        while w_nm % (grid * ng) or w_nm // ng > cap:
            ng += 1
            if ng > w_nm // grid:
                raise ValueError(f"no finger split of {w_nm} nm fits finger cap {cap} nm on the {grid} nm grid")
        return ng

    def add(self, kind, d, g, s, w_nm, kept=None):
        """`kept` is the override width whose fold this device keeps
        (`keep_fingers`), None where nothing asks for that."""
        ng = self.fold(kind, w_nm)
        if kept is not None:
            self.finger_floor[len(self.devices)] = kept // self.fold(kind, kept)
        self.devices.append((kind, d, g, s, w_nm, ng))

    def reconcile_gate_fingers(self):
        """Share the largest count on a gate if every width admits that fold.

        Likewise a device whose output-stage override says `keep_fingers` is
        not folded into fingers shorter than the override width's own fold
        (issue #530: 1680 nm is two 840 nm fingers, so it does not become three
        560 nm ones). Its count still counts towards what the gate's other
        devices share.

        A device whose share would fold it below `min_finger_nm` (the height a
        diffusion contact needs, supplied by the layout rules) keeps its own
        count instead: fewer, taller fingers, so the drawing can contact it."""
        grid = grid_nm(self.proc)
        top = {}
        for d in self.devices:
            top[d[2]] = max(top.get(d[2], 1), d[5])
        unequal = {gate for _, _, gate, _, w_nm, _ in self.devices if w_nm % (top[gate] * grid)}
        floor = self.min_finger_nm
        self.devices = [(kind, drn, gate, src, w_nm,
                         ng if gate in unequal or w_nm // top[gate] < max(floor, self.finger_floor.get(i, 0))
                         else top[gate])
                        for i, (kind, drn, gate, src, w_nm, ng) in enumerate(self.devices)]

    def split_stacks(self):
        """Redraw each folded series stack of F fingers as F one-finger stacks
        side by side (cell key `split_stacks`, issue #573): the same pins,
        function and total widths, but no finger shares an internal node with
        another, so no layout has to strap those nodes together. The first
        stack keeps the node names. A series node whose devices differ in
        finger count, or that a gate reads, has no such split and is refused."""
        internal = re.compile(r"n\d+")
        at = {}  # internal node -> the devices on its diffusion
        for i, (_, d, _, s, _, _) in enumerate(self.devices):
            for net in (d, s):
                if internal.fullmatch(net):
                    at.setdefault(net, []).append(i)
        stacks = {}  # device index -> the fingers of the stack it is in
        for net, on in sorted(at.items()):
            counts = {self.devices[i][5] for i in on}
            if len(counts) != 1 or any(gate == net for _, _, gate, _, _, _ in self.devices):
                raise ValueError(f"cell {self.name!r}: split_stacks cannot split the series node {net}")
            stacks.update(dict.fromkeys(on, counts.pop()))
        if not any(f > 1 for f in stacks.values()):
            raise ValueError(f"cell {self.name!r}: split_stacks finds no folded series stack to split")
        copies = {}  # (internal node, copy) -> its name

        def node(net, k):
            if k == 0 or not internal.fullmatch(net):
                return net
            if (net, k) not in copies:
                copies[net, k] = self.node()
            return copies[net, k]

        split = [(kind, node(d, k), g, node(s, k), w // stacks[i], 1)
                 for k in range(max(stacks.values()))
                 for i, (kind, d, g, s, w, _) in enumerate(self.devices) if k < stacks.get(i, 0)]
        self.devices = [d for i, d in enumerate(self.devices) if i not in stacks] + split

    def network(self, tree, kind, top, bot, signal, unit, scale, outside=0, kept=None):
        """Emit tree between top and bot. `kind` n: AND=series; p: AND=parallel."""
        if tree[0] == "lit":
            self.add(kind, top, signal(tree), bot, unit * scale * (outside + 1), kept)
            return
        series = (tree[0] == "and") == (kind == "n")
        kids = tree[1]
        if not series:
            for k in kids:
                self.network(k, kind, top, bot, signal, unit, scale, outside, kept)
            return
        ds = [depth_for(k, kind) for k in kids]
        nodes = [top] + [self.node() for _ in kids[:-1]] + [bot]
        for i, k in enumerate(kids):
            others = sum(ds) - ds[i]
            self.network(k, kind, nodes[i], nodes[i + 1], signal, unit, scale, outside + others, kept)

    def unit(self, kind, units):
        """A device kind's unit width: the stage's override (`units`) when it
        names the kind, else the process unit width."""
        w = (units or {}).get(kind)
        return w if w is not None else self.proc["unit_n_nm" if kind == "n" else "unit_p_nm"]

    @staticmethod
    def kept(units, kind):
        """The override width of `kind` whose fold `keep_fingers` preserves."""
        return units.get(kind) if units and units.get("keep_fingers") else None

    def stage(self, g, out, signal, scale, units=None):
        p = self.proc
        for kind, rail in (("n", p["vss_net"]), ("p", p["vdd_net"])):
            self.network(g, kind, out, rail, signal, self.unit(kind, units), scale,
                         kept=self.kept(units, kind))

    def mux_tree(self, cell, pin, scale, units=None):
        """A 4:1 multiplexer as three inverting 2:1 stages (issue #496): two
        of them select between the data pins on the first select pin and the
        third between their outputs on the second, so the two inversions
        cancel and the third stage drives the pin. A stage is
        !((!s*a) + (s*b)) as one static CMOS gate: a two-device chain per
        select phase. Every device is one unit wide, without the stack
        compensation of the other stages: it then draws as a single finger."""
        a0, a1, a2, a3, s0, s1 = cell["inputs"]
        inverted = {}
        for s in (s0, s1):
            inverted[s] = f"{s}_b"
            self.inverter(s, inverted[s], 1)
        p = self.proc
        for out, s, a, b, k, stage_scale, stage_units in (
                (f"{pin}0_i", s0, a0, a1, 0, 1, None),
                (f"{pin}1_i", s0, a2, a3, 3, 1, None),
                (pin, s1, f"{pin}0_i", f"{pin}1_i", 6, scale, units)):
            n1, n2, n3 = (f"n{k + i}" for i in (1, 2, 3))
            wn, wp = self.unit("n", stage_units) * stage_scale, self.unit("p", stage_units) * stage_scale
            for drain, gate, source in ((out, inverted[s], n1), (n1, a, p["vss_net"]),
                                        (out, s, n2), (n2, b, p["vss_net"])):
                self.add("n", drain, gate, source, wn, self.kept(stage_units, "n"))
            for drain, gate, source in ((out, inverted[s], n3), (out, a, n3),
                                        (n3, s, p["vdd_net"]), (n3, b, p["vdd_net"])):
                self.add("p", drain, gate, source, wp, self.kept(stage_units, "p"))

    def inverter(self, a, y, scale, units=None):
        p = self.proc
        for kind, rail in (("n", p["vss_net"]), ("p", p["vdd_net"])):
            self.add(kind, y, a, rail, self.unit(kind, units) * scale, self.kept(units, kind))


def contact_floor_nm(layout):
    """Shortest finger a diffusion contact fits in, from a config's layout
    block (0 when there is none, e.g. a netlist-only config)."""
    rules = (layout or {}).get("rules") or {}
    if "cont_nm" in rules and "activ_enc_cont_nm" in rules:
        return rules["cont_nm"] + 2 * rules["activ_enc_cont_nm"]
    return 0


def build(cell, proc, min_finger_nm=0, out_units=None):
    """`cell`'s devices as a `Cell`. `out_units` (`output_stage_units`) holds
    the unit widths of the stage that drives each output pin -- the inverting
    stage of a `!g` output, the output inverter of a non-inverting one -- per
    device kind; None, and every other stage, use the process unit widths."""
    c = Cell(cell["name"], proc, min_finger_nm)
    drive = cell["drive"]
    inverted = {}  # input pin -> inverted-literal node (shared per cell)

    def signal(lit):
        _, name, inv = lit
        if not inv:
            return name
        if name not in inverted:
            inverted[name] = f"{name}_b"
            c.inverter(name, inverted[name], 1)
        return inverted[name]

    if "topology" in cell:
        (pin,), = [sorted(cell["outputs"])]
        c.mux_tree(cell, pin, drive, out_units)
        c.reconcile_gate_fingers()
        return c

    for pin, fn in sorted(cell["outputs"].items()):
        out_neg, inner = split_output_inversion(parse(fn))
        g = nnf(inner)
        if out_neg:
            c.stage(g, pin, signal, drive, out_units)
        else:
            mid = f"{pin}_i"
            c.stage(g, mid, signal, max(1, drive // 2))
            c.inverter(mid, pin, drive, out_units)
    c.reconcile_gate_fingers()
    if cell.get("split_stacks"):
        c.split_stacks()
    return c


# ---------------------------------------------------------------- config
DEFAULT_GRID_NM = 10  # finger-width grid, nm, when process.grid_nm is absent

# Names the generator mints for internal nodes: n<digits> (stack nodes),
# <pin>_b (inverted input) and <pin>_i (pre-inverter output stage).
RESERVED_PIN = re.compile(r"n\d+|.*_b|.*_i", re.DOTALL)


def grid_nm(proc):
    return proc.get("grid_nm", DEFAULT_GRID_NM)


def _reject_unknown(obj, allowed, where):
    """A key under `where` that is not one of `allowed`: a misspelt override
    key would size nothing, silently, so it is refused."""
    for key in obj:
        if key not in allowed:
            raise ValueError(f"{where}: unknown key {key!r} (accepted: {', '.join(sorted(allowed))})")


def _check_sizing(config):
    """Raise ValueError on a malformed `sizing` object (contract: design/README.md).

    Every level accepts only its own keys: a misspelt key or a name the config
    does not have would size nothing, silently. For the same reason an empty
    override, an empty selector map and an empty `output_stage` are refused.
    A cell that a `cells` selector and a `families` selector both name is a
    conflict: refused, never resolved in favour of one of them."""
    if "sizing" not in config:
        return
    sizing = config["sizing"]
    if not isinstance(sizing, dict) or not sizing:
        raise ValueError("sizing must be a non-empty object holding an 'output_stage' override")
    _reject_unknown(sizing, {"output_stage"}, "sizing")
    stage = sizing["output_stage"]
    if not isinstance(stage, dict) or not stage:
        raise ValueError("sizing.output_stage must be a non-empty object of 'cells' and/or 'families' selectors: an empty one sizes no cell")
    _reject_unknown(stage, {"cells", "families"}, "sizing.output_stage")
    grid = grid_nm(config["process"])
    known = {"cells": {c["name"] for c in config["cells"]}}
    if "families" in stage:
        for c in config["cells"]:
            if not isinstance(c["family"], str):
                raise ValueError(f"cell {c['name']!r}: family must be a string for a 'families' selector, got {c['family']!r}")
        known["families"] = {c["family"] for c in config["cells"]}
    sized_by = {}  # cell name -> the selector that sized it
    for form, one in (("cells", "cell"), ("families", "family")):
        if form not in stage:
            continue
        rules = stage[form]
        if not isinstance(rules, dict) or not rules:
            raise ValueError(f"sizing.output_stage.{form} must be a non-empty object: an empty one sizes no cell")
        for name, rule in rules.items():
            where = f"sizing.output_stage.{form}[{name!r}]"
            if name not in known[form]:
                raise ValueError(f"{where}: the config has no {one} {name!r} (it has {', '.join(sorted(known[form]))})")
            if not isinstance(rule, dict) or not rule:
                raise ValueError(f"{where} must be a non-empty object of 'unit_n_nm' and/or 'unit_p_nm': an empty one sizes nothing")
            _reject_unknown(rule, {"unit_n_nm", "unit_p_nm", "keep_fingers"}, where)
            widths = {key: value for key, value in rule.items() if key != "keep_fingers"}
            if not widths:
                raise ValueError(f"{where} must name 'unit_n_nm' and/or 'unit_p_nm': 'keep_fingers' alone sizes nothing")
            if not isinstance(rule.get("keep_fingers", False), bool):
                raise ValueError(f"{where}.keep_fingers must be true or false, got {rule['keep_fingers']!r}")
            for key, width in widths.items():
                if isinstance(width, bool) or not isinstance(width, int) or width <= 0:
                    raise ValueError(f"{where}.{key} must be a positive int, got {width!r}")
                if width % grid:
                    raise ValueError(f"{where}.{key} must be a multiple of the {grid} nm grid, got {width}")
            for cell in config["cells"]:
                if cell["name" if form == "cells" else "family"] != name:
                    continue
                if cell["name"] in sized_by:
                    raise ValueError(f"{where}: cell {cell['name']!r} is already sized by {sized_by[cell['name']]}; "
                                     "a 'cells' selector and a 'families' selector may not name one cell")
                sized_by[cell["name"]] = where


def output_stage_units(config, cell):
    """The `sizing.output_stage` selector that names `cell`, as `build`'s
    `out_units` ({'n': width, 'p': width}, None where the process unit width
    stays, plus 'keep_fingers': True where the selector asks for it), or None
    when no selector does. On a config `validate` accepted the
    two selector forms never both name a cell."""
    stage = (config.get("sizing") or {}).get("output_stage") or {}
    rule = stage.get("cells", {}).get(cell["name"])
    if rule is None and "families" in stage:  # `family` is only a key when a selector needs it
        rule = stage["families"].get(cell["family"])
    if rule is None:
        return None
    units = {"n": rule.get("unit_n_nm"), "p": rule.get("unit_p_nm")}
    if rule.get("keep_fingers"):
        units["keep_fingers"] = True
    return units


def _check_pins(cell, proc):
    name = cell["name"]
    rails = {proc["vdd_net"], proc["vss_net"]}
    both = set(cell["inputs"]) & set(cell["outputs"])
    if both:
        raise ValueError(f"cell {name!r}: pin {sorted(both)[0]!r} is both an input and an output")
    for pin in list(cell["inputs"]) + list(cell["outputs"]):
        if RESERVED_PIN.fullmatch(pin):
            raise ValueError(f"cell {name!r}: pin {pin!r} collides with generated internal node names (n<digits>, *_b, *_i)")
        if pin in rails:
            raise ValueError(f"cell {name!r}: pin {pin!r} collides with a supply net")


def validate(config):
    """Raise ValueError on a malformed config; return it unchanged."""
    version = config.get("schema_version")
    if version != 1 or isinstance(version, bool):
        raise ValueError(f"config.schema_version must be 1, got {version!r}")
    proc = config.get("process")
    if not isinstance(proc, dict):
        raise ValueError("config needs a 'process' object")
    for key, typ in PROCESS_KEYS.items():
        if key not in proc or isinstance(proc[key], bool) or not isinstance(proc[key], typ):
            raise ValueError(f"process.{key} missing or wrong type")
    for key in ("l_nm", "unit_n_nm", "unit_p_nm", "finger_max_n", "finger_max_p"):
        if proc[key] <= 0:
            raise ValueError(f"process.{key} must be positive")
    if "grid_nm" in proc and (isinstance(proc["grid_nm"], bool) or not isinstance(proc["grid_nm"], int) or proc["grid_nm"] <= 0):
        raise ValueError("process.grid_nm must be a positive int")
    grid = grid_nm(proc)
    for key in ("unit_n_nm", "unit_p_nm"):
        if proc[key] % grid:
            raise ValueError(f"process.{key} must be a multiple of the {grid} nm grid")
    try:
        proc["device_params"].format(w=1, l=1, ng=1)
    except (KeyError, IndexError, ValueError) as e:
        raise ValueError(f"process.device_params must use only {{w}} {{l}} {{ng}}: {e}")
    cells = config.get("cells")
    if not isinstance(cells, list) or not cells:
        raise ValueError("config needs a non-empty 'cells' list")
    seen = set()
    for c in cells:
        for key in ("name", "family", "drive", "inputs", "outputs"):
            if key not in c:
                raise ValueError(f"cell {c.get('name', '?')!r} missing {key!r}")
        if c["name"] in seen:
            raise ValueError(f"duplicate cell {c['name']!r}")
        seen.add(c["name"])
        if not isinstance(c["drive"], int) or c["drive"] < 1:
            raise ValueError(f"cell {c['name']!r}: drive must be an int >= 1")
        if not c["outputs"]:
            raise ValueError(f"cell {c['name']!r}: no outputs")
        _check_pins(c, proc)
        if not isinstance(c.get("split_stacks", False), bool):
            raise ValueError(f"cell {c['name']!r}: split_stacks must be true or false")
        if "topology" in c:
            _check_mux_tree(c)
        for pin, fn in c["outputs"].items():
            used = set()
            _collect(parse(fn), used)
            if used - set(c["inputs"]):
                raise ValueError(f"cell {c['name']!r}: {pin} uses undeclared {sorted(used - set(c['inputs']))}")
    _check_sizing(config)
    return config


def _check_mux_tree(cell):
    """Raise ValueError unless `cell`'s topology key is "mux_tree" and its one
    output is the 4:1 multiplexer of its inputs (A0, A1, A2, A3, S0, S1), by
    truth table: `build` draws that function whatever the expression says."""
    name = cell["name"]
    if cell["topology"] != "mux_tree":
        raise ValueError(f"cell {name!r}: unknown topology {cell['topology']!r} (accepted: mux_tree)")
    pins = cell["inputs"]
    if len(pins) != 6 or len(cell["outputs"]) != 1:
        raise ValueError(f"cell {name!r}: topology mux_tree takes inputs A0..A3, S0, S1 and one output")
    tree = parse(next(iter(cell["outputs"].values())))
    for code in range(64):
        env = {pin: (code >> i) & 1 for i, pin in enumerate(pins)}
        if evaluate(tree, env) != env[pins[env[pins[4]] + 2 * env[pins[5]]]]:
            raise ValueError(f"cell {name!r}: topology mux_tree draws a 4:1 multiplexer, not this function")


def _collect(e, acc):
    if e[0] == "var":
        acc.add(e[1])
    elif e[0] == "not":
        _collect(e[1], acc)
    else:
        for x in e[1]:
            _collect(x, acc)


# ---------------------------------------------------------------- emission
def scaled_width(w_nm, scale_w, cell):
    """A device's width times a fixture set's scale, as a whole number of nm."""
    w = Fraction(w_nm) * Fraction(scale_w)
    if w.denominator != 1:
        raise ValueError(f"cell {cell!r}: width {w_nm} nm x {scale_w} is not a whole number of nm")
    return w.numerator


def render(cell, proc, config_name, min_finger_nm=0, scale_w=Fraction(1), fixture_header=None, out_units=None):
    c = build(cell, proc, min_finger_nm, out_units)
    ins = cell["inputs"]
    outs = sorted(cell["outputs"])
    if fixture_header is None:
        out = [
            f"* {cell['name']} -- generated by design/gen_netlists.py from {config_name}; do not edit.",
            f"* family {cell['family']}, drive {cell['drive']}, L={proc['l_nm']}n, supply {proc['supply_v']:.2f} V.",
        ]
        for p in outs:
            out.append(f"* {p} = {cell['outputs'][p]}")
    else:
        out = [line.format(name=cell["name"]) for line in fixture_header]
    out.append(f".subckt {cell['name']} {' '.join(ins + outs)} {proc['vdd_net']} {proc['vss_net']}")
    nn = pp = 0
    for kind, d, g, s, w, ng in c.devices:
        if kind == "n":
            tag, model, bulk, nn = f"{proc['nmos_prefix']}{nn}", proc["nmos_model"], proc["vss_net"], nn + 1
        else:
            tag, model, bulk, pp = f"{proc['pmos_prefix']}{pp}", proc["pmos_model"], proc["vdd_net"], pp + 1
        w_nm = f"{scaled_width(w, scale_w, cell['name'])}n"
        params = proc["device_params"].format(w=w_nm, l=f"{proc['l_nm']}n", ng=ng)
        out.append(f"{tag} {d} {g} {s} {bulk} {model} {params}")
    out.append(f".ends {cell['name']}")
    return "\n".join(out) + "\n"


def check_fixture_header(lines, origin):
    """A fixture header is SPICE comment lines (`*` in column 1) that use no
    placeholder but `{name}`: it describes the fixture, it adds no device."""
    if not lines:
        raise ValueError(f"fixture header {origin}: no lines")
    for line in lines:
        if not line.startswith("*"):
            raise ValueError(f"fixture header {origin}: every line must be a comment starting with '*', got {line!r}")
        try:
            line.format(name="")
        except (KeyError, IndexError, ValueError) as e:
            raise ValueError(f"fixture header {origin}: only the {{name}} placeholder is allowed ({line!r}): {e}")


def read_fixture_header(path):
    """The fixture header template at `path`, as lines (see check_fixture_header)."""
    try:
        lines = pathlib.Path(path).read_text().splitlines()
    except OSError as e:
        raise ValueError(f"fixture header {path}: {e}") from None
    check_fixture_header(lines, path)
    return lines


class CellSelectionError(ValueError):
    """`cells` names a cell the config does not have, or selects nothing."""


def select_cells(config, cells):
    """The config's cells that `cells` names, in config order (None: all of
    them). A name the config does not have is an error, never a silent skip."""
    if cells is None:
        return config["cells"]
    cells = list(cells)  # materialize once: an iterator would be spent by the unknown-name check
    names = [c["name"] for c in config["cells"]]
    unknown = [n for n in cells if n not in names]
    if unknown:
        raise CellSelectionError(f"--cells: unknown cell {', '.join(map(repr, unknown))} (the config has {', '.join(names)})")
    if not cells:
        raise CellSelectionError("--cells: selects no cell")
    chosen = set(cells)
    return [c for c in config["cells"] if c["name"] in chosen]


def generate(config, config_name="config", scale_w=Fraction(1), fixture_header=None, cells=None):
    validate(config)
    if scale_w <= 0:
        raise ValueError(f"scale_w must be positive, got {scale_w}")
    if fixture_header is None and scale_w != 1:
        raise ValueError("scale_w and fixture_header go together: a width-scaled set must carry a fixture header, not the generated one")
    if cells is not None and fixture_header is None:
        raise ValueError("cells selects a subset of a fixture set, never of the library: it needs scale_w and fixture_header")
    if fixture_header is not None:
        if scale_w == 1:
            raise ValueError("scale_w must differ from 1: a scale of 1 is the library, not a fixture set")
        check_fixture_header(fixture_header, "template")
    floor = contact_floor_nm(config.get("layout"))
    return {f"{c['name']}.spice": render(c, config["process"], config_name, floor, scale_w, fixture_header,
                                         output_stage_units(config, c))
            for c in select_cells(config, cells)}


def describe_text_diff(name, path, text):
    """Stale-file message for text outputs: a unified diff, committed vs regenerated."""
    diff = list(difflib.unified_diff(
        path.read_bytes().decode(errors="replace").splitlines(), text.splitlines(),
        f"{name} (committed)", f"{name} (regenerated)", lineterm="", n=0
    ))
    if not diff:
        # same lines, different bytes: the compare is byte-exact, so a
        # line-ending rewrite (e.g. LF -> CRLF) is stale without a line diff
        diff.append("(same lines, different bytes: line endings or trailing bytes differ)")
    return f"stale: {path}\n" + "\n".join(diff)


def raw_bytes(data):
    """The exact bytes a generated file lands on disk as (text is UTF-8)."""
    return data if isinstance(data, bytes) else data.encode()


def sync_outputs(files, outdir, glob, *, check, tool, script, plural, out_of_date, describe_stale=None,
                 stray_reason="is not in the config"):
    """Shared tail of every generator CLI: write ``files`` ({name: str | bytes})
    into ``outdir`` and prune strays matching ``glob``, or with ``check`` report
    missing / stale / stray files without touching disk. Files are compared
    byte-for-byte against the exact bytes write mode produces, so a text file
    whose line endings were rewritten is stale, not fresh. Returns the exit code
    (0 ok, 1 out of date). ``describe_stale(name, path, data)`` customizes the
    stale message; default is a size comparison. ``stray_reason`` completes
    `stray: <path> ...` (a generator whose expected set is a selection of the
    config says so, rather than that the file is not in the config)."""
    if not check:
        outdir.mkdir(parents=True, exist_ok=True)
        for stale in outdir.glob(glob):
            if stale.name not in files:
                stale.unlink()
        for name, data in files.items():
            (outdir / name).write_bytes(raw_bytes(data))
        print(f"{tool}: wrote {len(files)} {plural} to {outdir}")
        return 0
    errs = []
    on_disk = {p.name for p in outdir.glob(glob)} if outdir.is_dir() else set()
    for name, data in sorted(files.items()):
        path = outdir / name
        if name not in on_disk:
            errs.append(f"missing: {path}")
            continue
        if path.read_bytes() != raw_bytes(data):
            if describe_stale:
                errs.append(describe_stale(name, path, data))
            else:
                errs.append(f"stale: {path} (committed {path.stat().st_size} B differs from regenerated {len(raw_bytes(data))} B)")
    for name in sorted(on_disk - set(files)):
        errs.append(f"stray: {outdir / name} {stray_reason}")
    for e in errs:
        print(e, file=sys.stderr)
    if errs:
        print(f"{tool}: {len(errs)} {out_of_date} out of date; run {script}", file=sys.stderr)
        return 1
    print(f"{tool}: {len(files)} {plural} fresh")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--config", required=True, help="cell/process config JSON (see design/README.md)")
    ap.add_argument("--out", help="netlist directory (default: <config dir>/netlists)")
    ap.add_argument("--check", action="store_true", help="fail if committed netlists differ from regenerated ones")
    ap.add_argument("--scale-w", type=Fraction,
                    help="fixture set: every w= x FACTOR, after the finger counts are chosen "
                         "(needs --fixture-header; FACTOR must differ from 1)")
    ap.add_argument("--fixture-header",
                    help="comment-only header template marking a --scale-w set a non-library fixture "
                         "({name} = cell name; needs --scale-w)")
    ap.add_argument("--cells", type=lambda s: s.split(","), metavar="NAMES",
                    help="fixture set: emit only these config cells, comma-separated, so the directory is "
                         "expected to hold exactly them (needs --scale-w and --fixture-header; an unknown "
                         "name exits 2 before anything is written)")
    a = ap.parse_args(argv)
    if (a.scale_w is None) != (a.fixture_header is None):
        ap.error("--scale-w and --fixture-header go together")
    if a.cells is not None and a.scale_w is None:
        ap.error("--cells selects a subset of a fixture set: it needs --scale-w and --fixture-header")
    if a.cells is not None and not a.out:
        ap.error("--cells needs an explicit --out: a subset write prunes the directory down to the selected "
                 "cells, and the default (<config dir>/netlists) is the library")
    if a.scale_w is not None and a.scale_w == 1:
        ap.error("--scale-w must differ from 1: a scale of 1 is the library, not a fixture set")
    try:
        header = read_fixture_header(a.fixture_header) if a.fixture_header else None
    except ValueError as e:
        print(f"gen_netlists: {e}", file=sys.stderr)
        return 2
    cfg_path = pathlib.Path(a.config)
    scale_w = Fraction(1) if a.scale_w is None else a.scale_w
    try:
        files = generate(json.loads(cfg_path.read_text()), cfg_path.name, scale_w, header, a.cells)
    except CellSelectionError as e:
        print(f"gen_netlists: {e}", file=sys.stderr)
        return 2
    except (ValueError, OSError) as e:
        print(f"gen_netlists: invalid config {cfg_path}: {e}", file=sys.stderr)
        return 2
    outdir = pathlib.Path(a.out) if a.out else cfg_path.resolve().parent / "netlists"
    script = "design/gen_netlists.py"
    if a.fixture_header:
        script += f" --config {a.config} --scale-w {a.scale_w} --fixture-header {a.fixture_header}"
        if a.cells is not None:
            script += f" --cells {','.join(a.cells)}"
        script += f" --out {outdir}"
    return sync_outputs(
        files, outdir, "*.spice", check=a.check, tool="gen_netlists", script=script,
        plural="netlists", out_of_date="netlist(s)", describe_stale=describe_text_diff,
        stray_reason="is not in the config" if a.cells is None else "is not selected by --cells",
    )


if __name__ == "__main__":
    sys.exit(main())
