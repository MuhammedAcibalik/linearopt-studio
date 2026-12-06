"""Freeze the purchase qualification inputs before engineering experiments."""
import argparse
from hashlib import sha256
from pathlib import Path
from random import Random
import json


BASELINE = "da93e34e1b28ae56621304bec650eeb3ac4e66e2"
TREE = "957cd7cf8597940a8a4222cabab9f6766b8ad23c"
FROZEN = {
    "case-matrix.json": "158d184fab2f2ee30cab2426e772666e9e5fc45b7634f32c4dafb28c80ab73f9",
    "LinearOpt_TASK018_P03_Benchmark_Matrix.json": "59a5a8dda7897ca9b1b39dfbd4125e3d88c0e01864a2e7dcdf0fa4f800499414",
    "p04-matrix.json": "fb3babad4e01d68381f3202b8aec86c4f1a4bdfc19909befa0d30a4ec5feccbc",
    "p04r-frozen-heldout.json": "9fa0ac5aef95733888693801ea8cad56e5108d6a7566fb33c1754c7e806cc3fb",
    "stocks200cost.json": "715214fe8da7098f7b367fa9845f3e2183c78bdae3fc8daa24ea351c76e79714",
}
COST = ("material_cost", "total_stock_length", "stock_count")
SUPPORT = ("material_cost", "stock_count", "distinct_patterns")
RESIDUAL = ("material_cost", "stock_count", "scrap_length", "reusable_remnant")
# Name, seed, rows, lengths per material, materials, pieces, offers, finite
# offers, geometry, price spread, goals, budget.
CASES = (
    ("short-multimaterial-lots", 91801, 232, 43, 3, 19817, 6, 5, "mixed", 29, COST, 5),
    ("short-near-price", 91807, 258, 51, 2, 21733, 7, 5, "mixed", 6, COST, 5),
    ("short-large-dominant", 91811, 296, 31, 2, 25719, 5, 3, "large", 23, COST, 5),
    ("short-small-dense", 91813, 207, 53, 2, 29561, 6, 5, "short", 19, COST, 5),
    ("compressed-offer-choice", 91817, 556, 7, 2, 44137, 4, 3, "mixed", 17, COST, 5),
    ("code-sensitive-lots", 91819, 345, 13, 2, 32179, 4, 3, "mixed", 22, SUPPORT, 5),
    ("trimmed-lot-mix", 91823, 198, 47, 3, 12763, 5, 4, "mixed", 28, COST, 5),
    ("remnant-purchase", 91831, 276, 27, 2, 22501, 5, 2, "mixed", 14, RESIDUAL, 5),
    ("small-capped-master", 91837, 133, 31, 2, 7669, 4, 3, "mixed", 12, COST, 5),
    ("wide-purchase", 91841, 1380, 19, 2, 163229, 4, 2, "large", 24, COST, 30),
    ("wide-grouped-stock-control", 91843, 1584, 4, 1, 191781, 1, 0, "large", 1, ("stock_count",), 30),
    ("finite-lot-shortage", 91847, 174, 39, 2, 14153, 4, 4, "mixed", 19, COST, 5),
)
# Williams orders balance position and first-order carryover over 8 blocks.
ORDERS = ("BCED", "CDBE", "DECB", "EBDC")
PAIRED = (*ORDERS, *reversed(ORDERS), "BCDE", "EDCB")
PERFORMANCE = (
    ("F12-1", 8, "hub", .05), ("F12-2", 10, "hub", .10), ("F12-3", 15, "hub", .05),
    ("mill-1800x200k", 30, "execution", 8), ("scale-2000", 30, "hub", 12.5),
    ("scale-2000", 120, "hub", 15), ("stocks200cost", 30, "hub", 1),
    ("held-cost-1800", 30, "execution", None),
)


