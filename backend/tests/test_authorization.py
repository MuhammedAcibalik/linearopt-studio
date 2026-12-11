"""HTTP security regressions against isolated real MongoDB and ephemeral RSA sessions.

No Clerk/production credentials are used. Only the external JWKS/profile lookup
is replaced; JWT signature validation, dependencies, tenant checks, MongoDB CAS,
API handlers, serialization and exception handling are the application code.
"""
import copy
import csv
import io
import json
import os
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pymongo import AsyncMongoClient
from pymongo import MongoClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
TEST_URI = os.environ.get("AUTHZ_TEST_MONGO_URL", "mongodb://127.0.0.1:27018")
if urlsplit(TEST_URI).hostname not in {"127.0.0.1", "localhost"}:
    raise RuntimeError("Authorization tests require an isolated local MongoDB")

# Import-time clients must never select the user's application database.
with patch.dict(os.environ, {"MONGO_URL": TEST_URI, "DB_NAME": "linearopt_authz_import_only",
                             "CORS_ORIGINS": "http://127.0.0.1:3000", "CLERK_SECRET_KEY": "",
                             "CLERK_PUBLISHABLE_KEY": ""}):
    import access
    import clerk_auth
    import core
    from openapi_models import JobListOut, JobOut, MaterialListOut, OrganizationDetailOut, ProjectListOut, ProjectOut
    import presentation
    import server
    from routes import account, admin, jobs, materials, projects, team

_REAL_ISSUER = clerk_auth._expected_issuer

ROLES = tuple(core.ROLES)
FINANCIAL = {"owner", "admin", "planning_manager", "financial_viewer"}
PRICE = "9876543.21"
CENTS = 987654321
PRIVATE_TEXT = f"private financial diagnostic {CENTS}"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
STAMP = "2026-11-07T00:00:00+00:00"
SMALL = {"stocks": [{"code": "S", "length_mm": 1000}],
         "parts": [{"code": "P", "length_mm": 400, "quantity": 2}], "objectives": ["stock_count"]}


def financial_job(org="A", jid="job-A", project="project-A", state="COMPLETED"):
    return {"id": jid, "org_id": org, "name": "Cutting job", "project_id": project,
            "created_by": "owner", "state": state, "mode": "exact", "time_limit_s": 10,
            "created_at": STAMP, "updated_at": STAMP, "result_status": "GLOBAL_OPTIMAL",
            "idempotency_key": "replay-"+org, "problem_hash": PRIVATE_TEXT, "worker_id": "internal",
            "lease_until": STAMP, "canonical": {"stocks": [{"cost": CENTS}]},
            "input": {**copy.deepcopy(SMALL), "stocks": [{"code": "S", "material": "M", "length_mm": "1000",
                      "quantity": 10, "unit_cost": PRICE}], "currency": "TRY",
                      "objectives": ["material_cost", "stock_count"], "rules": {}, "constraints": []},
            "events": [{"stage": "INCUMBENT", "message": PRIVATE_TEXT, "objective": [CENTS, 1], "at": STAMP}],
            "result": {"status": "GLOBAL_OPTIMAL", "best_solver": "exact", "mode": "exact",
                       "problem_hash": PRIVATE_TEXT, "solution_hash": PRIVATE_TEXT,
                       "objectives": ["material_cost", "stock_count"],
                       "kpis": {"material_cost": CENTS, "currency": "TRY", "cost_units": "cents",
                                "stock_count": 1, "pieces": 2, "utilization": .8, "scrap_length": 20000},
                       "objective_vector": [{"key": "material_cost", "value": CENTS, "proven": True},
                                            {"key": "stock_count", "value": 1, "proven": True}],
                       "bounds": {"objective": "material_cost", "lower": CENTS, "upper": CENTS, "gap": 0},
                       "certified_bounds": {"material_cost": CENTS, "stock_count": 1},
                       "proof_basis": PRIVATE_TEXT, "diagnostics": [PRIVATE_TEXT], "limitations": [PRIVATE_TEXT],
                       "strategy": {"selected": ["exact"], "rationale": PRIVATE_TEXT,
                                    "incompatible": [{"solver": "other", "reason": PRIVATE_TEXT}]},
                       "attempts": [{"solver": "exact", "name": "Exact", "outcome": "optimal", "verified": True,
                                     "objective": [CENTS, 1], "lower_bound": [CENTS, 1], "lp_bound": CENTS,
                                     "basis": PRIVATE_TEXT, "reason": PRIVATE_TEXT, "error": PRIVATE_TEXT,
                                     "process_diagnostics": {"canonical_hash": "internal-process-diagnostics"},
                                     "model": {"price": CENTS}, "verification_errors": [PRIVATE_TEXT], "duration_s": .01}],
                       "verification": {"valid": True, "verifier": "test", "checks": ["material balance", PRIVATE_TEXT],
                                        "errors": [PRIVATE_TEXT], "objective_values": {"material_cost": CENTS, "stock_count": 1}},
                       "timings": {"total_s": .1},
                       "plan": {"units": "0.01mm", "patterns": [{"id": "P001", "stock": "S", "stock_length": 100000,
                                "repetitions": 1, "counts": {"P": 2}, "metrics": {"cost": CENTS, "kerf": 0, "scrap": 20000,
                                "remnant": 0, "parts_len": 80000}, "segments": [
                                    {"kind": "part", "start": 0, "length": 40000, "part": "P"},
                                    {"kind": "part", "start": 40000, "length": 40000, "part": "P"},
                                    {"kind": "scrap", "start": 80000, "length": 20000}]}]}}}


def no_money(value):
    encoded = json.dumps(value)
    assert str(CENTS) not in encoded and PRICE not in encoded
    forbidden = {"unit_cost", "material_cost", "cost", "purchase_cost", "currency", "cost_units", "pricing_status",
                 "canonical", "idempotency_key", "lease_until", "worker_id", "problem_hash", "solution_hash",
                 "lp_bound", "lower_bound", "proof_basis", "model", "verification_errors"}
    def visit(item):
        if isinstance(item, dict):
            assert not forbidden.intersection(item)
            for child in item.values():
                visit(child)
        elif isinstance(item, list):
            for child in item:
                visit(child)
    visit(value)


