-- =============================================================================
-- Star schema (presentation layer consumed by Power BI)
-- -----------------------------------------------------------------------------
-- Grain of fact_orders: one row per order item (order_id, order_item_id).
-- Dimensions use integer surrogate keys and are maintained as SCD type 1
-- (latest attributes win) through upserts on their natural key.
-- __IDENTITY_PK__ is replaced at runtime by the dialect-specific
-- auto-increment primary key definition (see db.py).
-- =============================================================================

CREATE TABLE IF NOT EXISTS dim_date (
    date_key        INTEGER     NOT NULL PRIMARY KEY,   -- YYYYMMDD
    full_date       DATE        NOT NULL UNIQUE,
    year            SMALLINT    NOT NULL,
    quarter         SMALLINT    NOT NULL,
    month           SMALLINT    NOT NULL,
    month_name      TEXT        NOT NULL,
    year_month      TEXT        NOT NULL,               -- e.g. 2017-03
    day_of_month    SMALLINT    NOT NULL,
    day_of_week     SMALLINT    NOT NULL,               -- 1 = Monday ... 7 = Sunday
    day_name        TEXT        NOT NULL,
    week_of_year    SMALLINT    NOT NULL,               -- ISO week
    is_weekend      SMALLINT    NOT NULL                -- 0 / 1
);

-- One row per real customer (customer_unique_id). Olist's customer_id is
-- generated per order, so it is resolved to customer_unique_id during load.
CREATE TABLE IF NOT EXISTS dim_customer (
    customer_key        __IDENTITY_PK__,
    customer_unique_id  TEXT        NOT NULL UNIQUE,
    zip_code_prefix     TEXT,
    city                TEXT,
    state               TEXT,
    updated_at          TIMESTAMP   NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS dim_product (
    product_key             __IDENTITY_PK__,
    product_id              TEXT        NOT NULL UNIQUE,
    category_name           TEXT        NOT NULL,       -- Portuguese, 'sem_categoria' if unknown
    category_name_english   TEXT        NOT NULL,       -- 'unknown' if not translated
    name_length             INTEGER,
    description_length      INTEGER,
    photos_qty              INTEGER,
    weight_g                INTEGER,
    length_cm               INTEGER,
    height_cm               INTEGER,
    width_cm                INTEGER,
    updated_at              TIMESTAMP   NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS dim_seller (
    seller_key      __IDENTITY_PK__,
    seller_id       TEXT        NOT NULL UNIQUE,
    zip_code_prefix TEXT,
    city            TEXT,
    state           TEXT,
    updated_at      TIMESTAMP   NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS fact_orders (
    order_id                    TEXT            NOT NULL,   -- degenerate dimension
    order_item_id               INTEGER         NOT NULL,
    customer_key                BIGINT          REFERENCES dim_customer (customer_key),
    product_key                 BIGINT          REFERENCES dim_product (product_key),
    seller_key                  BIGINT          REFERENCES dim_seller (seller_key),
    purchase_date_key           INTEGER         NOT NULL REFERENCES dim_date (date_key),
    delivered_date_key          INTEGER         REFERENCES dim_date (date_key),
    estimated_delivery_date_key INTEGER         REFERENCES dim_date (date_key),
    order_status                TEXT            NOT NULL,
    purchase_timestamp          TIMESTAMP       NOT NULL,
    price                       NUMERIC(12, 2)  NOT NULL,
    freight_value               NUMERIC(12, 2)  NOT NULL,
    item_total                  NUMERIC(12, 2)  NOT NULL,   -- price + freight_value
    allocated_payment           NUMERIC(12, 2),             -- order payments split pro rata on item_total
    review_score                NUMERIC(3, 2),              -- average review score of the order
    delivery_days               INTEGER,                    -- purchase -> customer delivery
    delivery_delay_days         INTEGER,                    -- delivery - estimate (> 0 = late)
    is_late_delivery            SMALLINT,                   -- 0 / 1, NULL if not delivered
    batch_key                   TEXT            NOT NULL,   -- incremental batch that loaded the row
    loaded_at                   TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (order_id, order_item_id)
);

CREATE INDEX IF NOT EXISTS ix_fact_orders_customer ON fact_orders (customer_key);
CREATE INDEX IF NOT EXISTS ix_fact_orders_product  ON fact_orders (product_key);
CREATE INDEX IF NOT EXISTS ix_fact_orders_seller   ON fact_orders (seller_key);
CREATE INDEX IF NOT EXISTS ix_fact_orders_purchase ON fact_orders (purchase_date_key);
