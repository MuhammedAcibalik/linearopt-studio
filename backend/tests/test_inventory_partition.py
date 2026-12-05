"""Real replica-set tests. The dedicated fixture is never a running user database."""
import asyncio
from collections import Counter
import os
from types import SimpleNamespace
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import HTTPException
from pymongo import AsyncMongoClient, MongoClient
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.errors import AutoReconnect
import pytest

from inventory import InventoryStore, valid_inventory
from inventory_archive import ReceiptLookup, valid_segments
from inventory_partition import COLLECTION, PartitionedInventory, restored_inventory
from storage_schema import INDEXES

URI = os.getenv("INVENTORY_REPLICA_TEST_URI", "mongodb://127.0.0.1:27028/?replicaSet=lo017")
if urlsplit(URI).hostname not in {"127.0.0.1", "localhost"} or urlsplit(URI).port != 27028:
    raise RuntimeError("Inventory replica tests require the dedicated local replica set")
pytestmark = pytest.mark.skipif(os.getenv("RUN_INVENTORY_REPLICA_TESTS") != "1",
                               reason="explicit isolated replica-set qualification lane")


async def qualify(scenario):
    name = "linearopt_authz_test_rs_" + uuid4().hex[:20]
    async with AsyncMongoClient(URI, serverSelectionTimeoutMS=4000) as client:
        db = client[name]
        with MongoClient(URI, serverSelectionTimeoutMS=4000) as reader:
            try:
                for collection in (COLLECTION, "inventory_archive"):
                    await db[collection].create_indexes(INDEXES[collection])
                await db.organizations.insert_many([{"id": "A"}, {"id": "B"}])
                await scenario(db, reader[name])
            finally:
                await client.drop_database(name)


def store(db, org="A", actor="owner"):
    return InventoryStore(db, SimpleNamespace(org_id=org, user_id=actor))


def stock(location, received=4):
    return {"material_id": "M", "stock_id": "profile", "material_code": "M",
            "length_units": 100_000, "received": received, "location": location}


def reconcile(reader):
    snapshot = restored_inventory(reader, reader.inventory.find_one({"_id": "A"}))
    assert valid_segments(reader, snapshot)
    assert valid_inventory(snapshot, ReceiptLookup(reader.inventory_archive, snapshot), max_lots=None)
    return snapshot


def test_atomic_migration_fences_old_writer_and_replays_archived_keys(monkeypatch):
    monkeypatch.setattr("inventory_archive.BLOCK", 4)

    async def case(db, reader):
        tenant = store(db)
        first = await tenant.commit("receive", "seed", stock("A"))
        for i in range(12):
            await tenant.commit("receive", f"old-{i}", stock("A"))
        original = await db.inventory.find_one({"_id": "A"})
        converter = PartitionedInventory(tenant)
        oldest = await db.inventory_archive.find_one({"org_id": "A", "first": 1})
        await db.inventory_archive.update_one({"_id": oldest["_id"]}, {"$set": {"digest": "invalid"}})
        with pytest.raises(HTTPException, match="reconciled source"):
            await converter.migrate()
        assert await db.inventory.find_one({"_id": "A"}) == original
        await db.inventory_archive.replace_one({"_id": oldest["_id"]}, oldest)
        await db.inventory.update_one({"_id": "A"}, {"$inc": {
            f"lots.{first['lot_id']}.received": 1, f"lots.{first['lot_id']}.available": 1}})
        with pytest.raises(HTTPException, match="reconciled source"):
            await converter.migrate()
        await db.inventory.replace_one({"_id": "A"}, original)
        assert await converter.migrate() == {"partition": 2, "revision": original["revision"]}
        assert (await db.inventory.replace_one({"_id": "A", "org_id": "A",
                                               "revision": original["revision"]}, original)).matched_count == 0
        assert await tenant.commit("receive", "seed", stock("A")) == first
        assert (await tenant.movement_page(11, 5))["items"][-1]["id"] == first["id"]
        assert await converter.migrate(rollback=True) == {"partition": 1, "revision": original["revision"]}
        assert await db.inventory.find_one({"_id": "A"}) == original
        await converter.migrate()
        await tenant.commit("receive", "after-cutover", stock("B"))
        with pytest.raises(HTTPException, match="writes after cutover"):
            await converter.migrate(rollback=True)
        assert len(reconcile(reader)["lots"]) == 14
        selector = {"org_id": "A", "kind": "lots", "key": first["lot_id"]}
        reader[COLLECTION].update_one(selector, {"$inc": {"data.received": 1, "data.available": 1}})
        tampered = restored_inventory(reader, reader.inventory.find_one({"_id": "A"}))
        assert valid_inventory(tampered, ReceiptLookup(reader.inventory_archive, tampered), max_lots=None)
        assert not valid_segments(reader, tampered)
        reader[COLLECTION].update_one(selector, {"$inc": {"data.received": -1, "data.available": -1}})
        assert len(reconcile(reader)["lots"]) == 14
        assert (await tenant.page("lots", 12, 2))["items"][-1]["location"] == "B"
        assert (await store(db, "B").page("lots", 0, 50))["total"] == 0

    asyncio.run(qualify(case))


