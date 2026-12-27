"""Replay rounded stock units against every original padded width.

No grouping, plan, primal search or floating point arithmetic is trusted.
A reusable remnant needs W - padded_load >= rmin after the last cut.
"""
COUNT = "stock-units/v1"
PREFIX = "stock-units-prefix/v1"
DIVISOR_COUNT = "stock-divisor/v1"
DIVISOR_PREFIX = "stock-divisor-prefix/v1"
PREFIX_BY_COUNT = {COUNT: PREFIX, DIVISOR_COUNT: DIVISOR_PREFIX}
PREFIXES = tuple(PREFIX_BY_COUNT.values())


def limits(cp, scale, checkpoint, *, kind=COUNT):
    if type(scale) is not int or not 1 <= scale <= 64 or cp["objectives"][0] != "stock_count":
        raise ValueError("invalid_stock_scale")
    if kind not in PREFIX_BY_COUNT:
        raise ValueError("invalid_stock_pricing")
    lengths = {s["L"] for s in cp["stocks"] if s["avail"] != 0}
    if len(lengths) != 1 or not cp["parts"]:
        raise ValueError("nonuniform_stock_length")
    stock = next(s for s in cp["stocks"] if s["avail"] != 0)
    cap = stock["C"]
    demand = 0
    lightest = {}
    for i, part in enumerate(cp["parts"]):
        if i % 64 == 0:
            checkpoint()
        width = part["w"]
        if kind == DIVISOR_COUNT:
            # Strictly below (scale + 1) * width / cap, including exact
            # division. Every nonempty feasible bar therefore prices <= scale.
            whole, remainder = divmod((scale + 1) * width, cap)
            units = whole - int(remainder == 0)
            if units == 0:
                continue  # Removing zero-price pieces only relaxes minimum load.
        else:
            units = (2 * width * scale + cap) // (2 * cap)
        if not 1 <= units <= scale:
            raise ValueError("invalid_part_units")
        lightest[units] = min(width, lightest.get(units, width))
        demand += units * part["d"]

    # Relax the demand, material and cardinality caps. The least possible
    # load reaching AT LEAST t units satisfies this unbounded recurrence.
    # An overshoot must also be excluded, even if t itself is unreachable.
    if not lightest:
        raise ValueError("empty_stock_units")
    minimum = [0]
    for t in range(1, scale + 2):
        checkpoint()
        minimum.append(min(w + minimum[max(0, t - u)] for u, w in lightest.items()))
    if minimum[scale + 1] <= cap:
        raise ValueError("stock_units_overflow")
    bars = -(-demand // scale)
    threshold = cp["rules"]["rmin"]
    # Only equality forces EVERY bar to saturate its unit allowance.
    # At threshold equality the remnant is reusable, so compare strictly.
    if demand != bars * scale or (threshold and stock["W"] - minimum[scale] >= threshold):
        return bars, None
    loss = bars * stock["L"] - sum(p["l"] * p["d"] for p in cp["parts"])
    return bars, {"scrap_length": loss, "reusable_remnant": 0}


def check(cp, certificate, checkpoint):
    fields = {"format", "canonical_hash", "scale", "value"}
    if certificate["canonical_hash"] != cp["hash"] or type(certificate["value"]) is not int:
        raise ValueError("invalid_stock_units")
    kind = certificate["format"]
    count = next((c for c, p in PREFIX_BY_COUNT.items() if kind in (c, p)), None)
    bars, suffix = limits(cp, certificate["scale"], checkpoint, kind=count)
    if kind == count:
        if set(certificate) != fields or certificate["value"] != bars:
            raise ValueError("invalid_stock_count")
        return {"stock_count": bars}
    prefix = certificate["prefix"]
    objective = certificate["objective"]
    if (kind != PREFIX_BY_COUNT[count] or set(certificate) != fields | {"prefix", "objective"}
            or type(prefix) is not list or not 1 <= len(prefix) < len(cp["objectives"])
            or not all(type(x) is int for x in prefix) or prefix[0] != bars
            or objective != cp["objectives"][len(prefix)]
            or suffix is None or suffix.get(objective) != certificate["value"]):
        raise ValueError("invalid_saturated_stock_prefix")
    return suffix[objective]
