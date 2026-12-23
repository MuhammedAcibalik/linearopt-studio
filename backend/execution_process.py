"""Linux execution boundary and process ownership helpers (no database credentials)."""
import ctypes
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time

from worker_resources import marked_processes, process_info, terminate_execution
import containment
from optimization.solver_process import (EXACT_RESEARCH_ENV, exact_research_mode,
                                         signal_name)

EXECUTION_GRACE_S = 12
MAX_RESULT_BYTES = 8 * 1024 * 1024
MAX_EVENT_BYTES = 4096


class MemoryExposure:
    """Integrate sampled cgroup bytes over covered monotonic intervals."""

    def __init__(self):
        self.last = None
        self.byte_ns_twice = 0
        self.observed_ns = 0

    def record(self, total, timestamp_ns):
        if self.last is not None:
            before, previous = self.last
            elapsed = timestamp_ns - previous
            if 0 < elapsed <= 2_000_000_000:
                self.byte_ns_twice += (before + total) * elapsed
                self.observed_ns += elapsed
        self.last = total, timestamp_ns

    def receipt(self):
        if self.observed_ns == 0:
            return {}
        return {"cgroup_memory_byte_ms_observed": self.byte_ns_twice // 2_000_000,
                "cgroup_memory_sampled_ms": self.observed_ns // 1_000_000}


def arm_parent_death(parent_pid, whole_group=False):
    """Kernel-enforced death notification, including death before registration."""
    if sys.platform != "linux":
        raise RuntimeError("Linux process supervision is required")
    libc = ctypes.CDLL(None, use_errno=True)
    if whole_group:
        if os.getpgrp() != os.getpid() or os.getsid(0) != os.getpid():
            raise RuntimeError("Execution requires a private process session")
        def lost_parent(signum, frame):
            os.killpg(os.getpgrp(), signal.SIGKILL)
        signal.signal(signal.SIGTERM, lost_parent)
        death_signal = signal.SIGTERM
    else:
        death_signal = signal.SIGKILL
    if libc.prctl(1, death_signal, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "Parent-death notification unavailable")
    if os.getppid() != parent_pid:
        os.killpg(os.getpgrp(), signal.SIGKILL) if whole_group else os.kill(os.getpid(), signal.SIGKILL)


def arm_subreaper():
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(36, 1, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "Child process reaping unavailable")


class Execution:
    def __init__(self, claim, watchdog_s=10.0, child_module="execution_child", on_domain_ready=None):
        self.claim = claim
        self.execution_id = claim["execution_id"]
        self.domain = None
        hard_required = containment.required(worker=on_domain_ready is not None)
        if on_domain_ready is not None and not hard_required:
            raise containment.IsolationUnavailable("isolation_policy_changed")
        if hard_required:
            containment.root()  # fail closed before creating private execution files
            from worker_resources import execution_budget, capacity, MIB
            budget = execution_budget(claim)
            try:
                hard_limit = int(os.environ.get("LINEAROPT_JOB_MEMORY_MB", str(budget["memory_bytes"] // MIB))) * MIB
            except ValueError:
                raise containment.IsolationUnavailable("invalid_execution_limits") from None
            if hard_limit > budget["memory_bytes"]:
                raise containment.IsolationUnavailable("hard_limit_exceeds_reserved_budget")
        self.temp = tempfile.TemporaryDirectory(prefix=f"linearopt-execution-{self.execution_id}-")
        self.directory = Path(self.temp.name)
        self.input_path = self.directory / "input.json"
        self.result_path = self.directory / "result.json"
        self.parent_socket, self.child_socket = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.parent_socket.setblocking(False)
        self.process = None
        self.root_pid = None
        self.root_start = None
        self.owned_pids = set()
        self.owned_identities = set()
        self.peak_parent_rss = 0
        self.peak_children_rss = 0
        self.peak_total_rss = 0
        self.rss_samples = 0
        self.memory_exposure = MemoryExposure()
        self.result_artifact_bytes = None
        self.started = time.monotonic()
        payload = {k: claim.get(k) for k in ("canonical", "mode", "solvers", "time_limit_s", "inject_failures")}
        payload.update(parent_pid=os.getpid(), watchdog_s=watchdog_s, socket_fd=self.child_socket.fileno(),
                       execution_created_s=self.started)
        fd = os.open(self.input_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as stream:
            json.dump(payload, stream)
        # Never give solver processes Clerk, GitHub, MongoDB or application secrets.
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8",
               "PYTHONPATH": str(Path(__file__).parent), "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1",
               "MKL_NUM_THREADS": "1", "NUMEXPR_NUM_THREADS": "1", "LINEAROPT_EXECUTION_ID": self.execution_id}
        research_mode = exact_research_mode()
        if research_mode is not None:
            env[EXACT_RESEARCH_ENV] = research_mode
        if os.environ.get("LINEAROPT_FARLEY_V4_WRITE") == "true":
            env["LINEAROPT_FARLEY_V4_WRITE"] = "true"
        gate_read = gate_write = None
        try:
            if hard_required:
                self.domain = containment.Domain(self.execution_id, hard_limit, min(budget["cpu_units"], capacity().cpu_units))
                if on_domain_ready and not on_domain_ready(self.domain.identity):
                    raise containment.IsolationUnavailable("cgroup_registration_failed")
            gate_read, gate_write = os.pipe() if self.domain else (None, None)
            command = [sys.executable, "-m", child_module, str(self.input_path), str(self.result_path)]
            passed = (self.child_socket.fileno(),)
            if self.domain:
                command = [sys.executable, "-m", "execution_gate", child_module, str(self.input_path),
                           str(self.result_path), str(gate_read), str(os.getpid())]
                passed += (gate_read,)
            self.process = subprocess.Popen(command,
                env=env, cwd=Path(__file__).parent, start_new_session=True, pass_fds=passed,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.root_pid = self.process.pid
            root_info = process_info(self.root_pid)
            self.root_start = root_info["start"] if root_info else None
            if self.root_start is not None:
                self.owned_identities.add((self.root_pid, self.root_start))
            if self.domain:
                self.domain.attach(self.process.pid)
                os.write(gate_write, b"G")
        except BaseException:
            if self.process:
                self.process.kill()
                self.process.wait(timeout=2)
            if self.domain:
                self.domain.cleanup()
            self.parent_socket.close()
            self.temp.cleanup()
            raise
        finally:
            self.child_socket.close()
            for gate in (gate_read, gate_write):
                if gate is not None:
                    os.close(gate)
        self.pulse()

    def pulse(self):
        try:
            self.parent_socket.send(b"P")
            return True
        except OSError:
            return False

    def request_cancel(self):
        try:
            self.parent_socket.send(b"C")
        except OSError:
            pass  # The ownership fence and process cleanup still apply.

    def events(self):
        events = []
        for _ in range(32):
            try:
                raw = self.parent_socket.recv(MAX_EVENT_BYTES + 1)
            except (BlockingIOError, ConnectionRefusedError):
                break
            if len(raw) > MAX_EVENT_BYTES:
                continue
            try:
                event = json.loads(raw)
                if isinstance(event, dict):
                    events.append(event)
            except (ValueError, UnicodeDecodeError):
                pass
        return events

    def sample(self):
        if self.domain and self.domain.fd is not None:
            counts = self.domain.sample()
            self.memory_exposure.record(counts["hard_memory_current_bytes"], time.monotonic_ns())
        processes = marked_processes(self.execution_id)
        self.owned_pids.update(p["pid"] for p in processes)
        self.owned_identities.update((p["pid"], p["start"]) for p in processes)
        root = sum(p["rss"] for p in processes if self.process and p["pid"] == self.process.pid)
        children = sum(p["rss"] for p in processes if not self.process or p["pid"] != self.process.pid)
        if processes:
            self.rss_samples += 1
        self.peak_parent_rss = max(self.peak_parent_rss, root)
        self.peak_children_rss = max(self.peak_children_rss, children)
        self.peak_total_rss = max(self.peak_total_rss, root + children)
        return root + children

    @property
    def containment_identity(self):
        return self.domain.identity if self.domain else None

    @property
    def oom(self):
        return bool(self.domain and self.domain.last.get("oom_kills"))

    def result(self):
        if not self.result_path.exists():
            return None
        size = self.result_path.stat().st_size
        if size > MAX_RESULT_BYTES:
            raise ValueError("Execution result exceeds the storage budget")
        self.result_artifact_bytes = size
        return json.loads(self.result_path.read_text())

    def stop(self):
        try:
            self.sample()
        except (OSError, containment.IsolationUnavailable):
            if self.domain:
                self.domain.last = {"isolation_mode": "cgroup_v2", "hard_memory_enforced": False}
        isolation = dict(self.domain.last) if self.domain else {"isolation_mode": "supervised", "hard_memory_enforced": False}
        contained_empty = self.domain.cleanup() if self.domain else True
        info = terminate_execution(self.execution_id, root_pid=self.root_pid, root_start=self.root_start, owned_identities=self.owned_identities)
        if not contained_empty:
            info["orphans_remaining"] = max(1, info["orphans_remaining"])
        if self.process:
            try:
                self.process.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                info["orphans_remaining"] += 1
        exact = self._exact_observation()
        # The worker is a subreaper: collect only known execution descendants.
        for pid in self.owned_pids:
            if self.process and pid == self.process.pid:
                continue
            identity = process_info(pid)
            if not identity or (pid, identity["start"]) not in self.owned_identities:
                continue
            try:
                reaped, status, usage = os.wait4(pid, os.WNOHANG)
            except ChildProcessError:
                continue
            if reaped and exact and exact["pid"] == pid and identity["start"] == exact.get("start_ticks"):
                code = os.waitstatus_to_exitcode(status)
                exact.update(exit_code=code, signal=signal_name(code), child_reaped=True,
                             cpu_s=round(usage.ru_utime + usage.ru_stime, 6),
                             wait4_ru_maxrss_bytes=usage.ru_maxrss * 1024)
        if exact is not None:
            if exact["reason"] == "running":
                exact["reason"] = "worker_supervisor_shutdown"
                exact["verified_fallback_completed"] = False
            exact["process_tree_orphans"] = info["orphans_remaining"]
            exact["execution_exit_code"] = self.process.returncode if self.process else None
            info["exact_solver_diagnostics"] = exact
        self.parent_socket.close()
        self.temp.cleanup()
        measured = self.memory_exposure.receipt()
        if self.result_artifact_bytes is not None:
            measured["result_artifact_bytes"] = self.result_artifact_bytes
        return {**info, **isolation, **measured, "duration_s": time.monotonic() - self.started,
                "tree_rss_scope": "sampled-simultaneous/v2", "rss_samples": self.rss_samples,
                "hub_peak_rss_bytes": self.peak_parent_rss or None,
                "solver_children_peak_rss_bytes": self.peak_children_rss or None,
                "execution_peak_rss_bytes": self.peak_total_rss or None}

    def _exact_observation(self):
        path = self.directory / "exact-observation.json"
        try:
            with path.open("rb") as stream:
                raw = stream.read(MAX_EVENT_BYTES + 1)
            if len(raw) > MAX_EVENT_BYTES:
                return None
            event = json.loads(raw)
            if (isinstance(event, dict) and type(event.get("pid")) is int
                    and event.get("solver") == "exact" and isinstance(event.get("reason"), str)):
                return event
        except (OSError, ValueError):
            pass
        return None
