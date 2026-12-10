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
PAID_TRANSITIONS = {"activate": {"pending", "trial", "expired"},
                    "renew": {"active", "past_due", "grace"},
                    "resume": {"suspended"}}
STATE_TRANSITIONS = {
    ("active", "payment_failed"): "past_due",
    ("past_due", "enter_grace"): "grace",
    ("trial", "grace_expired"): "expired",
    ("past_due", "grace_expired"): "expired",
    ("grace", "grace_expired"): "expired",
    ("trial", "suspend"): "suspended",
    ("active", "suspend"): "suspended",
    ("past_due", "suspend"): "suspended",
    ("grace", "suspend"): "suspended",
}
STATES = frozenset({"pending", "trial", "active", "past_due", "grace", "suspended", "cancelled", "expired"})


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    event_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    sequence: int = Field(strict=True, ge=1, le=MAX_EVENTS)
    kind: Literal["activate", "renew", "payment_failed", "grace_expired", "refund", "cancel",
                  "trial_started", "enter_grace", "suspend", "chargeback", "resume"]
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    amount_minor: int = Field(strict=True, ge=0, le=10**12)
    valid_until_epoch_s: int | None = Field(default=None, strict=True, ge=1, le=4102444800)


def verify_signature(key, signature, body):
    match = re.fullmatch(r"t=([0-9]{1,12}),v1=([a-f0-9]{64})", signature)
    return bool(match and abs(time() - int(match[1])) <= 300
                and compare_digest(mac(key.encode(), match[1].encode() + b"." + body, sha256).hexdigest(), match[2]))


def apply_event(doc, event):
    state, kind, amount = doc["state"], event["kind"], event["amount_minor"]
    expires = event.get("valid_until_epoch_s")
    if doc["currency"] not in (None, event["currency"]):
        return False
    timed = {"trial_started", "enter_grace"}
    if (kind in timed and expires is None) or (expires is not None and kind not in timed | PAID_TRANSITIONS.keys()):
        return False
    if kind in PAID_TRANSITIONS:
        if (state not in PAID_TRANSITIONS[kind] or amount == 0
                or (doc.get("valid_until_epoch_s") is not None and expires is None)):
            return False
        doc.update(state="active", currency=event["currency"], paid_minor=doc["paid_minor"] + amount)
        doc.pop("valid_until_epoch_s", None)
    elif kind in ("refund", "chargeback"):
        disputed = doc.get("chargeback_minor", 0)
        if not 0 < amount <= doc["paid_minor"] - doc["refunded_minor"] - disputed:
            return False
        if kind == "refund":
            doc["refunded_minor"] += amount
        else:
            doc["chargeback_minor"] = disputed + amount
            if state not in ("cancelled", "expired"):
                doc["state"] = "suspended"
    elif amount:
        return False
    elif kind == "trial_started" and state == "pending":
        doc.update(state="trial", currency=event["currency"])
    elif next_state := STATE_TRANSITIONS.get((state, kind)):
        doc["state"] = next_state
    elif kind == "cancel" and state in STATES - {"pending", "cancelled"}:
        doc["state"] = "cancelled"
    else:
        return False
    if expires is not None:
        doc["valid_until_epoch_s"] = expires
    return True


def public_state(doc, now):
    """Source-scoped status with no provider account, money or entitlement authority."""
    raw = doc["state"]
    expires = doc.get("valid_until_epoch_s")
    if raw not in STATES or (expires is not None and (not isinstance(expires, int) or isinstance(expires, bool))):
        raise HTTPException(503, "Sandbox subscription requires reconciliation")
    effective = "expired" if raw in {"trial", "active", "grace"} and expires is not None and now >= expires else raw
    return {"state": effective, "ledger_state": raw, "revision": doc["revision"], "valid_until_epoch_s": expires}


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
                    or row["digest"] != digest_event(event.model_dump(exclude_none=True))):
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
                and doc.get("valid_until_epoch_s") == state.get("valid_until_epoch_s")
                and doc.get("chargeback_minor", 0) == state.get("chargeback_minor", 0)
                and all(events[key]["status"] == "buffered" for slot, key in ordered.items() if int(slot) > cursor))
    except (KeyError, TypeError, ValueError):
        return False


async def accept(database, org, event):
    collection = database.billing_sandbox.with_options(
        write_concern=DURABLE, read_concern=ReadConcern("majority"), read_preference=ReadPreference.PRIMARY,
    )
    payload = event.model_dump(exclude_none=True)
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
