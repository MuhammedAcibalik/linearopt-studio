"""Token-fenced durable workers with supervised credential-free solver sessions."""
import asyncio
import logging
import os
import signal
import socket
import time
from uuid import uuid4

from pymongo.errors import PyMongoError

from execution_process import EXECUTION_GRACE_S, Execution, arm_subreaper
from job_store import JobStore
from optimization.solver_process import TIMED_RESEARCH_MODES, exact_research_mode
from worker_resources import ResourcePool, capacity, execution_budget
import containment
import local_runtime
import telemetry

log = logging.getLogger("linearopt.worker")
WORKER_ID = f"{socket.gethostname()}-{os.getpid()}-{uuid4().hex[:12]}"
LEASE_S = 30
MAX_ATTEMPTS = 2


def _job_slots():
    cap = capacity()
    # CPU task ceiling only; the live shared memory/CPU reservation gates every launch.
    return min(32, max(1, cap.cpu_units // 1000))


MAX_CONCURRENT = 32
worker_state = {"running": 0, "started_at": None, "last_tick": None, "processed": 0, "slots": _job_slots()}


class Worker:
    def __init__(self, database, worker_id=None, lease_ms=30000, execution_factory=Execution, poll_s=0.1, sample_interval=None):
        self.store = JobStore(database, lease_ms=lease_ms, max_attempts=MAX_ATTEMPTS)
        self.pool = ResourcePool(database)
        self.worker_id = worker_id or WORKER_ID
        self.execution_factory = execution_factory
        self.poll_s = poll_s
        self.sample_interval = min(poll_s, 0.1) if sample_interval is None else sample_interval
        self.tasks = set()
        self.active = {}
        self.pending_resources = set()
        self.hard_required = containment.required(worker=True)
        self.isolation_verified = self.hard_required and containment.probe()
        self._needs_recovery = True
        self.metrics = {"running": 0, "processed": 0, "claim_success": 0, "claim_conflict": 0,
                        "lease_renewal_failure": 0, "recovered": 0, "retry_exhausted": 0,
                        "orphan_processes": 0, "peak_execution_rss_bytes": 0, "peak_cgroup_memory_bytes": 0}

    async def io(self, fn, *args, **kwargs):
        return await asyncio.to_thread(fn, *args, **kwargs)

    def isolation_ready(self):
        try:
            if containment.required(worker=True) != self.hard_required:
                return False
            return not self.hard_required or (self.isolation_verified and containment.status()["available"])
        except containment.IsolationUnavailable:
            return False

    async def supervise(self, claim, budget, stop=None):
        from worker_resources import process_info
        supervision_started = time.monotonic()
        trace = {"worker_start": supervision_started} if exact_research_mode() in TIMED_RESEARCH_MODES else None
        execution = None
        outcome = None
        published_result = False
        failure = None
        metrics = {}
        shutting_down = False
        cancelled = False
        observed = None
        cgroup_peak = None
        sample_task = None
        key = claim["execution_id"]
        try:
            if not await self.io(self.store.heartbeat, claim):
                failure = "ownership_lost"
            else:
                options = {"watchdog_s": min(10.0, self.store.lease_ms / 2000)}
                if not await self.io(self.isolation_ready):
                    raise containment.IsolationUnavailable("isolation_preflight_failed")
                if self.hard_required:
                    options["on_domain_ready"] = lambda identity: self.pool.bind_containment(key, identity)
                starting = asyncio.create_task(self.io(self.execution_factory, claim, **options))
                try:
                    execution = await asyncio.shield(starting)
                except asyncio.CancelledError:
                    execution = await starting
                    raise
                identity = getattr(execution, "containment_identity", None)
                if self.hard_required and not identity:
                    raise containment.IsolationUnavailable("missing_execution_domain")
                registered = await self.io(self.pool.register, key, execution.process.pid, identity) if identity else \
                             await self.io(self.pool.register, key, execution.process.pid)
                if not registered:
                    failure = "resource_registration_lost"
                origin = time.monotonic()
                if trace is not None:
                    origin = getattr(execution, "started", origin)
                    trace["worker_deadline"] = origin + claim["time_limit_s"] + EXECUTION_GRACE_S
                deadline = origin + claim["time_limit_s"] + EXECUTION_GRACE_S
                heartbeat_interval = min(0.25, self.store.lease_ms / 4000)
                watchdog_s = options["watchdog_s"]
                heartbeat_at = 0.0
                last_heartbeat_ok = time.monotonic()
                next_sample_at = 0.0

                async def sample_once():
                    return await self.io(execution.sample), await self.io(capacity)

                async def renew_heartbeat(pulse=True):
                    nonlocal heartbeat_at, last_heartbeat_ok, failure
                    hb_started = time.monotonic()
                    if not await self.io(self.store.heartbeat, claim):
                        if isinstance(execution, Execution):
                            if trace is not None:
                                trace["cancel_request"] = time.monotonic()
                            execution.request_cancel()
                        failure = "ownership_lost"
                        return False
                    hb_done = time.monotonic()
                    last_heartbeat_ok = hb_started
                    heartbeat_at = hb_done + heartbeat_interval
                    if pulse:
                        execution.pulse()
                    return True

                async def drain_events():
                    nonlocal failure
                    for event in execution.events():
                        if time.monotonic() >= heartbeat_at and not await renew_heartbeat():
                            return False
                        if not await self.io(self.store.event, claim, event):
                            failure = "ownership_lost"
                            return False
                    return True

                while failure is None:
                    if stop is not None and stop.is_set():
                        failure = "worker_shutdown"
                        shutting_down = True
                        break
                    now = time.monotonic()
                    if now >= heartbeat_at and not await renew_heartbeat():
                        break
                    if sample_task is not None and sample_task.done():
                        rss, cap = sample_task.result()
                        sample_task = None
                        next_sample_at = time.monotonic() + self.sample_interval
                        if getattr(execution, "oom", False):
                            failure = "execution_oom"
                            telemetry.increment("oom")
                            break
                        if cap.current_bytes:
                            cgroup_peak = max(cgroup_peak or 0, cap.current_bytes)
                        self.metrics["peak_cgroup_memory_bytes"] = max(self.metrics["peak_cgroup_memory_bytes"], cap.current_bytes)
                        if rss > budget["memory_bytes"]:
                            failure = "execution_memory_budget_exceeded"
                            break
                        if cap.current_bytes and cap.current_bytes > cap.memory_bytes - 128 * 1024 * 1024:
                            failure = "cgroup_memory_pressure"
                            telemetry.increment("memory_pressure")
                            break
                    if sample_task is None and time.monotonic() >= next_sample_at:
                        sample_task = asyncio.create_task(sample_once())
                    if not await drain_events():
                        break
                    now = time.monotonic()
                    if now >= heartbeat_at:
                        if not await renew_heartbeat():
                            break
                    elif now < last_heartbeat_ok + (self.store.lease_ms / 1000.0) - watchdog_s:
                        # Keep child watchdog fed while the last confirmed lease is safely ahead of expiry.
                        execution.pulse()
                    if now > deadline:
                        failure = "execution_timeout"
                        telemetry.increment("execution_timeout")
                        break
                    if execution.process.poll() is not None:
                        if trace is not None:
                            trace["observed_exit"] = time.monotonic()
                        # Drain the final verification event before terminal publication.
                        if await drain_events() and failure is None:
                            if execution.process.returncode:
                                if execution.domain is not None:
                                    if sample_task is not None:
                                        await asyncio.gather(sample_task, return_exceptions=True)
                                        sample_task = None
                                    await self.io(execution.sample)
                                if getattr(execution, "oom", False):
                                    failure = "execution_oom"
                                    telemetry.increment("oom")
                                elif await renew_heartbeat(pulse=False):
                                    failure = "execution_process_exit"
                                    telemetry.increment("worker_crash")
                            else:
                                outcome = await self.io(execution.result)
                                read_finished = time.monotonic_ns()
                                if not outcome:
                                    failure = "execution_result_missing"
                        break
                    await asyncio.sleep(min(self.poll_s, 0.1))
        except asyncio.CancelledError:
            failure = "worker_shutdown"
            shutting_down = True
        except PyMongoError:
            self.metrics["lease_renewal_failure"] += 1
            failure = "database_unavailable"
        except containment.IsolationUnavailable:
            failure = "hard_isolation_unavailable"
        except Exception as exc:
            failure = "execution_supervision_error"
            telemetry.safe_event("execution_supervision_error", error_type="unexpected")
        finally:
            if sample_task is not None:
                sampled, = await asyncio.gather(sample_task, return_exceptions=True)
                if self.hard_required and isinstance(sampled, BaseException):
                    failure = failure or "hard_isolation_unavailable"
            if execution:
                if trace is not None:
                    trace["cleanup_start"] = time.monotonic()
                metrics = await self.io(execution.stop)
                if self.hard_required:
                    if metrics.get("hard_memory_enforced") is not True:
                        failure = "hard_isolation_unavailable"
                    elif metrics.get("oom_kills", 0) and not failure:
                        failure = "execution_oom"
                        telemetry.increment("oom")
                if trace is not None:
                    trace.update(cleanup_end=time.monotonic(), reason=failure or "exited")
                    metrics["runtime_021r"] = trace
                metrics["worker_rss_bytes"] = ((await self.io(process_info, os.getpid())) or {}).get("rss")
                metrics["cgroup_memory_peak_bytes"] = cgroup_peak
                self.metrics["orphan_processes"] += metrics["orphans_remaining"]
                for scope in ("execution", "hub", "solver_children"):
                    peak = metrics.get(f"{scope}_peak_rss_bytes")
                    if peak is not None:
                        field = f"peak_{scope}_rss_bytes"
                        self.metrics[field] = max(self.metrics.get(field, 0), peak)
            metrics["queue_s"] = max(0, claim.get("queue_wait_ms", 0)) / 1000
            if "worker_acquisition_s" in claim:
                metrics["worker_acquisition_s"] = claim["worker_acquisition_s"]
            if outcome is not None:
                output_started = outcome.get("output_started_ns")
                if type(output_started) is int and 0 <= output_started <= read_finished:
                    metrics["result_transfer_s"] = (read_finished - output_started) / 1e9
            self.pending_resources.add(key)
            try:
                if metrics.get("orphans_remaining", 0) == 0:
                    if await self.io(self.pool.release, key):
                        self.pending_resources.discard(key)
                        metrics["reservation_memory_bytes"] = budget["memory_bytes"]
                        metrics["reservation_observed_ms"] = round((time.monotonic() - supervision_started) * 1000)
                if metrics.get("orphans_remaining", 0):
                    failure = "orphan_cleanup_incomplete"
                elif self.hard_required and key in self.pending_resources:
                    failure = "resource_release_unconfirmed"
                if claim.get("managed_attempt") and key in self.pending_resources:
                    raise RuntimeError("Managed cleanup has not been verified")
                cancelled = await self.io(self.store.acknowledge_cancel, claim, metrics)
                if not cancelled:
                    if failure:
                        await self.io(self.store.fail, claim, failure,
                                      retryable=failure in {"execution_process_exit", "execution_result_missing", "worker_shutdown", "database_unavailable"},
                                      metrics=metrics)
                    elif outcome and outcome.get("infrastructure_error"):
                        kind = outcome["infrastructure_error"]
                        code = "execution_memory_exhausted" if kind == "MemoryError" else "execution_result_too_large" if kind == "ResultTooLarge" else "execution_child_error"
                        await self.io(self.store.fail, claim, code, metrics=metrics)
                    elif outcome and outcome.get("result", {}).get("status") in {
                            "GLOBAL_OPTIMAL", "FEASIBLE_NOT_PROVEN", "PROVEN_INFEASIBLE", "UNKNOWN", "FAILED", "CANCELLED"}:
                        persist_started = time.monotonic()
                        if trace is not None:
                            trace["publication_start"] = persist_started
                        published_result = await self.io(self.store.finish, claim, outcome["result"], metrics)
                        if trace is not None:
                            trace["publication_end"] = time.monotonic()
                        if published_result:
                            telemetry.safe_event("job_result_persisted", duration_ms=round((time.monotonic() - persist_started) * 1000))
                        if not published_result:
                            # A cancellation can win after our first acknowledgement check.
                            if await self.io(self.store.acknowledge_cancel, claim, metrics):
                                cancelled = True
                    else:
                        await self.io(self.store.fail, claim, "execution_result_invalid", metrics=metrics)
                    # Cancellation may also win concurrently with a failure/retry write.
                    if not cancelled and await self.io(self.store.acknowledge_cancel, claim, metrics):
                        cancelled = True
                observed = await self.io(self.store.jobs.find_one,
                    {"org_id":claim["org_id"],"id":claim["id"],"execution_id":claim["execution_id"],
                     "state":{"$in":["COMPLETED","FAILED","CANCELLED"]}}, {"result_status":1})
                if observed:
                    result = (outcome or {}).get("result", {})
                    first_plan = ((result.get("timings") or {}).get("first_feasible_s")
                                  if published_result and (result.get("verification") or {}).get("valid") is True else None)
                    telemetry.completion(observed.get('result_status','UNKNOWN'),
                        time.monotonic()-supervision_started+claim.get('age_ms_at_claim',0)/1000,
                        claim.get('queue_wait_ms',0)/1000, first_plan)
                if failure=='ownership_lost' and not cancelled:
                    telemetry.increment('lease_lost')
                    self.metrics["lease_renewal_failure"] += 1
            except PyMongoError:
                # Never invent a terminal state after an unknown write outcome.
                # Server-clock lease recovery and the durable admission sweeper repair it.
                self.metrics["lease_renewal_failure"] += 1
            finally:
                if trace is not None:
                    self.last_research_timing = {**trace, "published": bool(published_result),
                                                 "cancelled": cancelled, "end": time.monotonic()}
                self.active.pop(key, None)
                self.metrics["running"] -= 1
                self.metrics["processed"] += 1
                worker_state.update(self.metrics)
        if shutting_down:
            raise asyncio.CancelledError
        return observed.get("result_status") if observed else None

    async def run_attempt(self, token, stop=None):
        """Consume a single dispatch intent and reuse normal solver supervision."""
        from managed_jobs import consume_attempt
        if not await self.io(self.isolation_ready):
            return 2
        arm_subreaper()
        acquiring = time.monotonic()
        claim = await self.io(consume_attempt, self.store, token)
        if not claim:
            return 3
        claim["worker_acquisition_s"] = round(time.monotonic() - acquiring, 6)
        if stop is not None and stop.is_set():
            await self.io(self.store.fail, claim, "worker_shutdown", retryable=True)
            return 143
        try:
            budget = execution_budget(claim)
        except (KeyError, TypeError, ValueError):
            await self.io(self.store.fail, claim, "invalid_execution_snapshot")
            return 1
        if not await self.io(self.pool.reserve, token, budget):
            await self.io(self.store.fail, claim, "resource_admission_unavailable", retryable=True)
            return 1
        self.metrics["running"] += 1
        status = await self.supervise(claim, budget, stop)
        return 0 if status in {"GLOBAL_OPTIMAL", "FEASIBLE_NOT_PROVEN", "PROVEN_INFEASIBLE", "UNKNOWN", "CANCELLED"} else 1

    async def tick(self):
        from worker_resources import terminate_execution
        for key in list(self.pending_resources):
            if key in self.active:
                continue  # supervise() still owns this release until its finally block exits.
            await self.io(terminate_execution, key)
            if await self.io(self.pool.release, key):
                self.pending_resources.discard(key)
        if await self.io(self.pool.reap):
            self._needs_recovery = True
        slots = min(MAX_CONCURRENT, await self.io(_job_slots))
        worker_state["slots"] = slots
        for candidate in await self.io(self.store.candidates):
            if len(self.tasks) >= slots:
                break
            if not await self.io(self.isolation_ready):
                claim = await self.io(self.store.claim, candidate, self.worker_id)
                if claim:
                    await self.io(self.store.fail, claim, "hard_isolation_unavailable")
                continue
            cap = await self.io(capacity)
            try:
                budget = execution_budget(candidate)
            except (KeyError, TypeError, ValueError):
                claim = await self.io(self.store.claim, candidate, self.worker_id)
                if claim:
                    await self.io(self.store.fail, claim, "invalid_execution_snapshot")
                continue
            from worker_resources import BASELINE_MB, MIB
            if budget["memory_bytes"] > max(0, cap.memory_bytes - BASELINE_MB * MIB):
                # Another resource domain may be able to run it; never fail a cluster
                # job solely because this API/worker instance has a smaller cgroup.
                self.metrics["capacity_deferred"] = self.metrics.get("capacity_deferred", 0) + 1
                continue
            key = str(uuid4())
            self.pending_resources.add(key)
            if not await self.io(self.pool.reserve, key, budget, cap):
                self.pending_resources.discard(key)
                self.metrics["capacity_deferred"] = self.metrics.get("capacity_deferred", 0) + 1
                totals = await self.io(self.pool.summary)
                if totals["reserved_memory_bytes"] or totals["reserved_cpu_units"]:
                    break  # Drain active jobs for this fair-queue head; avoid small-job backfill starvation.
                continue
            acquiring = time.monotonic()
            claim = await self.io(self.store.claim, candidate, self.worker_id, key)
            if not claim:
                self.metrics["claim_conflict"] += 1
                if await self.io(self.pool.release, key):
                    self.pending_resources.discard(key)
                continue
            self.pending_resources.discard(key)
            claim["worker_acquisition_s"] = round(time.monotonic() - acquiring, 6)
            self.metrics["claim_success"] += 1
            self.metrics["running"] += 1
            self.active[key] = {"job_id": claim["id"], "org_id": claim["org_id"], "generation": claim["execution_generation"]}
            task = asyncio.create_task(self.supervise(claim, budget))
            self.tasks.add(task)
            task.add_done_callback(self._task_done)

    def _task_done(self, task):
        self.tasks.discard(task)
        if not task.cancelled() and task.exception():
            log.warning("execution_supervisor_failed type=%s", type(task.exception()).__name__)

    async def run(self):
        arm_subreaper()
        tick = 0
        worker_state["started_at"] = time.time()
        self._needs_recovery = True
        try:
            await self.io(self.store.reconcile)
            while True:
                try:
                    if tick % 10 == 0 or self._needs_recovery:
                        await self.io(self.store.reconcile)
                        recovered = await self.io(self.store.recover)
                        self._needs_recovery = False
                        telemetry.increment("worker_recovered", recovered["recovered"])
                        self.metrics["recovered"] += recovered["recovered"]
                        self.metrics["retry_exhausted"] += recovered["retry_exhausted"]
                    await self.tick()
                    if tick % 10 == 0:
                        await self.io(self.telemetry_sync)
                except PyMongoError as exc:
                    self._needs_recovery = True
                    telemetry.increment("database_failure")
                    telemetry.safe_event("worker_database_unavailable", error_type="database")
                except Exception as exc:
                    telemetry.safe_event("worker_tick_failed", error_type="unexpected")
                tick += 1
                await asyncio.sleep(0.25)
        finally:
            for task in list(self.tasks):
                task.cancel()
            await asyncio.gather(*self.tasks, return_exceptions=True)
            for key in list(self.pending_resources):
                try:
                    await self.io(self.pool.release, key)
                except PyMongoError:
                    pass
            try:
                await self.io(self.telemetry_sync)
            except PyMongoError:
                pass

    def telemetry_sync(self):
        from job_store import literal
        from worker_resources import process_info
        queue = list(self.store.jobs.aggregate([
            {"$match": {"state": "QUEUED"}},
            {"$group": {"_id": None, "depth": {"$sum": 1}, "oldest": {"$min": "$queued_at_server"}}},
            {"$project": {"depth": 1, "oldest": 1, "age_s": {"$dateDiff": {
                "startDate": "$oldest", "endDate": "$$NOW", "unit": "second"}}}}]))
        queued = queue[0] if queue else {"depth": 0, "oldest": None, "age_s": 0}
        proc = process_info(os.getpid()) or {}
        record = {"id": self.worker_id, **self.metrics, "queue_depth": queued["depth"],
                  "oldest_queued_at": queued["oldest"], "oldest_queued_age_s": queued["age_s"],
                  "resource_domain": self.pool.identifier, "worker_rss_bytes": proc.get("rss", 0),
                  "active_executions": list(self.active.values())}
        record["hard_isolation_available"] = self.hard_required and self.isolation_ready()
        if local_runtime.BUILD:
            record["local_build"] = local_runtime.BUILD
        record["operational_signals"] = telemetry.worker_signals()
        from worker_resources import pressure
        record["resource_pressure"] = pressure()
        self.store.db.worker_telemetry.update_one({"id": self.worker_id},
            [{"$set": {**{k: literal(v) for k, v in record.items()}, "last_seen": "$$NOW"}}], upsert=True)
        worker_state.update(self.metrics, queue_depth=queued["depth"], oldest_queued_age_s=queued["age_s"])


async def worker_loop():
    from core import sync_db
    while True:
        try:
            worker = await asyncio.to_thread(Worker, sync_db)
            if not worker.hard_required or not await worker.io(worker.isolation_ready):
                raise RuntimeError("Hard isolation kernel self-test failed; worker startup blocked")
            await worker.run()
        except PyMongoError as exc:
            log.warning("worker_initialization_unavailable type=%s", type(exc).__name__)
            await asyncio.sleep(1)


async def main():
    from managed_config import validate_managed_config
    validate_managed_config("worker")
    if not await asyncio.to_thread(containment.service_ready):
        raise RuntimeError("Hard job isolation is unavailable; worker startup blocked")
    from server import ensure_indexes, ensure_worker_storage, ensure_restore_ready
    from core import close_database
    try:
        await ensure_restore_ready()
        await ensure_indexes()
        await ensure_worker_storage()
        loop = asyncio.get_running_loop()
        task = asyncio.current_task()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, task.cancel)
        await worker_loop()
    finally:
        await close_database()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except asyncio.CancelledError:
        pass
