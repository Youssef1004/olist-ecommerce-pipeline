"""Export the star schema to CSV files (handy for Power BI when the database is SQLite)."""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd
from sqlalchemy import Engine, text

logger = logging.getLogger(__name__)

EXPORT_TABLES = (
    "dim_date",
    "dim_customer",
    "dim_product",
    "dim_seller",
    "fact_orders",
    "etl_log",
    "dq_results",
)


def export_tables(engine: Engine, output_dir: Path) -> dict[str, int]:
    """Write each presentation/ops table to `<output_dir>/<table>.csv`."""
    output_dir.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    with engine.connect() as conn:
        for table in EXPORT_TABLES:
            df = pd.read_sql(text(f"SELECT * FROM {table}"), conn)
            df.to_csv(output_dir / f"{table}.csv", index=False)
            counts[table] = len(df)
            logger.info("Exported %-13s %8d rows", table, len(df))
    return counts
