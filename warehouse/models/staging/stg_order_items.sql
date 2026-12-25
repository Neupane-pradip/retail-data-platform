select
    order_id,
    line_number,
    product_id,
    quantity,
    unit_price,
    loaded_at
from {{ source('retail', 'order_items') }}