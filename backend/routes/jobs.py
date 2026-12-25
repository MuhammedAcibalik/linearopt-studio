import csv
import io
import os
import re
from hashlib import sha256
from typing import Annotated, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from pymongo.errors import PyMongoError
from starlette.concurrency import run_in_threadpool

import core
import local_runtime
from cutting_reports import Pdf, ReportLimit, Workbook, XLSX, summary_rows
from inventory import InventoryStore, identity as inventory_identity
from infeasibility_view import (CONTRADICTORY_PLAN_PROJECTION, INFEASIBILITY_PROJECTION,
                                explain_infeasibility, unverified_infeasibility, verify_infeasibility_for_list)
from job_store import JobStore, request_fingerprint, submission_id
from order_binding import OrderSelection, submit_order_job
from throttling import Throttle

from core import Principal, Repo, audit, db, now_iso, require
from openapi_models import ERROR_RESPONSES, JobInputPageOut, JobListOut, JobOut, JobPatternPageOut, JobStatusOut, SolversOut
from optimization import hub
from optimization.canonical import InvalidInput, ProblemIn, UnsupportedConstraint, canonicalize
import presentation
import part_import
import production_cost

router = APIRouter(prefix="/api")
LEGACY_RESPONSE_LIMIT = 8 * 1024 * 1024
PAGE_TARGET = 512 * 1024
PAGE_LIMIT = 4 * 1024 * 1024
MAX_PAGE_PATTERNS = 32
MAX_INPUT_ROWS = 50
ResultRevision = Annotated[str | None, Query(pattern=r"^[0-9a-f]{24}$")]


def _stored_array(path):
    return {"$cond": [{"$isArray": path}, path, []]}


PATTERN_ARRAY = _stored_array("$result.plan.patterns")
RESULT_IDENTITY = {"state": 1, "problem_hash": 1, "canonical.hash": 1, "result.problem_hash": 1,
                   "result.solution_hash": 1, "result.status": 1, "result.verification.valid": 1,
                   "execution_generation": 1, "completed_at": 1}
PRICE_INPUT = {"pricing_status": 1, "input.stocks": 1}
PRICE_KPIS = {"result.kpis.material_cost": 1, "result.kpis.currency": 1, "result.kpis.cost_units": 1}
OMIT_INPUT = ["input.parts", "input.rules", "input.constraints", "input.objectives", "input.currency"]


class ImportedPart(BaseModel):
    line: int
    code: str
    material: str
    length_mm: str
    quantity: int


class ImportIssue(BaseModel):
    line: int
    code: str


class PartImportPreview(BaseModel):
    rows: list[ImportedPart]
    issues: list[ImportIssue]


