"""Admit at most one post-baseline search with a plausible open objective.

The relaxation is a scheduling input. Only the product certifier owns proof.
"""
from collections import defaultdict
from math import gcd
from time import monotonic

from . import exact_k_sparse_master as master
from .certification import Uncertified, relaxation_bounds
from .exact_k_budget import Budget
from .solver_process import MIB, own_metrics

# Soft admission below the existing hard solver limit.
MAX_TYPES = 96
MAX_OFFERS = 24
MAX_RESEARCH_BYTES = 32 * MIB
MAX_WORK = 1_200_000
MAX_PHASE_SECONDS = .75
MIN_PHASE_SECONDS = .12
ADDITIVE = ("stock_count", "total_stock_length", "material_cost")


def eligible_search(cp, best, until, remaining_work):
    """Return (route, stop reason) using exact bounds and bounded size estimates."""
    parts, stocks = cp["parts"], cp["stocks"]
    if until - monotonic() < MIN_PHASE_SECONDS or remaining_work <= 0:
        return None, "budget"
    if not parts or len(parts) > MAX_TYPES or len(stocks) > MAX_OFFERS:
        return None, "size"

    metrics = own_metrics()
    address_limit = metrics.get("rlimit_as_bytes", [-1])[0]
    peak_virtual = metrics.get("peak_virtual_bytes")
    if address_limit >= 0 and (peak_virtual is None or address_limit - peak_virtual < MAX_RESEARCH_BYTES):
        return None, "memory_headroom"

    objectives = cp["objectives"]
    primary = objectives[0]
    if primary not in ADDITIVE and primary != "distinct_patterns":
        return None, "objective"
    try:
        floor = relaxation_bounds(cp) if best is not None else None
    except Uncertified:
        return None, "relaxation_unavailable"
    if best is not None and "distinct_patterns" in objectives:
        prefix = objectives[:objectives.index("distinct_patterns")]
        # A support move preserves every additive KPI. Prefer it only after
        # the requested prefix matches independently derived lower bounds.
        if len(best.plan) > len(parts) + len(stocks) + 1 and all(
            (best.values[key] if key != "reusable_remnant" else -best.values[key]) == floor[key]
            for key in prefix
        ):
            if len(best.plan) * len(parts) <= 80_000:
                return "support", "dependent_support"
    if primary not in ADDITIVE:
        return None, "objective"
    if floor is not None and best.values[primary] <= floor[primary]:
        return None, "primary_closed"

    cap = cp["constraints"].get("max_pieces_per_pattern")
    if cap == 1:
        return None, "singleton"
    by_material = defaultdict(list)
    for part in parts:
        by_material[part["material"]].append(part)
    active = [s for s in stocks if s["avail"] != 0 and s["material"] in by_material]
    rows = len(parts) + sum(s["avail"] is not None for s in active)
    if rows * rows * 768 > master.MAX_STORAGE:
        return None, "basis_size"
    if best is not None and len(best.plan) * len(parts) > 80_000:
        return None, "publication_size"

    # Bound the normalized lattice and one complete price pass before opening
    # the iterative master. Its own exact operation/heap checks remain active.
    work = rows * rows
    multi_piece = False
    for stock in active:
        fits = [p for p in by_material[stock["material"]] if p["w"] <= stock["C"]]
        if not fits:
            continue
        minimum = min(p["w"] for p in fits)
        if 2 * minimum > stock["C"]:
            work += len(fits)
            continue
        multi_piece = True
        lattice = gcd(*(part["w"] for part in fits))
        width_cells = stock["C"] // lattice + 1
        slots = stock["C"] // minimum
        if cap is not None and cap < slots:
            width_cells *= cap + 1
        bundles = sum(min(p["d"], stock["C"] // p["w"], cap or slots).bit_length() for p in fits)
        work += width_cells * max(1, bundles)
        if work > min(MAX_WORK, remaining_work) // 4:
            return None, "pricing_work"
    if not multi_piece:
        return None, "singleton"
    return "master", "no_incumbent" if best is None else "open_primary"


def phase_budget(until, remaining_work):
    return Budget(min(until, monotonic() + MAX_PHASE_SECONDS), min(MAX_WORK, remaining_work))
