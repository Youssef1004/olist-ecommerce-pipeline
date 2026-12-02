"""Synthetic sample data in the exact Olist CSV layout.

Used by CI, tests and anyone who wants to try the pipeline without the Kaggle
download. Generation is deterministic (seeded) and injects a handful of known
anomalies so the data quality checks have something to catch.
"""

from __future__ import annotations

import logging
import random
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

from olist_pipeline.extract import SOURCE_FILES

logger = logging.getLogger(__name__)

TS_FORMAT = "%Y-%m-%d %H:%M:%S"

CATEGORIES = {
    "beleza_saude": "health_beauty",
    "informatica_acessorios": "computers_accessories",
    "moveis_decoracao": "furniture_decor",
    "esporte_lazer": "sports_leisure",
    "cama_mesa_banho": "bed_bath_table",
    "utilidades_domesticas": "housewares",
    "relogios_presentes": "watches_gifts",
    "telefonia": "telephony",
}
UNTRANSLATED_CATEGORY = "pc_gamer"  # exists in Olist without an English translation
CITIES = [
    ("sao paulo", "SP", "01310"), ("rio de janeiro", "RJ", "20040"),
    ("belo horizonte", "MG", "30130"), ("curitiba", "PR", "80010"),
    ("porto alegre", "RS", "90010"), ("salvador", "BA", "40020"),
    ("brasilia", "DF", "70040"), ("campinas", "SP", "13010"),
]
STATUS_WEIGHTS = {"delivered": 90, "shipped": 4, "canceled": 3, "invoiced": 2, "processing": 1}
PAYMENT_TYPES = {"credit_card": 74, "boleto": 19, "voucher": 4, "debit_card": 3}


def _hex_id(rng: random.Random) -> str:
    return f"{rng.getrandbits(128):032x}"


def _fmt(ts: datetime | None) -> str:
    return ts.strftime(TS_FORMAT) if ts else ""


