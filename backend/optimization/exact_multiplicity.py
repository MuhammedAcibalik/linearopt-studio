"""TASK 015 research engine: complete ordered pattern-multiplicity search.

Opt-in only. No independent proof authority. The pattern universe must be
fully enumerated before search can claim completion. Limits are admission /
search-stop conditions, never mathematical infeasibility. No external solver.
"""
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from math import isfinite
import time

from . import physical
from .canonical import objective_key

ENGINE_VERSION = "lo-exact-multiplicity/0.2.0-research"
SUPPORTED_OBJECTIVES = frozenset({"stock_count", "material_cost", "total_stock_length",
                                  "scrap_length", "distinct_patterns", "reusable_remnant"})
SUPPORTED_CONSTRAINTS = frozenset({"max_pieces_per_pattern"})
MAX_PARTS = 12
MAX_STOCKS = 12
MAX_PATTERNS = 2048
MAX_DEPTH = 2048
MEMO_LIMIT = 8192
INTERVAL_MIN_Q = 16


class SearchStop(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Pattern:
    stock: int
    counts: tuple
    entries: tuple
    pivot: int
    load: int
    coeff: tuple


@dataclass(frozen=True, slots=True)
class Universe:
    patterns: tuple
    groups: tuple
    # For each pattern ID: max pivot count per stock among later patterns
    # of the SAME pivot. These are upper envelopes, not packing claims.
    suffix: tuple


def _checkpoint(deadline):
    if time.monotonic() >= deadline:
        raise SearchStop("search_time_limit")


def _admitted(cp):
    return (0 <= len(cp["parts"]) <= MAX_PARTS and 1 <= len(cp["stocks"]) <= MAX_STOCKS
            and bool(cp["objectives"]) and set(cp["objectives"]) <= SUPPORTED_OBJECTIVES
            and set(cp["constraints"]) <= SUPPORTED_CONSTRAINTS)


def _build_universe(cp, deadline):
    """Enumerate ALL nonempty demand-bounded feasible root patterns or stop."""
    parts, stocks, objectives = cp["parts"], cp["stocks"], cp["objectives"]
    n = len(parts)
    maxp = cp["constraints"].get("max_pieces_per_pattern", sum(p["d"] for p in parts))
    patterns = []
    counts = [0] * n
    for si, stock in enumerate(stocks):
        _checkpoint(deadline)
        if stock["avail"] == 0:
            continue
        ids = [i for i, p in enumerate(parts) if p["material"] == stock["material"]
               and p["w"] <= stock["C"] and p["d"] > 0]

        def visit(pos, free, slots):
            _checkpoint(deadline)
            if pos == len(ids):
                entries = tuple((i, counts[i]) for i in ids if counts[i])
                if not entries:
                    return
                if len(patterns) >= MAX_PATTERNS:
                    raise SearchStop("pattern_universe_limit")
                a = tuple(counts)
                vals = physical.additive_coeffs(cp, si, a)
                coeff = tuple(1 if o == "distinct_patterns" else -vals[o] if o == "reusable_remnant" else vals[o] for o in objectives)
                load = stock["C"] - free
                patterns.append(Pattern(si, a, entries, entries[0][0], load, coeff))
                return
            i = ids[pos]
            w = parts[i]["w"]
            for q in range(min(parts[i]["d"], free // w, slots), -1, -1):
                counts[i] = q
                visit(pos + 1, free - q * w, slots - q)
            counts[i] = 0

        visit(0, stock["C"], maxp)
    # The ordering is fixed at the root. Changing it affects exploration only.
    # Every pattern has a unique identity (stock ID, exact part-code vector).
    def rank(p):
        first = objectives[0]
        if first == "distinct_patterns":
            ratio = Fraction(1, p.load)
        else:
            ratio = Fraction(p.coeff[0], p.load)
        return p.pivot, ratio, -p.load, -sum(p.counts), p.stock, p.counts

    patterns.sort(key=rank)
    _checkpoint(deadline)
    groups = [(0, 0)] * n
    suffix = [None] * len(patterns)
    at = 0
    while at < len(patterns):
        pivot = patterns[at].pivot
        end = at + 1
        while end < len(patterns) and patterns[end].pivot == pivot:
            end += 1
        groups[pivot] = (at, end)
        maxima = [0] * len(stocks)
        for j in range(end - 1, at - 1, -1):
            suffix[j] = tuple(maxima)
            p = patterns[j]
            maxima[p.stock] = max(maxima[p.stock], p.counts[pivot])
        at = end
        _checkpoint(deadline)
    return Universe(tuple(patterns), tuple(groups), tuple(suffix))


def _ceil_div(n, d):
    return -(-n // d)


def _branches(universe, remaining, avail, start, deadline, *, tighten=True,
              first_slack=None, first_distinct=False, interval_cap=None, stats=None):
    """Enumerate all legal next positive multiplicities in canonical order.

    Skipped earlier pattern IDs have multiplicity zero. The first residual
    part must be supplied by a pattern with that pivot; patterns before start
    cannot reappear. Every pattern is selected at most once in any path.
    """
    pivot = next((i for i, q in enumerate(remaining) if q), None)
    if pivot is None:
        return
    lo, hi = universe.groups[pivot]
    for j in range(max(lo, start), hi):
        _checkpoint(deadline)
        p = universe.patterns[j]
        qmax = min(remaining[i] // a for i, a in p.entries)
        if avail[p.stock] is not None:
            qmax = min(qmax, avail[p.stock])
        if first_slack is not None:
            if first_distinct:
                if first_slack < 1:
                    continue
            elif p.coeff[0] > 0:
                qmax = min(qmax, first_slack // p.coeff[0])
        if interval_cap is not None and qmax >= INTERVAL_MIN_Q:
            old_max = qmax
            qmax = interval_cap(p, qmax)
            if stats is not None:
                stats["interval_pruned_values"] += old_max - max(0, qmax)
        if qmax < 1:
            continue
        qmin = 1
        if tighten:
            maxima = universe.suffix[j]
            # If no later unlimited stock can cover this pivot, every later
            # pattern of stock s covers at most maxima[s] pieces per bar.
            # Necessary inequality (after choosing q):
            # R_p - q*a <= sum(u_s*m_s) - q*m_current.
            # An overestimate of suffix coverage only weakens the restriction.
            if not any(m and u is None for m, u in zip(maxima, avail)):
                coverage = sum(m * u for m, u in zip(maxima, avail) if u is not None)
                slope = p.counts[pivot] - maxima[p.stock]
                gap = remaining[pivot] - coverage
                if slope > 0:
                    qmin = max(qmin, _ceil_div(gap, slope))
                elif slope < 0:
                    qmax = min(qmax, gap // slope)
                elif gap > 0:
                    continue
        for q in range(qmax, qmin - 1, -1):
            _checkpoint(deadline)
            yield j, q


def _step(universe, remaining, avail, j, q):
    p = universe.patterns[j]
    rest = tuple(r - q * a for r, a in zip(remaining, p.counts))
    supply = list(avail)
    if supply[p.stock] is not None:
        supply[p.stock] -= q
    return rest, tuple(supply)


def _verify_raw(cp, plan, deadline):
    """Strict compact candidate validation; product verifier remains separate."""
    from .exact_plan_guard import check, PlanStop
    try:
        result = check(cp, plan, deadline)
    except PlanStop as exc:
        raise SearchStop(str(exc)) from None
    return None if result is None else result.plan


def _bound_factory(cp, universe, deadline, strong):
    """Componentwise lower bounds, exact integer/rational arithmetic.

    For each material, min(coefficient/load) over the COMPLETE root pattern
    universe bounds any residual plan. Per-part ratios similarly bound each
    material; take the max of these relaxations, sum across materials. A root
    pattern superset remains safe after imposing cursor and inventory limits.
    Distinct patterns are additive indicators in this ordered search.
    """
    objectives, parts, stocks = cp["objectives"], cp["parts"], cp["stocks"]
    groups = []
    for material in sorted({p["material"] for p in parts}):
        _checkpoint(deadline)
        ids = tuple(i for i, p in enumerate(parts) if p["material"] == material)
        patterns = [p for p in universe.patterns if stocks[p.stock]["material"] == material]
        ss = [s for s in stocks if s["material"] == material and s["avail"] != 0]
        cap = max((s["C"] for s in ss), default=1)
        cardinality = tuple((k, tuple(i for i in ids if parts[i]["w"] * (k + 1) > cap))
                            for k in range(1, 9))
        maxp = cp["constraints"].get("max_pieces_per_pattern")
        ratios = []
        per_part = []
        for oi, o in enumerate(objectives):
            _checkpoint(deadline)
            if o == "distinct_patterns":
                ratios.append(Fraction(0))
                per_part.append(())
                continue
            if o == "reusable_remnant":
                # A negative normalized coefficient requires a global load
                # ratio. A per-part ratio is NOT safe: other patterns may
                # contribute negative cost without containing that part.
                ratios.append(min((Fraction(p.coeff[oi], p.load) for p in patterns), default=Fraction(0)))
                per_part.append(())
            elif strong:
                ratios.append(min((Fraction(p.coeff[oi], p.load) for p in patterns), default=Fraction(0)))
                per_part.append(tuple((i, min((Fraction(p.coeff[oi], p.counts[i])
                                               for p in patterns if p.counts[i]), default=None)) for i in ids))
            else:
                fld = {"stock_count": None, "material_cost": "cost", "total_stock_length": "L"}.get(o)
                ratios.append(Fraction(1, cap) if o == "stock_count" else
                              min((Fraction(s[fld], s["C"]) for s in ss), default=Fraction(0)) if fld else Fraction(0))
                per_part.append(())
        coverable = {i for p in patterns for i, _ in p.entries}
        groups.append((ids, ratios, per_part, cardinality, maxp, coverable))

    def bound(remaining):
        total = [0] * len(objectives)
        for ids, ratios, per_part, cardinality, maxp, coverable in groups:
            weight = sum(parts[i]["w"] * remaining[i] for i in ids)
            if not weight:
                continue
            if any(remaining[i] and i not in coverable for i in ids):
                return None
            for oi, o in enumerate(objectives):
                if o == "distinct_patterns":
                    # No selected pattern may reappear after its ID. At least
                    # one additional distinct pattern per nonempty material.
                    total[oi] += 1 if strong else 0
                    continue
                r = ratios[oi]
                lb = _ceil_div(weight * r.numerator, r.denominator)
                for i, ratio in per_part[oi]:
                    if ratio is not None and remaining[i]:
                        lb = max(lb, _ceil_div(remaining[i] * ratio.numerator, ratio.denominator))
                if o == "stock_count":
                    for k, subset in cardinality:
                        lb = max(lb, _ceil_div(sum(remaining[i] for i in subset), k))
                    if maxp:
                        lb = max(lb, _ceil_div(sum(remaining[i] for i in ids), maxp))
                total[oi] += lb
        return tuple(total)
    # Every rational witness below satisfies v·a <= denominator * c
    # for every root pattern of its material and first additive objective.
    # This gives a necessary linear inequality in q before creating a node.
    # We compute the state-specific witness values lazily only for wide ranges.
    witnesses = []
    by_pivot = {}
    if objectives[0] not in {"distinct_patterns", "reusable_remnant"}:
        for ids, ratios, per_part, cardinality, maxp, _ in groups:
            _checkpoint(deadline)
            rows = []
            r = ratios[0]
            rows.append((tuple((i, parts[i]["w"] * r.numerator) for i in ids), r.denominator))
            for i, ratio in per_part[0]:
                if ratio is not None:
                    rows.append((((i, ratio.numerator),), ratio.denominator))
            if objectives[0] == "stock_count":
                rows.extend((tuple((i, 1) for i in subset), k) for k, subset in cardinality if subset)
                if maxp:
                    rows.append((tuple((i, 1) for i in ids), maxp))
            for i in ids:
                by_pivot[i] = len(witnesses)
            witnesses.append(tuple(rows))

    def interval_factory(remaining, slack):
        if slack is None or not witnesses:
            return None
        prepared = None

        def cap(p, qmax):
            nonlocal prepared
            if prepared is None:
                prepared = []
                for rows in witnesses:
                    values = [(row, den, sum(v * remaining[i] for i, v in row)) for row, den in rows]
                    group_lb = max((_ceil_div(value, den) for _, den, value in values), default=0)
                    prepared.append((values, group_lb))
            idx = by_pivot[p.pivot]
            other = sum(lb for j, (_, lb) in enumerate(prepared) if j != idx)
            for row, den, value in prepared[idx][0]:
                # acc + q*c + other + (vR - q*vA)/den <= incumbent.
                # Equality is kept: a secondary objective may still improve.
                slope = p.coeff[0] * den - sum(v * p.counts[i] for i, v in row)
                if slope < 0:
                    raise SearchStop("invalid_interval_witness")
                limit = (slack - other) * den - value
                if limit < 0:
                    return 0
                if slope:
                    qmax = min(qmax, limit // slope)
                    if qmax <= 0:
                        return 0
            return qmax
        return cap
    return bound, interval_factory


def solve(cp, time_limit, incumbent=None, *, tighten=True, strong_bounds=True, memo=True, interval_bounds=True):
    """Research adapter. Explicit opt-in; caller must independently verify plan.

    Search completion is a solver claim; levels_proven is deliberately zero.
    An exhausted bound/pattern/time/memory budget never means infeasibility.
    All data structures are job-local and bounded by the admission constants.
    """
    from .exact_engine import construct

    t0 = time.monotonic()
    if not isinstance(time_limit, (int, float)) or not isfinite(time_limit) or time_limit < 0:
        raise ValueError("time_limit must be finite and nonnegative")
    if not _admitted(cp):
        return {"status": "incompatible", "reason": "multiplicity research domain", "engine": ENGINE_VERSION}
    deadline = t0 + time_limit
    objectives = cp["objectives"]
    best_plan = None
    best_key = None
    first_time = None
    best_time = None
    root_lb = None
    complete = False
    reason = None
    stats = dict(nodes=0, max_search_depth=0, patterns_generated=0, branches=0,
                 represented_bar_steps=0, bound_prunes=0, dominance_prunes=0,
                 dead_states=0, interval_pruned_values=0, memo_entries=0, pattern_generation_s=0.0,
                 search_depth_limit=MAX_DEPTH, memo_limit=MEMO_LIMIT if memo else 0)
    seen = {}
    path = []
    stack = []

    def keep(plan):
        nonlocal best_plan, best_key, first_time, best_time
        valid = _verify_raw(cp, plan, deadline)
        if valid is None:
            return
        key = objective_key(objectives, physical.objective_values(cp, valid))
        if best_key is None or key < best_key:
            best_plan, best_key = valid, key
            best_time = time.monotonic() - t0
            if first_time is None:
                first_time = best_time

    try:
        # Same constructive initializer as the reference engine. Validated
        # external incumbent is optional; an invalid one cannot drive pruning.
        if incumbent is not None:
            keep(incumbent)
        _checkpoint(deadline)
        constructed = construct(cp, deadline)
        if constructed is not None:
            keep(constructed)
        _checkpoint(deadline)
        started = time.monotonic()
        try:
            universe = _build_universe(cp, deadline)
        finally:
            stats["pattern_generation_s"] = time.monotonic() - started
        stats["patterns_generated"] = len(universe.patterns)
        bound, interval_factory = _bound_factory(cp, universe, deadline, strong_bounds)
        R = tuple(p["d"] for p in cp["parts"])
        av = tuple(s["avail"] for s in cp["stocks"])
        root_lb = bound(R)

        def options(remaining, available, start, acc):
            nonlocal best_plan, best_key, first_time, best_time
            _checkpoint(deadline)
            stats["nodes"] += 1
            stats["max_search_depth"] = max(stats["max_search_depth"], len(path))
            if not any(remaining):
                if best_key is None or acc < best_key:
                    proposal = [(universe.patterns[j].stock, universe.patterns[j].counts, q) for j, q in path]
                    keep(proposal)
                    # A generator/check disagreement is an implementation fault,
                    # not permission to claim complete search.
                    if best_key != acc:
                        raise SearchStop("candidate_validation_mismatch")
                return None
            lb = bound(remaining)
            if lb is None:
                stats["dead_states"] += 1
                return None
            if best_key is not None and tuple(a + b for a, b in zip(acc, lb)) >= best_key:
                stats["bound_prunes"] += 1
                return None
            state = (remaining, available, start)
            if memo:
                prev = seen.get(state)
                if prev is not None and prev <= acc:
                    stats["dominance_prunes"] += 1
                    return None
                if prev is not None or len(seen) < MEMO_LIMIT:
                    seen[state] = acc
            if len(path) >= MAX_DEPTH:
                raise SearchStop("search_state_budget")
            slack = None if best_key is None else best_key[0] - acc[0]
            return _branches(universe, remaining, available, start, deadline,
                             tighten=tighten, first_slack=slack,
                             first_distinct=objectives[0] == "distinct_patterns",
                             interval_cap=interval_factory(remaining, slack) if interval_bounds else None,
                             stats=stats)

        # Explicit stack. Frame stores immutable residuals, cursor and acc;
        # no dense copy per represented physical bar and no recursive DFS.
        acc0 = (0,) * len(objectives)
        root = options(R, av, 0, acc0)
        if root is not None:
            stack.append((R, av, acc0, root))
        while stack:
            _checkpoint(deadline)
            remaining, available, acc, cursor = stack[-1]
            choice = next(cursor, None)
            if choice is None:
                stack.pop()
                if path:
                    path.pop()
                continue
            j, q = choice
            stats["branches"] += 1
            stats["represented_bar_steps"] += q
            p = universe.patterns[j]
            new_r, new_a = _step(universe, remaining, available, j, q)
            new_acc = tuple(a + (c if o == "distinct_patterns" else c * q)
                            for a, c, o in zip(acc, p.coeff, objectives))
            path.append((j, q))
            child = options(new_r, new_a, j + 1, new_acc)
            if child is None:
                path.pop()
            else:
                stack.append((new_r, new_a, new_acc, child))
        complete = True
    except SearchStop as exc:
        reason = str(exc)
    except MemoryError:
        reason = "search_memory_error"
    finally:
        stack.clear()
        path.clear()
        stats["memo_entries"] = len(seen)
        seen.clear()
    stats.update(engine=ENGINE_VERSION, duration_s=time.monotonic() - t0,
                 first_feasible_s=first_time, best_incumbent_s=best_time,
                 stop_reason=reason, search_complete=complete,
                 lower_bound=list(root_lb) if root_lb is not None else None,
                 levels_proven=0)
    if best_plan is None:
        return {**stats, "status": "infeasible" if complete else "unknown"}
    return {**stats, "status": "optimal" if complete else "feasible", "plan": best_plan}


def solve_with_fallback(cp, time_limit, incumbent=None, **research_options):
    """Explicit research integration entry; NOT called by the current Hub.

    Unadmitted domains or a truncated root universe use the established
    engine with only the remaining budget. Other incomplete states retain the
    research incumbent. No independent certification status is introduced.
    """
    from . import exact_engine
    started = time.monotonic()
    result = solve(cp, time_limit, incumbent, **research_options)
    if result["status"] != "incompatible" and result.get("stop_reason") != "pattern_universe_limit":
        return result
    seed = result.get("plan")
    # The legacy engine assumes its supplied incumbent is legitimate. Never
    # forward an unvalidated caller proposal merely because admission failed.
    if seed is None and incumbent is not None:
        try:
            seed = _verify_raw(cp, incumbent, started + time_limit)
        except (SearchStop, MemoryError):
            seed = None
    remaining = max(0.0, time_limit - (time.monotonic() - started))
    if remaining <= 0:
        return result
    # The Hub's independent verifier remains responsible for published feasibility.
    fallback = exact_engine.solve(cp, remaining, seed)
    return {**fallback, "research_fallback": True,
            "research_attempt": {"status": result["status"], "reason": result.get("stop_reason", result.get("reason")),
                                 "duration_s": result.get("duration_s")},
            "duration_s": time.monotonic() - started}
