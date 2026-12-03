"""Offline engineering evidence integrity preflight; never a release authority.

Only claimed PASS receipts from the exact candidate SHA and required scope
are eligible. Hashes establish byte identity, NOT truth, reviewer identity,
provenance of a measurement, or authorization to deploy.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re

SCHEMA = "linearopt-program-evidence/v1"
SHA = re.compile(r"[0-9a-f]{40}\Z")
DIGEST = re.compile(r"[0-9a-f]{64}\Z")
STATES = {"PASS", "FAIL", "BLOCKED", "NOT_RUN", "UNRESOLVED", "DEFERRED_USER"}
MAX_JSON = 4 * 1024 * 1024
MAX_ARTIFACT = 256 * 1024 * 1024


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read_json(path):
    require(path.is_file() and path.stat().st_size <= MAX_JSON, "json_size_or_type")
    def unique(pairs):
        obj = {}
        for key, value in pairs:
            require(key not in obj, "duplicate_json_key")
            obj[key] = value
        return obj
    def invalid_constant(value):
        raise ValueError("nonfinite_json_value")
    with path.open(encoding="utf-8") as stream:
        return json.load(stream, object_pairs_hook=unique, parse_constant=invalid_constant)


def checked_file(root, record, *, max_bytes=MAX_ARTIFACT):
    require(type(record) is dict and set(record) == {"path", "sha256"}, "bad_file_record")
    raw, digest = record["path"], record["sha256"]
    require(type(raw) is str and 0 < len(raw) <= 512 and "\\" not in raw and ":" not in raw,
            "bad_relative_path")
    require(type(digest) is str and DIGEST.fullmatch(digest), "bad_sha256")
    path = PurePosixPath(raw)
    require(not path.is_absolute() and ".." not in path.parts and path.parts, "path_escape")
    root = root.resolve(strict=True)
    resolved = root
    for part in path.parts:
        resolved = resolved / part
        require(not resolved.is_symlink(), "symlink_not_allowed")
    resolved = resolved.resolve(strict=True)
    require(resolved.is_relative_to(root) and resolved.is_file(), "artifact_outside_root")
    require(resolved.stat().st_size <= max_bytes, "artifact_too_large")
    h = hashlib.sha256()
    count = 0
    with resolved.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b""):
            count += len(chunk)
            require(count <= max_bytes, "artifact_too_large")
            h.update(chunk)
    require(h.hexdigest() == digest, "artifact_hash_mismatch")
    return resolved


def validate_contract(contract):
    require(contract.get("schema") == "linearopt-engineering-program/v1", "bad_program_schema")
    stages = contract["stages"]
    require(type(stages) is list and 0 < len(stages) <= 64, "bad_stages")
    by_id, gate_ids = {}, set()
    for stage in stages:
        require(type(stage) is dict and type(stage.get("id")) is str and stage["id"] not in by_id, "duplicate_stage")
        require(type(stage.get("depends_on")) is list and len(set(stage["depends_on"])) == len(stage["depends_on"])
                and set(stage["depends_on"]) <= set(by_id), "invalid_or_forward_dependency")
        require(type(stage.get("gates")) is list and stage["gates"], "no_stage_gates")
        for gate in stage["gates"]:
            require(type(gate.get("id")) is str and gate["id"] not in gate_ids and
                    type(gate.get("scope")) is str and gate["scope"] and gate.get("acceptance"), "invalid_gate")
            gate_ids.add(gate["id"])
        by_id[stage["id"]] = stage
    require(len(gate_ids) <= 256, "too_many_gates")
    return by_id, gate_ids


def verify(contract, ledger, root, sha, target):
    require(type(sha) is str and SHA.fullmatch(sha), "bad_candidate_sha")
    stages, gate_ids = validate_contract(contract)
    require(target in stages, "unknown_target")
    require(ledger.get("schema") == SCHEMA and ledger.get("candidate_sha") == sha, "wrong_ledger_revision")
    entries = ledger.get("gates", {})
    require(type(entries) is dict and set(entries) <= gate_ids, "unknown_gate_id")
    for item in entries.values():
        require(type(item) is dict and item.get("status") in STATES, "bad_gate_status")
        require(set(item) == ({"status", "receipt"} if item["status"] == "PASS" else {"status", "reason"}),
                "bad_ledger_entry")
        if item["status"] != "PASS":
            require(type(item["reason"]) is str and item["reason"].strip(), "missing_nonpass_reason")
    needed = set()
    def add(stage):
        if stage in needed:
            return
        needed.add(stage)
        for dependency in stages[stage]["depends_on"]:
            add(dependency)
    add(target)
    rows, used = [], set()
    for stage in contract["stages"]:
        if stage["id"] not in needed:
            continue
        for gate in stage["gates"]:
            item = entries.get(gate["id"], {"status":"NOT_RUN", "reason":"no receipt"})
            row = {"stage":stage["id"], "gate":gate["id"], "required_scope":gate["scope"],
                   "claimed_status":item["status"], "integrity":"NOT_READY"}
            if item["status"] != "PASS":
                row["reason"] = item["reason"]
            else:
                try:
                    receipt_path = checked_file(root, item["receipt"], max_bytes=MAX_JSON)
                    require(receipt_path not in used, "receipt_reused_for_another_gate")
                    used.add(receipt_path)
                    receipt = read_json(receipt_path)
                    require(set(receipt) == {"schema", "gate_id", "source_sha", "scope", "status", "command", "environment", "artifacts"},
                            "bad_receipt_schema")
                    require(receipt["schema"] == SCHEMA and receipt["gate_id"] == gate["id"] and
                            receipt["source_sha"] == sha and receipt["scope"] == gate["scope"] and receipt["status"] == "PASS", "wrong_receipt_scope_or_revision")
                    require(type(receipt["command"]) is str and receipt["command"].strip() and
                            type(receipt["environment"]) is dict and receipt["environment"], "missing_execution_provenance")
                    artifacts = receipt["artifacts"]
                    require(type(artifacts) is list and 0 < len(artifacts) <= 32, "missing_or_excess_artifacts")
                    verified = [checked_file(root, artifact) for artifact in artifacts]
                    require(receipt_path not in verified and len(set(verified)) == len(verified), "invalid_artifact_set")
                    row["integrity"] = "REVIEW_REQUIRED"
                    row["receipt"] = item["receipt"]["path"]
                except (ValueError, OSError, TypeError, KeyError, AttributeError) as exc:
                    row["reason"] = str(exc)
                    row["integrity"] = "INVALID"
            rows.append(row)
    complete = all(r["integrity"] == "REVIEW_REQUIRED" for r in rows)
    return {"candidate_sha":sha,"target":target,"decision":"READY_FOR_INDEPENDENT_REVIEW" if complete else "NO_GO",
            "production_authorized":False,"warning":"Integrity only; independently review acceptance, actual test contents and authorization.","gates":rows}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--contract",type=Path,required=True)
    p.add_argument("--ledger",type=Path,required=True)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--sha",required=True)
    p.add_argument("--target",default="017F")
    a=p.parse_args()
    try:
        report=verify(read_json(a.contract),read_json(a.ledger),a.root,a.sha,a.target)
    except (ValueError,OSError,TypeError,KeyError,AttributeError) as exc:
        report={"decision":"NO_GO","production_authorized":False,"error":str(exc)}
    print(json.dumps(report,indent=2,ensure_ascii=False))
    return 0 if report["decision"]=="READY_FOR_INDEPENDENT_REVIEW" else 2


if __name__=="__main__":
    raise SystemExit(main())
