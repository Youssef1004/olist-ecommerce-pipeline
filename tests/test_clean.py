"""Unit tests for typing, standardisation and derived columns."""

from __future__ import annotations

import pandas as pd
import pytest

from olist_pipeline.clean import (
    UNKNOWN_CATEGORY_EN,
    UNKNOWN_CATEGORY_PT,
    city_name,
    clean_orders,
    clean_products,
    date_key,
    enrich_orders,
    strip_text,
    to_int,
    to_money,
    zip_prefix,
)


def test_to_int_accepts_integral_values_and_rejects_others() -> None:
    result = to_int(pd.Series(["3", "4.0", "3.5", "abc", None]))
    assert result.tolist()[:2] == [3, 4]
    assert result.isna().tolist() == [False, False, True, True, True]
    assert str(result.dtype) == "Int64"


def test_to_money_rounds_to_cents_and_coerces_invalid() -> None:
    result = to_money(pd.Series(["10.555", "7", "n/a"]))
    assert result.iloc[0] == pytest.approx(10.56, abs=0.006)
    assert result.iloc[1] == 7.0
    assert pd.isna(result.iloc[2])


def test_strip_text_turns_blank_into_null() -> None:
    result = strip_text(pd.Series(["  a ", "   ", None]))
    assert result.iloc[0] == "a"
    assert result.iloc[1:].isna().all()


def test_zip_prefix_restores_leading_zeros() -> None:
    assert zip_prefix(pd.Series(["1310", "01310", "30130"])).tolist() == [
        "01310", "01310", "30130"]


def test_city_name_normalises_case() -> None:
    assert city_name(pd.Series(["SAO PAULO ", "rio de janeiro"])).tolist() == [
        "Sao Paulo", "Rio De Janeiro"]


def test_date_key_is_yyyymmdd_and_nullable() -> None:
    keys = date_key(pd.to_datetime(pd.Series(["2017-03-09 14:00:00", None])))
    assert keys.iloc[0] == 20170309
    assert pd.isna(keys.iloc[1])


def test_clean_orders_parses_dates_and_lowercases_status() -> None:
    raw = pd.DataFrame({
        "order_id": [" o1 "], "customer_id": ["c1"], "order_status": ["Delivered"],
        "order_purchase_timestamp": ["2017-01-05 10:00:00"], "order_approved_at": ["bad"],
        "order_delivered_carrier_date": [None], "order_delivered_customer_date": [None],
        "order_estimated_delivery_date": ["2017-01-20 00:00:00"],
    })
    out = clean_orders(raw)
    assert out.loc[0, "order_id"] == "o1"
    assert out.loc[0, "order_status"] == "delivered"
    assert out.loc[0, "order_purchase_timestamp"] == pd.Timestamp("2017-01-05 10:00:00")
    assert pd.isna(out.loc[0, "order_approved_at"])


def test_clean_products_fixes_typos_and_translates_categories() -> None:
    raw = pd.DataFrame({
        "product_id": ["p1", "p2", "p3"],
        "product_category_name": ["beleza_saude", "pc_gamer", None],
        "product_name_lenght": ["40", "41", "42"],
        "product_description_lenght": ["100", None, "300"],
        "product_photos_qty": ["1", "2", "3"],
        "product_weight_g": ["500", "600", "700"],
        "product_length_cm": ["10", "11", "12"],
        "product_height_cm": ["5", "6", "7"],
        "product_width_cm": ["8", "9", "10"],
    })
    translation = pd.DataFrame({"product_category_name": ["beleza_saude"],
                                "product_category_name_english": ["health_beauty"]})
    out = clean_products(raw, translation)

    assert "product_name_length" in out.columns
    assert "product_name_lenght" not in out.columns
    assert out["product_category_name_english"].tolist() == [
        "health_beauty", UNKNOWN_CATEGORY_EN, UNKNOWN_CATEGORY_EN]
    assert out.loc[2, "product_category_name"] == UNKNOWN_CATEGORY_PT
    assert pd.isna(out.loc[1, "product_description_length"])


def test_enrich_orders_computes_delivery_kpis() -> None:
    orders = pd.DataFrame({
        "order_purchase_timestamp": pd.to_datetime(
            ["2017-01-01 10:00", "2017-01-01 10:00", "2017-01-01 10:00"]),
        "order_delivered_customer_date": pd.to_datetime(
            ["2017-01-08 09:00", "2017-01-25 18:00", None]),
        "order_estimated_delivery_date": pd.to_datetime(
            ["2017-01-20", "2017-01-20", "2017-01-20"]),
    })
    out = enrich_orders(orders, "2017-01")

    assert out["purchase_date_key"].tolist() == [20170101] * 3
    assert out["delivered_date_key"].iloc[0] == 20170108
    assert out["delivery_days"].tolist()[:2] == [6, 24]          # full days elapsed
    assert out["delivery_delay_days"].tolist()[:2] == [-12, 5]   # calendar days vs estimate
    assert out["is_late_delivery"].tolist()[:2] == [0, 1]
    assert out[["delivery_days", "delivery_delay_days", "is_late_delivery"]].iloc[2].isna().all()
    assert (out["batch_key"] == "2017-01").all()
