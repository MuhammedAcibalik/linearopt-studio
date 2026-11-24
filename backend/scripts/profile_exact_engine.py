"""Synthetic TASK 006B process and proof profile. Run inside a bounded Linux container."""
import argparse
import json
import os
from pathlib import Path
import re
from stat import S_ISREG
import sys
import time
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from execution_process import Execution, arm_subreaper
from optimization import certification
from optimization.canonical import ProblemIn, canonicalize

INDUSTRIAL = {
    "300x50k": (300, 50_000), "300x100k": (300, 100_000),
    "600x50k": (600, 50_000), "600x100k": (600, 100_000),
}
CASES = ("small", "medium", *INDUSTRIAL, "adversarial")


def _counter(path):
    return {key: int(value) for key, value in (line.split() for line in path.read_text().splitlines())} if path.exists() else {}


def _workspace_bytes(directory):
    def check_error(error):
        if not isinstance(error, FileNotFoundError):
            raise error

    size = 0
    for root, _, files in os.walk(directory, onerror=check_error):
        for name in files:
            try:
                entry = (Path(root) / name).stat()
                if S_ISREG(entry.st_mode):
                    size += entry.st_size
            except FileNotFoundError:
                pass  # Solver cleanup can remove a tree during a sample.
    return size


def fixture(case):
    if case == "small":
        return canonicalize(ProblemIn(stocks=[{"code": "S", "length_mm": "12"}], parts=[
            {"code": "A", "length_mm": "7", "quantity": 3},
            {"code": "B", "length_mm": "4", "quantity": 3},
        ], objectives=["stock_count"]))
    if case == "adversarial":
        return canonicalize(ProblemIn(stocks=[
            {"code": "A", "length_mm": "101", "quantity": 60}, {"code": "B", "length_mm": "82"},
        ], parts=[{"code": f"P{i}", "length_mm": str(14 + i % 23), "quantity": 12} for i in range(48)],
            rules={"kerf_mm": "0.25", "head_trim_mm": "2", "tail_trim_mm": "1", "min_remnant_mm": "9"},
            constraints=[{"type": "max_pieces_per_pattern", "value": 5}],
            objectives=["stock_count", "distinct_patterns", "scrap_length"]))
    rows, pieces = INDUSTRIAL.get(case, (24, 360))
    parts = [{"code": f"P{i+1:04}", "length_mm": str(200 + i % 301), "material": "DEFAULT",
              "quantity": pieces // rows + int(i < pieces % rows)} for i in range(rows)]
    # The browser fixture edits the first two quantities before submitting.
    parts[0]["quantity"] += 1
    parts[1]["quantity"] -= 1
    objectives = ["stock_count"] if case == "medium" else ["stock_count", "scrap_length"]
    return canonicalize(ProblemIn(stocks=[{"code": "S6000", "length_mm": "1000", "unit_cost": "0"}],
                                  parts=parts, objectives=objectives))


def measure(case, budget, repetition, cancel=False, canonical=None):
    cp = canonical if canonical is not None else fixture(case)
    claim = {"execution_id": str(uuid4()), "canonical": cp, "mode": "exact", "solvers": [],
             "time_limit_s": budget, "inject_failures": {}}
    bound = certification.relaxation_bounds(cp)[cp["objectives"][0]]
    candidates = []
    cgroup = Path("/sys/fs/cgroup")
    cpu_before = _counter(cgroup / "cpu.stat").get("usage_usec")
    started = time.monotonic()
    execution = Execution(claim)
    peak_files = _workspace_bytes(execution.directory)
    cancellation_at = None
    exact_started = None
    result = {}
    host_events = Path("/sys/fs/cgroup/memory.events")
    oom_before = host_events.read_text() if host_events.exists() else None
    try:
        while execution.process.poll() is None:
            execution.pulse()
            execution.sample()
            peak_files = max(peak_files, _workspace_bytes(execution.directory))
            now = time.monotonic()
            for event in execution.events():
                stage = event.get("stage")
                if stage == "INCUMBENT" and isinstance(event.get("objective"), list):
                    value = event["objective"]
                    candidates.append({"at_s": round(now - started, 4), "key": value,
                                       "relaxation_gap": round((value[0] - bound) / max(1, abs(value[0])), 6)})
                if stage == "RUNNING" and event.get("solver") == "exact":
                    exact_started = now
            if cancel and exact_started is not None and now - exact_started >= .25:
                cancellation_at = now
                break
            if now - started > budget + 20:
                raise TimeoutError("synthetic profile exceeded the outer deadline")
            time.sleep(.04)
        if not cancel:
            envelope = execution.result()
            if not envelope or "result" not in envelope:
                raise RuntimeError("synthetic execution returned no valid envelope")
            result = envelope["result"]
            assert certification.verify_result(cp, result)
    finally:
        ended = time.monotonic()
        peak_files = max(peak_files, _workspace_bytes(execution.directory))
        metrics = execution.stop()

    attempts = []
    for attempt in result.get("attempts", []):
        data = {k: attempt[k] for k in ("solver", "version", "outcome", "verified", "objective", "duration_s",
                                       "cpu_s", "peak_rss_mb", "reason", "model", "process_diagnostics") if k in attempt}
        # Preserve baseline's safe numeric exit code in the comparison.
        match = re.fullmatch(r"process exited with code (-?\d+)", attempt.get("error") or "")
        if match:
            data["legacy_exit_code"] = int(match.group(1))
        attempts.append(data)
    def memory_events(text):
        return {k: int(v) for k, v in (line.split() for line in text.splitlines())} if text is not None else None
    before = memory_events(oom_before)
    after = memory_events(host_events.read_text()) if before is not None else None
    cpu_after = _counter(cgroup / "cpu.stat").get("usage_usec")
    return {"case": case, "problem_hash": cp["hash"], "rows": len(cp["parts"]), "pieces": sum(p["d"] for p in cp["parts"]),
            "objectives": cp["objectives"], "budget_s": budget, "repetition": repetition,
            "wall_s": round(ended - started, 4), "incumbent_events": candidates, "timings": result.get("timings"),
            "status": result.get("status"), "verified": result.get("verification", {}).get("valid"),
            "best_solver": result.get("best_solver"), "bounds": result.get("bounds"),
            "proof_levels": result.get("certification", {}).get("levels_proven"),
            "proof_formats": [c["format"] for c in result.get("certification", {}).get("certificates", [])],
            "conditional_bounds": result.get("certification", {}).get("conditional_bounds", []),
            "objective_vector": result.get("objective_vector"), "kpis": result.get("kpis"),
            "certified_bounds": result.get("certified_bounds"),
            "primary_absolute_gap": (result["bounds"]["upper"] - result["bounds"]["lower"]) if result.get("bounds") else None,
            "attempts": attempts, "strategy": result.get("strategy"), "cleanup": metrics,
            "container_cpu_s": (cpu_after - cpu_before) / 1_000_000 if cpu_before is not None and cpu_after is not None else None,
            "sampled_workspace_peak_bytes": peak_files,
            "cancellation_cleanup_s": round(time.monotonic() - cancellation_at, 4) if cancellation_at else None,
            "container_memory_events_delta": {k: after[k] - before[k] for k in before} if before is not None else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", action="append", choices=CASES)
    parser.add_argument("--budget", type=int, choices=(5, 30, 120), required=True)
    parser.add_argument("--repeat", type=int, choices=(1, 2, 3), default=1)
    parser.add_argument("--cancel", action="store_true")
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    arm_subreaper()
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf8") as stream:
        for n in range(1, args.repeat + 1):
            for case in args.case or CASES:
                row = measure(case, args.budget, n, args.cancel)
                row.update(revision=args.revision, python=sys.version.split()[0], kernel=os.uname().release)
                stream.write(json.dumps(row) + "\n")
                stream.flush()
                print(case, n, row["status"], row["wall_s"], flush=True)


if __name__ == "__main__":
    main()
