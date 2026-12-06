"""Freeze the R3 benchmark inputs and execution order before solver development."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random

from benchmark_p04r2 import COST, SUPPORT, RESIDUAL, FROZEN, PERFORMANCE, fixture

BASELINE = "b213915ba0f2a39121b59496e8a845103046396a"
TREE = "21287c87119ae6297b2f6523631e408b584d70d3"
PREVIOUS = dict(FROZEN, **{"p04r2-frozen-heldout.json":
    "c32e3f38477e590f8f09006b12db75944263dc7575e46ce0829ddff901891c5e"})
# Generator input follows the tested R2 structural fixture contract.
CASES = (
    ("r3-lot-pair", 93601, 208, 42, 2, 16231, 6, 5, "mixed", 32, COST, 5),
    ("r3-thin-price-spread", 93607, 205, 47, 2, 18541, 6, 5, "mixed", 7, COST, 5),
    ("r3-large-third-material", 93611, 204, 29, 3, 23737, 5, 4, "large", 26, COST, 5),
    ("r3-short-trimmed", 93613, 229, 55, 2, 24509, 5, 4, "short", 23, COST, 5),
    ("r3-interchangeable-codes", 93617, 448, 7, 2, 30679, 4, 3, "mixed", 21, COST, 5),
    ("r3-support-batch", 93619, 261, 17, 2, 22259, 4, 3, "mixed", 19, SUPPORT, 5),
    ("r3-support-single-material", 93623, 168, 82, 1, 13417, 4, 3, "mixed", 23, SUPPORT, 5),
    ("r3-scrap-and-remnant", 93629, 248, 29, 2, 17631, 5, 3, "mixed", 20, RESIDUAL, 5),
    ("r3-capped-lots", 93631, 154, 39, 2, 10579, 4, 3, "mixed", 17, COST, 5),
    ("r3-wide-purchase", 93637, 1432, 21, 2, 154033, 5, 3, "large", 27, COST, 30),
    ("r3-wide-stock-control", 93641, 1542, 5, 1, 153871, 1, 0, "large", 1, ("stock_count",), 30),
    ("r3-bounded-stock-shortage", 93643, 177, 29, 3, 14337, 3, 3, "mixed", 18, COST, 5),
)
FIVE = ("BCFDE", "CDBEF", "DECFB", "EFDBC", "FBECD")
TRIPLES = ("DEF", "EFD", "FDE", "FED", "DFE", "EDF")
ABLATION = ("warm", "allocate", "reuse", "support", "combined")
ABLATION_CASES = ("separated-short", "short-multimaterial-lots", "trimmed-lot-mix", "finite-assembly")
COST_DEVELOPMENT = ("short-multimaterial-lots", "trimmed-lot-mix")


def case_of(spec):
    row = fixture(spec)
    rng = Random(row["seed"] + 4049)
    problem = row["problem"]
    i = CASES.index(spec)
    problem["rules"].update(kerf_mm=(2.8, 3.4, 4.2)[i % 3],
                            head_trim_mm=12 + 3*i, tail_trim_mm=31 - i)
    for stock in problem["stocks"]:
        stock["length_mm"] += rng.randrange(2,49)
    if row["id"] == "r3-capped-lots":
        problem["constraints"] = [{"type": "max_pieces_per_pattern", "value": 5}]
    return row


def freeze(path):
    for name, expected in PREVIOUS.items():
        if sha256((path / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Frozen input differs: {name}")
    return {
        "format":"lo-p04r3-frozen/1", "synthetic":True,
        "source_sha":BASELINE, "git_tree":TREE, "previous_input_sha256":PREVIOUS,
        "cases":[case_of(spec) for spec in CASES],
        "protocol":{
            "critical_cases":("finite-assembly","separated-short"),
            "critical_orders":(*FIVE, *(x[::-1] for x in FIVE)),
            "cost_development_cases":COST_DEVELOPMENT,"cost_development_orders":(TRIPLES*2)[:10],
            "fresh_orders":FIVE[:3], "historical_orders":"EF",
            "performance_cases":PERFORMANCE,
            "performance_orders":("EF","FE","EF","FE","EF"),
            "held_performance_orders":("CEF","EFC","FCE","FEC","CFE"),
            "ablation":{"repeats":2,"cases":ABLATION_CASES,"features":ABLATION},
            "resource":{"cpu":4,"memory_bytes":9663676416,"swap_bytes":0,"trials_serial":True},
            "quality":{
                "median":"observed upper middle of complete canonical minimization vectors",
                "quality_reference":"preserve the R2 B/C median, joint worst envelope, and paired loss rule, with proof protection vs B/C/D/E",
                "paired_loss":"against the better B/C same-block plan at frequency no greater than larger B/B or C/C disagreement",
                "D_E":"former failed cost cases and fresh must preserve both D and E upper medians and maxima. For former cases use ten current blocks and archived fixed D quality when stricter.",
                "fresh_negative":"only independently replayed infeasibility can pass without a plan",
                "critical_ceilings":{
                    "separated-short":{"median":[85699700,4361726800,7498],"P03":[85760300,4361969200,7498],
                                       "D_cost_goal":85618800,"primary_lower_floor":84565300},
                    "finite-assembly":{"median":[46220400,4094,286],"worst":[46220400,4094,287]},
                    "held-cost-1800":{"pair":[866617300,41338900000,69328],
                                     "primary_lower_floor":831939000,"time_limit":"maximum fresh paired C worker wall"},
                },
                "proof":"no physical, replay, prefix or same-prefix independent bound loss",
                "missing_receipt":"open",
            },
        },
    }


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args=parser.parse_args()
    data=json.dumps(freeze(args.baseline),sort_keys=True,indent=2).encode("utf-8")+b"\n"
    with args.output.open("xb") as out:
        out.write(data)
    print(sha256(data).hexdigest())
