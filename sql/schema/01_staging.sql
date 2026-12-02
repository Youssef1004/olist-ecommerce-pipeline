-- =============================================================================
-- Staging layer
-- -----------------------------------------------------------------------------
-- Holds the *current batch only*: tables are emptied and reloaded on each run.
-- Data arrives here already cleaned and validated by Python (see clean.py and
-- quality.py). Primary keys act as a last safety net against duplicates.
-- Derived columns (date keys, delivery metrics) are computed in Python so that
-- the SQL below and in sql/transform/ stays portable between SQLite and
-- PostgreSQL.
-- =============================================================================

CREATE TABLE IF NOT EXISTS stg_orders (
    order_id                        TEXT        NOT NULL PRIMARY KEY,
    customer_id                     TEXT        NOT NULL,
    order_status                    TEXT        NOT NULL,
    order_purchase_timestamp        TIMESTAMP   NOT NULL,
    order_approved_at               TIMESTAMP,
    order_delivered_carrier_date    TIMESTAMP,
    order_delivered_customer_date   TIMESTAMP,
    order_estimated_delivery_date   TIMESTAMP,
    -- derived in Python
    purchase_date_key               INTEGER     NOT NULL,
    delivered_date_key              INTEGER,
    estimated_delivery_date_key     INTEGER,
    delivery_days                   INTEGER,
    delivery_delay_days             INTEGER,
    is_late_delivery                SMALLINT,
    batch_key                       TEXT        NOT NULL
);

CREATE TABLE IF NOT EXISTS stg_order_items (
    order_id            TEXT            NOT NULL,
    order_item_id       INTEGER         NOT NULL,
    product_id          TEXT            NOT NULL,
    seller_id           TEXT            NOT NULL,
    shipping_limit_date TIMESTAMP,
    price               NUMERIC(12, 2)  NOT NULL,
    freight_value       NUMERIC(12, 2)  NOT NULL,
    PRIMARY KEY (order_id, order_item_id)
);

CREATE TABLE IF NOT EXISTS stg_customers (
    customer_id                 TEXT NOT NULL PRIMARY KEY,
    customer_unique_id          TEXT NOT NULL,
    customer_zip_code_prefix    TEXT,
    customer_city               TEXT,
    customer_state              TEXT
);

CREATE TABLE IF NOT EXISTS stg_products (
    product_id                      TEXT NOT NULL PRIMARY KEY,
    product_category_name           TEXT,
    product_category_name_english   TEXT,
    product_name_length             INTEGER,
    product_description_length      INTEGER,
    product_photos_qty              INTEGER,
    product_weight_g                INTEGER,
    product_length_cm               INTEGER,
    product_height_cm               INTEGER,
    product_width_cm                INTEGER
);

CREATE TABLE IF NOT EXISTS stg_sellers (
    seller_id               TEXT NOT NULL PRIMARY KEY,
    seller_zip_code_prefix  TEXT,
    seller_city             TEXT,
    seller_state            TEXT
);

CREATE TABLE IF NOT EXISTS stg_payments (
    order_id                TEXT            NOT NULL,
    payment_sequential      INTEGER         NOT NULL,
    payment_type            TEXT,
    payment_installments    INTEGER,
    payment_value           NUMERIC(12, 2)  NOT NULL,
    PRIMARY KEY (order_id, payment_sequential)
);

CREATE TABLE IF NOT EXISTS stg_reviews (
    review_id               TEXT        NOT NULL,
    order_id                TEXT        NOT NULL,
    review_score            SMALLINT    NOT NULL,
    review_creation_date    TIMESTAMP,
    review_answer_timestamp TIMESTAMP,
    PRIMARY KEY (review_id, order_id)
);
