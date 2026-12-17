"""Build and exercise the Linux OCI roles with disposable, synthetic data."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import time
from uuid import uuid4


BACKEND = Path(__file__).resolve().parents[1]
MONGO = "mongo@sha256:b9924c330a8bbc5800fe9c69f04a84e221eca7b28fd049a0354147d9908fa142"
ORIGIN = "https://app.example.invalid"
SANDBOX = ("--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--read-only", "--tmpfs", "/tmp")


def docker(*args, capture=True, check=True, timeout=30):
    result = subprocess.run(["docker", *args], capture_output=capture, text=True, timeout=timeout)
    if check and result.returncode:
        raise RuntimeError(f"Docker {args[0]} failed (exit {result.returncode})\n{result.stderr or ''}")
    return result


def wait_for(probe, label):
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        if probe().returncode == 0:
            return
        time.sleep(.25)
    raise RuntimeError(f"{label} did not become available")


def check_rejection(image, env, expected, *command):
    flags = [arg for key, value in env.items() for arg in ("--env", f"{key}={value}")]
    result = docker("run", "--rm", "--network", "none", *SANDBOX, *flags, image, *command, check=False)
    if result.returncode == 0 or expected not in result.stderr:
        raise RuntimeError(f"Managed configuration did not fail closed: {expected}")


NATIVE_STAGES = ("python", "imports", "solve", "returned", "verified")


def _native_progress(stdout):
    """Only retain known, ordered stage markers from the isolated probe."""
    if isinstance(stdout, bytes):
        stdout = stdout.decode("utf-8", errors="replace")
    reached = 0
    for line in (stdout or "").splitlines():
        if line.startswith("probe:"):
            if reached == len(NATIVE_STAGES) or line != "probe:" + NATIVE_STAGES[reached]:
                return "invalid"
            reached += 1
    return NATIVE_STAGES[reached - 1] if reached else "no_marker"


NATIVE_MODULES = ("adapter_cpsat", "adapter_highs", "adapter_cg", "exact_engine")
NATIVE_TIMEOUT = 30


class NativeProbeError(RuntimeError):
    """The only diagnostic exported to CI is the allowlisted failure record."""

    def __init__(self, record):
        self.record = record
        reason = "timed out after 30s" if record["reason"] == "timeout" else "did not complete"
        super().__init__(f"{record['module']} {reason} at {record['phase']}, "
                         f"last marker={record['last_marker']}, cleanup={record['cleanup']}")


def _container_id(path):
    try:
        identity = path.read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        return None
    return identity if re.fullmatch("[0-9a-f]{64}", identity) else None


def _probe_frames(stderr):
    """Keep source coordinates only, never paths, arguments or exception messages."""
    sources = ("highspy/highs.py", "optimization/adapter_highs.py", "optimization/patterns.py",
               "optimization/hub.py", "optimization/verifier.py", "optimization/adapter_cg.py",
               "optimization/adapter_cpsat.py", "optimization/exact_engine.py")
    frames = []
    for path, line in re.findall(r'File "([^"\n]+)", line ([0-9]{1,6})', stderr or ""):
        for source in sources:
            if path.endswith("/" + source):
                frames.append([source, int(line)])
                break
    return frames[:8]


def _inspect_failed_wait(identity, record):
    """After a failed wait, inspect only this probe. Never turn late output into a pass."""
    state = docker("inspect", "--type", "container", "--format",
                   "{{.State.Status}} {{.State.ExitCode}} {{.State.OOMKilled}}",
                   identity, check=False, timeout=2)
    match = re.fullmatch(r"(created|running|exited|dead|paused|restarting|removing) (-?\d{1,4}) (true|false)",
                         state.stdout.strip()) if not state.returncode else None
    if match:
        record["after_failure"] = dict(state=match[1], exit_code=int(match[2]), oom_killed=match[3] == "true")
        if match[1] == "running":
            # This disposable Linux probe installs a traceback handler before imports.
            docker("kill", "--signal=USR1", identity, check=False, timeout=2)
    logs = docker("logs", identity, check=False, timeout=2)
    if not logs.returncode:
        record["post_failure_marker"] = _native_progress(logs.stdout)
        record["post_failure_frames"] = _probe_frames(logs.stderr)


def check_native(worker, module):
    """One cold process. Start, exit, logs and removal share the original deadline."""
    if module not in NATIVE_MODULES:
        raise ValueError("Unknown native probe")
    program = f"""
