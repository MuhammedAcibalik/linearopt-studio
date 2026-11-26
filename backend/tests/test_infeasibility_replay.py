"""Proof boundaries checked against physical assignment and deterministic interruption."""

from copy import deepcopy
import sys
from random import Random
from time import monotonic

import pytest

from independent_cutting_oracle import solve as exhaustive
from optimization import bounds, certification as cert, hub
from optimization.canonical import ProblemIn, canonicalize, problem_hash


def model(stocks, parts, *, slots=None, rules=None, objectives=None):
    return {
        "stocks": stocks, "parts": parts, "rules": rules or {},
        "constraints": [] if slots is None else [{"type": "max_pieces_per_pattern", "value": slots}],
        "objectives": objectives or ["stock_count", "distinct_patterns"],
    }


def snapshot(raw):
    return canonicalize(ProblemIn(**raw))


def s(code, length, qty=None, material="A"):
    return {"code": code, "length_mm": length, "quantity": qty, "material": material}


def p(code, length, qty, material="A"):
    return {"code": code, "length_mm": length, "quantity": qty, "material": material}


@pytest.mark.parametrize("case", [
    model([s("G", "3.00", 2)], [p("X", "0.50", 3)], slots=1),
    model([s("G", "1.00", 2)], [p("X", "0.60", 3)]),
    model([s("U", "0.59"), s("G", "1.00", 2), s("Z", "5.00", 0)],
          [p("X", "0.60", 3), p("Y", "0.50", 7)]),
    model([s("G", "1.00", 2), s("T", "8.00", material="B")],
          [p("X", "0.60", 3), p("Y", "0.50", 2, "B")]),
])
def test_necessary_v2_finds_threshold_shortage_and_hub_never_launches(case):
    cp = snapshot(case)
    assert exhaustive(case)["key"] is None
    assert cert.necessary_infeasibility(cp) is None
    new = cert.threshold_infeasibility(cp)
    assert new["format"] == "necessary/v2" and new["capacity"] == 2 and new["demand"] == 3
    assert cert.check_certificate(cp, new) is None
    result = hub.run(cp, time_limit=1)
    assert result["status"] == "PROVEN_INFEASIBLE" and result["attempts"] == []
    assert cert.verify_result(cp, result)


@pytest.mark.parametrize("n", range(180))
def test_threshold_soundness_against_independent_exact_physical_oracle(n):
    r = Random(72640 + n)
    materials = ("A", "B") if n % 3 else ("A",)
    stocks = [s(f"S{i}", f"0.{r.randrange(9,31):02}", r.choice((None,0,1,2)), r.choice(materials))
              for i in range(r.randrange(1,5))]
    parts = [p(f"P{i}", f"0.{r.randrange(2,15):02}", r.randrange(1,3), r.choice(materials))
             for i in range(r.randrange(1,4))]
    raw = model(stocks, parts, slots=r.choice((None,1,2,6)),
                rules={"head_trim_mm": ".01", "tail_trim_mm": ".01", "kerf_mm": ".01", "min_remnant_mm": ".02"})
    cp = snapshot(raw)
    witness = cert.threshold_infeasibility(cp)
    if witness is not None:
        assert exhaustive(raw)["key"] is None
        assert cert.check_certificate(cp, witness) is None
    else:
        # Passing these checks carries no feasibility authority.
        assert cert.initial_proof(cp)["guarantee"] != "independent_global"


def test_threshold_exact_padded_equality_unlimited_and_unit_perturbation():
    rules = {"kerf_mm": ".01", "head_trim_mm": ".02", "tail_trim_mm": ".01"}
    for length in (".53", ".54", ".55"):
        raw = model([s("U", length), s("Disabled", "5.00", 0)], [p("X", ".49", 1)], slots=1, rules=rules)
        cp = snapshot(raw)
        assert cp["parts"][0]["w"] == 50
        assert cp["stocks"][1]["C"] == int(length[-2:]) - 4
        assert (cert.threshold_infeasibility(cp) is None) is (length != ".53")
        assert (exhaustive(raw)["key"] is not None) is (length != ".53")


