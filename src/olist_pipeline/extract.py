"""Extract step: read the Olist CSV files and slice them into incremental batches.

Files are read as plain strings; typing and validation happen in `clean.py` and
`quality.py`, so malformed values are counted instead of crashing the read.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

Frames = dict[str, pd.DataFrame]

# Logical table name -> Kaggle file name.
SOURCE_FILES: dict[str, str] = {
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "customers": "olist_customers_dataset.csv",
    "products": "olist_products_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "payments": "olist_order_payments_dataset.csv",
    "reviews": "olist_order_reviews_dataset.csv",
    "category_translation": "product_category_name_translation.csv",
}

# Only the columns the pipeline uses (free-text review comments are skipped).
SOURCE_COLUMNS: dict[str, list[str]] = {
    "orders": [
        "order_id",
        "customer_id",
        "order_status",
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
    ],
    "order_items": [
        "order_id",
        "order_item_id",
        "product_id",
        "seller_id",
        "shipping_limit_date",
        "price",
        "freight_value",
    ],
    "customers": [
        "customer_id",
        "customer_unique_id",
        "customer_zip_code_prefix",
        "customer_city",
        "customer_state",
    ],
    "products": [
        "product_id",
        "product_category_name",
        "product_name_lenght",  # sic: typo in the source dataset
        "product_description_lenght",
        "product_photos_qty",
        "product_weight_g",
        "product_length_cm",
        "product_height_cm",
        "product_width_cm",
    ],
    "sellers": ["seller_id", "seller_zip_code_prefix", "seller_city", "seller_state"],
    "payments": [
        "order_id",
        "payment_sequential",
        "payment_type",
        "payment_installments",
        "payment_value",
    ],
    "reviews": [
        "review_id",
        "order_id",
        "review_score",
        "review_creation_date",
        "review_answer_timestamp",
    ],
    "category_translation": ["product_category_name", "product_category_name_english"],
}


class SourceDataError(RuntimeError):
    """Raised when source files are missing or structurally invalid."""


@dataclass(frozen=True)
class Batch:
    """An incremental load unit: all orders purchased within [start, end]."""

    key: str
    start: date
    end: date


def read_source(raw_dir: Path) -> Frames:
    """Read every source CSV as strings. Raises SourceDataError if a file or column is missing."""
    missing = [name for name in SOURCE_FILES.values() if not (raw_dir / name).exists()]
    if missing:
        raise SourceDataError(
            f"Missing source files in {raw_dir}: {', '.join(missing)}. "
            "Download the Olist dataset from Kaggle (see README) or run "
            "`olist-pipeline generate-sample`."
        )

    frames: Frames = {}
    for table, filename in SOURCE_FILES.items():
        path = raw_dir / filename
        header = pd.read_csv(path, nrows=0, encoding="utf-8-sig").columns
        absent = set(SOURCE_COLUMNS[table]) - set(header)
        if absent:
            raise SourceDataError(f"{filename} is missing columns: {sorted(absent)}")
        frames[table] = pd.read_csv(
            path,
            usecols=SOURCE_COLUMNS[table],
            dtype=str,
            keep_default_na=False,
            na_values=[""],
            encoding="utf-8-sig",
        )
        logger.info("Extracted %-20s %8d rows", table, len(frames[table]))
    return frames


def _purchase_timestamps(orders: pd.DataFrame) -> pd.Series:
    return pd.to_datetime(orders["order_purchase_timestamp"], errors="coerce", format="ISO8601")


def list_batches(orders: pd.DataFrame, freq: str) -> list[Batch]:
    """Return the chronological list of batches present in the orders file."""
    purchased = _purchase_timestamps(orders)
    unparsable = int(purchased.isna().sum())
    if unparsable:
        logger.warning("%d orders have no valid purchase timestamp and belong to no batch",
                       unparsable)
    periods = sorted(purchased.dropna().dt.to_period(freq).unique())
    return [
        Batch(key=str(p), start=p.start_time.date(), end=p.end_time.date()) for p in periods
    ]


def slice_batch(source: Frames, batch: Batch) -> Frames:
    """Keep only the rows related to orders purchased within the batch window.

    Reference tables (customers, products, sellers) are restricted to the entities
    the batch actually uses, like a daily extract from an operational system.
    """
    purchased = _purchase_timestamps(source["orders"]).dt.date
    in_batch = (purchased >= batch.start) & (purchased <= batch.end)
    orders = source["orders"][in_batch.fillna(False)]

    order_ids = set(orders["order_id"].dropna())
    items = source["order_items"][source["order_items"]["order_id"].isin(order_ids)]

    return {
        "orders": orders.copy(),
        "order_items": items.copy(),
        "payments": source["payments"][source["payments"]["order_id"].isin(order_ids)].copy(),
        "reviews": source["reviews"][source["reviews"]["order_id"].isin(order_ids)].copy(),
        "customers": source["customers"][
            source["customers"]["customer_id"].isin(set(orders["customer_id"].dropna()))
        ].copy(),
        "products": source["products"][
            source["products"]["product_id"].isin(set(items["product_id"].dropna()))
        ].copy(),
        "sellers": source["sellers"][
            source["sellers"]["seller_id"].isin(set(items["seller_id"].dropna()))
        ].copy(),
        "category_translation": source["category_translation"].copy(),
    }
