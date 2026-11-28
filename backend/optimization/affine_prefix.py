"""Independent conditional arithmetic for affine-purchase-prefix/v1."""
from fractions import Fraction
from math import ceil

from .certification import _affine_cost, _affine_rows, _require, integer

FORMAT = "affine-purchase-prefix/v1"
OBJECTIVES = {"stock_count", "total_stock_length", "scrap_length", "reusable_remnant"}


def _count_interval(row, cost, checkpoint):
    q, a, b, demand, pieces, offers = row
    lo = max(1, -((b * cost - q * demand) // a))
    bars = 0
    for offer in offers:
        checkpoint()
        remaining = pieces - bars
        quota = remaining if offer["avail"] is None else min(remaining, offer["avail"])
        price = offer["cost"]
        affordable = min(quota, cost // price) if price else quota
        bars += affordable
        cost -= price * affordable
        if bars == pieces or affordable < quota:
            break
    _require(lo <= bars)
    return lo, bars


def _stock_length(rows, costs, intervals, delta, fixed_count):
    # Each material contributes a linear function of its own integer bar count.
    slopes = [Fraction(a + q * delta, q) for q, a, _, _, _, _ in rows]
    constant = sum(Fraction(row[2] * price, row[0]) for row, price in zip(rows, costs, strict=True))
    if fixed_count is None:
        return ceil(constant + sum(s * (hi if s < 0 else lo)
                                   for s, (lo, hi) in zip(slopes, intervals, strict=True)))
    remaining = fixed_count - sum(lo for lo, _ in intervals)
    _require(0 <= remaining <= sum(hi-lo for lo, hi in intervals))
    value = constant + sum(s * lo for s, (lo, _) in zip(slopes, intervals, strict=True))
    for slope, (lo, hi) in sorted(zip(slopes, intervals), key=lambda entry: entry[0]):
        used = min(hi-lo, remaining)
        value += slope * used
        remaining -= used
    return ceil(value)


def check(cp, certificate, checkpoint):
    _require(set(certificate) == {"format", "canonical_hash", "relations", "prefix", "objective"})
    prefix, objective = certificate["prefix"], certificate["objective"]
    objs = cp["objectives"]
    _require(isinstance(prefix, list) and 1 <= len(prefix) < len(objs) and objs[0] == "material_cost")
    _require(objective == objs[len(prefix)] and objective in OBJECTIVES)
    fixed = dict(zip(objs, prefix))
    _require(all(integer(v) and v.bit_length() <= 128 and
                 (v <= 0 if key == "reusable_remnant" else v >= 0) for key, v in fixed.items()))
    rows = _affine_rows(cp, certificate["relations"], checkpoint)
    costs = [_affine_cost(row, checkpoint) for row in rows]
    # A global optimum alone does not fix each material's allocation.
    # Only equality with the sum of independent lower bounds does.
    _require(sum(costs) == prefix[0])
    intervals = [_count_interval(row, price, checkpoint) for row, price in zip(rows, costs, strict=True)]
    rules = cp["rules"]
    kerf = rules["k"]
    delta = rules["h"] + rules["t"] + kerf * (int(rules["h"] > 0) + int(rules["t"] > 0) - 1)
    _require(all(stock["L"] - stock["C"] == delta for row in rows for stock in row[-1]))
    checkpoint()
    if objective == "stock_count":
        return sum(lo for lo, _ in intervals)
    if objective == "total_stock_length":
        return _stock_length(rows, costs, intervals, delta, fixed.get("stock_count"))
    length = fixed.get("total_stock_length")
    parts_length = sum(p["l"] * p["d"] for p in cp["parts"])
    waste = None if length is None else length - parts_length
    if objective == "reusable_remnant":
        if not rules["rmin"]:
            return 0
        _require(waste is not None and waste >= fixed.get("scrap_length", waste + 1))
        return fixed["scrap_length"] - waste
    _require(waste is not None and waste >= 0)
    if not rules["rmin"]:
        return waste
    bars = fixed.get("stock_count")
    _require(bars is not None and sum(lo for lo, _ in intervals) <= bars <= sum(hi for _, hi in intervals))
    slack = length - delta * bars - sum(row[3] for row in rows)
    _require(0 <= slack <= waste)
    # Per-bar slack is either entirely lost or pays a final kerf before
    # becoming reusable. Even one reusable remnant pays that kerf.
    reusable = slack - kerf if slack >= rules["rmin"] + kerf else 0
    return waste - reusable
