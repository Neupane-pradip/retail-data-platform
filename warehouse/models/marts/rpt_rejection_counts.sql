-- Words containing a digit are record values (IDs, amounts), so replacing
-- them with '?' groups rejections by rule instead of by record.
select
    dataset,
    regexp_replace(reason, '\S*[0-9]\S*', '?', 'g') as reason,
    count(*) as rejected_count

from {{ ref('stg_rejections') }}

group by 1, 2
