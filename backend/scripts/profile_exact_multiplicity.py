"""Standalone TASK 015 paired benchmark; Linux, fresh processes, no native solvers.

Example: python backend/scripts/profile_exact_multiplicity.py --budget 5 --repeat 2
         --variant baseline --variant full --output task015.jsonl
Run on the repository's qualified container for acceptance; local results are
research evidence only. See docs/TASK_015_MULTIPLICITY_RESEARCH.md.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import resource
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from optimization import exact_engine, exact_multiplicity, physical, verifier
from optimization.canonical import ProblemIn, canonicalize, objective_key

# Development cases were used during prototype investigation. Held-out cases
# were fixed before running the final paired matrix, not after viewing results.
DEV = {
    "repeat-2": ([7,4], [10000,12000], [(12,None,1)], ["stock_count","distinct_patterns"]),
    "repeat-3": ([6,4,3], [3000,5000,6000], [(10,None,1)], ["stock_count","distinct_patterns"]),
    "repeat-4": ([6,5,3,2], [3000,3000,3000,3000], [(10,None,1)], ["stock_count","distinct_patterns"]),
    "scarce-cost": ([7,5], [5000,3000], [(10,None,6),(9,2000,4)], ["stock_count","material_cost"]),
    "close-fill": ([51,49,25], [10000,10001,10002], [(100,None,1)], ["stock_count","distinct_patterns"]),
    "mixed-cost": ([6,4,3], [5000,1000,2000], [(10,None,1),(11,500,0)], ["stock_count","material_cost","distinct_patterns"]),
}
HOLDOUT = {
    "held-three": ([8,5,3], [1700,3300,4100], [(13,None,1)], ["stock_count","distinct_patterns"]),
    "held-short-long": ([9,6,4], [2100,1500,3000], [(15,350,4),(12,None,3)], ["material_cost","stock_count","total_stock_length"]),
    "held-distinct": ([5,4,2], [2500,3700,4900], [(11,None,2)], ["distinct_patterns","stock_count"]),
    "held-near-fill": ([47,31,22,19], [4600,1700,2900,2100], [(100,None,1)], ["stock_count","scrap_length","distinct_patterns"]),
    "held-scarce": ([11,7,5], [1400,2600,1900], [(18,800,3),(13,None,2)], ["stock_count","material_cost"]),
    "held-scrap": ([8,5,3,2], [1600,2400,3100,1700], [(14,None,3),(11,None,2)], ["scrap_length","material_cost","stock_count"]),
}
EXTRA = {"large-admission-300": None, "large-admission-600": None, "large-admission-1800": None}
CASES = {**DEV, **HOLDOUT, **EXTRA}
VARIANTS = ("baseline", "basic", "no-interval", "full", "fallback")


def fixture(name):
    if name in EXTRA:
        n, total = {"large-admission-300": (300,50000), "large-admission-600": (600,100000),
                    "large-admission-1800": (1800,200000)}[name]
        return canonicalize(ProblemIn(stocks=[dict(code="S", length_mm=1000, unit_cost=1)],
            parts=[dict(code=f"P{i}", length_mm=200+i%301, quantity=total//n+int(i<total%n)) for i in range(n)],
            objectives=["stock_count","scrap_length"]))
    ls, qs, stock, obj = CASES[name]
    rules = {"min_remnant_mm": 2} if name == "held-scrap" else {}
    return canonicalize(ProblemIn(stocks=[dict(code=f"S{i}", length_mm=l, quantity=q, unit_cost=c)
        for i,(l,q,c) in enumerate(stock)], parts=[dict(code=f"P{i}", length_mm=l, quantity=q)
        for i,(l,q) in enumerate(zip(ls,qs))], objectives=obj, rules=rules))


def file_sha(module):
    return hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()


def read_cgroup(name):
    try:
        return (Path("/sys/fs/cgroup") / name).read_text().strip()
    except OSError:
        return None


def measure(case, variant, budget, cpu, warm):
    os.sched_setaffinity(0, {cpu})
    # Historical TASK 006B standalone process address-space boundary. This
    # is a local limit, not delegated cgroup v2 production acceptance.
    resource.setrlimit(resource.RLIMIT_AS, (768*1024**2, 768*1024**2))
    cp = fixture(case)
    initial = exact_engine.construct(cp) if warm else None
    t0, c0 = time.monotonic(), time.process_time()
    if variant == "baseline":
        r = exact_engine.solve(cp, budget, initial)
    elif variant == "fallback":
        r = exact_multiplicity.solve_with_fallback(cp, budget, initial)
    else:
        kw = {"strong_bounds": False, "tighten": False, "interval_bounds": False} if variant == "basic" else {"interval_bounds": False} if variant == "no-interval" else {}
        r = exact_multiplicity.solve(cp, budget, initial, **kw)
    elapsed, cpu_s = time.monotonic()-t0, time.process_time()-c0
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    report = None
    verify_started = time.monotonic()
    if "plan" in r:
        plan = {"units":"0.01mm","patterns":[dict(stock=cp["stocks"][si]["code"], repetitions=q,
                segments=physical.layout(cp,si,a)) for si,a,q in r["plan"]]}
        report = verifier.verify_plan(cp, plan)
        if not report["valid"]:
            raise AssertionError(report["errors"])
    result = {k:v for k,v in r.items() if k != "plan"}
    import pydantic
    return dict(case=case, corpus="held-out" if case in HOLDOUT else "development" if case in DEV else "admission",
        variant=variant, budget_s=budget, warm=warm, canonical_hash=cp["hash"],
        objectives=cp["objectives"], types=len(cp["parts"]), pieces=sum(p["d"] for p in cp["parts"]),
        verified=report["valid"] if report else None,
        objective_key=list(objective_key(cp["objectives"], report["objective_values"])) if report else None,
        objective_values=report["objective_values"] if report else None,
        solve_wall_s=elapsed, solve_cpu_s=cpu_s, peak_rss_mib=rss,
        verification_s=time.monotonic()-verify_started,
        python=sys.version.split()[0], pydantic=pydantic.__version__, platform=platform.platform(),
        cpu_affinity=list(os.sched_getaffinity(0)), cpu_max=read_cgroup("cpu.max"), memory_max=read_cgroup("memory.max"),
        address_space_limit=resource.getrlimit(resource.RLIMIT_AS)[0], baseline_sha256=file_sha(exact_engine),
        candidate_sha256=file_sha(exact_multiplicity), result=result)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--case", action="append", choices=CASES)
    p.add_argument("--budget", type=float, required=True)
    p.add_argument("--repeat", type=int, default=2)
    p.add_argument("--variant", action="append", choices=VARIANTS)
    p.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    p.add_argument("--warm", action="store_true")
    p.add_argument("--output", type=Path)
    p.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = p.parse_args()
    if args.child:
        print(json.dumps(measure(args.case[0], args.variant[0], args.budget, args.cpu,args.warm)))
        return
    if not args.output:
        p.error("--output required")
    if args.budget <= 0 or args.repeat < 1:
        p.error("positive budget and repeat required")
    variants = args.variant or ["baseline", "full"]
    cases = args.case or [*DEV,*HOLDOUT]
    with args.output.open("x", encoding="utf8") as out:
        for rep in range(args.repeat):
            for case in cases:
                for variant in variants if rep%2==0 else variants[::-1]:
                    cmd = [sys.executable, str(Path(__file__).resolve()), "--child", "--case",case,"--variant",variant,
                           "--budget",str(args.budget),"--cpu",str(args.cpu)] + (["--warm"] if args.warm else [])
                    try:
                        run = subprocess.run(cmd, capture_output=True, text=True, timeout=args.budget+8)
                        if run.returncode:
                            row = dict(case=case, variant=variant, budget_s=args.budget, error=run.stderr[-3000:],returncode=run.returncode)
                        else:
                            row = json.loads(run.stdout)
                    except subprocess.TimeoutExpired:
                        row = dict(case=case, variant=variant, budget_s=args.budget, error="outer_timeout")
                    row["repeat"] = rep+1
                    out.write(json.dumps(row)+"\n"); out.flush()
                    print(rep+1, case, variant, row.get("objective_key"), row.get("result",{}).get("status"), flush=True)

if __name__ == "__main__":
    main()
