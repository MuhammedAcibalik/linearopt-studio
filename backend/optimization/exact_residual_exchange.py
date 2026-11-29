"""Bounded, multiplicity-aware same-purchase two-pattern improvement.

Not a global proof. The caller's ledger must independently verify every offer.
No stock identity or demand changes; the input is an already checked plan.
"""
from collections import Counter

from .exact_k_budget import Stop
from .sparse_plan import SparsePlan, decode, payload

MAX_ROWS = 96
MAX_TYPES = 128
MAX_MOVES = 12
MAX_SPARSE_ROWS = 2_048
MAX_SPARSE_CELLS = 1_250_000


def _consolidate(rows, widths, budget, is_cancelled):
    """Replace two signatures by their integer midpoint at identical stock/load."""
    changed = False
    for _ in range(MAX_MOVES):
        improvement = 0
        best = None
        exhausted = False
        try:
            groups = {}
            for pattern in sorted(rows):
                stock, counts = pattern
                budget.tick(len(counts))
                load = sum(widths[i] * count for i, count in counts)
                group = groups.setdefault((stock, load), [])
                if is_cancelled():
                    return False
                for other in group:
                    budget.tick(len(counts) + len(other[1]))
                    a, b = rows[pattern], rows[other]
                    repetitions = min(a, b)
                    removed = int(a == repetitions) + int(b == repetitions)
                    if removed <= improvement:
                        continue
                    totals = Counter(dict(counts))
                    totals.update(dict(other[1]))
                    if any(q % 2 for q in totals.values()):
                        continue
                    middle = stock, tuple(sorted((i, q // 2) for i, q in totals.items()))
                    reduction = removed - int(middle not in rows)
                    if reduction > improvement:
                        improvement, best = reduction, (pattern, other, middle, repetitions)
                group.append(pattern)
        except Stop:
            exhausted = True
        if best is None:
            break
        left, right, middle, repetitions = best
        rows[left] -= repetitions
        rows[right] -= repetitions
        rows[middle] += 2 * repetitions
        if not rows[left]:
            del rows[left]
        if not rows[right]:
            del rows[right]
        changed = True
        if exhausted:
            break
    return changed


def refine_large(cp, plan, objective, budget, is_cancelled):
    """Improve a residual or support objective without changing stock purchases."""
    width = len(cp["parts"])
    source = plan.rows if isinstance(plan, SparsePlan) else plan
    if not source or len(source) > MAX_SPARSE_ROWS or len(source) * width > MAX_SPARSE_CELLS:
        return None
    widths = [part["w"] for part in cp["parts"]]
    rows = Counter()
    for stock, counts, repetitions in source:
        budget.tick()
        pairs = counts if isinstance(plan, SparsePlan) else tuple(
            (i, count) for i, count in enumerate(counts) if count
        )
        rows[stock, pairs] += repetitions
    if objective == "distinct_patterns":
        changed = _consolidate(rows, widths, budget, is_cancelled)
    else:
        changed = _redistribute_remnants(cp, rows, widths, budget, is_cancelled) if cp["rules"]["rmin"] else False
    if changed and len(rows) <= MAX_SPARSE_ROWS and not is_cancelled():
        return decode(cp, payload(cp, [(stock, counts, q) for (stock, counts), q in rows.items()]))
    return None


def _redistribute_remnants(cp, rows, widths, budget, is_cancelled):
    """Bound the gain by a pair's combined slack before inspecting occupied codes."""
    stocks = cp["stocks"]
    kerf, threshold = cp["rules"]["k"], cp["rules"]["rmin"]
    max_pieces = cp["constraints"].get("max_pieces_per_pattern", sum(p["d"] for p in cp["parts"]))

    def reusable(slack):
        remainder = slack - kerf
        return remainder if remainder >= threshold else 0

    def variant(pattern, remove, add):
        stock, pairs = pattern
        counts = dict(pairs)
        if remove >= 0:
            counts[remove] -= 1
        if add >= 0:
            counts[add] = counts.get(add, 0) + 1
        return stock, tuple(sorted((index, count) for index, count in counts.items() if count))

    changed = False
    for _ in range(MAX_MOVES):
        if is_cancelled():
            return None
        best = None
        gain = 0
        exhausted = False
        try:
            data = {}
            for pattern in rows:
                stock, counts = pattern
                budget.tick(len(counts))
                slack = stocks[stock]["C"] - sum(widths[i] * count for i, count in counts)
                data[pattern] = slack, sum(count for _, count in counts), reusable(slack)
            ordered = sorted(rows, key=lambda pattern: (-data[pattern][0], -rows[pattern], pattern))
            for index, left in enumerate(ordered):
                if is_cancelled():
                    return None
                x, nx, rx = data[left]
                if x + x < threshold + kerf:
                    break
                left_codes = (-1, *(i for i, _ in left[1]))
                for right_index in range(index + 1, len(ordered)):
                    budget.tick()
                    right = ordered[right_index]
                    y, ny, ry = data[right]
                    if x + y < threshold + kerf:
                        break
                    if stocks[left[0]]["material"] != stocks[right[0]]["material"]:
                        continue
                    repetitions = min(rows[left], rows[right])
                    if (x + y - kerf - rx - ry) * repetitions <= gain:
                        continue
                    right_codes = (-1, *(i for i, _ in right[1]))
                    for a in left_codes:
                        for b in right_codes:
                            budget.tick()
                            if a == b or not 1 <= nx - (a >= 0) + (b >= 0) <= max_pieces:
                                continue
                            if not 1 <= ny - (b >= 0) + (a >= 0) <= max_pieces:
                                continue
                            shift = (widths[a] if a >= 0 else 0) - (widths[b] if b >= 0 else 0)
                            if -x <= shift <= y:
                                improvement = repetitions * (reusable(x + shift) + reusable(y - shift) - rx - ry)
                                if improvement > gain:
                                    gain, best = improvement, (left, right, a, b, repetitions)
        except Stop:
            exhausted = True
        if not best:
            break
        left, right, a, b, repetitions = best
        rows[left] -= repetitions
        rows[right] -= repetitions
        rows[variant(left, a, b)] += repetitions
        rows[variant(right, b, a)] += repetitions
        if not rows[left]:
            del rows[left]
        if not rows[right]:
            del rows[right]
        changed = True
        if exhausted or len(rows) > MAX_SPARSE_ROWS:
            break
    return changed


def improve(cp, checked, budget):
    plan = checked.plan
    n = len(cp['parts'])
    objectives = cp['objectives']
    if not plan or len(plan) > MAX_ROWS or n > MAX_TYPES:
        return None
    if not set(objectives) & {'scrap_length', 'reusable_remnant', 'distinct_patterns'}:
        return None
    if not cp['rules']['rmin'] and 'distinct_patterns' not in objectives:
        return None
    widths = [p['w'] for p in cp['parts']]
    k, rmin = cp['rules']['k'], cp['rules']['rmin']
    maxpieces = cp['constraints'].get('max_pieces_per_pattern', sum(p['d'] for p in cp['parts']))
    stocks = cp['stocks']
    rows = Counter({(j, tuple(a)): q for j, a, q in plan})
    if len(rows) != len(plan):
        return None

    def stats(j, a):
        budget.tick(n + 1)
        count = sum(a)
        slack = stocks[j]['C'] - sum(w * c for w, c in zip(widths, a))
        rem = max(0, slack - k)
        return count, slack, rem if rmin and rem >= rmin else 0

    def delta_key(rem, support):
        # Fixed stock count, cost, length and total raw piece length. Both
        # fire (min) and reusable remnant (max) improve by exactly -rem.
        return tuple(-rem if o in ('scrap_length', 'reusable_remnant') else
                     support if o == 'distinct_patterns' else 0 for o in objectives)

    changed = False
    for _ in range(MAX_MOVES):
        best = None
        exhausted = False
        try:
            keys = sorted(rows)
            if len(keys) > MAX_ROWS:
                break
            data = {key: stats(*key) for key in keys}
            for x, left in enumerate(keys):
                j, a = left
                na, sa, ra = data[left]
                for right in keys[x + 1:]:
                    budget.tick()
                    h, b = right
                    if stocks[j]['material'] != stocks[h]['material']:
                        continue
                    nb, sb, rb = data[right]
                    ai = [i for i, c in enumerate(a) if c]
                    bi = [i for i, c in enumerate(b) if c]
                    # One-piece move in either direction or one-for-one swap.
                    for i, l in [(i, -1) for i in ai] + [(-1, l) for l in bi] + [(i, l) for i in ai for l in bi if i != l]:
                        budget.tick()
                        ca, cb = na - (i >= 0) + (l >= 0), nb + (i >= 0) - (l >= 0)
                        if not 1 <= ca <= maxpieces or not 1 <= cb <= maxpieces:
                            continue
                        shift = (widths[i] if i >= 0 else 0) - (widths[l] if l >= 0 else 0)
                        if sa + shift < 0 or sb - shift < 0:
                            continue
                        aa, bb = list(a), list(b)
                        budget.tick(2 * n)
                        if i >= 0:
                            aa[i] -= 1
                            bb[i] += 1
                        if l >= 0:
                            aa[l] += 1
                            bb[l] -= 1
                        newa, newb = (j, tuple(aa)), (h, tuple(bb))
                        ra2 = max(0, sa + shift - k)
                        rb2 = max(0, sb - shift - k)
                        ra2 = ra2 if rmin and ra2 >= rmin else 0
                        rb2 = rb2 if rmin and rb2 >= rmin else 0
                        # At most two existing signatures disappear. Considering
                        # 1 and the largest multiplicity covers both useful ends
                        # without opening a single row per individual bar.
                        for q in sorted({1, min(rows[left], rows[right])}):
                            budget.tick()
                            updates = Counter()
                            updates[left] -= q
                            updates[right] -= q
                            updates[newa] += q
                            updates[newb] += q
                            support = sum(int(rows.get(key, 0) + d > 0) - int(rows.get(key, 0) > 0)
                                          for key, d in updates.items())
                            key = delta_key(q * (ra2 + rb2 - ra - rb), support)
                            if key < (0,) * len(objectives) and (best is None or key < best[0]):
                                best = key, updates
        except Stop:
            exhausted = True
        if best is None:
            break
        rows.update(best[1])
        rows = +rows
        changed = True
        if exhausted:
            break
    # Every recorded move is complete. Leave time for the caller to replay
    # it independently after this proposal budget stops.
    return [(j, a, q) for (j, a), q in sorted(rows.items())] if changed else None
