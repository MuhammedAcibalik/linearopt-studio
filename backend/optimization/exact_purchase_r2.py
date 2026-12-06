"""Bounded, integer-only purchase exchanges over sparse repeated patterns."""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
import re

from .exact_k_budget import Budget, Stop
from .exact_plan_guard import MAX_DENSE_CELLS
from .sparse_plan import SparsePlan, ordering

FEATURES = frozenset(("recovery", "index", "master", "ledger"))
NONZERO = re.compile(rb"[^\x00]")


def _pairs(counts):
    # Sparse plans usually have only a few small multiplicities. The byte
    # scan keeps dense compatibility without truncating large multiplicities.
    try:
        packed = bytes(counts)
    except ValueError:
        return tuple((i, n) for i, n in enumerate(counts) if n)
    return tuple((m.start(), packed[m.start()]) for m in NONZERO.finditer(packed))


def _edited(pairs, outgoing, incoming):
    counts = dict(pairs)
    if outgoing is not None:
        if counts[outgoing] == 1:
            del counts[outgoing]
        else:
            counts[outgoing] -= 1
    if incoming is not None:
        counts[incoming] = counts.get(incoming, 0) + 1
    return tuple(sorted(counts.items()))


def _replacement(outgoing, replacement_widths, replacements, deficit, spare, transfer, budget, stats, indexed):
    for width, index in outgoing:
        budget.tick()
        stats["index_queries"] += 1
        if transfer and deficit <= width <= spare:
            return index, None
        if not indexed:
            budget.tick(len(replacements))
            stats["replacement_coefficients"] += len(replacements)
            match = min((j for w, j in replacements if deficit <= width - w <= spare), default=None)
            if match is not None:
                return index, match
            continue
        start = bisect_left(replacement_widths, width - spare)
        stop = bisect_right(replacement_widths, width - deficit, lo=start)
        if start < stop:
            budget.tick(stop - start)
            stats["replacement_coefficients"] += stop - start
            return index, min(replacements[j][1] for j in range(start, stop))
    return None


def _indexed_shape(shape, weights):
    return sorted((weights[index], index) for index, _ in shape)


def _move(plan, used, old, new, number):
    for row in old:
        plan[row] -= number
        used[row[0]] -= number
    for row in new:
        plan[row] += number
        used[row[0]] += number


def _remaining(stocks, used, stock, limit):
    avail = stocks[stock]["avail"]
    return limit if avail is None else min(limit, avail - used[stock])


def _place_piece(rows, capacity, weights, part, budget, depth):
    if depth == 0:
        return False
    donors = []
    width = weights[part]
    for row, repeats in rows.items():
        budget.tick(1 + len(row))
        if repeats <= 0:
            continue
        spare = capacity - sum(weights[j] * n for j, n in row)
        if spare >= width:
            rows[row] -= 1
            rows[_edited(row, None, part)] += 1
            return True
        donors.append((row, spare))
    for row, spare in donors:
        for smaller, _ in row:
            budget.tick()
            if 0 < width - weights[smaller] <= spare:
                rows[row] -= 1
                if _place_piece(rows, capacity, weights, smaller, budget, depth - 1):
                    rows[_edited(row, smaller, part)] += 1
                    return True
                rows[row] += 1
    return False


def _evacuate(plan, used, cheap, floor, longest, capacity, weights, budget):
    regular = Counter({shape: quantity for (s, shape), quantity in plan.items() if s == cheap and quantity})
    if sum(regular.values()) != floor + 1:
        return False
    source = next((shape for shape in regular if all(2 * weights[j] <= longest for j, _ in shape)), None)
    if source is None:
        return False
    count = sum(n for _, n in source)
    budget.tick(count)
    proposal = regular.copy()
    proposal[source] -= 1
    parts = sorted((j for j, n in source for _ in range(n)), key=weights.__getitem__, reverse=True)
    if not all(_place_piece(proposal, capacity, weights, j, budget, 4) for j in parts):
        return False
    for shape in regular:
        plan[cheap, shape] = 0
    for shape, quantity in proposal.items():
        if quantity:
            plan[cheap, shape] = quantity
    used[cheap] -= 1
    return True


def _wide_exchange(cp, plan, used, groups, weights, loads, offers, budget, stats, indexed):
    stocks = cp["stocks"]
    for material in sorted(groups):
        rows = groups[material]
        pool = offers[material]
        cheap = min(pool, key=lambda j: (stocks[j]["cost"], stocks[j]["avail"] is not None, -stocks[j]["C"], j))
        if stocks[cheap]["avail"] is not None or stocks[cheap]["cost"] == 0:
            continue
        longest = max(stocks[j]["C"] for j in pool)
        floor = sum(p["d"] for p in cp["parts"] if p["material"] == material and 2 * p["w"] > longest)
        bars = sum(plan[row] for row in rows)
        if not floor or not floor <= bars <= floor + 1:
            continue
        capacity = stocks[cheap]["C"]
        partners = []
        for s, shape in rows:
            if s == cheap:
                budget.tick(1 + len(shape))
                options = _indexed_shape(shape, weights)
                partners.append((loads[shape], ordering((s, shape, 1)), shape, options,
                                 [w for w, _ in options]))
        partners.sort()
        for source in rows:
            s, old = source
            if stocks[s]["cost"] <= stocks[cheap]["cost"]:
                continue
            budget.tick(1 + len(old))
            deficit = loads[old] - capacity
            if deficit <= 0:
                count = plan[source]
                _move(plan, used, (source,), ((cheap, old),), count)
                stats["repriced_bars"] += count
                continue
            outgoing = [(weights[j], j) for j, _ in old]
            transfer = sum(n for _, n in old) > 1
            for load, _, peer, options, widths in partners:
                budget.tick()
                spare = capacity - load
                if not plan[source] or spare < deficit:
                    break
                donor = cheap, peer
                count = min(plan[source], plan[donor])
                if count <= 0:
                    continue
                move = _replacement(outgoing, widths, options, deficit, spare, transfer, budget, stats, indexed)
                if move:
                    j, k = move
                    target = ((cheap, _edited(old, j, k)), (cheap, _edited(peer, k, j)))
                    _move(plan, used, (source, donor), target, count)
                    stats["exchange_bars"] += count
                    stats["exchanges"] += 1
        if bars == floor + 1 and _evacuate(plan, used, cheap, floor, longest, capacity, weights, budget):
            stats["evacuated_bars"] += 1


