-- fact_orders: one row per order item, upserted so a batch can be re-run safely
-- (e.g. an order whose status changed is updated, not duplicated).
--
-- Payments exist at order level; they are allocated to items pro rata of
-- item_total (price + freight) so that SUM(allocated_payment) per order equals
-- the amount actually paid. Reviews are averaged per order.
-- Dimension keys use LEFT JOINs: a missing reference yields a NULL key
-- (reported by the quality checks) instead of silently dropping revenue.

WITH order_payments AS (
    SELECT order_id, SUM(payment_value) AS paid
    FROM stg_payments
    GROUP BY order_id
),
order_totals AS (
    SELECT order_id, SUM(price + freight_value) AS order_total
    FROM stg_order_items
    GROUP BY order_id
),
order_reviews AS (
    SELECT order_id, AVG(review_score) AS review_score
    FROM stg_reviews
    GROUP BY order_id
)
INSERT INTO fact_orders (
    order_id, order_item_id, customer_key, product_key, seller_key,
    purchase_date_key, delivered_date_key, estimated_delivery_date_key,
    order_status, purchase_timestamp, price, freight_value, item_total,
    allocated_payment, review_score, delivery_days, delivery_delay_days,
    is_late_delivery, batch_key, loaded_at
)
SELECT i.order_id,
       i.order_item_id,
       dc.customer_key,
       dp.product_key,
       ds.seller_key,
       o.purchase_date_key,
       o.delivered_date_key,
       o.estimated_delivery_date_key,
       o.order_status,
       o.order_purchase_timestamp,
       i.price,
       i.freight_value,
       ROUND(i.price + i.freight_value, 2),
       ROUND(op.paid * (i.price + i.freight_value) / NULLIF(ot.order_total, 0), 2),
       ROUND(r.review_score, 2),
       o.delivery_days,
       o.delivery_delay_days,
       o.is_late_delivery,
       o.batch_key,
       CURRENT_TIMESTAMP
FROM stg_order_items AS i
JOIN stg_orders           AS o  ON o.order_id = i.order_id
JOIN order_totals         AS ot ON ot.order_id = i.order_id
LEFT JOIN order_payments  AS op ON op.order_id = i.order_id
LEFT JOIN order_reviews   AS r  ON r.order_id = i.order_id
LEFT JOIN stg_customers   AS c  ON c.customer_id = o.customer_id
LEFT JOIN dim_customer    AS dc ON dc.customer_unique_id = c.customer_unique_id
LEFT JOIN dim_product     AS dp ON dp.product_id = i.product_id
LEFT JOIN dim_seller      AS ds ON ds.seller_id = i.seller_id
WHERE true
ON CONFLICT (order_id, order_item_id) DO UPDATE SET
    customer_key                = excluded.customer_key,
    product_key                 = excluded.product_key,
    seller_key                  = excluded.seller_key,
    purchase_date_key           = excluded.purchase_date_key,
    delivered_date_key          = excluded.delivered_date_key,
    estimated_delivery_date_key = excluded.estimated_delivery_date_key,
    order_status                = excluded.order_status,
    purchase_timestamp          = excluded.purchase_timestamp,
    price                       = excluded.price,
    freight_value               = excluded.freight_value,
    item_total                  = excluded.item_total,
    allocated_payment           = excluded.allocated_payment,
    review_score                = excluded.review_score,
    delivery_days               = excluded.delivery_days,
    delivery_delay_days         = excluded.delivery_delay_days,
    is_late_delivery            = excluded.is_late_delivery,
    batch_key                   = excluded.batch_key,
    loaded_at                   = excluded.loaded_at;
