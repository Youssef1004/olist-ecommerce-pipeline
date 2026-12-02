# Data model

The database has three layers. All DDL lives in [`sql/schema/`](../sql/schema).

| Layer | Tables | Lifecycle |
|---|---|---|
| Staging | `stg_orders`, `stg_order_items`, `stg_customers`, `stg_products`, `stg_sellers`, `stg_payments`, `stg_reviews` | Emptied and reloaded with the current batch on every run |
| Presentation (star schema) | `fact_orders`, `dim_customer`, `dim_product`, `dim_seller`, `dim_date` | Incrementally upserted; consumed by Power BI |
| Operations | `etl_log`, `dq_results` | Append-only run history and data quality results |

## Source to target mapping

| Source file | Staging table | Feeds |
|---|---|---|
| `olist_orders_dataset.csv` | `stg_orders` | `fact_orders` (status, dates, delivery KPIs) |
| `olist_order_items_dataset.csv` | `stg_order_items` | `fact_orders` (grain, price, freight) |
| `olist_order_payments_dataset.csv` | `stg_payments` | `fact_orders.allocated_payment` |
| `olist_order_reviews_dataset.csv` | `stg_reviews` | `fact_orders.review_score` |
| `olist_customers_dataset.csv` | `stg_customers` | `dim_customer` |
| `olist_products_dataset.csv` + `product_category_name_translation.csv` | `stg_products` | `dim_product` |
| `olist_sellers_dataset.csv` | `stg_sellers` | `dim_seller` |
| *(generated)* | — | `dim_date` |

## fact_orders

**Grain:** one row per order item (`order_id`, `order_item_id`). An order with three items has
three rows. Order-level attributes (status, dates, review score) repeat on each item row, so
count orders with `DISTINCTCOUNT(order_id)`.

| Column | Type | Description |
|---|---|---|
| `order_id` | text | Order identifier (degenerate dimension). PK part 1. |
| `order_item_id` | int | Item sequence within the order (1..n). PK part 2. |
| `customer_key` | bigint | FK → `dim_customer`. |
| `product_key` | bigint | FK → `dim_product`. |
| `seller_key` | bigint | FK → `dim_seller`. |
| `purchase_date_key` | int | FK → `dim_date`. Purchase day, YYYYMMDD. Always set. |
| `delivered_date_key` | int | FK → `dim_date`. Customer delivery day. NULL if not delivered or if the date was incoherent. |
| `estimated_delivery_date_key` | int | FK → `dim_date`. Promised delivery day. |
| `order_status` | text | `delivered`, `shipped`, `canceled`, `invoiced`, `processing`, ... |
| `purchase_timestamp` | timestamp | Exact purchase time (hour-of-day analysis). |
| `price` | numeric(12,2) | Item price in BRL. |
| `freight_value` | numeric(12,2) | Shipping cost for the item in BRL. |
| `item_total` | numeric(12,2) | `price + freight_value`. |
| `allocated_payment` | numeric(12,2) | Order payments × (`item_total` / order total). Sums to the amount paid per order. |
| `review_score` | numeric(3,2) | Average review score (1–5) for the order. NULL if not reviewed. |
| `delivery_days` | int | Whole days from purchase to customer delivery. |
| `delivery_delay_days` | int | Calendar days between estimate and actual delivery. Positive = late. |
| `is_late_delivery` | smallint | 1 = late, 0 = on time, NULL = not delivered. |
| `batch_key` | text | Incremental batch that last loaded the row (e.g. `2017-03`). |
| `loaded_at` | timestamp | Last load time (UTC). |

## dim_customer

One row per **real customer**. In Olist, `customer_id` is regenerated for every order, while
`customer_unique_id` identifies the person. The pipeline maps each order's `customer_id` to
its `customer_unique_id` when loading the fact table.

| Column | Type | Description |
|---|---|---|
| `customer_key` | bigint | Surrogate key. |
| `customer_unique_id` | text | Natural key (unique). |
| `zip_code_prefix` | text | 5-digit ZIP prefix (leading zeros restored). |
| `city` | text | Title-cased city. |
| `state` | text | 2-letter state code (SP, RJ, ...). |
| `updated_at` | timestamp | Last time the row was upserted. |

SCD type 1: when a customer orders again from a new address, the latest address wins.

## dim_product

| Column | Type | Description |
|---|---|---|
| `product_key` | bigint | Surrogate key. |
| `product_id` | text | Natural key (unique). |
| `category_name` | text | Portuguese category. `sem_categoria` when missing. |
| `category_name_english` | text | English translation. `unknown` when missing or untranslated. |
| `name_length`, `description_length`, `photos_qty` | int | Listing attributes. The source columns are misspelled (`lenght`) and renamed here. |
| `weight_g`, `length_cm`, `height_cm`, `width_cm` | int | Package dimensions. |

## dim_seller

| Column | Type | Description |
|---|---|---|
| `seller_key` | bigint | Surrogate key. |
| `seller_id` | text | Natural key (unique). |
| `zip_code_prefix`, `city`, `state` | text | Seller location (same normalisation as customers). |

## dim_date

Generated in Python for the `DATE_DIM_START`–`DATE_DIM_END` range.

| Column | Example | Notes |
|---|---|---|
| `date_key` | `20170309` | PK, YYYYMMDD |
| `full_date` | `2017-03-09` | Mark as date column in Power BI |
| `year`, `quarter`, `month` | `2017`, `1`, `3` | |
| `month_name`, `year_month` | `March`, `2017-03` | |
| `day_of_month`, `day_of_week`, `day_name` | `9`, `4`, `Thursday` | `day_of_week`: 1 = Monday |
| `week_of_year` | `10` | ISO week |
| `is_weekend` | `0` | 0 / 1 |

## etl_log

| Column | Description |
|---|---|
| `run_id` | Surrogate key, one per batch run. |
| `batch_key`, `batch_start`, `batch_end` | The purchase-date window processed. |
| `started_at`, `finished_at` | UTC timestamps. |
| `status` | `running`, `success` or `failed`. |
| `rows_extracted` | Source rows read for the batch (all tables). |
| `rows_rejected` | Rows dropped by quality checks. |
| `rows_loaded` | Fact rows for this batch after the upsert. |
| `error_message` | Exception type and message when the run failed. |

**Watermark:** `MAX(batch_end) WHERE status = 'success'`. A failed batch leaves the watermark
unchanged, so the next run retries it.

## dq_results

One row per check per run, **including checks that passed** (`failed_rows = 0`). This lets you
chart data quality over time. Each row has `table_name`, `check_name`, `severity`
(`info` / `warning` / `error`), `failed_rows`, `action` (`dropped` / `nullified` / `flagged`) and
`details`. The rules are listed in [data_quality.md](data_quality.md).
