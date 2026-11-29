"""Cloud Run launch/reconciliation over the existing JobStore fence."""
from datetime import datetime
import re
from uuid import UUID, uuid4

import requests
from pymongo import ReturnDocument

from job_store import ACTIVE, ISO_NOW, JobStore, TERMINAL, lease_deadline, literal, usage_settlement

PARENT = re.compile(r"projects/[a-z0-9-]{1,63}/locations/[a-z0-9-]{1,63}/jobs/[a-z0-9-]{1,63}")
EXECUTION_NAME = re.compile(r"[a-z0-9-]{1,100}")
MANAGED_OWNER = "managed-job"


def valid_attempt(value):
    try:
        token = UUID(value)
    except (AttributeError, TypeError, ValueError):
        return False
    return token.version == 4 and str(token) == value


class ProviderUnavailable(RuntimeError):
    """Transport or protocol failure. A mutating call's outcome may be unknown."""


class CloudRunJobs:
    def __init__(self, parent):
        if not PARENT.fullmatch(parent):
            raise ValueError("Invalid managed provider job")
        self.parent = parent
        self.session = requests.Session()
        self.session.trust_env = False

    def _call(self, method, path, **kwargs):
        try:
            identity = self.session.get(
                "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
                headers={"Metadata-Flavor": "Google"}, allow_redirects=False, timeout=3,
            )
            identity.raise_for_status()
            if identity.status_code != 200 or identity.headers.get("Metadata-Flavor") != "Google":
                raise ValueError("Invalid workload identity response")
            response = self.session.request(
                method, "https://run.googleapis.com/v2/" + path,
                headers={"Authorization": "Bearer " + identity.json()["access_token"]},
                allow_redirects=False, timeout=(3, 8), **kwargs,
            )
            response.raise_for_status()
            if not 200 <= response.status_code < 300:
                raise ValueError("Unexpected redirect")
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("Unexpected provider payload")
            return payload
        except (requests.RequestException, KeyError, TypeError, ValueError):
            raise ProviderUnavailable("Cloud Run operation unavailable") from None

    def launch(self, token, timeout_s):
        if not valid_attempt(token) or type(timeout_s) is not int or not 1 <= timeout_s <= 3720:
            raise ValueError("Invalid managed attempt")
        return self._call("POST", self.parent + ":run", json={"overrides": {
            "taskCount": 1, "timeout": f"{timeout_s}s",
            "containerOverrides": [{"name": "solver", "args": [token]}],
        }})

    def _execution(self, name):
        prefix = self.parent + "/executions/"
        if not isinstance(name, str) or not name.startswith(prefix) or not EXECUTION_NAME.fullmatch(name[len(prefix):]):
            raise ProviderUnavailable("Unexpected execution scope")
        return name

    def get(self, name):
        return self._call("GET", self._execution(name))

    def cancel(self, name, etag):
        self._call("POST", self._execution(name) + ":cancel", json={"etag": etag})

    def find(self, token, operation=None):
        prefix = self.parent.split("/jobs/", 1)[0] + "/operations/"
        if operation and operation.startswith(prefix) and re.fullmatch(r"[A-Za-z0-9_-]{1,160}", operation[len(prefix):]):
            try:
                acknowledgement = self._call("GET", operation)
            except ProviderUnavailable:
                acknowledgement = {}
            for field in ("response", "metadata"):
                item = acknowledgement.get(field)
                if execution_matches(item, self.parent, token):
                    return [item]
        params = {"pageSize": 100, "showDeleted": "true"}
        matches = {}
        for _ in range(5):
            page = self._call("GET", self.parent + "/executions", params=params)
            executions = page.get("executions", [])
            if not isinstance(executions, list):
                raise ProviderUnavailable("Unexpected execution inventory")
            for item in executions:
                if execution_matches(item, self.parent, token):
                    self._execution(item.get("name"))
                    matches[(item["name"], item["uid"])] = item
            if not page.get("nextPageToken"):
                return list(matches.values())
            params["pageToken"] = page["nextPageToken"]
        # Do not turn an incomplete scan into proof of uniqueness or absence.
        raise ProviderUnavailable("Execution reconciliation window exceeded")


