"""Pipeline orchestration: extract -> clean -> quality -> load staging -> transform.

Each batch runs in a single database transaction, so a failure leaves the star
schema untouched and the watermark unchanged: the next run simply retries it.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date

from sqlalchemy import Engine, text

from olist_pipeline.clean import clean_all, enrich_orders
from olist_pipeline.config import Settings
from olist_pipeline.db import create_schema
from olist_pipeline.dim_date import load_date_dimension
from olist_pipeline.etl_log import finish_run, last_successful_batch_end, start_run
from olist_pipeline.extract import Batch, Frames, list_batches, read_source, slice_batch
from olist_pipeline.load import load_staging
from olist_pipeline.quality import QualityReport, run_quality_checks
from olist_pipeline.transform import run_transforms

logger = logging.getLogger(__name__)


class PipelineError(RuntimeError):
    """A batch failed; details are stored in etl_log."""


@dataclass(frozen=True)
class RunSummary:
    run_id: int
    batch_key: str
    status: str
    rows_extracted: int
    rows_rejected: int
    rows_loaded: int


def prepare_database(engine: Engine, settings: Settings) -> None:
    """Create tables and the calendar if needed (idempotent)."""
    create_schema(engine)
    with engine.begin() as conn:
        load_date_dimension(conn, settings.date_dim_start, settings.date_dim_end)


def prune_reference_tables(frames: Frames) -> Frames:
    """Keep only customers/products/sellers still referenced after quality checks."""
    out = dict(frames)
    orders, items = out["orders"], out["order_items"]
    out["customers"] = out["customers"][out["customers"]["customer_id"].isin(
        set(orders["customer_id"]))]
    out["products"] = out["products"][out["products"]["product_id"].isin(
        set(items["product_id"]))]
    out["sellers"] = out["sellers"][out["sellers"]["seller_id"].isin(set(items["seller_id"]))]
    return out


def process_batch(engine: Engine, source: Frames, batch: Batch, settings: Settings) -> RunSummary:
    """Run the full ETL for one batch and record the outcome in etl_log."""
    run_id = start_run(engine, batch)
    logger.info("=== Run %d | batch %s (%s -> %s) ===", run_id, batch.key, batch.start,
                batch.end)
    rows_extracted = 0
    report: QualityReport | None = None
    try:
        raw = slice_batch(source, batch)
        rows_extracted = sum(len(df) for name, df in raw.items()
                             if name != "category_translation")

        report = run_quality_checks(clean_all(raw), settings.date_dim_start,
                                    settings.date_dim_end)
        frames = prune_reference_tables(report.frames)
        frames["orders"] = enrich_orders(frames["orders"], batch.key)

        with engine.begin() as conn:  # one transaction: all or nothing
            load_staging(conn, frames)
            run_transforms(conn)
            rows_loaded = int(conn.execute(
                text("SELECT COUNT(*) FROM fact_orders WHERE batch_key = :key"),
                {"key": batch.key},
            ).scalar_one())
    except Exception as exc:
        logger.exception("Run %d failed for batch %s", run_id, batch.key)
        finish_run(
            engine, run_id, status="failed", rows_extracted=rows_extracted,
            rows_rejected=report.rows_rejected if report else 0,
            error_message=f"{type(exc).__name__}: {exc}",
            dq_results=report.results if report else None,
        )
        raise PipelineError(f"Batch {batch.key} failed (run {run_id}): {exc}") from exc

    finish_run(
        engine, run_id, status="success", rows_extracted=rows_extracted,
        rows_rejected=report.rows_rejected, rows_loaded=rows_loaded,
        dq_results=report.results,
    )
    logger.info("Run %d succeeded: extracted=%d rejected=%d fact_rows=%d", run_id,
                rows_extracted, report.rows_rejected, rows_loaded)
    return RunSummary(run_id, batch.key, "success", rows_extracted, report.rows_rejected,
                      rows_loaded)


def select_batches(
    batches: list[Batch], watermark: date | None, max_batches: int | None, batch_key: str | None
) -> list[Batch]:
    """Pick what to process: an explicit batch, or the next ones after the watermark."""
    if batch_key is not None:
        chosen = [b for b in batches if b.key == batch_key]
        if not chosen:
            raise PipelineError(f"Unknown batch {batch_key!r}. Available: "
                                f"{[b.key for b in batches]}")
        return chosen
    pending = [b for b in batches if watermark is None or b.start > watermark]
    return pending if max_batches is None else pending[:max_batches]


def run_pipeline(
    engine: Engine,
    settings: Settings,
    *,
    max_batches: int | None = 1,
    batch_key: str | None = None,
) -> list[RunSummary]:
    """Process pending batches in chronological order.

    - default: the next batch only (simulates one scheduled daily run)
    - max_batches=None: catch up on every pending batch
    - batch_key: re-process one specific batch (idempotent thanks to upserts)
    Stops at the first failure.
    """
    prepare_database(engine, settings)
    source = read_source(settings.raw_data_dir)
    batches = list_batches(source["orders"], settings.batch_freq)
    watermark = last_successful_batch_end(engine)
    todo = select_batches(batches, watermark, max_batches, batch_key)

    logger.info("Watermark: %s | %d batches in source | %d to process",
                watermark or "none", len(batches), len(todo))
    if not todo:
        logger.info("Nothing to do: the star schema is up to date")
        return []
    return [process_batch(engine, source, batch, settings) for batch in todo]
