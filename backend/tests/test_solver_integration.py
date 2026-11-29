"""TASK 015L tests against the actual Hub, Worker, API and MongoDB boundaries."""

from copy import deepcopy
import json
import os
from pathlib import Path
from random import Random
import time

from bson.int64 import Int64
import httpx
import pytest

from optimization import certification, exact_engine, hub, verifier
from optimization.canonical import ProblemIn, canonicalize, objective_key
from optimization.exact_k_hub_adapter import ENGINE_VERSION, Q_ENGINE_VERSION, R_ENGINE_VERSION, S_ENGINE_VERSION, T_ENGINE_VERSION, U_ENGINE_VERSION, UNIFIED_ENGINE_VERSION
from optimization.solver_process import EXACT_Q_RESEARCH_MODE, EXACT_R_RESEARCH_MODE, EXACT_S_RESEARCH_MODE, EXACT_T_RESEARCH_MODE, EXACT_U_RESEARCH_MODE, EXACT_UNIFIED_RESEARCH_MODE, EXACT_RESEARCH_ENV, EXACT_RESEARCH_MODE, MAX_REPLY_BYTES, ReplyTooLarge, SolverMailbox
from recovery_integrity import verify_stored_result
from test_authorization import SMALL, api, mongo_store
from test_worker_reliability import expire, process, seed, start_api_process, stop_worker, store, wait_for, wait_for_admission_release
from worker_resources import capacity, execution_budget, marked_processes

# Deliberate uneven costs, finite offers and kerf. All four adapters support the model.
PORTFOLIO = {
    "stocks": [
        {"code": "CHEAP", "length_mm": 97, "quantity": 3, "unit_cost": 1},
        {"code": "LONG", "length_mm": 117, "unit_cost": 3},
    ],
    "parts": [
        {"code": "A", "length_mm": 53, "quantity": 4},
        {"code": "B", "length_mm": 33, "quantity": 5},
        {"code": "C", "length_mm": 21, "quantity": 7},
    ],
    "rules": {"kerf_mm": 2, "head_trim_mm": 1, "min_remnant_mm": 16},
    "objectives": ["material_cost", "total_stock_length", "stock_count"],
}
OPT_IN = {EXACT_RESEARCH_ENV: EXACT_RESEARCH_MODE}


def receipt(name, value):
    target = os.environ.get("EXACT_INTEGRATION_EVIDENCE")
    if target:
        with (Path(target) / f"{name}.json").open("x", encoding="utf-8") as output:
            json.dump(value, output, indent=2)


def persisted_receipt(doc):
    fields = ("state", "attempt", "execution_generation", "result_status", "failure_code",
              "execution_metrics", "result")
    information = {k: doc[k] for k in fields if k in doc}
    information["events"] = [
        {k: event[k] for k in ("stage", "solver", "objective", "ts") if k in event}
        for event in doc["events"]
    ]
    information["hash"] = doc["canonical"]["hash"]
    return information


def verified(cp, result):
    value = verifier.verify_plan(cp, result["plan"])
    assert value["valid"]
    assert verify_stored_result(cp, result)
    return objective_key(cp["objectives"], value["objective_values"])


def assert_exact_attempt(result, version=ENGINE_VERSION):
    exact = [attempt for attempt in result["attempts"] if attempt["solver"] == "exact"]
    assert len(exact) == 1
    attempt, = exact
    metrics = attempt["process_diagnostics"]
    assert attempt["version"] == metrics["version"] == version
    assert metrics["rlimit_as_bytes"] == [768 * 1024**2] * 2
    assert metrics["pid"] > 0 and metrics["child_reaped"]
    return attempt


