"""Load: create the schema in DuckDB and bulk-load the star schema."""
from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

from . import config
from .logging_utils import get_logger

log = get_logger("airline_dwh.load")

DIM_ORDER = ["dim_date", "dim_airline", "dim_airport", "dim_route", "dim_aircraft", "dim_cancellation_reason"]
FACT_ORDER = ["fact_flight_segment", "fact_route_month", "fact_flight_lifecycle"]


def connect(db_path: Path | str | None = None, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    config.ensure_dirs()
    con = duckdb.connect(str(db_path or config.DB_PATH), read_only=read_only)
    if not read_only:
        con.execute("CREATE SCHEMA IF NOT EXISTS warehouse")
        con.execute("CREATE SCHEMA IF NOT EXISTS marts")
    return con


def run_sql_folder(con: duckdb.DuckDBPyConnection, folder: Path) -> list[str]:
    executed = []
    for path in sorted(Path(folder).glob("*.sql")):
        con.execute(path.read_text(encoding="utf-8"))
        executed.append(path.name)
        log.info("ran %s", path.name)
    return executed


def _native(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    for column in out.columns:
        dtype = str(out[column].dtype)
        if dtype == "boolean":
            out[column] = out[column].astype("bool")
        elif dtype == "string":
            out[column] = out[column].astype("object").where(out[column].notna(), None)
        elif dtype in {"Int64", "Int32"}:
            out[column] = out[column].astype("float64").where(out[column].notna(), None)
    return out


def load_table(con: duckdb.DuckDBPyConnection, table: str, frame: pd.DataFrame) -> int:
    columns = ", ".join(frame.columns)
    con.register("_incoming", _native(frame))
    con.execute(f"INSERT INTO {table} ({columns}) SELECT {columns} FROM _incoming")
    con.unregister("_incoming")
    count = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    log.info("loaded %-26s %s rows", table.split(".")[-1], f"{count:,}")
    return count


def load_all(con: duckdb.DuckDBPyConnection, dims: dict[str, pd.DataFrame], facts: dict[str, pd.DataFrame]) -> dict[str, int]:
    counts = {}
    for name in DIM_ORDER:
        counts[name] = load_table(con, f"warehouse.{name}", dims[name])
    for name in FACT_ORDER:
        counts[name] = load_table(con, f"warehouse.{name}", facts[name])
    return counts


def build_schema(con: duckdb.DuckDBPyConnection) -> None:
    run_sql_folder(con, config.SQL_DIR / "ddl")


def build_marts(con: duckdb.DuckDBPyConnection) -> list[str]:
    return run_sql_folder(con, config.SQL_DIR / "marts")