def generate_sample_data(
    output_dir: Path,
    n_orders: int = 600,
    start: datetime = datetime(2017, 1, 1),
    months: int = 4,
    seed: int = 42,
    inject_anomalies: bool = True,
) -> dict[str, int]:
    """Write Olist-shaped CSV files to `output_dir`. Returns row counts per table."""
    rng = random.Random(seed)
    output_dir.mkdir(parents=True, exist_ok=True)
    span_seconds = int(((start + pd.DateOffset(months=months)) - start).total_seconds())

    # Reference data -----------------------------------------------------------
    sellers = []
    for _ in range(30):
        city, state, zip_ = rng.choice(CITIES)
        sellers.append({"seller_id": _hex_id(rng), "seller_zip_code_prefix": zip_,
                        "seller_city": city, "seller_state": state})

    categories = [*CATEGORIES, UNTRANSLATED_CATEGORY]
    products = []
    for i in range(80):
        products.append({
            "product_id": _hex_id(rng),
            # A few products without category, as in the real dataset.
            "product_category_name": "" if i % 27 == 0 else rng.choice(categories),
            "product_name_lenght": str(rng.randint(20, 60)),
            "product_description_lenght": str(rng.randint(100, 2000)),
            "product_photos_qty": str(rng.randint(1, 6)),
            "product_weight_g": str(rng.randint(100, 15000)),
            "product_length_cm": str(rng.randint(10, 80)),
            "product_height_cm": str(rng.randint(2, 60)),
            "product_width_cm": str(rng.randint(8, 60)),
        })

    # Repeat customers: fewer unique people than orders.
    people = []
    for _ in range(int(n_orders * 0.85)):
        city, state, zip_ = rng.choice(CITIES)
        # Drop the leading zero on some ZIPs, like a spreadsheet export would.
        people.append((_hex_id(rng), zip_.lstrip("0") if rng.random() < 0.3 else zip_,
                       city, state))

    # Transactions ---------------------------------------------------------------
    orders, items, payments, reviews, customers = [], [], [], [], []
    statuses, status_w = zip(*STATUS_WEIGHTS.items(), strict=True)
    pay_types, pay_w = zip(*PAYMENT_TYPES.items(), strict=True)

    for _ in range(n_orders):
        order_id, customer_id = _hex_id(rng), _hex_id(rng)
        unique_id, zip_, city, state = rng.choice(people)
        customers.append({"customer_id": customer_id, "customer_unique_id": unique_id,
                          "customer_zip_code_prefix": zip_, "customer_city": city,
                          "customer_state": state})

        status = rng.choices(statuses, status_w)[0]
        purchased = start + timedelta(seconds=rng.randint(0, span_seconds - 1))
        approved = purchased + timedelta(hours=rng.randint(0, 48))
        carrier = approved + timedelta(days=rng.randint(1, 4)) if status in (
            "delivered", "shipped") else None
        delivered = (carrier + timedelta(days=rng.randint(2, 20), hours=rng.randint(0, 23))
                     if status == "delivered" and carrier else None)
        estimated = (purchased + timedelta(days=rng.randint(10, 30))).replace(
            hour=0, minute=0, second=0)
        orders.append({
            "order_id": order_id, "customer_id": customer_id, "order_status": status,
            "order_purchase_timestamp": _fmt(purchased),
            "order_approved_at": _fmt(approved if status != "processing" else None),
            "order_delivered_carrier_date": _fmt(carrier),
            "order_delivered_customer_date": _fmt(delivered),
            "order_estimated_delivery_date": _fmt(estimated),
        })

        order_total = 0.0
        for item_no in range(1, rng.choice([1, 1, 1, 2, 3]) + 1):
            price = round(rng.uniform(10, 500), 2)
            freight = round(rng.uniform(5, 50), 2)
            order_total += price + freight
            items.append({
                "order_id": order_id, "order_item_id": str(item_no),
                "product_id": rng.choice(products)["product_id"],
                "seller_id": rng.choice(sellers)["seller_id"],
                "shipping_limit_date": _fmt(approved + timedelta(days=5)),
                "price": f"{price:.2f}", "freight_value": f"{freight:.2f}",
            })

        # One or two payments that add up to the order total.
        if rng.random() < 0.1:
            voucher = round(min(order_total * 0.3, 50), 2)
            splits = [("voucher", voucher), (rng.choices(pay_types, pay_w)[0],
                                             round(order_total - voucher, 2))]
        else:
            splits = [(rng.choices(pay_types, pay_w)[0], round(order_total, 2))]
        for seq, (ptype, value) in enumerate(splits, start=1):
            payments.append({
                "order_id": order_id, "payment_sequential": str(seq), "payment_type": ptype,
                "payment_installments": str(rng.randint(1, 10) if ptype == "credit_card" else 1),
                "payment_value": f"{value:.2f}",
            })

        if delivered and rng.random() < 0.95:
            created = delivered + timedelta(days=1)
            reviews.append({
                "review_id": _hex_id(rng), "order_id": order_id,
                "review_score": str(rng.choices([1, 2, 3, 4, 5], [10, 3, 8, 19, 60])[0]),
                "review_creation_date": _fmt(created.replace(hour=0, minute=0, second=0)),
                "review_answer_timestamp": _fmt(created + timedelta(days=rng.randint(0, 3))),
            })

    if inject_anomalies:
        _inject_anomalies(orders, items, payments, reviews)

    tables: dict[str, list[dict[str, str]]] = {
        "orders": orders, "order_items": items, "customers": customers,
        "products": products, "sellers": sellers, "payments": payments, "reviews": reviews,
        "category_translation": [
            {"product_category_name": pt, "product_category_name_english": en}
            for pt, en in CATEGORIES.items()
        ],
    }
    counts = {}
    for table, rows in tables.items():
        pd.DataFrame(rows).to_csv(output_dir / SOURCE_FILES[table], index=False)
        counts[table] = len(rows)
    logger.info("Sample data written to %s: %s", output_dir, counts)
    return counts


def _inject_anomalies(
    orders: list[dict[str, str]],
    items: list[dict[str, str]],
    payments: list[dict[str, str]],
    reviews: list[dict[str, str]],
) -> None:
    """Add a known set of defects (documented in docs/data_quality.md)."""
    orders.append(dict(orders[0]))                          # duplicate order row
    orders[1] = {**orders[1], "customer_id": ""}            # missing customer id
    delivered = [o for o in orders[2:] if o["order_delivered_customer_date"]]
    if delivered:                                           # delivered before purchase
        delivered[0]["order_delivered_customer_date"] = "2010-01-01 10:00:00"
    orders[3] = {**orders[3], "order_purchase_timestamp": "not a date"}
    items.append(dict(items[-1]))                           # duplicate item
    target = orders[10]["order_id"]                         # negative price on a valid order
    idx = next(i for i, item in enumerate(items) if item["order_id"] == target)
    items[idx] = {**items[idx], "price": "-15.00"}
    payments.append(dict(payments[-1]))                     # duplicate payment
    if reviews:
        reviews[0] = {**reviews[0], "review_score": "7"}    # invalid score
