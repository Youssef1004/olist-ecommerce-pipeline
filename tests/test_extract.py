"""Tests for source reading and incremental batch slicing."""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from olist_pipeline.extract import (
    SOURCE_FILES,
    SourceDataError,
    list_batches,
    read_source,
    slice_batch,
)


def test_read_source_returns_every_table_as_strings(sample_dir: Path) -> None:
    frames = read_source(sample_dir)
    assert set(frames) == set(SOURCE_FILES)
    assert all(pd.api.types.is_string_dtype(dtype) for dtype in frames["orders"].dtypes)


def test_missing_file_raises_clear_error(sample_dir: Path, tmp_path: Path) -> None:
    for name in list(SOURCE_FILES.values())[1:]:
        shutil.copy(sample_dir / name, tmp_path / name)
    with pytest.raises(SourceDataError, match=r"olist_orders_dataset\.csv"):
        read_source(tmp_path)


def test_missing_column_raises_clear_error(sample_dir: Path, tmp_path: Path) -> None:
    for name in SOURCE_FILES.values():
        shutil.copy(sample_dir / name, tmp_path / name)
    sellers = pd.read_csv(tmp_path / SOURCE_FILES["sellers"]).drop(columns="seller_city")
    sellers.to_csv(tmp_path / SOURCE_FILES["sellers"], index=False)
    with pytest.raises(SourceDataError, match="seller_city"):
        read_source(tmp_path)


def test_list_batches_is_chronological_and_skips_invalid_dates() -> None:
    orders = pd.DataFrame({"order_purchase_timestamp": [
        "2017-03-02 10:00:00", "2017-01-15 08:00:00", "not a date", "2017-01-31 23:59:59"]})
    batches = list_batches(orders, "M")
    assert [b.key for b in batches] == ["2017-01", "2017-03"]
    assert (batches[0].start, batches[0].end) == (date(2017, 1, 1), date(2017, 1, 31))


def test_weekly_batches() -> None:
    orders = pd.DataFrame({"order_purchase_timestamp": ["2017-01-02 10:00", "2017-01-09 10:00"]})
    assert len(list_batches(orders, "W")) == 2


def test_slice_batch_keeps_only_related_rows(sample_dir: Path) -> None:
    source = read_source(sample_dir)
    first = list_batches(source["orders"], "M")[0]
    sliced = slice_batch(source, first)

    purchased = pd.to_datetime(sliced["orders"]["order_purchase_timestamp"]).dt.date
    assert purchased.between(first.start, first.end).all()

    order_ids = set(sliced["orders"]["order_id"])
    for table in ("order_items", "payments", "reviews"):
        assert set(sliced[table]["order_id"]) <= order_ids
    assert set(sliced["customers"]["customer_id"]) <= set(sliced["orders"]["customer_id"])
    assert set(sliced["products"]["product_id"]) <= set(sliced["order_items"]["product_id"])
    assert len(sliced["orders"]) < len(source["orders"])
