select
    id as payment_id,
    order_id,
    COALESCE(amount, 0) as amount,
    cast(created_at as date) as paid_on
from {{ source('shop', 'payments') }}