def execution_matches(item, parent, token):
    if not isinstance(item, dict) or not isinstance(item.get("template"), dict):
        return False
    prefix = parent + "/executions/"
    name = item.get("name", "")
    containers = item["template"].get("containers")
    return (
        isinstance(name, str) and name.startswith(prefix) and EXECUTION_NAME.fullmatch(name[len(prefix):])
        and valid_attempt(item.get("uid"))
        and item.get("job", parent) == parent
        and isinstance(containers, list) and any(isinstance(c, dict) and c.get("name") == "solver"
                and c.get("args") == [token] for c in containers)
    )


def terminal_execution(item):
    completed = item.get("completionTime")
    if not isinstance(completed, str) or not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})", completed):
        return False
    try:
        datetime.fromisoformat(completed)
    except ValueError:
        return False
    counts = [item.get(field, 0) for field in ("succeededCount", "failedCount", "cancelledCount")]
    retried = item.get("retriedCount", 0)
    return (item.get("reconciling", False) is False and type(retried) is int and retried == 0
            and type(item.get("taskCount")) is int
            and item["taskCount"] == 1 and type(item.get("runningCount", 0)) is int
            and item.get("runningCount", 0) == 0 and all(type(n) is int and n in (0, 1) for n in counts)
            and sum(counts) == 1)


