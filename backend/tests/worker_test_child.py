"""Controlled real-process fault fixture. No production route/config selects it."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from execution_child import bootstrap


def main():
    input_path, output_path = map(Path, sys.argv[1:])
    payload = json.loads(input_path.read_text())
    event = bootstrap(payload)  # Same parent-death, memory limit and watchdog as the real Hub process.
    controls = payload.get("inject_failures") or {}
    event({"stage": controls.get("test_stage", "RUNNING"), "message": "Controlled synthetic execution"})
    tree = 'import subprocess,sys,time; subprocess.Popen([sys.executable,"-c","import time; time.sleep(120)"]); time.sleep(120)'
    subprocess.Popen([sys.executable, "-c", tree], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    action = controls.get("test_action", "hold")
    if action == "crash":
        time.sleep(0.2)
        os._exit(19)
    try:
        if action == "memory":
            bytearray(1024 * 1024 * 1024)
        elif action == "gate":
            gate = Path(controls["test_gate"])
            while not gate.exists():
                time.sleep(0.02)
        else:
            time.sleep(120)
        outcome = {"result": {"status": "UNKNOWN"}}
    except MemoryError:
        outcome = {"infrastructure_error": "MemoryError"}
    output_path.write_text(json.dumps(outcome))


if __name__ == "__main__":
    main()
