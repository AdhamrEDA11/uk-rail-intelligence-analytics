#!/usr/bin/env bash
# One command: fresh checkout -> loaded, cleaned database + clean CSV.
#
#   ./run.sh                    rebuild against the configured engine (SQL Server)
#   ./run.sh --fresh            drop the database first, then rebuild
#   ./run.sh --engine duckdb    run the same SQL files on a local DuckDB file,
#                               for machines with no SQL Server
#   ./run.sh --quiet            rebuild, print nothing on success
set -euo pipefail
cd "$(dirname "$0")"
exec python3 -m rail_rebuild rebuild "$@"
