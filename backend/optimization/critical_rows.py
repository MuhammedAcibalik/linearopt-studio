"""Recover exact-width rows when aggregate classes hide tight combinations.

On a saturated bar the positive residues (q+1)*width - units*capacity
sum to at most capacity. At most one can exceed half the capacity. Give
these items first access to short partners, then re-solve the remainder.
Failure here never proves infeasibility.
"""

from collections import Counter
from fractions import Fraction


def has_anchors(parts, cap, scale, demand):
    return any(n and 2 * (((scale + 1) * p["w"] - 1) % cap + 1) > cap for p, n in zip(parts, demand))


def priorities(columns, prices, low, high, cap, scale, tick):
    """Find anchor classes that cannot rely on arbitrary partners in this master.

    A whole class is an anchor only if even its shortest member exceeds
    half the residue allowance. A saturated column contains at most one.
    """
    exposed = {i for i, u in enumerate(prices) if 2 * ((scale + 1) * low[i] - u * cap) > cap}
    for shape in columns:
        tick()
        if sum(n * w for n, w in zip(shape, high)) <= cap:
            exposed.difference_update(i for i, n in enumerate(shape) if n)
            if not exposed:
                return {}, {}

    costs, pivots = {}, {}
    for shape in columns:
        tick()
        pivot = next((i for i in exposed if shape[i]), None)
        if pivot is None:
            costs[shape] = max(0, sum(n * w for n, w in zip(shape, high)) - cap)
            continue
        load = sum(n * w for n, w in zip(shape, low))
        if load - low[pivot] + high[pivot] > cap:
            continue
        # The number of affected bars is fixed by demand. Favor the most
        # spare room on those bars while coordinating ALL group counts.
        costs[shape] = load - scale * cap // (scale + 1)
        pivots[shape] = pivot
    return costs, pivots


