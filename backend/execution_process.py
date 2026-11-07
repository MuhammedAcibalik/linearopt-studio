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

from worker_resources import marked_processes, terminate_execution

MAX_RESULT_BYTES = 8 * 1024 * 1024
MAX_EVENT_BYTES = 4096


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
    def __init__(self, claim, watchdog_s=10.0, child_module="execution_child"):
        self.claim = claim
        self.execution_id = claim["execution_id"]
        self.temp = tempfile.TemporaryDirectory(prefix=f"linearopt-execution-{self.execution_id}-")
        self.directory = Path(self.temp.name)
        self.input_path = self.directory / "input.json"
        self.result_path = self.directory / "result.json"
        self.parent_socket, self.child_socket = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.parent_socket.setblocking(False)
        self.process = None
        self.owned_pids = set()
        self.peak_parent_rss = 0
        self.peak_children_rss = 0
        self.peak_total_rss = 0
        self.started = time.monotonic()
        payload = {k: claim.get(k) for k in ("canonical", "mode", "solvers", "time_limit_s", "inject_failures")}
        payload.update(parent_pid=os.getpid(), watchdog_s=watchdog_s, socket_fd=self.child_socket.fileno())
        fd = os.open(self.input_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as stream:
            json.dump(payload, stream)
        # Never give solver processes Clerk, GitHub, MongoDB or application secrets.
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8",
               "PYTHONPATH": str(Path(__file__).parent), "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1",
               "MKL_NUM_THREADS": "1", "NUMEXPR_NUM_THREADS": "1", "LINEAROPT_EXECUTION_ID": self.execution_id}
        try:
            self.process = subprocess.Popen([sys.executable, "-m", child_module, str(self.input_path), str(self.result_path)],
                env=env, cwd=Path(__file__).parent, start_new_session=True, pass_fds=(self.child_socket.fileno(),),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        finally:
            self.child_socket.close()
        self.pulse()

    def pulse(self):
        try:
            self.parent_socket.send(b"P")
            return True
        except (BlockingIOError, BrokenPipeError, ConnectionRefusedError):
            return False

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
        processes = marked_processes(self.execution_id)
        self.owned_pids.update(p["pid"] for p in processes)
        root = sum(p["rss"] for p in processes if self.process and p["pid"] == self.process.pid)
        children = sum(p["rss"] for p in processes if not self.process or p["pid"] != self.process.pid)
        self.peak_parent_rss = max(self.peak_parent_rss, root)
        self.peak_children_rss = max(self.peak_children_rss, children)
        self.peak_total_rss = max(self.peak_total_rss, root + children)
        return root + children

    def result(self):
        if not self.result_path.exists():
            return None
        if self.result_path.stat().st_size > MAX_RESULT_BYTES:
            raise ValueError("Execution result exceeds the storage budget")
        return json.loads(self.result_path.read_text())

    def stop(self):
        self.sample()
        info = terminate_execution(self.execution_id)
        if self.process:
            try:
                self.process.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                info["orphans_remaining"] += 1
        # The worker is a subreaper: collect only known execution descendants.
        for pid in self.owned_pids:
            if self.process and pid == self.process.pid:
                continue
            try:
                os.waitpid(pid, os.WNOHANG)
            except ChildProcessError:
                pass
        self.parent_socket.close()
        self.temp.cleanup()
        return {**info, "duration_s": time.monotonic() - self.started,
                "hub_peak_rss_bytes": self.peak_parent_rss,
                "solver_children_peak_rss_bytes": self.peak_children_rss,
                "execution_peak_rss_bytes": self.peak_total_rss}
