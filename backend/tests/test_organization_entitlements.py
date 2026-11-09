"""100 independently reset, real MongoDB races across two real API processes."""
from concurrent.futures import ThreadPoolExecutor
import threading

import httpx
import pytest
from pymongo.errors import AutoReconnect
from pymongo.synchronous.collection import Collection

from test_authorization import api, mongo_store
from test_worker_reliability import start_api_process, stop_worker
from organization_store import OrganizationStore
from fastapi import HTTPException


@pytest.mark.parametrize('case',['distinct','same_key','collision','two_users'])
def test_one_hundred_organization_races_across_api_processes(api,case,record_property):
    servers=[start_api_process(api),start_api_process(api)]
    original_history=list(api.db.memberships.find({}))
    try:
        with httpx.Client(timeout=15) as client,ThreadPoolExecutor(6) as pool:
            for iteration in range(25):
                # Only this test's newly-created organizations/receipts are reset.
                api.db.organizations.delete_many({'creation_operation':{'$exists':True}})
                api.db.organization_operations.delete_many({})
                api.db.users.update_many({}, {'$unset':{k:'' for k in ('organization_protocol','organization_revision','organization_ids','organization_pending','organization_pending_count')}})
                for uid in (['owner','foreign'] if case=='two_users' else ['owner']):
                    api.db.organizations.delete_many({'id':{'$regex':'^quota-seed-'+uid}})
                    api.db.organizations.insert_many([{'id':'quota-seed-'+uid+str(i),'name':'Legacy','kind':'organization',
                        'plan':'professional','created_by':uid,'members':[],'authorization_revision':0} for i in range(7 if uid=='owner' else 8)])
                barrier=threading.Barrier(6)
                def request(i):
                    uid='foreign' if case=='two_users' and i%2 else 'owner'
                    h=api.headers(uid,'B' if uid=='foreign' else 'A')
                    h['Idempotency-Key']=('same' if case in ('same_key','collision') else 'key-'+str(i))+'-'+str(iteration)
                    name='Organization '+str(i%2) if case=='collision' else 'Organization'
                    barrier.wait(10)
                    r=client.post(servers[i%2][1]+'/api/orgs',headers=h,json={'name':name})
                    return uid,r.status_code,r.json()
                results=list(pool.map(request,range(6)))
                if case=='distinct':assert sum(status==201 for _,status,_ in results)==2
                elif case=='two_users':assert sum(s==201 for _,s,_ in results)==3
                elif case=='same_key':assert all(s==201 for _,s,_ in results) and len({d['id'] for _,_,d in results})==1
                else:assert sorted(s for _,s,_ in results)==[201]*3+[409]*3
                assert all(status in (201,409) for _,status,_ in results)
                for uid in (['owner','foreign'] if case=='two_users' else ['owner']):
                    assert api.db.organizations.count_documents({'created_by':uid,'kind':'organization'})<=10
                    user=OrganizationStore(api.db).initialize(uid)
                    assert len(user['organization_ids'])==api.db.organizations.count_documents({'created_by':uid,'kind':'organization'})
                    assert not user['organization_pending'] and user['organization_pending_count']==0
                assert list(api.db.memberships.find({}))==original_history
        record_property('real_multi_process_race_iterations',25)
    finally:
        for process,_ in servers:stop_worker(process)


@pytest.mark.parametrize('stage',['initialize','prepare','reserve','materialize','receipt','finalize'])
@pytest.mark.parametrize('committed',[False,True])
def test_organization_unknown_ack_and_failure_recover_without_refund(api,monkeypatch,stage,committed):
    store=OrganizationStore(api.db);original=Collection.update_one;hit=[]
    def failed(c,q,u,*args,**kwargs):
        match=(stage=='initialize' and c.name=='users' and 'organization_ids' in u.get('$set',{}) or
            stage=='prepare' and c.name=='organization_operations' and '$setOnInsert' in u or
            stage=='reserve' and c.name=='users' and '$addToSet' in u or
            stage=='materialize' and c.name=='organizations' and '$setOnInsert' in u or
            stage=='receipt' and c.name=='organization_operations' and u.get('$set',{}).get('status')=='committed' or
            stage=='finalize' and c.name=='users' and '$unset' in u)
        if match and not hit:
            hit.append(True)
            if committed:original(c,q,u,*args,**kwargs)
            raise AutoReconnect('synthetic organization acknowledgement loss')
        return original(c,q,u,*args,**kwargs)
    with monkeypatch.context() as p:
        p.setattr(Collection,'update_one',failed)
        try:store.execute('owner','Recovered','uncertain')
        except AutoReconnect:pass
    store.recover()
    result=store.execute('owner','Recovered','uncertain')
    assert hit and store.execute('owner',' Recovered ','uncertain')['id']==result['id']
    assert api.db.organizations.count_documents({'created_by':'owner','kind':'organization'})==2
    assert len(store.initialize('owner')['organization_ids'])==2
    assert not store.initialize('owner')['organization_pending']


