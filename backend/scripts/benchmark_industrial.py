"""Deterministic synthetic portfolio, measured through the durable Worker (no credentials).

Use LINEAROPT_BENCHMARK_BACKEND to select an archived baseline backend. The
measurement driver, inputs, resource topology and budgets stay identical.
"""
import argparse
import asyncio
import json
import math
import os
from pathlib import Path
import platform
import statistics
import resource
from uuid import uuid4
import time

from benchmark_certification import ProblemIn, canonicalize, arm_subreaper
from execution_process import Execution
from worker_resources import capacity, process_info

LIMITED_PORTFOLIO = False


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
    worker_peak = 0
    from optimization.hub import SOLVERS
    requested = [k for k in ("exact", "cg", "highs") if set(cp["objectives"]) <= SOLVERS[k]["objectives"] and set(cp["constraints"]) <= SOLVERS[k]["constraints"]]
    if LIMITED_PORTFOLIO:
        requested = requested[:2]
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
            "canonical": cp, "mode": "portfolio", "solvers": requested, "time_limit_s": budget, "events": [],
            "queued_at": "2026-11-07T00:00:00Z", "cancel_requested": False}, "synthetic-benchmark")
        submitted = time.monotonic()
        boundaries = []
        class MeasuredExecution(Execution):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.measurement = {"queue_claim_s": self.started - submitted}
                boundaries.append(self.measurement)
            def events(self):
                events = super().events()
                if events and "startup_first_event_by_s" not in self.measurement:
                    self.measurement["startup_first_event_by_s"] = time.monotonic() - self.started
                return events
        worker = Worker(db, execution_factory=MeasuredExecution)
        task = asyncio.create_task(worker.run())
        while time.monotonic() - started < budget + 20:
            worker_peak = max(worker_peak, (process_info(os.getpid()) or {}).get("rss", 0))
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
            "timings": result.get("timings"), "execution_boundaries": boundaries, "strategy": result.get("strategy"), "level_records": (result.get("certification") or {}).get("level_records"),
            "guarantee": (result.get("certification") or {}).get("guarantee"), "worker_metrics": done.get("execution_metrics"),
            "worker_sampled_peak_rss_bytes": worker_peak, "worker_process_highwater_rss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024,
            "events": [{k: e.get(k) for k in ("stage", "solver", "timestamp")} for e in done.get("events", [])],
            "wall_s": time.monotonic() - started, "worker_cpu_s": time.process_time() - cpu_start,
            "attempts": [{k: a.get(k) for k in ("solver", "outcome", "cpu_s", "peak_rss_mb", "levels_proven", "solver_reported_levels", "verified", "duration_s", "first_feasible_s", "model", "nodes", "error", "solver_runtime_s")}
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


def portfolio():
    from benchmark_certification import workloads
    yield from workloads()
    def case(name, n, qty, **kw):
        raw = {"stocks": [{"code": "S", "length_mm": 6000}, {"code": "T", "length_mm": 6500}],
               "parts": [{"code": f"P{i:03}", "length_mm": 257 + (i * 137 % 1511), "quantity": qty + i % 3}
                         for i in range(n)], "rules": {"kerf_mm": 3, "head_trim_mm": 5, "tail_trim_mm": 7},
               "objectives": ["stock_count", "scrap_length"]}
        raw.update(kw)
        return name, ProblemIn(**raw), 4
    yield case("medium_10", 10, 10)
    yield case("finite_cost", 20, 10, stocks=[{"code": "S", "length_mm": 6000, "quantity": 50, "unit_cost": 10},
        {"code": "T", "length_mm": 6500, "quantity": 50, "unit_cost": 13}], objectives=["material_cost", "stock_count"])
    yield case("equal_price_remnant", 30, 15, stocks=[{"code": "S", "length_mm": 6000, "unit_cost": 10},
        {"code": "T", "length_mm": 6500, "unit_cost": 10}], rules={"kerf_mm": 3, "min_remnant_mm": 150},
        objectives=["material_cost", "reusable_remnant"])
    yield case("mixed_families", 40, 10, stocks=[{"code": f"S{m}{l}", "material": m, "length_mm": l}
        for m in ("AL", "STEEL") for l in (6000, 6500)], parts=[{"code": f"P{i:03}", "material": "AL" if i % 2 else "STEEL",
        "length_mm": 301 + i * 23, "quantity": 10} for i in range(40)])
    yield case("repetitive_5200", 10, 519)
    yield case("heterogeneous_200", 200, 10)
    yield case("tight_finite", 10, 10, stocks=[{"code": "S", "length_mm": 6000, "quantity": 20}])
    yield case("near_infeasible", 10, 10, stocks=[{"code": "S", "length_mm": 6000, "quantity": 15}])
    yield case("adversarial_pairs", 20, 5, stocks=[{"code": "S", "length_mm": 1000}], rules={},
        parts=[{"code": f"P{i:03}", "length_mm": 499 + (i % 2) * 2, "quantity": 5} for i in range(20)])
    # Classic decreasing-fit trap: 51+27 strands 22, whereas 51+26+23
    # and 27+27+23+23 exactly fill 100. Replicate labels/demands, not a solver
    # exception; this supplies an industrial multiplicity/symmetry challenge.
    yield case("adversarial_decreasing_fit", 12, 20, stocks=[{"code": "S", "length_mm": 100}], rules={},
        parts=[{"code": f"P{j}-{i}", "length_mm": length, "quantity": quantity}
               for j in range(3) for i, (length, quantity) in enumerate(((51, 20), (27, 20), (26, 20), (23, 40)))])


def summary(records):
    def stats(values):
        values = sorted(v for v in values if v is not None)
        return {"median": statistics.median(values), "p95_nearest_rank": values[math.ceil(.95 * len(values)) - 1],
                "variance_population": statistics.pvariance(values), "n": len(values)} if values else None
    out = {}
    for r in records:
        out.setdefault(r["name"], []).append(r)
    return {name: {"canonical_hash": rs[0]["canonical_hash"], "objectives": rs[0]["canonical"]["objectives"],
        "verified_vectors": [r.get("objective_vector") for r in rs],
        "hub_s": stats([(r.get("timings") or {}).get("total_s") for r in rs]),
        "wall_s": stats([r["wall_s"] for r in rs]),
        "first_feasible_s": stats([(r.get("timings") or {}).get("first_feasible_s") for r in rs]),
        "native_cpu_s": stats([sum(a.get("cpu_s") or 0 for a in r["attempts"]) for r in rs]),
        "states": [r["job_state"] for r in rs], "attempts": [r["attempt"] for r in rs],
        "independent_bounds": [r.get("bounds") for r in rs],
        "proof_levels": [r.get("level_records") for r in rs]} for name, rs in out.items()}


def main():
    global LIMITED_PORTFOLIO
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--repeat", type=int, default=3)
    p.add_argument("--cases", nargs="*")
    p.add_argument("--limited-portfolio", action="store_true", help="At most two compatible solvers for a 2-CPU / 5-GiB CI container")
    args = p.parse_args()
    if args.repeat < 1:
        p.error("repeat must be positive")
    LIMITED_PORTFOLIO = args.limited_portfolio
    arm_subreaper()
    cap = capacity()
    source = os.environ.get("LINEAROPT_BENCHMARK_BACKEND", str(Path(__file__).resolve().parents[1]))
    data = {"format": "lo-industrial-benchmark/1", "label": args.label, "source_backend": source,
        "kernel": platform.release(), "python": platform.python_version(), "cpu_units": cap.cpu_units,
        "memory_limit_bytes": cap.memory_bytes, "affinity": sorted(os.sched_getaffinity(0)),
        "native_threads": {k: os.environ.get(k) for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")},
        "topology": "durable Worker -> supervised execution -> spawned solver portfolio",
        "portfolio": "exact,cg,highs compatible only", "limited_portfolio": LIMITED_PORTFOLIO,
        "measurement_notes": {
            "memory": "RSS sampled by supervisor; may miss brief peaks or double-count shared pages. Cgroup includes co-resident services/cache.",
            "cpu": "Sum of returned native child rusage, excluding errored/crashed/killed children without rusage. Worker/driver CPU is measured separately.",
            "best_time": "Hub observation after independent primal verification, not internal solver discovery. Baseline lacks this timestamp: bounded by first_feasible_s and total_s.",
            "bound_time": "Initial independent bound timestamp in candidate. Baseline bound existed by presolve_s; exact timestamp not instrumented.",
            "proof_time": "Each level_records proven_by_s is a verified-by time; null means not independently proven.",
            "statistics": "Three repetitions by default; nearest-rank p95 is the maximum with n=3, not a precise tail estimate."}, "results": []}
    for repetition in range(args.repeat):
        for name, problem, budget in portfolio():
            if args.cases and name not in args.cases:
                continue
            record = asyncio.run(measure_worker(name, problem, budget))
            cp = record["canonical"]
            record.update(repetition=repetition, dimensions={"types": len(cp["parts"]), "pieces": sum(p["d"] for p in cp["parts"]),
                "stocks": len(cp["stocks"]), "materials": len({p["material"] for p in cp["parts"]})})
            data["results"].append(record)
            data["summary"] = summary(data["results"])
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(data, indent=2) + "\n")
            print(repetition, name, record["job_state"], record.get("objective_vector"), flush=True)
            if record["job_state"] != "COMPLETED" or (record.get("worker_metrics") or {}).get("orphans_remaining", 0):
                raise RuntimeError("Synthetic benchmark did not complete safely; partial evidence preserved")
    print("::notice title=Industrial performance::" + json.dumps({"runs": len(data["results"]),
        "cases": len(data["summary"]), "completed": sum(r["job_state"] == "COMPLETED" for r in data["results"]),
        "retries": sum(max(0, r["attempt"] - 1) for r in data["results"]),
        "orphans": sum((r.get("worker_metrics") or {}).get("orphans_remaining", 0) for r in data["results"]),
        "limited_portfolio": LIMITED_PORTFOLIO}))


if __name__ == "__main__":
    main()
