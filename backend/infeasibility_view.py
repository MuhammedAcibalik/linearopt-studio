"""Human-readable projections of independently replayed infeasibility evidence."""
from time import monotonic

from optimization.certification import Uncertified
from recovery_integrity import verify_stored_result


def _stock_rows(snapshot, material, threshold, limit):
    return [
        {"code": s["code"], "stock_length_units": s["L"], "usable_length_units": s["W"],
         "quantity": s["avail"], "pieces_per_bar_upper": min(limit, s["C"] // threshold)}
        for s in snapshot["stocks"] if s["material"] == material
    ]


def explain_infeasibility(snapshot, result, *, deadline=None):
    if deadline is None:
        deadline = monotonic() + 1
    if result.get("status") != "PROVEN_INFEASIBLE":
        return None
    try:
        if not verify_stored_result(snapshot, result, deadline=deadline):
            return None
        proof = result["certification"]["certificates"]
        witness = next((c for c in proof if c["format"] in ("necessary/v1", "necessary/v2")), None)
        out = {"schema_version": "lo-infeasibility-explanation/1", "length_unit": "0.01mm",
               "certificate_format": (witness or proof[0])["format"], "reason": "verified_infeasible", "actions": ["review_demand"]}
        if witness is None:
            return out
        r = snapshot["rules"]
        out.update(kerf_units=r["k"], head_trim_units=r["h"], tail_trim_units=r["t"])
        limit = snapshot["constraints"].get("max_pieces_per_pattern", 10**12)
        if witness["rule"] == "part_has_no_stock":
            part = next(p for p in snapshot["parts"] if p["code"] == witness["part"])
            material = part["material"]
            stocks = _stock_rows(snapshot, material, part["w"], limit)
            available = [s for s in stocks if s["quantity"] != 0]
            overhead = r["h"] + r["t"] + r["k"] * (int(bool(r["h"])) + int(bool(r["t"])))
            out.update(part_code=part["code"], material=material, part_length_units=part["l"], demand_count=part["d"],
                       maximum_fulfillable_count=0, minimum_unmet_count=part["d"], compatible_stocks=stocks,
                       minimum_stock_length_units=part["l"] + overhead)
            if not available:
                out.update(reason="no_available_compatible_stock", actions=["add_compatible_stock", "review_demand"])
            else:
                out.update(reason="part_exceeds_usable_stock", actions=["choose_longer_stock", "review_demand"],
                           maximum_usable_stock_length_units=max(s["usable_length_units"] for s in available))
        elif witness["rule"] == "threshold_piece_capacity":
            material, threshold = witness["material"], witness["threshold"]
            group = [p for p in snapshot["parts"] if p["material"] == material and p["w"] >= threshold]
            out.update(reason="finite_piece_capacity", material=material,
                       threshold_part_length_units=threshold - r["k"], demand_count=witness["demand"],
                       maximum_fulfillable_count=witness["capacity"],
                       minimum_unmet_count=witness["demand"] - witness["capacity"],
                       compatible_stocks=_stock_rows(snapshot, material, threshold, limit),
                       actions=["increase_stock_capacity", "review_demand"])
            if len(group) == 1:
                out.update(part_code=group[0]["code"], part_length_units=group[0]["l"])
        elif witness["rule"] == "material_capacity":
            material = witness["material"]
            out.update(reason="finite_material_capacity", material=material,
                       demand_padded_units=str(sum(p["w"] * p["d"] for p in snapshot["parts"] if p["material"] == material)),
                       available_padded_units=str(sum(s["C"] * s["avail"] for s in snapshot["stocks"] if s["material"] == material)),
                       actions=["increase_stock_capacity", "review_demand"])
        return out
    except (Uncertified, TypeError, ValueError, KeyError, AttributeError, StopIteration):
        return None


# Lists share one bounded replay budget and only load snapshots for this status.
INFEASIBILITY_PROJECTION = {"$cond": [
    {"$eq": ["$result.status", "PROVEN_INFEASIBLE"]}, "$canonical", "$$REMOVE"]}
CONTRADICTORY_PLAN_PROJECTION = {"$and": [
    {"$eq": ["$result.status", "PROVEN_INFEASIBLE"]},
    {"$ne": [{"$ifNull": ["$result.plan", None]}, None]}]}


def unverified_infeasibility(result):
    # Presentation still exposes a historical solver report as legacy metadata.
    # Strip every other field so it cannot supply a plan, proof or diagnostic.
    legacy = result.get("hub") in (None, "lo-solver-hub/0.1.0") and result.get("certification") is None
    return {"status": "PROVEN_INFEASIBLE" if legacy else "UNKNOWN"}


def verify_infeasibility_for_list(rows):
    deadline = monotonic() + 1
    for row in rows:
        result = row.get("result") or {}
        if result.get("status") != "PROVEN_INFEASIBLE":
            continue
        canonical = row.get("canonical")
        if (not canonical or row.get("inconsistent_infeasible_plan") or result.get("plan") is not None
                or monotonic() >= deadline or not explain_infeasibility(canonical, result, deadline=deadline)):
            row["result"] = unverified_infeasibility(result)
