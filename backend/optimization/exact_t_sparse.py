"""Lossless physical class projection and repeat-aware lift for wide plans."""
from collections import Counter
from heapq import heapify, heappop, heappush

from . import exact_engine, exact_plan_guard, sparse_plan
from .exact_k_budget import Budget, Stop

MIN_PART_TYPES = 600
MAX_CLASSES = 64
MAX_WORK = 350_000


def project(cp, *, min_part_types=MIN_PART_TYPES):
    """Return private grouped demand. Stock identity and quotas stay intact."""
    if len(cp["parts"]) < min_part_types or "distinct_patterns" in cp["objectives"]:
        return None
    groups = {}
    for i, part in enumerate(cp["parts"]):
        groups.setdefault((part["material"], part["w"]), []).append(i)
        if len(groups) > MAX_CLASSES:
            return None
    members = tuple(groups.values())
    parts = [{**cp["parts"][ids[0]], "d": sum(cp["parts"][i]["d"] for i in ids)} for ids in members]
    reduced = {name: value for name, value in cp.items() if name != "hash"}
    return {**reduced, "parts": parts}, members


def _assign(pending, count, budget):
    """Reserve at most one live code per slot, then fill any spare slots."""
    offers = []
    for _ in range(count):
        budget.tick()
        if not pending:
            break
        left, index = heappop(pending)
        offers.append([-left, index, 1])
    spare = count - len(offers)
    for offer in offers:
        extra = min(spare, offer[0] - 1)
        offer[2] += extra
        spare -= extra
        if not spare:
            break
    return None if spare else offers


def lift(cp, reduced_plan, members, budget):
    """Restore exactly the source codes without expanding repeated bars."""
    heaps = [[(-cp["parts"][i]["d"], i) for i in ids] for ids in members]
    for pending in heaps:
        heapify(pending)
    rows = Counter()
    supply = [stock["avail"] for stock in cp["stocks"]]
    segments = 0
    for stock, counts, repeats in reduced_plan:
        budget.tick(len(members))
        if (type(stock) is not int or not 0 <= stock < len(supply) or type(repeats) is not int or repeats <= 0
                or len(counts) != len(members) or any(type(c) is not int or c < 0 for c in counts)):
            return None
        if supply[stock] is not None:
            if repeats > supply[stock]:
                return None
            supply[stock] -= repeats
        active = [(i, count) for i, count in enumerate(counts) if count]
        pieces = sum(count for _, count in active)
        row_segments = 2 * pieces + 6
        if not pieces or row_segments > exact_plan_guard.MAX_ROW_SEGMENTS:
            return None
        while repeats:
            taken = []
            batch = repeats
            for i, count in active:
                offers = _assign(heaps[i], count, budget)
                if offers is None:
                    return None
                batch = min(batch, min(left // coefficient for left, _, coefficient in offers))
                taken.append((i, offers))
            pairs = []
            for i, offers in taken:
                for left, index, coefficient in offers:
                    remaining = left - coefficient * batch
                    if remaining:
                        heappush(heaps[i], (-remaining, index))
                    pairs.append((index, coefficient))
            signature = stock, tuple(sorted(pairs))
            if signature not in rows:
                segments += row_segments
                if (segments > sparse_plan.MAX_HUB_SEGMENTS
                        or len(rows) >= exact_plan_guard.MAX_ROWS
                        or (len(rows) + 1) * len(cp["parts"]) > exact_plan_guard.MAX_DENSE_CELLS):
                    return None
            rows[signature] += batch
            repeats -= batch
    if any(heaps):
        return None
    normalized = [(stock, pairs, repeats) for (stock, pairs), repeats in rows.items()]
    budget.tick(len(normalized))
    result = sparse_plan.decode(cp, sparse_plan.payload(cp, normalized))
    budget.tick(len(normalized))
    return result


def construct(cp, deadline):
    reduced = project(cp)
    if reduced is None:
        return None
    grouped, members = reduced
    try:
        budget = Budget(deadline, MAX_WORK)
        budget.tick(len(cp["parts"]) + len(cp["stocks"]))
        plan = exact_engine.construct(grouped, deadline=deadline)
        if plan is not None:
            return lift(cp, plan, members, budget)
    except (Stop, MemoryError, ValueError):
        return None
    return None
