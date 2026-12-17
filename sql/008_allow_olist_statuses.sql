BEGIN;

-- Olist orders also arrive in in-flight states (shipped, invoiced, ...).
-- They are valid orders, not errors, so the constraint allows them.
ALTER TABLE public.orders
    DROP CONSTRAINT orders_status_valid;

ALTER TABLE public.orders
    ADD CONSTRAINT orders_status_valid
    CHECK (
        status IN (
            'completed', 'cancelled', 'refunded',
            'created', 'approved', 'processing',
            'invoiced', 'shipped', 'unavailable'
        )
    );

COMMIT;