def test_name_identity_missing_session_and_existing_over_quota_are_preserved(api):
    assert api.client.post('/api/orgs',json={'name':'Allowed'}).status_code==401
    h=api.headers();h['Idempotency-Key']='exact-name'
    assert api.client.post('/api/orgs',headers=h,json={'name':'Normalized'}).status_code==201
    assert api.client.post('/api/orgs',headers=h,json={'name':' Normalized '}).status_code==201
    assert api.client.post('/api/orgs',headers=h,json={'name':'Different'}).status_code==409
    assert api.client.post('/api/orgs',headers=api.headers(),json={'name':'  '}).status_code==422
    api.db.organizations.insert_many([{'id':'over-'+str(i),'created_by':'viewer','kind':'organization'} for i in range(12)])
    store=OrganizationStore(api.db)
    assert len(store.initialize('viewer')['organization_ids'])==12
    for i in range(20):
        with pytest.raises(HTTPException) as denied:store.execute('viewer','Denied','over-'+str(i))
        assert denied.value.status_code==409
    assert api.db.organizations.count_documents({'created_by':'viewer','kind':'organization'})==12
    assert api.db.organization_operations.count_documents({'user_id':'viewer'})==0


@pytest.mark.parametrize('stage',['org_prepared','org_reserved','org_materialized'])
def test_organization_api_restart_replays_exact_intent(api,stage):
    p,url=start_api_process(api,failpoint=stage)
    h=api.headers();h['Idempotency-Key']='crash-organization'
    try:
        try:httpx.post(url+'/api/orgs',headers=h,json={'name':'Interrupted'},timeout=10)
        except httpx.HTTPError:pass
        assert p.wait(timeout=10)==79
        OrganizationStore(api.db).recover()
        q,endpoint=start_api_process(api)
        try:
            r=httpx.post(endpoint+'/api/orgs',headers=h,json={'name':'Interrupted'},timeout=10)
            again=httpx.post(endpoint+'/api/orgs',headers=h,json={'name':'Interrupted'},timeout=10)
            assert r.status_code==again.status_code==201 and r.json()['id']==again.json()['id']
            assert api.db.organizations.count_documents({'created_by':'owner','kind':'organization'})==2
            assert not OrganizationStore(api.db).initialize('owner')['organization_pending']
        finally:stop_worker(q)
    finally:stop_worker(p)


def test_stale_admitter_cannot_charge_an_already_finalized_intent(api,monkeypatch):
    store=OrganizationStore(api.db)
    op=store.prepare('owner','One creation','stale-admitter')
    original=Collection.find_one;interleaved=[]
    def late_receipt(collection,query,*args,**kwargs):
        result=original(collection,query,*args,**kwargs)
        if collection.name=='organization_operations' and args==({'status':1},) and not interleaved:
            interleaved.append(True)
            # Original caller holds the old user snapshot AND old prepared receipt.
            # A different API process can finish admission and cleanup right here.
            OrganizationStore(api.db).execute('owner','One creation','stale-admitter')
        return result
    with monkeypatch.context() as p:
        p.setattr(Collection,'find_one',late_receipt)
        store.reserve(op)
    assert interleaved
    user=store.initialize('owner')
    assert user['organization_revision']==2 and len(user['organization_ids'])==2
    assert user['organization_pending_count']==0 and user['organization_pending']=={}
    assert api.db.organizations.count_documents({'creation_operation':op['id']})==1


@pytest.mark.parametrize('malformed',[
    {'organization_ids':['A','A']},
    {'organization_pending_count':False},
    {'organization_pending':{'unaccepted':True},'organization_pending_count':1},
    {'organization_revision':-1},
])
def test_malformed_accounting_never_becomes_fresh_quota(api,malformed):
    store=OrganizationStore(api.db);store.initialize('owner')
    api.db.users.update_one({'user_id':'owner'},{'$set':malformed})
    before=api.db.users.find_one({'user_id':'owner'})
    with pytest.raises(HTTPException) as denied:store.execute('owner','Denied','invalid-accounting')
    assert denied.value.status_code==503
    assert api.db.users.find_one({'user_id':'owner'})==before
    assert api.db.organizations.count_documents({'created_by':'owner','kind':'organization'})==1
    from recovery_integrity import validate
    assert validate(api.db).get('organization_entitlement_protocol')==1


@pytest.mark.parametrize('change',[{'status':'unrecognized'},{'payload.plan':'enterprise'}])
def test_invalid_accepted_intent_is_retained_for_verified_repair(api,change):
    store=OrganizationStore(api.db);op=store.prepare('owner','Retained','damaged-intent');store.reserve(op)
    api.db.organization_operations.update_one({'id':op['id']},{'$set':change})
    with pytest.raises(HTTPException) as denied:store.recover()
    assert denied.value.status_code==503
    user=store.initialize('owner')
    assert op['id'] in user['organization_ids'] and user['organization_pending']=={op['id']:True}
    assert not api.db.organizations.find_one({'id':op['id']})


def test_missing_revision_cannot_reinitialize_an_accepted_reservation(api):
    store=OrganizationStore(api.db);op=store.prepare('owner','Retained','missing-revision');store.reserve(op)
    api.db.users.update_one({'user_id':'owner'},{'$unset':{'organization_revision':''}})
    before=api.db.users.find_one({'user_id':'owner'})
    with pytest.raises(HTTPException) as denied:store.initialize('owner')
    assert denied.value.status_code==503
    assert api.db.users.find_one({'user_id':'owner'})==before
    assert before['organization_pending']=={op['id']:True}
    from recovery_integrity import validate
    assert validate(api.db).get('organization_entitlement_protocol')==1
