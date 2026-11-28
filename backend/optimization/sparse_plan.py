"""Canonical private wire format for large Exact K candidates.

The receiving Hub validates the structure and still independently verifies the
published physical geometry. The canonical problem and public plan are unchanged.
"""

from dataclasses import dataclass
from hashlib import sha256

from . import exact_plan_guard as guard, physical


FORMAT = "lo-sparse-plan/1"
MIN_DENSE_CELLS = 100_000
MAX_HUB_SEGMENTS = 100_000


def ordering(row):
    stock, pairs, _ = row
    # At the first unequal position, a positive count sorts after zero.
    return stock, tuple((-index, count) for index, count in pairs)


@dataclass(frozen=True, slots=True)
class SparsePlan:
    width: int
    rows: tuple

    def dense(self):
        """Compatibility bridge for a solver launched after this incumbent."""
        result = []
        for stock, pairs, repetitions in self.rows:
            counts = [0] * self.width
            for index, count in pairs:
                counts[index] = count
            result.append((stock, tuple(counts), repetitions))
        return result

    def solution_hash(self):
        """Stream the exact legacy sorted JSON bytes, including zero positions."""
        digest = sha256(b"[")
        for row_number, (stock, pairs, repetitions) in enumerate(self.rows):
            if row_number:
                digest.update(b", ")
            digest.update(f"[{stock}, [".encode("ascii"))
            index = 0
            for position, count in pairs:
                digest.update(b"0, " * (position - index))
                digest.update(str(count).encode("ascii"))
                index = position + 1
                if index < self.width:
                    digest.update(b", ")
            trailing = self.width - index
            if trailing:
                digest.update(b"0, " * (trailing - 1))
                digest.update(b"0")
            digest.update(f"], {repetitions}]".encode("ascii"))
        digest.update(b"]")
        return digest.hexdigest()


def payload(cp, rows):
    return {"format": FORMAT, "canonical_hash": cp["hash"], "rows": sorted(rows, key=ordering)}


def encode(cp, plan):
    """Project normalized solver rows after search; leave small or dense replies alone."""
    cells = len(cp["parts"]) * len(plan)
    if cells < MIN_DENSE_CELLS:
        return plan
    rows = [(stock, tuple((i, count) for i, count in enumerate(counts) if count), repetitions)
            for stock, counts, repetitions in plan]
    if sum(len(row[1]) for row in rows) * 4 >= cells:
        return plan
    return payload(cp, rows)


def decode(cp, payload):
    if (type(payload) is not dict or set(payload) != {"format", "canonical_hash", "rows"}
            or payload["format"] != FORMAT or payload["canonical_hash"] != cp["hash"]):
        raise ValueError("invalid_sparse_plan_envelope")
    parts, stocks = cp["parts"], cp["stocks"]
    width = len(parts)
    rows = payload["rows"]
    if type(rows) not in (list, tuple) or len(rows) > guard.MAX_ROWS or len(rows) * width > guard.MAX_DENSE_CELLS:
        raise ValueError("sparse_plan_admission")
    result = []
    previous_row = None
    segments = 0
    for row in rows:
        if type(row) not in (list, tuple) or len(row) != 3:
            raise ValueError("invalid_sparse_row")
        stock, pairs, repetitions = row
        if (type(stock) is not int or not 0 <= stock < len(stocks)
                or type(repetitions) is not int or repetitions <= 0
                or type(pairs) not in (list, tuple) or not 0 < len(pairs) <= width):
            raise ValueError("invalid_sparse_row")
        material = stocks[stock]["material"]
        previous_index = -1
        positives = []
        pieces = load = 0
        for pair in pairs:
            if type(pair) not in (list, tuple) or len(pair) != 2:
                raise ValueError("invalid_sparse_count")
            index, count = pair
            if type(index) is not int or not previous_index < index < width or type(count) is not int or count <= 0:
                raise ValueError("invalid_sparse_count")
            part = parts[index]
            if part["material"] != material or count > part["d"] // repetitions:
                raise ValueError("invalid_sparse_demand")
            previous_index = index
            pieces += count
            load += count * part["w"]
            positives.append((index, count))
        max_pieces = cp["constraints"].get("max_pieces_per_pattern")
        segments += 2 * pieces + 6
        if (segments > MAX_HUB_SEGMENTS or load > stocks[stock]["C"]
                or (max_pieces is not None and pieces > max_pieces)):
            raise ValueError("sparse_plan_geometry")
        normalized = stock, tuple(positives), repetitions
        signature = ordering(normalized)
        if previous_row is not None and signature <= previous_row:
            raise ValueError("invalid_sparse_row_order")
        previous_row = signature
        result.append(normalized)
    return SparsePlan(width, tuple(result))


def objectives(cp, plan):
    values = dict.fromkeys(("stock_count", "material_cost", "total_stock_length", "scrap_length",
                            "reusable_remnant", "distinct_patterns"), 0)
    for stock, pairs, repetitions in plan.rows:
        metrics = physical.sparse_metrics(cp, stock, pairs)
        for key, per_bar in (("stock_count", 1), ("material_cost", metrics["cost"]),
                             ("total_stock_length", metrics["L"]), ("scrap_length", metrics["scrap"]),
                             ("reusable_remnant", metrics["remnant"])):
            values[key] += per_bar * repetitions
    values["distinct_patterns"] = len(plan.rows)
    return values
