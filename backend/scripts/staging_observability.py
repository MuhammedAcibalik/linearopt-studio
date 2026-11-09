"""Real isolated Prometheus collector, protected API and real operational faults.

No Alertmanager receiver is configured or contacted. Collector-rule validation
is not evidence of staffed external alert routing, nor app-level kernel OOM.
"""
import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time

from staging_support import database,TCPGate,worker,start_api_process,stop_worker,headers,save,ROOT,process
import httpx
from worker import Worker
from job_store import JobStore,lease_deadline
from staging_soak import SMALL


def run(args):
    binary=shutil.which(os.environ.get('PROMETHEUS_BIN','prometheus'))
    if not binary:raise RuntimeError('isolated_prometheus_binary_required')
    rules=ROOT.parent/'ops/observability/alerts.yml'
    report={'status':'RUNNING','collector':'real Prometheus','external_alert_routing':'NOT CONFIGURED',
            'application_kernel_oom':'BLOCKED — staging infrastructure required','scenarios':[]}
    collector=None;gate=TCPGate()
    try:
        with database(2) as api, tempfile.TemporaryDirectory(prefix='linearopt-prometheus-') as td, httpx.Client(timeout=10) as client:
            api.db.users.update_one({'user_id':'T0-owner'},{'$set':{'platform_role':'platform_admin'}})
            api_process,url=start_api_process(api,mongo_uri=gate.uri,platform_admin='T0-owner')
            token=headers('T0-owner','T0',fva=[0,0])['Authorization'][7:]
            def private(path,text):
                fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                with os.fdopen(fd,'w') as out:out.write(text)
            credential=Path(td)/'collector.credential';private(credential,token)
            config={'global':{'scrape_interval':'2s','evaluation_interval':'2s'},'rule_files':[str(rules)],
                'scrape_configs':[{'job_name':'linearopt','metrics_path':'/api/admin/metrics','scrape_timeout':'2s',
                    'authorization':{'type':'Bearer','credentials_file':str(credential)},
                    'static_configs':[{'targets':[url.removeprefix('http://')]}]}]}
            config_file=Path(td)/'prometheus.json';private(config_file,json.dumps(config))
            sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1];sock.close()
            env={k:v for k,v in os.environ.items() if not any(word in k.upper() for word in ('TOKEN','CLERK','PASSWORD','MONGO'))}
            collector=subprocess.Popen([binary,'--config.file='+str(config_file),'--storage.tsdb.path='+td+'/data',
                '--web.listen-address=127.0.0.1:'+str(port),'--log.level=error'],env=env,
                stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            endpoint='http://127.0.0.1:'+str(port)
            def poll(fn,timeout=20):
                end=time.monotonic()+timeout
                while time.monotonic()<end:
                    if collector.poll() is not None:raise RuntimeError('collector_exited')
                    try:
                        if fn():return
                    except httpx.HTTPError:pass
                    time.sleep(.2)
                from worker_resources import capacity
                cap=capacity()
                report['failure_capacity']={'memory_limit_bytes':cap.memory_bytes,'available_bytes':cap.available_bytes,
                    'current_bytes':cap.current_bytes,'cpu_units':cap.cpu_units}
                try:
                    fields=('capacity_deferred','claim_success','running','processed')
                    rows=list(api.db.worker_telemetry.find({}, {k:1 for k in fields}))
                    report['worker_summary']={k:sum(r.get(k,0) for r in rows) for k in fields}
                except Exception:report['worker_summary_unavailable']=True
                raise AssertionError('collector_observation_timeout')
            def query(expression):
                r=client.get(endpoint+'/api/v1/query',params={'query':expression});r.raise_for_status()
                data=r.json();assert data['status']=='success'
                return [float(row['value'][1]) for row in data['data']['result']]
            poll(lambda:client.get(endpoint+'/-/ready').status_code==200)
            poll(lambda:query('up{job="linearopt"}')==[1])
            assert client.get(url+'/api/admin/metrics').status_code==401
            assert client.get(url+'/api/admin/metrics',headers=headers('T1-owner','T1')).status_code==403
            report['scenarios'].append({'name':'real collector scrapes MFA-protected API','status':'PASS'})
            body={'problem':deepcopy(SMALL),'solvers':['exact'],'time_limit_s':2}
            body['problem']['stocks'][0]['unit_cost']='9876543.21'
            body['problem']['parts'][0]['code']='PRIVATE_GEOMETRY_SENTINEL'
            r=client.post(url+'/api/jobs',headers=headers('T0-owner','T0'),json=body);assert r.status_code==201
            jid=r.json()['id'];store=JobStore(api.db)
            api.db.jobs.update_one({'id':jid},[{'$set':{'queued_at_server':lease_deadline(-180000)}}])
            observer=Worker(api.db,worker_id='isolated-metric-observer')
            observer.telemetry_sync()
            report['phase']='real_queue_gauge'
            poll(lambda:query('linearopt_oldest_queued_age_seconds') and max(query('linearopt_oldest_queued_age_seconds'))>=180)
            report['phase']='real_queue_alert'
            last_sync=[time.monotonic()]
            def queue_alert():
                if time.monotonic()-last_sync[0]>2:
                    observer.telemetry_sync();last_sync[0]=time.monotonic()
                return bool(query('ALERTS{alertname="LinearOptQueueOld",alertstate="firing"}'))
            poll(queue_alert,timeout=90)
            report['scenarios'].append({'name':'server-time queue age and actual firing alert','status':'PASS'})
            native=worker(api,gate.uri)
            report['phase']='native_proof_metrics'
            poll(lambda:api.db.jobs.find_one({'id':jid})['state']=='COMPLETED',timeout=20)
            poll(lambda:sum(query('linearopt_worker_completions_total{status="GLOBAL_OPTIMAL"}'))>=1)
            poll(lambda:bool(query('linearopt_worker_job_duration_seconds_count')))
            report['scenarios'].append({'name':'real native proof distribution and job latency histograms','status':'PASS'})
            stop_worker(native)
            r=client.post(url+'/api/jobs',headers=headers('T0-owner','T0'),json={'problem':SMALL,'solvers':['exact'],'time_limit_s':2})
            assert r.status_code==201
            next_id=r.json()['id'];old=store.claim(api.db.jobs.find_one({'id':next_id}),'old-observer')
            assert old
            api.db.jobs.update_one({'id':next_id},[{'$set':{'lease_until':lease_deadline(-1)}}]);store.recover()
            newer=store.claim(api.db.jobs.find_one({'id':next_id}),'new-observer');assert newer
            assert not store.finish(old,{'status':'UNKNOWN'})
            store.cancel('T0',next_id);store.acknowledge_cancel(newer);observer.telemetry_sync()
            poll(lambda:sum(query('linearopt_worker_events_total{event="fence_rejected"}'))>=1)
            report['scenarios'].append({'name':'real stale-generation publication rejected and exported','status':'PASS'})
            report['phase']='execution_crash_metrics'
            r=client.post(url+'/api/jobs',headers=headers('T0-owner','T0'),json={'problem':SMALL,'solvers':['exact'],'time_limit_s':2})
            crash_id=r.json()['id']
            api.db.jobs.update_one({'id':crash_id},{'$set':{'inject_failures':{'test_action':'crash'}}})
            crashing=process(api,'worker-controlled',{'org_id':'T0','id':crash_id},gate.uri)
            api.cleanup.append(lambda:stop_worker(crashing))
            assert crashing.stdout.readline().strip()=='READY'
            poll(lambda:api.db.jobs.find_one({'id':crash_id})['state']=='FAILED',timeout=20)
            stop_worker(crashing)
            poll(lambda:sum(query('linearopt_worker_events_total{event="worker_crash"}'))>=1)
            report['scenarios'].append({'name':'actual execution process crash exported','status':'PASS'})
            gate.interrupt()
            report['phase']='real_database_outage'
            try:
                poll(lambda:query('up{job="linearopt"}')==[0],timeout=20)
                poll(lambda:bool(query('ALERTS{alertname="LinearOptExporterUnavailable",alertstate="firing"}')),timeout=90)
            finally:gate.resume()
            poll(lambda:query('up{job="linearopt"}')==[1],timeout=20)
            report['scenarios'].append({'name':'database transport outage detected and scrape recovered','status':'PASS'})
            exported=client.get(url+'/api/admin/metrics',headers=headers('T0-owner','T0',fva=[0,0])).text
            for private_value in ('9876543.21','PRIVATE_GEOMETRY_SENTINEL','T0-owner',jid,token):assert private_value not in exported
            report['scenarios'].append({'name':'exported telemetry contains no fixture identity price geometry or credential','status':'PASS'})
            report['status']='PASS'
    except Exception:
        report['status']='FAIL';report['failure']='collector_or_operational_signal_invariant_failed'
        raise
    finally:
        gate.resume()
        if collector:
            collector.terminate()
            try:collector.wait(timeout=5)
            except subprocess.TimeoutExpired:collector.kill();collector.wait(timeout=5)
        gate.close();save(args.output,report);print(json.dumps(report))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    try:run(p.parse_args())
    except Exception:raise SystemExit(1)
