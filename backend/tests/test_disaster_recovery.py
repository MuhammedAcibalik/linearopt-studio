"""Real encrypted archives, fresh standalone restores and fenced application recovery.

Requires a DEDICATED second MongoDB on loopback:27019 and MongoDB Database Tools.
Missing infrastructure fails this mandatory suite, rather than silently skipping it.
"""
from copy import deepcopy
import os
from pathlib import Path
from uuid import uuid4

from bson.int64 import Int64
from fastapi import HTTPException
from pymongo import MongoClient
import pytest

from test_authorization import api, mongo_store, SMALL, no_money
from test_worker_reliability import start_api_process, stop_worker
from disaster_recovery import backup, restore, create_key, RecoveryError
from recovery_integrity import recover_restored, validate
from storage_schema import INDEXES
from project_store import ProjectStore, operation_id, fingerprint
from job_store import JobStore, submission_id
from optimization import exact_engine, hub, verifier
from optimization.canonical import ProblemIn, canonicalize, objective_key

URI = os.environ.get("RECOVERY_TEST_MONGO_URL", "mongodb://127.0.0.1:27019")


@pytest.fixture
def rehearsal(api, tmp_path):
    client = MongoClient(URI, serverSelectionTimeoutMS=3000)
    client.admin.command("ping")
    # Never erase another test, application or database to satisfy exclusivity.
    assert not set(client.list_database_names()) - {"admin", "local", "config"}, "Dedicated recovery MongoDB must be empty"
    source = "linearopt_task005_source_" + uuid4().hex
    target = "linearopt_authz_test_restore_" + uuid4().hex
    db = client[source]
    # Upgrade current fixture rosters before copying; historical rows stay intact.
    assert api.client.get("/api/orgs/current", headers=api.headers()).status_code == 200
    assert api.client.get("/api/orgs/current", headers=api.headers("foreign", "B")).status_code == 200
    for name in api.db.list_collection_names():
        docs = list(api.db[name].find({}))
        if docs:
            db[name].insert_many(docs)
    for name, models in INDEXES.items():
        db[name].create_indexes(models)
    key = tmp_path / "recovery.key"
    create_key(key)
    archive = tmp_path / "snapshot.enc"
    try:
        yield client, db, target, key, archive
    finally:
        # Only the exact fresh namespaces created by this fixture are removed.
        if client.admin.command("currentOp").get("fsyncLock"):
            client.admin.command({"fsyncUnlock": 1})
        client.drop_database(source)
        client.drop_database(target)
        client.close()


def add_interrupted_work(db):
    projects = ProjectStore(db)
    oid = operation_id("A", "projects.create", "restore-pending")
    op = projects.prepare({"org_id":"A", "id":oid, "scope":"projects.create",
        "request_hash":fingerprint("projects.create", {"name":"Recovered project"}),
        "project_id":oid, "kind":"create", "version":None,
        "payload":{"name":"Recovered project", "status":"active", "version":1},
        "charge":1, "release":0, "status":"prepared"})
    projects.reserve(op, "owner")
    store = JobStore(db)
    jid = submission_id("A", "restore-running")
    job = {"org_id":"A", "id":jid, "idempotency_key":"restore-running", "state":"QUEUED",
        "attempt":0, "mode":"exact", "solvers":["exact"], "time_limit_s":5,
        "events":[], "cancel_requested":False, "input":deepcopy(SMALL),
        "canonical":canonicalize(ProblemIn(**SMALL)), "created_at":"2026-11-08T00:00:00Z",
        "queued_at":"2026-11-08T00:00:00Z"}
    store.submit(job, "synthetic-recovery-fingerprint")
    claim = store.claim(next(j for j in store.candidates() if j["id"] == jid), "synthetic-old-worker")
    assert claim["state"] == "RUNNING"
    before = db.materials.find_one({"id":"material-A"}, {"_id":0})
    event = {"history_id":"recovery-outbox", "id":"material-A", "org_id":"A",
        "actor_id":"owner", "actor_role":"owner", "request_hash":"synthetic",
        "before":before, "after":{**before, "version":2}, "protocol":1}
    db.materials.update_one({"id":"material-A"}, {"$set":{"version":2, "history_outbox":[event]}})
    db.worker_telemetry.insert_one({"id":"old-worker", "hard_isolation_available":True})
    db.worker_resources.insert_one({"id":"old-domain", "reservations":{"synthetic":{"pid":999999}}})
    db.retention_state.insert_one({"id":"synthetic-retention", "cursor":None})
    db.audit_events.insert_one({"id":"recovery-audit", "org_id":"A", "at":"2026-11-08T00:00:00Z", "action":"synthetic"})
    return jid, oid


