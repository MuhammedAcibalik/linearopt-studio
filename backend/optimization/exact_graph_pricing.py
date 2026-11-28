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
    unit = gcd(*(w for _, w, _, _ in items))
    cap = stock['C'] // unit
    cardinality = min(cp['constraints'].get('max_pieces_per_pattern', cap), cap)
    # Retain count only if a physical maximum cannot dominate the cap.
    counted = cardinality < cap // min(w // unit for _, w, _, _ in items)
    states = {(0, 0): (0, ())}
    work, peak = 0, 1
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
