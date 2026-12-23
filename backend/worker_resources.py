"""Resource measurement and shared-host reservations; no customer input is logged.

Memory reservations bound the sum of unchanged solver address-space caps plus
Hub/spawn overhead. RSS is additionally supervised, not advertised as a hard
whole-job cgroup limit. Resource entries never expire merely because a clock did:
local marked execution processes must be gone before another worker reuses them.
"""
from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
import signal
import time
import shutil
import tempfile
import glob

from pymongo import ReadPreference
from pymongo.errors import DuplicateKeyError, PyMongoError
from pymongo.read_concern import ReadConcern

from job_store import DURABLE

MIB = 1024 * 1024
BASELINE_MB = 1400
HUB_MEMORY_MB = 512
SPAWN_OVERHEAD_MB = 512


def _read(path):
    try:
        return Path(path).read_text().strip()
    except (OSError, ValueError):
        return None


def _integer(path):
    try:
        v = int(_read(path))
        return v if 0 <= v < 2**60 else None
    except (ValueError, TypeError):
        return None


@dataclass(frozen=True)
class Capacity:
    memory_bytes: int
    current_bytes: int
    available_bytes: int
    cpu_units: int
    reliable: bool

    @property
    def budget_bytes(self):
        return max(0, self.memory_bytes - max(BASELINE_MB * MIB, self.current_bytes, self.memory_bytes - self.available_bytes))


def pressure():
    """Read-only kernel PSI measurements; missing files stay explicitly absent."""
    import containment
    try:group=containment.root() if containment.required() else process_cgroup()
    except (containment.IsolationUnavailable,OSError):group=process_cgroup()
    values={}
    for resource in ('cpu','memory'):
        for line in (_read(group/(resource+'.pressure')) or '').splitlines():
            if line.startswith('some '):
                try:
                    average=float(dict(word.split('=') for word in line.split()[1:])['avg10'])
                    if 0<=average<=100:values[resource+'_pressure_avg10']=average
                except (ValueError,KeyError):pass
    return values


def process_cgroup(root=Path("/sys/fs/cgroup"), membership=Path("/proc/self/cgroup")):
    """Use the process leaf when mounted hierarchy and cgroup namespace expose it."""
    for line in (_read(membership) or "").splitlines():
        if line.startswith("0::"):
            relative = line.split("::", 1)[1].lstrip("/")
            candidate = root / relative
            try:
                candidate.resolve().relative_to(root.resolve())
            except ValueError:
                break
            if candidate.is_dir():
                return candidate
    # In a cgroup namespace, the mount itself may represent the process's leaf.
    return root


def capacity(cgroup=Path("/sys/fs/cgroup"), meminfo=Path("/proc/meminfo"), affinity=None):
    hierarchy_reliable = True
    if cgroup == Path("/sys/fs/cgroup"):
        import containment
        try:
            configured = containment.root() if containment.required() else None
        except (containment.IsolationUnavailable, OSError):
            configured = None
        membership = (_read("/proc/self/cgroup") or "").splitlines()
        hierarchy_reliable = bool(membership) and all(line.startswith("0::") for line in membership)
        original_root = cgroup
        cgroup = configured or process_cgroup(cgroup)
        if cgroup == original_root and membership:
            relative = membership[0].split("::", 1)[-1]
            # A namespaced mount with an exposed finite/explicit limit is valid;
            # an unresolved hidden hierarchy is not evidence of unlimited resources.
            if relative != "/" and _read(original_root / "memory.max") is None:
                hierarchy_reliable = False
    info = {}
    for line in (_read(meminfo) or "").splitlines():
        key, _, value = line.partition(":")
        try:
            info[key] = int(value.split()[0]) * 1024
        except (ValueError, IndexError):
            pass
    total = info.get("MemTotal", 2 * 1024 * MIB)
    available = info.get("MemAvailable", min(total, 2 * 1024 * MIB))
    current = 0
    reliable = "MemAvailable" in info and hierarchy_reliable
    cpu_count = affinity if affinity is not None else len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1
    cpu = max(1, int(cpu_count * 1000))
    # Read every visible ancestor; a nested group cannot exceed a parent's limit.
    paths = [cgroup]
    for parent in cgroup.parents:
        if parent == Path("/sys/fs") or parent == Path("/"):
            break
        if (parent / "cgroup.controllers").exists():
            paths.append(parent)
    for root in paths:
        limit = _integer(root / "memory.max")
        usage = _integer(root / "memory.current")
        memory_spec = _read(root / "memory.max")
        if limit is None and memory_spec != "max":
            limit = _integer(root / "memory/memory.limit_in_bytes")
            usage = _integer(root / "memory/memory.usage_in_bytes")
        if root == cgroup and (usage is None or (memory_spec != "max" and limit is None)):
            reliable = False
        if root == cgroup and usage is not None:
            current = usage
        if limit is not None:
            total = min(total, limit)
            if usage is None:
                reliable = False
            else:
                available = min(available, max(0, limit - usage))
        quota = (_read(root / "cpu.max") or "").split()
        try:
            if len(quota) == 2:
                if int(quota[1]) <= 0 or (quota[0] != "max" and int(quota[0]) <= 0):
                    raise ValueError("Invalid CPU quota")
                if quota[0] != "max":
                    cpu = min(cpu, max(1, int(int(quota[0]) * 1000 / int(quota[1]))))
            else:
                q = _integer(root / "cpu/cpu.cfs_quota_us")
                period = _integer(root / "cpu/cpu.cfs_period_us")
                if q is not None and period:
                    cpu = min(cpu, max(1, int(q * 1000 / period)))
                elif root == cgroup and not (_read(root / "cpu/cpu.cfs_quota_us") == "-1" and period):
                    reliable = False
        except (ValueError, ZeroDivisionError):
            reliable = False
    if not reliable:
        total = min(total, 2 * 1024 * MIB)
        cpu = min(cpu, 1000)
    return Capacity(total, current, min(available, total), cpu, reliable)