import faulthandler, signal
faulthandler.register(signal.SIGUSR1, all_threads=True)
print('probe:python', flush=True)
from optimization import {module} as solver
from optimization.canonical import ProblemIn, canonicalize
from optimization import hub
print('probe:imports', flush=True)
cp = canonicalize(ProblemIn(
    stocks=[dict(code='S',length_mm=100)],
    parts=[dict(code='P',length_mm=49,quantity=4)],
    objectives=['stock_count'],
))
print('probe:solve', flush=True)
result = solver.solve(cp, 3)
print('probe:returned', flush=True)
if hub._evaluate(cp, result['plan'])[2] != (2,):
    raise RuntimeError("Independent primal verification failed")
print('probe:verified', flush=True)
"""
    record = dict(status="FAIL", module=module, phase="start", reason="transport",
                  solver_argument_s=3, timeout_s=NATIVE_TIMEOUT, last_marker="no_marker", cleanup="no_id")
    # CI checks the checkout against this commit before invoking the smoke.
    revision = os.environ.get("EXPECTED_COMMIT", "")
    if re.fullmatch("[0-9a-f]{40}", revision):
        record["expected_commit"] = revision
    with TemporaryDirectory(prefix="linearopt-native-") as directory:
        cid = Path(directory) / "container.id"
        deadline = time.monotonic() + NATIVE_TIMEOUT

        def remaining(next_phase=None):
            left = deadline - time.monotonic()
            if left <= 0:
                raise subprocess.TimeoutExpired("native probe", NATIVE_TIMEOUT)
            if next_phase:
                record["phase"] = next_phase
            return left

        identity = None
        removed = False
        try:
            # Do not hold an attached Docker log stream open across process exit.
            # Keep the stopped container until its status AND markers are checked.
            launch = docker("run", "--detach", "--pull=never", "--cidfile", str(cid),
                            "--network", "none", "--memory", "2g", "--cpus", "1", *SANDBOX,
                            worker, "python", "-c", program, check=False, timeout=NATIVE_TIMEOUT)
            identity = _container_id(cid)
            if launch.returncode or not identity or launch.stdout.strip() != identity:
                raise ValueError("start")
            exit_status = docker("wait", identity, check=False, timeout=remaining("wait"))
            if exit_status.returncode or not re.fullmatch(r"-?\d{1,4}", exit_status.stdout.strip()):
                raise ValueError("wait")
            # A successful Docker CLI wait can still report a failing process.
            record["exit_code"] = int(exit_status.stdout.strip())
            logs = docker("logs", identity, check=False, timeout=remaining("logs"))
            record["last_marker"] = _native_progress(logs.stdout)
            if logs.returncode or record["exit_code"] or record["last_marker"] != "verified":
                record["reason"] = ("transport" if logs.returncode else
                                    "process_exit" if record["exit_code"] else "incomplete_markers")
                raise ValueError("verification")
            result = docker("rm", identity, check=False, timeout=remaining("remove"))
            if result.returncode:
                raise ValueError("remove")
            removed = True
            record["cleanup"] = "removed"
            remaining()
            return
        except subprocess.TimeoutExpired as exc:
            record["reason"] = "timeout"
            if record["phase"] in ("start", "logs") and exc.stdout:
                record["last_marker"] = _native_progress(exc.stdout)
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        finally:
            # On failure only, collect evidence before forced cleanup. Neither
            # diagnostics nor removal can grant more time or trigger a retry.
            if not removed:
                identity = identity or _container_id(cid)
                if identity:
                    record["cleanup"] = "unconfirmed"
                    if record["phase"] == "wait" and "exit_code" not in record:
                        try:
                            _inspect_failed_wait(identity, record)
                        except (OSError, ValueError, subprocess.SubprocessError):
                            record["diagnostic_error"] = True
                    try:
                        cleanup = docker("rm", "-f", identity, check=False, timeout=10)
                        if not cleanup.returncode:
                            record["cleanup"] = "removed"
                    except (OSError, ValueError, subprocess.SubprocessError):
                        pass
        raise NativeProbeError(record) from None


def check_native_modules(worker, failure_output):
    for module in NATIVE_MODULES:
        try:
            check_native(worker, module)
        except NativeProbeError as exc:
            # Record the first failure before outer cleanup can obscure it.
            if failure_output is not None:
                with failure_output.open("x", encoding="utf-8") as stream:
                    json.dump(exc.record, stream, indent=2)
                    stream.write("\n")
            raise


def verify(prefix, failure_output=None):
    api, worker, attempt = f"{prefix}:api", f"{prefix}:worker", f"{prefix}:managed-attempt"
    databases = [f"{prefix}-db-{i}" for i in range(3)]
    database = databases[0]
    service, replica = f"{prefix}-api", f"{prefix}-replica"
    checked = []
    images = {}
    try:
        for role, image in (("api", api), ("worker", worker), ("managed-attempt", attempt)):
            docker("build", "--platform", "linux/amd64", "--target", role, "-t", image, str(BACKEND),
                   capture=False, timeout=300)
            meta = json.loads(docker("image", "inspect", image).stdout)[0]
            packages = json.loads(docker("run", "--rm", "--network", "none", *SANDBOX, "--entrypoint", "python",
                                         image, "-c", """
