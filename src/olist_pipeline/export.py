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


# Decimal measures: never converted to integers even if every value happens to be whole.
DECIMAL_COLUMNS = frozenset(
    {"price", "freight_value", "item_total", "allocated_payment", "review_score"}
)


def restore_integer_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Turn float columns holding only whole numbers back into nullable integers.

    pandas reads integer columns containing NULLs as float, which would export keys as
    '20171010.0' and break Power BI relationships (and parsing under non-English locales).
    """
    out = df.copy()
    for col in out.select_dtypes(include="float").columns:
        if col in DECIMAL_COLUMNS:
            continue
        values = out[col].dropna()
        if (values == values.round()).all():
            out[col] = out[col].astype("Int64")
    return out


def export_tables(engine: Engine, output_dir: Path) -> dict[str, int]:
    """Write each presentation/ops table to `<output_dir>/<table>.csv` (UTF-8, dot decimals)."""
    output_dir.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    with engine.connect() as conn:
        for table in EXPORT_TABLES:
            df = restore_integer_columns(pd.read_sql(text(f"SELECT * FROM {table}"), conn))
            df.to_csv(output_dir / f"{table}.csv", index=False)
            counts[table] = len(df)
            logger.info("Exported %-13s %8d rows", table, len(df))
    return counts
