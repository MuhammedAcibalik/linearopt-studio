"""Real standalone MongoDB and multi-API-process operational invariants.

External-signature substitution belongs to the existing test executable only.
These tests do not claim live Clerk browser E2E coverage.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import threading
from uuid import uuid4

from fastapi import HTTPException
import httpx
from pymongo.errors import AutoReconnect
from pymongo.synchronous.collection import Collection
import pytest

from test_authorization import api, mongo_store, SMALL, no_money
from test_worker_reliability import start_api_process, stop_worker
from project_store import ProjectStore, operation_id, fingerprint
from throttling import Throttle
from routes.jobs import JobIn
from job_store import JobStore, request_fingerprint, submission_id


@pytest.fixture
def projects(api):
    assert api.client.get("/api/orgs/current", headers=api.headers()).status_code == 200
    return ProjectStore(api.db)


@pytest.mark.parametrize("action", ["create", "duplicate", "restore", "mixed"])
def test_project_quota_is_atomic_across_real_api_processes(api, projects, action):
    api.db.organizations.update_one({"id": "A"}, {"$set": {"plan": "personal"}})
    template = api.db.projects.find_one({"id": "project-A"}, {"_id": 0})
    api.db.projects.insert_many([{**template, "id": "active-" + str(i)} for i in range(23)])
    api.db.projects.insert_many([{**template, "id": "archived-" + str(i), "status": "archived"} for i in range(12)])
    servers = [start_api_process(api), start_api_process(api)]
    barrier = threading.Barrier(12)
    def request(i):
        barrier.wait(10)
        endpoint = servers[i % 2][1]
        selected = ["create", "duplicate", "restore"][i % 3] if action == "mixed" else action
        if selected == "restore":
            r = httpx.patch(endpoint + "/api/projects/archived-" + str(i), json={"version": 1, "status": "active"}, headers=api.headers(), timeout=20)
        else:
            path = "/api/projects/project-A/duplicate" if selected == "duplicate" else "/api/projects"
            r = httpx.post(endpoint + path, json={} if selected == "duplicate" else {"name": "Concurrent project"}, headers=api.headers(), timeout=20)
        return r.status_code
    try:
        with ThreadPoolExecutor(12) as pool:
            codes = list(pool.map(request, range(12)))
        assert sum(c in (200, 201) for c in codes) == 1
        assert codes.count(402) == 11
        assert api.db.projects.count_documents({"org_id": "A", "status": "active"}) == 25
        assert projects.initialize("A")["active_project_count"] == 25
        assert not projects.initialize("A")["project_pending"]
    finally:
        for process, _ in servers:
            stop_worker(process)


@pytest.mark.parametrize("stage", ["prepare", "project", "receipt", "finalize"])
@pytest.mark.parametrize("committed", [False, True])
def test_project_write_failure_and_unknown_ack_recover_without_lost_capacity(api, projects, monkeypatch, stage, committed):
    original, failed = Collection.update_one, []
    def injected(c, query, update, *args, **kwargs):
        is_stage = ((stage == "prepare" and c.name == "project_operations" and "$setOnInsert" in update) or
            (stage == "project" and c.name == "projects") or
            (stage == "receipt" and c.name == "project_operations" and update.get("$set", {}).get("status") == "committed") or
            (stage == "finalize" and c.name == "organizations" and "$unset" in update))
        if is_stage and not failed:
            failed.append(True)
            if committed:
                original(c, query, update, *args, **kwargs)
            raise AutoReconnect("synthetic project write acknowledgement loss")
        return original(c, query, update, *args, **kwargs)
    key, payload = "uncertain-project", {"name": "Safe project", "status": "active", "version": 1}
    with monkeypatch.context() as patch:
        patch.setattr(Collection, "update_one", injected)
        try:
            projects.execute("A", "owner", "projects.create", key, {"name": "Safe project"}, payload)
        except AutoReconnect:
            pass
    projects.recover()
    first = projects.execute("A", "owner", "projects.create", key, {"name": "Safe project"}, payload)
    again = projects.execute("A", "owner", "projects.create", key, {"name": "Safe project"}, payload)
    assert failed and first["id"] == again["id"]
    assert projects.initialize("A")["active_project_count"] == api.db.projects.count_documents({"org_id": "A", "status": "active"}) == 2
    assert not projects.initialize("A")["project_pending"]


def test_late_prepared_admitter_cannot_charge_completed_project_again(api, projects, monkeypatch):
    payload = {"name": "Once", "status": "active", "version": 1}
    oid = operation_id("A", "projects.create", "once")
    op = projects.prepare({"org_id": "A", "id": oid, "scope": "projects.create", "request_hash": fingerprint("projects.create", {"name": "Once"}),
        "project_id": oid, "kind": "create", "version": None, "payload": payload, "charge": 1, "release": 0, "status": "prepared"})
    entered, resume = threading.Event(), threading.Event()
    original = Collection.find_one
    def paused(c, *args, **kwargs):
        result = original(c, *args, **kwargs)
        if c.name == "project_operations" and threading.current_thread().name == "stale-admitter" and len(args) > 1 and args[1] == {"status": 1} and not entered.is_set():
            entered.set()
            assert resume.wait(10)
        return result
    monkeypatch.setattr(Collection, "find_one", paused)
    errors = []
    def reserve():
        try: projects.reserve(op, "owner")
        except Exception as exc: errors.append(type(exc).__name__)
    thread = threading.Thread(target=reserve, name="stale-admitter")
    thread.start()
    try:
        assert entered.wait(10)
        projects.execute("A", "owner", "projects.create", "once", {"name": "Once"}, payload)
    finally:
        resume.set(); thread.join(10)
    assert not errors and not thread.is_alive()
    assert projects.initialize("A")["active_project_count"] == 2


def test_project_restore_conflict_refunds_only_irreversible_version_conflict(api, projects, monkeypatch):
    api.db.projects.update_one({"id": "project-A"}, {"$set": {"status": "archived"}})
    original, raced = Collection.find_one_and_update, []
    def competing(c, query, update, *args, **kwargs):
        if c.name == "projects" and not raced:
            raced.append(True)
            api.db.projects.update_one({"id": "project-A"}, {"$set": {"notes": "Concurrent metadata"}, "$inc": {"version": 1}})
        return original(c, query, update, *args, **kwargs)
    monkeypatch.setattr(Collection, "find_one_and_update", competing)
    with pytest.raises(HTTPException) as exc:
        projects.patch("A", "owner", "project-A", "restore-race", {"version": 1, "status": "active"})
    assert exc.value.status_code == 409
    assert projects.initialize("A")["active_project_count"] == 0
    assert not projects.initialize("A")["project_pending"]
    assert api.db.projects.find_one({"id": "project-A"})["status"] == "archived"


@pytest.mark.parametrize("change", ["length", "quantity", "mode", "solvers", "objectives", "time", "name", "project"])
@pytest.mark.parametrize("role", ["owner", "planner"])
def test_job_key_collision_rejects_all_execution_changes_without_disclosure(api, change, role):
    body = {"name": "Stable", "problem": deepcopy(SMALL), "time_limit_s": 5, "solvers": ["exact"]}
    h = api.headers(role); h["Idempotency-Key"] = "strict-identity"
    first = api.client.post("/api/jobs", json=body, headers=h)
    assert first.status_code == 201
    other = deepcopy(body)
    if change == "length": other["problem"]["parts"][0]["length_mm"] = 401
    elif change == "quantity": other["problem"]["parts"][0]["quantity"] = 3
    elif change == "mode": other["mode"] = "adaptive"
    elif change == "solvers": other["solvers"] = ["highs"]
    elif change == "objectives": other["problem"]["objectives"] = ["scrap_length", "stock_count"]
    elif change == "time": other["time_limit_s"] = 6
    elif change == "name": other["name"] = "Other"
    else: other["project_id"] = "project-A"
    collision = api.client.post("/api/jobs", json=other, headers=h)
    assert collision.status_code == 409
    no_money(collision.json())
    assert api.db.jobs.count_documents({"id": first.json()["id"]}) == 1
    assert api.client.post("/api/jobs", json=body, headers=h).status_code == 201


def test_job_fingerprint_normalizes_decimal_defaults_order_merges_and_solver_sets(api):
    body = {"problem": {"stocks": [{"code":"S","length_mm":"1000"},{"code":"T","length_mm":"1200.0"}],
        "parts":[{"code":"A","length_mm":"400","quantity":1},{"code":"B","length_mm":"100","quantity":2}],
        "objectives":["stock_count"]}, "solvers":["highs","exact","exact"], "time_limit_s":5}
    equivalent=deepcopy(body)
    equivalent["problem"]["stocks"].reverse()
    equivalent["problem"]["parts"]=[{"code":"B","length_mm":"100.00","quantity":1},{"code":"A","length_mm":"400.00","quantity":1},{"code":"B","length_mm":100,"quantity":1}]
    equivalent.update(solvers=["exact","highs"], name="Optimizasyon", project_id="")
    assert request_fingerprint(JobIn(**body)) == request_fingerprint(JobIn(**equivalent))
    h=api.headers("planner");h["Idempotency-Key"]="semantic-defaults"
    a=api.client.post("/api/jobs",json=body,headers=h);b=api.client.post("/api/jobs",json=equivalent,headers=h)
    assert a.status_code==b.status_code==201 and a.json()["id"]==b.json()["id"]


def test_different_fingerprints_race_atomically_across_api_instances(api):
    servers=[start_api_process(api),start_api_process(api)]
    barrier=threading.Barrier(10)
    def submit(i):
        body={"problem":deepcopy(SMALL),"name":"Collision "+str(i%2)}
        h=api.headers("planner");h["Idempotency-Key"]="different-bodies-race"
        barrier.wait(10)
        r=httpx.post(servers[i%2][1]+"/api/jobs",json=body,headers=h,timeout=15)
        return i%2,r.status_code
    try:
        with ThreadPoolExecutor(10) as pool: results=list(pool.map(submit,range(10)))
        winners={n for n,status in results if status==201}
        assert len(winners)==1
        assert sorted(s for _,s in results)==[201]*5+[409]*5
        assert api.db.jobs.count_documents({"org_id":"A","state":"QUEUED"})==1
    finally:
        for process,_ in servers:stop_worker(process)


@pytest.mark.parametrize('operation',['duplicate','restore'])
def test_same_project_request_retries_across_processes_never_double_charge(api,projects,operation):
    if operation=='restore':api.db.projects.update_one({'id':'project-A'},{'$set':{'status':'archived'}})
    servers=[start_api_process(api),start_api_process(api)]
    barrier=threading.Barrier(8)
    def submit(i):
        barrier.wait(10)
        h=api.headers();h['Idempotency-Key']='same-project-operation'
        url=servers[i%2][1]+'/api/projects/project-A'
        if operation=='restore':return httpx.patch(url,json={'version':1,'status':'active'},headers=h,timeout=15)
        return httpx.post(url+'/duplicate',json={},headers=h,timeout=15)
    try:
        with ThreadPoolExecutor(8) as pool:responses=list(pool.map(submit,range(8)))
        assert all(r.status_code in (200,201) for r in responses), [(r.status_code,r.json().get('error',{}).get('message')) for r in responses]
        assert len({r.json()['id'] for r in responses})==1
        expected=2 if operation=='duplicate' else 1
        assert projects.initialize('A')['active_project_count']==expected
        assert api.db.projects.count_documents({'org_id':'A','status':'active'})==expected
        assert not projects.initialize('A')['project_pending']
    finally:
        for process,_ in servers:stop_worker(process)


@pytest.mark.parametrize("stage", ["prepared", "reserved"])
def test_real_api_restart_replays_interrupted_submission_once(api, stage):
    crashing, endpoint = start_api_process(api, failpoint=stage)
    key = "crash-"+stage; h=api.headers();h["Idempotency-Key"]=key
    body={"problem":SMALL,"time_limit_s":5,"solvers":["exact"]}
    try:
        try: httpx.post(endpoint+"/api/jobs",json=body,headers=h,timeout=10)
        except httpx.HTTPError: pass
        assert crashing.wait(timeout=10)==79
        restarted, url = start_api_process(api)
        try:
            response=httpx.post(url+"/api/jobs",json=body,headers=h,timeout=10)
            assert response.status_code==201
            jid=response.json()["id"]
            assert api.db.jobs.count_documents({"id":jid})==1
            assert list(api.db.organizations.find_one({"id":"A"})["job_admissions"])==[jid]
        finally: stop_worker(restarted)
    finally: stop_worker(crashing)


def test_distributed_rate_bucket_across_api_replicas_and_safe_retries(api):
    servers=[start_api_process(api),start_api_process(api)]
    try:
        body={"problem":SMALL};h=api.headers();h["Idempotency-Key"]="rate-retry"
        assert httpx.post(servers[0][1]+"/api/jobs",json=body,headers=h,timeout=10).status_code==201
        def retry(i): return httpx.post(servers[i%2][1]+"/api/jobs",json=body,headers=h,timeout=10).status_code
        with ThreadPoolExecutor(8) as pool: assert set(pool.map(retry,range(30)))=={201}
        bucket=api.db.submission_throttles.find_one({"seen":{"$ne":[]}})
        assert bucket["count"]==1 and len(bucket["seen"])==1
        assert api.db.jobs.count_documents({"org_id":"A","state":"QUEUED"})==1
    finally:
        for process,_ in servers: stop_worker(process)


def test_distributed_abuse_budget_is_not_paid_plan_concurrency(api):
    servers=[start_api_process(api),start_api_process(api)]
    body={"problem":deepcopy(SMALL)}
    body["problem"]["parts"][0]["length_mm"]="0.001"  # validation result; no solver executes
    codes=[]
    try:
        def submit(i):
            h=api.headers();h["Idempotency-Key"]="abuse-"+str(i)
            return httpx.post(servers[i%2][1]+"/api/jobs",json=body,headers=h,timeout=10).status_code
        with ThreadPoolExecutor(5) as pool:
            for batch in range(6): codes.extend(pool.map(submit,range(batch*5,(batch+1)*5)))
        assert codes.count(201)==20 and codes.count(429)==10
        assert not api.db.organizations.find_one({"id":"A"})["job_admissions"]
        assert api.db.jobs.count_documents({"state":"QUEUED"})==0
    finally:
        for process,_ in servers: stop_worker(process)


def test_project_plan_change_grandfathers_only_previously_accepted_operations(api,projects):
    template=api.db.projects.find_one({"id":"project-A"},{"_id":0})
    api.db.projects.insert_many([{**template,"id":"old-"+str(i)} for i in range(24)])
    api.db.organizations.update_one({"id":"A"},{"$set":{"plan":"professional"}})
    oid=operation_id("A","projects.create","accepted-before-downgrade")
    payload={"name":"Accepted","status":"active","version":1}
    op=projects.prepare({"org_id":"A","id":oid,"scope":"projects.create","request_hash":"synthetic",
        "project_id":oid,"kind":"create","version":None,"payload":payload,"charge":1,"release":0,"status":"prepared"})
    projects.reserve(op,"owner")
    api.db.organizations.update_one({"id":"A"},{"$set":{"plan":"personal"}})
    projects.materialize("A",oid)
    assert projects.initialize("A")["active_project_count"]==26
    with pytest.raises(HTTPException) as denied:
        projects.execute("A","owner","projects.create","new-after-downgrade",{"name":"New"},payload)
    assert denied.value.status_code==402
    projects.patch("A","owner","project-A","archive",{"version":1,"status":"archived"})
    assert projects.initialize("A")["active_project_count"]==25
    api.db.organizations.update_one({"id":"A"},{"$set":{"plan":"professional"}})
    projects.execute("A","owner","projects.create","new-after-downgrade",{"name":"New"},payload)
    assert projects.initialize("A")["active_project_count"]==26


@pytest.mark.parametrize("hidden_price",["0","9876543.21"])
def test_financial_identity_collision_never_becomes_nonfinancial_equality_oracle(api,hidden_price):
    body={"problem":deepcopy(SMALL)};body["problem"]["stocks"][0]["unit_cost"]=hidden_price
    owner=api.headers();owner["Idempotency-Key"]="private-identity"
    assert api.client.post("/api/jobs",json=body,headers=owner).status_code==201
    planner=api.headers("planner");planner["Idempotency-Key"]="private-identity"
    for guess in (None,"0","9876543.21"):
        other=deepcopy(body)
        if guess is None:other["problem"]["stocks"][0].pop("unit_cost")
        else:other["problem"]["stocks"][0]["unit_cost"]=guess
        r=api.client.post("/api/jobs",json=other,headers=planner)
        assert r.status_code==403
        no_money(r.json())
    changed=deepcopy(body);changed["problem"]["stocks"][0]["unit_cost"]="123.45"
    r=api.client.post("/api/jobs",json=changed,headers=owner)
    assert r.status_code==409
    no_money(r.json())


def test_required_cgroup_isolation_fails_before_any_solver_or_file_creation(api,monkeypatch):
    import containment
    from execution_process import Execution
    from pathlib import Path
    import tempfile
    monkeypatch.setenv("LINEAROPT_EXECUTION_MODE","cgroup")
    monkeypatch.delenv("LINEAROPT_CGROUP_ROOT",raising=False)
    nonce=str(uuid4())
    with pytest.raises(containment.IsolationUnavailable):
        Execution({"execution_id":nonce})
    assert not list(Path(tempfile.gettempdir()).glob("linearopt-execution-"+nonce+"-*"))


def test_strict_worker_marks_unavailable_containment_as_controlled_failure(api,monkeypatch):
    import asyncio,containment
    from worker import Worker
    from optimization.canonical import canonicalize,ProblemIn
    monkeypatch.setenv("LINEAROPT_EXECUTION_MODE","cgroup")
    monkeypatch.delenv("LINEAROPT_CGROUP_ROOT",raising=False)
    job={"org_id":"A","id":submission_id("A","hard-required"),"idempotency_key":"hard-required","state":"QUEUED",
         "attempt":0,"mode":"exact","solvers":["exact"],"time_limit_s":5,"events":[],"cancel_requested":False,
         "created_at":"2026-11-08T00:00:00Z","queued_at":"2026-11-08T00:00:00Z","input":SMALL,
         "canonical":canonicalize(ProblemIn(**SMALL))}
    store=JobStore(api.db);store.submit(job,"synthetic-hard-isolation")
    def forbidden(*args,**kwargs): raise AssertionError("An uncontained solver was launched")
    worker=Worker(api.db,execution_factory=forbidden)
    asyncio.run(worker.tick())
    done=api.db.jobs.find_one({"id":job["id"]})
    assert done["state"]=="FAILED" and done["failure_code"]=="hard_isolation_unavailable"
    assert not api.db.organizations.find_one({"id":"A"})["job_admissions"]


def test_non_cgroup_directory_and_live_supervised_policy_fail_closed(tmp_path,monkeypatch):
    import containment
    monkeypatch.setenv("LINEAROPT_CGROUP_ROOT",str(tmp_path))
    with pytest.raises(containment.IsolationUnavailable): containment.Domain(str(uuid4()),64*1024**2,1000)
    assert not list(tmp_path.iterdir())
    monkeypatch.setenv("CLERK_PUBLISHABLE_KEY","pk_live_"+"not-an-authentication-key")
    monkeypatch.setenv("LINEAROPT_EXECUTION_MODE","supervised")
    with pytest.raises(containment.IsolationUnavailable):containment.required()