import json
from importlib.metadata import distributions
print(json.dumps(sorted([
    {"name": d.metadata["Name"], "version": d.version,
     "license_expression": d.metadata.get("License-Expression")}
    for d in distributions() if d.metadata.get("Name")
], key=lambda p: p["name"].lower())))
""").stdout)
            images[role] = {"config_digest": meta["Id"], "os": meta["Os"], "architecture": meta["Architecture"],
                            "layer_diff_ids": meta["RootFS"]["Layers"], "registry_digests": meta.get("RepoDigests") or [],
                            "python_components": packages}
        image_bytes = int(docker("image", "inspect", "--format", "{{.Size}}", api).stdout)
        for image in (api, worker, attempt):
            docker("run", "--rm", "--network", "none", *SANDBOX, "--entrypoint", "python", image, "-c", """
import os, platform, ssl, stat, subprocess, sys
from pathlib import Path
assert sys.version_info[:3] == (3, 11, 17) and platform.machine() == "x86_64"
assert os.geteuid() == 10001 and os.environ["PYTHON_DOTENV_DISABLED"] == "1"
assert tuple(map(int, ssl.OPENSSL_VERSION.split()[1].split("."))) >= (3, 5, 10)
assert subprocess.check_output(
    ["dpkg-query", "--show", "-f=${Version}\\n", "libc6", "libc-bin"], text=True,
).splitlines() == ["2.41-12+deb13u6", "2.41-12+deb13u6"]
assert not any(Path(p).exists() for p in (".env", "tests", "scripts", "credentials.json"))
for path in Path("/usr").rglob("*"):
    mode = path.lstat().st_mode
    assert not (stat.S_ISREG(mode) and mode & (stat.S_ISUID | stat.S_ISGID)), path
for name in ("infocmp", "mount", "umount", "nsenter"):
    path = Path("/usr/bin") / name
    assert not os.access(path, os.X_OK), path
