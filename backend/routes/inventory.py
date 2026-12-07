from collections import Counter
from datetime import date
from decimal import Decimal, DecimalException
from time import monotonic
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.concurrency import run_in_threadpool

import core
import production_cost
from core import Principal, Repo, require
from inventory import InventoryStore, identity
from production import pattern_manifest, pattern_snapshot, progress
from openapi_models import ERROR_RESPONSES
from order_binding import ORDER_CHANGED, canonical_demand, validate_order_binding
from optimization.certification import Uncertified
from presentation import result_revision as published_revision, stock_id
from recovery_integrity import verify_stored_result

router = APIRouter(prefix="/api/inventory")
Quantity = Annotated[int, Field(strict=True, ge=1, le=10**12)]
record_id = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
reference = Annotated[str, Field(min_length=1, max_length=160)]
location = Annotated[str, Field(pattern=r"^\S(?:.*\S)?$", min_length=1, max_length=100)]
idempotency = Annotated[str, Header(alias="Idempotency-Key", pattern=r"^[A-Za-z0-9_.:-]{1,100}$")]


class RevisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int | None = Field(default=None, strict=True, ge=0, le=2**53-1)


currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]


class UnitCost(BaseModel):
    model_config = ConfigDict(extra="forbid")
    currency: currency
    amount_minor: int = Field(strict=True, ge=0, le=10**12)


class ReceiveIn(RevisionIn):
    material_id: reference
    stock_id: reference
    quantity: Quantity
    location: location
    unit_cost: UnitCost | None = None


class CostEntry(RevisionIn):
    category: Literal["labor", "other"]
    currency: currency
    amount_minor: Quantity
    reason: str = Field(pattern=r"^\S(?:.*\S)?$", min_length=1, max_length=250)


class CostReversal(RevisionIn):
    reverses: record_id
    reason: str = Field(pattern=r"^\S(?:.*\S)?$", min_length=1, max_length=250)


class CostSummary(BaseModel):
    unpriced_bars: int
    currencies: dict[str, dict[str, str]]


class ProductionCost(BaseModel):
    policy: Literal["per-bar-proportional/v1"] | None
    planned: CostSummary | None
    actual: CostSummary | None


class ReserveIn(RevisionIn):
    lot_id: record_id
    quantity: Quantity


class Assignment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stock_code: reference
    lot_id: record_id
    quantity: Quantity | None = None


class ApproveIn(RevisionIn):
    job_id: reference
    assignments: list[Assignment] = Field(min_length=1, max_length=512)
    sale_id: record_id | None = None


class CompleteIn(RevisionIn):
    actual_bars: dict[reference, Quantity] = Field(min_length=1, max_length=200)
    location: location


class Cut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pattern_id: reference
    lot_id: record_id
    repetitions: Quantity


class RecordRun(RevisionIn):
    cuts: list[Cut] = Field(min_length=1, max_length=512)
    location: location


class CustomerIn(RevisionIn):
    name: Annotated[str, Field(pattern=r"^\S(?:.*\S)?$", max_length=120)]
    reference: Annotated[str, Field(max_length=80)] = ""


class SaleLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Annotated[str, Field(min_length=1, max_length=64)]
    material: Annotated[str, Field(min_length=1, max_length=64)]
    length_units: Annotated[int, Field(strict=True, ge=1, le=10**8)]
    quantity: Quantity


class SaleIn(RevisionIn):
    customer_id: record_id
    reference: reference
    due: date
    lines: list[SaleLine] = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def unique_parts(self):
        if len({row.code for row in self.lines}) != len(self.lines):
            raise ValueError("Part codes must be unique")
        return self


class SaleRevisionIn(SaleIn):
    order_version: Annotated[int, Field(strict=True, ge=1)]


class Customer(BaseModel):
    id: str
    name: str
    reference: str


class SaleRevision(BaseModel):
    customer_id: str
    reference: str
    due: date
    lines: list[SaleLine]


class Sale(BaseModel):
    id: str
    state: Literal["draft", "production", "completed", "cancelled", "delivered"]
    version: int
    order_id: str | None = None
    revisions: list[SaleRevision]


