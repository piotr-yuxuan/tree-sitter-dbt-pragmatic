{{ config(materialized='incremental', unique_key='order_id') }}

with orders as (

    select * from {{ ref('stg_orders') }}

),

payments as (

    select order_id, sum(amount) as amount
    from {{ ref('stg_payments') }}
    group by order_id

),

customers as (

    select * from {{ ref('stg_customers') }}

),

final as (

    select
        orders.order_id,
        coalesce(payments.amount, 0) as amount,
        orders.updated_at
    from orders
    left join payments on orders.order_id = payments.order_id

)

select * from final
{% if is_incremental() %}
where updated_at > (select max(updated_at) from {{ this }})
{% endif %}
