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


def _finite_exchange(cp, plan, used, groups, weights, loads, offers, budget, stats, *, field="cost"):
    """Improve a stock-only primary goal. Both source and peer stay nonempty."""
    stocks = cp["stocks"]
    max_pieces = cp["constraints"].get("max_pieces_per_pattern")
    for material in sorted(groups):
        rows = sorted(groups[material], key=lambda row: (-stocks[row[0]][field], ordering((*row, 1))))
        choices = sorted(offers[material], key=lambda j: (stocks[j][field], stocks[j]["L"], j))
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
                if stocks[stock][field] >= stocks[old][field] or not plan[source]:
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


class _TerminalBudget(Budget):
    """Poll cancellation across a whole pass, including repeated pair splits."""

    def __init__(self, deadline, limit, cancelled):
        super().__init__(deadline, limit)
        self.cancelled = cancelled
        self.next_check = 0

    def tick(self, n=1):
        if self.work >= self.next_check:
            if self.cancelled():
                raise Stop("cancelled")
            self.next_check = self.work + 128
        super().tick(n)


def _split_pair(a, b, widths, left, right, slots, budget):
    """Repartition one pair by counts, preserving original code identities.

    A left load in [total-right, left] suffices for both capacities. In the
    same way its cardinality must leave a nonempty, admissible right bar.
    The caller retains the original pair if this restricted search stops.
    """
    combined = Counter(dict(a))
    combined.update(dict(b))
    counts = sorted(combined.items())
    # A proposal only. Avoid recursion proportional to a large part catalog.
    if len(counts) > 16:
        return None
    pieces = sum(combined.values())
    minimum, maximum = max(1, pieces - slots), min(slots, pieces - 1)
    total = sum(widths[i] * q for i, q in counts)
    lower = total - right
    if lower > left or minimum > maximum:
        return None

    def search(index, load, n, rest, remaining, taken):
        budget.tick()
        if load + rest < lower or n + remaining < minimum:
            return None
        if load >= lower and n >= minimum:
            chosen = Counter(dict(taken))
            return tuple(taken), tuple(sorted((combined - chosen).items()))
        if index == len(counts):
            return None
        i, quantity = counts[index]
        w = widths[i]
        for use in range(min(quantity, maximum - n, (left - load) // w), -1, -1):
            solution = search(index + 1, load + w * use, n + use,
                              rest - w * quantity, remaining - quantity,
                              taken + [(i, use)] if use else taken)
            if solution is not None:
                return solution
        return None

    return search(0, 0, 0, total, pieces, [])


def _drop_bars(plan, used, stocks, partners, weights, slots, field, budget, stats):
    """Empty one bar into one or two existing bars without increasing any quota."""
    def merge(a, b):
        budget.tick(len(a) + len(b))
        counts = Counter(dict(a))
        counts.update(dict(b))
        return tuple(sorted(counts.items()))

    # Partners are in descending slack order. Two copies of the largest
    # slack give an optimistic upper bound even for a singleton row.
    for slack, old, shape in sorted(partners, key=lambda r: stocks[r[1]]["C"] - r[0]):
        budget.tick()
        load = stocks[old]["C"] - slack
        if load > 2 * partners[0][0]:
            break
        source = old, shape
        if not plan[source] or not stocks[old][field]:
            continue
        for i, (spare, left, a) in enumerate(partners):
            budget.tick()
            if not plan[source] or 2 * spare < load:
                break
            first = left, a
            if plan[first] <= int(first == source):
                continue
            combined = merge(shape, a)
            size = sum(q for _, q in combined)
            if spare >= load and size <= slots:
                removed = (source, first)
                number = min(plan[row] // k for row, k in Counter(removed).items())
                _move(plan, used, removed, ((left, combined),), number)
                stats["evacuated_bars"] += number
                continue
            if size >= 2 * slots:
                continue
            for j in range(i, len(partners)):
                other_spare, right, b = partners[j]
                budget.tick(1 + len(b))
                if not plan[source] or spare + other_spare < load:
                    break
                removed = (source, first, (right, b))
                number = min(plan[row] // k for row, k in Counter(removed).items())
                if not number or size + sum(q for _, q in b) > 2 * slots:
                    continue
                split = _split_pair(combined, b, weights, stocks[left]["C"], stocks[right]["C"],
                                    slots, budget)
                if split:
                    _move(plan, used, removed, ((left, split[0]), (right, split[1])), number)
                    stats["evacuated_bars"] += number
                    break


def _repack_pairs(cp, plan, used, offers, weights, field, budget, stats):
    """Try bar elimination and cheaper purchases on complete same-material rows."""
    stocks = cp["stocks"]
    slots = cp["constraints"].get("max_pieces_per_pattern", sum(p["d"] for p in cp["parts"]))
    groups = defaultdict(list)
    for (j, shape), reps in plan.items():
        budget.tick(1 + len(shape))
        if reps:
            load = sum(weights[i] * q for i, q in shape)
            groups[stocks[j]["material"]].append((stocks[j]["C"] - load, j, shape))
    for material in sorted(groups):
        partners = sorted(groups[material], reverse=True)
        _drop_bars(plan, used, stocks, partners, weights, slots, field, budget, stats)
        choices = sorted(offers[material], key=lambda j: (stocks[j][field], j))
        for slack, old, shape in sorted(partners, key=lambda r: -stocks[r[1]][field]):
            source = old, shape
            load = stocks[old]["C"] - slack
            for stock in choices:
                budget.tick()
                if not plan[source] or stocks[stock][field] >= stocks[old][field]:
                    break
                if _remaining(stocks, used, stock, plan[source]) <= 0:
                    continue
                for spare, other, peer in partners:
                    budget.tick()
                    if not plan[source] or spare < load - stocks[stock]["C"]:
                        break
                    donor = other, peer
                    if donor == source or not plan[donor]:
                        continue
                    number = _remaining(stocks, used, stock, min(plan[source], plan[donor]))
                    if number <= 0:
                        break
                    split = _split_pair(shape, peer, weights, stocks[stock]["C"], stocks[other]["C"],
                                        slots, budget)
                    if split:
                        _move(plan, used, (source, donor), ((stock, split[0]), (other, split[1])), number)
                        stats["repacked_bars"] += number


def _pack_short_rows(pieces, weights, capacity, slots, maximum, budget):
    """Pack a bounded multiset into at most maximum equal bars, or give up."""
    budget.tick(len(pieces))
    ordered = sorted(pieces, key=lambda i: (-weights[i], i))
    for best_fit in (True, False):
        room, bins = [], []
        for i in ordered:
            budget.tick()
            pick = None
            for pos, spare in enumerate(room):
                budget.tick()
                if weights[i] <= spare and len(bins[pos]) < slots:
                    if pick is None or spare < room[pick]:
                        pick = pos
                    if not best_fit or spare == weights[i]:
                        break
            if pick is None:
                if len(bins) >= maximum or weights[i] > capacity:
                    break
                pick = len(bins)
                bins.append([])
                room.append(capacity)
            room[pick] -= weights[i]
            bins[pick].append(i)
        else:
            return [tuple(sorted(Counter(row).items())) for row in bins]
    return None


def _consolidate(cp, plan, used, offers, weights, field, budget, stats):
    """Pool distributed slack, including capacity of replacement stock.

    For a fixed number of bars, the lightest bars minimize the total load.
    Capacity and cardinality are necessary tests only. A move needs a full
    integer packing, enough stock after release, and a strict primary win.
    """
    stocks = cp["stocks"]
    slots = cp["constraints"].get("max_pieces_per_pattern", 256)
    groups = defaultdict(list)
    for (j, shape), repeats in plan.items():
        budget.tick(1 + len(shape))
        if repeats:
            load = sum(weights[i] * n for i, n in shape)
            groups[stocks[j]["material"]].append((load, -stocks[j][field], j, shape))

    for material in sorted(groups):
        choices = sorted(offers[material], key=lambda j: (-stocks[j]["C"], stocks[j][field], j))
        bars, pieces, released = [], [], Counter()
        volume = price = widest = 0
        changed = False
        # Repeat counts can be large. Only expand the bounded neighborhood.
        for load, negative_price, old, shape in sorted(groups[material]):
            budget.tick(1 + len(shape))
            count = sum(n for _, n in shape)
            if len(pieces) + count > 256 or len(bars) == 64:
                break
            for _ in range(min(plan[old, shape], 64 - len(bars), (256 - len(pieces)) // count)):
                budget.tick(1 + count)
                bars.append((old, shape))
                released[old] += 1
                price -= negative_price
                volume += load
                for i, n in shape:
                    pieces.extend([i] * n)
                    widest = max(widest, weights[i])
                if len(bars) < 2 or price <= 0:
                    continue
                for j in choices:
                    budget.tick()
                    stock = stocks[j]
                    capacity = stock["C"]
                    if capacity < widest or capacity * (len(bars) - 1) < volume:
                        break
                    maximum = len(bars) - 1
                    if stock[field]:
                        maximum = min(maximum, (price - 1) // stock[field])
                    available = stock["avail"]
                    if available is not None:
                        maximum = min(maximum, available - used[j] + released[j])
                    if maximum * capacity < volume or maximum * slots < len(pieces):
                        continue
                    packed = _pack_short_rows(pieces, weights, capacity, slots, maximum, budget)
                    if packed is None:
                        continue
                    # Each occurrence consumes a physical copy. Release only
                    # the stock in this very move, also for repeated batches.
                    multiple = min(plan[row] // n for row, n in Counter(bars).items())
                    extra = len(packed) - released[j]
                    if available is not None and extra > 0:
                        multiple = min(multiple, (available - used[j]) // extra)
                    budget.tick(len(bars) + len(pieces))
                    _move(plan, used, bars, [(j, row) for row in packed], multiple)
                    stats["evacuated_bars"] += (len(bars) - len(packed)) * multiple
                    stats.setdefault("consolidations", []).append({
                        "before": len(bars), "after": len(packed), "batches": multiple,
                        "primary_decrease": (price - len(packed) * stock[field]) * multiple,
                    })
                    changed = True
                    break
                if changed:
                    break
            if changed:
                break


def repair(cp, incumbent, deadline, *, work_limit=250_000, near_floor=False, indexed=True,
           terminal=False, is_cancelled=None):
    """Return a complete candidate after a bounded pass on an already checked plan."""
    stats = dict(index_rows=0, index_cells=0, support_entries=0, index_queries=0, replacement_coefficients=0,
                 repriced_bars=0, exchange_bars=0, exchanges=0, evacuated_bars=0)
    primary = cp["objectives"][0]
    if not incumbent or (primary != "material_cost" and not (terminal and primary == "total_stock_length")):
        return incumbent, stats
    width = len(cp["parts"])
    sparse = isinstance(incumbent, SparsePlan)
    source = incumbent.rows if sparse else incumbent
    if len(source) * width > MAX_DENSE_CELLS:
        stats.update(work=0, stop="representation_limit")
        return incumbent, stats
    stocks = cp["stocks"]
    weights = [p["w"] for p in cp["parts"]]
    offers, groups = defaultdict(list), defaultdict(list)
    for stock, data in enumerate(stocks):
        if data["avail"] != 0:
            offers[data["material"]].append(stock)
    plan, used, loads = Counter(), Counter(), {}
    budget = (_TerminalBudget(deadline, work_limit, is_cancelled) if is_cancelled is not None
              else Budget(deadline, work_limit))
    reason = "completed"
    prepared = False
    try:
        for stock, counts, quantity in source:
            budget.tick()
            shape = counts if sparse else _pairs(counts)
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
        if terminal:
            field = "cost" if primary == "material_cost" else "L"
            stats["repacked_bars"] = 0
            _finite_exchange(cp, plan, used, groups, weights, loads, offers, budget, stats, field=field)
            _repack_pairs(cp, plan, used, offers, weights, field, budget, stats)
            _consolidate(cp, plan, used, offers, weights, field, budget, stats)
        elif near_floor and not cp["constraints"]:
            _wide_exchange(cp, plan, used, groups, weights, loads, offers, budget, stats, indexed)
        else:
            _finite_exchange(cp, plan, used, groups, weights, loads, offers, budget, stats)
    except Stop as error:
        reason = str(error)
    stats.update(work=budget.work, stop=reason)
    if (not prepared or reason == "cancelled"
            or not (stats["repriced_bars"] or stats["exchanges"] or stats["evacuated_bars"] or stats.get("repacked_bars"))):
        return incumbent, stats
    rows = tuple((stock, shape, repeats) for (stock, shape), repeats in plan.items() if repeats)
    if terminal:
        from .sparse_plan import decode, payload

        return decode(cp, payload(cp, rows)), stats
    return SparsePlan(width, rows).dense(), stats
