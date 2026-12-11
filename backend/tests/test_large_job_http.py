"""Exercise the HTTP contract with isolated MongoDB and real locally signed JWTs."""
from copy import deepcopy
import csv
import io
import time
from types import SimpleNamespace

from bson import BSON
from fastapi.responses import JSONResponse
from starlette.requests import Request
import pytest
from urllib3._collections import HTTPHeaderDict

import clerk_auth
from clerk_auth import _client_ip
import presentation
from test_authorization import CENTS, api, financial_job, mongo_store, no_money


@pytest.mark.parametrize("case,count,code_char,threshold", [
    ("moderate", 4050, "x", 4_500_000),
    ("legacy-escaped", 7200, "\x01", 32 * 1024 * 1024),
])
def test_large_result_routes(api, case, count, code_char, threshold, record_property):
    job = financial_job("A", case, "project-A")
    job.pop("idempotency_key")
    job["execution_generation"] = 7
    plan = job["result"]["plan"]
    # Legacy storage envelope. BSON stores a control byte once, JSON escapes it
    # into six bytes per appearance. Exact dimensions remain integer hundredths.
    code = "P" + code_char * 63
    pat = {"id": "", "stock": "S" + code_char * 63, "material": "M" + code_char * 63,
           "stock_length": 100000, "repetitions": 123456789, "counts": {code: 10},
           "metrics": {"cost": CENTS, "kerf": 0, "scrap": 10, "remnant": 0, "parts_len": 99990},
           "segments": [{"kind": "part", "part": code, "start": i * 9999, "length": 9999}
                        for i in range(10)] + [{"kind": "scrap", "start": 99990, "length": 10}]}
    plan["patterns"] = [{**pat, "id": f"P{i:05d}"} for i in range(count)]
    bson_bytes = len(BSON.encode(job))
    assert bson_bytes < 16 * 1024 * 1024
    record_property(f"result_original_bson_bytes_{case}", bson_bytes)
    start = time.monotonic()
    original = len(JSONResponse({"result": {"plan": presentation.plan(plan, True)}}).body)
    record_property(f"result_original_serialization_s_{case}", round(time.monotonic() - start, 4))
    assert original > threshold
    record_property(f"result_original_bytes_{case}", original)
    started = time.monotonic()
    api.db.jobs.insert_one(job)
    record_property(f"result_mongo_write_s_{case}", round(time.monotonic() - started, 4))
    started = time.monotonic()
    assert api.db.jobs.find_one({"org_id": "A", "id": case}, {"result.plan": 1})["result"]["plan"]
    record_property(f"result_mongo_read_s_{case}", round(time.monotonic() - started, 4))
    owner, viewer = api.headers(), api.headers("viewer")
    path = f"/api/jobs/{case}"
    legacy = api.client.get(path, headers=owner)
    assert legacy.status_code == (200 if case == "moderate" else 413)
    if legacy.status_code == 200:
        assert len(legacy.json()["result"]["plan"]["patterns"]) == count
    else:
        for _ in range(2):
            receipt = api.client.post(path + "/cancel?compact=true", headers=owner)
            assert receipt.status_code == 200 and receipt.json()["state"] == "COMPLETED"
            assert "result" not in receipt.json()
    status = api.client.get(path + "/status", headers=viewer)
    assert status.status_code == 200
    assert status.json()["pattern_count"] == count
    assert status.json()["result"].get("plan") is None
    assert len(status.content) < 4096
    no_money(status.json())
    revision = status.json()["result_revision"]
    last = api.client.get(path + "/patterns", params={"revision": revision, "q": f"p{count-1:05d}"},
                          headers=viewer)
    assert last.status_code == 200
    assert [item["id"] for item in last.json()["items"]] == [f"P{count-1:05d}"]
    assert last.json()["total"] == 1 and last.json()["result_revision"] == revision
    record_property(f"last_match_page_bytes_{case}", len(last.content))
    started = time.monotonic()
    input_page = api.client.get(path + "/input", params={"revision": revision}, headers=viewer)
    record_property(f"bounded_input_page_s_{case}", round(time.monotonic() - started, 4))
    record_property(f"bounded_input_page_bytes_{case}", len(input_page.content))
    assert input_page.status_code == 200 and len(input_page.content) < 4096
    assert input_page.headers["cache-control"] == "private, no-store"
    assert input_page.json()["result_revision"] == revision
    assert "result" not in input_page.json() and "canonical" not in input_page.json()
    no_money(input_page.json())
    listing = api.client.get("/api/jobs?compact=true", headers=viewer)
    assert listing.status_code == 200 and original > len(listing.content)
    no_money(listing.json())

    start = time.monotonic()
    owner_first = api.client.get(path + "/patterns", headers=owner)
    record_property(f"managed_first_pattern_page_s_{case}", round(time.monotonic() - start, 4))
    assert owner_first.status_code == 200
    assert owner_first.json()["items"][0]["metrics"]["cost"] == CENTS
    assert owner_first.headers["Cache-Control"] == "private, no-store"
    assert api.client.get(path + "/patterns", headers=api.headers("foreign", "B")).status_code == 404
    assert api.client.get(path + "/patterns?cursor=%24ne", headers=viewer).status_code == 422
    assert api.client.get(path + "/patterns?limit=33", headers=viewer).status_code == 422
    first = api.client.get(path + "/patterns", headers=viewer).json()
    no_money(first)
    assert first["items"][0]["repetitions"] == 123456789
    offset = len(first["items"])
    second = api.client.get(path + "/patterns", params={"cursor": first["next_cursor"]}, headers=viewer)
    assert second.status_code == 200 and second.json()["items"][0]["id"] == f"P{offset:05d}"
    assert second.json()["offset"] == offset
    assert api.client.get("/api/jobs/job-A/patterns", params={"cursor": first["next_cursor"]},
                          headers=viewer).status_code == 409

    # CSV traverses every stored pattern with exact fixed-point physical units.
    with api.client.stream("GET", path + "/cutting-list.csv", headers=viewer) as exported:
        assert exported.status_code == 200 and "content-length" not in exported.headers
        rows = list(csv.DictReader(io.StringIO("".join(exported.iter_text()))))
    assert len(rows) == count
    assert (rows[0]["pattern"], rows[-1]["pattern"]) == ("P00000", f"P{count-1:05d}")
    assert rows[-1]["part_length_mm"] == "99.99" and str(CENTS) not in str(rows[0])


