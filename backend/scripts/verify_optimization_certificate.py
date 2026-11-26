"""Offline certificate verification. Input contains private canonical/result JSON; output never echoes it."""
import json
from pathlib import Path
import sys
import argparse
import math
from time import monotonic

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    from optimization.certification import Uncertified, ValidationInterrupted, verify_result

    parser = argparse.ArgumentParser()
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--timeout-s", type=float, help="absolute replay duration including all witnesses")
    options = parser.parse_args()
    try:
        if options.timeout_s is not None and (not math.isfinite(options.timeout_s) or options.timeout_s < 0):
            raise ValueError()
        deadline = None if options.timeout_s is None else monotonic() + options.timeout_s
        path = options.snapshot
        if path.stat().st_size > 12 * 1024 * 1024:
            raise ValueError()
        snapshot = json.loads(path.read_text())
        verify_result(snapshot["canonical"], snapshot["result"], deadline=deadline)
    except ValidationInterrupted as exc:
        print(f"{exc.outcome}: certificate replay did not complete")
        return 2
    except (Uncertified, OSError, ValueError, TypeError, KeyError, AttributeError):
        print("FAIL: invalid snapshot, plan or proof certificate")
        return 1
    print("PASS: exact primal and stated proof guarantee verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