def execution_budget(job):
    from optimization.hub import SOLVERS, SOLVER_MEMORY_MB, unsupported_requirements
    cp = job["canonical"]
    compat = [k for k in SOLVERS if not unsupported_requirements(cp, k)]
    if job.get("mode") != "adaptive" and job.get("solvers"):
        compat = [k for k in compat if k in job["solvers"] or k == "exact"]
    memory_mb = HUB_MEMORY_MB + SPAWN_OVERHEAD_MB + sum(SOLVER_MEMORY_MB[k] for k in compat)
    return {"memory_bytes": memory_mb * MIB, "solver_processes": len(compat), "cpu_units": max(1, len(compat)) * 1000}


def process_info(pid):
    try:
        tail = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return {"pid": int(pid), "state": tail[0], "parent": int(tail[1]), "group": int(tail[2]),
                "session": int(tail[3]), "start": int(tail[19]),
                "rss": int(tail[21]) * os.sysconf("SC_PAGE_SIZE")}
    except (OSError, ValueError, IndexError):
        return None


def marked_processes(execution_id):
    marker = ("LINEAROPT_EXECUTION_ID=" + execution_id).encode()
    result = []
    for path in Path("/proc").iterdir():
        if not path.name.isdigit():
            continue
        before = process_info(path.name)
        if not before or before["state"] == "Z" or before["pid"] in (1, 2) or before["parent"] == 2:
            continue
        try:
            if marker not in (path / "environ").read_bytes().split(b"\0"):
                continue
        except OSError:
            continue
        info = process_info(path.name)
        if info and info["start"] == before["start"] and info["state"] != "Z":
            result.append(info)
    return result


def _live_verified(verified):
    live = []
    for pid, start in list(verified):
        info = process_info(pid)
        if info and info["start"] == start and info["state"] != "Z":
            live.append(info)
        else:
            verified.discard((pid, start))
    return live


def _descends_from(pid, table, min_starts):
    seen = set()
    cur = pid
    while cur in table and cur not in seen:
        seen.add(cur)
        info = table[cur]
        parent = info["parent"]
        if parent in min_starts:
            req_start = min_starts[parent]
            pinfo = table.get(parent)
            if pinfo is not None and req_start is not None and pinfo["start"] != req_start:
                break
            if req_start is None and pinfo is not None:
                req_start = pinfo["start"]
            if req_start is None or info["start"] >= req_start:
                return True
        if parent not in table or table[parent]["start"] > info["start"]:
            break
        cur = parent
    return False