class SessionHeaders(dict):
    # Pytest assertion explanations/artifacts must not render even synthetic JWTs.
    def __repr__(self):
        return repr({k: "[test session redacted]" if k.lower() == "authorization" else v for k, v in self.items()})


@pytest.fixture
def api(monkeypatch, mongo_store):
    sync, name, mongo_uri = mongo_store
    db = sync[name]
    for collection in db.list_collection_names():
        db[collection].delete_many({})
    async_client = AsyncMongoClient(mongo_uri)
    for module in (core, server):
        monkeypatch.setattr(module, "sync_db", db)
    for module in [core, server, account, admin, jobs, materials, projects, team]:
        if hasattr(module, "db"):
            monkeypatch.setattr(module, "db", async_client[name])

    # Close the async client on the same event loop that handles requests.
    monkeypatch.setattr(clerk_auth, "_secret_key", lambda: "configured for local signature tests")
    monkeypatch.setattr(clerk_auth, "_publishable_key", lambda: "")
    monkeypatch.setattr(clerk_auth, "_expected_issuer", lambda: "https://local.identity.example")
    monkeypatch.setattr(clerk_auth, "configuration_status", lambda: {"configured": True, "environment": "isolated-signature-test"})
    monkeypatch.setenv("CLERK_AUTHORIZED_PARTIES","http://127.0.0.1:3000")
    monkeypatch.delenv("CLERK_JWT_AUDIENCE",raising=False)

    class LocalJWKS:
        def get_signing_key_from_jwt(self, token):
            if jwt.get_unverified_header(token).get("kid") != "local-test":
                raise jwt.PyJWKClientError("Unknown signing key")
            return SimpleNamespace(key=KEY.public_key())
    monkeypatch.setattr(clerk_auth, "_jwks_client", lambda _: LocalJWKS())
    profiles = {}
    monkeypatch.setattr(core, "_clerk_user", lambda uid: profiles[uid])
    def add_user(uid, org, role):
        profiles[uid] = (uid+"@example.com", True, uid)
        db.users.update_one({"user_id": uid}, {"$setOnInsert": {"user_id": uid, "email": uid+"@example.com",
            "email_verified": True, "name": uid, "personal_org_id": org, "platform_role": None}}, upsert=True)
        m = {"id": "membership-"+org+"-"+uid, "org_id": org, "user_id": uid,
             "email": uid+"@example.com", "role": role, "created_at": STAMP}
        o = db.organizations.find_one({"id": org})
        if o and "authorization_revision" in o:
            db.organizations.update_one({"id": org}, {"$push": {"members": m}, "$inc": {"authorization_revision": 1}})
        else:
            db.memberships.insert_one(m)
        return m
    for org in ["A", "B"]:
        db.organizations.insert_one({"id": org, "name": "Workspace "+org, "kind": "organization", "plan": "enterprise",
                                     "created_by": "owner" if org == "A" else "foreign", "created_at": STAMP,
                                     "purchase_cost": CENTS})
        db.projects.insert_one({"id": "project-"+org, "org_id": org, "name": "Project "+org, "description": "",
            "notes": "", "category": "", "tags": [], "status": "active", "version": 1, "owner_id": "owner", "created_at": STAMP,
            "updated_at": STAMP, "purchase_cost": CENTS})
        db.materials.insert_one({"id": "material-"+org, "org_id": org, "code": "M", "description": "", "family": "steel_bar",
            "base_unit": "mm", "supplier": "Supplier", "status": "active", "version": 1, "created_at": STAMP,
            "stock_lengths": [{"length_mm": "1000", "quantity": 10, "unit_cost": PRICE}], "purchase_cost": CENTS})
        db.jobs.insert_one(financial_job(org, "job-"+org, "project-"+org))
    for role in ROLES:
        add_user(role, "A", role)
    add_user("foreign", "B", "owner")
    def headers(uid="owner", org="A", **claims):
        payload = {"sub": uid, "iss":"https://local.identity.example", "iat": int(time.time()), "exp": int(time.time())+300, **claims}
        return SessionHeaders({"Authorization": "Bearer "+jwt.encode(payload, KEY, algorithm="RS256", headers={"kid": "local-test"}), "X-Org-Id": org})
    app = FastAPI(exception_handlers=server.app.exception_handlers)
    app.router.routes.extend(server.app.router.routes)
    app.middleware("http")(server.security_mw)
    with TestClient(app) as client:
        try:
            yield SimpleNamespace(client=client, db=db, headers=headers, add_user=add_user, profiles=profiles)
        finally:
            client.portal.call(async_client.close)


@pytest.fixture(scope="session")
def mongo_store(request):
    mongo_uri = getattr(request, "param", TEST_URI)
    name = "linearopt_authz_test_"+uuid.uuid4().hex
    sync = MongoClient(mongo_uri, serverSelectionTimeoutMS=3000)
    try:
        sync.admin.command("ping")
        for collection, indexes in server.INDEXES.items():
            sync[name][collection].create_indexes(indexes)
        yield sync, name, mongo_uri
    finally:
        assert name.startswith("linearopt_authz_test_")
        sync.drop_database(name)
        sync.close()