class ManagedDispatch:
    def __init__(self, database, provider):
        self.store = JobStore(database)
        self.jobs = self.store.jobs
        self.provider = provider

    def prepare(self, org_id, job_id):
        candidate = self.jobs.find_one({"org_id": org_id, "id": job_id, "state": "QUEUED"},
                                       {"id": 1, "org_id": 1, "execution_generation": 1, "time_limit_s": 1})
        if candidate and type(candidate.get("time_limit_s")) is int and 1 <= candidate["time_limit_s"] <= 3600:
            claim = self.store.claim(candidate, MANAGED_OWNER, str(uuid4()), managed_job=self.provider.parent)
            return claim["execution_id"] if claim else None
        return None

    def reconcile(self):
        job = self.jobs.find_one({"managed_attempt.provider_job": self.provider.parent},
            {"_id": 0, "id": 1, "org_id": 1, "execution_generation": 1, "execution_id": 1, "worker_id": 1,
             "managed_attempt": 1, "cancel_requested": 1, "time_limit_s": 1})
        if job:
            try:
                return self.advance(job)
            except ProviderUnavailable:
                return "unavailable"
        return "idle"

    def advance(self, job):
        token, intent = job["execution_id"], job["managed_attempt"]
        if not valid_attempt(token) or intent.get("provider_job") != self.provider.parent:
            raise ValueError("Invalid managed intent")
        fence = {key: job[key] for key in ("id", "org_id", "execution_generation", "execution_id", "worker_id")}
        fence["managed_attempt.provider_job"] = self.provider.parent
        if intent["phase"] == "prepared":
            if job.get("cancel_requested"):
                # A prepared-only attempt cannot have made a provider call.
                resolved = self._resolved({**fence, "managed_attempt.phase": "prepared", "cancel_requested": True})
                return "resolved" if resolved else "pending"
            sent = self.jobs.update_one({**fence, "managed_attempt.phase": "prepared",
                                        "cancel_requested": {"$ne": True}},
                [{"$set": {"managed_attempt.phase": "sending",
                           "managed_attempt.start_until": lease_deadline(900000)}}])
            if sent.modified_count:
                ack = self.provider.launch(token, job["time_limit_s"] + 120)
                # Operation is advisory. Only a matching provider execution binds the fence.
                operation = ack.get("name")
                if isinstance(operation, str) and re.fullmatch(
                        r"projects/[a-z0-9-]+/locations/[a-z0-9-]+/operations/[A-Za-z0-9_-]{1,160}", operation):
                    self.jobs.update_one({**fence, "managed_attempt.phase": "sending"},
                                         {"$set": {"managed_attempt.operation": operation}})
            return "pending"
        name = intent.get("execution")
        uid = intent.get("execution_uid")
        if not name:
            matches = self.provider.find(token, intent.get("operation"))
            if len(matches) != 1:
                # Absence and conflicting provider executions are both indeterminate.
                return "pending"
            observed = matches[0]
            if not execution_matches(observed, self.provider.parent, token):
                raise ProviderUnavailable("Provider execution identity mismatch")
            name, uid = observed["name"], observed["uid"]
        match = self.provider.get(name)
        if (not execution_matches(match, self.provider.parent, token) or match["name"] != name
                or (uid and uid != match["uid"])):
            raise ProviderUnavailable("Provider execution identity changed")
        if not intent.get("execution_uid"):
            # An older prepared deployment may have bound only the name.
            bound = self.jobs.update_one({**fence, "managed_attempt.phase": "sending",
                                          "managed_attempt.execution": intent.get("execution"),
                                          "managed_attempt.execution_uid": {"$exists": False}},
                                         {"$set": {"managed_attempt.execution": name,
                                                   "managed_attempt.execution_uid": match["uid"]}})
            if not bound.modified_count:
                return "pending"
        bound_fence = {**fence, "managed_attempt.execution": name, "managed_attempt.execution_uid": match["uid"]}
        if terminal_execution(match):
            return "resolved" if self._resolved(bound_fence, match) else "pending"
        etag = match.get("etag")
        if job.get("cancel_requested") and self.jobs.find_one({**bound_fence, "cancel_requested": True}, {"_id": 1}):
            if not isinstance(etag, str) or not etag or len(etag) > 256:
                raise ProviderUnavailable("Missing execution version for cancellation")
            self.provider.cancel(name, etag)
        return "pending"

    def _resolved(self, fence, execution=None):
        timings = {key: value for key, value in (execution or {}).items()
                   if key in {"createTime", "startTime", "completionTime"}
                   and isinstance(value, str) and re.fullmatch(r"[0-9TZ:.+-]{10,40}", value)}
        cancel = {"$eq": ["$cancel_requested", True]}
        retries = {"$lt": ["$attempt", self.store.max_attempts]}
        (usage_path, receipt), = usage_settlement(fence["execution_generation"], "provider_resolved").items()
        job = self.jobs.find_one_and_update(fence, [{"$set": {
            "managed_receipt": {"provider_job": "$managed_attempt.provider_job",
                                "execution": "$managed_attempt.execution",
                                "execution_uid": "$managed_attempt.execution_uid",
                                "timings": literal(timings),
                                "generation": "$execution_generation", "resolved_at": "$$NOW"},
            "managed_resolution": {"$cond": [{"$in": ["$state", list(ACTIVE)]},
                {"$cond": [cancel, "CANCELLED", {"$cond": [retries, "QUEUED", "FAILED"]}]}, None]},
        }}, {"$set": {
            "state": {"$ifNull": ["$managed_resolution", "$state"]},
            usage_path: {"$cond": ["$managed_resolution", receipt, "$" + usage_path]},
            "updated_at": {"$cond": ["$managed_resolution", ISO_NOW, "$updated_at"]},
            "stage": {"$cond": ["$managed_resolution", "RECOVERED", "$stage"]},
            "queued_at": {"$cond": [{"$eq": ["$managed_resolution", "QUEUED"]}, ISO_NOW, "$queued_at"]},
            "queued_at_server": {"$cond": [{"$eq": ["$managed_resolution", "QUEUED"]}, "$$NOW", "$queued_at_server"]},
            "completed_at": {"$cond": [{"$in": ["$managed_resolution", ["FAILED", "CANCELLED"]]}, ISO_NOW, "$completed_at"]},
            "result_status": {"$cond": [{"$in": ["$managed_resolution", ["FAILED", "CANCELLED"]]},
                                         "$managed_resolution", "$result_status"]},
            "failure_code": {"$cond": [{"$eq": ["$managed_resolution", "FAILED"]},
                                        "provider_retry_exhausted", "$failure_code"]},
        }}, {"$unset": ["managed_attempt", "managed_resolution", "lease_until"]}], return_document=ReturnDocument.AFTER,
            projection={"org_id": 1, "id": 1, "state": 1})
        if job and job["state"] in TERMINAL:
            self.store.release(job["org_id"], job["id"])
        return job is not None


def consume_attempt(store, token):
    if not valid_attempt(token):
        raise ValueError("Invalid managed attempt")
    return store.jobs.find_one_and_update({
        "execution_id": token, "worker_id": MANAGED_OWNER, "state": "RUNNING",
        "managed_attempt.provider_job": {"$type": "string"},
        "managed_attempt.phase": "sending", "managed_attempt.started_at": {"$exists": False},
        "cancel_requested": {"$ne": True}, "$expr": {"$gt": ["$managed_attempt.start_until", "$$NOW"]},
    }, [{"$set": {"managed_attempt.started_at": "$$NOW", "started_at": ISO_NOW,
                  "lease_until": lease_deadline(store.lease_ms), "last_heartbeat": "$$NOW"}}],
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
