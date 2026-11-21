"""Offline Cloud Run contract over real loopback HTTP, with real Mongo fences."""
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from socket import SHUT_RDWR
from threading import Thread
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from requests.adapters import HTTPAdapter

from managed_jobs import CloudRunJobs, ManagedDispatch, ProviderUnavailable, consume_attempt, terminal_execution
from test_authorization import api, mongo_store  # pytest fixtures
from test_managed_jobs import document, prepare, reserved
from test_worker_reliability import store


SPEC = json.loads((Path(__file__).parent / "fixtures/cloud_run_jobs_v2.json").read_text())
PARENT = SPEC["parent"]
OPERATION = SPEC["operation"]["name"]
EXECUTION = SPEC["execution"]["name"]
METADATA = "/computeMetadata/v1/instance/service-accounts/default/token"


class Loopback(HTTPAdapter):
    def __init__(self, origin):
        super().__init__(max_retries=0)
        self.origin = origin

    def send(self, request, **kwargs):
        target = urlsplit(request.url)
        assert (target.scheme, target.netloc) in (
            ("https", "run.googleapis.com"), ("http", "metadata.google.internal"))
        request.url = self.origin + target.path + ("?" + target.query if target.query else "")
        return super().send(request, **kwargs)


@pytest.fixture
def wire():
    state = {"calls": [], "lost_ack": False, "inventory_status": 200, "get_status": 200,
             "inventory": None, "operation": SPEC["operation"], "execution": deepcopy(SPEC["execution"])}

    class Server(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.reply()

        def do_POST(self):
            self.reply()

        def reply(self):
            target = urlsplit(self.path)
            path, query = target.path, parse_qs(target.query)
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length)) if length else None
            if path == METADATA:
                if self.headers.get("Metadata-Flavor") == "Google":
                    return self.json(200, {"access_token": "loopback-only"}, metadata=True)
                return self.json(403, {})
            if self.headers.get("Authorization") != "Bearer loopback-only":
                return self.json(401, {})
            state["calls"].append((self.command, path, query, body))
            if path == f"/v2/{PARENT}:run":
                state["execution"]["template"]["containers"][0]["args"] = body["overrides"]["containerOverrides"][0]["args"]
                if state["lost_ack"]:
                    self.connection.shutdown(SHUT_RDWR)
                    self.close_connection = True
                    return
                return self.json(200, SPEC["operation"])
            if path == f"/v2/{OPERATION}":
                return self.json(200, state["operation"])
            if path == f"/v2/{PARENT}/executions":
                if state["inventory"] is not None:
                    return self.json(state["inventory_status"], state["inventory"])
                if query.get("pageToken") == ["next"]:
                    return self.json(state["inventory_status"], {"executions": [state["execution"]]})
                return self.json(state["inventory_status"], {"executions": [], "nextPageToken": "next"})
            if path == f"/v2/{EXECUTION}":
                return self.json(state["get_status"], state["execution"])
            if path == f"/v2/{EXECUTION}:cancel":
                return self.json(200 if body == {"etag": state["execution"]["etag"]} else 409, SPEC["operation"])
            return self.json(404, {})

        def json(self, status, data, metadata=False):
            payload = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            if metadata:
                self.send_header("Metadata-Flavor", "Google")
            self.end_headers()
            self.wfile.write(payload)

    with ThreadingHTTPServer(("127.0.0.1", 0), Server) as listener:
        thread = Thread(target=listener.serve_forever, daemon=True)
        thread.start()
        provider = CloudRunJobs(PARENT)
        provider.session.adapters.clear()
        adapter = Loopback(f"http://127.0.0.1:{listener.server_port}")
        provider.session.mount("https://run.googleapis.com/", adapter)
        provider.session.mount("http://metadata.google.internal/", adapter)
        try:
            yield provider, state
        finally:
            provider.session.close()
            listener.shutdown()
            thread.join()


def complete(item):
    item.update(completionTime="2026-11-21T10:00:03.123456789Z", runningCount=0, failedCount=1)


