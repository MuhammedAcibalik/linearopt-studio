"""Exercise the HTTP contract with isolated MongoDB and real locally signed JWTs."""
from copy import deepcopy
import csv
import io
import time

from bson import BSON
from fastapi.responses import JSONResponse
from starlette.requests import Request
import pytest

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
