"""Linux cgroup-v2 enforcement. Unsupported delegation is NEVER called isolation.

Solvers are trusted pinned binaries, not arbitrary user code. The delegated
resource root contains a control subgroup for the worker and unique job groups.
APIs must run separately in production; the worker gets no host-wide privileges.
"""
import ctypes
import os
from pathlib import Path
import time
from uuid import UUID


class IsolationUnavailable(RuntimeError):
    pass


def required(*, worker=False):
    """Workers default to hard isolation. Standalone profiling has no queue."""
    mode = os.environ.get("LINEAROPT_EXECUTION_MODE", "auto")
    locked = (bool(os.environ.get("LINEAROPT_MANAGED_ROLE"))
              or os.environ.get("CLERK_PUBLISHABLE_KEY", "").startswith("pk_live_")
              or os.environ.get("CLERK_SECRET_KEY", "").startswith("sk_live_")
              or "LINEAROPT_CGROUP_ROOT" in os.environ
              or "LINEAROPT_JOB_MEMORY_MB" in os.environ)
    if mode not in ("auto", "cgroup", "supervised") or (locked and mode == "supervised"):
        raise IsolationUnavailable("invalid_isolation_policy")
    return mode == "cgroup" or locked or (worker and mode == "auto")


def service_ready():
    """Both application entry points require a real kernel domain, even in Development."""
    try:
        return required(worker=True) and probe()
    except IsolationUnavailable:
        return False


def _filesystem(path):
    # Linux statfs: f_type is the first native long; oversized buffer is safe.
    buf = ctypes.create_string_buffer(512)
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.statfs(os.fsencode(path), ctypes.byref(buf)) != 0:
        raise IsolationUnavailable("cgroup_root_unavailable")
    return ctypes.c_long.from_buffer(buf).value


def root():
    value = os.environ.get("LINEAROPT_CGROUP_ROOT", "")
    if not value:
        raise IsolationUnavailable("cgroup_delegation_missing")
    candidate = Path(value)
    if not candidate.is_absolute() or candidate.is_symlink() or candidate.resolve() != candidate:
        raise IsolationUnavailable("invalid_cgroup_root")
    if not hasattr(os, "geteuid") or os.geteuid() == 0:
        raise IsolationUnavailable("nonprivileged_worker_required")
    if _filesystem(candidate) != 0x63677270 or os.statvfs(candidate).f_flag & os.ST_RDONLY:
        raise IsolationUnavailable("cgroup_delegation_unavailable")
    if not os.access(candidate, os.W_OK | os.X_OK) or not os.access(candidate / "cgroup.procs", os.W_OK):
        raise IsolationUnavailable("cgroup_delegation_unavailable")
    try:
        hierarchy = Path("/sys/fs/cgroup").resolve()
        relative = candidate.relative_to(hierarchy)
        member = Path("/proc/self/cgroup").read_text().strip()
        if not relative.parts or not member.startswith(f"0::/{relative}/"):
            raise IsolationUnavailable("worker_outside_delegated_domain")
        enabled = set((candidate / "cgroup.subtree_control").read_text().split())
        if not {"memory", "cpu", "pids"} <= enabled:
            raise IsolationUnavailable("cgroup_controllers_not_delegated")
        for parent in (candidate, *candidate.parents):
            if parent == hierarchy.parent:
                break
            path = parent / "memory.max"
            if parent == hierarchy and not path.is_file():
                break
            limit = path.read_text().strip()
            if limit != "max" and int(limit) > 0:
                return candidate
        raise IsolationUnavailable("finite_parent_capacity_required")
    except (OSError, ValueError):
        raise IsolationUnavailable("unsupported_cgroup_layout") from None


def status():
    try:
        r = root()
        return {"available": True, "mode": "cgroup_v2", "root_inode": r.stat().st_ino}
    except (IsolationUnavailable, OSError) as exc:
        code = str(exc) if isinstance(exc, IsolationUnavailable) else "cgroup_delegation_unavailable"
        return {"available": False, "mode": "unavailable", "reason": code}


def probe():
    """Exercise kernel controls in an empty, exclusively owned group; no solver."""
    from uuid import uuid4
    domain=None
    try:
        domain=Domain(str(uuid4()),64*1024**2,1000)
        verified=domain.sample()['hard_memory_enforced']
        return bool(domain.cleanup() and verified)
    except (IsolationUnavailable,OSError,ValueError):
        return False
    finally:
        if domain is not None and domain.fd is not None:domain.cleanup()