""")
        checked.append("immutable_python_and_nonroot_image")
        checked.append("openssl_security_update_active")
        checked.append("debian_glibc_security_update_active")
        checked.append("no_setid_executables_and_unused_helpers_restricted")

        env = {"MONGO_URL": "mongodb://127.0.0.1:1", "DB_NAME": "linearopt_007_smoke",
               "CORS_ORIGINS": ORIGIN, "CLERK_AUTHORIZED_PARTIES": ORIGIN}
        for key, value, error in [
            ("WORKER_ENABLED", "true", "Managed API requires a separate worker"),
            ("REQUIRE_ADMIN_MFA", "false", "Managed API requires administrator MFA"),
            ("CORS_ORIGINS", "*", "Managed API requires explicit matching HTTPS origins"),
            ("CLERK_AUTHORIZED_PARTIES", "https://other.example.invalid", "Managed API requires explicit matching HTTPS origins"),
            ("ALLOW_FAILURE_INJECTION", "true", "Managed runtimes require failure injection disabled"),
        ]:
            check_rejection(api, {**env, key: value}, error)
        check_rejection(worker, {}, "Hard job isolation is unavailable; worker startup blocked")
        check_rejection(worker, {"LINEAROPT_EXECUTION_MODE": "supervised"}, "Managed worker requires delegated job isolation")
        check_rejection(worker, {"CLERK_SECRET_KEY": "synthetic-runtime-marker"}, "Managed worker must not receive a Clerk secret")
        check_rejection(attempt, {}, "Hard job isolation is unavailable; managed attempt blocked", str(uuid4()))
        checked.append("managed_roles_fail_closed_before_database_io")

        check_native_modules(worker, failure_output)
        checked.append("native_solvers_and_independent_primal_check")
        envelope = json.loads(docker(
            "run", "--rm", "--network", "none", "--memory", "2g", "--cpus", "1", *SANDBOX,
            "-e", "PYTHONPATH=/app", "--mount", f"type=bind,source={BACKEND / 'scripts'},target=/tool,readonly",
            worker, "python", "/tool/probe_managed_envelope.py").stdout)
        checked.append("verified_buffered_http_envelope")

        docker("network", "create", "--internal", prefix)
        for member in databases:
            docker("run", "-d", "--name", member, "--network", prefix, "--tmpfs", "/data/db",
                   "--tmpfs", "/data/configdb", "--memory", "768m", MONGO,
                   "--bind_ip_all", "--replSet", "task007", "--wiredTigerCacheSizeGB", "0.25")
        for member in databases:
            wait_for(lambda: docker("exec", member, "mongosh", "--quiet", "--eval",
                                    "quit(db.adminCommand({ping:1}).ok === 1 ? 0 : 1)", check=False), "MongoDB")
        members = [{"_id": i, "host": f"{member}:27017", "priority": 2 if i == 0 else 1}
                   for i, member in enumerate(databases)]
        docker("exec", database, "mongosh", "--quiet", "--eval",
               f"quit(rs.initiate({{_id:'task007',members:{json.dumps(members)}}}).ok === 1 ? 0 : 1)")
        wait_for(lambda: docker("exec", database, "mongosh", "--quiet", "--eval",
                                "quit(db.adminCommand({hello:1}).isWritablePrimary ? 0 : 1)", check=False),
                 "MongoDB replica-set primary")
        checked.append("mongodb_three_member_replica_set_started")
        seeds = ",".join(f"{member}:27017" for member in databases)
        started = time.monotonic()
        for name in (service, replica):
            docker("run", "-d", "--name", name, "--network", prefix, *SANDBOX,
                   "-e", f"MONGO_URL=mongodb://{seeds}/?replicaSet=task007", "-e", "DB_NAME=linearopt_007_smoke",
                   "-e", f"CORS_ORIGINS={ORIGIN}", "-e", f"CLERK_AUTHORIZED_PARTIES={ORIGIN}", api)
        request = """
import json, urllib.request, urllib.error
def call(path, expected, method='GET', headers=None):
    try:
        response = urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8080'+path,
                                          method=method, headers=headers or {}), timeout=3)
    except urllib.error.HTTPError as error:
        response = error
    assert response.code==expected, (path,response.code)
    return response
