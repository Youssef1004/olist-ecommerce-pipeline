# Olist E-Commerce Data Pipeline

[![pipeline](https://github.com/Youssef1004/olist-ecommerce-pipeline/actions/workflows/pipeline.yml/badge.svg?branch=main)](https://github.com/Youssef1004/olist-ecommerce-pipeline/actions/workflows/pipeline.yml)

**Automated Python + SQL ETL pipeline that turns ~100k raw Brazilian e-commerce orders into a
clean, tested, Power BI-ready star schema — with data quality checks, incremental daily loads
and full run auditing.**

`Python 3.11+` · `pandas` · `SQLAlchemy` · `PostgreSQL` / `SQLite` · `pytest` · `GitHub Actions`

---

## Business context

[Olist](https://olist.com/) is a Brazilian marketplace connecting small merchants to large online
sales channels. Its public dataset contains real, anonymised orders placed between 2016 and
2018, spread across 8 relational CSV files: orders, items, payments, reviews, customers,
products, sellers and category translations.

The raw files are not analysis-ready:

- each order gets a new `customer_id`, so repeat customers are invisible without remapping;
- payments are stored per order while revenue is per item;
- dates are sometimes incoherent (for example, a delivery recorded before the purchase);
- there are duplicates, missing values, untranslated categories, and ZIP codes that lost their leading zeros.

This pipeline fixes all of that automatically and loads a **star schema**. Analysts can then answer
questions like *"Which categories drive revenue?"*, *"How late are deliveries by state?"* or
*"Do late deliveries hurt review scores?"* directly in Power BI.

## Key features

| Feature | Details |
|---|---|
| **Layered architecture** | CSV → cleaning & validation (Python) → staging tables → star schema (SQL) |
| **Star schema** | `fact_orders` at order-item grain plus `dim_customer`, `dim_product`, `dim_seller`, `dim_date` |
| **Data quality checks** | Duplicates, nulls, negative amounts, out-of-range values, incoherent dates, orphan rows, all stored per run in `dq_results` |
| **Incremental loading** | Orders are processed in time batches (one month by default) after a watermark, which simulates a daily production job |
| **Idempotent & transactional** | Upserts everywhere, and each batch runs in a single transaction: a failure rolls back cleanly and is retried on the next run |
| **Run auditing** | `etl_log` records start/end time, status, rows extracted, rejected and loaded, and the error message for every run |
| **Portable SQL** | The same SQL runs on SQLite (zero-setup local runs) and PostgreSQL (CI / production) |
| **Tested** | 42 pytest tests (unit and integration), run against SQLite **and** PostgreSQL in CI |
| **Automated** | GitHub Actions (on push + daily cron) and a Windows Task Scheduler script |

## Power BI report

A five-page report built on the exported star schema (112,650 order items, Sept 2016 – Oct 2018).

**Overview:** revenue, orders, average basket, customers and review score, with the monthly revenue trend and the top categories.

![Overview](docs/images/01_overview.png)

**Delivery:** late-delivery rate and average delivery time, by customer state and by month, and how delays affect review scores.

![Delivery](docs/images/02_delivery.png)

**Customers and geography:** revenue by state, repeat-customer rate, and a state × category matrix.

![Customers and geography](docs/images/03_customers_geography.png)

**Sellers and products:** top sellers with their late-delivery rate, average price vs. review score per category, and the freight share of revenue.

![Sellers and products](docs/images/04_sellers_products.png)

**Pipeline and data quality:** rows loaded per batch, rejection rate, last successful run, and anomalies found by each quality check. It shows the figures come from an audited pipeline.

![Pipeline and data quality](docs/images/05_pipeline_data_quality.png)

## Architecture

```mermaid
flowchart LR
    subgraph Source
        CSV[("Olist CSV files<br/>data/raw/")]
    end

    subgraph Python["Python (src/olist_pipeline)"]
        E[extract.py<br/>read + slice batch]
        C[clean.py<br/>types, standardise, derive KPIs]
        Q{quality.py<br/>DQ checks}
        L[load.py<br/>write staging]
    end

    subgraph DB["Database (SQLite or PostgreSQL)"]
        STG[(stg_* tables<br/>current batch)]
        T[[sql/transform/*.sql<br/>upserts]]
        STAR[(Star schema<br/>fact_orders + dim_*)]
        LOG[(etl_log<br/>dq_results)]
    end

    PBI[Power BI report]
    SCHED[GitHub Actions cron /<br/>Windows Task Scheduler]

    SCHED -->|olist-pipeline run| E
    CSV --> E --> C --> Q
    Q -->|valid rows| L --> STG --> T --> STAR
    Q -. rejected rows, check results .-> LOG
    E -. run status, row counts .-> LOG
    STAR --> PBI
    LOG --> PBI
```

**How a run works**

1. **Extract:** read the CSVs and select the next batch after the watermark (the last successful `batch_end` in `etl_log`). Pull its orders and every related item, payment, review, customer, product and seller.
2. **Clean:** cast types, trim text, restore ZIP leading zeros, fix source column typos and translate categories.
3. **Quality:** apply the rules described in [docs/data_quality.md](docs/data_quality.md). Rows are dropped, nullified or flagged, and every check is logged.
4. **Derive:** compute date keys, `delivery_days`, `delivery_delay_days` and `is_late_delivery`.
5. **Load & transform (one transaction):** replace the staging tables, then upsert the dimensions (SCD type 1) and the fact table.
6. **Audit:** write the run outcome to `etl_log` and the check results to `dq_results`. This happens even when the batch fails.

## Data model

```mermaid
erDiagram
    dim_customer ||--o{ fact_orders : "customer_key"
    dim_product  ||--o{ fact_orders : "product_key"
    dim_seller   ||--o{ fact_orders : "seller_key"
    dim_date     ||--o{ fact_orders : "purchase / delivered / estimated date keys"
    etl_log      ||--o{ dq_results  : "run_id"

    fact_orders {
        text order_id PK
        int order_item_id PK
        bigint customer_key FK
        bigint product_key FK
        bigint seller_key FK
        int purchase_date_key FK
        int delivered_date_key FK
        int estimated_delivery_date_key FK
        text order_status
        numeric price
        numeric freight_value
        numeric item_total
        numeric allocated_payment
        numeric review_score
        int delivery_days
        int delivery_delay_days
        smallint is_late_delivery
        text batch_key
    }
    dim_customer {
        bigint customer_key PK
        text customer_unique_id UK
        text zip_code_prefix
        text city
        text state
    }
    dim_product {
        bigint product_key PK
        text product_id UK
        text category_name
        text category_name_english
        int weight_g
    }
    dim_seller {
        bigint seller_key PK
        text seller_id UK
        text city
        text state
    }
    dim_date {
        int date_key PK
        date full_date
        int year
        int quarter
        int month
        text year_month
        text day_name
        smallint is_weekend
    }
    etl_log {
        bigint run_id PK
        text batch_key
        text status
        int rows_extracted
        int rows_rejected
        int rows_loaded
        text error_message
    }
    dq_results {
        bigint check_id PK
        bigint run_id FK
        text table_name
        text check_name
        text severity
        int failed_rows
        text action
    }
```

- **Grain:** one row per order item. Measures can be summed directly (revenue = `SUM(item_total)`).
- **`dim_customer`** is keyed on `customer_unique_id` (the real person), not on the per-order `customer_id`. This enables repeat-purchase and cohort analysis.
- **`allocated_payment`:** order-level payments are spread across items in proportion to `item_total`, so `SUM(allocated_payment)` per order equals the amount actually paid.
- **Unknown values** become explicit (`category_name_english = 'unknown'`). Missing dates stay `NULL`, which Power BI shows as *(Blank)*.

Column-level documentation is in [docs/data_model.md](docs/data_model.md).

## Project structure

```
.
├── src/olist_pipeline/
│   ├── cli.py            # command-line entry point (olist-pipeline ...)
│   ├── config.py         # settings from environment / .env
│   ├── extract.py        # read CSVs, build incremental batches
│   ├── clean.py          # typing, standardisation, derived KPIs
│   ├── quality.py        # data quality rules and report
│   ├── load.py           # staging load
│   ├── transform.py      # runs sql/transform/*.sql
│   ├── pipeline.py       # orchestration, transactions, watermark
│   ├── etl_log.py        # etl_log / dq_results bookkeeping
│   ├── dim_date.py       # calendar dimension
│   ├── export.py         # CSV export of the star schema
│   └── sample_data.py    # synthetic Olist-format data (CI, tests, demos)
├── sql/
│   ├── schema/           # DDL: staging, star schema, etl_log, dq_results
│   └── transform/        # dimension and fact upserts
├── tests/                # pytest: unit + integration (SQLite / PostgreSQL)
├── scripts/              # Windows Task Scheduler helpers
├── docs/                 # data model and data quality rules
├── .github/workflows/    # CI + scheduled pipeline run
├── docker-compose.yml    # optional local PostgreSQL
├── .env.example          # configuration template (no secrets committed)
└── requirements*.txt
```

## Getting started

### Prerequisites

- Python 3.11 or newer
- Optional: Docker Desktop, to run PostgreSQL locally (SQLite works out of the box)

### 1. Install

**Windows (PowerShell)**

```powershell
git clone <your-repo-url> olist-pipeline
cd olist-pipeline
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
pip install -e . --no-deps
Copy-Item .env.example .env
```

**macOS / Linux**

```bash
git clone <your-repo-url> olist-pipeline && cd olist-pipeline
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt && pip install -e . --no-deps
cp .env.example .env
```

### 2. Get the data

Download the [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)
from Kaggle and extract the CSV files into `data/raw/`. The geolocation file is not used.

No Kaggle account? Generate synthetic data with the same layout instead:

```bash
olist-pipeline generate-sample --orders 2000 --months 6
```

### 3. Run

```bash
olist-pipeline init-db          # create tables + calendar
olist-pipeline run              # load the next batch (one "daily" increment)
olist-pipeline run --all        # catch up on every pending batch
olist-pipeline status           # show the run history from etl_log
olist-pipeline export           # write the star schema to data/marts/*.csv
```

### Using PostgreSQL instead of SQLite

```bash
docker compose up -d            # credentials come from .env
# in .env:
# DATABASE_URL=postgresql+psycopg://olist:<password>@localhost:5432/olist
olist-pipeline init-db
olist-pipeline run --all
```

## CLI reference

| Command | Purpose |
|---|---|
| `init-db [--reset]` | Create all tables and populate `dim_date`. `--reset` drops everything first. |
| `run` | Process the next pending batch (default: 1). |
| `run --batches N` | Process the next *N* pending batches. |
| `run --all` | Process all pending batches. |
| `run --batch 2017-03` | Re-process a specific batch (idempotent). |
| `run --raw-dir PATH` | Read source files from another folder. |
| `status [--limit N]` | Show recent runs. |
| `generate-sample [--orders N --months M --seed S]` | Write synthetic Olist-format CSVs. |
| `export [--output DIR]` | Export dimensions, fact, `etl_log` and `dq_results` to CSV. |

The CLI exits with code `0` on success and `1` on failure, so schedulers can detect failed runs.

### Configuration (`.env`)

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `sqlite:///data/olist.db` | Any SQLAlchemy URL (SQLite or PostgreSQL). |
| `RAW_DATA_DIR` | `data/raw` | Folder containing the Olist CSVs. |
| `BATCH_FREQ` | `M` | Batch size: `M` (month), `W` (week) or `D` (day). |
| `DATE_DIM_START` / `DATE_DIM_END` | `2016-01-01` / `2019-12-31` | Calendar range. Dates outside it are treated as incoherent. |
| `LOG_LEVEL` / `LOG_DIR` | `INFO` / `logs` | Console + rotating file logging (`logs/pipeline.log`). |

## Automation

- **GitHub Actions** ([.github/workflows/pipeline.yml](.github/workflows/pipeline.yml)) runs on every push, every pull request, every day at 06:00 UTC, and on demand.
  1. Ruff, mypy and pytest on SQLite.
  2. pytest again on a **PostgreSQL 16** service container. Then a full pipeline run: a daily increment, a catch-up, and an idempotent re-run.
  3. The run history goes to the job summary. The exported star schema and logs are uploaded as artifacts.

  Kaggle data cannot be redistributed, so CI uses the synthetic generator. In production, `DATABASE_URL` and `RAW_DATA_DIR` would point to a hosted database and a landing zone.
- **Windows Task Scheduler:** `scripts\run_daily.ps1` runs one increment and returns the pipeline's exit code. `scripts\register_task.ps1 -At 07:00` registers it as a daily task (use `-WhatIf` to preview).

## Connecting Power BI

| Database | How to connect |
|---|---|
| PostgreSQL | *Get Data → PostgreSQL database* → `localhost` / `olist`, then select the `dim_*`, `fact_orders`, `etl_log` and `dq_results` tables. |
| SQLite | Either install the SQLite ODBC driver and use *Get Data → ODBC*, or run `olist-pipeline export` and load the CSV files in `data/marts/`. |

Create relationships from `fact_orders` to each dimension (many-to-one, single direction). Mark
`dim_date` as the date table. Then make `purchase_date_key` the active date relationship, and
`delivered_date_key` / `estimated_delivery_date_key` inactive ones (use them with `USERELATIONSHIP`).

## Testing

```bash
pytest                                   # SQLite
TEST_DATABASE_URL=postgresql+psycopg://user:pwd@localhost:5432/olist_test pytest   # PostgreSQL
ruff check src tests && mypy
```

The suite covers:

- **Cleaning:** typing, ZIP codes, category translation, delivery KPIs.
- **Every quality rule.**
- **Batch slicing.**
- **End-to-end runs:** watermark, idempotent re-runs, referential integrity of the star schema, payment allocation, and rollback plus retry after a simulated failure.

## Design decisions

- **Quality rules run in Python, set-based transforms run in SQL.** Python is better for row-level validation and reporting. SQL is better for joins and upserts, and it stays readable for analysts.
- **Staging holds one batch at a time.** It stays small, and you can always inspect what the last run loaded.
- **Bad dates are nullified, not dropped.** An order delivered "before it was purchased" still generated revenue, so only the date is discarded. The order stays and the issue is logged.
- **SCD type 1 dimensions.** The latest customer and seller attributes win, which is enough for this analysis. Type 2 history would be the next step.
- **SQLite + PostgreSQL** from the same SQL. Dialect differences are limited to one token (`__IDENTITY_PK__`), and date keys are computed in Python.

## Roadmap

- Geolocation dimension from `olist_geolocation_dataset.csv`
- SCD type 2 for customer location changes
- Orchestration with Airflow / Prefect, and dbt for the SQL layer

## Data license

The Olist dataset is published on Kaggle under the
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) license. Raw data is not
committed to this repository.
