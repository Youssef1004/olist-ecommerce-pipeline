-- dim_customer: one row per customer_unique_id, SCD type 1.
-- A person can appear under several customer_id values in a batch (one per order);
-- the attributes of their most recent order win.
-- `WHERE true` is required by SQLite to parse INSERT ... SELECT ... ON CONFLICT.

INSERT INTO dim_customer (customer_unique_id, zip_code_prefix, city, state, updated_at)
SELECT customer_unique_id, customer_zip_code_prefix, customer_city, customer_state,
       CURRENT_TIMESTAMP
FROM (
    SELECT c.customer_unique_id,
           c.customer_zip_code_prefix,
           c.customer_city,
           c.customer_state,
           ROW_NUMBER() OVER (
               PARTITION BY c.customer_unique_id
               ORDER BY o.order_purchase_timestamp DESC NULLS LAST, c.customer_id
           ) AS rn
    FROM stg_customers AS c
    LEFT JOIN stg_orders AS o ON o.customer_id = c.customer_id
) AS latest
WHERE rn = 1
ON CONFLICT (customer_unique_id) DO UPDATE SET
    zip_code_prefix = excluded.zip_code_prefix,
    city            = excluded.city,
    state           = excluded.state,
    updated_at      = excluded.updated_at;
