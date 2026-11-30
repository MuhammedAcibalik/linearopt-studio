"""Transactional inventory layout for explicitly migrated replica-set tenants."""
from collections import Counter
from datetime import datetime, timezone

from bson import BSON
from fastapi import HTTPException
from pymongo import ReadPreference, ReplaceOne
from pymongo.errors import PyMongoError
from pymongo.read_concern import ReadConcern

import inventory_archive
from job_store import DURABLE
from production import identity, progress

VERSION = 2
COLLECTION = "inventory_records"
DOMAINS = ("lots", "reservations", "orders", "customers", "sales")
_ORDER_ACTIONS = {"start", "record_run", "complete", "cancel", "cost_adjust"}


def record(org, kind, key, data, ordinal, **metadata):
    return {"_id": identity("inventory/v2", org, kind, key), "org_id": org,
            "kind": kind, "key": key, "data": data, "ordinal": ordinal, **metadata}


def scoped(org, kind, **conditions):
    return {"org_id": org, "kind": kind, **conditions}


def cuts(executed):
    return [{"pattern_id": p, "lot_id": lot, "repetitions": n} for (p, lot), n in executed.items()]


class PartitionedInventory:
    def __init__(self, owner):
        self.owner = owner
        self.org = owner.org
        self.root = {"_id": self.org, "org_id": self.org}
        self.records = owner.c.database[COLLECTION].with_options(
            write_concern=DURABLE, read_concern=ReadConcern("majority"), read_preference=ReadPreference.PRIMARY,
        )

    async def transaction(self, callback):
        try:
            async with self.owner.c.database.client.start_session() as session:
                return await session.with_transaction(callback, read_concern=ReadConcern("snapshot"),
                    write_concern=DURABLE, read_preference=ReadPreference.PRIMARY, max_commit_time_ms=5000)
        except PyMongoError:
            raise HTTPException(503, "Inventory transaction unavailable, retry with the same key") from None

    async def marker(self, session):
        root = await self.owner.c.find_one(self.root, session=session)
        if not root or root.get("partition") != VERSION:
            raise HTTPException(409, "Inventory layout changed, retry")
        return root

    async def one(self, kind, key, session=None):
        return await self.records.find_one(scoped(self.org, kind, key=key), session=session)

    async def selected(self, fields):
        async def read(session):
            marker = await self.marker(session)
            doc = {"revision": marker["ledger_revision"]}
            for field in fields:
                kind, sep, key = field.partition(".")
                if kind not in DOMAINS or not sep:
                    raise ValueError("Partition reads require a key or a bounded page")
                item = await self.one(kind, key, session)
                if item:
                    doc.setdefault(kind, {})[key] = item["data"]
            return doc
        return await self.transaction(read)

    async def page(self, kind, offset, limit, *, reverse=False, match=None):
        async def read(session):
            marker = await self.marker(session)
            where = scoped(self.org, kind, **(match or {}))
            direction = -1 if reverse else 1
            rows = await self.records.find(where, {"data": 1}, session=session).sort(
                [("ordinal", direction), ("key", direction)]).skip(offset).limit(limit).to_list(limit)
            return {"revision": marker["ledger_revision"], "items": [row["data"] for row in rows],
                    "total": await self.records.count_documents(where, session=session)}
        return await self.transaction(read)

    async def lots_for_order(self, order_id, required, offset, limit, location):
        async def read(session):
            marker = await self.marker(session)
            revision = marker["ledger_revision"]
            existing = await self.one("orders", order_id, session)
            if existing:
                order = existing["data"]
                if "manifest" not in order:
                    return revision, order, [], 0
                ids = list(dict.fromkeys(row["lot_id"] for row in order["stock"]))
                where = scoped(self.org, "lots", key={"$in": ids})
                lots = {row["key"]: row["data"] async for row in self.records.find(where, session=session)}
                if len(lots) != len(ids):
                    raise HTTPException(503, "Production allocation needs reconciliation")
                return revision, order, [lots[key] for key in ids], len(ids)
            if not required:
                return revision, None, [], 0
            geometry = dict.fromkeys((row["material_code"], row["length_units"]) for row in required)
            where = scoped(self.org, "lots", **{"data.available": {"$gt": 0}, "$or": [
                {"data.material_code": material, "data.length_units": length} for material, length in geometry
            ]})
            if location is not None:
                where["data.location"] = location
            rows = await self.records.find(where, {"data": 1}, session=session).sort(
                [("ordinal", 1), ("key", 1)]).skip(offset).limit(limit).to_list(limit)
            return revision, None, [row["data"] for row in rows], await self.records.count_documents(where, session=session)
        return await self.transaction(read)

    async def receipt(self, marker, key, session=None):
        item = await self.one("receipt", key, session)
        if item:
            return item["data"]
        return await inventory_archive.archived_receipt(
            self.owner.archive, self.org, marker["archived_through"], key, session=session
        )

    async def movement_page(self, offset, limit):
        async def read(session):
            marker = await self.marker(session)
            revision, through = marker["ledger_revision"], marker["archived_through"]
            high = revision - offset
            low = max(1, high - limit + 1)
            rows = await self.records.find(scoped(self.org, "receipt", ordinal={"$gte": low, "$lte": high}),
                {"data.response": 1}, session=session).to_list(limit)
            items = [row["data"]["response"] for row in rows]
            query = {"org_id": self.org, "last": {"$gte": low, "$lte": through}, "first": {"$lte": high}}
            async for block in self.owner.archive.find(query, session=session):
                items.extend(row["response"] for row in block["rows"].values()
                             if low <= row["response"]["revision"] <= high)
            return {"revision": revision, "total": revision,
                    "items": sorted(items, key=lambda row: row["revision"], reverse=True)}
        return await self.transaction(read)

    async def _state(self, action, body, session):
        existing = {}
        doc = {kind: {} for kind in DOMAINS}

        async def pull(kind, keys):
            if keys:
                async for item in self.records.find(scoped(self.org, kind, key={"$in": list(keys)}), session=session):
                    key = item["key"]
                    existing[kind, key] = item["ordinal"]
                    doc[kind][key] = item["data"]

        if action == "reserve":
            await pull("lots", {body["lot_id"]})
        elif action == "release":
            await pull("reservations", {body["reservation_id"]})
            await pull("lots", {row["lot_id"] for row in doc["reservations"].values()})
        elif action == "approve":
            await pull("orders", {identity("production", body["job_id"])})
            await pull("lots", {row["lot_id"] for row in body["stock"]})
        elif action in _ORDER_ACTIONS:
            await pull("orders", {body["order_id"]})
            for order in doc["orders"].values():
                if "manifest" in order:
                    order["runs"] = {}
            # A partial run can address only the lots in its submitted cuts.
            rows = (body["cuts"] if action == "record_run" else
                    (row for order in doc["orders"].values() for row in order["stock"])
                    if action in ("complete", "cancel") else ())
            await pull("lots", {row["lot_id"] for row in rows})

        sale_ids = {row["sale_id"] for row in doc["orders"].values() if row.get("sale_id")}
        if body.get("sale_id"):
            sale_ids.add(body["sale_id"])
        await pull("sales", sale_ids)
        if "sale" in body:
            await pull("customers", {body["sale"]["customer_id"]})
        return doc, existing

    async def _archive(self, marker, session):
        through = marker["archived_through"]
        if marker["ledger_revision"] - through < 2 * inventory_archive.BLOCK:
            return through
        rows = await self.records.find(scoped(self.org, "receipt", ordinal={"$gt": through}),
            session=session).sort("ordinal", 1).limit(inventory_archive.BLOCK).to_list(inventory_archive.BLOCK)
        entries = {row["key"]: row["data"] for row in rows}
        if [row["ordinal"] for row in rows] != list(range(through+1, through+1+inventory_archive.BLOCK)):
            raise HTTPException(503, "Inventory movement sequence needs reconciliation")
        block = inventory_archive.segment(self.org, through+1, entries)
        observed = await self.owner.archive.find_one({"_id": block["_id"], "org_id": self.org}, session=session)
        if observed is None:
            await self.owner.archive.insert_one(block, session=session)
        elif observed != block:
            raise HTTPException(503, "Inventory archive cannot be confirmed")
        await self.records.delete_many(scoped(self.org, "receipt", key={"$in": list(entries)}), session=session)
        return block["last"]

    async def commit(self, action, movement_id, fingerprint, command, prepare, transition):
        payload = None

        async def write(session):
            nonlocal payload
            current = await self.marker(session)
            prior = await self.receipt(current, movement_id, session)
            if prior:
                return self.owner.replay(prior, fingerprint)
            before = current["ledger_revision"]
            if command.get("expected_revision") not in (None, before):
                raise HTTPException(409, "Inventory changed, refresh and retry")
            if payload is None:
                payload = await prepare() if prepare else command
            # Acquire the tenant's history sequence before touching any domain
            # rows. Write conflicts are retried by the driver's transaction.
            revision = before + 1
            await self.owner.c.update_one(self.root, {"$set": {"ledger_revision": revision}}, session=session)
            through = await self._archive(current, session)
            doc, existing = await self._state(action, payload, session)
            changes = transition(doc, movement_id, action, payload)
            response = {"id": movement_id, "action": action, "revision": revision,
                        "at": datetime.now(timezone.utc).isoformat(), **changes}
            receipt = {"actor": self.owner.actor, "request_hash": fingerprint, "response": response}
            immutable = [record(self.org, "receipt", movement_id, receipt, revision)]
            for key, order in doc["orders"].items():
                if "manifest" in order:
                    _, executed = progress(order)
                    for run_id, run in order.pop("runs").items():
                        if "_executed" in order:
                            executed.update({(row["pattern_id"], row["lot_id"]): row["repetitions"]
                                             for row in run["cuts"]})
                        immutable.append(record(self.org, "runs", run_id, run, revision, order_id=key))
                    order["_executed"] = cuts(executed)
            writes = []
            for kind in DOMAINS:
                for key, data in doc[kind].items():
                    ordinal = existing.get((kind, key))
                    item = record(self.org, kind, key, data, revision if ordinal is None else ordinal)
                    if len(BSON.encode(item)) > 8 * 1024 * 1024:
                        raise HTTPException(503, "Inventory record exceeds the maximum size")
                    writes.append(ReplaceOne(scoped(self.org, kind, key=key), item, upsert=True))
            if writes:
                await self.records.bulk_write(writes, session=session)
            await self.records.insert_many(immutable, session=session)
            if through != current["archived_through"]:
                await self.owner.c.update_one(self.root, {"$set": {"archived_through": through}}, session=session)
            return response
        return await self.transaction(write)

    async def migrate(self, *, rollback=False):
        """Explicit operator transition. A v1 writer has no matching revision after cutover."""
        from inventory import valid_inventory

        database = self.owner.c.database
        hello = await database.client.admin.command("hello")
        if not hello.get("setName") or not hello.get("isWritablePrimary"):
            raise HTTPException(503, "Partitioned inventory requires a writable replica set")

        async def convert(session):
            if not await database.organizations.find_one({"id": self.org}, {"id": 1}, session=session):
                raise HTTPException(404, "Organization not found")
            current = await self.owner.c.find_one(self.root, session=session)
            if current is not None and current.get("partition") not in (None, VERSION):
                raise HTTPException(503, "Inventory layout is not supported")
            snapshot = await self.one("migration", "source", session)
            if rollback:
                if current is None or current.get("partition") != VERSION or snapshot is None:
                    raise HTTPException(409, "No partitioned inventory migration to roll back")
                if current["ledger_revision"] != current["cutover_revision"]:
                    raise HTTPException(409, "Inventory received writes after cutover; restore with a compatible reader")
                await self.records.delete_many({"org_id": self.org}, session=session)
                if snapshot["data"] is None:
                    await self.owner.c.delete_one(self.root, session=session)
                else:
                    await self.owner.c.replace_one(self.root, snapshot["data"], session=session)
                return {"partition": 1, "revision": current["cutover_revision"]}
            if current and current.get("partition") == VERSION:
                return {"partition": VERSION, "revision": current["ledger_revision"]}
            if snapshot is not None or await self.records.find_one({"org_id": self.org}, session=session):
                raise HTTPException(503, "Unowned inventory records require reconciliation")
            revision = current["revision"] if current is not None else 0
            through = current.get("archived_through", 0) if current is not None else 0
            if current is not None:
                movements = dict(current["movements"])
                for order in current["orders"].values():
                    for key in (*order.get("runs", {}), *order.get("accounting", {}).get("adjustments", {})):
                        if key not in movements:
                            receipt = await inventory_archive.archived_receipt(
                                self.owner.archive, self.org, through, key, session=session)
                            if receipt:
                                movements[key] = receipt
                if (not valid_inventory(current, movements)
                        or not await inventory_archive.migration_archive_fence(self.owner.archive, current, session)):
                    raise HTTPException(503, "Inventory migration requires a reconciled source")
            marker = {**self.root, "partition": VERSION, "ledger_revision": revision,
                      "cutover_revision": revision, "archived_through": through}
            await self.owner.c.replace_one(self.root, marker, upsert=True, session=session)
            entries = [record(self.org, "migration", "source", current, 0)]
            if current is not None:
                for kind in DOMAINS:
                    for ordinal, (key, data) in enumerate(current.get(kind, {}).items()):
                        if kind == "orders" and "manifest" in data:
                            data = dict(data)
                            _, executed = progress(data)
                            for run_id, run in data.pop("runs").items():
                                entries.append(record(self.org, "runs", run_id, run,
                                    movements[run_id]["response"]["revision"], order_id=key))
                            data["_executed"] = cuts(executed)
                        entries.append(record(self.org, kind, key, data, -1_000_000 + ordinal))
                for key, data in current["movements"].items():
                    entries.append(record(self.org, "receipt", key, data, data["response"]["revision"]))
            await self.records.insert_many(entries, session=session)
            return {"partition": VERSION, "revision": revision}
        return await self.transaction(convert)


