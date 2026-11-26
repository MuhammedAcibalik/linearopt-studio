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
from math import ceil
import time

VERSION = "lo-certifier/1.1"
OBJECTIVES = ("stock_count", "material_cost", "total_stock_length", "scrap_length", "distinct_patterns", "reusable_remnant")
MAX_PARTS = 6
MAX_PIECES = 12
MAX_PATTERNS = 512
MAX_STATES = 5000
MAX_CERT_BYTES = 1024 * 1024
PRICING_NODES = 4096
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
CHECKED_BOUND_CACHE = 32


class Uncertified(Exception):
    pass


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


def _patterns(cp, deadline):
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
            if time.monotonic() > deadline:
                raise Uncertified("certificate_time_limit")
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


def enumerated_certificate(cp, deadline=None):
    """Untrusted certificate construction. Only check_certificate grants authority."""
    if len(cp["parts"]) > MAX_PARTS or sum(p["d"] for p in cp["parts"]) > MAX_PIECES:
        raise Uncertified("certificate_instance_limit")
    deadline = deadline or time.monotonic() + 0.75
    patterns = _patterns(cp, deadline)
    table = {}

    def visit(state):
        if state in table:
            return table[state]
        if len(table) >= MAX_STATES or time.monotonic() > deadline:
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
        raise Uncertified("conditional_cancelled")
    if time.monotonic() >= deadline:
        raise Uncertified("conditional_time_limit")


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


def _purchase_target(cp, objective):
    if objective in PURCHASE_OBJECTIVES:
        return objective, 0
    if objective == "scrap_length" and cp["rules"]["rmin"] == 0:
        return "total_stock_length", sum(p["l"] * p["d"] for p in cp["parts"])
    return None, 0


def check_certificate(cp, certificate, deadline=None, is_cancelled=None):
    """Reject missing branches, forged potentials, fixations, hashes and infeasibility.

    A potential <= edge_cost + child_potential for ALL legal choices is a lower
    bound on every completion. Strictly decreasing demand makes this induction
    finite. A root None is accepted only if all completions are impossible.
    """
    validate_snapshot(cp)
    deadline = deadline or time.monotonic() + 0.75
    try:
        _require(certificate["canonical_hash"] == cp["hash"])
        kind = certificate["format"]
        if kind == "necessary/v1":
            _require(certificate == necessary_infeasibility(cp) and certificate is not None)
            return None
        if kind in ("relaxation/v1", "relaxation/v2"):
            _require(isinstance(certificate["bounds"], dict) and all(integer(v) for v in certificate["bounds"].values()))
            _require(certificate["bounds"] == (_legacy_relaxation_bounds(cp) if kind == "relaxation/v1" else relaxation_bounds(cp)))
            return certificate["bounds"]
        if kind == "stock-prefix/v1":
            prefix, objective, value = certificate["prefix"], certificate["objective"], certificate["value"]
            _require(isinstance(prefix, list) and 1 <= len(prefix) < len(cp["objectives"]))
            _require(cp["objectives"][0] == "stock_count" and objective == cp["objectives"][len(prefix)]
                     and objective in CONDITIONAL_OBJECTIVES)
            _require(all(integer(v) and v.bit_length() <= 128 for v in prefix)
                     and 1 <= prefix[0] <= sum(p["d"] for p in cp["parts"]))
            lower = _stock_prefix_lower(cp, prefix, objective, lambda: _check_work(deadline, is_cancelled))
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

            def checkpoint():
                _check_work(deadline, is_cancelled)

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
            if cache_key in _checked_farley:
                value = _checked_farley[cache_key]
                _checked_farley.move_to_end(cache_key)
            elif kind == "farley/v4":
                value = bounds.certify_integer(cp, objective, profits, separated)
            else:
                value = bounds.certify(cp, objective, profits, node_limit=PRICING_NODES,
                                       dynamic=kind != "farley/v1", separated=separated)
            _require(value is not None and integer(certificate["value"]) and value == certificate["value"])
            _checked_farley[cache_key] = value
            if len(_checked_farley) > CHECKED_BOUND_CACHE:
                _checked_farley.popitem(last=False)
            return value
        _require(kind == "bellman/v1" and certificate["objectives"] == cp["objectives"])
        _require(len(cp["parts"]) <= MAX_PARTS and sum(p["d"] for p in cp["parts"]) <= MAX_PIECES)
        _require(len(certificate["states"]) <= MAX_STATES and len(json.dumps(certificate)) <= MAX_CERT_BYTES)
        patterns = _patterns(cp, deadline)
        _require(integer(certificate["pattern_count"]) and certificate["pattern_count"] == len(patterns))
        _require(certificate["root_value"] is None or (len(certificate["root_value"]) == len(cp["objectives"]) and all(integer(v) for v in certificate["root_value"])))
        table = {}
        for r, a, mask, v in certificate["states"]:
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
            if time.monotonic() > deadline:
                raise Uncertified("certificate_check_time_limit")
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
        return table[root]
    except (AssertionError, KeyError, TypeError, ValueError, OverflowError, IndexError):
        raise Uncertified("invalid_certificate") from None


