"""Standalone-MongoDB job ownership and tenant admission protocols.

All execution authority uses primary/server time and a (tenant, job, generation,
execution UUID) predicate. No transaction, worker clock or process-local lock is
part of the ownership proof. Inputs/results are private; never log these records.
"""
from collections import defaultdict, deque
from copy import deepcopy
from hashlib import sha256
from heapq import heapify, heappop, heappush
import json
from math import isfinite
from uuid import NAMESPACE_URL, uuid4, uuid5

from bson import BSON
from fastapi import HTTPException
from pymongo import ReturnDocument, ReadPreference
from pymongo.read_concern import ReadConcern
from pymongo.errors import DuplicateKeyError, PyMongoError
from pymongo.write_concern import WriteConcern

PROTOCOL = 2
ACTIVE = ("RUNNING", "VERIFYING")
NONTERMINAL = ("VALIDATING", "QUEUED", *ACTIVE)
TERMINAL = ("COMPLETED", "FAILED", "CANCELLED", "EXPIRED")
DURABLE = WriteConcern(w="majority", j=True, wtimeout=3000)
ISO_NOW = {"$dateToString": {"date": "$$NOW", "format": "%Y-%m-%dT%H:%M:%S.%LZ"}}


def literal(value):
    return {"$literal": value}


def lease_deadline(milliseconds):
    return {"$dateAdd": {"startDate": "$$NOW", "unit": "millisecond", "amount": milliseconds}}


def usage_settlement(generation, outcome, metrics=None):
    """One private receipt per fenced generation, written with its state transition."""
    metrics = metrics or {}
    path = f"usage_receipts_v1.g{generation}"
    observed = {}
    for field in ("execution_peak_rss_bytes", "hard_memory_peak_bytes", "cgroup_cpu_observed_us",
                  "cgroup_memory_byte_ms_observed", "cgroup_memory_sampled_ms", "result_artifact_bytes"):
        value = metrics.get(field)
        if type(value) is int and 0 <= value < 2**63:
            observed[field] = value
    duration = metrics.get("duration_s")
    if type(duration) in (int, float) and 0 <= duration <= 604800 and isfinite(duration):
        observed["duration_ms"] = round(duration * 1000)
    memory, window = metrics.get("reservation_memory_bytes"), metrics.get("reservation_observed_ms")
    if (type(memory) is int and 0 < memory < 2**63 and type(window) is int
            and 0 <= window <= 604800000 and memory * window < 2**63):
        observed.update(reservation_memory_bytes=memory, reservation_observed_ms=window,
                        reserved_memory_byte_ms=memory * window, reservation_measurement="worker-supervision/v1")
    return {path: {"$mergeObjects": [
        "$" + path, literal(observed),
        {"outcome": literal(outcome), "settled_at": "$$NOW"},
    ]}}