def test_threshold_large_canonical_counts_and_two_independent_shortages():
    raw = model([s(f"S{i}", "10.00", 200, "A" if i < 100 else "B") for i in range(200)],
                [p(f"P{i}", "0.99", 10**9, "A" if i < 1000 else "B") for i in range(2000)], slots=1)
    cp = snapshot(raw)
    a = cert.threshold_infeasibility(cp)
    b = {**a, "material":"B"}
    assert a["demand"] == 10**12 and a["capacity"] == 20_000 and a["material"] == "A"
    assert cert.check_certificate(cp, a) is cert.check_certificate(cp, b) is None


def test_version_1_keeps_deterministic_replay_even_when_version_2_also_applies():
    cp = snapshot(model([s("S", ".19", 1)], [p("X", ".20", 2)]))
    historical = {"format":"necessary/v1","canonical_hash":cp["hash"],"rule":"part_has_no_stock","part":"X"}
    new = cert.threshold_infeasibility(cp)
    assert new["capacity"] == 0
    assert cert.initial_proof(cp)["certificates"] == [historical]
    assert cert.evaluate_certificates(cp, [historical,new])["infeasible"]
    for change in ({"threshold":True}, {"threshold":19}, {"demand":False}, {"capacity":0.0},
                   {"canonical_hash":"0"*64}, {"material":"B"}, {"extra":1}, {"capacity":10**100}):
        with pytest.raises(cert.Uncertified):
            cert.check_certificate(cp, {**new, **change})


def checkout():
    cp = snapshot(model([s("S", "10.00", 4)], [p("P", "2.00", 3)]))
    latest = {"canonical_hash": cp["hash"], "objective": "stock_count", "profits": [1], "value": 1}
    return cp, latest


@pytest.mark.parametrize("kind", cert.FARLEY_FORMATS)
@pytest.mark.parametrize("warm", [False, True])
@pytest.mark.parametrize("stop", ["INCOMPLETE", "CANCELLED"])
def test_live_expiry_and_cancel_apply_even_to_warm_legacy_and_new_cache(kind, warm, stop, monkeypatch):
    cp, raw = checkout()
    raw.update(format=kind, **({"separated": True} if kind.endswith("/v4") else {}))
    cert._checked_farley.clear()
    if warm:
        assert cert.check_certificate(cp, raw) == 1
    census = dict(cert._checked_farley)
    calls = []
    def pricing(*args, **kwargs):
        calls.append(True)
        raise AssertionError("Expired verification must not price.")
    monkeypatch.setattr(bounds, "certify", pricing)
    monkeypatch.setattr(bounds, "certify_integer", pricing)
    with pytest.raises(cert.ValidationInterrupted) as exc:
        cert.check_certificate(cp, raw, deadline=0 if stop == "INCOMPLETE" else None,
                               is_cancelled=lambda: stop == "CANCELLED")
    assert exc.value.outcome == stop and calls == [] and dict(cert._checked_farley) == census


@pytest.mark.parametrize("phase", ["array", "bitset", "search", "stock", "material"])
def test_checkpoint_interrupts_inside_actual_pricing_work(phase):
    class Stop(Exception):
        pass

    trace = []
    def checkpoint():
        frame = sys._getframe(1)
        name, local = frame.f_code.co_name, frame.f_locals
        found = ((phase == "array" and name == "_shared_prices" and "current" in local)
                 or (phase == "bitset" and name == "_shared_prices" and "bits" in local)
                 or (phase == "search" and name == "knapsack_upper" and "stack" in local)
                 or (phase == "stock" and name == "certify" and local.get("s_idx") == 1)
                 or (phase == "material" and name == "certify_integer" and local.get("material") == "B"))
        if found:
            trace.append(name)
            raise Stop()

    with pytest.raises(Stop):
        if phase in ("array", "bitset", "search"):
            items = {"array":[(3,400,4),(7,200,3)], "bitset":[(3,30,3),(7,40,7)],
                     "search":[(103101,400,409),(7107,200,403)]}[phase]
            caps = [450, 1200, 2150] if phase != "search" else [1_310_555]
            bounds.pricing_ceilings(items, caps, checkpoint=checkpoint)
        else:
            cp = snapshot(model([s("S",100,4),s("T",150,4,"B")], [p("P",40,3),p("Q",40,3,"B")]))
            if phase == "stock":
                bounds.certify(cp, "stock_count", [1,2], checkpoint=checkpoint)
            else:
                bounds.certify_integer(cp, "stock_count", [1,2], True, checkpoint)
    assert trace


