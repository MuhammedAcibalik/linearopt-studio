"""Bounded pattern proposals. Never emit a proof or partial plan."""
from collections import Counter, defaultdict
from itertools import combinations_with_replacement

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


def _tight_lots(cp, ids, demand, supply, cap, budget, cancelled):
    """Pack full bars whose last separation consumes less than one kerf.

    Search physical widths at fixed stock counts. The mass bound is used
    only to target a number of bars, never as an optimality certificate.
    """
    k = cp["rules"]["k"]
    widths = defaultdict(list)
    for i in ids:
        widths[cp["parts"][i]["w"]].append(i)
    left = {w: sum(demand[i] for i in group) for w, group in widths.items()}
    recipes = []
    targets = []
    for j, slots in supply.items():
        low = None
        capacity = cp["stocks"][j]["C"]
        for group in combinations_with_replacement(sorted(left), cap):
            budget.tick(cap)
            if cancelled():
                raise Stop("cancelled")
            load = sum(group)
            if 0 <= capacity - load < k:
                needs = Counter(group)
                if all(left[w] >= n for w, n in needs.items()):
                    recipes.append((j, group, needs))
                    low = load if low is None else min(low, load)
                    if len(recipes) > 64:
                        return None
        if low is not None:
            targets.extend([low] * slots)

    # The heaviest cap*b parts must suffice for the b lightest tight loads.
    mass = sorted((w for w, count in left.items() for _ in range(count)), reverse=True)
    budget.tick(len(mass))
    total = bound = 0
    for offset, required in enumerate(sorted(targets)):
        total += sum(mass[offset * cap:(offset + 1) * cap]) - required
        if total < 0:
            break
        bound += 1
    # Prefer diverse triples before using several scarce pieces of one width.
    recipes.sort(key=lambda r: (-sum(r[1]), -len(r[2]), r[1][-1] - r[1][0], r[1]))

    def select(pos, target):
        budget.tick(cap)
        if cancelled():
            raise Stop("cancelled")
        if not target:
            return []
        # Independent maxima ignore shared parts, hence only overstate supply.
        possible = 0
        for stock_id, _, remaining in recipes[pos:]:
            budget.tick(cap)
            possible += min(supply[stock_id], *(left[w] // n for w, n in remaining.items()))
            if possible >= target:
                break
        else:
            return None
        j, _, needs = recipes[pos]
        largest = min(target, supply[j], *(left[w] // n for w, n in needs.items()))
        for count in range(largest, -1, -1):
            supply[j] -= count
            for w, n in needs.items():
                left[w] -= n * count
            tail = select(pos + 1, target - count)
            if tail is not None:
                if count:
                    tail.append((j, needs, count))
                return tail
            for w, n in needs.items():
                left[w] += n * count
            supply[j] += count
        return None

    # Spend only the shared Q1 budget. A miss leaves the incumbent intact.
    packed = select(0, bound)
    if not packed:
        return None
    patterns = Counter()
    for j, needs, count in reversed(packed):
        for repetition in range(count):
            budget.tick(len(demand))
            if cancelled():
                raise Stop("cancelled")
            row = [0] * len(demand)
            for w, n in needs.items():
                for offset in range(n):
                    # Preserve whole code lots when expanding equal widths.
                    budget.tick(len(widths[w]))
                    needed = n * (count - repetition) - offset
                    i = min((i for i in widths[w] if demand[i]),
                            key=lambda i: (0, demand[i], i) if demand[i] >= needed else (1, -demand[i], i))
                    row[i] += 1
                    demand[i] -= 1
            patterns[j, tuple(row)] += 1
    return [(j, row, times) for (j, row), times in patterns.items()]



def stock_count_batches(cp, budget, cancelled):
    """Try the bar-count floor with repeated full pairs or triples.

    Each repetition consumes the longest remaining part. Prefer completing
    whole lots, then loading the bar tightly. Failure to pack the tail says
    nothing about feasibility. The caller must check the complete plan.
    """
    cap = cp["constraints"].get("max_pieces_per_pattern")
    parts, stocks = cp["parts"], cp["stocks"]
    goals = cp["objectives"]
    if (cap not in (2, 3) or len(parts) >= 64 or goals[0] != "stock_count"
            or "distinct_patterns" not in goals or goals[1] not in ("distinct_patterns", "scrap_length")):
        return None
    salvage = goals[1] == "scrap_length"
    if salvage and (not cp["rules"]["k"] or not cp["rules"]["rmin"] or sum(p["d"] for p in parts) > 8192):
        return None

    groups, offers = defaultdict(list), defaultdict(list)
    demand = [p["d"] for p in parts]
    for i, part in enumerate(parts):
        groups[part["material"]].append(i)
    for j, stock in enumerate(stocks):
        if stock["avail"] != 0:
            offers[stock["material"]].append(j)
    plan = []
    for material, ids in groups.items():
        ids.sort(key=lambda i: (-parts[i]["w"], i))
        left = sum(demand[i] for i in ids)
        bars = (left + cap - 1) // cap
        supply = {}
        # For a scrap-first tie, try the shortest total purchase at this bar count.
        for j in sorted(offers[material], key=lambda j: (stocks[j]["C"] if salvage else -stocks[j]["C"], j)):
            budget.tick()
            quota = stocks[j]["avail"]
            supply[j] = min(bars, quota) if quota is not None else bars
            bars -= supply[j]
            if not bars:
                break
        if bars:
            return None
        if salvage:
            if left % cap:
                return None
            tight = _tight_lots(cp, ids, demand, supply, cap, budget, cancelled)
            if not tight:
                return None
            plan.extend(tight)
            left = sum(demand[i] for i in ids)
        for j, quota in supply.items():
            stock = stocks[j]
            ceiling = stock["W"] - cp["rules"]["rmin"] if salvage else stock["C"]
            while left and quota:
                budget.tick(len(ids))
                active = [i for i in ids if demand[i]]
                take = min(cap, left)
                best = None
                for tail in combinations_with_replacement(active, take - 1):
                    budget.tick(take)
                    if cancelled():
                        raise Stop("cancelled")
                    shape = Counter((active[0], *tail))
                    load = sum(parts[i]["w"] * n for i, n in shape.items())
                    if load > ceiling:
                        continue
                    reps = min(quota, min(demand[i] // n for i, n in shape.items()))
                    if not reps:
                        continue
                    closed = sum(demand[i] == n * reps for i, n in shape.items())
                    score = (closed, load, reps)
                    if best is None or score > best[0]:
                        best = score, shape, reps
                if best is None:
                    return None
                _, shape, reps = best
                budget.tick(len(parts))
                counts = [0] * len(parts)
                for i, n in shape.items():
                    counts[i] = n
                    demand[i] -= n * reps
                plan.append((j, tuple(counts), reps))
                left -= take * reps
                quota -= reps
            if not left:
                break
        if left:
            return None
    budget.tick(0)
    return plan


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


def _align_lots(widths, group, budget, cancelled):
    """Overlay whole original-code lots on identical bars without expanding copies."""
    demand = defaultdict(Counter)
    bars = 0
    for shape, repeat in group:
        budget.tick(1 + len(shape))
        bars += repeat
        for i, n in shape:
            demand[widths[i]][i] += repeat * n

    # For each width, stream all its occurrences round-robin over [0, bars).
    # Each full turn contributes to every bar. Residues are consecutive cyclic
    # intervals, so adjacent lots share a boundary even across the wrap.
    counts, changes = Counter(), defaultdict(Counter, {0: Counter()})
    for lots in demand.values():
        pos = 0
        budget.tick(len(lots))
        for i, quantity in sorted(lots.items(), key=lambda item: (-item[1], item[0])):
            full, tail = divmod(quantity, bars)
            end = (pos + tail) % bars
            if full or end < pos:
                counts[i] = full + int(end < pos)
            if tail:
                changes[pos][i] += 1
                changes[end][i] -= 1
            pos = end

    # Every bar in the group has the same number of slots of each width.
    # The sweep visits only change points; a quantity of millions costs
    # exactly as many intervals as a small lot with the same residue.
    packed = Counter()
    edges = sorted(changes) + [bars]
    for start, end in zip(edges, edges[1:]):
        budget.tick(1 + len(counts) + len(changes[start]))
        if cancelled():
            raise Stop("cancelled")
        for i, delta in changes[start].items():
            counts[i] += delta
            if not counts[i]:
                del counts[i]
        packed[tuple(sorted(counts.items()))] += end - start
        if len(packed) >= len(group):
            return None
    return packed


def align_equal_widths(rows, widths, budget, cancelled):
    """Reduce support only within a fixed stock and physical cutting geometry."""
    groups = defaultdict(list)
    candidate = None
    try:
        for (stock, shape), repeat in rows.items():
            budget.tick(1 + len(shape))
            if cancelled():
                raise Stop("cancelled")
            slots = Counter()
            for i, n in shape:
                slots[widths[i]] += n
            groups[stock, tuple(sorted(slots.items()))].append((shape, repeat))
        for (stock, _), group in groups.items():
            if len(group) < 2:
                continue
            packed = _align_lots(widths, group, budget, cancelled)
            if packed is None:
                continue
            if candidate is None:
                budget.tick(len(rows))
                candidate = rows.copy()
            for shape, _ in group:
                del candidate[stock, shape]
            for shape, repeat in packed.items():
                candidate[stock, shape] = repeat
        budget.tick(0)
    except Stop as exc:
        return None, str(exc)
    except MemoryError:
        return None, "memory"
    return candidate, "pass_complete"
