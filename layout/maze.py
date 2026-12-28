"""Maze-routed cell plan (issue #496), for a cell the pattern plans of
gen_layouts.py cannot draw on one Metal1 layer.

Opt-in per cell with the config key `stage_order`; every other cell is drawn as
before. The devices are grouped into static CMOS stages (connected over their
diffusion, rails excluded). Each stage is one unbroken diffusion chain in both
strips with one gate order, one finger per device. `stage_order` lists the
stages by output net, left to right; a trailing `!` mirrors that stage. The
stages part by one gate pitch in both strips' diffusion, except that the
implants and the n-well run the whole row.

All signal routing is Metal1, over the channel and over the diffusion. A net's
terminals are its diffusion nodes (a contact anywhere the diffusion encloses
one), its gate columns (a poly pad and contact anywhere in the channel) and,
for a pin, a routing-grid point for the label. A series node with no other
terminal gets no contact. The router is a negotiated-congestion search on a
uniform grid: nets first overlap at a price, the price of a contested point
rises each round, until no two nets are within the Metal1 space. It is
deterministic: the same arithmetic in the same order every run, sorted
iteration, and a counter as the heap tie-break.
"""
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


def _chains(devs, order):
    """Node-net lists of the unbroken chains through `devs` taken in the gate
    order `order`."""
    by_gate = {d[2]: d for d in devs}
    found = []

    def extend(nets, k):
        if k == len(order):
            found.append(nets)
            return
        d = by_gate[order[k]]
        for a, b in ((d[1], d[3]), (d[3], d[1])):
            if not nets or nets[-1] == a:
                extend((nets or [a]) + [b], k + 1)

    extend([], 0)
    return found


def stage_columns(n, p, rails, gate_order=None):
    """(gate nets, NMOS node nets, PMOS node nets) of one stage: the gate order
    and orientations in which both strips are one chain, preferring the fewest
    diffusion nodes to route."""
    gates = sorted(d[2] for d in n)
    if sorted(d[2] for d in p) != gates or len(set(gates)) != len(gates) or any(d[5] != 1 for d in n + p):
        raise RouteError("a stage needs one single-finger NMOS and PMOS device per gate net")

    def cost(cols):
        nodes = [x for strip in cols[1:] for x in strip if x not in rails]
        return (len(nodes), cols)

    orders = itertools.permutations(gates)
    if gate_order is not None:
        if sorted(gate_order) != gates:
            raise RouteError(f"gate order {gate_order} is not one of the stage on {gates}")
        orders = [tuple(gate_order)]
    found = [(list(order), a, b) for order in orders
             for a in _chains(n, order) for b in _chains(p, order)]
    if not found:
        raise RouteError(f"no gate order gives unbroken chains in both strips of the stage on {gates}")
    return min(found, key=cost)


class Grid:
    """Routing points (column, row) on a uniform `step`. `halves` are the two
    squares a net draws: a wire and a contact landing."""

    def __init__(self, step, width, y0, y1, mw, ms, landing):
        self.step, self.mw, self.ms, self.landing = step, mw, ms, landing
        self.i1 = width // step
        self.j0, self.j1 = -(-y0 // step), y1 // step
        self.halves = (mw // 2, landing // 2)

    def near(self, rect, half):
        """Points where a square of half-size `half` is under the Metal1 space
        from `rect`."""
        x0, y0, x1, y1 = rect
        s, reach = self.step, half + self.ms
        for i in range(max(0, (x0 - reach) // s), min(self.i1, (x1 + reach) // s + 1) + 1):
            dx = max(x0 - i * s - half, i * s - half - x1, 0)
            if dx >= self.ms:
                continue
            for j in range(max(self.j0, (y0 - reach) // s), min(self.j1, (y1 + reach) // s + 1) + 1):
                dy = max(y0 - j * s - half, j * s - half - y1, 0)
                if dx * dx + dy * dy < self.ms * self.ms:
                    yield i, j

    def square(self, point, half):
        x, y = point[0] * self.step, point[1] * self.step
        return (x - half, y - half, x + half, y + half)


def _span(grid, a, b):
    """The wire from point `a` to point `b` on one column or row."""
    ra, rb = grid.square(a, grid.mw // 2), grid.square(b, grid.mw // 2)
    return (min(ra[0], rb[0]), min(ra[1], rb[1]), max(ra[2], rb[2]), max(ra[3], rb[3]))


def route(grid, nets, fixed, bare=()):
    """Route `nets` ({name: [terminal point lists]}) clear of each other and of
    `fixed` ([(net, Metal1 rect)]). `bare` names the (net, terminal index)
    pairs that take no landing. Returns {name: (wire rects, [chosen terminal
    points])}."""
    high = grid.j1 - grid.j0 + 1
    size = (grid.i1 + 1) * high

    def cell(p):
        return p[0] * high + p[1] - grid.j0

    def point(c):
        return c // high, c % high + grid.j0

    hard = {}  # net -> per square size, the points other nets' fixed metal closes
    for name in nets:
        hard[name] = [bytearray(size), bytearray(size)]
        for owner, rect in fixed:
            if owner != name:
                for shut, half in zip(hard[name], grid.halves):
                    for p in grid.near(rect, half):
                        shut[cell(p)] = 1
    history, occupied, done = [0] * size, ([0] * size, [0] * size), {}
    steps = []  # point -> [(next point, whether the step is along x)]
    for c in range(size):
        i, j = point(c)
        steps.append([(cell((i + di, j + dj)), di != 0) for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1))
                      if 0 < i + di < grid.i1 and grid.j0 <= j + dj <= grid.j1])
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
                for q, sideways in steps[here]:
                    if seen[q] or shut[q]:
                        continue
                    total = cost + 1 + ((1 + history[q]) * (1 + pressure * used[q]) - 1) * 3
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
        return [(r, 0) for r in wires] + [(grid.square(p, grid.landing // 2), 1)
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
                half = grid.halves[size_]
                for i in range((x0 + half) // grid.step, (x1 - half) // grid.step + 1):
                    for j in range((y0 + half) // grid.step, (y1 - half) // grid.step + 1):
                        if occupied[size_][cell((i, j))]:
                            contested.setdefault((i, j), []).append(name)
            mark(name, 1)
        if not contested:
            return done
        for p in contested:
            history[cell(p)] += 1
        pressure = min(pressure * GROWTH, CEILING)
    names = sorted({n for owners in contested.values() for n in owners})
    where = sorted(contested)[0]
    raise RouteError(f"nets {names} still within the Metal1 space after {MAX_ROUNDS} rounds, "
                     f"{len(contested)} points, first at ({where[0] * grid.step}, {where[1] * grid.step}) nm")
