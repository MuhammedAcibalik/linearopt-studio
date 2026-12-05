"""Order-bound HTTP admission against the actual disposable Mongo replica set."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import os
from threading import Event

import pytest

import order_binding
from inventory import InventoryStore
from order_binding import valid_restored_binding
from inventory_partition import PartitionedInventory
from test_authorization import SMALL, api, mongo_store  # noqa: F401
from test_inventory_partition import URI


pytestmark = [
    pytest.mark.skipif(os.getenv("RUN_INVENTORY_REPLICA_TESTS") != "1",
                       reason="isolated replica-set qualification lane"),
    pytest.mark.parametrize("mongo_store", [URI], indirect=True),
]


def create_sale(api, org="A", user="owner"):
    headers = api.headers(user, org)
    customer = api.client.post("/api/inventory/customers", json={"name": "Test customer", "reference": "R1"},
                               headers={**headers, "Idempotency-Key": "customer-" + org})
    assert customer.status_code == 201, customer.json()
    line = {"code": "P", "material": "DEFAULT", "quantity": 2, "length_units": 40_000}
    sale = {"customer_id": customer.json()["customer_id"], "reference": "R2", "due": "2026-12-20", "lines": [line]}
    response = api.client.post("/api/inventory/sales", json=sale, headers={**headers, "Idempotency-Key": "sale-" + org})
    assert response.status_code == 201, response.json()
    return response.json()["sale_id"], sale


def revise(api, sale_id, sale):
    newer = {**sale, "lines": [{**sale["lines"][0], "quantity": 3}], "order_version": 1}
    response = api.client.post(f"/api/inventory/sales/{sale_id}/revisions", json=newer,
                               headers={**api.headers(), "Idempotency-Key": "change-order"})
    assert response.status_code == 200, response.json()


def body(sale_id, project="project-A"):
    return {"name": "Bound", "problem": deepcopy(SMALL), "project_id": project,
            "sale_binding": {"sale_id": sale_id, "version": 1}}


def post(api, payload, key="order-submit", user="owner"):
    return api.client.post("/api/jobs", json=payload, headers={**api.headers(user), "Idempotency-Key": key})


def ledger(api):
    counters = api.db.organizations.find_one({"id": "A"}, {"job_counters": 1}) or {}
    return (api.db.jobs.count_documents({}), api.db.job_submissions.count_documents({}),
            api.db.inventory.find_one({"_id": "A"}, {"reservations": 1, "lots": 1, "order_admission_fence": 1}),
            counters.get("job_counters"))


@pytest.mark.parametrize("field,value,status", [
    ("quantity", 3, 422), ("quantity", 0, 422), ("length_mm", "400.01", 422),
    ("material", "OTHER", 422), ("code", "Y", 422), ("version", 2, 409),
    ("sale_id", "0" * 64, 404), ("project_id", "project-B", 404),
])
def test_rejected_binding_has_no_job_or_inventory_effect(api, field, value, status):
    sale_id, _ = create_sale(api)
    payload = body(sale_id)
    if field in {"version", "sale_id"}:
        payload["sale_binding"][field] = value
    elif field == "project_id":
        payload[field] = value
    else:
        payload["problem"]["parts"][0][field] = value
    before = ledger(api)
    response = post(api, payload)
    assert response.status_code == status, response.json()
    assert ledger(api) == before


def test_foreign_sale_is_not_visible_and_independent_job_still_works(api):
    foreign, _ = create_sale(api, "B", "foreign")
    before = ledger(api)
    assert post(api, body(foreign)).status_code == 404
    assert ledger(api) == before
    independent = body(foreign)
    independent.pop("sale_binding")
    response = post(api, independent)
    assert response.status_code == 201, response.json()
    assert "sale_binding" not in response.json()


@pytest.mark.parametrize("partitioned", [False, True])
def test_exact_binding_replay_survives_sale_update_without_a_new_job(api, partitioned):
    sale_id, sale = create_sale(api)
    if partitioned:
        from types import SimpleNamespace
        from core import db
        store = InventoryStore(db, SimpleNamespace(org_id="A", user_id="owner"))
        api.client.portal.call(PartitionedInventory(store).migrate)
    payload = body(sale_id)
    response = post(api, payload)
    assert response.status_code == 201, response.json()
    job = response.json()
    saved = api.db.jobs.find_one({"id": job["id"]})
    assert job["sale_binding"] == saved["sale_binding"]
    assert saved["problem_hash"] == saved["canonical"]["hash"]
    assert len(job["sale_binding"]["demand_hash"]) == 64
    revise(api, sale_id, sale)
    assert valid_restored_binding(api.db, saved)
    assert not valid_restored_binding(api.db, {**saved, "sale_binding": {
        **saved["sale_binding"], "demand_hash": "0" * 64}})
    assert not valid_restored_binding(api.db, {**saved, "org_id": "B"})
    assert post(api, payload).json()["id"] == job["id"]
    assert post(api, payload, "new-key").status_code == 409
    assert api.db.jobs.count_documents({"sale_binding.sale_id": sale_id}) == 1


def test_revision_committed_between_snapshot_and_job_reservation(api, monkeypatch):
    sale_id, sale = create_sale(api)
    checked, resume = Event(), Event()
    original = order_binding.validate_order_binding

    def wait_after_read(sale_doc, binding, canonical):
        digest = original(sale_doc, binding, canonical)
        checked.set()
        assert resume.wait(timeout=8)
        return digest

    monkeypatch.setattr(order_binding, "validate_order_binding", wait_after_read)
    before_jobs = api.db.jobs.count_documents({})
    with ThreadPoolExecutor(max_workers=1) as threads:
        pending = threads.submit(post, api, body(sale_id))
        try:
            assert checked.wait(timeout=6)
            revise(api, sale_id, sale)
        finally:
            resume.set()
        response = pending.result(timeout=12)
    assert response.status_code == 409, response.json()
    assert api.db.jobs.count_documents({}) == before_jobs
    assert api.db.job_submissions.count_documents({}) == 0


def test_concurrent_attempts_with_same_key_create_one_immutable_job(api):
    sale_id, _ = create_sale(api)
    payload = body(sale_id)
    with ThreadPoolExecutor(max_workers=2) as threads:
        replies = list(threads.map(lambda _: post(api, payload), range(2)))
    assert [r.status_code for r in replies] == [201, 201]
    assert replies[0].json()["id"] == replies[1].json()["id"]
    assert api.db.jobs.count_documents({"sale_binding.sale_id": sale_id}) == 1


def test_existing_session_observes_role_revocation(api):
    sale_id, _ = create_sale(api)
    headers = {**api.headers("planning_manager"), "Idempotency-Key": "demoted"}
    principal = api.client.get("/api/orgs/current", headers=headers)
    assert principal.status_code == 200
    api.db.organizations.update_one({"id": "A", "members.user_id": "planning_manager"},
                                    {"$set": {"members.$.role": "viewer"}, "$inc": {"authorization_revision": 1}})
    before = ledger(api)
    response = api.client.post("/api/jobs", headers=headers, json=body(sale_id))
    assert response.status_code == 403, response.json()
    assert ledger(api) == before
