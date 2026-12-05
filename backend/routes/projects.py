import re
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pymongo.errors import PyMongoError
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from core import Principal, Repo, audit, new_id, now_iso, require
import core
from openapi_models import ERROR_RESPONSES, ProjectListOut, ProjectOut
from infeasibility_view import verify_infeasibility_for_list
from project_store import ProjectStore
import presentation

router = APIRouter(prefix="/api/projects")


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=4000)
    category: str = Field(default="", max_length=80)
    tags: List[str] = Field(default_factory=list, max_length=20)
    notes: str = Field(default="", max_length=10000)


class ProjectPatch(BaseModel):
    version: int
    name: Optional[str] = Field(default=None, min_length=1, max_length=160)
    description: Optional[str] = Field(default=None, max_length=4000)
    category: Optional[str] = Field(default=None, max_length=80)
    tags: Optional[List[str]] = Field(default=None, max_length=20)
    notes: Optional[str] = Field(default=None, max_length=10000)
    status: Optional[Literal["active", "archived"]] = None


@router.get("", responses={200: {"model": ProjectListOut}, **ERROR_RESPONSES})
async def list_projects(p: Principal = Depends(require("project:read")), q: str = Query("", max_length=100),
                        status: Literal["active", "archived", "all"] = "active",
                        page: int = Query(1, ge=1), size: int = Query(25, ge=1, le=100)):
    repo = Repo("projects", p)
    flt = {} if status == "all" else {"status": status}
    if q:
        flt["name"] = {"$regex": re.escape(q), "$options": "i"}
    items = [presentation.project(d, p) for d in
             await repo.find(flt, sort=("updated_at", -1), skip=(page - 1) * size, limit=size)]
    return {"items": items, "total": await repo.count(flt), "page": page, "size": size}


@router.post("", status_code=201, responses={201: {"model": ProjectOut}, **ERROR_RESPONSES})
async def create_project(body: ProjectIn, p: Principal = Depends(require("project:write")),
                         idempotency_key: Optional[str] = Header(default=None, max_length=100)):
    ts = now_iso()
    doc = await project_write(ProjectStore(core.sync_db).execute, p.org_id, p.user_id, "projects.create",
        idempotency_key or None, body.model_dump(), {**body.model_dump(), "status": "active", "version": 1,
        "owner_id": p.user_id, "created_at": ts, "updated_at": ts})
    await audit(p, "project.create", "project", doc["id"])
    return presentation.project(doc, p)


@router.get("/{pid}", responses={200: {"model": ProjectOut}, **ERROR_RESPONSES})
async def get_project(pid: str, p: Principal = Depends(require("project:read"))):
    proj = await Repo("projects", p).get(pid)
    jobs = await Repo("jobs", p).find({"project_id": pid}, limit=200)
    if any((job.get("result") or {}).get("status") == "PROVEN_INFEASIBLE" for job in jobs):
        await run_in_threadpool(verify_infeasibility_for_list, jobs)
    return presentation.project(proj, p, jobs)


@router.patch("/{pid}", responses={200: {"model": ProjectOut}, **ERROR_RESPONSES})
async def patch_project(pid: str, body: ProjectPatch, p: Principal = Depends(require("project:write")),
                        idempotency_key: Optional[str] = Header(default=None, max_length=100)):
    changes = body.model_dump(exclude_unset=True)
    if any(v is None for v in changes.values()) or body.version < 1:
        raise HTTPException(422, "Project fields and version must be valid")
    doc = await project_write(ProjectStore(core.sync_db).patch, p.org_id, p.user_id, pid,
                              idempotency_key or None, changes)
    await audit(p, "project.update", "project", pid, detail={"fields": sorted(changes)})
    return presentation.project(doc, p)


@router.post("/{pid}/duplicate", status_code=201, responses={201: {"model": ProjectOut}, **ERROR_RESPONSES})
async def duplicate_project(pid: str, p: Principal = Depends(require("project:write")),
                            idempotency_key: Optional[str] = Header(default=None, max_length=100)):
    repo = Repo("projects", p)
    src = await repo.get(pid)
    ts = now_iso()
    doc = await project_write(ProjectStore(core.sync_db).execute, p.org_id, p.user_id, "projects.duplicate:" + pid,
        idempotency_key or None, {}, {**{k: src.get(k, [] if k == "tags" else "") for k in ("description", "category", "tags", "notes")},
        "name": f"{src['name']} (kopya)", "status": "active", "version": 1,
        "owner_id": p.user_id, "created_at": ts, "updated_at": ts})
    await audit(p, "project.duplicate", "project", doc["id"], detail={"source": pid})
    return presentation.project(doc, p)


async def project_write(fn, *args):
    try:
        return await run_in_threadpool(fn, *args)
    except PyMongoError:
        raise HTTPException(503, "Project outcome unavailable; retry the same idempotency key") from None
