"""Find a packing at a discrete stock bound using aggregate integer patterns.

The master works on optimistic widths. Its only output is a proposal on the
original part codes. No conclusion follows from a failed solve or assignment.
"""

from collections import Counter
from fractions import Fraction
from time import monotonic
from typing import NamedTuple

from . import band_fill
from .exact_k_budget import Budget, Stop

MAX_GROUPS = 64
MAX_COLUMNS = 4096
MAX_DEPTH = 24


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


def _groups(parts, cap, scale, span):
    # The canonical order is descending by width within one material. Never
    # merge across a price discontinuity, even for nearly identical lengths.
    groups, prices = [], []
    for i, part in enumerate(parts):
        width = part["w"]
        price = ((scale + 1) * width - 1) // cap
        if not groups or prices[-1] != price or parts[groups[-1][0]]["w"] - width > span:
            groups.append([])
            prices.append(price)
            if len(groups) > MAX_GROUPS:
                raise Stop("group_limit")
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
                raise Stop("column_limit")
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


def _solve(rhs, matrix, costs, bars, budget):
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
        or h.addCols(m, costs, [0.0] * m, [bars] * m, len(values), starts, indexes, values) != ok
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
    if len(repeats) != m or min(repeats) < 0 or max(repeats) > bars:
        return None
    sums = [0] * len(rhs)
    for col, r in zip(matrix, repeats):
        if r:
            for i, n in col:
                sums[i] += n * r
    return repeats if sums == rhs else None


def _master(columns, demand, high, cap, bars, budget):
    """Prefer patterns that fit even if every slot receives its longest part."""
    matrix, costs = [], []
    for column in columns:
        budget.tick()
        row = [(i, n) for i, n in enumerate(column) if n]
        costs.append(max(0, sum(high[i] * n for i, n in row) - cap))
        matrix.append([*row, (len(demand), 1)])
    repeats = _solve([*demand, bars], matrix, costs, bars, budget)
    if not repeats:
        return None
    return [(col, r) for col, r in zip(columns, repeats) if r]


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


def _flow(prices, demand, goal, quota, budget):
    """Saturated orders can use one node per consumed unit instead of all patterns."""
    scale, n = goal.scale, len(prices)
    arcs, matrix = [], []
    for i, price in enumerate(prices):
        for start in range(scale - price + 1):
            # Every path can place its largest item first.
            if 0 < start < price:
                continue
            end = start + price
            arcs.append((start, end, i))
            col = [(i, 1), (n + start, 1)]
            if end < scale:
                col.append((n + end, -1))
            matrix.append(col)
    rhs = [*demand, goal.bars] + [0] * (scale - 1)
    flow = _solve(rhs, matrix, [0] * len(arcs), goal.bars, budget)
    if not flow:
        return None
    # Merge paths at equal prices. Give longer prefixes the largest remaining
    # pieces first to keep the number of pieces per bar small.
    pending = [[] for _ in range(scale + 1)]
    pending[0].append(((), goal.bars))
    outgoing = [[] for _ in range(scale)]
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
    for path, count in pending[scale]:
        if len(path) > quota:
            return None
        batch[tuple(path.count(i) for i in range(n))] += count
    return list(batch.items())


def propose(cp, goal, end):
    """Refine intervals after failed assignment, preserving original demand."""
    stock = cp["stocks"][goal.stock]
    if stock["avail"] is not None and stock["avail"] < goal.bars:
        return None
    parts, cap = cp["parts"], stock["C"]
    quota = cp["constraints"].get("max_pieces_per_pattern", MAX_DEPTH)
    budget = Budget(end, 600_000)
    previous = None
    try:
        # Start with one group per unit value. Refine by physical width
        # when sorting the original lots cannot repair the optimistic load.
        for divisor in (1, 128, 512, 1024):
            budget.tick()
            groups, prices = _groups(parts, cap, goal.scale, cap // divisor)
            if groups == previous:
                continue
            previous = groups
            low = [parts[g[-1]]["w"] for g in groups]
            high = [parts[g[0]]["w"] for g in groups]
            demand = [sum(parts[i]["d"] for i in g) for g in groups]
            if _large_partition(prices, goal):
                batch = _flow(prices, demand, goal, quota, budget)
            else:
                columns = _columns(low, prices, demand, cap, quota, goal, budget.tick)
                batch = _master(columns, demand, high, cap, goal.bars, budget)
            if not batch:
                continue
            averages = [Fraction(sum(parts[i]["w"] * parts[i]["d"] for i in g), n) for g, n in zip(groups, demand)]
            plan = band_fill.assign_lots(cp, goal.stock, groups, batch, averages, budget.tick)
            if plan is not None:
                return plan
    except (Stop, ValueError, MemoryError):
        return None
    return None
