"""Job-local proof admission and verified witness reuse for opt-in P04-R."""
from math import isfinite
from time import monotonic, process_time

from . import bounds, certification, exact_p04


FEATURES = frozenset({"budget", "memory", "collection", "tie", "primal"})


class WitnessMemory:
    """Retain only independently checked witnesses of the current job."""

    def __init__(self, cp):
        self.identity = cp["hash"], tuple(cp["objectives"])
        self.best = {}
        self.pricing = {}
        self.reuses = 0

    def for_problem(self, cp):
        return self.identity == (cp["hash"], tuple(cp["objectives"]))

    def seed(self, key, existing):
        sources = []
        for (objective, prefix), (_, certificate) in sorted(self.best.items(), key=lambda row: (len(row[0][1]), row[0][0])):
            if prefix and (key is None or prefix != tuple(key[:len(prefix)])):
                continue
            if certificate not in existing and certificate not in sources:
                sources.append(certificate)
        # At most six unconditional objectives and five comparable prefix
        # objectives can be active. Leave a slot for terminal enumeration.
        return sources[:max(0, 15 - len(existing))]

    def accept(self, checked, generated=()):
        accepted = set()
        for certificate, value in checked:
            if certificate.get("canonical_hash") != self.identity[0]:
                continue
            accepted.add(id(certificate))
            prefix = tuple(certificate.get("prefix", ()))
            values = value.items() if isinstance(value, dict) else ((certificate.get("objective"), value),)
            for objective, bound in values:
                if prefix and (len(prefix) >= len(self.identity[1]) or objective != self.identity[1][len(prefix)]):
                    continue
                if objective not in self.identity[1] or type(bound) is not int:
                    continue
                slot = objective, prefix
                earlier = self.best.get(slot)
                if earlier is None:
                    if len(self.best) < 24:
                        self.best[slot] = bound, certificate
                elif bound > earlier[0]:
                    self.best[slot] = bound, certificate
        for token, certificate in generated:
            if id(certificate) in accepted and len(self.pricing) < 24:
                self.pricing[token] = certificate

    def priced(self, token):
        witness = self.pricing.get(token)
        if witness is not None:
            self.reuses += 1
        return witness


class ProofWork:
    """One bounded proof pass at a time, with no additional process or queue."""

    def __init__(self, cp, limit, capacity, flags):
        self.cp = cp
        self.limit = limit
        self.capacity = capacity
        self.memory = WitnessMemory(cp) if "memory" in flags else None
        self.budgeted = "budget" in flags
        self.seen = set()
        self.best = {}
        self.levels = 0
        self.wall = 0.0
        self.cpu = 0.0
        self.events = []

    def output(self):
        return {"attempts": sum(e["action"] in ("immediate", "high_utility", "legacy") for e in self.events),
                "wall_s": round(self.wall, 6), "cpu_s": round(self.cpu, 6),
                "successful": sum(e.get("improved", False) for e in self.events),
                "duplicate_pricing_witnesses": self.memory.reuses if self.memory else 0,
                "events": self.events}

    def probe(self, initial, key, duals, lp, purchase, end, live, is_cancelled):
        now = monotonic()
        remaining = end - now
        if is_cancelled():
            return None
        objectives = self.cp["objectives"]
        initial_lower = initial["certificates"][0].get("bounds", {}).get(objectives[0])
        def meets(i):
            objective = objectives[i]
            return key[i] in (self.best.get((objective, ())), self.best.get((objective, tuple(key[:i]))))

        level = next((i for i in range(len(key)) if not meets(i)), len(key))
        index = min(level, len(key) - 1)
        hint = lp.get(objectives[index])
        valid_hint = (type(hint) is float and isfinite(hint)) or (type(hint) is int and abs(hint) <= 10**30)
        # A floating-point LP value only schedules work. It carries no proof authority.
        near = valid_hint and abs(key[index] - hint) <= max(1.0, abs(key[index]) / 1000)
        immediate = level == len(key) or (level == 0 and key[0] == initial_lower)
        relevant = any(isinstance(ys, dict) and any(k in ys for k in objectives) for ys in duals.values())
        action = "legacy"
        allowance = None
        if self.budgeted:
            budget_left = min(1.6, self.limit * .06) - self.wall
            pressure = live >= 2 and (live * 1000 >= self.capacity.cpu_units or self.capacity.memory_bytes < 2 * 1024**3)
            if immediate:
                action, allowance = "immediate", min(.055, budget_left, remaining)
            elif relevant and near and live and not pressure and remaining >= .65:
                action, allowance = "high_utility", min(1.4, budget_left, remaining - .20)
            else:
                action, allowance = "deferred", 0
            if allowance < .02:
                self.events.append({"action": "deferred", "remaining_s": round(remaining, 6),
                                    "active_children": live, "near_lp": near, "objective": objectives[index],
                                    "hint_gap": round(key[index] - hint, 4) if valid_hint else None})
                return None
        if self.memory is not None:
            normalized = set()
            for ys in duals.values():
                if not isinstance(ys, dict):
                    continue
                for name, values in ys.items():
                    if name in objectives and isinstance(values, list) and len(values) == len(self.cp["parts"]):
                        try:
                            normalized.add((name, tuple(bounds.scaled(values))))
                        except (ValueError, TypeError, OverflowError):
                            continue
            stamp = tuple(key), frozenset(normalized)
            if stamp in self.seen:
                self.events.append({"action": "no_progress", "reason": "same_verified_vector_and_witnesses"})
                return None
            self.seen.add(stamp)
        cpu = process_time()
        proof = exact_p04.incumbent_proof(self.cp, initial, key, duals if action != "immediate" else {},
                                         purchase, end, is_cancelled, memory=self.memory, budget=allowance)
        elapsed = monotonic() - now
        cpu = process_time() - cpu
        self.wall += elapsed
        self.cpu += cpu
        event = {"action": action, "wall_s": round(elapsed, 6), "cpu_s": round(cpu, 6),
                 "allowed_s": allowance, "active_children": live, "objective": objectives[index],
                 "remaining_s": round(remaining, 6), "near_lp": near, "independent_levels_before": level}
        if proof:
            previous = dict(self.best)
            self.best.update({(o, ()): max(value, self.best.get((o, ()), value))
                              for o, value in proof.get("unconditional_bounds", {}).items()})
            for record in proof.get("conditional_bounds", []):
                slot = record["objective"], tuple(record["prefix"])
                self.best[slot] = max(record["lower"], self.best.get(slot, record["lower"]))
            self.levels = proof["levels_proven"]
            event.update(independent_levels=self.levels, improved=previous != self.best or self.levels > level,
                         primary_lower=proof.get("primary_lower"), complete=self.levels == len(key))
        self.events.append(event)
        return proof
