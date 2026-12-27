"""Sparse high-multiplicity construction using groups of nearby widths.

Search a small set of aggregate patterns, then assign the actual part codes.
No group representative or search outcome is evidence of physical feasibility
or optimality. The Hub independently checks both the plan and the unit scale.
"""
from collections import Counter
from fractions import Fraction
from itertools import combinations, combinations_with_replacement, pairwise
from math import comb

from . import sparse_plan
from .exact_k_budget import Budget, Stop

MAX_GROUPS = 8
MAX_SLOTS = 8
MAX_SHAPES = 4096
MAX_WORK = 600_000


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _bands(parts, cap):
    # A split is a search heuristic only. Unavailable shapes can never
    # exclude a real column from the independent proof reader.
    widths = [p["w"] for p in parts]
    gaps = sorted(x - y for x, y in pairwise(widths))
    threshold = max(cap // 1024, 16 * gaps[len(gaps) // 2] if gaps else 0)
    groups = [[]]
    for i, w in enumerate(widths):
        if i and widths[i - 1] - w > threshold:
            groups.append([])
        groups[-1].append(i)
    return groups


def _profiles(cp, tick):
    stocks = [j for j, s in enumerate(cp["stocks"]) if s["avail"] != 0]
    parts = cp["parts"]
    if len(stocks) != 1 or not parts or cp["objectives"][0] != "stock_count":
        return None
    j = stocks[0]
    stock = cp["stocks"][j]
    cap = stock["C"]
    if any(p["material"] != stock["material"] or p["w"] > cap for p in parts):
        return None
    slots = cap // parts[-1]["w"]
    if slots > MAX_SLOTS:
        return None
    groups = _bands(parts, cap)
    size = len(groups)
    if size > MAX_GROUPS or comb(size + slots, slots) > MAX_SHAPES:
        return None
    low = [parts[g[-1]]["w"] for g in groups]
    high = [parts[g[0]]["w"] for g in groups]
    demand = [sum(parts[i]["d"] for i in g) for g in groups]
    shapes = []
    for count in range(1, slots + 1):
        for row in combinations_with_replacement(range(size), count):
            tick()
            load = sum(low[i] for i in row)
            if load <= cap:
                shapes.append((tuple(row.count(i) for i in range(size)), load))

    # A tight integer weighting identifies which shapes can participate
    # in a solution on the count lower bound. Prefer a high minimum load.
    best = None
    for scale in range(1, 65):
        units = [(scale * w + cap // 2) // cap for w in low]
        if not all(units) or units != [(scale * w + cap // 2) // cap for w in high]:
            continue
        bars, remainder = divmod(_dot(units, demand), scale)
        if remainder or (best and bars < best[0][0]):
            continue
        tight = []
        for shape, load in shapes:
            tick()
            price = _dot(units, shape)
            if price > scale:
                break
            if price == scale:
                tight.append((shape, load))
        else:
            if tight:
                score = bars, min(load for _, load in tight)
                if not best or score > best[0]:
                    best = score, scale, tight
    if not best:
        return None
    (bars, _), scale, tight = best
    limit = cp["constraints"].get("max_pieces_per_pattern", slots)
    return j, groups, demand, bars, scale, [s for s, _ in tight if sum(s) <= limit]


def _multiplicities(columns, demand, tick):
    """Solve a small full-column-rank system over the rationals."""
    a = [[Fraction(s[i]) for s in columns] + [Fraction(n)] for i, n in enumerate(demand)]
    for j in range(len(columns)):
        tick(len(a) * len(columns))
        pivot = next((k for k in range(j, len(a)) if a[k][j]), None)
        if pivot is None:
            return None
        a[pivot], a[j] = a[j], a[pivot]
        a[j] = [x / a[j][j] for x in a[j]]
        for k, row in enumerate(a):
            if k != j and row[j]:
                a[k] = [x - row[j] * y for x, y in zip(row, a[j])]
    if any(row[-1] for row in a[len(columns):]):
        return None
    values = [row[-1] for row in a[:len(columns)]]
    if all(v.denominator == 1 and v > 0 for v in values):
        return [int(v) for v in values]
    return None


def assign_lots(cp, j, groups, batch, averages, tick, *, reserved=()):
    """Pair the longest lots with the shortest other loads, splitting only at lot ends.

    For two slots of a group, opposite sorting minimizes the larger combined
    load. Successive sweeps can repair overloads created by another group.
    Work scales with distinct rows, independent of physical multiplicities.
    """
    parts = cp["parts"]
    cap = cp["stocks"][j]["C"]
    width = len(parts)
    weights = [p["w"] for p in parts] + [round(x) for x in averages]
    group_of = [-1] * width + list(range(len(groups)))
    fixed = Counter(reserved)
    available = [p["d"] for p in parts]
    for pairs, repeat in fixed.items():
        tick()
        for i, n in pairs:
            available[i] -= n * repeat
            if available[i] < 0:
                raise Stop("reserved_lot")
    lots = []
    for g, ids in enumerate(groups):
        for i in ids:
            group_of[i] = g
        lots.append(Counter({i: available[i] for i in ids}))
    if any(n and group_of[i] < 0 for i, n in enumerate(available)):
        raise Stop("unassigned_lot")
    rows = [(tuple(width + g for g, n in enumerate(shape) for _ in range(n)), repeat)
            for shape, repeat in batch]
    for _ in range(4):
        for g, pool in enumerate(lots):
            for rank in range(max(s[g] for s, _ in batch)):
                order, other = [], []
                for row, repeat in rows:
                    tick()
                    indices = [k for k, i in enumerate(row) if group_of[i] == g]
                    if len(indices) <= rank:
                        other.append((row, repeat))
                        continue
                    k = indices[rank]
                    item = row[k]
                    order.append((sum(weights[i] for i in row) - weights[item], k, row, repeat))
                    if item < width:
                        pool[item] += repeat
                ids = sorted((i for i in pool if pool[i]), reverse=True)
                for _, k, row, repeat in sorted(order):
                    while repeat:
                        tick()
                        if not ids:
                            raise Stop("incomplete_lot")
                        i = ids[-1]
                        take = min(repeat, pool[i])
                        other.append((row[:k] + (i,) + row[k + 1:], take))
                        pool[i] -= take
                        repeat -= take
                        if not pool[i]:
                            ids.pop()
                rows = other
        if all(sum(weights[i] for i in row) <= cap for row, _ in rows):
            merged = fixed.copy()
            for row, repeat in rows:
                tick()
                merged[tuple(sorted(Counter(row).items()))] += repeat
            return sparse_plan.decode(cp, sparse_plan.payload(
                cp, [(j, pairs, repeat) for pairs, repeat in merged.items()]))
    return None


def propose(cp, deadline, cancelled, stats, incumbent_count=None):
    """Return a candidate, retaining the proposed scale even on a search stop."""
    budget = Budget(deadline, MAX_WORK)

    def tick(work=1):
        budget.tick(work)
        if budget.work % 256 < work and cancelled():
            raise Stop("cancelled")

    try:
        if cancelled():
            raise Stop("cancelled")
        profile = _profiles(cp, tick)
        if not profile:
            stats["stop"] = "no_tight_profile"
            return None
        j, groups, demand, bars, scale, shapes = profile
        stats.update(scale=scale, groups=len(groups), shapes=len(shapes), target=bars)
        if incumbent_count is not None and incumbent_count <= bars:
            stats["stop"] = "incumbent_at_target"
            return None
        available = cp["stocks"][j]["avail"]
        if available is not None and available < bars:
            stats["stop"] = "purchase_limit"
            return None
        parts = cp["parts"]
        volumes = [sum(parts[i]["d"] * parts[i]["w"] for i in g) for g in groups]
        averages = [Fraction(v, d) for v, d in zip(volumes, demand)]
        mean = Fraction(sum(volumes), bars)
        shapes.sort(key=lambda s: (abs(_dot(s, averages) - mean), s))
        # Grow a restricted basis in increasing order of load deviation.
        for k, last in enumerate(shapes):
            for size in range(min(k, len(groups) - 1), -1, -1):
                for subset in combinations(shapes[:k], size):
                    tick()
                    columns = (*subset, last)
                    if not all(map(any, zip(*columns))):
                        continue
                    counts = _multiplicities(columns, demand, tick)
                    if counts is None or sum(counts) != bars:
                        continue
                    batch = sorted(zip(columns, counts))
                    plan = assign_lots(cp, j, groups, batch, averages, tick)
                    tick()
                    if plan is not None and not cancelled():
                        stats.update(stop="complete", rows=len(plan.rows))
                        return plan
        stats["stop"] = "no_assignment"
    except (Stop, MemoryError, ValueError) as exc:
        stats["stop"] = str(exc) if isinstance(exc, Stop) else "resource_or_admission"
    finally:
        stats["work"] = budget.work
    return None
