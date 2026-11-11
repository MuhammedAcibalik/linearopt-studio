"""Real transport failures, exact-source guards and privacy-safe observation."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'scripts'))
from soak_diagnostics import ApiJournal,client_policy,quantiles,route_category


@pytest.mark.parametrize('event,fields',[
    ('private-data',{}),('request_started',{'body':'private-price'}),
    ('request_failed',{'failure':'private-session'}),('request_completed',{'route':'/api/jobs/private'}),
])
def test_diagnostic_journal_rejects_private_fields(tmp_path,event,fields):
    journal=ApiJournal(tmp_path/'journal.json')
    try:
        with pytest.raises(ValueError):journal.event(event,**fields)
        assert journal.snapshot()['recent_events']==[]
    finally:journal.close()


def test_only_route_categories_and_numeric_correlation_survive(tmp_path):
    secret='private-price-geometry-credential'
    journal=ApiJournal(tmp_path/'journal.json')
    try:
        journal.event('request_completed',route=route_category('/api/jobs/'+secret),method='GET',
                      status=200,attempt=7,connection=1,duration_seconds=.01)
        result=journal.snapshot()
        assert secret not in json.dumps(result)
        assert result['recent_events'][0]['route']=='/api/jobs/{job_id}'
    finally:journal.close()


@pytest.mark.parametrize('lease',[.04,1,5])
def test_client_lease_is_shorter_without_changing_limits_or_retrying(lease):
    policy=client_policy(lease)
    assert policy['keepalive_expiry_seconds']<lease
    assert policy['timeout_seconds']==10 and policy['max_connections']==100
    assert policy['max_keepalive_connections']==20 and policy['automatic_transport_retries']==0


def test_quantiles_include_p99_and_empty_samples():
    result=quantiles(list(range(100,0,-1)))
    assert result=={'count':100,'p50':50,'p95':95,'p99':99,'max':100}
    assert quantiles([])=={'count':0,'p50':None,'p95':None,'p99':None,'max':None}


def test_journal_measures_event_loop_stall_without_request_changes(tmp_path):
    import asyncio
    import time
    journal=ApiJournal(tmp_path/'lag.json')
    async def run():
        journal.monitor_loop(asyncio.get_running_loop(),interval=.01)
        await asyncio.sleep(.03)
        time.sleep(.06)  # deliberately block only this synthetic event loop
        await asyncio.sleep(.03)
        value=journal.snapshot()
        assert value['event_loop_samples']>=2
        assert value['event_loop_max_delay_seconds']>=.04
    try:asyncio.run(run())
    finally:journal.close()


def test_independent_scheduler_witness_observes_suspend_and_excludes_credentials(tmp_path,monkeypatch):
    import signal
    import time
    from soak_scheduler import SchedulerCanary
    monkeypatch.setenv('CLERK_SECRET_KEY','private-synthetic-fixture')
    witness=SchedulerCanary(tmp_path/'scheduler.json')
    try:
        names={v.split(b'=',1)[0] for v in Path(f'/proc/{witness.process.pid}/environ').read_bytes().split(b'\0')}
        assert b'CLERK_SECRET_KEY' not in names and b'GITHUB_TOKEN' not in names
        witness.process.send_signal(signal.SIGSTOP)
        time.sleep(.4)
        witness.process.send_signal(signal.SIGCONT)
        deadline=time.monotonic()+3
        while witness.snapshot().get('max_wakeup_delay_seconds',0)<.25 and time.monotonic()<deadline:time.sleep(.05)
        data=witness.snapshot()
        assert data['max_wakeup_delay_seconds']>=.25 and data['recent_delays']
        assert data['observation_only'] is True
        assert 'private-synthetic-fixture' not in json.dumps(data)
    finally:
        witness.process.send_signal(signal.SIGCONT)
        assert witness.close()==0


def test_fault_proxy_accepts_real_mongo_reconnection_burst():
    """Monitors plus pool connections exceed socketserver's old backlog of five."""
    from concurrent.futures import ThreadPoolExecutor
    import threading
    from pymongo import MongoClient
    from staging_support import TCPGate
    gate=TCPGate()
    try:
        assert gate.snapshot()['listen_backlog']==128
        for _ in range(2):
            barrier=threading.Barrier(32)
            def ping(_):
                with MongoClient(gate.uri,connect=False,serverSelectionTimeoutMS=3000,
                                 connectTimeoutMS=3000,socketTimeoutMS=5000) as client:
                    barrier.wait(timeout=10)
                    return client.admin.command('ping')['ok']
            with ThreadPoolExecutor(32) as pool:
                assert list(pool.map(ping,range(32)))==[1.0]*32
            gate.interrupt();gate.resume()
        assert gate.snapshot()['interruptions']==gate.snapshot()['resumptions']==2
    finally:gate.close()


