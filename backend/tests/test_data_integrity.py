"""Real standalone MongoDB, synthetic identities/data, deterministic failure injection."""
import copy
from concurrent.futures import ThreadPoolExecutor
import threading

from fastapi import HTTPException
from pymongo.errors import AutoReconnect, OperationFailure
import pytest

from test_authorization import api, mongo_store, core, access, materials, PRICE, ROLES, no_money
import material_history as history


def material(api, role="inventory_manager"):
    return api.client.get("/api/materials", headers=api.headers(role)).json()["items"][0]


def save(api, body, role="inventory_manager", key=None):
    headers = api.headers(role)
    if key:
        headers["Idempotency-Key"] = key
    return api.client.put("/api/materials/material-A", json=body, headers=headers)


@pytest.mark.parametrize("price", ["0", PRICE])
@pytest.mark.parametrize("role", ROLES)
def test_length_policy_is_independent_of_hidden_price(api, role, price):
    api.db.materials.update_one({"id": "material-A"}, {"$set": {"stock_lengths.0.unit_cost": price}})
    body = material(api, role)
    body["stock_lengths"][0]["length_mm"] = "1500"
    r = save(api, body, role)
    allowed = role in {"owner", "admin", "planning_manager"}
    assert r.status_code == (200 if allowed else 403)
    stored = api.db.materials.find_one({"id": "material-A"})
    assert stored["stock_lengths"][0]["length_mm"] == ("1500" if allowed else "1000")
    assert stored["stock_lengths"][0]["unit_cost"] == price
    if role not in {"owner", "admin", "planning_manager", "financial_viewer"}:
        no_money(r.json())


@pytest.mark.parametrize("field,value", [("code", "NEW"), ("family", "wood"), ("supplier", "Other")])
@pytest.mark.parametrize("price", ["0", PRICE])
def test_inventory_cannot_reidentify_priced_or_zero_rows(api, field, value, price):
    api.db.materials.update_one({"id": "material-A"}, {"$set": {"stock_lengths.0.unit_cost": price}})
    body = material(api)
    body[field] = value
    r = save(api, body)
    assert r.status_code == 403
    no_money(r.json())
    assert api.db.materials.find_one({"id": "material-A"})["version"] == 1


def test_version_required_and_stale_client_cannot_overwrite_newer_edit(api):
    body = material(api)
    body.pop("version")
    assert save(api, body).status_code == 428
    body["version"] = 1
    body["description"] = "First"
    assert save(api, body).status_code == 200
    body["description"] = "Stale"
    assert save(api, body).status_code == 409
    assert api.db.materials.find_one({"id": "material-A"})["description"] == "First"
    assert api.db.material_history.count_documents({}) == 1


def test_concurrent_quantity_saves_have_one_atomic_winner(api, monkeypatch):
    body = material(api)
    barrier = threading.Barrier(2)
    original = core.Repo.update
    async def race(repo, query, update):
        import asyncio
        await asyncio.to_thread(barrier.wait, 5)
        return await original(repo, query, update)
    monkeypatch.setattr(core.Repo, "update", race)
    bodies = [copy.deepcopy(body), copy.deepcopy(body)]
    for qty, b in enumerate(bodies):
        b["stock_lengths"][0]["quantity"] = qty + 1
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda b: save(api, b), bodies))
    assert sorted(r.status_code for r in responses) == [200, 409]
    stored = api.db.materials.find_one({"id": "material-A"})
    assert stored["version"] == 2 and stored["stock_lengths"][0]["unit_cost"] == PRICE
    assert api.db.material_history.count_documents({}) == 1