class JobStore:
    def __init__(self, database, lease_ms=30000, max_attempts=2, maintenance=False, *, session=None):
        self.db = database.with_options(write_concern=DURABLE, read_preference=ReadPreference.PRIMARY, read_concern=ReadConcern("majority"))
        self.jobs = self.db.jobs
        self.lease_ms = lease_ms
        self.max_attempts = max_attempts
        self.maintenance = maintenance
        self.session_options = {"session": session} if session is not None else {}

    def initialize_org(self, org_id):
        if not self.maintenance:
            marker = self.db["_linearopt_recovery"].find_one({"_id": "restore"}, {"state": 1}, **self.session_options)
            if marker and marker.get("state") != "ready":
                raise HTTPException(503, "Restore recovery has not completed")
        org = self.db.organizations.find_one({"id": org_id}, {"_id": 0}, **self.session_options)
        if not org:
            raise HTTPException(404, "Workspace not found")
        if "admission_revision" not in org:
            # One-time import; all legacy writers must be stopped during rollout.
            refs = {j["id"]: {"id": j["id"], "legacy": True} for j in self.jobs.find(
                {"org_id": org_id, "state": {"$in": NONTERMINAL}}, {"id": 1}, **self.session_options)}
            if len(BSON.encode({**org, "job_admissions": refs})) > 12 * 1024 * 1024:
                raise HTTPException(503, "Workspace admission storage requires maintenance")
            try:
                self.db.organizations.update_one({"id": org_id, "admission_revision": {"$exists": False}},
                    {"$set": {"job_admissions": refs, "admission_revision": 0, "admission_protocol": PROTOCOL}}, **self.session_options)
            except PyMongoError:
                if self.session_options:
                    raise
                confirmed = self.db.organizations.find_one({"id": org_id}, {"admission_revision": 1}, **self.session_options)
                if not confirmed or "admission_revision" not in confirmed:
                    raise
            org = self.db.organizations.find_one({"id": org_id}, {"_id": 0}, **self.session_options)
        if org.get('admission_protocol',PROTOCOL)!=PROTOCOL:
            raise HTTPException(503,'Workspace admission protocol requires compatible software')
        return org

    def prepare(self, job, request_hash, actor_id=None, *, submitted=None):
        seed = deepcopy(job)
        seed.update(worker_protocol=PROTOCOL, execution_generation=0, admission_id=job["id"])
        try:
            self.db.job_submissions.update_one({"org_id": job["org_id"], "id": job["id"]},
                {"$setOnInsert": {"org_id": job["org_id"], "id": job["id"],
                                  "request_hash": request_hash, "request_hash_version": 3, "job": seed}}, upsert=True, **self.session_options)
        except DuplicateKeyError:
            if self.session_options:
                raise
        except PyMongoError:
            if self.session_options or not self.db.job_submissions.find_one({"org_id": job["org_id"], "id": job["id"]}, **self.session_options):
                raise
        prepared = self.db.job_submissions.find_one({"org_id": job["org_id"], "id": job["id"]}, {"_id": 0}, **self.session_options)
        if not prepared:
            raise HTTPException(503, "Submission outcome unavailable; retry with the same idempotency key")
        original = prepared["job"]
        if actor_id is not None and original.get("financial_input") is not False:
            from policy import PERMS
            org = self.db.organizations.find_one({"id": job["org_id"]}, **self.session_options) or {}
            actor = next((m for m in org.get("members", []) if m["user_id"] == actor_id), {})
            if "cost:read" not in PERMS.get(actor.get("role"), set()):
                # Always deny BEFORE comparing any confidential fingerprint.
                raise HTTPException(403, "Submission identity is not available with current permissions")
        saved_hash = prepared["request_hash"]
        if prepared.get("request_hash_version") != 3:
            saved_hash = legacy_fingerprint(original)
        submitted = job if submitted is None else submitted
        price_mask_changed = False
        if "pricing_status" in original and "pricing_status" in submitted:
            def priced_codes(doc):
                return {row["code"] for row in doc["input"]["stocks"] if "unit_cost" in row}

            price_mask_changed = priced_codes(original) != priced_codes(submitted)
        if saved_hash != request_hash or price_mask_changed:
            raise HTTPException(409, "Idempotency key already identifies a different optimization request")
        return prepared["job"]

    def reserve(self, seed, actor_id=None, financial=False):
        from policy import PERMS, PLANS
        org_id, jid = seed["org_id"], seed["id"]
        for _ in range(30):
            org = self.initialize_org(org_id)
            if jid in org.get("job_admissions", {}):
                return
            if actor_id is not None:
                actor = next((m for m in org.get("members", []) if m["user_id"] == actor_id), {})
                perms = PERMS.get(actor.get("role"), set())
                if "job:run" not in perms or (financial and "cost:read" not in perms):
                    raise HTTPException(403, "Job submission no longer authorized")
            ent = PLANS.get(org.get("plan"))
            if not ent:
                raise HTTPException(503, "Workspace entitlement requires repair")
            if seed["time_limit_s"] > ent["max_time_limit_s"]:
                raise HTTPException(402, "Job time limit exceeds the current plan")
            refs = deepcopy(org.get("job_admissions", {}))
            if len(refs) >= ent["concurrent_jobs"]:
                # Only proven terminal jobs can free capacity; uncertain writes retain reservations.
                if self.release_terminals(org):
                    continue
                raise HTTPException(429, "Concurrent optimization limit of current plan reached")
            refs[jid] = {"id": jid}
            if len(BSON.encode({**org, "job_admissions": refs})) > 12 * 1024 * 1024:
                raise HTTPException(503, "Workspace admission storage requires maintenance")
            try:
                result = self.db.organizations.update_one(
                    {"id": org_id, "admission_revision": org["admission_revision"], "plan": org.get("plan"),
                     "authorization_revision": org.get("authorization_revision", {"$exists": False})},
                    {"$set": {"job_admissions": refs}, "$inc": {"admission_revision": 1}}, **self.session_options)
            except PyMongoError:
                if self.session_options:
                    raise
                current = self.db.organizations.find_one({"id": org_id}, {"job_admissions": 1}, **self.session_options)
                if current and jid in current.get("job_admissions", {}):
                    return
                raise
            if result.matched_count:
                return
        raise HTTPException(409, "Workspace admission changed; retry with the same idempotency key")

    def materialize(self, org_id, jid):
        org = self.initialize_org(org_id)
        if jid not in org.get("job_admissions", {}):
            # A recovery worker may already have materialized, completed and released it.
            return self.jobs.find_one({"org_id": org_id, "id": jid}, {"_id": 0}, **self.session_options)
        existing = self.jobs.find_one({"org_id": org_id, "id": jid}, {"_id": 0}, **self.session_options)
        if existing:
            self._stamp_queue(org_id, jid)
            return self.jobs.find_one({"org_id": org_id, "id": jid}, {"_id": 0}, **self.session_options)
        seed = self.db.job_submissions.find_one({"org_id": org_id, "id": jid}, {"_id": 0}, **self.session_options)
        if not seed:
            raise RuntimeError("Reserved submission payload unavailable")
        self.jobs.update_one({"org_id": org_id, "id": jid}, {"$setOnInsert": seed["job"]}, upsert=True, **self.session_options)
        self._stamp_queue(org_id, jid)
        return self.jobs.find_one({"org_id": org_id, "id": jid}, {"_id": 0}, **self.session_options)

    def _stamp_queue(self, org_id, jid):
        self.jobs.update_one({"org_id": org_id, "id": jid, "state": "QUEUED", "worker_protocol": PROTOCOL, "execution_generation": 0,
                              "queued_at_server": {"$exists": False}},
                             [{"$set": {"queued_at_server": "$$NOW", "submitted_at_server": {"$ifNull": ["$submitted_at_server", "$$NOW"]}}}], **self.session_options)

    def submit(self, job, request_hash, actor_id=None, financial=False):
        self.initialize_org(job["org_id"])
        existing = self.jobs.find_one({"org_id": job["org_id"], "idempotency_key": job["idempotency_key"]}, {"_id": 0}, **self.session_options) \
            if job.get("idempotency_key") else None
        if existing:
            # Legacy identities can predate deterministic IDs and prepared
            # receipts. Bootstrap only from the ORIGINAL immutable input/options.
            if not self.db.job_submissions.find_one({"org_id": existing["org_id"], "id": existing["id"]}, **self.session_options):
                original = {**existing, "financial_input": existing.get("financial_input", True)}
                self.prepare(original, legacy_fingerprint(original))
            self.prepare(existing, request_hash, actor_id, submitted=job)
            return existing
        seed = self.prepare({**job, "financial_input": financial}, request_hash, actor_id)
        if seed.get("project_id") and not self.db.projects.find_one(
                {"org_id": seed["org_id"], "id": seed["project_id"]}, {"id": 1}, **self.session_options):
            raise HTTPException(404, "Not found")
        from policy import PLANS
        org = self.initialize_org(job["org_id"])
        if job["id"] not in org.get("job_admissions", {}) and \
                len(org.get("job_admissions", {})) >= PLANS[org["plan"]]["concurrent_jobs"]:
            self.release_terminals(org)
            org = self.initialize_org(job["org_id"])
            if len(org.get("job_admissions", {})) >= PLANS[org["plan"]]["concurrent_jobs"]:
                raise HTTPException(429, "Concurrent optimization limit of current plan reached")
        self.reserve(seed, actor_id, seed.get("financial_input") is not False)
        result = self.materialize(seed["org_id"], seed["id"])
        if result and result["state"] in TERMINAL:
            self.release(seed["org_id"], seed["id"])
        return result

    def release(self, org_id, jid):
        if not self.jobs.find_one({"org_id": org_id, "id": jid, "state": {"$in": TERMINAL},
                                   "managed_attempt": {"$exists": False}}, {"_id": 1}, **self.session_options):
            return False
        result = self.db.organizations.update_one({"id": org_id, f"job_admissions.{jid}": {"$exists": True}},
            {"$unset": {f"job_admissions.{jid}": ""}, "$inc": {"admission_revision": 1}}, **self.session_options)
        return bool(result.modified_count)

    def release_terminals(self, org):
        released = 0
        for jid in org.get("job_admissions", {}):
            released += int(self.release(org["id"], jid))
        return released

    def migrate_job(self, org_id, jid):
        current = self.jobs.find_one({"id": jid, "org_id": org_id, "state": {"$in": NONTERMINAL},
                                      "worker_protocol": {"$ne": PROTOCOL}}, {"_id": 0})
        if not current:
            return None
        values = {"worker_protocol": PROTOCOL, "execution_generation": {"$ifNull": ["$execution_generation", 0]},
                  "admission_id": literal(jid), "queued_at_server": {"$ifNull": ["$queued_at_server", "$$NOW"]},
                  "attempt": {"$ifNull": ["$attempt", 0]},
                  "execution_id": {"$ifNull": ["$execution_id", {"$concat": ["legacy:", "$id"]}]},
                  "worker_id": {"$ifNull": ["$worker_id", "legacy"]},
                  "lease_until": {"$cond": [{"$in": ["$state", list(ACTIVE)]}, lease_deadline(-1), "$lease_until"]}}
        if current["state"] == "VALIDATING":
            try:
                from optimization.canonical import ProblemIn, canonicalize, InvalidInput, UnsupportedConstraint
                cp = current.get("canonical") or canonicalize(ProblemIn(**current["input"]))
                values.update(canonical=literal(cp), state="QUEUED", queued_at=ISO_NOW)
            except (InvalidInput, UnsupportedConstraint) as exc:
                status = "INVALID_INPUT" if isinstance(exc, InvalidInput) else "UNSUPPORTED_CONSTRAINT"
                values.update(state="COMPLETED", result_status=status, completed_at=ISO_NOW,
                              result=literal({"status": status, "diagnostics": ["Legacy validation rejected"]}))
            except (KeyError, TypeError, ValueError):
                values.update(state="FAILED", result_status="FAILED", completed_at=ISO_NOW,
                              failure_kind="infrastructure", failure_code="legacy_validation_snapshot_invalid")
        return self.jobs.find_one_and_update({"id": jid, "org_id": org_id, "state": current["state"],
                                              "worker_protocol": {"$ne": PROTOCOL}},
                                             [{"$set": values}], return_document=ReturnDocument.AFTER)

    def reconcile(self):
        repaired = released = 0
        for org in self.db.organizations.find({}, {"id": 1}):
            org = self.initialize_org(org["id"])
            for jid in org.get("job_admissions", {}):
                job = self.materialize(org["id"], jid)
                if job and job["state"] not in TERMINAL:
                    migrated = self.migrate_job(org["id"], jid)
                    repaired += 1
                    if migrated and migrated["state"] in TERMINAL:
                        released += int(self.release(org["id"], jid))
                else:
                    released += int(self.release(org["id"], jid))
        return {"admissions_reconciled": repaired, "admissions_released": released}

    def candidates(self, limit=200):
        active = {d["_id"]: d["n"] for d in self.jobs.aggregate([
            {"$match": {"state": {"$in": ACTIVE}}}, {"$group": {"_id": "$org_id", "n": {"$sum": 1}}}])}
        docs = list(self.jobs.find({"state": "QUEUED", "cancel_requested": {"$ne": True}, "worker_protocol": PROTOCOL},
            {"_id": 0, "id": 1, "org_id": 1, "priority": 1, "queued_at": 1, "queued_at_server": 1,
             "execution_generation": 1, "attempt": 1, "worker_protocol": 1, "mode": 1, "solvers": 1,
             "time_limit_s": 1, "canonical.objectives": 1, "canonical.constraints": 1}).sort("queued_at_server", 1).limit(limit))
        def rank(job):
            return -job.get("priority", 0), job["queued_at"], job["id"]

        pending = defaultdict(deque)
        for job in sorted(docs, key=rank):
            pending[job["org_id"]].append(job)
        order = [(active.get(org, 0), *rank(queue[0]), org) for org, queue in pending.items()]
        heapify(order)
        ranked = []
        while order:
            load, _, _, _, org = heappop(order)
            queue = pending[org]
            ranked.append(queue.popleft())
            # Each offered slot counts before ranking the next slot for this
            # tenant. Actual ownership still requires the existing fenced CAS.
            if queue:
                heappush(order, (load+1, *rank(queue[0]), org))
        return ranked

    def claim(self, candidate, worker_id, execution_id=None, managed_job=None):
        execution_id = execution_id or str(uuid4())
        org_id, jid = candidate["org_id"], candidate["id"]
        generation = candidate.get("execution_generation", 0)
        org = self.initialize_org(org_id)
        if jid not in org.get("job_admissions", {}):
            return None
        query = {"org_id": org_id, "id": jid, "state": "QUEUED", "cancel_requested": {"$ne": True},
                 "worker_protocol": PROTOCOL, "execution_generation": generation,
                 "attempt": {"$lt": self.max_attempts}, "queued_at_server": {"$type": "date"}}
        managed = {"managed_attempt": {"provider_job": managed_job, "phase": "prepared"}} if managed_job else {}
        try:
            return self.jobs.find_one_and_update(query, [{"$set": {
                **{key: literal(value) for key, value in managed.items()},
                "state": "RUNNING", "stage": "RUNNING", "worker_id": literal(worker_id),
                "execution_id": literal(execution_id), "execution_generation": {"$add": ["$execution_generation", 1]},
                f"usage_receipts_v1.g{generation + 1}": {"outcome": "claimed", "claimed_at": "$$NOW"},
                "attempt": {"$add": [{"$ifNull": ["$attempt", 0]}, 1]}, "started_at": ISO_NOW,
                "started_at_server": "$$NOW", "queue_wait_ms": {"$dateDiff": {
                    "startDate": "$queued_at_server", "endDate": "$$NOW", "unit": "millisecond"}},
                "age_ms_at_claim": {"$dateDiff": {"startDate": {"$ifNull": ["$submitted_at_server", "$queued_at_server"]},
                    "endDate": "$$NOW", "unit": "millisecond"}},
                "updated_at": ISO_NOW, "lease_until": lease_deadline(self.lease_ms), "last_heartbeat": "$$NOW"}}],
                return_document=ReturnDocument.AFTER, projection={"_id": 0})
        except PyMongoError:
            # A stable claim nonce distinguishes a lost acknowledgement from another owner's claim.
            return self.jobs.find_one({"org_id": org_id, "id": jid, "execution_id": execution_id,
                                      "worker_id": worker_id,
                                      "execution_generation": generation + 1,
                                      "state": {"$in": ACTIVE}, "lease_until": {"$type": "date"},
                                      "$expr": {"$gt": ["$lease_until", "$$NOW"]}}, {"_id": 0})

    def ownership(self, claim, cancelled=False):
        q = {"org_id": claim["org_id"], "id": claim["id"], "worker_protocol": PROTOCOL,
             "execution_generation": claim["execution_generation"], "execution_id": claim["execution_id"],
             "worker_id": claim["worker_id"], "state": {"$in": ACTIVE}, "lease_until": {"$type": "date"},
             "$expr": {"$gt": ["$lease_until", "$$NOW"]}}
        q["cancel_requested"] = True if cancelled else {"$ne": True}
        return q

    def heartbeat(self, claim):
        result = self.jobs.update_one(self.ownership(claim), [{"$set": {
            "lease_until": lease_deadline(self.lease_ms), "last_heartbeat": "$$NOW", "updated_at": ISO_NOW}}])
        if not result.matched_count:
            if not self.jobs.find_one(self.ownership(claim, cancelled=True), {"_id": 1}):
                import telemetry
                telemetry.increment("fence_rejected")
        return bool(result.matched_count)

    def event(self, claim, payload):
        event = deepcopy(payload)
        event.pop("at", None)
        event["execution_generation"] = claim["execution_generation"]
        event["execution_id"] = claim["execution_id"]
        if len(BSON.encode(event)) > 4096:
            return False
        values = {"stage": literal(event.get("stage", "RUNNING")), "updated_at": ISO_NOW}
        if event.get("stage") == "VERIFYING":
            values["state"] = "VERIFYING"
        event_expr = {"$mergeObjects": [literal(event), {"at": ISO_NOW}]}
        values["events"] = {"$slice": [{"$concatArrays": [{"$ifNull": ["$events", []]}, [event_expr]]}, -200]}
        return bool(self.jobs.update_one(self.ownership(claim), [{"$set": values}]).matched_count)

    def finish(self, claim, result, metrics=None):
        state = "CANCELLED" if result.get("status") == "CANCELLED" else "COMPLETED"
        q = self.ownership(claim)
        values = {"state": state, "result": literal(result), "result_status": literal(result["status"]),
                  "completed_at": ISO_NOW, "updated_at": ISO_NOW, "execution_metrics": literal(metrics or {}),
                  **usage_settlement(claim["execution_generation"], state.lower(), metrics),
                  "completion_latency_ms": {"$dateDiff": {"startDate": {"$ifNull": ["$submitted_at_server", {"$ifNull": ["$queued_at_server", "$$NOW"]}]}, "endDate": "$$NOW", "unit": "millisecond"}}}
        changed = self.jobs.update_one(q, [{"$set": values}, {"$unset": "lease_until"}]).matched_count
        if changed:
            self.release(claim["org_id"], claim["id"])
        else:
            import telemetry
            telemetry.increment("fence_rejected")
        return bool(changed)

    def acknowledge_cancel(self, claim, metrics=None):
        query = self.ownership(claim, cancelled=True)
        # User-authorized terminal cancellation is safe even after expiry, provided
        # the exact execution is still current. It can never affect generation N+1.
        query.pop("$expr")
        query.pop("lease_until")
        changed = self.jobs.update_one(query, [{"$set": {
            "state": "CANCELLED", "result_status": "CANCELLED", "completed_at": ISO_NOW, "updated_at": ISO_NOW,
            "execution_metrics": literal(metrics or {}),
            **usage_settlement(claim["execution_generation"], "cancelled", metrics),
            "cancellation_latency_ms": {"$dateDiff": {"startDate": "$cancel_requested_at", "endDate": "$$NOW", "unit": "millisecond"}}}},
            {"$unset": "lease_until"}]).matched_count
        if changed:
            self.release(claim["org_id"], claim["id"])
        return bool(changed)

    def fail(self, claim, code, retryable=False, metrics=None):
        retry = retryable and claim.get("attempt", 0) < self.max_attempts
        if claim.get("managed_attempt") and retry:
            # Keep the generation reserved until the provider confirms termination.
            query = self.ownership(claim)
            return bool(self.jobs.update_one(query, [{"$set": {
                "lease_until": "$$NOW", "failure_code": literal(code),
                "execution_metrics": literal(metrics or {}),
                **usage_settlement(claim["execution_generation"], "awaiting_provider", metrics),
            }}]).matched_count)
        values = {"state": "QUEUED" if retry else "FAILED", "updated_at": ISO_NOW,
                  "failure_kind": "infrastructure", "failure_code": literal(code),
                  **usage_settlement(claim["execution_generation"], "retry" if retry else "failed", metrics),
                  "execution_metrics": literal(metrics or {})}
        if retry:
            values.update(queued_at=ISO_NOW, queued_at_server="$$NOW", stage="RETRYING")
        else:
            values.update(completed_at=ISO_NOW, result_status="FAILED",
                          result=literal({"status": "FAILED", "diagnostics": [code]}))
        query = self.ownership(claim)
        update = [{"$set": values}, {"$unset": "lease_until"}]
        changed = self.jobs.update_one(query, update).matched_count
        if not changed and code != "ownership_lost":
            # This is conditional recovery, not expired result-publication authority.
            # Cleanup/DB latency may outlast the lease; preserve a known infrastructure
            # outcome only if no replacement has acquired the job in the meantime.
            expired = {**query, "lease_until": {"$type": "date"},
                       "$expr": {"$lte": ["$lease_until", "$$NOW"]}}
            changed = self.jobs.update_one(expired, update).matched_count
        if changed and not retry:
            self.release(claim["org_id"], claim["id"])
        return bool(changed)

    def cancel(self, org_id, jid, projection=None):
        projection = projection or {"_id": 0}
        job = self.jobs.find_one_and_update({"org_id": org_id, "id": jid, "state": {"$in": NONTERMINAL}},
            [{"$set": {"cancel_requested": True, "cancel_requested_at": {"$ifNull": ["$cancel_requested_at", "$$NOW"]}, "updated_at": ISO_NOW,
                "state": {"$cond": [{"$in": ["$state", ["VALIDATING", "QUEUED"]]}, "CANCELLED", "$state"]}}},
             {"$set": {"result_status": {"$cond": [{"$eq": ["$state", "CANCELLED"]}, "CANCELLED", "$result_status"]},
                       "completed_at": {"$cond": [{"$eq": ["$state", "CANCELLED"]}, ISO_NOW, "$completed_at"]}}}],
            return_document=ReturnDocument.AFTER, projection=projection)
        job = job or self.jobs.find_one({"org_id": org_id, "id": jid}, projection)
        if not job:
            raise HTTPException(404, "Not found")
        if job["state"] in TERMINAL:
            self.release(org_id, jid)
        return job

    def recover(self):
        recovered = exhausted = cancelled = 0
        query = {"state": {"$in": ACTIVE}, "worker_protocol": PROTOCOL, "managed_attempt": {"$exists": False},
                 "lease_until": {"$type": "date"},
                 "$expr": {"$lte": ["$lease_until", "$$NOW"]}}
        for claim in self.jobs.find(query, {"_id": 0}):
            q = {**query, "org_id": claim["org_id"], "id": claim["id"],
                 "execution_generation": claim["execution_generation"], "execution_id": claim["execution_id"]}
            stop = claim.get("cancel_requested", False)
            end = stop or claim.get("attempt", 0) >= self.max_attempts
            state = "CANCELLED" if stop else "FAILED" if end else "QUEUED"
            # Cancellation is part of the same predicate as recovery, so a fresh request cannot be lost.
            q["cancel_requested"] = True if stop else {"$ne": True}
            values = {"state": state, "updated_at": ISO_NOW, "stage": "RECOVERED",
                      **usage_settlement(claim["execution_generation"], "lease_expired")}
            if end:
                values.update(result_status=state, completed_at=ISO_NOW,
                              failure_kind="infrastructure", failure_code="lease_retry_exhausted" if not stop else "cancelled")
            else:
                values["queued_at"] = ISO_NOW
                values["queued_at_server"] = "$$NOW"
            changed = self.jobs.update_one(q, [{"$set": values}, {"$unset": "lease_until"}]).matched_count
            if changed:
                cancelled += int(stop)
                exhausted += int(end and not stop)
                recovered += int(not end)
                if end:
                    self.release(claim["org_id"], claim["id"])
        for job in self.jobs.find({"state": "QUEUED", "worker_protocol": PROTOCOL, "attempt": {"$gte": self.max_attempts}},
                                  {"org_id": 1, "id": 1, "execution_generation": 1}):
            changed = self.jobs.update_one({"org_id": job["org_id"], "id": job["id"], "state": "QUEUED",
                                            "execution_generation": job["execution_generation"], "attempt": {"$gte": self.max_attempts}},
                [{"$set": {"state": "FAILED", "result_status": "FAILED", "completed_at": ISO_NOW, "updated_at": ISO_NOW,
                           "failure_kind": "infrastructure", "failure_code": "lease_retry_exhausted"}}]).matched_count
            if changed:
                exhausted += 1
                self.release(job["org_id"], job["id"])
        # Queue retention uses server time too, and never rewrites terminal jobs.
        for job in self.jobs.find({"state": "QUEUED", "worker_protocol": PROTOCOL, "queued_at_server": {"$type": "date"},
                "$expr": {"$lt": ["$queued_at_server", lease_deadline(-86400000)]}}, {"org_id": 1, "id": 1, "execution_generation": 1}):
            try:
                changed = self.jobs.update_one({"org_id": job["org_id"], "id": job["id"], "state": "QUEUED",
                                                "execution_generation": job["execution_generation"]}, [{"$set": {
                    "state": "EXPIRED", "result_status": "UNKNOWN", "completed_at": ISO_NOW, "updated_at": ISO_NOW}}]).matched_count
            except PyMongoError:
                import telemetry
                telemetry.increment('retention_failure')
                raise
            if changed:
                self.release(job["org_id"], job["id"])
        return {"recovered": recovered, "retry_exhausted": exhausted, "cancelled": cancelled}


