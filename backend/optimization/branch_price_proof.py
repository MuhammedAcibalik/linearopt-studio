"""Independent, bounded replay of a primary-objective branch-and-price tree."""
from .price_penalty_proof import FIELDS, ProofLimit

FORMAT = "branch-price-primary/v1"
MAX_NODES = 65
MAX_PATTERNS = 4096
MAX_WORK = 240_000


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


def check(cp, certificate, checkpoint=lambda: None):
    require(set(certificate) == {"format", "canonical_hash", "objective", "tree"}
            and certificate["format"] == FORMAT and certificate["canonical_hash"] == cp["hash"])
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

    columns = _columns(cp, charge)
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
            require(type(stock) is int and type(split) is int and type(sparse) is list
                    and 1 <= len(sparse) <= len(demands))
            require(all(type(entry) is list and len(entry) == 2
                        and all(type(v) is int for v in entry) for entry in sparse))
            signature = stock, tuple(tuple(pair) for pair in sparse)
            require(signature in columns)
            lo, hi = limits.get(signature, (0, columns[signature]))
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

        require(set(node) == {"scale", "profits", "penalties"})
        scale, profits, penalties = node["scale"], node["profits"], node["penalties"]
        require(type(scale) is int and 0 < scale < 2**128
                and type(profits) is list and len(profits) == len(demands)
                and type(penalties) is list and len(penalties) == len(avail)
                and all(type(y) is int and y.bit_length() <= 128 for y in profits)
                and all(type(z) is int and 0 <= z < 2**128 and (cap is not None or z == 0)
                        for cap, z in zip(avail, penalties, strict=True)))
        total = sum(d*y for d, y in zip(demands, profits, strict=True))
        total -= sum(cap*z for cap, z in zip(avail, penalties, strict=True) if cap is not None)
        for (stock, vector), allowed in columns.items():
            charge(1+len(vector))
            reduced = scale*costs[stock] + penalties[stock] - sum(profits[i]*q for i, q in vector)
            lo, hi = limits.get((stock, vector), (0, allowed))
            total += reduced*(lo if reduced >= 0 else hi)
        lowers.append(max(0, -(-total//scale)))
    require(len(seen) == len(tree) and bool(lowers))
    return {objective: min(lowers)}
