import copy,json
import pytest
from scripts.gate_exact_portfolio import classify,evaluate


def pair():
    a=dict(case='fixed',canonical_hash='a'*64,budget=5,cpu=0,limit_bytes=805306368,python='3.13.5',parts=1,pieces=10,engine='J',levels=0,status='feasible',key=[4,10],plan=[[0,[2],5]],wall_s=.1,cpu_s=.1,rss_mib=90,plan_hash='x')
    b={**copy.deepcopy(a),'engine':'K'};return a,b

@pytest.mark.parametrize('kind,expected',[('equal','same'),('better','better'),('regression','quality_regression'),('lost','lost_plan'),('new','new_plan'),('unknown','both_unknown'),('hash','incomparable'),('missing','incomparable'),('proof','invalid_authority'),('bad_key','invalid_envelope'),('bool','invalid_envelope'),('nan','invalid_metrics'),('missing_plan','invalid_envelope'),('different_length','incomparable')])
def test_classifier(kind,expected):
    a,b=pair()
    if kind=='better':b['key']=[3,11]
    elif kind=='regression':b['key']=[4,11]
    elif kind in ('lost','unknown'):b.update(key=None,plan=None,status='unknown')
    if kind in ('new','unknown'):a.update(key=None,plan=None,status='unknown')
    elif kind=='hash':b['canonical_hash']='b'*64
    elif kind=='missing':del a['cpu'];del b['cpu']
    elif kind=='proof':b['levels']=1
    elif kind=='bad_key':b['key']='x'
    elif kind=='bool':b['key']=[True,10]
    elif kind=='nan':b['wall_s']=float('nan')
    elif kind=='missing_plan':b['plan']=None
    elif kind=='different_length':b['key']=[4]
    assert classify(a,b)==expected


def test_gate_missing_and_regression(tmp_path):
    a,b=pair();(tmp_path/'x_J.json').write_text(json.dumps(a))
    assert evaluate(tmp_path)['quality_gate']=='BLOCKED'
    (tmp_path/'x_K.json').write_text(json.dumps(b));assert evaluate(tmp_path)['quality_gate']=='PASS'
    b['key']=[5,10];(tmp_path/'x_K.json').write_text(json.dumps(b));assert evaluate(tmp_path)['quality_gate']=='BLOCKED'
