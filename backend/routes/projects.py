import re
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from core import Principal, Repo, audit, new_id, now_iso, require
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


@router.get("")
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


@router.post("", status_code=201)
async def create_project(body: ProjectIn, p: Principal = Depends(require("project:write"))):
    repo = Repo("projects", p)
    if await repo.count({"status": "active"}) >= p.entitlements["max_projects"]:
        raise HTTPException(status_code=402, detail="Active project limit of current plan reached")
    ts = now_iso()
    doc = await repo.insert({"id": new_id(), **body.model_dump(), "status": "active", "version": 1,
                             "owner_id": p.user_id, "created_at": ts, "updated_at": ts})
    await audit(p, "project.create", "project", doc["id"])
    return presentation.project(doc, p)


@router.get("/{pid}")
async def get_project(pid: str, p: Principal = Depends(require("project:read"))):
    proj = await Repo("projects", p).get(pid)
    jobs = await Repo("jobs", p).find({"project_id": pid}, limit=200)
    return presentation.project(proj, p, jobs)


@router.patch("/{pid}")
async def patch_project(pid: str, body: ProjectPatch, p: Principal = Depends(require("project:write"))):
    repo = Repo("projects", p)
    cur = await repo.get(pid)
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    if changes.get("status") == "active" and cur["status"] != "active" and \
            await repo.count({"status": "active"}) >= p.entitlements["max_projects"]:
        raise HTTPException(status_code=402, detail="Active project limit of current plan reached")
    res = await repo.update({"id": pid, "version": body.version},
                            {"$set": {**changes, "updated_at": now_iso()}, "$inc": {"version": 1}})
    if not res.matched_count:
        raise HTTPException(status_code=409, detail="Project was modified by someone else; reload to continue")
    await audit(p, "project.update", "project", pid, detail={"fields": sorted(changes)})
    return presentation.project(await repo.get(pid), p)


@router.post("/{pid}/duplicate", status_code=201)
async def duplicate_project(pid: str, p: Principal = Depends(require("project:write"))):
    repo = Repo("projects", p)
    src = await repo.get(pid)
    if await repo.count({"status": "active"}) >= p.entitlements["max_projects"]:
        raise HTTPException(402, "Active project limit of current plan reached")
    ts = now_iso()
    doc = await repo.insert({**{k: src[k] for k in ("description", "category", "tags", "notes")},
                             "id": new_id(), "name": f"{src['name']} (kopya)", "status": "active", "version": 1,
                             "owner_id": p.user_id, "created_at": ts, "updated_at": ts})
    await audit(p, "project.duplicate", "project", doc["id"], detail={"source": pid})
    return presentation.project(doc, p)
