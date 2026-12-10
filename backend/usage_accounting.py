"""Bounded roll-up from fenced attempts, retained results and report payloads."""
from datetime import datetime, timezone
from fractions import Fraction

from fastapi import HTTPException
from pymongo import ReadPreference
from pymongo.errors import PyMongoError
from pymongo.read_concern import ReadConcern

from job_store import DURABLE
from production import identity


METRICS = ("duration_ms", "cgroup_cpu_observed_us", "cgroup_memory_byte_ms_observed",
           "cgroup_memory_sampled_ms", "result_artifact_bytes", "reserved_memory_byte_ms")
PERIOD_COLLECTION = "usage_periods"


def interval(month):
    start = datetime.strptime(month, "%Y-%m").replace(tzinfo=timezone.utc)
    end = start.replace(month=start.month + 1) if start.month < 12 else start.replace(year=start.year + 1, month=1)
    return start, end


async def rollup(database, org, start, end):
    group = {"_id": "$receipt.v.outcome", "attempts": {"$sum": 1}}
    for field in METRICS:
        expr = "$receipt.v." + field
        present = {"$and": [{"$in": [{"$type": expr}, ["int", "long"]]}, {"$gte": [expr, 0]}]}
        group[field + "_count"] = {"$sum": {"$cond": [present, 1, 0]}}
        group[field + "_sum"] = {"$sum": {"$cond": [present, {"$toDecimal": expr}, 0]}}
    async with await database.jobs.aggregate([
        {"$match": {"org_id": org, "usage_receipts_v1": {"$exists": True}}},
        {"$project": {"receipt": {"$objectToArray": "$usage_receipts_v1"}}},
        {"$unwind": "$receipt"},
        {"$match": {"receipt.v.settled_at": {"$gte": start, "$lt": end}}},
        {"$group": group},
    ], maxTimeMS=5000) as cursor:
        rows = await cursor.to_list(32)
    outcomes = {row["_id"]: row["attempts"] for row in rows}
    attempts = sum(outcomes.values())
    values = {}
    for field in METRICS:
        measured = sum(row[field + "_count"] for row in rows)
        total = sum(int(row[field + "_sum"].to_decimal()) if hasattr(row[field + "_sum"], "to_decimal")
                    else row[field + "_sum"] for row in rows)
        values[field] = {"total": str(total) if measured else None, "observed": measured, "missing": attempts - measured}
    async with await database.audit_events.aggregate([
        {"$match": {"org_id": org, "at": {"$gte": start.isoformat(), "$lt": end.isoformat()},
                    "action": {"$in": ["job.export_pdf", "job.export_xlsx"]},
                    "detail.report_payload_bytes": {"$type": ["int", "long"], "$gte": 0}}},
        {"$group": {"_id": None, "reports": {"$sum": 1}, "total": {"$sum": {"$toDecimal": "$detail.report_payload_bytes"}}}},
    ], maxTimeMS=5000) as cursor:
        reports = await cursor.to_list(1)
    storage = await retained_results(database, org, start, min(end, datetime.now(timezone.utc)))
    return {"month": start.strftime("%Y-%m"), "attempts": attempts, "outcomes": outcomes, "metrics": values,
            "report_payload_bytes": str(int(reports[0]["total"].to_decimal())) if reports else None,
            "recorded_report_responses": reports[0]["reports"] if reports else 0,
            "retained_result_bson_byte_ms": str(int(storage["total"].to_decimal())) if storage else None,
            "retained_result_documents": storage["documents"] if storage else 0}


