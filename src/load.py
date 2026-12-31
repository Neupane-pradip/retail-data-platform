"""Load orders with their items, keeping only the newest version of each."""

import psycopg

from src.database import connect
from src.order_items import load_order_items


# Same version rule as the upsert below: a replaced order loses its old lines,
# and load_order_items then inserts the lines of the new version.
DELETE_REPLACED_ITEMS_SQL = """
    DELETE FROM public.order_items AS item
    USING public.orders AS existing
    WHERE
        item.order_id = existing.order_id
        AND existing.order_id = %s
        AND (
            existing.source_updated_at IS NULL
            OR %s > existing.source_updated_at
        );
"""


UPSERT_ORDER_SQL = """
    INSERT INTO public.orders AS existing (
        order_id,
        customer_id,
        order_date,
        total_amount,
        status,
        source_updated_at
    )
    VALUES (%s, %s, %s, %s, %s, %s)

    ON CONFLICT (order_id)
    DO UPDATE SET
        customer_id = EXCLUDED.customer_id,
        order_date = EXCLUDED.order_date,
        total_amount = EXCLUDED.total_amount,
        status = EXCLUDED.status,
        source_updated_at = EXCLUDED.source_updated_at

    WHERE
        existing.source_updated_at IS NULL
        OR EXCLUDED.source_updated_at > existing.source_updated_at;
"""


def load_orders(connection: psycopg.Connection, orders: list[dict]) -> int:
    """Insert new orders or apply newer versions. The caller commits."""
    with connection.cursor() as cursor:
        # Overlapping runs wait for each other; reading is still possible.
        cursor.execute("LOCK TABLE public.orders IN SHARE ROW EXCLUSIVE MODE;")

        cursor.executemany(
            DELETE_REPLACED_ITEMS_SQL,
            [
                (order["order_id"], order["source_updated_at"])
                for order in orders
            ],
        )

        # One batched round trip instead of one per row; rowcount sums all rows.
        cursor.executemany(
            UPSERT_ORDER_SQL,
            [
                (
                    order["order_id"],
                    order["customer_id"],
                    order["order_date"],
                    order["total_amount"],
                    order["status"],
                    order["source_updated_at"],
                )
                for order in orders
            ],
        )

        return cursor.rowcount


def load_orders_and_items(orders: list[dict], items: list[dict]) -> tuple[int, int]:
    """Load both in one transaction, so an order never has another version's lines."""
    with connect() as connection:
        return load_orders(connection, orders), load_order_items(connection, items)
