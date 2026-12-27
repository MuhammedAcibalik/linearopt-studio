"""Replay rounded stock units against every original padded width.

No grouping, plan, primal search or floating point arithmetic is trusted.
A reusable remnant needs W - padded_load >= rmin after the last cut.
"""

from bisect import bisect_left

from . import remnant_proof

COUNT = "stock-units/v1"
PREFIX = "stock-units-prefix/v1"
DIVISOR_COUNT = "stock-divisor/v1"
DIVISOR_PREFIX = "stock-divisor-prefix/v1"
DIVISOR_REMAINDER = "stock-divisor-remainder/v1"
DIVISOR_COMPETITION = "stock-divisor-competition/v1"
DIVISOR_REMNANTS = "stock-divisor-remnants/v1"
PREFIX_BY_COUNT = {COUNT: PREFIX, DIVISOR_COUNT: DIVISOR_PREFIX}
DEFICIT_PREFIXES = (DIVISOR_REMAINDER, DIVISOR_COMPETITION, DIVISOR_REMNANTS)
PREFIXES = (*PREFIX_BY_COUNT.values(), *DEFICIT_PREFIXES)


# These limits bound replay cost only. Falling back to unbounded loads
# discards the entire partial enumeration, including its incumbent.
MAX_REPLAY_SCALE = 24
MAX_REPLAY_STEPS = 40_000


class _Limit(Exception):
    pass


def _counter(checkpoint):
    steps = 0

    def tick(work=1):
        nonlocal steps
        steps += work
        if steps > MAX_REPLAY_STEPS:
            raise _Limit
        if steps % 128 < work:
            checkpoint()

    return tick


def _exchange_cost(used, widths, largest, cap, tick):
    """Lower bound on the extra length needed to leave a viable saturated remainder."""

    def possible(extra):
        tick()
        cheap = {}
        forced = []
        for u, ordered in widths.items():
            t = used[u]
            if t == len(ordered):
                continue
            # To leave width x among the t cheapest, replace it with at
            # least the next copy. Conversely the largest copy must remain
            # if withdrawing it would cost more than the entire allowance.
            floor = ordered[t] - extra
            cheap[u] = ordered[bisect_left(ordered, floor, 0, t + 1)]
            if not t or largest[u] > ordered[t - 1] + extra:
                forced.append((u, largest[u]))
        if not forced:
            return True
        q = len(used)
        load = [0]
        for x in range(1, q):
            load.append(min((w + load[x - u] for u, w in cheap.items() if u <= x), default=cap + 1))
        return all(w + load[q - u] <= cap for u, w in forced)

    if possible(0):
        return 0
    # Changes in the relaxed test occur only at these integer differences.
    changes = {0}
    for u, ordered in widths.items():
        t = used[u]
        if 0 < t < len(ordered):
            changes.add(largest[u] - ordered[t - 1])
            changes.update(ordered[t] - w for w in ordered[:t])
    values = sorted(changes)
    low, high = 0, len(values) - 1
    while low + 1 < high:
        mid = (low + high) // 2
        if possible(values[mid]):
            high = mid
        else:
            low = mid
    return values[high]


