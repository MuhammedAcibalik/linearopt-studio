import os
from time import time

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from typing import Annotated, Optional
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pymongo.errors import PyMongoError

import billing_sandbox
import core
from core import PLANS, ROLES, Principal, audit, create_org, current_user, db, get_principal, require
import access
from openapi_models import ERROR_RESPONSES, MeOut, OkOut, OrganizationDetailOut, OrganizationSummaryOut
import presentation
import usage_accounting

router = APIRouter(prefix="/api")


class OrgIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class SandboxReceipt(BaseModel):
    revision: int
    cursor: int
    state: str
    event: str


class UsageMetric(BaseModel):
    total: str | None
    observed: int
    missing: int


class UsagePeriod(BaseModel):
    month: str
    attempts: int
    outcomes: dict[str, int]
    metrics: dict[str, UsageMetric]
    report_payload_bytes: str | None
    recorded_report_responses: int
    retained_result_bson_byte_ms: str | None = None
    retained_result_documents: int | None = None


Month = Annotated[str, Query(pattern=r"^20[0-9]{2}-(0[1-9]|1[0-2])$")]


class UsageRates(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tariff: str = Field(min_length=1, max_length=80)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    cpu_second_minor: int = Field(strict=True, ge=0, le=10**9)
    gib_hour_minor: int = Field(strict=True, ge=0, le=10**9)


class UsageClose(BaseModel):
    month: str
    rates: UsageRates
    closed_at: str
    measurements: UsagePeriod
    worker_subtotal_minor: str | None
    storage_byte_hours: str | None
    network_bytes: str | None


class UsageReconciliation(UsageClose):
    matches_current: bool


class ClosedUsageStatus(BaseModel):
    currency: str
    worker_subtotal_minor: str | None
    matches_current: bool


class UsageOverview(UsagePeriod):
    closed: ClosedUsageStatus | None = None


@router.get("/orgs/current/usage", response_model=UsageOverview, responses=ERROR_RESPONSES)
async def measured_usage(month: Month, p: Principal = Depends(require("cost:read"))):
    try:
        measures = await usage_accounting.rollup(db, p.org_id, *usage_accounting.interval(month))
        if closed := await usage_accounting.read_period(db, p.org_id, month):
            public = usage_accounting.public_period(closed)
            return {**measures, "closed": {"currency": public["rates"]["currency"],
                "worker_subtotal_minor": public["worker_subtotal_minor"],
                "matches_current": usage_accounting.matches_measurements(public["measurements"], measures)}}
        return measures
    except PyMongoError:
        raise HTTPException(503, "Usage measurements unavailable") from None


@router.post("/orgs/current/usage/period", response_model=UsageClose, responses=ERROR_RESPONSES,
             dependencies=[Depends(require("org:manage"))])
async def close_usage_period(month: Month, rates: UsageRates, p: Principal = Depends(require("cost:read"))):
    try:
        return await usage_accounting.close_period(db, p.org_id, p.user_id, month, rates.model_dump())
    except PyMongoError:
        raise HTTPException(503, "Usage close outcome unavailable, retry with the same tariff") from None


@router.get("/orgs/current/usage/period", response_model=UsageReconciliation, responses=ERROR_RESPONSES)
async def reconcile_usage_period(month: Month, p: Principal = Depends(require("cost:read"))):
    try:
        return await usage_accounting.reconcile_period(db, p.org_id, month)
    except PyMongoError:
        raise HTTPException(503, "Usage reconciliation unavailable") from None


def sandbox_key():
    key = os.environ.get("LINEAROPT_BILLING_SANDBOX_KEY", "")
    if (core.ENV == "live" or os.environ.get("CLERK_SECRET_KEY", "").startswith("sk_live_")
            or os.environ.get("CLERK_PUBLISHABLE_KEY", "").startswith("pk_live_")
            or os.environ.get("LINEAROPT_MANAGED_ROLE")
            or os.environ.get("LINEAROPT_BILLING_SANDBOX") != "true" or len(key.encode()) < 32):
        return None
    return key


@router.post("/billing/sandbox/events", response_model=SandboxReceipt, responses=ERROR_RESPONSES)
async def sandbox_event(request: Request, signature: str = Header(default="", alias="X-Sandbox-Signature", max_length=100)):
    if not (key := sandbox_key()):
        raise HTTPException(404, "Sandbox not available")
    body = await request.body()
    if len(body) > 4096:
        raise HTTPException(413, "Sandbox event is too large")
    if not billing_sandbox.verify_signature(key, signature, body):
        raise HTTPException(401, "Invalid sandbox signature")
    try:
        event = billing_sandbox.Event.model_validate_json(body)
    except ValidationError:
        raise HTTPException(422, "Invalid sandbox event") from None
    organizations = await db.organizations.find({"billing_sandbox_account": event.account}, {"id": 1}).limit(2).to_list(2)
    if len(organizations) != 1:
        raise HTTPException(404, "Sandbox account unavailable")
    return await billing_sandbox.accept(db, organizations[0]["id"], event)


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
    if isinstance(org.get("job_admissions"), dict):
        usage["reserved_jobs"] = len(org["job_admissions"])
    billing = {"provider": "unassigned", "status": "not_configured",
               "message": "Purchases are unavailable. The workspace plan governs available capacity."}
    if sandbox_key() and (account := org.get("billing_sandbox_account")):
        if ledger := await db.billing_sandbox.find_one({"_id": p.org_id, "account": account}):
            if not billing_sandbox.valid_ledger(ledger):
                raise HTTPException(503, "Sandbox subscription requires reconciliation")
            billing.update(status="local_simulation", simulated_subscription=billing_sandbox.public_state(ledger, time()))
    return {"org": presentation.organization(org), "role": p.org_role, "permissions": sorted(__import__("core").PERMS[p.org_role]),
            "entitlements": PLANS[p.plan], "usage": usage, "roles": ROLES, "billing": billing}


@router.patch("/orgs/current", responses={200: {"model": OkOut}, **ERROR_RESPONSES})
async def rename_org(body: OrgIn, p: Principal = Depends(require("org:manage"))):
    await db.organizations.update_one({"id": p.org_id}, {"$set": {"name": body.name.strip()}})
    await audit(p, "org.rename", "organization", p.org_id)
    return {"ok": True}
