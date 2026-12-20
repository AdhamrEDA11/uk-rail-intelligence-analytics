"""Check the machine before the pipeline touches anything.

His laptop is not reliably online, so nothing here downloads or installs. It
looks at what is already there and, when something is missing, says what to do
about it in one sentence. `./run.sh` runs this first and stops on the first
failure, so the first real run either works or prints one clear line.
"""
from __future__ import annotations

import importlib.util
import os
import platform
import sys
from dataclasses import dataclass
from pathlib import Path

DRIVER_URL = (
    "https://learn.microsoft.com/sql/connect/odbc/"
    "download-odbc-driver-for-sql-server"
)


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""
    remedy: str = ""


def _module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        # A module already in sys.modules can have no spec; a broken install
        # raises on import later, where the message is more useful.
        return name in sys.modules


def run(cfg) -> list[Check]:
    checks: list[Check] = []

    version = platform.python_version()
    checks.append(
        Check(
            "Python 3.9 or newer",
            sys.version_info >= (3, 9),
            version,
            "Install Python 3.9 or newer from python.org, then run this again.",
        )
    )

    checks.append(
        Check(
            "config/pipeline.toml",
            cfg.config_path.exists(),
            str(cfg.config_path),
            "The config file is missing: restore config/pipeline.toml from the repository.",
        )
    )

    checks.append(
        Check(
            "raw file",
            cfg.raw_csv.exists(),
            f"{cfg.raw_csv.name}"
            + (f", {_data_rows(cfg.raw_csv):,} data rows" if cfg.raw_csv.exists() else ""),
            f"Raw_Data/railway.csv is missing from {cfg.raw_csv.parent}; it ships with the repository.",
        )
    )

    rows = _data_rows(cfg.raw_csv) if cfg.raw_csv.exists() else 0
    checks.append(
        Check(
            f"raw file has {cfg.expected_rows:,} data rows",
            rows == cfg.expected_rows,
            f"{rows:,}",
            "The raw file does not match the snapshot this pipeline was built against: "
            "restore Raw_Data/railway.csv from the repository.",
        )
    )

    for path in (cfg.clean_csv, cfg.notebook_csv):
        parent = path.parent
        ok, detail = _writable_target(parent)
        checks.append(
            Check(
                f"output folder {parent.name}/",
                ok,
                detail,
                f"cannot create {parent}: check the permissions on its parent folder.",
            )
        )

    checks.append(
        Check(
            "git repository",
            _has_git(cfg.root),
            "the audit compares the generated CSV with the committed one",
            "Run the pipeline from a clone of the repository, or the CSV comparison "
            "falls back to the working-tree copy.",
        )
    )

    if cfg.engine == "duckdb":
        checks.append(
            Check(
                "duckdb (local harness)",
                _module("duckdb"),
                "no server needed for this engine",
                "Install it from vendor/wheels with: python -m pip install --no-index "
                "--find-links vendor/wheels duckdb",
            )
        )
        return checks

    # -- SQL Server --------------------------------------------------------
    if not _module("pyodbc"):
        checks.append(
            Check(
                "pyodbc",
                False,
                "not installed",
                "pyodbc is not installed: run install_offline.bat (the wheels are in "
                "vendor/wheels) or, online, python -m pip install pyodbc.",
            )
        )
        return checks

    try:
        import pyodbc  # noqa: PLC0415  (only when it exists)
    except ImportError as exc:  # installed but its ODBC library is missing
        checks.append(
            Check(
                "pyodbc loads",
                False,
                str(exc).strip().splitlines()[0][:160],
                "pyodbc is installed but cannot load its ODBC library: on Windows run "
                "install_offline.bat to reinstall it from vendor/wheels, on Linux install "
                "unixodbc.",
            )
        )
        return checks

    checks.append(Check("pyodbc", True, f"version {pyodbc.version}"))

    installed = list(pyodbc.drivers())
    wanted = cfg.sqlserver.get("driver", "ODBC Driver 17 for SQL Server")
    match = _match_driver(installed, wanted)
    checks.append(
        Check(
            f"ODBC driver ({wanted})",
            match is not None,
            match or (", ".join(installed) if installed else "no ODBC drivers found"),
            f"{wanted} is not installed: download it from {DRIVER_URL} "
            f"(the .msi runs offline once downloaded), then run this again.",
        )
    )
    if match is None:
        return checks

    # Reach the server.
    server = cfg.sqlserver.get("server", ".\\SQLEXPRESS")
    conn_str = _conn_str(cfg, match, "master")
    try:
        with pyodbc.connect(conn_str, timeout=8) as con:
            cur = con.cursor()
            cur.execute("SELECT @@VERSION")
            version_text = (cur.fetchone()[0] or "").splitlines()[0].strip()
            cur.execute("SELECT DB_ID(?)", (cfg.db_name,))
            target_exists = cur.fetchone()[0] is not None
            cur.execute("SELECT DB_ID(?)", (cfg.production_db,))
            production_exists = cur.fetchone()[0] is not None
        checks.append(Check(f"SQL Server at {server}", True, version_text))
        checks.append(
            Check(
                f"target database {cfg.db_name}",
                True,
                "exists, will be rebuilt" if target_exists else "does not exist yet, will be created",
            )
        )
        checks.append(
            Check(
                "target is not the project database",
                cfg.db_name.lower() != cfg.production_db.lower() or cfg.allow_production,
                f"target {cfg.db_name}, project database {cfg.production_db}"
                + ("" if production_exists else " (not present on this server)"),
                "Set [database] target in config/pipeline.toml to the test database, "
                "or pass --allow-production if you really mean to overwrite the project database.",
            )
        )
    except Exception as exc:  # driver present but no server, wrong instance, login
        checks.append(
            Check(
                f"SQL Server at {server}",
                False,
                str(exc).strip().splitlines()[0][:160],
                f"Cannot reach SQL Server at {server}: start the service "
                f"(services.msc, 'SQL Server (SQLEXPRESS)') and check [database.sqlserver] "
                f"server in config/pipeline.toml.",
            )
        )
    return checks


