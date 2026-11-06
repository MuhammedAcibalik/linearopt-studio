import csv
import io
import os
import time
from collections import defaultdict, deque
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from pymongo.errors import DuplicateKeyError

from core import Principal, Repo, audit, db, new_id, now_iso, require
from optimization import hub
from optimization.canonical import InvalidInput, ProblemIn, UnsupportedConstraint, canonicalize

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
    if idempotency_key:
        prev = await db.jobs.find_one({"org_id": p.org_id, "idempotency_key": idempotency_key}, {"_id": 0, "id": 1})
        if prev:
            return _public(await Repo("jobs", p).get(prev["id"]))
    _rate_limit(p.user_id)
    if body.inject_failures and os.environ.get("ALLOW_FAILURE_INJECTION") != "true":
        raise HTTPException(status_code=403, detail="Failure injection is disabled in this environment")
    if body.project_id:
        await Repo("projects", p).get(body.project_id)
    ent = p.entitlements
    if body.time_limit_s > ent["max_time_limit_s"]:
        raise HTTPException(status_code=402, detail=f"Plan allows at most {ent['max_time_limit_s']} s per job")
    active = await db.jobs.count_documents({"org_id": p.org_id, "state": {"$in": ["QUEUED", "RUNNING", "VERIFYING"]}})
    if active >= ent["concurrent_jobs"]:
        raise HTTPException(status_code=429, detail="Concurrent optimization limit of current plan reached")
    ts = now_iso()
    job = {"id": new_id(), "name": body.name or "Optimizasyon", "project_id": body.project_id,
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
        await Repo("jobs", p).insert(job)
    except DuplicateKeyError:
        prev = await db.jobs.find_one({"org_id": p.org_id, "idempotency_key": idempotency_key}, {"_id": 0, "id": 1})
        return _public(await Repo("jobs", p).get(prev["id"]))
    await audit(p, "job.submit", "job", job["id"], detail={"mode": body.mode})
    return _public(job)


def _public(j: dict) -> dict:
    return {k: v for k, v in j.items() if k not in ("canonical", "idempotency_key", "lease_until", "worker_id")}


@router.get("/jobs")
async def list_jobs(p: Principal = Depends(require("job:read")), project_id: Optional[str] = None,
                    page: int = Query(1, ge=1), size: int = Query(25, ge=1, le=100)):
    flt = {"project_id": project_id} if project_id else {}
    repo = Repo("jobs", p)
    items = await repo.c.find(repo._q(flt), {"_id": 0, "canonical": 0, "input": 0, "events": 0, "result.plan": 0,
                                              "result.verification": 0}).sort("created_at", -1) \
        .skip((page - 1) * size).limit(size).to_list(size)
    return {"items": items, "total": await repo.count(flt)}


@router.get("/jobs/{jid}")
async def get_job(jid: str, p: Principal = Depends(require("job:read"))):
    j = await Repo("jobs", p).get(jid)
    if not p.can("cost:read") and j.get("result", {}).get("kpis"):
        j["result"]["kpis"].pop("material_cost", None)
    return _public(j)


@router.post("/jobs/{jid}/cancel")
async def cancel_job(jid: str, p: Principal = Depends(require("job:cancel"))):
    repo = Repo("jobs", p)
    await repo.get(jid)
    await repo.update({"id": jid, "state": {"$in": ["QUEUED", "RUNNING", "VERIFYING"]}},
                      {"$set": {"cancel_requested": True, "updated_at": now_iso()}})
    await repo.update({"id": jid, "state": "QUEUED"},
                      {"$set": {"state": "CANCELLED", "result_status": "CANCELLED", "completed_at": now_iso()}})
    await audit(p, "job.cancel", "job", jid)
    return _public(await repo.get(jid))


@router.get("/jobs/{jid}/cutting-list.csv")
async def export_csv(jid: str, p: Principal = Depends(require("job:read"))):
    j = await Repo("jobs", p).get(jid)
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
            w.writerow([pat["id"], pat["stock"], pat["stock_length"] / 100, pat["repetitions"], code, n,
                        seg["length"] / 100, m["remnant"] / 100, m["scrap"] / 100])
    await audit(p, "job.export_csv", "job", jid)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="linearopt-{jid[:8]}.csv"'})
