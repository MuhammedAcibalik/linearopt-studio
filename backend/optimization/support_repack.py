"""Bounded, fixed-purchase pattern proposals. Never emit a proof or partial plan."""
from collections import Counter, defaultdict

from .exact_k_budget import Stop


def capped_batches(cp, rows, budget, cancelled, *, compare_full_key=False):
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