def _exec_transition(root_pid=None, root_start=None, verified_identities=(), empty_counts=None):
    """Return True when a live process in this execution's lineage has not finished populating /proc/<pid>/environ."""
    if root_pid is not None:
        info = process_info(root_pid)
        if info and info["state"] != "Z" and (root_start is None or info["start"] == root_start):
            eff_start = root_start if root_start is not None else info["start"]
            try:
                if not Path(f"/proc/{root_pid}/environ").read_bytes():
                    return True
            except OSError:
                current = process_info(root_pid)
                if current and current["state"] != "Z" and current["start"] == eff_start:
                    return True
        elif root_start is None and not verified_identities:
            return False
    uid = os.getuid()
    table = {}
    for path in Path("/proc").iterdir():
        if not path.name.isdigit() or path.name in ("1", "2"):
            continue
        try:
            if path.stat().st_uid != uid:
                continue
        except OSError:
            continue
        info = process_info(path.name)
        if info and info["parent"] != 2 and info["state"] != "Z":
            table[info["pid"]] = info
    if root_pid is not None:
        min_starts = {root_pid: root_start}
        root_recycled = root_pid in table and root_start is not None and table[root_pid]["start"] != root_start
    else:
        self_info = table.get(os.getpid()) or process_info(os.getpid())
        min_starts = {os.getpid(): self_info["start"] if self_info else None}
        root_recycled = False
    for pid, start in verified_identities:
        min_starts[pid] = start
    self_pid = os.getpid()
    for pid, info in table.items():
        if pid == self_pid:
            continue
        if root_pid is not None:
            in_lineage = (
                (pid in min_starts and (min_starts[pid] is None or info["start"] == min_starts[pid]))
                or (not root_recycled and info["session"] == root_pid and (root_start is None or info["start"] >= root_start))
                or _descends_from(pid, table, min_starts)
            )
        else:
            in_lineage = (
                (pid in min_starts and (min_starts[pid] is None or info["start"] == min_starts[pid]))
                or _descends_from(pid, table, min_starts)
            )
        if not in_lineage:
            continue
        try:
            env_bytes = Path(f"/proc/{pid}/environ").read_bytes()
        except OSError:
            current = process_info(pid)
            if current and current["state"] != "Z" and current["start"] == info["start"]:
                return True
            continue
        if env_bytes:
            continue
        if empty_counts is not None and pid != root_pid:
            identity = (pid, info["start"])
            empty_counts[identity] = empty_counts.get(identity, 0) + 1
            try:
                has_cmd = bool(Path(f"/proc/{pid}/cmdline").read_bytes())
            except OSError:
                has_cmd = False
            if has_cmd and empty_counts[identity] > 2:
                continue
        return True
    return False


def _signal_marked(execution_id, sig, signaled, verified=None, root_pair=None):
    """Send sig via pidfd to each verified marked process not yet signaled in this phase."""
    marker = ("LINEAROPT_EXECUTION_ID=" + execution_id).encode()
    if verified is None:
        verified = set()
    marked = marked_processes(execution_id)
    verified.update((p["pid"], p["start"]) for p in marked)
    by_id = {(p["pid"], p["start"]): p for p in _live_verified(verified)}
    by_id.update({(p["pid"], p["start"]): p for p in marked})
    found = list(by_id.values())
    for p in found:
        identity = (p["pid"], p["start"])
        if identity in signaled:
            continue
        descriptor = None
        try:
            # Bind the signal to the kernel process identity, not a reusable numeric PID.
            descriptor = os.pidfd_open(p["pid"])
            current = process_info(p["pid"])
            if not current or current["start"] != p["start"] or current["state"] == "Z":
                continue
            env_bytes = Path(f"/proc/{p['pid']}/environ").read_bytes()
            if marker not in env_bytes.split(b"\0") and not (
                sig == signal.SIGKILL and root_pair is not None and identity == root_pair and env_bytes == b""
            ):
                continue
            signal.pidfd_send_signal(descriptor, sig)
            signaled.add(identity)
        except OSError:
            # /proc permissions/mm can change during exec/exit. Never signal an
            # unverified identity, and never abandon the entire cleanup on that race.
            pass
        finally:
            if descriptor is not None:
                os.close(descriptor)
    return found


