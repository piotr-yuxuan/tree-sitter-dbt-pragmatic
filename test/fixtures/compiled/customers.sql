select
    customer_id,
    count(*) as orders_count
from "shop"."main"."orders"
left join "shop"."main"."stg_customers" using (customer_id)
group by 1
