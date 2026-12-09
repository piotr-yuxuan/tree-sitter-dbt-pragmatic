{{ config(materialized='incremental', unique_key='payment_id') }}

select
    id as payment_id,
    cast(order_id as integer) as order_id,
    coalesce(amount, 0) as amount
from {{ source('stripe', 'payments') }}
where created_at > '{{ var("start_date") }}'
-- depends_on: {{ ref('stg_orders') }}
