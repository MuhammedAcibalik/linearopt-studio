"""Prepared immutable segments become visible only via the inventory watermark."""
from hashlib import sha256

from bson import BSON
from fastapi import HTTPException
from pymongo import ReadPreference
from pymongo.errors import PyMongoError
from pymongo.read_concern import ReadConcern

from job_store import DURABLE
from production import identity

COLLECTION = "inventory_archive"
BLOCK = 256


def collection(database):
    return database[COLLECTION].with_options(
        write_concern=DURABLE, read_concern=ReadConcern("majority"), read_preference=ReadPreference.PRIMARY,
    )


def segment(org, first, rows):
    last = first + len(rows) - 1
    doc = {"_id": identity("inventory-archive", org, first), "org_id": org, "first": first,
           "last": last, "receipt_ids": list(rows), "rows": rows}
    return {**doc, "digest": sha256(BSON.encode(doc)).hexdigest()}


async def prepare(archive, snapshot):
    first = snapshot.get("archived_through", 0) + 1
    keys = sorted(snapshot["movements"], key=lambda key: snapshot["movements"][key]["response"]["revision"])[:BLOCK]
    rows = {key: snapshot["movements"][key] for key in keys}
    expected = segment(snapshot["org_id"], first, rows)
    try:
        await archive.update_one({"_id": expected["_id"]}, {"$setOnInsert": expected}, upsert=True)
    except PyMongoError:
        # The immutable segment may have been written despite a lost reply.
        pass
    observed = await archive.find_one({"_id": expected["_id"], "org_id": snapshot["org_id"]})
    if observed != expected:
        raise HTTPException(503, "Inventory archive cannot be confirmed")
    snapshot["archived_through"] = expected["last"]
    for key in keys:
        del snapshot["movements"][key]


async def archived_receipt(archive, org, through, movement_id):
    if not through:
        return None
    row = await archive.find_one({"org_id": org, "receipt_ids": movement_id, "last": {"$lte": through}},
                                 {f"rows.{movement_id}": 1})
    return row["rows"][movement_id] if row else None


def valid_segments(database, inventory):
    """Validate committed ranges without materializing an unbounded tenant history."""
    org, through = inventory["org_id"], inventory.get("archived_through", 0)
    first = 1
    collection = database[COLLECTION]
    for stored in collection.find({"org_id": org}).sort("first", 1):
        rows = stored["rows"]
        if (stored != segment(org, first, rows) or len(rows) != BLOCK
                or [row["response"]["revision"] for row in rows.values()] != list(range(first, first + BLOCK))
                or any(row["response"]["id"] != key or not row["actor"] for key, row in rows.items())):
            return False
        if first > through:
            # A crash between prepare and CAS leaves at most the next block.
            return (first == through + 1
                    and all(inventory["movements"].get(key) == val for key, val in rows.items())
                    and not collection.find_one({"org_id": org, "first": {"$gt": first}}, {"_id": 1}))
        if stored["last"] > through:
            return False
        first += BLOCK
    return first == through + 1


class ReceiptLookup:
    def __init__(self, collection, inventory):
        self.collection = collection
        self.inventory = inventory

    def __getitem__(self, key):
        if key in self.inventory["movements"]:
            return self.inventory["movements"][key]
        row = self.collection.find_one(
            {"org_id": self.inventory["org_id"], "receipt_ids": key,
             "last": {"$lte": self.inventory.get("archived_through", 0)}},
            {f"rows.{key}": 1},
        )
        if not row:
            raise KeyError(key)
        return row["rows"][key]
