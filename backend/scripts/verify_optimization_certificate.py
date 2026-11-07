"""Offline certificate verification. Input contains private canonical/result JSON; output never echoes it."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    from optimization.certification import Uncertified, verify_result
    try:
        if len(sys.argv) != 2:
            raise ValueError()
        path = Path(sys.argv[1])
        if path.stat().st_size > 12 * 1024 * 1024:
            raise ValueError()
        snapshot = json.loads(path.read_text())
        verify_result(snapshot["canonical"], snapshot["result"])
    except (Uncertified, OSError, ValueError, TypeError, KeyError, AttributeError):
        print("FAIL: invalid snapshot, plan or proof certificate")
        return 1
    print("PASS: exact primal and stated proof guarantee verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