@pytest.mark.parametrize(
    ("mode", "managed", "publishable", "version"),
    [(None, None, None, exact_engine.ENGINE_VERSION),
     ("invalid", None, None, exact_engine.ENGINE_VERSION),
     (EXACT_RESEARCH_MODE, "worker", None, exact_engine.ENGINE_VERSION),
     (EXACT_RESEARCH_MODE, None, "pk_live_synthetic", exact_engine.ENGINE_VERSION),
     (EXACT_RESEARCH_MODE, None, None, ENGINE_VERSION)],
    ids=["unset", "invalid", "managed", "live", "enabled"],
)
def test_real_hub_child_keeps_registry_and_uses_the_expected_engine(monkeypatch, request, mode, managed, publishable, version):
    for k, v in [(EXACT_RESEARCH_ENV, mode), ("LINEAROPT_MANAGED_ROLE", managed),
                 ("CLERK_PUBLISHABLE_KEY", publishable)]:
        if v is None:
            monkeypatch.delenv(k, raising=False)
        else:
            monkeypatch.setenv(k, v)
    cp = canonicalize(ProblemIn(**SMALL))
    original = hub.capabilities()
    result = hub.run(cp, requested=["exact"], time_limit=3)
    a = assert_exact_attempt(result, version)
    assert a["verified"]
    assert hub.capabilities() == original
    assert verified(cp, result)
    if version == ENGINE_VERSION:
        assert a["solver_reported_levels"] == 0
    receipt("hub-" + request.node.callspec.id, result)


@pytest.mark.parametrize(("injection", "outcome"), [
    ("crash", "crashed"), ("exception", "error"),
    ("timeout", "timeout"), ("invalid_output", "optimal"),
])
def test_opt_in_fault_keeps_the_independently_verified_incumbent(monkeypatch, injection, outcome):
    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_RESEARCH_MODE)
    cp = canonicalize(ProblemIn(**SMALL))
    budget = 5 if injection == "invalid_output" else 1
    result = hub.run(cp, requested=["exact"], inject={"exact": injection}, time_limit=budget)
    a, = result["attempts"]
    assert a["outcome"] == outcome
    assert a["process_diagnostics"]["child_reaped"]
    if injection == "invalid_output":
        assert a["version"] == ENGINE_VERSION and a["verified"] is False
        assert a["solver_reported_levels"] == len(cp["objectives"]) and a["levels_proven"] == 0
    assert result["best_solver"] == "constructive"
    assert verified(cp, result)
    receipt("hub-fault-" + injection, result)


def test_opt_in_bounds_the_constructive_share_without_changing_the_default(monkeypatch):
    cp = canonicalize(ProblemIn(**SMALL))
    residuals = []
    original = exact_engine.construct

    def capture(problem, deadline):
        residuals.append(deadline - time.monotonic())
        return original(problem, deadline=deadline)

    monkeypatch.setattr(exact_engine, "construct", capture)
    monkeypatch.delenv(EXACT_RESEARCH_ENV, raising=False)
    assert assert_exact_attempt(hub.run(cp, requested=["exact"], time_limit=4), exact_engine.ENGINE_VERSION)
    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_RESEARCH_MODE)
    assert assert_exact_attempt(hub.run(cp, requested=["exact"], time_limit=4))
    assert 3 < residuals[0] <= 4
    assert 0 < residuals[1] <= .8


def test_actual_solver_mailbox_rejects_oversize_and_malformed(tmp_path):
    box = SolverMailbox(tmp_path / "solver.json")
    with box.path.open("wb") as f:
        f.truncate(MAX_REPLY_BYTES + 1)
    with pytest.raises(ReplyTooLarge):
        box.read()
    box.path.write_text('["exact","ok",[]]', encoding="ascii")
    with pytest.raises(ValueError, match="invalid solver reply envelope"):
        box.read()
    assert MAX_REPLY_BYTES == 96 * 1024**2


@pytest.mark.parametrize("solvers", [("exact", "highs"), ("exact", "ortools", "highs", "cg")],
                         ids=["bounded", "full"])
