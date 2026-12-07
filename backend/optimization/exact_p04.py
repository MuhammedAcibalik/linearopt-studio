"""Bounded policy for verified incumbents in the P04 research mode."""
from bisect import bisect_right
from collections import defaultdict
import time

from . import adapter_cpsat, adapter_highs, certification, exact_u_proof


FEATURES = frozenset({"proof", "routing", "anytime", "sparse"})
ADDITIVE_PURCHASE = {"stock_count", "material_cost", "total_stock_length"}


def first_purchase_candidate(cp, deadline):
    """Try the established unit-cost construction before scanning many offers."""
    if (cp["objectives"][0] != "material_cost"
            or sum(stock["avail"] not in (None, 0) for stock in cp["stocks"]) < 32):
        return None
    from .exact_s_primal import unit_cost_candidate

    return unit_cost_candidate(cp, deadline, sparse=True)


def proof_rank(proof):
    lower = proof.get("primary_lower")
    return proof["levels_proven"], lower is not None, lower if lower is not None else 0


def incumbent_proof(cp, initial, key, duals, purchase, search_end, is_cancelled, *, memory=None, budget=None,
                    deadline=None):
    """Reuse job-local witnesses and bound the same verifier used at terminal."""
    if is_cancelled and is_cancelled():
        return None
    if deadline is not None:
        target = min(search_end, deadline)
        if time.monotonic() >= target:
            return None
        if any(isinstance(ys, dict) and set(cp["objectives"]) & ys.keys() for ys in duals.values()):
            proposals = exact_u_proof.proposals(cp, purchase, key)
            if time.monotonic() >= target or (is_cancelled and is_cancelled()):
                return None
            try:
                return certification.certify(
                    cp, key, duals, enumerate_small=False, is_cancelled=is_cancelled, initial=initial,
                    deadline=target, purchase_witness=purchase,
                    affine_conditions=proposals, unified=True, proof_memory=memory)
            except (certification.Uncertified, MemoryError):
                return None
        return exact_u_proof.probe(cp, initial, key, purchase, target,
                                   is_cancelled, unified=True, proof_memory=memory)
    now = time.monotonic()
    # Pricing/conditional work is useful only when the portfolio supplied
    # evidence for an active objective. No native solver assertion is trusted.
    objectives = set(cp["objectives"])
    if any(isinstance(ys, dict) and objectives & ys.keys() for ys in duals.values()):
        try:
            return certification.certify(
                cp, key, duals, enumerate_small=False, is_cancelled=is_cancelled, initial=initial,
                deadline=min(search_end, now + (1.4 if budget is None else budget)), purchase_witness=purchase,
                affine_conditions=exact_u_proof.proposals(cp, purchase, key), unified=True, proof_memory=memory)
        except (certification.Uncertified, MemoryError):
            return None
    return exact_u_proof.probe(cp, initial, key, purchase, min(search_end, now + (.08 if budget is None else budget)),
                               is_cancelled, unified=True, proof_memory=memory)


def _pattern_count_floor(cp, deadline):
    """Count only singleton and guaranteed feasible pairs, never enumerate."""
    widths = defaultdict(list)
    for part in cp["parts"]:
        widths[part["material"]].append(part["w"])
    for group in widths.values():
        group.sort()
    pairs_allowed = cp["constraints"].get("max_pieces_per_pattern", 2) > 1
    floor = 0
    for stock in cp["stocks"]:
        if time.monotonic() >= deadline:
            return 0
        if stock["avail"] == 0 or stock["material"] not in widths:
            continue
        group = widths[stock["material"]]
        floor += bisect_right(group, stock["C"])
        if pairs_allowed:
            pairs = bisect_right(group, stock["C"] // 2)
            floor += pairs * (pairs - 1) // 2
        if floor > adapter_highs.PATTERN_LIMIT:
            break
    return floor


def route(cp, selected, verified_values, remaining, deadline, capacity):
    """Use exact model limits to omit incompatible native imports in auto mode."""
    omitted = {}
    if "highs" in selected and _pattern_count_floor(cp, deadline) > adapter_highs.PATTERN_LIMIT:
        omitted["highs"] = "complete_pattern_limit"
    if "ortools" in selected and time.monotonic() < deadline:
        bars = sum(adapter_cpsat._bar_bounds(cp, verified_values=verified_values))
        if bars > adapter_cpsat.MAX_BARS:
            omitted["ortools"] = "bar_index_limit"
    # Let CG and the compressed master compete on wide additive jobs with a
    # verified starting plan. Use the original work-bounded Exact fallback
    # after this challenge, and retain unified search for residual/support work.
    legacy = (verified_values is not None and remaining >= 3 and "cg" in selected
              and len(cp["parts"]) >= 600 and set(cp["objectives"]) <= ADDITIVE_PURCHASE)
    return {"omitted": omitted, "exact_fallback": "work_bounded" if legacy else "unified",
            "capacity_cpu_units": capacity.cpu_units, "capacity_memory_bytes": capacity.memory_bytes}
