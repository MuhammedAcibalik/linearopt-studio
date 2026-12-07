"""Certified dual (Farley) lower bounds — proprietary, exact integer arithmetic.

For ANY non-negative dual vector y (here: integer profits p_i = floor(y_i * 1e6)) and per-bar cost c_s > 0:
    every bar of stock s yields at most z_s = max{ p·a : Σ w_i a_i ≤ C_s, 0 ≤ a_i ≤ d_i, a ∈ Z } dual value,
    hence  Σ_s c_s x_s ≥ Σ_i d_i p_i / max_s (z_s / c_s)   for every feasible plan.
The duals may come from an untrusted LP (HiGHS); validity depends only on this exact recomputation.
If the knapsack search hits its node limit, z_s is replaced by its fractional upper bound (still valid).
"""
from bisect import bisect_right
from fractions import Fraction
from math import ceil, floor, isfinite, gcd
from array import array
from collections import deque
from functools import cmp_to_key, reduce

DUAL_SCALE = 10**6
NODE_LIMIT = 200_000
DP_WORK = 500_000


def _binary_knapsack(profits, weights, bounds, unit, capacity, items, checkpoint):
    """Exact 0–1 DP over binary demand groups, with vectorized integer updates."""
    import numpy as np

    if checkpoint:
        checkpoint()
    values = np.zeros(capacity + 1, dtype=np.int64)
    layers = []
    for i in items:
        weight = weights[i] // unit
        remaining = min(bounds[i], capacity // weight)
        group = 1
        while remaining:
            if checkpoint:
                checkpoint()
            quantity = min(remaining, group)
            shift = weight * quantity
            candidates = values[:-shift] + profits[i] * quantity
            target = values[shift:]
            layers.append((i, quantity, shift, np.packbits(candidates > target, bitorder="little")))
            np.maximum(target, candidates, out=target)
            remaining -= quantity
            group *= 2
    counts, remaining = [0] * len(profits), capacity
    for i, quantity, shift, choices in reversed(layers):
        if checkpoint:
            checkpoint()
        cell = remaining - shift
        if cell >= 0 and int(choices[cell // 8]) & (1 << (cell % 8)):
            counts[i] += quantity
            remaining -= shift
    return int(values[capacity]), True, tuple(counts)


def _dynamic_knapsack(profits, weights, bounds, cap, items, *, fast_dp=False, checkpoint=None):
    """Exact bounded-knapsack DP on the weight gcd lattice, O(types * capacity).

    Each residue class uses a monotone deque over the previous item layer.
    Separate choice layers make traceback immune to overwritten DP cells. Work
    and storage gates apply BEFORE allocation; big capacities use bounded B&B.
    """
    if checkpoint:
        checkpoint()
    unit = reduce(gcd, (weights[i] for i in items))
    capacity = cap // unit
    first = items[0]
    if all(profits[i] * weights[first] == profits[first] * weights[i] for i in items):
        groups = sum(min(bounds[i], cap // weights[i]).bit_length() for i in items)
        if capacity > 200000 or capacity * groups > 32_000_000:
            return None
        # Weight-proportional profits reduce to bounded subset sum. Bitset
        # shifts enumerate reachable weights exactly; binary groups preserve
        # every quantity 0..bound and traceback uses immutable prior layers.
        bits, layers = 1, []
        mask = (1 << (capacity + 1)) - 1
        for i in items:
            left, group = min(bounds[i], cap // weights[i]), 1
            while left:
                if checkpoint:
                    checkpoint()
                q = min(group, left)
                w = q * (weights[i] // unit)
                layers.append((i, q, w, bits))
                bits = (bits | (bits << w)) & mask
                left -= q
                group *= 2
        target = bits.bit_length() - 1
        value = target * unit * profits[first] // weights[first]
        vector = [0] * len(profits)
        for i, q, w, previous in reversed(layers):
            if checkpoint:
                checkpoint()
            if not ((previous >> target) & 1):
                vector[i] += q
                target -= w
        return value, True, tuple(vector)
    if capacity > 20000 or capacity * len(items) > DP_WORK:
        return None
    if fast_dp and max(profits[i] for i in items) * (cap // min(weights[i] for i in items)) < 2**63:
        return _binary_knapsack(profits, weights, bounds, unit, capacity, items, checkpoint)
    dp = [0] * (capacity + 1)  # at-most capacity; unused space is allowed
    layers = []
    for i in items:
        if checkpoint:
            checkpoint()
        w, p = weights[i] // unit, profits[i]
        b = min(bounds[i], capacity // w)
        nxt = [0] * (capacity + 1)
        choices = array("I", [0]) * (capacity + 1)
        for residue in range(min(w, capacity + 1)):
            if checkpoint and residue % 16 == 0:
                checkpoint()
            window = deque()
            for q, c in enumerate(range(residue, capacity + 1, w)):
                if checkpoint and q and q % 16 == 0:
                    checkpoint()
                value = dp[c] - q * p
                while window and window[-1][1] <= value:
                    window.pop()
                window.append((q, value))
                while window[0][0] < q - b:
                    window.popleft()
                old_q, base = window[0]
                nxt[c] = base + q * p
                choices[c] = q - old_q
        layers.append((i, w, choices))
        dp = nxt
    vector, c = [0] * len(profits), capacity
    for idx, (i, w, choices) in enumerate(reversed(layers)):
        if checkpoint and idx % 16 == 0:
            checkpoint()
        vector[i] = choices[c]
        c -= vector[i] * w
    return dp[capacity], True, tuple(vector)


def knapsack_upper(profits, weights, bounds, cap, node_limit=NODE_LIMIT, dynamic=True, *, fast_dp=False,
                   fast_search=False, checkpoint=None):
    """Return an integer upper bound, its exactness flag and a feasible pattern."""
    if checkpoint:
        checkpoint()
    items = [i for i in range(len(profits)) if profits[i] > 0 and bounds[i] > 0 and weights[i] <= cap]
    if fast_search:
        def compare(a, b):
            delta = profits[b] * weights[a] - profits[a] * weights[b]
            return (delta > 0) - (delta < 0)
        items.sort(key=cmp_to_key(compare))
    else:
        items.sort(key=lambda i: Fraction(profits[i], weights[i]), reverse=True)
    use_dp = dynamic and bool(items) and node_limit >= 4096 and cap // reduce(gcd, (weights[i] for i in items)) <= min(20000, DP_WORK // len(items))
    if dynamic and items and node_limit >= 4096 and all(profits[i] * weights[items[0]] == profits[items[0]] * weights[i] for i in items):
        result = _dynamic_knapsack(profits, weights, bounds, cap, items, checkpoint=checkpoint)
        if result is not None:
            return result

    def frac_ub(k, c):
        v = Fraction(0)
        for n, i in enumerate(items[k:]):
            if checkpoint and n % 16 == 0:
                checkpoint()
            q = min(Fraction(bounds[i]), Fraction(c, weights[i]))
            v += q * profits[i]
            c -= q * weights[i]
            if c <= 0:
                break
        return v

    if fast_search:
        # The density-ordered fractional optimum is full groups followed by
        # at most one fractional group. Prefixes and integers avoid per-node
        # Fraction construction and also support a sibling's tighter cap.
        weight_prefix, profit_prefix = [0], [0]
        for idx, i in enumerate(items):
            if checkpoint and idx % 32 == 0:
                checkpoint()
            weight_prefix.append(weight_prefix[-1] + weights[i] * bounds[i])
            profit_prefix.append(profit_prefix[-1] + profits[i] * bounds[i])

        def fraction_at(k, c):
            target = weight_prefix[k] + c
            end = bisect_right(weight_prefix, target, k + 1) - 1
            value = profit_prefix[end] - profit_prefix[k]
            if end == len(items):
                return value, 1
            i = items[end]
            return value * weights[i] + (target - weight_prefix[end]) * profits[i], weights[i]

    best, nodes, best_vec = 0, 0, ()
    stack = [(0, cap, 0, (), None)]
    while stack:
        if checkpoint and nodes % 8 == 0:
            checkpoint()
        k, c, val, chosen, quantity = stack.pop()
        nodes += 1
        if nodes > (min(512, node_limit) if use_dp else node_limit):
            if use_dp:
                return _dynamic_knapsack(profits, weights, bounds, cap, items, fast_dp=fast_dp, checkpoint=checkpoint)
            if fast_search:
                numerator, denominator = fraction_at(0, cap)
                upper = numerator // denominator
            else:
                upper = floor(frac_ub(0, cap))
            return max(best, upper), False, _vec(items, best_vec, len(profits))
        if val > best:
            best, best_vec = val, chosen
        if k == len(items):
            continue
        if fast_search:
            if quantity is None:
                numerator, denominator = fraction_at(k, c)
            else:
                i = items[k]
                numerator, denominator = fraction_at(k + 1, c - quantity * weights[i])
                numerator += quantity * profits[i] * denominator
            if numerator <= (best - val) * denominator:
                continue
        elif val + frac_ub(k, c) <= best:
            continue
        i = items[k]
        q = min(bounds[i], c // weights[i]) if quantity is None else quantity
        # Lazy siblings: huge multiplicities must not allocate millions of stack
        # entries before the node limit has a chance to protect memory.
        if q > 0:
            stack.append((k, c, val, chosen, q - 1))
        stack.append((k + 1, c - q * weights[i], val + q * profits[i], chosen + (q,), None))
    if checkpoint:
        checkpoint()
    return best, True, _vec(items, best_vec, len(profits))


def _vec(items, chosen, n):
    a = [0] * n
    for i, q in zip(items, chosen):
        a[i] = q
    return tuple(a)


def bar_costs(cp, kind):
    return [1 if kind == "stock_count" else s["L"] if kind == "total_stock_length" else s["cost"] for s in cp["stocks"]]


def purchase_cover(cp, divisor, prefix_kind, target_kind, checkpoint):
    """Necessary stock-purchase rows. Zero uses padded width; others count a subset."""
    groups = {}
    for i, stock in enumerate(cp["stocks"]):
        if stock["avail"] != 0:
            groups.setdefault(stock["material"], []).append((i, stock))
    parts = {}
    for p in cp["parts"]:
        parts.setdefault(p["material"], []).append((p["w"], p["d"]))
    prefix_costs, target_costs = bar_costs(cp, prefix_kind), bar_costs(cp, target_kind)
    rows = []
    for material, items in parts.items():
        checkpoint()
        stocks = groups.get(material, [])
        if not stocks:
            return None
        offers = []
        if divisor == 0:
            demand = sum(w * q for w, q in items)
            offers = [(s["C"], prefix_costs[i], target_costs[i], s["avail"]) for i, s in stocks]
        else:
            reference = max((s["C"] for _, s in stocks if s["avail"] is None), default=max(s["C"] for _, s in stocks))
            selected = sorted((w, q) for w, q in items if divisor == 1 or divisor * w > reference)
            demand = sum(q for _, q in selected)
            for i, stock in stocks:
                free, capacity = stock["C"], 0
                slots = cp["constraints"].get("max_pieces_per_pattern", demand)
                for w, q in selected:
                    take = min(q, free // w, slots)
                    if not take:
                        break
                    free -= w * take
                    slots -= take
                    capacity += take
                if capacity:
                    offers.append((capacity, prefix_costs[i], target_costs[i], stock["avail"]))
        if demand:
            rows.append((demand, offers))
    return rows or None


def purchase_multipliers(rows, checkpoint):
    """Positive breakpoints of the fractional purchase bound in the fixed metric."""
    for _, offers in rows:
        for i, (a, c, t, _) in enumerate(offers):
            checkpoint()
            for b, d, u, _ in offers[i + 1:]:
                if c * b != d * a:
                    multiplier = Fraction(u * a - t * b, c * b - d * a)
                    if multiplier > 0:
                        yield multiplier


def purchase_prefix_bound(rows, fixed, multiplier, checkpoint):
    """Relax purchases to fractional units, then subtract the fixed contribution."""
    total = -fixed * multiplier
    for remaining, offers in rows:
        checkpoint()
        rates = [(Fraction(target + multiplier * prefix, capacity), capacity, available)
                 for capacity, prefix, target, available in offers]
        for rate, capacity, available in sorted(rates, key=lambda o: o[0]):
            take = remaining if available is None else min(remaining, capacity * available)
            total += take * rate
            remaining -= take
            if not remaining:
                break
        if remaining:
            return None
    return ceil(total)


def certify(cp, kind, profits, node_limit=NODE_LIMIT, dynamic=True, separated=False, *, checkpoint=None):
    """Valid integer lower bound on objective `kind` (stock_count | total_stock_length | material_cost) or None."""
    if checkpoint:
        checkpoint()
    parts, stocks = cp["parts"], cp["stocks"]
    if kind not in ("stock_count", "total_stock_length", "material_cost") or not isinstance(profits, (list, tuple)) or \
            len(profits) != len(parts) or any(type(p) is not int or p < 0 or p.bit_length() > 1024 for p in profits):
        return None
    num = sum(p["d"] * profits[i] for i, p in enumerate(parts))
    if num == 0:
        return None
    if separated:
        return _separated_bound(cp, kind, profits, node_limit, dynamic, checkpoint)
    costs = bar_costs(cp, kind)
    ratio = None
    for s_idx, s in enumerate(stocks):
        if checkpoint:
            checkpoint()
        if s["avail"] == 0:
            continue
        pr = [profits[i] if parts[i]["material"] == s["material"] else 0 for i in range(len(parts))]
        z, _, _ = knapsack_upper(pr, [p["w"] for p in parts], [p["d"] for p in parts], s["C"], node_limit=node_limit, dynamic=dynamic, checkpoint=checkpoint)
        if z == 0:
            continue
        if costs[s_idx] <= 0:
            return None  # a free bar type makes the bound vacuous
        r = Fraction(z, costs[s_idx])
        ratio = r if ratio is None or r > ratio else ratio
    if ratio is None:
        return None
    return ceil(Fraction(num) / ratio)


def _separated_bound(cp, kind, profits, node_limit, dynamic, checkpoint):
    """Fractional cover by material with per-stock checked pricing capacities.

    For each material, the real plan buys x_s bars and must cover dual demand:
        sum(z_s * x_s) >= sum(d_i * p_i), 0 <= x_s <= availability_s.
    Each z_s bounds one bar's dual profit. Allowing fractional purchases and
    filling by increasing exact cost per dual unit gives the relaxation minimum.
    Costs are integer and materials independent, so each minimum is rounded up.
    """
    by_material = {}
    for p, profit in zip(cp["parts"], profits):
        if profit:
            by_material.setdefault(p["material"], []).append((p["w"], p["d"], profit))
    costs = bar_costs(cp, kind)
    total = 0
    max_pieces = cp["constraints"].get("max_pieces_per_pattern")
    for material, items in by_material.items():
        if checkpoint:
            checkpoint()
        remaining = sum(q * p for _, q, p in items)
        weight, demand, profit = zip(*items)
        constant = len(set(profit)) == 1
        shortest = sorted(zip(weight, demand)) if constant else []
        prices, offers = {}, []
        for stock, cost in zip(cp["stocks"], costs):
            if checkpoint:
                checkpoint()
            if stock["material"] != material or stock["avail"] == 0:
                continue
            capacity = stock["C"]
            if capacity not in prices:
                if constant:
                    # With equal profits the shortest pieces maximize count.
                    free, slots = capacity, max_pieces if max_pieces is not None else sum(demand)
                    unit_count = 0
                    for w, q in shortest:
                        take = min(q, free // w, slots)
                        if not take:
                            break
                        unit_count += take
                        free -= w * take
                        slots -= take
                    prices[capacity] = unit_count * profit[0]
                else:
                    prices[capacity], _, _ = knapsack_upper(profit, weight, demand, capacity,
                                                            node_limit=node_limit, dynamic=dynamic, checkpoint=checkpoint)
            z = prices[capacity]
            if not constant and max_pieces is not None and z:
                # Ignore widths for a separate profit ceiling, retaining the
                # necessary cardinality constraint and only compatible types.
                slots, count_bound = max_pieces, 0
                for p, q in sorted(((p, q) for w, q, p in items if w <= capacity), reverse=True):
                    take = min(slots, q)
                    count_bound += take * p
                    slots -= take
                    if not slots:
                        break
                z = min(z, count_bound)
            if z:
                offers.append((Fraction(cost, z), z, stock["avail"]))
        value = _fractional_cover(remaining, offers, checkpoint)
        if value is None:
            return None
        total += value
    return total


def _fractional_cover(remaining, offers, checkpoint=None):
    value = Fraction(0)
    for rate, ceiling, available in sorted(offers, key=lambda offer: offer[0]):
        if checkpoint:
            checkpoint()
        take = remaining if available is None else min(remaining, ceiling * available)
        value += take * rate
        remaining -= take
        if not remaining:
            return ceil(value)
    return None


# The following work limits are part of the farley/v4 replay contract.
V4_QUERY_NODES = 131_072
V4_DP_CELLS = 250_000
V4_BITSET_WORK = 32_000_000


def _shared_prices(items, capacities, slots, checkpoint):
    """Exact at-most-capacity queries on one gcd lattice, or decline before allocation."""
    checkpoint()
    width = capacities[-1]
    if width > 200_000:
        return None
    groups = []
    for weight, limit, profit in items:
        checkpoint()
        left, take = min(limit, width // weight, slots), 1
        while left:
            count = min(left, take)
            groups.append((count * weight, count, count * profit))
            left -= count
            take *= 2
    binding = slots < min(sum(q for _, q, _ in items), width // min(w for w, _, _ in items))
    ref_weight, _, ref_profit = items[0]
    proportional = all(p * ref_weight == ref_profit * w for w, _, p in items)
    if proportional and not binding and width * len(groups) <= V4_BITSET_WORK:
        bits = 1
        mask = (1 << (width + 1)) - 1
        for weight, _, _ in groups:
            checkpoint()
            bits = (bits | (bits << weight)) & mask
        return {cap: ((bits & ((1 << (cap + 1)) - 1)).bit_length() - 1) * ref_profit // ref_weight
                for cap in capacities}
    layers = slots + 1 if binding else 1
    if width > 20_000 or (width + 1) * layers * max(1, len(groups)) > V4_DP_CELLS:
        return None
    checkpoint()
    values = [[0] * (width + 1) for _ in range(layers)]
    for weight, count, profit in groups:
        checkpoint()
        if not binding:
            count = 0
        for n in range(layers - 1, count - 1, -1):
            current, previous = values[n], values[n - count]
            for cap in range(width, weight - 1, -1):
                if cap % 16 == 0:
                    checkpoint()
                current[cap] = max(current[cap], previous[cap - weight] + profit)
    return {cap: values[-1][cap] for cap in capacities}


def pricing_ceilings(items, capacities, slots=None, checkpoint=lambda: None):
    """Return capacity -> (valid profit ceiling, exact).

    Items are (positive padded width, finite demand, signed integer profit).
    The empty pattern is allowed in the relaxation, so nonpositive profits
    cannot improve the maximum. No stock identity or availability is merged.
    """
    checkpoint()
    capacities = sorted(set(capacities))
    if not capacities:
        return {}
    grouped = {}
    for weight, limit, profit in items:
        if profit > 0 and limit > 0 and weight <= capacities[-1]:
            grouped[weight, profit] = grouped.get((weight, profit), 0) + limit
    if not grouped:
        return dict.fromkeys(capacities, (0, True))
    unit = reduce(gcd, (weight for weight, _ in grouped))
    items = [(weight // unit, limit, profit) for (weight, profit), limit in sorted(grouped.items())]
    normalized = sorted({cap // unit for cap in capacities})
    weights, bounds, profits = zip(*items)
    demand, minimum = sum(bounds), min(weights)
    max_count = min(demand, normalized[-1] // minimum)
    slots = max_count if slots is None else min(slots, max_count)
    if not slots:
        return dict.fromkeys(capacities, (0, True))
    shared = _shared_prices(items, normalized, slots, checkpoint)
    if shared is not None:
        checkpoint()
        return {cap: (shared[cap // unit], True) for cap in capacities}

    by_profit = sorted(zip(profits, weights, bounds), reverse=True)
    node_limit = min(4096, V4_QUERY_NODES // len(normalized))
    prices = {}
    for cap in normalized:
        checkpoint()
        # The deterministic fallback is an upper bound even if the integer
        # search reaches its node limit. Never label an incomplete search exact.
        value, exact, _ = knapsack_upper(profits, weights, bounds, cap, node_limit=node_limit,
                                        fast_search=True, dynamic=False, checkpoint=checkpoint)
        if slots < min(demand, cap // minimum):
            left, cardinality = slots, 0
            for profit, weight, limit in by_profit:
                if weight <= cap:
                    take = min(left, limit, cap // weight)
                    cardinality += profit * take
                    left -= take
                    if not left:
                        break
            value, exact = min(value, cardinality), False
        prices[cap] = value, exact
    checkpoint()
    return {cap: prices[cap // unit] for cap in capacities}


def certify_integer(cp, kind, profits, separated, checkpoint=lambda: None):
    """farley/v4 only. Historical certificate versions keep their own pricing."""
    if (kind not in ("stock_count", "material_cost", "total_stock_length")
            or len(profits) != len(cp["parts"])
            or any(type(p) is not int or p < 0 or p.bit_length() > 1024 for p in profits)):
        return None
    items, offers = {}, {}
    for part, profit in zip(cp["parts"], profits):
        if profit:
            items.setdefault(part["material"], []).append((part["w"], part["d"], profit))
    for stock, cost in zip(cp["stocks"], bar_costs(cp, kind)):
        if stock["avail"] != 0 and stock["material"] in items:
            offers.setdefault(stock["material"], []).append((stock["C"], stock["avail"], cost))
    if not items or items.keys() - offers.keys():
        return None
    total, demand, max_ratio = 0, 0, None
    for material, group in items.items():
        checkpoint()
        stock = offers[material]
        cover = sum(q * p for _, q, p in group)
        ceilings = pricing_ceilings(group, [cap for cap, _, _ in stock],
                                    cp["constraints"].get("max_pieces_per_pattern"), checkpoint)
        usable = [(ceilings[cap][0], avail, cost) for cap, avail, cost in stock if ceilings[cap][0]]
        if not usable:
            return None
        if separated:
            value = _fractional_cover(cover, [(Fraction(cost, price), price, avail) for price, avail, cost in usable], checkpoint)
            if value is None:
                return None
            total += value
        else:
            if any(cost == 0 for _, _, cost in usable):
                return None
            ratio = max(Fraction(price, cost) for price, _, cost in usable)
            max_ratio = ratio if max_ratio is None else max(max_ratio, ratio)
            demand += cover
    checkpoint()
    return total if separated else ceil(Fraction(demand) / max_ratio)


def scaled(y, checkpoint=None):
    if checkpoint:
        checkpoint()
    if not isinstance(y, (list, tuple)) or any(type(v) not in (int, float) or not isfinite(v) for v in y):
        raise ValueError("invalid dual vector")
    out = []
    for idx, v in enumerate(y):
        if checkpoint and idx and idx % 64 == 0:
            checkpoint()
        out.append(floor(max(Fraction(0), Fraction(str(v))) * DUAL_SCALE))
    return out


def _fixed_count_price(offers, bars, demand, checkpoint):
    """Dualize one coverage row and minimize shifted prices at fixed count.

    Each offer is (capacity, unit price, availability). At fixed integer count,
    buying the cheapest shifted units first minimizes that part of the dual.
    Every nonnegative rational multiplier gives a bound.
    """
    points = sorted({(capacity, price) for capacity, price, _ in offers})
    multipliers = {Fraction(0)}
    # Bound work for large catalogs. Adjacent breakpoints still give valid duals.
    if len(points) <= 16:
        pairs = ((a, b) for i, a in enumerate(points) for b in points[i + 1:])
    else:
        pairs = zip(points, points[1:])
    for (a, x), (b, y) in pairs:
        if b > a and y > x:
            multipliers.add(Fraction(y - x, b - a))
    best = None
    for multiplier in sorted(multipliers):
        checkpoint()
        remaining, value = bars, multiplier * demand
        shifted = sorted(((price - multiplier * capacity, available) for capacity, price, available in offers),
                         key=lambda item: item[0])
        for price, available in shifted:
            take = remaining if available is None else min(remaining, available)
            value += take * price
            remaining -= take
            if not remaining:
                break
        if remaining:
            return None
        value = ceil(value)
        best = value if best is None else max(best, value)
    return best


def _cover_count(offers, demand):
    bars = 0
    for capacity, _, available in sorted(offers, key=lambda item: -item[0]):
        use = (demand + capacity - 1) // capacity
        if available is None or use <= available:
            return bars + use
        demand -= available * capacity
        bars += available
    return None


def fixed_stock_bounds(cp, bars, field, checkpoint, sign=1):
    """Bound the named stock metric using count- and width-cover relaxations."""
    parts = {}
    for p in cp["parts"]:
        parts.setdefault(p["material"], []).append((p["w"], p["d"]))
    stock_groups = {m: [] for m in parts}
    for s in cp["stocks"]:
        if s["avail"] != 0 and s["material"] in parts:
            stock_groups[s["material"]].append(s)
    best = None
    for width_cover in (False, True):
        groups = []
        for material, items in parts.items():
            checkpoint()
            ordered = sorted(items)
            demand = sum(q * (w if width_cover else 1) for w, q in ordered)
            offers = []
            max_pieces = cp["constraints"].get("max_pieces_per_pattern", demand)
            for s in stock_groups[material]:
                checkpoint()
                if s["C"] < ordered[0][0]:
                    continue
                capacity = s["C"]
                if not width_cover:
                    free, capacity = s["C"], 0
                    for w, q in ordered:
                        take = min(q, free // w, max_pieces - capacity)
                        if not take:
                            break
                        capacity += take
                        free -= take * w
                offers.append((capacity, sign * s[field], s["avail"]))
            minimum = _cover_count(offers, demand)
            if minimum is None:
                return None
            groups.append((offers, demand, minimum))
        minimum = sum(group[2] for group in groups)
        if minimum > bars:
            return None
        if minimum == bars:
            value = sum(_fixed_count_price(offers, n, demand, checkpoint) for offers, demand, n in groups)
        else:
            # Material counts are unknown. Pool offers and demands, but keep
            # exact total count and finite availability in this relaxation.
            value = _fixed_count_price([offer for offers, _, _ in groups for offer in offers],
                                       bars, sum(group[1] for group in groups), checkpoint)
            if value is None:
                return None
        best = value if best is None else max(best, value)
    return best


def level_bounds(cp, cert):
    """Map certified per-kind bounds to the objective levels they bound."""
    parts_len = sum(p["l"] * p["d"] for p in cp["parts"])
    out = {}
    for o in cp["objectives"]:
        if o in cert:
            out[o] = cert[o]
        elif o == "scrap_length" and cp["rules"]["rmin"] == 0 and "total_stock_length" in cert:
            out[o] = cert["total_stock_length"] - parts_len  # no remnant retained: scrap = Σ L − Σ parts
    return out
