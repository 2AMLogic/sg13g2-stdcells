"""Maze-routed cell plan (issue #496), for a cell the pattern plans of
gen_layouts.py cannot draw on one Metal1 layer.

Opt-in per cell with the config key `stage_order`; every other cell is drawn as
before. The devices are grouped into static CMOS stages (connected over their
diffusion, rails excluded). Each stage is one unbroken diffusion chain in both
strips over one row of gate columns, one column per finger; a column may gate
one strip only, so the strips' finger counts may differ, and each finger is as
tall as its own width. `stage_order` lists the stages by output net, left to
right; a trailing `!` mirrors that stage. The
stages part by one gate pitch in both strips' diffusion, except that the
implants and the n-well run the whole row.

All signal routing is Metal1, over the channel and over the diffusion. A net's
terminals are its diffusion nodes (a contact anywhere the diffusion encloses
one), its gate columns (a poly pad and contact anywhere in the channel) and,
for a pin, a routing-grid point for the label. A series node with no other
terminal gets no contact. The router is a negotiated-congestion search on a
grid: nets first overlap at a price, the price of a contested point
rises each round, until no two nets are within the Metal1 space. It is
deterministic: the same arithmetic in the same order every run, sorted
iteration, and a counter as the heap tie-break.
"""
import bisect
import functools
import heapq
import itertools

MAX_ROUNDS = 200
# Negotiation: the price of sharing a point starts low and grows by a tenth a
# round to a ceiling; a point still contested costs one more each round.
PRESSURE, GROWTH, CEILING = 0.5, 1.1, 1000.0


class RouteError(Exception):
    """A cell the plan cannot draw; the message names why."""


def stages(devices, rails):
    """{output net: (NMOS devices, PMOS devices)}: devices joined over the
    diffusion nets other than the rails. A stage is named by the one net its
    two strips share."""
    group = {}

    def find(x):
        while group.setdefault(x, x) != x:
            x = group[x]
        return x

    for i, d in enumerate(devices):
        for net in (d[1], d[3]):
            if net not in rails:
                group[find(net)] = find(("dev", i))
    parts = {}
    for i, d in enumerate(devices):
        parts.setdefault(find(("dev", i)), []).append(d)
    out = {}
    for devs in parts.values():
        n = [d for d in devs if d[0] == "n"]
        p = [d for d in devs if d[0] == "p"]
        shared = {x for d in n for x in (d[1], d[3])} & {x for d in p for x in (d[1], d[3])}
        shared -= set(rails)
        if len(shared) != 1:
            raise RouteError(f"a stage's strips share the nets {sorted(shared)}, not one output")
        out[shared.pop()] = (n, p)
    return out


