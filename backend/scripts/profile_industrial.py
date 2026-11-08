"""Bounded cProfile evidence for a synthetic industrial fixture; no application DB."""
import argparse
import cProfile
import importlib
import json
import os
from pathlib import Path
import pstats
import sys

sys.path.insert(0, os.environ.get("LINEAROPT_BENCHMARK_BACKEND", str(Path(__file__).resolve().parents[1])))
from benchmark_industrial import portfolio
from optimization import exact_engine, hub
from optimization.canonical import canonicalize


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--solver", choices=["exact", "cg"], required=True)
    p.add_argument("--case", default="stress_1635_stock_count_scrap_length")
    p.add_argument("--seconds", type=float, default=3)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    cp = canonicalize(next(problem for name, problem, _ in portfolio() if name == args.case))
    mod = importlib.import_module("optimization.exact_engine" if args.solver == "exact" else "optimization.adapter_cg")
    inc = exact_engine.construct(cp)
    pr = cProfile.Profile()
    try:
        result = pr.runcall(mod.solve, cp, args.seconds, inc)
    except Exception as exc:
        result = {"status": "error", "error": type(exc).__name__ + ": " + str(exc)}
    report = hub._evaluate(cp, result["plan"])[1] if result.get("plan") else None
    stats = pstats.Stats(pr)
    rows = sorted(stats.stats.items(), key=lambda kv: -kv[1][3])[:30]
    evidence = {"solver": args.solver, "case": args.case, "hash": cp["hash"], "budget_s": args.seconds,
        "status": result.get("status"), "error": result.get("error"), "verified": report and report["valid"],
        "values": report and report["objective_values"], "nodes": result.get("nodes"), "model": result.get("model"),
        "profile_total_s": stats.total_tt,
        "hotspots": [{"file": Path(key[0]).name, "line": key[1], "function": key[2], "calls": value[1],
                      "self_s": value[2], "cumulative_s": value[3]} for key, value in rows]}
    args.output.write_text(json.dumps(evidence, indent=2) + "\n")
    print(args.solver, args.case, result.get("status"), stats.total_tt)
