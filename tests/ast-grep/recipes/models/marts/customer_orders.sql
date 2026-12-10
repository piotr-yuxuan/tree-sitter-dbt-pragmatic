select
    {{ dbt_utils.generate_surrogate_key(['customer_id', 'order_id']) }} as id,
    customer_id,
    {{ cents_to_dollars('amount') }} as amount,
    {{ dbt_utils.star(from=ref('stg_orders'), except=['customer_id', 'amount']) }}
from {{ ref('stg_orders') }}