FINANCIAL_RESPONSE_SCHEMAS = {
    "/materials": MaterialListOut, "/jobs": JobListOut, "/jobs/job-A": JobOut,
    "/projects": ProjectListOut, "/projects/project-A": ProjectOut, "/orgs/current": OrganizationDetailOut,
}


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("path", ["/materials", "/jobs", "/jobs/job-A", "/projects", "/projects/project-A", "/orgs/current"])
def test_financial_reads_all_roles_and_endpoints(api, role, path):
    response = api.client.get("/api"+path, headers=api.headers(role))
    assert response.status_code == 200
    body = response.json()
    FINANCIAL_RESPONSE_SCHEMAS[path].model_validate(body)
    assert "process_diagnostics" not in response.text
    if role not in FINANCIAL:
        no_money(body)
    elif path == "/materials":
        assert body["items"][0]["stock_lengths"][0]["unit_cost"] == PRICE
    elif path == "/jobs/job-A":
        assert body["input"]["stocks"][0]["unit_cost"] == PRICE
        assert body["result"]["plan"]["patterns"][0]["metrics"]["cost"] == CENTS
        assert body["result"]["attempts"][0]["objective"][0] == CENTS
    elif path == "/jobs":
        assert body["items"][0]["result"]["kpis"]["material_cost"] == CENTS
    elif path == "/projects/project-A":
        assert body["jobs"][0]["kpis"]["material_cost"] == CENTS
    assert response.headers["cache-control"] == "private, no-store"
    assert {"Authorization", "Cookie", "X-Org-Id"} <= set(response.headers["vary"].split(", "))
    assert api.db.jobs.find_one({"id": "job-A"})["result"]["kpis"]["material_cost"] == CENTS


@pytest.mark.parametrize("role", ROLES)
def test_csv_and_json_history_exports(api, role):
    h = api.headers(role)
    r = api.client.get("/api/jobs/job-A/cutting-list.csv", headers=h)
    assert r.status_code == 200
    assert str(CENTS) not in r.text and PRICE not in r.text
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[0] == ["pattern", "stock", "stock_length_mm", "repetitions", "part", "pieces_per_bar", "part_length_mm", "remnant_mm", "scrap_mm"]
    assert rows[1][1] == "S" and rows[1][5] == "2"
    for path in ["/api/materials/material-A/history", "/api/jobs/job-A/result.json"]:
        assert api.client.get(path, headers=h).status_code == 404


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("price", [None, "0", PRICE])
def test_material_create_permissions(api, role, price):
    body = {"code": "NEW", "stock_lengths": [{"length_mm": "1000", "quantity": 3}]}
    if price is not None:
        body["stock_lengths"][0]["unit_cost"] = price
    r = api.client.post("/api/materials", json=body, headers=api.headers(role))
    allowed = role in {"owner", "admin", "planning_manager", "inventory_manager"} and (price is None or role in FINANCIAL)
    assert r.status_code == (201 if allowed else 403)
    if allowed and role not in FINANCIAL:
        no_money(r.json())
    assert api.db.materials.count_documents({"code": "NEW"}) == int(allowed)


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("price", [None, "0", PRICE])
def test_material_update_preserves_prices_without_equality_oracle(api, role, price):
    body = {"version": 1, "code": "M", "description": "Updated", "stock_lengths": [{"length_mm": "1000", "quantity": 5}]}
    if price is not None:
        body["stock_lengths"][0]["unit_cost"] = price
    r = api.client.put("/api/materials/material-A", json=body, headers=api.headers(role))
    allowed = role in {"owner", "admin", "planning_manager", "inventory_manager"} and (price is None or role in FINANCIAL)
    assert r.status_code == (200 if allowed else 403)
    stored = api.db.materials.find_one({"id": "material-A"})
    assert stored["stock_lengths"][0]["unit_cost"] == ((price if price is not None else PRICE) if allowed and role in FINANCIAL else PRICE)
    assert stored["stock_lengths"][0]["quantity"] == (5 if allowed else 10)
    if allowed and role not in FINANCIAL:
        no_money(r.json())
    assert api.db.material_history.count_documents({"id": "material-A"}) == int(allowed)


@pytest.mark.parametrize("stocks", [[], [{"length_mm": "2000"}], [{"length_mm": "1000"}, {"length_mm": "2000"}]])
def test_inventory_cannot_drop_or_reassign_hidden_prices(api, stocks):
    r = api.client.put("/api/materials/material-A", json={"code": "M", "stock_lengths": stocks}, headers=api.headers("inventory_manager"))
    assert r.status_code == 403
    no_money(r.json())
    assert api.db.materials.find_one({"id": "material-A"})["stock_lengths"][0]["unit_cost"] == PRICE


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("financial_input", ["none", "price", "zero-price", "objective"])
def test_optimization_write_policy_and_submit_projection(api, role, financial_input):
    body = {"problem": copy.deepcopy(SMALL), "mode": "exact"}
    if financial_input in {"price", "zero-price"}:
        body["problem"]["stocks"][0]["unit_cost"] = PRICE if financial_input == "price" else "0"
    if financial_input == "objective":
        body["problem"]["objectives"] = ["material_cost"]
    r = api.client.post("/api/jobs", json=body, headers=api.headers(role))
    allowed = role in {"owner", "admin", "planning_manager", "planner"} and (financial_input == "none" or role in FINANCIAL)
    assert r.status_code == (201 if allowed else 403)
    if allowed and role not in FINANCIAL:
        no_money(r.json())
        assert r.json()["state"] == "QUEUED"


@pytest.mark.parametrize("role", ["owner", "admin", "planning_manager", "planner"])
@pytest.mark.parametrize("action", ["replay", "cancel"])
def test_alternative_job_responses(api, role, action):
    h = api.headers(role)
    if action == "replay":
        # Replay the SAME immutable request. Reusing this key with SMALL alone
        # used to return an unrelated financial job (TASK005 closes that bug).
        original = api.db.jobs.find_one({"id": "job-A"})
        if role not in FINANCIAL:
            api.db.jobs.update_one({"id": "job-A"}, {"$set": {"input": SMALL, "financial_input": False}})
            original["input"] = SMALL
        h["Idempotency-Key"] = "replay-A"
        r = api.client.post("/api/jobs", json={"problem": original["input"], "name": original["name"],
            "project_id": original["project_id"], "time_limit_s": original["time_limit_s"]}, headers=h)
    else:
        r = api.client.post("/api/jobs/job-A/cancel", headers=h)
    assert r.status_code in {200, 201}
    if role not in FINANCIAL:
        no_money(r.json())
    else:
        assert r.json()["result"]["kpis"]["material_cost"] == CENTS


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("method,path,body", [
    ("GET", "/projects/project-B", None), ("PATCH", "/projects/project-B", {"version": 1, "name": "Hacked"}),
    ("POST", "/projects/project-B/duplicate", None), ("PUT", "/materials/material-B", {"code": "Hacked"}),
    ("GET", "/jobs/job-B", None), ("POST", "/jobs/job-B/cancel", None),
    ("GET", "/jobs/job-B/cutting-list.csv", None), ("GET", "/jobs?project_id=project-B", None),
    ("POST", "/jobs", {"project_id": "project-B", "problem": SMALL}),
    ("PATCH", "/team/membership-B-foreign", {"role": "viewer"}), ("DELETE", "/team/membership-B-foreign", None),
])
def test_cross_tenant_identifiers_and_relationships(api, role, method, path, body):
    r = api.client.request(method, "/api"+path, headers=api.headers(role), json=body)
    assert r.status_code in {403, 404}
    no_money(r.json())
    assert api.db.materials.find_one({"id": "material-B"})["code"] == "M"
    assert api.db.projects.find_one({"id": "project-B"})["name"] == "Project B"
    assert api.db.jobs.find_one({"id": "job-B"})["state"] == "COMPLETED"


