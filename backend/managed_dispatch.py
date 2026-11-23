"""Explicit operator entrypoint for an approved synthetic containment probe."""
import argparse
import os

from managed_jobs import CloudRunJobs, ManagedDispatch
from managed_config import validate_managed_config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", nargs=2, metavar=("WORKSPACE_ID", "JOB_ID"))
    args = parser.parse_args()
    if (os.environ.get("LINEAROPT_MANAGED_ROLE") != "api"
            or os.environ.get("CLERK_PUBLISHABLE_KEY", "").startswith("pk_live_")
            or os.environ.get("LINEAROPT_MANAGED_STAGING_PROBE") != "true"):
        parser.error("An explicitly authorized synthetic staging configuration is required")
    validate_managed_config("api")

    from core import sync_client, sync_db
    with sync_client:
        marker = sync_db["_linearopt_recovery"].find_one({"_id": "restore"}, {"state": 1})
        if marker and marker.get("state") != "ready":
            parser.error("Restore recovery has not completed")
        provider = CloudRunJobs(os.environ["LINEAROPT_MANAGED_PROVIDER_JOB"])
        try:
            dispatch = ManagedDispatch(sync_db, provider)
            if args.prepare and not dispatch.prepare(*args.prepare):
                return 3
            state = dispatch.reconcile()
            print(f"managed_reconciliation={state}")
            return 4 if state == "unavailable" else 0
        finally:
            provider.session.close()


if __name__ == "__main__":
    raise SystemExit(main())
