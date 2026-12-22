"""Exercise the SQL Server engine without a SQL Server.

There is no SQL Server in this environment, so the shipped path is driven
through a stand-in pyodbc that records what would have been sent. That proves
the connection string, the idempotent create-database step, the script pass-
through and the bulk insert are wired correctly; it does not prove SQL Server
accepts the statements, which only a real instance can.

Run: python3 tests/test_sqlserver_engine.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'pipeline'))

import config as config_mod  # noqa: E402
import engine as engine_mod  # noqa: E402
import transforms  # noqa: E402


class FakeCursor:
    def __init__(self, log, db_exists):
        self.log = log
        self.db_exists = db_exists
        self._rows = [(1 if db_exists else None,)]

    def execute(self, sql, params=()):
        self.log.append(("execute", " ".join(sql.split()), tuple(params)))
        if "DB_ID" in sql:
            self._rows = [(1 if self.db_exists else None,)]
        return self

    def executemany(self, sql, rows):
        self.log.append(("executemany", " ".join(sql.split()), len(rows)))
        return self

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return self._rows

    def close(self):
        self.log.append(("close",))


class FakeConnection:
    def __init__(self, log, database, db_exists):
        self.log = log
        self.database = database
        self.db_exists = db_exists

    def cursor(self):
        return FakeCursor(self.log, self.db_exists)

    def execute(self, sql, params=None):
        return self.cursor().execute(sql, params)

    def close(self):
        self.log.append(("connection closed", self.database))


def install_fake_pyodbc(log, db_exists):
    module = type(sys)("pyodbc")

    def connect(conn_str, autocommit=False):
        database = "master"
        for part in conn_str.split(";"):
            if part.upper().startswith("DATABASE="):
                database = part.split("=", 1)[1]
        log.append(("connect", database, autocommit))
        return FakeConnection(log, database, db_exists)

    module.connect = connect
    module.Error = Exception      # the engine catches pyodbc.Error around CREATE DATABASE
    module.pooling = True         # the engine turns pooling off; the attribute must exist
    sys.modules["pyodbc"] = module
    return module


def main() -> int:
    failures = []

    def expect(condition, message):
        if not condition:
            failures.append(message)

    cfg = config_mod.load().with_engine("sqlserver")

    # 1. connection string
    eng = engine_mod.SQLServerEngine(cfg)
    cs = eng.connection_string()
    expect("DRIVER={ODBC Driver 17 for SQL Server}" in cs, f"driver missing from {cs!r}")
    expect("SERVER=.\\SQLEXPRESS" in cs, f"server missing from {cs!r}")
    expect(f"DATABASE={cfg.db_name}" in cs, f"database missing from {cs!r}")
    expect("Trusted_Connection=yes" in cs, f"trusted connection missing from {cs!r}")
    expect(eng.connection_string("master").endswith("DATABASE=master;Trusted_Connection=yes;"),
           "database override did not apply")

    # 2. create the database only when it is absent
    log = []
    install_fake_pyodbc(log, db_exists=False)
    eng = engine_mod.SQLServerEngine(cfg)
    existed = eng.open()
    expect(existed is False, "open() should report a database that did not exist")
    creates = [entry for entry in log if entry[0] == "execute" and "CREATE DATABASE" in entry[1]]
    expect(len(creates) == 1, f"expected one CREATE DATABASE, got {creates}")
    expect(f"[{cfg.db_name}]" in creates[0][1], f"wrong database created: {creates[0][1]!r}")
    expect(("connect", "master", True) in log, "should connect to master first")

    log = []
    install_fake_pyodbc(log, db_exists=True)
    eng = engine_mod.SQLServerEngine(cfg)
    expect(eng.open() is True, "open() should report an existing database")
    expect(not [e for e in log if e[0] == "execute" and "CREATE DATABASE" in e[1]],
           "existing database should not be created again")

    # 3. the shipped SQL is passed through unchanged for SQL Server
    sql = (cfg.sql_dir / "02_working_copy.sql").read_text(encoding="utf-8")
    expect(engine_mod.adapt(sql, "sqlserver") == sql, "sqlserver dialect must not rewrite the SQL")
    expect("BOOLEAN" in engine_mod.adapt(sql, "duckdb"), "duckdb harness must map BIT to BOOLEAN")
    expect(" BIT" not in engine_mod.adapt(sql, "duckdb"), "harness left a BIT type behind")
    expect("BIT" not in engine_mod.adapt("SELECT * FROM railway", "duckdb"),
           "harness rewrite should not touch unrelated text")

    # 4. bulk insert shape
    log = []
    install_fake_pyodbc(log, db_exists=True)
    eng = engine_mod.SQLServerEngine(cfg)
    eng.open()
    eng.insert_rows("railway_raw", transforms.DB_COLUMNS + ["source_row"], [(1,) * 19] * 3)
    inserts = [e for e in log if e[0] == "executemany"]
    expect(len(inserts) == 1, "expected a single bulk insert")
    if inserts:
        statement, row_count = inserts[0][1], inserts[0][2]
        expect(row_count == 3, f"expected 3 rows, got {row_count}")
        expect(statement.count("?") == 19, f"expected 19 placeholders, got {statement.count('?')}")
        expect(statement.startswith("INSERT INTO railway_raw (Transaction_ID"), statement[:60])

    # 5. --fresh drops and recreates
    log = []
    install_fake_pyodbc(log, db_exists=True)
    eng = engine_mod.SQLServerEngine(cfg)
    eng.drop_database_file()
    statements = [e[1] for e in log if e[0] == "execute"]
    expect(any("SINGLE_USER" in s for s in statements), "should take the database single-user")
    expect(any(s.startswith("DROP DATABASE") for s in statements), "should drop the database")

    # 6. no DuckDB-only syntax in the shipped SQL files
    banned = ["CREATE OR REPLACE", "IS DISTINCT FROM", "::", "QUALIFY", "LIMIT "]
    for path in sorted(cfg.sql_dir.glob("*.sql")):
        text = path.read_text(encoding="utf-8")
        code = "\n".join(line for line in text.splitlines() if not line.strip().startswith("--"))
        for token in banned:
            if token in code:
                failures.append(f"{path.name} uses DuckDB-only syntax: {token}")

    if failures:
        for failure in failures:
            print(f"FAIL {failure}")
        print(f"\n{len(failures)} checks failed")
        return 1
    print("all 18 SQL Server engine checks passed (against a stand-in pyodbc)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