def test_interrupted_launch_and_long_outage_then_terminal(store, api, wire):
    provider, state = wire
    state["lost_ack"] = True
    dispatch, job, token = prepare(store, api, provider)
    assert dispatch.reconcile() == "unavailable"
    assert state["calls"][0] == ("POST", f"/v2/{PARENT}:run", {}, {"overrides": {
        "taskCount": 1, "timeout": "125s", "containerOverrides": [{"name": "solver", "args": [token]}]}})
    state["inventory_status"] = 503
    for _ in range(3):
        assert ManagedDispatch(api.db, provider).reconcile() == "unavailable"
        assert reserved(store, job)
    store.jobs.update_one({"id": job["id"]}, [{"$set": {
        "managed_attempt.start_until": {"$dateSubtract": {"startDate": "$$NOW", "unit": "second", "amount": 1}},
        "lease_until": {"$dateSubtract": {"startDate": "$$NOW", "unit": "second", "amount": 1}},
    }}])
    assert consume_attempt(store, token) is None and store.recover()["recovered"] == 0
    state["inventory_status"] = 200
    complete(state["execution"])  # Finished before acknowledgement or binding.
    assert ManagedDispatch(api.db, provider).reconcile() == "resolved"
    assert {"pageSize": ["100"], "pageToken": ["next"], "showDeleted": ["true"]} in [c[2] for c in state["calls"]]
    receipt = document(store, job)["managed_receipt"]
    assert receipt["execution_uid"] == state["execution"]["uid"] and receipt["generation"] == 1
    assert document(store, job)["state"] == "QUEUED"
    assert sum(path.endswith(":run") for _, path, *_ in state["calls"]) == 1


def test_bound_uid_disappearance_out_of_order_and_repeated_cancel(store, api, wire):
    provider, state = wire
    dispatch, job, token = prepare(store, api, provider)
    assert dispatch.reconcile() == "pending"
    state["operation"] = {**SPEC["operation"], "metadata": deepcopy(state["execution"])}
    old = document(store, job)
    assert dispatch.reconcile() == "pending"
    assert ("GET", f"/v2/{OPERATION}", {}, None) in state["calls"]
    original = deepcopy(state["execution"])
    state["get_status"] = 404
    assert dispatch.reconcile() == "unavailable"
    state["get_status"] = 200
    state["execution"]["uid"] = str(uuid4())
    complete(state["execution"])
    assert dispatch.reconcile() == "unavailable" and reserved(store, job)
    state["execution"] = original
    for _ in range(2):
        store.cancel(job["org_id"], job["id"])
        assert dispatch.reconcile() == "pending"
    cancels = [c for c in state["calls"] if c[1].endswith(":cancel")]
    assert len(cancels) == 2 and all(c[3] == {"etag": "synthetic-version"} for c in cancels)
    complete(state["execution"])
    assert dispatch.reconcile() == "resolved" and not reserved(store, job)
    state["execution"] = original
    dispatch.advance(old)  # Late response must not affect the newer Mongo state.
    assert document(store, job)["state"] == "CANCELLED"
    assert len([c for c in state["calls"] if c[1].endswith(":cancel")]) == 2


def test_inventory_deduplicates_and_fails_closed_on_incomplete_scan(wire):
    provider, state = wire
    token = str(uuid4())
    item = state["execution"]
    item["template"]["containers"][0]["args"] = [token]
    state["inventory"] = {"executions": [item, item]}
    assert provider.find(token) == [item]
    state["inventory"]["executions"].append({**item, "uid": str(uuid4())})
    assert len(provider.find(token)) == 2
    state["inventory"]["nextPageToken"] = "loop"
    with pytest.raises(ProviderUnavailable, match="window exceeded"):
        provider.find(token)


@pytest.mark.parametrize("bad", [
    {"succeededCount": 1}, {"runningCount": 1}, {"failedCount": True},
    {"taskCount": True}, {"reconciling": True}, {"failedCount": "1"}, {"retriedCount": 1},
    {"completionTime": "2026-02-31T00:00:00Z"},
])
def test_terminal_requires_unambiguous_one_task_evidence(bad):
    item = deepcopy(SPEC["execution"])
    complete(item)
    assert terminal_execution(item)
    assert not terminal_execution({**item, **bad})
