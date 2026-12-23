"""Trusted pre-solver gate: no native solver import before cgroup attachment."""
import os
import sys


if __name__ == "__main__":
    module, input_path, output_path, gate, parent_pid = sys.argv[1:]
    # Reading a large input before migration would charge its pages to the
    # worker. A dead supervisor closes the only writer and yields EOF here.
    if os.read(int(gate), 1) != b"G":
        raise SystemExit(70)
    os.close(int(gate))
    import importlib
    from execution_process import arm_parent_death

    arm_parent_death(int(parent_pid), whole_group=True)
    sys.argv = [module, input_path, output_path]
    raise SystemExit(importlib.import_module(module).main())
