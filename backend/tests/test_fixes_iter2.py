"""Iteration 2 regression: invite dedupe id, concurrent idempotency, active_jobs usage, restore re-checks max_projects."""
import sys
import uuid
import concurrent.futures as cf
import requests
import pytest

sys.path.insert(0, "/app/backend/tests")
from test_api_e2e import API, ALICE, BOB, SMALL, h, submit, wait_job  # noqa: E402

UNSUP = {**SMALL, "constraints": [{"type": "grain_direction"}]}


@pytest.fixture(scope="module")
def org():
    o = requests.post(f"{API}/orgs", json={"name": f"TEST_Org2_{uuid.uuid4().hex[:5]}"}, headers=h(ALICE))
    assert o.status_code == 201, o.text
    return o.json()["id"]


# Team: duplicate pending invite returns stored id, revoke works with it
def test_duplicate_invite_returns_stored_id(org):
    email = f"test_dup_{uuid.uuid4().hex[:5]}+clerk_test@example.com"
    r1 = requests.post(f"{API}/team/invite", json={"email": email, "role": "viewer"}, headers=h(ALICE, org))
    r2 = requests.post(f"{API}/team/invite", json={"email": email, "role": "planner"}, headers=h(ALICE, org))
    assert r1.status_code == 201 and r2.status_code == 201, (r1.text, r2.text)
    assert r1.json()["id"] == r2.json()["id"]
    team = requests.get(f"{API}/team", headers=h(ALICE, org)).json()
    pend = [i for i in team["invitations"] if i["email"] == email]
    assert len(pend) == 1 and pend[0]["id"] == r2.json()["id"]
    rv = requests.delete(f"{API}/team/invitations/{r2.json()['id']}", headers=h(ALICE, org))
    assert rv.status_code == 200
    team = requests.get(f"{API}/team", headers=h(ALICE, org)).json()
    assert not [i for i in team["invitations"] if i["email"] == email]
    assert requests.delete(f"{API}/team/invitations/{r2.json()['id']}", headers=h(ALICE, org)).status_code == 404


# Jobs: concurrent same Idempotency-Key -> no 500, same job id
def test_concurrent_idempotency(org):
    key = f"TEST_{uuid.uuid4()}"
    hdr = h(ALICE, org, **{"Idempotency-Key": key})

    def go(_):
        return requests.post(f"{API}/jobs", json={"name": "TEST_idem", "problem": UNSUP}, headers=hdr)

    with cf.ThreadPoolExecutor(6) as ex:
        rs = list(ex.map(go, range(6)))
    codes = [r.status_code for r in rs]
    print("codes", codes)
    assert 500 not in codes
    ids = {r.json()["id"] for r in rs if r.status_code in (200, 201)}
    assert len(ids) == 1, ids
    # idempotent replay must not leak internal fields
    for r in rs:
        assert "canonical" not in r.json() and "idempotency_key" not in r.json(), sorted(r.json().keys())


# Org usage: active_jobs counts running job
def test_usage_active_jobs():
    parts = [{"code": f"P{i}", "length_mm": 300 + i * 37, "quantity": 40 + i} for i in range(30)]
    prob = {"stocks": [{"code": "S", "length_mm": 6000}], "parts": parts, "rules": {"kerf_mm": 3},
            "objectives": ["stock_count", "scrap_length"]}
    r = submit({"name": "TEST_usage", "problem": prob, "mode": "exact", "time_limit_s": 10})
    assert r.status_code == 201, r.text
    jid = r.json()["id"]
    cur = requests.get(f"{API}/orgs/current", headers=h(ALICE)).json()
    print("usage", cur.get("usage"))
    assert cur["usage"]["active_jobs"] >= 1
    requests.post(f"{API}/jobs/{jid}/cancel", headers=h(ALICE))
    assert wait_job(jid, timeout=40)["state"] in ("CANCELLED", "COMPLETED")


# Projects: restore archived project re-checks max_projects (personal plan: 25)
def test_restore_rechecks_limit():
    lst = requests.get(f"{API}/projects", params={"status": "active", "limit": 100}, headers=h(ALICE)).json()
    active = lst["total"]
    x = requests.post(f"{API}/projects", json={"name": f"TEST_restore_{uuid.uuid4().hex[:5]}"}, headers=h(ALICE))
    assert x.status_code == 201, x.text
    xid = x.json()["id"]
    a = requests.patch(f"{API}/projects/{xid}", json={"version": 1, "status": "archived"}, headers=h(ALICE))
    assert a.status_code == 200
    fillers = []
    try:
        for _ in range(max(0, 25 - active)):
            f = requests.post(f"{API}/projects", json={"name": f"TEST_fill_{uuid.uuid4().hex[:5]}"}, headers=h(ALICE))
            assert f.status_code == 201, f.text
            fillers.append(f.json()["id"])
        over = requests.post(f"{API}/projects", json={"name": "TEST_over"}, headers=h(ALICE))
        assert over.status_code == 402
        rs = requests.patch(f"{API}/projects/{xid}", json={"version": 2, "status": "active"}, headers=h(ALICE))
        assert rs.status_code == 402, rs.text
        assert requests.get(f"{API}/projects/{xid}", headers=h(ALICE)).json()["status"] == "archived"
    finally:
        for fid in fillers:
            requests.patch(f"{API}/projects/{fid}", json={"version": 1, "status": "archived"}, headers=h(ALICE))
    # after freeing slots restore works
    rs = requests.patch(f"{API}/projects/{xid}", json={"version": 2, "status": "active"}, headers=h(ALICE))
    assert rs.status_code == 200 and rs.json()["status"] == "active"
    requests.patch(f"{API}/projects/{xid}", json={"version": 3, "status": "archived"}, headers=h(ALICE))


# Tenant isolation quick regression on the new org
def test_bob_cannot_see_test_org(org):
    assert requests.get(f"{API}/orgs/current", headers=h(BOB, org)).status_code == 404
    assert requests.get(f"{API}/team", headers=h(BOB, org)).status_code == 404
