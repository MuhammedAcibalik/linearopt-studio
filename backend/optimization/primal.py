"""Bounded, deterministic incumbent proposals; no proof authority or pruning.

Best-fit places multiplicities in existing bins before opening another stock.
Bar evacuation accepts only an exact lexicographic improvement. Availability,
materials and maximum pieces are preserved by construction; the Hub STILL
independently checks every proposed published plan.
"""
from collections import Counter
from fractions import Fraction
import random
import time

from . import physical
from .canonical import objective_key

MAX_BARS = 6000


def _key(cp, plan):
    return objective_key(cp["objectives"], physical.objective_values(cp, plan))


def _plan(bars):
    counts = Counter((s, tuple(a)) for s, a, _, _ in bars)
    return [(s, a, r) for (s, a), r in counts.items()]


def best_fit(cp, order, deadline, stock_policy="capacity"):
    parts, stocks = cp["parts"], cp["stocks"]
    maxp = cp["constraints"].get("max_pieces_per_pattern", 10**18)
    avail = [s["avail"] for s in stocks]
    bars = []  # stock, counts, residual padded capacity, number of pieces
    for i in order:
        q, p = parts[i]["d"], parts[i]
        while q:
            if time.monotonic() >= deadline:
                return None
            fits = [j for j, (s, _, c, n) in enumerate(bars)
                    if stocks[s]["material"] == p["material"] and c >= p["w"] and n < maxp]
            if fits:
                j = min(fits, key=lambda j: (bars[j][2], j))
            else:
                possible = [s for s, st in enumerate(stocks) if st["material"] == p["material"]
                            and st["C"] >= p["w"] and avail[s] != 0]
                if not possible or len(bars) >= MAX_BARS:
                    return None
                def rank(s):
                    st = stocks[s]
                    if stock_policy == "cost":
                        return (Fraction(st["cost"], st["C"]), -st["C"], s)
                    if stock_policy == "short":
                        return (st["C"], st["cost"], s)
                    return (-st["C"], st["cost"], s)
                s = min(possible, key=rank)
                if avail[s] is not None:
                    avail[s] -= 1
                bars.append([s, [0] * len(parts), stocks[s]["C"], 0])
                j = len(bars) - 1
            bar = bars[j]
            k = min(q, bar[2] // p["w"], maxp - bar[3])
            bar[1][i] += k
            bar[2] -= k * p["w"]
            bar[3] += k
            q -= k
    return bars


def evacuate(cp, bars, deadline):
    """Try to delete a sparse bar by moving all its pieces into existing bars.

    A failed evacuation rolls back completely. There is no feasibility/proof
    inference from failure. This bounded neighborhood cannot worsen objective 1
    to improve a later one, including cost/remnant/distinct-pattern sequences.
    """
    stocks, parts = cp["stocks"], cp["parts"]
    maxp = cp["constraints"].get("max_pieces_per_pattern", 10**18)
    current = _key(cp, _plan(bars))
    for source in sorted(range(len(bars)), key=lambda j: (-bars[j][2], j))[:64]:
        if time.monotonic() >= deadline:
            break
        s, counts, _, _ = bars[source]
        if not any(counts):
            continue
        changes = []
        success = True
        for i, count in enumerate(counts):
            left = count
            while left:
                targets = [j for j, (sj, _, c, n) in enumerate(bars)
                    if j != source and any(bars[j][1]) and stocks[sj]["material"] == stocks[s]["material"]
                    and c >= parts[i]["w"] and n < maxp]
                if not targets or time.monotonic() >= deadline:
                    success = False
                    break
                j = min(targets, key=lambda j: (bars[j][2], j))
                k = min(left, bars[j][2] // parts[i]["w"], maxp - bars[j][3])
                bars[j][1][i] += k
                bars[j][2] -= k * parts[i]["w"]
                bars[j][3] += k
                changes.append((j, i, k))
                left -= k
            if not success:
                break
        if success:
            saved = bars[source]
            bars[source] = [s, [0] * len(parts), stocks[s]["C"], 0]
            candidate = _key(cp, _plan([b for b in bars if any(b[1])]))
            if candidate < current:
                current = candidate
                continue
            bars[source] = saved
        for j, i, k in reversed(changes):
            bars[j][1][i] -= k
            bars[j][2] += k * parts[i]["w"]
            bars[j][3] -= k
    return _plan([b for b in bars if any(b[1])])


def improve(cp, incumbent, deadline, stock_deadline=None):
    """Deterministic multi-start proposals; incumbent survives every failure/timeout."""
    best = incumbent
    if best and cp["objectives"][:2] == ["stock_count", "material_cost"]:
        best = _cheaper_stock(cp, best, deadline if stock_deadline is None else stock_deadline)
    key = _key(cp, best) if best is not None else None
    if sum(p["d"] for p in cp["parts"]) > 30000 or len(cp["parts"]) > 250:
        return best
    descending = sorted(range(len(cp["parts"])), key=lambda i: (-cp["parts"][i]["w"], i))
    orders = [descending]
    for seed in range(4):
        order = descending.copy()
        random.Random(seed).shuffle(order)
        orders.append(order)
    for order in orders:
        for policy in ("capacity", "cost", "short"):
            if time.monotonic() >= deadline:
                return best
            bars = best_fit(cp, order, deadline, policy)
            if bars is None:
                continue
            candidate = _plan(bars)
            value = _key(cp, candidate)
            if key is None or value < key:
                best, key = candidate, value
            candidate = evacuate(cp, bars, deadline)
            value = _key(cp, candidate)
            if key is None or value < key:
                best, key = candidate, value
    return best


def _cheaper_stock(cp, plan, deadline):
    """Reprice fixed patterns using a cheaper compatible unlimited stock."""
    unlimited = {}
    stocks = cp["stocks"]
    for i, s in enumerate(stocks):
        if s["avail"] is None:
            unlimited.setdefault(s["material"], []).append(i)
    if not any(s["material"] in unlimited and any(stocks[j]["cost"] < s["cost"] for j in unlimited[s["material"]])
               for s in stocks):
        return plan
    changed = False
    output = Counter()
    for i, counts, repeats in plan:
        if time.monotonic() >= deadline:
            return plan
        stock = stocks[i]
        load = sum(p["w"] * n for p, n in zip(cp["parts"], counts) if n)
        cheaper = (j for j in unlimited.get(stock["material"], ())
                   if stocks[j]["C"] >= load and stocks[j]["cost"] < stock["cost"])
        chosen = min(cheaper, key=lambda j: (stocks[j]["cost"], j), default=i)
        changed |= chosen != i
        output[chosen, tuple(counts)] += repeats
    return [(i, counts, repeats) for (i, counts), repeats in output.items()] if changed else plan
