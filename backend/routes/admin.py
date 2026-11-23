from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse

from core import db, require_platform_admin
from openapi_models import AdminOpsOut, ERROR_RESPONSES
from worker import WORKER_ID, worker_state
import presentation

router = APIRouter(prefix="/api/admin")


@router.get("/metrics", response_class=PlainTextResponse)
async def metrics(_: dict = Depends(require_platform_admin)):
    import telemetry
    signals=[row.get('operational_signals',{}) async for row in db.worker_telemetry.find(
        {'restore_quarantined':{'$ne':True}},{'_id':0,'operational_signals':1})]
    pressure={'cpu':[],'memory':[]}
    workers=hard_workers=queue_depth=queue_age=0
    async for row in db.worker_telemetry.find({'restore_quarantined':{'$ne':True},
            '$expr':{'$gt':['$last_seen',{'$dateSubtract':{'startDate':'$$NOW','unit':'second','amount':30}}]}},
            {'_id':0,'resource_pressure':1,'hard_isolation_available':1,'queue_depth':1,'oldest_queued_age_s':1}):
        workers+=1
        hard_workers+=int(row.get('hard_isolation_available') is True)
        if isinstance(row.get('queue_depth'),int) and not isinstance(row['queue_depth'],bool):queue_depth=max(queue_depth,row['queue_depth'])
        if isinstance(row.get('oldest_queued_age_s'),int) and not isinstance(row['oldest_queued_age_s'],bool):queue_age=max(queue_age,row['oldest_queued_age_s'])
        for resource in pressure:
            value=row.get('resource_pressure',{}).get(resource+'_pressure_avg10')
            if isinstance(value,(float,int)) and 0<=value<=100:pressure[resource].append(value)
    gauges=''.join(f'linearopt_worker_{resource}_pressure_avg10 {max(values)}\n' for resource,values in pressure.items() if values)
    gauges+=f'linearopt_workers_live {workers}\nlinearopt_workers_hard_isolation_ready {hard_workers}\nlinearopt_queue_depth {queue_depth}\nlinearopt_oldest_queued_age_seconds {queue_age}\n'
    return PlainTextResponse(telemetry.prometheus()+telemetry.worker_prometheus(signals)+gauges, media_type="text/plain; version=0.0.4")


@router.get("/ops", responses={200: {"model": AdminOpsOut}, **ERROR_RESPONSES})
async def ops(_: dict = Depends(require_platform_admin)):
    """Operational metrics only — no tenant business data is exposed."""
    async with await db.jobs.aggregate([{"$group": {"_id": "$state", "n": {"$sum": 1}}}]) as cursor:
        states = {d["_id"]: d["n"] async for d in cursor}
    async with await db.jobs.aggregate([{"$group": {"_id": "$result_status", "n": {"$sum": 1}}}]) as cursor:
        statuses = {d["_id"] or "none": d["n"] async for d in cursor}
    async with await db.jobs.aggregate([
        {"$match": {"result.attempts": {"$exists": True}}}, {"$unwind": "$result.attempts"},
        {"$group": {"_id": {"solver": "$result.attempts.solver", "outcome": "$result.attempts.outcome"},
                    "n": {"$sum": 1}, "avg_s": {"$avg": "$result.attempts.duration_s"}}}]) as cursor:
        attempts = await cursor.to_list()
    workers = [presentation.worker_metrics(row) async for row in db.worker_telemetry.find({}, {"_id": 0})]
    tenant_usage = [{"org_id": org["id"], "reserved_jobs": len(org.get("job_admissions", {}))}
                    async for org in db.organizations.find({}, {"id": 1, "job_admissions": 1})]
    return {"worker": presentation.worker_metrics({"id": WORKER_ID, **worker_state}), "workers": workers, "tenant_execution_usage": tenant_usage, "job_states": states, "result_statuses": statuses,
            "solver_outcomes": [{"solver": a["_id"]["solver"], "outcome": a["_id"]["outcome"], "count": a["n"],
                                 "avg_duration_s": round(a["avg_s"] or 0, 3)} for a in attempts],
            "tenants": await db.organizations.count_documents({}), "users": await db.users.count_documents({})}
