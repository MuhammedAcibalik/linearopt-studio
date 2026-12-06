"""Freeze P04 inputs and collect per-process Hub or Worker measurements."""
import argparse
from decimal import Decimal
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import sys


P03_MATRIX = "59a5a8dda7897ca9b1b39dfbd4125e3d88c0e01864a2e7dcdf0fa4f800499414"
P02_MATRIX = "158d184fab2f2ee30cab2426e772666e9e5fc45b7634f32c4dafb28c80ab73f9"
SPECS = (
    ("p04-development", "purchase-many-lots", 48127, 288, 36, 14_400, 48, 2, ("material_cost", "stock_count", "scrap_length")),
    ("p04-development", "repeat-high-quantity", 48138, 810, 6, 81_000, 2, 1, ("stock_count",)),
    ("p04-development", "material-prefix", 48149, 420, 30, 21_000, 3, 3, ("material_cost", "total_stock_length", "stock_count")),
    ("p04-held-out", "mono-batch", 50211, 880, 8, 120_000, 1, 1, ("stock_count",)),
    ("p04-held-out", "finite-assembly", 50229, 320, 40, 15_500, 56, 2, ("material_cost", "stock_count", "distinct_patterns")),
    ("p04-held-out", "separated-short", 50253, 264, 66, 25_395, 16, 3, ("material_cost", "total_stock_length", "stock_count")),
    ("p04-held-out", "remnant-orders", 50287, 470, 117, 28_000, 6, 2, ("stock_count", "reusable_remnant")),
)


def write_json(path, value):
    path.write_bytes((json.dumps(value, sort_keys=True, indent=2) + "\n").encode())


def fixture(spec):
    group, name, seed, rows, classes, pieces, offers, materials, objectives = spec
    rng = Random(seed)
    lengths = rng.sample(range(245, 2923, 7), classes)
    demands = [pieces // rows + int(i < pieces % rows) for i in range(rows)]
    rng.shuffle(demands)
    parts = [dict(code=f"P{i:04}", material=f"M{i % materials}",
                  length_mm=lengths[(i // materials) % classes], quantity=d)
             for i, d in enumerate(demands)]
    stocks = [dict(code=f"L{i:03}", material=f"M{i % materials}",
                   length_mm=5800 + 4 * i, quantity=pieces // (2 * offers) if i + materials < offers else None,
                   unit_cost=110 + i % 17) for i in range(offers)]
    problem = dict(parts=parts, stocks=stocks, objectives=list(objectives), currency="TRY",
                   rules=dict(kerf_mm=3.4, head_trim_mm=8, tail_trim_mm=11, min_remnant_mm=200))
    return dict(id=name, group=group, mode="exact", time_limit_s=30, qualified_budgets=[5, 30, 120],
                seed=seed, problem=problem)


def freeze(p03, p02, output):
    for source, expected in ((p03, P03_MATRIX), (p02, P02_MATRIX)):
        assert sha256(source.read_bytes()).hexdigest() == expected
    write_json(output, {"format": "lo-p04-matrix/1", "p02_sha256": P02_MATRIX, "p03_sha256": P03_MATRIX,
                        "cases": [fixture(spec) for spec in SPECS]})


def raw_problem(cp):
    """Reconstruct exact decimal inputs for the Hub-lane wide ablations."""
    def units(value):
        return str(Decimal(value) / cp["scale"])

    return {
        "parts": [{"code": p["code"], "material": p["material"], "length_mm": units(p["l"]),
                   "quantity": p["d"]} for p in cp["parts"]],
        "stocks": [{"code": s["code"], "material": s["material"], "length_mm": units(s["L"]),
                    "quantity": s["avail"], "unit_cost": str(Decimal(s["cost"]) / 100)} for s in cp["stocks"]],
        "rules": dict(zip(("kerf_mm", "head_trim_mm", "tail_trim_mm", "min_remnant_mm"),
                          [units(cp["rules"][key]) for key in ("k", "h", "t", "rmin")])),
        "constraints": [{"type": key, "value": value} for key, value in cp["constraints"].items()],
        "objectives": cp["objectives"], "currency": cp["currency"],
    }


def run(args):
    sys.path[:0] = [str(args.source), str(args.source / "scripts"), str(args.p03_scripts)]
    from benchmark_p03 import cgroup_snapshot, measured
    from profile_certified_gap import fixture_006c
    from profile_exact_engine import measure
    from execution_process import arm_subreaper

    caps = cgroup_snapshot()
    assert (caps.get("cpu.max"), caps.get("memory.max"), caps.get("memory.swap.max")) == (
        "400000 100000", "9663676416", "0")
    for file, expected in ((args.p03_matrix, P03_MATRIX), (args.p04_matrix, args.frozen_hash)):
        assert sha256(file.read_bytes()).hexdigest() == expected
    if args.scope == "execution":
        arm_subreaper()
        assert args.name in ("held-cost-1800", "mill-1800x200k")
        receipt = measure(args.name, args.budget, args.order, canonical=fixture_006c(args.name))
    else:
        subfeatures = {"P": {"proof"}, "R": {"routing"}, "S": {"anytime"}, "I": {"sparse"}}
        if args.arm in subfeatures:
            from optimization import hub

            hub.run = partial(hub.run, research_features=frozenset(subfeatures[args.arm]))
        cases = [row for matrix in (args.p03_matrix, args.p04_matrix)
                 for row in json.loads(matrix.read_bytes())["cases"] if row["id"] == args.name]
        if args.name == "stocks200cost":
            cases.append({"id": args.name, "mode": "portfolio", "qualified_budgets": [30],
                          "problem": json.loads(args.stocks.read_bytes())["raw"]})
        if args.name in ("held-cost-1800", "mill-1800x200k"):
            cp = fixture_006c(args.name)
            raw = raw_problem(cp)
            from optimization.canonical import ProblemIn, canonicalize

            assert canonicalize(ProblemIn.model_validate(raw)) == cp
            cases.append({"id": args.name, "mode": "exact", "qualified_budgets": [30], "problem": raw})
        assert len(cases) == 1 and args.budget in cases[0]["qualified_budgets"]
        receipt = measured(cases[0], args.arm, args.budget, instrument=args.scope == "profile",
                           solvers=["exact", "highs"] if args.name == "stocks200cost" else None)
    receipt.update(source_sha=args.revision, scope=args.scope, arm=args.arm, order=args.order,
                   budget_s=args.budget, case=args.name, cgroup_after=cgroup_snapshot())
    write_json(args.output, receipt)
    print(args.arm, args.name, args.budget, args.order,
          receipt.get("hub_wall_s", receipt.get("wall_s")), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze", action="store_true")
    for option in ("p02-matrix", "p03-matrix", "p04-matrix", "p03-scripts", "stocks", "source", "output"):
        parser.add_argument("--" + option, type=Path)
    parser.add_argument("--arm")
    parser.add_argument("--scope", default="hub", choices=("hub", "execution", "profile"))
    parser.add_argument("--name")
    parser.add_argument("--budget", type=int)
    parser.add_argument("--order", type=int)
    parser.add_argument("--revision")
    parser.add_argument("--frozen-hash")
    args = parser.parse_args()
    if args.freeze:
        freeze(args.p03_matrix, args.p02_matrix, args.output)
    else:
        run(args)


if __name__ == "__main__":
    main()
