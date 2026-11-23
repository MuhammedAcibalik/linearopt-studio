"""Compare verified primal keys and independently checked bounds on synthetic jobs."""
import argparse
import json
import os
from pathlib import Path
from random import Random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from execution_process import arm_subreaper
from optimization.canonical import ProblemIn, canonicalize
if __package__:
    from .profile_exact_engine import CASES as BASELINE_CASES, fixture, measure
else:
    from profile_exact_engine import CASES as BASELINE_CASES, fixture, measure

FACTORY = {
    "mill-300x50k": (300, 50_000, 1, ("stock_count", "scrap_length")),
    "mill-600x100k": (600, 100_000, 2, ("stock_count", "material_cost", "scrap_length")),
    "mill-1200x150k": (1200, 150_000, 3, ("stock_count", "reusable_remnant")),
    "mill-varied-1200x150k": (1200, 150_000, 3, ("stock_count", "reusable_remnant")),
    "mill-1800x200k": (1800, 200_000, 3, ("material_cost", "total_stock_length", "stock_count")),
}
HELD_OUT = {
    "held-stock-300": ("mill-300x50k", 197),
    "held-remnant-1200": ("mill-varied-1200x150k", 439),
    "held-cost-1800": ("mill-1800x200k", 911),
}
CASES = (*BASELINE_CASES, "known-mixed", *FACTORY, "mill-finite-600x100k")


def fixture_006c(case):
    source, seed = HELD_OUT.get(case, (case, None))
    if case == "known-mixed":
        return canonicalize(ProblemIn(
            stocks=[
                {"code": "A", "material": "AL", "length_mm": 24, "quantity": 1, "unit_cost": 3},
                {"code": "B", "material": "AL", "length_mm": 21, "unit_cost": 4},
                {"code": "C", "material": "STEEL", "length_mm": 20, "unit_cost": 5},
            ],
            parts=[
                {"code": "P", "material": "AL", "length_mm": 10, "quantity": 3},
                {"code": "Q", "material": "AL", "length_mm": 5, "quantity": 2},
                {"code": "R", "material": "STEEL", "length_mm": 7, "quantity": 2},
            ],
            rules={"kerf_mm": 1, "head_trim_mm": 1, "tail_trim_mm": 1, "min_remnant_mm": 2},
            objectives=["stock_count", "material_cost", "reusable_remnant"],
        ))
    if case == "mill-finite-600x100k":
        # Premium length is scarce. Shorter alternatives accommodate two
        # padded pieces; premium stock can carry three.
        rows, pieces = 600, 100_000
        return canonicalize(ProblemIn(
            stocks=[{"code": f"{material}-{length}", "material": material, "length_mm": length,
                     "quantity": limit, "unit_cost": price}
                    for material in ("AL", "STEEL")
                    for length, limit, price in ((5900, None, 111), (6000, None, 109), (6100, 240, 114))],
            parts=[{"code": f"P{i+1:04}", "material": "AL" if i % 2 else "STEEL",
                    "length_mm": 1996 + (i // 2) % 20,
                    "quantity": pieces // rows + int(i < pieces % rows)} for i in range(rows)],
            rules={"kerf_mm": 4, "head_trim_mm": 12, "tail_trim_mm": 8, "min_remnant_mm": 350},
            objectives=["stock_count", "material_cost"],
        ))
    if source not in FACTORY:
        return fixture(case)
    rows, pieces, materials, objectives = FACTORY[source]
    rng = Random(seed) if seed is not None else None
    quantities = [pieces // rows + int(i < pieces % rows) for i in range(rows)]
    if rng is not None:
        rng.shuffle(quantities)
    parts = []
    for i in range(rows):
        mix = (i // materials) % 73
        length = (3280 + 17 * mix if mix < 24 else
                  1430 + 29 * (mix - 24) if mix < 48 else
                  235 + 41 * (mix - 48))
        if rng is not None:
            length += rng.randint(-17, 17)
        if source == "mill-varied-1200x150k":
            length = f"{length}.{i // (materials * 73):02}"
        parts.append({"code": f"P{i+1:04}", "material": f"M{i % materials}", "length_mm": length,
                      "quantity": quantities[i]})
    stocks = [
        {"code": f"S{m}-{length}", "material": f"M{m}", "length_mm": length,
         "quantity": availability, "unit_cost": price + 10 * m}
        for m in range(materials)
        for length, availability, price in (
            [(6000, None, 120)] if materials == 1 else
            [(5900, None, 110), (6000, None, 118), (6100, 120 + 30 * m, 113)]
        )
    ]
    return canonicalize(ProblemIn(
        stocks=stocks, parts=parts, objectives=objectives,
        rules={"kerf_mm": 4, "head_trim_mm": 12, "tail_trim_mm": 8, "min_remnant_mm": 350},
    ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", action="append", choices=(*CASES, *HELD_OUT))
    parser.add_argument("--budget", type=int, choices=(5, 30, 120), required=True)
    parser.add_argument("--repeat", type=int, choices=(1, 2, 3), default=1)
    parser.add_argument("--cancel", action="store_true")
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    arm_subreaper()
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf8") as stream:
        for repetition in range(1, args.repeat + 1):
            for case in args.case or CASES:
                cp = fixture_006c(case)
                row = measure(case, args.budget, repetition, args.cancel, canonical=cp)
                row.update(revision=args.revision, stocks=cp["stocks"], rules=cp["rules"],
                           constraints=cp["constraints"], kernel=os.uname().release, python=sys.version.split()[0])
                stream.write(json.dumps(row) + "\n")
                stream.flush()
                print(case, repetition, row["status"], row["bounds"], round(row["wall_s"], 3), flush=True)


if __name__ == "__main__":
    main()
