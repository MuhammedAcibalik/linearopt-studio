"""Durable material audit outbox; only single-document atomic writes are required.

Never log or publicly serialize these events: snapshots include confidential prices.
An archive acknowledgement must precede removal of its outbox event. Retrying any
step is safe, including an unknown write outcome or an acknowledgement lost in transit.
"""
import asyncio
from copy import deepcopy
from hashlib import sha256
import json
from uuid import NAMESPACE_URL, uuid5

from bson import BSON
from fastapi import HTTPException
from pymongo.errors import PyMongoError
from pymongo.write_concern import WriteConcern

DURABLE = WriteConcern(w="majority", j=True)
MAX_PENDING = 64
MAX_DOCUMENT_BYTES = 12 * 1024 * 1024
PRIVATE = {"_id", "history_outbox", "history_protocol"}


def snapshot(doc):
    return {k: deepcopy(v) for k, v in doc.items() if k not in PRIVATE}


def identity(p, mid, key):
    return str(uuid5(NAMESPACE_URL, json.dumps([p.org_id, mid, p.user_id, key])))


def fingerprint(body):
    return sha256(json.dumps(body.model_dump(mode="json", exclude_unset=True), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def event(p, before, after, history_id, request_hash):
    from core import now_iso
    return {"history_id": history_id, "id": after["id"], "org_id": p.org_id,
            "actor_id": p.user_id, "actor_role": p.org_role, "archived_at": now_iso(),
            "request_hash": request_hash, "before": snapshot(before) if before else None,
            "after": snapshot(after), "protocol": 1}


def check_capacity(doc, entry):
    pending = doc.get("history_outbox", [])
    if len(pending) >= MAX_PENDING or len(BSON.encode({**doc, "history_outbox": [*pending, entry]})) > MAX_DOCUMENT_BYTES:
        raise HTTPException(503, "Material history recovery required before further changes")


async def replay(db, current, history_id, request_hash):
    entry = next((e for e in current.get("history_outbox", []) if e["history_id"] == history_id), None)
    if entry is None:
        entry = await db.material_history.find_one({"org_id": current["org_id"], "history_id": history_id}, {"_id": 0})
        # A concurrent drainer may have moved the entry after our material read.
    if entry:
        if entry.get("request_hash") != request_hash:
            raise HTTPException(409, "Idempotency key already used for another material request")
        return entry["after"]
    return None


async def drain(db, org_id, mid):
    materials = db.materials.with_options(write_concern=DURABLE)
    archive = db.material_history.with_options(write_concern=DURABLE)
    doc = await materials.find_one({"org_id": org_id, "id": mid}, {"history_outbox": 1})
    for entry in (doc or {}).get("history_outbox", []):
        # Unique (org_id, history_id) index and setOnInsert keep historical records immutable.
        await archive.update_one({"org_id": org_id, "history_id": entry["history_id"]},
                                 {"$setOnInsert": entry}, upsert=True)
        await materials.update_one({"org_id": org_id, "id": mid},
                                   {"$pull": {"history_outbox": {"history_id": entry["history_id"]}}})


async def try_drain(db, org_id, mid):
    try:
        await drain(db, org_id, mid)
        return "archived"
    except PyMongoError:
        # The change AND its actor/before/after history already committed together.
        return "pending"


async def recover(db):
    count = 0
    async for doc in db.materials.find({"history_outbox.0": {"$exists": True}}, {"org_id": 1, "id": 1}):
        await drain(db, doc["org_id"], doc["id"])
        count += 1
    return count


async def recovery_loop(db):
    import logging
    while True:
        try:
            await recover(db)
        except PyMongoError:
            import telemetry
            telemetry.increment("material_recovery_failure")
            telemetry.safe_event("material_history_recovery_pending")
        await asyncio.sleep(5)
