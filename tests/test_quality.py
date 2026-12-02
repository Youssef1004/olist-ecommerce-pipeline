"""Unit tests for data quality checks."""

from __future__ import annotations

from collections import Counter
from datetime import date
from pathlib import Path

import pandas as pd

from olist_pipeline.clean import clean_all
from olist_pipeline.extract import list_batches, read_source, slice_batch
from olist_pipeline.quality import (
    check_duplicates,
    check_missing_reference,
    check_non_negative,
    check_order_dates,
    check_orphans,
    check_range,
    check_required,
    run_quality_checks,
)

MIN_DATE, MAX_DATE = date(2016, 1, 1), date(2019, 12, 31)


def _orders(**overrides: list[object]) -> pd.DataFrame:
    base: dict[str, list[object]] = {
        "order_id": ["o1"],
        "order_status": ["delivered"],
        "order_purchase_timestamp": ["2017-05-10 12:00"],
        "order_approved_at": ["2017-05-10 13:00"],
        "order_delivered_carrier_date": ["2017-05-11 09:00"],
        "order_delivered_customer_date": ["2017-05-15 16:00"],
        "order_estimated_delivery_date": ["2017-05-25 00:00"],
    }
    base.update(overrides)
    df = pd.DataFrame(base)
    for col in df.columns:
        if col.startswith("order_") and col not in ("order_id", "order_status"):
            df[col] = pd.to_datetime(df[col])
    return df


def test_duplicates_keep_first_occurrence() -> None:
    df = pd.DataFrame({"order_id": ["a", "b", "a"], "v": [1, 2, 3]})
    out, res = check_duplicates(df, "orders", ["order_id"])
    assert out["v"].tolist() == [1, 2]
    assert (res.failed_rows, res.action, res.severity) == (1, "dropped", "warning")


def test_duplicates_use_composite_key() -> None:
    df = pd.DataFrame({"order_id": ["a", "a", "a"], "order_item_id": [1, 2, 1]})
    out, res = check_duplicates(df, "order_items", ["order_id", "order_item_id"])
    assert len(out) == 2 and res.failed_rows == 1


def test_required_drops_rows_with_nulls_and_reports_columns() -> None:
    df = pd.DataFrame({"a": [1, None, 3, None], "b": ["x", "y", None, None]})
    out, res = check_required(df, "t", ["a", "b"])
    assert len(out) == 1
    assert res.failed_rows == 3
    assert res.severity == "error"
    assert res.details == "a=2, b=2"


def test_non_negative_drops_negative_amounts() -> None:
    df = pd.DataFrame({"price": [10.0, -1.0, 0.0], "freight_value": [1.0, 1.0, -0.5]})
    out, res = check_non_negative(df, "order_items", ["price", "freight_value"])
    assert out["price"].tolist() == [10.0]
    assert res.failed_rows == 2


def test_range_check_ignores_nulls() -> None:
    df = pd.DataFrame({"review_score": pd.array([1, 5, 0, 7, None], dtype="Int64")})
    out, res = check_range(df, "reviews", "review_score", 1, 5)
    assert len(out) == 3 and res.failed_rows == 2


def test_clean_order_passes_all_date_checks() -> None:
    out, results = check_order_dates(_orders(), MIN_DATE, MAX_DATE)
    assert len(out) == 1
    assert all(r.passed for r in results)


def test_delivery_before_purchase_is_nullified_not_dropped() -> None:
    orders = _orders(order_delivered_customer_date=["2017-05-01 10:00"])
    out, results = check_order_dates(orders, MIN_DATE, MAX_DATE)
    by_name = {r.check_name: r for r in results}

    assert len(out) == 1
    assert pd.isna(out.loc[0, "order_delivered_customer_date"])
    assert by_name["incoherent_order_delivered_customer_date"].failed_rows == 1
    assert by_name["incoherent_order_delivered_customer_date"].action == "nullified"
    # The order is 'delivered' but has lost its date -> reported as info.
    assert by_name["delivered_without_delivery_date"].failed_rows == 1


def test_date_outside_calendar_is_nullified() -> None:
    orders = _orders(order_estimated_delivery_date=["2031-01-01 00:00"])
    out, results = check_order_dates(orders, MIN_DATE, MAX_DATE)
    assert pd.isna(out.loc[0, "order_estimated_delivery_date"])
    assert {r.check_name: r.failed_rows for r in results}[
        "incoherent_order_estimated_delivery_date"] == 1


def test_purchase_outside_calendar_drops_order() -> None:
    orders = _orders(order_purchase_timestamp=["2015-06-01 12:00"])
    out, results = check_order_dates(orders, MIN_DATE, MAX_DATE)
    assert out.empty
    assert results[0].check_name == "purchase_date_out_of_range"
    assert results[0].failed_rows == 1


def test_orphans_are_dropped() -> None:
    items = pd.DataFrame({"order_id": ["o1", "o2", "o3"]})
    out, res = check_orphans(items, "order_items", {"o1", "o3"})
    assert out["order_id"].tolist() == ["o1", "o3"]
    assert res.failed_rows == 1


def test_missing_reference_is_flagged_only() -> None:
    res = check_missing_reference(pd.DataFrame({"product_id": ["p1", "p9"]}), "order_items",
                                  "product_id", {"p1"})
    assert (res.failed_rows, res.action) == (1, "flagged")


def test_full_run_catches_every_injected_anomaly(sample_dir: Path) -> None:
    """The sample generator injects known defects; all must be caught across batches."""
    source = read_source(sample_dir)
    failed: Counter[tuple[str, str]] = Counter()
    n_checks = set()
    for batch in list_batches(source["orders"], "M"):
        report = run_quality_checks(clean_all(slice_batch(source, batch)), MIN_DATE, MAX_DATE)
        n_checks.add(len(report.results))
        for r in report.results:
            failed[(r.table_name, r.check_name)] += r.failed_rows
        # Nothing left in the batch violates the hard rules.
        assert not report.frames["orders"]["order_id"].duplicated().any()
        assert (report.frames["order_items"]["price"] >= 0).all()

    assert len(n_checks) == 1  # every batch reports the same full set of checks
    assert failed[("orders", "duplicate_primary_key")] == 1
    assert failed[("orders", "null_required_column")] == 1
    assert failed[("order_items", "duplicate_primary_key")] == 1
    assert failed[("order_items", "negative_amount")] == 1
    assert failed[("payments", "duplicate_primary_key")] == 1
    assert failed[("reviews", "review_score_out_of_range")] == 1
    assert failed[("orders", "incoherent_order_delivered_customer_date")] >= 1
