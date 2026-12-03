"""Independent oracles for bounded pricing, flow and residual research.

The oracle directly enumerates each demand-bounded original-code count vector
and independently implements material balance. SciPy is research-test-only.
"""
from collections import Counter, defaultdict
from itertools import product
from random import Random
from types import SimpleNamespace

import pytest

from optimization import exact_graph_pricing as pricing, exact_arc_flow as af, exact_arc_model as am
from optimization import price_penalty_proof as proof, exact_residual_exchange as exchange


def fixture(seed):
    rng=Random(seed)
    k,h,t,rmin=[rng.randrange(3) for _ in range(4)]
    ps=[dict(code=f'P{i}',material=rng.choice(('A','B')),l=rng.randint(1,6),d=rng.randint(1,3)) for i in range(3)]
    for p in ps:p['w']=p['l']+k
    ss=[]
    for mat in sorted({p['material'] for p in ps}):
        for z in range(2):
            usable=rng.randint(max(p['l'] for p in ps if p['material']==mat),10)
            ss.append(dict(code=f'{mat}{z}',material=mat,W=usable,C=usable+k,
                           L=usable+h+t+k*(int(h>0)+int(t>0)),cost=rng.randint(1,10),avail=rng.randint(0,3) if z==0 else None))
    return dict(hash='a'*64,parts=ps,stocks=ss,rules=dict(k=k,h=h,t=t,rmin=rmin),
                objectives=['material_cost','stock_count','total_stock_length','scrap_length','distinct_patterns'],
                constraints={'max_pieces_per_pattern':rng.randint(1,4)})


def patterns(cp,j):
    s=cp['stocks'][j]
    if s['avail']==0:return set()
    return {a for a in product(*(range(p['d']+1) if p['material']==s['material'] else (0,) for p in cp['parts']))
            if 0<sum(a)<=cp['constraints'].get('max_pieces_per_pattern',sum(p['d'] for p in cp['parts']))
            and sum(p['w']*v for p,v in zip(cp['parts'],a))<=s['C']}


def metrics(cp,plan):
    out=dict(stock_count=0,material_cost=0,total_stock_length=0,scrap_length=0,reusable_remnant=0,distinct_patterns=len(plan))
    used=Counter(); demand=Counter(); r=cp['rules']
    for j,a,q in plan:
        s=cp['stocks'][j]
        assert type(q) is int and q>0 and a in patterns(cp,j)
        used[j]+=q
        for i,c in enumerate(a):demand[i]+=c*q
        net=sum(p['l']*c for p,c in zip(cp['parts'],a))
        free=s['L']-r['h']-r['t']-r['k']*(int(r['h']>0)+int(r['t']>0)+sum(a)-1)-net
        left=max(0,free-r['k']); rem=left if r['rmin'] and left>=r['rmin'] else 0
        for o,v in dict(stock_count=1,material_cost=s['cost'],total_stock_length=s['L'],scrap_length=s['L']-net-rem,reusable_remnant=rem).items():out[o]+=v*q
    assert all(demand[i]==p['d'] for i,p in enumerate(cp['parts']))
    assert all(s['avail'] is None or used[j]<=s['avail'] for j,s in enumerate(cp['stocks']))
    return out


def all_plans(cp):
    demand=tuple(p['d'] for p in cp['parts']); avail=tuple(s['avail'] for s in cp['stocks'])
    legal=[(j,a) for j in range(len(avail)) for a in sorted(patterns(cp,j))]
    seen=set()
    def dfs(rest,stock,rows):
        state=(rest,stock,tuple(sorted(rows.items())))
        if state in seen:return
        seen.add(state)
        if not any(rest):
            yield [(j,a,q) for (j,a),q in sorted(rows.items())];return
        pivot=next(i for i,q in enumerate(rest) if q)
        for j,a in legal:
            if not a[pivot] or stock[j]==0 or any(c>d for c,d in zip(a,rest)):continue
            remaining=list(stock)
            if remaining[j] is not None:remaining[j]-=1
            r=rows.copy();r[j,a]+=1
            yield from dfs(tuple(d-c for c,d in zip(a,rest)),tuple(remaining),r)
    yield from dfs(demand,avail,Counter())


