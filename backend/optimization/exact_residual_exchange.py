"""Bounded, multiplicity-aware same-purchase two-pattern improvement.

Not a global proof. The caller's ledger must independently verify every offer.
No stock identity or demand changes; the input is an already checked plan.
"""
from bisect import bisect_left, bisect_right
from collections import Counter

from .exact_k_budget import Stop
from .sparse_plan import SparsePlan, decode, payload

MAX_ROWS = 96
MAX_TYPES = 128
MAX_MOVES = 12
ADAPTIVE_MAX_MOVES = 48
MAX_SPARSE_ROWS = 2_048
MAX_SPARSE_CELLS = 1_250_000


def _consolidate(rows, widths, budget, is_cancelled, *, parity_index=False, stats=None, adaptive_moves=False,
                 preserve_remnant=None, work_limited=False, weighted=False):
    """Replace two signatures by their feasible integer midpoint at identical stock."""
    changed = False
    moves = 0
    stop = "move_limit"
    move_cap = ADAPTIVE_MAX_MOVES if (parity_index and adaptive_moves) else MAX_MOVES
    # Strict improvement bounds the number of passes by the original
    # support. A shared work ledger still limits all scans and exchanges.
    if work_limited and parity_index and adaptive_moves:
        move_cap = len(rows)
    for _ in range(move_cap):
        improvement = 0
        best = None
        exhausted = False
        try:
            groups = {}
            order = sorted(rows, key=(lambda pattern: (rows[pattern], pattern)) if parity_index else None)
            for pattern in order:
                stock, counts = pattern
                budget.tick(len(counts))
                # Matching parities make the average integral. Identical stock
                # and convex load and piece-count ceilings make it feasible.
                signature = (tuple(i for i, count in counts if count % 2) if parity_index else
                             sum(widths[i] * count for i, count in counts))
                group = groups.setdefault((stock, signature), [])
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
                    if preserve_remnant is not None and not preserve_remnant(stock, counts, other[1], middle[1]):
                        continue
                    reduction = removed - int(middle not in rows)
                    if reduction > improvement:
                        improvement, best = reduction, (pattern, other, middle, repetitions)
                group.append(pattern)
        except Stop as error:
            exhausted = True
            stop = str(error)
        if best is None:
            if not exhausted:
                stop = "neighborhood_complete"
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
        moves += 1
        if exhausted:
            break
    if weighted and stop == "neighborhood_complete" and preserve_remnant is None:
        # The same convexity argument applies to unequal repetitions if
        # every weighted count is integral. Consume both rows atomically.
        groups = {}
        try:
            for left in sorted(rows):
                stock, counts = left
                peers = groups.setdefault(stock, [])
                for right in peers:
                    budget.tick(1 + len(counts) + len(right[1]))
                    if is_cancelled():
                        return False
                    a, b = rows[left], rows[right]
                    if not b or a == b:
                        continue
                    total = {i: a * n for i, n in counts}
                    for i, n in right[1]:
                        total[i] = total.get(i, 0) + b * n
                    if any(v % (a + b) for v in total.values()):
                        continue
                    middle = stock, tuple(sorted((i, v // (a + b)) for i, v in total.items()))
                    rows[middle] += a + b
                    del rows[left], rows[right]
                    moves += 1
                    changed = True
                    break
                else:
                    peers.append(left)
        except Stop as error:
            stop = str(error)
    if stats is not None:
        stats.update(work=budget.work, moves=moves, stop=stop, move_cap=move_cap)
    return changed


def refine_large(cp, plan, objective, budget, is_cancelled, *, parity_index=False, stats=None, adaptive_moves=False,
                 work_limited=False, weighted=False, repack=False, accept_batch=None):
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
        preserve_remnant = None
        if cp["rules"]["rmin"] > 0:
            objs = cp["objectives"]
            idx = objs.index("distinct_patterns") if "distinct_patterns" in objs else len(objs)
            if "scrap_length" in objs[:idx] or "reusable_remnant" in objs[:idx]:
                from .physical import sparse_metrics

                def preserve_remnant(s_idx, left_pairs, right_pairs, mid_pairs):
                    mid_m = sparse_metrics(cp, s_idx, mid_pairs)
                    left_m = sparse_metrics(cp, s_idx, left_pairs)
                    right_m = sparse_metrics(cp, s_idx, right_pairs)
                    return (mid_m["remnant"] * 2 == left_m["remnant"] + right_m["remnant"]
                            and mid_m["scrap"] * 2 == left_m["scrap"] + right_m["scrap"])

        if repack:
            from .support_repack import capped_batches

            compare_full = (accept_batch is not None and cp["rules"]["rmin"] > 0
                            and any(o in cp["objectives"] for o in ("scrap_length", "reusable_remnant")))
            batch = capped_batches(cp, rows, budget, is_cancelled, compare_full_key=compare_full)
            if batch and not is_cancelled():
                # A lower support is only a proposal. The hub can reject it
                # without losing the original rows or resetting this budget.
                try:
                    proposal = decode(cp, payload(cp, [(s, shape, q) for (s, shape), q in batch.items()]))
                except ValueError:
                    proposal = None
                if proposal is not None and (accept_batch is None or accept_batch(proposal)):
                    if stats is not None:
                        stats.update(work=budget.work, stop="capped_batches", input_support=len(rows), output_support=len(batch))
                    return proposal
                if stats is not None:
                    stats["batch_rejected"] = True
                if is_cancelled():
                    return None
                budget.tick(0)
        changed = _consolidate(rows, widths, budget, is_cancelled, parity_index=parity_index, stats=stats,
                               adaptive_moves=adaptive_moves, preserve_remnant=preserve_remnant, work_limited=work_limited,
                               weighted=weighted)
        if repack and preserve_remnant is None and not is_cancelled():
            from .support_repack import absorb_pairs, align_equal_widths

            # Each pass indexes the original multiplicities. New residual
            # signatures and aligned lots may admit fresh exchanges. Rebuild
            # only after a strict reduction and keep the same work ledger.
            absorbed = aligned = passes = 0
            while not is_cancelled():
                before = len(rows)
                moves, reason = absorb_pairs(cp, rows, budget, is_cancelled)
                absorbed += moves
                passes += 1
                changed |= moves > 0
                if stats is not None:
                    stats.update(absorbed=absorbed, absorption_stop=reason, repack_passes=passes, work=budget.work)
                if reason != "pass_complete" or is_cancelled():
                    break
                packed, stop = align_equal_widths(rows, widths, budget, is_cancelled)
                if packed is not None:
                    aligned += len(rows) - len(packed)
                    rows = packed
                    changed = True
                if stats is not None:
                    stats.update(alignment_stop=stop, aligned=aligned, work=budget.work)
                if stop != "pass_complete" or len(rows) >= before:
                    break
    else:
        changed = _redistribute_remnants(cp, rows, widths, budget, is_cancelled) if cp["rules"]["rmin"] else False
    if changed and len(rows) <= MAX_SPARSE_ROWS and not is_cancelled():
        return decode(cp, payload(cp, [(stock, counts, q) for (stock, counts), q in rows.items()]))
    return None


def _exchange_width_indices(weights, width, left_slack, right_slack, minimum):
    """Cover both one-remnant extremes and the two-remnant plateau."""
    first = bisect_left(weights, width - right_slack)
    after = bisect_right(weights, width + left_slack, lo=first)
    if first == after:
        return ()
    last = after - 1
    if first == last:
        return (first,)
    if left_slack + right_slack >= 2 * minimum:
        both = bisect_left(weights, width - right_slack + minimum, first, after)
        if first < both < last and weights[both] <= width + left_slack - minimum:
            return first, both, last
    return first, last


def _redistribute_remnants(cp, rows, widths, budget, is_cancelled):
    """Bound the gain by a pair's combined slack before inspecting occupied codes."""
    stocks = cp["stocks"]
    kerf, threshold = cp["rules"]["k"], cp["rules"]["rmin"]
    minimum = threshold + kerf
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
                by_width = sorted({widths[i]: i for i, _ in reversed(counts)}.items())
                weights, codes = zip(*by_width, strict=True)
                data[pattern] = slack, sum(count for _, count in counts), reusable(slack), weights, codes
            ordered = sorted(rows, key=lambda pattern: (-data[pattern][0], -rows[pattern], pattern))
            for index, left in enumerate(ordered):
                if is_cancelled():
                    return None
                x, nx, rx, _, _ = data[left]
                if x + x < minimum:
                    break
                left_codes = (-1, *(i for i, _ in left[1]))
                for right_index in range(index + 1, len(ordered)):
                    budget.tick()
                    right = ordered[right_index]
                    y, ny, ry, weights, codes = data[right]
                    if x + y < minimum:
                        break
                    if stocks[left[0]]["material"] != stocks[right[0]]["material"]:
                        continue
                    repetitions = min(rows[left], rows[right])
                    if (x + y - kerf - rx - ry) * repetitions <= gain:
                        continue
                    for a in left_codes:
                        budget.tick()
                        if a < 0 and (nx >= max_pieces or ny == 1):
                            continue
                        width = widths[a] if a >= 0 else 0
                        indices = _exchange_width_indices(weights, width, x, y, minimum)
                        choices = [(codes[i], weights[i]) for i in indices]
                        if a >= 0 and nx > 1 and ny < max_pieces and width <= y:
                            choices.append((-1, 0))
                        for b, target in choices:
                            budget.tick()
                            shift = width - target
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
