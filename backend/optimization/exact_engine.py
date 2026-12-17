"""LinearOpt Exact Engine — proprietary, dependency-free 1D solver.

Components: multiplicity-aware constructive heuristic (incumbent), lexicographic depth-first
branch-and-bound over bar patterns with valid relaxation bounds and dominance memoization.
Supported subset documented in docs/PROPRIETARY_SOLVER_DESIGN.md.
"""
import time
from collections import Counter
from fractions import Fraction
from math import ceil
from functools import lru_cache

from . import physical
from .canonical import objective_key

ENGINE_VERSION = "lo-exact/0.3.0"
SUPPORTED_OBJECTIVES = {"stock_count", "material_cost", "total_stock_length", "scrap_length", "distinct_patterns"}
SUPPORTED_CONSTRAINTS = {"max_pieces_per_pattern"}
ADDITIVE = {"stock_count", "material_cost", "total_stock_length", "scrap_length"}
MIB = 1024 * 1024
STACK_STATE_BYTES = 96 * MIB
MEMO_BYTES = 32 * MIB
BOUND_CACHE_BYTES = 16 * MIB
COEFFICIENT_CACHE_BYTES = 16 * MIB
MEMO_LIMIT = 150_000


class _SearchStop(Exception):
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
            if deadline is not None and time.monotonic() >= deadline:
                return None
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


