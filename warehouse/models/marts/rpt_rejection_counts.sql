-- The rule has no IDs or amounts in it, so this counts per rule, not per record.
select
    dataset,
    rule as reason,
    count(*) as rejected_count

from {{ ref('stg_rejections') }}

group by 1, 2