@router.post("/imports/parts/preview", response_model=PartImportPreview, responses=ERROR_RESPONSES,
             openapi_extra={"requestBody": {"required": True, "content": {
                 content_type: {"schema": {"type": "string", "format": "binary"}}
                 for content_type in ("text/csv", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
             }}})
async def preview_parts(request: Request, file_format: Literal["csv", "xlsx"] = Query(alias="format"),
                        locale: Literal["tr", "en"] = "en", p: Principal = Depends(require("job:run"))):
    data = await request.body()
    try:
        return await run_in_threadpool(part_import.parse, data, file_format, locale)
    except part_import.InvalidImport as exc:
        raise HTTPException(422, str(exc)) from None


def failure_injection_enabled():
    return os.environ.get("ALLOW_FAILURE_INJECTION") == "true" and not os.environ.get("CLERK_PUBLISHABLE_KEY", "").startswith("pk_live_")


class JobIn(BaseModel):
    name: str = Field(default="", max_length=160)
    project_id: Optional[str] = None
    sale_binding: OrderSelection | None = None
    problem: ProblemIn
    mode: Literal["fast", "exact", "adaptive", "portfolio"] = "exact"
    solvers: List[Literal["exact", "ortools", "highs", "cg"]] = Field(default_factory=list)
    time_limit_s: int = Field(default=30, ge=1, le=3600)
    inject_failures: Dict[str, Literal["crash", "exception", "timeout", "invalid_output"]] = Field(default_factory=dict)


@router.get("/solvers", responses={200: {"model": SolversOut}, **ERROR_RESPONSES})
async def solvers(p: Principal = Depends(require("job:read"))):
    return {"solvers": hub.capabilities(), "hub": hub.HUB_VERSION,
            "failure_injection_enabled": failure_injection_enabled()}


@router.post("/jobs", status_code=201, responses={201: {"model": JobOut}, **ERROR_RESPONSES})
async def submit_job(body: JobIn, p: Principal = Depends(require("job:run")),
                     idempotency_key: Optional[str] = Header(default=None, max_length=100)):
    idempotency_key = idempotency_key or None
    financial = "material_cost" in body.problem.objectives or any(
        "unit_cost" in stock.model_fields_set for stock in body.problem.stocks)
    if not p.can("cost:read") and financial:
        raise HTTPException(403, "Financial optimization input requires cost:read")
    if body.inject_failures and not failure_injection_enabled():
        raise HTTPException(status_code=403, detail="Failure injection is disabled in this environment")
    await local_runtime.require_worker(db)
    ts = now_iso()
    problem = body.problem.model_dump(mode="json")
    for stock, raw in zip(body.problem.stocks, problem["stocks"], strict=True):
        if "unit_cost" not in stock.model_fields_set:
            raw.pop("unit_cost")
    job = {"id": submission_id(p.org_id, idempotency_key), "org_id": p.org_id, "name": body.name or "Optimizasyon", "project_id": body.project_id,
           "created_by": p.user_id, "mode": body.mode, "solvers": body.solvers, "time_limit_s": body.time_limit_s,
           "inject_failures": body.inject_failures, "input": problem,
           "pricing_status": presentation.stock_price_coverage(problem["stocks"]),
           "state": "VALIDATING", "attempt": 0, "cancel_requested": False, "events": [], "created_at": ts,
           "updated_at": ts, "idempotency_key": idempotency_key}
    if body.sale_binding:
        if any(p.quantity == 0 for p in body.problem.parts):
            raise HTTPException(422, "Order-bound demand must contain only positive quantities.")
        job["sale_binding"] = body.sale_binding.model_dump()
    try:
        cp = canonicalize(body.problem)
        job.update({"canonical": cp, "problem_hash": cp["hash"], "state": "QUEUED", "queued_at": ts})
    except (InvalidInput, UnsupportedConstraint) as e:
        if body.sale_binding:
            raise HTTPException(422, "Order-bound optimization input is invalid.") from None
        status = "INVALID_INPUT" if isinstance(e, InvalidInput) else "UNSUPPORTED_CONSTRAINT"
        job.update({"state": "COMPLETED", "result_status": status, "completed_at": ts,
                    "result": {"status": status, "diagnostics": [str(e)]}})
    try:
        # PyMongo is thread-safe; use the same database binding as the API, off its event loop.
        await run_in_threadpool(Throttle(core.sync_db).take, p.user_id, "job-requests", 120)
        fingerprint = request_fingerprint(body, job.get("canonical"))
        if body.sale_binding:
            job = await run_in_threadpool(submit_order_job, core.sync_db, job, fingerprint, p.user_id, financial)
        else:
            await run_in_threadpool(Throttle(core.sync_db).take, p.user_id, "job-admissions", 20, 60, job["id"])
            job = await run_in_threadpool(JobStore(core.sync_db).submit, job, fingerprint, p.user_id, financial)
    except PyMongoError:
        raise HTTPException(503, "Submission outcome unavailable; retry with the same idempotency key") from None
    await audit(p, "job.submit", "job", job["id"], detail={"mode": job["mode"]})
    return await _job_detail(job, p)


@router.get("/jobs", responses={200: {"model": JobListOut}, **ERROR_RESPONSES})
async def list_jobs(p: Principal = Depends(require("job:read")), project_id: Optional[str] = None,
                    page: int = Query(1, ge=1), size: int = Query(25, ge=1, le=100), compact: bool = False):
    flt = {"project_id": project_id} if project_id else {}
    if project_id:
        await Repo("projects", p).get(project_id)
    repo = Repo("jobs", p)
    async with await repo.c.aggregate([
        {"$match": repo._q(flt)}, {"$sort": {"created_at": -1}}, {"$skip": (page - 1) * size}, {"$limit": size},
        {"$set": {"canonical": {"$cond": [{"$eq": ["$result.status", "PROVEN_INFEASIBLE"]}, "$canonical",
                                           {"$cond": [{"$ne": [{"$type": "$canonical.hash"}, "missing"]},
                                                      {"hash": "$canonical.hash"}, "$$REMOVE"]}]},
                  "inconsistent_infeasible_plan": CONTRADICTORY_PLAN_PROJECTION}},
        {"$unset": ["_id", "events", "result.plan", "result.verification", *OMIT_INPUT]},
    ]) as cursor:
        items = await cursor.to_list(size)
    if any((j.get("result") or {}).get("status") == "PROVEN_INFEASIBLE" for j in items):
        await run_in_threadpool(verify_infeasibility_for_list, items)
    return _bounded_json({"items": [presentation.job(j, p, compact, include_input=False) for j in items],
                          "total": await repo.count(flt)}, LEGACY_RESPONSE_LIMIT, "Select a smaller job list page")


@router.get("/jobs/{jid}", responses={200: {"model": JobOut}, **ERROR_RESPONSES})
async def get_job(jid: str, p: Principal = Depends(require("job:read"))):
    j = await Repo("jobs", p).get(jid)
    return _bounded_json(await _job_detail(j, p), LEGACY_RESPONSE_LIMIT,
                         "Job detail exceeds the response limit. Use /status, /patterns or the CSV export.")


@router.get("/jobs/{jid}/status", responses={200: {"model": JobStatusOut}, **ERROR_RESPONSES})
async def job_status(jid: str, p: Principal = Depends(require("job:read"))):
    repo = Repo("jobs", p)
    async with await repo.c.aggregate([
        {"$match": repo._q({"id": jid})},
        {"$set": {"pattern_count": {"$size": PATTERN_ARRAY},
                  "canonical": {"$cond": [{"$eq": ["$result.status", "PROVEN_INFEASIBLE"]}, "$canonical",
                                          {"$cond": [{"$ne": [{"$type": "$canonical.hash"}, "missing"]},
                                                     {"hash": "$canonical.hash"}, "$$REMOVE"]}]},
                  "inconsistent_infeasible_plan": CONTRADICTORY_PLAN_PROJECTION}},
        {"$unset": ["_id", *OMIT_INPUT, "result.plan", "result.attempts.model",
                    "result.certification.level_records", "result.certification.rejected_evidence"]},
    ]) as cursor:
        docs = await cursor.to_list(1)
    if not docs:
        raise HTTPException(404, "Not found")
    job = docs[0]
    view = await _job_detail(job, p, compact=True)
    revision = presentation.result_revision(job, p.org_id, jid, job["pattern_count"])
    return _bounded_json({**view, "pattern_count": job["pattern_count"] if revision else 0,
                          "result_revision": revision}, PAGE_LIMIT, "Job status exceeds the response limit")


async def _job_detail(job, principal, *, compact=False):
    result = job.get("result") or {}
    explanation = None
    plan_claimed = result.get("status") in ("FEASIBLE_NOT_PROVEN", "GLOBAL_OPTIMAL") or result.get("plan") is not None
    if not presentation.matches_job_input(job):
        job = {**job, "result": {"status": "UNKNOWN"}}
    elif result.get("status") == "PROVEN_INFEASIBLE":
        if job.get("canonical") and not job.get("inconsistent_infeasible_plan") and result.get("plan") is None:
            explanation = await run_in_threadpool(explain_infeasibility, job["canonical"], result)
        if explanation is None:
            job = {**job, "result": unverified_infeasibility(result)}
    elif plan_claimed and not presentation.published_plan(job):
        job = {**job, "result": {"status": "UNKNOWN"}}
    view = presentation.job(job, principal, compact, include_input=not compact)
    if explanation is not None:
        view["result"]["infeasibility"] = explanation
    return view


def _bounded_json(data, limit, detail):
    response = JSONResponse(data)
    if len(response.body) > limit:
        raise HTTPException(413, detail)
    return response


async def _job_projection(repo, jid, projection):
    async with await repo.c.aggregate([
        {"$match": repo._q({"id": jid})},
        {"$project": {"_id": 0, **projection}},
    ]) as cursor:
        docs = await cursor.to_list(1)
    if not docs:
        raise HTTPException(404, "Not found")
    return docs[0]


def _matching_patterns(q):
    regex = {"$literal": re.escape(q)}

    def matches(path):
        return {"$regexMatch": {
            "input": {"$convert": {"input": path, "to": "string", "onError": "", "onNull": ""}},
            "regex": regex, "options": "i",
        }}

    counts = {"$objectToArray": {"$cond": [
        {"$eq": [{"$type": "$$pattern.counts"}, "object"]}, "$$pattern.counts", {},
    ]}}
    return {"$filter": {"input": PATTERN_ARRAY, "as": "pattern", "cond": {"$or": [
        matches("$$pattern.id"),
        matches("$$pattern.stock"),
        {"$let": {"vars": {"counts": counts}, "in": {"$cond": [
            {"$gt": [{"$size": "$$counts"}, 0]},
            {"$anyElementTrue": [{"$map": {"input": "$$counts", "as": "part", "in": matches("$$part.k")}}]},
            {"$anyElementTrue": [{"$map": {"input": _stored_array("$$pattern.segments"), "as": "segment",
                                         "in": matches("$$segment.part")}}]},
        ]}}},
    ]}}}


async def _pattern_slice(repo, jid, offset, limit, *, pricing=False, q=""):
    projection = {**RESULT_IDENTITY, "total": {"$size": PATTERN_ARRAY}}
    if pricing:
        projection.update(PRICE_INPUT)
        projection.update(PRICE_KPIS)
    if q:
        projection["filtered"] = {"$let": {"vars": {"matches": _matching_patterns(q)}, "in": {
            "total": {"$size": "$$matches"}, "patterns": {"$slice": ["$$matches", offset, limit]},
        }}}
    else:
        projection["patterns"] = {"$slice": [PATTERN_ARRAY, offset, limit]}
    page = await _job_projection(repo, jid, projection)
    page["result_revision"] = presentation.result_revision(page, repo.org, jid, page["total"])
    if q:
        page.update(page.pop("filtered"))
    if page["result_revision"] is None:
        page.update(total=0, patterns=[])
    return page


def require_result_revision(expected, actual):
    if expected is not None and expected != actual:
        raise HTTPException(409, "Cutting plan revision changed")


@router.get("/jobs/{jid}/patterns", responses={200: {"model": JobPatternPageOut}, **ERROR_RESPONSES})
async def job_patterns(jid: str, p: Principal = Depends(require("job:read")),
                       limit: int = Query(MAX_PAGE_PATTERNS, ge=1, le=MAX_PAGE_PATTERNS),
                       cursor: Optional[str] = Query(None, pattern=r"^[0-9a-f]{24}\.[1-9][0-9]{0,8}(\.[0-9a-f]{16})?$"),
                       revision: ResultRevision = None,
                       q: str = Query("", max_length=64, pattern=r"^[^\x00]*$",
                                      description="Literal case-insensitive match on pattern, stock or part code")):
    q = q.strip()
    if q and revision is None:
        raise HTTPException(422, "Result revision is required for pattern search")
    version, index, *cursor_filter = cursor.split(".") if cursor else ("", "0")
    filter_id = [sha256(q.encode()).hexdigest()[:16]] if q else []
    offset = int(index)
    financial = p.can("cost:read")
    page = await _pattern_slice(Repo("jobs", p), jid, offset, limit, pricing=financial, q=q)
    priced = financial and presentation.job_price_coverage(page) == "complete"
    snapshot = page["result_revision"]
    require_result_revision(revision, snapshot)
    if cursor and (version != snapshot or cursor_filter != filter_id or offset >= page["total"]):
        raise HTTPException(409, "Pattern cursor no longer matches this result")
    items = []
    used_bytes = 0
    for raw in page["patterns"]:
        pattern = presentation.cutting_pattern(raw, priced)
        pattern_bytes = len(JSONResponse(pattern).body) + 1
        if items and used_bytes + pattern_bytes > PAGE_TARGET:
            break
        if pattern_bytes > PAGE_LIMIT - 256:
            raise HTTPException(413, "Pattern exceeds the page limit. Use the CSV export.")
        used_bytes += pattern_bytes
        items.append(pattern)
    end = offset + len(items)
    next_cursor = ".".join([snapshot, str(end), *filter_id]) if end < page["total"] else None
    return _bounded_json({"items": items, "total": page["total"], "offset": offset,
                          "result_revision": snapshot, "next_cursor": next_cursor},
                         PAGE_LIMIT, "Pattern page exceeds the response limit")


@router.get("/jobs/{jid}/input", responses={200: {"model": JobInputPageOut}, **ERROR_RESPONSES})
async def job_input(jid: str, p: Principal = Depends(require("job:read")),
                    part_offset: int = Query(0, ge=0, le=999_999_999),
                    stock_offset: int = Query(0, ge=0, le=999_999_999),
                    limit: int = Query(MAX_INPUT_ROWS, ge=1, le=MAX_INPUT_ROWS),
                    problem_hash: str | None = Query(None, pattern=r"^[0-9a-f]{64}$"),
                    revision: ResultRevision = None):
    financial = p.can("cost:read")
    if problem_hash is not None and not financial:
        raise HTTPException(403, "Problem hash requires cost:read")
    parts, stocks = _stored_array("$input.parts"), _stored_array("$input.stocks")
    job = await _job_projection(Repo("jobs", p), jid, {
        **RESULT_IDENTITY, "id": 1, "org_id": 1, "pricing_status": 1, "input.rules": 1,
        "part_total": {"$size": parts}, "stock_total": {"$size": stocks},
        "parts": {"$slice": [parts, part_offset, limit]}, "stocks": {"$slice": [stocks, stock_offset, limit]},
        "pattern_count": {"$size": PATTERN_ARRAY},
    })
    if not presentation.matches_job_input(job) or (problem_hash is not None and problem_hash != job.get("problem_hash")):
        raise HTTPException(409, "Job input fingerprint changed")
    snapshot = presentation.result_revision(job, p.org_id, jid, job["pattern_count"])
    require_result_revision(revision, snapshot)
    inputs = presentation.problem({
        "parts": job["parts"], "stocks": job["stocks"], "rules": (job.get("input") or {}).get("rules"),
    }, financial, legacy_prices="pricing_status" not in job)
    view = {key: inputs[key] for key in ("parts", "stocks", "rules")}
    if financial:
        view["problem_hash"] = job.get("problem_hash")
    return _bounded_json({
        **view, "id": job["id"], "org_id": job["org_id"], "principal_id": p.user_id,
        "result_revision": snapshot, "part_total": job["part_total"], "stock_total": job["stock_total"],
        "part_offset": part_offset, "stock_offset": stock_offset,
    }, PAGE_LIMIT, "Job input page exceeds the response limit")


@router.post("/jobs/{jid}/cancel", responses={200: {"model": JobOut}, **ERROR_RESPONSES})
async def cancel_job(jid: str, p: Principal = Depends(require("job:cancel")), compact: bool = False):
    await Repo("jobs", p).get(jid, {"_id": 1})
    # A racing completion can leave a large result. Return a bounded mutation
    # receipt so the caller can refresh /status without interpreting 413 as failure.
    projection = {"_id": 0, "id": 1, "org_id": 1, "name": 1, "created_by": 1, "mode": 1, "time_limit_s": 1,
                  "state": 1, "created_at": 1, "updated_at": 1, "cancel_requested": 1,
                  "completed_at": 1} if compact else None
    try:
        job = await run_in_threadpool(JobStore(core.sync_db).cancel, p.org_id, jid, projection)
    except PyMongoError:
        raise HTTPException(503, "Cancellation outcome unavailable; retry the same request") from None
    await audit(p, "job.cancel", "job", jid)
    return _bounded_json(await _job_detail(job, p), LEGACY_RESPONSE_LIMIT,
                         "Job detail exceeds the response limit. Check /status for cancellation state.")


@router.get(
    "/jobs/{jid}/cutting-list.csv",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}, **ERROR_RESPONSES},
)
async def export_csv(jid: str, include_pricing: bool = False, p: Principal = Depends(require("job:read")),
                     revision: ResultRevision = None):
    repo = Repo("jobs", p)
    financial = p.can("cost:read")
    first = await _pattern_slice(repo, jid, 0, MAX_PAGE_PATTERNS, pricing=financial and include_pricing)
    require_result_revision(revision, first["result_revision"])
    if not first["total"]:
        raise HTTPException(status_code=409, detail="Job has no verified plan")
    await audit(p, "job.export_csv", "job", jid)
    prices = presentation.kpis(first.get("result", {}).get("kpis", {}), financial,
                               presentation.job_price_coverage(first))
    price_status = prices.get("pricing_status", "restricted")

    async def rows():
        buf = io.StringIO()
        writer = csv.writer(buf)
        header = ["pattern", "stock", "stock_length_mm", "repetitions", "part", "pieces_per_bar",
                  "part_length_mm", "remnant_mm", "scrap_mm"]
        if include_pricing:
            header += ["pricing_status", "estimated_job_material_cost_minor", "currency"]
        writer.writerow(header)
        yield buf.getvalue()
        first_row = True
        for offset in range(0, first["total"], MAX_PAGE_PATTERNS):
            page = first if offset == 0 else await _pattern_slice(repo, jid, offset, MAX_PAGE_PATTERNS)
            if page["result_revision"] != first["result_revision"]:
                raise RuntimeError("CSV result changed during export")
            buf.seek(0)
            buf.truncate()
            for row in cutting_rows(page["patterns"]):
                cells = [_csv_text(value) if i in (0, 1, 4) else value for i, value in enumerate(row)]
                if include_pricing:
                    cells += [price_status, prices.get("material_cost", "") if first_row else "",
                              _csv_text(prices.get("currency", "")) if first_row else ""]
                    first_row = False
                writer.writerow(cells)
            yield buf.getvalue()

    return StreamingResponse(rows(), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="linearopt-cutting-list.csv"',
                                      "Cache-Control": "private, no-store"})