def stage_columns(n, p, rails, gate_order=None):
    """(gate nets, NMOS node nets, PMOS node nets, NMOS widths, PMOS widths) of
    one stage, left to right. A device of F fingers is F gate columns, each at
    its finger width `d[4] // d[5]`. A column gates one strip or both: its width
    is None in a strip it does not gate, and that strip's diffusion either runs
    on unbroken under it (the same net in the node lists on both sides) or has
    not started or has ended (None on the outer side). Both strips are one chain
    over the whole stage. The fewest columns win, then the fewest diffusion
    nodes to route, then the gate order and node nets. `gate_order` lists the
    gate net of every column instead."""
    strips = [sorted(n), sorted(p)]
    gates = sorted({d[2] for d in n + p})
    if any({d[2] for d in devs} != set(gates) for devs in strips) or any(d[4] % d[5] for d in n + p):
        raise RouteError(f"a stage needs NMOS and PMOS devices on each gate net of {gates}, "
                         "each of equal finger widths")
    if gate_order is not None and set(gate_order) != set(gates):
        raise RouteError(f"gate order {gate_order} is not one of the stage on {gates}")

    def moves(devs, left, node, g):
        """(remaining fingers, node, step) for one finger on gate `g`."""
        for i, d in enumerate(devs):
            if d[2] == g and left[i]:
                for a, b in ((d[1], d[3]), (d[3], d[1])):
                    if node is None or node == a:
                        yield left[:i] + (left[i] - 1,) + left[i + 1:], b, (a, b, d[4] // d[5])

    def added(node, step):
        """Diffusion nodes to route that `step` adds after `node`."""
        if not step:
            return 0
        return (step[1] not in rails) + (node is None and step[0] not in rails)

    @functools.lru_cache(maxsize=None)
    def best(k, nleft, nnode, pleft, pnode):
        """The least (columns, nodes, gates, NMOS steps, PMOS steps) that draws
        the remaining fingers, or None."""
        if not any(nleft) and not any(pleft):
            return (0, 0, (), (), ()) if gate_order is None or k == len(gate_order) else None
        if gate_order is not None and k == len(gate_order):
            return None
        found = None
        for g in gates if gate_order is None else (gate_order[k],):
            ns = [(nleft, nnode, ())] + list(moves(strips[0], nleft, nnode, g))
            ps = [(pleft, pnode, ())] + list(moves(strips[1], pleft, pnode, g))
            for (nl, nn, nstep), (pl, pn, pstep) in itertools.product(ns, ps):
                if not nstep and not pstep:
                    continue
                rest = best(k if gate_order is None else k + 1, nl, nn, pl, pn)
                if rest is None:
                    continue
                here = (rest[0] + 1, rest[1] + added(nnode, nstep) + added(pnode, pstep),
                        (g,) + rest[2], (nstep,) + rest[3], (pstep,) + rest[4])
                if found is None or here < found:
                    found = here
        return found

    left = [tuple(d[5] for d in devs) for devs in strips]
    drawn = best(0, left[0], None, left[1], None)
    if drawn is None:
        raise RouteError(f"no gate order gives unbroken chains in both strips of the stage on {gates}")

    def nodes(steps):
        used = [k for k, step in enumerate(steps) if step]
        nets = [None] * (len(steps) + 1)
        node = steps[used[0]][0]
        for k in range(used[0], used[-1] + 1):
            nets[k] = node
            node = steps[k][1] if steps[k] else node
        nets[used[-1] + 1] = node
        return nets

    _, _, cols, nsteps, psteps = drawn
    return (list(cols), nodes(nsteps), nodes(psteps),
            [step[2] if step else None for step in nsteps], [step[2] if step else None for step in psteps])


# The wire length one unit of path cost stands for.
PITCH_OF_COST = 70


def lines(required, widest, grid):
    """Grid line positions: every one of `required`, and between two of them
    evenly spaced lines (on the manufacturing `grid`) no more than `widest`
    apart. Lines only where something can be, so settings whose columns and pin
    grid share a small divisor do not cost a fine grid everywhere."""
    marks = sorted(set(required))
    out = marks[:1]
    for a, b in zip(marks, marks[1:]):
        parts = -(-(b - a) // widest)
        out += [a + (b - a) * k // parts // grid * grid for k in range(1, parts)] + [b]
    return out


class Grid:
    """Routing points (i, j) on the grid lines `xs` and `ys`. `halves` are the
    two shapes a net draws, as (half width, half height): the wire's square and
    the contact landing `landing` = (width, height)."""

    def __init__(self, xs, ys, mw, ms, landing):
        self.xs, self.ys, self.mw, self.ms = xs, ys, mw, ms
        self.halves = ((mw // 2, mw // 2), (landing[0] // 2, landing[1] // 2))

    def near(self, rect, half):
        """Points where a shape of half-sizes `half` is under the Metal1 space
        from `rect`."""
        x0, y0, x1, y1 = rect
        hx, hy = half
        rx, ry = hx + self.ms, hy + self.ms
        for i in range(bisect.bisect_left(self.xs, x0 - rx), bisect.bisect_right(self.xs, x1 + rx)):
            dx = max(x0 - self.xs[i] - hx, self.xs[i] - hx - x1, 0)
            if dx >= self.ms:
                continue
            for j in range(bisect.bisect_left(self.ys, y0 - ry), bisect.bisect_right(self.ys, y1 + ry)):
                dy = max(y0 - self.ys[j] - hy, self.ys[j] - hy - y1, 0)
                if dx * dx + dy * dy < self.ms * self.ms:
                    yield i, j

    def within(self, rect, half):
        """Points whose shape of half-sizes `half` lies inside `rect`."""
        x0, y0, x1, y1 = rect
        hx, hy = half
        for i in range(bisect.bisect_left(self.xs, x0 + hx), bisect.bisect_right(self.xs, x1 - hx)):
            for j in range(bisect.bisect_left(self.ys, y0 + hy), bisect.bisect_right(self.ys, y1 - hy)):
                yield i, j

    def shape(self, point, half):
        x, y = self.xs[point[0]], self.ys[point[1]]
        return (x - half[0], y - half[1], x + half[0], y + half[1])


def _span(grid, a, b):
    """The wire from point `a` to point `b` on one column or row."""
    ra, rb = grid.shape(a, grid.halves[0]), grid.shape(b, grid.halves[0])
    return (min(ra[0], rb[0]), min(ra[1], rb[1]), max(ra[2], rb[2]), max(ra[3], rb[3]))


def route(grid, nets, fixed, bare=()):
    """Route `nets` ({name: [terminal point lists]}) clear of each other and of
    `fixed` ([(net, Metal1 rect)]). `bare` names the (net, terminal index)
    pairs that take no landing. Returns {name: (wire rects, [chosen terminal
    points])}."""
    wide, high = len(grid.xs), len(grid.ys)
    size = wide * high

    def cell(p):
        return p[0] * high + p[1]

    def point(c):
        return divmod(c, high)

    hard = {}  # net -> per square size, the points other nets' fixed metal closes
    for name in nets:
        hard[name] = [bytearray(size), bytearray(size)]
        for owner, rect in fixed:
            if owner != name:
                for shut, half in zip(hard[name], grid.halves):
                    for p in grid.near(rect, half):
                        shut[cell(p)] = 1
    history, occupied, done = [0] * size, ([0] * size, [0] * size), {}
    steps = []  # point -> [(next point, whether the step is along x, its length in cost units)]
    for c in range(size):
        i, j = point(c)
        steps.append([(cell((i + di, j + dj)), di != 0,
                       (abs(grid.xs[i + di] - grid.xs[i]) + abs(grid.ys[j + dj] - grid.ys[j])) / PITCH_OF_COST)
                      for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1))
                      if 0 < i + di < wide - 1 and 0 <= j + dj < high])
    order = sorted(nets, key=lambda n: (-len(nets[n]), n))
    pressure = PRESSURE

    def price(name, c, size_):
        if hard[name][size_][c]:
            return None
        return (1 + history[c]) * (1 + pressure * occupied[size_][c]) - 1

    def connect(name):
        terminals = [[cell(p) for p in points] for points in nets[name]]
        shut, used = hard[name][0], occupied[0]
        tree, wires, chosen = set(), [], [None] * len(terminals)
        # Seed with the terminal of fewest points, then add the nearest others.
        first = min(range(len(terminals)), key=lambda k: (len(terminals[k]), k))
        starts = {c: price(name, c, 1) for c in terminals[first]}
        starts = {c: v for c, v in starts.items() if v is not None}
        left = {k for k in range(len(terminals)) if k != first}
        while left:
            goals = {}
            for k in sorted(left):
                for c in terminals[k]:
                    v = price(name, c, 1)
                    if v is not None:
                        goals.setdefault(c, (v, k))
            best, back, seen = [float("inf")] * size, [None] * size, bytearray(size)
            heap, tick = [], 0
            for c, v in sorted(starts.items()):
                best[c] = 0 if tree else v * 3
                tick += 1
                heap.append((best[c], tick, c, None, False))
            heapq.heapify(heap)
            found = None
            while heap:
                cost, _, here, prev, final = heapq.heappop(heap)
                if final:
                    found = here
                    break
                if seen[here]:
                    continue
                seen[here] = 1
                back[here] = prev
                if here in goals:
                    tick += 1
                    heapq.heappush(heap, (cost + goals[here][0] * 3, tick, here, prev, True))
                along = prev is not None and abs(prev - here) == high
                for q, sideways, length in steps[here]:
                    if seen[q] or shut[q]:
                        continue
                    total = cost + length + ((1 + history[q]) * (1 + pressure * used[q]) - 1) * 3 * length
                    if prev is not None and sideways != along:
                        total += 0.25  # a turn
                    if total < best[q]:
                        best[q] = total
                        tick += 1
                        heapq.heappush(heap, (total, tick, q, here, False))
            if found is None:
                raise RouteError(f"no Metal1 path for net {name}")
            k = goals[found][1]
            chosen[k] = point(found)
            left.discard(k)
            path = [found]
            while back[path[-1]] is not None and path[-1] not in tree:
                path.append(back[path[-1]])
            if chosen[first] is None:
                chosen[first] = point(path[-1])
            # One rectangle per straight run of the path.
            run = 0
            for n in range(1, len(path)):
                a = point(path[run])
                if n + 1 == len(path) or (point(path[n + 1])[0] != a[0] and point(path[n + 1])[1] != a[1]):
                    wires.append(_span(grid, a, point(path[n])))
                    run = n
            tree.update(path)
            starts = dict.fromkeys(tree, 0)
        return wires, chosen

    def shapes(name):
        """(rect, size) of what net `name` draws: size 0 a wire, 1 a landing."""
        wires, chosen = done[name]
        return [(r, 0) for r in wires] + [(grid.shape(p, grid.halves[1]), 1)
                                          for k, p in enumerate(chosen) if (name, k) not in bare]

    def mark(name, sign):
        # Every shape keeps other nets' squares of both sizes away.
        rects = [r for r, _ in shapes(name)]
        for counts, half in zip(occupied, grid.halves):
            for p in {p for rect in rects for p in grid.near(rect, half)}:
                counts[cell(p)] += sign

    for _ in range(MAX_ROUNDS):
        for name in order:
            if name in done:
                mark(name, -1)
            done[name] = connect(name)
            mark(name, 1)
        contested = {}
        for name in order:
            mine = shapes(name)
            mark(name, -1)
            for (x0, y0, x1, y1), size_ in mine:
                for p in grid.within((x0, y0, x1, y1), grid.halves[size_]):
                    if occupied[size_][cell(p)]:
                        contested.setdefault(p, []).append(name)
            mark(name, 1)
        if not contested:
            return done
        for p in contested:
            history[cell(p)] += 1
        pressure = min(pressure * GROWTH, CEILING)
    names = sorted({n for owners in contested.values() for n in owners})
    where = sorted(contested)[0]
    raise RouteError(f"nets {names} still within the Metal1 space after {MAX_ROUNDS} rounds, "
                     f"{len(contested)} points, first at ({grid.xs[where[0]]}, {grid.ys[where[1]]}) nm")
