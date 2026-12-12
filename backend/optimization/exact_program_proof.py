"""Bounded supplementary proof writer for the unified local candidate.

All numerical claims are recomputed by certification.check_certificate.
Keep U's accepted receipts and add only strictly stronger evidence.
"""
from . import certification, residual_support as rs


def enrich(cp, certificates, accepted, key, assessment, deadline, is_cancelled, *, demand_cover=False):
    if key is None or assessment["infeasible"]:
        return assessment, None

    def try_add(proposal, old, current):
        value = certification.check_certificate(cp, proposal, deadline, is_cancelled)
        lower = value["distinct_patterns"] if isinstance(value, dict) else value
        if old is not None and lower <= old:
            return current, False
        checked = certification._assess_checked(cp, [*accepted, (proposal, value)], key)
        certificates.append(proposal)
        accepted.append((proposal, value))
        return checked, True

    try:
        cover = rs.DEMAND_COVER_FORMAT if demand_cover else rs.SUPPORT_FORMAT
        if ("distinct_patterns" in cp["objectives"] and len(certificates) < 16
                and not any(c["format"] == cover for c in certificates)):
            proposal = {"format": cover, "canonical_hash": cp["hash"]}
            if demand_cover:
                proposal["objective"] = "distinct_patterns"
            assessment, _ = try_add(proposal, assessment["unconditional_bounds"].get("distinct_patterns"), assessment)
        while assessment["levels_proven"] < len(key) and len(certificates) < 16:
            i = assessment["levels_proven"]
            objective = cp["objectives"][i]
            before = cp["objectives"][:i]
            proposal = {"format": rs.RESIDUAL_FORMAT, "canonical_hash": cp["hash"],
                        "prefix": list(key[:i]), "objective": objective}
            if demand_cover and objective == "distinct_patterns" and "stock_count" in before:
                from .solver_process import EXACT_021R_RESEARCH_MODE, exact_research_mode

                if exact_research_mode() != EXACT_021R_RESEARCH_MODE:
                    break
                stocks = cp["stocks"]
                if len(stocks) == 1 and before[0] == "stock_count":
                    if sum(p["w"] * p["d"] for p in cp["parts"]) != stocks[0]["C"] * key[0]:
                        break
                    parameter = stocks[0]["C"] // 2
                elif (len(stocks) > 1 and before[:2] == ["material_cost", "stock_count"]
                      and all(s["avail"] for s in stocks) and len({s["cost"] for s in stocks}) == len(stocks)
                      and len({s["material"] for s in stocks}) == 1):
                    parameter = max(s["avail"] for s in stocks)
                    if parameter < 2:
                        break
                else:
                    break
                proposal.update(format=rs.FACE_FORMAT, parameter=parameter)
            elif (objective not in ("scrap_length", "reusable_remnant") or "total_stock_length" not in before
                  or (cp["rules"]["rmin"] and "stock_count" not in before
                      and not (objective == "reusable_remnant" and "scrap_length" in before))):
                break
            if any(c["format"] == proposal["format"] and c["objective"] == objective for c in certificates):
                break
            previous = [assessment["unconditional_bounds"].get(objective)]
            previous.extend(r["lower"] for r in assessment.get("conditional_bounds", [])
                            if r["objective"] == objective and r["prefix"] == list(key[:i]))
            old = max((v for v in previous if v is not None), default=None)
            assessment, added = try_add(proposal, old, assessment)
            if not added or assessment["levels_proven"] == i:
                break
    except certification.Uncertified as exc:
        return assessment, str(exc)
    except MemoryError:
        return assessment, "supplementary_memory_limit"
    return assessment, None
