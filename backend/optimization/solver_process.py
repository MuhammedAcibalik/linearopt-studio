"""Private Linux solver transport and observations, with no application credentials."""
import json
import os
from pathlib import Path
import resource
import signal
import tempfile

# A valid dense plan can have 20,000 rows of 2,000 integer counts. Keep enough
# room for that wire shape while bounding private scratch writes and reads.
MAX_REPLY_BYTES = 96 * 1024 * 1024
MIB = 1024 * 1024
CLOCK_TICKS = os.sysconf("SC_CLK_TCK")
EXACT_RESEARCH_ENV = "LINEAROPT_EXACT_RESEARCH_MODE"
EXACT_RESEARCH_MODE = "k-close-v1"
EXACT_Q_RESEARCH_MODE = "k-q-v1"
EXACT_R_RESEARCH_MODE = "k-r-v1"
EXACT_S_RESEARCH_MODE = "k-s-v1"
EXACT_T_RESEARCH_MODE = "k-t-v1"
EXACT_U_RESEARCH_MODE = "k-u-v1"
EXACT_UNIFIED_RESEARCH_MODE = "k-unified-v1"
EXACT_P03_RESEARCH_MODE = "k-p03-v1"
EXACT_P04_RESEARCH_MODE = "k-p04-v1"
EXACT_P04R_RESEARCH_MODE = "k-p04-r-v1"
EXACT_P04R2_RESEARCH_MODE = "k-p04-r2-v1"
EXACT_P06_RESEARCH_MODE = "k-p06-v1"
EXACT_P06R_RESEARCH_MODE = "k-p06-r-v1"
EXACT_021_RESEARCH_MODE = "k-021-v1"
EXACT_021R_RESEARCH_MODE = "k-021-r-v1"
EXACT_021R2_RESEARCH_MODE = "k-021-r2-v1"
EXACT_021R3_RESEARCH_MODE = "k-021-r3-v1"
EXACT_AMI_RESEARCH_MODE = "k-ami-v1"
EXACT_AMI2_RESEARCH_MODE = "k-ami-v2"
CLOSURE_MODE = "k-ami-closure"
MARGINAL_RESEARCH_MODES = (EXACT_AMI2_RESEARCH_MODE, CLOSURE_MODE)
AMI_RESEARCH_MODES = (EXACT_AMI_RESEARCH_MODE, *MARGINAL_RESEARCH_MODES)
RETENTION_RESEARCH_MODES = (EXACT_021R3_RESEARCH_MODE, *AMI_RESEARCH_MODES)
TIMED_RESEARCH_MODES = (EXACT_021R_RESEARCH_MODE, EXACT_021R2_RESEARCH_MODE, *RETENTION_RESEARCH_MODES)
UNIFIED_RESEARCH_MODES = (EXACT_UNIFIED_RESEARCH_MODE, EXACT_P03_RESEARCH_MODE, EXACT_P04_RESEARCH_MODE,
                          EXACT_P04R_RESEARCH_MODE, EXACT_P04R2_RESEARCH_MODE, EXACT_P06_RESEARCH_MODE,
                          EXACT_P06R_RESEARCH_MODE, EXACT_021_RESEARCH_MODE, *TIMED_RESEARCH_MODES)
INDUSTRIAL_RESEARCH_MODES = (EXACT_T_RESEARCH_MODE, EXACT_U_RESEARCH_MODE, *UNIFIED_RESEARCH_MODES)
AFFINE_RESEARCH_MODES = (EXACT_U_RESEARCH_MODE, *UNIFIED_RESEARCH_MODES)


def exact_research_mode():
    """Return an explicitly allowed local operator mode, never a request value."""
    mode = os.environ.get(EXACT_RESEARCH_ENV)
    if os.environ.get("CLERK_SECRET_KEY", "").startswith("sk_live_"):
        return None
    if (mode in (EXACT_RESEARCH_MODE, EXACT_Q_RESEARCH_MODE, EXACT_R_RESEARCH_MODE, EXACT_S_RESEARCH_MODE, EXACT_T_RESEARCH_MODE,
                 EXACT_U_RESEARCH_MODE, *UNIFIED_RESEARCH_MODES)
            and not os.environ.get("LINEAROPT_MANAGED_ROLE")
            and not os.environ.get("CLERK_PUBLISHABLE_KEY", "").startswith("pk_live_")):
        return mode
    return None


def exact_research_enabled():
    return exact_research_mode() is not None


class ReplyTooLarge(ValueError):
    pass


