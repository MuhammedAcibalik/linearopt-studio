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


def needs_sparse(cp):
    """The bar-by-bar neighborhood cannot expand these demands."""
    return len(cp["parts"]) > 250 or sum(p["d"] for p in cp["parts"]) > 30000


def improve(cp, incumbent, deadline, stock_deadline=None):
    """Deterministic multi-start proposals; incumbent survives every failure/timeout."""
    best = incumbent
    if best and cp["objectives"][:2] == ["stock_count", "material_cost"]:
        best = _cheaper_stock(cp, best, deadline if stock_deadline is None else stock_deadline)
    key = _key(cp, best) if best is not None else None
    if needs_sparse(cp):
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
    alternatives = [
        sorted((j for j in unlimited.get(s["material"], ()) if stocks[j]["cost"] < s["cost"]),
               key=lambda j: (stocks[j]["cost"], j))
        for s in stocks
    ]
    if not any(alternatives):
        return plan
    weights = [part["w"] for part in cp["parts"]]
    changed = False
    output = Counter()
    for i, counts, repeats in plan:
        if time.monotonic() >= deadline:
            return plan
        chosen = i
        if alternatives[i]:
            load = sum(weights[j] * count for j, count in enumerate(counts) if count)
            chosen = next((j for j in alternatives[i] if stocks[j]["C"] >= load), i)
        changed |= chosen != i
        output[chosen, tuple(counts)] += repeats
    return [(i, counts, repeats) for (i, counts), repeats in output.items()] if changed else plan


def _edit_counts(counts, incoming=None, outgoing=None):
    updated = list(counts)
    if incoming is not None:
        updated[incoming] += 1
    if outgoing is not None:
        updated[outgoing] -= 1
    return tuple(updated)


def _place_with_displacement(group, capacity, weights, part, depth, deadline):
    """Insert one piece into an existing bar, displacing only smaller pieces."""
    if not depth or time.monotonic() >= deadline:
        return False
    width = weights[part]
    donors = []
    for counts, repeats in group.items():
        if time.monotonic() >= deadline:
            return False
        if repeats <= 0:
            continue
        entries = [(i, n) for i, n in enumerate(counts) if n]
        slack = capacity - sum(weights[i] * n for i, n in entries)
        if slack >= width:
            group[counts] -= 1
            group[_edit_counts(counts, part)] += 1
            return True
        donors.append((counts, slack, entries))
    for counts, slack, entries in donors:
        for smaller, _ in entries:
            if not 0 < width - weights[smaller] <= slack:
                continue
            group[counts] -= 1
            if _place_with_displacement(group, capacity, weights, smaller, depth - 1, deadline):
                group[_edit_counts(counts, part, smaller)] += 1
                return True
            group[counts] += 1
            if time.monotonic() >= deadline:
                return False
    return False


def near_floor_cost_recovery(cp, plan, deadline, *, work_limit=None, stats=None):
    """Repair the purchases of an existing plan near a one-large-piece-per-bar floor."""
    if cp["objectives"][0] != "material_cost" or cp["constraints"]:
        return plan
    parts, stocks = cp["parts"], cp["stocks"]
    weights = [p["w"] for p in parts]
    stock_groups, plan_groups = {}, {}
    for i, stock in enumerate(stocks):
        if stock["avail"] != 0:
            stock_groups.setdefault(stock["material"], []).append(i)
    for i, counts, repeats in plan:
        plan_groups.setdefault(stocks[i]["material"], []).append((i, counts, repeats))
    comparisons = 0
    for material, rows in plan_groups.items():
        if time.monotonic() >= deadline:
            break
        offers = stock_groups[material]
        cheap = min(offers, key=lambda i: (stocks[i]["cost"], stocks[i]["avail"] is not None, -stocks[i]["C"]))
        if stocks[cheap]["avail"] is not None or stocks[cheap]["cost"] == 0:
            continue
        reference = max(stocks[i]["C"] for i in offers)
        floor = sum(p["d"] for p in parts if p["material"] == material and p["w"] * 2 > reference)
        n = sum(repeats for _, _, repeats in rows)
        if not floor or not floor <= n <= floor + 1:
            continue
        capacity = stocks[cheap]["C"]
        regular, expensive = Counter(), []
        for i, counts, repeats in rows:
            if i == cheap:
                regular[counts] += repeats
            else:
                expensive.append((i, counts, repeats))
        if any(stocks[i]["cost"] <= stocks[cheap]["cost"] for i, _, _ in expensive):
            continue
        leftover = []
        if expensive:
            partners = []
            for counts in regular:
                if time.monotonic() >= deadline:
                    break
                entries = tuple((weights[j], j) for j, q in enumerate(counts) if q)
                partners.append((sum(width * counts[j] for width, j in entries), counts, ((0, None), *entries)))
            partners.sort()
            for i, old, repeats in expensive:
                if time.monotonic() >= deadline:
                    leftover.append((i, old, repeats))
                    continue
                outgoing = [j for j, q in enumerate(old) if q]
                deficit = sum(weights[j] * old[j] for j in outgoing) - capacity
                if deficit <= 0:
                    regular[old] += repeats
                    continue
                can_transfer = sum(old) > 1
                for load, donor, replacements in partners:
                    spare = capacity - load
                    if spare < deficit or not repeats or time.monotonic() >= deadline:
                        break
                    if regular[donor] <= 0:
                        continue
                    effort = len(outgoing) * len(replacements)
                    if work_limit is not None and comparisons + effort > work_limit:
                        break
                    comparisons += effort
                    exchange = next(((j, k) for j in outgoing for width, k in replacements
                                     if deficit <= weights[j] - width <= spare and (k is not None or can_transfer)), None)
                    if exchange is None:
                        continue
                    j, k = exchange
                    moved = min(repeats, regular[donor])
                    repeats -= moved
                    regular[donor] -= moved
                    regular[_edit_counts(donor, j, k)] += moved
                    regular[_edit_counts(old, k, j)] += moved
                if repeats:
                    leftover.append((i, old, repeats))
        if not leftover and n > floor and time.monotonic() < deadline:
            # All but one bar must contain a large piece. Try to empty the remaining bar.
            source = next((a for a, r in regular.items() if r and all(not q or w * 2 <= reference for w, q in zip(weights, a))), None)
            if source:
                proposal = regular.copy()
                proposal[source] -= 1
                ordered = sorted((i for i, q in enumerate(source) for _ in range(q)), key=weights.__getitem__, reverse=True)
                if all(_place_with_displacement(proposal, capacity, weights, i, 4, deadline) for i in ordered):
                    regular = proposal
        plan_groups[material] = leftover + [(cheap, counts, repeats) for counts, repeats in regular.items() if repeats]
    if stats is not None:
        stats["cost_exchange_work"] = comparisons
    return [row for rows in plan_groups.values() for row in rows]
