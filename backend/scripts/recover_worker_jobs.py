"""Read-only preflight by default; --apply reconciles protocol-v2 jobs and expired leases.

Stop legacy API/worker writers and verify backups before --apply. No terminal
job, historical membership or persisted user input is deleted or reset. Counts
only are printed. Normal workers perform the same idempotent recovery online.
"""
import argparse
import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def counts(db):
    from job_store import NONTERMINAL, PROTOCOL
    refs = missing = 0
    for org in db.organizations.find({}, {"id": 1, "job_admissions": 1}):
        for jid in org.get("job_admissions", {}):
            refs += 1
            if not db.jobs.find_one({"org_id": org["id"], "id": jid}, {"_id": 1}):
                missing += 1
    return {"legacy_organizations": db.organizations.count_documents({"admission_revision": {"$exists": False}}),
            "legacy_active_jobs": db.jobs.count_documents({"state": {"$in": NONTERMINAL}, "worker_protocol": {"$ne": PROTOCOL}}),
            "reserved_admissions": refs, "pending_materializations": missing,
            "prepared_payloads": db.job_submissions.count_documents({})}


async def main(apply):
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    from core import close_database, sync_db
    from job_store import JobStore
    from fastapi import HTTPException
    from pymongo.errors import PyMongoError
    import json
    try:
        if apply:
            from server import ensure_indexes, ensure_worker_storage
            await ensure_indexes()
            await ensure_worker_storage()
            repaired = await asyncio.to_thread(JobStore(sync_db).recover)
            print(json.dumps({"recovery": repaired}, sort_keys=True))
        print(json.dumps(await asyncio.to_thread(counts, sync_db), sort_keys=True))
        return 0
    except (PyMongoError, HTTPException, RuntimeError):
        print("Worker storage unavailable or inconsistent; stop rollout and inspect secure database diagnostics.")
        return 1
    finally:
        await close_database()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    raise SystemExit(asyncio.run(main(parser.parse_args().apply)))