def initial_proof(cp, *, timings=None):
    started = time.monotonic()
    validate_snapshot(cp)
    if timings is not None:
        timings["canonical_validation_s"] = round(time.monotonic() - started, 6)
    necessary = necessary_infeasibility(cp)
    if necessary:
        check_certificate(cp, necessary)
        return {"version": VERSION, "guarantee": "independent_infeasibility", "certificates": [necessary], "levels_proven": 0}
    certificate = {"format": "relaxation/v2", "canonical_hash": cp["hash"], "bounds": relaxation_bounds(cp)}
    check_certificate(cp, certificate)
    return {"version": VERSION, "guarantee": "unproven", "certificates": [certificate], "levels_proven": 0}


def evaluate_certificates(cp, certificates, key=None, deadline=None, is_cancelled=None):
    """Reconstruct authority from checked evidence; never consume levels_proven."""
    validate_snapshot(cp)
    _require(isinstance(certificates, list) and 1 <= len(certificates) <= 16)
    lower, vectors, impossible, conditional = {}, [], False, {}
    for certificate in certificates:
        value = check_certificate(cp, certificate, deadline, is_cancelled)
        kind = certificate["format"]
        if kind == "necessary/v1" or (kind == "bellman/v1" and value is None):
            impossible = True
        elif kind == "bellman/v1":
            vectors.append(tuple(value))
        elif kind in ("relaxation/v1", "relaxation/v2"):
            for o, v in value.items():
                lower[o] = max(lower.get(o, v), v)
        elif kind in FARLEY_FORMATS:
            o = certificate["objective"]
            lower[o] = max(lower.get(o, value), value)
            if o == "total_stock_length" and cp["rules"]["rmin"] == 0:
                v = value - sum(p["l"] * p["d"] for p in cp["parts"])
                lower["scrap_length"] = max(lower.get("scrap_length", v), v)
        elif kind in ("stock-prefix/v1", "purchase-prefix/v1"):
            prefix = certificate["prefix"]
            i = len(prefix)
            _require(key is not None and prefix == list(key[:i]))
            if i not in conditional or value > conditional[i][0]:
                method = "fixed_stock_count_relaxation" if kind == "stock-prefix/v1" else "fixed_purchase_objective_relaxation"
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
            value = _stock_prefix_lower(cp, prefix, objective, lambda: _check_work(deadline, is_cancelled))
            previous = assessment["unconditional_bounds"].get(objective)
            if value is None or (previous is not None and value <= previous):
                break
            candidate = {"format": "stock-prefix/v1", "canonical_hash": cp["hash"],
                         "prefix": prefix, "objective": objective, "value": value}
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
        _check_work(deadline, is_cancelled)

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


