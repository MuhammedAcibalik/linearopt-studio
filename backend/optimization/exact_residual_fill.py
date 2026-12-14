"""Repack a fixed purchase into full bars and a single reusable tail.

This bounded primal pass only consumes a previously verified sparse incumbent.
At each binary repetition level, carry a small bag across several bars. The
bag and its unfilled stock multiset are doubled, never the physical order.
Unfinished states have no primal or proof authority.
"""
from collections import Counter
from random import Random

from . import sparse_plan
from .exact_k_budget import Budget, Stop

MAX_POOL = 256
MAX_CAPACITY = 1_000_000
MAX_WORK = 120_000
RESERVE = 7


def _exact_subset(widths, target, bag, tick):
    """A bit for each reachable load and one traceback layer per pool item."""
    if len(bag) > MAX_POOL:
        raise Stop("pool_limit")
    mask = (1 << (target + 1)) - 1
    layers = [1]
    for j, index in enumerate(bag):
        tick()
        before = layers[-1]
        after = before | ((before << widths[index]) & mask)
        if after >> target:
            left = target
            used = Counter()
            unused = bag[j + 1:]
            for pos in range(j, -1, -1):
                code = bag[pos]
                if (layers[pos] >> left) & 1:
                    unused.append(code)
                else:
                    used[code] += 1
                    left -= widths[code]
            return tuple(sorted(used.items())), unused
        layers.append(after)
    return None


