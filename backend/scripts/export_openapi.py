"""Export or verify the isolated FastAPI OpenAPI specification without live services or secrets."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

BACKEND_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = BACKEND_ROOT / "openapi.json"


def build_openapi_text() -> str:
    isolated = {
        "MONGO_URL": "mongodb://127.0.0.1:27017",
        "DB_NAME": "linearopt_openapi_isolated",
        "CORS_ORIGINS": "http://127.0.0.1:3000",
        "PYTHON_DOTENV_DISABLED": "1",
    }
    sys.path.insert(0, str(BACKEND_ROOT))
    try:
        with patch.dict(os.environ, isolated, clear=True):
            import server

            try:
                spec = server.app.openapi()
            finally:
                asyncio.run(server.close_database())
    finally:
        sys.path.pop(0)
    return json.dumps(spec, indent=2, sort_keys=True) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Destination openapi.json path")
    parser.add_argument("--check", action="store_true", help="Fail if destination file differs from live FastAPI schema")
    args = parser.parse_args()

    rendered = build_openapi_text()
    if args.check:
        if not args.output.is_file():
            sys.stderr.write(f"OpenAPI contract file is missing: {args.output}\n")
            return 1
        existing = args.output.read_text(encoding="utf-8").replace("\r\n", "\n")
        if existing != rendered:
            sys.stderr.write(
                f"OpenAPI contract drift detected in {args.output}. Re-run backend/scripts/export_openapi.py.\n"
            )
            return 1
        sys.stdout.write(f"OpenAPI schema matches {args.output}\n")
        return 0

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(rendered, encoding="utf-8", newline="\n")
    sys.stdout.write(f"Wrote {args.output}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
