{{ config(materialized='view') }}

select
    id as order_id,
    customer_id,
    cast(amount_cents as numeric) / 100 as amount,
    coalesce(status, 'placed') as status,
    updated_at
from {{ source('shop', 'orders') }}
