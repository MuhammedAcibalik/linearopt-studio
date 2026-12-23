"""Local HTTP, real MongoDB and Worker round-trip with opt-in and rollback."""
import os
from uuid import uuid4

import httpx

from optimization import solver_process as sp
from recovery_integrity import verify_stored_result
from test_authorization import api, mongo_store, no_money
from test_task021 import problem
from test_worker_reliability import (process, start_api_process, stop_worker, store, wait_for,
                                     wait_for_admission_release)


def test_task021_worker_rollback_and_revision(api, store):
    server, url = start_api_process(api)
    worker = None
    try:
        with httpx.Client(base_url=url, timeout=12) as client:
            seen = []
            for engine in (*sp.AMI_RESEARCH_MODES, sp.EXACT_021R3_RESEARCH_MODE, sp.EXACT_021R2_RESEARCH_MODE, sp.EXACT_021R_RESEARCH_MODE, sp.EXACT_021_RESEARCH_MODE, sp.EXACT_P06R_RESEARCH_MODE):
                headers = {**api.headers(), "Idempotency-Key": str(uuid4())}
                data = problem()
                if engine in sp.AMI_RESEARCH_MODES:
                    data = dict(stocks=[dict(code="X", length_mm=91, quantity=3, unit_cost=1),
                                        dict(code="Y", length_mm=91, unit_cost=2)],
                                parts=[dict(code=c, length_mm=45, quantity=7) for c in ("P001", "P002")],
                                rules=dict(kerf_mm=1), objectives=["stock_count", "material_cost", "distinct_patterns"])
                body = dict(problem=data, mode="exact", time_limit_s=4, solvers=["exact"])
                job = client.post("/api/jobs", json=body, headers=headers)
                assert job.status_code == 201
                jid = job.json()["id"]
                assert client.post("/api/jobs", json=body, headers=headers).json()["id"] == jid
                worker = process(api, "worker", {"org_id": "A", "id": jid},
                                 execution_env={sp.EXACT_RESEARCH_ENV: engine})
                assert worker.stdout.readline().strip() == "READY"
                doc = wait_for(store, jid, lambda j: j["state"] in ("COMPLETED", "FAILED"), timeout=18)
                assert doc["state"] == "COMPLETED"
                result = doc["result"]
                assert doc["problem_hash"] == result["problem_hash"] and result["solution_hash"]
                assert doc["execution_metrics"]["orphans_remaining"] == 0
                if "LINEAROPT_CGROUP_ROOT" in os.environ:
                    assert doc["execution_metrics"]["hard_memory_enforced"] is True
                    assert doc["execution_metrics"]["isolation_mode"] == "cgroup_v2"
                    assert doc["execution_metrics"]["hard_memory_peak_bytes"] > 0
                    assert doc["execution_metrics"]["oom_kills"] == 0
                assert verify_stored_result(doc["canonical"], result)
                path = "/api/jobs/" + jid
                status = client.get(path + "/status", headers=api.headers()).json()
                revision = status["result_revision"]
                assert revision and result["verification"]["valid"]
                assert client.get(path, headers=api.headers("foreign", "B")).status_code == 404
                if engine in sp.TIMED_RESEARCH_MODES:
                    clock = result["timings"]["runtime_021r"]
                    worker_clock = doc["execution_metrics"]["runtime_021r"]
                    assert clock["execution_deadline"] == worker_clock["worker_deadline"]
                    assert clock["execution_verify_end"] <= worker_clock["cleanup_end"] <= worker_clock["publication_start"]
                if engine in sp.AMI_RESEARCH_MODES:
                    assert result["status"] == "GLOBAL_OPTIMAL"
                    kinds = [c["format"] for c in result["certification"]["certificates"]]
                    assert "ordered-pattern/v1" in kinds
                    assert ("ordered-marginals/v1" in kinds) == (engine in sp.MARGINAL_RESEARCH_MODES)
                elif engine in (sp.EXACT_021_RESEARCH_MODE, *sp.TIMED_RESEARCH_MODES):
                    assert result["status"] == "GLOBAL_OPTIMAL"
                    assert result["strategy"]["balanced_fill"]["joins"] == 1
                    assert result["certification"]["levels_proven"] == 3
                    assert any(w["format"] == "support-cover/v2" for w in result["certification"]["certificates"])
                else:
                    assert "balanced_fill" not in result["strategy"]
                    assert "p06r" in next(a["version"] for a in result["attempts"] if a["solver"] == "exact")
                seen.append((path, revision))
                wait_for_admission_release(store, doc)
                stop_worker(worker)
                worker = None
            for path, revision in seen:
                args = {"revision": revision}
                assert client.get(path + "/input", params={**args, "limit": 2, "part_offset": 2},
                                  headers=api.headers()).status_code == 200
                page = client.get(path + "/patterns", params={**args, "q": "P001"}, headers=api.headers("viewer"))
                assert page.status_code == 200 and page.json()["total"] >= 1
                no_money(page.json())
                for suffix in ("/cutting-list.csv", "/cutting-report.xlsx", "/cutting-report.pdf"):
                    reply = client.get(path + suffix, params=args, headers=api.headers())
                    assert reply.status_code == 200 and reply.content
                    assert client.get(path + suffix, params={"revision": "0"*24}, headers=api.headers()).status_code == 409
                    assert client.get(path + suffix, params=args, headers=api.headers("foreign", "B")).status_code == 404
    finally:
        if worker:
            stop_worker(worker)
        stop_worker(server)