def first_failure(checks: list[Check]) -> str | None:
    """One sentence naming what is missing and what to do about it."""
    for check in checks:
        if not check.ok:
            remedy = check.remedy or check.detail or "see the preflight output"
            return f"Cannot run: {check.name} - {remedy}"
    return None


def report(checks: list[Check]) -> str:
    lines = []
    for check in checks:
        mark = "PASS" if check.ok else "FAIL"
        lines.append(f"  [{mark}] {check.name}" + (f": {check.detail}" if check.detail else ""))
        if not check.ok and check.remedy:
            lines.append(f"         -> {check.remedy}")
    failure = first_failure(checks)
    lines.append("")
    lines.append(failure or "Ready: every check passed.")
    return "\n".join(lines)


def _writable_target(path: Path) -> tuple[bool, str]:
    """A folder that exists, or one the export can create under an existing parent."""
    if path.is_dir():
        return True, str(path)
    ancestor = path
    while not ancestor.exists() and ancestor.parent != ancestor:
        ancestor = ancestor.parent
    if ancestor.exists() and os.access(ancestor, os.W_OK):
        return True, f"{path} will be created"
    return False, f"{path} is missing and {ancestor} is not writable"


def _data_rows(path: Path) -> int:
    with open(path, "rb") as fh:
        return max(sum(1 for _ in fh) - 1, 0)


def _has_git(root: Path) -> bool:
    return (root / ".git").exists()


def _match_driver(installed: list[str], wanted: str) -> str | None:
    for name in installed:
        if name.lower() == wanted.lower():
            return name
    for name in installed:
        if "sql server" in name.lower():
            return name
    return None


def _conn_str(cfg, driver: str, database: str) -> str:
    block = cfg.sqlserver
    default_server = ".\\\\SQLEXPRESS"  # outside the f-string: no backslash inside one
    parts = [
        f"DRIVER={{{driver}}}",
        f"SERVER={block.get('server', default_server)}",
        f"DATABASE={database}",
    ]
    if block.get("user"):
        parts += [f"UID={block['user']}", f"PWD={block.get('password', '')}"]
    elif block.get("trusted_connection", True):
        parts.append("Trusted_Connection=yes")
    if block.get("trust_server_certificate"):
        parts.append("TrustServerCertificate=yes")
    return ";".join(parts) + ";"
