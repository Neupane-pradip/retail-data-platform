-- Fails if the sales report total differs from the completed orders total.
with reported as (
    select
        coalesce(sum(completed_sales), 0) as reported_total
    from {{ ref('rpt_product_sales') }}
),

expected as (
    select
        coalesce(sum(order_amount), 0) as expected_total
    from {{ ref('stg_orders') }}
    where order_status = 'completed'
)

select
    reported.reported_total,
    expected.expected_total
from reported
cross join expected
where reported.reported_total <> expected.expected_total