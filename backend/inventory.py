"""Standalone MongoDB inventory and production commit boundary."""
from datetime import datetime, timezone
from collections import Counter

from bson import BSON
from fastapi import HTTPException
from pymongo import ReadPreference
from pymongo.errors import DuplicateKeyError, PyMongoError
from pymongo.read_concern import ReadConcern

from job_store import DURABLE
import inventory_archive
from inventory_partition import PartitionedInventory, VERSION as PARTITION_VERSION
import production_cost
from production import identity, lot_record, remnant_record, require_item, reserve, settle, settle_production

COLLECTION = "inventory"
MAX_MOVEMENTS = 4096
MAX_LOTS = 2048
MAX_BYTES = 8 * 1024 * 1024


def empty(org_id):
    return {"_id": org_id, "org_id": org_id, "revision": 0,
            "lots": {}, "reservations": {}, "orders": {}, "movements": {}, "customers": {}, "sales": {}}


def transition(doc, movement_id, action, body):
    lots, reservations, orders = doc["lots"], doc["reservations"], doc["orders"]
    customers, sales = doc.setdefault("customers", {}), doc.setdefault("sales", {})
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
        if sale_id := body.get("sale_id"):
            sale = require_item(sales, sale_id)
            if sale["state"] != "draft" or sale["version"] != body["sale_version"]:
                raise HTTPException(409, "The commercial order changed, refresh and retry")
            sale.update(state="production", order_id=order_id)
        for row in body["stock"]:
            lot = require_item(lots, row["lot_id"])
            if lot["material_code"] != row["material_code"] or lot["length_units"] != row["length_units"]:
                raise HTTPException(422, "Inventory lot does not match the verified stock geometry")
            reserve(lot, row["quantity"])
        orders[order_id] = {"id": order_id, **body, "state": "approved"}
        production_cost.initialize(orders[order_id], lots)
        changes.update(order_id=order_id, quantity=sum(row["quantity"] for row in body["stock"]))
    elif action == "cost_adjust":
        order = require_item(orders, body["order_id"])
        production_cost.adjust(order, movement_id, body["entry"], body["expected_revision"])
        changes.update(order_id=order["id"], quantity=0)
    elif action in ("start", "record_run", "complete", "cancel"):
        order = require_item(orders, body["order_id"])
        quantity = settle_production(lots, order, movement_id, action, body)
        if order.get("sale_id") and order["state"] in ("completed", "cancelled"):
            sales[order["sale_id"]]["state"] = order["state"]
        changes.update(order_id=order["id"], quantity=quantity)
    elif action == "customer":
        customers[movement_id] = {"id": movement_id, **body["customer"]}
        changes.update(customer_id=movement_id, quantity=0)
    elif action == "sale_create":
        require_item(customers, body["sale"]["customer_id"])
        sales[movement_id] = {"id": movement_id, "state": "draft", "version": 1, "revisions": [body["sale"]]}
        changes.update(sale_id=movement_id, quantity=0)
    elif action == "sale_revise":
        sale = require_item(sales, body["sale_id"])
        if sale["state"] != "draft" or sale["version"] != body["order_version"]:
            raise HTTPException(409, "The commercial order changed, refresh and retry")
        require_item(customers, body["sale"]["customer_id"])
        sale["revisions"].append(body["sale"])
        sale["version"] += 1
        changes.update(sale_id=body["sale_id"], quantity=0)
    elif action == "sale_deliver":
        sale = require_item(sales, body["sale_id"])
        if sale["state"] != "completed":
            raise HTTPException(409, "Only a completed production order can be delivered")
        sale["state"] = "delivered"
        changes.update(sale_id=body["sale_id"], quantity=0)
    else:
        raise ValueError("Unknown inventory action")
    return changes


