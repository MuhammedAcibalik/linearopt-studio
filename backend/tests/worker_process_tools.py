"""Real-process test driver. No production identities, database or credentials."""
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    from pymongo import MongoClient
    from job_store import JobStore
    mode, uri, name, org_id, jid = sys.argv[1:]
    if urlsplit(uri).hostname not in ("localhost", "127.0.0.1") or not name.startswith("linearopt_authz_test_"):
        raise SystemExit("Test driver requires an isolated loopback test database")
    client = MongoClient(uri, serverSelectionTimeoutMS=3000, socketTimeoutMS=3000)
    store = JobStore(client[name])
    if mode == "api":
        import os
        import signal
        import socket
        from types import SimpleNamespace
        from cryptography.hazmat.primitives.serialization import load_pem_public_key
        import uvicorn
        journal = None
        if os.environ.get('LINEAROPT_TEST_DIAGNOSTIC_PATH'):
            from soak_diagnostics import ApiJournal
            journal = ApiJournal(os.environ['LINEAROPT_TEST_DIAGNOSTIC_PATH'], observe_pools=True)
        from fastapi import FastAPI
        import jwt
        import clerk_auth
        import server
        if journal:
            pool = server.client.delegate.options.pool_options
            journal.settings = {'pool_max':pool.max_pool_size, 'pool_min':pool.min_pool_size,
                'pool_max_connecting':pool.max_connecting,'wait_queue_timeout_seconds':pool.wait_queue_timeout,
                'connect_timeout_seconds':pool.connect_timeout,'socket_timeout_seconds':pool.socket_timeout,
                'http_keepalive_seconds':float(os.environ.get('LINEAROPT_TEST_KEEPALIVE_SECONDS','5'))}
        public_key = load_pem_public_key(json.loads(input())["public_key"].encode())
        class TestJWKS:
            def get_signing_key_from_jwt(self, token):
                if jwt.get_unverified_header(token).get("kid") != "local-test":
                    raise jwt.PyJWKClientError("Unknown local test signer")
                return SimpleNamespace(key=public_key)
        clerk_auth._secret_key = lambda: "configured only inside isolated test driver"
        clerk_auth._publishable_key = lambda: ""
        clerk_auth._expected_issuer = lambda: "https://local.identity.example"
        clerk_auth._jwks_client = lambda _: TestJWKS()
        clerk_auth.configuration_status = lambda: {"configured": True, "environment": "isolated-signature-test"}
        clerk_auth.probe_instance = lambda: True
        # Faults exist ONLY in this isolated test executable, never in the app.
        fault = os.environ.get("LINEAROPT_TEST_API_FAILPOINT")
        if fault in ("prepared", "reserved"):
            method = "prepare" if fault == "prepared" else "reserve"
            original = getattr(JobStore, method)
            def crash_after_commit(self, *args, **kwargs):
                original(self, *args, **kwargs)
                os._exit(79)
            setattr(JobStore, method, crash_after_commit)
        if fault in ('org_prepared','org_reserved','org_materialized'):
            from organization_store import OrganizationStore
            method={'org_prepared':'prepare','org_reserved':'reserve','org_materialized':'materialize'}[fault]
            original=getattr(OrganizationStore,method)
            def crash_organization(self,*args,**kwargs):
                original(self,*args,**kwargs)
                os._exit(79)
            setattr(OrganizationStore,method,crash_organization)
        app = FastAPI(exception_handlers=server.app.exception_handlers)
        app.router.routes.extend(server.app.router.routes)
        app.middleware("http")(server.security_mw)
        if journal:
            app.middleware('http')(journal.middleware())
        listener = socket.socket(fileno=int(os.environ["LINEAROPT_TEST_LISTEN_FD"]))
        startup = os.environ.get("LINEAROPT_TEST_STARTUP") == "true"
        options = {}
        if journal:
            from uvicorn.protocols.http.auto import AutoHTTPProtocol
            options['http'] = journal.protocol(AutoHTTPProtocol)
        if os.environ.get('LINEAROPT_TEST_KEEPALIVE_SECONDS'):
            timeout = float(os.environ['LINEAROPT_TEST_KEEPALIVE_SECONDS'])
            assert .01 <= timeout <= 5
            options['timeout_keep_alive'] = timeout
        try:
            # Uvicorn 0.29+ re-raises captured shutdown signals after serve() exits; keep clean exit code 0 after graceful shutdown.
            for sig in (signal.SIGTERM, signal.SIGINT):
                signal.signal(sig, lambda *_: None)
            uvicorn.Server(uvicorn.Config(server.app if startup else app, lifespan="on" if startup else "off", access_log=False, log_level="warning", **options)).run(sockets=[listener])
        finally:
            if journal: journal.close()
        client.close()
        return
    if mode in ("worker", "worker-controlled", "worker-controlled-barrier"):
        import asyncio
        import signal
        import worker as worker_module
        from worker import Worker
        from execution_process import Execution
        from functools import partial
        worker_module.MAX_CONCURRENT = 1
        async def run():
            loop = asyncio.get_running_loop()
            task = asyncio.current_task()
            for sig in (signal.SIGTERM, signal.SIGINT):
                loop.add_signal_handler(sig, task.cancel)
            factory = partial(Execution, child_module="tests.worker_test_child") if mode.startswith("worker-controlled") else Execution
            worker = Worker(client[name], worker_id="test-worker-process-" + str(__import__("os").getpid()),
                            lease_ms=3000, execution_factory=factory)
            print("READY", flush=True)
            if mode == 'worker-controlled-barrier':
                await asyncio.to_thread(input)
            await worker.run()
        try:
            asyncio.run(run())
        except asyncio.CancelledError:
            pass
        finally:
            client.close()
        return
    if mode == "claim-once":
        input()
    candidate = store.jobs.find_one({"org_id": org_id, "id": jid})
    claim = store.claim(candidate, "independent-test-process")
    print("CLAIMED" if claim else "CONFLICT", flush=True)
    if claim and mode == "claim-pause":
        input()
        print(json.dumps({"heartbeat": store.heartbeat(claim), "progress": store.event(claim, {"stage": "ATTEMPT"}),
                          "finish": store.finish(claim, {"status": "UNKNOWN"})}), flush=True)
    client.close()


if __name__ == "__main__":
    main()
