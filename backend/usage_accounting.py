"""Bounded roll-up from fenced attempt receipts and recorded report payloads."""
from datetime import datetime, timezone


METRICS = ("duration_ms", "cgroup_cpu_observed_us", "cgroup_memory_byte_ms_observed",
           "cgroup_memory_sampled_ms", "result_artifact_bytes")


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
    return {"month": start.strftime("%Y-%m"), "attempts": attempts, "outcomes": outcomes, "metrics": values,
            "report_payload_bytes": str(int(reports[0]["total"].to_decimal())) if reports else None,
            "recorded_report_responses": reports[0]["reports"] if reports else 0}