@pytest.mark.parametrize("role", ROLES)
def test_scope_cannot_be_overridden_by_query_body_or_claims(api, role):
    h = api.headers(role, org_id="B", org_role="owner", permissions=["cost:read"])
    for path in ["/materials?org_id=B&q=M", "/projects?org_id=B&status=all", "/jobs?org_id=B", "/team?org_id=B"]:
        r = api.client.get("/api"+path, headers=h)
        assert r.status_code == 200
        assert "Workspace B" not in r.text and '"org_id":"B"' not in r.text
    r = api.client.get("/api/orgs/current", headers=api.headers(role, org="B"))
    assert r.status_code == 404
    if role not in FINANCIAL:
        no_money(api.client.get("/api/jobs/job-A", headers=h).json())


def test_organization_switching_recomputes_financial_permission(api):
    api.add_user("planner", "B", "financial_viewer")
    b = api.client.get("/api/jobs/job-B", headers=api.headers("planner", "B"))
    assert b.status_code == 200 and b.json()["result"]["kpis"]["material_cost"] == CENTS
    a = api.client.get("/api/jobs/job-A", headers=api.headers("planner", "A"))
    assert a.status_code == 200
    no_money(a.json())
    r = api.client.get("/api/me", headers=api.headers("planner", "B"))
    assert {w["org_id"]:w["role"] for w in r.json()["workspaces"]} == {"A":"planner", "B":"financial_viewer"}


@pytest.mark.parametrize("role", ROLES)
def test_role_and_membership_operations_require_authority(api, role):
    h = api.headers(role)
    r = api.client.post("/api/team/invite", json={"email": "new@example.com", "role": "viewer"}, headers=h)
    assert r.status_code == (201 if role in {"owner", "admin"} else 403)
    r = api.client.patch("/api/team/membership-A-viewer", json={"role": "financial_viewer"}, headers=h)
    assert r.status_code == (200 if role in {"owner", "admin"} else 403)
    if role == "admin":
        for method, path, body in [("POST","/team/invite",{"email":"elevated@example.com","role":"owner"}),
                                    ("PATCH","/team/membership-A-admin",{"role":"owner"}),
                                    ("DELETE","/team/membership-A-owner",None)]:
            assert api.client.request(method, "/api"+path, headers=h, json=body).status_code == 403


def test_role_demotion_and_removal_apply_to_existing_session(api):
    h = api.headers("planning_manager")
    assert api.client.get("/api/jobs/job-A", headers=h).json()["result"]["kpis"]["material_cost"] == CENTS
    owner = api.headers()
    assert api.client.patch("/api/team/membership-A-planning_manager", json={"role":"viewer"}, headers=owner).status_code == 200
    no_money(api.client.get("/api/jobs/job-A", headers=h).json())
    assert api.client.delete("/api/team/membership-A-planning_manager", headers=owner).status_code == 200
    assert api.client.get("/api/jobs/job-A", headers=h).status_code == 404
    assert api.client.get("/api/me", headers=h).json()["workspaces"] == []


def test_invitations_are_tenant_scoped_and_deduplicated(api):
    a = api.client.post("/api/team/invite", json={"email":"new@example.com","role":"viewer"}, headers=api.headers())
    b = api.client.post("/api/team/invite", json={"email":"new@example.com","role":"admin"}, headers=api.headers())
    assert a.status_code == b.status_code == 201 and a.json()["id"] == b.json()["id"]
    assert b.json()["role"] == "viewer"
    path = "/api/team/invitations/"+a.json()["id"]
    assert api.client.delete(path, headers=api.headers("foreign","B")).status_code == 404
    assert api.client.delete(path, headers=api.headers()).status_code == 200


@pytest.mark.parametrize("inviter_change", ["demote", "remove"])
def test_stale_invitation_cannot_grant_privileges(api, inviter_change):
    r = api.client.post("/api/team/invite",json={"email":"foreign@example.com","role":"admin"},headers=api.headers("admin"))
    assert r.status_code == 201
    if inviter_change == "demote":
        r=api.client.patch("/api/team/membership-A-admin",json={"role":"viewer"},headers=api.headers())
    else:
        r=api.client.delete("/api/team/membership-A-admin",headers=api.headers())
    assert r.status_code==200
    r=api.client.get("/api/me",headers=api.headers("foreign","B"))
    assert r.status_code==200 and {w["org_id"] for w in r.json()["workspaces"]}=={"B"}
    assert api.db.invitations.find_one({"email":"foreign@example.com"})["status"]=="revoked"


@pytest.mark.parametrize("verified,actual_email", [(False,"foreign@example.com"),(True,"changed@example.com")])
def test_invite_acceptance_checks_current_verified_identity(api, verified, actual_email):
    r=api.client.post("/api/team/invite",json={"email":"foreign@example.com","role":"financial_viewer"},headers=api.headers())
    assert r.status_code==201
    api.profiles["foreign"]=(actual_email,verified,"foreign")
    r=api.client.get("/api/me",headers=api.headers("foreign","B"))
    assert {w["org_id"] for w in r.json()["workspaces"]}=={"B"}


