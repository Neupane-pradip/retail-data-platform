select
    product_id,
    product_name,
    category,
    current_price,
    loaded_at
from {{ source('retail', 'products') }}
