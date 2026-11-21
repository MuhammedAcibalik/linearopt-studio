"""Measure the current buffered job reply using a supported, verified synthetic plan."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from bson import BSON
from fastapi.responses import JSONResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from execution_process import MAX_RESULT_BYTES
from optimization import certification, hub
from optimization.canonical import ProblemIn, canonicalize
import presentation


def measure():
    types, offsets = 512, 12
    material = "M" * 64
    request = ProblemIn(
        stocks=[{"code": "S" * 64, "material": material, "length_mm": 1000}],
        parts=[{"code": f"P{i:04}-" + "x" * 58, "material": material,
                "length_mm": 470, "quantity": offsets * 2} for i in range(types)],
        rules={"kerf_mm": 4, "head_trim_mm": 12, "tail_trim_mm": 8, "min_remnant_mm": 200},
        objectives=["stock_count"],
    )
    cp = canonicalize(request)
    plan = []
    for offset in range(1, offsets + 1):
        for i in range(types):
            cuts = [0] * types
            cuts[i] = cuts[(i + offset) % types] = 1
            plan.append((0, tuple(cuts), 1))
    attempt, candidate, _ = hub.inspect_evidence(cp, "exact", {"status": "feasible", "plan": plan})
    if candidate is None:
        raise RuntimeError("Synthetic plan independently rejected")
    result = hub.finalize(cp, [candidate])
    if not certification.verify_result(cp, result):
        raise RuntimeError("Synthetic receipt independently rejected")
    job = {"id": "synthetic", "org_id": "synthetic", "name": "managed envelope probe",
           "state": "COMPLETED", "input": request.model_dump(mode="json"), "result": result,
           "result_status": result["status"], "canonical": cp, "problem_hash": cp["hash"]}
    owner = SimpleNamespace(can=lambda permission: permission == "cost:read")
    worker_bytes = len(json.dumps({"result": result}).encode())
    if worker_bytes > MAX_RESULT_BYTES:
        raise RuntimeError("Probe would exceed the current worker envelope")
    return {"canonical_hash": cp["hash"], "part_types": types, "patterns": len(plan),
            "proof": result["status"], "verified": attempt["verified"],
            "worker_json_bytes": worker_bytes, "worker_limit_bytes": MAX_RESULT_BYTES,
            "bson_job_bytes": len(BSON.encode(job)),
            "privileged_http_body_bytes": len(JSONResponse(presentation.job(job, owner)).body)}


if __name__ == "__main__":
    print(json.dumps(measure(), sort_keys=True))