def test_real_encrypted_restore_recovers_outboxes_jobs_indexes_and_tenants(api, rehearsal, record_property):
    client, source, target, key, archive = rehearsal
    jid, pid = add_interrupted_work(source)
    assert validate(source) == {}
    original_memberships = list(source.memberships.find({}))
    evidence = backup(URI, source.name, archive, key)
    assert evidence["algorithm"] == "AES-256-GCM"
    assert archive.stat().st_mode & 0o077 == 0
    assert b"9876543.21" not in archive.read_bytes()
    restored = restore(URI, target, archive, key)
    db = client[target]
    assert db["_linearopt_recovery"].find_one({"_id":"restore"})["state"] == "restored"
    with pytest.raises(HTTPException) as blocked:
        JobStore(db).initialize_org("A")
    assert blocked.value.status_code == 503
    repaired = recover_restored(URI, target)
    assert repaired["status"] == "ready" and repaired["jobs_recovered"]["recovered"] == 1
    assert db.jobs.find_one({"id":jid})["state"] == "QUEUED"
    assert db.projects.find_one({"id":pid})["name"] == "Recovered project"
    assert db.material_history.count_documents({"history_id":"recovery-outbox"}) == 1
    assert db.materials.find_one({"id":"material-A"})["history_outbox"] == []
    assert db.materials.find_one({"id":"material-A"})["stock_lengths"][0]["unit_cost"] == "9876543.21"
    assert list(db.memberships.find({})) == original_memberships
    assert db.worker_resources.count_documents({"id":"old-domain"}) == 1
    assert db.worker_telemetry.find_one({"id":"old-worker"})["restore_quarantined"]
    assert db.retention_state.count_documents({}) == 1
    assert validate(db) == {}
    for name, models in INDEXES.items():
        assert {m.document["name"] for m in models} <= set(db[name].index_information())
    # Start the real application executable on the restored namespace. Only the
    # established external-signature test fixture is substituted; APIs are real.
    from types import SimpleNamespace
    import httpx
    restored_api = SimpleNamespace(db=db)
    process, endpoint = start_api_process(restored_api, mongo_uri=URI, startup=True)
    try:
        own = httpx.get(endpoint+"/api/projects/"+pid, headers=api.headers(), timeout=10)
        foreign = httpx.get(endpoint+"/api/projects/"+pid, headers=api.headers("foreign","B"), timeout=10)
        hidden = httpx.get(endpoint+"/api/materials", headers=api.headers("inventory_manager"), timeout=10)
        assert own.status_code == 200 and foreign.status_code == 404 and hidden.status_code == 200
        no_money(hidden.json())
    finally:
        stop_worker(process)
    record_property("backup_seconds", evidence["duration_s"])
    record_property("restore_seconds", restored["duration_s"])
    record_property("encrypted_bytes", evidence["bytes"])


