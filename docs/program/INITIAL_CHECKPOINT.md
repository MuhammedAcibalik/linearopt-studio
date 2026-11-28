# Initial engineering checkpoint — evidence and limits

Base commit `15a0036b58176cf2461229ba83c7e4465df13327` (015U). Program branch `codex/task-017-engineering-program` is a separate candidate. The original 015V/016/017 tasks are not marked complete.

## Executed in the isolated tool environment

- Python 3.13.5, Linux, 4-CPU cgroup quota, 4 GiB cgroup memory limit (not the official Python 3.11.17 / 4 CPU / 9 GiB product qualification environment).
- `PYTHONPATH=backend python -m pytest -q backend/tests/test_exact_program_residual.py backend/tests/test_exact_program_governance.py --junitxml=program-isolated-tests.xml`: 540 passed, no failures or skips. Includes 400 deterministic small full-plan oracles checking all feasible fixed count/length faces, 100 independent exact one-bar reachability checks, adversarial/fallback/multiplicity tests and 27 governance/economics tests. The locally copied existing `backend/policy.py` Git blob matches 015U `bceb09b1f18fa3af673376291b29462f963a4f36`.
- Independent single-piece-per-bar fixture: existing one-final-kerf envelope allows scrap 1, new bound 3 equals enumerated plan optimum; original-code support singleton coverage tested. No universal performance claim.
- `stocks200cost` reconstruction from `profile_exact_resilient.py` and `profile_exact_adaptive.py`: canonical hash `34cf0bfbd6268881fe4a8c99af91fb5cdf935986578d9ef51814747813face15`, 78847 pieces, fixed prior reported prefix (990736, 7288, 3613630192), residual slack 196361, gross waste 49872036. Residual lower = 49676000 (unchanged); support lower = 28 (not proof of final support optimum). Twenty kernel measurements median approximately 0.50 ms, not API/Worker benchmark. Historical physical plan was not available/replayed here. No new 4/5 or 5/5 claim.
- Offline template ledger correctly returns exit 2, NO_GO, all 38 gates not ready, production_authorized false. Synthetic passing gate tests validate receipt plumbing, not real deployment evidence.

## Not executed in this environment

Complete private repository checkout, pinned-runtime backend/Worker/MongoDB integration, actual four-solver portfolio, old-mode performance, 23 historical replays, 26-pair resource gate, frontend checks, hosted CI, real Clerk, delegated containment, protected soak/alert/restore and commercial sandbox/pilot. New integration tests are included for actual repository execution. Source changes are intentionally restricted to local opt-in, offline tools and independent proof readers; no inventory, concurrency, payment or production behavior is claimed implemented. No live provider or Vercel account operations. Production NO-GO.