def fixture(spec):
    name, seed, rows, classes, materials, pieces, offers, finite, shape, prices, goals, budget = spec
    rng = Random(seed)
    grids = {
        "mixed": range(280, 3220, 17),
        "large": range(3090, 5020, 23),
        "short": range(105, 1690, 11),
    }
    lengths = [rng.sample(grids[shape], classes) for _ in range(materials)]
    demand = [pieces // rows + (i < pieces % rows) for i in range(rows)]
    rng.shuffle(demand)
    parts = [
        {"code": f"P{i:04}", "length_mm": lengths[i % materials][i // materials % classes],
         "quantity": quantity, "material": f"M{i % materials}"}
        for i, quantity in enumerate(demand)
    ]
    stocks = [
        {"code": f"S{material:02}-{offer:02}", "length_mm": 5540 + offer * 119 + material * 43,
         "quantity": (3 if finite == offers else pieces // (materials * (21 + 3 * offer))) if offer < finite else None,
         "unit_cost": 98 + (offer * 19 + material * 13) % prices, "material": f"M{material}"}
        for material in range(materials) for offer in range(offers)
    ]
    rules = {"kerf_mm": 3.2, "head_trim_mm": 17 if name == "trimmed-lot-mix" else 4,
             "tail_trim_mm": 31 if name == "trimmed-lot-mix" else 6,
             "min_remnant_mm": 260 if "reusable_remnant" in goals else 0}
    constraints = [{"type": "max_pieces_per_pattern", "value": 6}] if name == "small-capped-master" else []
    return {"id": name, "seed": seed, "mode": "exact", "qualified_budgets": [budget],
            "problem": {"parts": parts, "stocks": stocks, "objectives": list(goals), "rules": rules,
                        "constraints": constraints, "currency": "TRY"}}


def freeze(baseline_dir):
    for name, expected in FROZEN.items():
        if sha256((baseline_dir / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Frozen input differs: {name}")
    return {
        "format": "lo-p04r2-frozen/1", "synthetic": True,
        "source_sha": BASELINE, "git_tree": TREE, "previous_input_sha256": FROZEN,
        "cases": list(map(fixture, CASES)),
        "protocol": {
            "critical_orders": PAIRED, "critical_cases": ("separated-short", "finite-assembly"),
            "critical_budget": 5, "held_cost_development": ("DE", "ED") * 5,
            "fresh_orders": ("BCED", "CDBE", "DECB"),
            "former_heldout_regression_order": "DE",
            "performance_orders": ("CE", "EC", "CE", "EC", "CE"),
            "performance_cases": PERFORMANCE,
            "ablation": {"features": ("recovery", "index", "master", "ledger", "combined"), "repeats": 2},
            "resource": {"cpu": 4, "memory_bytes": 9663676416, "swap_bytes": 0, "trials_serial": True},
            "quality": {
                "median": "observed upper middle of complete canonical minimization vectors",
                "quality_reference": "B and C for medians, worst envelope and paired loss; D is a separate non-regression reference",
                "paired_loss": "against the better same-block B/C plan; fraction no greater than larger within-arm B/B or C/C disagreement",
                "envelope": "each loss within the joint B/C observed quality range; E worst no worse than worse B/C worst",
                "d_reference": "no certified prefix or bound loss vs D; fresh E median and worst no worse than D",
                "proof": "zero physical or replay failures, and no proof loss against any paired reference at the same valid prefix",
                "critical_constraints": {
                    "separated-short": {"median_ceiling": (85760300, 4361969200, 7498), "primary_lower_floor": 84565300},
                    "finite-assembly": {"median_ceiling": (46220400, 4094, 286), "worst_ceiling": (46220400, 4094, 287)},
                    "held-cost-1800": {"pair_ceiling": (866618100, 41338910000, 69328), "primary_lower_floor": 831939000,
                                      "time_ceiling": "maximum observed C isolation wall, as in the P04-R protocol"},
                },
                "missing_receipt": "open",
            },
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    value = json.dumps(freeze(args.baseline), sort_keys=True, indent=2).encode("utf-8") + b"\n"
    with args.output.open("xb") as output:
        output.write(value)
    print(sha256(value).hexdigest())
