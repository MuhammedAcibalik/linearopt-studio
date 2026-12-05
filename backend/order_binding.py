"""Transactional binding between a commercial-order revision and a queued job."""
from hashlib import sha256
import json
from uuid import uuid4

from bson.int64 import Int64
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from pymongo import ReadPreference
from pymongo.read_concern import ReadConcern
from pymongo import timeout

from inventory import COLLECTION as INVENTORY
from inventory_partition import COLLECTION as RECORDS, VERSION as PARTITION_VERSION, scoped
from job_store import DURABLE, JobStore
from policy import PERMS
from throttling import Throttle

ORDER_CHANGED = "Order revision changed. Reload and apply the order parts."
ORDER_UNAVAILABLE = "Order is no longer available for optimization."
ORDER_DEMAND_MISMATCH = "Optimization demand must match the selected order revision."


class OrderSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sale_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    version: int = Field(strict=True, ge=1, le=2**53 - 1)


def canonical_demand(canonical):
    return sorted((p["code"], p["material"], p["l"], p["d"]) for p in canonical["parts"])


def _demand_digest(lines, canonical):
    if not lines or any(type(p[key]) not in (int, Int64) or p[key] <= 0
                        for p in lines for key in ("length_units", "quantity")):
        return None
    order_demand = sorted((p["code"], p["material"], p["length_units"], p["quantity"]) for p in lines)
    submitted = canonical_demand(canonical)
    if not submitted or order_demand != submitted:
        return None
    return sha256(json.dumps(submitted, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def validate_order_binding(sale, binding, canonical):
    if not sale:
        raise HTTPException(404, "Not found")
    if sale.get("version") != binding["version"]:
        raise HTTPException(409, ORDER_CHANGED)
    if sale.get("state") != "draft":
        raise HTTPException(409, ORDER_UNAVAILABLE)
    revisions = sale.get("revisions") or []
    lines = revisions[-1].get("lines") if revisions else None
    if not lines:
        raise HTTPException(422, "Order has no optimizable demand.")
    try:
        digest = _demand_digest(lines, canonical)
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise HTTPException(422, ORDER_DEMAND_MISMATCH) from error
    if digest is None:
        raise HTTPException(422, ORDER_DEMAND_MISMATCH)
    return digest


def _read_sale(database, org_id, sale_id, *, session=None):
    scope = {"_id": org_id, "org_id": org_id}
    snapshot = database[INVENTORY].find_one(scope, {"partition": 1, f"sales.{sale_id}": 1}, session=session) or {}
    layout = snapshot.get("partition")
    if layout is None:
        sale = snapshot.get("sales", {}).get(sale_id)
    elif layout == PARTITION_VERSION:
        record = database[RECORDS].find_one(scoped(org_id, "sales", key=sale_id), {"data": 1}, session=session)
        sale = record["data"] if record else None
    else:
        raise HTTPException(503, "Inventory layout is not supported")
    return sale


def valid_restored_binding(database, job):
    if "sale_binding" not in job:
        return True
    try:
        binding = job["sale_binding"]
        expected = binding["demand_hash"]
        selector = OrderSelection(sale_id=binding["sale_id"], version=binding["version"])
        order = _read_sale(database, job["org_id"], selector.sale_id)
        revision = order["revisions"][selector.version - 1]
        return order["id"] == selector.sale_id and isinstance(expected, str) and len(expected) == 64 and (
            _demand_digest(revision["lines"], job["canonical"]) == expected)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, HTTPException):
        return False


def _fence_order(database, session, org_id, binding, canonical):
    scope = {"_id": org_id, "org_id": org_id}
    sale = _read_sale(database, org_id, binding["sale_id"], session=session)
    digest = validate_order_binding(sale, binding, canonical)
    # Both legacy replacements and partitioned inventory transactions write the
    # tenant root before publishing a new revision. A real write forces a
    # conflict with any revision committed since this transaction's snapshot.
    database[INVENTORY].update_one(scope, {"$set": {"order_admission_fence": uuid4().hex}}, session=session)
    return digest


def submit_order_job(database, job, request_hash, actor_id, financial):
    def commit(session):
        store = JobStore(database, session=session)
        org = store.initialize_org(job["org_id"])
        actor = next((m for m in org["members"] if m["user_id"] == actor_id), {})
        permissions = PERMS.get(actor.get("role"), set())
        if "job:run" not in permissions or "project:read" not in permissions or (financial and "cost:read" not in permissions):
            raise HTTPException(403, "Job submission no longer authorized")
        key = job.get("idempotency_key")
        if key and store.jobs.find_one({"org_id": job["org_id"], "idempotency_key": key}, {"_id": 1}, session=session):
            # A replay can return its original immutable job after the order
            # moves on. It cannot create a second job or change the binding.
            return store.submit(job, request_hash, actor_id, financial)
        if job.get("project_id"):
            scope = {"org_id": job["org_id"], "id": job["project_id"]}
            project = database.projects.find_one(scope, {"status": 1}, session=session)
            if not project:
                raise HTTPException(404, "Not found")
            if project.get("status") != "active":
                raise HTTPException(409, "The selected project is unavailable.")
            database.projects.update_one(scope, {"$set": {"order_admission_fence": uuid4().hex}}, session=session)
        binding = job["sale_binding"]
        digest = _fence_order(database, session, job["org_id"], binding, job["canonical"])
        bound = {**job, "sale_binding": {**binding, "demand_hash": digest}}
        Throttle(database).take(actor_id, "job-admissions", 20, 60, job["id"], session=session)
        return store.submit(bound, request_hash, actor_id, financial)

    # Independent jobs keep the existing standalone admission protocol. An
    # order-bound write must include both the order fence and job in one commit.
    if not database.client.admin.command("hello").get("setName"):
        raise HTTPException(503, "Order-bound optimization requires a writable replica set.")
    with timeout(10), database.client.start_session() as session:
        return session.with_transaction(commit, read_concern=ReadConcern("snapshot"), write_concern=DURABLE,
                                        read_preference=ReadPreference.PRIMARY, max_commit_time_ms=5000)
