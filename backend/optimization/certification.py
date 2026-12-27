"""Independent integer proof boundary. No solver, generator, physical or engine imports.

Small problems admit a finite Bellman-potential certificate. The checker verifies
EVERY legal transition, not a solver's selected branches or a claimed optimum.
Lexicographic potentials are conditional-prefix bounds, including negative max
objectives and the previously used pattern set for distinct-pattern minimization.
Larger problems can use exact relaxation/Farley certificates; solver statuses
alone are never certificates. All work/storage is bounded and may fail unproven.
"""
from fractions import Fraction
from collections import OrderedDict
from hashlib import sha256
from itertools import product
import os
import json
from math import ceil, gcd
from operator import add
import time
from threading import Lock

from . import stock_unit_proof

VERSION = "lo-certifier/1.1"
OBJECTIVES = ("stock_count", "material_cost", "total_stock_length", "scrap_length", "distinct_patterns", "reusable_remnant")
MAX_PARTS = 6
MAX_PIECES = 12
MAX_PATTERNS = 512
MAX_STATES = 5000
MAX_CERT_BYTES = 1024 * 1024
PRICING_NODES = 4096
NECESSARY_FORMATS = ("necessary/v1", "necessary/v2")
FARLEY_FORMATS = ("farley/v1", "farley/v2", "farley/v3", "farley/v4")
INTEGER_PRICING_MIN_STOCKS = 32
INTEGER_PRICING_SECONDS = 0.85
CONDITIONAL_SECONDS = 0.25
CONDITIONAL_OBJECTIVES = {"material_cost", "total_stock_length", "scrap_length", "reusable_remnant"}
PURCHASE_PREFIXES = {"material_cost", "total_stock_length"}
PURCHASE_OBJECTIVES = PURCHASE_PREFIXES | {"stock_count"}
PURCHASE_DIVISORS = (0, 1, 2, 3)
PURCHASE_MAX_STOCKS = 32
PURCHASE_MAX_PARTS = 2000
_checked_farley = OrderedDict()
_farley_lock = Lock()
CHECKED_BOUND_CACHE = 32


class Uncertified(Exception):
    pass


class ValidationInterrupted(Uncertified):
    def __init__(self, outcome, reason):
        super().__init__(reason)
        self.outcome = outcome


def _require(condition):
    if not condition:
        raise Uncertified("invalid_certificate_or_snapshot")


def integer(value):
    return type(value) is int


def snapshot_hash(cp):
    return sha256(json.dumps({k: v for k, v in cp.items() if k != "hash"}, sort_keys=True).encode()).hexdigest()


def validate_snapshot(cp):
    try:
        _require(cp["schema"] == "lo-canonical/1.0" and cp["policy"] == "lo-cut/1.0" and integer(cp["scale"]) and cp["scale"] == 100)
        _require(cp["hash"] == snapshot_hash(cp))
        objectives = cp["objectives"]
        _require(1 <= len(objectives) <= 6 and len(set(objectives)) == len(objectives))
        _require(all(o in OBJECTIVES for o in objectives))
        _require(set(cp["constraints"]) <= {"max_pieces_per_pattern"})
        _require(all(integer(v) and v >= 1 for v in cp["constraints"].values()))
        r = cp["rules"]
        _require(set(r) == {"k", "h", "t", "rmin"} and all(integer(v) and v >= 0 for v in r.values()))
        for s in cp["stocks"]:
            _require(integer(s["L"]) and s["L"] > 0 and integer(s["cost"]) and s["cost"] >= 0)
            _require(s["avail"] is None or (integer(s["avail"]) and s["avail"] >= 0))
            w = s["L"] - (r["h"] + r["k"] if r["h"] else 0) - (r["t"] + r["k"] if r["t"] else 0)
            _require(w > 0 and integer(s["W"]) and integer(s["C"]) and s["W"] == w and s["C"] == w + r["k"])
            _require(isinstance(s["code"], str) and isinstance(s["material"], str))
        for p in cp["parts"]:
            _require(integer(p["l"]) and p["l"] > 0 and integer(p["d"]) and p["d"] > 0)
            _require(p["w"] == p["l"] + r["k"] and integer(p["w"]))
            _require(isinstance(p["code"], str) and isinstance(p["material"], str))
        _require(cp["stocks"] and len({s["code"] for s in cp["stocks"]}) == len(cp["stocks"]))
        _require(len({p["code"] for p in cp["parts"]}) == len(cp["parts"]))
    except (AssertionError, KeyError, TypeError, ValueError):
        raise Uncertified("invalid_canonical_snapshot") from None


def necessary_infeasibility(cp):
    """Exact necessary conditions; limited-stock capacity ignores packing (a relaxation)."""
    for p in cp["parts"]:
        if not any(s["avail"] != 0 and s["material"] == p["material"] and p["w"] <= s["C"] for s in cp["stocks"]):
            return {"format": "necessary/v1", "canonical_hash": cp["hash"], "rule": "part_has_no_stock", "part": p["code"]}
    for material in sorted({p["material"] for p in cp["parts"]}):
        stocks = [s for s in cp["stocks"] if s["material"] == material]
        if all(s["avail"] is not None for s in stocks) and sum(s["C"] * s["avail"] for s in stocks) < sum(
                p["w"] * p["d"] for p in cp["parts"] if p["material"] == material):
            return {"format": "necessary/v1", "canonical_hash": cp["hash"], "rule": "material_capacity", "material": material}
    return None


def _threshold_slots(stocks, threshold, max_pieces, checkpoint):
    available = 0
    for capacity, bars in stocks:
        checkpoint()
        slots = capacity // threshold
        if slots:
            if bars is None:
                return None
            available += bars * (min(slots, max_pieces) if max_pieces is not None else slots)
    return available


