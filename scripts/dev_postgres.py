"""No-Docker fallback: run PostgreSQL 16 + pgvector from a pip package (`pgserver`).

Docker Compose is the supported path. This helper exists for machines without Docker
(e.g. a locked-down laptop) and is best-effort:

    pip install pgserver==0.1.4
    python scripts/dev_postgres.py            # starts the server, prints DATABASE_URL
    python scripts/dev_postgres.py --stop

The server keeps running in the background after this script exits; its data lives in
.local/pgdata. The port is chosen by pgserver, so re-run this script to see the URL.
"""

from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PGDATA = ROOT / ".local" / "pgdata"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--databases", nargs="*", default=["evidencehub", "evidencehub_test"])
    args = parser.parse_args()

    import pgserver
    import psycopg

    PGDATA.parent.mkdir(parents=True, exist_ok=True)
    server = pgserver.get_server(str(PGDATA), cleanup_mode=None)
    if args.stop:
        server.cleanup() if hasattr(server, "cleanup") else None
        print("stopped")
        return

    base_uri = server.get_uri()
    with psycopg.connect(base_uri, autocommit=True) as conn:
        for name in args.databases:
            exists = conn.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s", (name,)
            ).fetchone()
            if not exists:
                conn.execute(f'CREATE DATABASE "{name}"')
    for name in args.databases:
        print(
            base_uri.rsplit("/", 1)[0].replace("postgresql://", "postgresql+psycopg://")
            + f"/{name}"
        )


if __name__ == "__main__":
    main()
