"""Wait until SQL Server answers, then say so.

Used by the CI workflow: the container is up before the database is ready to
accept connections. Exits 1 if it never answers, so the job fails on the first
real problem instead of on a confusing query error later.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rail_rebuild import config as config_mod  # noqa: E402
from rail_rebuild.engine import SQLServerEngine  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--config", default=None)
    args = parser.parse_args()

    cfg = config_mod.load(args.config)
    engine = SQLServerEngine(cfg)
    deadline = time.time() + args.timeout
    attempt = 0
    last = ""
    while time.time() < deadline:
        attempt += 1
        try:
            import pyodbc  # noqa: F401  (fails here if the driver is missing)

            with pyodbc.connect(engine.connection_string("master"), timeout=5) as con:
                cur = con.cursor()
                cur.execute("SELECT @@VERSION")
                version = (cur.fetchone()[0] or "").splitlines()[0].strip()
            print(f"SQL Server is answering after {attempt} attempt(s): {version}")
            return 0
        except Exception as exc:  # not up yet
            last = str(exc).strip().splitlines()[0][:160]
            time.sleep(3)
    print(f"SQL Server did not answer within {args.timeout}s: {last}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