def terminate_execution(execution_id, root_pid=None, grace=1.0, root_start=None, owned_identities=None):
    """Signal only marked processes, never a recycled PID belonging to another job."""
    started = time.monotonic()
    if root_pid is not None and root_start is None:
        rinfo = process_info(root_pid)
        if rinfo and rinfo["state"] != "Z":
            root_start = rinfo["start"]
    root_pair = (int(root_pid), int(root_start)) if root_pid is not None and root_start is not None else None
    verified = set(owned_identities or ())
    empty_counts = {}
    transition_deadline = started + max(grace, 0.5)
    for sig in (signal.SIGTERM, signal.SIGKILL):
        signaled = set()
        deadline = time.monotonic() + (grace if sig == signal.SIGTERM else 0.5)
        while True:
            remaining = _signal_marked(execution_id, sig, signaled, verified, root_pair=root_pair)
            if not remaining:
                if not (
                    not signaled
                    and time.monotonic() < transition_deadline
                    and (_exec_transition(root_pid, root_start, verified, empty_counts) or marked_processes(execution_id))
                ):
                    return {"cleanup_s": time.monotonic() - started, "orphans_remaining": 0}
                if root_pair is not None and sig == signal.SIGTERM and time.monotonic() >= deadline:
                    rinfo = process_info(root_pid)
                    if rinfo and rinfo["start"] == root_start and rinfo["state"] != "Z":
                        verified.add(root_pair)
            if time.monotonic() >= deadline:
                break
            time.sleep(0.02)
    surviving = {(p["pid"], p["start"]) for p in marked_processes(execution_id)} | {
        (p["pid"], p["start"]) for p in _live_verified(verified)
    }
    if root_pair is not None:
        rinfo = process_info(root_pid)
        if rinfo and rinfo["start"] == root_start and rinfo["state"] != "Z" and _exec_transition(root_pid, root_start):
            surviving.add(root_pair)
    return {"cleanup_s": time.monotonic() - started, "orphans_remaining": len(surviving)}


def cleanup_abandoned_files(execution_id):
    if marked_processes(execution_id):
        return
    root = Path(tempfile.gettempdir()).resolve()
    for path in root.glob("linearopt-execution-" + glob.escape(execution_id) + "-*"):
        # Only our nonce-scoped, private runtime directories; no persisted user records.
        if path.is_symlink() or not path.is_dir() or path.resolve().parent != root:
            continue
        stat = path.stat()
        if stat.st_uid == os.getuid() and stat.st_mode & 0o777 == 0o700:
            shutil.rmtree(path)


def domain_id():
    import containment
    try:
        root = containment.root() if containment.required() else Path("/sys/fs/cgroup")
    except (containment.IsolationUnavailable, OSError):
        root = Path("/sys/fs/cgroup")
    identity = f"{_read('/proc/sys/kernel/random/boot_id')}:{root.stat().st_ino}"
    return sha256(identity.encode()).hexdigest()


