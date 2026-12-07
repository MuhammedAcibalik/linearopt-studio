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
