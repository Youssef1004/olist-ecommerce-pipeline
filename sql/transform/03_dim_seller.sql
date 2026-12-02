-- dim_seller: one row per seller_id, SCD type 1.

INSERT INTO dim_seller (seller_id, zip_code_prefix, city, state, updated_at)
SELECT seller_id, seller_zip_code_prefix, seller_city, seller_state, CURRENT_TIMESTAMP
FROM stg_sellers
WHERE true
ON CONFLICT (seller_id) DO UPDATE SET
    zip_code_prefix = excluded.zip_code_prefix,
    city            = excluded.city,
    state           = excluded.state,
    updated_at      = excluded.updated_at;
