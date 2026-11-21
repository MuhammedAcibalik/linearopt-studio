"""Synthetic provider-only probe. Build and execute only in approved staging."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time


def emit(event):
    print(json.dumps({"event": event, "pid": os.getpid(), "monotonic_ns": time.monotonic_ns()}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("baseline", "wait", "supervisor-kill", "oom", "child"))
    args = parser.parse_args()
    if os.environ.get("LINEAROPT_SYNTHETIC_PROBE") != "true" or os.environ.get("CLOUD_RUN_TASK_COUNT") != "1":
        return 2
    if args.mode == "child":
        for _ in range(120):
            emit("child-heartbeat")
            time.sleep(1)
        return 4
    if args.mode == "baseline":
        emit("baseline")
        return 0
    if args.mode == "oom":
        # A fixed, bounded synthetic allocation. Require the intended small limit.
        try:
            cap = int(Path("/sys/fs/cgroup/memory.max").read_text().strip())
        except (OSError, ValueError):
            emit("memory-limit-unavailable")
            return 2
        if not 128 * 1024**2 <= cap <= 512 * 1024**2:
            emit("memory-limit-outside-probe-range")
            return 2
        blocks = []
        for _ in range(cap // (16 * 1024**2) + 2):
            blocks.append(bytearray(b"a" * (16 * 1024**2)))
            emit("allocation")
            time.sleep(.05)
        return 4

    child = subprocess.Popen([sys.executable, "-u", __file__, "child"], start_new_session=True)
    emit("supervisor-started")
    if args.mode == "supervisor-kill":
        time.sleep(2)
        emit("supervisor-kill")
        os.kill(os.getpid(), signal.SIGKILL)
    # Termination is observed by the provider and an independent log reader.
    return child.wait(timeout=125)


if __name__ == "__main__":
    raise SystemExit(main())
