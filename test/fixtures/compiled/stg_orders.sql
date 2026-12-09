with source as (
    select * from "shop"."main"."raw_orders"
),

renamed as (
    select
        id as order_id,
        customer_id,
        order_date,
        status,
        (amount_cents / 100)::numeric(16, 2) as amount
    from source
)

select * from renamed
