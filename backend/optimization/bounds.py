"""Certified dual (Farley) lower bounds — proprietary, exact integer arithmetic.

For ANY non-negative dual vector y (here: integer profits p_i = floor(y_i * 1e6)) and per-bar cost c_s > 0:
    every bar of stock s yields at most z_s = max{ p·a : Σ w_i a_i ≤ C_s, 0 ≤ a_i ≤ d_i, a ∈ Z } dual value,
    hence  Σ_s c_s x_s ≥ Σ_i d_i p_i / max_s (z_s / c_s)   for every feasible plan.
The duals may come from an untrusted LP (HiGHS); validity depends only on this exact recomputation.
If the knapsack search hits its node limit, z_s is replaced by its fractional upper bound (still valid).
"""
from fractions import Fraction
from math import ceil, floor, isfinite, gcd
from array import array
from collections import deque
from functools import reduce

DUAL_SCALE = 10**6
NODE_LIMIT = 200_000
DP_WORK = 500_000


def _dynamic_knapsack(profits, weights, bounds, cap, items):
    """Exact bounded-knapsack DP on the weight gcd lattice, O(types * capacity).

    Each residue class uses a monotone deque over the previous item layer.
    Separate choice layers make traceback immune to overwritten DP cells. Work
    and storage gates apply BEFORE allocation; big capacities use bounded B&B.
    """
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
            if not ((previous >> target) & 1):
                vector[i] += q
                target -= w
        return value, True, tuple(vector)
    if capacity > 20000 or capacity * len(items) > DP_WORK:
        return None
    dp = [0] * (capacity + 1)  # at-most capacity; unused space is allowed
    layers = []
    for i in items:
        w, p = weights[i] // unit, profits[i]
        b = min(bounds[i], capacity // w)
        nxt = [0] * (capacity + 1)
        choices = array("I", [0]) * (capacity + 1)
        for residue in range(min(w, capacity + 1)):
            window = deque()
            for q, c in enumerate(range(residue, capacity + 1, w)):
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
    for i, w, choices in reversed(layers):
        vector[i] = choices[c]
        c -= vector[i] * w
    return dp[capacity], True, tuple(vector)


def knapsack_upper(profits, weights, bounds, cap, node_limit=NODE_LIMIT, dynamic=True):
    """Exact (or safely over-estimated) max of bounded integer knapsack. Returns (value_ub, exact)."""
    items = sorted([i for i in range(len(profits)) if profits[i] > 0 and bounds[i] > 0 and weights[i] <= cap],
                   key=lambda i: Fraction(profits[i], weights[i]), reverse=True)
    use_dp = dynamic and bool(items) and node_limit >= 4096 and cap // reduce(gcd, (weights[i] for i in items)) <= min(20000, DP_WORK // len(items))
    if dynamic and items and node_limit >= 4096 and all(profits[i] * weights[items[0]] == profits[items[0]] * weights[i] for i in items):
        result = _dynamic_knapsack(profits, weights, bounds, cap, items)
        if result is not None:
            return result

    def frac_ub(k, c):
        v = Fraction(0)
        for i in items[k:]:
            q = min(Fraction(bounds[i]), Fraction(c, weights[i]))
            v += q * profits[i]
            c -= q * weights[i]
            if c <= 0:
                break
        return v

    best, nodes, best_vec = 0, 0, ()
    stack = [(0, cap, 0, (), None)]
    while stack:
        k, c, val, chosen, quantity = stack.pop()
        nodes += 1
        if nodes > (min(512, node_limit) if use_dp else node_limit):
            if use_dp:
                return _dynamic_knapsack(profits, weights, bounds, cap, items)
            return max(best, floor(frac_ub(0, cap))), False, _vec(items, best_vec, len(profits))
        if val > best:
            best, best_vec = val, chosen
        if k == len(items) or val + frac_ub(k, c) <= best:
            continue
        i = items[k]
        q = min(bounds[i], c // weights[i]) if quantity is None else quantity
        # Lazy siblings: huge multiplicities must not allocate millions of stack
        # entries before the node limit has a chance to protect memory.
        if q > 0:
            stack.append((k, c, val, chosen, q - 1))
        stack.append((k + 1, c - q * weights[i], val + q * profits[i], chosen + (q,), None))
    return best, True, _vec(items, best_vec, len(profits))


def _vec(items, chosen, n):
    a = [0] * n
    for i, q in zip(items, chosen):
        a[i] = q
    return tuple(a)


def bar_costs(cp, kind):
    return [1 if kind == "stock_count" else s["L"] if kind == "total_stock_length" else s["cost"] for s in cp["stocks"]]


def certify(cp, kind, profits, node_limit=NODE_LIMIT, dynamic=True):
    """Valid integer lower bound on objective `kind` (stock_count | total_stock_length | material_cost) or None."""
    parts, stocks = cp["parts"], cp["stocks"]
    if kind not in ("stock_count", "total_stock_length", "material_cost") or not isinstance(profits, (list, tuple)) or \
            len(profits) != len(parts) or any(type(p) is not int or p < 0 or p.bit_length() > 1024 for p in profits):
        return None
    num = sum(p["d"] * profits[i] for i, p in enumerate(parts))
    if num == 0:
        return None
    costs = bar_costs(cp, kind)
    ratio = None
    for s_idx, s in enumerate(stocks):
        if s["avail"] == 0:
            continue
        pr = [profits[i] if parts[i]["material"] == s["material"] else 0 for i in range(len(parts))]
        z, _, _ = knapsack_upper(pr, [p["w"] for p in parts], [p["d"] for p in parts], s["C"], node_limit=node_limit, dynamic=dynamic)
        if z == 0:
            continue
        if costs[s_idx] <= 0:
            return None  # a free bar type makes the bound vacuous
        r = Fraction(z, costs[s_idx])
        ratio = r if ratio is None or r > ratio else ratio
    if ratio is None:
        return None
    return ceil(Fraction(num) / ratio)


def scaled(y):
    if not isinstance(y, (list, tuple)) or any(type(v) not in (int, float) or not isfinite(v) for v in y):
        raise ValueError("invalid dual vector")
    return [floor(max(Fraction(0), Fraction(str(v))) * DUAL_SCALE) for v in y]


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
