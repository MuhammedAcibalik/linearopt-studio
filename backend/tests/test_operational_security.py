"""Fail-closed identity, streamed limits and operational privacy regressions."""
import base64
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pymongo.errors import AutoReconnect

from test_authorization import SMALL, api, clerk_auth, mongo_store, no_money, server
import local_runtime
import telemetry

# Expose the shared pytest fixtures to this module's test collection.
__all__ = ["api", "mongo_store"]
REAL_CONFIGURATION = clerk_auth.configuration_status


def test_cookie_mutation_requires_an_explicit_configured_origin(api, monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://workspace.example,*")
    monkeypatch.setenv("PUBLIC_APP_ORIGIN", "https://portal.example/")
    bearer = api.headers()
    cookie = {"Cookie": "__session=" + bearer["Authorization"].split()[1], "X-Org-Id": "A"}
    route = "/api/orgs/current"
    assert api.client.get(route, headers=cookie).status_code == 200
    for origin in ({}, {"Origin": "null"}, {"Origin": "https://other.example"}):
        response = api.client.patch(route, json={"name": "Denied rename"}, headers={**cookie, **origin})
        assert response.status_code == 403
    assert api.db.organizations.find_one({"id": "A"})["name"] != "Denied rename"
    assert api.client.patch(route, json={"name": "Workspace updated"},
                            headers={**cookie, "Origin": "https://portal.example"}).status_code == 200
    assert api.client.patch(route, json={"name": "Explicit caller"}, headers=bearer).status_code == 200


@pytest.mark.parametrize('configuration',['missing','truncated','mixed_environment','invalid_host','invalid_live_origin'])
def test_invalid_clerk_configuration_never_authenticates(api,monkeypatch,configuration):
    pk='pk_test_'+base64.b64encode(b'development.identity.example$').decode()
    sk='sk_test_'+'synthetic-value-with-no-identity-authority'
    if configuration=='missing':sk=''
    elif configuration=='truncated':sk='sk_test_x'
    elif configuration=='mixed_environment':sk=sk.replace('sk_test_','sk_live_')
    elif configuration=='invalid_host':pk='pk_test_'+base64.b64encode(b'evil.example/path$').decode()
    else:pk=pk.replace('pk_test_','pk_live_');sk=sk.replace('sk_test_','sk_live_')
    monkeypatch.setattr(clerk_auth,'_publishable_key',lambda:pk)
    monkeypatch.setattr(clerk_auth,'_secret_key',lambda:sk)
    from test_authorization import _REAL_ISSUER
    monkeypatch.setattr(clerk_auth,'_expected_issuer',_REAL_ISSUER)
    monkeypatch.setattr(clerk_auth,'configuration_status',REAL_CONFIGURATION)
    monkeypatch.setenv('PUBLIC_APP_ORIGIN','http://untrusted.example')
    assert not REAL_CONFIGURATION()['configured']
    assert api.client.get('/api/me',headers=api.headers()).status_code==503
    assert not clerk_auth.probe_instance()


@pytest.mark.parametrize('content_length',['-1','invalid','999999999'])
def test_invalid_or_oversized_content_length_is_rejected(api,content_length):
    headers=api.headers();headers['Content-Length']=content_length
    result=api.client.post('/api/projects',headers=headers,content=b'{}')
    assert result.status_code==(413 if content_length=='999999999' else 400)


def test_streamed_body_without_length_cannot_bypass_payload_budget(api):
    def chunks():
        yield b'{"name":"'
        for _ in range(34):yield b'x'*65536
        yield b'"}'
    response=api.client.post('/api/projects',headers=api.headers(),content=chunks())
    assert response.status_code==413
    assert api.db.projects.count_documents({'org_id':'A'})==1


def test_exception_text_and_raw_paths_never_enter_ordinary_logs(api,monkeypatch,caplog):
    import core
    async def failed(*args,**kwargs):raise AutoReconnect('secret synthetic price 9876543.21 private geometry')
    monkeypatch.setattr(core,'current_user',failed)  # exercise handler directly below
    from fastapi import Request
    import asyncio
    request=Request({'type':'http','method':'GET','path':'/private/'+uuid4().hex,'headers':[]})
    with caplog.at_level('INFO',logger='linearopt.ops'):
        response=asyncio.run(server.unhandled(request,AutoReconnect('secret synthetic price 9876543.21 private geometry')))
    assert response.status_code==503
    assert '9876543.21' not in caplog.text and 'private geometry' not in caplog.text
    assert '9876543.21' not in response.body.decode()
    with pytest.raises(ValueError):telemetry.safe_event('internal_failure',job_id='private')
    with pytest.raises(ValueError):telemetry.safe_event('private input')
    with pytest.raises(ValueError):telemetry.safe_event('http_failure',route='/private/'+uuid4().hex)


def test_metrics_cardinality_and_privileged_access(api):
    for _ in range(300):telemetry.request('/customer/'+uuid4().hex,'GET',404,.01)
    assert not any('/customer/' in r['route'] for r in telemetry.snapshot()['requests'])
    assert api.client.get('/api/admin/metrics').status_code==401
    assert api.client.get('/api/admin/metrics',headers=api.headers()).status_code==403
    encoded=telemetry.prometheus()
    assert '9876543.21' not in encoded and '/customer/' not in encoded
    assert 'linearopt_request_duration_seconds_bucket' in encoded


def test_readiness_distinguishes_database_identity_and_release_blocker(api,monkeypatch):
    import containment
    monkeypatch.setattr(containment,'status',lambda:{'available':False})
    monkeypatch.setattr(server.app.state,'storage_ready',True,raising=False)
    monkeypatch.setattr(server.app.state,'identity_ready',True,raising=False)
    monkeypatch.setattr(clerk_auth,'configuration_status',lambda:{'configured':True,'environment':'development'})
    ready=api.client.get('/api/ready')
    assert ready.status_code==200 and not ready.json()['production_ready']
    assert ready.json()['release_blockers']==['hard_job_isolation_unavailable']
    monkeypatch.setattr(clerk_auth,'configuration_status',lambda:{'configured':True,'environment':'live'})
    assert api.client.get('/api/ready').status_code==503
    monkeypatch.setattr(clerk_auth,'configuration_status',lambda:{'configured':False,'environment':'development'})
    assert api.client.get('/api/ready').status_code==503


def test_local_readiness_requires_only_matching_fresh_isolated_workers(api, monkeypatch):
    tag = local_runtime.build_id("a" * 64)
    assert tag != local_runtime.build_id("b" * 64)
    monkeypatch.setattr(local_runtime, "BUILD", tag)
    monkeypatch.setattr(server.app.state, "storage_ready", True, raising=False)
    monkeypatch.setattr(server.app.state, "identity_ready", True, raising=False)
    monkeypatch.setattr(clerk_auth, "configuration_status", lambda: {"configured": True, "environment": "development"})
    workers = api.db.worker_telemetry
    now = datetime.now(UTC)
    assert api.client.get("/api/ready").status_code == 503
    workers.insert_one({"id": "correct", "local_build": tag, "hard_isolation_available": True, "last_seen": now})
    workers.insert_one({"id": "older", "hard_isolation_available": True, "last_seen": now})
    assert api.client.get("/api/ready").status_code == 503
    body = {"problem": SMALL, "time_limit_s": 10, "mode": "exact"}
    assert api.client.post("/api/jobs", json=body, headers=api.headers()).status_code == 503
    workers.update_one({"id": "older"}, {"$set": {"local_build": "c" * 64}})
    assert api.client.get("/api/ready").status_code == 503
    workers.update_one({"id": "older"}, {"$set": {"last_seen": now - timedelta(minutes=2)}})
    good = api.client.get("/api/ready")
    assert good.status_code == 200 and good.headers["X-LinearOpt-Build"] == tag
    assert good.json()["production_ready"] is False
    assert good.json()["release_blockers"] == ["non_live_environment"]
    workers.update_one({"id": "correct"}, {"$set": {"hard_isolation_available": False}})
    assert api.client.get("/api/ready").status_code == 503


def test_worker_signal_export_rejects_unbounded_or_private_labels():
    record={'events':{'oom':2,'private financial input':999},'completions':{'GLOBAL_OPTIMAL':3,'private-job':1},
        'job_histogram':[{'le_seconds':'inf','count':3},{'le_seconds':'private price','count':1}],
        'queue_histogram':[],'sums':[{'kind':'job','route':'all','value':5}]}
    encoded=telemetry.worker_prometheus([record])
    assert 'private' not in encoded and 'GLOBAL_OPTIMAL' in encoded
    assert 'linearopt_worker_events_total{event="oom"} 2' in encoded


def test_live_configuration_cannot_enable_development_solver_injection(api,monkeypatch):
    # Prefix-only sentinel, not a credential; fixture sessions remain isolated RSA.
    monkeypatch.setenv('CLERK_PUBLISHABLE_KEY','pk_live_synthetic-not-an-authentication-key')
    monkeypatch.setenv('ALLOW_FAILURE_INJECTION','true')
    assert not api.client.get('/api/solvers',headers=api.headers()).json()['failure_injection_enabled']
    assert api.client.post('/api/jobs',headers=api.headers(),json={
        'problem':SMALL,'inject_failures':{'highs':'invalid_output'}}).status_code==403


def test_failed_queue_retention_keeps_admission_and_emits_signal(api,monkeypatch):
    from datetime import datetime,timedelta,timezone
    from job_store import JobStore
    from pymongo.synchronous.collection import Collection
    from pymongo.errors import AutoReconnect
    result=api.client.post('/api/jobs',json={'problem':SMALL},headers=api.headers())
    assert result.status_code==201
    jid=result.json()['id']
    api.db.jobs.update_one({'id':jid},{'$set':{'queued_at_server':datetime.now(timezone.utc)-timedelta(days=2)}})
    original=Collection.update_one
    def failed(c,query,update,*args,**kwargs):
        if c.name=='jobs' and isinstance(update,list) and update[0].get('$set',{}).get('state')=='EXPIRED':
            raise AutoReconnect('synthetic retention write failure')
        return original(c,query,update,*args,**kwargs)
    before=telemetry.snapshot()['events'].get('retention_failure',0)
    with monkeypatch.context() as patch:
        patch.setattr(Collection,'update_one',failed)
        with pytest.raises(AutoReconnect):JobStore(api.db).recover()
    assert jid in api.db.organizations.find_one({'id':'A'})['job_admissions']
    assert telemetry.snapshot()['events']['retention_failure']==before+1
    JobStore(api.db).recover()
    assert api.db.jobs.find_one({'id':jid})['state']=='EXPIRED'
    assert jid not in api.db.organizations.find_one({'id':'A'})['job_admissions']


@pytest.mark.parametrize('committed',[False,True])
def test_interrupted_personal_workspace_and_audit_provisioning_repairs_once(api,monkeypatch,committed):
    from pymongo.asynchronous.collection import AsyncCollection
    from pymongo.errors import AutoReconnect
    personal=str(uuid4())
    api.db.users.update_one({'user_id':'owner'},{'$set':{'personal_org_id':personal,'provisioning_audit_pending':True,
        'created_at':'2026-11-08T00:00:00Z'}})
    history=list(api.db.memberships.find({}))
    original=AsyncCollection.update_one
    hits=[]
    async def failed(c,query,update,*args,**kwargs):
        if c.name=='audit_events' and '$setOnInsert' in update and not hits:
            hits.append(True)
            if committed:await original(c,query,update,*args,**kwargs)
            raise AutoReconnect('synthetic provisioning audit acknowledgement loss')
        return await original(c,query,update,*args,**kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(AsyncCollection,'update_one',failed)
        assert api.client.get('/api/me',headers=api.headers()).status_code==503
    assert hits
    assert api.client.get('/api/me',headers=api.headers()).status_code==200
    assert api.client.get('/api/me',headers=api.headers()).status_code==200
    assert api.db.organizations.count_documents({'id':personal})==1
    assert api.db.audit_events.count_documents({'user_id':'owner','action':'user.first_sign_in'})==1
    assert 'provisioning_audit_pending' not in api.db.users.find_one({'user_id':'owner'})
    assert list(api.db.memberships.find({}))==history
