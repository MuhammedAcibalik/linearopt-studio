"""Bounded exact integer one-bar pricing with compressed reachable states.

Signed integer profits, original code identity, stock capacity and max-pieces.
Binary bundles are a complete representation of bounded multiplicities.
All arithmetic is integer. A truncated DP has no exactness authority.
"""
from dataclasses import dataclass
from math import gcd

MAX_STATES = 40_000
MAX_WORK = 600_000
MAX_BITS = 128


class PricingLimit(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Price:
    value: int
    pattern: tuple
    work: int
    peak_states: int


def price(cp, stock_index, profits, checkpoint=lambda: None, *, state_limit=MAX_STATES, work_limit=MAX_WORK):
    """Best nonempty pattern, or None when no compatible nonempty pattern.

    Ties are deterministic; no float, tolerance or partial bound is returned.
    Call on a validated canonical snapshot. Caps are only reducible.
    """
    parts, stock = cp['parts'], cp['stocks'][stock_index]
    if (len(profits) != len(parts) or any(type(p) is not int or p.bit_length() > MAX_BITS for p in profits)
            or type(state_limit) is not int or not 1 <= state_limit <= MAX_STATES
            or type(work_limit) is not int or not 1 <= work_limit <= MAX_WORK):
        raise ValueError('invalid_pricing_input')
    items = [(i, p['w'], p['d'], profits[i]) for i, p in enumerate(parts)
             if p['material'] == stock['material'] and p['w'] <= stock['C']]
    if not items or stock['avail'] == 0:
        return None
    checkpoint()
    work = len(items)
    if work > work_limit:
        raise PricingLimit('pricing_work_limit')
    positive = [item for item in items if item[3] > 0]
    if not positive:
        # Nonemptiness is the only lower bound on the contents of this bar.
        i, _, _, value = max(items, key=lambda item: (item[3], -item[1], -item[0]))
        return Price(value, ((i, 1),), work, 1)
    # Dropping every nonpositive piece preserves capacity and cardinality
    # and cannot lower the best value. This is not valid when a specific
    # resulting signature is excluded, so the branch trie remains separate.
    unit = gcd(*(w for _, w, _, _ in positive))
    cap = stock['C'] // unit
    cardinality = min(cp['constraints'].get('max_pieces_per_pattern', cap), cap)
    # For a fixed width and number of pieces, the best choice consumes
    # the highest profit copies first. Clip each width to the most copies
    # it could place in the bar, retaining the original codes and demands.
    by_width = {}
    for item in positive:
        by_width.setdefault(item[1], []).append(item)
    items = []
    for width, offers in by_width.items():
        checkpoint()
        slots = min(cardinality, cap // (width // unit))
        work += len(offers) * max(1, (len(offers) - 1).bit_length())
        if work > work_limit:
            raise PricingLimit('pricing_work_limit')
        for i, _, demand, profit in sorted(offers, key=lambda item: (-item[3], item[0])):
            take = min(demand, slots)
            items.append((i, width, take, profit))
            slots -= take
            if not slots:
                break
    work += len(items) * max(1, (len(items) - 1).bit_length())
    if work > work_limit:
        raise PricingLimit('pricing_work_limit')
    items.sort()
    # Retain count only if a physical maximum cannot dominate the cap.
    counted = cardinality < cap // min(w // unit for _, w, _, _ in items)
    states = {(0, 0): (0, ())}
    peak = 1
    for i, width, demand, profit in items:
        width //= unit
        remaining = min(demand, cap // width, cardinality)
        group = 1
        while remaining:
            checkpoint()
            q = min(group, remaining)
            shift = q * width
            if work + len(states) > work_limit:
                raise PricingLimit('pricing_work_limit')
            work += len(states)
            next_states = dict(states)
            for step, ((load, count), (value, path)) in enumerate(states.items()):
                if step % 256 == 0:
                    checkpoint()
                if load + shift <= cap and (not counted or count + q <= cardinality):
                    dest = (load + shift, count + q if counted else 0)
                    candidate = value + q * profit
                    if dest not in next_states or candidate > next_states[dest][0]:
                        # A sparse path, only for an improving DP state. Charge
                        # its copy cost and cap the total live reference count.
                        work += len(path) + 1
                        if work > work_limit:
                            raise PricingLimit('pricing_path_work_limit')
                        next_states[dest] = candidate, (*path, (i, q))
                        if len(next_states) > state_limit:
                            raise PricingLimit('pricing_state_limit')
            states = next_states
            peak = max(peak, len(states))
            remaining -= q
            group *= 2
    checkpoint()
    nonempty = ((value, state, path) for state, (value, path) in states.items() if state[0])
    value, _, path = max(nonempty, key=lambda x: (x[0], -x[1][0], -x[1][1]))
    quantities = {}
    for i, q in path:
        quantities[i] = quantities.get(i, 0) + q
    return Price(value, tuple(sorted(quantities.items())), work, peak)


def price_excluding(cp, stock_index, profits, excluded, checkpoint=lambda: None):
    """Exact pricing over missing columns, preserving original pattern identity.

    A trie tracks only prefixes that can still be excluded. Once a prefix
    diverges, it merges at the exact same physical load and cardinality.
    """
    if not excluded:
        return price(cp, stock_index, profits, checkpoint)
    if len(excluded) > 256 or len(profits) != len(cp["parts"]) or any(
            type(v) is not int or v.bit_length() > MAX_BITS for v in profits):
        raise PricingLimit("branch_pricing_domain")

    stock = cp["stocks"][stock_index]
    items = [(i, p["w"], p["d"]) for i, p in enumerate(cp["parts"])
             if p["material"] == stock["material"] and p["w"] <= stock["C"]]
    if not items or stock["avail"] == 0:
        return None
    unit = gcd(*(width for _, width, _ in items))
    capacity = stock["C"] // unit
    minimum = min(width // unit for _, width, _ in items)
    max_pieces = min(capacity // minimum, cp["constraints"].get("max_pieces_per_pattern", capacity))
    counted = max_pieces < capacity // minimum

    trie = [{}]
    work = len(excluded) * len(items)
    if work > MAX_WORK:
        raise PricingLimit("branch_pricing_trie_limit")
    for pattern in excluded:
        checkpoint()
        quantities = dict(pattern)
        node = 0
        for index, _, _ in items:
            count = quantities.get(index, 0)
            edge = trie[node]
            if count not in edge:
                if len(trie) >= MAX_STATES:
                    raise PricingLimit("branch_pricing_trie_limit")
                edge[count] = len(trie)
                trie.append({})
            node = edge[count]

    states = {(0, 0, 0): (0, None)}
    peak = 1
    for index, width, demand in items:
        step = width // unit
        next_states = {}
        for (load, count, node), (value, path) in states.items():
            checkpoint()
            limit = min(demand, (capacity - load) // step, max_pieces-count if counted else demand)
            work += limit + 1
            if work > MAX_WORK:
                raise PricingLimit("branch_pricing_work_limit")
            for amount in range(limit + 1):
                if amount % 256 == 0:
                    checkpoint()
                successor = trie[node].get(amount, -1) if node >= 0 else -1
                dest = (load+amount*step, count+amount if counted else 0, successor)
                objective = value + amount*profits[index]
                if dest not in next_states or objective > next_states[dest][0]:
                    if amount:
                        work += 1
                        if work > MAX_WORK:
                            raise PricingLimit("branch_pricing_path_limit")
                    # Exclusion pricing only appends the present code once.
                    # Share the immutable traceback instead of copying its prefix.
                    next_states[dest] = objective, (path, index, amount) if amount else path
                    if len(next_states) > MAX_STATES:
                        raise PricingLimit("branch_pricing_state_limit")
        states = next_states
        peak = max(peak, len(states))
    eligible = (item for key, item in states.items() if key[0] and key[2] < 0)
    best = max(eligible, key=lambda item: item[0], default=None)
    checkpoint()
    if best is None:
        return None
    value, path = best
    witness = []
    while path is not None:
        path, index, count = path
        witness.append((index, count))
    return Price(value, tuple(reversed(witness)), work, peak)
