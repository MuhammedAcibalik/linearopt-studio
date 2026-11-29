from collections import Counter
from decimal import Decimal, DecimalException
from time import monotonic
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

import core
from core import Principal, Repo, require
from inventory import InventoryStore, identity
from openapi_models import ERROR_RESPONSES
from optimization.certification import Uncertified
from presentation import stock_id
from recovery_integrity import verify_stored_result

router = APIRouter(prefix="/api/inventory")
quantity = Annotated[int, Field(strict=True, ge=1, le=10**12)]
record_id = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
reference = Annotated[str, Field(min_length=1, max_length=160)]
location = Annotated[str, Field(pattern=r"^\S(?:.*\S)?$", min_length=1, max_length=100)]
idempotency = Annotated[str, Header(alias="Idempotency-Key", pattern=r"^[A-Za-z0-9_.:-]{1,100}$")]


class RevisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int | None = Field(default=None, strict=True, ge=0, le=4096)


class ReceiveIn(RevisionIn):
    material_id: reference
    stock_id: reference
    quantity: quantity
    location: location


class ReserveIn(RevisionIn):
    lot_id: record_id
    quantity: quantity


class Assignment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stock_code: reference
    lot_id: record_id


class ApproveIn(RevisionIn):
    job_id: reference
    assignments: list[Assignment] = Field(min_length=1, max_length=200)


class CompleteIn(RevisionIn):
    actual_bars: dict[reference, quantity] = Field(min_length=1, max_length=200)
    location: location


class Movement(BaseModel):
    id: str
    revision: int
    action: Literal["receive", "reserve", "release", "approve", "complete", "cancel"]
    at: str
    quantity: int
    lot_id: str | None = None
    reservation_id: str | None = None
    order_id: str | None = None


class Lot(BaseModel):
    id: str
    material_id: str
    material_code: str
    stock_id: str
    # Canonical hundredths of one millimetre.
    length_units: int
    received: int
    available: int
    reserved: int
    consumed: int
    location: str
    source_lot_id: str | None = None
    source_job_id: str | None = None


class PlannedRemnant(BaseModel):
    length_units: int
    quantity: int


class StockRequirement(BaseModel):
    stock_code: str
    material_code: str
    length_units: int
    quantity: int
    remnants: list[PlannedRemnant]


class PlannedStock(StockRequirement):
    lot_id: str


class Order(BaseModel):
    id: str
    job_id: str
    project_id: str | None
    state: Literal["approved", "completed", "cancelled"]
    stock: list[PlannedStock]
    actual_bars: int | None = None


class LotPage(BaseModel):
    revision: int
    items: list[Lot]
    total: int


class MovementPage(BaseModel):
    revision: int
    items: list[Movement]
    total: int


class OrderPage(BaseModel):
    revision: int
    items: list[Order]
    total: int


class ProductionHandoff(BaseModel):
    revision: int
    order: Order | None
    required: list[StockRequirement]
    lots: list[Lot]


def page(doc, rows, offset, limit):
    return {"revision": doc["revision"], "items": rows[offset:offset + limit], "total": len(rows)}


