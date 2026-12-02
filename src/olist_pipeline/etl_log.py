"""Run bookkeeping in etl_log / dq_results, and the incremental watermark."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import Engine, text

from olist_pipeline.extract import Batch
from olist_pipeline.quality import CheckResult

MAX_ERROR_LENGTH = 2_000


def utc_now() -> datetime:
    """Naive UTC timestamp (TIMESTAMP columns carry no time zone)."""
    return datetime.now(UTC).replace(tzinfo=None)


def _as_date(value: Any) -> date:
    """SQLite returns dates as ISO strings, PostgreSQL as date objects."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def start_run(engine: Engine, batch: Batch) -> int:
    """Insert a 'running' row and return its run_id (committed immediately)."""
    with engine.begin() as conn:
        run_id = conn.execute(
            text(
                "INSERT INTO etl_log (batch_key, batch_start, batch_end, started_at, status) "
                "VALUES (:key, :start, :end, :now, 'running') RETURNING run_id"
            ),
            {"key": batch.key, "start": batch.start, "end": batch.end, "now": utc_now()},
        ).scalar_one()
    return int(run_id)


def finish_run(
    engine: Engine,
    run_id: int,
    *,
    status: str,
    rows_extracted: int = 0,
    rows_rejected: int = 0,
    rows_loaded: int = 0,
    error_message: str | None = None,
    dq_results: list[CheckResult] | None = None,
) -> None:
    """Close a run and store its quality results, in a transaction of its own.

    Kept separate from the data transaction so failures are recorded even when the
    batch itself is rolled back.
    """
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE etl_log SET finished_at = :now, status = :status, "
                "rows_extracted = :extracted, rows_rejected = :rejected, "
                "rows_loaded = :loaded, error_message = :error WHERE run_id = :run_id"
            ),
            {
                "now": utc_now(),
                "status": status,
                "extracted": rows_extracted,
                "rejected": rows_rejected,
                "loaded": rows_loaded,
                "error": error_message[:MAX_ERROR_LENGTH] if error_message else None,
                "run_id": run_id,
            },
        )
        if dq_results:
            conn.execute(
                text(
                    "INSERT INTO dq_results (run_id, table_name, check_name, severity, "
                    "failed_rows, action, details) VALUES (:run_id, :table_name, "
                    ":check_name, :severity, :failed_rows, :action, :details)"
                ),
                [
                    {
                        "run_id": run_id,
                        "table_name": r.table_name,
                        "check_name": r.check_name,
                        "severity": r.severity,
                        "failed_rows": r.failed_rows,
                        "action": r.action,
                        "details": r.details or None,
                    }
                    for r in dq_results
                ],
            )


def last_successful_batch_end(engine: Engine) -> date | None:
    """Incremental watermark: end date of the latest successfully loaded batch."""
    with engine.connect() as conn:
        value = conn.execute(
            text("SELECT MAX(batch_end) FROM etl_log WHERE status = 'success'")
        ).scalar()
    return None if value is None else _as_date(value)


def recent_runs(engine: Engine, limit: int = 20) -> list[dict[str, Any]]:
    """Latest runs, newest first, for the `status` command."""
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT run_id, batch_key, status, started_at, finished_at, rows_extracted, "
                "rows_rejected, rows_loaded, error_message FROM etl_log "
                "ORDER BY run_id DESC LIMIT :limit"
            ),
            {"limit": limit},
        ).mappings()
        return [dict(row) for row in rows]
