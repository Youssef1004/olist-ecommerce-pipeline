"""Calendar dimension generation (built in Python to stay database-agnostic)."""

from __future__ import annotations

import logging
from datetime import date

import pandas as pd
from sqlalchemy import Connection, text

logger = logging.getLogger(__name__)


def build_date_dimension(start: date, end: date) -> pd.DataFrame:
    """Return one row per calendar day between `start` and `end` (inclusive)."""
    days = pd.date_range(start=start, end=end, freq="D")
    iso = days.isocalendar()
    return pd.DataFrame(
        {
            "date_key": (days.year * 10_000 + days.month * 100 + days.day).astype("int64"),
            "full_date": days.date,
            "year": days.year.astype("int64"),
            "quarter": days.quarter.astype("int64"),
            "month": days.month.astype("int64"),
            "month_name": days.month_name(),
            "year_month": days.strftime("%Y-%m"),
            "day_of_month": days.day.astype("int64"),
            "day_of_week": (days.day_of_week + 1).astype("int64"),  # 1 = Monday
            "day_name": days.day_name(),
            "week_of_year": iso["week"].to_numpy().astype("int64"),
            "is_weekend": (days.day_of_week >= 5).astype("int64"),
        }
    )


def load_date_dimension(conn: Connection, start: date, end: date) -> int:
    """Insert calendar days missing from dim_date. Returns the number of rows added."""
    existing = {row[0] for row in conn.execute(text("SELECT date_key FROM dim_date"))}
    frame = build_date_dimension(start, end)
    missing = frame[~frame["date_key"].isin(existing)]
    if not missing.empty:
        missing.to_sql("dim_date", conn, if_exists="append", index=False, chunksize=1_000)
    logger.info("dim_date: %d new days (%s -> %s)", len(missing), start, end)
    return len(missing)