def test_recovery_checks_exact_int64_receipts_and_rejects_float_values(api):
    canonical = canonicalize(ProblemIn(
        stocks=[{"code": "stock", "length_mm": "1000000"}],
        parts=[{"code": "part", "length_mm": "1000000", "quantity": 30}],
        objectives=["total_stock_length"],
    ))
    plan = exact_engine.construct(canonical)
    published = hub.publish(canonical, plan)
    report = verifier.verify_plan(canonical, published)
    result = hub.finalize(canonical, [{
        "solver": "constructive", "plan": plan, "published": published, "report": report,
        "key": objective_key(canonical["objectives"], report["objective_values"]),
    }])
    assert result["status"] == "GLOBAL_OPTIMAL"
    query = {"id": "job-int64", "org_id": "A"}
    api.db.jobs.insert_one({**query, "canonical": canonical, "result": result})
    stored = api.db.jobs.find_one(query)["result"]["objective_vector"][0]["value"]
    assert type(stored) is Int64 and stored == 3_000_000_000
    assert validate(api.db).get("mathematical_snapshot_or_receipt", 0) == 0

    api.db.jobs.update_one(query, {"$set": {"result.objective_vector.0.value": float(stored)}})
    assert validate(api.db)["mathematical_snapshot_or_receipt"] == 1
    # A corrupt version cannot turn an invalid receipt into a legacy record.
    api.db.jobs.update_one(query, {"$set": {"result.certification.version": "unknown"}})
    assert validate(api.db)["mathematical_snapshot_or_receipt"] == 1
    api.db.jobs.update_one(query, {"$set": {"result": result, "result_status": "UNKNOWN"}})
    assert validate(api.db)["mathematical_snapshot_or_receipt"] == 1
    api.db.jobs.update_one(query, {"$set": {"result_status": result["status"]}})
    assert validate(api.db).get("mathematical_snapshot_or_receipt", 0) == 0
    for update in (
        {"$set": {"result.certification": {}}},
        {"$set": {"result.certification": None}},
        {"$unset": {"result.certification": ""}},
        {"$unset": {"canonical": ""}},
    ):
        api.db.jobs.update_one(query, {"$set": {"canonical": canonical, "result": result}})
        api.db.jobs.update_one(query, update)
        assert validate(api.db).get("mathematical_snapshot_or_receipt", 0) == 1, update

    legacy = {**result, "hub": "lo-solver-hub/0.1.0"}
    del legacy["certification"]
    api.db.jobs.update_one(query, {"$set": {"canonical": canonical, "result": legacy}})
    assert validate(api.db).get("mathematical_snapshot_or_receipt", 0) == 0


