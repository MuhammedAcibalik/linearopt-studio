import re
from decimal import Decimal
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from core import Principal, Repo, audit, db, new_id, now_iso, require

router = APIRouter(prefix="/api/materials")

FAMILIES = ["aluminum_profile", "steel_bar", "steel_tube", "metal_profile", "wood", "plastic_profile", "general_linear"]


class StockLength(BaseModel):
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


def _ser(body: MaterialIn) -> dict:
    return body.model_dump(mode="json")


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
    return {"items": await repo.find(flt, sort=("code", 1), skip=(page - 1) * size, limit=size),
            "total": await repo.count(flt)}


@router.post("", status_code=201)
async def create_material(body: MaterialIn, p: Principal = Depends(require("material:write"))):
    repo = Repo("materials", p)
    if await repo.count({"code": body.code}):
        raise HTTPException(status_code=409, detail="Material code already exists")
    ts = now_iso()
    doc = await repo.insert({"id": new_id(), **_ser(body), "version": 1, "created_at": ts, "updated_at": ts})
    await audit(p, "material.create", "material", doc["id"])
    return doc


@router.put("/{mid}")
async def update_material(mid: str, body: MaterialIn, p: Principal = Depends(require("material:write"))):
    repo = Repo("materials", p)
    cur = await repo.get(mid)
    if body.code != cur["code"] and await repo.count({"code": body.code}):
        raise HTTPException(status_code=409, detail="Material code already exists")
    await db.material_history.insert_one({**cur, "history_id": new_id(), "archived_at": now_iso()})
    await repo.update({"id": mid}, {"$set": {**_ser(body), "updated_at": now_iso()}, "$inc": {"version": 1}})
    await audit(p, "material.update", "material", mid)
    return await repo.get(mid)