def cutting_rows(patterns):
    for pat in patterns:
        metrics = pat["metrics"]
        lengths = {s["part"]: s["length"] for s in pat["segments"] if s.get("part")}
        for code, count in pat["counts"].items():
            yield (pat["id"], pat["stock"], _mm(pat["stock_length"]), pat["repetitions"], code,
                   count, _mm(lengths[code]), _mm(metrics["remnant"]), _mm(metrics["scrap"]))


@router.get("/jobs/{jid}/cutting-report.{extension}", response_class=Response, responses={
    200: {"content": {format_: {"schema": {"type": "string", "format": "binary"}}
                      for format_ in ("application/pdf", XLSX)}}, **ERROR_RESPONSES,
})
async def export_cutting_report(jid: str, extension: Literal["pdf", "xlsx"], lang: Literal["tr", "en"] = "tr",
                                p: Principal = Depends(require("job:read")), revision: ResultRevision = None):
    repo = Repo("jobs", p)
    financial = p.can("cost:read")
    job = await repo.get(jid, {"state": 1, "problem_hash": 1, "canonical.hash": 1, "execution_generation": 1,
                               "completed_at": 1, "result.status": 1, "result.problem_hash": 1,
                               "result.solution_hash": 1, "result.certification.version": 1,
                               "result.certification.guarantee": 1, "result.certification.levels_proven": 1,
                               "result.certification.certificates": {"$slice": 1},
                               "result.certification.conditional_bounds": 1, **PRICE_INPUT, **PRICE_KPIS,
                               "result.objectives": 1, "result.objective_vector": 1, "result.verification.valid": 1})
    first = await _pattern_slice(repo, jid, 0, MAX_PAGE_PATTERNS)
    require_result_revision(revision, first["result_revision"])
    pricing_status = presentation.job_price_coverage(job)
    result = presentation.result(job.get("result") or {}, financial, compact=True, pricing_status=pricing_status)
    if (job["state"] != "COMPLETED" or not first["total"] or not result.get("verification", {}).get("valid")
            or not presentation.matches_job_input(job)
            or (job.get("result") or {}).get("solution_hash") != (first.get("result") or {}).get("solution_hash")
            or (job.get("execution_generation") or 0) != (first.get("execution_generation") or 0)
            or job.get("completed_at") != first.get("completed_at")):
        raise HTTPException(409, "Job has no verified cutting report")
    tr = lang == "tr"
    title = "LinearOpt  |  Kesim planı ve doğrulama" if tr else "LinearOpt  |  Cutting plan and verification"
    report = Pdf(title) if extension == "pdf" else Workbook("Kesim planı" if tr else "Cutting plan")
    try:
        if extension == "xlsx":
            report.add((title,))
        report.add(("İş" if tr else "Job", jid))
        for row in summary_rows(result, lang, pricing_status if financial else "restricted"):
            report.add(row)
        if financial and p.can("material:read"):
            order_id = inventory_identity("production", jid)
            inventory = await InventoryStore(core.db, p).read(f"orders.{order_id}")
            order = inventory.get("orders", {}).get(order_id, {})
            if accounting := order.get("accounting"):
                book = production_cost.present(accounting)
                report.add(("Üretim maliyeti" if tr else "Production cost",
                            "Küçük para birimi" if tr else "Minor units"))
                for key, title in (("planned", "Planlanan" if tr else "Planned"),
                                   ("actual", "Gerçekleşen" if tr else "Actual")):
                    report.add((title, "Fiyatsız çubuk" if tr else "Unpriced bars", book[key]["unpriced_bars"]))
                    for currency, fields in book[key]["currencies"].items():
                        report.add((title, currency, fields.get("production_minor", fields.get("net_material_minor", "—"))))
        report.add(("Desen", "Stok", "Stok boyu (mm)", "Tekrar", "Parça", "Çubuk başına", "Parça (mm)", "Artık (mm)", "Fire (mm)")
                   if tr else ("Pattern", "Stock", "Stock length (mm)", "Repetitions", "Part", "Pieces per bar", "Part (mm)", "Remnant (mm)", "Scrap (mm)"))
        for offset in range(0, first["total"], MAX_PAGE_PATTERNS):
            page = first if offset == 0 else await _pattern_slice(repo, jid, offset, MAX_PAGE_PATTERNS)
            if page["result_revision"] != first["result_revision"]:
                raise HTTPException(409, "Cutting plan changed during export")
            for row in cutting_rows(page["patterns"]):
                report.add(row)
        contents = report.finish()
    except ReportLimit:
        raise HTTPException(413, "Report exceeds the export limit; use streaming CSV") from None
    finally:
        if isinstance(report, Workbook):
            report.close()
    await audit(p, "job.export_" + extension, "job", jid, detail={"report_payload_bytes": len(contents)})
    return Response(contents, media_type="application/pdf" if extension == "pdf" else XLSX,
                    headers={"Content-Disposition": f'attachment; filename="linearopt-cutting-plan.{extension}"',
                             "Cache-Control": "private, no-store"})


def _mm(value):
    whole, fraction = divmod(abs(value), 100)
    return f"{'-' if value < 0 else ''}{whole}.{fraction:02d}"


def _csv_text(value):
    """Identifiers are untrusted spreadsheet cells, not formulas."""
    value = str(value)
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")) else value
