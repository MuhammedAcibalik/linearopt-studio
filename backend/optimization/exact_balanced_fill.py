"""Sparse bar proposals for high-multiplicity demand.

A bundle contains distinct codes with the same outstanding demand. Two
bundles of equal load are interchangeable on a bar. Transport equal totals
across complementary loads without expanding any repetitions. This is a
restricted primal search. Failure has no proof authority.
"""
from bisect import bisect_left, bisect_right, insort
from collections import Counter, defaultdict
from hashlib import sha256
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


def _reachable_rows(weights, capacity, slack, reach, tick):
    """Enumerate distinct-code rows once, pruning by reachable suffix loads.

    A class using b bars leaves b*C-sum(w) slack in total. No single row
    can have more slack. With zero slack a suffix bit test is exact.
    Bound the temporary bit index separately from stored row incidences.
    """
    n = len(weights)
    suffix = [0] * (n + 1)
    possible = []
    if not slack:
        width = capacity // 8 + 1
        if (n + 3) * width > 64 * MAX_SUBSETS:
            raise Stop("storage_limit")
        possible = [None] * (n + 1)
        bits, keep = 1, (1 << (capacity + 1)) - 1
    for i in reversed(range(n)):
        tick()
        suffix[i] = suffix[i + 1] + weights[i]
        if possible:
            if weights[i] <= capacity:
                bits |= (bits << weights[i]) & keep
            possible[i] = bits.to_bytes(width, "little")

    def extend(i, left, mask, count):
        tick()
        if i == n or count == reach or left < weights[-1] or left > slack + suffix[i]:
            return
        if possible and not possible[i][left >> 3] & (1 << (left & 7)):
            return
        if weights[i] <= left:
            added = mask | (1 << i)
            if left - weights[i] <= slack:
                yield added
            yield from extend(i + 1, left - weights[i], added, count + 1)
        yield from extend(i + 1, left, mask, count)

    yield from extend(0, capacity, 0, 0)


def _live_cover(ids, weights, offers, bars, reach, tick):
    """Fail first on live rows. Reorder ties on bounded restarts, retaining one global budget."""
    from random import Random

    rng = Random(0)
    incidence = [0] * len(ids)
    rows = []
    for i, choices in enumerate(offers):
        for mask in choices:
            tick()
            if mask & -mask != 1 << i:
                continue
            index = 1 << len(rows)
            bits, prior = mask, 0
            while bits:
                bit = bits & -bits
                pos = bit.bit_length() - 1
                incidence[pos] |= index
                if pos and weights[pos - 1] == weights[pos]:
                    prior |= bit >> 1
                bits ^= bit
            rows.append((mask, prior & ~mask))

    def visit(left, live, count):
        nonlocal nodes
        nodes += 1
        if not count:
            return [] if not left else None
        if not count <= left.bit_count() <= count * reach:
            return None
        pending = left
        degree = len(rows) + 1
        while pending:
            tick()
            bit = pending & -pending
            active = live & incidence[bit.bit_length() - 1]
            if not active:
                return None
            if active.bit_count() < degree:
                choices, degree = active, active.bit_count()
            pending ^= bit
        options = []
        while choices:
            tick()
            row = choices & -choices
            choices ^= row
            mask, prior = rows[row.bit_length() - 1]
            # Equal-width codes are interchangeable only inside this repetition class.
            if not prior & left:
                options.append(mask)
        rng.shuffle(options)
        for mask in options:
            bits, remaining = mask, live
            while bits:
                bit = bits & -bits
                remaining &= ~incidence[bit.bit_length() - 1]
                bits ^= bit
            tail = visit(left ^ mask, remaining, count - 1)
            if tail is not None:
                tail.append(tuple(ids[i] for i in range(len(ids)) if mask >> i & 1))
                return tail
            if nodes >= cutoff:
                break
        return None

    for cutoff in (128, 128, 256, 256, 512, 512, 1024, 1024, MAX_WORK):
        nodes = 0
        result = visit((1 << len(ids)) - 1, (1 << len(rows)) - 1, bars)
        if result or nodes < cutoff:
            return result
    return None