def threshold_infeasibility(cp, checkpoint=lambda: None):
    """Find a material threshold with too many pieces for the available bars."""
    by_material, stocks = {}, {}
    for part in cp["parts"]:
        widths = by_material.setdefault(part["material"], {})
        widths[part["w"]] = widths.get(part["w"], 0) + part["d"]
    for stock in cp["stocks"]:
        if stock["avail"] != 0:
            stocks.setdefault(stock["material"], []).append((stock["C"], stock["avail"]))
    max_pieces = cp["constraints"].get("max_pieces_per_pattern")
    for material, widths in sorted(by_material.items()):
        checkpoint()
        offers = stocks.get(material, ())
        unlimited = max((c for c, q in offers if q is None), default=0)
        finite = sorted(((c, q) for c, q in offers if q is not None), reverse=True)
        demand, count = 0, 0
        for threshold in sorted(widths, reverse=True):
            checkpoint()
            if threshold <= unlimited:
                break  # Every lower threshold has positive unlimited supply.
            demand += widths[threshold]
            while count < len(finite) and finite[count][0] >= threshold:
                count += 1
            # Avoid a per-stock timestamp call; the active set fits the canonical 200 types.
            if max_pieces == 1:
                available = sum(q for _, q in finite[:count])
            elif max_pieces is None:
                available = sum((c // threshold) * q for c, q in finite[:count])
            else:
                available = sum(min(max_pieces, c // threshold) * q for c, q in finite[:count])
            if demand > available:
                return {"format": "necessary/v2", "canonical_hash": cp["hash"], "rule": "threshold_piece_capacity",
                        "material": material, "threshold": threshold, "demand": demand, "capacity": available}
    return None


def _check_threshold(cp, certificate, checkpoint):
    _require(set(certificate) == {"format", "canonical_hash", "rule", "material", "threshold", "demand", "capacity"})
    _require(certificate["rule"] == "threshold_piece_capacity" and isinstance(certificate["material"], str))
    material, t, d, u = (certificate[k] for k in ("material", "threshold", "demand", "capacity"))
    _require(all(integer(v) for v in (t, d, u)) and t > 0 and d > u >= 0)
    parts = [p for p in cp["parts"] if p["material"] == material]
    _require(any(p["w"] == t for p in parts))
    _require(d == sum(p["d"] for p in parts if p["w"] >= t))
    stocks = ((s["C"], s["avail"]) for s in cp["stocks"] if s["material"] == material and s["avail"] != 0)
    _require(u == _threshold_slots(stocks, t, cp["constraints"].get("max_pieces_per_pattern"), checkpoint))


def relaxation_bounds(cp):
    """Independently derived unconditional lower bounds in normalized minimization units."""
    out = {o: 0 for o in OBJECTIVES}
    maxp = cp["constraints"].get("max_pieces_per_pattern")
    for material in {p["material"] for p in cp["parts"]}:
        parts = [p for p in cp["parts"] if p["material"] == material]
        stocks = [s for s in cp["stocks"] if s["material"] == material and s["avail"] != 0]
        if not stocks:
            raise Uncertified("no_stock_for_relaxation")
        weight = sum(p["w"] * p["d"] for p in parts)
        number = sum(p["d"] for p in parts)
        capacity = max(s["C"] for s in stocks)
        bars = max(ceil(Fraction(weight, capacity)), ceil(Fraction(number, maxp)) if maxp else 0)
        for k in range(1, 9):
            bars = max(bars, ceil(Fraction(sum(p["d"] for p in parts if p["w"] * (k + 1) > capacity), k)))
        out["stock_count"] += bars
        for objective, field in (("material_cost", "cost"), ("total_stock_length", "L")):
            # Continuous purchase relaxation, now respecting finite availability.
            # Each fractional bar supplies C padded units at its exact price.
            remaining, value = weight, Fraction(0)
            for s in sorted(stocks, key=lambda s: Fraction(s[field], s["C"])):
                take = remaining if s["avail"] is None else min(remaining, s["C"] * s["avail"])
                value += Fraction(take * s[field], s["C"])
                remaining -= take
                if not remaining:
                    break
            if remaining:
                raise Uncertified("no_capacity_for_relaxation")
            out[objective] += ceil(value)
        out["distinct_patterns"] += 1
        # Every nonempty bar consumes at least one demanded piece. Ignoring cuts
        # and availability gives an upper bound on possible reusable material.
        out["reusable_remnant"] -= number * max(s["L"] for s in stocks) - sum(p["l"] * p["d"] for p in parts)
    if cp["rules"]["rmin"] == 0:
        out["scrap_length"] = max(0, out["total_stock_length"] - sum(p["l"] * p["d"] for p in cp["parts"]))
        out["reusable_remnant"] = 0
    return {o: out[o] for o in cp["objectives"]}


def _stock_lattice_lower(cp, checkpoint):
    """Cover raw demand by independently bounded bar loads and finite stock."""
    from .bounds import _cover_count

    if len(cp["parts"]) > 2000 or len(cp["stocks"]) > 200:
        return None
    groups = {}
    for part in cp["parts"]:
        group = groups.setdefault(part["material"], {})
        group[part["l"]] = group.get(part["l"], 0) + part["d"]
    k = cp["rules"]["k"]
    offers = {material: [] for material in groups}
    for stock in cp["stocks"]:
        checkpoint()
        group = groups.get(stock["material"])
        if not group or stock["avail"] == 0:
            continue
        capacity = stock["C"]
        lengths = [length for length in group if length + k <= capacity]
        if not lengths:
            continue
        # At n pieces, the raw span is <= min(n*longest, C-n*k).
        # Its continuous maximum is at the intersection of those lines.
        # With an integer n, the adjacent clipped counts bound every load.
        longest = max(lengths)
        top = min(capacity // (min(lengths) + k), sum(group[length] for length in lengths),
                  cp["constraints"].get("max_pieces_per_pattern", capacity))
        pivot = capacity // (longest + k)
        cardinalities = (max(1, min(top, pivot)), max(1, min(top, pivot + 1)))
        upper = max(min(n * longest, capacity - n * k) for n in cardinalities)
        unit = gcd(*lengths)
        upper -= upper % unit
        if upper:
            offers[stock["material"]].append((upper, 0, stock["avail"]))
    total = 0
    for material, lengths in groups.items():
        checkpoint()
        demand = sum(length * quantity for length, quantity in lengths.items())
        bound = _cover_count(offers[material], demand)
        if bound is None:
            return None  # This format has no infeasibility authority.
        total += bound
    return total


def _legacy_relaxation_bounds(cp):
    """Independently derived unconditional lower bounds in normalized minimization units."""
    out = {o: 0 for o in OBJECTIVES}
    maxp = cp["constraints"].get("max_pieces_per_pattern")
    for material in {p["material"] for p in cp["parts"]}:
        parts = [p for p in cp["parts"] if p["material"] == material]
        stocks = [s for s in cp["stocks"] if s["material"] == material and s["avail"] != 0]
        if not stocks:
            raise Uncertified("no_stock_for_relaxation")
        weight = sum(p["w"] * p["d"] for p in parts)
        number = sum(p["d"] for p in parts)
        out["stock_count"] += max(ceil(Fraction(weight, max(s["C"] for s in stocks))), ceil(Fraction(number, maxp)) if maxp else 0)
        for objective, field in (("material_cost", "cost"), ("total_stock_length", "L")):
            out[objective] += ceil(weight * min(Fraction(s[field], s["C"]) for s in stocks))
        out["distinct_patterns"] += 1
        # Every nonempty bar consumes at least one demanded piece. Ignoring cuts
        # and availability gives an upper bound on possible reusable material.
        out["reusable_remnant"] -= number * max(s["L"] for s in stocks) - sum(p["l"] * p["d"] for p in parts)
    if cp["rules"]["rmin"] == 0:
        out["scrap_length"] = max(0, out["total_stock_length"] - sum(p["l"] * p["d"] for p in cp["parts"]))
        out["reusable_remnant"] = 0
    return {o: out[o] for o in cp["objectives"]}


def _patterns(cp, deadline, is_cancelled=None):
    """Exhaust all demand-bounded count vectors; re-derive physics without generators."""
    parts, r = cp["parts"], cp["rules"]
    answer = []
    for si, s in enumerate(cp["stocks"]):
        if s["avail"] == 0:
            continue
        usable = s["L"] - (r["h"] + r["k"] if r["h"] else 0) - (r["t"] + r["k"] if r["t"] else 0)
        ranges = [range(min(p["d"], (usable + r["k"]) // (p["l"] + r["k"])) + 1)
                  if p["material"] == s["material"] else range(1) for p in parts]
        for counts in product(*ranges):
            _check_work(deadline, is_cancelled)
            n = sum(counts)
            if not n or n > cp["constraints"].get("max_pieces_per_pattern", n):
                continue
            length = sum(p["l"] * c for p, c in zip(parts, counts))
            load = length + r["k"] * (n - 1)
            if load > usable:
                continue
            left = usable - load
            rem = left - min(r["k"], left)
            retained = rem if r["rmin"] > 0 and rem >= r["rmin"] else 0
            vals = {"stock_count": 1, "material_cost": s["cost"], "total_stock_length": s["L"],
                    "scrap_length": s["L"] - length - retained, "reusable_remnant": -retained}
            answer.append((si, counts, vals))
            if len(answer) > MAX_PATTERNS:
                raise Uncertified("certificate_pattern_limit")
    return answer


def ordered_scope(cp):
    return (len(cp["parts"]) <= 3 and len(cp["stocks"]) <= 3
            and MAX_PIECES < sum(p["d"] for p in cp["parts"]) <= 32)


def ordered_optimum(cp, deadline, is_cancelled, *, trace=False, marginal=False):
    """Exact bounded Bellman recurrence over signatures, one layer per signature.

    Equal states have identical future actions. Forget a stock quota only
    after all signatures using that stock. Positive multiplicity pays one
    setup. Never expand a just-updated label within the same layer.
    """
    _require(ordered_scope(cp) and not (trace and marginal))
    # Component minima may come from different paths. They can never carry a plan.
    def merge(table, state, candidate, path):
        old = table.get(state)
        if old is None:
            table[state] = candidate, path
        elif marginal:
            table[state] = tuple(map(min, old[0], candidate)), ()
        elif candidate < old[0]:
            table[state] = candidate, path

    def dominated(previous, made, used, value):
        # Only earlier layers with strictly more quota can dominate.
        for u in range(used):
            prior = previous.get((made, u))
            if prior is not None:
                if marginal:
                    if all(a <= b for a, b in zip(prior[0], value)):
                        return True
                elif prior[0] <= value:
                    return True
        return False

    patterns = sorted(_patterns(cp, deadline, is_cancelled), key=lambda row: -sum(row[1]))
    demand = tuple(p["d"] for p in cp["parts"])
    goals = cp["objectives"]
    # Mixed-radix encoding of *counts*, never of objectives. Component i
    # occupies a digit in [0, demand[i]]. There are at most 11*12*12
    # possible vectors in scope. A checked multiplicity cannot carry.
    strides = []
    states = 1
    for d in demand:
        strides.append(states)
        states *= d + 1
    remaining = [[d - (made // stride) % (d + 1) for made in range(states)]
                 for d, stride in zip(demand, strides)]
    labels = {0: ((0,) * len(goals), ())}
    work = 0
    for j, stock in enumerate(cp["stocks"]):
        quota = stock["avail"]
        limited = quota is not None and quota < sum(demand)
        layer = {(made, 0): value for made, value in labels.items()}
        for si, counts, values in patterns:
            if si != j:
                continue
            _check_work(deadline, is_cancelled)
            widths = [(i, a) for i, a in enumerate(counts) if a]
            step = sum(a * strides[i] for i, a in widths)
            max_q = min(demand[i] // a for i, a in widths)
            # Fixed setup is paid once for every positive multiplicity.
            increments = [tuple(1 if o == "distinct_patterns" else q * values[o] for o in goals)
                          for q in range(1, max_q + 1)]
            # Different quota labels for identical demand share one limit.
            limits = [None] * states
            previous = layer
            layer = previous.copy()
            for (made, used), (value, path) in previous.items():
                _check_work(deadline, is_cancelled)
                if used and dominated(previous, made, used, value):
                    if layer[made, used][0] == value:
                        del layer[made, used]
                    continue
                limit = limits[made]
                if limit is None:
                    limit = max_q
                    for i, a in widths:
                        limit = min(limit, remaining[i][made] // a)
                    limits[made] = limit
                if limited:
                    limit = min(limit, quota - used)
                work += limit + 1
                if work > 240_000:
                    raise Uncertified("ordered_work_limit")
                for q in range(1, limit + 1):
                    dest = (made + q * step, used + q if limited else 0)
                    candidate = tuple(map(add, value, increments[q - 1]))
                    merge(layer, dest, candidate, path + ((si, counts, q),) if trace else ())
                    if len(layer) > 12_000:
                        raise Uncertified("ordered_state_limit")
        labels = {}
        for (made, _), label in layer.items():
            merge(labels, made, *label)
    _check_work(deadline, is_cancelled)
    return labels.get(states - 1, (None, ()))


def ordered_proof(cp, initial, key, deadline, is_cancelled, *, marginal=False):
    certificate = {"format": "ordered-pattern/v1", "canonical_hash": cp["hash"],
                   "objectives": cp["objectives"], "root_value": list(key) if key is not None else None}
    proof = {**initial, "certificates": [*initial["certificates"], certificate]}
    accepted, rejected = [], []
    assessment = evaluate_certificates(cp, proof["certificates"], key, deadline, is_cancelled, accepted=accepted)
    if marginal and key is not None:
        witness = {"format": "ordered-marginals/v1", "canonical_hash": cp["hash"]}
        try:
            value = check_certificate(cp, witness, deadline, is_cancelled)
        except Uncertified as exc:
            # The complete lexicographic proof has already passed its independent check.
            rejected.append(str(exc))
        else:
            assessment = _assess_checked(cp, [*accepted, (witness, value)], key)
            proof["certificates"].append(witness)
    return _finish_proof(cp, proof, key, assessment, rejected)


def _root(cp):
    pieces = sum(p["d"] for p in cp["parts"])
    return (tuple(p["d"] for p in cp["parts"]), tuple(-1 if s["avail"] is None else min(pieces, s["avail"]) for s in cp["stocks"]), 0)


def _edges(cp, patterns, state):
    remaining, available, mask = state
    distinct = "distinct_patterns" in cp["objectives"]
    for pi, (si, counts, vals) in enumerate(patterns):
        if available[si] == 0 or any(c > q for c, q in zip(counts, remaining)):
            continue
        new_avail = tuple(a - 1 if j == si and a >= 0 else a for j, a in enumerate(available))
        child = (tuple(q - c for q, c in zip(remaining, counts)), new_avail, mask | (1 << pi) if distinct else 0)
        cost = tuple((0 if mask & (1 << pi) else 1) if o == "distinct_patterns" else vals[o] for o in cp["objectives"])
        yield child, cost


def enumerated_certificate(cp, deadline=None, is_cancelled=None):
    """Untrusted certificate construction. Only check_certificate grants authority."""
    if len(cp["parts"]) > MAX_PARTS or sum(p["d"] for p in cp["parts"]) > MAX_PIECES:
        raise Uncertified("certificate_instance_limit")
    deadline = deadline if deadline is not None else time.monotonic() + 0.75
    patterns = _patterns(cp, deadline, is_cancelled)
    table = {}

    def visit(state):
        _check_work(deadline, is_cancelled)
        if state in table:
            return table[state]
        if len(table) >= MAX_STATES:
            raise Uncertified("certificate_state_or_time_limit")
        table[state] = None
        best = (0,) * len(cp["objectives"]) if not any(state[0]) else None
        if any(state[0]):
            for child, cost in _edges(cp, patterns, state):
                value = visit(child)
                if value is not None:
                    candidate = tuple(a + b for a, b in zip(cost, value))
                    best = candidate if best is None or candidate < best else best
        table[state] = best
        return best

    value = visit(_root(cp))
    certificate = {"format": "bellman/v1", "canonical_hash": cp["hash"], "objectives": cp["objectives"],
        "root_value": value, "pattern_count": len(patterns),
        "states": [[list(r), list(a), mask, list(v) if v is not None else None] for (r, a, mask), v in table.items()]}
    if len(json.dumps(certificate)) > MAX_CERT_BYTES:
        raise Uncertified("certificate_storage_limit")
    return certificate


def _check_work(deadline, is_cancelled):
    if is_cancelled and is_cancelled():
        raise ValidationInterrupted("CANCELLED", "certificate_cancelled")
    if deadline is not None and time.monotonic() >= deadline:
        raise ValidationInterrupted("INCOMPLETE", "certificate_deadline")


def _check_conditional(deadline, is_cancelled):
    try:
        _check_work(deadline, is_cancelled)
    except ValidationInterrupted as exc:
        label = "conditional_cancelled" if exc.outcome == "CANCELLED" else "conditional_time_limit"
        raise ValidationInterrupted(exc.outcome, label) from None


def _stock_prefix_lower(cp, prefix, objective, checkpoint):
    from .bounds import fixed_stock_bounds

    checkpoint()
    bars = prefix[0]
    if objective == "material_cost":
        return fixed_stock_bounds(cp, bars, "cost", checkpoint)
    fixed = dict(zip(cp["objectives"], prefix))
    length = fixed.get("total_stock_length")
    if objective == "total_stock_length":
        return fixed_stock_bounds(cp, bars, "L", checkpoint)
    parts_length = sum(p["l"] * p["d"] for p in cp["parts"])
    pieces = sum(p["d"] for p in cp["parts"])
    rules = cp["rules"]
    kerf = rules["k"]
    mandatory_loss = (pieces - bars) * kerf + bars * (
        rules["h"] + rules["t"] + kerf * (int(rules["h"] > 0) + int(rules["t"] > 0)))
    if objective == "scrap_length":
        remnant = fixed.get("reusable_remnant", 0 if rules["rmin"] == 0 else None)
        if remnant is None:
            return mandatory_loss
        lower = length if length is not None else fixed_stock_bounds(cp, bars, "L", checkpoint)
        return max(mandatory_loss, lower - parts_length + remnant) if lower is not None else None
    if rules["rmin"] == 0:
        return 0
    negative_length = -length if length is not None else fixed_stock_bounds(cp, bars, "L", checkpoint, sign=-1)
    if negative_length is None:
        return None
    return min(0, negative_length + parts_length + fixed.get("scrap_length", mandatory_loss))


def _stock_slack_lower(cp, prefix, objective):
    """A reusable end would consume at least one final kerf plus the threshold."""
    rules = cp["rules"]
    if not rules["rmin"] or objective not in ("scrap_length", "reusable_remnant"):
        return None
    sizes = {(s["L"], s["C"]) for s in cp["stocks"] if s["avail"] != 0}
    if len(sizes) != 1:
        return None
    length, capacity = sizes.pop()
    bars = prefix[0]
    slack = bars * capacity - sum(p["w"] * p["d"] for p in cp["parts"])
    # Nonnegative slack on each bar cannot exceed their sum. At equality
    # a remnant is reusable. The zero-slack case already has stock-prefix/v1.
    if not 0 < slack < rules["rmin"] + rules["k"]:
        return None
    if objective == "reusable_remnant":
        return 0
    return bars * length - sum(p["l"] * p["d"] for p in cp["parts"])


def _purchase_target(cp, objective):
    if objective in PURCHASE_OBJECTIVES:
        return objective, 0
    if objective == "scrap_length" and cp["rules"]["rmin"] == 0:
        return "total_stock_length", sum(p["l"] * p["d"] for p in cp["parts"])
    return None, 0


def _affine_rows(cp, relations, checkpoint):
    """Validate each relation and return its independent inventory problem."""
    _require(len(cp["parts"]) <= 2000 and len(cp["stocks"]) <= 200
             and cp["objectives"][0] == "material_cost")
    sizes = {}
    for part in cp["parts"]:
        demand, pieces = sizes.get(part["material"], (0, 0))
        sizes[part["material"]] = demand + part["w"] * part["d"], pieces + part["d"]
    _require(isinstance(relations, list) and len(relations) == len(sizes) and bool(sizes))
    offers = {material: [] for material in sizes}
    for stock in cp["stocks"]:
        if stock["material"] in offers and stock["avail"] != 0:
            offers[stock["material"]].append(stock)
    rows = []
    for material, record in zip(sorted(sizes), relations, strict=True):
        _require(isinstance(record, list) and len(record) == 4 and record[0] == material
                 and all(integer(v) and v > 0 and v.bit_length() <= 64 for v in record[1:]))
        _, q, a, b = record
        demand, pieces = sizes[material]
        _require(offers[material])
        for offer in offers[material]:
            checkpoint()
            _require(q * offer["C"] == a + b * offer["cost"])
        rows.append((q, a, b, demand, pieces, sorted(offers[material], key=lambda s: s["cost"])))
    return rows


def _affine_cost(row, checkpoint):
    """Minimum of increasing inventory price and decreasing capacity requirement."""
    q, a, b, demand, pieces, offers = row
    cheapest = bars = 0
    best = None
    for offer in offers:
        checkpoint()
        price = offer["cost"]
        remaining = pieces - bars
        width = remaining if offer["avail"] is None else min(remaining, offer["avail"])
        lo = max(0, 1 - bars)
        if width >= lo:
            # The increasing cheapest-purchase line intersects the decreasing
            # capacity line here. Inspect both adjacent integers and clip.
            cross = (q * demand - a * bars - b * cheapest) // (a + b * price)
            for offset in (cross, cross + 1):
                extra = min(width, max(lo, offset))
                cost_capacity = -((a * (bars + extra) - q * demand) // b)
                value = max(cheapest + price * extra, cost_capacity)
                best = value if best is None else min(best, value)
        cheapest += price * width
        bars += width
        if bars == pieces:
            break
    _require(best is not None)
    return best


def _check_affine_purchase(cp, certificate, checkpoint):
    _require(set(certificate) == {"format", "canonical_hash", "relations"})
    rows = _affine_rows(cp, certificate["relations"], checkpoint)
    return {"material_cost": sum(_affine_cost(row, checkpoint) for row in rows)}


def check_certificate(cp, certificate, deadline=None, is_cancelled=None):
    """Reject missing branches, forged potentials, fixations, hashes and infeasibility.

    A potential <= edge_cost + child_potential for ALL legal choices is a lower
    bound on every completion. Strictly decreasing demand makes this induction
    finite. A root None is accepted only if all completions are impossible.
    """
    conditional = isinstance(certificate, dict) and certificate.get("format") in (
        "stock-prefix/v1", "stock-slack-prefix/v1", "purchase-prefix/v1", "affine-purchase-prefix/v1", "residual-prefix/v1",
        "support-count-prefix/v1", "support-face/v1", *stock_unit_proof.PREFIXES)
    control = _check_conditional if conditional else _check_work

    def checkpoint():
        control(deadline, is_cancelled)

    try:
        checkpoint()
        validate_snapshot(cp)
        checkpoint()
        _require(isinstance(certificate, dict) and len(certificate) <= 16 and certificate["canonical_hash"] == cp["hash"])
        kind = certificate["format"]
        if kind == "necessary/v1":
            _require(certificate == necessary_infeasibility(cp) and certificate is not None)
            checkpoint()
            return None
        if kind == "necessary/v2":
            _check_threshold(cp, certificate, checkpoint)
            checkpoint()
            return None
        if kind in ("relaxation/v1", "relaxation/v2"):
            _require(isinstance(certificate["bounds"], dict) and all(integer(v) for v in certificate["bounds"].values()))
            _require(certificate["bounds"] == (_legacy_relaxation_bounds(cp) if kind == "relaxation/v1" else relaxation_bounds(cp)))
            checkpoint()
            return certificate["bounds"]
        if kind in (*stock_unit_proof.PREFIX_BY_COUNT, *stock_unit_proof.PREFIXES):
            return stock_unit_proof.check(cp, certificate, checkpoint)
        if kind == "stock-lattice/v1":
            _require(set(certificate) == {"format", "canonical_hash", "value"} and "stock_count" in cp["objectives"]
                     and integer(certificate["value"]))
            lower = _stock_lattice_lower(cp, checkpoint)
            _require(lower is not None and lower == certificate["value"])
            checkpoint()
            return {"stock_count": lower}
        if kind == "affine-purchase/v1":
            return _check_affine_purchase(cp, certificate, checkpoint)
        if kind == "affine-purchase-prefix/v1":
            from .affine_prefix import check

            limit = deadline if deadline is not None else time.monotonic() + CONDITIONAL_SECONDS
            return check(cp, certificate, lambda: _check_conditional(limit, is_cancelled))
        if kind in ("residual-prefix/v1", "support-cover/v1", "support-cover/v2", "support-count-prefix/v1", "support-face/v1"):
            from .residual_support import check

            limit = deadline if deadline is not None else time.monotonic() + CONDITIONAL_SECONDS
            return check(cp, certificate, lambda: _check_conditional(limit, is_cancelled))
        if kind in ("price-penalty/v1", "branch-price-primary/v1", "branch-price-primary/v2"):
            from .price_penalty_proof import ProofLimit

            if kind in ("branch-price-primary/v1", "branch-price-primary/v2"):
                from .branch_price_proof import check
            else:
                from .price_penalty_proof import check

            limit = deadline if deadline is not None else time.monotonic() + CONDITIONAL_SECONDS
            try:
                return check(cp, certificate, lambda: _check_work(limit, is_cancelled))
            except ProofLimit as exc:
                raise ValidationInterrupted("RESOURCE_LIMITED", str(exc)) from None
        if kind in ("stock-prefix/v1", "stock-slack-prefix/v1"):
            prefix, objective, value = certificate["prefix"], certificate["objective"], certificate["value"]
            _require(isinstance(prefix, list) and 1 <= len(prefix) < len(cp["objectives"]))
            _require(cp["objectives"][0] == "stock_count" and objective == cp["objectives"][len(prefix)]
                     and objective in CONDITIONAL_OBJECTIVES)
            _require(all(integer(v) and v.bit_length() <= 128 for v in prefix)
                     and 1 <= prefix[0] <= sum(p["d"] for p in cp["parts"]))
            local_deadline = deadline if deadline is not None else time.monotonic() + 0.75
            if kind == "stock-slack-prefix/v1":
                _require(set(certificate) == {"format", "canonical_hash", "prefix", "objective", "value"})
                lower = _stock_slack_lower(cp, prefix, objective)
            else:
                lower = _stock_prefix_lower(cp, prefix, objective, lambda: _check_conditional(local_deadline, is_cancelled))
            _check_conditional(local_deadline, is_cancelled)
            _require(lower is not None and integer(value) and value == lower)
            return value
        if kind == "purchase-prefix/v1":
            from .bounds import purchase_cover, purchase_prefix_bound

            _require(set(certificate) == {"format", "canonical_hash", "prefix", "objective", "divisor", "multiplier", "value"})
            prefix, objective, value = certificate["prefix"], certificate["objective"], certificate["value"]
            _require(isinstance(prefix, list) and 1 <= len(prefix) < len(cp["objectives"]))
            _require(cp["objectives"][0] in PURCHASE_PREFIXES and objective == cp["objectives"][len(prefix)]
                     and all(o in PURCHASE_OBJECTIVES for o in cp["objectives"][:len(prefix)]))
            _require(all(integer(v) and 0 <= v and v.bit_length() <= 128 for v in prefix))
            divisor, multiplier = certificate["divisor"], certificate["multiplier"]
            _require(integer(divisor) and divisor in PURCHASE_DIVISORS and len(cp["stocks"]) <= PURCHASE_MAX_STOCKS
                     and len(cp["parts"]) <= PURCHASE_MAX_PARTS)
            _require(isinstance(multiplier, list) and len(multiplier) == 2
                     and all(integer(v) and 0 < v and v.bit_length() <= 64 for v in multiplier))
            target, offset = _purchase_target(cp, objective)
            _require(target is not None)

            local_deadline = deadline if deadline is not None else time.monotonic() + 0.75
            checkpoint = lambda: _check_conditional(local_deadline, is_cancelled)
            rows = purchase_cover(cp, divisor, cp["objectives"][0], target, checkpoint)
            lower = purchase_prefix_bound(rows, prefix[0], Fraction(*multiplier), checkpoint) if rows else None
            checkpoint()
            _require(lower is not None and integer(value) and value == lower - offset)
            return value
        if kind in FARLEY_FORMATS:
            from . import bounds
            profits, objective = certificate["profits"], certificate["objective"]
            _require(objective in ("stock_count", "material_cost", "total_stock_length"))
            _require(isinstance(profits, (list, tuple)) and len(profits) == len(cp["parts"]))
            _require(all(integer(p) and p >= 0 and p.bit_length() <= 1024 for p in profits))
            # Cache only a previously INDEPENDENTLY checked exact computation,
            # never a solver proposal or mutable certificate. Snapshot validation
            # above binds every demand/rule/availability/price to this hash.
            # Formats are separate keys, and strict ints prevent bool/float aliases.
            separated = kind == "farley/v3"
            if kind == "farley/v4":
                _require(set(certificate) == {"format", "canonical_hash", "objective", "profits", "value", "separated"})
                separated = certificate["separated"]
                _require(type(separated) is bool)
            cache_key = (cp["hash"], kind, objective, tuple(profits), separated)
            with _farley_lock:
                value = _checked_farley.get(cache_key)
            if value is None:
                if kind == "farley/v4":
                    value = bounds.certify_integer(cp, objective, profits, separated, checkpoint)
                else:
                    value = bounds.certify(cp, objective, profits, node_limit=PRICING_NODES,
                                           dynamic=kind != "farley/v1", separated=separated, checkpoint=checkpoint)
            _require(value is not None and integer(certificate["value"]) and value == certificate["value"])
            with _farley_lock:
                checkpoint()
                _checked_farley[cache_key] = value
                _checked_farley.move_to_end(cache_key)
                if len(_checked_farley) > CHECKED_BOUND_CACHE:
                    _checked_farley.popitem(last=False)
            return value
        if kind == "ordered-marginals/v1":
            _require(set(certificate) == {"format", "canonical_hash"})
            minima, _ = ordered_optimum(cp, deadline, is_cancelled, marginal=True)
            _require(minima is not None)
            return dict(zip(cp["objectives"], minima))
        if kind == "ordered-pattern/v1":
            _require(set(certificate) == {"format", "canonical_hash", "objectives", "root_value"})
            _require(certificate["objectives"] == cp["objectives"])
            value = certificate["root_value"]
            _require(value is None or (isinstance(value, list) and len(value) == len(cp["objectives"])
                                       and all(integer(v) for v in value)))
            optimum, _ = ordered_optimum(cp, deadline, is_cancelled)
            _require(value == (list(optimum) if optimum is not None else None))
            return optimum
        _require(kind == "bellman/v1" and certificate["objectives"] == cp["objectives"])
        _require(len(cp["parts"]) <= MAX_PARTS and sum(p["d"] for p in cp["parts"]) <= MAX_PIECES)
        _require(len(certificate["states"]) <= MAX_STATES and len(json.dumps(certificate)) <= MAX_CERT_BYTES)
        local_deadline = deadline if deadline is not None else time.monotonic() + 0.75
        patterns = _patterns(cp, local_deadline, is_cancelled)
        _require(integer(certificate["pattern_count"]) and certificate["pattern_count"] == len(patterns))
        _require(certificate["root_value"] is None or (len(certificate["root_value"]) == len(cp["objectives"]) and all(integer(v) for v in certificate["root_value"])))
        table = {}
        for r, a, mask, v in certificate["states"]:
            _check_work(local_deadline, is_cancelled)
            _require(len(r) == len(cp["parts"]) and len(a) == len(cp["stocks"]))
            _require(all(integer(x) for x in [*r, *a, mask]) and mask >= 0)
            _require(all(0 <= x <= p["d"] for x, p in zip(r, cp["parts"])))
            _require(v is None or (len(v) == len(cp["objectives"]) and all(integer(x) for x in v)))
            state = (tuple(r), tuple(a), mask)
            _require(state not in table)
            table[state] = tuple(v) if v is not None else None
        root = _root(cp)
        _require(root in table)
        pending, seen = [root], set()
        while pending:
            _check_work(local_deadline, is_cancelled)
            state = pending.pop()
            if state in seen:
                continue
            seen.add(state)
            value = table[state]
            if not any(state[0]):
                _require(value == (0,) * len(cp["objectives"]))
                continue
            for child, cost in _edges(cp, patterns, state):
                _require(child in table)
                sub = table[child]
                if sub is not None:
                    _require(value is not None and value <= tuple(a + b for a, b in zip(cost, sub)))
                pending.append(child)
        _require(len(seen) == len(table))
        _require(certificate["root_value"] == (list(table[root]) if table[root] is not None else None) or certificate["root_value"] == table[root])
        _check_work(local_deadline, is_cancelled)
        return table[root]
    except MemoryError:
        raise ValidationInterrupted("RESOURCE_LIMITED", "certificate_memory_limit") from None
    except (AssertionError, KeyError, TypeError, ValueError, OverflowError, IndexError):
        raise Uncertified("invalid_certificate") from None


def initial_proof(cp, *, timings=None, deadline=None, is_cancelled=None):
    started = time.monotonic()
    _check_work(deadline, is_cancelled)
    validate_snapshot(cp)
    if timings is not None:
        timings["canonical_validation_s"] = round(time.monotonic() - started, 6)
    detected_at = time.monotonic()
    checkpoint = lambda: _check_work(deadline, is_cancelled)
    checkpoint()
    necessary = necessary_infeasibility(cp) or threshold_infeasibility(cp, checkpoint)
    if timings is not None:
        timings["necessary_generation_s"] = round(time.monotonic() - detected_at, 6)
    if necessary:
        replay_at = time.monotonic()
        check_certificate(cp, necessary, deadline, is_cancelled)
        if timings is not None:
            timings["necessary_initial_replay_s"] = round(time.monotonic() - replay_at, 6)
        return {"version": VERSION, "guarantee": "independent_infeasibility", "certificates": [necessary], "levels_proven": 0}
    certificate = {"format": "relaxation/v2", "canonical_hash": cp["hash"], "bounds": relaxation_bounds(cp)}
    check_certificate(cp, certificate, deadline, is_cancelled)
    return {"version": VERSION, "guarantee": "unproven", "certificates": [certificate], "levels_proven": 0}


def evaluate_certificates(cp, certificates, key=None, deadline=None, is_cancelled=None, *, accepted=None):
    """Reconstruct authority from checked evidence; never consume levels_proven."""
    _check_work(deadline, is_cancelled)
    validate_snapshot(cp)
    _require(isinstance(certificates, list) and 1 <= len(certificates) <= 16)
    for kind in ("ordered-pattern/v1", "ordered-marginals/v1"):
        _require(sum(isinstance(c, dict) and c.get("format") == kind for c in certificates) <= 1)
    checked = accepted if accepted is not None else []
    for certificate in certificates:
        value = check_certificate(cp, certificate, deadline, is_cancelled)
        _check_work(deadline, is_cancelled)
        checked.append((certificate, value))
    assessment = _assess_checked(cp, checked, key)
    _check_work(deadline, is_cancelled)
    return assessment


def _assess_checked(cp, checked, key):
    lower, vectors, impossible, conditional = {}, [], False, {}
    for certificate, value in checked:
        kind = certificate["format"]
        if kind in NECESSARY_FORMATS or (kind in ("bellman/v1", "ordered-pattern/v1") and value is None):
            impossible = True
        elif kind in ("bellman/v1", "ordered-pattern/v1"):
            vectors.append(tuple(value))
        elif kind in ("ordered-marginals/v1", "relaxation/v1", "relaxation/v2", "stock-lattice/v1", "affine-purchase/v1",
                      "support-cover/v1", "support-cover/v2", "price-penalty/v1", *stock_unit_proof.PREFIX_BY_COUNT,
                      "branch-price-primary/v1", "branch-price-primary/v2"):
            for o, v in value.items():
                lower[o] = max(lower.get(o, v), v)
        elif kind in FARLEY_FORMATS:
            o = certificate["objective"]
            lower[o] = max(lower.get(o, value), value)
            if o == "total_stock_length" and cp["rules"]["rmin"] == 0:
                v = value - sum(p["l"] * p["d"] for p in cp["parts"])
                lower["scrap_length"] = max(lower.get("scrap_length", v), v)
        elif kind in ("stock-prefix/v1", "stock-slack-prefix/v1", "purchase-prefix/v1", "affine-purchase-prefix/v1", "residual-prefix/v1",
                      "support-count-prefix/v1", "support-face/v1", *stock_unit_proof.PREFIXES):
            prefix = certificate["prefix"]
            i = len(prefix)
            _require(key is not None and prefix == list(key[:i]))
            if i not in conditional or value > conditional[i][0]:
                method = {"stock-prefix/v1": "fixed_stock_count_relaxation",
                          "stock-slack-prefix/v1": "fixed_stock_count_relaxation",
                          stock_unit_proof.PREFIX: "saturated_stock_units",
                          stock_unit_proof.DIVISOR_PREFIX: "saturated_stock_units",
                          "purchase-prefix/v1": "fixed_purchase_objective_relaxation",
                          "affine-purchase-prefix/v1": "affine_fixed_cost_inventory",
                          "residual-prefix/v1": "residual_fixed_face",
                          "support-count-prefix/v1": "support_fixed_stock_count",
                          "support-face/v1": "support_fixed_face"}[kind]
                conditional[i] = value, method
    _require(not impossible or key is None)
    relaxation = tuple(lower.get(o) for o in cp["objectives"])
    vectors.append(relaxation)
    levels, source = 0, None
    if key is not None:
        for vector in vectors:
            # A later unconditional bound is used only after the exact earlier
            # optima are proven and fixed to the verified primal prefix.
            prefix = 0
            while prefix < len(key) and vector[prefix] is not None and key[prefix] == vector[prefix]:
                prefix += 1
            if prefix > levels:
                levels, source = prefix, "unconditional_relaxation_under_fixed_prefix" if vector is relaxation else "complete_lexicographic_bellman_potential"
        primary = [v[0] for v in vectors if v and v[0] is not None]
        _require(not primary or max(primary) <= key[0])
        # Every unconditional inequality holds for every feasible plan,
        # including objectives beyond the as-yet unproven prefix.
        _require(all(bound is None or bound <= key[i] for i, bound in enumerate(relaxation)))
        _require(all(tuple(v) <= tuple(key) for v in vectors[:-1]))
    assessment = {"levels_proven": levels, "method": source, "infeasible": impossible, "unconditional_bounds": lower,
                  "primary_lower": max((v[0] for v in vectors if v and v[0] is not None), default=None)}
    if conditional:
        methods = [source] * levels
        records = []
        for i, (value, method) in sorted(conditional.items()):
            # A certificate tied to the incumbent alone cannot authorize a
            # fixation. Earlier checked evidence must already prove it.
            _require(i <= levels and value <= key[i])
            records.append({"objective": cp["objectives"][i], "lower": value, "prefix": list(key[:i])})
            if i == levels and value == key[i]:
                levels += 1
                methods.append(method)
                while levels < len(key) and relaxation[levels] == key[levels]:
                    levels += 1
                    methods.append("unconditional_relaxation_under_fixed_prefix")
        assessment.update(levels_proven=levels, method=methods[-1], level_methods=methods, conditional_bounds=records)
    return assessment


def _extend_stock_prefix(cp, certificates, key, assessment, deadline, is_cancelled):
    if key is None or cp["objectives"][0] != "stock_count" or not key[0]:
        return assessment, None
    while 0 < assessment["levels_proven"] < len(key) and len(certificates) < 16:
        i = assessment["levels_proven"]
        objective, prefix = cp["objectives"][i], list(key[:i])
        if objective not in CONDITIONAL_OBJECTIVES:
            break
        try:
            assignment = None
            if objective in ("scrap_length", "reusable_remnant"):
                for unit in certificates:
                    if unit["format"] in stock_unit_proof.PREFIX_BY_COUNT and unit["value"] == prefix[0]:
                        _, assignment = stock_unit_proof.limits(
                            cp, unit["scale"], lambda: _check_conditional(deadline, is_cancelled), kind=unit["format"])
                        if assignment is not None:
                            break
            if assignment is not None:
                value = assignment[objective]
            else:
                value = _stock_prefix_lower(cp, prefix, objective, lambda: _check_conditional(deadline, is_cancelled))
            slack = _stock_slack_lower(cp, prefix, objective) if assignment is None else None
            use_slack = slack is not None and (value is None or slack > value)
            if use_slack:
                value = slack
            previous = assessment["unconditional_bounds"].get(objective)
            if value is None or (previous is not None and value <= previous):
                break
            candidate = {"format": "stock-prefix/v1", "canonical_hash": cp["hash"],
                         "prefix": prefix, "objective": objective, "value": value}
            if assignment is not None:
                candidate.update(format=stock_unit_proof.PREFIX_BY_COUNT[unit["format"]], scale=unit["scale"])
            elif use_slack:
                candidate["format"] = "stock-slack-prefix/v1"
            checked = evaluate_certificates(cp, certificates + [candidate], key, deadline, is_cancelled)
        except Uncertified as exc:
            return assessment, str(exc)
        except MemoryError:
            return assessment, "conditional_memory_limit"
        certificates.append(candidate)
        assessment = checked
        if assessment["levels_proven"] == i:
            break
    return assessment, None


def _extend_purchase_prefix(cp, certificates, key, assessment, deadline, is_cancelled):
    from .bounds import purchase_cover, purchase_multipliers, purchase_prefix_bound

    if key is None or len(cp["stocks"]) > PURCHASE_MAX_STOCKS or len(cp["parts"]) > PURCHASE_MAX_PARTS:
        return assessment, None

    def checkpoint():
        _check_conditional(deadline, is_cancelled)

    while 0 < assessment["levels_proven"] < len(key) and len(certificates) < 16:
        i = assessment["levels_proven"]
        objective = cp["objectives"][i]
        target, offset = _purchase_target(cp, objective)
        if target is None or any(o not in PURCHASE_OBJECTIVES for o in cp["objectives"][:i]):
            break
        best = assessment["unconditional_bounds"].get(objective, 0)
        candidate = None
        try:
            for divisor in PURCHASE_DIVISORS:
                rows = purchase_cover(cp, divisor, cp["objectives"][0], target, checkpoint)
                if not rows:
                    continue
                for multiplier in sorted({Fraction(1), *purchase_multipliers(rows, checkpoint)}):
                    if max(multiplier.numerator.bit_length(), multiplier.denominator.bit_length()) > 64:
                        continue
                    lower = purchase_prefix_bound(rows, key[0], multiplier, checkpoint)
                    if lower is not None and lower - offset > best:
                        best = lower - offset
                        candidate = {"format": "purchase-prefix/v1", "canonical_hash": cp["hash"], "prefix": list(key[:i]),
                                     "objective": objective, "divisor": divisor, "value": best,
                                     "multiplier": [multiplier.numerator, multiplier.denominator]}
                    if best == key[i]:
                        break
                if best == key[i]:
                    break
            if candidate is None:
                break
            checked = evaluate_certificates(cp, certificates + [candidate], key, deadline, is_cancelled)
        except Uncertified as exc:
            return assessment, str(exc)
        except MemoryError:
            return assessment, "conditional_memory_limit"
        certificates.append(candidate)
        assessment = checked
        if assessment["levels_proven"] == i:
            break
    return assessment, None


def add_affine_conditions(cp, certificates, accepted, key, assessment, proposals, deadline, is_cancelled):
    """Accept ordered proposals only on the independently established prefix."""
    for proposal in proposals:
        level = len(proposal["prefix"])
        if level < assessment["levels_proven"]:
            continue
        if level != assessment["levels_proven"] or len(certificates) >= 16:
            break
        try:
            value = check_certificate(cp, proposal, deadline, is_cancelled)
            checked = _assess_checked(cp, [*accepted, (proposal, value)], key)
        except Uncertified as exc:
            return assessment, str(exc)
        except MemoryError:
            return assessment, "conditional_memory_limit"
        previous = assessment["unconditional_bounds"].get(proposal["objective"])
        if previous is not None and previous >= value:
            break
        certificates.append(proposal)
        accepted.append((proposal, value))
        assessment = checked
    return assessment, None


def _finish_proof(cp, proof, key, assessment, rejected):
    proof.update(assessment, rejected_evidence=rejected)
    proof["guarantee"] = "independent_infeasibility" if assessment["infeasible"] else "independent_global" if key is not None and assessment["levels_proven"] == len(cp["objectives"]) else "independent_prefix" if assessment["levels_proven"] else "unproven"
    methods = assessment.get("level_methods", [assessment["method"]] * assessment["levels_proven"])
    proof["level_records"] = [{"objective": o, "normalized_value": key[i], "method": methods[i],
                               "conditioned_on": [{"objective": p, "normalized_value": key[j]} for j, p in enumerate(cp["objectives"][:i])]}
                              for i, o in enumerate(cp["objectives"][:assessment["levels_proven"]])] if key is not None else []
    return proof


def replay_on_primal(cp, proof, key, deadline, is_cancelled):
    """Rebuild the receipt for a changed primal from the original witnesses."""
    assessment = evaluate_certificates(cp, proof["certificates"], key, deadline, is_cancelled)
    return _finish_proof(cp, dict(proof), key, assessment, proof["rejected_evidence"])


def stock_lattice_probe(cp, initial, key, deadline, is_cancelled):
    """Offer a bound to the normal evidence pipeline and advance only a checked prefix."""
    if "stock_count" not in cp["objectives"] or initial["guarantee"] == "independent_infeasibility":
        return initial, None
    try:
        value = _stock_lattice_lower(cp, lambda: _check_work(deadline, is_cancelled))
        if value is None or value <= initial["certificates"][0]["bounds"]["stock_count"]:
            return initial, None
        if key is not None and value > key[cp["objectives"].index("stock_count")]:
            return initial, None
        certificate = {"format": "stock-lattice/v1", "canonical_hash": cp["hash"], "value": value}
        certificates = [*initial["certificates"], certificate]
        assessment = evaluate_certificates(cp, certificates, key, deadline, is_cancelled)
        updated = {**initial, "certificates": certificates}
        if key is not None and assessment["levels_proven"] == len(key):
            return updated, _finish_proof(cp, dict(updated), key, assessment, [])
        return updated, None
    except (Uncertified, MemoryError):
        return initial, None


def stock_units_probe(cp, initial, key, scale, deadline, is_cancelled, *, kind=stock_unit_proof.COUNT):
    """Keep an unconditional bound. Bind any remnant proof only to the checked winner."""
    try:
        bars, _ = stock_unit_proof.limits(cp, scale, lambda: _check_work(deadline, is_cancelled), kind=kind)
        if bars < initial["certificates"][0]["bounds"]["stock_count"]:
            return initial, None
        certificate = {"format": kind, "canonical_hash": cp["hash"],
                       "scale": scale, "value": bars}
        witnesses = [*initial["certificates"], certificate]
        checked = evaluate_certificates(cp, witnesses, key, deadline, is_cancelled)
        initial = {**initial, "certificates": witnesses}
        if key is not None and bars == key[0]:
            full = list(witnesses)
            checked, error = _extend_stock_prefix(cp, full, key, checked, deadline, is_cancelled)
            if not error and checked["levels_proven"] == len(key):
                return initial, _finish_proof(cp, {**initial, "certificates": full}, key, checked, [])
    except (Uncertified, ValueError, MemoryError):
        pass
    return initial, None


def _stock_count_profits(cp):
    """Propose cardinality witnesses for limiting long-stock availability."""
    previous = [1] * len(cp["parts"])
    yield previous
    unlimited = {}
    for stock in cp["stocks"]:
        if stock["avail"] is None:
            material = stock["material"]
            unlimited[material] = max(unlimited.get(material, 0), stock["C"])
    scarce = {s["material"] for s in cp["stocks"]
              if s["avail"] not in (None, 0) and s["C"] > unlimited.get(s["material"], s["C"])}
    if not scarce:
        return
    for divisor in (2, 3):
        profits = [int(p["material"] in scarce and p["w"] * divisor > unlimited[p["material"]])
                   for p in cp["parts"]]
        if any(profits) and profits != previous:
            yield profits
            previous = profits


def _integer_pricing_enabled(cp):
    return (sum(s["avail"] != 0 for s in cp["stocks"]) >= INTEGER_PRICING_MIN_STOCKS
            and os.environ.get("LINEAROPT_FARLEY_V4_WRITE") == "true")


def _farley_candidate(cp, objective, profits, separated, integer_pricing, checkpoint=lambda: None):
    from . import bounds
    if integer_pricing:
        value = bounds.certify_integer(cp, objective, profits, separated, checkpoint)
        certificate = {"format": "farley/v4", "separated": separated}
    else:
        value = bounds.certify(cp, objective, profits, node_limit=PRICING_NODES, separated=separated, checkpoint=checkpoint)
        certificate = {"format": "farley/v3" if separated else "farley/v2"}
    if value is None:
        return None
    return {**certificate, "canonical_hash": cp["hash"], "objective": objective, "profits": profits, "value": value}


def early_stock_proof(cp, initial, key, deadline, is_cancelled):
    """Cheap proof probe for a verified incumbent. Incomplete evidence never stops search."""
    if len(key) < 2 or cp["objectives"][0] != "stock_count" or cp["objectives"][1] not in CONDITIONAL_OBJECTIVES:
        return None
    certificates = list(initial["certificates"])
    try:
        _check_work(deadline, is_cancelled)
        old = max([certificates[0]["bounds"]["stock_count"]] +
                  [c["value"] for c in certificates if c["format"] in stock_unit_proof.PREFIX_BY_COUNT])
        if old != key[0]:
            for profits in _stock_count_profits(cp):
                _check_work(deadline, is_cancelled)
                certificate = _farley_candidate(cp, "stock_count", profits, True, _integer_pricing_enabled(cp),
                                                lambda: _check_work(deadline, is_cancelled))
                if certificate is not None and certificate["value"] == key[0]:
                    certificates.append(certificate)
                    break
            else:
                return None
        assessment = evaluate_certificates(cp, certificates, key, deadline, is_cancelled)
        assessment, error = _extend_stock_prefix(cp, certificates, key, assessment, deadline, is_cancelled)
        _check_work(deadline, is_cancelled)
    except (Uncertified, MemoryError):
        return None
    if error or assessment["levels_proven"] != len(key):
        return None
    return _finish_proof(cp, {**initial, "certificates": certificates}, key, assessment, [])


def certify(cp, key=None, duals=None, enumerate_small=True, is_cancelled=None, *, timings=None,
            deadline=None, initial=None, purchase_witness=None, affine_conditions=(), unified=False,
            proof_memory=None, demand_cover=False):
    proof = dict(initial if initial is not None else initial_proof(cp, deadline=deadline, is_cancelled=is_cancelled))
    certificates = list(proof["certificates"])
    proof["certificates"] = certificates
    rejected = []
    if proof_memory is not None and not proof_memory.for_problem(cp):
        proof_memory = None
    if purchase_witness is not None and proof["guarantee"] != "independent_infeasibility":
        try:
            check_certificate(cp, purchase_witness, deadline, is_cancelled)
            certificates.append(purchase_witness)
        except Uncertified as exc:
            rejected.append(str(exc))
    generated = {}
    accepted = []
    checked_starter = 0
    if proof_memory is not None and key is not None:
        reused = proof_memory.seed(key, certificates)
        if reused:
            certificates.extend(reused)
            try:
                evaluate_certificates(cp, certificates, key, deadline, is_cancelled, accepted=accepted)
            except ValidationInterrupted as exc:
                if not accepted:
                    accepted.append((certificates[0], certificates[0].get("bounds")))
                proof["certificates"] = [c for c, _ in accepted]
                return _finish_proof(cp, proof, key, _assess_checked(cp, accepted, key), [*rejected, str(exc)])
            checked_starter = len(certificates)
    pricing_started = time.monotonic()
    if proof["guarantee"] != "independent_infeasibility":
        from . import bounds
        # Profit vectors are untrusted. The claimed LP objective is never used.
        needed = set(cp["objectives"]) & {"stock_count", "material_cost", "total_stock_length"}
        if "scrap_length" in cp["objectives"] and cp["rules"]["rmin"] == 0:
            needed.add("total_stock_length")
        primary = cp["objectives"][0]
        if primary == "scrap_length" and cp["rules"]["rmin"] == 0:
            primary = "total_stock_length"
        separated = (len({p["material"] for p in cp["parts"]}) > 1
                     or any(s["avail"] not in (None, 0) for s in cp["stocks"])
                     or "max_pieces_per_pattern" in cp["constraints"])

        integer_pricing = _integer_pricing_enabled(cp)
        pricing_deadline = pricing_started + INTEGER_PRICING_SECONDS
        if deadline is not None:
            pricing_deadline = min(pricing_deadline, deadline)
        elif not integer_pricing:
            pricing_deadline = None
        interrupted = False

        def add_farley(objective, profits, stricter_than=None):
            nonlocal interrupted
            if interrupted or len(certificates) >= 15:
                return True
            use_separated = separated and objective == primary
            token = (objective, use_separated, integer_pricing, tuple(profits)) if proof_memory is not None else None
            certificate = proof_memory.priced(token) if proof_memory is not None else None
            trace = None
            if timings is not None and "runtime_021r" in timings:
                trace = dict(start=time.monotonic(), objective=objective, cached=certificate is not None,
                             profits_sha256=sha256(json.dumps(profits).encode()).hexdigest())
                timings["runtime_021r"].setdefault("pricing", []).append(trace)
            try:
                if certificate is None:
                    certificate = _farley_candidate(cp, objective, profits, use_separated, integer_pricing,
                                                    lambda: _check_work(pricing_deadline, is_cancelled))
                    if proof_memory is not None and certificate is not None:
                        generated[token] = certificate
            except (ValidationInterrupted, MemoryError) as exc:
                if trace is not None:
                    trace.update(end=time.monotonic(), stop=type(exc).__name__)
                interrupted = True
                rejected.append("integer_pricing_interrupted" if integer_pricing else "legacy_pricing_interrupted")
                rejected.append(str(exc) if isinstance(exc, ValidationInterrupted) else "certificate_memory_limit")
                return True
            if trace is not None:
                trace.update(end=time.monotonic(), stop="dominated_or_duplicate" if certificate else "no_witness")
            if certificate is None:
                return False
            # Keep one slot for the independently enumerated certificate.
            if (stricter_than is None or certificate["value"] > stricter_than) and (
                    proof_memory is None or certificate not in certificates):
                certificates.append(certificate)
                if trace is not None:
                    trace["stop"] = "submitted_for_replay"
            return True

        def _pricing_stopped():
            nonlocal interrupted
            if interrupted:
                return True
            try:
                _check_work(pricing_deadline, is_cancelled)
            except ValidationInterrupted as exc:
                interrupted = True
                rejected.append("integer_pricing_interrupted" if integer_pricing else "legacy_pricing_interrupted")
                rejected.append(str(exc))
                return True
            return False

        for objective in sorted(needed):
            if _pricing_stopped():
                break
            add_farley(objective, [p["w"] for p in cp["parts"]])
        if not interrupted and separated and primary in ("stock_count", "material_cost"):
            for profits in _stock_count_profits(cp):
                if _pricing_stopped():
                    break
                old = max([certificates[0]["bounds"][primary]] +
                          [c["value"] for c in certificates if c.get("objective") == primary])
                add_farley(primary, profits, stricter_than=old)
        for ys in list((duals or {}).values())[:4]:
            if _pricing_stopped():
                break
            if not isinstance(ys, dict):
                rejected.append("invalid_dual_mapping")
                continue
            for objective, y in list(ys.items())[:3]:
                if _pricing_stopped():
                    break
                try:
                    if objective not in needed:
                        continue
                    minimum = None
                    if objective == primary == "material_cost" and separated:
                        minimum = max([certificates[0]["bounds"][objective]] +
                                      [c["value"] for c in certificates if c.get("objective") == objective])
                    scaled_profits = bounds.scaled(y, checkpoint=lambda: _check_work(pricing_deadline, is_cancelled))
                    if not add_farley(objective, scaled_profits, stricter_than=minimum):
                        raise ValueError()
                except ValidationInterrupted as exc:
                    interrupted = True
                    rejected.append("integer_pricing_interrupted" if integer_pricing else "legacy_pricing_interrupted")
                    rejected.append(str(exc))
                    break
                except (ValueError, TypeError, OverflowError):
                    rejected.append("invalid_or_vacuous_dual")
        if timings is not None:
            timings["pricing_s"] = round(time.monotonic() - pricing_started, 6)
        if enumerate_small:
            try:
                _check_work(deadline, is_cancelled)
                certificate = enumerated_certificate(cp, deadline, is_cancelled)
                check_certificate(cp, certificate, deadline, is_cancelled)
                certificates.append(certificate)
            except (Uncertified, MemoryError) as exc:
                rejected.append(str(exc) if isinstance(exc, Uncertified) else "certificate_memory_limit")
    try:
        _check_work(deadline, is_cancelled)
        unchecked = certificates[checked_starter:]
        assessment = (evaluate_certificates(cp, unchecked, key, deadline, is_cancelled, accepted=accepted)
                      if unchecked else _assess_checked(cp, accepted, key))
    except ValidationInterrupted as exc:
        rejected.append(str(exc))
        if not accepted:
            certificate = certificates[0]
            # The mandatory initial witness was independently checked at entry.
            accepted.append((certificate, certificate.get("bounds")))
        proof["certificates"] = [c for c, _ in accepted]
        assessment = _assess_checked(cp, accepted, key)
        if proof_memory is not None:
            proof_memory.accept(accepted, generated.items())
        return _finish_proof(cp, proof, key, assessment, rejected)
    extend = _extend_purchase_prefix if cp["objectives"][0] in PURCHASE_PREFIXES else _extend_stock_prefix
    conditional_deadline = time.monotonic() + CONDITIONAL_SECONDS
    if deadline is not None:
        conditional_deadline = min(conditional_deadline, deadline)

    def _conditional_active():
        return (deadline is None or time.monotonic() < conditional_deadline) and not (is_cancelled and is_cancelled())

    if affine_conditions and key is not None and _conditional_active():
        assessment, error = add_affine_conditions(cp, certificates, accepted, key, assessment,
                                                  affine_conditions, conditional_deadline, is_cancelled)
        if error:
            rejected.append(error)
    if unified and key is not None and _conditional_active():
        from .exact_program_proof import enrich

        assessment, error = enrich(cp, certificates, accepted, key, assessment, conditional_deadline, is_cancelled,
                                   demand_cover=demand_cover)
        if error:
            rejected.append(error)
    before_extend = len(certificates)
    if _conditional_active():
        assessment, error = extend(cp, certificates, key, assessment, conditional_deadline, is_cancelled)
        if error:
            rejected.append(error)
    if unified and key is not None and len(certificates) != before_extend and assessment["levels_proven"] < len(key) and _conditional_active():
        # The older extender may have appended evidence. Rebuild its checked
        # inputs under the same bounded deadline before proposing more.
        try:
            accepted = []
            assessment = evaluate_certificates(cp, certificates, key, conditional_deadline, is_cancelled, accepted=accepted)
            assessment, error = enrich(cp, certificates, accepted, key, assessment, conditional_deadline, is_cancelled,
                                       demand_cover=demand_cover)
            if error:
                rejected.append(error)
        except (Uncertified, MemoryError) as exc:
            rejected.append(str(exc) or "supplementary_replay_limit")
    if proof_memory is not None:
        proof_memory.accept(accepted, generated.items())
    return _finish_proof(cp, proof, key, assessment, rejected)


def _published_hash(cp, plan):
    """Reconstruct the legacy digest from verified segments, never the solver's counts."""
    from collections import Counter
    from .sparse_plan import SparsePlan, ordering

    indices = {part["code"]: i for i, part in enumerate(cp["parts"])}
    stocks = {stock["code"]: i for i, stock in enumerate(cp["stocks"])}
    rows = []
    for pattern in plan["patterns"]:
        counts = Counter(indices[s["part"]] for s in pattern["segments"] if s["kind"] == "part")
        rows.append((stocks[pattern["stock"]], tuple(sorted(counts.items())), pattern["repetitions"]))
    rows.sort(key=lambda r: (ordering(r), r[2]))
    return SparsePlan(len(indices), tuple(rows)).solution_hash()


def verify_result(cp, result, *, timings=None, deadline=None, is_cancelled=None, accepted=None):
    """Second boundary before storage: recheck primal AND the published guarantee."""
    from .verifier import verify_plan
    from .canonical import objective_key
    _check_work(deadline, is_cancelled)
    status = result.get("status")
    _require(status in ("GLOBAL_OPTIMAL", "FEASIBLE_NOT_PROVEN", "PROVEN_INFEASIBLE", "UNKNOWN", "FAILED", "CANCELLED"))
    # Published metadata must describe the same canonical problem. Older
    # receipts may omit these fields, but must never contradict the snapshot.
    for field, source in (("objectives", "objectives"), ("problem_hash", "hash"),
                          ("schema_version", "schema"), ("cut_policy", "policy")):
        if field in result:
            _require(result[field] == cp[source])
    key = None
    physical_started = time.monotonic()
    if result.get("plan") is not None:
        report = verify_plan(cp, result["plan"])
        _require(report["valid"])
        if "solution_hash" in result:
            _require(result["solution_hash"] == _published_hash(cp, result["plan"]))
        key = objective_key(cp["objectives"], report["objective_values"])
        vector = result.get("objective_vector", [])
        _require(len(vector) == len(cp["objectives"]))
        for i, o in enumerate(cp["objectives"]):
            _require(vector[i].get("key") == o and integer(vector[i].get("value")) and vector[i]["value"] == report["objective_values"][o])
    _check_work(deadline, is_cancelled)
    proof_started = time.monotonic()
    if timings is not None:
        timings["physical_s"] = round(proof_started - physical_started, 6)
    proof = result.get("certification")
    # Empty proof envelopes must never bypass independent replay.
    _require((key is not None) == (status in ("GLOBAL_OPTIMAL", "FEASIBLE_NOT_PROVEN")))
    if status in ("GLOBAL_OPTIMAL", "PROVEN_INFEASIBLE") or key is not None:
        _require(proof is not None)
    if proof is None:
        validate_snapshot(cp)
    if proof is not None:
        _require(isinstance(proof, dict) and proof.get("version") in ("lo-certifier/1.0", VERSION))
        _require(isinstance(proof.get("certificates"), list) and 1 <= len(proof["certificates"]) <= 16)
        assessment = evaluate_certificates(cp, proof["certificates"], key, deadline, is_cancelled, accepted=accepted)
        if "unconditional_bounds" in proof:
            bounds = proof["unconditional_bounds"]
            _require(isinstance(bounds, dict) and all(integer(v) for v in bounds.values()))
            _require(bounds == assessment["unconditional_bounds"])
        if "primary_lower" in proof:
            lower = proof["primary_lower"]
            _require((lower is None or integer(lower)) and lower == assessment["primary_lower"])
        reported = proof.get("conditional_bounds", [])
        _require(isinstance(reported, list) and all(isinstance(r, dict) and integer(r.get("lower"))
                 and isinstance(r.get("prefix"), list) and all(integer(v) for v in r["prefix"]) for r in reported))
        _require(reported == assessment.get("conditional_bounds", []))
        _require(integer(proof.get("levels_proven")) and proof["levels_proven"] == assessment["levels_proven"])
        guarantee = "independent_infeasibility" if assessment["infeasible"] else "independent_global" if key is not None and assessment["levels_proven"] == len(cp["objectives"]) else "independent_prefix" if assessment["levels_proven"] else "unproven"
        _require(proof.get("guarantee") == guarantee)
        # A legacy envelope can omit provenance. Never accept a contradictory
        # duplicate of a fact or method derived by the independent reader.
        methods = assessment.get("level_methods", [assessment["method"]] * assessment["levels_proven"])
        if "infeasible" in proof:
            _require(proof["infeasible"] is assessment["infeasible"])
        if "method" in proof:
            _require(proof["method"] == assessment["method"])
        if "level_methods" in proof:
            _require(proof["level_methods"] == methods)
        if "proof_basis" in result:
            _require(result["proof_basis"] == (assessment["method"] or guarantee))
        if key is not None:
            _require(all(type(v.get("proven")) is bool and v["proven"] == (i < assessment["levels_proven"]) for i, v in enumerate(result["objective_vector"])))
            _require(len(proof.get("level_records", [])) == assessment["levels_proven"])
            for i, record in enumerate(proof["level_records"]):
                _require(record["objective"] == cp["objectives"][i] and integer(record["normalized_value"]) and record["normalized_value"] == key[i])
                _require(record["conditioned_on"] == [{"objective": o, "normalized_value": key[j]} for j, o in enumerate(cp["objectives"][:i])])
                _require(all(integer(item["normalized_value"]) for item in record["conditioned_on"]))
                if "method" in record or "level_methods" in assessment:
                    _require(record.get("method") == methods[i])
            _require(all(integer((result.get("kpis") or {}).get(o)) and result["kpis"][o] == report["objective_values"][o] for o in OBJECTIVES))
            if result.get("bounds"):
                _require(integer(result["bounds"]["lower"]) and integer(result["bounds"]["upper"]))
                _require(result["bounds"]["lower"] == assessment["primary_lower"] and result["bounds"]["upper"] == key[0] and result["bounds"]["objective"] == cp["objectives"][0])
            if "certified_bounds" in result:
                published_bounds = result["certified_bounds"]
                _require(isinstance(published_bounds, dict) and all(integer(v) for v in published_bounds.values()))
                _require(published_bounds == {k: v for k, v in assessment["unconditional_bounds"].items() if k in cp["objectives"]})
            # Current publication computes the gap from the normalized bounds.
            # Never trust a caller's rounded or substituted claim of zero gap.
            if proof["version"] == VERSION and result.get("bounds") and "gap" in result["bounds"]:
                lower, upper = result["bounds"]["lower"], result["bounds"]["upper"]
                expected_gap = 0.0 if upper == lower else (upper - lower) / abs(upper) if upper else None
                gap = result["bounds"]["gap"]
                _require((gap is None and expected_gap is None) or
                         (type(gap) in (int, float) and expected_gap is not None and gap == expected_gap))
        if status == "GLOBAL_OPTIMAL":
            _require(key is not None and assessment["levels_proven"] == len(cp["objectives"]) and not assessment["infeasible"])
        if status == "PROVEN_INFEASIBLE":
            _require(key is None and assessment["infeasible"])
    _check_work(deadline, is_cancelled)
    if timings is not None:
        timings["certificate_s"] = round(time.monotonic() - proof_started, 6)
    return True


def set_primal_proof(cp, result, values, proof):
    """Rebuild every dependent product field from the verified primal and proof."""
    from .canonical import objective_key

    key = objective_key(cp["objectives"], values)
    levels = proof["levels_proven"]
    result["status"] = "GLOBAL_OPTIMAL" if levels == len(key) else "FEASIBLE_NOT_PROVEN"
    result["certification"] = proof
    result["proof_basis"] = proof.get("method") or proof["guarantee"]
    result["objective_vector"] = [{"key": o, "value": values[o], "proven": i < levels}
                                  for i, o in enumerate(cp["objectives"])]
    result["certified_bounds"] = {o: v for o, v in proof["unconditional_bounds"].items() if o in cp["objectives"]}
    result.pop("bounds", None)
    lower = proof["primary_lower"]
    if lower is not None:
        upper = key[0]
        result["bounds"] = {"objective": cp["objectives"][0], "upper": upper, "lower": lower,
                            "normalization": "minimization_key",
                            "gap": 0.0 if upper == lower else (upper - lower) / abs(upper) if upper else None}
    prefix = "Independently proven objective prefix:"
    result["limitations"] = [s for s in result.get("limitations", []) if not s.startswith(prefix)]
    if levels < len(key):
        result["limitations"].append(f"{prefix} {levels}/{len(key)}; solver OPTIMAL is a separate, trusted-model report")


def verify_live_result(cp, result, *, deadline, reserve_s, is_cancelled, timings):
    """Check normally, or rebuild a consistent receipt after optional interruption."""
    from .canonical import objective_key
    from .verifier import verify_plan

    started = time.monotonic()
    accepted = []
    soft = deadline - reserve_s if result.get("plan") is not None else deadline
    try:
        return verify_result(cp, result, timings=timings, deadline=soft, is_cancelled=is_cancelled, accepted=accepted)
    except ValidationInterrupted as exc:
        if exc.outcome == "CANCELLED" or result.get("plan") is None:
            raise
        reason = exc.outcome
    _check_work(deadline, is_cancelled)
    physical = verify_plan(cp, result["plan"])
    _require(physical["valid"])
    values = physical["objective_values"]
    key = objective_key(cp["objectives"], values)
    initial = initial_proof(cp, deadline=deadline, is_cancelled=is_cancelled)
    first = initial["certificates"][0]
    if not any(c == first for c, _ in accepted):
        accepted.insert(0, (first, first.get("bounds")))
    _require(len(accepted) <= 16)
    proof = {**initial, "certificates": [c for c, _ in accepted]}
    previous_rejections = result["certification"].get("rejected_evidence", [])
    _finish_proof(cp, proof, key, _assess_checked(cp, accepted, key),
                  [*previous_rejections, "optional_replay_" + reason.lower()])
    result["verification"] = physical
    result["kpis"].update(values)
    set_primal_proof(cp, result, values, proof)
    timings["interrupted_replay_s"] = round(time.monotonic() - started, 6)
    timings["optional_replay_outcome"] = reason
    return verify_result(cp, result, timings=timings, deadline=deadline, is_cancelled=is_cancelled)
