"""Trusted pre-solver gate: no native solver import before cgroup attachment."""
import importlib
import json
import os
from pathlib import Path
import sys

from execution_process import arm_parent_death


if __name__ == "__main__":
    module, input_path, output_path, gate = sys.argv[1:]
    payload = json.loads(Path(input_path).read_text())
    arm_parent_death(payload["parent_pid"], whole_group=True)
    if os.read(int(gate), 1) != b"G":
        raise SystemExit(70)
    os.close(int(gate))
    sys.argv = [module, input_path, output_path]
    raise SystemExit(importlib.import_module(module).main())