def _finite_exchange(cp, plan, used, groups, weights, loads, offers, budget, stats):
    stocks = cp["stocks"]
    max_pieces = cp["constraints"].get("max_pieces_per_pattern")
    for material in sorted(groups):
        rows = sorted(groups[material], key=lambda row: (-stocks[row[0]]["cost"], ordering((*row, 1))))
        choices = sorted(offers[material], key=lambda j: (stocks[j]["cost"], stocks[j]["L"], j))
        partners = []
        for stock, shape in rows:
            budget.tick(1 + len(shape))
            entries = _indexed_shape(shape, weights)
            partners.append((stocks[stock]["C"] - loads[shape], stock, shape, entries,
                             [w for w, _ in entries], sum(n for _, n in shape)))
        partners.sort(key=lambda r: (-r[0], ordering((r[1], r[2], 1))))
        for source in rows:
            old, shape = source
            budget.tick(1 + len(shape))
            if not plan[source]:
                continue
            outgoing = [(weights[j], j) for j, _ in shape]
            count = sum(n for _, n in shape)
            for stock in choices:
                budget.tick()
                if stocks[stock]["cost"] >= stocks[old]["cost"] or not plan[source]:
                    break
                amount = _remaining(stocks, used, stock, plan[source])
                if amount <= 0:
                    continue
                deficit = loads[shape] - stocks[stock]["C"]
                if deficit <= 0:
                    _move(plan, used, (source,), ((stock, shape),), amount)
                    stats["repriced_bars"] += amount
                    continue
                for spare, peer_stock, peer, entries, widths, peer_count in partners:
                    budget.tick()
                    if not plan[source] or spare < deficit:
                        break
                    donor = peer_stock, peer
                    if donor == source or plan[donor] <= 0:
                        continue
                    available = _remaining(stocks, used, stock, min(plan[source], plan[donor]))
                    if available <= 0:
                        break
                    transfer = count > 1 and (max_pieces is None or peer_count < max_pieces)
                    move = _replacement(outgoing, widths, entries, deficit, spare, transfer, budget, stats, True)
                    if move:
                        j, k = move
                        target = ((stock, _edited(shape, j, k)), (peer_stock, _edited(peer, k, j)))
                        _move(plan, used, (source, donor), target, available)
                        stats["exchange_bars"] += available
                        stats["exchanges"] += 1


def repair(cp, incumbent, deadline, *, work_limit=250_000, near_floor=False, indexed=True):
    """Return a complete candidate after a bounded pass on an already checked plan."""
    stats = dict(index_rows=0, index_cells=0, support_entries=0, index_queries=0, replacement_coefficients=0,
                 repriced_bars=0, exchange_bars=0, exchanges=0, evacuated_bars=0)
    if not incumbent or cp["objectives"][0] != "material_cost":
        return incumbent, stats
    width = len(cp["parts"])
    if len(incumbent) * width > MAX_DENSE_CELLS:
        stats.update(work=0, stop="representation_limit")
        return incumbent, stats
    stocks = cp["stocks"]
    weights = [p["w"] for p in cp["parts"]]
    offers, groups = defaultdict(list), defaultdict(list)
    for stock, data in enumerate(stocks):
        if data["avail"] != 0:
            offers[data["material"]].append(stock)
    plan, used, loads = Counter(), Counter(), {}
    budget = Budget(deadline, work_limit)
    reason = "completed"
    prepared = False
    try:
        for stock, counts, quantity in incumbent:
            budget.tick()
            shape = _pairs(counts)
            budget.tick(len(shape))
            stats["index_rows"] += 1
            stats["index_cells"] += width
            stats["support_entries"] += len(shape)
            if (stock, shape) not in plan:
                groups[stocks[stock]["material"]].append((stock, shape))
            plan[stock, shape] += quantity
            used[stock] += quantity
            if shape not in loads:
                loads[shape] = sum(weights[j] * n for j, n in shape)
        prepared = True
        if near_floor and not cp["constraints"]:
            _wide_exchange(cp, plan, used, groups, weights, loads, offers, budget, stats, indexed)
        else:
            _finite_exchange(cp, plan, used, groups, weights, loads, offers, budget, stats)
    except Stop as error:
        reason = str(error)
    stats.update(work=budget.work, stop=reason)
    if not prepared or not (stats["repriced_bars"] or stats["exchanges"] or stats["evacuated_bars"]):
        return incumbent, stats
    rows = tuple((stock, shape, repeats) for (stock, shape), repeats in plan.items() if repeats)
    return SparsePlan(width, rows).dense(), stats
