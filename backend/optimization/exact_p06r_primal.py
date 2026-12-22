"""Bounded verified constructive portfolio + exact integer stock reassignment (Q1).

Uses strictly general geometric/objective-driven rankings (zero hard-coded case ids).
Every candidate is independently checked by exact_plan_guard and compared by the
full lexicographic objective_key; only strictly valid candidates enter the ledger.
"""
from collections import Counter, defaultdict
from fractions import Fraction
import heapq
import time

from . import exact_plan_guard as guard, exact_stock_allocation
from .canonical import objective_key

MAX_PARTS = 600
MAX_PIECES = 60_000
MAX_STOCKS = 128
MAX_BARS = 20_000
MAX_WALL_S = 0.22


def _greedy_bars(cp, strategy, stock_policy, deadline):
    parts, stocks = cp["parts"], cp["stocks"]
    maxp = cp["constraints"].get("max_pieces_per_pattern", 10**18)
    avail = [s["avail"] for s in stocks]
    first_obj = cp["objectives"][0]

    def stock_rank(s):
        st = stocks[s]
        if stock_policy == "unit_ratio":
            return (Fraction(st["cost"], st["C"]), -st["C"], s)
        if stock_policy == "cost":
            return (st["cost"], -st["C"], s)
        if stock_policy == "short":
            return (st["C"], st["cost"], s)
        if stock_policy == "long_cheap":
            return (-st["C"], st["cost"], s)
        if first_obj == "material_cost":
            return (st["cost"], -st["C"], s)
        if first_obj == "total_stock_length":
            return (st["C"], st["cost"], s)
        return (-st["C"], st["cost"], s)

    order = sorted(range(len(parts)), key=lambda i: (-parts[i]["w"], -parts[i]["l"], i))
    active = defaultdict(dict)
    bars = []
    for i in order:
        p = parts[i]
        w, rem_q, mat = p["w"], p["d"], p["material"]
        mat_active = active[mat]
        while rem_q:
            if time.monotonic() >= deadline:
                return None
            choices = [(free, slots) for (free, slots), heap in mat_active.items() if free >= w and slots > 0 and heap]
            if choices:
                if strategy == "FFD":
                    chosen_key = min(choices, key=lambda x: mat_active[x][0])
                else:
                    chosen_key = min(choices, key=lambda x: (x[0], mat_active[x][0]))
                heap = mat_active[chosen_key]
                j = heapq.heappop(heap)
                if not heap:
                    del mat_active[chosen_key]
                free, slots = chosen_key
                bar = bars[j]
            else:
                possible = [s for s, st in enumerate(stocks)
                            if st["material"] == mat and st["C"] >= w and avail[s] != 0]
                if not possible or len(bars) >= MAX_BARS:
                    return None
                s = min(possible, key=stock_rank)
                if avail[s] is not None:
                    avail[s] -= 1
                j = len(bars)
                bar = [s, Counter(), stocks[s]["C"], 0]
                bars.append(bar)
                free, slots = stocks[s]["C"], maxp
            take = min(rem_q, free // w, slots)
            bar[1][i] += take
            new_free = free - take * w
            new_slots = slots - take
            bar[2] = new_free
            bar[3] += take
            rem_q -= take
            if new_slots > 0 and new_free > 0:
                heapq.heappush(mat_active.setdefault((new_free, new_slots), []), j)

    counts_map = Counter((s, tuple(sorted(c.items()))) for s, c, _, _ in bars)
    if len(counts_map) * len(parts) > guard.MAX_DENSE_CELLS:
        return None
    n_parts = len(parts)
    plan = []
    for (s, items), reps in counts_map.items():
        vec = [0] * n_parts
        for idx, q in items:
            vec[idx] = q
        plan.append((s, tuple(vec), reps))
    return plan


def propose(cp, incumbent, deadline, *, stats=None, prefer_flow=False, purchase_first=False, regroup_cancelled=None):
    """Run bounded constructive variants + exact integer stock reassignment, returning best checked plan."""
    t0 = time.monotonic()
    parts, stocks = cp["parts"], cp["stocks"]
    total_pcs = sum(p["d"] for p in parts)
    if len(parts) > MAX_PARTS or len(stocks) > MAX_STOCKS or total_pcs > MAX_PIECES:
        return incumbent
    end = min(deadline, t0 + MAX_WALL_S)
    if time.monotonic() >= end:
        return incumbent

    # Keep the sparse original in the Hub. Bridge only an already eligible,
    # small seed, or run the recipes independently of it.
    from .sparse_plan import SparsePlan

    if isinstance(incumbent, SparsePlan):
        incumbent = incumbent.dense() if len(incumbent.rows) * len(parts) <= 500_000 else None
    best_plan = incumbent
    best_key = None
    best_src = "incumbent"
    tested = 0
    if best_plan is not None:
        try:
            chk = guard.check(cp, best_plan, end, publication=True)
            if chk is not None:
                best_plan = chk.plan
                best_key = objective_key(cp["objectives"], chk.values)
        except (guard.PlanStop, MemoryError):
            pass

    # First test stock reassignment directly on existing verified incumbent
    if best_plan is not None and time.monotonic() < end:
        reassigned = exact_stock_allocation.reallocate(cp, best_plan, end)
        if reassigned is not None and reassigned is not best_plan:
            try:
                chk = guard.check(cp, reassigned, end, publication=True)
                tested += 1
                if chk is not None:
                    k = objective_key(cp["objectives"], chk.values)
                    if best_key is None or k < best_key:
                        best_plan, best_key, best_src = chk.plan, k, "incumbent_reallocated"
            except (guard.PlanStop, MemoryError):
                pass

    first_obj = cp["objectives"][0]
    if first_obj == "material_cost":
        recipes = (
            ("FFD", "default"),
            ("BFD", "default"),
            ("FFD", "unit_ratio"),
            ("BFD", "unit_ratio"),
            ("BFD", "long_cheap"),
        )
        if prefer_flow:
            recipes = (recipes[3], *recipes[:3], recipes[4])
        elif purchase_first:
            # Complete one ratio-based stock flow before spending the short
            # Q1 window on two packing orders with the same stock priority.
            recipes = (recipes[2], *recipes[:2], *recipes[3:])
    elif first_obj == "total_stock_length":
        recipes = (("FFD", "default"), ("BFD", "default"), ("BFD", "long_cheap"))
    else:
        recipes = (("FFD", "default"), ("BFD", "default"))

    seen_plans = set()
    for strategy, policy in recipes:
        if time.monotonic() >= end:
            break
        raw = _greedy_bars(cp, strategy, policy, end)
        if raw is None:
            continue
        raw_sig = tuple(sorted(raw))
        if raw_sig not in seen_plans:
            seen_plans.add(raw_sig)
            try:
                chk = guard.check(cp, raw, end, publication=True)
                tested += 1
                if chk is not None:
                    k = objective_key(cp["objectives"], chk.values)
                    if best_key is None or k < best_key:
                        best_plan, best_key, best_src = chk.plan, k, f"{strategy}_{policy}"
            except (guard.PlanStop, MemoryError):
                continue
        if time.monotonic() >= end:
            break
        flow_plan = exact_stock_allocation.reallocate(cp, raw, end)
        if flow_plan is not None:
            flow_sig = tuple(sorted(flow_plan))
            if flow_sig not in seen_plans:
                seen_plans.add(flow_sig)
                try:
                    chk = guard.check(cp, flow_plan, end, publication=True)
                    tested += 1
                    if chk is not None:
                        k = objective_key(cp["objectives"], chk.values)
                        if best_key is None or k < best_key:
                            best_plan, best_key, best_src = chk.plan, k, f"{strategy}_{policy}_flow"
                except (guard.PlanStop, MemoryError):
                    continue

    # Use only the unspent Q1 window. A native solve can return after
    # its nominal stop and consume the entire terminal support reserve.
    cap = cp["constraints"].get("max_pieces_per_pattern")
    stock_first = (first_obj == "stock_count" and "distinct_patterns" in cp["objectives"]
                   and cp["objectives"][1] in ("distinct_patterns", "scrap_length")
                   and cap in (2, 3) and len(parts) < 64)
    purchase = first_obj == "material_cost" and "distinct_patterns" in cp["objectives"] and cap
    if (regroup_cancelled is not None and best_key is not None and (stock_first or purchase)
            and time.monotonic() < end and not regroup_cancelled()):
        from .exact_k_budget import Budget, Stop
        from .support_repack import regroup_purchase, stock_count_batches

        phase = Budget(end, 200_000)
        outcome = "outside_scope"
        try:
            if stock_first:
                candidate = stock_count_batches(cp, phase, regroup_cancelled)
                source = "capped_stock_count"
            else:
                candidate = regroup_purchase(cp, best_plan, phase, regroup_cancelled)
                source = "capped_purchase"
            if candidate is not None:
                tested += 1
                checked = guard.check(cp, candidate, end, publication=True)
                phase.tick(0)
                outcome = "rejected"
                if checked is not None and not regroup_cancelled():
                    key = objective_key(cp["objectives"], checked.values)
                    if key < best_key:
                        best_plan, best_key, best_src = checked.plan, key, source
                        outcome = "retained"
        except (Stop, guard.PlanStop, MemoryError):
            outcome = "interrupted"
        if stats is not None:
            stats.update(regroup_work=phase.work, regroup_outcome=outcome)

    if stats is not None:
        stats.update(
            q1_tested=tested,
            q1_winner=best_src,
            q1_improved=(best_src != "incumbent" and best_plan is not incumbent),
            q1_wall_s=round(time.monotonic() - t0, 6),
        )
    return best_plan