def test_valid_invite_acceptance_does_not_upgrade_existing_member(api):
    r=api.client.post("/api/team/invite",json={"email":"foreign@example.com","role":"financial_viewer"},headers=api.headers())
    assert r.status_code==201
    r=api.client.get("/api/me",headers=api.headers("foreign","B"))
    assert {w["org_id"]:w["role"] for w in r.json()["workspaces"]}=={"A":"financial_viewer","B":"owner"}
    assert api.client.get("/api/jobs/job-A",headers=api.headers("foreign")).json()["result"]["kpis"]["material_cost"]==CENTS
    assert api.db.invitations.find_one({"email":"foreign@example.com"})["status"]=="accepted"
    api.db.invitations.insert_one({"id":"legacy-pending","org_id":"A","email":"foreign@example.com",
        "role":"admin","status":"pending","invited_by":"owner","generation":0})
    r=api.client.get("/api/me",headers=api.headers("foreign","B"))
    assert {w["org_id"]:w["role"] for w in r.json()["workspaces"]}["A"]=="financial_viewer"


@pytest.mark.parametrize("action", ["demote_self","remove_other"])
def test_concurrent_owner_changes_keep_a_real_authorized_owner(api, action):
    api.add_user("second_owner","A","owner")
    def change(uid, other):
        h=api.headers(uid)
        if action=="demote_self":
            return api.client.patch("/api/team/membership-A-"+uid,json={"role":"viewer"},headers=h).status_code
        return api.client.delete("/api/team/membership-A-"+other,headers=h).status_code
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda pair:change(*pair),[("owner","second_owner"),("second_owner","owner")]))
    assert results.count(200)==1 and all(s in {200,403,404,409} for s in results)
    org=api.db.organizations.find_one({"id":"A"})
    assert sum(m["role"]=="owner" for m in org["members"])==1


def test_stale_principal_cannot_grant_after_demotion(api):
    p=core.Principal(user_id="admin",email="admin@example.com",org_id="A",org_role="admin",plan="enterprise")
    assert api.client.patch("/api/team/membership-A-admin",json={"role":"viewer"},headers=api.headers()).status_code==200
    with pytest.raises(HTTPException) as exc:
        api.client.portal.call(partial(team.invite,team.InviteIn(email="new@example.com",role="admin"),p))
    assert exc.value.status_code==403
    assert not api.db.invitations.count_documents({"email":"new@example.com"})


@pytest.mark.parametrize("token_kind", ["missing","expired","wrong-key","unsigned","malformed","unknown-kid","missing-sub","missing-exp","object-sub","missing-issuer","wrong-issuer","wrong-party","object-party"])
@pytest.mark.parametrize("path", ["/me","/materials","/jobs/job-A","/projects/project-A","/jobs/job-A/cutting-list.csv","/team","/orgs/current"])
def test_missing_invalid_sessions_never_read_data(api, token_kind, path):
    h=api.headers()
    if token_kind=="missing":
        h.pop("Authorization")
    elif token_kind=="malformed":
        h["Authorization"]="Bearer invalid"
    else:
        key=KEY if token_kind!="wrong-key" else rsa.generate_private_key(public_exponent=65537,key_size=2048)
        claims={"sub":"owner","iss":"https://local.identity.example","exp":int(time.time())+(-60 if token_kind=="expired" else 300)}
        if token_kind=="missing-sub":
            claims.pop("sub")
        if token_kind=="missing-exp":
            claims.pop("exp")
        if token_kind=="object-sub":
            claims["sub"]={"$ne":None}
        if token_kind=="missing-issuer":claims.pop("iss")
        if token_kind=="wrong-issuer":claims["iss"]="https://other.identity.example"
        if token_kind=="wrong-party":claims["azp"]="https://untrusted.example"
        if token_kind=="object-party":claims["azp"]={"$ne":None}
        token=jwt.encode(claims,key if token_kind!="unsigned" else None,algorithm="RS256" if token_kind!="unsigned" else "none",
                         headers={"kid":"unknown" if token_kind=="unknown-kid" else "local-test"})
        h["Authorization"]="Bearer "+token
    r=api.client.get("/api"+path,headers=h)
    assert r.status_code==401
    no_money(r.json())


def test_null_results_invalid_inputs_and_solver_errors_fail_closed(api):
    api.db.jobs.update_one({"id":"job-A"},{"$set":{"result":None}})
    assert api.client.get("/api/jobs/job-A",headers=api.headers("viewer")).status_code==200
    bad=copy.deepcopy(SMALL);bad["objectives"]=[PRIVATE_TEXT]
    r=api.client.post("/api/jobs",json={"problem":bad},headers=api.headers("planner"))
    assert r.status_code==201 and r.json()["result_status"]=="INVALID_INPUT"
    no_money(r.json())


def test_csv_formula_cells_are_quoted(api):
    job=financial_job(jid="formula")
    job.pop("idempotency_key")
    job["result"]["plan"]["patterns"][0]["stock"]="=1+1"
    api.db.jobs.insert_one(job)
    r=api.client.get("/api/jobs/formula/cutting-list.csv",headers=api.headers("viewer"))
    assert r.status_code==200 and list(csv.reader(io.StringIO(r.text)))[1][1]=="'=1+1"


def test_unknown_stored_fields_are_not_public_response_fields(api):
    for role in ROLES:
        for path in ["/materials","/projects/project-A","/orgs/current"]:
            assert "purchase_cost" not in api.client.get("/api"+path,headers=api.headers(role)).text


def test_internal_roster_is_not_exposed_and_unknown_roles_fail_closed(api):
    api.client.get("/api/team",headers=api.headers())
    api.db.organizations.update_one({"id":"A","members.user_id":"viewer"},{"$set":{"members.$.role":"corrupt-role"}})
    assert api.client.get("/api/jobs",headers=api.headers("viewer")).status_code==404
    r=api.client.get("/api/orgs/current",headers=api.headers())
    assert "authorization_revision" not in r.text and "invitation_generations" not in r.text and '"members":[' not in r.text