def submission_id(org_id, key):
    return str(uuid5(NAMESPACE_URL, json.dumps(["linearopt-job-v2", org_id, key]))) if key else str(uuid4())


def request_fingerprint(body, canonical=None, financial=None):
    """V3 identity: normalized geometry/defaults plus ALL execution-changing options.

    Equivalent part/stock order, quantities merged by canonicalization, decimal
    spellings, solver-set order and omitted defaults are equal. Objective order,
    project, requested time/mode/injection and financial-input classification are
    bound. Invalid input retains its validated raw representation, never a fake
    successful canonical snapshot. The digest is private, not an API error detail.
    """
    from optimization.canonical import canonicalize, InvalidInput, UnsupportedConstraint
    if canonical is None:
        try:
            canonical = canonicalize(body.problem)
        except (InvalidInput, UnsupportedConstraint):
            canonical = {"invalid_input": body.problem.model_dump(mode="json")}
    financial = financial if financial is not None else "material_cost" in body.problem.objectives or \
        any("unit_cost" in s.model_fields_set for s in body.problem.stocks)
    value = {"protocol": "lo-job-request/3", "input": canonical, "name": body.name or "Optimizasyon",
        "project_id": body.project_id or None, "mode": body.mode, "solvers": sorted(set(body.solvers)),
        "time_limit_s": body.time_limit_s, "inject_failures": body.inject_failures, "financial_input": financial}
    if binding := getattr(body, "sale_binding", None):
        value["sale_binding"] = binding.model_dump()
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def legacy_fingerprint(job):
    from routes.jobs import JobIn
    from order_binding import OrderSelection
    try:
        problem = deepcopy(job["input"])
        if job.get("financial_input") is False:
            for stock in problem["stocks"]:
                stock.pop("unit_cost", None)
        body = JobIn(problem=problem, name=job.get("name", ""), project_id=job.get("project_id"),
            mode=job.get("mode", "exact"), solvers=job.get("solvers", []),
            time_limit_s=job.get("time_limit_s", 30), inject_failures=job.get("inject_failures", {}))
        if binding := job.get("sale_binding"):
            body = body.model_copy(update={"sale_binding": OrderSelection(sale_id=binding["sale_id"], version=binding["version"])})
        return request_fingerprint(body, financial=job.get("financial_input", True))
    except (KeyError, TypeError, ValueError):
        raise HTTPException(409, "Legacy submission identity cannot be safely replayed") from None
