"""All production transitions execute inside the tenant's inventory CAS."""
from collections import Counter
from hashlib import sha256
import json

from fastapi import HTTPException
import production_cost


def identity(*parts):
    return sha256(json.dumps(parts, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def require_item(items, key):
    if key not in items:
        raise HTTPException(404, "Inventory record not found")
    return items[key]


def reserve(lot, quantity):
    if lot["available"] < quantity:
        raise HTTPException(409, "Insufficient available stock")
    lot["available"] -= quantity
    lot["reserved"] += quantity


def settle(lot, quantity, consume):
    if lot["reserved"] < quantity:
        raise HTTPException(503, "Inventory reconciliation required")
    lot["reserved"] -= quantity
    lot["consumed" if consume else "available"] += quantity


def lot_record(lot_id, spec):
    return {"id": lot_id, **spec, "available": spec["received"], "reserved": 0, "consumed": 0}


def remnant_record(order, lot, length, quantity, location, run_id=None):
    lineage = (order["id"], lot["id"], length)
    lot_id = identity("remnant", *lineage, run_id) if run_id else identity("remnant", *lineage)
    spec = {name: lot[name] for name in ("material_id", "material_code", "stock_id")}
    spec.update(length_units=length, received=quantity, location=location, source_lot_id=lot["id"],
                source_job_id=order["job_id"])
    if run_id:
        spec["source_run_id"] = run_id
    if basis := lot.get("unit_cost"):
        spec["unit_cost"] = {"currency": basis["currency"],
            "amount_minor": production_cost.proportional(basis["amount_minor"], length, lot["length_units"])}
    return lot_record(lot_id, spec)


def pattern_manifest(patterns, stock):
    """Assign immutable pattern repetitions in the operator's lot order."""
    manifest = []
    by_stock = {}
    for row in stock:
        by_stock.setdefault(row["stock_code"], []).append([row["lot_id"], row["quantity"]])
    positions = Counter()
    for pattern_id, pattern in patterns.items():
        code = pattern["stock_code"]
        offers = by_stock[code]
        remaining = pattern["repetitions"]
        while remaining:
            slot = offers[positions[code]]
            used = min(remaining, slot[1])
            manifest.append({"pattern_id": pattern_id, "lot_id": slot[0], "repetitions": used})
            slot[1] -= used
            remaining -= used
            if not slot[1]:
                positions[code] += 1
    return manifest


def pattern_snapshot(plan, *, include_scrap=False):
    patterns = {row["id"]: {
        "stock_code": row["stock"], "repetitions": row["repetitions"],
        "counts": row["counts"], "remnant_units": row["metrics"]["remnant"],
    } for row in plan["patterns"]}
    if len(patterns) != len(plan["patterns"]):
        raise ValueError("Repeated cutting pattern identity")
    if include_scrap:
        for row in plan["patterns"]:
            patterns[row["id"]]["scrap_units"] = row["metrics"]["scrap"]
    return patterns


def progress(order):
    planned = Counter({(row["pattern_id"], row["lot_id"]): row["repetitions"] for row in order["manifest"]})
    if "_executed" in order:
        return planned, Counter({(row["pattern_id"], row["lot_id"]): row["repetitions"] for row in order["_executed"]})
    executed = Counter()
    for run in order["runs"].values():
        for row in run["cuts"]:
            executed[row["pattern_id"], row["lot_id"]] += row["repetitions"]
    return planned, executed


def record_run(lots, order, movement_id, cuts, location):
    if order["state"] not in ("approved", "in_progress", "partially_completed"):
        raise HTTPException(409, "Production order already settled")
    planned, executed = progress(order)
    requested = {(row["pattern_id"], row["lot_id"]): row["repetitions"] for row in cuts}
    if not requested or len(cuts) != len(requested) or any(
        repetitions > planned[key] - executed[key] for key, repetitions in requested.items()
    ):
        raise HTTPException(422, "Cuts exceed the approved pattern and lot allocation")
    parts, remnants = Counter(), Counter()
    for (pattern_id, lot_id), repetitions in requested.items():
        settle(lots[lot_id], repetitions, True)
        pattern = order["patterns"][pattern_id]
        for part, count in pattern["counts"].items():
            parts[part] += count * repetitions
        if pattern["remnant_units"]:
            remnants[lot_id, pattern["remnant_units"]] += repetitions
    for (lot_id, length), quantity in remnants.items():
        remnant = remnant_record(order, lots[lot_id], length, quantity, location, movement_id)
        lots[remnant["id"]] = remnant
    run = {"cuts": cuts, "parts": dict(parts), "location": location}
    if "accounting" in order:
        run["cost"] = production_cost.material(lots, order["patterns"], cuts)
        production_cost.add(order["accounting"]["actual"], run["cost"])
    order["runs"][movement_id] = run
    executed.update(requested)
    order["state"] = "completed" if executed == planned else "partially_completed"
    order["actual_bars"] = executed.total()
    return sum(requested.values())


def settle_production(lots, order, movement_id, action, body):
    state = order["state"]
    complete = action == "complete"
    if state not in ("approved", "in_progress", "partially_completed"):
        raise HTTPException(409, "Production order already settled")
    if action == "start":
        if state != "approved" or "manifest" not in order:
            raise HTTPException(409, "Production order cannot be started")
        order["state"] = "in_progress"
        return 0
    if action == "record_run":
        if "manifest" not in order:
            raise HTTPException(409, "This order uses the original completion workflow")
        return record_run(lots, order, movement_id, body["cuts"], body["location"])
    totals = Counter()
    for row in order["stock"]:
        totals[row["stock_code"]] += row["quantity"]
    if complete and (state == "partially_completed" or body["actual_bars"] != totals):
        raise HTTPException(422, "Report the approved pattern repetitions and lots")
    if "manifest" in order:
        if complete:
            return record_run(lots, order, movement_id, order["manifest"], body["location"])
        planned, executed = progress(order)
        remaining = planned - executed
        for (_, lot_id), repetitions in remaining.items():
            settle(lots[lot_id], repetitions, False)
        order["state"] = "cancelled"
        return remaining.total()
    for row in order["stock"]:
        lot = require_item(lots, row["lot_id"])
        settle(lot, row["quantity"], complete)
        if complete:
            for item in row["remnants"]:
                remnant = remnant_record(order, lot, item["length_units"], item["quantity"], body["location"])
                lots[remnant["id"]] = remnant
    order["state"] = "completed" if complete else "cancelled"
    if complete:
        order["actual_bars"] = totals.total()
    return totals.total()
