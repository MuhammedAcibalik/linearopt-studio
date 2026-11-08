"""LinearOpt Exact Engine — proprietary, dependency-free 1D solver.

Components: multiplicity-aware constructive heuristic (incumbent), lexicographic depth-first
branch-and-bound over bar patterns with valid relaxation bounds and dominance memoization.
Supported subset documented in docs/PROPRIETARY_SOLVER_DESIGN.md.
"""
import sys
import time
from collections import Counter
from fractions import Fraction
from math import ceil
from functools import lru_cache

from . import physical
from .canonical import objective_key

ENGINE_VERSION = "lo-exact/0.2.0"
SUPPORTED_OBJECTIVES = {"stock_count", "material_cost", "total_stock_length", "scrap_length", "distinct_patterns"}
SUPPORTED_CONSTRAINTS = {"max_pieces_per_pattern"}
ADDITIVE = {"stock_count", "material_cost", "total_stock_length", "scrap_length"}
MEMO_LIMIT = 150_000  # bounded dominance memo keeps the engine inside its memory budget


class _Timeout(Exception):
    pass


def _maxp(cp):
    return cp["constraints"].get("max_pieces_per_pattern") or 10**18


def _fill(cp, s_idx, R, first):
    """Greedy first-fit-decreasing fill of one bar of stock s, forcing part `first`."""
    parts, s = cp["parts"], cp["stocks"][s_idx]
    cap, n, maxp = s["C"], 0, _maxp(cp)
    counts = [0] * len(parts)
    order = [first] + [i for i in range(len(parts)) if i != first]
    for i in order:
        if R[i] <= 0 or parts[i]["material"] != s["material"]:
            continue
        c = min(R[i], cap // parts[i]["w"], maxp - n)
        if c > 0:
            counts[i] = c
            cap -= c * parts[i]["w"]
            n += c
    return tuple(counts) if counts[first] > 0 else None


def construct(cp, deadline=None):
    """Multiplicity-aware constructive heuristic: repeats each chosen pattern as often as demand allows."""
    parts, stocks = cp["parts"], cp["stocks"]
    R = [p["d"] for p in parts]
    avail = [s["avail"] for s in stocks]
    plan = Counter()
    while any(R):
        if deadline and time.monotonic() > deadline:
            return None
        first = max((i for i in range(len(parts)) if R[i] > 0), key=lambda i: parts[i]["l"])
        best = None
        for s_idx, s in enumerate(stocks):
            if (avail[s_idx] is not None and avail[s_idx] <= 0) or s["material"] != parts[first]["material"]:
                continue
            if parts[first]["w"] > s["C"]:
                continue
            counts = _fill(cp, s_idx, R, first)
            if counts is None:
                continue
            covered = sum(parts[i]["w"] * c for i, c in enumerate(counts))
            score = (Fraction(covered, s["C"]), -s["cost"], -s_idx)
            if best is None or score > best[0]:
                best = (score, s_idx, counts)
        if best is None:
            return None
        _, s_idx, counts = best
        reps = min(R[i] // c for i, c in enumerate(counts) if c)
        if avail[s_idx] is not None:
            reps = min(reps, avail[s_idx])
            avail[s_idx] -= reps
        for i, c in enumerate(counts):
            R[i] -= c * reps
        plan[(s_idx, counts)] += reps
    return [(s, c, r) for (s, c), r in plan.items()]


def _lower_bounds(cp, R, objectives):
    """Valid relaxation lower bounds of the remaining additive objectives for remaining demand R."""
    parts, stocks = cp["parts"], cp["stocks"]
    weight = Counter()
    for i, q in enumerate(R):
        if q:
            weight[parts[i]["material"]] += parts[i]["w"] * q
    out = {}
    for o in objectives:
        if o == "stock_count":
            v = 0
            for m, wt in weight.items():
                cmax = max((s["C"] for s in stocks if s["material"] == m and s["avail"] != 0), default=None)
                if cmax is None:
                    return None
                v += ceil(Fraction(wt, cmax))
            out[o] = v
        elif o in ("material_cost", "total_stock_length"):
            f = "cost" if o == "material_cost" else "L"
            v = Fraction(0)
            for m, wt in weight.items():
                ratio = min((Fraction(s[f], s["C"]) for s in stocks if s["material"] == m and s["avail"] != 0), default=None)
                if ratio is None:
                    return None
                v += wt * ratio
            out[o] = ceil(v)
        else:
            out[o] = 0
    return out


def _patterns_with(cp, first, R, avail, deadline=None):
    """Lazily yields every feasible bar pattern containing `first` (greedy-fullest first), bounded by demand."""
    parts, stocks = cp["parts"], cp["stocks"]
    maxp = _maxp(cp)
    for s_idx, s in enumerate(stocks):
        if (avail[s_idx] is not None and avail[s_idx] <= 0) or s["material"] != parts[first]["material"]:
            continue
        if parts[first]["w"] > s["C"]:
            continue
        comp = [i for i in range(len(parts)) if R[i] > 0 and parts[i]["material"] == s["material"]
                and parts[i]["w"] <= s["C"] and i != first]
        counts = [0] * len(parts)

        def rec(j, cap, n):
            if deadline is not None and time.monotonic() >= deadline:
                raise _Timeout()
            if j == len(comp):
                yield s_idx, tuple(counts)
                return
            i = comp[j]
            mx = min(R[i], cap // parts[i]["w"], maxp - n)
            for c in range(mx, -1, -1):
                counts[i] = c
                yield from rec(j + 1, cap - c * parts[i]["w"], n + c)
            counts[i] = 0

        top = min(R[first], s["C"] // parts[first]["w"], maxp)
        for c0 in range(top, 0, -1):
            counts[first] = c0
            yield from rec(0, s["C"] - c0 * parts[first]["w"], c0)
        counts[first] = 0


def solve(cp, time_limit, incumbent=None):
    objectives = cp["objectives"]
    unsupported = [o for o in objectives if o not in SUPPORTED_OBJECTIVES]
    if unsupported or set(cp["constraints"]) - SUPPORTED_CONSTRAINTS:
        return {"status": "incompatible", "reason": f"objectives not supported: {unsupported}"}
    sys.setrecursionlimit(1_000_000)
    t0 = time.monotonic()
    deadline = t0 + time_limit
    parts, stocks = cp["parts"], cp["stocks"]
    use_memo = "distinct_patterns" not in objectives
    additive = [o for o in objectives if o in ADDITIVE]

    best = {"plan": None, "key": None}
    for cand in [incumbent, construct(cp, deadline)]:
        if cand:
            key = objective_key(objectives, physical.objective_values(cp, cand))
            if best["key"] is None or key < best["key"]:
                best = {"plan": cand, "key": key}
    first_feasible = time.monotonic() - t0 if best["plan"] else None

    R0 = [p["d"] for p in parts]
    root = _lower_bounds(cp, R0, additive)
    if root is None:
        return {"status": "infeasible", "basis": "a demanded material has no usable stock", "nodes": 0}
    root_key = tuple(root.get(o, 0) for o in objectives)
    stats = {"nodes": 0}
    memo = {}
    limited = [i for i, s in enumerate(stocks) if s["avail"] is not None]

    # Immutable material structure and rational ratios are compiled once. The
    # cache is local and bounded; residual demand and availability stay exact.
    materials = []
    for material in sorted({p["material"] for p in parts}):
        ids = tuple(i for i, p in enumerate(parts) if p["material"] == material)
        ss = tuple(j for j, s in enumerate(stocks) if s["material"] == material and s["avail"] != 0)
        cap = max((stocks[j]["C"] for j in ss), default=1)
        ratios = {o: min((Fraction(stocks[j]["cost" if o == "material_cost" else "L"], stocks[j]["C"]) for j in ss), default=Fraction(0))
                  for o in additive if o in ("material_cost", "total_stock_length")}
        # If w_i > C/(k+1), a bar contains at most k such pieces. Taking the
        # maximum of these cardinality bounds and the volume bound is safe.
        groups = [(k, tuple(i for i in ids if parts[i]["w"] * (k + 1) > cap)) for k in range(1, 9)]
        materials.append((ids, ss, cap, ratios, groups))

    @lru_cache(maxsize=8192)
    def remaining_bound(R):
        result = {o: 0 for o in additive}
        for ids, _, cap, ratios, groups in materials:
            weight = sum(parts[i]["w"] * R[i] for i in ids)
            if "stock_count" in result:
                n = (weight + cap - 1) // cap
                for k, group in groups:
                    n = max(n, (sum(R[i] for i in group) + k - 1) // k)
                maxp = cp["constraints"].get("max_pieces_per_pattern")
                if maxp:
                    n = max(n, (sum(R[i] for i in ids) + maxp - 1) // maxp)
                result["stock_count"] += n
            for o, ratio in ratios.items():
                result[o] += (weight * ratio.numerator + ratio.denominator - 1) // ratio.denominator
        return tuple(result[o] for o in additive)

    @lru_cache(maxsize=4096)
    def coefficients(s_idx, counts):
        values = physical.additive_coeffs(cp, s_idx, counts)
        return tuple(values[o] for o in additive)

    def bound_key(acc, R, distinct):
        lb = dict(zip(additive, remaining_bound(tuple(R))))
        return tuple(distinct if o == "distinct_patterns" else acc[o] + lb[o] for o in objectives)

    def dfs(R, avail, acc, used):
        stats["nodes"] += 1
        if stats["nodes"] % 64 == 0 and time.monotonic() > deadline:
            raise _Timeout()
        if not any(R):
            vals = dict(acc)
            vals["distinct_patterns"] = len(used)
            key = tuple(vals[o] for o in objectives)
            if best["key"] is None or key < best["key"]:
                best["plan"] = [(s, c, r) for (s, c), r in used.items()]
                best["key"] = key
            return
        # Remaining finite stock capacity is a necessary condition, never a
        # packing sufficiency claim. Infinite stock leaves the test vacuous.
        for ids, ss, _, _, _ in materials:
            if all(avail[j] is not None for j in ss) and sum(parts[i]["w"] * R[i] for i in ids) > sum(stocks[j]["C"] * avail[j] for j in ss):
                return
        bk = bound_key(acc, R, len(used))
        if bk is None or (best["key"] is not None and bk >= best["key"]):
            return
        if use_memo:
            state = (tuple(R), tuple(avail[i] for i in limited))
            accv = tuple(acc[o] for o in additive)
            prev = memo.get(state)
            if prev is not None and accv >= prev:
                return
            if len(memo) < MEMO_LIMIT:
                memo[state] = accv
        first = max((i for i in range(len(parts)) if R[i] > 0), key=lambda i: parts[i]["l"])
        for s_idx, counts in _patterns_with(cp, first, list(R), list(avail), deadline):
            coef = dict(zip(additive, coefficients(s_idx, counts)))
            for i, c in enumerate(counts):
                R[i] -= c
            if avail[s_idx] is not None:
                avail[s_idx] -= 1
            for o in additive:
                acc[o] += coef[o]
            used[(s_idx, counts)] += 1
            dfs(R, avail, acc, used)
            used[(s_idx, counts)] -= 1
            if not used[(s_idx, counts)]:
                del used[(s_idx, counts)]
            for o in additive:
                acc[o] -= coef[o]
            if avail[s_idx] is not None:
                avail[s_idx] += 1
            for i, c in enumerate(counts):
                R[i] += c

    complete = True
    if best["key"] is None or best["key"] > root_key:
        try:
            dfs(list(R0), [s["avail"] for s in stocks], {o: 0 for o in additive}, Counter())
        except _Timeout:
            complete = False
    duration = time.monotonic() - t0
    base = {"nodes": stats["nodes"], "duration_s": round(duration, 4), "first_feasible_s": first_feasible,
            "lower_bound": list(root_key), "engine": ENGINE_VERSION}
    if best["plan"] is None:
        if complete:
            return {**base, "status": "infeasible", "basis": "exhaustive branch-and-bound found no feasible plan"}
        return {**base, "status": "unknown"}
    levels = len(objectives) if complete else _levels_by_bound(best["key"], root_key)
    status = "optimal" if complete else "feasible"
    basis = ("incumbent equals certified relaxation lower bound" if best["key"] == root_key
             else "exhaustive branch-and-bound with valid bounds and dominance pruning") if complete else None
    return {**base, "status": status, "plan": best["plan"], "levels_proven": levels, "basis": basis}


def _levels_by_bound(key, lb):
    n = 0
    for a, b in zip(key, lb):
        if a != b:
            break
        n += 1
    return n
