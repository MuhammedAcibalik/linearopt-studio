"""Sparse full-bar proposals for saturated, high-multiplicity demand.

A bundle contains distinct codes with the same outstanding demand. Two
bundles of equal load are interchangeable on a bar. Transport equal totals
across complementary loads without expanding any repetitions. This is a
restricted primal search. Failure has no proof authority.
"""
from collections import defaultdict
from itertools import combinations
from math import comb, gcd
from time import monotonic

from . import sparse_plan
from .exact_k_budget import Budget, Stop

MAX_SUBSETS = 100_000
MAX_WORK = 600_000
MAX_BUNDLE = 6


def _bundles(parts, remaining, capacity, size, tick):
    groups = defaultdict(list)
    for i in sorted(remaining):
        groups[parts[i]["d"]].append(i)
    for demand, ids in groups.items():
        if comb(len(ids), size) > MAX_SUBSETS:
            continue
        for subset in combinations(ids, size):
            tick()
            load = sum(parts[i]["w"] for i in subset)
            if load <= capacity:
                yield load, demand, subset


def _matches(parts, remaining, capacity, slots, width, tick):
    """Join two pairs of disjoint equal-load bundles on total multiplicity."""
    by_load = defaultdict(list)
    stored = 0
    for size in range(2, width + 1):
        for load, demand, ids in _bundles(parts, remaining, capacity, size, tick):
            if load < capacity:
                by_load[load, size].append((demand, ids))
                stored += 1
                if stored > MAX_SUBSETS:
                    raise Stop("storage_limit")
    pending = defaultdict(list)
    for (load, size), options in by_load.items():
        for (a, x), (b, y) in combinations(options, 2):
            tick()
            if not remaining.issuperset(x + y) or not set(x).isdisjoint(y):
                continue
            for c, u, v in pending.get((capacity - load, a + b), ()):
                tick()
                if size + len(u) > slots or not remaining.issuperset(u + v) or not set(x + y).isdisjoint(u + v):
                    continue
                # North-west corner of a 2x2 transportation table. Its row
                # sums are a,b and column sums c,a+b-c, with at most 3 arcs.
                yield ((x + u, min(a, c)), (x + v, max(0, a - c)),
                       (y + u, max(0, c - a)), (y + v, min(b, a + b - c)))
                break
            else:
                pending[load, a + b].append((a, x, y))
                stored += 1
                if stored > MAX_SUBSETS:
                    raise Stop("storage_limit")


def _partition(parts, ids, capacity, slots, tick):
    """Try an exact cover of one repetition class. All matches stay private.

    Split a sorted subset at its middle index. The order test removes both
    overlaps and duplicate splits. Grow the index one cardinality at a time.
    """
    if len(ids) > 128:
        return None
    bars = sum(parts[i]["w"] for i in ids) // capacity
    if not 1 <= bars <= len(ids) <= bars * slots:
        return None
    if bars == 1:
        return [tuple(ids)]
    weights = [parts[i]["w"] for i in ids]
    reach = min(slots, len(ids) - bars + 1, MAX_BUNDLE + 2)
    available = (1 << len(ids)) - 1
    offers = [[] for _ in ids]
    entries = 0

    def cover(left, count):
        tick()
        if not left:
            return [] if not count else None
        if not count or left.bit_count() > count * reach:
            return None
        pos = min((i for i in range(len(ids)) if left >> i & 1), key=lambda i: len(offers[i]))
        for mask in offers[pos]:
            tick()
            if mask & left == mask:
                tail = cover(left ^ mask, count - 1)
                if tail is not None:
                    tail.append(tuple(ids[i] for i in range(len(ids)) if mask >> i & 1))
                    return tail
        return None

    # Prefer the average cardinality, then allow mixed loads. This is a
    # heuristic order, never a restriction on the canonical feasible set.
    for size in sorted(range(1, reach + 1), key=lambda j: abs(j * bars - len(ids))):
        half = size // 2
        if comb(len(ids), half) + entries > MAX_SUBSETS:
            continue
        index = defaultdict(list)
        for subset in combinations(range(len(ids)), half):
            tick()
            load = sum(weights[i] for i in subset)
            if load < capacity:
                index[capacity - load].append(subset)
        held = comb(len(ids), half)
        for suffix in combinations(range(len(ids)), size - half):
            tick()
            for prefix in index.get(sum(weights[i] for i in suffix), ()):
                tick()
                if prefix and prefix[-1] >= suffix[0]:
                    continue
                if held + entries + size > MAX_SUBSETS:
                    raise Stop("storage_limit")
                mask = sum(1 << i for i in prefix + suffix)
                for i in prefix + suffix:
                    offers[i].append(mask)
                entries += size
        del index
        if all(offers):
            found = cover(available, bars)
            if found:
                return found
    return None


def propose(cp, deadline, is_cancelled, stats, *, partition=False):
    """Return only complete decoded plans. The Hub still verifies geometry."""
    parts = cp["parts"]
    if len(cp["stocks"]) != 1 or not parts or cp["objectives"][0] != "stock_count":
        return None
    stock = cp["stocks"][0]
    capacity = stock["C"]
    pieces = sum(p["d"] for p in parts)
    slots = min(cp["constraints"].get("max_pieces_per_pattern", pieces),
                capacity // min(p["w"] for p in parts))
    bars, slack = divmod(sum(p["d"] * p["w"] for p in parts), capacity)
    if (slack or bars * slots < pieces or (stock["avail"] is not None and stock["avail"] < bars)
            or any(p["material"] != stock["material"] for p in parts)
            or capacity % gcd(*(p["w"] for p in parts))):
        return None
    budget = Budget(deadline, MAX_WORK)
    remaining = set(range(len(parts)))
    rows = []
    stats.update(stop="incomplete", joins=0, slots=slots, bars=bars)

    def tick():
        budget.tick()
        if budget.work % 128 == 0 and is_cancelled():
            raise Stop("cancelled")

    def take(ids, repetitions):
        if repetitions:
            rows.append((0, tuple((i, 1) for i in sorted(ids)), repetitions))
            remaining.difference_update(ids)

    try:
        if is_cancelled():
            raise Stop("cancelled")
        if partition:
            classes = defaultdict(list)
            for i, part in enumerate(parts):
                tick()
                classes[part["d"]].append(i)
            if all(sum(parts[i]["w"] for i in ids) % capacity == 0 for ids in classes.values()):
                stats["route"] = "class_partition"
                for demand, ids in sorted(classes.items(), key=lambda item: len(item[1])):
                    found = _partition(parts, ids, capacity, slots, tick)
                    if found:
                        for subset in found:
                            take(subset, demand)
        for size in range(1, min(MAX_BUNDLE, slots) + 1):
            tick()
            for load, demand, ids in _bundles(parts, remaining, capacity, size, tick):
                if load == capacity and remaining.issuperset(ids):
                    take(ids, demand)
            if remaining and 2 <= size <= min(4, slots - 2):
                for match in _matches(parts, remaining, capacity, slots, size, tick):
                    for ids, repetitions in match:
                        take(ids, repetitions)
                    stats["joins"] += 1
            if not remaining:
                plan = sparse_plan.decode(cp, sparse_plan.payload(cp, rows))
                if monotonic() >= deadline or is_cancelled():
                    raise Stop("interrupted")
                stats["stop"] = "complete"
                return plan
    except (Stop, MemoryError, ValueError) as exc:
        stats["stop"] = str(exc) if isinstance(exc, Stop) else "resource_or_admission"
    finally:
        stats.update(work=budget.work, remaining=len(remaining), rows=len(rows))
    return None
