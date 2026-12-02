"""Load step: write a validated batch to the staging tables."""

from __future__ import annotations

import logging

import pandas as pd
from sqlalchemy import Connection, text

from olist_pipeline.extract import Frames

logger = logging.getLogger(__name__)

# Frame name -> (staging table, columns in table order).
STAGING_TABLES: dict[str, tuple[str, list[str]]] = {
    "orders": ("stg_orders", [
        "order_id", "customer_id", "order_status", "order_purchase_timestamp",
        "order_approved_at", "order_delivered_carrier_date", "order_delivered_customer_date",
        "order_estimated_delivery_date", "purchase_date_key", "delivered_date_key",
        "estimated_delivery_date_key", "delivery_days", "delivery_delay_days",
        "is_late_delivery", "batch_key",
    ]),
    "order_items": ("stg_order_items", [
        "order_id", "order_item_id", "product_id", "seller_id", "shipping_limit_date",
        "price", "freight_value",
    ]),
    "customers": ("stg_customers", [
        "customer_id", "customer_unique_id", "customer_zip_code_prefix", "customer_city",
        "customer_state",
    ]),
    "products": ("stg_products", [
        "product_id", "product_category_name", "product_category_name_english",
        "product_name_length", "product_description_length", "product_photos_qty",
        "product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm",
    ]),
    "sellers": ("stg_sellers", [
        "seller_id", "seller_zip_code_prefix", "seller_city", "seller_state",
    ]),
    "payments": ("stg_payments", [
        "order_id", "payment_sequential", "payment_type", "payment_installments",
        "payment_value",
    ]),
    "reviews": ("stg_reviews", [
        "review_id", "order_id", "review_score", "review_creation_date",
        "review_answer_timestamp",
    ]),
}


def truncate_staging(conn: Connection) -> None:
    """Empty every staging table (DELETE is portable; TRUNCATE is not on SQLite)."""
    for table, _ in STAGING_TABLES.values():
        conn.execute(text(f"DELETE FROM {table}"))


def _to_db_values(df: pd.DataFrame) -> pd.DataFrame:
    """Convert pandas nullable types to plain Python objects with None for missing values."""
    out = df.astype(object)
    return out.where(df.notna(), None)


def load_staging(conn: Connection, frames: Frames) -> dict[str, int]:
    """Replace staging content with the given batch. Returns rows loaded per table."""
    truncate_staging(conn)
    counts: dict[str, int] = {}
    for name, (table, columns) in STAGING_TABLES.items():
        df = frames[name]
        missing = set(columns) - set(df.columns)
        if missing:
            raise KeyError(f"Frame {name!r} lacks columns for {table}: {sorted(missing)}")
        if not df.empty:
            _to_db_values(df[columns]).to_sql(
                table, conn, if_exists="append", index=False, chunksize=5_000
            )
        counts[table] = len(df)
        logger.debug("Staged %-16s %7d rows", table, len(df))
    logger.info("Staging loaded: %s", ", ".join(f"{t}={n}" for t, n in counts.items()))
    return counts
