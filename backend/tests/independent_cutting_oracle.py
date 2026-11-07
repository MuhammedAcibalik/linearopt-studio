"""Small-instance oracle over INDIVIDUAL PIECE/BAR ASSIGNMENTS, from raw inputs.

No imports from optimization, no solver patterns, bounds, verifier or certificate
code. It exhausts set partitions of physical pieces and stock choices. All six
objectives are computed afresh only at complete assignments; no bound pruning.
"""
from collections import Counter
from decimal import Decimal
from itertools import permutations
import random

OBJECTIVES = ("stock_count", "material_cost", "total_stock_length", "scrap_length", "distinct_patterns", "reusable_remnant")
SEQUENCES = [seq for length in range(1, 7) for seq in permutations(OBJECTIVES, length)]
CASE_COUNT = 3072
ASSIGNMENT_SEQUENCES = [seq for length in range(1, 4) for seq in permutations(OBJECTIVES[:3], length)]


def units(value):
    value = Decimal(str(value)) * 100
    if value != int(value):
        raise ValueError("nonintegral input to independent oracle")
    return int(value)


def case(number):
    rng = random.Random(719003 + number)
    objectives = SEQUENCES[number] if number < len(SEQUENCES) else SEQUENCES[(number * 31) % len(SEQUENCES)] if number < 2048 else ASSIGNMENT_SEQUENCES[number % len(ASSIGNMENT_SEQUENCES)]
    multi_material = number % 4 == 0
    stocks = [{"code": f"S{j}", "material": "B" if multi_material and j == 1 else "A",
               "length_mm": str(rng.randint(6, 14)), "quantity": rng.choice([None, 0, 1, 2, 4]),
               "unit_cost": rng.choice(["0", "0.01", "1", "1.01", "3"])} for j in range(1 + number % 3)]
    parts = [{"code": f"P{i}", "material": "B" if multi_material and i == 1 else "A",
              "length_mm": str(rng.randint(1, 11)) + (".01" if number % 7 == 0 else ""),
              "quantity": rng.randint(1, 2)} for i in range(1 + (number // 3) % 3)]
    # Explicit boundaries and tie families, with the same exhaustive checker.
    if len(SEQUENCES) <= number < 2048:
        stocks = [{"code": "S", "material": "A", "length_mm": "10.01", "unit_cost": "0"},
                  {"code": "T", "material": "A", "length_mm": "12.01", "unit_cost": "0"}]
        parts = [{"code": "P", "material": "A", "length_mm": "4.00", "quantity": 3}]
    return {"stocks": stocks, "parts": parts,
        "rules": {"kerf_mm": rng.choice(["0", "0.01", "1"]), "head_trim_mm": rng.choice(["0", "0.01", "1"]),
                  "tail_trim_mm": rng.choice(["0", "0.02", "1"]), "min_remnant_mm": rng.choice(["0", "0.01", "1", "2", "5"])},
        "objectives": list(objectives),
        "constraints": [{"type": "max_pieces_per_pattern", "value": 1 + number % 3}] if number % 5 == 0 else []}


def solve(raw):
    stocks = raw["stocks"]
    part_by_code = {p["code"]: p for p in raw["parts"]}
    pieces = [p["code"] for p in raw["parts"] for _ in range(p["quantity"])]
    rules = raw.get("rules", {})
    kerf, head, tail, minimum = (units(rules.get(k, 0)) for k in ("kerf_mm", "head_trim_mm", "tail_trim_mm", "min_remnant_mm"))
    max_pieces = min((c["value"] for c in raw.get("constraints", []) if c["type"] == "max_pieces_per_pattern"), default=len(pieces) or 1)
    capacities = [units(s["length_mm"]) - head - tail - (kerf if head else 0) - (kerf if tail else 0) for s in stocks]
    best, best_values, bars = None, None, []

    def visit(index, used):
        nonlocal best, best_values
        if index == len(pieces):
            values = dict.fromkeys(OBJECTIVES, 0)
            signatures = set()
            for si, contents in bars:
                st = stocks[si]
                length = sum(units(part_by_code[code]["length_mm"]) for code in contents)
                unused = capacities[si] - length - kerf * (len(contents) - 1)
                unused -= min(kerf, unused)
                retained = unused if minimum > 0 and unused >= minimum else 0
                values["stock_count"] += 1
                values["material_cost"] += units(st.get("unit_cost", 0))
                values["total_stock_length"] += units(st["length_mm"])
                values["scrap_length"] += units(st["length_mm"]) - length - retained
                values["reusable_remnant"] += retained
                signatures.add((st["code"], tuple(sorted(Counter(contents).items()))))
            values["distinct_patterns"] = len(signatures)
            key = tuple(-values[o] if o == "reusable_remnant" else values[o] for o in raw["objectives"])
            if best is None or key < best:
                best, best_values = key, values
            return
        code = pieces[index]
        part = part_by_code[code]
        seen = set()
        for si, contents in bars:
            signature = (si, tuple(sorted(contents)))
            if signature in seen:
                continue
            seen.add(signature)
            if stocks[si].get("material", "DEFAULT") != part.get("material", "DEFAULT") or len(contents) >= max_pieces:
                continue
            load = sum(units(part_by_code[c]["length_mm"]) for c in contents) + units(part["length_mm"]) + kerf * len(contents)
            if load <= capacities[si]:
                contents.append(code)
                visit(index + 1, used)
                contents.pop()
        for si, stock in enumerate(stocks):
            limit = stock.get("quantity")
            if stock.get("material", "DEFAULT") != part.get("material", "DEFAULT") or (limit is not None and used[si] >= limit) or units(part["length_mm"]) > capacities[si]:
                continue
            bars.append((si, [code])); used[si] += 1
            visit(index + 1, used)
            used[si] -= 1; bars.pop()
    visit(0, [0] * len(stocks))
    return {"key": best, "values": best_values}
