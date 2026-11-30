"""Minor-unit production valuation. Each currency has its own ledger."""
from fastapi import HTTPException


def proportional(unit, length, stock):
    # Retained material and informative scrap round down per bar. Any
    # fractional minor unit remains in the production material charge.
    return unit * length // stock


def add(target, source):
    target["unpriced_bars"] += source["unpriced_bars"]
    for currency, entries in source["currencies"].items():
        totals = target["currencies"].setdefault(currency, {})
        for field, value in entries.items():
            totals[field] = totals.get(field, 0) + value
            if abs(totals[field]) >= 2**63:
                raise HTTPException(422, "Production cost exceeds supported minor-unit range")


def empty():
    return {"unpriced_bars": 0, "currencies": {}}


def material(lots, patterns, rows):
    result = empty()
    for row in rows:
        lot = lots[row["lot_id"]]
        basis = lot.get("unit_cost")
        repetitions = row["repetitions"]
        if basis is None:
            result["unpriced_bars"] += repetitions
            continue
        pattern = patterns[row["pattern_id"]]
        unit = basis["amount_minor"]
        stock = lot["length_units"]
        gross = repetitions * unit
        retained = repetitions * proportional(unit, pattern["remnant_units"], stock)
        costs = {"stock_minor": gross, "remnant_minor": retained,
                 "scrap_minor": repetitions * proportional(unit, pattern["scrap_units"], stock),
                 "net_material_minor": gross - retained}
        add(result, {"unpriced_bars": 0, "currencies": {basis["currency"]: costs}})
    return result


def initialize(order, lots):
    if "manifest" in order and all("scrap_units" in row for row in order["patterns"].values()):
        order["accounting"] = {
            "policy": "per-bar-proportional/v1",
            "planned": material(lots, order["patterns"], order["manifest"]),
            "actual": empty(),
            "adjustments": {},
        }


def adjust(order, movement_id, body, expected_revision):
    if ("accounting" not in order or not order.get("actual_bars")
            or order["state"] not in ("partially_completed", "completed", "cancelled")):
        raise HTTPException(409, "Record production before posting a cost adjustment")
    book = order["accounting"]["adjustments"]
    if len(book) >= 2048:
        raise HTTPException(503, "Cost adjustment capacity reached")
    entry = dict(body)
    if target := entry.get("reverses"):
        prior = book.get(target)
        if not prior or prior.get("reverses") or any(item.get("reverses") == target for item in book.values()):
            raise HTTPException(409, "The cost adjustment cannot be reversed")
        entry.update(currency=prior["currency"], category=prior["category"], amount_minor=-prior["amount_minor"])
    book[movement_id] = {**entry, "expected_revision": expected_revision}


def valid(order, lots, receipts):
    from production import identity

    accounting = order.get("accounting")
    if accounting is None:
        return True
    if accounting["policy"] != "per-bar-proportional/v1" or accounting["planned"] != material(
            lots, order["patterns"], order["manifest"]):
        return False
    restored = empty()
    for run in order["runs"].values():
        derived = material(lots, order["patterns"], run["cuts"])
        if derived != run["cost"]:
            return False
        add(restored, derived)
    if restored != accounting["actual"]:
        return False
    adjusted = {}
    for key, entry in accounting["adjustments"].items():
        receipt = receipts[key]
        response = receipt["response"]
        if response["action"] != "cost_adjust" or response["order_id"] != order["id"]:
            return False
        if (entry["category"] not in {"labor", "other"} or not isinstance(entry["amount_minor"], int)
                or isinstance(entry["amount_minor"], bool)):
            return False
        if target := entry.get("reverses"):
            prior = adjusted.get(target)
            if (not prior or prior.get("reverses") or prior["currency"] != entry["currency"]
                    or prior["category"] != entry["category"] or prior["amount_minor"] != -entry["amount_minor"]):
                return False
            if any(row.get("reverses") == target for row in adjusted.values()):
                return False
        elif entry["amount_minor"] <= 0:
            return False
        original = {name: entry[name] for name in (
            ("reverses", "reason") if target else ("category", "currency", "amount_minor", "reason")
        )}
        if receipt["request_hash"] != identity("cost_adjust", {
            "order_id": order["id"], "expected_revision": entry["expected_revision"], "entry": original,
        }):
            return False
        adjusted[key] = entry
    return True


def present(accounting):
    if accounting is None:
        return {"policy": None, "planned": None, "actual": None}
    actual = empty()
    add(actual, accounting["actual"])
    for entry in accounting["adjustments"].values():
        add(actual, {"unpriced_bars": 0, "currencies": {entry["currency"]: {
            entry["category"] + "_minor": entry["amount_minor"],
        }}})
    for fields in actual["currencies"].values():
        fields["production_minor"] = (fields.get("net_material_minor", 0) + fields.get("labor_minor", 0)
                                      + fields.get("other_minor", 0))
    def public(summary):
        return {"unpriced_bars": summary["unpriced_bars"], "currencies": {
            code: {field: str(value) for field, value in fields.items()}
            for code, fields in summary["currencies"].items()
        }}
    return {"policy": accounting["policy"], "planned": public(accounting["planned"]), "actual": public(actual)}
