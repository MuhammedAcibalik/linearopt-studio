"""Offline restore validation and fenced recovery; synthetic-only public entry."""
import asyncio

from fastapi import HTTPException
from motor.motor_asyncio import AsyncIOMotorClient

from disaster_recovery import _database, RecoveryError, _counts
from policy import ROLES, PLANS
from storage_schema import INDEXES
from job_store import JobStore, ACTIVE, PROTOCOL, lease_deadline
from project_store import ProjectStore


def validate(database):
    """Count defects only. Never print organization IDs, records or financial data."""
    issues = {}
    def defect(kind): issues[kind] = issues.get(kind, 0) + 1
    orgs = {o["id"] for o in database.organizations.find({}, {"id": 1})}
    users = {u["user_id"] for u in database.users.find({}, {"user_id": 1})}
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
                if doc.get("project_id") and not database.projects.find_one({"org_id":doc["org_id"],"id":doc["project_id"]}):
                    defect("cross_tenant_project")
                if doc.get("worker_protocol", PROTOCOL) > PROTOCOL: defect("worker_protocol")
                if doc.get("canonical", {}).get("schema"):
                    try:
                        from optimization.certification import validate_snapshot,verify_result
                        validate_snapshot(doc["canonical"])
                        if (doc.get("result",{}).get("certification") or {}).get("version") in ("lo-certifier/1.0","lo-certifier/1.1"):
                            verify_result(doc["canonical"], doc["result"])
                    except Exception: defect("mathematical_snapshot_or_receipt")
            elif collection == "job_submissions":
                job=doc.get("job",{})
                if not doc.get("tombstone") and (job.get("org_id") != doc["org_id"] or job.get("id") != doc["id"]):
                    defect("submission_identity")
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
        db["_linearopt_recovery"].update_one({"_id":"restore"},{"$set":{"state":"recovering"}})
        for collection, models in INDEXES.items():db[collection].create_indexes(models)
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
            motor=AsyncIOMotorClient(uri,directConnection=True,serverSelectionTimeoutMS=3000)
            try:return await recover(motor[name])
            finally:motor.close()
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
