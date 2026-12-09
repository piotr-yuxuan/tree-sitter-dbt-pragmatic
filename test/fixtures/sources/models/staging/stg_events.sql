{{ config(materialized='view') }}
{% set customers = ref('stg_customers') %}

select
    e.event_id,
    coalesce(e.user_id, c.customer_id) as user_id
from {{ source('tracking', 'events') }} as e
left join {{ customers }} as c on e.email = c.email
where e.ts >= {{ var('start', '2020-01-01') }}
