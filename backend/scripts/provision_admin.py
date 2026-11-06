"""Offline, audited platform-admin provisioning. Run by an operator with database access — never exposed over HTTP.

  python scripts/provision_admin.py grant  --email owner@company.com --reason "initial operator"
  python scripts/provision_admin.py revoke --email owner@company.com --reason "offboarding"

Grant requires an existing user record (the person must have signed in) with a VERIFIED email and a non-test identity.
After granting, add the printed immutable Clerk user id to the PLATFORM_ADMIN_USER_IDS secret (two-person control:
database grant + secret change). Every change is written to audit_events.
"""
import argparse
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["grant", "revoke"])
    ap.add_argument("--email", required=True)
    ap.add_argument("--reason", required=True)
    a = ap.parse_args()
    db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
    u = db.users.find_one({"email": a.email.lower()})
    if not u:
        sys.exit("No such user: the person must sign in once before provisioning")
    if a.action == "grant" and (not u.get("email_verified") or "+clerk_test" in u["email"]):
        sys.exit("Refused: email not verified or test identity")
    role = "platform_admin" if a.action == "grant" else None
    db.users.update_one({"user_id": u["user_id"]}, {"$set": {"platform_role": role}})
    db.audit_events.insert_one({"id": str(uuid.uuid4()), "user_id": "operator-cli", "org_id": None,
                                "action": f"platform.admin_{a.action}", "resource_type": "user",
                                "resource_id": u["user_id"], "outcome": "allow", "detail": {"reason": a.reason,
                                "operator": os.environ.get("USER", "unknown")},
                                "at": datetime.now(timezone.utc).isoformat()})
    print(f"{a.action} ok for {u['email']}; Clerk user id = {u['user_id']}")
    if a.action == "grant":
        print("Next: add this id to the PLATFORM_ADMIN_USER_IDS secret to activate access.")
