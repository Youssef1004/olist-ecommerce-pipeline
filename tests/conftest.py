"""Shared fixtures.

Database tests run on a throwaway SQLite file by default. Set TEST_DATABASE_URL to a
PostgreSQL URL (as the CI does) to run the very same tests against Postgres.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import date, datetime
from pathlib import Path

import pytest
from sqlalchemy import Engine

from olist_pipeline.config import Settings
from olist_pipeline.db import create_db_engine, drop_schema
from olist_pipeline.sample_data import generate_sample_data


@pytest.fixture(scope="session")
def sample_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Olist-shaped CSVs: 3 monthly batches with the known injected anomalies."""
    path = tmp_path_factory.mktemp("raw")
    generate_sample_data(path, n_orders=240, start=datetime(2017, 1, 1), months=3, seed=7)
    return path


@pytest.fixture
def settings(sample_dir: Path, tmp_path: Path) -> Settings:
    sqlite_url = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    return Settings(
        database_url=os.getenv("TEST_DATABASE_URL", sqlite_url),
        raw_data_dir=sample_dir,
        batch_freq="M",
        date_dim_start=date(2016, 1, 1),
        date_dim_end=date(2019, 12, 31),
        log_level="WARNING",
        log_dir=tmp_path / "logs",
    )


@pytest.fixture
def engine(settings: Settings) -> Iterator[Engine]:
    eng = create_db_engine(settings.database_url)
    drop_schema(eng)  # start clean (matters when reusing a Postgres database)
    yield eng
    eng.dispose()
