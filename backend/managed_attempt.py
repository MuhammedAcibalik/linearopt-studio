"""Single-attempt runtime. The delegated Linux gate applies before database access."""
import asyncio
import os
import signal
import sys

from pymongo.errors import PyMongoError

import containment
from managed_config import validate_managed_config
from managed_jobs import valid_attempt


async def run(token):
    if not valid_attempt(token):
        return 2
    try:
        validate_managed_config("worker")
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 2
    if (os.environ.get("LINEAROPT_MANAGED_ROLE") != "worker" or not containment.required()
            or not containment.status()["available"] or not await asyncio.to_thread(containment.probe)):
        print("Hard job isolation is unavailable; managed attempt blocked", file=sys.stderr)
        return 2

    from core import close_database, sync_db
    from server import ensure_restore_ready
    from worker import Worker

    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)

    try:
        await ensure_restore_ready()
        worker = await asyncio.to_thread(Worker, sync_db)
        if not worker.isolation_verified:
            return 2
        return await worker.run_attempt(token, stop)
    except asyncio.CancelledError:
        return 143
    except (PyMongoError, RuntimeError):
        # Retry authority remains with the persisted intent and reconciler.
        return 1
    finally:
        await close_database()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run(sys.argv[1])) if len(sys.argv) == 2 else 2)
