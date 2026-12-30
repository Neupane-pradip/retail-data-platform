"""Check and load order lines."""

from src.database import connect
from src.fields import parse_money, require_fields


# The largest value a PostgreSQL INTEGER can store.
MAX_INTEGER = 2147483647


def parse_positive_integer(value: str, field: str) -> int:
    """Parse a positive integer compatible with PostgreSQL INTEGER."""
    # Restrict the representation before conversion.
    if (
        not value.isascii()
        or not value.isdecimal()
        or len(value) > 10
    ):
        raise ValueError(
            f"{field} must be a positive integer"
        )

    number = int(value)

    if number < 1 or number > MAX_INTEGER:
        raise ValueError(
            f"{field} must be between 1 and {MAX_INTEGER}"
        )

    return number


def validate_order_item(row: dict[str, str]) -> dict:
    """Validate one line and convert numeric values."""
    required_fields = (
        "order_id",
        "line_number",
        "product_id",
        "quantity",
        "unit_price",
    )

    cleaned = require_fields(row, required_fields)

    line_number = parse_positive_integer(
        cleaned["line_number"],
        "line_number",
    )

    quantity = parse_positive_integer(
        cleaned["quantity"],
        "quantity",
    )

    return {
        "order_id": cleaned["order_id"],
        "line_number": line_number,
        "product_id": cleaned["product_id"],
        "quantity": quantity,
        "unit_price": parse_money(cleaned["unit_price"], "unit_price"),
    }


def load_order_items(items: list[dict]) -> int:
    """Insert the lines of orders that have none yet, in one transaction.

    load_orders removes the lines of replaced orders, so an order that still
    has lines was not changed and must keep them.
    """
    inserted_count = 0

    with connect() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT DISTINCT order_id
                FROM public.order_items
                WHERE order_id = ANY(%s);
                """,
                (list({item["order_id"] for item in items}),),
            )
            orders_with_lines = {order_id for (order_id,) in cursor}

            # One batched round trip instead of one per row; rowcount sums all rows.
            cursor.executemany(
                """
                INSERT INTO public.order_items (
                    order_id,
                    line_number,
                    product_id,
                    quantity,
                    unit_price
                )
                VALUES (%s, %s, %s, %s, %s)

                ON CONFLICT (order_id, line_number)
                DO NOTHING;
                """,
                [
                    (
                        item["order_id"],
                        item["line_number"],
                        item["product_id"],
                        item["quantity"],
                        item["unit_price"],
                    )
                    for item in items
                    if item["order_id"] not in orders_with_lines
                ],
            )

            inserted_count = cursor.rowcount

    return inserted_count