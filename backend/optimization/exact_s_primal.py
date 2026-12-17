"""Indexed, multiplicity-aware form of the legacy utilization heuristic."""
from collections import Counter, defaultdict
from time import monotonic

from . import exact_plan_guard as guard

DEFAULT_WORK = 12_000_000


def construct(cp, deadline=None, *, clock=None, work_limit=DEFAULT_WORK, stats=None, sparse=False):
    """Return the same complete plan as legacy when neither budget cuts it off.

    Ratios are exact and positive capacities permit cross multiplication. Pattern
    contents depend on material and capacity; identities and quotas do not merge.
    """
    clock = monotonic if clock is None else clock
    parts, stocks = cp["parts"], cp["stocks"]
    demand = [p["d"] for p in parts]
    available = [s["avail"] for s in stocks]
    part_ids, stock_ids = defaultdict(list), defaultdict(list)
    for i, p in enumerate(parts):
        part_ids[p["material"]].append(i)
    for j, s in enumerate(stocks):
        if available[j] != 0:
            stock_ids[s["material"]].append(j)
    widths = [p["w"] for p in parts]
    priority = sorted(range(len(parts)), key=lambda i: (-parts[i]["l"], i))
    max_pieces = cp["constraints"].get("max_pieces_per_pattern", 10**18)
    rows = Counter()
    work = len(parts) + len(stocks)
    clock_reads = decisions = first_pos = 0

    def check():
        nonlocal clock_reads
        if work > work_limit:
            return "work_limit"
        if deadline is not None:
            clock_reads += 1
            if clock() >= deadline:
                return "deadline"
        return None

    def finish(reason, plan=None):
        if stats is not None:
            stats.update(stop=reason, work=work, clock_reads=clock_reads, decisions=decisions)
        return plan

    while True:
        stop = check()
        if stop:
            return finish(stop)
        while first_pos < len(priority) and not demand[priority[first_pos]]:
            first_pos += 1
        if first_pos == len(priority):
            break
        first = priority[first_pos]
        material = parts[first]["material"]
        ids = part_ids[material]
        by_capacity = {}
        best = None
        for j in stock_ids[material]:
            work += 1
            stop = check()
            if stop:
                return finish(stop)
            s = stocks[j]
            capacity = s["C"]
            tie = (s["cost"], j)
            if available[j] == 0 or widths[first] > capacity:
                continue
            if best and best[0] == best[1] and tie >= best[2]:
                continue
            if capacity not in by_capacity:
                work += len(ids)
                stop = check()
                if stop:
                    return finish(stop)
                left, slots = capacity, max_pieces
                count = min(demand[first], left // widths[first], slots)
                fill = [(first, count)]
                left -= count * widths[first]
                slots -= count
                for i in ids:
                    if not left or not slots:
                        break
                    if i == first or not demand[i]:
                        continue
                    count = min(demand[i], left // widths[i], slots)
                    if count:
                        fill.append((i, count))
                        left -= count * widths[i]
                        slots -= count
                by_capacity[capacity] = capacity-left, tuple(fill)
            load, fill = by_capacity[capacity]
            if best is None:
                best = load, capacity, tie, fill
            else:
                left, right = load * best[1], best[0] * capacity
                if left > right or (left == right and tie < best[2]):
                    best = load, capacity, tie, fill
        if best is None:
            return finish("insufficient_constructive_supply")
        _, _, (_, stock), fill = best
        repetitions = min(demand[i] // count for i, count in fill)
        if available[stock] is not None:
            repetitions = min(repetitions, available[stock])
            available[stock] -= repetitions
        for i, count in fill:
            demand[i] -= count * repetitions
        rows[stock, tuple(sorted(fill))] += repetitions
        decisions += 1
        if len(rows) > guard.MAX_ROWS or len(rows) * len(parts) > guard.MAX_DENSE_CELLS:
            return finish("publication_admission")
    if sparse:
        from . import sparse_plan

        # Use the same work charge and the same stock/code identity. Do
        # not expand each nonzero pattern to a full row just to publish it.
        work += len(rows) * len(parts)
        stop = check()
        if stop:
            return finish(stop)
        try:
            result = sparse_plan.decode(cp, sparse_plan.payload(
                cp, [(s, pairs, repeat) for (s, pairs), repeat in rows.items()]))
        except ValueError:
            return finish("publication_admission")
        stop = check()
        return finish(stop) if stop else finish("complete", result)
    rows_dense = []
    for (stock, fill), repetitions in rows.items():
        work += len(parts)
        stop = check()
        if stop:
            return finish(stop)
        counts = [0] * len(parts)
        for i, count in fill:
            counts[i] = count
        rows_dense.append((stock, tuple(counts), repetitions))
    stop = check()
    return finish(stop) if stop else finish("complete", rows_dense)


def unit_cost_candidate(cp, deadline, *, sparse=False):
    """One existing, deterministic unit-cost pass to seed a short job."""
    from . import exact_adaptive, exact_resilient
    from .exact_k_budget import Budget, Stop

    budget = Budget(deadline, 1_200_000)
    rows = Counter()
    try:
        for parts, stocks in exact_adaptive.groups(cp):
            budget.tick(len(parts) * (1 + len(stocks)))
            stats = {}
            proposal = exact_resilient.construct(cp, parts, stocks, 1, deadline, stats)
            if proposal is None:
                return None
            budget.tick(stats.get("pattern_decisions", 0) * len(parts))
            rows.update(proposal)
            if len(rows) > guard.MAX_ROWS or len(rows) * len(cp["parts"]) > guard.MAX_DENSE_CELLS:
                return None
        if sparse:
            from . import sparse_plan

            budget.tick(len(rows))
            payload = sparse_plan.payload(cp, [(j, counts, repeat) for (j, counts), repeat in rows.items()])
            try:
                return sparse_plan.decode(cp, payload)
            except ValueError:
                return None
        budget.tick(len(rows) * len(cp["parts"]))
        return exact_adaptive._dense(rows, len(cp["parts"]), deadline)
    except (Stop, exact_resilient.mult.SearchStop, guard.PlanStop, MemoryError):
        return None


def repair_neighborhood(cp, checked, budget):
    """Try removing one bar on a small stock-count face of an incumbent."""
    from itertools import combinations_with_replacement

    from . import exact_k_conflicts as conflicts

    parts, stocks = cp["parts"], cp["stocks"]
    width = len(parts)
    if cp["objectives"][0] != "stock_count" or width > 24 or len(stocks) > 12 or len(checked.plan) > 16:
        return None, "domain"
    groups = defaultdict(list)
    for row, (j, counts, q) in enumerate(checked.plan):
        budget.tick(width)
        load = sum(c * p["w"] for c, p in zip(counts, parts))
        groups[stocks[j]["material"]].append((stocks[j]["C"] - load, row))
    ranked = [sorted(g, key=lambda v: (-v[0], v[1]))[:4] for g in groups.values() if len(g) >= 2]
    if not ranked:
        return None, "no_group"
    group = max(ranked, key=lambda g: sum(waste for waste, _ in g))
    selected = {row for _, row in group}
    bars = len(selected) - 1
    residual = [0] * width
    supply = [s["avail"] for s in stocks]
    fixed = []
    material = None
    pool = set()
    for row, (stock, counts, q) in enumerate(checked.plan):
        keep = q - (row in selected)
        if keep:
            fixed.append((stock, counts, keep))
            if supply[stock] is not None:
                supply[stock] -= keep
        if row in selected:
            material = stocks[stock]["material"]
            pool.add((stock, counts))
            for i, c in enumerate(counts):
                residual[i] += c
    offers = [j for j,s in enumerate(stocks) if s["material"] == material and supply[j] != 0]
    if not offers or sum(q * p["w"] for p,q in zip(parts,residual)) > bars * max(stocks[j]["C"] for j in offers):
        return None, "capacity"
    ids = [i for i, demand in enumerate(residual) if demand]
    if len(ids) > 10 or sum(residual) > 32:
        return None, "residual_size"
    max_pieces = min(3, cp["constraints"].get("max_pieces_per_pattern", 3))
    for count in range(1, max_pieces + 1):
        for combination in combinations_with_replacement(ids, count):
            budget.tick(len(offers) + count)
            items = Counter(combination)
            if any(c > residual[i] for i,c in items.items()):
                continue
            load = sum(c * parts[i]["w"] for i,c in items.items())
            eligible = [j for j in offers if load <= stocks[j]["C"]]
            if not eligible:
                continue
            vector = tuple(items.get(i, 0) for i in range(width))
            pool.update((j, vector) for j in eligible)
            if len(pool) > 256:
                return None, "pool_size"
    plan, info = conflicts.reconstruct(cp, residual, supply, pool, bars, budget)
    return (fixed + plan if plan else None), info["status"]
