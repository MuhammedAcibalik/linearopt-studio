"""Runtime-contract-assured early proof admission for opt-in P06."""
from collections import Counter
from math import isfinite
from time import monotonic, process_time

from . import bounds, certification, exact_p04
from .exact_p04r import WitnessMemory

CUMULATIVE_CAP_S = 1.6
CUMULATIVE_FRACTION = 0.06
CLOSING_MARGIN_S = 0.028
MIN_ALLOWANCE_S = 0.040
MIN_WORK_S = 0.008
VALID_GUARANTEES = frozenset({"independent_global", "independent_prefix", "independent_infeasibility", "unproven"})


class _PrepStop(Exception):
    def __init__(self, action):
        super().__init__(action)
        self.action = action


def _valid_proof_envelope(cp, key, proof):
    if not isinstance(proof, dict):
        return False
    if proof.get("guarantee") not in VALID_GUARANTEES:
        return False
    levels = proof.get("levels_proven")
    if type(levels) is not int or not 0 <= levels <= len(key):
        return False
    certificates = proof.get("certificates")
    if not isinstance(certificates, list) or not certificates:
        return False
    expected_hash = cp["hash"]
    if any(not isinstance(cert, dict) or cert.get("canonical_hash") != expected_hash for cert in certificates):
        return False
    return True