def _fixed_suffixes(weights, half, size, capacity, tick):
    """Exclude only impossible joins, retaining combinations() order.

    For suffix starting at i, a disjoint earlier prefix weighs between
    sum(weights[i-half:i]) and sum(weights[:half]). Exact fill bounds
    the last suffix weight on both sides. Equal code widths stay distinct.
    """
    n = len(weights)
    negative = [-w for w in weights]
    largest = sum(weights[:half])
    smallest = [0] * half + [sum(weights[i-half:i]) for i in range(half, n)]
    for stem in combinations(range(half, n - 1), size - half - 1):
        tick()
        total = sum(map(weights.__getitem__, stem))
        lo = bisect_left(negative, total + smallest[stem[0]] - capacity, stem[-1] + 1)
        hi = bisect_right(negative, total + largest - capacity, lo)
        for j in range(lo, hi):
            if j > lo:
                tick()
            yield (*stem, j), total + weights[j]


def _partition(parts, ids, capacity, slots, tick, *, target=None, stats=None, fixed=False, live=False,
               bounded_join=False):
    """Try an exact cover of one repetition class. All matches stay private.

    Split a sorted subset at its middle index. The order test removes both
    overlaps and duplicate splits. Grow the index one cardinality at a time.
    """
    if len(ids) > 128:
        return None
    total = sum(parts[i]["w"] for i in ids)
    bars = target or total // capacity
    if not 1 <= bars <= len(ids) <= bars * slots:
        return None
    if bars == 1:
        return [tuple(ids)] if total <= capacity else None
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

    if target is not None:
        for mask in _reachable_rows(weights, capacity, bars * capacity - total, reach, tick):
            bits = mask
            entries += mask.bit_count()
            if entries > MAX_SUBSETS:
                raise Stop("storage_limit")
            while bits:
                bit = bits & -bits
                offers[bit.bit_length() - 1].append(mask)
                bits ^= bit
        stats["index_peak"] = max(stats.get("index_peak", 0), entries)
        if not all(offers):
            return None
        if live and bars * capacity == total and entries >= 4 * len(ids):
            stats["live_classes"] = stats.get("live_classes", 0) + 1
            return _live_cover(ids, weights, offers, bars, reach, tick)
        return cover(available, bars)

    # Prefer the average cardinality, then allow mixed loads. This is a
    # heuristic order, never a restriction on the canonical feasible set.
    # With all slots occupied the cardinality is forced. The split order
    # leaves at least 'half' indices before every admissible suffix.
    sizes = [slots] if fixed else sorted(range(1, reach + 1), key=lambda j: abs(j * bars - len(ids)))
    weight = weights.__getitem__
    for size in sizes:
        half = size // 2
        if comb(len(ids), half) + entries > MAX_SUBSETS:
            continue
        index = defaultdict(list)
        for subset in combinations(range(len(ids) - size + half if fixed else len(ids)), half):
            tick()
            load = sum(map(weight, subset))
            if load < capacity:
                index[capacity - load].append(subset)
        held = comb(len(ids), half)
        bounded = (bounded_join and fixed and size - half >= 2
                   and all(a >= b for a, b in zip(weights, weights[1:])))
        if bounded:
            suffixes = _fixed_suffixes(weights, half, size, capacity, tick)
        else:
            suffixes = ((s, sum(map(weight, s))) for s in
                        combinations(range(half if fixed else 0, len(ids)), size - half))
        for suffix, load in suffixes:
            if not bounded:
                tick()
            for prefix in index.get(load, ()):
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
            # A dense join can leave very few choices after the first rows.
            # Recompute the least-supported code on the remaining incidence
            # matrix, rather than branching on its original degree.
            if live and entries >= 4 * len(ids):
                found = _live_cover(ids, weights, offers, bars, reach, tick)
            else:
                found = cover(available, bars)
            if found:
                return found
    return None


def _stream(parts, ids, capacity, slots, bars, tick):
    """Anchor the largest unassigned code. Never build the near-fill incidence table."""
    reach = min(slots, MAX_BUNDLE + 2)

    def cover(left, count, volume):
        tick()
        if not count <= len(left) <= count * reach or volume > capacity * count:
            return None
        if count == 1:
            return [left]
        slack = capacity * count - volume
        required = max(1, len(left) - (count - 1) * reach)

        def extend(start, room, row):
            tick()
            if room <= slack and len(row) >= required:
                tail = cover(tuple(i for i in left if i not in row), count - 1, volume - capacity + room)
                if tail is not None:
                    return [row, *tail]
            if len(row) < reach:
                for pos in range(start, len(left)):
                    tick()
                    i = left[pos]
                    w = parts[i]["w"]
                    if w * (reach - len(row)) < room - slack:
                        break
                    if w <= room:
                        result = extend(pos + 1, room - w, row + (i,))
                        if result:
                            return result
            return None

        return extend(1, capacity - parts[left[0]]["w"], left[:1])

    return cover(tuple(ids), bars, sum(parts[i]["w"] for i in ids))