class ResourcePool:
    def __init__(self, database, identifier=None):
        self.c = database.worker_resources.with_options(
            write_concern=DURABLE, read_preference=ReadPreference.PRIMARY, read_concern=ReadConcern("majority"),
        )
        restored = database["_linearopt_recovery"].find_one({"_id": "restore"}, {"generation": 1})
        suffix = ":restore:" + restored["generation"] if restored else ""
        self.identifier = identifier or domain_id() + suffix
        self.namespace = os.stat("/proc/self/ns/pid").st_ino
        self.owner = process_info(os.getpid())
        try:
            self.c.update_one({"id": self.identifier}, {"$setOnInsert": {"id": self.identifier, "revision": 0, "entries": {}}}, upsert=True)
        except DuplicateKeyError:
            pass

    def _owner(self):
        return {"owner_pid": self.owner["pid"], "owner_start": self.owner["start"], "namespace": self.namespace}

    def _owned_entry(self, execution_id):
        path = f"entries.{execution_id}"
        return {"id": self.identifier, **{f"{path}.{field}": value for field, value in self._owner().items()}}

    def reserve(self, execution_id, budget, cap=None):
        cap = cap or capacity()
        cpu = min(budget["cpu_units"], cap.cpu_units)
        expected = {"execution_id": execution_id, **self._owner(),
                    "memory_bytes": budget["memory_bytes"], "cpu_units": cpu}
        for _ in range(30):
            doc = self.c.find_one({"id": self.identifier})
            entries = dict(doc["entries"])
            if execution_id in entries:
                # A retry can acknowledge the same tentative reservation.
                # An already registered, retired, or foreign nonce cannot
                # reserve a second execution.
                return entries[execution_id] == expected
            if sum(e["memory_bytes"] for e in entries.values()) + budget["memory_bytes"] > cap.budget_bytes or \
                    sum(e["cpu_units"] for e in entries.values()) + cpu > cap.cpu_units or \
                    budget["memory_bytes"] > cap.available_bytes or (not cap.reliable and entries):
                return False
            entries[execution_id] = expected
            try:
                res = self.c.update_one({"id": self.identifier, "revision": doc["revision"]},
                    {"$set": {"entries": entries}, "$inc": {"revision": 1}})
            except PyMongoError:
                # An acknowledged reservation must be exactly our original
                # intent. Absence still leaves the write outcome uncertain.
                observed = self.c.find_one({"id": self.identifier}, {"entries": 1})
                recorded = (observed or {}).get("entries", {}).get(execution_id)
                if recorded is not None:
                    return recorded == expected
                raise
            if res.matched_count:
                return True
        return False

    def register(self, execution_id, pid, containment_identity=None):
        p = process_info(pid)
        if not p:
            return False
        path = f"entries.{execution_id}"
        values = {f"{path}.root_pid": pid, f"{path}.root_start": p["start"]}
        query = {**self._owned_entry(execution_id), f"{path}.retired": {"$ne": True},
                 "$or": [{f"{path}.root_pid": {"$exists": False}},
                         {f"{path}.root_pid": pid, f"{path}.root_start": p["start"]}]}
        if containment_identity is not None:
            values[f"{path}.containment"] = containment_identity
            query["$and"] = [{"$or": [{f"{path}.containment": {"$exists": False}},
                                     {f"{path}.containment": containment_identity}]}]
        return bool(self.c.update_one(query,
            {"$set": values,
             "$inc": {"revision": 1}}).matched_count)

    def bind_containment(self, execution_id, identity):
        path = f"entries.{execution_id}"
        query = {**self._owned_entry(execution_id), f"{path}.root_pid": {"$exists": False},
                 "$or": [{f"{path}.containment": {"$exists": False}}, {f"{path}.containment": identity}]}
        try:
            return bool(self.c.update_one(query, {"$set": {f"entries.{execution_id}.containment": identity},
                                                  "$inc": {"revision": 1}}).matched_count)
        except PyMongoError:
            doc = self.c.find_one(query) or {}
            if doc.get("entries", {}).get(execution_id, {}).get("containment") == identity:
                return True
            raise

    def release(self, execution_id):
        doc = self.c.find_one({"id": self.identifier})
        if doc is None:
            return False
        entry = doc.get("entries", {}).get(execution_id)
        if entry is None:
            return True
        if any(entry.get(field) != value for field, value in self._owner().items()):
            return False
        return self._release(execution_id, entry)

    def _release(self, execution_id, entry):
        if marked_processes(execution_id):
            return False
        from containment import reap
        if not reap(execution_id, entry.get("containment")):
            return False
        path = f"entries.{execution_id}"
        # A peer can retire a completed root between our snapshot and this CAS.
        # Only the reaper's exact accounting transition is equivalent. All PID,
        # start time, namespace and cgroup identity fields stay in the predicate.
        snapshots = [entry]
        if "root_pid" in entry and "root_start" in entry and "retired" not in entry:
            snapshots.append({**entry, "retired": True, "memory_bytes": 0, "cpu_units": 0})
        if self.c.update_one({"id": self.identifier, path: {"$in": snapshots}},
                             {"$unset": {path: ""}, "$inc": {"revision": 1}}).matched_count:
            return True
        # An overlapping release may already have removed the same nonce.
        # A replacement or a missing resource domain must still fail closed.
        return self.c.find_one({"id": self.identifier, path: {"$exists": False}}, {"_id": 1}) is not None

    def summary(self):
        doc = self.c.find_one({"id": self.identifier}) or {"entries": {}}
        return {"reserved_memory_bytes": sum(e["memory_bytes"] for e in doc["entries"].values()),
                "reserved_cpu_units": sum(e["cpu_units"] for e in doc["entries"].values())}

    def reap(self):
        reaped = 0
        doc = self.c.find_one({"id": self.identifier})
        for key, entry in doc["entries"].items():
            if entry["namespace"] != self.namespace:
                continue  # Never infer death from a PID hidden in another namespace.
            owner = process_info(entry["owner_pid"])
            owner_alive = owner and owner["start"] == entry["owner_start"] and owner["state"] != "Z"
            if owner_alive:
                root = process_info(entry["root_pid"]) if "root_pid" in entry else None
                root_gone = "root_pid" in entry and (not root or root["start"] != entry["root_start"] or root["state"] == "Z")
                from containment import empty
                if root_gone and not marked_processes(key) and empty(entry.get("containment")) and not entry.get("retired"):
                    # Free compute capacity, retain the live owner's files/entry until it resumes.
                    # An execution launches exactly one root; a retired nonce is never relaunched.
                    self.c.update_one({"id": self.identifier, f"entries.{key}": entry},
                        {"$set": {f"entries.{key}.retired": True, f"entries.{key}.memory_bytes": 0,
                                  f"entries.{key}.cpu_units": 0}, "$inc": {"revision": 1}})
                continue
            terminate_execution(key, root_pid=entry.get("root_pid"), root_start=entry.get("root_start"))
            if self._release(key, entry):
                cleanup_abandoned_files(key)
                reaped += 1
        return reaped