def _batch(cp, seed, capacities, widths, slack, tick, stats):
    """Retain stock counts only. Debit q copies directly from original code demand."""
    rng = Random(cp["hash"])
    quota = Counter()
    for stock, _, count in seed.rows:
        quota[stock] += count
    left = [p["d"] for p in cp["parts"]]
    fixed = Counter()
    q = max(quota.values())
    bars = sum(quota.values())
    while q:
        misses = 0
        while bars > RESERVE + 1 and bars > q:
            tick()
            eligible = [s for s, n in quota.items() if n >= q]
            if not eligible:
                break
            bag = [i for i, d in enumerate(left) if d >= q]
            if not bag:
                break
            rng.shuffle(bag)
            if len(bag) < MAX_POOL // 2:
                pool = []
                for i in bag:
                    pool.extend([i] * min(left[i] // q, MAX_POOL - len(pool)))
                rng.shuffle(pool)
                bag = pool
            s = rng.choice(eligible) if misses else max(eligible, key=quota.get)
            match = _exact_subset(widths, capacities[s], bag[:MAX_POOL // 2], tick)
            if not match:
                misses += 1
                if misses >= 5:
                    break
                continue
            pairs, _ = match
            for i, count in pairs:
                left[i] -= q * count
            fixed[s, pairs] += q
            quota[s] -= q
            bars -= q
            misses = 0
        q //= 2
    if bars > RESERVE + 1 or sum(left) > MAX_POOL:
        return None
    carry = list(quota.elements())
    pool = [i for i, count in enumerate(left) for _ in range(count)]
    return _finish(cp, capacities, widths, slack, carry, pool, fixed, rng, tick, stats)


def _finish(cp, capacities, widths, slack, carry, pool, fixed, rng, tick, stats):
    if not carry or slack >= capacities[carry[0]]:
        return None
    for trial in range(128):
        tick()
        tail, last = pool.copy(), Counter()
        for s in carry[1:]:
            rng.shuffle(tail)
            match = _exact_subset(widths, capacities[s], tail, tick)
            if match is None:
                break
            filled, tail = match
            last[s, filled] += 1
        else:
            if not tail or sum(widths[i] for i in tail) != capacities[carry[0]] - slack:
                return None
            last[carry[0], tuple(sorted(Counter(tail).items()))] += 1
            fixed.update(last)
            rows = [(s, pairs, n) for (s, pairs), n in fixed.items()]
            plan = sparse_plan.decode(cp, sparse_plan.payload(cp, rows))
            tick()
            stats.update(stop="complete", tail_attempts=trial + 1, rows=len(rows))
            return plan
    return None


def propose(cp, seed, deadline, is_cancelled, stats, *, batch=False):
    objectives = cp["objectives"]
    rules = cp["rules"]
    if (not isinstance(seed, sparse_plan.SparsePlan) or not 1 <= len(seed.rows) <= 2000 or not rules["rmin"]
            or len({p["material"] for p in cp["parts"]}) != 1
            or not {"scrap_length", "reusable_remnant"}.intersection(objectives)):
        return None
    capacities = [s["C"] for s in cp["stocks"]]
    widths = [p["w"] for p in cp["parts"]]
    largest = max(capacities[s] for s, _, _ in seed.rows)
    slots = largest // min(widths)
    if largest > MAX_CAPACITY or slots > min(32, cp["constraints"].get("max_pieces_per_pattern", 32)):
        return None
    budget = Budget(deadline, MAX_WORK)
    stats.update(stop="incomplete", pool_peak=0)
    rng = Random(cp["hash"])
    fixed = Counter()
    pending = []
    slack = 0

    def tick():
        budget.tick()
        if budget.work % 128 == 0 and is_cancelled():
            raise Stop("cancelled")

    try:
        if is_cancelled():
            raise Stop("cancelled")
        for s, pairs, repetitions in seed.rows:
            tick()
            gap = capacities[s] - sum(widths[i] * n for i, n in pairs)
            if gap:
                slack += gap * repetitions
                pending.append((s, pairs, repetitions))
            else:
                fixed[s, pairs] += repetitions
        if not rules["k"] + rules["rmin"] <= slack < largest:
            stats["stop"] = "outside_slack_window"
            return None

        carry, pool = [], []
        for level in reversed(range(max(n for _, _, n in pending).bit_length())):
            factor = 1 << level
            carry *= 2
            pool *= 2
            fresh = [(s, pairs) for s, pairs, n in pending if n & factor]
            fresh.sort(key=lambda a: (len(a[1]), capacities[a[0]]), reverse=True)
            head = min(len(fresh), max(0, RESERVE - len(carry)))
            for s, pairs in fresh[:head]:
                carry.append(s)
                pool.extend(Counter(dict(pairs)).elements())
            carry.sort(key=capacities.__getitem__, reverse=True)
            todo = fresh[head:]
            rng.shuffle(todo)
            todo = [(s, ()) for s in carry[RESERVE:]] + todo
            carry = carry[:RESERVE]
            for s, pairs in todo:
                pool.extend(Counter(dict(pairs)).elements())
                stats["pool_peak"] = max(stats["pool_peak"], len(pool))
                frequency = Counter(pool)
                rng.shuffle(pool)
                pool.sort(key=frequency.get, reverse=True)
                match = _exact_subset(widths, capacities[s], pool, tick)
                if match is None:
                    return None
                filled, pool = match
                fixed[s, filled] += factor

        plan = _finish(cp, capacities, widths, slack, carry, pool, fixed, rng, tick, stats)
        if batch and plan and objectives[-1] == "distinct_patterns" and not is_cancelled():
            detail = stats["batch"] = {"baseline": len(plan.rows)}
            try:
                trial = _batch(cp, seed, capacities, widths, slack, tick, detail)
                if trial and len(trial.rows) < len(plan.rows):
                    plan = trial
                    stats["rows"] = len(plan.rows)
            except (ValueError, MemoryError, Stop) as exc:
                detail["stop"] = str(exc) if isinstance(exc, Stop) else "resource_or_admission"
            detail.setdefault("stop", "incomplete")
        if plan and is_cancelled():
            raise Stop("cancelled")
        return plan
    except (ValueError, MemoryError, Stop) as exc:
        stats["stop"] = str(exc) if isinstance(exc, Stop) else "resource_or_admission"
    finally:
        stats["work"] = budget.work
    return None
