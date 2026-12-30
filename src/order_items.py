import os
from decimal import Decimal, InvalidOperation

import psycopg


MAX_INTEGER = 2147483647
MAX_PRICE = Decimal("9999999999.99")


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

    cleaned = {}

    for field in required_fields:
        value = row.get(field)

        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} is missing or empty")

        cleaned[field] = value.strip()

    line_number = parse_positive_integer(
        cleaned["line_number"],
        "line_number",
    )

    quantity = parse_positive_integer(
        cleaned["quantity"],
        "quantity",
    )

    try:
        unit_price = Decimal(cleaned["unit_price"])
    except InvalidOperation:
        raise ValueError("unit_price must be a number") from None

    if not unit_price.is_finite():
        raise ValueError("unit_price must be finite")

    if unit_price < 0:
        raise ValueError("unit_price must not be negative")

    if unit_price > MAX_PRICE:
        raise ValueError("unit_price exceeds the supported maximum")

    if unit_price % Decimal("0.01") != 0:
        raise ValueError("unit_price must represent whole cents")

    return {
        "order_id": cleaned["order_id"],
        "line_number": line_number,
        "product_id": cleaned["product_id"],
        "quantity": quantity,
        "unit_price": unit_price,
    }


def load_order_items(items: list[dict]) -> int:
    """Insert the lines of orders that have none yet, in one transaction.

    load_orders removes the lines of replaced orders, so an order that still
    has lines was not changed and must keep them.
    """
    inserted_count = 0

    with psycopg.connect(
        host=os.environ["POSTGRES_HOST"],
        port=int(os.environ["POSTGRES_PORT"]),
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        connect_timeout=10,
    ) as connection:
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