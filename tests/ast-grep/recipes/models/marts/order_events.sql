{{
    config(
        materialized='incremental',
        on_schema_change='append_new_columns'
    )
}}
-- depends_on: {{ ref('stg_customers') }}
{% set relations = {'orders': ref('stg_orders')} %}

select order_id, 'placed' as event_type, updated_at as happened_at
from {{ ref('stg_orders') }}
union
select p.order_id, 'paid' as event_type, p.paid_on as happened_at
from {{ ref('stg_payments') }} as p
join {{ ref('stg_orders') }} as o on p.order_id = o.order_id
cross join {{ ref('calendar') }}
union all
select order_id, 'audited' as event_type, audited_at as happened_at
from {{ shop_utils.ref('audits') }}
join {{ ref('shop', 'stg_customers') }}
{% if target.name == 'prod' %}
where happened_at is not null
{% elif target.name == 'ci' %}
where order_id in (select order_id from {{ ref('ci_orders') }})
{% else %}
where order_id in (select order_id from {{ ref('dev_orders') }})
{% endif %}