@pytest.mark.parametrize("stage", ["archive-before", "archive-after", "outbox-prune"])
def test_archive_failure_preserves_history_and_recovery_is_idempotent(api, monkeypatch, stage):
    from motor.motor_asyncio import AsyncIOMotorCollection
    original = AsyncIOMotorCollection.update_one
    failed = False
    async def fail(collection, query, update, *args, **kwargs):
        nonlocal failed
        target = collection.name == ("materials" if stage == "outbox-prune" else "material_history")
        if not failed and target and (stage != "outbox-prune" or "$pull" in update):
            failed = True
            if stage == "archive-after":
                await original(collection, query, update, *args, **kwargs)
            raise AutoReconnect("synthetic test write failure")
        return await original(collection, query, update, *args, **kwargs)
    monkeypatch.setattr(AsyncIOMotorCollection, "update_one", fail)
    body = material(api)
    body["stock_lengths"][0]["quantity"] = 4
    r = save(api, body, key="archive-failure")
    assert r.status_code == 200 and r.json()["history_status"] == "pending"
    no_money(r.json())
    stored = api.db.materials.find_one({"id": "material-A"})
    assert stored["version"] == 2 and len(stored["history_outbox"]) == 1
    entry = stored["history_outbox"][0]
    assert entry["before"]["stock_lengths"][0]["quantity"] == 10
    assert entry["after"]["stock_lengths"][0]["quantity"] == 4
    assert entry["actor_id"] == "inventory_manager"
    assert entry["before"]["stock_lengths"][0]["unit_cost"] == PRICE
    assert api.client.portal.call(history.recover, core.db) == 1
    assert api.client.portal.call(history.recover, core.db) == 0
    assert api.db.material_history.count_documents({}) == 1
    assert api.db.materials.find_one({"id": "material-A"})["history_outbox"] == []
    replay = save(api, body, key="archive-failure")
    assert replay.status_code == 200 and replay.json()["version"] == 2
    assert api.db.material_history.count_documents({}) == 1


@pytest.mark.parametrize("committed", [False, True])
def test_write_failure_and_unknown_commit_retry(api, monkeypatch, committed):
    original = core.Repo.update
    failed = False
    async def fail(repo, query, update):
        nonlocal failed
        if not failed:
            failed = True
            if committed:
                await original(repo, query, update)
            raise AutoReconnect("synthetic lost acknowledgement")
        return await original(repo, query, update)
    monkeypatch.setattr(core.Repo, "update", fail)
    body = material(api)
    body["description"] = "Retried"
    assert save(api, body, key="retry-safe").status_code == 503
    stored = api.db.materials.find_one({"id": "material-A"})
    assert stored["version"] == (2 if committed else 1)
    assert len(stored.get("history_outbox", [])) == int(committed)
    assert save(api, body, key="retry-safe").status_code == 200
    assert api.db.materials.find_one({"id": "material-A"})["version"] == 2
    assert api.db.material_history.count_documents({}) == 1
    body["description"] = "Different payload"
    assert save(api, body, key="retry-safe").status_code == 409


def test_history_bound_fails_closed_without_changing_data(api, monkeypatch):
    monkeypatch.setattr(history, "MAX_PENDING", 0)
    before = api.db.materials.find_one({"id": "material-A"})
    assert save(api, material(api)).status_code == 503
    assert api.db.materials.find_one({"id": "material-A"}) == before
    assert api.db.material_history.count_documents({}) == 0


def test_creation_commits_history_even_when_archive_unavailable(api, monkeypatch):
    async def fail(*args):
        raise OperationFailure("synthetic denied archive write")
    monkeypatch.setattr(history, "drain", fail)
    r = api.client.post("/api/materials", headers=api.headers("inventory_manager"),
                        json={"code": "NEW", "stock_lengths": [{"length_mm": "1000", "quantity": 3}]})
    assert r.status_code == 201 and r.json()["history_status"] == "pending"
    stored = api.db.materials.find_one({"code": "NEW"})
    assert stored["history_outbox"][0]["before"] is None
    assert stored["history_outbox"][0]["after"]["version"] == 1
    no_money(r.json())


def invitation(api, identity="new-invite", email="new@example.com"):
    api.client.get("/api/team", headers=api.headers())
    inv = {"id": identity, "org_id": "A", "email": email, "role": "viewer", "status": "pending",
           "invited_by": "owner", "generation": 0}
    api.db.invitations.insert_one(inv.copy())
    return inv, {"user_id": email.split("@")[0], "email": email, "email_verified": True}


