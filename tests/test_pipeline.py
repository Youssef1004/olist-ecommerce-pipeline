"""Integration tests: full pipeline runs against a real database (SQLite or PostgreSQL)."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from sqlalchemy import Connection, Engine, text

from olist_pipeline import pipeline
from olist_pipeline.config import Settings
from olist_pipeline.db import table_count
from olist_pipeline.etl_log import last_successful_batch_end
from olist_pipeline.pipeline import PipelineError, run_pipeline

BATCHES = ["2017-01", "2017-02", "2017-03"]


def scalar(conn: Connection, sql: str, **params: Any) -> Any:
    return conn.execute(text(sql), params).scalar_one()


def test_default_run_processes_one_batch_and_logs_it(engine: Engine, settings: Settings) -> None:
    summaries = run_pipeline(engine, settings)

    assert [s.batch_key for s in summaries] == ["2017-01"]
    assert last_successful_batch_end(engine) == date(2017, 1, 31)
    with engine.connect() as conn:
        row = conn.execute(text("SELECT status, rows_loaded, finished_at FROM etl_log")).one()
        assert row.status == "success"
        assert row.rows_loaded == table_count(conn, "fact_orders") > 0
        assert row.finished_at is not None
        # Every check is recorded for the run, including the ones that passed.
        assert table_count(conn, "dq_results") > 20
        assert scalar(conn, "SELECT COUNT(*) FROM dq_results WHERE failed_rows = 0") > 0


def test_incremental_runs_follow_the_watermark(engine: Engine, settings: Settings) -> None:
    run_pipeline(engine, settings)
    second = run_pipeline(engine, settings, max_batches=5)
    assert [s.batch_key for s in second] == BATCHES[1:]
    assert run_pipeline(engine, settings) == []  # up to date: nothing to do


def test_star_schema_is_consistent(engine: Engine, settings: Settings) -> None:
    run_pipeline(engine, settings, max_batches=None)
    with engine.connect() as conn:
        facts = table_count(conn, "fact_orders")
        assert facts > 0
        # One fact row per (order, item), batch keys only from the processed batches.
        assert scalar(conn, "SELECT COUNT(DISTINCT batch_key) FROM fact_orders") == 3
        # No dangling dimension keys (sample data references every entity).
        for key in ("customer_key", "product_key", "seller_key"):
            assert scalar(conn, f"SELECT COUNT(*) FROM fact_orders WHERE {key} IS NULL") == 0
        # Every date key resolves in dim_date.
        assert scalar(conn, """
            SELECT COUNT(*) FROM fact_orders f
            LEFT JOIN dim_date d ON d.date_key = f.purchase_date_key
            WHERE d.date_key IS NULL""") == 0
        # dim_customer is unique per real customer and has repeat buyers.
        assert scalar(conn, "SELECT COUNT(*) FROM dim_customer") == scalar(
            conn, "SELECT COUNT(DISTINCT customer_unique_id) FROM dim_customer")
        assert scalar(conn, "SELECT COUNT(DISTINCT customer_key) FROM fact_orders") < facts
        # item_total = price + freight
        assert scalar(conn, """
            SELECT COUNT(*) FROM fact_orders
            WHERE ABS(item_total - (price + freight_value)) > 0.005""") == 0
        # Late flag is consistent with the delay.
        assert scalar(conn, """
            SELECT COUNT(*) FROM fact_orders
            WHERE (is_late_delivery = 1 AND delivery_delay_days <= 0)
               OR (is_late_delivery = 0 AND delivery_delay_days > 0)""") == 0


def test_payment_allocation_matches_amount_paid(engine: Engine, settings: Settings) -> None:
    """For the last batch still in staging, allocated payments sum to what was paid."""
    run_pipeline(engine, settings, max_batches=None)
    with engine.connect() as conn:
        mismatches = scalar(conn, """
            SELECT COUNT(*) FROM (
                SELECT f.order_id, SUM(f.allocated_payment) AS allocated, MAX(p.paid) AS paid
                FROM fact_orders f
                JOIN (SELECT order_id, SUM(payment_value) AS paid
                      FROM stg_payments GROUP BY order_id) p ON p.order_id = f.order_id
                GROUP BY f.order_id
            ) AS x
            WHERE ABS(allocated - paid) > 0.05""")
        assert mismatches == 0


def test_rerunning_a_batch_is_idempotent(engine: Engine, settings: Settings) -> None:
    run_pipeline(engine, settings, max_batches=None)
    tables = ("fact_orders", "dim_customer", "dim_product", "dim_seller")
    with engine.connect() as conn:
        before = {t: table_count(conn, t) for t in tables}
        revenue_before = scalar(conn, "SELECT SUM(item_total) FROM fact_orders")

    summaries = run_pipeline(engine, settings, batch_key="2017-02")

    assert summaries[0].status == "success"
    with engine.connect() as conn:
        assert {t: table_count(conn, t) for t in tables} == before
        assert scalar(conn, "SELECT SUM(item_total) FROM fact_orders") == pytest.approx(
            revenue_before)
        assert scalar(conn, "SELECT COUNT(*) FROM etl_log") == 4


def test_unknown_batch_key_is_rejected(engine: Engine, settings: Settings) -> None:
    with pytest.raises(PipelineError, match="Unknown batch"):
        run_pipeline(engine, settings, batch_key="1999-01")


def test_failed_batch_rolls_back_and_is_retried(
    engine: Engine, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_pipeline(engine, settings)  # 2017-01 OK
    with engine.connect() as conn:
        facts_before = table_count(conn, "fact_orders")

    def broken_transforms(conn: Connection) -> None:
        conn.execute(text("DELETE FROM fact_orders"))  # partial work that must be undone
        raise RuntimeError("simulated transform failure")

    monkeypatch.setattr(pipeline, "run_transforms", broken_transforms)
    with pytest.raises(PipelineError, match="2017-02"):
        run_pipeline(engine, settings)

    with engine.connect() as conn:
        failed = conn.execute(text(
            "SELECT batch_key, error_message FROM etl_log WHERE status = 'failed'")).one()
        assert failed.batch_key == "2017-02"
        assert "simulated transform failure" in failed.error_message
        assert table_count(conn, "fact_orders") == facts_before  # rolled back
        # Quality results are kept even for failed runs.
        assert scalar(conn, "SELECT COUNT(*) FROM dq_results r JOIN etl_log l "
                            "ON l.run_id = r.run_id WHERE l.status = 'failed'") > 0
    assert last_successful_batch_end(engine) == date(2017, 1, 31)  # watermark unchanged

    monkeypatch.undo()
    retried = run_pipeline(engine, settings)
    assert [s.batch_key for s in retried] == ["2017-02"]
