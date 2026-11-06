from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr

from core import RANK, ROLES, Principal, audit, db, new_id, now_iso, require

router = APIRouter(prefix="/api/team")


class InviteIn(BaseModel):
    email: EmailStr
    role: str


class RoleIn(BaseModel):
    role: str


def _check_grant(p: Principal, role: str):
    if role not in ROLES:
        raise HTTPException(status_code=422, detail="Unknown role")
    if RANK[role] > RANK[p.org_role]:
        raise HTTPException(status_code=403, detail="Cannot grant a role above your own")


@router.get("")
async def list_team(p: Principal = Depends(require("team:read"))):
    members = await db.memberships.find({"org_id": p.org_id}, {"_id": 0}).to_list(1000)
    users = {u["user_id"]: u for u in await db.users.find({"user_id": {"$in": [m["user_id"] for m in members]}},
                                                           {"_id": 0, "user_id": 1, "name": 1}).to_list(1000)}
    for m in members:
        m["name"] = users.get(m["user_id"], {}).get("name")
    invites = await db.invitations.find({"org_id": p.org_id, "status": "pending"}, {"_id": 0}).to_list(500)
    return {"members": members, "invitations": invites, "roles": [r for r in ROLES if RANK[r] <= RANK[p.org_role]]}


@router.post("/invite", status_code=201)
async def invite(body: InviteIn, p: Principal = Depends(require("team:manage"))):
    _check_grant(p, body.role)
    email = body.email.lower()
    total = await db.memberships.count_documents({"org_id": p.org_id}) + \
        await db.invitations.count_documents({"org_id": p.org_id, "status": "pending"})
    if total >= p.entitlements["max_members"]:
        raise HTTPException(status_code=402, detail="Member limit of current plan reached")
    if await db.memberships.find_one({"org_id": p.org_id, "email": email}):
        raise HTTPException(status_code=409, detail="Already a member")
    inv = {"id": new_id(), "org_id": p.org_id, "email": email, "role": body.role, "status": "pending",
           "invited_by": p.user_id, "created_at": now_iso()}
    await db.invitations.update_one({"org_id": p.org_id, "email": email, "status": "pending"}, {"$setOnInsert": inv},
                                    upsert=True)
    inv = await db.invitations.find_one({"org_id": p.org_id, "email": email, "status": "pending"}, {"_id": 0})
    await audit(p, "team.invite", "invitation", inv["id"], detail={"role": body.role})
    return inv


@router.delete("/invitations/{inv_id}")
async def revoke_invite(inv_id: str, p: Principal = Depends(require("team:manage"))):
    r = await db.invitations.update_one({"id": inv_id, "org_id": p.org_id, "status": "pending"},
                                        {"$set": {"status": "revoked"}})
    if not r.matched_count:
        raise HTTPException(status_code=404, detail="Not found")
    return {"ok": True}


async def _owners_left(org_id, excluding):
    return await db.memberships.count_documents({"org_id": org_id, "role": "owner", "id": {"$ne": excluding}})


@router.patch("/{membership_id}")
async def change_role(membership_id: str, body: RoleIn, p: Principal = Depends(require("team:manage"))):
    _check_grant(p, body.role)
    m = await db.memberships.find_one({"id": membership_id, "org_id": p.org_id}, {"_id": 0})
    if not m:
        raise HTTPException(status_code=404, detail="Not found")
    if RANK[m["role"]] > RANK[p.org_role]:
        raise HTTPException(status_code=403, detail="Cannot modify a member above your role")
    if m["role"] == "owner" and body.role != "owner" and not await _owners_left(p.org_id, membership_id):
        raise HTTPException(status_code=409, detail="Keep at least one owner")
    await db.memberships.update_one({"id": membership_id, "org_id": p.org_id}, {"$set": {"role": body.role}})
    await audit(p, "team.role_change", "membership", membership_id, detail={"from": m["role"], "to": body.role})
    return {"ok": True}


@router.delete("/{membership_id}")
async def remove_member(membership_id: str, p: Principal = Depends(require("team:manage"))):
    m = await db.memberships.find_one({"id": membership_id, "org_id": p.org_id}, {"_id": 0})
    if not m:
        raise HTTPException(status_code=404, detail="Not found")
    if RANK[m["role"]] > RANK[p.org_role]:
        raise HTTPException(status_code=403, detail="Cannot remove a member above your role")
    if m["role"] == "owner" and not await _owners_left(p.org_id, membership_id):
        raise HTTPException(status_code=409, detail="Keep at least one owner")
    await db.memberships.delete_one({"id": membership_id, "org_id": p.org_id})
    await audit(p, "team.remove", "membership", membership_id)
    return {"ok": True}