def test_cancellation_after_computation_never_publishes_a_cache_entry(monkeypatch):
    cp, raw = checkout()
    raw.update(format="farley/v4", separated=True)
    cert._checked_farley.clear()
    state = {"cancel": False}
    actual = bounds.certify_integer
    def compute(*args, **kwargs):
        value = actual(*args, **kwargs)
        state["cancel"] = True
        return value
    monkeypatch.setattr(bounds,"certify_integer",compute)
    with pytest.raises(cert.ValidationInterrupted,match="certificate_cancelled"):
        cert.check_certificate(cp,raw,is_cancelled=lambda:state["cancel"])
    assert not cert._checked_farley


def test_incomplete_advanced_replay_keeps_checked_prefix_and_rebuilds_result(monkeypatch):
    cp = snapshot(model([s("S", "10.00", 1), s("T", "10.00", 1)], [p("P", "6.00", 2)]))
    packed = [(0, (1,), 1), (1, (1,), 1)]
    pub, physical, key = hub._evaluate(cp, packed)
    result = hub.finalize(cp, [{"solver":"proposed","published":pub,"report":physical,"key":key,"plan":packed}])
    assert result["status"] == "GLOBAL_OPTIMAL"
    actual = cert.check_certificate
    def interrupt(cp, witness, deadline=None, is_cancelled=None):
        if witness["format"] == "bellman/v1":
            raise cert.ValidationInterrupted("INCOMPLETE","certificate_deadline")
        return actual(cp, witness, deadline, is_cancelled)
    timings = {}
    with monkeypatch.context() as patches:
        patches.setattr(cert,"check_certificate",interrupt)
        assert cert.verify_live_result(cp,result,deadline=monotonic()+1,reserve_s=.3,is_cancelled=None,timings=timings)
    assert timings["optional_replay_outcome"] == "INCOMPLETE"
    assert result["status"] == "FEASIBLE_NOT_PROVEN" and result["certification"]["levels_proven"] == 1
    assert [v["proven"] for v in result["objective_vector"]] == [True,False]
    assert cert.verify_result(cp,result)
    tampered = deepcopy(result)
    tampered["certification"]["conditional_bounds"] = [{"lower":1,"prefix":[1]}]
    with pytest.raises(cert.Uncertified):
        cert.verify_result(cp,tampered)
    with pytest.raises(cert.ValidationInterrupted,match="certificate_cancelled"):
        cert.verify_live_result(cp,result,deadline=monotonic()+1,reserve_s=.2,is_cancelled=lambda:True,timings={})


def test_oversized_tampered_context_and_memory_limited_replay_remain_distinct(monkeypatch):
    cp, raw = checkout()
    raw.update(format="farley/v4", separated=True)
    cert._checked_farley.clear()
    for witness in ({**raw,"profits":[10**400]}, {**raw,"canonical_hash":"x"}, {**raw,"value":True},
                    {**raw, **{str(i):i for i in range(30)}}):
        with pytest.raises(cert.Uncertified) as exc:
            cert.check_certificate(cp,witness)
        assert not isinstance(exc.value, cert.ValidationInterrupted)
    def out_of_memory(*_, **__):
        raise MemoryError()
    monkeypatch.setattr(bounds,"certify_integer",out_of_memory)
    with pytest.raises(cert.ValidationInterrupted) as exc:
        cert.check_certificate(cp,raw)
    assert exc.value.outcome == "RESOURCE_LIMITED" and not cert._checked_farley
