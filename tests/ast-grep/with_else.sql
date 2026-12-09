select *
{% if var('use_sample', false) %}
from {{ ref('sample_orders') }}
{% else %}
from {{ source('shop', 'orders') }}
{% endif %}
