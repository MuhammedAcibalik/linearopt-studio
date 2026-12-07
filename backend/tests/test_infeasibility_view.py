"""Product explanations share the existing independent proof boundary."""
from copy import deepcopy

import pytest

from infeasibility_view import explain_infeasibility
from test_authorization import api, mongo_store  # noqa: F401
from test_infeasibility_replay import model, p, s, snapshot
from optimization import hub


CASES = [
    (model([s("S", 1000)], [p("LONG", 990, 2)], rules={"kerf_mm": 3, "head_trim_mm": 8, "tail_trim_mm": 7}),
     {"reason": "part_exceeds_usable_stock", "minimum_stock_length_units": 101100,
      "maximum_usable_stock_length_units": 97900, "minimum_unmet_count": 2}),
    (model([s("S", 1000, material="AL6063")], [p("MISSING", 600, 3, material="S235")]),
     {"reason": "no_available_compatible_stock", "material": "S235", "compatible_stocks": []}),
    (model([s("S", 1000, 2)], [p("FINITE", 600, 3)]),
     {"reason": "finite_piece_capacity", "maximum_fulfillable_count": 2, "minimum_unmet_count": 1}),
]


@pytest.mark.parametrize("raw,expected", CASES)
def test_independently_verified_explanations(raw, expected):
    canonical = snapshot(raw)
    result = hub.run(canonical, time_limit=1)
    explanation = explain_infeasibility(canonical, result)
    assert explanation is not None and explanation["schema_version"] == "lo-infeasibility-explanation/1"
    assert {k: explanation[k] for k in expected} == expected
    assert "cost" not in str(explanation)


@pytest.mark.parametrize("change", ["unknown_format", "invalid_hash", "missing_proof", "forged_count",
                                    "infeasible_with_plan", "inapplicable_canonical_shape"])
def test_untrusted_payload_cannot_publish_proof(api, change):
    canonical = snapshot(CASES[2][0])
    result = hub.run(canonical, time_limit=1)
    valid = deepcopy(result)
    certificate = result["certification"]["certificates"][0]
    if change == "unknown_format":
        certificate["format"] = "necessary/v99"
    elif change == "invalid_hash":
        certificate["canonical_hash"] = "0" * 64
    elif change == "missing_proof":
        result.pop("certification")
    elif change == "forged_count":
        certificate["capacity"] = 1
    elif change == "infeasible_with_plan":
        result["plan"] = {"patterns": [{"do_not_export": True}]}
    else:
        canonical.pop("parts")
    patch = {"result": result, "result_status": "PROVEN_INFEASIBLE", "canonical": canonical,
             "problem_hash": canonical["hash"]}
    api.db.jobs.update_one({"id": "job-A"}, {"$set": patch})
    for path in ("/api/jobs/job-A", "/api/jobs/job-A/status"):
        response = api.client.get(path, headers=api.headers())
        assert response.status_code == 200, response.json()
        assert response.json()["result"]["status"] == "UNKNOWN"
        assert "infeasibility" not in response.json()["result"]
        assert "legacy_solver_reported_status" not in response.json()["result"]
        assert "do_not_export" not in response.text
    jobs = api.client.get("/api/jobs", headers=api.headers()).json()["items"]
    assert next(job for job in jobs if job["id"] == "job-A")["result_status"] == "UNKNOWN"
    project = api.client.get("/api/projects/project-A", headers=api.headers()).json()
    assert next(job for job in project["jobs"] if job["id"] == "job-A")["result_status"] == "UNKNOWN"
    assert api.client.get("/api/jobs/job-A/cutting-list.csv", headers=api.headers()).status_code == 409
    if change != "inapplicable_canonical_shape":
        api.db.jobs.update_one({"id": "job-A"}, {"$set": {"result": valid}})
        response = api.client.get("/api/jobs/job-A/status", headers=api.headers())
        assert response.status_code == 200
        assert response.json()["result"]["infeasibility"]["minimum_unmet_count"] == 1
    for suffix in ("/status", "/patterns"):
        assert api.client.get("/api/jobs/job-A" + suffix, headers=api.headers("foreign", "B")).status_code == 404