def private_json(path, value, limit=MAX_REPLY_BYTES):
    path = Path(path)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix="reply-")
    try:
        with os.fdopen(fd, "w", encoding="ascii") as out:
            remaining = limit
            for chunk in json.JSONEncoder(separators=(",", ":"), allow_nan=False).iterencode(value):
                remaining -= len(chunk)
                if remaining < 0:
                    raise ReplyTooLarge("solver reply exceeds the transport budget")
                out.write(chunk)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


class SolverMailbox:
    def __init__(self, path):
        self.path = path

    def put(self, value):
        private_json(self.path, value)

    def read(self):
        with self.path.open("rb") as stream:
            if os.fstat(stream.fileno()).st_size > MAX_REPLY_BYTES:
                raise ReplyTooLarge("solver reply exceeds the transport budget")
            reply = json.load(stream)
        if not isinstance(reply, list) or len(reply) != 3 or not isinstance(reply[2], dict):
            raise ValueError("invalid solver reply envelope")
        return reply


def linux_metrics(pid):
    """Sample retained kernel peaks and CPU time without accessing command or environment."""
    root = Path(f"/proc/{pid}")
    try:
        stat = (root / "stat").read_text().rsplit(")", 1)[1].split()
        result = {"rss_scope": "linux-mm/v2", "start_ticks": int(stat[19]), "cpu_s": (int(stat[11]) + int(stat[12])) / CLOCK_TICKS}
        for line in (root / "status").read_text().splitlines():
            field, _, value = line.partition(":")
            if field in {"VmPeak", "VmHWM", "VmRSS"}:
                key = {"VmPeak": "peak_virtual_bytes", "VmHWM": "peak_rss_bytes", "VmRSS": "rss_bytes"}[field]
                result[key] = int(value.split()[0]) * 1024
        for line in (root / "limits").read_text().splitlines():
            if line.startswith(("Max address space", "Max stack size")):
                name = "rlimit_as_bytes" if line.startswith("Max address space") else "rlimit_stack_bytes"
                result[name] = [-1 if value == "unlimited" else int(value) for value in line.split()[3:5]]
        # Discard mixed observations if the PID was recycled between reads.
        if result["start_ticks"] != int((root / "stat").read_text().rsplit(")", 1)[1].split()[19]):
            return {}
        return result
    except (OSError, ValueError, IndexError):
        return {}


def own_metrics():
    usage = resource.getrusage(resource.RUSAGE_SELF)
    # ru_maxrss may include the pre-exec parent image. VmHWM belongs to
    # the current address space. Neither is a simultaneous process-tree sum.
    sample = linux_metrics(os.getpid())
    return {**sample, "cpu_s": round(usage.ru_utime + usage.ru_stime, 6),
            "peak_rss_bytes": sample.get("peak_rss_bytes"), "ru_maxrss_bytes": usage.ru_maxrss * 1024,
            "rlimit_as_bytes": list(resource.getrlimit(resource.RLIMIT_AS)),
            "rlimit_stack_bytes": list(resource.getrlimit(resource.RLIMIT_STACK))}


def job_memory_events():
    """Only a dedicated job domain can supply job-level OOM evidence."""
    from worker_resources import process_cgroup
    identity = os.environ.get("LINEAROPT_EXECUTION_ID")
    group = process_cgroup()
    if not identity or group.name != f"job-{identity}":
        return None
    try:
        data = dict(line.split() for line in (group / "memory.events.local").read_text().splitlines())
        return {k: int(data[k]) for k in ("max", "oom", "oom_kill")}
    except (OSError, KeyError, ValueError):
        return None


def signal_name(exit_code):
    if exit_code is not None and exit_code < 0:
        try:
            return signal.Signals(-exit_code).name
        except ValueError:
            return f"SIGNAL_{-exit_code}"
    return None


def classify_exit(exit_code, supervisor_reason=None, events=None):
    if supervisor_reason:
        return supervisor_reason
    signal_received = signal_name(exit_code)
    if signal_received == "SIGKILL" and events and events.get("oom_kill", 0) > 0:
        # The event identifies the job cgroup, not the particular killed PID.
        return "sigkill_with_job_oom_event"
    if signal_received == "SIGSEGV":
        return "segmentation_fault"
    if signal_received:
        return "abnormal_signal"
    return "nonzero_exit" if exit_code else "ipc_result_missing"


def exception_reason(name, metrics):
    if name == "MemoryError":
        cap = metrics.get("rlimit_as_bytes", [-1])[0]
        peak = metrics.get("peak_virtual_bytes")
        return "rlimit_as_exhaustion" if cap > 0 and peak is not None and peak >= cap - MIB else "memory_error"
    if name == "RecursionError":
        return "recursion_overflow"
    return "python_exception"
