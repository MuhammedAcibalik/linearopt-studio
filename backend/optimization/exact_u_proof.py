"""Proof proposals and bounded probe for the opt-in U Hub policy."""
from . import affine_prefix, certification


def proposals(cp, witness, key):
    if witness is None or key is None:
        return ()
    items = []
    objectives = cp["objectives"]
    for i, objective in enumerate(objectives[1:], 1):
        before = objectives[:i]
        if objective not in affine_prefix.OBJECTIVES:
            break
        if objective in ("scrap_length", "reusable_remnant") and "total_stock_length" not in before:
            break
        if cp["rules"]["rmin"] and ((objective == "scrap_length" and "stock_count" not in before)
                                  or (objective == "reusable_remnant" and "scrap_length" not in before)):
            break
        items.append({"format": affine_prefix.FORMAT, "canonical_hash": cp["hash"],
                      "relations": witness["relations"], "prefix": list(key[:i]), "objective": objective})
    return items


def probe(cp, initial, key, witness, deadline, is_cancelled, *, unified=False, proof_memory=None):
    certificates = list(initial["certificates"])
    if witness is not None:
        certificates.append(witness)
    elif not unified:
        return None
    if proof_memory is not None and proof_memory.for_problem(cp):
        certificates.extend(proof_memory.seed(key, certificates))
    accepted = []
    try:
        assessment = certification.evaluate_certificates(cp, certificates, key, deadline, is_cancelled, accepted=accepted)
    except (certification.Uncertified, MemoryError):
        return None
    assessment, error = certification.add_affine_conditions(cp, certificates, accepted, key, assessment,
                                                            proposals(cp, witness, key), deadline, is_cancelled)
    if error:
        return None
    if unified:
        from .exact_program_proof import enrich

        assessment, error = enrich(cp, certificates, accepted, key, assessment, deadline, is_cancelled)
        if error:
            return None
    if proof_memory is not None and proof_memory.for_problem(cp):
        proof_memory.accept(accepted)
    return certification._finish_proof(cp, {**initial, "certificates": certificates}, key, assessment, [])
