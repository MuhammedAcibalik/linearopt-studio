"""Probe: smallest per-process virtual-memory cap at which each native solver still runs."""
import multiprocessing as mp
import queue
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from optimization import hub  # noqa: E402
from optimization.canonical import ProblemIn, canonicalize  # noqa: E402

if __name__ == "__main__":
    cp = canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 6000}],
                                parts=[{"code": "A", "length_mm": 1250, "quantity": 8}, {"code": "B", "length_mm": 830, "quantity": 12}],
                                objectives=["stock_count"]))
    ctx = mp.get_context("spawn")
    for mb in [int(x) for x in sys.argv[1:]]:
        for key in ["ortools", "highs", "exact"]:
            q = ctx.Queue()
            p = ctx.Process(target=hub._child, args=(key, cp, 5, None, None, q, mb))
            p.start()
            p.join(30)
            try:
                r = q.get(timeout=2)
                print(mb, key, r[1], r[2] if r[1] != "ok" else r[2]["status"])
            except queue.Empty:
                print(mb, key, "no result, exit", p.exitcode)
