import asyncio
import logging
import os
import uuid
import time
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

from fastapi import FastAPI, HTTPException, Request, Response  # noqa: E402
from fastapi.exceptions import RequestValidationError  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from pymongo import ASCENDING, DESCENDING, IndexModel  # noqa: E402
from starlette.middleware.cors import CORSMiddleware  # noqa: E402

from clerk_auth import clerk_router  # noqa: E402
from core import close_database, db, sync_db
from job_store import JobStore  # noqa: E402
from openapi_models import ERROR_RESPONSES, HealthOut, LiveOut, ReadyOut  # noqa: E402
from routes import account, admin, inventory, jobs, materials, projects, team  # noqa: E402
from material_history import recovery_loop  # noqa: E402
from project_store import recovery_loop as project_recovery_loop
from worker import worker_loop  # noqa: E402
import telemetry
import local_runtime
from pymongo.errors import PyMongoError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("linearopt")
MAX_BODY = 2 * 1024 * 1024

from storage_schema import INDEXES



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
    await asyncio.to_thread(JobStore(sync_db).reconcile)


async def ensure_restore_ready():
    marker = await db["_linearopt_recovery"].find_one({"_id":"restore"})
    if marker and marker.get("state") != "ready":
        raise RuntimeError("Restore recovery has not completed; startup blocked")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        await startup()
        yield
    finally:
        await shutdown()