def _residual(cp, rows):
    """Validate X and subtract it in original code space. No proof crosses this boundary."""
    plan = sparse_plan.decode(cp, sparse_plan.payload(cp, rows))
    demand = [p["d"] for p in cp["parts"]]
    quota = [s["avail"] for s in cp["stocks"]]
    for j, pairs, repetitions in plan.rows:
        if quota[j] is not None:
            quota[j] -= repetitions
            if quota[j] < 0:
                raise ValueError("class_quota")
        for i, count in pairs:
            demand[i] -= repetitions * count
            if demand[i] < 0:
                raise ValueError("class_demand")
    return plan, demand, quota


def _repeat_rows(parts, ids, capacity, max_pieces, tick):
    """Pack outstanding quantities without making one object per physical bar.

    Start with the longest item, reserving space for a completion of the
    target cardinality. If that fails, fill what fits. Temporary removals
    enforce actual demand even when a code occurs several times on one bar.
    """
    active = sorted((parts[i]["w"], i) for i in ids)
    left = {i: parts[i]["d"] for i in ids}
    while active:
        tick()
        weight, _ = active[-1]
        if weight > capacity:
            raise Stop("oversize")
        slots = min(max_pieces, 1 + (capacity - weight) // active[0][0])
        counts = Counter()
        free = capacity
        for pos in range(slots):
            tick()
            if not active:
                break
            limit = free if not pos else free - (slots - pos - 1) * active[0][0]
            end = bisect_right(active, (limit, len(parts)))
            if not end:
                end = bisect_right(active, (free, len(parts)))
            if not end:
                break
            weight, i = active[end - 1]
            counts[i] += 1
            free -= weight
            if counts[i] == left[i]:
                active.pop(end - 1)
        repeat = min(left[i] // count for i, count in counts.items())
        for i, count in counts.items():
            width = parts[i]["w"]
            if left[i] > count:
                active.pop(bisect_left(active, (width, i)))
            left[i] -= count * repeat
            if left[i]:
                insort(active, (width, i))
        yield tuple(sorted(counts.items())), repeat


def complementary(cp, deadline, is_cancelled, stats):
    """Propose a sparse count-first plan. The Hub alone admits a verified win.

    Equal-demand codes can be partitioned once and repeated together.
    For b rows an equal padded load is sum(w)/b, which can be strictly
    smaller than C. It is a search target only. Actual C, kerf and trims
    are untouched. Unmatched classes can share bars across demands.
    """
    if cp["objectives"][0] != "stock_count" or not cp["parts"]:
        return None
    parts = cp["parts"]
    available = defaultdict(list)
    for j, stock in enumerate(cp["stocks"]):
        if stock["avail"] != 0:
            available[stock["material"]].append(j)
    groups = defaultdict(list)
    for i, part in enumerate(parts):
        options = available[part["material"]]
        if len(options) != 1:
            return None  # Leave purchasing choices to the existing portfolio.
        groups[options[0], part["d"]].append(i)
    budget = Budget(deadline, MAX_WORK)
    stats.update(classes=len(groups), covered=0, residual_codes=0)

    def tick():
        budget.tick()
        if budget.work % 512 == 0 and is_cancelled():
            raise Stop("cancelled")

    def class_tick():
        tick()
        if budget.work > class_end:
            raise Stop("class_limit")

    try:
        if is_cancelled():
            raise Stop("cancelled")
        rows = Counter()
        rest = defaultdict(list)
        max_pieces = cp["constraints"].get("max_pieces_per_pattern", 10**18)
        for (j, demand), ids in groups.items():
            tick()
            n = len(ids)
            cap = cp["stocks"][j]["C"]
            slots = min(max_pieces, cap // parts[ids[-1]]["w"])
            volume = sum(parts[i]["w"] for i in ids)
            if not slots or parts[ids[0]]["w"] > cap:
                raise Stop("oversize")
            bars = max(-(-volume // cap), -(-n // slots))
            target, remainder = divmod(volume, bars)
            found = None
            # Reserve work for the other classes and the mixed-demand tail.
            class_end = min(budget.work + budget.limit // 4,
                            budget.limit - max(4 * len(parts), budget.limit // 16))
            if (1 < n <= 128 and bars < n <= bars * (MAX_BUNDLE + 2)
                    and class_end > budget.work and (bars > 1 or n >= slots)):
                try:
                    if not remainder:
                        found = _partition(parts, ids, target, slots, class_tick,
                                           fixed=n == bars * slots, live=True, bounded_join=True)
                    if not found and volume < bars * cap:
                        found = _stream(parts, ids, cap, slots, bars, class_tick)
                except Stop as exc:
                    if str(exc) not in ("class_limit", "storage_limit"):
                        raise
            if found:
                stats["covered"] += 1
                for group in found:
                    rows[j, tuple((i, 1) for i in sorted(group))] += demand
            else:
                rest[j].extend(ids)
                stats["residual_codes"] += n
        for j, ids in rest.items():
            for pairs, q in _repeat_rows(parts, ids, cp["stocks"][j]["C"], max_pieces, tick):
                rows[j, pairs] += q
        tick()
        plan, left, _ = _residual(cp, [(j, pairs, q) for (j, pairs), q in rows.items()])
        if any(left) or is_cancelled():
            raise Stop("incomplete")
        tick()
        stats.update(stop="complete", rows=len(rows))
        return plan
    except (Stop, MemoryError, ValueError) as exc:
        stats["stop"] = str(exc) if isinstance(exc, Stop) else "resource_or_admission"
        return None
    finally:
        stats["work"] = budget.work


def _portfolio(cp, budget, tick, stats, live=False, bounded_join=False):
    """Reserve one feasible row count per class before spending any work.

    The restricted partition uses a single stock per material. All classes
    are disjoint in demand and have fixed stock usage, so a failed class can
    be released and retried without invalidating other classes.
    """
    parts, stocks = cp["parts"], cp["stocks"]
    by_material = {s["material"]: j for j, s in enumerate(stocks)}
    if len(by_material) != len(stocks):
        return None
    groups = defaultdict(list)
    for i, p in enumerate(parts):
        j = by_material.get(p["material"])
        if j is None or p["w"] > stocks[j]["C"]:
            return None
        groups[j, p["d"]].append(i)
    queue = []
    reserve = [0] * len(stocks)
    for (j, demand), ids in groups.items():
        tick()
        n = len(ids)
        if n > 128:
            return None
        cap = stocks[j]["C"]
        volume = sum(parts[i]["w"] for i in ids)
        slots = min(cp["constraints"].get("max_pieces_per_pattern", n),
                    cap // min(parts[i]["w"] for i in ids))
        bars = max((volume + cap - 1) // cap, (n + slots - 1) // slots)
        slack = bars * cap - volume
        reserve[j] += demand * bars
        avail = stocks[j]["avail"]
        if (avail is None and slack) or (avail is not None and reserve[j] > avail):
            return None
        half = slots // 2
        cost = comb(n, half) + comb(n, slots - half) if slots <= MAX_BUNDLE + 2 else MAX_WORK
        route = "stream" if slack else "split" if n == slots * bars and cost <= MAX_SUBSETS else "suffix"
        queue.append((n, bars, j, demand, ids, slots, slack, route, cost))

    queue.sort(key=lambda item: item[0])
    stats.update(route="adaptive", class_work=[], bars=sum(reserve), retries=0)
    rows = defaultdict(int)
    for attempt in range(2):
        retry = []
        for pos, (n, bars, j, demand, ids, slots, slack, route, cost) in enumerate(queue):
            cap = stocks[j]["C"]
            before = budget.work
            # Protect later classes. A released class may use remaining work on pass two.
            allowance = (budget.limit - before) // (len(queue) - pos)
            end = monotonic() + (budget.end - monotonic()) / (len(queue) - pos)

            def step():
                tick()
                if budget.work - before > allowance or (budget.work % 128 == 0 and monotonic() >= end):
                    raise Stop("class_limit")

            ordered = sorted(ids, key=lambda i: -parts[i]["w"])
            try:
                if route == "stream":
                    found = _stream(parts, ordered, cap, slots, bars, step)
                elif route == "split":
                    found = _partition(parts, ids, cap, slots, step, fixed=n == bars * slots and slots <= MAX_BUNDLE + 2,
                                       bounded_join=bounded_join)
                else:
                    found = _partition(parts, ordered, cap, slots, step, target=bars, stats=stats, live=live)
            except Stop as exc:
                if str(exc) not in ("storage_limit", "class_limit"):
                    raise
                found = None
            stats["class_work"].append([n, bars, budget.work - before, route, slack, cost, allowance, bool(found)])
            if not found:
                alternate = "split" if route == "suffix" and not slack else "suffix"
                retry.append((n, bars, j, demand, ids, slots, slack, alternate, cost))
                continue
            for subset in found:
                rows[j, tuple((i, 1) for i in sorted(subset))] += demand
        plan, left, quota = _residual(cp, [(j, pairs, q) for (j, pairs), q in rows.items()])
        stats.update(rows=len(rows), remaining=sum(d > 0 for d in left))
        if not any(left):
            return plan
        if attempt or not retry:
            break
        state = (cp["hash"], "feasibility", left, quota)
        stats.update(retries=len(retry), residual_hash=sha256(repr(state).encode()).hexdigest(),
                     residual_objective="feasibility")
        queue = retry
    raise Stop("class_incomplete")


def propose(cp, deadline, is_cancelled, stats, *, partition=False, flexible=False, adaptive=False, live=False,
            bounded_join=False):
    """Return only complete decoded plans. The Hub still verifies geometry."""
    parts = cp["parts"]
    if not parts or cp["objectives"][0] != "stock_count":
        return None
    budget = Budget(deadline, MAX_WORK)

    def tick():
        budget.tick()
        if budget.work % 128 == 0 and is_cancelled():
            raise Stop("cancelled")

    if adaptive:
        try:
            if is_cancelled():
                raise Stop("cancelled")
            plan = _portfolio(cp, budget, tick, stats, live, bounded_join)
            if plan is not None:
                if monotonic() >= deadline or is_cancelled():
                    raise Stop("interrupted")
                stats["stop"] = "complete"
                return plan
        except (Stop, MemoryError, ValueError) as exc:
            stats["stop"] = str(exc) if isinstance(exc, Stop) else "resource_or_admission"
            return None
        finally:
            stats["work"] = budget.work
    if len(cp["stocks"]) != 1:
        return None
    stock = cp["stocks"][0]
    capacity = stock["C"]
    pieces = sum(p["d"] for p in parts)
    slots = min(cp["constraints"].get("max_pieces_per_pattern", pieces),
                capacity // min(p["w"] for p in parts))
    bars, slack = divmod(sum(p["d"] * p["w"] for p in parts), capacity)
    finite = partition and flexible and stock["avail"] is not None
    if (not slots or (slack and not finite) or (not finite and bars * slots < pieces)
            or (stock["avail"] is not None and stock["avail"] < bars + bool(slack))
            or any(p["material"] != stock["material"] for p in parts)
            or (not finite and capacity % gcd(*(p["w"] for p in parts)))):
        return None
    remaining = set(range(len(parts)))
    rows = []
    stats.update(stop="incomplete", joins=0, slots=slots, bars=bars)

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
            targets = {q: max((len(ids) + slots - 1) // slots,
                              (sum(parts[i]["w"] for i in ids) + capacity - 1) // capacity)
                       for q, ids in classes.items()} if flexible else {}
            reserved = sum(q * b for q, b in targets.items())
            if (flexible and max(map(len, classes.values())) <= 128
                    and (reserved == bars and not slack or finite and reserved <= stock["avail"])):
                stats.update(route="class_cover", bars=reserved, classes=len(classes), class_work=[])
                free = stock["avail"] if finite else reserved
                for demand, ids in sorted(classes.items(), key=lambda item: len(item[1])):
                    ids.sort(key=lambda i: -parts[i]["w"])
                    before = budget.work
                    count = targets[demand]
                    reserved -= count * demand
                    try:
                        found = _partition(parts, ids, capacity, slots, tick, target=count, stats=stats)
                    finally:
                        stats["class_work"].append([len(ids), count, budget.work - before])
                    if not found or free - len(found) * demand < reserved:
                        return None
                    free -= len(found) * demand
                    for subset in found:
                        take(subset, demand)
            elif slack:
                return None
            elif all(sum(parts[i]["w"] for i in ids) % capacity == 0 for ids in classes.values()):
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
