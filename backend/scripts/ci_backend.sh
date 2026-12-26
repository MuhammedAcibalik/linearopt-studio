#!/usr/bin/env bash
# Run the locked backend suite with the exact official CPython runtime, without
# the setup-python runtime-download API. Source is mounted read-only; only the
# disposable MongoDB network namespace and synthetic evidence directory are used.
set -euo pipefail

: "${GITHUB_WORKSPACE:?Repository checkout is required}"
: "${RUNNER_TEMP:?Synthetic evidence directory is required}"
: "${MONGODB_CONTAINER:?Isolated MongoDB container is required}"
: "${PYTHON_IMAGE:?Immutable Python image is required}"
[[ "$PYTHON_IMAGE" =~ @sha256:[[:xdigit:]]{64}$ ]] || { echo 'Python image must be digest pinned' >&2; exit 1; }
ci_docker=(env -u DOCKER_HOST -u DOCKER_CONTEXT -u DOCKER_TLS -u DOCKER_TLS_VERIFY -u DOCKER_CERT_PATH
  docker --host=unix:///var/run/docker.sock)
ci_cpu_limit=4
ci_memory_limit=5g
ci_full_portfolio=0
case "${1:-}" in
  '') ;;
  full-exact-portfolio) ci_memory_limit=9g; ci_full_portfolio=1 ;;
  *) echo 'Unknown backend qualification lane' >&2; exit 1 ;;
esac
# GNU nproc honors OpenMP thread hints. Probe hardware affinity independently
# from OMP_NUM_THREADS=1, which must continue to limit native solver threads.
for ci_capacity in "$(env -u OMP_NUM_THREADS -u OMP_THREAD_LIMIT nproc)" "$("${ci_docker[@]}" info --format '{{.NCPU}}')"; do
  [[ "$ci_capacity" =~ ^[1-9][0-9]*$ ]] || { echo 'Cannot verify runner CPU capacity' >&2; exit 1; }
  if (( ci_capacity < ci_cpu_limit )); then ci_cpu_limit=$ci_capacity; fi
done
printf '::notice title=Backend container limits::memory=%s cpus=%s\n' "$ci_memory_limit" "$ci_cpu_limit"

ci_trust_args=()
if [[ -n "${CODEX_PROXY_CERT:-}" ]]; then
  # Public CA bundle only. Keep the managed Docker client's proxy defaults.
  ci_trust_args=(--mount type=bind,src=/etc/ssl/certs/ca-certificates.crt,dst=/run/ci-ca.pem,readonly
    --env PIP_CERT=/run/ci-ca.pem --env SSL_CERT_FILE=/run/ci-ca.pem --env REQUESTS_CA_BUNDLE=/run/ci-ca.pem)
fi

