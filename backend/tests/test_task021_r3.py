"""Independent assignment, admission, prefix conflict and post-exec tests for T."""
from copy import deepcopy
import json
from random import Random
import subprocess
import sys
from time import monotonic

import pytest

import independent_cutting_oracle as oracle
from optimization import adapter_cg as cg, certification, exact_balanced_fill as fill, hub, solver_process as sp
from optimization import exact_k_hub_adapter as adapter, exact_p04r
from optimization.exact_portfolio import Ledger
from test_task021 import canonical


def lots(seed, slack):
    rng = Random(seed)
    raw = dict(parts=[], stocks=[], rules=dict(head_trim_mm=1, tail_trim_mm=2, kerf_mm=1, min_remnant_mm=3),
               objectives=["stock_count", "material_cost", "total_stock_length", "distinct_patterns"],
               constraints=[dict(type="max_pieces_per_pattern", value=2)])
    for m in ("a", "b"):
        raw["stocks"].append(dict(material=m, code=m, length_mm=24, quantity=2, unit_cost=2))
        for width in (11, 9, 13, 7 - slack):
            raw["parts"].append(dict(material=m, code=str(rng.getrandbits(56)), length_mm=width - 1, quantity=1))
    rng.shuffle(raw["parts"])
    return raw


def build(cp, stats):
    return fill.propose(cp, monotonic() + .5, lambda: False, stats, partition=True, flexible=True, adaptive=True)


@pytest.mark.parametrize("slack", [0, 1, 4])
def test_independent_mixed_finite_assignments(slack):
    for seed in range(8):
        raw = lots(seed, slack)
        cp, stats = canonical(raw), {}
        before = deepcopy(cp)
        assert hub._evaluate(cp, build(cp, stats))[2] == oracle.solve(raw)["key"]
        assert cp == before and stats["remaining"] == 0 and stats["work"] <= fill.MAX_WORK
        raw["stocks"][0]["quantity"] = 1
        assert build(canonical(raw), {}) is None and oracle.solve(raw)["key"] is None


def test_release_preserves_disjoint_classes(monkeypatch):
    cp, stats = canonical(lots(25, 1)), {}
    stream = fill._stream
    calls = []

    def interrupt(*args):
        calls.append(1)
        if len(calls) == 1:
            raise fill.Stop("class_limit")
        return stream(*args)

    monkeypatch.setattr(fill, "_stream", interrupt)
    assert hub._evaluate(cp, build(cp, stats))[1]["valid"]
    assert stats["retries"] == 1 and len(calls) == 2
    assert stats["residual_hash"] != cp["hash"] and stats["residual_objective"] == "feasibility"
    monkeypatch.setattr(fill, "_partition", lambda *a, **kw: None)
    calls.clear()
    assert build(cp, {}) is None
    monkeypatch.setattr(fill, "MAX_WORK", 1)
    assert build(cp, {}) is None


def test_residual_rejects_invalid_or_overdrawn_rows():
    cp = canonical(lots(25, 0))
    j = next(i for i, s in enumerate(cp["stocks"]) if s["material"] == cp["parts"][0]["material"])
    pair = ((0, 1),)
    _, left, quota = fill._residual(cp, [(j, pair, 1)])
    assert left[0] == 0 and quota[j] == 1
    cp["stocks"][j]["avail"] = None
    assert fill._residual(cp, [(j, pair, 1)])[2][j] is None
    same = [i for i, p in enumerate(cp["parts"]) if p["material"] == cp["parts"][0]["material"]]
    for bad in [[(j, pair, True)], [(1-j, pair, 1)], [(j, pair, 2)], [(j, pair, 1)] * 2,
                [(j, tuple((i, 1) for i in same), 1)]]:
        with pytest.raises(ValueError):
            fill._residual(cp, bad)
    cp["stocks"][j]["avail"] = 1
    with pytest.raises(ValueError, match="class_quota"):
        fill._residual(cp, [(j, ((i, 1),), 1) for i in same[:2]])


def test_complete_checkpoint_and_conflicting_proof(monkeypatch):
    cp = canonical(dict(parts=[dict(code="p", length_mm=5, quantity=2)],
                        stocks=[dict(code="s", length_mm=10)], objectives=["stock_count", "distinct_patterns"]))
    worse, better = [(0, (1,), 2)], [(0, (2,), 1)]
    ledger = Ledger(cp, monotonic() + 1)
    for proposal, expected in [(worse, (2, 1)), (better, (1, 1)), (worse, (1, 1)), ([(0, (1,), 1)], (1, 1))]:
        ledger.offer(proposal, "test")
        assert ledger.key == expected
    monkeypatch.setattr(cg, "_material_master", lambda *args: (_ for _ in ()).throw(MemoryError()))
    stats = {}
    cg._staged_master(cp, [], [], ledger, worse, monotonic() + 1, stats, set())
    assert stats["component_interrupted"] and ledger.best.plan == better
    assert hub._evaluate(cp, ledger.best.plan)[2] == ledger.key
    with pytest.raises(certification.Uncertified):
        hub._check_proven_prefix(ledger.key, ((2, 1), dict(levels_proven=1)))
    hub._check_proven_prefix(ledger.key, ((1, 2), dict(levels_proven=1)))


