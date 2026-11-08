"""Deliberate false proofs and malformed primal/certificate evidence must fail closed."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from optimization import adapter_cg, adapter_highs, bounds, certification, hub, physical, verifier
from optimization.canonical import ProblemIn, canonicalize
from test_authorization import api, mongo_store, no_money


def problem(objectives=("stock_count",), quantity=2):
    return canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10, "unit_cost": 1}],
        parts=[{"code": "P", "length_mm": 5, "quantity": quantity}], objectives=list(objectives)))


def candidate(cp, plan, claimed=0, solver="exact"):
    att, primal, ys = hub.inspect_evidence(cp, solver, {"status": "optimal", "plan": plan, "levels_proven": claimed})
    assert primal is not None
    return primal


@pytest.mark.parametrize("claim", [1, 6, -1, 999, True, "1", 1.0, None])
def test_forged_solver_proof_never_certifies_a_suboptimal_plan(claim):
    cp = problem()
    att, primal, _ = hub.inspect_evidence(cp, "highs", {"status": "optimal", "levels_proven": claim,
        "plan": [(0, (1,), 2)], "lower_bound": [999999999], "lp_bound": {"stock_count": 999999999}})
    result = hub.finalize(cp, [primal])
    assert result["status"] == "FEASIBLE_NOT_PROVEN"
    assert result["objective_vector"] == [{"key": "stock_count", "value": 2, "proven": False}]
    assert result["bounds"]["lower"] == 1
    assert att["levels_proven"] == 0 and att["proof_trust"] == "solver_report_only"


def forged_child(solver, cp, budget, incumbent, injection, queue, mem_mb=None, parent_pid=None):
    if solver == "exact":
        queue.put((solver, "ok", {"status": "optimal", "levels_proven": 1,
                                  "plan": [(0, (1, 0), 3), (0, (0, 1), 1)]}))
    else:
        gate = Path(os.environ["LINEAROPT_TEST_PROOF_GATE"])
        deadline = time.monotonic() + 8
        while not gate.exists():
            if time.monotonic() >= deadline:
                raise RuntimeError("Parent did not observe the controlled false proof")
            time.sleep(0.01)
        queue.put((solver, "ok", {"status": "optimal", "levels_proven": 1,
                                  "plan": [(0, (1, 1), 1), (0, (1, 0), 2)]}))


def test_invalid_proof_does_not_stop_competing_real_process(monkeypatch, tmp_path):
    gate = tmp_path / "false-proof-observed"
    monkeypatch.setenv("LINEAROPT_TEST_PROOF_GATE", str(gate))
    monkeypatch.setattr(hub, "_child", forged_child)
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10}],
        parts=[{"code": "A", "length_mm": 6, "quantity": 3}, {"code": "B", "length_mm": 1, "quantity": 1}],
        objectives=["stock_count"]))
    def observed(event):
        if event.get("stage") == "ATTEMPT" and event.get("solver") == "exact":
            gate.write_text("observed")
    result = hub.run(cp, mode="portfolio", requested=["exact", "highs"], time_limit=2, on_event=observed)
    attempts = {a["solver"]: a for a in result["attempts"]}
    assert gate.exists()
    assert attempts["exact"].get("objective") == [4], attempts
    assert attempts["highs"]["outcome"] == "optimal"  # not stopped by the forged proof
    assert result["status"] == "GLOBAL_OPTIMAL" and result["kpis"]["stock_count"] == 3


def certified_first_child(solver, cp, budget, incumbent, injection, queue, mem_mb=None, parent_pid=None):
    if solver == "highs":
        queue.put((solver, "ok", {"status": "optimal", "levels_proven": 1, "plan": [(0, (2,), 1)]}))
    else:
        # Intentionally pending until the parent terminates a legitimately lost race.
        while True:
            time.sleep(0.02)


def test_independently_certified_winner_may_stop_a_pending_solver(monkeypatch):
    monkeypatch.setattr(hub, "_child", certified_first_child)
    result = hub.run(problem(), mode="portfolio", requested=["exact", "highs"], time_limit=2)
    attempts = {a["solver"]: a for a in result["attempts"]}
    assert attempts["highs"]["outcome"] == "optimal"
    assert attempts["exact"]["outcome"] == "stopped" and "objective" not in attempts["exact"]
    assert result["status"] == "GLOBAL_OPTIMAL" and certification.verify_result(problem(), result)


def test_contradictory_solver_optima_are_not_aggregated_as_proof():
    cp = problem()
    result = hub.finalize(cp, [candidate(cp, [(0, (1,), 2)], 1), candidate(cp, [(0, (2,), 1)], 1, "highs")])
    assert result["status"] == "GLOBAL_OPTIMAL"
    assert any("contradicted" in d for d in result["diagnostics"])
    assert certification.verify_result(cp, result)


def test_solver_objective_values_never_replace_exact_primal_recomputation():
    cp = problem()
    attempt, primal, _ = hub.inspect_evidence(cp, "highs", {"status": "optimal", "levels_proven": 1,
        "plan": [(0, (2,), 1)], "objective": [0]})
    assert attempt["reported_objective_rejected"] and attempt["objective"] == [1]
    result = hub.finalize(cp, [primal])
    assert result["kpis"]["stock_count"] == 1 and result["objective_vector"][0]["value"] == 1


def test_unknown_solver_status_cannot_expose_opaque_payload_text():
    import presentation
    attempt, primal, _ = hub.inspect_evidence(problem(), "exact", {"status": "opaque confidential financial diagnostic"})
    projected = presentation.result({"attempts": [attempt]}, False)
    assert primal is None and attempt["outcome"] == "error"
    assert "opaque confidential" not in json.dumps(projected)


def test_later_objective_requires_the_exact_proven_prefix():
    cp = canonicalize(ProblemIn(stocks=[{"code": "A", "length_mm": 10, "unit_cost": 1}, {"code": "B", "length_mm": 12, "unit_cost": 1}],
        parts=[{"code": "P", "length_mm": 4, "quantity": 2}], rules={"min_remnant_mm": 1}, objectives=["material_cost", "reusable_remnant"]))
    si = next(i for i,s in enumerate(cp["stocks"]) if s["code"] == "A")
    result = hub.finalize(cp, [candidate(cp, [(si, (2,), 1)], 2, "highs")])
    assert result["status"] == "FEASIBLE_NOT_PROVEN"
    assert [o["proven"] for o in result["objective_vector"]] == [True, False]
    assert result["certification"]["level_records"][0]["conditioned_on"] == []
    bad = deepcopy(result)
    bad["objective_vector"][1]["proven"] = True
    with pytest.raises(certification.Uncertified):
        certification.verify_result(cp, bad)


def test_incomplete_pattern_ip_optimum_is_not_a_canonical_optimum(monkeypatch):
    cp = problem()
    monkeypatch.setattr(adapter_highs, "enumerate_patterns", lambda *a: [(0, (1,))])
    payload = adapter_highs.solve(cp, 2)
    assert payload["status"] == "optimal" and payload["plan"] == [(0, (1,), 2)]
    _, primal, _ = hub.inspect_evidence(cp, "highs", payload)
    assert hub.finalize(cp, [primal])["status"] == "FEASIBLE_NOT_PROVEN"


@pytest.mark.parametrize("size", [2, 14])
def test_uncertified_infeasibility_is_never_published(size):
    cp = problem(quantity=size)
    att, primal, _ = hub.inspect_evidence(cp, "highs", {"status": "infeasible", "basis": "trust me"})
    assert primal is None
    result = hub.finalize(cp, [], {"attempts": [att], "diagnostics": [], "limitations": []})
    assert result["status"] == "UNKNOWN"


@pytest.mark.parametrize("failure", ["error", "crashed", "timeout"])
def test_interrupted_or_memory_failed_solver_has_no_mathematical_proof(failure):
    result = hub.finalize(problem(quantity=14), [], {"attempts": [{"solver": "exact", "outcome": failure,
        "error": "MemoryError" if failure == "error" else "execution stopped", "levels_proven": 1}],
        "diagnostics": [], "limitations": []})
    assert result["status"] == "FAILED"
    assert result["certification"]["levels_proven"] == 0


def test_genuine_exact_model_optimum_is_unproven_without_independent_certificate():
    from optimization import exact_engine
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10}],
        parts=[{"code": "A", "length_mm": 6, "quantity": 7}, {"code": "B", "length_mm": 5, "quantity": 7}],
        objectives=["distinct_patterns", "stock_count"]))
    payload = exact_engine.solve(cp, 2)
    assert payload["status"] == "optimal" and payload["levels_proven"] == 2
    _, primal, _ = hub.inspect_evidence(cp, "exact", payload)
    result = hub.finalize(cp, [primal])
    assert result["status"] == "FEASIBLE_NOT_PROVEN"
    assert result["certification"]["levels_proven"] == 0
    assert [o["value"] for o in result["objective_vector"]] == [2, 14]


@pytest.mark.parametrize("field", ["objective", "kpi", "bound", "flag", "guarantee", "fixation"])
def test_final_storage_gate_rejects_modified_result_metadata(field):
    cp = problem(("stock_count", "material_cost"))
    result = hub.finalize(cp, [candidate(cp, [(0, (2,), 1)], 2)])
    if field == "objective": result["objective_vector"][0]["value"] += 1
    elif field == "kpi": result["kpis"]["material_cost"] = True
    elif field == "bound": result["bounds"]["lower"] += 1
    elif field == "flag": result["objective_vector"][0]["proven"] = False
    elif field == "guarantee": result["certification"]["guarantee"] = "trust me"
    elif field == "fixation": result["certification"]["level_records"][1]["conditioned_on"][0]["normalized_value"] += 1
    with pytest.raises(certification.Uncertified): certification.verify_result(cp, result)


def test_floating_magnitude_guard_uses_total_demand():
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10, "unit_cost": 1000000000}],
        parts=[{"code": "A", "length_mm": 1, "quantity": 30000}, {"code": "B", "length_mm": 1, "quantity": 30000}],
        objectives=["material_cost"]))
    assert adapter_highs.solve(cp, 1)["status"] == "incompatible"


def test_column_generation_does_not_claim_a_remnant_scrap_bound():
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10}], parts=[{"code": "P", "length_mm": 4, "quantity": 1}],
        rules={"min_remnant_mm": 1}, objectives=["scrap_length"]))
    assert adapter_cg.solve(cp, 1)["status"] == "incompatible"


def test_offline_certificate_cli_verifies_without_echoing_private_data(tmp_path):
    cp = problem()
    result = hub.finalize(cp, [candidate(cp, [(0, (2,), 1)], 1)])
    path = tmp_path / "private-synthetic-proof.json"
    path.write_text(json.dumps({"canonical": cp, "result": result}))
    path.chmod(0o600)
    cli = Path(__file__).resolve().parents[1] / "scripts" / "verify_optimization_certificate.py"
    env = {"PATH": "/usr/bin:/bin"}
    proc = subprocess.run([sys.executable, str(cli), str(path)], env=env, capture_output=True, text=True, timeout=10)
    assert proc.returncode == 0 and proc.stdout == "PASS: exact primal and stated proof guarantee verified\n"
    result["objective_vector"][0]["value"] += 1
    path.write_text(json.dumps({"canonical": cp, "result": result}))
    proc = subprocess.run([sys.executable, str(cli), str(path)], env=env, capture_output=True, text=True, timeout=10)
    assert proc.returncode == 1 and "canonical" not in proc.stdout and not proc.stderr


def test_real_packing_infeasibility_needs_complete_branch_certificate():
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10, "quantity": 2}],
        parts=[{"code": "P", "length_mm": 6, "quantity": 3}], objectives=["stock_count"]))
    assert certification.necessary_infeasibility(cp) is None
    result = hub.finalize(cp, [])
    assert result["status"] == "PROVEN_INFEASIBLE" and certification.verify_result(cp, result)


@pytest.mark.parametrize("tamper", ["hash", "objective_order", "missing_branch", "overstated", "false_infeasible", "boolean", "duplicate", "pattern_count"])
def test_bellman_certificate_rejects_forged_evidence(tamper):
    cp = problem(("stock_count", "material_cost"))
    certificate = json.loads(json.dumps(certification.enumerated_certificate(cp)))
    if tamper == "hash": certificate["canonical_hash"] = "incorrect"
    elif tamper == "objective_order": certificate["objectives"].reverse()
    elif tamper == "missing_branch": certificate["states"].pop()
    elif tamper == "overstated": certificate["states"][0][3][0] += 1; certificate["root_value"][0] += 1
    elif tamper == "false_infeasible": certificate["states"][0][3] = certificate["root_value"] = None
    elif tamper == "boolean": certificate["states"][0][3][0] = True
    elif tamper == "duplicate": certificate["states"].append(deepcopy(certificate["states"][0]))
    elif tamper == "pattern_count": certificate["pattern_count"] -= 1
    with pytest.raises(certification.Uncertified): certification.check_certificate(cp, certificate)


@pytest.mark.parametrize("vector", [[float("nan")], [float("inf")], [], [1, 2], ["price"], [True]])
def test_invalid_dual_vectors_cannot_create_bounds(vector):
    cp = problem()
    proof = certification.certify(cp, (2,), {"untrusted": {"stock_count": vector}})
    assert proof["levels_proven"] == 0 and proof["primary_lower"] == 1


def test_false_farley_value_and_wrong_objective_are_rejected():
    cp = problem()
    proof = {"format": "farley/v1", "canonical_hash": cp["hash"], "objective": "stock_count", "profits": [1], "value": 99}
    with pytest.raises(certification.Uncertified): certification.check_certificate(cp, proof)
    assert bounds.certify(cp, "unregistered", [1]) is None
    assert bounds.certify(cp, "stock_count", [True]) is None
    assert bounds.certify(cp, "stock_count", []) is None


@pytest.mark.parametrize("plan", [[(0, (True,), 2)], [(0, (1.0,), 2)], [(0, (-1,), 1)], [(True, (2,), 1)], [(0, (2,), True)], [(0, (2,), 1.0)], [(0, (2, 0), 1)], [(0, (10000000,), 1)], None, "not a plan"])
def test_invalid_raw_primal_is_rejected(plan):
    _, primal, _ = hub.inspect_evidence(problem(), "exact", {"status": "optimal", "levels_proven": 1, "plan": plan})
    assert primal is None


@pytest.mark.parametrize("tamper", ["float_start", "bool_length", "bool_reps", "wrong_units", "counts", "metric", "shape"])
def test_published_primal_verifier_uses_strict_exact_arithmetic(tamper):
    cp = problem()
    plan = hub.publish(cp, [(0, (2,), 1)])
    p = plan["patterns"][0]
    if tamper == "float_start": p["segments"][0]["start"] = 0.0
    elif tamper == "bool_length": p["segments"][0]["length"] = True
    elif tamper == "bool_reps": p["repetitions"] = True
    elif tamper == "wrong_units": plan["units"] = "mm"
    elif tamper == "counts": p["counts"] = {"P": 1}
    elif tamper == "metric": p["metrics"]["cost"] += 1
    elif tamper == "shape": plan["patterns"][0] = None
    assert not verifier.verify_plan(cp, plan)["valid"]


def test_distinct_patterns_ignore_row_splitting_and_piece_order():
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10}],
        parts=[{"code": "A", "length_mm": 4, "quantity": 2}, {"code": "B", "length_mm": 3, "quantity": 2}], objectives=["distinct_patterns"]))
    raw = [(0, (1, 1), 1), (0, (1, 1), 1)]
    plan = hub.publish(cp, raw)
    plan["patterns"][1]["segments"] = [{"kind": "part", "part": "B", "start": 0, "length": 300},
        {"kind": "part", "part": "A", "start": 300, "length": 400}, {"kind": "scrap", "start": 700, "length": 300}]
    report = verifier.verify_plan(cp, plan)
    assert report["valid"] and report["objective_values"]["distinct_patterns"] == 1
    assert physical.objective_values(cp, raw)["distinct_patterns"] == 1


def test_duplicate_upper_constraints_preserve_strongest_requirement():
    p = ProblemIn(stocks=[{"code": "S", "length_mm": 10}], parts=[{"code": "P", "length_mm": 1, "quantity": 3}],
        constraints=[{"type": "max_pieces_per_pattern", "value": 1}, {"type": "max_pieces_per_pattern", "value": 3}])
    assert canonicalize(p)["constraints"]["max_pieces_per_pattern"] == 1


@pytest.mark.parametrize("node_limit", [0, 4])
def test_bound_search_huge_multiplicity_has_bounded_stack(node_limit):
    upper, exact, vector = bounds.knapsack_upper([7, 3], [2, 1], [10**12, 10**12], 10**8, node_limit=node_limit)
    assert upper == 350000000
    assert sum(w * q for w, q in zip([2, 1], vector)) <= 10**8
    if node_limit == 0:
        assert not exact


def test_all_six_objectives_with_empty_demand_are_exactly_zero():
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 10}], parts=[{"code": "P", "length_mm": 1, "quantity": 0}],
        objectives=list(certification.OBJECTIVES)))
    result = hub.run(cp)
    assert result["status"] == "GLOBAL_OPTIMAL" and all(v["value"] == 0 and v["proven"] for v in result["objective_vector"])


def test_certification_checks_are_active_under_python_optimization():
    code = "from optimization.certification import *\ntry:\n validate_snapshot({})\nexcept Uncertified:\n print('REJECTED')\nelse:\n raise SystemExit(1)"
    env = {"PATH": "/usr/bin:/bin", "PYTHONPATH": str(Path(__file__).resolve().parents[1])}
    completed = subprocess.run([sys.executable, "-O", "-c", code], env=env, capture_output=True, text=True, timeout=10)
    assert completed.returncode == 0 and completed.stdout.strip() == "REJECTED"


def test_certificate_payload_remains_private_without_financial_permission():
    import presentation
    from types import SimpleNamespace
    result = hub.finalize(problem(), [candidate(problem(), [(0, (2,), 1)], 1)])
    projected = presentation.result(result, False)
    assert set(projected["certification"]) == {"version", "guarantee", "levels_proven"}
    assert "canonical_hash" not in json.dumps(projected) and "profits" not in json.dumps(projected)


@pytest.mark.parametrize("role", ["owner", "operator"])
@pytest.mark.parametrize("path", ["/api/jobs/job-A", "/api/jobs", "/api/projects/project-A"])
def test_historical_false_proof_labels_are_not_republished_or_rewritten(api, role, path):
    original = api.db.jobs.find_one({"id": "job-A"})
    response = api.client.get(path, headers=api.headers(role))
    assert response.status_code == 200
    payload = response.json()
    if path == "/api/jobs/job-A":
        assert payload["result_status"] == payload["result"]["status"] == "FEASIBLE_NOT_PROVEN"
        assert not any(o["proven"] for o in payload["result"]["objective_vector"])
        assert payload["result"]["legacy_solver_reported_status"] == "GLOBAL_OPTIMAL"
    elif path == "/api/jobs":
        assert next(j for j in payload["items"] if j["id"] == "job-A")["result_status"] == "FEASIBLE_NOT_PROVEN"
    else:
        assert next(j for j in payload["jobs"] if j["id"] == "job-A")["result_status"] == "FEASIBLE_NOT_PROVEN"
    if role == "operator":
        no_money(payload)
    assert api.db.jobs.find_one({"id": "job-A"}) == original


def test_historical_infeasibility_without_certificate_is_a_report_not_a_proof(api):
    api.db.jobs.update_one({"id": "job-A"}, {"$set": {"result.status": "PROVEN_INFEASIBLE", "result_status": "PROVEN_INFEASIBLE"}})
    response = api.client.get("/api/jobs/job-A", headers=api.headers("owner"))
    assert response.status_code == 200 and response.json()["result_status"] == "UNKNOWN"
    assert response.json()["result"]["legacy_solver_reported_status"] == "PROVEN_INFEASIBLE"
