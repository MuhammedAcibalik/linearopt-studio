"""Certified dual (Farley) lower bounds — proprietary, exact integer arithmetic.

For ANY non-negative dual vector y (here: integer profits p_i = floor(y_i * 1e6)) and per-bar cost c_s > 0:
    every bar of stock s yields at most z_s = max{ p·a : Σ w_i a_i ≤ C_s, 0 ≤ a_i ≤ d_i, a ∈ Z } dual value,
    hence  Σ_s c_s x_s ≥ Σ_i d_i p_i / max_s (z_s / c_s)   for every feasible plan.
The duals may come from an untrusted LP (HiGHS); validity depends only on this exact recomputation.
If the knapsack search hits its node limit, z_s is replaced by its fractional upper bound (still valid).
"""
from fractions import Fraction
from math import ceil, floor

DUAL_SCALE = 10**6
NODE_LIMIT = 200_000


def knapsack_upper(profits, weights, bounds, cap, node_limit=NODE_LIMIT):
    """Exact (or safely over-estimated) max of bounded integer knapsack. Returns (value_ub, exact)."""
    items = sorted([i for i in range(len(profits)) if profits[i] > 0 and bounds[i] > 0 and weights[i] <= cap],
                   key=lambda i: Fraction(profits[i], weights[i]), reverse=True)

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
    stack = [(0, cap, 0, ())]
    while stack:
        k, c, val, chosen = stack.pop()
        nodes += 1
        if nodes > node_limit:
            return max(best, floor(frac_ub(0, cap))), False, _vec(items, best_vec, len(profits))
        if val > best:
            best, best_vec = val, chosen
        if k == len(items) or val + frac_ub(k, c) <= best:
            continue
        i = items[k]
        for q in range(0, min(bounds[i], c // weights[i]) + 1):  # pushed ascending -> largest popped first
            stack.append((k + 1, c - q * weights[i], val + q * profits[i], chosen + (q,)))
    return best, True, _vec(items, best_vec, len(profits))


def _vec(items, chosen, n):
    a = [0] * n
    for i, q in zip(items, chosen):
        a[i] = q
    return tuple(a)


def bar_costs(cp, kind):
    return [1 if kind == "stock_count" else s["L"] if kind == "total_stock_length" else s["cost"] for s in cp["stocks"]]


def certify(cp, kind, profits):
    """Valid integer lower bound on objective `kind` (stock_count | total_stock_length | material_cost) or None."""
    parts, stocks = cp["parts"], cp["stocks"]
    profits = [max(0, int(p)) for p in profits]
    num = sum(p["d"] * profits[i] for i, p in enumerate(parts))
    if num == 0:
        return None
    costs = bar_costs(cp, kind)
    ratio = None
    for s_idx, s in enumerate(stocks):
        if s["avail"] == 0:
            continue
        pr = [profits[i] if parts[i]["material"] == s["material"] else 0 for i in range(len(parts))]
        z, _, _ = knapsack_upper(pr, [p["w"] for p in parts], [p["d"] for p in parts], s["C"])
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
    return [floor(max(0.0, v) * DUAL_SCALE) for v in y]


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
