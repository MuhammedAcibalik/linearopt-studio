"""3,072 exhaustive instances, all objective sequences, >1,000 CP-SAT-compatible cases."""
from collections import Counter
import json
import multiprocessing as mp
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from independent_cutting_oracle import CASE_COUNT, OBJECTIVES, SEQUENCES, case, solve
from mathematical_solver_process import run
from optimization import certification, hub
from optimization.canonical import ProblemIn, canonicalize


@pytest.fixture(scope="module")
def checked_cases():
    outcomes = []
    for i in range(CASE_COUNT):
        raw = case(i)
        outcomes.append((canonicalize(ProblemIn(**raw)), solve(raw)))
    assert len({tuple(case(i)["objectives"]) for i in range(CASE_COUNT)}) == len(SEQUENCES) == 1956
    assert sum(set(cp["objectives"]) <= hub.SOLVERS["ortools"]["objectives"] for cp, _ in outcomes) >= 1000
    return outcomes


@pytest.fixture(scope="module")
def solver_results(checked_cases):
    ctx = mp.get_context("spawn")
    processes, pipes, results = {}, {}, {}
    # Spawned children inherit only noncredential settings. The environment is
    # temporarily replaced in the test parent before spawn, then restored.
    old = dict(os.environ)
    try:
        os.environ.clear()
        os.environ.update(PATH=old.get("PATH", "/usr/bin:/bin"), OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1", NUMEXPR_NUM_THREADS="1")
        for solver in ("exact", "ortools", "highs", "cg"):
            parent, child = ctx.Pipe()
            process = ctx.Process(target=run, args=(child, solver, os.getpid()))
            process.start(); child.close()
            processes[solver], pipes[solver] = process, parent
    finally:
        os.environ.clear(); os.environ.update(old)
    counts, resource_metrics = Counter(), {}
    try:
        for number, (cp, expected) in enumerate(checked_cases):
            row = {}
            for pipe in pipes.values():
                pipe.send(cp)
            for solver, pipe in pipes.items():
                assert pipe.poll(15), f"isolated solver timed out: {solver}, case {number}"
                row[solver] = pipe.recv()
                counts[solver + ":" + row[solver]["status"]] += 1
            results[number] = row
        yield results
    finally:
        for solver, pipe in pipes.items():
            if processes[solver].is_alive():
                pipe.send(None)
                if pipe.poll(3):
                    resource_metrics[solver] = pipe.recv()
            pipe.close()
        for process in processes.values():
            process.join(3)
            if process.is_alive():
                process.kill(); process.join(3)
        report = os.environ.get("MATH_ORACLE_EVIDENCE_PATH")
        if report:
            Path(report).write_text(json.dumps({"instances": CASE_COUNT, "objective_sequences": len(SEQUENCES),
                "feasible_instances": sum(expected["key"] is not None for _, expected in checked_cases),
                "infeasible_instances": sum(expected["key"] is None for _, expected in checked_cases),
                "adapter_outcomes": dict(counts), "isolated_adapter_resources": resource_metrics}, indent=2) + "\n")


@pytest.mark.parametrize("number", range(CASE_COUNT))
@pytest.mark.parametrize("solver", ["exact", "ortools", "highs", "cg", "hub"])
def test_all_adapters_and_hub_against_individual_piece_oracle(number, solver, checked_cases, solver_results):
    cp, expected = checked_cases[number]
    row = solver_results[number]
    if solver != "hub":
        payload = row[solver]
        incompatible = set(cp["objectives"]) - hub.SOLVERS[solver]["objectives"] or set(cp["constraints"]) - hub.SOLVERS[solver]["constraints"]
        if incompatible:
            assert payload["status"] == "incompatible"
            pytest.skip("explicit adapter incompatibility: objective/constraint contract")
        assert payload["status"] in ("optimal", "feasible", "infeasible", "unknown")
        _, candidate, _ = hub.inspect_evidence(cp, solver, payload)
        if payload.get("plan") is not None:
            assert candidate is not None, "adapter returned an invalid primal plan"
        if expected["key"] is None:
            assert candidate is None and payload["status"] in ("infeasible", "unknown")
        else:
            if solver != "cg":
                assert candidate is not None and candidate["key"] == expected["key"]
            if candidate:
                assert candidate["key"] >= expected["key"]
                if payload["status"] == "optimal":
                    assert candidate["key"] == expected["key"]
        return
    candidates, attempts, duals = [], [], {}
    for source, payload in row.items():
        att, candidate, ys = hub.inspect_evidence(cp, source, payload)
        attempts.append(att)
        if candidate:
            candidates.append(candidate)
        if ys:
            duals[source] = ys
    result = hub.finalize(cp, candidates, {"attempts": attempts, "diagnostics": [], "limitations": []}, duals)
    assert certification.verify_result(cp, result)
    if expected["key"] is None:
        assert result["status"] == "PROVEN_INFEASIBLE"
    else:
        actual = tuple(-o["value"] if o["key"] == "reusable_remnant" else o["value"] for o in result["objective_vector"])
        assert actual == expected["key"]
        assert result["status"] == "GLOBAL_OPTIMAL"
        assert all(o["proven"] for o in result["objective_vector"])
        for o, bound in result["certified_bounds"].items():
            value = expected["values"][o]
            assert bound <= (-value if o == "reusable_remnant" else value)
