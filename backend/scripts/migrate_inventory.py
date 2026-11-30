"""Explicit maintenance command for a backed-up replica-set tenant."""
import argparse
import asyncio
import json
import os
from types import SimpleNamespace

from fastapi import HTTPException
from pymongo import AsyncMongoClient
from pymongo.errors import PyMongoError

from inventory import InventoryStore
from inventory_partition import COLLECTION, PartitionedInventory
from storage_schema import INDEXES


async def operate(org, rollback):
    async with AsyncMongoClient(os.environ["MONGO_URL"], serverSelectionTimeoutMS=5000) as client:
        database = client[os.environ["DB_NAME"]]
        existing = {index["name"] async for index in await database[COLLECTION].list_indexes()}
        if not {index.document["name"] for index in INDEXES[COLLECTION]} <= existing:
            raise HTTPException(503, "Create the inventory indexes through the normal service startup first")
        store = InventoryStore(database, SimpleNamespace(org_id=org, user_id="inventory-maintenance"))
        return await PartitionedInventory(store).migrate(rollback=rollback)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["migrate", "rollback"])
    parser.add_argument("organization")
    args = parser.parse_args()
    try:
        result = asyncio.run(operate(args.organization, args.action == "rollback"))
    except HTTPException as exc:
        parser.exit(1, f"Inventory maintenance rejected ({exc.status_code}): {exc.detail}\n")
    except (KeyError, PyMongoError):
        parser.exit(1, "Inventory maintenance requires a configured database with ready indexes\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
