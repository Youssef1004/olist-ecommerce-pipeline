"""Tests for the CSV export used by Power BI."""

from __future__ import annotations

import pandas as pd
from sqlalchemy import Engine

from olist_pipeline.config import Settings
from olist_pipeline.export import EXPORT_TABLES, export_tables, restore_integer_columns
from olist_pipeline.pipeline import run_pipeline


def test_restore_integer_columns_keeps_decimals() -> None:
    df = pd.DataFrame({
        "delivered_date_key": [20171010.0, None],
        "price": [29.0, 30.0],          # whole by chance, still a decimal measure
        "ratio": [0.5, 1.0],
    })
    out = restore_integer_columns(df)
    assert str(out["delivered_date_key"].dtype) == "Int64"
    assert out["price"].dtype == "float64"
    assert out["ratio"].dtype == "float64"


def test_export_writes_clean_integer_keys(engine: Engine, settings: Settings, tmp_path) -> None:
    run_pipeline(engine, settings)
    counts = export_tables(engine, tmp_path / "marts")

    assert set(counts) == set(EXPORT_TABLES)
    fact = pd.read_csv(tmp_path / "marts" / "fact_orders.csv", dtype=str)
    keys = fact["delivered_date_key"].dropna()
    assert not keys.empty
    assert not keys.str.contains(r"\.").any()  # no '20171010.0'
