"""Independent bounds on the fixed-count/length face and original-code support.

No solver imports. Reachability relaxes max_pieces_per_pattern (never narrows
it), and abstains to a congruence bound before a deterministic work ceiling.
All arithmetic is exact; these bounds do not prove feasibility.
"""
from bisect import bisect_right
from collections import Counter, defaultdict
from itertools import accumulate
from math import gcd, isqrt

RESIDUAL_FORMAT = "residual-prefix/v1"
SUPPORT_FORMAT = "support-cover/v1"
DEMAND_COVER_FORMAT = "support-cover/v2"
SUPPORT_COUNT_FORMAT = "support-count-prefix/v1"
FACE_FORMAT = "support-face/v1"
MAX_CELLS = 250_000
MAX_WORD_WORK = 1_000_000
MAX_DIVISOR_TRIALS = 4096


def _ceil(a, b):
    return -(-a // b)


def _require(ok):
    if not ok:
        raise ValueError("invalid_residual_support_witness")


def _groups(cp, checkpoint):
    _require(len(cp["parts"]) <= 2000 and len(cp["stocks"]) <= 200)
    parts, stocks = defaultdict(list), defaultdict(list)
    for p in cp["parts"]:
        checkpoint()
        parts[p["material"]].append(p)
    for s in cp["stocks"]:
        checkpoint()
        if s["avail"] != 0 and s["material"] in parts:
            stocks[s["material"]].append(s)
    for material, ps in parts.items():
        ss = stocks[material]
        _require(ss and max(s["C"] for s in ss) >= max(p["w"] for p in ps))
        yield ps, ss


def _loads(parts, capacity, lattice, work, checkpoint):
    """Reachable nonnegative normalized loads of demand-bounded subsets.

    Binary bundles represent every multiplicity 0..d exactly. Dropping the
    pattern cardinality constraint enlarges the universe, hence is safe for
    a minimum-slack lower bound. Return None before costly allocation.
    """
    units = capacity // lattice
    if units > MAX_CELLS:
        return None
    words = (units + 64) // 64
    items = []
    for p in parts:
        checkpoint()
        w = p["w"] // lattice
        left = min(p["d"], units // w)
        step = 1
        while left:
            take = min(step, left)
            work[0] += words
            if work[0] > MAX_WORD_WORK:
                return None
            items.append(take * w)
            left -= take
            step *= 2
    mask = (1 << (units + 1)) - 1
    bits = 1
    for shift in items:
        checkpoint()
        bits = (bits | (bits << shift)) & mask
    return bits


def _maximum_remnant(slack, bars, kerf, minimum, maximum):
    if maximum < minimum or not maximum:
        return 0
    upper = min(bars, slack // (kerf + minimum))
    # For t reusable bars, sum remnant <= min(t*maximum, slack-t*kerf).
    # Two clipped adjacent integers around the crossing maximize this envelope.
    cross = slack // (maximum + kerf)
    candidates = {0, upper, min(upper, cross), min(upper, cross + 1)}
    return max(min(t * maximum, slack - t * kerf) for t in candidates)


def residual_lower(cp, fixed, objective, checkpoint=lambda: None):
    """Normalized lower bound conditional on independently fixed objectives.

    The caller must independently validate the prefix chain. Here we only
    derive a mathematical implication on the specified face.
    """
    _require(objective in ("scrap_length", "reusable_remnant"))
    _require("total_stock_length" in fixed)
    length = fixed["total_stock_length"]
    _require(type(length) is int and length >= 0)
    net = sum(p["l"] * p["d"] for p in cp["parts"])
    waste = length - net
    _require(waste >= 0)
    r = cp["rules"]
    k, rmin = r["k"], r["rmin"]
    if not rmin:
        return waste if objective == "scrap_length" else 0
    if objective == "reusable_remnant" and "scrap_length" in fixed:
        _require(type(fixed["scrap_length"]) is int and 0 <= fixed["scrap_length"] <= waste)
        return fixed["scrap_length"] - waste
    bars = fixed.get("stock_count")
    pieces = sum(p["d"] for p in cp["parts"])
    _require(type(bars) is int and 0 <= bars <= pieces)
    if not pieces:
        _require(bars == length == 0)
        return 0
    _require(bars > 0)
    delta = r["h"] + r["t"] + k * (int(r["h"] > 0) + int(r["t"] > 0) - 1)
    slack = length - delta * bars - sum(p["w"] * p["d"] for p in cp["parts"])
    _require(0 <= slack <= waste)
    mandatory, maximum, remaining = 0, 0, bars
    unused = []
    work = [0]
    for ps, ss in _groups(cp, checkpoint):
        group_pieces = sum(p["d"] for p in ps)
        capacity = max(s["C"] for s in ss)
        lattice = gcd(*(p["w"] for p in ps))
        min_width = min(p["w"] for p in ps)
        minimum_bars = max(_ceil(sum(p["w"] * p["d"] for p in ps), capacity),
                           _ceil(group_pieces, cp["constraints"].get("max_pieces_per_pattern", group_pieces)))
        bits = _loads(ps, capacity, lattice, work, checkpoint)
        offers = []
        for s in ss:
            checkpoint()
            if s["C"] < min_width:
                continue
            _require(s["L"] - s["C"] == delta)
            rem = max(0, s["C"] - min_width - k)
            maximum = max(maximum, rem)
            minimum_slack = s["C"] % lattice
            if bits is not None:
                highest = (bits & ((1 << (s["C"] // lattice + 1)) - 1)).bit_length() - 1
                minimum_slack = s["C"] - highest * lattice
            # Non-reusable bars lose all slack; reusable bars lose k.
            loss = min(minimum_slack, k) if rem >= rmin else minimum_slack
            quota = group_pieces if s["avail"] is None else min(group_pieces, s["avail"])
            offers.append((loss, quota))
        need = minimum_bars
        # Minimize loss over a relaxed inventory problem with only material
        # lower counts and a fixed global count. Fill each minimum cheaply,
        # then pool the remaining quotas for the global residual.
        for loss, quota in sorted(offers):
            checkpoint()
            take = min(need, quota)
            mandatory += take * loss
            remaining -= take
            need -= take
            unused.append((loss, quota - take))
        _require(need == 0)
    _require(remaining >= 0)
    for loss, quota in sorted(unused):
        checkpoint()
        take = min(remaining, quota)
        mandatory += loss * take
        remaining -= take
    _require(remaining == 0 and mandatory <= slack)
    remnant_upper = min(slack - mandatory, _maximum_remnant(slack, bars, k, rmin, maximum))
    return waste - remnant_upper if objective == "scrap_length" else -remnant_upper


def support_lower(cp, checkpoint=lambda: None):
    """Unconditional bound on distinct signatures, not on physical classes.

    Each demanded original code must occur in at least one pattern. Every
    suffix of the width-sorted code list gives a valid covering bound. A
    one-signature solution also requires a common demand divisor fitting an
    available stock quota. Incomplete divisor work never excludes a signature.
    """
    total = 0
    divisor_work = MAX_DIVISOR_TRIALS
    for ps, ss in _groups(cp, checkpoint):
        widths = sorted(p["w"] for p in ps)
        capacity = max(s["C"] for s in ss)
        count = len(widths)
        pieces = sum(p["d"] for p in ps)
        maxp = cp["constraints"].get("max_pieces_per_pattern", pieces)
        sums = [0]
        for width in widths:
            sums.append(sums[-1] + width)
        lower = max(1, _ceil(sums[-1], capacity))
        for i in range(count):
            checkpoint()
            end = bisect_right(sums, sums[i] + capacity, lo=i + 1) - 1
            fit = min(maxp, end - i)
            _require(fit > 0)
            lower = max(lower, _ceil(count - i, fit))
        if lower == 1:
            common = gcd(*(p["d"] for p in ps))
            demand = sum(p["w"] * p["d"] for p in ps)
            possible = False
            complete = True
            intervals = []
            for s in ss:
                checkpoint()
                lo = max(_ceil(demand, s["C"]), _ceil(pieces, maxp))
                hi = common if s["avail"] is None else min(common, s["avail"])
                if lo <= hi:
                    intervals.append((lo, hi))
                    if lo <= 1 <= hi or lo <= common <= hi:
                        possible = True
                        break
            if intervals and not possible:
                for d in range(2, isqrt(common) + 1):
                    checkpoint()
                    # Charge interval checks too, not only the divisor loop.
                    divisor_work -= len(intervals) + 1
                    if divisor_work < 0:
                        complete = False
                        break
                    if common % d == 0 and any(lo <= d <= hi or lo <= common // d <= hi for lo, hi in intervals):
                        possible = True
                        break
            if complete and not possible:
                lower = 2
        total += lower
    return total


def demand_cover_lower(cp, checkpoint=lambda: None):
    """Charge the width of every code occurring twice in distinct support.

    For P signatures and capacity C, excess over one copy per code is at
    most P*C - sum(widths). Codes occurring once must share a signature
    only with other singletons of the same demand (its repetition count).
    Assign P bins to demand classes to maximize their singleton volume:
    take all full C chunks first, then the largest remainders. All volume
    left over must occur at least twice. This relaxation ignores quotas,
    cardinality and unused capacity, always in the optimistic direction.
    """
    total = 0
    for parts, stocks in _groups(cp, checkpoint):
        capacity = max(s["C"] for s in stocks)
        volumes = Counter()
        for part in parts:
            volumes[part["d"]] += part["w"]
        full = sum(v // capacity for v in volumes.values())
        tails = sorted((v % capacity for v in volumes.values()), reverse=True)
        missing = sum(tails)
        excess = -missing
        total += full
        for tail in tails:
            checkpoint()
            if missing <= excess:
                break
            missing -= tail
            excess += capacity
            total += 1
    return total


def support_count_lower(cp, bars, checkpoint=lambda: None):
    """Bound distinct signatures on a fixed purchased-bar count.

    Every pattern repeats at most the available stock and the largest
    compatible per-code demand. The finite quota can contribute several
    full repetition blocks and at most one partial block. Low-demand codes
    also force a number of signatures with smaller repetition limits.
    """
    pieces = sum(p["d"] for p in cp["parts"])
    _require(type(bars) is int and 0 <= bars <= pieces)
    if not pieces:
        return 0
    _require(bars > 0)
    bins = Counter()
    max_capacity = 0
    for parts, stocks in _groups(cp, checkpoint):
        ordered = sorted((p["w"], p["d"]) for p in parts)
        widths, demands = zip(*ordered, strict=True)
        maximum = (0, *accumulate(demands, max))
        for stock in stocks:
            checkpoint()
            max_demand = maximum[bisect_right(widths, stock["C"])]
            if not max_demand:
                continue
            max_capacity = max(max_capacity, stock["C"])
            avail = min(bars, stock["avail"]) if stock["avail"] is not None else bars
            repetitions = min(avail, max_demand)
            full, tail = divmod(avail, repetitions)
            bins[repetitions] += full
            if tail:
                bins[tail] += 1
    _require(bins and max_capacity)
    remain, signatures = bars, 0
    for repetitions, multiplicity in sorted(bins.items(), reverse=True):
        checkpoint()
        take = min(multiplicity, _ceil(remain, repetitions))
        signatures += take
        remain -= take * repetitions
        if remain <= 0:
            break
    _require(remain <= 0)

    bound = max(signatures, support_lower(cp, checkpoint))
    repeat_cap = max(bins)
    max_pieces = cp["constraints"].get("max_pieces_per_pattern", pieces)
    volume = 0
    for n, part in enumerate(sorted(cp["parts"], key=lambda p: p["d"]), 1):
        checkpoint()
        q = part["d"]
        if q >= repeat_cap:
            break
        volume += part["w"]
        required = max(_ceil(volume, max_capacity), _ceil(n, max_pieces))
        bound = max(bound, _ceil(bars + (repeat_cap - q) * required, repeat_cap))
    return bound


def _half_sums(widths, checkpoint):
    sums = [0]
    for width in widths:
        checkpoint()
        sums += [s + width for s in sums]
    return sums


def _intercept(widths, capacity, filler, price, checkpoint):
    """Upper bound on singleton volume minus price per occupied bin.

    Half sums retain duplicates: equal-width original codes are distinct.
    Larger classes relax to continuous volume, never truncate reachability.
    """
    volume = sum(widths)
    if len(widths) > 24:
        full, tail = divmod(volume, capacity)
        return full * (capacity - price) + max(0, tail - price)
    mid = len(widths) // 2
    left = _half_sums(widths[:mid], checkpoint)
    right = sorted(_half_sums(widths[mid:], checkpoint))
    counts = Counter(right)
    full = min(volume // capacity, sum(counts[capacity - x] for x in left))

    def reachable(limit):
        if limit >= volume:
            return volume
        best = 0
        for i, x in enumerate(left):
            if not i % 256:
                checkpoint()
            if x <= limit:
                best = max(best, x + right[bisect_right(right, limit - x) - 1])
        return best

    partial = reachable(capacity - filler)
    best = 0
    for bins in range(1, len(widths) + 1):
        checkpoint()
        upper = reachable(min(bins, full) * capacity + max(0, bins - full) * partial)
        best = max(best, upper - bins * price)
        if upper == volume or partial <= price and bins >= full and best >= full * (capacity - price):
            break
    return best


def _face_lower(cp, fixed, parameter, checkpoint):
    """Implication only. The caller authenticates every prior fixation."""
    parts, stocks = cp["parts"], cp["stocks"]
    bars = fixed.get("stock_count")
    _require(type(parameter) is int and bars and 0 < bars <= sum(p["d"] for p in parts))
    _require(len(parts) <= 2000 and 1 <= len(stocks) <= 200)
    _require(len({p["material"] for p in parts + stocks}) == 1)
    demand = sum(p["w"] * p["d"] for p in parts)
    if len(stocks) == 1:
        stock = stocks[0]
        capacity = stock["C"]
        _require(cp["objectives"][0] == "stock_count" and parameter == capacity // 2)
        _require(demand == bars * capacity and (stock["avail"] is None or stock["avail"] >= bars))
        _require(fixed.get("total_stock_length", bars * stock["L"]) == bars * stock["L"])
        classes = defaultdict(list)
        for part in parts:
            classes[part["d"]].append(part["w"])
        intercept, filler = 0, capacity
        for q in sorted(classes, reverse=True):
            checkpoint()
            intercept += _intercept(classes[q], capacity, filler, parameter, checkpoint)
            filler = min(filler, min(classes[q]))
        return _ceil(2 * sum(p["w"] for p in parts) - intercept, capacity + parameter)

    # Equality with the cheapest B units forces all purchases, independently
    # of geometry. Reject ties and open quotas in this certificate version.
    _require(cp["objectives"][:2] == ["material_cost", "stock_count"])
    _require(all(s["avail"] is not None and s["avail"] > 0 for s in stocks))
    _require(parameter == max(s["avail"] for s in stocks) and parameter > 1)
    _require(len({s["cost"] for s in stocks}) == len(stocks))
    remaining, cost, length, free, used = bars, 0, 0, 0, 0
    multiples = []
    for stock in sorted(stocks, key=lambda s: s["cost"]):
        checkpoint()
        n = min(remaining, stock["avail"])
        if not n:
            break
        remaining -= n
        used += 1
        cost += stock["cost"] * n
        length += stock["L"] * n
        if n % parameter:
            free += n * stock["C"]
        else:
            multiples.append(n * stock["C"])
    _require(remaining == 0 and cost == fixed.get("material_cost") and fixed.get("total_stock_length", length) == length)
    _require(demand <= free + sum(multiples))
    residue = sum((p["d"] % parameter) * p["w"] for p in parts)
    for volume in sorted(multiples, reverse=True):
        checkpoint()
        if free >= residue:
            break
        used += 1
        free += volume
    return used


def check(cp, certificate, checkpoint):
    """Canonical snapshot and hash validation are performed by certifier."""
    _require(certificate["canonical_hash"] == cp["hash"])
    if certificate["format"] == SUPPORT_FORMAT:
        _require(set(certificate) == {"format", "canonical_hash"} and "distinct_patterns" in cp["objectives"])
        return {"distinct_patterns": support_lower(cp, checkpoint)}
    if certificate["format"] == DEMAND_COVER_FORMAT:
        _require(set(certificate) == {"format", "canonical_hash", "objective"})
        _require(certificate["objective"] == "distinct_patterns" and "distinct_patterns" in cp["objectives"])
        return {"distinct_patterns": max(support_lower(cp, checkpoint), demand_cover_lower(cp, checkpoint))}
    _require(certificate["format"] in (RESIDUAL_FORMAT, SUPPORT_COUNT_FORMAT, FACE_FORMAT))
    face = certificate["format"] == FACE_FORMAT
    _require(set(certificate) == {"format", "canonical_hash", "prefix", "objective"} | ({"parameter"} if face else set()))
    prefix, objective = certificate["prefix"], certificate["objective"]
    objs = cp["objectives"]
    _require(type(prefix) is list and 1 <= len(prefix) < len(objs) and objective == objs[len(prefix)])
    fixed = dict(zip(objs, prefix))
    _require(all(type(v) is int and v.bit_length() <= 128 and
                 (v <= 0 if o == "reusable_remnant" else v >= 0) for o, v in fixed.items()))
    if face:
        _require(objective == "distinct_patterns")
        return _face_lower(cp, fixed, certificate["parameter"], checkpoint)
    if certificate["format"] == SUPPORT_COUNT_FORMAT:
        _require(objective == "distinct_patterns" and "stock_count" in fixed)
        return support_count_lower(cp, fixed["stock_count"], checkpoint)
    return residual_lower(cp, fixed, objective, checkpoint)
