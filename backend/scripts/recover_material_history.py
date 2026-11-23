"""Operator recovery: use the selected deployment's secure environment; print counts only.

Run with writers stopped: python scripts/recover_material_history.py
The API's recovery loop normally handles this automatically every five seconds.
"""
import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


async def main():
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    from core import close_database, db
    from material_history import recover
    from pymongo.errors import PyMongoError
    try:
        from server import ensure_indexes
        await ensure_indexes()
        recovered = await recover(db)
        pending = await db.materials.count_documents({"history_outbox.0": {"$exists": True}})
        print(f"Recovered materials: {recovered}; pending materials: {pending}")
        return int(pending != 0)
    except (PyMongoError, RuntimeError):
        print("Recovery unavailable; durable outbox retained. Check database access and required indexes.")
        return 1
    finally:
        await close_database()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
