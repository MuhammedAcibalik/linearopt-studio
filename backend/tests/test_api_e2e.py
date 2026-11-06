"""E2E API tests for LinearOpt Studio: auth, tenancy, jobs, projects, materials, team."""
import os
import subprocess
import time
import uuid

import pytest
import requests
from dotenv import dotenv_values

BASE_URL = dotenv_values("/app/frontend/.env")["REACT_APP_BACKEND_URL"].rstrip("/")
API = f"{BASE_URL}/api"
ALICE = "alice+clerk_test@example.com"
BOB = "bob+clerk_test@example.com"

_tok = {}


def token(email):
    t = _tok.get(email)
    if t and time.time() - t[1] < 400:
        return t[0]
    out = subprocess.run(["python", "/app/backend/tests/clerk_tokens.py", email], capture_output=True, text=True,
                         timeout=60).stdout.strip()
    _tok[email] = (out, time.time())
    return out


def h(email, org=None, **extra):
    d = {"Authorization": f"Bearer {token(email)}", **extra}
    if org:
        d["X-Org-Id"] = org
    return d


SMALL = {"stocks": [{"code": "S6000", "length_mm": 6000}],
         "parts": [{"code": "A", "length_mm": 1250, "quantity": 8}, {"code": "B", "length_mm": 830, "quantity": 12},
                   {"code": "C", "length_mm": 455, "quantity": 20}],
         "rules": {"kerf_mm": 4, "min_remnant_mm": 500}, "objectives": ["stock_count", "scrap_length"]}