app = FastAPI(
    title="LinearOpt Studio API",
    version="0.1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)


@app.middleware("http")
async def security_mw(request: Request, call_next):
    started = time.monotonic()
    try:
        rid = str(uuid.UUID(request.headers.get("x-request-id", "")))
    except ValueError:
        rid = str(uuid.uuid4())
    request.state.request_id = rid
    try:
        size = int(request.headers.get("content-length") or 0)
    except ValueError:
        return JSONResponse(status_code=400, content={"error": {"code": "bad_request", "message": "Invalid Content-Length"}, "request_id": rid})
    if size < 0:
        return JSONResponse(status_code=400, content={"error": {"code": "bad_request", "message": "Invalid Content-Length"}, "request_id": rid})
    if size > MAX_BODY:
        return JSONResponse(status_code=413, content={"error": {"code": "payload_too_large", "message": "Request body too large"}, "request_id": rid})
    # Bound streaming/chunked bodies BEFORE invoking the application. Raising
    # from a receive wrapper can escape later through StreamingResponse's
    # disconnect listener, after its HTTP response has already been sent.
    received, chunks = 0, []
    async for chunk in request.stream():
        received += len(chunk)
        if received > MAX_BODY:
            return JSONResponse(status_code=413, content={"error":{"code":"payload_too_large","message":"Request body too large"},"request_id":rid})
        chunks.append(chunk)
    request._body = b"".join(chunks)
    try:
        resp = await call_next(request)
    except HTTPException as exc:
        resp = await http_exc(request, exc)
    except Exception as exc:
        # Catch before ServerErrorMiddleware/Uvicorn can echo private exception
        # text into a traceback after sending the generic response.
        resp = await unhandled(request, exc)
    route = getattr(request.scope.get("route"), "path", None)
    telemetry.request(route, request.method, resp.status_code, time.monotonic() - started)
    if resp.status_code >= 500:
        telemetry.safe_event("http_failure", route=route or "unmatched", method=request.method,
                             status=resp.status_code, duration_ms=round((time.monotonic()-started)*1000))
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
    if exc.status_code == 402:
        telemetry.increment("quota_conflict")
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
    telemetry.safe_event("database_unavailable" if isinstance(exc, PyMongoError) else "internal_failure")
    if isinstance(exc, PyMongoError):
        telemetry.increment("database_failure")
    return JSONResponse(status_code=503 if isinstance(exc, PyMongoError) else 500, content={"error": {"code": "unavailable" if isinstance(exc, PyMongoError) else "internal", "message": "Service temporarily unavailable" if isinstance(exc, PyMongoError) else "Internal error"},
                                                  "request_id": getattr(request.state, "request_id", None)})


@app.get("/api/health", responses={200: {"model": HealthOut}, 503: ERROR_RESPONSES[503]})
async def health():
    try:
        await db.command("ping")
    except PyMongoError:
        telemetry.increment("database_failure")
        raise HTTPException(503, "Database unavailable") from None
    return {"status": "ok", "service": "LinearOpt Studio API"}


@app.get("/api/live", responses={200: {"model": LiveOut}})
async def live():
    return {"status": "ok"}


@app.get("/api/ready", responses={200: {"model": ReadyOut}, 503: ERROR_RESPONSES[503]})
async def ready(response: Response):
    from clerk_auth import configuration_status
    await health()
    identity = configuration_status()
    storage = bool(getattr(app.state, "storage_ready", False))
    if not identity["configured"] or not storage or not getattr(app.state, "identity_ready", False):
        raise HTTPException(503, "Application prerequisites unavailable")
    if await db["_linearopt_recovery"].find_one({"_id": "restore", "state": {"$ne": "ready"}}, {"_id": 1}):
        raise HTTPException(503, "Restore quarantine active")
    if local_runtime.BUILD:
        if identity["environment"] != "development":
            raise HTTPException(503, "Local build requires Development identity")
        await local_runtime.require_worker(db)
        response.headers["X-LinearOpt-Build"] = local_runtime.BUILD
        response.headers["Cache-Control"] = "no-store"
    hard = bool(await db.worker_telemetry.find_one({"hard_isolation_available": True, "restore_quarantined": {"$ne": True},
        "$expr": {"$gt": ["$last_seen", {"$dateSubtract": {"startDate": "$$NOW", "unit": "second", "amount": 30}}]}}, {"id": 1}))
    if identity["environment"] == "live" and not hard:
        raise HTTPException(503, "Hard job isolation unavailable; release blocked")
    blockers = [] if hard else ["hard_job_isolation_unavailable"]
    if hard and identity["environment"] != "live":
        blockers.append("non_live_environment")
    return {"status": "ready", "database": "ready", "identity": "ready", "storage": "ready",
            "production_ready": not blockers, "release_blockers": blockers}


def route_paths(target_app=app):
    paths = set()
    for route in target_app.routes:
        if hasattr(route, "effective_route_contexts"):
            for ctx in route.effective_route_contexts():
                if getattr(ctx, "path_format", None):
                    paths.add(ctx.path_format)
                if getattr(ctx.original_route, "path", None):
                    paths.add(ctx.original_route.path)
        elif getattr(route, "path", None):
            paths.add(route.path)
    return paths


def api_route_paths(target_app=app):
    from fastapi.routing import APIRoute

    paths = set()
    for route in target_app.routes:
        if hasattr(route, "effective_route_contexts"):
            for ctx in route.effective_route_contexts():
                if isinstance(getattr(ctx, "original_route", None), APIRoute):
                    paths.add(getattr(ctx.original_route, "path", None) or ctx.path_format)
        elif isinstance(route, APIRoute):
            paths.add(route.path)
    return paths


app.include_router(clerk_router)
for r in (account, team, projects, materials, jobs, admin, inventory):
    app.include_router(r.router)
telemetry.register_routes(route_paths(app))

app.add_middleware(CORSMiddleware, allow_credentials=True, allow_origins=os.environ["CORS_ORIGINS"].split(","),
                   expose_headers=["X-LinearOpt-Build"] if local_runtime.BUILD else [],
                   allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["*"])
app.add_middleware(telemetry.ExportBodyAccounting)


async def startup():
    from managed_config import validate_managed_config
    validate_managed_config("api")
    # Tenant identities and authorization CAS require database uniqueness before serving traffic.
    await ensure_restore_ready()
    await ensure_indexes()
    await ensure_worker_storage()
    from project_store import ProjectStore
    await asyncio.to_thread(ProjectStore(sync_db).recover)
    from organization_store import OrganizationStore
    await asyncio.to_thread(OrganizationStore(sync_db).recover)
    app.state.storage_ready = True
    from clerk_auth import probe_instance
    app.state.identity_ready = await asyncio.to_thread(probe_instance)
    live = os.environ.get("CLERK_PUBLISHABLE_KEY", "").startswith("pk_live_")
    enabled = os.environ.get("WORKER_ENABLED", "false" if live else "true") == "true"
    if live and enabled:
        raise RuntimeError("Production APIs require a separately isolated worker service")
    if enabled:
        import containment
        if not await asyncio.to_thread(containment.service_ready):
            raise RuntimeError("Hard isolation kernel self-test failed; embedded worker startup blocked")
    app.state.worker_task = asyncio.create_task(worker_loop()) if enabled else None
    app.state.history_task = asyncio.create_task(recovery_loop(db))
    app.state.project_task = asyncio.create_task(project_recovery_loop(sync_db))
    from organization_store import recovery_loop as organization_recovery_loop
    app.state.organization_task = asyncio.create_task(organization_recovery_loop(sync_db))


async def shutdown():
    tasks = [task for name in ("worker_task", "history_task", "project_task", "organization_task")
             if (task := getattr(app.state, name, None)) is not None]
    for task in tasks:
        task.cancel()
    try:
        for task in tasks:
            with suppress(asyncio.CancelledError):
                await task
    finally:
        await close_database()
