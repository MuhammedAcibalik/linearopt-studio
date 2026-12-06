"""Bounded policy for verified incumbents in the P04 research mode."""
import time

from . import certification, exact_u_proof


FEATURES = frozenset({"proof", "routing", "anytime", "sparse"})


def proof_rank(proof):
    lower = proof.get("primary_lower")
    return proof["levels_proven"], lower is not None, lower if lower is not None else 0


def incumbent_proof(cp, initial, key, duals, purchase, search_end, is_cancelled):
    """Reuse job-local witnesses and bound the same verifier used at terminal."""
    now = time.monotonic()
    # Pricing/conditional work is useful only when the portfolio supplied
    # evidence for an active objective. No native solver assertion is trusted.
    objectives = set(cp["objectives"])
    if any(isinstance(ys, dict) and objectives & ys.keys() for ys in duals.values()):
        try:
            return certification.certify(
                cp, key, duals, enumerate_small=False, is_cancelled=is_cancelled, initial=initial,
                deadline=min(search_end, now + 1.4), purchase_witness=purchase,
                affine_conditions=exact_u_proof.proposals(cp, purchase, key), unified=True)
        except (certification.Uncertified, MemoryError):
            return None
    return exact_u_proof.probe(cp, initial, key, purchase, min(search_end, now + .08),
                               is_cancelled, unified=True)
