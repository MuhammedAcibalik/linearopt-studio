"""Bounded research routing for demand with many codes and few cutting classes."""
from collections import Counter
import time

from . import adapter_highs, exact_plan_guard, exact_t_sparse, sparse_plan
from .canonical import objective_key
from .exact_k_budget import Budget, Stop

MAX_CLASSES = 12
MAX_STOCKS = 12
MIN_CODES = 24
MIN_BUDGET_S = 1.0
MAX_SLOTS = 64
MAX_PATTERNS = 4096


def classify(cp, budget_s):
    parts, stocks = cp["parts"], cp["stocks"]
    quantities = Counter()
    largest_capacity = {}
    for part in parts:
        quantities[part["material"], part["w"]] += part["d"]
    available = [stock for stock in stocks if stock["avail"] != 0]
    for stock in available:
        material = stock["material"]
        largest_capacity[material] = max(largest_capacity.get(material, 0), stock["C"])
    max_slots = max((largest_capacity.get(material, 0) // width for material, width in quantities), default=0)
    max_slots = min(max_slots, cp["constraints"].get("max_pieces_per_pattern", max_slots))
    demand = sum(quantities.values())
    signature = {
        "codes": len(parts),
        "physical_classes": len(quantities),
        "pieces": demand,
        "largest_class_pieces": max(quantities.values(), default=0),
        "material_groups": len({material for material, _ in quantities}),
        "stock_types": len(available),
        "finite_stock_types": sum(s["avail"] is not None for s in available),
        "max_slots": max_slots,
        "kerf": cp["rules"]["k"],
        "has_trim": bool(cp["rules"]["h"] or cp["rules"]["t"]),
        "has_remnant_threshold": bool(cp["rules"]["rmin"]),
        "objectives": cp["objectives"],
    }
    if "distinct_patterns" in cp["objectives"]:
        reason = "pattern_identity_sensitive"
    elif budget_s < MIN_BUDGET_S:
        reason = "short_budget"
    elif len(parts) < max(MIN_CODES, 2 * len(quantities)):
        reason = "low_compression_benefit"
    elif len(quantities) > MAX_CLASSES or len(stocks) > MAX_STOCKS or max_slots > MAX_SLOTS:
        reason = "pattern_space_admission"
    else:
        reason = "repeated_physical_classes"
    return {"route": "compressed_master" if reason == "repeated_physical_classes" else "unified",
            "reason": reason, "signature": signature}


def _project_incumbent(plan, members, deadline):
    if isinstance(plan, sparse_plan.SparsePlan):
        classes = {i: group for group, ids in enumerate(members) for i in ids}
        rows = []
        for stock, pairs, repetitions in plan.rows:
            if time.monotonic() >= deadline:
                return None
            counts = [0] * len(members)
            for i, count in pairs:
                counts[classes[i]] += count
            rows.append((stock, tuple(counts), repetitions))
        return rows
    if not plan or len(plan) * sum(map(len, members)) > 600_000:
        return None
    rows = []
    for stock, counts, repetitions in plan:
        if time.monotonic() >= deadline:
            return None
        rows.append((stock, tuple(sum(counts[i] for i in ids) for ids in members), repetitions))
    return rows


def improve(cp, incumbent, budget_s, *, warm_start=True):
    """Try the compressed integer master inside the existing Exact child."""
    start = time.monotonic()
    decision = classify(cp, budget_s)
    if decision["route"] != "compressed_master":
        return None, decision
    end = start + min(2.0, budget_s * .25)
    master_end = start + (end - start) * .8
    try:
        grouped, members = exact_t_sparse.project(cp, min_part_types=MIN_CODES)
        seed = _project_incumbent(incumbent, members, min(master_end, start + .05))
        checked_seed = exact_plan_guard.check(grouped, seed, master_end) if seed else None
        remaining = master_end - time.monotonic()
        if remaining <= .06:
            return None, {**decision, "outcome": "build_deadline"}
        master = adapter_highs.solve(grouped, remaining, checked_seed.plan if warm_start and checked_seed else None,
                                     pattern_limit=MAX_PATTERNS, build_deadline=master_end)
        stats = {**decision, "model": master.get("model", {}), "native_status": master["status"],
                 "master_s": round(time.monotonic() - start, 6)}
        plan = master.get("plan")
        if not plan:
            return None, {**stats, "outcome": "no_candidate", "reason": master.get("reason", decision["reason"])}
        checked = exact_plan_guard.check(grouped, plan, end)
        if checked is None:
            return None, {**stats, "outcome": "invalid_grouped_candidate"}
        if checked_seed and objective_key(cp["objectives"], checked.values) >= objective_key(
                cp["objectives"], checked_seed.values):
            return None, {**stats, "outcome": "no_improvement"}
        lift_started = time.monotonic()
        result = exact_t_sparse.lift(cp, checked.plan, members, Budget(end, exact_t_sparse.MAX_WORK))
        return result, {**stats, "outcome": "lifted" if result is not None else "lift_declined",
                        "lift_s": round(time.monotonic() - lift_started, 6)}
    except (Stop, exact_plan_guard.PlanStop, MemoryError, ArithmeticError, ValueError):
        return None, {**decision, "outcome": "bounded_search_stopped"}