def _patterns_with(cp, first, remaining, avail, compatible, deadline):
    """Every pattern containing first, in descending count order.

    A cursor retains only positive choices. The caller restores demand and
    stock availability before resuming this cursor after a child branch.
    """
    parts = cp["parts"]
    maxp = _maxp(cp)
    first_width = parts[first]["w"]
    for s_idx, stock in enumerate(cp["stocks"]):
        capacity = stock["C"]
        if (avail[s_idx] is not None and avail[s_idx] <= 0) or stock["material"] != parts[first]["material"]:
            continue
        indices = compatible[s_idx]
        top = min(remaining[first], capacity // first_width, maxp)
        for forced in range(top, 0, -1):
            free, slots = capacity - forced * first_width, maxp - forced
            trail = []
            cursor = 0
            while True:
                if time.monotonic() >= deadline:
                    raise _SearchStop("search_time_limit")
                while cursor < len(indices) and free and slots:
                    i = indices[cursor]
                    if i != first:
                        width = parts[i]["w"]
                        count = min(remaining[i], free // width, slots)
                        if count:
                            trail.append((cursor, count, free, slots))
                            free -= count * width
                            slots -= count
                    cursor += 1
                # first is always chosen as the first residual part in canonical
                # order for this material. The sparse key must also be stable
                # for a different forced part on another path.
                yield s_idx, tuple(sorted([(first, forced)] + [(indices[pos], count) for pos, count, _, _ in trail]))
                if not trail:
                    break
                pos, count, free, slots = trail.pop()
                count -= 1
                if count:
                    trail.append((pos, count, free, slots))
                    free -= count * parts[indices[pos]]["w"]
                    slots -= count
                cursor = pos + 1


def solve(cp, time_limit, incumbent=None, *, skip_unreachable_leaves=False):
    objectives = cp["objectives"]
    unsupported = [o for o in objectives if o not in SUPPORTED_OBJECTIVES]
    if unsupported or set(cp["constraints"]) - SUPPORTED_CONSTRAINTS:
        return {"status": "incompatible", "reason": f"objectives not supported: {unsupported}"}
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
    stats = {"nodes": 0, "max_search_depth": 0, "patterns_generated": 0, "pattern_generation_s": 0.0}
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

    compatible = [
        tuple(i for i, part in enumerate(parts) if part["material"] == stock["material"] and part["w"] <= stock["C"])
        for stock in stocks
    ]
    pattern_width = max((min(len(indices), _maxp(cp), stock["C"] // min(parts[i]["w"] for i in indices))
                         for stock, indices in zip(stocks, compatible) if indices), default=0)
    # Conservative accounting for CPython frame/cursor objects, sparse trail
    # and undo entries. This is a search admission bound, not a measured RSS cap.
    # RLIMIT_AS remains the enforced process boundary independently of estimates.
    depth_limit = STACK_STATE_BYTES // (4096 + 256 * pattern_width)
    demand_key_bytes = 256 + 40 * (len(parts) + len(limited))
    memo_limit = min(MEMO_LIMIT, MEMO_BYTES // demand_key_bytes)

    @lru_cache(maxsize=min(8192, BOUND_CACHE_BYTES // demand_key_bytes))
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

    def dense(pattern):
        counts = [0] * len(parts)
        for i, count in pattern:
            counts[i] = count
        return tuple(counts)

    @lru_cache(maxsize=min(4096, COEFFICIENT_CACHE_BYTES // (256 + 128 * pattern_width)))
    def coefficients(s_idx, pattern):
        values = physical.additive_coeffs(cp, s_idx, dense(pattern))
        return tuple(values[o] for o in additive)

    remaining = list(R0)
    avail = [s["avail"] for s in stocks]
    acc = dict.fromkeys(additive, 0)
    used = Counter()

    def options(depth):
        if time.monotonic() >= deadline:
            raise _SearchStop("search_time_limit")
        stats["nodes"] += 1
        stats["max_search_depth"] = max(stats["max_search_depth"], depth)
        if not any(remaining):
            values = {**acc, "distinct_patterns": len(used)}
            key = tuple(values[o] for o in objectives)
            if best["key"] is None or key < best["key"]:
                best["plan"] = [(s, dense(pattern), reps) for (s, pattern), reps in used.items()]
                best["key"] = key
            return None
        # Remaining finite stock capacity is a necessary condition, never a packing sufficiency claim.
        for ids, ss, _, _, _ in materials:
            if all(avail[j] is not None for j in ss) and sum(parts[i]["w"] * remaining[i] for i in ids) > sum(stocks[j]["C"] * avail[j] for j in ss):
                return None
        demand = tuple(remaining)
        lb = dict(zip(additive, remaining_bound(demand)))
        key = tuple(len(used) if o == "distinct_patterns" else acc[o] + lb[o] for o in objectives)
        if best["key"] is not None and key >= best["key"]:
            return None
        if use_memo:
            state = (demand, tuple(avail[i] for i in limited))
            accv = tuple(acc[o] for o in additive)
            prev = memo.get(state)
            if prev is not None and accv >= prev:
                return None
            if len(memo) < memo_limit:
                memo[state] = accv
        if depth >= depth_limit:
            # An open branch remains. Neither exhaustive optimality nor
            # infeasibility follows from stopping at the state budget.
            raise _SearchStop("search_state_budget")
        first = max((i for i, qty in enumerate(remaining) if qty), key=lambda i: parts[i]["l"])
        return _patterns_with(cp, first, remaining, avail, compatible, deadline)

    def apply(move, direction):
        choice, coef = move
        s_idx, pattern = choice
        for i, count in pattern:
            remaining[i] -= direction * count
        if avail[s_idx] is not None:
            avail[s_idx] -= direction
        for o, value in zip(additive, coef):
            acc[o] += direction * value
        used[choice] += direction
        if not used[choice]:
            del used[choice]

    stop_reason = None
    if (skip_unreachable_leaves and best["key"] is not None and best["key"] > root_key
            and root.get("stock_count", 0) > depth_limit):
        # Each branch places exactly one bar. Even a root-to-leaf path
        # attaining the volume bound would exceed the stack admission.
        # Keep the checked fallback. No exhaustion or new bound is claimed.
        stop_reason = "search_state_budget"
    elif best["key"] is None or best["key"] > root_key:
        stack = []
        try:
            root_options = options(0)
            if root_options is not None:
                stack.append((root_options, None))
            while stack:
                cursor, previous = stack[-1]
                started = time.monotonic()
                choice = next(cursor, None)
                stats["pattern_generation_s"] += time.monotonic() - started
                if choice is None:
                    stack.pop()
                    if previous is not None:
                        apply(previous, -1)
                    continue
                stats["patterns_generated"] += 1
                move = (choice, coefficients(*choice))
                apply(move, 1)
                children = options(len(stack))
                if children is None:
                    apply(move, -1)
                else:
                    stack.append((children, move))
        except _SearchStop as exc:
            stop_reason = exc.args[0]
        except MemoryError:
            # Unwind the search and keep the best plan already constructed.
            # The child classifies the observed address-space evidence.
            stop_reason = "search_memory_error"
        finally:
            stack.clear()
    complete = stop_reason is None
    duration = time.monotonic() - t0
    stats["pattern_generation_s"] = round(stats["pattern_generation_s"], 4)
    bound_cache = remaining_bound.cache_info()
    base = {**stats, "duration_s": round(duration, 4), "first_feasible_s": first_feasible,
            "lower_bound": list(root_key), "engine": ENGINE_VERSION, "stop_reason": stop_reason,
            "search_depth_limit": depth_limit, "memo_entries": len(memo), "memo_limit": memo_limit,
            "bound_cache_hits": bound_cache.hits, "bound_cache_misses": bound_cache.misses}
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