class SalesPage(BaseModel):
    revision: int
    items: list[Sale]
    total: int


class CustomerPage(BaseModel):
    revision: int
    items: list[Customer]
    total: int


class Movement(BaseModel):
    id: str
    revision: int
    action: Literal["receive", "reserve", "release", "approve", "start", "record_run", "complete", "cancel",
                    "customer", "sale_create", "sale_revise", "sale_deliver", "cost_adjust"]
    at: str
    quantity: int
    lot_id: str | None = None
    reservation_id: str | None = None
    order_id: str | None = None
    customer_id: str | None = None
    sale_id: str | None = None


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
    source_run_id: str | None = None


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


class ProductionPattern(BaseModel):
    stock_code: str
    repetitions: int
    counts: dict[str, int]
    remnant_units: int


class Order(BaseModel):
    id: str
    job_id: str
    project_id: str | None
    state: Literal["approved", "in_progress", "partially_completed", "completed", "cancelled"]
    stock: list[PlannedStock]
    actual_bars: int | None = None
    sale_id: str | None = None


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
    lots_total: int
    patterns: dict[str, ProductionPattern] | None = None
    remaining: list[Cut] | None = None


@router.get("/customers", response_model=CustomerPage, responses=ERROR_RESPONSES)
async def customers(p: Principal = Depends(require("project:read")),
                    offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    return await InventoryStore(core.db, p).page("customers", offset, limit)


@router.post("/customers", response_model=Movement, status_code=201, responses=ERROR_RESPONSES)
async def create_customer(body: CustomerIn, key: idempotency, p: Principal = Depends(require("project:write"))):
    return await InventoryStore(core.db, p).commit("customer", key,
        {"customer": body.model_dump(exclude={"expected_revision"}), "expected_revision": body.expected_revision})


@router.get("/sales", response_model=SalesPage, responses=ERROR_RESPONSES)
async def sales(p: Principal = Depends(require("project:read")),
                offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    return await InventoryStore(core.db, p).page("sales", offset, limit, reverse=True)


@router.get("/sales/{sale_id}", response_model=Sale, responses=ERROR_RESPONSES)
async def read_sale(sale_id: record_id, p: Principal = Depends(require("project:read"))):
    doc = await InventoryStore(core.db, p).read(f"sales.{sale_id}")
    if sale_id not in doc.get("sales", {}):
        raise HTTPException(404, "Commercial order not found")
    return doc["sales"][sale_id]


@router.post("/sales", response_model=Movement, status_code=201, responses=ERROR_RESPONSES)
async def create_sale(body: SaleIn, key: idempotency, p: Principal = Depends(require("project:write"))):
    return await InventoryStore(core.db, p).commit("sale_create", key,
        {"sale": body.model_dump(mode="json", exclude={"expected_revision"}), "expected_revision": body.expected_revision})


@router.post("/sales/{sale_id}/revisions", response_model=Movement, responses=ERROR_RESPONSES)
async def revise_sale(sale_id: record_id, body: SaleRevisionIn, key: idempotency,
                      p: Principal = Depends(require("project:write"))):
    return await InventoryStore(core.db, p).commit("sale_revise", key, {
        "sale_id": sale_id, "order_version": body.order_version, "expected_revision": body.expected_revision,
        "sale": body.model_dump(mode="json", exclude={"expected_revision", "order_version"}),
    })


@router.post("/sales/{sale_id}/deliver", response_model=Movement, responses=ERROR_RESPONSES)
async def deliver_sale(sale_id: record_id, body: RevisionIn, key: idempotency,
                       p: Principal = Depends(require("project:write"))):
    return await InventoryStore(core.db, p).commit("sale_deliver", key, {**body.model_dump(), "sale_id": sale_id})


@router.get("/lots", response_model=LotPage, responses=ERROR_RESPONSES)
async def list_lots(p: Principal = Depends(require("material:read")),
                    offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    return await InventoryStore(core.db, p).page("lots", offset, limit)


@router.get("/movements", response_model=MovementPage, responses=ERROR_RESPONSES)
async def list_movements(p: Principal = Depends(require("material:read")),
                         offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    return await InventoryStore(core.db, p).movement_page(offset, limit)


@router.get("/production", response_model=OrderPage, responses=ERROR_RESPONSES)
async def list_orders(p: Principal = Depends(require("material:read")),
                      offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    return await InventoryStore(core.db, p).page("orders", offset, limit, reverse=True)


@router.post("/lots", status_code=201, response_model=Movement, responses=ERROR_RESPONSES)
async def receive_lot(body: ReceiveIn, key: idempotency, p: Principal = Depends(require("material:write"))):
    if body.unit_cost is not None and not p.can("cost:read"):
        raise HTTPException(403, "Valued inventory requires cost:read")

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
        lot = {"material_id": material["id"], "material_code": material["code"], "stock_id": body.stock_id,
               "length_units": int(units), "received": body.quantity, "location": body.location}
        if body.unit_cost is not None:
            lot["unit_cost"] = body.unit_cost.model_dump()
        return lot

    command = body.model_dump()
    if body.unit_cost is None:
        del command["unit_cost"]
    return await InventoryStore(core.db, p).commit("receive", key, command, prepare)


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
    required = {row["stock_code"]: row for row in verified_requirements(job)}
    used, totals, stock = set(), Counter(), []
    for row in assignments:
        code = row.stock_code
        key = (code, row.lot_id)
        if key in used or code not in required:
            raise HTTPException(422, "Duplicate or unknown stock and inventory lot assignment")
        used.add(key)
        attributes = required[code]
        amount = attributes["quantity"] if row.quantity is None else row.quantity
        totals[code] += amount
        stock.append({**attributes, "lot_id": row.lot_id, "quantity": amount, "remnants": []})
    if totals != {code: row["quantity"] for code, row in required.items()}:
        raise HTTPException(422, "Assigned quantities must equal verified stock requirements")
    patterns = pattern_snapshot(job["result"]["plan"], include_scrap=True)
    return {"stock": stock, "patterns": patterns, "manifest": pattern_manifest(patterns, stock),
            "solution_hash": job["result"]["solution_hash"], "runs": {}}


def require_published_revision(job, org_id, job_id, revision):
    if revision is not None:
        plan = (job.get("result") or {}).get("plan") or {}
        if published_revision(job, org_id, job_id, len(plan.get("patterns") or [])) != revision:
            raise HTTPException(409, "Cutting plan revision changed")


@router.get("/production/jobs/{job_id}", response_model=ProductionHandoff, responses=ERROR_RESPONSES,
            dependencies=[Depends(require("job:run"))])
async def production_handoff(job_id: reference, p: Principal = Depends(require("material:write")),
                             offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=512),
                             lot_location: str | None = Query(None, min_length=1, max_length=120),
                             revision: str | None = Query(None, pattern=r"^[0-9a-f]{24}$")):
    job = await Repo("jobs", p).get(job_id, {"state": 1, "canonical": 1, "result": 1, "problem_hash": 1,
                                          "execution_generation": 1, "completed_at": 1})
    require_published_revision(job, p.org_id, job_id, revision)
    order_id = identity("production", job_id)
    store = InventoryStore(core.db, p)
    revision, order, lots, total = await store.lots_for_order(order_id)
    required = []
    if order is None:
        required = await run_in_threadpool(verified_requirements, job)
        revision, order, lots, total = await store.lots_for_order(
            order_id, required, offset=offset, limit=limit, location=lot_location
        )
    if order:
        result = {"revision": revision, "order": order, "required": [], "lots": lots, "lots_total": total}
        if "manifest" in order:
            planned, executed = progress(order)
            result["patterns"] = order["patterns"]
            result["remaining"] = [{"pattern_id": pattern, "lot_id": lot, "repetitions": count}
                                   for (pattern, lot), count in (planned - executed).items()
                                   if order["state"] != "cancelled"]
        return result
    return {"revision": revision, "order": None, "required": required, "lots": lots, "lots_total": total}


@router.post("/production", status_code=201, response_model=Movement, responses=ERROR_RESPONSES,
             dependencies=[Depends(require("job:run"))])
async def approve_production(body: ApproveIn, key: idempotency, p: Principal = Depends(require("material:write")),
                             revision: str | None = Query(None, pattern=r"^[0-9a-f]{24}$")):
    store = InventoryStore(core.db, p)
    if body.sale_id and not p.can("project:write"):
        raise HTTPException(403, "Commercial order linking requires project:write")

    async def prepare():
        job = await Repo("jobs", p).get(body.job_id, {"state": 1, "canonical": 1, "result": 1, "project_id": 1,
                                                    "sale_binding": 1, "problem_hash": 1, "execution_generation": 1,
                                                    "completed_at": 1})
        require_published_revision(job, p.org_id, body.job_id, revision)
        binding = job.get("sale_binding")
        if binding and body.sale_id != binding["sale_id"]:
            raise HTTPException(409, "The plan must be released to its original order.")
        verified = await run_in_threadpool(verified_stock, job, body.assignments)
        if body.sale_id:
            doc = await store.read(f"sales.{body.sale_id}")
            sale = doc.get("sales", {}).get(body.sale_id)
            if not sale:
                raise HTTPException(404, "Commercial order not found")
            if binding:
                digest = validate_order_binding(sale, binding, job["canonical"])
                if digest != binding.get("demand_hash"):
                    raise HTTPException(409, ORDER_CHANGED)
            elif canonical_demand(job["canonical"]) != sorted(
                (line["code"], line["material"], line["length_units"], line["quantity"]) for line in sale["revisions"][-1]["lines"]
            ):
                raise HTTPException(422, "Optimization input does not match the commercial order revision")
            verified.update(sale_id=body.sale_id, sale_version=sale["version"])
        return {"job_id": body.job_id, "project_id": job.get("project_id"), **verified}

    command = body.model_dump()
    for row in command["assignments"]:
        if row["quantity"] is None:
            del row["quantity"]
    if command["sale_id"] is None:
        del command["sale_id"]
    return await store.commit("approve", key, command, prepare)


@router.post("/production/{order_id}/start", response_model=Movement, responses=ERROR_RESPONSES,
             dependencies=[Depends(require("job:run"))])
async def start_production(order_id: record_id, body: RevisionIn, key: idempotency,
                           p: Principal = Depends(require("material:write"))):
    return await InventoryStore(core.db, p).commit("start", key, {**body.model_dump(), "order_id": order_id})


@router.post("/production/{order_id}/runs", status_code=201, response_model=Movement, responses=ERROR_RESPONSES,
             dependencies=[Depends(require("job:run"))])
async def record_production(order_id: record_id, body: RecordRun, key: idempotency,
                            p: Principal = Depends(require("material:write"))):
    return await InventoryStore(core.db, p).commit("record_run", key, {**body.model_dump(), "order_id": order_id})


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


@router.get("/production/{order_id}/cost", response_model=ProductionCost, responses=ERROR_RESPONSES,
            dependencies=[Depends(require("material:read"))])
async def order_cost(order_id: record_id, p: Principal = Depends(require("cost:read"))):
    doc = await InventoryStore(core.db, p).read(f"orders.{order_id}")
    if order_id not in doc.get("orders", {}):
        raise HTTPException(404, "Production order not found")
    return production_cost.present(doc["orders"][order_id].get("accounting"))


@router.post("/production/{order_id}/cost", response_model=Movement, status_code=201, responses=ERROR_RESPONSES,
             dependencies=[Depends(require("material:write"))])
async def post_order_cost(order_id: record_id, body: CostEntry | CostReversal, key: idempotency,
                          p: Principal = Depends(require("cost:read"))):
    return await InventoryStore(core.db, p).commit("cost_adjust", key, {
        "order_id": order_id, "expected_revision": body.expected_revision,
        "entry": body.model_dump(exclude={"expected_revision"}),
    })