def test_full_plan_search_binds_filter_and_revision(api):
    job = financial_job("A", "search-plan", "project-A")
    job.pop("idempotency_key")
    pattern = job["result"]["plan"]["patterns"][0]
    plan = [{**deepcopy(pattern), "id": f"P{i:03d}"} for i in range(70)]
    for item in plan[-3:]:
        item["stock"] = "LAST[1]"
        item["counts"] = {"PIECE+2": 1}
    plan[-1].pop("counts")
    plan[-1]["segments"][0]["part"] = "PIECE+2"
    job["result"]["plan"]["patterns"] = plan
    api.db.jobs.insert_one(job)
    path = "/api/jobs/search-plan"
    viewer = api.headers("viewer")
    revision = api.client.get(path + "/status", headers=viewer).json()["result_revision"]

    def request(q, **params):
        return api.client.get(path + "/patterns", params={"q": q, "revision": revision, "limit": 2, **params},
                              headers=viewer)

    for q in ("last[1]", "piece+2"):
        first = request(q)
        assert first.status_code == 200 and first.json()["total"] == 3
        assert [row["id"] for row in first.json()["items"]] == ["P067", "P068"]
        cursor = first.json()["next_cursor"]
        second = request(q, cursor=cursor)
        assert second.json()["total"] == 3 and second.json()["offset"] == 2
        assert [row["id"] for row in second.json()["items"]] == ["P069"]
        assert second.json()["next_cursor"] is None
        no_money(second.json())
        assert request("P06", cursor=cursor).status_code == 409
        assert request("", cursor=cursor).status_code == 409
    assert request("P069").json()["total"] == 1
    assert request(".*").json()["items"] == []
    assert request("absent").json()["total"] == 0
    assert request("x" * 65).status_code == 422
    assert request("\x00").status_code == 422
    assert api.client.get(path + "/patterns", params={"q": "P069"}, headers=viewer).status_code == 422
    assert api.client.get(path + "/patterns", params={"q": "P069", "revision": revision},
                          headers=api.headers("foreign", "B")).status_code == 404
    api.db.jobs.update_one({"id": "search-plan"}, {"$inc": {"execution_generation": 1}})
    assert request("last[1]", cursor=cursor).status_code == 409
    assert request("last[1]").status_code == 409
    api.db.jobs.update_one({"id": "search-plan"}, {"$set": {"result.verification.valid": False}})
    assert request("last[1]").status_code == 409