def _finish_proof(cp, proof, key, assessment, rejected):
    proof.update(assessment, rejected_evidence=rejected)
    proof["guarantee"] = "independent_infeasibility" if assessment["infeasible"] else "independent_global" if key is not None and assessment["levels_proven"] == len(cp["objectives"]) else "independent_prefix" if assessment["levels_proven"] else "unproven"
    methods = assessment.get("level_methods", [assessment["method"]] * assessment["levels_proven"])
    proof["level_records"] = [{"objective": o, "normalized_value": key[i], "method": methods[i],
                               "conditioned_on": [{"objective": p, "normalized_value": key[j]} for j, p in enumerate(cp["objectives"][:i])]}
                              for i, o in enumerate(cp["objectives"][:assessment["levels_proven"]])] if key is not None else []
    return proof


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
            and os.environ.get("LINEAROPT_FARLEY_V4_WRITE") != "false")


def _farley_candidate(cp, objective, profits, separated, integer_pricing, checkpoint=lambda: None):
    from . import bounds
    if integer_pricing:
        value = bounds.certify_integer(cp, objective, profits, separated, checkpoint)
        certificate = {"format": "farley/v4", "separated": separated}
    else:
        value = bounds.certify(cp, objective, profits, node_limit=PRICING_NODES, separated=separated)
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
        old = certificates[0]["bounds"]["stock_count"]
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


def certify(cp, key=None, duals=None, enumerate_small=True, is_cancelled=None, *, timings=None):
    proof = initial_proof(cp)
    certificates = proof["certificates"]
    rejected = []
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
        interrupted = False

        def add_farley(objective, profits, stricter_than=None):
            nonlocal interrupted
            if interrupted or len(certificates) >= 15:
                return True
            try:
                certificate = _farley_candidate(cp, objective, profits, separated and objective == primary,
                                                integer_pricing, lambda: _check_work(pricing_deadline, is_cancelled))
            except Uncertified:
                interrupted = True
                rejected.append("integer_pricing_interrupted")
                return True
            if certificate is None:
                return False
            # Keep one slot for the independently enumerated certificate.
            if stricter_than is None or certificate["value"] > stricter_than:
                certificates.append(certificate)
            return True

        for objective in sorted(needed):
            add_farley(objective, [p["w"] for p in cp["parts"]])
        if separated and primary in ("stock_count", "material_cost"):
            for profits in _stock_count_profits(cp):
                old = max([certificates[0]["bounds"][primary]] +
                          [c["value"] for c in certificates if c.get("objective") == primary])
                add_farley(primary, profits, stricter_than=old)
        for ys in list((duals or {}).values())[:4]:
            if not isinstance(ys, dict):
                rejected.append("invalid_dual_mapping")
                continue
            for objective, y in list(ys.items())[:3]:
                try:
                    if objective not in needed:
                        continue
                    minimum = None
                    if objective == primary == "material_cost" and separated:
                        minimum = max([certificates[0]["bounds"][objective]] +
                                      [c["value"] for c in certificates if c.get("objective") == objective])
                    if not add_farley(objective, bounds.scaled(y), stricter_than=minimum):
                        raise ValueError()
                except (ValueError, TypeError, OverflowError):
                    rejected.append("invalid_or_vacuous_dual")
        if timings is not None:
            timings["pricing_s"] = round(time.monotonic() - pricing_started, 6)
        if enumerate_small:
            try:
                certificate = enumerated_certificate(cp)
                check_certificate(cp, certificate)
                certificates.append(certificate)
            except Uncertified as exc:
                rejected.append(str(exc))
    assessment = evaluate_certificates(cp, certificates, key)
    extend = _extend_purchase_prefix if cp["objectives"][0] in PURCHASE_PREFIXES else _extend_stock_prefix
    assessment, error = extend(cp, certificates, key, assessment, time.monotonic() + CONDITIONAL_SECONDS, is_cancelled)
    if error:
        rejected.append(error)
    return _finish_proof(cp, proof, key, assessment, rejected)


