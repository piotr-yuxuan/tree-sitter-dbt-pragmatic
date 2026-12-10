{% macro amount_in_dollars(scale=2) %}
    coalesce(amount_cents, 0)::numeric(16, {{ scale }}) / 100
{% endmacro %}