def test_worker_operator_flag_with_real_portfolio_api_and_mongo(api, store, solvers):
    full = len(solvers) == 4
    if full and os.environ.get("RUN_FULL_EXACT_PORTFOLIO") != "1":
        pytest.skip("four-solver Worker is covered by the explicit 9 GiB qualification lane")
    cp = canonicalize(ProblemIn(**PORTFOLIO))
    cap = capacity()
    reservation = execution_budget({"canonical": cp, "mode": "portfolio", "solvers": solvers})
    assert reservation["memory_bytes"] <= min(cap.budget_bytes, cap.available_bytes), (reservation, cap)
    assert not full or cap.cpu_units >= 4000, cap
    api.db.organizations.update_one({"id": "A"}, {"$set": {"plan": "business"}})
    server, endpoint = start_api_process(api)
    worker = None
    runs = {}
    try:
        with httpx.Client(base_url=endpoint, timeout=10) as http:
            for run, env, version in [("default", {}, exact_engine.ENGINE_VERSION),
                                      ("candidate", OPT_IN, ENGINE_VERSION),
                                      ("q", {EXACT_RESEARCH_ENV: EXACT_Q_RESEARCH_MODE}, Q_ENGINE_VERSION),
                                      ("r", {EXACT_RESEARCH_ENV: EXACT_R_RESEARCH_MODE}, R_ENGINE_VERSION),
                                      ("s", {EXACT_RESEARCH_ENV: EXACT_S_RESEARCH_MODE}, S_ENGINE_VERSION),
                                      ("t", {EXACT_RESEARCH_ENV: EXACT_T_RESEARCH_MODE}, T_ENGINE_VERSION),
                                      ("u", {EXACT_RESEARCH_ENV: EXACT_U_RESEARCH_MODE}, U_ENGINE_VERSION),
                                      ("unified", {EXACT_RESEARCH_ENV: EXACT_UNIFIED_RESEARCH_MODE}, UNIFIED_ENGINE_VERSION)]:
                headers = {**api.headers(), "Idempotency-Key": "task-015l-" + run}
                body = {"name": "Synthetic exact portfolio", "problem": PORTFOLIO, "mode": "portfolio",
                        "solvers": list(solvers), "time_limit_s": 5,
                        "LINEAROPT_EXACT_RESEARCH_MODE": EXACT_RESEARCH_MODE}
                response = http.post("/api/jobs", headers=headers, json=body)
                assert response.status_code == 201, response.text[:500]
                job = response.json()
                duplicate = http.post("/api/jobs", headers=headers, json=body)
                assert duplicate.status_code == 201 and duplicate.json()["id"] == job["id"]
                assert store.jobs.count_documents({"id": job["id"], "org_id": "A"}) == 1
                worker = process(api, "worker", {"org_id": "A", "id": job["id"]}, execution_env=env)
                assert worker.stdout.readline().strip() == "READY"
                doc = wait_for(store, job["id"], lambda j: j["state"] in ("COMPLETED", "FAILED"), timeout=20)
                runs[run] = persisted_receipt(doc)
                assert doc["state"] == "COMPLETED", doc.get("failure_code")
                result = doc["result"]
                exact = assert_exact_attempt(result, version)
                assert exact["verified"]
                if run != "default":
                    assert exact["solver_reported_levels"] == 0
                if run in ("q", "r", "s", "t", "u", "unified"):
                    search = exact["process_diagnostics"]["search"]
                    assert search["q_purchase_outcome"] == "not_run"
                    assert search["q_sparse_recoveries"] == 0
                    assert doc["execution_metrics"]["exact_solver_diagnostics"]["version"] == version
                    if run in ("r", "s", "t", "u", "unified"):
                        assert search["r_candidate"] == "not_run"
                        assert search["r_compact_recovered"] is False
                if run in ("s", "t", "u", "unified"):
                    assert search["s_candidate"] == "not_run"
                    assert result["timings"]["s_primal_build_s"] >= 0
                assert set(result["strategy"]["selected"]) == set(solvers)
                assert result["strategy"]["parallel_limit"] <= 4
                if result["strategy"]["parallel_limit"] == 4:
                    assert all(a["process_diagnostics"]["child_reaped"] for a in result["attempts"])
                assert verified(doc["canonical"], result)
                if full:
                    certificates = result["certification"]["certificates"]
                    farley = next(c for c in certificates if "profits" in c and any(type(x) is Int64 for x in c["profits"]))
                    tampered = deepcopy(result)
                    changed = next(c for c in tampered["certification"]["certificates"] if c == farley)
                    changed["profits"][0] = True
                    with pytest.raises(certification.Uncertified):
                        verify_stored_result(doc["canonical"], tampered)
                assert doc["execution_metrics"]["orphans_remaining"] == 0
                assert doc["execution_metrics"]["queue_s"] >= 0
                assert doc["execution_metrics"]["result_transfer_s"] >= 0
                assert result["timings"]["execution_child"]["startup_s"] > 0
                assert result["timings"]["execution_child"]["physical_s"] > 0
                assert result["timings"]["execution_child"]["certificate_replay_s"] >= 0
                assert doc["execution_generation"] == 1 and "RUNNING" in {event["stage"] for event in doc["events"]}
                assert http.get("/api/jobs/" + job["id"], headers=api.headers("foreign", "B")).status_code == 404
                assert http.get("/api/jobs/" + job["id"], headers=api.headers()).status_code == 200
                wait_for_admission_release(store, doc)
                stop_worker(worker)
                worker = None
        for candidate in ("candidate", "q", "r", "s"):
            assert runs["default"]["hash"] == runs[candidate]["hash"]
            assert runs["default"]["result"]["objective_vector"] == runs[candidate]["result"]["objective_vector"]
        default, industrial = runs["default"]["result"], runs["t"]["result"]
        assert runs["default"]["hash"] == runs["t"]["hash"]
        assert [(o["key"], o["value"]) for o in default["objective_vector"]] == [
            (o["key"], o["value"]) for o in industrial["objective_vector"]]
        assert industrial["certification"]["levels_proven"] >= max(1, default["certification"]["levels_proven"])
        assert any(c["format"] == "affine-purchase/v1" for c in industrial["certification"]["certificates"])
        proof_policy = runs["u"]["result"]
        assert runs["u"]["hash"] == runs["t"]["hash"]
        assert [(o["key"], o["value"]) for o in industrial["objective_vector"]] == [
            (o["key"], o["value"]) for o in proof_policy["objective_vector"]]
        assert proof_policy["certification"]["levels_proven"] >= industrial["certification"]["levels_proven"]
        assert proof_policy["strategy"].get("stop_reason") != "verified_full_proof_before_launch"
        unified_result = runs["unified"]["result"]
        assert runs["unified"]["hash"] == runs["u"]["hash"]
        assert [(o["key"], o["value"]) for o in unified_result["objective_vector"]] == [
            (o["key"], o["value"]) for o in proof_policy["objective_vector"]]
        assert unified_result["certification"]["levels_proven"] >= proof_policy["certification"]["levels_proven"]
        assert unified_result["strategy"].get("stop_reason") != "verified_full_proof_before_launch"

    finally:
        receipt("worker-portfolio-full" if full else "worker-portfolio-bounded", runs)
        if worker is not None:
            stop_worker(worker)
        stop_worker(server)