@pytest.mark.parametrize('seed',range(180))
def test_signed_pricing_equals_complete_enumeration(seed):
    cp=fixture(seed); rng=Random(seed+1); profits=[rng.randint(-10,10) for _ in cp['parts']]
    for j in range(len(cp['stocks'])):
        expected=patterns(cp,j); actual=pricing.price(cp,j,profits)
        if not expected:assert actual is None;continue
        assert actual.value==max(sum(c*y for c,y in zip(a,profits)) for a in expected)
        a=tuple(dict(actual.pattern).get(i,0) for i in range(len(profits)))
        assert a in expected and sum(c*y for c,y in zip(a,profits))==actual.value


def test_signed_pricing_preserves_nonempty_and_excluded_faces():
    cp = {
        "parts": [{"material": "A", "w": w, "d": 1} for w in (4, 2, 3)],
        "stocks": [{"material": "A", "C": 6, "avail": 1}],
        "constraints": {"max_pieces_per_pattern": 2},
    }
    assert pricing.price(cp, 0, [-2, -2, -3]).pattern == ((1, 1),)
    with pytest.raises(pricing.PricingLimit):
        pricing.price(cp, 0, [-2, -2, -3], work_limit=2)
    best = pricing.price(cp, 0, [7, 0, -3])
    assert (best.value, best.pattern) == (7, ((0, 1),))
    alternative = pricing.price_excluding(cp, 0, [7, 0, -3], [best.pattern])
    assert (alternative.value, alternative.pattern) == (7, ((0, 1), (1, 1)))


def test_pricing_keeps_equal_width_demand_and_excluded_alternatives():
    cp = {
        "parts": [{"material": "A", "w": 2, "d": quantity} for quantity in (9, 1, 2, 80)],
        "stocks": [{"material": "A", "C": 6, "avail": 1}],
        "constraints": {"max_pieces_per_pattern": 3},
    }
    profits = [2, 9, 8, 1]
    best = pricing.price(cp, 0, profits)
    assert (best.value, best.pattern) == (25, ((1, 1), (2, 2)))
    alternative = pricing.price_excluding(cp, 0, profits, [best.pattern])
    assert (alternative.value, alternative.pattern) == (19, ((0, 1), (1, 1), (2, 1)))


@pytest.mark.parametrize('seed',range(100))
def test_arc_paths_are_exact_original_code_patterns(seed):
    cp=fixture(seed); graph=af.build(cp); outgoing=defaultdict(list)
    for tail,head,i,q,j,rem in graph.arcs:
        assert tail<head
        outgoing[tail].append((head,i,q,rem))
    for j,source,sink in graph.endpoints:
        found=set()
        def dfs(node,counts):
            if node==sink:
                found.add(tuple(counts));return
            for h,i,q,rem in outgoing[node]:
                a=list(counts)
                if i>=0:a[i]+=q
                dfs(h,a)
        dfs(source,[0]*len(cp['parts']))
        assert found==patterns(cp,j)
    assert {j for j,_,_ in graph.endpoints}=={j for j in range(len(cp['stocks'])) if patterns(cp,j)}


def solve_model(cp, objectives):
    # Independent native MILP test backend, not a proof or production import.
    import numpy as np
    from scipy.optimize import milp, Bounds, LinearConstraint
    from scipy.sparse import coo_matrix
    g=af.build(cp); m=am.model(cp,g)
    rows=[];cols=[];values=[]
    for j,col in enumerate(m.columns):
        for i,v in col:rows.append(i);cols.append(j);values.append(v)
    mat=coo_matrix((values,(rows,cols)),shape=(len(m.lower),len(m.columns))).tocsc()
    constraints=[LinearConstraint(mat,m.lower,m.upper)]
    for o in objectives:
        c=np.array(m.costs[o],dtype=float)
        ans=milp(c,integrality=np.ones(len(c)),bounds=Bounds(0,m.flow_upper),constraints=constraints,
                 options={'time_limit':3,'mip_rel_gap':0.0})
        assert ans.status==0, ans.message
        assert max(abs(v-round(v)) for v in ans.x)<1e-6
        flow=[int(round(v)) for v in ans.x]
        val=am.verify_flow(m,flow)[o]
        constraints.append(LinearConstraint(c,val,val))
    plan=af.decompose(cp,g,flow)
    actual=metrics(cp,plan)
    for o,v in am.verify_flow(m,flow).items():assert v==(-actual[o] if o=='reusable_remnant' else actual[o])
    return actual