@pytest.mark.parametrize("attempt", range(8))
def test_concurrent_accept_and_revoke_have_one_authoritative_decision(api, attempt):
    inv, user = invitation(api)
    def accept():
        try:
            api.client.portal.call(access.accept, inv, user)
            return 200
        except HTTPException as exc:
            return exc.status_code
    def revoke():
        return api.client.delete("/api/team/invitations/" + inv["id"], headers=api.headers()).status_code
    with ThreadPoolExecutor(2) as pool:
        a, r = pool.submit(accept), pool.submit(revoke)
        a, r = a.result(), r.result()
    org = api.db.organizations.find_one({"id": "A"})
    terminal = access.decision(org, inv["id"])
    if terminal["status"] == "accepted":
        assert (a, r) == (200, 409) and access.member(org, user_id=user["user_id"])
    else:
        assert (a, r) == (403, 200) and not access.member(org, user_id=user["user_id"])
    api.client.portal.call(access.mirror_invitation, inv)
    assert api.db.invitations.find_one({"id": inv["id"]})["status"] == terminal["status"]


def test_duplicate_acceptance_and_removal_replay_never_recreates_access(api):
    inv, user = invitation(api)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: api.client.portal.call(access.accept, inv, user), range(4)))
    org = api.db.organizations.find_one({"id": "A"})
    matches = [m for m in org["members"] if m["user_id"] == user["user_id"]]
    assert len(matches) == 1
    api.client.portal.call(access.change, "A", "owner", matches[0]["id"], None, True)
    api.client.portal.call(access.accept, inv, user)
    assert not access.member(api.db.organizations.find_one({"id": "A"}), user_id=user["user_id"])


def test_failed_invitation_mirror_does_not_undo_revocation_or_acceptance(api, monkeypatch):
    from motor.motor_asyncio import AsyncIOMotorCollection
    original = AsyncIOMotorCollection.update_one
    async def fail(collection, *args, **kwargs):
        if collection.name == "invitations":
            raise AutoReconnect("synthetic invitation mirror outage")
        return await original(collection, *args, **kwargs)
    inv, user = invitation(api)
    monkeypatch.setattr(AsyncIOMotorCollection, "update_one", fail)
    assert api.client.delete("/api/team/invitations/" + inv["id"], headers=api.headers()).status_code == 200
    assert api.db.invitations.find_one({"id": inv["id"]})["status"] == "pending"
    with pytest.raises(HTTPException) as e:
        api.client.portal.call(access.accept, inv, user)
    assert e.value.status_code == 403
    assert api.client.get("/api/team", headers=api.headers()).json()["invitations"] == []
    monkeypatch.setattr(AsyncIOMotorCollection, "update_one", original)
    api.client.portal.call(access.mirror_invitation, inv)
    assert api.db.invitations.find_one({"id": inv["id"]})["status"] == "revoked"


def test_concurrent_duplicate_invites_are_one_pending_identity(api):
    def invite(_):
        return api.client.post("/api/team/invite", headers=api.headers(), json={"email": "same@example.com", "role": "viewer"})
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(invite, range(4)))
    assert all(r.status_code == 201 for r in results)
    assert len({r.json()["id"] for r in results}) == 1
    assert api.db.invitations.count_documents({"status": "pending"}) == 1


def test_concurrent_migration_is_one_time_and_legacy_history_stays_immutable(api):
    before = list(api.db.memberships.find({}).sort("id", 1))
    with ThreadPoolExecutor(6) as pool:
        responses = list(pool.map(lambda _: api.client.get("/api/team", headers=api.headers()), range(6)))
    assert all(r.status_code == 200 for r in responses)
    org = api.db.organizations.find_one({"id": "A"})
    assert org["authorization_revision"] == 0 and org["roster_migration"]["protocol"] == 1
    assert api.client.delete("/api/team/membership-A-viewer", headers=api.headers()).status_code == 200
    for _ in range(3):
        assert api.client.get("/api/me", headers=api.headers("viewer")).status_code == 200
        assert api.client.get("/api/jobs", headers=api.headers("viewer")).status_code == 404
    assert list(api.db.memberships.find({}).sort("id", 1)) == before
    assert not access.member(api.db.organizations.find_one({"id": "A"}), user_id="viewer")


