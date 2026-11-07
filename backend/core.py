"""Identity, tenancy, authorization, audit and entitlements (domain-independent core)."""
import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Optional

import requests
from fastapi import Depends, HTTPException, Request
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from pymongo import ReturnDocument

from clerk_auth import require_user
import access

client = AsyncIOMotorClient(os.environ["MONGO_URL"])
db = client[os.environ["DB_NAME"]]
log = logging.getLogger("linearopt")
ENV = "live" if os.environ.get("CLERK_PUBLISHABLE_KEY", "").startswith("pk_live_") else "preview"

ROLES = ["owner", "admin", "planning_manager", "planner", "inventory_manager", "operator", "financial_viewer", "viewer"]
RANK = {r: len(ROLES) - i for i, r in enumerate(ROLES)}
_READ = {"project:read", "material:read", "job:read", "team:read"}
_ALL = _READ | {"project:write", "material:write", "job:run", "job:cancel", "team:manage", "org:manage", "cost:read"}
PERMS = {
    "owner": _ALL,
    "admin": _ALL,
    "planning_manager": _READ | {"project:write", "material:write", "job:run", "job:cancel", "cost:read"},
    "planner": _READ | {"project:write", "job:run", "job:cancel"},
    "inventory_manager": _READ | {"material:write"},
    "operator": _READ,
    "financial_viewer": _READ | {"cost:read"},
    "viewer": _READ,
}
PLANS = {
    "personal": {"max_members": 1, "max_projects": 25, "concurrent_jobs": 1, "max_time_limit_s": 60},
    "professional": {"max_members": 5, "max_projects": 250, "concurrent_jobs": 2, "max_time_limit_s": 300},
    "business": {"max_members": 25, "max_projects": 2500, "concurrent_jobs": 4, "max_time_limit_s": 900},
    "enterprise": {"max_members": 500, "max_projects": 100000, "concurrent_jobs": 16, "max_time_limit_s": 3600},
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id() -> str:
    return str(uuid.uuid4())


class Principal(BaseModel):
    user_id: str
    email: str
    name: Optional[str] = None
    platform_role: Optional[str] = None
    org_id: str
    org_role: str
    plan: str

    def can(self, perm: str) -> bool:
        return perm in PERMS.get(self.org_role, set())

    @property
    def entitlements(self) -> dict:
        return PLANS[self.plan]


def _clerk_user(uid: str):
    r = requests.get(f"https://api.clerk.com/v1/users/{uid}", timeout=10,
                     headers={"Authorization": f"Bearer {os.environ['CLERK_SECRET_KEY']}", "User-Agent": "linearopt"})
    r.raise_for_status()
    j = r.json()
    emails = j.get("email_addresses") or []
    e = next((x for x in emails if x["id"] == j.get("primary_email_address_id")), emails[0] if emails else None)
    email = (e or {}).get("email_address", "").lower()
    verified = ((e or {}).get("verification") or {}).get("status") == "verified"
    name = " ".join(x for x in [j.get("first_name"), j.get("last_name")] if x) or None
    return email, verified, name


async def create_org(name: str, kind: str, user: dict) -> dict:
    org = {"id": new_id(), "name": name, "kind": kind, "plan": "personal" if kind == "personal" else "professional",
           "created_by": user["user_id"], "created_at": now_iso()}
    owner = {"id": new_id(), "org_id": org["id"], "user_id": user["user_id"],
             "email": user["email"], "role": "owner", "created_at": now_iso()}
    org.update(members=[owner], authorization_revision=0)
    await db.organizations.insert_one(dict(org))
    return org


async def accept_invitations(user: dict):
    pending = await db.invitations.find({"email": user["email"], "status": "pending"}, {"_id": 0}).to_list(None)
    if not pending:
        return
    # Cached profile data cannot prove that this identity still owns the invited address.
    try:
        email, verified, _ = await run_in_threadpool(_clerk_user, user["user_id"])
    except requests.RequestException:
        raise HTTPException(503, "Identity provider temporarily unavailable; retry")
    if not verified or email != user["email"]:
        return
    for inv in pending:
        claimed = await db.invitations.find_one_and_update(
            {"id": inv["id"], "email": email, "status": "pending"},
            {"$set": {"status": "accepted", "accepted_at": now_iso()}}, return_document=ReturnDocument.AFTER)
        if claimed:
            try:
                await access.accept(claimed, {**user, "email_verified": verified})
            except HTTPException:
                await db.invitations.update_one({"id": inv["id"]}, {"$set": {"status": "revoked"}})


async def current_user(auth: dict = Depends(require_user)) -> dict:
    uid = auth["user_id"]
    u = await db.users.find_one({"user_id": uid}, {"_id": 0})
    if u is None:
        try:
            email, verified, name = await run_in_threadpool(_clerk_user, uid)
        except requests.RequestException:
            raise HTTPException(status_code=503, detail="Identity provider temporarily unavailable; retry")
        doc = {"user_id": uid, "email": email, "email_verified": verified, "name": name, "env": ENV,
               "platform_role": None, "personal_org_id": new_id(), "created_at": now_iso()}
        res = await db.users.update_one({"user_id": uid}, {"$setOnInsert": doc}, upsert=True)
        u = await db.users.find_one({"user_id": uid}, {"_id": 0})
        if res.upserted_id is not None:
            org = {"id": u["personal_org_id"], "name": f"{name or email} · Kişisel", "kind": "personal",
                   "plan": "personal", "created_by": uid, "created_at": now_iso()}
            org.update(authorization_revision=0, members=[{
                "id": new_id(), "org_id": org["id"], "user_id": uid, "email": email,
                "role": "owner", "created_at": now_iso()}])
            await db.organizations.insert_one(dict(org))
            await accept_invitations(u)
            await audit_raw(uid, org["id"], "user.first_sign_in", "user", uid)
    return u


async def get_principal(request: Request, u: dict = Depends(current_user)) -> Principal:
    org_id = request.headers.get("x-org-id") or u["personal_org_id"]
    org = await access.organization(org_id, required_user=u["user_id"])
    m = access.member(org, user_id=u["user_id"])
    if not m or m.get("role") not in ROLES:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return Principal(user_id=u["user_id"], email=u["email"], name=u.get("name"), platform_role=u.get("platform_role"),
                     org_id=org_id, org_role=m["role"], plan=org.get("plan", "personal"))


def require(perm: str):
    async def dep(p: Principal = Depends(get_principal)) -> Principal:
        if not p.can(perm):
            await audit(p, f"deny:{perm}", "permission", perm, outcome="deny")
            raise HTTPException(status_code=403, detail=f"Missing permission: {perm}")
        return p
    return dep


async def require_platform_admin(request: Request, auth: dict = Depends(require_user),
                                 u: dict = Depends(current_user)) -> dict:
    """Privileged access needs ALL of: DB grant made by the offline provisioning script, the immutable Clerk user id in
    PLATFORM_ADMIN_USER_IDS, a verified email, a non-test identity in live, and (when REQUIRE_ADMIN_MFA=true) a
    second factor in the session token."""
    allow = {x.strip() for x in os.environ.get("PLATFORM_ADMIN_USER_IDS", "").split(",") if x.strip()}
    claims = auth.get("claims", {})
    fva = claims.get("fva") or [-1, -1]
    reasons = []
    if u.get("platform_role") != "platform_admin":
        reasons.append("no provisioned grant")
    if u["user_id"] not in allow:
        reasons.append("identity not allow-listed")
    if not u.get("email_verified"):
        reasons.append("email not verified")
    if ENV == "live" and "+clerk_test" in (u.get("email") or ""):
        reasons.append("test identity")
    if os.environ.get("REQUIRE_ADMIN_MFA") == "true" and (len(fva) < 2 or fva[1] is None or fva[1] < 0):
        reasons.append("second factor required")
    if reasons:
        await audit_raw(u["user_id"], None, "platform.admin_access", "platform", "ops", outcome="deny", detail=reasons)
        raise HTTPException(status_code=403, detail="Platform administrator only")
    await audit_raw(u["user_id"], None, "platform.admin_access", "platform", "ops")
    return u


class Repo:
    """Tenant-scoped repository: every query is forced into the principal's organization."""

    def __init__(self, collection: str, p: Principal):
        self.c = db[collection]
        self.org = p.org_id

    def _q(self, q: dict) -> dict:
        return {**q, "org_id": self.org}

    async def find(self, q=None, sort=("created_at", -1), skip=0, limit=50):
        cur = self.c.find(self._q(q or {}), {"_id": 0}).sort(*sort).skip(skip).limit(limit)
        return await cur.to_list(limit)

    async def count(self, q=None):
        return await self.c.count_documents(self._q(q or {}))

    async def get(self, rid: str, projection=None):
        doc = await self.c.find_one(self._q({"id": rid}), projection or {"_id": 0})
        if not doc:
            raise HTTPException(status_code=404, detail="Not found")
        return doc

    async def insert(self, doc: dict) -> dict:
        doc = {**doc, "org_id": self.org}
        await self.c.insert_one(dict(doc))
        return doc

    async def update(self, q: dict, update: dict):
        return await self.c.update_one(self._q(q), update)


async def audit_raw(user_id, org_id, action, rtype, rid, outcome="allow", detail=None):
    await db.audit_events.insert_one({"id": new_id(), "user_id": user_id, "org_id": org_id, "action": action,
                                      "resource_type": rtype, "resource_id": rid, "outcome": outcome,
                                      "detail": detail, "at": now_iso()})


async def audit(p: Principal, action, rtype, rid, outcome="allow", detail=None):
    await audit_raw(p.user_id, p.org_id, action, rtype, rid, outcome, detail)
