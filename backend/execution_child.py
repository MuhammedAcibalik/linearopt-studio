"""Credential-free per-job session leader; only the supervisor can publish results."""
import json
import os
from pathlib import Path
import resource
import signal
import socket
import sys
import threading
import time

from execution_process import EXECUTION_GRACE_S, MAX_EVENT_BYTES, MAX_RESULT_BYTES, arm_parent_death
from worker_resources import HUB_MEMORY_MB


def bootstrap(payload, cancelled=None):
    arm_parent_death(payload["parent_pid"], whole_group=True)
    # A soft Hub limit leaves the unchanged solver hard limits settable in children.
    _, inherited_hard = resource.getrlimit(resource.RLIMIT_AS)
    resource.setrlimit(resource.RLIMIT_AS, (HUB_MEMORY_MB * 1024 * 1024, inherited_hard))
    channel = socket.socket(fileno=payload["socket_fd"])
    channel.settimeout(0.1)

    def watchdog():
        deadline = time.monotonic() + payload["watchdog_s"]
        while True:
            try:
                message = channel.recv(64)
                if message == b"P":
                    deadline = time.monotonic() + payload["watchdog_s"]
                elif message == b"C" and cancelled is not None:
                    cancelled.set()
            except socket.timeout:
                pass
            except OSError:
                os.killpg(os.getpgrp(), signal.SIGKILL)
            if time.monotonic() > deadline:
                os.killpg(os.getpgrp(), signal.SIGKILL)
    threading.Thread(target=watchdog, daemon=True).start()

    def event(item):
        raw = json.dumps(item).encode()
        if len(raw) > MAX_EVENT_BYTES:
            return
        try:
            channel.send(raw, socket.MSG_DONTWAIT)
        except (BlockingIOError, OSError):
            pass  # Progress is bounded and droppable; execution authority stays with the parent.

    return event


def main():
    entered = time.monotonic()
    input_path, output_path = map(Path, sys.argv[1:])
    payload = json.loads(input_path.read_text())
    cancelled = threading.Event()
    event = bootstrap(payload, cancelled)
    is_cancelled = cancelled.is_set
    from optimization import certification, hub, verifier
    deadline = payload.get("execution_created_s", entered) + payload["time_limit_s"] + EXECUTION_GRACE_S
    try:
        result = hub.run(payload["canonical"], mode=payload["mode"], requested=payload["solvers"],
                         time_limit=payload["time_limit_s"], inject=payload.get("inject_failures"),
                         on_event=event, workspace=output_path.parent, is_cancelled=is_cancelled,
                         deadline=deadline - 1.0)
        physical_started = time.monotonic()
        if result.get("plan") is not None:
            report = verifier.verify_plan(payload["canonical"], result["plan"])
            if not report["valid"]:
                raise ValueError("Final independent plan verification failed")
        replay = {}
        physical_s = time.monotonic() - physical_started
        certification.verify_live_result(payload["canonical"], result, timings=replay, deadline=deadline,
                                         reserve_s=0.65, is_cancelled=is_cancelled)
        trace = result.get("timings", {}).get("runtime_021r")
        if trace is not None:
            trace.update(execution_start=payload.get("execution_created_s", entered), child_ready=entered,
                         execution_deadline=deadline, execution_verify_start=physical_started,
                         execution_verify_end=time.monotonic())
        if "execution_created_s" in payload:
            result["timings"]["execution_child"] = {
                "startup_s": max(0, entered - payload["execution_created_s"]),
                "physical_s": physical_s + replay["physical_s"],
                "certificate_replay_s": replay["certificate_s"],
                **{name: replay[name] for name in ("interrupted_replay_s", "optional_replay_outcome") if name in replay},
            }
        outcome = {"result": result, "output_started_ns": time.monotonic_ns()}
    except certification.ValidationInterrupted as exc:
        outcome = {"infrastructure_error": str(exc)}
    except BaseException as exc:
        outcome = {"infrastructure_error": type(exc).__name__}
    raw = json.dumps(outcome).encode()
    if len(raw) > MAX_RESULT_BYTES:
        raw = b'{"infrastructure_error":"ResultTooLarge"}'
    temporary = output_path.with_suffix(".tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)
    os.replace(temporary, output_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