def assign(parts, groups, demand, batch, pivots, cap, budget):
    """Assign only exposed anchors, preserving the master solution's other slots."""
    pending = {s: r for s, r in batch if s in pivots}
    # Consume the longest pivot and shortest partners from the same end
    # of their lists. Every pivot slot belongs to a pending row.
    exposed = set(pivots.values())
    pools = [ids[::-1] if i in exposed else ids.copy() for i, ids in enumerate(groups)]
    remaining = demand.copy()
    fixed = Counter()

    def margin(shape):
        load = sum(n * parts[pools[i][-1]]["w"] for i, n in enumerate(shape) if n)
        return cap - load

    while pending:
        budget.tick(len(pending))
        shape = min(pending, key=margin)
        # Consume repeated lots together. Cross a lot boundary one row
        # at a time, so the per-code multiplicities stay integral.
        copies = min(remaining[pools[i][-1]] // n for i, n in enumerate(shape) if n)
        repeat = max(1, min(pending[shape], copies))
        row = Counter()
        for i, count in enumerate(shape):
            pool = pools[i]
            left = count * repeat
            while left:
                k = pool[-1]
                take = min(remaining[k], left)
                row[k] += take // repeat
                remaining[k] -= take
                left -= take
                if not remaining[k]:
                    pool.pop()
        if sum(parts[i]["w"] * n for i, n in row.items()) > cap:
            return None
        fixed[tuple(sorted(row.items()))] += repeat
        pending[shape] -= repeat
        if not pending[shape]:
            del pending[shape]
    live = [i for i, pool in enumerate(pools) if pool]
    tail = [(tuple(s[i] for i in live), r) for s, r in batch if s not in pivots]
    return [pools[i] for i in live], remaining, tail, fixed


def _anchors(parts, scale, cap, demand, budget):
    pools, anchors, residues = {}, [], [0] * len(parts)
    for i, p in enumerate(parts):
        budget.tick()
        if not demand[i]:
            continue
        w = p["w"]
        price = ((scale + 1) * w - 1) // cap
        pools.setdefault(price, []).append(i)
        residues[i] = (scale + 1) * w - price * cap
        if 2 * residues[i] > cap:
            anchors.append((i, price))
    # Order by spare length after the lightest relaxed completion. This
    # prioritizes a part with few compatible partners over a longer easy one.
    # Pools are visited from highest to lowest price. For each transition
    # precompute an optimistic completion using only the lower prices that
    # will still be available. Depletion can only increase these minima.
    least = [0] + [cap + 1] * scale
    suffix = {}
    for u in sorted(pools):
        if not u:
            continue
        suffix[u] = least.copy()
        cost = residues[pools[u][-1]]
        for t in range(u, scale + 1):
            least[t] = min(least[t], least[t - u] + cost)
    ranked = sorted((cap - residues[i] - least[scale - u], i, u) for i, u in anchors)
    return pools, residues, suffix, ranked


def _partners(residues, pools, suffix, remaining, target, room, slots, budget, *, conserve=False, by_count=False):
    """Bounded knapsack over the real lots. Solve for each unit total first,
    retaining the occupancy dimension only if the best path breaks the quota.
    """
    by_count = by_count or conserve
    best = {(0, 0): (0, ())}
    for price, ids in pools.items():
        if not 0 < price <= target:
            continue
        # For any k items of one price, the k shortest minimize the load.
        # Work on the prefix of at most target // price, regardless of order size.
        need = min(slots, target // price)
        prefix = [0]
        picks = []
        while ids and not remaining[ids[-1]]:
            ids.pop()
        for i in reversed(ids):
            budget.tick()
            if residues[i] + prefix[-1] > room:
                break
            for _ in range(min(need, remaining[i], (room - prefix[-1]) // residues[i])):
                picks.append(i)
                prefix.append(prefix[-1] + residues[i])
                need -= 1
            if not need:
                break
        if not picks:
            continue
        completion = suffix[price]
        previous = best
        best = {key: val for key, val in previous.items() if val[0] + completion[target - key[0]] <= room}
        for (units, count), (load, row) in previous.items():
            limit = min(len(picks), slots - count, (target - units) // price)
            if not limit:
                continue
            budget.tick(limit)
            for k in range(1, limit + 1):
                weight = load + prefix[k]
                if weight > room:
                    break
                if weight + completion[target - units - k * price] > room:
                    continue
                key = units + k * price, count + k if by_count else 0
                if key not in best or best[key][0] > weight:
                    best[key] = weight, row + tuple(picks[:k])
    choices = (val for (u, _), val in best.items() if u == target)
    if conserve:
        found = min(choices, default=None, key=lambda item: (len(item[1]), item[0]))
    else:
        found = min(choices, default=None)
    if found is None:
        return None
    if len(found[1]) > slots:
        return _partners(residues, pools, suffix, remaining, target, room, slots, budget, by_count=True)
    return found[1]


def splits(parts, cap, goal, quota, demand, budget):
    """Try all constrained rows, then reopen the less constrained tail."""
    pools, residues, suffix, anchors = _anchors(parts, goal.scale, cap, demand, budget)
    if not anchors:
        return
    # A fixed pivot order can exhaust a class required by a later bar.
    # Restart with fewer partners and favor tight, long completions. The
    # second priority squares spare residue per unit and divides by the
    # number of units left. It is a ranking only, never a bound.
    alternate = sorted(anchors, key=lambda a: Fraction((cap - residues[a[1]]) ** 2, max(1, goal.scale - a[2]) ** 3))
    fallbacks = []
    for conserve, order in ((False, anchors), (True, alternate)):
        complete, fallback = _place(pools, residues, suffix, order, cap, goal, quota, demand, budget, conserve)
        if complete:
            yield complete
        if fallback:
            fallbacks.append(fallback)
        if complete:
            break
    yield from fallbacks


def _place(pools, residues, suffix, anchors, cap, goal, quota, demand, budget, conserve):
    pools = {u: ids.copy() for u, ids in pools.items()}
    # Save a second starting point at the largest change in spare length.
    # A greedy completion can leave the residual master short of a price
    # or unable to respect a per-bar quota. Reopen those choices together.
    gap, split = max(((anchors[i][0] - anchors[i - 1][0], i) for i in range(1, len(anchors))), default=(0, 0))
    fallback = None
    remaining = demand.copy()
    bars = goal.bars
    fixed = Counter()
    for offset, (_, pivot, price) in enumerate(anchors):
        if gap and offset == split:
            fallback = goal._replace(bars=bars), remaining.copy(), fixed.copy()
        while remaining[pivot]:
            budget.tick()
            if not bars:
                return None, fallback
            remaining[pivot] -= 1
            tail = _partners(
                residues,
                pools,
                suffix,
                remaining,
                goal.scale - price,
                cap - residues[pivot],
                quota - 1,
                budget,
                conserve=conserve,
            )
            if tail is None:
                return None, fallback
            row = Counter((pivot, *tail))
            remaining[pivot] += 1
            repeats = min(bars, min(remaining[i] // n for i, n in row.items()))
            if not repeats:
                return None, fallback
            for i, n in row.items():
                remaining[i] -= repeats * n
            fixed[tuple(sorted(row.items()))] += repeats
            bars -= repeats
    if fixed and (bars or not (goal.slack or any(remaining))):
        return (goal._replace(bars=bars), remaining, fixed), fallback
    return None, fallback
