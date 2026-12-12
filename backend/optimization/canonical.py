"""Canonical 1D optimization model (lo-canonical/1.0). See docs/CANONICAL_OPTIMIZATION_MODEL.md."""
import hashlib
import json
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field

SCALE = 100  # integer units: 0.01 mm
SCHEMA_VERSION = "lo-canonical/1.0"
CUT_POLICY = "lo-cut/1.0"
MAX_QTY = 10**12

# objective key -> sense
OBJECTIVES = {
    "stock_count": "min",
    "material_cost": "min",
    "total_stock_length": "min",
    "scrap_length": "min",
    "distinct_patterns": "min",
    "reusable_remnant": "max",
}
CONSTRAINT_TYPES = {"max_pieces_per_pattern"}


class InvalidInput(Exception):
    def __init__(self, message, details=None):
        super().__init__(message)
        self.details = details or []


class UnsupportedConstraint(Exception):
    pass


class StockIn(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    material: str = Field(default="DEFAULT", min_length=1, max_length=64)
    length_mm: Decimal = Field(gt=0, le=Decimal("1000000"))
    quantity: Optional[int] = Field(default=None, ge=0, le=MAX_QTY)
    unit_cost: Decimal = Field(default=Decimal(0), ge=0, le=Decimal("1000000000"))


class PartIn(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    material: str = Field(default="DEFAULT", min_length=1, max_length=64)
    length_mm: Decimal = Field(gt=0, le=Decimal("1000000"))
    quantity: int = Field(ge=0, le=MAX_QTY)


class RulesIn(BaseModel):
    kerf_mm: Decimal = Field(default=Decimal(0), ge=0, le=100)
    head_trim_mm: Decimal = Field(default=Decimal(0), ge=0, le=100000)
    tail_trim_mm: Decimal = Field(default=Decimal(0), ge=0, le=100000)
    min_remnant_mm: Decimal = Field(default=Decimal(0), ge=0, le=1000000)


class ConstraintIn(BaseModel):
    type: str = Field(min_length=1, max_length=64)
    value: Optional[int] = None


class ProblemIn(BaseModel):
    stocks: List[StockIn] = Field(min_length=1, max_length=200)
    parts: List[PartIn] = Field(min_length=1, max_length=2000)
    rules: RulesIn = RulesIn()
    objectives: List[str] = Field(default_factory=lambda: ["stock_count", "scrap_length"], min_length=1, max_length=6)
    constraints: List[ConstraintIn] = Field(default_factory=list, max_length=20)
    currency: str = Field(default="TRY", min_length=3, max_length=3)


def _hundredths(v: Decimal) -> Decimal:
    # Multiplication under the ambient Decimal precision can silently round
    # away a very small, but nonzero, fractional cent or length.
    sign, digits, exponent = Decimal(v).as_tuple()
    return Decimal((sign, digits, exponent + 2))


def _units(v: Decimal, field: str) -> int:
    q = _hundredths(v)
    if q != q.to_integral_value():
        raise InvalidInput(f"{field}: precision finer than 0.01 mm is not supported", [field])
    return int(q)


def _cents(v: Decimal, field: str) -> int:
    q = _hundredths(v)
    if q != q.to_integral_value():
        raise InvalidInput(f"{field}: more than 2 decimals", [field])
    return int(q)


def canonicalize(p: ProblemIn) -> dict:
    if len(set(p.objectives)) != len(p.objectives):
        raise InvalidInput("Duplicate objective in priority list")
    for o in p.objectives:
        if o not in OBJECTIVES:
            raise InvalidInput(f"Unknown objective '{o}'", [o])
    constraints = {}
    for c in p.constraints:
        if c.type not in CONSTRAINT_TYPES:
            raise UnsupportedConstraint(f"Constraint type '{c.type}' has no registered mathematical semantics")
        if c.type == "max_pieces_per_pattern":
            if c.value is None or c.value < 1:
                raise InvalidInput("max_pieces_per_pattern requires an integer value >= 1")
            constraints["max_pieces_per_pattern"] = min(constraints.get("max_pieces_per_pattern", c.value), c.value)
    r = p.rules
    k, h, t, rmin = (_units(r.kerf_mm, "kerf"), _units(r.head_trim_mm, "head_trim"),
                     _units(r.tail_trim_mm, "tail_trim"), _units(r.min_remnant_mm, "min_remnant"))
    stocks, seen = [], set()
    for s in p.stocks:
        if s.code in seen:
            raise InvalidInput(f"Duplicate stock code '{s.code}'", [s.code])
        seen.add(s.code)
        L = _units(s.length_mm, f"stock {s.code} length")
        W = L - (h + k if h else 0) - (t + k if t else 0)
        if W <= 0:
            raise InvalidInput(f"Stock {s.code} is not longer than the mandatory trims and their cuts", [s.code])
        stocks.append({"code": s.code, "material": s.material, "L": L, "W": W, "C": W + k,
                       "avail": s.quantity, "cost": _cents(s.unit_cost, f"stock {s.code} cost")})
    merged = {}
    for pt in p.parts:
        l = _units(pt.length_mm, f"part {pt.code} length")
        if pt.code in merged:
            m = merged[pt.code]
            if m["l"] != l or m["material"] != pt.material:
                raise InvalidInput(f"Part code '{pt.code}' used with different length/material", [pt.code])
            m["d"] += pt.quantity
        else:
            merged[pt.code] = {"code": pt.code, "material": pt.material, "l": l, "w": l + k, "d": pt.quantity}
    parts = [m for m in merged.values() if m["d"] > 0]
    stocks.sort(key=lambda s: (s["material"], -s["L"], s["code"]))
    parts.sort(key=lambda q: (q["material"], -q["l"], q["code"]))
    cp = {"schema": SCHEMA_VERSION, "policy": CUT_POLICY, "scale": SCALE, "currency": p.currency,
          "rules": {"k": k, "h": h, "t": t, "rmin": rmin}, "stocks": stocks, "parts": parts,
          "objectives": list(p.objectives), "constraints": constraints}
    cp["hash"] = problem_hash(cp)
    return cp


def problem_hash(cp: dict) -> str:
    body = {k: v for k, v in cp.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def objective_key(objectives, values: dict) -> tuple:
    """Lexicographic minimization key (maximize objectives negated)."""
    return tuple(values[o] if OBJECTIVES[o] == "min" else -values[o] for o in objectives)


def lex_less(a, b) -> bool:
    return tuple(a) < tuple(b)
