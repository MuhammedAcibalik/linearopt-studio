"""Bounded pattern proposals. Never emit a proof or partial plan."""
from collections import Counter, defaultdict

from .exact_k_budget import Stop


def _allocate_lots(demands, target, budget, cancelled):
    """Allocate target singleton bars to one offer with the fewest split codes."""
    # A bit in reach[i] represents a sum of whole demands among the first
    # i codes. Reconstruct without splitting if and only if target is reachable.
    mask = (1 << (target + 1)) - 1
    reach = [1]
    for count in demands:
        budget.tick(1 + target // 32)
        if cancelled():
            raise Stop("cancelled")
        reach.append((reach[-1] | (reach[-1] << count)) & mask)
    if reach[-1] >> target:
        take = [0] * len(demands)
        for i in reversed(range(len(demands))):
            budget.tick()
            if not (reach[i] >> target) & 1:
                take[i] = demands[i]
                target -= demands[i]
        return take
    # The boundary in any consecutive fill splits exactly one code here.
    take = []
    for count in demands:
        budget.tick()
        take.append(min(count, target))
        target -= take[-1]
    return take


def remnant_singletons(cp, budget, cancelled):
    """Primal proposal for small remnant-first instances, without proof authority.

    With every singleton above the remnant threshold, the remnant sum is
    independent of assignment for a fixed purchase. Minimize the number of
    stock/code pairs for that purchase, separately for each material.
    """
    parts, stocks, rules = cp["parts"], cp["stocks"], cp["rules"]
    if (not rules["rmin"] or cp["objectives"][0] != "reusable_remnant"
            or "distinct_patterns" not in cp["objectives"]
            or not 0 < len(parts) < 64 or len(stocks) > 128):
        return None
    if sum(p["d"] for p in parts) > 8192:
        return None
    groups, offers = defaultdict(list), defaultdict(list)
    for i, part in enumerate(parts):
        groups[part["material"]].append(i)
    for j, stock in enumerate(stocks):
        if stock["avail"] != 0:
            offers[stock["material"]].append(j)
    plan = []
    for material, ids in groups.items():
        budget.tick()
        if cancelled():
            raise Stop("cancelled")
        eligible = offers[material]
        if not 1 <= len(eligible) <= 2:
            return None
        eligible.sort(key=lambda j: (-stocks[j]["L"], stocks[j]["cost"], j))
        # W excludes trims and their cuts. w includes the final separation.
        if stocks[eligible[-1]]["W"] - max(parts[i]["w"] for i in ids) < rules["rmin"]:
            return None
        demands = [parts[i]["d"] for i in ids]
        total = sum(demands)
        quota = stocks[eligible[0]]["avail"]
        target = total if quota is None else min(total, quota)
        if target < total:
            if len(eligible) < 2:
                return None
            other = stocks[eligible[1]]["avail"]
            if other is not None and other < total - target:
                return None
            take = _allocate_lots(demands, target, budget, cancelled)
        else:
            take = demands
        for i, count, first in zip(ids, demands, take):
            budget.tick(len(parts))
            shape = (0,) * i + (1,) + (0,) * (len(parts) - i - 1)
            if first:
                plan.append((eligible[0], shape, first))
            if first < count:
                plan.append((eligible[1], shape, count - first))
    budget.tick(0)
    if cancelled():
        raise Stop("cancelled")
    return plan


def capped_batches(cp, rows, budget, cancelled, *, compare_full_key=False, pair_odds=False):
    """Pack equal demands together, then stream residual codes in runs.

    For each material, only consider purchases with the minimum number of
    bars implied by the piece cap. Each full group of k equal demands uses
    one signature. Sorted capacity matching preserves every stock count.
    The caller still checks all higher objectives, including remnant value.
    """
    cap = cp["constraints"].get("max_pieces_per_pattern")
    if not cap or cap > 128:
        return None
    purchases = defaultdict(Counter)
    groups = defaultdict(lambda: defaultdict(list))
    for (s, _), q in rows.items():
        budget.tick()
        purchases[cp["stocks"][s]["material"]][s] += q
    for i, part in enumerate(cp["parts"]):
        budget.tick()
        groups[part["material"]][part["d"]].append(i)
    result = Counter()
    for material, by_count in groups.items():
        if cancelled():
            return None
        stocks = purchases[material]
        pieces = sum(n * len(ids) for n, ids in by_count.items())
        if (pieces + cap - 1) // cap != sum(stocks.values()):
            return None
        shapes, tail = [], []

        def add(pairs, repeat):
            budget.tick(len(pairs))
            load = sum(cp["parts"][i]["w"] * a for i, a in pairs)
            shapes.append((load, tuple(sorted(pairs)), repeat))

        for n, ids in sorted(by_count.items()):
            offset = len(ids) - len(ids) % cap
            for pos in range(0, offset, cap):
                add([(i, 1) for i in ids[pos:pos + cap]], n)
            tail.extend((i, n) for i in ids[offset:])
        if pair_odds and cap == 2:
            # For odd demands a <= b, a mixed pairs followed by (b-a)/2
            # double cuts use two signatures. Splitting each code at its
            # own midpoint could need three. Keep the single unpaired tail.
            odd = sorted((n, i) for i, n in tail if n % 2)
            tail = [(i, n) for i, n in tail if n % 2 == 0]
            for pos in range(0, len(odd) - 1, 2):
                a, i = odd[pos]
                b, j = odd[pos + 1]
                add([(i, 1), (j, 1)], a)
                if a < b:
                    add([(j, 2)], (b - a) // 2)
            if len(odd) % 2:
                n, i = odd[-1]
                tail.append((i, n))
        pending, free = [], cap
        for i, n in sorted(tail):
            if pending:
                take = min(free, n)
                pending.append((i, take))
                free -= take
                n -= take
                if not free:
                    add(pending, 1)
                    pending, free = [], cap
            if n >= cap:
                add([(i, cap)], n // cap)
                n %= cap
            if n:
                pending, free = [(i, n)], cap - n
        if pending:
            add(pending, 1)
        offers = sorted(stocks, key=lambda j: (cp["stocks"][j]["C"], j))
        for load, pairs, q in sorted(shapes, reverse=True):
            while q:
                budget.tick()
                s = offers[-1]
                if cp["stocks"][s]["C"] < load:
                    return None
                use = min(q, stocks[s])
                result[s, pairs] += use
                stocks[s] -= use
                q -= use
                if not stocks[s]:
                    offers.pop()
    # Support alone cannot order a change in reusable material or scrap.
    # Only the caller with a full independent comparison may consider it.
    return result if compare_full_key or len(result) < len(rows) else None


def regroup_purchase(cp, plan, budget, cancelled):
    """Return a complete dense proposal at the seed's fixed stock counts."""
    rows = Counter()
    for stock, counts, reps in plan:
        budget.tick(len(counts))
        if cancelled():
            raise Stop("cancelled")
        rows[stock, tuple((i, n) for i, n in enumerate(counts) if n)] += reps
    batch = capped_batches(cp, rows, budget, cancelled, compare_full_key=True, pair_odds=True)
    if not batch:
        return None
    dense = []
    for (j, shape), count in batch.items():
        budget.tick(len(cp["parts"]))
        if cancelled():
            raise Stop("cancelled")
        counts = [0] * len(cp["parts"])
        for i, n in shape:
            counts[i] = n
        dense.append((j, tuple(counts), count))
    return dense


def absorb_pairs(cp, rows, budget, cancelled):
    """Replace two equal-multiplicity rows by an existing row and a residual.

    For signatures a,b,c, form d=a+b-c on the remaining stock. Require d
    nonnegative, nonempty and physically admissible. Both source signatures
    disappear, c already exists and at most one new signature is opened.
    An exhausted scan leaves the last complete exchange in place.
    """
    cap = cp["constraints"].get("max_pieces_per_pattern")
    parts, stocks = cp["parts"], cp["stocks"]
    by_code, by_count = defaultdict(list), defaultdict(list)
    def replacement(src, dst, a, b, total):
        for i in total:
            budget.tick()
            for c in by_code.get((src, i), ()):
                budget.tick(1 + len(c[1]))
                if c == a or c == b or not rows[c] or any(total[h] < n for h, n in c[1]):
                    continue
                budget.tick(len(total))
                rest = total - Counter(dict(c[1]))
                if not rest or (cap and sum(rest.values()) > cap):
                    continue
                if sum(parts[h]["w"] * n for h, n in rest.items()) > stocks[dst]["C"]:
                    continue
                d = dst, tuple(sorted(rest.items()))
                if d != a and d != b:
                    return c, d
        return None

    moves = 0
    try:
        for row, q in sorted(rows.items()):
            stock, shape = row
            budget.tick(1 + len(shape))
            by_count[stocks[stock]["material"], q].append(row)
            # Index a signature just once. Its first code must occur in a+b.
            by_code[stock, shape[0][0]].append(row)
        for group in by_count.values():
            for j, a in enumerate(group):
                if cancelled():
                    return moves, "cancelled"
                if not rows[a]:
                    continue
                for k in range(j):
                    b = group[k]
                    budget.tick()
                    if not rows[b] or rows[a] != rows[b]:
                        continue
                    budget.tick(len(a[1]) + len(b[1]))
                    total = Counter(dict(a[1]))
                    total.update(dict(b[1]))
                    match = replacement(a[0], b[0], a, b, total)
                    if not match and a[0] != b[0]:
                        match = replacement(b[0], a[0], a, b, total)
                    if match:
                        c, d = match
                        q = rows.pop(a)
                        rows.pop(b)
                        rows[c] += q
                        rows[d] += q
                        moves += 1
                        break
    except Stop as exc:
        return moves, str(exc)
    return moves, "pass_complete"
