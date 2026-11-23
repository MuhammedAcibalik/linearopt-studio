"""Identity, tenancy, authorization, audit and entitlements (domain-independent core)."""
import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Optional

import requests
from fastapi import Depends, HTTPException, Request
from pymongo import AsyncMongoClient, MongoClient
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from clerk_auth import require_user
import access
from pymongo.errors import DuplicateKeyError, PyMongoError
from pymongo.write_concern import WriteConcern

_mongo_options = dict(serverSelectionTimeoutMS=3000, connectTimeoutMS=3000, socketTimeoutMS=5000)
client = AsyncMongoClient(os.environ["MONGO_URL"], **_mongo_options)
sync_client = MongoClient(os.environ["MONGO_URL"], connect=False, **_mongo_options)
db = client[os.environ["DB_NAME"]]
sync_db = sync_client[os.environ["DB_NAME"]]
log = logging.getLogger("linearopt")
ENV = "live" if os.environ.get("CLERK_PUBLISHABLE_KEY", "").startswith("pk_live_") else "preview"
DURABLE = WriteConcern(w='majority',j=True,wtimeout=3000)

from policy import ROLES, RANK, PERMS, PLANS


async def close_database():
    try:
        await client.close()
    finally:
        sync_client.close()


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


async def create_org(name: str, kind: str, user: dict, idempotency_key=None) -> dict:
    if kind == 'organization':
        from organization_store import OrganizationStore
        return await run_in_threadpool(OrganizationStore(sync_db).execute, user['user_id'], name, idempotency_key)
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
        try:
            await access.accept(inv, {**user, "email_verified": verified})
        except HTTPException as exc:
            if exc.status_code not in (403, 402):
                raise
        await access.mirror_invitation(inv)


async def current_user(auth: dict = Depends(require_user)) -> dict:
    uid = auth["user_id"]
    u = await db.users.find_one({"user_id": uid}, {"_id": 0})
    if u is None:
        try:
            email, verified, name = await run_in_threadpool(_clerk_user, uid)
        except requests.RequestException:
            raise HTTPException(status_code=503, detail="Identity provider temporarily unavailable; retry")
        doc = {"user_id": uid, "email": email, "email_verified": verified, "name": name, "env": ENV,
               "platform_role": None, "personal_org_id": new_id(), "created_at": now_iso(), "provisioning_audit_pending": True}
        await db.users.with_options(write_concern=DURABLE).update_one({"user_id": uid}, {"$setOnInsert": doc}, upsert=True)
        u = await db.users.find_one({"user_id": uid}, {"_id": 0})
    # An interrupted user insert must not permanently strand its personal org.
    # setOnInsert preserves every existing roster/plan and concurrent winner.
    if not await db.organizations.find_one({"id": u["personal_org_id"]}, {"id": 1}):
        org = {"id": u["personal_org_id"], "name": f"{u.get('name') or u['email']} · Kişisel", "kind": "personal",
               "plan": "personal", "created_by": uid, "created_at": now_iso()}
        org.update(authorization_revision=0, members=[{
            "id": new_id(), "org_id": org["id"], "user_id": uid, "email": u["email"],
            "role": "owner", "created_at": now_iso()}])
        try:
            await db.organizations.with_options(write_concern=DURABLE).update_one({"id": org["id"]}, {"$setOnInsert": org}, upsert=True)
        except DuplicateKeyError:
            if not await db.organizations.find_one({"id": org["id"]}):
                raise
    if u.get("provisioning_audit_pending"):
        event_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "linearopt-first-sign-in:" + uid))
        event = {"id": event_id, "user_id": uid, "org_id": u["personal_org_id"], "action": "user.first_sign_in",
                 "resource_type": "user", "resource_id": uid, "outcome": "allow", "detail": None, "at": u["created_at"]}
        try:
            await db.audit_events.with_options(write_concern=DURABLE).update_one({"id": event_id}, {"$setOnInsert": event}, upsert=True)
        except DuplicateKeyError:
            if not await db.audit_events.find_one({"id": event_id}):
                raise
        except PyMongoError:
            import telemetry
            telemetry.increment('audit_failure')
            raise
        await db.users.with_options(write_concern=DURABLE).update_one({"user_id": uid}, {"$unset": {"provisioning_audit_pending": ""}})
    # Invitation mirrors are similarly recoverable without granting stale access.
    await accept_invitations(u)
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
    from pymongo.errors import PyMongoError
    try:
        await db.audit_events.with_options(write_concern=DURABLE).insert_one({"id": new_id(), "user_id": user_id, "org_id": org_id, "action": action,
                                          "resource_type": rtype, "resource_id": rid, "outcome": outcome,
                                          "detail": detail, "at": now_iso()})
    except PyMongoError:
        import telemetry
        telemetry.increment("audit_failure")
        raise


async def audit(p: Principal, action, rtype, rid, outcome="allow", detail=None):
    await audit_raw(p.user_id, p.org_id, action, rtype, rid, outcome, detail)
