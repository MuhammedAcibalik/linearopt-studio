from fastapi import APIRouter, Depends, Header, HTTPException
from typing import Optional
from pydantic import BaseModel, Field

from core import PLANS, ROLES, Principal, audit, create_org, current_user, db, get_principal, require
import access
from openapi_models import ERROR_RESPONSES, MeOut, OkOut, OrganizationDetailOut, OrganizationSummaryOut
import presentation

router = APIRouter(prefix="/api")


class OrgIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)


@router.get("/me", responses={200: {"model": MeOut}, 401: ERROR_RESPONSES[401]})
async def me(u: dict = Depends(current_user)):
    orgs = await access.workspaces(u["user_id"])
    return {"user": {k: u.get(k) for k in ("user_id", "email", "name", "platform_role", "personal_org_id")},
            "workspaces": [{"org_id": o["id"], "role": access.member(o, user_id=u["user_id"])["role"],
                            "name": o["name"], "kind": o["kind"], "plan": o["plan"]}
                           for o in orgs if access.member(o, user_id=u["user_id"]).get("role") in ROLES]}


@router.post("/orgs", status_code=201, responses={201: {"model": OrganizationSummaryOut}, **ERROR_RESPONSES})
async def create_organization(body: OrgIn, u: dict = Depends(current_user),
                              idempotency_key: Optional[str] = Header(default=None, min_length=1, max_length=100)):
    org = await create_org(body.name, "organization", u, idempotency_key)
    return presentation.organization(org)


@router.get("/orgs/current", responses={200: {"model": OrganizationDetailOut}, 401: ERROR_RESPONSES[401], 403: ERROR_RESPONSES[403]})
async def current_org(p: Principal = Depends(get_principal)):
    org = await access.organization(p.org_id)
    usage = {"members": len(org["members"]),
             "projects": org["active_project_count"] if "active_project_count" in org else
                         await db.projects.count_documents({"org_id": p.org_id, "status": {"$ne": "archived"}}),
             "active_jobs": await db.jobs.count_documents({"org_id": p.org_id, "state": {"$in": ["QUEUED", "RUNNING", "VERIFYING"]}}),
             "jobs_total": await db.jobs.count_documents({"org_id": p.org_id})}
    return {"org": presentation.organization(org), "role": p.org_role, "permissions": sorted(__import__("core").PERMS[p.org_role]),
            "entitlements": PLANS[p.plan], "usage": usage, "roles": ROLES,
            "billing": {"provider": "iyzico", "status": "not_configured",
                        "message": "Iyzico merchant credentials are not configured; plans cannot be purchased yet."}}


@router.patch("/orgs/current", responses={200: {"model": OkOut}, **ERROR_RESPONSES})
async def rename_org(body: OrgIn, p: Principal = Depends(require("org:manage"))):
    await db.organizations.update_one({"id": p.org_id}, {"$set": {"name": body.name.strip()}})
    await audit(p, "org.rename", "organization", p.org_id)
    return {"ok": True}
