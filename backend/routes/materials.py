import re
from decimal import Decimal
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from pymongo.errors import DuplicateKeyError, PyMongoError

from core import Principal, Repo, db, new_id, now_iso, require
from openapi_models import ERROR_RESPONSES, MaterialFamiliesOut, MaterialListOut, MaterialOut
import presentation
import material_history as history

router = APIRouter(prefix="/api/materials")

FAMILIES = ["aluminum_profile", "steel_bar", "steel_tube", "metal_profile", "wood", "plastic_profile", "general_linear"]


class StockLength(BaseModel):
    id: Optional[str] = Field(default=None, min_length=1, max_length=64)
    length_mm: Decimal = Field(gt=0, le=1000000)
    quantity: Optional[int] = Field(default=None, ge=0)
    unit_cost: Optional[Decimal] = Field(default=None, ge=0)


class MaterialIn(BaseModel):
    version: Optional[int] = Field(default=None, ge=1)
    code: str = Field(min_length=1, max_length=64)
    description: str = Field(default="", max_length=500)
    family: Literal[tuple(FAMILIES)] = "general_linear"
    base_unit: Literal["mm"] = "mm"
    supplier: str = Field(default="", max_length=120)
    stock_lengths: List[StockLength] = Field(default_factory=list, max_length=50)
    status: Literal["active", "inactive"] = "active"


def _ser(body: MaterialIn, p: Principal, current=None) -> dict:
    doc = body.model_dump(mode="json", exclude={"version"})
    if current:
        # Omitted metadata preserves stored identity; defaults apply only on creation.
        for field in ("code", "description", "family", "base_unit", "supplier", "status"):
            if field not in body.model_fields_set:
                doc[field] = current.get(field, doc[field])
    financial = p.can("cost:read")
    if not financial:
        if any("unit_cost" in s.model_fields_set for s in body.stock_lengths):
            # Do not compare the proposed price with the secret: equality is a price oracle.
            raise HTTPException(403, "Changing prices requires cost:read")
    if current and not financial:
        for field in ("code", "family", "base_unit", "supplier"):
            if doc[field] != current.get(field, doc[field]):
                raise HTTPException(403, "Changing material economic identity requires cost:read")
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
        previous = existing.get(sid)
        if previous and not financial and Decimal(str(previous["length_mm"])) != body.stock_lengths[index].length_mm:
            raise HTTPException(403, "Changing existing stock length requires cost:read")
        # Omission preserves the prior price. An explicit null clears it.
        if not financial or "unit_cost" not in body.stock_lengths[index].model_fields_set:
            stock.update(presentation.pick(previous, "unit_cost price_entered"))
        elif stock["unit_cost"] is not None:
            stock["price_entered"] = True
        if stock["unit_cost"] is None:
            stock.pop("unit_cost")
    if financial and current and not set(old_ids) <= seen and any(
            s.id is None and "unit_cost" not in s.model_fields_set for s in body.stock_lengths):
        raise HTTPException(422, "Replacement rows require original identities or explicit prices")
    if not financial and not set(old_ids) <= seen:
        # Deleting/replacing a row would delete its confidential price, even if guessed as zero.
        raise HTTPException(403, "Removing existing stock rows requires cost:read")
    return doc


@router.get("/families", responses={200: {"model": MaterialFamiliesOut}})
async def families():
    return {"families": FAMILIES,
            "note": "Bar/profile cutting semantics (lo-cut/1.0) apply to all families in this release; roll cutting is not supported."}


@router.get("", responses={200: {"model": MaterialListOut}, **ERROR_RESPONSES})
async def list_materials(p: Principal = Depends(require("material:read")), q: str = Query("", max_length=100),
                         page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=200)):
    repo = Repo("materials", p)
    flt = {"$or": [{"code": {"$regex": re.escape(q), "$options": "i"}},
                   {"description": {"$regex": re.escape(q), "$options": "i"}}]} if q else {}
    return {"items": [presentation.material(d, p) for d in
                      await repo.find(flt, sort=("code", 1), skip=(page - 1) * size, limit=size)],
            "total": await repo.count(flt)}


async def _response(doc, p):
    status = await history.try_drain(db, p.org_id, doc["id"])
    return {**presentation.material(doc, p), "history_status": status}


@router.post("", status_code=201, responses={201: {"model": MaterialOut}, **ERROR_RESPONSES})
async def create_material(body: MaterialIn, p: Principal = Depends(require("material:write"))):
    repo = Repo("materials", p)
    repo.c = repo.c.with_options(write_concern=history.DURABLE)
    values = _ser(body, p)
    ts = now_iso()
    doc = {"id": new_id(), "org_id": p.org_id, **values, "version": 1, "created_at": ts, "updated_at": ts}
    entry = history.event(p, None, doc, new_id(), history.fingerprint(body))
    history.check_capacity(doc, entry)
    try:
        await repo.insert({**doc, "history_protocol": 1, "history_outbox": [entry]})
    except DuplicateKeyError:
        raise HTTPException(409, "Material code already exists") from None
    except PyMongoError:
        raise HTTPException(503, "Material write outcome unavailable; reload before retrying creation") from None
    return await _response(doc, p)


@router.put("/{mid}", responses={200: {"model": MaterialOut}, **ERROR_RESPONSES})
async def update_material(mid: str, body: MaterialIn, p: Principal = Depends(require("material:write")),
                          idempotency_key: Optional[str] = Header(None, max_length=100)):
    repo = Repo("materials", p)
    repo.c = repo.c.with_options(write_concern=history.DURABLE)
    try:
        cur = await repo.get(mid)
        # A forbidden explicit price remains forbidden on retries too.
        if not p.can("cost:read") and any("unit_cost" in s.model_fields_set for s in body.stock_lengths):
            raise HTTPException(403, "Changing prices requires cost:read")
        hid = history.identity(p, mid, idempotency_key) if idempotency_key else new_id()
        request_hash = history.fingerprint(body)
        if idempotency_key:
            previous = await history.replay(db, cur, hid, request_hash)
            if previous:
                return await _response(previous, p)
        values = _ser(body, p, cur)
        if body.version is None:
            raise HTTPException(428, "Material version required; reload to continue")
        if body.version != cur["version"]:
            raise HTTPException(409, "Material was modified by someone else; reload to continue")
        after = {**history.snapshot(cur), **values, "version": cur["version"] + 1, "updated_at": now_iso()}
        entry = history.event(p, cur, after, hid, request_hash)
        history.check_capacity({**cur, **values}, entry)
        res = await repo.update({"id": mid, "version": body.version},
                                {"$set": {**values, "updated_at": after["updated_at"], "history_protocol": 1},
                                 "$inc": {"version": 1}, "$push": {"history_outbox": entry}})
        if not res.matched_count:
            # Another request with the same key may have committed after our read.
            if idempotency_key:
                previous = await history.replay(db, await repo.get(mid), hid, request_hash)
                if previous:
                    return await _response(previous, p)
            raise HTTPException(409, "Material was modified by someone else; reload to continue")
    except DuplicateKeyError:
        raise HTTPException(409, "Material code already exists") from None
    except PyMongoError:
        raise HTTPException(503, "Material write outcome unavailable; retry with the same idempotency key") from None
    return await _response(after, p)