@pytest.mark.parametrize(
    ("objective_keys", "quantity", "expected_format"),
    [
        (["distinct_patterns"], 1000, "support-cover/v1"),
        (["stock_count", "total_stock_length", "scrap_length"], 4000, "residual-prefix/v1"),
    ],
    ids=["original-code-support", "residual-prefix"],
)
def test_worker_persists_unified_proof_and_replays_it(api, store, objective_keys, quantity, expected_format):
    problem = {
        "stocks": [{"code": "S", "length_mm": 10000}],
        "parts": [{"code": f"P{i}", "length_mm": 3000, "quantity": quantity} for i in range(3)],
        "rules": {"kerf_mm": 1, "min_remnant_mm": 2000},
        "objectives": objective_keys,
        "constraints": [{"type": "max_pieces_per_pattern", "value": 1}],
    }
    server, endpoint = start_api_process(api)
    worker = None
    try:
        with httpx.Client(base_url=endpoint, timeout=10) as http:
            submitted = http.post(
                "/api/jobs", headers=api.headers(),
                json={"name": "Synthetic unified proof", "problem": problem,
                      "mode": "portfolio", "time_limit_s": 5},
            )
            assert submitted.status_code == 201, submitted.text[:500]
            job_id = submitted.json()["id"]
            worker = process(api, "worker", {"org_id": "A", "id": job_id},
                             execution_env={EXACT_RESEARCH_ENV: EXACT_UNIFIED_RESEARCH_MODE})
            assert worker.stdout.readline().strip() == "READY"
            doc = wait_for(store, job_id, lambda row: row["state"] in ("COMPLETED", "FAILED"), timeout=20)
            assert doc["state"] == "COMPLETED", doc.get("failure_code")
            result = doc["result"]
            assert result["status"] == "GLOBAL_OPTIMAL"
            assert result["certification"]["levels_proven"] == len(objective_keys)
            witness = next(c for c in result["certification"]["certificates"] if c["format"] == expected_format)
            if expected_format == "support-cover/v1":
                assert result["attempts"] == []
                assert result["objective_vector"][0]["value"] == 3
            else:
                assert type(witness["prefix"][1]) is Int64
                assert witness["prefix"] == [quantity * 3, 1000000 * quantity * 3]
            assert verified(doc["canonical"], result)
            assert doc["execution_metrics"]["orphans_remaining"] == 0
            public = http.get(f"/api/jobs/{job_id}", headers=api.headers())
            assert public.status_code == 200
            assert public.json()["result"]["status"] == "GLOBAL_OPTIMAL"
            assert http.get(f"/api/jobs/{job_id}", headers=api.headers("foreign", "B")).status_code == 404
            wait_for_admission_release(store, doc)
            receipt(f"unified-{expected_format.split('/')[0]}-worker", persisted_receipt(doc))
    finally:
        if worker is not None:
            stop_worker(worker)
        stop_worker(server)

