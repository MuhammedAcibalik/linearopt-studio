"""Atomic tenant membership authority, including safe legacy migration.

Membership changes use a single organization-document compare-and-swap. This
works on standalone MongoDB and prevents stale grants and concurrent last-owner
removal without process-local locks or expiring distributed locks. The old
memberships collection is a read-only migration source after initialization.
"""
from copy import deepcopy
from hashlib import sha256

from fastapi import HTTPException
from pymongo.write_concern import WriteConcern


def member(org, user_id=None, membership_id=None):
    return next((m for m in org.get("members", []) if
                 (m.get("user_id") == user_id if user_id is not None else m.get("id") == membership_id)), None)


def generation(org, email):
    return org.get("invitation_generations", {}).get(sha256(email.lower().encode()).hexdigest(), 0)


def grant(actor, role):
    from core import PERMS, RANK
    if role not in PERMS:
        raise HTTPException(422, "Unknown role")
    if not actor or "team:manage" not in PERMS.get(actor.get("role"), set()):
        raise HTTPException(403, "Missing permission: team:manage")
    if RANK[role] > RANK[actor["role"]] or not PERMS[role] <= PERMS[actor["role"]]:
        raise HTTPException(403, "Cannot grant a role above your own")


def validate_legacy_roster(legacy, org_id):
    from core import ROLES
    valid = all(all(isinstance(m.get(k), str) and m[k] for k in ("id", "user_id", "email"))
                and m.get("role") in ROLES and m.get("org_id") == org_id for m in legacy)
    if not valid or not any(m["role"] == "owner" for m in legacy) or \
            len({m["user_id"] for m in legacy}) != len(legacy) or len({m["id"] for m in legacy}) != len(legacy):
        raise HTTPException(503, "Workspace authorization requires repair")


async def organization(org_id, required_user=None):
    from core import db
    org = await db.organizations.find_one({"id": org_id}, {"_id": 0})
    if not org:
        raise HTTPException(404, "Workspace not found")
    if "authorization_revision" not in org:
        if required_user is not None and not await db.memberships.find_one({"org_id": org_id, "user_id": required_user}):
            raise HTTPException(404, "Workspace not found")
        legacy = await db.memberships.find({"org_id": org_id}, {"_id": 0}).to_list(None)
        from core import now_iso
        validate_legacy_roster(legacy, org_id)
        await db.organizations.with_options(write_concern=WriteConcern(w="majority", j=True)).update_one(
            {"id": org_id, "authorization_revision": {"$exists": False}},
            {"$set": {"members": legacy, "authorization_revision": 0,
                      "roster_migration": {"protocol": 1, "source": "memberships", "at": now_iso()}}})
        org = await db.organizations.find_one({"id": org_id}, {"_id": 0})
    return org


async def workspaces(user_id):
    from core import db
    # Initialize legacy organizations before querying the canonical roster.
    legacy = await db.memberships.distinct("org_id", {"user_id": user_id})
    for org_id in legacy:
        if await db.organizations.count_documents({"id": org_id, "authorization_revision": {"$exists": False}}):
            await organization(org_id)
    return await db.organizations.find({"members.user_id": user_id}, {"_id": 0}).to_list(None)


async def mutate(org_id, operation):
    from core import db
    for _ in range(20):
        current = await organization(org_id)
        updated = deepcopy(current)
        value = operation(updated)
        res = await db.organizations.with_options(write_concern=WriteConcern(w="majority", j=True)).update_one(
            {"id": org_id, "authorization_revision": current["authorization_revision"]},
            {"$set": {"members": updated["members"],
                      "invitation_generations": updated.get("invitation_generations", {}),
                      "invitation_decisions": updated.get("invitation_decisions", {})},
             "$inc": {"authorization_revision": 1}})
        if res.matched_count:
            return value
    raise HTTPException(409, "Workspace membership changed; retry the operation")


