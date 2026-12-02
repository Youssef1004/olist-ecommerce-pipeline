# Data quality rules

The checks run in [`src/olist_pipeline/quality.py`](../src/olist_pipeline/quality.py) on every
batch, after type casting and before anything is written to the database. A value that cannot
be parsed, such as `"not a date"` or `"abc"` in a price, becomes NULL during cleaning. It is then
caught by the required-column rule.

## Rules

| # | Check (`check_name`) | Tables | Severity | Action | Rationale |
|---|---|---|---|---|---|
| 1 | `null_required_column` | all | error | dropped | A row without its key, its customer or its price cannot be analysed. |
| 2 | `duplicate_primary_key` | all | warning | dropped (first occurrence kept) | Exact re-exports are common in source extracts. |
| 3 | `negative_amount` | order_items, payments | error | dropped | Prices, freight and payments cannot be negative. |
| 4 | `review_score_out_of_range` | reviews | error | dropped | Scores must be between 1 and 5. |
| 5 | `purchase_date_out_of_range` | orders | error | dropped | The purchase date drives the batch and the main date relationship. |
| 6 | `incoherent_<milestone>` | orders | warning | nullified | A milestone date (approval, carrier, delivery, estimate) before the purchase or outside the calendar is set to NULL. The order and its revenue are kept. |
| 7 | `delivered_without_delivery_date` | orders | info | flagged | Status says delivered but no valid date is available. Reported only. |
| 8 | `orphan_order_reference` | order_items, payments, reviews | warning | dropped | Child rows of an order that was rejected. |
| 9 | `unknown_customer_id` / `unknown_product_id` / `unknown_seller_id` | orders, order_items | warning | flagged | The row is kept and its dimension key is NULL, so revenue is never silently lost. |

Checks run in this order: required columns, then duplicates, then amounts, for each table. Then
come review scores, order dates, orphans, and finally references.

## Where the results go

- **`dq_results`:** one row per check per run, including the checks that passed.
- **`etl_log.rows_rejected`:** the total number of rows dropped in the run.
- **Logs:** every check that finds something is logged as a `WARNING` (or `INFO` for flags).

## Sample data defects

`olist-pipeline generate-sample` deliberately injects one of each defect below. The test
`test_full_run_catches_every_injected_anomaly` asserts that each one is caught.

| Defect | Expected check |
|---|---|
| Duplicate order row | `duplicate_primary_key` (orders) |
| Order with empty `customer_id` | `null_required_column` (orders), then `orphan_order_reference` for its children |
| Delivery date in 2010 (before purchase) | `incoherent_order_delivered_customer_date` |
| Purchase timestamp `"not a date"` | Excluded from every batch (logged by the extractor) |
| Duplicate item and payment rows | `duplicate_primary_key` |
| Negative item price | `negative_amount` |
| Review score of 7 | `review_score_out_of_range` |

## Known characteristics of the real Olist dataset

On the Kaggle data, expect these results:

- some orders with a carrier date earlier than the approval date (not checked: this is not an error relative to the purchase);
- a few delivered orders without a delivery date (rule 7);
- about 600 products without a category, mapped to `sem_categoria` / `unknown`;
- reviews sharing a `review_id` across orders, which is legitimate (the key is `review_id` + `order_id`).
