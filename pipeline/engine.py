"""Database engines.

Two targets, one interface:

  sqlserver  the shipped target. Railway_UK on .\\SQLEXPRESS, the database the
             PBIX connects to and the project's documents name.
  duckdb     a local harness. One file, no server, no driver, for running the
             same SQL files and the same CSV comparison on a machine that has no
             SQL Server.

The SQL files are T-SQL. The harness rewrites exactly one thing (see DIALECTS);
everything else runs unchanged on both.
"""
from __future__ import annotations

import re
from pathlib import Path

# Dialect differences, applied when a script is read.
#   T-SQL BIT is SQL Server's boolean. DuckDB's BIT is a bit-string type, so the
#   harness rewrites the type name. This is the only difference between the two.
DIALECTS = {
    "sqlserver": [],
    "duckdb": [(r"\bBIT\b", "BOOLEAN")],
}


class EngineError(RuntimeError):
    pass


def adapt(sql: str, engine_name: str) -> str:
    for pattern, replacement in DIALECTS.get(engine_name, []):
        sql = re.sub(pattern, replacement, sql)
    return sql


class SQLServerEngine:
    """Railway_UK on SQL Server, through pyodbc."""

    name = "sqlserver"

    def __init__(self, cfg):
        s = cfg.sqlserver
        self.driver = s.get("driver", "ODBC Driver 17 for SQL Server")
        self.server = s.get("server", ".\\SQLEXPRESS")
        self.database = cfg.db_name
        self.production = cfg.production_db
        self.allow_production = cfg.allow_production
        self.user = s.get("user", "")
        self.password = s.get("password", "")
        self.trusted = bool(s.get("trusted_connection", True))
        self.trust_cert = bool(s.get("trust_server_certificate", False))
        self.con = None
        self.existed = False

    # -- plumbing ----------------------------------------------------------
    def connection_string(self, database: str | None = None) -> str:
        parts = [
            f"DRIVER={{{self.driver}}}",
            f"SERVER={self.server}",
            f"DATABASE={database or self.database}",
        ]
        if self.user:
            parts += [f"UID={self.user}", f"PWD={self.password}"]
        elif self.trusted:
            parts.append("Trusted_Connection=yes")
        if self.trust_cert:
            parts.append("TrustServerCertificate=yes")
        return ";".join(parts) + ";"

    @staticmethod
    def _pyodbc():
        try:
            import pyodbc
        except ModuleNotFoundError as exc:  # pragma: no cover - environment dependent
            raise EngineError(
                "engine = 'sqlserver' needs pyodbc and an ODBC driver.\n"
                "  pip install pyodbc\n"
                "  and install 'ODBC Driver 17 for SQL Server' on Windows.\n"
                "To check the pipeline's logic on a machine without SQL Server, run:\n"
                "  notebook 02: cfg = cfg.with_engine('duckdb')"
            ) from exc
        # Connection pooling hands a closed connection back with whatever
        # transaction state it had. CREATE / DROP DATABASE are refused inside a
        # transaction, and a pooled connection has produced exactly that error on
        # a runner. A pipeline opens a handful of connections; pooling buys it
        # nothing.
        try:
            pyodbc.pooling = False
        except Exception:  # pragma: no cover - older pyodbc
            pass
        return pyodbc

    # -- lifecycle ---------------------------------------------------------
    def open(self) -> bool:
        if (
            self.production
            and self.database.lower() == self.production.lower()
            and not self.allow_production
        ):
            raise EngineError(
                f"refusing to write into {self.database}, the project's own database: "
                f"set [database] target in config/pipeline.toml to the test database, "
                f"or pass --allow-production if you really mean to overwrite it."
            )
        pyodbc = self._pyodbc()

        # Existence check and creation on separate connections: SQL Server refuses
        # CREATE DATABASE in a session that has already run a statement ("not
        # allowed within multi-statement transaction"), even with autocommit on.
        admin = pyodbc.connect(self.connection_string("master"), autocommit=True)
        try:
            cur = admin.cursor()
            cur.execute("SELECT DB_ID(?)", (self.database,))
            self.existed = cur.fetchone()[0] is not None
        finally:
            admin.close()
        if not self.existed:
            self._create_database(pyodbc)
        self.con = pyodbc.connect(self.connection_string(), autocommit=True)
        return self.existed

    def _create_database(self, pyodbc) -> None:
        """CREATE DATABASE on its own connection, in autocommit, as the first statement.

        SQL Server refuses CREATE DATABASE inside a transaction, and pyodbc's
        DB-API default is autocommit off. Setting the attribute after connecting,
        on a connection that has run nothing, is the reliable form; passing
        autocommit=True to connect() alone was not enough on a runner.
        """
        con = pyodbc.connect(self.connection_string("master"))
        try:
            con.autocommit = True
            con.cursor().execute(f"CREATE DATABASE [{self.database}]")
        except pyodbc.Error as exc:
            if "already exists" not in str(exc):
                raise EngineError(f"could not create {self.database}: {exc}") from exc
        finally:
            con.close()

    def close(self) -> None:
        if self.con is not None:
            self.con.close()
            self.con = None

    def drop_database_file(self) -> bool:
        """--fresh on SQL Server: drop the database so it is created again."""
        if (
            self.production
            and self.database.lower() == self.production.lower()
            and not self.allow_production
        ):
            raise EngineError(
                f"refusing to drop {self.database}, the project's own database: "
                f"set [database] target in config/pipeline.toml to the test database, "
                f"or pass --allow-production if you really mean to."
            )
        pyodbc = self._pyodbc()
        admin = pyodbc.connect(self.connection_string("master"), autocommit=True)
        try:
            cur = admin.cursor()
            cur.execute("SELECT DB_ID(?)", (self.database,))
            exists = cur.fetchone()[0] is not None
        finally:
            admin.close()
        if exists:
            dropper = pyodbc.connect(self.connection_string("master"))
            try:
                dropper.autocommit = True
                cur = dropper.cursor()
                cur.execute(
                    f"ALTER DATABASE [{self.database}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE"
                )
                cur.execute(f"DROP DATABASE [{self.database}]")
            finally:
                dropper.close()
        self.con = None
        return exists

    # -- statements --------------------------------------------------------
    def execute(self, sql: str, params=None):
        if self.con is None:
            raise EngineError("engine is not open")
        cur = self.con.cursor()
        cur.execute(adapt(sql, self.name), params or [])
        return cur

    def run_script(self, path: Path) -> None:
        sql = Path(path).read_text(encoding="utf-8")
        if sql.strip():
            self.execute(sql)

    def query(self, sql: str, params=None) -> list[tuple]:
        cur = self.execute(sql, params)
        rows = cur.fetchall()
        cur.close()
        return [tuple(row) for row in rows]

    def scalar(self, sql: str, params=None):
        rows = self.query(sql, params)
        return rows[0][0] if rows else None

    def insert_rows(self, table: str, columns: list[str], rows: list[tuple]) -> int:
        if not rows:
            return 0
        cols = ", ".join(columns)
        placeholders = ", ".join("?" for _ in columns)
        cur = self.con.cursor()
        if hasattr(cur, "fast_executemany"):
            cur.fast_executemany = True
        cur.executemany(f"INSERT INTO {table} ({cols}) VALUES ({placeholders})", rows)
        cur.close()
        return len(rows)

    def table_exists(self, table: str) -> bool:
        return bool(
            self.scalar(
                "SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_NAME = ?",
                [table],
            )
        )


