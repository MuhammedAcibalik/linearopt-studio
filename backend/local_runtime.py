"""Optional build check for the local development launcher. No identity or tenant data."""
import os
import re
from hashlib import sha256
from pathlib import Path

from fastapi import HTTPException


def build_id(ui_revision):
    if not re.fullmatch("[a-f0-9]{64}", ui_revision):
        raise ValueError("Invalid frontend revision")
    root = Path(__file__).resolve().parent
    files = [root / "requirements.txt", *root.glob("*.py")]
    for package in ("routes", "optimization"):
        files.extend((root / package).rglob("*.py"))
    digest = sha256(ui_revision.encode("ascii"))
    for path in sorted(files):
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()


BUILD = build_id(os.environ["LINEAROPT_UI_REVISION"]) if "LINEAROPT_UI_REVISION" in os.environ else None


async def require_worker(db):
    """Do not accept work alongside a fresh incompatible or unisolated local worker."""
    if not BUILD:
        return
    fresh = {"$expr": {"$gt": ["$last_seen", {"$dateSubtract": {
        "startDate": "$$NOW", "unit": "second", "amount": 30}}]}}
    matched = False
    async for worker in db.worker_telemetry.find(fresh, {
        "_id": 0, "local_build": 1, "hard_isolation_available": 1, "restore_quarantined": 1,
    }):
        if (worker.get("local_build") != BUILD or worker.get("hard_isolation_available") is not True
                or worker.get("restore_quarantined")):
            raise HTTPException(503, "Local worker version or isolation mismatch")
        matched = True
    if not matched:
        raise HTTPException(503, "Local worker unavailable")


if __name__ == "__main__":
    if not BUILD:
        raise SystemExit("Missing frontend revision")
    print(BUILD)