def test_partitioned_multi_lot_atomic_abort_retry_and_immutable_runs(monkeypatch):
    async def case(db, reader):
        tenant = store(db)
        await PartitionedInventory(tenant).migrate()
        first = (await tenant.commit("receive", "first", stock("Rack 1")))["lot_id"]
        second = (await tenant.commit("receive", "second", stock("Rack 2")))["lot_id"]
        rows = [{"lot_id": key, "stock_code": "S", "quantity": 2, "material_code": "M",
                 "length_units": 100_000, "remnants": []} for key in (first, second)]
        manifest = [{"pattern_id": "P", "lot_id": key, "repetitions": 2} for key in (first, second)]
        approval = {"job_id": "J", "project_id": None, "stock": rows, "manifest": manifest, "runs": {},
                    "patterns": {"P": {"stock_code": "S", "counts": {"part": 1},
                                       "remnant_units": 20_000, "repetitions": 4}}}
        other = store(db, "B")
        await PartitionedInventory(other).migrate()
        with pytest.raises(HTTPException, match="Inventory record not found"):
            await other.commit("approve", "cross-tenant", approval)
        method = AsyncCollection.insert_many
        faulted = False

        async def interrupted(collection, *args, **kwargs):
            nonlocal faulted
            if collection.name == COLLECTION and not faulted:
                faulted = True
                await method(collection, *args, **kwargs)
                raise AutoReconnect("test transaction interruption before commit")
            return await method(collection, *args, **kwargs)

        with monkeypatch.context() as injection:
            injection.setattr(AsyncCollection, "insert_many", interrupted)
            with pytest.raises(HTTPException, match="transaction unavailable"):
                await tenant.commit("approve", "approve", approval)
        assert faulted
        assert not (await tenant.page("orders", 0, 100))["items"]
        assert {row["reserved"] for row in (await tenant.page("lots", 0, 100))["items"]} == {0}
        order = (await tenant.commit("approve", "approve", approval))["order_id"]
        request = {"order_id": order, "cuts": [{**manifest[0], "repetitions": 1}], "location": "Remnants"}

        commit = AsyncClientSession.commit_transaction
        lost = False

        async def lost_reply(session):
            nonlocal lost
            result = await commit(session)
            if not lost:
                lost = True
                error = AutoReconnect("test commit reply lost")
                error._add_error_label("UnknownTransactionCommitResult")
                raise error
            return result

        with monkeypatch.context() as injection:
            injection.setattr(AsyncClientSession, "commit_transaction", lost_reply)
            applied = await tenant.commit("record_run", "run-one", request)
        assert lost and await tenant.commit("record_run", "run-one", request) == applied
        assert reconcile(reader)["orders"][order]["actual_bars"] == 1
        await tenant.commit("cancel", "cancel", {"order_id": order})
        doc = reconcile(reader)
        assert doc["orders"][order]["state"] == "cancelled"
        assert Counter(lot["reserved"] for lot in doc["lots"].values()) == {0: 3}
        assert len(doc["orders"][order]["runs"]) == 1
        reader[COLLECTION].update_one({"org_id": "A", "kind": "orders"}, {"$set": {"data._executed": []}})
        with pytest.raises(ValueError, match="derived production progress"):
            restored_inventory(reader, reader.inventory.find_one({"_id": "A"}))

    asyncio.run(qualify(case))