@pytest.mark.parametrize('seed',range(24))
def test_compressed_arc_integer_model_against_exhaustive_plan_optimum(seed):
    pytest.importorskip('scipy.optimize')
    cp=fixture(seed); objectives=['material_cost','stock_count','total_stock_length','scrap_length','reusable_remnant']
    def key(v):return tuple(-v[o] if o=='reusable_remnant' else v[o] for o in objectives)
    expected=min(key(metrics(cp,p)) for p in all_plans(cp))
    assert key(solve_model(cp,objectives))==expected


@pytest.mark.parametrize('seed',range(80))
def test_independent_penalty_certificate_valid_for_every_feasible_plan(seed):
    cp=fixture(seed); rng=Random(111+seed); y=[rng.randint(-5,30) for _ in cp['parts']]
    objective='material_cost'; scale=1
    for j,s in enumerate(cp['stocks']):
        if s['avail'] is None:
            p=pricing.price(cp,j,y)
            if p:scale=max(scale,-(-p.value//s['cost']))
    cert=dict(format=proof.FORMAT,canonical_hash=cp['hash'],objective=objective,scale=scale,profits=y)
    lower=proof.check(cp,cert)[objective]
    assert all(lower<=metrics(cp,p)[objective] for p in all_plans(cp))


def test_finite_stock_penalty_stronger_than_unlimited_dual_scale():
    cp=dict(hash='a'*64,parts=[dict(code='P',material='A',l=1,w=1,d=3)],
            stocks=[dict(code='cheap',material='A',L=1,C=1,W=1,cost=1,avail=1),
                    dict(code='costly',material='A',L=1,C=1,W=1,cost=5,avail=None)],
            rules=dict(k=0,h=0,t=0,rmin=0),constraints={},objectives=['material_cost'])
    c=dict(format=proof.FORMAT,canonical_hash=cp['hash'],objective='material_cost',scale=1,profits=[5])
    assert proof.check(cp,c)=={'material_cost':11}
    cp['stocks'][0]['avail']=None
    with pytest.raises(ValueError,match='unbounded_offer'):proof.check(cp,c)
    with pytest.raises(ValueError):proof.check(cp,{**c,'profits':[True]})
    with pytest.raises(ValueError):proof.check(cp,{**c,'canonical_hash':'b'*64})
    with pytest.raises(ValueError):proof.check(cp,{**c,'value':11})


def test_limits_and_interruptions_cannot_publish_partial_graph_or_proof(monkeypatch):
    cp=fixture(8)
    with pytest.raises(af.GraphLimit):af.build(cp,node_limit=2)
    j=next(j for j in range(len(cp['stocks'])) if patterns(cp,j))
    with pytest.raises(pricing.PricingLimit):pricing.price(cp,j,[1]*len(cp['parts']),state_limit=1)
    c=dict(format=proof.FORMAT,canonical_hash=cp['hash'],objective='material_cost',scale=100,profits=[1]*len(cp['parts']))
    monkeypatch.setattr(proof,'MAX_WORK',1)
    with pytest.raises(proof.ProofLimit):proof.check(cp,c)
    class Stop(Exception):pass
    def stop():raise Stop()
    with pytest.raises(Stop):af.build(cp,stop)
    with pytest.raises(Stop):pricing.price(cp,j,[1]*len(cp['parts']),stop)
    with pytest.raises(Stop):proof.check(cp,c,stop)


def test_flow_replay_rejects_noninteger_invalid_and_missing_demand():
    cp=fixture(3);g=af.build(cp);m=am.model(cp,g)
    for flow in ([0]*len(g.arcs),[True]*len(g.arcs),[-1]*len(g.arcs),[1.0]*len(g.arcs),[]):
        with pytest.raises(ValueError):af.decompose(cp,g,flow)
        with pytest.raises(ValueError):am.verify_flow(m,flow)


def test_single_piece_projection_replays_480_types_with_finite_and_unlimited_stock():
    from time import monotonic
    from optimization.canonical import ProblemIn, canonicalize
    from optimization import exact_plan_guard

    cp = canonicalize(ProblemIn(
        parts=[{"code": f"P{i:04}", "length_mm": 501+i, "quantity": 2+i%4, "material": f"M{i%2}"}
               for i in range(480)],
        stocks=[{"code": f"{prefix}-{i}", "material": f"M{i}", "length_mm": 1000,
                 "quantity": supply, "unit_cost": cost}
                for i in range(2) for prefix, supply, cost in (("finite", 1440, 2), ("backup", None, 4))],
        objectives=["material_cost", "stock_count", "scrap_length"],
    ))
    result = am.solve_research(cp, monotonic() + 3)
    assert result["status"] == "feasible" and result["levels_proven"] == 0
    assert not result["search_complete"] and len(result["plan"]) == 480
    checked = exact_plan_guard.check(cp, result["plan"], monotonic() + 2, publication=True)
    assert checked is not None and checked.values["stock_count"] == 1680


def test_branch_price_can_reuse_a_verified_incumbent_without_claiming_a_closed_tree():
    pytest.importorskip("highspy")
    from time import monotonic
    from optimization import exact_branch_price

    cp = fixture(21)
    seed = next(iter(all_plans(cp)))
    found = exact_branch_price.solve(cp, monotonic() + 2, incumbent=seed, node_limit=1)
    assert found["seeded_columns"] and found["status"] == "feasible"
    assert metrics(cp, found["plan"])["material_cost"] <= metrics(cp, seed)["material_cost"]
    assert found["levels_proven"] == 0 and not found["search_complete"]
    if found["frontier"]:
        assert "research_certificate" not in found
    invalid = [(0, (0,) * len(cp["parts"]), 1)]
    assert "seeded_columns" not in exact_branch_price.solve(cp, monotonic() + 2, incumbent=invalid)


class Budget:
    def __init__(self,limit=1000000):self.work=0;self.limit=limit
    def tick(self,n=1):
        self.work+=n
        if self.work>self.limit:raise ValueError('work_limit')


@pytest.mark.parametrize('seed',range(80))
def test_residual_neighborhood_preserves_purchase_and_lexicographic_quality(seed):
    cp=fixture(seed);plans=list(all_plans(cp));p=plans[seed%len(plans)]
    base=metrics(cp,p); checked=SimpleNamespace(plan=p,values=base)
    candidate=exchange.improve(cp,checked,Budget())
    if candidate is None:return
    got=metrics(cp,candidate)
    assert Counter({j:sum(q for s,_,q in candidate if s==j) for j in range(len(cp['stocks']))})==Counter({j:sum(q for s,_,q in p if s==j) for j in range(len(cp['stocks']))})
    assert tuple(got[o] for o in cp['objectives'])<tuple(base[o] for o in cp['objectives'])


def test_residual_concentrates_slack_and_preserves_billion_bar_multiplicity():
    cp=dict(parts=[dict(code='A',material='M',l=2,w=2,d=3*10**9),dict(code='B',material='M',l=3,w=3,d=2*10**9)],
            stocks=[dict(code='S',material='M',L=10,C=10,W=10,cost=2,avail=2*10**9)],rules=dict(k=0,h=0,t=0,rmin=5),
            constraints={},objectives=['material_cost','stock_count','total_stock_length','scrap_length','distinct_patterns'])
    seed=[(0,(3,0),10**9),(0,(0,2),10**9)]
    base=SimpleNamespace(plan=seed)
    b=Budget();candidate=exchange.improve(cp,base,b)
    assert candidate is not None and sum(q for _,_,q in candidate)==2*10**9
    assert [sum(a[i]*q for _,a,q in candidate) for i in range(2)]==[3*10**9,2*10**9]
    assert len(candidate)<=2 and b.work<10000


@pytest.mark.parametrize('seed',range(18))
def test_arc_research_solver_returns_verified_candidate_without_proof_authority(seed):
    import time
    cp=fixture(seed);cp['objectives']=['stock_count','scrap_length','reusable_remnant','distinct_patterns']
    r=am.solve_research(cp,time.monotonic()+3)
    assert r['status']=='feasible' and r['levels_proven']==0 and not r['search_complete']
    actual=metrics(cp,r['plan']); expected=min((v['stock_count'],v['scrap_length'],-v['reusable_remnant']) for v in (metrics(cp,p) for p in all_plans(cp)))
    assert (actual['stock_count'],actual['scrap_length'],-actual['reusable_remnant'])==expected
    assert r['native_levels']==3


@pytest.mark.parametrize('seed',range(30))
def test_root_columns_and_integer_recovery(seed):
    pytest.importorskip('scipy.optimize')
    import time
    from optimization import exact_column_pool as pool
    cp=fixture(seed)
    r=pool.solve(cp,time.monotonic()+3)
    assert r['levels_proven']==0 and not r['search_complete']
    if r['plan'] is not None:metrics(cp,r['plan'])
    if 'research_certificate' in r:
        lower=proof.check(cp,r['research_certificate'])['material_cost']
        assert lower==r['research_lower']
        assert lower<=min(metrics(cp,p)['material_cost'] for p in all_plans(cp))
    # Restricted pool failure is UNKNOWN, never infeasible.
    assert r['status'] in ('unknown','feasible')


def test_root_columns_real_success():
    pytest.importorskip('scipy.optimize')
    import time
    from optimization import exact_column_pool as pool
    cp=dict(hash='a'*64,parts=[dict(code='P',material='A',l=1,w=1,d=3)],
            stocks=[dict(code='cheap',material='A',L=1,C=1,W=1,cost=1,avail=1),
                    dict(code='costly',material='A',L=1,C=1,W=1,cost=5,avail=None)],
            rules=dict(k=0,h=0,t=0,rmin=0),constraints={},objectives=['material_cost'])
    r=pool.solve(cp,time.monotonic()+3)
    assert metrics(cp,r['plan'])['material_cost']==11
    assert proof.check(cp,r['research_certificate'])['material_cost']==11


@pytest.mark.parametrize("seed", range(48))
def test_branch_pricing_excludes_exact_original_columns(seed):
    cp = fixture(seed)
    profits = tuple((i*19+7*seed)%31-15 for i in range(len(cp["parts"])))
    for stock in range(len(cp["stocks"])):
        legal = sorted(patterns(cp, stock))
        excluded = set(legal[seed%3::3])
        blocked = [tuple((i, q) for i, q in enumerate(a) if q) for a in sorted(excluded)]
        answer = pricing.price_excluding(cp, stock, profits, blocked)
        eligible = [a for a in legal if a not in excluded]
        if not eligible:
            assert answer is None
        else:
            assert answer is not None
            amounts = dict(answer.pattern)
            actual = tuple(amounts.get(i, 0) for i in range(len(profits)))
            assert actual in eligible
            assert answer.value == max(sum(x*y for x, y in zip(a, profits, strict=True)) for a in eligible)

        threshold = seed % 17 - 5
        batch = pricing.price_missing(cp, stock, profits, blocked, threshold=threshold, batch_size=4)
        expected = max((sum(x * y for x, y in zip(a, profits, strict=True)) for a in eligible), default=None)
        assert bool(batch.columns) == (expected is not None and expected > threshold)
        if batch.columns:
            assert batch.columns[0][0] == expected
        assert len({vector for _, vector in batch.columns}) == len(batch.columns) <= 4
        for value, vector in batch.columns:
            amounts = dict(vector)
            dense = tuple(amounts.get(i, 0) for i in range(len(profits)))
            assert dense in eligible
            assert value == sum(x * y for x, y in zip(dense, profits, strict=True)) > threshold


def test_branch_price_reprices_fractional_pattern_on_each_face():
    from time import monotonic
    from optimization import exact_branch_price

    cp = {
        "parts": [{"code": code, "material": "M", "l": 5, "w": 5, "d": 1} for code in ("A", "B", "C")],
        "stocks": [{"code": "S", "material": "M", "L": 10, "C": 10, "W": 10, "cost": 1, "avail": 2}],
        "rules": {"k": 0, "h": 0, "t": 0, "rmin": 0},
        "constraints": {},
        "objectives": ["stock_count"],
    }
    stopped = exact_branch_price.solve(cp, monotonic()+3, node_limit=1)
    assert stopped["branches"] == 1 and stopped["frontier"] == 2
    assert stopped["status"] == "unknown" and not stopped["search_complete"]
    found = exact_branch_price.solve(cp, monotonic()+3)
    assert found["branches"] >= 1 and found["priced_children"] >= 1
    assert 0 < found["master_builds"] <= found["nodes"] < found["master_solves"]
    assert found["frontier"] == 0
    assert found["research_root_lower"] == 2
    assert found["status"] == "feasible" and found["levels_proven"] == 0 and not found["search_complete"]
    assert metrics(cp, found["plan"])["stock_count"] == 2


def test_branch_price_recovers_a_physical_seed_without_closing_open_frontier():
    from time import monotonic

    from optimization import exact_branch_price, exact_plan_guard
    from optimization.canonical import ProblemIn, canonicalize

    cp = canonicalize(ProblemIn(
        stocks=[dict(code="F", length_mm=30, quantity=24, unit_cost=3),
                dict(code="U", length_mm=24, unit_cost=4)],
        parts=[dict(code=f"P{i:02d}", length_mm=5 + i % 5, quantity=2 + i % 3) for i in range(24)],
        rules=dict(kerf_mm=1, min_remnant_mm=3),
        constraints=[dict(type="max_pieces_per_pattern", value=4)],
        objectives=["material_cost", "stock_count", "scrap_length"],
    ))
    result = exact_branch_price.solve(cp, monotonic() + 2, node_limit=1)
    assert 24 <= result["phase_one_seed_columns"] <= 48
    assert result["plan"] is not None
    checked = exact_plan_guard.check(cp, result["plan"], monotonic() + 1, publication=True)
    assert checked and checked.values["material_cost"] <= 9200
    assert result["frontier"] and result["levels_proven"] == 0 and "research_certificate" not in result


@pytest.mark.parametrize("seed", range(32))
def test_completed_branch_primary_matches_independent_oracle(seed):
    from time import monotonic
    from optimization import exact_branch_price

    cp = fixture(seed)
    result = exact_branch_price.solve(cp, monotonic()+2)
    assert not result["search_complete"] and result["levels_proven"] == 0
    if result["frontier"] == 0:
        assert result["plan"] is not None
    if result["plan"] is not None:
        value = metrics(cp, result["plan"])["material_cost"]
        optimum = min(metrics(cp, p)["material_cost"] for p in all_plans(cp))
        assert value >= optimum
        if result["frontier"] == 0:
            assert value == optimum
        if "research_certificate" in result:
            from optimization import branch_price_proof

            bound = branch_price_proof.check(cp, result["research_certificate"])["material_cost"]
            assert bound == optimum

@pytest.mark.parametrize("seed", range(24))
def test_fixed_purchase_support_bound_on_every_small_feasible_face(seed):
    from optimization.residual_support import support_count_lower

    cp = fixture(seed)
    for plan in all_plans(cp):
        values = metrics(cp, plan)
        assert support_count_lower(cp, values["stock_count"]) <= values["distinct_patterns"]
