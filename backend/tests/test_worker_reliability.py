"""Real standalone-MongoDB race/fault tests and real OS process supervision tests."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import json
import os
import signal
import subprocess
import sys
import threading
import time
import uuid

import pytest
from fastapi import HTTPException
from pymongo.errors import AutoReconnect

from test_authorization import api, mongo_store, TEST_URI, SMALL, core, jobs, no_money
from job_store import ACTIVE, JobStore, submission_id
from optimization.canonical import ProblemIn, canonicalize


@pytest.fixture
def store(api):
    return JobStore(api.db)


@pytest.fixture
def local_worker_runtime(monkeypatch):
    # These development race tests also run on hosts without a delegated subtree.
    if not any(k in os.environ for k in ("LINEAROPT_CGROUP_ROOT", "LINEAROPT_JOB_MEMORY_MB", "LINEAROPT_EXECUTION_MODE")):
        monkeypatch.setenv("LINEAROPT_EXECUTION_MODE", "supervised")


def seed(store, api, key=None, org="A", **extra):
    jid = submission_id(org, key)
    body = {"id": jid, "org_id": org, "name": "Synthetic worker test", "state": "QUEUED", "attempt": 0,
            "cancel_requested": False, "created_by": "owner", "mode": "exact", "solvers": ["exact"],
            "time_limit_s": 5, "queued_at": "2026-11-07T00:00:00+00:00", "created_at": "2026-11-07T00:00:00+00:00",
            "canonical": canonicalize(ProblemIn(**SMALL)), "input": deepcopy(SMALL), "idempotency_key": key,
            "events": [], **extra}
    return store.submit(body, "synthetic-fingerprint")


def expire(store, claim):
    store.jobs.update_one({"org_id": claim["org_id"], "id": claim["id"]},
                           [{"$set": {"lease_until": {"$dateSubtract": {"startDate": "$$NOW", "unit": "millisecond", "amount": 1}}}}])


def process(api, mode, job, uri=TEST_URI, execution_env=None):
    env = {"PATH": os.environ.get("PATH", ""), "OPENBLAS_NUM_THREADS": "1", "CLERK_SECRET_KEY": "",
           "CLERK_PUBLISHABLE_KEY": "", "MONGO_URL": uri, "DB_NAME": api.db.name,
           "CORS_ORIGINS": "http://127.0.0.1:3000"}
    if execution_env:
        assert set(execution_env)<={'LINEAROPT_EXECUTION_MODE','LINEAROPT_CGROUP_ROOT','LINEAROPT_JOB_MEMORY_MB','LINEAROPT_EXACT_RESEARCH_MODE','LINEAROPT_FARLEY_V4_WRITE'}
        env.update(execution_env)
    for key in ("LINEAROPT_EXECUTION_MODE", "LINEAROPT_CGROUP_ROOT", "LINEAROPT_JOB_MEMORY_MB"):
        if key in os.environ:
            env.setdefault(key, os.environ[key])
    if "LINEAROPT_CGROUP_ROOT" not in env and "LINEAROPT_JOB_MEMORY_MB" not in env:
        env.setdefault("LINEAROPT_EXECUTION_MODE", "supervised")
    return subprocess.Popen([sys.executable, str(Path(__file__).with_name("worker_process_tools.py")),
                             mode, uri, api.db.name, job["org_id"], job["id"]],
                            env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


@pytest.mark.parametrize("iteration", range(10))
def test_two_workers_claim_one_job(store, api, iteration):
    job = seed(store, api)
    barrier = threading.Barrier(2)
    def claim(i):
        barrier.wait(5)
        return store.claim(job, "worker-" + str(i))
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(claim, range(2)))
    winners = [r for r in results if r]
    assert len(winners) == 1 and winners[0]["execution_generation"] == 1
    assert store.jobs.find_one({"id": job["id"]})["attempt"] == 1


def test_memory_exposure_records_actual_covered_time_without_extrapolation():
    from execution_process import MemoryExposure

    meter = MemoryExposure()
    meter.record(100, 0)
    assert meter.receipt() == {}
    meter.record(300, 100_000_000)
    meter.record(900, 4_100_000_000)
    meter.record(100, 4_300_000_000)
    assert meter.receipt() == {"cgroup_memory_byte_ms_observed": 120_000, "cgroup_memory_sampled_ms": 300}


def test_worker_first_plan_histogram_ignores_unobserved_and_unbounded_values():
    import telemetry

    before = {row["le_seconds"]: row["count"] for row in telemetry.snapshot()["first_plan_histogram"]}
    for seconds in (None, float("nan"), -1, True, "not measured"):
        telemetry.completion("UNKNOWN", first_plan_seconds=seconds)
    telemetry.completion("FEASIBLE_NOT_PROVEN", first_plan_seconds=.08)
    current = telemetry.worker_signals()
    after = {row["le_seconds"]: row["count"] for row in current["first_plan_histogram"]}
    assert after.get("0.05", 0) == before.get("0.05", 0)
    assert after["0.1"] == before.get("0.1", 0) + 1
    assert after["inf"] == before.get("inf", 0) + 1
    current["first_plan_histogram"].append({"le_seconds": "tenant-private", "count": 500})
    promoted = telemetry.worker_prometheus([current])
    assert 'linearopt_worker_first_plan_duration_seconds_bucket{le="0.1"}' in promoted
    assert "tenant-private" not in promoted


@pytest.mark.parametrize("recovered", [False, True])
def test_usage_receipts_keep_each_fenced_generation_without_double_settlement(store, api, recovered):
    first = store.claim(seed(store, api), "first-worker")
    if recovered:
        expire(store, first)
        assert store.recover()["recovered"] == 1
    else:
        assert store.fail(first, "synthetic_failure", retryable=True,
                          metrics={"duration_s": 1.25, "execution_peak_rss_bytes": 512})
    settled = store.jobs.find_one({"id": first["id"]})
    second = store.claim(settled, "replacement")
    assert second
    assert not store.finish(first, {"status": "UNKNOWN"}, {"duration_s": 9})
    assert store.finish(second, {"status": "UNKNOWN"}, {
        "duration_s": 2.5, "cgroup_cpu_observed_us": 456, "hard_memory_peak_bytes": False, "confidential": 123,
        "reservation_memory_bytes": 2048, "reservation_observed_ms": 2600,
    })
    assert not store.finish(second, {"status": "UNKNOWN"}, {"duration_s": 8})
    record = store.jobs.find_one({"id": first["id"]})["usage_receipts_v1"]
    assert set(record) == {"g1", "g2"}
    assert record["g1"] == settled["usage_receipts_v1"]["g1"]
    assert record["g1"]["outcome"] == ("lease_expired" if recovered else "retry")
    assert record["g1"].get("duration_ms") == (None if recovered else 1250)
    assert record["g2"]["outcome"] == "completed" and record["g2"]["duration_ms"] == 2500
    assert record["g2"]["cgroup_cpu_observed_us"] == 456
    assert record["g2"]["reserved_memory_byte_ms"] == 2048 * 2600
    assert record["g2"]["reservation_measurement"] == "worker-supervision/v1"
    assert set(record["g2"]) == {"claimed_at", "settled_at", "outcome", "duration_ms", "cgroup_cpu_observed_us",
                               "reservation_memory_bytes", "reservation_observed_ms", "reserved_memory_byte_ms",
                               "reservation_measurement"}


@pytest.mark.parametrize("iteration", range(6))
def test_recovery_and_stale_mutations_are_fenced(store, api, iteration):
    first = store.claim(seed(store, api), "old-worker")
    expire(store, first)
    barrier = threading.Barrier(2)
    def recover(_):
        barrier.wait(5)
        return store.recover()
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(recover, range(2)))
    assert sum(r["recovered"] for r in results) == 1
    second = store.claim(store.jobs.find_one({"id": first["id"]}), "new-worker")
    assert second["execution_generation"] > first["execution_generation"]
    before = store.jobs.find_one({"id": first["id"]})
    assert not store.heartbeat(first)
    assert not store.event(first, {"stage": "VERIFYING", "message": "stale", "objective": [123]})
    assert not store.finish(first, {"status": "UNKNOWN"})
    assert not store.fail(first, "stale-failure")
    assert not store.acknowledge_cancel(first)
    assert store.jobs.find_one({"id": first["id"]}) == before
    assert store.finish(second, {"status": "UNKNOWN"})


def test_server_clock_expiry_blocks_renewal_and_result_before_reassignment(store, api):
    claim = store.claim(seed(store, api), "worker")
    expire(store, claim)
    assert not store.heartbeat(claim)
    assert not store.finish(claim, {"status": "UNKNOWN"})
    assert not store.event(claim, {"stage": "RUNNING"})


@pytest.mark.parametrize("iteration", range(10))
def test_cancellation_completion_race_has_one_truth(store, api, iteration):
    claim = store.claim(seed(store, api), "worker")
    barrier = threading.Barrier(2)
    def finish():
        barrier.wait(5)
        return store.finish(claim, {"status": "UNKNOWN"})
    def cancel():
        barrier.wait(5)
        return store.cancel(claim["org_id"], claim["id"])
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.submit(finish), pool.submit(cancel)
        published, response = a.result(), b.result()
    if published:
        assert response["state"] == "COMPLETED" and not response.get("cancel_requested")
    else:
        assert response["cancel_requested"] and store.acknowledge_cancel(claim)
        assert store.jobs.find_one({"id": claim["id"]})["state"] == "CANCELLED"
    before = store.jobs.find_one({"id": claim["id"]})
    assert store.cancel(claim["org_id"], claim["id"])["state"] == before["state"]
    assert not store.finish(claim, {"status": "GLOBAL_OPTIMAL"})
    assert store.jobs.find_one({"id": claim["id"]}) == before


def test_retry_exhaustion_releases_admission(store, api):
    claim = store.claim(seed(store, api), "first")
    expire(store, claim)
    assert store.recover()["recovered"] == 1
    second = store.claim(store.jobs.find_one({"id": claim["id"]}), "second")
    expire(store, second)
    assert store.recover()["retry_exhausted"] == 1
    current = store.jobs.find_one({"id": claim["id"]})
    assert current["state"] == "FAILED" and current["attempt"] == 2
    assert claim["id"] not in store.db.organizations.find_one({"id": "A"})["job_admissions"]


def test_cancelled_expired_execution_never_reassigns(store, api):
    claim = store.claim(seed(store, api), "first")
    store.cancel("A", claim["id"])
    expire(store, claim)
    assert store.recover()["cancelled"] == 1
    assert not store.claim(store.jobs.find_one({"id": claim["id"]}), "second")
    assert store.jobs.find_one({"id": claim["id"]})["state"] == "CANCELLED"


@pytest.mark.parametrize("limit", [1, 2, 4, 16])
def test_atomic_tenant_admission_under_concurrent_submissions(store, api, limit):
    plan = {1: "personal", 2: "professional", 4: "business", 16: "enterprise"}[limit]
    api.db.organizations.update_one({"id": "A"}, {"$set": {"plan": plan}})
    barrier = threading.Barrier(20)
    def submit(_):
        barrier.wait(10)
        try:
            return seed(JobStore(api.db), api)["id"]
        except HTTPException as exc:
            assert exc.status_code == 429
            return None
    with ThreadPoolExecutor(20) as pool:
        results = list(pool.map(submit, range(20)))
    assert len([r for r in results if r]) == limit
    assert len(api.db.organizations.find_one({"id": "A"})["job_admissions"]) == limit
    assert api.db.jobs.count_documents({"org_id": "A", "state": "QUEUED"}) == limit


def test_duplicate_admission_is_single_and_plan_downgrade_grandfathers_existing(store, api):
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda _: seed(JobStore(api.db), api, "same-key"), range(8)))
    assert len({r["id"] for r in results}) == 1
    assert len(api.db.organizations.find_one({"id": "A"})["job_admissions"]) == 1
    second = seed(store, api)
    api.db.organizations.update_one({"id": "A"}, {"$set": {"plan": "personal"}})
    with pytest.raises(HTTPException) as exc:
        seed(store, api)
    assert exc.value.status_code == 429
    store.cancel("A", results[0]["id"])
    with pytest.raises(HTTPException):
        seed(store, api)
    store.cancel("A", second["id"])
    assert seed(store, api)["state"] == "QUEUED"


def test_reserved_submission_recovers_after_materialization_failure(store, api, monkeypatch):
    original = store.materialize
    monkeypatch.setattr(store, "materialize", lambda *args: (_ for _ in ()).throw(AutoReconnect("synthetic failure")))
    with pytest.raises(AutoReconnect):
        seed(store, api, "pending-materialize")
    org = api.db.organizations.find_one({"id": "A"})
    assert len(org["job_admissions"]) == 1
    monkeypatch.setattr(store, "materialize", original)
    store.reconcile()
    job = store.jobs.find_one({"id": next(iter(org["job_admissions"]))})
    assert job["state"] == "QUEUED" and job["execution_generation"] == 0
    assert seed(store, api, "pending-materialize")["id"] == job["id"]


def test_unknown_claim_ack_recovers_own_nonce_without_second_attempt(store, api, monkeypatch):
    from pymongo.synchronous.collection import Collection
    original = Collection.find_one_and_update
    lost = False
    def fail(c, *args, **kwargs):
        nonlocal lost
        result = original(c, *args, **kwargs)
        if c.name == "jobs" and not lost:
            lost = True
            raise AutoReconnect("synthetic lost acknowledgement")
        return result
    monkeypatch.setattr(Collection, "find_one_and_update", fail)
    claim = store.claim(seed(store, api), "worker", execution_id="stable-claim-test")
    assert claim and claim["execution_id"] == "stable-claim-test" and claim["attempt"] == 1


def test_unknown_admission_ack_charges_once(store, api, monkeypatch):
    from pymongo.synchronous.collection import Collection
    original = Collection.update_one
    lost = False
    def fail(c, q, u, *args, **kwargs):
        nonlocal lost
        result = original(c, q, u, *args, **kwargs)
        if c.name == "organizations" and "job_admissions" in u.get("$set", {}) and isinstance(q.get("admission_revision"), int) and not lost:
            lost = True
            raise AutoReconnect("synthetic admission acknowledgement loss")
        return result
    monkeypatch.setattr(Collection, "update_one", fail)
    job = seed(store, api, "unknown-admission")
    assert job["state"] == "QUEUED" and lost
    assert len(api.db.organizations.find_one({"id": "A"})["job_admissions"]) == 1


def test_stale_owner_in_a_real_process_cannot_publish(store, api):
    job = seed(store, api)
    p = process(api, "claim-pause", job)
    try:
        assert p.stdout.readline().strip() == "CLAIMED"
        old = store.jobs.find_one({"id": job["id"]})
        expire(store, old)
        assert store.recover()["recovered"] == 1
        new = store.claim(store.jobs.find_one({"id": job["id"]}), "replacement")
        before = store.jobs.find_one({"id": job["id"]})
        p.stdin.write("publish\n"); p.stdin.flush()
        results = json.loads(p.stdout.readline())
        assert results == {"heartbeat": False, "progress": False, "finish": False}
        assert p.wait(timeout=5) == 0
        assert store.jobs.find_one({"id": job["id"]}) == before
        assert store.finish(new, {"status": "UNKNOWN"})
    finally:
        if p.poll() is None:
            p.kill()
        p.wait(timeout=5)


def test_independent_processes_compete_for_one_claim(store, api):
    job = seed(store, api)
    children = [process(api, "claim-once", job) for _ in range(2)]
    try:
        for p in children:
            p.stdin.write("go\n"); p.stdin.flush()
        results = [p.stdout.readline().strip() for p in children]
        assert sorted(results) == ["CLAIMED", "CONFLICT"]
        assert all(p.wait(timeout=5) == 0 for p in children)
    finally:
        for p in children:
            if p.poll() is None:
                p.kill()
            p.wait(timeout=5)


def wait_for(store, jid, predicate, timeout=20):
    import time
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        doc = store.jobs.find_one({"id": jid})
        if predicate(doc):
            return doc
        time.sleep(0.05)
    raise AssertionError("Timed out waiting for the controlled worker state")


def wait_for_admission_release(store, job, timeout=5):
    """Terminal publication precedes the recoverable organization release write."""
    import time
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        org = store.db.organizations.find_one({"id": job["org_id"]})
        if job["id"] not in org.get("job_admissions", {}):
            return org
        time.sleep(0.01)
    raise AssertionError("Terminal job admission was not released within the bounded recovery interval")


def stop_worker(p):
    import signal
    if p.poll() is None:
        p.send_signal(signal.SIGTERM)
    try:
        p.wait(timeout=8)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait(timeout=5)
    if p.stderr and not p.stderr.closed:
        errors = p.stderr.read()
        if errors:
            with Path("/tmp/linearopt-task002-driver-errors.log").open("a") as log:
                log.write(errors)


def test_real_worker_process_runs_existing_hub_and_independent_verifier(store, api):
    from optimization.verifier import verify_plan
    job = seed(store, api)
    p = process(api, "worker", job)
    try:
        assert p.stdout.readline().strip() == "READY"
        doc = wait_for(store, job["id"], lambda j: j["state"] in ("COMPLETED", "FAILED"))
        assert doc["state"] == "COMPLETED", doc.get("failure_code")
        assert doc["result_status"] == "GLOBAL_OPTIMAL"
        assert verify_plan(job["canonical"], doc["result"]["plan"])["valid"]
        metrics = doc["execution_metrics"]
        assert metrics["orphans_remaining"] == 0
        assert metrics["hub_peak_rss_bytes"] > 0 and metrics["solver_children_peak_rss_bytes"] > 0
        wait_for_admission_release(store, job)
    finally:
        stop_worker(p)


@pytest.mark.parametrize("iteration", range(6))
def test_terminal_visibility_precedes_bounded_admission_release(store, api, monkeypatch, iteration):
    """Force the exact standalone-MongoDB interleaving observed on GitHub."""
    job = seed(store, api)
    claim = store.claim(job, "worker")
    entered, resume = threading.Event(), threading.Event()
    release = store.release
    def paused(org_id, jid):
        entered.set()
        if not resume.wait(5):
            raise AssertionError("Controlled release was not resumed")
        return release(org_id, jid)
    monkeypatch.setattr(store, "release", paused)
    with ThreadPoolExecutor(1) as pool:
        pending = pool.submit(store.finish, claim, {"status": "UNKNOWN"})
        try:
            assert entered.wait(5)
            terminal = store.jobs.find_one({"id": job["id"]})
            assert terminal["state"] == "COMPLETED"
            assert job["id"] in store.db.organizations.find_one({"id": "A"})["job_admissions"]
            assert not pending.done()
        finally:
            resume.set()
        assert pending.result(timeout=5)
    wait_for_admission_release(store, job)
    assert store.jobs.find_one({"id": job["id"]}) == terminal


@pytest.mark.parametrize("committed", [False, True])
def test_lost_admission_release_ack_recovers_without_terminal_rewrite(store, api, monkeypatch, committed):
    from pymongo.synchronous.collection import Collection
    job = seed(store, api, key="terminal-release-recovery")
    claim = store.claim(job, "worker")
    update = Collection.update_one
    target = "job_admissions." + job["id"]
    lost = False
    def interrupt(collection, query, change, *args, **kwargs):
        nonlocal lost
        if collection.name == "organizations" and isinstance(change, dict) and target in change.get("$unset", {}) and not lost:
            lost = True
            if committed:
                update(collection, query, change, *args, **kwargs)
            raise AutoReconnect("synthetic admission release acknowledgement loss")
        return update(collection, query, change, *args, **kwargs)
    monkeypatch.setattr(Collection, "update_one", interrupt)
    with pytest.raises(AutoReconnect):
        store.finish(claim, {"status": "UNKNOWN"})
    terminal = store.jobs.find_one({"id": job["id"]})
    assert terminal["state"] == "COMPLETED"
    assert (job["id"] in store.db.organizations.find_one({"id": "A"})["job_admissions"]) == (not committed)
    store.reconcile()
    wait_for_admission_release(store, job)
    assert store.jobs.find_one({"id": job["id"]}) == terminal
    assert seed(store, api, key="terminal-release-recovery")["id"] == job["id"]
    assert store.jobs.count_documents({"org_id": "A", "id": job["id"]}) == 1
    assert not store.db.organizations.find_one({"id": "A"})["job_admissions"]


def test_resource_measurement_honors_cgroup_memory_cpu_and_affinity(tmp_path):
    from worker_resources import capacity
    (tmp_path / "memory.max").write_text(str(4 * 1024**3))
    (tmp_path / "memory.current").write_text(str(1024**3))
    (tmp_path / "cpu.max").write_text("150000 100000")
    info = tmp_path / "meminfo"
    info.write_text("MemTotal: 33554432 kB\nMemAvailable: 16777216 kB\n")
    cap = capacity(tmp_path, info, affinity=8)
    assert cap.memory_bytes == 4 * 1024**3
    assert cap.available_bytes == 3 * 1024**3
    assert cap.cpu_units == 1500 and cap.reliable


def test_unknown_resource_capacity_fails_conservatively(tmp_path):
    from worker_resources import capacity
    cap = capacity(tmp_path, tmp_path / "missing", affinity=64)
    assert not cap.reliable and cap.cpu_units == 1000
    assert cap.memory_bytes <= 2 * 1024**3


@pytest.mark.parametrize("missing", ["all", "memory", "cpu"])
def test_host_memory_does_not_hide_unknown_or_invalid_cgroup_limits(tmp_path, missing):
    from worker_resources import capacity
    info = tmp_path / "meminfo"
    info.write_text("MemTotal: 33554432 kB\nMemAvailable: 16777216 kB\n")
    if missing != "all":
        (tmp_path / "memory.max").write_text("invalid" if missing == "memory" else str(8 * 1024**3))
        (tmp_path / "memory.current").write_text(str(1024**3))
        (tmp_path / "cpu.max").write_text("invalid" if missing == "cpu" else "400000 100000")
    cap = capacity(tmp_path, info, affinity=64)
    assert not cap.reliable and cap.cpu_units == 1000
    assert cap.memory_bytes <= 2 * 1024**3


def test_explicit_unlimited_cgroup_uses_measured_host_capacity_not_cpu_inference(tmp_path):
    from worker_resources import capacity
    info = tmp_path / "meminfo"
    info.write_text("MemTotal: 33554432 kB\nMemAvailable: 16777216 kB\n")
    (tmp_path / "memory.max").write_text("max")
    (tmp_path / "memory.current").write_text(str(1024**3))
    (tmp_path / "cpu.max").write_text("max 100000")
    cap = capacity(tmp_path, info, affinity=8)
    assert cap.reliable and cap.cpu_units == 8000
    assert cap.memory_bytes == 32 * 1024**3 and cap.available_bytes == 16 * 1024**3
    assert cap.current_bytes == 1024**3


@pytest.mark.parametrize("stage", ["PRESOLVE", "RUNNING", "VERIFYING"])
def test_real_process_cancellation_at_each_stage_terminates_tree(store, api, stage):
    import time
    from worker_resources import marked_processes
    job = seed(store, api, time_limit_s=20, inject_failures={"test_stage": stage})
    p = process(api, "worker-controlled", job)
    try:
        assert p.stdout.readline().strip() == "READY"
        active = wait_for(store, job["id"], lambda j: j.get("stage") == stage and bool(j.get("events")))
        started = time.monotonic()
        store.cancel("A", job["id"])
        done = wait_for(store, job["id"], lambda j: j["state"] == "CANCELLED", timeout=5)
        assert time.monotonic() - started < 3
        assert not marked_processes(active["execution_id"])
        assert done["execution_metrics"]["orphans_remaining"] == 0
        assert done["cancellation_latency_ms"] < 3000
    finally:
        stop_worker(p)


@pytest.mark.parametrize("death_signal", ["SIGTERM", "SIGKILL"])
def test_real_worker_death_and_restart_recovers_without_orphans(store, api, death_signal):
    import signal
    import time
    from worker_resources import marked_processes
    job = seed(store, api, time_limit_s=20, inject_failures={"test_stage": "RUNNING"})
    p = process(api, "worker-controlled", job)
    replacement = None
    try:
        assert p.stdout.readline().strip() == "READY"
        active = wait_for(store, job["id"], lambda j: j.get("stage") == "RUNNING" and bool(j.get("events")))
        # Ensure the controlled descendant tree really exists before crashing its owner.
        until = time.monotonic() + 3
        while len(marked_processes(active["execution_id"])) < 3 and time.monotonic() < until:
            time.sleep(0.02)
        assert len(marked_processes(active["execution_id"])) >= 3
        p.send_signal(getattr(signal, death_signal))
        p.wait(timeout=8)
        until = time.monotonic() + 2
        while marked_processes(active["execution_id"]) and time.monotonic() < until:
            time.sleep(0.02)
        assert not marked_processes(active["execution_id"])
        # A different real worker now executes the unchanged real Solver Hub.
        replacement = process(api, "worker", job)
        assert replacement.stdout.readline().strip() == "READY"
        done = wait_for(store, job["id"], lambda j: j["state"] == "COMPLETED", timeout=15)
        assert done["execution_generation"] > active["execution_generation"]
        assert done["result_status"] == "GLOBAL_OPTIMAL" and done["result"]["verification"]["valid"]
    finally:
        stop_worker(p)
        if replacement:
            stop_worker(replacement)


def test_root_solver_session_crash_cleans_grandchildren_and_exhausts_bounded_retry(store, api):
    from worker_resources import marked_processes
    job = seed(store, api, inject_failures={"test_action": "crash"})
    p = process(api, "worker-controlled", job)
    try:
        assert p.stdout.readline().strip() == "READY"
        done = wait_for(store, job["id"], lambda j: j["state"] == "FAILED", timeout=15)
        assert done["attempt"] == 2 and done["failure_code"] == "execution_process_exit"
        assert done["execution_metrics"]["orphans_remaining"] == 0
        assert not marked_processes(done["execution_id"])
        assert not store.db.worker_resources.find_one({"id": __import__("worker_resources").domain_id()})["entries"]
    finally:
        stop_worker(p)


def test_actual_memory_error_does_not_leak_slot_or_stop_other_jobs(store, api):
    bad = seed(store, api, inject_failures={"test_action": "memory"})
    p = process(api, "worker-controlled", bad)
    good_worker = None
    try:
        assert p.stdout.readline().strip() == "READY"
        failed = wait_for(store, bad["id"], lambda j: j["state"] == "FAILED")
        assert failed["failure_code"] == "execution_memory_exhausted"
        assert failed["execution_metrics"]["orphans_remaining"] == 0
        stop_worker(p)
        good = seed(store, api)
        good_worker = process(api, "worker", good)
        assert good_worker.stdout.readline().strip() == "READY"
        done = wait_for(store, good["id"], lambda j: j["state"] == "COMPLETED")
        assert done["result_status"] == "GLOBAL_OPTIMAL"
    finally:
        stop_worker(p)
        if good_worker:
            stop_worker(good_worker)


@pytest.mark.parametrize('iteration',range(3))
def test_two_independent_workers_execute_simultaneously_without_changing_completed_results(store, api,iteration):
    first = seed(store, api)
    p1 = process(api, "worker", first)
    p2 = None
    try:
        assert p1.stdout.readline().strip() == "READY"
        complete = wait_for(store, first["id"], lambda j: j["state"] == "COMPLETED")
        stop_worker(p1)
        a = seed(store, api, time_limit_s=20, inject_failures={"test_stage": "RUNNING"})
        b = seed(store, api, time_limit_s=20, inject_failures={"test_stage": "RUNNING"})
        p1 = process(api, "worker-controlled-barrier", a)
        p2 = process(api, "worker-controlled-barrier", b)
        assert p1.stdout.readline().strip() == p2.stdout.readline().strip() == "READY"
        for process_ in (p1,p2):
            process_.stdin.write('\n');process_.stdin.flush()
        from worker_resources import marked_processes
        import time
        deadline=time.monotonic()+20
        while time.monotonic()<deadline:
            current=list(store.jobs.find({'id':{'$in':[a['id'],b['id']]}}))
            # Past-attempt events do not establish concurrent current ownership.
            if len(current)==2 and len({j.get('worker_id') for j in current})==2 and all(
                j['state']=='RUNNING' and any(e.get('execution_id')==j.get('execution_id') for e in j.get('events',[]))
                and marked_processes(j['execution_id']) for j in current):
                break
            time.sleep(.05)
        else:raise AssertionError('Two independent live execution owners were not observed together')
        assert store.jobs.count_documents({"state": {"$in": ACTIVE}}) == 2
        p1.kill(); p1.wait(timeout=5)
        assert store.jobs.find_one({"id": first["id"]}) == complete
        store.cancel("A", a["id"])
        store.cancel("A", b["id"])
        for job in (a,b):wait_for(store, job["id"], lambda j: j["state"] == "CANCELLED")
        assert store.jobs.find_one({"id":first["id"]})==complete
    finally:
        stop_worker(p1)
        if p2:
            stop_worker(p2)


def test_resource_pool_cas_bounds_aggregate_concurrent_reservations(store, api):
    from worker_resources import Capacity, MIB, ResourcePool
    cap = Capacity(8 * 1024 * MIB, 0, 8 * 1024 * MIB, 4000, True)
    budget = {"memory_bytes": 1792 * MIB, "cpu_units": 1000}
    barrier = threading.Barrier(10)
    def reserve(i):
        pool = ResourcePool(api.db, identifier="synthetic-shared-host")
        barrier.wait(5)
        return pool.reserve(str(uuid.uuid4()), budget, cap)
    with ThreadPoolExecutor(10) as executor:
        results = list(executor.map(reserve, range(10)))
    doc = api.db.worker_resources.find_one({"id": "synthetic-shared-host"})
    assert sum(results) == len(doc["entries"]) == 3
    assert sum(e["memory_bytes"] for e in doc["entries"].values()) <= cap.budget_bytes
    assert sum(e["cpu_units"] for e in doc["entries"].values()) <= cap.cpu_units


def test_resource_pool_one_hundred_shared_domain_races(store, api):
    from worker_resources import Capacity, MIB, ResourcePool

    cap = Capacity(8192 * MIB, 0, 8192 * MIB, 3000, True)
    budget = {"memory_bytes": 3200 * MIB, "cpu_units": 1200}
    with ThreadPoolExecutor(6) as executor:
        for round_number in range(100):
            domain = f"contention-{round_number}"
            pool = ResourcePool(api.db, identifier=domain)
            barrier = threading.Barrier(6)
            # Two contenders target the same nonce. Successful retries must
            # account for that nonce once, even when both receive success.
            keys = [str(uuid.uuid4()) for _ in range(5)]
            keys.append(keys[0])

            def reserve(key):
                barrier.wait(10)
                return key, pool.reserve(key, budget, cap)

            results = dict()
            for key, accepted in executor.map(reserve, keys):
                results[key] = results.get(key, False) or accepted
            document = api.db.worker_resources.find_one({"id": domain})
            entries = document["entries"]
            assert set(entries) == {key for key, accepted in results.items() if accepted}
            assert len(entries) == document["revision"] == 2
            assert sum(entry["memory_bytes"] for entry in entries.values()) <= cap.budget_bytes
            assert sum(entry["cpu_units"] for entry in entries.values()) <= cap.cpu_units


def test_one_hundred_contenders_for_the_last_physical_slot(store, api):
    from worker_resources import Capacity, MIB, ResourcePool

    pool = ResourcePool(api.db, identifier="last-shared-slot")
    cap = Capacity(8192 * MIB, 0, 8192 * MIB, 3000, True)
    budget = {"memory_bytes": 3200 * MIB, "cpu_units": 1800}
    keys = [str(uuid.uuid4()) for _ in range(100)]
    barrier = threading.Barrier(len(keys))

    def reserve(key):
        barrier.wait(15)
        return pool.reserve(key, budget, cap)

    with ThreadPoolExecutor(len(keys)) as executor:
        winners = [key for key, accepted in zip(keys, executor.map(reserve, keys)) if accepted]
    document = api.db.worker_resources.find_one({"id": pool.identifier})
    assert len(winners) == 1 and list(document["entries"]) == winners
    assert pool.release(winners[0])
    assert pool.summary() == {"reserved_memory_bytes": 0, "reserved_cpu_units": 0}


@pytest.mark.parametrize("committed", [True, False])
def test_resource_pool_recovers_or_preserves_ambiguous_reservation(store, api, monkeypatch, committed):
    from worker_resources import Capacity, MIB, ResourcePool

    pool = ResourcePool(api.db, identifier="uncertain-reservation")
    cap = Capacity(8192 * MIB, 0, 8192 * MIB, 3000, True)
    budget = {"memory_bytes": 3200 * MIB, "cpu_units": 1200}
    key = str(uuid.uuid4())
    collection = pool.c

    class Fault:
        find_one = collection.find_one

        def update_one(self, *args, **kwargs):
            if committed:
                collection.update_one(*args, **kwargs)
            raise AutoReconnect("synthetic lost acknowledgement")

    with monkeypatch.context() as scope:
        scope.setattr(pool, "c", Fault())
        if committed:
            assert pool.reserve(key, budget, cap)
        else:
            with pytest.raises(AutoReconnect):
                pool.reserve(key, budget, cap)
    assert pool.reserve(key, budget, cap)
    assert not pool.reserve(key, {**budget, "cpu_units": 1400}, cap)
    document = collection.find_one({"id": pool.identifier})
    assert document["revision"] == 1 and set(document["entries"]) == {key}


def test_real_network_interruption_stops_execution_then_recovers(store, api, tmp_path):
    import time
    from mongo_fault_proxy import MongoFaultProxy
    from worker_resources import marked_processes
    gate = tmp_path / "network-recovered"
    job = seed(store, api, time_limit_s=20,
               inject_failures={"test_action": "gate", "test_gate": str(gate), "test_stage": "RUNNING"})
    proxy = MongoFaultProxy(TEST_URI)
    p = process(api, "worker-controlled", job, uri=proxy.uri)
    try:
        assert p.stdout.readline().strip() == "READY"
        first = wait_for(store, job["id"], lambda j: bool(j.get("events")))
        proxy.block()
        deadline = time.monotonic() + 6
        while marked_processes(first["execution_id"]) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not marked_processes(first["execution_id"])
        assert store.jobs.find_one({"id": job["id"]})["state"] != "COMPLETED"
        proxy.restore()
        gate.touch()
        done = wait_for(store, job["id"], lambda j: j["state"] == "COMPLETED", timeout=20)
        assert done["execution_generation"] > first["execution_generation"]
        assert done["result_status"] == "UNKNOWN" and done["attempt"] == 2
    finally:
        proxy.restore()
        stop_worker(p)
        proxy.close()


def test_paused_stale_worker_cannot_overwrite_replacement_result(store, api):
    import signal
    import time
    from worker_resources import marked_processes
    job = seed(store, api, time_limit_s=20, inject_failures={"test_stage": "RUNNING"})
    old = process(api, "worker-controlled", job)
    replacement = None
    paused = False
    try:
        assert old.stdout.readline().strip() == "READY"
        first = wait_for(store, job["id"], lambda j: bool(j.get("events")))
        old.send_signal(signal.SIGSTOP)
        paused = True
        expire(store, first)
        store.recover()
        replacement = process(api, "worker", job)
        assert replacement.stdout.readline().strip() == "READY"
        completed = wait_for(store, job["id"], lambda j: j["state"] == "COMPLETED", timeout=15)
        assert completed["execution_generation"] > first["execution_generation"]
        deadline = time.monotonic() + 3
        while marked_processes(first["execution_id"]) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not marked_processes(first["execution_id"])
        old.send_signal(signal.SIGCONT)
        paused = False
        time.sleep(0.5)
        assert store.jobs.find_one({"id": job["id"]}) == completed
    finally:
        if paused and old.poll() is None:
            old.send_signal(signal.SIGCONT)
        stop_worker(old)
        if replacement:
            stop_worker(replacement)


def test_actual_execution_timeout_reclaims_resource_slot(store, api):
    job = seed(store, api, time_limit_s=1, inject_failures={"test_stage": "PRESOLVE"})
    p = process(api, "worker-controlled", job)
    try:
        assert p.stdout.readline().strip() == "READY"
        failed = wait_for(store, job["id"], lambda j: j["state"] == "FAILED", timeout=20)
        assert failed["failure_code"] == "execution_timeout"
        assert failed["execution_metrics"]["orphans_remaining"] == 0
        assert failed["execution_metrics"]["duration_s"] < 16
        assert not api.db.worker_resources.find_one({"id": __import__("worker_resources").domain_id()})["entries"]
    finally:
        stop_worker(p)


def test_financial_projection_and_tenant_authorization_survive_real_recovery(store, api):
    cp_input = deepcopy(SMALL)
    cp_input["stocks"][0]["unit_cost"] = "9876543.21"
    cp_input["objectives"] = ["material_cost", "stock_count"]
    job = seed(store, api, input=cp_input, canonical=canonicalize(ProblemIn(**cp_input)),
               inject_failures={"test_stage": "RUNNING"})
    old = process(api, "worker-controlled", job)
    new = None
    try:
        assert old.stdout.readline().strip() == "READY"
        first = wait_for(store, job["id"], lambda j: bool(j.get("events")))
        old.kill(); old.wait(timeout=5)
        expire(store, first)
        new = process(api, "worker", job)
        assert new.stdout.readline().strip() == "READY"
        wait_for(store, job["id"], lambda j: j["state"] == "COMPLETED")
        public = api.client.get("/api/jobs/" + job["id"], headers=api.headers("planner"))
        assert public.status_code == 200
        no_money(public.json())
        assert public.json()["result"]["objective_vector"][0]["restricted"]
        allowed = api.client.get("/api/jobs/" + job["id"], headers=api.headers("owner"))
        assert allowed.status_code == 200 and allowed.json()["result"]["kpis"]["material_cost"] == 987654321
        foreign = api.client.get("/api/jobs/" + job["id"], headers=api.headers("foreign", "B"))
        assert foreign.status_code == 404
        csv = api.client.get("/api/jobs/" + job["id"] + "/cutting-list.csv", headers=api.headers("planner"))
        assert csv.status_code == 200 and "9876543" not in csv.text
    finally:
        stop_worker(old)
        if new:
            stop_worker(new)


def start_api_process(api, failpoint=None, mongo_uri=None, startup=False, platform_admin=None, diagnostics=None, keepalive=None):
    import socket
    import time
    import httpx
    from cryptography.hazmat.primitives import serialization
    from test_authorization import KEY
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0)); listener.listen()
    port = listener.getsockname()[1]
    mongo_uri = mongo_uri or TEST_URI
    env = {"PATH": os.environ.get("PATH", ""), "OPENBLAS_NUM_THREADS": "1", "CLERK_SECRET_KEY": "",
           "CLERK_PUBLISHABLE_KEY": "", "MONGO_URL": mongo_uri, "DB_NAME": api.db.name,
           "CORS_ORIGINS": "http://127.0.0.1:3000", "LINEAROPT_TEST_LISTEN_FD": str(listener.fileno())}
    if failpoint:
        env["LINEAROPT_TEST_API_FAILPOINT"] = failpoint
    if startup:
        env["LINEAROPT_TEST_STARTUP"] = "true"
        env["WORKER_ENABLED"] = "false"
    if platform_admin:
        env['PLATFORM_ADMIN_USER_IDS']=platform_admin
        env['REQUIRE_ADMIN_MFA']='true'
    if diagnostics is not None:
        env['LINEAROPT_TEST_DIAGNOSTIC_PATH']=str(diagnostics)
    if keepalive is not None:
        env['LINEAROPT_TEST_KEEPALIVE_SECONDS']=str(keepalive)
    p = subprocess.Popen([sys.executable, str(Path(__file__).with_name("worker_process_tools.py")),
                         "api", mongo_uri, api.db.name, "A", "unused"], env=env, pass_fds=(listener.fileno(),),
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    listener.close()
    public = KEY.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    p.stdin.write(json.dumps({"public_key": public}) + "\n"); p.stdin.flush()
    endpoint = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            if httpx.get(endpoint + "/api/health", timeout=0.5).status_code == 200:
                return p, endpoint
        except httpx.HTTPError:
            pass
        time.sleep(0.05)
    stop_worker(p)
    raise AssertionError("Isolated signed-session API process failed to start")


def test_multiple_real_api_instances_enforce_tenant_limit_and_duplicate_idempotency(store, api):
    import httpx
    api.db.organizations.update_one({"id": "A"}, {"$set": {"plan": "business"}})
    servers = [start_api_process(api), start_api_process(api)]
    try:
        barrier = threading.Barrier(12)
        def submit(i):
            barrier.wait(5)
            r = httpx.post(servers[i % 2][1] + "/api/jobs", headers=api.headers(), json={"problem": SMALL}, timeout=10)
            return r.status_code
        with ThreadPoolExecutor(12) as pool:
            statuses = list(pool.map(submit, range(12)))
        assert statuses.count(201) == 4 and statuses.count(429) == 8
        assert len(api.db.organizations.find_one({"id": "A"})["job_admissions"]) == 4
        for job in store.jobs.find({"state": "QUEUED"}):
            store.cancel("A", job["id"])
        def duplicate(i):
            h = api.headers(); h["Idempotency-Key"] = "two-api-processes"
            r = httpx.post(servers[i % 2][1] + "/api/jobs", headers=h, json={"problem": SMALL}, timeout=10)
            assert r.status_code == 201
            return r.json()["id"]
        with ThreadPoolExecutor(8) as pool:
            ids = list(pool.map(duplicate, range(8)))
        assert len(set(ids)) == 1
        assert len(api.db.organizations.find_one({"id": "A"})["job_admissions"]) == 1
    finally:
        for p, _ in servers:
            stop_worker(p)


@pytest.mark.parametrize("committed", [False, True])
def test_unknown_terminal_write_ack_never_duplicates_or_rewrites_result(store, api, monkeypatch, committed):
    from pymongo.synchronous.collection import Collection
    claim = store.claim(seed(store, api), "worker")
    original = Collection.update_one
    lost = False
    def fail(c, query, update, *args, **kwargs):
        nonlocal lost
        terminal = c.name == "jobs" and isinstance(update, list) and update[0].get("$set", {}).get("state") == "COMPLETED"
        if terminal and not lost:
            lost = True
            if committed:
                original(c, query, update, *args, **kwargs)
            raise AutoReconnect("synthetic terminal acknowledgement loss")
        return original(c, query, update, *args, **kwargs)
    monkeypatch.setattr(Collection, "update_one", fail)
    with pytest.raises(AutoReconnect):
        store.finish(claim, {"status": "UNKNOWN"})
    assert store.jobs.find_one({"id": claim["id"]})["state"] == ("COMPLETED" if committed else "RUNNING")
    assert store.finish(claim, {"status": "UNKNOWN"}) == (not committed)
    before = store.jobs.find_one({"id": claim["id"]})
    assert not store.finish(claim, {"status": "GLOBAL_OPTIMAL"})
    assert store.cancel("A", claim["id"])["state"] == "COMPLETED"
    store.reconcile()
    assert store.jobs.find_one({"id": claim["id"]}) == before
    assert not store.db.organizations.find_one({"id": "A"})["job_admissions"]


@pytest.mark.parametrize("committed", [False, True])
def test_unknown_prepared_submission_ack_retries_without_double_reservation(store, api, monkeypatch, committed):
    from pymongo.synchronous.collection import Collection
    original = Collection.update_one
    lost = False
    def fail(c, *args, **kwargs):
        nonlocal lost
        if c.name == "job_submissions" and not lost:
            lost = True
            if committed:
                original(c, *args, **kwargs)
            raise AutoReconnect("synthetic prepared payload acknowledgement loss")
        return original(c, *args, **kwargs)
    monkeypatch.setattr(Collection, "update_one", fail)
    if committed:
        confirmed = seed(store, api, "retry-pending")
        assert confirmed["state"] == "QUEUED"
    else:
        with pytest.raises(AutoReconnect):
            seed(store, api, "retry-pending")
        assert not api.db.organizations.find_one({"id": "A"})["job_admissions"]
    job = seed(store, api, "retry-pending")
    assert job["state"] == "QUEUED"
    assert len(api.db.organizations.find_one({"id": "A"})["job_admissions"]) == 1
    assert api.db.jobs.count_documents({"id": job["id"]}) == 1


@pytest.mark.parametrize("iteration", range(6))
def test_cancel_recovery_reassignment_race_always_preserves_cancellation(store, api, iteration):
    claim = store.claim(seed(store, api), "old")
    expire(store, claim)
    barrier = threading.Barrier(3)
    def action(which):
        barrier.wait(5)
        if which == "cancel":
            return store.cancel("A", claim["id"])
        if which == "recover":
            return store.recover()
        return store.claim(claim, "new")
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(action, ("cancel", "recover", "claim")))
    newer = results[-1]
    if newer:
        store.acknowledge_cancel(newer)
    store.recover()
    done = store.jobs.find_one({"id": claim["id"]})
    assert done["state"] == "CANCELLED"
    assert not store.finish(claim, {"status": "UNKNOWN"})
    assert not api.db.organizations.find_one({"id": "A"})["job_admissions"]


def test_cancel_between_final_check_and_publication_is_acknowledged_promptly(store, api, monkeypatch, local_worker_runtime):
    import asyncio
    import time
    from worker import Worker
    original = JobStore.finish
    job = seed(store, api)
    def race(s, claim, result, metrics=None):
        s.cancel(claim["org_id"], claim["id"])
        return original(s, claim, result, metrics)
    monkeypatch.setattr(JobStore, "finish", race)
    async def run():
        worker = await asyncio.to_thread(Worker, api.db)
        task = asyncio.create_task(worker.run())
        try:
            until = time.monotonic() + 15
            while time.monotonic() < until:
                current = await asyncio.to_thread(store.jobs.find_one, {"id": job["id"]})
                if current["state"] == "CANCELLED":
                    return current
                await asyncio.sleep(0.05)
            raise AssertionError("Publication-race cancellation was not acknowledged")
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    result = api.client.portal.call(run)
    assert result["cancellation_latency_ms"] < 3000
    assert result.get("result") is None and result["result_status"] == "CANCELLED"


def test_actor_demotion_during_admission_cas_cannot_create_unauthorized_job(store, api, monkeypatch):
    from pymongo.synchronous.collection import Collection
    api.client.get("/api/orgs/current", headers=api.headers("planner"))
    original = Collection.update_one
    raced = False
    def change(c, query, update, *args, **kwargs):
        nonlocal raced
        if c.name == "organizations" and isinstance(query.get("admission_revision"), int) and not raced:
            raced = True
            original(c, {"id": "A"}, {"$set": {"members.$[m].role": "viewer"}, "$inc": {"authorization_revision": 1}},
                     array_filters=[{"m.user_id": "planner"}])
        return original(c, query, update, *args, **kwargs)
    monkeypatch.setattr(Collection, "update_one", change)
    response = api.client.post("/api/jobs", headers=api.headers("planner"), json={"problem": SMALL})
    assert raced and response.status_code == 403
    assert not api.db.organizations.find_one({"id": "A"})["job_admissions"]
    assert not api.db.jobs.count_documents({"state": "QUEUED"})


def test_telemetry_requires_provisioned_admin_and_projects_out_financial_fields(store, api, monkeypatch):
    from test_authorization import CENTS, PRICE
    api.add_user("ops", "A", "viewer")
    api.db.users.update_one({"user_id": "ops"}, {"$set": {"platform_role": "platform_admin"}})
    monkeypatch.setenv("PLATFORM_ADMIN_USER_IDS", "ops")
    monkeypatch.setenv("REQUIRE_ADMIN_MFA", "true")
    api.db.worker_telemetry.insert_one({"id": "synthetic-worker", "queue_depth": 2, "material_cost": CENTS,
        "canonical": {"unit_cost": PRICE}, "active_executions": [{"job_id": "example", "org_id": "A", "generation": 2,
                                                                 "unit_cost": PRICE}]})
    denied = api.client.get("/api/admin/ops", headers=api.headers("owner"))
    assert denied.status_code == 403
    allowed = api.client.get("/api/admin/ops", headers=api.headers("ops", fva=[0, 0]))
    assert allowed.status_code == 200
    no_money(allowed.json())
    assert allowed.json()["workers"][0]["active_executions"] == [{"job_id": "example", "org_id": "A", "generation": 2}]


def test_storage_readiness_failure_prevents_worker_startup(store, api, monkeypatch):
    import server
    started = []
    async def unavailable():
        raise RuntimeError("Synthetic storage readiness failure")
    async def worker():
        started.append(True)
    monkeypatch.setattr(server, "ensure_worker_storage", unavailable)
    monkeypatch.setattr(server, "worker_loop", worker)
    with pytest.raises(RuntimeError, match="Synthetic storage"):
        api.client.portal.call(server.startup)
    assert not started


def test_capacity_reservation_accounts_for_actual_service_overhead():
    from worker_resources import Capacity, MIB
    cap = Capacity(8 * 1024 * MIB, 4 * 1024 * MIB, 4 * 1024 * MIB, 4000, True)
    assert cap.budget_bytes == 4 * 1024 * MIB


def test_scheduler_candidates_never_load_full_confidential_snapshots(store, api):
    job = seed(store, api)
    candidate = store.candidates()[0]
    assert "input" not in candidate and "events" not in candidate and "result" not in candidate
    assert set(candidate["canonical"]) == {"objectives", "constraints"}
    claimed = store.claim(candidate, "worker")
    assert claimed["canonical"] == job["canonical"]


def test_synthetic_resource_measurement_evidence(store, api):
    """Record a real execution; never claim this tiny workload is a universal benchmark."""
    job = seed(store, api)
    p = process(api, "worker", job)
    try:
        assert p.stdout.readline().strip() == "READY"
        done = wait_for(store, job["id"], lambda j: j["state"] == "COMPLETED")
        metrics = done["execution_metrics"]
        assert metrics["worker_rss_bytes"] > 0
        from worker_resources import capacity
        if capacity().current_bytes:
            assert metrics["cgroup_memory_peak_bytes"] > 0
        else:
            assert metrics["cgroup_memory_peak_bytes"] is None
        assert metrics["execution_peak_rss_bytes"] >= metrics["hub_peak_rss_bytes"]
        path = Path(os.environ.get("WORKER_EVIDENCE_PATH", "/tmp/linearopt-task002-worker-measurements.json"))
        evidence = {"workload": "synthetic: one 1000mm stock, two 400mm parts, stock_count objective",
                    "mode": "exact", "requested": ["exact"], "solver_budget_s": 5,
                    "result_status": done["result_status"], "metrics": metrics,
                    "hub_timings": done["result"]["timings"],
                    "bounds": done["result"].get("bounds"),
                    "proof_basis": done["result"].get("proof_basis"),
                    "proof_returned_by_s": done["result"]["timings"]["total_s"] if done["result_status"] == "GLOBAL_OPTIMAL" else None,
                    "solver_cpu_s": sum(a.get("cpu_s") or 0 for a in done["result"].get("attempts", [])),
                    "rss_note": "sampled RSS; child sums may count shared pages; cgroup includes co-resident services"}
        path.write_text(json.dumps(evidence, indent=2) + "\n")
    finally:
        stop_worker(p)


def test_submission_and_cancellation_preserve_nonfinancial_audit_records(store, api):
    response = api.client.post("/api/jobs", json={"problem": SMALL, "mode": "exact", "solvers": ["exact"], "time_limit_s": 5},
                               headers={**api.headers("owner"), "Idempotency-Key": "audit-receipt"})
    assert response.status_code == 201
    jid = response.json()["id"]
    cancelled = api.client.post(f"/api/jobs/{jid}/cancel", headers=api.headers("owner"))
    assert cancelled.status_code == 200 and cancelled.json()["state"] == "CANCELLED"
    events = list(api.db.audit_events.find({"resource_id": jid}, {"_id": 0}))
    assert {e["action"] for e in events} == {"job.submit", "job.cancel"}
    assert all(e["org_id"] == "A" and e["user_id"] == "owner" for e in events)
    assert [e["detail"] for e in events if e["action"] == "job.submit"] == [{"mode": "exact"}]
    no_money(events)


def test_reaper_retires_dead_root_but_preserves_paused_live_owners_result_files(store, api):
    import tempfile
    from worker_resources import Capacity, MIB, ResourcePool
    key = str(uuid.uuid4())
    pool = ResourcePool(api.db, identifier="retirement-test")
    assert pool.reserve(key, {"memory_bytes": 100 * MIB, "cpu_units": 1000}, Capacity(8*1024*MIB, 0, 8*1024*MIB, 4000, True))
    with tempfile.TemporaryDirectory(prefix="linearopt-execution-" + key + "-") as directory:
        private = Path(directory) / "result.json"
        private.write_text('{"synthetic":true}')
        api.db.worker_resources.update_one({"id": "retirement-test"}, {"$set": {
            f"entries.{key}.root_pid": 99999999, f"entries.{key}.root_start": 1}})
        pool.reap()
        entry = api.db.worker_resources.find_one({"id": "retirement-test"})["entries"][key]
        assert entry["retired"] and entry["memory_bytes"] == entry["cpu_units"] == 0
        assert not pool.reserve(key, {"memory_bytes": 100 * MIB, "cpu_units": 1000})
        assert private.exists()
        assert pool.release(key)


def test_resource_reservation_fences_retries_namespaces_and_root_replacement(store, api, monkeypatch):
    import containment
    from worker_resources import Capacity, MIB, ResourcePool

    resource = "reservation-owner-test"
    key = str(uuid.uuid4())
    cap = Capacity(8 * 1024 * MIB, 0, 8 * 1024 * MIB, 4000, True)
    budget = {"memory_bytes": 100 * MIB, "cpu_units": 1000}
    owner = ResourcePool(api.db, identifier=resource)
    other = ResourcePool(api.db, identifier=resource)
    other.namespace += 1
    assert owner.reserve(key, budget, cap)
    assert owner.reserve(key, budget, cap)
    assert not owner.reserve(key, {**budget, "cpu_units": 999}, cap)
    assert not other.reserve(key, budget, cap)
    assert not other.register(key, os.getpid())
    assert not other.bind_containment(key, {"inode": 7})
    assert not other.release(key)
    assert other.reap() == 0
    assert owner.summary() == {"reserved_memory_bytes": 100 * MIB, "reserved_cpu_units": 1000}
    assert owner.bind_containment(key, {"inode": 7})
    assert not owner.bind_containment(key, {"inode": 8})
    assert not owner.register(key, os.getpid(), {"inode": 8})
    assert owner.register(key, os.getpid(), {"inode": 7})
    assert owner.register(key, os.getpid(), {"inode": 7})
    assert not owner.register(key, os.getppid(), {"inode": 7})
    assert not owner.reserve(key, budget, cap)
    stale = api.db.worker_resources.find_one({"id": resource})["entries"][key]
    api.db.worker_resources.update_one({"id": resource}, {"$set": {f"entries.{key}.root_start": stale["root_start"] + 1}})
    monkeypatch.setattr(containment, "reap", lambda *_: True)
    assert not owner._release(key, stale)
    assert owner.summary()["reserved_memory_bytes"] == 100 * MIB
    assert owner.release(key)
    assert owner.release(key)
    assert owner.summary() == {"reserved_memory_bytes": 0, "reserved_cpu_units": 0}


def test_dead_owner_reaper_removes_only_its_private_temporary_execution_directory(store, api):
    import tempfile
    from worker_resources import Capacity, MIB, ResourcePool
    key = str(uuid.uuid4())
    pool = ResourcePool(api.db, identifier="dead-owner-test")
    assert pool.reserve(key, {"memory_bytes":100*MIB, "cpu_units":1000}, Capacity(8*1024*MIB, 0, 8*1024*MIB, 4000, True))
    directory = Path(tempfile.mkdtemp(prefix="linearopt-execution-" + key + "-"))
    (directory / "input.json").write_text('{"synthetic":true}')
    api.db.worker_resources.update_one({"id": "dead-owner-test"}, {"$set": {
        f"entries.{key}.owner_pid": 99999999, f"entries.{key}.owner_start": 1}})
    assert pool.reap() == 1
    assert not directory.exists()


def test_queued_cancel_is_idempotent_and_prevents_claim(store, api):
    job = seed(store, api)
    assert store.cancel("A", job["id"])["state"] == "CANCELLED"
    before = store.jobs.find_one({"id": job["id"]})
    assert store.cancel("A", job["id"])["state"] == "CANCELLED"
    assert not store.claim(job, "worker")
    assert store.jobs.find_one({"id": job["id"]}) == before
    assert before["attempt"] == 0 and not api.db.organizations.find_one({"id": "A"})["job_admissions"]


@pytest.mark.parametrize("state", ["QUEUED", "RUNNING", "VERIFYING", "VALIDATING"])
def test_additive_legacy_migration_preserves_snapshots_and_terminal_history(store, api, state):
    legacy = {"id": "legacy-active", "org_id": "A", "state": state, "created_at": "2026-11-07T00:00:00Z",
              "queued_at": "2026-11-07T00:00:00Z", "attempt": 0, "time_limit_s": 5, "mode": "exact", "solvers": ["exact"],
              "canonical": canonicalize(ProblemIn(**SMALL)), "input": deepcopy(SMALL), "worker_id": "legacy-worker",
              "lease_until": "2099-01-01T00:00:00+00:00"}
    api.db.jobs.insert_one(deepcopy(legacy))
    terminal = api.db.jobs.find_one({"id": "job-A"})
    store.reconcile()
    changed = store.jobs.find_one({"id": "legacy-active"})
    assert changed["input"] == legacy["input"] and changed["canonical"] == legacy["canonical"]
    assert changed["execution_generation"] == 0 and changed["worker_protocol"] == 2
    assert changed["state"] == ("QUEUED" if state == "VALIDATING" else state)
    assert api.db.jobs.find_one({"id": "job-A"}) == terminal
    if state in ACTIVE:
        assert store.recover()["recovered"] == 1
    current = store.jobs.find_one({"id": "legacy-active"})
    assert store.claim(current, "new-worker")["execution_generation"] == 1


def test_legacy_validating_without_usable_snapshot_fails_and_releases_slot(store, api):
    api.db.jobs.insert_one({"id": "legacy-invalid", "org_id": "A", "state": "VALIDATING", "time_limit_s": 5})
    store.reconcile()
    job = store.jobs.find_one({"id": "legacy-invalid"})
    assert job["state"] == "FAILED" and job["failure_code"] == "legacy_validation_snapshot_invalid"
    assert not api.db.organizations.find_one({"id": "A"})["job_admissions"]


def test_already_exhausted_queued_attempt_cannot_hold_admission_forever(store, api):
    job = seed(store, api)
    store.jobs.update_one({"id": job["id"]}, {"$set": {"attempt": 2}})
    assert store.recover()["retry_exhausted"] == 1
    assert store.jobs.find_one({"id": job["id"]})["state"] == "FAILED"
    assert not api.db.organizations.find_one({"id": "A"})["job_admissions"]


@pytest.mark.parametrize("hidden_price", ["0", "9876543.21"])
def test_pending_idempotency_cannot_probe_hidden_price_or_reauthorize_financial_input(store, api, hidden_price):
    key = "pending-financial"
    jid = submission_id("A", key)
    physical = deepcopy(SMALL)
    physical["stocks"][0]["unit_cost"] = hidden_price
    private = {"id": jid, "org_id": "A", "state": "QUEUED", "attempt": 0, "created_by": "owner",
               "mode": "exact", "solvers": ["exact"], "time_limit_s": 5, "queued_at": "2026-11-07T00:00:00Z",
               "created_at": "2026-11-07T00:00:00Z", "idempotency_key": key, "financial_input": True,
               "input": physical, "canonical": canonicalize(ProblemIn(**physical)), "events": []}
    from job_store import request_fingerprint
    stored_body = jobs.JobIn(problem=physical, solvers=["exact"], time_limit_s=5)
    store.prepare(private, request_fingerprint(stored_body))
    h = api.headers("planner"); h["Idempotency-Key"] = key
    denied = api.client.post("/api/jobs", headers=h, json={"problem": SMALL})
    assert denied.status_code == 403
    no_money(denied.json())
    assert not api.db.organizations.find_one({"id": "A"})["job_admissions"]
    h = api.headers("owner"); h["Idempotency-Key"] = key
    conflict = api.client.post("/api/jobs", headers=h, json={"problem": SMALL})
    assert conflict.status_code == 409
    admitted = api.client.post("/api/jobs", headers=h, json={"problem": physical, "solvers":["exact"], "time_limit_s":5})
    assert admitted.status_code == 201
    assert api.db.jobs.find_one({"id": jid})["canonical"] == private["canonical"]


def test_api_submission_returns_materialized_terminal_job_after_fast_release(store, api, monkeypatch):
    original = store.materialize
    def completed_elsewhere(org_id, jid):
        doc = original(org_id, jid)
        if doc["state"] == "QUEUED":
            claim = store.claim(doc, "fast-other-worker")
            assert store.finish(claim, {"status": "UNKNOWN"})
        return original(org_id, jid)
    monkeypatch.setattr(store, "materialize", completed_elsewhere)
    result = seed(store, api)
    assert result["state"] == "COMPLETED" and result["result_status"] == "UNKNOWN"
    assert not api.db.organizations.find_one({"id": "A"})["job_admissions"]


def test_worker_operator_preflight_is_read_only_and_apply_is_resumable(store, api):
    from test_data_integrity import run_operator
    api.db.jobs.insert_one({"id": "legacy-queued", "org_id": "A", "state": "QUEUED", "attempt": 0,
                            "input": SMALL, "canonical": canonicalize(ProblemIn(**SMALL)), "mode": "exact",
                            "solvers": ["exact"], "time_limit_s": 5, "queued_at": "2026-11-07T00:00:00Z"})
    before_jobs = list(api.db.jobs.find({}).sort("id", 1))
    before_orgs = list(api.db.organizations.find({}).sort("id", 1))
    dry = run_operator(api, "recover_worker_jobs.py")
    assert dry.returncode == 0 and json.loads(dry.stdout)["legacy_active_jobs"] == 1
    assert list(api.db.jobs.find({}).sort("id", 1)) == before_jobs
    assert list(api.db.organizations.find({}).sort("id", 1)) == before_orgs
    applied = run_operator(api, "recover_worker_jobs.py", "--apply")
    assert applied.returncode == 0
    snapshot = list(api.db.jobs.find({}).sort("id", 1))
    again = run_operator(api, "recover_worker_jobs.py", "--apply")
    assert again.returncode == 0
    assert list(api.db.jobs.find({}).sort("id", 1)) == snapshot
    assert json.loads(again.stdout.splitlines()[-1])["legacy_active_jobs"] == 0


def test_budget_accounts_for_all_possible_adaptive_solver_children():
    from worker_resources import MIB, execution_budget
    budget = execution_budget({"canonical": canonicalize(ProblemIn(**SMALL)), "mode": "adaptive", "solvers": ["exact"]})
    assert budget["solver_processes"] == 4
    assert budget["memory_bytes"] == (768 + 1024 + 1536 + 1024 + 512 + 512) * MIB
    assert budget["cpu_units"] == 4000


def test_smaller_worker_defers_without_failing_cluster_job_or_starting_solver(store, api, monkeypatch, local_worker_runtime):
    import asyncio
    import worker as module
    from worker_resources import Capacity, MIB
    job = seed(store, api)
    monkeypatch.setattr(module, "capacity", lambda: Capacity(1024*MIB, 0, 1024*MIB, 1000, True))
    async def run():
        worker = await asyncio.to_thread(module.Worker, api.db)
        await worker.tick()
        assert not worker.tasks
    api.client.portal.call(run)
    doc = store.jobs.find_one({"id": job["id"]})
    assert doc["state"] == "QUEUED" and doc["attempt"] == 0
    assert job["id"] in api.db.organizations.find_one({"id": "A"})["job_admissions"]
    assert store.cancel("A", job["id"])["state"] == "CANCELLED"
    assert not api.db.organizations.find_one({"id": "A"})["job_admissions"]


def test_scheduler_prioritizes_a_less_busy_tenant_without_reading_private_inputs(store, api):
    active = store.claim(seed(store, api), "tenant-A-worker")
    queued_a = seed(store, api)
    queued_b = seed(store, api, org="B")
    candidates = store.candidates()
    assert candidates[0]["id"] == queued_b["id"]
    assert "input" not in candidates[0] and "stocks" not in candidates[0]["canonical"]
    assert store.finish(active, {"status": "UNKNOWN"})


def test_scheduler_balances_tenant_batches_before_reoffering_slots(store, api):
    api.db.organizations.update_many({"id": {"$in": ["A", "B"]}}, {"$set": {"plan": "enterprise"}})
    older_a = seed(store, api, org="A", priority=10, queued_at="2026-11-07T00:00:00Z")
    next_a = seed(store, api, org="A", priority=10, queued_at="2026-11-07T00:01:00Z")
    last_a = seed(store, api, org="A", priority=10, queued_at="2026-11-07T00:02:00Z")
    first_b = seed(store, api, org="B", priority=1, queued_at="2026-11-07T00:03:00Z")
    next_b = seed(store, api, org="B", priority=1, queued_at="2026-11-07T00:04:00Z")

    assert [job["id"] for job in store.candidates()] == [
        older_a["id"], first_b["id"], next_a["id"], next_b["id"], last_a["id"],
    ]
    assert store.claim(older_a, "tenant-A-worker")
    assert store.candidates()[0]["id"] == first_b["id"]


def test_repeated_cross_tenant_claim_races_keep_fencing_and_release_slots(store, api):
    api.db.organizations.update_many({"id": {"$in": ["A", "B"]}}, {"$set": {"plan": "personal"}})
    with ThreadPoolExecutor(2) as pool:
        for attempt in range(100):
            tenant = ("A", "B")[attempt % 2]
            job = seed(store, api, org=tenant)
            barrier = threading.Barrier(2)

            def claim(worker_index):
                barrier.wait(5)
                return store.claim(job, f"race-worker-{worker_index}")

            winner, = (candidate for candidate in pool.map(claim, range(2)) if candidate)
            assert winner["org_id"] == tenant and winner["execution_generation"] == 1
            assert store.finish(winner, {"status": "UNKNOWN"})
            assert not store.release(tenant, job["id"])
            assert not store.finish(winner, {"status": "GLOBAL_OPTIMAL"})
            assert job["id"] not in api.db.organizations.find_one({"id": tenant})["job_admissions"]


def test_queue_retention_uses_server_timestamp_and_preserves_terminal_history(store, api):
    job = seed(store, api)
    store.jobs.update_one({"id": job["id"]}, [{"$set": {
        "queued_at": "2099-01-01T00:00:00Z",
        "queued_at_server": {"$dateSubtract": {"startDate": "$$NOW", "unit": "hour", "amount": 25}}}}])
    store.recover()
    expired = store.jobs.find_one({"id": job["id"]})
    assert expired["state"] == "EXPIRED" and expired["result_status"] == "UNKNOWN"
    assert store.cancel("A", job["id"])["state"] == "EXPIRED"
    store.recover()
    assert store.jobs.find_one({"id": job["id"]}) == expired
    assert not api.db.organizations.find_one({"id": "A"})["job_admissions"]


def test_unknown_heartbeat_ack_stops_before_launch_and_requeues_safely(store, api, monkeypatch, local_worker_runtime):
    import asyncio
    from worker import Worker
    from worker_resources import execution_budget
    claim = store.claim(seed(store, api), "worker")
    original = JobStore.heartbeat
    def lost(s, current):
        assert original(s, current)
        raise AutoReconnect("synthetic heartbeat acknowledgement loss")
    monkeypatch.setattr(JobStore, "heartbeat", lost)
    launched = []
    def forbidden(*args, **kwargs):
        launched.append(True)
        raise AssertionError("Unchecked heartbeat must never launch computation")
    async def run():
        w = await asyncio.to_thread(Worker, api.db, execution_factory=forbidden)
        w.metrics["running"] = 1
        await w.supervise(claim, execution_budget(claim))
    api.client.portal.call(run)
    doc = store.jobs.find_one({"id": claim["id"]})
    assert not launched and doc["state"] == "QUEUED"
    assert doc["attempt"] == 1 and doc["failure_code"] == "database_unavailable"


def test_expired_current_execution_can_resolve_user_cancel_but_never_a_replacement(store, api):
    claim = store.claim(seed(store, api), "worker")
    store.cancel("A", claim["id"])
    expire(store, claim)
    assert store.acknowledge_cancel(claim)
    assert store.jobs.find_one({"id": claim["id"]})["state"] == "CANCELLED"
    other = store.claim(seed(store, api), "old")
    expire(store, other)
    store.recover()
    newer = store.claim(store.jobs.find_one({"id": other["id"]}), "new")
    store.cancel("A", other["id"])
    assert not store.acknowledge_cancel(other)
    assert store.acknowledge_cancel(newer)


def test_expired_infrastructure_outcome_is_conditional_recovery_not_result_authority(store, api):
    claim = store.claim(seed(store, api), "worker")
    expire(store, claim)
    assert not store.finish(claim, {"status": "UNKNOWN"})
    assert store.fail(claim, "execution_timeout")
    done = store.jobs.find_one({"id": claim["id"]})
    assert done["state"] == "FAILED" and done["failure_code"] == "execution_timeout"
    assert not store.finish(claim, {"status": "GLOBAL_OPTIMAL"})


def _wait_marked(execution_id, timeout=3.0):
    from worker_resources import marked_processes
    deadline = time.monotonic() + timeout
    while not marked_processes(execution_id) and time.monotonic() < deadline:
        time.sleep(0.01)
    found = marked_processes(execution_id)
    assert found
    return found


def test_transient_proc_identity_error_does_not_abort_owned_process_cleanup(store, api, monkeypatch):
    from worker_resources import terminate_execution
    key = str(uuid.uuid4())
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                         env={"PATH": os.environ.get("PATH", ""), "LINEAROPT_EXECUTION_ID": key})
    try:
        _wait_marked(key)
        original_open = os.pidfd_open
        original_read = Path.read_bytes
        injected = {"armed": False, "done": False}

        def opened(pid, *args):
            fd = original_open(pid, *args)
            if pid == p.pid and not injected["done"]:
                injected["armed"] = True
            return fd

        def unreadable(path):
            if str(path) == f"/proc/{p.pid}/environ" and injected["armed"] and not injected["done"]:
                injected["done"] = True
                raise PermissionError("synthetic exec/exit identity-read race")
            return original_read(path)

        monkeypatch.setattr(os, "pidfd_open", opened)
        monkeypatch.setattr(Path, "read_bytes", unreadable)
        result = terminate_execution(key)
        assert injected["done"] and result["orphans_remaining"] == 0
        assert p.wait(timeout=3) < 0
    finally:
        if p.poll() is None:
            p.kill()
        p.wait(timeout=3)


def test_exec_startup_window_empty_environ_does_not_orphan_process(monkeypatch):
    from worker_resources import marked_processes, terminate_execution
    for pass_root in (True, False):
        key = str(uuid.uuid4())
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                             env={"PATH": os.environ.get("PATH", ""), "LINEAROPT_EXECUTION_ID": key})
        try:
            _wait_marked(key)
            original_read = Path.read_bytes
            state = {"empty_reads": 0}

            def delayed_environ(path):
                if str(path) == f"/proc/{p.pid}/environ" and state["empty_reads"] < 4:
                    state["empty_reads"] += 1
                    return b""
                return original_read(path)

            with monkeypatch.context() as mp:
                mp.setattr(Path, "read_bytes", delayed_environ)
                result = terminate_execution(key, root_pid=p.pid if pass_root else None)
            assert state["empty_reads"] == 4
            assert result["orphans_remaining"] == 0
            assert not marked_processes(key)
            assert p.wait(timeout=3) < 0
        finally:
            if p.poll() is None:
                p.kill()
            p.wait(timeout=3)


def test_transient_proc_identity_error_retries_during_sigkill(monkeypatch):
    from worker_resources import terminate_execution
    key = str(uuid.uuid4())
    p = subprocess.Popen(
        [sys.executable, "-c", "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print('READY', flush=True); time.sleep(30)"],
        stdout=subprocess.PIPE,
        text=True,
        env={"PATH": os.environ.get("PATH", ""), "LINEAROPT_EXECUTION_ID": key},
    )
    try:
        assert p.stdout.readline().strip() == "READY"
        _wait_marked(key)
        original_open = os.pidfd_open
        original_read = Path.read_bytes
        original_send = signal.pidfd_send_signal
        state = {"sigterm_sent": False, "armed_sigkill": False, "injected_sigkill": False}

        def opened(pid, *args):
            fd = original_open(pid, *args)
            if pid == p.pid and state["sigterm_sent"] and not state["injected_sigkill"]:
                state["armed_sigkill"] = True
            return fd

        def tracked_send(fd, sig, *args):
            if sig == signal.SIGTERM:
                state["sigterm_sent"] = True
            return original_send(fd, sig, *args)

        def flaky_kill_verify(path):
            if str(path) == f"/proc/{p.pid}/environ" and state["armed_sigkill"] and not state["injected_sigkill"]:
                state["injected_sigkill"] = True
                raise PermissionError("synthetic sigkill identity-read race")
            return original_read(path)

        monkeypatch.setattr(os, "pidfd_open", opened)
        monkeypatch.setattr(signal, "pidfd_send_signal", tracked_send)
        monkeypatch.setattr(Path, "read_bytes", flaky_kill_verify)
        result = terminate_execution(key, grace=0.05)
        assert state["sigterm_sent"] and state["injected_sigkill"]
        assert result["orphans_remaining"] == 0
        assert p.wait(timeout=3) == -signal.SIGKILL
    finally:
        if p.poll() is None:
            p.kill()
        p.wait(timeout=3)


def test_nested_process_cgroup_and_ancestor_limits_are_used(tmp_path):
    from worker_resources import capacity, process_cgroup
    root = tmp_path / "cgroup"
    leaf = root / "service" / "worker"
    leaf.mkdir(parents=True)
    membership = tmp_path / "membership"
    membership.write_text("0::/service/worker\n")
    assert process_cgroup(root, membership) == leaf
    for directory in [root, leaf.parent, leaf]:
        (directory / "cgroup.controllers").write_text("cpu memory")
    (root / "memory.max").write_text(str(8*1024**3))
    (root / "memory.current").write_text(str(2*1024**3))
    (root / "cpu.max").write_text("200000 100000")
    (leaf / "memory.max").write_text(str(4*1024**3))
    (leaf / "memory.current").write_text(str(1024**3))
    (leaf / "cpu.max").write_text("max 100000")
    info = tmp_path / "meminfo"
    info.write_text("MemTotal: 33554432 kB\nMemAvailable: 16777216 kB\n")
    measured = capacity(leaf, info, affinity=16)
    assert measured.memory_bytes == 4*1024**3
    assert measured.available_bytes == 3*1024**3
    assert measured.cpu_units == 2000


def test_cpu_ceiling_recovers_after_transient_memory_pressure(monkeypatch):
    import worker
    from worker_resources import Capacity, MIB
    monkeypatch.setattr(worker, "capacity", lambda: Capacity(8*1024*MIB, 8*1024*MIB, 0, 2000, True))
    assert worker._job_slots() == 2  # Live reservation still refuses all allocations under that pressure.


def test_slow_resource_sampling_does_not_starve_heartbeat_or_trigger_false_watchdog_kill(store, api, tmp_path, local_worker_runtime):
    import asyncio
    import time
    from execution_process import Execution
    import telemetry
    from worker import Worker
    from worker_resources import capacity, execution_budget

    gate = tmp_path / "slow-sample-gate"
    job = seed(store, api, time_limit_s=10,
               inject_failures={"test_action": "gate", "test_gate": str(gate), "test_stage": "RUNNING"})
    calls = 0

    class SlowSampleExecution(Execution):
        def sample(self):
            nonlocal calls
            calls += 1
            if calls == 1:
                time.sleep(2.1)  # Exceeds watchdog_s=1.5s while lease_ms=3000 remains valid.
            return super().sample()

    factory = lambda claim, **kw: SlowSampleExecution(claim, child_module="tests.worker_test_child", **kw)

    async def run():
        w = await asyncio.to_thread(Worker, api.db, worker_id="slow-sample-worker", lease_ms=3000, execution_factory=factory)
        claim = await asyncio.to_thread(w.store.claim, job, w.worker_id)
        budget = execution_budget(claim)
        assert await asyncio.to_thread(w.pool.reserve, claim["execution_id"], budget, capacity())
        w.metrics["running"] = 1
        lags = []

        async def probe():
            while True:
                t0 = time.monotonic()
                await asyncio.sleep(0.05)
                lags.append(time.monotonic() - t0 - 0.05)

        async def open_gate():
            await asyncio.sleep(2.4)
            gate.touch()

        pt = asyncio.create_task(probe())
        gt = asyncio.create_task(open_gate())
        before = dict(telemetry.worker_signals()["events"])
        try:
            await w.supervise(claim, budget)
        finally:
            pt.cancel()
            gt.cancel()
            await asyncio.gather(pt, gt, return_exceptions=True)
        after = telemetry.worker_signals()["events"]
        return w, before, after, max(lags, default=0.0)

    w, before, after, max_lag = api.client.portal.call(run)
    doc = store.jobs.find_one({"id": job["id"]})
    assert doc["state"] == "COMPLETED" and doc.get("failure_code") is None
    assert doc["result_status"] == "UNKNOWN"
    assert max_lag < 0.25
    assert after.get("worker_crash", 0) == before.get("worker_crash", 0)
    assert w.metrics["lease_renewal_failure"] == 0


def test_suspended_worker_watchdog_exit_after_lease_expiry_is_classified_as_ownership_lost_not_crash(store, api, local_worker_runtime):
    import asyncio
    import time
    from execution_process import Execution
    import telemetry
    from worker import Worker
    from worker_resources import capacity, execution_budget

    job = seed(store, api, time_limit_s=10, inject_failures={"test_stage": "RUNNING"})
    calls = 0

    class ExpiredChildExitExecution(Execution):
        def sample(self):
            nonlocal calls
            calls += 1
            if calls == 1:
                time.sleep(0.15)  # Allow initial child stage event to emit and drain before expiry.
                return super().sample()
            if calls == 2:
                self.process.kill()
                self.process.wait(timeout=2)
                expire(store, {"org_id": job["org_id"], "id": job["id"]})
            return super().sample()

    factory = lambda claim, **kw: ExpiredChildExitExecution(claim, child_module="tests.worker_test_child", **kw)

    async def run():
        w = await asyncio.to_thread(Worker, api.db, worker_id="stale-exit-worker", lease_ms=3000,
                                    sample_interval=0.1, execution_factory=factory)
        claim = await asyncio.to_thread(w.store.claim, job, w.worker_id)
        budget = execution_budget(claim)
        assert await asyncio.to_thread(w.pool.reserve, claim["execution_id"], budget, capacity())
        w.metrics["running"] = 1
        before = dict(telemetry.worker_signals()["events"])
        await w.supervise(claim, budget)
        after = telemetry.worker_signals()["events"]
        return w, before, after

    _, before, after = api.client.portal.call(run)
    doc = store.jobs.find_one({"id": job["id"]})
    assert doc["state"] == "RUNNING" and doc.get("failure_code") is None
    assert after.get("worker_crash", 0) == before.get("worker_crash", 0)
    assert after.get("lease_lost", 0) == before.get("lease_lost", 0) + 1
    assert store.recover()["recovered"] == 1
    assert store.jobs.find_one({"id": job["id"]})["state"] == "QUEUED"
    assert store.cancel("A", job["id"])["state"] == "CANCELLED"


def test_user_cancellation_does_not_record_false_fence_rejection_or_lease_loss(store, api, local_worker_runtime):
    import asyncio
    from execution_process import Execution
    import telemetry
    from worker import Worker
    from worker_resources import capacity, execution_budget

    job = seed(store, api, time_limit_s=10, inject_failures={"test_stage": "RUNNING"})
    factory = lambda claim, **kw: Execution(claim, child_module="tests.worker_test_child", **kw)

    async def run():
        w = await asyncio.to_thread(Worker, api.db, worker_id="cancel-worker", lease_ms=3000, execution_factory=factory)
        claim = await asyncio.to_thread(w.store.claim, job, w.worker_id)
        budget = execution_budget(claim)
        assert await asyncio.to_thread(w.pool.reserve, claim["execution_id"], budget, capacity())
        w.metrics["running"] = 1

        async def cancel_later():
            await asyncio.sleep(0.3)
            await asyncio.to_thread(store.cancel, "A", job["id"])

        before = dict(telemetry.worker_signals()["events"])
        ct = asyncio.create_task(cancel_later())
        await w.supervise(claim, budget)
        await ct
        after = telemetry.worker_signals()["events"]
        return w, before, after

    w, before, after = api.client.portal.call(run)
    assert store.jobs.find_one({"id": job["id"]})["state"] == "CANCELLED"
    assert w.metrics["lease_renewal_failure"] == 0
    assert after.get("fence_rejected", 0) == before.get("fence_rejected", 0)
    assert after.get("lease_lost", 0) == before.get("lease_lost", 0)


def test_unrelated_empty_environ_process_does_not_stall_or_receive_signal():
    from worker_resources import process_info, terminate_execution
    unrelated = subprocess.Popen(
        [sys.executable, "-c", "import time; print('READY', flush=True); time.sleep(30)"],
        stdout=subprocess.PIPE,
        text=True,
        env={},
        start_new_session=True,
    )
    try:
        assert unrelated.stdout.readline().strip() == "READY"
        assert Path(f"/proc/{unrelated.pid}/environ").read_bytes() == b""

        key_done = str(uuid.uuid4())
        finished = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(0.05)"],
            env={"PATH": os.environ.get("PATH", ""), "LINEAROPT_EXECUTION_ID": key_done},
            start_new_session=True,
        )
        finfo = process_info(finished.pid)
        assert finished.wait(timeout=3) == 0
        res_done = terminate_execution(
            key_done,
            root_pid=finished.pid,
            root_start=finfo["start"] if finfo else None,
            grace=1.0,
        )
        assert res_done["orphans_remaining"] == 0
        assert res_done["cleanup_s"] < 0.15
        assert unrelated.poll() is None

        key_active = str(uuid.uuid4())
        active = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            env={"PATH": os.environ.get("PATH", ""), "LINEAROPT_EXECUTION_ID": key_active},
            start_new_session=True,
        )
        try:
            _wait_marked(key_active)
            ainfo = process_info(active.pid)
            res_active = terminate_execution(
                key_active,
                root_pid=active.pid,
                root_start=ainfo["start"] if ainfo else None,
                grace=1.0,
            )
            assert res_active["orphans_remaining"] == 0
            assert active.wait(timeout=3) < 0
            assert unrelated.poll() is None
        finally:
            if active.poll() is None:
                active.kill()
                active.wait(timeout=3)

        res_noroot = terminate_execution(str(uuid.uuid4()), grace=1.0)
        assert res_noroot["orphans_remaining"] == 0
        assert res_noroot["cleanup_s"] < 0.25
        assert unrelated.poll() is None
    finally:
        if unrelated.poll() is None:
            unrelated.kill()
        unrelated.wait(timeout=3)


def test_exec_startup_delay_beyond_250ms_does_not_escape_cleanup(monkeypatch):
    from worker_resources import marked_processes, process_info, terminate_execution
    key = str(uuid.uuid4())
    p = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        env={"PATH": os.environ.get("PATH", ""), "LINEAROPT_EXECUTION_ID": key},
        start_new_session=True,
    )
    try:
        _wait_marked(key)
        pinfo = process_info(p.pid)
        assert pinfo is not None
        original_read = Path.read_bytes
        delay_until = time.monotonic() + 0.35

        def slow_environ(path):
            if str(path) == f"/proc/{p.pid}/environ" and time.monotonic() < delay_until:
                return b""
            return original_read(path)

        with monkeypatch.context() as mp:
            mp.setattr(Path, "read_bytes", slow_environ)
            result = terminate_execution(key, root_pid=p.pid, root_start=pinfo["start"], grace=1.0)
        assert result["orphans_remaining"] == 0
        assert result["cleanup_s"] >= 0.30
        assert not marked_processes(key)
        assert p.wait(timeout=3) < 0
    finally:
        if p.poll() is None:
            p.kill()
        p.wait(timeout=3)


def test_repeated_proc_environ_error_never_reports_false_zero_orphans(monkeypatch):
    from worker_resources import marked_processes, terminate_execution
    key = str(uuid.uuid4())
    p = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        env={"PATH": os.environ.get("PATH", ""), "LINEAROPT_EXECUTION_ID": key},
    )
    try:
        _wait_marked(key)
        original_open = os.pidfd_open
        original_read = Path.read_bytes
        transient = {"armed": False, "errors": 0}

        def opened_transient(pid, *args):
            fd = original_open(pid, *args)
            if pid == p.pid and not transient["armed"]:
                transient["armed"] = True
            return fd

        def unreadable_transient(path):
            if str(path) == f"/proc/{p.pid}/environ" and transient["armed"] and transient["errors"] < 4:
                transient["errors"] += 1
                raise PermissionError("synthetic multi-tick environ read error")
            return original_read(path)

        with monkeypatch.context() as mp:
            mp.setattr(os, "pidfd_open", opened_transient)
            mp.setattr(Path, "read_bytes", unreadable_transient)
            result = terminate_execution(key, grace=0.5)
        assert transient["errors"] == 4
        assert result["orphans_remaining"] == 0
        assert not marked_processes(key)
        assert p.wait(timeout=3) < 0
    finally:
        if p.poll() is None:
            p.kill()
        p.wait(timeout=3)

    key2 = str(uuid.uuid4())
    p2 = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        env={"PATH": os.environ.get("PATH", ""), "LINEAROPT_EXECUTION_ID": key2},
    )
    try:
        _wait_marked(key2)
        original_open = os.pidfd_open
        original_read = Path.read_bytes
        armed = {"fail": False}

        def opened_persistent(pid, *args):
            fd = original_open(pid, *args)
            if pid == p2.pid:
                armed["fail"] = True
            return fd

        def unreadable_persistent(path):
            if str(path) == f"/proc/{p2.pid}/environ" and armed["fail"]:
                raise PermissionError("synthetic persistent environ read error")
            return original_read(path)

        with monkeypatch.context() as mp:
            mp.setattr(os, "pidfd_open", opened_persistent)
            mp.setattr(Path, "read_bytes", unreadable_persistent)
            result2 = terminate_execution(key2, grace=0.05)
        assert result2["orphans_remaining"] == 1
        assert p2.poll() is None
    finally:
        if p2.poll() is None:
            p2.kill()
        p2.wait(timeout=3)
