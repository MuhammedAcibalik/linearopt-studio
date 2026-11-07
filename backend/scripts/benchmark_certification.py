"""Synthetic, credential-free before/after execution measurements; never uses application data."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
import time
from uuid import uuid4

sys.path.insert(0, os.environ.get("LINEAROPT_BENCHMARK_BACKEND", str(Path(__file__).resolve().parents[1])))
from execution_process import Execution, arm_subreaper
from worker_resources import capacity, process_info
from optimization.canonical import ProblemIn, canonicalize


def workloads():
    yield "small_lex", ProblemIn(stocks=[{"code": "S", "length_mm": 1000}],
        parts=[{"code": "A", "length_mm": 450, "quantity": 3}, {"code": "B", "length_mm": 300, "quantity": 4}],
        rules={"kerf_mm": 3}, objectives=["stock_count", "scrap_length"]), 5
    yield "remnant_tie", ProblemIn(stocks=[{"code": "S", "length_mm": 10, "unit_cost": 1},
        {"code": "T", "length_mm": 12, "unit_cost": 1}], parts=[{"code": "A", "length_mm": 4, "quantity": 3}],
        rules={"min_remnant_mm": 2}, objectives=["material_cost", "reusable_remnant", "distinct_patterns"]), 5
    for objectives in (["stock_count"], ["stock_count", "scrap_length"]):
        yield "stress_1635_" + "_".join(objectives), ProblemIn(
            stocks=[{"code": "S", "length_mm": 6000}, {"code": "S2", "length_mm": 6500}],
            parts=[{"code": f"P{i}", "length_mm": 300 + i * 37, "quantity": 40 + i} for i in range(30)],
            rules={"kerf_mm": 3}, objectives=objectives), 10


def measure(name, problem, budget):
    cp = canonicalize(problem)
    claim = {"execution_id": str(uuid4()), "canonical": cp, "mode": "portfolio", "solvers": [], "time_limit_s": budget}
    execution = Execution(claim)
    started = time.monotonic()
    cgroup_peak = None
    cpu_start = time.process_time()
    try:
        while execution.process.poll() is None and time.monotonic() - started < budget + 12:
            execution.pulse()
            execution.events()
            execution.sample()
            usage = capacity().current_bytes
            cgroup_peak = max(cgroup_peak or 0, usage) if usage else cgroup_peak
            time.sleep(0.02)
        outcome = execution.result() or {}
        result = outcome.get("result", {})
        return {"name": name, "canonical_hash": cp["hash"], "canonical": cp, "mode": "portfolio",
            "solver_budget_s": budget, "status": result.get("status"), "objective_vector": result.get("objective_vector"),
            "bounds": result.get("bounds"), "certification": result.get("certification"), "timings": result.get("timings"),
            "attempts": [{k: a.get(k) for k in ("solver", "outcome", "cpu_s", "peak_rss_mb", "levels_proven", "verified")}
                         for a in result.get("attempts", [])],
            "supervisor_rss_bytes": (process_info(os.getpid()) or {}).get("rss"), "cgroup_peak_bytes": cgroup_peak,
            "supervisor_cpu_s": time.process_time() - cpu_start, "process_exit": execution.process.poll(),
            "execution_metrics": execution.stop()}
    finally:
        if execution.process.poll() is None:
            execution.stop()


async def measure_worker(name, problem, budget):
    """Exercise the actual durable worker against a disposable loopback-only DB."""
    from pymongo import MongoClient
    from urllib.parse import urlsplit
    from job_store import JobStore, TERMINAL
    from worker import Worker
    uri = "mongodb://127.0.0.1:27018"
    if urlsplit(uri).hostname != "127.0.0.1":
        raise RuntimeError("Benchmark database must be loopback-only")
    database_name = "linearopt_authz_test_benchmark_" + uuid4().hex
    client = MongoClient(uri, serverSelectionTimeoutMS=3000, socketTimeoutMS=5000)
    db = client[database_name]
    cp = canonicalize(problem)
    task = None
    started, cpu_start = time.monotonic(), time.process_time()
    try:
        db.organizations.insert_one({"id": "synthetic", "plan": "business", "members": [], "authorization_revision": 0,
            "admission_revision": 0, "job_admissions": {}})
        for collection in ("worker_resources", "worker_telemetry"):
            db[collection].create_index("id", unique=True)
        for collection in ("jobs", "job_submissions"):
            db[collection].create_index([("org_id", 1), ("id", 1)], unique=True)
        store = JobStore(db)
        job = store.submit({"id": str(uuid4()), "org_id": "synthetic", "state": "QUEUED", "attempt": 0,
            "canonical": cp, "mode": "portfolio", "solvers": [], "time_limit_s": budget, "events": [],
            "queued_at": "2026-11-07T00:00:00Z", "cancel_requested": False}, "synthetic-benchmark")
        worker = Worker(db)
        task = asyncio.create_task(worker.run())
        while time.monotonic() - started < budget + 20:
            done = await asyncio.to_thread(store.jobs.find_one, {"id": job["id"]})
            if done["state"] in TERMINAL:
                break
            await asyncio.sleep(0.05)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        done = store.jobs.find_one({"id": job["id"]})
        result = done.get("result") or {}
        return {"name": name, "canonical_hash": cp["hash"], "canonical": cp, "mode": "portfolio", "solver_budget_s": budget,
            "job_state": done["state"], "attempt": done["attempt"], "failure_code": done.get("failure_code"),
            "status": result.get("status"), "objective_vector": result.get("objective_vector"), "bounds": result.get("bounds"),
            "timings": result.get("timings"), "level_records": (result.get("certification") or {}).get("level_records"),
            "guarantee": (result.get("certification") or {}).get("guarantee"), "worker_metrics": done.get("execution_metrics"),
            "wall_s": time.monotonic() - started, "worker_cpu_s": time.process_time() - cpu_start,
            "attempts": [{k: a.get(k) for k in ("solver", "outcome", "cpu_s", "peak_rss_mb", "levels_proven", "solver_reported_levels", "verified")}
                         for a in result.get("attempts", [])]}
    finally:
        if task and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        # Only this freshly-created synthetic database is ever removed.
        if not database_name.startswith("linearopt_authz_test_benchmark_"):
            raise RuntimeError("Refusing unsafe benchmark cleanup")
        client.drop_database(database_name)
        client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--worker", action="store_true", help="Run the durable worker against isolated development MongoDB")
    args = parser.parse_args()
    arm_subreaper()
    results = []
    for name, problem, budget in workloads():
        record = asyncio.run(measure_worker(name, problem, budget)) if args.worker else measure(name, problem, budget)
        results.append(record)
        args.output.write_text(json.dumps({"label": args.label, "results": results}, indent=2) + "\n")
        print(name, record["status"], record["timings"], flush=True)
