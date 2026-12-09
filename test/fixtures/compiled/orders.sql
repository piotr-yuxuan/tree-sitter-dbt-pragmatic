with orders as (
    select * from "shop"."main"."stg_orders"
),

customers as (
    select * from "shop"."main"."stg_customers"
),

final as (
    select
        orders.order_id,
        orders.customer_id,
        customers.first_name,
        orders.amount,
        (orders.amount > 0) as is_paid
    from orders
    left join customers using (customer_id)
)

select * from final
