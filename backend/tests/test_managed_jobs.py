"""Real Mongo fences and processes with a simulated provider control plane."""
from concurrent.futures import ThreadPoolExecutor
import os
import subprocess
import sys
import time
from uuid import uuid4

import pytest

from managed_jobs import CloudRunJobs, ManagedDispatch, ProviderUnavailable, consume_attempt
from optimization.certification import verify_result
from test_authorization import TEST_URI, api, mongo_store  # pytest fixtures
from test_worker_reliability import expire, seed, store, wait_for
from worker_resources import marked_processes


class Provider:
    parent = "projects/123/locations/us-central1/jobs/probe"

    def __init__(self):
        self.launches = []
        self.executions = {}
        self.cancels = []
        self.lose_reply = False

    def launch(self, token, timeout_s):
        self.launches.append(token)
        name = self.parent + "/executions/probe-1"
        self.executions[name] = {
            "name": name, "uid": str(uuid4()), "etag": "probe-version", "taskCount": 1, "reconciling": True,
            "template": {"containers": [{"name": "solver", "args": [token]}]},
        }
        if self.lose_reply:
            raise ProviderUnavailable("lost acknowledgement")
        return {"name": "projects/123/locations/us-central1/operations/probe-op"}

    def find(self, token, operation=None):
        return [doc for doc in self.executions.values() if doc["template"]["containers"][0]["args"] == [token]]

    def get(self, name):
        return self.executions[name]

    def cancel(self, name, etag):
        assert self.executions[name]["etag"] == etag
        self.cancels.append(name)

    def end(self, token, success=False):
        self.find(token)[0].update(reconciling=False, completionTime="2026-11-21T10:00:03Z",
                                   succeededCount=int(success), failedCount=int(not success))


def prepare(store, api, provider, **kwargs):
    job = seed(store, api, **kwargs)
    dispatch = ManagedDispatch(api.db, provider)
    token = dispatch.prepare(job["org_id"], job["id"])
    assert token
    return dispatch, job, token


def document(store, job):
    return store.jobs.find_one({"org_id": job["org_id"], "id": job["id"]})


def reserved(store, job):
    return job["id"] in store.db.organizations.find_one({"id": job["org_id"]})["job_admissions"]


def spawn_attempt(api, token, fault=""):
    # The production supervisor is a subreaper. Keep that process behavior out
    # of the pytest/xdist control process by running an isolated supervisor.
    script = """
import asyncio, sys
from pymongo import MongoClient
from pymongo.errors import AutoReconnect
from worker import Worker
from worker_resources import marked_processes

uri, name, token, fault = sys.argv[1:]
with MongoClient(uri, serverSelectionTimeoutMS=3000) as client:
    worker = Worker(client[name], poll_s=0.02)
    if fault == "admission":
        worker.pool.reserve = lambda *_: False
    if fault == "database":
        heartbeat = worker.store.heartbeat
        def interrupted(claim):
            if marked_processes(token):
                raise AutoReconnect("synthetic infrastructure failure")
            return heartbeat(claim)
        worker.store.heartbeat = interrupted
    raise SystemExit(asyncio.run(worker.run_attempt(token)))
"""
    env = {**os.environ, "LINEAROPT_EXECUTION_MODE": "supervised", "OPENBLAS_NUM_THREADS": "1"}
    return subprocess.Popen([sys.executable, "-c", script, TEST_URI, api.db.name, token, fault], env=env)


def wait_attempt(process):
    try:
        return process.wait(timeout=20)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)


def test_real_single_attempt_and_duplicate_task_are_fenced(store, api, record_property):
    provider = Provider()
    dispatch, job, token = prepare(store, api, provider)
    dispatch.reconcile()
    start = time.monotonic()
    assert wait_attempt(spawn_attempt(api, token)) == 0
    elapsed = time.monotonic() - start
    assert wait_attempt(spawn_attempt(api, token)) == 3
    done = document(store, job)
    assert verify_result(job["canonical"], done["result"])
    assert done["result_status"] == "GLOBAL_OPTIMAL"
    assert done["execution_metrics"]["orphans_remaining"] == 0
    assert store.db.worker_resources.count_documents({f"entries.{token}": {"$exists": True}}) == 0
    assert reserved(store, job)
    assert not marked_processes(token)
    provider.end(token, True)
    ManagedDispatch(api.db, provider).reconcile()
    assert not reserved(store, job)
    assert document(store, job)["managed_receipt"]["generation"] == 1
    record_property("managed_local_worker_elapsed_s", round(elapsed, 4))
    record_property("managed_local_worker_peak_rss", int(done["execution_metrics"]["execution_peak_rss_bytes"]))
    startup_ms = (done["managed_attempt"]["started_at"] - done["started_at_server"]).total_seconds() * 1000
    record_property("managed_local_claim_to_start_ms", round(startup_ms, 3))