def wait_job(jid, email=ALICE, org=None, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        r = requests.get(f"{API}/jobs/{jid}", headers=h(email, org))
        j = r.json()
        if j.get("state") in ("COMPLETED", "FAILED", "CANCELLED", "EXPIRED"):
            return j
        time.sleep(1.5)
    return j


def submit(body, email=ALICE, org=None, extra=None, retries=20):
    # retries on 429 concurrent limit (personal plan: 1 concurrent job)
    for _ in range(retries):
        r = requests.post(f"{API}/jobs", json=body, headers=h(email, org, **(extra or {})))
        if r.status_code != 429:
            return r
        time.sleep(3)
    return r


@pytest.fixture(scope="module")
def alice_me():
    r = requests.get(f"{API}/me", headers=h(ALICE))
    assert r.status_code == 200, r.text
    return r.json()


# --- Auth
class TestAuth:
    @pytest.mark.parametrize("path", ["/me", "/projects", "/materials", "/jobs", "/team", "/orgs/current", "/solvers"])
    def test_401_without_token(self, path):
        r = requests.get(f"{API}{path}")
        assert r.status_code == 401
        assert r.json()["error"]["code"] == "unauthenticated"

    def test_public(self):
        assert requests.get(f"{API}/health").status_code == 200
        assert requests.get(f"{API}/clerk/config").status_code == 200

    def test_me(self, alice_me):
        assert alice_me["user"]["email"] == ALICE
        pers = [w for w in alice_me["workspaces"] if w["kind"] == "personal"]
        assert len(pers) == 1 and pers[0]["role"] == "owner"


# --- Jobs / optimization
class TestJobs:
    def test_small_global_optimal_and_csv(self):
        r = submit({"name": "TEST_small", "problem": SMALL, "mode": "exact", "time_limit_s": 30})
        assert r.status_code == 201, r.text
        assert r.json()["state"] == "QUEUED"
        j = wait_job(r.json()["id"])
        assert j["state"] == "COMPLETED", j.get("state")
        res = j["result"]
        assert j["result_status"] == "GLOBAL_OPTIMAL", res.get("diagnostics")
        assert res["verification"]["valid"] is True
        assert all(o["proven"] for o in res["objective_vector"])
        sc = next(o for o in res["objective_vector"] if o["key"] == "stock_count")
        assert sc["value"] == 5
        csv = requests.get(f"{API}/jobs/{j['id']}/cutting-list.csv", headers=h(ALICE))
        assert csv.status_code == 200 and "text/csv" in csv.headers["content-type"]
        assert csv.text.startswith("pattern,stock")

    def test_unsupported_constraint(self):
        r = submit({"problem": {**SMALL, "constraints": [{"type": "grain_direction"}]}})
        assert r.status_code == 201
        assert r.json()["state"] == "COMPLETED" and r.json()["result_status"] == "UNSUPPORTED_CONSTRAINT"

    def test_invalid_precision(self):
        p = {**SMALL, "parts": [{"code": "A", "length_mm": "100.001", "quantity": 1}]}
        r = submit({"problem": p})
        assert r.status_code == 201
        assert r.json()["result_status"] == "INVALID_INPUT"

    def test_infeasible(self):
        p = {**SMALL, "parts": [{"code": "X", "length_mm": 7000, "quantity": 1}]}
        r = submit({"problem": p})
        assert r.status_code == 201
        j = wait_job(r.json()["id"])
        assert j["result_status"] == "PROVEN_INFEASIBLE", j.get("result")

    def test_failure_injection(self):
        body = {"problem": {**SMALL, "objectives": ["stock_count"]}, "mode": "portfolio", "time_limit_s": 30,
                "inject_failures": {"ortools": "crash", "highs": "invalid_output"}}
        r = submit(body)
        assert r.status_code == 201, r.text
        j = wait_job(r.json()["id"], timeout=90)
        res = j["result"]
        print("attempts:", [(a["solver"], a["outcome"], a.get("verified")) for a in res["attempts"]])
        assert j["result_status"] == "GLOBAL_OPTIMAL"
        assert res["verification"]["valid"] is True
        assert res["best_solver"] not in ("ortools", "highs")
        outs = {a["solver"]: a for a in res["attempts"]}
        assert outs["ortools"]["outcome"] in ("crashed", "stopped", "cancelled")

    def test_idempotency(self):
        key = f"TEST_{uuid.uuid4()}"
        r1 = submit({"problem": {**SMALL, "constraints": [{"type": "grain_direction"}]}}, extra={"Idempotency-Key": key})
        r2 = submit({"problem": {**SMALL, "constraints": [{"type": "grain_direction"}]}}, extra={"Idempotency-Key": key})
        assert r1.json()["id"] == r2.json()["id"]

    def test_cancel_long_job(self):
        parts = [{"code": f"P{i}", "length_mm": 300 + i * 37, "quantity": 40 + i} for i in range(30)]
        prob = {"stocks": [{"code": "S", "length_mm": 6000}, {"code": "S2", "length_mm": 6500}], "parts": parts,
                "rules": {"kerf_mm": 3}, "objectives": ["stock_count", "scrap_length"]}
        r = submit({"problem": prob, "mode": "exact", "time_limit_s": 30})
        assert r.status_code == 201, r.text
        jid = r.json()["id"]
        time.sleep(4)
        c = requests.post(f"{API}/jobs/{jid}/cancel", headers=h(ALICE))
        assert c.status_code == 200
        j = wait_job(jid, timeout=60)
        print("cancel result:", j["state"], j.get("result_status"))
        assert j["state"] == "CANCELLED"


# --- Projects
class TestProjects:
    def test_project_flow(self):
        name = f"TEST_proj_{uuid.uuid4().hex[:6]}"
        r = requests.post(f"{API}/projects", json={"name": name, "notes": "n"}, headers=h(ALICE))
        assert r.status_code == 201
        pid = r.json()["id"]
        lst = requests.get(f"{API}/projects", params={"q": name}, headers=h(ALICE)).json()
        assert lst["total"] == 1 and lst["items"][0]["id"] == pid
        u = requests.patch(f"{API}/projects/{pid}", json={"version": 1, "notes": "x"}, headers=h(ALICE))
        assert u.status_code == 200 and u.json()["version"] == 2 and u.json()["notes"] == "x"
        stale = requests.patch(f"{API}/projects/{pid}", json={"version": 1, "notes": "y"}, headers=h(ALICE))
        assert stale.status_code == 409
        a = requests.patch(f"{API}/projects/{pid}", json={"version": 2, "status": "archived"}, headers=h(ALICE))
        assert a.json()["status"] == "archived"
        arch = requests.get(f"{API}/projects", params={"q": name, "status": "archived"}, headers=h(ALICE)).json()
        assert arch["total"] == 1
        rs = requests.patch(f"{API}/projects/{pid}", json={"version": 3, "status": "active"}, headers=h(ALICE))
        assert rs.json()["status"] == "active"
        d = requests.post(f"{API}/projects/{pid}/duplicate", headers=h(ALICE))
        assert d.status_code == 201 and d.json()["name"] == f"{name} (kopya)"
        j = submit({"project_id": pid, "problem": {**SMALL, "constraints": [{"type": "grain_direction"}]}})
        assert j.status_code == 201
        det = requests.get(f"{API}/projects/{pid}", headers=h(ALICE)).json()
        assert any(x["id"] == j.json()["id"] for x in det["jobs"])
        pytest.shared = {"pid": pid, "jid": j.json()["id"]}
        # archive both for cleanup (no delete endpoint)
        for p_id in (pid, d.json()["id"]):
            cur = requests.get(f"{API}/projects/{p_id}", headers=h(ALICE)).json()
            requests.patch(f"{API}/projects/{p_id}", json={"version": cur["version"], "status": "archived"}, headers=h(ALICE))


# --- Materials
class TestMaterials:
    def test_material_flow(self):
        code = f"TEST_M_{uuid.uuid4().hex[:6]}"
        body = {"code": code, "description": "alu", "family": "aluminum_profile",
                "stock_lengths": [{"length_mm": 6000, "quantity": 10, "unit_cost": 12.5}]}
        r = requests.post(f"{API}/materials", json=body, headers=h(ALICE))
        assert r.status_code == 201
        mid = r.json()["id"]
        assert r.json()["stock_lengths"][0]["length_mm"] in ("6000", 6000, "6000.0")
        dup = requests.post(f"{API}/materials", json=body, headers=h(ALICE))
        assert dup.status_code == 409
        up = requests.put(f"{API}/materials/{mid}", json={**body, "description": "upd", "status": "inactive"}, headers=h(ALICE))
        assert up.status_code == 200 and up.json()["description"] == "upd" and up.json()["version"] == 2
        pytest.mat = mid


# --- Tenant isolation
class TestIsolation:
    def test_bob_cannot_access_alice(self, alice_me):
        requests.get(f"{API}/me", headers=h(BOB))
        jobs = requests.get(f"{API}/jobs", headers=h(ALICE)).json()["items"]
        assert jobs
        jid = jobs[0]["id"]
        assert requests.get(f"{API}/jobs/{jid}", headers=h(BOB)).status_code == 404
        assert requests.post(f"{API}/jobs/{jid}/cancel", headers=h(BOB)).status_code == 404
        assert requests.get(f"{API}/jobs/{jid}/cutting-list.csv", headers=h(BOB)).status_code == 404
        projs = requests.get(f"{API}/projects", params={"status": "all"}, headers=h(ALICE)).json()["items"]
        if projs:
            assert requests.get(f"{API}/projects/{projs[0]['id']}", headers=h(BOB)).status_code == 404
            assert requests.patch(f"{API}/projects/{projs[0]['id']}", json={"version": 1, "notes": "hack"},
                                  headers=h(BOB)).status_code == 404
        mats = requests.get(f"{API}/materials", headers=h(ALICE)).json()["items"]
        if mats:
            m = mats[0]
            assert requests.put(f"{API}/materials/{m['id']}", json={"code": m["code"]}, headers=h(BOB)).status_code == 404
        # cross-tenant listing does not leak
        bob_jobs = requests.get(f"{API}/jobs", headers=h(BOB)).json()["items"]
        assert jid not in [x["id"] for x in bob_jobs]
        alice_ws = alice_me["user"]["personal_org_id"]
        assert requests.get(f"{API}/projects", headers=h(BOB, alice_ws)).status_code == 404
        assert requests.get(f"{API}/orgs/current", headers=h(BOB, alice_ws)).status_code == 404


# --- Team / organizations
class TestTeam:
    def test_personal_invite_402(self):
        r = requests.post(f"{API}/team/invite", json={"email": "TEST_x+clerk_test@example.com", "role": "viewer"},
                          headers=h(ALICE))
        assert r.status_code == 402

    def test_org_team_flow(self):
        o = requests.post(f"{API}/orgs", json={"name": f"TEST_Org_{uuid.uuid4().hex[:5]}"}, headers=h(ALICE))
        assert o.status_code == 201, o.text
        org = o.json()["id"]
        cur = requests.get(f"{API}/orgs/current", headers=h(ALICE, org)).json()
        assert cur["org"]["id"] == org and cur["role"] == "owner" and cur["billing"]["status"] == "not_configured"
        inv = requests.post(f"{API}/team/invite", json={"email": BOB, "role": "planner"}, headers=h(ALICE, org))
        assert inv.status_code == 201, inv.text
        bad = requests.post(f"{API}/team/invite", json={"email": "z@example.com", "role": "superuser"}, headers=h(ALICE, org))
        assert bad.status_code == 422
        # bob accepts on /me
        me = requests.get(f"{API}/me", headers=h(BOB)).json()
        ws = [w for w in me["workspaces"] if w["org_id"] == org]
        assert ws and ws[0]["role"] == "planner"
        # bob as planner cannot manage team
        r = requests.post(f"{API}/team/invite", json={"email": "q@example.com", "role": "viewer"}, headers=h(BOB, org))
        assert r.status_code == 403
        team = requests.get(f"{API}/team", headers=h(ALICE, org)).json()
        bob_m = next(m for m in team["members"] if m["email"] == BOB)
        alice_m = next(m for m in team["members"] if m["email"] == ALICE)
        # change role
        assert requests.patch(f"{API}/team/{bob_m['id']}", json={"role": "admin"}, headers=h(ALICE, org)).status_code == 200
        # admin bob cannot grant owner (above own rank)
        assert requests.patch(f"{API}/team/{bob_m['id']}", json={"role": "owner"}, headers=h(BOB, org)).status_code == 403
        # last owner protections
        assert requests.delete(f"{API}/team/{alice_m['id']}", headers=h(ALICE, org)).status_code == 409
        assert requests.patch(f"{API}/team/{alice_m['id']}", json={"role": "viewer"}, headers=h(ALICE, org)).status_code == 409
        # remove bob
        assert requests.delete(f"{API}/team/{bob_m['id']}", headers=h(ALICE, org)).status_code == 200
        assert requests.get(f"{API}/projects", headers=h(BOB, org)).status_code == 404
