"""Run paired P03 comparisons with isolated Solver Hub processes and raw receipts."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from benchmark_p03 import cgroup_snapshot, encoded


FROZEN_SHA256 = "59a5a8dda7897ca9b1b39dfbd4125e3d88c0e01864a2e7dcdf0fa4f800499414"
P02_R = "a4bdeab862a307ad5e9beca3fa4c410a1fcfc602"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--candidate-sha", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--track", choices=("f12", "development", "held-out", "scale"), required=True)
    args = parser.parse_args()
    caps = cgroup_snapshot()
    if (caps.get("cpu.max"), caps.get("memory.max"), caps.get("memory.swap.max")) != (
            "400000 100000", "9663676416", "0"):
        parser.error("4 CPU / 9 GiB with swap off is required")
    blob = args.matrix.read_bytes()
    if hashlib.sha256(blob).hexdigest() != FROZEN_SHA256:
        parser.error("combined frozen matrix digest changed")
    args.output.mkdir(parents=True, exist_ok=False)
    driver = Path(__file__).with_name("benchmark_p03.py")
    rows = []
    for case in json.loads(blob)["cases"]:
        if args.track == "f12":
            selected = case["id"] in {"F12-1", "F12-2", "F12-3"}
        else:
            selected = case["group"] == args.track
        if not selected:
            continue
        for seconds in case["qualified_budgets"]:
            order = ("A", "B", "B", "A")
            if args.track == "f12":
                order += ("D", "U")
            for number, arm in enumerate(order, 1):
                source = args.baseline if arm == "A" else args.candidate
                env = {**os.environ, "PYTHONPATH": str(source), "LINEAROPT_BENCHMARK_SHA":
                       P02_R if arm == "A" else args.candidate_sha, "PYTHONDONTWRITEBYTECODE": "1",
                       "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
                       "NUMEXPR_NUM_THREADS": "1"}
                env.pop("LINEAROPT_EXACT_RESEARCH_MODE", None)
                if arm in ("B", "U"):
                    env["LINEAROPT_EXACT_RESEARCH_MODE"] = "k-p03-v1" if arm == "B" else "k-unified-v1"
                label = f"{case['id']}-{seconds}-{number}-{arm}"
                command = [sys.executable, str(driver), "--matrix", str(args.matrix), "--case", case["id"],
                           "--budget", str(seconds), "--label", label, "--output", str(args.output / (label + ".json"))]
                try:
                    process = subprocess.run(command, env=env, timeout=seconds + 25, check=False)
                    code = process.returncode
                except subprocess.TimeoutExpired:
                    code = "timeout"
                rows.append({"case": case["id"], "budget_s": seconds, "arm": arm, "label": label, "exit_code": code})
                (args.output / "index.json").write_bytes(encoded(rows))
                if code != 0:
                    print(f"{label} failed: {code}", flush=True)
    (args.output / "resources.json").write_bytes(encoded({"before": caps, "after": cgroup_snapshot()}))
    return int(any(row["exit_code"] != 0 for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
