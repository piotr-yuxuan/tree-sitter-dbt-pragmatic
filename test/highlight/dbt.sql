select {{ ref('orders') }} from t
--     ^ punctuation.special
--        ^ function.builtin
--            ^ string
--                      ^ punctuation.special
select {{ cents_to_dollars('amount') | round(2) }} as d
--        ^ function.macro
--                                     ^ function
{% if is_incremental() %} {% endif %}
-- <- keyword.directive
--    ^ function.builtin
--                        ^ keyword.directive
{# a Jinja comment #} select 1 -- uses {{ source('s', 't') }}
-- <- comment
--                             ^ comment
