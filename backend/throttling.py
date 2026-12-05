"""Distributed admission throttles, distinct from paid-plan entitlements.

Fixed server-time windows; retry charges are idempotent per submission identity.
Only hashes/opaque nonces are persisted. No user/tenant identifiers are metric
labels. Expiry is two windows after last use, never an optimization key expiry.
"""
from hashlib import sha256
from datetime import datetime, timezone

from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from job_store import DURABLE, lease_deadline, literal


class Throttle:
    def __init__(self, database):
        self.c = database.submission_throttles.with_options(write_concern=DURABLE)

    def take(self, subject, scope, limit, window_s=60, identity=None, *, session=None):
        options = {"session": session} if session is not None else {}
        bid = sha256((scope + "\0" + subject).encode()).hexdigest()
        for _ in range(3):
            try:
                self.c.update_one({"id": bid}, {"$setOnInsert": {"id": bid, "count": 0, "seen": [],
                    "window_at": datetime(1970, 1, 1, tzinfo=timezone.utc)}}, upsert=True, **options)
            except DuplicateKeyError:
                if session is not None:
                    raise
            elapsed = {"$gte": ["$$NOW", {"$dateAdd": {"startDate": "$window_at", "unit": "second", "amount": window_s}}]}
            seen = {"$in": [literal(identity), "$seen"]} if identity else False
            allowed = {"$or": [elapsed, seen, {"$lt": ["$count", limit]}]}
            fresh_seen = [identity] if identity else []
            result = self.c.find_one_and_update({"id": bid, "$expr": allowed}, [{"$set": {
                "count": {"$cond": [elapsed, 1, {"$cond": [seen, "$count", {"$add": ["$count", 1]}]}]},
                "seen": {"$cond": [elapsed, literal(fresh_seen), {"$cond": [seen, "$seen",
                    {"$concatArrays": ["$seen", literal(fresh_seen)]}]}]},
                "window_at": {"$cond": [elapsed, "$$NOW", "$window_at"]},
                "expires_at": lease_deadline(window_s * 2000)}}], return_document=ReturnDocument.AFTER, **options)
            if result:
                return
            if self.c.find_one({"id": bid}, {"id": 1}, **options):
                import telemetry
                telemetry.increment("rate_limited")
                raise HTTPException(429, "Request rate limit reached; retry later with the same key", headers={"Retry-After": str(window_s)})
        raise HTTPException(503, "Request throttle unavailable; retry the same idempotency key")
