from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr

from core import RANK, ROLES, Principal, audit, db, new_id, now_iso, require
import access
import presentation

router = APIRouter(prefix="/api/team")


class InviteIn(BaseModel):
    email: EmailStr
    role: str


class RoleIn(BaseModel):
    role: str


def _check_grant(p: Principal, role: str):
    access.grant({"role": p.org_role}, role)


@router.get("")
async def list_team(p: Principal = Depends(require("team:read"))):
    org = await access.organization(p.org_id)
    members = [presentation.membership(m) for m in org["members"]]
    users = {u["user_id"]: u for u in await db.users.find({"user_id": {"$in": [m["user_id"] for m in members]}},
                                                           {"_id": 0, "user_id": 1, "name": 1}).to_list(1000)}
    for m in members:
        m["name"] = users.get(m["user_id"], {}).get("name")
    invites = await db.invitations.find({"org_id": p.org_id, "status": "pending"}, {"_id": 0}).to_list(500)
    return {"members": members, "invitations": [presentation.invitation(i) for i in invites],
            "roles": [r for r in ROLES if RANK[r] <= RANK[p.org_role]]}


@router.post("/invite", status_code=201)
async def invite(body: InviteIn, p: Principal = Depends(require("team:manage"))):
    _check_grant(p, body.role)
    email = body.email.lower()
    generation = await access.authorize_invite(p.org_id, p.user_id, email, body.role)
    inv = {"id": new_id(), "org_id": p.org_id, "email": email, "role": body.role, "status": "pending",
           "invited_by": p.user_id, "created_at": now_iso(), "generation": generation}
    await db.invitations.update_many({"org_id": p.org_id, "email": email, "status": "pending",
                                      "generation": {"$ne": generation}}, {"$set": {"status": "revoked"}})
    await db.invitations.update_one({"org_id": p.org_id, "email": email, "status": "pending"}, {"$setOnInsert": inv},
                                    upsert=True)
    inv = await db.invitations.find_one({"org_id": p.org_id, "email": email, "status": "pending"}, {"_id": 0})
    await audit(p, "team.invite", "invitation", inv["id"], detail={"role": inv["role"]})
    return presentation.invitation(inv)


@router.delete("/invitations/{inv_id}")
async def revoke_invite(inv_id: str, p: Principal = Depends(require("team:manage"))):
    await access.mutate(p.org_id, lambda org: access.grant(access.member(org, user_id=p.user_id), "viewer"))
    r = await db.invitations.update_one({"id": inv_id, "org_id": p.org_id, "status": "pending"},
                                        {"$set": {"status": "revoked"}})
    if not r.matched_count:
        raise HTTPException(status_code=404, detail="Not found")
    await audit(p, "team.invite_revoke", "invitation", inv_id)
    return {"ok": True}


@router.patch("/{membership_id}")
async def change_role(membership_id: str, body: RoleIn, p: Principal = Depends(require("team:manage"))):
    _check_grant(p, body.role)
    previous = await access.change(p.org_id, p.user_id, membership_id, body.role)
    await audit(p, "team.role_change", "membership", membership_id, detail={"from": previous, "to": body.role})
    return {"ok": True}


@router.delete("/{membership_id}")
async def remove_member(membership_id: str, p: Principal = Depends(require("team:manage"))):
    await access.change(p.org_id, p.user_id, membership_id, remove=True)
    await audit(p, "team.remove", "membership", membership_id)
    return {"ok": True}