def checked_production(order, lots, movements, held, consumed, remnants):
    state = order["state"]
    if state not in ("approved", "in_progress", "partially_completed", "completed", "cancelled"):
        return False
    allocated = Counter()
    for stock in order["stock"]:
        lot = lots[stock["lot_id"]]
        if (stock["quantity"] <= 0 or stock["material_code"] != lot["material_code"]
                or stock["length_units"] != lot["length_units"]):
            return False
        allocated[stock["stock_code"], lot["id"]] += stock["quantity"]
        if "manifest" not in order:
            if state == "approved":
                held[lot["id"]] += stock["quantity"]
            if state == "completed":
                consumed[lot["id"]] += stock["quantity"]
                for item in stock["remnants"]:
                    remnant = remnant_record(order, lot, item["length_units"], item["quantity"], "", None)
                    remnants[remnant["id"]] = remnant
    if "manifest" not in order:
        return state in ("approved", "completed", "cancelled")
    planned, totals, assigned = {}, Counter(), Counter()
    patterns = order["patterns"]
    for row in order["manifest"]:
        pattern, lot, repetitions = row["pattern_id"], row["lot_id"], row["repetitions"]
        if (pattern, lot) in planned or repetitions <= 0:
            return False
        planned[pattern, lot] = repetitions
        totals[pattern] += repetitions
        assigned[patterns[pattern]["stock_code"], lot] += repetitions
    if assigned != allocated or totals != {pid: pattern["repetitions"] for pid, pattern in patterns.items()}:
        return False
    executed = Counter()
    for run_id, run in order["runs"].items():
        movement = movements[run_id]["response"]
        if movement["order_id"] != order["id"] or movement["action"] not in ("record_run", "complete"):
            return False
        parts, balances, seen = Counter(), Counter(), set()
        for row in run["cuts"]:
            pattern_id, lot_id, repetitions = row["pattern_id"], row["lot_id"], row["repetitions"]
            key = (pattern_id, lot_id)
            if key in seen or repetitions <= 0 or executed[key] + repetitions > planned.get(key, 0):
                return False
            seen.add(key)
            executed[key] += repetitions
            consumed[lot_id] += repetitions
            pattern = patterns[pattern_id]
            for part, count in pattern["counts"].items():
                parts[part] += count * repetitions
            if pattern["remnant_units"]:
                balances[lot_id, pattern["remnant_units"]] += repetitions
        if not seen or parts != run["parts"] or sum(row["repetitions"] for row in run["cuts"]) != movement["quantity"]:
            return False
        for (lot_id, length), quantity in balances.items():
            remnant = remnant_record(order, lots[lot_id], length, quantity, run["location"], run_id)
            remnants[remnant["id"]] = remnant
    remaining = Counter(planned) - executed
    if (order.get("actual_bars", 0) != executed.total() or (state == "completed") != (not remaining)
            or (state == "partially_completed" and not executed)
            or (state in ("approved", "in_progress") and executed)):
        return False
    if state != "cancelled":
        for (_, lot_id), repetitions in remaining.items():
            held[lot_id] += repetitions
    return True


def valid_inventory(doc, receipts=None, *, max_lots=MAX_LOTS):
    """Check restored quantities, holds and the immutable movement sequence."""

    try:
        lots = doc["lots"]
        movements = doc["movements"]
        revision = doc["revision"]
        through = doc.get("archived_through", 0)
        if (doc["_id"] != doc["org_id"] or not 0 <= through < revision or not 0 < revision - through <= MAX_MOVEMENTS
                or (max_lots is not None and len(lots) > max_lots) or (through and receipts is None)):
            return False
        if sorted(row["response"]["revision"] for row in movements.values()) != list(range(through + 1, revision + 1)):
            return False
        if any(row["response"]["id"] != key or not row["actor"] for key, row in movements.items()):
            return False
        held, consumed = Counter(), Counter()
        for row in doc["reservations"].values():
            if row["lot_id"] not in lots or row["state"] not in ("reserved", "released") or row["quantity"] <= 0:
                return False
            if row["state"] == "reserved":
                held[row["lot_id"]] += row["quantity"]
        remnants = {}
        for key, order in doc["orders"].items():
            if (key != order["id"] or key != identity("production", order["job_id"])
                    or not checked_production(order, lots, movements if receipts is None else receipts,
                                              held, consumed, remnants)
                    or not production_cost.valid(order, lots, movements if receipts is None else receipts)):
                return False
        sales, customers = doc.get("sales", {}), doc.get("customers", {})
        for key, sale in sales.items():
            if (sale["id"] != key or len(sale["revisions"]) != sale["version"] or not sale["revisions"]
                    or any(row["customer_id"] not in customers for row in sale["revisions"])):
                return False
            state = sale["state"]
            if state == "draft":
                if "order_id" in sale:
                    return False
                continue
            order = doc["orders"][sale["order_id"]]
            expected_state = {"approved": "production", "in_progress": "production",
                              "partially_completed": "production", "completed": "completed", "cancelled": "cancelled"}
            planned = Counter()
            for pattern in order["patterns"].values():
                for part, count in pattern["counts"].items():
                    planned[part] += count * pattern["repetitions"]
            if (order["sale_id"] != key or order["sale_version"] != sale["version"]
                    or (state != expected_state[order["state"]] and not (state == "delivered" and order["state"] == "completed"))
                    or planned != {row["code"]: row["quantity"] for row in sale["revisions"][-1]["lines"]}):
                return False
        if set(remnants) != {key for key, lot in lots.items() if lot.get("source_lot_id")}:
            return False
        for key, lot in lots.items():
            fields = [lot[name] for name in ("available", "reserved", "consumed")]
            if (key != lot["id"] or any(type(value) is not int or value < 0 for value in fields)
                    or sum(fields) != lot["received"] or lot["reserved"] != held[key] or lot["consumed"] != consumed[key]):
                return False
            parent = lot.get("source_lot_id")
            if parent:
                parent_lot = lots[parent]
                expected = remnants[key]
                fields = ("received", "length_units", "source_lot_id", "source_job_id", "source_run_id",
                          "material_id", "material_code", "stock_id", "unit_cost")
                if (parent_lot["length_units"] <= lot["length_units"]
                        or any(lot.get(field) != expected.get(field) for field in fields)
                        or ("source_run_id" in expected and lot["location"] != expected["location"])):
                    return False
        return True
    except (KeyError, TypeError, ValueError, StopIteration, HTTPException):
        return False


