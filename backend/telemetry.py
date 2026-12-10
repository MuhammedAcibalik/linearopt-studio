"""Bounded operational signals. Never accept tenant/job IDs, bodies or exceptions."""
from collections import Counter
import json
import logging
import math
import threading
import time

EVENTS = frozenset({"auth_missing", "auth_invalid", "identity_provider_unavailable", "quota_conflict", "rate_limited",
    "worker_crash", "worker_recovered", "lease_lost", "fence_rejected", "memory_pressure", "oom", "execution_timeout",
    "audit_failure", "retention_failure", "project_recovery_failure", "material_recovery_failure", "database_failure", "organization_recovery_failure"})
HTTP_BUCKETS = (.005, .01, .025, .05, .1, .25, .5, 1, 2.5, 5, 10, 30, float("inf"))
JOB_BUCKETS = (1, 2, 5, 10, 30, 60, 120, 300, 900, 3600, 7200, float("inf"))
FIRST_PLAN_BUCKETS = (.025, .05, .1, .25, .5, 1, 2, 5, 10, 30, 60, 300, 3600, float("inf"))
WORKER_HISTOGRAMS = {"job": JOB_BUCKETS, "queue": JOB_BUCKETS, "first_plan": FIRST_PLAN_BUCKETS}
STATUSES = frozenset({"GLOBAL_OPTIMAL", "FEASIBLE_NOT_PROVEN", "PROVEN_INFEASIBLE", "UNKNOWN", "FAILED", "CANCELLED"})
_lock = threading.Lock()
_events, _http, _requests, _jobs = Counter(), Counter(), Counter(), Counter()
_job_latencies, _queue, _first_plan = Counter(), Counter(), Counter()
_sums, _exports = Counter(), Counter()
_routes = frozenset()
LOG_EVENTS = frozenset({'http_failure','database_unavailable','internal_failure','execution_supervision_error',
    'worker_database_unavailable','worker_tick_failed','project_recovery_pending','material_history_recovery_pending',
    'organization_recovery_pending','job_result_persisted'})
EXPORT_TYPES = {
    b"text/csv": "csv", b"application/pdf": "pdf",
    b"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
}


