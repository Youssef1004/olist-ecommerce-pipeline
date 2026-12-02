-- dim_product: one row per product_id, SCD type 1.

INSERT INTO dim_product (
    product_id, category_name, category_name_english, name_length, description_length,
    photos_qty, weight_g, length_cm, height_cm, width_cm, updated_at
)
SELECT product_id,
       product_category_name,
       product_category_name_english,
       product_name_length,
       product_description_length,
       product_photos_qty,
       product_weight_g,
       product_length_cm,
       product_height_cm,
       product_width_cm,
       CURRENT_TIMESTAMP
FROM stg_products
WHERE true
ON CONFLICT (product_id) DO UPDATE SET
    category_name         = excluded.category_name,
    category_name_english = excluded.category_name_english,
    name_length           = excluded.name_length,
    description_length    = excluded.description_length,
    photos_qty            = excluded.photos_qty,
    weight_g              = excluded.weight_g,
    length_cm             = excluded.length_cm,
    height_cm             = excluded.height_cm,
    width_cm              = excluded.width_cm,
    updated_at            = excluded.updated_at;
