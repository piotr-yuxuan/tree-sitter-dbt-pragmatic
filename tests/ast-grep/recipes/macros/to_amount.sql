{% macro to_amount(column_name, scale=2) %}
    coalesce({{ column_name }}, 0)::numeric(16, {{ scale }})
{% endmacro %}
