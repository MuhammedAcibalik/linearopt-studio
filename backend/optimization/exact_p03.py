"""Bounded research routing for demand with many codes and few cutting classes."""
from collections import Counter

MAX_CLASSES = 12
MAX_STOCKS = 12
MIN_CODES = 24
MIN_BUDGET_S = 1.0
MAX_SLOTS = 64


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