def test_database_fault_association_includes_claim_at_cut_without_marking_queued_jobs():
    from staging_support import database,TCPGate
    from staging_soak import interrupt_database
    from test_worker_reliability import seed
    from job_store import JobStore
    with database() as api:
        store=JobStore(api.db)
        racing=seed(store,api,org='T0');unrelated=seed(store,api,org='T1')
        gate=TCPGate()
        class Cut:
            def interrupt(self):
                assert store.claim(api.db.jobs.find_one({'id':racing['id']}),'controlled-race')
                gate.interrupt()
            def resume(self):gate.resume()
        try:
            affected=interrupt_database(Cut(),api.db)
            assert racing['id'] in affected and unrelated['id'] not in affected
            assert not gate.snapshot()['enabled']
        finally:gate.close()


def test_later_worker_kill_cannot_reclassify_historical_failure_as_expected():
    from staging_support import database
    from staging_soak import active_worker_jobs
    from test_worker_reliability import seed
    from job_store import JobStore
    with database() as api:
        store=JobStore(api.db);owner='test-worker-process-4321'
        def claimed(org='T0',worker=owner):
            job=seed(store,api,org=org)
            return store.claim(api.db.jobs.find_one({'id':job['id']}),worker)
        historical=claimed()
        assert store.fail(historical,'database_unavailable',retryable=False)
        queued=claimed('T1')
        assert store.fail(queued,'database_unavailable',retryable=True)
        running=claimed();verifying=claimed()
        assert store.event(verifying,{'stage':'VERIFYING'})
        other=claimed('T2','another-worker')
        affected=active_worker_jobs(api.db,4321)
        assert affected=={running['id'],verifying['id']}
        assert not affected.intersection({historical['id'],queued['id'],other['id']})


def test_clean_committed_source_guard_rejects_changes_and_untracked_code(tmp_path,monkeypatch):
    # Scratch SCM fixture only; the application checkout and its branch stay untouched.
    repo=tmp_path/'source';repo.mkdir();(repo/'backend').mkdir()
    def git(*args):return subprocess.check_output(['git',*args],cwd=repo,text=True)
    git('init','-q');(repo/'tracked.txt').write_text('stable\n');git('add','tracked.txt')
    git('-c','user.name=Synthetic test','-c','user.email=synthetic@invalid','commit','-qm','fixture')
    import staging_soak
    monkeypatch.setattr(staging_soak,'ROOT',repo/'backend')
    original=staging_soak.committed_source()
    (repo/'tracked.txt').write_text('changed\n')
    with pytest.raises(RuntimeError):staging_soak.committed_source()
    (repo/'tracked.txt').write_text('stable\n');(repo/'backend/untracked.py').write_text('pass\n')
    with pytest.raises(RuntimeError):staging_soak.committed_source()
    (repo/'backend/untracked.py').unlink()
    assert staging_soak.committed_source()==original


def test_actual_idle_close_race_fixed_and_other_faults_remain_visible(tmp_path):
    output=tmp_path/'reproduction.json'
    env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','MKL_NUM_THREADS':'1','NUMEXPR_NUM_THREADS':'1',
         'CLERK_SECRET_KEY':'','CLERK_PUBLISHABLE_KEY':''}
    run=subprocess.run([sys.executable,str(ROOT/'scripts/reproduce_soak_transport.py'),'--trials','24',
                        '--output',str(output)],env=env,capture_output=True,text=True,timeout=90)
    assert run.returncode==0,run.stdout[-1500:]
    data=json.loads(output.read_text());old,new=data['comparisons']
    assert data['status']=='REPRODUCED' and old['forced_failures']>=1 and old['failures']
    assert new['outcomes']=={'200':24} and not new['failures']
    boundary=data['default_lease_boundary']
    assert boundary[0]['outcome']['failure'] in ('RemoteProtocolError','ReadError','WriteError')
    assert boundary[1]['outcome']['status']==200
    for error in old['failures']:
        assert error['failure'] in ('RemoteProtocolError','ReadError','WriteError')
        assert error['method']=='GET' and error['route']=='/api/health'
        assert error['database_proxy']['enabled'] is True
        assert all(p['alive'] for p in error['processes_and_resources']['api'])
        assert all(p['alive'] for p in error['processes_and_resources']['worker'])
        assert error['trace'] and error['api_journals'][0]['counters'].get('http_keepalive_expired',0)>0
    assert data['controlled_database_outage']['status']==503 and data['database_recovered']
    assert data['actual_optimization_and_replay']=={'independently_verified':True,'job_count':1}
    ack=data['controlled_ack_loss']
    assert ack['single_job_for_key'] and ack['independently_verified'] and ack['replay_status']==201
    assert ack['proxy']['response_drops']==1
    assert ack['failure']['method']=='POST' and ack['failure']['route']=='/api/jobs'
    assert ack['failure']['processes_and_resources']['api'][0]['alive']
    error=data['controlled_api_exit']
    assert error['failure']=='ConnectError' and not error['processes_and_resources']['api'][0]['alive']
    assert sum(e['event']=='connection.connect_tcp.started' for e in error['trace'])==1


