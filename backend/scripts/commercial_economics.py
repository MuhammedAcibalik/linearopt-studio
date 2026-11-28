"""Offline subscription unit economics and capacity scenario calculator.

Rates and workload measurements must be supplied by the caller. No payment
provider, plan mutation, metering write, tax advice or production quota change.
Values are decimal strings in a single explicitly chosen currency.
"""
import argparse
from decimal import Decimal, InvalidOperation, localcontext
from fractions import Fraction
from math import ceil, floor
import json
from pathlib import Path


FIELDS = {"currency", "plan", "monthly_jobs", "cpu_seconds_per_job", "gib_seconds_per_job",
          "cpu_hour_rate", "gib_hour_rate", "other_variable_per_job", "monthly_fixed_cost",
          "payment_fee_rate", "payment_fixed_fee", "target_margin", "monthly_price",
          "available_cpu", "available_gib", "reserved_cpu_per_job", "reserved_gib_per_job",
          "provider_job_limit", "tenant_job_limit", "p95_job_wall_seconds"}


def _d(value, name):
    if type(value) is not str or len(value) > 80:
        raise ValueError(f"{name}: provide an explicit decimal string")
    try:
        result = Decimal(value)
    except InvalidOperation:
        raise ValueError(f"{name}: invalid decimal") from None
    if not result.is_finite() or not 0 <= result <= Decimal("1e15") or result.as_tuple().exponent < -12:
        raise ValueError(f"{name}: invalid range or precision")
    return result


def _n(value, name, minimum=0):
    if type(value) is not int or not minimum <= value <= 10**12:
        raise ValueError(f"{name}: invalid integer")
    return value


def model(data, plans):
    if type(data) is not dict or set(data) != FIELDS:
        raise ValueError("missing or unexpected scenario field")
    plan = data["plan"]
    if type(plan) is not str or plan not in plans:
        raise ValueError("unknown plan")
    currency = data["currency"]
    if type(currency) is not str or len(currency)!=3 or not currency.isascii() or not currency.isalpha() or currency!=currency.upper():
        raise ValueError("currency must be a three-letter uppercase code")
    jobs = _n(data["monthly_jobs"], "monthly_jobs")
    provider = _n(data["provider_job_limit"], "provider_job_limit")
    tenant = _n(data["tenant_job_limit"], "tenant_job_limit")
    fields = FIELDS - {"currency","plan","monthly_jobs","provider_job_limit","tenant_job_limit"}
    d = {f:_d(data[f],f) for f in fields}
    if d["payment_fee_rate"] + d["target_margin"] >= 1:
        raise ValueError("fee plus target margin must be below one")
    if min(d["reserved_cpu_per_job"],d["reserved_gib_per_job"],d["p95_job_wall_seconds"]) <= 0:
        raise ValueError("positive job resource reservation and wall time required")
    limit = plans[plan]
    # Exact rational decisions; decimal rendering is informational only.
    f = {key: Fraction(value) for key, value in d.items()}
    variable = (f["cpu_seconds_per_job"]*f["cpu_hour_rate"] + f["gib_seconds_per_job"]*f["gib_hour_rate"])/3600 + f["other_variable_per_job"]
    fixed = f["monthly_fixed_cost"] + f["payment_fixed_fee"]
    base = fixed + variable*jobs
    price = f["monthly_price"]
    fees = price*f["payment_fee_rate"]
    profit = price-base-fees
    minimum = base/(1-f["payment_fee_rate"]-f["target_margin"])
    budget = price*(1-f["payment_fee_rate"]-f["target_margin"])-fixed
    included = max(0, floor(budget/variable)) if variable else None
    # A reservation limit, not a promised throughput/SLA. Actual scheduling
    # must also enforce shared provider quotas and tenant/global reservations.
    simultaneous = min(floor(f["available_cpu"]/f["reserved_cpu_per_job"]),
                       floor(f["available_gib"]/f["reserved_gib_per_job"]),
                       provider,tenant,limit["concurrent_jobs"])
    def display(value):
        with localcontext() as ctx:
            ctx.prec=32
            return str(Decimal(value.numerator)/Decimal(value.denominator))
    cents = ceil(minimum*100)
    return {"currency":currency,"plan":plan,"authoritative_plan_limits":dict(limit),
            "variable_cost_per_delivered_job":display(variable),
            "monthly_cost_at_scenario_volume":display(base+fees),"monthly_contribution":display(profit),
            "contribution_margin":display(profit/price) if price else None,
            "minimum_monthly_price_at_target_margin":f"{cents//100}.{cents%100:02d}",
            "scenario_job_allowance_at_target_margin":included,
            "fixed_cost_not_covered_at_target_margin":budget<0,
            "simultaneous_reservation_upper_limit":simultaneous,
            "idealized_jobs_per_hour_at_p95_wall":display(Fraction(simultaneous*3600)/f["p95_job_wall_seconds"]),
            "warning":"Scenario only: no billing changes, no tax, no live entitlement or throughput promise. Validate workload, rates and concurrency in 017."}


def main():
    from policy import PLANS
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("scenario",type=Path)
    a=p.parse_args()
    if a.scenario.stat().st_size>64*1024:
        raise SystemExit("scenario too large")
    print(json.dumps(model(json.loads(a.scenario.read_text(encoding="utf-8")),PLANS),indent=2))


if __name__=="__main__":
    main()
