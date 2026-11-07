import asyncio
import logging
import os
import uuid
from contextlib import suppress
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

from fastapi import FastAPI, HTTPException, Request  # noqa: E402
from fastapi.exceptions import RequestValidationError  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from pymongo import ASCENDING, DESCENDING, IndexModel  # noqa: E402
from starlette.middleware.cors import CORSMiddleware  # noqa: E402

from clerk_auth import clerk_router  # noqa: E402
from core import client, db
from job_store import JobStore  # noqa: E402
from routes import account, admin, jobs, materials, projects, team  # noqa: E402
from material_history import recovery_loop  # noqa: E402
from worker import worker_loop  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("linearopt")
MAX_BODY = 2 * 1024 * 1024

INDEXES = {
    "users": [IndexModel([("user_id", ASCENDING)], name="user_id", unique=True), IndexModel([("email", ASCENDING)], name="email")],
    "organizations": [IndexModel([("id", ASCENDING)], name="id", unique=True),
                      IndexModel([("members.user_id", ASCENDING)], name="members_user")],
    "memberships": [IndexModel([("org_id", ASCENDING), ("user_id", ASCENDING)], name="org_user", unique=True),
                    IndexModel([("user_id", ASCENDING)], name="user")],
    "invitations": [IndexModel([("email", ASCENDING), ("status", ASCENDING)], name="email_status"),
                    IndexModel([("org_id", ASCENDING), ("status", ASCENDING)], name="org_status"),
                    IndexModel([("org_id", ASCENDING), ("email", ASCENDING)], name="one_pending_email",
                               unique=True, partialFilterExpression={"status": "pending"})],
    "projects": [IndexModel([("org_id", ASCENDING), ("id", ASCENDING)], name="org_id_id", unique=True),
                 IndexModel([("org_id", ASCENDING), ("status", ASCENDING), ("updated_at", DESCENDING)], name="org_status_upd")],
    "materials": [IndexModel([("org_id", ASCENDING), ("code", ASCENDING)], name="org_code", unique=True),
                  IndexModel([("org_id", ASCENDING), ("id", ASCENDING)], name="org_id_id", unique=True)],
    "material_history": [IndexModel([("org_id", ASCENDING), ("history_id", ASCENDING)],
                                    name="org_history", unique=True,
                                    partialFilterExpression={"history_id": {"$type": "string"}})],
    "jobs": [IndexModel([("org_id", ASCENDING), ("id", ASCENDING)], name="org_id_id", unique=True),
             IndexModel([("id", ASCENDING)], name="id", unique=True),
             IndexModel([("org_id", ASCENDING), ("created_at", DESCENDING)], name="org_created"),
             IndexModel([("org_id", ASCENDING), ("project_id", ASCENDING)], name="org_project"),
             IndexModel([("state", ASCENDING), ("queued_at", ASCENDING)], name="state_queued"),
             IndexModel([("state", ASCENDING), ("lease_until", ASCENDING)], name="state_lease"),
             IndexModel([("state", ASCENDING), ("queued_at_server", ASCENDING)], name="state_server_queue"),
             IndexModel([("org_id", ASCENDING), ("idempotency_key", ASCENDING)], name="org_idem", unique=True,
                        partialFilterExpression={"idempotency_key": {"$type": "string"}})],
    "job_submissions": [IndexModel([("org_id", ASCENDING), ("id", ASCENDING)], name="org_submission", unique=True)],
    "worker_resources": [IndexModel([("id", ASCENDING)], name="resource_domain", unique=True)],
    "worker_telemetry": [IndexModel([("id", ASCENDING)], name="worker_identity", unique=True)],
    "audit_events": [IndexModel([("org_id", ASCENDING), ("at", DESCENDING)], name="org_at")],
}


async def ensure_indexes():
    for coll, models in INDEXES.items():
        for m in models:
            try:
                await db[coll].create_indexes([m])
            except Exception:
                log.error("Required index unavailable: %s.%s", coll, m.document["name"])
                raise RuntimeError("Required database indexes are unavailable") from None


async def ensure_worker_storage():
    # Fail startup before serving incompatible legacy job/admission authority.
    await asyncio.to_thread(JobStore(db.delegate).reconcile)


app = FastAPI(title="LinearOpt Studio API", version="0.1.0", docs_url="/api/docs", openapi_url="/api/openapi.json")


@app.middleware("http")
async def security_mw(request: Request, call_next):
    rid = request.headers.get("x-request-id") or str(uuid.uuid4())
    request.state.request_id = rid
    if int(request.headers.get("content-length") or 0) > MAX_BODY:
        return JSONResponse(status_code=413, content={"error": {"code": "payload_too_large", "message": "Request body too large"}, "request_id": rid})
    resp = await call_next(request)
    resp.headers["X-Request-ID"] = rid
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "private, no-store"
        vary = {s.strip() for s in resp.headers.get("Vary", "").split(",") if s.strip()}
        resp.headers["Vary"] = ", ".join(sorted(vary | {"Authorization", "Cookie", "X-Org-Id"}))
    if request.url.path.startswith("/api/") and not request.url.path.startswith("/api/docs"):
        resp.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    return resp


CODES = {400: "bad_request", 401: "unauthenticated", 402: "entitlement_exceeded", 403: "forbidden", 404: "not_found",
         409: "conflict", 413: "payload_too_large", 422: "validation_error", 428: "precondition_required", 429: "rate_limited", 503: "unavailable"}


@app.exception_handler(HTTPException)
async def http_exc(request: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, headers=exc.headers,
                        content={"error": {"code": CODES.get(exc.status_code, "error"), "message": exc.detail},
                                 "request_id": getattr(request.state, "request_id", None)})


@app.exception_handler(RequestValidationError)
async def validation_exc(request: Request, exc: RequestValidationError):
    details = [{"loc": [str(x) for x in e["loc"]], "msg": e["msg"]} for e in exc.errors()][:50]
    return JSONResponse(status_code=422, content={"error": {"code": "validation_error", "message": "Invalid request",
                                                            "details": details},
                                                  "request_id": getattr(request.state, "request_id", None)})


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("unhandled error")
    return JSONResponse(status_code=500, content={"error": {"code": "internal", "message": "Internal error"},
                                                  "request_id": getattr(request.state, "request_id", None)})


@app.get("/api/health")
async def health():
    await db.command("ping")
    return {"status": "ok", "service": "LinearOpt Studio API"}


app.include_router(clerk_router)
for r in (account, team, projects, materials, jobs, admin):
    app.include_router(r.router)

app.add_middleware(CORSMiddleware, allow_credentials=True, allow_origins=os.environ["CORS_ORIGINS"].split(","),
                   allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["*"])


@app.on_event("startup")
async def startup():
    # Tenant identities and authorization CAS require database uniqueness before serving traffic.
    await ensure_indexes()
    await ensure_worker_storage()
    app.state.worker_task = asyncio.create_task(worker_loop())
    app.state.history_task = asyncio.create_task(recovery_loop(db))


@app.on_event("shutdown")
async def shutdown():
    for t in (getattr(app.state, "worker_task", None), getattr(app.state, "history_task", None)):
        if t is None:
            continue
        t.cancel()
        with suppress(asyncio.CancelledError):
            await t
    client.close()
