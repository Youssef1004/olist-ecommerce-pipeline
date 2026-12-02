"""Transform step: build the star schema from staging with the SQL files in sql/transform/."""

from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import Connection

from olist_pipeline.config import SQL_DIR
from olist_pipeline.db import run_sql_file

logger = logging.getLogger(__name__)

TRANSFORM_DIR = Path("transform")


def transform_files() -> list[Path]:
    """Transform scripts in execution order (dimensions before the fact table)."""
    return sorted((SQL_DIR / TRANSFORM_DIR).glob("*.sql"))


def run_transforms(conn: Connection) -> None:
    """Upsert dimensions then the fact table, inside the caller's transaction."""
    for path in transform_files():
        logger.info("Transform %s", path.name)
        run_sql_file(conn, TRANSFORM_DIR / path.name)