@router.get("/lots", response_model=LotPage, responses=ERROR_RESPONSES)
async def list_lots(p: Principal = Depends(require("material:read")),
                    offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    doc = await InventoryStore(core.db, p).read("lots")
    return page(doc, list(doc["lots"].values()), offset, limit)


@router.get("/movements", response_model=MovementPage, responses=ERROR_RESPONSES)
async def list_movements(p: Principal = Depends(require("material:read")),
                         offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    doc = await InventoryStore(core.db, p).read("movements")
    return page(doc, [row["response"] for row in reversed(doc["movements"].values())], offset, limit)


@router.get("/production", response_model=OrderPage, responses=ERROR_RESPONSES)
async def list_orders(p: Principal = Depends(require("material:read")),
                      offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    doc = await InventoryStore(core.db, p).read("orders")
    return page(doc, list(reversed(doc["orders"].values())), offset, limit)


@router.post("/lots", status_code=201, response_model=Movement, responses=ERROR_RESPONSES)
async def receive_lot(body: ReceiveIn, key: idempotency, p: Principal = Depends(require("material:write"))):
    async def prepare():
        material = await Repo("materials", p).get(body.material_id)
        if material.get("status") != "active":
            raise HTTPException(409, "Material is inactive")
        row = next((row for i, row in enumerate(material["stock_lengths"]) if stock_id(material, row, i) == body.stock_id), None)
        if row is None:
            raise HTTPException(404, "Stock profile not found")
        try:
            units = Decimal(str(row["length_mm"])) * 100
            if not units.is_finite() or not 0 < units <= 100_000_000 or units != units.to_integral_value():
                raise ValueError()
        except (DecimalException, ValueError):
            raise HTTPException(422, "Stock profile requires valid hundredth-millimetre length") from None
        return {"material_id": material["id"], "material_code": material["code"], "stock_id": body.stock_id,
                "length_units": int(units), "received": body.quantity, "location": body.location}

    return await InventoryStore(core.db, p).commit("receive", key, body.model_dump(), prepare)


@router.post("/reservations", status_code=201, response_model=Movement, responses=ERROR_RESPONSES)
async def reserve_lot(body: ReserveIn, key: idempotency, p: Principal = Depends(require("material:write"))):
    return await InventoryStore(core.db, p).commit("reserve", key, body.model_dump())


@router.post("/reservations/{reservation_id}/release", response_model=Movement, responses=ERROR_RESPONSES)
async def release_reservation(reservation_id: record_id, body: RevisionIn, key: idempotency,
                              p: Principal = Depends(require("material:write"))):
    return await InventoryStore(core.db, p).commit("release", key, {**body.model_dump(), "reservation_id": reservation_id})


def verified_requirements(job):
    if job["state"] != "COMPLETED" or not job.get("result", {}).get("plan"):
        raise HTTPException(409, "A verified completed cutting plan is required")
    canonical, result = job.get("canonical"), job["result"]
    try:
        valid = verify_stored_result(canonical, result, deadline=monotonic() + 3)
    except (Uncertified, TypeError, KeyError, ValueError, MemoryError):
        valid = False
    if not valid:
        raise HTTPException(409, "Cutting plan could not be independently verified")
    counts = Counter()
    remnants = {}
    for pattern in result["plan"]["patterns"]:
        code, quantity = pattern["stock"], pattern["repetitions"]
        counts[code] += quantity
        length = pattern["metrics"]["remnant"]
        if length:
            remnants.setdefault(code, Counter())[length] += quantity
    stocks = {row["code"]: row for row in canonical["stocks"]}
    return [{"stock_code": code, "quantity": counts[code],
             "material_code": stocks[code]["material"], "length_units": stocks[code]["L"],
             "remnants": [{"length_units": length, "quantity": count}
                          for length, count in sorted(remnants.get(code, {}).items())]} for code in sorted(counts)]


def verified_stock(job, assignments):
    required = verified_requirements(job)
    lots = {row.stock_code: row.lot_id for row in assignments}
    if (not required or len(assignments) != len(lots) or len(lots) != len(set(lots.values()))
            or {row["stock_code"] for row in required} != set(lots)):
        raise HTTPException(422, "Assign one distinct inventory lot per used stock code")
    return [{**row, "lot_id": lots[row["stock_code"]]} for row in required]


@router.get("/production/jobs/{job_id}", response_model=ProductionHandoff, responses=ERROR_RESPONSES,
            dependencies=[Depends(require("job:run"))])
async def production_handoff(job_id: reference, p: Principal = Depends(require("material:write"))):
    job = await Repo("jobs", p).get(job_id, {"state": 1, "canonical": 1, "result": 1})
    order_id = identity("production", job_id)
    doc = await InventoryStore(core.db, p).read("lots", f"orders.{order_id}")
    order = doc.get("orders", {}).get(order_id)
    if order:
        return {"revision": doc["revision"], "order": order, "required": [], "lots": []}
    required = await run_in_threadpool(verified_requirements, job)
    min_quantity = {}
    for row in required:
        key = row["material_code"], row["length_units"]
        min_quantity[key] = min(row["quantity"], min_quantity.get(key, row["quantity"]))
    lots = [lot for lot in doc.get("lots", {}).values()
            if (needed := min_quantity.get((lot["material_code"], lot["length_units"]))) and lot["available"] >= needed]
    return {"revision": doc["revision"], "order": None, "required": required, "lots": lots}


@router.post("/production", status_code=201, response_model=Movement, responses=ERROR_RESPONSES,
             dependencies=[Depends(require("job:run"))])
async def approve_production(body: ApproveIn, key: idempotency, p: Principal = Depends(require("material:write"))):
    async def prepare():
        job = await Repo("jobs", p).get(body.job_id, {"state": 1, "canonical": 1, "result": 1, "project_id": 1})
        return {"job_id": body.job_id, "project_id": job.get("project_id"),
                "stock": await run_in_threadpool(verified_stock, job, body.assignments)}

    return await InventoryStore(core.db, p).commit("approve", key, body.model_dump(), prepare)


@router.post("/production/{order_id}/complete", response_model=Movement, responses=ERROR_RESPONSES,
             dependencies=[Depends(require("job:run"))])
async def complete_production(order_id: record_id, body: CompleteIn, key: idempotency,
                              p: Principal = Depends(require("material:write"))):
    return await InventoryStore(core.db, p).commit("complete", key, {**body.model_dump(), "order_id": order_id})


@router.post("/production/{order_id}/cancel", response_model=Movement, responses=ERROR_RESPONSES,
             dependencies=[Depends(require("job:run"))])
async def cancel_production(order_id: record_id, body: RevisionIn, key: idempotency,
                            p: Principal = Depends(require("material:write"))):
    return await InventoryStore(core.db, p).commit("cancel", key, {**body.model_dump(), "order_id": order_id})
