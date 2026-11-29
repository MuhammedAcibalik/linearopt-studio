"""Standalone MongoDB inventory and production commit boundary."""
from datetime import datetime, timezone
from hashlib import sha256
import json

from bson import BSON
from fastapi import HTTPException
from pymongo import ReadPreference
from pymongo.errors import DuplicateKeyError, PyMongoError
from pymongo.read_concern import ReadConcern

from job_store import DURABLE

COLLECTION = "inventory"
MAX_MOVEMENTS = 4096
MAX_LOTS = 2048
MAX_BYTES = 8 * 1024 * 1024


def identity(*parts):
    return sha256(json.dumps(parts, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def empty(org_id):
    return {"_id": org_id, "org_id": org_id, "revision": 0,
            "lots": {}, "reservations": {}, "orders": {}, "movements": {}}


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
    return {
        "id": lot_id, **spec, "available": spec["received"], "reserved": 0, "consumed": 0,
    }


def transition(doc, movement_id, action, body):
    lots, reservations, orders = doc["lots"], doc["reservations"], doc["orders"]
    changes = {}
    if action == "receive":
        lots[movement_id] = lot_record(movement_id, body)
        changes.update(lot_id=movement_id, quantity=body["received"])
    elif action == "reserve":
        lot_id, quantity = body["lot_id"], body["quantity"]
        reserve(require_item(lots, lot_id), quantity)
        reservations[movement_id] = {"lot_id": lot_id, "quantity": quantity, "state": "reserved"}
        changes.update(lot_id=lot_id, reservation_id=movement_id, quantity=quantity)
    elif action == "release":
        reservation_id = body["reservation_id"]
        reservation = require_item(reservations, reservation_id)
        if reservation["state"] != "reserved":
            raise HTTPException(409, "Reservation already released")
        settle(require_item(lots, reservation["lot_id"]), reservation["quantity"], False)
        reservation["state"] = "released"
        changes.update(lot_id=reservation["lot_id"], reservation_id=reservation_id, quantity=reservation["quantity"])
    elif action == "approve":
        job_id = body["job_id"]
        order_id = identity("production", job_id)
        if order_id in orders:
            raise HTTPException(409, "Job already has a production order")
        for row in body["stock"]:
            lot = require_item(lots, row["lot_id"])
            if lot["material_code"] != row["material_code"] or lot["length_units"] != row["length_units"]:
                raise HTTPException(422, "Inventory lot does not match the verified stock geometry")
            reserve(lot, row["quantity"])
        orders[order_id] = {"id": order_id, **body, "state": "approved"}
        changes.update(order_id=order_id, quantity=sum(row["quantity"] for row in body["stock"]))
    elif action in ("complete", "cancel"):
        order = require_item(orders, body["order_id"])
        if order["state"] != "approved":
            raise HTTPException(409, "Production order already settled")
        complete = action == "complete"
        if complete and body["actual_bars"] != {row["stock_code"]: row["quantity"] for row in order["stock"]}:
            raise HTTPException(422, "Reported consumption must match the approved plan")
        for row in order["stock"]:
            lot = require_item(lots, row["lot_id"])
            settle(lot, row["quantity"], complete)
            if complete:
                for remnant in row["remnants"]:
                    length, quantity = remnant["length_units"], remnant["quantity"]
                    remnant_id = identity("remnant", order["id"], lot["id"], length)
                    lots[remnant_id] = lot_record(remnant_id, {
                        "material_id": lot["material_id"], "material_code": lot["material_code"],
                        "stock_id": lot["stock_id"], "length_units": length, "received": quantity,
                        "location": body["location"], "source_lot_id": lot["id"], "source_job_id": order["job_id"],
                    })
        order["state"] = "completed" if complete else "cancelled"
        if complete:
            order["actual_bars"] = sum(body["actual_bars"].values())
        changes.update(order_id=order["id"], quantity=sum(row["quantity"] for row in order["stock"]))
    else:
        raise ValueError("Unknown inventory action")
    return changes


def valid_inventory(doc):
    """Check restored quantities, holds and the immutable movement sequence."""
    from collections import Counter

    try:
        lots = doc["lots"]
        movements = doc["movements"]
        revision = doc["revision"]
        if doc["_id"] != doc["org_id"] or not 0 < revision <= MAX_MOVEMENTS or len(lots) > MAX_LOTS:
            return False
        if sorted(row["response"]["revision"] for row in movements.values()) != list(range(1, revision + 1)):
            return False
        if any(row["response"]["id"] != key or not row["actor"] for key, row in movements.items()):
            return False
        held, consumed = Counter(), Counter()
        for row in doc["reservations"].values():
            if row["lot_id"] not in lots or row["state"] not in ("reserved", "released") or row["quantity"] <= 0:
                return False
            if row["state"] == "reserved":
                held[row["lot_id"]] += row["quantity"]
        for key, order in doc["orders"].items():
            state = order["state"]
            if key != order["id"] or state not in ("approved", "completed", "cancelled"):
                return False
            for row in order["stock"]:
                if row["lot_id"] not in lots or row["quantity"] <= 0:
                    return False
                if state == "approved":
                    held[row["lot_id"]] += row["quantity"]
                elif state == "completed":
                    consumed[row["lot_id"]] += row["quantity"]
                    if any(identity("remnant", key, row["lot_id"], item["length_units"]) not in lots
                           for item in row["remnants"]):
                        return False
        for key, lot in lots.items():
            fields = [lot[name] for name in ("available", "reserved", "consumed")]
            if (key != lot["id"] or any(type(value) is not int or value < 0 for value in fields)
                    or sum(fields) != lot["received"] or lot["reserved"] != held[key] or lot["consumed"] != consumed[key]):
                return False
            parent = lot.get("source_lot_id")
            if parent:
                parent_lot = lots[parent]
                order = doc["orders"][identity("production", lot["source_job_id"])]
                allocation = next(row for row in order["stock"] if row["lot_id"] == parent)
                if (order["state"] != "completed" or parent_lot["length_units"] <= lot["length_units"]
                        or key != identity("remnant", order["id"], parent, lot["length_units"])
                        or {"length_units": lot["length_units"], "quantity": lot["received"]} not in allocation["remnants"]):
                    return False
        return True
    except (KeyError, TypeError, ValueError, StopIteration):
        return False


class InventoryStore:
    def __init__(self, database, principal):
        self.c = database[COLLECTION].with_options(
            write_concern=DURABLE, read_concern=ReadConcern("majority"), read_preference=ReadPreference.PRIMARY,
        )
        self.org = principal.org_id
        self.actor = principal.user_id

    async def read(self, *fields):
        project = dict.fromkeys((*fields, "revision"), 1) if fields else None
        return await self.c.find_one({"_id": self.org, "org_id": self.org}, project) or empty(self.org)

    async def commit(self, action, key, command, prepare=None):
        movement_id = identity(self.org, self.actor, key)
        fingerprint = identity(action, command)
        payload = None
        try:
            for _ in range(30):
                current = await self.read()
                prior = current["movements"].get(movement_id)
                if prior:
                    if prior["request_hash"] != fingerprint:
                        raise HTTPException(409, "Idempotency key already identifies another movement")
                    return prior["response"]
                revision = current["revision"]
                expected = command.get("expected_revision")
                if expected is not None and expected != revision:
                    raise HTTPException(409, "Inventory changed, refresh and retry")
                if len(current["movements"]) >= MAX_MOVEMENTS:
                    raise HTTPException(503, "Inventory movement capacity reached")
                if payload is None:
                    payload = await prepare() if prepare else command
                changes = transition(current, movement_id, action, payload)
                response = {"id": movement_id, "action": action, "revision": revision + 1,
                            "at": datetime.now(timezone.utc).isoformat(), **changes}
                current["revision"] = revision + 1
                current["movements"][movement_id] = {
                    "actor": self.actor, "request_hash": fingerprint, "response": response,
                }
                if len(current["lots"]) > MAX_LOTS or len(BSON.encode(current)) > MAX_BYTES:
                    raise HTTPException(503, "Inventory storage capacity reached")
                try:
                    if revision == 0:
                        await self.c.insert_one(current)
                        return response
                    result = await self.c.replace_one({"_id": self.org, "org_id": self.org, "revision": revision}, current)
                    if result.matched_count:
                        return response
                except DuplicateKeyError:
                    continue
                except PyMongoError:
                    observed = (await self.read())["movements"].get(movement_id)
                    if observed and observed["request_hash"] == fingerprint:
                        return observed["response"]
                    raise
        except PyMongoError:
            raise HTTPException(503, "Inventory write outcome unavailable, retry with the same key") from None
        raise HTTPException(409, "Inventory changed concurrently, retry the same request")