def test_job_input_projects_pages_and_rejects_stale_context(api):
    job = financial_job("A", "paged-input", "project-A")
    job.pop("idempotency_key")
    fingerprint = "a" * 64
    job["problem_hash"] = fingerprint
    job["result"]["problem_hash"] = fingerprint
    job["pricing_status"] = "complete"
    job["input"]["parts"] = [{"code": f"P{i:03d}", "length_mm": "200", "quantity": 1} for i in range(130)]
    job["input"]["stocks"] = [{"code": f"S{i:03d}", "length_mm": "6000", "unit_cost": "42.00"} for i in range(101)]
    api.db.jobs.insert_one(job)
    owner, viewer = api.headers(), api.headers("viewer")
    path = "/api/jobs/paged-input"
    revision = api.client.get(path + "/status", headers=owner).json()["result_revision"]
    params = {"revision": revision, "part_offset": 100, "stock_offset": 50}
    endpoint = path + "/input"
    response = api.client.get(endpoint, params={**params, "problem_hash": fingerprint}, headers=owner)
    assert response.status_code == 200 and len(response.content) < 30_000
    page = response.json()
    status = api.client.get("/api/me", headers=owner).json()
    assert (page["id"], page["org_id"], page["principal_id"]) == ("paged-input", "A", status["user"]["user_id"])
    assert page["part_total"] == 130 and page["stock_total"] == 101
    assert page["part_offset"] == 100 and page["stock_offset"] == 50
    assert (page["parts"][0]["code"], page["parts"][-1]["code"]) == ("P100", "P129")
    assert len(page["stocks"]) == 50 and page["stocks"][0]["unit_cost"] == "42.00"
    assert page["problem_hash"] == fingerprint and page["result_revision"] == revision
    assert "result" not in page and "canonical" not in page and "events" not in page
    plain = api.client.get(endpoint, params=params, headers=viewer)
    assert plain.status_code == 200 and plain.json()["principal_id"] != page["principal_id"]
    no_money(plain.json())
    assert api.client.get(endpoint, params={"problem_hash": fingerprint}, headers=viewer).status_code == 403
    assert api.client.get(endpoint, params={"problem_hash": "b" * 64}, headers=owner).status_code == 409
    assert api.client.get(endpoint, params={"limit": 51}, headers=owner).status_code == 422
    assert api.client.get(endpoint, params=params, headers=api.headers("foreign", "B")).status_code == 404
    assert api.client.get(endpoint, headers=api.headers("foreign", "A")).status_code == 404
    api.db.jobs.update_one({"id": "paged-input"}, {"$inc": {"execution_generation": 1}})
    assert api.client.get(endpoint, params=params, headers=owner).status_code == 409
    api.db.jobs.update_one({"id": "paged-input"}, {"$set": {"result.problem_hash": "f" * 64}})
    assert api.client.get(endpoint, headers=viewer).status_code == 409


def test_page_byte_budget_does_not_skip_the_next_pattern(api):
    job = financial_job("A", "big-patterns", "project-A")
    job.pop("idempotency_key")
    pat = job["result"]["plan"]["patterns"][0]
    pat["segments"][0]["part"] = "x" * (200 * 1024)
    job["result"]["plan"]["patterns"] = [{**deepcopy(pat), "id": str(i)} for i in range(5)]
    api.db.jobs.insert_one(job)
    url = "/api/jobs/big-patterns/patterns"
    first = api.client.get(url, headers=api.headers())
    assert first.status_code == 200 and len(first.content) < 512 * 1024
    assert [p["id"] for p in first.json()["items"]] == ["0", "1"]
    second = api.client.get(url, headers=api.headers(), params={"cursor": first.json()["next_cursor"]})
    assert [p["id"] for p in second.json()["items"]] == ["2", "3"]
    third = api.client.get(url, headers=api.headers(), params={"cursor": second.json()["next_cursor"]})
    assert [p["id"] for p in third.json()["items"]] == ["4"]
    assert third.json()["next_cursor"] is None
    api.db.jobs.update_one({"id": "big-patterns"}, {"$inc": {"execution_generation": 1}})
    assert api.client.get(url, headers=api.headers(), params={"cursor": first.json()["next_cursor"]}).status_code == 409