async def retained_results(database, org, start, end):
    """Logical BSON of still-retained terminal results since publication.

    Excludes removed artifacts, indexes, compression, backups and replicas.
    This observation has no role in provider storage or billing totals.
    """
    if end <= start:
        return None
    async with await database.jobs.aggregate([
        {"$match": {"org_id": org, "state": "COMPLETED", "result.verification.valid": True}},
        {"$project": {"_id": 0, "bytes": {"$bsonSize": "$result"},
                      "published": {"$convert": {"input": "$completed_at", "to": "date", "onError": None}}}},
        {"$match": {"published": {"$type": "date", "$lt": end}}},
        {"$group": {"_id": None, "documents": {"$sum": 1}, "total": {"$sum": {"$multiply": [
            {"$toDecimal": "$bytes"}, {"$subtract": [end, {"$max": [start, "$published"]}]}]}}}},
    ], maxTimeMS=5000) as cursor:
        rows = await cursor.to_list(1)
    return rows[0] if rows else None


def matches_measurements(closed, current):
    # A historic close is reconciled at its original measurement schema.
    return all(key in current and (all(current[key].get(field) == measurement for field, measurement in value.items())
               if key == "metrics" else current[key] == value) for key, value in closed.items())


def worker_subtotal(measured, rates):
    metrics = measured["metrics"]
    cpu, memory = (metrics[key] for key in ("cgroup_cpu_observed_us", "cgroup_memory_byte_ms_observed"))
    if any(row["total"] is None or row["missing"] for row in (cpu, memory)):
        return None
    amount = (Fraction(int(cpu["total"]) * rates["cpu_second_minor"], 10**6)
              + Fraction(int(memory["total"]) * rates["gib_hour_minor"], 2**30 * 3_600_000))
    return str(-(-amount.numerator // amount.denominator))


def period_collection(database):
    return database[PERIOD_COLLECTION].with_options(
        write_concern=DURABLE, read_concern=ReadConcern("majority"), read_preference=ReadPreference.PRIMARY,
    )


def valid_period(doc):
    try:
        closes = doc["rates"], doc["measurements"], doc["actor"], doc["closed_at"]
        if (doc["_id"] != identity("usage-period/v1", doc["org_id"], doc["month"])
                or doc["month"] != doc["measurements"]["month"]
                or doc["digest"] != identity("usage-period/v1", *closes)):
            return False
        return (doc["worker_subtotal_minor"] == worker_subtotal(doc["measurements"], doc["rates"])
                and doc["storage_byte_hours"] is None and doc["network_bytes"] is None)
    except (KeyError, TypeError, ValueError):
        return False


def public_period(doc):
    if not valid_period(doc):
        raise HTTPException(503, "Usage period needs reconciliation")
    return {field: doc[field] for field in ("month", "rates", "closed_at", "measurements", "worker_subtotal_minor",
                                             "storage_byte_hours", "network_bytes")}


async def close_period(database, org, actor, month, rates):
    start, end = interval(month)
    if end > datetime.now(timezone.utc):
        raise HTTPException(409, "Only ended usage periods can be closed")
    store = period_collection(database)
    criteria = {"_id": identity("usage-period/v1", org, month), "org_id": org}
    doc = await store.find_one(criteria)
    if not doc:
        measured = await rollup(database, org, start, end)
        at = datetime.now(timezone.utc).isoformat()
        doc = {**criteria, "month": month, "actor": actor, "closed_at": at, "rates": rates,
               "measurements": measured, "worker_subtotal_minor": worker_subtotal(measured, rates),
               "storage_byte_hours": None, "network_bytes": None,
               "digest": identity("usage-period/v1", rates, measured, actor, at)}
        try:
            await store.insert_one(doc)
        except PyMongoError:
            observed = await store.find_one(criteria)
            if not observed:
                raise
            doc = observed
    if doc["rates"] != rates:
        raise HTTPException(409, "Usage period already closed with another tariff")
    return public_period(doc)


async def reconcile_period(database, org, month):
    doc = await read_period(database, org, month)
    if not doc:
        raise HTTPException(404, "Usage period is not closed")
    checked = public_period(doc)
    current = await rollup(database, org, *interval(month))
    return {**checked, "matches_current": matches_measurements(checked["measurements"], current)}


async def read_period(database, org, month):
    return await period_collection(database).find_one({"_id": identity("usage-period/v1", org, month), "org_id": org})
