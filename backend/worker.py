"""Durable optimization job worker: leases jobs from MongoDB, runs the Solver Hub off the event loop, recovers expired leases."""
import asyncio
import logging
import os
import socket
import time
from datetime import datetime, timedelta, timezone

from pymongo import MongoClient, ReturnDocument

from optimization import hub

log = logging.getLogger("linearopt.worker")
WORKER_ID = f"{socket.gethostname()}-{os.getpid()}"
MAX_CONCURRENT = 1  # preview pod has a 2 GB cgroup; one job (up to 3 capped solver processes) at a time
LEASE_S = 30
MAX_ATTEMPTS = 2  # a job that kills its worker is retried once, then failed (poison-job guard)
worker_state = {"running": 0, "started_at": None, "last_tick": None, "processed": 0}
_sync = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]


def _now():
    return datetime.now(timezone.utc)


def _iso(dt=None):
    return (dt or _now()).isoformat()


def _execute(job_id: str):
    jobs = _sync.jobs
    job = jobs.find_one({"id": job_id})
    last = {"t": 0.0, "cancel": False}

    def heartbeat():
        jobs.update_one({"id": job_id, "worker_id": WORKER_ID},
                        {"$set": {"lease_until": _iso(_now() + timedelta(seconds=LEASE_S)), "updated_at": _iso()}})

    def on_event(e):
        e["at"] = _iso()
        upd = {"$push": {"events": {"$each": [e], "$slice": -200}}, "$set": {"stage": e.get("stage")}}
        if e.get("stage") == "VERIFYING":
            upd["$set"]["state"] = "VERIFYING"
        jobs.update_one({"id": job_id}, upd)
        heartbeat()

    def is_cancelled():
        if time.monotonic() - last["t"] > 1.0:
            last["t"] = time.monotonic()
            d = jobs.find_one({"id": job_id}, {"cancel_requested": 1})
            last["cancel"] = bool(d and d.get("cancel_requested"))
            heartbeat()
        return last["cancel"]

    try:
        res = hub.run(job["canonical"], mode=job["mode"], requested=job.get("solvers"), time_limit=job["time_limit_s"],
                      inject=job.get("inject_failures"), on_event=on_event, is_cancelled=is_cancelled)
        state = "CANCELLED" if res["status"] == "CANCELLED" else "COMPLETED"
        jobs.update_one({"id": job_id}, {"$set": {"state": state, "result_status": res["status"], "result": res,
                                                  "completed_at": _iso(), "updated_at": _iso()}})
    except Exception as e:  # orchestrator-level failure: never fabricate a result
        log.exception("job %s failed", job_id)
        jobs.update_one({"id": job_id}, {"$set": {"state": "FAILED", "result_status": "FAILED", "completed_at": _iso(),
                                                  "result": {"status": "FAILED", "diagnostics": [type(e).__name__]}}})


def _claim():
    return _sync.jobs.find_one_and_update(
        {"state": "QUEUED", "cancel_requested": {"$ne": True}},
        {"$set": {"state": "RUNNING", "worker_id": WORKER_ID, "started_at": _iso(),
                  "lease_until": _iso(_now() + timedelta(seconds=LEASE_S))}, "$inc": {"attempt": 1}},
        sort=[("queued_at", 1)], return_document=ReturnDocument.AFTER, projection={"id": 1})


def _recover():
    now = _iso()
    for j in _sync.jobs.find({"state": {"$in": ["RUNNING", "VERIFYING"]}, "lease_until": {"$lt": now}}, {"id": 1, "attempt": 1}):
        if j.get("attempt", 0) >= MAX_ATTEMPTS:
            _sync.jobs.update_one({"id": j["id"], "lease_until": {"$lt": now}},
                                  {"$set": {"state": "FAILED", "result_status": "FAILED", "completed_at": now,
                                            "result": {"status": "FAILED", "diagnostics": ["worker lost; retry budget exhausted"]}}})
        else:
            _sync.jobs.update_one({"id": j["id"], "lease_until": {"$lt": now}},
                                  {"$set": {"state": "QUEUED", "queued_at": now},
                                   "$push": {"events": {"stage": "RECOVERED", "message": "Lease expired; job re-queued", "at": now}}})
    cutoff = _iso(_now() - timedelta(hours=24))
    _sync.jobs.update_many({"state": "QUEUED", "queued_at": {"$lt": cutoff}},
                           {"$set": {"state": "EXPIRED", "result_status": "UNKNOWN", "completed_at": now}})


async def _run_one(job_id):
    worker_state["running"] += 1
    try:
        await asyncio.to_thread(_execute, job_id)
    finally:
        worker_state["running"] -= 1
        worker_state["processed"] += 1


async def worker_loop():
    worker_state["started_at"] = _iso()
    tick = 0
    while True:
        try:
            worker_state["last_tick"] = _iso()
            if tick % 10 == 0:
                await asyncio.to_thread(_recover)
            while worker_state["running"] < MAX_CONCURRENT:
                job = await asyncio.to_thread(_claim)
                if not job:
                    break
                asyncio.create_task(_run_one(job["id"]))
        except Exception:
            log.exception("worker tick failed")
        tick += 1
        await asyncio.sleep(1)
