"""One command for 17+4 REAL Clerk Development browser journeys and cleanup.

Only task-created test identities and fresh loopback databases are touched.
Credentials/archives live in a private temporary directory, never artifacts.
No production keys, deployment, auth mocks or Chromium/TLS security bypass.
"""
import argparse
import base64
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import requests
import containment
from pymongo import MongoClient
from disaster_recovery import RecoveryError,_tool,backup,restore,create_key
from recovery_integrity import recover_restored,validate
from worker_resources import terminate_execution


def private(path,data):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as out:json.dump(data,out)


def stop(process):
    if not process:return
    # Every handle comes from process() below and owns a private session. Reap
    # browser descendants too if Node times out/exits before Playwright cleanup.
    if process.poll() is None:
        try:os.killpg(process.pid,signal.SIGTERM)
        except ProcessLookupError:pass
        try:process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            try:os.killpg(process.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            process.wait(timeout=5)
    try:os.killpg(process.pid,signal.SIGKILL)
    except ProcessLookupError:pass


def check_loopback_ports(ports=(3005,8005)):
    for port in ports:
        with socket.socket() as probe:
            # TIME_WAIT from a prior run is not a live listener. REUSEADDR
            # cannot replace an active listener (REUSEPORT is never enabled).
            probe.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            probe.bind(('127.0.0.1',port))


def reap_browser(execution,report):
    metrics=terminate_execution(execution)
    report['browser_orphans_remaining']=metrics['orphans_remaining']
    report['browser_cleanup_seconds']=metrics['cleanup_s']
    if metrics['orphans_remaining']:
        raise RuntimeError('browser_descendant_cleanup_failed')


def run(args):
    if ROOT.parent in args.output.resolve().parents:raise ValueError('report_must_be_outside_repository')
    report={'status':'BLOCKED','hosted':os.environ.get('GITHUB_ACTIONS')=='true',
        'authentication':'real Clerk Development','production_deployment':False,
        'external_alert_routing':'NOT CONFIGURED','accounts_created':0,'accounts_deleted':0}
    if os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('STAGING_VALIDATION_AUTHORIZED')!='linearopt-development-only':
        report['reason']='authorized_ci_environment_required';private(args.output,report);return 2
    if not os.environ.get('CLERK_SECRET_KEY','').startswith('sk_test_') or not os.environ.get('CLERK_PUBLISHABLE_KEY','').startswith('pk_test_'):
        report['reason']='Clerk_Development_credentials_required';private(args.output,report);return 2
    if not containment.service_ready():
        report['reason']='worker_isolation_required';private(args.output,report);return 2
    session=requests.Session();session.headers['Authorization']='Bearer '+os.environ['CLERK_SECRET_KEY']
    try:
        instance=session.get('https://api.clerk.com/v1/instance',timeout=15)
        if instance.status_code!=200 or instance.json().get('environment_type')!='development':raise ValueError()
    except Exception:
        report['reason']='Clerk_Development_instance_preflight_failed';private(args.output,report);return 2
    try:
        check_loopback_ports()
    except OSError:
        report['reason']='isolated_loopback_port_unavailable';private(args.output,report);return 2
    nonce=uuid4().hex[:16];users=[];processes=[];databases=[]
    signup=None
    original='linearopt_authz_test_clerk_'+nonce
    cloned='linearopt_task005_clerk_'+nonce
    restored='linearopt_authz_test_restore_'+nonce
    client=MongoClient('mongodb://127.0.0.1:27018',serverSelectionTimeoutMS=3000)
    recovery=MongoClient('mongodb://127.0.0.1:27019',serverSelectionTimeoutMS=3000)
    def guarded_database(c,name):
        if c[name].list_collection_names():raise RuntimeError('fresh_staging_namespace_required')
        c[name]['_staging_run'].insert_one({'_id':nonce,'purpose':'TASK0051 isolated Clerk test'})
        databases.append((c,name))
    def process(command,env,cwd,log):
        fd=os.open(log,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
        with os.fdopen(fd,'wb') as out:p=subprocess.Popen(command,env=env,cwd=cwd,stdin=subprocess.DEVNULL,
            stdout=out,stderr=out,start_new_session=True)
        processes.append(p);return p
    def wait_api():
        deadline=time.monotonic()+40
        while time.monotonic()<deadline:
            try:
                r=requests.get('http://127.0.0.1:8005/api/ready',timeout=2)
                if r.status_code==200 and r.json()['identity']=='ready':return r.json()
            except requests.RequestException:pass
            time.sleep(.2)
        raise RuntimeError('real_backend_not_ready')
    def find_users(email):
        response=session.get('https://api.clerk.com/v1/users',params={'email_address':email,'limit':10},timeout=15)
        if response.status_code!=200 or not isinstance(response.json(),list):
            raise RuntimeError('synthetic_user_lookup_failed')
        return response.json()
    def clean_users():
        okay=True
        for u in users + ([signup] if signup else []):
            try:
                found=find_users(u['email'])
                if len(found)>1:raise RuntimeError('unexpected_identity_match')
                for account in found:
                    if not any(e['email_address']==u['email'] for e in account['email_addresses']):
                        raise RuntimeError('synthetic_address_mismatch')
                    if u is signup:
                        # The browser creates this identity. Its high-entropy address was
                        # checked for absence before sign-up and is unique to this run.
                        if account['created_at']<u['started_at_ms'] or (u.get('id') and account['id']!=u['id']):
                            raise RuntimeError('synthetic_signup_ownership_not_confirmed')
                        if not u.get('id'):report['accounts_created']+=1
                    elif account.get('private_metadata',{}).get('linearopt_staging_nonce')!=nonce:
                        raise RuntimeError('synthetic_user_nonce_mismatch')
                    result=session.delete('https://api.clerk.com/v1/users/'+account['id'],timeout=15)
                    if result.status_code not in (200,404):raise RuntimeError('synthetic_user_deletion_failed')
                    report['accounts_deleted']+=1
            except Exception:okay=False
        return okay
    try:
        with tempfile.TemporaryDirectory(prefix='linearopt-clerk-staging-') as td:
            temporary=Path(td);manifest=temporary/'identities.json'
            for role in ('owner','planner','inventory_manager','viewer'):
                user={'role':role,'email':'linearopt-staging-'+nonce+'-'+role+'+clerk_test@example.com',
                      'password':secrets.token_urlsafe(36)+'!Aa1'}
                users.append(user)  # includes uncertain POST outcomes for cleanup lookup
                private(manifest,{'nonce':nonce,'users':users})
                r=session.post('https://api.clerk.com/v1/users',json={'email_address':[user['email']],
                    'password':user['password'],'private_metadata':{'linearopt_staging_nonce':nonce,'purpose':'TASK0051'}},timeout=20)
                if r.status_code not in (200,201):raise RuntimeError('synthetic_user_creation_failed')
                user['id']=r.json()['id'];report['accounts_created']+=1
                private(manifest,{'nonce':nonce,'users':users})
            if args.signup:
                encoded_domain=os.environ['CLERK_PUBLISHABLE_KEY'].removeprefix('pk_test_')
                domain=base64.b64decode(encoded_domain+'='*(-len(encoded_domain)%4),validate=True).decode().removesuffix('$')
                if not domain.endswith(('.clerk.accounts.dev','.lcl.dev')):
                    raise RuntimeError('development_frontend_api_required')
                token_response=session.post('https://api.clerk.com/v1/testing_tokens',timeout=15)
                if token_response.status_code not in (200,201):raise RuntimeError('clerk_testing_token_unavailable')
                testing_token=token_response.json().get('token')
                if not isinstance(testing_token,str) or not testing_token:
                    raise RuntimeError('clerk_testing_token_missing')
                email='linearopt-staging-'+nonce+'-signup+clerk_test@example.com'
                if find_users(email):raise RuntimeError('fresh_signup_identity_required')
                signup={'email':email,'started_at_ms':int(time.time()*1000)-60_000,
                        'password':secrets.token_urlsafe(36)+'!Aa1',
                        'testing_origin':'https://'+domain,'testing_token':testing_token}
                private(manifest,{'nonce':nonce,'users':users,'signup':signup})
            guarded_database(client,original)
            env={**os.environ,'MONGO_URL':'mongodb://127.0.0.1:27018','DB_NAME':original,
                 'CORS_ORIGINS':'http://127.0.0.1:3005','CLERK_AUTHORIZED_PARTIES':'http://127.0.0.1:3005',
                 'WORKER_ENABLED':'true','ALLOW_FAILURE_INJECTION':'true',
                 'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','MKL_NUM_THREADS':'1','NUMEXPR_NUM_THREADS':'1'}
            browser_env={k:v for k,v in env.items() if not any(w in k.upper() for w in ('CLERK','TOKEN','PASSWORD','MONGO','DB_NAME'))}
            browser_env.update(E2E_IDENTITIES=str(manifest),E2E_REPORT=str(temporary/'journeys.json'),
                E2E_FRONTEND_URL='http://127.0.0.1:3005',E2E_BACKEND_URL='http://127.0.0.1:8005',
                E2E_LARGE_INPUT='true' if args.large_input else 'false',TMPDIR=td)
            frontend_env={**browser_env,'CI':'true','VITE_BACKEND_URL':'http://127.0.0.1:8005'}
            frontend_root=ROOT.parent/'frontend'
            frontend_pm=shutil.which('pnpm') or 'pnpm'
            report['phase']='frontend_typecheck'
            typecheck=process([frontend_pm,'run','typecheck'],frontend_env,frontend_root,temporary/'typecheck.log')
            try:
                if typecheck.wait(timeout=120):raise RuntimeError('frontend_typecheck_failed')
            finally:stop(typecheck)
            report['phase']='vite_development_server'
            process(['node','node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','3005','--strictPort'],
                    frontend_env,frontend_root,temporary/'frontend.log')
            report['frontend']='Vite development server (strict TypeScript checked)'
            def backend(which,uri):
                env.update(DB_NAME=which,MONGO_URL=uri)
                return process([sys.executable,'-m','uvicorn','server:app','--host','127.0.0.1','--port','8005','--no-access-log','--log-level','warning'],env,ROOT,temporary/'backend.log')
            active=backend(original,'mongodb://127.0.0.1:27018');report['readiness']=wait_api()
            def browser(restored_context=None):
                if restored_context:browser_env['E2E_RESTORE_CONTEXT']=str(restored_context)
                browser_execution=str(uuid4())
                browser_env['LINEAROPT_EXECUTION_ID']=browser_execution
                output=temporary/('restored-journeys.json' if restored_context else 'journeys.json');browser_env['E2E_REPORT']=str(output)
                browser_exit=1
                browser_process=process(['node','e2e/production-readiness.cjs'],browser_env,ROOT.parent/'frontend',temporary/'browser.log')
                try:browser_exit=browser_process.wait(timeout=480 if args.large_input and not restored_context else 300)
                except subprocess.TimeoutExpired:report['browser_deadline_exceeded']=True
                finally:
                    stop(browser_process)
                    # Playwright may create a detached Chromium session. The
                    # existing identity/start-time-safe reaper also covers it.
                    reap_browser(browser_execution,report)
                raw=json.loads(output.read_text()) if output.exists() else {'status':'FAIL'}
                # Retain only the helper's finite diagnostic fields on failure;
                # raw browser logs/authentication artifacts are always deleted.
                evidence={k:raw[k] for k in ('status','browser','sandbox','authentication','scenarios','login_phase','journey_step','diagnostic','page_states','large_input','signup') if k in raw}
                report['restored_journeys' if restored_context else 'journeys']=evidence
                if browser_exit or evidence.get('status')!='PASS':
                    scenarios=evidence.get('scenarios',[])
                    core_passed=len(scenarios)==17 and all(s.get('status')=='PASS' for s in scenarios)
                    # A failed supplemental gate still leaves the canonical browser
                    # snapshot eligible for the separate encrypted restore rehearsal.
                    if restored_context or not (args.signup or args.large_input) or not core_passed:
                        raise RuntimeError('browser_journey_failed')
                return evidence
            report['phase']='real_login_journeys'
            report['journeys']=browser();stop(active)
            if signup:
                found=find_users(signup['email'])
                if len(found)>1 or (found and found[0]['created_at']<signup['started_at_ms']):
                    raise RuntimeError('synthetic_signup_identity_not_verified')
                if found:
                    signup['id']=found[0]['id']
                    report['accounts_created']+=1
                elif report['journeys'].get('signup',{}).get('status')=='PASS':
                    raise RuntimeError('synthetic_signup_identity_not_found')
            if args.browser_only:
                report['backup_restore']={'status':'BLOCKED','reason':'browser_only_run'}
            else:
                report['phase']='synthetic_backup_restore'
                source=client[original]
                assert source.jobs.count_documents({'state':{'$in':['QUEUED','RUNNING','VERIFYING','VALIDATING']}})==0
                assert set(source.users.distinct('user_id'))=={u['id'] for u in users} | ({signup['id']} if signup and signup.get('id') else set())
                assert not set(recovery.list_database_names())-{'admin','local','config'},'dedicated_recovery_server_required'
                raw=temporary/'snapshot.archive'
                fd=os.open(raw,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                with os.fdopen(fd,'wb') as log:_tool('mongodump','mongodb://127.0.0.1:27018',['--db',original,'--archive'],td,log)
                databases.append((recovery,cloned))
                _tool('mongorestore','mongodb://127.0.0.1:27019',['--archive='+str(raw),'--nsFrom='+original+'.*','--nsTo='+cloned+'.*','--stopOnError'],td)
                key=temporary/'recovery.key';archive=temporary/'snapshot.enc';create_key(key)
                report['backup']=backup('mongodb://127.0.0.1:27019',cloned,archive,key)
                databases.append((recovery,restored))
                report['restore']=restore('mongodb://127.0.0.1:27019',restored,archive,key)
                report['phase']='restored_integrity_recovery'
                try:
                    report['recovery']=recover_restored('mongodb://127.0.0.1:27019',restored)
                except RecoveryError:
                    report['restore_integrity_defects']=validate(recovery[restored])
                    raise
                good=recovery[restored].jobs.find_one({'result_status':'GLOBAL_OPTIMAL','project_id':{'$type':'string'}},sort=[('created_at',-1)])
                context=temporary/'restore-context.json';private(context,{'org':good['org_id'],'project':good['project_id'],'proven_job':good['id']})
                active=backend(restored,'mongodb://127.0.0.1:27019');wait_api()
                report['phase']='restored_real_login_journeys'
                report['restored_journeys']=browser(context)
            report['phase']='completed'
            report['status']=report['journeys']['status']
            if report['status']!='PASS':report['reason']='supplemental_browser_gate_failed'
    except RecoveryError as exc:
        report['status']='FAIL';report['reason']=str(exc)
    except Exception:
        report['status']='FAIL';report['reason']='real_staging_journey_or_recovery_failed'
    finally:
        # One cleanup failure must not skip identity cleanup or other owned DBs.
        cleanup_failed=False
        for p in reversed(processes):
            try:stop(p)
            except Exception:cleanup_failed=True
        for c,name in reversed(databases):
            try:
                if c[name]['_staging_run'].find_one({'_id':nonce}):c.drop_database(name)
                elif c[name].list_collection_names():cleanup_failed=True
            except Exception:cleanup_failed=True
        identities_cleaned=clean_users()
        report['cleanup']={'synthetic_identities':identities_cleaned,'owned_processes_and_databases':not cleanup_failed}
        if cleanup_failed:report['status']='FAIL';report['reason']='owned_resource_cleanup_requires_recovery'
        if not identities_cleaned:report['status']='FAIL';report['reason']='synthetic_identity_cleanup_failed'
        client.close();recovery.close()
        private(args.output,report)
    print(json.dumps({k:report.get(k) for k in ('status','hosted','accounts_created','accounts_deleted','reason')}))
    return 0 if report['status']=='PASS' else 1


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--signup',action='store_true',help='Register and verify one additional synthetic Clerk identity')
    p.add_argument('--large-input',action='store_true',help='Measure the authenticated industrial browser workload')
    p.add_argument('--browser-only',action='store_true',help='Skip the dedicated encrypted backup/restore stage')
    try:raise SystemExit(run(p.parse_args()))
    except Exception:
        print(json.dumps({'status':'BLOCKED','reason':'staging_prerequisite_or_cleanup_failure'}));raise SystemExit(2)