@pytest.mark.parametrize("corruption", ["role", "missing-id", "duplicate-id", "no-owner"])
def test_invalid_legacy_roster_fails_closed_without_modifying_history(api, corruption):
    if corruption == "role":
        api.db.memberships.update_one({"user_id": "viewer"}, {"$set": {"role": "unknown"}})
    elif corruption == "missing-id":
        api.db.memberships.update_one({"user_id": "viewer"}, {"$unset": {"id": ""}})
    elif corruption == "duplicate-id":
        api.db.memberships.update_one({"user_id": "viewer"}, {"$set": {"id": "membership-A-owner"}})
    else:
        api.db.memberships.update_one({"user_id": "owner"}, {"$set": {"role": "admin"}})
    before = list(api.db.memberships.find({}).sort("user_id", 1))
    assert api.client.get("/api/team", headers=api.headers()).status_code == 503
    assert "authorization_revision" not in api.db.organizations.find_one({"id": "A"})
    assert list(api.db.memberships.find({}).sort("user_id", 1)) == before


def test_migration_write_failure_leaves_legacy_authority_recoverable(api, monkeypatch):
    from motor.motor_asyncio import AsyncIOMotorCollection
    original = AsyncIOMotorCollection.update_one
    async def fail(collection, query, update, *args, **kwargs):
        if collection.name == "organizations" and "roster_migration" in update.get("$set", {}):
            raise AutoReconnect("synthetic migration failure")
        return await original(collection, query, update, *args, **kwargs)
    monkeypatch.setattr(AsyncIOMotorCollection, "update_one", fail)
    with pytest.raises(AutoReconnect):
        api.client.portal.call(access.organization, "A")
    assert "authorization_revision" not in api.db.organizations.find_one({"id": "A"})
    monkeypatch.setattr(AsyncIOMotorCollection, "update_one", original)
    assert api.client.get("/api/team", headers=api.headers()).status_code == 200
    assert api.db.memberships.count_documents({"org_id": "A"}) == len(ROLES)


def test_financial_retry_after_role_demotion_uses_current_projection(api):
    body = material(api, "planning_manager")
    assert save(api, body, "planning_manager", "role-change-retry").status_code == 200
    api.client.portal.call(access.change, "A", "owner", "membership-A-planning_manager", "inventory_manager")
    # A financial payload is still forbidden even when it was accepted previously.
    assert save(api, body, "planning_manager", "role-change-retry").status_code == 403
    no_money(material(api, "planning_manager"))


def test_legacy_history_is_never_rewritten_by_recovery(api):
    legacy = {"id": "material-A", "org_id": "A", "history_id": "legacy-event", "version": 0,
              "stock_lengths": [{"unit_cost": PRICE}], "archived_at": "legacy"}
    api.db.material_history.insert_one(legacy.copy())
    before = api.db.material_history.find_one({"history_id": "legacy-event"})
    assert save(api, material(api)).status_code == 200
    api.client.portal.call(history.recover, core.db)
    assert api.db.material_history.find_one({"history_id": "legacy-event"}) == before