assert json.load(call('/api/live',200)) == {'status':'ok'}
assert call('/api/health',200).headers['Cache-Control']=='private, no-store'
call('/api/ready',503)
call('/api/jobs',503)
assert json.load(call('/api/clerk/config',200)) == {'enabled':False,'publishable_key':'','proxy_url':''}
headers = {'Origin':'https://app.example.invalid','Access-Control-Request-Method':'GET'}
assert call('/api/jobs',200,'OPTIONS',headers).headers['Access-Control-Allow-Origin']==headers['Origin']
headers['Origin']='https://other.example.invalid'
assert 'Access-Control-Allow-Origin' not in call('/api/jobs',400,'OPTIONS',headers).headers
"""
        wait_for(lambda: docker("exec", service, "python", "-c", request, check=False), "API smoke checks")
        wait_for(lambda: docker("exec", replica, "python", "-c", request, check=False), "Overlapping API replica")
        startup_s = round(time.monotonic() - started, 3)
        checked.append("api_health_readiness_auth_and_exact_cors")
        docker("stop", "-t", "10", service)
        exit_code = int(docker("inspect", "--format", "{{.State.ExitCode}}", service).stdout)
        if exit_code not in (0, 143):
            raise RuntimeError(f"Unexpected API shutdown exit code {exit_code}")
        checked.append("api_term_without_kill")
        docker("exec", replica, "python", "-c", request)
        checked.append("api_replica_survived_peer_shutdown")
        mongo_check = """
import os, sys
from pymongo import MongoClient
from pymongo.write_concern import WriteConcern
with MongoClient(os.environ['MONGO_URL'], serverSelectionTimeoutMS=3000) as client:
    hello = client.admin.command('hello')
    assert (hello['primary'].split(':')[0] == sys.argv[1]) == (sys.argv[2] == 'before')
    coll = client[os.environ['DB_NAME']].preflight.with_options(write_concern=WriteConcern(w='majority', j=True))
    if sys.argv[2] == 'after':
        assert coll.find_one({'_id': 'before'}) == {'_id': 'before'}
    coll.replace_one({'_id': sys.argv[2]}, {'_id': sys.argv[2]}, upsert=True)
"""
        docker("exec", replica, "python", "-c", mongo_check, database, "before")
        failover_start = time.monotonic()
        # Only the run-owned primary is stopped. A surviving majority must elect
        # a different primary and honor both the pre-election and post-election writes.
        docker("stop", "-t", "10", database)
        wait_for(lambda: docker("exec", replica, "python", "-c", mongo_check, database, "after", check=False),
                 "MongoDB majority after primary replacement")
        docker("exec", replica, "python", "-c", request)
        failover_s = round(time.monotonic() - failover_start, 3)
        checked.append("live_api_survived_mongodb_primary_loss_with_majority_writes")
        source = subprocess.check_output(["git", "rev-parse", "HEAD", "HEAD^{tree}"],
                                         cwd=BACKEND, text=True).splitlines()
        return {"status": "PASS", "checks": checked, "source_sha": source[0], "source_tree": source[1],
                "images": images, "api_start_and_probe_s": startup_s,
                "api_exit_code": exit_code, "api_image_bytes": image_bytes, "http_envelope": envelope,
                "mongodb_primary_replacement_s": failover_s,
                "containment": "managed_worker_refused_without_delegation"}
    finally:
        docker("rm", "-f", service, replica, *databases, check=False)
        docker("network", "rm", prefix, check=False)
        docker("image", "rm", api, worker, attempt, check=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--failure-output", type=Path)
    args = parser.parse_args()
    if args.failure_output and args.output.resolve() == args.failure_output.resolve():
        parser.error("Success and failure receipts must be separate")
    if args.output.exists() or (args.failure_output and args.failure_output.exists()):
        parser.error("Refusing to overwrite a managed image receipt")
    receipt = verify("linearopt-007-" + uuid4().hex[:12], args.failure_output)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(receipt, output, indent=2)
        output.write("\n")
    print(json.dumps(receipt))


if __name__ == "__main__":
    main()
