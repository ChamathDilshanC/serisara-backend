"""
Module: export_openapi.py

Description:
    Writes the OpenAPI document to stdout or to the file given as the first
    argument. Uses placeholder settings, so it needs no secrets and no network.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

_PLACEHOLDERS = {
    "SUPABASE_URL": "http://localhost",
    "SUPABASE_SERVICE_ROLE_KEY": "placeholder",
    "DATABASE_URL": "postgresql://localhost/placeholder",
    "GOOGLE_MAPS_SERVER_KEY": "placeholder",
    "UPSTASH_REDIS_REST_URL": "http://localhost",
    "UPSTASH_REDIS_REST_TOKEN": "placeholder",
}


def main() -> None:
    """Export the schema of the current code."""
    for name, value in _PLACEHOLDERS.items():
        os.environ.setdefault(name, value)
    from app.main import app  # imported late because it reads the environment

    document = json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n"
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(document, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(document)


if __name__ == "__main__":
    main()
