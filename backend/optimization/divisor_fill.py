"""Find a packing at a discrete stock bound using aggregate integer patterns.

The master works on optimistic widths. Its only output is a proposal on the
original part codes. No conclusion follows from a failed solve or assignment.
"""

from collections import Counter
from fractions import Fraction
from time import monotonic
from typing import NamedTuple

from . import band_fill, critical_rows
from .exact_k_budget import Budget, Stop

MAX_GROUPS = 64
MAX_COLUMNS = 4096
MAX_DEPTH = 24


class _ModelLimit(Stop):
    """A smaller residual master can still run within the shared budget."""


class Target(NamedTuple):
    stock: int
    scale: int
    bars: int
    slack: int


def target(cp):
    """Choose the strongest of the strict integer roundings by exact ratio."""
    parts = cp["parts"]
    if not parts or cp["objectives"][0] != "stock_count":
        return None
    active = [(j, s) for j, s in enumerate(cp["stocks"]) if s["avail"] != 0]
    if len(active) != 1:
        return None
    j, stock = active[0]
    cap = stock["C"]
    if any(p["material"] != stock["material"] or p["w"] > cap for p in parts):
        return None
    lots = [(p["w"], p["d"]) for p in parts]
    volume = sum(w * n for w, n in lots)
    scale, total = 1, 0
    for q in range(1, 65):
        score = sum(((q + 1) * w - 1) // cap * n for w, n in lots)
        if score * scale > total * q:
            scale, total = q, score
    if total * cap <= volume * scale:
        return None
    bars = -(-total // scale)
    return Target(j, scale, bars, bars * scale - total)


def _groups(parts, cap, scale, span, remaining=None):
    # The canonical order is descending by width within one material. Never
    # merge across a price discontinuity, even for nearly identical lengths.
    groups, prices = [], []
    for i, part in enumerate(parts):
        if remaining is not None and not remaining[i]:
            continue
        width = part["w"]
        price = ((scale + 1) * width - 1) // cap
        if not groups or prices[-1] != price or parts[groups[-1][0]]["w"] - width > span:
            groups.append([])
            prices.append(price)
            if len(groups) > MAX_GROUPS:
                raise _ModelLimit("group_limit")
        groups[-1].append(i)
    return groups, prices


def _columns(low, prices, demand, cap, quota, goal, tick):
    """Enumerate only loads that could coexist with the target bar count."""
    counts = [0] * len(low)
    columns = []

    def visit(last, room, slots, units):
        tick()
        # A feasible bar can spend at most the entire order's unused units.
        if units <= goal.slack:
            if len(columns) >= MAX_COLUMNS:
                raise _ModelLimit("column_limit")
            columns.append(tuple(counts))
        if not slots or room < low[-1]:
            return
        for i in range(last, -1, -1):
            if low[i] > room or prices[i] > units:
                break
            if counts[i] < demand[i]:
                counts[i] += 1
                visit(i, room - low[i], slots - 1, units - prices[i])
                counts[i] -= 1

    visit(len(low) - 1, cap, min(MAX_DEPTH, quota), goal.scale)
    return columns


def _solve(rhs, matrix, costs, upper, budget):
    """Solve sparse equalities, then replay every equation in integer arithmetic."""
    import highspy

    if not matrix:
        return None
    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    h.setOptionValue("threads", 1)
    h.setOptionValue("random_seed", 0)
    h.setOptionValue("mip_rel_gap", 0.0)
    h.setOptionValue("mip_max_nodes", 2000)
    starts, indexes, values = [], [], []
    for column in matrix:
        budget.tick()
        starts.append(len(indexes))
        for i, n in column:
            indexes.append(i)
            values.append(n)
    m = len(matrix)
    ok = highspy.HighsStatus.kOk
    if (
        h.addRows(len(rhs), rhs, rhs, 0, [], [], []) != ok
        or h.addCols(m, costs, [0.0] * m, upper, len(values), starts, indexes, values) != ok
        or h.changeColsIntegrality(m, list(range(m)), [1] * m) != ok
    ):
        return None
    budget.tick()
    h.setOptionValue("time_limit", max(0.0, budget.end - monotonic()))
    h.run()
    solution = h.getSolution()
    if not solution.value_valid:
        return None
    repeats = [round(x) for x in solution.col_value]
    if len(repeats) != m or any(not 0 <= x <= u for x, u in zip(repeats, upper)):
        return None
    sums = [0] * len(rhs)
    for col, r in zip(matrix, repeats):
        if r:
            for i, n in col:
                sums[i] += n * r
    return repeats if sums == rhs else None


def _master(priorities, demand, bars, budget):
    """Meet all group counts, using the supplied preference only for ranking."""
    matrix, costs = [], []
    for column, cost in priorities.items():
        budget.tick()
        row = [(i, n) for i, n in enumerate(column) if n]
        costs.append(cost)
        matrix.append([*row, (len(demand), 1)])
    repeats = _solve([*demand, bars], matrix, costs, [bars] * len(matrix), budget)
    if not repeats:
        return None
    return [(col, r) for col, r in zip(priorities, repeats) if r]


def _large_partition(prices, goal):
    """Count price partitions without materializing their pattern vectors."""
    # Equal-price bands can have very different physical lengths. Keep the
    # length-aware master when price alone cannot distinguish those groups.
    if not prices[-1] or goal.slack or len(set(prices)) != len(prices):
        return False
    counts = [1] + [0] * goal.scale
    for price in prices:
        for k in range(price, goal.scale + 1):
            counts[k] += counts[k - price]
    return counts[-1] > MAX_COLUMNS


def _flow(prices, demand, goal, quota, budget, *, layered=False):
    """Use a price graph, adding the occupancy dimension on quota conflicts."""
    scale, n = goal.scale, len(prices)
    arcs, matrix = [], []

    def arc(start, end, i):
        arcs.append((start, end, i))
        col = [(i, 1), (n + start, 1)]
        if end != -1:
            col.append((n + end, -1))
        matrix.append(col)

    if layered:
        nodes = {(0, 0): 0}
        for step in range(quota):
            for start in range(scale):
                node = nodes.get((step, start))
                if node is None:
                    continue
                budget.tick()
                for i, price in enumerate(prices):
                    end = start + price
                    # Any feasible pattern can be sorted with decreasing
                    # prices. Bound both its prefix and its remaining slots.
                    if end > scale or start < step * price or scale - end > (quota - step - 1) * price:
                        continue
                    dest = nodes.setdefault((step + 1, end), len(nodes)) if end < scale else -1
                    arc(node, dest, i)
        size = len(nodes)
    else:
        size = scale
        for i, price in enumerate(prices):
            for start in range(scale - price + 1):
                if 0 < start < price:
                    continue
                end = start + price
                arc(start, end if end < scale else -1, i)
    rhs = [*demand, goal.bars] + [0] * (size - 1)
    flow = _solve(rhs, matrix, [0] * len(arcs), [goal.bars] * len(arcs), budget)
    if not flow:
        return None
    # Nodes are created in topological order. Index -1 is the common sink.
    pending = [[] for _ in range(size + 1)]
    pending[0].append(((), goal.bars))
    outgoing = [[] for _ in range(size)]
    for (start, end, i), count in zip(arcs, flow):
        if count:
            outgoing[start].append([end, i, count])
    for start, edges in enumerate(outgoing):
        pos = 0
        for path, count in sorted(pending[start], key=lambda row: -len(row[0])):
            while count:
                budget.tick()
                end, i, available = edges[pos]
                take = min(available, count)
                pending[end].append((path + (i,), take))
                edges[pos][2] -= take
                count -= take
                if take == available:
                    pos += 1
    batch = Counter()
    for path, count in pending[-1]:
        if len(path) > quota:
            if layered:
                return None
            return _flow(prices, demand, goal, quota, budget, layered=True)
        batch[tuple(path.count(i) for i in range(n))] += count
    return list(batch.items())


def _end_targets(goal, prices, low, usable, threshold):
    """Spend the unit deficit where a reusable end can meet the threshold.

    Unlimited class minima guide the split only. Actual inventory is shared
    across the resulting targets in the integer model below.
    """
    q = goal.scale
    if not threshold:
        return Counter({q - 1: goal.slack})
    load = [0]
    for t in range(1, q):
        load.append(min((w + load[t - u] for u, w in zip(prices, low) if u <= t), default=usable + 1))
    best = [(0, ())]
    for t in range(1, goal.slack + 1):
        options = [best[-1]]
        for j in range(1, t + 1):
            gain = usable - load[q - j]
            if gain >= threshold:
                value, targets = best[t - j]
                options.append((value + gain, targets + (q - j,)))
        best.append(max(options))
    targets = Counter(best[-1][1])
    left = goal.slack - sum((q - u) * n for u, n in targets.items())
    if left:
        targets[q - left] += 1
    return targets


def _reserve(cp, goal, quota, remaining, budget):
    """Choose the shortest lots jointly across the selected unit totals."""
    parts, stock = cp["parts"], cp["stocks"][goal.stock]
    cap = stock["C"]
    pools = {}
    for i, p in enumerate(parts):
        budget.tick()
        if not remaining[i]:
            continue
        price = ((goal.scale + 1) * p["w"] - 1) // cap
        if 0 < price < goal.scale:
            pools.setdefault(price, []).append(i)
    if not pools:
        return None
    prices = sorted(pools, reverse=True)
    groups = [pools[u] for u in prices]
    low = [parts[g[-1]]["w"] for g in groups]
    demand = [sum(remaining[i] for i in g) for g in groups]
    targets = _end_targets(goal, prices, low, stock["W"], cp["rules"]["rmin"])
    if goal.scale > MAX_DEPTH:
        quota = min(quota, -(-sum(remaining) // goal.bars) + 2)
    shapes, matrix, rhs = [], [], [0] * len(groups)
    for target, count in targets.items():
        selected = _columns(low, prices, demand, cap, quota, Target(goal.stock, target, count, 0), budget.tick)
        if not selected or len(selected) + len(shapes) > MAX_COLUMNS:
            return None
        for shape in selected:
            matrix.append([(i, n) for i, n in enumerate(shape) if n] + [(len(rhs), 1)])
        rhs.append(count)
        shapes.extend(selected)
    # Per-class usage in the chosen shapes equals the number of original
    # pieces withdrawn. Price these withdrawals by their true padded loads.
    costs = [0] * len(shapes)
    upper = [sum(targets.values())] * len(shapes)
    for k, ids in enumerate(groups):
        need = sum(n * (target // prices[k]) for target, n in targets.items())
        if not need:
            continue
        for i in reversed(ids):
            take = min(need, remaining[i])
            matrix.append([(k, -1)])
            costs.append(parts[i]["w"])
            upper.append(take)
            need -= take
            if not need:
                break
    values = _solve(rhs, matrix, costs, upper, budget)
    if values is None:
        return None

    # Always take the shortest available originals, even for an interrupted MIP.
    reserved = []
    for shape, repetitions in zip(shapes, values):
        for _ in range(repetitions):
            budget.tick()
            row = Counter()
            for ids, count in zip(groups, shape):
                while count:
                    i = ids[-1]
                    take = min(count, remaining[i])
                    row[i] += take
                    count -= take
                    remaining[i] -= take
                    if not remaining[i]:
                        ids.pop()
            if sum(parts[i]["w"] * n for i, n in row.items()) > cap:
                return None
            reserved.append(tuple(sorted(row.items())))
    return reserved


def _pack(cp, goal, quota, remaining, reserved, budget):
    parts, cap = cp["parts"], cp["stocks"][goal.stock]["C"]
    if not goal.bars:
        return band_fill.assign_lots(cp, goal.stock, [], [], [], budget.tick, reserved=reserved)
    previous = None
    # Start with one group per unit value. Refine by physical width
    # when sorting the original lots cannot repair the optimistic load.
    for divisor in (1, 128, 512, 1024):
        budget.tick()
        groups, prices = _groups(parts, cap, goal.scale, cap // divisor, remaining)
        if groups == previous:
            continue
        previous = groups
        low = [parts[g[-1]]["w"] for g in groups]
        high = [parts[g[0]]["w"] for g in groups]
        demand = [sum(remaining[i] for i in g) for g in groups]
        if _large_partition(prices, goal):
            batch = _flow(prices, demand, goal, quota, budget)
        else:
            columns = _columns(low, prices, demand, cap, quota, goal, budget.tick)
            costs = {shape: max(0, sum(w * n for w, n in zip(high, shape)) - cap) for shape in columns}
            batch = _master(costs, demand, goal.bars, budget)
        if not batch:
            continue
        averages = [Fraction(sum(parts[i]["w"] * remaining[i] for i in g), n) for g, n in zip(groups, demand)]
        plan = band_fill.assign_lots(cp, goal.stock, groups, batch, averages, budget.tick, reserved=reserved)
        if plan is not None:
            return plan
    return None


def _attempt(cp, goal, quota, demand, fixed, budget):
    try:
        return _pack(cp, goal, quota, demand, fixed, budget)
    except _ModelLimit:
        return None


def _reserve_ends(cp, goal, quota, demand, budget):
    if 0 < goal.slack < goal.bars:
        remaining = demand.copy()
        try:
            rows = _reserve(cp, goal, quota, remaining, budget)
        except _ModelLimit:
            return None
        if rows:
            return goal._replace(bars=goal.bars - len(rows), slack=0), remaining, Counter(rows)
    return None


def _alternative_ends(cp, goal, quota, demand, first, budget):
    """Release a scarce unit class and re-optimize the short rows jointly.

    Limit one class to one fewer withdrawal. This is a proposal only. Restore
    the withheld pieces before constructing the rest of the order.
    """
    parts = cp["parts"]
    cap = cp["stocks"][goal.stock]["C"]
    by_price = {}
    withdrawn = {}
    for i, p in enumerate(parts):
        price = ((goal.scale + 1) * p["w"] - 1) // cap
        by_price.setdefault(price, []).append(i)
        if demand[i] > first[i]:
            withdrawn.setdefault(price, i)

    choices = []
    for price, longest in withdrawn.items():
        budget.tick()
        allowed = demand.copy()
        for i in by_price[price]:
            allowed[i] -= first[i]
        allowed[longest] -= 1
        result = _reserve_ends(cp, goal, quota, allowed, budget)
        if result:
            rest, remaining, rows = result
            counts = [r + d - a for r, d, a in zip(remaining, demand, allowed)]
            load = sum((d - n) * p["w"] for p, d, n in zip(parts, demand, counts))
            choices.append((load, rest, counts, rows))
    for _, rest, counts, rows in sorted(choices, key=lambda x: x[0]):
        yield rest, counts, rows


def _coordinated(cp, goal, quota, demand, fixed, budget):
    """Reallocate partners globally when locally valid rows strand the remainder."""
    if goal.slack or not goal.bars:
        return None
    parts, cap = cp["parts"], cp["stocks"][goal.stock]["C"]
    # A restricted first pass around mean occupancy keeps tiny parts from
    # dominating enumeration. This is a search preference, never a quota proof.
    depth = min(quota, -(-sum(demand) // goal.bars) + 1)
    try:
        groups, prices = _groups(parts, cap, goal.scale, cap // 128, demand)
        low = [parts[g[-1]]["w"] for g in groups]
        high = [parts[g[0]]["w"] for g in groups]
        counts = [sum(demand[i] for i in g) for g in groups]
        columns = _columns(low, prices, counts, cap, depth, goal, budget.tick)
    except _ModelLimit:
        return None
    costs, pivots = critical_rows.priorities(columns, prices, low, high, cap, goal.scale, budget.tick)
    if not pivots:
        return None
    batch = _master(costs, counts, goal.bars, budget)
    if not batch:
        return None
    result = critical_rows.assign(parts, groups, demand, batch, pivots, cap, budget)
    if result is None:
        return None
    groups, remaining, tail, tight = result
    averages = [
        Fraction(sum(parts[i]["w"] * remaining[i] for i in g), sum(remaining[i] for i in g)) for g in groups
    ]
    return band_fill.assign_lots(cp, goal.stock, groups, tail, averages, budget.tick, reserved=fixed + tight)


def _constrained(cp, goal, quota, demand, fixed, budget):
    cap = cp["stocks"][goal.stock]["C"]
    splits = critical_rows.splits(cp["parts"], cap, goal, quota, demand, budget)
    tried_joint = False
    for rest, remaining, tight in splits:
        partial = _reserve_ends(cp, rest, quota, remaining, budget)
        if partial:
            rest, remaining, rows = partial
            tight.update(rows)
        plan = _attempt(cp, rest, quota, remaining, fixed + tight, budget)
        if plan is not None:
            return plan
        if not tried_joint:
            tried_joint = True
            plan = _coordinated(cp, goal, quota, demand, fixed, budget)
            if plan is not None:
                return plan
    if not tried_joint and critical_rows.has_anchors(cp["parts"], cap, goal.scale, demand):
        return _coordinated(cp, goal, quota, demand, fixed, budget)
    return None


def propose(cp, goal, end):
    """Refine intervals after failed assignment, preserving original demand."""
    stock = cp["stocks"][goal.stock]
    if stock["avail"] is not None and stock["avail"] < goal.bars:
        return None
    quota = cp["constraints"].get("max_pieces_per_pattern", MAX_DEPTH)
    budget = Budget(end, 600_000)
    demand = [p["d"] for p in cp["parts"]]
    try:
        # Reserve the best reusable ends first. If those lots are essential
        # to feasibility, let constrained full rows take priority instead.
        ends = _reserve_ends(cp, goal, quota, demand, budget)
        if ends:
            rest, remaining, rows = ends
            plan = _constrained(cp, rest, quota, remaining, rows, budget)
            if plan is not None:
                return plan
            if critical_rows.has_anchors(cp["parts"], stock["C"], goal.scale, remaining):
                for alt, counts, fixed in _alternative_ends(cp, goal, quota, demand, remaining, budget):
                    plan = _constrained(cp, alt, quota, counts, fixed, budget)
                    if plan is not None:
                        return plan
            plan = _attempt(cp, rest, quota, remaining, rows, budget)
            if plan is not None:
                return plan
        plan = _constrained(cp, goal, quota, demand, Counter(), budget)
        if plan is not None:
            return plan
        return _attempt(cp, goal, quota, demand, Counter(), budget)
    except (Stop, ValueError, MemoryError):
        return None
