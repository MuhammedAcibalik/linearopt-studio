"""Isolated staging-test support. Ephemeral RSA sessions are NOT live Clerk E2E.

Only the existing external-signature test executable substitutes external JWKS;
the application JWT verification, database, routes, worker and native solvers run.
"""
from contextlib import contextmanager
import json
import logging
import os
from pathlib import Path
import selectors
import socket
import socketserver
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'tests'))
from test_authorization import KEY, TEST_URI
from test_worker_reliability import start_api_process as _start_api_process, stop_worker, process
from storage_schema import INDEXES
from pymongo import MongoClient
import jwt
logging.getLogger('httpx').setLevel(logging.WARNING)
logging.getLogger('urllib3').setLevel(logging.WARNING)


def headers(uid, org, **claims):
    now=int(time.time())
    token=jwt.encode({'sub':uid,'iss':'https://local.identity.example','iat':now,'exp':now+300,**claims},KEY,algorithm='RS256',headers={'kid':'local-test'})
    return {'Authorization':'Bearer '+token,'X-Org-Id':org}


@contextmanager
def database(tenants=3):
    assert TEST_URI in ('mongodb://127.0.0.1:27018','mongodb://localhost:27018')
    client=MongoClient(TEST_URI,serverSelectionTimeoutMS=3000)
    name='linearopt_authz_test_staging_'+uuid4().hex
    db=client[name]
    try:
        for coll,models in INDEXES.items():db[coll].create_indexes(models)
        for i in range(tenants):
            org='T'+str(i)
            members=[]
            for role in ('owner','planner','viewer'):
                uid=org+'-'+role
                db.users.insert_one({'user_id':uid,'email':uid+'@synthetic.invalid','email_verified':True,
                    'personal_org_id':org,'platform_role':None})
                members.append({'id':'member-'+uid,'user_id':uid,'org_id':org,'email':uid+'@synthetic.invalid','role':role,'created_at':'2026-11-09T00:00:00Z'})
            db.organizations.insert_one({'id':org,'name':'Synthetic','kind':'organization','plan':'business',
                'created_by':org+'-owner','members':members,'authorization_revision':0,'created_at':'2026-11-09T00:00:00Z'})
        api=SimpleNamespace(db=db,cleanup=[])
        try:yield api
        finally:
            for clean in reversed(api.cleanup):clean()
    finally:
        client.drop_database(name);client.close()


class TCPGate:
    """Break only this rehearsal's DB transport, never the MongoDB server."""
    def __init__(self,target=('127.0.0.1',27018)):
        if target[0]!='127.0.0.1' or not 1<=target[1]<=65535:raise ValueError('loopback_target_required')
        self.enabled=threading.Event();self.enabled.set()
        self.lock=threading.Lock();self.connections=set()
        self.interruptions=0;self.resumptions=0;self.accepted=0;self.closed=0
        self.response_drops=0;self.drop_next_response=False
        gate=self
        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                if not gate.enabled.is_set():return
                upstream=socket.create_connection(target,timeout=3)
                pair=(self.request,upstream)
                with gate.lock:
                    gate.connections.update(pair);gate.accepted+=1
                selector=selectors.DefaultSelector()
                try:
                    for sock in pair:selector.register(sock,selectors.EVENT_READ)
                    while gate.enabled.is_set():
                        for key,_ in selector.select(.2):
                            block=key.fileobj.recv(65536)
                            if not block:return
                            with gate.lock:
                                drop=key.fileobj is upstream and gate.drop_next_response
                                if drop:
                                    gate.drop_next_response=False;gate.response_drops+=1
                            if drop:
                                self.request.shutdown(socket.SHUT_RDWR)
                                return
                            (upstream if key.fileobj is self.request else self.request).sendall(block)
                except (OSError,ValueError):pass
                finally:
                    selector.close();upstream.close()
                    with gate.lock:
                        gate.connections.difference_update(pair);gate.closed+=1
        class Server(socketserver.ThreadingTCPServer):
            allow_reuse_address=True;daemon_threads=True
            # Four independent clients rebuild monitor/data connections after a
            # cut. socketserver's default backlog of five drops that burst and
            # injects unrelated SYN timeouts into the intended DB fault.
            request_queue_size=128
            def handle_error(self,request,client_address):pass
        self.server=Server(('127.0.0.1',0),Handler)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.uri='mongodb://127.0.0.1:'+str(self.server.server_address[1])

    def interrupt(self):
        self.enabled.clear()
        with self.lock:
            self.interruptions+=1
            for sock in list(self.connections):
                try:sock.shutdown(socket.SHUT_RDWR)
                except OSError:pass

    def resume(self):
        with self.lock:self.resumptions+=1
        self.enabled.set()

    def snapshot(self):
        with self.lock:
            return {'enabled':self.enabled.is_set(),'interruptions':self.interruptions,
                    'resumptions':self.resumptions,'open_pairs':len(self.connections)//2,
                    'accepted':self.accepted,'closed':self.closed,'response_drops':self.response_drops,
                    'listen_backlog':self.server.request_queue_size}

    def lose_next_response(self):
        """Explicit test fault: drop bytes without inspecting or storing them."""
        with self.lock:self.drop_next_response=True

    def close(self):
        self.interrupt();self.server.shutdown();self.server.server_close();self.thread.join(timeout=3)


def worker(api, uri, require_hard=False):
    execution_env={'LINEAROPT_EXECUTION_MODE':'cgroup','LINEAROPT_CGROUP_ROOT':os.environ['LINEAROPT_CGROUP_ROOT']} if require_hard else None
    result=process(api,'worker',{'org_id':'T0','id':'unused'},uri,execution_env=execution_env)
    if result.stdout.readline().strip()!='READY':
        stop_worker(result);raise RuntimeError('isolated_worker_bootstrap_failed')
    api.cleanup.append(lambda:stop_worker(result))
    return result


def start_api_process(api,**options):
    result=_start_api_process(api,**options)
    api.cleanup.append(lambda:stop_worker(result[0]))
    return result


def sample_process(pid):
    from worker_resources import process_info
    return (process_info(pid) or {}).get('rss',0)


def save(path, value):
    path=Path(path)
    if ROOT.parent in path.resolve().parents:raise ValueError('Evidence must be outside the repository')
    temporary=path.with_name(path.name+'.tmp')
    fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as out:json.dump(value,out,indent=2);out.flush();os.fsync(out.fileno())
    os.replace(temporary,path)
