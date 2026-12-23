"""Negative policy and kernel-receipt tests. Positive evidence requires the Linux gate."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from uuid import uuid4

import pytest

from test_authorization import api, mongo_store
from test_worker_reliability import seed, store
import containment
from worker import Worker


@pytest.fixture
def unconfigured(monkeypatch):
    for key in ("LINEAROPT_EXECUTION_MODE", "LINEAROPT_CGROUP_ROOT", "LINEAROPT_JOB_MEMORY_MB",
                "LINEAROPT_MANAGED_ROLE", "CLERK_PUBLISHABLE_KEY", "CLERK_SECRET_KEY"):
        monkeypatch.delenv(key, raising=False)


@pytest.mark.parametrize("mode", [None, "auto", "cgroup", "supervised"])
def test_service_refuses_undelegated_start_before_database_access(mode):
    env = {"PATH": os.environ["PATH"], "OPENBLAS_NUM_THREADS": "1"}
    if mode:
        env["LINEAROPT_EXECUTION_MODE"] = mode
    child = subprocess.run([sys.executable, "-m", "worker"], cwd=Path(__file__).resolve().parents[1],
                           env=env, capture_output=True, timeout=10)
    assert child.returncode != 0
    assert b"Hard job isolation is unavailable" in child.stderr
    assert b"MONGO_URL" not in child.stderr


@pytest.mark.parametrize(("key", "value"), [
    ("LINEAROPT_MANAGED_ROLE", "worker"), ("LINEAROPT_CGROUP_ROOT", ""),
    ("LINEAROPT_JOB_MEMORY_MB", "384"), ("CLERK_PUBLISHABLE_KEY", "pk_" + "live_fixture"),
    ("CLERK_SECRET_KEY", "sk_" + "live_fixture"),
])
def test_configured_isolation_cannot_be_downgraded(key, value, unconfigured, monkeypatch):
    monkeypatch.setenv(key, value)
    assert containment.required() and containment.required(worker=True)
    monkeypatch.setenv("LINEAROPT_EXECUTION_MODE", "supervised")
    with pytest.raises(containment.IsolationUnavailable, match="invalid_isolation_policy"):
        containment.required(worker=True)
    assert not containment.service_ready()


def test_unconfigured_queue_worker_never_launches_or_consumes_attempt(unconfigured, api, store, monkeypatch):
    job = seed(store, api)
    worker = Worker(api.db, execution_factory=lambda *a, **kw: pytest.fail("uncontained launch"))
    assert worker.hard_required and not worker.isolation_verified
    assert asyncio.run(worker.run_attempt(str(uuid4()))) == 2
    monkeypatch.setenv("LINEAROPT_EXECUTION_MODE", "supervised")
    assert not worker.isolation_ready()
    asyncio.run(worker.tick())
    doc = store.jobs.find_one({"id": job["id"]})
    assert doc["state"] == "FAILED" and doc["failure_code"] == "hard_isolation_unavailable"
    assert doc["result"] == {"status": "FAILED", "diagnostics": ["hard_isolation_unavailable"]}
    assert not api.db.organizations.find_one({"id": "A"})["job_admissions"]
    assert worker.pool.summary() == {"reserved_memory_bytes": 0, "reserved_cpu_units": 0}


@pytest.mark.parametrize("mode", ["auto", "supervised"])
def test_embedded_worker_cannot_start_without_a_delegation(unconfigured, api, monkeypatch, mode):
    import server
    import clerk_auth
    monkeypatch.setenv("WORKER_ENABLED", "true")
    monkeypatch.setenv("LINEAROPT_EXECUTION_MODE", mode)
    monkeypatch.setattr(clerk_auth, "probe_instance", lambda: True)
    with pytest.raises(RuntimeError, match="embedded worker startup blocked"):
        api.client.portal.call(server.startup)


def test_browser_gate_blocks_before_contacting_provider(unconfigured, monkeypatch, tmp_path):
    from scripts import staging_e2e
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setenv("CLERK_SECRET_KEY", "sk_" + "test_fixture")
    monkeypatch.setenv("CLERK_PUBLISHABLE_KEY", "pk_" + "test_fixture")
    monkeypatch.setattr(staging_e2e.requests, "Session", lambda: pytest.fail("provider access"))
    out = tmp_path / "gate.json"
    assert staging_e2e.run(SimpleNamespace(output=out)) == 2
    report = json.loads(out.read_text())
    assert report["reason"] == "worker_isolation_required" and report["accounts_created"] == 0


@pytest.mark.parametrize("control", [
    "memory.max", "memory.swap.max", "memory.oom.group", "cpu.max", "pids.max",
    "memory.events", "memory.peak", "memory.current",
])
def test_control_or_counter_loss_invalidates_prior_success(control, tmp_path):
    # Drive the readback path only. No filesystem here is accepted as a real delegation.
    domain = object.__new__(containment.Domain)
    domain.path = tmp_path
    domain.inode = tmp_path.stat().st_ino
    domain.limit = 384 * 1024**2
    domain.controls = {"memory.max": str(domain.limit), "memory.swap.max": "0",
                       "memory.oom.group": "1", "cpu.max": "100000 100000", "pids.max": "128"}
    values = {**domain.controls, "memory.events": "oom 0\noom_kill 0", "memory.peak": "1024",
              "memory.current": "512", "cpu.stat": "usage_usec 1"}
    domain.read = values.__getitem__
    assert domain.sample()["hard_memory_enforced"] is True
    values[control] = "max"
    with pytest.raises(containment.IsolationUnavailable):
        domain.sample()
    assert domain.last == {"isolation_mode": "cgroup_v2", "hard_memory_enforced": False}


@pytest.mark.parametrize("interleaving", ["retire", "release", "replace", "missing_domain"])
def test_release_snapshot_races_reaper_without_losing_the_identity_fence(api, interleaving):
    from worker_resources import Capacity, MIB, ResourcePool

    key = str(uuid4())
    pool = ResourcePool(api.db, identifier="release-interleaving")
    peer = ResourcePool(api.db, identifier=pool.identifier)
    budget = {"memory_bytes": 128 * MIB, "cpu_units": 1000}
    assert pool.reserve(key, budget, Capacity(8 * 1024 * MIB, 0, 8 * 1024 * MIB, 4000, True))
    with subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE) as root:
        try:
            assert pool.register(key, root.pid)
        finally:
            root.stdin.close()
            root.wait(timeout=5)
    # Freeze the exact snapshot read by release() before its kernel cleanup.
    snapshot = pool.c.find_one({"id": pool.identifier})["entries"][key]
    if interleaving == "missing_domain":
        pool.c.delete_one({"id": pool.identifier})
        assert not pool._release(key, snapshot) and not pool.release(key)
        return
    if interleaving == "release":
        assert peer.release(key)
    else:
        peer.reap()
        retired = pool.c.find_one({"id": pool.identifier})["entries"][key]
        assert retired == {**snapshot, "retired": True, "memory_bytes": 0, "cpu_units": 0}
        if interleaving == "replace":
            pool.c.update_one({"id": pool.identifier}, {"$inc": {f"entries.{key}.root_start": 1}})
            assert not pool._release(key, snapshot)
            assert key in pool.c.find_one({"id": pool.identifier})["entries"]
            return
    assert pool._release(key, snapshot)
    assert key not in pool.c.find_one({"id": pool.identifier})["entries"]