@pytest.mark.parametrize("role", ROLES)
def test_project_writes_and_account_boundaries(api, role):
    h=api.headers(role)
    allowed=role in {"owner","admin","planning_manager","planner"}
    created=api.client.post("/api/projects",json={"name":"New","org_id":"B","owner_id":"foreign","purchase_cost":CENTS},headers=h)
    assert created.status_code==(201 if allowed else 403)
    if allowed:
        doc=api.db.projects.find_one({"id":created.json()["id"]})
        assert doc["org_id"]=="A" and doc["owner_id"]==role and "purchase_cost" not in doc
    patched=api.client.patch("/api/projects/project-A",json={"version":1,"name":"Updated"},headers=h)
    assert patched.status_code==(200 if allowed else 403)
    duplicate=api.client.post("/api/projects/project-A/duplicate",headers=h)
    assert duplicate.status_code==(201 if allowed else 403)
    if role not in FINANCIAL:
        for r in [created,patched,duplicate]:no_money(r.json())
    renamed=api.client.patch("/api/orgs/current",json={"name":"Renamed"},headers=h)
    assert renamed.status_code==(200 if role in {"owner","admin"} else 403)
    # Global account operations create the caller's own organization, never accept a supplied roster/plan.
    r=api.client.post("/api/orgs",json={"name":"Own organization","plan":"enterprise","members":[{"user_id":"foreign","role":"owner"}]},headers=h)
    assert r.status_code==201
    org=api.db.organizations.find_one({"id":r.json()["id"]})
    assert org["plan"]=="professional" and org["members"][0]["user_id"]==role and len(org["members"])==1
    assert "members" not in r.json()
    assert api.client.get("/api/admin/ops",headers=h).status_code==403


@pytest.mark.parametrize("objectives", [["material_cost","stock_count"],["stock_count","material_cost"],[]])
def test_unlabelled_vectors_and_opaque_text_are_not_conditionally_disclosed(api, objectives):
    api.db.jobs.update_one({"id":"job-A"},{"$set":{"result.objectives":objectives,
        "result.bounds":{"objective":"stock_count","lower":1,"upper":1,"gap":0}}})
    r=api.client.get("/api/jobs/job-A",headers=api.headers("operator"))
    assert r.status_code==200
    no_money(r.json())
    # Legacy solver flags/bounds have no current independent certificate. Preserve
    # financial redaction and objective positions without promoting their claims.
    assert "bounds" not in r.json()["result"]
    assert r.json()["result"]["objective_vector"]==[{"key":"material_cost","restricted":True,"proven":False},
                                                  {"key":"stock_count","value":1,"proven":False}]
    assert "objective" not in r.json()["result"]["attempts"][0]


def test_duplicate_key_recovery_uses_same_financial_policy(api, monkeypatch):
    from pymongo.synchronous.collection import Collection
    from pymongo.errors import DuplicateKeyError
    api.db.jobs.update_one({"id":"job-A"},{"$set":{"input":SMALL,"financial_input":False}})
    original, raced = Collection.update_one, []
    def competing_insert(c,*args,**kwargs):
        result=original(c,*args,**kwargs)
        if c.name=="job_submissions" and not raced:
            raced.append(True)
            raise DuplicateKeyError("synthetic competing receipt insert")
        return result
    monkeypatch.setattr(Collection,"update_one",competing_insert)
    h=api.headers("planner");h["Idempotency-Key"]="replay-A"
    r=api.client.post("/api/jobs",json={"problem":SMALL,"name":"Cutting job","project_id":"project-A","time_limit_s":10},headers=h)
    assert r.status_code==201 and r.json()["id"]=="job-A"
    assert raced
    no_money(r.json())


def test_concurrent_price_edit_is_not_overwritten_by_inventory_edit(api, monkeypatch):
    original=core.Repo.update
    async def racing_update(repo,q,changes):
        if repo.c.name=="materials":
            api.db.materials.update_one({"id":"material-A"},{"$set":{"stock_lengths.0.unit_cost":"123.45"},"$inc":{"version":1}})
        return await original(repo,q,changes)
    monkeypatch.setattr(core.Repo,"update",racing_update)
    r=api.client.put("/api/materials/material-A",json={"version":1,"code":"M","stock_lengths":[{"length_mm":1000,"quantity":8}]},headers=api.headers("inventory_manager"))
    assert r.status_code==409
    assert api.db.materials.find_one({"id":"material-A"})["stock_lengths"][0]["unit_cost"]=="123.45"
    assert api.db.material_history.count_documents({})==0


def test_removed_member_cannot_redeem_pre_removal_invitation(api):
    api.client.get("/api/team",headers=api.headers())
    claimed={"id":"stale","org_id":"A","email":"viewer@example.com","role":"admin","status":"accepted","invited_by":"owner","generation":0}
    assert api.client.delete("/api/team/membership-A-viewer",headers=api.headers()).status_code==200
    with pytest.raises(HTTPException) as exc:
        api.client.portal.call(access.accept,claimed,api.db.users.find_one({"user_id":"viewer"}))
    assert exc.value.status_code==403
    assert api.client.get("/api/jobs",headers=api.headers("viewer")).status_code==404


def test_cookie_sessions_and_explicit_invalid_authorization(api):
    token=api.headers()["Authorization"].split(" ",1)[1]
    h={"Cookie":"__session="+token,"X-Org-Id":"A"}
    assert api.client.get("/api/jobs/job-A",headers=h).status_code==200
    h["Authorization"]="Basic unsupported"
    assert api.client.get("/api/jobs/job-A",headers=h).status_code==401
    h["Authorization"]="Bearer invalid"
    assert api.client.get("/api/jobs/job-A",headers=h).status_code==401