class ExportBodyAccounting:
    """Count export bytes handed to ASGI, independently of prepared payload size."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if (scope["type"] != "http" or scope["method"] != "GET" or not path.startswith("/api/jobs/")
                or not path.endswith(("/cutting-list.csv", "/cutting-report.pdf", "/cutting-report.xlsx"))):
            await self.app(scope, receive, send)
            return
        format_, count, complete = None, 0, False

        async def observed(message):
            nonlocal format_, count, complete
            await send(message)
            if message["type"] == "http.response.start" and message["status"] == 200:
                content_type = dict(message["headers"]).get(b"content-type", b"").split(b";", 1)[0]
                format_ = EXPORT_TYPES.get(content_type)
            elif message["type"] == "http.response.body" and format_:
                count += len(message.get("body", b""))
                complete = not message.get("more_body", False)

        try:
            await self.app(scope, receive, observed)
        finally:
            if format_:
                with _lock:
                    _exports[format_, "complete" if complete else "incomplete"] += count


def register_routes(routes):
    global _routes
    _routes = frozenset(routes)


def increment(event, amount=1):
    if event not in EVENTS or type(amount) is not int or amount < 0:
        raise ValueError("unknown operational signal")
    with _lock:
        _events[event] += amount


def request(route, method, status, seconds):
    # Route is a registered template, never request.url/path/query/identity.
    route = route if route in _routes else "unmatched"
    seconds = max(0, seconds) if isinstance(seconds, (float, int)) and math.isfinite(seconds) else 0
    method = method if method in {"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"} else "OTHER"
    status = str(status // 100) + "xx" if type(status) is int and 100 <= status < 600 else "5xx"
    with _lock:
        if len({key[0] for key in _requests}) >= 64 and not any(key[0] == route for key in _requests):
            route = "other"
        _requests[route, method, status] += 1
        _sums['http',route] += seconds
        for bucket in HTTP_BUCKETS:
            if seconds <= bucket:
                _http[route, bucket] += 1


def completion(status, seconds=None, queue_seconds=None, first_plan_seconds=None):
    status = status if status in STATUSES else "UNKNOWN"
    with _lock:
        _jobs[status] += 1
        if seconds is not None:
            seconds = max(0,seconds) if math.isfinite(seconds) else 0
            _sums['job','all'] += seconds
            for bucket in JOB_BUCKETS:
                if seconds <= bucket:
                    _job_latencies[bucket] += 1
        if queue_seconds is not None:
            queue_seconds = max(0,queue_seconds) if math.isfinite(queue_seconds) else 0
            _sums['queue','all'] += queue_seconds
            for bucket in JOB_BUCKETS:
                if queue_seconds <= bucket:
                    _queue[bucket] += 1
        if (type(first_plan_seconds) in (float, int) and math.isfinite(first_plan_seconds)
                and first_plan_seconds >= 0):
            _sums["first_plan", "all"] += first_plan_seconds
            for bucket in FIRST_PLAN_BUCKETS:
                if first_plan_seconds <= bucket:
                    _first_plan[bucket] += 1


def snapshot():
    with _lock:
        return {"events": dict(_events), "completions": dict(_jobs),
            "export_body": [{"format": f, "outcome": o, "bytes": n} for (f, o), n in _exports.items()],
            "sums": [{"kind":k,"route":r,"value":v} for (k,r),v in _sums.items()],
            "requests": [{"route": r, "method": m, "status": s, "count": n} for (r, m, s), n in _requests.items()],
            "request_histogram": [{"route": r, "le_seconds": str(b), "count": n} for (r, b), n in _http.items()],
            "job_histogram": [{"le_seconds": str(b), "count": n} for b, n in _job_latencies.items()],
            "queue_histogram": [{"le_seconds": str(b), "count": n} for b, n in _queue.items()],
            "first_plan_histogram": [{"le_seconds": str(b), "count": n} for b, n in _first_plan.items()]}


def prometheus(data=None, prefix="linearopt_"):
    data = snapshot() if data is None else data
    def labels(**values):
        return "{" + ",".join(k + "=" + json.dumps(str(v)) for k, v in values.items()) + "}"
    rows = []
    for metric in data.get("export_body", []):
        rows.append("linearopt_export_body_asgi_bytes_total" + labels(format=metric["format"], outcome=metric["outcome"])
                    + " " + str(metric["bytes"]))
    for event, value in data["events"].items():
        rows.append("linearopt_events_total" + labels(event=event) + " " + str(value))
    for r in data["requests"]:
        rows.append("linearopt_requests_total" + labels(route=r["route"], method=r["method"], status=r["status"]) + " " + str(r["count"]))
    for r in data["request_histogram"]:
        rows.append("linearopt_request_duration_seconds_bucket" + labels(route=r["route"], le="+Inf" if r["le_seconds"] == "inf" else r["le_seconds"]) + " " + str(r["count"]))
    for status, value in data["completions"].items():
        rows.append("linearopt_completions_total" + labels(status=status) + " " + str(value))
    for kind in WORKER_HISTOGRAMS:
        for r in data.get(kind + "_histogram", []):
            rows.append("linearopt_" + kind + "_duration_seconds_bucket" + labels(le="+Inf" if r["le_seconds"] == "inf" else r["le_seconds"]) + " " + str(r["count"]))
            if r['le_seconds']=='inf': rows.append('linearopt_'+kind+'_duration_seconds_count '+str(r['count']))
    for r in data.get('sums',[]):
        if r['kind']=='http':
            rows.append('linearopt_request_duration_seconds_sum'+labels(route=r['route'])+' '+str(r['value']))
        elif r['kind'] in WORKER_HISTOGRAMS:
            rows.append('linearopt_'+r['kind']+'_duration_seconds_sum '+str(r['value']))
    for r in data['request_histogram']:
        if r['le_seconds']=='inf':rows.append('linearopt_request_duration_seconds_count'+labels(route=r['route'])+' '+str(r['count']))
    return "\n".join(row.replace('linearopt_',prefix,1) for row in rows) + "\n"


def safe_event(event, **fields):
    # Caller supplies only declared finite categories/numeric measurements.
    allowed = {"status", "duration_ms", "method", "route", "error_type"}
    if event not in LOG_EVENTS or not set(fields) <= allowed:
        raise ValueError("private operational field rejected")
    if 'route' in fields and fields['route'] not in _routes | {'unmatched'}:
        raise ValueError('private operational route rejected')
    if 'error_type' in fields and fields['error_type'] not in {'database','unexpected'}:
        raise ValueError('private exception rejected')
    if 'method' in fields and fields['method'] not in {'GET','POST','PATCH','PUT','DELETE','HEAD','OPTIONS','OTHER'}:
        fields['method']='OTHER'
    for field in ('status','duration_ms'):
        if field in fields and (type(fields[field]) is not int or fields[field] < 0):
            raise ValueError('invalid operational measurement')
    logging.getLogger("linearopt.ops").info(json.dumps({"event": event, **fields}, separators=(",", ":")))


def worker_signals():
    data=snapshot()
    return {k:data[k] for k in ('events','completions','job_histogram','queue_histogram','first_plan_histogram','sums')}


def worker_prometheus(records):
    """Merge only bounded numeric signals; no worker/tenant/job labels survive."""
    totals={'events':Counter(),'completions':Counter(),'requests':[],'request_histogram':[],
            'job_histogram':[],'queue_histogram':[],'sums':[]}
    hist={kind: Counter() for kind in WORKER_HISTOGRAMS}
    sums=Counter()
    allowed_buckets={kind: {str(b) for b in buckets} for kind, buckets in WORKER_HISTOGRAMS.items()}
    for record in records:
        for kind,allow in (('events',EVENTS),('completions',STATUSES)):
            for key,value in record.get(kind,{}).items():
                if key in allow and isinstance(value,int) and not isinstance(value,bool) and value>=0:totals[kind][key]+=value
        for kind in hist:
            for row in record.get(kind+'_histogram',[]):
                bucket=row.get('le_seconds');value=row.get('count')
                if bucket in allowed_buckets[kind] and isinstance(value,int) and not isinstance(value,bool) and value>=0:hist[kind][bucket]+=value
        for row in record.get('sums',[]):
            value=row.get('value');kind=row.get('kind')
            if kind in hist and isinstance(value,(float,int)) and not isinstance(value,bool) and math.isfinite(value) and value>=0:sums[kind]+=value
    for kind in hist:
        totals[kind+'_histogram']=[{'le_seconds':b,'count':n} for b,n in hist[kind].items()]
        totals['sums'].append({'kind':kind,'route':'all','value':sums[kind]})
    return prometheus(totals,prefix='linearopt_worker_')