class InventoryStore:
    def __init__(self, database, principal):
        self.c = database[COLLECTION].with_options(
            write_concern=DURABLE, read_concern=ReadConcern("majority"), read_preference=ReadPreference.PRIMARY,
        )
        self.archive = inventory_archive.collection(database)
        self.org = principal.org_id
        self.actor = principal.user_id

    async def _root(self, *fields):
        project = dict.fromkeys((*fields, "revision", "partition"), 1) if fields else None
        return await self.c.find_one({"_id": self.org, "org_id": self.org}, project) or empty(self.org)

    def partition(self, root):
        version = root.get("partition")
        if version is None:
            return None
        if version != PARTITION_VERSION:
            raise HTTPException(503, "Inventory layout is not supported")
        return PartitionedInventory(self)

    async def read(self, *fields):
        root = await self._root(*fields)
        selected = self.partition(root)
        return await selected.selected(fields) if selected else root

    async def page(self, kind, offset, limit, *, reverse=False):
        root = await self._root("revision")
        selected = self.partition(root)
        if selected:
            return await selected.page(kind, offset, limit, reverse=reverse)
        doc = await self._root(kind)
        if selected := self.partition(doc):
            return await selected.page(kind, offset, limit, reverse=reverse)
        values = list(doc.get(kind, {}).values())
        if reverse:
            values.reverse()
        return {"revision": doc["revision"], "items": values[offset:offset+limit], "total": len(values)}

    async def lots_for_order(self, order_id, required=None, *, offset=0, limit=512, location=None):
        root = await self._root(f"orders.{order_id}")
        if selected := self.partition(root):
            return await selected.lots_for_order(order_id, required, offset, limit, location)
        order = root.get("orders", {}).get(order_id)
        if required is None and (order is None or "manifest" not in order):
            return root["revision"], order, [], 0
        doc = await self._root("lots", f"orders.{order_id}")
        if selected := self.partition(doc):
            return await selected.lots_for_order(order_id, required, offset, limit, location)
        order = doc.get("orders", {}).get(order_id)
        if order is not None:
            lots = [doc["lots"][key] for key in dict.fromkeys(row["lot_id"] for row in order["stock"])]
            return doc["revision"], order, lots, len(lots)
        dimensions = {(row["material_code"], row["length_units"]) for row in (required or [])}
        lots = [lot for lot in doc.get("lots", {}).values() if lot["available"]
                and (location is None or lot["location"] == location)
                and (lot["material_code"], lot["length_units"]) in dimensions]
        return doc["revision"], None, lots[offset:offset+limit], len(lots)

    async def movement_page(self, offset, limit):
        snapshot = await self._root("movements", "archived_through")
        if selected := self.partition(snapshot):
            return await selected.movement_page(offset, limit)
        high = snapshot["revision"] - offset
        low = max(1, high - limit + 1)
        hot = [row["response"] for row in snapshot["movements"].values() if low <= row["response"]["revision"] <= high]
        async for block in self.archive.find({"org_id": self.org, "last": {
            "$gte": low, "$lte": snapshot.get("archived_through", 0)
        }, "first": {"$lte": high}}):
            hot.extend(row["response"] for row in block["rows"].values() if low <= row["response"]["revision"] <= high)
        return {"revision": snapshot["revision"], "total": snapshot["revision"],
                "items": sorted(hot, key=lambda row: row["revision"], reverse=True)}

    async def commit(self, action, key, command, prepare=None):
        movement_id = identity(self.org, self.actor, key)
        fingerprint = identity(action, command)
        payload = None
        try:
            for _ in range(30):
                current = await self._root()
                if selected := self.partition(current):
                    return await selected.commit(action, movement_id, fingerprint, command, prepare, transition)
                prior = current["movements"].get(movement_id) or await inventory_archive.archived_receipt(
                    self.archive, self.org, current.get("archived_through", 0), movement_id)
                if prior:
                    return self.replay(prior, fingerprint)
                revision = current["revision"]
                expected = command.get("expected_revision")
                if expected is not None and expected != revision:
                    raise HTTPException(409, "Inventory changed, refresh and retry")
                if payload is None:
                    payload = await prepare() if prepare else command
                if len(current["movements"]) >= 2 * inventory_archive.BLOCK:
                    await inventory_archive.prepare(self.archive, current)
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
                    latest = await self._root()
                    if selected := self.partition(latest):
                        return await selected.commit(action, movement_id, fingerprint, command, prepare, transition)
                    observed = latest["movements"].get(movement_id) or await inventory_archive.archived_receipt(
                        self.archive, self.org, latest.get("archived_through", 0), movement_id)
                    if observed and observed["request_hash"] == fingerprint:
                        return observed["response"]
                    raise
        except PyMongoError:
            raise HTTPException(503, "Inventory write outcome unavailable, retry with the same key") from None
        raise HTTPException(409, "Inventory changed concurrently, retry the same request")

    @staticmethod
    def replay(prior, fingerprint):
        if prior["request_hash"] != fingerprint:
            raise HTTPException(409, "Idempotency key already identifies another movement")
        return prior["response"]
