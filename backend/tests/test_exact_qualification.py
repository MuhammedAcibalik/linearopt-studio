"""Qualification regressions for certifier/resource boundaries."""
from fractions import Fraction
from pathlib import Path
import json
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from optimization import exact_k_master, exact_k_runtime, exact_resilient_runtime
from optimization.exact_k_budget import Budget, Stop
from scripts.gate_exact_k_close import ADDRESS_LIMIT, evaluate, validate_receipt
from scripts.profile_exact_k_close import fingerprint
from scripts.profile_exact_k_final import fixture


def test_exact_dual_scale_bounds_combined_denominator():
    budget = Budget(float('inf'), 100)
    assert exact_k_master.dual_scale([Fraction(5, 12), Fraction(-3, 10)], budget) == 60
    values = [Fraction(1, (1 << 1499) + 1), Fraction(1, (1 << 1500) + 1)]
    with pytest.raises(Stop, match='rational_bit_budget'):
        exact_k_master.dual_scale(values, budget)


def test_forwarding_deadline_counts_input_copy(monkeypatch):
    cp = fixture('master-40')
    clock = [100.0]
    original = exact_k_runtime.portfolio.private_snapshot
    received = []

    def copy_snapshot(problem):
        clock[0] += .125
        return original(problem)

    def solve_snapshot(problem, remaining, seed):
        received.append((problem, remaining, seed))
        return {'canonical_hash': cp['hash'], 'status': 'unknown'}

    monkeypatch.setattr(exact_k_runtime.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(exact_k_runtime.portfolio, 'private_snapshot', copy_snapshot)
    monkeypatch.setattr(exact_k_runtime.baseline, 'solve', solve_snapshot)
    assert exact_k_runtime.solve(cp, 1, work_limit=0)['status'] == 'unknown'
    assert received == [(cp, .875, None)]
    assert received[0][0] is not cp


def test_validated_router_reuses_one_owned_snapshot(monkeypatch):
    cp = fixture('master-40')
    seen = []
    old_snapshot = exact_resilient_runtime.old.snapshot

    def validated_snapshot(problem):
        snapshot = old_snapshot(problem)
        seen.append(snapshot)
        return snapshot

    def adaptive(snapshot, start, end, remaining, incumbent):
        assert seen == [snapshot] and cp is not snapshot
        assert snapshot is seen[0] and end - start <= 1 and incumbent is None
        return {'status': 'unknown'}

    monkeypatch.setattr(exact_resilient_runtime.old, 'snapshot', validated_snapshot)
    monkeypatch.setattr(exact_resilient_runtime.previous, '_solve_snapshot', adaptive)
    assert exact_resilient_runtime.solve(cp, 1) == {'status': 'unknown'}


def test_gate_requires_external_case_inventory(tmp_path):
    for arm in ('J', 'K'):
        root = tmp_path / arm / 'optimization'
        root.mkdir(parents=True)
        (root / 'exact.py').write_text('# pinned source')
    (tmp_path / 'fingerprints.json').write_text(json.dumps({arm: fingerprint(tmp_path / arm) for arm in ('J', 'K')}))
    (tmp_path / 'expected_pairs.json').write_text(json.dumps(['master-40_1']))
    with pytest.raises(ValueError, match='expected_inventory'):
        evaluate(tmp_path, tmp_path / 'J', tmp_path / 'K')
    with pytest.raises(ValueError, match='receipt_inventory'):
        evaluate(tmp_path, tmp_path / 'J', tmp_path / 'K', cases=['master-40'], repeat=1)


@pytest.mark.parametrize(('field', 'replacement', 'reason'), [
    ('levels', False, 'unsupported_status'),
    ('levels', 6, 'unsupported_status'),
    ('canonical_hash', '0' * 64, 'canonical_input'),
    ('cpu_s', float('nan'), 'invalid_measurement'),
    ('source_sha256', {}, 'source_fingerprint'),
    ('resources', {'affinity': [4], 'address_limits': [ADDRESS_LIMIT] * 2,
                   'cpu_max': '800000 100000', 'memory_max': str(9 * 1024**3),
                   'swap_max': '0', 'threads': {}}, 'limits'),
])
def test_gate_rejects_fabricated_receipts(field, replacement, reason):
    cp = fixture('shortage')
    source = {'exact.py': '1' * 64}
    row = {'engine': 'J', 'source_sha256': source, 'canonical_hash': cp['hash'],
           'parts': len(cp['parts']), 'pieces': sum(p['d'] for p in cp['parts']),
           'budget': 5, 'python': '3.11.17', 'rss_method': 'proc_VmHWM',
           'limit_bytes': ADDRESS_LIMIT, 'cpu': 4,
           'resources': {'affinity': [4], 'address_limits': [ADDRESS_LIMIT] * 2,
                         'cpu_max': '400000 100000', 'memory_max': str(9 * 1024**3), 'swap_max': '0',
                         'threads': dict.fromkeys(('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS'), '1')},
           'wall_s': .1, 'cpu_s': .1, 'rss_mib': 40, 'plan': None, 'key': None,
           'plan_hash': None, 'levels': 0, 'status': 'unknown'}
    validate_receipt(row, 'J', cp, 5, source)
    row[field] = replacement
    with pytest.raises(ValueError, match=reason):
        validate_receipt(row, 'J', cp, 5, source)