@pytest.mark.parametrize("attempt", range(4))
def test_concurrent_existing_member_removal_fences_pending_acceptance(api, attempt):
    inv, user = invitation(api, email="viewer@example.com")
    user["user_id"] = "viewer"
    def accept():
        try:
            api.client.portal.call(access.accept, inv, user)
        except HTTPException as exc:
            assert exc.status_code == 403
    with ThreadPoolExecutor(2) as pool:
        accepted = pool.submit(accept)
        removed = pool.submit(api.client.delete, "/api/team/membership-A-viewer", headers=api.headers())
        accepted.result()
        assert removed.result().status_code == 200
    assert not access.member(api.db.organizations.find_one({"id": "A"}), user_id="viewer")
    # A stale accept snapshot can never recreate a removed member on retry.
    try:
        api.client.portal.call(access.accept, inv, user)
    except HTTPException as exc:
        assert exc.status_code == 403
    assert not access.member(api.db.organizations.find_one({"id": "A"}), user_id="viewer")


def test_authorization_cas_rechecks_demoted_inviter_on_conflict(api, monkeypatch):
    from motor.motor_asyncio import AsyncIOMotorCollection
    inv, user = invitation(api)
    inv["invited_by"] = "admin"
    inv["role"] = "planning_manager"
    original = AsyncIOMotorCollection.update_one
    raced = False
    async def race(collection, query, update, *args, **kwargs):
        nonlocal raced
        if collection.name == "organizations" and not raced and "invitation_decisions" in update.get("$set", {}):
            raced = True
            api.db.organizations.update_one({"id": "A"}, {"$set": {"members.$[actor].role": "viewer"},
                "$inc": {"authorization_revision": 1}}, array_filters=[{"actor.user_id": "admin"}])
        return await original(collection, query, update, *args, **kwargs)
    monkeypatch.setattr(AsyncIOMotorCollection, "update_one", race)
    with pytest.raises(HTTPException) as exc:
        api.client.portal.call(access.accept, inv, user)
    assert exc.value.status_code == 403 and raced
    org = api.db.organizations.find_one({"id": "A"})
    assert not access.member(org, user_id=user["user_id"])
    assert access.decision(org, inv["id"])["status"] == "revoked"


def test_roster_migration_loser_does_not_overwrite_newer_member_change(api, monkeypatch):
    from motor.motor_asyncio import AsyncIOMotorCollection
    original = AsyncIOMotorCollection.update_one
    raced = False
    async def race(collection, query, update, *args, **kwargs):
        nonlocal raced
        if collection.name == "organizations" and "roster_migration" in update.get("$set", {}) and not raced:
            raced = True
            winner = copy.deepcopy(update["$set"])
            winner["authorization_revision"] = 1
            next(m for m in winner["members"] if m["user_id"] == "viewer")["role"] = "operator"
            api.db.organizations.update_one(query, {"$set": winner})
        return await original(collection, query, update, *args, **kwargs)
    monkeypatch.setattr(AsyncIOMotorCollection, "update_one", race)
    org = api.client.portal.call(access.organization, "A")
    assert raced and org["authorization_revision"] == 1
    assert access.member(org, user_id="viewer")["role"] == "operator"
    assert api.db.memberships.find_one({"org_id": "A", "user_id": "viewer"})["role"] == "viewer"


def test_financial_legacy_length_edit_cannot_silently_reset_price(api):
    r = save(api, {"version": 1, "code": "M", "stock_lengths": [{"length_mm": "2000", "quantity": 3}]}, "owner")
    assert r.status_code == 422
    assert api.db.materials.find_one({"id": "material-A"})["stock_lengths"][0]["unit_cost"] == PRICE
    body = material(api, "owner")
    body["stock_lengths"][0].pop("unit_cost")
    body["stock_lengths"][0]["length_mm"] = "2000"
    assert save(api, body, "owner").status_code == 200
    assert api.db.materials.find_one({"id": "material-A"})["stock_lengths"][0]["unit_cost"] == PRICE


def test_explicit_and_omitted_prices_are_different_idempotent_requests(api):
    body = material(api, "owner")
    body["stock_lengths"][0].pop("unit_cost")
    assert save(api, body, "owner", "omitted-price").status_code == 200
    body["stock_lengths"][0]["unit_cost"] = "0"
    assert save(api, body, "owner", "omitted-price").status_code == 409
    assert api.db.materials.find_one({"id": "material-A"})["stock_lengths"][0]["unit_cost"] == PRICE


