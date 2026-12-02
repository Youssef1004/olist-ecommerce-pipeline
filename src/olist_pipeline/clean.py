"""Clean step: cast types, standardise text, and derive analytical columns.

Functions are pure (DataFrame in, DataFrame out) so they are easy to unit test.
Invalid values become nulls here; `quality.py` then decides what to do with them.
"""

from __future__ import annotations

import pandas as pd

from olist_pipeline.extract import Frames

ORDER_DATE_COLUMNS = [
    "order_purchase_timestamp",
    "order_approved_at",
    "order_delivered_carrier_date",
    "order_delivered_customer_date",
    "order_estimated_delivery_date",
]

UNKNOWN_CATEGORY_PT = "sem_categoria"
UNKNOWN_CATEGORY_EN = "unknown"


# --- generic casting helpers -------------------------------------------------


def to_timestamp(series: pd.Series) -> pd.Series:
    """Parse ISO-like timestamps; invalid values become NaT."""
    return pd.to_datetime(series, errors="coerce", format="ISO8601")


def to_int(series: pd.Series) -> pd.Series:
    """Parse integers (nullable Int64); invalid values become <NA>.

    Values like '3.0' are accepted, non-integral values like '3.5' are rejected.
    """
    numeric = pd.to_numeric(series, errors="coerce")
    numeric = numeric.where(numeric.isna() | (numeric == numeric.round()))
    return numeric.astype("Int64")


def to_money(series: pd.Series) -> pd.Series:
    """Parse decimal amounts rounded to cents; invalid values become NaN."""
    return pd.to_numeric(series, errors="coerce").round(2)


def strip_text(series: pd.Series) -> pd.Series:
    """Trim whitespace and turn empty strings into nulls."""
    stripped = series.astype("string").str.strip()
    return stripped.mask(stripped == "")


def zip_prefix(series: pd.Series) -> pd.Series:
    """Brazilian ZIP prefixes are 5 digits; restore leading zeros lost by spreadsheets."""
    return strip_text(series).str.zfill(5)


def city_name(series: pd.Series) -> pd.Series:
    return strip_text(series).str.lower().str.title()


def state_code(series: pd.Series) -> pd.Series:
    return strip_text(series).str.upper()


def date_key(series: pd.Series) -> pd.Series:
    """Convert timestamps to YYYYMMDD integer keys matching dim_date.date_key."""
    return (series.dt.year * 10_000 + series.dt.month * 100 + series.dt.day).astype("Int64")


# --- table cleaners ----------------------------------------------------------


def clean_orders(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["order_id"] = strip_text(out["order_id"])
    out["customer_id"] = strip_text(out["customer_id"])
    out["order_status"] = strip_text(out["order_status"]).str.lower()
    for col in ORDER_DATE_COLUMNS:
        out[col] = to_timestamp(out[col])
    return out


def clean_order_items(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in ("order_id", "product_id", "seller_id"):
        out[col] = strip_text(out[col])
    out["order_item_id"] = to_int(out["order_item_id"])
    out["shipping_limit_date"] = to_timestamp(out["shipping_limit_date"])
    out["price"] = to_money(out["price"])
    out["freight_value"] = to_money(out["freight_value"])
    return out


def clean_customers(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["customer_id"] = strip_text(out["customer_id"])
    out["customer_unique_id"] = strip_text(out["customer_unique_id"])
    out["customer_zip_code_prefix"] = zip_prefix(out["customer_zip_code_prefix"])
    out["customer_city"] = city_name(out["customer_city"])
    out["customer_state"] = state_code(out["customer_state"])
    return out


def clean_products(df: pd.DataFrame, translation: pd.DataFrame) -> pd.DataFrame:
    """Fix source column typos, cast measures and attach the English category name."""
    out = df.rename(
        columns={
            "product_name_lenght": "product_name_length",
            "product_description_lenght": "product_description_length",
        }
    ).copy()
    out["product_id"] = strip_text(out["product_id"])
    out["product_category_name"] = strip_text(out["product_category_name"]).str.lower()
    for col in (
        "product_name_length",
        "product_description_length",
        "product_photos_qty",
        "product_weight_g",
        "product_length_cm",
        "product_height_cm",
        "product_width_cm",
    ):
        out[col] = to_int(out[col])

    lookup = (
        translation.assign(
            product_category_name=strip_text(translation["product_category_name"]).str.lower(),
            product_category_name_english=strip_text(
                translation["product_category_name_english"]
            ).str.lower(),
        )
        .dropna(subset=["product_category_name"])
        .drop_duplicates("product_category_name")
        .set_index("product_category_name")["product_category_name_english"]
    )
    out["product_category_name_english"] = out["product_category_name"].map(lookup)
    out["product_category_name"] = out["product_category_name"].fillna(UNKNOWN_CATEGORY_PT)
    out["product_category_name_english"] = out["product_category_name_english"].fillna(
        UNKNOWN_CATEGORY_EN
    )
    return out


def clean_sellers(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["seller_id"] = strip_text(out["seller_id"])
    out["seller_zip_code_prefix"] = zip_prefix(out["seller_zip_code_prefix"])
    out["seller_city"] = city_name(out["seller_city"])
    out["seller_state"] = state_code(out["seller_state"])
    return out


def clean_payments(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["order_id"] = strip_text(out["order_id"])
    out["payment_sequential"] = to_int(out["payment_sequential"])
    out["payment_type"] = strip_text(out["payment_type"]).str.lower()
    out["payment_installments"] = to_int(out["payment_installments"])
    out["payment_value"] = to_money(out["payment_value"])
    return out


def clean_reviews(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["review_id"] = strip_text(out["review_id"])
    out["order_id"] = strip_text(out["order_id"])
    out["review_score"] = to_int(out["review_score"])
    out["review_creation_date"] = to_timestamp(out["review_creation_date"])
    out["review_answer_timestamp"] = to_timestamp(out["review_answer_timestamp"])
    return out


def clean_all(raw: Frames) -> Frames:
    """Apply every table cleaner. The translation table is folded into products."""
    return {
        "orders": clean_orders(raw["orders"]),
        "order_items": clean_order_items(raw["order_items"]),
        "customers": clean_customers(raw["customers"]),
        "products": clean_products(raw["products"], raw["category_translation"]),
        "sellers": clean_sellers(raw["sellers"]),
        "payments": clean_payments(raw["payments"]),
        "reviews": clean_reviews(raw["reviews"]),
    }


# --- derived columns (run after quality checks) ------------------------------


def enrich_orders(orders: pd.DataFrame, batch_key: str) -> pd.DataFrame:
    """Add date keys and delivery KPIs used by the fact table.

    - delivery_days: whole days between purchase and customer delivery
    - delivery_delay_days: calendar days between estimated and actual delivery (> 0 = late)
    - is_late_delivery: 1 if delivered after the estimated date, 0 if on time, NULL otherwise
    """
    out = orders.copy()
    purchased = out["order_purchase_timestamp"]
    delivered = out["order_delivered_customer_date"]
    estimated = out["order_estimated_delivery_date"]

    out["purchase_date_key"] = date_key(purchased)
    out["delivered_date_key"] = date_key(delivered)
    out["estimated_delivery_date_key"] = date_key(estimated)

    out["delivery_days"] = (delivered - purchased).dt.days.astype("Int64")
    delay = (delivered.dt.normalize() - estimated.dt.normalize()).dt.days.astype("Int64")
    out["delivery_delay_days"] = delay
    out["is_late_delivery"] = (delay > 0).astype("Int64").where(delay.notna())
    out["batch_key"] = batch_key
    return out
