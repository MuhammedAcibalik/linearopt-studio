"""Independent review: malformed result envelopes must never bypass replay."""
from copy import deepcopy
import hashlib
import json

import pytest

from optimization import certification, verifier


def fixture():
    cp = {"schema": "lo-canonical/1.0", "policy": "lo-cut/1.0", "scale": 100, "currency": "TRY",
          "rules": {"k": 0, "h": 0, "t": 0, "rmin": 0},
          "stocks": [{"code": "S", "material": "M", "L": 1000, "W": 1000, "C": 1000,
                      "avail": None, "cost": 100}],
          "parts": [{"code": "P", "material": "M", "l": 500, "w": 500, "d": 2}],
          "objectives": ["stock_count"], "constraints": {}}
    cp["hash"] = hashlib.sha256(json.dumps(cp, sort_keys=True).encode()).hexdigest()
    # A physically valid but suboptimal two-bar plan; a single bar suffices.
    plan = {"units": "0.01mm", "patterns": [{"stock": "S", "repetitions": 2,
        "segments": [{"kind": "part", "part": "P", "start": 0, "length": 500},
                     {"kind": "scrap", "start": 500, "length": 500}]}]}
    report = verifier.verify_plan(cp, plan)
    assert report["valid"] and report["objective_values"]["stock_count"] == 2
    result = {"status": "FEASIBLE_NOT_PROVEN", "plan": plan,
              "objective_vector": [{"key": "stock_count", "value": 2, "proven": True}],
              "kpis": report["objective_values"]}
    return cp, result


@pytest.mark.parametrize("status", ["GLOBAL_OPTIMAL", "PROVEN_INFEASIBLE"])
@pytest.mark.parametrize("proof", [{}, None, [], False])
def test_proof_claim_without_plan_or_receipt_rejected(status, proof):
    cp, _ = fixture()
    with pytest.raises(certification.Uncertified):
        certification.verify_result(cp, {"status": status, "certification": deepcopy(proof)})


@pytest.mark.parametrize("status", ["GLOBAL_OPTIMAL", "FEASIBLE_NOT_PROVEN", "PROVEN_INFEASIBLE", "UNKNOWN", "FAILED", "CANCELLED"])
def test_valid_geometry_does_not_authorize_empty_certificate(status):
    cp, result = fixture()
    result.update(status=status, certification={})
    with pytest.raises(certification.Uncertified):
        certification.verify_result(cp, result)


@pytest.mark.parametrize("proof", [{}, [], False, {"version": "future", "certificates": []},
    {"version": "lo-certifier/1.1"}, {"version": "lo-certifier/1.1", "certificates": []},
    {"version": "lo-certifier/1.1", "certificates": {}}, {"version": "lo-certifier/1.0", "certificates": []}])
def test_malformed_optional_receipt_rejected(proof):
    cp, _ = fixture()
    with pytest.raises(certification.Uncertified):
        certification.verify_result(cp, {"status": "UNKNOWN", "certification": deepcopy(proof)})


@pytest.mark.parametrize("status", ["UNKNOWN", "FAILED", "CANCELLED"])
def test_no_plan_nonclaim_may_omit_certificate(status):
    cp, _ = fixture()
    assert certification.verify_result(cp, {"status": status})
