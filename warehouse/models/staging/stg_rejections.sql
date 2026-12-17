select
    dataset,
    record_number,
    reason,
    raw_record,
    rejected_at
from {{ source('retail', 'rejections') }}
