"""Actual multi-tenant API/Worker/MongoDB soak; synthetic loopback data only.

Default duration is one hour. Short runs are SMOKE, never an hour-soak PASS.
No production credentials, raw datasets, JWTs or resource identifiers are logged.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import signal
import sys
import threading
import time
import tempfile
import subprocess

from staging_support import database,TCPGate,worker,start_api_process,stop_worker,headers,save,sample_process,ROOT
import httpx
from job_store import JobStore,TERMINAL
from worker_resources import capacity,marked_processes,terminate_execution
from recovery_integrity import verify_stored_result
from soak_diagnostics import HttpObserver,ResourceSampler,http_client,client_policy,quantiles,read_journal
from soak_scheduler import SchedulerCanary

SMALL={'stocks':[{'code':'S','length_mm':1000}], 'parts':[{'code':'P','length_mm':400,'quantity':2}], 'objectives':['stock_count']}
MEDIUM={'stocks':[{'code':'S','length_mm':6000}],'parts':[{'code':'P'+str(i),'length_mm':257+i*43,'quantity':20} for i in range(10)],'objectives':['stock_count','scrap_length']}


def failure_detail(method,path,cause,elapsed):
    """Finite operational diagnostics; never exception text, IDs or bodies."""
    route=path if path in ('/api/jobs','/api/health') else '/unclassified'
    if path.startswith('/api/jobs/'):
        route='/api/jobs/{job_id}/cancel' if path.endswith('/cancel') else '/api/jobs/{job_id}'
    elif path.startswith('/api/team/'):route='/api/team/{member_id}'
    allowed={'ConnectTimeout','ReadTimeout','WriteTimeout','PoolTimeout','ConnectError','ReadError','WriteError','RemoteProtocolError'}
    code=cause if type(cause) is int and 100<=cause<=599 else type(cause).__name__
    if not isinstance(code,int) and code not in allowed:code='HTTPError'
    return {'method':method if method in ('GET','POST','PATCH') else 'other','route':route,
            'failure':code,'duration_seconds':round(elapsed,3)}


def foreign_viewer(org):
    # Admission/backpressure may leave T1 as the first successful tenant.
    # A T1 viewer then has legitimate access; select a different tenant explicitly.
    return 'T0' if org=='T1' else 'T1'


def interrupt_database(gate,db):
    # A worker may acquire a queued row between the pre-fault read and the cut.
    # Read both sides through the independent control connection; only observed
    # active rows are associated with the actual cut, never every queued row.
    def active():
        return {d['id'] for d in db.jobs.find({'state':{'$in':['RUNNING','VERIFYING']}},{'id':1})}
    affected=active()
    gate.interrupt()
    try:return affected|active()
    except Exception:
        gate.resume()
        raise


def active_worker_jobs(db,pid):
    # Historical failures owned by this process must never become "expected"
    # merely because the harness kills that worker at a later time.
    return {d['id'] for d in db.jobs.find({'worker_id':'test-worker-process-'+str(pid),
        'state':{'$in':['RUNNING','VERIFYING']}},{'id':1})}


def source_digest():
    digest=hashlib.sha256()
    for file in sorted(ROOT.rglob('*.py')):
        if not any(p in ('.venv','__pycache__') for p in file.parts):
            digest.update(str(file.relative_to(ROOT)).encode());digest.update(file.read_bytes())
    return digest.hexdigest()


def committed_source():
    """An hour certificate requires a clean, exact committed checkout."""
    directory=ROOT.parent
    def git(*args):return subprocess.check_output(['git',*args],cwd=directory,text=True).strip()
    if git('status','--porcelain','--untracked-files=all'):
        raise RuntimeError('hour_requires_clean_committed_source')
    return {'commit':git('rev-parse','HEAD'),'tree':git('rev-parse','HEAD^{tree}')}


def run(args):
    if args.duration<10 or args.interval<2 or not 2<=args.tenants<=4:raise ValueError('unsafe_soak_configuration')
    cap=capacity()
    if args.require_hard:
        import containment
        os.environ['LINEAROPT_EXECUTION_MODE']='cgroup'
        containment.root()
        if os.geteuid()==0 or not containment.probe():raise RuntimeError('safe_delegated_staging_required')
    if not cap.reliable or cap.available_bytes<3*1024**3:
        blocked={'status':'BLOCKED — staging infrastructure required','reason':'insufficient_safe_soak_capacity',
                 'memory_limit_bytes':cap.memory_bytes,'available_bytes':cap.available_bytes,
                 'current_bytes':cap.current_bytes,'cpu_units':cap.cpu_units}
        save(args.output,blocked);print(json.dumps(blocked))
        raise RuntimeError('insufficient_safe_soak_capacity')
    report={'status':'RUNNING','requested_seconds':args.duration,'authentication':'isolated ephemeral RSA, NOT real Clerk',
        'execution_mode':'cgroup_v2' if args.require_hard else 'supervised Development fallback; NOT hard containment evidence',
        'source_digest_start':source_digest(),'requests':Counter(),'proof_statuses':Counter(),
        'iterations':0,'worker_restarts':0,'database_interruptions':0,'authorization_changes':0,
        'rejected_fencing_writes':0,'duplicate_jobs':0,'orphan_processes':0,'unexpected_requests':0,
        'peak_worker_rss_bytes':0,'peak_cgroup_usage_bytes':0,'latency_seconds':[],'failure_samples':[],
        'client_policy':client_policy(),'error_categories':Counter(),'api_restarts':0,'process_events':[]}
    if args.duration>=3600:report['committed_source_start']=committed_source()
    started=time.monotonic();jobs=[];servers=[];workers=[];gate=TCPGate();deferred={}
    sampler=None;observer=None;scheduler=None;observed_executions=set();controlled_jobs=set()
    measurements=threading.Lock()
    try:
        with tempfile.TemporaryDirectory(prefix='linearopt-soak-observe-') as td,database(args.tenants) as api,http_client() as client,ThreadPoolExecutor(args.tenants) as pool:
            store=JobStore(api.db)
            journals=[Path(td)/('api-'+str(i)+'.json') for i in range(2)]
            servers=[start_api_process(api,mongo_uri=gate.uri,diagnostics=journals[i]) for i in range(2)]
            workers=[worker(api,gate.uri,args.require_hard),worker(api,gate.uri,args.require_hard)]
            scheduler=SchedulerCanary(Path(td)/'scheduler.json')
            api.cleanup.append(scheduler.close)
            sampler=ResourceSampler(servers,workers)
            observer=HttpObserver(client,servers,workers,gate,journals,sampler,api.db,scheduler)
            workload_started=time.monotonic()
            last_progress=workload_started
            report['warmup_seconds']=round(workload_started-started,3)
            report['process_events']=[{'kind':kind,'slot':i,'event':'ready','workload_seconds':0}
                for kind in ('api','worker') for i in range(2)]
            def request(method,path,uid,org,body=None,key=None,replica=0,allowed=(200,),phase='healthy'):
                h=headers(uid,org)
                if key:h['Idempotency-Key']=key
                r,detail=observer.request(method,path,h,body,replica,phase)
                with measurements:
                    report['latency_seconds'].append(detail['duration_seconds'])
                    if r is None:
                        report['requests']['transport_error']+=1;report['unexpected_requests']+=1
                        report['error_categories'][detail['failure']]+=1
                        report['failure_samples'].append(detail)
                        return None
                    report['requests'][str(r.status_code)]+=1
                    if r.status_code not in allowed:
                        report['unexpected_requests']+=1
                        report['error_categories']['http_'+str(r.status_code)]+=1
                        detail.update(observer.context());report['failure_samples'].append(detail)
                return r
            deadline=workload_started+args.duration
            while time.monotonic()<deadline:
                cycle=time.monotonic();n=report['iterations']
                def submit(i):
                    org='T'+str(i);key='soak-'+str(n)+'-'+str(i)
                    body={'problem':deepcopy(MEDIUM if n%15 in (3,7) else SMALL),'solvers':['exact'],'time_limit_s':2}
                    if i in deferred:key,body=deferred[i]
                    r=request('POST','/api/jobs',org+'-owner',org,body,key,i,allowed=(201,429))
                    if r is not None and r.status_code==429:
                        deferred[i]=(key,body)
                        with measurements:report['expected_backpressure']=report.get('expected_backpressure',0)+1
                        return None
                    if r is None:
                        # Preserve uncertain HTTP identity for the next attempt.
                        # The failed request STILL fails the strict soak gate.
                        deferred[i]=(key,body)
                        return None
                    if r.status_code!=201:return None
                    deferred.pop(i,None)
                    job=r.json()['id']
                    again=request('POST','/api/jobs',org+'-owner',org,body,key,i+1,allowed=(201,429),phase='idempotent_replay')
                    if again is not None and again.status_code==201 and again.json()['id']!=job:report['duplicate_jobs']+=1
                    return (org,job)
                new=[j for j in pool.map(submit,range(args.tenants)) if j];jobs.extend(new)
                for active in api.db.jobs.find({'state':{'$in':['RUNNING','VERIFYING']}},{'execution_id':1}):
                    if active.get('execution_id'):observed_executions.add(active['execution_id'])
                if n%15==3:
                    for org,jid in new:request('POST','/api/jobs/'+jid+'/cancel',org+'-owner',org,phase='cancellation')
                if n%15==7 and new:
                    org,jid=new[0];until=time.monotonic()+3
                    claim=None
                    while time.monotonic()<until and claim is None:
                        docs=[api.db.jobs.find_one({'id':cand_id}) for _,cand_id in new]
                        for current in docs:
                            if current and current['state'] in ('RUNNING','VERIFYING'):
                                jid=current['id'];claim=current;break
                        if claim or all(d and d['state'] in TERMINAL for d in docs):break
                        time.sleep(.03)
                    index=next((i for i,p in enumerate(workers) if claim and claim['worker_id'].endswith(str(p.pid))),0)
                    victim=workers[index]
                    controlled_jobs.update(active_worker_jobs(api.db,victim.pid))
                    victim.kill();victim.wait(timeout=5)
                    controlled_jobs.update(active_worker_jobs(api.db,victim.pid))
                    report['process_events'].append({'kind':'worker','slot':index,'event':'controlled_kill',
                        'exit_code':victim.returncode,'workload_seconds':round(time.monotonic()-workload_started,3)})
                    workers[index]=worker(api,gate.uri,args.require_hard);report['worker_restarts']+=1
                    report['process_events'].append({'kind':'worker','slot':index,'event':'ready',
                        'workload_seconds':round(time.monotonic()-workload_started,3)})
                    if claim:
                        until=time.monotonic()+8
                        while time.monotonic()<until:
                            current=api.db.jobs.find_one({'id':jid})
                            if current.get('execution_generation',0)>claim['execution_generation'] or current['state'] in TERMINAL:break
                            time.sleep(.1)
                        # A dead owner's result is checked only after replacement/expiry.
                        if current.get('execution_generation',0)>claim['execution_generation'] or current['state'] in TERMINAL:
                            assert not store.finish(claim,{'status':'UNKNOWN'})
                            report['rejected_fencing_writes']+=1
                if n%15==2:
                    controlled_jobs.update(interrupt_database(gate,api.db))
                    report['process_events'].append({'kind':'database_proxy','event':'controlled_interrupt',
                        'workload_seconds':round(time.monotonic()-workload_started,3)})
                    try:
                        tick=time.monotonic()
                        # MongoDB transport is broken, NOT HTTP. The live API must
                        # return its real 503; an HTTP disconnect still fails.
                        request('GET','/api/health','T0-owner','T0',allowed=(503,),phase='database_outage')
                        report['database_outage_seconds_last']=time.monotonic()-tick
                    finally:
                        gate.resume()
                        report['process_events'].append({'kind':'database_proxy','event':'resume',
                            'workload_seconds':round(time.monotonic()-workload_started,3)})
                    report['database_interruptions']+=1
                if n%15==4:
                    request('PATCH','/api/team/member-T0-planner','T0-owner','T0',{'role':'viewer'},phase='authorization_change')
                    request('POST','/api/jobs','T0-planner','T0',{'problem':SMALL},allowed=(403,),phase='authorization_denial')
                    request('PATCH','/api/team/member-T0-planner','T0-owner','T0',{'role':'planner'},phase='authorization_change')
                    report['authorization_changes']+=2
                if new:
                    org,jid=new[0]
                    foreign=foreign_viewer(org)
                    request('GET','/api/jobs/'+jid,foreign+'-viewer',foreign,allowed=(404,),phase='tenant_denial')
                report['iterations']+=1
                for p in workers:report['peak_worker_rss_bytes']=max(report['peak_worker_rss_bytes'],sample_process(p.pid))
                report['peak_cgroup_usage_bytes']=max(report['peak_cgroup_usage_bytes'],capacity().current_bytes)
                report['elapsed_seconds']=round(time.monotonic()-started,3)
                report['workload_seconds']=round(time.monotonic()-workload_started,3)
                if any(p.poll() is not None for p,_ in servers) or any(p.poll() is not None for p in workers) or scheduler.process.poll() is not None:
                    report['liveness_failure']=observer.context();raise RuntimeError('unplanned_process_exit')
                if report['unexpected_requests']>=32:raise RuntimeError('bounded_failure_evidence_limit_reached')
                save(args.output,report)
                if time.monotonic()-last_progress>=30:
                    print(json.dumps({k:report[k] for k in ('status','workload_seconds','iterations',
                        'unexpected_requests','worker_restarts','database_interruptions')}),flush=True)
                    last_progress=time.monotonic()
                remaining=min(args.interval-(time.monotonic()-cycle),deadline-time.monotonic())
                if remaining>0:time.sleep(remaining)  # bounded <= configured short sampling interval
            report['workload_seconds']=round(time.monotonic()-workload_started,3)
            until=time.monotonic()+120
            while api.db.jobs.count_documents({'state':{'$nin':list(TERMINAL)}}) and time.monotonic()<until:time.sleep(.2)
            assert not api.db.jobs.count_documents({'state':{'$nin':list(TERMINAL)}}),'undrained_jobs'
            until=time.monotonic()+5
            while time.monotonic()<until and any(d.get('entries') for d in api.db.worker_resources.find({})):
                time.sleep(.1)
            report['expected_fault_job_failures']=Counter();report['unexpected_job_failures']=Counter()
            report['job_failure_samples']=[]
            report['certified_results_verified']=0
            for job in api.db.jobs.find({}):
                result=job.get('result',{})
                if args.require_hard and job.get('execution_metrics',{}).get('duration_s') is not None:
                    assert job['execution_metrics']['hard_memory_enforced'] is True
                if job['state']=='COMPLETED':
                    assert result.get('certification') and verify_stored_result(job['canonical'],result)
                    report['certified_results_verified']+=1
                if job['state']=='FAILED':
                    code=job.get('failure_code','unknown')
                    expected=job['id'] in controlled_jobs and code in {'lease_retry_exhausted','database_unavailable','execution_process_exit','worker_shutdown'}
                    report['expected_fault_job_failures' if expected else 'unexpected_job_failures'][code]+=1
                    if len(report['job_failure_samples'])<32:
                        # Deliberately omit document IDs, payloads, results and
                        # arbitrary stored strings. Keep evidence even on FAIL.
                        known={'lease_retry_exhausted','database_unavailable','execution_process_exit',
                            'worker_shutdown','execution_timeout','ownership_lost','execution_supervision_error'}
                        report['job_failure_samples'].append({'failure':code if code in known else 'other',
                            'attempt':job.get('attempt',0),'touched_controlled_fault':job['id'] in controlled_jobs,
                            'expected_fault':expected})
                report['proof_statuses'][job.get('result_status','UNKNOWN')]+=1
                if job.get('execution_id'):observed_executions.add(job['execution_id'])
                observed_executions.update(e['execution_id'] for e in job.get('events',[]) if e.get('execution_id'))
            # One /proc pass covers every observed generation, not only the last
            # execution stored on each job. Never emit identifiers or environments.
            for path in Path('/proc').iterdir():
                if not path.name.isdigit():continue
                try:
                    values=(path/'environ').read_bytes().split(b'\0')
                    match=next((v.split(b'=',1)[1].decode() for v in values if v.startswith(b'LINEAROPT_EXECUTION_ID=')),None)
                    if match in observed_executions:
                        from worker_resources import process_info
                        info=process_info(path.name)
                        if info and info['state']!='Z':report['orphan_processes']+=1
                except (OSError,UnicodeError):pass
            report['execution_generations_checked']=len(observed_executions)
            report['job_count']=api.db.jobs.count_documents({})
            report['job_retries']=sum(max(0,j.get('attempt',0)-1) for j in api.db.jobs.find({}, {'attempt':1}))
            report['unreleased_admissions']=sum(len(o.get('job_admissions',{})) for o in api.db.organizations.find({}))
            report['unfinished_process_resources']=sum(len(d.get('entries',{})) for d in api.db.worker_resources.find({}))
            report['elapsed_seconds']=round(time.monotonic()-started,3)
            report['throughput_jobs_per_second']=round(report['job_count']/report['elapsed_seconds'],6)
            report['request_latency']=quantiles(report.pop('latency_seconds'))
            joblat=[d['completion_latency_ms']/1000 for d in api.db.jobs.find({'completion_latency_ms':{'$type':'number'}})]
            report['job_latency_seconds']=quantiles(joblat)
            report['resources']=sampler.summary()
            report['api_diagnostics']=[read_journal(p) for p in journals]
            report['scheduler_witness']=scheduler.snapshot()
            assert report['scheduler_witness'].get('samples',0)>0,'missing_independent_scheduler_evidence'
            report['database_proxy']=gate.snapshot()
            report['source_digest_end']=source_digest()
            assert not report['duplicate_jobs'] and not report['orphan_processes'] and not report['unreleased_admissions'] and not report['unexpected_requests'] and not report['unfinished_process_resources']
            assert not report['unexpected_job_failures'],'unexplained_job_failure'
            assert report['resources']['last']['reliable'] and report['resources']['peaks']['cgroup_memory_bytes']<=cap.memory_bytes
            assert report['resources']['cgroup_average_cpu_cores'] is not None and report['resources']['cgroup_average_cpu_cores']<=cap.cpu_units/1000+.2
            assert report['certified_results_verified']>0 and report['worker_restarts']>0 and report['database_interruptions']>0
            assert report['source_digest_start']==report['source_digest_end'],'source_changed_during_soak'
            if args.duration>=3600:
                report['committed_source_end']=committed_source()
                assert report['committed_source_start']==report['committed_source_end']
                assert args.tenants>=3 and report['workload_seconds']>=3600
            report['status']='PASS' if args.duration>=3600 else 'SMOKE_PASS'
    except KeyboardInterrupt:
        report['status']='ABORTED';report['failure']='operator_interrupted_rehearsal'
        raise
    except Exception:
        report['status']='FAIL';report['failure']='soak_invariant_or_infrastructure_failure'
        raise
    finally:
        if sampler:sampler.close()
        if scheduler:
            report['scheduler_exit_code']=scheduler.close()
            report['scheduler_witness']=scheduler.snapshot()
        gate.resume()
        for p in workers:stop_worker(p)
        for p,_ in servers:stop_worker(p)
        report['process_cleanup']={'api_exit_codes':[p.returncode for p,_ in servers],
                                   'worker_exit_codes':[p.returncode for p in workers]}
        if report['status'] in ('PASS','SMOKE_PASS') and any(p.returncode!=0 for p in [*[p for p,_ in servers],*workers]):
            report['status']='FAIL';report['failure']='process_cleanup_did_not_exit_cleanly'
        if report['status'] in ('PASS','SMOKE_PASS') and report.get('scheduler_exit_code')!=0:
            report['status']='FAIL';report['failure']='scheduler_witness_cleanup_failed'
        gate.close()
        report['elapsed_seconds']=round(time.monotonic()-started,3);save(args.output,report)
        print(json.dumps({k:report.get(k) for k in ('status','elapsed_seconds','iterations','job_count','worker_restarts','database_interruptions','orphan_processes','unexpected_requests')}))
    if report['status'] not in ('PASS','SMOKE_PASS'):raise RuntimeError('strict_soak_failed')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--duration',type=float,default=3600)
    p.add_argument('--interval',type=float,default=5)
    p.add_argument('--tenants',type=int,default=3)
    p.add_argument('--require-hard',action='store_true')
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    if args.interval>30:p.error('sampling interval must be <=30 seconds')
    try:run(args)
    except Exception:raise SystemExit(1)
