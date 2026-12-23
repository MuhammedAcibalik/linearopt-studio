"""Staging guard failures and real BSON operational serialization regressions."""
import json
import os
from pathlib import Path
import subprocess
import sys

from bson.int64 import Int64
import pytest

from test_authorization import api,mongo_store
import telemetry

ROOT=Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('root',['missing','fake_filesystem'])
def test_application_containment_gate_blocks_before_workload(root,tmp_path):
    out=tmp_path/'containment.json'
    env={'PATH':os.environ.get('PATH',''),'CLERK_SECRET_KEY':'','CLERK_PUBLISHABLE_KEY':'',
         'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1'}
    if root=='fake_filesystem':env['LINEAROPT_CGROUP_ROOT']=str(tmp_path)
    result=subprocess.run([sys.executable,str(ROOT/'scripts/staging_containment.py'),'--output',str(out)],
        env=env,capture_output=True,text=True,timeout=10)
    assert result.returncode==2
    report=json.loads(out.read_text())
    assert report['status']=='BLOCKED — staging infrastructure required'
    assert report['solver_launched'] is False and report['scenarios']==[]
    assert not list(tmp_path.glob('job-*'))


def test_real_bson_int64_queue_and_counter_values_are_exported(api,monkeypatch):
    api.db.users.update_one({'user_id':'owner'},{'$set':{'platform_role':'platform_admin'}})
    monkeypatch.setenv('PLATFORM_ADMIN_USER_IDS','owner');monkeypatch.setenv('REQUIRE_ADMIN_MFA','true')
    api.db.worker_telemetry.insert_one({'id':'isolated-metric-worker','queue_depth':Int64(2),
        'oldest_queued_age_s':Int64(180),'operational_signals':{'events':{'worker_crash':Int64(2**33)},
         'completions':{'GLOBAL_OPTIMAL':Int64(2**33)},'job_histogram':[{'le_seconds':'inf','count':Int64(2**33)}],
         'queue_histogram':[],'sums':[]}})
    api.db.worker_telemetry.update_one({'id':'isolated-metric-worker'},[{'$set':{'last_seen':'$$NOW'}}])
    assert isinstance(api.db.worker_telemetry.find_one({})['oldest_queued_age_s'],Int64)
    response=api.client.get('/api/admin/metrics',headers=api.headers(fva=[0,0]))
    assert response.status_code==200
    text=response.text
    assert 'linearopt_queue_depth 2\n' in text and 'linearopt_oldest_queued_age_seconds 180\n' in text
    assert 'linearopt_worker_events_total{event="worker_crash"} 8589934592' in text
    assert 'linearopt_worker_job_duration_seconds_count 8589934592' in text


def test_exporter_excludes_boolean_and_private_signal_values():
    result=telemetry.worker_prometheus([{'events':{'oom':True,'private-identity':99},
        'completions':{'GLOBAL_OPTIMAL':True},'job_histogram':[{'le_seconds':'inf','count':True}],
        'queue_histogram':[],'sums':[{'kind':'job','route':'all','value':True}]}])
    assert 'True' not in result and 'private-identity' not in result
    assert 'event="oom"' not in result


def test_actual_prometheus_scrape_and_operational_fault_pipeline(tmp_path):
    report=tmp_path/'observability.json'
    env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','MKL_NUM_THREADS':'1','NUMEXPR_NUM_THREADS':'1'}
    # Match the real hosted CPU boundary before importing the actual script.
    # runpy reads committed code unchanged; resource checks remain enabled.
    bootstrap='import os,sys,runpy;from pathlib import Path;os.sched_setaffinity(0,sorted(os.sched_getaffinity(0))[:2]);script=sys.argv[1];sys.argv=sys.argv[1:];sys.path.insert(0,str(Path(script).parent));runpy.run_path(script,run_name="__main__")'
    result=subprocess.run([sys.executable,'-c',bootstrap,str(ROOT/'scripts/staging_observability.py'),'--output',str(report)],
        env=env,capture_output=True,text=True,timeout=300)
    assert result.returncode==0,result.stdout[-2000:]
    value=json.loads(report.read_text())
    assert value['status']=='PASS' and len(value['scenarios'])==7
    assert value['external_alert_routing']=='NOT CONFIGURED'
    assert value['application_kernel_oom']=='BLOCKED — staging infrastructure required'


def test_actual_soak_smoke_does_not_claim_one_hour_evidence(tmp_path):
    report=tmp_path/'soak.json'
    env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','MKL_NUM_THREADS':'1','NUMEXPR_NUM_THREADS':'1'}
    result=subprocess.run([sys.executable,str(ROOT/'scripts/staging_soak.py'),'--duration','75','--interval','3',
        '--tenants','2','--output',str(report)],env=env,capture_output=True,text=True,timeout=130)
    assert result.returncode==0,result.stdout[-2000:]
    value=json.loads(report.read_text())
    assert value['status']=='SMOKE_PASS' and value['elapsed_seconds']>=75
    assert value['workload_seconds']>=75 and value['warmup_seconds']>=0
    assert value['job_count']>0 and value['worker_restarts']>0 and value['database_interruptions']>0
    assert value['duplicate_jobs']==value['orphan_processes']==value['unreleased_admissions']==0


