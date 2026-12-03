"""Offline program gates and commercial scenario arithmetic."""
from copy import deepcopy
from decimal import Decimal
import hashlib
import json
from pathlib import Path

import pytest

from policy import PLANS
from scripts import verify_engineering_program as gate, commercial_economics as econ

SHA = "a"*40
CONTRACT = {"schema":"linearopt-engineering-program/v1","stages":[
    {"id":"A","depends_on":[],"gates":[{"id":"math","scope":"kernel","acceptance":"oracle"}]},
    {"id":"B","depends_on":["A"],"gates":[{"id":"product","scope":"local_4cpu_9g","acceptance":"portfolio"}]},
    {"id":"C","depends_on":[],"gates":[{"id":"other","scope":"protected_staging","acceptance":"actual"}]},
]}


def file_record(root,path,data):
    p=root/path
    p.write_text(json.dumps(data),encoding="utf-8")
    return {"path":path,"sha256":hashlib.sha256(p.read_bytes()).hexdigest()}


def receipt(root,gate_id,scope,**changes):
    artifact=file_record(root,gate_id+"-artifact.json",{"synthetic_test_only":True})
    return file_record(root,gate_id+".json",{"schema":gate.SCHEMA,"gate_id":gate_id,
        "source_sha":SHA,"scope":scope,"status":"PASS","command":"synthetic fixture",
        "environment":{"fixture":True},"artifacts":[artifact],**changes})


def ledger(root):
    return {"schema":gate.SCHEMA,"candidate_sha":SHA,"gates":{
        "math":{"status":"PASS","receipt":receipt(root,"math","kernel")},
        "product":{"status":"PASS","receipt":receipt(root,"product","local_4cpu_9g")}}}


def test_dependencies_and_review_only(tmp_path):
    result=gate.verify(CONTRACT,ledger(tmp_path),tmp_path,SHA,"B")
    assert result["decision"]=="READY_FOR_INDEPENDENT_REVIEW"
    assert not result["production_authorized"]
    assert [r["gate"] for r in result["gates"]]==["math","product"]


@pytest.mark.parametrize("status",["FAIL","BLOCKED","NOT_RUN","UNRESOLVED","DEFERRED_USER"])
def test_nonpass_dependency_blocks_even_if_later_claim_pass(tmp_path,status):
    obj=ledger(tmp_path)
    obj["gates"]["math"]={"status":status,"reason":"not qualified"}
    assert gate.verify(CONTRACT,obj,tmp_path,SHA,"B")["decision"]=="NO_GO"


@pytest.mark.parametrize("changes",[{"source_sha":"b"*40},{"scope":"kernel"},{"status":"FAIL"},{"command":""},{"environment":{}},{"artifacts":[]}])
def test_reject_mismatched_receipts(tmp_path,changes):
    obj=ledger(tmp_path)
    scope=changes.get("scope","local_4cpu_9g")
    overrides={k:v for k,v in changes.items() if k!="scope"}
    obj["gates"]["product"]["receipt"]=receipt(tmp_path,"product",scope,**overrides)
    r=gate.verify(CONTRACT,obj,tmp_path,SHA,"B")
    assert r["decision"]=="NO_GO" and r["gates"][-1]["integrity"]=="INVALID"


@pytest.mark.parametrize("path",["../escape","/tmp/escape","C:\\temp\\escape"])
def test_paths_cannot_escape_evidence_root(tmp_path,path):
    obj=ledger(tmp_path)
    obj["gates"]["product"]["receipt"]["path"]=path
    assert gate.verify(CONTRACT,obj,tmp_path,SHA,"B")["decision"]=="NO_GO"


def test_hash_and_symlink_tamper(tmp_path):
    obj=ledger(tmp_path)
    (tmp_path/"math-artifact.json").write_text("tampered")
    assert gate.verify(CONTRACT,obj,tmp_path,SHA,"B")["decision"]=="NO_GO"
    obj=ledger(tmp_path)
    (tmp_path/"symlink").symlink_to(tmp_path/"math.json")
    obj["gates"]["math"]["receipt"]["path"]="symlink"
    assert gate.verify(CONTRACT,obj,tmp_path,SHA,"B")["decision"]=="NO_GO"


def test_contract_cycle_and_revision_rejected(tmp_path):
    obj=ledger(tmp_path)
    with pytest.raises(ValueError): gate.verify(CONTRACT,obj,tmp_path,"b"*40,"B")
    broken=deepcopy(CONTRACT)
    broken["stages"][0]["depends_on"]=["B"]
    with pytest.raises(ValueError): gate.verify(broken,obj,tmp_path,SHA,"B")


def test_duplicate_json_rejected(tmp_path):
    p=tmp_path/"dup.json"
    p.write_text('{"status":"FAIL","status":"PASS"}')
    with pytest.raises(ValueError): gate.read_json(p)


def scenario():
    # Explicitly synthetic numbers, never commercial prices or rates.
    return {"currency":"TRY","plan":"professional","monthly_jobs":100,
            "cpu_seconds_per_job":"360","gib_seconds_per_job":"720","cpu_hour_rate":"2",
            "gib_hour_rate":"1","other_variable_per_job":"0.6","monthly_fixed_cost":"50",
            "payment_fee_rate":"0.05","payment_fixed_fee":"0","target_margin":"0.25","monthly_price":"300",
            "available_cpu":"16","available_gib":"32","reserved_cpu_per_job":"2","reserved_gib_per_job":"4",
            "provider_job_limit":20,"tenant_job_limit":10,"p95_job_wall_seconds":"120"}


def test_exact_economics_and_authoritative_plan_limit():
    r=econ.model(scenario(),PLANS)
    assert Decimal(r["variable_cost_per_delivered_job"])==1
    assert Decimal(r["monthly_cost_at_scenario_volume"])==165
    assert Decimal(r["monthly_contribution"])==135
    assert r["minimum_monthly_price_at_target_margin"]=="214.29"
    assert r["scenario_job_allowance_at_target_margin"]==160
    assert r["simultaneous_reservation_upper_limit"]==2
    assert r["idealized_jobs_per_hour_at_p95_wall"]=="60"


@pytest.mark.parametrize("field,value",[("monthly_jobs",True),("cpu_hour_rate",0.2),("gib_hour_rate","NaN"),
    ("target_margin","0.95"),("reserved_cpu_per_job","0"),("currency","TL"),("plan","invented")])
def test_bad_commercial_inputs(field,value):
    with pytest.raises(ValueError): econ.model({**scenario(),field:value},PLANS)


def test_low_capacity_and_uncovered_fixed_cost():
    r=econ.model({**scenario(),"available_gib":"1","monthly_price":"10"},PLANS)
    assert r["simultaneous_reservation_upper_limit"]==0
    assert r["scenario_job_allowance_at_target_margin"]==0
    assert r["fixed_cost_not_covered_at_target_margin"]


def test_exact_fraction_boundary():
    s={**scenario(),"cpu_seconds_per_job":"1","cpu_hour_rate":"1","gib_hour_rate":"0",
       "other_variable_per_job":"0","monthly_fixed_cost":"0","payment_fee_rate":"0","target_margin":"0",
       "monthly_price":"1","monthly_jobs":3600}
    r=econ.model(s,PLANS)
    assert r["scenario_job_allowance_at_target_margin"]==3600
    assert r["minimum_monthly_price_at_target_margin"]=="1.00"
