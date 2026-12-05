"""Offline restore validation and fenced recovery; synthetic-only public entry."""
import asyncio

from bson.int64 import Int64
from fastapi import HTTPException
from pymongo import AsyncMongoClient

from disaster_recovery import _database, RecoveryError, _counts
from policy import ROLES, PLANS
from storage_schema import INDEXES
from job_store import JobStore, ACTIVE, PROTOCOL, lease_deadline
from project_store import ProjectStore
from organization_store import OrganizationStore, valid_account, valid_intent
from inventory import valid_inventory
from order_binding import valid_restored_binding
from inventory_archive import ReceiptLookup, valid_segments
from inventory_partition import COLLECTION as INVENTORY_RECORDS, restored_inventory
from production import pattern_snapshot
from usage_accounting import PERIOD_COLLECTION, valid_period
from billing_sandbox import valid_ledger as valid_subscription_ledger


def _native_integers(value):
    # PyMongo decodes BSON int64 as an int subclass. Restore the exact Python
    # integer type expected by the proof checker without coercing other types.
    if type(value) is Int64:
        return int(value)
    if isinstance(value, dict):
        return {key: _native_integers(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_native_integers(item) for item in value]
    return value


def verify_stored_result(canonical, result, *, deadline=None):
    """Replay a MongoDB record through the unmodified mathematical verifier."""
    from optimization.certification import verify_result
    return verify_result(_native_integers(canonical), _native_integers(result), deadline=deadline)


def validate(database):
    """Count defects only. Never print organization IDs, records or financial data."""
    issues = {}
    def defect(kind): issues[kind] = issues.get(kind, 0) + 1
    orgs = {o["id"] for o in database.organizations.find({}, {"id": 1})}
    users = {u["user_id"] for u in database.users.find({}, {"user_id": 1})}
    for root in database.inventory.find({}):
        partitioned = "partition" in root
        try:
            doc = restored_inventory(database, root) if partitioned else root
            max_lots = {"max_lots": None} if partitioned else {}
            reconciled = (partitioned and doc["revision"] == 0 and not any(
                doc[kind] for kind in ("lots", "reservations", "orders", "customers", "sales", "movements")
            )) or valid_inventory(_native_integers(doc), ReceiptLookup(database.inventory_archive, doc), **max_lots)
            valid = doc.get("org_id") in orgs and valid_segments(database, doc) and reconciled
        except (TypeError, ValueError, KeyError):
            valid = False
            doc = root
        if not valid:
            defect("inventory_ledger")
        for order in doc.get("orders", {}).values():
            if "manifest" not in order:
                continue
            try:
                result = database.jobs.find_one({"org_id": doc["org_id"], "id": order["job_id"], "state": "COMPLETED"},
                                                {"result.plan": 1, "result.solution_hash": 1})["result"]
                if (result["solution_hash"] != order["solution_hash"]
                        or pattern_snapshot(result["plan"], include_scrap=any(
                            "scrap_units" in pattern for pattern in order["patterns"].values()
                        )) != order["patterns"]):
                    defect("production_plan_lineage")
            except (KeyError, TypeError, ValueError):
                defect("production_plan_lineage")
    for org_id in database.inventory_archive.distinct("org_id"):
        if not database.inventory.find_one({"_id": org_id, "org_id": org_id}, {"_id": 1}):
            defect("orphan_inventory_archive")
    for org_id in database[INVENTORY_RECORDS].distinct("org_id"):
        if not database.inventory.find_one({"_id": org_id, "org_id": org_id, "partition": 2}, {"_id": 1}):
            defect("orphan_inventory_records")
    for ledger in database[PERIOD_COLLECTION].find({}):
        if ledger.get("org_id") not in orgs or not valid_period(ledger):
            defect("usage_period_ledger")
    for ledger in database.billing_sandbox.find({}):
        if (not valid_subscription_ledger(ledger) or not database.organizations.find_one({
            "id": ledger["_id"], "billing_sandbox_account": ledger["account"],
        }, {"_id": 1})):
            defect("sandbox_subscription_ledger")
    accounting_fields=('organization_protocol','organization_revision','organization_ids',
                       'organization_pending','organization_pending_count')
    for user in database.users.find({'$or':[{field:{'$exists':True}} for field in accounting_fields]}):
        if not valid_account(user):
            defect('organization_entitlement_protocol')
            continue
        pending=user.get('organization_pending',{})
        if user.get('organization_pending_count')!=len(pending):defect('organization_pending_count')
        for oid in pending:
            if not database.organization_operations.find_one({'user_id':user['user_id'],'id':oid}):defect('missing_organization_intent')
        for oid in user.get('organization_ids',[]):
            if oid not in pending and not database.organizations.find_one({'id':oid,'created_by':user['user_id'],'kind':'organization'}):
                defect('organization_ownership')
    for op in database.organization_operations.find({}):
        if op.get('user_id') not in users or not valid_intent(op):
            defect('organization_intent_identity')
        elif op['status']=='committed' and not database.users.find_one({
                'user_id':op['user_id'],'organization_ids':op['id']}):
            defect('organization_committed_accounting')
    for org in database.organizations.find({}):
        if org.get('plan') not in PLANS:defect('unknown_plan')
        if org.get('admission_protocol',PROTOCOL)!=PROTOCOL:defect('admission_protocol')
        if "authorization_revision" in org:
            members = org.get("members", [])
            if not members or not any(m.get("role") == "owner" for m in members) or \
                    len({m.get("user_id") for m in members}) != len(members):
                defect("authoritative_roster")
            for member in members:
                if member.get("org_id") != org["id"] or member.get("role") not in ROLES or member.get("user_id") not in users:
                    defect("membership_identity")
        if "project_protocol" in org and org["project_protocol"] != 1:
            defect("project_protocol")
        for oid in org.get("project_pending", {}):
            if not database.project_operations.find_one({"org_id":org["id"],"id":oid}): defect("missing_project_intent")
        for jid in org.get("job_admissions", {}):
            if not database.jobs.find_one({"org_id":org["id"],"id":jid}) and not database.job_submissions.find_one({"org_id":org["id"],"id":jid}):
                defect("missing_job_intent")
    for collection in ("memberships", "invitations", "materials", "material_history", "projects", "jobs", "job_submissions", "project_operations"):
        for doc in database[collection].find({}):
            if doc.get("org_id") not in orgs: defect("orphan_"+collection)
            if collection == "jobs":
                if not valid_restored_binding(database, doc):
                    defect("order_job_snapshot")
                if doc.get("project_id") and not database.projects.find_one({"org_id":doc["org_id"],"id":doc["project_id"]}):
                    defect("cross_tenant_project")
                if doc.get("worker_protocol", PROTOCOL) > PROTOCOL: defect("worker_protocol")
                try:
                    from optimization.certification import validate_snapshot
                    canonical = doc.get("canonical")
                    result = doc.get("result") or {}
                    # Hub 0.1 predates independent receipts. A newer Hub claim
                    # cannot become legacy by losing its certificate or snapshot.
                    native_claim = (result.get("hub") not in (None, "lo-solver-hub/0.1.0")
                                    and result.get("status") in (
                                        "GLOBAL_OPTIMAL", "FEASIBLE_NOT_PROVEN", "PROVEN_INFEASIBLE"))
                    if "certification" in result or native_claim:
                        if result.get("certification") is None:
                            raise ValueError("missing_certificate_envelope")
                        verify_stored_result(canonical, result)
                        if "result_status" in doc and doc["result_status"] != result["status"]:
                            raise ValueError("stored_result_status_mismatch")
                    elif canonical and canonical.get("schema"):
                        validate_snapshot(_native_integers(canonical))
                except Exception:
                    defect("mathematical_snapshot_or_receipt")
            elif collection == "job_submissions":
                job=doc.get("job",{})
                if not doc.get("tombstone") and (job.get("org_id") != doc["org_id"] or job.get("id") != doc["id"]):
                    defect("submission_identity")
                if not doc.get("tombstone") and not valid_restored_binding(database, job):
                    defect("order_submission_snapshot")
                if doc.get("request_hash_version",3)>3: defect("request_identity_protocol")
            elif collection == "project_operations":
                result=doc.get("result") or {}
                payload=doc.get("payload") or {}
                if (result and result.get("org_id") != doc["org_id"]) or payload.get("org_id",doc["org_id"]) != doc["org_id"]:
                    defect("project_operation_tenant")
            elif collection == "materials":
                for event in doc.get("history_outbox",[]):
                    if event.get("org_id")!=doc["org_id"] or event.get("id")!=doc["id"]:defect("material_outbox_tenant")
    return issues


def recover_restored(uri,name):
    client=_database(uri,name)
    db=client[name]
    try:
        marker=db["_linearopt_recovery"].find_one({"_id":"restore"})
        if not marker or marker.get("state") not in ("restored","recovering"):
            raise RecoveryError("authenticated_restore_required")
        if validate(db):raise RecoveryError("restore_relational_integrity_failed")
        if db.jobs.find_one({"managed_attempt": {"$exists": True}}, {"_id": 1}):
            raise RecoveryError("unresolved_managed_execution_requires_provider_evidence")
        db["_linearopt_recovery"].update_one({"_id":"restore"},{"$set":{"state":"recovering"}})
        for collection, models in INDEXES.items():db[collection].create_indexes(models)
        organizations=OrganizationStore(db,maintenance=True)
        for _ in range(10000):
            if not db.users.count_documents({'organization_pending_count':{'$gt':0}}):break
            organizations.recover()
        else:raise RecoveryError('organization_recovery_not_converging')
        # Source leases are never authority in a recovered namespace. No terminal
        # job/input/result or historical membership is rewritten.
        db.jobs.update_many({"state":{"$in":ACTIVE}},[{"$set":{"lease_until":lease_deadline(-1)}}])
        jobs=JobStore(db,maintenance=True)
        jobs.reconcile();recovered=jobs.recover()
        projects=ProjectStore(db,maintenance=True)
        pending=db.organizations.count_documents({"project_pending_count":{"$gt":0}})
        passes=0
        while pending:
            projects.recover()
            passes+=1
            new=db.organizations.count_documents({"project_pending_count":{"$gt":0}})
            if new==pending and projects.recovery_cursor is None:raise RecoveryError("project_recovery_not_converging")
            pending=new
            if passes>10000:raise RecoveryError("project_recovery_limit")
        async def material_history():
            from material_history import recover
            async with AsyncMongoClient(uri, directConnection=True, serverSelectionTimeoutMS=3000) as async_client:
                return await recover(async_client[name])
        archived=asyncio.run(material_history())
        # Old worker records remain as quarantined history. ResourcePool uses the
        # new restore generation, never numeric PIDs restored from another epoch.
        db.worker_telemetry.update_many({}, {"$set":{"restore_quarantined":True}})
        if validate(db):raise RecoveryError("recovered_relational_integrity_failed")
        for org in db.organizations.find({"project_revision":{"$exists":True}}):
            actual=db.projects.count_documents({"org_id":org["id"],"status":"active"})
            if org["active_project_count"]!=actual or org["project_pending_count"]:
                raise RecoveryError("recovered_project_accounting_mismatch")
        db["_linearopt_recovery"].update_one({"_id":"restore"},{"$set":{"state":"ready"}})
        return {"status":"ready","jobs_recovered":recovered,"material_outboxes_recovered":archived,
                "relational_integrity":"verified","indexes":"verified","source_leases":"invalidated",
                "resource_domain":"new_restore_generation"}
    finally:client.close()
