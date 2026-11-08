"""Recoverable project entitlements on standalone MongoDB, without expiring locks.

The organization CAS is admission authority. Its constant-size active counter
includes accepted creates/restores before their project write. A bounded outbox
retains accepted operations until materialization AND a durable terminal receipt.
Archival frees capacity only after the project transition commits. Versions and
per-project serialization make conflicts irreversible and refunds safe.
"""
from copy import deepcopy
from hashlib import sha256
import json
from uuid import NAMESPACE_URL, uuid4, uuid5

from bson import BSON
from fastapi import HTTPException
from pymongo import ReturnDocument, ReadPreference
from pymongo.errors import DuplicateKeyError, PyMongoError
from pymongo.read_concern import ReadConcern

from job_store import DURABLE

PROTOCOL = 1
MAX_PENDING = 128


def operation_id(org_id, scope, key):
    return str(uuid5(NAMESPACE_URL, json.dumps(["project-op-v1", org_id, scope, key]))) if key else str(uuid4())


def fingerprint(scope, body):
    return sha256(json.dumps([scope, body], sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class ProjectStore:
    def __init__(self, database, maintenance=False):
        self.db = database.with_options(write_concern=DURABLE, read_preference=ReadPreference.PRIMARY,
                                        read_concern=ReadConcern("majority"))
        self.orgs, self.projects, self.ops = self.db.organizations, self.db.projects, self.db.project_operations
        self.recovery_cursor = None
        self.maintenance = maintenance

    def check_recovery(self):
        if not self.maintenance:
            marker = self.db["_linearopt_recovery"].find_one({"_id":"restore"},{"state":1})
            if marker and marker.get("state") != "ready":
                raise HTTPException(503,"Restore recovery has not completed")

    def initialize(self, org_id):
        self.check_recovery()
        org = self.orgs.find_one({"id": org_id}, {"_id": 0})
        if not org:
            raise HTTPException(404, "Workspace not found")
        if "project_revision" not in org:
            # One indexed count during migration; all legacy writers must stop.
            count = self.projects.count_documents({"org_id": org_id, "status": "active"})
            try:
                self.orgs.update_one({"id": org_id, "project_revision": {"$exists": False}}, {"$set": {
                    "project_revision": 0, "project_protocol": PROTOCOL, "active_project_count": count,
                    "project_pending": {}, "project_busy": {}, "project_pending_count": 0}})
            except PyMongoError:
                current = self.orgs.find_one({"id": org_id}, {"project_revision": 1})
                if not current or "project_revision" not in current:
                    raise
            org = self.orgs.find_one({"id": org_id}, {"_id": 0})
        if org.get("project_protocol") != PROTOCOL or type(org.get("active_project_count")) is not int or \
                org["active_project_count"] < 0 or org.get("project_pending_count") != len(org.get("project_pending", {})):
            raise HTTPException(503, "Workspace project accounting requires repair")
        return org

    def prepare(self, op):
        self.check_recovery()
        if len(BSON.encode(op)) > 3 * 1024 * 1024:
            raise HTTPException(413, "Project operation too large")
        try:
            self.ops.update_one({"org_id": op["org_id"], "id": op["id"]}, {"$setOnInsert": op}, upsert=True)
        except DuplicateKeyError:
            pass
        except PyMongoError:
            if not self.ops.find_one({"org_id": op["org_id"], "id": op["id"]}):
                raise
        stored = self.ops.find_one({"org_id": op["org_id"], "id": op["id"]}, {"_id": 0})
        if not stored:
            raise HTTPException(503, "Project outcome unavailable; retry the same idempotency key")
        if stored["request_hash"] != op["request_hash"]:
            raise HTTPException(409, "Idempotency key already identifies another project request")
        return stored

    def reserve(self, op, actor_id):
        from policy import PERMS, PLANS
        oid, pid = op["id"], op["project_id"]
        busy_key = sha256(pid.encode()).hexdigest()
        for _ in range(40):
            # Snapshot FIRST, receipt SECOND: a completed receipt cannot be
            # re-admitted against a newer organization revision after cleanup.
            org = self.initialize(op["org_id"])
            stored = self.ops.find_one({"org_id": op["org_id"], "id": oid}, {"status": 1})
            if stored["status"] != "prepared":
                return
            if oid in org["project_pending"]:
                return
            actor = next((m for m in org.get("members", []) if m["user_id"] == actor_id), {})
            if "project:write" not in PERMS.get(actor.get("role"), set()):
                raise HTTPException(403, "Project operation no longer authorized")
            if busy_key in org["project_busy"]:
                self.materialize(org["id"], org["project_busy"][busy_key])
                continue
            charge = op["charge"]
            if charge and org["active_project_count"] >= PLANS[org["plan"]]["max_projects"]:
                # Finish admitted operations before denying, never recount projects.
                if org["project_pending"]:
                    for pending in list(org["project_pending"])[:MAX_PENDING]:
                        self.materialize(org["id"], pending)
                    continue
                raise HTTPException(402, "Active project limit of current plan reached")
            if org["project_pending_count"] >= MAX_PENDING:
                raise HTTPException(503, "Project recovery backlog requires maintenance")
            pending, busy = deepcopy(org["project_pending"]), deepcopy(org["project_busy"])
            pending[oid] = {"project_id": pid, "charge": charge}
            busy[busy_key] = oid
            if len(BSON.encode({**org, "project_pending": pending, "project_busy": busy})) > 12 * 1024 * 1024:
                raise HTTPException(503, "Workspace project storage requires maintenance")
            try:
                changed = self.orgs.update_one({"id": org["id"], "project_revision": org["project_revision"],
                    "authorization_revision": org.get("authorization_revision", {"$exists": False}), "plan": org["plan"]},
                    {"$set": {"project_pending": pending, "project_busy": busy}, "$inc": {
                        "project_revision": 1, "project_pending_count": 1, "active_project_count": charge}}).matched_count
            except PyMongoError:
                latest = self.orgs.find_one({"id": org["id"]})
                if oid in latest.get("project_pending", {}) or self.ops.find_one({"org_id": org["id"], "id": oid})["status"] != "prepared":
                    return
                raise
            if changed:
                return
        raise HTTPException(409, "Project accounting changed; retry the same idempotency key")

    def materialize(self, org_id, oid):
        op = self.ops.find_one({"org_id": org_id, "id": oid}, {"_id": 0})
        if not op:
            raise HTTPException(503, "Reserved project payload requires recovery")
        org = self.initialize(org_id)
        if oid not in org["project_pending"]:
            # A peer may have committed the receipt and finalized admission
            # between these reads. Never return our stale prepared snapshot.
            return self.ops.find_one({"org_id": org_id, "id": oid}, {"_id": 0})
        if op["status"] == "prepared":
            q = {"org_id": org_id, "id": op["project_id"]}
            try:
                if op["kind"] == "create":
                    self.projects.update_one(q, {"$setOnInsert": {**op["payload"], "last_project_operation": oid}}, upsert=True)
                    current = self.projects.find_one(q, {"_id": 0})
                else:
                    current = self.projects.find_one_and_update({**q, "version": op["version"]},
                        {"$set": {**op["payload"], "last_project_operation": oid}, "$inc": {"version": 1}},
                        return_document=ReturnDocument.AFTER, projection={"_id": 0})
                    current = current or self.projects.find_one(q, {"_id": 0})
            except PyMongoError:
                current = self.projects.find_one(q, {"_id": 0})
                if not current or current.get("last_project_operation") != oid:
                    raise  # retain durable admission; a later pass retries, never guess rollback
            committed = bool(current and current.get("last_project_operation") == oid)
            if not committed and op["kind"] == "create":
                latest = self.ops.find_one({"org_id": org_id, "id": oid}, {"_id": 0})
                if latest["status"] == "committed":
                    return self.materialize(org_id, oid)
                raise HTTPException(503, "Project identity requires repair")
            # A different monotone version cannot later match this operation's
            # original CAS. This is the only conflict path that refunds a charge.
            if not committed and current and current["version"] <= op["version"]:
                raise HTTPException(503, "Project version requires repair")
            self.ops.update_one({"org_id": org_id, "id": oid, "status": "prepared"}, {"$set": {
                "status": "committed" if committed else "conflict", "result": current if committed else None}})
            op = self.ops.find_one({"org_id": org_id, "id": oid}, {"_id": 0})
        if op["status"] not in ("committed", "conflict"):
            raise HTTPException(503, "Project operation requires recovery")
        delta = -op["charge"] if op["status"] == "conflict" else op["release"]
        self.orgs.update_one({"id": org_id, f"project_pending.{oid}": {"$exists": True}}, {
            "$unset": {f"project_pending.{oid}": "", f"project_busy.{sha256(op['project_id'].encode()).hexdigest()}": ""},
            "$inc": {"active_project_count": delta, "project_pending_count": -1, "project_revision": 1}})
        return op

    def execute(self, org_id, actor_id, scope, key, body, payload, kind="create", pid=None, version=None,
                charge=1, release=0):
        oid = operation_id(org_id, scope, key)
        op = self.prepare({"org_id": org_id, "id": oid, "scope": scope, "request_hash": fingerprint(scope, body),
            "project_id": pid or oid, "kind": kind, "version": version, "payload": payload,
            "charge": charge, "release": release, "status": "prepared", "actor_id": actor_id, "protocol": PROTOCOL})
        self.reserve(op, actor_id)
        op = self.materialize(org_id, oid)
        if op["status"] == "conflict":
            raise HTTPException(409, "Project was modified; reload before retrying")
        if op["status"] != "committed":
            raise HTTPException(503, "Project outcome unavailable; retry the same idempotency key")
        return op["result"]

    def patch(self, org_id, actor_id, pid, key, body):
        from datetime import datetime, timezone
        scope = "projects.patch:" + pid
        def replay():
            if key and self.ops.find_one({"org_id": org_id, "id": operation_id(org_id, scope, key)}):
                return self.execute(org_id, actor_id, scope, key, body, {}, kind="patch", pid=pid, charge=0)
            return None
        result = replay()
        if result is not None:
            return result
        current = self.projects.find_one({"org_id": org_id, "id": pid}, {"_id": 0})
        if not current:
            raise HTTPException(404, "Not found")
        if current["version"] != body["version"]:
            result = replay()  # an identical concurrent operation may just have committed
            if result is not None:
                return result
            raise HTTPException(409, "Project was modified; reload before retrying")
        changes = {k: v for k, v in body.items() if k != "version"}
        target = changes.get("status", current["status"])
        return self.execute(org_id, actor_id, scope, key, body, {**changes, "updated_at": datetime.now(timezone.utc).isoformat()},
            kind="patch", pid=pid, version=body["version"],
            charge=int(current["status"] != "active" and target == "active"),
            release=-int(current["status"] == "active" and target != "active"))

    def recover(self, limit=100):
        recovered = 0
        query = {"project_pending_count": {"$gt": 0}}
        if self.recovery_cursor:
            query["id"] = {"$gt": self.recovery_cursor}
        organizations = list(self.orgs.find(query, {"id": 1, "project_pending": 1}).sort("id", 1).limit(limit))
        self.recovery_cursor = organizations[-1]["id"] if organizations else None
        for org in organizations:
            for oid in org.get("project_pending", {}):
                self.materialize(org["id"], oid)
                recovered += 1
        return recovered


async def recovery_loop(database):
    import asyncio
    import logging
    store = ProjectStore(database.delegate)
    while True:
        try:
            await asyncio.to_thread(store.recover)
        except (PyMongoError, HTTPException):
            import telemetry
            telemetry.increment("project_recovery_failure")
            telemetry.safe_event("project_recovery_pending")
        await asyncio.sleep(2)