class ProofWork:
    """Bounded early proof with one pre-prep monotonic deadline and closing margin."""

    def __init__(self, cp, limit, capacity, flags):
        self.cp = cp
        self.limit = limit
        self.capacity = capacity
        self.memory = WitnessMemory(cp) if "memory" in flags else None
        self.budgeted = "budget" in flags
        self.budget_cap = min(CUMULATIVE_CAP_S, self.limit * CUMULATIVE_FRACTION)
        self.seen = set()
        self.best = {}
        self.levels = 0
        self.wall = 0.0
        self.cpu = 0.0
        self.prep_wall = 0.0
        self.prep_cpu = 0.0
        self.work_wall = 0.0
        self.work_cpu = 0.0
        self.events = []

    def output(self):
        attempts = sum(bool(e.get("attempted")) for e in self.events)
        non_attempts = [e for e in self.events if not e.get("attempted")]
        return {
            "attempts": attempts,
            "non_attempt_events": len(non_attempts),
            "non_attempt_reasons": dict(Counter(e.get("action") for e in non_attempts)),
            "wall_s": round(self.wall, 6),
            "cpu_s": round(self.cpu, 6),
            "prep_wall_s": round(self.prep_wall, 6),
            "prep_cpu_s": round(self.prep_cpu, 6),
            "work_wall_s": round(self.work_wall, 6),
            "work_cpu_s": round(self.work_cpu, 6),
            "budget_cap_s": round(self.budget_cap, 6),
            "budget_exceeded": self.wall > self.budget_cap,
            "successful": sum(bool(e.get("improved")) for e in self.events if e.get("attempted")),
            "duplicate_pricing_witnesses": self.memory.reuses if self.memory else 0,
            "child_preempts": sum(bool(e.get("child_preempted")) for e in self.events),
            "events": self.events,
        }

    def probe(self, initial, key, duals, lp, purchase, end, live, is_cancelled, *, child_ready=None):
        started = monotonic()
        cpu_started = process_time()
        ready_fn = child_ready or (lambda: False)
        cancel_fn = is_cancelled or (lambda: False)

        def charge_prep():
            elapsed_wall = max(0.0, monotonic() - started)
            elapsed_cpu = max(0.0, process_time() - cpu_started)
            self.wall += elapsed_wall
            self.cpu += elapsed_cpu
            self.prep_wall += elapsed_wall
            self.prep_cpu += elapsed_cpu
            return elapsed_wall, elapsed_cpu

        if cancel_fn():
            elapsed_wall, elapsed_cpu = charge_prep()
            self.events.append({
                "action": "cancelled",
                "attempted": False,
                "wall_s": round(elapsed_wall, 6),
                "cpu_s": round(elapsed_cpu, 6),
                "prep_wall_s": round(elapsed_wall, 6),
                "prep_cpu_s": round(elapsed_cpu, 6),
                "work_wall_s": 0.0,
                "work_cpu_s": 0.0,
                "stop_reason": "cancelled",
                "budget_cap_s": self.budget_cap,
                "cumulative_wall_s": round(self.wall, 6),
                "budget_exceeded": self.wall > self.budget_cap,
            })
            return None

        remaining = end - started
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
            budget_left = self.budget_cap - self.wall
            pressure = live >= 2 and (live * 1000 >= self.capacity.cpu_units or self.capacity.memory_bytes < 2 * 1024**3)
            if immediate:
                action, allowance = "immediate", min(.055, budget_left, remaining)
            elif relevant and near and live and not pressure and remaining >= .65:
                action, allowance = "high_utility", min(1.4, budget_left, remaining - .20)
            else:
                action, allowance = "deferred", 0.0
            if allowance < MIN_ALLOWANCE_S:
                elapsed_wall, elapsed_cpu = charge_prep()
                self.events.append({
                    "action": "deferred",
                    "attempted": False,
                    "wall_s": round(elapsed_wall, 6),
                    "cpu_s": round(elapsed_cpu, 6),
                    "prep_wall_s": round(elapsed_wall, 6),
                    "prep_cpu_s": round(elapsed_cpu, 6),
                    "work_wall_s": 0.0,
                    "work_cpu_s": 0.0,
                    "remaining_s": round(remaining, 6),
                    "active_children": live,
                    "near_lp": near,
                    "objective": objectives[index],
                    "hint_gap": round(key[index] - hint, 4) if valid_hint else None,
                    "budget_cap_s": self.budget_cap,
                    "cumulative_wall_s": round(self.wall, 6),
                    "budget_exceeded": self.wall > self.budget_cap,
                })
                return None
        else:
            allowance = max(0.0, min(1.4, remaining))

        hard_deadline = min(end, started + allowance)
        span = max(0.0, hard_deadline - started)
        margin = (
            min(CLOSING_MARGIN_S, max(0.0, span - MIN_WORK_S))
            if self.budgeted
            else min(CLOSING_MARGIN_S, max(0.0, span * 0.35))
        )
        work_deadline = hard_deadline - margin

        def prep_checkpoint():
            if cancel_fn():
                raise _PrepStop("cancelled")
            if ready_fn():
                raise _PrepStop("child_ready_in_prep")
            if monotonic() >= work_deadline:
                raise _PrepStop("budget_exhausted_in_prep")

        stamp = None
        try:
            prep_checkpoint()
            if self.memory is not None:
                normalized = set()
                for ys in duals.values():
                    prep_checkpoint()
                    if not isinstance(ys, dict):
                        continue
                    for name, values in ys.items():
                        prep_checkpoint()
                        if name in objectives and isinstance(values, list) and len(values) == len(self.cp["parts"]):
                            try:
                                normalized.add((name, tuple(bounds.scaled(values, checkpoint=prep_checkpoint))))
                            except certification.ValidationInterrupted as exc:
                                raise _PrepStop("cancelled" if exc.outcome == "CANCELLED" else "budget_exhausted_in_prep") from None
                            except (ValueError, TypeError, OverflowError):
                                continue
                stamp = tuple(key), frozenset(normalized)
                if stamp in self.seen:
                    elapsed_wall, elapsed_cpu = charge_prep()
                    self.events.append({
                        "action": "no_progress",
                        "attempted": False,
                        "reason": "same_verified_vector_and_witnesses",
                        "wall_s": round(elapsed_wall, 6),
                        "cpu_s": round(elapsed_cpu, 6),
                        "prep_wall_s": round(elapsed_wall, 6),
                        "prep_cpu_s": round(elapsed_cpu, 6),
                        "work_wall_s": 0.0,
                        "work_cpu_s": 0.0,
                        "objective": objectives[index],
                        "remaining_s": round(remaining, 6),
                        "budget_cap_s": self.budget_cap,
                        "cumulative_wall_s": round(self.wall, 6),
                        "budget_exceeded": self.wall > self.budget_cap,
                    })
                    return None
            prep_checkpoint()
            now_after_prep = monotonic()
            if work_deadline - now_after_prep < (MIN_WORK_S if self.budgeted else 0.0):
                raise _PrepStop("budget_exhausted_in_prep")
        except _PrepStop as stop:
            elapsed_wall, elapsed_cpu = charge_prep()
            self.events.append({
                "action": stop.action,
                "attempted": False,
                "wall_s": round(elapsed_wall, 6),
                "cpu_s": round(elapsed_cpu, 6),
                "prep_wall_s": round(elapsed_wall, 6),
                "prep_cpu_s": round(elapsed_cpu, 6),
                "work_wall_s": 0.0,
                "work_cpu_s": 0.0,
                "allowed_s": round(allowance, 6),
                "active_children": live,
                "objective": objectives[index],
                "remaining_s": round(remaining, 6),
                "near_lp": near,
                "child_preempted": stop.action == "child_ready_in_prep",
                "stop_reason": stop.action,
                "budget_cap_s": self.budget_cap,
                "cumulative_wall_s": round(self.wall, 6),
                "budget_exceeded": self.wall > self.budget_cap,
            })
            return None

        prep_wall = max(0.0, now_after_prep - started)
        prep_cpu = max(0.0, process_time() - cpu_started)
        preempted_by_child = False

        def stop_callback():
            nonlocal preempted_by_child
            if cancel_fn():
                return True
            if ready_fn():
                preempted_by_child = True
                return True
            return False

        proof = exact_p04.incumbent_proof(
            self.cp,
            initial,
            key,
            duals if action != "immediate" else {},
            purchase,
            end,
            stop_callback,
            memory=self.memory,
            deadline=work_deadline,
        )
        finished = monotonic()
        cpu_finished = process_time()
        total_wall = max(0.0, finished - started)
        total_cpu = max(0.0, cpu_finished - cpu_started)
        work_wall = max(0.0, total_wall - prep_wall)
        work_cpu = max(0.0, total_cpu - prep_cpu)
        self.wall += total_wall
        self.cpu += total_cpu
        self.prep_wall += prep_wall
        self.prep_cpu += prep_cpu
        self.work_wall += work_wall
        self.work_cpu += work_cpu

        cancelled_now = cancel_fn()
        if stamp is not None and not preempted_by_child and not cancelled_now:
            self.seen.add(stamp)

        invalid_discarded = False
        if cancelled_now:
            proof = None
        elif proof is not None and not _valid_proof_envelope(self.cp, key, proof):
            proof = None
            invalid_discarded = True

        stop_reason = (
            "cancelled" if cancelled_now
            else "child_ready" if preempted_by_child
            else "invalid_witness_discarded" if invalid_discarded
            else "budget_exhausted" if finished >= work_deadline
            else "completed"
        )
        budget_exceeded = self.wall > self.budget_cap or (self.budgeted and total_wall > allowance)
        event = {
            "action": action,
            "attempted": True,
            "wall_s": round(total_wall, 6),
            "cpu_s": round(total_cpu, 6),
            "prep_wall_s": round(prep_wall, 6),
            "prep_cpu_s": round(prep_cpu, 6),
            "work_wall_s": round(work_wall, 6),
            "work_cpu_s": round(work_cpu, 6),
            "allowed_s": round(allowance, 6),
            "work_deadline_margin_s": round(margin, 6),
            "active_children": live,
            "objective": objectives[index],
            "remaining_s": round(remaining, 6),
            "near_lp": near,
            "independent_levels_before": level,
            "child_preempted": preempted_by_child,
            "stop_reason": stop_reason,
            "budget_cap_s": self.budget_cap,
            "cumulative_wall_s": round(self.wall, 6),
            "budget_exceeded": budget_exceeded,
        }
        if proof:
            previous = dict(self.best)
            self.best.update({(o, ()): max(value, self.best.get((o, ()), value))
                              for o, value in proof.get("unconditional_bounds", {}).items()})
            for record in proof.get("conditional_bounds", []):
                slot = record["objective"], tuple(record["prefix"])
                self.best[slot] = max(record["lower"], self.best.get(slot, record["lower"]))
            self.levels = proof["levels_proven"]
            event.update(
                independent_levels=self.levels,
                improved=previous != self.best or self.levels > level,
                primary_lower=proof.get("primary_lower"),
                complete=self.levels == len(key),
            )
        self.events.append(event)
        return proof