async def authorize_invite(org_id, actor_id, email, role):
    from core import PLANS, db
    pending = await db.invitations.count_documents({"org_id": org_id, "status": "pending"})

    def op(org):
        grant(member(org, user_id=actor_id), role)
        if any(m["email"].lower() == email for m in org["members"]):
            raise HTTPException(409, "Already a member")
        if len(org["members"]) + pending >= PLANS[org.get("plan", "personal")]["max_members"]:
            raise HTTPException(402, "Member limit of current plan reached")
        return generation(org, email)

    return await mutate(org_id, op)


def decision(org, inv_id):
    return org.get("invitation_decisions", {}).get(sha256(inv_id.encode()).hexdigest())


def _decide(org, inv, status, user_id=None):
    from core import now_iso
    from bson import BSON
    org.setdefault("invitation_decisions", {})[sha256(inv["id"].encode()).hexdigest()] = {
        "id": inv["id"], "status": status, "user_id": user_id, "at": now_iso()}
    if len(BSON.encode(org)) > 12 * 1024 * 1024:
        raise HTTPException(503, "Workspace authorization storage requires maintenance")


async def accept(inv, user):
    from core import PLANS, new_id, now_iso

    if not user.get("email_verified") or user["email"].lower() != inv["email"].lower():
        raise HTTPException(403, "Invitation requires the verified invited identity")

    def op(org):
        terminal = decision(org, inv["id"])
        if terminal:
            # Accepted replay never reinstates a removed member or upgrades an existing one.
            return terminal["status"] == "accepted" and terminal["user_id"] == user["user_id"]
        try:
            grant(member(org, user_id=inv["invited_by"]), inv["role"])
        except HTTPException:
            _decide(org, inv, "revoked")
            return False
        if generation(org, inv["email"]) != inv.get("generation", 0):
            _decide(org, inv, "revoked")
            return False
        if not member(org, user_id=user["user_id"]):
            if len(org["members"]) >= PLANS[org.get("plan", "personal")]["max_members"]:
                raise HTTPException(402, "Member limit of current plan reached")
            org["members"].append({"id": new_id(), "org_id": org["id"], "user_id": user["user_id"],
                                   "email": user["email"], "role": inv["role"], "created_at": now_iso()})
        _decide(org, inv, "accepted", user["user_id"])
        return True

    if not await mutate(inv["org_id"], op):
        raise HTTPException(403, "Invitation no longer authorized")


async def revoke(inv, actor_id):
    def op(org):
        grant(member(org, user_id=actor_id), "viewer")
        terminal = decision(org, inv["id"])
        if (terminal and terminal["status"] == "accepted") or inv.get("status") == "accepted":
            raise HTTPException(409, "Invitation already accepted; remove the membership instead")
        _decide(org, inv, "revoked")
    await mutate(inv["org_id"], op)


async def mirror_invitation(inv):
    """Recoverable display mirror; only organization CAS decisions grant/revoke access."""
    from core import db
    from pymongo.errors import PyMongoError
    terminal = decision(await organization(inv["org_id"]), inv["id"])
    if not terminal:
        return
    try:
        await db.invitations.update_one({"id": inv["id"], "org_id": inv["org_id"]},
                                        {"$set": {"status": terminal["status"], "decided_at": terminal["at"]}})
    except PyMongoError:
        pass  # Next pending-list/sign-in pass retries; the canonical decision is durable.


async def change(org_id, actor_id, membership_id, role=None, remove=False):
    def op(org):
        actor = member(org, user_id=actor_id)
        target = member(org, membership_id=membership_id)
        if not target:
            raise HTTPException(404, "Not found")
        grant(actor, target["role"])
        if not remove:
            grant(actor, role)
        if target["role"] == "owner" and (remove or role != "owner") and \
                sum(m["role"] == "owner" for m in org["members"]) <= 1:
            raise HTTPException(409, "Keep at least one owner")
        previous = target["role"]
        if remove:
            org["members"].remove(target)
            key = sha256(target["email"].lower().encode()).hexdigest()
            org.setdefault("invitation_generations", {})[key] = generation(org, target["email"]) + 1
        else:
            target["role"] = role
        return previous

    return await mutate(org_id, op)
