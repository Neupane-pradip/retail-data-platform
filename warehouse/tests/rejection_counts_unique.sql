-- Fails if a rejection reason appears twice for one dataset.
select
    dataset,
    reason,
    count(*) as duplicate_count
from {{ ref('rpt_rejection_counts') }}
group by
    dataset,
    reason
having count(*) > 1