class Domain:
    def __init__(self, execution_id, memory_bytes, cpu_units, pids=128):
        try:
            if str(UUID(execution_id)) != execution_id:
                raise ValueError()
        except (ValueError, AttributeError):
            raise IsolationUnavailable("invalid_execution_identity") from None
        if (type(memory_bytes) is not int or memory_bytes < 32 * 1024**2
                or type(cpu_units) is not int or cpu_units < 1 or type(pids) is not int or pids < 1):
            raise IsolationUnavailable("invalid_execution_limits")
        self.root = root()
        self.name = "job-" + execution_id
        self.path = self.root / self.name
        self.fd = None
        self.last = {}
        self.limit = memory_bytes
        self.controls = {"memory.max": str(memory_bytes), "memory.swap.max": "0", "memory.oom.group": "1",
                         "pids.max": str(pids), "cpu.max": f"{cpu_units * 100} 100000"}
        try:
            self.path.mkdir(mode=0o700)  # never reuse a pre-existing generation
            self.fd = os.open(self.path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            self.inode = os.fstat(self.fd).st_ino
            for name, value in self.controls.items():
                self.write(name, value)
            self.verify_limits()
        except (OSError, ValueError, IsolationUnavailable):
            if self.fd is not None:
                self.cleanup()
            raise IsolationUnavailable("cgroup_creation_failed") from None

    def write(self, name, value):
        fd = os.open(name, os.O_WRONLY | os.O_NOFOLLOW, dir_fd=self.fd)
        with os.fdopen(fd, "w") as stream:
            stream.write(str(value))

    def read(self, name):
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=self.fd)
        with os.fdopen(fd) as stream:
            return stream.read().strip()

    @property
    def identity(self):
        return {"root_inode": self.root.stat().st_ino, "inode": self.inode, "name": self.name}

    def verify_limits(self):
        if self.path.stat().st_ino != self.inode or any(self.read(k) != v for k, v in self.controls.items()):
            raise IsolationUnavailable("cgroup_limits_not_enforced")

    def attach(self, pid):
        try:
            self.write("cgroup.procs", pid)
            expected = "/" + str(self.path.relative_to(Path("/sys/fs/cgroup").resolve()))
            if Path(f"/proc/{pid}/cgroup").read_text().strip() != "0::" + expected:
                raise IsolationUnavailable("cgroup_membership_not_enforced")
            self.verify_limits()
        except OSError:
            raise IsolationUnavailable("cgroup_attachment_failed") from None

    def sample(self):
        # A stale positive sample must never authorize publication after a read failure.
        self.last = {"isolation_mode": "cgroup_v2", "hard_memory_enforced": False}
        try:
            self.verify_limits()
            events = {k: int(v) for k, v in (line.split() for line in self.read("memory.events").splitlines())}
            self.last.update(hard_memory_limit_bytes=self.limit, hard_memory_current_bytes=int(self.read("memory.current")),
                             hard_memory_peak_bytes=int(self.read("memory.peak")), oom_kills=events["oom_kill"],
                             oom_events=events["oom"], hard_memory_enforced=True)
        except (OSError, ValueError, KeyError):
            raise IsolationUnavailable("cgroup_measurement_unavailable") from None
        try:
            cpu = dict(line.split() for line in self.read("cpu.stat").splitlines())
            self.last["cgroup_cpu_observed_us"] = int(cpu["usage_usec"])
        except (OSError, ValueError, KeyError):
            pass  # CPU telemetry may be absent. Resource enforcement is unaffected.
        return self.last

    def cleanup(self):
        if self.fd is None:
            return True
        empty = False
        try:
            if self.path.stat().st_ino != self.inode:
                return False
            self.write("cgroup.kill", 1)
            deadline = time.monotonic() + 1.5
            while time.monotonic() < deadline:
                if "populated 0" in self.read("cgroup.events"):
                    empty = True
                    break
                time.sleep(.02)
            if empty:
                self.path.rmdir()
            return empty
        except OSError:
            return False
        finally:
            os.close(self.fd)
            self.fd = None


def reap(execution_id, identity):
    """Called only by the fenced resource reaper after proving its owner is dead."""
    if not identity:
        return True
    try:
        r = root()
        if r.stat().st_ino != identity["root_inode"] or identity["name"] != "job-" + str(UUID(execution_id)):
            return False
        path = r / identity["name"]
        if not path.exists():
            return True
        if path.is_symlink() or path.stat().st_ino != identity["inode"]:
            return False
        domain = Domain.__new__(Domain)
        domain.root, domain.name, domain.path = r, identity["name"], path
        domain.fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        domain.inode = identity["inode"]
        return domain.cleanup()
    except (OSError, ValueError, KeyError, IsolationUnavailable):
        return False


def empty(identity):
    if not identity:
        return True
    try:
        r = root()
        path = r / identity["name"]
        if r.stat().st_ino != identity["root_inode"]:
            return False
        if not path.exists():
            return True
        return not path.is_symlink() and path.stat().st_ino == identity["inode"] and "populated 0" in (path / "cgroup.events").read_text()
    except (OSError, KeyError, IsolationUnavailable):
        return False