def test_every_protected_route_rejects_missing_sessions(api, monkeypatch):
    cases=[("GET","/me",None),("POST","/orgs",{"name":"New"}),
        ("GET","/orgs/current",None),("PATCH","/orgs/current",{"name":"New"}),
        ("GET","/orgs/current/usage?month=2026-11",None),
        ("GET","/orgs/current/usage/period?month=2026-10",None),
        ("POST","/orgs/current/usage/period?month=2026-10",
         {"tariff":"synthetic","currency":"TRY","cpu_second_minor":1,"gib_hour_minor":1}),
        ("GET","/materials",None),("POST","/materials",{"code":"N"}),("PUT","/materials/material-A",{"code":"M"}),
        ("GET","/projects",None),("POST","/projects",{"name":"New"}),("GET","/projects/project-A",None),
        ("PATCH","/projects/project-A",{"version":1}),("POST","/projects/project-A/duplicate",None),
        ("GET","/solvers",None),("GET","/jobs",None),("POST","/jobs",{"problem":SMALL}),
        ("GET","/jobs/job-A",None),("POST","/jobs/job-A/cancel",None),("GET","/jobs/job-A/cutting-list.csv",None),
        ("GET","/jobs/job-A/cutting-report.xlsx",None),("GET","/jobs/job-A/cutting-report.pdf",None),
        ("GET","/jobs/job-A/status",None),("GET","/jobs/job-A/patterns",None),("GET","/jobs/job-A/input",None),
        ("GET","/team",None),("POST","/team/invite",{"email":"new@example.com","role":"viewer"}),
        ("DELETE","/team/invitations/foreign",None),("PATCH","/team/membership-A-owner",{"role":"viewer"}),
        ("DELETE","/team/membership-A-owner",None),("GET","/admin/ops",None),("GET","/admin/metrics",None),
        ("GET","/inventory/lots",None),("GET","/inventory/movements",None),("GET","/inventory/production",None),
        ("GET","/inventory/production/"+"a"*64+"/cost",None),
        ("POST","/inventory/production/"+"a"*64+"/cost",
         {"category":"labor","currency":"TRY","amount_minor":1,"reason":"Synthetic test"}),
        ("POST","/inventory/lots",{"material_id":"material-A","stock_id":"stock-A","quantity":1,"location":"Rack 1"}),
        ("POST","/inventory/reservations",{"lot_id":"lot-A","quantity":1}),
        ("POST","/inventory/reservations/reservation-A/release",{}),
        ("GET","/inventory/production/jobs/job-A",None),
        ("POST","/inventory/production/order-A/start",{}),
        ("POST","/inventory/production/order-A/runs",{"cuts":[],"location":"Rack 1"}),
        ("GET","/inventory/customers",None),("POST","/inventory/customers",{"name":"Test"}),
        ("GET","/inventory/sales",None),("POST","/inventory/sales",{}),
        ("GET","/inventory/sales/order-A",None),
        ("POST","/inventory/sales/order-A/revisions",{}),("POST","/inventory/sales/order-A/deliver",{}),
        ("POST","/inventory/production",{"job_id":"job-A","assignments":[{"stock_code":"S","lot_id":"lot-A"}]}),
        ("POST","/inventory/production/order-A/complete",{"actual_bars":{"S":1},"location":"Rack 1"}),
        ("POST","/inventory/production/order-A/cancel",{}),
        ("POST","/imports/parts/preview?format=csv",None)]
    for method,path,body in cases:
        r=api.client.request(method,"/api"+path,json=body,headers={"Idempotency-Key":"no-session"})
        assert r.status_code==401,(method,path,r.status_code)
        no_money(r.json())
    sandbox = "/api/billing/sandbox/events"
    monkeypatch.delenv("LINEAROPT_BILLING_SANDBOX", raising=False)
    assert api.client.post(sandbox, json={}).status_code == 404
    monkeypatch.setenv("LINEAROPT_BILLING_SANDBOX", "true")
    monkeypatch.setenv("LINEAROPT_BILLING_SANDBOX_KEY", uuid.uuid4().hex)
    assert api.client.post(sandbox, json={}).status_code == 401
    public={"/api/clerk/config","/api/__clerk/{path:path}","/api/health","/api/live","/api/ready","/api/openapi.json","/api/docs","/docs/oauth2-redirect","/redoc","/api/materials/families"}
    routes=server.api_route_paths(server.app)-public
    # New endpoints require an explicit missing-session regression case.
    tested={"/api"+p.partition("?")[0] for _,p,_ in cases} | {sandbox}
    for route in routes:
        import re
        assert any(re.fullmatch(re.sub(r"\{[^}]+\}","[^/]+",route),path) for path in tested),route


def test_platform_grant_does_not_override_tenant_financial_policy(api, monkeypatch):
    api.db.users.update_one({"user_id":"viewer"},{"$set":{"platform_role":"platform_admin"}})
    monkeypatch.setenv("PLATFORM_ADMIN_USER_IDS","viewer")
    monkeypatch.setenv("REQUIRE_ADMIN_MFA","true")
    h=api.headers("viewer",fva=[0,0])
    r=api.client.get("/api/admin/ops",headers=h)
    assert r.status_code==200
    no_money(r.json())
    no_money(api.client.get("/api/jobs/job-A",headers=h).json())
    assert api.client.get("/api/admin/ops",headers=api.headers("viewer")).status_code==403


def test_physical_identifiers_are_not_mistaken_for_financial_fields(api):
    # A part can legitimately be named "cost". Classification is by schema, not a recursive key blacklist.
    api.db.jobs.update_one({"id":"job-A"},{"$set":{"result.plan.patterns.0.counts":{"cost":2}}})
    r=api.client.get("/api/jobs/job-A",headers=api.headers("operator"))
    assert r.status_code==200 and r.json()["result"]["plan"]["patterns"][0]["counts"]=={"cost":2}
    assert "cost" not in r.json()["result"]["plan"]["patterns"][0]["metrics"]


def test_financial_values_do_not_become_searchable_filters(api):
    r=api.client.get("/api/materials",params={"q":PRICE},headers=api.headers("inventory_manager"))
    assert r.status_code==200 and r.json()["total"]==0
    no_money(r.json())


def test_foreign_org_selector_cannot_initialize_legacy_authorization(api):
    r=api.client.get("/api/jobs",headers=api.headers("foreign","A"))
    assert r.status_code==404
    assert "authorization_revision" not in api.db.organizations.find_one({"id":"A"})