def _finite_load(lots, target, bars, checkpoint, cap=None):
    """Least padded load of bars each worth target units, ignoring zero-unit items.

    Generate integer partitions of the target independently of the master.
    For any multiset of partitions the cheapest feasible class counts use
    the shortest original pieces, without exceeding any lot's demand.
    """
    costs = {}
    widths, largest = {}, {}
    for u, rows in lots.items():
        if u > target:
            continue
        checkpoint()
        limit = bars * (target // u)
        ordered = []
        for width, count in sorted(rows):
            ordered.extend([width] * min(count, limit + 1 - len(ordered)))
            if len(ordered) > limit:
                break
        widths[u] = ordered
        largest[u] = max(width for width, _ in rows)
        prefix = [0]
        for width in ordered[:limit]:
            prefix.append(prefix[-1] + width)
        costs[u] = prefix

    choices = []
    units = sorted(costs)
    tick = _counter(checkpoint)

    def partitions(start, left, row, weight):
        tick()
        if not left:
            choices.append((weight, row))
            return
        for i in range(start, len(units)):
            u = units[i]
            if u > left:
                break
            for n in range(1, min(left // u + 1, len(costs[u]))):
                partitions(i + 1, left - n * u, row + ((u, n),), weight + costs[u][n])

    partitions(0, target, (), 0)
    choices.sort()
    used = [0] * (target + 1)
    best = None

    def visit(start, left, load):
        nonlocal best
        if not left:
            if cap is not None and (best is None or load < best):
                load += _exchange_cost(used, widths, largest, cap, tick)
            best = load if best is None else min(best, load)
            return
        for i in range(start, len(choices)):
            tick()
            least, row = choices[i]
            # Sorted single-bar minima are lower bounds even if the cheapest
            # lots have already been consumed by earlier bars.
            if best is not None and load + left * least >= best:
                break
            delta = 0
            for u, n in row:
                k = used[u]
                if k + n >= len(costs[u]):
                    break
                delta += costs[u][k + n] - costs[u][k]
            else:
                for u, n in row:
                    used[u] += n
                visit(i, left - 1, load + delta)
                for u, n in row:
                    used[u] -= n

    visit(0, bars, 0)
    return best


def _reusable_limit(lots, usable, scale, slack, bars, minimum, checkpoint, cap=None):
    """At most slack bars can yield a reusable end. Each misses at least one unit."""
    # A bar missing j units has load >= minimum[scale-j]. Relax inventories
    # for any collection of reusable bars consuming at most t missing units.
    value = [0]
    for t in range(1, slack + 1):
        checkpoint()
        value.append(max(value[-1], max(usable - minimum[scale - j] + value[t - j] for j in range(1, t + 1))))
    if scale > MAX_REPLAY_SCALE or slack > bars:
        return value[-1]
    # Fewer than slack reusable bars either leave one unit unspent or
    # include a bar missing at least two. Otherwise each misses exactly one.
    other = value[slack - 1]
    for j in range(2, slack + 1):
        other = max(other, usable - minimum[scale - j] + value[slack - j])
    try:
        load = _finite_load(lots, scale - 1, slack, checkpoint, cap)
    except _Limit:
        return value[-1]
    return other if load is None else max(other, slack * usable - load)


def limits(cp, scale, checkpoint, *, kind=COUNT, remainder=False, competition=False, claim=None):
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
    lots = {}
    for i, part in enumerate(cp["parts"]):
        if i % 64 == 0:
            checkpoint()
        width = part["w"]
        if kind == DIVISOR_COUNT:
            # Strictly below (scale + 1) * width / cap, including exact
            # division. Every nonempty feasible bar therefore prices <= scale.
            whole, residue = divmod((scale + 1) * width, cap)
            units = whole - int(residue == 0)
            if units == 0:
                continue  # Removing zero-price pieces only relaxes minimum load.
        else:
            units = (2 * width * scale + cap) // (2 * cap)
        if not 1 <= units <= scale:
            raise ValueError("invalid_part_units")
        lightest[units] = min(width, lightest.get(units, width))
        demand += units * part["d"]
        if remainder:
            lots.setdefault(units, []).append((width, part["d"]))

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
    slack = bars * scale - demand
    if bool(slack) != remainder or (remainder and kind != DIVISOR_COUNT):
        return bars, None
    if threshold and stock["W"] - minimum[scale] >= threshold:
        return bars, None
    loss = bars * stock["L"] - sum(p["l"] * p["d"] for p in cp["parts"])
    reuse = 0
    if claim is not None:
        objective, value = claim
        if not slack or not threshold or objective not in ("scrap_length", "reusable_remnant"):
            return bars, None
        reuse = loss - value if objective == "scrap_length" else -value
        if not 0 <= reuse <= loss:
            return bars, None
        try:
            if not remnant_proof.excludes_improvement(
                lots, stock["W"], scale, slack, threshold, reuse, _counter(checkpoint)
            ):
                return bars, None
        except _Limit:
            return bars, None
    elif slack and threshold:
        reuse = _reusable_limit(
            lots, stock["W"], scale, slack, bars, minimum, checkpoint, cap if competition else None
        )
        if competition and reuse < threshold:
            reuse = 0
    return bars, {"scrap_length": loss - reuse, "reusable_remnant": -reuse}


def prefix_bound(cp, certificates, bars, objective, checkpoint, incumbent=None):
    """Select the receipt matching a proved count and its actual unit deficit."""
    if objective in ("scrap_length", "reusable_remnant"):
        for unit in certificates:
            kind = unit["format"]
            if kind not in PREFIX_BY_COUNT or unit["value"] != bars:
                continue
            scale = unit["scale"]
            _, bounds = limits(cp, scale, checkpoint, kind=kind)
            if bounds is not None:
                return PREFIX_BY_COUNT[kind], scale, bounds[objective]
            if kind == DIVISOR_COUNT:
                _, bounds = limits(cp, scale, checkpoint, kind=kind, remainder=True)
                if bounds is not None:
                    if incumbent is not None and bounds[objective] < incumbent:
                        _, stronger = limits(cp, scale, checkpoint, kind=kind, remainder=True, competition=True)
                        if max(stronger[objective], bounds[objective]) < incumbent:
                            _, checked = limits(
                                cp, scale, checkpoint, kind=kind, remainder=True, claim=(objective, incumbent)
                            )
                            if checked is not None:
                                return DIVISOR_REMNANTS, scale, checked[objective]
                        if stronger[objective] > bounds[objective]:
                            return DIVISOR_COMPETITION, scale, stronger[objective]
                    return DIVISOR_REMAINDER, scale, bounds[objective]
    return None, None, None


def check(cp, certificate, checkpoint):
    fields = {"format", "canonical_hash", "scale", "value"}
    if certificate["canonical_hash"] != cp["hash"] or type(certificate["value"]) is not int:
        raise ValueError("invalid_stock_units")
    kind = certificate["format"]
    remainder = kind in DEFICIT_PREFIXES
    count = DIVISOR_COUNT if remainder else next((c for c, p in PREFIX_BY_COUNT.items() if kind in (c, p)), None)
    bars, suffix = limits(
        cp,
        certificate["scale"],
        checkpoint,
        kind=count,
        remainder=remainder,
        competition=kind == DIVISOR_COMPETITION,
        claim=(certificate["objective"], certificate["value"]) if kind == DIVISOR_REMNANTS else None,
    )
    if kind == count:
        if set(certificate) != fields or certificate["value"] != bars:
            raise ValueError("invalid_stock_count")
        return {"stock_count": bars}
    prefix = certificate["prefix"]
    objective = certificate["objective"]
    if (
        kind not in PREFIXES
        or set(certificate) != fields | {"prefix", "objective"}
        or type(prefix) is not list
        or not 1 <= len(prefix) < len(cp["objectives"])
        or not all(type(x) is int for x in prefix)
        or prefix[0] != bars
        or objective != cp["objectives"][len(prefix)]
        or suffix is None
        or suffix.get(objective) != certificate["value"]
    ):
        raise ValueError("invalid_stock_unit_prefix")
    return suffix[objective]
