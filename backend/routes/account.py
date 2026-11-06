from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from core import PLANS, ROLES, Principal, accept_invitations, audit, create_org, current_user, db, get_principal, require

router = APIRouter(prefix="/api")


class OrgIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)


@router.get("/me")
async def me(u: dict = Depends(current_user)):
    await accept_invitations(u)
    ms = await db.memberships.find({"user_id": u["user_id"]}, {"_id": 0}).to_list(200)
    orgs = {o["id"]: o for o in await db.organizations.find({"id": {"$in": [m["org_id"] for m in ms]}}, {"_id": 0}).to_list(200)}
    return {"user": {k: u.get(k) for k in ("user_id", "email", "name", "platform_role", "personal_org_id")},
            "workspaces": [{"org_id": m["org_id"], "role": m["role"], "name": orgs[m["org_id"]]["name"],
                            "kind": orgs[m["org_id"]]["kind"], "plan": orgs[m["org_id"]]["plan"]}
                           for m in ms if m["org_id"] in orgs]}


@router.post("/orgs", status_code=201)
async def create_organization(body: OrgIn, u: dict = Depends(current_user)):
    owned = await db.organizations.count_documents({"created_by": u["user_id"], "kind": "organization"})
    if owned >= 10:
        raise HTTPException(status_code=409, detail="Organization limit reached")
    org = await create_org(body.name.strip(), "organization", u)
    return org


@router.get("/orgs/current")
async def current_org(p: Principal = Depends(get_principal)):
    org = await db.organizations.find_one({"id": p.org_id}, {"_id": 0})
    usage = {"members": await db.memberships.count_documents({"org_id": p.org_id}),
             "projects": await db.projects.count_documents({"org_id": p.org_id, "status": {"$ne": "archived"}}),
             "active_jobs": await db.jobs.count_documents({"org_id": p.org_id, "state": {"$in": ["QUEUED", "RUNNING", "VERIFYING"]}}),
             "jobs_total": await db.jobs.count_documents({"org_id": p.org_id})}
    return {"org": org, "role": p.org_role, "permissions": sorted(__import__("core").PERMS[p.org_role]),
            "entitlements": PLANS[p.plan], "usage": usage, "roles": ROLES,
            "billing": {"provider": "iyzico", "status": "not_configured",
                        "message": "Iyzico merchant credentials are not configured; plans cannot be purchased yet."}}


@router.patch("/orgs/current")
async def rename_org(body: OrgIn, p: Principal = Depends(require("org:manage"))):
    await db.organizations.update_one({"id": p.org_id}, {"$set": {"name": body.name.strip()}})
    await audit(p, "org.rename", "organization", p.org_id)
    return {"ok": True}