def test_scope_maximum_and_admission_cap():
    cp = canonical(lots(17, 0))
    memory = exact_p04r.WitnessMemory(cp)
    def witness(bound, prefix):
        return dict(canonical_hash=cp["hash"], prefix=prefix, objective=cp["objectives"][len(prefix)], value=bound)

    memory.accept([(witness(b, pre), b) for pre in ([], [4], [5]) for b in (2, 3, 1)])
    assert [w["value"] for w in memory.seed((4, 800), [])] == [3, 3]
    assert [w["prefix"] for w in memory.seed((6, 800), [])] == [[]]
    assert not memory.seed((4, 800), [{}] * 16)
    assert not memory.for_problem({**cp, "hash": "other"})
    with pytest.raises(certification.Uncertified):
        certification.evaluate_certificates(cp, [certification.initial_proof(cp)["certificates"][0]] * 17)


def test_shared_policy_and_operator_boundary(monkeypatch):
    raw = lots(1, 0)
    raw["objectives"] = ["material_cost", "stock_count"]
    raw["constraints"] = []
    cp = canonical(raw)
    for t in (8, 8.5, 9, 10):
        assert cg.short_purchase(cp, t)
    assert not cg.short_purchase(cp, 10.01)
    monkeypatch.setenv(sp.EXACT_RESEARCH_ENV, sp.EXACT_021R3_RESEARCH_MODE)
    assert adapter.version() == adapter.TASK021R3_ENGINE_VERSION
    for name, value in (("LINEAROPT_MANAGED_ROLE", "api"), ("CLERK_SECRET_KEY", "sk_live_"),
                        ("CLERK_PUBLISHABLE_KEY", "pk_live_")):
        with monkeypatch.context() as block:
            block.setenv(name, value)
            assert sp.exact_research_mode() is None


def test_kernel_and_current_image_are_separate(monkeypatch):
    child = "import json; from optimization.solver_process import own_metrics; print(json.dumps(own_metrics()))"
    data = json.loads(subprocess.check_output([sys.executable, "-c", child]))
    assert data["start_ticks"] > 0 and data["rss_scope"] == "linux-mm/v2"
    assert data["peak_rss_bytes"] >= data["rss_bytes"] > 0 and data["ru_maxrss_bytes"] > 0
    monkeypatch.setattr(sp, "linux_metrics", lambda pid: {})
    assert sp.own_metrics()["peak_rss_bytes"] is None


def test_atomic_checkpoint_requires_original_identity_and_physical_replay(tmp_path):
    cp = canonical(dict(parts=[dict(code="p", length_mm=5, quantity=2)],
                        stocks=[dict(code="s", length_mm=10)], objectives=["stock_count"]))
    mailbox = sp.SolverMailbox(tmp_path / "cg.json")
    saved = sp.SolverMailbox(mailbox.path.with_suffix(".checkpoint"))
    row = (0, ((0, 2),), 1)
    payload = fill.sparse_plan.payload(cp, [row])
    saved.put(("cg", "checkpoint", payload))
    with pytest.raises(sp.ReplyTooLarge):
        sp.private_json(saved.path, {"oversized": "reject"}, limit=3)
    plan = hub._recover_checkpoint(cp, mailbox)
    assert hub._evaluate(cp, plan)[2] == (1,)
    assert hub._recover_checkpoint({**cp, "hash": "wrong"}, mailbox) is None
    saved.put(("cg", "checkpoint", fill.sparse_plan.payload(cp, [(0, ((0, 1),), 1)])))
    assert hub._evaluate(cp, hub._recover_checkpoint(cp, mailbox))[2] is None
    saved.path.write_bytes(b"[")
    assert hub._recover_checkpoint(cp, mailbox) is None


def test_weighted_integral_midpoint_not_fractional_rounding():
    from optimization.exact_k_budget import Budget
    from optimization.exact_residual_exchange import refine_large

    for qty, expected in ((2, True), (3, False)):
        cp = canonical(dict(stocks=[dict(code="s", length_mm=12, quantity=4)],
                            parts=[dict(code="a", length_mm=4, quantity=3),
                                   dict(code="b", length_mm=4, quantity=3 * qty)],
                            constraints=[dict(type="max_pieces_per_pattern", value=3)],
                            objectives=["stock_count", "distinct_patterns"]))
        plan = [(0, (3, 0), 1), (0, (0, 3), qty)]
        result = refine_large(cp, plan, "distinct_patterns", Budget(monotonic() + 1, 1000),
                              lambda: False, parity_index=True, weighted=True)
        assert bool(result) == expected
        if result:
            assert hub._evaluate(cp, result)[2] == (3, 1)