def test_e2e_database_cleanup_failure_still_deletes_every_owned_identity(tmp_path,monkeypatch):
    """Cleanup unit fault, deliberately NOT a real-login PASS claim."""
    from contextlib import nullcontext
    from types import SimpleNamespace
    from scripts import staging_e2e as gate
    accounts=[];deleted=[]
    class Session:
        headers={}
        def get(self,url,params=None,**kwargs):
            body={'environment_type':'development'} if url.endswith('/instance') else [
                a for a in accounts if a['email_addresses'][0]['email_address']==params['email_address']]
            return SimpleNamespace(status_code=200,json=lambda:body)
        def post(self,url,json,**kwargs):
            account={'id':'owned-'+str(len(accounts)),'private_metadata':json['private_metadata'],
                     'email_addresses':[{'email_address':json['email_address'][0]}]}
            accounts.append(account)
            return SimpleNamespace(status_code=201,json=lambda:account)
        def delete(self,url,**kwargs):
            deleted.append(url.rsplit('/',1)[-1]);return SimpleNamespace(status_code=200)
    class Database:
        def list_collection_names(self):return []
        def __getitem__(self,name):return self
        def insert_one(self,value):pass
        def find_one(self,query):raise OSError('synthetic DB cleanup failure')
    class Client:
        def __init__(self,*args,**kwargs):pass
        def __getitem__(self,name):return Database()
        def close(self):pass
    def fail_typecheck(*args,**kwargs):raise RuntimeError('synthetic pre-browser typecheck failure')
    monkeypatch.setenv('CLERK_SECRET_KEY','sk_'+'test_fixture')
    monkeypatch.setenv('CLERK_PUBLISHABLE_KEY','pk_'+'test_fixture')
    monkeypatch.delenv('GITHUB_ACTIONS',raising=False)
    # This unit fault must reach identity cleanup. Kernel enforcement has its own real-process gate.
    monkeypatch.setattr(gate.containment,'service_ready',lambda:True)
    monkeypatch.setattr(gate.requests,'Session',Session)
    monkeypatch.setattr(gate,'MongoClient',Client)
    monkeypatch.setattr(gate.socket,'socket',lambda:nullcontext(SimpleNamespace(bind=lambda value:None,setsockopt=lambda *args:None)))
    monkeypatch.setattr(gate.subprocess,'Popen',fail_typecheck)
    output=tmp_path/'cleanup.json'
    assert gate.run(SimpleNamespace(output=output,signup=False,large_input=False,browser_only=False))==1
    value=json.loads(output.read_text())
    assert value['status']=='FAIL' and value['phase']=='frontend_typecheck'
    assert len(accounts)==len(deleted)==4
    assert value['cleanup']=={'synthetic_identities':True,'owned_processes_and_databases':False}
    assert not list(tmp_path.glob('*identities*'))


def test_e2e_port_preflight_rejects_live_listener_and_accepts_real_time_wait():
    import socket
    from scripts.staging_e2e import check_loopback_ports
    with socket.socket() as server:
        server.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        server.bind(('127.0.0.1',0));server.listen(1);port=server.getsockname()[1]
        with pytest.raises(OSError):check_loopback_ports((port,))
        with socket.create_connection(('127.0.0.1',port),timeout=2) as client:
            peer,_=server.accept();peer.close()  # server actively closes: real TIME_WAIT
            assert client.recv(1)==b''
    with socket.socket() as naive:
        with pytest.raises(OSError):naive.bind(('127.0.0.1',port))
    check_loopback_ports((port,))


def test_soak_failure_diagnostics_and_foreign_tenant_selection_are_private(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT/'scripts'))
    from staging_soak import failure_detail,foreign_viewer
    import httpx
    private='private-financial-geometry-session'
    result=failure_detail('POST','/api/jobs/'+private+'/cancel',httpx.ReadTimeout(private),10.1234)
    assert result=={'method':'POST','route':'/api/jobs/{job_id}/cancel','failure':'ReadTimeout','duration_seconds':10.123}
    assert private not in json.dumps(result)
    assert failure_detail('GET','/api/jobs?token='+private,RuntimeError(private),1)['route']=='/unclassified'
    for tenant in ('T0','T1','T2'):
        assert foreign_viewer(tenant)!=tenant and foreign_viewer(tenant) in ('T0','T1')


def test_browser_cleanup_reaps_real_detached_descendants_and_rejects_survivors(monkeypatch):
    import time
    from uuid import uuid4
    from scripts import staging_e2e as gate
    from worker_resources import marked_processes,terminate_execution
    execution=str(uuid4());report={}
    script='import subprocess,sys,time;subprocess.Popen([sys.executable,"-c","import time;time.sleep(60)"],start_new_session=True);print("READY",flush=True);time.sleep(60)'
    child=subprocess.Popen([sys.executable,'-c',script],stdout=subprocess.PIPE,text=True,start_new_session=True,
        env={'PATH':os.environ.get('PATH',''),'LINEAROPT_EXECUTION_ID':execution})
    try:
        assert child.stdout.readline().strip()=='READY'
        deadline=time.monotonic()+3
        while len(marked_processes(execution))<2 and time.monotonic()<deadline:time.sleep(.02)
        assert len(marked_processes(execution))>=2
        child.terminate();child.wait(timeout=3)
        gate.reap_browser(execution,report)
        assert report['browser_orphans_remaining']==0 and not marked_processes(execution)
        monkeypatch.setattr(gate,'terminate_execution',lambda execution:{'cleanup_s':0,'orphans_remaining':1})
        with pytest.raises(RuntimeError):gate.reap_browser(execution,report)
        assert report['browser_orphans_remaining']==1
    finally:
        if child.poll() is None:child.kill();child.wait(timeout=3)
        terminate_execution(execution)