def test_unified_child_can_offer_compressed_arc_candidate(monkeypatch):
    for name in ("LINEAROPT_MANAGED_ROLE", "CLERK_SECRET_KEY", "CLERK_PUBLISHABLE_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_UNIFIED_RESEARCH_MODE)
    cp = canonicalize(ProblemIn(**PORTFOLIO))
    result = hub.run(cp, mode="portfolio", requested=["exact"], time_limit=8)
    attempt = assert_exact_attempt(result, UNIFIED_ENGINE_VERSION)
    search = attempt["process_diagnostics"]["search"]
    assert search["arc_candidate"] in ("equal", "retained", "rejected_worse")
    assert 0 < search["arc_nodes"] <= 2500
    assert 0 < search["arc_arcs"] <= 12000
    assert attempt["solver_reported_levels"] == 0
    assert verified(cp, result)


def test_q_worker_retains_verified_purchase_refinement(api, store):
    rng = Random(150_901)
    problem = {
        "stocks": [{"code": "MAX", "length_mm": 1200, "unit_cost": 15}] + [
            {"code": f"S{i:02}", "length_mm": rng.randint(450, 1199), "unit_cost": rng.randint(1, 13),
             "quantity": rng.randint(30, 350) if i % 3 else None}
            for i in range(40)
        ],
        "parts": [{"code": f"P{i:02}", "length_mm": 10 * (i + 1) + rng.randint(3, 11),
                   "quantity": 25 + i % 11} for i in range(40)],
        "objectives": ["stock_count", "total_stock_length", "material_cost"],
        "rules": {"kerf_mm": 2, "head_trim_mm": 4, "tail_trim_mm": 3, "min_remnant_mm": 40},
    }
    api.db.organizations.update_one({"id": "A"}, {"$set": {"plan": "business"}})
    server, endpoint = start_api_process(api)
    compared = {}
    try:
        with httpx.Client(base_url=endpoint, timeout=10, headers=api.headers()) as http:
            for mode, version in ((EXACT_RESEARCH_MODE, ENGINE_VERSION),
                                  (EXACT_Q_RESEARCH_MODE, Q_ENGINE_VERSION)):
                posted = http.post("/api/jobs", json={
                    "name": "Synthetic fixed-content purchase refinement", "time_limit_s": 12,
                    "mode": "exact", "solvers": ["exact"], "problem": problem,
                })
                assert posted.status_code == 201, posted.text
                job_id = posted.json()["id"]
                worker = process(api, "worker", {"org_id": "A", "id": job_id},
                                 execution_env={EXACT_RESEARCH_ENV: mode})
                try:
                    assert worker.stdout.readline().strip() == "READY"
                    doc = wait_for(store, job_id, lambda job: job["state"] in ("COMPLETED", "FAILED"), timeout=25)
                    assert doc["state"] == "COMPLETED", doc.get("failure_code")
                    result = doc["result"]
                    exact = assert_exact_attempt(result, version)
                    assert exact["solver_reported_levels"] == 0
                    assert result["status"] == "FEASIBLE_NOT_PROVEN"
                    if mode == EXACT_Q_RESEARCH_MODE:
                        assert exact["process_diagnostics"]["search"]["q_purchase_outcome"] == "retained"
                    compared[mode] = (verified(doc["canonical"], result), result["certified_bounds"])
                    assert doc["execution_metrics"]["orphans_remaining"] == 0
                    wait_for_admission_release(store, doc)
                finally:
                    stop_worker(worker)
    finally:
        stop_worker(server)
    old_key, old_bounds = compared[EXACT_RESEARCH_MODE]
    new_key, new_bounds = compared[EXACT_Q_RESEARCH_MODE]
    assert new_key[0] == old_key[0] and new_key < old_key
    assert new_bounds == old_bounds


def test_opt_in_worker_reserves_and_runs_for_archived_objective_family(api, store, monkeypatch):
    problem = {**SMALL, "objectives": ["reusable_remnant", "stock_count"],
               "rules": {"min_remnant_mm": 50}}
    cp = canonicalize(ProblemIn(**problem))
    job = seed(store, api, key="remnant-015l", canonical=cp, input=problem)
    monkeypatch.delenv(EXACT_RESEARCH_ENV, raising=False)
    default_slots = execution_budget(job)["solver_processes"]
    assert default_slots == 0 and "exact" not in hub.select(cp, "exact", ["exact"])[0]
    monkeypatch.setenv(EXACT_RESEARCH_ENV, EXACT_RESEARCH_MODE)
    assert execution_budget(job)["solver_processes"] == default_slots + 1
    assert hub.select(cp, "exact", ["exact"])[0] == ["exact"]
    assert "reusable_remnant" not in next(s for s in hub.capabilities() if s["key"] == "exact")["objectives"]
    worker = process(api, "worker", job, execution_env=OPT_IN)
    try:
        assert worker.stdout.readline().strip() == "READY"
        doc = wait_for(store, job["id"], lambda j: j["state"] in ("COMPLETED", "FAILED"))
        assert doc["state"] == "COMPLETED"
        assert assert_exact_attempt(doc["result"])["verified"]
        assert verified(cp, doc["result"])
        wait_for_admission_release(store, doc)
        receipt("worker-remnant-objective", persisted_receipt(doc))
    finally:
        stop_worker(worker)


def test_opt_in_workers_cancel_and_fence_recovery(api, store):
    cancelled = seed(store, api, key="cancel-015l", time_limit_s=12, inject_failures={"exact": "timeout"})
    first_worker = process(api, "worker", cancelled, execution_env=OPT_IN)
    replacement = None
    rows = {}
    try:
        assert first_worker.stdout.readline().strip() == "READY"
        live = wait_for(store, cancelled["id"], lambda j: any(
            e.get("stage") == "RUNNING" and e.get("solver") == "exact" for e in j.get("events", [])))
        assert api.client.post("/api/jobs/" + cancelled["id"] + "/cancel", headers=api.headers()).status_code == 200
        ended = wait_for(store, cancelled["id"], lambda j: j["state"] == "CANCELLED")
        rows["cancel"] = persisted_receipt(ended)
        assert ended["execution_metrics"]["orphans_remaining"] == 0 and not marked_processes(live["execution_id"])
        wait_for_admission_release(store, ended)

        job = seed(store, api, key="recover-015l", time_limit_s=12, inject_failures={"exact": "timeout"})
        first = wait_for(store, job["id"], lambda j: any(
            e.get("stage") == "RUNNING" and e.get("solver") == "exact" for e in j.get("events", [])))
        first_worker.kill()
        first_worker.wait(timeout=5)
        store.jobs.update_one({"org_id": "A", "id": job["id"]}, {"$set": {"inject_failures": {}}})
        expire(store, first)
        replacement = process(api, "worker", job, execution_env=OPT_IN)
        assert replacement.stdout.readline().strip() == "READY"
        success = wait_for(store, job["id"], lambda j: j["state"] in ("COMPLETED", "FAILED"))
        rows["recovery"] = persisted_receipt(success)
        assert success["state"] == "COMPLETED"
        assert success["execution_generation"] > first["execution_generation"]
        assert not store.finish(first, {"status": "UNKNOWN"})
        assert not marked_processes(first["execution_id"])
        assert assert_exact_attempt(success["result"])["verified"]
        assert verified(success["canonical"], success["result"])
        wait_for_admission_release(store, success)
    finally:
        receipt("worker-cancel-and-recovery", rows)
        stop_worker(first_worker)
        if replacement is not None:
            stop_worker(replacement)


def test_repeated_opt_in_jobs_release_all_processes_and_admissions(api, store):
    job = seed(store, api, key="memory-015l-0")
    worker = process(api, "worker", job, execution_env=OPT_IN)
    samples = []
    try:
        assert worker.stdout.readline().strip() == "READY"
        for index in range(8):
            if index:
                job = seed(store, api, key=f"memory-015l-{index}")
            doc = wait_for(store, job["id"], lambda j: j["state"] in ("COMPLETED", "FAILED"))
            assert doc["state"] == "COMPLETED"
            att = assert_exact_attempt(doc["result"])
            metrics = doc["execution_metrics"]
            assert metrics["orphans_remaining"] == 0 and not marked_processes(doc["execution_id"])
            assert verified(doc["canonical"], doc["result"])
            wait_for_admission_release(store, doc)
            samples.append({"job": index, "worker_rss_bytes": metrics["worker_rss_bytes"],
                            "execution_peak_rss_bytes": metrics["execution_peak_rss_bytes"],
                            "exact_peak_rss_bytes": att["process_diagnostics"]["peak_rss_bytes"],
                            "exact_cpu_s": att["cpu_s"], "exact_pid": att["process_diagnostics"]["pid"]})
        assert len({s["exact_pid"] for s in samples}) == len(samples)
    finally:
        receipt("worker-repeat-memory", samples)
        stop_worker(worker)


@pytest.mark.parametrize("writer", ["true", "false", None, "invalid"])
def test_worker_persists_high_stock_certificate_only_on_explicit_activation(api, store, writer):
    write_v4 = writer == "true"
    problem = {**PORTFOLIO, "stocks": [
        *PORTFOLIO["stocks"],
        *[{"code": f"S{i:02}", "length_mm": 116 + i, "quantity": 1, "unit_cost": 10 + i}
          for i in range(30)],
    ]}
    cp = canonicalize(ProblemIn(**problem))
    job = seed(store, api, key=f"farley-v4-{writer}", canonical=cp, input=problem,
               solvers=["exact"], time_limit_s=3)
    env = OPT_IN if writer is None else {**OPT_IN, "LINEAROPT_FARLEY_V4_WRITE": writer}
    worker = process(api, "worker", job, execution_env=env)
    try:
        assert worker.stdout.readline().strip() == "READY"
        doc = wait_for(store, job["id"], lambda j: j["state"] in ("COMPLETED", "FAILED"), timeout=20)
        assert doc["state"] == "COMPLETED" and verified(cp, doc["result"])
        formats = {c["format"] for c in doc["result"]["certification"]["certificates"]}
        assert ("farley/v4" in formats) is write_v4
        assert doc["execution_metrics"]["worker_acquisition_s"] >= 0
        wait_for_admission_release(store, doc)
        receipt(f"worker-farley-v4-write-{writer}", persisted_receipt(doc))
    finally:
        stop_worker(worker)


def test_worker_persists_threshold_infeasibility_without_starting_solver(api, store):
    problem = {
        "stocks": [{"code": "long", "length_mm": "1.00", "quantity": 2},
                   {"code": "short", "length_mm": "0.59"}],
        "parts": [{"code": "large", "length_mm": "0.60", "quantity": 3}],
        "objectives": ["stock_count"],
    }
    cp = canonicalize(ProblemIn(**problem))
    job = seed(store, api, key="necessary-v2", canonical=cp, input=problem, time_limit_s=1)
    worker = process(api, "worker", job, execution_env=OPT_IN)
    try:
        assert worker.stdout.readline().strip() == "READY"
        doc = wait_for(store, job["id"], lambda j: j["state"] in ("COMPLETED", "FAILED"), timeout=20)
        result = doc["result"]
        assert doc["state"] == "COMPLETED" and result["status"] == "PROVEN_INFEASIBLE"
        assert result["attempts"] == [] and result["certification"]["certificates"][0]["format"] == "necessary/v2"
        assert verify_stored_result(cp, result)
        assert doc["execution_metrics"]["orphans_remaining"] == 0
        response = api.client.get(f"/api/jobs/{job['id']}/status", headers=api.headers())
        assert response.status_code == 200
        assert response.json()["result"]["status"] == "PROVEN_INFEASIBLE"
        wait_for_admission_release(store, doc)
        receipt("worker-necessary-v2", persisted_receipt(doc))
    finally:
        stop_worker(worker)
