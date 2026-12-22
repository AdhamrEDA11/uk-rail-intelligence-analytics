"""Load config/pipeline.toml and resolve every path against the repo root."""
from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path

try:  # Python 3.11+
    import tomllib as _toml
except ModuleNotFoundError:  # Python 3.10
    import tomli as _toml


@dataclass(frozen=True)
class Config:
    root: Path
    config_path: Path
    raw_csv: Path
    clean_csv: Path
    notebook_csv: Path
    stations_csv: Path
    weather_csv: Path
    places_csv: Path
    build_dir: Path
    vendor_dir: Path
    engine: str
    db_name: str
    production_db: str
    duckdb_file: Path
    sqlserver: dict
    export_format: str
    write_iso_copy: bool
    expected_rows: int
    expected_csv_sha256: str
    expected_raw_sha256: str
    allow_production: bool
    sql_dir: Path
    publish_dir: Path

    @property
    def iso_csv(self) -> Path:
        return self.build_dir / "Railway_Cleaned_iso.csv"

    def with_engine(self, engine: str) -> "Config":
        return replace(self, engine=engine)

    def with_production_allowed(self, allowed: bool) -> "Config":
        return replace(self, allow_production=allowed)


def load(path: str | Path = None) -> Config:
    config_path = (Path(path) if path else _default_path()).resolve()
    with open(config_path, "rb") as fh:
        raw = _toml.load(fh)

    root = config_path.parent.parent  # <root>/config/pipeline.toml

    def p(value: str) -> Path:
        candidate = Path(value)
        return candidate if candidate.is_absolute() else (root / candidate)

    paths = raw["paths"]
    db = raw["database"]
    sql = dict(db.get("sqlserver", {}))
    sql.pop("database", None)  # the database name comes from [database] target
    duck = db.get("duckdb", {})
    export = raw.get("export", {})
    audit = raw.get("audit", {})

    # Nothing environment-specific lives in the repository: config values are the
    # fallback and the environment wins, so a CI runner or a second machine can
    # point the same files at a different server without editing them.
    sql["user"] = os.environ.get("RAILWAY_DB_USER") or sql.get("user", "")
    sql["password"] = os.environ.get("RAILWAY_DB_PASSWORD") or sql.get("password", "")
    for env, key in (
        ("RAILWAY_DB_DRIVER", "driver"),
        ("RAILWAY_DB_SERVER", "server"),
    ):
        if os.environ.get(env):
            sql[key] = os.environ[env]
    for env, key in (
        ("RAILWAY_DB_TRUSTED", "trusted_connection"),
        ("RAILWAY_DB_TRUST_CERT", "trust_server_certificate"),
    ):
        if os.environ.get(env):
            sql[key] = os.environ[env].strip().lower() in ("1", "yes", "true", "on")
    sql.setdefault("trusted_connection", True)
    sql.setdefault("trust_server_certificate", False)
    target = os.environ.get("RAILWAY_DB_TARGET") or db.get("target", "Railway_UK_Rebuild_Test")

    return Config(
        root=root,
        config_path=config_path,
        raw_csv=p(paths["raw_csv"]),
        clean_csv=p(paths["clean_csv"]),
        notebook_csv=p(paths["notebook_csv"]),
        stations_csv=p(paths["stations_csv"]),
        weather_csv=p(paths["weather_csv"]),
        places_csv=p(paths["places_csv"]),
        build_dir=p(paths.get("build_dir", "build")),
        vendor_dir=p(paths.get("vendor_dir", "vendor/wheels")),
        engine=db.get("engine", "sqlserver"),
        db_name=target,
        production_db=db.get("production", "Railway_UK"),
        duckdb_file=p(duck.get("file", "build/Railway_UK.duckdb")),
        sqlserver=sql,
        export_format=export.get("format", "legacy"),
        write_iso_copy=bool(export.get("write_iso_copy", True)),
        expected_rows=int(audit.get("expected_rows", 31653)),
        expected_csv_sha256=str(audit.get("expected_csv_sha256", "")),
        expected_raw_sha256=str(audit.get("expected_raw_sha256", "")),
        allow_production=False,
        sql_dir=root / "sql",
        publish_dir=p((raw.get("publish", {}) or {}).get("dir", "build/published")),
    )


def _default_path() -> Path:
    return Path(__file__).resolve().parent.parent / "config" / "pipeline.toml"
