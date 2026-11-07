import re
from decimal import Decimal
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from core import Principal, Repo, audit, db, new_id, now_iso, require
import presentation

router = APIRouter(prefix="/api/materials")

FAMILIES = ["aluminum_profile", "steel_bar", "steel_tube", "metal_profile", "wood", "plastic_profile", "general_linear"]


class StockLength(BaseModel):
    id: Optional[str] = Field(default=None, min_length=1, max_length=64)
    length_mm: Decimal = Field(gt=0, le=1000000)
    quantity: Optional[int] = Field(default=None, ge=0)
    unit_cost: Decimal = Field(default=Decimal(0), ge=0)


class MaterialIn(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    description: str = Field(default="", max_length=500)
    family: Literal[tuple(FAMILIES)] = "general_linear"
    base_unit: Literal["mm"] = "mm"
    supplier: str = Field(default="", max_length=120)
    stock_lengths: List[StockLength] = Field(default_factory=list, max_length=50)
    status: Literal["active", "inactive"] = "active"


def _ser(body: MaterialIn, p: Principal, current=None) -> dict:
    doc = body.model_dump(mode="json")
    financial = p.can("cost:read")
    if not financial:
        if any("unit_cost" in s.model_fields_set for s in body.stock_lengths):
            # Do not compare the proposed price with the secret: equality is a price oracle.
            raise HTTPException(403, "Changing prices requires cost:read")
    old = (current or {}).get("stock_lengths", [])
    old_ids = [presentation.stock_id(current, s, i) for i, s in enumerate(old)]
    if len(set(old_ids)) != len(old_ids):
        raise HTTPException(409, "Stock-row identity requires repair")
    existing = dict(zip(old_ids, old))
    # Retain compatibility with legacy metadata/quantity-only PUTs that omit IDs.
    same_shape = [Decimal(str(s["length_mm"])) for s in old] == [s.length_mm for s in body.stock_lengths]
    positional = current is not None and same_shape and all(s.id is None for s in body.stock_lengths)
    seen = set()
    for index, stock in enumerate(doc["stock_lengths"]):
        sid = body.stock_lengths[index].id
        if sid is not None and sid not in existing:
            raise HTTPException(422, "Unknown stock-row identity")
        sid = sid or (old_ids[index] if positional else new_id())
        if sid in seen:
            raise HTTPException(422, "Duplicate stock-row identity")
        seen.add(sid)
        stock["id"] = sid
        if not financial:
            stock["unit_cost"] = existing.get(sid, {}).get("unit_cost", "0")
    if not financial and not set(old_ids) <= seen:
        # Deleting/replacing a row would delete its confidential price, even if guessed as zero.
        raise HTTPException(403, "Removing existing stock rows requires cost:read")
    return doc


@router.get("/families")
async def families():
    return {"families": FAMILIES,
            "note": "Bar/profile cutting semantics (lo-cut/1.0) apply to all families in this release; roll cutting is not supported."}


@router.get("")
async def list_materials(p: Principal = Depends(require("material:read")), q: str = Query("", max_length=100),
                         page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=200)):
    repo = Repo("materials", p)
    flt = {"$or": [{"code": {"$regex": re.escape(q), "$options": "i"}},
                   {"description": {"$regex": re.escape(q), "$options": "i"}}]} if q else {}
    return {"items": [presentation.material(d, p) for d in
                      await repo.find(flt, sort=("code", 1), skip=(page - 1) * size, limit=size)],
            "total": await repo.count(flt)}


@router.post("", status_code=201)
async def create_material(body: MaterialIn, p: Principal = Depends(require("material:write"))):
    repo = Repo("materials", p)
    values = _ser(body, p)
    if await repo.count({"code": body.code}):
        raise HTTPException(status_code=409, detail="Material code already exists")
    ts = now_iso()
    doc = await repo.insert({"id": new_id(), **values, "version": 1, "created_at": ts, "updated_at": ts})
    await audit(p, "material.create", "material", doc["id"])
    return presentation.material(doc, p)


@router.put("/{mid}")
async def update_material(mid: str, body: MaterialIn, p: Principal = Depends(require("material:write"))):
    repo = Repo("materials", p)
    cur = await repo.get(mid)
    values = _ser(body, p, cur)
    if body.code != cur["code"] and await repo.count({"code": body.code}):
        raise HTTPException(status_code=409, detail="Material code already exists")
    res = await repo.update({"id": mid, "version": cur["version"]},
                            {"$set": {**values, "updated_at": now_iso()}, "$inc": {"version": 1}})
    if not res.matched_count:
        raise HTTPException(409, "Material was modified by someone else; reload to continue")
    await db.material_history.insert_one({**cur, "history_id": new_id(), "archived_at": now_iso()})
    await audit(p, "material.update", "material", mid)
    return presentation.material(await repo.get(mid), p)
