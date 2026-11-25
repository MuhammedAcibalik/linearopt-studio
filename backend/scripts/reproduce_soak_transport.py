"""Controlled real-API transport reproductions; synthetic isolated data only.

REPRODUCED is not an hour certificate. Every intentionally failed attempt keeps
its sanitized evidence; the ordinary soak still fails on ANY transport error.
"""
import argparse
import json
from pathlib import Path
import random
import tempfile
import time
from uuid import uuid4
from urllib.parse import urlsplit

import httpx
from staging_support import database,TCPGate,start_api_process,worker,headers,save
from soak_diagnostics import HttpObserver,ResourceSampler,http_client,client_policy
from staging_soak import SMALL
from recovery_integrity import verify_stored_result


def run(args):
    rng=random.Random(731)
    report={'scope':'controlled reproduction, NOT an hour certificate','status':'RUNNING',
            'server_keepalive_seconds':.04,'baseline_client_keepalive_seconds':5,
            'corrected_client_policy':client_policy(.04),'comparisons':[]}
    gate=TCPGate();sampler=None
    try:
        with tempfile.TemporaryDirectory(prefix='linearopt-http-reproduce-') as td,database(3) as api:
            paths=[Path(td)/('api-'+str(i)+'.json') for i in range(2)]
            servers=[start_api_process(api,mongo_uri=gate.uri,diagnostics=paths[i],keepalive=.04 if i==0 else 5) for i in range(2)]
            workers=[worker(api,gate.uri),worker(api,gate.uri)]
            sampler=ResourceSampler(servers,workers)
            for label in ('baseline','corrected'):
                result={'policy':label,'outcomes':{},'failures':[],'forced_failures':0}
                client=httpx.Client(timeout=10,limits=httpx.Limits(max_connections=100,max_keepalive_connections=20,keepalive_expiry=5)) if label=='baseline' else http_client(.04)
                with client:
                    observer=HttpObserver(client,servers,workers,gate,paths,sampler,api.db)
                    for n in range(args.trials):
                        forced=n%8==0
                        if forced:
                            warm,_=observer.request('GET','/api/health',{},replica=0,phase='controlled_keepalive')
                            assert warm is not None and warm.status_code==200
                            time.sleep(.02)
                        else:time.sleep(rng.uniform(.037,.043))
                        response,detail=observer.request('GET','/api/health',{},replica=0,phase='controlled_keepalive',
                            pause_before_headers=.06 if forced else 0)
                        outcome=str(response.status_code) if response is not None else detail['failure']
                        result['outcomes'][outcome]=result['outcomes'].get(outcome,0)+1
                        if response is None:
                            result['failures'].append(detail)
                            result['forced_failures']+=int(forced)
                report['comparisons'].append(result)
            old,new=report['comparisons']
            assert old['forced_failures']>=1 and old['failures']
            assert not new['failures'] and new['outcomes']=={'200':args.trials}
            # Also reproduce at the unchanged five-second Uvicorn default. A
            # bounded checkout pause crosses its idle deadline on a reused
            # connection; the corrected client has already retired that socket.
            report['default_lease_boundary']=[]
            for label in ('baseline','corrected'):
                client=httpx.Client(timeout=10) if label=='baseline' else http_client()
                with client:
                    observer=HttpObserver(client,servers,workers,gate,paths,sampler,api.db)
                    warm,_=observer.request('GET','/api/health',{},replica=1,phase='controlled_keepalive')
                    assert warm is not None and warm.status_code==200
                    time.sleep(4.8)
                    response,detail=observer.request('GET','/api/health',{},replica=1,phase='controlled_keepalive',pause_before_headers=.4)
                    report['default_lease_boundary'].append({'policy':label,'outcome':detail})
                    if label=='baseline':assert response is None and detail['failure'] in ('RemoteProtocolError','ReadError','WriteError')
                    else:assert response is not None and response.status_code==200
            with http_client(.04) as client:
                observer=HttpObserver(client,servers,workers,gate,paths,sampler,api.db)
                body={'problem':SMALL,'solvers':['exact'],'time_limit_s':2}
                key=str(uuid4());h={**headers('T0-owner','T0'),'Idempotency-Key':key}
                first,_=observer.request('POST','/api/jobs',h,body,0)
                replay,_=observer.request('POST','/api/jobs',h,body,1,phase='idempotent_replay')
                assert first.status_code==replay.status_code==201 and first.json()['id']==replay.json()['id']
                until=time.monotonic()+20
                while time.monotonic()<until:
                    job=api.db.jobs.find_one({'id':first.json()['id']})
                    if job['state']=='COMPLETED':break
                    time.sleep(.05)
                assert job['state']=='COMPLETED' and verify_stored_result(job['canonical'],job['result'])
                report['actual_optimization_and_replay']={'independently_verified':True,'job_count':api.db.jobs.count_documents({})}
                # Lose the actual 201 response after the server has committed it.
                # Same-key replay goes to the other real API, never a new key.
                ack_gate=TCPGate(('127.0.0.1',urlsplit(servers[0][1]).port))
                try:
                    ack_servers=[(servers[0][0],'http://127.0.0.1:'+str(ack_gate.server.server_address[1])),servers[1]]
                    ack_observer=HttpObserver(client,ack_servers,workers,gate,paths,sampler,api.db)
                    lost_key=str(uuid4());lost_headers={**headers('T0-owner','T0'),'Idempotency-Key':lost_key}
                    ack_gate.lose_next_response()
                    lost,detail=ack_observer.request('POST','/api/jobs',lost_headers,body,0,phase='controlled_ack_loss')
                    assert lost is None and detail['failure'] in ('RemoteProtocolError','ReadError')
                    accepted=api.db.jobs.find_one({'idempotency_key':lost_key})
                    assert accepted is not None
                    replay,_=observer.request('POST','/api/jobs',lost_headers,body,1,phase='idempotent_replay')
                    assert replay.status_code==201 and replay.json()['id']==accepted['id']
                    assert api.db.jobs.count_documents({'idempotency_key':lost_key})==1
                    until=time.monotonic()+20
                    while time.monotonic()<until:
                        accepted=api.db.jobs.find_one({'id':accepted['id']})
                        if accepted['state']=='COMPLETED':break
                        time.sleep(.05)
                    assert accepted['state']=='COMPLETED' and verify_stored_result(accepted['canonical'],accepted['result'])
                    report['controlled_ack_loss']={'failure':detail,'replay_status':replay.status_code,
                        'single_job_for_key':True,'independently_verified':True,'proxy':ack_gate.snapshot()}
                finally:ack_gate.close()
                gate.interrupt()
                try:
                    response,detail=observer.request('GET','/api/health',{},phase='database_outage')
                    detail.update(observer.context());report['controlled_database_outage']=detail
                    assert response is not None and response.status_code==503
                finally:gate.resume()
                response,_=observer.request('GET','/api/health',{})
                assert response is not None and response.status_code==200
                report['database_recovered']=True
                servers[0][0].kill();servers[0][0].wait(timeout=5)
                response,detail=observer.request('GET','/api/health',{},phase='controlled_api_exit')
                report['controlled_api_exit']=detail
                assert response is None and detail['failure']=='ConnectError'
                assert not detail['processes_and_resources']['api'][0]['alive']
            report['status']='REPRODUCED'
            report['resources']=sampler.summary()
    except Exception:
        report['status']='FAIL';raise
    finally:
        if sampler:sampler.close()
        gate.close();save(args.output,report)
        print(json.dumps({'status':report['status'],'scope':report['scope'],
            'comparisons':[{'policy':x['policy'],'outcomes':x['outcomes']} for x in report['comparisons']]}))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trials',type=int,default=160)
    parser.add_argument('--output',type=Path,required=True)
    options=parser.parse_args()
    if not 16<=options.trials<=1000:parser.error('trials must be between 16 and 1000')
    try:run(options)
    except Exception:raise SystemExit(1)
