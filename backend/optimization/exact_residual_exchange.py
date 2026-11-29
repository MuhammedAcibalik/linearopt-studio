"""Bounded, multiplicity-aware same-purchase two-pattern improvement.

Not a global proof. The caller's ledger must independently verify every offer.
No stock identity or demand changes; the input is an already checked plan.
"""
from collections import Counter

from .exact_k_budget import Stop

MAX_ROWS = 96
MAX_TYPES = 128
MAX_MOVES = 12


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
