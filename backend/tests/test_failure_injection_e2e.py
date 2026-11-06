"""Failure injection e2e: external solvers forced to fail must never publish an invalid plan."""
import pytest
from test_api_e2e import SMALL, submit, wait_job


@pytest.mark.parametrize("solvers", [["ortools", "highs"], ["highs"], ["exact", "ortools", "highs"]])
def test_injected_failures(solvers):
    body = {"problem": {**SMALL, "objectives": ["stock_count"]}, "mode": "portfolio", "solvers": solvers,
            "time_limit_s": 20, "inject_failures": {"ortools": "crash", "highs": "invalid_output"}}
    r = submit(body)
    assert r.status_code == 201, r.text
    j = wait_job(r.json()["id"], timeout=90)
    res = j["result"]
    print(solvers, j["result_status"], res.get("best_solver"),
          [(a["solver"], a["outcome"], a.get("verified")) for a in res["attempts"]], res.get("diagnostics"))
    if res.get("plan"):
        assert res["verification"]["valid"] is True
        assert res["best_solver"] not in ("ortools", "highs")