def verify_result(cp, result, *, timings=None):
    """Second boundary before storage: recheck primal AND the published guarantee."""
    from .verifier import verify_plan
    from .canonical import objective_key
    status = result.get("status")
    _require(status in ("GLOBAL_OPTIMAL", "FEASIBLE_NOT_PROVEN", "PROVEN_INFEASIBLE", "UNKNOWN", "FAILED", "CANCELLED"))
    key = None
    physical_started = time.monotonic()
    if result.get("plan") is not None:
        report = verify_plan(cp, result["plan"])
        _require(report["valid"])
        key = objective_key(cp["objectives"], report["objective_values"])
        vector = result.get("objective_vector", [])
        _require(len(vector) == len(cp["objectives"]))
        for i, o in enumerate(cp["objectives"]):
            _require(vector[i].get("key") == o and integer(vector[i].get("value")) and vector[i]["value"] == report["objective_values"][o])
    proof_started = time.monotonic()
    if timings is not None:
        timings["physical_s"] = round(proof_started - physical_started, 6)
    proof = result.get("certification")
    if status == "FEASIBLE_NOT_PROVEN":
        _require(key is not None)
    if status in ("GLOBAL_OPTIMAL", "PROVEN_INFEASIBLE") or key is not None:
        _require(isinstance(proof, dict))
    if proof:
        assessment = evaluate_certificates(cp, proof["certificates"], key)
        reported = proof.get("conditional_bounds", [])
        _require(isinstance(reported, list) and all(isinstance(r, dict) and integer(r.get("lower"))
                 and isinstance(r.get("prefix"), list) and all(integer(v) for v in r["prefix"]) for r in reported))
        _require(reported == assessment.get("conditional_bounds", []))
        _require(integer(proof.get("levels_proven")) and proof["levels_proven"] == assessment["levels_proven"])
        guarantee = "independent_infeasibility" if assessment["infeasible"] else "independent_global" if key is not None and assessment["levels_proven"] == len(cp["objectives"]) else "independent_prefix" if assessment["levels_proven"] else "unproven"
        _require(proof.get("guarantee") == guarantee)
        if key is not None:
            _require(all(type(v.get("proven")) is bool and v["proven"] == (i < assessment["levels_proven"]) for i, v in enumerate(result["objective_vector"])))
            _require(len(proof.get("level_records", [])) == assessment["levels_proven"])
            for i, record in enumerate(proof["level_records"]):
                _require(record["objective"] == cp["objectives"][i] and integer(record["normalized_value"]) and record["normalized_value"] == key[i])
                _require(record["conditioned_on"] == [{"objective": o, "normalized_value": key[j]} for j, o in enumerate(cp["objectives"][:i])])
                if "level_methods" in assessment:
                    _require(record["method"] == assessment["level_methods"][i])
            _require(all(integer((result.get("kpis") or {}).get(o)) and result["kpis"][o] == report["objective_values"][o] for o in OBJECTIVES))
            if result.get("bounds"):
                _require(integer(result["bounds"]["lower"]) and integer(result["bounds"]["upper"]))
                _require(result["bounds"]["lower"] == assessment["primary_lower"] and result["bounds"]["upper"] == key[0] and result["bounds"]["objective"] == cp["objectives"][0])
            if "certified_bounds" in result:
                _require(result["certified_bounds"] == {k: v for k, v in assessment["unconditional_bounds"].items() if k in cp["objectives"]})
        if status == "GLOBAL_OPTIMAL":
            _require(key is not None and assessment["levels_proven"] == len(cp["objectives"]) and not assessment["infeasible"])
        if status == "PROVEN_INFEASIBLE":
            _require(key is None and assessment["infeasible"])
    if timings is not None:
        timings["certificate_s"] = round(time.monotonic() - proof_started, 6)
    return True