def test_concurrent_dispatch_lost_ack_and_restart(store, api):
    provider = Provider()
    provider.lose_reply = True
    dispatch, job, token = prepare(store, api, provider)
    intent = document(store, job)
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(dispatch.advance, intent) for _ in range(4)]
        assert sum(isinstance(f.exception(timeout=10), ProviderUnavailable) for f in futures) == 1
    assert provider.launches == [token]
    restarted = ManagedDispatch(api.db, provider)
    restarted.reconcile()
    assert document(store, job)["managed_attempt"]["execution"] == next(iter(provider.executions))
    first = consume_attempt(store, token)
    assert first and consume_attempt(store, token) is None
    expire(store, first)
    assert store.recover()["recovered"] == 0
    provider.end(token)
    restarted.reconcile()
    replacement = store.claim(document(store, job), "replacement")
    assert replacement["execution_generation"] == 2
    assert not store.finish(first, {"status": "UNKNOWN"})


def test_unknown_send_is_held_and_no_second_tenant_launches(store, api):
    provider = Provider()
    dispatch, job, token = prepare(store, api, provider)
    other = seed(store, api, org="B")
    assert dispatch.prepare("B", other["id"]) is None
    second_provider = Provider()
    second_provider.parent += "-other"
    other_dispatch = ManagedDispatch(api.db, second_provider)
    second = other_dispatch.prepare("B", other["id"])
    assert second and second != token
    # Commit the sending intent but crash before the HTTP request was observable.
    store.jobs.update_one({"id": job["id"]}, {"$set": {"managed_attempt.phase": "sending"}})
    restart = ManagedDispatch(api.db, provider)
    for _ in range(3):
        restart.reconcile()
    assert provider.launches == []
    assert reserved(store, job)
    assert document(store, job)["managed_attempt"]["phase"] == "sending"


@pytest.mark.parametrize("after_launch", (False, True))
def test_cancel_before_worker_start(store, api, after_launch):
    provider = Provider()
    dispatch, job, token = prepare(store, api, provider)
    if after_launch:
        dispatch.reconcile()
    store.cancel("A", job["id"])
    assert consume_attempt(store, token) is None
    dispatch.reconcile()
    if after_launch:
        assert provider.cancels and reserved(store, job)
        provider.end(token)
        dispatch.reconcile()
    else:
        assert not provider.launches
    assert document(store, job)["state"] == "CANCELLED"
    assert not reserved(store, job)


@pytest.mark.parametrize("disconnect", (False, True))
def test_cancel_or_disconnect_during_real_execution(store, api, disconnect, record_property):
    provider = Provider()
    dispatch, job, token = prepare(store, api, provider, inject_failures={"exact": "timeout"})
    dispatch.reconcile()
    process = spawn_attempt(api, token, "database" if disconnect else "")
    try:
        if not disconnect:
            wait_for(store, job["id"], lambda _: bool(marked_processes(token)))
            store.cancel("A", job["id"])
        assert wait_attempt(process) == (1 if disconnect else 0)
    finally:
        if process.poll() is None:
            process.terminate()
            wait_attempt(process)
    doc = document(store, job)
    assert doc["execution_metrics"]["orphans_remaining"] == 0
    assert not marked_processes(token)
    assert reserved(store, job)
    provider.end(token)
    dispatch.reconcile()
    assert document(store, job)["state"] == ("QUEUED" if disconnect else "CANCELLED")
    if not disconnect:
        record_property("managed_local_cancel_ms", int(doc["cancellation_latency_ms"]))


def test_resource_admission_rejection_and_bad_identifiers(store, api):
    provider = Provider()
    dispatch, job, token = prepare(store, api, provider)
    dispatch.reconcile()
    assert wait_attempt(spawn_attempt(api, token, "admission")) == 1
    assert document(store, job)["failure_code"] == "resource_admission_unavailable"
    for invalid in ("%", {"$ne": ""}, str(uuid4()).upper(), "a" * 1000):
        with pytest.raises(ValueError):
            consume_attempt(store, invalid)
    assert consume_attempt(store, str(uuid4())) is None
    assert reserved(store, job)
    provider.end(token)
    dispatch.reconcile()
    assert document(store, job)["state"] == "QUEUED"


def test_retry_exhausts_only_after_second_provider_termination(store, api):
    provider = Provider()
    dispatch, job, token = prepare(store, api, provider)
    for generation in (1, 2):
        dispatch.reconcile()
        dispatch.reconcile()
        assert reserved(store, job)
        provider.end(token)
        dispatch.reconcile()
        assert document(store, job)["execution_generation"] == generation
        if generation == 1:
            token = dispatch.prepare("A", job["id"])
    assert document(store, job)["failure_code"] == "provider_retry_exhausted"
    assert not reserved(store, job)


def test_provider_http_contract_and_scope(monkeypatch):
    provider = CloudRunJobs(Provider.parent)
    token = str(uuid4())
    calls = []

    def call(method, path, **kwargs):
        calls.append((method, path, kwargs))
        return {}

    monkeypatch.setattr(provider, "_call", call)
    provider.launch(token, 125)
    assert calls == [("POST", provider.parent + ":run", {"json": {"overrides": {
        "taskCount": 1, "timeout": "125s", "containerOverrides": [{"name": "solver", "args": [token]}],
    }}})]
    good = provider.parent + "/executions/execution-1"
    provider.get(good)
    provider.cancel(good, "opaque")
    assert calls[-2][1] == good and calls[-1][1] == good + ":cancel"
    with pytest.raises(ProviderUnavailable):
        provider.cancel(good + "/../../not-allowed", "opaque")
