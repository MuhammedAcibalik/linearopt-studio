"""Replay source-bound, paired research measurements with explicit checks."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path

from optimization import exact_plan_guard
from optimization import exact_resilient_evidence as evidence
from scripts.adversarial_lab import check_plan
from scripts.profile_exact_k_close import expected_pairs, fingerprint
from scripts.profile_exact_k_final import fixture

ADDRESS_LIMIT = 768 * 1024**2
THREADS = ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS')
METRICS = ('wall_s', 'cpu_s', 'rss_mib')


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def load(path, byte_limit=32 * 1024**2):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), 'duplicate_json_keys')
        return result

    with path.open('rb') as file:
        data = file.read(byte_limit + 1)
    require(len(data) <= byte_limit, 'receipt_size')
    return json.loads(data, object_pairs_hook=unique)


def validate_receipt(receipt, arm, cp, budget, source):
    require(type(receipt) is dict and receipt.get('engine') == arm, 'receipt_arm')
    require(receipt['source_sha256'] == source, 'source_fingerprint')
    require(receipt['canonical_hash'] == cp['hash'] and type(receipt['parts']) is int
            and receipt['parts'] == len(cp['parts']) and type(receipt['pieces']) is int
            and receipt['pieces'] == sum(p['d'] for p in cp['parts']), 'canonical_input')
    require(type(receipt['budget']) in (int, float) and receipt['budget'] == budget
            and receipt['python'] == '3.11.17' and receipt['rss_method'] == 'proc_VmHWM'
            and receipt['limit_bytes'] == ADDRESS_LIMIT and type(receipt['cpu']) is int, 'runtime')
    limits = receipt['resources']
    require(type(limits['affinity']) is list and all(type(cpu) is int for cpu in limits['affinity'])
            and limits['affinity'] == [receipt['cpu']] and limits['address_limits'] == [ADDRESS_LIMIT] * 2
            and limits['cpu_max'].split() == ['400000', '100000']
            and limits['memory_max'] == str(9 * 1024**3) and limits['swap_max'] == '0'
            and limits['threads'] == dict.fromkeys(THREADS, '1'), 'limits')
    require(all(type(receipt.get(m)) in (int, float) and math.isfinite(receipt[m])
                and receipt[m] >= 0 for m in METRICS), 'invalid_measurement')
    plan, key = receipt['plan'], receipt['key']
    require(type(receipt['levels']) is int and receipt['levels'] == 0
            and receipt['status'] in ('feasible', 'unknown')
            and (receipt['status'] == 'feasible') == (plan is not None) == (key is not None), 'unsupported_status')
    if plan is not None:
        require(type(key) is list and all(type(x) is int for x in key), 'invalid_key')
        digest = sha256(json.dumps(plan, separators=(',', ':')).encode()).hexdigest()
        require(receipt['plan_hash'] == digest, 'plan_fingerprint')
    else:
        require(receipt['plan_hash'] is None, 'unexpected_plan_fingerprint')
    checked, _ = check_plan(cp, plan)
    require((list(checked) if checked is not None else None) == key, 'physical_result')


def evaluate(root, frozen, candidate, *, cases=None, repeat=0, budget=5):
    expected = expected_pairs(cases, repeat)
    sources = {'J': fingerprint(frozen), 'K': fingerprint(candidate)}
    require(all(sources.values()) and load(root / 'fingerprints.json') == sources, 'source_inventory')
    declared = load(root / 'expected_pairs.json')
    require(type(declared) is list and len(declared) == len(expected)
            and set(declared) == set(expected), 'expected_inventory')
    found = {p.name for p in root.glob('*_[JK].json')}
    required = {f'{name}_{arm}.json' for name in expected for arm in ('J', 'K')}
    require(found == required, 'receipt_inventory')
    rows = []
    for name, case in sorted(expected.items()):
        row = {'pair': name, 'case': case, 'quality': 'incomplete', 'time': 'unmeasured',
               'cpu': 'unmeasured', 'memory': 'unmeasured'}
        try:
            cp = fixture(case)
            a, b = [load(root / f'{name}_{arm}.json') for arm in ('J', 'K')]
            for arm, receipt in (('J', a), ('K', b)):
                require(receipt['case'] == case, 'wrong_case')
                validate_receipt(receipt, arm, cp, budget, sources[arm])
            require(a['cpu'] == b['cpu'] and a['resources'] == b['resources'], 'unmatched_limits')
            x, y = a['key'], b['key']
            shortage = None
            if x is None and y is None:
                shortage = evidence.bounds(cp)
                quality = 'independent_shortage' if shortage and shortage.get('infeasible_relaxation') is True else 'both_unknown'
            elif x is None:
                quality = 'new_plan'
            elif y is None:
                quality = 'lost_plan'
            else:
                quality = 'same' if y == x else 'better' if y < x else 'regression'
            time_ok = b['wall_s'] <= a['wall_s'] + max(.005, a['wall_s'] * .02) and max(a['wall_s'],b['wall_s']) <= budget + .05
            cpu_ok = b['cpu_s'] <= a['cpu_s'] + max(.005, a['cpu_s'] * .02)
            memory_ok = b['rss_mib'] <= a['rss_mib'] + max(2, a['rss_mib'] * .02)
            row.update(quality=quality, time='pass' if time_ok else 'regression',
                       cpu='pass' if cpu_ok else 'regression', memory='pass' if memory_ok else 'regression',
                       J_key=x,K_key=y,shortage=shortage,
                       **{f'{arm}_{metric}':receipt[metric] for arm,receipt in (('J',a),('K',b)) for metric in METRICS})
        except (AssertionError, ValueError, OSError, TypeError, KeyError, IndexError,
                ArithmeticError, MemoryError, exact_plan_guard.PlanStop) as error:
            row['reason'] = str(error) or type(error).__name__
        rows.append(row)
    counts = {k:dict(Counter(row[k] for row in rows)) for k in ('quality','time','cpu','memory')}
    accepted_quality = {'same','better','new_plan','independent_shortage'}
    gates = {k:('PASS' if counts[k] and not set(counts[k]) - (accepted_quality if k=='quality' else {'pass'})
                else 'BLOCKED') for k in counts}
    if not set(counts['quality']) & (accepted_quality - {'independent_shortage'}):
        gates['quality'] = 'BLOCKED'
    return {'pairs':len(rows),'counts':counts,'gates':gates,'activation':'BLOCKED','rows':rows}


def main():
    parser = argparse.ArgumentParser()
    for argument in ('pairs', 'output', 'frozen', 'candidate'):
        parser.add_argument('--' + argument, type=Path, required=True)
    parser.add_argument('--case', action='append')
    parser.add_argument('--repeat', type=int, default=0)
    parser.add_argument('--budget', type=float, default=5)
    args = parser.parse_args()
    try:
        result = evaluate(args.pairs, args.frozen, args.candidate, cases=args.case, repeat=args.repeat, budget=args.budget)
    except (ValueError, OSError, TypeError, KeyError, MemoryError) as error:
        result = {'gates':dict.fromkeys(('quality','time','cpu','memory'),'BLOCKED'),
                  'activation':'BLOCKED','error':str(error)}
    with args.output.open('x', encoding='utf8') as file:
        json.dump(result, file, indent=2)
    print({k:v for k,v in result.items() if k!='rows'})
    return 0 if all(state=='PASS' for state in result['gates'].values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