def test_unexpected_real_api_exit_fails_ordinary_soak(tmp_path):
    output=tmp_path/'negative.json'
    bootstrap='''import sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import staging_soak
from types import SimpleNamespace
from soak_diagnostics import HttpObserver
original=HttpObserver.request
killed=False
def fail(self,*args,**kwargs):
 global killed
 if not killed:
  killed=True;self.servers[0][0].kill();self.servers[0][0].wait(timeout=5)
 return original(self,*args,**kwargs)
HttpObserver.request=fail
try:staging_soak.run(SimpleNamespace(duration=10,interval=2,tenants=3,require_hard=False,output=Path(sys.argv[2])))
except Exception:raise SystemExit(1)
'''
    env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','MKL_NUM_THREADS':'1','NUMEXPR_NUM_THREADS':'1',
         'CLERK_SECRET_KEY':'','CLERK_PUBLISHABLE_KEY':''}
    result=subprocess.run([sys.executable,'-c',bootstrap,str(ROOT/'scripts'),str(output)],
        env=env,capture_output=True,text=True,timeout=45)
    assert result.returncode==1
    value=json.loads(output.read_text())
    assert value['status']=='FAIL' and value['unexpected_requests']>0
    assert value['error_categories'].get('ConnectError',0)>0
    assert any(not e['processes_and_resources']['api'][0]['alive'] for e in value['failure_samples'])


def test_real_read_timeout_remains_failure_with_scheduler_diagnostics(tmp_path):
    output=tmp_path/'timeout.json'
    bootstrap='''import sys,signal,threading
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import staging_soak
from types import SimpleNamespace
from soak_diagnostics import HttpObserver
original=HttpObserver.request
stopped=False
victim=None
timer=None
def resume():
 if victim is not None and victim.poll() is None:victim.send_signal(signal.SIGCONT)
def fail(self,*args,**kwargs):
 global stopped,victim,timer
 if not stopped:
  stopped=True;victim=self.servers[0][0];victim.send_signal(signal.SIGSTOP)
  timer=threading.Timer(12,resume);timer.start()
 return original(self,*args,**kwargs)
HttpObserver.request=fail
try:staging_soak.run(SimpleNamespace(duration=10,interval=2,tenants=3,require_hard=False,output=Path(sys.argv[2])))
except Exception:raise SystemExit(1)
finally:
 resume()
 if timer is not None:timer.cancel();timer.join(timeout=2)
'''
    env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','MKL_NUM_THREADS':'1','NUMEXPR_NUM_THREADS':'1',
         'CLERK_SECRET_KEY':'','CLERK_PUBLISHABLE_KEY':''}
    result=subprocess.run([sys.executable,'-c',bootstrap,str(ROOT/'scripts'),str(output)],
        env=env,capture_output=True,text=True,timeout=50)
    assert result.returncode==1
    value=json.loads(output.read_text())
    assert value['status']=='FAIL' and value['error_categories'].get('ReadTimeout',0)>0
    assert value['scheduler_witness']['samples']>0 and value['scheduler_exit_code']==0
    assert value['process_cleanup']=={'api_exit_codes':[0,0],'worker_exit_codes':[0,0]}
    errors=[e for e in value['failure_samples'] if e.get('failure')=='ReadTimeout']
    assert errors and all(e['scheduler_witness']['observation_only'] for e in errors)