@pytest.mark.parametrize("corruption", ["ciphertext", "wrong_key", "truncated"])
def test_backup_authentication_precedes_any_restore_write(rehearsal, corruption, tmp_path):
    client, source, target, key, archive = rehearsal
    backup(URI, source.name, archive, key)
    if corruption == "wrong_key":
        key = tmp_path / "wrong.key"; create_key(key)
    else:
        data = bytearray(archive.read_bytes())
        if corruption == "ciphertext": data[len(data)//2] ^= 1
        else: data = data[:12]
        archive.write_bytes(data)
    with pytest.raises(RecoveryError): restore(URI, target, archive, key)
    assert client[target].list_collection_names() == []


def test_dump_failure_unlocks_and_preserves_original_database(rehearsal, monkeypatch):
    client, source, target, key, archive = rehearsal
    import disaster_recovery
    before = source.materials.count_documents({})
    monkeypatch.setattr(disaster_recovery.shutil, "which", lambda _:None)
    with pytest.raises(RecoveryError, match="mongodb_database_tools_missing"):
        backup(URI, source.name, archive, key)
    assert not client.admin.command("currentOp").get("fsyncLock")
    assert source.materials.count_documents({}) == before and not archive.exists()


def test_restore_failure_stays_quarantined_and_requires_fresh_target(rehearsal, monkeypatch):
    client, source, target, key, archive = rehearsal
    backup(URI, source.name, archive, key)
    import disaster_recovery
    def failed(*args, **kwargs): raise RecoveryError("synthetic_tool_failure")
    monkeypatch.setattr(disaster_recovery, "_tool", failed)
    with pytest.raises(RecoveryError):restore(URI, target, archive, key)
    assert client[target]["_linearopt_recovery"].find_one({"_id":"restore"})["state"] == "in_progress"
    with pytest.raises(RecoveryError, match="fresh_restore_database_required"):
        restore(URI, target, archive, key)
    with pytest.raises(RecoveryError, match="authenticated_restore_required"):
        recover_restored(URI,target)


@pytest.mark.parametrize('defect',['foreign_project','future_protocol'])
def test_incompatible_or_cross_tenant_restore_never_becomes_ready(rehearsal,defect):
    client,source,target,key,archive=rehearsal
    jid,_=add_interrupted_work(source)
    change={'project_id':'project-B'} if defect=='foreign_project' else {'worker_protocol':999}
    source.jobs.update_one({'id':jid},{'$set':change})
    backup(URI,source.name,archive,key)
    restore(URI,target,archive,key)
    with pytest.raises(RecoveryError,match='restore_relational_integrity_failed'):
        recover_restored(URI,target)
    assert client[target]['_linearopt_recovery'].find_one({'_id':'restore'})['state']=='restored'
    assert client[target].jobs.find_one({'id':jid})['state']=='RUNNING'


def test_unknown_fsync_lock_ack_is_unlocked_without_silent_backup_success(rehearsal,monkeypatch):
    client,source,target,key,archive=rehearsal
    from pymongo.synchronous.database import Database
    from pymongo.errors import AutoReconnect
    original=Database.command
    hit=[]
    def uncertain(self,command,*args,**kwargs):
        result=original(self,command,*args,**kwargs)
        if isinstance(command,dict) and command.get('fsync')==1 and not hit:
            hit.append(True)
            raise AutoReconnect('synthetic fsync acknowledgement loss')
        return result
    monkeypatch.setattr(Database,'command',uncertain)
    with pytest.raises(AutoReconnect):backup(URI,source.name,archive,key)
    assert hit and not client.admin.command('currentOp').get('fsyncLock') and not archive.exists()


def test_encrypted_restore_recovers_organization_quota_intent(rehearsal):
    client,source,target,key,archive=rehearsal
    from organization_store import OrganizationStore
    store=OrganizationStore(source)
    op=store.prepare('owner','Interrupted organization','restore-organization')
    store.reserve(op)
    assert source.organizations.count_documents({'id':op['id']})==0
    history=list(source.memberships.find({}))
    backup(URI,source.name,archive,key);restore(URI,target,archive,key)
    recover_restored(URI,target)
    recovered=OrganizationStore(client[target])
    actual=recovered.execute('owner','Interrupted organization','restore-organization')
    assert actual['id']==op['id']
    assert len(recovered.initialize('owner')['organization_ids'])==2
    assert not recovered.initialize('owner')['organization_pending']
    assert list(client[target].memberships.find({}))==history


@pytest.fixture
def archived_inventory(api, monkeypatch):
    from test_inventory import call, receive

    monkeypatch.setattr("inventory_archive.BLOCK", 4)
    for i in range(9):
        assert call(api, "/lots", f"archive-recovery-{i}", receive(api, 1)).status_code == 201
    return api.db.inventory.find_one({"_id": "A"}), api.db.inventory_archive.find_one({"org_id": "A"})


def test_encrypted_inventory_archive_restore(archived_inventory, rehearsal):
    snapshot, segment = archived_inventory
    client, source, target, key, archive = rehearsal
    backup(URI, source.name, archive, key)
    restore(URI, target, archive, key)
    recover_restored(URI, target)
    assert snapshot["archived_through"] == 4
    assert client[target].inventory.find_one({"_id": "A"}) == snapshot
    assert client[target].inventory_archive.find_one({"org_id": "A"}) == segment
    client[target].inventory_archive.update_one({"_id": segment["_id"]}, {"$set": {"digest": "not-a-recorded-digest"}})
    assert validate(client[target])["inventory_ledger"] == 1