def test_oversized_individual_pattern_can_be_exported_without_truncation(api):
    job = financial_job("A", "oversized", "project-A")
    job.pop("idempotency_key")
    pattern = job["result"]["plan"]["patterns"][0]
    pattern["material"] = "x" * (4 * 1024 * 1024)
    pattern["repetitions"] = 999999999999
    follow = deepcopy(pattern)
    follow.update(id="P002", material="M")
    job["result"]["plan"]["patterns"].append(follow)
    api.db.jobs.insert_one(job)
    path = "/api/jobs/oversized"
    headers = api.headers("viewer")
    assert api.client.get(path + "/patterns", headers=headers).status_code == 413
    reply = api.client.get(path + "/cutting-list.csv", headers=headers)
    assert reply.status_code == 200
    rows = list(csv.DictReader(io.StringIO(reply.text)))
    assert [(r["pattern"], r["repetitions"]) for r in rows] == [
        ("P001", "999999999999"), ("P002", "999999999999")]


def test_restore_quarantine_invalidates_readiness_after_start(api, monkeypatch):
    import server
    monkeypatch.setattr(server.app.state, "identity_ready", True, raising=False)
    monkeypatch.setattr(server.app.state, "storage_ready", True, raising=False)
    assert api.client.get("/api/ready").status_code == 200
    api.db["_linearopt_recovery"].insert_one({"_id": "restore", "state": "recovering"})
    assert api.client.get("/api/ready").status_code == 503
    assert api.client.get("/api/health").status_code == 200
    api.db["_linearopt_recovery"].update_one({"_id": "restore"}, {"$set": {"state": "ready"}})
    assert api.client.get("/api/ready").status_code == 200


def test_managed_clerk_relay_rejects_forwarded_spoofing(monkeypatch):
    monkeypatch.setenv("LINEAROPT_MANAGED_ROLE", "api")
    monkeypatch.setenv("TRUSTED_PROXY_CIDRS", "192.0.2.9/32")

    def request(peer, *headers):
        return Request({"type": "http", "client": (peer, 443), "headers": list(headers)})

    spoof = (b"x-forwarded-for", b"198.51.100.9, 192.0.2.9")
    verified = (b"x-linearopt-client-ip", b"203.0.113.8")
    assert _client_ip(request("192.0.2.9", spoof, verified)) == "203.0.113.8"
    assert _client_ip(request("192.0.2.9", spoof)) == ""
    assert _client_ip(request("192.0.2.10", verified)) == ""


def test_clerk_relay_preserves_session_headers_without_edge_cache(api, monkeypatch):
    monkeypatch.setenv("PUBLIC_APP_ORIGIN", "https://app.example.invalid")
    monkeypatch.setattr(clerk_auth, "_is_production", lambda: True)
    monkeypatch.setattr(clerk_auth, "_client_ip", lambda _: "203.0.113.9")
    raw = HTTPHeaderDict()
    raw.add("Set-Cookie", "example=fixture; Path=/; Secure; SameSite=None")
    raw.add("Set-Cookie", "context=fixture; HttpOnly; SameSite=Lax")
    for name in ("CDN-Cache-Control", "Vercel-CDN-Cache-Control", "Surrogate-Control"):
        raw.add(name, "public, max-age=600")

    def upstream(method, url, **kwargs):
        assert kwargs["headers"]["authorization"] == "Bearer fixture"
        assert kwargs["headers"]["cookie"] == "example=fixture"
        assert kwargs["headers"]["X-Forwarded-For"] == "203.0.113.9"
        assert "x-forwarded-for" not in kwargs["headers"]
        return SimpleNamespace(content=b"{}", status_code=200, raw=SimpleNamespace(headers=raw))

    monkeypatch.setattr(clerk_auth._http, "request", upstream)
    reply = api.client.get("/api/__clerk/v1/client", headers={
        "Authorization": "Bearer fixture", "Cookie": "example=fixture", "X-Forwarded-For": "198.51.100.9",
    })
    assert reply.status_code == 200
    assert [x.split("SameSite=")[1] for x in reply.headers.get_list("Set-Cookie")] == ["None", "Lax"]
    assert reply.headers["Cache-Control"] == "private, no-store"
    assert not any(h in reply.headers for h in ("CDN-Cache-Control", "Vercel-CDN-Cache-Control", "Surrogate-Control"))


