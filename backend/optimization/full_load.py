"""Bounded full-load search for large single-stock cutting orders.

Only a primal generator. The restricted LP prices uncovered demand, not bars.
Neither a fractional solution nor exhaustion of any pool supplies a bound.
"""

from bisect import bisect_left, insort
from collections import Counter, defaultdict
from itertools import combinations, groupby
from math import gcd
from random import Random
from time import monotonic
from typing import NamedTuple

from . import exact_plan_guard, sparse_plan
from .exact_k_budget import Stop

MAX_CAPACITY = 1_200_000
MAX_COLUMNS = 65_536
MAX_TAIL = 512
# Each traceback entry holds at most MAX_CAPACITY + 1 bits (under 40 MiB total).
MAX_TRACE = 256
MAX_PIECES = 32_000
MAX_JOIN = 1_000_000


class Domain(NamedTuple):
    stock: int
    unit: int
    factor: int
    capacity: int
    widths: list[int]
    demand: list[int]
    quota: int

    def exceeds(self, limit):
        # Every two distinct widths up to half capacity give a legal pattern.
        small = sum(2 * w <= self.capacity for w in self.widths)
        return small * (small - 1) // 2 > limit


def scope(cp):
    """The pair index is quadratic in unique widths, never physical demand."""
    if not cp["parts"] or cp["objectives"][0] != "stock_count":
        return None
    stocks = [(j, s) for j, s in enumerate(cp["stocks"]) if s["avail"] != 0]
    if len(stocks) != 1:
        return None
    j, stock = stocks[0]
    cap = stock["C"]
    parts = cp["parts"]
    if any(p["material"] != stock["material"] or p["w"] > cap for p in parts):
        return None
    quota = cp["constraints"].get("max_pieces_per_pattern", MAX_PIECES)
    if quota < 4:
        return None
    lots = Counter()
    for p in parts:
        lots[p["w"]] += p["d"]
    unit = gcd(cap, *lots)
    if not 64 <= len(lots) <= 2000 or cap // unit > MAX_CAPACITY:
        return None
    factor = gcd(*lots.values())
    load = sum(w * q for w, q in lots.items())
    if load % (factor * cap):
        factor = 1
    bars = -(-load // cap)
    if (stock["avail"] is not None and bars > stock["avail"]) or lots.total() > factor * MAX_PIECES:
        return None
    widths = sorted(lots)
    return Domain(
        j, unit, factor, cap // unit, [w // unit for w in widths], [lots[w] // factor for w in widths], quota
    )


def _check(end):
    if monotonic() >= end:
        raise Stop("full_load_deadline")


def _patterns(widths, demand, cap, end):
    """Join complementary pair sums. Bound each join *before* materialization."""
    import numpy as np

    w = np.asarray(widths, dtype=np.int32)
    i, j = np.triu_indices(len(w))
    good = (w[i] + w[j] <= cap) & ((i != j) | (np.asarray(demand)[i] >= 2))
    i, j = i[good].astype(np.int32), j[good].astype(np.int32)
    sums = w[i] + w[j]
    perm = sums.argsort(kind="stable")
    i, j, sums = i[perm], j[perm], sums[perm]
    del good, perm
    ptr = np.r_[0, np.bincount(sums, minlength=cap + 1).cumsum(dtype=np.int32)]
    rows = [(k,) for k, x in enumerate(widths) if x == cap]
    rows.extend(zip(i[ptr[cap] :].tolist(), j[ptr[cap] :].tolist()))
    for k, x in enumerate(widths):
        if k % 64 == 0:
            _check(end)
        a, b = ptr[cap - x : cap - x + 2]
        for pos in range(a, b):
            if j[pos] <= k:
                rows.append((int(i[pos]), int(j[pos]), k))
                if len(rows) >= MAX_COLUMNS // 3:
                    break
        if len(rows) >= MAX_COLUMNS // 3:
            break

    rng = np.random.default_rng(0)
    for batch in np.array_split(np.arange(len(sums)), 16):
        _check(end)
        need = cap - sums[batch]
        first = ptr[need]
        counts = ptr[need + 1] - first
        offsets = counts.cumsum() - counts
        work = int(counts.sum())
        if work > MAX_JOIN:
            # Sample ranks in the implicit product instead of expanding
            # a quadratic number of joins for one frequent sum.
            indices = rng.integers(work, size=MAX_JOIN)
            group = np.searchsorted(offsets, indices, side="right") - 1
            left = batch[group]
            right = first[group] + indices - offsets[group]
        else:
            left = np.repeat(batch, counts)
            right = np.repeat(first - offsets, counts) + np.arange(work)
        ordered = j[left] <= i[right]
        left, right = left[ordered], right[ordered]
        sample = rng.choice(len(left), min(len(left), 3000), replace=False)
        a, b = left[sample], right[sample]
        rows.extend(zip(i[a].tolist(), j[a].tolist(), i[b].tolist(), j[b].tolist()))
    return rows[:MAX_COLUMNS]


def _relax(rows, demand, end):
    """A shortage column per width keeps an incomplete pattern set feasible."""
    import highspy

    lp = highspy.Highs()
    lp.setOptionValue("output_flag", False)
    lp.setOptionValue("threads", 1)
    n, m = len(demand), len(rows)
    # Simplex handles sparse, degenerate covers without an IPM crossover.
    # On wider pools use the interior solution directly as a ranking.
    if m > 4 * n:
        lp.setOptionValue("solver", "ipm")
        lp.setOptionValue("run_crossover", "off")
    else:
        lp.setOptionValue("solver", "simplex")
    starts, indices, weights = [], [], []
    for row in rows:
        starts.append(len(indices))
        for i, same in groupby(row):
            indices.append(i)
            weights.append(len(list(same)))
    inf = highspy.kHighsInf
    ok = highspy.HighsStatus.kOk
    if (
        lp.addRows(n, demand, demand, 0, [], [], []) != ok
        or lp.addCols(m, [0.0] * m, [0.0] * m, [inf] * m, len(indices), starts, indices, weights) != ok
        or lp.addCols(n, [1.0] * n, [0.0] * n, [inf] * n, n, list(range(n)), list(range(n)), [1.0] * n) != ok
    ):
        return None
    _check(end)
    lp.setOptionValue("time_limit", max(0.0, end - monotonic()))
    lp.run()
    if lp.getModelStatus() != highspy.HighsModelStatus.kOptimal:
        return None
    return lp.getSolution().col_value[:m]


def _withdraw(widths, demand, rows, values, end):
    """Round hints against *remaining integer* availability, including repeats."""
    left = demand.copy()
    packed = []
    for pos, (value, row) in enumerate(sorted(zip(values, rows), reverse=True)):
        if pos % 1024 == 0:
            _check(end)
        copies = min(max(1, int(value + 1e-6)), *(left[i] // n for i, n in Counter(row).items()))
        if copies:
            for i in row:
                left[i] -= copies
            packed.extend([tuple(widths[i] for i in row)] * copies)
    return packed, tuple(w for w, count in zip(widths, left) for _ in range(count))


def _subtract(values, subset):
    left = list(values)
    for x in subset:
        left.remove(x)
    return tuple(left)


def _subsets(row):
    # Only index short donors. Long exact rows remain part of the plan.
    if len(row) <= 6:
        for size in range(1, len(row)):
            yield from combinations(row, size)


class _Pool:
    """Index proper subsets of distinct full bars by exact padded length."""

    def __init__(self, rows):
        self.counts = Counter()
        self.lookup = defaultdict(list)
        for row in rows:
            self.insert(row)

    def insert(self, row):
        self.counts[row] += 1
        if self.counts[row] == 1:
            for take in _subsets(row):
                self.lookup[sum(take)].append((take, row))

    def remove(self, row):
        self.counts[row] -= 1
        if not self.counts[row]:
            for take in _subsets(row):
                self.lookup[sum(take)].remove((take, row))


def _exchange(pool, items, cap, quota, recent, rng, end):
    # Exchange equal loads between one complete donor and the loose pieces.
    # Prefer to leave more short pieces for the last few subset sums.
    choices = []
    depth = 5 if len(items) < 16 else 4 if len(items) < 24 else 3
    for size in range(depth, 0, -1):
        for index, take in enumerate(combinations(reversed(items), size)):
            if index % 2048 == 0:
                _check(end)
            if index >= 50_000:
                break
            for give, row in pool.lookup.get(sum(take), ()):
                if len(row) - len(give) + size > quota or take[::-1] == give or row in recent:
                    continue
                delta = sum(x < cap // 6 for x in give) - sum(x < cap // 6 for x in take)
                score = len(give) - len(take) + 1.1 * delta + rng.random() * 1.5
                choices.append((score, take, give, row))
                if len(choices) >= 200:
                    break
            if len(choices) >= 200:
                break
        if len(choices) >= 200:
            break
    if not choices:
        if not recent:
            return None
        recent.clear()
        return items
    _, take, give, row = max(choices)
    replacement = tuple(sorted(_subtract(row, give) + take))
    pool.remove(row)
    pool.insert(replacement)
    recent.add(replacement)
    if len(recent) > 60:
        recent.clear()
    return tuple(sorted(_subtract(items, take) + give))


def _direct(items, cap):
    # Strict split at the join ensures that no physical piece is used twice.
    pairs = {x + y: (x, y) for x, y in combinations(items, 2)}
    for x in reversed(items):
        pair = pairs.get(cap - x)
        if pair and pair[-1] < x:
            return pair + (x,)
    for x, y in combinations(reversed(items), 2):
        pair = pairs.get(cap - x - y)
        if pair and pair[-1] < y:
            return pair + (y, x)


def _subset(items, cap):
    """0/1 subset sum over individual residual pieces. Record before updating."""
    if len(items) <= 16:
        halves = []
        for side in (items[::2], items[1::2]):
            table = {0: ()}
            for w in side:
                table.update({k + w: r + (w,) for k, r in table.items() if k + w <= cap})
            halves.append(table)
        for total, left in halves[0].items():
            if cap - total in halves[1]:
                return tuple(sorted(left + halves[1][cap - total]))
        return None
    mask = (1 << (cap + 1)) - 1
    trace = []
    reach = 1
    for x in reversed(items):
        trace.append((reach, x))
        reach |= (reach << x) & mask
        if reach >> cap:
            row = []
            for before, y in reversed(trace):
                if not (before >> cap) & 1:
                    row.append(y)
                    cap -= y
                    if not cap:
                        return tuple(row)


def _finish(items, cap, quota):
    """Keep a complete, feasible plan even when the last exchanges stall."""
    bins = []
    for x in reversed(items):
        pos = bisect_left(bins, (x,))
        room, row = bins.pop(pos) if pos < len(bins) else (cap, ())
        insort(bins, (0 if len(row) + 1 == quota else room - x, (x,) + row))
    return Counter(row for _, row in bins)


def _repair(packed, tail, cap, quota, end):
    pieces = sum(map(len, packed)) + len(tail)
    target = max(len(packed) + -(-sum(tail) // cap), -(-pieces // quota))
    best = Counter(packed) + _finish(tail, cap, quota)
    best_count = best.total()
    rng = Random(0)
    try:
        for _ in range(40):
            if best_count <= target:
                break
            _check(end)
            pool = _Pool(packed)
            recent = set()
            items = tail
            moves = 0
            used = len(packed)
            while items and moves < 1200:
                _check(end)
                hit = _direct(items, cap)
                if not hit and len(items) <= MAX_TRACE and (moves % 5 == 4 or len(items) < 17):
                    hit = _subset(items, cap)
                    if hit and len(hit) > quota:
                        hit = None
                if hit:
                    used += 1
                    pool.insert(hit)
                    items = _subtract(items, hit)
                else:
                    items = _exchange(pool, items, cap, quota, recent, rng, end)
                    if not items or len(items) > MAX_TAIL:
                        break
                    moves += 1
                if hit or moves % 32 == 0:
                    trial = _finish(items, cap, quota)
                    if used + trial.total() < best_count:
                        best = pool.counts + trial
                        best_count = best.total()
                        if best_count == target:
                            return best
    except Stop:
        pass
    return best


def _restore(cp, stock, unit, factor, result):
    """Consume original codes in lots, splitting repeats at code boundaries."""
    by_width = defaultdict(list)
    for i, part in enumerate(cp["parts"]):
        by_width[part["w"] // unit].append([i, part["d"]])
    rows = Counter()
    for row, count in result.items():
        copies = count * factor
        need = Counter(row)
        while copies:
            batch = min(copies, *(by_width[w][-1][1] // n for w, n in need.items())) or 1
            use = Counter()
            for w, n in need.items():
                left = n * batch
                lots = by_width[w]
                while left:
                    i, amount = lots[-1]
                    take = min(left, amount)
                    use[i] += take // batch
                    left -= take
                    lots[-1][1] -= take
                    if not lots[-1][1]:
                        lots.pop()
            rows[tuple(sorted(use.items()))] += batch
            copies -= batch
    if any(by_width.values()):
        raise ValueError("incomplete_assignment")
    if (
        len(rows) > exact_plan_guard.MAX_ROWS
        or len(rows) * len(cp["parts"]) > exact_plan_guard.MAX_DENSE_CELLS
        or sum(6 + 2 * sum(n for _, n in row) for row in rows) > sparse_plan.MAX_HUB_SEGMENTS
    ):
        return None
    wire = [(stock, pairs, q) for pairs, q in rows.items()]
    return sparse_plan.decode(cp, sparse_plan.payload(cp, wire))


def propose(cp, domain, end):
    stock, unit, factor, cap, widths, demand, quota = domain
    _check(end)
    rows = _patterns(widths, demand, cap, end)
    if not rows:
        return None
    now = monotonic()
    values = _relax(rows, demand, now + 0.7 * (end - now))
    if values is None:
        return None
    packed, tail = _withdraw(widths, demand, rows, values, end)
    if len(tail) > MAX_TAIL:
        return None
    _check(end)
    result = _repair(packed, tail, cap, quota, end)
    avail = cp["stocks"][stock]["avail"]
    if avail is not None and result.total() * factor > avail:
        return None
    return _restore(cp, stock, unit, factor, result)