class DuckDBEngine(SQLServerEngine):
    """The same interface, on a DuckDB file. Local harness only."""

    name = "duckdb"

    def __init__(self, cfg):
        self.path = Path(cfg.duckdb_file)
        self.database = cfg.db_name
        self.con = None
        self.existed = False

    def open(self) -> bool:
        import duckdb

        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.existed = self.path.exists()
        self.con = duckdb.connect(str(self.path))
        # Row order: the export orders by source_row anyway, but keeping
        # insertion order makes the harness match SQL Server more closely.
        self.con.execute("SET preserve_insertion_order = true")
        return self.existed

    def close(self) -> None:
        if self.con is not None:
            self.con.close()
            self.con = None

    def drop_database_file(self) -> bool:
        self.close()
        removed = self.path.exists()
        if removed:
            self.path.unlink()
        return removed

    def execute(self, sql: str, params=None):
        if self.con is None:
            raise EngineError("engine is not open")
        return self.con.execute(adapt(sql, self.name), params or [])

    def query(self, sql: str, params=None) -> list[tuple]:
        return self.execute(sql, params).fetchall()

    def insert_rows(
        self, table: str, columns: list[str], rows: list[tuple], chunk_size: int = 500
    ) -> int:
        """Multi-row VALUES batches: one execute per row takes ~36s here, 500-row
        batches take ~3s."""
        if not rows:
            return 0
        cols = ", ".join(columns)
        one_row = "(" + ", ".join("?" for _ in columns) + ")"
        for start in range(0, len(rows), chunk_size):
            chunk = rows[start : start + chunk_size]
            values = ", ".join(one_row for _ in chunk)
            flat = [value for row in chunk for value in row]
            self.execute(f"INSERT INTO {table} ({cols}) VALUES {values}", flat)
        return len(rows)


def get_engine(cfg):
    if cfg.engine == "sqlserver":
        return SQLServerEngine(cfg)
    if cfg.engine == "duckdb":
        return DuckDBEngine(cfg)
    raise EngineError(f"unknown engine: {cfg.engine!r} (use sqlserver or duckdb)")
