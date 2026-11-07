import csv
import io
import os
import time
from collections import defaultdict, deque
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from pymongo.errors import PyMongoError
from starlette.concurrency import run_in_threadpool

import core
from job_store import JobStore, request_fingerprint, submission_id

from core import Principal, Repo, audit, db, now_iso, require
from optimization import hub
from optimization.canonical import InvalidInput, ProblemIn, UnsupportedConstraint, canonicalize
import presentation

router = APIRouter(prefix="/api")
_rate = defaultdict(deque)


class JobIn(BaseModel):
    name: str = Field(default="", max_length=160)
    project_id: Optional[str] = None
    problem: ProblemIn
    mode: Literal["fast", "exact", "adaptive", "portfolio"] = "exact"
    solvers: List[Literal["exact", "ortools", "highs"]] = Field(default_factory=list)
    time_limit_s: int = Field(default=30, ge=1, le=3600)
    inject_failures: Dict[str, Literal["crash", "exception", "timeout", "invalid_output"]] = Field(default_factory=dict)


def _rate_limit(uid: str, limit=20, window=60):
    q, t = _rate[uid], time.monotonic()
    while q and t - q[0] > window:
        q.popleft()
    if len(q) >= limit:
        raise HTTPException(status_code=429, detail="Too many optimization submissions; slow down")
    q.append(t)


@router.get("/solvers")
async def solvers(p: Principal = Depends(require("job:read"))):
    return {"solvers": hub.capabilities(), "hub": hub.HUB_VERSION,
            "failure_injection_enabled": os.environ.get("ALLOW_FAILURE_INJECTION") == "true"}


@router.post("/jobs", status_code=201)
async def submit_job(body: JobIn, p: Principal = Depends(require("job:run")),
                     idempotency_key: Optional[str] = Header(default=None, max_length=100)):
    idempotency_key = idempotency_key or None
    if not p.can("cost:read") and ("material_cost" in body.problem.objectives or
                                   any("unit_cost" in stock.model_fields_set for stock in body.problem.stocks)):
        raise HTTPException(403, "Financial optimization input requires cost:read")
    if idempotency_key:
        prev = await db.jobs.find_one({"org_id": p.org_id, "idempotency_key": idempotency_key}, {"_id": 0, "id": 1})
        if prev:
            return presentation.job(await Repo("jobs", p).get(prev["id"]), p)
    _rate_limit(p.user_id)
    if body.inject_failures and os.environ.get("ALLOW_FAILURE_INJECTION") != "true":
        raise HTTPException(status_code=403, detail="Failure injection is disabled in this environment")
    if body.project_id:
        await Repo("projects", p).get(body.project_id)
    ent = p.entitlements
    if body.time_limit_s > ent["max_time_limit_s"]:
        raise HTTPException(status_code=402, detail=f"Plan allows at most {ent['max_time_limit_s']} s per job")
    ts = now_iso()
    job = {"id": submission_id(p.org_id, idempotency_key), "org_id": p.org_id, "name": body.name or "Optimizasyon", "project_id": body.project_id,
           "created_by": p.user_id, "mode": body.mode, "solvers": body.solvers, "time_limit_s": body.time_limit_s,
           "inject_failures": body.inject_failures, "input": body.problem.model_dump(mode="json"),
           "state": "VALIDATING", "attempt": 0, "cancel_requested": False, "events": [], "created_at": ts,
           "updated_at": ts, "idempotency_key": idempotency_key}
    try:
        cp = canonicalize(body.problem)
        job.update({"canonical": cp, "problem_hash": cp["hash"], "state": "QUEUED", "queued_at": ts})
    except (InvalidInput, UnsupportedConstraint) as e:
        status = "INVALID_INPUT" if isinstance(e, InvalidInput) else "UNSUPPORTED_CONSTRAINT"
        job.update({"state": "COMPLETED", "result_status": status, "completed_at": ts,
                    "result": {"status": status, "diagnostics": [str(e)]}})
    try:
        # PyMongo is thread-safe; use the same database binding as the API, off its event loop.
        job = await run_in_threadpool(JobStore(core.db.delegate).submit, job, request_fingerprint(body),
                                     p.user_id, "material_cost" in body.problem.objectives or
                                     any("unit_cost" in stock.model_fields_set for stock in body.problem.stocks))
    except PyMongoError:
        raise HTTPException(503, "Submission outcome unavailable; retry with the same idempotency key") from None
    await audit(p, "job.submit", "job", job["id"], detail={"mode": job["mode"]})
    return presentation.job(job, p)


@router.get("/jobs")
async def list_jobs(p: Principal = Depends(require("job:read")), project_id: Optional[str] = None,
                    page: int = Query(1, ge=1), size: int = Query(25, ge=1, le=100)):
    flt = {"project_id": project_id} if project_id else {}
    if project_id:
        await Repo("projects", p).get(project_id)
    repo = Repo("jobs", p)
    items = await repo.c.find(repo._q(flt), {"_id": 0, "canonical": 0, "input": 0, "events": 0, "result.plan": 0,
                                              "result.verification": 0}).sort("created_at", -1) \
        .skip((page - 1) * size).limit(size).to_list(size)
    return {"items": [presentation.job(j, p) for j in items], "total": await repo.count(flt)}


@router.get("/jobs/{jid}")
async def get_job(jid: str, p: Principal = Depends(require("job:read"))):
    j = await Repo("jobs", p).get(jid)
    return presentation.job(j, p)


@router.post("/jobs/{jid}/cancel")
async def cancel_job(jid: str, p: Principal = Depends(require("job:cancel"))):
    await Repo("jobs", p).get(jid)
    try:
        job = await run_in_threadpool(JobStore(core.db.delegate).cancel, p.org_id, jid)
    except PyMongoError:
        raise HTTPException(503, "Cancellation outcome unavailable; retry the same request") from None
    await audit(p, "job.cancel", "job", jid)
    return presentation.job(job, p)


@router.get("/jobs/{jid}/cutting-list.csv")
async def export_csv(jid: str, p: Principal = Depends(require("job:read"))):
    j = presentation.job(await Repo("jobs", p).get(jid), p)
    plan = (j.get("result") or {}).get("plan")
    if not plan:
        raise HTTPException(status_code=409, detail="Job has no verified plan")
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["pattern", "stock", "stock_length_mm", "repetitions", "part", "pieces_per_bar", "part_length_mm",
                "remnant_mm", "scrap_mm"])
    for pat in plan["patterns"]:
        m = pat["metrics"]
        for code, n in pat["counts"].items():
            seg = next(s for s in pat["segments"] if s.get("part") == code)
            w.writerow([_csv_text(pat["id"]), _csv_text(pat["stock"]), pat["stock_length"] / 100,
                        pat["repetitions"], _csv_text(code), n,
                        seg["length"] / 100, m["remnant"] / 100, m["scrap"] / 100])
    await audit(p, "job.export_csv", "job", jid)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="linearopt-{jid[:8]}.csv"'})


def _csv_text(value):
    """Identifiers are untrusted spreadsheet cells, not formulas."""
    value = str(value)
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")) else value
