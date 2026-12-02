-- Drops every pipeline table (used by `olist-pipeline init-db --reset`).
-- Order matters: children before parents because of foreign keys.

DROP TABLE IF EXISTS dq_results;
DROP TABLE IF EXISTS etl_log;

DROP TABLE IF EXISTS fact_orders;
DROP TABLE IF EXISTS dim_customer;
DROP TABLE IF EXISTS dim_product;
DROP TABLE IF EXISTS dim_seller;
DROP TABLE IF EXISTS dim_date;

DROP TABLE IF EXISTS stg_orders;
DROP TABLE IF EXISTS stg_order_items;
DROP TABLE IF EXISTS stg_customers;
DROP TABLE IF EXISTS stg_products;
DROP TABLE IF EXISTS stg_sellers;
DROP TABLE IF EXISTS stg_payments;
DROP TABLE IF EXISTS stg_reviews;