def test_configured_audience_and_browser_party(api,monkeypatch):
    monkeypatch.setenv("CLERK_JWT_AUDIENCE","linearopt")
    good=api.headers(azp="http://127.0.0.1:3000",aud="linearopt")
    assert api.client.get("/api/jobs/job-A",headers=good).status_code==200
    assert api.client.get("/api/jobs/job-A",headers=api.headers(aud="another-app")).status_code==401
    assert api.client.get("/api/jobs/job-A",headers=api.headers()).status_code==401


def test_issuer_is_derived_from_configuration_not_request(api,monkeypatch):
    import base64
    monkeypatch.setattr(clerk_auth,"_expected_issuer",_REAL_ISSUER)
    encoded=base64.b64encode(b"local.identity.example$").decode()
    monkeypatch.setattr(clerk_auth,"_publishable_key",lambda:"pk_test_"+encoded)
    assert api.client.get("/api/jobs/job-A",headers=api.headers()).status_code==200
    monkeypatch.setattr(clerk_auth,"_publishable_key",lambda:"invalid")
    assert api.client.get("/api/jobs/job-A",headers=api.headers()).status_code==401


def test_required_index_failure_blocks_startup_and_worker(api,monkeypatch):
    from pymongo.errors import OperationFailure
    class UnavailableCollection:
        async def find_one(self,*args,**kwargs):
            return None  # no restore quarantine; the required index must still fail
        async def create_indexes(self,*args,**kwargs):
            raise OperationFailure("Synthetic index failure")
    class UnavailableDB:
        def __getitem__(self,name):return UnavailableCollection()
    monkeypatch.setattr(server,"db",UnavailableDB())
    started=[]
    async def forbidden_worker():started.append(True)
    monkeypatch.setattr(server,"worker_loop",forbidden_worker)
    with pytest.raises(RuntimeError,match="Required database indexes"):
        api.client.portal.call(server.startup)
    assert started==[]


def test_required_indexes_are_installed_successfully(api):
    api.client.portal.call(server.ensure_indexes)
    indexes=api.db.organizations.index_information()
    assert indexes["id"]["unique"] and "members_user" in indexes


def test_inventory_structural_edits_preserve_price_by_stable_identity(api):
    api.db.materials.update_one({"id":"material-A"},{"$push":{"stock_lengths":{"length_mm":2000.5,"quantity":1,"unit_cost":"123.45"}}})
    h=api.headers("inventory_manager")
    rows=api.client.get("/api/materials",headers=h).json()["items"][0]["stock_lengths"]
    first,second=rows
    body={"version":1,"code":"M","stock_lengths":[{**second,"quantity":3},
                                          {**first,"quantity":4},{"length_mm":3000,"quantity":2}]}
    r=api.client.put("/api/materials/material-A",json=body,headers=h)
    assert r.status_code==200
    no_money(r.json())
    stored=api.db.materials.find_one({"id":"material-A"})["stock_lengths"]
    assert [s.get("unit_cost") for s in stored]==["123.45",PRICE,None]
    assert stored[0]["id"]==second["id"] and stored[1]["id"]==first["id"]
    assert stored[0]["length_mm"]=="2000.5" and stored[1]["quantity"]==4
    # IDs are persisted, not recalculated from a row's new position/length/price.
    reread=api.client.get("/api/materials",headers=h).json()["items"][0]["stock_lengths"]
    assert [s["id"] for s in reread]==[s["id"] for s in stored]
    assert api.client.put("/api/materials/material-A",json={"code":"M","stock_lengths":reread[:-1]},headers=h).status_code==403


def test_catalog_explicit_zero_and_clear_remain_distinct(api):
    base = {"code": "FREE", "stock_lengths": [{"length_mm": 1100, "unit_cost": "0"}]}
    created = api.client.post("/api/materials", json=base, headers=api.headers()).json()
    row = created["stock_lengths"][0]
    assert row["unit_cost"] == "0"
    path = "/api/materials/" + created["id"]
    body = {"version": 1, "code": "FREE", "stock_lengths": [row]}
    body["stock_lengths"][0]["unit_cost"] = None
    assert api.client.put(path, json=body, headers=api.headers("inventory_manager")).status_code == 403
    cleared = api.client.put(path, json=body, headers=api.headers())
    assert cleared.status_code == 200 and "unit_cost" not in cleared.json()["stock_lengths"][0]


def test_idempotent_job_price_presence_and_canonical_hash(api):
    h = {**api.headers(), "Idempotency-Key": "stock-prices"}
    problem = copy.deepcopy(SMALL)
    problem["stocks"] += [{"code": "T", "length_mm": 1000, "unit_cost": "0"}]
    first = api.client.post("/api/jobs", json={"problem": problem}, headers=h)
    assert first.status_code == 201
    assert "unit_cost" not in first.json()["input"]["stocks"][0]
    assert first.json()["input"]["stocks"][1]["unit_cost"] == "0"
    same = {"problem": {**problem, "stocks": list(reversed(problem["stocks"]))}}
    assert api.client.post("/api/jobs", json=same, headers=h).json()["id"] == first.json()["id"]
    problem["stocks"][0]["unit_cost"] = "0"
    problem["stocks"][1].pop("unit_cost")
    assert api.client.post("/api/jobs", json={"problem": problem}, headers=h).status_code == 409
    second = api.client.post("/api/jobs", json={"problem": problem}, headers=api.headers())
    assert second.status_code == 201 and second.json()["problem_hash"] == first.json()["problem_hash"]


@pytest.mark.parametrize("identity", ["foreign", "duplicate"])
def test_stock_row_identity_cannot_copy_or_duplicate_confidential_price(api,identity):
    h=api.headers("inventory_manager")
    row=api.client.get("/api/materials",headers=h).json()["items"][0]["stock_lengths"][0]
    rows=[{**row,"id":"foreign-stock"}] if identity=="foreign" else [row,row]
    r=api.client.put("/api/materials/material-A",json={"code":"M","stock_lengths":rows},headers=h)
    assert r.status_code==422
    no_money(r.json())
    assert api.db.materials.find_one({"id":"material-A"})["stock_lengths"][0]["unit_cost"]==PRICE