@pytest.mark.parametrize("reason,changes", [
    ("candidate", {"state": "RUNNING"}),
    ("invalid-physical", {"result.verification.valid": False}),
    ("wrong-input", {"result.problem_hash": "a-different-canonical-input"}),
])
def test_unpublished_result_cannot_return_patterns_or_create_report(api, reason, changes):
    api.db.jobs.update_one({"id": "job-A", "org_id": "A"}, {"$set": changes})
    path = "/api/jobs/job-A"
    headers = api.headers()
    status = api.client.get(path + "/status", headers=headers).json()
    assert status["result_revision"] is None
    assert status["pattern_count"] == 0 and status["result_status"] == "UNKNOWN", reason
    assert api.client.get(path + "/patterns", headers=headers).json()["items"] == []
    for suffix in ("cutting-list.csv", "cutting-report.xlsx", "cutting-report.pdf"):
        assert api.client.get(f"{path}/{suffix}", headers=headers).status_code == 409


def test_revision_binds_result_to_tenant_job_and_generation(api):
    path = "/api/jobs/job-A"
    owner, viewer = api.headers(), api.headers("viewer")
    status = api.client.get(path + "/status", headers=viewer).json()
    revision = status["result_revision"]
    assert len(revision) == 24
    no_money(status)
    params = {"revision": revision, "include_pricing": "true"}
    page = api.client.get(path + "/patterns", params=params, headers=viewer)
    assert page.status_code == 200 and page.json()["result_revision"] == revision
    no_money(page.json())
    csv_file = api.client.get(path + "/cutting-list.csv", params=params, headers=viewer)
    assert csv_file.status_code == 200 and str(CENTS) not in csv_file.text
    assert api.client.get(path + "/patterns", params=params, headers=api.headers("foreign", "B")).status_code == 404
    api.db.jobs.update_one({"id": "job-A", "org_id": "A"}, {"$inc": {"execution_generation": 1}})
    for suffix in ("patterns", "cutting-list.csv", "cutting-report.xlsx", "cutting-report.pdf"):
        assert api.client.get(f"{path}/{suffix}", params=params, headers=owner).status_code == 409
    handoff = "/api/inventory/production/jobs/job-A"
    assert api.client.get(handoff, params=params, headers=owner).status_code == 409
    fresh = api.client.get(path + "/status", headers=owner).json()["result_revision"]
    assert fresh and fresh != revision


def test_same_pattern_count_different_plan_changes_revision_and_blocks_stale_exports(api):
    path = "/api/jobs/job-A"
    owner = api.headers()
    first = api.client.get(path + "/status", headers=owner).json()["result_revision"]
    assert first
    api.db.jobs.update_one(
        {"id": "job-A", "org_id": "A"},
        {"$set": {"result.solution_hash": "changed-plan-same-pattern-count"}},
    )
    second = api.client.get(path + "/status", headers=owner).json()["result_revision"]
    assert second and second != first
    for suffix in ("patterns", "cutting-list.csv", "cutting-report.xlsx", "cutting-report.pdf"):
        assert api.client.get(f"{path}/{suffix}", params={"revision": first}, headers=owner).status_code == 409
    assert api.client.get("/api/inventory/production/jobs/job-A", params={"revision": first}, headers=owner).status_code == 409


def test_terminal_job_record_is_immutable_across_store_mutations(api):
    from job_store import JobStore

    store = JobStore(api.db)
    before = api.db.jobs.find_one({"id": "job-A", "org_id": "A"}, {"_id": 0})
    rev_before = api.client.get("/api/jobs/job-A/status", headers=api.headers()).json()["result_revision"]
    fake_claim = {
        "org_id": "A",
        "id": "job-A",
        "execution_generation": before.get("execution_generation", 0),
        "execution_id": "late-exec",
        "worker_id": "late-worker",
    }
    assert store.finish(fake_claim, {"status": "UNKNOWN"}, {"duration_s": 1.0}) is False
    assert store.fail(fake_claim, "late_error", retryable=True) is False
    assert store.heartbeat(fake_claim) is False
    assert store.event(fake_claim, {"stage": "RUNNING"}) is False
    assert store.acknowledge_cancel(fake_claim) is False
    cancelled = store.cancel("A", "job-A")
    assert cancelled["state"] == "COMPLETED"
    assert store.recover() == {"recovered": 0, "retry_exhausted": 0, "cancelled": 0}
    after = api.db.jobs.find_one({"id": "job-A", "org_id": "A"}, {"_id": 0})
    assert after == before
    rev_after = api.client.get("/api/jobs/job-A/status", headers=api.headers()).json()["result_revision"]
    assert rev_after == rev_before


