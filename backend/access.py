"""Atomic tenant membership authority, including safe legacy migration.

Membership changes use a single organization-document compare-and-swap. This
works on standalone MongoDB and prevents stale grants and concurrent last-owner
removal without process-local locks or expiring distributed locks. The old
memberships collection is a read-only migration source after initialization.
"""
from copy import deepcopy
from hashlib import sha256

from fastapi import HTTPException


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


async def organization(org_id, required_user=None):
    from core import db
    org = await db.organizations.find_one({"id": org_id}, {"_id": 0})
    if not org:
        raise HTTPException(404, "Workspace not found")
    if "authorization_revision" not in org:
        if required_user is not None and not await db.memberships.find_one({"org_id": org_id, "user_id": required_user}):
            raise HTTPException(404, "Workspace not found")
        legacy = await db.memberships.find({"org_id": org_id}, {"_id": 0}).to_list(None)
        if len({m["user_id"] for m in legacy}) != len(legacy) or len({m["id"] for m in legacy}) != len(legacy):
            raise HTTPException(503, "Workspace authorization requires repair")
        await db.organizations.update_one({"id": org_id, "authorization_revision": {"$exists": False}},
                                          {"$set": {"members": legacy, "authorization_revision": 0}})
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
        res = await db.organizations.update_one(
            {"id": org_id, "authorization_revision": current["authorization_revision"]},
            {"$set": {"members": updated["members"],
                      "invitation_generations": updated.get("invitation_generations", {})},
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


async def accept(inv, user):
    from core import PLANS, new_id, now_iso

    if not user.get("email_verified") or user["email"].lower() != inv["email"].lower():
        raise HTTPException(403, "Invitation requires the verified invited identity")

    def op(org):
        grant(member(org, user_id=inv["invited_by"]), inv["role"])
        if generation(org, inv["email"]) != inv.get("generation", 0):
            raise HTTPException(403, "Invitation no longer authorized")
        if member(org, user_id=user["user_id"]):
            return
        if len(org["members"]) >= PLANS[org.get("plan", "personal")]["max_members"]:
            raise HTTPException(402, "Member limit of current plan reached")
        org["members"].append({"id": new_id(), "org_id": org["id"], "user_id": user["user_id"],
                               "email": user["email"], "role": inv["role"], "created_at": now_iso()})

    await mutate(inv["org_id"], op)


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
