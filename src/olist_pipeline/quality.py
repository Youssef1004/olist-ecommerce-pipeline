"""Data quality checks applied to each batch before it reaches the database.

Every check returns the (possibly filtered) DataFrame and a `CheckResult`. Results are
stored in `dq_results` (including checks that passed) for monitoring in Power BI.

Policy
------
- duplicates on a primary key        -> keep first row, drop the rest   (warning)
- nulls in required columns          -> drop the row                    (error)
- negative amounts / invalid ranges  -> drop the row                    (error)
- purchase date outside the calendar -> drop the order                  (error)
- milestone date before purchase or
  outside the calendar               -> set that date to NULL, keep row (warning)
- 'delivered' order without date     -> keep, report only               (info)
- child rows of a dropped order      -> drop                            (warning)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

import pandas as pd

from olist_pipeline.extract import Frames

logger = logging.getLogger(__name__)

Severity = Literal["info", "warning", "error"]
Action = Literal["dropped", "nullified", "flagged"]

PRIMARY_KEYS: dict[str, list[str]] = {
    "orders": ["order_id"],
    "order_items": ["order_id", "order_item_id"],
    "customers": ["customer_id"],
    "products": ["product_id"],
    "sellers": ["seller_id"],
    "payments": ["order_id", "payment_sequential"],
    "reviews": ["review_id", "order_id"],
}

REQUIRED_COLUMNS: dict[str, list[str]] = {
    "orders": ["order_id", "customer_id", "order_status", "order_purchase_timestamp"],
    "order_items": ["order_id", "order_item_id", "product_id", "seller_id", "price",
                    "freight_value"],
    "customers": ["customer_id", "customer_unique_id"],
    "products": ["product_id"],
    "sellers": ["seller_id"],
    "payments": ["order_id", "payment_sequential", "payment_value"],
    "reviews": ["review_id", "order_id", "review_score"],
}

NON_NEGATIVE_COLUMNS: dict[str, list[str]] = {
    "order_items": ["price", "freight_value"],
    "payments": ["payment_value"],
}

# Order milestones that must not precede the purchase.
ORDER_MILESTONES = [
    "order_approved_at",
    "order_delivered_carrier_date",
    "order_delivered_customer_date",
    "order_estimated_delivery_date",
]

CHILD_TABLES = ("order_items", "payments", "reviews")


@dataclass(frozen=True)
class CheckResult:
    table_name: str
    check_name: str
    severity: Severity
    failed_rows: int
    action: Action
    details: str = ""

    @property
    def passed(self) -> bool:
        return self.failed_rows == 0


@dataclass
class QualityReport:
    frames: Frames
    results: list[CheckResult] = field(default_factory=list)

    @property
    def rows_rejected(self) -> int:
        """Rows removed from the batch (nullified or flagged rows are kept)."""
        return sum(r.failed_rows for r in self.results if r.action == "dropped")

    @property
    def issues(self) -> list[CheckResult]:
        return [r for r in self.results if not r.passed]


# --- individual checks -------------------------------------------------------


def check_duplicates(
    df: pd.DataFrame, table: str, key: list[str]
) -> tuple[pd.DataFrame, CheckResult]:
    """Drop rows whose primary key already appeared (first occurrence wins)."""
    dup_mask = df.duplicated(subset=key, keep="first")
    result = CheckResult(
        table, "duplicate_primary_key", "warning", int(dup_mask.sum()), "dropped",
        f"key=({', '.join(key)})",
    )
    return df[~dup_mask], result


def check_required(
    df: pd.DataFrame, table: str, columns: list[str]
) -> tuple[pd.DataFrame, CheckResult]:
    """Drop rows with a null in any required column (includes unparsable values)."""
    null_mask = df[columns].isna().any(axis=1)
    counts = df.loc[null_mask, columns].isna().sum()
    details = ", ".join(f"{col}={n}" for col, n in counts.items() if n)
    result = CheckResult(table, "null_required_column", "error", int(null_mask.sum()),
                         "dropped", details)
    return df[~null_mask], result


def check_non_negative(
    df: pd.DataFrame, table: str, columns: list[str]
) -> tuple[pd.DataFrame, CheckResult]:
    """Drop rows with a negative amount."""
    neg_mask = (df[columns] < 0).any(axis=1)
    result = CheckResult(table, "negative_amount", "error", int(neg_mask.sum()), "dropped",
                         f"columns=({', '.join(columns)})")
    return df[~neg_mask], result


def check_range(
    df: pd.DataFrame, table: str, column: str, low: int, high: int
) -> tuple[pd.DataFrame, CheckResult]:
    """Drop rows whose value lies outside [low, high]."""
    bad_mask = df[column].notna() & ~df[column].between(low, high)
    result = CheckResult(table, f"{column}_out_of_range", "error", int(bad_mask.sum()),
                         "dropped", f"expected {low}..{high}")
    return df[~bad_mask], result


def check_order_dates(
    orders: pd.DataFrame, min_date: date, max_date: date
) -> tuple[pd.DataFrame, list[CheckResult]]:
    """Validate order chronology against the purchase date and the calendar range."""
    results: list[CheckResult] = []
    lower = pd.Timestamp(min_date)
    upper = pd.Timestamp(max_date) + pd.Timedelta(days=1)  # exclusive upper bound

    purchased = orders["order_purchase_timestamp"]
    out_of_range = purchased.notna() & ((purchased < lower) | (purchased >= upper))
    results.append(CheckResult("orders", "purchase_date_out_of_range", "error",
                               int(out_of_range.sum()), "dropped",
                               f"calendar {min_date}..{max_date}"))
    out = orders[~out_of_range].copy()

    for col in ORDER_MILESTONES:
        value = out[col]
        before_purchase = value.notna() & (value < out["order_purchase_timestamp"])
        outside_calendar = value.notna() & ((value < lower) | (value >= upper))
        bad = before_purchase | outside_calendar
        results.append(CheckResult(
            "orders", f"incoherent_{col}", "warning", int(bad.sum()), "nullified",
            f"before_purchase={int(before_purchase.sum())}, "
            f"outside_calendar={int(outside_calendar.sum())}",
        ))
        out.loc[bad, col] = pd.NaT

    delivered_without_date = (out["order_status"] == "delivered") & out[
        "order_delivered_customer_date"
    ].isna()
    results.append(CheckResult("orders", "delivered_without_delivery_date", "info",
                               int(delivered_without_date.sum()), "flagged"))
    return out, results


def check_orphans(
    df: pd.DataFrame, table: str, valid_order_ids: set[str]
) -> tuple[pd.DataFrame, CheckResult]:
    """Drop child rows whose order was rejected or never existed."""
    orphan_mask = ~df["order_id"].isin(valid_order_ids)
    result = CheckResult(table, "orphan_order_reference", "warning", int(orphan_mask.sum()),
                         "dropped")
    return df[~orphan_mask], result


def check_missing_reference(
    df: pd.DataFrame, table: str, column: str, valid_ids: set[str]
) -> CheckResult:
    """Report (without dropping) references to an unknown customer/product/seller."""
    missing = int((~df[column].isin(valid_ids)).sum())
    return CheckResult(table, f"unknown_{column}", "warning", missing, "flagged",
                       "row kept, dimension key will be NULL")


# --- orchestration -------------------------------------------------------------


def run_quality_checks(frames: Frames, min_date: date, max_date: date) -> QualityReport:
    """Run all checks on a cleaned batch and return the filtered frames with results."""
    out = dict(frames)
    results: list[CheckResult] = []

    for table, key in PRIMARY_KEYS.items():
        df, res = check_required(out[table], table, REQUIRED_COLUMNS[table])
        results.append(res)
        df, res = check_duplicates(df, table, key)
        results.append(res)
        if table in NON_NEGATIVE_COLUMNS:
            df, res = check_non_negative(df, table, NON_NEGATIVE_COLUMNS[table])
            results.append(res)
        out[table] = df

    out["reviews"], res = check_range(out["reviews"], "reviews", "review_score", 1, 5)
    results.append(res)

    out["orders"], date_results = check_order_dates(out["orders"], min_date, max_date)
    results.extend(date_results)

    valid_orders = set(out["orders"]["order_id"])
    for table in CHILD_TABLES:
        out[table], res = check_orphans(out[table], table, valid_orders)
        results.append(res)

    results.append(check_missing_reference(out["orders"], "orders", "customer_id",
                                           set(out["customers"]["customer_id"])))
    results.append(check_missing_reference(out["order_items"], "order_items", "product_id",
                                           set(out["products"]["product_id"])))
    results.append(check_missing_reference(out["order_items"], "order_items", "seller_id",
                                           set(out["sellers"]["seller_id"])))

    report = QualityReport(frames=out, results=results)
    for issue in report.issues:
        log = logger.warning if issue.severity != "info" else logger.info
        log("DQ %-12s %-40s %6d rows %-9s %s", issue.table_name, issue.check_name,
            issue.failed_rows, issue.action, issue.details)
    logger.info("Quality checks: %d checks, %d with issues, %d rows rejected",
                len(results), len(report.issues), report.rows_rejected)
    return report
