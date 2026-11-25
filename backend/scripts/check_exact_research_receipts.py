"""Require one complete JUnit receipt for every Exact research suite."""

import json
from pathlib import Path
import sys
from xml.etree import ElementTree


def main(receipts: Path) -> int:
    tests = Path(__file__).resolve().parents[1] / "tests"
    suites = {path.stem for path in tests.glob("test_exact_*.py")}
    reported = {path.stem for path in receipts.glob("test_exact_*.xml")}
    if not suites or reported != suites:
        raise SystemExit(f"Unexpected JUnit inventory: missing={suites-reported}, extra={reported-suites}")

    totals = {}
    for suite in sorted(suites):
        root = ElementTree.parse(receipts / f"{suite}.xml")
        cases = list(root.iter("testcase"))
        if not cases or any(case.get("classname", "").rsplit(".", 1)[-1] != suite for case in cases):
            raise SystemExit(f"Incomplete JUnit collection: {suite}")
        counts = {kind: sum(case.find(kind) is not None for case in cases)
                  for kind in ("failure", "error", "skipped")}
        counts["passed"] = len(cases) - sum(counts.values())
        totals[suite] = counts
    (receipts / "summary.json").write_text(json.dumps(totals, indent=2) + "\n", encoding="utf-8")
    return int(any(counts["failure"] or counts["error"] or not counts["passed"]
                   for counts in totals.values()))


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
