"""Persistent isolated native solver test process; credentials never enter its environment."""
import importlib
import os
import resource
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def run(connection, solver, parent_pid):
    from execution_process import arm_parent_death
    from optimization.hub import SOLVER_MEMORY_MB, SOLVERS
    arm_parent_death(parent_pid)
    resource.setrlimit(resource.RLIMIT_AS, (SOLVER_MEMORY_MB[solver] * 1024**2,) * 2)
    module = importlib.import_module(SOLVERS[solver]["module"])
    from optimization.exact_engine import construct
    try:
        while True:
            problem = connection.recv()
            if problem is None:
                usage = resource.getrusage(resource.RUSAGE_SELF)
                connection.send({"peak_rss_bytes": usage.ru_maxrss * 1024, "cpu_s": usage.ru_utime + usage.ru_stime})
                return
            try:
                connection.send(module.solve(problem, 3, construct(problem)))
            except Exception as exc:
                connection.send({"status": "test_process_error", "error_type": type(exc).__name__})
    finally:
        connection.close()
