"""Runtime configuration loaded from environment variables (and an optional `.env`)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

# Repository root: src/olist_pipeline/config.py -> parents[2]
PROJECT_ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = PROJECT_ROOT / "sql"

VALID_BATCH_FREQS = ("M", "W", "D")


@dataclass(frozen=True)
class Settings:
    """Immutable pipeline settings."""

    database_url: str
    raw_data_dir: Path
    batch_freq: str
    date_dim_start: date
    date_dim_end: date
    log_level: str
    log_dir: Path

    def __post_init__(self) -> None:
        if self.batch_freq not in VALID_BATCH_FREQS:
            raise ValueError(
                f"BATCH_FREQ must be one of {VALID_BATCH_FREQS}, got {self.batch_freq!r}"
            )
        if self.date_dim_start > self.date_dim_end:
            raise ValueError("DATE_DIM_START must be on or before DATE_DIM_END")


def _resolve(path: str) -> Path:
    """Resolve a path relative to the project root unless it is already absolute."""
    p = Path(path)
    return p if p.is_absolute() else PROJECT_ROOT / p


def _sqlite_url_relative_to_root(url: str) -> str:
    """Make relative SQLite file URLs point inside the project root, whatever the CWD."""
    prefix = "sqlite:///"
    if url.startswith(prefix) and not url.startswith(prefix + "/"):
        db_path = url[len(prefix) :]
        if db_path and db_path != ":memory:" and not Path(db_path).is_absolute():
            return prefix + (PROJECT_ROOT / db_path).as_posix()
    return url


def load_settings(env_file: Path | None = None) -> Settings:
    """Build settings from the environment, reading `.env` at the project root if present."""
    load_dotenv(env_file or PROJECT_ROOT / ".env", override=False)
    return Settings(
        database_url=_sqlite_url_relative_to_root(
            os.getenv("DATABASE_URL", "sqlite:///data/olist.db")
        ),
        raw_data_dir=_resolve(os.getenv("RAW_DATA_DIR", "data/raw")),
        batch_freq=os.getenv("BATCH_FREQ", "M").upper(),
        date_dim_start=date.fromisoformat(os.getenv("DATE_DIM_START", "2016-01-01")),
        date_dim_end=date.fromisoformat(os.getenv("DATE_DIM_END", "2019-12-31")),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        log_dir=_resolve(os.getenv("LOG_DIR", "logs")),
    )