def restored_inventory(database, marker):
    """Rebuild a reconciliation view offline, checking the derived progress cache."""
    org = marker["org_id"]
    if (marker.get("partition") != VERSION or marker["_id"] != org or "revision" in marker
            or not 0 <= marker["cutover_revision"] <= marker["ledger_revision"]):
        raise ValueError("Invalid partition marker")
    doc = {"_id": org, "org_id": org, "revision": marker["ledger_revision"],
           "archived_through": marker["archived_through"], "movements": {}, **{kind: {} for kind in DOMAINS}}
    runs = {}
    migration = None
    for row in database[COLLECTION].find({"org_id": org}):
        kind, key, data = row["kind"], row["key"], row["data"]
        if row["_id"] != record(org, kind, key, data, row["ordinal"])["_id"]:
            raise ValueError("Partitioned entity identity mismatch")
        if kind == "receipt":
            if row["ordinal"] != data["response"]["revision"]:
                raise ValueError("Invalid receipt sequence")
            doc["movements"][key] = data
        elif kind == "runs":
            runs.setdefault(row["order_id"], {})[key] = row
        elif kind == "migration" and key == "source":
            migration = row
        else:
            doc[kind][key] = data
    if (migration is None or (migration["data"] or {}).get("revision", 0) != marker["cutover_revision"]
            or (migration["data"] is not None and migration["data"]["org_id"] != org)):
        raise ValueError("Invalid partition cutover source")
    for key, order in doc["orders"].items():
        if "manifest" in order:
            stored = order.pop("_executed")
            stored_runs = runs.pop(key, {})
            order["runs"] = {run_id: row["data"] for run_id, row in stored_runs.items()}
            for run_id, row in stored_runs.items():
                receipt = inventory_archive.ReceiptLookup(database.inventory_archive, doc)[run_id]
                if row["ordinal"] != receipt["response"]["revision"]:
                    raise ValueError("Invalid production run sequence")
            if {(row["pattern_id"], row["lot_id"]): row["repetitions"] for row in stored} != progress(order)[1]:
                raise ValueError("Invalid derived production progress")
    if runs:
        raise ValueError("Orphan partitioned production run")
    return doc
