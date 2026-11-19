"""Probe: smallest per-process virtual-memory cap at which each native solver still runs."""
import multiprocessing as mp
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from optimization import hub  # noqa: E402
from optimization.canonical import ProblemIn, canonicalize  # noqa: E402
from optimization.solver_process import SolverMailbox  # noqa: E402

if __name__ == "__main__":
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 6000}],
                                parts=[{"code": "A", "length_mm": 1250, "quantity": 8}, {"code": "B", "length_mm": 830, "quantity": 12}],
                                objectives=["stock_count"]))
    ctx = mp.get_context("spawn")
    for mb in [int(x) for x in sys.argv[1:]]:
        for key in ["ortools", "highs", "exact"]:
            with TemporaryDirectory() as temporary:
                mailbox = SolverMailbox(Path(temporary) / "solver.json")
                process = ctx.Process(target=hub._child, args=(key, cp, 5, None, None, mailbox, mb))
                process.start()
                process.join(30)
                if process.is_alive():
                    process.kill()
                    process.join(2)
                try:
                    _, outcome, reply = mailbox.read()
                    print(mb, key, outcome, reply["status"] if outcome == "ok" else reply["reason"])
                except (OSError, ValueError):
                    print(mb, key, "no valid result, exit", process.exitcode)
