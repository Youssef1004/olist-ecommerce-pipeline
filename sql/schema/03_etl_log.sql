-- =============================================================================
-- Operational tables: run history and data quality results
-- =============================================================================

-- One row per pipeline run (one incremental batch). The latest successful
-- batch_end acts as the watermark for the next incremental run.
CREATE TABLE IF NOT EXISTS etl_log (
    run_id          __IDENTITY_PK__,
    batch_key       TEXT        NOT NULL,           -- e.g. 2017-03 for a monthly batch
    batch_start     DATE        NOT NULL,
    batch_end       DATE        NOT NULL,
    started_at      TIMESTAMP   NOT NULL,
    finished_at     TIMESTAMP,
    status          TEXT        NOT NULL CHECK (status IN ('running', 'success', 'failed')),
    rows_extracted  INTEGER     NOT NULL DEFAULT 0, -- source rows read for the batch (all tables)
    rows_rejected   INTEGER     NOT NULL DEFAULT 0, -- rows dropped by quality checks
    rows_loaded     INTEGER     NOT NULL DEFAULT 0, -- fact rows inserted or updated
    error_message   TEXT
);

CREATE INDEX IF NOT EXISTS ix_etl_log_status ON etl_log (status, batch_end);

-- One row per data quality check per run, including checks that found nothing,
-- so the Power BI report can show data quality trends over time.
CREATE TABLE IF NOT EXISTS dq_results (
    check_id        __IDENTITY_PK__,
    run_id          BIGINT      NOT NULL REFERENCES etl_log (run_id),
    table_name      TEXT        NOT NULL,
    check_name      TEXT        NOT NULL,
    severity        TEXT        NOT NULL CHECK (severity IN ('info', 'warning', 'error')),
    failed_rows     INTEGER     NOT NULL,
    action          TEXT        NOT NULL,           -- e.g. 'dropped', 'nullified', 'flagged'
    details         TEXT,
    checked_at      TIMESTAMP   NOT NULL DEFAULT CURRENT_TIMESTAMP
);
