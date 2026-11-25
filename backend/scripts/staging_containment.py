"""Fail-closed actual application cgroup-v2 release gate, never a Docker proxy.

Writes only beneath LINEAROPT_CGROUP_ROOT using the existing owned-domain code.
No sudo, host-cgroup reconfiguration, privileged container or safety bypass.
"""
import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import containment
from worker_resources import capacity,marked_processes,terminate_execution


def preflight():
    if os.geteuid()==0:raise containment.IsolationUnavailable('nonprivileged_worker_required')
    root=containment.root();cap=capacity()
    finite=[]
    for parent in [root,*root.parents]:
        path=parent/'memory.max'
        if path.is_file():
            value=path.read_text().strip()
            if value!='max':finite.append(int(value))
    if not finite or not cap.reliable or cap.cpu_units<2000 or cap.budget_bytes<4*1024**3:
        raise containment.IsolationUnavailable('finite_parent_capacity_required')
    if not containment.probe():raise containment.IsolationUnavailable('kernel_domain_probe_failed')
    return {'controllers':['memory','cpu','pids'],'effective_parent_limit_bytes':min(finite),
            'cpu_units':cap.cpu_units,'nonprivileged':True}


def run(args):
    os.environ['LINEAROPT_EXECUTION_MODE']='cgroup'
    report={'status':'BLOCKED — staging infrastructure required','gate':'actual application cgroup v2',
            'scenarios':[],'solver_launched':False}
    try:report['preflight']=preflight()
    except (containment.IsolationUnavailable,OSError,ValueError) as exc:
        report['reason']=str(exc) if isinstance(exc,containment.IsolationUnavailable) else 'cgroup_preflight_unavailable'
        args.output.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report));return 2
    from staging_support import database,headers,start_api_process,stop_worker,save
    from job_store import JobStore,submission_id,request_fingerprint,TERMINAL
    from optimization.canonical import canonicalize,ProblemIn
    from recovery_integrity import verify_stored_result
    import httpx
    from test_authorization import SMALL
    workers=[];api_process=None;executions=set()
    def start_worker(api):
        env={'PATH':os.environ.get('PATH',''),'CLERK_SECRET_KEY':'','CLERK_PUBLISHABLE_KEY':'',
             'MONGO_URL':'mongodb://127.0.0.1:27018','DB_NAME':api.db.name,'CORS_ORIGINS':'http://127.0.0.1:3000',
             'LINEAROPT_EXECUTION_MODE':'cgroup','LINEAROPT_CGROUP_ROOT':os.environ['LINEAROPT_CGROUP_ROOT'],
             'LINEAROPT_JOB_MEMORY_MB':'384','OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','MKL_NUM_THREADS':'1','NUMEXPR_NUM_THREADS':'1'}
        p=subprocess.Popen([sys.executable,str(ROOT/'scripts/staging_worker.py'),'mongodb://127.0.0.1:27018',api.db.name],
            env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        workers.append(p)
        api.cleanup.append(lambda:stop_worker(p))
        if p.stdout.readline().strip()!='READY':raise RuntimeError('delegated_worker_bootstrap_failed')
        return p
    try:
        with database(2) as api,httpx.Client(timeout=10) as client:
            store=JobStore(api.db);api_process,url=start_api_process(api)
            first=start_worker(api);second=start_worker(api)
            def submit(action=None,org='T0',limit=2):
                key=str(uuid4());jid=submission_id(org,key)
                store.submit({'id':jid,'org_id':org,'idempotency_key':key,'state':'QUEUED','mode':'exact','solvers':['exact'],
                    'time_limit_s':limit,'canonical':canonicalize(ProblemIn(**SMALL)),'input':deepcopy(SMALL),
                    'queued_at':'2026-11-09T00:00:00Z','attempt':0,'events':[],'cancel_requested':False,
                    'inject_failures':{'staging_action':action} if action else {}},'isolated-staging-'+key)
                report['solver_launched']=True
                return jid
            def wait(jid,predicate,timeout=35):
                end=time.monotonic()+timeout
                while time.monotonic()<end:
                    job=api.db.jobs.find_one({'id':jid})
                    if job.get('execution_id'):executions.add(job['execution_id'])
                    assert client.get(url+'/api/health').status_code==200
                    if predicate(job):return job
                    time.sleep(.05)
                raise AssertionError('containment_scenario_timeout')
            def terminal(jid):return wait(jid,lambda j:j['state'] in TERMINAL)
            def check(job,kind):
                m=job['execution_metrics']
                assert m['hard_memory_enforced'] is True and m['hard_memory_limit_bytes']==384*1024**2
                assert m['gate_attachment_verified'] is True and m['orphans_remaining']==0
                assert m['descendant_membership_samples']>0
                assert not marked_processes(job['execution_id'])
                report['scenarios'].append({'name':kind,'status':'PASS','hard_limit_bytes':m['hard_memory_limit_bytes'],
                    'kernel_peak_bytes':m.get('hard_memory_peak_bytes'),'oom_kills':m.get('oom_kills',0),
                    'descendant_membership_samples':m.get('descendant_membership_samples',0)})
            healthy=submit(org='T1');oom=submit('oom')
            good=terminal(healthy);assert good['result_status']=='GLOBAL_OPTIMAL';assert verify_stored_result(good['canonical'],good['result'])
            check(good,'native optimization and unrelated job health')
            failed=terminal(oom);assert failed['failure_code']=='execution_oom' and failed['execution_metrics']['oom_kills']>=1
            check(failed,'kernel OOM controlled failure')
            cancel=submit('hold',limit=30);claim=wait(cancel,lambda j:j['state']=='RUNNING' and len(marked_processes(j['execution_id']))>=3)
            response=client.post(url+'/api/jobs/'+cancel+'/cancel',headers=headers('T0-owner','T0'))
            assert response.status_code==200;done=terminal(cancel);assert done['state']=='CANCELLED'
            check(done,'API cancellation and full descendant cleanup');assert not store.finish(claim,{'status':'UNKNOWN'})
            timeout=terminal(submit('hold',limit=1));assert timeout['failure_code']=='execution_timeout';check(timeout,'timeout cleanup')
            crashed=terminal(submit('crash'));assert crashed['state']=='FAILED' and crashed['attempt']==2;check(crashed,'execution crash bounded retry')
            dying=submit('hold',limit=30);old=wait(dying,lambda j:j['state']=='RUNNING' and len(marked_processes(j['execution_id']))>=3)
            victim=next(p for p in workers if '-'+str(p.pid)+'-' in old['worker_id']);victim.kill();victim.wait(timeout=5)
            replacement=wait(dying,lambda j:j.get('execution_generation',0)>old['execution_generation'] and len(marked_processes(j['execution_id']))>=3)
            assert not store.finish(old,{'status':'UNKNOWN'})
            client.post(url+'/api/jobs/'+dying+'/cancel',headers=headers('T0-owner','T0'));end=terminal(dying);check(end,'supervisor crash recovery and stale-generation rejection')
            assert not marked_processes(old['execution_id'])
            report.update(status='PASS',unrelated_api_healthy=True,stale_fencing_rejected=True,
                admission_leaks=sum(len(o.get('job_admissions',{})) for o in api.db.organizations.find({})))
            assert report['admission_leaks']==0
    except Exception:
        report['status']='FAIL';report['reason']='application_containment_invariant_failed'
    finally:
        for p in workers:stop_worker(p)
        if api_process:stop_worker(api_process)
        for execution in executions:terminate_execution(execution)
        save(args.output,report)
    print(json.dumps(report));return 0 if report['status']=='PASS' else 1


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    raise SystemExit(run(p.parse_args()))
