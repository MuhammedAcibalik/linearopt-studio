"""Independent, bounded replay of a primary-objective branch-and-price tree."""
from functools import cache
from math import gcd

from .price_penalty_proof import FIELDS, ProofLimit

FORMAT = "branch-price-primary/v1"
COMPRESSED_FORMAT = "branch-price-primary/v2"
MAX_EXCEPTIONS = 256
MAX_NODES = 65
MAX_PATTERNS = 4096
MAX_WORK = 240_000


def integer_purchase_lower(total, scale, eligible_costs):
    """An integer purchase objective is a multiple of the offer-cost gcd."""
    unit = gcd(*eligible_costs) or 1
    return max(0, -(-total // (scale * unit)) * unit)


def require(condition):
    if not condition:
        raise ValueError("invalid_branch_price_witness")


def _columns(cp, charge):
    """Enumerate original-code columns independently of the pricing trie."""
    stocks, parts = cp["stocks"], cp["parts"]
    rows = {}

    for j, stock in enumerate(stocks):
        charge(1)
        if stock["avail"] == 0:
            continue
        eligible = [(i, p["d"], p["w"]) for i, p in enumerate(parts)
                    if p["material"] == stock["material"] and p["w"] <= stock["C"]]

        def visit(offset, space, slots, vector, quota):
            charge(1)
            if offset == len(eligible):
                if vector:
                    if len(rows) >= MAX_PATTERNS:
                        raise ProofLimit("branch_replay_pattern_limit")
                    rows[j, vector] = quota
                return
            i, demand, width = eligible[offset]
            limit = min(demand, space//width, slots)
            charge(limit+1)
            visit(offset+1, space, slots, vector, quota)
            for count in range(1, limit+1):
                visit(offset+1, space-width*count, slots-count,
                      (*vector, (i, count)), min(quota, demand//count))

        maximum = sum(p["d"] for p in parts)
        slots = cp["constraints"].get("max_pieces_per_pattern", maximum)
        avail = maximum if stock["avail"] is None else min(stock["avail"], maximum)
        if eligible:
            visit(0, stock["C"], slots, (), avail)
    return rows


def _signature(cp, stock, sparse, charge):
    """Validate an original-code column without trusting a generator graph."""
    require(type(stock) is int and 0 <= stock < len(cp["stocks"])
            and type(sparse) is list and 1 <= len(sparse) <= len(cp["parts"]))
    charge(len(sparse) + 1)
    offer = cp["stocks"][stock]
    remaining = offer["C"]
    cap = offer["avail"]
    previous = -1
    pieces = 0
    for entry in sparse:
        require(type(entry) is list and len(entry) == 2 and all(type(v) is int for v in entry))
        i, count = entry
        require(previous < i < len(cp["parts"]) and count > 0)
        part = cp["parts"][i]
        require(part["material"] == offer["material"] and count <= part["d"])
        remaining -= count * part["w"]
        pieces += count
        quota = part["d"] // count
        cap = quota if cap is None else min(cap, quota)
        previous = i
    limit = cp["constraints"].get("max_pieces_per_pattern", pieces)
    require(remaining >= 0 and pieces <= limit and cap > 0)
    return (stock, tuple(tuple(entry) for entry in sparse)), cap


def _check_missing(cp, stock, profits, ceiling, excluded, charge, stats):
    """Search only violations using an independent, cached suffix upper bound.

    The suffix permits omission of every nonpositive term. That relaxation is
    used only as an upper bound. The violation search still covers signed and
    zero-profit code counts, which can distinguish an omitted column.
    """
    offer = cp["stocks"][stock]
    charge(len(cp["parts"]) + 1)
    items = [(i, p["w"], p["d"], profits[i]) for i, p in enumerate(cp["parts"])
             if p["material"] == offer["material"] and p["w"] <= offer["C"]]
    if not items or offer["avail"] == 0:
        return
    divisor = gcd(*(w for _, w, _, _ in items))
    capacity = offer["C"] // divisor
    items = [(i, w // divisor, d, p) for i, w, d, p in items]
    physical_slots = capacity // min(w for _, w, _, _ in items)
    max_slots = cp["constraints"].get("max_pieces_per_pattern", physical_slots)
    counted = max_slots < physical_slots

    @cache
    def upper(offset, space, slots):
        charge(1)
        if offset == len(items) or not space or not slots:
            return 0
        _, width, demand, profit = items[offset]
        if profit <= 0 or width > space:
            return upper(offset + 1, space, slots)
        clipped = min(demand, space // width, slots)
        charge(clipped + 1)
        return max(q * profit + upper(offset + 1, space - q * width, slots - q if counted else slots)
                   for q in range(clipped + 1))

    def visit(offset, space, slots, value, path):
        charge(1)
        if value + upper(offset, space, slots) <= ceiling:
            return
        if offset == len(items):
            require(path in excluded)
            return
        i, width, demand, profit = items[offset]
        clipped = min(demand, space // width, slots)
        charge(clipped + 1)
        for q in range(clipped + 1):
            visit(offset + 1, space - q * width, slots - q if counted else slots, value + q * profit,
                  (*path, (i, q)) if q else path)

    try:
        visit(0, capacity, min(max_slots, physical_slots), 0, ())
    finally:
        if stats is not None:
            stats["suffix_states"] = max(stats.get("suffix_states", 0), upper.cache_info().currsize)
        upper.cache_clear()


def check(cp, certificate, checkpoint=lambda: None, *, stats=None):
    require(set(certificate) == {"format", "canonical_hash", "objective", "tree"}
            and certificate["format"] in (FORMAT, COMPRESSED_FORMAT)
            and certificate["canonical_hash"] == cp["hash"])
    compressed = certificate["format"] == COMPRESSED_FORMAT
    tree, objective = certificate["tree"], certificate["objective"]
    require(objective in FIELDS and objective == cp["objectives"][0]
            and type(tree) is list and 1 <= len(tree) <= MAX_NODES
            and 1 <= len(cp["parts"]) <= 24 and 1 <= len(cp["stocks"]) <= 12)
    work = 0

    def charge(units):
        nonlocal work
        work += units
        if work > MAX_WORK:
            raise ProofLimit("branch_replay_work_limit")
        checkpoint()

    columns = None if compressed else _columns(cp, charge)
    demands = [p["d"] for p in cp["parts"]]
    avail = [stock["avail"] for stock in cp["stocks"]]
    costs = [1 if objective == "stock_count" else s[FIELDS[objective]] for s in cp["stocks"]]

    pending = [(0, {})]
    seen = set()
    lowers = []
    while pending:
        charge(1)
        index, limits = pending.pop()
        require(0 <= index < len(tree) and index not in seen)
        seen.add(index)
        node = tree[index]
        require(type(node) is dict)
        if set(node) == {"split", "left", "right"}:
            require(type(node["split"]) is list and len(node["split"]) == 3)
            stock, sparse, split = node["split"]
            require(type(split) is int)
            signature, allowed = _signature(cp, stock, sparse, charge)
            if columns is not None:
                require(columns.get(signature) == allowed)
            lo, hi = limits.get(signature, (0, allowed))
            left, right = node["left"], node["right"]
            require(lo <= split < hi and type(left) is int and type(right) is int and left != right
                    and index < left < len(tree) and index < right < len(tree))
            pending.append((right, {**limits, signature: (split+1, hi)}))
            pending.append((left, {**limits, signature: (lo, split)}))
            continue
        if set(node) == {"structural"}:
            require(node["structural"] is True)
            required = [0]*len(demands)
            purchased = [0]*len(avail)
            for (stock, vector), (lo, _) in limits.items():
                charge(len(vector)+1)
                purchased[stock] += lo
                for i, count in vector:
                    required[i] += lo*count
            require(any(n > cap for n, cap in zip(required, demands, strict=True))
                    or any(cap is not None and n > cap for n, cap in zip(purchased, avail, strict=True)))
            continue

        fields = {"scale", "profits", "penalties"}
        require(set(node) == (fields | {"exceptions"} if compressed else fields))
        scale, profits, penalties = node["scale"], node["profits"], node["penalties"]
        require(type(scale) is int and 0 < scale < 2**128
                and type(profits) is list and len(profits) == len(demands)
                and type(penalties) is list and len(penalties) == len(avail)
                and all(type(y) is int and y.bit_length() <= 128 for y in profits)
                and all(type(z) is int and 0 <= z < 2**128 and (cap is not None or z == 0)
                        for cap, z in zip(avail, penalties, strict=True)))
        total = sum(d*y for d, y in zip(demands, profits, strict=True))
        total -= sum(cap*z for cap, z in zip(avail, penalties, strict=True) if cap is not None)
        if compressed:
            exceptions = node["exceptions"]
            require(type(exceptions) is list and len(exceptions) <= MAX_EXCEPTIONS)
            relevant = {signature: hi for signature, (_, hi) in limits.items()}
            omitted = [set() for _ in avail]
            for entry in exceptions:
                require(type(entry) is list and len(entry) == 2)
                signature, allowed = _signature(cp, *entry, charge)
                require(signature not in relevant)
                relevant[signature] = allowed
            for stock, vector in relevant:
                ceiling = scale * costs[stock] + penalties[stock]
                if ceiling < sum(profits[i] * q for i, q in vector):
                    omitted[stock].add(vector)
            for stock, excluded in enumerate(omitted):
                _check_missing(cp, stock, profits, scale * costs[stock] + penalties[stock], excluded, charge, stats)
        else:
            relevant = columns
        for (stock, vector), allowed in relevant.items():
            charge(1+len(vector))
            reduced = scale*costs[stock] + penalties[stock] - sum(profits[i]*q for i, q in vector)
            lo, hi = limits.get((stock, vector), (0, allowed))
            total += reduced*(lo if reduced >= 0 else hi)
        if compressed:
            lowers.append(integer_purchase_lower(total, scale, [c for c, cap in zip(costs, avail) if cap != 0]))
        else:
            lowers.append(max(0, -(-total//scale)))
    require(len(seen) == len(tree) and bool(lowers))
    if stats is not None:
        stats.update(work=work, nodes=len(seen), leaves=len(lowers))
    return {objective: min(lowers)}
