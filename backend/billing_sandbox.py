"""Local signed subscription reconciliation with no entitlement write authority."""
from hashlib import sha256
from hmac import compare_digest, new as mac
import json
import re
from time import time
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from pymongo import ReadPreference
from pymongo.errors import DuplicateKeyError, PyMongoError
from pymongo.read_concern import ReadConcern

from job_store import DURABLE

MAX_EVENTS = 1024


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    event_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    sequence: int = Field(strict=True, ge=1, le=MAX_EVENTS)
    kind: Literal["activate", "renew", "payment_failed", "grace_expired", "refund", "cancel"]
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    amount_minor: int = Field(strict=True, ge=0, le=10**12)


def verify_signature(key, signature, body):
    match = re.fullmatch(r"t=([0-9]{1,12}),v1=([a-f0-9]{64})", signature)
    return bool(match and abs(time() - int(match[1])) <= 300
                and compare_digest(mac(key.encode(), match[1].encode() + b"." + body, sha256).hexdigest(), match[2]))


def apply_event(doc, event):
    state, kind, amount = doc["state"], event["kind"], event["amount_minor"]
    if doc["currency"] not in (None, event["currency"]):
        return False
    if kind in ("activate", "renew"):
        allowed = ("pending", "expired") if kind == "activate" else ("active", "past_due")
        if state not in allowed or amount == 0:
            return False
        doc.update(state="active", currency=event["currency"], paid_minor=doc["paid_minor"] + amount)
    elif kind == "refund":
        if not 0 < amount <= doc["paid_minor"] - doc["refunded_minor"]:
            return False
        doc["refunded_minor"] += amount
    elif amount or doc["currency"] is None:
        return False
    elif kind == "payment_failed" and state == "active":
        doc["state"] = "past_due"
    elif kind == "grace_expired" and state == "past_due":
        doc["state"] = "expired"
    elif kind == "cancel" and state in ("active", "past_due", "expired"):
        doc["state"] = "cancelled"
    else:
        return False
    return True


def digest_event(payload):
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def valid_ledger(doc):
    """Replay the signed-sandbox receipt book during offline reconciliation."""
    try:
        events = doc["events"]
        if doc["revision"] != len(events) or len(events) > MAX_EVENTS:
            return False
        ordered = {}
        state = {"state": "pending", "currency": None, "paid_minor": 0, "refunded_minor": 0}
        cursor = 0
        for event_id, row in events.items():
            event = Event.model_validate(row["payload"])
            slot = str(event.sequence)
            if (event.event_id != event_id or event.account != doc["account"] or slot in ordered
                    or row["digest"] != digest_event(event.model_dump())):
                return False
            ordered[slot] = event_id
        if ordered != doc["sequence_ids"]:
            return False
        while key := ordered.get(str(cursor + 1)):
            row = events[key]
            expected = "applied" if apply_event(state, row["payload"]) else "rejected"
            if row["status"] != expected:
                return False
            cursor += 1
        return (doc["cursor"] == cursor and all(doc[key] == value for key, value in state.items())
                and all(events[key]["status"] == "buffered" for slot, key in ordered.items() if int(slot) > cursor))
    except (KeyError, TypeError, ValueError):
        return False


async def accept(database, org, event):
    collection = database.billing_sandbox.with_options(
        write_concern=DURABLE, read_concern=ReadConcern("majority"), read_preference=ReadPreference.PRIMARY,
    )
    payload = event.model_dump()
    digest = digest_event(payload)
    for _ in range(12):
        doc = await collection.find_one({"_id": org})
        if not doc:
            doc = {"_id": org, "account": event.account, "revision": 0, "cursor": 0, "state": "pending",
                   "currency": None, "paid_minor": 0, "refunded_minor": 0,
                   "events": {}, "sequence_ids": {}}
        if doc["account"] != event.account:
            raise HTTPException(409, "Sandbox account changed")
        revision = doc["revision"]
        prior = doc["events"].get(event.event_id)
        if prior:
            if prior["digest"] != digest:
                raise HTTPException(409, "Sandbox event id already identifies different content")
            return {"revision": revision, "cursor": doc["cursor"], "state": doc["state"], "event": prior["status"]}
        slot = str(event.sequence)
        if slot in doc["sequence_ids"]:
            raise HTTPException(409, "Sandbox sequence already assigned")
        doc["sequence_ids"][slot] = event.event_id
        doc["events"][event.event_id] = {"digest": digest, "payload": payload, "status": "buffered"}
        while next_id := doc["sequence_ids"].get(str(doc["cursor"] + 1)):
            pending = doc["events"][next_id]
            pending["status"] = "applied" if apply_event(doc, pending["payload"]) else "rejected"
            doc["cursor"] += 1
        doc["revision"] += 1
        try:
            if revision:
                result = await collection.replace_one({"_id": org, "revision": revision}, doc)
                if not result.matched_count:
                    continue
            else:
                await collection.insert_one(doc)
        except DuplicateKeyError:
            continue
        except PyMongoError:
            raise HTTPException(503, "Sandbox write outcome unavailable, retry the same signed event") from None
        return {"revision": doc["revision"], "cursor": doc["cursor"],
                "state": doc["state"], "event": doc["events"][event.event_id]["status"]}
    raise HTTPException(409, "Sandbox subscription changed concurrently")
