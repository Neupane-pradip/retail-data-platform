select
    dataset,
    record_number,
    reason,
    rule,
    raw_record,
    rejected_at
from {{ source('retail', 'rejections') }}