def test_historical_missing_vs_malformed_or_mismatched_problem_hash(api):
    # Legacy record missing top-level problem_hash remains readable without rewriting stored docs.
    legacy = financial_job("A", "legacy-no-top-hash", "project-A")
    legacy.pop("idempotency_key")
    legacy.pop("problem_hash")
    api.db.jobs.insert_one(legacy)
    owner = api.headers()
    ok_status = api.client.get("/api/jobs/legacy-no-top-hash/status", headers=owner).json()
    assert ok_status["result_revision"] is not None
    # Legacy record without an independent certification envelope downgrades GLOBAL_OPTIMAL safely.
    assert ok_status["result_status"] == "FEASIBLE_NOT_PROVEN"

    # Tampered empty result.problem_hash or canonical mismatch must fail closed.
    for case_id, patch_doc in (
        ("empty-res-hash", {"result.problem_hash": ""}),
        ("canonical-mismatch", {"problem_hash": None, "canonical.hash": "expected-canonical", "result.problem_hash": "other"}),
    ):
        bad = financial_job("A", case_id, "project-A")
        bad.pop("idempotency_key")
        api.db.jobs.insert_one(bad)
        api.db.jobs.update_one({"id": case_id, "org_id": "A"}, {"$set": patch_doc})
        status = api.client.get(f"/api/jobs/{case_id}/status", headers=owner).json()
        assert status["result_revision"] is None
        assert status["result_status"] == "UNKNOWN"
        for suffix in ("cutting-list.csv", "cutting-report.xlsx", "cutting-report.pdf"):
            assert api.client.get(f"/api/jobs/{case_id}/{suffix}", headers=owner).status_code == 409


def test_csv_stream_aborts_if_revision_changes_mid_export(api, monkeypatch):
    import routes.jobs as jobs_route

    job = financial_job("A", "stream-race", "project-A")
    job.pop("idempotency_key")
    pat = job["result"]["plan"]["patterns"][0]
    job["result"]["plan"]["patterns"] = [{**deepcopy(pat), "id": f"P{i:03d}"} for i in range(40)]
    api.db.jobs.insert_one(job)
    owner = api.headers()
    orig_slice = jobs_route._pattern_slice
    calls = 0

    async def racing_slice(repo, jid, offset, limit, *, pricing=False):
        nonlocal calls
        calls += 1
        page = await orig_slice(repo, jid, offset, limit, pricing=pricing)
        if calls == 2:
            api.db.jobs.update_one(
                {"id": jid, "org_id": "A"},
                {"$set": {"result.solution_hash": "mutated-mid-stream"}},
            )
            page = await orig_slice(repo, jid, offset, limit, pricing=pricing)
        return page

    monkeypatch.setattr(jobs_route, "_pattern_slice", racing_slice)
    with pytest.raises(RuntimeError, match="CSV result changed during export"):
        api.client.get("/api/jobs/stream-race/cutting-list.csv", headers=owner)


def test_unauthorized_cost_fields_remain_hidden_on_all_publication_routes(api):
    viewer = api.headers("viewer")
    path = "/api/jobs/job-A"
    status = api.client.get(path + "/status", headers=viewer).json()
    no_money(status)
    revision = status["result_revision"]
    assert revision
    patterns = api.client.get(path + "/patterns", params={"revision": revision}, headers=viewer).json()
    no_money(patterns)
    csv_reply = api.client.get(
        path + "/cutting-list.csv",
        params={"revision": revision, "include_pricing": "true"},
        headers=viewer,
    )
    assert csv_reply.status_code == 200
    assert str(CENTS) not in csv_reply.text and "TRY" not in csv_reply.text
    for ext in ("xlsx", "pdf"):
        rep = api.client.get(f"{path}/cutting-report.{ext}", params={"revision": revision, "lang": "en"}, headers=viewer)
        assert rep.status_code == 200
        assert str(CENTS).encode() not in rep.content