"${ci_docker[@]}" run --rm --init \
  --user "$(id -u):$(id -g)" --memory "$ci_memory_limit" --cpus "$ci_cpu_limit" \
  --network "container:$MONGODB_CONTAINER" \
  --volume "$GITHUB_WORKSPACE:$GITHUB_WORKSPACE:ro" --volume "$RUNNER_TEMP:$RUNNER_TEMP:rw" \
  --mount "type=bind,src=$RUNNER_TEMP/mongodb-tools,dst=/run/mongodb-tools,readonly" \
  --mount "type=bind,src=$RUNNER_TEMP/prometheus-tools,dst=/run/prometheus-tools,readonly" \
  --workdir "$GITHUB_WORKSPACE/backend" \
  --env RUNNER_TEMP --env RUN_FULL_EXACT_PORTFOLIO="$ci_full_portfolio" --env RUN_PERF_BENCHMARK --env RUN_DEVELOPMENT_SOAK --env RUN_INVENTORY_REPLICA_TESTS --env PYTHONDONTWRITEBYTECODE=1 \
  --env AUTHZ_TEST_MONGO_URL=mongodb://127.0.0.1:27018 --env MONGO_URL=mongodb://127.0.0.1:27018 \
  --env RECOVERY_TEST_MONGO_URL=mongodb://127.0.0.1:27019 \
  --env PROMETHEUS_BIN=/run/prometheus-tools/prometheus --env PROMTOOL_BIN=/run/prometheus-tools/promtool \
  --env DB_NAME=linearopt_ci_unused --env CORS_ORIGINS=http://127.0.0.1:3000 \
  --env CLERK_SECRET_KEY= --env CLERK_PUBLISHABLE_KEY= \
  --env OPENBLAS_NUM_THREADS=1 --env OMP_NUM_THREADS=1 --env MKL_NUM_THREADS=1 --env NUMEXPR_NUM_THREADS=1 \
  "${ci_trust_args[@]}" "$PYTHON_IMAGE" sh -eu -c '
    export PATH="/run/mongodb-tools:$PATH"
    mongodump --version
    mongorestore --version
    python -c "import sys; assert sys.version_info[:3] == (3, 11, 17), sys.version; print(sys.version)"
    python -m venv /tmp/linearopt-ci-python
    /tmp/linearopt-ci-python/bin/python -m pip install --disable-pip-version-check --no-cache-dir -r requirements.txt
    if [ "$RUN_FULL_EXACT_PORTFOLIO" = 1 ]; then
      export EXACT_INTEGRATION_EVIDENCE="$RUNNER_TEMP/exact-integration"
      mkdir -p "$EXACT_INTEGRATION_EVIDENCE"
      exec /tmp/linearopt-ci-python/bin/python -m pytest \
        "tests/test_solver_integration.py::test_worker_operator_flag_with_real_portfolio_api_and_mongo[full]" \
        -q --tb=short -p no:cacheprovider --junitxml="$RUNNER_TEMP/exact-full-portfolio.xml"
    fi
    /tmp/linearopt-ci-python/bin/python scripts/export_openapi.py --check
    # Keep the time-budgeted structural Exact suite in a fresh interpreter.
    # Preserve its constraints and include its independent receipt in the full gate.
    test_status=0
    /tmp/linearopt-ci-python/bin/python -m pytest tests/test_exact_structural.py \
      -q --tb=short -o cache_dir=/tmp/linearopt-pytest-cache \
      -o junit_suite_name=exact-structural --junitxml="$RUNNER_TEMP/backend-structural.xml" || test_status=$?
    WORKER_EVIDENCE_PATH="$RUNNER_TEMP/worker-measurements.json" \
    MATH_ORACLE_EVIDENCE_PATH="$RUNNER_TEMP/math-oracle.json" \
    /tmp/linearopt-ci-python/bin/python -m pytest tests/test_authorization.py tests/test_data_integrity.py tests/test_inventory.py tests/test_inventory_receipts.py \
      tests/test_optimization.py tests/test_solver_integration.py tests/test_sparse_plan.py tests/test_integer_pricing.py tests/test_infeasibility_replay.py tests/test_infeasibility_view.py tests/test_worker_reliability.py tests/test_mathematical_oracle.py \
      tests/test_proof_adversarial.py tests/test_performance_algorithms.py tests/test_exact_multiplicity.py tests/test_exact_wide.py tests/test_exact_fill_core.py tests/test_exact_runtime.py tests/test_exact_resource_efficiency.py tests/test_exact_universe.py \
      tests/test_operational_integrity.py tests/test_operational_security.py tests/test_disaster_recovery.py tests/test_worker_containment.py \
      tests/test_organization_entitlements.py tests/test_staging_gates.py tests/test_soak_reliability.py \
      tests/test_managed_jobs.py tests/test_large_job_http.py tests/test_cloud_run_wire.py \
      tests/test_task021.py tests/test_task021_r.py tests/test_task021_r2.py tests/test_task021_worker.py \
      tests/test_complementary_fill.py tests/test_stock_units.py \
      -q --tb=short -o cache_dir=/tmp/linearopt-pytest-cache \
      --junitxml="$RUNNER_TEMP/backend-other.xml" || test_status=$?
    /tmp/linearopt-ci-python/bin/python - << "PYTHON"
import os
from pathlib import Path
from xml.etree import ElementTree

directory = Path(os.environ["RUNNER_TEMP"])
report = ElementTree.Element("testsuites")
for filename in ("backend-structural.xml", "backend-other.xml"):
    root = ElementTree.parse(directory / filename).getroot()
    suites = root.findall("testsuite")
    if root.tag != "testsuites" or not any(suite.find("testcase") is not None for suite in suites):
        raise SystemExit(f"Incomplete backend test receipt: {filename}")
    report.extend(suites)
ElementTree.ElementTree(report).write(directory / "backend-results.xml", encoding="utf-8", xml_declaration=True)
PYTHON
    if [ "$test_status" -ne 0 ]; then exit "$test_status"; fi
    if [ "${RUN_INVENTORY_REPLICA_TESTS:-0}" = 1 ]; then
      /tmp/linearopt-ci-python/bin/python -m pytest tests/test_inventory_partition.py tests/test_order_binding.py \
        -q --tb=short -p no:cacheprovider --junitxml="$RUNNER_TEMP/inventory-replica.xml"
    fi
    if [ "${RUN_PERF_BENCHMARK:-0}" = 1 ]; then
      /tmp/linearopt-ci-python/bin/python scripts/benchmark_industrial.py \
        --output "$RUNNER_TEMP/industrial-performance.json" --label hosted-committed-code \
        --repeat 3 --limited-portfolio
    fi
    if [ "${RUN_DEVELOPMENT_SOAK:-0}" = 1 ]; then
      /tmp/linearopt-ci-python/bin/python scripts/staging_soak.py \
        --duration 3600 --interval 5 --tenants 3 --output "$RUNNER_TEMP/development-soak.json"
    fi
  '
