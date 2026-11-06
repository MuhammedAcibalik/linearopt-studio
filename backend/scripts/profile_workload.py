"""Reproducible profile of the reported 30-type / ~1,635-piece workload. Writes JSON evidence to docs/profiles/."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from optimization import hub  # noqa: E402
from optimization.canonical import ProblemIn, canonicalize  # noqa: E402
from optimization.patterns import PatternLimit, enumerate_patterns  # noqa: E402


def workload(objectives):
    parts = [{"code": f"P{i}", "length_mm": 300 + i * 37, "quantity": 40 + i} for i in range(30)]
    return canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": 6000}, {"code": "S2", "length_mm": 6500}], parts=parts,
                                  rules={"kerf_mm": 3}, objectives=objectives))


if __name__ == "__main__":
    out = Path(__file__).resolve().parents[2] / "docs" / "profiles"
    out.mkdir(parents=True, exist_ok=True)
    mode = sys.argv[1] if len(sys.argv) > 1 else "portfolio"
    limit = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    for objs in (["stock_count", "scrap_length"], ["stock_count"]):
        cp = workload(objs)
        t = time.monotonic()
        try:
            npat = len(enumerate_patterns(cp, 20000))
        except PatternLimit:
            npat = ">20000"
        enum_s = round(time.monotonic() - t, 3)
        res = hub.run(cp, mode=mode, time_limit=limit)
        rec = {"objectives": objs, "mode": mode, "time_limit_s": limit, "pieces": sum(p["d"] for p in cp["parts"]),
               "part_types": len(cp["parts"]), "feasible_patterns": npat, "pattern_enumeration_s": enum_s,
               "status": res["status"], "best_solver": res.get("best_solver"), "objective_vector": res.get("objective_vector"),
               "bounds": res.get("bounds"), "certified_bounds": res.get("certified_bounds"), "proof_basis": res.get("proof_basis"),
               "timings": res.get("timings"), "strategy": res.get("strategy", {}).get("rationale"),
               "attempts": [{k: a.get(k) for k in ("solver", "outcome", "duration_s", "peak_rss_mb", "cpu_s", "memory_cap_mb",
                                                   "model", "nodes", "first_feasible_s", "lower_bound", "lp_bound", "objective",
                                                   "verified", "reason", "error")} for a in res["attempts"]]}
        name = f"workload_1635_{mode}_{'_'.join(objs)}.json"
        (out / name).write_text(json.dumps(rec, indent=2))
        print(json.dumps({k: rec[k] for k in ("objectives", "status", "best_solver", "bounds", "certified_bounds", "timings")}))
        for a in rec["attempts"]:
            print("  ", a["solver"], a["outcome"], a["duration_s"], "rss", a["peak_rss_mb"], "model", a["model"], "obj", a["objective"], "lb", a["lower_bound"])
