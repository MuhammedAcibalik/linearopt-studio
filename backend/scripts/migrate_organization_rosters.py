"""Read-only validation by default; --apply initializes legacy rosters via one-time CAS.

Run only with legacy writers stopped and a backup verified. No legacy document
is modified. Output deliberately contains counts only, never member identities.
"""
import argparse
import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


async def main(apply):
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    from core import client, db
    from access import organization, validate_legacy_roster
    from fastapi import HTTPException
    from pymongo.errors import PyMongoError
    checked = initialized = invalid = 0
    try:
        if apply:
            from server import ensure_indexes
            await ensure_indexes()
        async for org in db.organizations.find({"authorization_revision": {"$exists": False}}, {"id": 1}):
            checked += 1
            rows = await db.memberships.find({"org_id": org["id"]}, {"_id": 0}).to_list(None)
            try:
                validate_legacy_roster(rows, org["id"])
            except HTTPException:
                invalid += 1
                continue
            if apply:
                await organization(org["id"])
                initialized += 1
        print(f"Checked: {checked}; initialized: {initialized}; invalid: {invalid}")
        return int(invalid != 0)
    except (PyMongoError, HTTPException, RuntimeError):
        print("Roster validation/migration unavailable; stop rollout and investigate database integrity.")
        return 1
    finally:
        client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    raise SystemExit(asyncio.run(main(parser.parse_args().apply)))