def test_standalone_database_is_actually_used(api):
    assert "setName" not in api.db.client.admin.command("hello")
    assert history.DURABLE.document == {"w": "majority", "j": True}


def run_operator(api, script, *args):
    import subprocess
    import sys
    from pathlib import Path
    from test_authorization import TEST_URI
    # Deliberately do not inherit environment credentials into operator smoke tests.
    env = {"MONGO_URL": TEST_URI, "DB_NAME": api.db.name, "CORS_ORIGINS": "http://127.0.0.1:3000",
           "CLERK_SECRET_KEY": "", "CLERK_PUBLISHABLE_KEY": "", "OPENBLAS_NUM_THREADS": "1"}
    return subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1] / "scripts" / script), *args],
                          env=env, capture_output=True, text=True, timeout=20)


def test_operator_migration_dry_run_apply_and_retry_preserve_legacy(api):
    before = list(api.db.memberships.find({}).sort("id", 1))
    organizations = list(api.db.organizations.find({}).sort("id", 1))
    dry = run_operator(api, "migrate_organization_rosters.py")
    assert dry.returncode == 0 and "initialized: 0; invalid: 0" in dry.stdout
    assert list(api.db.organizations.find({}).sort("id", 1)) == organizations
    applied = run_operator(api, "migrate_organization_rosters.py", "--apply")
    assert applied.returncode == 0 and "initialized: 2; invalid: 0" in applied.stdout
    retried = run_operator(api, "migrate_organization_rosters.py", "--apply")
    assert retried.returncode == 0 and "Checked: 0; initialized: 0; invalid: 0" in retried.stdout
    assert list(api.db.memberships.find({}).sort("id", 1)) == before


def test_operator_recovery_drains_durable_backlog(api, monkeypatch):
    async def fail(*args):
        raise AutoReconnect("synthetic archive outage")
    monkeypatch.setattr(history, "drain", fail)
    assert save(api, material(api)).json()["history_status"] == "pending"
    result = run_operator(api, "recover_material_history.py")
    assert result.returncode == 0 and "Recovered materials: 1; pending materials: 0" in result.stdout
    assert api.db.material_history.count_documents({}) == 1
    assert api.db.materials.find_one({"id": "material-A"})["history_outbox"] == []


@pytest.mark.parametrize("committed", [False, True])
def test_creation_write_failure_never_separates_material_from_history(api, monkeypatch, committed):
    original = core.Repo.insert
    async def fail(repo, doc):
        if committed:
            await original(repo, doc)
        raise AutoReconnect("synthetic creation acknowledgement failure")
    monkeypatch.setattr(core.Repo, "insert", fail)
    response = api.client.post("/api/materials", headers=api.headers("inventory_manager"), json={"code": "CREATE-FAIL"})
    assert response.status_code == 503
    stored = api.db.materials.find_one({"code": "CREATE-FAIL"})
    if committed:
        assert stored["version"] == 1 and len(stored["history_outbox"]) == 1
        api.client.portal.call(history.recover, core.db)
        assert api.db.material_history.count_documents({"id": stored["id"]}) == 1
    else:
        assert stored is None and api.db.material_history.count_documents({}) == 0


def test_concurrent_same_key_retry_commits_one_event(api, monkeypatch):
    body = material(api)
    original = core.Repo.update
    barrier = threading.Barrier(2)
    async def race(repo, query, update):
        import asyncio
        await asyncio.to_thread(barrier.wait, 5)
        return await original(repo, query, update)
    monkeypatch.setattr(core.Repo, "update", race)
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda _: save(api, body, key="same-key"), range(2)))
    assert [r.status_code for r in responses] == [200, 200]
    assert {r.json()["version"] for r in responses} == {2}
    assert api.db.materials.find_one({"id": "material-A"})["version"] == 2
    api.client.portal.call(history.recover, core.db)
    assert api.db.material_history.count_documents({}) == 1
